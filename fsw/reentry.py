"""Atmospheric reentry targeting, monitoring & parachute arming (staging is owned by the mission)."""

from __future__ import annotations

import math
import re
import time

from .bodies import body_spec
from .connection import FlightContext
from .geo import great_circle_distance_m, wrap_deg as _wrap_deg
from .log import get_logger, play_jingle
from .maneuver import clear_nodes, execute_next_node, set_smart_ass
from .outcomes import Failed, Ok, Outcome
from .payload import stow_solar_and_antennas
from .recorder import record_event, record_sample
from .science import collect_all_science
from . import warp

log = get_logger("reentry")

_KSC_KERBIN_ATMO_KM = 70.0
_CAPSULE_DESCENT_ANGLES = (180.0, 180.0, 180.0, 180.0)
SPACEPLANE_DESCENT_ANGLES: tuple[float, float, float, float] = (25.0, 25.0, 15.0, 15.0)
_SPACEPLANE_DESCENT_ANGLES = SPACEPLANE_DESCENT_ANGLES
SPACEPLANE_RIDGE_LON_DEG: float = -79.5
SPACEPLANE_GATE_ALT_KM: float = 8.0
_HIGH_ALT_CHUTE_TRIGGER_M = 15_000.0
_DEFAULT_CAPSULE_PE_KM = 24.0
_DEFAULT_CAPSULE_TARGET_LON = -66.0
_DEFAULT_SPACEPLANE_PE_KM = 34.0
_DEFAULT_SPACEPLANE_TARGET_LON = SPACEPLANE_RIDGE_LON_DEG
_DEFAULT_SPACEPLANE_TARGET_ALT_KM = SPACEPLANE_GATE_ALT_KM
_TRIM_MIN_ALT_KM = 90.0
_TRIM_MAX_DV_MS = 20.0
_TRIM_PE_MIN_KM = 25.0
_TRIM_PE_MAX_KM = 44.0
_TRIM_ERR_THRESHOLD_DEG = 1.5
_NODE_CONVERGE_DEG = 0.5
_PRE_NODE_WARP_LEAD_S = 360.0
_MIN_BURN_LEAD_S = 120.0


def _surface_distance_km(
    lat1_deg: float,
    lon1_deg: float,
    lat2_deg: float,
    lon2_deg: float,
    radius_m: float,
) -> float:
    """Return great-circle surface distance (km) on a sphere of `radius_m`."""
    return great_circle_distance_m(lat1_deg, lon1_deg, lat2_deg, lon2_deg, radius_m) / 1000.0


def _solar_day_period_s(rotational_period_s: float, body_orbital_period_s: float | None = None) -> float:
    """Return solar day duration (s) for a prograde-rotating body (Kerbin ~21,600 s)."""
    if body_orbital_period_s is not None and body_orbital_period_s > rotational_period_s:
        return 1.0 / (1.0 / rotational_period_s - 1.0 / body_orbital_period_s)
    return float(rotational_period_s)


def _predict_sun_lon_deg(sun_lon_now_deg: float, dt_s: float, solar_day_s: float) -> float:
    """Predict subsolar longitude (deg) `dt_s` seconds in the future (Sun moves westward)."""
    return _wrap_deg(sun_lon_now_deg - (360.0 / solar_day_s) * dt_s)


def _local_sun_angle_deg(target_lon_deg: float, sun_lon_deg: float) -> float:
    """Signed solar hour angle at `target_lon_deg`: -90=sunrise, 0=noon, +90=sunset, |a|>90=night."""
    return _wrap_deg(target_lon_deg - sun_lon_deg)


def _estimate_ballistic_deorbit(
    orbit_alt_m: float,
    pe_alt_m: float,
    *,
    radius_m: float = 600_000.0,
    mu: float = 3.5316e12,
    atmo_depth_m: float = 70_000.0,
    rotational_period_s: float = 21_549.425,
) -> tuple[float, float, float]:
    """Return analytical (dv_ms, flight_time_s, surface_arc_deg) for a ballistic capsule deorbit."""
    r_b = radius_m + max(atmo_depth_m + 1_000.0, orbit_alt_m)
    r_p = radius_m + pe_alt_m
    r_ei = radius_m + atmo_depth_m

    a_t = 0.5 * (r_b + r_p)
    e_t = max(1e-6, (r_b - r_p) / (r_b + r_p))
    p_t = a_t * (1.0 - e_t * e_t)

    v_circ = math.sqrt(mu / r_b)
    v_post = math.sqrt(mu * (2.0 / r_b - 1.0 / a_t))
    dv_ms = max(0.0, v_circ - v_post)

    if r_b > r_ei > r_p:
        cos_nu_ei = max(-1.0, min(1.0, (p_t / r_ei - 1.0) / e_t))
        nu_to_pe = math.acos(cos_nu_ei)
        dtheta_exo_deg = math.degrees(math.pi - nu_to_pe)
        cos_e_ei = max(-1.0, min(1.0, (1.0 - r_ei / a_t) / e_t))
        e_ei = 2.0 * math.pi - math.acos(cos_e_ei)
        m_ei = e_ei - e_t * math.sin(e_ei)
        n_t = math.sqrt(mu / (a_t ** 3))
        t_exo_s = max(0.0, (m_ei - math.pi) / n_t)
    else:
        dtheta_exo_deg = 0.0
        t_exo_s = 0.0

    pe_km = pe_alt_m / 1000.0
    atmo_frac = max(0.35, min(1.05, 0.45 + 0.011 * pe_km))
    dtheta_atmo_deg = (180.0 - dtheta_exo_deg) * atmo_frac
    t_atmo_s = max(240.0, 360.0 + 4.5 * pe_km)
    t_total_s = t_exo_s + t_atmo_s

    rot_during_flight_deg = (360.0 / rotational_period_s) * t_total_s
    surface_arc_deg = dtheta_exo_deg + dtheta_atmo_deg - rot_during_flight_deg
    return dv_ms, t_total_s, surface_arc_deg


def _retrograde_dv_for_pe(
    r_vec: tuple[float, float, float],
    v_vec: tuple[float, float, float],
    target_pe_radius_m: float,
    mu: float,
) -> float:
    """Solve exact purely-retrograde delta-v (m/s) at state (r_vec, v_vec) to hit `target_pe_radius_m`."""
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


