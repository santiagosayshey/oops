#!/usr/bin/env python3
"""Iris 5 — Keostationary Relay Satellite (2,863.33 km @ 0.0° directly over KSC).

Clears 'Geostationary Satellite' (unlocking 'Satellite of The Mun'!) and parks a
permanent 24/7 overhead relay tower directly above KSC (-74.56° longitude).

Autonomous end-to-end flight profile:
  1. Launch into 100 km @ 0.0° equatorial parking orbit.
  2. Time Hohmann transfer burn so Apoapsis (2,863.33 km) arrives directly over KSC.
  3. Circularize at Apoapsis -> T = 05:59:09 (exact Kerbin sidereal day!).
  4. Trim inclination (< 0.15°) and Ap/Pe (< 5 km) if needed.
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
    change_inclination,
    change_periapsis,
    circularize,
    clear_nodes,
    connect,
    deploy_solar_and_antennas,
    launch_to_orbit,
)

KERBIN_RADIUS_M = 600_000.0
KERBIN_MU = 3.5316e12
KERBIN_SIDEREAL_DAY_S = 21_549.425
GEO_ALT_KM = 2863.334
KSC_LON_DEG = -74.56


def format_period(sec: float) -> str:
    h = int(sec // 3600)
    m = int((sec % 3600) // 60)
    s = int(sec % 60)
    return f"{h:02d}:{m:02d}:{s:02d}"


def compute_geo_burn_lead_s(ctx: FlightContext, target_lon_deg: float) -> tuple[float, float]:
    """Return (lead_s, burn_lon_deg) so Hohmann transfer arrives at Ap over target_lon_deg."""
    v = ctx.vessel
    o = v.orbit
    kerbin = o.body
    lon_now = v.flight(kerbin.reference_frame).longitude

    r_p = o.semi_major_axis
    r_a = KERBIN_RADIUS_M + GEO_ALT_KM * 1000.0
    a_t = 0.5 * (r_p + r_a)
    t_half = math.pi * math.sqrt((a_t ** 3) / KERBIN_MU)

    omega_k = 360.0 / KERBIN_SIDEREAL_DAY_S  # deg/s eastward
    omega_s = 360.0 / o.period               # deg/s eastward
    omega_rel = omega_s - omega_k            # ground-track deg/s eastward

    transfer_lon_shift = 180.0 - omega_k * t_half
    burn_lon = ((target_lon_deg - transfer_lon_shift + 180.0) % 360.0) - 180.0
    dlon = (burn_lon - lon_now) % 360.0
    lead_s = dlon / omega_rel
    synodic_period = 360.0 / omega_rel
    if lead_s < 90.0:
        lead_s += synodic_period
    return lead_s, burn_lon


def print_geo_summary(ctx: FlightContext) -> None:
    v = ctx.vessel
    o = v.orbit
    lon = v.flight(o.body.reference_frame).longitude
    print("\n=== IRIS 5 — KEOSTATIONARY ORBIT COMPLETE ===")
    print(f"  Ap / Pe     : {o.apoapsis_altitude / 1000.0:.2f} km × {o.periapsis_altitude / 1000.0:.2f} km (target {GEO_ALT_KM:.2f} km)")
    print(f"  Inclination : {math.degrees(o.inclination):.3f}° (target 0.000°)")
    print(f"  Eccentricity: {o.eccentricity:.5f}")
    print(f"  Period      : {format_period(o.period)} (target {format_period(KERBIN_SIDEREAL_DAY_S)})")
    print(f"  Longitude   : {lon:+.2f}° (KSC is {KSC_LON_DEG:+.2f}°)")


def main() -> int:
    parser = argparse.ArgumentParser(description="Iris 5 — Keostationary Relay Satellite over KSC.")
    parser.add_argument("--park-alt", type=float, default=100.0)
    parser.add_argument("--stop-stage", type=int, default=1, help="Autostage stop stage (default: 1)")
    parser.add_argument("--lon", type=float, default=KSC_LON_DEG, help="Target stationary longitude deg (default: -74.56 = KSC)")
    parser.add_argument("--phase", choices=("all", "launch", "geo", "trim"), default="all")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--host", default=None)
    parser.add_argument("--port", type=int, default=50000)
    args = parser.parse_args()

    try:
        with connect(name="Iris 5 (Keostationary)", host=args.host, port=args.port) as conn:
            ctx = FlightContext(conn)
            ctx.require_flight(require_mechjeb=True)

            if args.phase in ("all", "launch"):
                print("\n=== PHASE 1: EQUATORIAL PARKING ORBIT (100 km @ 0.0°) ===")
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

            if args.phase in ("all", "geo"):
                o = ctx.vessel.orbit
                if o.apoapsis_altitude / 1000.0 < GEO_ALT_KM - 100.0:
                    print(f"\n=== PHASE 2: HOHMANN TRANSFER TO KEOSTATIONARY ({GEO_ALT_KM:.2f} km over {args.lon:+.2f}°) ===")
                    ctx.wait_for_comms()
                    lead_s, burn_lon = compute_geo_burn_lead_s(ctx, args.lon)
                    print(f"  Timing transfer burn at lon {burn_lon:+.1f}° (T-{lead_s:.0f}s) to arrive over {args.lon:+.2f}°...")
                    change_apoapsis(
                        ctx,
                        GEO_ALT_KM,
                        time_ref="x_from_now",
                        lead_time=lead_s,
                        execute=True,
                        wait_comms=True,
                    )

                o = ctx.vessel.orbit
                if o.periapsis_altitude / 1000.0 < GEO_ALT_KM - 50.0:
                    print("\n=== PHASE 3: CIRCULARIZE AT KEOSTATIONARY APOAPSIS ===")
                    circularize(ctx, time_ref="apoapsis", execute=True, wait_comms=True)

            if args.phase in ("all", "geo", "trim"):
                print("\n=== PHASE 4: KEOSTATIONARY FINE TRIM ===")
                inc_deg = math.degrees(ctx.vessel.orbit.inclination)
                if inc_deg > 0.15:
                    print(f"  Zeroing inclination ({inc_deg:.2f}° -> 0.0°)...")
                    change_inclination(ctx, 0.0, time_ref="eq_ascending", execute=True, wait_comms=True)

                o = ctx.vessel.orbit
                ap_km = o.apoapsis_altitude / 1000.0
                pe_km = o.periapsis_altitude / 1000.0
                if abs(pe_km - GEO_ALT_KM) > 5.0:
                    print(f"  Trimming Pe {pe_km:.2f} -> {GEO_ALT_KM:.2f} km...")
                    change_periapsis(ctx, GEO_ALT_KM, time_ref="apoapsis", execute=True, wait_comms=True)
                o = ctx.vessel.orbit
                ap_km = o.apoapsis_altitude / 1000.0
                if abs(ap_km - GEO_ALT_KM) > 5.0:
                    print(f"  Trimming Ap {ap_km:.2f} -> {GEO_ALT_KM:.2f} km...")
                    change_apoapsis(ctx, GEO_ALT_KM, time_ref="periapsis", execute=True, wait_comms=True)

                clear_nodes(ctx)
                print_geo_summary(ctx)

    except KeyboardInterrupt:
        print("\nDetached cleanly (resume with --phase geo or --phase trim).")
        return 0
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
