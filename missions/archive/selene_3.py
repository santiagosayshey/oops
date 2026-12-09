#!/usr/bin/env python3
"""Selene 3 — Apollo-Precursor Mun Polar Orbiter (3A) + One-Way Lander (3B).

Two-part mission:
  Part 1 (--phase all, default):
    1. Launch combined Selene 3 stack on OOPS Medium into 100 km @ 0° LKO.
    2. TMI + Mun SOI Safety Guard + elliptical capture + high-Ap 85° polar plane
       change + circularize at 80 km @ 85°.
    3. Start R-3B + MS-1 SCANsat scanners & transmit Mun orbital science ->
       completes 'Satellite of The Mun (uncrewed)'!
    4. Stops cleanly in Mun orbit so you can time-warp SCANsat mapping, then
       decouple Selene 3B Lander and switch to it.

  Part 2 (--phase land [--lat LAT --lon LON]):
    Run while controlling the decoupled Selene 3B Lander in Mun orbit:
    5. Automated powered descent via MechJeb Landing Guidance (target or LandSomewhere).
    6. Transmit Mun surface science -> completes 'Soft Landing on The Mun (uncrewed)'!
"""

from __future__ import annotations

import argparse
import math
from pathlib import Path
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fsw import (
    AscentConfig,
    FlightContext,
    ScienceManager,
    change_apoapsis,
    change_inclination,
    change_periapsis,
    circularize,
    clear_nodes,
    connect,
    course_correction,
    deploy_solar_and_antennas,
    land_on_body,
    launch_to_orbit,
    start_scansat_scanners,
    transfer_to_body,
)

MUN_TARGET_ALT_KM = 80.0
MUN_CAPTURE_AP_KM = 1500.0
MUN_TARGET_INC_DEG = 85.0


def wait_for_mun_soi(ctx: FlightContext) -> None:
    """Monitor coast until vessel enters Mun SOI (user may time-warp freely)."""
    print("\n=== PHASE 3: COASTING TO MUN SOI (feel free to time-warp!) ===")
    last_print = 0.0
    while True:
        v = ctx.vessel
        body = v.orbit.body.name
        if body == "Mun":
            ctx.sc.rails_warp_factor = 0
            print(f"\n!!! ENTERED MUN SOI !!! {ctx.status_line()}")
            return
        now = time.monotonic()
        if now - last_print >= 3.0:
            t_soi = v.orbit.time_to_soi_change
            eta = f"SOI in {t_soi / 60:.1f} min" if t_soi > 0 else "approaching"
            print(f"  [{body}] {ctx.status_line(eta)}")
            last_print = now
        time.sleep(0.5)


