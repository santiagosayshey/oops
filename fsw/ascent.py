"""Thin MechJeb Classic Ascent Guidance wrapper with polar-safe circularization."""

from __future__ import annotations

from dataclasses import dataclass
import math
import time

from .connection import FlightContext
from .log import countdown, get_logger, play_jingle
from .maneuver import circularize, clear_nodes, execute_next_node, set_smart_ass
from .outcomes import BurnedOut, Failed, Ok, Outcome
from .payload import deploy_solar_and_antennas
from .recorder import record_event, record_sample
from .rendezvous import find_vessel_in_soi
from .warp import stop as stop_warp

log = get_logger("ascent")


def _safe_num(obj, attr: str, default: float | None = None) -> float | None:
    """Safely read a finite numeric attribute from a kRPC object or test stub."""
    try:
        val = getattr(obj, attr, None)
    except Exception:
        return default
    if isinstance(val, (int, float)) and not isinstance(val, bool):
        fval = float(val)
        if math.isfinite(fval):
            return fval
    return default


def _safe_int(obj, attr: str, default: int | None = None) -> int | None:
    """Safely read an integer attribute from a kRPC object or test stub."""
    try:
        val = getattr(obj, attr, None)
    except Exception:
        return default
    if isinstance(val, int) and not isinstance(val, bool):
        return int(val)
    return default


@dataclass
class AscentConfig:
    alt_km: float = 100.0
    inclination: float = 0.0
    stop_stage: int = 2
    fairing_alt_km: float = 55.0
    les_alt_km: float | None = 60.0
    max_aoa: float = 5.0
    max_q: float = 20000.0
    turn_start_vel: float | None = None
    autowarp: bool = True
    deploy_panels: bool = True
    deploy_antennas: bool = True
    open_bays: bool = False
    countdown_s: int = 10
    hold_down_s: int = 2
    rendezvous_target: str | None = None
    drop_unspent_s1: bool = True


def _hold_down_countdown(vessel, seconds: int, hold_down_s: int, label: str) -> bool:
    """Run T-N countdown with short hold-down liquid ramp (~10-15 m/s) when launch clamps are present."""
    clamps = list(vessel.parts.launch_clamps)
    first_stage = vessel.control.current_stage - 1
    liquid_s1 = [
        e
        for e in vessel.parts.engines
        if e.part.stage == first_stage and e.can_shutdown and not e.active
    ]
    do_hold_down = bool(clamps and liquid_s1 and hold_down_s > 0 and seconds >= hold_down_s + 1)

    if not do_hold_down:
        countdown(seconds, label)
        return True

    log.info("%s in T-%ds (hold-down ignition at T-%ds).", label, seconds, hold_down_s)
    for t in range(seconds, hold_down_s, -1):
        log.info("T-%d", t)
        play_jingle("countdown_tick")
        time.sleep(1.0)

    # Smooth 20 Hz monotonic ramp (10% -> 100%) ending ~0.25 s before T-0 (~10-15 m/s total pad dV).
    ramp_hz = 20
    ramp_start = 0.10
    hold_check_s = 0.25
    ramp_s = max(0.4, min(1.4, hold_down_s - hold_check_s))
    pre_wait_s = max(0.0, hold_down_s - ramp_s - hold_check_s)

    if pre_wait_s > 0.05:
        log.info("T-%d — Standing by for ignition.", hold_down_s)
        play_jingle("countdown_tick")
        time.sleep(pre_wait_s)

    log.info("Main engine start (smooth ramp %.0f%% -> 100%% over %.1fs, clamps locked).", ramp_start * 100.0, ramp_s)
    play_jingle("ignition")
    vessel.control.throttle = ramp_start
    for eng in liquid_s1:
        eng.active = True

    steps = max(1, int(round(ramp_s * ramp_hz)))
    dt = ramp_s / steps
    for step in range(1, steps + 1):
        time.sleep(dt)
        vessel.control.throttle = ramp_start + (1.0 - ramp_start) * (step / steps)

    vessel.control.throttle = 1.0
    time.sleep(hold_check_s)
    thrust_kn = vessel.thrust / 1000.0
    if thrust_kn < 1.0:
        vessel.control.throttle = 0.0
        for eng in liquid_s1:
            eng.active = False
        play_jingle("abort_warn")
        log.error("PAD ABORT HOLD: main engines built %.1f kN thrust (clamps kept locked).", thrust_kn)
        return False

    log.info("T-0 — Full thrust nominal (%.0f kN), clamp release & %s.", thrust_kn, label)
    play_jingle("liftoff")
    return True


