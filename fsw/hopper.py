"""Optimal airless suborbital hop controller (minimum-energy Lambert boost + ZEM/ZEV PDG)."""

from __future__ import annotations

import math
import time

from .connection import FlightContext
from .landing import wait_until_settled
from .log import get_logger, play_jingle
from .maneuver import clear_nodes, set_smart_ass
from .outcomes import BurnedOut, Failed, Ok, Outcome, Tipped
from .recorder import record_event, record_sample
from . import warp

log = get_logger("hopper")

Vec3 = tuple[float, float, float]

# Control & safety constants
_MIN_PITCH_DEG = 70.0
_MIN_BODY_TWR = 1.5
_DV_SAFETY_FACTOR = 1.35
_LOW_TWR_DV_SAFETY_FACTOR = 1.50
_MIN_BOOST_THROTTLE = 0.08
_PDG_ACCEL_LIMIT_FRAC = 0.76
_PDG_TERMINAL_LIMIT_FRAC = 0.72
_SUICIDE_TRIGGER_FRAC = 0.72
_AIM_ALT_M = 25.0
_AIM_DESCENT_MS = 1.5
_TERMINAL_MAX_TILT_DEG = 10.0
_LOOP_DT_S = 0.05


# ---------------------------------------------------------------------------
# Pure-Python 3D vector & coordinate helpers (zero external dependencies)
# ---------------------------------------------------------------------------


def _add(a: Vec3, b: Vec3) -> Vec3:
    return (a[0] + b[0], a[1] + b[1], a[2] + b[2])


def _sub(a: Vec3, b: Vec3) -> Vec3:
    return (a[0] - b[0], a[1] - b[1], a[2] - b[2])


def _scale(a: Vec3, s: float) -> Vec3:
    return (a[0] * s, a[1] * s, a[2] * s)


def _dot(a: Vec3, b: Vec3) -> float:
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def _cross(a: Vec3, b: Vec3) -> Vec3:
    return (
        a[1] * b[2] - a[2] * b[1],
        a[2] * b[0] - a[0] * b[2],
        a[0] * b[1] - a[1] * b[0],
    )


def _norm(a: Vec3) -> float:
    return math.sqrt(a[0] * a[0] + a[1] * a[1] + a[2] * a[2])


def _unit(a: Vec3, fallback: Vec3 = (0.0, 1.0, 0.0)) -> Vec3:
    n = _norm(a)
    if n <= 1e-12:
        return fallback
    return (a[0] / n, a[1] / n, a[2] / n)


def _rotate_around_omega(v: Vec3, omega_vec: Vec3, dt: float) -> Vec3:
    """Rotate `v` by `exp([omega_vec]_x * dt)` using Rodrigues' formula.

    In KSP's left-handed `body.reference_frame` (+X=0E, +Y=North, +Z=90E), a prograde
    eastward-rotating body has `omega_vec = (0, -rotational_speed, 0)` so that
    `v_inert = v_bf + cross(omega_vec, r_bf)` moves surface points eastward (+Z at +X).
    Passing `+dt` maps a body-fixed point at `t=0` to its inertial position at `t=dt`;
    passing `-dt` maps an inertial position at `t=dt` back into the body-fixed frame.
    """
    w = _norm(omega_vec)
    if w <= 1e-12 or abs(dt) <= 1e-12:
        return v
    u = (omega_vec[0] / w, omega_vec[1] / w, omega_vec[2] / w)
    theta = w * dt
    c = math.cos(theta)
    s = math.sin(theta)
    uxv = _cross(u, v)
    udotv = _dot(u, v)
    k = udotv * (1.0 - c)
    return (
        v[0] * c + uxv[0] * s + u[0] * k,
        v[1] * c + uxv[1] * s + u[1] * k,
        v[2] * c + uxv[2] * s + u[2] * k,
    )


def _bf_to_inert_vel(r_bf: Vec3, v_bf: Vec3, omega_vec: Vec3) -> Vec3:
    """Convert body-fixed velocity to instantaneous inertial velocity at `t = 0`."""
    return _add(v_bf, _cross(omega_vec, r_bf))


def _effective_gravity_bf(r_bf: Vec3, v_bf: Vec3, mu: float, omega_vec: Vec3) -> Vec3:
    """Return total body-fixed gravitational + Coriolis + centrifugal acceleration vector."""
    r = _norm(r_bf)
    if r <= 1e-6:
        return (0.0, 0.0, 0.0)
    g_grav = _scale(r_bf, -mu / (r * r * r))
    coriolis = _scale(_cross(omega_vec, v_bf), -2.0)
    centrifugal = _scale(_cross(omega_vec, _cross(omega_vec, r_bf)), -1.0)
    return _add(_add(g_grav, coriolis), centrifugal)


