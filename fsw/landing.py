"""Thin MechJeb Landing Guidance wrapper, flat-site lookup, settle check, and airless liftoff."""

from __future__ import annotations

import math
import time

from .connection import FlightContext
from .log import get_logger, play_jingle
from .maneuver import circularize, clear_nodes, set_smart_ass
from .outcomes import BurnedOut, Failed, Ok, Outcome, Tipped
from .recorder import record_event, record_sample
from .reentry import _is_chute_cut, arm_parachutes

log = get_logger("landing")


_RELIEF_SCORE_PER_M = 0.002  # 1.0 deg slope-equivalent penalty per 500 m of surrounding terrain rise.


def site_slope_deg(body, lat: float, lon: float) -> float:
    """Estimate local surface slope (degrees) around (lat, lon) on any celestial body."""
    r = body.equatorial_radius
    d = 0.05
    step_m = 2.0 * d * (math.pi / 180.0) * r
    cos_lat = max(0.1, math.cos(math.radians(lat)))
    dh_lat = (body.surface_height(lat + d, lon) - body.surface_height(lat - d, lon)) / step_m
    dh_lon = (body.surface_height(lat, lon + d) - body.surface_height(lat, lon - d)) / (step_m * cos_lat)
    return math.degrees(math.atan(math.sqrt(dh_lat ** 2 + dh_lon ** 2)))


def site_relief_m(body, lat: float, lon: float, ring_deg: float = 3.0) -> float:
    """Return max positive terrain rise (m) above (lat, lon) across an 8-point ±ring_deg stencil."""
    if ring_deg <= 0.0:
        return 0.0
    h_site = float(body.surface_height(lat, lon))
    cos_lat = max(0.15, math.cos(math.radians(lat)))
    d_lat = float(ring_deg)
    d_lon = d_lat / cos_lat
    max_rise = 0.0
    for s_lat in (-1.0, 0.0, 1.0):
        for s_lon in (-1.0, 0.0, 1.0):
            if s_lat == 0.0 and s_lon == 0.0:
                continue
            n_lat = max(-89.9, min(89.9, lat + s_lat * d_lat))
            n_lon = ((lon + s_lon * d_lon + 180.0) % 360.0) - 180.0
            rise = float(body.surface_height(n_lat, n_lon)) - h_site
            if rise > max_rise:
                max_rise = rise
    return max_rise


def pick_flat_site(
    ctx: FlightContext,
    biome: str | None = None,
    exclude_biomes: tuple[str, ...] = (),
    prefer_parent_facing: bool = True,
    min_parent_elevation_deg: float = 15.0,
    daylight: str = "prefer",
    max_slope_deg: float = 5.0,
    max_lat: float = 12.0,
    relief_ring_deg: float = 3.0,
) -> tuple[float, float]:
    """Pick a verified-flat, rim-clear landing site with geometric comms and daylight policy."""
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

    def search(require_sun: bool, exact_biome: bool) -> tuple[bool, float, float, float, float, float, str] | None:
        best: tuple[bool, float, float, float, float, float, str] | None = None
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
                    if exact_biome and bl != want_biome:
                        continue
                    if not exact_biome and want_biome not in bl:
                        continue
                if any(e in bl for e in excl):
                    continue
                max_slope = max(
                    site_slope_deg(body, lat, lon),
                    site_slope_deg(body, lat + 0.1, lon),
                    site_slope_deg(body, lat - 0.1, lon),
                    site_slope_deg(body, lat, lon + 0.1),
                    site_slope_deg(body, lat, lon - 0.1),
                )
                over_slope = max_slope > max_slope_deg
                base_score = max_slope + 0.04 * abs(lat)
                if best is not None:
                    if over_slope and not best[0]:
                        continue
                    if over_slope == best[0] and base_score >= best[1]:
                        continue
                relief_m = 0.0 if over_slope else site_relief_m(body, lat, lon, ring_deg=relief_ring_deg)
                score = base_score + _RELIEF_SCORE_PER_M * relief_m
                cand = (over_slope, score, max_slope, relief_m, lat, lon, bname)
                if best is None or cand[:2] < best[:2]:
                    best = cand
        return best

    def search_best(require_sun: bool):
        if want_biome:
            exact = search(require_sun=require_sun, exact_biome=True)
            if exact is not None:
                return exact
        return search(require_sun=require_sun, exact_biome=False)

    mode = daylight.lower()
    if mode not in ("prefer", "require", "any"):
        raise ValueError(f"Invalid daylight policy '{daylight}'. Use 'prefer', 'require', or 'any'.")

    if mode == "any":
        picked = search_best(require_sun=False)
    else:
        picked = search_best(require_sun=True)
        if mode == "require":
            if picked is None or picked[0]:
                raise RuntimeError(
                    f"No sunlit site on {body.name} (biome={biome or 'any'}) with slope <= {max_slope_deg:.1f} deg."
                )
        elif picked is None or picked[0]:
            night_pick = search_best(require_sun=False)
            if picked is None or (night_pick is not None and night_pick[2] < picked[2]):
                log.warning("No sunlit site on %s <= %.1f deg slope — using night site.", body.name, max_slope_deg)
                picked = night_pick

    if picked is None:
        raise RuntimeError(f"No matching landing site found on {body.name} (biome={biome}, exclude={exclude_biomes}).")

    _, _, max_slope, relief_m, lat, lon, bname = picked
    sun_ang = abs(((lon - s_lon + 180.0) % 360.0) - 180.0)
    light = "sunlit" if sun_ang <= 75.0 else "night"
    log.info(
        "Selected '%s' on %s (lat=%+.1f, lon=%+.1f, slope=%.1f deg, relief=+%.0f m, %s).",
        bname,
        body.name,
        lat,
        lon,
        max_slope,
        relief_m,
        light,
    )
    return lat, lon


