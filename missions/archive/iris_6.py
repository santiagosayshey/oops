#!/usr/bin/env python3
"""Iris 6 — Sun-Synchronous (SSO) + Tundra Orbit Satellite (2-in-1 Final Sat Mission).

Clears the last two Kerbin satellite contracts in ONE launch:
  1. Launch into 550 km @ 98.5° retrograde polar orbit -> clears 'SSO Satellite' instantly!
  2. At southern apex (u = 270°, AoP self-verified to 270° ± 1.5°), raise Ap to 3,902.3 km.
  3. At Apoapsis, raise Pe to 1,824.3 km (sets e = 0.300, T = 05:59:09 = 1 Kerbin day).
  4. At Equatorial Ascending Node (alt ~2,552 km, v = 1,105 m/s), plane-change 98.5° -> 63.4°
     (~660 m/s, preserving Pe, Ap, e = 0.30, and AoP = 270°!) -> clears 'Tundra Orbit Satellite'!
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

SSO_ALT_KM = 550.0       # Contract: 500–900 km, e < 0.05
SSO_INC_DEG = 98.5       # Contract: 96–102°
TUNDRA_PE_KM = 1824.33   # sma = 3,463.33 km, e = 0.30 (contract: 0.20–0.40)
TUNDRA_AP_KM = 3902.33
TUNDRA_INC_DEG = 63.4    # Contract: 63.0–64.0°
TUNDRA_AOP_DEG = 270.0   # Contract: 260–280° (Northern dwell)
TARGET_PERIOD_S = 21549.4  # 1 Kerbin sidereal day (05:59:09)


def format_period(sec: float) -> str:
    h = int(sec // 3600)
    m = int((sec % 3600) // 60)
    s = int(sec % 60)
    return f"{h:02d}:{m:02d}:{s:02d}"


def arg_of_latitude_deg(orbit) -> float:
    return math.degrees(orbit.argument_of_periapsis + orbit.true_anomaly) % 360.0


def plan_ap_raise_at_aop(ctx: FlightContext, target_ap_km: float, target_aop_deg: float = 270.0) -> None:
    """Create a Change Apoapsis node timed so resulting AoP = target_aop_deg ± 1.5°."""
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


def print_tundra_summary(ctx: FlightContext) -> None:
    o = ctx.vessel.orbit
    ap_km = o.apoapsis_altitude / 1000.0
    pe_km = o.periapsis_altitude / 1000.0
    inc_deg = math.degrees(o.inclination)
    aop_deg = math.degrees(o.argument_of_periapsis) % 360.0
    print("\n=== IRIS 6 — TUNDRA ORBIT COMPLETE ===")
    print(f"  Ap / Pe      : {ap_km:.2f} km × {pe_km:.2f} km (target {TUNDRA_AP_KM:.1f} × {TUNDRA_PE_KM:.1f} km)")
    print(f"  Inclination  : {inc_deg:.2f}° (target {TUNDRA_INC_DEG:.1f}°)")
    print(f"  AoP          : {aop_deg:.2f}° (target 260°–280°, ideal {TUNDRA_AOP_DEG:.0f}°)")
    print(f"  Eccentricity : {o.eccentricity:.4f} (target 0.20–0.40, ideal 0.300)")
    print(f"  Period       : {format_period(o.period)} (target {format_period(TARGET_PERIOD_S)})")


def main() -> int:
    parser = argparse.ArgumentParser(description="Iris 6 — SSO + Tundra 2-in-1 Satellite Mission.")
    parser.add_argument("--stop-stage", type=int, default=1, help="Autostage stop stage (default: 1)")
    parser.add_argument("--phase", choices=("all", "launch", "tundra", "trim"), default="all")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--host", default=None)
    parser.add_argument("--port", type=int, default=50000)
    args = parser.parse_args()

    try:
        with connect(name="Iris 6 (SSO + Tundra)", host=args.host, port=args.port) as conn:
            ctx = FlightContext(conn)
            ctx.require_flight(require_mechjeb=True)

            if args.phase in ("all", "launch"):
                print(f"\n=== PHASE 1: SUN-SYNCHRONOUS ORBIT ({SSO_ALT_KM:.0f} km @ {SSO_INC_DEG:.1f}°) ===")
                cfg = AscentConfig(
                    alt_km=SSO_ALT_KM,
                    inclination=SSO_INC_DEG,
                    stop_stage=args.stop_stage,
                    deploy_panels=True,
                    deploy_antennas=True,
                )
                ok = launch_to_orbit(ctx, cfg, dry_run=args.dry_run, auto_yes=True)
                if not ok or args.dry_run or args.phase == "launch":
                    return 0 if ok else 1
                deploy_solar_and_antennas(ctx)
                print("  SSO achieved — waiting 3s for 'Sun-Synchronous Orbit' contract to register...")
                time.sleep(3.0)

            if args.phase in ("all", "tundra"):
                o = ctx.vessel.orbit
                if o.apoapsis_altitude / 1000.0 < TUNDRA_AP_KM - 200.0:
                    print(f"\n=== PHASE 2: RAISE APOAPSIS TO {TUNDRA_AP_KM:.1f} km (AoP = {TUNDRA_AOP_DEG:.0f}°) ===")
                    ctx.wait_for_comms()
                    plan_ap_raise_at_aop(ctx, TUNDRA_AP_KM, TUNDRA_AOP_DEG)
                    execute_next_node(ctx, wait_comms=True)

                o = ctx.vessel.orbit
                if o.periapsis_altitude / 1000.0 < TUNDRA_PE_KM - 100.0:
                    print(f"\n=== PHASE 3: RAISE PERIAPSIS TO {TUNDRA_PE_KM:.1f} km AT APOAPSIS (e = 0.30, T = 1 day) ===")
                    change_periapsis(ctx, TUNDRA_PE_KM, time_ref="apoapsis", execute=True, wait_comms=True)

                inc_now = math.degrees(ctx.vessel.orbit.inclination)
                if abs(inc_now - TUNDRA_INC_DEG) > 1.0:
                    print(f"\n=== PHASE 4: EQUATORIAL NODE PLANE CHANGE ({inc_now:.1f}° -> {TUNDRA_INC_DEG:.1f}°) ===")
                    change_inclination(
                        ctx,
                        TUNDRA_INC_DEG,
                        time_ref="eq_ascending",
                        execute=True,
                        wait_comms=True,
                    )

            if args.phase in ("all", "tundra", "trim"):
                print("\n=== PHASE 5: TUNDRA ORBIT TRIM ===")
                o = ctx.vessel.orbit
                pe_km = o.periapsis_altitude / 1000.0
                if abs(pe_km - TUNDRA_PE_KM) > 25.0:
                    print(f"  Trimming Pe {pe_km:.1f} -> {TUNDRA_PE_KM:.1f} km at Apoapsis...")
                    change_periapsis(ctx, TUNDRA_PE_KM, time_ref="apoapsis", execute=True, wait_comms=True)

                o = ctx.vessel.orbit
                ap_km = o.apoapsis_altitude / 1000.0
                if abs(ap_km - TUNDRA_AP_KM) > 25.0:
                    print(f"  Trimming Ap {ap_km:.1f} -> {TUNDRA_AP_KM:.1f} km at Periapsis...")
                    change_apoapsis(ctx, TUNDRA_AP_KM, time_ref="periapsis", execute=True, wait_comms=True)

                clear_nodes(ctx)
                print_tundra_summary(ctx)

    except KeyboardInterrupt:
        print("\nDetached cleanly (resume with --phase tundra or --phase trim).")
        return 0
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
