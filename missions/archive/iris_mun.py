"""Iris-Mun — 3-Sat 800 km Equatorial RA-2 Mun Relay Network + 100 km Polar SCANsat Mapper.

Mission profile (single KL-250M launch):
  1. Launch Iris Mun to 100 km equatorial LKO (stop_at='tug', fairing jettison at 55 km).
     Deploy ONLY the Tug's external solar panels and DTS-M1 antenna (keeping relay & SCANsat
     panels safely stowed inside the truss/tri-coupler).
  2. TMI -> Mun course correction (Pe 326.3 km) -> warp into Mun SOI.
  3. Capture at Mun Pe directly into 800.0 x 326.3 km (0 deg equatorial) 2:3 resonant orbit
     (period = 2/3 of the 800 km circular period = 4.56 h vs 6.84 h).
  4. At 3 consecutive Ap passes (Ap - 120 s), release Iris-Mun 1, 2, 3 one at a time.
     Switch to each relay, extend its panels, activate LV-1 'Ant', and circularize at 800 km
     (120 deg triangle -> 24/7 farside Mun coverage).
  5. Jettison empty stackTriCoupler (Stage 2) to open the truss ceiling, execute the 0 -> 86 deg
     polar plane change at 800 km Ap on the Tug's Poodle, lower Pe to 100 km, then release
     Iris-Mun Mapper (Stage 1). Switch to Iris-Mun Mapper, drift clear, extend OX-10L + DTS-M1,
     circularize at 100 x 100 km (86 deg polar), and start M700 + SCAN-R + VS-1 scanners.
  6. Switch back to the spent Tug and deorbit into the Mun (Pe -25 km) for zero orbital debris,
     then return focus to Iris-Mun Mapper.
"""

from __future__ import annotations

import math
from pathlib import Path
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fsw import (
    Failed,
    Mission,
    Ok,
    clear_nodes,
    deploy_solar_and_antennas,
    find_vessel_in_soi,
    set_smart_ass,
    start_scansat_scanners,
    warp_to,
)
from fsw.log import get_logger

log = get_logger("iris_mun")

LKO_ALT_KM = 100.0
RELAY_ALT_KM = 800.0
RESONANT_PE_KM = 326.3       # 2:3 resonant ellipse for 800 km circular Mun orbit (R_mun = 200 km)
MAPPER_ALT_KM = 100.0        # Valid for M700 (15-7500), SCAN-R & VS-1 (20-250); clear of Selene 3 (80 km)
MAPPER_INC_DEG = 86.0
TUG_NAME = "Iris Mun"
MAPPER_NAME = "Iris-Mun Mapper"


def _ensure_root_control(vessel) -> None:
    """Ensure flight control uses the Tug's upright root probe core."""
    root = vessel.parts.root
    if vessel.parts.controlling != root:
        vessel.parts.controlling = root
    log.info("Control point set to root %s.", root.title)


def _check_burn(craft, outcome, label: str) -> None:
    """Hand over cleanly if a MechJeb maneuver does not return Ok."""
    match outcome:
        case Ok():
            return
        case other:
            craft.hand_over(f"{label} did not complete cleanly: {other}")


def _deploy_tug_only(vessel) -> None:
    """Extend ONLY the Tug's solar panels and DTS-M1 (attached to Rockomax16.BW)."""
    panels_ext = 0
    for sp in vessel.parts.solar_panels:
        parent = sp.part.parent
        if parent is not None and parent.name == "Rockomax16.BW" and sp.deployable and not sp.deployed:
            sp.deployed = True
            panels_ext += 1
    ants_ext = 0
    for ant in vessel.parts.antennas:
        parent = ant.part.parent
        if parent is not None and parent.name == "Rockomax16.BW" and ant.deployable and not ant.deployed:
            ant.deployed = True
            ants_ext += 1
    log.info("Extended Tug-only payloads: %d solar panel(s), %d antenna(s).", panels_ext, ants_ext)


def _switch_vessel(ctx, vessel, label: str = "") -> None:
    """Switch active vessel and wait until MechJeb binds and reports ready."""
    if ctx.sc.active_vessel != vessel:
        ctx.sc.active_vessel = vessel
    deadline = time.monotonic() + 30.0
    while time.monotonic() < deadline:
        try:
            if ctx.sc.active_vessel == vessel and ctx.mj.available and ctx.mj.ready:
                time.sleep(0.5)
                log.info("Active vessel -> %s%s (%s)", vessel.name, f" [{label}]" if label else "", ctx.status_line())
                return
        except Exception:
            pass
        time.sleep(0.3)
    raise RuntimeError(f"Timed out waiting for MechJeb ready after switching to {vessel.name}.")


