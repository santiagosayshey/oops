"""MechJeb-backed landing, flat-site selection, settle gating & airless liftoff."""

from __future__ import annotations

import math
import time

from .connection import FlightContext
from .log import get_logger
from .maneuver import circularize, clear_nodes, set_smart_ass
from .outcomes import BurnedOut, Failed, Ok, Outcome, Tipped
from . import warp

log = get_logger("landing")


def site_slope_deg(body, lat: float, lon: float) -> float:
    """Estimate local surface slope (degrees) around (lat, lon) on any celestial body."""
    r = body.equatorial_radius
    d = 0.05
    step_m = 2.0 * d * (math.pi / 180.0) * r
    cos_lat = max(0.1, math.cos(math.radians(lat)))
    dh_lat = (body.surface_height(lat + d, lon) - body.surface_height(lat - d, lon)) / step_m
    dh_lon = (body.surface_height(lat, lon + d) - body.surface_height(lat, lon - d)) / (step_m * cos_lat)
    return math.degrees(math.atan(math.sqrt(dh_lat ** 2 + dh_lon ** 2)))


def pick_flat_site(
    ctx: FlightContext,
    biome: str | None = None,
    exclude_biomes: tuple[str, ...] = (),
    prefer_parent_facing: bool = True,
    min_parent_elevation_deg: float = 15.0,
    daylight: str = "prefer",
    max_slope_deg: float = 5.0,
    max_lat: float = 12.0,
) -> tuple[float, float]:
    """Pick a verified-flat landing site with geometric comms & explicit daylight policy.

    Args:
        biome: Optional target biome substring (e.g. "Lowlands"); restricts search to that biome.
        exclude_biomes: Biome substrings to skip.
        prefer_parent_facing: Restrict longitudes to parent-facing hemisphere above min_parent_elevation_deg.
        min_parent_elevation_deg: Horizon margin to parent body (derives longitude half-width = 90 - elev).
        daylight: "prefer" (use sunlit if <= max_slope_deg, warn on night fallback), "require", or "any".
        max_slope_deg: Max acceptable 5-point patch slope when preferring sunlit sites.
        max_lat: Equatorial latitude band half-width (deg).
    """
    body = ctx.vessel.orbit.body
    parent = body.orbit.body
    sun = ctx.sc.bodies["Sun"]

    p_lon = 0.0
    if prefer_parent_facing and parent is not None:
        pp = parent.position(body.reference_frame)
        p_lon = body.longitude_at_position(pp, body.reference_frame)

    sp = sun.position(body.reference_frame)
    s_lon = body.longitude_at_position(sp, body.reference_frame)
    want_biome = biome.lower().strip() if biome else None
    excl = tuple(b.lower() for b in exclude_biomes)
    lats = [round(-max_lat + i * (max_lat / 4.0), 1) for i in range(9)]
    half_lon = max(10, min(85, int(round(90.0 - min_parent_elevation_deg))))

    def search(require_sun: bool, exact_biome: bool) -> tuple[float, float, float, float, str, float] | None:
        best: tuple[float, float, float, float, str, float] | None = None
        lon_offsets = range(-half_lon, half_lon + 1, 3) if prefer_parent_facing else range(-180, 180, 6)
        for lat in lats:
            for offset in lon_offsets:
                lon = ((p_lon + offset + 180.0) % 360.0) - 180.0
                sun_ang = abs(((lon - s_lon + 180.0) % 360.0) - 180.0)
                if require_sun and sun_ang > 75.0:
                    continue
                bname = body.biome_at(lat, lon)
                bl = bname.lower()
                if want_biome:
                    if exact_biome:
                        if bl != want_biome:
                            continue
                    elif want_biome not in bl:
                        continue
                if any(e in bl for e in excl):
                    continue
                slopes = (
                    site_slope_deg(body, lat, lon),
                    site_slope_deg(body, lat + 0.1, lon),
                    site_slope_deg(body, lat - 0.1, lon),
                    site_slope_deg(body, lat, lon + 0.1),
                    site_slope_deg(body, lat, lon - 0.1),
                )
                max_slope = max(slopes)
                # Penalize sites tucked directly east of tall ridges on a prograde (West -> East) approach.
                h_site = body.surface_height(lat, lon)
                west_heights = (
                    body.surface_height(lat, ((lon - 2.0 + 180.0) % 360.0) - 180.0),
                    body.surface_height(lat, ((lon - 5.0 + 180.0) % 360.0) - 180.0),
                    body.surface_height(lat, ((lon - 9.0 + 180.0) % 360.0) - 180.0),
                    body.surface_height(lat, ((lon - 14.0 + 180.0) % 360.0) - 180.0),
                )
                west_rise_m = max(0.0, max(west_heights) - h_site)
                score = max_slope + 0.04 * abs(lat) + (west_rise_m / 400.0)
                if best is None or score < best[0]:
                    best = (score, max_slope, lat, lon, bname, west_rise_m)
        return best

    def search_best(require_sun: bool) -> tuple[float, float, float, float, str, float] | None:
        if want_biome:
            exact = search(require_sun=require_sun, exact_biome=True)
            if exact is not None:
                return exact
        return search(require_sun=require_sun, exact_biome=False)

    mode = daylight.lower()
    if mode not in ("prefer", "require", "any"):
        raise ValueError(f"Invalid daylight policy '{daylight}'. Use 'prefer', 'require', or 'any'.")

    picked: tuple[float, float, float, float, str, float] | None = None
    if mode == "any":
        picked = search_best(require_sun=False)
    else:
        picked = search_best(require_sun=True)
        if mode == "require":
            if picked is None or picked[1] > max_slope_deg:
                raise RuntimeError(
                    f"No sunlit site on {body.name} (biome={biome or 'any'}) with slope <= {max_slope_deg:.1f} deg."
                )
        elif picked is None or picked[1] > max_slope_deg:
            night_pick = search_best(require_sun=False)
            if picked is None or (night_pick is not None and night_pick[1] < picked[1]):
                log.warning(
                    "No sunlit site on %s within <= %.1f deg slope — falling back to night site.",
                    body.name,
                    max_slope_deg,
                )
                picked = night_pick

    if picked is None:
        raise RuntimeError(f"No matching landing site found on {body.name} (biome={biome}, exclude={exclude_biomes}).")

    _, max_slope, lat, lon, bname, west_rise_m = picked
    sun_ang = abs(((lon - s_lon + 180.0) % 360.0) - 180.0)
    light = "sunlit" if sun_ang <= 75.0 else "night"
    log.info(
        "Selected flat site '%s' on %s (lat=%+.1f, lon=%+.1f, max_slope=%.1f deg, west_rise=%.0f m, %s).",
        bname,
        body.name,
        lat,
        lon,
        max_slope,
        west_rise_m,
        light,
    )
    return lat, lon


