"""Payload activation helpers (solar panels, antennas, deployable booms, cargo bays, SCANsat)."""

from __future__ import annotations

import math
import time

from .connection import FlightContext
from .log import get_logger

log = get_logger("payload")

_BAY_POLL_INTERVAL_S = 0.2
_BAY_POLL_TIMEOUT_S = 4.0
_RETRACT_POLL_INTERVAL_S = 0.2
_RETRACT_POLL_TIMEOUT_S = 8.0
# kRPC 0.8/0.9 CargoBay.state & SolarPanel.state use DeployableState (deployed/retracted/deploying/retracting/broken).
_BAY_STATE_MAP: dict[str, str] = {
    "deployed": "open",
    "retracted": "closed",
    "deploying": "opening",
    "retracting": "closing",
    "broken": "broken",
    "open": "open",
    "closed": "closed",
    "opening": "opening",
    "closing": "closing",
}
_DEPLOYABLE_STATE_NAMES = frozenset({
    "deployed",
    "extended",
    "retracted",
    "deploying",
    "extending",
    "retracting",
    "broken",
})
_RETRACTED_STATES = frozenset({"retracted", "stowed", "broken"})
_EXTENDED_STATES = frozenset({"extended", "deployed"})


def _is_in_atmosphere(vessel) -> bool:
    """Return True if `vessel` is currently inside a body's atmosphere."""
    orbit = getattr(vessel, "orbit", None)
    body = getattr(orbit, "body", None) if orbit is not None else None
    if body is None or getattr(body, "has_atmosphere", False) is not True:
        return False
    depth = getattr(body, "atmosphere_depth", None)
    if not (isinstance(depth, (int, float)) and not isinstance(depth, bool) and math.isfinite(depth) and depth > 0.0):
        return False
    try:
        alt = float(vessel.flight().mean_altitude)
    except Exception:
        return False
    return math.isfinite(alt) and alt < float(depth)


def _deployable_part_state(mod) -> str:
    """Read normalized deploy state ('retracted', 'extended', 'extending', 'retracting', 'broken', 'unknown')."""
    for fld in getattr(mod, "field_list", ()) or ():
        fname = str(getattr(fld, "name", "") or "").lower()
        fgui = str(getattr(fld, "gui_name", "") or "").lower()
        if fname in ("deploystate", "status", "state") or "status" in fgui or "state" in fgui:
            val = str(getattr(fld, "value", "") or "").strip().lower()
            if "retracting" in val:
                return "retracting"
            if "extending" in val:
                return "extending"
            if "retracted" in val or "stowed" in val:
                return "retracted"
            if "extended" in val or "deployed" in val:
                return "extended"
            if "broken" in val:
                return "broken"

    for ev in getattr(mod, "event_list", ()) or ():
        if getattr(ev, "active", True) is False:
            continue
        ename = str(getattr(ev, "name", "") or "").lower()
        egui = str(getattr(ev, "gui_name", "") or "").lower()
        if "toggle" in ename or "toggle" in egui:
            continue
        if "retract" in ename or "retract" in egui:
            return "extended"
        if "extend" in ename or "extend" in egui:
            return "retracted"
    return "unknown"


def _trigger_deployable_part(part, mod, *, extend: bool) -> bool:
    """Trigger explicit ExtendAction/Extend or RetractAction/Retract on ModuleDeployablePart (never Toggle)."""
    verb = "extend" if extend else "retract"
    exact_action = "extendaction" if extend else "retractaction"
    exact_event = "extend" if extend else "retract"
    ptitle = str(getattr(part, "title", None) or getattr(part, "name", "deployable part"))

    actions = list(getattr(mod, "action_list", ()) or ())
    exact_acts = []
    fuzzy_acts = []
    for act in actions:
        aname = str(getattr(act, "name", "") or "").lower()
        agui = str(getattr(act, "gui_name", "") or "").lower()
        if "toggle" in aname or "toggle" in agui:
            continue
        if aname == exact_action:
            exact_acts.append(act)
        elif verb in aname or verb in agui:
            fuzzy_acts.append(act)
    for act in exact_acts + fuzzy_acts:
        try:
            act.activated = True
            return True
        except Exception as exc:
            log.warning("Action '%s' failed on %s: %s", getattr(act, "name", verb), ptitle, exc)

    events = list(getattr(mod, "event_list", ()) or ())
    exact_evs = []
    fuzzy_evs = []
    for ev in events:
        if getattr(ev, "active", True) is False:
            continue
        ename = str(getattr(ev, "name", "") or "").lower()
        egui = str(getattr(ev, "gui_name", "") or "").lower()
        if "toggle" in ename or "toggle" in egui:
            continue
        if ename == exact_event:
            exact_evs.append(ev)
        elif verb in ename or verb in egui:
            fuzzy_evs.append(ev)
    for ev in exact_evs + fuzzy_evs:
        try:
            ev.trigger()
            return True
        except Exception as exc:
            log.warning("Event '%s' failed on %s: %s", getattr(ev, "name", verb), ptitle, exc)

    return False