def _great_circle_distance_m(r1: Vec3, r2: Vec3, radius_m: float) -> float:
    """Return great-circle surface arc distance (m) between two position vectors on `radius_m`."""
    u1 = _unit(r1)
    u2 = _unit(r2)
    cos_a = max(-1.0, min(1.0, _dot(u1, u2)))
    return radius_m * math.acos(cos_a)


def _rk4_ballistic_impact(
    r_inert: Vec3,
    v_inert: Vec3,
    mu: float,
    target_radius_m: float,
    omega_vec: Vec3,
    max_time_s: float = 3600.0,
) -> tuple[Vec3, float] | None:
    """Fallback RK4 ballistic impact predictor for near-radial or parabolic states."""
    r = r_inert
    v = v_inert
    t = 0.0
    dt = 1.0
    prev_r = r
    prev_t = 0.0

    def accel(pos: Vec3) -> Vec3:
        rm = _norm(pos)
        return _scale(pos, -mu / max(1.0, rm * rm * rm))

    while t < max_time_s:
        rm = _norm(r)
        vr = _dot(r, v) / max(1.0, rm)
        if rm <= target_radius_m and vr <= 0.0:
            if t <= 0.0:
                return (_rotate_around_omega(r, omega_vec, 0.0), 0.0)
            r0_m = _norm(prev_r)
            frac = max(0.0, min(1.0, (r0_m - target_radius_m) / max(1e-6, r0_m - rm)))
            t_imp = prev_t + frac * (t - prev_t)
            r_imp = _add(prev_r, _scale(_sub(r, prev_r), frac))
            return (_rotate_around_omega(r_imp, omega_vec, -t_imp), t_imp)

        # Adaptive step size: smaller near target altitude
        h_rem = abs(rm - target_radius_m)
        dt = max(0.25, min(5.0, 0.2 * h_rem / max(10.0, _norm(v))))
        prev_r = r
        prev_t = t

        k1_r = v
        k1_v = accel(r)
        r2 = _add(r, _scale(k1_r, 0.5 * dt))
        v2 = _add(v, _scale(k1_v, 0.5 * dt))
        k2_r = v2
        k2_v = accel(r2)
        r3 = _add(r, _scale(k2_r, 0.5 * dt))
        v3 = _add(v, _scale(k2_v, 0.5 * dt))
        k3_r = v3
        k3_v = accel(r3)
        r4 = _add(r, _scale(k3_r, dt))
        v4 = _add(v, _scale(k3_v, dt))
        k4_r = v4
        k4_v = accel(r4)

        r = _add(r, _scale(_add(_add(k1_r, _scale(_add(k2_r, k3_r), 2.0)), k4_r), dt / 6.0))
        v = _add(v, _scale(_add(_add(k1_v, _scale(_add(k2_v, k3_v), 2.0)), k4_v), dt / 6.0))
        t += dt
    return None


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

    # Depressed candidates (low-TWR gravity-loss reduction) + lofted candidates (ridge clearance).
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
        # Add lofted branch ratios (a = a_min / (1 - u_loft * c/s), plus high-loft ratios for tall walls).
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
            # For steep lofting over tall ridges on short hops, scale `a` directly above `a_min`.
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

        # Enforce terrain-peak apoapsis clearance on all candidates when r_terrain_peak > 0,
        # and on all depressed candidates unconditionally.
        if r_terrain_peak > 0.0 or u_val > 0.0:
            if r_ap < min_ap_r:
                continue
        if (not lofted) and u_val > 0.0:
            v_req_bf = _sub(v_req, _cross(omega_vec, r1_bf))
            v_req_up = _dot(v_req_bf, u1)
            v_req_mag = _norm(v_req_bf)
            if v_req_up < 0.26 * v_req_mag:
                continue

        # Estimate total finite-burn launch + braking time (proportional to total dV).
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


