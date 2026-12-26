"""Aphrodite 1 — Uncrewed Atlas 2 Eve and Gilly SCANsat/relay orbiter with Eve drop-probe."""

from __future__ import annotations

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from fsw import BAROMETER, GRAVIOLI, Mission, THERMOMETER, TRANSMIT, phases
from fsw.specs import (
    APHRODITE_1_DEORBIT,
    APHRODITE_1_LANDER,
    APHRODITE_1_ORBITER,
    ATLAS_2_S1,
    ATLAS_2_S2,
    MissionContract,
)

CONTRACT = MissionContract(
    craft="VAB/Aphrodite 1",
    stages=(
        ATLAS_2_S1,
        ATLAS_2_S2,
        APHRODITE_1_ORBITER,
        APHRODITE_1_DEORBIT,
        APHRODITE_1_LANDER,
    ),
    crew=(0, 0),
    body="Kerbin",
)

KERBIN_ORBIT_KM = 100.0
EVE_APPROACH_PE_KM = 300.0
EVE_CAPTURE_AP_KM = 30_000.0
GILLY_SCAN_ALT_KM = 90.0
GILLY_SCAN_INC_DEG = 88.0
GILLY_ESCAPE_AP_KM = 500.0
EVE_SCAN_ALT_KM = 370.0
EVE_SCAN_INC_DEG = 88.0

PASSIVE_PROBE = (APHRODITE_1_DEORBIT, APHRODITE_1_LANDER)


with Mission("Aphrodite 1", contract=CONTRACT) as mission:
    craft = mission.craft()

    if mission.step("kerbin_launch"):
        phases.liftoff(
            craft,
            "Kerbin",
            stages=(ATLAS_2_S1, ATLAS_2_S2),
            alt_km=KERBIN_ORBIT_KM,
            inc_deg=0.0,
            payload=(APHRODITE_1_ORBITER, APHRODITE_1_DEORBIT, APHRODITE_1_LANDER),
            deploy=ATLAS_2_S2,
        )
        craft.log_status("100 km Kerbin orbit arrival")
        craft.screenshot("kerbin_orbit")

    if mission.step("booster_separation"):
        phases.separate(
            mission,
            craft,
            drop=ATLAS_2_S2,
            retain=APHRODITE_1_ORBITER,
            passive=PASSIVE_PROBE,
            deploy=APHRODITE_1_ORBITER,
            prompt=(
                "Decouple and deorbit Atlas 2 upper stage, focus Aphrodite 1, and set vessel type to Probe.\n"
                "Press Continue once clear."
            ),
        )
        craft.log_status("Solo Aphrodite 1 in Kerbin orbit")

    if mission.step("eve_transfer"):
        phases.flyby(
            craft,
            "Eve",
            actor=APHRODITE_1_ORBITER,
            passive=PASSIVE_PROBE,
            max_dv_ms=1350.0,
        )
        craft.log_status("Post-Eve transfer burn")

    if mission.step("eve_approach"):
        phases.approach(
            craft,
            "Eve",
            actor=APHRODITE_1_ORBITER,
            passive=PASSIVE_PROBE,
            pe_km=EVE_APPROACH_PE_KM,
            pe_tolerance_km=45.0,
            max_dv_ms=650.0,
        )
        craft.log_status("Eve SOI arrival")
        craft.screenshot("eve_arrival")

    if mission.step("eve_capture"):
        phases.capture(
            craft,
            "Eve",
            actor=APHRODITE_1_ORBITER,
            passive=PASSIVE_PROBE,
            alt_km=EVE_APPROACH_PE_KM,
            ellipse_ap_km=EVE_CAPTURE_AP_KM,
            circularize=False,
            warp_to_soi=False,
            max_dv_ms=1000.0,
        )
        craft.log_status("Eve elliptical capture orbit")

    if mission.step("gilly_transfer"):
        phases.flyby(
            craft,
            "Gilly",
            actor=APHRODITE_1_ORBITER,
            passive=PASSIVE_PROBE,
            pe_km=GILLY_SCAN_ALT_KM,
            match_plane=True,
            max_dv_ms=800.0,
        )
        craft.log_status("En route to Gilly")

    if mission.step("gilly_capture"):
        phases.capture(
            craft,
            "Gilly",
            actor=APHRODITE_1_ORBITER,
            passive=PASSIVE_PROBE,
            alt_km=GILLY_SCAN_ALT_KM,
            inc_deg=GILLY_SCAN_INC_DEG,
            max_dv_ms=900.0,
        )
        craft.log_status("Gilly 90 km polar orbit")
        craft.screenshot("gilly_orbit")

    if mission.step("gilly_scan"):
        phases.safe_stages(craft, (APHRODITE_1_ORBITER, *PASSIVE_PROBE))
        craft.start_scansat()
        # Keep single-use Mystery Goo canisters on the docked drop-probe untouched for Eve surface.
        craft.do_science(experiments=(GRAVIOLI, THERMOMETER, BAROMETER), on_data=TRANSMIT)
        phases.handover(
            mission,
            craft,
            safe=(APHRODITE_1_ORBITER, *PASSIVE_PROBE),
            require_pause=True,
            prompt=(
                "Scanners active in 90 km polar Gilly orbit — warp until all three Gilly scans reach 95%.\n"
                "Press Continue once complete."
            ),
        )
        craft.log_status("Gilly SCANsat survey complete")

    if mission.step("eve_polar_orbit"):
        phases.depart_moon(
            craft,
            "Gilly",
            actor=APHRODITE_1_ORBITER,
            passive=PASSIVE_PROBE,
            escape_ap_km=GILLY_ESCAPE_AP_KM,
            daylight=True,
            max_dv_ms=120.0,
        )
        phases.shape_orbit(
            craft,
            "Eve",
            actor=APHRODITE_1_ORBITER,
            passive=PASSIVE_PROBE,
            pe_km=EVE_SCAN_ALT_KM,
            inc_deg=EVE_SCAN_INC_DEG,
            max_pe_dv_ms=500.0,
            max_inc_dv_ms=450.0,
            max_ap_dv_ms=1450.0,
        )
        craft.log_status("Eve 370 km polar orbit")
        craft.screenshot("eve_polar_orbit")

    if mission.step("eve_scan_and_release"):
        phases.safe_stages(craft, (APHRODITE_1_ORBITER, *PASSIVE_PROBE))
        craft.start_scansat()
        phases.handover(
            mission,
            craft,
            safe=(APHRODITE_1_ORBITER, *PASSIVE_PROBE),
            require_pause=True,
            next_script="aphrodite_1_lander",
            prompt=(
                "Warp in 370 km Eve orbit until all three Eve scans reach 95%, then undock the drop-probe.\n"
                "Switch to it and launch aphrodite_1_lander; press Continue once away."
            ),
        )
        craft.log_status("Aphrodite 1 Eve relay on station")