def wait_until_settled(ctx: FlightContext, hold_sec: float = 4.0, timeout_sec: float = 30.0) -> Outcome:
    """Assert vessel is landed, stationary, and upright before running surface actions."""
    v = ctx.vessel
    srf = v.orbit.body.reference_frame
    settled_since: float | None = None
    t0 = time.monotonic()
    while time.monotonic() - t0 < timeout_sec:
        sit = v.situation.name
        spd = v.flight(srf).speed
        if sit == "landed" and spd < 0.15:
            if settled_since is None:
                settled_since = time.monotonic()
            elif time.monotonic() - settled_since >= hold_sec:
                pitch = v.flight(v.surface_reference_frame).pitch
                log.info("Settled on surface (speed=%.2f m/s, pitch=%.1f deg).", spd, pitch)
                if pitch < 45.0:
                    return Tipped(pitch_deg=pitch, detail="Lander tipped on surface.")
                return Ok()
        else:
            settled_since = None
        time.sleep(0.25)
    return Failed(reason=f"Did not settle cleanly (sit={v.situation.name}, spd={v.flight(srf).speed:.2f} m/s).")


def _set_surface_attitude(ctx: FlightContext, heading_deg: float, pitch_deg: float, roll_deg: float = 0.0) -> None:
    sa = ctx.mj.smart_ass
    sa.interface_mode = ctx.mj.SmartASSInterfaceMode.surface
    sa.autopilot_mode = ctx.mj.SmartASSAutopilotMode.surface
    sa.surface_heading = heading_deg
    sa.surface_pitch = pitch_deg
    sa.surface_roll = roll_deg
    sa.update(False)


