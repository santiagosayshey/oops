"""MechJeb Maneuver Planner & Smart A.S.S. wrappers with CommNet and burnout safety."""

from __future__ import annotations

import time

from .connection import FlightContext
from .log import get_logger
from .outcomes import BurnedOut, Ok, Outcome
from . import warp

log = get_logger("maneuver")


def _time_ref(ctx: FlightContext, name: str):
    return getattr(ctx.mj.TimeReference, name)


def clear_nodes(ctx: FlightContext) -> None:
    """Remove all maneuver nodes on the active vessel."""
    for node in list(ctx.vessel.control.nodes):
        node.remove()


def set_smart_ass(ctx: FlightContext, mode: str) -> None:
    """Set MechJeb Smart A.S.S. autopilot mode (e.g. 'retrograde', 'prograde', 'off')."""
    sa = ctx.mj.smart_ass
    sa.autopilot_mode = getattr(ctx.mj.SmartASSAutopilotMode, mode)
    sa.update(False)


def _check_op_error(op, label: str) -> None:
    err = op.error_message
    if err:
        raise RuntimeError(f"MechJeb {label} failed: {err}")


def execute_next_node(
    ctx: FlightContext,
    autowarp: bool = True,
    lead_time: float = 3.0,
    wait_comms: bool = True,
    autostage_stop: int | None = None,
) -> Outcome:
    """Execute the next maneuver node via MechJeb; detects burnout cleanly instead of hanging."""
    if wait_comms:
        ctx.wait_for_comms()

    mp = ctx.mj.maneuver_planner
    # FSW (fsw/warp.py) owns all time warp; MechJeb handles steering and burn execution only.
    mp.autowarp = False
    mp.lead_time = lead_time
    mp.kill_roll_rotation = True

    nodes = ctx.vessel.control.nodes
    if not nodes:
        raise RuntimeError("No maneuver node exists to execute.")

    # Drop any already-dry booster/transfer stage before aligning & warping so we don't slew dead mass
    # and estimate_burn_time() sees the real engine that will perform the burn.
    v = ctx.vessel
    while (
        autostage_stop is not None
        and v.control.current_stage > autostage_stop
        and not any(e.active and e.has_fuel for e in v.parts.engines)
    ):
        log.info("Current stage %d has no fueled active engine — staging before maneuver.", v.control.current_stage)
        v.control.activate_next_stage()
        time.sleep(1.5)
        v = ctx.vessel

    dv = nodes[0].delta_v
    log.info("Executing maneuver node (dV=%.1f m/s, T-%.0fs).", dv, nodes[0].time_to)
    mp.execute_next_node()

    if autowarp and getattr(ctx, "autowarp", True):
        warp.warp_to_node(ctx, nodes[0], lead_s=lead_time + 4.0)

    last_debug = 0.0
    last_info = 0.0
    last_stage_t = 0.0
    has_burned = False
    dry_since: float | None = None

    try:
        while mp.executing_node:
            now = time.monotonic()
            v = ctx.vessel
            active_nodes = v.control.nodes
            rem = active_nodes[0].remaining_delta_v if active_nodes else 0.0

            throttle = v.control.throttle
            has_fueled_engine = any(e.active and e.has_fuel for e in v.parts.engines)
            if throttle > 0.05 and v.thrust > 0.5:
                has_burned = True
                dry_since = None
            elif rem > 3.0 and (not has_fueled_engine or (throttle > 0.05 and v.thrust < 0.1)):
                if (
                    autostage_stop is not None
                    and v.control.current_stage > autostage_stop
                    and (now - last_stage_t) >= 2.0
                ):
                    log.info("Stage %d dry mid-burn (rem %.1f m/s) — staging.", v.control.current_stage, rem)
                    v.control.activate_next_stage()
                    time.sleep(0.4)
                    # Skip past any empty/already-jettisoned intermediate stage (e.g. fairing slot) immediately.
                    while (
                        ctx.vessel.control.current_stage > autostage_stop
                        and not any(e.active and e.has_fuel for e in ctx.vessel.parts.engines)
                    ):
                        log.info(
                            "Skipping empty intermediate stage %d mid-burn.",
                            ctx.vessel.control.current_stage,
                        )
                        ctx.vessel.control.activate_next_stage()
                        time.sleep(0.4)
                    last_stage_t = time.monotonic()
                    dry_since = None
                elif has_burned or throttle > 0.05 or not has_fueled_engine:
                    if dry_since is None:
                        dry_since = now
                    elif (now - dry_since) >= 4.0:
                        log.warning("Burned out mid-maneuver with %.1f m/s remaining.", rem)
                        mp.abort_node_execution()
                        v.control.throttle = 0.0
                        return BurnedOut(remaining_dv=rem, detail=ctx.status_line())
            else:
                dry_since = None

            if now - last_debug >= 2.0:
                log.debug("%s", ctx.status_line(f"Burn rem {rem:.1f} m/s"))
                last_debug = now
            if now - last_info >= 15.0:
                log.info("%s", ctx.status_line(f"Burn rem {rem:.1f} m/s"))
                last_info = now
            time.sleep(0.5)
    except KeyboardInterrupt:
        log.warning("KeyboardInterrupt — aborting MechJeb node execution and cutting throttle.")
        try:
            warp.stop(ctx)
            mp.abort_node_execution()
            ctx.vessel.control.throttle = 0.0
        except Exception:
            pass
        raise
    finally:
        warp.stop(ctx)

    log.info("Burn complete -> %s", ctx.status_line())
    return Ok(detail=ctx.status_line())


