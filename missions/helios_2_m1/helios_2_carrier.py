"""Helios 2 M1 Carrier — Crewed dual-payload 100 km Kerbin sortie and Runway 09 lifting return."""

from __future__ import annotations

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from fsw import Helios2, Mission, phases
from fsw.specs import (
    HELIOS_2,
    M1_PAYLOAD_1,
    M1_PAYLOAD_2_CAPSULE,
    M1_PAYLOAD_2_SM,
    MissionContract,
)

CONTRACT = MissionContract(
    craft="SPH/Helios 2 M1",
    stages=(HELIOS_2, M1_PAYLOAD_1, M1_PAYLOAD_2_SM, M1_PAYLOAD_2_CAPSULE),
    crew=(2, 5),
    body="Kerbin",
)

TARGET_ALT_KM = 100.0

with Mission("Helios 2 M1 Carrier", contract=CONTRACT) as mission:
    craft = mission.craft()
    ship = Helios2(craft)

    if mission.step("preflight"):
        phases.verify_contract(craft)
        ship.preflight(max_crew=CONTRACT.max_crew)
        phases.safe_stages(craft, (M1_PAYLOAD_1, M1_PAYLOAD_2_SM))
        craft.disable_docking_crossfeed()

    if mission.step("orbit_ascent"):
        phases.liftoff(
            craft,
            "Kerbin",
            stages=HELIOS_2,
            alt_km=TARGET_ALT_KM,
            inc_deg=0.0,
            payload=(M1_PAYLOAD_1, M1_PAYLOAD_2_SM, M1_PAYLOAD_2_CAPSULE),
        )
        craft.log_status("Helios 2 100 km orbit arrival")
        craft.screenshot("helios_2_orbit")

    if mission.step("payload_deployment"):
        craft.require_vessel(part_name=HELIOS_2.fallback_probe_part, max_crew=CONTRACT.max_crew)
        # Keep deploy_dish=False so payload DTS-M1 dishes stay stowed until after undock clear of bay.
        ship.deploy_payload(open_bay=True, deploy_dish=False, deploy_solar=True)
        phases.handover(
            mission,
            craft,
            safe=(HELIOS_2, M1_PAYLOAD_1, M1_PAYLOAD_2_SM),
            until_absent=(M1_PAYLOAD_1, M1_PAYLOAD_2_SM, M1_PAYLOAD_2_CAPSULE),
            until_solo=True,
            prompt=(
                "Unlock G-11 hinges, undock Payload 1 and Payload 2 clear, and focus Helios 2.\n"
                "Press Continue to close bays and return to KSC."
            ),
        )
        craft.require_vessel(part_name=HELIOS_2.fallback_probe_part, max_crew=CONTRACT.max_crew)
        ship.stow_payload()
        craft.screenshot("helios_2_bay_closed")

    if mission.step("kerbin_deorbit"):
        craft.require_vessel(part_name=HELIOS_2.fallback_probe_part, max_crew=CONTRACT.max_crew)
        phases.deorbit(craft, "Kerbin", actor=HELIOS_2, daylight=True)
        craft.log_status("Helios 2 deorbit complete")

    if mission.step("kerbin_landing"):
        craft.require_vessel(part_name=HELIOS_2.fallback_probe_part, max_crew=CONTRACT.max_crew)
        phases.reenter(craft, "Kerbin", actor=HELIOS_2, runway_end="09")
        craft.screenshot("helios_2_runway_rollout")
        craft.log_status("Helios 2 Runway 09 landing complete — fly payload_2_service.py next")
