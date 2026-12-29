"""Atmospheric reentry targeting, monitoring & parachute arming (staging is owned by the mission)."""

from __future__ import annotations

import math
import time

from .bodies import body_spec
from .connection import FlightContext
from .geo import great_circle_distance_m, wrap_deg as _wrap_deg
from .log import get_logger, play_jingle
from .maneuver import clear_nodes, execute_next_node, set_smart_ass
from .outcomes import Failed, Ok, Outcome
from .payload import stow_solar_and_antennas
from .recorder import clear_guidance_status, publish_guidance_status, record_event, record_sample
from .reentry_guidance import (
    ReentryGuidanceConfig,
    ReentryGuidanceController,
    ReentryTelemetry,
    retrograde_surface_attitude,
    select_chute_physics_warp,
    should_arm_drogue_chutes,
    should_arm_main_chutes,
    should_hold_1x_thermal_warp,
)
from . import warp

log = get_logger("reentry")

_KSC_KERBIN_ATMO_KM = 70.0
_CAPSULE_DESCENT_ANGLES = (180.0, 180.0, 180.0, 180.0)
SPACEPLANE_DESCENT_ANGLES: tuple[float, float, float, float] = (25.0, 25.0, 15.0, 15.0)
_SPACEPLANE_DESCENT_ANGLES = SPACEPLANE_DESCENT_ANGLES
SPACEPLANE_RIDGE_LON_DEG: float = -79.5
SPACEPLANE_GATE_ALT_KM: float = 8.0
_DEFAULT_CAPSULE_PE_KM = 24.0
_DEFAULT_CAPSULE_TARGET_LON = -66.0
_DEFAULT_SPACEPLANE_PE_KM = 34.0
_DEFAULT_SPACEPLANE_TARGET_LON = SPACEPLANE_RIDGE_LON_DEG
_DEFAULT_SPACEPLANE_TARGET_ALT_KM = SPACEPLANE_GATE_ALT_KM
_TRIM_MIN_ALT_KM = 90.0
_TRIM_MAX_DV_MS = 20.0
_TRIM_MIN_DV_MS = 0.15
_TRIM_PE_MIN_KM = 25.0
_TRIM_PE_MAX_KM = 44.0
_TRIM_ERR_THRESHOLD_DEG = 0.25
_NODE_CONVERGE_DEG = 0.25
_PRE_NODE_WARP_LEAD_S = 360.0
_MIN_BURN_LEAD_S = 120.0
_PRE_DEORBIT_STOW_SETTLE_S = 0.75
_RETROGRADE_ALIGN_DEG = 5.0
_RETROGRADE_ALIGN_TIMEOUT_S = 15.0
_RETROGRADE_ALIGN_POLL_S = 0.25
_MAIN_DEPLOY_POLL_TIMEOUT_S = 0.30
_MAIN_DEPLOY_POLL_S = 0.05
_MAIN_DEPLOY_POLL_MAX_STEPS = 6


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


def _has_fixed_omni_antenna(vessel) -> bool:
    """Return True if the vessel has an intact, non-deployable external antenna (e.g. SurfAntenna)."""
    try:
        antennas = list(getattr(getattr(vessel, "parts", None), "antennas", ()) or ())
    except Exception:
        return False
    for ant in antennas:
        if getattr(ant, "deployable", None) is not False:
            continue
        state_name = getattr(getattr(ant, "state", None), "name", None)
        if state_name == "broken":
            continue
        if getattr(ant, "can_transmit", None) is False:
            continue
        power = getattr(ant, "power", None)
        if _is_finite_number(power) and float(power) <= 10_000.0:
            continue
        return True
    return False


def _can_retract_antennas_before_deorbit(vessel) -> bool:
    """Return True when retracting deployable antennas before deorbit will not break CommNet or control."""
    raw_crew = getattr(vessel, "crew_count", 0)
    if _is_finite_number(raw_crew) and int(raw_crew) > 0:
        ctrl_state = getattr(getattr(vessel, "control", None), "state", None)
        state_name = getattr(ctrl_state, "name", None)
        if not isinstance(state_name, str) or state_name == "full":
            return True
    return _has_fixed_omni_antenna(vessel)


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
    stow_before_plan: bool | None = None,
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

    # Re-read live state after warp and stow external panels/bays (and safe deployable antennas)
    # BEFORE Trajectories solves the deorbit node & trim so AeroForceCache matches entry geometry.
    v = ctx.vessel
    should_stow = (prof != "spaceplane") if stow_before_plan is None else bool(stow_before_plan)
    if should_stow:
        retract_ant = _can_retract_antennas_before_deorbit(v)
        stow_solar_and_antennas(
            ctx,
            retract_panels=True,
            retract_antennas=retract_ant,
            close_bays=True,
        )
        time.sleep(_PRE_DEORBIT_STOW_SETTLE_S)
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
                    # Estimate conservative trim (~0.6 m/s per deg); negative = retrograde (shifts west).
                    trim_dv = max(-_TRIM_MAX_DV_MS, min(_TRIM_MAX_DV_MS, -err_east * 0.6))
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
                    if abs(trim_dv) >= _TRIM_MIN_DV_MS and trim_pe_min <= final_pe_km <= trim_pe_max:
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


def _clear_active_target(ctx: FlightContext) -> bool:
    """Clear any active target vessel/port so stock SAS Retrograde never tracks target-relative velocity."""
    sc = getattr(ctx, "sc", None)
    if sc is None:
        return False
    cleared = False
    try:
        prev_tgt = getattr(sc, "target_vessel", None)
    except Exception:
        prev_tgt = None
    clear_fn = getattr(sc, "clear_target", None)
    if callable(clear_fn):
        try:
            clear_fn()
            if prev_tgt is not None:
                cleared = True
        except Exception:
            pass
    try:
        if getattr(sc, "target_vessel", None) is not None:
            sc.target_vessel = None
            cleared = True
    except Exception:
        pass
    if cleared:
        tgt_name = getattr(prev_tgt, "name", None)
        if isinstance(tgt_name, str) and tgt_name:
            log.info("Cleared active target '%s' before locking SAS Retrograde.", tgt_name)
        else:
            log.info("Cleared active target before locking SAS Retrograde.")
    return cleared


def _retrograde_angle_deg(vessel, ref_frame) -> float | None:
    """Return angle (deg) between vessel nose and retrograde in `ref_frame`, or None if unavailable."""
    try:
        vel = vessel.flight(ref_frame).velocity
        v_dir = vessel.direction(ref_frame)
        if (
            isinstance(vel, (list, tuple))
            and len(vel) == 3
            and isinstance(v_dir, (list, tuple))
            and len(v_dir) == 3
            and all(_is_finite_number(x) for x in (*vel, *v_dir))
        ):
            vn = math.sqrt(vel[0] ** 2 + vel[1] ** 2 + vel[2] ** 2)
            dn = math.sqrt(v_dir[0] ** 2 + v_dir[1] ** 2 + v_dir[2] ** 2)
            if vn > 1.0 and dn > 1e-6:
                dot_retro = -(vel[0] * v_dir[0] + vel[1] * v_dir[1] + vel[2] * v_dir[2]) / (vn * dn)
                return math.degrees(math.acos(max(-1.0, min(1.0, dot_retro))))
    except Exception:
        pass
    return None


def _sas_retrograde_angle_deg(vessel) -> float | None:
    """Return angle (deg) between vessel nose and active SAS Retrograde (orbital in Orbit mode, else surface)."""
    body = getattr(getattr(vessel, "orbit", None), "body", None)
    if body is None:
        return None
    speed_mode = getattr(getattr(vessel, "control", None), "speed_mode", None)
    mode_name = getattr(speed_mode, "name", None)
    srf_frame = getattr(body, "reference_frame", None)
    if mode_name == "orbit":
        non_rot = getattr(body, "non_rotating_reference_frame", None)
        if non_rot is not None:
            ang = _retrograde_angle_deg(vessel, non_rot)
            if ang is not None:
                return ang
    if srf_frame is not None:
        return _retrograde_angle_deg(vessel, srf_frame)
    return None