def _adaptive_pdg_limits(max_accel: float, g_mag: float) -> tuple[float, float, float]:
    """Return `(a0_limit_frac, a1_limit_frac, suicide_trigger_frac)` scaled for body TWR.

    Sizes nominal ZEM/ZEV braking at ~72-76% throttle (reserving ~24-28% peak headroom up
    to 0.95+ for slope/perturbation recovery) while lifting low-TWR (`<= 2.2`) limits to
    86-90% so net deceleration (`a_max - g`) remains crisp.
    """
    twr = max_accel / max(1e-6, g_mag)
    if twr <= 2.2:
        return (0.90, 0.86, 0.85)
    if twr <= 3.0:
        frac = (twr - 2.2) / 0.8
        return (
            0.90 - (0.90 - _PDG_ACCEL_LIMIT_FRAC) * frac,
            0.86 - (0.86 - _PDG_TERMINAL_LIMIT_FRAC) * frac,
            0.85 - (0.85 - _SUICIDE_TRIGGER_FRAC) * frac,
        )
    return (_PDG_ACCEL_LIMIT_FRAC, _PDG_TERMINAL_LIMIT_FRAC, _SUICIDE_TRIGGER_FRAC)


# ---------------------------------------------------------------------------
# Public Pure-Python Guidance Core (offline-testable without kRPC)
# ---------------------------------------------------------------------------


def minimum_energy_hop_dv(radius_m: float, mu: float, dist_m: float) -> float:
    """Return exact Keplerian minimum-energy hop delta-v (launch + symmetric landing, m/s)."""
    if dist_m <= 0.0 or radius_m <= 0.0 or mu <= 0.0:
        return 0.0
    phi = min(0.5 * math.pi, dist_m / (2.0 * radius_m))
    v_circ = math.sqrt(mu / radius_m)
    sin_phi = math.sin(phi)
    return 2.0 * v_circ * math.sqrt((2.0 * sin_phi) / (1.0 + sin_phi))


def predict_ballistic_impact(
    r_inert: Vec3,
    v_inert: Vec3,
    mu: float,
    target_radius_m: float,
    omega_vec: Vec3,
) -> tuple[Vec3, float] | None:
    """Predict suborbital ballistic impact `(r_imp_bf, t_imp_s)` on a rotating sphere of `target_radius_m`.

    Uses exact Keplerian conic intersection with Lagrange `f, g` propagation (with RK4 fallback
    for near-vertical radial states), rotating the inertial impact position into the body-fixed
    frame at `t = t_imp_s`. Returns `None` if the trajectory never crosses `target_radius_m` descending.
    """
    r_mag = _norm(r_inert)
    v_mag = _norm(v_inert)
    if r_mag <= 1e-3 or mu <= 0.0:
        return None

    rdotv = _dot(r_inert, v_inert)
    if r_mag <= target_radius_m and rdotv <= 0.0:
        return (r_inert, 0.0)

    eps = 0.5 * v_mag * v_mag - mu / r_mag
    if eps >= -1e-6:
        if rdotv >= 0.0:
            return None
        return _rk4_ballistic_impact(r_inert, v_inert, mu, target_radius_m, omega_vec)

    h_vec = _cross(r_inert, v_inert)
    h_mag = _norm(h_vec)
    a = -mu / (2.0 * eps)
    # Eccentricity vector
    e_vec = _scale(
        _sub(_scale(r_inert, v_mag * v_mag - mu / r_mag), _scale(v_inert, rdotv)),
        1.0 / mu,
    )
    e = _norm(e_vec)

    if e >= 0.999999 or h_mag < 1e-3 * r_mag * max(1.0, v_mag):
        return _rk4_ballistic_impact(r_inert, v_inert, mu, target_radius_m, omega_vec)

    r_ap = a * (1.0 + e)
    r_pe = a * (1.0 - e)
    if r_ap < target_radius_m or r_pe > target_radius_m:
        return None

    sqrt_mu_a = math.sqrt(mu * a)
    cos_e0 = max(-1.0, min(1.0, (1.0 - r_mag / a) / e))
    sin_e0 = max(-1.0, min(1.0, rdotv / (e * sqrt_mu_a)))
    e0 = math.atan2(sin_e0, cos_e0)
    if e0 < 0.0:
        e0 += 2.0 * math.pi

    cos_e_imp = max(-1.0, min(1.0, (1.0 - target_radius_m / a) / e))
    e_imp = 2.0 * math.pi - math.acos(cos_e_imp)
    if e0 > e_imp + 1e-9:
        return (r_inert, 0.0)

    m0 = e0 - e * math.sin(e0)
    m_imp = e_imp - e * math.sin(e_imp)
    n = math.sqrt(mu / (a * a * a))
    t_imp = max(0.0, (m_imp - m0) / n)

    de = e_imp - e0
    f = 1.0 - (a / r_mag) * (1.0 - math.cos(de))
    g = t_imp - math.sqrt((a * a * a) / mu) * (de - math.sin(de))
    r_imp_inert = _add(_scale(r_inert, f), _scale(v_inert, g))
    r_imp_bf = _rotate_around_omega(r_imp_inert, omega_vec, -t_imp)
    return (r_imp_bf, t_imp)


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

    # Finite-TWR optimal rotating-target Lambert solution (depressed at low TWR, lofted over tall ridges).
    v_req_inert, _ = _optimal_hop_lambert(
        r_bf, v_bf, r_tgt_bf, mu, omega_vec, max_accel, r_terrain_peak=r_terrain_peak
    )

    dv_vec = _sub(v_req_inert, v_inert)
    dv_rem = _norm(dv_vec)

    # Downrange tangent unit vector at target for overshoot / MECO detection.
    u_tgt = _unit(r_tgt_bf)
    chord_proj = _sub(r_tgt_bf, r_bf)
    chord_tang = _sub(chord_proj, _scale(u_tgt, _dot(chord_proj, u_tgt)))
    u_downrange = _unit(chord_tang, fallback=u_up)
    chord_len = max(1.0, _norm(chord_proj))

    # Require apoapsis clearance before permitting early downrange-overshoot MECO when clearing a ridge.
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

    # Exact finite-burn gravity-compensated boost steering:
    # Solve |dv_vec - g_vec * t_b| = a_eff * t_b so vertical & horizontal velocities hit v_req together.
    g_vec = _scale(r_bf, -mu / (r_mag * r_mag * r_mag))
    g_mag = _norm(g_vec)
    a_eff = max(max_accel, 1.15 * g_mag)
    qa = a_eff * a_eff - g_mag * g_mag
    qb = 2.0 * _dot(dv_vec, g_vec)
    qc = -(dv_rem * dv_rem)
    t_b = (-qb + math.sqrt(max(0.0, qb * qb - 4.0 * qa * qc))) / max(1e-6, 2.0 * qa)
    # Apply gravity lead during bulk boost; taper smoothly to pure dv_vec near MECO.
    lead_scale = min(1.0, dv_rem / max(5.0, 2.0 * g_mag))
    a_cmd = _sub(dv_vec, _scale(g_vec, t_b * lead_scale))
    cmd_dir = _unit(a_cmd, fallback=u_up)

    # Keep thrust direction above local horizon while near surface so we never point downward.
    if _dot(cmd_dir, u_up) < 0.05 and dv_rem > 5.0:
        horiz = _sub(cmd_dir, _scale(u_up, _dot(cmd_dir, u_up)))
        cmd_dir = _unit(_add(_scale(_unit(horiz, fallback=u_downrange), 0.998), _scale(u_up, 0.06)))

    # Smooth throttle taper in the final ~3-5% while keeping thrust strictly above gravity so MECO never stalls.
    min_thr = max(_MIN_BOOST_THROTTLE, min(0.85, 1.45 * g_mag / max(0.1, max_accel)))
    taper_dv = max(3.0, min(12.0, 0.8 * max(0.5, max_accel), 0.04 * max(20.0, _norm(v_req_inert))))
    if dv_rem < taper_dv:
        throttle = max(min_thr, min(1.0, dv_rem / taper_dv))
    else:
        throttle = 1.0

    return (cmd_dir, throttle, dv_rem)


