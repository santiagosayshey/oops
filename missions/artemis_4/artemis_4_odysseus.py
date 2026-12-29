"""Artemis 4 Odysseus — Mun polar mothership transfer, orbital science sweeps, and Olympus return."""

from __future__ import annotations

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from fsw import COLLECT, CREW_REPORT, GRAVIOLI, Mission, phases
from fsw.specs import MissionContract, ODYSSEUS_1, PHOEBE_4

CONTRACT = MissionContract(
    craft="VAB/Odysseus 1",
    stages=(ODYSSEUS_1,),
    crew=(1, 4),
    body="Kerbin",
)

TARGET_ALT_KM = 150.0
PHASING_ALT_KM = 115.0
MUN_HIGH_ALT_KM = 80.0
MUN_LOW_ALT_KM = 40.0
MUN_SCANSAT_ALT_KM = 240.0
MUN_INC_DEG = 88.0
STATION_TARGET = "Olympus"
ORBITAL_GLOBAL_EXPERIMENTS = ("fftParticleDetector", "sspxTelescopeObservation", "magnetometer")

with Mission("Artemis 4 Odysseus", contract=CONTRACT) as mission:
    craft = mission.craft()

    if mission.step("mun_transfer"):
        craft.require_vessel(part_name=ODYSSEUS_1.control_part, min_crew=4, forbid_station=False)
        craft.disable_docking_crossfeed()
        phases.flyby(craft, "Mun", actor=ODYSSEUS_1, passive=(PHOEBE_4,), max_dv_ms=1100.0)
        craft.log_status("Post-Mun transfer")

    if mission.step("mun_polar_capture"):
        phases.capture(
            craft,
            "Mun",
            actor=ODYSSEUS_1,
            passive=(PHOEBE_4,),
            alt_km=MUN_HIGH_ALT_KM,
            inc_deg=MUN_INC_DEG,
            ellipse_ap_km=600.0,
            max_dv_ms=700.0,
        )
        craft.log_status(f"Mun {MUN_HIGH_ALT_KM:.0f} km polar orbit")
        craft.screenshot("mun_polar_high_orbit")

    if mission.step("high_orbit_science"):
        craft.start_scansat()
        # Fire reusable global orbital instruments without expending Phoebe 4 Goo/Materials.
        phases.do_science(
            craft,
            actor=ODYSSEUS_1,
            experiments=ORBITAL_GLOBAL_EXPERIMENTS,
            on_data=COLLECT,
            copies=2,
            allow_docked=True,
        )
        # Unshield Odysseus 1's bay-mounted gravity sensor before sweeping.
        craft.deploy_payload(deploy_panels=False, deploy_antennas=False, open_bays=True)
        craft.sweep_orbital_science(
            experiments=(GRAVIOLI,),
            on_data=COLLECT,
            min_science=1.0,
            target_count=17,
            max_orbits=60.0,
            warp_factor=4,
            copies=2,
            allow_docked=True,
        )
        craft.stow_payload(retract_panels=False, retract_antennas=False, close_bays=True, retract_booms=False)
        craft.log_status("Mun high-orbit science sweep complete")

    if mission.step("lower_mun_orbit"):
        phases.shape_orbit(
            craft,
            "Mun",
            actor=ODYSSEUS_1,
            passive=(PHOEBE_4,),
            pe_km=MUN_LOW_ALT_KM,
            ap_km=MUN_LOW_ALT_KM,
            pe_tol_km=3.0,
            ap_tol_km=3.0,
            max_dv_ms=150.0,
        )
        craft.log_status(f"Mun {MUN_LOW_ALT_KM:.0f} km polar orbit")
        craft.screenshot("mun_polar_low_orbit")

    if mission.step("low_orbit_science"):
        craft.start_scansat()
        phases.do_science(
            craft,
            actor=ODYSSEUS_1,
            experiments=ORBITAL_GLOBAL_EXPERIMENTS,
            on_data=COLLECT,
            copies=2,
            allow_docked=True,
        )
        craft.deploy_payload(deploy_panels=False, deploy_antennas=False, open_bays=True)
        # 17 Mun biomes x 2 experiments = 34 unique covered subjects in one sweep.
        craft.sweep_orbital_science(
            experiments=(GRAVIOLI, CREW_REPORT),
            on_data=COLLECT,
            min_science=1.0,
            target_count=34,
            max_orbits=60.0,
            warp_factor=4,
            copies=2,
            allow_docked=True,
        )
        craft.stow_payload(retract_panels=False, retract_antennas=False, close_bays=True, retract_booms=False)
        craft.log_status("Mun low-orbit science sweep complete")

    if mission.step("lander_expedition"):
        phases.handover(
            mission,
            craft,
            safe=(ODYSSEUS_1, PHOEBE_4),
            until_present=(ODYSSEUS_1, PHOEBE_4),
            require_pause=True,
            next_script="missions/artemis_4/artemis_4_phoebe.py",
            prompt=(
                "Board Jeb, Bill, and Bob into Phoebe 4, undock, and run the Mun surface tour.\n"
                "Press Continue once Phoebe 4 is redocked to Odysseus 1 with crossfeed off."
            ),
        )
        craft.disable_docking_crossfeed()
        craft.log_status("Odysseus 1 and Phoebe 4 redocked for SCANsat mapping")

    if mission.step("mun_scansat_mapping"):
        phases.shape_orbit(
            craft,
            "Mun",
            actor=ODYSSEUS_1,
            passive=(PHOEBE_4,),
            pe_km=MUN_SCANSAT_ALT_KM,
            ap_km=MUN_SCANSAT_ALT_KM,
            pe_tol_km=5.0,
            ap_tol_km=5.0,
            max_dv_ms=150.0,
        )
        craft.start_scansat()
        craft.log_status(f"Mun {MUN_SCANSAT_ALT_KM:.0f} km SCANsat mapping orbit")
        phases.handover(
            mission,
            craft,
            safe=(ODYSSEUS_1, PHOEBE_4),
            until_present=(ODYSSEUS_1, PHOEBE_4),
            require_pause=True,
            prompt=(
                "Warp at 240 km until all five SCANsat maps reach 100% and analyze scan data.\n"
                "Press Continue to depart Mun for Kerbin."
            ),
        )
        craft.disable_docking_crossfeed()

    if mission.step("mun_polar_return"):
        phases.flyby(
            craft,
            "Kerbin",
            actor=ODYSSEUS_1,
            passive=(PHOEBE_4,),
            pe_km=PHASING_ALT_KM,
            align_polar=True,
            max_dv_ms=380.0,
        )
        craft.log_status("Post-Mun polar departure")
        craft.screenshot("mun_polar_departure")

    if mission.step("kerbin_capture"):
        phases.capture(
            craft,
            "Kerbin",
            actor=ODYSSEUS_1,
            passive=(PHOEBE_4,),
            alt_km=PHASING_ALT_KM,
            inc_deg=0.0,
            ellipse_ap_km=3000.0,
            max_dv_ms=1100.0,
        )
        craft.log_status(f"Kerbin {PHASING_ALT_KM:.0f} km phasing orbit")
        craft.screenshot("kerbin_capture_orbit")

    if mission.step("olympus_rendezvous"):
        phases.rendezvous(
            craft,
            STATION_TARGET,
            actor=ODYSSEUS_1,
            passive=(PHOEBE_4,),
            body="Kerbin",
            distance_m=100.0,
            dock=False,
        )
        craft.warp_to_daylight()
        craft.log_status("Odysseus 1 at 100 m daylight standoff off Olympus")
        craft.screenshot("olympus_return_standoff")