def lock_sas_retrograde(ctx: FlightContext, settle_s: float = 4.0, retract_antennas: bool = True) -> None:
    """Clear active target, lock onboard stock SAS Retrograde, wait for <= 5 deg alignment, and retract antennas."""
    log.info("Locking onboard SAS Retrograde before entry.")
    warp.stop(ctx)
    set_smart_ass(ctx, "off")
    _clear_active_target(ctx)
    v = ctx.vessel
    v.control.sas = True
    time.sleep(0.3)
    try:
        v.control.sas_mode = ctx.sc.SASMode.retrograde
    except Exception:
        set_smart_ass(ctx, "surface_retrograde")

    max_wait_s = max(float(settle_s), _RETROGRADE_ALIGN_TIMEOUT_S)
    ang = _sas_retrograde_angle_deg(v)
    if ang is None:
        if settle_s > 0.0:
            time.sleep(settle_s)
    else:
        t_start = time.monotonic()
        deadline = t_start + max_wait_s
        while ang is not None and ang > _RETROGRADE_ALIGN_DEG and time.monotonic() < deadline:
            rem = deadline - time.monotonic()
            time.sleep(min(_RETROGRADE_ALIGN_POLL_S, max(0.0, rem)))
            ang = _sas_retrograde_angle_deg(v)
        elapsed = time.monotonic() - t_start
        if ang is not None and ang <= _RETROGRADE_ALIGN_DEG:
            log.info("SAS Retrograde aligned (%.1f deg off retrograde in %.1f s).", ang, elapsed)
        elif ang is not None:
            log.warning(
                "SAS Retrograde alignment timeout after %.1f s (still %.1f deg > %.1f deg off retrograde).",
                elapsed,
                ang,
                _RETROGRADE_ALIGN_DEG,
            )

    if retract_antennas:
        stow_solar_and_antennas(ctx, retract_panels=False, retract_antennas=True, close_bays=True)
        time.sleep(0.5)


def _is_chute_cut(chute) -> bool:
    """Return True if this parachute has already been cut (spent)."""
    try:
        return str(chute.state.name) == "cut"
    except Exception:
        return False


def _deploy_altitude_m(chute, default: float = 1000.0, *, body_name: str | None = None) -> float:
    """Return full-deploy altitude (m) for a stock or OOPS parachute."""
    try:
        raw = chute.deploy_altitude
        if _is_finite_number(raw) and float(raw) > 0.0:
            return float(raw)
    except Exception:
        pass
    spec = body_spec(body_name) if body_name else None
    if spec is not None and spec.chute_deploy_m is not None:
        return max(float(spec.chute_deploy_m), float(default))
    return float(default)


def _is_chute_deployed(chute) -> bool:
    """Return True if this parachute is currently semi-deployed or fully deployed (and not cut)."""
    if _is_chute_cut(chute):
        return False
    state_name = getattr(getattr(chute, "state", None), "name", None)
    if isinstance(state_name, str) and state_name:
        return state_name in ("semi_deployed", "deployed")
    return bool(getattr(chute, "deployed", False))


def _cut_parachute(chute) -> bool:
    """Cut a currently semi-deployed or fully deployed parachute and return True if cut."""
    if not _is_chute_deployed(chute):
        return False
    try:
        chute.cut()
    except Exception as exc:
        log.debug("Failed to cut parachute: %s", exc)
        return False
    return True


def _arm_parachute(chute) -> bool:
    """Arm a stock or OOPS parachute and return True if it is now armed or deployed."""
    if _is_chute_cut(chute):
        return False
    if chute.armed or chute.deployed:
        return True
    chute.arm()
    return bool(chute.armed or chute.deployed)


def _read_config_kv(cfg, key: str) -> str:
    """Read a case-insensitive key from a kRPC ConfigNode or raw config string."""
    if cfg is None:
        return ""
    get_val = getattr(cfg, "get_value", None)
    if callable(get_val):
        try:
            raw = get_val(key)
            if raw is not None:
                return str(raw).strip().lower()
        except Exception:
            pass
    if isinstance(cfg, str) and cfg.strip():
        needle = key.lower()
        for raw_line in cfg.splitlines():
            k, sep, val = raw_line.partition("=")
            if sep and k.strip().lower() == needle:
                return val.strip().lower()
    return ""


def classify_parachute_role(chute) -> str:
    """Classify a stock or OOPS PRS parachute as `'drogue'`, `'drag'`, or `'main'`."""
    part = getattr(chute, "part", None)
    if part is None:
        return "main"

    modules = list(getattr(part, "modules", ()) or ())
    oops_mods = [m for m in modules if getattr(m, "name", "") == "ModuleOOPSParachute"]
    b9_role: str | None = None
    for mod in modules:
        if getattr(mod, "name", "") != "ModuleB9PartSwitch":
            continue
        mod_id = ""
        cur_sub = ""
        for fld in getattr(mod, "field_list", ()) or ():
            fname = str(getattr(fld, "name", "") or "").lower()
            fgui = str(getattr(fld, "gui_name", "") or "").lower()
            fval = str(getattr(fld, "value", "") or "").strip().lower()
            if fname == "moduleid" and fval:
                mod_id = fval
            elif (fname in ("currentsubtype", "currentsubtypename") or fgui == "role") and fval:
                cur_sub = fval
        cfg = getattr(mod, "config", None)
        if not mod_id:
            mod_id = _read_config_kv(cfg, "moduleID")
        if not cur_sub:
            cur_sub = _read_config_kv(cfg, "currentSubtype")
        if (mod_id == "parachuterole" or (not mod_id and cur_sub in ("main", "drogue", "drag"))) and cur_sub:
            b9_role = cur_sub
            break

    if oops_mods:
        oops_role: str | None = None
        live_ground_only: bool | None = None
        for mod in oops_mods:
            for fld in getattr(mod, "field_list", ()) or ():
                fname = str(getattr(fld, "name", "") or "").lower()
                fgui = str(getattr(fld, "gui_name", "") or "").lower()
                fval = str(getattr(fld, "value", "") or "").strip().lower()
                if fname == "groundonly" or fgui == "ground only":
                    if fval == "true" or getattr(fld, "bool_value", False) is True:
                        return "drag"
                    if fval == "false" or getattr(fld, "bool_value", None) is False:
                        live_ground_only = False
                if (fname in ("roleid", "appliedroleid") or fgui == "role") and fval in ("main", "drogue", "drag"):
                    # Prefer explicit non-default role over prefab default when both roleId & appliedRoleId appear.
                    if oops_role is None or fval != "main":
                        oops_role = fval
            # Module.config holds static .cfg prefab defaults (roleId = Main); only consult when field_list lacks live role.
            if oops_role is None:
                cfg = getattr(mod, "config", None)
                if live_ground_only is None and _read_config_kv(cfg, "groundOnly") == "true":
                    return "drag"
                cfg_role = _read_config_kv(cfg, "roleId")
                if cfg_role in ("main", "drogue", "drag"):
                    oops_role = cfg_role
        if oops_role in ("drogue", "drag"):
            return oops_role
        if b9_role in ("drogue", "drag"):
            return b9_role
        return "main"

    if b9_role in ("drogue", "drag"):
        return b9_role

    part_name = str(getattr(part, "name", "") or "").strip().lower()
    part_title = str(getattr(part, "title", "") or "").strip().lower()
    if part_name in ("parachutedrogue", "radialdrogue") or "drogue" in part_name or "drogue" in part_title:
        return "drogue"
    if "drag" in part_name or "drag" in part_title:
        return "drag"
    return "main"


