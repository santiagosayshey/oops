"""Minimal kRPC time-warp primitives for inter-phase coasts where MechJeb is not running."""

from __future__ import annotations

import math
import time

from .bodies import BODIES, safe_warp_altitude_km as _safe_warp_altitude_km
from .connection import FlightContext
from .log import get_logger, play_jingle
from .recorder import record_event, record_sample

log = get_logger("warp")

# Recommended parking/phasing altitudes (km) cleanly above KSP's fast rails-warp floors,
# derived from the canonical body table in fsw.bodies (kept here for backwards compatibility).
SAFE_WARP_ALTITUDE_KM: dict[str, float] = {
    key: spec.safe_warp_km for key, spec in BODIES.items()
}


def safe_warp_altitude_km(body_name: str, default_km: float = 100.0) -> float:
    """Return a body's recommended orbital altitude (km) cleanly above KSP's fast rails-warp floor."""
    return _safe_warp_altitude_km(body_name, default_km=default_km)


def stop(ctx: FlightContext) -> None:
    """Zero both rails and physics warp cleanly."""
    try:
        if ctx.sc.rails_warp_factor != 0:
            ctx.sc.rails_warp_factor = 0
    except Exception:
        pass
    try:
        if ctx.sc.physics_warp_factor != 0:
            ctx.sc.physics_warp_factor = 0
    except Exception:
        pass


def _in_atmosphere(ctx: FlightContext) -> bool:
    v = ctx.vessel
    body = v.orbit.body
    return bool(body.has_atmosphere and v.flight().mean_altitude < body.atmosphere_depth)


def hold(ctx: FlightContext, rails: int = 0, physics: int = 0) -> None:
    """Idempotent, atmosphere-safe warp setter for orbital sweeps and chute coasts."""
    if not getattr(ctx, "autowarp", True):
        stop(ctx)
        return
    try:
        if rails > 0 and not _in_atmosphere(ctx):
            if ctx.sc.physics_warp_factor != 0:
                ctx.sc.physics_warp_factor = 0
            target_rails = min(rails, ctx.sc.maximum_rails_warp_factor)
            if ctx.sc.rails_warp_factor != target_rails:
                ctx.sc.rails_warp_factor = target_rails
        elif physics > 0:
            if ctx.sc.rails_warp_factor != 0:
                ctx.sc.rails_warp_factor = 0
            target_physics = min(physics, 3)
            if ctx.sc.physics_warp_factor != target_physics:
                ctx.sc.physics_warp_factor = target_physics
        else:
            stop(ctx)
    except Exception:
        pass


def warp_to(ctx: FlightContext, target_ut: float, lead_s: float = 0.0, *, label: str = "") -> None:
    """Run KSP's native sc.warp_to(target_ut - lead_s)."""
    if not getattr(ctx, "autowarp", True):
        return
    final_ut = target_ut - lead_s
    rem = final_ut - ctx.sc.ut
    if rem <= 5.0 or _in_atmosphere(ctx):
        return
    tag = f" ({label})" if label else ""
    if rem >= 90.0:
        log.info("Warping%s (%.1f min).", tag, rem / 60.0)
    else:
        log.info("Warping%s (%.0f s).", tag, rem)
    record_sample(ctx, "warp", force=True)
    try:
        ctx.sc.warp_to(final_ut)
    finally:
        stop(ctx)
        record_sample(ctx, "warp", force=True)


