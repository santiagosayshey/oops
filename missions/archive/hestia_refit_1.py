"""Hestia Refit 1 — Uncrewed Power, Cupola, S-1500 Snacks & EVA Repair Kits delivery to Hestia 1."""

from __future__ import annotations

from pathlib import Path
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fsw import Failed, Mission, Ok
from fsw.log import get_logger

log = get_logger("hestia_refit_1")


def _find_tug_decoupler(vessel):
    """Find the TD-12 decoupler directly attached to the expendable Probodobodyne DSK tug."""
    dsks = vessel.parts.with_name("nfex-probe-dsk-1")
    if not dsks:
        return None
    dsk = dsks[0]
    neighbors = [p for p in [dsk.parent, *list(dsk.children)] if p is not None]
    for p in neighbors:
        if p.decoupler is not None and not p.decoupler.decoupled:
            return p.decoupler
    return None


def _switch_to_tug(sc) -> bool:
    """Focus the detached expendable DSK delivery tug (leaving Hestia 1 in orbit)."""
    if "hestia 1" not in sc.active_vessel.name.lower() and sc.active_vessel.parts.with_name("nfex-probe-dsk-1"):
        return True
    for v in sc.vessels:
        try:
            if v == sc.active_vessel or "hestia 1" in v.name.lower():
                continue
            if v.parts.with_name("nfex-probe-dsk-1"):
                sc.active_vessel = v
                time.sleep(1.5)
                log.info("Switched active vessel to detached tug '%s'.", v.name)
                return True
        except Exception:
            continue
    return False


with Mission("Hestia Refit 1") as mission:
    # 4-stage layout: fairing staging disabled in VAB; core TD-12 + Terrier together in Stage 1 (tug).
    craft = mission.craft(stages=["boosters", "core", "tug", "tug_sep"])

    if mission.step("launch"):
        if len(craft.vessel.crew) > 0:
            craft.abort(
                f"Hestia Refit 1 should be uncrewed (found {[c.name for c in craft.vessel.crew]} in Cupola)."
            )
        # Cupola is inverted 180° — force upright Probodobodyne DSK as the launch control point!
        dsks = craft.vessel.parts.with_name("nfex-probe-dsk-1")
        if not dsks:
            craft.abort("Probodobodyne DSK ('nfex-probe-dsk-1') not found for upright launch control.")
        craft.vessel.parts.controlling = dsks[0]
        time.sleep(0.5)
        pitch = craft.vessel.flight().pitch
        if pitch < 70.0:
            craft.abort(f"Launch control point is not upright (pitch={pitch:.1f} deg; controlling={craft.vessel.parts.controlling.title}).")
        log.info("Launch control verified upright on %s (pitch %.1f deg).", dsks[0].title, pitch)

        match craft.launch_to_orbit(
            alt_km=150.0,
            inc_deg=0.0,
            stop_at="tug",
            fairing_alt_km=34.0,
            rendezvous_target="Hestia 1",
        ):
            case Ok():
                pass
            case Failed(reason=msg):
                craft.abort(f"Launch failed: {msg}")

    if mission.step("rendezvous"):
        match craft.rendezvous("Hestia 1", distance_m=100.0):
            case Ok():
                pass
            case Failed(reason=msg):
                craft.hand_over(f"Rendezvous did not finish cleanly: {msg}")

    if mission.step("dock"):
        match craft.dock_with("Hestia 1", speed_limit=0.5):
            case Ok():
                time.sleep(3.0)
            case Failed(reason=msg):
                craft.hand_over(f"Docking did not complete: {msg}")

    if mission.step("detach_tug"):
        dec = _find_tug_decoupler(craft.vessel)
        if dec is None:
            craft.hand_over("Could not locate TD-12 decoupler on Probodobodyne DSK tug.")
        log.info("Decoupling expendable delivery tug (%s) directly from Cupola.", dec.part.title)
        dec.decouple()
        time.sleep(15.0)

        if not _switch_to_tug(mission.ctx.sc):
            craft.hand_over("Could not auto-focus detached delivery tug — switch to it manually to deorbit.")

        dsks = craft.vessel.parts.with_name("nfex-probe-dsk-1")
        if dsks:
            craft.vessel.parts.controlling = dsks[0]
        time.sleep(1.0)

    if mission.step("deorbit_tug"):
        # 120s lead time lets TD-12 ejection drift the tug well clear of Hestia 1 before Terrier ignites.
        craft.change_periapsis(20.0, at="x_from_now", lead_time=120.0)
        log.info("Delivery tug deorbit burn complete (Pe %.1f km) — zero debris left in LKO.",
                 craft.vessel.orbit.periapsis_altitude / 1000.0)
