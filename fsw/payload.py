"""Payload activation (solar panels, antennas, SCANsat) and booster disposal."""

from __future__ import annotations

import time

from .connection import FlightContext
from .log import get_logger
from .maneuver import set_smart_ass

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


def deorbit_active_stage(
    ctx: FlightContext,
    target_pe_km: float = 30.0,
    throttle: float = 0.5,
    wait_comms: bool = True,
) -> None:
    """Point retrograde and burn gently until periapsis drops below target_pe_km."""
    if wait_comms:
        ctx.wait_for_comms()

    log.info("Aligning retrograde to drop Pe below %.0f km.", target_pe_km)
    set_smart_ass(ctx, "retrograde")
    time.sleep(6.0)

    v = ctx.vessel
    v.control.throttle = throttle
    try:
        while v.orbit.periapsis_altitude > target_pe_km * 1000.0:
            if v.thrust <= 0.01:
                log.info("Stage out of fuel before reaching target Pe.")
                break
            time.sleep(0.2)
    finally:
        v.control.throttle = 0.0
        set_smart_ass(ctx, "off")

    log.info("Disposal complete -> %s", ctx.status_line())
