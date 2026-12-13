"""Thin MechJeb Aircraft Autopilot & Approach/Autoland wrappers with instant T/SAS pilot takeover."""

from __future__ import annotations

from dataclasses import dataclass
import math
import time
from typing import Callable

from .connection import FlightContext
from .log import beep, get_logger, play_jingle
from .outcomes import BurnedOut, Failed, Ok, Outcome, Tipped

log = get_logger("aircraft")


@dataclass(frozen=True)
class RunwayGate:
    """Initial Approach Fix (IAF) standoff box aligned with a runway centerline."""

    name: str
    lat_deg: float
    lon_deg: float
    alt_m: float
    speed_ms: float
    heading_deg: float
    runway_query: str
    prefer_end: str


RUNWAY_GATES: dict[str, RunwayGate] = {
    "island_09": RunwayGate(
        name="island_09",
        lat_deg=-1.5180,
        lon_deg=-73.3000,
        alt_m=650.0,
        speed_ms=110.0,
        heading_deg=90.0,
        runway_query="island",
        prefer_end="09",
    ),
    # Note: stock MechJeb2 LandingSites.cfg has a known duplicate-coordinates bug on Island Runway 27
    # (start/end coordinates point to 09); prefer "island_09" unless LandingSites.cfg is patched.
    "island_27": RunwayGate(
        name="island_27",
        lat_deg=-1.5180,
        lon_deg=-70.9480,
        alt_m=800.0,
        speed_ms=110.0,
        heading_deg=270.0,
        runway_query="island",
        prefer_end="27",
    ),
    "ksc_27": RunwayGate(
        name="ksc_27",
        lat_deg=-0.0486,
        lon_deg=-73.3440,
        alt_m=900.0,
        speed_ms=110.0,
        heading_deg=270.0,
        runway_query="ksc",
        prefer_end="27",
    ),
    "ksc_09": RunwayGate(
        name="ksc_09",
        lat_deg=-0.0486,
        lon_deg=-75.8700,
        alt_m=900.0,
        speed_ms=110.0,
        heading_deg=90.0,
        runway_query="ksc",
        prefer_end="09",
    ),
}


def _heading_error_deg(current_deg: float, target_deg: float) -> float:
    """Return signed shortest heading error `(target - current)` in `[-180, 180)`."""
    return ((target_deg - current_deg + 180.0) % 360.0) - 180.0


def _great_circle_nav(
    lat1_deg: float,
    lon1_deg: float,
    lat2_deg: float,
    lon2_deg: float,
    radius_m: float,
) -> tuple[float, float]:
    """Return `(distance_m, initial_bearing_deg)` along a great circle on a sphere of `radius_m`."""
    phi1 = math.radians(lat1_deg)
    phi2 = math.radians(lat2_deg)
    dphi = math.radians(lat2_deg - lat1_deg)
    dlam = math.radians(lon2_deg - lon1_deg)

    sin_dphi = math.sin(dphi * 0.5)
    sin_dlam = math.sin(dlam * 0.5)
    a = sin_dphi * sin_dphi + math.cos(phi1) * math.cos(phi2) * sin_dlam * sin_dlam
    c = 2.0 * math.atan2(math.sqrt(max(0.0, a)), math.sqrt(max(0.0, 1.0 - a)))
    dist_m = radius_m * c

    y = math.sin(dlam) * math.cos(phi2)
    x = math.cos(phi1) * math.sin(phi2) - math.sin(phi1) * math.cos(phi2) * math.cos(dlam)
    bearing_deg = (math.degrees(math.atan2(y, x)) + 360.0) % 360.0
    return dist_m, bearing_deg


def disarm_aircraft(ctx: FlightContext, *, cut_throttle: bool = False) -> None:
    """Release MechJeb Aircraft Approach and Aircraft Autopilot without modifying SAS."""
    for action in (
        lambda: ctx.mj.aircraft_approach.abort(),
        lambda: setattr(ctx.mj.aircraft_autopilot, "enabled", False),
    ):
        try:
            action()
        except Exception:
            pass
    if cut_throttle:
        try:
            ctx.vessel.control.throttle = 0.0
        except Exception:
            pass


