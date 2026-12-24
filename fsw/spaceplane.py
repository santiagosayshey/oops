"""Thin MechJeb SSTO ascent and lifting KSC spaceplane return wrappers."""

from __future__ import annotations

import math
import time
from typing import Callable

from .aircraft import (
    AeroWarpGovernor,
    AircraftPidConfig,
    AuthoritySchedule,
    DynamicAuthorityScheduler,
    _activate_all_engines,
    _clear_aircraft_thrust_limiters,
    _set_airbrakes,
    align_approach_gate,
    autoland_runway,
    check_pilot_takeover,
    disarm_aircraft,
    takeoff_runway,
)
from .connection import FlightContext
from .geo import wrap_deg
from .log import get_logger, play_jingle
from .maneuver import circularize, clear_nodes, set_smart_ass
from .outcomes import BurnedOut, Failed, Ok, Outcome
from .recorder import clear_guidance_status, publish_guidance_status, record_event, record_sample
from .reentry import (
    SPACEPLANE_DESCENT_ANGLES,
    SPACEPLANE_GATE_ALT_KM,
    SPACEPLANE_RIDGE_LON_DEG,
    _configure_trajectories,
    _query_live_altitude_crossing,
)
from . import warp

log = get_logger("spaceplane")

_KSC_CENTER_LAT_DEG = -0.05
_KSC_CENTER_LON_DEG = -74.61
_REENTRY_AIRBRAKE_WEST_LIMIT_DEG = -8.0
_REENTRY_GUIDANCE_MAX_ALT_KM = 65.0
_REENTRY_GUIDANCE_MIN_ALT_KM = 15.0
_REENTRY_GUIDANCE_KP = 3.0
_REENTRY_GUIDANCE_MIN_AOA_DEG = 15.0
_REENTRY_GUIDANCE_MAX_AOA_DEG = 45.0
_REENTRY_GUIDANCE_NOMINAL_AOA_DEG = 25.0
_REENTRY_GUIDANCE_MAX_STEP_DEG = 1.5
_SPACE_ALT_KM = 70.5


def _has_control_link(vessel) -> bool:
    """Return True if the vessel has an active CommNet link and full control state."""
    try:
        comms = getattr(vessel, "comms", None)
        if comms is not None and not bool(getattr(comms, "can_communicate", True)):
            return False
        ctrl_state = getattr(getattr(vessel, "control", None), "state", None)
        state_name = getattr(ctrl_state, "name", None)
        if isinstance(state_name, str) and state_name != "full":
            return False
    except Exception:
        return True
    return True


def _launch_azimuth_deg(inc_deg: float, lat_deg: float = 0.0) -> float:
    """Return surface launch heading (deg) for target inclination `inc_deg` from `lat_deg`."""
    inc = float(inc_deg)
    if abs(inc) < 0.05:
        return 90.0
    cos_lat = max(1e-6, math.cos(math.radians(lat_deg)))
    ratio = max(-1.0, min(1.0, math.cos(math.radians(abs(inc))) / cos_lat))
    beta = math.degrees(math.asin(ratio))
    return (beta if inc >= 0.0 else (180.0 - beta)) % 360.0


def _multimodal_engines(vessel) -> list:
    return [eng for eng in vessel.parts.engines if getattr(eng, "has_modes", False)]


def _activate_spaceplane_engines(vessel, *, engine_part: str | None = None) -> int:
    """Activate only `engine_part` (or multimodal engines when present) so stowed payload engines stay off."""
    if engine_part is not None:
        return _activate_all_engines(vessel, part_name=engine_part)
    mm = _multimodal_engines(vessel)
    if mm:
        count = 0
        for eng in mm:
            if not eng.active:
                eng.active = True
                count += 1
        return count
    return _activate_all_engines(vessel)


def _infer_takeoff_engine_part(vessel, engine_part: str | None) -> str | None:
    """Return explicit `engine_part`, or infer uniform multimodal part name when cargo engines coexist."""
    if engine_part is not None:
        return engine_part
    mm = _multimodal_engines(vessel)
    if not mm or len(mm) == len(vessel.parts.engines):
        return None
    names = {
        name
        for eng in mm
        if isinstance((name := getattr(getattr(eng, "part", None), "name", None)), str) and name
    }
    return next(iter(names)) if len(names) == 1 else None


def _disable_auto_mode_switch(vessel) -> int:
    """Disable automatic mode switching on all multimodal engines to prevent asymmetric flameout."""
    changed = 0
    for eng in _multimodal_engines(vessel):
        if getattr(eng, "auto_mode_switch", False):
            eng.auto_mode_switch = False
            changed += 1
    return changed


def set_multimodal_engine_mode(vessel, mode: str, *, auto_switch: bool = False) -> int:
    """Synchronously set all multimodal engines to `mode` (e.g. 'AirBreathing' or 'ClosedCycle') and configure auto-switching."""
    switched = 0
    needle = mode.strip().lower()
    for eng in _multimodal_engines(vessel):
        eng.auto_mode_switch = bool(auto_switch)
        cur = str(getattr(eng, "mode", "") or "")
        if cur.strip().lower() == needle:
            continue
        modes = getattr(eng, "modes", None)
        exact_target = mode
        if isinstance(modes, dict):
            for k in modes:
                if str(k).strip().lower() == needle:
                    exact_target = str(k)
                    break
        try:
            eng.mode = exact_target
            if str(getattr(eng, "mode", "") or "").strip().lower() != needle:
                eng.toggle_mode()
        except Exception:
            eng.toggle_mode()
        switched += 1
    return switched


