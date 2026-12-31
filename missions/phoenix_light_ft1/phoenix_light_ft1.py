"""Phoenix Light FT-1 — Uncrewed 85 km orbital qualification and belly-first KSC LZ-1 recovery."""

from __future__ import annotations

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from fsw import Mission, Ok, get_logger, phases
from fsw.specs import MissionContract, PHOENIX_LIGHT

log = get_logger("phoenix_light_ft1")

CONTRACT = MissionContract(
    craft="VAB/Phoenix Light",
    stages=(PHOENIX_LIGHT,),
    crew=(0, 0),
    body="Kerbin",
)

ORBIT_ALT_KM = 95.0
DEORBIT_PE_KM = 32.0
LANDING_PAD = "lz_1"

with Mission("Phoenix Light FT-1", contract=CONTRACT) as mission:
    craft = mission.craft()

    if mission.step("ascent_to_orbit"):
        phases.verify_contract(craft, CONTRACT)
        phases.liftoff(
            craft,
            "Kerbin",
            stages=PHOENIX_LIGHT,
            alt_km=ORBIT_ALT_KM,
            inc_deg=0.0,
        )
        craft.log_status(f"Phoenix Light {ORBIT_ALT_KM:.0f} km orbit arrival")
        mission.screenshot("phoenix_light_ft1_orbit")

    if mission.step("deorbit_and_landing"):
        phases.arm_stage(craft, PHOENIX_LIGHT, rcs=True)
        outcome = craft.land_phoenix_at_pad(
            pad=LANDING_PAD,
            deorbit=True,
            pe_km=DEORBIT_PE_KM,
            daylight=True,
        )
        if not isinstance(outcome, Ok):
            craft.abort(f"Phoenix Light recovery at {LANDING_PAD} failed: {outcome}")
        log.info("Phoenix Light recovery succeeded: %s", outcome.detail)
        craft.log_status("Phoenix Light KSC LZ-1 touchdown")
        mission.screenshot("phoenix_light_ft1_touchdown")
