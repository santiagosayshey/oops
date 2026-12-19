"""Artemis 3 S2 Disposal — Targeted Daylight Mun Breaking Ground Seismic Impact.

Single-vessel child script run after stable-orbit Mun T&D extraction of Phoebe 3 from Kronos 1 S2:
  1. Strict safety guard: verify active vessel is uncrewed solo Kronos 1 S2 (cryoengine-vulture-1,
     max_crew=0, neither Athena 2 command-25-1 nor Phoebe 3 mk1-3pod attached).
  2. Daylight alignment: check analytical Sun elevation at Artemis 2 solar-powered BG seismic
     station (-12.959 deg S, +143.039 deg E); rails-warp to morning daylight (sun_el >= 20 deg)
     if Artemis 2 is currently in night or near sunset.
  3. Targeted retrograde impact: analytically propagate future retrograde burn opportunities in
     Mun's inertial frame via `fsw.hopper.predict_ballistic_impact` (accounting for Mun rotation)
     to minimize great-circle miss distance to Artemis 2 while sun_el >= 10 deg, add the guarded
     retrograde maneuver node (strict dV, UT, and negative-Pe assertions), and execute via MechJeb.
"""

from __future__ import annotations

import math
from pathlib import Path
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fsw import Mission, Ok, clear_nodes, execute_next_node, warp_to
from fsw.hopper import predict_ballistic_impact
from fsw.log import get_logger

log = get_logger("artemis_3_s2_disposal")

ARTEMIS_2_LAT_DEG = -12.959
ARTEMIS_2_LON_DEG = 143.039
TARGET_PE_KM = -40.0
MIN_IMPACT_PE_KM = -10.0
MIN_DAYLIGHT_EL_DEG = 10.0
TARGET_MORNING_EL_DEG = 20.0
MIN_BURN_LEAD_S = 120.0
MAX_BURN_WAIT_S = 24.0 * 3600.0
MAX_IMPACT_DV_MS = 250.0


def _sun_elevation_deg(
    lat_deg: float,
    lon_deg: float,
    s_lat_r: float,
    s_lon_now_deg: float,
    dt_s: float,
    solar_day_s: float,
) -> float:
    """Return analytical Sun elevation (deg above horizon) at `(lat_deg, lon_deg)` `dt_s` seconds ahead (zero RPCs)."""
    s_lon = s_lon_now_deg - (360.0 * dt_s / solar_day_s)
    lat_r = math.radians(lat_deg)
    sin_el = (
        math.sin(lat_r) * math.sin(s_lat_r)
        + math.cos(lat_r) * math.cos(s_lat_r) * math.cos(math.radians(lon_deg - s_lon))
    )
    return math.degrees(math.asin(max(-1.0, min(1.0, sin_el))))


def _retrograde_dv_for_pe(
    r_vec: tuple[float, float, float],
    v_vec: tuple[float, float, float],
    target_pe_radius_m: float,
    mu: float,
) -> float:
    """Solve exact purely-retrograde delta-v (m/s) at `(r_vec, v_vec)` to achieve `target_pe_radius_m`."""
    r = math.sqrt(r_vec[0] ** 2 + r_vec[1] ** 2 + r_vec[2] ** 2)
    v = math.sqrt(v_vec[0] ** 2 + v_vec[1] ** 2 + v_vec[2] ** 2)
    if r <= target_pe_radius_m or v <= 1.0:
        return 0.0

    hx = r_vec[1] * v_vec[2] - r_vec[2] * v_vec[1]
    hy = r_vec[2] * v_vec[0] - r_vec[0] * v_vec[2]
    hz = r_vec[0] * v_vec[1] - r_vec[1] * v_vec[0]
    h_per_v = math.sqrt(hx * hx + hy * hy + hz * hz) / v

    def _pe_for_speed(speed: float) -> float:
        if speed <= 0.0:
            return 0.0
        h = h_per_v * speed
        eps = 0.5 * speed * speed - mu / r
        if abs(eps) < 1e-9:
            return (h * h) / (2.0 * mu)
        if eps > 0.0:
            e = math.sqrt(max(1.0, 1.0 + 2.0 * eps * h * h / (mu * mu)))
            return (-mu / (2.0 * eps)) * (1.0 - e)
        a = -mu / (2.0 * eps)
        e = math.sqrt(max(0.0, 1.0 + 2.0 * eps * h * h / (mu * mu)))
        return a * (1.0 - e)

    if _pe_for_speed(v) <= target_pe_radius_m:
        return 0.0

    lo, hi = 0.0, v
    for _ in range(44):
        mid = 0.5 * (lo + hi)
        if _pe_for_speed(mid) > target_pe_radius_m:
            hi = mid
        else:
            lo = mid
    return max(0.0, v - 0.5 * (lo + hi))


