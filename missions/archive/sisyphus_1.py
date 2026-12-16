"""Sisyphus 1 — Uncrewed Class B Asteroid Redirect Mission (Ast. MPJ-627 -> Mun Orbit).

Single-vessel muscle tug (Sisyphus 1 on Kronos 1 Booster, 56.70 t payload, 6,059 m/s vac):
  1. launch_lko: Launch on Kronos 1 to 122 km equatorial LKO (55 km fairing jettison,
     autostage stop at S2 Vulture), photo op, and pause for zero-debris Kronos 1 S2
     separation and self-deorbit.
  2. arm_tug: Unconditional post-sep control point (RC-L01) + Poodle arming + payload
     deploy, then pause for operator rails-warp until Ast. MPJ-627 enters Kerbin SOI.
  3. match_asteroid_plane: Match orbital plane with Ast. MPJ-627 inside Kerbin SOI via
     MechJeb OperationPlane.
  4. intercept_and_claw: Operator rendezvous, Claw capture, Free Pivot CoM alignment,
     and Lock Pivot handover (plus safety check that Kerbin Pe >= 122 km).
  5. capture_kerbin: Capture and circularize Sisyphus 1 + Ast. MPJ-627 in Kerbin orbit
     at periapsis via MechJeb, then log remaining loaded KER dV and photo op.
  6. deliver_to_mun: Match planes with Mun, Hohmann transfer to Mun, rails-warp to Mun
     SOI, circularize at Mun periapsis, hold stability for 15 s (contract check), and
     final photo op.
"""

from __future__ import annotations

from pathlib import Path
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fsw import Mission, Ok, maneuver, rendezvous
from fsw.log import get_logger
from fsw.warp import safe_warp_altitude_km

log = get_logger("sisyphus_1")

ASTEROID_NAME = "Ast. MPJ-627"
LKO_ALT_KM = safe_warp_altitude_km("Kerbin")  # 122.0 km -> 100x rails warp
BI_ELLIPTIC_AP_KM = 25_000.0
CAPTURE_AP_KM = 40_000.0
MAX_AUTO_PLANE_DV_MS = 1_500.0
MIN_SAFE_PE_KM = 100.0
POD_CORE_PART = "probeStackLarge"
CLAW_PART = "GrapplingDevice"
POODLE_PART = "liquidEngine2-2.v2"


