#!/usr/bin/env python3
"""Selene 1 — Fully Autonomous Uncrewed Mun Flyby, Science Harvest & Return.

Runs completely hands-off end-to-end (--phase all, or resume any phase):
  1. launch : Launch to 100 km @ 0° Kerbin orbit (all Science Jr/Goo saved for the Mun!)
  2. tmi    : Hohmann transfer to the Mun + course correction to Mun Pe = 28 km
  3. flyby  : Auto-drops warp at Mun SOI -> harvests Mun Space High (>60 km) &
              Space Low (<60 km) science -> triggers 'Collect All' into Return Unit
  4. return : Sets Kerbin Pe = 34 km -> waits until Alt <= 150 km -> final Collect All
              -> decouples Terrier stage -> holds Retrograde -> arms chute -> touchdown!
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
    ScienceManager,
    change_periapsis,
    collect_all_science,
    connect,
    course_correction,
    deploy_solar_and_antennas,
    launch_to_orbit,
    reenter_and_land,
    transfer_to_body,
)


def run_launch(ctx: FlightContext, args: argparse.Namespace) -> bool:
    cfg = AscentConfig(
        alt_km=args.park_alt,
        inclination=0.0,
        stop_stage=args.stop_stage,
        fairing_alt_km=args.fairing_alt,
        deploy_panels=True,
        deploy_antennas=True,
    )
    ok = launch_to_orbit(ctx, cfg, dry_run=args.dry_run, auto_yes=not args.confirm)
    if ok and not args.dry_run:
        deploy_solar_and_antennas(ctx)
    return ok


def run_tmi(ctx: FlightContext, args: argparse.Namespace) -> bool:
    print("\n=== PHASE 2: TRANS-MUNAR INJECTION (TMI) ===")
    print(f"  Current : {ctx.status_line()}")
    if args.confirm and not ctx.confirm("Plan & execute Hohmann transfer to the Mun?"):
        return False

    transfer_to_body(ctx, "Mun", plan_capture=False, execute=True, wait_comms=True)
    print(f"\n  TMI complete -> {ctx.status_line()}")

    # Check if next patch enters the Mun and tune closest approach Pe to args.mun_pe
    nxt = ctx.vessel.orbit.next_orbit
    if nxt is not None and nxt.body.name == "Mun":
        mun_pe_km = nxt.periapsis_altitude / 1000.0
        print(f"  Encountering Mun with predicted Pe = {mun_pe_km:.1f} km.")
        if abs(mun_pe_km - args.mun_pe) > 10.0 or mun_pe_km < 15.0:
            print(f"  Fine-tuning Mun closest approach to {args.mun_pe:.0f} km...")
            try:
                course_correction(ctx, final_pe_km=args.mun_pe, execute=True, wait_comms=True)
            except RuntimeError as exc:
                print(f"  [note] Course correction skipped: {exc}")
    else:
        print("  [note] Running course correction to lock Mun encounter...")
        try:
            course_correction(ctx, final_pe_km=args.mun_pe, execute=True, wait_comms=True)
        except RuntimeError as exc:
            print(f"  [note] Course correction note: {exc}")

    return True


def run_flyby_science(ctx: FlightContext, args: argparse.Namespace) -> bool:
    print("\n=== PHASE 3: MUN FLYBY SCIENCE HARVEST ===")
    print("  Coasting to Mun SOI (feel free to time-warp; script auto-drops warp at Mun SOI & 65 km!).")

    sci = ScienceManager(mode=args.science_mode, min_alt_km=0.0, min_ec=20.0)
    entered_mun = False
    dropped_low_warp = False
    last_print = 0.0

    while True:
        v = ctx.vessel
        body = v.orbit.body.name
        alt_km = v.flight().mean_altitude / 1000.0
        now = time.monotonic()

        if body == "Mun":
            if not entered_mun:
                entered_mun = True
                ctx.sc.rails_warp_factor = 0
                print(f"\n!!! ENTERED MUN SOI !!! {ctx.status_line()}")
                sci.print_manifest(v)

                # Safety guard: if mid-course burn left Mun Pe too low (or impact!), fix it immediately!
                mun_pe_km = v.orbit.periapsis_altitude / 1000.0
                if mun_pe_km < max(15.0, args.mun_pe - 8.0):
                    print(
                        f"  [SAFETY] Mun Pe is {mun_pe_km:.1f} km — executing immediate correction "
                        f"to {args.mun_pe:.0f} km!"
                    )
                    change_periapsis(ctx, args.mun_pe, time_ref="x_from_now", lead_time=30.0, execute=True, wait_comms=True)
                    print(f"  [SAFETY] Mun Pe secured -> {ctx.status_line()}")

            # Drop rails warp near the 60 km Space High -> Space Low boundary so science fires cleanly
            if not dropped_low_warp and alt_km <= 70.0:
                ctx.sc.rails_warp_factor = 0
                dropped_low_warp = True
                print(f"  [Mun] Crossing into Space Low (<60 km) — warp reset to 1x!")

            sci.tick(ctx)

            if now - last_print >= 3.0:
                zone = "Space Low (<60 km)" if alt_km < 60.0 else "Space High (>60 km)"
                print(f"  [Mun | {zone}] {ctx.status_line()}")
                last_print = now

        elif entered_mun and body == "Kerbin":
            ctx.sc.rails_warp_factor = 0
            print(f"\n=== EXITED MUN SOI -> BACK IN KERBIN SOI ===")
            print(f"  {ctx.status_line()}")
            break
        else:
            if now - last_print >= 4.0:
                print(f"  [coasting to Mun in {body} SOI] {ctx.status_line()}")
                last_print = now

        time.sleep(0.5)

    print("\nCollecting all Mun science into Experiment Return Unit...")
    collect_all_science(ctx.vessel)
    return True


def run_return(ctx: FlightContext, args: argparse.Namespace) -> bool:
    print("\n=== PHASE 4: KERBIN RETURN & ATMOSPHERIC REENTRY ===")
    print(f"  Current : {ctx.status_line()}")
    v = ctx.vessel
    if v.orbit.body.name != "Kerbin":
        print(f"  WARNING: Still in {v.orbit.body.name} SOI—wait until back in Kerbin SOI!", file=sys.stderr)
        return False

    pe_km = v.orbit.periapsis_altitude / 1000.0
    if pe_km > 40.0 or pe_km < 22.0:
        print(f"  Adjusting Kerbin Periapsis ({pe_km:.1f} km -> {args.reentry_pe:.0f} km)...")
        change_periapsis(ctx, args.reentry_pe, time_ref="x_from_now", lead_time=30.0, execute=True, wait_comms=True)

    print(f"\n  On Kerbin reentry trajectory -> {ctx.status_line()}")
    print("  Waiting until altitude drops below 150 km before decoupling Terrier (feel free to warp!)...")
    last_print = 0.0
    while True:
        v = ctx.vessel
        alt_km = v.flight().mean_altitude / 1000.0
        if alt_km <= 150.0:
            ctx.sc.rails_warp_factor = 0
            print(f"  Reached {alt_km:.1f} km — warp reset to 1x, starting reentry sequence!")
            break
        now = time.monotonic()
        if now - last_print >= 4.0:
            print(f"  [inbound to Kerbin] {ctx.status_line()}")
            last_print = now
        time.sleep(0.5)

    reenter_and_land(
        ctx,
        target_pe_km=args.reentry_pe,
        decouple_before_entry=True,
        collect_science=True,
        arm_chutes_alt_km=15.0,
        auto_yes=not args.confirm,
    )
    return True


def main() -> int:
    parser = argparse.ArgumentParser(description="Selene 1 — Autonomous Uncrewed Mun Flyby & Return.")
    parser.add_argument(
        "--phase",
        choices=("all", "launch", "tmi", "flyby", "return"),
        default="all",
        help="Mission phase to run (default: all)",
    )
    parser.add_argument("--park-alt", type=float, default=100.0, help="Kerbin parking orbit alt in km (default: 100)")
    parser.add_argument("--mun-pe", type=float, default=35.0, help="Target Mun flyby periapsis in km (default: 35)")
    parser.add_argument("--reentry-pe", type=float, default=40.0, help="Target Kerbin reentry Pe in km (default: 40)")
    parser.add_argument(
        "--science-mode",
        choices=("auto", "keep", "transmit"),
        default="auto",
        help="Mun science handling (default: auto = transmit Temp/Baro/Telem, keep SciJr/Goo)",
    )
    parser.add_argument(
        "--stop-stage",
        type=int,
        default=3,
        help="Lowest stage MechJeb autostage may fire (default: 3 = Terrier stage)",
    )
    parser.add_argument("--fairing-alt", type=float, default=55.0)
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--confirm", action="store_true", help="Pause for manual ENTER before major burns")
    parser.add_argument("--host", default=None)
    parser.add_argument("--port", type=int, default=50000)
    args = parser.parse_args()

    try:
        with connect(name=f"Selene 1 ({args.phase})", host=args.host, port=args.port) as conn:
            ctx = FlightContext(conn)
            ctx.require_flight(require_mechjeb=True)

            if args.phase in ("all", "launch"):
                if not run_launch(ctx, args):
                    return 1
                if args.dry_run or args.phase == "launch":
                    return 0
            if args.phase in ("all", "tmi"):
                if not run_tmi(ctx, args):
                    return 1
                if args.phase == "tmi":
                    return 0
            if args.phase in ("all", "flyby"):
                if not run_flyby_science(ctx, args):
                    return 1
                if args.phase == "flyby":
                    return 0
            if args.phase in ("all", "return"):
                return 0 if run_return(ctx, args) else 1
    except KeyboardInterrupt:
        print("\nDetached cleanly (resume anytime with --phase {tmi,flyby,return}).")
        return 0
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