def _plan_deorbit_window(
    lon_now_deg: float,
    target_lon_deg: float,
    surface_arc_deg: float,
    flight_time_s: float,
    orbit_period_s: float,
    rotational_period_s: float,
    sun_lon_now_deg: float,
    *,
    solar_day_s: float | None = None,
    daylight: bool = True,
    max_sun_angle_deg: float = 65.0,
    max_wait_orbits: int = 18,
    min_lead_s: float = _MIN_BURN_LEAD_S,
) -> tuple[float, int, float, bool]:
    """Select the earliest synodic deorbit burn delay matching longitude and daylight constraints.

    Returns (dt_burn_s, wait_orbits, signed_hour_angle_deg, daylight_satisfied).
    """
    orb_deg_s = 360.0 / orbit_period_s
    rot_deg_s = 360.0 / rotational_period_s
    gt_deg_s = orb_deg_s - rot_deg_s
    if gt_deg_s <= 1e-4:
        raise ValueError(
            f"Orbit period ({orbit_period_s:.0f} s) too close to or above synchronous ({rotational_period_s:.0f} s)."
        )

    synodic_period_s = 360.0 / gt_deg_s
    sol_day = float(solar_day_s) if solar_day_s is not None else rotational_period_s
    burn_lon_deg = _wrap_deg(target_lon_deg - surface_arc_deg)

    lon_at_lead = _wrap_deg(lon_now_deg + gt_deg_s * min_lead_s)
    dlon_first = (burn_lon_deg - lon_at_lead) % 360.0
    dt_first = min_lead_s + dlon_first / gt_deg_s

    best: tuple[float, float, int, float] | None = None
    limit = max(0, int(max_wait_orbits))
    for k in range(limit + 1):
        dt_k = dt_first + k * synodic_period_s
        sun_lon_land = _predict_sun_lon_deg(sun_lon_now_deg, dt_k + flight_time_s, sol_day)
        hour_ang = _local_sun_angle_deg(target_lon_deg, sun_lon_land)
        abs_ang = abs(hour_ang)
        if not daylight or abs_ang <= max_sun_angle_deg:
            return dt_k, k, hour_ang, True
        cand = (abs_ang, dt_k, k, hour_ang)
        if best is None or cand[0] < best[0]:
            best = cand

    assert best is not None
    _, dt_best, k_best, hour_best = best
    return dt_best, k_best, hour_best, False


def _configure_trajectories(
    tr,
    body,
    target_lat: float,
    target_lon: float,
    srf_frame,
    *,
    angles: tuple[float, float, float, float] = _CAPSULE_DESCENT_ANGLES,
) -> None:
    """Configure KRPC.Trajectories AoA descent profile nodes, save profile, and set surface target."""
    dp = tr.descent_profile
    aoa_mode = tr.DescentProfileMode.angle_of_attack
    for prof_node, ang in zip((dp.entry, dp.high_altitude, dp.low_altitude, dp.final_approach), angles):
        prof_node.mode = aoa_mode
        prof_node.angle = float(ang)
    save_fn = getattr(dp, "save", None)
    if callable(save_fn):
        try:
            save_fn()
        except Exception as exc:
            log.debug("Trajectories descent_profile.save() skipped: %s", exc)
    tr.always_update = True
    try:
        tgt_pos = body.surface_position(target_lat, target_lon, srf_frame)
        tr.set_target(srf_frame, tgt_pos, body)
    except Exception as exc:
        log.debug("Trajectories set_target skipped: %s", exc)


def _extract_altitude_crossing(
    patch,
    body,
    srf_frame,
    target_alt_m: float,
) -> tuple[float, float, float] | None:
    """Interpolate the descending `(lat_deg, lon_deg, ut)` crossing at `target_alt_m` from `patch.atmospheric_trajectory`."""
    try:
        traj = patch.atmospheric_trajectory(srf_frame)
    except Exception as exc:
        log.debug("Trajectories atmospheric_trajectory() failed: %s", exc)
        return None
    if not isinstance(traj, (list, tuple)) or len(traj) < 2:
        return None

    radius_m = float(body.equatorial_radius)
    crossing: tuple[tuple[float, float, float], float] | None = None
    prev: tuple[float, float, float, float, float] | None = None

    for pt in traj:
        if not isinstance(pt, (list, tuple)) or len(pt) != 4:
            return None
        ut_raw, x_raw, y_raw, z_raw = pt
        if not all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in (ut_raw, x_raw, y_raw, z_raw)):
            return None
        ut = float(ut_raw)
        x, y, z = float(x_raw), float(y_raw), float(z_raw)
        alt_m = math.sqrt(x * x + y * y + z * z) - radius_m
        if prev is not None:
            ut0, x0, y0, z0, alt0 = prev
            if alt0 >= target_alt_m >= alt_m and alt0 > alt_m:
                frac = max(0.0, min(1.0, (alt0 - target_alt_m) / (alt0 - alt_m)))
                pos = (
                    x0 + frac * (x - x0),
                    y0 + frac * (y - y0),
                    z0 + frac * (z - z0),
                )
                crossing = (pos, ut0 + frac * (ut - ut0))
        prev = (ut, x, y, z, alt_m)

    if crossing is None:
        return None
    cross_pos, cross_ut = crossing
    try:
        lat = float(body.latitude_at_position(cross_pos, srf_frame))
        lon = float(body.longitude_at_position(cross_pos, srf_frame))
        return lat, lon, cross_ut
    except Exception as exc:
        log.debug("Trajectories altitude crossing decode failed: %s", exc)
        return None


def _query_live_altitude_crossing(
    tr,
    body,
    srf_frame,
    *,
    target_alt_km: float = SPACEPLANE_GATE_ALT_KM,
) -> tuple[float, float, float] | None:
    """Read the live `(lat_deg, lon_deg, ut)` crossing at `target_alt_km` from the active Trajectories patch."""
    try:
        patch = tr.impact_patch()
    except Exception as exc:
        log.debug("Trajectories live impact_patch() failed: %s", exc)
        return None
    if patch is None:
        return None
    try:
        if patch.body.name != body.name:
            return None
    except Exception:
        return None
    return _extract_altitude_crossing(patch, body, srf_frame, float(target_alt_km) * 1000.0)


def _query_trajectories_impact(
    tr,
    body,
    srf_frame,
    *,
    ref_ut: float,
    max_flight_s: float,
    settle_s: float = 0.35,
    target_alt_km: float = 0.0,
) -> tuple[float, float, float] | None:
    """Refresh Trajectories and return `(lat_deg, lon_deg, ut)` at `target_alt_km` (falling back to surface impact)."""
    try:
        tr.update_trajectory()
    except Exception:
        pass
    if settle_s > 0.0:
        time.sleep(settle_s)
    try:
        pos = tr.impact_position(srf_frame)
        patch = tr.impact_patch()
    except Exception as exc:
        log.debug("Trajectories impact query failed: %s", exc)
        return None
    if patch is None:
        return None
    try:
        if patch.body.name != body.name:
            return None
        end_ut = float(patch.end_ut)
        if end_ut <= ref_ut or (end_ut - ref_ut) > max_flight_s:
            return None
    except Exception as exc:
        log.debug("Trajectories patch validation failed: %s", exc)
        return None

    if target_alt_km > 0.0:
        gate_hit = _extract_altitude_crossing(patch, body, srf_frame, float(target_alt_km) * 1000.0)
        if gate_hit is not None and gate_hit[2] > ref_ut:
            return gate_hit

    if pos is None:
        return None
    try:
        lat = float(body.latitude_at_position(pos, srf_frame))
        lon = float(body.longitude_at_position(pos, srf_frame))
        return lat, lon, end_ut
    except Exception as exc:
        log.debug("Trajectories impact decode failed: %s", exc)
        return None


