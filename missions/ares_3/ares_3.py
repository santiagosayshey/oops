"""Ares 3 — Uncrewed Atlas 2 Duna landing, surface sample collection, and direct Kerbin return."""

from __future__ import annotations

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from fsw import BAROMETER, COLLECT, GRAVIOLI, Mission, THERMOMETER, phases
from fsw.specs import (
    ARES_3_ASCENT,
    ARES_3_CAPSULE,
    ARES_3_DESCENT,
    ATLAS_2_S1,
    ATLAS_2_S2,
    MissionContract,
)

CONTRACT = MissionContract(
    craft="VAB/Ares 3",
    stages=(ATLAS_2_S1, ATLAS_2_S2, ARES_3_DESCENT, ARES_3_ASCENT, ARES_3_CAPSULE),
    crew=(0, 0),
    body="Kerbin",
    extra_lv_dv_ms=1150.0,
)

with Mission("Ares 3", contract=CONTRACT) as mission:
    craft = mission.craft()

    if mission.step("kerbin_launch"):
        phases.liftoff(
            craft,
            "Kerbin",
            stages=(ATLAS_2_S1, ATLAS_2_S2),
            alt_km=125.0,
            payload=(ARES_3_DESCENT, ARES_3_ASCENT, ARES_3_CAPSULE),
            deploy=ATLAS_2_S2,
        )
        craft.log_status("125 km Kerbin orbit arrival")
        craft.screenshot("kerbin_orbit")

    if mission.step("duna_transfer"):
        phases.flyby(
            craft,
            "Duna",
            actor=ATLAS_2_S2,
            passive=(ARES_3_DESCENT, ARES_3_ASCENT),
            max_dv_ms=1400.0,
            max_wait_s=15 * 21600.0,
        )
        craft.log_status("Post-Duna transfer")

    if mission.step("booster_separation"):
        phases.separate(
            mission,
            craft,
            drop=ATLAS_2_S2,
            retain=ARES_3_DESCENT,
            passive=(ARES_3_ASCENT,),
            deploy=(ARES_3_DESCENT, ARES_3_ASCENT),
            prompt=(
                "Separate Atlas 2 S2, dispose it (retrograde Kerbin Pe < 25 km, or in Sun SOI "
                "Fine Tune Duna -15 km), then focus Ares 3.\n"
                "Press Continue once clear."
            ),
        )
        craft.log_status("Solo Ares 3 en route to Duna")

    if mission.step("duna_capture"):
        phases.capture(
            craft,
            "Duna",
            actor=ARES_3_DESCENT,
            passive=(ARES_3_ASCENT,),
            alt_km=70.0,
            inc_deg=0.0,
            ellipse_ap_km=1200.0,
            max_dv_ms=1200.0,
        )
        # Reserve single-use Mystery Goo for Duna surface sample return.
        craft.do_science(experiments=(GRAVIOLI, THERMOMETER, BAROMETER), on_data=COLLECT)
        craft.log_status("Duna 70 km orbit arrival")
        craft.screenshot("duna_orbit")

    if mission.step("duna_landing"):
        craft.stow_payload(retract_panels=True, retract_antennas=True, close_bays=True)
        phases.land(
            craft,
            "Duna",
            actor=ARES_3_DESCENT,
            passive=(ARES_3_ASCENT,),
            targeted=False,
            touchdown_speed=1.0,
            chute_max_alt_km=12.0,
            chute_max_speed_ms=450.0,
        )
        craft.log_status("Duna surface touchdown")

    if mission.step("duna_surface_ops"):
        craft.deploy_payload(deploy_panels=True, deploy_antennas=True)
        craft.do_science(on_data=COLLECT)
        craft.log_status("Duna surface science collected")
        craft.screenshot("duna_surface")
        phases.handover(
            mission,
            craft,
            safe=(ARES_3_DESCENT, ARES_3_ASCENT),
            prompt=(
                "Verify Duna science stored, comms nominal, and SAS on.\n"
                "Press Continue for Duna liftoff."
            ),
        )

    if mission.step("duna_liftoff"):
        craft.stow_payload(retract_panels=True, retract_antennas=True, close_bays=True)
        phases.liftoff(
            craft,
            "Duna",
            stages=(ARES_3_ASCENT,),
            drop=ARES_3_DESCENT,
            payload=(ARES_3_CAPSULE,),
            alt_km=410.0,
            deploy=ARES_3_ASCENT,
            countdown_s=5,
        )
        craft.log_status("Duna 410 km ascent orbit arrival")
        craft.screenshot("duna_ascent_orbit")

    if mission.step("kerbin_return"):
        phases.handover(
            mission,
            craft,
            safe=(ARES_3_ASCENT,),
            prompt=(
                "Verify 410 km Duna orbit is clear of Ike before the 540-day return warp.\n"
                "Press Continue for the Kerbin return burn."
            ),
        )
        phases.flyby(
            craft,
            "Kerbin",
            actor=ARES_3_ASCENT,
            max_dv_ms=1200.0,
        )
        craft.log_status("Post-Kerbin return burn")

    if mission.step("kerbin_approach"):
        phases.approach(
            craft,
            "Kerbin",
            actor=ARES_3_ASCENT,
            capsule=ARES_3_CAPSULE,
            pe_tolerance_km=3.0,
            max_dv_ms=300.0,
        )
        craft.log_status("Kerbin direct reentry approach")

    if mission.step("kerbin_reentry"):
        phases.reenter(craft, "Kerbin", actor=ARES_3_CAPSULE, drop=ARES_3_ASCENT)
        craft.screenshot("kerbin_splashdown")
