#!/usr/bin/env python3
"""PreInvocation hook: 300k/400k/450k/500k watermarks, un-delegated spike detector, and post-compaction re-hydration."""

from __future__ import annotations

import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent.parent.parent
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


def _inspect_transcript(transcript_path: Path) -> tuple[int, int, int, int, bool]:
    """Return (checkpoints, latest_ctx_tokens, last_turn_id, last_turn_delta, last_turn_delegated)."""
    checkpoints = 0
    latest_ctx_tokens = 0
    turn_id = 0
    cur_first: int | None = None
    cur_last: int | None = None
    cur_delegated = False

    last_completed_turn = 0
    last_completed_delta = 0
    last_completed_delegated = False

    def _close_turn() -> None:
        nonlocal last_completed_turn, last_completed_delta, last_completed_delegated
        if cur_first is not None and cur_last is not None:
            last_completed_turn = turn_id
            last_completed_delta = max(0, cur_last - cur_first)
            last_completed_delegated = cur_delegated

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
                cur_delegated = False
            elif rtype == "PLANNER_RESPONSE":
                inp = int(rec.get("input_tokens") or 0)
                cached = int(rec.get("cache_read_tokens") or 0)
                tot = inp + cached
                if tot > 0:
                    latest_ctx_tokens = tot
                    if cur_first is None:
                        cur_first = tot
                    cur_last = tot
                for tc in rec.get("tool_calls") or ():
                    if isinstance(tc, dict) and tc.get("name") == "invoke_subagent":
                        cur_delegated = True

    _close_turn()
    return checkpoints, latest_ctx_tokens, last_completed_turn, last_completed_delta, last_completed_delegated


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
        checkpoints, ctx_tokens, last_turn, last_delta, last_delegated = _inspect_transcript(transcript_path)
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
                        }
                    elif isinstance(v, int):
                        state[k] = {"checkpoints": v, "warn_tier": 0, "last_spike_turn": 0}
        except Exception:
            state = {}

    entry = state.get(conv_id, {"checkpoints": 0, "warn_tier": 0, "last_spike_turn": 0})
    last_checkpoints = entry["checkpoints"]
    warn_tier = entry["warn_tier"]
    last_spike_turn = entry["last_spike_turn"]

    def _save_state(cp: int, tier: int, spike_turn: int) -> None:
        state[conv_id] = {"checkpoints": cp, "warn_tier": tier, "last_spike_turn": spike_turn}
        try:
            state_path.parent.mkdir(parents=True, exist_ok=True)
            state_path.write_text(json.dumps(state), encoding="utf-8")
        except Exception:
            pass

    # 1. Post-compaction fallback: re-inject deterministic FSW + workspace brief.
    if checkpoints > last_checkpoints:
        _save_state(checkpoints, 0, last_turn)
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

    # 2. Tier 4 — Hard pre-compaction watermark (500k): aggressive stop to author a lossless HANDOFF.md.
    if ctx_tokens >= HARD_TOKEN_LIMIT and warn_tier < 4:
        _save_state(checkpoints, 4, last_turn)
        k_tok = ctx_tokens // 1000
        _emit_step(
            f"HARD CONTEXT STOP: Context has reached ~{k_tok}k tokens (hard limit: {HARD_TOKEN_LIMIT // 1000}k). "
            "Do NOT start new missions, launches, or multi-step work in this session. Answer only what is strictly "
            "needed right now, then immediately propose updating HANDOFF.md from lossless context, committing, "
            "and starting a fresh session.",
            f"**[CONTEXT ~{k_tok}k — HARD LIMIT {HARD_TOKEN_LIMIT // 1000}k]** Stop new work here. "
            "Write a lossless `HANDOFF.md`, commit, and start a fresh session now.",
        )
        return

    # 3. Tier 3 — Final heads-up (450k): 50k remaining before hard stop.
    if ctx_tokens >= FINAL_TOKEN_LIMIT and warn_tier < 3:
        _save_state(checkpoints, 3, last_turn)
        k_tok = ctx_tokens // 1000
        _emit_step(
            f"FINAL CONTEXT HEADS-UP: Context has reached ~{k_tok}k tokens (only ~{max(0, (HARD_TOKEN_LIMIT - ctx_tokens) // 1000)}k "
            f"below the {HARD_TOKEN_LIMIT // 1000}k hard stop). Finish the active step normally, and add a brief one-line "
            "heads-up at the end of THIS reply ONLY that we are at 450k and should wrap up / write HANDOFF.md at the next "
            "clean boundary. Do NOT repeat the reminder on subsequent turns — the hook will handle the 500k hard stop automatically.",
            f"**[CONTEXT ~{k_tok}k — FINAL HEADS-UP]** ~50k below the {HARD_TOKEN_LIMIT // 1000}k hard stop. "
            "Wrap up the active step and plan a clean `HANDOFF.md` + fresh session next.",
        )
        return

    # 4. Tier 2 — Second heads-up (400k).
    if ctx_tokens >= MID_TOKEN_LIMIT and warn_tier < 2:
        _save_state(checkpoints, 2, last_turn)
        k_tok = ctx_tokens // 1000
        _emit_step(
            f"Context has reached ~{k_tok}k tokens (400k checkpoint; final heads-up at 450k, hard stop at 500k). "
            "Finish the active task normally, and add a brief one-line note at the end of THIS reply ONLY that context "
            "crossed 400k so we should plan a clean handoff soon. Do NOT repeat the reminder on subsequent turns.",
            f"**[CONTEXT ~{k_tok}k]** Crossed 400k — finish active work and plan a clean handoff soon "
            "(final heads-up at 450k, hard stop at 500k).",
        )
        return

    # 5. Tier 1 — Soft watermark (300k): passive one-shot heads-up.
    if ctx_tokens >= SOFT_TOKEN_LIMIT and warn_tier < 1:
        _save_state(checkpoints, 1, last_turn)
        k_tok = ctx_tokens // 1000
        _emit_step(
            f"Context has reached ~{k_tok}k tokens (soft threshold: 300k; next heads-up at 400k, hard stop at 500k). "
            "Do NOT refuse or interrupt the current task — finish it normally. Add a brief one-line note at the end of "
            "THIS reply ONLY that context passed 300k so we should hand off before starting a new major mission. "
            "Do NOT repeat this reminder on subsequent turns — the hook tracks 400k/450k/500k automatically.",
            f"**[CONTEXT ~{k_tok}k]** Finish the active task normally, then hand off before the next major mission "
            "(next heads-up at 400k, hard stop at 500k).",
        )
        return

    # 6. Single-turn un-delegated context-spike enforcement (oops-delegation).
    if last_turn > last_spike_turn and not last_delegated and last_delta >= SPIKE_TOKEN_LIMIT:
        _save_state(checkpoints, warn_tier, last_turn)
        k_delta = last_delta // 1000
        _emit_step(
            f"DELEGATION CHECK: The previous turn added ~{k_delta}k tokens directly to main context without "
            "invoking a subagent. Per AGENTS.md and the `oops-delegation` skill, offload heavy log forensics, "
            "mod/part audits, multi-file research, and full mission/FSW authoring to `research` or `self` subagents "
            "to prevent context rot.",
            f"**[CONTEXT SPIKE +{k_delta}k]** Previous turn grew main context by ~{k_delta}k tokens without "
            "delegating — offload heavy reads/logs/authoring via `oops-delegation` subagents.",
        )
        return

    print("{}")


if __name__ == "__main__":
    main()