def warp_to_soi(ctx: FlightContext, target_body: str, lead_s: float = 30.0) -> None:
    """Warp across an SOI boundary into target_body (steps down to 5x then 1x for the final 5 s)."""
    v = ctx.vessel
    if v.orbit.body.name == target_body:
        return

    nxt = v.orbit.next_orbit
    if nxt is None or nxt.body.name != target_body:
        raise RuntimeError(
            f"No {target_body} SOI encounter on current trajectory "
            f"(next_orbit={nxt.body.name if nxt else 'None'})."
        )

    t_soi = v.orbit.time_to_soi_change
    if t_soi > lead_s + 5.0:
        warp_to(ctx, ctx.sc.ut + t_soi, lead_s=lead_s, label=f"{target_body} SOI")

    try:
        while ctx.vessel.orbit.body.name != target_body:
            orb = ctx.vessel.orbit
            nxt_now = orb.next_orbit
            t_rem = orb.time_to_soi_change if (nxt_now is not None and nxt_now.body.name == target_body) else 0.0
            if t_rem > 5.0:
                hold(ctx, rails=1)
            else:
                stop(ctx)
            record_sample(ctx, "warp")
            time.sleep(0.5)
    finally:
        stop(ctx)

    play_jingle("soi_entry")
    log.info("Entered %s SOI -> %s", target_body, ctx.status_line())
    record_sample(ctx, "coast", force=True)
    record_event(ctx, "coast", f"SOI: {target_body}", category="soi")


def warp_to_altitude(ctx: FlightContext, alt_km: float, falling: bool = True, lead_s: float = 10.0) -> None:
    """Warp to a target altitude on the current orbit (e.g. 150 km reentry interface)."""
    target_m = alt_km * 1000.0
    alt_now = ctx.vessel.flight().mean_altitude
    if (falling and alt_now <= target_m + 5_000.0) or (not falling and alt_now >= target_m - 5_000.0):
        stop(ctx)
        return

    orbit = ctx.vessel.orbit
    body = orbit.body
    target_radius = body.equatorial_radius + target_m

    if orbit.periapsis < target_radius < orbit.apoapsis or (orbit.eccentricity >= 1.0 and orbit.periapsis < target_radius):
        try:
            nu = abs(orbit.true_anomaly_at_radius(target_radius))
            ut_now = ctx.sc.ut
            candidates = (-nu, 2.0 * math.pi - nu) if falling else (nu, 2.0 * math.pi + nu)
            for cand_nu in candidates:
                ut_cand = orbit.ut_at_true_anomaly(cand_nu)
                if ut_cand <= ut_now + lead_s + 5.0:
                    continue
                if abs(orbit.radius_at(ut_cand) - target_radius) >= 15_000.0:
                    continue
                is_falling = orbit.radius_at(ut_cand - 5.0) > orbit.radius_at(ut_cand + 5.0)
                if is_falling == falling:
                    warp_to(ctx, ut_cand, lead_s=lead_s, label=f"{alt_km:.0f} km on {body.name}")
                    break
        except Exception as exc:
            log.debug("Analytic altitude warp skipped (%s); waiting at 1x.", exc)

    while True:
        alt_now = ctx.vessel.flight().mean_altitude
        if (falling and alt_now <= target_m + 5_000.0) or (not falling and alt_now >= target_m - 5_000.0):
            break
        record_sample(ctx, "warp")
        time.sleep(0.5)
    stop(ctx)
    record_sample(ctx, "coast", force=True)


