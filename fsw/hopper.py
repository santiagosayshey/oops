"""Optimal airless suborbital hop controller (minimum-energy Lambert boost + ZEM/ZEV PDG)."""

from __future__ import annotations

import math
import time

from .connection import FlightContext, stage_dv_ms
from .landing import wait_until_settled
from .log import get_logger, play_jingle
from .maneuver import clear_nodes, set_smart_ass
from .outcomes import BurnedOut, Failed, Ok, Outcome, Tipped
from .pdg import (
    AIM_ALT_M as _AIM_ALT_M,
    AIM_DESCENT_MS as _AIM_DESCENT_MS,
    PDG_ACCEL_LIMIT_FRAC as _PDG_ACCEL_LIMIT_FRAC,
    PDG_TERMINAL_LIMIT_FRAC as _PDG_TERMINAL_LIMIT_FRAC,
    SUICIDE_TRIGGER_FRAC as _SUICIDE_TRIGGER_FRAC,
    TERMINAL_MAX_TILT_DEG as _TERMINAL_MAX_TILT_DEG,
    Vec3,
    adaptive_pdg_limits as _adaptive_pdg_limits,
    add as _add,
    alignment_gate as _alignment_gate,
    bf_to_inert_vel as _bf_to_inert_vel,
    compute_pdg_command,
    compute_terminal_command,
    cross as _cross,
    dot as _dot,
    effective_gravity_bf as _effective_gravity_bf,
    great_circle_distance_m as _great_circle_distance_m,
    norm as _norm,
    pdg_eval as _pdg_eval,
    pdg_min_clearance as _pdg_min_clearance,
    predict_ballistic_impact,
    rk4_ballistic_impact as _rk4_ballistic_impact,
    rotate_around_omega as _rotate_around_omega,
    scale as _scale,
    should_start_braking,
    sub as _sub,
    unit as _unit,
)
from .recorder import record_event, record_sample
from . import warp

log = get_logger("hopper")

__all__ = [
    "Vec3",
    "minimum_energy_hop_dv",
    "predict_ballistic_impact",
    "compute_boost_guidance",
    "compute_pdg_command",
    "should_start_braking",
    "compute_terminal_command",
    "hop_to_target",
    "_PDG_ACCEL_LIMIT_FRAC",
    "_PDG_TERMINAL_LIMIT_FRAC",
    "_SUICIDE_TRIGGER_FRAC",
    "_TERMINAL_MAX_TILT_DEG",
    "_rk4_ballistic_impact",
    "_pdg_eval",
    "_pdg_min_clearance",
]

# Control & safety constants
_MIN_PITCH_DEG = 70.0
_MIN_BODY_TWR = 1.5
_DV_SAFETY_FACTOR = 1.35
_LOW_TWR_DV_SAFETY_FACTOR = 1.50
_MIN_BOOST_THROTTLE = 0.08
_LOOP_DT_S = 0.05


# ---------------------------------------------------------------------------
# Airless Lambert Transfer Helpers
# ---------------------------------------------------------------------------


def _lambert_conic(
    r1_inert: Vec3,
    r2_inert: Vec3,
    mu: float,
    a_ratio: float = 1.0,
    lofted: bool = False,
) -> tuple[Vec3, Vec3, float]:
    """Return exact Keplerian transfer `(v1_inert, v2_inert, t_flight)` for `a = a_ratio * a_min`.

    Uses Battin's closed-form short-way Lambert solution:
    - `a_ratio = 1.0`: minimum-energy ellipse (`alpha = pi`).
    - `a_ratio > 1.0, lofted=False`: flatter depressed ellipses (slashes gravity losses at low TWR).
    - `a_ratio > 1.0, lofted=True`: steeper lofted ellipses (`alpha = 2*pi - alpha_0`) to clear
      tall intermediate terrain ridges/crater walls.
    """
    r1 = _norm(r1_inert)
    r2 = _norm(r2_inert)
    chord_vec = _sub(r2_inert, r1_inert)
    c = _norm(chord_vec)
    if c <= 1e-3:
        return ((0.0, 0.0, 0.0), (0.0, 0.0, 0.0), 0.0)

    s = 0.5 * (r1 + r2 + c)
    s_minus_c = max(1e-6, s - c)
    a_min = 0.5 * s
    a = max(a_min, a_ratio * a_min)

    u1 = _scale(r1_inert, 1.0 / r1)
    u2 = _scale(r2_inert, 1.0 / r2)
    uc = _scale(chord_vec, 1.0 / c)

    sin_half_alpha = math.sqrt(max(0.0, min(1.0, s / (2.0 * a))))
    sin_half_beta = math.sqrt(max(0.0, min(1.0, s_minus_c / (2.0 * a))))
    cos_half_alpha = math.sqrt(max(0.0, 1.0 - sin_half_alpha * sin_half_alpha))
    cos_half_beta = math.sqrt(max(0.0, 1.0 - sin_half_beta * sin_half_beta))

    alpha0 = 2.0 * math.asin(sin_half_alpha)
    beta = 2.0 * math.asin(sin_half_beta)

    scale = math.sqrt(mu / (4.0 * a))
    a_mag = scale * (cos_half_alpha / max(1e-9, sin_half_alpha))
    a_coef = -a_mag if lofted else a_mag
    b_coef = scale * (cos_half_beta / max(1e-9, sin_half_beta))

    v1_inert = _add(_scale(uc, b_coef + a_coef), _scale(u1, b_coef - a_coef))
    v2_inert = _add(_scale(uc, b_coef + a_coef), _scale(u2, -(b_coef - a_coef)))
    if lofted:
        alpha_term = 2.0 * math.pi - (alpha0 - math.sin(alpha0))
    else:
        alpha_term = alpha0 - math.sin(alpha0)
    t_flight = math.sqrt((a * a * a) / mu) * (alpha_term - (beta - math.sin(beta)))
    return v1_inert, v2_inert, t_flight


