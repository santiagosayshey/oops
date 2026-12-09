"""Safe, no-reverts atmospheric reentry and parachute landing sequence."""

from __future__ import annotations

import time

from .connection import FlightContext
from .log import get_logger
from .maneuver import change_periapsis, set_smart_ass
from .science import ScienceManager, collect_all_science
from . import warp

log = get_logger("reentry")


def reenter_and_land(
    ctx: FlightContext,
    target_pe_km: float = 40.0,
    decouple_before_entry: bool = True,
    collect_science: bool = True,
    brake_with_remaining_fuel: bool = True,
    arm_chutes_alt_km: float = 15.0,
    science_mgr: ScienceManager | None = None,
    auto_yes: bool = False,
) -> None:
    """Deorbit, collect science, brake with leftover fuel, decouple, hold SAS retrograde, and land."""
    ctx.require_flight(require_mechjeb=True)

    if collect_science:
        log.info("Collecting vessel science into Return/Storage Unit.")
        collect_all_science(ctx.vessel)

    if ctx.vessel.orbit.periapsis_altitude > (target_pe_km + 4.0) * 1000.0:
        if not ctx.confirm(f"Execute deorbit burn to Pe = {target_pe_km:.0f} km?", auto_yes=auto_yes):
            return
        change_periapsis(ctx, target_pe_km, time_ref="x_from_now", lead_time=20.0, execute=True)

    if brake_with_remaining_fuel:
        v = ctx.vessel
        ref = v.orbit.body.reference_frame
        spd = v.flight(ref).speed
        engines = list(v.parts.engines)
        eng_diag = [
            f"{e.part.title}(act={e.active},fuel={e.has_fuel},avail={e.available_thrust:.1f},stg={e.part.stage})"
            for e in engines
        ]
        log.debug("Reentry brake check: speed=%.0f m/s | engines=%s", spd, eng_diag)

        def _can_brake(eng) -> bool:
            if not eng.active:
                return False
            if eng.has_fuel:
                return True
            try:
                return eng.available_thrust > 0.0 and (
                    v.resources.amount("LiquidFuel") > 0.5 and v.resources.amount("Oxidizer") > 0.5
                )
            except Exception:
                return False

        if spd > 2350.0 and any(_can_brake(e) for e in engines):
            log.info("Entry speed %.0f m/s — braking retrograde with remaining fuel.", spd)
            set_smart_ass(ctx, "surface_retrograde")
            time.sleep(5.0)
            v.control.throttle = 1.0
            time.sleep(0.3)  # Allow physics tick for thrust spool-up before checking flameout.
            try:
                while v.flight(ref).speed > 2350.0 and v.flight().mean_altitude > 76_000.0:
                    if v.thrust <= 0.01 or not ctx.has_comms():
                        break
                    time.sleep(0.2)
            finally:
                v.control.throttle = 0.0
            log.info("Braking complete -> %.0f m/s (%s)", v.flight(ref).speed, ctx.status_line())
        elif spd > 2350.0:
            log.info("Skipping retro-brake at %.0f m/s (no active fueled engine: %s).", spd, eng_diag)

    # Lock onboard SAS Retrograde BEFORE decoupling while the service stage's
    # antenna still has signal — otherwise dropping the antenna on Kerbin's far
    # side leaves the capsule with no comms to turn SAS on!
    log.info("Locking onboard SAS Retrograde before separation (survives blackout & antenna drop).")
    set_smart_ass(ctx, "off")
    v = ctx.vessel
    v.control.sas = True
    time.sleep(0.3)
    try:
        v.control.sas_mode = ctx.sc.SASMode.retrograde
    except Exception:
        set_smart_ass(ctx, "surface_retrograde")
    time.sleep(4.0)

    # Retract deployable antennas right before separation so capsule whip antennas don't snap off in plasma.
    for ant in ctx.vessel.parts.antennas:
        try:
            if ant.deployable and ant.deployed:
                ant.deployed = False
        except Exception:
            pass
    time.sleep(0.5)

    if decouple_before_entry:
        all_decs = list(ctx.vessel.parts.decouplers)
        dec_diag = [
            f"{d.part.title}[{d.part.name}](dec={d.decoupled},staged={d.staged},stg={d.part.stage},omni={d.is_omni_decoupler})"
            for d in all_decs
        ]
        log.debug("Reentry decoupler candidates: %s", dec_diag)

        def _is_heatshield(part) -> bool:
            if "heatshield" in part.name.lower() or "shield" in part.title.lower():
                return True
            try:
                return any(m.name == "ModuleAblator" for m in part.modules)
            except Exception:
                return False

        # Exclude HeatShields (they carry a built-in ModuleDecouple with stage=-1).
        eligible = [d for d in all_decs if not d.decoupled and not _is_heatshield(d.part)]
        staged_decs = [d for d in eligible if d.part.stage >= 0]
        if staged_decs:
            top_dec = min(staged_decs, key=lambda d: d.part.stage)
        elif eligible:
            # Fallback for mid-flight detached sub-vessels whose separator/decoupler has staged=False / stage=-1.
            top_dec = eligible[0]
            log.info(
                "No staged decoupler found; falling back to unstaged %s (stage=%d, staged=%s).",
                top_dec.part.title,
                top_dec.part.stage,
                top_dec.staged,
            )
        else:
            top_dec = None
            log.warning("decouple_before_entry=True but no eligible decoupler found! (%s)", dec_diag)

        if top_dec is not None:
            if ctx.confirm(
                f"Decouple service/engine stage via {top_dec.part.title} (stage {top_dec.part.stage})?",
                auto_yes=auto_yes,
            ):
                before_parts = len(ctx.vessel.parts.all)
                top_dec.decouple()
                time.sleep(1.0)
                after_parts = len(ctx.vessel.parts.all)
                if after_parts < before_parts:
                    log.info(
                        "Decoupled service stage via %s (%d -> %d parts).",
                        top_dec.part.title,
                        before_parts,
                        after_parts,
                    )
                else:
                    log.warning(
                        "Decouple called on %s but vessel part count stayed %d (check staging/separation!).",
                        top_dec.part.title,
                        after_parts,
                    )
                # Re-assert SAS Retrograde if we still have signal after separation.
                if ctx.has_comms():
                    try:
                        ctx.vessel.control.sas = True
                        ctx.vessel.control.sas_mode = ctx.sc.SASMode.retrograde
                    except Exception:
                        pass

    chutes_armed = False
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

            if science_mgr is not None:
                science_mgr.tick(ctx, quiet_zones=True)

            if not chutes_armed and alt_km <= arm_chutes_alt_km and spd < 450.0:
                warp.stop(ctx)
                log.info("Arming parachutes at %.1f km (%.0f m/s).", alt_km, spd)
                set_smart_ass(ctx, "off")
                v.control.sas = False
                for chute in v.parts.parachutes:
                    if not chute.armed and not chute.deployed:
                        chute.arm()
                chutes_armed = True

            # Cinematic + safe warp pacing via fsw/warp.py:
            # - 1x during plasma flames, chute arming/opening shocks, and final ~6s to touchdown.
            # - Rails warp above 72 km; 3x-4x physics warp during quiet coast / chute float.
            chutes = list(v.parts.parachutes)
            any_semi = any(c.state == ctx.sc.ParachuteState.semi_deployed for c in chutes)
            any_full = any(c.state == ctx.sc.ParachuteState.deployed for c in chutes)
            max_deploy_alt = max((c.deploy_altitude for c in chutes), default=1000.0)

            if any_semi and semi_seen_at is None:
                semi_seen_at = now
                warp.stop(ctx)
                log.info("Parachutes semi-deployed at %.0f m radar (%.0f m/s).", radar_m, spd)
            if any_full and full_seen_at is None:
                full_seen_at = now
                warp.stop(ctx)
                log.info("Parachutes fully deployed at %.0f m radar (%.0f m/s).", radar_m, spd)

            eta_ground = radar_m / max(0.5, -vspd) if vspd < -0.5 else 999.0

            if sit in ("landed", "splashed"):
                warp.stop(ctx)
                log.info("Touchdown confirmed (%s).", sit)
                if science_mgr is not None:
                    science_mgr.tick(ctx, quiet_zones=False)
                break
            elif alt_km > 72.0:
                warp.hold(ctx, rails=2)  # 10x rails down to atmospheric interface
            elif alt_km > 55.0:
                warp.hold(ctx, physics=2)  # 3x physics through thin upper atmosphere
            elif spd > 600.0:
                warp.stop(ctx)  # 1x for peak plasma / Firefly show
            elif not chutes_armed:
                if alt_km <= arm_chutes_alt_km + 1.5 and spd < 520.0:
                    warp.stop(ctx)  # 1x approaching chute arming
                else:
                    warp.hold(ctx, physics=2)
            elif any_full:
                # 1x for 4s after full open shock, and 1x for final ~6s before touchdown
                if (now - (full_seen_at or now)) < 4.0 or eta_ground <= 6.5 or radar_m <= 45.0:
                    warp.stop(ctx)
                else:
                    warp.hold(ctx, physics=3)  # 4x physics during steady chute float
            elif any_semi:
                # 1x for 3s after semi-open and approaching full-deploy altitude
                if (now - (semi_seen_at or now)) < 3.0 or radar_m <= (max_deploy_alt + 250.0):
                    warp.stop(ctx)
                else:
                    warp.hold(ctx, physics=2)  # 3x physics during semi-deployed descent
            else:
                warp.stop(ctx)  # 1x while armed and waiting for chutes to pop

            if now - last_debug >= 2.0:
                log.debug("Reentry: Alt %6.2f km | Speed %6.1f m/s | %s", alt_km, spd, sit)
                last_debug = now
            if now - last_info >= 15.0:
                log.info("Reentry: Alt %.2f km | Speed %.0f m/s | %s", alt_km, spd, sit)
                last_info = now

            time.sleep(0.5)
    finally:
        warp.stop(ctx)