def check_pilot_takeover(
    ctx: FlightContext,
    *,
    expect_autopilot: bool = False,
    expect_approach: bool = False,
    wait_fn: Callable[[str], None] | None = None,
) -> bool:
    """Detect in-game manual takeover (T/SAS, Backspace/Abort, or MechJeb UI disable) and release autopilots immediately.

    Leaves SAS and throttle untouched so manual flight starts smoothly in the pilot's hands.
    Returns True if a takeover occurred and the operator subsequently pressed ENTER to resume.
    """
    v = ctx.vessel
    ctrl = v.control
    reason: str | None = None

    if ctrl.sas:
        reason = "T/SAS"
    elif ctrl.abort:
        reason = "Backspace/Abort"
    elif expect_autopilot and not ctx.mj.aircraft_autopilot.enabled:
        reason = "Aircraft Autopilot disabled in MechJeb UI"
    elif (
        expect_approach
        and v.situation.name not in ("landed", "splashed")
        and not ctx.mj.aircraft_approach.enabled
    ):
        reason = "Aircraft Approach disabled in MechJeb UI"

    if reason is None:
        return False

    disarm_aircraft(ctx, cut_throttle=False)
    log.warning("Pilot takeover detected (%s) — autopilots released; controls & throttle remain yours.", reason)
    log.debug("%s", ctx.diagnostic_line("TAKEOVER"))

    prompt = (
        f"Pilot takeover detected ({reason}). Set throttle and fly manually; "
        "press ENTER when ready to resume mission (or Ctrl+C to end)..."
    )
    if wait_fn is not None:
        wait_fn(prompt)
    else:
        beep(1, tone="alert")
        log.info("PLAYER ACTION REQUIRED: %s", prompt)
        input("Press ENTER when ready to continue... ")
    return True


def _configure_autopilot(
    ctx: FlightContext,
    *,
    heading_deg: float,
    speed_ms: float,
    alt_m: float | None,
    vert_speed_ms: float,
    pitch_up_limit: float = 15.0,
    pitch_down_limit: float = 10.0,
    roll_limit: float = 25.0,
    bank_angle: float | None = None,
) -> None:
    ap = ctx.mj.aircraft_autopilot
    ap.heading_target = heading_deg % 360.0
    ap.heading_hold_enabled = True
    ap.speed_target = speed_ms
    ap.speed_hold_enabled = True
    ap.vert_speed_target = vert_speed_ms
    if alt_m is not None:
        ap.altitude_target = alt_m
        ap.altitude_hold_enabled = True
    else:
        ap.altitude_hold_enabled = False
    # MechJeb2 Drive() gates pitch output on VertSpeedHoldEnabled even under AltitudeHold,
    # and gates roll output on RollHoldEnabled under HeadingHold; kRPC writes raw fields directly.
    ap.vert_speed_hold_enabled = True
    ap.roll_target = 0.0
    ap.roll_hold_enabled = True
    ap.pitch_up_limit = pitch_up_limit
    ap.pitch_down_limit = pitch_down_limit
    ap.roll_limit = roll_limit
    ap.bank_angle = min(roll_limit, 25.0) if bank_angle is None else bank_angle
    ap.enabled = True
    # Allow one physics tick for kRPC Control/MechJeb getters to refresh before takeover polling.
    time.sleep(0.1)


def _activate_all_engines(vessel) -> int:
    count = 0
    for eng in vessel.parts.engines:
        if not eng.active:
            eng.active = True
            count += 1
    return count


