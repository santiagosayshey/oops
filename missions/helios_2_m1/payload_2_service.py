"""Helios 2 M1 Payload 2 — Crewed dual-satellite EVA service sortie and direct Kerbin return."""

from __future__ import annotations

import math
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from fsw import Mission, phases
from fsw.specs import (
    HELIOS_2,
    M1_PAYLOAD_1,
    M1_PAYLOAD_2_CAPSULE,
    M1_PAYLOAD_2_SM,
    MissionContract,
)

CONTRACT = MissionContract(
    craft="SPH/Helios 2 M1",
    stages=(M1_PAYLOAD_2_SM, M1_PAYLOAD_2_CAPSULE),
    crew=(1, 1),
    body="Kerbin",
)

TARGET_1 = "Aging Kerbin AS-P Satellite 0-4T8"
TARGET_2 = "Damaged Kerbin SecS Satellite 9549V"
TARGET_1_AP_KM = 10_600.0
TARGET_1_PE_KM = 7_650.0
FLIP_AP_KM = 70_000.0
TARGET_2_PE_KM = 15_750.0
TARGET_2_AP_KM = 16_880.0
REENTRY_PE_KM = 32.0


def _pe_burn_ref(craft) -> str:
    """Burn immediately if already near/past apoapsis so we never coast a full orbit through low Pe."""
    ap_m = float(craft.vessel.orbit.apoapsis_altitude)
    if ap_m > 0.0 and float(craft.vessel.flight().mean_altitude) > 0.9 * ap_m:
        return "x_from_now"
    return "apoapsis"


with Mission("Helios 2 M1 Payload 2", contract=CONTRACT) as mission:
    craft = mission.craft()

    if mission.step("first_target_service"):
        if not phases.is_solo(craft, (M1_PAYLOAD_2_SM, M1_PAYLOAD_2_CAPSULE), forbid=(HELIOS_2, M1_PAYLOAD_1)):
            craft.abort("Payload 2 is not solo — undock clear from Helios 2 first.")
        craft.require_vessel(part_name=M1_PAYLOAD_2_CAPSULE.control_part, min_crew=1, max_crew=1)
        phases.arm_stage(craft, M1_PAYLOAD_2_SM)
        phases.deploy_stages(craft, M1_PAYLOAD_2_SM)

        # Raise apoapsis from 0-4T8's ascending node so the 15.1 deg plane match runs at 10,600 km (~51 m/s).
        if craft.vessel.orbit.apoapsis_altitude / 1000.0 < TARGET_1_AP_KM - 1500.0:
            craft.require(
                craft.change_apoapsis(
                    TARGET_1_AP_KM,
                    at="rel_ascending",
                    target=TARGET_1,
                    avoid_obstruction=True,
                    max_dv_ms=1050.0,
                ),
                "Raise apoapsis to 0-4T8 descending node",
            )
        craft.require(
            craft.match_planes(TARGET_1, at="rel_highest_ad", min_rel_inc_deg=0.5, max_dv_ms=250.0),
            "Match orbital plane with 0-4T8",
        )
        if craft.vessel.orbit.periapsis_altitude / 1000.0 < TARGET_1_PE_KM - 1500.0:
            craft.require(
                craft.change_periapsis(TARGET_1_PE_KM, at=_pe_burn_ref(craft), lead_time=60.0, max_dv_ms=450.0),
                "Raise periapsis toward 0-4T8 orbit",
            )
        phases.rendezvous(craft, TARGET_1, actor=M1_PAYLOAD_2_SM, body="Kerbin", distance_m=100.0, dock=False)
        craft.log_status("100 m standoff off 0-4T8")
        craft.screenshot("payload_2_target_1")
        phases.handover(
            mission,
            craft,
            safe=(M1_PAYLOAD_2_SM,),
            prompt=(
                "Close within 7 m of 0-4T8, EVA Bill to attach the Radiator Panel (edge), and re-board.\n"
                "Press Continue for high-apoapsis transfer to 9549V."
            ),
        )

    if mission.step("second_target_service"):
        craft.require_vessel(part_name=M1_PAYLOAD_2_CAPSULE.control_part, min_crew=1, max_crew=1)
        phases.arm_stage(craft, M1_PAYLOAD_2_SM)

        # Raise 70,000 km apoapsis on the 0-4T8/9549V relative node so the 172.8 deg flip costs ~213 m/s.
        if math.degrees(craft.vessel.orbit.inclination) < 130.0:
            if craft.vessel.orbit.apoapsis_altitude / 1000.0 < FLIP_AP_KM - 5000.0:
                craft.require(
                    craft.change_apoapsis(
                        FLIP_AP_KM,
                        at="rel_nearest_ad",
                        target=TARGET_2,
                        avoid_obstruction=True,
                        max_dv_ms=350.0,
                    ),
                    "Raise apoapsis to 70,000 km on 9549V node",
                )
            craft.require(
                craft.match_planes(TARGET_2, at="rel_highest_ad", min_rel_inc_deg=0.5, max_dv_ms=350.0),
                "Bi-elliptic plane flip to 9549V",
            )
        if craft.vessel.orbit.periapsis_altitude / 1000.0 < TARGET_2_PE_KM - 1500.0:
            craft.require(
                craft.change_periapsis(TARGET_2_PE_KM, at=_pe_burn_ref(craft), lead_time=60.0, max_dv_ms=150.0),
                "Raise periapsis to 15,750 km",
            )
        if craft.vessel.orbit.apoapsis_altitude / 1000.0 > TARGET_2_AP_KM + 2500.0:
            craft.require(
                craft.change_apoapsis(TARGET_2_AP_KM, at="periapsis", max_dv_ms=250.0),
                "Lower apoapsis to 16,880 km",
            )
        phases.rendezvous(craft, TARGET_2, actor=M1_PAYLOAD_2_SM, body="Kerbin", distance_m=100.0, dock=False)
        craft.log_status("100 m standoff off 9549V")
        craft.screenshot("payload_2_target_2")
        phases.handover(
            mission,
            craft,
            safe=(M1_PAYLOAD_2_SM,),
            prompt=(
                "Close within 7 m of 9549V, EVA Bill with 2 repair kits to fix Communotron 88-88, and re-board.\n"
                "Press Continue for Kerbin reentry."
            ),
        )

    if mission.step("kerbin_return"):
        craft.require_vessel(part_name=M1_PAYLOAD_2_CAPSULE.control_part, min_crew=1, max_crew=1)
        if craft.vessel.orbit.periapsis_altitude / 1000.0 >= 70.0:
            phases.arm_stage(craft, M1_PAYLOAD_2_SM)
            craft.require(
                craft.change_periapsis(REENTRY_PE_KM, at="apoapsis", max_dv_ms=450.0),
                "Drop Kerbin periapsis to 32 km for direct reentry",
            )
            craft.log_status("Kerbin direct reentry trajectory")
        phases.reenter(craft, "Kerbin", actor=M1_PAYLOAD_2_CAPSULE, drop=M1_PAYLOAD_2_SM)
        craft.screenshot("payload_2_splashdown")
        craft.log_status("Payload 2 recovery ready — fly payload_1_sat.py next")