def _plan_daylight_impact(
    ctx,
    target_lat: float,
    target_lon: float,
    target_pe_km: float,
    avail_dv_ms: float,
    solar_day_s: float,
) -> tuple[float, float, float, float, float, float, float] | None:
    """Search future Mun orbital burns for the closest sunlit impact to `(target_lat, target_lon)`.

    Returns `(burn_ut, dv_retro, imp_lat, imp_lon, miss_km, t_flight_s, sun_el_imp)` or None.
    """
    v = ctx.vessel
    orb = v.orbit
    body = orb.body
    srf = body.reference_frame
    non_rot = body.non_rotating_reference_frame
    sun = ctx.sc.bodies["Sun"]

    # Hoist Sun sub-solar coordinates once outside the scan loop to eliminate ~5,800 redundant RPCs.
    sp = sun.position(srf)
    s_lat_r = math.radians(float(body.latitude_at_position(sp, srf)))
    s_lon_now = float(body.longitude_at_position(sp, srf))

    radius_m = float(body.equatorial_radius)
    mu = float(body.gravitational_parameter)
    rot_deg_s = math.degrees(float(body.rotational_speed))
    period_s = float(orb.period)
    inc_deg = math.degrees(float(orb.inclination))
    ut_now = float(ctx.sc.ut)

    target_elev_m = float(body.surface_height(target_lat, target_lon))
    r_surf_m = radius_m + target_elev_m
    r_pe_pref = radius_m + target_pe_km * 1000.0
    r_pe_min = radius_m + MIN_IMPACT_PE_KM * 1000.0
    t_lat_r = math.radians(target_lat)

    def _eval_burn(ut_b: float) -> tuple[float, float, float, float, float, float, float] | None:
        r_b = tuple(float(x) for x in orb.position_at(ut_b, non_rot))
        v_b = tuple(float(x) for x in orb.velocity_at(ut_b, non_rot))
        dv = _retrograde_dv_for_pe(r_b, v_b, r_pe_pref, mu)
        if dv > avail_dv_ms - 4.0:
            dv_min = _retrograde_dv_for_pe(r_b, v_b, r_pe_min, mu)
            if dv_min > avail_dv_ms - 2.0:
                return None
            dv = max(dv_min, avail_dv_ms - 4.0)

        v_mag = math.sqrt(v_b[0] ** 2 + v_b[1] ** 2 + v_b[2] ** 2)
        if v_mag <= dv + 1.0:
            return None
        scale = (v_mag - dv) / v_mag
        v_post = (v_b[0] * scale, v_b[1] * scale, v_b[2] * scale)

        imp = predict_ballistic_impact(r_b, v_post, mu, r_surf_m, (0.0, 0.0, 0.0))
        if imp is None:
            return None
        r_imp, t_flt = imp
        ut_imp = ut_b + t_flt
        sun_el = _sun_elevation_deg(target_lat, target_lon, s_lat_r, s_lon_now, ut_imp - ut_now, solar_day_s)
        if sun_el < MIN_DAYLIGHT_EL_DEG:
            return None

        imp_lat = float(body.latitude_at_position(r_imp, non_rot))
        raw_lon = float(body.longitude_at_position(r_imp, non_rot))
        imp_lon = ((raw_lon - rot_deg_s * (ut_imp - ut_now) + 180.0) % 360.0) - 180.0

        p1 = math.radians(imp_lat)
        dp = math.radians(target_lat - imp_lat)
        dl = math.radians(((target_lon - imp_lon + 180.0) % 360.0) - 180.0)
        a = math.sin(dp / 2.0) ** 2 + math.cos(p1) * math.cos(t_lat_r) * math.sin(dl / 2.0) ** 2
        miss_km = (2.0 * radius_m * math.asin(min(1.0, math.sqrt(max(0.0, a))))) / 1000.0
        return (ut_b, dv, imp_lat, imp_lon, miss_km, t_flt, sun_el)

    # Scan horizon: ~1.2 orbits when near-equatorial (minimum miss is latitude floor), up to ~0.55 Mun rotation
    # when inclined (>= 5 deg) so Mun rotates Artemis 2 directly under S2's orbital plane.
    rot_period = float(body.rotational_period)
    horizon_s = min(MAX_BURN_WAIT_S - 600.0, 0.55 * rot_period if inc_deg >= 5.0 else 1.25 * period_s)
    n_orbits = max(1, int(math.ceil(horizon_s / max(600.0, period_s))))

    best_fast: tuple[float, float, float, float, float, float, float] | None = None
    best_all: tuple[float, float, float, float, float, float, float] | None = None

    # Coarse scan: 24 samples per orbit across the search horizon.
    step_s = max(60.0, period_s / 24.0)
    t_cur = ut_now + MIN_BURN_LEAD_S
    t_end = ut_now + horizon_s
    t_fast_end = ut_now + MIN_BURN_LEAD_S + 1.15 * period_s
    while t_cur <= t_end:
        cand = _eval_burn(t_cur)
        if cand is not None:
            if t_cur <= t_fast_end and (best_fast is None or cand[4] < best_fast[4]):
                best_fast = cand
            if best_all is None or cand[4] < best_all[4]:
                best_all = cand
        t_cur += step_s

    # Prefer the immediate orbit unless a later inclined orbit improves miss distance by >= 15 km.
    chosen = best_all
    if best_fast is not None and (best_all is None or (best_fast[4] - best_all[4]) < 15.0):
        chosen = best_fast
    if chosen is None:
        return None

    # Fine refinement around chosen burn_ut: +/- step_s at 5 s resolution, then +/- 10 s at 1 s resolution.
    center = chosen[0]
    for half_win, dt_fine in ((step_s, 5.0), (10.0, 1.0)):
        t_lo = max(ut_now + MIN_BURN_LEAD_S, center - half_win)
        t_hi = min(ut_now + MAX_BURN_WAIT_S - 300.0, center + half_win)
        t_x = t_lo
        while t_x <= t_hi:
            cand = _eval_burn(t_x)
            if cand is not None and cand[4] < chosen[4]:
                chosen = cand
            t_x += dt_fine
        center = chosen[0]

    log.info(
        "Impact solver scanned %d orbit(s) (inc %.1f deg): best miss %.1f km at (%+.2f, %+.2f) | "
        "burn in T+%.1f min (dV %.1f m/s, flight %.1f min, sun_el %.1f deg).",
        n_orbits,
        inc_deg,
        chosen[4],
        chosen[2],
        chosen[3],
        (chosen[0] - ut_now) / 60.0,
        chosen[1],
        chosen[5] / 60.0,
        chosen[6],
    )
    return chosen