def _surface_lon_at_ut(orbit, body, srf_frame, ut_now: float, target_ut: float) -> float:
    """Predict the body-fixed surface longitude under `orbit` at `target_ut`."""
    pos_frozen = orbit.position_at(target_ut, srf_frame)
    lon_frozen = float(body.longitude_at_position(pos_frozen, srf_frame))
    rot_deg_s = 360.0 / float(body.rotational_period)
    return _wrap_deg(lon_frozen - rot_deg_s * (target_ut - ut_now))


def _node_retro_dv_at_ut(orbit, non_rot_frame, ut_burn: float, target_pe_radius_m: float, mu: float) -> float:
    """Return exact retrograde delta-v (m/s) at `ut_burn` to set periapsis to `target_pe_radius_m`."""
    r_vec = orbit.position_at(ut_burn, non_rot_frame)
    v_vec = orbit.velocity_at(ut_burn, non_rot_frame)
    return _retrograde_dv_for_pe(r_vec, v_vec, target_pe_radius_m, mu)


def deorbit_to_ksc(
    ctx: FlightContext,
    *,
    pe_km: float | None = None,
    target_lat: float = -0.05,
    target_lon: float | None = None,
    target_alt_km: float | None = None,
    sm_sep_bias_deg: float | None = None,
    profile: str = "capsule",
    descent_angles: tuple[float, float, float, float] | None = None,
    daylight: bool = True,
    max_sun_angle_deg: float = 65.0,
    max_wait_orbits: int = 18,
    autowarp: bool = True,
    wait_comms: bool = True,
) -> Outcome:
    """Plan and execute a daylight, KSC-targeted Kerbin deorbit burn via KRPC.Trajectories and MechJeb.

    `profile='capsule'` (default) uses ballistic 180 deg AoA and defaults to Pe 24 km, lon -66.0 deg
    (open KSC eastern ocean, clear of mountains/Island Airfield), surface impact (0 km), and 0.0 deg bias.
    `profile='spaceplane'` uses flat lifting AoA `SPACEPLANE_DESCENT_ANGLES` `(25, 25, 15, 15)` deg and
    defaults to Pe 34 km, KSC western ridge crossing at alt 8.0 km / lon -79.5 deg, and 0.0 deg bias.
    """
    ctx.require_flight(require_mechjeb=True)

    prof = profile.strip().lower()
    if prof not in ("capsule", "spaceplane"):
        return Failed(reason=f"Unknown deorbit profile '{profile}' (expected 'capsule' or 'spaceplane').")
    if descent_angles is not None:
        if len(descent_angles) != 4:
            return Failed(reason=f"descent_angles must have 4 values (entry, high, low, final), got {len(descent_angles)}.")
        profile_angles = tuple(float(a) for a in descent_angles)
    else:
        profile_angles = SPACEPLANE_DESCENT_ANGLES if prof == "spaceplane" else _CAPSULE_DESCENT_ANGLES
    if prof == "spaceplane":
        effective_pe_km = _DEFAULT_SPACEPLANE_PE_KM if pe_km is None else float(pe_km)
        effective_target_lon = _DEFAULT_SPACEPLANE_TARGET_LON if target_lon is None else float(target_lon)
        effective_target_alt_km = _DEFAULT_SPACEPLANE_TARGET_ALT_KM if target_alt_km is None else max(0.0, float(target_alt_km))
    else:
        effective_pe_km = _DEFAULT_CAPSULE_PE_KM if pe_km is None else float(pe_km)
        effective_target_lon = _DEFAULT_CAPSULE_TARGET_LON if target_lon is None else float(target_lon)
        effective_target_alt_km = 0.0 if target_alt_km is None else max(0.0, float(target_alt_km))
    effective_bias_deg = 0.0 if sm_sep_bias_deg is None else float(sm_sep_bias_deg)

    v = ctx.vessel
    orbit = v.orbit
    body = orbit.body
    if body.name != "Kerbin":
        return Failed(reason=f"deorbit_to_ksc requires Kerbin orbit (currently around {body.name}).")
    if orbit.eccentricity >= 1.0:
        return Failed(reason=f"Vessel is on an escape trajectory (e={orbit.eccentricity:.2f}); capture first.")

    pe_now_km = orbit.periapsis_altitude / 1000.0
    if pe_now_km <= _KSC_KERBIN_ATMO_KM:
        return Failed(reason=f"Vessel is not in stable Kerbin orbit (Pe {pe_now_km:.1f} km <= 70.0 km).")
    if not (0.0 <= effective_pe_km < _KSC_KERBIN_ATMO_KM):
        return Failed(reason=f"Target periapsis {effective_pe_km:.1f} km must be within [0, 70) km.")

    inc_deg = math.degrees(float(orbit.inclination))
    if inc_deg > 90.0:
        return Failed(reason=f"Retrograde Kerbin orbit (inc {inc_deg:.1f} deg) is not supported.")
    if inc_deg > 15.0:
        log.warning(
            "Orbit inclination %.1f deg > 15 deg — cross-track latitude at KSC may miss target_lat (%+.2f deg).",
            inc_deg,
            target_lat,
        )

    srf_frame = body.reference_frame
    non_rot_frame = body.non_rotating_reference_frame
    radius_m = float(body.equatorial_radius)
    mu = float(body.gravitational_parameter)
    atmo_m = float(body.atmosphere_depth)
    rot_period_s = float(body.rotational_period)
    body_orb_period_s = float(body.orbit.period) if body.orbit is not None else None
    solar_day_s = _solar_day_period_s(rot_period_s, body_orb_period_s)
    orbit_period_s = float(orbit.period)
    orb_deg_s = 360.0 / orbit_period_s
    rot_deg_s = 360.0 / rot_period_s
    gt_deg_s = orb_deg_s - rot_deg_s
    if gt_deg_s <= 1e-4:
        return Failed(reason=f"Orbit period ({orbit_period_s:.0f} s) too high for synodic KSC phasing.")
    synodic_period_s = 360.0 / gt_deg_s

    mean_alt_m = max(atmo_m + 1_000.0, float(orbit.semi_major_axis) - radius_m)
    est_dv_ms, flight_time_s, surface_arc_deg = _estimate_ballistic_deorbit(
        mean_alt_m,
        effective_pe_km * 1000.0,
        radius_m=radius_m,
        mu=mu,
        atmo_depth_m=atmo_m,
        rotational_period_s=rot_period_s,
    )

    sun = ctx.sc.bodies["Sun"]
    sun_lon_now = float(body.longitude_at_position(sun.position(srf_frame), srf_frame))
    lon_now = float(v.flight(srf_frame).longitude)

    aim_lon = _wrap_deg(effective_target_lon + effective_bias_deg)
    dt_burn_s, wait_orbits, est_hour_ang, daylight_ok = _plan_deorbit_window(
        lon_now,
        aim_lon,
        surface_arc_deg,
        flight_time_s,
        orbit_period_s,
        rot_period_s,
        sun_lon_now,
        solar_day_s=solar_day_s,
        daylight=daylight,
        max_sun_angle_deg=max_sun_angle_deg,
        max_wait_orbits=max_wait_orbits,
        min_lead_s=_MIN_BURN_LEAD_S,
    )

    if daylight and not daylight_ok:
        log.warning(
            "No KSC daylight pass <= %.0f deg within %d orbit(s); using best-lit pass (sun angle %.1f deg, orbit +%d).",
            max_sun_angle_deg,
            max_wait_orbits,
            abs(est_hour_ang),
            wait_orbits,
        )
    else:
        log.info(
            "%sKSC deorbit window in %.1f min (orbit +%d): target (lat %+.2f, lon %+.2f), est. sun angle %.1f deg (hour %+.1f deg).",
            "Daylight " if daylight else "",
            dt_burn_s / 60.0,
            wait_orbits,
            target_lat,
            effective_target_lon,
            abs(est_hour_ang),
            est_hour_ang,
        )

    can_warp = autowarp and getattr(ctx, "autowarp", True)
    ut_burn_est = float(ctx.sc.ut) + dt_burn_s
    if can_warp and dt_burn_s > _PRE_NODE_WARP_LEAD_S + 15.0:
        warp.warp_to(
            ctx,
            ut_burn_est,
            lead_s=_PRE_NODE_WARP_LEAD_S,
            label="KSC daylight deorbit window" if daylight else "KSC deorbit window",
        )

    # Re-read live state after warp and refine analytical burn UT using exact Keplerian position.
    v = ctx.vessel
    orbit = v.orbit
    ut_now = float(ctx.sc.ut)
    burn_lon_deg = _wrap_deg(aim_lon - surface_arc_deg)
    ut_burn = max(ut_now + _MIN_BURN_LEAD_S, ut_burn_est)
    for _ in range(3):
        lon_pred = _surface_lon_at_ut(orbit, body, srf_frame, ut_now, ut_burn)
        dlon_err = _wrap_deg(burn_lon_deg - lon_pred)
        ut_burn += dlon_err / gt_deg_s
        if abs(dlon_err) < 0.2:
            break
    if ut_burn < ut_now + 75.0:
        ut_burn += synodic_period_s

    target_pe_radius_m = radius_m + effective_pe_km * 1000.0
    dv_ms = _node_retro_dv_at_ut(orbit, non_rot_frame, ut_burn, target_pe_radius_m, mu)
    if dv_ms <= 0.1:
        dv_ms = est_dv_ms

    tr = getattr(ctx.conn, "trajectories", None)
    use_traj = bool(tr is not None and tr.available)
    max_single_pass_s = orbit_period_s * 1.15
    node_impact: tuple[float, float, float] | None = None
    post_impact: tuple[float, float, float] | None = None

    clear_nodes(ctx)
    node = v.control.add_node(ut_burn, prograde=-dv_ms, normal=0.0, radial=0.0)

    def _converge_traj_node(
        start_ut: float,
        start_dv: float,
        init_impact: tuple[float, float, float],
    ) -> tuple[float, float, tuple[float, float, float]]:
        cur_ut = start_ut
        cur_dv = start_dv
        cur_imp = init_impact
        bumped_orbit = False
        for itr in range(6):
            imp_lat, imp_lon, _ = cur_imp
            err_east = _wrap_deg(imp_lon - aim_lon)
            log.debug(
                "Trajectories node iter %d: ut=%.1f (T-%.0fs) dV=%.1f m/s -> imp (%+.2f, %+.2f), err_east=%+.2f deg",
                itr,
                cur_ut,
                cur_ut - float(ctx.sc.ut),
                cur_dv,
                imp_lat,
                imp_lon,
                err_east,
            )
            if abs(err_east) <= _NODE_CONVERGE_DEG:
                break
            step_s = max(-0.35 * synodic_period_s, min(0.35 * synodic_period_s, -err_east / gt_deg_s))
            cand_ut = cur_ut + step_s
            min_allowed_ut = float(ctx.sc.ut) + 60.0
            if cand_ut < min_allowed_ut:
                if not bumped_orbit and (min_allowed_ut - cand_ut) > 20.0:
                    cand_ut += synodic_period_s
                    bumped_orbit = True
                else:
                    cand_ut = min_allowed_ut
            cur_ut = cand_ut
            cur_dv = _node_retro_dv_at_ut(v.orbit, non_rot_frame, cur_ut, target_pe_radius_m, mu)
            node.ut = cur_ut
            node.prograde = -cur_dv
            refined = _query_trajectories_impact(
                tr,
                body,
                srf_frame,
                ref_ut=cur_ut,
                max_flight_s=max_single_pass_s,
                settle_s=0.35,
                target_alt_km=effective_target_alt_km,
            )
            if refined is None:
                break
            cur_imp = refined
        return cur_ut, cur_dv, cur_imp

    try:
        if use_traj:
            _configure_trajectories(tr, body, target_lat, aim_lon, srf_frame, angles=profile_angles)
            node_impact = _query_trajectories_impact(
                tr,
                body,
                srf_frame,
                ref_ut=ut_burn,
                max_flight_s=max_single_pass_s,
                settle_s=0.4,
                target_alt_km=effective_target_alt_km,
            )
            if node_impact is None:
                node_impact = _query_trajectories_impact(
                    tr,
                    body,
                    srf_frame,
                    ref_ut=ut_burn,
                    max_flight_s=max_single_pass_s,
                    settle_s=0.45,
                    target_alt_km=effective_target_alt_km,
                )

            if node_impact is not None:
                ut_burn, dv_ms, node_impact = _converge_traj_node(ut_burn, dv_ms, node_impact)

                # Post-solve daylight re-check at solved impact UT; shift ±1 synodic orbit and re-solve once if needed.
                if daylight:
                    sun_lon_solve = float(body.longitude_at_position(sun.position(srf_frame), srf_frame))
                    ut_check = float(ctx.sc.ut)
                    solved_imp_ut = node_impact[2]
                    solved_sun_lon = _predict_sun_lon_deg(sun_lon_solve, max(0.0, solved_imp_ut - ut_check), solar_day_s)
                    solved_sun_ang = abs(_local_sun_angle_deg(effective_target_lon, solved_sun_lon))
                    if solved_sun_ang > max_sun_angle_deg:
                        best_shift: int | None = None
                        best_ang = solved_sun_ang
                        for shift in (-1, 1):
                            cand_ut = ut_burn + shift * synodic_period_s
                            if cand_ut < ut_check + 60.0:
                                continue
                            cand_imp_ut = solved_imp_ut + shift * synodic_period_s
                            cand_sun_lon = _predict_sun_lon_deg(
                                sun_lon_solve, max(0.0, cand_imp_ut - ut_check), solar_day_s
                            )
                            cand_ang = abs(_local_sun_angle_deg(effective_target_lon, cand_sun_lon))
                            if cand_ang < best_ang:
                                best_ang = cand_ang
                                best_shift = shift
                        if best_shift is not None:
                            prev_ut, prev_dv, prev_imp = ut_burn, dv_ms, node_impact
                            log.info(
                                "Post-solve daylight re-check: solved sun angle %.1f deg > %.0f deg — shifting %+d synodic orbit (est. %.1f deg) and re-solving.",
                                solved_sun_ang,
                                max_sun_angle_deg,
                                best_shift,
                                best_ang,
                            )
                            shifted_ut = ut_burn + best_shift * synodic_period_s
                            shifted_dv = _node_retro_dv_at_ut(v.orbit, non_rot_frame, shifted_ut, target_pe_radius_m, mu)
                            if shifted_dv <= 0.1:
                                shifted_dv = dv_ms
                            node.ut = shifted_ut
                            node.prograde = -shifted_dv
                            shifted_imp = _query_trajectories_impact(
                                tr,
                                body,
                                srf_frame,
                                ref_ut=shifted_ut,
                                max_flight_s=max_single_pass_s,
                                settle_s=0.45,
                                target_alt_km=effective_target_alt_km,
                            )
                            if shifted_imp is not None:
                                ut_burn, dv_ms, node_impact = _converge_traj_node(shifted_ut, shifted_dv, shifted_imp)
                            else:
                                ut_burn, dv_ms, node_impact = prev_ut, prev_dv, prev_imp
                                node.ut = ut_burn
                                node.prograde = -dv_ms

                imp_lat, imp_lon, _ = node_impact
                dist_km = _surface_distance_km(imp_lat, imp_lon, target_lat, aim_lon, radius_m)
                log.info(
                    "Planned Trajectories deorbit node (%s): dV %.1f m/s at T-%.0f s (Pe %.1f km) | Aim (%+.2f, %+.2f), %.1f km from aimpoint (SM bias %+.1f deg).",
                    prof,
                    dv_ms,
                    ut_burn - float(ctx.sc.ut),
                    node.orbit.periapsis_altitude / 1000.0,
                    imp_lat,
                    imp_lon,
                    dist_km,
                    effective_bias_deg,
                )
            else:
                log.info(
                    "Trajectories reported no pre-burn node impact — using analytical node (dV %.1f m/s at T-%.0f s, Pe %.1f km) + post-burn trim.",
                    dv_ms,
                    ut_burn - float(ctx.sc.ut),
                    node.orbit.periapsis_altitude / 1000.0,
                )
        else:
            log.info(
                "KRPC.Trajectories unavailable — planned analytical deorbit node (dV %.1f m/s at T-%.0f s, Pe %.1f km, burn lon %+.1f deg).",
                dv_ms,
                ut_burn - float(ctx.sc.ut),
                node.orbit.periapsis_altitude / 1000.0,
                burn_lon_deg,
            )

        res = execute_next_node(ctx, autowarp=autowarp, wait_comms=wait_comms)
        clear_nodes(ctx)
        if not isinstance(res, Ok):
            return res

        # Post-burn live Trajectories verification & optional <= 20 m/s trim while still above 90 km.
        if use_traj:
            v = ctx.vessel
            time.sleep(0.3)
            post_impact = _query_trajectories_impact(
                tr,
                body,
                srf_frame,
                ref_ut=float(ctx.sc.ut),
                max_flight_s=max_single_pass_s,
                settle_s=0.5,
                target_alt_km=effective_target_alt_km,
            )
            alt_now_km = float(v.flight().mean_altitude) / 1000.0
            if post_impact is not None and alt_now_km >= _TRIM_MIN_ALT_KM:
                imp_lat, imp_lon, imp_ut = post_impact
                err_east = _wrap_deg(imp_lon - aim_lon)
                if abs(err_east) > _TRIM_ERR_THRESHOLD_DEG and (imp_ut - float(ctx.sc.ut)) > 180.0:
                    trim_pe_min = max(15.0, min(_TRIM_PE_MIN_KM, effective_pe_km - 5.0))
                    trim_pe_max = min(48.0, max(_TRIM_PE_MAX_KM, effective_pe_km + 5.0))
                    trim_ut = float(ctx.sc.ut) + 50.0
                    # Estimate conservative trim (~0.5 m/s per deg); negative = retrograde (shifts west).
                    trim_dv = max(-_TRIM_MAX_DV_MS, min(_TRIM_MAX_DV_MS, -err_east * 0.5))
                    trim_node = v.control.add_node(trim_ut, prograde=trim_dv, normal=0.0, radial=0.0)

                    # Clamp trim dV so post-trim periapsis stays safely within [trim_pe_min, trim_pe_max] km.
                    for _ in range(8):
                        cand_pe_km = float(trim_node.orbit.periapsis_altitude) / 1000.0
                        if trim_pe_min <= cand_pe_km <= trim_pe_max:
                            break
                        trim_dv *= 0.5
                        trim_node.prograde = trim_dv

                    # Wait for KSP patched-conics & Trajectories background thread to refresh after adding trim node.
                    time.sleep(0.3)
                    prev_dv = 0.0
                    prev_err = err_east
                    for _ in range(3):
                        cand_imp = None
                        cand_err = prev_err
                        for _poll in range(3):
                            cand_imp = _query_trajectories_impact(
                                tr,
                                body,
                                srf_frame,
                                ref_ut=trim_ut,
                                max_flight_s=max_single_pass_s,
                                settle_s=0.45,
                                target_alt_km=effective_target_alt_km,
                            )
                            if cand_imp is None:
                                continue
                            cand_err = _wrap_deg(cand_imp[1] - aim_lon)
                            if abs(cand_err - prev_err) >= 0.05:
                                break
                        if cand_imp is None or abs(cand_err - prev_err) < 0.05:
                            break
                        if abs(cand_err) <= _NODE_CONVERGE_DEG:
                            break
                        slope = (cand_err - prev_err) / (trim_dv - prev_dv) if abs(trim_dv - prev_dv) > 1e-3 else 0.0
                        if slope < 0.05:
                            break
                        next_dv = max(-_TRIM_MAX_DV_MS, min(_TRIM_MAX_DV_MS, trim_dv - cand_err / slope))
                        prev_dv, prev_err = trim_dv, cand_err
                        trim_dv = next_dv
                        trim_node.prograde = trim_dv
                        cand_pe_km = float(trim_node.orbit.periapsis_altitude) / 1000.0
                        if cand_pe_km < trim_pe_min or cand_pe_km > trim_pe_max:
                            trim_dv = prev_dv
                            trim_node.prograde = trim_dv
                            break
                        time.sleep(0.2)

                    final_pe_km = float(trim_node.orbit.periapsis_altitude) / 1000.0
                    if abs(trim_dv) >= 0.5 and trim_pe_min <= final_pe_km <= trim_pe_max:
                        if float(trim_node.time_to) < 30.0:
                            trim_node.ut = float(ctx.sc.ut) + 45.0
                        log.info(
                            "Post-deorbit Trajectories trim: %+.1f m/s (err %+.2f deg, Pe %.1f -> %.1f km).",
                            trim_dv,
                            err_east,
                            v.orbit.periapsis_altitude / 1000.0,
                            final_pe_km,
                        )
                        trim_res = execute_next_node(ctx, autowarp=autowarp, wait_comms=wait_comms)
                        clear_nodes(ctx)
                        if not isinstance(trim_res, Ok):
                            return trim_res
                        time.sleep(0.3)
                        post_impact = _query_trajectories_impact(
                            tr,
                            body,
                            srf_frame,
                            ref_ut=float(ctx.sc.ut),
                            max_flight_s=max_single_pass_s,
                            settle_s=0.5,
                            target_alt_km=effective_target_alt_km,
                        )
                    else:
                        clear_nodes(ctx)
    finally:
        clear_nodes(ctx)
        if use_traj:
            try:
                tr.always_update = False
            except Exception:
                pass

    v = ctx.vessel
    final_pe_km = float(v.orbit.periapsis_altitude) / 1000.0
    record_sample(ctx, "reentry", force=True, srf_frame=srf_frame)
    record_event(ctx, "reentry", f"Deorbit Complete (Pe {final_pe_km:.1f} km)", srf_frame=srf_frame)
    sun_lon_post = float(body.longitude_at_position(sun.position(srf_frame), srf_frame))
    impact = post_impact or node_impact
    if impact is not None:
        imp_lat, imp_lon, imp_ut = impact
        dt_to_imp = max(0.0, imp_ut - float(ctx.sc.ut))
        sun_lon_imp = _predict_sun_lon_deg(sun_lon_post, dt_to_imp, solar_day_s)
        sun_ang = abs(_local_sun_angle_deg(effective_target_lon, sun_lon_imp))
        dist_km = _surface_distance_km(imp_lat, imp_lon, target_lat, aim_lon, radius_m)
        light = "daylight" if sun_ang <= max_sun_angle_deg else ("twilight" if sun_ang <= 90.0 else "night")
        log.info(
            "Deorbit complete (%s): Pe %.1f km | Aim (lat %+.2f, lon %+.2f, SM bias %+.1f deg), %.1f km from aimpoint | KSC sun angle %.1f deg (%s).",
            prof,
            final_pe_km,
            imp_lat,
            imp_lon,
            effective_bias_deg,
            dist_km,
            sun_ang,
            light,
        )
        return Ok(
            detail=f"Pe {final_pe_km:.1f} km | impact ({imp_lat:+.2f}, {imp_lon:+.2f}), {dist_km:.1f} km | sun {sun_ang:.0f} deg"
        )

    sun_lon_imp = _predict_sun_lon_deg(sun_lon_post, flight_time_s, solar_day_s)
    sun_ang = abs(_local_sun_angle_deg(effective_target_lon, sun_lon_imp))
    light = "daylight" if sun_ang <= max_sun_angle_deg else ("twilight" if sun_ang <= 90.0 else "night")
    log.info(
        "Deorbit complete: Pe %.1f km | Analytical target (lat %+.2f, lon %+.2f) | Est. sun angle %.1f deg (%s).",
        final_pe_km,
        target_lat,
        effective_target_lon,
        sun_ang,
        light,
    )
    return Ok(detail=f"Pe {final_pe_km:.1f} km | target ({target_lat:+.2f}, {effective_target_lon:+.2f}) | sun {sun_ang:.0f} deg")


