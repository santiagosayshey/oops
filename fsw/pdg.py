"""Pure-Python ZEM/ZEV powered-descent guidance, rotating-frame kinematics, and 3D vector math."""

from __future__ import annotations

import math

from .geo import vector_great_circle_distance_m

Vec3 = tuple[float, float, float]

# Nominal PDG throttle headroom & terminal-flare constants
PDG_ACCEL_LIMIT_FRAC = 0.76
PDG_TERMINAL_LIMIT_FRAC = 0.72
SUICIDE_TRIGGER_FRAC = 0.72
AIM_ALT_M = 25.0
AIM_DESCENT_MS = 1.5
TERMINAL_MAX_TILT_DEG = 10.0


# ---------------------------------------------------------------------------
# Pure-Python 3D vector primitives (zero external dependencies)
# ---------------------------------------------------------------------------


def add(a: Vec3, b: Vec3) -> Vec3:
    """Return the component-wise 3D vector sum `a + b`."""
    return (a[0] + b[0], a[1] + b[1], a[2] + b[2])


def sub(a: Vec3, b: Vec3) -> Vec3:
    """Return the component-wise 3D vector difference `a - b`."""
    return (a[0] - b[0], a[1] - b[1], a[2] - b[2])


def scale(a: Vec3, s: float) -> Vec3:
    """Return 3D vector `a` multiplied by scalar `s`."""
    return (a[0] * s, a[1] * s, a[2] * s)


def dot(a: Vec3, b: Vec3) -> float:
    """Return the 3D dot product `a · b`."""
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def cross(a: Vec3, b: Vec3) -> Vec3:
    """Return the 3D cross product `a x b`."""
    return (
        a[1] * b[2] - a[2] * b[1],
        a[2] * b[0] - a[0] * b[2],
        a[0] * b[1] - a[1] * b[0],
    )


def norm(a: Vec3) -> float:
    """Return the Euclidean magnitude `||a||` of a 3D vector."""
    return math.sqrt(a[0] * a[0] + a[1] * a[1] + a[2] * a[2])


def unit(a: Vec3, fallback: Vec3 = (0.0, 1.0, 0.0)) -> Vec3:
    """Return the unit vector along `a`, or `fallback` if `||a|| <= 1e-12`."""
    n = norm(a)
    if n <= 1e-12:
        return fallback
    return (a[0] / n, a[1] / n, a[2] / n)


# ---------------------------------------------------------------------------
# Rotating-frame kinematics & ballistic impact prediction
# ---------------------------------------------------------------------------


def rotate_around_omega(v: Vec3, omega_vec: Vec3, dt: float) -> Vec3:
    """Rotate `v` by `exp([omega_vec]_x * dt)` using Rodrigues' formula.

    In KSP's left-handed `body.reference_frame` (+X=0E, +Y=North, +Z=90E), a prograde
    eastward-rotating body has `omega_vec = (0, -rotational_speed, 0)` so that
    `v_inert = v_bf + cross(omega_vec, r_bf)` moves surface points eastward (+Z at +X).
    Passing `+dt` maps a body-fixed point at `t=0` to its inertial position at `t=dt`;
    passing `-dt` maps an inertial position at `t=dt` back into the body-fixed frame.
    """
    w = norm(omega_vec)
    if w <= 1e-12 or abs(dt) <= 1e-12:
        return v
    u = (omega_vec[0] / w, omega_vec[1] / w, omega_vec[2] / w)
    theta = w * dt
    c = math.cos(theta)
    s = math.sin(theta)
    uxv = cross(u, v)
    udotv = dot(u, v)
    k = udotv * (1.0 - c)
    return (
        v[0] * c + uxv[0] * s + u[0] * k,
        v[1] * c + uxv[1] * s + u[1] * k,
        v[2] * c + uxv[2] * s + u[2] * k,
    )


def bf_to_inert_vel(r_bf: Vec3, v_bf: Vec3, omega_vec: Vec3) -> Vec3:
    """Convert body-fixed velocity to instantaneous inertial velocity at `t = 0`."""
    return add(v_bf, cross(omega_vec, r_bf))


