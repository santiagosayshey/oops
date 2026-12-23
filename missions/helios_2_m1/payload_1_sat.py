"""Helios 2 M1 Payload 1 — Retrograde high-Kerbin satellite deployment for Kerbodyne contract."""

from __future__ import annotations

import math
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from fsw import Mission, phases
from fsw.log import get_logger
from fsw.specs import (
    HELIOS_2,
    M1_PAYLOAD_1,
    M1_PAYLOAD_2_CAPSULE,
    M1_PAYLOAD_2_SM,
    MissionContract,
)

log = get_logger("payload_1_sat")

CONTRACT = MissionContract(
    craft="SPH/Helios 2 M1",
    stages=(M1_PAYLOAD_1,),
    crew=(0, 0),
    body="Kerbin",
)

TARGET_PE_KM = 46_289.0
TARGET_AP_KM = 50_413.3
TARGET_INC_DEG = 156.207
TARGET_LAN_DEG = 71.114
TARGET_LPE_DEG = 108.832

with Mission("Helios 2 M1 Payload 1", contract=CONTRACT) as mission:
    craft = mission.craft()

    if mission.step("deploy_to_orbit"):
        if not phases.is_solo(craft, M1_PAYLOAD_1, forbid=(HELIOS_2, M1_PAYLOAD_2_SM, M1_PAYLOAD_2_CAPSULE)):
            craft.abort("Payload 1 is not solo — undock clear from Helios 2 first.")
        craft.require_vessel(part_name=M1_PAYLOAD_1.control_part, max_crew=0)
        phases.deploy_stages(craft, M1_PAYLOAD_1)
        phases.match_orbit(
            craft,
            actor=M1_PAYLOAD_1,
            pe_km=TARGET_PE_KM,
            ap_km=TARGET_AP_KM,
            inc_deg=TARGET_INC_DEG,
            lan_deg=TARGET_LAN_DEG,
            lpe_deg=TARGET_LPE_DEG,
            max_transfer_dv_ms=1150.0,
            max_flip_dv_ms=350.0,
            max_shape_dv_ms=120.0,
        )
        craft.log_status("Payload 1 shaped orbit")

    if mission.step("contract_hold"):
        craft.require_vessel(part_name=M1_PAYLOAD_1.control_part, max_crew=0)
        o = craft.vessel.orbit
        ap_km = o.apoapsis_altitude / 1000.0
        pe_km = o.periapsis_altitude / 1000.0
        inc_deg = math.degrees(o.inclination)
        lan_deg = math.degrees(o.longitude_of_ascending_node) % 360.0
        lpe_deg = math.degrees(o.argument_of_periapsis) % 360.0
        lan_err = abs(((lan_deg - TARGET_LAN_DEG + 180.0) % 360.0) - 180.0)
        lpe_err = abs(((lpe_deg - TARGET_LPE_DEG + 180.0) % 360.0) - 180.0)
        log.info(
            "Payload 1 orbit: %.0f x %.0f km (tgt %.0f x %.0f) | INC %.2f (%.2f) | LAN %.2f (%.2f) | LPE %.2f (%.2f).",
            pe_km,
            ap_km,
            TARGET_PE_KM,
            TARGET_AP_KM,
            inc_deg,
            TARGET_INC_DEG,
            lan_deg,
            TARGET_LAN_DEG,
            lpe_deg,
            TARGET_LPE_DEG,
        )
        outside_tol = (
            abs(ap_km - TARGET_AP_KM) > 1000.0
            or abs(pe_km - TARGET_PE_KM) > 1000.0
            or abs(inc_deg - TARGET_INC_DEG) > 3.0
            or lan_err > 6.0
            or lpe_err > 10.0
        )
        if outside_tol:
            phases.handover(
                mission,
                craft,
                safe=(M1_PAYLOAD_1,),
                prompt=(
                    "Payload 1 orbit outside tight margin — fine-tune if contract has not cleared.\n"
                    "Press Continue for 10 s hold."
                ),
            )
        craft.wait(10.0, label="contract orbit stability hold")
        craft.screenshot("payload_1_on_station")
        craft.log_status("Payload 1 contract hold complete")
