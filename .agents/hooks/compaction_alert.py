#!/usr/bin/env python3
"""PreInvocation hook: pre-compaction token watermarks + post-compaction FSW brief re-hydration."""

from __future__ import annotations

import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT / "tools"))

# Pre-compaction watermarks tuned for agy 1.5.30's 512k server auto-compact default
# (keeps session stamina sharp while leaving generous room for 1-2 full missions).
# Hook stays completely silent below SOFT_TOKEN_LIMIT to avoid cache churn and anxious nagging.
SOFT_TOKEN_LIMIT = 280_000
HARD_TOKEN_LIMIT = 380_000


def _inspect_transcript(transcript_path: Path) -> tuple[int, int]:
    """Return (checkpoint_count, latest_context_tokens) from transcript.jsonl."""
    checkpoints = 0
    latest_ctx_tokens = 0
    with transcript_path.open("r", encoding="utf-8") as f:
        for line in f:
            has_cp = '"CHECKPOINT"' in line
            has_pr = '"PLANNER_RESPONSE"' in line
            if not (has_cp or has_pr):
                continue
            try:
                rec = json.loads(line)
            except Exception:
                continue
            rtype = rec.get("type")
            if rtype == "CHECKPOINT":
                checkpoints += 1
            elif rtype == "PLANNER_RESPONSE":
                inp = int(rec.get("input_tokens") or 0)
                cached = int(rec.get("cache_read_tokens") or 0)
                if inp + cached > 0:
                    latest_ctx_tokens = inp + cached
    return checkpoints, latest_ctx_tokens


def _emit_step(system_msg: str, user_md: str) -> None:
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
                ]
            }
        )
    )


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
        checkpoints, ctx_tokens = _inspect_transcript(transcript_path)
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
                        }
                    elif isinstance(v, int):
                        state[k] = {"checkpoints": v, "warn_tier": 0}
        except Exception:
            state = {}

    entry = state.get(conv_id, {"checkpoints": 0, "warn_tier": 0})
    last_checkpoints = entry["checkpoints"]
    warn_tier = entry["warn_tier"]

    def _save_state(cp: int, tier: int) -> None:
        state[conv_id] = {"checkpoints": cp, "warn_tier": tier}
        try:
            state_path.parent.mkdir(parents=True, exist_ok=True)
            state_path.write_text(json.dumps(state), encoding="utf-8")
        except Exception:
            pass

    # 1. Post-compaction fallback: re-inject deterministic FSW + workspace brief.
    if checkpoints > last_checkpoints:
        _save_state(checkpoints, 0)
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
        _emit_step(policy_note + brief, user_md)
        return

    # 2. Hard pre-compaction watermark: author a lossless HANDOFF.md before auto-compact triggers.
    if ctx_tokens >= HARD_TOKEN_LIMIT and warn_tier < 2:
        _save_state(checkpoints, 2)
        k_tok = ctx_tokens // 1000
        _emit_step(
            f"Context has reached ~{k_tok}k tokens (hard pre-compaction threshold: {HARD_TOKEN_LIMIT // 1000}k, "
            "well ahead of agy's 512k auto-compact default to protect session stamina). Address the user's current "
            "request concisely, then advise updating HANDOFF.md now from full lossless context, committing, and "
            "starting a fresh session.",
            f"**[CONTEXT ~{k_tok}k / 512k]** Hard stamina/pre-compaction watermark reached. "
            "Update `HANDOFF.md` from lossless context now, commit, and start a fresh session.",
        )
        return

    # 3. Soft watermark: passive heads-up, do not interrupt active work.
    if ctx_tokens >= SOFT_TOKEN_LIMIT and warn_tier < 1:
        _save_state(checkpoints, 1)
        k_tok = ctx_tokens // 1000
        _emit_step(
            f"Context has reached ~{k_tok}k tokens (soft threshold: {SOFT_TOKEN_LIMIT // 1000}k / 512k). "
            "Do NOT refuse or interrupt the current task — finish it normally. At the end of your reply, "
            f"add a brief one-line note that context is past {SOFT_TOKEN_LIMIT // 1000}k so we should hand off "
            "before starting a new mission.",
            f"**[CONTEXT ~{k_tok}k / 512k]** Finish the active task normally, then update `HANDOFF.md` "
            "and start a fresh session before the next mission.",
        )
        return

    print("{}")


if __name__ == "__main__":
    main()