def _orbit_apoapsis_radius(r_inert: Vec3, v_inert: Vec3, mu: float) -> float:
    """Return apoapsis radius (m) of inertial state `(r_inert, v_inert)`, or `inf` if hyperbolic."""
    r_mag = _norm(r_inert)
    if r_mag <= 1e-3 or mu <= 0.0:
        return 0.0
    v2 = _dot(v_inert, v_inert)
    eps = 0.5 * v2 - mu / r_mag
    if eps >= -1e-6:
        return float("inf")
    a_orb = -mu / (2.0 * eps)
    rdv = _dot(r_inert, v_inert)
    e_vec = _scale(_sub(_scale(r_inert, v2 - mu / r_mag), _scale(v_inert, rdv)), 1.0 / mu)
    return a_orb * (1.0 + _norm(e_vec))


def _predict_ballistic_radius_at(r_inert: Vec3, v_inert: Vec3, mu: float, dt_s: float) -> float:
    """Predict radial distance (m) after `dt_s` of ballistic coast using 16-step RK4."""
    if dt_s <= 0.0:
        return _norm(r_inert)
    n_steps = max(8, min(64, int(math.ceil(dt_s / 5.0))))
    h = dt_s / n_steps
    r = r_inert
    v = v_inert

    def acc(pos: Vec3) -> Vec3:
        rm = _norm(pos)
        return _scale(pos, -mu / max(1.0, rm * rm * rm))

    for _ in range(n_steps):
        k1r, k1v = v, acc(r)
        k2r = _add(v, _scale(k1v, 0.5 * h))
        k2v = acc(_add(r, _scale(k1r, 0.5 * h)))
        k3r = _add(v, _scale(k2v, 0.5 * h))
        k3v = acc(_add(r, _scale(k2r, 0.5 * h)))
        k4r = _add(v, _scale(k3v, h))
        k4v = acc(_add(r, _scale(k3r, h)))
        r = _add(r, _scale(_add(_add(k1r, _scale(_add(k2r, k3r), 2.0)), k4r), h / 6.0))
        v = _add(v, _scale(_add(_add(k1v, _scale(_add(k2v, k3v), 2.0)), k4v), h / 6.0))
    return _norm(r)


def _finite_burn_time(dv_vec: Vec3, g_vec: Vec3, max_accel: float) -> float:
    """Return exact constant-thrust burn time `t_b` solving `|dv_vec - g_vec * t_b| = a * t_b`."""
    dv_n = _norm(dv_vec)
    if dv_n <= 1e-6:
        return 0.0
    g_mag = _norm(g_vec)
    a_eff = max(max_accel, 1.15 * g_mag)
    qa = a_eff * a_eff - g_mag * g_mag
    qb = 2.0 * _dot(dv_vec, g_vec)
    qc = -(dv_n * dv_n)
    return (-qb + math.sqrt(max(0.0, qb * qb - 4.0 * qa * qc))) / max(1e-6, 2.0 * qa)


def _min_hop_apoapsis_radius(r1_mag: float, r2_mag: float, chord_m: float, r_terrain_peak: float = 0.0) -> float:
    """Return required minimum apoapsis radius (m) clearing start, target, and intermediate peaks."""
    return max(r1_mag, r2_mag, r_terrain_peak) + max(300.0, 0.05 * chord_m)


