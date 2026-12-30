#!/usr/bin/env python3
"""SessionStart hook: deterministically inject git state, live career state, and HANDOFF."""

from __future__ import annotations

import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT / "tools"))


def main() -> None:
    try:
        json.load(sys.stdin)
    except Exception:
        pass

    try:
        from session_brief import build_brief

        brief = build_brief(include_handoff=True, full_handoff=False)
    except Exception:
        print("{}")
        return

    system_msg = (
        "Deterministic OOPS session brief loaded automatically via SessionStart hook. "
        "Treat this workspace state, live career state, and HANDOFF.md as authoritative; "
        "run `.venv/bin/python tools/session_brief.py --fsw` when writing missions or flight software, "
        "read full fsw/*.py modules only when editing them or debugging flight logs, "
        "load oops-delegation before starting any mission, and load ksp-reference when designing rockets or checking LV limits.\n\n"
        + brief
    )

    result = {
        "injectSteps": [
            {
                "systemMessage": {
                    "systemMessage": system_msg,
                    "metadata": {
                        "user_markdown": (
                            "**[OOPS Session Brief]** Loaded git state, live career state, and `HANDOFF.md` "
                            "(run `tools/session_brief.py --fsw` for the FSW API codemap)."
                        )
                    },
                }
            }
        ]
    }
    print(json.dumps(result))


if __name__ == "__main__":
    main()