def _iter_deployable_parts(vessel) -> list[tuple[object, object]]:
    """Return all `(part, module)` pairs on `vessel` carrying `ModuleDeployablePart`."""
    out: list[tuple[object, object]] = []
    parts = getattr(vessel, "parts", None)
    if parts is None:
        return out
    for part in getattr(parts, "all", ()) or ():
        for mod in getattr(part, "modules", ()) or ():
            if getattr(mod, "name", None) == "ModuleDeployablePart":
                out.append((part, mod))
    return out


def set_deployable_parts(vessel, *, extend: bool) -> tuple[int, list[tuple[object, object]]]:
    """Command all `ModuleDeployablePart` booms on `vessel` to extend or retract using explicit actions/events."""
    booms = _iter_deployable_parts(vessel)
    changed = 0
    tracked: list[tuple[object, object]] = []
    for part, mod in booms:
        state = _deployable_part_state(mod)
        if state == "broken":
            continue
        if extend:
            if state in _EXTENDED_STATES:
                continue
            if state == "extending":
                tracked.append((part, mod))
                continue
            if _trigger_deployable_part(part, mod, extend=True):
                changed += 1
                tracked.append((part, mod))
        else:
            if state in _RETRACTED_STATES:
                continue
            if state == "retracting":
                tracked.append((part, mod))
                continue
            if _trigger_deployable_part(part, mod, extend=False):
                changed += 1
                tracked.append((part, mod))
    return changed, tracked


def _bay_state_name(bay) -> str | None:
    """Normalize kRPC `CargoBay.state` (`DeployableState`: deployed/retracted/deploying/retracting/broken) to open/closed/opening/closing/broken."""
    st = getattr(getattr(bay, "state", None), "name", None)
    if isinstance(st, str):
        return _BAY_STATE_MAP.get(st.lower())
    return None


def _is_bay_in_target_state(bay, *, target_open: bool) -> bool:
    st = _bay_state_name(bay)
    if st == "broken":
        return True
    if st is not None:
        return st == ("open" if target_open else "closed")
    return bool(getattr(bay, "open", target_open)) is target_open


def _wait_for_bays(
    bays: list,
    *,
    target_open: bool,
    timeout_s: float = _BAY_POLL_TIMEOUT_S,
    poll_s: float = _BAY_POLL_INTERVAL_S,
) -> list:
    """Poll cargo/service bays until all reach `target_open` (step-bounded, returning any bays still not settled)."""
    if not bays:
        return []
    any_enum_state = any(_bay_state_name(b) is not None for b in bays)
    if not any_enum_state:
        time.sleep(timeout_s)
        return [b for b in bays if not _is_bay_in_target_state(b, target_open=target_open)]

    max_steps = max(1, int(round(timeout_s / poll_s)))
    for _ in range(max_steps):
        pending = [b for b in bays if not _is_bay_in_target_state(b, target_open=target_open)]
        if not pending:
            return []
        time.sleep(poll_s)
    return [b for b in bays if not _is_bay_in_target_state(b, target_open=target_open)]


def _is_panel_retracted(sp) -> bool:
    st = getattr(getattr(sp, "state", None), "name", None)
    if isinstance(st, str) and st.lower() in _DEPLOYABLE_STATE_NAMES:
        return st.lower() in _RETRACTED_STATES
    return not bool(getattr(sp, "deployed", False))


def _is_antenna_retracted(ant) -> bool:
    st = getattr(getattr(ant, "state", None), "name", None)
    if isinstance(st, str) and st.lower() in _DEPLOYABLE_STATE_NAMES:
        return st.lower() in _RETRACTED_STATES
    return not bool(getattr(ant, "deployed", False))


def deploy_solar_and_antennas(
    ctx: FlightContext,
    *,
    deploy_panels: bool = True,
    deploy_antennas: bool = True,
    open_bays: bool = False,
    deploy_booms: bool = False,
) -> None:
    """Extend deployable solar panels, antennas, and optional vacuum-only booms (polling bays until open)."""
    v = ctx.vessel
    opened_bays: list = []
    if open_bays:
        for bay in getattr(v.parts, "cargo_bays", ()) or ():
            try:
                if not bay.open:
                    bay.open = True
                    opened_bays.append(bay)
                elif _bay_state_name(bay) == "opening":
                    opened_bays.append(bay)
            except Exception:
                pass
        if opened_bays:
            still_opening = _wait_for_bays(opened_bays, target_open=True, timeout_s=_BAY_POLL_TIMEOUT_S)
            if still_opening:
                names = ", ".join(
                    str(getattr(getattr(b, "part", None), "title", None) or getattr(getattr(b, "part", None), "name", "bay"))
                    for b in still_opening
                )
                log.warning("Cargo/service bay(s) still not fully open after %.1f s: %s.", _BAY_POLL_TIMEOUT_S, names)

    utils = ctx.mj.utilities
    if deploy_panels:
        utils.solar_panels.extend_all()
        if open_bays:
            # Fallback for panels stowed inside freshly opened service bays that MechJeb skipped.
            for sp in v.parts.solar_panels:
                try:
                    if sp.deployable and not sp.deployed:
                        sp.deployed = True
                except Exception:
                    pass
    if deploy_antennas:
        utils.antennas.extend_all()

    booms_deployed = 0
    if deploy_booms:
        if _is_in_atmosphere(v):
            log.warning("Skipping deployable boom extension in atmosphere (vacuum only).")
        else:
            booms_deployed, _ = set_deployable_parts(v, extend=True)

    items: list[str] = []
    if deploy_panels:
        items.append("solar panels")
    if deploy_antennas:
        items.append("antennas")
    if booms_deployed:
        items.append(f"{booms_deployed} boom(s)")
    if opened_bays and items:
        log.info("Opened %d service/cargo bay(s) and extended %s.", len(opened_bays), " and ".join(items))
    elif opened_bays:
        log.info("Opened %d service/cargo bay(s).", len(opened_bays))
    elif items:
        log.info("Extended %s.", " and ".join(items))