def launch_to_orbit(
    ctx: FlightContext,
    cfg: AscentConfig,
    dry_run: bool = False,
    auto_yes: bool = False,
) -> bool:
    """Configure MechJeb Classic Ascent Guidance, launch, and circularize via Maneuver Planner."""
    ctx.require_flight(require_mechjeb=True)
    vessel = ctx.vessel
    mj = ctx.mj

    body = vessel.orbit.body
    srf_frame = body.reference_frame
    atm_alt = body.atmosphere_depth if body.has_atmosphere else 0.0
    is_airless = atm_alt <= 0.0
    fairings = [f for f in vessel.parts.fairings if not f.jettisoned]
    ec, ec_max = ctx.ec()

    if vessel.situation.name == "pre_launch":
        pad_pitch = vessel.flight().pitch
        if pad_pitch < 60.0:
            raise RuntimeError(
                f"Pad control point '{vessel.parts.controlling.title}' is not upright "
                f"(pitch={pad_pitch:.1f} deg < 60 deg) — aborting before ignition."
            )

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
    settings.autowarp = cfg.autowarp and getattr(ctx, "autowarp", True)
    # Circularize via pure-prograde Maneuver Planner to avoid Classic Ascent's polar U-turn bug.
    settings.skip_circularization = True
    settings.autodeploy_solar_panels = cfg.deploy_panels
    # Never let MechJeb auto-retract deep-space antennas during an uncrewed off-Kerbin atmospheric
    # ascent (requireSignalForControl=True would drop to 0% signal and freeze throttle at 100%).
    settings.auto_deploy_antennas = cfg.deploy_antennas and (
        body.name == "Kerbin" or vessel.crew_count > 0
    )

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

    if cfg.rendezvous_target:
        target = find_vessel_in_soi(ctx, cfg.rendezvous_target, body_name=body.name)
        ctx.sc.target_vessel = target
        tc = mj.target_controller
        t_wait = time.monotonic()
        while not tc.normal_target_exists and (time.monotonic() - t_wait) < 3.0:
            time.sleep(0.1)
        if not tc.normal_target_exists:
            raise RuntimeError(f"MechJeb TargetController did not acquire launch target '{target.name}'.")
        ascent.warp_count_down = max(1, cfg.countdown_s)
        ascent.enabled = True
        ascent.launch_to_rendezvous()
        log.info(
            "Timed launch armed -> '%s' (phase angle %.1f deg).",
            target.name,
            ascent.launch_phase_angle,
        )
    else:
        if cfg.countdown_s > 0 and vessel.situation.name == "pre_launch":
            if not _hold_down_countdown(vessel, cfg.countdown_s, cfg.hold_down_s, f"Launching {vessel.name}"):
                return False
        elif cfg.countdown_s > 0 and vessel.situation.name == "landed":
            countdown(cfg.countdown_s, f"Launching {vessel.name}")
        ascent.enabled = True
        if vessel.situation.name == "pre_launch":
            vessel.control.activate_next_stage()
            log.info("Liftoff from %s.", body.name)
        elif vessel.situation.name == "landed":
            vessel.control.gear = False
            log.info("Liftoff from %s surface.", body.name)
        record_sample(ctx, "ascent", kind="rocket", force=True, srf_frame=srf_frame)
        record_event(ctx, "ascent", "Liftoff", kind="rocket", srf_frame=srf_frame)

    fairings_popped = len(fairings) == 0
    les_jettisoned = cfg.les_alt_km is None or not any(
        "LaunchEscapeSystem" in p.name for p in vessel.parts.all
    )
    liftoff_recorded = not bool(cfg.rendezvous_target)
    last_status = ""
    last_debug = 0.0
    t_awaiting: float | None = None
    last_t_minus: int | None = None
    pitch_45_logged = False
    max_q_logged = False
    peak_q_kpa = 0.0
    peak_q_alt_km = 0.0
    peak_q_mach = 0.0
    last_stage: int | None = None
    meco_logged = False

    try:
        while ascent.enabled:
            v = ctx.vessel
            fl_att = None
            try:
                fl_att = v.flight()
            except Exception:
                pass
            fl_srf = None
            try:
                fl_srf = v.flight(srf_frame)
            except Exception:
                fl_srf = fl_att

            alt_m = _safe_num(fl_srf, "mean_altitude")
            if alt_m is None:
                alt_m = _safe_num(fl_att, "mean_altitude", 0.0)
            assert alt_m is not None
            alt_km = alt_m / 1000.0
            ap_km = v.orbit.apoapsis_altitude / 1000.0
            pe_km = v.orbit.periapsis_altitude / 1000.0
            inc_deg = math.degrees(v.orbit.inclination)

            spd_ms = _safe_num(fl_srf, "speed")
            if spd_ms is None:
                spd_ms = _safe_num(fl_att, "speed")
            mach = _safe_num(fl_srf, "mach")
            if mach is None:
                mach = _safe_num(fl_att, "mach")
            q_pa = _safe_num(fl_srf, "dynamic_pressure")
            if q_pa is None:
                q_pa = _safe_num(fl_att, "dynamic_pressure")
            q_kpa = (q_pa / 1000.0) if q_pa is not None else None
            pitch = _safe_num(fl_att, "pitch")
            if pitch is None:
                pitch = _safe_num(fl_srf, "pitch")
            roll = _safe_num(fl_att, "roll")
            if roll is None:
                roll = _safe_num(fl_srf, "roll")
            heading = _safe_num(fl_att, "heading")
            if heading is None:
                heading = _safe_num(fl_srf, "heading")
            throttle = _safe_num(v.control, "throttle")
            cur_stage = _safe_int(v.control, "current_stage")
            cur_stage_log = cur_stage if cur_stage is not None else -1
            status = str(ascent.status or "")
            now = time.monotonic()

            pitch_s = f"{pitch:.1f} deg" if pitch is not None else "-"
            roll_s = f"{roll:.1f} deg" if roll is not None else "-"
            hdg_s = f"{heading:.1f} deg" if heading is not None else "-"
            spd_s = f"{spd_ms:.0f} m/s" if spd_ms is not None else "-"
            q_s = f"{q_kpa:.1f} kPa" if q_kpa is not None else "-"

            if status != last_status:
                log.info(
                    "Ascent [%s]: Alt %.1f km | Ap %.1f km | Pe %.1f km | Inc %.1f deg | "
                    "Pitch %s | Roll %s | Spd %s | q %s | Stage %d",
                    status,
                    alt_km,
                    ap_km,
                    pe_km,
                    inc_deg,
                    pitch_s,
                    roll_s,
                    spd_s,
                    q_s,
                    cur_stage_log,
                )
                last_status = status
                last_debug = now
            elif (now - last_debug) >= 2.0:
                log.debug(
                    "Alt %6.1f km | Ap %6.1f km | Pe %7.1f km | Inc %5.1f deg | "
                    "Pitch %9s | Roll %10s | Spd %9s | q %9s | Stage %d | %s",
                    alt_km,
                    ap_km,
                    pe_km,
                    inc_deg,
                    pitch_s,
                    roll_s,
                    spd_s,
                    q_s,
                    cur_stage_log,
                    status,
                )
                last_debug = now

            if cfg.rendezvous_target and status == "Awaiting liftoff":
                if ctx.sc.rails_warp_factor == 0:
                    if t_awaiting is None:
                        t_awaiting = now
                    rem = int(math.ceil(ascent.warp_count_down - (now - t_awaiting)))
                    if rem > 0 and rem != last_t_minus:
                        log.info("T-%d", rem)
                        play_jingle("ignition" if rem == 3 and ascent.warp_count_down >= 5 else "countdown_tick")
                        last_t_minus = rem
                time.sleep(0.25)
                continue
            if last_t_minus is not None and last_t_minus > 0:
                log.info("T-0 — Liftoff from %s.", body.name)
                play_jingle("liftoff")
                last_t_minus = 0

            if not liftoff_recorded:
                liftoff_recorded = True
                record_sample(ctx, "ascent", kind="rocket", force=True, srf_frame=srf_frame)
                record_event(ctx, "ascent", "Liftoff", kind="rocket", srf_frame=srf_frame)

            if not fairings_popped and alt_km >= cfg.fairing_alt_km:
                log.info("Jettisoning fairing(s) at %.1f km.", alt_km)
                for f in v.parts.fairings:
                    if not f.jettisoned:
                        f.jettison()
                play_jingle("staging_fairing")
                record_event(ctx, "ascent", "Fairing Drop", kind="rocket", srf_frame=srf_frame)
                fairings_popped = True

            if not les_jettisoned and cfg.les_alt_km is not None and alt_km >= cfg.les_alt_km:
                les_parts = [p for p in v.parts.all if "LaunchEscapeSystem" in p.name]
                if les_parts:
                    log.info("Jettisoning Launch Escape System at %.1f km (suborbital).", alt_km)
                    for les in les_parts:
                        try:
                            if les.decoupler is not None and not les.decoupler.decoupled:
                                les.decoupler.decouple()
                            if les.engine is not None and not les.engine.active:
                                les.engine.active = True
                        except Exception as exc:
                            log.warning("LES jettison failed on %s: %s", les.title, exc)
                    play_jingle("staging_fairing")
                    record_event(ctx, "ascent", "LES Drop", kind="rocket", srf_frame=srf_frame)
                les_jettisoned = True

            sit_name = str(getattr(getattr(v, "situation", None), "name", "") or "")
            if cur_stage is not None:
                if last_stage is None:
                    if liftoff_recorded and (alt_m > 50.0 or sit_name != "pre_launch"):
                        last_stage = cur_stage
                elif cur_stage < last_stage:
                    log.info(
                        "Milestone [Stage separation]: Stage %d -> %d | Alt %.1f km | Ap %.1f km | Spd %s | Pitch %s",
                        last_stage,
                        cur_stage,
                        alt_km,
                        ap_km,
                        spd_s,
                        pitch_s,
                    )
                    record_event(
                        ctx,
                        "ascent",
                        f"Stage Sep ({last_stage} -> {cur_stage})",
                        kind="rocket",
                        srf_frame=srf_frame,
                    )
                    last_stage = cur_stage
                elif cur_stage > last_stage:
                    last_stage = cur_stage

            if (
                not is_airless
                and not pitch_45_logged
                and alt_m >= 1000.0
                and pitch is not None
                and -10.0 < pitch <= 45.0
            ):
                log.info(
                    "Milestone [45 deg pitch]: Alt %.1f km | Pitch %.1f deg | Roll %s | Hdg %s | Spd %s",
                    alt_km,
                    pitch,
                    roll_s,
                    hdg_s,
                    spd_s,
                )
                record_event(ctx, "ascent", "Pitch 45 deg", kind="rocket", srf_frame=srf_frame)
                pitch_45_logged = True

            if not is_airless and not max_q_logged and q_kpa is not None:
                if q_kpa > peak_q_kpa:
                    peak_q_kpa = q_kpa
                    peak_q_alt_km = alt_km
                    peak_q_mach = mach if mach is not None else 0.0
                elif peak_q_kpa >= 5.0 and q_kpa <= peak_q_kpa * 0.90:
                    log.info(
                        "Milestone [Max-Q passed]: Peak %.1f kPa at %.1f km (Mach %.2f) | Now %.1f kPa at %.1f km",
                        peak_q_kpa,
                        peak_q_alt_km,
                        peak_q_mach,
                        q_kpa,
                        alt_km,
                    )
                    record_event(
                        ctx,
                        "ascent",
                        f"Max-Q ({peak_q_kpa:.1f} kPa @ {peak_q_alt_km:.1f} km)",
                        kind="rocket",
                        srf_frame=srf_frame,
                    )
                    max_q_logged = True

            is_coasting = "coast" in status.lower()
            if not meco_logged and is_coasting and throttle is not None and throttle <= 0.01:
                log.info(
                    "Milestone [MECO]: Alt %.1f km | Ap %.1f km | Pe %.1f km | Spd %s | Pitch %s",
                    alt_km,
                    ap_km,
                    pe_km,
                    spd_s,
                    pitch_s,
                )
                record_sample(ctx, "coast", kind="rocket", force=True, srf_frame=srf_frame)
                record_event(ctx, "coast", "MECO", kind="rocket", srf_frame=srf_frame)
                meco_logged = True

            record_sample(ctx, "coast" if meco_logged else "ascent", kind="rocket", srf_frame=srf_frame)
            time.sleep(0.5)

        if not meco_logged:
            record_sample(ctx, "coast", kind="rocket", force=True, srf_frame=srf_frame)
            record_event(ctx, "coast", "MECO", kind="rocket", srf_frame=srf_frame)
            meco_logged = True

        if not is_airless:
            min_clear_m = atm_alt + 500.0
            while ctx.vessel.flight().mean_altitude < min_clear_m:
                if ctx.vessel.orbit.apoapsis_altitude < min_clear_m:
                    log.error("Apoapsis fell below atmosphere (%s).", ctx.status_line())
                    return False
                record_sample(ctx, "coast", kind="rocket", srf_frame=srf_frame)
                time.sleep(0.5)

        if (
            not is_airless
            and cfg.drop_unspent_s1
            and cfg.stop_stage > 0
            and ctx.vessel.orbit.periapsis_altitude < atm_alt
        ):
            cur_stg = _safe_int(ctx.vessel.control, "current_stage")
            if cur_stg is not None and cur_stg > cfg.stop_stage:
                start_stg = cur_stg
                log.info(
                    "Suborbital coast above atmosphere with unspent lower stage "
                    "(stage %d > stop_stage %d, Pe %.1f km) — staging to %d before circularization.",
                    cur_stg,
                    cfg.stop_stage,
                    ctx.vessel.orbit.periapsis_altitude / 1000.0,
                    cfg.stop_stage,
                )
                stop_warp(ctx)
                ctx.vessel.control.throttle = 0.0
                time.sleep(0.5)
                max_steps = max(1, cur_stg - cfg.stop_stage)
                for _ in range(max_steps):
                    cur_stg = _safe_int(ctx.vessel.control, "current_stage")
                    if cur_stg is None or cur_stg <= cfg.stop_stage:
                        break
                    prev_stg = cur_stg
                    ctx.vessel.control.activate_next_stage()
                    time.sleep(1.0)
                    new_stg = _safe_int(ctx.vessel.control, "current_stage")
                    if new_stg is not None and new_stg >= prev_stg:
                        log.warning(
                            "Stage did not decrement during suborbital drop (remained at %d); stopping.",
                            new_stg,
                        )
                        break
                end_stg = _safe_int(ctx.vessel.control, "current_stage")
                log.info(
                    "Suborbital stage drop complete (stage %d -> %s).",
                    start_stg,
                    end_stg if end_stg is not None else "?",
                )
                record_event(
                    ctx,
                    "coast",
                    f"Suborbital Stage Drop ({start_stg} -> {end_stg if end_stg is not None else '?'})",
                    kind="rocket",
                    srf_frame=srf_frame,
                )

        if not fairings_popped:
            for f in ctx.vessel.parts.fairings:
                if not f.jettisoned:
                    f.jettison()
        if cfg.deploy_panels or cfg.deploy_antennas:
            deploy_solar_and_antennas(
                ctx,
                deploy_panels=cfg.deploy_panels,
                deploy_antennas=cfg.deploy_antennas,
                open_bays=cfg.open_bays,
            )

        safe_pe_m = atm_alt if not is_airless else min(10_000.0, cfg.alt_km * 500.0)
        if ctx.vessel.orbit.periapsis_altitude < safe_pe_m:
            log.info("Circularizing at apoapsis.")
            circularize(ctx, time_ref="apoapsis", execute=False, wait_comms=True)
            nodes = ctx.vessel.control.nodes
            if not nodes:
                raise RuntimeError("Circularization node was not created.")
            n = nodes[0]
            if n.prograde < 0.0 or n.delta_v > 2500.0:
                clear_nodes(ctx)
                raise RuntimeError(
                    f"Abnormal circularization node (dV={n.delta_v:.1f} m/s, prograde={n.prograde:.1f} m/s)."
                )
            util_stg = mj.utilities.staging
            util_stg.autostage_limit = cfg.stop_stage
            util_stg.autostage_pre_delay = 0.5
            util_stg.autostage_post_delay = 0.5
            util_stg.enabled = True
            try:
                res = execute_next_node(ctx, autowarp=cfg.autowarp, wait_comms=True)
            finally:
                util_stg.enabled = False
            if isinstance(res, (BurnedOut, Failed)):
                log.error("Circularization failed: %s", res)
                return False

        log.info("Orbit achieved -> %s", ctx.status_line())
        ok = ctx.vessel.orbit.periapsis_altitude > safe_pe_m
        if ok:
            play_jingle("orbit_burn")
            record_sample(ctx, "orbit", kind="rocket", force=True, srf_frame=srf_frame)
            record_event(ctx, "orbit", "Circularization Complete", kind="rocket", srf_frame=srf_frame)
        return ok
    except KeyboardInterrupt:
        log.warning("KeyboardInterrupt — disarming MechJeb and cutting throttle.")
        try:
            ascent.abort_timed_launch()
            ascent.enabled = False
            mj.maneuver_planner.abort_node_execution()
            ctx.vessel.control.throttle = 0.0
        except Exception:
            pass
        raise


