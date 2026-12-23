#!/usr/bin/env python3
"""Transparent, budgeted CLI wrapper around headless Claude Code 2.1.357.

Streams `stream-json` NDJSON events into concise, line-flushed human-readable
logs (`logs/claude/<job>.log` and `logs/claude/latest.log`), persists immutable
session config (`logs/claude/<job>.state.json`) so `--resume` locks identical
Opus 5.6 flags (preventing 400 thinking-block errors), and exposes `status` and
`tail` inspection commands.
"""

from __future__ import annotations

import argparse
from collections import deque
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import threading
import time
from typing import Any, Callable, Sequence

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_LOGS_DIR = ROOT / "logs" / "claude"
DEFAULT_MODEL = "claude-opus-5-6"
DEFAULT_EFFORT = "high"
VALID_EFFORTS = ("low", "medium", "high", "xhigh", "max")
DEFAULT_ALLOWED_TOOLS = "Read,Edit,Write,Glob,Grep,Bash"
DEFAULT_MAX_BUDGET_USD = 10.0
DEFAULT_CLAUDE_FALLBACK = Path("/home/schau/.local/bin/claude")

_JOB_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
_FILE_PATH_TOOLS = frozenset({"Read", "Edit", "Write", "MultiEdit", "NotebookEdit"})


def validate_job_name(job: str) -> str:
    """Validate and return a filesystem-safe job identifier."""
    cleaned = job.strip()
    if not _JOB_NAME_RE.match(cleaned):
        raise ValueError(
            f"Invalid --job name {job!r}: use 1-64 chars matching [A-Za-z0-9][A-Za-z0-9._-]*"
        )
    return cleaned


def resolve_claude_bin(explicit: str | None = None) -> str:
    """Return the Claude Code executable path."""
    if explicit:
        return explicit
    found = shutil.which("claude")
    if found:
        return found
    return str(DEFAULT_CLAUDE_FALLBACK)


def state_path(job: str, logs_dir: Path = DEFAULT_LOGS_DIR) -> Path:
    """Return path to `<logs_dir>/<job>.state.json`."""
    return logs_dir / f"{job}.state.json"


def log_path(job: str, logs_dir: Path = DEFAULT_LOGS_DIR) -> Path:
    """Return path to `<logs_dir>/<job>.log`."""
    return logs_dir / f"{job}.log"


def latest_log_path(logs_dir: Path = DEFAULT_LOGS_DIR) -> Path:
    """Return path to `<logs_dir>/latest.log`."""
    return logs_dir / "latest.log"


def result_path(job: str, logs_dir: Path = DEFAULT_LOGS_DIR) -> Path:
    """Return path to `<logs_dir>/<job>.result.md`."""
    return logs_dir / f"{job}.result.md"


def load_state(job: str, logs_dir: Path = DEFAULT_LOGS_DIR) -> dict[str, Any] | None:
    """Load persisted JSON state for `job`, or None if absent/unreadable."""
    path = state_path(job, logs_dir)
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else None
    except (OSError, json.JSONDecodeError):
        return None