def _optimal_hop_lambert(
    r1_bf: Vec3,
    v1_bf: Vec3,
    r_tgt_bf: Vec3,
    mu: float,
    omega_vec: Vec3,
    max_accel: float,
    r_terrain_peak: float = 0.0,
) -> tuple[Vec3, float]:
    """Select the finite-TWR delta-v-optimal transfer `(v_req_inert, t_flight)` to `r_tgt_bf`.

    Evaluates depressed (`lofted=False`) and lofted (`lofted=True`) Battin Lambert branches,
    enforcing apoapsis clearance `>= max(|r1|, |r_tgt|, r_terrain_peak) + max(300 m, 5% chord)`
    so intermediate crater walls and ridges are cleared cleanly.
    """
    r1_mag = max(1.0, _norm(r1_bf))
    r2_mag = max(1.0, _norm(r_tgt_bf))
    u1 = _scale(r1_bf, 1.0 / r1_mag)
    g1_vec = _scale(r1_bf, -mu / (r1_mag * r1_mag * r1_mag))

    chord_m = _norm(_sub(r_tgt_bf, r1_bf))
    s_est = 0.5 * (r1_mag + r2_mag + chord_m)
    c_over_s = min(0.95, chord_m / max(1.0, s_est))
    v1_inert = _bf_to_inert_vel(r1_bf, v1_bf, omega_vec)
    min_ap_r = _min_hop_apoapsis_radius(r1_mag, r2_mag, chord_m, r_terrain_peak)

    candidates: list[tuple[float, bool]] = [
        (0.0, False),
        (0.12, False),
        (0.24, False),
        (0.36, False),
        (0.48, False),
        (0.60, False),
        (0.72, False),
    ]
    if r_terrain_peak > 0.0:
        candidates.extend(
            (
                (0.15, True),
                (0.30, True),
                (0.45, True),
                (0.60, True),
                (0.75, True),
                (0.86, True),
                (0.93, True),
            )
        )

    best_v1: Vec3 | None = None
    best_t = 0.0
    best_cost = 1e18
    fallback_v1: Vec3 | None = None
    fallback_t = 0.0
    fallback_ap = -1.0

    for u_val, lofted in candidates:
        if lofted:
            ratio = 1.0 / max(0.04, 1.0 - u_val * max(c_over_s, 0.25))
        else:
            ratio = 1.0 / max(0.05, 1.0 - u_val * c_over_s)

        r2_inert = r_tgt_bf
        v_req = (0.0, 0.0, 0.0)
        v_arr = (0.0, 0.0, 0.0)
        t_flt = 0.0
        for _ in range(3):
            v_req, v_arr, t_flt = _lambert_conic(r1_bf, r2_inert, mu, a_ratio=ratio, lofted=lofted)
            r2_inert = _rotate_around_omega(r_tgt_bf, omega_vec, t_flt)

        r_ap = _orbit_apoapsis_radius(r1_bf, v_req, mu)
        if not math.isfinite(r_ap):
            continue
        if r_ap > fallback_ap:
            fallback_ap = r_ap
            fallback_v1 = v_req
            fallback_t = t_flt

        if r_terrain_peak > 0.0 or u_val > 0.0:
            if r_ap < min_ap_r:
                continue
        if (not lofted) and u_val > 0.0:
            v_req_bf = _sub(v_req, _cross(omega_vec, r1_bf))
            v_req_up = _dot(v_req_bf, u1)
            v_req_mag = _norm(v_req_bf)
            if v_req_up < 0.26 * v_req_mag:
                continue

        dv_launch = _sub(v_req, v1_inert)
        t_boost = _finite_burn_time(dv_launch, g1_vec, max_accel)

        u2 = _unit(r2_inert)
        g2_vec = _scale(u2, -mu / (r2_mag * r2_mag))
        v_arr_bf = _sub(v_arr, _cross(omega_vec, r2_inert))
        dv_brake = _scale(v_arr_bf, -1.0)
        t_brake = _finite_burn_time(dv_brake, g2_vec, 0.92 * max_accel)

        cost = t_boost + t_brake
        if cost < best_cost:
            best_cost = cost
            best_v1 = v_req
            best_t = t_flt

    if best_v1 is None:
        assert fallback_v1 is not None
        return fallback_v1, fallback_t
    return best_v1, best_t


# ---------------------------------------------------------------------------
# Public Airless Hop Guidance Functions
# ---------------------------------------------------------------------------


def minimum_energy_hop_dv(radius_m: float, mu: float, dist_m: float) -> float:
    """Return exact Keplerian minimum-energy hop delta-v (launch + symmetric landing, m/s)."""
    if dist_m <= 0.0 or radius_m <= 0.0 or mu <= 0.0:
        return 0.0
    phi = min(0.5 * math.pi, dist_m / (2.0 * radius_m))
    v_circ = math.sqrt(mu / radius_m)
    sin_phi = math.sin(phi)
    return 2.0 * v_circ * math.sqrt((2.0 * sin_phi) / (1.0 + sin_phi))


