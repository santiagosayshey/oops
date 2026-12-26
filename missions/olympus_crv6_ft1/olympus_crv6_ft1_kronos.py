"""Olympus CRV-6 FT-1 Kronos — Solo Kronos 2 second-stage deorbit and KSC parachute-and-leg recovery."""

from __future__ import annotations

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from fsw import Mission, phases
from fsw.specs import KRONOS_2_S2, MissionContract, OLYMPUS_CRV6

CONTRACT = MissionContract(
    craft="VAB/Olympus CRV-6 FT-1",
    stages=(KRONOS_2_S2,),
    crew=(0, 0),
    body="Kerbin",
)

with Mission("Olympus CRV-6 FT-1 Kronos", contract=CONTRACT) as mission:
    craft = mission.craft()

    if mission.step("second_stage_deorbit"):
        phases.deorbit(
            craft,
            "Kerbin",
            actor=KRONOS_2_S2,
            forbid=(OLYMPUS_CRV6,),
            daylight=True,
        )
        craft.log_status("Post-deorbit trajectory")

    if mission.step("second_stage_reentry"):
        phases.reenter(
            craft,
            "Kerbin",
            actor=KRONOS_2_S2,
            forbid=(OLYMPUS_CRV6,),
        )
        craft.log_status("Kronos 2 second stage touchdown")
        mission.screenshot("kronos_2_ft1_recovery")
