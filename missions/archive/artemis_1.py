"""Artemis 1 — First Crewed Orbit of The Mun (MoonOrbit) + Dual-Copy Polar Biome Science Sweep.

Mission profile:
  1. Launch Artemis CSM on KL-250 to 150 km LKO (LaunchToRendezvous -> Hestia 1).
  2. Dock at Hestia 1 Depot pier -> refuel LF/Ox/MP/Snacks to 100% (~2,772 m/s).
  3. Undock (verify NewVessel green) -> TLI -> Mun SOI -> high-Ap (1,500 km) 89° polar plane change
     -> circularize at 52.5 km polar resonant orbit (n = 44.5 orbits / Mun rotation).
  4. Dual-copy automated orbital sweep (ESU #1 + ESU #2) in Low Mun space (< 60 km),
     plus optional operator EVA Report / EVA Science pause.
  5. Raise to 64.5 km polar resonant orbit (n = 41.5, ~12 m/s) -> dual-copy High Mun sweep.
  6. Plane-aligned TEI -> Kerbin Pe 150 km -> propulsive capture to 150 km LKO.
  7. Rendezvous & hold 30 m off Hestia 1 (no hard-dock, protecting MoonOrbit NewVessel GUID):
     EVA Copy #1 (ESU #1) into PMA-4 'Nature' lab, move Copy #2 (ESU #2) into Mk1-3.
  8. Deorbit (Pe 30 km) -> SAS Retrograde -> ditch SM -> drogues + mains -> Kerbin recovery.
"""

from __future__ import annotations

import math
from pathlib import Path
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import krpc

from fsw import (
    BAROMETER,
    CREW_REPORT,
    Failed,
    GOO,
    GRAVIOLI,
    KEEP,
    Mission,
    Ok,
    THERMOMETER,
    clear_nodes,
    execute_next_node,
    hold_warp,
    moon_return,
    run_science,
    stop_warp,
    warp_to,
)
from fsw.log import get_logger

log = get_logger("artemis_1")

MAGNETOMETER = "magnetometer"
LOW_MUN_ALT_KM = 52.5       # n = 44.5 orbits / Mun rotation (4.0° interleaved track spacing)
HIGH_MUN_ALT_KM = 64.5      # n = 41.5 orbits / Mun rotation (~12 m/s above 52.5 km)
POLAR_INC_DEG = 89.0
CAPTURE_AP_KM = 1500.0
HESTIA_ALT_KM = 150.0
TEI_MAX_DV_MS = 350.0       # Aligned polar TEI is ~280-320 m/s; wait for alignment if higher

REPEATABLE_EXPS = (GRAVIOLI, MAGNETOMETER, CREW_REPORT, THERMOMETER, BAROMETER)
SWEEP_EXPS = (GRAVIOLI, MAGNETOMETER, CREW_REPORT, THERMOMETER, BAROMETER, GOO)


def _has_active_contract(sc, title_substr: str) -> bool:
    return any(title_substr.lower() in c.title.lower() for c in sc.contract_manager.active_contracts)


def _trigger_box_collect(part) -> bool:
    """Trigger CollectAllAction on a specific ScienceBox part."""
    for mod in part.modules:
        if mod.name != "ModuleScienceContainer":
            continue
        for act in mod.action_list:
            if "collect" in act.gui_name.lower() or "collect" in act.name.lower():
                try:
                    act.activated = True
                    time.sleep(0.35)
                    return True
                except Exception as exc:
                    log.warning("CollectAllAction failed on %s: %s", part.title, exc)
        for ev in mod.event_list:
            if "collect" in ev.gui_name.lower() or "collect" in ev.name.lower():
                try:
                    ev.trigger()
                    time.sleep(0.35)
                    return True
                except Exception as exc:
                    log.warning("CollectAllEvent failed on %s: %s", part.title, exc)
    return False


def _science_boxes(vessel) -> list:
    return [p for p in vessel.parts.all if p.name == "ScienceBox"]


