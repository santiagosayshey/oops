"""Helios FT-1 — Maiden Orbital SSTO Flight Test & Optional Hestia 1 SSOneYear Crew Return.

Single-vessel Mk2/Big-S twin-SCIMITAR orbital crew SSTO (SPH/Helios 1, 44 parts, 6 seats + MK2 Drone Core):
  1. preflight: enforce uncrewed Hardcore maiden launch, stow bays/docking shield, set SCIMITARs AirBreathing,
     start LFO Fuel Cells.
  2. takeoff: KSC Runway 09 autonomous takeoff & climb to 1,500 m via MechJeb Aircraft Autopilot
     (Smart A.S.S. ground roll, 92 m/s rotation, 12 deg pitch-up tail-strike guard).
  3. ssto_ascent: MechJeb Smart A.S.S. Surface pitch schedule (3 deg transonic punch -> 11 deg climb ->
     4.5 deg Mach 5.2 airbreathing speedrun -> simultaneous ClosedCycle switchover -> 85 km Ap MECO ->
     coast out of atmo -> 85 km LKO circularize).
  4. hestia_rendezvous: match planes & rendezvous 150 m off Hestia 1, open dorsal Mk2 Clamp-O-Tron,
     pause for operator docking-port selection, hard dock (0.35 m/s), safe SCIMITARs & Fuel Cells,
     and pause for refueling / lab science / optional SSOneYear crew boarding + manual dorsal undock.
  5. undock_and_deorbit: verify solo Helios 1, restore root control, close shield/bay, restart Fuel Cells &
     ClosedCycle SCIMITARs, warp to KSC deorbit window, verify comms & retrograde alignment, and execute
     Trajectories Horizon-profile single-pass deorbit burn to ~-72.5 deg lon (Pe <= 30 km fallback).
  6. reentry: warp to 72 km interface, fly 30 deg nose-up lifting reentry (Stock SAS stability_assist
     handoff at 56 km if uncrewed to ride through plasmaBlackout; Smart A.S.S. Surface if crewed),
     thermal-gated airbrake trim (< 10 km, < Mach 1.8, < 900 K), and glide down to <= 3.5 km subsonic.
  7. ksc_approach: select ksc_09 (nominal west approach) or ksc_27 (east overshoot), align approach gate,
     and autoland on KSC Runway (78 m/s approach, 58 m/s touchdown) ready for 100% recovery.

Instant pilot takeover: tap T (SAS) in KSP during atmospheric flight (when comms or crew are active) to release
autopilots immediately.
"""

from __future__ import annotations

import math
from pathlib import Path
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fsw import (
    BurnedOut,
    Failed,
    Mission,
    Ok,
    Outcome,
    check_pilot_takeover,
    clear_nodes,
    disarm_aircraft,
    dock_with_target,
    execute_next_node,
    find_vessel_in_soi,
    record_event,
    record_sample,
    set_smart_ass,
    warp_to,
)
from fsw.log import get_logger

log = get_logger("helios_ft_1")

SCIMITAR_PART = "nfa-multimodal-125-1"
FUEL_CELL_PART = "FuelCell"
DOCK_PORT_PART = "mk2DockingPort"
DRONE_CORE_PART = "mk2DroneCore"
EXPECTED_PARTS = 44

KSC_LAT_DEG = -0.0486
KSC_LON_DEG = -74.5577
DEORBIT_TARGET_LON_DEG = -72.5
LKO_TARGET_AP_M = 85_000.0
ATMO_EXIT_ALT_M = 70_500.0
THERMAL_PITCH_TRIGGER_K = 2100.0
AIRBRAKE_MAX_MACH = 2.2
AIRBRAKE_MAX_SKIN_K = 900.0


def _configure_systems(
    vessel,
    *,
    engine_mode: str | None = None,
    fuel_cells: bool | None = None,
    docking_shield: bool | None = None,
    activate_engines: bool | None = None,
) -> dict[str, float]:
    """Configure SCIMITAR modes/state, LFO Fuel Cells, and Mk2 docking shield; return resource summary."""
    scimitars = [
        eng
        for eng in vessel.parts.engines
        if eng.part.name == SCIMITAR_PART or (eng.has_modes and "AirBreathing" in eng.modes)
    ]
    if engine_mode is not None or activate_engines is not None:
        # Tight loop with zero sleeps so both engines always switch/arm symmetrically.
        for eng in scimitars:
            if eng.has_modes:
                eng.auto_mode_switch = False
                if engine_mode is not None and eng.mode != engine_mode:
                    if engine_mode in eng.modes:
                        eng.mode = engine_mode
                    else:
                        eng.toggle_mode()
            if activate_engines is True and not eng.active:
                eng.active = True
            elif activate_engines is False and eng.active:
                eng.active = False
        if engine_mode is not None or activate_engines is not None:
            log.info(
                "SCIMITAR x%d configured (mode=%s, active=%d/%d).",
                len(scimitars),
                engine_mode or (scimitars[0].mode if scimitars else "-"),
                sum(1 for e in scimitars if e.active),
                len(scimitars),
            )

    if fuel_cells is not None:
        toggled = 0
        for part in vessel.parts.with_name(FUEL_CELL_PART):
            rc = part.resource_converter
            if rc is None:
                continue
            for idx in range(rc.count):
                # Start/stop ONLY the LFO Fuel Cell converter (skip LH2O converter index 1 and cabin recyclers).
                if "LiquidFuel" not in rc.inputs(idx):
                    continue
                is_on = rc.active(idx)
                if fuel_cells and not is_on:
                    rc.start(idx)
                    toggled += 1
                elif not fuel_cells and is_on:
                    rc.stop(idx)
                    toggled += 1
        log.info("LFO Fuel Cells %s (%d converter(s) updated).", "ON" if fuel_cells else "OFF", toggled)

    if docking_shield is not None:
        for part in vessel.parts.with_name(DOCK_PORT_PART):
            dp = part.docking_port
            if dp is None or not dp.has_shield:
                continue
            if dp.state.name == "docked":
                continue
            if dp.shielded != docking_shield:
                dp.shielded = docking_shield
                log.info("Mk2 Clamp-O-Tron shield %s.", "CLOSED" if docking_shield else "OPENED")

    res = vessel.resources
    return {
        "lf": float(res.amount("LiquidFuel")),
        "ox": float(res.amount("Oxidizer")),
        "mp": float(res.amount("MonoPropellant")),
        "ec": float(res.amount("ElectricCharge")),
    }


