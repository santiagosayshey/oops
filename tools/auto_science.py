#!/usr/bin/env python3
"""Standalone CLI wrapper for OOPS FSW ScienceManager."""

from __future__ import annotations

import argparse
from pathlib import Path
import sys
import time

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from fsw import FlightContext, ScienceManager, connect, setup_logging, teardown_logging
from fsw.science import DEFAULT_TRANSMIT_PATTERNS


def main() -> int:
    parser = argparse.ArgumentParser(description="Run and keep/transmit science experiments automatically.")
    parser.add_argument("--host", default=None, help="kRPC server IP (default: 127.0.0.1 / WSL host)")
    parser.add_argument("--port", type=int, default=50000, help="kRPC server port (default: 50000)")
    parser.add_argument("--mode", choices=("auto", "keep", "transmit"), default="auto", help="Science handling mode")
    parser.add_argument(
        "--transmit",
        nargs="*",
        default=list(DEFAULT_TRANSMIT_PATTERNS),
        help="Substrings (name/title) of experiments to transmit in auto mode",
    )
    parser.add_argument("--min-alt", type=float, default=0.0, help="Min altitude in km before running experiments")
    parser.add_argument("--min-science", type=float, default=0.1, help="Min remaining science (default: 0.1)")
    parser.add_argument("--min-ec", type=float, default=15.0, help="Min EC required before transmitting (default: 15)")
    parser.add_argument("--force", action="store_true", help="Run even if remaining science is 0")
    parser.add_argument("--poll", type=float, default=0.5, help="Polling interval in seconds")
    parser.add_argument("--inspect", action="store_true", help="Print manifest and exit")
    args = parser.parse_args()

    mgr = ScienceManager(
        mode=args.mode,
        transmit_patterns=tuple(args.transmit),
        min_alt_km=args.min_alt,
        min_science=args.min_science,
        min_ec=args.min_ec,
        force=args.force,
    )

    setup_logging("auto_science")
    conn = connect(name="Auto Science", host=args.host, port=args.port)

    try:
        with conn:
            ctx = FlightContext(conn)
            while True:
                if ctx.scene != "flight":
                    time.sleep(1.0)
                    continue
                if args.inspect:
                    mgr.print_manifest(ctx.vessel)
                    return 0
                mgr.tick(ctx)
                time.sleep(args.poll)
    except KeyboardInterrupt:
        return 0
    finally:
        teardown_logging()


if __name__ == "__main__":
    raise SystemExit(main())
