#!/usr/bin/env python3
"""Standalone CLI wrapper for OOPS FSW orbital launch."""

from __future__ import annotations

import argparse
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from fsw import AscentConfig, FlightContext, connect, launch_to_orbit, setup_logging, teardown_logging


def main() -> int:
    parser = argparse.ArgumentParser(description="Launch active vessel to orbit via OOPS FSW + MechJeb.")
    parser.add_argument("--alt", type=float, default=110.0, help="Target orbit altitude in km (default: 110)")
    parser.add_argument("--inc", type=float, default=0.0, help="Target inclination in deg (default: 0)")
    parser.add_argument("--stop-stage", type=int, default=2, help="Lowest stage MechJeb autostaging may fire")
    parser.add_argument("--fairing-alt", type=float, default=55.0, help="Fairing jettison altitude in km")
    parser.add_argument("--max-aoa", type=float, default=5.0, help="Max Angle of Attack in deg")
    parser.add_argument("--max-q", type=float, default=20000.0, help="Max dynamic pressure in Pa")
    parser.add_argument("--turn-start-vel", type=float, default=None, help="Optional classic turn start velocity (m/s)")
    parser.add_argument("--host", default=None, help="kRPC server IP")
    parser.add_argument("--port", type=int, default=50000, help="kRPC server port")
    parser.add_argument("--dry-run", action="store_true", help="Pre-flight check & configure only")
    parser.add_argument("--yes", action="store_true", help="Skip launch confirmation")
    args = parser.parse_args()

    cfg = AscentConfig(
        alt_km=args.alt,
        inclination=args.inc,
        stop_stage=args.stop_stage,
        fairing_alt_km=args.fairing_alt,
        max_aoa=args.max_aoa,
        max_q=args.max_q,
        turn_start_vel=args.turn_start_vel,
    )

    setup_logging("launch_orbit")
    try:
        with connect(name="Launch Orbit", host=args.host, port=args.port) as conn:
            ctx = FlightContext(conn)
            try:
                ok = launch_to_orbit(ctx, cfg, dry_run=args.dry_run, auto_yes=args.yes)
                return 0 if ok else 1
            except KeyboardInterrupt:
                return 0
    finally:
        teardown_logging()


if __name__ == "__main__":
    raise SystemExit(main())
