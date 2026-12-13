"""Atmospheric reentry monitoring & parachute arming (staging is owned by the mission)."""

from __future__ import annotations

import time

from .connection import FlightContext
from .log import get_logger, play_jingle
from .maneuver import set_smart_ass
from .science import collect_all_science
from . import warp

log = get_logger("reentry")


def lock_sas_retrograde(ctx: FlightContext, settle_s: float = 4.0, retract_antennas: bool = True) -> None:
    """Lock onboard stock SAS Retrograde (survives plasmaBlackout) and retract deployable antennas."""
    log.info("Locking onboard SAS Retrograde before separation.")
    set_smart_ass(ctx, "off")
    v = ctx.vessel
    v.control.sas = True
    time.sleep(0.3)
    try:
        v.control.sas_mode = ctx.sc.SASMode.retrograde
    except Exception:
        set_smart_ass(ctx, "surface_retrograde")
    time.sleep(settle_s)

    if retract_antennas:
        for ant in ctx.vessel.parts.antennas:
            try:
                if ant.deployable and ant.deployed:
                    ant.deployed = False
            except Exception:
                pass
        for bay in ctx.vessel.parts.cargo_bays:
            try:
                if bay.open:
                    bay.open = False
            except Exception:
                pass
        time.sleep(0.5)


def _is_realchute(chute) -> bool:
    """Return True if this kRPC Parachute wraps a RealChuteModule part."""
    try:
        return any(m.name == "RealChuteModule" for m in chute.part.modules)
    except Exception:
        return False


def _deploy_altitude_m(chute, default: float = 1000.0) -> float:
    """Return full-deploy altitude (m), avoiding CheckStock() RemoteError on RealChutes."""
    if _is_realchute(chute):
        return 2600.0
    try:
        return float(chute.deploy_altitude)
    except Exception:
        return default


def _arm_parachute(chute) -> bool:
    """Arm a stock or RealChute parachute and return True if it is now armed or deployed."""
    if chute.armed or chute.deployed:
        return True
    if not _is_realchute(chute):
        chute.arm()
        return bool(chute.armed or chute.deployed)

    # RealChute with autoArm=True disables GUIArm/ActionArm; Deploy() auto-arms until safe/minDeployment.
    try:
        chute.deploy()
        time.sleep(0.2)
    except Exception as exc:
        log.warning("RealChute deploy() failed on %s: %s", chute.part.title, exc)
    if chute.armed or chute.deployed:
        return True

    for mod in chute.part.modules:
        if mod.name != "RealChuteModule":
            continue
        for act in mod.action_list:
            if act.name == "ActionDeploy":
                try:
                    act.activated = True
                except Exception as exc:
                    log.warning("RealChute ActionDeploy failed on %s: %s", chute.part.title, exc)
                if chute.armed or chute.deployed:
                    return True
        for ev in mod.event_list:
            if ev.name == "GUIDeploy" and ev.active:
                try:
                    ev.trigger()
                except Exception as exc:
                    log.warning("RealChute GUIDeploy failed on %s: %s", chute.part.title, exc)
                if chute.armed or chute.deployed:
                    return True
    return bool(chute.armed or chute.deployed)


def arm_parachutes(ctx: FlightContext, *, part_name: str | None = None) -> int:
    """Arm stock/RealChute parachutes on the active vessel (optionally filtered by `part_name`)."""
    chutes = [
        c for c in ctx.vessel.parts.parachutes
        if part_name is None or c.part.name == part_name
    ]
    armed = sum(1 for c in chutes if _arm_parachute(c))
    if chutes:
        label = f" ({part_name})" if part_name else ""
        log.info("Armed %d/%d parachute(s)%s.", armed, len(chutes), label)
    return armed


