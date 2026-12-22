"""Orion 3 FT-1 — Uncrewed Kronos 1 / Athena 3 / Phoebe 3 Minmus orbital flight test."""

from __future__ import annotations

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from fsw import Mission, phases
from fsw.specs import (
    ATHENA_3_CM,
    ATHENA_3_SM,
    KRONOS_1_S1,
    KRONOS_1_S2,
    MissionContract,
    PHOEBE_3_ASCENT,
    PHOEBE_3_DESCENT,
)

CONTRACT = MissionContract(
    craft="VAB/Orion 3 FT-1",
    stages=(
        KRONOS_1_S1,
        KRONOS_1_S2,
        ATHENA_3_SM,
        ATHENA_3_CM,
        PHOEBE_3_DESCENT,
        PHOEBE_3_ASCENT,
    ),
    crew=(0, 0),
    body="Kerbin",
    extra_lv_dv_ms=650.0,
)

with Mission("Orion 3 FT-1", contract=CONTRACT) as mission:
    craft = mission.craft()

    if mission.step("ascent"):
        phases.liftoff(
            craft,
            "Kerbin",
            stages=(KRONOS_1_S1, KRONOS_1_S2),
            alt_km=100.0,
            payload=(ATHENA_3_SM, ATHENA_3_CM, PHOEBE_3_DESCENT, PHOEBE_3_ASCENT),
            deploy=(KRONOS_1_S2, ATHENA_3_SM, ATHENA_3_CM),
            stowed=(PHOEBE_3_DESCENT, PHOEBE_3_ASCENT),
        )
        craft.log_status("100 km orbit arrival")
        craft.screenshot("kerbin_orbit")

    if mission.step("minmus_transfer"):
        phases.flyby(
            craft,
            "Minmus",
            actor=KRONOS_1_S2,
            passive=(ATHENA_3_SM, ATHENA_3_CM, PHOEBE_3_DESCENT, PHOEBE_3_ASCENT),
            max_dv_ms=1150.0,
            max_wait_s=43200.0,
        )
        craft.log_status("Post-Minmus transfer")

    if mission.step("transposition_and_docking"):
        phases.separate(
            mission,
            craft,
            drop=KRONOS_1_S2,
            retain=ATHENA_3_SM,
            passive=(PHOEBE_3_DESCENT, PHOEBE_3_ASCENT),
            prompt=(
                "Separate Athena 3, dock onto Phoebe 3, detach Phoebe from Kronos upper stage, "
                "dispose upper stage, then focus Orion 3.\n"
                "Press Continue once clear."
            ),
        )
        if not phases.is_stage_attached(craft, PHOEBE_3_ASCENT):
            craft.abort("Phoebe 3 is not docked to Athena 3; dock before Minmus capture.")
        craft.log_status("Orion 3 docked transit")
        craft.screenshot("docked_transit")

    if mission.step("minmus_capture"):
        phases.capture(
            craft,
            "Minmus",
            actor=ATHENA_3_SM,
            passive=(PHOEBE_3_DESCENT, PHOEBE_3_ASCENT),
            alt_km=45.0,
            inc_deg=0.0,
            ellipse_ap_km=600.0,
            max_dv_ms=450.0,
        )
        craft.log_status("Minmus 45 km equatorial orbit")
        craft.screenshot("minmus_orbit")

    if mission.step("lander_operations"):
        phases.handover(
            mission,
            craft,
            safe=(ATHENA_3_SM, PHOEBE_3_DESCENT, PHOEBE_3_ASCENT),
            until_absent=(PHOEBE_3_DESCENT, PHOEBE_3_ASCENT),
            until_solo=True,
            prompt=(
                "Undock Phoebe 3, run orion_3_ft1_phoebe, redock if desired, "
                "then undock and impact Phoebe 3.\n"
                "Press Continue on solo Athena 3."
            ),
        )
        phases.arm_stage(craft, ATHENA_3_SM)
        craft.log_status("Solo Athena 3 ready for return")

    if mission.step("minmus_return"):
        phases.flyby(
            craft,
            "Kerbin",
            actor=ATHENA_3_SM,
            pe_km=122.0,
            align_polar=False,
            max_dv_ms=260.0,
        )
        craft.log_status("Minmus departure complete")

    if mission.step("kerbin_capture"):
        phases.capture(
            craft,
            "Kerbin",
            actor=ATHENA_3_SM,
            alt_km=122.0,
            inc_deg=0.0,
            ellipse_ap_km=6000.0,
            max_dv_ms=1100.0,
        )
        craft.log_status("Kerbin 122 km orbit arrival")

    if mission.step("deorbit"):
        phases.deorbit(craft, "Kerbin", actor=ATHENA_3_SM, capsule=ATHENA_3_CM)
        craft.log_status("Post-deorbit trajectory")

    if mission.step("reentry_and_splashdown"):
        phases.reenter(craft, "Kerbin", actor=ATHENA_3_CM, drop=ATHENA_3_SM)
        craft.screenshot("ksc_splashdown")
