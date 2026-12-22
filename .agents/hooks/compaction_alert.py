#!/usr/bin/env python3
"""PreInvocation hook: 300k/400k/450k/500k watermarks, delegation & mission-pipeline checks, post-compaction re-hydration, and career state delta injection."""

from __future__ import annotations

import json
import os
from pathlib import Path
import re
import sys
from typing import Any

ROOT = Path(__file__).resolve().parent.parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
if str(ROOT / "tools") not in sys.path:
    sys.path.insert(0, str(ROOT / "tools"))

# Pre-compaction watermarks (paired with AGY_CLI_AUTO_COMPACT_OVERRIDE=700K crash pad):
# - Silent below 300k to avoid cache churn and anxious nagging.
# - One-shot heads-ups at 300k, 400k, and 450k (each mentioned once only — no repetitive footers).
# - Aggressive stop at 500k to write a lossless HANDOFF.md before stamina drops.
SOFT_TOKEN_LIMIT = 300_000
MID_TOKEN_LIMIT = 400_000
FINAL_TOKEN_LIMIT = 450_000
HARD_TOKEN_LIMIT = 500_000

# Flag single-turn context growth >= 35k tokens when no subagent was used (oops-delegation enforcement).
SPIKE_TOKEN_LIMIT = 35_000

# Whole-file write tools checked for un-delegated mission/blueprint creation in main-session turns.
_WRITE_TOOLS = frozenset({"write_file", "write_to_file"})
_WRITE_PATH_KEYS = ("Path", "path", "TargetFile", "target_file")


def _unquote_arg(raw: Any) -> str:
    if not isinstance(raw, str):
        return ""
    val = raw.strip()
    if len(val) >= 2 and val[0] == '"' and val[-1] == '"':
        try:
            decoded = json.loads(val)
            if isinstance(decoded, str):
                return decoded
        except Exception:
            return val[1:-1]
    return val


def _matched_pipeline_target(raw_path: str) -> str | None:
    """Return workspace-relative path if raw_path is an active mission script or docs/blueprints/*.json."""
    if not raw_path:
        return None
    norm = raw_path.replace("\\", "/")
    p = Path(norm)
    if p.is_absolute():
        try:
            rel = p.resolve().relative_to(ROOT.resolve()).as_posix()
        except Exception:
            return None
    else:
        rel = norm.lstrip("./")
    parts = rel.split("/")
    if parts[0] == "missions" and parts[-1].endswith(".py") and not parts[-1].startswith("_"):
        if len(parts) == 2:
            return rel
        if len(parts) == 3 and parts[1] != "archive" and not parts[1].startswith(("_", ".")):
            if not (ROOT / "missions" / parts[1] / "report.md").is_file():
                return rel
    if len(parts) == 3 and parts[0] == "docs" and parts[1] == "blueprints" and parts[2].endswith(".json"):
        return rel
    return None


