"""Olympus Kronos — Reusable Kronos 2 launch delivering Olympus modules to 150 km station orbit with upper-stage recovery."""

from __future__ import annotations

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from fsw import Mission, phases
from fsw.specs import KRONOS_2_S1, KRONOS_2_S2, MissionContract, OLYMPUS_MODULE

CONTRACT = MissionContract(
    craft="VAB/Kronos 2",
    stages=(KRONOS_2_S1, KRONOS_2_S2),
    crew=(0, 0),
    body="Kerbin",
)

TARGET_ALT_KM = 150.0
PHASING_ALT_KM = 115.0
STATION_TARGET = "Olympus"

with Mission("Olympus Kronos", contract=CONTRACT) as mission:
    craft = mission.craft()

    if mission.step("ascent_to_orbit"):
        phases.liftoff(
            craft,
            "Kerbin",
            stages=(KRONOS_2_S1, KRONOS_2_S2),
            alt_km=PHASING_ALT_KM,
            inc_deg=0.0,
            deploy=(KRONOS_2_S2,),
        )
        craft.log_status(f"{PHASING_ALT_KM:.0f} km phasing orbit arrival")
        mission.screenshot("olympus_kronos_orbit")

    if mission.step("station_rendezvous"):
        phases.rendezvous(
            craft,
            STATION_TARGET,
            actor=KRONOS_2_S2,
            distance_m=100.0,
        )
        craft.log_status("Olympus 100 m standoff")
        mission.screenshot("olympus_kronos_standoff")

    if mission.step("module_release"):
        # Operator decouples the PreAttached module, docks it to Olympus, and returns focus to solo Kronos 2.
        phases.handover(
            mission,
            craft,
            safe=(KRONOS_2_S2,),
            until_absent=(OLYMPUS_MODULE,),
            until_present=(KRONOS_2_S2,),
            until_solo=True,
            require_pause=True,
            prompt=(
                "Decouple the module, dock it to Olympus, and focus solo Kronos 2.\n"
                "Press Continue to deorbit and recover the booster."
            ),
        )
        craft.log_status("Solo Kronos 2 post-release")
        mission.screenshot("olympus_kronos_release")

    if mission.step("booster_deorbit"):
        phases.deorbit(
            craft,
            "Kerbin",
            actor=KRONOS_2_S2,
            forbid=(OLYMPUS_MODULE,),
            daylight=True,
        )
        craft.log_status("Post-deorbit trajectory")

    if mission.step("booster_recovery"):
        phases.reenter(
            craft,
            "Kerbin",
            actor=KRONOS_2_S2,
            forbid=(OLYMPUS_MODULE,),
        )
        craft.log_status("Kronos 2 upper stage touchdown")
        mission.screenshot("kronos_2_recovery")
