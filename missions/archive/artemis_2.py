"""Artemis 2 — First Crewed Mun Landing (CrewMun + MoonLanding-Crew + Go-ob ED + Buggy KJ-89D).

Single-vessel Direct Ascent mission profile (4-seat Athena CSM + wide Mun Descent Stage on Kronos 1):
  1. Launch OG 4 (Jeb, Val, Bill, Bob) on Kronos 1 Booster into circular 100 km LKO
     (LES jettisons with Kronos Stage 2 @ ~45 km; AE-FF3 clamshell pops @ 55 km).
  2. Operator separates Kronos 1 Stage 2 in LKO, switches to Stage 2 ('[' / ']'),
     runs `tools/deorbit.py` to self-deorbit Stage 2 cleanly, and switches back to Artemis 2.
  3. Descent Stage (Poodle, ~2,479 m/s) executes TLI -> Mun SOI -> 30 km capture @ 13.5 deg inc.
  4. Operator daylight check -> pinpoint touchdown ~105 m north of Unfinished The Mun Buggy KJ-89D
     (-12.9590 S, +143.0392 E) @ 0.5 m/s.
  5. Automated dual-copy surface instrument collection into Athena's 2x ScienceBox -> operator EVA ops:
     plant flag, Bill repairs Buggy KJ-89D + drives 1.9 km to Zone 9F34-S (`tools/rover_assist.py`),
     Bill/Bob deploy Go-ob ED station, Bob collects dual-copy EVA/Sample science, all 4 board Pandora.
  6. Direct Ascent Mun liftoff: fire Stage 3 (TD-25 + Athena Poodle) off the top of the Descent Stage
     into 30 km Mun orbit (leaving legs, SEQ-24, and empty descent tanks on the Mun).
  7. TEI -> Kerbin 150 km capture -> 30 m EVA station-keep at Hestia 1 (DO NOT hard-dock — preserves
     NewVessel GUID) to drop Copy #1 into PMA-4 'Nature' lab -> deorbit (Pe 30 km) -> recovery.
"""

from __future__ import annotations

import math
from pathlib import Path
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fsw import (
    BAROMETER,
    CREW_REPORT,
    GOO,
    GRAVIOLI,
    KEEP,
    Mission,
    SEISMOMETER,
    THERMOMETER,
)
from fsw.log import get_logger

log = get_logger("artemis_2")

LKO_ALT_KM = 100.0
MUN_ALT_KM = 30.0
MUN_INC_DEG = 13.5
HESTIA_ALT_KM = 150.0

# Unfinished The Mun Buggy KJ-89D sits at (-12.9890 S, +143.0392 E).
# Land ~105 m north (+0.03 deg lat) so we never touch down on top of the buggy.
LANDING_LAT = -12.9590
LANDING_LON = 143.0392

REPEATABLE_EXPS = (GRAVIOLI, SEISMOMETER, THERMOMETER, BAROMETER, CREW_REPORT)
FIRST_PASS_EXPS = (GOO, GRAVIOLI, SEISMOMETER, THERMOMETER, BAROMETER, CREW_REPORT)


def _require_artemis_vessel(craft) -> None:
    """Safety guard: verify active vessel is Artemis 2 (crewed Pandora), never Kronos Stage 2 or Hestia 1."""
    v = craft.vessel
    if v.name.strip().lower() == "hestia 1" or v.parts.with_name("sspx-inflatable-centrifuge-25-1"):
        craft.abort(f"SAFETY ABORT: Active vessel is '{v.name}' (Hestia 1) — switch back to Artemis 2.")
    if not v.parts.with_name("command-25-1"):
        craft.abort(f"SAFETY ABORT: Active vessel '{v.name}' has no Pandora pod — switch back to Artemis 2.")
    if len(v.crew) < 2:
        craft.abort(f"SAFETY ABORT: Active vessel '{v.name}' has only {len(v.crew)} crew (need >= 2).")


def _trigger_box_collect(part) -> bool:
    for mod in part.modules:
        if mod.name != "ModuleScienceContainer":
            continue
        for act in mod.action_list:
            if "collect" in act.gui_name.lower() or "collect" in act.name.lower():
                try:
                    act.activated = True
                    time.sleep(0.4)
                    return True
                except Exception as exc:
                    log.warning("CollectAllAction failed on %s: %s", part.title, exc)
    return False


