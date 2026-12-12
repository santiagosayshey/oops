#!/usr/bin/env python3
"""Offline kRPC 0.8.0 schema inspector (reads GameData/kRPC/*.json, 100% sandboxed).

Examples:
  .venv/bin/python tools/krpc_api.py RCS
  .venv/bin/python tools/krpc_api.py Stage
  .venv/bin/python tools/krpc_api.py ControlState
  .venv/bin/python tools/krpc_api.py RendezvousAutopilot
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools.parts import SAVE_DIR

KRPC_DIR = SAVE_DIR.parent.parent / "GameData" / "kRPC"


def _snake(name: str) -> str:
    s1 = re.sub(r"(.)([A-Z][a-z]+)", r"\1_\2", name)
    return re.sub(r"([a-z0-9])([A-Z])", r"\1_\2", s1).lower()


def main() -> int:
    parser = argparse.ArgumentParser(description="Search kRPC/MechJeb/KER/SCANsat JSON API schemas.")
    parser.add_argument("query", help="Class, enum, or procedure substring (case-insensitive)")
    args = parser.parse_args()
    q = args.query.lower()

    if not KRPC_DIR.is_dir():
        print(f"ERROR: kRPC schema directory not found: {KRPC_DIR}", file=sys.stderr)
        return 1

    hits = 0
    for jf in sorted(KRPC_DIR.glob("*.json")):
        data = json.loads(jf.read_text(encoding="utf-8", errors="replace"))
        for svc_name, svc in data.items():
            # Enums
            for ename, edef in (svc.get("enumerations") or {}).items():
                if q in ename.lower():
                    hits += 1
                    vals = [_snake(v["name"]) for v in edef.get("values", [])]
                    print(f"[ENUM] {svc_name}.{ename}: {', '.join(vals)}")

            # Classes + their properties/methods from procedures dict
            procs = svc.get("procedures") or {}
            for cname in (svc.get("classes") or {}):
                if q in cname.lower():
                    hits += 1
                    props: list[str] = []
                    methods: list[str] = []
                    prefix = f"{cname}_"
                    for pname, pdef in procs.items():
                        if not pname.startswith(prefix):
                            continue
                        rest = pname[len(prefix):]
                        if rest.startswith("get_"):
                            props.append(_snake(rest[4:]))
                        elif rest.startswith("set_"):
                            continue
                        else:
                            params = [p["name"] for p in pdef.get("parameters", [])[1:]]
                            methods.append(f"{_snake(rest)}({', '.join(params)})")
                    print(f"[CLASS] {svc_name}.{cname}")
                    if props:
                        print(f"  props  : {', '.join(sorted(set(props)))}")
                    if methods:
                        print(f"  methods: {', '.join(sorted(set(methods)))}")

    if hits == 0:
        print(f"No kRPC classes or enums matching '{args.query}'.")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
