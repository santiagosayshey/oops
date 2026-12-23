"""Offline unit tests for tools/claude_worker.py (stream-json parsing, resume lock, logs, status/tail)."""

from __future__ import annotations

from contextlib import redirect_stderr, redirect_stdout
from datetime import datetime, timedelta, timezone
import io
import json
from pathlib import Path
import tempfile
import unittest

from tools import claude_worker as cw


class _FakeProcess:
    """Minimal Popen double streaming canned stdout/stderr lines."""

    def __init__(
        self,
        stdout_lines: list[str],
        *,
        stderr_lines: list[str] | None = None,
        returncode: int = 0,
        pid: int = 4242,
        raise_on_iter: BaseException | None = None,
    ) -> None:
        self._stdout_lines = stdout_lines
        self._stderr_lines = stderr_lines or []
        self._returncode = returncode
        self.pid = pid
        self._raise_on_iter = raise_on_iter
        self.terminated = False
        self.killed = False
        self.stderr = iter(self._stderr_lines)
        self.stdout = self._iter_stdout()

    def _iter_stdout(self):
        for line in self._stdout_lines:
            yield line
        if self._raise_on_iter is not None:
            raise self._raise_on_iter

    def wait(self, timeout: float | None = None) -> int:
        return self._returncode

    def terminate(self) -> None:
        self.terminated = True

    def kill(self) -> None:
        self.killed = True


def _ndjson(*events: dict) -> list[str]:
    return [json.dumps(e) + "\n" for e in events]


