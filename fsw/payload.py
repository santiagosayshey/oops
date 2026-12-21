"""Payload activation helpers (solar panels, antennas, SCANsat)."""

from __future__ import annotations

import time

from .connection import FlightContext
from .log import get_logger

log = get_logger("payload")


def deploy_solar_and_antennas(
    ctx: FlightContext,
    *,
    deploy_panels: bool = True,
    deploy_antennas: bool = True,
    open_bays: bool = False,
) -> None:
    """Extend deployable solar panels and/or antennas (opening service/cargo bays only when open_bays=True)."""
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
    if deploy_panels:
        utils.solar_panels.extend_all()
        if open_bays:
            # Fallback for panels stowed inside freshly opened service bays that MechJeb skipped.
            for sp in ctx.vessel.parts.solar_panels:
                try:
                    if sp.deployable and not sp.deployed:
                        sp.deployed = True
                except Exception:
                    pass
    if deploy_antennas:
        utils.antennas.extend_all()

    items: list[str] = []
    if deploy_panels:
        items.append("solar panels")
    if deploy_antennas:
        items.append("antennas")
    if opened and items:
        log.info("Opened %d service/cargo bay(s) and extended %s.", opened, " and ".join(items))
    elif opened:
        log.info("Opened %d service/cargo bay(s).", opened)
    elif items:
        log.info("Extended %s.", " and ".join(items))


def stow_solar_and_antennas(
    ctx: FlightContext,
    *,
    retract_panels: bool = True,
    retract_antennas: bool = False,
    close_bays: bool = True,
) -> None:
    """Retract deployable solar panels/antennas and close service/cargo bays before landing or driving."""
    v = ctx.vessel
    panels = 0
    ants = 0
    bays = 0

    if retract_panels:
        for sp in v.parts.solar_panels:
            try:
                if sp.deployable and sp.deployed:
                    sp.deployed = False
                    panels += 1
            except Exception:
                pass

    if retract_antennas:
        for ant in v.parts.antennas:
            try:
                if ant.deployable and ant.deployed:
                    ant.deployed = False
                    ants += 1
            except Exception:
                pass

    if close_bays:
        for bay in v.parts.cargo_bays:
            try:
                if bay.open:
                    bay.open = False
                    bays += 1
            except Exception:
                pass

    if panels or ants or bays:
        log.info("Stowed payload (%d panel(s), %d antenna(s), %d bay(s)).", panels, ants, bays)
    else:
        log.debug("Payload already stowed.")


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


def start_fuel_cells(vessel, *, fuel: str = "LiquidFuel") -> int:
    """Start inactive resource converters whose inputs include `fuel` (skipping unused alternate modes)."""
    started = 0
    for rc in vessel.parts.resource_converters:
        for idx in range(rc.count):
            if fuel not in rc.inputs(idx):
                continue
            if not rc.active(idx):
                rc.start(idx)
                started += 1
    if started:
        log.info("Started %d %s fuel-cell converter(s) on %s.", started, fuel, vessel.name)
    else:
        log.debug("All %s fuel-cell converters already active (or none present).", fuel)
    return started