def compute_boost_guidance(
    r_bf: Vec3,
    v_bf: Vec3,
    r_tgt_bf: Vec3,
    mu: float,
    omega_vec: Vec3,
    max_accel: float,
    r_terrain_peak: float = 0.0,
) -> tuple[Vec3, float, float]:
    """Compute minimum-energy boost direction, throttle `[0, 1]`, and remaining boost dV (m/s).

    Solves the rotating-target finite-TWR Lambert problem from current position `r_bf`
    to `r_tgt_bf` (accounting for elevation delta, intermediate `r_terrain_peak` clearance,
    and body rotation during flight), steers along the gravity-compensated velocity-to-be-gained
    vector, tapers throttle smoothly in the final ~3-5%, and commands precision MECO
    (`throttle = 0.0`) when predicted downrange impact reaches target with safe apoapsis.
    """
    u_up = _unit(r_bf)
    r_mag = max(1.0, _norm(r_bf))
    r_tgt_mag = _norm(r_tgt_bf)
    v_inert = _bf_to_inert_vel(r_bf, v_bf, omega_vec)

    v_req_inert, _ = _optimal_hop_lambert(
        r_bf, v_bf, r_tgt_bf, mu, omega_vec, max_accel, r_terrain_peak=r_terrain_peak
    )

    dv_vec = _sub(v_req_inert, v_inert)
    dv_rem = _norm(dv_vec)

    u_tgt = _unit(r_tgt_bf)
    chord_proj = _sub(r_tgt_bf, r_bf)
    chord_tang = _sub(chord_proj, _scale(u_tgt, _dot(chord_proj, u_tgt)))
    u_downrange = _unit(chord_tang, fallback=u_up)
    chord_len = max(1.0, _norm(chord_proj))

    ap_clear = True
    if r_terrain_peak > 0.0:
        min_ap_r = _min_hop_apoapsis_radius(r_mag, r_tgt_mag, chord_len, r_terrain_peak)
        ap_clear = _orbit_apoapsis_radius(r_bf, v_inert, mu) >= (min_ap_r - 25.0)

    imp = predict_ballistic_impact(r_inert=r_bf, v_inert=v_inert, mu=mu, target_radius_m=r_tgt_mag, omega_vec=omega_vec)
    if imp is not None and ap_clear:
        r_imp_bf, _ = imp
        err_vec = _sub(r_imp_bf, r_tgt_bf)
        downrange_err = _dot(err_vec, u_downrange)
        miss_m = _norm(err_vec)
        if downrange_err >= 0.0 and (dv_rem < max(15.0, 0.12 * _norm(v_req_inert)) or miss_m < 0.05 * chord_len):
            return (_unit(dv_vec, fallback=u_up), 0.0, dv_rem)

    if dv_rem <= 0.30:
        return (_unit(dv_vec, fallback=u_up), 0.0, dv_rem)

    g_vec = _scale(r_bf, -mu / (r_mag * r_mag * r_mag))
    g_mag = _norm(g_vec)
    a_eff = max(max_accel, 1.15 * g_mag)
    qa = a_eff * a_eff - g_mag * g_mag
    qb = 2.0 * _dot(dv_vec, g_vec)
    qc = -(dv_rem * dv_rem)
    t_b = (-qb + math.sqrt(max(0.0, qb * qb - 4.0 * qa * qc))) / max(1e-6, 2.0 * qa)
    lead_scale = min(1.0, dv_rem / max(5.0, 2.0 * g_mag))
    a_cmd = _sub(dv_vec, _scale(g_vec, t_b * lead_scale))
    cmd_dir = _unit(a_cmd, fallback=u_up)

    if _dot(cmd_dir, u_up) < 0.05 and dv_rem > 5.0:
        horiz = _sub(cmd_dir, _scale(u_up, _dot(cmd_dir, u_up)))
        cmd_dir = _unit(_add(_scale(_unit(horiz, fallback=u_downrange), 0.998), _scale(u_up, 0.06)))

    min_thr = max(_MIN_BOOST_THROTTLE, min(0.85, 1.45 * g_mag / max(0.1, max_accel)))
    taper_dv = max(3.0, min(12.0, 0.8 * max(0.5, max_accel), 0.04 * max(20.0, _norm(v_req_inert))))
    if dv_rem < taper_dv:
        throttle = max(min_thr, min(1.0, dv_rem / taper_dv))
    else:
        throttle = 1.0

    return (cmd_dir, throttle, dv_rem)


# ---------------------------------------------------------------------------
# Live kRPC Execution Wrapper
# ---------------------------------------------------------------------------


def _set_legs_deployed(vessel, deployed: bool) -> None:
    """Deploy or retract landing gear and deployable landing legs cleanly."""
    try:
        vessel.control.gear = deployed
    except Exception:
        pass
    for leg in vessel.parts.legs:
        try:
            if leg.deployable and leg.deployed != deployed:
                leg.deployed = deployed
        except Exception:
            pass