def lock_sas_retrograde(ctx: FlightContext, settle_s: float = 4.0, retract_antennas: bool = True) -> None:
    """Lock onboard stock SAS Retrograde (survives plasmaBlackout) and retract deployable antennas."""
    log.info("Locking onboard SAS Retrograde before separation.")
    set_smart_ass(ctx, "off")
    v = ctx.vessel
    v.control.sas = True
    time.sleep(0.3)
    try:
        v.control.sas_mode = ctx.sc.SASMode.retrograde
    except Exception:
        set_smart_ass(ctx, "surface_retrograde")
    time.sleep(settle_s)

    if retract_antennas:
        stow_solar_and_antennas(ctx, retract_panels=False, retract_antennas=True, close_bays=True)
        time.sleep(0.5)


def _is_realchute(chute) -> bool:
    """Return True if this kRPC Parachute wraps a RealChuteModule part."""
    try:
        return any(m.name == "RealChuteModule" for m in chute.part.modules)
    except Exception:
        return False


def _parse_float_token(raw: object) -> float | None:
    if isinstance(raw, (int, float)) and not isinstance(raw, bool):
        val = float(raw)
        return val if math.isfinite(val) else None
    if isinstance(raw, str):
        m = re.search(r"[-+]?\d+(?:\.\d+)?", raw)
        if m:
            try:
                val = float(m.group(0))
                return val if math.isfinite(val) else None
            except ValueError:
                return None
    return None


