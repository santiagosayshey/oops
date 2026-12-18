"""Phoebe 3 FT-2 — Uncrewed Mun Qualification Flight (Stable-Orbit S2 Sep, 3 Hops, Fire-in-the-Hole Ascent, 2-Axis RCS).

Single-vessel uncrewed flight qualification of upgraded Phoebe 3 on Kronos 1 Booster
(1 mandatory + 1 conditional wait_for_player checkpoint, never back-to-back):
  1. launch_lko: Launch uncrewed Phoebe 3 FT-2 (max_crew=0) on Kronos 1 to 100 km equatorial LKO
     (dynamic Vulture stop_stage, fairing drop @ 55 km, post-circ payload deploy + photo).
  2. mun_transfer_and_capture: Kronos 1 S2 (Vulture) executes Mun transfer, guarded course correction
     (Pe 45 km), warps to Mun SOI, and captures into stable 45 km circular Mun orbit.
  3. s2_manual_sep_handoff: Stable-orbit manual Kronos S2 separation (Rule 4 — no suborbital tug-drop).
     Pauses in 45 km Mun orbit for operator EnginePlate2 decouple (and optional S2 BG seismic impact),
     re-validates in a while loop that service-tank-375 is detached, then unconditionally locks root
     mk1-3pod control and arms ONLY the 2x Descent Terriers (parent == EnginePlate2).
  4. initial_landing: Pick flat sunlit equatorial Mun site (slope <= 4 deg, |lat| <= 10 deg) and land
     via MechJeb Landing Guidance (0.5 m/s touchdown, auto LTR-1 deploy < 250 m radar).
  5. hop_1_10km: 16-azimuth flat sunlit ridge-penalized scan (10 km) + calm-touchdown ZEM/ZEV PDG hop.
  6. hop_2_25km: 16-azimuth flat sunlit ridge-penalized scan (25 km) + calm-touchdown ZEM/ZEV PDG hop.
  7. hop_3_25km: Dynamic Ascent-to-Descent LFO cross-transfer guard before 25 km hop (pauses if
     Descent dV < req_dv while Ascent has >= 300 m/s spare above 950 m/s Mun floor; auto-scales
     to 15 km or skips cleanly if operator declines transfer).
  8. ascent_stage_qual: Verify live CommNet, dynamic stage-sync strictly above live Ascent Stage
     (never touching Stage 0 RC.stack), simultaneous Fire-in-the-Hole liftoff (stage_on_liftoff=True)
     to 20 km Mun orbit, 2-axis 4x rcsblock-aero-5way-1 RCS translation test (forward + right), and
     guarded Pe -> -10 km zero-debris Mun impact disposal.
"""

from __future__ import annotations

import math
from pathlib import Path
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fsw import (
    Mission,
    Ok,
    change_periapsis,
    circularize,
    clear_nodes,
    course_correction,
    execute_next_node,
    set_smart_ass,
)
from fsw.hopper import minimum_energy_hop_dv
from fsw.landing import pick_flat_site, site_relief_m, site_slope_deg
from fsw.log import get_logger

log = get_logger("phoebe_3_ft2")

LKO_ALT_KM = 100.0
MUN_ORBIT_ALT_KM = 45.0
ASCENT_ORBIT_ALT_KM = 20.0
ASCENT_IMPACT_PE_KM = -10.0

HOP_3_DIST_KM = 25.0
HOP_3_SCALED_DIST_KM = 15.0
HOP_3_MIN_SAFE_DV_MS = 450.0
MUN_ASCENT_FLOOR_DV_MS = 950.0
ASCENT_TRANSFER_MIN_SPARE_MS = 300.0


def _arm_phoebe_stage(craft, role: str) -> int:
    """Enforce root mk1-3pod control and arm ONLY the engines belonging to `role` ('s2', 'descent', 'ascent').

    Distinguishes Phoebe 3's identical `liquidEngine3.v2` parts by their immutable parent part:
      - Descent Terriers (2x): parent == 'EnginePlate2' (Stage 2)
      - Ascent Terrier  (1x): parent == 'EnginePlate1p5' (Stage 1)
      - Chute           (1x): 'RC.stack' (Stage 0 — NEVER staged on Mun)
    Derives stage floors dynamically from live `part.stage` so post-decouple renumbering can
    never touch Ascent or Stage 0 `RC.stack`.
    """
    v = craft.vessel
    craft.set_control_from_root()
    v.control.throttle = 0.0

    vultures = [e for e in v.parts.engines if e.part.name == "cryoengine-vulture-1"]
    descent_terriers = [
        e
        for e in v.parts.engines
        if e.part.name == "liquidEngine3.v2" and e.part.parent is not None and e.part.parent.name == "EnginePlate2"
    ]
    ascent_terriers = [
        e
        for e in v.parts.engines
        if e.part.name == "liquidEngine3.v2" and e.part.parent is not None and e.part.parent.name == "EnginePlate1p5"
    ]

    if role == "s2":
        for eng in (*descent_terriers, *ascent_terriers):
            if eng.active:
                eng.active = False
        craft.activate_engines(part_name="cryoengine-vulture-1")
        active_n = sum(1 for e in vultures if e.active)
        if active_n < 1:
            craft.abort("Kronos 1 S2 Vulture engine failed to arm.")
        return active_n

    if role == "descent":
        for eng in (*vultures, *ascent_terriers):
            if eng.active:
                eng.active = False
        if not descent_terriers:
            craft.abort("No Descent Stage Terriers (parent=EnginePlate2) found on Phoebe 3.")

        # Once Kronos S2 is detached, sync current_stage to live Descent stage strictly above
        # Ascent (EnginePlate1p5 + Ascent Terrier) and RC.stack so KER reads Descent dV cleanly.
        ascent_plates = v.parts.with_name("EnginePlate1p5")
        chutes = v.parts.with_name("RC.stack")
        ascent_floor = max(
            [p.stage for p in ascent_plates]
            + [e.part.stage for e in ascent_terriers]
            + [p.stage for p in chutes]
            + [0]
        )
        if not v.parts.with_name("service-tank-375"):
            descent_stage = max(e.part.stage for e in descent_terriers)
            if descent_stage > ascent_floor:
                while v.control.current_stage > descent_stage:
                    craft.stage_next(settle_s=0.3)

        newly = 0
        for eng in descent_terriers:
            if not eng.active:
                eng.active = True
                newly += 1
        for eng in ascent_terriers:
            if eng.active:
                eng.active = False
        active_n = sum(1 for e in descent_terriers if e.active)
        if active_n < 2:
            craft.abort(f"Expected 2 active Descent Terriers (parent=EnginePlate2), got {active_n}.")
        if newly:
            log.info("Armed %d Descent Stage Terrier(s) (Ascent Terrier safed).", active_n)
        return active_n

    if role == "ascent":
        if v.parts.with_name("Rockomax8BW"):
            craft.abort("Descent Stage (Rockomax8BW) still attached — decouple EnginePlate1p5 before arming Ascent.")
        # Rule 4: never stage on detached solo Ascent Stage (protects Stage 0 RC.stack from firing).
        craft.activate_engines()
        active_n = sum(1 for e in v.parts.engines if e.active and e.has_fuel)
        if active_n < 1:
            craft.abort("Phoebe 3 Ascent Stage Terrier failed to arm (or has no fuel).")
        return active_n

    craft.abort(f"Unknown stage role '{role}'.")
    return 0