def _box_counts(vessel) -> list[str]:
    counts = []
    for idx, box in enumerate(_science_boxes(vessel), start=1):
        val = "?"
        for mod in box.modules:
            if mod.name == "ModuleScienceContainer":
                for fld in mod.field_list:
                    if "data" in fld.gui_name.lower() or "stored" in fld.gui_name.lower():
                        val = str(fld.value)
                        break
        counts.append(f"ESU#{idx}={val}")
    return counts


def _dump_uncollected_repeatables(vessel, exp_names: tuple[str, ...]) -> None:
    for exp in vessel.parts.experiments:
        if not any(t.lower() in exp.name.lower() or t.lower() in exp.title.lower() for t in exp_names):
            continue
        try:
            if exp.has_data and not exp.inoperable:
                if hasattr(exp, "dump"):
                    exp.dump()
                elif hasattr(exp, "reset"):
                    exp.reset()
        except Exception:
            pass


def _collect_dual_copy_zone(ctx, seen_subjects: set[str], min_science: float = 1.0) -> list:
    """Run all fresh orbital experiments twice and store Copy #1 in ESU #1 and Copy #2 in ESU #2."""
    v = ctx.vessel
    boxes = _science_boxes(v)
    if len(boxes) < 2:
        log.warning("Expected 2x ScienceBox for dual-copy collection (found %d); collecting single copy.", len(boxes))

    # Pass 1: run all fresh experiments (including one-shot Goo if fresh) and pull into ESU #1.
    res1 = run_science(
        ctx,
        experiments=SWEEP_EXPS,
        on_data=KEEP,
        min_science=min_science,
        force=False,
        one_per_type=True,
    )
    recorded1 = [r for r in res1 if r.status == "recorded"]
    if not recorded1:
        return []

    if boxes:
        _trigger_box_collect(boxes[0])

    # Pass 2: re-run repeatable experiments (GRAVMAX, Magnetometer, Crew Report, etc.) into ESU #2.
    # If KSP's CollectAll on ESU #2 pulled from ESU #1 instead of the sensor, triggering ESU #1 again
    # pulls the remaining copy from the sensor so both boxes hold identical duplicate sets.
    if len(boxes) >= 2:
        res2 = run_science(
            ctx,
            experiments=REPEATABLE_EXPS,
            on_data=KEEP,
            min_science=min_science,
            force=False,
            one_per_type=True,
        )
        if any(r.status == "recorded" for r in res2):
            _trigger_box_collect(boxes[1])
            still_on_sensor = any(
                e.has_data and not e.inoperable
                for e in ctx.vessel.parts.experiments
                if any(t.lower() in e.name.lower() for t in REPEATABLE_EXPS)
            )
            if still_on_sensor:
                _trigger_box_collect(boxes[0])

    _dump_uncollected_repeatables(ctx.vessel, REPEATABLE_EXPS)
    return recorded1