def _sample_track_terrain_peak(body, r_start: Vec3, r_tgt: Vec3, radius_m: float, n_samples: int = 20) -> float:
    """Sample `body.surface_height` at `n_samples` great-circle points and return peak radius (m)."""
    u0 = _unit(r_start)
    u1 = _unit(r_tgt)
    cos_a = max(-1.0, min(1.0, _dot(u0, u1)))
    ang = math.acos(cos_a)
    sin_a = math.sin(ang)
    peak_r = max(_norm(r_start), _norm(r_tgt))
    steps = max(2, n_samples)
    for i in range(steps):
        frac = i / (steps - 1)
        if sin_a < 1e-6:
            u = _unit(_add(_scale(u0, 1.0 - frac), _scale(u1, frac)))
        else:
            w0 = math.sin((1.0 - frac) * ang) / sin_a
            w1 = math.sin(frac * ang) / sin_a
            u = _unit(_add(_scale(u0, w0), _scale(u1, w1)))
        lat_i = math.degrees(math.asin(max(-1.0, min(1.0, u[1]))))
        lon_i = math.degrees(math.atan2(u[2], u[0]))
        try:
            h_i = float(body.surface_height(lat_i, lon_i))
            if math.isfinite(h_i):
                peak_r = max(peak_r, radius_m + h_i)
        except Exception:
            pass
    return peak_r


