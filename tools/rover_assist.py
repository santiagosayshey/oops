#!/usr/bin/env python3
"""Reusable Rover Driving Assist (MechJeb RoverAutopilot stability + kRPC wheel safety tuning).

Usage examples:
  .venv/bin/python tools/rover_assist.py --speed 10
  .venv/bin/python tools/rover_assist.py --speed 10 --cruise
  .venv/bin/python tools/rover_assist.py --speed 10 --lat -6.8895 --lon 128.8540 --name "Site Beta"
"""

from __future__ import annotations

import argparse
import math
from pathlib import Path
import sys
import time

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from fsw import connect


def _great_circle_dist_bearing(
    radius_m: float, lat1: float, lon1: float, lat2: float, lon2: float
) -> tuple[float, float]:
    """Return (distance_m, initial_bearing_deg) on a sphere of radius_m."""
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2.0) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2.0) ** 2
    dist_m = 2.0 * radius_m * math.asin(min(1.0, math.sqrt(a)))
    y = math.sin(dl) * math.cos(p2)
    x = math.cos(p1) * math.sin(p2) - math.sin(p1) * math.cos(p2) * math.cos(dl)
    bearing = (math.degrees(math.atan2(y, x)) + 360.0) % 360.0
    return dist_m, bearing


def _tune_wheels(
    wheels: list,
    *,
    friction: float,
    traction: float,
    brake_pct: float,
    steer_limit: float,
    spring: float | None = None,
    damper: float | None = None,
) -> None:
    """Apply baseline climbing-grip and anti-rollover tuning across all rover wheels."""
    for w in wheels:
        try:
            w.auto_friction_control = False
            w.manual_friction_control = friction
        except Exception:
            pass
        try:
            w.traction_control_enabled = traction > 0.0
            if traction > 0.0:
                w.traction_control = traction
        except Exception:
            pass
        try:
            if w.has_brakes:
                w.brakes = brake_pct
        except Exception:
            pass
        try:
            if w.has_suspension:
                if spring is not None:
                    w.suspension_spring_strength = spring
                if damper is not None:
                    w.suspension_damper_strength = damper
        except Exception:
            pass
        try:
            if w.steerable:
                w.steering_angle_auto = False
                w.steering_angle_limit = steer_limit
                w.steering_response_time = 0.5
        except Exception:
            pass


def _steer_for_speed(speed_ms: float, low_steer: float, high_steer: float, max_speed: float) -> float:
    """Linearly taper steering angle limit from low_steer (<= 3 m/s) to high_steer (>= max_speed)."""
    if speed_ms <= 3.0 or max_speed <= 3.0:
        return low_steer
    t = min(1.0, (speed_ms - 3.0) / max(1.0, max_speed - 3.0))
    return low_steer + t * (high_steer - low_steer)


