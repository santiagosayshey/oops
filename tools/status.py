#!/usr/bin/env python3
"""Live KSP career status reader via kRPC 0.8.0 (funds, science, vessels, contracts)."""

from __future__ import annotations

import argparse
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from fsw import connect


def main() -> int:
    parser = argparse.ArgumentParser(description="Inspect live KSP funds, science, vessels, and contracts.")
    parser.add_argument("--offered", action="store_true", help="Also list offered contracts")
    parser.add_argument("--all", action="store_true", help="Show active, offered, and vessel details")
    args = parser.parse_args()

    with connect(name="OOPS Status") as conn:
        sc = conn.space_center
        scene = conn.krpc.game_scene.name
        print(f"Scene   : {scene}")
        print(f"Funds   : {sc.funds:,.0f}")
        print(f"Science : {sc.science:.1f}")
        print(f"Rep     : {sc.reputation:.1f}")

        cm = sc.contract_manager
        print(f"\n=== ACTIVE CONTRACTS ({len(cm.active_contracts)}) ===")
        for c in cm.active_contracts:
            print(f"  * {c.title}  [+{c.funds_advance:,.0f} adv / +{c.funds_completion:,.0f} comp / +{c.science_completion:.0f} sci]")
            if c.synopsis:
                print(f"      {c.synopsis}")
            for p in c.parameters:
                mark = "OK" if p.completed else ".."
                print(f"      [{mark}] {p.title}")

        if args.offered or args.all:
            print(f"\n=== OFFERED CONTRACTS ({len(cm.offered_contracts)}) ===")
            for c in cm.offered_contracts:
                print(f"  - {c.title}  [+{c.funds_advance:,.0f} adv / +{c.funds_completion:,.0f} comp / +{c.science_completion:.0f} sci]")
                if c.synopsis:
                    print(f"      {c.synopsis}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