def hop_to_target(
    ctx: FlightContext,
    lat: float,
    lon: float,
    *,
    touchdown_speed: float = 0.6,
    clearance_m: float = 60.0,
    max_dv_ms: float | None = None,
    autowarp: bool = True,
    wait_comms: bool = True,
) -> Outcome:
    """Fly an autonomous, delta-v-optimal airless suborbital hop to `(lat, lon)`.

    Executes 5 phases using native kRPC `vessel.auto_pilot` in `body.reference_frame`:
    CLIMB -> BOOST (minimum-energy Lambert + precision MECO) -> COAST (pre-align + optional
    rails warp) -> BRAKING (ZEM/ZEV optimal suicide burn) -> TERMINAL (vertical flare & settle).
    """
    if wait_comms:
        ctx.wait_for_comms()

    v = ctx.vessel
    body = v.orbit.body
    body_frame = body.reference_frame

    # --- Hard pre-flight guards (return before lighting engines) ---
    if body.has_atmosphere:
        return Failed(reason=f"hop_to_target requires an airless body ({body.name} has an atmosphere).")

    fl_srf = v.flight(v.surface_reference_frame)
    pitch_deg = float(fl_srf.pitch)
    if pitch_deg < _MIN_PITCH_DEG:
        return Tipped(
            pitch_deg=pitch_deg,
            detail=f"Vessel tilted on surface (pitch={pitch_deg:.1f} deg < {_MIN_PITCH_DEG:.0f} deg).",
        )

    radius_m = float(body.equatorial_radius)
    mu = float(body.gravitational_parameter)
    # KSP body.reference_frame is left-handed (+X=0E, +Y=North, +Z=90E); prograde spin is -Y.
    omega_vec: Vec3 = (0.0, -float(body.rotational_speed), 0.0)

    r_start: Vec3 = tuple(float(x) for x in v.position(body_frame))  # type: ignore[assignment]
    r_tgt: Vec3 = tuple(float(x) for x in body.surface_position(lat, lon, body_frame))  # type: ignore[assignment]
    dist_m = _great_circle_distance_m(r_start, r_tgt, radius_m)

    if dist_m <= 15.0:
        log.info("Already within %.1f m of target (lat=%+.3f, lon=%+.3f) on %s.", dist_m, lat, lon, body.name)
        return Ok(detail=f"Already at target ({dist_m:.1f} m)")

    r_terrain_peak = _sample_track_terrain_peak(body, r_start, r_tgt, radius_m, n_samples=20)
    peak_elev_m = r_terrain_peak - radius_m

    if v.situation.name == "landed":
        com_foot_m = max(0.0, min(15.0, float(v.flight(body_frame).surface_altitude)))
    else:
        com_foot_m = 0.0

    r_start_mag = _norm(r_start)
    g_local = mu / max(1.0, r_start_mag * r_start_mag)
    max_thrust = float(v.available_thrust)
    mass_kg = float(v.mass)
    twr = max_thrust / max(1.0, mass_kg * g_local)
    if max_thrust <= 0.0:
        return Failed(reason="No active thrust available (check active engines / fuel).")
    if twr < _MIN_BODY_TWR:
        return Failed(reason=f"Body TWR {twr:.2f} too low for hop on {body.name} (require >= {_MIN_BODY_TWR:.1f}).")

    ideal_dv = minimum_energy_hop_dv(radius_m, mu, dist_m)
    dv_factor = _DV_SAFETY_FACTOR if twr >= 2.5 else _LOW_TWR_DV_SAFETY_FACTOR
    req_dv = dv_factor * ideal_dv + 20.0
    avail_dv = stage_dv_ms(ctx, total=False)
    if avail_dv < req_dv:
        return Failed(
            reason=(
                f"Insufficient active-stage dV for {dist_m / 1000.0:.1f} km hop on {body.name}: "
                f"{avail_dv:.0f} m/s < {req_dv:.0f} m/s ({dv_factor:.2f}x ideal {ideal_dv:.0f} m/s)."
            )
        )
    if max_dv_ms is not None and req_dv > max_dv_ms:
        return Failed(
            reason=f"Required hop dV {req_dv:.0f} m/s exceeds max_dv_ms={max_dv_ms:.0f} m/s (ideal {ideal_dv:.0f} m/s)."
        )

    dh_m = _norm(r_tgt) - r_start_mag
    log.info(
        "Hop on %s: %.2f km (dH %+.0f m, peak %+.0f m, CoM-foot %.1f m) to (lat=%+.3f, lon=%+.3f) | TWR %.2f | dV %.0f m/s (ideal %.0f m/s).",
        body.name,
        dist_m / 1000.0,
        dh_m,
        peak_elev_m,
        com_foot_m,
        lat,
        lon,
        twr,
        avail_dv,
        ideal_dv,
    )

    try:
        ctx.mj.ascent_guidance.enabled = False
        ctx.mj.landing_guidance.abort_autoland()
    except Exception:
        pass
    clear_nodes(ctx)
    set_smart_ass(ctx, "off")
    warp.stop(ctx)

    u_start_up = _unit(r_start)
    u_tgt_up = _unit(r_tgt)
    r_aim_bf = _add(r_tgt, _scale(u_tgt_up, com_foot_m + _AIM_ALT_M))
    v_aim_bf = _scale(u_tgt_up, -_AIM_DESCENT_MS)

    phase = "CLIMB"
    legs_retracted = False
    legs_deployed = False
    coast_warped = False
    t_go_prev: float | None = None
    dry_since: float | None = None
    last_debug = 0.0
    last_info = 0.0

    record_sample(ctx, "ascent", force=True, srf_frame=body_frame)
    record_event(ctx, "ascent", f"Hop Liftoff ({body.name}, {dist_m / 1000.0:.1f} km)", srf_frame=body_frame)

    try:
        v.control.sas = False
        v.control.throttle = 0.0
        ap = v.auto_pilot
        ap.reference_frame = body_frame
        ap.target_roll = float("nan")
        ap.target_direction = u_start_up
        ap.engaged = True

        while True:
            v = ctx.vessel
            sit = v.situation.name
            fl = v.flight(body_frame)
            r_bf: Vec3 = tuple(float(x) for x in v.position(body_frame))  # type: ignore[assignment]
            v_bf: Vec3 = tuple(float(x) for x in v.velocity(body_frame))  # type: ignore[assignment]
            cur_dir: Vec3 = tuple(float(x) for x in v.direction(body_frame))  # type: ignore[assignment]

            radar_m = float(fl.surface_altitude)
            foot_agl = max(0.0, radar_m - com_foot_m)
            u_local = _unit(r_bf)
            v_up = _dot(v_bf, u_local)
            v_horiz_vec = _sub(v_bf, _scale(u_local, v_up))
            h_spd = _norm(v_horiz_vec)

            mass_now = max(1.0, float(v.mass))
            max_thrust_now = float(v.available_thrust)
            max_accel = max_thrust_now / mass_now
            r_now_mag = _norm(r_bf)
            g_mag = mu / max(1.0, r_now_mag * r_now_mag)
            now = time.monotonic()

            if phase in ("CLIMB", "BOOST"):
                rec_phase = "ascent"
            elif phase == "COAST":
                rec_phase = "coast"
            else:
                rec_phase = "landing"
            record_sample(ctx, rec_phase, srf_frame=body_frame)

            if phase == "COAST" and sit in ("landed", "splashed"):
                v.control.throttle = 0.0
                return Failed(
                    reason=(
                        f"Unexpected ground contact during hop COAST on {body.name} "
                        f"(lat={fl.latitude:+.3f}, lon={fl.longitude:+.3f}, spd={float(fl.speed):.1f} m/s)."
                    )
                )

            if phase in ("BRAKING", "TERMINAL") and sit in ("landed", "splashed"):
                v.control.throttle = 0.0
                ap.engaged = False
                v.control.sas = True
                miss_m = _norm(_sub(r_bf, r_tgt))
                play_jingle("touchdown")
                log.info(
                    "Hop touchdown on %s (lat=%+.3f, lon=%+.3f, miss %.1f m, spd %.2f m/s).",
                    body.name,
                    fl.latitude,
                    fl.longitude,
                    miss_m,
                    float(fl.speed),
                )
                record_sample(ctx, "surface", force=True, srf_frame=body_frame)
                record_event(ctx, "surface", f"Hop Touchdown ({miss_m:.0f} m)", srf_frame=body_frame)
                res = wait_until_settled(ctx, hold_sec=4.0)
                if isinstance(res, Ok):
                    return Ok(detail=f"Landed {miss_m:.1f} m from target ({body.name})")
                return res

            cmd_dir = u_local
            raw_thr = 0.0
            err_deg = 0.0
            diag_extra = ""

            if phase == "CLIMB":
                if foot_agl > 15.0:
                    blend = min(1.0, (foot_agl - 15.0) / max(10.0, clearance_m - 15.0))
                    boost_dir, _, _ = compute_boost_guidance(
                        r_bf, v_bf, r_aim_bf, mu, omega_vec, max_accel, r_terrain_peak=r_terrain_peak
                    )
                    cmd_dir = _unit(_add(_scale(u_start_up, 1.0 - 0.85 * blend), _scale(boost_dir, 0.85 * blend)))
                else:
                    cmd_dir = u_start_up
                raw_thr = 1.0
                climb_max_err = 35.0 if foot_agl < 10.0 else 25.0
                gated_thr, err_deg = _alignment_gate(cur_dir, cmd_dir, raw_thr, max_err_deg=climb_max_err)
                ap.target_direction = cmd_dir
                v.control.throttle = gated_thr

                if not legs_retracted and foot_agl > 15.0:
                    _set_legs_deployed(v, False)
                    legs_retracted = True

                climbed = (foot_agl >= clearance_m) or ((r_now_mag - r_start_mag) >= clearance_m and foot_agl >= 20.0)
                if climbed and v_up >= 4.0:
                    phase = "BOOST"
                    log.info("Hop CLIMB -> BOOST (AGL %.0f m, Vspd %+.1f m/s).", foot_agl, v_up)
                    record_event(ctx, "ascent", "Hop Boost", srf_frame=body_frame)
                diag_extra = f"agl={foot_agl:.0f}m"

            elif phase == "BOOST":
                cmd_dir, raw_thr, dv_rem = compute_boost_guidance(
                    r_bf, v_bf, r_aim_bf, mu, omega_vec, max_accel, r_terrain_peak=r_terrain_peak
                )
                ap.target_direction = cmd_dir
                if raw_thr <= 0.0:
                    v.control.throttle = 0.0
                    phase = "COAST"
                    log.info("Hop BOOST -> COAST (MECO, dV_rem %.1f m/s, AGL %.0f m).", dv_rem, foot_agl)
                    record_sample(ctx, "coast", force=True, srf_frame=body_frame)
                    record_event(ctx, "coast", "Hop MECO", srf_frame=body_frame)
                    continue
                gated_thr, err_deg = _alignment_gate(cur_dir, cmd_dir, raw_thr, max_err_deg=25.0)
                v.control.throttle = gated_thr
                diag_extra = f"dv_rem={dv_rem:.1f}m/s"

            elif phase == "COAST":
                v.control.throttle = 0.0
                ignite, cmd_dir, thr_prev, t_go_opt, t_imp = should_start_braking(
                    r_bf, v_bf, r_aim_bf, v_aim_bf, mu, omega_vec, max_accel, t_go_prev=None
                )
                ap.target_direction = cmd_dir
                _, err_deg = _alignment_gate(cur_dir, cmd_dir, 0.0)

                if ignite:
                    phase = "BRAKING"
                    t_go_prev = t_go_opt
                    log.info(
                        "Hop COAST -> BRAKING (AGL %.0f m, Vspd %+.1f m/s, Hspd %.1f m/s, t_go %.1f s).",
                        foot_agl,
                        v_up,
                        h_spd,
                        t_go_opt,
                    )
                    record_sample(ctx, "landing", force=True, srf_frame=body_frame)
                    record_event(ctx, "landing", "Hop Suicide Burn", srf_frame=body_frame)
                    continue

                can_warp = autowarp and getattr(ctx, "autowarp", True)
                warp_floor_r = r_terrain_peak + 1500.0
                if can_warp and not coast_warped and t_imp is not None and r_now_mag > warp_floor_r and err_deg < 12.0:
                    _, _, trig_frac = _adaptive_pdg_limits(max_accel, g_mag)
                    a_eff = max(0.3, trig_frac * max_accel - 0.5 * g_mag)
                    v_imp_est = math.sqrt(_dot(v_bf, v_bf) + 2.0 * g_mag * max(0.0, r_now_mag - _norm(r_tgt)))
                    t_burn_est = v_imp_est / a_eff
                    warp_dt = t_imp - 0.95 * t_burn_est - 25.0
                    if warp_dt > 35.0:
                        v_inert_now = _bf_to_inert_vel(r_bf, v_bf, omega_vec)
                        r_end_warp = _predict_ballistic_radius_at(r_bf, v_inert_now, mu, warp_dt)
                        if r_end_warp > warp_floor_r:
                            coast_warped = True
                            ap.engaged = False
                            warp.warp_to(ctx, float(ctx.sc.ut) + warp_dt, label=f"Hop coast ({body.name})")
                            ap.reference_frame = body_frame
                            ap.target_roll = float("nan")
                            ap.target_direction = cmd_dir
                            ap.engaged = True
                            continue

                t_imp_str = f"{t_imp:.0f}s" if t_imp is not None else "?"
                diag_extra = f"t_imp={t_imp_str} t_go={t_go_opt:.1f}s thr_p={thr_prev:.2f}"

            elif phase == "BRAKING":
                g_eff = _effective_gravity_bf(r_bf, v_bf, mu, omega_vec)
                cmd_dir, raw_thr, t_go = compute_pdg_command(
                    r_bf, v_bf, r_aim_bf, v_aim_bf, g_eff, max_accel, t_go_prev=t_go_prev
                )
                t_go_prev = t_go
                ap.target_direction = cmd_dir

                if not legs_deployed and (foot_agl < 150.0 or t_go < 10.0):
                    _set_legs_deployed(v, True)
                    legs_deployed = True
                    log.info("Deploying landing legs (AGL %.0f m, t_go %.1f s).", foot_agl, t_go)

                gated_thr, err_deg = _alignment_gate(cur_dir, cmd_dir, raw_thr, max_err_deg=35.0)
                v.control.throttle = gated_thr

                dist_aim = _norm(_sub(r_bf, r_aim_bf))
                if (
                    (foot_agl <= 26.0 and h_spd <= 0.8)
                    or (t_go <= 1.2 and foot_agl <= 32.0 and h_spd <= 0.8)
                    or (dist_aim <= 6.0 and h_spd <= 0.8)
                    or foot_agl <= 12.0
                ):
                    phase = "TERMINAL"
                    if not legs_deployed:
                        _set_legs_deployed(v, True)
                        legs_deployed = True
                    log.info(
                        "Hop BRAKING -> TERMINAL (AGL %.1f m, Vspd %+.1f m/s, Hspd %.2f m/s).",
                        foot_agl,
                        v_up,
                        h_spd,
                    )
                    record_event(ctx, "landing", "Hop Terminal Flare", srf_frame=body_frame)
                    continue
                diag_extra = f"t_go={t_go:.1f}s dist={dist_aim:.0f}m"

            elif phase == "TERMINAL":
                cmd_dir, raw_thr = compute_terminal_command(
                    foot_agl, v_up, v_horiz_vec, u_local, g_mag, max_accel, touchdown_speed
                )
                ap.target_direction = cmd_dir
                gated_thr, err_deg = _alignment_gate(cur_dir, cmd_dir, raw_thr, max_err_deg=45.0)
                v.control.throttle = gated_thr
                diag_extra = f"agl={foot_agl:.1f}m"

            if v.control.throttle > 0.05 and float(v.thrust) < 0.1:
                if dry_since is None:
                    dry_since = now
                elif (now - dry_since) >= 1.5:
                    return BurnedOut(detail=f"Hop engine burnout during {phase} at radar {radar_m:.0f} m.")
            else:
                dry_since = None

            if (now - last_info) >= 15.0:
                log.info(
                    "Hop [%s]: Radar %.0f m | Vspd %+.1f m/s | Hspd %.1f m/s | Err %.1f deg | %s",
                    phase,
                    radar_m,
                    v_up,
                    h_spd,
                    err_deg,
                    diag_extra,
                )
                last_info = now
                last_debug = now
            elif (now - last_debug) >= 2.0:
                log.debug(
                    "Hop [%s] Radar %7.1f m | Vspd %+6.1f m/s | Hspd %5.1f m/s | Thr %3.0f%% | Err %4.1f deg | %s",
                    phase,
                    radar_m,
                    v_up,
                    h_spd,
                    v.control.throttle * 100.0,
                    err_deg,
                    diag_extra,
                )
                last_debug = now

            time.sleep(_LOOP_DT_S)
    except KeyboardInterrupt:
        log.warning("KeyboardInterrupt — aborting hop controller and cutting throttle.")
        raise
    finally:
        try:
            ctx.vessel.control.throttle = 0.0
        except Exception:
            pass
        try:
            ctx.vessel.auto_pilot.engaged = False
        except Exception:
            pass
        try:
            ctx.vessel.control.sas = True
        except Exception:
            pass
        warp.stop(ctx)
        record_sample(ctx, "surface", force=True, srf_frame=body_frame)