def _dual_copy_polar_sweep(
    ctx,
    *,
    label: str,
    target_grav_biomes: int = 17,
    max_orbits: float = 45.0,
    warp_factor: int = 4,
    min_science: float = 1.0,
) -> int:
    """Rails-warp in polar Mun orbit, collecting dual copies of every fresh biome into ESU #1 & #2."""
    seen: set[str] = set()
    grav_seen: set[str] = set()
    period = ctx.vessel.orbit.period
    if not period or period <= 0.0 or period > 1e7:
        period = 3200.0
    start_ut = ctx.sc.ut
    end_ut = start_ut + max_orbits * period
    total_recorded = 0
    last_info = 0.0
    last_debug = 0.0

    log.info(
        "Starting %s dual-copy sweep (target=%d GRAVMAX biomes, max=%.0f orbits / %.1f h). %s",
        label,
        target_grav_biomes,
        max_orbits,
        (max_orbits * period) / 3600.0,
        " | ".join(_box_counts(ctx.vessel)),
    )

    def _fresh_subject_ids(vessel) -> list[str]:
        fresh = []
        for exp in vessel.parts.experiments:
            if not any(t.lower() in exp.name.lower() or t.lower() in exp.title.lower() for t in SWEEP_EXPS):
                continue
            try:
                if exp.inoperable or exp.has_data or not exp.available:
                    continue
                subj = exp.science_subject
                if subj is None or subj.id in seen:
                    continue
                remaining = max(0.0, subj.science_cap - subj.science)
                if subj.is_complete or remaining < min_science:
                    seen.add(subj.id)
                    continue
                fresh.append(subj.id)
            except (krpc.error.RemoteError, krpc.error.ServerError):
                continue
        return fresh

    try:
        while len(grav_seen) < target_grav_biomes and ctx.sc.ut < end_ut:
            v = ctx.vessel
            now = time.monotonic()
            fresh = _fresh_subject_ids(v)
            if fresh:
                stop_warp(ctx)
                time.sleep(0.35)
                v = ctx.vessel
                fresh_now = _fresh_subject_ids(v)
                if fresh_now:
                    recorded = _collect_dual_copy_zone(ctx, seen, min_science=min_science)
                    seen.update(fresh_now)
                    for sid in fresh_now:
                        if GRAVIOLI.lower() in sid.lower():
                            grav_seen.add(sid)
                    total_recorded += len(recorded)
                    if recorded:
                        log.info(
                            "%s [GRAV %d/%d | +%d exp]: biome=%s | %s",
                            label,
                            len(grav_seen),
                            target_grav_biomes,
                            len(recorded),
                            v.biome,
                            " | ".join(_box_counts(ctx.vessel)),
                        )
                continue

            hold_warp(ctx, rails=warp_factor)
            orbits_done = (ctx.sc.ut - start_ut) / period
            if now - last_debug >= 3.0:
                log.debug(
                    "%s [GRAV %d/%d]: Alt %.1f km | biome=%s | %.1f/%.0f orbits",
                    label,
                    len(grav_seen),
                    target_grav_biomes,
                    v.flight().mean_altitude / 1000.0,
                    v.biome,
                    orbits_done,
                    max_orbits,
                )
                last_debug = now
            if now - last_info >= 25.0:
                log.info(
                    "%s progress: GRAV %d/%d biomes | %.1f/%.0f orbits | %s",
                    label,
                    len(grav_seen),
                    target_grav_biomes,
                    orbits_done,
                    max_orbits,
                    " | ".join(_box_counts(ctx.vessel)),
                )
                last_info = now
            time.sleep(0.25)
    finally:
        stop_warp(ctx)

    log.info(
        "%s sweep complete: %d/%d GRAVMAX biomes (%d unique experiments x2 copies). %s",
        label,
        len(grav_seen),
        target_grav_biomes,
        total_recorded,
        " | ".join(_box_counts(ctx.vessel)),
    )
    return len(grav_seen)


def _plan_and_execute_aligned_tei(ctx, craft, kerbin_pe_km: float = HESTIA_ALT_KM) -> None:
    """Wait in polar Mun orbit until MechJeb moon_return finds an aligned low-dV TEI window."""
    best_dv = float("inf")
    step_hours = 4.0
    max_checks = 22  # ~3.6 Earth days (> half Mun orbital period of ~3.2 Kerbin days)

    for attempt in range(max_checks):
        clear_nodes(ctx)
        moon_return(ctx, kerbin_pe_km=kerbin_pe_km, execute=False, wait_comms=True)
        nodes = ctx.vessel.control.nodes
        if not nodes:
            craft.hand_over("MechJeb moon_return did not create a maneuver node.")
            return
        dv = float(nodes[0].delta_v)
        best_dv = min(best_dv, dv)
        log.info("TEI check [%d/%d]: planned dV = %.1f m/s (threshold <= %.0f m/s).", attempt + 1, max_checks, dv, TEI_MAX_DV_MS)
        if dv <= TEI_MAX_DV_MS:
            log.info("Aligned polar TEI window found (%.1f m/s) — executing burn.", dv)
            match execute_next_node(ctx, wait_comms=True):
                case Ok():
                    clear_nodes(ctx)
                    return
                case other:
                    craft.hand_over(f"TEI burn did not complete cleanly: {other}")
                    return

        clear_nodes(ctx)
        if attempt + 1 < max_checks:
            warp_to(ctx, ctx.sc.ut + step_hours * 3600.0, label=f"TEI plane alignment +{step_hours:.0f}h")

    # Fallback: re-plan at current time and let operator decide if plane alignment didn't drop below threshold.
    moon_return(ctx, kerbin_pe_km=kerbin_pe_km, execute=False, wait_comms=True)
    dv_now = float(ctx.vessel.control.nodes[0].delta_v) if ctx.vessel.control.nodes else 0.0
    craft.hand_over(
        f"Best polar TEI seen was {best_dv:.1f} m/s (current {dv_now:.1f} m/s > {TEI_MAX_DV_MS:.0f} m/s). "
        "Review/execute TEI node manually, then press ENTER to warp to Kerbin SOI."
    )


