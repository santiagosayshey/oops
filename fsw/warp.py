"""Minimal kRPC time-warp primitives for inter-phase coasts where MechJeb is not running."""

from __future__ import annotations

import math
import time

from .connection import FlightContext
from .log import get_logger, play_jingle
from .recorder import record_event, record_sample

log = get_logger("warp")

# Recommended parking/phasing altitudes (km) cleanly above KSP's fast rails-warp floors
# (Kerbin >= 120 km -> 100x, Mun >= 60 km -> 100x, Minmus >= 30 km -> 50x, Duna >= 100 km -> 100x).
SAFE_WARP_ALTITUDE_KM: dict[str, float] = {
    "kerbin": 122.0,
    "mun": 62.0,
    "minmus": 31.0,
    "duna": 102.0,
    "ike": 52.0,
    "eve": 182.0,
    "gilly": 12.0,
}


def safe_warp_altitude_km(body_name: str, default_km: float = 100.0) -> float:
    """Return a body's recommended orbital altitude (km) cleanly above KSP's fast rails-warp floor."""
    return SAFE_WARP_ALTITUDE_KM.get(body_name.strip().lower(), float(default_km))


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
