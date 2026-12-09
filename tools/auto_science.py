#!/usr/bin/env python3
"""Standalone CLI auto-science monitor for manual flights."""

from __future__ import annotations

import argparse
from collections import Counter
from pathlib import Path
import sys
import time

import krpc

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from fsw import FlightContext, connect, get_logger, setup_logging, teardown_logging
from fsw.connection import format_alt

log = get_logger("auto_science")
DEFAULT_TRANSMIT_PATTERNS = ("temp", "telemetry", "baro", "pressure")


def should_transmit(exp_name: str, exp_title: str, patterns: tuple[str, ...]) -> bool:
    haystack = f"{exp_name} {exp_title}".lower()
    return any(p.lower() in haystack for p in patterns)


class ScienceManager:
    """Stateful background science runner for manual flights."""

    def __init__(
        self,
        mode: str = "auto",
        transmit_patterns: tuple[str, ...] = DEFAULT_TRANSMIT_PATTERNS,
        min_alt_km: float = 0.0,
        min_science: float = 0.1,
        min_ec: float = 15.0,
        force: bool = False,
    ) -> None:
        if mode not in ("auto", "keep", "transmit"):
            raise ValueError(f"Invalid science mode: {mode}")
        self.mode = mode
        self.transmit_patterns = transmit_patterns
        self.min_alt_km = min_alt_km
        self.min_science = min_science
        self.min_ec = min_ec
        self.force = force
        self.done_subjects: set[str] = set()
        self.low_ec_warned: set[str] = set()
        self._last_vessel_name: str | None = None
        self._last_zone: tuple[str, str, str] | None = None

    def _will_transmit(self, name: str, title: str) -> bool:
        if self.mode == "keep":
            return False
        if self.mode == "transmit":
            return True
        return should_transmit(name, title, self.transmit_patterns)

    def print_manifest(self, vessel) -> None:
        counts: Counter[tuple[str, str, str]] = Counter()
        for exp in vessel.parts.experiments:
            tx = self._will_transmit(exp.name, exp.title)
            counts[(exp.title, exp.name, "TRANSMIT" if tx else "KEEP")] += 1
        summary = ", ".join(f"{n}x {title} ({action})" for (title, _name, action), n in sorted(counts.items()))
        log.info("Detected science experiments: %s", summary or "none")

    def tick(self, ctx: FlightContext) -> None:
        if ctx.scene != "flight":
            self._last_vessel_name = None
            self._last_zone = None
            return

        vessel = ctx.vessel
        if vessel.name != self._last_vessel_name:
            self._last_vessel_name = vessel.name
            self.done_subjects.clear()
            self.low_ec_warned.clear()
            self._last_zone = None
            log.info("Tracking %s (mode=%s, min_alt=%.1f km).", vessel.name, self.mode, self.min_alt_km)
            self.print_manifest(vessel)

        alt = vessel.flight().mean_altitude
        situation = vessel.situation.name
        biome = vessel.biome
        ec, ec_max = ctx.ec()

        band = ("high" if alt >= 18000 else "low") if situation == "flying" else ""
        zone_key = (situation, band, biome)
        if zone_key != self._last_zone:
            self._last_zone = zone_key
            label = f"{situation}_{band}" if band else situation
            log.info("Science zone: %s | %s | %s | EC %.0f/%.0f", format_alt(alt), label, biome, ec, ec_max)

        if alt < self.min_alt_km * 1000.0:
            return

        for exp in vessel.parts.experiments:
            try:
                if exp.inoperable or exp.has_data or not exp.available:
                    continue
                subj = exp.science_subject
                if subj is None or subj.id in self.done_subjects:
                    continue
                remaining = max(0.0, subj.science_cap - subj.science)
                if not self.force and (subj.is_complete or remaining < self.min_science):
                    self.done_subjects.add(subj.id)
                    continue

                tx = self._will_transmit(exp.name, exp.title)
                if tx:
                    if not vessel.comms.can_transmit_science or ec < self.min_ec:
                        if subj.id not in self.low_ec_warned:
                            log.debug("Holding transmit for %s (%s).", exp.title, subj.title)
                            self.low_ec_warned.add(subj.id)
                        continue
                    exp.run()
                    for _ in range(40):
                        if exp.has_data:
                            break
                        time.sleep(0.05)
                    val = sum(d.transmit_value for d in exp.data) if exp.data else remaining
                    exp.transmit()
                    self.done_subjects.add(subj.id)
                    log.info("Transmitted %s: %s (~%.1f sci).", exp.title, subj.title, val)
                    time.sleep(0.3)
                    ec, _ = ctx.ec()
                else:
                    if exp.deployed:
                        continue
                    exp.run()
                    for _ in range(40):
                        if exp.has_data:
                            break
                        time.sleep(0.05)
                    val = sum(d.science_value for d in exp.data) if exp.data else remaining
                    self.done_subjects.add(subj.id)
                    log.info("Recorded %s: %s (~%.1f sci).", exp.title, subj.title, val)
            except (krpc.error.RemoteError, krpc.error.ServerError) as exc:
                log.debug("Science tick skipped during vessel change: %s", exc)
                break


def main() -> int:
    parser = argparse.ArgumentParser(description="Run and keep/transmit science experiments automatically.")
    parser.add_argument("--host", default=None, help="kRPC server IP (default: auto)")
    parser.add_argument("--port", type=int, default=50000, help="kRPC server port (default: 50000)")
    parser.add_argument("--mode", choices=("auto", "keep", "transmit"), default="auto")
    parser.add_argument("--transmit", nargs="*", default=list(DEFAULT_TRANSMIT_PATTERNS))
    parser.add_argument("--min-alt", type=float, default=0.0)
    parser.add_argument("--min-science", type=float, default=0.1)
    parser.add_argument("--min-ec", type=float, default=15.0)
    parser.add_argument("--force", action="store_true")
    parser.add_argument("--poll", type=float, default=0.5)
    parser.add_argument("--inspect", action="store_true")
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