def _switch_multimodal_mode(vessel, target_mode: str) -> int:
    """Synchronously switch all multimodal engines to `target_mode` (e.g. 'ClosedCycle' or 'AirBreathing')."""
    return set_multimodal_engine_mode(vessel, target_mode, auto_switch=False)


def _peak_skin_temp_k(vessel) -> float:
    """Return peak part skin temperature (K) across the active vessel."""
    return max((float(getattr(p, "skin_temperature", 0.0) or 0.0) for p in vessel.parts.all), default=0.0)


def _set_smart_ass_surface(ctx: FlightContext, heading_deg: float, pitch_deg: float, roll_deg: float = 0.0) -> None:
    sa = ctx.mj.smart_ass
    sa.interface_mode = ctx.mj.SmartASSInterfaceMode.surface
    sa.surface_heading = heading_deg % 360.0
    sa.surface_pitch = float(pitch_deg)
    sa.surface_roll = float(roll_deg)
    sa.force_pitch = True
    sa.force_yaw = True
    sa.force_roll = True
    sa.autopilot_mode = ctx.mj.SmartASSAutopilotMode.surface
    sa.update(False)


def _set_smart_ass_aoa(ctx: FlightContext, aoa_deg: float, roll_deg: float = 0.0) -> None:
    sa = ctx.mj.smart_ass
    sa.interface_mode = ctx.mj.SmartASSInterfaceMode.surface
    sa.force_pitch = True
    sa.force_yaw = True
    sa.force_roll = True
    sa.surface_vel_pitch = float(aoa_deg)
    sa.surface_vel_yaw = 0.0
    sa.surface_vel_roll = float(roll_deg)
    sa.autopilot_mode = ctx.mj.SmartASSAutopilotMode.surface_prograde
    sa.update(False)


def _reentry_target_aoa(
    alt_km: float,
    entry_aoa_deg: float = SPACEPLANE_DESCENT_ANGLES[0],
    high_aoa_deg: float = SPACEPLANE_DESCENT_ANGLES[1],
    low_aoa_deg: float = SPACEPLANE_DESCENT_ANGLES[2],
    final_aoa_deg: float = SPACEPLANE_DESCENT_ANGLES[3],
) -> float:
    """Return target AoA matching Trajectories' 4 Kerbin altitude bands (>35, 17.5-35, 3.5-17.5, <3.5 km)."""
    if alt_km > 35.0:
        return float(entry_aoa_deg)
    if alt_km > 17.5:
        return float(high_aoa_deg)
    if alt_km > 3.5:
        return float(low_aoa_deg)
    return float(final_aoa_deg)


def _thermal_aoa_floor_deg(
    peak_skin_k: float,
    max_skin_temp_k: float,
    *,
    nominal_aoa_deg: float = _REENTRY_GUIDANCE_NOMINAL_AOA_DEG,
    max_aoa_deg: float = _REENTRY_GUIDANCE_MAX_AOA_DEG,
) -> float | None:
    """Return upward AoA thermal clamp (deg) when `peak_skin_k > max_skin_temp_k - 150 K`, else None."""
    thresh_k = float(max_skin_temp_k) - 150.0
    if float(peak_skin_k) <= thresh_k:
        return None
    excess_k = float(peak_skin_k) - thresh_k
    return min(float(max_aoa_deg), float(nominal_aoa_deg) + (excess_k / 150.0) * 15.0)


def _compute_guided_reentry_aoa(
    err_east_deg: float,
    *,
    nominal_aoa_deg: float = _REENTRY_GUIDANCE_NOMINAL_AOA_DEG,
    prev_aoa_deg: float | None = None,
    peak_skin_k: float = 0.0,
    max_skin_temp_k: float = 1850.0,
    kp: float = _REENTRY_GUIDANCE_KP,
    min_aoa_deg: float = _REENTRY_GUIDANCE_MIN_AOA_DEG,
    max_aoa_deg: float = _REENTRY_GUIDANCE_MAX_AOA_DEG,
    max_step_deg: float = _REENTRY_GUIDANCE_MAX_STEP_DEG,
) -> float:
    """Compute rate-limited, thermally clamped closed-loop reentry AoA from 8 km ridge longitude error."""
    desired = max(float(min_aoa_deg), min(float(max_aoa_deg), float(nominal_aoa_deg) + float(kp) * float(err_east_deg)))
    t_floor = _thermal_aoa_floor_deg(
        peak_skin_k,
        max_skin_temp_k,
        nominal_aoa_deg=nominal_aoa_deg,
        max_aoa_deg=max_aoa_deg,
    )
    if t_floor is not None:
        desired = max(desired, t_floor)
    if prev_aoa_deg is not None and max_step_deg > 0.0:
        delta = desired - float(prev_aoa_deg)
        if abs(delta) > float(max_step_deg):
            desired = float(prev_aoa_deg) + math.copysign(float(max_step_deg), delta)
    return round(max(float(min_aoa_deg), min(float(max_aoa_deg), desired)), 1)