def wait_until_settled(ctx: FlightContext, hold_sec: float = 4.0, timeout_sec: float = 30.0) -> Outcome:
    """Confirm vessel is landed, stationary, and upright."""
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


def land_on_body(
    ctx: FlightContext,
    lat: float | None = None,
    lon: float | None = None,
    touchdown_speed: float = 0.5,
    deploy_gears: bool = True,
    deploy_chutes: bool = False,
    use_rcs: bool = False,
    autowarp: bool = True,
    wait_comms: bool = True,
    *,
    chute_part: str | None = None,
    chute_max_alt_km: float = 12.0,
    chute_max_speed_ms: float = 450.0,
) -> Outcome:
    """Execute an automated powered landing via MechJeb Landing Guidance (MechJeb owns warp & gears)."""
    if wait_comms:
        ctx.wait_for_comms()

    v = ctx.vessel
    body = v.orbit.body
    lg = ctx.mj.landing_guidance

    lg.enabled = False
    lg.touchdown_speed = touchdown_speed
    lg.deploy_gears = deploy_gears
    lg.deploy_chutes = deploy_chutes
    lg.autowarp = autowarp and getattr(ctx, "autowarp", True)
    lg.rcs_adjustment = False
    if use_rcs:
        v.control.rcs = True

    if lat is not None and lon is not None:
        log.info("Landing on %s at (lat=%+.2f, lon=%+.2f), touchdown %.1f m/s.", body.name, lat, lon, touchdown_speed)
        lg.set_target(body, lat, lon)
        lg.land_at_target()
    else:
        log.info("Landing somewhere on %s, touchdown %.1f m/s.", body.name, touchdown_speed)
        lg.land_somewhere()

    last_phase = ""
    last_info = 0.0
    last_debug = 0.0
    gears_forced = False
    chutes_armed = chute_part is None
    last_chute_try: float | None = None
    srf_frame = body.reference_frame
    record_sample(ctx, "landing", force=True, srf_frame=srf_frame)
    record_event(ctx, "landing", f"Landing Start ({body.name})", srf_frame=srf_frame)

    try:
        while True:
            v = ctx.vessel
            sit = v.situation.name
            fl = v.flight(srf_frame)
            radar_m = fl.surface_altitude
            vspd = fl.vertical_speed
            hspd = fl.horizontal_speed
            status = " | ".join(line.strip() for line in lg.status.splitlines() if line.strip())
            phase = status.split(":", 1)[0].split(" of about ", 1)[0].split(" | ", 1)[0].strip()
            now = time.monotonic()

            if not chutes_armed and chute_part is not None:
                alt_km = fl.mean_altitude / 1000.0
                spd = fl.speed
                if (
                    alt_km <= chute_max_alt_km
                    and spd < chute_max_speed_ms
                    and vspd < 0.0
                    and (last_chute_try is None or (now - last_chute_try) >= 2.0)
                ):
                    last_chute_try = now
                    log.info(
                        "Arming '%s' landing chute(s) at %.1f km (%.0f m/s, Vspd %+.1f m/s).",
                        chute_part,
                        alt_km,
                        spd,
                        vspd,
                    )
                    arm_parachutes(ctx, part_name=chute_part)
                    matching = [
                        c
                        for c in getattr(v.parts, "parachutes", ()) or ()
                        if c.part.name == chute_part and not _is_chute_cut(c)
                    ]
                    if not matching or all(c.armed or c.deployed for c in matching):
                        chutes_armed = True

            if deploy_gears and not gears_forced and radar_m < 250.0 and vspd < 0.0:
                gears_forced = True
                log.info("Deploying landing legs at %.0f m radar (Gear action group).", radar_m)
                try:
                    v.control.gear = True
                except Exception:
                    pass
                for leg in v.parts.legs:
                    try:
                        if leg.deployable and not leg.deployed:
                            leg.deployed = True
                    except Exception:
                        pass

            record_sample(ctx, "landing", srf_frame=srf_frame)

            if phase != last_phase or (now - last_info) >= 15.0:
                log.info("Landing [%s]: Radar %.0f m | Vspd %+.1f m/s | Hspd %.1f m/s", status, radar_m, vspd, hspd)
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
                    status,
                )
                last_debug = now

            if sit in ("landed", "splashed"):
                v.control.throttle = 0.0
                lg.enabled = False
                v.control.sas = True
                play_jingle("touchdown")
                log.info("Touchdown on %s (lat=%+.2f, lon=%+.2f, alt=%.0f m).", body.name, fl.latitude, fl.longitude, fl.mean_altitude)
                record_sample(ctx, "surface", force=True, srf_frame=srf_frame)
                record_event(ctx, "surface", f"Touchdown ({body.name})", srf_frame=srf_frame)
                return wait_until_settled(ctx, hold_sec=4.0)

            if not lg.enabled and radar_m > 50.0:
                return Failed(reason=f"Landing Guidance disengaged at {radar_m:.1f} m ({status}).")

            time.sleep(0.5)
    except KeyboardInterrupt:
        log.warning("KeyboardInterrupt — aborting MechJeb autoland and cutting throttle.")
        try:
            lg.abort_autoland()
            ctx.vessel.control.throttle = 0.0
        except Exception:
            pass
        raise
    finally:
        if use_rcs:
            try:
                ctx.vessel.control.rcs = False
            except Exception:
                pass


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
    target_alt_km: float = 30.0,
    heading_deg: float = 90.0,
    min_pitch_deg: float = 45.0,
    stage_on_liftoff: bool = False,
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
        return Tipped(pitch_deg=fl.pitch, detail="Vessel tipped on surface.")

    if stage_on_liftoff:
        _set_surface_attitude(ctx, heading_deg, 88.0, 0.0)
        v.control.throttle = 0.7
        v.control.activate_next_stage()
        log.info("Fire-in-the-Hole liftoff: staged + throttle 70%% simultaneously (pitch 88 deg).")
        last_cmd_pitch = 88.0
    else:
        _set_surface_attitude(ctx, heading_deg, 85.0, 0.0)
        time.sleep(0.5)
        v.control.throttle = 0.7
        last_cmd_pitch = 85.0
    body_frame = body.reference_frame
    record_sample(ctx, "ascent", force=True, srf_frame=body_frame)
    record_event(ctx, "ascent", f"Liftoff ({body.name})", srf_frame=body_frame)

    airborne = False
    target_m = target_alt_km * 1000.0
    start_alt_km = fl.mean_altitude / 1000.0
    dry_since: float | None = None

    try:
        while v.orbit.eccentricity < 1.0 and v.orbit.apoapsis_altitude < target_m:
            fl = v.flight(srf)
            radar = fl.surface_altitude
            ap_km = v.orbit.apoapsis_altitude / 1000.0
            now = time.monotonic()

            record_sample(ctx, "ascent", srf_frame=body_frame)

            if v.thrust < 0.1:
                if dry_since is None:
                    dry_since = now
                elif (now - dry_since) >= 2.0:
                    return BurnedOut(detail=f"Ascent burnout at Ap {ap_km:.1f} km")
            else:
                dry_since = None

            if not airborne and radar > 50.0:
                airborne = True
                v.control.gear = False
                for leg in v.parts.legs:
                    try:
                        if leg.deployable and leg.deployed:
                            leg.deployed = False
                    except Exception:
                        pass
                v.control.throttle = 1.0

            if airborne:
                progress = max(0.0, min(1.0, (ap_km - start_alt_km) / max(1.0, target_alt_km - start_alt_km)))
                cmd_pitch = max(10.0, 80.0 - 70.0 * (progress ** 0.65))
                if abs(cmd_pitch - last_cmd_pitch) >= 1.5:
                    _set_surface_attitude(ctx, heading_deg, cmd_pitch, 0.0)
                    last_cmd_pitch = cmd_pitch
            time.sleep(0.15)
    finally:
        v.control.throttle = 0.0
        set_smart_ass(ctx, "off")
        v.control.sas = True

    log.info("MECO -> %s", ctx.status_line())
    record_sample(ctx, "coast", force=True, srf_frame=body_frame)
    record_event(ctx, "coast", f"Liftoff MECO ({body.name})", srf_frame=body_frame)
    time.sleep(0.5)
    res = circularize(ctx, time_ref="apoapsis", execute=True, wait_comms=True)
    clear_nodes(ctx)
    if not isinstance(res, Ok):
        return res
    if ctx.vessel.orbit.periapsis_altitude <= min(10_000.0, target_m * 0.5):
        return Failed(reason=f"Periapsis too low after circularization ({ctx.status_line()}).")
    return Ok(detail=ctx.status_line())
