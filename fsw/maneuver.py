"""Thin MechJeb Maneuver Planner & Smart A.S.S. wrappers (MechJeb owns warp; missions own staging)."""

from __future__ import annotations

import math
import time

from .connection import FlightContext
from .log import get_logger, play_jingle
from .outcomes import BurnedOut, Ok, Outcome
from .recorder import record_event, record_sample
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
) -> Outcome:
    """Execute the next maneuver node via MechJeb; returns BurnedOut if active stage runs dry."""
    if wait_comms:
        ctx.wait_for_comms()

    nodes = ctx.vessel.control.nodes
    if not nodes:
        raise RuntimeError("No maneuver node exists to execute.")

    # Pre-burn dV check: abort before ignition if total vessel dV cannot complete the node.
    node_dv = nodes[0].delta_v
    total_dv = 0.0
    try:
        ker = ctx.conn.kerbal_engineer_redux
        if ker.available:
            stages = ker.stages(ctx.vessel)
            if stages:
                total_dv = max((float(s.total_delta_v) for s in stages), default=0.0)
    except Exception:
        total_dv = 0.0
    if total_dv > 0.0 and node_dv > total_dv + 5.0:
        log.warning(
            "Insufficient dV before ignition: node needs %.1f m/s, vessel has %.1f m/s total — handing back control.",
            node_dv,
            total_dv,
        )
        log.debug("%s", ctx.diagnostic_line("DV_SHORTFALL"))
        play_jingle("abort_warn")
        return BurnedOut(remaining_dv=node_dv, detail=f"need {node_dv:.0f} m/s, have {total_dv:.0f} m/s")

    mp = ctx.mj.maneuver_planner
    mp.autowarp = autowarp and getattr(ctx, "autowarp", True)
    mp.lead_time = lead_time
    mp.kill_roll_rotation = True

    log.info("Executing maneuver node (dV=%.1f m/s, T-%.0fs).", nodes[0].delta_v, nodes[0].time_to)
    record_sample(ctx, "coast", force=True)
    mp.execute_next_node()

    last_debug = 0.0
    last_info = time.monotonic()
    last_rem: float | None = None
    dry_since: float | None = None
    stalled_since: float | None = None
    burn_started = False

    try:
        while mp.executing_node:
            now = time.monotonic()
            v = ctx.vessel
            active_nodes = v.control.nodes
            rem = active_nodes[0].remaining_delta_v if active_nodes else 0.0
            burning = v.thrust > 0.1

            if not burn_started and (burning or (node_dv > 0.5 and rem < node_dv - 0.5)):
                burn_started = True
                record_sample(ctx, "burn", force=True)
                record_event(ctx, "burn", f"Burn Start ({node_dv:.0f} m/s)")

            record_sample(ctx, "burn" if burn_started else "warp")

            has_fueled = any(e.active and e.has_fuel for e in v.parts.engines)
            dry_now = rem > 3.0 and (not has_fueled or (v.control.throttle > 0.05 and not burning))
            stalled_now = (
                burn_started
                and not burning
                and rem > 3.0
                and (not active_nodes or active_nodes[0].time_to <= 0.0)
            )
            dry_since = (now if dry_since is None else dry_since) if dry_now else None
            stalled_since = (now if stalled_since is None else stalled_since) if stalled_now else None
            if (dry_since is not None and (now - dry_since) >= 4.0) or (
                stalled_since is not None and (now - stalled_since) >= 6.0
            ):
                log.warning("Burned out mid-maneuver with %.1f m/s remaining.", rem)
                log.debug("%s", ctx.diagnostic_line("BURNOUT"))
                record_sample(ctx, "burn", force=True)
                record_event(ctx, "burn", f"Burnout ({rem:.0f} m/s rem)")
                play_jingle("abort_warn")
                mp.abort_node_execution()
                v.control.throttle = 0.0
                return BurnedOut(remaining_dv=rem, detail=ctx.status_line())

            rem_changed = last_rem is None or abs(rem - last_rem) >= 0.5
            debug_interval = 2.0 if (burning and rem_changed) else 10.0
            if now - last_debug >= debug_interval:
                log.debug(
                    "%s",
                    ctx.status_line(
                        f"Burn rem {rem:.1f} m/s | Thr {v.control.throttle * 100:.0f}% ({v.thrust / 1000:.1f}kN)"
                    ),
                )
                last_debug = now
                last_rem = rem
            if burning and now - last_info >= 20.0:
                log.info("%s", ctx.status_line(f"Burn rem {rem:.1f} m/s"))
                last_info = now
            time.sleep(0.5)
    except KeyboardInterrupt:
        log.warning("KeyboardInterrupt — aborting MechJeb node execution and cutting throttle.")
        try:
            mp.abort_node_execution()
            ctx.vessel.control.throttle = 0.0
        except Exception:
            pass
        raise

    if not burn_started:
        record_event(ctx, "burn", f"Burn Start ({node_dv:.0f} m/s)")
    record_sample(ctx, "burn", force=True)
    record_event(ctx, "burn", f"Burn Complete ({node_dv:.0f} m/s)")
    log.info("Burn complete -> %s", ctx.status_line())
    play_jingle("orbit_burn")
    return Ok(detail=ctx.status_line())