def arm_parachutes(
    ctx: FlightContext,
    *,
    part_name: str | None = None,
    role: str | None = None,
) -> int:
    """Arm stock or OOPS parachutes on the active vessel (optionally filtered by `part_name` and/or `role`)."""
    role_filter = role.strip().lower() if isinstance(role, str) and role.strip() else None
    chutes = [
        c for c in ctx.vessel.parts.parachutes
        if not _is_chute_cut(c)
        and (part_name is None or c.part.name == part_name)
        and (role_filter is None or classify_parachute_role(c) == role_filter)
    ]
    armed = sum(1 for c in chutes if _arm_parachute(c))
    if chutes:
        tags = [t for t in (part_name, role_filter) if t]
        label = f" ({', '.join(tags)})" if tags else ""
        log.info("Armed %d/%d parachute(s)%s.", armed, len(chutes), label)
        if armed > 0:
            record_event(ctx, "reentry", f"Chutes Armed ({armed}/{len(chutes)})")
    return armed


def cut_parachutes(
    ctx: FlightContext,
    *,
    part_name: str | None = None,
    role: str | None = None,
) -> int:
    """Cut deployed or semi-deployed parachutes on the active vessel (optionally filtered by `part_name` and/or `role`)."""
    role_filter = role.strip().lower() if isinstance(role, str) and role.strip() else None
    chutes = [
        c for c in ctx.vessel.parts.parachutes
        if _is_chute_deployed(c)
        and (part_name is None or c.part.name == part_name)
        and (role_filter is None or classify_parachute_role(c) == role_filter)
    ]
    cut_n = sum(1 for c in chutes if _cut_parachute(c))
    if cut_n > 0:
        tags = [t for t in (part_name, role_filter) if t]
        label = f" ({', '.join(tags)})" if tags else ""
        log.info("Cut %d/%d deployed parachute(s)%s.", cut_n, len(chutes), label)
        record_event(ctx, "reentry", f"Chutes Cut ({cut_n}/{len(chutes)})")
    return cut_n


def _is_finite_number(val: object) -> bool:
    return isinstance(val, (int, float)) and not isinstance(val, bool) and math.isfinite(float(val))


def _has_control_link(vessel) -> bool:
    """Return True if the active vessel has local crew control or an active CommNet full-control link."""
    try:
        ctrl_state = getattr(getattr(vessel, "control", None), "state", None)
        state_name = getattr(ctrl_state, "name", None)
        raw_crew = getattr(vessel, "crew_count", 0)
        crew_n = int(raw_crew) if _is_finite_number(raw_crew) else 0
        if crew_n > 0 and state_name == "full":
            return True
        comms = getattr(vessel, "comms", None)
        can_comm = getattr(comms, "can_communicate", True) if comms is not None else True
        if isinstance(can_comm, bool) and not can_comm:
            return False
        if isinstance(state_name, str) and state_name != "full":
            return False
    except Exception:
        return True
    return True


def _peak_skin_temp_k(vessel) -> float:
    """Return peak part skin temperature (K) across the active vessel."""
    peak = 0.0
    try:
        parts = list(getattr(getattr(vessel, "parts", None), "all", ()) or ())
    except Exception:
        return 0.0
    for part in parts:
        raw = getattr(part, "skin_temperature", None)
        if _is_finite_number(raw):
            val = float(raw)
            if val > peak:
                peak = val
    return peak


def _set_reentry_airbrakes(vessel, deployed: bool, *, part_name: str | None = "airbrake1") -> int:
    """Deploy or retract declared reentry airbrake control surfaces without touching wheel brakes."""
    if not part_name:
        return 0
    changed = 0
    seen_ids: set[int] = set()
    target = bool(deployed)
    parts_obj = getattr(vessel, "parts", None)
    if parts_obj is None:
        return 0

    candidates: list = []
    try:
        for cs in list(getattr(parts_obj, "control_surfaces", ()) or ()):
            p = getattr(cs, "part", None)
            if str(getattr(p, "name", "") or "") == part_name:
                candidates.append(cs)
                seen_ids.add(id(cs))
    except Exception:
        pass
    try:
        for part in list(parts_obj.with_name(part_name) or ()):
            cs = getattr(part, "control_surface", None)
            if cs is not None and id(cs) not in seen_ids:
                candidates.append(cs)
                seen_ids.add(id(cs))
    except Exception:
        pass

    for cs in candidates:
        try:
            cur = getattr(cs, "deployed", None)
            if not isinstance(cur, bool) or cur != target:
                cs.deployed = target
                changed += 1
        except Exception:
            continue
    return changed


def _read_signal_strength(vessel) -> float | None:
    """Return CommNet signal strength in `[0, 1]`, or None when unavailable."""
    raw = getattr(getattr(vessel, "comms", None), "signal_strength", None)
    return float(raw) if _is_finite_number(raw) else None


def _set_smart_ass_surface(
    ctx: FlightContext,
    heading_deg: float,
    pitch_deg: float,
    roll_deg: float = 0.0,
) -> bool:
    """Command MechJeb Smart A.S.S. explicit `surface` attitude `(heading_deg, pitch_deg, roll_deg)`."""
    mj = getattr(ctx, "mj", None)
    if mj is None:
        return False
    try:
        ctx.vessel.control.sas = False
        sa = mj.smart_ass
        sa.interface_mode = mj.SmartASSInterfaceMode.surface
        sa.surface_heading = float(heading_deg) % 360.0
        sa.surface_pitch = float(pitch_deg)
        sa.surface_roll = float(roll_deg)
        sa.force_pitch = True
        sa.force_yaw = True
        sa.force_roll = True
        sa.autopilot_mode = mj.SmartASSAutopilotMode.surface
        sa.update(False)
        return True
    except Exception as exc:
        log.debug("Smart A.S.S. surface attitude command failed: %s", exc)
        return False


def _compute_guided_surface_attitude(
    vessel,
    fl_body,
    srf_frame,
    pitch_offset_deg: float,
    yaw_offset_deg: float,
) -> tuple[float, float]:
    """Compute explicit `(surface_heading_deg, surface_pitch_deg)` from body-frame velocity plus clamped offsets."""
    try:
        r_raw = vessel.position(srf_frame)
        v_raw = getattr(fl_body, "velocity", None)
        if (
            isinstance(r_raw, (list, tuple))
            and len(r_raw) == 3
            and isinstance(v_raw, (list, tuple))
            and len(v_raw) == 3
            and all(_is_finite_number(x) for x in (*r_raw, *v_raw))
        ):
            r_bf = (float(r_raw[0]), float(r_raw[1]), float(r_raw[2]))
            v_bf = (float(v_raw[0]), float(v_raw[1]), float(v_raw[2]))
            return retrograde_surface_attitude(r_bf, v_bf, pitch_offset_deg, yaw_offset_deg)
    except Exception:
        pass
    spd = float(getattr(fl_body, "speed", 0.0) or 0.0)
    vspd = float(getattr(fl_body, "vertical_speed", 0.0) or 0.0)
    hspd = math.sqrt(max(0.0, spd * spd - vspd * vspd))
    # Fallback equator reference (pos=+X -> up=+X, north=+Y, east=+Z; eastward flight -> v_bf=(vspd, 0, hspd)).
    return retrograde_surface_attitude(
        (600_000.0, 0.0, 0.0),
        (vspd, 0.0, max(1.0, hspd)),
        pitch_offset_deg,
        yaw_offset_deg,
    )


def _engage_sas_retrograde(ctx: FlightContext) -> None:
    """Clear active target, disarm MechJeb Smart A.S.S., and lock stock onboard SAS Retrograde (survives blackout)."""
    set_smart_ass(ctx, "off")
    _clear_active_target(ctx)
    v = ctx.vessel
    try:
        v.control.sas = True
        v.control.sas_mode = ctx.sc.SASMode.retrograde
    except Exception:
        pass


