"""Unified single-owner time-warp controller for OOPS FSW.

All MechJeb autopilots run with autowarp=False; this module owns every rails and
physics warp across ascent, maneuvers, SOI transfers, landings, rendezvous, and reentry.

Core primitives:
  - stop(ctx)        : zero rails and physics warp cleanly.
  - hold(ctx, ...)   : idempotent, atmosphere-safe warp setter for live flight loops.
  - warp_to(ctx, ut) : native KSP UT warp with optional MechJeb-style 2-stage pre-alignment.
"""

from __future__ import annotations

import math
import time
from typing import Callable

from .connection import FlightContext
from .log import get_logger

log = get_logger("warp")

G0 = 9.80665


def stop(ctx: FlightContext) -> None:
    """Cleanly stop both rails and physics warp."""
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
    if not body.has_atmosphere:
        return False
    return v.flight().mean_altitude < body.atmosphere_depth


def hold(ctx: FlightContext, rails: int = 0, physics: int = 0) -> None:
    """Idempotent, atmosphere-safe warp setter for live polling loops (landing, reentry, etc.)."""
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


def warp_to(
    ctx: FlightContext,
    target_ut: float,
    lead_s: float = 0.0,
    *,
    align: Callable[[], bool] | None = None,
    align_lead_s: float = 600.0,
    align_timeout_s: float = 180.0,
    label: str = "",
) -> None:
    """Warp cleanly to target_ut - lead_s, with optional 2-stage pre-alignment (MechJeb style).

    When `align` is provided:
      1. If further than `align_lead_s` (default 10 min), rails-warp to `target_ut - align_lead_s`.
      2. Wait at 1x until `align()` returns True (or timeout / approaching target).
      3. Rails-warp the remaining coast down to `target_ut - lead_s` with attitude already locked.
    """
    if not getattr(ctx, "autowarp", True):
        return

    tag = f" ({label})" if label else ""

    if align is not None:
        pre_ut = target_ut - max(align_lead_s, lead_s + 20.0)
        rem_pre = pre_ut - ctx.sc.ut
        if rem_pre > 10.0 and not _in_atmosphere(ctx):
            log.info("Warping to pre-align window%s (%.1f min).", tag, rem_pre / 60.0)
            try:
                ctx.sc.warp_to(pre_ut)
            finally:
                stop(ctx)

        # Wait at 1x for attitude alignment & rate damping before final warp.
        stop(ctx)
        t0 = time.monotonic()
        aligned_since: float | None = None
        aligned_ok = False
        while True:
            rem_final = (target_ut - lead_s) - ctx.sc.ut
            if rem_final <= 5.0:
                return
            if (time.monotonic() - t0) >= align_timeout_s:
                log.warning("Pre-align did not settle within %.0fs%s — skipping final warp.", align_timeout_s, tag)
                return
            try:
                if align():
                    if aligned_since is None:
                        aligned_since = time.monotonic()
                    elif (time.monotonic() - aligned_since) >= 1.5:
                        aligned_ok = True
                        break
                else:
                    aligned_since = None
            except Exception:
                break
            time.sleep(0.25)
        if not aligned_ok:
            return

    final_ut = target_ut - lead_s
    rem = final_ut - ctx.sc.ut
    if rem > 5.0 and not _in_atmosphere(ctx):
        if rem >= 90.0:
            log.info("Warping%s (%.1f min).", tag, rem / 60.0)
        else:
            log.info("Warping%s (%.0f s).", tag, rem)
        try:
            ctx.sc.warp_to(final_ut)
        finally:
            stop(ctx)


def estimate_burn_time(vessel, delta_v: float) -> float:
    """Estimate burn duration (s) from current stage thrust, Isp, and mass via Tsiolkovsky."""
    if delta_v <= 0.0:
        return 0.0
    thrust = vessel.available_thrust
    mass = vessel.mass
    if thrust <= 1.0 or mass <= 0.0:
        return 0.0
    isp = vessel.specific_impulse
    if isp > 1.0:
        ve = isp * G0
        mdot = thrust / ve
        m_prop = mass * (1.0 - math.exp(-delta_v / ve))
        return m_prop / mdot
    return delta_v / (thrust / mass)


def node_alignment_deg(vessel, node) -> float:
    """Return angle (degrees) between vessel nose direction and node remaining burn vector."""
    ref = vessel.orbit.body.non_rotating_reference_frame
    d = vessel.direction(ref)
    b = node.remaining_burn_vector(ref)
    dn = math.sqrt(d[0] ** 2 + d[1] ** 2 + d[2] ** 2)
    bn = math.sqrt(b[0] ** 2 + b[1] ** 2 + b[2] ** 2)
    if dn <= 1e-6 or bn <= 1e-6:
        return 0.0
    cos_a = max(-1.0, min(1.0, (d[0] * b[0] + d[1] * b[1] + d[2] * b[2]) / (dn * bn)))
    return math.degrees(math.acos(cos_a))