def main() -> int:
    parser = argparse.ArgumentParser(description="Selene 3 — Mun Polar Orbiter (3A) + Lander (3B).")
    parser.add_argument("--park-alt", type=float, default=100.0)
    parser.add_argument("--stop-stage", type=int, default=2, help="Autostage stop stage (default: 2 = Orbiter Terrier)")
    parser.add_argument("--mun-alt", type=float, default=MUN_TARGET_ALT_KM, help="Target circular Mun alt km (default: 80)")
    parser.add_argument("--mun-inc", type=float, default=MUN_TARGET_INC_DEG, help="Target Mun polar inc deg (default: 85)")
    parser.add_argument("--phase", choices=("all", "launch", "tmi", "capture", "science", "land"), default="all")
    parser.add_argument("--lat", type=float, default=None, help="Target landing latitude deg (optional for --phase land)")
    parser.add_argument("--lon", type=float, default=None, help="Target landing longitude deg (optional for --phase land)")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--host", default=None)
    parser.add_argument("--port", type=int, default=50000)
    args = parser.parse_args()

    try:
        with connect(name="Selene 3 (Mun Orbiter + Lander)", host=args.host, port=args.port) as conn:
            ctx = FlightContext(conn)
            ctx.require_flight(require_mechjeb=True)

            if args.phase == "land":
                print("\n=== SELENE 3B — AUTOMATED MUN POWERED LANDING ===")
                if ctx.vessel.orbit.body.name != "Mun":
                    print(f"ERROR: Active vessel is around {ctx.vessel.orbit.body.name}, not Mun!", file=sys.stderr)
                    return 1
                deploy_solar_and_antennas(ctx)
                ok = land_on_body(
                    ctx,
                    lat=args.lat,
                    lon=args.lon,
                    touchdown_speed=0.5,
                    deploy_gears=True,
                    deploy_chutes=False,
                    autowarp=True,
                    wait_comms=True,
                )
                if not ok:
                    return 1
                print("\n=== TRANSMITTING MUN SURFACE SCIENCE ===")
                time.sleep(2.0)
                ctx.wait_for_comms()
                mgr = ScienceManager(mode="transmit", min_ec=30.0, force=True)
                mgr.tick(ctx, quiet_zones=False)
                print("\n=== SELENE 3B — MUN SURFACE MISSION COMPLETE! ===")
                return 0

            if args.phase in ("all", "launch"):
                print("\n=== PHASE 1: KERBIN PARKING ORBIT (100 km @ 0.0°) ===")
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

            if args.phase in ("all", "tmi"):
                if ctx.vessel.orbit.body.name == "Kerbin":
                    nxt = ctx.vessel.orbit.next_orbit
                    if nxt is None or nxt.body.name != "Mun":
                        print("\n=== PHASE 2: TRANS-MUNAR INJECTION ===")
                        transfer_to_body(ctx, "Mun", plan_capture=False, execute=True, wait_comms=True)

                    nxt = ctx.vessel.orbit.next_orbit
                    if nxt is not None and nxt.body.name == "Mun":
                        pred_pe = nxt.periapsis_altitude / 1000.0
                        print(f"  Predicted Mun Pe = {pred_pe:.1f} km (target {args.mun_alt:.0f} km)")
                        if pred_pe < 35.0 or pred_pe > 250.0:
                            print(f"  Running mid-course correction -> Mun Pe = {args.mun_alt:.0f} km...")
                            try:
                                course_correction(ctx, final_pe_km=args.mun_alt, execute=True, wait_comms=True)
                            except RuntimeError as exc:
                                print(f"  [note] Course correction skipped ({exc}); Mun SOI guard will fix Pe.")

            if args.phase in ("all", "tmi", "capture"):
                if ctx.vessel.orbit.body.name != "Mun":
                    wait_for_mun_soi(ctx)

                # Mun SOI Entry Safety Guard (prevents accidental impact or high Pe)
                pe_km = ctx.vessel.orbit.periapsis_altitude / 1000.0
                if pe_km < args.mun_alt - 15.0 or pe_km > args.mun_alt + 60.0:
                    print(f"  [SOI GUARD] Mun Pe = {pe_km:.1f} km -> adjusting to {args.mun_alt:.0f} km...")
                    change_periapsis(ctx, args.mun_alt, time_ref="x_from_now", lead_time=45.0, execute=True, wait_comms=True)

                o = ctx.vessel.orbit
                inc_now = math.degrees(o.inclination)
                if o.eccentricity >= 1.0:
                    print(f"\n=== PHASE 4: MUN CAPTURE (ELLIPTICAL {args.mun_alt:.0f} × {MUN_CAPTURE_AP_KM:.0f} km) ===")
                    try:
                        change_apoapsis(ctx, MUN_CAPTURE_AP_KM, time_ref="periapsis", execute=True, wait_comms=True)
                    except RuntimeError as exc:
                        print(f"  [note] Elliptical capture node failed ({exc}); circularizing at Pe first...")
                        circularize(ctx, time_ref="periapsis", execute=True, wait_comms=True)

                o = ctx.vessel.orbit
                inc_now = math.degrees(o.inclination)
                if abs(inc_now - args.mun_inc) > 3.0:
                    if o.apoapsis_altitude / 1000.0 < 800.0:
                        print(f"  Raising Mun Ap to {MUN_CAPTURE_AP_KM:.0f} km for cheap polar plane change...")
                        change_apoapsis(ctx, MUN_CAPTURE_AP_KM, time_ref="periapsis", execute=True, wait_comms=True)
                    print(f"\n=== PHASE 5: HIGH-AP POLAR PLANE CHANGE ({inc_now:.1f}° -> {args.mun_inc:.1f}°) ===")
                    change_inclination(
                        ctx,
                        args.mun_inc,
                        time_ref="x_from_now",
                        lead_time=max(60.0, ctx.vessel.orbit.time_to_apoapsis),
                        execute=True,
                        wait_comms=True,
                    )

                o = ctx.vessel.orbit
                if abs(o.apoapsis_altitude / 1000.0 - args.mun_alt) > 15.0 or abs(o.periapsis_altitude / 1000.0 - args.mun_alt) > 15.0:
                    print(f"\n=== PHASE 6: CIRCULARIZE AT {args.mun_alt:.0f} km POLAR MUN ORBIT ===")
                    if abs(o.periapsis_altitude / 1000.0 - args.mun_alt) > 15.0:
                        change_periapsis(ctx, args.mun_alt, time_ref="apoapsis", execute=True, wait_comms=True)
                    circularize(ctx, time_ref="periapsis", execute=True, wait_comms=True)

                clear_nodes(ctx)

            if args.phase in ("all", "tmi", "capture", "science"):
                print("\n=== PHASE 7: START SCANSAT & TRANSMIT MUN SCIENCE ===")
                deploy_solar_and_antennas(ctx)
                started = start_scansat_scanners(ctx)
                print(f"  SCANsat scanners active: {started}")
                ctx.wait_for_comms()
                mgr = ScienceManager(mode="transmit", min_ec=50.0, force=True)
                mgr.tick(ctx, quiet_zones=False)

                o = ctx.vessel.orbit
                print("\n=== SELENE 3 — MUN POLAR MAPPER & RELAY ONLINE ===")
                print(f"  {ctx.status_line()}")
                print(f"  Inc: {math.degrees(o.inclination):.2f}° | e: {o.eccentricity:.4f}")

    except KeyboardInterrupt:
        print("\nDetached cleanly (resume with --phase tmi, capture, or science).")
        return 0
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
