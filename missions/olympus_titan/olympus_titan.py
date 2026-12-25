"""Olympus Titan — Reusable Titan 2 launch delivering Olympus depot modules to 150 km orbit with upper-stage recovery."""

from __future__ import annotations

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from fsw import Mission, phases
from fsw.specs import MissionContract, OLYMPUS_MODULE, TITAN_2_S1, TITAN_2_S2

# Reusable bare-LV contract; live verify_contract() enforces Titan 2's 55-150 t suborbital S1 band on the pad.
CONTRACT = MissionContract(  # lint: ignore s1-suborbital
    craft="VAB/Titan 2",
    stages=(TITAN_2_S1, TITAN_2_S2),
    crew=(0, 0),
    body="Kerbin",
)

TARGET_ALT_KM = 150.0
PHASING_ALT_KM = 115.0
STATION_TARGET = "Olympus"

with Mission("Olympus Titan", contract=CONTRACT) as mission:
    craft = mission.craft()

    if mission.step("kerbin_launch"):
        phases.liftoff(
            craft,
            "Kerbin",
            stages=(TITAN_2_S1, TITAN_2_S2),
            alt_km=PHASING_ALT_KM,
            inc_deg=0.0,
            deploy=(TITAN_2_S2,),
        )
        craft.log_status(f"{PHASING_ALT_KM:.0f} km phasing orbit arrival")
        mission.screenshot("olympus_titan_orbit")

    if mission.step("station_rendezvous"):
        phases.rendezvous(
            craft,
            STATION_TARGET,
            actor=TITAN_2_S2,
            distance_m=100.0,
        )
        craft.log_status("Olympus 100 m standoff")
        mission.screenshot("olympus_titan_standoff")

    if mission.step("module_release"):
        # Operator separates the depot module(s), docks them to Olympus, and focuses solo Titan 2.
        phases.handover(
            mission,
            craft,
            safe=(TITAN_2_S2,),
            until_absent=(OLYMPUS_MODULE,),
            until_present=(TITAN_2_S2,),
            until_solo=True,
            require_pause=True,
            prompt=(
                "Separate the module(s), dock them to Olympus, and focus solo Titan 2.\n"
                "Press Continue to deorbit and recover the booster."
            ),
        )
        craft.log_status("Solo Titan 2 post-release")
        mission.screenshot("olympus_titan_release")

    if mission.step("booster_deorbit"):
        phases.deorbit(
            craft,
            "Kerbin",
            actor=TITAN_2_S2,
            forbid=(OLYMPUS_MODULE,),
            daylight=True,
        )
        craft.log_status("Post-deorbit trajectory")

    if mission.step("booster_recovery"):
        phases.reenter(
            craft,
            "Kerbin",
            actor=TITAN_2_S2,
            forbid=(OLYMPUS_MODULE,),
        )
        craft.log_status("Titan 2 upper stage touchdown")
        mission.screenshot("titan_2_recovery")
