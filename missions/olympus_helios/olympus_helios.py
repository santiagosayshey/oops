"""Olympus Helios — Reusable Helios 2 cargo sortie delivering Olympus modules to 150 km station orbit."""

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

PHASING_ALT_KM = 120.0
STATION_TARGET = "Olympus"

with Mission("Olympus Helios", contract=CONTRACT) as mission:
    craft = mission.craft()
    helios = Helios2(craft)

    if mission.step("ascent_to_orbit"):
        phases.verify_contract(craft)
        helios.preflight(max_crew=CONTRACT.max_crew)
        phases.liftoff(
            craft,
            "Kerbin",
            stages=HELIOS_2,
            alt_km=PHASING_ALT_KM,
            inc_deg=0.0,
        )
        helios.deploy_solar()
        craft.log_status("Helios 2 120 km phasing orbit arrival")
        craft.screenshot("helios_2_phasing_orbit")

    if mission.step("station_rendezvous"):
        craft.require_vessel(part_name=HELIOS_2.fallback_probe_part, max_crew=CONTRACT.max_crew)
        # Preserve internal crossfeed on carried station modules; Helios 2 bay ports stay locked.
        phases.arm_stage(craft, HELIOS_2, disable_crossfeed=False, rcs=True)
        if not mission.dry_run:
            craft.set_engine_mode("ClosedCycle", auto_switch=False)
        craft.require(
            helios.rendezvous(STATION_TARGET, early_standoff_m=500.0),
            "Helios 2 rendezvous to standoff off Olympus",
        )
        craft.log_status("Helios 2 Olympus standoff")
        craft.screenshot("helios_2_olympus_standoff")

    if mission.step("cargo_release"):
        craft.require_vessel(part_name=HELIOS_2.fallback_probe_part, max_crew=CONTRACT.max_crew)
        craft.warp_to_daylight(min_daylight_s=600.0)
        # Open cargo bays without touching non-retractable M05/M07 solar blankets or payload dishes.
        helios.deploy_payload(open_bay=True, deploy_dish=False, deploy_solar=True)
        phases.handover(
            mission,
            craft,
            safe=(HELIOS_2,),
            until_present=(HELIOS_2,),
            until_solo=True,
            require_pause=True,
            prompt=(
                "Undock payload from bay, dock it to Olympus, and focus solo Helios 2.\n"
                "Press Continue to close bays and return to KSC."
            ),
        )
        craft.require_vessel(part_name=HELIOS_2.fallback_probe_part, max_crew=CONTRACT.max_crew)
        helios.stow_payload()
        craft.screenshot("helios_2_bay_closed")

    if mission.step("ksc_return"):
        craft.require_vessel(part_name=HELIOS_2.fallback_probe_part, max_crew=CONTRACT.max_crew)
        if craft.vessel.orbit.periapsis_altitude / 1000.0 > 70.0:
            phases.deorbit(craft, "Kerbin", actor=HELIOS_2, daylight=True)
            craft.log_status("Helios 2 deorbit complete")
        else:
            helios.stow_payload()
        phases.reenter(craft, "Kerbin", actor=HELIOS_2)
        craft.screenshot("helios_2_runway_rollout")
        craft.log_status("Helios 2 KSC return complete")
