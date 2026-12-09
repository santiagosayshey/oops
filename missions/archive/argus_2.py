#!/usr/bin/env python3
"""Argus 2 / Iris 3-Satellite MEO CommNet & Navigation Constellation Mission.

Target orbit: 1,581.8 km circular @ 55° inclination (Semi-Synchronous MEO,
T = 2h 59m 35s = half a Kerbin sidereal day).
  - Completes 'Medium Orbit Navigation Satellite' AND 'Scientific Satellite (Low Ecc)'
  - 100.0% KSC line-of-sight + full LKO / Mun / Minmus relay backbone

Default mode (--phase all) runs the entire mission in ONE terminal:
  1. Launch carrier to 110 km @ 55° parking orbit (autostage stops at Terrier, pops fairing at 55 km)
  2. Wait for KSC CommNet -> raise Ap to 1,581.8 km -> raise Pe to 548.2 km (exact 2/3 resonant orbit)
  3. Guided loop for all 3 Iris relays: detach -> switch to sat -> press Enter -> auto-circularize!
  4. Switch back to Argus 2 carrier -> auto-deorbit to Pe = 30 km (zero space junk!)

You can also resume at any stage with --phase {launch,transfer,deploy-loop,circularize-sat,deorbit-carrier}.
"""

from __future__ import annotations

import argparse
import math
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fsw import (
    AscentConfig,
    FlightContext,
    change_apoapsis,
    change_periapsis,
    circularize,
    connect,
    deorbit_active_stage,
    deploy_solar_and_antennas,
    launch_to_orbit,
)

KERBIN_RADIUS_KM = 600.0


def resonant_periapsis_km(target_alt_km: float, n_sats: int = 3) -> float:
    """Exact periapsis (km) for an (n-1)/n resonant phasing orbit with Ap = target_alt_km."""
    ra = KERBIN_RADIUS_KM + target_alt_km
    ratio = (n_sats - 1) / n_sats
    a_phasing = ra * (ratio ** (2.0 / 3.0))
    rp = 2.0 * a_phasing - ra
    return rp - KERBIN_RADIUS_KM


