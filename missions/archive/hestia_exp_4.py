"""Hestia Expedition 4 — Athena 2 (RealChute) Maiden Flight, 0DSLM Orbital Repair, & SSOneYear Full Rotation.

Single-vessel mission profile (Athena 2 CSM on Gen-2 Atlas 1 Booster):
  1. Launch 4 fresh crew (Pilot, Engineer, 2x Scientists) on Atlas 1 to 100 km equatorial LKO
     (T-10 countdown with T-3 hold-down liquid ignition; LES jettisons with Atlas S2).
  2. Use Atlas 1 Stage 2 spare dV (keeping >= 100 m/s for disposal) for an initial Ap kick,
     then pause for operator to separate Athena 2 (Stage 2 TD-25 + Poodle) and run
     `tools/deorbit.py --at apoapsis --pe 15` on Atlas 1 Stage 2 (zero debris).
  3. Raise Athena 2 to 5,800 x 4,632 km -> rendezvous 40 m off 'Aging Kerbin CM-R Satellite 0DSLM'
     -> Engineer EVA attaches 'Radiator Panel (edge)' (+$135.6k).
  4. Drop Pe to 120 km at Ap -> flatten 15.7 deg -> 0.0 deg at eq_highest_ad -> circularize 120 km
     -> rendezvous 150 m off Hestia 1 -> hard dock nose Clamp-O-Tron (0.35 m/s) -> safe Poodle.
  5. Operator handover: confirm SSOneYear 1-year timer ticking, transmit PMA-4 lab science (~2,745 sci),
     rotate all 4 fresh crew into Hestia 1 (2/2 Scientists in PMA-4), board all 4 outgoing crew
     (Munbro, Lagergee, Leested, Jouki) into Athena 2, manually undock, switch focus to Athena 2,
     and back ~50-100 m clear on RCS.
  6. Deorbit Athena 2 (Pe 30 km at Apoapsis), warp to 80 km, SAS retrograde, jettison SM
     (Decoupler.2 fallback immune to post-docking stage renumbering), and recover all 4 outgoing
     crew under RealChute Stack Chute (Athena 1.25m Combo).
"""

from __future__ import annotations

import math
from pathlib import Path
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fsw import Mission, dock_with_target, find_vessel_in_soi
from fsw.log import get_logger

log = get_logger("hestia_exp_4")

LKO_ALT_KM = 100.0
SAT_QUERY = "0DSLM"
SAT_AP_KM = 5800.0
SAT_PE_KM = 4632.0
RETURN_PE_KM = 120.0
HESTIA_ALT_KM = 150.0