def _realchute_cfg_trigger_alts(cfg: object) -> list[float]:
    """Extract altitude trigger values (m) from a RealChuteModule ConfigNode or string config."""
    alts: list[float] = []
    if cfg is None:
        return alts

    # 1. kRPC SpaceCenter.ConfigNode (find_nodes / nodes / get_value / values).
    find_nodes = getattr(cfg, "find_nodes", None)
    if callable(find_nodes):
        try:
            para_nodes = list(find_nodes("PARACHUTE") or ())
        except Exception:
            para_nodes = []
        target_nodes = para_nodes if para_nodes else [cfg]
        for node in target_nodes:
            min_is_p = False
            min_dep: float | None = None
            get_val = getattr(node, "get_value", None)
            if callable(get_val):
                try:
                    raw_p = get_val("minIsPressure")
                    if raw_p is not None and str(raw_p).strip().lower() == "true":
                        min_is_p = True
                except Exception:
                    pass
                try:
                    min_dep = _parse_float_token(get_val("minDeployment"))
                except Exception:
                    pass
            if min_dep is None:
                raw_vals = getattr(node, "values", None)
                if isinstance(raw_vals, dict):
                    for k, v in raw_vals.items():
                        kl = str(k).strip().lower()
                        if kl == "minispressure" and str(v).strip().lower() == "true":
                            min_is_p = True
                        elif kl == "mindeployment":
                            min_dep = _parse_float_token(v)
            if min_is_p:
                alts.append(0.0)
            elif min_dep is not None:
                alts.append(min_dep)
        return alts

    # 2. Raw text config (e.g. unit-test fixtures or stringified ConfigNode).
    if isinstance(cfg, str) and cfg.strip():
        blocks = re.findall(r"PARACHUTE\s*\{([^}]*)\}", cfg, re.I | re.S)
        chunks = blocks if blocks else [cfg]
        for chunk in chunks:
            m_p = re.search(r"minIsPressure\s*=\s*(\S+)", chunk, re.I)
            if m_p and m_p.group(1).strip().lower() == "true":
                alts.append(0.0)
                continue
            m_d = re.search(r"minDeployment\s*=\s*([0-9.eE+-]+)", chunk, re.I)
            if m_d:
                parsed = _parse_float_token(m_d.group(1))
                if parsed is not None:
                    alts.append(parsed)
    return alts


