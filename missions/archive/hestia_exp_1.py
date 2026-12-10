"""Hestia Expedition 1 — Deliver station crew + science instruments to Hestia 1 and park CSM lifeboat."""

from __future__ import annotations

from pathlib import Path
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fsw import Failed, KEEP, Mission, Ok
from fsw.log import get_logger

log = get_logger("hestia_exp_1")


with Mission("Hestia Expedition 1") as mission:
    # Same 6-stage layout as Hestia Crew 1 (LES in Stage 3 with Poodle + Decoupler.2).
    craft = mission.craft(stages=["boosters", "core", "csm", "sm_sep", "drogues", "mains"])

    if mission.step("launch"):
        if len(craft.vessel.crew) < 2:
            craft.abort("Hestia Expedition 1 requires at least 2 crewmembers onboard.")
        match craft.launch_to_orbit(alt_km=150.0, inc_deg=0.0, stop_at="csm", rendezvous_target="Hestia 1"):
            case Ok():
                pass
            case Failed(reason=msg):
                craft.abort(f"Launch failed: {msg}")

    if mission.step("rendezvous"):
        results = craft.do_science(on_data=KEEP)
        kept = [r for r in results if r.status == "recorded"]
        if kept:
            log.info("Recorded %d LKO experiment(s) for PMA-4 'Nature' lab.", len(kept))
        match craft.rendezvous("Hestia 1", distance_m=100.0):
            case Ok():
                pass
            case Failed(reason=msg):
                craft.hand_over(f"Rendezvous did not finish cleanly: {msg}")

    if mission.step("dock"):
        match craft.dock_with("Hestia 1", speed_limit=0.5):
            case Ok():
                time.sleep(2.0)
            case Failed(reason=msg):
                craft.hand_over(f"Docking did not complete: {msg}")

        # Safe the parked CSM Poodle engine while docked at Hestia 1.
        for eng in craft.vessel.parts.engines:
            if eng.part.name == "liquidEngine2-2.v2" and eng.active:
                eng.active = False
                log.info("Safed parked CSM engine (%s) for station stay.", eng.part.title)

        log.info(
            "Hestia Expedition 1 docked and safed (%d crew aboard %s). "
            "Move Scientists into PMA-4 'Nature', process science into the lab, start research, "
            "then return to Space Center to accept 'Live for 90 Days in Space'.",
            len(craft.vessel.crew),
            craft.vessel.name,
        )