def _guarded_pe_burn(
    ctx,
    craft,
    target_pe_km: float,
    *,
    at: str,
    lead_time: float,
    max_dv_ms: float,
    max_wait_s: float,
    label: str,
) -> None:
    """Plan, guard (node exists, dV <= budget, UT <= max_wait), and execute a MechJeb OperationPeriapsis burn."""
    clear_nodes(ctx)
    try:
        change_periapsis(ctx, target_pe_km, time_ref=at, lead_time=lead_time, execute=False, wait_comms=True)
    except RuntimeError as exc:
        clear_nodes(ctx)
        craft.abort(f"{label} node planning failed: {exc}")

    nodes = craft.vessel.control.nodes
    if not nodes:
        craft.abort(f"{label} did not create a maneuver node.")

    node = nodes[0]
    dv = float(node.delta_v)
    wait_s = float(node.ut - ctx.sc.ut)
    if dv > max_dv_ms:
        clear_nodes(ctx)
        craft.abort(f"{label} node dV {dv:.1f} m/s exceeds guard {max_dv_ms:.0f} m/s.")
    if wait_s < -5.0 or wait_s > max_wait_s:
        clear_nodes(ctx)
        craft.abort(f"{label} node wait {wait_s:.1f} s outside guard [0, {max_wait_s:.0f} s].")

    log.info("%s: planned dV=%.1f m/s in T-%.0f s (target Pe %.1f km).", label, dv, max(0.0, wait_s), target_pe_km)
    res = execute_next_node(ctx, wait_comms=True)
    clear_nodes(ctx)
    if not isinstance(res, Ok):
        craft.abort(f"{label} execution failed: {res}")


def _pick_hop_target(
    ctx,
    body,
    lat0: float,
    lon0: float,
    dist_km: float,
    *,
    max_slope_deg: float = 5.0,
    relief_ring_deg: float = 1.5,
) -> tuple[float, float, float, float, float, str, bool]:
    """Scan 16 azimuth bearings at exact great-circle `dist_km` and return the flattest sunlit Mun site."""
    radius_m = float(body.equatorial_radius)
    delta = (dist_km * 1000.0) / radius_m
    phi1 = math.radians(lat0)
    lam1 = math.radians(lon0)
    h0 = float(body.surface_height(lat0, lon0))

    srf = body.reference_frame
    sp = ctx.sc.bodies["Sun"].position(srf)
    s_lat_r = math.radians(float(body.latitude_at_position(sp, srf)))
    s_lon = float(body.longitude_at_position(sp, srf))

    best_key: tuple[bool, bool, float] | None = None
    best_data: tuple[float, float, float, float, float, float, str, bool, float, float] | None = None

    for i in range(16):
        az_deg = i * 22.5
        th = math.radians(az_deg)
        sin_phi2 = math.sin(phi1) * math.cos(delta) + math.cos(phi1) * math.sin(delta) * math.cos(th)
        phi2 = math.asin(max(-1.0, min(1.0, sin_phi2)))
        lam2 = lam1 + math.atan2(
            math.sin(th) * math.sin(delta) * math.cos(phi1),
            math.cos(delta) - math.sin(phi1) * math.sin(phi2),
        )
        lat = math.degrees(phi2)
        lon = ((math.degrees(lam2) + 180.0) % 360.0) - 180.0
        if abs(lat) > 70.0:
            continue

        cos_z = math.sin(phi2) * math.sin(s_lat_r) + math.cos(phi2) * math.cos(s_lat_r) * math.cos(
            math.radians(lon - s_lon)
        )
        zenith_deg = math.degrees(math.acos(max(-1.0, min(1.0, cos_z))))
        sunlit = zenith_deg <= 75.0

        max_slope = max(
            site_slope_deg(body, lat, lon),
            site_slope_deg(body, lat + 0.1, lon),
            site_slope_deg(body, lat - 0.1, lon),
            site_slope_deg(body, lat, lon + 0.1),
            site_slope_deg(body, lat, lon - 0.1),
        )
        relief_m = site_relief_m(body, lat, lon, ring_deg=relief_ring_deg)

        h_dest = float(body.surface_height(lat, lon))
        h_ref = max(h0, h_dest)
        peak_rise_m = 0.0
        for k in range(1, 9):
            d_k = delta * (k / 9.0)
            sin_pk = math.sin(phi1) * math.cos(d_k) + math.cos(phi1) * math.sin(d_k) * math.cos(th)
            phi_k = math.asin(max(-1.0, min(1.0, sin_pk)))
            lam_k = lam1 + math.atan2(
                math.sin(th) * math.sin(d_k) * math.cos(phi1),
                math.cos(d_k) - math.sin(phi1) * math.sin(phi_k),
            )
            rise_k = float(
                body.surface_height(math.degrees(phi_k), ((math.degrees(lam_k) + 180.0) % 360.0) - 180.0)
            ) - h_ref
            if rise_k > peak_rise_m:
                peak_rise_m = rise_k

        score = max_slope + 0.002 * relief_m + (peak_rise_m / 400.0)
        key = (not sunlit, max_slope > max_slope_deg, score)

        if best_key is None or key < best_key:
            dh_m = h_dest - h0
            biome = str(body.biome_at(lat, lon))
            best_key = key
            best_data = (lat, lon, max_slope, relief_m, peak_rise_m, dh_m, biome, sunlit, az_deg, zenith_deg)

    if best_data is None:
        raise RuntimeError(f"No valid hop target found at {dist_km:.1f} km from (lat={lat0:+.2f}, lon={lon0:+.2f}).")

    lat, lon, max_slope, relief_m, peak_rise_m, dh_m, biome, sunlit, az_deg, zenith_deg = best_data
    log.info(
        "Hop target (%.1f km @ az %.1f deg): '%s' (lat=%+.3f, lon=%+.3f) | dH %+.0f m | slope %.1f deg | "
        "relief +%.0f m | peak +%.0f m | %s (zenith %.1f deg).",
        dist_km,
        az_deg,
        biome,
        lat,
        lon,
        dh_m,
        max_slope,
        relief_m,
        peak_rise_m,
        "sunlit" if sunlit else "night",
        zenith_deg,
    )
    return lat, lon, max_slope, relief_m, dh_m, biome, sunlit