with Mission("Sisyphus 1") as mission:
    # 4-stage layout (bottom -> top, verified by tools/inspect_craft.py):
    #   3: s1  (Kronos 1 S1 Manatee + 4x Launch Clamps)
    #   2: s2  (EP-37 + Kronos 1 S2 Vulture)
    #   1: sep (TD-25 payload decoupler)
    #   0: tug (Sisyphus 1 Poodle)
    craft = mission.craft(stages=["s1", "s2", "sep", "tug"])
    ctx = mission.ctx
    assert ctx is not None

    if mission.step("launch_lko"):
        craft.require_vessel(part_name=POD_CORE_PART, max_crew=0)
        if craft.vessel.situation.name == "pre_launch":
            craft.set_control_from_root()
            res = craft.launch_to_orbit(
                alt_km=LKO_ALT_KM,
                inc_deg=0.0,
                stop_at="s2",
                fairing_alt_km=55.0,
                deploy_panels=True,
                deploy_antennas=True,
            )
            craft.require(res, "Kronos 1 LKO ascent")
            craft.screenshot("sisyphus1_lko")
        mission.wait_for_player(
            "Zero-debris S2 disposal: decouple TD-25 (Stage 1), switch to Kronos 1 S2, "
            "burn retrograde to Pe 15 km for burn-up, switch focus back to Sisyphus 1, "
            "then press Continue."
        )

    if mission.step("arm_tug"):
        craft.require_vessel(part_name=CLAW_PART, max_crew=0)
        craft.set_control_from_root()
        craft.activate_engines(part_name=POODLE_PART)
        craft.deploy_payload(open_bays=False)
        log.info(
            "Sisyphus 1 armed in %s orbit: Ap=%.1f km Pe=%.1f km | KER dV=%.0f m/s.",
            craft.body_name,
            craft.vessel.orbit.apoapsis_altitude / 1000.0,
            craft.vessel.orbit.periapsis_altitude / 1000.0,
            craft.remaining_dv_ms,
        )
        mission.wait_for_player(
            f"Warp forward (~61 d) until {ASTEROID_NAME} enters Kerbin SOI, set "
            f"{ASTEROID_NAME} as target (optional), verify focus is on Sisyphus 1, "
            "and press Continue to match planes."
        )

    if mission.step("match_asteroid_plane"):
        craft.require_vessel(part_name=CLAW_PART, max_crew=0)
        craft.set_control_from_root()
        asteroid = ctx.sc.target_vessel
        if asteroid is None or ASTEROID_NAME.lower() not in asteroid.name.lower():
            craft.hand_over(
                f"Set {ASTEROID_NAME} as Target in Map View once it enters Kerbin SOI, "
                "then resume --from match_asteroid_plane."
            )
        if asteroid.orbit.body.name != "Kerbin":
            craft.hand_over(
                f"{asteroid.name} is still in {asteroid.orbit.body.name} SOI. "
                "Warp until it enters Kerbin SOI, then resume --from match_asteroid_plane."
            )
        rel_inc_deg = craft.vessel.orbit.relative_inclination(asteroid.orbit) * 57.29577951308232
        log.info(
            "Target %s in Kerbin SOI: Pe=%.1f km | ecc=%.3f | rel_inc=%.2f deg.",
            asteroid.name,
            asteroid.orbit.periapsis_altitude / 1000.0,
            asteroid.orbit.eccentricity,
            rel_inc_deg,
        )
        if rel_inc_deg > 0.5:
            # For large plane changes (>25 deg) from LKO, do a bi-elliptic plane change:
            # raise Ap to 25,000 km AT the next AN/DN so the opposite AN/DN lands right at
            # high Ap (~170 m/s orbital speed), turning a ~4,000 m/s LKO flip into ~260 m/s.
            ap_km = craft.vessel.orbit.apoapsis_altitude / 1000.0
            if rel_inc_deg > 25.0 and ap_km < 15_000.0:
                maneuver.clear_nodes(ctx)
                op = ctx.mj.maneuver_planner.operation_plane
                op.time_selector.time_reference = ctx.mj.TimeReference.rel_nearest_ad
                op.make_nodes()
                nodes = craft.vessel.control.nodes
                if nodes:
                    an_dn_ut = nodes[0].ut
                    maneuver.clear_nodes(ctx)
                    lead_s = max(15.0, an_dn_ut - ctx.sc.ut)
                    log.info(
                        "High rel_inc (%.1f deg) in LKO: raising Ap to %.0f km at AN/DN (T-%.0fs) "
                        "for cheap bi-elliptic plane flip.",
                        rel_inc_deg,
                        BI_ELLIPTIC_AP_KM,
                        lead_s,
                    )
                    res = craft.change_apoapsis(
                        BI_ELLIPTIC_AP_KM, at="x_from_now", lead_time=lead_s
                    )
                    craft.require(res, "Bi-elliptic Ap raise at AN/DN")
                else:
                    maneuver.clear_nodes(ctx)

            maneuver.clear_nodes(ctx)
            op = ctx.mj.maneuver_planner.operation_plane
            op.time_selector.time_reference = ctx.mj.TimeReference.rel_highest_ad
            op.make_nodes()
            err = (op.error_message or "").strip()
            nodes = craft.vessel.control.nodes
            if err or not nodes:
                log.warning("MechJeb plane-match node declined (%s); proceeding to manual intercept.", err)
            elif nodes[0].delta_v > MAX_AUTO_PLANE_DV_MS:
                dv = nodes[0].delta_v
                maneuver.clear_nodes(ctx)
                craft.hand_over(
                    f"Planned plane-match burn is {dv:.0f} m/s (> {MAX_AUTO_PLANE_DV_MS:.0f} m/s guard). "
                    "Raise Ap at AN/DN or handle intercept manually."
                )
            else:
                res = maneuver.execute_next_node(ctx)
                craft.require(res, f"Plane match with {asteroid.name}")

    if mission.step("rendezvous_solar"):
        craft.require_vessel(part_name=CLAW_PART, max_crew=0)
        craft.set_control_from_root()
        craft.activate_engines(part_name=POODLE_PART)
        asteroid = ctx.sc.target_vessel
        if asteroid is None or ASTEROID_NAME.lower() not in asteroid.name.lower():
            craft.hand_over(f"Set {ASTEROID_NAME} as Target in Map View, then resume --from rendezvous_solar.")
        if asteroid.orbit.body.name != craft.body_name:
            craft.hand_over(
                f"{asteroid.name} is in {asteroid.orbit.body.name} SOI while Sisyphus 1 is in "
                f"{craft.body_name} SOI. Warp briefly until both share Sun SOI, then resume --from rendezvous_solar."
            )
        dist_m, rspd = rendezvous.relative_state(craft.vessel, asteroid)
        log.info(
            "Solar rendezvous with %s in %s SOI: dist=%.1f km | rel_spd=%.1f m/s | KER dV=%.0f m/s.",
            asteroid.name,
            craft.body_name,
            dist_m / 1000.0,
            rspd,
            craft.remaining_dv_ms,
        )
        if dist_m > 150.0:
            res = rendezvous.rendezvous_with_target(
                ctx,
                asteroid,
                desired_distance=50.0,
                max_phasing_orbits=2,
                max_closing_speed=250.0,
            )
            craft.require(res, f"Rendezvous with {asteroid.name}")

        dist_end, rspd_end = rendezvous.relative_state(craft.vessel, asteroid)
        log.info("Arrived at %s: dist=%.0f m | rel_spd=%.1f m/s.", asteroid.name, dist_end, rspd_end)
        craft.screenshot("sisyphus1_standoff")

    if mission.step("claw_handover"):
        craft.require_vessel(part_name=CLAW_PART, max_crew=0)
        mission.wait_for_player(
            f"Standoff with {ASTEROID_NAME}: Arm Claw -> right-click asteroid -> "
            "Target Center of Mass -> ease in at 0.5-1.0 m/s on RCS -> Free Pivot -> "
            "align through CoM -> Lock Pivot. Press Continue for Kerbin return & Mun delivery."
        )

    if mission.step("return_to_kerbin"):
        craft.require_vessel(part_name=CLAW_PART, max_crew=0)
        craft.set_control_from_root()
        craft.activate_engines(part_name=POODLE_PART)
        log.info(
            "Asteroid latched! Combined mass=%.1f t | Loaded KER dV=%.0f m/s | SOI=%s.",
            craft.vessel.mass / 1000.0,
            craft.remaining_dv_ms,
            craft.body_name,
        )
        if craft.body_name == "Sun":
            res = craft.match_planes("Kerbin", at="rel_highest_ad", min_rel_inc_deg=0.5)
            craft.require(res, "Plane match with Kerbin")

            # Check transfer wait time first; if co-orbital period causes a > 6-year wait,
            # drop solar Pe to 11,800 Mm (~200 m/s) to phase back into Kerbin in a few years.
            kerbin_year_s = 9_203_545.0
            res = maneuver.transfer_to_body(ctx, "Kerbin", execute=False, avoid_obstruction=False)
            nodes = craft.vessel.control.nodes
            wait_yr = (nodes[0].ut - ctx.sc.ut) / kerbin_year_s if nodes else 99.0
            maneuver.clear_nodes(ctx)
            if wait_yr > 6.0 and craft.vessel.orbit.periapsis_altitude > 12_000_000_000.0:
                log.info(
                    "Direct Kerbin transfer wait is %.1f yr; lowering solar Pe to 11,800 Mm (~200 m/s) to phase faster.",
                    wait_yr,
                )
                res = craft.change_periapsis(11_800_000.0, at="apoapsis")
                craft.require(res, "Solar phasing burn toward Kerbin")

            res = maneuver.transfer_to_body(ctx, "Kerbin", execute=False, avoid_obstruction=False)
            craft.require(res, "Plan solar transfer to Kerbin")
            nodes = craft.vessel.control.nodes
            if not nodes:
                craft.hand_over("MechJeb produced no Kerbin transfer node.")
            wait_yr = (nodes[0].ut - ctx.sc.ut) / kerbin_year_s
            dv = nodes[0].delta_v
            if wait_yr > 10.0 or dv > 750.0:
                maneuver.clear_nodes(ctx)
                craft.hand_over(
                    f"Planned Kerbin return is T+{wait_yr:.1f} yr / {dv:.0f} m/s (outside guard)."
                )
            log.info("Executing Kerbin return transfer (T+%.1f yr, dV=%.0f m/s).", wait_yr, dv)
            craft.require(maneuver.execute_next_node(ctx), "Solar transfer back to Kerbin")

            res = craft.course_correction(500.0)
            if not isinstance(res, Ok):
                log.warning("Kerbin course correction skipped/declined (%s); proceeding to SOI.", res)
            craft.warp_to_soi("Kerbin", lead_s=30.0)

    if mission.step("capture_kerbin"):
        craft.require_vessel(part_name=CLAW_PART, max_crew=0)
        craft.set_control_from_root()
        craft.activate_engines(part_name=POODLE_PART)
        pe_km = craft.vessel.orbit.periapsis_altitude / 1000.0
        ecc = craft.vessel.orbit.eccentricity
        ap_km = craft.vessel.orbit.apoapsis_altitude / 1000.0
        if pe_km < MIN_SAFE_PE_KM:
            craft.hand_over(
                f"Kerbin Pe is {pe_km:.1f} km (< {MIN_SAFE_PE_KM:.0f} km). "
                "Raise Pe above atmosphere first, then resume --from capture_kerbin."
            )
        # Capture into high elliptical Kerbin orbit (Ap ~40,000 km) so flipping retrograde
        # inclination back to Mun's equatorial plane stays cheap (~150-250 m/s).
        if ecc >= 1.0 or ap_km > CAPTURE_AP_KM + 2_000.0:
            target_ap = max(CAPTURE_AP_KM, pe_km + 5_000.0)
            log.info(
                "Capturing with asteroid at Pe=%.1f km -> Ap=%.0f km (ecc=%.3f, KER dV=%.0f m/s).",
                pe_km,
                target_ap,
                ecc,
                craft.remaining_dv_ms,
            )
            res = craft.change_apoapsis(target_ap, at="periapsis")
            craft.require(res, "Kerbin elliptical capture")
        craft.screenshot("sisyphus1_captured")
        log.info(
            "Kerbin capture complete: Ap=%.1f km Pe=%.1f km | Mass=%.1f t | KER dV=%.0f m/s.",
            craft.vessel.orbit.apoapsis_altitude / 1000.0,
            craft.vessel.orbit.periapsis_altitude / 1000.0,
            craft.vessel.mass / 1000.0,
            craft.remaining_dv_ms,
        )

    if mission.step("deliver_to_mun"):
        craft.require_vessel(part_name=CLAW_PART, max_crew=0)
        craft.set_control_from_root()
        if craft.body_name == "Kerbin":
            # Flip asteroid back to Mun's equatorial plane while Ap is still high (~40,000 km).
            res = craft.match_planes("Mun", at="rel_highest_ad", min_rel_inc_deg=0.5)
            craft.require(res, "Plane match with Mun")
            if craft.vessel.orbit.eccentricity > 0.15:
                res = craft.circularize(at="periapsis")
                craft.require(res, "Circularize before Mun transfer")
            res = craft.transfer_to("Mun")
            craft.require(res, "Mun Hohmann transfer")
            craft.warp_to_soi("Mun", lead_s=30.0)

        if craft.body_name != "Mun":
            craft.hand_over(f"Expected Mun SOI for capture, currently in {craft.body_name} SOI.")

        res = craft.circularize(at="periapsis")
        craft.require(res, "Mun orbital capture")
        craft.vessel.control.sas = True
        log.info("Holding attitude stability for 15 s to satisfy contract...")
        time.sleep(15.0)
        craft.screenshot("sisyphus1_mun_orbit")
        log.info(
            "Sisyphus 1 COMPLETE in Mun orbit: Ap=%.1f km Pe=%.1f km | Mass=%.1f t | KER dV=%.0f m/s.",
            craft.vessel.orbit.apoapsis_altitude / 1000.0,
            craft.vessel.orbit.periapsis_altitude / 1000.0,
            craft.vessel.mass / 1000.0,
            craft.remaining_dv_ms,
        )