def save_state(job: str, state: dict[str, Any], logs_dir: Path = DEFAULT_LOGS_DIR) -> Path:
    """Atomically write `<job>.state.json` so concurrent `status` reads never tear."""
    logs_dir.mkdir(parents=True, exist_ok=True)
    path = state_path(job, logs_dir)
    tmp = logs_dir / f".{job}.state.{os.getpid()}.{threading.get_ident()}.tmp"
    tmp.write_text(json.dumps(state, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    os.replace(tmp, path)
    return path


def format_duration(seconds: float) -> str:
    """Format elapsed seconds compactly (`42s`, `2m05s`, `1h03m`)."""
    secs = max(0, int(round(seconds)))
    if secs < 60:
        return f"{secs}s"
    mins, rem = divmod(secs, 60)
    if mins < 60:
        return f"{mins}m{rem:02d}s"
    hours, rem_m = divmod(mins, 60)
    return f"{hours}h{rem_m:02d}m"


def _compact(text: str, limit: int = 120) -> str:
    single = " ".join(text.split())
    if len(single) <= limit:
        return single
    return single[: max(1, limit - 3)].rstrip() + "..."


def shorten_path(path_str: str, root: Path = ROOT) -> str:
    """Render a file path cleanly relative to repo root (or basename if outside/deep)."""
    if not path_str:
        return ""
    try:
        p = Path(path_str)
        if p.is_absolute():
            try:
                rel = p.relative_to(root).as_posix()
                return rel if len(rel) <= 52 else p.name
            except ValueError:
                return p.name if len(path_str) > 52 else path_str
        return path_str if len(path_str) <= 52 else p.name
    except Exception:
        return _compact(path_str, 52)


def _display_monitor_path(path: Path) -> str:
    try:
        return path.resolve().relative_to(ROOT.resolve()).as_posix()
    except ValueError:
        return str(path)


def format_tool_use(name: str, tool_input: dict[str, Any] | None, root: Path = ROOT) -> str:
    """Format a Claude `tool_use` block into a concise single-line log summary."""
    inp = tool_input if isinstance(tool_input, dict) else {}
    if name == "Bash":
        cmd = str(inp.get("command") or "").strip()
        return f"BASH {_compact(cmd, 110)}" if cmd else "BASH (empty)"
    if name in _FILE_PATH_TOOLS:
        fp = str(inp.get("file_path") or inp.get("path") or inp.get("notebook_path") or "").strip()
        short = shorten_path(fp, root)
        return f"TOOL {name} {short}".strip()
    if name in ("Glob", "Grep"):
        pat = str(inp.get("pattern") or "").strip()
        where = str(inp.get("path") or "").strip()
        suffix = f" in {shorten_path(where, root)}" if where else ""
        return f"TOOL {name} {_compact(pat, 72)}{suffix}".strip()
    for key in ("description", "query", "url", "path", "pattern", "prompt"):
        val = inp.get(key)
        if isinstance(val, str) and val.strip():
            return f"TOOL {name} {_compact(val, 90)}"
    return f"TOOL {name}"


def _extract_cost(event: dict[str, Any]) -> float | None:
    for key in ("total_cost_usd", "cost_usd"):
        raw = event.get(key)
        if isinstance(raw, (int, float)) and not isinstance(raw, bool):
            return float(raw)
    return None


def _extract_text_from_tool_result(content: Any) -> str:
    if isinstance(content, str):
        return _compact(content, 110)
    if isinstance(content, list):
        parts: list[str] = []
        for item in content:
            if isinstance(item, dict) and isinstance(item.get("text"), str):
                parts.append(item["text"])
            elif isinstance(item, str):
                parts.append(item)
        if parts:
            return _compact(" ".join(parts), 110)
    return ""


def parse_stream_event(
    event: dict[str, Any],
    *,
    root: Path = ROOT,
) -> list[tuple[str, dict[str, Any]]]:
    """Parse one `stream-json` event dict into `(log_message, meta)` entries."""
    out: list[tuple[str, dict[str, Any]]] = []
    etype = event.get("type")
    session_id = event.get("session_id") if isinstance(event.get("session_id"), str) else None

    if etype == "system":
        subtype = str(event.get("subtype") or "")
        if subtype == "init":
            model = str(event.get("model") or "")
            parts = ["INIT"]
            if model:
                parts.append(f"model={model}")
            if session_id:
                parts.append(f"session={session_id}")
            out.append((" ".join(parts), {"kind": "init", "session_id": session_id, "model": model}))
        elif subtype == "compact_boundary":
            out.append(("COMPACT context compacted", {"kind": "system", "session_id": session_id}))
        elif subtype:
            out.append((f"SYS {subtype}", {"kind": "system", "session_id": session_id}))
        return out

    if etype == "assistant":
        msg = event.get("message")
        msg_id = msg.get("id") if isinstance(msg, dict) and isinstance(msg.get("id"), str) else None
        content = msg.get("content") if isinstance(msg, dict) else None
        if not isinstance(content, list):
            return out
        emitted_turn = False
        for block in content:
            if not isinstance(block, dict):
                continue
            btype = block.get("type")
            if btype == "tool_use":
                tname = str(block.get("name") or "unknown")
                line = format_tool_use(tname, block.get("input"), root=root)
                out.append(
                    (
                        line,
                        {
                            "kind": "tool_use",
                            "session_id": session_id,
                            "message_id": msg_id,
                            "count_turn": not emitted_turn,
                        },
                    )
                )
                emitted_turn = True
            elif btype == "text":
                text = str(block.get("text") or "").strip()
                if text:
                    out.append(
                        (
                            f"NOTE {_compact(text, 130)}",
                            {
                                "kind": "note",
                                "session_id": session_id,
                                "message_id": msg_id,
                                "count_turn": not emitted_turn,
                            },
                        )
                    )
                    emitted_turn = True
        return out

    if etype == "user":
        msg = event.get("message")
        content = msg.get("content") if isinstance(msg, dict) else None
        if isinstance(content, list):
            for block in content:
                if isinstance(block, dict) and block.get("type") == "tool_result" and block.get("is_error"):
                    snippet = _extract_text_from_tool_result(block.get("content"))
                    line = f"TOOL_ERR {snippet}" if snippet else "TOOL_ERR tool returned error"
                    out.append((line, {"kind": "tool_error", "session_id": session_id}))
        return out

    if etype == "result":
        subtype = str(event.get("subtype") or ("error" if event.get("is_error") else "success"))
        is_error = bool(event.get("is_error")) or subtype != "success"
        num_turns = event.get("num_turns")
        turns_val = int(num_turns) if isinstance(num_turns, int) and not isinstance(num_turns, bool) else None
        cost_val = _extract_cost(event)
        res_text = event.get("result") if isinstance(event.get("result"), str) else ""
        errors_list = event.get("errors") if isinstance(event.get("errors"), list) else []
        err_msg = "; ".join(str(e) for e in errors_list if e) if errors_list else (res_text if is_error else "")
        out.append(
            (
                "",
                {
                    "kind": "result",
                    "subtype": subtype,
                    "is_error": is_error,
                    "num_turns": turns_val,
                    "cost_usd": cost_val,
                    "session_id": session_id,
                    "result_text": res_text,
                    "error_text": _compact(err_msg, 180) if err_msg else "",
                },
            )
        )
        return out

    if etype == "rate_limit_event":
        info = event.get("rate_limit_info")
        status = info.get("status") if isinstance(info, dict) else ""
        if status and status != "allowed":
            out.append((f"RATE_LIMIT status={status}", {"kind": "rate_limit", "session_id": session_id}))
        return out

    return out


def resolve_run_config(
    *,
    job: str,
    resume: bool,
    model: str | None,
    effort: str | None,
    allowed_tools: str | None,
    logs_dir: Path = DEFAULT_LOGS_DIR,
) -> tuple[str, str, str, str | None, dict[str, Any] | None]:
    """Resolve `(model, effort, allowed_tools, resume_session_id, prior_state)`.

    On `--resume`, locks `model`, `effort`, and `allowed_tools` strictly to the
    saved state to prevent Opus 5.6 400 thinking-block/conversation mismatches.
    """
    prior = load_state(job, logs_dir)
    if not resume:
        eff = effort if effort is not None else DEFAULT_EFFORT
        if eff not in VALID_EFFORTS:
            raise ValueError(f"Invalid --effort {eff!r}; expected one of {', '.join(VALID_EFFORTS)}")
        return (
            model if model is not None else DEFAULT_MODEL,
            eff,
            allowed_tools if allowed_tools is not None else DEFAULT_ALLOWED_TOOLS,
            None,
            prior,
        )

    if prior is None:
        raise ValueError(
            f"Cannot --resume job {job!r}: no saved state found at {state_path(job, logs_dir)}"
        )
    sess_id = prior.get("session_id")
    if not isinstance(sess_id, str) or not sess_id.strip():
        raise ValueError(
            f"Cannot --resume job {job!r}: saved state has no session_id (initial run failed before init)"
        )

    locked_model = str(prior.get("model") or DEFAULT_MODEL)
    locked_effort = str(prior.get("effort") or DEFAULT_EFFORT)
    locked_tools = str(prior.get("allowed_tools") or DEFAULT_ALLOWED_TOOLS)

    mismatches: list[str] = []
    if model is not None and model != locked_model:
        mismatches.append(f"--model {model!r} != locked {locked_model!r}")
    if effort is not None and effort != locked_effort:
        mismatches.append(f"--effort {effort!r} != locked {locked_effort!r}")
    if allowed_tools is not None and allowed_tools != locked_tools:
        mismatches.append(f"--allowed-tools {allowed_tools!r} != locked {locked_tools!r}")
    if mismatches:
        joined = "; ".join(mismatches)
        raise ValueError(
            f"Refusing --resume for job {job!r}: {joined}. "
            "Opus 5.6 requires identical model, effort, and allowedTools across --resume calls "
            "(omit those flags on --resume to inherit locked values automatically)."
        )

    return locked_model, locked_effort, locked_tools, sess_id.strip(), prior


def build_claude_cmd(
    *,
    claude_bin: str,
    job: str,
    prompt_text: str,
    model: str,
    effort: str,
    allowed_tools: str,
    max_budget_usd: float,
    resume_session_id: str | None = None,
) -> list[str]:
    """Build the verified Claude Code 2.1.357 headless CLI argv."""
    safe_prompt = f"\n{prompt_text}" if prompt_text.startswith("-") else prompt_text
    cmd = [claude_bin]
    if resume_session_id:
        cmd.extend(["--resume", resume_session_id])
    cmd.extend(
        [
            "-p",
            safe_prompt,
            "--model",
            model,
            "--effort",
            effort,
            "--output-format",
            "stream-json",
            "--verbose",
            "--name",
            job,
            "--allowedTools",
            allowed_tools,
            "--max-budget-usd",
            f"{max_budget_usd:.2f}",
        ]
    )
    return cmd


class _LiveLogger:
    """Line-flushed dual writer for `logs/claude/<job>.log` and `logs/claude/latest.log`."""

    def __init__(self, job_file: Path, latest_file: Path, *, now_fn: Callable[[], datetime]) -> None:
        self._now_fn = now_fn
        self._lock = threading.Lock()
        job_file.parent.mkdir(parents=True, exist_ok=True)
        if latest_file.is_symlink():
            latest_file.unlink()
        self._job_fh = job_file.open("a", encoding="utf-8", buffering=1)
        self._latest_fh = latest_file.open("w", encoding="utf-8", buffering=1)

    def write(self, message: str) -> str:
        stamp = self._now_fn().strftime("%H:%M:%S")
        line = f"[{stamp}] {message}"
        with self._lock:
            self._job_fh.write(line + "\n")
            self._job_fh.flush()
            self._latest_fh.write(line + "\n")
            self._latest_fh.flush()
        return line

    def close(self) -> None:
        with self._lock:
            self._job_fh.close()
            self._latest_fh.close()


def _load_prompt(prompt: str | None, prompt_file: str | None) -> str:
    if prompt is not None and prompt_file is not None:
        raise ValueError("Specify either --prompt or --prompt-file, not both")
    if prompt is None and prompt_file is None:
        raise ValueError("Must specify --prompt or --prompt-file")
    if prompt is not None:
        if not prompt.strip():
            raise ValueError("--prompt must not be empty")
        return prompt
    p = Path(prompt_file or "")
    if not p.is_file():
        raise ValueError(f"--prompt-file not found: {p}")
    text = p.read_text(encoding="utf-8")
    if not text.strip():
        raise ValueError(f"--prompt-file is empty: {p}")
    return text


def cmd_run(
    args: argparse.Namespace,
    *,
    logs_dir: Path | None = None,
    popen_factory: Callable[..., Any] = subprocess.Popen,
    now_fn: Callable[[], datetime] | None = None,
    monotonic_fn: Callable[[], float] = time.monotonic,
) -> int:
    """Execute a headless Claude Code worker with live NDJSON streaming & state persistence."""
    log_root = logs_dir if logs_dir is not None else Path(args.logs_dir)
    clock = now_fn if now_fn is not None else (lambda: datetime.now().astimezone())

    try:
        job = validate_job_name(args.job)
        prompt_text = _load_prompt(args.prompt, args.prompt_file)
        if args.max_budget_usd <= 0:
            raise ValueError("--max-budget-usd must be > 0")
        model, effort, allowed_tools, resume_sid, prior = resolve_run_config(
            job=job,
            resume=bool(args.resume),
            model=args.model,
            effort=args.effort,
            allowed_tools=args.allowed_tools,
            logs_dir=log_root,
        )
    except ValueError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2

    claude_bin = resolve_claude_bin(args.claude_bin)
    cmd = build_claude_cmd(
        claude_bin=claude_bin,
        job=job,
        prompt_text=prompt_text,
        model=model,
        effort=effort,
        allowed_tools=allowed_tools,
        max_budget_usd=args.max_budget_usd,
        resume_session_id=resume_sid,
    )

    job_log = log_path(job, log_root)
    latest_log = latest_log_path(log_root)
    logger = _LiveLogger(job_log, latest_log, now_fn=clock)

    prior_turns = int(prior.get("turns") or 0) if (args.resume and prior) else 0
    prior_cost = float(prior.get("total_cost_usd") or prior.get("cost_usd") or 0.0) if (args.resume and prior) else 0.0
    prior_elapsed = float(prior.get("total_elapsed_s") or prior.get("elapsed_s") or 0.0) if (args.resume and prior) else 0.0
    prior_runs = int(prior.get("runs") or 0) if (args.resume and prior) else 0

    now_iso = clock().isoformat(timespec="seconds")
    run_t0 = monotonic_fn()
    state_lock = threading.Lock()
    state: dict[str, Any] = {
        "job": job,
        "session_id": resume_sid or "",
        "model": model,
        "effort": effort,
        "allowed_tools": allowed_tools,
        "max_budget_usd": round(float(args.max_budget_usd), 2),
        "status": "running",
        "turns": prior_turns,
        "last_run_turns": 0,
        "runs": prior_runs + 1,
        "cost_usd": round(prior_cost, 6),
        "total_cost_usd": round(prior_cost, 6),
        "last_run_cost_usd": 0.0,
        "started_at": (prior.get("started_at") if (args.resume and prior and prior.get("started_at")) else now_iso),
        "run_started_at": now_iso,
        "updated_at": now_iso,
        "elapsed_s": 0.0,
        "total_elapsed_s": round(prior_elapsed, 2),
        "pid": None,
        "exit_code": None,
        "last_action": "RESUME" if resume_sid else "START",
        "last_error": None,
        "log_file": _display_monitor_path(job_log),
    }

    def _persist() -> None:
        elapsed_now = max(0.0, monotonic_fn() - run_t0)
        state["updated_at"] = clock().isoformat(timespec="seconds")
        state["elapsed_s"] = round(elapsed_now, 2)
        state["total_elapsed_s"] = round(prior_elapsed + elapsed_now, 2)
        save_state(job, state, log_root)

    if resume_sid:
        logger.write(
            f"RESUME job={job} session={resume_sid} model={model} effort={effort} "
            f"budget=${args.max_budget_usd:.2f}"
        )
    else:
        logger.write(
            f"START job={job} model={model} effort={effort} budget=${args.max_budget_usd:.2f}"
        )

    monitor_hint = f"Monitor live: tail -f {_display_monitor_path(job_log)}"
    print(monitor_hint, flush=True)
    with state_lock:
        _persist()

    cwd = str(Path(args.cwd).resolve()) if args.cwd else str(ROOT)
    try:
        proc = popen_factory(
            cmd,
            cwd=cwd,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
            bufsize=1,
        )
    except OSError as exc:
        err_msg = f"Failed to launch {claude_bin!r}: {exc}"
        logger.write(f"FAIL {err_msg}")
        with state_lock:
            state["status"] = "failed"
            state["exit_code"] = 127
            state["last_action"] = "FAIL launch error"
            state["last_error"] = err_msg
            _persist()
        logger.close()
        print(f"ERROR: {err_msg}", file=sys.stderr)
        return 127

    with state_lock:
        state["pid"] = getattr(proc, "pid", None)
        _persist()

    stderr_lines: list[str] = []

    def _drain_stderr() -> None:
        stream = getattr(proc, "stderr", None)
        if stream is None:
            return
        for raw_err in stream:
            cleaned = raw_err.rstrip("\r\n")
            if not cleaned:
                continue
            stderr_lines.append(cleaned)
            logger.write(f"STDERR {_compact(cleaned, 160)}")

    stderr_thread = threading.Thread(target=_drain_stderr, name=f"claude-stderr-{job}", daemon=True)
    stderr_thread.start()

    seen_msg_ids: set[str] = set()
    live_turns = 0
    result_meta: dict[str, Any] | None = None
    interrupted = False

    try:
        stdout_stream = getattr(proc, "stdout", None)
        if stdout_stream is not None:
            for raw_line in stdout_stream:
                line = raw_line.strip()
                if not line:
                    continue
                try:
                    event = json.loads(line)
                except json.JSONDecodeError:
                    logger.write(f"RAW {_compact(line, 160)}")
                    continue
                if not isinstance(event, dict):
                    logger.write(f"RAW {_compact(line, 160)}")
                    continue

                parsed = parse_stream_event(event, root=ROOT)
                for text_line, meta in parsed:
                    kind = meta.get("kind")
                    sid = meta.get("session_id")
                    with state_lock:
                        if sid and not state["session_id"]:
                            state["session_id"] = sid
                        elif sid:
                            state["session_id"] = sid

                        if kind == "result":
                            result_meta = meta
                        else:
                            if meta.get("count_turn"):
                                mid = meta.get("message_id")
                                if not mid or mid not in seen_msg_ids:
                                    if mid:
                                        seen_msg_ids.add(mid)
                                    live_turns += 1
                                    state["last_run_turns"] = live_turns
                                    state["turns"] = prior_turns + live_turns
                            if text_line:
                                logger.write(text_line)
                                state["last_action"] = _compact(text_line, 90)
                            _persist()
        returncode = int(proc.wait())
    except KeyboardInterrupt:
        interrupted = True
        try:
            proc.terminate()
            proc.wait(timeout=5)
        except Exception:
            try:
                proc.kill()
            except Exception:
                pass
        returncode = 130
    finally:
        stderr_thread.join(timeout=2.0)

    with state_lock:
        state["exit_code"] = returncode
        final_sid = state["session_id"]

        if interrupted:
            state["status"] = "interrupted"
            state["last_action"] = "INTERRUPTED"
            state["last_error"] = "Interrupted by KeyboardInterrupt"
            logger.write(f"INTERRUPTED session={final_sid or 'unknown'}")
            _persist()
            logger.close()
            print(f"Interrupted job '{job}' (session={final_sid or 'unknown'}).", file=sys.stderr)
            return 130

        if result_meta is not None:
            run_turns = result_meta["num_turns"] if result_meta["num_turns"] is not None else live_turns
            run_cost = result_meta["cost_usd"] if result_meta["cost_usd"] is not None else 0.0
            total_turns = prior_turns + run_turns
            total_cost = round(prior_cost + run_cost, 6)
            state["last_run_turns"] = run_turns
            state["turns"] = total_turns
            state["last_run_cost_usd"] = round(run_cost, 6)
            state["total_cost_usd"] = total_cost
            state["cost_usd"] = total_cost

            res_text = result_meta.get("result_text") or ""
            if res_text:
                result_path(job, log_root).write_text(res_text.rstrip() + "\n", encoding="utf-8")

            subtype = str(result_meta.get("subtype") or "unknown")
            is_err = bool(result_meta.get("is_error")) or returncode != 0
            cost_part = (
                f"cost=${run_cost:.2f} total=${total_cost:.2f}"
                if prior_cost > 0
                else f"cost=${run_cost:.2f}"
            )
            turns_part = (
                f"turns={run_turns} total_turns={total_turns}"
                if prior_turns > 0
                else f"turns={run_turns}"
            )

            if not is_err:
                state["status"] = "done"
                state["last_error"] = None
                done_line = f"DONE {turns_part} {cost_part} session={final_sid}"
                state["last_action"] = _compact(done_line, 90)
                logger.write(done_line)
                _persist()
                logger.close()
                print(done_line, flush=True)
                return 0

            state["status"] = "budget_exceeded" if subtype == "error_max_budget_usd" else "failed"
            err_detail = result_meta.get("error_text") or (stderr_lines[-1] if stderr_lines else f"exit={returncode}")
            state["last_error"] = _compact(err_detail, 240)
            fail_line = f"FAIL subtype={subtype} {turns_part} {cost_part} session={final_sid} {_compact(err_detail, 100)}"
            state["last_action"] = _compact(fail_line, 90)
            logger.write(fail_line)
            _persist()
            logger.close()
            print(fail_line, file=sys.stderr)
            return returncode if returncode != 0 else 1

        # No `result` event received (abnormal termination or plain error)
        if returncode == 0:
            state["status"] = "done"
            state["last_error"] = None
            done_line = f"DONE turns={live_turns} cost=$0.00 session={final_sid}"
            state["last_action"] = _compact(done_line, 90)
            logger.write(done_line)
            _persist()
            logger.close()
            print(done_line, flush=True)
            return 0

        err_tail = _compact(stderr_lines[-1], 180) if stderr_lines else f"claude exited with code {returncode}"
        state["status"] = "failed"
        state["last_error"] = err_tail
        fail_line = f"FAIL exit={returncode} session={final_sid or 'unknown'} {err_tail}"
        state["last_action"] = _compact(fail_line, 90)
        logger.write(fail_line)
        _persist()
        logger.close()
        print(fail_line, file=sys.stderr)
        return returncode


def _compute_elapsed_display(state: dict[str, Any], now_dt: datetime) -> str:
    total_saved = float(state.get("total_elapsed_s") or state.get("elapsed_s") or 0.0)
    if state.get("status") == "running":
        run_started_raw = state.get("run_started_at") or state.get("started_at")
        if isinstance(run_started_raw, str) and run_started_raw:
            try:
                started_dt = datetime.fromisoformat(run_started_raw)
                if started_dt.tzinfo is None:
                    started_dt = started_dt.replace(tzinfo=timezone.utc)
                now_cmp = now_dt if now_dt.tzinfo is not None else now_dt.replace(tzinfo=timezone.utc)
                live_run = max(0.0, (now_cmp - started_dt).total_seconds())
                prior_part = max(0.0, total_saved - float(state.get("elapsed_s") or 0.0))
                return format_duration(prior_part + live_run)
            except ValueError:
                pass
    return format_duration(total_saved)


def cmd_status(
    args: argparse.Namespace,
    *,
    logs_dir: Path | None = None,
    now_fn: Callable[[], datetime] | None = None,
) -> int:
    """Display saved Claude worker job state(s) in a clean table."""
    log_root = logs_dir if logs_dir is not None else Path(args.logs_dir)
    clock = now_fn if now_fn is not None else (lambda: datetime.now().astimezone())

    states: list[dict[str, Any]] = []
    if args.job:
        try:
            job = validate_job_name(args.job)
        except ValueError as exc:
            print(f"ERROR: {exc}", file=sys.stderr)
            return 2
        st = load_state(job, log_root)
        if st is None:
            print(f"Job '{job}' not found in {log_root}", file=sys.stderr)
            return 1
        states.append(st)
    else:
        if log_root.is_dir():
            for p in sorted(log_root.glob("*.state.json")):
                try:
                    data = json.loads(p.read_text(encoding="utf-8"))
                except (OSError, json.JSONDecodeError):
                    continue
                if isinstance(data, dict):
                    states.append(data)

    if not states:
        print(f"No Claude worker jobs found in {log_root}.")
        return 0

    states.sort(key=lambda s: str(s.get("updated_at") or ""), reverse=True)
    now_dt = clock()

    headers = ("JOB", "SESSION_ID", "TURNS", "STATE", "ELAPSED", "TOTAL_COST_USD", "LAST_ACTION")
    rows: list[tuple[str, ...]] = []
    for st in states:
        sid = str(st.get("session_id") or "-")
        sid_short = sid if len(sid) <= 16 else sid[:16]
        cost = float(st.get("total_cost_usd") if st.get("total_cost_usd") is not None else (st.get("cost_usd") or 0.0))
        rows.append(
            (
                str(st.get("job") or "-"),
                sid_short,
                str(int(st.get("turns") or 0)),
                str(st.get("status") or "-"),
                _compute_elapsed_display(st, now_dt),
                f"${cost:.2f}",
                _compact(str(st.get("last_action") or "-"), 56),
            )
        )

    widths = [max(len(h), *(len(r[i]) for r in rows)) for i, h in enumerate(headers)]
    fmt = "  ".join(f"{{:<{w}}}" for w in widths)
    print(fmt.format(*headers))
    print(fmt.format(*("-" * w for w in widths)))
    for row in rows:
        print(fmt.format(*row))
    return 0


def cmd_tail(args: argparse.Namespace, *, logs_dir: Path | None = None) -> int:
    """Print the last N lines of `logs/claude/<job>.log` or `logs/claude/latest.log`."""
    log_root = logs_dir if logs_dir is not None else Path(args.logs_dir)
    if args.lines <= 0:
        print("ERROR: -n/--lines must be > 0", file=sys.stderr)
        return 2

    if args.job:
        try:
            job = validate_job_name(args.job)
        except ValueError as exc:
            print(f"ERROR: {exc}", file=sys.stderr)
            return 2
        target = log_path(job, log_root)
    else:
        target = latest_log_path(log_root)

    if not target.is_file():
        print(f"Log file not found: {target}", file=sys.stderr)
        return 1

    with target.open("r", encoding="utf-8", errors="replace") as fh:
        recent = deque((line.rstrip("\r\n") for line in fh), maxlen=args.lines)
    for line in recent:
        print(line)
    return 0


def build_parser() -> argparse.ArgumentParser:
    """Build the CLI argument parser for `tools/claude_worker.py`."""
    parser = argparse.ArgumentParser(
        prog="claude_worker.py",
        description="Live-monitored headless Claude Code 2.1.357 worker wrapper.",
    )
    parser.add_argument(
        "--logs-dir",
        default=str(DEFAULT_LOGS_DIR),
        help="Override state/log directory (default: logs/claude)",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_run = sub.add_parser("run", help="Launch or resume a headless Claude Code worker job.")
    p_run.add_argument("--job", required=True, help="Job slug (used for --name, log, and state files)")
    prompt_grp = p_run.add_mutually_exclusive_group(required=True)
    prompt_grp.add_argument("--prompt-file", default=None, help="Path to prompt markdown/text file")
    prompt_grp.add_argument("--prompt", default=None, help="Inline prompt text")
    p_run.add_argument(
        "--model",
        default=None,
        help=f"Claude model ID (default: {DEFAULT_MODEL}; locked automatically on --resume)",
    )
    p_run.add_argument(
        "--effort",
        default=None,
        choices=VALID_EFFORTS,
        help=f"Thinking effort (default: {DEFAULT_EFFORT}; locked automatically on --resume)",
    )
    p_run.add_argument(
        "--max-budget-usd",
        type=float,
        default=DEFAULT_MAX_BUDGET_USD,
        help=f"Per-invocation USD cap (default: {DEFAULT_MAX_BUDGET_USD:.2f})",
    )
    p_run.add_argument(
        "--allowed-tools",
        default=None,
        help=f"Comma-separated tool allowlist (default: {DEFAULT_ALLOWED_TOOLS}; locked on --resume)",
    )
    p_run.add_argument(
        "--resume",
        action="store_true",
        help="Resume saved session_id with exact locked model/effort/allowedTools",
    )
    p_run.add_argument("--claude-bin", default=None, help="Explicit path to claude CLI binary")
    p_run.add_argument("--cwd", default=None, help="Working directory for claude (default: repo root)")

    p_status = sub.add_parser("status", help="Show status table from logs/claude/*.state.json.")
    p_status.add_argument("--job", default=None, help="Filter to a single job slug")

    p_tail = sub.add_parser("tail", help="Show recent readable lines from a worker log.")
    p_tail.add_argument("--job", default=None, help="Job slug (default: logs/claude/latest.log)")
    p_tail.add_argument("-n", "--lines", type=int, default=40, help="Number of recent lines (default: 40)")

    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.command == "run":
        return cmd_run(args)
    if args.command == "status":
        return cmd_status(args)
    if args.command == "tail":
        return cmd_tail(args)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
