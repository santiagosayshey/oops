#!/usr/bin/env python3
"""Antigravity PreToolUse hook enforcing OOPS workspace tools & prefix-matchable commands."""

from __future__ import annotations

import json
import re
import sys


def _emit(decision: str, reason: str) -> None:
    print(json.dumps({"decision": decision, "reason": reason}))


def main() -> int:
    try:
        payload = json.load(sys.stdin)
    except Exception:
        _emit("ask", "Failed to parse hook input.")
        return 0

    tc = payload.get("toolCall") or {}
    args = tc.get("args") or {}
    cmd = str(args.get("CommandLine") or "")
    bypass = bool(args.get("BypassSandbox", False))
    cmd_l = cmd.lower()

    # 1. Never chain commands when BypassSandbox=True (breaks Always Allow prefix matching).
    if bypass and (re.search(r"(&&|;\s|\n)", cmd)):
        _emit(
            "deny",
            "Do not chain commands with &&, ;, or newlines when BypassSandbox=True "
            "(breaks Always Allow prefix matching). Run one clean command per tool call.",
        )
        return 0

    # 2. Never shell out just to read logs/latest.log — use tools/status.py --log/--events or read_file.
    if "logs/latest.log" in cmd and re.match(r"^\s*(tail|head|cat|sed|awk|grep)\b", cmd):
        _emit(
            "deny",
            "Use `.venv/bin/python tools/status.py --log 20` (or `--events`) for quick live flight check-ins, "
            "or read_file / a Flight Log Investigator subagent for full post-mortems.",
        )
        return 0

    # 3. Inspect inline python -c / python3 -c calls and redirect to permanent tools.
    is_inline_py = bool(re.search(r"\bpython3?\s+-c\b", cmd))
    if is_inline_py:
        # Catch Python 3.10 f-string backslash bug before execution.
        if re.search(r'f["\'][^"\']*\\', cmd):
            _emit(
                "deny",
                "Python 3.10 rejects backslashes inside f-strings. Use an existing tools/ CLI "
                "or write a clean script file in scratch/ instead of python -c.",
            )
            return 0

        if "krpc" in cmd_l and "gamedata/krpc" not in cmd_l:
            _emit(
                "deny",
                "Blocked inline kRPC script. Use `.venv/bin/python tools/status.py` "
                "(--offered | --dv-to KM | --deorbit PE_KM). If you need a live query not covered "
                "by tools/status.py, STOP and ask the user whether to add it to tools/status.py.",
            )
            return 0

        if "persistent.sfs" in cmd_l:
            _emit(
                "deny",
                "Blocked inline persistent.sfs parser. Use `.venv/bin/python tools/status.py` "
                "(--save | --vessel QUERY | --science). If a field isn't covered, STOP and ask "
                "the user whether to add it to tools/status.py.",
            )
            return 0

        if ".craft" in cmd_l or "subassemblies" in cmd_l:
            _emit(
                "deny",
                "Blocked inline .craft parser. Use `.venv/bin/python tools/inspect_craft.py` "
                "<name> (--parts | --payload T | --list). If something isn't covered, STOP and ask "
                "the user whether to extend tools/inspect_craft.py.",
            )
            return 0

        if "gamedata/krpc" in cmd_l:
            _emit(
                "deny",
                "Blocked inline kRPC schema parser. Use `.venv/bin/python tools/krpc_api.py <ClassOrEnum>`.",
            )
            return 0

        # Uncovered inline python -c: prompt user (Allow Once) and flag for potential tool promotion.
        _emit(
            "force_ask",
            "Uncovered inline `python -c` command. Tell the user what it checks and whether it "
            "should be promoted into `tools/` (Allow Once now, or Always Allow once moved to `tools/`).",
        )
        return 0

    # Clean commands: auto-allow inside sandbox and for clean read-only tools/status.py calls;
    # defer all other BypassSandbox=True commands to user approval.
    is_clean_status = bool(
        re.match(r"^\s*\.venv/bin/python\s+tools/status\.py(\s+[^|;&><$`\n]+)?\s*$", cmd)
    )
    if bypass and not is_clean_status:
        _emit("ask", "")
    else:
        _emit("allow", "")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