def warp_to_daylight(
    ctx: FlightContext,
    *,
    min_daylight_s: float = 600.0,
    lead_s: float = 0.0,
) -> bool:
    """Rails-warp to orbital sunrise if currently in shadow or with less than `min_daylight_s` of daylight left."""
    if getattr(ctx, "dry_run", False):
        return False

    v = ctx.vessel
    sit = getattr(getattr(v, "situation", None), "name", None)
    if sit is not None and sit != "orbiting":
        log.debug("Skipping daylight warp: vessel situation is '%s' (not orbiting).", sit)
        return False

    orbit = v.orbit
    body = orbit.body
    if body.name == "Sun" or getattr(body, "is_star", False):
        return False
    if orbit.eccentricity >= 1.0 or orbit.period <= 0.0:
        log.debug("Skipping daylight warp: non-closed orbit (e=%.3f).", orbit.eccentricity)
        return False
    if _in_atmosphere(ctx):
        log.debug("Skipping daylight warp: vessel is inside %s atmosphere.", body.name)
        return False

    try:
        sun = ctx.sc.bodies["Sun"]
    except Exception:
        log.debug("Skipping daylight warp: Sun body unavailable.")
        return False

    frame = body.non_rotating_reference_frame
    body_pos = body.position(frame)
    sun_pos = sun.position(frame)
    bx, by, bz = float(body_pos[0]), float(body_pos[1]), float(body_pos[2])
    sx = float(sun_pos[0]) - bx
    sy = float(sun_pos[1]) - by
    sz = float(sun_pos[2]) - bz
    s_norm = math.sqrt(sx * sx + sy * sy + sz * sz)
    if s_norm <= 0.0:
        return False
    ux, uy, uz = sx / s_norm, sy / s_norm, sz / s_norm
    shadow_r_sq = (float(body.equatorial_radius) * 1.02) ** 2

    def _in_shadow(ut: float) -> bool:
        p = orbit.position_at(ut, frame)
        rx = float(p[0]) - bx
        ry = float(p[1]) - by
        rz = float(p[2]) - bz
        proj = rx * ux + ry * uy + rz * uz
        if proj >= 0.0:
            return False
        perp_sq = (rx * rx + ry * ry + rz * rz) - proj * proj
        return perp_sq < shadow_r_sq

    def _refine_transition(lo: float, hi: float, lo_shadow: bool) -> float:
        for _ in range(20):
            if hi - lo <= 2.0:
                break
            mid = 0.5 * (lo + hi)
            if _in_shadow(mid) == lo_shadow:
                lo = mid
            else:
                hi = mid
        return 0.5 * (lo + hi)

    ut_now = float(ctx.sc.ut)
    period = float(orbit.period)
    n_steps = 180
    dt = period / n_steps
    samples = [_in_shadow(ut_now + i * dt) for i in range(n_steps + 1)]

    sunrise_bracket: tuple[float, float] | None = None
    if not samples[0]:
        sunset_idx = next((i for i in range(1, n_steps + 1) if samples[i]), None)
        if sunset_idx is None:
            log.debug("Orbit stays in continuous daylight around %s; no warp needed.", body.name)
            return False
        sunset_ut = _refine_transition(
            ut_now + (sunset_idx - 1) * dt,
            ut_now + sunset_idx * dt,
            lo_shadow=False,
        )
        rem_daylight_s = sunset_ut - ut_now
        if rem_daylight_s >= min_daylight_s:
            log.info("Already in orbital daylight (%.1f min remaining); no warp needed.", rem_daylight_s / 60.0)
            return False
        log.info(
            "Orbital sunset in %.1f min (< %.1f min needed); warping across night to sunrise.",
            rem_daylight_s / 60.0,
            min_daylight_s / 60.0,
        )
        for k in range(sunset_idx + 1, sunset_idx + n_steps + 1):
            in_sh = samples[k] if k <= n_steps else _in_shadow(ut_now + k * dt)
            if not in_sh:
                sunrise_bracket = (ut_now + (k - 1) * dt, ut_now + k * dt)
                break
    else:
        for k in range(1, n_steps + 1):
            if not samples[k]:
                sunrise_bracket = (ut_now + (k - 1) * dt, ut_now + k * dt)
                break

    if sunrise_bracket is None:
        return False

    sunrise_ut = _refine_transition(sunrise_bracket[0], sunrise_bracket[1], lo_shadow=True)
    target_ut = sunrise_ut + 15.0
    if not getattr(ctx, "autowarp", True):
        log.info("Autowarp disabled; skipping warp to orbital sunrise (%.1f min away).", (target_ut - ut_now) / 60.0)
        return False

    warp_to(ctx, target_ut, lead_s=lead_s, label="orbital sunrise")
    return True