def takeoff_runway(
    ctx: FlightContext,
    *,
    heading_deg: float | None = None,
    rotate_speed_ms: float = 48.0,
    climb_alt_m: float = 1800.0,
    cruise_speed_ms: float = 150.0,
    climb_vs_ms: float = 12.0,
    gear_retract_alt_m: float = 45.0,
    pitch_up_limit: float = 15.0,
    pitch_down_limit: float = 10.0,
    roll_limit: float = 25.0,
    dry_run: bool = False,
    wait_fn: Callable[[str], None] | None = None,
) -> Outcome:
    """Take off from a runway and climb via MechJeb Aircraft Autopilot with instant T/SAS takeover."""
    ctx.require_flight(require_mechjeb=True)
    ctx.wait_for_comms()

    v = ctx.vessel
    srf_frame = v.orbit.body.reference_frame
    fl = v.flight(srf_frame)

    if abs(fl.roll) > 45.0 or fl.pitch < -30.0:
        return Tipped(
            pitch_deg=fl.pitch,
            detail=f"Aircraft not upright on runway (pitch={fl.pitch:.1f} deg, roll={fl.roll:.1f} deg).",
        )

    target_hdg = (float(fl.heading) if heading_deg is None else float(heading_deg)) % 360.0
    log.info(
        "Runway takeoff: %s | hdg=%.1f deg | Vrot=%.0f m/s | climb=%.0f m @ %.0f m/s (+%.0f m/s VS)",
        v.name,
        target_hdg,
        rotate_speed_ms,
        climb_alt_m,
        cruise_speed_ms,
        climb_vs_ms,
    )
    log.info("Instant takeover: tap T (SAS) in KSP at any time to immediately release autopilot.")

    if dry_run:
        log.info("Dry-run complete (not taking off).")
        return Ok(detail="dry-run")

    # Guard against off-centerline starts when an explicit runway heading is requested.
    if heading_deg is not None:
        while ctx.vessel.situation.name in ("landed", "pre_launch"):
            fl = ctx.vessel.flight(srf_frame)
            hdg_err = abs(_heading_error_deg(fl.heading, target_hdg))
            if hdg_err <= 12.0:
                break
            prompt = (
                f"Nose heading {fl.heading:.1f} deg differs from runway centerline {target_hdg:.1f} deg "
                f"by {hdg_err:.1f} deg (> 12 deg). Straighten onto centerline and press ENTER to roll..."
            )
            log.warning("%s", prompt)
            if wait_fn is not None:
                wait_fn(prompt)
            else:
                beep(1, tone="alert")
                input("Press ENTER when straightened... ")

    v = ctx.vessel
    fl = v.flight(srf_frame)

    disarm_aircraft(ctx, cut_throttle=False)
    v.control.thrust_reversers = False
    # Give Wheesley thrust-reverser door time to stow cleanly before spooling takeoff thrust.
    time.sleep(0.25)
    v.control.brakes = False
    v.control.sas = False
    v.control.abort = False

    activated = _activate_all_engines(v)
    if activated:
        log.info("Activated %d engine(s) for takeoff.", activated)

    already_flying = v.situation.name == "flying" and fl.horizontal_speed >= rotate_speed_ms
    rotated = already_flying
    limits_restored = v.situation.name == "flying" and fl.surface_altitude > 15.0
    gear_retracted = already_flying and fl.surface_altitude > gear_retract_alt_m

    _configure_autopilot(
        ctx,
        heading_deg=target_hdg,
        speed_ms=cruise_speed_ms,
        alt_m=climb_alt_m if rotated else None,
        vert_speed_ms=climb_vs_ms if rotated else 0.0,
        pitch_up_limit=pitch_up_limit,
        pitch_down_limit=pitch_down_limit if limits_restored else 0.0,
        roll_limit=roll_limit if limits_restored else 2.0,
        bank_angle=min(roll_limit, 25.0) if limits_restored else 0.0,
    )
    log.info("Rolling on heading %.1f deg (holding level until %.0f m/s).", target_hdg, rotate_speed_ms)

    ap = ctx.mj.aircraft_autopilot
    last_debug = 0.0

    try:
        while True:
            if check_pilot_takeover(ctx, expect_autopilot=True, wait_fn=wait_fn):
                v = ctx.vessel
                fl = v.flight(srf_frame)
                if v.situation.name == "flying" and fl.mean_altitude >= climb_alt_m - 150.0:
                    log.info(
                        "Climb already complete after pilot takeover (Alt %.0f m, Spd %.0f m/s).",
                        fl.mean_altitude,
                        fl.speed,
                    )
                    return Ok(detail=f"Alt {fl.mean_altitude:.0f} m (manual takeover)")
                v.control.sas = False
                v.control.abort = False
                rotated = rotated or (v.situation.name == "flying" and fl.horizontal_speed >= rotate_speed_ms)
                limits_restored = v.situation.name == "flying" and fl.surface_altitude > 15.0
                _configure_autopilot(
                    ctx,
                    heading_deg=target_hdg,
                    speed_ms=cruise_speed_ms,
                    alt_m=climb_alt_m if rotated else None,
                    vert_speed_ms=climb_vs_ms if rotated else 0.0,
                    pitch_up_limit=pitch_up_limit,
                    pitch_down_limit=pitch_down_limit if limits_restored else 0.0,
                    roll_limit=roll_limit if limits_restored else 2.0,
                    bank_angle=min(roll_limit, 25.0) if limits_restored else 0.0,
                )
                log.info("Resuming automated takeoff/climb -> %.0f m.", climb_alt_m)
                continue

            v = ctx.vessel
            fl = v.flight(srf_frame)
            sit = v.situation.name
            hspd = fl.horizontal_speed
            alt_m = fl.mean_altitude
            agl_m = fl.surface_altitude
            now = time.monotonic()

            if not rotated and hspd >= rotate_speed_ms:
                ap.vert_speed_target = climb_vs_ms
                ap.altitude_target = climb_alt_m
                ap.altitude_hold_enabled = True
                ap.vert_speed_hold_enabled = True
                rotated = True
                log.info("Rotate at %.1f m/s -> climbing to %.0f m (+%.0f m/s VS).", hspd, climb_alt_m, climb_vs_ms)

            if not limits_restored and sit == "flying" and agl_m > 15.0:
                ap.pitch_down_limit = pitch_down_limit
                ap.roll_limit = roll_limit
                ap.bank_angle = min(roll_limit, 25.0)
                limits_restored = True

            if not gear_retracted and sit == "flying" and agl_m > gear_retract_alt_m:
                v.control.gear = False
                gear_retracted = True
                play_jingle("liftoff")
                log.info("Airborne (AGL %.0f m, %.0f m/s) — landing gear retracted.", agl_m, fl.speed)

            if sit == "flying" and alt_m >= climb_alt_m - 150.0:
                if not gear_retracted:
                    v.control.gear = False
                log.info("Climb complete: Alt %.0f m | Spd %.0f m/s | Hdg %.1f deg.", alt_m, fl.speed, fl.heading)
                return Ok(detail=f"Alt {alt_m:.0f} m, {fl.speed:.0f} m/s")

            if v.resources.amount("LiquidFuel") <= 0.01:
                disarm_aircraft(ctx, cut_throttle=True)
                return BurnedOut(detail=f"LiquidFuel depleted during takeoff/climb (Alt {alt_m:.0f} m).")

            if (now - last_debug) >= 2.0:
                log.debug(
                    "Takeoff: Alt %.0f m (AGL %.0f m) | Hspd %.1f m/s | VS %+.1f m/s | Pitch %+.1f deg | Hdg %.1f deg | Thr %.0f%% | %s",
                    alt_m,
                    agl_m,
                    hspd,
                    fl.vertical_speed,
                    fl.pitch,
                    fl.heading,
                    v.control.throttle * 100.0,
                    sit,
                )
                last_debug = now

            time.sleep(0.15)
    except KeyboardInterrupt:
        log.warning("KeyboardInterrupt — releasing aircraft autopilot.")
        disarm_aircraft(ctx, cut_throttle=True)
        raise