def _fly_ssto_ascent(ctx, craft, mission) -> Outcome:
    """Fly Mach 5.2 airbreathing speedrun -> simultaneous ClosedCycle rocket climb -> 85 km Ap -> LKO circularize."""
    if mission.dry_run:
        log.info("Dry-run: skipping SSTO ascent.")
        return Ok(detail="dry-run")

    v = ctx.vessel
    srf_frame = v.orbit.body.reference_frame
    fl = v.flight(srf_frame)

    if fl.mean_altitude >= ATMO_EXIT_ALT_M and v.orbit.periapsis_altitude >= 75_000.0:
        log.info("Already in stable LKO -> %s", ctx.status_line())
        return Ok(detail="already in LKO")

    disarm_aircraft(ctx, cut_throttle=False)
    v.control.sas = False
    v.control.brakes = False
    v.control.gear = False
    v.control.abort = False
    time.sleep(0.15)

    scimitars = [
        eng
        for eng in v.parts.engines
        if eng.part.name == SCIMITAR_PART or (eng.has_modes and "AirBreathing" in eng.modes)
    ]
    if not scimitars:
        return Failed(reason="No SCIMITAR multimodal engines found on active vessel.")

    closed_cycle = any(e.mode == "ClosedCycle" for e in scimitars) or fl.mean_altitude >= 25_000.0
    _configure_systems(
        v,
        engine_mode="ClosedCycle" if closed_cycle else "AirBreathing",
        fuel_cells=True,
        docking_shield=True,
        activate_engines=True,
    )

    sa = ctx.mj.smart_ass
    meco_done = v.orbit.apoapsis_altitude >= LKO_TARGET_AP_M
    transonic_logged = fl.mach >= 1.0
    hypersonic_logged = fl.mach >= 5.0
    thermal_bumped = False
    last_sa_cmd: tuple[str, float] | None = None
    last_temp_check = 0.0
    max_skin_k = 0.0
    peak_ascent_skin_k = 0.0
    last_debug = 0.0
    parts_cache = list(v.parts.all)

    def _apply_sa(mode_key: str, pitch_deg: float = 0.0) -> None:
        nonlocal last_sa_cmd
        cmd = (mode_key, round(pitch_deg, 1))
        if cmd == last_sa_cmd:
            return
        if mode_key == "surface":
            sa.interface_mode = ctx.mj.SmartASSInterfaceMode.surface
            sa.surface_heading = 90.0
            sa.surface_pitch = pitch_deg
            sa.surface_roll = 0.0
            sa.force_pitch = True
            sa.force_yaw = True
            sa.force_roll = True
            sa.autopilot_mode = ctx.mj.SmartASSAutopilotMode.surface
            sa.update(False)
        else:
            sa.interface_mode = ctx.mj.SmartASSInterfaceMode.orbital
            sa.autopilot_mode = ctx.mj.SmartASSAutopilotMode.prograde
            sa.update(False)
        last_sa_cmd = cmd

    if not meco_done:
        v.control.throttle = 1.0
    else:
        v.control.throttle = 0.0
        _apply_sa("prograde")

    record_sample(ctx, "ssto_ascent", kind="aircraft", force=True, srf_frame=srf_frame)
    log.info("SSTO ascent engaged under MechJeb Smart A.S.S. Surface (heading 090 deg, target Ap 85 km).")

    while True:
        if check_pilot_takeover(ctx, expect_autopilot=False, wait_fn=mission.wait_for_player):
            v = ctx.vessel
            fl = v.flight(srf_frame)
            v.control.sas = False
            v.control.abort = False
            time.sleep(0.15)
            last_sa_cmd = None
            parts_cache = list(v.parts.all)
            scimitars = [
                eng
                for eng in v.parts.engines
                if eng.part.name == SCIMITAR_PART or (eng.has_modes and "AirBreathing" in eng.modes)
            ]
            closed_cycle = any(e.mode == "ClosedCycle" for e in scimitars)
            meco_done = meco_done or (v.orbit.apoapsis_altitude >= LKO_TARGET_AP_M)
            if fl.mean_altitude >= ATMO_EXIT_ALT_M and v.orbit.apoapsis_altitude >= LKO_TARGET_AP_M:
                break
            v.control.throttle = 0.0 if meco_done else 1.0
            log.info("Resuming automated SSTO ascent (meco=%s, closed_cycle=%s).", meco_done, closed_cycle)
            continue

        v = ctx.vessel
        fl = v.flight(srf_frame)
        att = v.flight()
        alt_m = fl.mean_altitude
        mach = fl.mach
        ap_m = v.orbit.apoapsis_altitude
        now = time.monotonic()

        if (now - last_temp_check) >= 1.0:
            try:
                max_skin_k = max((p.skin_temperature for p in parts_cache), default=0.0)
                peak_ascent_skin_k = max(peak_ascent_skin_k, max_skin_k)
            except Exception:
                pass
            last_temp_check = now

        if not transonic_logged and mach >= 1.0:
            transonic_logged = True
            record_event(ctx, "ssto_ascent", "Transonic", kind="aircraft", srf_frame=srf_frame)
            log.info("Transonic (Mach %.2f, Alt %.1f km, Spd %.0f m/s).", mach, alt_m / 1000.0, fl.speed)

        if not hypersonic_logged and mach >= 5.0:
            hypersonic_logged = True
            record_event(ctx, "ssto_ascent", "Hypersonic", kind="aircraft", srf_frame=srf_frame)
            log.info("Hypersonic (Mach %.2f, Alt %.1f km, Spd %.0f m/s).", mach, alt_m / 1000.0, fl.speed)

        if not meco_done:
            if not closed_cycle:
                thrust_kn = sum(e.thrust for e in scimitars) / 1000.0
                flameout = any(e.flameout for e in scimitars)
                switch_reason: str | None = None
                if mach >= 5.2:
                    switch_reason = f"Mach {mach:.2f} >= 5.20"
                elif alt_m >= 21_500.0 and thrust_kn < 75.0:
                    switch_reason = f"Alt {alt_m / 1000.0:.1f} km thrust decay ({thrust_kn:.0f} kN < 75 kN)"
                elif flameout:
                    switch_reason = "SCIMITAR airbreathing flameout"
                elif alt_m >= 25_000.0:
                    switch_reason = f"Alt {alt_m / 1000.0:.1f} km >= 25.0 km"

                if switch_reason is not None:
                    # Tight 2-RPC direct switch so both SCIMITARs flip in the same physics tick.
                    for e in scimitars:
                        e.mode = "ClosedCycle"
                    closed_cycle = True
                    record_event(ctx, "ssto_ascent", "ClosedCycle", kind="aircraft", srf_frame=srf_frame)
                    log.info(
                        "Simultaneous ClosedCycle switchover (%s) | Alt %.1f km | Mach %.2f | LF %.0f / Ox %.0f.",
                        switch_reason,
                        alt_m / 1000.0,
                        mach,
                        v.resources.amount("LiquidFuel"),
                        v.resources.amount("Oxidizer"),
                    )
                else:
                    if mach < 1.3:
                        target_pitch = 3.0
                    elif alt_m < 15_000.0:
                        target_pitch = 11.0
                    else:
                        target_pitch = 4.5
                        if max_skin_k > THERMAL_PITCH_TRIGGER_K:
                            target_pitch += 3.0
                            if not thermal_bumped:
                                thermal_bumped = True
                                log.warning(
                                    "Peak skin temp %.0f K > %.0f K — bumping ascent pitch +3 deg to %.1f deg.",
                                    max_skin_k,
                                    THERMAL_PITCH_TRIGGER_K,
                                    target_pitch,
                                )
                        elif thermal_bumped and max_skin_k < THERMAL_PITCH_TRIGGER_K - 120.0:
                            thermal_bumped = False
                    _apply_sa("surface", target_pitch)
                    v.control.throttle = 1.0

            if closed_cycle:
                if v.resources.amount("Oxidizer") <= 0.1 or v.resources.amount("LiquidFuel") <= 0.1:
                    v.control.throttle = 0.0
                    set_smart_ass(ctx, "prograde")
                    return BurnedOut(
                        detail=f"Propellant depleted during ClosedCycle ascent (Ap {ap_m / 1000.0:.1f} km, Alt {alt_m / 1000.0:.1f} km)."
                    )
                if alt_m < 38_000.0:
                    _apply_sa("surface", 22.0)
                elif alt_m < 52_000.0:
                    _apply_sa("surface", 15.0)
                else:
                    _apply_sa("prograde")
                v.control.throttle = 1.0

                if ap_m >= LKO_TARGET_AP_M:
                    v.control.throttle = 0.0
                    meco_done = True
                    _apply_sa("prograde")
                    record_sample(ctx, "ssto_coast", kind="aircraft", force=True, srf_frame=srf_frame)
                    record_event(ctx, "ssto_ascent", "MECO", kind="aircraft", srf_frame=srf_frame)
                    log.info(
                        "MECO: Ap %.1f km | Alt %.1f km | Peak skin %.0f K | LF %.0f / Ox %.0f — coasting out of atmo.",
                        ap_m / 1000.0,
                        alt_m / 1000.0,
                        peak_ascent_skin_k,
                        v.resources.amount("LiquidFuel"),
                        v.resources.amount("Oxidizer"),
                    )
        else:
            _apply_sa("prograde")
            ox_rem = v.resources.amount("Oxidizer")
            lf_rem = v.resources.amount("LiquidFuel")
            if ox_rem <= 2.0 or lf_rem <= 2.0 or ap_m >= LKO_TARGET_AP_M:
                v.control.throttle = 0.0
            elif ap_m < 82_000.0:
                v.control.throttle = 0.35

            if fl.vertical_speed < -5.0 and ap_m < ATMO_EXIT_ALT_M:
                v.control.throttle = 0.0
                set_smart_ass(ctx, "off")
                return BurnedOut(
                    detail=f"Suborbital coast peaked inside atmosphere (Ap {ap_m / 1000.0:.1f} km, VS {fl.vertical_speed:+.1f} m/s, Ox {ox_rem:.1f})."
                )

            if alt_m >= ATMO_EXIT_ALT_M:
                v.control.throttle = 0.0
                break

        record_sample(ctx, "ssto_coast" if meco_done else "ssto_ascent", kind="aircraft", srf_frame=srf_frame)
        if (now - last_debug) >= 2.0:
            log.debug(
                "SSTO: Alt %.1f km | Mach %.2f | Spd %.0f m/s | Pitch %+.1f deg | Ap %.1f km | Skin %.0f K | Mode=%s",
                alt_m / 1000.0,
                mach,
                fl.speed,
                att.pitch,
                ap_m / 1000.0,
                max_skin_k,
                "ClosedCycle" if closed_cycle else "AirBreathing",
            )
            last_debug = now
        time.sleep(0.15)

    v.control.throttle = 0.0
    set_smart_ass(ctx, "off")
    log.info("Cleared atmosphere (Alt %.1f km, Ap %.1f km) — circularizing at Apoapsis.", fl.mean_altitude / 1000.0, v.orbit.apoapsis_altitude / 1000.0)
    res = craft.circularize(at="apoapsis")
    if not isinstance(res, Ok):
        return res
    record_sample(ctx, "lko_orbit", kind="aircraft", force=True, srf_frame=srf_frame)
    record_event(ctx, "lko_orbit", "LKO Circularized", kind="aircraft", srf_frame=srf_frame)
    return Ok(detail=ctx.status_line())