def _query_live_surface_impact(tr, body, srf_frame) -> tuple[float, float] | None:
    """Read live Trajectories surface impact `(lat_deg, lon_deg)` without blocking."""
    try:
        patch = tr.impact_patch()
        if patch is None or patch.body.name != body.name:
            return None
        pos = tr.impact_position(srf_frame)
        if pos is None:
            return None
        lat = float(body.latitude_at_position(pos, srf_frame))
        lon = float(body.longitude_at_position(pos, srf_frame))
        if math.isfinite(lat) and math.isfinite(lon):
            return (lat, lon)
    except Exception as exc:
        log.debug("Trajectories live surface impact query failed: %s", exc)
    return None


def _has_restartable_engines_and_fuel(vessel) -> bool:
    """Return True when the vessel has at least one restartable engine with propellant available."""
    try:
        engines = list(getattr(getattr(vessel, "parts", None), "engines", ()) or ())
    except Exception:
        return False
    if not engines:
        return False
    res = getattr(vessel, "resources", None)
    for eng in engines:
        can_restart = getattr(eng, "can_restart", True)
        if can_restart is False:
            continue
        has_fuel = getattr(eng, "has_fuel", None)
        if has_fuel is True:
            return True
        if res is not None:
            prop_names = getattr(eng, "propellant_names", None)
            if isinstance(prop_names, (list, tuple)) and prop_names:
                try:
                    if all(
                        _is_finite_number(amt := res.amount(str(p))) and float(amt) > 0.5
                        for p in prop_names
                    ):
                        return True
                except Exception:
                    pass
            else:
                for pair in (("LiquidFuel", "Oxidizer"), ("LqdHydrogen", "Oxidizer")):
                    try:
                        a0 = res.amount(pair[0])
                        a1 = res.amount(pair[1])
                        if _is_finite_number(a0) and _is_finite_number(a1) and float(a0) > 0.5 and float(a1) > 0.5:
                            return True
                    except Exception:
                        continue
    return False


def _activate_trim_engines(vessel) -> int:
    """Activate restartable engines on the active vessel for terminal propulsive trim."""
    activated = 0
    try:
        engines = list(getattr(getattr(vessel, "parts", None), "engines", ()) or ())
    except Exception:
        return 0
    for eng in engines:
        if getattr(eng, "can_restart", True) is False:
            continue
        try:
            if not getattr(eng, "active", False):
                eng.active = True
                activated += 1
        except Exception:
            continue
    return activated


def _shutdown_trim_engines(vessel) -> int:
    """Cut throttle and shut down active engines after terminal propulsive trim."""
    try:
        vessel.control.throttle = 0.0
    except Exception:
        pass
    shut = 0
    try:
        engines = list(getattr(getattr(vessel, "parts", None), "engines", ()) or ())
    except Exception:
        return 0
    for eng in engines:
        try:
            if getattr(eng, "active", False):
                eng.active = False
                shut += 1
        except Exception:
            continue
    return shut


def _available_trim_accel_ms2(vessel) -> float | None:
    """Return available full-throttle trim acceleration (m/s^2), including inactive restartable engines."""
    raw_mass = getattr(vessel, "mass", None)
    if not _is_finite_number(raw_mass) or float(raw_mass) <= 1.0:
        return None
    mass_kg = float(raw_mass)
    raw_avail = getattr(vessel, "available_thrust", None)
    if _is_finite_number(raw_avail) and float(raw_avail) > 1.0:
        return float(raw_avail) / mass_kg
    total_thrust_n = 0.0
    try:
        engines = list(getattr(getattr(vessel, "parts", None), "engines", ()) or ())
    except Exception:
        engines = []
    for eng in engines:
        if getattr(eng, "can_restart", True) is False:
            continue
        raw_mt = getattr(eng, "max_thrust", None)
        if not _is_finite_number(raw_mt) or float(raw_mt) <= 0.0:
            raw_mt = getattr(eng, "max_vacuum_thrust", None)
        if _is_finite_number(raw_mt) and float(raw_mt) > 0.0:
            raw_lim = getattr(eng, "thrust_limit", 1.0)
            lim = float(raw_lim) if _is_finite_number(raw_lim) and 0.0 < float(raw_lim) <= 1.0 else 1.0
            total_thrust_n += float(raw_mt) * lim
    if total_thrust_n > 1.0:
        return total_thrust_n / mass_kg
    return None


def _trim_attitude_aligned(vessel, srf_frame, *, max_angle_deg: float = 12.0) -> bool:
    """Return True only if vessel nose is aligned within `max_angle_deg` of surface retrograde."""
    ang = _retrograde_angle_deg(vessel, srf_frame)
    return ang is not None and ang <= float(max_angle_deg)


def _trigger_leg_module_event(events, want: bool) -> bool:
    """Trigger an active deploy/extend or retract PAW event among `events`; return True if fired."""
    verbs = ("deploy", "extend") if want else ("retract",)
    for ev in events or ():
        gui = str(getattr(ev, "gui_name", "") or "").lower()
        if getattr(ev, "active", False) and any(v in gui for v in verbs):
            ev.trigger()
            return True
    return False


def _are_legs_deployed(vessel) -> bool:
    """Return True if `oops-alr-*` `ModuleAnimateGeneric` or stock `ModuleWheelDeployment` legs are deployed."""
    saw_alr = False
    for part in getattr(getattr(vessel, "parts", None), "all", ()) or ():
        name = str(getattr(part, "name", "") or "").lower()
        if not name.startswith("oops-alr-"):
            continue
        for mod in getattr(part, "modules", ()) or ():
            if getattr(mod, "name", None) != "ModuleAnimateGeneric":
                continue
            saw_alr = True
            for ev in getattr(mod, "event_list", ()) or ():
                if not getattr(ev, "active", False):
                    continue
                gui = str(getattr(ev, "gui_name", "") or "").lower()
                if "retract" in gui:
                    return True
                if "deploy" in gui:
                    return False

    legs = list(getattr(getattr(vessel, "parts", None), "legs", ()) or ())
    deployable = [leg for leg in legs if getattr(leg, "deployable", False)]
    if deployable:
        return any(bool(getattr(leg, "deployed", False)) for leg in deployable)
    if saw_alr:
        return False

    for part in getattr(getattr(vessel, "parts", None), "all", ()) or ():
        for mod in getattr(part, "modules", ()) or ():
            if getattr(mod, "name", None) != "ModuleWheelDeployment":
                continue
            for ev in getattr(mod, "event_list", ()) or ():
                if not getattr(ev, "active", False):
                    continue
                gui = str(getattr(ev, "gui_name", "") or "").lower()
                if "retract" in gui:
                    return True
                if "deploy" in gui or "extend" in gui:
                    return False
    return False


def deploy_landing_legs(vessel, deployed: bool = True) -> int:
    """Deploy or retract stock `ModuleWheelDeployment` and `oops-alr-*` `ModuleAnimateGeneric` legs without toggling `control.gear`."""
    want = bool(deployed)
    changed = 0
    handled_parts: set[int] = set()

    for leg in getattr(getattr(vessel, "parts", None), "legs", ()) or ():
        try:
            leg_part = getattr(leg, "part", None)
            if leg_part is not None:
                handled_parts.add(id(leg_part))
            if getattr(leg, "deployable", False) and bool(leg.deployed) != want:
                leg.deployed = want
                changed += 1
        except Exception:
            pass

    for part in getattr(getattr(vessel, "parts", None), "all", ()) or ():
        name = str(getattr(part, "name", "") or "").lower()
        if name.startswith("oops-alr-"):
            for mod in getattr(part, "modules", ()) or ():
                if getattr(mod, "name", None) == "ModuleAnimateGeneric":
                    if _trigger_leg_module_event(getattr(mod, "event_list", ()) or (), want):
                        changed += 1
        elif id(part) not in handled_parts:
            for mod in getattr(part, "modules", ()) or ():
                if getattr(mod, "name", None) == "ModuleWheelDeployment":
                    if _trigger_leg_module_event(getattr(mod, "event_list", ()) or (), want):
                        changed += 1

    if changed:
        log.info("Landing legs %s (changes=%d).", "DEPLOYED" if want else "RETRACTED", changed)
    return changed