with Mission("Artemis 1") as mission:
    craft = mission.craft(stages=["boosters", "core", "csm", "sm_sep", "drogues", "mains"])

    if mission.step("launch"):
        crew_names = [c.name for c in craft.vessel.crew]
        if len(crew_names) < 1:
            craft.abort("Artemis 1 requires at least 1 crewmember onboard (MoonOrbit).")
        if not _has_active_contract(mission.ctx.sc, "First Crewed Orbit of The Mun"):
            craft.abort("Accept 'First Crewed Orbit of The Mun' (MoonOrbit) in Mission Control before launching.")
        log.info("Artemis 1 crew manifest (%d): %s", len(crew_names), ", ".join(crew_names))
        match craft.launch_to_orbit(alt_km=HESTIA_ALT_KM, inc_deg=0.0, stop_at="csm", rendezvous_target="Hestia 1"):
            case Ok():
                pass
            case Failed(reason=msg):
                craft.abort(f"Launch failed: {msg}")

    if mission.step("rendezvous_outbound"):
        match craft.rendezvous("Hestia 1", distance_m=80.0):
            case Ok():
                pass
            case Failed(reason=msg):
                craft.hand_over(f"Outbound rendezvous with Hestia 1 failed: {msg}")

    if mission.step("dock_refuel"):
        match craft.dock_with("Hestia 1", speed_limit=0.5):
            case Ok():
                time.sleep(2.0)
            case Failed(reason=msg):
                craft.hand_over(f"Outbound docking with Hestia 1 failed: {msg}")

        mission.wait_for_player(
            "Docked at Hestia 1. Unlock Rockomax Jumbo-64 flow arrows, top up Artemis 1 LF/Ox, MP, and Snacks to 100%, "
            "re-lock Jumbo-64 if desired, right-click Artemis 1 Mk1-3 -> 'Control From Here', then press ENTER to undock."
        )

    if mission.step("undock_outbound"):
        match craft.undock(settle_s=10.0):
            case Ok():
                pass
            case Failed(reason=msg):
                craft.hand_over(f"Undock from Hestia 1 failed: {msg}")

        if "hestia" in craft.vessel.name.lower():
            artemis = [v for v in mission.ctx.sc.vessels if "artemis" in v.name.lower() and "debris" not in v.name.lower()]
            if artemis:
                mission.ctx.sc.active_vessel = artemis[0]
                time.sleep(1.5)
                log.info("Switched active vessel back to %s.", craft.vessel.name)
            else:
                craft.hand_over("Active vessel is Hestia 1 after undock — switch to Artemis 1 manually.")

        log.info("Post-refuel Artemis 1 stage dV: %.0f m/s.", craft.stage_dv_ms)
        mission.wait_for_player(
            f"Undocked ({craft.stage_dv_ms:.0f} m/s dV). Verify 'Launch a New Vessel' is still green on MoonOrbit "
            "and Poodle is active, then press ENTER to burn TLI to The Mun."
        )

    if mission.step("tli"):
        if craft.body_name == "Kerbin":
            nxt = craft.vessel.orbit.next_orbit
            if nxt is None or nxt.body.name != "Mun":
                match craft.transfer_to("Mun", plan_capture=False):
                    case Ok():
                        pass
                    case other:
                        craft.hand_over(f"TLI burn did not complete cleanly: {other}")

            nxt = craft.vessel.orbit.next_orbit
            if nxt is not None and nxt.body.name == "Mun":
                pred_pe = nxt.periapsis_altitude / 1000.0
                log.info("Predicted Mun Pe = %.1f km (target %.1f km).", pred_pe, LOW_MUN_ALT_KM)
                if pred_pe < 35.0 or pred_pe > 200.0:
                    try:
                        craft.course_correction(pe_km=LOW_MUN_ALT_KM)
                    except RuntimeError as exc:
                        log.warning("Mid-course correction skipped (%s); Mun SOI guard will tune Pe.", exc)

            craft.warp_to_soi("Mun", lead_s=30.0)

    if mission.step("mun_polar_capture"):
        if craft.body_name != "Mun":
            craft.abort(f"Expected Mun SOI for polar capture, currently at {craft.body_name}.")

        pe_km = craft.vessel.orbit.periapsis_altitude / 1000.0
        if pe_km < 38.0 or pe_km > 90.0:
            log.info("Mun SOI safety guard: Pe = %.1f km -> adjusting to %.1f km.", pe_km, LOW_MUN_ALT_KM)
            craft.change_periapsis(LOW_MUN_ALT_KM, at="x_from_now", lead_time=45.0)

        o = craft.vessel.orbit
        if o.eccentricity >= 1.0:
            log.info("Capturing into elliptical %.1f x %.0f km Mun orbit.", LOW_MUN_ALT_KM, CAPTURE_AP_KM)
            try:
                craft.change_apoapsis(CAPTURE_AP_KM, at="periapsis")
            except RuntimeError as exc:
                log.warning("Elliptical capture failed (%s); circularizing at Pe instead.", exc)
                craft.circularize(at="periapsis")

        o = craft.vessel.orbit
        inc_now = math.degrees(o.inclination)
        if abs(inc_now - POLAR_INC_DEG) > 2.5:
            if o.apoapsis_altitude / 1000.0 < 800.0:
                log.info("Raising Mun Ap to %.0f km for low-dV polar plane change.", CAPTURE_AP_KM)
                craft.change_apoapsis(CAPTURE_AP_KM, at="periapsis")
            log.info("Executing high-Ap polar plane change (%.1f° -> %.1f°).", inc_now, POLAR_INC_DEG)
            craft.change_inclination(
                POLAR_INC_DEG,
                at="x_from_now",
                lead_time=max(60.0, craft.vessel.orbit.time_to_apoapsis),
            )

        o = craft.vessel.orbit
        if abs(o.periapsis_altitude / 1000.0 - LOW_MUN_ALT_KM) > 2.0:
            craft.change_periapsis(LOW_MUN_ALT_KM, at="apoapsis")
        if abs(o.apoapsis_altitude / 1000.0 - LOW_MUN_ALT_KM) > 2.0:
            craft.circularize(at="periapsis")

        o = craft.vessel.orbit
        log.info(
            "Polar Low Mun orbit established: %.2f x %.2f km | inc %.2f° | dV rem %.0f m/s.",
            o.apoapsis_altitude / 1000.0,
            o.periapsis_altitude / 1000.0,
            math.degrees(o.inclination),
            craft.stage_dv_ms,
        )

    if mission.step("mun_science_low"):
        _dual_copy_polar_sweep(
            mission.ctx,
            label="Mun Low (52.5 km)",
            target_grav_biomes=17,
            max_orbits=45.0,
            warp_factor=4,
        )
        mission.wait_for_player(
            "Low Mun dual-copy sweep done. Perform any EVA Report / EVA Science Kit (or Scientist Goo reset) now, "
            "then press ENTER to raise orbit to 64.5 km for High Mun GRAVMAX sweep."
        )

    if mission.step("mun_raise_high"):
        log.info("Raising polar orbit 52.5 km -> %.1f km (n = 41.5, ~12 m/s).", HIGH_MUN_ALT_KM)
        craft.change_apoapsis(HIGH_MUN_ALT_KM, at="periapsis")
        craft.circularize(at="apoapsis")
        o = craft.vessel.orbit
        log.info(
            "Polar High Mun orbit established: %.2f x %.2f km | inc %.2f° | dV rem %.0f m/s.",
            o.apoapsis_altitude / 1000.0,
            o.periapsis_altitude / 1000.0,
            math.degrees(o.inclination),
            craft.stage_dv_ms,
        )

    if mission.step("mun_science_high"):
        _dual_copy_polar_sweep(
            mission.ctx,
            label="Mun High (64.5 km)",
            target_grav_biomes=17,
            max_orbits=42.0,
            warp_factor=4,
        )

    if mission.step("tei"):
        if craft.body_name == "Mun":
            _plan_and_execute_aligned_tei(mission.ctx, craft, kerbin_pe_km=HESTIA_ALT_KM)
            craft.warp_to_soi("Kerbin", lead_s=30.0)

    if mission.step("kerbin_capture"):
        if craft.body_name != "Kerbin":
            craft.abort(f"Expected Kerbin SOI for capture, currently at {craft.body_name}.")

        pe_km = craft.vessel.orbit.periapsis_altitude / 1000.0
        if pe_km < 120.0 or pe_km > 190.0:
            log.info("Kerbin SOI entry guard: Pe = %.1f km -> adjusting to %.1f km.", pe_km, HESTIA_ALT_KM)
            craft.change_periapsis(HESTIA_ALT_KM, at="x_from_now", lead_time=60.0)

        inc_deg = math.degrees(craft.vessel.orbit.inclination)
        if inc_deg > 1.5:
            log.info("Trimming Kerbin return inclination (%.2f° -> 0.0°) at high altitude.", inc_deg)
            try:
                craft.change_inclination(0.0, at="eq_nearest_ad")
            except RuntimeError as exc:
                log.warning("High-altitude inclination trim skipped (%s); rendezvous will match planes.", exc)

        log.info("Propulsive Kerbin Orbit Insertion at Pe (~%.1f km).", craft.vessel.orbit.periapsis_altitude / 1000.0)
        match craft.circularize(at="periapsis"):
            case Ok():
                pass
            case other:
                craft.hand_over(f"Kerbin capture circularization failed: {other}")

        log.info("Captured in LKO: %s | dV rem %.0f m/s.", mission.ctx.status_line(), craft.stage_dv_ms)

    if mission.step("hestia_science_drop"):
        match craft.rendezvous("Hestia 1", distance_m=30.0):
            case Ok():
                pass
            case Failed(reason=msg):
                craft.hand_over(f"Return rendezvous with Hestia 1 failed: {msg}")

        mission.wait_for_player(
            "Station-keeping 30 m off Hestia 1 (DO NOT hard-dock — preserves MoonOrbit NewVessel GUID).\n"
            "  1. EVA -> Take Data from ESU #1 -> jetpack to Hestia 1 -> board PMA-4 'Nature' -> Process in Lab (Copy #1).\n"
            "  2. Jetpack back to Artemis 1 -> Take Data from ESU #2 -> board Mk1-3 (Copy #2 safe above heat shield).\n"
            "  3. Close Service Bay if opened, verify all crew aboard Mk1-3, then press ENTER to deorbit."
        )

    if mission.step("deorbit"):
        craft.change_periapsis(30.0, at="apoapsis")
        craft.warp_to_altitude(80.0, falling=True)
        craft.lock_sas_retrograde(settle_s=4.0, retract_antennas=True)
        craft.stage_to("sm_sep")

    if mission.step("recovery"):
        craft.reenter_and_land(collect_science=False)