def _trajectories_reentry(ctx, craft, mission, stage: str) -> Outcome:
    """Execute Trajectories-guided KSC deorbit burn (`stage='deorbit'`) or lifting reentry (`stage='reentry'`)."""
    if mission.dry_run:
        log.info("Dry-run: skipping %s.", stage)
        return Ok(detail="dry-run")

    v = ctx.vessel
    kerbin = v.orbit.body
    srf_frame = kerbin.reference_frame

    if stage == "deorbit":
        # Compute altitude-adjusted KSC deorbit longitude window: +90..+115 E at 150 km, +102..+127 E at 85 km.
        alt_km = max(75.0, min(200.0, v.flight(srf_frame).mean_altitude / 1000.0))
        win_start_lon = 102.0 - (alt_km - 85.0) * (12.0 / 65.0)
        win_width_deg = 25.0

        for _ in range(4):
            lon_now = v.flight(srf_frame).longitude
            if ((lon_now - win_start_lon) % 360.0) <= win_width_deg:
                break
            dlon = (win_start_lon - lon_now) % 360.0
            orb_deg_s = 360.0 / max(600.0, float(v.orbit.period))
            rot_deg_s = math.degrees(float(kerbin.rotational_speed))
            gt_deg_s = max(0.05, orb_deg_s - rot_deg_s)
            dt_s = dlon / gt_deg_s
            if dt_s > 40.0:
                warp_to(ctx, ctx.sc.ut + dt_s, lead_s=30.0, label="KSC deorbit window")
            else:
                break

        while True:
            lon_now = v.flight(srf_frame).longitude
            if ((lon_now - win_start_lon) % 360.0) <= win_width_deg:
                break
            time.sleep(0.5)

        craft.stop_warp()
        ctx.wait_for_comms()

        tr = getattr(ctx.conn, "trajectories", None)
        use_traj = bool(tr is not None and tr.available)
        if use_traj:
            dp = tr.descent_profile
            hz_mode = tr.DescentProfileMode.horizon
            dp.entry.mode = hz_mode
            dp.entry.angle = 30.0
            dp.high_altitude.mode = hz_mode
            dp.high_altitude.angle = 25.0
            dp.low_altitude.mode = hz_mode
            dp.low_altitude.angle = 15.0
            dp.final_approach.mode = hz_mode
            dp.final_approach.angle = 5.0
            tr.always_update = True
            try:
                ksc_pos = kerbin.surface_position(KSC_LAT_DEG, KSC_LON_DEG, srf_frame)
                tr.set_target(srf_frame, ksc_pos, kerbin)
            except Exception:
                pass
            log.info(
                "Trajectories configured post-warp (Horizon 30/25/15/5 deg, always_update=True, target lon %.1f deg).",
                DEORBIT_TARGET_LON_DEG,
            )
        else:
            log.warning("KRPC.Trajectories unavailable — using Pe <= 30 km deorbit fallback.")

        log.info(
            "In KSC deorbit window (lon %+.1f deg, window [%+.1f, %+.1f] deg) — aligning retrograde.",
            v.flight(srf_frame).longitude,
            win_start_lon,
            win_start_lon + win_width_deg,
        )

        v.control.sas = False
        time.sleep(0.15)
        v.control.rcs = True
        ctx.mj.smart_ass.interface_mode = ctx.mj.SmartASSInterfaceMode.orbital
        set_smart_ass(ctx, "retrograde")
        orb_frame = kerbin.non_rotating_reference_frame
        t_align = time.monotonic()
        align_err = 180.0
        while (time.monotonic() - t_align) < 45.0:
            orb_fl = v.flight(orb_frame)
            dot = max(-1.0, min(1.0, sum(a * b for a, b in zip(orb_fl.direction, orb_fl.retrograde))))
            align_err = math.degrees(math.acos(dot))
            if align_err <= 10.0:
                break
            time.sleep(0.2)

        if align_err > 10.0:
            v.control.throttle = 0.0
            if use_traj:
                tr.always_update = False
            set_smart_ass(ctx, "off")
            return Failed(reason=f"Retrograde alignment did not converge ({align_err:.1f} deg > 10 deg after 45 s).")

        record_event(ctx, "deorbit", "Deorbit Burn", kind="aircraft", srf_frame=srf_frame)
        last_log = 0.0
        last_align_warn = 0.0
        final_imp_lon: float | None = None
        final_imp_lat: float | None = None
        try:
            while True:
                v = ctx.vessel
                pe_km = v.orbit.periapsis_altitude / 1000.0
                imp_lon: float | None = None
                imp_lat: float | None = None
                err_east: float | None = None
                single_pass = False

                if v.resources.amount("Oxidizer") <= 0.1 or v.resources.amount("LiquidFuel") <= 0.1:
                    v.control.throttle = 0.0
                    return BurnedOut(detail=f"Propellant depleted during deorbit burn (Pe {pe_km:.1f} km).")

                orb_fl = v.flight(orb_frame)
                dot = max(-1.0, min(1.0, sum(a * b for a, b in zip(orb_fl.direction, orb_fl.retrograde))))
                align_err = math.degrees(math.acos(dot))
                now = time.monotonic()
                if align_err > 20.0:
                    v.control.throttle = 0.0
                    if (now - last_align_warn) >= 3.0:
                        log.warning("Deorbit alignment drift (%.1f deg > 20 deg) — holding throttle at 0%%.", align_err)
                        last_align_warn = now
                    time.sleep(0.1)
                    continue

                if use_traj:
                    pos = tr.impact_position(srf_frame)
                    patch = tr.impact_patch()
                    if pos is not None:
                        imp_lat = float(kerbin.latitude_at_position(pos, srf_frame))
                        imp_lon = float(kerbin.longitude_at_position(pos, srf_frame))
                        err_east = ((imp_lon - DEORBIT_TARGET_LON_DEG + 180.0) % 360.0) - 180.0
                    if patch is not None:
                        single_pass = (float(patch.end_ut) - float(ctx.sc.ut)) < (float(v.orbit.period) * 1.15)

                # Gate single-pass Trajectories cutoff strictly on Pe <= 44 km, single-pass impact, and westward crossing.
                if (
                    use_traj
                    and imp_lon is not None
                    and err_east is not None
                    and pe_km <= 44.0
                    and single_pass
                    and -90.0 <= err_east <= 0.0
                ):
                    v.control.throttle = 0.0
                    final_imp_lon, final_imp_lat = imp_lon, imp_lat
                    break
                # Hard fallback cap if Trajectories is unavailable or returns None.
                if (not use_traj or imp_lon is None) and pe_km <= 30.0:
                    v.control.throttle = 0.0
                    break
                # Safety floor against steep ballistic entry.
                if pe_km <= 15.0:
                    v.control.throttle = 0.0
                    final_imp_lon, final_imp_lat = imp_lon, imp_lat
                    log.warning("Deorbit Pe safety floor (15 km) reached — cutting throttle.")
                    break

                if pe_km > 62.0:
                    v.control.throttle = 0.75
                elif single_pass and err_east is not None and 0.0 < err_east < 12.0:
                    v.control.throttle = 0.12
                elif single_pass and err_east is not None and 0.0 < err_east < 30.0:
                    v.control.throttle = 0.30
                else:
                    v.control.throttle = 0.45

                if (now - last_log) >= 1.5:
                    log.debug(
                        "Deorbit: Pe %.1f km | Align %.1f deg | Thr %.0f%% | 1Pass=%s | Impact lon=%s (err_east=%s)",
                        pe_km,
                        align_err,
                        v.control.throttle * 100.0,
                        single_pass,
                        f"{imp_lon:+.2f}" if imp_lon is not None else "None",
                        f"{err_east:+.1f}" if err_east is not None else "-",
                    )
                    last_log = now
                time.sleep(0.1)
        finally:
            v.control.throttle = 0.0
            if use_traj:
                tr.always_update = False

        set_smart_ass(ctx, "off")
        _configure_systems(v, engine_mode="AirBreathing", fuel_cells=True, docking_shield=True)
        record_sample(ctx, "deorbit", kind="aircraft", force=True, srf_frame=srf_frame)
        log.info(
            "Deorbit complete: Pe %.1f km | Impact=%s | SCIMITARs switched back to AirBreathing.",
            v.orbit.periapsis_altitude / 1000.0,
            f"lat {final_imp_lat:+.2f}, lon {final_imp_lon:+.2f}"
            if final_imp_lon is not None and final_imp_lat is not None
            else "fallback Pe<=30 km",
        )
        return Ok(detail=f"Pe {v.orbit.periapsis_altitude / 1000.0:.1f} km")

    # stage == "reentry"
    craft.warp_to_altitude(72.0, falling=True, lead_s=15.0)
    craft.stop_warp()

    v = ctx.vessel
    v.control.throttle = 0.0
    v.control.brakes = False
    v.control.rcs = True
    craft.stow_payload(retract_panels=False, retract_antennas=False, close_bays=True)
    _configure_systems(v, engine_mode="AirBreathing", fuel_cells=True, docking_shield=True)

    sa = ctx.mj.smart_ass
    parts_cache = list(v.parts.all)
    atmo_logged = False
    peak_heat_logged = False
    subsonic_logged = False
    uncrewed_sas_hold = False
    airbrake_trimming = False
    cur_skin = 0.0
    peak_skin_k = 0.0
    last_temp_check = 0.0
    last_sa_pitch: float | None = None
    last_debug = 0.0

    def _set_reentry_pitch(pitch_deg: float) -> None:
        nonlocal last_sa_pitch
        if last_sa_pitch == pitch_deg:
            return
        sa.interface_mode = ctx.mj.SmartASSInterfaceMode.surface
        sa.surface_heading = 90.0
        sa.surface_pitch = pitch_deg
        sa.surface_roll = 0.0
        sa.force_pitch = True
        sa.force_yaw = True
        sa.force_roll = True
        sa.autopilot_mode = ctx.mj.SmartASSAutopilotMode.surface
        sa.update(False)
        last_sa_pitch = pitch_deg

    v.control.sas = False
    time.sleep(0.15)
    _set_reentry_pitch(30.0)
    record_sample(ctx, "reentry", kind="aircraft", force=True, srf_frame=srf_frame)
    log.info("Reentry interface attitude set: Smart A.S.S. Surface 090 deg, +30 deg nose-up (crew=%d).", v.crew_count)

    while True:
        v = ctx.vessel
        fl = v.flight(srf_frame)
        att = v.flight()
        alt_m = fl.mean_altitude
        mach = fl.mach
        spd = fl.speed
        crewed = v.crew_count > 0
        comms_live = crewed or ctx.has_comms()
        now = time.monotonic()

        if (now - last_temp_check) >= 1.0:
            try:
                cur_skin = max((p.skin_temperature for p in parts_cache), default=cur_skin)
                peak_skin_k = max(peak_skin_k, cur_skin)
            except Exception:
                pass
            last_temp_check = now

        # Hard thermal safety interlock: never leave airbrakes deployed >= Mach 2.2 or >= 900 K skin (1200 K uncasedTemp).
        if (mach >= AIRBRAKE_MAX_MACH or cur_skin >= AIRBRAKE_MAX_SKIN_K) and v.control.brakes:
            v.control.brakes = False
            airbrake_trimming = False

        if not uncrewed_sas_hold and comms_live:
            if check_pilot_takeover(ctx, expect_autopilot=False, wait_fn=mission.wait_for_player):
                v = ctx.vessel
                fl = v.flight(srf_frame)
                v.control.sas = False
                v.control.abort = False
                v.control.throttle = 0.0
                time.sleep(0.15)
                last_sa_pitch = None
                parts_cache = list(v.parts.all)
                if fl.mean_altitude <= 3_500.0 and fl.mach < 1.0:
                    v.control.brakes = False
                    break
                log.info("Resuming automated lifting reentry.")
                continue

        if not atmo_logged and alt_m <= 70_000.0:
            atmo_logged = True
            record_event(ctx, "reentry", "Atmo Interface", kind="aircraft", srf_frame=srf_frame)
            log.info("Atmospheric interface (70 km, lon %+.2f deg, Spd %.0f m/s).", fl.longitude, spd)

        if not peak_heat_logged and (cur_skin >= 1200.0 or (mach >= 4.0 and alt_m <= 42_000.0)):
            peak_heat_logged = True
            record_event(ctx, "reentry", "Peak Heating", kind="aircraft", srf_frame=srf_frame)
            log.info("Peak heating regime (Alt %.1f km, Mach %.2f, Skin %.0f K).", alt_m / 1000.0, mach, peak_skin_k)

        if not subsonic_logged and alt_m < 25_000.0 and mach < 1.0:
            subsonic_logged = True
            record_event(ctx, "reentry", "Subsonic", kind="aircraft", srf_frame=srf_frame)
            log.info("Subsonic (Alt %.1f km, Spd %.0f m/s, lon %+.2f deg).", alt_m / 1000.0, spd, fl.longitude)

        if alt_m < 30_000.0 and v.control.rcs and comms_live:
            v.control.rcs = False

        # Pre-blackout handoff at 56 km for uncrewed flights; crewed flights keep Smart A.S.S. on local Pilot control.
        if not crewed and not uncrewed_sas_hold and alt_m <= 56_000.0 and alt_m >= 26_000.0 and comms_live:
            set_smart_ass(ctx, "off")
            last_sa_pitch = None
            v.control.sas = True
            time.sleep(0.3)
            try:
                v.control.sas_mode = ctx.sc.SASMode.stability_assist
            except Exception as exc:
                log.warning("Could not set SAS stability_assist explicitly (%s) — SAS remains enabled.", exc)
            uncrewed_sas_hold = True
            log.info("Pre-blackout handoff (56 km, uncrewed): Stock SAS stability_assist holding +30 deg belly attitude.")
        elif uncrewed_sas_hold and alt_m < 26_000.0 and ctx.has_comms():
            v.control.sas = False
            time.sleep(0.15)
            uncrewed_sas_hold = False
            last_sa_pitch = None
            log.info("Post-blackout comms live (Alt %.1f km, Mach %.2f) — restoring Smart A.S.S. Surface.", alt_m / 1000.0, mach)

        if not uncrewed_sas_hold and comms_live:
            if alt_m >= 30_000.0:
                _set_reentry_pitch(30.0)
            elif alt_m >= 28_000.0:
                _set_reentry_pitch(22.0)
            elif alt_m >= 20_000.0:
                _set_reentry_pitch(15.0)
            elif alt_m >= 10_000.0:
                _set_reentry_pitch(5.0)
            else:
                _set_reentry_pitch(0.0)

        # Thermal- and altitude-gated airbrake bleed (< 10 km, < Mach 1.8, < 900 K skin).
        if alt_m < 10_000.0 and mach < 1.8 and cur_skin < AIRBRAKE_MAX_SKIN_K and comms_live:
            if spd > 240.0 and not airbrake_trimming:
                airbrake_trimming = True
                v.control.brakes = True
                log.info(
                    "Low-alt energy trim: airbrakes ON (Alt %.1f km, Spd %.0f m/s -> 185 m/s, Skin %.0f K).",
                    alt_m / 1000.0,
                    spd,
                    cur_skin,
                )
            elif airbrake_trimming and spd <= 185.0:
                airbrake_trimming = False
                v.control.brakes = False
                log.info("Low-alt energy trim complete: airbrakes OFF (Alt %.1f km, Spd %.0f m/s).", alt_m / 1000.0, spd)

        if comms_live and ((alt_m <= 3_500.0 and mach < 1.0) or (alt_m <= 2_500.0 and mach < AIRBRAKE_MAX_MACH)):
            v.control.brakes = False
            break

        record_sample(ctx, "reentry", kind="aircraft", srf_frame=srf_frame)
        if (now - last_debug) >= 2.0:
            log.debug(
                "Reentry: Alt %.1f km | Mach %.2f | Spd %.0f m/s | Pitch %+.1f deg | Lon %+.2f | Skin %.0f K | Comms=%s",
                alt_m / 1000.0,
                mach,
                spd,
                att.pitch,
                fl.longitude,
                cur_skin,
                "OK" if comms_live else "BLACKOUT",
            )
            last_debug = now
        time.sleep(0.2)

    v.control.brakes = False
    v.control.rcs = False
    set_smart_ass(ctx, "off")
    record_sample(ctx, "reentry", kind="aircraft", force=True, srf_frame=srf_frame)
    log.info(
        "Reentry complete: Alt %.1f km | Spd %.0f m/s (Mach %.2f) | Lat %+.2f Lon %+.2f | Peak skin %.0f K.",
        fl.mean_altitude / 1000.0,
        fl.speed,
        fl.mach,
        fl.latitude,
        fl.longitude,
        peak_skin_k,
    )
    return Ok(detail=f"Alt {fl.mean_altitude / 1000.0:.1f} km, Mach {fl.mach:.2f}")


