"""Helios 2 S1 — Crewed Kerbin orbital science sortie and Olympus Station lab upload."""

from __future__ import annotations

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from fsw import ALL, COLLECT, CREW_REPORT, GRAVIOLI, Helios2, Mission, phases
from fsw.specs import HELIOS_2, MissionContract

CONTRACT = MissionContract(
    craft="SPH/Helios 2 S1",
    stages=(HELIOS_2,),
    crew=(1, 4),
    body="Kerbin",
)

PHASING_ALT_KM = 105.0
# Olympus Station altitude; retained for lint.py's MechJeb SMA/25 phasing-orbit check.
TARGET_ALT_KM = 150.0
HIGH_SPACE_AP_KM = 280.0
HIGH_SPACE_TRIGGER_KM = 260.0
STATION_TARGET = "Olympus Station"

with Mission("Helios 2 S1", contract=CONTRACT) as mission:
    craft = mission.craft()
    helios = Helios2(craft)

    if mission.step("ascent_to_orbit"):
        phases.verify_contract(craft)
        helios.preflight(max_crew=CONTRACT.max_crew)
        # Open cargo bay on runway so shielded bay sensors (CRANE, etc.) can run, then close before takeoff roll.
        helios.deploy_payload(open_bay=True, deploy_dish=False, deploy_solar=False)
        craft.wait(4.0, label="cargo bay open")
        craft.do_science(ALL, on_data=COLLECT)
        helios.stow_payload()
        craft.wait(4.0, label="cargo bay close")
        phases.liftoff(
            craft,
            "Kerbin",
            stages=HELIOS_2,
            alt_km=PHASING_ALT_KM,
            inc_deg=0.0,
        )
        helios.deploy_payload(open_bay=True, deploy_dish=True, deploy_solar=True)
        craft.log_status(f"Helios 2 S1 {PHASING_ALT_KM:.0f} km orbit arrival")
        craft.screenshot("helios_2_s1_low_orbit")

    if mission.step("low_space_science"):
        helios.deploy_payload(open_bay=True, deploy_dish=True, deploy_solar=True)
        # Store all low-space science in ScienceBox for Olympus lab processing and 100% KSC runway recovery.
        craft.do_science(ALL, on_data=COLLECT)
        craft.sweep_orbital_science(
            experiments=(GRAVIOLI, CREW_REPORT),
            on_data=COLLECT,
            min_science=1.0,
            target_count=12,
            max_orbits=1.5,
            warp_factor=3,
        )
        craft.log_status("Helios 2 S1 low-space science complete")
        craft.screenshot("helios_2_s1_low_space_science")

    if mission.step("high_space_science"):
        if not mission.dry_run:
            craft.set_engine_mode("ClosedCycle", auto_switch=False)
        phases.arm_stage(craft, HELIOS_2, rcs=True)
        if craft.vessel.orbit.apoapsis_altitude / 1000.0 < HIGH_SPACE_TRIGGER_KM:
            craft.require(
                craft.change_apoapsis(HIGH_SPACE_AP_KM, at="periapsis"),
                "Raise apoapsis to high space",
            )
        if craft.vessel.flight().mean_altitude / 1000.0 < HIGH_SPACE_TRIGGER_KM:
            craft.warp_to_altitude(HIGH_SPACE_TRIGGER_KM, falling=False)
        craft.do_science(ALL, on_data=COLLECT)
        craft.log_status("Helios 2 S1 high-space science complete")
        craft.screenshot("helios_2_s1_high_space")
        phases.handover(
            mission,
            craft,
            safe=(HELIOS_2,),
            until_present=(HELIOS_2,),
            require_pause=True,
            prompt=(
                "Run high-space EVA Report + Science Kit, move Storage Unit data to cockpit, take 2nd EVA set into Storage Unit, and board.\n"
                "Press Continue for the automated 2nd science pass."
            ),
        )

    if mission.step("second_pass_science"):
        helios.deploy_payload(open_bay=True, deploy_dish=True, deploy_solar=True)
        if (
            craft.vessel.flight().mean_altitude / 1000.0 < 255.0
            and craft.vessel.orbit.apoapsis_altitude / 1000.0 >= HIGH_SPACE_TRIGGER_KM
        ):
            craft.warp_to_altitude(HIGH_SPACE_TRIGGER_KM, falling=False)
        # Fill Experiment Storage Unit with Set #2 (cockpit Set #1 stays untouched for KSC recovery).
        craft.do_science(ALL, on_data=COLLECT)
        if craft.vessel.flight().mean_altitude / 1000.0 > 240.0:
            craft.warp_to_altitude(200.0, falling=True)
        craft.do_science(ALL, on_data=COLLECT)
        craft.sweep_orbital_science(
            experiments=(GRAVIOLI, CREW_REPORT),
            on_data=COLLECT,
            min_science=1.0,
            target_count=10,
            max_orbits=1.0,
            warp_factor=3,
        )
        craft.log_status("Helios 2 S1 second-pass science complete")
        craft.screenshot("helios_2_s1_second_pass")

    if mission.step("olympus_rendezvous"):
        if not mission.dry_run:
            craft.set_engine_mode("ClosedCycle", auto_switch=False)
        phases.rendezvous(
            craft,
            STATION_TARGET,
            actor=HELIOS_2,
            rcs=True,
        )
        craft.log_status("Helios 2 S1 Olympus Station standoff")
        craft.screenshot("helios_2_s1_olympus_standoff")

    if mission.step("olympus_lab_upload"):
        helios.prepare_for_docking()
        phases.handover(
            mission,
            craft,
            safe=(HELIOS_2,),
            until_present=(HELIOS_2,),
            until_solo=True,
            require_pause=True,
            prompt=(
                "Dock nose port to Olympus, feed Storage Unit to lab (keep cockpit for KSC), retract Magnetometer boom, undock clear.\n"
                "Press Continue to stow bays and return to KSC."
            ),
        )
        helios.stow_payload()
        craft.log_status("Helios 2 S1 post-upload ready for KSC return")
        craft.screenshot("helios_2_s1_departing_olympus")

    if mission.step("ksc_return"):
        if craft.vessel.orbit.periapsis_altitude / 1000.0 > 70.0:
            phases.deorbit(craft, "Kerbin", actor=HELIOS_2, daylight=True)
            craft.log_status("Helios 2 S1 deorbit complete")
        else:
            helios.prepare_for_reentry()
        phases.reenter(craft, "Kerbin", actor=HELIOS_2)
        craft.screenshot("helios_2_s1_runway_rollout")
        craft.log_status("Helios 2 S1 KSC return complete")