def change_apoapsis(
    ctx: FlightContext,
    alt_km: float,
    time_ref: str = "x_from_now",
    lead_time: float = 30.0,
    execute: bool = True,
    wait_comms: bool = True,
    autostage_stop: int | None = None,
) -> Outcome:
    clear_nodes(ctx)
    op = ctx.mj.maneuver_planner.operation_apoapsis
    op.new_apoapsis = alt_km * 1000.0
    op.time_selector.time_reference = _time_ref(ctx, time_ref)
    if time_ref == "x_from_now":
        op.time_selector.lead_time = lead_time
    op.make_nodes()
    _check_op_error(op, f"change_apoapsis({alt_km} km)")
    if execute:
        return execute_next_node(ctx, wait_comms=wait_comms, autostage_stop=autostage_stop)
    return Ok()


def change_periapsis(
    ctx: FlightContext,
    alt_km: float,
    time_ref: str = "apoapsis",
    lead_time: float = 30.0,
    execute: bool = True,
    wait_comms: bool = True,
    autostage_stop: int | None = None,
) -> Outcome:
    clear_nodes(ctx)
    op = ctx.mj.maneuver_planner.operation_periapsis
    op.new_periapsis = alt_km * 1000.0
    op.time_selector.time_reference = _time_ref(ctx, time_ref)
    if time_ref == "x_from_now":
        op.time_selector.lead_time = lead_time
    op.make_nodes()
    _check_op_error(op, f"change_periapsis({alt_km} km)")
    if execute:
        return execute_next_node(ctx, wait_comms=wait_comms, autostage_stop=autostage_stop)
    return Ok()


def circularize(
    ctx: FlightContext,
    time_ref: str = "apoapsis",
    execute: bool = True,
    wait_comms: bool = True,
    autostage_stop: int | None = None,
) -> Outcome:
    clear_nodes(ctx)
    op = ctx.mj.maneuver_planner.operation_circularize
    op.time_selector.time_reference = _time_ref(ctx, time_ref)
    op.make_nodes()
    _check_op_error(op, f"circularize({time_ref})")
    if execute:
        return execute_next_node(ctx, wait_comms=wait_comms, autostage_stop=autostage_stop)
    return Ok()


def change_inclination(
    ctx: FlightContext,
    inc_deg: float,
    time_ref: str = "eq_ascending",
    lead_time: float = 30.0,
    execute: bool = True,
    wait_comms: bool = True,
    autostage_stop: int | None = None,
) -> Outcome:
    clear_nodes(ctx)
    op = ctx.mj.maneuver_planner.operation_inclination
    op.new_inclination = inc_deg
    op.time_selector.time_reference = _time_ref(ctx, time_ref)
    if time_ref == "x_from_now":
        op.time_selector.lead_time = lead_time
    op.make_nodes()
    _check_op_error(op, f"change_inclination({inc_deg} deg)")
    if execute:
        return execute_next_node(ctx, wait_comms=wait_comms, autostage_stop=autostage_stop)
    return Ok()