with Mission("Hestia Expedition 4") as mission:
    # 6-stage layout (bottom -> top, matching Hestia Expedition 4.craft on Atlas 2):
    #   5: atlas_s1 (Allosaur @ 35% gimbal + 4x launch clamps)
    #   4: atlas_s2 (EP-25 + MR-4 'Iguanodon')
    #   3: csm      (TD-25 + Athena 2 Poodle)
    #   2: sm_sep   (Athena 2 SM Decoupler.2)
    #   1: chutes   (RealChute Stack Chute — Athena 1.25m Combo)
    #   0: les      (LaunchEscapeSystem, decoupler staging disabled — jettisoned at 60 km by ascent.py)
    craft = mission.craft(stages=["atlas_s1", "atlas_s2", "csm", "sm_sep", "chutes", "les"])
    ctx = mission.ctx
    assert ctx is not None

    if mission.step("launch"):
        craft.require_vessel(part_name="command-25-1", min_crew=2)
        crew = [c.name for c in craft.vessel.crew]
        log.info("Hestia Expedition 4 crew manifest (%d): %s.", len(crew), ", ".join(crew))
        if not craft.has_contract("Live for One Year in Space"):
            log.warning("Contract 'Live for One Year in Space' (SSOneYear) not active — verify Mission Control.")
        if not craft.has_contract("Attach a new part to satellite"):
            log.warning("Contract 'Attach a new part to satellite in orbit of Kerbin' not active.")

        craft.set_control_from_root()
        craft.require(
            craft.launch_to_orbit(
                alt_km=LKO_ALT_KM,
                inc_deg=0.0,
                stop_at="atlas_s2",
                les_alt_km=60.0,
                deploy_panels=True,
                deploy_antennas=True,
                open_bays=False,
                countdown_s=10,
                hold_down_s=3,
            ),
            "Launch Athena 2 to 100 km LKO on Atlas 2",
        )
        if not mission.dry_run:
            craft.screenshot("lko_orbit")
            log.info("Circular 100 km LKO achieved on Atlas 1 Stage 2 (%.0f m/s remaining).", craft.stage_dv_ms)

    if mission.step("boost_and_sep"):
        craft.require_vessel(part_name="command-25-1", min_crew=2)
        if craft.current_stage > craft.stage_number("csm"):
            dv_s2 = craft.stage_dv_ms
            if dv_s2 >= 420.0:
                log.info("Atlas 1 Stage 2 spare dV %.0f m/s -> kicking Ap to 900 km (reserves >= 125 m/s for deorbit).", dv_s2)
                craft.require(craft.change_apoapsis(900.0, at="x_from_now", lead_time=45.0), "Atlas S2 Ap kick (900 km)")
            elif dv_s2 >= 260.0:
                log.info("Atlas 1 Stage 2 spare dV %.0f m/s -> kicking Ap to 500 km (reserves >= 100 m/s for deorbit).", dv_s2)
                craft.require(craft.change_apoapsis(500.0, at="x_from_now", lead_time=45.0), "Atlas S2 Ap kick (500 km)")
            else:
                log.info("Atlas 1 Stage 2 spare dV %.0f m/s -> separating in 100 km LKO for clean deorbit.", dv_s2)

            mission.wait_for_player(
                f"Atlas 2 Stage 2 ready for disposal ({craft.stage_dv_ms:.0f} m/s rem).\n"
                "  1. Press SPACE once (Stage 3) to separate Athena 2 and arm the CSM Poodle.\n"
                "  2. Switch to Atlas 2 Stage 2 ('[' / ']') and run:\n"
                "     .venv/bin/python tools/deorbit.py --at apoapsis --pe 15\n"
                "  3. Switch back to Athena 2 and press ENTER to climb to Aging Kerbin CM-R Satellite 0DSLM."
            )

        craft.require_vessel(part_name="command-25-1", min_crew=2)
        craft.set_control_from_root()
        craft.activate_engines()
        craft.deploy_payload(open_bays=True)
        log.info("Athena 2 CSM armed solo (%.0f m/s dV).", craft.stage_dv_ms)

    if mission.step("repair_sat"):
        craft.require_vessel(part_name="command-25-1", min_crew=2)
        craft.set_control_from_root()
        craft.activate_engines()

        o = craft.vessel.orbit
        if o.apoapsis_altitude / 1000.0 < SAT_PE_KM - 200.0:
            log.info("Raising Ap %.0f km -> %.0f km at Pe for 0DSLM rendezvous.", o.apoapsis_altitude / 1000.0, SAT_AP_KM)
            craft.require(craft.change_apoapsis(SAT_AP_KM, at="periapsis"), "Raise Ap to 5,800 km")

        o = craft.vessel.orbit
        if o.periapsis_altitude / 1000.0 < SAT_PE_KM - 400.0:
            log.info("Raising Pe %.0f km -> %.0f km at Ap into 0DSLM altitude band.", o.periapsis_altitude / 1000.0, SAT_PE_KM)
            craft.require(craft.change_periapsis(SAT_PE_KM, at="apoapsis"), "Raise Pe to 4,632 km")

        craft.require(craft.rendezvous(SAT_QUERY, distance_m=40.0), "Rendezvous with 0DSLM")
        craft.screenshot("sat_0dslm_rendezvous")
        log.info("Holding 40 m off 0DSLM (CSM dV %.0f m/s).", craft.stage_dv_ms)
        mission.wait_for_player(
            "Holding 40 m off Aging Kerbin CM-R Satellite 0DSLM.\n"
            "  1. EVA your Engineer with 'Radiator Panel (edge)' in inventory.\n"
            "  2. Press 'I' (EVA Construction) and attach 'Radiator Panel (edge)' onto 0DSLM.\n"
            "  3. Confirm contract 'Attach a new part to satellite in orbit of Kerbin' completes (+$104k).\n"
            "  4. Board Athena 2 and press ENTER to transfer back down to Hestia 1."
        )

    if mission.step("aerobrake"):
        craft.require_vessel(part_name="command-25-1", min_crew=2)
        craft.set_control_from_root()
        for node in list(craft.vessel.control.nodes):
            node.remove()

        # Trim Ap <= 800 km via gentle high-altitude aerobraking passes (keeps >= 450 m/s for Hestia 1 + deorbit).
        target_ap_km = 800.0
        target_pe_km = 53.0
        pass_num = 0
        while craft.vessel.orbit.apoapsis_altitude / 1000.0 > target_ap_km and pass_num < 8:
            pass_num += 1
            o = craft.vessel.orbit
            ap_before_km = o.apoapsis_altitude / 1000.0
            pe_km = o.periapsis_altitude / 1000.0

            if pe_km > target_pe_km + 1.5 or pe_km < 48.0:
                log.info(
                    "Aerobrake pass %d: setting Pe %.1f km -> %.1f km at Apoapsis (Ap=%.0f km).",
                    pass_num, pe_km, target_pe_km, ap_before_km,
                )
                craft.require(
                    craft.change_periapsis(target_pe_km, at="apoapsis"),
                    f"Set aerobrake Pe ({target_pe_km:.0f} km)",
                )

            craft.stow_payload(retract_panels=True, retract_antennas=True, close_bays=True)
            craft.lock_sas_retrograde(settle_s=3.0, retract_antennas=True)
            craft.warp_to_altitude(75.0, falling=True, lead_s=15.0)
            craft.lock_sas_retrograde(settle_s=2.0, retract_antennas=True)
            log.info("Aerobrake pass %d: entering atmosphere (Ap=%.0f km, Pe=%.1f km).", pass_num, ap_before_km, craft.vessel.orbit.periapsis_altitude / 1000.0)

            # Ride through atmosphere at 1x while SAS holds retrograde; abort cleanly if Ap drops dangerously low.
            entered = False
            last_log = 0.0
            while True:
                alt_km = craft.vessel.flight().mean_altitude / 1000.0
                vspd = craft.vessel.flight(craft.vessel.orbit.body.reference_frame).vertical_speed
                ap_now = craft.vessel.orbit.apoapsis_altitude / 1000.0
                pe_now = craft.vessel.orbit.periapsis_altitude / 1000.0
                if alt_km < 70.0:
                    entered = True
                if time.time() - last_log >= 5.0:
                    log.info("Aerobrake pass %d: Alt %.1f km | Ap %.0f km | Pe %.1f km", pass_num, alt_km, ap_now, pe_now)
                    last_log = time.time()
                if entered and alt_km > 71.5 and vspd > 0.0:
                    break
                if ap_now < 120.0:
                    craft.abort(f"Aerobrake Ap dropped to {ap_now:.0f} km — taking over.")
                time.sleep(0.5)

            ap_after_km = craft.vessel.orbit.apoapsis_altitude / 1000.0
            drop_km = ap_before_km - ap_after_km
            log.info("Aerobrake pass %d complete: Ap %.0f km -> %.0f km (trimmed %.0f km).", pass_num, ap_before_km, ap_after_km, drop_km)
            if ap_after_km > target_ap_km and drop_km < 1200.0 and target_pe_km > 49.5:
                target_pe_km = max(49.5, target_pe_km - 1.5)
                log.info("Shallow drag (%.0f km trimmed) -> nudging next pass Pe to %.1f km.", drop_km, target_pe_km)

        # Lift Pe back out of the atmosphere at Ap and re-deploy solar/antennas.
        if craft.vessel.orbit.periapsis_altitude / 1000.0 < 100.0:
            log.info("Raising Pe out of atmosphere -> %.0f km at Apoapsis.", RETURN_PE_KM)
            craft.require(craft.change_periapsis(RETURN_PE_KM, at="apoapsis"), "Raise Pe to 120 km post-aerobrake")
        craft.deploy_payload(open_bays=True)
        log.info(
            "Aerobrake complete: Ap %.0f km x Pe %.0f km (CSM dV %.0f m/s).",
            craft.vessel.orbit.apoapsis_altitude / 1000.0,
            craft.vessel.orbit.periapsis_altitude / 1000.0,
            craft.stage_dv_ms,
        )

    if mission.step("transfer_hestia"):
        craft.require_vessel(part_name="command-25-1", min_crew=2)
        craft.set_control_from_root()
        craft.activate_engines()

        o = craft.vessel.orbit
        if o.apoapsis_altitude / 1000.0 > 400.0:
            if o.periapsis_altitude / 1000.0 > HESTIA_ALT_KM + 50.0:
                log.info("Dropping Pe %.0f km -> %.0f km at Apoapsis.", o.periapsis_altitude / 1000.0, RETURN_PE_KM)
                craft.require(craft.change_periapsis(RETURN_PE_KM, at="apoapsis"), "Drop Pe to 120 km")

            inc_deg = math.degrees(craft.vessel.orbit.inclination)
            if inc_deg > 1.0:
                log.info("Flattening Kerbin inclination %.2f deg -> 0.0 deg at eq_highest_ad.", inc_deg)
                craft.require(craft.change_inclination(0.0, at="eq_highest_ad"), "Flatten inclination to equatorial")

            if craft.vessel.orbit.apoapsis_altitude / 1000.0 > HESTIA_ALT_KM + 50.0:
                craft.require(craft.circularize(at="periapsis"), "Circularize 120 km LKO phasing orbit")

        log.info("In LKO phasing orbit (%.0f m/s dV) — rendezvousing with Hestia 1.", craft.stage_dv_ms)
        craft.require(craft.rendezvous("Hestia 1", distance_m=150.0), "Rendezvous 150 m off Hestia 1")
        craft.screenshot("hestia_approach")
        mission.wait_for_player(
            "Holding ~150 m off Hestia 1. Optional: right-click your preferred free Clamp-O-Tron on Hestia 1 "
            "-> 'Set as Target' (otherwise dock auto-picks the closest facing free port), then press ENTER to dock."
        )

    if mission.step("dock"):
        craft.require_vessel(part_name="command-25-1", min_crew=2)
        target = find_vessel_in_soi(ctx, "Hestia 1", body_name="Kerbin")
        chosen_tgt_port = ctx.sc.target_docking_port
        if chosen_tgt_port is not None:
            log.info("Docking Athena 2 nose Clamp-O-Tron to operator-selected port on %s.", target.name)
        else:
            log.info("Docking Athena 2 nose Clamp-O-Tron to nearest facing port on %s.", target.name)

        craft.require(
            dock_with_target(ctx, target, speed_limit=0.35, tgt_port=chosen_tgt_port),
            "Dock Athena 2 with Hestia 1",
        )
        time.sleep(2.5)
        craft.screenshot("hestia_docked")

        # Safe docked Athena 2 Poodle engine while berthed at Hestia 1.
        for eng in craft.vessel.parts.engines:
            if eng.part.name == "liquidEngine2-2.v2" and eng.active:
                eng.active = False
                log.info("Safed docked CSM engine (%s).", eng.part.title)

    if mission.step("rotate_crew"):
        mission.wait_for_player(
            "Athena 2 hard-docked to Hestia 1.\n"
            "  1. Confirm 'Live for One Year in Space' (SSOneYear) 1-year timer started ticking.\n"
            "  2. Transmit queued PMA-4 'Nature' lab science (~2,745 sci).\n"
            "  3. Optional: top off Athena 2 LF/Ox/MP from Hestia Depot 1 (need >= 150 m/s for deorbit).\n"
            "  4. Move the 4 fresh crew into Hestia 1 (2/2 Scientists in PMA-4 'Nature').\n"
            "  5. Board all 4 outgoing crew (Munbro, Lagergee, Leested, Jouki) into Athena 2's Pandora pod.\n"
            "  6. Manually undock Athena 2's nose Clamp-O-Tron, switch focus to Athena 2 ('[' / ']'), back ~50-100 m\n"
            "     clear on RCS, confirm SSOneYear timer is still ticking, then press ENTER to deorbit."
        )

    if mission.step("deorbit"):
        craft.require_vessel(part_name="command-25-1", min_crew=4)
        v = craft.vessel
        pods = v.parts.with_name("command-25-1")
        v.parts.controlling = pods[0]
        craft.activate_engines()
        time.sleep(1.0)

        ret_crew = [c.name for c in v.crew]
        log.info("Deorbiting '%s' (%d crew: %s | dV %.0f m/s).", v.name, len(ret_crew), ", ".join(ret_crew), craft.stage_dv_ms)
        craft.require(craft.change_periapsis(30.0, at="apoapsis"), "Athena 2 deorbit burn")

        craft.warp_to_altitude(80.0, falling=True)
        craft.screenshot("reentry_interface")
        craft.lock_sas_retrograde(settle_s=4.0, retract_antennas=True)

        # Separate Service Module (direct Decoupler.2 fallback handles post-docking stage renumbering).
        sm_decs = [p for p in craft.vessel.parts.with_name("Decoupler.2") if p.decoupler and not p.decoupler.decoupled]
        if sm_decs:
            if craft.current_stage > craft.stage_number("sm_sep"):
                craft.stage_to("sm_sep")
            sm_decs = [p for p in craft.vessel.parts.with_name("Decoupler.2") if p.decoupler and not p.decoupler.decoupled]
            for p in sm_decs:
                log.info("Decoupling Service Module directly (%s).", p.title)
                p.decoupler.decouple()
            time.sleep(1.5)

    if mission.step("recovery"):
        craft.require_vessel(part_name="command-25-1", min_crew=4)
        craft.reenter_and_land(collect_science=False)
        craft.screenshot("touchdown")
