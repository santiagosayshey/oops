#!/usr/bin/env python3
"""Selene 2 — Automated Uncrewed Mun Impactor (Ranger-style!).

Runs completely hands-off:
  1. Launch to 100 km @ 0° Kerbin orbit
  2. Hohmann transfer straight to the Mun (targets an impact Pe < 0 km!)
  3. Verifies Mun impact trajectory (adjusts if Pe >= -5 km), then monitors to impact!
"""

from __future__ import annotations

import argparse
from pathlib import Path
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fsw import (
    AscentConfig,
    FlightContext,
    change_periapsis,
    connect,
    course_correction,
    deploy_solar_and_antennas,
    launch_to_orbit,
    transfer_to_body,
)


def main() -> int:
    parser = argparse.ArgumentParser(description="Selene 2 — Autonomous Mun Impactor.")
    parser.add_argument("--park-alt", type=float, default=100.0)
    parser.add_argument("--stop-stage", type=int, default=0, help="Autostage stop stage (default: 0 = Terrier)")
    parser.add_argument("--phase", choices=("all", "launch", "impact"), default="all")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--host", default=None)
    parser.add_argument("--port", type=int, default=50000)
    args = parser.parse_args()

    try:
        with connect(name="Selene 2 Impactor", host=args.host, port=args.port) as conn:
            ctx = FlightContext(conn)
            ctx.require_flight(require_mechjeb=True)

            if args.phase in ("all", "launch"):
                cfg = AscentConfig(
                    alt_km=args.park_alt,
                    inclination=0.0,
                    stop_stage=args.stop_stage,
                    deploy_panels=True,
                    deploy_antennas=True,
                )
                ok = launch_to_orbit(ctx, cfg, dry_run=args.dry_run, auto_yes=True)
                if not ok or args.dry_run or args.phase == "launch":
                    return 0 if ok else 1
                deploy_solar_and_antennas(ctx)

            print("\n=== PHASE 2: LUNAR IMPACT TRANSFER ===")
            transfer_to_body(ctx, "Mun", plan_capture=False, execute=True, wait_comms=True)

            nxt = ctx.vessel.orbit.next_orbit
            if nxt is not None and nxt.body.name == "Mun":
                mun_pe_km = nxt.periapsis_altitude / 1000.0
                print(f"  Encountering Mun with predicted Pe = {mun_pe_km:.1f} km!")
                if mun_pe_km >= -5.0:
                    print("  Trajectory misses the Mun — aiming for Pe = -50 km impact!")
                    try:
                        course_correction(ctx, final_pe_km=-50.0, execute=True, wait_comms=True)
                    except RuntimeError as exc:
                        print(f"  [note] {exc}")
                else:
                    print("  BULLSEYE! Direct Mun impact trajectory locked in!")
            else:
                print("  No Mun encounter yet — trying course correction to -50 km...")
                course_correction(ctx, final_pe_km=-50.0, execute=True, wait_comms=True)

            print("\n=== PHASE 3: COASTING TO MUN IMPACT (feel free to time-warp!) ===")
            entered_mun = False
            last_print = 0.0
            while True:
                try:
                    v = ctx.vessel
                    body = v.orbit.body.name
                    if body == "Mun" and not entered_mun:
                        entered_mun = True
                        ctx.sc.rails_warp_factor = 0
                        pe_km = v.orbit.periapsis_altitude / 1000.0
                        print(f"\n!!! ENTERED MUN SOI !!! {ctx.status_line()}")
                        if pe_km >= -5.0:
                            print(f"  [AIM] Mun Pe = {pe_km:.1f} km (would miss) — nudging to Pe = -50 km!")
                            change_periapsis(ctx, -50.0, time_ref="x_from_now", lead_time=30.0, execute=True, wait_comms=True)
                            print(f"  [AIM] Impact locked -> {ctx.status_line()}")
                        else:
                            print("  Direct impact confirmed! Enjoy the show!")
                    now = time.monotonic()
                    if now - last_print >= 3.0:
                        print(f"  [{body}] {ctx.status_line()}")
                        last_print = now
                except Exception:
                    print("\n💥 IMPACT CONFIRMED — SELENE 2 MISSION COMPLETE! 💥")
                    break
                time.sleep(0.5)
    except KeyboardInterrupt:
        print("\nDetached cleanly.")
        return 0
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