def reenter_and_land(
    ctx: FlightContext,
    collect_science: bool = True,
    arm_chutes_alt_km: float = 15.0,
) -> None:
    """Collect science, arm stock/RealChute parachutes at safe speed, and wait for touchdown/splashdown."""
    ctx.require_flight(require_mechjeb=False)

    if collect_science:
        log.info("Collecting vessel science into Return/Storage Unit.")
        collect_all_science(ctx.vessel)

    chutes_init = list(ctx.vessel.parts.parachutes)
    chutes_armed = bool(chutes_init) and all(c.armed or c.deployed for c in chutes_init)
    if chutes_armed:
        log.info("All %d parachute(s) already armed before reentry.", len(chutes_init))
    last_arm_try = 0.0
    semi_seen_at: float | None = None
    full_seen_at: float | None = None
    last_debug = 0.0
    last_info = 0.0
    srf_ref = ctx.vessel.orbit.body.reference_frame

    try:
        while True:
            v = ctx.vessel
            sit = v.situation.name
            fl_body = v.flight(srf_ref)
            fl = v.flight()
            alt_km = fl.mean_altitude / 1000.0
            radar_m = fl.surface_altitude
            spd = fl_body.speed
            vspd = fl_body.vertical_speed
            now = time.monotonic()

            if not chutes_armed and alt_km <= arm_chutes_alt_km and spd < 450.0 and (now - last_arm_try) >= 2.0:
                last_arm_try = now
                warp.stop(ctx)
                log.info("Arming parachutes at %.1f km (%.0f m/s).", alt_km, spd)
                set_smart_ass(ctx, "off")
                v.control.sas = False
                chutes_now = list(v.parts.parachutes)
                armed_n = sum(1 for chute in chutes_now if _arm_parachute(chute))
                if not chutes_now or armed_n == len(chutes_now):
                    chutes_armed = True
                else:
                    log.warning(
                        "Only %d/%d parachute(s) armed at %.1f km — will retry in 2s.",
                        armed_n,
                        len(chutes_now),
                        alt_km,
                    )

            chutes = list(v.parts.parachutes)
            any_semi = any(c.state == ctx.sc.ParachuteState.semi_deployed for c in chutes)
            any_full = any(c.state == ctx.sc.ParachuteState.deployed for c in chutes)
            max_deploy_alt = max((_deploy_altitude_m(c) for c in chutes), default=1000.0)

            if any_semi and semi_seen_at is None:
                semi_seen_at = now
                warp.stop(ctx)
                log.info("Parachutes semi-deployed at %.0f m radar (%.0f m/s).", radar_m, spd)
            elif not any_semi:
                semi_seen_at = None

            if any_full and full_seen_at is None:
                full_seen_at = now
                warp.stop(ctx)
                log.info("Parachutes fully deployed at %.0f m radar (%.0f m/s).", radar_m, spd)
            elif not any_full:
                full_seen_at = None

            eta_ground = radar_m / max(0.5, -vspd) if vspd < -0.5 else 999.0

            if sit in ("landed", "splashed"):
                warp.stop(ctx)
                play_jingle("touchdown")
                log.info("Touchdown confirmed (%s).", sit)
                break
            elif alt_km > 72.0:
                warp.hold(ctx, rails=2)
            elif alt_km > 48.0:
                warp.hold(ctx, physics=3)
            elif spd > 600.0:
                warp.hold(ctx, physics=1)
            elif (
                any_full
                and -vspd < 15.0
                and (now - (full_seen_at or now)) >= 4.0
                and eta_ground > 6.5
                and radar_m > 45.0
            ):
                warp.hold(ctx, physics=3)
            elif (
                (any_semi or (any_full and -vspd >= 15.0))
                and (now - ((semi_seen_at if any_semi else full_seen_at) or now)) >= 3.0
                and radar_m > (max_deploy_alt + 250.0)
            ):
                warp.hold(ctx, physics=2)
            else:
                warp.stop(ctx)

            if now - last_debug >= 2.0:
                states = ",".join(sorted({c.state.name for c in chutes})) if chutes else "none"
                log.debug(
                    "Reentry: Alt %6.2f km | Radar %6.0f m | Speed %6.1f m/s | Vspd %+6.1f m/s | %s | chutes=%s",
                    alt_km,
                    radar_m,
                    spd,
                    vspd,
                    sit,
                    states,
                )
                last_debug = now
            if now - last_info >= 15.0:
                log.info("Reentry: Alt %.2f km | Speed %.0f m/s | Vspd %+.1f m/s | %s", alt_km, spd, vspd, sit)
                last_info = now

            time.sleep(0.5)
    finally:
        warp.stop(ctx)