def main() -> int:
    parser = argparse.ArgumentParser(description="OOPS Rover Driving Assist (stability, speed & steering guard).")
    parser.add_argument("--speed", type=float, default=10.0, help="Target max speed in m/s (default: 10)")
    parser.add_argument("--cruise", action="store_true", help="Enable MechJeb hands-free speed cruise control")
    parser.add_argument("--friction", type=float, default=2.0, help="Manual wheel friction 0..5 (default: 2.0)")
    parser.add_argument("--traction", type=float, default=0.0, help="Traction control 0=off..5 (default: 0.0)")
    parser.add_argument("--drive-max", type=float, default=65.0, help="Max wheel motor drive %% (default: 65)")
    parser.add_argument("--spring", type=float, default=None, help="Suspension spring strength (auto by body if unset)")
    parser.add_argument("--damper", type=float, default=1.3, help="Suspension damper strength (default: 1.3)")
    parser.add_argument("--brake", type=float, default=55.0, help="Wheel brake force %% (default: 55)")
    parser.add_argument("--steer-low", type=float, default=65.0, help="Steering limit %% at <=3 m/s (default: 65)")
    parser.add_argument("--steer-high", type=float, default=18.0, help="Steering limit %% at max speed (default: 18)")
    parser.add_argument("--lat", type=float, default=None, help="Optional target waypoint latitude (deg)")
    parser.add_argument("--lon", type=float, default=None, help="Optional target waypoint longitude (deg)")
    parser.add_argument("--name", default="Target", help="Optional target waypoint label")
    parser.add_argument("--host", default=None)
    parser.add_argument("--port", type=int, default=50000)
    args = parser.parse_args()

    with connect(name="OOPS Rover Assist", host=args.host, port=args.port) as conn:
        sc = conn.space_center
        mj = conn.mech_jeb
        v = sc.active_vessel
        wheels = list(v.parts.wheels)
        if not wheels:
            print(f"ERROR: No wheels found on active vessel '{v.name}'.", file=sys.stderr)
            return 1

        body = v.orbit.body
        spring = args.spring
        if spring is None:
            g = body.surface_gravity
            spring = 0.35 if g < 0.8 else (0.65 if g < 3.0 else 1.0)

        _tune_wheels(
            wheels,
            friction=args.friction,
            traction=args.traction,
            brake_pct=args.brake,
            steer_limit=args.steer_low,
            spring=spring,
            damper=args.damper,
        )

        ra = mj.rover_autopilot if mj.available else None
        if ra is not None:
            ra.stability_control = True
            ra.brake_on_energy_depletion = True
            ra.control_heading = False
            ra.speed = args.speed
            ra.control_speed = bool(args.cruise)

        mode = f"CRUISE {args.speed:.0f} m/s" if args.cruise else f"MANUAL (cap {args.speed:.0f} m/s)"
        print(
            f"Rover Assist ACTIVE on '{v.name}'@{body.name} ({len(wheels)} wheels) | {mode} | "
            f"fric={args.friction} tc={args.traction} spr={spring:.2f} dmp={args.damper:.1f} "
            f"drive<={args.drive_max:.0f}% steer={args.steer_low:.0f}%->{args.steer_high:.0f}%"
        )
        print("Press Ctrl+C to stop assist and engage brakes cleanly.\n")

        srf_frame = body.reference_frame
        last_steer = -1.0
        last_drive = -1.0

        try:
            while True:
                fl = v.flight(srf_frame)
                spd = abs(fl.horizontal_speed)
                tilt = math.hypot(fl.pitch, fl.roll)
                ec = v.resources.amount("ElectricCharge")
                ec_max = v.resources.max("ElectricCharge")

                # 1. Speed-sensitive steering limit (tight around boulders, gentle at cruise).
                steer = round(_steer_for_speed(spd, args.steer_low, args.steer_high, args.speed), 1)
                if abs(steer - last_steer) >= 1.5:
                    for w in wheels:
                        if w.steerable:
                            try:
                                w.steering_angle_limit = steer
                            except Exception:
                                pass
                    last_steer = steer

                # 2. In manual mode, taper motor drive limiter near max speed + engage MJ speed guard if overspeed.
                if not args.cruise:
                    if spd >= args.speed:
                        drive = 0.0
                    elif spd >= args.speed * 0.75:
                        drive = round(args.drive_max * (args.speed - spd) / (args.speed * 0.25), 0)
                    else:
                        drive = args.drive_max
                    if abs(drive - last_drive) >= 5.0:
                        for w in wheels:
                            if w.motor_enabled:
                                try:
                                    w.drive_limiter = drive
                                except Exception:
                                    pass
                        last_drive = drive
                    if ra is not None:
                        overspeed = spd > (args.speed + 1.0)
                        if ra.control_speed != overspeed:
                            ra.control_speed = overspeed

                wp_str = ""
                if args.lat is not None and args.lon is not None:
                    dist_m, brg = _great_circle_dist_bearing(
                        body.equatorial_radius, fl.latitude, fl.longitude, args.lat, args.lon
                    )
                    dist_fmt = f"{dist_m / 1000:.2f} km" if dist_m >= 1000.0 else f"{dist_m:.0f} m"
                    wp_str = f" | {args.name}: {dist_fmt} @ {brg:03.0f} deg"

                line = (
                    f"\rSpd {spd:4.1f}/{args.speed:.0f} m/s | Hdg {fl.heading:05.1f} | "
                    f"Tilt {tilt:4.1f} deg | Steer {steer:4.0f}% | EC {ec:4.0f}/{ec_max:.0f}{wp_str}   "
                )
                sys.stdout.write(line)
                sys.stdout.flush()
                time.sleep(0.25)
        except KeyboardInterrupt:
            print("\nStopping Rover Assist — restoring wheel drive limiters and engaging brakes.")
        finally:
            if ra is not None:
                try:
                    ra.control_speed = False
                    ra.control_heading = False
                except Exception:
                    pass
            for w in wheels:
                try:
                    if w.motor_enabled:
                        w.drive_limiter = 100.0
                except Exception:
                    pass
            try:
                v.control.brakes = True
            except Exception:
                pass
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