def _realchute_max_trigger_alt_m(chute) -> float | None:
    """Return max altitude pre-deploy trigger (m) across canopies on a RealChute part, or None if unavailable."""
    if not _is_realchute(chute):
        return None
    modules = list(getattr(getattr(chute, "part", None), "modules", ()) or ())
    rc_mods = [m for m in modules if getattr(m, "name", "") in ("RealChuteModule", "ProceduralChute")]

    field_alts: list[float] = []
    field_min_is_p = False
    saw_drogue_or_combo = False

    for mod in rc_mods:
        for fld in getattr(mod, "field_list", ()) or ():
            fname = str(getattr(fld, "name", "") or "").lower()
            fgui = str(getattr(fld, "gui_name", "") or "").lower()
            fval = str(getattr(fld, "value", "") or "").strip()
            fval_l = fval.lower()
            if "minispressure" in fname or "min is pressure" in fgui:
                if getattr(fld, "bool_value", False) is True or fval_l == "true":
                    field_min_is_p = True
            elif "mindeployment" in fname or "min deployment" in fgui or "minimum deployment alt" in fgui:
                for tok in re.findall(r"\d+(?:\.\d+)?", fval):
                    parsed = _parse_float_token(tok)
                    if parsed is not None:
                        field_alts.append(parsed)
                if not field_alts:
                    for attr in ("double_value", "float_value", "int_value"):
                        parsed = _parse_float_token(getattr(fld, attr, None))
                        if parsed is not None:
                            field_alts.append(parsed)
                            break
            if any(k in fname or k in fgui for k in ("canop", "case", "type", "chute", "secondary")):
                if any(tok in fval_l for tok in ("drogue", "combo", "dual")):
                    saw_drogue_or_combo = True
                elif "secondarychute" in fname and (getattr(fld, "bool_value", False) is True or fval_l == "true"):
                    saw_drogue_or_combo = True

    if field_alts:
        return 0.0 if field_min_is_p else max(field_alts)

    cfg_alts: list[float] = []
    for mod in rc_mods:
        if getattr(mod, "name", "") == "RealChuteModule":
            cfg_alts.extend(_realchute_cfg_trigger_alts(getattr(mod, "config", None)))
    if cfg_alts:
        return max(cfg_alts)

    if saw_drogue_or_combo:
        return 30_000.0
    return None