def airless_liftoff_to_orbit(
    ctx: FlightContext,
    target_alt_km: float = 25.0,
    heading_deg: float = 90.0,
    min_pitch_deg: float = 45.0,
) -> Outcome:
    """Airless-body liftoff using MechJeb Smart A.S.S. Surface + Maneuver Planner circularize."""
    v = ctx.vessel
    body = v.orbit.body
    srf = v.surface_reference_frame

    ctx.mj.ascent_guidance.enabled = False
    ctx.mj.landing_guidance.abort_autoland()
    clear_nodes(ctx)
    v.control.sas = False
    v.control.throttle = 0.0

    fl = v.flight(srf)
    log.info("Airless liftoff from %s (pitch=%.1f deg, target=%.1f km).", body.name, fl.pitch, target_alt_km)
    if fl.pitch < min_pitch_deg:
        set_smart_ass(ctx, "off")
        v.control.sas = True
        log.warning("Refusing liftoff: vessel pitch %.1f deg < %.0f deg.", fl.pitch, min_pitch_deg)
        return Tipped(pitch_deg=fl.pitch, detail="Vessel tipped on surface.")

    _set_surface_attitude(ctx, heading_deg, 85.0, 0.0)
    time.sleep(0.5)
    v.control.throttle = 0.7

    airborne = False
    last_debug = 0.0
    last_cmd_pitch = 85.0
    target_m = target_alt_km * 1000.0
    start_alt_km = fl.mean_altitude / 1000.0
    dry_since: float | None = None

    try:
        while v.orbit.eccentricity < 1.0 and v.orbit.apoapsis_altitude < target_m:
            fl = v.flight(srf)
            radar = fl.surface_altitude
            vspd = v.flight(body.reference_frame).vertical_speed
            ap_km = v.orbit.apoapsis_altitude / 1000.0
            pe_km = v.orbit.periapsis_altitude / 1000.0
            now = time.monotonic()

            if v.thrust < 0.1:
                if dry_since is None:
                    dry_since = now
                elif (now - dry_since) >= 2.0:
                    log.warning("Burned out during %s ascent (Ap=%.1f km).", body.name, ap_km)
                    return BurnedOut(detail=f"Ascent burnout at Ap {ap_km:.1f} km")
            else:
                dry_since = None

            if not airborne and radar > 50.0:
                airborne = True
                v.control.gear = False
                v.control.throttle = 1.0
                log.info("Airborne (radar %.0f m) — gravity turn along heading %.0f deg.", radar, heading_deg)

            if airborne:
                progress = max(0.0, min(1.0, (ap_km - start_alt_km) / max(1.0, target_alt_km - start_alt_km)))
                cmd_pitch = max(10.0, 80.0 - 70.0 * (progress ** 0.65))
                if abs(cmd_pitch - last_cmd_pitch) >= 1.5:
                    _set_surface_attitude(ctx, heading_deg, cmd_pitch, 0.0)
                    last_cmd_pitch = cmd_pitch

            if now - last_debug >= 2.0:
                log.debug(
                    "Radar %6.0fm | Vspd %+6.1f m/s | Ap %5.1f km | Pe %6.1f km | pitch %5.1f deg (cmd %4.1f)",
                    radar,
                    vspd,
                    ap_km,
                    pe_km,
                    fl.pitch,
                    last_cmd_pitch,
                )
                last_debug = now
            time.sleep(0.15)
    except KeyboardInterrupt:
        v.control.throttle = 0.0
        set_smart_ass(ctx, "off")
        v.control.sas = True
        raise
    finally:
        v.control.throttle = 0.0
        set_smart_ass(ctx, "off")
        v.control.sas = True

    log.info("MECO -> %s", ctx.status_line())
    time.sleep(0.5)
    res = circularize(ctx, time_ref="apoapsis", execute=True, wait_comms=True)
    clear_nodes(ctx)
    if not isinstance(res, Ok):
        return res
    if ctx.vessel.orbit.periapsis_altitude <= min(10_000.0, target_m * 0.5):
        return Failed(reason=f"Periapsis too low after circularization ({ctx.status_line()}).")
    return Ok(detail=ctx.status_line())


def _time_to_braking_burn(vessel, body, alt_above_ground_m: float, vspd: float, hspd: float) -> float:
    """Conservative body-agnostic lower bound on free-fall seconds before braking burn begins.

    Uses surface gravity (upper bound on g during descent) and 65% of max thrust so tiny moons
    (Minmus, Gilly, Pol) never overestimate time to impact.
    """
    g = max(0.05, body.surface_gravity)
    a_max = vessel.available_thrust / max(1.0, vessel.mass)
    a_net = max(0.5, 0.65 * a_max - g)
    spd = math.hypot(vspd, hspd)
    d_brake = (spd * spd) / (2.0 * a_net)
    h_rem = alt_above_ground_m - d_brake
    if h_rem <= 0.0:
        return 0.0
    # Solve 0.5*g*t^2 + v_down*t = h_rem for positive t.
    v_down = max(0.0, -vspd)
    return (-v_down + math.sqrt(v_down * v_down + 2.0 * g * h_rem)) / g