def _pdg_eval(
    r_bf: Vec3,
    v_bf: Vec3,
    r_aim_bf: Vec3,
    v_aim_bf: Vec3,
    g_vec: Vec3,
    t_go: float,
) -> tuple[Vec3, Vec3, float, float]:
    """Return `(a0, a1, a_peak, dv_est)` for a linear ZEM/ZEV trajectory of duration `t_go`."""
    inv_t = 1.0 / t_go
    inv_t2 = inv_t * inv_t
    # ZEM = r_aim - (r + v*t + 0.5*g*t^2)
    zem = _sub(r_aim_bf, _add(_add(r_bf, _scale(v_bf, t_go)), _scale(g_vec, 0.5 * t_go * t_go)))
    # ZEV = v_aim - (v + g*t)
    zev = _sub(v_aim_bf, _add(v_bf, _scale(g_vec, t_go)))
    a0 = _sub(_scale(zem, 6.0 * inv_t2), _scale(zev, 2.0 * inv_t))
    a1 = _sub(_scale(zev, 4.0 * inv_t), _scale(zem, 6.0 * inv_t2))
    a0_n = _norm(a0)
    a1_n = _norm(a1)
    a_peak = a0_n if a0_n >= a1_n else a1_n
    # 3-point Simpson integration of ||a(tau)|| over [0, t_go] -> exact propellant dV proxy.
    a_mid_n = _norm(_scale(_add(a0, a1), 0.5))
    dv_est = (t_go / 6.0) * (a0_n + 4.0 * a_mid_n + a1_n)
    return (a0, a1, a_peak, dv_est)


