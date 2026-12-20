#!/usr/bin/env python3
"""Reusable Gen-2 Stage 2 / Disposable Tug Self-Deorbit Helper.

Connects to the currently active uncrewed vessel (after the operator separates it
and switches focus via '[' / ']'), verifies it is uncrewed and not Hestia 1, and
executes a MechJeb retrograde deorbit burn to Pe 15 km at Apoapsis (or immediately
if already near circular LKO).

Usage:
  .venv/bin/python tools/deorbit.py
  .venv/bin/python tools/deorbit.py --pe 15 --at x_from_now
"""

from __future__ import annotations

import argparse
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from fsw import FlightContext, Ok, change_periapsis, connect
from fsw.log import setup_logging, teardown_logging


def _is_protected_vessel(vessel) -> str | None:
    if len(vessel.crew) > 0:
        return f"active vessel '{vessel.name}' has {len(vessel.crew)} crew onboard"
    if vessel.type.name == "station":
        return f"active vessel '{vessel.name}' is classified as a Station"
    if "hestia" in vessel.name.strip().lower():
        return f"active vessel '{vessel.name}' is a Hestia station"
    if vessel.parts.with_name("sspx-inflatable-centrifuge-25-1") or vessel.parts.with_name("sspx-greenhouse-25-1"):
        return "active vessel contains Hestia station modules"
    if vessel.parts.with_name("command-25-1"):
        return "active vessel contains an Athena Pandora command pod"
    return None


def main() -> int:
    parser = argparse.ArgumentParser(description="Safely deorbit an active uncrewed booster stage or tug.")
    parser.add_argument("--pe", type=float, default=15.0, help="Target Kerbin periapsis altitude in km (default: 15)")
    parser.add_argument(
        "--at",
        default="x_from_now",
        choices=("x_from_now", "apoapsis", "periapsis"),
        help="MechJeb burn timing reference (default: x_from_now, 45s lead)",
    )
    parser.add_argument("--lead", type=float, default=45.0, help="Lead time in seconds for x_from_now (default: 45)")
    parser.add_argument("--host", default=None)
    parser.add_argument("--port", type=int, default=50000)
    args = parser.parse_args()

    log, _ = setup_logging("deorbit_stage", verbose=False)
    try:
        with connect(name="OOPS Stage Deorbit", host=args.host, port=args.port) as conn:
            ctx = FlightContext(conn, autowarp=True)
            ctx.require_flight(require_mechjeb=True)
            v = ctx.vessel

            reason = _is_protected_vessel(v)
            if reason is not None:
                log.error("SAFETY ABORT: %s — switch to the spent uncrewed stage first.", reason)
                return 1

            pe_now = v.orbit.periapsis_altitude / 1000.0
            if pe_now <= args.pe + 5.0:
                log.info("'%s' is already suborbital (Pe %.1f km) — nothing to burn.", v.name, pe_now)
                return 0

            # Ensure the stage's probe core is controlling and its engine is active.
            probes = v.parts.with_name("probeCoreOcto2.v2")
            if probes:
                v.parts.controlling = probes[0]
            for eng in v.parts.engines:
                if not eng.active:
                    eng.active = True

            log.info(
                "Deorbiting uncrewed '%s' (Pe %.1f km -> %.1f km, at=%s).",
                v.name,
                pe_now,
                args.pe,
                args.at,
            )
            res = change_periapsis(ctx, args.pe, time_ref=args.at, lead_time=args.lead, execute=True, wait_comms=True)
            if not isinstance(res, Ok):
                log.error("Deorbit burn did not complete cleanly: %s", res)
                return 1

            log.info(
                "Deorbit complete: '%s' now at Pe %.1f km — switch back to your spacecraft.",
                v.name,
                v.orbit.periapsis_altitude / 1000.0,
            )
            return 0
    finally:
        teardown_logging()


if __name__ == "__main__":
    raise SystemExit(main())