def _find_tug(ctx):
    """Locate the Iris Mun Tug vessel in current SOI (has Rockomax16.BW or liquidEngine2-2.v2)."""
    v = ctx.vessel
    if v.parts.with_name("Rockomax16.BW"):
        return v
    for cand in ctx.sc.vessels:
        if cand.orbit.body.name == "Mun" and cand.parts.with_name("Rockomax16.BW"):
            return cand
    return find_vessel_in_soi(ctx, TUG_NAME, body_name="Mun")


def _find_vessel_with_part(ctx, part_name: str, *, exclude=None, body_name: str = "Mun"):
    """Find an existing vessel in body_name SOI containing `part_name`."""
    for v in ctx.sc.vessels:
        if v == exclude:
            continue
        if v.orbit.body.name != body_name:
            continue
        if v.type.name in ("Debris", "Flag"):
            continue
        if v.parts.with_name(part_name):
            return v
    return None


def _find_new_vessel_with_part(sc, before_set: set, part_name: str, timeout_s: float = 10.0):
    """Find a newly separated vessel containing `part_name`."""
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        for v in sc.vessels:
            if v not in before_set and v.parts.with_name(part_name):
                return v
        time.sleep(0.25)
    raise RuntimeError(f"Could not find newly separated vessel with part '{part_name}'.")


def _resonant_pe_km(body, ap_alt_m: float, num: int = 2, den: int = 3) -> float:
    """Compute exact periapsis altitude (km) for a num:den resonant orbit touching ap_alt_m."""
    r_eq = body.equatorial_radius
    r_ap = r_eq + ap_alt_m
    a_res = r_ap * (num / den) ** (2.0 / 3.0)
    r_pe = 2.0 * a_res - r_ap
    return (r_pe - r_eq) / 1000.0


def _activate_engines(vessel) -> int:
    count = 0
    for eng in vessel.parts.engines:
        if not eng.active:
            eng.active = True
            count += 1
    return count