def stow_solar_and_antennas(
    ctx: FlightContext,
    *,
    retract_panels: bool = True,
    retract_antennas: bool = False,
    close_bays: bool = True,
    retract_booms: bool = True,
) -> None:
    """Retract deployable panels, antennas, and booms, poll until stowed, then close and verify bays."""
    v = ctx.vessel
    panels = 0
    ants = 0
    booms = 0
    bays = 0

    tracked_panels: list = []
    tracked_ants: list = []
    tracked_booms: list[tuple[object, object]] = []

    if retract_panels:
        for sp in getattr(v.parts, "solar_panels", ()) or ():
            try:
                if sp.deployable and (sp.deployed or not _is_panel_retracted(sp)):
                    if sp.deployed:
                        sp.deployed = False
                        panels += 1
                    tracked_panels.append(sp)
            except Exception:
                pass

    if retract_antennas:
        for ant in getattr(v.parts, "antennas", ()) or ():
            try:
                if ant.deployable and (ant.deployed or not _is_antenna_retracted(ant)):
                    if ant.deployed:
                        ant.deployed = False
                        ants += 1
                    tracked_ants.append(ant)
            except Exception:
                pass

    if retract_booms:
        booms, tracked_booms = set_deployable_parts(v, extend=False)

    # Poll until all commanded deployables finish retracting BEFORE closing cargo/service bay doors.
    if tracked_panels or tracked_ants or tracked_booms:
        max_steps = max(1, int(round(_RETRACT_POLL_TIMEOUT_S / _RETRACT_POLL_INTERVAL_S)))
        for _ in range(max_steps):
            pending_p = [sp for sp in tracked_panels if not _is_panel_retracted(sp)]
            pending_a = [ant for ant in tracked_ants if not _is_antenna_retracted(ant)]
            pending_b = [(p, m) for p, m in tracked_booms if _deployable_part_state(m) not in _RETRACTED_STATES]
            if not (pending_p or pending_a or pending_b):
                break
            time.sleep(_RETRACT_POLL_INTERVAL_S)

    closed_bays: list = []
    if close_bays:
        for bay in getattr(v.parts, "cargo_bays", ()) or ():
            try:
                if bay.open:
                    bay.open = False
                    bays += 1
                    closed_bays.append(bay)
                elif _bay_state_name(bay) == "closing":
                    closed_bays.append(bay)
            except Exception:
                pass
        if closed_bays:
            _wait_for_bays(closed_bays, target_open=False, timeout_s=_BAY_POLL_TIMEOUT_S)

    # Post-stow verification: warn if anything targeted remains extended or open.
    still_out: list[str] = []
    if retract_panels:
        for sp in getattr(v.parts, "solar_panels", ()) or ():
            try:
                if sp.deployable and not _is_panel_retracted(sp):
                    still_out.append(str(getattr(getattr(sp, "part", None), "title", "solar panel")))
            except Exception:
                pass
    if retract_antennas:
        for ant in getattr(v.parts, "antennas", ()) or ():
            try:
                if ant.deployable and not _is_antenna_retracted(ant):
                    still_out.append(str(getattr(getattr(ant, "part", None), "title", "antenna")))
            except Exception:
                pass
    if retract_booms:
        for part, mod in _iter_deployable_parts(v):
            st = _deployable_part_state(mod)
            if st not in _RETRACTED_STATES and st != "unknown":
                still_out.append(str(getattr(part, "title", None) or getattr(part, "name", "deployable boom")))
    if close_bays:
        for bay in getattr(v.parts, "cargo_bays", ()) or ():
            try:
                if not _is_bay_in_target_state(bay, target_open=False):
                    still_out.append(str(getattr(getattr(bay, "part", None), "title", "cargo bay")))
            except Exception:
                pass

    if still_out:
        log.warning("Payload stow incomplete — item(s) still extended/open: %s.", ", ".join(still_out))

    if panels or ants or booms or bays:
        log.info(
            "Stowed payload (%d panel(s), %d antenna(s), %d boom(s), %d bay(s)).",
            panels,
            ants,
            booms,
            bays,
        )
    else:
        log.debug("Payload already stowed.")


def start_scansat_scanners(ctx: FlightContext) -> int:
    """Activate all inactive SCANsat scanners on the active vessel. Returns count started."""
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