def format_period(sec: float) -> str:
    h = int(sec // 3600)
    m = int((sec % 3600) // 60)
    s = int(sec % 60)
    return f"{h:02d}:{m:02d}:{s:02d}"


def run_launch(ctx: FlightContext, args: argparse.Namespace) -> bool:
    if args.stop_stage is None:
        print(
            "ERROR: Pass --stop-stage <TERRIER_STAGE_NUM> (e.g. --stop-stage 4) so MechJeb "
            "never autostages into your fairing or satellite decouplers!",
            file=sys.stderr,
        )
        return False
    cfg = AscentConfig(
        alt_km=args.park_alt,
        inclination=args.inc,
        stop_stage=args.stop_stage,
        fairing_alt_km=args.fairing_alt,
        deploy_panels=False,
        deploy_antennas=False,
    )
    return launch_to_orbit(ctx, cfg, dry_run=args.dry_run, auto_yes=args.yes)


def run_transfer(ctx: FlightContext, args: argparse.Namespace, phasing_pe_km: float) -> bool:
    if args.sats == 1:
        print(f"\n=== PHASE 2: SOLO TRANSFER TO {args.alt:.1f} km CIRCULAR ===")
        print(f"  Current : {ctx.status_line()}")
        print(f"  Burn 1  : Raise Ap -> {args.alt:.1f} km (burns 25s after KSC signal; Pe stays safely >= 110 km)")
        print(f"  Burn 2  : Circularize at an Apoapsis with green KSC CommNet signal")
        if not ctx.confirm(f"Raise Apoapsis to {args.alt:.1f} km?", auto_yes=args.yes):
            return False

        change_apoapsis(ctx, args.alt, time_ref="x_from_now", lead_time=25.0, execute=True, wait_comms=True)
        print(f"\n  Safely in transfer ellipse -> {ctx.status_line()}")
        print(
            "  NOTE (Extra Ground Stations OFF): Kerbin rotates ~90° per orbit under your Apoapsis.\n"
            "  Warp 1-2 orbits until you are approaching Apoapsis with GREEN KSC signal, then continue!"
        )
        if not ctx.confirm(f"Approaching Apoapsis with green signal — circularize at {args.alt:.1f} km?", auto_yes=False):
            return False

        deploy_solar_and_antennas(ctx)
        circularize(ctx, time_ref="apoapsis", execute=True, wait_comms=True)
        o = ctx.vessel.orbit
        print(f"\n=== SOLO SATELLITE LOCKED IN ORBIT: {ctx.vessel.name} ===")
        print(f"  {ctx.status_line()}")
        print(f"  Eccentricity : {o.eccentricity:.5f}")
        print(f"  Inclination  : {math.degrees(o.inclination):.2f}°")
        print(f"  Period       : {format_period(o.period)} (target ~02:59:35)")
        return True

    print(f"\n=== PHASE 2: TRANSFER TO {args.sats - 1}/{args.sats} RESONANT PHASING ORBIT ===")
    print(f"  Current : {ctx.status_line()}")
    print(f"  Burn 1  : Raise Ap -> {args.alt:.1f} km (burns 25s after KSC signal)")
    print(f"  Burn 2  : At an Apoapsis with green signal, raise Pe -> {phasing_pe_km:.1f} km (exact resonant orbit)")
    if not ctx.confirm("Proceed with transfer to resonant phasing orbit?", auto_yes=args.yes):
        return False

    change_apoapsis(ctx, args.alt, time_ref="x_from_now", lead_time=25.0, execute=True, wait_comms=True)
    print(f"\n  Safely in transfer ellipse -> {ctx.status_line()}")
    print("  Warp until approaching an Apoapsis with GREEN signal (KSC or Iris-1), then continue!")
    if not ctx.confirm(f"Approaching Apoapsis with green signal — raise Pe to {phasing_pe_km:.1f} km?", auto_yes=False):
        return False
    change_periapsis(ctx, phasing_pe_km, time_ref="apoapsis", execute=True, wait_comms=True)

    o = ctx.vessel.orbit
    print("\n=== RESONANT PHASING ORBIT ACHIEVED ===")
    print(f"  {ctx.status_line()}")
    print(f"  Carrier Period : {format_period(o.period)}")
    return True


def run_circularize_sat(ctx: FlightContext, args: argparse.Namespace, label: str = "") -> bool:
    v = ctx.vessel
    tag = f" ({label})" if label else ""
    print(f"\n=== CIRCULARIZING SATELLITE{tag}: {v.name} ===")
    print(f"  Current : {ctx.status_line()}")
    deploy_solar_and_antennas(ctx)

    engines = v.parts.engines
    if engines and not any(e.active for e in engines):
        print("  Activating satellite engine...")
        for e in engines:
            e.active = True

    if not ctx.confirm(f"Circularize {v.name} at Apoapsis ({args.alt:.1f} km)?", auto_yes=args.yes):
        return False

    circularize(ctx, time_ref="apoapsis", execute=True, wait_comms=True)
    o = ctx.vessel.orbit
    print(f"\n=== SATELLITE LOCKED IN ORBIT: {v.name} ===")
    print(f"  {ctx.status_line()}")
    print(f"  Eccentricity : {o.eccentricity:.5f}")
    print(f"  Inclination  : {math.degrees(o.inclination):.2f}°")
    print(f"  Period       : {format_period(o.period)} (target ~02:59:35)")
    return True


def run_deploy_loop(ctx: FlightContext, args: argparse.Namespace) -> bool:
    print(f"\n=== PHASE 3: DEPLOYING {args.sats} IRIS RELAY SATELLITES ===")
    for idx in range(1, args.sats + 1):
        print(f"\n--- Satellite {idx} of {args.sats} ---")
        if idx == 1:
            print("  1. You should already be near Apoapsis (or warp to ~2 min before Ap).")
        else:
            print("  1. Switch back to the Argus 2 carrier and warp 1 full phasing orbit to ~2 min before Ap.")
        print("  2. Make sure throttle is 0% (X) and press SPACE to detach the top Iris relay.")
        print("  3. Switch focus to the detached Iris relay ([ or ]). Optionally rename it!")
        if not ctx.confirm(f"Ready on Iris-{idx} to deploy panels/relays & circularize?", auto_yes=False):
            return False
        if not run_circularize_sat(ctx, args, label=f"Iris-{idx}"):
            return False

    print("\nAll satellites deployed! Switch back to the Argus 2 carrier ([ / ] or Map View).")
    return True


def run_deorbit_carrier(ctx: FlightContext, args: argparse.Namespace) -> bool:
    print(f"\n=== PHASE 4: DEORBITING CARRIER: {ctx.vessel.name} ===")
    print(f"  Current : {ctx.status_line()}")
    if not ctx.confirm(f"Deorbit {ctx.vessel.name} to Pe = 30 km?", auto_yes=args.yes):
        return False
    deorbit_active_stage(ctx, target_pe_km=30.0, wait_comms=True)
    return True


def main() -> int:
    parser = argparse.ArgumentParser(description="Deploy a 3-satellite resonant CommNet constellation.")
    parser.add_argument(
        "--phase",
        choices=("all", "launch", "transfer", "deploy-loop", "circularize-sat", "deorbit-carrier"),
        default="all",
        help="Mission phase to run (default: all = full end-to-end mission)",
    )
    parser.add_argument("--alt", type=float, default=1581.8, help="Final constellation altitude in km (default: 1581.8 MEO)")
    parser.add_argument("--park-alt", type=float, default=110.0, help="Parking orbit altitude in km (default: 110)")
    parser.add_argument("--inc", type=float, default=55.0, help="Orbit inclination in deg (default: 55)")
    parser.add_argument("--sats", type=int, default=3, help="Number of satellites in ring (default: 3)")
    parser.add_argument(
        "--stop-stage",
        type=int,
        default=None,
        help="Lowest stage MechJeb autostage may fire (required for launch/all; set to Terrier stage #)",
    )
    parser.add_argument("--fairing-alt", type=float, default=55.0, help="Fairing jettison alt in km (default: 55)")
    parser.add_argument("--dry-run", action="store_true", help="Pre-flight check only (launch/all)")
    parser.add_argument("--yes", action="store_true", help="Skip non-handover confirmation prompts")
    parser.add_argument("--host", default=None)
    parser.add_argument("--port", type=int, default=50000)
    args = parser.parse_args()

    phasing_pe_km = resonant_periapsis_km(args.alt, args.sats)

    try:
        with connect(name=f"Argus Constellation ({args.phase})", host=args.host, port=args.port) as conn:
            ctx = FlightContext(conn)
            ctx.require_flight(require_mechjeb=True)

            if args.phase == "all":
                if not run_launch(ctx, args):
                    return 1
                if args.dry_run:
                    return 0
                if not run_transfer(ctx, args, phasing_pe_km):
                    return 1
                if args.sats > 1:
                    if not run_deploy_loop(ctx, args):
                        return 1
                    if ctx.confirm("Switched back to Argus 2 carrier and ready to deorbit it?", auto_yes=False):
                        run_deorbit_carrier(ctx, args)
                else:
                    print(
                        "\nIris-1 is in orbit! If you brought a separate carrier stage, detach Iris-1,\n"
                        "switch to the carrier, and run `--phase deorbit-carrier` to dispose of it."
                    )
                return 0

            if args.phase == "launch":
                return 0 if run_launch(ctx, args) else 1
            if args.phase == "transfer":
                return 0 if run_transfer(ctx, args, phasing_pe_km) else 1
            if args.phase == "deploy-loop":
                return 0 if run_deploy_loop(ctx, args) else 1
            if args.phase == "circularize-sat":
                return 0 if run_circularize_sat(ctx, args) else 1
            if args.phase == "deorbit-carrier":
                return 0 if run_deorbit_carrier(ctx, args) else 1
    except KeyboardInterrupt:
        print("\nDetached from mission script (you can resume any step with --phase <phase>).")
        return 0

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