def _inspect_transcript(transcript_path: Path) -> tuple[int, int, int, int, bool, list[str]]:
    """Return (checkpoints, latest_ctx_tokens, last_turn_id, last_turn_delta, last_turn_delegated, last_turn_direct_writes)."""
    checkpoints = 0
    latest_ctx_tokens = 0
    turn_id = 0
    cur_first: int | None = None
    cur_last: int | None = None
    cur_has_response = False
    cur_delegated = False
    cur_direct_writes: list[str] = []

    last_completed_turn = 0
    last_completed_delta = 0
    last_completed_delegated = False
    last_completed_direct_writes: list[str] = []

    def _close_turn() -> None:
        nonlocal last_completed_turn, last_completed_delta, last_completed_delegated, last_completed_direct_writes
        if cur_has_response:
            last_completed_turn = turn_id
            last_completed_delta = max(0, cur_last - cur_first) if (cur_first is not None and cur_last is not None) else 0
            last_completed_delegated = cur_delegated
            last_completed_direct_writes = list(dict.fromkeys(cur_direct_writes))

    with transcript_path.open("r", encoding="utf-8") as f:
        for line in f:
            if not ('"CHECKPOINT"' in line or '"PLANNER_RESPONSE"' in line or '"USER_INPUT"' in line):
                continue
            try:
                rec = json.loads(line)
            except Exception:
                continue
            rtype = rec.get("type")
            if rtype == "CHECKPOINT":
                checkpoints += 1
            elif rtype == "USER_INPUT":
                _close_turn()
                turn_id += 1
                cur_first = None
                cur_last = None
                cur_has_response = False
                cur_delegated = False
                cur_direct_writes = []
            elif rtype == "PLANNER_RESPONSE":
                cur_has_response = True
                inp = int(rec.get("input_tokens") or 0)
                cached = int(rec.get("cache_read_tokens") or 0)
                tot = inp + cached
                if tot > 0:
                    latest_ctx_tokens = tot
                    if cur_first is None:
                        cur_first = tot
                    cur_last = tot
                for tc in rec.get("tool_calls") or ():
                    if not isinstance(tc, dict):
                        continue
                    tname = tc.get("name")
                    if tname == "invoke_subagent":
                        cur_delegated = True
                    elif turn_id > 0 and tname in _WRITE_TOOLS:
                        args = tc.get("args")
                        if isinstance(args, dict):
                            for key in _WRITE_PATH_KEYS:
                                if key in args:
                                    matched = _matched_pipeline_target(_unquote_arg(args.get(key)))
                                    if matched:
                                        cur_direct_writes.append(matched)
                                    break

    _close_turn()
    return (
        checkpoints,
        latest_ctx_tokens,
        last_completed_turn,
        last_completed_delta,
        last_completed_delegated,
        last_completed_direct_writes,
    )


def _emit_steps(steps: list[tuple[str, str]]) -> None:
    if not steps:
        print("{}")
        return
    print(
        json.dumps(
            {
                "injectSteps": [
                    {
                        "systemMessage": {
                            "systemMessage": system_msg,
                            "metadata": {"user_markdown": user_md},
                        }
                    }
                    for system_msg, user_md in steps
                ]
            }
        )
    )


def _cursor_path(artifact_dir: str, conv_id: str) -> Path:
    safe_id = re.sub(r"[^a-zA-Z0-9_.-]+", "_", conv_id or "unknown").strip("_") or "unknown"
    return Path(artifact_dir) / "scratch" / f".state_cursor_{safe_id}.json"


