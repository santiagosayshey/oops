"""Payload activation helpers (solar panels, antennas, SCANsat)."""

from __future__ import annotations

from .connection import FlightContext
from .log import get_logger

log = get_logger("payload")


def deploy_solar_and_antennas(ctx: FlightContext) -> None:
    """Extend all deployable solar panels and antennas via MechJeb Utilities."""
    utils = ctx.mj.utilities
    utils.solar_panels.extend_all()
    utils.antennas.extend_all()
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