def _pick_ksc_runway_gate(lon_deg: float, runway_end: str) -> tuple[str, str]:
    """Return `(gate_key, prefer_end)` for KSC approach ('ksc_09' if west of KSC, 'ksc_27' if east)."""
    end = runway_end.strip().lower()
    if end in ("09", "ksc_09"):
        return "ksc_09", "09"
    if end in ("27", "ksc_27"):
        return "ksc_27", "27"
    return ("ksc_09", "09") if wrap_deg(lon_deg - _KSC_CENTER_LON_DEG) <= 0.0 else ("ksc_27", "27")


def ssto_to_orbit(
    ctx: FlightContext,
    *,
    alt_km: float = 100.0,
    inc_deg: float = 0.0,
    rotate_speed_ms: float = 85.0,
    rotate_pitch_deg: float | None = None,
    pitch_up_limit: float = 15.0,
    climb_pitch_deg: float = 12.0,
    speedrun_alt_km: float = 12.0,
    speedrun_pitch_deg: float = 6.0,
    switch_min_alt_km: float = 18.0,
    switch_min_speed_ms: float = 1200.0,
    switch_max_alt_km: float = 23.5,
    rocket_pitch_deg: float = 18.0,
    max_skin_temp_k: float = 2100.0,
    pid_config: AircraftPidConfig | None = None,
    authority_schedule: AuthoritySchedule | None = None,
    engine_part: str | None = None,
    max_warp: int = 2,
    user_warp: bool = False,
    dry_run: bool = False,
    wait_fn: Callable[[str], None] | None = None,
) -> Outcome:
    """Fly an SSTO from runway to circular Kerbin orbit via MechJeb Smart A.S.S. and Maneuver Planner."""
    ctx.require_flight(require_mechjeb=True)
    ctx.wait_for_comms()

    v = ctx.vessel
    body = v.orbit.body
    srf_frame = body.reference_frame
    fl = v.flight(srf_frame)
    launch_hdg = _launch_azimuth_deg(inc_deg, fl.latitude)

    _clear_aircraft_thrust_limiters(ctx)
    _disable_auto_mode_switch(v)

    log.info(
        "SSTO ascent: %s | target %.1f km @ %.1f deg (hdg %.1f deg) | climb %.0f deg -> speedrun %.0f deg @ %.1f km -> rocket %.0f deg",
        v.name,
        alt_km,
        inc_deg,
        launch_hdg,
        climb_pitch_deg,
        speedrun_pitch_deg,
        speedrun_alt_km,
        rocket_pitch_deg,
    )
    if dry_run:
        log.info("Dry-run complete (not launching SSTO).")
        return Ok(detail="dry-run")

    takeoff_engine_part = _infer_takeoff_engine_part(v, engine_part)
    if v.situation.name in ("landed", "pre_launch") or fl.surface_altitude < 150.0:
        res = takeoff_runway(
            ctx,
            heading_deg=None if v.situation.name in ("landed", "pre_launch") else launch_hdg,
            rotate_speed_ms=rotate_speed_ms,
            rotate_pitch_deg=rotate_pitch_deg,
            climb_alt_m=1500.0,
            cruise_speed_ms=max(220.0, rotate_speed_ms * 2.5),
            climb_vs_ms=15.0,
            pitch_up_limit=pitch_up_limit,
            ground_roll_smart_ass=True,
            handoff_to_autopilot=False,
            pid_config=pid_config,
            authority_schedule=authority_schedule,
            engine_part=takeoff_engine_part,
            max_warp=max_warp,
            user_warp=user_warp,
            dry_run=False,
            wait_fn=wait_fn,
        )
        if not isinstance(res, Ok):
            return res

    v = ctx.vessel
    ctx.mj.aircraft_autopilot.enabled = False
    v.control.sas = False
    v.control.abort = False
    _clear_aircraft_thrust_limiters(ctx)
    _disable_auto_mode_switch(v)
    _activate_spaceplane_engines(v, engine_part=engine_part)
    v.control.throttle = 1.0

    ramp_start_pitch = (
        max(1.0, min(10.0, float(pitch_up_limit)))
        if rotate_pitch_deg is None
        else max(1.0, min(float(pitch_up_limit), float(rotate_pitch_deg)))
    )

    mm_init = _multimodal_engines(v)
    closed_cycle = bool(mm_init) and all(str(getattr(e, "mode", "")).strip().lower() == "closedcycle" for e in mm_init)
    meco = False
    thermal_bias = 0.0
    last_thermal_step = -999.0
    last_att_cmd: tuple | None = None
    ema_accel = 5.0
    accel_samples = 0
    peak_air_thrust = 0.0
    prev_spd: float | None = None
    prev_ut: float | None = None
    prev_t: float | None = None
    last_debug = 0.0

    auth_sched = DynamicAuthorityScheduler(authority_schedule)
    warp_gov = AeroWarpGovernor(
        max_warp=min(4, max(1, max_warp)),
        max_roll_deg=8.0,
        max_pitch_deg=35.0,
        max_vs_ms=400.0,
        min_agl_m=2000.0,
        tiered=False,
        auto_ramp=not user_warp,
        label="ssto_ascent",
    )

    try:
        while True:
            if check_pilot_takeover(ctx, expect_autopilot=False, wait_fn=wait_fn):
                warp_gov.force_drop(ctx, reason="pilot takeover")
                v = ctx.vessel
                if v.orbit.periapsis_altitude / 1000.0 >= 70.0:
                    return Ok(detail=f"{ctx.status_line()} (manual takeover)")
                v.control.sas = False
                v.control.abort = False
                _clear_aircraft_thrust_limiters(ctx)
                _disable_auto_mode_switch(v)
                last_att_cmd = None
                continue

            v = ctx.vessel
            fl = v.flight(srf_frame)
            att = v.flight()
            now = time.monotonic()
            ut_now = float(ctx.sc.ut)
            alt_km_now = fl.mean_altitude / 1000.0
            ap_km = v.orbit.apoapsis_altitude / 1000.0
            pe_km = v.orbit.periapsis_altitude / 1000.0
            spd = float(fl.speed)
            peak_skin = _peak_skin_temp_k(v)
            auth_sched.tick(v, fl, min_q_kpa=0.2, now=now)

            if prev_spd is not None and prev_ut is not None and prev_t is not None:
                dt = (ut_now - prev_ut) if (ut_now - prev_ut) > 1e-3 else (now - prev_t)
                if dt > 1e-3:
                    ema_accel = 0.35 * ((spd - prev_spd) / dt) + 0.65 * ema_accel
                    accel_samples += 1
            prev_spd, prev_ut, prev_t = spd, ut_now, now

            if peak_skin > max_skin_temp_k and (now - last_thermal_step) >= 1.5:
                thermal_bias = min(15.0, thermal_bias + 3.0)
                last_thermal_step = now
                log.warning("Skin temp %.0f K > %.0f K -> pitching up +%.0f deg.", peak_skin, max_skin_temp_k, thermal_bias)
            elif peak_skin < (max_skin_temp_k - 150.0) and thermal_bias > 0.0 and (now - last_thermal_step) >= 3.0:
                thermal_bias = max(0.0, thermal_bias - 1.0)
                last_thermal_step = now

            if not closed_cycle:
                mm = _multimodal_engines(v)
                if mm:
                    cur_thrust = sum(float(getattr(e, "available_thrust", 0.0) or 0.0) for e in mm if e.active)
                    if alt_km_now >= speedrun_alt_km:
                        peak_air_thrust = max(peak_air_thrust, cur_thrust)
                    any_flameout = alt_km_now >= speedrun_alt_km and any(e.active and e.flameout for e in mm)
                    plateau = (
                        alt_km_now >= switch_min_alt_km
                        and spd >= switch_min_speed_ms
                        and (
                            (accel_samples >= 3 and ema_accel < 0.8)
                            or (peak_air_thrust > 1.0 and cur_thrust < 0.35 * peak_air_thrust)
                        )
                    )
                    if any_flameout or alt_km_now >= switch_max_alt_km or plateau:
                        warp_gov.force_drop(ctx, reason="closed-cycle switch", now=now)
                        switched = _switch_multimodal_mode(v, "ClosedCycle")
                        closed_cycle = True
                        play_jingle("staging_fairing")
                        record_event(ctx, "ascent", "Closed-Cycle Switch", kind="aircraft", srf_frame=srf_frame)
                        log.info(
                            "Switched %d multimodal engine(s) -> ClosedCycle (Alt %.1f km, Spd %.0f m/s, accel %.2f m/s^2).",
                            switched,
                            alt_km_now,
                            spd,
                            ema_accel,
                        )

            if not meco and ap_km >= alt_km:
                meco = True
                v.control.throttle = 0.0
                warp_gov.force_drop(ctx, reason="MECO", now=now)
                record_event(ctx, "coast", "MECO", kind="aircraft", srf_frame=srf_frame)
                log.info("SSTO MECO: Alt %.1f km | Ap %.1f km | Pe %.1f km.", alt_km_now, ap_km, pe_km)

            if meco:
                if alt_km_now >= _SPACE_ALT_KM and ap_km >= _SPACE_ALT_KM:
                    v.control.throttle = 0.0
                    break
                if ap_km < alt_km - 0.5:
                    v.control.throttle = 1.0 if (alt_km - ap_km) > 2.0 else 0.4
                elif ap_km >= alt_km + 0.3:
                    v.control.throttle = 0.0
                att_cmd: tuple = ("prograde",) if alt_km_now >= 50.0 else ("aoa", 0.0)
            elif not closed_cycle:
                if alt_km_now < 1.5 and ramp_start_pitch < climb_pitch_deg:
                    frac = max(0.0, min(1.0, (alt_km_now - 0.2) / 1.3))
                    base_pitch = round(ramp_start_pitch + (climb_pitch_deg - ramp_start_pitch) * frac)
                elif alt_km_now < speedrun_alt_km:
                    base_pitch = climb_pitch_deg
                else:
                    base_pitch = speedrun_pitch_deg
                att_cmd = ("surf", launch_hdg, round(base_pitch + thermal_bias, 1))
                v.control.throttle = 1.0
            else:
                if alt_km_now < 36.0:
                    att_cmd = ("surf", launch_hdg, round(rocket_pitch_deg + thermal_bias, 1))
                elif alt_km_now < 50.0:
                    att_cmd = ("aoa", round(thermal_bias, 1))
                else:
                    att_cmd = ("prograde",)
                v.control.throttle = 1.0

            if att_cmd != last_att_cmd:
                if att_cmd[0] == "surf":
                    _set_smart_ass_surface(ctx, att_cmd[1], att_cmd[2], 0.0)
                elif att_cmd[0] == "aoa":
                    _set_smart_ass_aoa(ctx, att_cmd[1], 0.0)
                else:
                    set_smart_ass(ctx, "prograde")
                last_att_cmd = att_cmd

            if closed_cycle and v.available_thrust <= 0.1 and (not meco or (ap_km < _SPACE_ALT_KM and fl.vertical_speed <= 0.0)):
                disarm_aircraft(ctx, cut_throttle=True)
                return BurnedOut(detail=f"SSTO propellant depleted (Alt {alt_km_now:.1f} km, Ap {ap_km:.1f} km).")

            record_sample(ctx, "coast" if meco else "ascent", kind="aircraft", srf_frame=srf_frame)

            allow_ascent_warp = (alt_km_now >= 4.0 and peak_skin < max_skin_temp_k - 150.0) and (
                (not closed_cycle and alt_km_now < switch_min_alt_km - 1.0)
                or (meco and alt_km_now >= 45.0 and v.control.throttle == 0.0)
            )
            if peak_skin >= max_skin_temp_k - 150.0:
                ascent_lock = "Thermal guard"
            elif alt_km_now < 4.0:
                ascent_lock = "Low climb"
            elif not closed_cycle:
                ascent_lock = "Mode switch window"
            elif not meco:
                ascent_lock = "Rocket climb"
            else:
                ascent_lock = "Coast trim"
            warp_gov.update(
                ctx,
                roll_deg=att.roll,
                pitch_deg=att.pitch,
                vs_ms=fl.vertical_speed,
                agl_m=fl.surface_altitude,
                allow_warp=allow_ascent_warp,
                phase_lock_reason=ascent_lock,
                now=now,
            )
            g_phase = (
                "SSTO Coast to Space"
                if meco
                else (
                    "SSTO Rocket Climb"
                    if closed_cycle
                    else ("SSTO Speedrun" if alt_km_now >= speedrun_alt_km else "SSTO Jet Climb")
                )
            )
            publish_guidance_status(
                g_phase,
                warp_ok=warp_gov.warp_ok,
                warp_reason=warp_gov.warp_reason,
                max_warp=warp_gov.max_warp,
            )

            if (now - last_debug) >= 2.0:
                log.debug(
                    "SSTO: Alt %.1f km | Ap %.1f km | Spd %.0f m/s | Accel %+.2f | Skin %.0f K | CC=%s | Thr %.0f%%",
                    alt_km_now,
                    ap_km,
                    spd,
                    ema_accel,
                    peak_skin,
                    closed_cycle,
                    v.control.throttle * 100.0,
                )
                last_debug = now

            time.sleep(0.15)

        warp.stop(ctx)
        v.control.throttle = 0.0
        if not v.control.rcs:
            v.control.rcs = True
            log.info("Crossed %.1f km into space — orbital RCS enabled.", _SPACE_ALT_KM)
        if v.orbit.periapsis_altitude / 1000.0 < 70.0:
            publish_guidance_status("SSTO Circularize", warp_ok=False, warp_reason="Orbital burn", max_warp=1)
            log.info("SSTO in space (Alt %.1f km, Ap %.1f km) — circularizing at apoapsis.", alt_km_now, ap_km)
            res = circularize(ctx, time_ref="apoapsis", execute=True, wait_comms=True)
            clear_nodes(ctx)
            if not isinstance(res, Ok):
                return res

        clear_guidance_status()
        play_jingle("orbit_burn")
        record_sample(ctx, "orbit", kind="aircraft", force=True, srf_frame=srf_frame)
        record_event(ctx, "orbit", "SSTO Orbit Achieved", kind="aircraft", srf_frame=srf_frame)
        log.info("SSTO orbit achieved -> %s", ctx.status_line())
        return Ok(detail=ctx.status_line())
    except KeyboardInterrupt:
        log.warning("KeyboardInterrupt — disarming SSTO ascent.")
        disarm_aircraft(ctx, cut_throttle=True)
        raise
    finally:
        warp.stop(ctx)