class TestClaudeWorker(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.logs_dir = Path(self._tmp.name) / "claude"
        self.logs_dir.mkdir(parents=True, exist_ok=True)
        self._base_dt = datetime(2026, 12, 23, 22, 35, 10, tzinfo=timezone.utc)
        self._tick = 0

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def _clock(self) -> datetime:
        dt = self._base_dt + timedelta(seconds=self._tick * 5)
        self._tick += 1
        return dt

    def _run_cli(
        self,
        argv: list[str],
        *,
        fake_proc: _FakeProcess | None = None,
        popen_side_effect: BaseException | None = None,
        captured_cmds: list[list[str]] | None = None,
    ) -> tuple[int, str, str]:
        parser = cw.build_parser()
        args = parser.parse_args(["--logs-dir", str(self.logs_dir), *argv])
        stdout_buf = io.StringIO()
        stderr_buf = io.StringIO()

        def _fake_popen(cmd, **kwargs):
            if captured_cmds is not None:
                captured_cmds.append(list(cmd))
            if popen_side_effect is not None:
                raise popen_side_effect
            assert fake_proc is not None
            return fake_proc

        mono_vals = iter([100.0 + i * 2.5 for i in range(60)])

        with redirect_stdout(stdout_buf), redirect_stderr(stderr_buf):
            if args.command == "run":
                rc = cw.cmd_run(
                    args,
                    logs_dir=self.logs_dir,
                    popen_factory=_fake_popen,
                    now_fn=self._clock,
                    monotonic_fn=lambda: next(mono_vals),
                )
            elif args.command == "status":
                rc = cw.cmd_status(args, logs_dir=self.logs_dir, now_fn=self._clock)
            elif args.command == "tail":
                rc = cw.cmd_tail(args, logs_dir=self.logs_dir)
            else:
                raise AssertionError(f"Unexpected command {args.command}")
        return rc, stdout_buf.getvalue(), stderr_buf.getvalue()

    def test_fresh_run_streams_events_logs_and_persists_state(self) -> None:
        prompt_file = Path(self._tmp.name) / "turn1.md"
        prompt_file.write_text("Build curved radial housing with ReStock parity.", encoding="utf-8")

        events = _ndjson(
            {"type": "system", "subtype": "init", "session_id": "sess-001", "model": "claude-opus-5-6"},
            {
                "type": "assistant",
                "session_id": "sess-001",
                "message": {
                    "id": "msg-1",
                    "content": [
                        {"type": "thinking", "thinking": "Internal reasoning"},
                        {
                            "type": "tool_use",
                            "id": "tu-1",
                            "name": "Edit",
                            "input": {"file_path": str(cw.ROOT / "mods/OOPS_Parts/parachutes/housing_mesh.py")},
                        },
                    ],
                },
            },
            {
                "type": "assistant",
                "session_id": "sess-001",
                "message": {
                    "id": "msg-2",
                    "content": [
                        {
                            "type": "tool_use",
                            "id": "tu-2",
                            "name": "Bash",
                            "input": {"command": "/home/schau/.local/bin/blender --background --python render.py"},
                        }
                    ],
                },
            },
            {
                "type": "user",
                "session_id": "sess-001",
                "message": {
                    "content": [
                        {"type": "tool_result", "tool_use_id": "tu-2", "is_error": True, "content": "Non-zero exit 1"}
                    ]
                },
            },
            {
                "type": "assistant",
                "session_id": "sess-001",
                "message": {
                    "id": "msg-3",
                    "content": [{"type": "text", "text": "Fixed seam clearance and verified parity render."}],
                },
            },
            {
                "type": "result",
                "subtype": "success",
                "is_error": False,
                "num_turns": 14,
                "total_cost_usd": 1.42,
                "session_id": "sess-001",
                "result": "Final summary: exported 4 parts cleanly.",
            },
        )
        cmds: list[list[str]] = []
        rc, out, err = self._run_cli(
            [
                "run",
                "--job",
                "prs-reboot",
                "--prompt-file",
                str(prompt_file),
                "--model",
                "claude-opus-5-6",
                "--effort",
                "xhigh",
                "--max-budget-usd",
                "8.5",
                "--allowed-tools",
                "Read,Edit,Write,Bash",
                "--claude-bin",
                "/usr/local/bin/claude",
            ],
            fake_proc=_FakeProcess(events),
            captured_cmds=cmds,
        )
        self.assertEqual(rc, 0, err)
        self.assertEqual(err, "")
        self.assertIn("Monitor live: tail -f ", out)
        self.assertIn("DONE turns=14 cost=$1.42 session=sess-001", out)

        # Verify exact Claude Code 2.1.357 CLI flags
        self.assertEqual(len(cmds), 1)
        cmd = cmds[0]
        self.assertEqual(cmd[0], "/usr/local/bin/claude")
        self.assertNotIn("--resume", cmd)
        self.assertEqual(cmd[cmd.index("-p") + 1], "Build curved radial housing with ReStock parity.")
        self.assertEqual(cmd[cmd.index("--model") + 1], "claude-opus-5-6")
        self.assertEqual(cmd[cmd.index("--effort") + 1], "xhigh")
        self.assertEqual(cmd[cmd.index("--output-format") + 1], "stream-json")
        self.assertIn("--verbose", cmd)
        self.assertEqual(cmd[cmd.index("--name") + 1], "prs-reboot")
        self.assertEqual(cmd[cmd.index("--allowedTools") + 1], "Read,Edit,Write,Bash")
        self.assertEqual(cmd[cmd.index("--max-budget-usd") + 1], "8.50")

        # Verify both job log and latest.log contain readable streamed events
        job_log = cw.log_path("prs-reboot", self.logs_dir).read_text(encoding="utf-8")
        latest_log = cw.latest_log_path(self.logs_dir).read_text(encoding="utf-8")
        self.assertEqual(job_log, latest_log)
        self.assertIn("INIT model=claude-opus-5-6 session=sess-001", job_log)
        self.assertIn("TOOL Edit mods/OOPS_Parts/parachutes/housing_mesh.py", job_log)
        self.assertIn("BASH /home/schau/.local/bin/blender --background --python render.py", job_log)
        self.assertIn("TOOL_ERR Non-zero exit 1", job_log)
        self.assertIn("NOTE Fixed seam clearance and verified parity render.", job_log)
        self.assertIn("DONE turns=14 cost=$1.42 session=sess-001", job_log)

        # Verify persisted state & result markdown
        state = cw.load_state("prs-reboot", self.logs_dir)
        self.assertIsNotNone(state)
        assert state is not None
        self.assertEqual(state["session_id"], "sess-001")
        self.assertEqual(state["model"], "claude-opus-5-6")
        self.assertEqual(state["effort"], "xhigh")
        self.assertEqual(state["allowed_tools"], "Read,Edit,Write,Bash")
        self.assertEqual(state["turns"], 14)
        self.assertAlmostEqual(state["total_cost_usd"], 1.42)
        self.assertAlmostEqual(state["cost_usd"], 1.42)
        self.assertEqual(state["status"], "done")
        self.assertEqual(state["runs"], 1)
        self.assertEqual(
            cw.result_path("prs-reboot", self.logs_dir).read_text(encoding="utf-8").strip(),
            "Final summary: exported 4 parts cleanly.",
        )

    def test_resume_locks_immutable_flags_and_accumulates_cost_and_turns(self) -> None:
        # Turn 1
        t1_events = _ndjson(
            {"type": "system", "subtype": "init", "session_id": "sess-xyz", "model": "claude-opus-5-6"},
            {
                "type": "result",
                "subtype": "success",
                "is_error": False,
                "num_turns": 8,
                "total_cost_usd": 1.25,
                "session_id": "sess-xyz",
                "result": "Turn 1 complete.",
            },
        )
        rc1, _, err1 = self._run_cli(
            [
                "run",
                "--job",
                "alr-polish",
                "--prompt",
                "Phase 1 geometry",
                "--effort",
                "xhigh",
                "--allowed-tools",
                "Read,Edit,Bash",
                "--claude-bin",
                "claude",
            ],
            fake_proc=_FakeProcess(t1_events),
        )
        self.assertEqual(rc1, 0, err1)

        # Turn 2 with --resume omitting model/effort/allowed-tools -> auto-inherits exact locked config
        t2_events = _ndjson(
            {"type": "system", "subtype": "init", "session_id": "sess-xyz", "model": "claude-opus-5-6"},
            {
                "type": "assistant",
                "session_id": "sess-xyz",
                "message": {
                    "id": "msg-r1",
                    "content": [{"type": "tool_use", "id": "tu-r1", "name": "Grep", "input": {"pattern": "EDGE_SPLIT"}}],
                },
            },
            {
                "type": "result",
                "subtype": "success",
                "is_error": False,
                "num_turns": 6,
                "total_cost_usd": 0.85,
                "session_id": "sess-xyz",
                "result": "Turn 2 complete.",
            },
        )
        cmds: list[list[str]] = []
        rc2, out2, err2 = self._run_cli(
            [
                "run",
                "--job",
                "alr-polish",
                "--resume",
                "--prompt",
                "Fix normal map relief",
                "--claude-bin",
                "claude",
            ],
            fake_proc=_FakeProcess(t2_events),
            captured_cmds=cmds,
        )
        self.assertEqual(rc2, 0, err2)
        self.assertIn("DONE turns=6 total_turns=14 cost=$0.85 total=$2.10 session=sess-xyz", out2)
        cmd = cmds[0]
        self.assertEqual(cmd[cmd.index("--resume") + 1], "sess-xyz")
        self.assertEqual(cmd[cmd.index("--model") + 1], "claude-opus-5-6")
        self.assertEqual(cmd[cmd.index("--effort") + 1], "xhigh")
        self.assertEqual(cmd[cmd.index("--allowedTools") + 1], "Read,Edit,Bash")

        state = cw.load_state("alr-polish", self.logs_dir)
        assert state is not None
        self.assertEqual(state["turns"], 14)
        self.assertEqual(state["last_run_turns"], 6)
        self.assertAlmostEqual(state["total_cost_usd"], 2.10)
        self.assertAlmostEqual(state["cost_usd"], 2.10)
        self.assertAlmostEqual(state["last_run_cost_usd"], 0.85)
        self.assertEqual(state["runs"], 2)

        # Job log preserves both turn 1 and turn 2; latest.log has turn 2 cleanly
        full_log = cw.log_path("alr-polish", self.logs_dir).read_text(encoding="utf-8")
        self.assertIn("START job=alr-polish", full_log)
        self.assertIn("RESUME job=alr-polish session=sess-xyz", full_log)
        self.assertIn("TOOL Grep EDGE_SPLIT", full_log)

    def test_resume_rejects_mismatched_immutable_flags_and_missing_state(self) -> None:
        cw.save_state(
            "locked-job",
            {
                "job": "locked-job",
                "session_id": "sess-lock",
                "model": "claude-opus-5-6",
                "effort": "high",
                "allowed_tools": "Read,Edit,Write,Glob,Grep,Bash",
                "turns": 4,
                "total_cost_usd": 0.50,
                "status": "done",
            },
            self.logs_dir,
        )
        for bad_flag in (
            ["--effort", "low"],
            ["--model", "claude-sonnet-4-5"],
            ["--allowed-tools", "Read,Bash"],
        ):
            cmds: list[list[str]] = []
            rc, _, err = self._run_cli(
                ["run", "--job", "locked-job", "--resume", "--prompt", "continue", *bad_flag],
                fake_proc=_FakeProcess([]),
                captured_cmds=cmds,
            )
            self.assertEqual(rc, 2)
            self.assertEqual(cmds, [])
            self.assertIn("Refusing --resume", err)

        # Missing state
        rc_missing, _, err_missing = self._run_cli(
            ["run", "--job", "no-such-job", "--resume", "--prompt", "continue"],
            fake_proc=_FakeProcess([]),
        )
        self.assertEqual(rc_missing, 2)
        self.assertIn("no saved state found", err_missing)

    def test_budget_exceeded_crash_stderr_malformed_and_interrupt(self) -> None:
        # 1. Budget exceeded result
        budget_events = _ndjson(
            {"type": "system", "subtype": "init", "session_id": "sess-b1", "model": "claude-opus-5-6"},
            {
                "type": "result",
                "subtype": "error_max_budget_usd",
                "is_error": True,
                "num_turns": 19,
                "total_cost_usd": 10.02,
                "session_id": "sess-b1",
                "result": "Budget limit reached.",
            },
        )
        rc_b, _, err_b = self._run_cli(
            ["run", "--job", "budget-hit", "--prompt", "big job", "--claude-bin", "claude"],
            fake_proc=_FakeProcess(budget_events, returncode=1),
        )
        self.assertEqual(rc_b, 1)
        self.assertIn("error_max_budget_usd", err_b)
        st_b = cw.load_state("budget-hit", self.logs_dir)
        assert st_b is not None
        self.assertEqual(st_b["status"], "budget_exceeded")
        self.assertAlmostEqual(st_b["total_cost_usd"], 10.02)

        # 2. Malformed stdout + stderr + non-zero exit without result event
        crash_lines = [
            json.dumps({"type": "system", "subtype": "init", "session_id": "sess-c1", "model": "claude-opus-5-6"}) + "\n",
            "not-valid-json-banner\n",
        ]
        rc_c, _, err_c = self._run_cli(
            ["run", "--job", "crashed", "--prompt", "boom", "--claude-bin", "claude"],
            fake_proc=_FakeProcess(crash_lines, stderr_lines=["API 400 invalid request\n"], returncode=2),
        )
        self.assertEqual(rc_c, 2)
        self.assertIn("API 400 invalid request", err_c)
        st_c = cw.load_state("crashed", self.logs_dir)
        assert st_c is not None
        self.assertEqual(st_c["status"], "failed")
        self.assertEqual(st_c["session_id"], "sess-c1")
        self.assertIn("API 400 invalid request", st_c["last_error"])
        crash_log = cw.log_path("crashed", self.logs_dir).read_text(encoding="utf-8")
        self.assertIn("RAW not-valid-json-banner", crash_log)
        self.assertIn("STDERR API 400 invalid request", crash_log)

        # 3. KeyboardInterrupt terminates subprocess and keeps session_id resumable
        intr_proc = _FakeProcess(
            [json.dumps({"type": "system", "subtype": "init", "session_id": "sess-int", "model": "claude-opus-5-6"}) + "\n"],
            raise_on_iter=KeyboardInterrupt(),
        )
        rc_i, _, err_i = self._run_cli(
            ["run", "--job", "intr-job", "--prompt", "long task", "--claude-bin", "claude"],
            fake_proc=intr_proc,
        )
        self.assertEqual(rc_i, 130)
        self.assertTrue(intr_proc.terminated)
        self.assertIn("sess-int", err_i)
        st_i = cw.load_state("intr-job", self.logs_dir)
        assert st_i is not None
        self.assertEqual(st_i["status"], "interrupted")
        self.assertEqual(st_i["session_id"], "sess-int")

        # 4. Missing binary
        rc_m, _, err_m = self._run_cli(
            ["run", "--job", "missing-bin", "--prompt", "hi", "--claude-bin", "/nope/claude"],
            popen_side_effect=FileNotFoundError("No such file"),
        )
        self.assertEqual(rc_m, 127)
        self.assertIn("Failed to launch", err_m)

    def test_status_and_tail_commands(self) -> None:
        # Empty status
        rc_empty, out_empty, _ = self._run_cli(["status"])
        self.assertEqual(rc_empty, 0)
        self.assertIn("No Claude worker jobs found", out_empty)

        # Populate two states
        cw.save_state(
            "job-a",
            {
                "job": "job-a",
                "session_id": "sess-aaaa11112222",
                "turns": 12,
                "status": "done",
                "elapsed_s": 95.0,
                "total_elapsed_s": 95.0,
                "total_cost_usd": 1.35,
                "updated_at": "2026-12-23T22:30:00+00:00",
                "last_action": "DONE turns=12 cost=$1.35",
            },
            self.logs_dir,
        )
        cw.save_state(
            "job-b",
            {
                "job": "job-b",
                "session_id": "sess-bbbb33334444",
                "turns": 4,
                "status": "running",
                "elapsed_s": 10.0,
                "total_elapsed_s": 10.0,
                "run_started_at": "2026-12-23T22:34:00+00:00",
                "total_cost_usd": 0.40,
                "updated_at": "2026-12-23T22:34:10+00:00",
                "last_action": "BASH blender --background",
            },
            self.logs_dir,
        )

        rc_all, out_all, _ = self._run_cli(["status"])
        self.assertEqual(rc_all, 0)
        for col in ("JOB", "SESSION_ID", "TURNS", "STATE", "ELAPSED", "TOTAL_COST_USD", "LAST_ACTION"):
            self.assertIn(col, out_all)
        self.assertIn("job-a", out_all)
        self.assertIn("job-b", out_all)
        self.assertIn("$1.35", out_all)
        self.assertIn("1m35s", out_all)

        # Single job filter + missing job
        rc_one, out_one, _ = self._run_cli(["status", "--job", "job-a"])
        self.assertEqual(rc_one, 0)
        self.assertIn("job-a", out_one)
        self.assertNotIn("job-b", out_one)

        rc_bad, _, _ = self._run_cli(["status", "--job", "unknown"])
        self.assertEqual(rc_bad, 1)

        # Tail latest and job-specific logs
        cw.latest_log_path(self.logs_dir).write_text(
            "\n".join(f"[22:35:{i:02d}] LINE {i}" for i in range(1, 11)) + "\n",
            encoding="utf-8",
        )
        cw.log_path("job-a", self.logs_dir).write_text("[22:30:01] A1\n[22:30:02] A2\n", encoding="utf-8")

        rc_t1, out_t1, _ = self._run_cli(["tail", "-n", "3"])
        self.assertEqual(rc_t1, 0)
        self.assertEqual(out_t1.splitlines(), ["[22:35:08] LINE 8", "[22:35:09] LINE 9", "[22:35:10] LINE 10"])

        rc_t2, out_t2, _ = self._run_cli(["tail", "--job", "job-a", "-n", "5"])
        self.assertEqual(rc_t2, 0)
        self.assertEqual(out_t2.splitlines(), ["[22:30:01] A1", "[22:30:02] A2"])

        rc_t3, _, _ = self._run_cli(["tail", "--job", "missing"])
        self.assertEqual(rc_t3, 1)

    def test_validation_and_dash_prefixed_prompt(self) -> None:
        with self.assertRaises(ValueError):
            cw.validate_job_name("../bad")
        with self.assertRaises(ValueError):
            cw.validate_job_name("has space")
        self.assertEqual(cw.validate_job_name("prs_reboot-2.1"), "prs_reboot-2.1")

        cmd = cw.build_claude_cmd(
            claude_bin="claude",
            job="j1",
            prompt_text="--- leading dash",
            model=cw.DEFAULT_MODEL,
            effort="high",
            allowed_tools=cw.DEFAULT_ALLOWED_TOOLS,
            max_budget_usd=5.0,
        )
        self.assertEqual(cmd[cmd.index("-p") + 1], "\n--- leading dash")

    def test_resume_matching_flags_legacy_cost_symlink_and_special_events(self) -> None:
        # Pre-existing symlink for latest.log must be replaced cleanly without wiping its target
        sentinel = self.logs_dir / "old-job.log"
        sentinel.write_text("KEEP ME\n", encoding="utf-8")
        cw.latest_log_path(self.logs_dir).symlink_to(sentinel)

        cw.save_state(
            "no-sid",
            {"job": "no-sid", "session_id": "", "model": "claude-opus-5-6", "effort": "high"},
            self.logs_dir,
        )
        rc_nosid, _, err_nosid = self._run_cli(
            ["run", "--job", "no-sid", "--resume", "--prompt", "retry"],
            fake_proc=_FakeProcess([]),
        )
        self.assertEqual(rc_nosid, 2)
        self.assertIn("no session_id", err_nosid)

        cw.save_state(
            "match-job",
            {
                "job": "match-job",
                "session_id": "sess-m1",
                "model": "claude-opus-5-6",
                "effort": "high",
                "allowed_tools": "Read,Edit,Write,Glob,Grep,Bash",
                "turns": 2,
                "total_cost_usd": 0.30,
                "status": "done",
            },
            self.logs_dir,
        )
        events = _ndjson(
            {"type": "system", "subtype": "compact_boundary", "session_id": "sess-m1"},
            {"type": "rate_limit_event", "session_id": "sess-m1", "rate_limit_info": {"status": "throttled"}},
            {
                "type": "assistant",
                "session_id": "sess-m1",
                "message": {
                    "id": "msg-multi",
                    "content": [
                        {"type": "text", "text": "Checking file before edit."},
                        {"type": "tool_use", "id": "tu-m1", "name": "Read", "input": {"file_path": "CLAUDE.md"}},
                    ],
                },
            },
            {
                "type": "result",
                "subtype": "success",
                "is_error": False,
                "cost_usd": 0.20,
                "session_id": "sess-m1",
                "result": "Done.",
            },
        )
        rc, _, err = self._run_cli(
            [
                "run",
                "--job",
                "match-job",
                "--resume",
                "--prompt",
                "polish",
                "--model",
                "claude-opus-5-6",
                "--effort",
                "high",
                "--allowed-tools",
                "Read,Edit,Write,Glob,Grep,Bash",
                "--claude-bin",
                "claude",
            ],
            fake_proc=_FakeProcess(events),
        )
        self.assertEqual(rc, 0, err)
        self.assertEqual(sentinel.read_text(encoding="utf-8"), "KEEP ME\n")
        self.assertFalse(cw.latest_log_path(self.logs_dir).is_symlink())

        log_txt = cw.log_path("match-job", self.logs_dir).read_text(encoding="utf-8")
        self.assertIn("COMPACT context compacted", log_txt)
        self.assertIn("RATE_LIMIT status=throttled", log_txt)
        self.assertIn("TOOL Read CLAUDE.md", log_txt)

        st = cw.load_state("match-job", self.logs_dir)
        assert st is not None
        # Multi-block assistant message counts as 1 live turn (num_turns omitted -> fallback to live_turns)
        self.assertEqual(st["last_run_turns"], 1)
        self.assertEqual(st["turns"], 3)
        self.assertAlmostEqual(st["total_cost_usd"], 0.50)

        # CLI main() smoke test
        buf = io.StringIO()
        with redirect_stdout(buf):
            self.assertEqual(cw.main(["--logs-dir", str(self.logs_dir), "status", "--job", "match-job"]), 0)
        self.assertIn("match-job", buf.getvalue())


if __name__ == "__main__":
    unittest.main()