def _cap_local_twr(vessel, body, max_twr: float = 5.0) -> list[tuple[object, float]]:
    """Temporarily lower active liquid engine thrust limiters if local TWR exceeds max_twr.

    Prevents MechJeb final-descent bounce-and-flip oscillations on ultra-low-gravity moons
    (e.g. Minmus, Gilly, Pol, Bop) where full thrust yields TWR 20+. Returns saved
    (engine, original_limit) pairs to restore in a finally block.
    """
    local_g = max(0.05, body.surface_gravity)
    local_twr = (vessel.available_thrust / max(1.0, vessel.mass)) / local_g
    if local_twr <= max_twr:
        return []
    scale = max_twr / local_twr
    saved: list[tuple[object, float]] = []
    for eng in vessel.parts.engines:
        if eng.active and eng.has_fuel and not eng.throttle_locked:
            orig = eng.thrust_limit
            new_lim = max(0.05, min(orig, orig * scale))
            if new_lim < orig - 0.01:
                eng.thrust_limit = new_lim
                saved.append((eng, orig))
    if saved:
        log.info(
            "Final-descent TWR cap on %s: local TWR %.1f -> %.1f (thrust limiters scaled to %.0f%%).",
            body.name,
            local_twr,
            max_twr,
            saved[0][0].thrust_limit * 100.0,
        )
    return saved


def _restore_thrust_limits(saved: list[tuple[object, float]]) -> None:
    for eng, orig in saved:
        try:
            eng.thrust_limit = orig
        except Exception:
            pass


def _engage_landing(lg, body, lat: float | None, lon: float | None) -> None:
    if lat is not None and lon is not None:
        lg.set_target(body, lat, lon)
        lg.land_at_target()
    else:
        lg.land_somewhere()
    lg.autowarp = False