def _pdg_min_clearance(
    r_bf: Vec3,
    v_bf: Vec3,
    g_vec: Vec3,
    a0: Vec3,
    a1: Vec3,
    t_go: float,
    r_floor_m: float,
) -> float:
    """Return minimum radial clearance (m) above `r_floor_m` along the cubic ZEM/ZEV arc."""
    da = _sub(a1, a0)
    ga0 = _add(g_vec, a0)
    min_clr = 1e9
    for frac in (0.2, 0.4, 0.6, 0.8):
        tau = frac * t_go
        tau2 = tau * tau
        pos = _add(
            _add(r_bf, _scale(v_bf, tau)),
            _add(_scale(ga0, 0.5 * tau2), _scale(da, (tau2 * tau) / (6.0 * t_go))),
        )
        clr = _norm(pos) - r_floor_m
        if clr < min_clr:
            min_clr = clr
    return min_clr


def compute_pdg_command(
    r_bf: Vec3,
    v_bf: Vec3,
    r_aim_bf: Vec3,
    v_aim_bf: Vec3,
    g_vec: Vec3,
    max_accel: float,
    t_go_prev: float | None = None,
) -> tuple[Vec3, float, float]:
    """Compute Apollo/SpaceX ZEM/ZEV optimal powered descent command `(thrust_dir, throttle, t_go)`.

    Minimizes quadratic control effort `integral ||a(t)||^2 dt` over `t_go > 0` subject to
    peak-acceleration headroom `max(||a(0)||, ||a(t_go)||) <= 0.85 * max_accel` and radial
    terrain-clearance protection so the cubic trajectory never dips below the aim altitude.
    """
    u_up = _unit(r_aim_bf)
    r_aim_mag = _norm(r_aim_bf)
    g_mag = _norm(g_vec)
    v_mag = _norm(v_bf)
    dist_mag = _norm(_sub(r_aim_bf, r_bf))

    u_local = _unit(r_bf)
    a0_lim_frac, a1_lim_frac, _ = _adaptive_pdg_limits(max_accel, g_mag)
    a0_limit = a0_lim_frac * max(0.1, max_accel)
    a1_limit = a1_lim_frac * max(0.1, max_accel)
    r_floor_m = min(_norm(r_bf), r_aim_mag) - 3.0

    def score(t_go: float) -> float:
        a0, a1, _, dv_est = _pdg_eval(r_bf, v_bf, r_aim_bf, v_aim_bf, g_vec, t_go)
        a0_n = _norm(a0)
        a1_n = _norm(a1)
        pen = 0.0
        if a0_n > a0_limit:
            over = (a0_n - a0_limit) / max(0.1, a0_limit)
            pen += 1e6 * (1.0 + over * over)
        if a1_n > a1_limit:
            over = (a1_n - a1_limit) / max(0.1, a1_limit)
            pen += 1e6 * (1.0 + over * over)
        # Disallow downward initial thrust (prevents wasteful dive-and-slam solutions).
        if _dot(a0, u_local) < 0.0:
            pen += 2e5 * (1.0 + (-_dot(a0, u_local)))
        min_clr = _pdg_min_clearance(r_bf, v_bf, g_vec, a0, a1, t_go, r_floor_m)
        if min_clr < 0.0:
            pen += 5e5 * (1.0 + (-min_clr) * 0.1)
        return dv_est + pen

    # Dynamic search bounds for t_go.
    t_min = 0.6
    a_net = max(0.3, max_accel - g_mag)
    t_scale = max(25.0, 3.0 * v_mag / a_net + 2.5 * math.sqrt(max(1.0, dist_mag) / max(0.2, g_mag)))
    t_max = min(600.0, max(80.0, t_scale))

    if t_go_prev is not None and t_go_prev > 0.8:
        lo_s = max(t_min, 0.55 * t_go_prev)
        hi_s = min(t_max, max(lo_s + 4.0, 1.45 * t_go_prev))
        n_grid = 20
        best_t = lo_s
        best_s = score(lo_s)
        for i in range(1, n_grid + 1):
            tg = lo_s + (hi_s - lo_s) * (i / n_grid)
            sc = score(tg)
            if sc < best_s:
                best_s = sc
                best_t = tg
        # If local window had a penalty, fall back to full log-spaced scan.
        if best_s >= 5e5:
            t_go_prev = None

    if t_go_prev is None or t_go_prev <= 0.8:
        log_lo = math.log(t_min)
        log_hi = math.log(t_max)
        n_grid = 36
        best_t = t_min
        best_s = score(t_min)
        for i in range(1, n_grid + 1):
            tg = math.exp(log_lo + (log_hi - log_lo) * (i / n_grid))
            sc = score(tg)
            if sc < best_s:
                best_s = sc
                best_t = tg
        lo_s = max(t_min, best_t * 0.72)
        hi_s = min(t_max, best_t * 1.38)
    else:
        span = max(0.4, 0.12 * best_t)
        lo_s = max(t_min, best_t - span)
        hi_s = min(t_max, best_t + span)

    # Golden-section refinement (14 iterations -> ~0.1% t_go precision).
    inv_phi = 0.6180339887498949
    c_pt = hi_s - inv_phi * (hi_s - lo_s)
    d_pt = lo_s + inv_phi * (hi_s - lo_s)
    fc = score(c_pt)
    fd = score(d_pt)
    for _ in range(14):
        if fc < fd:
            hi_s = d_pt
            d_pt = c_pt
            fd = fc
            c_pt = hi_s - inv_phi * (hi_s - lo_s)
            fc = score(c_pt)
        else:
            lo_s = c_pt
            c_pt = d_pt
            fc = fd
            d_pt = lo_s + inv_phi * (hi_s - lo_s)
            fd = score(d_pt)
    t_go = 0.5 * (lo_s + hi_s)

    a0, _, _, _ = _pdg_eval(r_bf, v_bf, r_aim_bf, v_aim_bf, g_vec, t_go)

    # Hard vertical terrain-clearance protection when close to or below aim altitude.
    h_above_aim = _norm(r_bf) - r_aim_mag
    v_up = _dot(v_bf, u_local)
    a_up = _dot(a0, u_local)
    if h_above_aim < 40.0 and v_up < -1.0:
        # Ensure vertical deceleration can arrest descent above ground.
        h_stop_avail = max(4.0, h_above_aim + _AIM_ALT_M - 3.0)
        a_up_need = g_mag + (v_up * v_up) / (2.0 * h_stop_avail)
        a_up_need = min(max_accel, a_up_need)
        if a_up < a_up_need:
            a_horiz = _sub(a0, _scale(u_local, a_up))
            a_h_cap = math.sqrt(max(0.0, max_accel * max_accel - a_up_need * a_up_need))
            a_h_n = _norm(a_horiz)
            if a_h_n > a_h_cap and a_h_n > 1e-6:
                a_horiz = _scale(a_horiz, a_h_cap / a_h_n)
            a0 = _add(_scale(u_local, a_up_need), a_horiz)
    elif a_up < 0.05 * g_mag and h_above_aim < 150.0:
        a_horiz = _sub(a0, _scale(u_local, a_up))
        a0 = _add(_scale(u_local, 0.05 * g_mag), a_horiz)

    # Straighten smoothly toward vertical in the final ~2.2 s before terminal handoff
    # so the vessel never enters TERMINAL mid-slew with a sideways thrust kick.
    if t_go < 2.2 and h_above_aim < 24.0 and _norm(_sub(v_bf, _scale(u_local, v_up))) < 5.0:
        a_up_now = max(0.3 * g_mag, _dot(a0, u_local))
        a_horiz_now = _sub(a0, _scale(u_local, _dot(a0, u_local)))
        max_tilt_deg = 8.0 + 17.0 * max(0.0, min(1.0, (t_go - 0.6) / 1.6))
        a_h_lim = a_up_now * math.tan(math.radians(max_tilt_deg))
        a_h_n = _norm(a_horiz_now)
        if a_h_n > a_h_lim and a_h_n > 1e-6:
            a_horiz_now = _scale(a_horiz_now, a_h_lim / a_h_n)
            a0 = _add(_scale(u_local, a_up_now), a_horiz_now)

    a_mag = _norm(a0)
    if a_mag <= 1e-4:
        return (u_up, 0.0, t_go)

    cmd_dir = _scale(a0, 1.0 / a_mag)
    throttle = max(0.0, min(1.0, a_mag / max(0.1, max_accel)))
    return (cmd_dir, throttle, t_go)


