"""Olympus CRV-6 FT-1 — Uncrewed Kronos 2 launch, orbital engine test, and staggered-chute reentry."""

from __future__ import annotations

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from fsw import Mission, get_logger, phases
from fsw.specs import KRONOS_2_S1, KRONOS_2_S2, MissionContract, OLYMPUS_CRV6

log = get_logger("olympus_crv6_ft1")

CONTRACT = MissionContract(
    craft="VAB/Olympus CRV-6 FT-1",
    stages=(KRONOS_2_S1, KRONOS_2_S2, OLYMPUS_CRV6),
    crew=(0, 0),
    body="Kerbin",
)

ORBIT_ALT_KM = 115.0
TEST_AP_KM = 150.0

with Mission("Olympus CRV-6 FT-1", contract=CONTRACT) as mission:
    craft = mission.craft()

    if mission.step("pad_preflight"):
        phases.verify_contract(craft, CONTRACT)
        craft.log_status("pad")

    if mission.step("kerbin_launch"):
        phases.liftoff(
            craft,
            "Kerbin",
            stages=(KRONOS_2_S1, KRONOS_2_S2),
            alt_km=ORBIT_ALT_KM,
            inc_deg=0.0,
            payload=(OLYMPUS_CRV6,),
        )
        craft.log_status(f"{ORBIT_ALT_KM:.0f} km Kerbin orbit arrival")
        mission.screenshot("olympus_crv6_ft1_orbit")

    if mission.step("booster_separation"):
        phases.separate(
            mission,
            craft,
            drop=KRONOS_2_S2,
            retain=OLYMPUS_CRV6,
            prompt=(
                "Decouple the Kronos 2 second stage in orbit and focus Olympus CRV-6 FT-1.\n"
                "Press Continue once clear."
            ),
        )
        craft.log_status("Solo Olympus CRV-6 FT-1 post-separation")
        mission.screenshot("olympus_crv6_ft1_separation")

    if mission.step("engine_test_burn"):
        # Arm with RCS enabled so non-gimbal Hummingbird burns stay steady and step is --from resumable.
        phases.arm_stage(craft, OLYMPUS_CRV6, rcs=True)
        craft.require(
            craft.change_apoapsis(TEST_AP_KM, at="periapsis", max_dv_ms=80.0),
            f"Hummingbird apoapsis raise test ({TEST_AP_KM:.0f} km)",
        )
        craft.log_status(f"Post-apoapsis raise test ({TEST_AP_KM:.0f} x {ORBIT_ALT_KM:.0f} km)")
        craft.require(
            craft.circularize(at="periapsis", max_dv_ms=80.0),
            f"Hummingbird apoapsis lower test ({ORBIT_ALT_KM:.0f} km)",
        )
        craft.log_status("Post-engine test circular orbit")

    if mission.step("capsule_deorbit"):
        phases.deorbit(
            craft,
            "Kerbin",
            actor=OLYMPUS_CRV6,
            forbid=(KRONOS_2_S2,),
            daylight=True,
        )
        craft.log_status("Post-deorbit trajectory")

    if mission.step("capsule_reentry"):
        phases.reenter(
            craft,
            "Kerbin",
            actor=OLYMPUS_CRV6,
            forbid=(KRONOS_2_S2,),
        )
        craft.log_status("Olympus CRV-6 FT-1 splashdown")
        mission.screenshot("olympus_crv6_ft1_splashdown")
        log.info(
            "Recover Olympus CRV-6 FT-1, then switch to the orbiting Kronos 2 second stage "
            "and run olympus_crv6_ft1_kronos.py."
        )
