#!/usr/bin/env python3
"""Launch and phase Iris-2 (+120°) and Iris-3 (+240°) into Iris-1's exact 55° MEO plane.

End-to-end flow (--phase all):
  1. Launch into Iris-1's exact orbital plane using MechJeb LaunchToTargetPlane
     (parks in 110 km orbit, pops fairing at 55 km, autostage stops at --stop-stage)
  2. Raise Ap to 1,581.8 km (Pe stays safely at 110 km)
  3. At a green-signal Apoapsis, measure exact phase offset to Iris-1 and execute
     the exact k-orbit phasing burn (Pe >= 150 km) to hit --offset (120° or 240°)
  4. After k phasing orbits, circularize at Apoapsis to exact T = 02:59:35!
"""

from __future__ import annotations

import argparse
import math
from pathlib import Path
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fsw import (
    FlightContext,
    change_apoapsis,
    change_periapsis,
    circularize,
    connect,
    deploy_solar_and_antennas,
)

KERBIN_RADIUS_KM = 600.0


def find_target_vessel(ctx: FlightContext, query: str):
    q = query.lower()
    active_name = ctx.vessel.name
    for v in ctx.sc.vessels:
        if v.name == active_name:
            continue
        if q in v.name.lower():
            return v
    raise RuntimeError(
        f"Could not find target vessel matching '{query}'. "
        f"Available: {[v.name for v in ctx.sc.vessels if v.name != active_name]}"
    )


def arg_of_latitude_deg(orbit) -> float:
    return math.degrees(orbit.argument_of_periapsis + orbit.true_anomaly) % 360.0


def compute_phasing_orbit(
    target_alt_km: float,
    current_lead_deg: float,
    desired_lead_deg: float,
    min_pe_km: float = 150.0,
) -> tuple[int, float, float]:
    """Return (n_orbits, phasing_pe_km, gain_deg) to reach desired_lead_deg ahead of target."""
    gain_deg = (desired_lead_deg - current_lead_deg) % 360.0
    if gain_deg < 2.0 or gain_deg > 358.0:
        return 0, target_alt_km, 0.0

    ra = KERBIN_RADIUS_KM + target_alt_km
    for k in range(1, 10):
        ratio = 1.0 - (gain_deg / (360.0 * k))
        if ratio <= 0.1:
            continue
        a_p = ra * (ratio ** (2.0 / 3.0))
        pe_km = (2.0 * a_p - ra) - KERBIN_RADIUS_KM
        if pe_km >= min_pe_km:
            return k, pe_km, gain_deg

    raise RuntimeError(f"Could not compute safe phasing orbit for gain={gain_deg:.1f}°")