def cruise_to_coords(
    ctx: FlightContext,
    target_lat_deg: float,
    target_lon_deg: float,
    *,
    alt_m: float = 1800.0,
    speed_ms: float = 155.0,
    arrival_km: float = 10.0,
    climb_vs_ms: float = 10.0,
    roll_limit: float = 25.0,
    on_biome: Callable[[str, str], None] | None = None,
    dry_run: bool = False,
    wait_fn: Callable[[str], None] | None = None,
) -> Outcome:
    """Cruise along a great-circle bearing to `(target_lat_deg, target_lon_deg)` via MechJeb Aircraft Autopilot."""
    ctx.require_flight(require_mechjeb=True)
    ctx.wait_for_comms()

    v = ctx.vessel
    body = v.orbit.body
    radius_m = float(body.equatorial_radius)
    srf_frame = body.reference_frame
    fl = v.flight(srf_frame)

    dist_m, bearing_deg = _great_circle_nav(fl.latitude, fl.longitude, target_lat_deg, target_lon_deg, radius_m)
    log.info(
        "Cruise -> (lat=%+.3f, lon=%+.3f): dist %.1f km | hdg %.1f deg | alt %.0f m | spd %.0f m/s (arrive <= %.1f km)",
        target_lat_deg,
        target_lon_deg,
        dist_m / 1000.0,
        bearing_deg,
        alt_m,
        speed_ms,
        arrival_km,
    )

    if dry_run:
        log.info("Dry-run complete (not cruising).")
        return Ok(detail="dry-run")

    if dist_m <= arrival_km * 1000.0:
        log.info("Already within arrival radius (%.1f km <= %.1f km).", dist_m / 1000.0, arrival_km)
        return Ok(detail=f"Dist {dist_m / 1000.0:.1f} km")

    v.control.sas = False
    v.control.abort = False
    _configure_autopilot(
        ctx,
        heading_deg=bearing_deg,
        speed_ms=speed_ms,
        alt_m=alt_m,
        vert_speed_ms=climb_vs_ms,
        roll_limit=roll_limit,
    )

    ap = ctx.mj.aircraft_autopilot
    last_nav = 0.0
    last_debug = 0.0
    last_biome_key: tuple[str, str] | None = None
    arrival_m = arrival_km * 1000.0

    try:
        while True:
            if check_pilot_takeover(ctx, expect_autopilot=True, wait_fn=wait_fn):
                v = ctx.vessel
                fl = v.flight(srf_frame)
                sit = v.situation.name
                if sit in ("landed", "splashed"):
                    disarm_aircraft(ctx, cut_throttle=True)
                    return Failed(reason=f"Aircraft is on surface ({sit}) after pilot takeover during cruise.")
                dist_m, bearing_deg = _great_circle_nav(
                    fl.latitude, fl.longitude, target_lat_deg, target_lon_deg, radius_m
                )
                if dist_m <= arrival_m:
                    log.info("Within arrival radius after pilot takeover (dist %.1f km).", dist_m / 1000.0)
                    return Ok(detail=f"Dist {dist_m / 1000.0:.1f} km (manual takeover)")
                v.control.sas = False
                v.control.abort = False
                _configure_autopilot(
                    ctx,
                    heading_deg=bearing_deg,
                    speed_ms=speed_ms,
                    alt_m=alt_m,
                    vert_speed_ms=climb_vs_ms,
                    roll_limit=roll_limit,
                )
                log.info("Resuming automated cruise (dist %.1f km, hdg %.1f deg).", dist_m / 1000.0, bearing_deg)
                last_nav = time.monotonic()
                continue

            v = ctx.vessel
            fl = v.flight(srf_frame)
            sit = v.situation.name
            now = time.monotonic()

            if sit in ("landed", "splashed"):
                disarm_aircraft(ctx, cut_throttle=True)
                return Failed(reason=f"Aircraft touched down unexpectedly during cruise ({sit}).")

            if v.resources.amount("LiquidFuel") <= 0.01:
                disarm_aircraft(ctx, cut_throttle=True)
                return BurnedOut(detail=f"LiquidFuel depleted during cruise ({dist_m / 1000.0:.1f} km remaining).")

            if (now - last_nav) >= 1.0:
                dist_m, bearing_deg = _great_circle_nav(
                    fl.latitude, fl.longitude, target_lat_deg, target_lon_deg, radius_m
                )
                ap.heading_target = bearing_deg
                ap.altitude_target = alt_m
                ap.speed_target = speed_ms
                last_nav = now

                if dist_m <= arrival_m:
                    log.info(
                        "Arrived at approach gate: dist %.1f km | Alt %.0f m | Spd %.0f m/s | Hdg %.1f deg.",
                        dist_m / 1000.0,
                        fl.mean_altitude,
                        fl.speed,
                        fl.heading,
                    )
                    return Ok(detail=f"Dist {dist_m / 1000.0:.1f} km, Alt {fl.mean_altitude:.0f} m")

            biome = v.biome
            biome_key = (biome, sit)
            if biome_key != last_biome_key:
                last_biome_key = biome_key
                log.info(
                    "Cruise biome -> '%s' (%s) | dist %.1f km | Alt %.0f m | Spd %.0f m/s",
                    biome,
                    sit,
                    dist_m / 1000.0,
                    fl.mean_altitude,
                    fl.speed,
                )
                if on_biome is not None:
                    try:
                        on_biome(biome, sit)
                    except Exception as exc:
                        log.warning("Cruise on_biome callback failed (%s, %s): %s", biome, sit, exc)

            if (now - last_debug) >= 2.0:
                log.debug(
                    "Cruise: Dist %.2f km | Brg %.1f deg (Hdg %.1f deg) | Alt %.0f m | Spd %.0f m/s | LF %.0f | %s",
                    dist_m / 1000.0,
                    bearing_deg,
                    fl.heading,
                    fl.mean_altitude,
                    fl.speed,
                    v.resources.amount("LiquidFuel"),
                    biome,
                )
                last_debug = now

            time.sleep(0.15)
    except KeyboardInterrupt:
        log.warning("KeyboardInterrupt — releasing aircraft autopilot.")
        disarm_aircraft(ctx, cut_throttle=True)
        raise