def change_apoapsis(
    ctx: FlightContext,
    alt_km: float,
    time_ref: str = "x_from_now",
    lead_time: float = 30.0,
    execute: bool = True,
    wait_comms: bool = True,
) -> Outcome:
    """Plan (and optionally execute) a MechJeb OperationApoapsis node to `alt_km`."""
    clear_nodes(ctx)
    op = ctx.mj.maneuver_planner.operation_apoapsis
    op.new_apoapsis = alt_km * 1000.0
    op.time_selector.time_reference = _time_ref(ctx, time_ref)
    if time_ref == "x_from_now":
        op.time_selector.lead_time = lead_time
    op.make_nodes()
    _check_op_error(op, f"change_apoapsis({alt_km} km)")
    return execute_next_node(ctx, wait_comms=wait_comms) if execute else Ok()


def change_periapsis(
    ctx: FlightContext,
    alt_km: float,
    time_ref: str = "apoapsis",
    lead_time: float = 30.0,
    execute: bool = True,
    wait_comms: bool = True,
) -> Outcome:
    """Plan (and optionally execute) a MechJeb OperationPeriapsis node to `alt_km`."""
    clear_nodes(ctx)
    op = ctx.mj.maneuver_planner.operation_periapsis
    op.new_periapsis = alt_km * 1000.0
    op.time_selector.time_reference = _time_ref(ctx, time_ref)
    if time_ref == "x_from_now":
        op.time_selector.lead_time = lead_time
    op.make_nodes()
    _check_op_error(op, f"change_periapsis({alt_km} km)")
    return execute_next_node(ctx, wait_comms=wait_comms) if execute else Ok()


def circularize(
    ctx: FlightContext,
    time_ref: str = "apoapsis",
    execute: bool = True,
    wait_comms: bool = True,
) -> Outcome:
    """Plan (and optionally execute) a MechJeb OperationCircularize node at `time_ref`."""
    clear_nodes(ctx)
    op = ctx.mj.maneuver_planner.operation_circularize
    op.time_selector.time_reference = _time_ref(ctx, time_ref)
    op.make_nodes()
    _check_op_error(op, f"circularize({time_ref})")
    return execute_next_node(ctx, wait_comms=wait_comms) if execute else Ok()


def change_inclination(
    ctx: FlightContext,
    inc_deg: float,
    time_ref: str = "eq_highest_ad",
    lead_time: float = 30.0,
    execute: bool = True,
    wait_comms: bool = True,
) -> Outcome:
    """Plan (and optionally execute) a MechJeb OperationInclination node to `inc_deg`."""
    clear_nodes(ctx)
    op = ctx.mj.maneuver_planner.operation_inclination
    op.new_inclination = inc_deg
    op.time_selector.time_reference = _time_ref(ctx, time_ref)
    if time_ref == "x_from_now":
        op.time_selector.lead_time = lead_time
    op.make_nodes()
    _check_op_error(op, f"change_inclination({inc_deg} deg)")
    return execute_next_node(ctx, wait_comms=wait_comms) if execute else Ok()


