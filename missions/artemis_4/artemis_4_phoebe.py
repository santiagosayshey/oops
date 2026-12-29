"""Artemis 4 Phoebe — Mun 12-biome landing, mining hops, dual-copy science, and Odysseus 1 return."""

from __future__ import annotations

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from fsw import COLLECT, Mission, phases
from fsw.specs import MissionContract, PHOEBE_4

CONTRACT = MissionContract(
    craft="VAB/Phoebe 4",
    stages=(PHOEBE_4,),
    crew=(1, 3),
    body="Mun",
)

TARGET_ALT_KM = 40.0
PHASING_ALT_KM = 25.0
MOTHERSHIP_TARGET = "Odysseus 1"

# Option 1A 12-biome Mun route (explicit literal steps for Mission Control --from scanning).
with Mission("Artemis 4 Phoebe", contract=CONTRACT) as mission:
    craft = mission.craft()

    if mission.step("stop_01_twin_craters"):
        if not phases.is_solo(craft, (PHOEBE_4,)):
            craft.abort("Phoebe 4 is not solo; undock from Odysseus 1 before landing.")
        phases.land(craft, "Mun", actor=PHOEBE_4, lat=-20.0, lon=135.0, daylight="prefer")
        phases.do_science(craft, actor=PHOEBE_4, on_data=COLLECT, copies=2)
        craft.log_status("Stop 1/12 (Twin Craters) touchdown and science")
        craft.screenshot("stop_01_twin_craters")
        phases.handover(
            mission, craft, safe=(PHOEBE_4,), until_present=(PHOEBE_4,), require_pause=True,
            prompt=(
                "Stop 1/12 (Twin Craters): store EVA samples in return boxes (pod empty), "
                "reset Goo/Materials, and board.\n"
                "Press Continue for hop to East Crater."
            ),
        )

    if mission.step("stop_02_east_crater"):
        phases.hop(craft, "Mun", actor=PHOEBE_4, lat=-17.5, lon=82.5)
        phases.do_science(craft, actor=PHOEBE_4, on_data=COLLECT, copies=2)
        craft.log_status("Stop 2/12 (East Crater) touchdown and science")
        craft.screenshot("stop_02_east_crater")
        phases.handover(
            mission, craft, safe=(PHOEBE_4,), until_present=(PHOEBE_4,), require_pause=True,
            prompt=(
                "Stop 2/12 (East Crater): store EVA samples in return boxes (pod empty), "
                "reset Goo/Materials, refuel full, stow drills, board.\n"
                "Press Continue for hop to Twin Craters."
            ),
        )

    if mission.step("stop_02b_twin_craters_eva"):
        phases.hop(craft, "Mun", actor=PHOEBE_4, lat=-20.0, lon=135.0)
        craft.log_status("Stop 2b (Twin Craters EVA makeup) touchdown")
        craft.screenshot("stop_02b_twin_craters_eva")
        phases.handover(
            mission, craft, safe=(PHOEBE_4,), until_present=(PHOEBE_4,), require_pause=True,
            prompt=(
                "Twin Craters makeup: take 1 EVA Report and store in the lower-count box "
                "(pod empty), refuel full, stow drills, board.\n"
                "Press Continue for hop to Highland Craters."
            ),
        )

    if mission.step("stop_03_highland_craters"):
        phases.hop(craft, "Mun", actor=PHOEBE_4, lat=-72.5, lon=100.0)
        phases.do_science(craft, actor=PHOEBE_4, on_data=COLLECT, copies=2)
        craft.log_status("Stop 3/12 (Highland Craters) touchdown and science")
        craft.screenshot("stop_03_highland_craters")
        phases.handover(
            mission, craft, safe=(PHOEBE_4,), until_present=(PHOEBE_4,), require_pause=True,
            prompt=(
                "Stop 3/12 (Highland Craters): store EVA samples in return boxes (pod empty), "
                "reset Goo/Materials, and board.\n"
                "Press Continue for hop to Poles."
            ),
        )

    if mission.step("stop_04_poles"):
        phases.hop(craft, "Mun", actor=PHOEBE_4, lat=-85.0, lon=55.0)
        phases.do_science(craft, actor=PHOEBE_4, on_data=COLLECT, copies=2)
        craft.log_status("Stop 4/12 (Poles) touchdown and science")
        craft.screenshot("stop_04_poles")
        phases.handover(
            mission, craft, safe=(PHOEBE_4,), until_present=(PHOEBE_4,), require_pause=True,
            prompt=(
                "Stop 4/12 (Poles): store EVA samples in return boxes (pod empty), "
                "reset Goo/Materials, refuel full, stow drills, board.\n"
                "Press Continue for hop to Polar Lowlands."
            ),
        )

    if mission.step("stop_05_polar_lowlands"):
        phases.hop(craft, "Mun", actor=PHOEBE_4, lat=-82.5, lon=7.5)
        phases.do_science(craft, actor=PHOEBE_4, on_data=COLLECT, copies=2)
        craft.log_status("Stop 5/12 (Polar Lowlands) touchdown and science")
        craft.screenshot("stop_05_polar_lowlands")
        phases.handover(
            mission, craft, safe=(PHOEBE_4,), until_present=(PHOEBE_4,), require_pause=True,
            prompt=(
                "Stop 5/12 (Polar Lowlands): store EVA samples in return boxes (pod empty), "
                "reset Goo/Materials, and board.\n"
                "Press Continue for hop to Southwest Crater."
            ),
        )

    if mission.step("stop_06_southwest_crater"):
        phases.hop(craft, "Mun", actor=PHOEBE_4, lat=-40.0, lon=7.5)
        phases.do_science(craft, actor=PHOEBE_4, on_data=COLLECT, copies=2)
        craft.log_status("Stop 6/12 (Southwest Crater) touchdown and science")
        craft.screenshot("stop_06_southwest_crater")
        phases.handover(
            mission, craft, safe=(PHOEBE_4,), until_present=(PHOEBE_4,), require_pause=True,
            prompt=(
                "Stop 6/12 (Southwest Crater): store EVA samples in return boxes (pod empty), "
                "reset Goo/Materials, refuel full, stow drills, board.\n"
                "Press Continue for hop to Northwest Crater."
            ),
        )

    if mission.step("stop_07_northwest_crater"):
        phases.hop(craft, "Mun", actor=PHOEBE_4, lat=17.5, lon=27.5)
        phases.do_science(craft, actor=PHOEBE_4, on_data=COLLECT, copies=2)
        craft.log_status("Stop 7/12 (Northwest Crater) touchdown and science")
        craft.screenshot("stop_07_northwest_crater")
        phases.handover(
            mission, craft, safe=(PHOEBE_4,), until_present=(PHOEBE_4,), require_pause=True,
            prompt=(
                "Stop 7/12 (Northwest Crater): store EVA samples in return boxes (pod empty), "
                "reset Goo/Materials, refuel full, stow drills, board.\n"
                "Press Continue for hop to Northern Basin."
            ),
        )

    if mission.step("stop_08_northern_basin"):
        phases.hop(craft, "Mun", actor=PHOEBE_4, lat=45.0, lon=57.5)
        phases.do_science(craft, actor=PHOEBE_4, on_data=COLLECT, copies=2)
        craft.log_status("Stop 8/12 (Northern Basin) touchdown and science")
        craft.screenshot("stop_08_northern_basin")
        phases.handover(
            mission, craft, safe=(PHOEBE_4,), until_present=(PHOEBE_4,), require_pause=True,
            prompt=(
                "Stop 8/12 (Northern Basin): store EVA samples in return boxes (pod empty), "
                "reset Goo/Materials, refuel full, stow drills, board.\n"
                "Press Continue for hop to Polar Crater."
            ),
        )

    if mission.step("stop_09_polar_crater"):
        phases.hop(craft, "Mun", actor=PHOEBE_4, lat=62.5, lon=-37.5)
        phases.do_science(craft, actor=PHOEBE_4, on_data=COLLECT, copies=2)
        craft.log_status("Stop 9/12 (Polar Crater) touchdown and science")
        craft.screenshot("stop_09_polar_crater")
        phases.handover(
            mission, craft, safe=(PHOEBE_4,), until_present=(PHOEBE_4,), require_pause=True,
            prompt=(
                "Stop 9/12 (Polar Crater): store EVA samples in return boxes (pod empty), "
                "reset Goo/Materials, refuel full, stow drills, board.\n"
                "Press Continue for hop to Farside Crater."
            ),
        )

    if mission.step("stop_10_farside_crater"):
        phases.hop(craft, "Mun", actor=PHOEBE_4, lat=12.5, lon=-52.5)
        phases.do_science(craft, actor=PHOEBE_4, on_data=COLLECT, copies=2)
        craft.log_status("Stop 10/12 (Farside Crater) touchdown and science")
        craft.screenshot("stop_10_farside_crater")
        phases.handover(
            mission, craft, safe=(PHOEBE_4,), until_present=(PHOEBE_4,), require_pause=True,
            prompt=(
                "Stop 10/12 (Farside Crater): store EVA samples in return boxes (pod empty), "
                "reset Goo/Materials, refuel full, stow drills, board.\n"
                "Press Continue for hop to Farside Basin."
            ),
        )

    if mission.step("stop_11_farside_basin"):
        phases.hop(craft, "Mun", actor=PHOEBE_4, lat=37.5, lon=-90.0)
        phases.do_science(craft, actor=PHOEBE_4, on_data=COLLECT, copies=2)
        craft.log_status("Stop 11/12 (Farside Basin) touchdown and science")
        craft.screenshot("stop_11_farside_basin")
        phases.handover(
            mission, craft, safe=(PHOEBE_4,), until_present=(PHOEBE_4,), require_pause=True,
            prompt=(
                "Stop 11/12 (Farside Basin): store EVA samples in return boxes (pod empty), "
                "reset Goo/Materials, refuel full, stow drills, board.\n"
                "Press Continue for hop to Canyons."
            ),
        )

    if mission.step("stop_12_canyons"):
        phases.hop(craft, "Mun", actor=PHOEBE_4, lat=0.0, lon=-122.5)
        phases.do_science(craft, actor=PHOEBE_4, on_data=COLLECT, copies=2)
        craft.log_status("Stop 12/12 (Canyons) touchdown and science")
        craft.screenshot("stop_12_canyons")
        phases.handover(
            mission, craft, safe=(PHOEBE_4,), until_present=(PHOEBE_4,), require_pause=True,
            prompt=(
                "Stop 12/12 (Canyons): store EVA samples in return boxes (pod empty), "
                "reset Goo/Materials, and board.\n"
                "Press Continue for Mun orbit ascent."
            ),
        )

    if mission.step("surface_liftoff"):
        phases.liftoff(
            craft, "Mun", stages=PHOEBE_4, alt_km=PHASING_ALT_KM, target=MOTHERSHIP_TARGET,
        )
        craft.log_status(f"Phoebe 4 {PHASING_ALT_KM:.0f} km Mun phasing orbit")
        craft.screenshot("mun_ascent_orbit")

    if mission.step("mothership_rendezvous"):
        phases.rendezvous(
            craft, MOTHERSHIP_TARGET, actor=PHOEBE_4, body="Mun", distance_m=100.0, dock=False,
        )
        craft.log_status("Phoebe 4 at 100 m standoff off Odysseus 1")
        craft.screenshot("odysseus_mun_standoff")
