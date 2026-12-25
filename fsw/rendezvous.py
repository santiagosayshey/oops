"""Thin MechJeb Rendezvous Autopilot wrapper."""

from __future__ import annotations

import math
import time

import krpc

from .connection import FlightContext
from .log import get_logger, play_jingle
from .outcomes import Failed, Ok, Outcome
from .recorder import record_event, record_sample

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


def _auto_phasing_orbits(vessel) -> int:
    """Compute diminishing-returns + Snacks-aware max_phasing_orbits in [5, 25] for any body."""
    if vessel.crew_count <= 0:
        return 25
    try:
        snacks = float(vessel.resources.amount("Snacks"))
        period_s = float(vessel.orbit.period)
    except Exception:
        return 15
    if period_s <= 0.0:
        return 15
    # 3 meals/Kerbin-day (21,600 s) per crewmember; spend <= min(5% endurance, 2 Kerbin days = 43,200 s).
    burn_per_s = 3.0 * vessel.crew_count / 21600.0
    endurance_s = snacks / burn_per_s if burn_per_s > 0.0 else 43200.0
    budget_s = min(0.05 * endurance_s, 43200.0)
    return max(5, min(25, int(budget_s / period_s)))


def rendezvous_with_target(
    ctx: FlightContext,
    target,
    desired_distance: float = 100.0,
    max_phasing_orbits: int | None = None,
    max_closing_speed: float = 50.0,
    autowarp: bool = True,
    wait_comms: bool = True,
    early_standoff_m: float | None = None,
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

    phasing_cap = _auto_phasing_orbits(ctx.vessel) if max_phasing_orbits is None else max_phasing_orbits
    standoff_limit_m = (
        max(desired_distance * 2.5, 500.0)
        if early_standoff_m is None
        else float(early_standoff_m)
    )
    ra = ctx.mj.rendezvous_autopilot
    ra.enabled = False
    ra.desired_distance = desired_distance
    ra.max_phasing_orbits = phasing_cap
    ra.max_closing_speed = max_closing_speed
    ra.autowarp = autowarp and getattr(ctx, "autowarp", True)

    dist0, _ = relative_state(ctx.vessel, target)
    log.info(
        "Engaging MechJeb Rendezvous Autopilot -> '%s' (%.1f km, max %d phasing orbits).",
        target.name,
        dist0 / 1000.0,
        phasing_cap,
    )
    ra.enabled = True
    record_sample(ctx, "rendezvous", force=True)
    record_event(ctx, "rendezvous", f"Rendezvous Start: {target.name}")

    last_status = ""
    last_debug = 0.0
    standoff_ticks = 0
    try:
        while ra.enabled:
            v = ctx.vessel
            dist, rspd = relative_state(v, target)
            status = ra.status
            status_l = str(status or "").lower()
            now = time.monotonic()

            record_sample(ctx, "rendezvous")

            if status != last_status:
                log.info("Rendezvous [%s]: Dist %.2f km | RelV %.1f m/s", status, dist / 1000.0, rspd)
                last_status = status
                last_debug = now
            elif (now - last_debug) >= 2.5:
                log.debug("Dist %.1f m | RelV %.1f m/s | %s", dist, rspd, ctx.status_line(status))
                last_debug = now

            actively_burning = ("matching" in status_l) or ("executing" in status_l)
            hop_status = ("close to target" in status_l) or ("plotting intercept" in status_l)
            if standoff_limit_m > 0.0 and not actively_burning and dist <= standoff_limit_m:
                if hop_status and rspd <= 1.5:
                    trigger_early = True
                elif rspd <= 0.5:
                    standoff_ticks += 1
                    trigger_early = standoff_ticks >= 2
                else:
                    standoff_ticks = 0
                    trigger_early = False
                if trigger_early:
                    log.info(
                        "Early standoff reached (%.1f m <= %.0f m, RelV %.2f m/s, status='%s') — stopping Rendezvous Autopilot.",
                        dist,
                        standoff_limit_m,
                        rspd,
                        status,
                    )
                    try:
                        ra.enabled = False
                        ctx.mj.maneuver_planner.abort_node_execution()
                        v.control.throttle = 0.0
                        for node in list(v.control.nodes):
                            node.remove()
                    except Exception:
                        pass
                    record_sample(ctx, "rendezvous", force=True)
                    record_event(ctx, "rendezvous", f"Rendezvous Early Standoff: {target.name}")
                    return Ok(detail=f"early standoff {dist:.1f} m, {rspd:.2f} m/s")
            else:
                standoff_ticks = 0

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
    record_sample(ctx, "rendezvous", force=True)
    record_event(ctx, "rendezvous", f"Rendezvous Complete: {target.name}")
    return Ok(detail=f"{dist:.1f} m, {rspd:.2f} m/s")


def dock_with_target(
    ctx: FlightContext,
    target,
    speed_limit: float = 0.5,
    wait_comms: bool = True,
    my_port=None,
    tgt_port=None,
    wait_fn=None,
    auto_select_port: bool = False,
) -> Outcome:
    """Use MechJeb Docking Autopilot to hard-dock to the operator-selected (or explicit) port on target."""
    if wait_comms:
        ctx.wait_for_comms()

    sc = ctx.sc
    v = ctx.vessel
    ready = sc.DockingPortState.ready
    docked = sc.DockingPortState.docked

    if my_port is None:
        ctrl_port = v.parts.controlling.docking_port
        if ctrl_port is not None and ctrl_port.state == ready:
            my_port = ctrl_port
        else:
            my_ports = [p for p in v.parts.docking_ports if p.state == ready]
            if not my_ports:
                return Failed(reason="No ready docking port found on active vessel.")
            my_port = my_ports[0]

    if tgt_port is None:
        while tgt_port is None:
            preset = sc.target_docking_port
            if preset is not None and preset.part.vessel == target and preset.state == ready:
                tgt_port = preset
                log.info("Using operator-selected target docking port (%s) on '%s'.", preset.part.title, target.name)
                break
            if auto_select_port:
                tgt_ports = [p for p in target.parts.docking_ports if p.state == ready]
                if not tgt_ports:
                    return Failed(reason=f"No ready docking port found on target '{target.name}'.")
                frame = v.orbit.body.non_rotating_reference_frame
                my_pos = my_port.position(frame)

                def _port_score(p) -> float:
                    p_pos = p.position(frame)
                    p_dir = p.direction(frame)
                    vec = tuple(a - b for a, b in zip(my_pos, p_pos))
                    mag = math.sqrt(sum(c * c for c in vec)) or 1.0
                    return sum((c / mag) * d for c, d in zip(vec, p_dir))

                tgt_port = max(tgt_ports, key=_port_score)
                break
            if wait_fn is None:
                return Failed(
                    reason=f"No ready docking port selected on '{target.name}'. Right-click target port -> Set as Target."
                )
            dist_now, _ = relative_state(ctx.vessel, target)
            wait_fn(
                f"Holding {dist_now:.0f} m from '{target.name}'. "
                f"Right-click your chosen docking port -> 'Set as Target' (and 'Control from Here' on our port if needed), "
                f"then press ENTER to engage Docking Autopilot."
            )
            # Re-check controlling port in case operator also switched our docking port during pause.
            ctrl_port = ctx.vessel.parts.controlling.docking_port
            if ctrl_port is not None and ctrl_port.state == ready:
                my_port = ctrl_port

    v.parts.controlling = my_port.part
    sc.target_docking_port = tgt_port
    time.sleep(0.2)
    if sc.target_docking_port is None:
        return Failed(
            reason=f"KSP did not lock target docking port on '{target.name}' (must be within 200 m physics range)."
        )
    tc = ctx.mj.target_controller
    t_wait = time.monotonic()
    while not tc.normal_target_exists and (time.monotonic() - t_wait) < 3.0:
        time.sleep(0.1)
    if not tc.normal_target_exists:
        return Failed(reason=f"MechJeb TargetController did not acquire docking port on '{target.name}'.")

    v.control.rcs = True
    da = ctx.mj.docking_autopilot
    da.enabled = False
    da.speed_limit = speed_limit
    da.force_roll = False

    initial_vessel = v
    initial_parts = len(v.parts.all)
    initial_target_parts = len(target.parts.all)
    tgt_name = str(target.name)
    log.info("Engaging MechJeb Docking Autopilot -> '%s' (speed limit %.2f m/s).", tgt_name, speed_limit)
    da.enabled = True
    record_sample(ctx, "docking", force=True)
    record_event(ctx, "docking", f"Docking Start: {tgt_name}")

    last_status = ""
    last_debug = 0.0
    conn_err: Exception | None = None
    try:
        while da.enabled:
            try:
                if my_port.state == docked:
                    break
                dist, rspd = relative_state(ctx.vessel, target)
            except (krpc.error.ConnectionError, OSError) as exc:
                conn_err = exc
                log.error("kRPC connection lost during docking: %s", exc)
                break
            except (krpc.error.ServerError, ValueError, KeyError, RuntimeError):
                # Target vessel (or my_port reference) invalidates the instant hard-dock merges vessels.
                break
            now = time.monotonic()
            status = da.status
            record_sample(ctx, "docking")

            if status != last_status:
                log.info("Docking [%s]: Dist %.1f m | RelV %.2f m/s", status, dist, rspd)
                last_status = status
                last_debug = now
            elif (now - last_debug) >= 2.5:
                log.debug("Docking [%s]: Dist %.1f m | RelV %.2f m/s", status, dist, rspd)
                last_debug = now
            time.sleep(0.4)
    except KeyboardInterrupt:
        log.warning("KeyboardInterrupt — disarming MechJeb Docking Autopilot.")
        raise
    finally:
        try:
            da.enabled = False
            ctx.vessel.control.rcs = False
        except Exception:
            pass

    if conn_err is not None:
        return Failed(reason=f"kRPC connection lost during docking: {conn_err}")

    time.sleep(1.0)
    try:
        live_vessels = list(ctx.sc.vessels)
        live_vessel = ctx.vessel
        live_parts = len(live_vessel.parts.all)
    except (krpc.error.RemoteError, OSError) as exc:
        return Failed(reason=f"Could not verify docking state over kRPC: {exc}")

    port_now_docked = False
    try:
        port_now_docked = my_port.state == docked
    except (krpc.error.ServerError, ValueError, KeyError, RuntimeError):
        port_now_docked = False

    target_merged_into_us = (target not in live_vessels) and (live_parts > initial_parts)
    we_merged_into_target = (
        (initial_vessel not in live_vessels)
        and (live_vessel == target)
        and (live_parts > initial_target_parts)
    )
    if target_merged_into_us or we_merged_into_target or port_now_docked:
        play_jingle("docking")
        log.info("Hard dock confirmed on %s.", live_vessel.name)
        record_sample(ctx, "docking", force=True)
        record_event(ctx, "docking", f"Hard Dock: {tgt_name}")
        return Ok(detail=f"Docked ({live_vessel.name})")
    return Failed(reason=f"Docking autopilot ended without hard dock (last status: '{last_status}').")


def undock(
    ctx: FlightContext,
    settle_s: float = 20.0,
    backaway_s: float = 1.5,
    *,
    part_name: str | None = None,
) -> Outcome:
    """Undock the active vessel from a docked port, back clear via RCS, and let it drift clear."""
    docked = ctx.sc.DockingPortState.docked
    ports = [
        p
        for p in ctx.vessel.parts.docking_ports
        if p.state == docked and (part_name is None or p.part.name == part_name)
    ]
    if not ports:
        label = f" matching '{part_name}'" if part_name else ""
        return Failed(reason=f"No docked port{label} found on active vessel.")
    if part_name is None and len(ports) > 1:
        names = ", ".join(f"{p.part.title} ({p.part.name})" for p in ports)
        log.warning(
            "Multiple docked ports (%d) on %s (%s) — pass part_name= explicitly to undock safely.",
            len(ports),
            ctx.vessel.name,
            names,
        )
        return Failed(
            reason=f"Multiple docked ports ({len(ports)}) on {ctx.vessel.name} — specify part_name= to undock safely."
        )
    log.info("Undocking from %s.", ports[0].part.title)
    ports[0].undock()
    time.sleep(2.0)

    v = ctx.vessel
    if backaway_s > 0.0 and v.type.name != "station" and v.parts.rcs:
        log.info("Backing clear of target with %.1fs aft RCS pulse.", backaway_s)
        try:
            v.control.rcs = True
            v.control.forward = -0.5
            time.sleep(backaway_s)
        finally:
            v.control.forward = 0.0
            v.control.rcs = False

    time.sleep(settle_s)
    log.info("Undocked cleanly -> %s", ctx.status_line())
    record_sample(ctx, "coast", force=True)
    record_event(ctx, "coast", "Undocked")
    return Ok(detail="Undocked")