def suborbital_hop(
    ctx: FlightContext,
    *,
    min_speed_ms: float | None = None,
    min_alt_km: float | None = None,
    min_ap_km: float | None = None,
    heading_deg: float = 90.0,
    pitch_deg: float = 85.0,
    dry_run: bool = False,
) -> Outcome:
    """Fly a suborbital burn holding MechJeb Smart A.S.S. surface attitude until target threshold(s) are met."""
    if min_speed_ms is None and min_alt_km is None and min_ap_km is None:
        raise ValueError("suborbital_hop requires at least one of min_speed_ms, min_alt_km, or min_ap_km.")

    ctx.require_flight(require_mechjeb=True)
    v = ctx.vessel
    srf_ref = v.orbit.body.reference_frame

    log.info(
        "Suborbital hop: %s | hdg=%.0f° pitch=%.0f° | targets: speed=%s alt=%s ap=%s",
        v.name,
        heading_deg,
        pitch_deg,
        f"{min_speed_ms:.0f}m/s" if min_speed_ms is not None else "-",
        f"{min_alt_km:.1f}km" if min_alt_km is not None else "-",
        f"{min_ap_km:.1f}km" if min_ap_km is not None else "-",
    )
    if dry_run:
        log.info("Dry-run complete (not launching).")
        return Ok(detail="dry-run")

    sa = ctx.mj.smart_ass
    sa.surface_heading = heading_deg
    sa.surface_pitch = pitch_deg
    sa.surface_roll = 0.0
    sa.autopilot_mode = ctx.mj.SmartASSAutopilotMode.surface
    sa.update(False)

    v.control.throttle = 1.0
    if v.situation.name == "pre_launch":
        v.control.activate_next_stage()
        log.info("Liftoff from %s.", v.orbit.body.name)
    record_sample(ctx, "ascent", kind="rocket", force=True, srf_frame=srf_ref)
    record_event(ctx, "ascent", "Liftoff", kind="rocket", srf_frame=srf_ref)

    last_info = 0.0
    try:
        while True:
            fl = v.flight(srf_ref)
            spd = fl.speed
            alt_km = fl.mean_altitude / 1000.0
            ap_km = v.orbit.apoapsis_altitude / 1000.0
            now = time.monotonic()

            record_sample(ctx, "ascent", kind="rocket", srf_frame=srf_ref)

            if now - last_info >= 4.0:
                log.info("Climb: Alt %.2f km | Ap %.1f km | Speed %.0f m/s | G %.2f", alt_km, ap_km, spd, fl.g_force)
                last_info = now

            speed_ok = min_speed_ms is None or spd >= min_speed_ms
            alt_ok = min_alt_km is None or alt_km >= min_alt_km
            ap_ok = min_ap_km is None or ap_km >= min_ap_km
            if speed_ok and alt_ok and ap_ok:
                v.control.throttle = 0.0
                record_sample(ctx, "coast", kind="rocket", force=True, srf_frame=srf_ref)
                record_event(ctx, "coast", "MECO", kind="rocket", srf_frame=srf_ref)
                log.info("Cutoff: Alt %.2f km | Ap %.1f km | Speed %.0f m/s.", alt_km, ap_km, spd)
                return Ok(detail=f"Alt {alt_km:.1f} km, Ap {ap_km:.1f} km, {spd:.0f} m/s")

            if v.available_thrust <= 0.1 and v.situation.name != "pre_launch":
                v.control.throttle = 0.0
                record_sample(ctx, "coast", kind="rocket", force=True, srf_frame=srf_ref)
                record_event(ctx, "coast", "Booster Burnout", kind="rocket", srf_frame=srf_ref)
                log.warning("Booster burned out before target (Alt %.2f km, Ap %.1f km, %.0f m/s).", alt_km, ap_km, spd)
                return BurnedOut()

            time.sleep(0.1)
    finally:
        try:
            ctx.vessel.control.throttle = 0.0
            set_smart_ass(ctx, "off")
        except Exception:
            pass
