"""Hestia Return — Uncrewed Helios 2 flight to retrieve all 4 Hestia 1 crew and return to KSC."""

from __future__ import annotations

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from fsw import Helios2, Mission, phases
from fsw.specs import HELIOS_2, MissionContract

CONTRACT = MissionContract(
    craft="SPH/Helios 2",
    stages=(HELIOS_2,),
    crew=(0, 4),
    body="Kerbin",
)

TARGET_ALT_KM = 148.5
PHASING_ALT_KM = 100.0
STATION_TARGET = "Hestia 1"

with Mission("Hestia Return", contract=CONTRACT) as mission:
    craft = mission.craft()
    helios = Helios2(craft)

    if mission.step("ascent_to_orbit"):
        phases.verify_contract(craft)
        # Keep all 4 cockpit seats empty at launch for Hestia 1's crew.
        helios.preflight(max_crew=0)
        phases.liftoff(
            craft,
            "Kerbin",
            stages=HELIOS_2,
            alt_km=PHASING_ALT_KM,
            inc_deg=0.0,
        )
        helios.deploy_solar()
        craft.log_status(f"Helios 2 {PHASING_ALT_KM:.0f} km phasing orbit arrival")
        craft.screenshot("helios_2_phasing_orbit")

    if mission.step("station_rendezvous"):
        craft.require_vessel(part_name=HELIOS_2.fallback_probe_part, max_crew=0)
        if not mission.dry_run:
            craft.set_engine_mode("ClosedCycle", auto_switch=False)
        phases.rendezvous(
            craft,
            STATION_TARGET,
            actor=HELIOS_2,
            rcs=True,
        )
        craft.log_status("Helios 2 Hestia 1 standoff")
        craft.screenshot("helios_2_hestia_standoff")

    if mission.step("crew_embarkation"):
        craft.require_vessel(part_name=HELIOS_2.fallback_probe_part, max_crew=CONTRACT.max_crew)
        helios.prepare_for_docking()
        phases.handover(
            mission,
            craft,
            safe=(HELIOS_2,),
            until_present=(HELIOS_2,),
            until_solo=True,
            require_pause=True,
            prompt=(
                "Dock nose port to Hestia 1, board all 4 crew, and undock.\n"
                "Press Continue once clear for KSC return."
            ),
        )
        craft.require_vessel(part_name=HELIOS_2.fallback_probe_part, max_crew=CONTRACT.max_crew)
        helios.stow_payload()
        craft.log_status("Helios 2 post-embarkation ready for return")
        craft.screenshot("helios_2_crew_embarked")

    if mission.step("ksc_return"):
        craft.require_vessel(part_name=HELIOS_2.fallback_probe_part, max_crew=CONTRACT.max_crew)
        if craft.vessel.orbit.periapsis_altitude / 1000.0 > 70.0:
            phases.deorbit(craft, "Kerbin", actor=HELIOS_2, daylight=True)
            craft.log_status("Helios 2 deorbit complete")
        else:
            helios.prepare_for_reentry()
        phases.reenter(craft, "Kerbin", actor=HELIOS_2)
        craft.screenshot("helios_2_runway_rollout")
        craft.log_status("Helios 2 KSC return complete")