with Mission("helios_ft_1") as mission:
    craft = mission.craft()
    ctx = mission.ctx
    assert ctx is not None

    if mission.step("preflight"):
        craft.require_vessel(part_name=DRONE_CORE_PART, max_crew=0)
        craft.set_control_from_root()
        v = craft.vessel
        v.control.brakes = False
        craft.stow_payload(retract_panels=False, retract_antennas=False, close_bays=True)
        res = _configure_systems(v, engine_mode="AirBreathing", fuel_cells=True, docking_shield=True)
        if craft.has_contract("Live for One Year in Space"):
            log.info("Active contract detected: 'Live for One Year in Space' (SSOneYear crew ready on Hestia 1).")
        log.info(
            "Helios 1 preflight ready (%d/%d parts, mass %.2f t) | LF %.0f | Ox %.0f | MP %.0f | EC %.0f.",
            len(v.parts.all),
            EXPECTED_PARTS,
            v.mass / 1000.0,
            res["lf"],
            res["ox"],
            res["mp"],
            res["ec"],
        )

    if mission.step("takeoff"):
        craft.require_vessel(part_name=DRONE_CORE_PART)
        if craft.vessel.crew_count > 0:
            log.info("Crew aboard (%d): %s.", craft.vessel.crew_count, ", ".join(c.name for c in craft.vessel.crew))
        craft.require(
            craft.takeoff_runway(
                heading_deg=90.0,
                rotate_speed_ms=92.0,
                climb_alt_m=1500.0,
                cruise_speed_ms=280.0,
                climb_vs_ms=10.0,
                pitch_up_limit=12.0,
                ground_roll_smart_ass=True,
                max_warp=1,
            ),
            "Helios 1 KSC Runway 09 takeoff",
        )

    if mission.step("ssto_ascent"):
        craft.require_vessel(part_name=DRONE_CORE_PART)
        craft.require(_fly_ssto_ascent(ctx, craft, mission), "Helios 1 SSTO ascent to LKO")
        if not mission.dry_run:
            craft.screenshot("helios_lko")
            res = _configure_systems(craft.vessel)
            log.info(
                "Helios 1 in LKO -> %s | Stage dV %.0f m/s | LF %.0f | Ox %.0f | MP %.0f | EC %.0f.",
                ctx.status_line(),
                craft.stage_dv_ms,
                res["lf"],
                res["ox"],
                res["mp"],
                res["ec"],
            )

    if mission.step("hestia_rendezvous"):
        craft.require_vessel(part_name=DRONE_CORE_PART)
        if not mission.dry_run:
            _configure_systems(craft.vessel, engine_mode="ClosedCycle", fuel_cells=True, activate_engines=True)
            hestia = find_vessel_in_soi(ctx, "Hestia 1", body_name="Kerbin")
            rel_inc = math.degrees(craft.vessel.orbit.relative_inclination(hestia.orbit))
            if rel_inc > 0.3:
                log.info("Matching orbital plane with %s (rel inc %.2f deg -> 0.0 deg).", hestia.name, rel_inc)
                ctx.sc.target_vessel = hestia
                time.sleep(0.2)
                clear_nodes(ctx)
                op = ctx.mj.maneuver_planner.operation_plane
                op.time_selector.time_reference = ctx.mj.TimeReference.rel_nearest_ad
                op.make_nodes()
                if craft.vessel.control.nodes:
                    craft.require(execute_next_node(ctx), "Match orbital plane with Hestia 1")
                else:
                    log.warning("Plane match created no node (%s) — proceeding to Rendezvous Autopilot.", op.error_message)

            craft.require(craft.rendezvous("Hestia 1", body="Kerbin", distance_m=150.0), "Rendezvous 150 m off Hestia 1")

            mk2_ports = [p.docking_port for p in craft.vessel.parts.with_name(DOCK_PORT_PART) if p.docking_port]
            if not mk2_ports:
                craft.abort("No dorsal Mk2 Clamp-O-Tron (mk2DockingPort) found on Helios 1.")
            port = mk2_ports[0]
            if port.has_shield and port.shielded:
                port.shielded = False
                log.info("Opening dorsal Mk2 Clamp-O-Tron shield...")

            t_open = time.monotonic()
            while port.state != ctx.sc.DockingPortState.ready and (time.monotonic() - t_open) < 12.0:
                time.sleep(0.25)
            if port.state != ctx.sc.DockingPortState.ready:
                craft.hand_over(f"Mk2 Clamp-O-Tron did not reach ready state in 12 s (state={port.state.name}).")

            mission.wait_for_player(
                "Holding 150 m off Hestia 1 with dorsal Mk2 Clamp-O-Tron open and ready.\n"
                "  1. Inspect Hestia 1 clearance for Helios 1's 12.3 m wingspan.\n"
                "  2. Right-click a clear 1.25 m Clamp-O-Tron on Hestia 1 -> 'Set as Target'.\n"
                "  3. Press Continue to engage MechJeb Docking Autopilot (0.35 m/s)."
            )

            hestia = find_vessel_in_soi(ctx, "Hestia 1", body_name="Kerbin")
            craft.vessel.parts.controlling = port.part
            craft.vessel.control.rcs = True
            chosen_tgt_port = ctx.sc.target_docking_port
            log.info(
                "Docking dorsal Mk2 Clamp-O-Tron to %s on %s.",
                "operator-selected port" if chosen_tgt_port is not None else "nearest facing port",
                hestia.name,
            )
            craft.require(
                dock_with_target(ctx, hestia, speed_limit=0.35, my_port=port, tgt_port=chosen_tgt_port),
                "Hard-dock Helios 1 with Hestia 1",
            )
            time.sleep(2.0)
            craft.screenshot("helios_hestia_docked")

            res = _configure_systems(craft.vessel, fuel_cells=False, activate_engines=False)
            log.info(
                "Docked with Hestia 1 (SCIMITARs safed, Fuel Cells OFF) | Combined LF %.0f | Ox %.0f | MP %.0f | EC %.0f.",
                res["lf"],
                res["ox"],
                res["mp"],
                res["ec"],
            )
            mission.wait_for_player(
                "Helios 1 hard-docked to Hestia 1 (SCIMITARs deactivated, Fuel Cells OFF).\n"
                "  1. Top off Helios 1 from Hestia 1 depot if desired\n"
                "     (target >= 450 LF / 300 Ox for generous deorbit + jet approach reserve).\n"
                "  2. Transmit any ready PMA-4 'Nature' lab science.\n"
                "  3. Optional SSOneYear crew return: board Podrod (Pilot -> Mk2 Cockpit) +\n"
                "     Rodbree, Sivey, Doodry (-> MK2 Crew Cabin), OR leave empty for an uncrewed reentry test.\n"
                "  4. Manually undock (Mk2 Clamp-O-Tron -> Undock), switch focus to Helios 1 ('[' / ']'),\n"
                "     and back ~50 m clear ventrally on RCS ('N' from dorsal port, or 'K' from cockpit/drone core).\n"
                "  5. Confirm Helios 1 is the active solo vessel, then press Continue to deorbit."
            )

    if mission.step("undock_and_deorbit"):
        craft.require_vessel(part_name=DRONE_CORE_PART)
        if not mission.dry_run:
            v = craft.vessel
            if v.crew_count > 0:
                log.info("Returning %d crew aboard Helios 1: %s.", v.crew_count, ", ".join(c.name for c in v.crew))
            else:
                log.info("Proceeding with uncrewed reentry flight test (0 crew aboard).")

            craft.set_control_from_root()
            v.control.brakes = False
            v.control.rcs = True
            craft.stow_payload(retract_panels=False, retract_antennas=False, close_bays=True)
            _configure_systems(
                v,
                engine_mode="ClosedCycle",
                fuel_cells=True,
                docking_shield=True,
                activate_engines=True,
            )
            craft.require(_trajectories_reentry(ctx, craft, mission, "deorbit"), "Trajectories KSC deorbit burn")

    if mission.step("reentry"):
        craft.require_vessel(part_name=DRONE_CORE_PART)
        craft.require(_trajectories_reentry(ctx, craft, mission, "reentry"), "Helios 1 atmospheric reentry")

    if mission.step("ksc_approach"):
        craft.require_vessel(part_name=DRONE_CORE_PART)
        v = craft.vessel
        _configure_systems(v, engine_mode="AirBreathing", fuel_cells=True, docking_shield=True, activate_engines=True)
        v.control.brakes = False
        v.control.rcs = False
        craft.set_control_from_root()

        fl = v.flight(v.orbit.body.reference_frame)
        if fl.longitude < -74.6:
            gate, end = "ksc_09", "09"
        else:
            gate, end = "ksc_27", "27"
        log.info(
            "KSC approach: pos lat %+.2f lon %+.2f (Alt %.1f km, LF %.0f) -> targeting %s (Runway %s).",
            fl.latitude,
            fl.longitude,
            fl.mean_altitude / 1000.0,
            v.resources.amount("LiquidFuel"),
            gate,
            end,
        )

        craft.require(
            craft.align_approach_gate(
                gate,
                transit_alt_m=2200.0,
                transit_speed_ms=170.0,
                arrival_km=3.0,
                descent_km=12.0,
                max_warp=2,
            ),
            f"Align KSC {end} approach gate",
        )
        craft.require(
            craft.autoland_runway(
                "ksc",
                prefer_end=end,
                glideslope_deg=3.0,
                approach_speed_ms=78.0,
                touchdown_speed_ms=58.0,
                gear_deploy_km=6.0,
                reverse_thrust=False,
                max_warp=2,
            ),
            f"KSC Runway {end} autoland",
        )

        if not mission.dry_run:
            v = craft.vessel
            res = _configure_systems(v, fuel_cells=False)
            v.control.brakes = True
            craft.screenshot("helios_ksc_return")
            fl = v.flight(v.orbit.body.reference_frame)
            crew_names = [c.name for c in v.crew]
            log.info(
                "Helios FT-1 COMPLETE (%s): parts=%d/%d | crew=%d (%s) | LF %.0f | Ox %.0f | MP %.0f | EC %.0f | "
                "lat %+.3f lon %+.3f — ready for 100%% Runway recovery.",
                v.situation.name,
                len(v.parts.all),
                EXPECTED_PARTS,
                len(crew_names),
                ", ".join(crew_names) if crew_names else "uncrewed",
                res["lf"],
                res["ox"],
                res["mp"],
                res["ec"],
                fl.latitude,
                fl.longitude,
            )