def align_approach_gate(
    ctx: FlightContext,
    gate_key: str,
    *,
    transit_alt_m: float = 1800.0,
    transit_speed_ms: float = 160.0,
    arrival_km: float = 3.0,
    descent_km: float = 12.0,
    align_timeout_s: float = 90.0,
    on_biome: Callable[[str, str], None] | None = None,
    dry_run: bool = False,
    wait_fn: Callable[[str], None] | None = None,
) -> Outcome:
    """Fly high to a named `RUNWAY_GATES` IAF box, step down cleanly, and stabilize wings-level on runway heading."""
    key = gate_key.strip().lower()
    gate = RUNWAY_GATES.get(key)
    if gate is None:
        return Failed(reason=f"Unknown approach gate '{gate_key}'. Available: {sorted(RUNWAY_GATES)}")

    ctx.require_flight(require_mechjeb=True)
    ctx.wait_for_comms()

    v = ctx.vessel
    body = v.orbit.body
    srf_frame = body.reference_frame
    fl = v.flight(srf_frame)
    dist_m, _ = _great_circle_nav(fl.latitude, fl.longitude, gate.lat_deg, gate.lon_deg, float(body.equatorial_radius))

    log.info(
        "Approach gate '%s' (lat=%+.4f, lon=%+.4f): dist %.1f km | transit %.0f m @ %.0f m/s -> gate %.0f m @ %.0f m/s hdg %03.0f deg",
        gate.name,
        gate.lat_deg,
        gate.lon_deg,
        dist_m / 1000.0,
        transit_alt_m,
        transit_speed_ms,
        gate.alt_m,
        gate.speed_ms,
        gate.heading_deg,
    )

    if dry_run:
        log.info("Dry-run complete (not flying approach gate '%s').", gate.name)
        return Ok(detail=f"dry-run ({gate.name})")

    # Leg 1a: high-altitude transit clearing terrain/structures until descent gate.
    if dist_m > descent_km * 1000.0:
        res = cruise_to_coords(
            ctx,
            gate.lat_deg,
            gate.lon_deg,
            alt_m=transit_alt_m,
            speed_ms=transit_speed_ms,
            arrival_km=descent_km,
            on_biome=on_biome,
            dry_run=False,
            wait_fn=wait_fn,
        )
        if not isinstance(res, Ok):
            return res

    # Leg 1b: gentle descent & deceleration into the IAF standoff box (arrival_km > 2.65 km turn radius).
    res = cruise_to_coords(
        ctx,
        gate.lat_deg,
        gate.lon_deg,
        alt_m=gate.alt_m,
        speed_ms=gate.speed_ms,
        arrival_km=arrival_km,
        climb_vs_ms=12.0,
        on_biome=on_biome,
        dry_run=False,
        wait_fn=wait_fn,
    )
    if not isinstance(res, Ok):
        return res

    # Leg 2: align on final approach heading, wings level, at gate altitude and speed.
    def _configure_gate_hold() -> None:
        ctrl = ctx.vessel.control
        ctrl.sas = False
        ctrl.abort = False
        _configure_autopilot(
            ctx,
            heading_deg=gate.heading_deg,
            speed_ms=gate.speed_ms,
            alt_m=gate.alt_m,
            vert_speed_ms=10.0,
            roll_limit=25.0,
        )

    _configure_gate_hold()
    max_alt_m = gate.alt_m + 120.0
    log.info(
        "Stabilizing in gate '%s': hdg %03.0f deg | alt <= %.0f m | spd %.0f m/s.",
        gate.name,
        gate.heading_deg,
        max_alt_m,
        gate.speed_ms,
    )

    t0 = time.monotonic()
    last_debug = 0.0

    try:
        while True:
            if check_pilot_takeover(ctx, expect_autopilot=True, wait_fn=wait_fn):
                v = ctx.vessel
                fl = v.flight(srf_frame)
                sit = v.situation.name
                if sit in ("landed", "splashed"):
                    disarm_aircraft(ctx, cut_throttle=True)
                    return Failed(reason=f"Aircraft is on surface ({sit}) after pilot takeover in gate '{gate.name}'.")
                hdg_err = abs(_heading_error_deg(fl.heading, gate.heading_deg))
                if hdg_err < 8.0 and abs(fl.roll) < 8.0 and fl.mean_altitude <= max_alt_m:
                    log.info("Gate '%s' already aligned after pilot takeover.", gate.name)
                    return Ok(detail=f"Gate {gate.name} aligned (manual takeover)")
                _configure_gate_hold()
                t0 = time.monotonic()
                log.info("Resuming gate '%s' alignment.", gate.name)
                continue

            v = ctx.vessel
            fl = v.flight(srf_frame)
            sit = v.situation.name
            now = time.monotonic()

            if sit in ("landed", "splashed"):
                disarm_aircraft(ctx, cut_throttle=True)
                return Failed(reason=f"Aircraft touched down unexpectedly in gate '{gate.name}' ({sit}).")

            if v.resources.amount("LiquidFuel") <= 0.01:
                disarm_aircraft(ctx, cut_throttle=True)
                return BurnedOut(detail=f"LiquidFuel depleted during gate '{gate.name}' alignment.")

            hdg_err = abs(_heading_error_deg(fl.heading, gate.heading_deg))
            roll_abs = abs(fl.roll)
            alt_m = fl.mean_altitude

            if hdg_err < 8.0 and roll_abs < 8.0 and alt_m <= max_alt_m:
                log.info(
                    "Gate '%s' aligned: Hdg %.1f deg (err %.1f deg) | Roll %.1f deg | Alt %.0f m | Spd %.0f m/s.",
                    gate.name,
                    fl.heading,
                    hdg_err,
                    fl.roll,
                    alt_m,
                    fl.speed,
                )
                return Ok(detail=f"Gate {gate.name} (Alt {alt_m:.0f} m, Hdg {fl.heading:.0f} deg)")

            if (now - t0) >= align_timeout_s:
                log.warning(
                    "Gate '%s' alignment timeout (%.0fs) — handing off to approach (Hdg %.1f deg, err %.1f deg, Roll %.1f deg, Alt %.0f m).",
                    gate.name,
                    align_timeout_s,
                    fl.heading,
                    hdg_err,
                    fl.roll,
                    alt_m,
                )
                return Ok(detail=f"Gate {gate.name} timeout handoff (Alt {alt_m:.0f} m)")

            if (now - last_debug) >= 2.0:
                log.debug(
                    "Gate '%s': Hdg %.1f/%03.0f (err %.1f) | Roll %+.1f | Alt %.0f/%.0f m | Spd %.0f m/s",
                    gate.name,
                    fl.heading,
                    gate.heading_deg,
                    hdg_err,
                    fl.roll,
                    alt_m,
                    gate.alt_m,
                    fl.speed,
                )
                last_debug = now

            time.sleep(0.15)
    except KeyboardInterrupt:
        log.warning("KeyboardInterrupt — releasing aircraft autopilot.")
        disarm_aircraft(ctx, cut_throttle=True)
        raise