def _collect_dual_surface_instruments(craft) -> None:
    """Collect two copies of shipborne Mun surface experiments into Athena's 2x ScienceBox."""
    v = craft.vessel
    boxes = [p for p in v.parts.all if p.name == "ScienceBox"]
    if len(boxes) < 2:
        log.warning("Expected 2x ScienceBox on Athena (found %d); collecting single copy.", len(boxes))

    craft.do_science(experiments=FIRST_PASS_EXPS, on_data=KEEP, force=True, one_per_type=True)
    if boxes:
        _trigger_box_collect(boxes[0])

    if len(boxes) >= 2:
        craft.do_science(experiments=FIRST_PASS_EXPS, on_data=KEEP, force=True, one_per_type=True)
        _trigger_box_collect(boxes[1])
        # If KSP pulled ESU#1 data into ESU#2, re-pull remaining sensor copies into ESU#1.
        _trigger_box_collect(boxes[0])

    log.info("Dual-copy shipborne Mun surface science collected into %d ScienceBox unit(s).", len(boxes))


with Mission("Artemis 2") as mission:
    # 7-stage layout (bottom -> top, matching Artemis 2.craft):
    #   6: kronos_s1 (Manatee + 4x launch clamps)
    #   5: kronos_s2 (EP-37 + Vulture + LaunchEscapeSystem)
    #   4: descent   (Decoupler.2 + Descent Poodle)
    #   3: athena    (Decoupler.2 + Athena Poodle — Mun liftoff!)
    #   2: sm_sep    (Athena SM Decoupler.2)
    #   1: drogues   (2x radialDrogue)
    #   0: mains     (4x parachuteRadial)
    craft = mission.craft(stages=["kronos_s1", "kronos_s2", "descent", "athena", "sm_sep", "drogues", "mains"])

    if mission.step("launch"):
        _require_artemis_vessel(craft)
        crew = [c.name for c in craft.vessel.crew]
        log.info("Artemis 2 crew manifest (%d): %s.", len(crew), ", ".join(crew))
        if not craft.has_contract("Explore The Mun"):
            log.warning("Contract 'Explore The Mun (Crew)' not detected.")
        if not craft.has_contract("First Crewed Landing on The Mun"):
            log.warning("Contract 'First Crewed Landing on The Mun' not detected.")

        craft.set_control_from_root()
        craft.require(
            craft.launch_to_orbit(
                alt_km=LKO_ALT_KM,
                inc_deg=0.0,
                stop_at="kronos_s2",
                fairing_alt_km=55.0,
                open_bays=False,
                countdown_s=5,
            ),
            "Launch to 100 km LKO on Kronos 1",
        )

        if not mission.dry_run:
            log.info("Circular 100 km LKO achieved on Kronos 1 Stage 2 (%.0f m/s remaining).", craft.stage_dv_ms)
            mission.wait_for_player(
                "In circular 100 km LKO on Kronos 1 Stage 2.\n"
                "  1. Press SPACE once (Stage 4) to separate Kronos 1 Stage 2 and arm the Descent Stage Poodle.\n"
                "  2. Switch to Kronos 1 Stage 2 ('[' / ']') and run `.venv/bin/python tools/deorbit.py` to dispose it.\n"
                "  3. Switch back to Artemis 2 and press ENTER to deploy Athena solar panels and burn TLI."
            )

    if mission.step("tli"):
        _require_artemis_vessel(craft)
        craft.set_control_from_root()
        if craft.current_stage > craft.stage_number("descent"):
            craft.stage_to("descent")
        craft.deploy_payload(open_bays=True)
        log.info("Descent Stage armed in LKO (%.0f m/s dV).", craft.stage_dv_ms)

        if craft.body_name == "Kerbin":
            nxt = craft.vessel.orbit.next_orbit
            if nxt is None or nxt.body.name != "Mun":
                craft.require(craft.transfer_to("Mun", plan_capture=False), "TLI transfer to Mun")

            nxt = craft.vessel.orbit.next_orbit
            if nxt is not None and nxt.body.name == "Mun":
                pred_pe = nxt.periapsis_altitude / 1000.0
                log.info("Predicted Mun Pe = %.1f km (target %.0f km).", pred_pe, MUN_ALT_KM)
                if pred_pe < 20.0 or pred_pe > 90.0:
                    try:
                        craft.course_correction(MUN_ALT_KM)
                    except RuntimeError as exc:
                        log.warning("Mid-course correction skipped (%s); will tune in Mun SOI.", exc)

            craft.warp_to_soi("Mun", lead_s=30.0)

    if mission.step("mun_capture"):
        _require_artemis_vessel(craft)
        if craft.body_name != "Mun":
            craft.abort(f"Expected Mun SOI for capture, currently at {craft.body_name}.")
        craft.set_control_from_root()

        o = craft.vessel.orbit
        pe_km = o.periapsis_altitude / 1000.0
        if o.eccentricity >= 1.0 and (pe_km < 20.0 or pe_km > 60.0):
            log.info("Mun SOI guard: adjusting Pe %.1f km -> %.0f km.", pe_km, MUN_ALT_KM)
            craft.require(craft.change_periapsis(MUN_ALT_KM, at="x_from_now", lead_time=45.0), "Mun SOI Pe guard")

        if craft.vessel.orbit.eccentricity >= 1.0 or craft.vessel.orbit.apoapsis_altitude / 1000.0 > MUN_ALT_KM + 15.0:
            craft.require(craft.circularize(at="periapsis"), "Mun 30 km capture")

        inc_deg = math.degrees(craft.vessel.orbit.inclination)
        if abs(inc_deg - MUN_INC_DEG) > 1.5:
            log.info("Adjusting Mun inclination %.1f -> %.1f deg for Buggy KJ-89D pass.", inc_deg, MUN_INC_DEG)
            craft.require(craft.change_inclination(MUN_INC_DEG, at="eq_nearest_ad"), "Match 13.5 deg inc")

        log.info("Ready in 30 km Mun orbit (Descent Stage dV %.0f m/s).", craft.stage_dv_ms)

    if mission.step("land"):
        _require_artemis_vessel(craft)
        craft.set_control_from_root()
        mission.wait_for_player(
            "In 30 km Mun orbit (13.5 deg). Check Map View: if Buggy KJ-89D (-12.99 S, +143.04 E) is in darkness, "
            "warp until sunlit, then press ENTER for pinpoint touchdown ~105 m north of the buggy."
        )
        craft.require(
            craft.land(lat=LANDING_LAT, lon=LANDING_LON, touchdown_speed=0.5),
            "Pinpoint Mun landing near Buggy KJ-89D",
        )

    if mission.step("surface_ops"):
        _require_artemis_vessel(craft)
        _collect_dual_surface_instruments(craft)
        mission.wait_for_player(
            "Landed on The Mun! Complete EVA surface ops:\n"
            "  1. Plant a flag (CrewMun / photo).\n"
            "  2. Bill (Engineer): pull 3x RoveMax M1 + 2x Z-100 + OX-STAT + Small Inline RW from SEQ-24,\n"
            "     walk ~100 m south to Buggy KJ-89D, remove odd TR-2L, bolt on the 3x M1 + power/RW, and drive\n"
            "     1.9 km SE to Zone 9F34-S using:\n"
            "     `.venv/bin/python tools/rover_assist.py --speed 10 --lat -13.3834 --lon 143.4156 --name \"Zone 9F34-S\"`\n"
            "  3. Deployed Science: Bill deploys Control Station + 2x OX-Stat-PD + HG-48 + Grand Slam Seismometer;\n"
            "     Bob deploys Go-ob ED Monitor.\n"
            "  4. Bob (Scientist): collect 2 copies of Surface Sample, EVA Report, and EVA Science Kit -> store\n"
            "     Copy #1 in ESU #1 and Copy #2 in ESU #2 / Pandora.\n"
            "  5. Board ALL 4 crew (Jeb, Val, Bill, Bob) into Pandora, confirm landing contract ticks are green,\n"
            "     and press ENTER for Direct Ascent Mun liftoff."
        )

    if mission.step("mun_liftoff"):
        _require_artemis_vessel(craft)
        craft.set_control_from_root()
        if craft.current_stage > craft.stage_number("athena"):
            craft.stage_to("athena")
            log.info("Separated Mun Descent Stage — Athena CSM active (%.0f m/s dV).", craft.stage_dv_ms)
        craft.require(craft.liftoff_to_orbit(alt_km=MUN_ALT_KM, heading_deg=90.0), "Athena Mun liftoff to 30 km orbit")
        log.info("In 30 km Mun orbit on Athena CSM (%.0f m/s dV remaining).", craft.stage_dv_ms)

    if mission.step("tei"):
        _require_artemis_vessel(craft)
        craft.set_control_from_root()
        if craft.body_name == "Mun":
            # Use Hestia 1 lab drop if >= 1,450 m/s remaining; otherwise direct Kerbin reentry (Pe 35 km).
            dv_rem = craft.stage_dv_ms
            target_pe = HESTIA_ALT_KM if dv_rem >= 1450.0 else 35.0
            log.info("Athena dV %.0f m/s -> targeting Kerbin Pe %.0f km.", dv_rem, target_pe)
            craft.require(craft.return_to_kerbin(pe_km=target_pe), "Trans-Earth Injection (TEI)")
            craft.warp_to_soi("Kerbin", lead_s=30.0)

    if mission.step("kerbin_capture_and_drop"):
        _require_artemis_vessel(craft)
        if craft.body_name != "Kerbin":
            craft.abort(f"Expected Kerbin SOI, currently at {craft.body_name}.")

        pe_km = craft.vessel.orbit.periapsis_altitude / 1000.0
        if pe_km < 60.0 and craft.stage_dv_ms < 1100.0:
            log.info("Direct Kerbin reentry profile active (Pe %.1f km) — skipping Hestia 1 capture.", pe_km)
        else:
            if pe_km < 120.0 or pe_km > 190.0:
                log.info("Kerbin SOI guard: adjusting Pe %.1f km -> %.0f km.", pe_km, HESTIA_ALT_KM)
                craft.require(craft.change_periapsis(HESTIA_ALT_KM, at="x_from_now", lead_time=60.0), "Kerbin SOI Pe guard")

            inc_deg = math.degrees(craft.vessel.orbit.inclination)
            if inc_deg > 1.5:
                try:
                    craft.change_inclination(0.0, at="eq_nearest_ad")
                except RuntimeError as exc:
                    log.warning("High-altitude inclination trim skipped (%s); rendezvous will match planes.", exc)

            craft.require(craft.circularize(at="periapsis"), "Kerbin 150 km LKO capture")
            log.info("Captured in LKO (%.0f m/s dV remaining).", craft.stage_dv_ms)
            craft.require(craft.rendezvous("Hestia 1", distance_m=30.0), "Rendezvous 30 m off Hestia 1")
            mission.wait_for_player(
                "Holding 30 m off Hestia 1 (DO NOT hard-dock — preserves CrewMun / MoonLanding-Crew GUID).\n"
                "  1. EVA -> Take Data from ESU #1 -> jetpack to Hestia 1 -> PMA-4 'Nature' Lab -> Process in Lab.\n"
                "  2. Jetpack back to Athena -> confirm Copy #2 is inside Pandora (above heat shield).\n"
                "  3. Close Athena FL-T6000 bay if open, confirm all 4 crew are aboard Pandora, then press ENTER to deorbit."
            )

    if mission.step("deorbit"):
        _require_artemis_vessel(craft)
        craft.set_control_from_root()
        if craft.vessel.orbit.periapsis_altitude / 1000.0 > 40.0:
            craft.require(craft.change_periapsis(30.0, at="apoapsis"), "Kerbin deorbit burn")

        craft.warp_to_altitude(80.0, falling=True)
        craft.lock_sas_retrograde(settle_s=4.0, retract_antennas=True)

        if craft.current_stage > craft.stage_number("sm_sep"):
            craft.stage_to("sm_sep")
        # Fallback in case KSP shifted stage indices after Mun liftoff.
        sm_decs = [p for p in craft.vessel.parts.with_name("Decoupler.2") if p.decoupler and not p.decoupler.decoupled]
        for p in sm_decs:
            log.info("Decoupling Service Module directly (%s).", p.title)
            p.decoupler.decouple()
        time.sleep(1.5)

    if mission.step("recovery"):
        craft.reenter_and_land(collect_science=False)