def effective_gravity_bf(r_bf: Vec3, v_bf: Vec3, mu: float, omega_vec: Vec3) -> Vec3:
    """Return total body-fixed gravitational + Coriolis + centrifugal acceleration vector."""
    r = norm(r_bf)
    if r <= 1e-6:
        return (0.0, 0.0, 0.0)
    g_grav = scale(r_bf, -mu / (r * r * r))
    coriolis = scale(cross(omega_vec, v_bf), -2.0)
    centrifugal = scale(cross(omega_vec, cross(omega_vec, r_bf)), -1.0)
    return add(add(g_grav, coriolis), centrifugal)


def great_circle_distance_m(r1: Vec3, r2: Vec3, radius_m: float) -> float:
    """Return great-circle surface arc distance (m) between two position vectors on `radius_m`."""
    return vector_great_circle_distance_m(r1, r2, radius_m)


def rk4_ballistic_impact(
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
        rm = norm(pos)
        return scale(pos, -mu / max(1.0, rm * rm * rm))

    while t < max_time_s:
        rm = norm(r)
        vr = dot(r, v) / max(1.0, rm)
        if rm <= target_radius_m and vr <= 0.0:
            if t <= 0.0:
                return (rotate_around_omega(r, omega_vec, 0.0), 0.0)
            r0_m = norm(prev_r)
            frac = max(0.0, min(1.0, (r0_m - target_radius_m) / max(1e-6, r0_m - rm)))
            t_imp = prev_t + frac * (t - prev_t)
            r_imp = add(prev_r, scale(sub(r, prev_r), frac))
            return (rotate_around_omega(r_imp, omega_vec, -t_imp), t_imp)

        h_rem = abs(rm - target_radius_m)
        dt = max(0.25, min(5.0, 0.2 * h_rem / max(10.0, norm(v))))
        prev_r = r
        prev_t = t

        k1_r = v
        k1_v = accel(r)
        r2 = add(r, scale(k1_r, 0.5 * dt))
        v2 = add(v, scale(k1_v, 0.5 * dt))
        k2_r = v2
        k2_v = accel(r2)
        r3 = add(r, scale(k2_r, 0.5 * dt))
        v3 = add(v, scale(k2_v, 0.5 * dt))
        k3_r = v3
        k3_v = accel(r3)
        r4 = add(r, scale(k3_r, dt))
        v4 = add(v, scale(k3_v, dt))
        k4_r = v4
        k4_v = accel(r4)

        r = add(r, scale(add(add(k1_r, scale(add(k2_r, k3_r), 2.0)), k4_r), dt / 6.0))
        v = add(v, scale(add(add(k1_v, scale(add(k2_v, k3_v), 2.0)), k4_v), dt / 6.0))
        t += dt
    return None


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
    r_mag = norm(r_inert)
    v_mag = norm(v_inert)
    if r_mag <= 1e-3 or mu <= 0.0:
        return None

    rdotv = dot(r_inert, v_inert)
    if r_mag <= target_radius_m and rdotv <= 0.0:
        return (r_inert, 0.0)

    eps = 0.5 * v_mag * v_mag - mu / r_mag
    if eps >= -1e-6:
        if rdotv >= 0.0:
            return None
        return rk4_ballistic_impact(r_inert, v_inert, mu, target_radius_m, omega_vec)

    h_vec = cross(r_inert, v_inert)
    h_mag = norm(h_vec)
    a = -mu / (2.0 * eps)
    e_vec = scale(
        sub(scale(r_inert, v_mag * v_mag - mu / r_mag), scale(v_inert, rdotv)),
        1.0 / mu,
    )
    e = norm(e_vec)

    if e >= 0.999999 or h_mag < 1e-3 * r_mag * max(1.0, v_mag):
        return rk4_ballistic_impact(r_inert, v_inert, mu, target_radius_m, omega_vec)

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
    r_imp_inert = add(scale(r_inert, f), scale(v_inert, g))
    r_imp_bf = rotate_around_omega(r_imp_inert, omega_vec, -t_imp)
    return (r_imp_bf, t_imp)


# ---------------------------------------------------------------------------
# ZEM/ZEV Optimal Powered-Descent Guidance Core
# ---------------------------------------------------------------------------


def adaptive_pdg_limits(max_accel: float, g_mag: float) -> tuple[float, float, float]:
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
            0.90 - (0.90 - PDG_ACCEL_LIMIT_FRAC) * frac,
            0.86 - (0.86 - PDG_TERMINAL_LIMIT_FRAC) * frac,
            0.85 - (0.85 - SUICIDE_TRIGGER_FRAC) * frac,
        )
    return (PDG_ACCEL_LIMIT_FRAC, PDG_TERMINAL_LIMIT_FRAC, SUICIDE_TRIGGER_FRAC)


