#!/usr/bin/env python3
"""SessionStart hook: deterministically inject FSW API codemap, Gen-2 references, git state, and HANDOFF."""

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
        "Treat these AST-derived FSW signatures, invariants, canonical Gen-2 mission references, "
        "and workspace state as authoritative; read full fsw/*.py modules only when editing them "
        "or debugging flight logs, load oops-delegation before starting any mission, "
        "and load ksp-reference when designing rockets or checking LV limits.\n\n"
        + brief
    )

    result = {
        "injectSteps": [
            {
                "systemMessage": {
                    "systemMessage": system_msg,
                    "metadata": {
                        "user_markdown": (
                            "**[OOPS Session Brief]** Loaded deterministic FSW API codemap, "
                            "Gen-2 references, git state, and `HANDOFF.md`."
                        )
                    },
                }
            }
        ]
    }
    print(json.dumps(result))


if __name__ == "__main__":
    main()
