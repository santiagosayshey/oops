#!/usr/bin/env python3
"""PreInvocation hook: notify user immediately when conversation compaction occurs."""

from __future__ import annotations

import json
from pathlib import Path
import sys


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

    checkpoints = 0
    try:
        with transcript_path.open("r", encoding="utf-8") as f:
            for line in f:
                if '"CHECKPOINT"' not in line:
                    continue
                try:
                    if json.loads(line).get("type") == "CHECKPOINT":
                        checkpoints += 1
                except Exception:
                    continue
    except Exception:
        print("{}")
        return

    if checkpoints == 0:
        print("{}")
        return

    state_path = Path(artifact_dir) / "scratch" / ".compaction_alert_state.json"
    state: dict[str, int] = {}
    if state_path.exists():
        try:
            state = json.loads(state_path.read_text(encoding="utf-8"))
        except Exception:
            state = {}

    last_alerted = int(state.get(conv_id, 0))
    if checkpoints <= last_alerted:
        print("{}")
        return

    state[conv_id] = checkpoints
    try:
        state_path.parent.mkdir(parents=True, exist_ok=True)
        state_path.write_text(json.dumps(state), encoding="utf-8")
    except Exception:
        pass

    result = {
        "injectSteps": [
            {
                "systemMessage": {
                    "systemMessage": (
                        f"Context compaction just occurred (checkpoint #{checkpoints}). "
                        "Begin your reply with [COMPACTED] and offer to update HANDOFF.md "
                        "so the user can start a fresh session."
                    ),
                    "metadata": {
                        "user_markdown": (
                            f"**[COMPACTED]** Conversation context was compacted (checkpoint #{checkpoints}). "
                            "Update `HANDOFF.md` and start a fresh session to keep tone and context clean."
                        )
                    },
                }
            }
        ]
    }
    print(json.dumps(result))


if __name__ == "__main__":
    main()