def reenter_and_land(
    ctx: FlightContext,
    arm_chutes_alt_km: float = 5.0,
    *,
    deploy_legs: bool = False,
    target_lat: float = -0.05,
    target_lon: float | None = None,
    airbrake_part: str | None = "airbrake1",
    propulsive_trim_max_dv_ms: float = 0.0,
    lift_sign: float = 1.0,
    arm_chutes_max_speed_ms: float | None = None,
    main_chute_arm_alt_km: float = 2.0,
    main_chute_arm_max_speed_ms: float = 75.0,
    main_chute_fallback_radar_m: float = 1500.0,
) -> None:
    """Fly optional closed-loop Trajectories reentry guidance, arm chutes (staggering drogues before mains), deploy legs, and wait for touchdown."""
    ctx.require_flight(require_mechjeb=False)

    body = ctx.vessel.orbit.body
    body_name = str(body.name)
    spec = body_spec(body_name)
    atmo_km = float(body.atmosphere_depth) / 1000.0 if body.has_atmosphere else 0.0
    if atmo_km <= 0.0:
        atmo_km = spec.atmo_depth_km if (spec is not None and spec.atmo_depth_km > 0.0) else _KSC_KERBIN_ATMO_KM
    surface_pressure_atm = spec.surface_pressure_atm if spec is not None else 1.0
    rails_warp_floor_km = atmo_km + 2.0
    phys3_warp_floor_km = atmo_km * 0.68

    guided_requested = target_lon is not None
    eff_arm_alt_km = min(float(arm_chutes_alt_km), 5.0) if guided_requested else float(arm_chutes_alt_km)
    eff_arm_speed_ms = (
        (250.0 if guided_requested else 450.0)
        if arm_chutes_max_speed_ms is None
        else float(arm_chutes_max_speed_ms)
    )
    eff_drogue_arm_speed_ms = (
        350.0
        if arm_chutes_max_speed_ms is None
        else float(arm_chutes_max_speed_ms)
    )
    eff_drogue_fallback_radar_m = 3500.0
    eff_drogue_fallback_speed_ms = (
        450.0
        if arm_chutes_max_speed_ms is None
        else max(float(arm_chutes_max_speed_ms), 450.0)
    )
    eff_main_arm_alt_km = min(float(main_chute_arm_alt_km), eff_arm_alt_km)

    srf_ref = body.reference_frame
    tr = getattr(getattr(ctx, "conn", None), "trajectories", None) if guided_requested else None
    use_traj = bool(tr is not None and getattr(tr, "available", False) is True)
    prev_always_update = False
    guidance: ReentryGuidanceController | None = None

    if use_traj:
        try:
            prev_always_update = bool(getattr(tr, "always_update", False))
        except Exception:
            prev_always_update = False
        _configure_trajectories(
            tr,
            body,
            float(target_lat),
            float(target_lon),
            srf_ref,
            angles=_CAPSULE_DESCENT_ANGLES,
        )
        guidance = ReentryGuidanceController(
            ReentryGuidanceConfig(
                target_lat_deg=float(target_lat),
                target_lon_deg=float(target_lon),
                lift_sign=float(lift_sign),
                propulsive_trim_max_dv_ms=max(0.0, float(propulsive_trim_max_dv_ms)),
                chute_arm_alt_km=eff_arm_alt_km,
                chute_arm_max_speed_ms=eff_arm_speed_ms,
                atmo_depth_km=atmo_km,
                surface_pressure_atm=surface_pressure_atm,
            )
        )
        log.info(
            "Closed-loop Trajectories reentry guidance enabled: target (%+.2f, %+.2f), lift_sign %+.0f, trim cap %.0f m/s, chutes <= %.1f km (< %.0f m/s).",
            target_lat,
            target_lon,
            float(lift_sign),
            max(0.0, float(propulsive_trim_max_dv_ms)),
            eff_arm_alt_km,
            eff_arm_speed_ms,
        )

    role_cache: dict[int, str] = {}
    cut_drogue_keys: set[int] = set()

    def _chute_key(chute) -> int:
        part = getattr(chute, "part", None)
        obj_id = getattr(part, "_object_id", None) if part is not None else None
        return (
            int(obj_id)
            if isinstance(obj_id, int) and not isinstance(obj_id, bool)
            else id(part if part is not None else chute)
        )

    def _chute_role(chute) -> str:
        key = _chute_key(chute)
        cached = role_cache.get(key)
        if cached is None:
            cached = classify_parachute_role(chute)
            role_cache[key] = cached
        return cached

    chutes_init = [
        c for c in ctx.vessel.parts.parachutes
        if not _is_chute_cut(c) and _chute_role(c) != "drag"
    ]
    drogues_init = [c for c in chutes_init if _chute_role(c) == "drogue"]
    mains_init = [c for c in chutes_init if _chute_role(c) != "drogue"]
    drogues_armed = (not drogues_init) or all(c.armed or c.deployed for c in drogues_init)
    mains_armed = (not mains_init) or all(c.armed or c.deployed for c in mains_init)
    if chutes_init and drogues_armed and mains_armed:
        log.info("All %d active parachute(s) already armed before reentry.", len(chutes_init))
    elif drogues_init and mains_init:
        log.info(
            "Staggered parachute arming active: %d drogue(s) first (<= %.1f km & <= %.0f m/s, or <= %.0f m radar & <= %.0f m/s), "
            "%d main(s) gated until <= %.1f km & <= %.0f m/s (or <= %.0f m radar).",
            len(drogues_init),
            eff_arm_alt_km,
            eff_drogue_arm_speed_ms,
            eff_drogue_fallback_radar_m,
            eff_drogue_fallback_speed_ms,
            len(mains_init),
            eff_main_arm_alt_km,
            float(main_chute_arm_max_speed_ms),
            float(main_chute_fallback_radar_m),
        )
    deploy_legs_fn = None
    legs_deployed_fn = None
    legs_deployed = False
    if deploy_legs:
        deploy_legs_fn = deploy_landing_legs
        legs_deployed_fn = _are_legs_deployed
        legs_deployed = bool(legs_deployed_fn(ctx.vessel))

    last_drogue_arm_try = 0.0
    last_main_arm_try = 0.0
    last_leg_try = 0.0
    legs_deployed_at: float | None = None
    semi_seen_at: float | None = None
    full_seen_at: float | None = None
    prev_semi_keys: set[int] = set()
    prev_full_keys: set[int] = set()
    last_debug = 0.0
    last_info = 0.0
    prev_t: float | None = None
    prev_ut: float | None = None

    last_mode: str | None = None
    last_att_mode: str | None = None
    last_hdg_sent: float | None = None
    last_pitch_sent: float | None = None
    smart_ass_used = False
    airbrakes_on = False
    trim_engines_on = False
    engines_ever_activated = False
    last_throttle = 0.0
    last_cmd = None
    peak_reentry_g = 0.0
    peak_chute_g = 0.0
    chutes_opened = False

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
            wall_dt_s = 0.25 if prev_t is None else max(0.05, min(2.0, now - prev_t))
            prev_t = now
            raw_ut = getattr(ctx.sc, "ut", None)
            ut_now = float(raw_ut) if _is_finite_number(raw_ut) else None
            ut_dt_s = max(0.0, ut_now - prev_ut) if (ut_now is not None and prev_ut is not None) else 0.0
            prev_ut = ut_now
            sim_dt_s = ut_dt_s if ut_dt_s > 0.0 else wall_dt_s

            record_sample(ctx, "reentry", srf_frame=srf_ref)

            def _snapshot_chutes(vessel):
                all_c = list(vessel.parts.parachutes)
                active = [
                    c
                    for c in all_c
                    if not _is_chute_cut(c)
                    and _chute_key(c) not in cut_drogue_keys
                    and _chute_role(c) != "drag"
                ]
                drogues = [c for c in active if _chute_role(c) == "drogue"]
                mains = [c for c in active if _chute_role(c) != "drogue"]
                semi = [c for c in active if c.state == ctx.sc.ParachuteState.semi_deployed]
                full = [c for c in active if c.state == ctx.sc.ParachuteState.deployed]
                return all_c, active, drogues, mains, semi, full

            chutes, active_chutes, drogue_chutes, main_chutes, semi_chutes, full_chutes = _snapshot_chutes(v)
            has_drogues = bool(drogue_chutes)
            if not drogue_chutes:
                drogues_armed = True
            if not main_chutes:
                mains_armed = True
            any_semi = bool(semi_chutes)
            any_full = bool(full_chutes)
            all_full = bool(active_chutes) and len(full_chutes) == len(active_chutes)

            if sit not in ("landed", "splashed"):
                if any_semi or any_full:
                    chutes_opened = True
                raw_g = getattr(fl_body, "g_force", None)
                if not _is_finite_number(raw_g):
                    raw_g = getattr(fl, "g_force", None)
                if _is_finite_number(raw_g):
                    g_now = float(raw_g)
                    if chutes_opened:
                        if g_now > peak_chute_g:
                            peak_chute_g = g_now
                    elif g_now > peak_reentry_g:
                        peak_reentry_g = g_now

            peak_skin = _peak_skin_temp_k(v) if sit not in ("landed", "splashed") else 0.0
            thermal_hold_1x = should_hold_1x_thermal_warp(
                alt_km=alt_km,
                atmo_depth_km=atmo_km,
                max_skin_temp_k=peak_skin,
                surface_pressure_atm=surface_pressure_atm,
            )

            # Closed-loop Trajectories reentry guidance (55 -> 6 km aero lift + airbrakes + 12 -> 8 km booster trim).
            if guidance is not None and not any_semi and not any_full and sit not in ("landed", "splashed"):
                raw_mach = getattr(fl_body, "mach", None)
                mach = float(raw_mach) if _is_finite_number(raw_mach) else (spd / 320.0)
                has_link = _has_control_link(v)
                sig_strength = _read_signal_strength(v)
                raw_crew = getattr(v, "crew_count", 0)
                crew_n = int(raw_crew) if _is_finite_number(raw_crew) else 0

                live_imp = _query_live_surface_impact(tr, body, srf_ref) if alt_km <= 60.0 else None
                imp_lat = live_imp[0] if live_imp is not None else None
                imp_lon = live_imp[1] if live_imp is not None else None

                # Integrate burned dV strictly against simulation UT delta (never wall-clock monotonic).
                trim_dv_delta = 0.0
                if guidance.trim_active and last_throttle > 0.0 and ut_dt_s > 0.0:
                    raw_mass = getattr(v, "mass", None)
                    raw_thrust = getattr(v, "thrust", None)
                    raw_avail = getattr(v, "available_thrust", None)
                    if _is_finite_number(raw_mass) and float(raw_mass) > 1.0:
                        if _is_finite_number(raw_thrust) and float(raw_thrust) > 1.0:
                            trim_dv_delta = (float(raw_thrust) / float(raw_mass)) * ut_dt_s
                        elif _is_finite_number(raw_avail) and float(raw_avail) > 1.0:
                            trim_dv_delta = (float(raw_avail) * last_throttle / float(raw_mass)) * ut_dt_s

                check_eng = (
                    guidance.config.propulsive_trim_max_dv_ms > 0.0
                    and alt_km <= (guidance.config.propulsive_trim_max_alt_km + 0.5)
                )
                has_eng_fuel = _has_restartable_engines_and_fuel(v) if check_eng else False
                # Verify retrograde alignment on EVERY trim-window tick (including tick 1 ignition).
                aligned = _trim_attitude_aligned(v, srf_ref) if (check_eng or guidance.trim_active) else False
                max_accel_ms2 = _available_trim_accel_ms2(v) if (check_eng or guidance.trim_active) else None

                cmd = guidance.step(
                    ReentryTelemetry(
                        alt_km=alt_km,
                        speed_ms=spd,
                        mach=mach,
                        max_skin_temp_k=peak_skin,
                        impact_lat_deg=imp_lat,
                        impact_lon_deg=imp_lon,
                        has_control_link=has_link,
                        signal_strength=sig_strength,
                        crew_count=crew_n,
                        has_engines_and_fuel=has_eng_fuel,
                        dt_s=sim_dt_s,
                        trim_dv_delta_ms=trim_dv_delta,
                        attitude_aligned=aligned,
                        max_accel_ms2=max_accel_ms2,
                    )
                )
                last_cmd = cmd

                if cmd.mode != last_mode:
                    err_str = f"errE={cmd.err_east_deg:+.2f} deg" if cmd.err_east_deg is not None else "errE=n/a"
                    sig_str = f"{sig_strength:.2f}" if sig_strength is not None else "n/a"
                    log.info(
                        "Reentry guidance -> %s (Alt %.1f km, %.0f m/s, M%.2f, Skin %.0f K, link=%s, sig=%s, %s).",
                        cmd.mode,
                        alt_km,
                        spd,
                        mach,
                        peak_skin,
                        has_link,
                        sig_str,
                        err_str,
                    )
                    if cmd.mode == "blackout_hold":
                        record_event(ctx, "reentry", "Blackout SAS Hold", srf_frame=srf_ref)
                    elif last_mode == "blackout_hold" and cmd.mode == "aero_guided":
                        record_event(ctx, "reentry", "Aero Guidance Resumed", srf_frame=srf_ref)
                    last_mode = cmd.mode

                if cmd.shutdown_engines:
                    _shutdown_trim_engines(v)
                    trim_engines_on = False
                    last_throttle = 0.0
                    log.info(
                        "Booster propulsive trim cutoff (dV %.1f m/s, Alt %.1f km, errE=%s).",
                        cmd.trim_dv_used_ms,
                        alt_km,
                        f"{cmd.err_east_deg:+.2f} deg" if cmd.err_east_deg is not None else "n/a",
                    )
                    record_event(ctx, "reentry", "Propulsive Trim Complete", srf_frame=srf_ref)

                if cmd.activate_engines and not trim_engines_on:
                    warp.stop(ctx)
                    _activate_trim_engines(v)
                    trim_engines_on = True
                    engines_ever_activated = True
                    log.info(
                        "Booster propulsive trim armed (Alt %.1f km, errE=%+.2f deg, cap %.0f m/s).",
                        alt_km,
                        cmd.err_east_deg if cmd.err_east_deg is not None else 0.0,
                        guidance.config.propulsive_trim_max_dv_ms,
                    )
                    record_event(ctx, "reentry", "Propulsive Trim Start", srf_frame=srf_ref)

                if cmd.attitude_mode == "sas_retrograde":
                    if last_att_mode != "sas_retrograde":
                        _engage_sas_retrograde(ctx)
                        last_att_mode = "sas_retrograde"
                        last_hdg_sent = None
                        last_pitch_sent = None
                elif cmd.attitude_mode == "smart_ass_retrograde":
                    cmd_hdg, cmd_pitch = _compute_guided_surface_attitude(
                        v,
                        fl_body,
                        srf_ref,
                        cmd.pitch_offset_deg,
                        cmd.yaw_offset_deg,
                    )
                    need_att = (
                        last_att_mode != "smart_ass_retrograde"
                        or last_hdg_sent is None
                        or last_pitch_sent is None
                        or abs(_wrap_deg(cmd_hdg - last_hdg_sent)) >= 0.25
                        or abs(cmd_pitch - last_pitch_sent) >= 0.25
                    )
                    if need_att and _set_smart_ass_surface(ctx, cmd_hdg, cmd_pitch, 0.0):
                        smart_ass_used = True
                        last_att_mode = "smart_ass_retrograde"
                        last_hdg_sent = cmd_hdg
                        last_pitch_sent = cmd_pitch
                elif cmd.attitude_mode == "off" and last_att_mode != "off":
                    set_smart_ass(ctx, "off")
                    v.control.sas = False
                    last_att_mode = "off"
                    last_hdg_sent = None
                    last_pitch_sent = None

                if cmd.mode == "propulsive_trim":
                    v.control.throttle = float(cmd.throttle)
                    last_throttle = float(cmd.throttle)
                elif last_throttle > 0.0:
                    v.control.throttle = 0.0
                    last_throttle = 0.0

                if airbrake_part and cmd.deploy_airbrakes != airbrakes_on:
                    _set_reentry_airbrakes(v, cmd.deploy_airbrakes, part_name=airbrake_part)
                    airbrakes_on = cmd.deploy_airbrakes
                    log.info(
                        "Reentry airbrakes %s (Alt %.1f km, M%.2f, Skin %.0f K, errE=%s).",
                        "DEPLOYED" if airbrakes_on else "STOWED",
                        alt_km,
                        mach,
                        peak_skin,
                        f"{cmd.err_east_deg:+.2f} deg" if cmd.err_east_deg is not None else "n/a",
                    )

                phase_label = {
                    "exo_coast": "Reentry (Exo Coast)",
                    "aero_guided": f"Reentry (Aero {cmd.pitch_offset_deg:+.0f}°/{cmd.yaw_offset_deg:+.0f}°)",
                    "blackout_hold": "Reentry (Blackout SAS)",
                    "propulsive_trim": f"Reentry (Trim {cmd.throttle * 100.0:.0f}%)",
                    "terminal_chute": "Reentry (Chute Gate)",
                }.get(cmd.mode, "Reentry")
                publish_guidance_status(
                    phase_label,
                    warp_ok=cmd.max_physics_warp > 0,
                    warp_reason=cmd.mode,
                    max_warp=cmd.max_physics_warp + 1,
                )
            elif (any_semi or any_full) and (smart_ass_used or airbrakes_on or trim_engines_on):
                if trim_engines_on:
                    _shutdown_trim_engines(v)
                    trim_engines_on = False
                    last_throttle = 0.0
                if airbrakes_on and airbrake_part:
                    _set_reentry_airbrakes(v, False, part_name=airbrake_part)
                    airbrakes_on = False
                if smart_ass_used:
                    set_smart_ass(ctx, "off")
                    v.control.sas = False
                    smart_ass_used = False

            def _prep_for_chute_arm() -> None:
                nonlocal trim_engines_on, last_throttle, airbrakes_on, smart_ass_used
                warp.stop(ctx)
                if trim_engines_on:
                    _shutdown_trim_engines(v)
                    trim_engines_on = False
                    last_throttle = 0.0
                if airbrakes_on and airbrake_part:
                    _set_reentry_airbrakes(v, False, part_name=airbrake_part)
                    airbrakes_on = False
                set_smart_ass(ctx, "off")
                smart_ass_used = False
                v.control.sas = False
                try:
                    v.control.rcs = False
                except Exception:
                    pass

            chute_state_changed = False
            if (
                has_drogues
                and not drogues_armed
                and should_arm_drogue_chutes(
                    alt_km=alt_km,
                    radar_m=radar_m,
                    speed_ms=spd,
                    entry_arm_alt_km=eff_arm_alt_km,
                    max_speed_ms=eff_drogue_arm_speed_ms,
                    fallback_radar_m=eff_drogue_fallback_radar_m,
                    fallback_max_speed_ms=eff_drogue_fallback_speed_ms,
                )
                and (now - last_drogue_arm_try) >= 2.0
            ):
                last_drogue_arm_try = now
                _prep_for_chute_arm()
                log.info("Arming drogue parachute(s) at %.1f km / %.0f m radar (%.0f m/s).", alt_km, radar_m, spd)
                armed_n = sum(1 for chute in drogue_chutes if _arm_parachute(chute))
                if armed_n > 0:
                    chute_state_changed = True
                if armed_n == len(drogue_chutes):
                    drogues_armed = True
                    record_event(ctx, "reentry", f"Drogues Armed ({armed_n}/{len(drogue_chutes)})", srf_frame=srf_ref)
                else:
                    log.warning(
                        "Only %d/%d drogue parachute(s) armed at %.1f km — will retry in 2s.",
                        armed_n,
                        len(drogue_chutes),
                        alt_km,
                    )

            stagger_main_gate = bool(
                main_chutes
                and should_arm_main_chutes(
                    has_drogues=has_drogues,
                    drogues_armed=drogues_armed,
                    alt_km=alt_km,
                    radar_m=radar_m,
                    speed_ms=spd,
                    entry_arm_alt_km=eff_arm_alt_km,
                    entry_arm_max_speed_ms=eff_arm_speed_ms,
                    main_arm_alt_km=main_chute_arm_alt_km,
                    main_arm_max_speed_ms=main_chute_arm_max_speed_ms,
                    fallback_radar_m=main_chute_fallback_radar_m,
                )
            )
            just_armed_mains = False
            if (
                main_chutes
                and not mains_armed
                and stagger_main_gate
                and (now - last_main_arm_try) >= 2.0
            ):
                last_main_arm_try = now
                _prep_for_chute_arm()
                if has_drogues:
                    log.info("Arming main parachute(s) at %.1f km / %.0f m radar (%.0f m/s).", alt_km, radar_m, spd)
                else:
                    log.info("Arming parachutes at %.1f km (%.0f m/s).", alt_km, spd)
                armed_n = sum(1 for chute in main_chutes if _arm_parachute(chute))
                if armed_n > 0:
                    just_armed_mains = True
                    chute_state_changed = True
                if armed_n == len(main_chutes):
                    mains_armed = True
                    ev_label = (
                        f"Main Chutes Armed ({armed_n}/{len(main_chutes)})"
                        if has_drogues
                        else f"Chutes Armed ({armed_n}/{len(main_chutes)})"
                    )
                    record_event(ctx, "reentry", ev_label, srf_frame=srf_ref)
                else:
                    log.warning(
                        "Only %d/%d active parachute(s) armed at %.1f km — will retry in 2s.",
                        armed_n,
                        len(main_chutes),
                        alt_km,
                    )

            awaiting_main_deploy = False
            just_cut_drogues = False
            if has_drogues and main_chutes and (stagger_main_gate or mains_armed):
                deployed_drogues = [
                    c
                    for c in drogue_chutes
                    if _chute_key(c) not in cut_drogue_keys and _is_chute_deployed(c)
                ]
                if deployed_drogues:
                    mains_deployed_n = sum(1 for chute in main_chutes if _is_chute_deployed(chute))
                    if mains_deployed_n == 0 and just_armed_mains:
                        poll_deadline = time.monotonic() + _MAIN_DEPLOY_POLL_TIMEOUT_S
                        for _ in range(_MAIN_DEPLOY_POLL_MAX_STEPS):
                            if time.monotonic() >= poll_deadline:
                                break
                            time.sleep(_MAIN_DEPLOY_POLL_S)
                            mains_deployed_n = sum(1 for chute in main_chutes if _is_chute_deployed(chute))
                            if mains_deployed_n > 0:
                                break
                    if mains_deployed_n > 0:
                        cut_n = 0
                        for chute in deployed_drogues:
                            if _cut_parachute(chute):
                                cut_drogue_keys.add(_chute_key(chute))
                                cut_n += 1
                        if cut_n > 0:
                            warp.stop(ctx)
                            just_cut_drogues = True
                            chute_state_changed = True
                            log.info(
                                "Cut %d/%d deployed drogue(s) as %d/%d main parachute(s) deployed at %.1f km (%.0f m/s).",
                                cut_n,
                                len(deployed_drogues),
                                mains_deployed_n,
                                len(main_chutes),
                                alt_km,
                                spd,
                            )
                            record_event(ctx, "reentry", f"Drogues Cut ({cut_n}/{len(deployed_drogues)})", srf_frame=srf_ref)
                    else:
                        awaiting_main_deploy = True

            if chute_state_changed:
                chutes, active_chutes, drogue_chutes, main_chutes, semi_chutes, full_chutes = _snapshot_chutes(v)
                has_drogues = bool(drogue_chutes)
                if not drogue_chutes:
                    drogues_armed = True
                if not main_chutes:
                    mains_armed = True
                any_semi = bool(semi_chutes)
                any_full = bool(full_chutes)
                all_full = bool(active_chutes) and len(full_chutes) == len(active_chutes)

            semi_drogues = [c for c in drogue_chutes if c.state == ctx.sc.ParachuteState.semi_deployed]
            full_drogues = [c for c in drogue_chutes if c.state == ctx.sc.ParachuteState.deployed]
            semi_mains = [c for c in main_chutes if c.state == ctx.sc.ParachuteState.semi_deployed]
            all_drogues_full = bool(drogue_chutes) and len(full_drogues) == len(drogue_chutes)
            next_semi_deploy_alt = max(
                (_deploy_altitude_m(c, body_name=body_name) for c in semi_chutes),
                default=0.0,
            )
            drogue_deploy_alt_m = max(
                (_deploy_altitude_m(c, default=2500.0, body_name=body_name) for c in (semi_drogues or drogue_chutes)),
                default=2500.0,
            )
            main_deploy_alt_m = max(
                (_deploy_altitude_m(c, default=1000.0, body_name=body_name) for c in (semi_mains or main_chutes)),
                default=1000.0,
            )

            semi_keys = {_chute_key(c) for c in semi_chutes}
            if semi_keys - prev_semi_keys or (just_cut_drogues and any_semi):
                semi_seen_at = now
                warp.stop(ctx)
                if semi_keys - prev_semi_keys:
                    log.info(
                        "Parachutes semi-deployed (%d/%d) at %.0f m radar (%.0f m/s).",
                        len(semi_chutes),
                        len(active_chutes),
                        radar_m,
                        spd,
                    )
                    record_event(ctx, "reentry", "Chutes Semi-Deployed", srf_frame=srf_ref)
            elif not any_semi:
                semi_seen_at = None
            prev_semi_keys = semi_keys

            full_keys = {_chute_key(c) for c in full_chutes}
            if full_keys - prev_full_keys:
                full_seen_at = now
                warp.stop(ctx)
                log.info(
                    "Parachutes fully deployed (%d/%d) at %.0f m radar (%.0f m/s).",
                    len(full_chutes),
                    len(active_chutes),
                    radar_m,
                    spd,
                )
                record_event(ctx, "reentry", "Chutes Deployed", srf_frame=srf_ref)
            elif not any_full:
                full_seen_at = None
            prev_full_keys = full_keys

            under_chutes_for_legs = (
                ((any_full or (any_semi and radar_m <= 1500.0)) and spd < 100.0 and radar_m <= 2600.0)
                or (radar_m <= 800.0 and spd < 150.0)
            )
            if (
                deploy_legs
                and not legs_deployed
                and deploy_legs_fn is not None
                and legs_deployed_fn is not None
                and under_chutes_for_legs
                and (now - last_leg_try) >= 2.0
            ):
                last_leg_try = now
                warp.stop(ctx)
                log.info("Deploying landing legs under chutes at %.0f m radar (%.1f m/s).", radar_m, spd)
                changed = deploy_legs_fn(v, True)
                if changed > 0 or legs_deployed_fn(v):
                    legs_deployed = True
                    legs_deployed_at = now
                    record_event(ctx, "reentry", "Landing Legs Deployed", srf_frame=srf_ref)

            eta_ground = radar_m / max(0.5, -vspd) if vspd < -0.5 else 999.0

            if sit in ("landed", "splashed"):
                warp.stop(ctx)
                play_jingle("touchdown")
                log.info("Touchdown confirmed (%s).", sit)
                if peak_reentry_g > 0.0 or peak_chute_g > 0.0:
                    log.info(
                        "Reentry peak G-load: %.2f g reentry | %.2f g post-chute (max %.2f g).",
                        peak_reentry_g,
                        peak_chute_g,
                        max(peak_reentry_g, peak_chute_g),
                    )
                record_sample(ctx, "surface", force=True, srf_frame=srf_ref)
                record_event(ctx, "surface", f"Touchdown ({sit})", srf_frame=srf_ref)
                break
            elif alt_km > rails_warp_floor_km:
                retro_err = _sas_retrograde_angle_deg(v)
                if retro_err is not None and retro_err > _RETROGRADE_ALIGN_DEG:
                    warp.stop(ctx)
                else:
                    warp.hold(ctx, rails=2)
            elif any_semi or any_full:
                chute_pw = (
                    0
                    if chute_state_changed
                    else select_chute_physics_warp(
                        any_semi=any_semi,
                        all_full=all_full,
                        vspd_ms=vspd,
                        radar_m=radar_m,
                        eta_ground_s=eta_ground,
                        next_semi_deploy_alt_m=next_semi_deploy_alt,
                        time_since_semi_s=(now - semi_seen_at) if semi_seen_at is not None else 999.0,
                        time_since_full_s=(now - full_seen_at) if full_seen_at is not None else 999.0,
                        legs_pending=bool(deploy_legs and not legs_deployed),
                        time_since_legs_s=(now - legs_deployed_at) if legs_deployed_at is not None else 999.0,
                        mains_pending=bool(has_drogues and main_chutes and not mains_armed),
                        awaiting_main_deploy=awaiting_main_deploy,
                        alt_km=alt_km,
                        any_drogue_semi=bool(semi_drogues),
                        all_drogues_full=all_drogues_full,
                        drogue_deploy_alt_m=drogue_deploy_alt_m,
                        main_deploy_alt_m=main_deploy_alt_m,
                        main_arm_alt_km=eff_main_arm_alt_km,
                        main_fallback_radar_m=float(main_chute_fallback_radar_m),
                    )
                )
                if chute_pw > 0 and peak_skin <= 900.0:
                    warp.hold(ctx, physics=chute_pw)
                else:
                    warp.stop(ctx)
            elif thermal_hold_1x:
                warp.stop(ctx)
            elif last_cmd is not None and last_cmd.mode != "exo_coast":
                if last_cmd.max_physics_warp > 0:
                    warp.hold(ctx, physics=last_cmd.max_physics_warp)
                else:
                    warp.stop(ctx)
            elif alt_km > phys3_warp_floor_km:
                retro_err = _sas_retrograde_angle_deg(v)
                if retro_err is not None and retro_err > _RETROGRADE_ALIGN_DEG:
                    warp.stop(ctx)
                else:
                    warp.hold(ctx, physics=3)
            elif spd > 600.0:
                warp.hold(ctx, physics=1)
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

            if last_cmd is not None and not any_semi and not any_full and last_cmd.mode == "propulsive_trim":
                sleep_s = 0.10
            elif awaiting_main_deploy:
                sleep_s = 0.10
            elif last_cmd is not None and not any_semi and not any_full and last_cmd.mode in ("aero_guided", "blackout_hold"):
                sleep_s = 0.25
            else:
                sleep_s = 0.5
            time.sleep(sleep_s)
    finally:
        warp.stop(ctx)
        if engines_ever_activated or trim_engines_on or last_throttle > 0.0:
            try:
                _shutdown_trim_engines(ctx.vessel)
            except Exception:
                pass
        if airbrakes_on and airbrake_part:
            try:
                _set_reentry_airbrakes(ctx.vessel, False, part_name=airbrake_part)
            except Exception:
                pass
        if smart_ass_used:
            set_smart_ass(ctx, "off")
        if use_traj:
            try:
                tr.always_update = prev_always_update
            except Exception:
                pass
        clear_guidance_status()