def pdg_eval(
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
    zem = sub(r_aim_bf, add(add(r_bf, scale(v_bf, t_go)), scale(g_vec, 0.5 * t_go * t_go)))
    # ZEV = v_aim - (v + g*t)
    zev = sub(v_aim_bf, add(v_bf, scale(g_vec, t_go)))
    a0 = sub(scale(zem, 6.0 * inv_t2), scale(zev, 2.0 * inv_t))
    a1 = sub(scale(zev, 4.0 * inv_t), scale(zem, 6.0 * inv_t2))
    a0_n = norm(a0)
    a1_n = norm(a1)
    a_peak = a0_n if a0_n >= a1_n else a1_n
    # 3-point Simpson integration of ||a(tau)|| over [0, t_go] -> exact propellant dV proxy.
    a_mid_n = norm(scale(add(a0, a1), 0.5))
    dv_est = (t_go / 6.0) * (a0_n + 4.0 * a_mid_n + a1_n)
    return (a0, a1, a_peak, dv_est)


def pdg_min_clearance(
    r_bf: Vec3,
    v_bf: Vec3,
    g_vec: Vec3,
    a0: Vec3,
    a1: Vec3,
    t_go: float,
    r_floor_m: float,
) -> float:
    """Return minimum radial clearance (m) above `r_floor_m` along the cubic ZEM/ZEV arc."""
    da = sub(a1, a0)
    ga0 = add(g_vec, a0)
    min_clr = 1e9
    for frac in (0.2, 0.4, 0.6, 0.8):
        tau = frac * t_go
        tau2 = tau * tau
        pos = add(
            add(r_bf, scale(v_bf, tau)),
            add(scale(ga0, 0.5 * tau2), scale(da, (tau2 * tau) / (6.0 * t_go))),
        )
        clr = norm(pos) - r_floor_m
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
    *,
    drag_accel_bf: Vec3 = (0.0, 0.0, 0.0),
) -> tuple[Vec3, float, float]:
    """Compute Apollo/SpaceX ZEM/ZEV optimal powered descent command `(thrust_dir, throttle, t_go)`.

    Minimizes propellant effort over `t_go > 0` subject to peak-acceleration headroom and radial
    terrain-clearance protection using effective non-thrust acceleration `a_eff = g_vec + drag_accel_bf`.
    Defaults `drag_accel_bf = (0, 0, 0)` for exact airless behavior.
    """
    has_drag = drag_accel_bf != (0.0, 0.0, 0.0)
    a_eff = add(g_vec, drag_accel_bf) if has_drag else g_vec

    u_up = unit(r_aim_bf)
    r_aim_mag = norm(r_aim_bf)
    g_mag = norm(g_vec)
    v_mag = norm(v_bf)
    dist_mag = norm(sub(r_aim_bf, r_bf))

    u_local = unit(r_bf)
    a0_lim_frac, a1_lim_frac, _ = adaptive_pdg_limits(max_accel, g_mag)
    a0_limit = a0_lim_frac * max(0.1, max_accel)
    a1_limit = a1_lim_frac * max(0.1, max_accel)
    r_floor_m = min(norm(r_bf), r_aim_mag) - 3.0

    def score(t_go: float) -> float:
        a0, a1, _, dv_est = pdg_eval(r_bf, v_bf, r_aim_bf, v_aim_bf, a_eff, t_go)
        a0_n = norm(a0)
        a1_n = norm(a1)
        pen = 0.0
        if a0_n > a0_limit:
            over = (a0_n - a0_limit) / max(0.1, a0_limit)
            pen += 1e6 * (1.0 + over * over)
        if a1_n > a1_limit:
            over = (a1_n - a1_limit) / max(0.1, a1_limit)
            pen += 1e6 * (1.0 + over * over)
        # Disallow downward initial thrust (prevents wasteful dive-and-slam solutions).
        if dot(a0, u_local) < 0.0:
            pen += 2e5 * (1.0 + (-dot(a0, u_local)))
        min_clr = pdg_min_clearance(r_bf, v_bf, a_eff, a0, a1, t_go, r_floor_m)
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

    a0, _, _, _ = pdg_eval(r_bf, v_bf, r_aim_bf, v_aim_bf, a_eff, t_go)

    # Hard vertical terrain-clearance protection when close to or below aim altitude.
    h_above_aim = norm(r_bf) - r_aim_mag
    v_up = dot(v_bf, u_local)
    a_up = dot(a0, u_local)
    if h_above_aim < 40.0 and v_up < -1.0:
        h_stop_avail = max(4.0, h_above_aim + AIM_ALT_M - 3.0)
        a_up_need = g_mag + (v_up * v_up) / (2.0 * h_stop_avail)
        a_up_need = min(max_accel, a_up_need)
        if a_up < a_up_need:
            a_horiz = sub(a0, scale(u_local, a_up))
            a_h_cap = math.sqrt(max(0.0, max_accel * max_accel - a_up_need * a_up_need))
            a_h_n = norm(a_horiz)
            if a_h_n > a_h_cap and a_h_n > 1e-6:
                a_horiz = scale(a_horiz, a_h_cap / a_h_n)
            a0 = add(scale(u_local, a_up_need), a_horiz)
    elif a_up < 0.05 * g_mag and h_above_aim < 150.0:
        a_horiz = sub(a0, scale(u_local, a_up))
        a0 = add(scale(u_local, 0.05 * g_mag), a_horiz)

    # Straighten smoothly toward vertical in the final ~2.2 s before terminal handoff
    # so the vessel never enters TERMINAL mid-slew with a sideways thrust kick.
    if t_go < 2.2 and h_above_aim < 24.0 and norm(sub(v_bf, scale(u_local, v_up))) < 5.0:
        a_up_now = max(0.3 * g_mag, dot(a0, u_local))
        a_horiz_now = sub(a0, scale(u_local, dot(a0, u_local)))
        max_tilt_deg = 8.0 + 17.0 * max(0.0, min(1.0, (t_go - 0.6) / 1.6))
        a_h_lim = a_up_now * math.tan(math.radians(max_tilt_deg))
        a_h_n = norm(a_horiz_now)
        if a_h_n > a_h_lim and a_h_n > 1e-6:
            a_horiz_now = scale(a_horiz_now, a_h_lim / a_h_n)
            a0 = add(scale(u_local, a_up_now), a_horiz_now)

    a_mag = norm(a0)
    if a_mag <= 1e-4:
        return (u_up, 0.0, t_go)

    cmd_dir = scale(a0, 1.0 / a_mag)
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
    *,
    drag_accel_bf: Vec3 = (0.0, 0.0, 0.0),
) -> tuple[bool, Vec3, float, float, float | None]:
    """Evaluate suicide-burn ignition trigger during COAST.

    Returns `(ignite, cmd_dir_bf, throttle_preview, t_go_opt, t_imp_s)`.
    Minimizes `a_peak(t_go) = max(||a(0)||, ||a(t_go)||)` over `t_go > 0` under
    `a_eff = g_eff + drag_accel_bf`; ignites once minimum required peak thrust reaches the
    suicide-burn band or ballistic time-to-impact reaches the burn-start margin.
    """
    _ = t_go_prev
    g_eff = effective_gravity_bf(r_bf, v_bf, mu, omega_vec)
    has_drag = drag_accel_bf != (0.0, 0.0, 0.0)
    a_eff = add(g_eff, drag_accel_bf) if has_drag else g_eff
    g_mag = norm(g_eff)
    v_mag = norm(v_bf)
    dist_mag = norm(sub(r_aim_bf, r_bf))

    # Find t_go that minimizes peak acceleration a_peak(t_go) = max(|a0|, |a1|)
    # strictly over ABOVE-GROUND trajectories (never dipping below target altitude).
    r_aim_mag = norm(r_aim_bf)
    r_floor_m = min(norm(r_bf), r_aim_mag) - 2.0
    a_net = max(0.3, max_accel - g_mag)
    t_lo = 1.0
    t_hi = min(600.0, max(80.0, 3.0 * v_mag / a_net + 2.5 * math.sqrt(max(1.0, dist_mag) / max(0.2, g_mag))))
    log_lo = math.log(t_lo)
    log_hi = math.log(t_hi)

    def peak_score(tg: float) -> float:
        a0, a1, a_peak, _ = pdg_eval(r_bf, v_bf, r_aim_bf, v_aim_bf, a_eff, tg)
        min_clr = pdg_min_clearance(r_bf, v_bf, a_eff, a0, a1, tg, r_floor_m)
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
    best_a0, best_a1, best_peak, _ = pdg_eval(r_bf, v_bf, r_aim_bf, v_aim_bf, a_eff, t_go)
    best_clr = pdg_min_clearance(r_bf, v_bf, a_eff, best_a0, best_a1, t_go, r_floor_m)
    cmd_dir = unit(best_a0, fallback=unit(r_bf))
    thr_prev = max(0.0, min(1.0, best_peak / max(0.1, max_accel)))

    v_inert = bf_to_inert_vel(r_bf, v_bf, omega_vec)
    imp = predict_ballistic_impact(r_bf, v_inert, mu, r_aim_mag - AIM_ALT_M, omega_vec)
    t_imp = imp[1] if imp is not None else None

    u_local = unit(r_bf)
    v_up = dot(v_bf, u_local)
    h_above_tgt = norm(r_bf) - (r_aim_mag - AIM_ALT_M)

    _, _, trig_frac = adaptive_pdg_limits(max_accel, g_mag)
    g_stop = max(0.0, -dot(a_eff, u_local)) if has_drag else g_mag

    ignite = False
    if best_peak >= trig_frac * max_accel:
        ignite = True
    elif t_imp is not None and t_imp <= 4.0 and v_up < 0.0:
        ignite = True
    elif v_up < -1.0 and h_above_tgt <= max(40.0, 1.15 * (v_up * v_up) / max(0.3, 2.0 * (max_accel - g_stop))):
        ignite = True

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
    *,
    horiz_gain: float = 1.6,
    max_tilt_deg: float = TERMINAL_MAX_TILT_DEG,
) -> tuple[Vec3, float]:
    """Compute final vertical flare & touchdown command `(thrust_dir, throttle)`.

    Nulls residual horizontal velocity while capping tilt at `<= max_tilt_deg` from vertical
    so legs touch down square, tracking `v_up_cmd = -clamp(0.22 * radar_m, touchdown_speed, 3.5)`.
    """
    v_up_cmd = -max(touchdown_speed, min(3.5, 0.22 * max(0.0, radar_m)))
    a_up = g_mag + 1.8 * (v_up_cmd - v_up)
    a_up = max(0.15 * g_mag, min(max_accel, a_up))

    clamped_tilt = max(0.0, float(max_tilt_deg))
    if clamped_tilt <= 0.0:
        a_horiz: Vec3 = (0.0, 0.0, 0.0)
    else:
        a_horiz = scale(v_horiz_vec, -float(horiz_gain))
        a_h_max = a_up * math.tan(math.radians(clamped_tilt))
        a_h_n = norm(a_horiz)
        if a_h_n > a_h_max and a_h_n > 1e-9:
            a_horiz = scale(a_horiz, a_h_max / a_h_n)

    a_vec = add(scale(u_up, a_up), a_horiz)
    a_mag = norm(a_vec)
    if a_mag <= 1e-6:
        return (u_up, 0.0)
    cmd_dir = scale(a_vec, 1.0 / a_mag)
    throttle = max(0.0, min(1.0, a_mag / max(0.1, max_accel)))
    return (cmd_dir, throttle)


def alignment_gate(
    cur_dir: Vec3,
    cmd_dir: Vec3,
    throttle: float,
    max_err_deg: float = 25.0,
) -> tuple[float, float]:
    """Return `(gated_throttle, err_deg)` applying cosine-squared alignment gating."""
    cos_err = max(-1.0, min(1.0, dot(unit(cur_dir), unit(cmd_dir))))
    err_deg = math.degrees(math.acos(cos_err))
    if throttle <= 0.0:
        return (0.0, err_deg)
    if err_deg > max_err_deg:
        return (0.0, err_deg)
    return (throttle * (cos_err * cos_err), err_deg)
