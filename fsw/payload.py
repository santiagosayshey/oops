"""Payload activation helpers (solar panels, antennas, SCANsat)."""

from __future__ import annotations

import time

from .connection import FlightContext
from .log import get_logger

log = get_logger("payload")


def deploy_solar_and_antennas(ctx: FlightContext, *, open_bays: bool = False) -> None:
    """Extend all deployable solar panels and antennas (opening service/cargo bays only when open_bays=True)."""
    opened = 0
    if open_bays:
        for bay in ctx.vessel.parts.cargo_bays:
            try:
                if not bay.open:
                    bay.open = True
                    opened += 1
            except Exception:
                pass
        if opened:
            time.sleep(1.5)

    utils = ctx.mj.utilities
    utils.solar_panels.extend_all()
    utils.antennas.extend_all()

    if open_bays:
        # Fallback for panels stowed inside freshly opened service bays that MechJeb skipped.
        for sp in ctx.vessel.parts.solar_panels:
            try:
                if sp.deployable and not sp.deployed:
                    sp.deployed = True
            except Exception:
                pass

    if opened:
        log.info("Opened %d service/cargo bay(s) and extended solar panels/antennas.", opened)
    else:
        log.info("Extended solar panels and antennas.")


def start_scansat_scanners(ctx: FlightContext) -> int:
    """Activate all SCANsat scanners on the active vessel. Returns count started."""
    ss = ctx.conn.scan_sat
    if not ss.available:
        log.warning("SCANsat service not available.")
        return 0
    started = 0
    for scanner in ss.scanners(ctx.vessel):
        if not scanner.active:
            scanner.active = True
            started += 1
            log.info("Started SCANsat scanner: %s", scanner.part.title)
    if started == 0:
        log.debug("All SCANsat scanners already active (or none present).")
    return started