def format_period(sec: float) -> str:
    h = int(sec // 3600)
    m = int((sec % 3600) // 60)
    s = int(sec % 60)
    return f"{h:02d}:{m:02d}:{s:02d}"


def run_plane_launch(ctx: FlightContext, target, args: argparse.Namespace) -> bool:
    v = ctx.vessel
    mj = ctx.mj
    ctx.sc.target_vessel = target

    fairings = [f for f in v.parts.fairings if not f.jettisoned]
    ec, ec_max = ctx.ec()

    print("=== PRE-FLIGHT CHECK (TIMED PLANE LAUNCH) ===")
    print(f"  Vessel           : {v.name}")
    print(f"  Target plane     : {target.name} (Inc {math.degrees(target.orbit.inclination):.2f}°, LAN {math.degrees(target.orbit.longitude_of_ascending_node):.2f}°)")
    print(f"  Desired phase    : +{args.offset:.0f}° ahead of {target.name}")
    print(f"  Current stage    : {v.control.current_stage} (autostage stops at stage {args.stop_stage})")
    print(f"  ElectricCharge   : {ec:.0f} / {ec_max:.0f}")
    print(f"  Fairings         : {len(fairings)} (jettison at {args.fairing_alt:.0f} km)")

    ascent = mj.ascent_guidance
    settings = ascent.settings
    staging = settings.staging
    thrust = settings.thrust

    ascent.enabled = False
    ascent.ascent_type = mj.AscentType.classic
    ascent.desired_orbit_altitude = args.park_alt * 1000.0
    ascent.desired_inclination = math.degrees(target.orbit.inclination)
    ascent.classic_path.auto_path = True

    settings.limit_angle_of_attack = True
    settings.max_angle_of_attack = 5.0
    settings.corrective_steering = True
    settings.autowarp = True
    settings.skip_circularization = False
    settings.autodeploy_solar_panels = True
    settings.auto_deploy_antennas = True

    thrust.limit_dynamic_pressure = True
    thrust.max_dynamic_pressure = 20000.0
    thrust.limit_to_prevent_overheats = True

    settings.autostage = True
    staging.autostage_limit = args.stop_stage
    staging.autostage_pre_delay = 0.5
    staging.autostage_post_delay = 0.5

    print("\nMechJeb configured for Launch-to-Target-Plane.")
    if args.dry_run:
        print("Dry-run complete (not launching).")
        return True

    if not ctx.confirm(f"Arm MechJeb to warp & launch into {target.name}'s plane?", auto_yes=args.yes):
        return False

    ascent.launch_to_target_plane()
    ascent.enabled = True
    print("\nArmed! MechJeb will warp to the plane window and ignite automatically...")

    fairings_popped = len(fairings) == 0
    last_status = ""
    last_print = 0.0

    while True:
        v = ctx.vessel
        alt_km = v.flight().mean_altitude / 1000.0
        ap_km = v.orbit.apoapsis_altitude / 1000.0
        pe_km = v.orbit.periapsis_altitude / 1000.0
        inc_deg = math.degrees(v.orbit.inclination)
        status = ascent.status
        now = time.monotonic()

        if not fairings_popped and alt_km >= args.fairing_alt:
            print(f"\n[{alt_km:.1f} km] Jettisoning fairing(s)...")
            for f in v.parts.fairings:
                if not f.jettisoned:
                    f.jettison()
            fairings_popped = True

        if status != last_status or (now - last_print) >= 2.0:
            print(
                f"  Alt {alt_km:6.1f} km | Ap {ap_km:6.1f} km | Pe {pe_km:7.1f} km | "
                f"Inc {inc_deg:5.1f}° | Stage {v.control.current_stage} | {status}"
            )
            last_status = status
            last_print = now

        if not ascent.enabled and v.situation.name != "pre_launch":
            print("\n=== PARKING ORBIT ACHIEVED ===")
            print(f"  {ctx.status_line()}")
            return pe_km > 70.0

        time.sleep(0.5)


def run_phase_and_circularize(ctx: FlightContext, target, args: argparse.Namespace) -> bool:
    v = ctx.vessel
    if v.orbit.apoapsis_altitude < (args.alt - 50.0) * 1000.0:
        print(f"\n=== PHASE 2: RAISE APOAPSIS TO {args.alt:.1f} km ===")
        print(f"  Current: {ctx.status_line()}")
        if not ctx.confirm(f"Burn to Ap = {args.alt:.1f} km (in green comms)?", auto_yes=args.yes):
            return False
        change_apoapsis(ctx, args.alt, time_ref="x_from_now", lead_time=25.0, execute=True, wait_comms=True)

    print(f"\n  Safely in transfer orbit -> {ctx.status_line()}")
    print(
        "  NOTE: If you want to shed the empty Terrier onto Iris's Pug, do that now.\n"
        "  Warp until you are ~5–15 min BEFORE an Apoapsis with GREEN signal (KSC or Iris-1)!"
    )
    if not ctx.confirm("Approaching Apoapsis with green signal — compute & execute phasing burn?", auto_yes=False):
        return False

    deploy_solar_and_antennas(ctx)

    # Measure phase at Apoapsis: propagate both satellites forward by t_ap
    v = ctx.vessel
    t_ap = v.orbit.time_to_apoapsis
    u_self_ap = (math.degrees(v.orbit.argument_of_periapsis) + 180.0) % 360.0
    # Target is circular, so its angle advances linearly by 360 * (t_ap / T_target)
    u_tgt_now = arg_of_latitude_deg(target.orbit)
    u_tgt_ap = (u_tgt_now + 360.0 * (t_ap / target.orbit.period)) % 360.0
    lead_at_ap = (u_self_ap - u_tgt_ap) % 360.0

    k_orbits, pe_km, gain_deg = compute_phasing_orbit(args.alt, lead_at_ap, args.offset)
    print(f"\n=== PHASING SOLUTION FOR +{args.offset:.0f}° OFFSET FROM {target.name} ===")
    print(f"  Phase lead at Ap   : {lead_at_ap:.1f}° (target: {args.offset:.1f}°, need +{gain_deg:.1f}° gain)")
    if k_orbits == 0:
        print("  Already within 2° of target phase — circularizing directly!")
        circularize(ctx, time_ref="apoapsis", execute=True, wait_comms=True)
    else:
        print(f"  Phasing orbit      : {k_orbits} orbit(s) @ Pe = {pe_km:.1f} km × Ap = {args.alt:.1f} km")
        if not ctx.confirm(f"Execute phasing burn at Ap to Pe = {pe_km:.1f} km?", auto_yes=args.yes):
            return False
        change_periapsis(ctx, pe_km, time_ref="apoapsis", execute=True, wait_comms=True)
        print(
            f"\n  Phasing orbit set! Warp forward {k_orbits} full orbit(s) until you are\n"
            "  ~5–15 min before the final Apoapsis (with green signal), then press ENTER to circularize!"
        )
        if not ctx.confirm(f"Ready at final Apoapsis ({k_orbits} orbit(s) later) — circularize?", auto_yes=False):
            return False
        circularize(ctx, time_ref="apoapsis", execute=True, wait_comms=True)

    o = ctx.vessel.orbit
    final_lead = (arg_of_latitude_deg(o) - arg_of_latitude_deg(target.orbit)) % 360.0
    print(f"\n=== {ctx.vessel.name} LOCKED INTO IRIS CONSTELLATION ===")
    print(f"  {ctx.status_line()}")
    print(f"  Eccentricity   : {o.eccentricity:.5f}")
    print(f"  Inclination    : {math.degrees(o.inclination):.2f}°")
    print(f"  Period         : {format_period(o.period)} (target ~02:59:35)")
    print(f"  Phase vs {target.name}: {final_lead:.1f}° (target {args.offset:.0f}°)")
    return True


def main() -> int:
    parser = argparse.ArgumentParser(description="Launch & phase Iris-2 (+120°) / Iris-3 (+240°) with Iris-1.")
    parser.add_argument("--target", default="Iris-1", help="Target reference satellite name substring (default: Iris-1, or 'Argus 3')")
    parser.add_argument("--offset", type=float, required=True, help="Desired phase angle ahead of target in deg (120 for Iris-2, 240 for Iris-3)")
    parser.add_argument("--phase", choices=("all", "launch", "transfer"), default="all")
    parser.add_argument("--alt", type=float, default=1581.8, help="Constellation altitude in km (default: 1581.8)")
    parser.add_argument("--park-alt", type=float, default=110.0, help="Parking orbit alt in km (default: 110)")
    parser.add_argument("--stop-stage", type=int, default=2, help="Autostage stop stage (default: 2 = Terrier)")
    parser.add_argument("--fairing-alt", type=float, default=55.0)
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--yes", action="store_true")
    parser.add_argument("--host", default=None)
    parser.add_argument("--port", type=int, default=50000)
    args = parser.parse_args()

    try:
        with connect(name=f"Iris Phase (+{args.offset:.0f}°)", host=args.host, port=args.port) as conn:
            ctx = FlightContext(conn)
            ctx.require_flight(require_mechjeb=True)
            target = find_target_vessel(ctx, args.target)

            if args.phase in ("all", "launch"):
                if not run_plane_launch(ctx, target, args):
                    return 1
                if args.dry_run or args.phase == "launch":
                    return 0
            if args.phase in ("all", "transfer"):
                return 0 if run_phase_and_circularize(ctx, target, args) else 1
    except KeyboardInterrupt:
        print("\nDetached cleanly (resume with --phase transfer if already in orbit).")
        return 0
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