def _match_runway(
    runways: list[str],
    query: str,
    current_hdg: float,
    prefer_end: str | None = None,
) -> str | None:
    q = query.strip().lower()
    exact = [r for r in runways if r.lower() == q]
    if exact:
        return exact[0]
    matches = [r for r in runways if q in r.lower()]
    if not matches:
        return None
    if len(matches) == 1:
        return matches[0]
    # Prefer explicit runway end ("09"/"27") when provided, else match current heading.
    preferred_suffix = (
        prefer_end.strip().lower()
        if prefer_end
        else ("09" if 0.0 <= (current_hdg % 360.0) < 180.0 else "27")
    )
    for r in matches:
        if preferred_suffix in r.lower():
            return r
    return matches[0]


def autoland_runway(
    ctx: FlightContext,
    runway_query: str,
    *,
    prefer_end: str | None = None,
    glideslope_deg: float = 3.0,
    approach_speed_ms: float = 65.0,
    touchdown_speed_ms: float = 48.0,
    gear_deploy_km: float = 6.0,
    gear_max_speed_ms: float = 120.0,
    reverse_thrust: bool = True,
    stop_speed_ms: float = 1.0,
    dry_run: bool = False,
    wait_fn: Callable[[str], None] | None = None,
) -> Outcome:
    """Autoland on a MechJeb runway matching `runway_query` with automatic gear deploy, reverse thrust, and T/SAS takeover."""
    ctx.require_flight(require_mechjeb=True)
    ctx.wait_for_comms()

    v = ctx.vessel
    srf_frame = v.orbit.body.reference_frame
    fl = v.flight(srf_frame)
    approach = ctx.mj.aircraft_approach

    available = list(approach.runways)
    log.info("MechJeb runways on %s: %s", v.orbit.body.name, ", ".join(available) or "(none)")
    matched = _match_runway(available, runway_query, fl.heading, prefer_end=prefer_end)
    if matched is None:
        return Failed(reason=f"No MechJeb runway matching '{runway_query}'. Available: {available}")

    log.info(
        "Autoland -> '%s' (query='%s', prefer_end=%s) | glideslope=%.1f deg | Vapp=%.0f m/s | Vtd=%.0f m/s | reverse=%s",
        matched,
        runway_query,
        prefer_end or "auto",
        glideslope_deg,
        approach_speed_ms,
        touchdown_speed_ms,
        reverse_thrust,
    )

    if dry_run:
        log.info("Dry-run complete (not starting autoland).")
        return Ok(detail=f"dry-run ({matched})")

    def _engage_approach() -> None:
        ctrl = ctx.vessel.control
        ctrl.sas = False
        ctrl.abort = False
        ctx.mj.aircraft_autopilot.enabled = False
        approach.runway = matched
        approach.glideslope = glideslope_deg
        approach.approach_speed = approach_speed_ms
        approach.touchdown_speed = touchdown_speed_ms
        approach.brake_as_soon_as_landed = True
        approach.engage_reverse_if_available = reverse_thrust
        approach.autoland()
        # Allow one physics tick for kRPC Control/MechJeb getters to refresh before takeover polling.
        time.sleep(0.1)

    _engage_approach()

    gear_deployed = bool(v.control.gear)
    touched_down = False
    last_state = ""
    last_debug = 0.0
    gear_deploy_m = gear_deploy_km * 1000.0

    try:
        while True:
            if check_pilot_takeover(ctx, expect_approach=not touched_down, wait_fn=wait_fn):
                v = ctx.vessel
                fl = v.flight(srf_frame)
                sit = v.situation.name
                if sit == "splashed":
                    disarm_aircraft(ctx, cut_throttle=True)
                    v.control.thrust_reversers = False
                    return Failed(reason=f"Aircraft splashed down during manual takeover near '{matched}'.")
                if sit == "landed":
                    disarm_aircraft(ctx, cut_throttle=True)
                    v.control.thrust_reversers = False
                    v.control.brakes = True
                    touched_down = True
                    if fl.horizontal_speed < stop_speed_ms:
                        log.info("Landed and stopped at '%s' after pilot takeover.", matched)
                        return Ok(detail=f"Stopped on {matched} (manual takeover)")
                    v.control.sas = False
                    v.control.abort = False
                    time.sleep(0.1)
                    log.info(
                        "Landed after pilot takeover (Hspd %.1f m/s) — holding brakes until full stop.",
                        fl.horizontal_speed,
                    )
                    continue
                _engage_approach()
                log.info("Resuming automated approach -> '%s'.", matched)
                continue

            v = ctx.vessel
            fl = v.flight(srf_frame)
            sit = v.situation.name
            dist_m = float(approach.distance_to_runway)
            state = str(approach.state)
            now = time.monotonic()

            if state != last_state:
                log.info(
                    "Approach [%s]: Dist %.2f km | AGL %.0f m | Spd %.0f m/s | VS %+.1f m/s",
                    state,
                    dist_m / 1000.0,
                    fl.surface_altitude,
                    fl.speed,
                    fl.vertical_speed,
                )
                last_state = state
                last_debug = now
            elif (now - last_debug) >= 2.0:
                log.debug(
                    "Approach [%s]: Dist %.2f km | AGL %.0f m | Hspd %.1f m/s | VS %+.1f m/s | Gear=%s | %s",
                    state,
                    dist_m / 1000.0,
                    fl.surface_altitude,
                    fl.horizontal_speed,
                    fl.vertical_speed,
                    v.control.gear,
                    sit,
                )
                last_debug = now

            if not gear_deployed and sit == "flying":
                if (dist_m < gear_deploy_m and fl.speed < gear_max_speed_ms) or fl.surface_altitude < 150.0:
                    v.control.gear = True
                    gear_deployed = True
                    log.info(
                        "Landing gear deployed (dist %.2f km | AGL %.0f m | Spd %.0f m/s).",
                        dist_m / 1000.0,
                        fl.surface_altitude,
                        fl.speed,
                    )

            if sit == "landed":
                if not touched_down:
                    touched_down = True
                    play_jingle("touchdown")
                    log.info(
                        "Touchdown at '%s' (Hspd %.1f m/s | lat=%+.3f lon=%+.3f) — braking to stop.",
                        matched,
                        fl.horizontal_speed,
                        fl.latitude,
                        fl.longitude,
                    )
                if fl.horizontal_speed < stop_speed_ms:
                    time.sleep(0.5)
                    fl = ctx.vessel.flight(srf_frame)
                    if ctx.vessel.situation.name == "landed" and fl.horizontal_speed < stop_speed_ms:
                        disarm_aircraft(ctx, cut_throttle=True)
                        ctx.vessel.control.thrust_reversers = False
                        ctx.vessel.control.brakes = True
                        log.info(
                            "Full stop on '%s' (lat=%+.3f lon=%+.3f, parts=%d).",
                            matched,
                            fl.latitude,
                            fl.longitude,
                            len(ctx.vessel.parts.all),
                        )
                        return Ok(detail=f"Stopped on {matched}")
            elif sit == "splashed":
                disarm_aircraft(ctx, cut_throttle=True)
                v.control.thrust_reversers = False
                return Failed(reason=f"Aircraft splashed down during approach to '{matched}'.")

            time.sleep(0.15)
    except KeyboardInterrupt:
        log.warning("KeyboardInterrupt — aborting aircraft autoland.")
        disarm_aircraft(ctx, cut_throttle=True)
        try:
            ctx.vessel.control.thrust_reversers = False
        except Exception:
            pass
        raise
