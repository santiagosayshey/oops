"""Vigilance 1 — Uncrewed Minmus Rocker-Bogie Rover (MinmusRover: Alpha -> Beta -> Charlie).

Single-vessel mission profile (Vigilance 1 rover + 1P2 telescoping 4x-Spider skycrane on Atlas 1):
  1. Launch on Atlas 1 (98.55 t pad, LCH4/Ox) using Stage 2's upright OKTO2 into 100 km equatorial LKO
     (fairing jettison @ 55 km; deploy ONLY Atlas 1 Stage 2's 2x SP-W 3x2 + 2x DTS-M1).
  2. Atlas 1 Stage 2 executes Minmus transfer -> course correction -> warp to Minmus SOI.
  3. Capture into 30 x 30 km @ 8.5 deg Minmus orbit (passes directly over Site Alpha), then burn
     Stage 2 to Pe -5 km (zero-debris Minmus impact), align Normal, separate Belly TD-06 (Stage 2),
     arm 4x Spider (Stage 1) on upright skycrane Probodobodyne RND, and restore Pe to 30 km (~25 m/s).
  4. Extend & re-lock 1P2 telescoping skycrane boom (0.80 m) -> operator daylight & boom check ->
     MechJeb pinpoint touchdown at Site Alpha (+8.0776 N, -161.3063 W) @ 0.5 m/s -> engage brakes.
  5. Operator fires Stage 0 (Top TD-06 @ 30%), switches to skycrane ('[' / ']'), flies ~15 deg clear
     to impact, and returns focus to Vigilance 1 (Root RoveMate preserves MinmusRover NewVessel GUID
     and defaults straight to forward driving orientation).
  6. Extend rover SP-L 1x6 + DTS-M1 while parked, transmit Minmus surface science (clears MinmusRover
     science objective), stow deployables for driving, and hand over to `tools/rover_assist.py`.
"""

from __future__ import annotations

import math
from pathlib import Path
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fsw import Mission, TRANSMIT, clear_nodes, execute_next_node, set_smart_ass, transfer_to_body, warp_to
from fsw.log import get_logger

log = get_logger("vigilance_1")

LKO_ALT_KM = 100.0
MINMUS_ALT_KM = 30.0
MINMUS_INC_DEG = 8.5
SITE_ALPHA_LAT = 8.0776
SITE_ALPHA_LON = -161.3063
SITE_BETA_LAT = 6.9163
SITE_BETA_LON = -161.7770
SITE_CHARLIE_LAT = 7.9509
SITE_CHARLIE_LON = -161.6825


def _set_control_part(vessel, part_name: str) -> None:
    """Select the first part matching `part_name` as the active vessel control point."""
    parts = vessel.parts.with_name(part_name)
    if not parts:
        raise RuntimeError(f"Missing expected control part '{part_name}' on {vessel.name}.")
    if vessel.parts.controlling != parts[0]:
        vessel.parts.controlling = parts[0]
    log.info("Control point set to %s.", parts[0].title)


def _deploy_carrier_only(vessel) -> None:
    """Extend ONLY Atlas 1 Stage 2's solar panels and DTS-M1 dishes (parent = service-tank-25)."""
    panels = 0
    for sp in vessel.parts.solar_panels:
        parent = sp.part.parent
        if parent is not None and parent.name == "service-tank-25" and sp.deployable and not sp.deployed:
            sp.deployed = True
            panels += 1
    ants = 0
    for ant in vessel.parts.antennas:
        parent = ant.part.parent
        if parent is not None and parent.name == "service-tank-25" and ant.deployable and not ant.deployed:
            ant.deployed = True
            ants += 1
    if panels or ants:
        log.info("Extended Atlas Stage 2 payloads: %d solar panel(s), %d DTS-M1 antenna(s).", panels, ants)


def _extend_skycrane_piston(vessel) -> None:
    """Unlock 1P2 Hydraulic Cylinder, extend to 0.80 m, and re-lock for rigid skycrane descent."""
    pistons = vessel.parts.with_name("piston.02")
    if not pistons:
        log.warning("No 1P2 piston ('piston.02') found on %s — skipping boom extension.", vessel.name)
        return
    mod = next((m for m in pistons[0].modules if m.name == "ModuleRoboticServoPiston"), None)
    if mod is None:
        log.warning("ModuleRoboticServoPiston not found on 1P2 piston — extend manually via PAW.")
        return
    actions = {a.name: a for a in mod.action_list}
    for action_name, wait_s in (
        ("ServoDisgageLockAction", 0.5),
        ("ExtendPistonAction", 2.5),
        ("ServoEngageLockAction", 0.5),
    ):
        act = actions.get(action_name)
        if act is not None:
            act.activated = True
            time.sleep(wait_s)
        else:
            log.warning("Piston action '%s' not found (available: %s).", action_name, sorted(actions))
    log.info("Triggered 1P2 skycrane piston unlock -> extend (0.80 m) -> lock sequence.")


