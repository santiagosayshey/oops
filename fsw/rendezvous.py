"""MechJeb-backed orbital rendezvous wrapper with micro-burn anti-spam guard."""

from __future__ import annotations

import math
import time

from .connection import FlightContext
from .log import get_logger
from .maneuver import clear_nodes, kill_relative_velocity
from .outcomes import Failed, Ok, Outcome
from . import warp

log = get_logger("rendezvous")


def find_vessel_in_soi(ctx: FlightContext, query: str, body_name: str | None = None):
    """Find a non-active vessel matching query substring, optionally filtered by SOI body."""
    q = query.lower()
    matches = []
    for v in ctx.sc.vessels:
        if v == ctx.vessel:
            continue
        if q in v.name.lower() and "debris" not in v.name.lower():
            if body_name is None or v.orbit.body.name.lower() == body_name.lower():
                matches.append(v)
    if not matches:
        avail = [(v.name, v.orbit.body.name) for v in ctx.sc.vessels if v != ctx.vessel and "debris" not in v.name.lower()]
        raise RuntimeError(f"No vessel matching '{query}' in SOI '{body_name}'. Available: {avail}")
    matches.sort(key=lambda v: (v.situation.name != "orbiting", -v.orbit.apoapsis_altitude))
    return matches[0]


def relative_state(vessel, target) -> tuple[float, float]:
    """Return (distance_m, relative_speed_m_s) between vessel and target."""
    frame = vessel.orbit.body.non_rotating_reference_frame
    p1 = vessel.position(frame)
    p2 = target.position(frame)
    v1 = vessel.velocity(frame)
    v2 = target.velocity(frame)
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
    autostage_stop: int | None = None,
) -> Outcome:
    """Use MechJeb Rendezvous Autopilot to match orbit and pull up near target."""
    if wait_comms:
        ctx.wait_for_comms()

    if ctx.vessel.orbit.body != target.orbit.body:
        return Failed(
            reason=f"Target '{target.name}' is around {target.orbit.body.name}, not {ctx.vessel.orbit.body.name}."
        )

    ctx.sc.target_vessel = target
    ra = ctx.mj.rendezvous_autopilot
    ra.enabled = False
    ra.desired_distance = desired_distance
    ra.max_phasing_orbits = max_phasing_orbits
    ra.max_closing_speed = max_closing_speed
    # FSW (fsw/warp.py) owns all time warp; MechJeb handles planning and burns only.
    ra.autowarp = False

    dist0, rspd0 = relative_state(ctx.vessel, target)
    if dist0 < 60_000.0 and rspd0 > 3.0:
        log.info("Closing on '%s' (%.2f km, %.1f m/s) — matching velocities at closest approach.", target.name, dist0 / 1000, rspd0)
        res = kill_relative_velocity(
            ctx,
            time_ref="closest_approach",
            execute=True,
            wait_comms=wait_comms,
            autostage_stop=autostage_stop,
        )
        return res

    log.info("Engaging MechJeb Rendezvous Autopilot -> '%s' (%.1f km).", target.name, dist0 / 1000.0)
    ra.enabled = True

    last_status = ""
    last_debug = 0.0
    last_stage_t = 0.0
    has_burned = False
    close_loop_since: float | None = None

    try:
        while True:
            v = ctx.vessel
            dist, rspd = relative_state(v, target)
            status = ra.status
            now = time.monotonic()

            if v.thrust > 0.5:
                has_burned = True
            active_nodes = v.control.nodes
            if autowarp and getattr(ctx, "autowarp", True) and active_nodes and v.thrust < 0.1:
                n0 = active_nodes[0]
                burn_s = warp.estimate_burn_time(v, n0.remaining_delta_v)
                if (n0.ut - burn_s / 2.0) - ctx.sc.ut > 45.0:
                    warp.warp_to_node(ctx, n0, lead_s=8.0)
                    active_nodes = v.control.nodes
            rem = active_nodes[0].remaining_delta_v if active_nodes else 0.0
            if (
                autostage_stop is not None
                and has_burned
                and v.control.current_stage > autostage_stop
                and rem > 5.0
                and v.thrust < 0.1
                and (now - last_stage_t) >= 2.0
            ):
                log.info("Stage %d dry mid-rendezvous — staging.", v.control.current_stage)
                v.control.activate_next_stage()
                last_stage_t = now
                has_burned = False

            if "close to target" in status.lower() and dist < 60_000.0:
                if close_loop_since is None:
                    close_loop_since = now
                elif (now - close_loop_since) >= 12.0:
                    log.info("Breaking out of MechJeb micro-burn loop at %.2f km -> Match Velocities.", dist / 1000.0)
                    ra.enabled = False
                    ctx.mj.maneuver_planner.abort_node_execution()
                    clear_nodes(ctx)
                    return kill_relative_velocity(
                        ctx,
                        time_ref="closest_approach",
                        execute=True,
                        wait_comms=wait_comms,
                        autostage_stop=autostage_stop,
                    )
            else:
                close_loop_since = None

            if status != last_status:
                log.info("Rendezvous [%s]: Dist %.2f km | RelV %.1f m/s", status, dist / 1000.0, rspd)
                last_status = status
                last_debug = now
            elif (now - last_debug) >= 2.5:
                log.debug("Dist %.1f m | RelV %.1f m/s | %s", dist, rspd, ctx.status_line(status))
                last_debug = now

            if not ra.enabled:
                log.info("Rendezvous complete (%.1f m, RelV %.2f m/s).", dist, rspd)
                return Ok(detail=f"{dist:.1f} m, {rspd:.2f} m/s")

            time.sleep(0.5)
    except KeyboardInterrupt:
        log.warning("KeyboardInterrupt — disarming MechJeb Rendezvous Autopilot and cutting throttle.")
        try:
            warp.stop(ctx)
            ra.enabled = False
            ctx.mj.maneuver_planner.abort_node_execution()
            ctx.vessel.control.throttle = 0.0
        except Exception:
            pass
        raise
    finally:
        warp.stop(ctx)