def should_start_braking(
    r_bf: Vec3,
    v_bf: Vec3,
    r_aim_bf: Vec3,
    v_aim_bf: Vec3,
    mu: float,
    omega_vec: Vec3,
    max_accel: float,
    t_go_prev: float | None = None,
) -> tuple[bool, Vec3, float, float, float | None]:
    """Evaluate suicide-burn ignition trigger during COAST.

    Returns `(ignite, cmd_dir_bf, throttle_preview, t_go_opt, t_imp_s)`.
    Minimizes `a_peak(t_go) = max(||a(0)||, ||a(t_go)||)` over `t_go > 0`; ignites
    once the minimum required peak thrust reaches the suicide-burn band (`>= 82%` max_accel)
    or ballistic time-to-impact reaches the burn-start margin.
    """
    g_eff = _effective_gravity_bf(r_bf, v_bf, mu, omega_vec)
    g_mag = _norm(g_eff)
    v_mag = _norm(v_bf)
    dist_mag = _norm(_sub(r_aim_bf, r_bf))

    # Find t_go that minimizes peak acceleration a_peak(t_go) = max(|a0|, |a1|)
    # strictly over ABOVE-GROUND trajectories (never dipping below target altitude).
    r_aim_mag = _norm(r_aim_bf)
    r_floor_m = min(_norm(r_bf), r_aim_mag) - 2.0
    a_net = max(0.3, max_accel - g_mag)
    t_lo = 1.0
    t_hi = min(600.0, max(80.0, 3.0 * v_mag / a_net + 2.5 * math.sqrt(max(1.0, dist_mag) / max(0.2, g_mag))))
    log_lo = math.log(t_lo)
    log_hi = math.log(t_hi)

    def peak_score(tg: float) -> float:
        a0, a1, a_peak, _ = _pdg_eval(r_bf, v_bf, r_aim_bf, v_aim_bf, g_eff, tg)
        min_clr = _pdg_min_clearance(r_bf, v_bf, g_eff, a0, a1, tg, r_floor_m)
        if min_clr < 0.0:
            return a_peak + 1e4 * (1.0 + (-min_clr) * 0.1)
        return a_peak

    best_t = t_lo
    best_sc = 1e12
    for i in range(36):
        tg = math.exp(log_lo + (log_hi - log_lo) * (i / 35.0))
        sc = peak_score(tg)
        if sc < best_sc:
            best_sc = sc
            best_t = tg

    # Refine around best_t with golden-section search.
    lo_s = max(t_lo, best_t * 0.72)
    hi_s = min(t_hi, best_t * 1.38)
    inv_phi = 0.6180339887498949
    c_pt = hi_s - inv_phi * (hi_s - lo_s)
    d_pt = lo_s + inv_phi * (hi_s - lo_s)
    fc = peak_score(c_pt)
    fd = peak_score(d_pt)
    for _ in range(12):
        if fc < fd:
            hi_s = d_pt
            d_pt = c_pt
            fd = fc
            c_pt = hi_s - inv_phi * (hi_s - lo_s)
            fc = peak_score(c_pt)
        else:
            lo_s = c_pt
            c_pt = d_pt
            fc = fd
            d_pt = lo_s + inv_phi * (hi_s - lo_s)
            fd = peak_score(d_pt)
    t_go = 0.5 * (lo_s + hi_s)
    best_a0, best_a1, best_peak, _ = _pdg_eval(r_bf, v_bf, r_aim_bf, v_aim_bf, g_eff, t_go)
    best_clr = _pdg_min_clearance(r_bf, v_bf, g_eff, best_a0, best_a1, t_go, r_floor_m)
    cmd_dir = _unit(best_a0, fallback=_unit(r_bf))
    thr_prev = max(0.0, min(1.0, best_peak / max(0.1, max_accel)))

    v_inert = _bf_to_inert_vel(r_bf, v_bf, omega_vec)
    imp = predict_ballistic_impact(r_bf, v_inert, mu, r_aim_mag - _AIM_ALT_M, omega_vec)
    t_imp = imp[1] if imp is not None else None

    u_local = _unit(r_bf)
    v_up = _dot(v_bf, u_local)
    h_above_tgt = _norm(r_bf) - (r_aim_mag - _AIM_ALT_M)

    _, _, trig_frac = _adaptive_pdg_limits(max_accel, g_mag)

    ignite = False
    if best_peak >= trig_frac * max_accel:
        ignite = True
    elif t_imp is not None and t_imp <= 4.0 and v_up < 0.0:
        ignite = True
    elif v_up < -1.0 and h_above_tgt <= max(40.0, 1.15 * (v_up * v_up) / max(0.3, 2.0 * (max_accel - g_mag))):
        ignite = True

    # Check unused best_clr variable cleanly
    _ = best_clr
    return (ignite, cmd_dir, thr_prev, t_go, t_imp)