def resonant_orbit(
    ctx: FlightContext,
    numerator: int,
    denominator: int,
    time_ref: str = "apoapsis",
    execute: bool = True,
    wait_comms: bool = True,
    autostage_stop: int | None = None,
) -> Outcome:
    """Create a resonant phasing orbit (e.g. 2/3 for deploying 3 evenly spaced relays)."""
    clear_nodes(ctx)
    op = ctx.mj.maneuver_planner.operation_resonant_orbit
    op.resonance_numerator = numerator
    op.resonance_denominator = denominator
    op.time_selector.time_reference = _time_ref(ctx, time_ref)
    op.make_nodes()
    _check_op_error(op, f"resonant_orbit({numerator}/{denominator})")
    if execute:
        return execute_next_node(ctx, wait_comms=wait_comms, autostage_stop=autostage_stop)
    return Ok()


def transfer_to_body(
    ctx: FlightContext,
    body_name: str,
    plan_capture: bool = False,
    execute: bool = True,
    wait_comms: bool = True,
    autostage_stop: int | None = None,
) -> Outcome:
    """Plan and execute a Hohmann transfer to a target celestial body (e.g. 'Mun', 'Minmus')."""
    bodies = ctx.sc.bodies
    if body_name not in bodies:
        raise ValueError(f"Unknown body '{body_name}'.")
    ctx.sc.target_body = bodies[body_name]
    clear_nodes(ctx)
    op = ctx.mj.maneuver_planner.operation_transfer
    op.plan_capture = plan_capture
    op.make_nodes()
    _check_op_error(op, f"transfer_to_body({body_name})")
    if execute:
        return execute_next_node(ctx, wait_comms=wait_comms, autostage_stop=autostage_stop)
    return Ok()


def course_correction(
    ctx: FlightContext,
    final_pe_km: float,
    execute: bool = True,
    wait_comms: bool = True,
    autostage_stop: int | None = None,
) -> Outcome:
    """Fine-tune closest approach periapsis at the currently targeted body."""
    clear_nodes(ctx)
    op = ctx.mj.maneuver_planner.operation_course_correction
    op.final_periapsis_altitude = final_pe_km * 1000.0
    op.make_nodes()
    _check_op_error(op, f"course_correction({final_pe_km} km)")
    if execute:
        return execute_next_node(ctx, wait_comms=wait_comms, autostage_stop=autostage_stop)
    return Ok()


def moon_return(
    ctx: FlightContext,
    kerbin_pe_km: float = 38.0,
    execute: bool = True,
    wait_comms: bool = True,
    autostage_stop: int | None = None,
) -> Outcome:
    """Plan and execute a return burn from a moon (Mun/Minmus) to Kerbin reentry."""
    clear_nodes(ctx)
    op = ctx.mj.maneuver_planner.operation_moon_return
    op.moon_return_altitude = kerbin_pe_km * 1000.0
    op.make_nodes()
    _check_op_error(op, f"moon_return({kerbin_pe_km} km)")
    if execute:
        return execute_next_node(ctx, wait_comms=wait_comms, autostage_stop=autostage_stop)
    return Ok()


def kill_relative_velocity(
    ctx: FlightContext,
    time_ref: str = "closest_approach",
    lead_time: float = 15.0,
    execute: bool = True,
    wait_comms: bool = True,
    autostage_stop: int | None = None,
) -> Outcome:
    """Match velocities with the currently targeted vessel."""
    clear_nodes(ctx)
    op = ctx.mj.maneuver_planner.operation_kill_rel_vel
    op.time_selector.time_reference = _time_ref(ctx, time_ref)
    if time_ref == "x_from_now":
        op.time_selector.lead_time = lead_time
    op.make_nodes()
    _check_op_error(op, f"kill_relative_velocity({time_ref})")
    if execute:
        return execute_next_node(ctx, wait_comms=wait_comms, autostage_stop=autostage_stop)
    return Ok()
