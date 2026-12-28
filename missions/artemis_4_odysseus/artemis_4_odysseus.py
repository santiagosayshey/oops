"""Artemis 4 — Uncrewed Titan 2 launch delivering Odysseus 1 to Olympus Station with upper-stage recovery."""

from __future__ import annotations

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from fsw import Mission, phases
from fsw.specs import (
    MissionContract,
    StageSpec,
    TITAN_2_S1,
    TITAN_2_S2,
    TransferCapable,
)

# Unambiguous Odysseus 1 markers avoid nflv-drone-core-5-1 and nflv-cargo-tube-5-1 shared with Titan 2 S2.
ODYSSEUS_1 = StageSpec(
    name="Odysseus 1",
    engine_part="ntr-gc-25-2",
    marker_parts=("ntr-gc-25-2", "sspx-lab-5-1", "sspx-habitation-5-1"),
    deploy_parent_parts=("sspx-habitation-5-1",),
    wet_mass_t=97.97,
    dry_mass_t=67.36,
    transfer=TransferCapable(min_disposal_reserve_dv_ms=0.0),
)

CONTRACT = MissionContract(
    craft="VAB/Odysseus 1",
    stages=(TITAN_2_S1, TITAN_2_S2, ODYSSEUS_1),
    crew=(0, 0),
    body="Kerbin",
)

TARGET_ALT_KM = 150.0
PHASING_ALT_KM = 115.0
STATION_TARGET = "Olympus"

with Mission("Artemis 4 Odysseus", contract=CONTRACT) as mission:
    craft = mission.craft()

    if mission.step("kerbin_launch"):
        phases.liftoff(
            craft,
            "Kerbin",
            stages=(TITAN_2_S1, TITAN_2_S2),
            alt_km=PHASING_ALT_KM,
            inc_deg=0.0,
            deploy=(TITAN_2_S2, ODYSSEUS_1),
        )
        craft.log_status(f"{PHASING_ALT_KM:.0f} km phasing orbit arrival")
        mission.screenshot("odysseus_1_orbit")

    if mission.step("station_rendezvous"):
        phases.rendezvous(
            craft,
            STATION_TARGET,
            actor=TITAN_2_S2,
            passive=(ODYSSEUS_1,),
            distance_m=100.0,
        )
        craft.log_status("Olympus 100 m standoff")
        mission.screenshot("odysseus_1_standoff")

    if mission.step("odysseus_release"):
        # Operator decouples Odysseus 1, berths it to Olympus, and focuses solo Titan 2.
        phases.handover(
            mission,
            craft,
            safe=(TITAN_2_S2, ODYSSEUS_1),
            until_absent=(ODYSSEUS_1,),
            until_present=(TITAN_2_S2,),
            until_solo=True,
            require_pause=True,
            prompt=(
                "Separate Odysseus 1, berth it to Olympus, and focus solo Titan 2.\n"
                "Press Continue to deorbit and recover the upper stage."
            ),
        )
        craft.log_status("Solo Titan 2 post-release")
        mission.screenshot("odysseus_1_release")

    if mission.step("booster_deorbit"):
        phases.deorbit(
            craft,
            "Kerbin",
            actor=TITAN_2_S2,
            forbid=(ODYSSEUS_1,),
            daylight=True,
        )
        craft.log_status("Post-deorbit trajectory")

    if mission.step("booster_recovery"):
        phases.reenter(
            craft,
            "Kerbin",
            actor=TITAN_2_S2,
            forbid=(ODYSSEUS_1,),
        )
        craft.log_status("Titan 2 upper stage touchdown")
        mission.screenshot("titan_2_recovery")