def _has_high_alt_realchute_trigger(
    chute,
    *,
    max_trigger_alt_m: float = _HIGH_ALT_CHUTE_TRIGGER_M,
) -> bool:
    """Return True if `chute` is a RealChute with any canopy trigger altitude >= `max_trigger_alt_m` (15 km)."""
    trig_m = _realchute_max_trigger_alt_m(chute)
    return trig_m is not None and trig_m >= float(max_trigger_alt_m)


def _is_chute_cut(chute) -> bool:
    """Return True if this parachute has already been cut (spent)."""
    try:
        return str(chute.state.name) == "cut"
    except Exception:
        return False


def _deploy_altitude_m(chute, default: float = 1000.0, *, body_name: str | None = None) -> float:
    """Return full-deploy altitude (m), avoiding CheckStock() RemoteError on RealChutes."""
    if _is_realchute(chute):
        spec = body_spec(body_name) if body_name else None
        if spec is not None and spec.chute_deploy_m is not None:
            return spec.chute_deploy_m
        return 2600.0
    try:
        return float(chute.deploy_altitude)
    except Exception:
        return default


def _arm_parachute(chute) -> bool:
    """Arm a stock or RealChute parachute and return True if it is now armed or deployed."""
    if _is_chute_cut(chute):
        return False
    if chute.armed or chute.deployed:
        return True
    if not _is_realchute(chute):
        chute.arm()
        return bool(chute.armed or chute.deployed)

    # RealChute with autoArm=True disables GUIArm/ActionArm; Deploy() auto-arms until safe/minDeployment.
    try:
        chute.deploy()
        time.sleep(0.2)
    except Exception as exc:
        log.warning("RealChute deploy() failed on %s: %s", chute.part.title, exc)
    if chute.armed or chute.deployed:
        return True

    for mod in chute.part.modules:
        if mod.name != "RealChuteModule":
            continue
        for act in mod.action_list:
            if act.name == "ActionDeploy":
                try:
                    act.activated = True
                except Exception as exc:
                    log.warning("RealChute ActionDeploy failed on %s: %s", chute.part.title, exc)
                if chute.armed or chute.deployed:
                    return True
        for ev in mod.event_list:
            if ev.name == "GUIDeploy" and ev.active:
                try:
                    ev.trigger()
                except Exception as exc:
                    log.warning("RealChute GUIDeploy failed on %s: %s", chute.part.title, exc)
                if chute.armed or chute.deployed:
                    return True
    return bool(chute.armed or chute.deployed)


