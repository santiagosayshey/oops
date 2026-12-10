"""Thin MechJeb Rendezvous Autopilot wrapper."""

from __future__ import annotations

import math
import time

from .connection import FlightContext
from .log import get_logger
from .outcomes import Failed, Ok, Outcome

log = get_logger("rendezvous")


def find_vessel_in_soi(ctx: FlightContext, query: str, body_name: str | None = None):
    """Find a non-active vessel matching query substring, optionally filtered by SOI body."""
    q = query.lower()
    matches = []
    for v in ctx.sc.vessels:
        try:
            if v == ctx.vessel:
                continue
            name_l = v.name.lower()
            if q in name_l and "debris" not in name_l:
                if body_name is None or v.orbit.body.name.lower() == body_name.lower():
                    matches.append(v)
        except Exception:
            continue
    if not matches:
        avail = [(v.name, v.orbit.body.name) for v in ctx.sc.vessels if v != ctx.vessel and "debris" not in v.name.lower()]
        raise RuntimeError(f"No vessel matching '{query}' in SOI '{body_name}'. Available: {avail}")
    matches.sort(key=lambda v: (v.situation.name != "orbiting", -v.orbit.apoapsis_altitude))
    return matches[0]


def relative_state(vessel, target) -> tuple[float, float]:
    """Return (distance_m, relative_speed_m_s) between vessel and target."""
    frame = vessel.orbit.body.non_rotating_reference_frame
    p1, p2 = vessel.position(frame), target.position(frame)
    v1, v2 = vessel.velocity(frame), target.velocity(frame)
    dist = math.sqrt(sum((a - b) ** 2 for a, b in zip(p1, p2)))
    rspd = math.sqrt(sum((a - b) ** 2 for a, b in zip(v1, v2)))
    return dist, rspd


def rendezvous_with_target(
    ctx: FlightContext,
    target,
    desired_distance: float = 50.0,
    max_phasing_orbits: int = 5,
    max_closing_speed: float = 50.0,
    autowarp: bool = True,
    wait_comms: bool = True,
) -> Outcome:
    """Use MechJeb Rendezvous Autopilot (with native MechJeb autowarp) to pull up near target."""
    if wait_comms:
        ctx.wait_for_comms()

    if ctx.vessel.orbit.body != target.orbit.body:
        return Failed(
            reason=f"Target '{target.name}' is around {target.orbit.body.name}, not {ctx.vessel.orbit.body.name}."
        )

    ctx.sc.target_vessel = target
    tc = ctx.mj.target_controller
    t_wait = time.monotonic()
    while not tc.normal_target_exists and (time.monotonic() - t_wait) < 3.0:
        time.sleep(0.1)
    if not tc.normal_target_exists:
        return Failed(reason=f"MechJeb TargetController did not acquire target '{target.name}'.")

    ra = ctx.mj.rendezvous_autopilot
    ra.enabled = False
    ra.desired_distance = desired_distance
    ra.max_phasing_orbits = max_phasing_orbits
    ra.max_closing_speed = max_closing_speed
    ra.autowarp = autowarp and getattr(ctx, "autowarp", True)

    dist0, _ = relative_state(ctx.vessel, target)
    log.info("Engaging MechJeb Rendezvous Autopilot -> '%s' (%.1f km).", target.name, dist0 / 1000.0)
    ra.enabled = True

    last_status = ""
    last_debug = 0.0
    try:
        while ra.enabled:
            v = ctx.vessel
            dist, rspd = relative_state(v, target)
            status = ra.status
            now = time.monotonic()

            if status != last_status:
                log.info("Rendezvous [%s]: Dist %.2f km | RelV %.1f m/s", status, dist / 1000.0, rspd)
                last_status = status
                last_debug = now
            elif (now - last_debug) >= 2.5:
                log.debug("Dist %.1f m | RelV %.1f m/s | %s", dist, rspd, ctx.status_line(status))
                last_debug = now
            time.sleep(0.5)
    except KeyboardInterrupt:
        log.warning("KeyboardInterrupt — disarming MechJeb Rendezvous Autopilot and cutting throttle.")
        try:
            ra.enabled = False
            ctx.mj.maneuver_planner.abort_node_execution()
            ctx.vessel.control.throttle = 0.0
        except Exception:
            pass
        raise

    dist, rspd = relative_state(ctx.vessel, target)
    if dist > max(desired_distance * 5.0, 500.0):
        log.error("Rendezvous autopilot disengaged early at %.1f m (RelV %.2f m/s, status='%s').", dist, rspd, last_status)
        return Failed(reason=f"Disengaged early at {dist:.0f} m ({last_status or 'no status'}).")
    log.info("Rendezvous complete (%.1f m, RelV %.2f m/s).", dist, rspd)
    return Ok(detail=f"{dist:.1f} m, {rspd:.2f} m/s")