def compute_terminal_command(
    radar_m: float,
    v_up: float,
    v_horiz_vec: Vec3,
    u_up: Vec3,
    g_mag: float,
    max_accel: float,
    touchdown_speed: float,
) -> tuple[Vec3, float]:
    """Compute final vertical flare & touchdown command `(thrust_dir, throttle)`.

    Nulls residual horizontal velocity while capping tilt at `<= 10 deg` from vertical
    so legs touch down square, tracking `v_up_cmd = -clamp(0.22 * radar_m, touchdown_speed, 3.5)`.
    """
    v_up_cmd = -max(touchdown_speed, min(3.5, 0.22 * max(0.0, radar_m)))
    a_up = g_mag + 1.8 * (v_up_cmd - v_up)
    a_up = max(0.15 * g_mag, min(max_accel, a_up))

    a_horiz = _scale(v_horiz_vec, -1.6)
    max_tilt_tan = math.tan(math.radians(_TERMINAL_MAX_TILT_DEG))
    a_h_max = a_up * max_tilt_tan
    a_h_n = _norm(a_horiz)
    if a_h_n > a_h_max and a_h_n > 1e-9:
        a_horiz = _scale(a_horiz, a_h_max / a_h_n)

    a_vec = _add(_scale(u_up, a_up), a_horiz)
    a_mag = _norm(a_vec)
    if a_mag <= 1e-6:
        return (u_up, 0.0)
    cmd_dir = _scale(a_vec, 1.0 / a_mag)
    throttle = max(0.0, min(1.0, a_mag / max(0.1, max_accel)))
    return (cmd_dir, throttle)


