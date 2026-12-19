"""Orion 3 S2 Disposal — Sunlit Minmus BG Seismic Impact (or Kerbin Deorbit Fallback).

Single-vessel child script run on solo uncrewed Kronos 1 S2 (cryoengine-vulture-1, max_crew=0)
immediately after post-TMI Transposition & Docking extraction:
  1. Strict safety guard: verify active vessel is uncrewed solo Kronos 1 S2 (cryoengine-vulture-1,
     max_crew=0, neither Athena 3 command-25-1 nor Phoebe 3 mk1-3pod attached).
  2. Kerbin SOI (standard post-TMI T&D):
     - If on a Minmus encounter (or reachable within S2 solo Vulture dV): tune Minmus encounter Pe
       to <= -10 km via guarded course_correction (never warping > 6 h while Orion 3 is coasting),
       checking live daylight at the Minmus Grand Slam BG seismic station and applying a small
       guarded arrival-time phase nudge if needed & within S2's spare dV to hit sunlit Minmus
       (maximizing remaining +81.2 sci on the Minmus Grand Slam seismometer).
     - Fallback if S2 burned out short of Minmus encounter: drop Kerbin Pe <= 35 km for clean
       Kerbin atmospheric disposal using remaining Vulture dV or 240 MP RCS (Smart A.S.S. RETROGRADE).
  3. Minmus SOI (if run/resumed inside Minmus SOI):
     - Targeted sunlit retrograde impact near the Minmus Grand Slam BG seismic station via
       `fsw.hopper.predict_ballistic_impact` with strict pre-execution dV/UT/Pe guards.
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
    clear_nodes,
    course_correction,
    execute_next_node,
    set_smart_ass,
    warp_to,
)
from fsw.hopper import predict_ballistic_impact
from fsw.log import get_logger

log = get_logger("orion_3_s2_disposal")

IMPACT_PE_KM = -15.0
MIN_IMPACT_PE_KM = -5.0
KERBIN_DEORBIT_PE_KM = 32.0
KERBIN_SAFE_PE_KM = 35.0
MIN_DAYLIGHT_EL_DEG = 10.0
TARGET_MORNING_EL_DEG = 20.0
MIN_BURN_LEAD_S = 120.0
MAX_KERBIN_WAIT_S = 6.0 * 3600.0  # Never warp > 6 h while Athena 3 + Phoebe 3 coast alongside.
MAX_MINMUS_WAIT_S = 24.0 * 3600.0
MAX_IMPACT_DV_MS = 250.0


def _find_minmus_seismic_station(ctx) -> tuple[float, float, str]:
    """Locate the deployed Grand Slam Passive Seismometer on Minmus (fallback Orion 2 Flats flag / 0,0)."""
    minmus = ctx.sc.bodies["Minmus"]
    srf = minmus.reference_frame
    for query_group in (
        ("grand slam", "seismometer"),
        ("control station",),
        ("orion 2", "flats"),
    ):
        for v in ctx.sc.vessels:
            try:
                if v.orbit.body.name != "Minmus" or v.situation.name != "landed":
                    continue
                nl = v.name.lower()
                if any(q in nl for q in query_group):
                    fl = v.flight(srf)
                    return float(fl.latitude), float(fl.longitude), v.name
            except Exception:
                continue
    return 0.0, 0.0, "Minmus Equator (fallback)"


def _sun_elevation_deg(
    lat_deg: float,
    lon_deg: float,
    s_lat_r: float,
    s_lon_now_deg: float,
    dt_s: float,
    solar_day_s: float,
) -> float:
    """Return analytical Sun elevation (deg above horizon) at `(lat_deg, lon_deg)` `dt_s` seconds ahead."""
    s_lon = s_lon_now_deg - (360.0 * dt_s / solar_day_s)
    lat_r = math.radians(lat_deg)
    sin_el = (
        math.sin(lat_r) * math.sin(s_lat_r)
        + math.cos(lat_r) * math.cos(s_lat_r) * math.cos(math.radians(lon_deg - s_lon))
    )
    return math.degrees(math.asin(max(-1.0, min(1.0, sin_el))))


def _plan_minmus_soi_daylight_impact(
    ctx,
    target_lat: float,
    target_lon: float,
    target_pe_km: float,
    avail_dv_ms: float,
    solar_day_s: float,
) -> tuple[float, float, float, float, float, float, float] | None:
    """Search future Minmus orbital burns for the closest sunlit impact to `(target_lat, target_lon)`."""

    def _retrograde_dv_for_pe(
        r_vec: tuple[float, float, float],
        v_vec: tuple[float, float, float],
        target_pe_radius_m: float,
        mu: float,
    ) -> float:
        r = math.sqrt(r_vec[0] ** 2 + r_vec[1] ** 2 + r_vec[2] ** 2)
        v_s = math.sqrt(v_vec[0] ** 2 + v_vec[1] ** 2 + v_vec[2] ** 2)
        if r <= target_pe_radius_m or v_s <= 1.0:
            return 0.0
        hx = r_vec[1] * v_vec[2] - r_vec[2] * v_vec[1]
        hy = r_vec[2] * v_vec[0] - r_vec[0] * v_vec[2]
        hz = r_vec[0] * v_vec[1] - r_vec[1] * v_vec[0]
        h_per_v = math.sqrt(hx * hx + hy * hy + hz * hz) / v_s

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

        if _pe_for_speed(v_s) <= target_pe_radius_m:
            return 0.0
        lo, hi = 0.0, v_s
        for _ in range(44):
            mid = 0.5 * (lo + hi)
            if _pe_for_speed(mid) > target_pe_radius_m:
                hi = mid
            else:
                lo = mid
        return max(0.0, v_s - 0.5 * (lo + hi))
    v = ctx.vessel
    orb = v.orbit
    body = orb.body
    srf = body.reference_frame
    non_rot = body.non_rotating_reference_frame
    sun = ctx.sc.bodies["Sun"]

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

    rot_period = float(body.rotational_period)
    horizon_s = min(MAX_MINMUS_WAIT_S - 600.0, 0.55 * rot_period if inc_deg >= 5.0 else 1.25 * period_s)
    step_s = max(60.0, period_s / 24.0)
    t_cur = ut_now + MIN_BURN_LEAD_S
    t_end = ut_now + horizon_s
    t_fast_end = ut_now + MIN_BURN_LEAD_S + 1.15 * period_s

    best_fast = None
    best_all = None
    while t_cur <= t_end:
        cand = _eval_burn(t_cur)
        if cand is not None:
            if t_cur <= t_fast_end and (best_fast is None or cand[4] < best_fast[4]):
                best_fast = cand
            if best_all is None or cand[4] < best_all[4]:
                best_all = cand
        t_cur += step_s

    chosen = best_all
    if best_fast is not None and (best_all is None or (best_fast[4] - best_all[4]) < 15.0):
        chosen = best_fast
    if chosen is None:
        return None

    center = chosen[0]
    for half_win, dt_fine in ((step_s, 5.0), (10.0, 1.0)):
        t_lo = max(ut_now + MIN_BURN_LEAD_S, center - half_win)
        t_hi = min(ut_now + MAX_MINMUS_WAIT_S - 300.0, center + half_win)
        t_x = t_lo
        while t_x <= t_hi:
            cand = _eval_burn(t_x)
            if cand is not None and cand[4] < chosen[4]:
                chosen = cand
            t_x += dt_fine
        center = chosen[0]

    return chosen


with Mission("Orion 3 S2 Disposal") as mission:
    craft = mission.craft()
    ctx = mission.ctx
    assert ctx is not None

    def _rcs_retrograde_deorbit_kerbin() -> None:
        """Use Smart A.S.S. RETROGRADE + S2's 240 MP RCS to drop Kerbin Pe <= 35 km."""
        v = craft.vessel
        o = v.orbit
        if o.periapsis_altitude / 1000.0 <= KERBIN_SAFE_PE_KM:
            log.info(
                "Kerbin Pe already %.1f km <= %.0f km — atmospheric disposal locked.",
                o.periapsis_altitude / 1000.0,
                KERBIN_SAFE_PE_KM,
            )
            return

        mp_now = float(v.resources.amount("MonoPropellant"))
        if mp_now < 5.0:
            craft.abort(f"Insufficient MonoPropellant ({mp_now:.1f} MP) and Vulture dry — cannot lower Kerbin Pe below 35 km.")

        # If apoapsis is within 3 hours (safe not to disturb Orion 3), warp near Ap for maximum RCS efficiency.
        # If Ap is farther out and S2 is still low near Kerbin Pe (< 2.5 Mm), warp +25 min outward to r ~ 4.5-5.5 Mm
        # so the retrograde Pe-drop dV drops by ~50% (~45-55 m/s / ~100 s).
        t_ap = float(o.time_to_apoapsis)
        if 120.0 < t_ap <= 10800.0:
            log.info("Warping %.1f min to Kerbin Ap for efficient RCS retrograde deorbit.", (t_ap - 90.0) / 60.0)
            warp_to(ctx, ctx.sc.ut + t_ap, lead_s=90.0, label="S2 Kerbin Ap RCS deorbit")
        elif t_ap > 10800.0 and float(v.flight().mean_altitude) < 2_500_000.0:
            log.info(
                "S2 is low near Kerbin Pe (alt %.0f km, Ap in %.1f h) — warping +25 min outward to halve RCS deorbit dV.",
                float(v.flight().mean_altitude) / 1000.0,
                t_ap / 3600.0,
            )
            warp_to(ctx, ctx.sc.ut + 1500.0, lead_s=0.0, label="S2 outward coast for RCS deorbit")

        clear_nodes(ctx)
        v.control.throttle = 0.0
        v.control.rcs = True
        set_smart_ass(ctx, "retrograde")
        log.info(
            "Orienting Kronos 1 S2 RETROGRADE for RCS Kerbin deorbit (Pe %.1f km -> <= %.0f km | MP %.1f).",
            v.orbit.periapsis_altitude / 1000.0,
            KERBIN_DEORBIT_PE_KM,
            mp_now,
        )
        time.sleep(8.0)

        # Smart A.S.S. RETROGRADE aligns nose (+Y) along -v, so forward=+1.0 thrusts retrograde to lower Pe.
        pe_start = float(v.orbit.periapsis_altitude)
        try:
            v.control.forward = 1.0
            t0 = time.monotonic()
            checked_sign = False
            while True:
                pe_m = float(v.orbit.periapsis_altitude)
                mp = float(v.resources.amount("MonoPropellant"))
                elapsed = time.monotonic() - t0
                if pe_m <= KERBIN_DEORBIT_PE_KM * 1000.0:
                    break
                if not checked_sign and elapsed >= 2.0:
                    checked_sign = True
                    if pe_m > pe_start + 500.0:
                        craft.abort(
                            f"RCS deorbit raised Pe ({pe_start / 1000.0:.1f} -> {pe_m / 1000.0:.1f} km) — "
                            "verify S2 control point orientation."
                        )
                if mp <= 1.5 or elapsed > 300.0:
                    break
                time.sleep(0.2)
        finally:
            v.control.forward = 0.0
            v.control.rcs = False
            set_smart_ass(ctx, "off")

        pe_final_km = float(v.orbit.periapsis_altitude) / 1000.0
        if pe_final_km > KERBIN_SAFE_PE_KM:
            craft.abort(
                f"RCS deorbit exhausted/timed out at Kerbin Pe={pe_final_km:.1f} km (> {KERBIN_SAFE_PE_KM:.0f} km)."
            )
        log.info(
            "Kronos 1 S2 RCS Kerbin deorbit complete: Pe=%.1f km (MP rem %.1f).",
            pe_final_km,
            float(v.resources.amount("MonoPropellant")),
        )

    if mission.step("s2_disposal"):
        # CRITICAL HARDCORE GUARD: strictly uncrewed solo Kronos 1 S2 (Vulture).
        craft.require_vessel(part_name="cryoengine-vulture-1", max_crew=0)
        if craft.vessel.parts.with_name("command-25-1") or craft.vessel.parts.with_name("mk1-3pod"):
            craft.abort(
                "SAFETY ABORT: Athena 3 or Phoebe 3 is still attached to Kronos 1 S2 — "
                "complete T&D extraction before running S2 disposal."
            )

        # Lock S2 drone core control (restock-drone-core-375-1, fallback root), deploy payload, arm Vulture.
        cores = craft.vessel.parts.with_name("restock-drone-core-375-1") or craft.vessel.parts.with_name("probeCoreOcto2.v2")
        if cores:
            craft.vessel.parts.controlling = cores[0]
            log.info("Control point set to %s.", cores[0].title)
        else:
            craft.set_control_from_root()
        craft.deploy_payload(open_bays=False)
        craft.activate_engines(part_name="cryoengine-vulture-1")

        bg_lat, bg_lon, bg_name = _find_minmus_seismic_station(ctx)
        minmus = ctx.sc.bodies["Minmus"]
        solar_day_s = 1.0 / (1.0 / float(minmus.rotational_period) - 1.0 / float(ctx.sc.bodies["Kerbin"].orbit.period))
        m_srf = minmus.reference_frame
        sun = ctx.sc.bodies["Sun"]
        log.info("Minmus BG seismic reference: '%s' at (%+.2f, %+.2f).", bg_name, bg_lat, bg_lon)

        def _predict_minmus_impact_ut(orb, ut_ref: float) -> float:
            ut_soi = ut_ref + max(0.0, float(orb.time_to_soi_change))
            nx = orb.next_orbit
            if nx is None:
                return ut_soi
            try:
                ut_pe = float(nx.ut_at_true_anomaly(0.0))
                if math.isfinite(ut_pe) and ut_soi <= ut_pe <= ut_soi + 48.0 * 3600.0:
                    return ut_pe
            except Exception:
                pass
            try:
                t_pe = float(nx.time_to_periapsis)
                if math.isfinite(t_pe) and 0.0 <= t_pe <= 48.0 * 3600.0:
                    return ut_soi + t_pe
            except Exception:
                pass
            return ut_soi + 3600.0

        if craft.body_name == "Kerbin":
            avail_dv = craft.stage_dv_ms
            nxt = craft.vessel.orbit.next_orbit
            has_minmus_enc = nxt is not None and nxt.body.name == "Minmus"

            # If S2 has no Minmus encounter yet but still has Vulture fuel, test if a guarded course_correction hits Minmus.
            if not has_minmus_enc and avail_dv >= 25.0 and craft.vessel.orbit.apoapsis_altitude / 1000.0 > 10000.0:
                ctx.sc.target_body = minmus
                time.sleep(0.2)
                clear_nodes(ctx)
                try:
                    course_correction(ctx, final_pe_km=IMPACT_PE_KM, execute=False, wait_comms=True)
                except RuntimeError as exc:
                    clear_nodes(ctx)
                    log.info("S2 Minmus encounter attempt skipped (%s) — using Kerbin atmospheric disposal fallback.", exc)
                else:
                    time.sleep(0.15)
                    nodes = craft.vessel.control.nodes
                    if nodes:
                        dv = float(nodes[0].delta_v)
                        wait_s = float(nodes[0].ut - ctx.sc.ut)
                        n_nxt = nodes[0].orbit.next_orbit
                        hits_m = n_nxt is not None and n_nxt.body.name == "Minmus"
                        pred_pe = float(n_nxt.periapsis_altitude) / 1000.0 if hits_m else 9999.0
                        if hits_m and pred_pe < 0.0 and 0.0 < dv <= min(avail_dv - 2.0, MAX_IMPACT_DV_MS) and -5.0 <= wait_s <= MAX_KERBIN_WAIT_S:
                            log.info(
                                "S2 Minmus impact acquisition node verified: dV=%.1f m/s in T-%.1f min | pred Pe=%.1f km.",
                                dv,
                                max(0.0, wait_s) / 60.0,
                                pred_pe,
                            )
                            res = execute_next_node(ctx, autowarp=True, wait_comms=True)
                            clear_nodes(ctx)
                            if not isinstance(res, Ok):
                                craft.abort(f"S2 Minmus impact acquisition burn failed: {res}")
                            nxt = craft.vessel.orbit.next_orbit
                            has_minmus_enc = nxt is not None and nxt.body.name == "Minmus"
                        else:
                            clear_nodes(ctx)
                            log.info(
                                "S2 Minmus acquisition node outside guard (hits=%s, dV=%.1f m/s, T-%.0f s) — "
                                "falling back to Kerbin atmospheric disposal.",
                                hits_m,
                                dv,
                                wait_s,
                            )

            if has_minmus_enc:
                # Optional sunlit-arrival phase nudge (zero multi-day warp — runs immediately within S2 spare dV).
                ut_now = float(ctx.sc.ut)
                sp = sun.position(m_srf)
                s_lat_r = math.radians(float(minmus.latitude_at_position(sp, m_srf)))
                s_lon_now = float(minmus.longitude_at_position(sp, m_srf))
                ut_imp = _predict_minmus_impact_ut(craft.vessel.orbit, ut_now)
                el_imp = _sun_elevation_deg(bg_lat, bg_lon, s_lat_r, s_lon_now, ut_imp - ut_now, solar_day_s)
                log.info(
                    "Current Minmus encounter: Pe=%.1f km | est BG station sun_el=%.1f deg at impact.",
                    nxt.periapsis_altitude / 1000.0,
                    el_imp,
                )

                avail_dv = craft.stage_dv_ms
                if el_imp < MIN_DAYLIGHT_EL_DEG and avail_dv >= 40.0:
                    best_nudge = None
                    best_el = el_imp
                    max_nudge = min(30.0, avail_dv - 20.0)
                    burn_ut = ctx.sc.ut + 180.0
                    for dv_try in (-25.0, -18.0, -12.0, -6.0, 6.0, 12.0, 18.0, 25.0):
                        if abs(dv_try) > max_nudge:
                            continue
                        clear_nodes(ctx)
                        nd = craft.vessel.control.add_node(burn_ut, prograde=dv_try, normal=0.0, radial=0.0)
                        time.sleep(0.1)
                        n_nxt = nd.orbit.next_orbit
                        if n_nxt is not None and n_nxt.body.name == "Minmus":
                            ut_i = _predict_minmus_impact_ut(nd.orbit, ut_now)
                            el_i = _sun_elevation_deg(bg_lat, bg_lon, s_lat_r, s_lon_now, ut_i - ut_now, solar_day_s)
                            if el_i > best_el:
                                best_el = el_i
                                best_nudge = dv_try
                        clear_nodes(ctx)

                    if best_nudge is not None and best_el >= MIN_DAYLIGHT_EL_DEG:
                        clear_nodes(ctx)
                        nd = craft.vessel.control.add_node(burn_ut, prograde=best_nudge, normal=0.0, radial=0.0)
                        time.sleep(0.15)
                        n_nxt = nd.orbit.next_orbit
                        if n_nxt is not None and n_nxt.body.name == "Minmus" and abs(float(nd.delta_v)) <= max_nudge + 1.0:
                            log.info(
                                "Applying %.1f m/s arrival phase nudge for sunlit Minmus BG impact (sun_el %.1f -> %.1f deg).",
                                best_nudge,
                                el_imp,
                                best_el,
                            )
                            res = execute_next_node(ctx, autowarp=True, wait_comms=True)
                            clear_nodes(ctx)
                            if not isinstance(res, Ok):
                                craft.abort(f"S2 sunlit-arrival phase nudge failed: {res}")
                        else:
                            clear_nodes(ctx)

                # Aim Minmus encounter Pe cleanly negative (<= -15 km target) via guarded course_correction.
                nxt = craft.vessel.orbit.next_orbit
                if nxt is None or nxt.body.name != "Minmus":
                    craft.abort("Lost Minmus encounter after arrival phase nudge.")
                pe_km = float(nxt.periapsis_altitude) / 1000.0
                if pe_km >= MIN_IMPACT_PE_KM:
                    avail_dv = craft.stage_dv_ms
                    ctx.sc.target_body = minmus
                    time.sleep(0.2)
                    clear_nodes(ctx)
                    try:
                        course_correction(ctx, final_pe_km=IMPACT_PE_KM, execute=False, wait_comms=True)
                    except RuntimeError as exc:
                        clear_nodes(ctx)
                        craft.abort(f"S2 Minmus impact course_correction failed: {exc}")

                    nodes = craft.vessel.control.nodes
                    if not nodes:
                        craft.abort("S2 Minmus impact course_correction created no maneuver node.")
                    dv = float(nodes[0].delta_v)
                    wait_s = float(nodes[0].ut - ctx.sc.ut)
                    n_nxt = nodes[0].orbit.next_orbit
                    if n_nxt is None or n_nxt.body.name != "Minmus" or n_nxt.periapsis_altitude >= 0.0:
                        clear_nodes(ctx)
                        craft.abort("S2 course_correction node does not produce a negative Minmus Pe impact.")
                    if dv > min(avail_dv + 2.0, MAX_IMPACT_DV_MS) or wait_s < -5.0 or wait_s > MAX_KERBIN_WAIT_S:
                        clear_nodes(ctx)
                        craft.abort(
                            f"S2 Minmus impact node outside guard bounds (dV={dv:.1f} m/s vs {avail_dv:.0f} m/s, T-{wait_s:.0f} s)."
                        )
                    log.info(
                        "Executing Kronos 1 S2 Minmus impact trim: dV=%.1f m/s in T-%.1f min | pred Pe=%.1f km.",
                        dv,
                        max(0.0, wait_s) / 60.0,
                        float(n_nxt.periapsis_altitude) / 1000.0,
                    )
                    res = execute_next_node(ctx, autowarp=True, wait_comms=True)
                    clear_nodes(ctx)
                    if not isinstance(res, Ok):
                        craft.abort(f"Kronos 1 S2 Minmus impact trim failed: {res}")

                nxt = craft.vessel.orbit.next_orbit
                if nxt is None or nxt.body.name != "Minmus" or nxt.periapsis_altitude >= 0.0:
                    pred = float(nxt.periapsis_altitude) / 1000.0 if nxt is not None else float("nan")
                    craft.abort(f"Expected negative Minmus Pe on Kronos 1 S2, got {pred:.1f} km.")
                ut_now = float(ctx.sc.ut)
                sp_final = sun.position(m_srf)
                s_lat_r_f = math.radians(float(minmus.latitude_at_position(sp_final, m_srf)))
                s_lon_f = float(minmus.longitude_at_position(sp_final, m_srf))
                ut_imp = _predict_minmus_impact_ut(craft.vessel.orbit, ut_now)
                el_final = _sun_elevation_deg(bg_lat, bg_lon, s_lat_r_f, s_lon_f, ut_imp - ut_now, solar_day_s)
                craft.screenshot("orion_3_s2_minmus_impact_commit")
                log.info(
                    "Kronos 1 S2 committed to Minmus BG seismic impact: Pe=%.1f km | SOI in %.1f h | "
                    "est BG '%s' sun_el=%.1f deg. Switch focus back to Orion 3 and press Continue in orion_3.py.",
                    float(nxt.periapsis_altitude) / 1000.0,
                    float(craft.vessel.orbit.time_to_soi_change) / 3600.0,
                    bg_name,
                    el_final,
                )

            else:
                # Fallback: S2 burned out short of Minmus encounter -> clean Kerbin atmospheric disposal (Pe <= 35 km).
                log.info(
                    "No Minmus encounter on Kronos 1 S2 (Vulture dV %.0f m/s | MP %.1f) — executing Kerbin atmospheric disposal.",
                    craft.stage_dv_ms,
                    float(craft.vessel.resources.amount("MonoPropellant")),
                )
                pe_now_km = float(craft.vessel.orbit.periapsis_altitude) / 1000.0
                if pe_now_km > KERBIN_SAFE_PE_KM and craft.stage_dv_ms >= 15.0:
                    t_ap = float(craft.vessel.orbit.time_to_apoapsis)
                    t_ref = "apoapsis" if t_ap <= MAX_KERBIN_WAIT_S else "x_from_now"
                    clear_nodes(ctx)
                    try:
                        change_periapsis(
                            ctx,
                            KERBIN_DEORBIT_PE_KM,
                            time_ref=t_ref,
                            lead_time=60.0,
                            execute=False,
                            wait_comms=True,
                        )
                    except RuntimeError as exc:
                        clear_nodes(ctx)
                        log.warning("Vulture Kerbin deorbit planning skipped (%s) — falling back to RCS.", exc)
                    else:
                        nodes = craft.vessel.control.nodes
                        if nodes:
                            dv = float(nodes[0].delta_v)
                            wait_s = float(nodes[0].ut - ctx.sc.ut)
                            pred_pe = float(nodes[0].orbit.periapsis_altitude) / 1000.0
                            if (
                                pred_pe <= KERBIN_SAFE_PE_KM
                                and 0.0 < dv <= craft.stage_dv_ms + 2.0
                                and -5.0 <= wait_s <= MAX_KERBIN_WAIT_S
                            ):
                                log.info(
                                    "Executing Vulture Kerbin deorbit: dV=%.1f m/s in T-%.1f min -> Pe %.1f km.",
                                    dv,
                                    max(0.0, wait_s) / 60.0,
                                    pred_pe,
                                )
                                res = execute_next_node(ctx, autowarp=True, wait_comms=True)
                                clear_nodes(ctx)
                                if not isinstance(res, Ok):
                                    log.warning("Vulture Kerbin deorbit ended early (%s) — finishing on RCS.", res)
                            else:
                                clear_nodes(ctx)

                if float(craft.vessel.orbit.periapsis_altitude) / 1000.0 > KERBIN_SAFE_PE_KM:
                    _rcs_retrograde_deorbit_kerbin()

                craft.screenshot("orion_3_s2_kerbin_deorbit")
                log.info(
                    "Kronos 1 S2 committed to Kerbin atmospheric disposal (Pe=%.1f km). "
                    "Switch focus back to Orion 3 and press Continue in orion_3.py.",
                    float(craft.vessel.orbit.periapsis_altitude) / 1000.0,
                )

        elif craft.body_name == "Minmus":
            if craft.vessel.orbit.periapsis_altitude < 0.0:
                log.info(
                    "Kronos 1 S2 is already on a Minmus impact trajectory (Pe=%.1f km).",
                    craft.vessel.orbit.periapsis_altitude / 1000.0,
                )
            else:
                # Ensure Minmus Grand Slam solar-powered station is in daylight before orbital impact burn.
                sp = sun.position(m_srf)
                s_lat_r = math.radians(float(minmus.latitude_at_position(sp, m_srf)))
                s_lon_now = float(minmus.longitude_at_position(sp, m_srf))
                el_now = _sun_elevation_deg(bg_lat, bg_lon, s_lat_r, s_lon_now, 0.0, solar_day_s)
                el_2h = _sun_elevation_deg(bg_lat, bg_lon, s_lat_r, s_lon_now, 2.0 * 3600.0, solar_day_s)
                if not (el_now >= MIN_DAYLIGHT_EL_DEG and el_2h >= MIN_DAYLIGHT_EL_DEG):
                    dt_sun = None
                    for dt in range(300, int(solar_day_s) + 300, 300):
                        el_dt = _sun_elevation_deg(bg_lat, bg_lon, s_lat_r, s_lon_now, float(dt), solar_day_s)
                        el_nx = _sun_elevation_deg(bg_lat, bg_lon, s_lat_r, s_lon_now, float(dt + 600), solar_day_s)
                        if el_dt >= TARGET_MORNING_EL_DEG and el_nx > el_dt:
                            dt_sun = float(dt)
                            break
                    if dt_sun is None:
                        craft.abort("Failed to compute morning daylight window for Minmus BG seismic station.")
                    log.info(
                        "Minmus BG station at sun_el=%.1f deg — warping %.1f h to morning daylight.",
                        el_now,
                        dt_sun / 3600.0,
                    )
                    warp_to(ctx, ctx.sc.ut + dt_sun, lead_s=30.0, label="Minmus BG morning daylight")

                avail_dv = craft.stage_dv_ms
                if avail_dv < 25.0:
                    craft.abort(f"Insufficient Kronos 1 S2 KER dV ({avail_dv:.1f} m/s) for Minmus impact burn.")

                plan = _plan_minmus_soi_daylight_impact(ctx, bg_lat, bg_lon, IMPACT_PE_KM, avail_dv, solar_day_s)
                if plan is None:
                    craft.abort(
                        f"Could not find a sunlit Minmus impact solution within {avail_dv:.0f} m/s and {MAX_MINMUS_WAIT_S / 3600.0:.0f} h."
                    )

                burn_ut, dv_retro, imp_lat, imp_lon, miss_km, t_flt, sun_el_imp = plan
                clear_nodes(ctx)
                node = craft.vessel.control.add_node(burn_ut, prograde=-dv_retro, normal=0.0, radial=0.0)
                time.sleep(0.25)

                nodes = craft.vessel.control.nodes
                if not nodes:
                    craft.abort("Failed to create Kronos 1 S2 Minmus retrograde impact maneuver node.")
                dv_node = float(node.delta_v)
                wait_s = float(node.ut - ctx.sc.ut)
                pred_pe_km = float(node.orbit.periapsis_altitude) / 1000.0
                if dv_node <= 0.0 or dv_node > min(avail_dv + 2.0, MAX_IMPACT_DV_MS):
                    clear_nodes(ctx)
                    craft.abort(f"S2 impact node dV {dv_node:.1f} m/s outside guard [0, {min(avail_dv, MAX_IMPACT_DV_MS):.0f} m/s].")
                if wait_s < 0.0 or wait_s > MAX_MINMUS_WAIT_S:
                    clear_nodes(ctx)
                    craft.abort(f"S2 impact node wait {wait_s:.1f} s outside guard [0, {MAX_MINMUS_WAIT_S:.0f} s].")
                if pred_pe_km >= 0.0:
                    clear_nodes(ctx)
                    craft.abort(f"S2 impact node leaves positive Minmus Pe ({pred_pe_km:.1f} km) — refusing burn.")

                log.info(
                    "Executing Kronos 1 S2 sunlit Minmus BG impact burn: dV=%.1f m/s in T-%.1f min | "
                    "pred Pe=%.1f km | impact (%+.2f, %+.2f), %.1f km from '%s' (sun_el=%.1f deg).",
                    dv_node,
                    wait_s / 60.0,
                    pred_pe_km,
                    imp_lat,
                    imp_lon,
                    miss_km,
                    bg_name,
                    sun_el_imp,
                )
                res = execute_next_node(ctx, autowarp=True, wait_comms=True)
                clear_nodes(ctx)
                if not isinstance(res, Ok):
                    craft.abort(f"Kronos 1 S2 Minmus impact burn failed: {res}")

                pe_final_km = float(craft.vessel.orbit.periapsis_altitude) / 1000.0
                if pe_final_km >= 0.0:
                    craft.abort(f"Post-burn Minmus Pe is still positive ({pe_final_km:.1f} km).")
                craft.screenshot("orion_3_s2_minmus_impact_commit")
                log.info(
                    "Kronos 1 S2 committed to sunlit Minmus BG seismic impact: Pe=%.1f km | "
                    "est impact in %.1f min (~%.1f km from '%s', sun_el=%.1f deg).",
                    pe_final_km,
                    t_flt / 60.0,
                    miss_km,
                    bg_name,
                    sun_el_imp,
                )
        else:
            craft.abort(f"Unexpected SOI '{craft.body_name}' for Kronos 1 S2 disposal.")