def _write_cursor_atomic(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.parent / f".{path.name}.{os.getpid()}.tmp"
    try:
        tmp.write_text(json.dumps(payload), encoding="utf-8")
        os.replace(tmp, path)
    finally:
        if tmp.exists():
            try:
                tmp.unlink()
            except OSError:
                pass


def _check_career_delta(artifact_dir: str, conv_id: str, *, sync_only: bool = False) -> tuple[str, str] | None:
    """Fast-path (< 20 ms) career state freshness & delta check. Never raises."""
    try:
        from tools.career_state import compute_delta, get_career_state

        state = get_career_state(allow_sfs_refresh=True, probe_mc_url=None)
        curr = state.get("data")
        freshness = state.get("freshness") or {}
        cpath = _cursor_path(artifact_dir, conv_id)

        prev_rec: dict[str, Any] = {}
        if cpath.is_file():
            try:
                loaded = json.loads(cpath.read_text(encoding="utf-8"))
                if isinstance(loaded, dict):
                    prev_rec = loaded
            except Exception:
                prev_rec = {}

        if sync_only:
            if isinstance(curr, dict):
                _write_cursor_atomic(cpath, {"snapshot": curr, "stale_warned_newer_s": None})
            return None

        # If persistent.sfs is newer than cache and refresh failed, surface a one-shot stale alert.
        sfs_newer_s = float(freshness.get("sfs_newer_s") or 0.0)
        if freshness.get("status") == "stale" and sfs_newer_s > 0.5:
            warn_key = round(sfs_newer_s, 0)
            if prev_rec.get("stale_warned_newer_s") == warn_key:
                return None
            _write_cursor_atomic(
                cpath,
                {
                    "snapshot": prev_rec.get("snapshot"),
                    "stale_warned_newer_s": warn_key,
                },
            )
            reason = str(freshness.get("reason") or "refresh failed")
            msg = f"[STATE: STALE | persistent.sfs is {sfs_newer_s:.0f}s newer than cache ({reason})]"
            return msg, f"**[STATE: STALE]** `persistent.sfs` is {sfs_newer_s:.0f}s newer than cache ({reason})."

        if not isinstance(curr, dict):
            return None

        prev_snap = prev_rec.get("snapshot") if isinstance(prev_rec.get("snapshot"), dict) else None
        delta = compute_delta(prev_snap, curr)
        if delta is None:
            return None

        _write_cursor_atomic(cpath, {"snapshot": curr, "stale_warned_newer_s": None})
        first_line = delta.splitlines()[0]
        return delta, f"**{first_line}**"
    except Exception:
        return None


def main() -> None:
    try:
        payload = json.load(sys.stdin)
    except Exception:
        print("{}")
        return

    # Only check once at the start of each user turn.
    if payload.get("invocationNum", 0) != 0:
        print("{}")
        return

    transcript_raw = payload.get("transcriptPath")
    conv_id = payload.get("conversationId") or "unknown"
    artifact_dir = payload.get("artifactDirectoryPath")
    if not transcript_raw or not artifact_dir:
        print("{}")
        return

    transcript_path = Path(transcript_raw)
    if not transcript_path.exists():
        print("{}")
        return

    try:
        (
            checkpoints,
            ctx_tokens,
            last_turn,
            last_delta,
            last_delegated,
            last_direct_writes,
        ) = _inspect_transcript(transcript_path)
    except Exception:
        print("{}")
        return

    state_path = Path(artifact_dir) / "scratch" / ".compaction_alert_state.json"
    state: dict[str, dict[str, int]] = {}
    if state_path.exists():
        try:
            raw_state = json.loads(state_path.read_text(encoding="utf-8"))
            if isinstance(raw_state, dict):
                for k, v in raw_state.items():
                    if isinstance(v, dict):
                        state[k] = {
                            "checkpoints": int(v.get("checkpoints", 0)),
                            "warn_tier": int(v.get("warn_tier", 0)),
                            "last_spike_turn": int(v.get("last_spike_turn", 0)),
                            "last_workflow_turn": int(v.get("last_workflow_turn", 0)),
                        }
                    elif isinstance(v, int):
                        state[k] = {
                            "checkpoints": v,
                            "warn_tier": 0,
                            "last_spike_turn": 0,
                            "last_workflow_turn": 0,
                        }
        except Exception:
            state = {}

    entry = state.get(
        conv_id,
        {"checkpoints": 0, "warn_tier": 0, "last_spike_turn": 0, "last_workflow_turn": 0},
    )
    last_checkpoints = entry["checkpoints"]
    warn_tier = entry["warn_tier"]
    last_spike_turn = entry["last_spike_turn"]
    last_workflow_turn = entry["last_workflow_turn"]

    def _save_state(cp: int, tier: int, spike_turn: int, workflow_turn: int) -> None:
        state[conv_id] = {
            "checkpoints": cp,
            "warn_tier": tier,
            "last_spike_turn": spike_turn,
            "last_workflow_turn": workflow_turn,
        }
        try:
            state_path.parent.mkdir(parents=True, exist_ok=True)
            state_path.write_text(json.dumps(state), encoding="utf-8")
        except Exception:
            pass

    # 1. Post-compaction fallback: re-inject deterministic FSW + workspace brief.
    if checkpoints > last_checkpoints:
        _save_state(checkpoints, 0, last_turn, last_turn)
        brief = ""
        try:
            from session_brief import build_brief

            brief = "\n\n" + build_brief(include_handoff=True, full_handoff=False)
        except Exception:
            brief = ""

        if checkpoints >= 2:
            policy_note = (
                f"Context compaction occurred again (checkpoint #{checkpoints}). "
                "Begin your reply with [COMPACTED], rely ONLY on the freshly re-injected brief below "
                "(never guess FSW signatures or file state from the compressed summary), and strongly "
                "recommend updating HANDOFF.md + starting a fresh session immediately after this turn."
            )
            user_md = (
                f"**[COMPACTED #{checkpoints}]** Multiple compactions degrade session stamina. "
                "FSW codemap & workspace state were re-injected as a safety net — update `HANDOFF.md`, "
                "commit, and start a fresh session immediately."
            )
        else:
            policy_note = (
                f"Context compaction just occurred (checkpoint #{checkpoints}). "
                "Begin your reply with [COMPACTED]. Authoritative FSW signatures, behavioral invariants, "
                "and workspace state are re-injected below so you can finish an active atomic step safely "
                "without guessing from the compressed summary. At the next safe checkpoint (before starting "
                "a new mission or design block), offer to update HANDOFF.md so the user can start a fresh session."
            )
            user_md = (
                f"**[COMPACTED #{checkpoints}]** Re-injected deterministic FSW codemap & workspace state. "
                "Safe to finish the current atomic step; update `HANDOFF.md` and start a fresh session "
                "at the next clean checkpoint."
            )
        # Compaction brief already contains fresh Career State; sync cursor without duplicate delta.
        _check_career_delta(artifact_dir, conv_id, sync_only=True)
        _emit_steps([(policy_note + brief, user_md)])
        return

    steps: list[tuple[str, str]] = []
    new_tier = warn_tier
    new_spike_turn = last_spike_turn
    new_workflow_turn = last_workflow_turn
    watermark_fired = False

    # 2. Tier 4 — Hard pre-compaction watermark (500k): aggressive stop to author a lossless HANDOFF.md.
    if ctx_tokens >= HARD_TOKEN_LIMIT and warn_tier < 4:
        new_tier = 4
        new_spike_turn = last_turn
        watermark_fired = True
        k_tok = ctx_tokens // 1000
        steps.append(
            (
                f"HARD CONTEXT STOP: Context has reached ~{k_tok}k tokens (hard limit: {HARD_TOKEN_LIMIT // 1000}k). "
                "Do NOT start new missions, launches, or multi-step work in this session. Answer only what is strictly "
                "needed right now, then immediately propose updating HANDOFF.md from lossless context, committing, "
                "and starting a fresh session.",
                f"**[CONTEXT ~{k_tok}k — HARD LIMIT {HARD_TOKEN_LIMIT // 1000}k]** Stop new work here. "
                "Write a lossless `HANDOFF.md`, commit, and start a fresh session now.",
            )
        )

    # 3. Tier 3 — Final heads-up (450k): 50k remaining before hard stop.
    elif ctx_tokens >= FINAL_TOKEN_LIMIT and warn_tier < 3:
        new_tier = 3
        new_spike_turn = last_turn
        watermark_fired = True
        k_tok = ctx_tokens // 1000
        steps.append(
            (
                f"FINAL CONTEXT HEADS-UP: Context has reached ~{k_tok}k tokens (only ~{max(0, (HARD_TOKEN_LIMIT - ctx_tokens) // 1000)}k "
                f"below the {HARD_TOKEN_LIMIT // 1000}k hard stop). Finish the active step normally, and add a brief one-line "
                "heads-up at the end of THIS reply ONLY that we are at 450k and should wrap up / write HANDOFF.md at the next "
                "clean boundary. Do NOT repeat the reminder on subsequent turns — the hook will handle the 500k hard stop automatically.",
                f"**[CONTEXT ~{k_tok}k — FINAL HEADS-UP]** ~50k below the {HARD_TOKEN_LIMIT // 1000}k hard stop. "
                "Wrap up the active step and plan a clean `HANDOFF.md` + fresh session next.",
            )
        )

    # 4. Tier 2 — Second heads-up (400k).
    elif ctx_tokens >= MID_TOKEN_LIMIT and warn_tier < 2:
        new_tier = 2
        new_spike_turn = last_turn
        watermark_fired = True
        k_tok = ctx_tokens // 1000
        steps.append(
            (
                f"Context has reached ~{k_tok}k tokens (400k checkpoint; final heads-up at 450k, hard stop at 500k). "
                "Finish the active task normally, and add a brief one-line note at the end of THIS reply ONLY that context "
                "crossed 400k so we should plan a clean handoff soon. Do NOT repeat the reminder on subsequent turns.",
                f"**[CONTEXT ~{k_tok}k]** Crossed 400k — finish active work and plan a clean handoff soon "
                "(final heads-up at 450k, hard stop at 500k).",
            )
        )

    # 5. Tier 1 — Soft watermark (300k): passive one-shot heads-up.
    elif ctx_tokens >= SOFT_TOKEN_LIMIT and warn_tier < 1:
        new_tier = 1
        new_spike_turn = last_turn
        watermark_fired = True
        k_tok = ctx_tokens // 1000
        steps.append(
            (
                f"Context has reached ~{k_tok}k tokens (soft threshold: 300k; next heads-up at 400k, hard stop at 500k). "
                "Do NOT refuse or interrupt the current task — finish it normally. Add a brief one-line note at the end of "
                "THIS reply ONLY that context passed 300k so we should hand off before starting a new major mission. "
                "Do NOT repeat this reminder on subsequent turns — the hook tracks 400k/450k/500k automatically.",
                f"**[CONTEXT ~{k_tok}k]** Finish the active task normally, then hand off before the next major mission "
                "(next heads-up at 400k, hard stop at 500k).",
            )
        )

    # 6. Mission pipeline notice: main-session turn wrote missions/*.py or docs/blueprints/*.json without invoke_subagent.
    workflow_fired = False
    if last_turn > 0 and last_turn > last_workflow_turn and not last_delegated and last_direct_writes:
        workflow_fired = True
        new_workflow_turn = last_turn
        new_spike_turn = max(new_spike_turn, last_turn)
        files_str = ", ".join(f"`{p}`" for p in last_direct_writes)
        steps.append(
            (
                f"WORKFLOW NOTICE: The previous main-session turn wrote {files_str} directly without calling "
                "`invoke_subagent`. Per AGENTS.md Rule 9 and the `oops-delegation` skill, mission scripts and "
                "craft blueprints follow the standard 6-stage pipeline (`Recon` -> `Craft Blueprint` -> "
                "`Mission Author` -> `Pre-Flight Auditor` -> `Operator Rollout Briefing` -> "
                "`Post-Flight Debrief & Commit Gate`).",
                f"**[WORKFLOW NOTICE]** Direct write to {files_str} without `invoke_subagent` — "
                "mission scripts and blueprints follow the standard `oops-delegation` pipeline "
                "(`Craft Blueprint` / `Mission Author` + `Pre-Flight Auditor` before rollout).",
            )
        )

    # 7. Single-turn un-delegated context-spike check (oops-delegation).
    if (
        not watermark_fired
        and not workflow_fired
        and last_turn > 0
        and last_turn > last_spike_turn
        and not last_delegated
        and last_delta >= SPIKE_TOKEN_LIMIT
    ):
        new_spike_turn = last_turn
        k_delta = last_delta // 1000
        steps.append(
            (
                f"DELEGATION CHECK: The previous turn added ~{k_delta}k tokens directly to main context without "
                "invoking a subagent. Per AGENTS.md and the `oops-delegation` skill, route missions through the "
                "6-stage pipeline (`Recon` -> `Craft Blueprint` -> `Mission Author` -> `Pre-Flight Auditor` -> "
                "`Operator Rollout Briefing` -> `Post-Flight Debrief & Commit Gate`) and delegate log forensics, "
                "mod/part audits, archive surveys, and multi-file FSW/tools work to `research` or `self` subagents.",
                f"**[CONTEXT SPIKE +{k_delta}k]** Previous turn grew main context by ~{k_delta}k tokens without "
                "delegating — use `oops-delegation` subagents for missions, log forensics, audits, and multi-file work.",
            )
        )

    if new_tier != warn_tier or new_spike_turn != last_spike_turn or new_workflow_turn != last_workflow_turn:
        _save_state(checkpoints, new_tier, new_spike_turn, new_workflow_turn)

    # 8. Fast-path career state delta injection (0 extra bytes when unchanged).
    delta_step = _check_career_delta(artifact_dir, conv_id, sync_only=False)
    if delta_step is not None:
        steps.append(delta_step)

    _emit_steps(steps)


if __name__ == "__main__":
    main()
