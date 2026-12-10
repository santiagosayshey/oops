"""Hestia Depot 1 — Heavy launch of full Jumbo-64 orange fuel depot + 5-port refueling pier to Hestia 1."""

from __future__ import annotations

from pathlib import Path
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fsw import Failed, Mission, Ok
from fsw.log import get_logger

log = get_logger("hestia_depot_1")


def _find_tug_decoupler(vessel):
    """Find the TD-12 decoupler directly attached to the expendable Poodle tug's Probodobodyne DSK."""
    for dsk in vessel.parts.with_name("nfex-probe-dsk-1"):
        neighbors = [p for p in [dsk.parent, *list(dsk.children)] if p is not None]
        for p in neighbors:
            if p.decoupler is not None and not p.decoupler.decoupled:
                return p.decoupler
    return None


def _switch_to_tug(sc, station_vessel) -> bool:
    """Focus the newly detached expendable DSK + Poodle delivery tug (by identity, not vessel name)."""
    for v in sc.vessels:
        try:
            if v == station_vessel:
                continue
            if v.parts.with_name("nfex-probe-dsk-1") and v.parts.with_name("liquidEngine2-2.v2"):
                sc.active_vessel = v
                time.sleep(1.5)
                log.info("Switched active vessel to detached tug '%s'.", v.name)
                return True
        except Exception:
            continue
    return False


with Mission("Hestia Depot 1") as mission:
    # 5-stage layout matching Hestia Depot 1.craft: 4=3x Mainsails, 3=side cores, 2=TD-25, 1=Poodle (stop), 0=TD-12 tug sep.
    craft = mission.craft(stages=["boosters", "side_sep", "core_sep", "tug", "tug_sep"])

    if mission.step("launch"):
        if len(craft.vessel.crew) > 0:
            craft.abort(f"Hestia Depot 1 should be uncrewed (found {[c.name for c in craft.vessel.crew]}).")
        # Standard 55 km upper-atmo fairing pop (fairing base is safely above core TD-25 decoupler).
        match craft.launch_to_orbit(
            alt_km=150.0,
            inc_deg=0.0,
            stop_at="tug",
            fairing_alt_km=55.0,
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
        match craft.dock_with("Hestia 1", speed_limit=1.0):
            case Ok():
                time.sleep(3.0)
            case Failed(reason=msg):
                craft.hand_over(f"Docking did not complete: {msg}")

    tug_detached = False
    if mission.step("detach_tug"):
        station_vessel = craft.vessel
        dec = _find_tug_decoupler(station_vessel)
        if dec is None:
            log.info("No delivery tug attached — Hestia Depot 1 docked cleanly on its own RCS.")
        else:
            log.info("Decoupling expendable Poodle delivery tug (%s) from aft refueling pier.", dec.part.title)
            dec.decouple()
            time.sleep(15.0)

            if not _switch_to_tug(mission.ctx.sc, station_vessel):
                craft.hand_over("Could not auto-focus detached Poodle tug — switch to it manually to deorbit.")

            dsks = craft.vessel.parts.with_name("nfex-probe-dsk-1")
            if dsks:
                craft.vessel.parts.controlling = dsks[0]
            for eng in craft.vessel.parts.engines:
                if eng.part.name == "liquidEngine2-2.v2":
                    eng.active = True
            time.sleep(1.0)
            tug_detached = True

    if mission.step("deorbit_tug"):
        if tug_detached:
            # 120s lead time lets TD-12 ejection drift the tug well clear of Hestia 1 before Poodle ignites.
            craft.change_periapsis(20.0, at="x_from_now", lead_time=120.0)
            log.info(
                "Delivery tug deorbit burn complete (Pe %.1f km) — Hestia Depot 1 live with zero debris.",
                craft.vessel.orbit.periapsis_altitude / 1000.0,
            )
