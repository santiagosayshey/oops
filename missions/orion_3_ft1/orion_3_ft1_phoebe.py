"""Orion 3 FT-1 Phoebe — Uncrewed Minmus landing, surface hop, ascent, and rendezvous."""

from __future__ import annotations

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from fsw import Mission, phases
from fsw.specs import MissionContract, PHOEBE_3_ASCENT, PHOEBE_3_DESCENT

CONTRACT = MissionContract(
    craft="VAB/Orion 3 FT-1",
    stages=(PHOEBE_3_DESCENT, PHOEBE_3_ASCENT),
    crew=(0, 0),
    body="Minmus",
)

ORBITER_TARGET = "Orion 3 FT-1"
SITE_1 = (0.00, -5.00)  # Greater Flats NE (0.0 m, 0.0 deg slope)
SITE_2 = (-10.00, -17.50)  # Greater Flats SW (16.71 km WSW sun-chasing)

with Mission("Orion 3 FT-1 Phoebe", contract=CONTRACT) as mission:
    craft = mission.craft()

    if mission.step("landing"):
        if not phases.is_solo(craft, (PHOEBE_3_DESCENT, PHOEBE_3_ASCENT)):
            craft.abort("Phoebe 3 is not solo; undock from Orion 3 FT-1 before landing.")
        phases.deploy_stages(craft, (PHOEBE_3_DESCENT, PHOEBE_3_ASCENT))
        phases.land(
            craft,
            "Minmus",
            actor=PHOEBE_3_DESCENT,
            passive=PHOEBE_3_ASCENT,
            lat=SITE_1[0],
            lon=SITE_1[1],
        )
        craft.log_status("Phoebe 3 Site 1 touchdown")
        craft.screenshot("minmus_site_1")

    if mission.step("surface_hop"):
        phases.hop(
            craft,
            "Minmus",
            actor=PHOEBE_3_DESCENT,
            passive=PHOEBE_3_ASCENT,
            lat=SITE_2[0],
            lon=SITE_2[1],
        )
        craft.log_status("Phoebe 3 Site 2 touchdown")
        craft.screenshot("minmus_site_2")

    if mission.step("ascent"):
        phases.liftoff(
            craft,
            "Minmus",
            stages=PHOEBE_3_ASCENT,
            alt_km=20.0,
            target=ORBITER_TARGET,
            drop=PHOEBE_3_DESCENT,
        )
        craft.log_status("Phoebe 3 20 km Minmus orbit")
        craft.screenshot("minmus_ascent_orbit")

    if mission.step("rendezvous_standoff"):
        phases.rendezvous(
            craft,
            ORBITER_TARGET,
            actor=PHOEBE_3_ASCENT,
            body="Minmus",
            distance_m=100.0,
            dock=False,
        )
        craft.log_status("Phoebe 3 100 m standoff off Orion 3 FT-1")
        craft.screenshot("minmus_rendezvous")