def arm_parachutes(
    ctx: FlightContext,
    *,
    part_name: str | None = None,
    skip_high_alt_triggers: bool = False,
    max_trigger_alt_m: float = _HIGH_ALT_CHUTE_TRIGGER_M,
) -> int:
    """Arm stock/RealChute parachutes on the active vessel (optional `part_name` & high-altitude RealChute skip)."""
    chutes = [
        c for c in ctx.vessel.parts.parachutes
        if not _is_chute_cut(c) and (part_name is None or c.part.name == part_name)
    ]
    if skip_high_alt_triggers:
        safe_chutes = []
        for c in chutes:
            if _has_high_alt_realchute_trigger(c, max_trigger_alt_m=max_trigger_alt_m):
                log.info(
                    "Skipping orbital pre-arm on %s (RealChute trigger >= %.0f m — will arm safely below 15 km & 450 m/s).",
                    getattr(getattr(c, "part", None), "title", part_name or "RealChute"),
                    max_trigger_alt_m,
                )
            else:
                safe_chutes.append(c)
        chutes = safe_chutes
    armed = sum(1 for c in chutes if _arm_parachute(c))
    if chutes:
        label = f" ({part_name})" if part_name else ""
        log.info("Armed %d/%d parachute(s)%s.", armed, len(chutes), label)
        if armed > 0:
            record_event(ctx, "reentry", f"Chutes Armed ({armed}/{len(chutes)})")
    return armed


def reenter_and_land(
    ctx: FlightContext,
    collect_science: bool = True,
    arm_chutes_alt_km: float = 15.0,
) -> None:
    """Collect science, arm stock/RealChute parachutes at safe speed, and wait for touchdown/splashdown."""
    ctx.require_flight(require_mechjeb=False)

    if collect_science:
        log.info("Collecting vessel science into Return/Storage Unit.")
        collect_all_science(ctx.vessel)

    body = ctx.vessel.orbit.body
    body_name = str(body.name)
    atmo_km = float(body.atmosphere_depth) / 1000.0 if body.has_atmosphere else 0.0
    if atmo_km <= 0.0:
        spec = body_spec(body_name)
        atmo_km = spec.atmo_depth_km if (spec is not None and spec.atmo_depth_km > 0.0) else _KSC_KERBIN_ATMO_KM
    rails_warp_floor_km = atmo_km + 2.0
    phys3_warp_floor_km = atmo_km * 0.68

    chutes_init = [c for c in ctx.vessel.parts.parachutes if not _is_chute_cut(c)]
    chutes_armed = bool(chutes_init) and all(c.armed or c.deployed for c in chutes_init)
    if chutes_armed:
        log.info("All %d active parachute(s) already armed before reentry.", len(chutes_init))
    last_arm_try = 0.0
    semi_seen_at: float | None = None
    full_seen_at: float | None = None
    last_debug = 0.0
    last_info = 0.0
    srf_ref = body.reference_frame
    record_sample(ctx, "reentry", force=True, srf_frame=srf_ref)

    try:
        while True:
            v = ctx.vessel
            sit = v.situation.name
            fl_body = v.flight(srf_ref)
            fl = v.flight()
            alt_km = fl.mean_altitude / 1000.0
            radar_m = fl.surface_altitude
            spd = fl_body.speed
            vspd = fl_body.vertical_speed
            now = time.monotonic()

            record_sample(ctx, "reentry", srf_frame=srf_ref)

            if not chutes_armed and alt_km <= arm_chutes_alt_km and spd < 450.0 and (now - last_arm_try) >= 2.0:
                last_arm_try = now
                warp.stop(ctx)
                log.info("Arming parachutes at %.1f km (%.0f m/s).", alt_km, spd)
                set_smart_ass(ctx, "off")
                v.control.sas = False
                chutes_now = [c for c in v.parts.parachutes if not _is_chute_cut(c)]
                armed_n = sum(1 for chute in chutes_now if _arm_parachute(chute))
                if not chutes_now or armed_n == len(chutes_now):
                    chutes_armed = True
                    if chutes_now:
                        record_event(ctx, "reentry", f"Chutes Armed ({armed_n}/{len(chutes_now)})", srf_frame=srf_ref)
                else:
                    log.warning(
                        "Only %d/%d active parachute(s) armed at %.1f km — will retry in 2s.",
                        armed_n,
                        len(chutes_now),
                        alt_km,
                    )

            chutes = list(v.parts.parachutes)
            active_chutes = [c for c in chutes if not _is_chute_cut(c)]
            any_semi = any(c.state == ctx.sc.ParachuteState.semi_deployed for c in active_chutes)
            any_full = any(c.state == ctx.sc.ParachuteState.deployed for c in active_chutes)
            max_deploy_alt = max(
                (_deploy_altitude_m(c, body_name=body_name) for c in active_chutes),
                default=1000.0,
            )

            if any_semi and semi_seen_at is None:
                semi_seen_at = now
                warp.stop(ctx)
                log.info("Parachutes semi-deployed at %.0f m radar (%.0f m/s).", radar_m, spd)
                record_event(ctx, "reentry", "Chutes Semi-Deployed", srf_frame=srf_ref)
            elif not any_semi:
                semi_seen_at = None

            if any_full and full_seen_at is None:
                full_seen_at = now
                warp.stop(ctx)
                log.info("Parachutes fully deployed at %.0f m radar (%.0f m/s).", radar_m, spd)
                record_event(ctx, "reentry", "Chutes Deployed", srf_frame=srf_ref)
            elif not any_full:
                full_seen_at = None

            eta_ground = radar_m / max(0.5, -vspd) if vspd < -0.5 else 999.0

            if sit in ("landed", "splashed"):
                warp.stop(ctx)
                play_jingle("touchdown")
                log.info("Touchdown confirmed (%s).", sit)
                record_sample(ctx, "surface", force=True, srf_frame=srf_ref)
                record_event(ctx, "surface", f"Touchdown ({sit})", srf_frame=srf_ref)
                break
            elif alt_km > rails_warp_floor_km:
                warp.hold(ctx, rails=2)
            elif alt_km > phys3_warp_floor_km:
                warp.hold(ctx, physics=3)
            elif spd > 600.0:
                warp.hold(ctx, physics=1)
            elif (
                any_full
                and -vspd < 15.0
                and (now - (full_seen_at or now)) >= 4.0
                and eta_ground > 6.5
                and radar_m > 45.0
            ):
                warp.hold(ctx, physics=3)
            elif (
                (any_semi or (any_full and -vspd >= 15.0))
                and (now - ((semi_seen_at if any_semi else full_seen_at) or now)) >= 3.0
                and radar_m > (max_deploy_alt + 250.0)
            ):
                warp.hold(ctx, physics=2)
            else:
                warp.stop(ctx)

            if now - last_debug >= 2.0:
                states = ",".join(sorted({c.state.name for c in chutes})) if chutes else "none"
                log.debug(
                    "Reentry: Alt %6.2f km | Radar %6.0f m | Speed %6.1f m/s | Vspd %+6.1f m/s | %s | chutes=%s",
                    alt_km,
                    radar_m,
                    spd,
                    vspd,
                    sit,
                    states,
                )
                last_debug = now
            if now - last_info >= 15.0:
                log.info("Reentry: Alt %.2f km | Speed %.0f m/s | Vspd %+.1f m/s | %s", alt_km, spd, vspd, sit)
                last_info = now

            time.sleep(0.5)
    finally:
        warp.stop(ctx)