# ---------------------------------------------------------------------------
# Live kRPC Execution Wrapper
# ---------------------------------------------------------------------------


def _active_stage_dv_ms(ctx: FlightContext) -> float:
    """Return active-stage vacuum delta-v (m/s) via KER, or 0.0 if unavailable."""
    v = ctx.vessel
    try:
        ker = getattr(ctx.conn, "kerbal_engineer_redux", None)
        if ker is not None and ker.available:
            stages = list(ker.stages(v))
            if not stages:
                return 0.0
            cur = v.control.current_stage
            for s in stages:
                if s.number == cur:
                    return max(0.0, float(s.delta_v))
            for s in reversed(stages):
                if s.delta_v > 0.0:
                    return float(s.delta_v)
    except Exception as exc:
        log.warning("KER delta-v query failed: %s", exc)
    return 0.0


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


def _alignment_gate(cur_dir: Vec3, cmd_dir: Vec3, throttle: float, max_err_deg: float = 25.0) -> tuple[float, float]:
    """Return `(gated_throttle, err_deg)` applying cosine alignment gating."""
    cos_err = max(-1.0, min(1.0, _dot(_unit(cur_dir), _unit(cmd_dir))))
    err_deg = math.degrees(math.acos(cos_err))
    if throttle <= 0.0:
        return (0.0, err_deg)
    if err_deg > max_err_deg:
        return (0.0, err_deg)
    return (throttle * (cos_err * cos_err), err_deg)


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

    # Sample intermediate terrain along the great-circle track to clear ridges and crater walls.
    r_terrain_peak = _sample_track_terrain_peak(body, r_start, r_tgt, radius_m, n_samples=20)
    peak_elev_m = r_terrain_peak - radius_m

    # Measure vessel CoM-to-footpad offset while resting on surface so terminal flare targets true foot AGL.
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
    avail_dv = _active_stage_dv_ms(ctx)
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

    # Disarm MechJeb before engaging native kRPC AutoPilot inside the guarded try/finally block.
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

            # Fail immediately if unexpected ground contact occurs during ballistic COAST.
            if phase == "COAST" and sit in ("landed", "splashed"):
                v.control.throttle = 0.0
                return Failed(
                    reason=(
                        f"Unexpected ground contact during hop COAST on {body.name} "
                        f"(lat={fl.latitude:+.3f}, lon={fl.longitude:+.3f}, spd={float(fl.speed):.1f} m/s)."
                    )
                )

            # Check touchdown during powered descent phases.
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
                # Climb vertically off the pad; once clear of legs (foot_agl > 15 m), smoothly
                # blend toward the boost azimuth so BOOST begins without a zero-throttle slew stall.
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

                # Optional rails warp across long ballistic coasts once aligned and strictly above peak terrain + 1500 m.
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

            # Burnout guard whenever commanding active thrust.
            if v.control.throttle > 0.05 and float(v.thrust) < 0.1:
                if dry_since is None:
                    dry_since = now
                elif (now - dry_since) >= 1.5:
                    return BurnedOut(detail=f"Hop engine burnout during {phase} at radar {radar_m:.0f} m.")
            else:
                dry_since = None

            # Structured logging: INFO only on slow cadence, DEBUG at 2 s.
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
