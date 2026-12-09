"""MechJeb Ascent Guidance wrapper with polar-safe circularization and structured logging."""

from __future__ import annotations

from dataclasses import dataclass
import math
import time

from .connection import FlightContext
from .log import get_logger
from .maneuver import circularize, clear_nodes, execute_next_node
from .outcomes import BurnedOut, Failed, Ok
from .payload import deploy_solar_and_antennas
from .science import ScienceManager

log = get_logger("ascent")


@dataclass
class AscentConfig:
    alt_km: float = 100.0
    inclination: float = 0.0
    stop_stage: int = 2
    fairing_alt_km: float = 55.0
    max_aoa: float = 5.0
    max_q: float = 20000.0
    turn_start_vel: float | None = None
    autowarp: bool = True
    deploy_panels: bool = True
    deploy_antennas: bool = True


def launch_to_orbit(
    ctx: FlightContext,
    cfg: AscentConfig,
    science_mgr: ScienceManager | None = None,
    dry_run: bool = False,
    auto_yes: bool = False,
) -> bool:
    """Configure MechJeb Classic Ascent Guidance, launch, and circularize via Maneuver Planner."""
    ctx.require_flight(require_mechjeb=True)
    vessel = ctx.vessel
    mj = ctx.mj

    body = vessel.orbit.body
    atm_alt = body.atmosphere_depth if body.has_atmosphere else 0.0
    is_airless = atm_alt <= 0.0

    fairings = [f for f in vessel.parts.fairings if not f.jettisoned]
    ec, ec_max = ctx.ec()

    log.info(
        "Pre-flight: %s on %s | Stage %d (stop %d) | Target %.1f km @ %.1f deg | EC %.0f/%.0f",
        vessel.name,
        body.name,
        vessel.control.current_stage,
        cfg.stop_stage,
        cfg.alt_km,
        cfg.inclination,
        ec,
        ec_max,
    )
    if vessel.situation.name not in ("pre_launch", "landed"):
        log.warning("Vessel situation is '%s', not pre_launch/landed.", vessel.situation.name)

    ascent = mj.ascent_guidance
    settings = ascent.settings
    staging = settings.staging
    thrust = settings.thrust

    ascent.enabled = False
    ascent.ascent_type = mj.AscentType.classic
    ascent.desired_orbit_altitude = cfg.alt_km * 1000.0
    ascent.desired_inclination = cfg.inclination

    if cfg.turn_start_vel is not None:
        ascent.classic_path.auto_path = False
        ascent.classic_path.turn_start_velocity = cfg.turn_start_vel
    else:
        ascent.classic_path.auto_path = True

    settings.limit_angle_of_attack = not is_airless
    settings.max_angle_of_attack = cfg.max_aoa
    settings.corrective_steering = True
    # FSW (fsw/warp.py) owns all time warp; never let MechJeb warp during ascent.
    settings.autowarp = False
    # Always circularize via pure-prograde Maneuver Planner to avoid Classic Ascent's
    # high-polar 180-deg retrograde U-turn bug.
    settings.skip_circularization = True
    settings.autodeploy_solar_panels = cfg.deploy_panels
    settings.auto_deploy_antennas = cfg.deploy_antennas

    thrust.limit_dynamic_pressure = not is_airless
    thrust.max_dynamic_pressure = cfg.max_q
    thrust.limit_to_prevent_overheats = True

    settings.autostage = True
    staging.autostage_limit = cfg.stop_stage
    staging.autostage_pre_delay = 0.5
    staging.autostage_post_delay = 0.5

    if dry_run:
        log.info("Dry-run complete (not launching).")
        return True

    if not ctx.confirm("Engage MechJeb and ignite liftoff?", auto_yes=auto_yes):
        return False

    ascent.enabled = True
    if vessel.situation.name == "pre_launch":
        vessel.control.activate_next_stage()
        log.info("Liftoff from %s.", body.name)
    elif vessel.situation.name == "landed":
        vessel.control.gear = False
        log.info("Liftoff from %s surface.", body.name)

    fairings_popped = len(fairings) == 0
    last_status = ""
    last_debug = 0.0

    try:
        while True:
            v = ctx.vessel
            alt_km = v.flight().mean_altitude / 1000.0
            ap_km = v.orbit.apoapsis_altitude / 1000.0
            pe_km = v.orbit.periapsis_altitude / 1000.0
            inc_deg = math.degrees(v.orbit.inclination)
            status = ascent.status
            now = time.monotonic()

            if not fairings_popped and alt_km >= cfg.fairing_alt_km:
                log.info("Jettisoning fairing(s) at %.1f km.", alt_km)
                for f in v.parts.fairings:
                    if not f.jettisoned:
                        f.jettison()
                fairings_popped = True

            if science_mgr is not None:
                science_mgr.tick(ctx, quiet_zones=True)

            if status != last_status:
                log.info(
                    "Ascent [%s]: Alt %.1f km | Ap %.1f km | Pe %.1f km | Inc %.1f deg | Stage %d",
                    status,
                    alt_km,
                    ap_km,
                    pe_km,
                    inc_deg,
                    v.control.current_stage,
                )
                last_status = status
                last_debug = now
            elif (now - last_debug) >= 2.0:
                log.debug(
                    "Alt %6.1f km | Ap %6.1f km | Pe %7.1f km | Inc %5.1f deg | Stage %d | %s",
                    alt_km,
                    ap_km,
                    pe_km,
                    inc_deg,
                    v.control.current_stage,
                    status,
                )
                last_debug = now

            if not ascent.enabled:
                log.info("Ascent burn complete; clearing atmosphere.")
                break

            time.sleep(0.5)

        if not is_airless:
            min_clear_m = atm_alt + 500.0
            while ctx.vessel.flight().mean_altitude < min_clear_m:
                if ctx.vessel.orbit.apoapsis_altitude < min_clear_m:
                    log.error("Apoapsis fell below atmosphere (%s).", ctx.status_line())
                    return False
                if science_mgr is not None:
                    science_mgr.tick(ctx, quiet_zones=True)
                time.sleep(0.5)

        if not fairings_popped:
            for f in ctx.vessel.parts.fairings:
                if not f.jettisoned:
                    f.jettison()
        if cfg.deploy_panels or cfg.deploy_antennas:
            deploy_solar_and_antennas(ctx)

        safe_pe_m = atm_alt if not is_airless else min(10_000.0, cfg.alt_km * 500.0)
        if ctx.vessel.orbit.periapsis_altitude < safe_pe_m:
            log.info("Circularizing at apoapsis (pure prograde).")
            circularize(ctx, time_ref="apoapsis", execute=False, wait_comms=True)
            nodes = ctx.vessel.control.nodes
            if not nodes:
                raise RuntimeError("Circularization node was not created.")
            n = nodes[0]
            if n.prograde < 0.0 or n.delta_v > 2500.0:
                clear_nodes(ctx)
                raise RuntimeError(
                    f"Safety abort: abnormal circularization node (dV={n.delta_v:.1f} m/s, prograde={n.prograde:.1f} m/s)."
                )
            res = execute_next_node(ctx, autowarp=cfg.autowarp, wait_comms=True, autostage_stop=cfg.stop_stage)
            if isinstance(res, (BurnedOut, Failed)):
                log.error("Circularization failed: %s", res)
                return False

        log.info("Orbit achieved -> %s", ctx.status_line())
        return ctx.vessel.orbit.periapsis_altitude > safe_pe_m
    except KeyboardInterrupt:
        log.warning("KeyboardInterrupt — disarming MechJeb and cutting throttle.")
        try:
            ascent.enabled = False
            mj.maneuver_planner.abort_node_execution()
            ctx.vessel.control.throttle = 0.0
        except Exception:
            pass
        raise