with Mission("Iris-Mun") as mission:
    # 9-stage layout (bottom -> top, matching Iris Mun.craft):
    #   8: boosters  (2x Thumper @ 75%, Mainsail @ 75%, 2x launch clamps)
    #   7: core      (2x radialDecoupler)
    #   6: tug       (Decoupler.2, Poodle)
    #   5: relay_1   (Decoupler.0 #1)
    #   4: relay_2   (Decoupler.0 #2)
    #   3: relay_3   (Decoupler.0 #3)
    #   2: truss_cap (Decoupler.1 under stackTriCoupler.v2)
    #   1: scansat   (Decoupler.1 under SCANsat Terrier)
    #   0: payloads  (3x LV-1 Ant + SCANsat Terrier)
    craft = mission.craft(
        stages=["boosters", "core", "tug", "relay_1", "relay_2", "relay_3", "truss_cap", "scansat", "payloads"]
    )
    ctx = mission.ctx
    assert ctx is not None

    if mission.step("launch"):
        _ensure_root_control(craft.vessel)
        mission.countdown(5, "Launching Iris-Mun")
        match craft.launch_to_orbit(
            alt_km=LKO_ALT_KM,
            inc_deg=0.0,
            stop_at="tug",
            fairing_alt_km=55.0,
            deploy_panels=False,
            deploy_antennas=False,
        ):
            case Ok():
                pass
            case Failed(reason=msg):
                craft.abort(f"Launch failed: {msg}")

        if not mission.dry_run:
            _deploy_tug_only(craft.vessel)
            log.info("LKO achieved with %.0f m/s dV on Tug.", craft.stage_dv_ms)

    if mission.step("tmi"):
        if craft.body_name == "Kerbin":
            nxt = craft.vessel.orbit.next_orbit
            if nxt is None or nxt.body.name != "Mun":
                _check_burn(craft, craft.transfer_to("Mun", plan_capture=False), "TMI transfer")

            nxt = craft.vessel.orbit.next_orbit
            if nxt is not None and nxt.body.name == "Mun":
                pred_pe = nxt.periapsis_altitude / 1000.0
                log.info("Predicted Mun Pe = %.1f km (target %.1f km).", pred_pe, RESONANT_PE_KM)
                if pred_pe < 180.0 or pred_pe > 520.0:
                    try:
                        craft.course_correction(RESONANT_PE_KM)
                    except RuntimeError as exc:
                        log.warning("Mid-course correction skipped (%s); will adjust in Mun SOI.", exc)

            craft.warp_to_soi("Mun", lead_s=30.0)

    if mission.step("capture"):
        if craft.body_name != "Mun":
            craft.abort(f"Expected Mun SOI for capture, currently in {craft.body_name}.")

        o = craft.vessel.orbit
        pe_km = o.periapsis_altitude / 1000.0
        if o.eccentricity >= 1.0 and (pe_km < 180.0 or pe_km > 480.0):
            log.info("Adjusting incoming Mun Pe %.1f km -> %.1f km.", pe_km, RESONANT_PE_KM)
            craft.change_periapsis(RESONANT_PE_KM, at="x_from_now", lead_time=60.0)

        o = craft.vessel.orbit
        if o.eccentricity >= 1.0 or o.apoapsis_altitude / 1000.0 > RELAY_ALT_KM + 80.0:
            log.info("Capturing at Mun Pe into %.0f km Ap equatorial orbit.", RELAY_ALT_KM)
            _check_burn(craft, craft.change_apoapsis(RELAY_ALT_KM, at="periapsis"), "Mun capture")

        o = craft.vessel.orbit
        inc_deg = math.degrees(o.inclination)
        if inc_deg > 1.5:
            log.info("Flattening Mun inclination %.2f deg -> 0.0 deg.", inc_deg)
            craft.change_inclination(0.0, at="eq_nearest_ad")

        o = craft.vessel.orbit
        ap_km = o.apoapsis_altitude / 1000.0
        if abs(ap_km - RELAY_ALT_KM) > 15.0:
            log.info("Trimming Ap %.1f km -> %.1f km at Pe.", ap_km, RELAY_ALT_KM)
            craft.change_apoapsis(RELAY_ALT_KM, at="periapsis")

        o = craft.vessel.orbit
        target_pe_km = _resonant_pe_km(o.body, o.apoapsis_altitude, 2, 3)
        pe_km = o.periapsis_altitude / 1000.0
        if abs(pe_km - target_pe_km) > 2.5:
            log.info("Tuning 2:3 resonant Pe %.1f km -> %.2f km at Ap.", pe_km, target_pe_km)
            craft.change_periapsis(target_pe_km, at="apoapsis")

        o = craft.vessel.orbit
        log.info(
            "Resonant deployment orbit locked: %.1f x %.1f km, Inc %.2f deg, Period %.2f h (Tug dV %.0f m/s).",
            o.apoapsis_altitude / 1000.0,
            o.periapsis_altitude / 1000.0,
            math.degrees(o.inclination),
            o.period / 3600.0,
            craft.stage_dv_ms,
        )

    if mission.step("deploy_relays"):
        tug = _find_tug(ctx)
        _switch_vessel(ctx, tug, "Tug")
        last_drop_ut: float | None = None

        for idx in (1, 2, 3):
            relay_name = f"Iris-Mun {idx}"
            if any(v.name == relay_name and v.orbit.body.name == "Mun" for v in ctx.sc.vessels):
                log.info("%s already deployed — skipping.", relay_name)
                continue

            _switch_vessel(ctx, tug, f"Tug before {relay_name}")
            # Handle an already-separated relay still in the resonant ellipse (e.g. after resume).
            unburned_relay = None
            for cand in ctx.sc.vessels:
                if (
                    cand != tug
                    and cand.orbit.body.name == "Mun"
                    and cand.type.name not in ("Debris", "Flag")
                    and cand.parts.with_name("RelayAntenna5")
                    and cand.orbit.periapsis_altitude < 700_000.0
                ):
                    unburned_relay = cand
                    break

            if unburned_relay is not None:
                log.info("Found already-separated relay '%s' at Pe %.1f km — circularizing as %s.",
                         unburned_relay.name, unburned_relay.orbit.periapsis_altitude / 1000.0, relay_name)
                relay = unburned_relay
                _switch_vessel(ctx, relay, relay_name)
                relay.name = relay_name
                relay.type = ctx.sc.VesselType.relay
                deploy_solar_and_antennas(ctx)
                _activate_engines(relay)
                time.sleep(1.0)
                _check_burn(craft, craft.circularize(at="apoapsis"), f"{relay_name} circularize")
                set_smart_ass(ctx, "off")
                clear_nodes(ctx)
                ro = relay.orbit
                log.info(
                    "%s ONLINE: %.1f x %.1f km, Inc %.2f deg, Period %.2f h (rem dV %.0f m/s).",
                    relay_name,
                    ro.apoapsis_altitude / 1000.0,
                    ro.periapsis_altitude / 1000.0,
                    math.degrees(ro.inclination),
                    ro.period / 3600.0,
                    craft.stage_dv_ms,
                )
                continue

            if not tug.parts.with_name("Decoupler.0"):
                log.warning("No Decoupler.0 remaining on Tug for %s — stopping relay loop.", relay_name)
                break

            o = tug.orbit
            # Guarantee one full resonant orbit (~4.56 h) between consecutive drops.
            if last_drop_ut is not None:
                min_next_ut = last_drop_ut + 0.5 * o.period
                if ctx.sc.ut < min_next_ut:
                    warp_to(ctx, min_next_ut, lead_s=0.0, label=f"clear {relay_name} Ap")
                    o = tug.orbit

            t_ap = o.time_to_apoapsis
            if t_ap < 110.0:
                warp_to(ctx, ctx.sc.ut + t_ap + 120.0, lead_s=0.0, label=f"past {relay_name} Ap")
                t_ap = tug.orbit.time_to_apoapsis
            if t_ap > 140.0:
                warp_to(ctx, ctx.sc.ut + t_ap, lead_s=120.0, label=f"{relay_name} Ap")

            ctx.wait_for_comms()
            set_smart_ass(ctx, "prograde")
            time.sleep(8.0)
            set_smart_ass(ctx, "off")
            time.sleep(1.0)

            before = set(ctx.sc.vessels)
            log.info("Releasing %s at Ap - %.0f s.", relay_name, tug.orbit.time_to_apoapsis)
            craft.stage_next(settle_s=2.0)
            last_drop_ut = ctx.sc.ut

            relay = _find_new_vessel_with_part(ctx.sc, before, "RelayAntenna5")
            _switch_vessel(ctx, relay, relay_name)
            relay.name = relay_name
            relay.type = ctx.sc.VesselType.relay

            time.sleep(5.0)
            deploy_solar_and_antennas(ctx)
            _activate_engines(relay)
            time.sleep(1.0)

            ro = relay.orbit
            if ro.time_to_apoapsis < 0.5 * ro.period:
                _check_burn(craft, craft.circularize(at="apoapsis"), f"{relay_name} circularize")
            else:
                log.warning("%s drifted past Ap; circularizing at next Ap.", relay_name)
                _check_burn(craft, craft.circularize(at="apoapsis"), f"{relay_name} circularize")

            set_smart_ass(ctx, "off")
            clear_nodes(ctx)
            ro = relay.orbit
            log.info(
                "%s ONLINE: %.1f x %.1f km, Inc %.2f deg, Period %.2f h (rem dV %.0f m/s).",
                relay_name,
                ro.apoapsis_altitude / 1000.0,
                ro.periapsis_altitude / 1000.0,
                math.degrees(ro.inclination),
                ro.period / 3600.0,
                craft.stage_dv_ms,
            )

        _switch_vessel(ctx, tug, "Tug post-relays")

    if mission.step("deploy_scansat"):
        tug = _find_tug(ctx)

        if tug.parts.with_name("SurveyScanner"):
            # SCANsat still attached to Tug: jettison cap, let Tug do polar plane change + Pe drop, then release.
            _switch_vessel(ctx, tug, "Tug for polar maneuver")
            if tug.parts.with_name("stackTriCoupler.v2"):
                set_smart_ass(ctx, "prograde")
                time.sleep(5.0)
                set_smart_ass(ctx, "off")
                log.info("Jettisoning empty stackTriCoupler.v2 (Stage 2).")
                craft.stage_next(settle_s=3.0)

            o = tug.orbit
            inc_now = math.degrees(o.inclination)
            if abs(inc_now - MAPPER_INC_DEG) > 3.0:
                lead = max(60.0, o.time_to_apoapsis)
                log.info("Executing high-Ap polar plane change %.1f -> %.1f deg (T-%.0f s).", inc_now, MAPPER_INC_DEG, lead)
                _check_burn(
                    craft,
                    craft.change_inclination(MAPPER_INC_DEG, at="x_from_now", lead_time=lead),
                    "Polar plane change",
                )

            o = tug.orbit
            if abs(o.periapsis_altitude / 1000.0 - MAPPER_ALT_KM) > 10.0:
                log.info("Lowering Pe %.1f km -> %.1f km at Ap.", o.periapsis_altitude / 1000.0, MAPPER_ALT_KM)
                _check_burn(craft, craft.change_periapsis(MAPPER_ALT_KM, at="apoapsis"), "Lower Pe to 100 km")

            set_smart_ass(ctx, "prograde")
            time.sleep(8.0)
            set_smart_ass(ctx, "off")
            time.sleep(1.0)

            before = set(ctx.sc.vessels)
            log.info("Releasing %s out of fairing truss (Stage 1).", MAPPER_NAME)
            craft.stage_next(settle_s=2.0)

            mapper = _find_new_vessel_with_part(ctx.sc, before, "SurveyScanner")
            _switch_vessel(ctx, mapper, MAPPER_NAME)
            mapper.name = MAPPER_NAME
            mapper.type = ctx.sc.VesselType.probe

            log.info("Drifting 15 s clear of fairing truss before extending OX-10L solar panels.")
            time.sleep(15.0)
            deploy_solar_and_antennas(ctx)
            _activate_engines(mapper)
            time.sleep(1.0)
        else:
            # SCANsat already separated: fly polar plane change + 100 km circularization directly on Mapper!
            mapper = _find_vessel_with_part(ctx, "SurveyScanner", exclude=tug, body_name="Mun")
            if mapper is None:
                craft.abort("Could not find detached SCANsat probe (SurveyScanner) in Mun SOI.")
            _switch_vessel(ctx, mapper, MAPPER_NAME)
            mapper.name = MAPPER_NAME
            mapper.type = ctx.sc.VesselType.probe
            deploy_solar_and_antennas(ctx)
            _activate_engines(mapper)
            time.sleep(1.0)

            mo = mapper.orbit
            inc_now = math.degrees(mo.inclination)
            if abs(inc_now - MAPPER_INC_DEG) > 3.0:
                lead = max(60.0, mo.time_to_apoapsis)
                log.info("Executing high-Ap polar plane change %.1f -> %.1f deg on %s (T-%.0f s).",
                         inc_now, MAPPER_INC_DEG, MAPPER_NAME, lead)
                _check_burn(
                    craft,
                    craft.change_inclination(MAPPER_INC_DEG, at="x_from_now", lead_time=lead),
                    "Polar plane change",
                )

            mo = mapper.orbit
            if abs(mo.periapsis_altitude / 1000.0 - MAPPER_ALT_KM) > 10.0:
                log.info("Lowering Pe %.1f km -> %.1f km at Ap on %s.",
                         mo.periapsis_altitude / 1000.0, MAPPER_ALT_KM, MAPPER_NAME)
                _check_burn(craft, craft.change_periapsis(MAPPER_ALT_KM, at="apoapsis"), "Lower Pe to 100 km")

        # Circularize Iris-Mun Mapper at 100 x 100 km polar orbit and start all 3 scanners.
        mo = mapper.orbit
        if abs(mo.apoapsis_altitude / 1000.0 - MAPPER_ALT_KM) > 12.0:
            _check_burn(craft, craft.circularize(at="periapsis"), f"{MAPPER_NAME} circularize")

        set_smart_ass(ctx, "off")
        clear_nodes(ctx)
        started = start_scansat_scanners(ctx)
        mo = mapper.orbit
        log.info(
            "%s ONLINE: %.1f x %.1f km, Inc %.2f deg, %d scanner(s) started (rem dV %.0f m/s).",
            MAPPER_NAME,
            mo.apoapsis_altitude / 1000.0,
            mo.periapsis_altitude / 1000.0,
            math.degrees(mo.inclination),
            started,
            craft.stage_dv_ms,
        )

    if mission.step("disposal"):
        tug = _find_tug(ctx)
        _switch_vessel(ctx, tug, "Tug Mun disposal")
        if craft.stage_dv_ms > 20.0 and tug.orbit.periapsis_altitude > 0.0:
            log.info("Deorbiting spent Tug into Mun (Pe -25 km, %.0f m/s remaining).", craft.stage_dv_ms)
            _check_burn(craft, craft.change_periapsis(-25.0, at="x_from_now", lead_time=45.0), "Tug Mun disposal")
            set_smart_ass(ctx, "off")
            clear_nodes(ctx)

        mapper = find_vessel_in_soi(ctx, MAPPER_NAME, body_name="Mun")
        _switch_vessel(ctx, mapper, MAPPER_NAME)
        log.info("Iris-Mun complete: 3x RA-2 relays at 800 km equatorial + %s scanning at 100 km polar.", MAPPER_NAME)