with Mission("Vigilance 1") as mission:
    # 5-stage layout (bottom -> top, matching Vigilance 1.craft):
    #   4: atlas_s1  (Allosaur @ 35% gimbal + 4x launch clamps)
    #   3: atlas_s2  (EP-25 + Harrier — LKO + TMI + Minmus 30 km capture + Pe -5 km impact)
    #   2: belly_sep (Belly TD-06 below rover)
    #   1: skycrane  (4x LV-1R 'Spider', 755 m/s vac, 6.3 Minmus TWR)
    #   0: drop      (Top TD-06 @ 30% ejection — fired manually after touchdown)
    craft = mission.craft(stages=["atlas_s1", "atlas_s2", "belly_sep", "skycrane", "drop"])
    ctx = mission.ctx
    assert ctx is not None

    if mission.step("launch"):
        craft.require_vessel(part_name="roverBody.v2", max_crew=0)
        if not craft.has_contract("Robotic Rover on Minmus"):
            log.warning("Contract 'Robotic Rover on Minmus' not detected — verify Mission Control.")

        _set_control_part(craft.vessel, "probeCoreOcto2.v2")
        craft.require(
            craft.launch_to_orbit(
                alt_km=LKO_ALT_KM,
                inc_deg=0.0,
                stop_at="atlas_s2",
                fairing_alt_km=55.0,
                deploy_panels=False,
                deploy_antennas=False,
                open_bays=False,
                countdown_s=5,
            ),
            "Launch Vigilance 1 to 100 km LKO on Atlas 1",
        )

        if not mission.dry_run:
            _deploy_carrier_only(craft.vessel)
            log.info("Atlas 1 Stage 2 in 100 km LKO with %.0f m/s dV remaining.", craft.stage_dv_ms)

    if mission.step("tmi"):
        craft.require_vessel(part_name="roverBody.v2", max_crew=0)
        _set_control_part(craft.vessel, "probeCoreOcto2.v2")
        _deploy_carrier_only(craft.vessel)

        if craft.body_name == "Kerbin":
            minmus = ctx.sc.bodies["Minmus"]
            ctx.sc.target_body = minmus
            time.sleep(0.3)

            # 1. If Mun is blocking an active transfer (e.g. Mun collision/photobomb), abort the
            #    encounter immediately by dropping Ap to 4,000 km (well below Mun's 9.57 Mm inner SOI).
            nxt = craft.vessel.orbit.next_orbit
            if nxt is not None and nxt.body.name == "Mun":
                log.warning(
                    "Mun SOI photobomb detected (Mun Pe %.1f km in %.2f h) — dropping Ap to 4,000 km.",
                    nxt.periapsis_altitude / 1000.0,
                    craft.vessel.orbit.time_to_soi_change / 3600.0,
                )
                craft.require(
                    craft.change_apoapsis(4000.0, at="x_from_now"),
                    "Abort Mun encounter (Ap -> 4,000 km)",
                )

            # 2. If in a non-Minmus elliptical orbit (e.g. post-abort 4,000 x 100 km), circularize at Ap.
            o = craft.vessel.orbit
            nxt = o.next_orbit
            if (nxt is None or nxt.body.name != "Minmus") and o.eccentricity > 0.15:
                log.info(
                    "Circularizing phasing orbit at Ap (%.0f x %.0f km) before plane match & Minmus transfer.",
                    o.apoapsis_altitude / 1000.0,
                    o.periapsis_altitude / 1000.0,
                )
                craft.require(craft.circularize(at="apoapsis"), "Circularize phasing orbit at Ap")

            # 3. Match Minmus orbital plane (6 deg) via MechJeb OperationPlane so Hohmann transfer is co-planar.
            o = craft.vessel.orbit
            nxt = o.next_orbit
            if nxt is None or nxt.body.name != "Minmus":
                rel_inc_deg = math.degrees(o.relative_inclination(minmus.orbit))
                if rel_inc_deg > 1.0:
                    log.info("Matching orbital plane with Minmus (rel inc %.2f deg -> 0 deg).", rel_inc_deg)
                    clear_nodes(ctx)
                    op = ctx.mj.maneuver_planner.operation_plane
                    op.time_selector.time_reference = ctx.mj.TimeReference.rel_highest_ad
                    op.make_nodes()
                    if op.error_message:
                        craft.hand_over(f"MechJeb OperationPlane failed: {op.error_message}")
                    craft.require(execute_next_node(ctx, wait_comms=True), "Match plane with Minmus")
                    clear_nodes(ctx)

                # 4. Plan co-planar Hohmann transfer and verify the planned node does not clip Mun SOI.
                for attempt in range(6):
                    transfer_to_body(ctx, "Minmus", plan_capture=False, execute=False, wait_comms=True)
                    nodes = craft.vessel.control.nodes
                    if not nodes:
                        craft.hand_over("MechJeb transfer_to_body did not create a Minmus transfer node.")
                    time.sleep(0.1)
                    n_nxt = nodes[0].orbit.next_orbit
                    if n_nxt is not None and n_nxt.body.name == "Mun":
                        log.warning(
                            "Planned Minmus transfer #%d clips Mun SOI — warping half-orbit to clear Mun.",
                            attempt + 1,
                        )
                        clear_nodes(ctx)
                        step_s = max(3600.0, 0.5 * craft.vessel.orbit.period)
                        warp_to(ctx, ctx.sc.ut + step_s, lead_s=0.0, label="clear Mun phase")
                        continue
                    log.info(
                        "Clean Minmus transfer plotted (dV=%.1f m/s, next_orbit=%s) — executing.",
                        nodes[0].delta_v,
                        n_nxt.body.name if n_nxt else "None",
                    )
                    craft.require(execute_next_node(ctx, wait_comms=True), "Minmus transfer burn")
                    clear_nodes(ctx)
                    break

            # 5. Mid-course correction to 30 km Minmus Pe & warp into Minmus SOI.
            if craft.body_name == "Kerbin":
                nxt = craft.vessel.orbit.next_orbit
                if nxt is None or nxt.body.name != "Minmus":
                    try:
                        log.info("No direct Minmus SOI yet — running MechJeb course correction -> %.0f km.", MINMUS_ALT_KM)
                        craft.require(craft.course_correction(MINMUS_ALT_KM), "Minmus course correction")
                    except RuntimeError as exc:
                        craft.hand_over(f"Minmus course correction failed ({exc}).")

                nxt = craft.vessel.orbit.next_orbit
                if nxt is not None and nxt.body.name == "Minmus":
                    pred_pe = nxt.periapsis_altitude / 1000.0
                    log.info("Predicted Minmus Pe = %.1f km (target %.0f km).", pred_pe, MINMUS_ALT_KM)
                    if pred_pe < 20.0 or pred_pe > 90.0:
                        try:
                            craft.course_correction(MINMUS_ALT_KM)
                        except RuntimeError as exc:
                            log.warning("Mid-course correction skipped (%s); will tune in Minmus SOI.", exc)

                craft.warp_to_soi("Minmus", lead_s=30.0)

    if mission.step("capture"):
        craft.require_vessel(part_name="roverBody.v2", max_crew=0)
        if craft.body_name != "Minmus":
            craft.abort(f"Expected Minmus SOI for capture, currently at {craft.body_name}.")

        if craft.vessel.parts.with_name("service-tank-25"):
            _set_control_part(craft.vessel, "probeCoreOcto2.v2")
            o = craft.vessel.orbit
            pe_km = o.periapsis_altitude / 1000.0
            if o.eccentricity >= 1.0 and (pe_km < 20.0 or pe_km > 60.0):
                log.info("Minmus SOI guard: adjusting Pe %.1f km -> %.0f km.", pe_km, MINMUS_ALT_KM)
                craft.require(
                    craft.change_periapsis(MINMUS_ALT_KM, at="x_from_now", lead_time=60.0),
                    "Minmus SOI Pe guard",
                )

            if craft.vessel.orbit.eccentricity >= 1.0 or craft.vessel.orbit.apoapsis_altitude / 1000.0 > MINMUS_ALT_KM + 15.0:
                craft.require(craft.circularize(at="periapsis"), "Minmus 30 km capture")

            inc_deg = math.degrees(craft.vessel.orbit.inclination)
            if abs(inc_deg - MINMUS_INC_DEG) > 1.5:
                log.info("Matching Minmus inclination %.1f -> %.1f deg for Site Alpha pass.", inc_deg, MINMUS_INC_DEG)
                craft.require(
                    craft.change_inclination(MINMUS_INC_DEG, at="eq_highest_ad"),
                    "Match 8.5 deg Minmus inclination",
                )

            # Zero-debris Atlas 1 Stage 2 disposal: burn Pe -> -5 km, align Normal before decoupling
            # so skycrane clears Stage 2 cleanly before burning prograde back to 30 km.
            if craft.vessel.orbit.periapsis_altitude / 1000.0 > 0.0:
                log.info("Disposing Atlas 1 Stage 2 onto Minmus impact (Pe -> -5 km, %.0f m/s rem).", craft.stage_dv_ms)
                craft.require(
                    craft.change_periapsis(-5.0, at="x_from_now", lead_time=45.0),
                    "Atlas 1 Stage 2 Minmus impact burn",
                )
            set_smart_ass(ctx, "normal_plus")
            time.sleep(8.0)
            set_smart_ass(ctx, "off")

            craft.stage_to("belly_sep")
            log.info("Separated Atlas 1 Stage 2 on Minmus impact trajectory — drifting 5 s clear.")
            time.sleep(5.0)
            if craft.vessel.parts.with_name("service-tank-25"):
                mission.wait_for_player(
                    "KSP kept focus on spent Atlas 1 Stage 2 after Belly TD-06 separation.\n"
                    "  Switch focus to Vigilance 1 rover/skycrane ('[' / ']'), then press ENTER to arm 4x Spider and restore 30 km Pe."
                )

        craft.require_vessel(part_name="roverBody.v2", max_crew=0)
        _set_control_part(craft.vessel, "nfex-probe-rnd-1")
        craft.activate_engines()
        if craft.vessel.orbit.periapsis_altitude / 1000.0 < 20.0:
            craft.require(
                craft.change_periapsis(MINMUS_ALT_KM, at="x_from_now", lead_time=45.0),
                "Restore skycrane 30 km Pe",
            )
        clear_nodes(ctx)
        set_smart_ass(ctx, "off")
        log.info("Vigilance 1 skycrane ready in 30 km Minmus orbit (%.0f m/s dV).", craft.stage_dv_ms)

    if mission.step("land"):
        craft.require_vessel(part_name="roverBody.v2", max_crew=0)
        if craft.vessel.parts.with_name("service-tank-25"):
            craft.abort("Atlas 1 Stage 2 is still attached — run step 'capture' before landing.")

        _set_control_part(craft.vessel, "nfex-probe-rnd-1")
        _extend_skycrane_piston(craft.vessel)

        mission.wait_for_player(
            "In 30 km Minmus orbit (8.5 deg) on Vigilance 1 skycrane (~730 m/s dV).\n"
            "  1. Visually confirm the 1P2 Hydraulic Cylinder extended to 0.80 m and re-locked (adjust in PAW if needed).\n"
            "  2. Check Map View: if Site Alpha (+8.08 N, -161.31 W) is in darkness, warp until sunlit.\n"
            "  3. Press ENTER for automated MechJeb pinpoint touchdown at Site Alpha (0.5 m/s)."
        )

        craft.stow_payload(retract_panels=True, retract_antennas=False, close_bays=False)
        craft.require(
            craft.land(lat=SITE_ALPHA_LAT, lon=SITE_ALPHA_LON, touchdown_speed=0.5),
            "Pinpoint landing at Site Alpha",
        )
        craft.vessel.control.throttle = 0.0
        craft.vessel.control.brakes = True
        log.info("Touchdown confirmed at Site Alpha — rover brakes ENGAGED.")

    if mission.step("release_skycrane"):
        craft.require_vessel(part_name="roverBody.v2", max_crew=0)
        mission.wait_for_player(
            "Landed at Site Alpha with brakes ON.\n"
            "  1. Visually confirm all 6 wheels are planted and stable.\n"
            "  2. Focus KSP, press SPACE (Stage 0 Top TD-06), immediately switch to the skycrane ('[' / ']'),\n"
            "     tilt ~15 deg away, and throttle up (Z) to fly the skycrane safely clear to impact.\n"
            "  3. Switch back to Vigilance 1 rover and press ENTER to transmit surface science."
        )

    if mission.step("surface_ops"):
        craft.require_vessel(part_name="roverBody.v2", max_crew=0)
        if craft.vessel.parts.with_name("nfex-probe-rnd-1"):
            craft.abort("Skycrane is still attached — detach and fly it clear before deploying rover antennas.")

        craft.set_control_from_root()
        craft.vessel.control.brakes = True

        # Idle-only deployables: extend SP-L 1x6 + DTS-M1 while parked, transmit, then stow for driving.
        craft.deploy_payload(open_bays=False)
        time.sleep(3.5)
        craft.do_science(on_data=TRANSMIT, force=True)
        craft.stow_payload(retract_panels=True, retract_antennas=True, close_bays=False)

        log.info(
            "Surface science transmitted and deployables stowed (fixed 14x OX-STAT + 2x 16-S active).\n"
            "  Root RoveMate is controlling forward and Small Inline RW is SAS Only.\n"
            "  Release Brakes (B) and drive with rover_assist.py:\n"
            "    Site Beta (1.31 km):    .venv/bin/python tools/rover_assist.py --speed 10 --lat %.4f --lon %.4f --name \"Site Beta\"\n"
            "    Site Charlie (1.09 km): .venv/bin/python tools/rover_assist.py --speed 10 --lat %.4f --lon %.4f --name \"Site Charlie\"",
            SITE_BETA_LAT,
            SITE_BETA_LON,
            SITE_CHARLIE_LAT,
            SITE_CHARLIE_LON,
        )
