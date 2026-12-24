"""Olympus F1 — Titan 2 launch of Olympus Core Hub (M03) and Forward Hab (M02) to 150 km orbit with upper-stage recovery."""

from __future__ import annotations

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from fsw import Mission, phases
from fsw.specs import MissionContract, OLYMPUS_M03_M02, TITAN_2_S1, TITAN_2_S2

CONTRACT = MissionContract(
    craft="VAB/Olympus M2_3",
    stages=(TITAN_2_S1, TITAN_2_S2, OLYMPUS_M03_M02),
    crew=(0, 0),
    body="Kerbin",
)

with Mission("Olympus F1", contract=CONTRACT) as mission:
    craft = mission.craft()

    if mission.step("ascent"):
        phases.liftoff(
            craft,
            "Kerbin",
            stages=(TITAN_2_S1, TITAN_2_S2),
            alt_km=150.0,
            inc_deg=0.0,
            payload=(OLYMPUS_M03_M02,),
        )
        craft.log_status("150 km orbit arrival")
        mission.screenshot("olympus_f1_orbit")

    if mission.step("station_release"):
        # Operator decouples M03's bottom docking port in stable orbit; Titan 2 core is root so focus stays on S2.
        phases.separate(
            mission,
            craft,
            drop=OLYMPUS_M03_M02,
            retain=TITAN_2_S2,
            prompt=(
                "Decouple Olympus Core Hub's bottom docking port (keeping focus on Titan 2).\n"
                "Press Continue once Olympus is clear."
            ),
        )
        craft.log_status("Solo Titan 2 upper stage post-release")
        mission.screenshot("olympus_f1_release")

    if mission.step("booster_deorbit"):
        phases.deorbit(
            craft,
            "Kerbin",
            actor=TITAN_2_S2,
            forbid=(OLYMPUS_M03_M02,),
            daylight=True,
        )
        craft.log_status("Post-deorbit trajectory")

    if mission.step("booster_recovery"):
        phases.reenter(
            craft,
            "Kerbin",
            actor=TITAN_2_S2,
            forbid=(OLYMPUS_M03_M02,),
        )
        craft.log_status("Titan 2 upper stage touchdown")
        mission.screenshot("titan_2_recovery")
