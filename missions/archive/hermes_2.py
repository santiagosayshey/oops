"""Hermes 2 — Uncrewed 4-Seat Squat Wide Mun Rescue Mission (OG 4 + 20 Rescued Science Experiments).

Single-vessel rescue profile (Uncrewed squat Athena Lander + X200-32/X200-8 Transfer Tug on Kronos 1):
  1. Launch uncrewed (0 crew) on Kronos 1 Booster into circular 100 km LKO (fairing sep @ 55 km).
  2. Operator separates Kronos 1 Stage 2 in LKO, switches to Stage 2 to deorbit it cleanly,
     and switches back to Hermes 2.
  3. Transfer Tug executes TLI -> Mun SOI -> 30 km Mun orbit capture, then burns Pe -> -5 km
     (Mun impact for zero debris + Grand Slam Seismometer shockwave!), separates Lander, and Lander
     immediately raises Pe back to 30 km (~35 m/s).
  4. Stow deployable OX-10L panels -> pinpoint touchdown ~45 m NE of stranded Artemis 2
     (-12.9280 S, +143.0300 E) on squat ~1:1 stance (4x FL-T400 + 4x LT-2).
  5. Rescue EVA: board Jeb, Val, Bill, Bob + transfer both copies of 10/10 Mun Lowlands science
     from Artemis 2's ScienceBoxes into Hermes 2's ScienceBoxes / Pandora.
  6. Automated liftoff to 30 km Mun orbit -> TEI -> Kerbin 150 km capture -> 30 m EVA science drop
     at Hestia 1 (Copy #1 into PMA-4 'Nature' lab, Copy #2 inside Pandora) -> deorbit & recovery.
"""

from __future__ import annotations

import math
from pathlib import Path
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fsw import Mission
from fsw.log import get_logger

log = get_logger("hermes_2")

LKO_ALT_KM = 100.0
MUN_ALT_KM = 30.0
HESTIA_ALT_KM = 150.0

# Stranded Artemis 2 Pandora sits at (-12.9395 S, +143.0245 E).
# Target ~45 m NE so we touch down right nearby on clear ground without hitting the capsule.
RESCUE_LAT = -12.9280
RESCUE_LON = 143.0300


def _require_hermes_vessel(craft, *, require_crew: bool = False) -> None:
    """Safety guard: verify active vessel is Hermes 2 (Pandora), never Kronos Stage 2 or Hestia 1."""
    v = craft.vessel
    if v.name.strip().lower() == "hestia 1" or v.parts.with_name("sspx-inflatable-centrifuge-25-1"):
        craft.abort(f"SAFETY ABORT: Active vessel is '{v.name}' (Hestia 1) — switch back to Hermes 2.")
    if not v.parts.with_name("command-25-1"):
        craft.abort(f"SAFETY ABORT: Active vessel '{v.name}' has no Pandora pod — switch back to Hermes 2.")
    if require_crew and len(v.crew) < 4:
        craft.abort(f"SAFETY ABORT: Only {len(v.crew)}/4 rescued crew aboard Hermes 2 — board all 4 before liftoff.")


def _retract_deployable_solar(vessel) -> None:
    count = 0
    for sp in vessel.parts.solar_panels:
        if sp.deployable and sp.deployed:
            try:
                sp.deployed = False
                count += 1
            except Exception:
                pass
    for bay in vessel.parts.cargo_bays:
        try:
            if bay.open:
                bay.open = False
        except Exception:
            pass
    if count:
        log.info("Retracted %d deployable solar panel(s) and closed service bay for landing.", count)