def resonant_orbit(
    ctx: FlightContext,
    numerator: int,
    denominator: int,
    time_ref: str = "apoapsis",
    execute: bool = True,
    wait_comms: bool = True,
) -> Outcome:
    """Plan (and optionally execute) a MechJeb OperationResonantOrbit node for `numerator`/`denominator`."""
    clear_nodes(ctx)
    op = ctx.mj.maneuver_planner.operation_resonant_orbit
    op.resonance_numerator = numerator
    op.resonance_denominator = denominator
    op.time_selector.time_reference = _time_ref(ctx, time_ref)
    op.make_nodes()
    _check_op_error(op, f"resonant_orbit({numerator}/{denominator})")
    return execute_next_node(ctx, wait_comms=wait_comms) if execute else Ok()


def match_planes(
    ctx: FlightContext,
    body_name: str,
    time_ref: str = "rel_highest_ad",
    min_rel_inc_deg: float = 0.5,
    execute: bool = True,
    wait_comms: bool = True,
) -> Outcome:
    """Match orbital plane with a target body via MechJeb OperationPlane."""
    bodies = ctx.sc.bodies
    if body_name not in bodies:
        raise ValueError(f"Unknown body '{body_name}'.")
    target_body = bodies[body_name]
    rel_inc = math.degrees(ctx.vessel.orbit.relative_inclination(target_body.orbit))
    if rel_inc <= min_rel_inc_deg:
        log.info("Already co-planar with %s (rel inc %.2f deg <= %.2f deg).", body_name, rel_inc, min_rel_inc_deg)
        return Ok(detail=f"rel_inc={rel_inc:.2f} deg")

    ctx.sc.target_body = target_body
    time.sleep(0.2)
    clear_nodes(ctx)
    op = ctx.mj.maneuver_planner.operation_plane
    op.time_selector.time_reference = _time_ref(ctx, time_ref)
    op.make_nodes()
    _check_op_error(op, f"match_planes({body_name})")
    log.info("Matching orbital plane with %s (rel inc %.2f deg -> 0 deg).", body_name, rel_inc)
    return execute_next_node(ctx, wait_comms=wait_comms) if execute else Ok()


def transfer_to_body(
    ctx: FlightContext,
    body_name: str,
    plan_capture: bool = False,
    execute: bool = True,
    wait_comms: bool = True,
    avoid_obstruction: bool = True,
    max_avoid_attempts: int = 8,
) -> Outcome:
    """Plan/execute MechJeb Hohmann transfer to `body_name`, auto-warping >= 2 h if a sibling moon obstructs next_orbit."""
    bodies = ctx.sc.bodies
    if body_name not in bodies:
        raise ValueError(f"Unknown body '{body_name}'.")
    target_body = bodies[body_name]
    cur_body = ctx.vessel.orbit.body
    same_parent_moon = target_body.orbit is not None and target_body.orbit.body == cur_body

    ctx.sc.target_body = target_body
    time.sleep(0.2)
    op = ctx.mj.maneuver_planner.operation_transfer
    op.plan_capture = plan_capture

    attempts = max(1, max_avoid_attempts) if (avoid_obstruction and same_parent_moon and execute) else 1
    for attempt in range(attempts):
        clear_nodes(ctx)
        op.make_nodes()
        _check_op_error(op, f"transfer_to_body({body_name})")
        if not (avoid_obstruction and same_parent_moon and execute):
            break

        nodes = ctx.vessel.control.nodes
        if not nodes:
            break
        time.sleep(0.1)
        n_nxt = nodes[0].orbit.next_orbit
        obstructed = (
            n_nxt is not None
            and n_nxt.body != target_body
            and n_nxt.body != cur_body
            and n_nxt.body.orbit is not None
            and n_nxt.body.orbit.body == cur_body
        )
        if not obstructed:
            break

        if attempt + 1 >= attempts:
            log.warning(
                "Transfer to %s still obstructed by %s after %d attempts — executing anyway.",
                body_name,
                n_nxt.body.name,
                attempts,
            )
            break

        if not getattr(ctx, "autowarp", True):
            log.warning("Planned %s transfer clips %s SOI, but autowarp is disabled.", body_name, n_nxt.body.name)
            break

        step_s = max(7200.0, 0.5 * ctx.vessel.orbit.period)
        log.warning(
            "Planned %s transfer #%d clips %s SOI — clearing node and warping %.1f h to clear %s.",
            body_name,
            attempt + 1,
            n_nxt.body.name,
            step_s / 3600.0,
            n_nxt.body.name,
        )
        clear_nodes(ctx)
        warp.warp_to(ctx, ctx.sc.ut + step_s, lead_s=0.0, label=f"clear {n_nxt.body.name} phase")

    return execute_next_node(ctx, wait_comms=wait_comms) if execute else Ok()


