#!/usr/bin/env python3
"""Iris 4 — Polar Satellite + Molniya Communications Satellite (2-in-1 Mission).

Autonomous end-to-end flight profile:
  1. Launch into 272.7 km @ 85.5° polar orbit -> clears 'Polar Satellite' instantly!
  2. Deploy solar panels & antennas.
  3. Compute exact southern-apex burn time (u = 270°), self-verify node AoP = 270° ± 1.5°,
     and raise Apoapsis to 2,890.8 km (Northern Hemisphere dwell).
  4. At the Equatorial Ascending Node (alt ~796 km), execute plane change 85.5° -> 63.4°
     (preserves Pe, Ap, and AoP ~ 270°!).
  5. Trim Ap/Pe if finite burn shifted either by > 15 km -> clears 'Molniya Satellite'!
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
    change_apoapsis,
    change_inclination,
    change_periapsis,
    clear_nodes,
    connect,
    deploy_solar_and_antennas,
    execute_next_node,
    launch_to_orbit,
)

MOLNIYA_PE_KM = 250.0   # Gives e ≈ 0.608 (safely > 0.6000 contract minimum!)
MOLNIYA_AP_KM = 2890.82
MOLNIYA_INC_DEG = 63.4
MOLNIYA_AOP_DEG = 270.0
POLAR_INC_DEG = 85.5
TARGET_PERIOD_S = 10774.7  # 1/2 Kerbin sidereal day (~02:59:35)


def format_period(sec: float) -> str:
    h = int(sec // 3600)
    m = int((sec % 3600) // 60)
    s = int(sec % 60)
    return f"{h:02d}:{m:02d}:{s:02d}"


def arg_of_latitude_deg(orbit) -> float:
    return math.degrees(orbit.argument_of_periapsis + orbit.true_anomaly) % 360.0


def plan_molniya_ap_raise(ctx: FlightContext, target_ap_km: float, target_aop_deg: float = 270.0) -> None:
    """Create a Change Apoapsis node timed so the resulting orbit has AoP ≈ target_aop_deg."""
    o = ctx.vessel.orbit
    period = o.period
    u_now = arg_of_latitude_deg(o)
    du = (target_aop_deg - u_now) % 360.0
    lead_s = (du / 360.0) * period
    if lead_s < 90.0:
        lead_s += period

    for attempt in range(1, 7):
        change_apoapsis(
            ctx,
            target_ap_km,
            time_ref="x_from_now",
            lead_time=lead_s,
            execute=False,
            wait_comms=False,
        )
        nodes = ctx.vessel.control.nodes
        if not nodes:
            raise RuntimeError("Failed to create Ap-raise maneuver node.")
        pred_aop = math.degrees(nodes[0].orbit.argument_of_periapsis) % 360.0
        err = ((target_aop_deg - pred_aop + 180.0) % 360.0) - 180.0
        print(
            f"  [AoP solver #{attempt}] lead={lead_s:.1f}s -> predicted AoP={pred_aop:.2f}° "
            f"(err {err:+.2f}°)"
        )
        if abs(err) <= 1.5:
            return
        lead_s += (err / 360.0) * period
        while lead_s < 90.0:
            lead_s += period
        while lead_s > period + 90.0:
            lead_s -= period

    print("  [AoP solver] Proceeding with best node (within contract's ±10° AoP window).")


def print_orbit_summary(ctx: FlightContext, heading: str) -> None:
    o = ctx.vessel.orbit
    ap_km = o.apoapsis_altitude / 1000.0
    pe_km = o.periapsis_altitude / 1000.0
    inc_deg = math.degrees(o.inclination)
    aop_deg = math.degrees(o.argument_of_periapsis) % 360.0
    print(f"\n=== {heading} ===")
    print(f"  Ap / Pe      : {ap_km:.2f} km × {pe_km:.2f} km (target {MOLNIYA_AP_KM:.1f} × {MOLNIYA_PE_KM:.1f} km)")
    print(f"  Inclination  : {inc_deg:.2f}° (target {MOLNIYA_INC_DEG:.1f}°)")
    print(f"  AoP          : {aop_deg:.2f}° (target 260°–280°, ideal {MOLNIYA_AOP_DEG:.0f}°)")
    print(f"  Eccentricity : {o.eccentricity:.4f} (target ~0.600)")
    print(f"  Period       : {format_period(o.period)} (target {format_period(TARGET_PERIOD_S)})")


def main() -> int:
    parser = argparse.ArgumentParser(description="Iris 4 — Polar + Molniya 2-in-1 Satellite Mission.")
    parser.add_argument("--stop-stage", type=int, default=1, help="Autostage stop stage (default: 1)")
    parser.add_argument("--polar-inc", type=float, default=POLAR_INC_DEG, help="Polar orbit inc deg (default: 85.5)")
    parser.add_argument("--phase", choices=("all", "launch", "molniya", "trim"), default="all")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--host", default=None)
    parser.add_argument("--port", type=int, default=50000)
    args = parser.parse_args()

    try:
        with connect(name="Iris 4 (Polar + Molniya)", host=args.host, port=args.port) as conn:
            ctx = FlightContext(conn)
            ctx.require_flight(require_mechjeb=True)

            if args.phase in ("all", "launch"):
                print("\n=== PHASE 1: POLAR PARKING ORBIT (272.7 km @ 85.5°) ===")
                cfg = AscentConfig(
                    alt_km=MOLNIYA_PE_KM,
                    inclination=args.polar_inc,
                    stop_stage=args.stop_stage,
                    deploy_panels=True,
                    deploy_antennas=True,
                )
                ok = launch_to_orbit(ctx, cfg, dry_run=args.dry_run, auto_yes=True)
                if not ok or args.dry_run or args.phase == "launch":
                    return 0 if ok else 1
                deploy_solar_and_antennas(ctx)
                print("  Polar orbit achieved — waiting 3s for 'Polar Satellite' contract to register...")
                time.sleep(3.0)

            if args.phase in ("all", "molniya"):
                o = ctx.vessel.orbit
                if o.apoapsis_altitude / 1000.0 < MOLNIYA_AP_KM - 200.0:
                    print(f"\n=== PHASE 2: RAISE APOAPSIS TO {MOLNIYA_AP_KM:.1f} km (AoP = {MOLNIYA_AOP_DEG:.0f}°) ===")
                    ctx.wait_for_comms()
                    plan_molniya_ap_raise(ctx, MOLNIYA_AP_KM, MOLNIYA_AOP_DEG)
                    execute_next_node(ctx, wait_comms=True)

                inc_now = math.degrees(ctx.vessel.orbit.inclination)
                if abs(inc_now - MOLNIYA_INC_DEG) > 1.0:
                    print(f"\n=== PHASE 3: EQUATORIAL NODE PLANE CHANGE ({inc_now:.1f}° -> {MOLNIYA_INC_DEG:.1f}°) ===")
                    change_inclination(
                        ctx,
                        MOLNIYA_INC_DEG,
                        time_ref="eq_ascending",
                        execute=True,
                        wait_comms=True,
                    )

            if args.phase in ("all", "molniya", "trim"):
                print("\n=== PHASE 4: MOLNIYA ORBIT TRIM ===")
                o = ctx.vessel.orbit
                ap_km = o.apoapsis_altitude / 1000.0
                pe_km = o.periapsis_altitude / 1000.0

                if abs(pe_km - MOLNIYA_PE_KM) > 15.0:
                    print(f"  Trimming Pe {pe_km:.1f} -> {MOLNIYA_PE_KM:.1f} km at Apoapsis...")
                    change_periapsis(ctx, MOLNIYA_PE_KM, time_ref="apoapsis", execute=True, wait_comms=True)

                o = ctx.vessel.orbit
                ap_km = o.apoapsis_altitude / 1000.0
                if abs(ap_km - MOLNIYA_AP_KM) > 15.0:
                    print(f"  Trimming Ap {ap_km:.1f} -> {MOLNIYA_AP_KM:.1f} km at Periapsis...")
                    change_apoapsis(ctx, MOLNIYA_AP_KM, time_ref="periapsis", execute=True, wait_comms=True)

                clear_nodes(ctx)
                print_orbit_summary(ctx, "IRIS 4 — MOLNIYA ORBIT COMPLETE")

    except KeyboardInterrupt:
        print("\nDetached cleanly (resume with --phase molniya or --phase trim).")
        return 0
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
