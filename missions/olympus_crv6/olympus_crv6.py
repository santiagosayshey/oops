"""Olympus CRV-6 — Crewed Kronos 2 launch delivering a CRV-6 lifeboat to Olympus with upper-stage recovery."""

from __future__ import annotations

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from fsw import Mission, phases
from fsw.specs import KRONOS_2_S1, KRONOS_2_S2, MissionContract, OLYMPUS_CRV6

CONTRACT = MissionContract(
    craft="VAB/Olympus CRV-6",
    stages=(KRONOS_2_S1, KRONOS_2_S2, OLYMPUS_CRV6),
    crew=(1, 7),
    body="Kerbin",
)

TARGET_ALT_KM = 150.0
PHASING_ALT_KM = 115.0
STATION_TARGET = "Olympus"

with Mission("Olympus CRV-6", contract=CONTRACT) as mission:
    craft = mission.craft()

    if mission.step("pad_preflight"):
        phases.verify_contract(craft, CONTRACT)
        craft.log_status("pad")

    if mission.step("kerbin_launch"):
        phases.liftoff(
            craft,
            "Kerbin",
            stages=(KRONOS_2_S1, KRONOS_2_S2),
            alt_km=PHASING_ALT_KM,
            inc_deg=0.0,
            payload=(OLYMPUS_CRV6,),
        )
        craft.log_status(f"{PHASING_ALT_KM:.0f} km phasing orbit arrival")
        mission.screenshot("olympus_crv6_orbit")

    if mission.step("station_rendezvous"):
        phases.rendezvous(
            craft,
            STATION_TARGET,
            actor=KRONOS_2_S2,
            passive=(OLYMPUS_CRV6,),
            rcs=True,
        )
        craft.log_status("Olympus 100 m standoff")
        mission.screenshot("olympus_crv6_standoff")

    if mission.step("station_docking"):
        # Operator decouples CRV-6, docks it to Olympus, and returns focus to solo Kronos 2.
        phases.handover(
            mission,
            craft,
            safe=(KRONOS_2_S2, OLYMPUS_CRV6),
            until_present=(KRONOS_2_S2,),
            until_absent=(OLYMPUS_CRV6,),
            until_solo=True,
            require_pause=True,
            prompt=(
                "Decouple CRV-6, dock it to Olympus, and switch back to solo Kronos 2.\n"
                "Press Continue to deorbit and recover Kronos 2 at KSC."
            ),
        )
        craft.log_status("Solo Kronos 2 post-release")
        mission.screenshot("olympus_crv6_release")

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
        craft.log_status("Kronos 2 upper stage touchdown")
        mission.screenshot("kronos_2_recovery")