with Mission("Hermes 2") as mission:
    # 7-stage layout (bottom -> top, matching Hermes 2.craft after Stage 4/2 decoupler swap):
    #   6: kronos_s1 (Manatee + 4x launch clamps)
    #   5: kronos_s2 (EP-37 + Vulture)
    #   4: tug       (bottom TD-25 + Tug Poodle)
    #   3: lander    (middle TD-25 + Athena Lander Poodle)
    #   2: sm_sep    (top TD-25 below Pandora Heat Shield)
    #   1: drogues   (2x radialDrogue)
    #   0: mains     (4x parachuteRadial)
    craft = mission.craft(stages=["kronos_s1", "kronos_s2", "tug", "lander", "sm_sep", "drogues", "mains"])

    if mission.step("launch"):
        _require_hermes_vessel(craft, require_crew=False)
        if len(craft.vessel.crew) > 0:
            craft.abort(f"Hermes 2 must launch UNCREWED (found {len(craft.vessel.crew)} crew onboard).")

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
            "Launch Hermes 2 to 100 km LKO on Kronos 1",
        )

        if not mission.dry_run:
            log.info("Circular 100 km LKO achieved on Kronos 1 Stage 2 (%.0f m/s remaining).", craft.stage_dv_ms)
            mission.wait_for_player(
                "In circular 100 km LKO on Kronos 1 Stage 2.\n"
                "  1. Press SPACE once (Stage 4) to separate Kronos 1 Stage 2 and arm the Transfer Tug Poodle.\n"
                "  2. Switch to Kronos 1 Stage 2 ('[' / ']'), burn retrograde until Pe < 20 km, then switch back to Hermes 2.\n"
                "  3. Press ENTER to deploy solar panels and burn TLI to The Mun."
            )

    if mission.step("tli"):
        _require_hermes_vessel(craft)
        craft.set_control_from_root()
        if craft.current_stage > craft.stage_number("tug"):
            craft.stage_to("tug")
        craft.deploy_payload(open_bays=True)
        log.info("Transfer Tug armed in LKO (%.0f m/s dV).", craft.stage_dv_ms)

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
        _require_hermes_vessel(craft)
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

        # Zero-debris Transfer Tug disposal: push Tug onto Mun impact (Pe -5 km), separate Lander,
        # and immediately raise Lander Pe back to 30 km (~35 m/s).
        if craft.current_stage > craft.stage_number("lander"):
            log.info("Disposing Transfer Tug onto Mun impact (Pe -> -5 km) before landing.")
            craft.require(craft.change_periapsis(-5.0, at="x_from_now", lead_time=30.0), "Tug impact burn")
            craft.stage_to("lander")
            log.info("Separated Transfer Tug -> Hermes 2 Lander active (%.0f m/s dV).", craft.stage_dv_ms)
            craft.require(craft.change_periapsis(MUN_ALT_KM, at="x_from_now", lead_time=30.0), "Restore 30 km Pe")

        log.info("Hermes 2 Lander ready in 30 km Mun orbit (%.0f m/s dV).", craft.stage_dv_ms)

    if mission.step("land"):
        _require_hermes_vessel(craft)
        craft.set_control_from_root()
        mission.wait_for_player(
            "In 30 km Mun orbit on Hermes 2 Lander (~3,300 m/s dV). Confirm Artemis 2 (-12.94 S, +143.02 E) "
            "is sunlit in Map View, then press ENTER to stow solar panels and execute pinpoint touchdown.\n"
            "  Tip: At ~150 m radar you can pause / Manual Override -> Translatron Keep Vert=0 if you want to "
            "eyeball clear dirt between boulders."
        )
        _retract_deployable_solar(craft.vessel)
        craft.require(
            craft.land(lat=RESCUE_LAT, lon=RESCUE_LON, touchdown_speed=0.5),
            "Pinpoint Mun rescue landing near Artemis 2",
        )

    if mission.step("rescue_ops"):
        _require_hermes_vessel(craft)
        craft.deploy_payload(open_bays=True)
        mission.wait_for_player(
            "Hermes 2 landed next to Artemis 2!\n"
            "  1. EVA Jeb, Val, Bill, and Bob from stranded Artemis 2 over to Hermes 2.\n"
            "  2. Take Copy #1 (10 experiments) from Artemis 2 ESU #1 -> Store in Hermes 2 ESU #1.\n"
            "  3. Take Copy #2 (10 experiments) from Artemis 2 ESU #2 -> Store in Hermes 2 ESU #2 / Pandora.\n"
            "  4. Verify ALL 4 crew (Jeb, Val, Bill, Bob) are aboard Hermes 2, then press ENTER for Mun liftoff."
        )

    if mission.step("mun_liftoff"):
        _require_hermes_vessel(craft, require_crew=True)
        craft.set_control_from_root()
        craft.require(craft.liftoff_to_orbit(alt_km=MUN_ALT_KM, heading_deg=90.0), "Hermes 2 Mun liftoff to 30 km orbit")
        log.info("In 30 km Mun orbit with all 4 OG crew (%.0f m/s dV remaining).", craft.stage_dv_ms)

    if mission.step("tei"):
        _require_hermes_vessel(craft, require_crew=True)
        craft.set_control_from_root()
        if craft.body_name == "Mun":
            dv_rem = craft.stage_dv_ms
            target_pe = HESTIA_ALT_KM if dv_rem >= 1450.0 else 35.0
            log.info("Hermes 2 dV %.0f m/s -> targeting Kerbin Pe %.0f km.", dv_rem, target_pe)
            craft.require(craft.return_to_kerbin(pe_km=target_pe), "Trans-Earth Injection (TEI)")
            craft.warp_to_soi("Kerbin", lead_s=30.0)

    if mission.step("kerbin_capture_and_drop"):
        _require_hermes_vessel(craft, require_crew=True)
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
            ap_km = craft.vessel.orbit.apoapsis_altitude / 1000.0
            if inc_deg > 1.5:
                if ap_km > 7000.0 or craft.vessel.orbit.eccentricity >= 1.0:
                    log.info(
                        "High-Ap capture at Pe (Ap %.0f km -> 6000 km) before %.1f deg plane change.",
                        ap_km,
                        inc_deg,
                    )
                    craft.require(craft.change_apoapsis(6000.0, at="periapsis"), "Kerbin high-Ap capture")
                craft.require(
                    craft.change_inclination(0.0, at="eq_highest_ad"),
                    "High-Ap Kerbin inclination trim",
                )

            if craft.vessel.orbit.apoapsis_altitude / 1000.0 > HESTIA_ALT_KM + 25.0:
                craft.require(craft.circularize(at="periapsis"), "Kerbin 150 km LKO capture")
            log.info("Captured in LKO (%.0f m/s dV remaining).", craft.stage_dv_ms)
            craft.require(craft.rendezvous("Hestia 1", distance_m=30.0), "Rendezvous 30 m off Hestia 1")
            mission.wait_for_player(
                "Holding 30 m off Hestia 1 (DO NOT hard-dock).\n"
                "  1. EVA -> Take Data from ESU #1 -> jetpack to Hestia 1 -> PMA-4 'Nature' Lab -> Process in Lab.\n"
                "  2. Jetpack back to Hermes 2 -> confirm Copy #2 (10 experiments) is inside Pandora (above heat shield).\n"
                "  3. Confirm all 4 crew are aboard Pandora, then press ENTER to deorbit and return home."
            )

    if mission.step("deorbit"):
        _require_hermes_vessel(craft, require_crew=True)
        craft.set_control_from_root()
        if craft.vessel.orbit.periapsis_altitude / 1000.0 > 40.0:
            craft.require(craft.change_periapsis(30.0, at="apoapsis"), "Kerbin deorbit burn")

        craft.warp_to_altitude(80.0, falling=True)
        craft.lock_sas_retrograde(settle_s=4.0, retract_antennas=True)

        if craft.current_stage > craft.stage_number("sm_sep"):
            craft.stage_to("sm_sep")
        sm_decs = [p for p in craft.vessel.parts.with_name("Decoupler.2") if p.decoupler and not p.decoupler.decoupled]
        for p in sm_decs:
            log.info("Decoupling Service Module directly (%s).", p.title)
            p.decoupler.decouple()
        time.sleep(1.5)

    if mission.step("recovery"):
        craft.reenter_and_land(collect_science=False)