def land_on_body(
    ctx: FlightContext,
    lat: float | None = None,
    lon: float | None = None,
    touchdown_speed: float = 0.5,
    deploy_gears: bool = True,
    deploy_chutes: bool = False,
    autowarp: bool = True,
    wait_comms: bool = True,
) -> Outcome:
    """Execute an automated powered landing via MechJeb Landing Guidance (FSW owns warp cleanly)."""
    if wait_comms:
        ctx.wait_for_comms()

    v = ctx.vessel
    body = v.orbit.body
    lg = ctx.mj.landing_guidance

    # Single owner of warp: disable MechJeb's flaky landing autowarp and drive rails warp
    # deterministically from physics (body-agnostic across Minmus, Mun, Ike, Duna, Tylo).
    lg.enabled = False
    lg.touchdown_speed = touchdown_speed
    lg.deploy_gears = deploy_gears
    lg.deploy_chutes = deploy_chutes
    lg.autowarp = False
    lg.rcs_adjustment = False

    if lat is not None and lon is not None:
        log.info("Landing on %s at (lat=%+.2f, lon=%+.2f), touchdown %.1f m/s.", body.name, lat, lon, touchdown_speed)
    else:
        log.info("Landing somewhere on %s, touchdown %.1f m/s.", body.name, touchdown_speed)
    _engage_landing(lg, body, lat, lon)

    target_alt_m = body.surface_height(lat, lon) if (lat is not None and lon is not None) else 0.0
    gears_commanded = False
    saved_thrust_limits: list[tuple[object, float]] = []
    last_phase = ""
    last_info = 0.0
    last_debug = 0.0
    srf_frame = body.reference_frame

    try:
        while True:
            v = ctx.vessel
            sit = v.situation.name
            fl = v.flight(srf_frame)
            mean_alt_m = fl.mean_altitude
            radar_m = fl.surface_altitude
            vspd = fl.vertical_speed
            hspd = fl.horizontal_speed
            status = lg.status
            status_clean = " | ".join(line.strip() for line in status.splitlines() if line.strip())
            status_l = status_clean.lower()
            phase = status_clean.split(":", 1)[0].split(" of about ", 1)[0].split(" | ", 1)[0].strip()
            now = time.monotonic()

            if not autowarp or v.thrust > 0.1 or status_l.startswith(
                ("braking", "final", "killing", "executing", "doing ", "performing ")
            ):
                warp.stop(ctx)
            elif status_l.startswith("moving to "):
                # Orbital coast toward MechJeb's plane-change or deorbit point:
                # scale warp by orbital period (50x on slow orbits like Minmus, 10x on tight orbits).
                period = v.orbit.period
                coast_rails = 3 if (v.orbit.eccentricity < 1.0 and period >= 2400.0) else 2
                warp.hold(ctx, rails=coast_rails)
            elif status_l.startswith(
                ("coasting toward deceleration", "warping to start of braking", "deorbit burn complete:")
            ):
                # MechJeb's CourseCorrection step calls MinimumWarp() every physics frame when
                # autowarp=False, fighting manual rails_warp_factor holds. During ballistic free-fall
                # far from braking, briefly pause Landing Guidance, execute one clean native warp_to
                # to T-35s before braking, then hand back to MechJeb for alignment & touchdown.
                h_eff = min(radar_m, mean_alt_m - target_alt_m)
                t_brake = _time_to_braking_burn(v, body, h_eff, vspd, hspd)
                if t_brake > 50.0 and v.orbit.periapsis_altitude < 0.0:
                    warp_s = t_brake - 35.0
                    log.info(
                        "Suborbital coast warp %.0fs to braking window (Radar %.0f m, est. braking in %.0fs).",
                        warp_s,
                        radar_m,
                        t_brake,
                    )
                    lg.enabled = False
                    v.control.throttle = 0.0
                    v.control.sas = True
                    time.sleep(0.5)
                    warp.warp_to(ctx, ctx.sc.ut + warp_s, label="braking burn")
                    _engage_landing(lg, body, lat, lon)
                    last_phase = ""
                    time.sleep(0.5)
                    continue
                warp.stop(ctx)
            else:
                warp.stop(ctx)

            if deploy_gears and not gears_commanded and status_l.startswith(("braking", "final", "killing")):
                t_ground = radar_m / max(1.0, -vspd) if vspd < -1.0 else 999.0
                if t_ground <= 25.0 or radar_m < 2500.0:
                    v.control.gear = True
                    gears_commanded = True
                    log.info("Deployed landing legs at %.0f m radar.", radar_m)

            if not saved_thrust_limits and status_l.startswith(("killing", "final")):
                saved_thrust_limits = _cap_local_twr(v, body, max_twr=5.0)

            if phase != last_phase or (now - last_info) >= 15.0:
                log.info(
                    "Landing [%s]: Radar %.0f m | Vspd %+.1f m/s | Hspd %.1f m/s",
                    status_clean,
                    radar_m,
                    vspd,
                    hspd,
                )
                last_phase = phase
                last_info = now
                last_debug = now
            elif (now - last_debug) >= 2.0:
                ec, ec_max = ctx.ec()
                sig = v.comms.signal_strength * 100.0
                log.debug(
                    "Radar %7.1f m | Vspd %+6.1f m/s | Hspd %5.1f m/s | EC %4.0f/%.0f | Sig %3.0f%% | %s",
                    radar_m,
                    vspd,
                    hspd,
                    ec,
                    ec_max,
                    sig,
                    status_clean,
                )
                last_debug = now

            if sit in ("landed", "splashed"):
                warp.stop(ctx)
                v.control.throttle = 0.0
                lg.enabled = False
                v.control.sas = True
                log.info(
                    "Touchdown on %s at (lat=%+.2f, lon=%+.2f, alt=%.0f m).",
                    body.name,
                    fl.latitude,
                    fl.longitude,
                    fl.mean_altitude,
                )
                return wait_until_settled(ctx, hold_sec=4.0)

            if not lg.enabled and radar_m > 50.0:
                warp.stop(ctx)
                return Failed(reason=f"Landing Guidance disengaged at {radar_m:.1f} m ({status}).")

            time.sleep(0.5)
    except KeyboardInterrupt:
        log.warning("KeyboardInterrupt — aborting MechJeb autoland and cutting throttle.")
        try:
            warp.stop(ctx)
            lg.abort_autoland()
            ctx.vessel.control.throttle = 0.0
        except Exception:
            pass
        raise
    finally:
        _restore_thrust_limits(saved_thrust_limits)
        warp.stop(ctx)