with Mission("Phoebe 3 FT-2") as mission:
    # 6-stage layout (bottom -> top, matching frozen VAB/Phoebe 3 FT-2.craft):
    #   5: s1      (Manatee + 4x launch clamps)
    #   4: s2      (EnginePlate3 + Vulture — LKO + Mun TMI + 45 km capture)
    #   3: sep     (EnginePlate2 — manual operator decouple in stable 45 km Mun orbit)
    #   2: descent (2x Terrier on EnginePlate2 — 2,029 m/s Vac, 3.32 Mun TWR)
    #   1: ascent  (EnginePlate1p5 + 1x Terrier — 1,835 m/s Vac, 4.68 Mun TWR)
    #   0: chute   (RC.stack — NEVER tripped during Mun ascent)
    craft = mission.craft(stages=["s1", "s2", "sep", "descent", "ascent", "chute"])
    ctx = mission.ctx
    assert ctx is not None

    def _ascent_stage_dv_ms() -> float:
        """Return Ascent stage vacuum delta-v (m/s) via KER using live Ascent Terrier part.stage."""
        v = craft.vessel
        ascent_stages = {
            e.part.stage
            for e in v.parts.engines
            if e.part.name == "liquidEngine3.v2"
            and e.part.parent is not None
            and e.part.parent.name == "EnginePlate1p5"
        }
        if not ascent_stages:
            ascent_stages = {p.stage for p in v.parts.with_name("EnginePlate1p5")}
        try:
            ker = getattr(ctx.conn, "kerbal_engineer_redux", None)
            if ker is not None and ker.available:
                stages = list(ker.stages(v))
                for s in stages:
                    if s.number in ascent_stages and float(s.delta_v) > 0.0:
                        return float(s.delta_v)
                for s in stages:
                    if s.number in ascent_stages:
                        return max(0.0, float(s.delta_v))
        except Exception as exc:
            log.warning("KER Ascent stage query failed: %s", exc)
        return max(0.0, craft.remaining_dv_ms - craft.stage_dv_ms)

    def _run_hop(
        hop_idx: int,
        dist_km: float,
        *,
        photo_label: str,
        preselected_target: tuple[float, float, str] | None = None,
    ) -> None:
        craft.require_vessel(part_name="mk1-3pod", max_crew=0)
        if craft.body_name != "Mun":
            craft.abort(f"Expected Mun surface for Hop #{hop_idx}, currently at {craft.body_name}.")
        if craft.vessel.situation.name != "landed":
            craft.abort(f"Expected landed state before Hop #{hop_idx}, currently '{craft.vessel.situation.name}'.")

        _arm_phoebe_stage(craft, "descent")
        body = craft.vessel.orbit.body
        srf = body.reference_frame
        fl_before = craft.vessel.flight(srf)
        lat0, lon0 = float(fl_before.latitude), float(fl_before.longitude)
        dv_before = craft.stage_dv_ms

        if preselected_target is not None:
            tlat, tlon, target_biome = preselected_target
        else:
            tlat, tlon, _, _, _, target_biome, _ = _pick_hop_target(ctx, body, lat0, lon0, dist_km)

        ideal_dv = minimum_energy_hop_dv(
            float(body.equatorial_radius), float(body.gravitational_parameter), dist_km * 1000.0
        )

        res = craft.hop_to(tlat, tlon, touchdown_speed=0.6, clearance_m=60.0)
        if not isinstance(res, Ok):
            craft.abort(f"Hop #{hop_idx} ({dist_km:.0f} km -> '{target_biome}') failed: {res}")

        fl_after = craft.vessel.flight(srf)
        lat_land, lon_land = float(fl_after.latitude), float(fl_after.longitude)
        r_land = body.surface_position(lat_land, lon_land, srf)
        r_tgt = body.surface_position(tlat, tlon, srf)
        n_land = math.sqrt(sum(c * c for c in r_land))
        n_tgt = math.sqrt(sum(c * c for c in r_tgt))
        cos_ang = max(-1.0, min(1.0, sum(a * b for a, b in zip(r_land, r_tgt)) / max(1.0, n_land * n_tgt)))
        miss_m = float(body.equatorial_radius) * math.acos(cos_ang)

        dv_after = craft.stage_dv_ms
        dv_spent = max(0.0, dv_before - dv_after)
        eff_ratio = dv_spent / ideal_dv if ideal_dv > 0.0 else 0.0
        settle_spd = float(fl_after.speed)
        pitch_deg = float(craft.vessel.flight(craft.vessel.surface_reference_frame).pitch)

        log.info(
            "Hop #%d (%.0f km) COMPLETE -> '%s' | dV spent %.0f m/s vs ideal %.0f m/s (%.2fx) | "
            "miss %.1f m | spd %.2f m/s | pitch %.1f deg | rem dV %.0f m/s.",
            hop_idx,
            dist_km,
            craft.vessel.biome,
            dv_spent,
            ideal_dv,
            eff_ratio,
            miss_m,
            settle_spd,
            pitch_deg,
            dv_after,
        )
        craft.screenshot(photo_label)

    if mission.step("launch_lko"):
        craft.require_vessel(part_name="mk1-3pod", max_crew=0)
        if craft.vessel.situation.name == "pre_launch":
            if craft.vessel.parts.root.name != "mk1-3pod":
                craft.abort(
                    f"Root part is '{craft.vessel.parts.root.name}', not 'mk1-3pod' — re-root Phoebe 3 FT-2 in VAB."
                )
            if not craft.vessel.parts.with_name("probeCoreOcto2.v2"):
                craft.abort("Missing 'probeCoreOcto2.v2' probe core for uncrewed Phoebe 3 FT-2 flight.")
            if len(craft.vessel.parts.antennas) < 3:
                log.warning(
                    "Only %d antenna(s) detected on launch stack — verify Communotron 16-S is mounted on Phoebe 3.",
                    len(craft.vessel.parts.antennas),
                )
            rcs_5way = len(craft.vessel.parts.with_name("rcsblock-aero-5way-1"))
            if rcs_5way < 4:
                log.warning(
                    "Only %d rcsblock-aero-5way-1 thrusters detected (expected 4 for Ascent Stage RCS test).",
                    rcs_5way,
                )

        craft.set_control_from_root()
        vultures = craft.vessel.parts.with_name("cryoengine-vulture-1")
        stop_stage = vultures[0].stage if vultures else craft.stage_number("s2")
        log.info("Dynamic Kronos 1 S2 autostage stop derived from Vulture: Stage %s.", stop_stage)

        res = craft.launch_to_orbit(
            alt_km=LKO_ALT_KM,
            inc_deg=0.0,
            stop_at=stop_stage,
            fairing_alt_km=55.0,
            les_alt_km=None,
            deploy_panels=False,
            deploy_antennas=False,
            open_bays=False,
            countdown_s=10,
            hold_down_s=2,
        )
        if not isinstance(res, Ok):
            craft.abort(f"Launch to 100 km LKO failed: {res}")

        if not mission.dry_run:
            craft.deploy_payload(open_bays=False)
            craft.screenshot("ft2_lko")
            log.info(
                "Circular 100 km LKO achieved on Kronos 1 S2 (%.0f m/s remaining).",
                craft.stage_dv_ms,
            )

    if mission.step("mun_transfer_and_capture"):
        craft.require_vessel(part_name="mk1-3pod", max_crew=0)
        craft.deploy_payload(open_bays=False)
        if craft.vessel.parts.with_name("cryoengine-vulture-1"):
            _arm_phoebe_stage(craft, "s2")
        else:
            craft.set_control_from_root()

        if craft.body_name == "Kerbin":
            nxt = craft.vessel.orbit.next_orbit
            if nxt is None or nxt.body.name != "Mun":
                res = craft.transfer_to("Mun", plan_capture=False, avoid_obstruction=True)
                if not isinstance(res, Ok):
                    craft.abort(f"Mun transfer burn failed: {res}")
                time.sleep(0.3)

            nxt = craft.vessel.orbit.next_orbit
            need_corr = nxt is None or nxt.body.name != "Mun"
            if not need_corr and nxt is not None:
                pred_pe = nxt.periapsis_altitude / 1000.0
                log.info("Predicted Mun Pe = %.1f km (target %.0f km).", pred_pe, MUN_ORBIT_ALT_KM)
                need_corr = pred_pe < 25.0 or pred_pe > 90.0

            if need_corr:
                ctx.sc.target_body = ctx.sc.bodies["Mun"]
                time.sleep(0.2)
                clear_nodes(ctx)
                try:
                    course_correction(ctx, final_pe_km=MUN_ORBIT_ALT_KM, execute=False, wait_comms=True)
                except RuntimeError as exc:
                    clear_nodes(ctx)
                    if nxt is None or nxt.body.name != "Mun":
                        craft.abort(f"Mun course correction planning failed with no SOI intercept: {exc}")
                    log.warning("Mid-course correction skipped (%s); Mun SOI Pe guard will tune Pe.", exc)
                else:
                    nodes = craft.vessel.control.nodes
                    if not nodes:
                        craft.abort("Mun course correction created no maneuver node.")
                    dv = float(nodes[0].delta_v)
                    wait_s = float(nodes[0].ut - ctx.sc.ut)
                    if dv > 180.0 or wait_s < -5.0 or wait_s > 28800.0:
                        clear_nodes(ctx)
                        craft.abort(
                            f"Mun course correction node out of guard bounds (dV={dv:.1f} m/s, T-{wait_s:.0f} s)."
                        )
                    res = execute_next_node(ctx, wait_comms=True)
                    clear_nodes(ctx)
                    if not isinstance(res, Ok):
                        craft.abort(f"Mun course correction execution failed: {res}")

            nxt = craft.vessel.orbit.next_orbit
            if nxt is None or nxt.body.name != "Mun":
                craft.abort("No Mun SOI encounter established after transfer and course correction.")
            craft.warp_to_soi("Mun", lead_s=30.0)

        if craft.body_name != "Mun":
            craft.abort(f"Expected Mun SOI for capture, currently at {craft.body_name}.")

        o = craft.vessel.orbit
        pe_km = o.periapsis_altitude / 1000.0
        if o.eccentricity >= 1.0 and (pe_km < 25.0 or pe_km > 80.0):
            _guarded_pe_burn(
                ctx,
                craft,
                MUN_ORBIT_ALT_KM,
                at="x_from_now",
                lead_time=60.0,
                max_dv_ms=150.0,
                max_wait_s=300.0,
                label="Mun SOI Pe guard",
            )

        o = craft.vessel.orbit
        if o.eccentricity >= 1.0 or o.apoapsis_altitude / 1000.0 > MUN_ORBIT_ALT_KM + 12.0:
            clear_nodes(ctx)
            try:
                circularize(ctx, time_ref="periapsis", execute=False, wait_comms=True)
            except RuntimeError as exc:
                clear_nodes(ctx)
                craft.abort(f"Mun 45 km circularization planning failed: {exc}")
            nodes = craft.vessel.control.nodes
            if not nodes:
                craft.abort("Mun circularization created no maneuver node.")
            dv = float(nodes[0].delta_v)
            wait_s = float(nodes[0].ut - ctx.sc.ut)
            if dv > 600.0 or wait_s < -5.0 or wait_s > 36000.0:
                clear_nodes(ctx)
                craft.abort(f"Mun capture node out of guard bounds (dV={dv:.1f} m/s, T-{wait_s:.0f} s).")
            res = execute_next_node(ctx, wait_comms=True)
            clear_nodes(ctx)
            if not isinstance(res, Ok):
                craft.abort(f"Mun 45 km capture burn failed: {res}")

        o = craft.vessel.orbit
        log.info(
            "Mun orbit achieved on Kronos 1 S2: %.1f x %.1f km (inc %.1f deg) | S2 rem dV %.0f m/s.",
            o.apoapsis_altitude / 1000.0,
            o.periapsis_altitude / 1000.0,
            math.degrees(o.inclination),
            craft.stage_dv_ms,
        )

    if mission.step("s2_manual_sep_handoff"):
        craft.require_vessel(part_name="mk1-3pod", max_crew=0)
        if craft.body_name != "Mun":
            craft.abort(f"Expected Mun orbit for Kronos S2 separation, currently at {craft.body_name}.")

        if craft.vessel.parts.with_name("service-tank-375"):
            o = craft.vessel.orbit
            pe_km = o.periapsis_altitude / 1000.0
            if pe_km < 10.0:
                craft.abort(
                    f"Rule 4 violation: cannot perform manual Kronos S2 separation with Pe={pe_km:.1f} km "
                    "(require stable Mun orbit >= 10 km)."
                )
            craft.set_control_from_root()
            for eng in craft.vessel.parts.engines:
                if eng.part.name == "cryoengine-vulture-1" and eng.active:
                    eng.active = False

        # Re-validating loop (Rule 10): never fall through until active vessel is solo Phoebe 3 FT-2.
        while (
            not craft.vessel.parts.with_name("mk1-3pod")
            or craft.vessel.parts.with_name("service-tank-375")
        ):
            mission.disarm_all()
            clear_nodes(ctx)
            set_smart_ass(ctx, "off")
            v = craft.vessel
            v.control.throttle = 0.0
            v.control.sas = True
            try:
                v.control.sas_mode = ctx.sc.SASMode.stability_assist
            except Exception:
                pass
            if not v.parts.with_name("mk1-3pod"):
                prompt = (
                    f"Active vessel is '{v.name}' (missing mk1-3pod). Switch focus back to solo Phoebe 3 FT-2 "
                    "in stable 45 km Mun orbit, then press Continue."
                )
            else:
                o = v.orbit
                prompt = (
                    f"Stable {o.apoapsis_altitude / 1000.0:.1f} x {o.periapsis_altitude / 1000.0:.1f} km Mun orbit "
                    "ready for manual Kronos S2 separation: "
                    "(1) Right-click EnginePlate2 -> Decouple, "
                    "(2) Optionally switch to Kronos S2 to deorbit/impact Mun for Artemis 2 BG seismic science, "
                    "(3) Switch focus back to Phoebe 3 FT-2 and press Continue."
                )
            mission.wait_for_player(prompt)

        # Unconditional post-sep arming (Rule 4 — outside carrier-presence guard).
        craft.require_vessel(part_name="mk1-3pod", max_crew=0)
        if craft.body_name != "Mun":
            craft.abort(f"Expected Mun orbit after S2 separation, currently at {craft.body_name}.")
        _arm_phoebe_stage(craft, "descent")

        clear_nodes(ctx)
        set_smart_ass(ctx, "off")
        craft.vessel.control.sas = True
        craft.screenshot("ft2_s2_sep")
        o = craft.vessel.orbit
        log.info(
            "Phoebe 3 FT-2 solo in %.1f x %.1f km Mun orbit | Descent KER dV %.0f m/s | Ascent KER dV %.0f m/s.",
            o.apoapsis_altitude / 1000.0,
            o.periapsis_altitude / 1000.0,
            craft.stage_dv_ms,
            _ascent_stage_dv_ms(),
        )

    if mission.step("initial_landing"):
        craft.require_vessel(part_name="mk1-3pod", max_crew=0)
        if craft.body_name != "Mun":
            craft.abort(f"Expected Mun SOI for initial landing, currently at {craft.body_name}.")
        if craft.vessel.parts.with_name("service-tank-375"):
            craft.abort("Kronos 1 S2 is still attached — run step 's2_manual_sep_handoff' before landing.")

        _arm_phoebe_stage(craft, "descent")
        if craft.vessel.situation.name != "landed":
            try:
                lat0, lon0 = pick_flat_site(ctx, daylight="require", max_slope_deg=4.0, max_lat=10.0)
            except RuntimeError as exc:
                log.warning("Strict sunlit site search failed (%s) — falling back to daylight='prefer'.", exc)
                lat0, lon0 = pick_flat_site(ctx, daylight="prefer", max_slope_deg=4.0, max_lat=10.0)

            res = craft.land(lat=lat0, lon=lon0, touchdown_speed=0.5)
            if not isinstance(res, Ok):
                craft.abort(f"Initial Mun landing failed: {res}")

        fl = craft.vessel.flight(craft.vessel.orbit.body.reference_frame)
        pitch_deg = float(craft.vessel.flight(craft.vessel.surface_reference_frame).pitch)
        log.info(
            "Initial Mun touchdown confirmed: '%s' (lat=%+.3f, lon=%+.3f, alt=%.0f m) | pitch %.1f deg | "
            "Descent KER dV %.0f m/s | Ascent KER dV %.0f m/s.",
            craft.vessel.biome,
            fl.latitude,
            fl.longitude,
            fl.mean_altitude,
            pitch_deg,
            craft.stage_dv_ms,
            _ascent_stage_dv_ms(),
        )
        craft.screenshot("ft2_touchdown_0")

    if mission.step("hop_1_10km"):
        _run_hop(1, 10.0, photo_label="ft2_hop_1_10km")

    if mission.step("hop_2_25km"):
        _run_hop(2, 25.0, photo_label="ft2_hop_2_25km")

    if mission.step("hop_3_25km"):
        craft.require_vessel(part_name="mk1-3pod", max_crew=0)
        if craft.body_name != "Mun":
            craft.abort(f"Expected Mun surface for Hop #3, currently at {craft.body_name}.")
        if craft.vessel.situation.name != "landed":
            craft.abort(f"Expected landed state before Hop #3, currently '{craft.vessel.situation.name}'.")

        _arm_phoebe_stage(craft, "descent")
        body = craft.vessel.orbit.body
        fl_now = craft.vessel.flight(body.reference_frame)
        lat0, lon0 = float(fl_now.latitude), float(fl_now.longitude)

        tlat, tlon, _, _, _, target_biome, _ = _pick_hop_target(ctx, body, lat0, lon0, HOP_3_DIST_KM)
        ideal_25_dv = minimum_energy_hop_dv(
            float(body.equatorial_radius), float(body.gravitational_parameter), HOP_3_DIST_KM * 1000.0
        )
        req_dv = 1.40 * ideal_25_dv + 40.0

        descent_dv = craft.stage_dv_ms
        ascent_dv = _ascent_stage_dv_ms()
        ascent_spare = ascent_dv - MUN_ASCENT_FLOOR_DV_MS
        log.info(
            "Hop #3 (%.0f km -> '%s') budget: Descent %.0f m/s vs req %.0f m/s (ideal %.0f m/s) | "
            "Ascent %.0f m/s (spare %.0f m/s above %.0f m/s Mun floor).",
            HOP_3_DIST_KM,
            target_biome,
            descent_dv,
            req_dv,
            ideal_25_dv,
            ascent_dv,
            ascent_spare,
            MUN_ASCENT_FLOOR_DV_MS,
        )

        # Dynamic Ascent-to-Descent LFO cross-transfer guard (conditional checkpoint).
        if descent_dv < req_dv and ascent_spare >= ASCENT_TRANSFER_MIN_SPARE_MS:
            mission.disarm_all()
            clear_nodes(ctx)
            set_smart_ass(ctx, "off")
            craft.vessel.control.throttle = 0.0
            craft.vessel.control.sas = True
            mission.wait_for_player(
                f"Hop #3 ({HOP_3_DIST_KM:.0f} km -> '{target_biome}') fuel cross-transfer checkpoint: "
                f"Descent dV = {descent_dv:.0f} m/s (need {req_dv:.0f} m/s) | "
                f"Ascent dV = {ascent_dv:.0f} m/s ({ascent_spare:.0f} m/s spare above {MUN_ASCENT_FLOOR_DV_MS:.0f} m/s floor). "
                "Alt+Right-Click Ascent FL-TX440 -> Descent X200-8 to transfer ~135 LF / 165 Ox "
                "(keep Ascent >= 1,000 m/s), or leave as-is to auto-scale/skip. Press Continue when ready."
            )
            craft.require_vessel(part_name="mk1-3pod", max_crew=0)
            _arm_phoebe_stage(craft, "descent")
            time.sleep(0.5)

            # Re-validate Ascent floor so operator cannot accidentally drain Ascent below Mun orbit safety margin.
            while _ascent_stage_dv_ms() < MUN_ASCENT_FLOOR_DV_MS:
                cur_asc = _ascent_stage_dv_ms()
                mission.wait_for_player(
                    f"Ascent Stage KER dV ({cur_asc:.0f} m/s) is below the {MUN_ASCENT_FLOOR_DV_MS:.0f} m/s Mun floor. "
                    "Transfer LFO back from Descent X200-8 -> Ascent FL-TX440 until Ascent >= 950 m/s, then press Continue."
                )
                craft.require_vessel(part_name="mk1-3pod", max_crew=0)
                _arm_phoebe_stage(craft, "descent")
                time.sleep(0.5)

            descent_dv = craft.stage_dv_ms
            ascent_dv = _ascent_stage_dv_ms()
            log.info(
                "Post-transfer budget: Descent KER dV %.0f m/s | Ascent KER dV %.0f m/s.",
                descent_dv,
                ascent_dv,
            )

        if descent_dv < HOP_3_MIN_SAFE_DV_MS:
            log.warning(
                "Hop #3 skipped: Descent KER dV %.0f m/s < %.0f m/s safe floor — proceeding to ascent_stage_qual.",
                descent_dv,
                HOP_3_MIN_SAFE_DV_MS,
            )
        elif descent_dv < req_dv:
            log.warning(
                "Descent KER dV %.0f m/s < %.0f m/s — auto-scaling Hop #3 from %.0f km down to %.0f km.",
                descent_dv,
                req_dv,
                HOP_3_DIST_KM,
                HOP_3_SCALED_DIST_KM,
            )
            _run_hop(3, HOP_3_SCALED_DIST_KM, photo_label="ft2_hop_3_15km")
        else:
            _run_hop(
                3,
                HOP_3_DIST_KM,
                photo_label="ft2_hop_3_25km",
                preselected_target=(tlat, tlon, target_biome),
            )

    if mission.step("ascent_stage_qual"):
        craft.require_vessel(part_name="mk1-3pod", max_crew=0)
        if craft.body_name != "Mun":
            craft.abort(f"Expected Mun SOI for Ascent Stage qualification, currently at {craft.body_name}.")

        # Verify live CommNet strictly BEFORE any Fire-in-the-Hole separation.
        ctx.wait_for_comms()
        craft.set_control_from_root()

        v = craft.vessel
        needs_sep = bool(v.parts.with_name("Rockomax8BW"))
        if needs_sep:
            ascent_plates = v.parts.with_name("EnginePlate1p5")
            if not ascent_plates:
                craft.abort("Descent Stage (Rockomax8BW) present but EnginePlate1p5 missing — cannot stage liftoff.")
            ascent_terriers = [
                e
                for e in v.parts.engines
                if e.part.name == "liquidEngine3.v2"
                and e.part.parent is not None
                and e.part.parent.name == "EnginePlate1p5"
            ]
            if not ascent_terriers:
                craft.abort("No Ascent Stage Terrier (parent=EnginePlate1p5) found on Phoebe 3.")

            ascent_stage = ascent_plates[0].stage
            if any(e.part.stage != ascent_stage for e in ascent_terriers):
                craft.abort(
                    f"Ascent staging mismatch: EnginePlate1p5 at Stage {ascent_stage}, "
                    f"Ascent Terrier at Stage {[e.part.stage for e in ascent_terriers]} (must share one stage)."
                )

            chute_stages = [p.stage for p in v.parts.with_name("RC.stack")]
            if any(cs >= ascent_stage for cs in chute_stages):
                craft.abort(
                    f"RC.stack chute stage(s) {chute_stages} must be strictly below Ascent Stage {ascent_stage} "
                    "so Fire-in-the-Hole liftoff cannot trigger chute deployment."
                )

            # Shut down Descent Terriers so simultaneous throttle=0.7 + stage only fires Ascent Terrier.
            v.control.throttle = 0.0
            for eng in v.parts.engines:
                if (
                    eng.part.name == "liquidEngine3.v2"
                    and eng.part.parent is not None
                    and eng.part.parent.name == "EnginePlate2"
                    and eng.active
                ):
                    eng.active = False

            # Dynamically sync current_stage to strictly one above live Ascent Stage (never touching RC.stack).
            target_pre_stage = ascent_stage + 1
            while v.control.current_stage > target_pre_stage:
                craft.stage_next(settle_s=0.3)
            if v.control.current_stage != target_pre_stage:
                craft.abort(
                    f"Expected current_stage == {target_pre_stage} (one above live Ascent Stage {ascent_stage}) "
                    f"before Fire-in-the-Hole liftoff, got Stage {v.control.current_stage}."
                )
            log.info(
                "Fire-in-the-Hole Ascent armed: Stage %d -> Stage %d (RC.stack safe at %s | Ascent KER dV %.0f m/s).",
                v.control.current_stage,
                ascent_stage,
                chute_stages,
                _ascent_stage_dv_ms(),
            )
        else:
            # Unconditional post-sep arming on --from resume (Rule 4: never stage solo Ascent Stage).
            _arm_phoebe_stage(craft, "ascent")
            log.info("Phoebe 3 Ascent Stage already detached and armed (KER dV %.0f m/s).", craft.stage_dv_ms)

        if craft.vessel.situation.name == "landed" or craft.vessel.orbit.periapsis_altitude / 1000.0 < 12.0:
            res = craft.liftoff_to_orbit(
                alt_km=ASCENT_ORBIT_ALT_KM,
                heading_deg=90.0,
                stage_on_liftoff=needs_sep,
            )
            if not isinstance(res, Ok):
                craft.abort(f"Phoebe 3 Ascent Stage liftoff to {ASCENT_ORBIT_ALT_KM:.0f} km Mun orbit failed: {res}")

        # Unconditional post-liftoff validation & arming (outside any carrier/descent-stage guard).
        craft.require_vessel(part_name="mk1-3pod", max_crew=0)
        if craft.vessel.parts.with_name("Rockomax8BW"):
            craft.abort("Descent Stage (Rockomax8BW) is still attached after Ascent liftoff.")
        _arm_phoebe_stage(craft, "ascent")

        o = craft.vessel.orbit
        log.info(
            "Phoebe 3 Ascent Stage in %.1f x %.1f km Mun orbit (inc %.1f deg) | Ascent KER dV %.0f m/s.",
            o.apoapsis_altitude / 1000.0,
            o.periapsis_altitude / 1000.0,
            math.degrees(o.inclination),
            craft.stage_dv_ms,
        )
        craft.screenshot("ft2_ascent_orbit")

        # 2-axis 4x rcsblock-aero-5way-1 RCS translation test (1.5 s @ 50% forward + 1.5 s @ 50% right).
        ctx.wait_for_comms()
        v = craft.vessel
        rcs_5way_n = len(v.parts.with_name("rcsblock-aero-5way-1"))
        set_smart_ass(ctx, "prograde")
        time.sleep(4.0)
        set_smart_ass(ctx, "off")
        v.control.sas = True
        time.sleep(0.2)
        try:
            v.control.sas_mode = ctx.sc.SASMode.stability_assist
        except Exception:
            pass
        time.sleep(0.8)

        orb_ref = v.orbit.body.non_rotating_reference_frame
        mu = float(v.orbit.body.gravitational_parameter)
        mp_start = float(v.resources.amount("MonoPropellant"))
        rcs_results: dict[str, tuple[float, float, float]] = {}
        for axis in ("forward", "right"):
            mp_before = float(v.resources.amount("MonoPropellant"))
            ut_before = float(ctx.sc.ut)
            pos_before = v.position(orb_ref)
            vel_before = v.velocity(orb_ref)
            att_before = v.direction(orb_ref)
            axis_vec = (
                att_before
                if axis == "forward"
                else ctx.sc.transform_direction((1.0, 0.0, 0.0), v.reference_frame, orb_ref)
            )
            axis_norm = math.sqrt(sum(c * c for c in axis_vec))
            u_axis = tuple(c / max(1e-9, axis_norm) for c in axis_vec)

            v.control.rcs = True
            try:
                if axis == "forward":
                    v.control.forward = 0.5
                else:
                    v.control.right = 0.5
                time.sleep(1.5)
            finally:
                v.control.forward = 0.0
                v.control.right = 0.0
                v.control.rcs = False

            time.sleep(0.5)
            ut_after = float(ctx.sc.ut)
            pos_after = v.position(orb_ref)
            vel_after = v.velocity(orb_ref)
            att_after = v.direction(orb_ref)
            mp_after = float(v.resources.amount("MonoPropellant"))

            # Subtract exact two-point average orbital gravity impulse so lateral dV is immune to vessel roll.
            dt_ut = max(0.0, ut_after - ut_before)
            r0 = math.sqrt(sum(c * c for c in pos_before))
            r1 = math.sqrt(sum(c * c for c in pos_after))
            g0 = tuple(-mu * c / max(1.0, r0 * r0 * r0) for c in pos_before)
            g1 = tuple(-mu * c / max(1.0, r1 * r1 * r1) for c in pos_after)
            dv_nongrav = tuple(
                (vb - va) - 0.5 * (ga + gb) * dt_ut for va, vb, ga, gb in zip(vel_before, vel_after, g0, g1)
            )
            dv_axis = sum(d * u for d, u in zip(dv_nongrav, u_axis))
            cos_att = max(-1.0, min(1.0, sum(a * b for a, b in zip(att_before, att_after))))
            rcs_results[axis] = (dv_axis, math.degrees(math.acos(cos_att)), max(0.0, mp_before - mp_after))

        mp_end = float(v.resources.amount("MonoPropellant"))
        dv_fwd, drift_fwd_deg, mp_fwd = rcs_results["forward"]
        dv_right, drift_right_deg, mp_right = rcs_results["right"]

        log.info(
            "Ascent 2-axis RCS test (%dx rcsblock-aero-5way-1, 1.5 s @ 50%% each): "
            "axial (fwd) dV %+.2f m/s (drift %.2f deg, MP %.2f) | "
            "lateral (right) dV %+.2f m/s (drift %.2f deg, MP %.2f) | "
            "MP %.2f -> %.2f (total %.2f).",
            rcs_5way_n,
            dv_fwd,
            drift_fwd_deg,
            mp_fwd,
            dv_right,
            drift_right_deg,
            mp_right,
            mp_start,
            mp_end,
            max(0.0, mp_start - mp_end),
        )
        if dv_fwd <= 0.05 or dv_right <= 0.05:
            log.warning(
                "Low RCS translation authority detected (fwd %+.2f m/s, right %+.2f m/s) — inspect thruster placement.",
                dv_fwd,
                dv_right,
            )

        # Zero-debris Mun impact disposal of empty uncrewed Phoebe 3 Ascent Stage (strict max_crew=0 guard).
        craft.require_vessel(part_name="mk1-3pod", max_crew=0)
        if craft.vessel.orbit.periapsis_altitude >= 0.0:
            _guarded_pe_burn(
                ctx,
                craft,
                ASCENT_IMPACT_PE_KM,
                at="x_from_now",
                lead_time=30.0,
                max_dv_ms=150.0,
                max_wait_s=180.0,
                label="Phoebe 3 Ascent Stage zero-debris Mun impact",
            )

        pe_final_km = craft.vessel.orbit.periapsis_altitude / 1000.0
        if pe_final_km >= 0.0:
            craft.abort(f"Ascent Stage impact burn left positive Pe ({pe_final_km:.1f} km).")

        craft.screenshot("ft2_ascent_impact_commit")
        log.info(
            "Phoebe 3 FT-2 QUALIFICATION COMPLETE: Ascent Stage committed to Mun impact (Pe %.1f km | "
            "spare KER dV %.0f m/s).",
            pe_final_km,
            craft.stage_dv_ms,
        )