def interplanetary_transfer_to(
    ctx: FlightContext,
    body_name: str,
    wait_for_phase_angle: bool = True,
    execute: bool = True,
    wait_comms: bool = True,
) -> Outcome:
    """Plan (and optionally execute) a MechJeb OperationInterplanetaryTransfer burn to `body_name`."""
    bodies = ctx.sc.bodies
    if body_name not in bodies:
        raise ValueError(f"Unknown body '{body_name}'.")
    target_body = bodies[body_name]

    ctx.sc.target_body = target_body
    time.sleep(0.2)
    clear_nodes(ctx)
    op = ctx.mj.maneuver_planner.operation_interplanetary_transfer
    op.wait_for_phase_angle = wait_for_phase_angle
    op.make_nodes()

    nodes = ctx.vessel.control.nodes
    err = (op.error_message or "").strip()
    if err:
        if nodes and err.lower().startswith("warning:"):
            log.warning("MechJeb interplanetary_transfer_to(%s): %s", body_name, err)
        else:
            raise RuntimeError(f"MechJeb interplanetary_transfer_to({body_name}) failed: {err}")
    if not nodes:
        raise RuntimeError(f"MechJeb interplanetary_transfer_to({body_name}) created no maneuver node.")

    log.info(
        "Planned interplanetary transfer to %s (dV=%.1f m/s, T-%.1f Kerbin d).",
        body_name,
        nodes[0].delta_v,
        nodes[0].time_to / 21600.0,
    )
    return execute_next_node(ctx, wait_comms=wait_comms) if execute else Ok()


def course_correction(
    ctx: FlightContext,
    final_pe_km: float,
    execute: bool = True,
    wait_comms: bool = True,
) -> Outcome:
    """Plan (and optionally execute) a MechJeb OperationCourseCorrection node to `final_pe_km`."""
    clear_nodes(ctx)
    op = ctx.mj.maneuver_planner.operation_course_correction
    op.final_periapsis_altitude = final_pe_km * 1000.0
    op.make_nodes()
    _check_op_error(op, f"course_correction({final_pe_km} km)")
    return execute_next_node(ctx, wait_comms=wait_comms) if execute else Ok()


def moon_return(
    ctx: FlightContext,
    kerbin_pe_km: float = 38.0,
    execute: bool = True,
    wait_comms: bool = True,
) -> Outcome:
    """Plan (and optionally execute) a MechJeb OperationMoonReturn burn targeting `kerbin_pe_km`."""
    clear_nodes(ctx)
    op = ctx.mj.maneuver_planner.operation_moon_return
    op.moon_return_altitude = kerbin_pe_km * 1000.0
    op.make_nodes()
    _check_op_error(op, f"moon_return({kerbin_pe_km} km)")
    return execute_next_node(ctx, wait_comms=wait_comms) if execute else Ok()


def kill_relative_velocity(
    ctx: FlightContext,
    time_ref: str = "closest_approach",
    lead_time: float = 15.0,
    execute: bool = True,
    wait_comms: bool = True,
) -> Outcome:
    """Plan (and optionally execute) a MechJeb OperationKillRelVel node at `time_ref`."""
    clear_nodes(ctx)
    op = ctx.mj.maneuver_planner.operation_kill_rel_vel
    op.time_selector.time_reference = _time_ref(ctx, time_ref)
    if time_ref == "x_from_now":
        op.time_selector.lead_time = lead_time
    op.make_nodes()
    _check_op_error(op, f"kill_relative_velocity({time_ref})")
    return execute_next_node(ctx, wait_comms=wait_comms) if execute else Ok()