with Mission("Artemis 3 S2 Disposal") as mission:
    craft = mission.craft()
    ctx = mission.ctx
    assert ctx is not None

    if mission.step("daylight_seismic_impact"):
        # CRITICAL HARDCORE GUARD: strictly uncrewed solo Kronos 1 S2 (Vulture).
        craft.require_vessel(part_name="cryoengine-vulture-1", max_crew=0)
        if craft.vessel.parts.with_name("command-25-1") or craft.vessel.parts.with_name("mk1-3pod"):
            craft.abort(
                "SAFETY ABORT: Athena 2 or Phoebe 3 is still attached to Kronos 1 S2 — "
                "complete T&D extraction in stable Mun orbit before running S2 disposal."
            )
        if craft.body_name != "Mun":
            craft.abort(f"Expected Mun orbit for Kronos 1 S2 BG seismic impact, currently at {craft.body_name}.")

        # Lock S2 drone core control (restock-drone-core-375-1, fallback root) and arm Vulture.
        cores = craft.vessel.parts.with_name("restock-drone-core-375-1") or craft.vessel.parts.with_name("probeCoreOcto2.v2")
        if cores:
            craft.vessel.parts.controlling = cores[0]
            log.info("Control point set to %s.", cores[0].title)
        else:
            craft.set_control_from_root()
        craft.activate_engines(part_name="cryoengine-vulture-1")
        craft.deploy_payload(open_bays=False)

        if craft.vessel.orbit.periapsis_altitude < 0.0:
            log.info(
                "Kronos 1 S2 is already on a Mun impact trajectory (Pe = %.1f km).",
                craft.vessel.orbit.periapsis_altitude / 1000.0,
            )
        else:
            body = craft.vessel.orbit.body
            srf = body.reference_frame
            sun = ctx.sc.bodies["Sun"]
            rot_period = float(body.rotational_period)
            kerbin_orb_period = float(ctx.sc.bodies["Kerbin"].orbit.period)
            solar_day_s = 1.0 / (1.0 / rot_period - 1.0 / kerbin_orb_period)
            inc_deg = math.degrees(float(craft.vessel.orbit.inclination))

            # Step 1: Ensure Artemis 2 solar-powered BG seismic station has sufficient daylight ahead.
            # On inclined orbits (>= 5 deg), require rising/morning daylight OR >= 12 h continuous sun
            # so afternoon sunset cannot blank out the inclined ground-track window.
            sp = sun.position(srf)
            s_lat_r = math.radians(float(body.latitude_at_position(sp, srf)))
            s_lon_now = float(body.longitude_at_position(sp, srf))
            el_now = _sun_elevation_deg(ARTEMIS_2_LAT_DEG, ARTEMIS_2_LON_DEG, s_lat_r, s_lon_now, 0.0, solar_day_s)
            el_soon = _sun_elevation_deg(ARTEMIS_2_LAT_DEG, ARTEMIS_2_LON_DEG, s_lat_r, s_lon_now, 1800.0, solar_day_s)
            if inc_deg >= 5.0:
                el_6h = _sun_elevation_deg(
                    ARTEMIS_2_LAT_DEG, ARTEMIS_2_LON_DEG, s_lat_r, s_lon_now, 6.0 * 3600.0, solar_day_s
                )
                el_12h = _sun_elevation_deg(
                    ARTEMIS_2_LAT_DEG, ARTEMIS_2_LON_DEG, s_lat_r, s_lon_now, 12.0 * 3600.0, solar_day_s
                )
                daylight_ok = (el_now >= TARGET_MORNING_EL_DEG and el_soon > el_now) or (
                    el_now >= MIN_DAYLIGHT_EL_DEG and el_6h >= MIN_DAYLIGHT_EL_DEG and el_12h >= MIN_DAYLIGHT_EL_DEG
                )
            else:
                el_2h = _sun_elevation_deg(
                    ARTEMIS_2_LAT_DEG, ARTEMIS_2_LON_DEG, s_lat_r, s_lon_now, 2.0 * 3600.0, solar_day_s
                )
                daylight_ok = el_now >= MIN_DAYLIGHT_EL_DEG and el_2h >= MIN_DAYLIGHT_EL_DEG

            if not daylight_ok:
                dt_sun: float | None = None
                for dt in range(300, int(solar_day_s) + 300, 300):
                    el_dt = _sun_elevation_deg(
                        ARTEMIS_2_LAT_DEG, ARTEMIS_2_LON_DEG, s_lat_r, s_lon_now, float(dt), solar_day_s
                    )
                    el_next = _sun_elevation_deg(
                        ARTEMIS_2_LAT_DEG, ARTEMIS_2_LON_DEG, s_lat_r, s_lon_now, float(dt + 600), solar_day_s
                    )
                    if el_dt >= TARGET_MORNING_EL_DEG and el_next > el_dt:
                        dt_sun = float(dt)
                        break
                if dt_sun is None:
                    craft.abort("Failed to compute morning daylight window for Artemis 2 BG seismic station.")
                log.info(
                    "Artemis 2 BG station currently at sun_el=%.1f deg (inc=%.1f deg) — warping %.1f h to morning daylight.",
                    el_now,
                    inc_deg,
                    dt_sun / 3600.0,
                )
                warp_to(ctx, ctx.sc.ut + dt_sun, lead_s=30.0, label="Artemis 2 Mun morning daylight")

            sp_after = sun.position(srf)
            el_check = _sun_elevation_deg(
                ARTEMIS_2_LAT_DEG,
                ARTEMIS_2_LON_DEG,
                math.radians(float(body.latitude_at_position(sp_after, srf))),
                float(body.longitude_at_position(sp_after, srf)),
                0.0,
                solar_day_s,
            )
            log.info("Artemis 2 BG station daylight confirmed: sun_el=%.1f deg.", el_check)

            # Step 2: Solve optimal daylight retrograde impact node & verify strict pre-execution guards.
            avail_dv = craft.stage_dv_ms
            if avail_dv < 35.0:
                craft.abort(f"Insufficient Kronos 1 S2 KER dV ({avail_dv:.1f} m/s) for Mun impact burn.")

            plan = _plan_daylight_impact(
                ctx,
                ARTEMIS_2_LAT_DEG,
                ARTEMIS_2_LON_DEG,
                TARGET_PE_KM,
                avail_dv,
                solar_day_s,
            )
            if plan is None:
                craft.abort(
                    f"Could not find a sunlit Mun impact solution within {avail_dv:.0f} m/s "
                    f"and {MAX_BURN_WAIT_S / 3600.0:.0f} h."
                )

            burn_ut, dv_retro, imp_lat, imp_lon, miss_km, t_flt, sun_el_imp = plan
            clear_nodes(ctx)
            node = craft.vessel.control.add_node(burn_ut, prograde=-dv_retro, normal=0.0, radial=0.0)
            time.sleep(0.25)

            nodes = craft.vessel.control.nodes
            if not nodes:
                craft.abort("Failed to create Kronos 1 S2 retrograde impact maneuver node.")
            dv_node = float(node.delta_v)
            wait_s = float(node.ut - ctx.sc.ut)
            pred_pe_km = float(node.orbit.periapsis_altitude) / 1000.0

            if dv_node <= 0.0 or dv_node > min(avail_dv + 2.0, MAX_IMPACT_DV_MS):
                clear_nodes(ctx)
                craft.abort(f"S2 impact node dV {dv_node:.1f} m/s outside guard [0, {min(avail_dv, MAX_IMPACT_DV_MS):.0f} m/s].")
            if wait_s < 0.0 or wait_s > MAX_BURN_WAIT_S:
                clear_nodes(ctx)
                craft.abort(f"S2 impact node wait {wait_s:.1f} s outside guard [0, {MAX_BURN_WAIT_S:.0f} s].")
            if pred_pe_km >= 0.0:
                clear_nodes(ctx)
                craft.abort(f"S2 impact node leaves positive Mun Pe ({pred_pe_km:.1f} km) — refusing burn.")

            log.info(
                "Executing Kronos 1 S2 BG seismic impact burn: dV=%.1f m/s in T-%.1f min | "
                "pred Pe=%.1f km | impact (%+.2f, %+.2f), %.1f km from Artemis 2 (sun_el=%.1f deg).",
                dv_node,
                wait_s / 60.0,
                pred_pe_km,
                imp_lat,
                imp_lon,
                miss_km,
                sun_el_imp,
            )
            res = execute_next_node(ctx, autowarp=True, wait_comms=True)
            clear_nodes(ctx)
            if not isinstance(res, Ok):
                craft.abort(f"Kronos 1 S2 impact burn failed: {res}")

            pe_final_km = craft.vessel.orbit.periapsis_altitude / 1000.0
            if pe_final_km >= 0.0:
                craft.abort(f"Post-burn Mun Pe is still positive ({pe_final_km:.1f} km).")

            craft.screenshot("artemis_3_s2_impact_commit")
            log.info(
                "Kronos 1 S2 committed to daylight Mun BG seismic impact: Pe=%.1f km | "
                "est impact in %.1f min (~%.1f km from Artemis 2, sun_el=%.1f deg). "
                "Switch focus back to Athena 2 / Phoebe 3 (or watch impact for BG seismic science).",
                pe_final_km,
                t_flt / 60.0,
                miss_km,
                sun_el_imp,
            )