def angular_speed_rad_s(vessel) -> float:
    """Return vessel angular rotation magnitude (rad/s)."""
    ref = vessel.orbit.body.non_rotating_reference_frame
    w = vessel.angular_velocity(ref)
    return math.sqrt(w[0] ** 2 + w[1] ** 2 + w[2] ** 2)


def warp_to_node(
    ctx: FlightContext,
    node,
    *,
    lead_s: float = 8.0,
    align_lead_s: float = 600.0,
    align_tol_deg: float = 2.0,
) -> None:
    """Run MechJeb-style 2-stage warp (10-min pre-align -> settle -> final warp) to a maneuver node."""
    v = ctx.vessel
    burn_s = estimate_burn_time(v, node.remaining_delta_v)
    burn_start_ut = node.ut - (burn_s / 2.0)

    def _is_aligned() -> bool:
        if not ctx.vessel.control.nodes:
            return True
        n = ctx.vessel.control.nodes[0]
        return node_alignment_deg(ctx.vessel, n) <= align_tol_deg and angular_speed_rad_s(ctx.vessel) <= 0.03

    warp_to(
        ctx,
        burn_start_ut,
        lead_s=lead_s,
        align=_is_aligned,
        align_lead_s=align_lead_s,
        label=f"node dV={node.delta_v:.0f} m/s",
    )


def warp_to_soi(ctx: FlightContext, target_body: str, lead_s: float = 30.0) -> None:
    """Warp cleanly across an SOI boundary into target_body."""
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

    last_debug = 0.0
    while ctx.vessel.orbit.body.name != target_body:
        now = time.monotonic()
        if now - last_debug >= 3.0:
            t_soi = ctx.vessel.orbit.time_to_soi_change
            eta = f"SOI in {t_soi / 60.0:.1f} min" if t_soi > 0 else "approaching SOI"
            log.debug("[%s] %s", ctx.vessel.orbit.body.name, ctx.status_line(eta))
            last_debug = now
        time.sleep(0.5)

    stop(ctx)
    log.info("Entered %s SOI -> %s", target_body, ctx.status_line())


def warp_to_altitude(ctx: FlightContext, alt_km: float, falling: bool = True, lead_s: float = 10.0) -> None:
    """Analytically warp to a target altitude on the current orbit (e.g. 150 km reentry interface)."""
    target_m = alt_km * 1000.0
    cur_m = ctx.vessel.flight().mean_altitude
    if falling and cur_m <= target_m + 5_000.0:
        stop(ctx)
        return

    orbit = ctx.vessel.orbit
    body = orbit.body
    target_radius = body.equatorial_radius + target_m
    warped = False

    if orbit.periapsis < target_radius < orbit.apoapsis or (orbit.eccentricity >= 1.0 and orbit.periapsis < target_radius):
        try:
            nu = abs(orbit.true_anomaly_at_radius(target_radius))
            ut_now = ctx.sc.ut
            candidates = (-nu, 2.0 * math.pi - nu) if falling else (nu, 2.0 * math.pi + nu)
            ut_target = None
            for cand_nu in candidates:
                ut_cand = orbit.ut_at_true_anomaly(cand_nu)
                if ut_cand <= ut_now + 30.0:
                    continue
                r_check = orbit.radius_at(ut_cand)
                if abs(r_check - target_radius) >= 15_000.0:
                    continue
                is_falling = orbit.radius_at(ut_cand - 5.0) > orbit.radius_at(ut_cand + 5.0)
                if is_falling == falling:
                    ut_target = ut_cand
                    break
            if ut_target is not None:
                warp_to(ctx, ut_target, lead_s=lead_s, label=f"{alt_km:.0f} km on {body.name}")
                warped = True
        except Exception as exc:
            log.debug("Analytic altitude warp skipped (%s); falling back to coast watch.", exc)

    if not warped:
        log.info("Coasting to %.0f km on %s.", alt_km, body.name)

    last_debug = 0.0
    while ctx.vessel.flight().mean_altitude > target_m + 5_000.0:
        now = time.monotonic()
        if now - last_debug >= 3.0:
            log.debug("[%s] %s", body.name, ctx.status_line())
            last_debug = now
        time.sleep(0.5)
    stop(ctx)