def land_spaceplane_at_ksc(
    ctx: FlightContext,
    *,
    entry_alt_km: float = 72.0,
    entry_aoa_deg: float = SPACEPLANE_DESCENT_ANGLES[0],
    high_aoa_deg: float = SPACEPLANE_DESCENT_ANGLES[1],
    low_aoa_deg: float = SPACEPLANE_DESCENT_ANGLES[2],
    final_aoa_deg: float = SPACEPLANE_DESCENT_ANGLES[3],
    target_lon_deg: float = SPACEPLANE_RIDGE_LON_DEG,
    target_alt_km: float = SPACEPLANE_GATE_ALT_KM,
    max_skin_temp_k: float = 1850.0,
    airbrake_max_mach: float = 1.8,
    airbrake_max_skin_k: float = 900.0,
    jet_switch_alt_km: float = 10.0,
    jet_switch_speed_ms: float = 300.0,
    glideslope_deg: float = 3.0,
    approach_speed_ms: float = 75.0,
    touchdown_speed_ms: float = 64.0,
    runway_end: str = "auto",
    pid_config: AircraftPidConfig | None = None,
    authority_schedule: AuthoritySchedule | None = None,
    pitch_up_limit: float | None = 12.0,
    pitch_down_limit: float | None = 8.0,
    roll_limit: float | None = 20.0,
    approach_roll_limit: float | None = None,
    reverse_thrust: bool = False,
    progressive_brakes: tuple[float, float] | None = None,
    drag_chute_parts: tuple[str, ...] | None = None,
    engine_part: str | None = None,
    max_warp: int = 4,
    user_warp: bool = False,
    dry_run: bool = False,
    wait_fn: Callable[[str], None] | None = None,
) -> Outcome:
    """Fly lifting spaceplane atmospheric reentry, live Trajectories 8 km ridge guidance, AirBreathing recovery, and KSC autoland."""
    ctx.require_flight(require_mechjeb=True)
    ctx.wait_for_comms()

    v = ctx.vessel
    body = v.orbit.body
    srf_frame = body.reference_frame
    fl = v.flight(srf_frame)
    alt_km_now = fl.mean_altitude / 1000.0

    log.info(
        "Spaceplane KSC return: %s | Alt %.1f km | AoA %.0f/%.0f/%.0f/%.0f deg | Ridge %.1f km @ %+.1f deg | Airbrakes < M%.1f & %.0f K | End=%s",
        v.name,
        alt_km_now,
        entry_aoa_deg,
        high_aoa_deg,
        low_aoa_deg,
        final_aoa_deg,
        target_alt_km,
        target_lon_deg,
        airbrake_max_mach,
        airbrake_max_skin_k,
        runway_end,
    )
    if dry_run:
        log.info("Dry-run complete (not reentering spaceplane).")
        return Ok(detail="dry-run")

    if alt_km_now > entry_alt_km:
        pe_km = v.orbit.periapsis_altitude / 1000.0
        if pe_km >= entry_alt_km:
            return Failed(reason=f"Spaceplane Pe {pe_km:.1f} km >= entry_alt_km {entry_alt_km:.1f} km — deorbit first.")
        warp.warp_to_altitude(ctx, entry_alt_km, falling=True, lead_s=10.0)

    v = ctx.vessel
    disarm_aircraft(ctx, cut_throttle=True)
    _clear_aircraft_thrust_limiters(ctx)
    _disable_auto_mode_switch(v)
    v.control.sas = False
    v.control.abort = False
    v.control.brakes = False
    v.control.gear = False

    tr = getattr(getattr(ctx, "conn", None), "trajectories", None)
    use_traj = bool(tr is not None and getattr(tr, "available", False) is True)
    if use_traj:
        _configure_trajectories(
            tr,
            body,
            _KSC_CENTER_LAT_DEG,
            target_lon_deg,
            srf_frame,
            angles=(entry_aoa_deg, high_aoa_deg, low_aoa_deg, final_aoa_deg),
        )

    in_blackout_sas = False
    last_aoa: float | None = None
    last_logged_aoa: float | None = None
    brakes_on = False
    last_debug = 0.0

    auth_sched = DynamicAuthorityScheduler(authority_schedule)
    warp_gov = AeroWarpGovernor(
        max_warp=min(4, max(1, max_warp)),
        max_roll_deg=12.0,
        max_pitch_deg=45.0,
        max_vs_ms=500.0,
        min_agl_m=3000.0,
        tiered=False,
        auto_ramp=not user_warp,
        label="spaceplane_reentry",
    )

    try:
        while True:
            v = ctx.vessel
            if not in_blackout_sas:
                if check_pilot_takeover(ctx, expect_autopilot=False, wait_fn=wait_fn):
                    warp_gov.force_drop(ctx, reason="pilot takeover")
                    v = ctx.vessel
                    sit = v.situation.name
                    if sit == "landed":
                        return Ok(detail="Landed during manual takeover")
                    if sit == "splashed":
                        return Failed(reason="Spaceplane splashed down during manual takeover.")
                    v.control.sas = False
                    v.control.abort = False
                    last_aoa = None
                    last_logged_aoa = None
                    continue
            elif v.control.abort:
                if check_pilot_takeover(ctx, expect_autopilot=False, wait_fn=wait_fn):
                    in_blackout_sas = False
                    last_aoa = None
                    last_logged_aoa = None
                    continue

            fl = v.flight(srf_frame)
            att = v.flight()
            sit = v.situation.name
            now = time.monotonic()
            alt_km_now = fl.mean_altitude / 1000.0
            spd = float(fl.speed)
            mach = float(fl.mach)
            peak_skin = _peak_skin_temp_k(v)
            if sit == "flying":
                auth_sched.tick(v, fl, min_q_kpa=0.2, now=now)

            if sit == "landed":
                disarm_aircraft(ctx, cut_throttle=True)
                return Ok(detail=f"Landed on surface (lat={fl.latitude:+.3f}, lon={fl.longitude:+.3f})")
            if sit == "splashed":
                disarm_aircraft(ctx, cut_throttle=True)
                return Failed(reason="Spaceplane splashed down before KSC approach.")

            if alt_km_now < 70.0 and v.control.rcs:
                v.control.rcs = False
                log.info("Atmospheric entry (Alt %.1f km < 70.0 km) — RCS disabled.", alt_km_now)

            if (alt_km_now <= jet_switch_alt_km and spd <= jet_switch_speed_ms) or (
                alt_km_now <= 14.0 and spd <= 240.0
            ):
                break

            nom_aoa = _reentry_target_aoa(alt_km_now, entry_aoa_deg, high_aoa_deg, low_aoa_deg, final_aoa_deg)
            in_guidance_band = _REENTRY_GUIDANCE_MIN_ALT_KM <= alt_km_now <= _REENTRY_GUIDANCE_MAX_ALT_KM
            in_traj_band = float(jet_switch_alt_km) <= alt_km_now <= _REENTRY_GUIDANCE_MAX_ALT_KM
            pred_err_east: float | None = None
            if use_traj and in_traj_band and not in_blackout_sas:
                cross = _query_live_altitude_crossing(tr, body, srf_frame, target_alt_km=target_alt_km)
                if cross is not None:
                    pred_err_east = wrap_deg(cross[1] - target_lon_deg)

            if in_guidance_band and pred_err_east is not None:
                target_aoa = _compute_guided_reentry_aoa(
                    pred_err_east,
                    nominal_aoa_deg=float(high_aoa_deg),
                    prev_aoa_deg=last_aoa if last_aoa is not None else nom_aoa,
                    peak_skin_k=peak_skin,
                    max_skin_temp_k=max_skin_temp_k,
                )
            else:
                target_aoa = nom_aoa
                if in_guidance_band:
                    t_floor = _thermal_aoa_floor_deg(peak_skin, max_skin_temp_k, nominal_aoa_deg=float(high_aoa_deg))
                    if t_floor is not None:
                        target_aoa = round(max(target_aoa, t_floor), 1)
                elif alt_km_now < _REENTRY_GUIDANCE_MIN_ALT_KM and spd < 280.0:
                    # Taper AoA below 15 km / 280 m/s so empty spaceplanes descend instead of floating level.
                    aoa_cap = 0.0 if spd <= 220.0 else 5.0 * (spd - 220.0) / 60.0
                    target_aoa = round(min(target_aoa, aoa_cap), 1)
            has_link = _has_control_link(v)

            if (
                v.crew_count == 0
                and not in_blackout_sas
                and not has_link
                and 25.0 <= alt_km_now <= 56.0
                and spd > 1300.0
            ):
                warp_gov.force_drop(ctx, reason="plasma blackout SAS handoff", now=now)
                set_smart_ass(ctx, "off")
                v.control.sas = True
                try:
                    v.control.sas_mode = ctx.sc.SASMode.stability_assist
                except Exception:
                    pass
                in_blackout_sas = True
                last_aoa = None
                last_logged_aoa = None
                record_event(ctx, "reentry", "Blackout SAS Hold", kind="aircraft", srf_frame=srf_frame)
                log.info(
                    "Uncrewed plasma blackout guard (Alt %.1f km, %.0f m/s, CommNet lost) — holding stock SAS stability_assist.",
                    alt_km_now,
                    spd,
                )
            elif in_blackout_sas and (has_link or alt_km_now < 25.0 or spd < 1200.0):
                v.control.sas = False
                in_blackout_sas = False
                last_aoa = None
                last_logged_aoa = None
                record_event(ctx, "reentry", "Smart A.S.S. Resumed", kind="aircraft", srf_frame=srf_frame)
                log.info("Plasma blackout cleared (Alt %.1f km, %.0f m/s) — resuming Smart A.S.S. AoA.", alt_km_now, spd)

            if not in_blackout_sas and (last_aoa is None or abs(target_aoa - last_aoa) >= 0.2):
                _set_smart_ass_aoa(ctx, target_aoa, 0.0)
                last_aoa = target_aoa
                if last_logged_aoa is None or abs(target_aoa - last_logged_aoa) >= 2.0 or pred_err_east is None:
                    err_txt = f", 8 km err {pred_err_east:+.2f} deg" if pred_err_east is not None else ""
                    log.info(
                        "Reentry AoA -> %.1f deg (Alt %.1f km, M%.2f, %.0f m/s%s).",
                        target_aoa,
                        alt_km_now,
                        mach,
                        spd,
                        err_txt,
                    )
                    last_logged_aoa = target_aoa

            lon_diff = wrap_deg(fl.longitude - _KSC_CENTER_LON_DEG)
            safe_brakes = (mach < airbrake_max_mach) and (peak_skin < airbrake_max_skin_k) and (spd > 220.0)
            if pred_err_east is not None:
                if brakes_on:
                    want_brakes = (alt_km_now <= 35.0) and safe_brakes and (pred_err_east > 0.0)
                else:
                    want_brakes = (alt_km_now <= 35.0) and safe_brakes and (pred_err_east > 0.5)
            else:
                in_brake_zone = _REENTRY_AIRBRAKE_WEST_LIMIT_DEG <= lon_diff <= 180.0
                want_brakes = (alt_km_now <= 35.0) and safe_brakes and in_brake_zone
            if want_brakes != brakes_on:
                v.control.brakes = want_brakes
                brakes_on = want_brakes
                log.info(
                    "Airbrakes %s (Alt %.1f km, M%.2f, Skin %.0f K, dLon %+.1f deg%s).",
                    "DEPLOYED" if brakes_on else "RETRACTED",
                    alt_km_now,
                    mach,
                    peak_skin,
                    lon_diff,
                    f", 8 km err {pred_err_east:+.2f} deg" if pred_err_east is not None else "",
                )

            record_sample(ctx, "reentry", kind="aircraft", srf_frame=srf_frame)

            if in_blackout_sas:
                reentry_allow = False
                reentry_cap = 1
                reentry_lock = "Plasma blackout"
            elif peak_skin >= 1750.0:
                reentry_allow = False
                reentry_cap = 1
                reentry_lock = "Peak heating (>=1750 K)"
            elif alt_km_now <= (jet_switch_alt_km + 0.5):
                reentry_allow = False
                reentry_cap = 1
                reentry_lock = "Jet handoff"
            elif peak_skin >= 1500.0:
                reentry_allow = True
                reentry_cap = 2
                reentry_lock = "Moderate heating"
            else:
                reentry_allow = True
                reentry_cap = 4
                reentry_lock = ""
            warp_gov.update(
                ctx,
                roll_deg=att.roll,
                pitch_deg=att.pitch,
                vs_ms=fl.vertical_speed,
                agl_m=fl.surface_altitude,
                allow_warp=reentry_allow,
                max_warp_cap=reentry_cap,
                phase_lock_reason=reentry_lock or "Reentry lock",
                now=now,
            )
            publish_guidance_status(
                "Reentry (Blackout SAS)" if in_blackout_sas else f"Spaceplane Reentry (AoA {target_aoa:.0f}°)",
                warp_ok=warp_gov.warp_ok,
                warp_reason=warp_gov.warp_reason,
                max_warp=warp_gov.max_warp,
            )

            if (now - last_debug) >= 2.0:
                log.debug(
                    "Reentry: Alt %.1f km | Spd %.0f m/s (M%.2f) | AoA %.0f deg | Skin %.0f K | Brakes=%s | SAS=%s",
                    alt_km_now,
                    spd,
                    mach,
                    target_aoa,
                    peak_skin,
                    brakes_on,
                    in_blackout_sas,
                )
                last_debug = now

            time.sleep(0.15)

        warp.stop(ctx)
        v = ctx.vessel
        v.control.brakes = False
        _set_airbrakes(v, False)
        brakes_on = False
        if in_blackout_sas:
            v.control.sas = False

        if v.resources.amount("LiquidFuel") > 1.0:
            switched = _switch_multimodal_mode(v, "AirBreathing")
            _activate_spaceplane_engines(v, engine_part=engine_part)
            record_event(ctx, "approach", "AirBreathing Switch", kind="aircraft", srf_frame=srf_frame)
            log.info("Subsonic jet recovery: switched %d multimodal engine(s) -> AirBreathing.", switched)

        fl = v.flight(srf_frame)
        gate_key, prefer_end = _pick_ksc_runway_gate(fl.longitude, runway_end)
        log.info(
            "Handing off to KSC approach gate '%s' (lon=%+.2f deg, Alt %.0f m, Spd %.0f m/s).",
            gate_key,
            fl.longitude,
            fl.mean_altitude,
            fl.speed,
        )
        pattern_roll_limit = (
            float(approach_roll_limit)
            if approach_roll_limit is not None
            else (float(roll_limit) if roll_limit is not None and roll_limit >= 20.0 else 25.0)
        )
        gate_res = align_approach_gate(
            ctx,
            gate_key,
            transit_alt_m=1800.0,
            transit_speed_ms=max(160.0, approach_speed_ms * 2.0),
            roll_limit=pattern_roll_limit,
            pid_config=pid_config,
            authority_schedule=authority_schedule,
            max_warp=max_warp,
            user_warp=user_warp,
            dry_run=False,
            wait_fn=wait_fn,
        )
        if not isinstance(gate_res, Ok):
            return gate_res

        return autoland_runway(
            ctx,
            "KSC",
            prefer_end=prefer_end,
            glideslope_deg=glideslope_deg,
            approach_speed_ms=approach_speed_ms,
            touchdown_speed_ms=touchdown_speed_ms,
            reverse_thrust=reverse_thrust,
            pid_config=pid_config,
            authority_schedule=authority_schedule,
            pitch_up_limit=pitch_up_limit,
            pitch_down_limit=pitch_down_limit,
            roll_limit=roll_limit,
            approach_roll_limit=approach_roll_limit,
            progressive_brakes=progressive_brakes,
            drag_chute_parts=drag_chute_parts,
            max_warp=max_warp,
            user_warp=user_warp,
            dry_run=False,
            wait_fn=wait_fn,
        )
    except KeyboardInterrupt:
        log.warning("KeyboardInterrupt — disarming spaceplane return.")
        disarm_aircraft(ctx, cut_throttle=True)
        raise
    finally:
        if brakes_on:
            try:
                ctx.vessel.control.brakes = False
            except Exception:
                pass
        try:
            _set_airbrakes(ctx.vessel, False)
        except Exception:
            pass
        if use_traj:
            try:
                tr.always_update = False
            except Exception:
                pass
        warp.stop(ctx)
