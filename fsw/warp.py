"""Minimal kRPC time-warp primitives for inter-phase coasts where MechJeb is not running."""

from __future__ import annotations

import math
import time

from .connection import FlightContext
from .log import get_logger, play_jingle

log = get_logger("warp")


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
            if ctx.sc.physics_warp_factor != physics:
                ctx.sc.physics_warp_factor = physics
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
    try:
        ctx.sc.warp_to(final_ut)
    finally:
        stop(ctx)


def warp_to_soi(ctx: FlightContext, target_body: str, lead_s: float = 30.0) -> None:
    """Warp across an SOI boundary into target_body."""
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
    if t_soi > lead_s + 15.0:
        warp_to(ctx, ctx.sc.ut + t_soi, lead_s=lead_s, label=f"{target_body} SOI")

    while ctx.vessel.orbit.body.name != target_body:
        time.sleep(0.5)

    stop(ctx)
    play_jingle("soi_entry")
    log.info("Entered %s SOI -> %s", target_body, ctx.status_line())


def warp_to_altitude(ctx: FlightContext, alt_km: float, falling: bool = True, lead_s: float = 10.0) -> None:
    """Warp to a target altitude on the current orbit (e.g. 150 km reentry interface)."""
    target_m = alt_km * 1000.0
    if falling and ctx.vessel.flight().mean_altitude <= target_m + 5_000.0:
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
                if ut_cand <= ut_now + 30.0:
                    continue
                if abs(orbit.radius_at(ut_cand) - target_radius) >= 15_000.0:
                    continue
                is_falling = orbit.radius_at(ut_cand - 5.0) > orbit.radius_at(ut_cand + 5.0)
                if is_falling == falling:
                    warp_to(ctx, ut_cand, lead_s=lead_s, label=f"{alt_km:.0f} km on {body.name}")
                    break
        except Exception as exc:
            log.debug("Analytic altitude warp skipped (%s); waiting at 1x.", exc)

    while ctx.vessel.flight().mean_altitude > target_m + 5_000.0:
        time.sleep(0.5)
    stop(ctx)
