"""Artemis 4 — Uncrewed Kronos 2 launch delivering Phoebe 4 to Olympus Station with upper-stage recovery."""

from __future__ import annotations

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from fsw import Mission, phases
from fsw.specs import (
    KRONOS_2_S1,
    KRONOS_2_S2,
    MissionContract,
    PHOEBE_4,
)

CONTRACT = MissionContract(
    craft="Odysseus 4 Lander",
    stages=(KRONOS_2_S1, KRONOS_2_S2, PHOEBE_4),
    crew=(0, 0),
    body="Kerbin",
)

TARGET_ALT_KM = 150.0
PHASING_ALT_KM = 115.0
STATION_TARGET = "Olympus"

with Mission("Artemis 4 Phoebe", contract=CONTRACT) as mission:
    craft = mission.craft()

    if mission.step("kerbin_launch"):
        phases.liftoff(
            craft,
            "Kerbin",
            stages=(KRONOS_2_S1, KRONOS_2_S2),
            alt_km=PHASING_ALT_KM,
            inc_deg=0.0,
            deploy=(KRONOS_2_S2,),
        )
        craft.log_status(f"{PHASING_ALT_KM:.0f} km phasing orbit arrival")
        mission.screenshot("phoebe_4_orbit")

    if mission.step("station_rendezvous"):
        phases.rendezvous(
            craft,
            STATION_TARGET,
            actor=KRONOS_2_S2,
            passive=(PHOEBE_4,),
            body="Kerbin",
            distance_m=100.0,
        )
        craft.log_status("Olympus 100 m standoff")
        mission.screenshot("phoebe_4_standoff")

    if mission.step("lander_release"):
        # Operator separates Phoebe 4, berths it nose-to-nose on Odysseus 1, and focuses solo Kronos 2.
        phases.handover(
            mission,
            craft,
            safe=(KRONOS_2_S2, PHOEBE_4),
            until_absent=(PHOEBE_4,),
            until_present=(KRONOS_2_S2,),
            until_solo=True,
            require_pause=True,
            prompt=(
                "Separate Phoebe 4, berth it on Odysseus 1, and focus solo Kronos 2.\n"
                "Press Continue to deorbit and recover the upper stage."
            ),
        )
        craft.log_status("Solo Kronos 2 post-release")
        mission.screenshot("phoebe_4_release")

    if mission.step("booster_deorbit"):
        phases.deorbit(
            craft,
            "Kerbin",
            actor=KRONOS_2_S2,
            forbid=(PHOEBE_4,),
            daylight=True,
        )
        craft.log_status("Post-deorbit trajectory")

    if mission.step("booster_recovery"):
        phases.reenter(
            craft,
            "Kerbin",
            actor=KRONOS_2_S2,
            forbid=(PHOEBE_4,),
        )
        craft.log_status("Kronos 2 upper stage touchdown")
        mission.screenshot("kronos_2_recovery")
