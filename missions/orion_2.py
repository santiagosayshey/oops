"""Orion 2 — Apollo-Style Crewed Minmus Flats Landing, Polar LOR & Hestia 1 Lab Supply.

Single-vessel CSM mission profile (Athena 2 CSM + Phoebe 2 LEM on Kronos 1):
  1. Launch Orion 2 (>= 3 crew in Athena 2 Pandora: Pilot + Bob + Bill; 0 crew in Phoebe 2) on
     Kronos 1 to 100 km equatorial LKO (fairing drop @ 55 km, LES drop @ 60 km, S2 attached).
  2. Kronos 1 S2 (Vulture) matches orbital plane with Minmus and executes Mun-safe Minmus TMI.
  3. Post-TMI Transposition & Docking (operator handover): PAW -> Decouple Athena 2 bottom TD-25
     (Stage 6 — do NOT Spacebar, Poodle is in Stage 6), flip 180 deg, hard-dock nose-to-nose onto
     Phoebe 2, PAW -> Decouple Phoebe 2 bottom TD-12 Decoupler (Decoupler.1, Stage 5) from Kronos 1 S2,
     run `orion_2_s2_disposal.py` on Kronos 1 S2 for zero-debris Minmus impact, return to Orion 2.
  4. Course correction (Pe 25 km) -> Minmus SOI -> 25 km capture -> 85 deg polar orbit.
  5. Targeted Space Low (25 km) dual-copy Crew Report sweep for untouched biomes (Flats, Slopes)
     -> single climb to 45 km circular polar LOR park orbit (zero altitude yo-yo; Space High
     science is already 100% complete at Minmus).
  6. Operator handover for crewed Phoebe 2 multi-biome Minmus mission (`orion_2_phoebe.py`): transfer
     Bob + Bill into Phoebe 2, undock from 45 km park, land on sunlit Flats, dual-copy surface
     science + EVA/Surface Sample/Flag/Breaking Ground, up to 2 KER-gated Descent-Stage hops via
     15 km polar orbit (Greater Flats -> Midlands, |lat| <= 55 deg), wait on surface for zero-plane-
     change window, launch into 20 km polar orbit, phase upward to 45 km LOR hard-dock, transfer
     Bob + Bill + surface science back into Athena 2, undock & impact empty Phoebe 2 Ascent Stage.
  7. Aligned polar Minmus return -> Kerbin SOI Pe 122 km -> high-Ap equatorial trim -> 122 km LKO
     capture -> rendezvous 100 m off Hestia 1 (un-docked EVA delivery of Copy #1 into PMA-4
     'Nature' lab while keeping Copy #2 safe on Athena 2 for Kerbin recovery).
  8. Deorbit (Pe 36 km) -> warp to 120 km -> SAS Retrograde -> decouple Service Module (HeatShield2
     Decoupler.2, immune to stage renumbering) -> RealChute splashdown & recovery (closes KARA
     Explore Minmus (Crew)).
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

log = get_logger("orion_2")

LKO_ALT_KM = 100.0
MINMUS_LOW_ALT_KM = 25.0
MINMUS_PARK_ALT_KM = 45.0
MINMUS_POLAR_INC_DEG = 85.0
KERBIN_CAPTURE_PE_KM = 122.0  # Cleanly above KSP's 120 km 100x rails-warp threshold.
HESTIA_STANDOFF_M = 100.0
TEI_MAX_DV_MS = 220.0  # Aligned polar Minmus return is ~110-205 m/s; avoid costly out-of-plane burn.

# Magnetometer InSpaceLow/High and GRAVMAX 9/9 are already complete at Minmus;
# include repeatable orbital instruments here to catch untouched Flats/Slopes Crew Reports cleanly.
LOW_SWEEP_EXPS = (CREW_REPORT, GRAVIOLI, THERMOMETER, BAROMETER)


def _decouple_part(vessel, part_name: str, *, neighbor_name: str | None = None) -> bool:
    """Explicitly trigger ModuleDecouple on matching part(s), optionally filtered by adjacent part name."""
    triggered = False
    for part in vessel.parts.with_name(part_name):
        dec = part.decoupler
        if dec is None or dec.decoupled:
            continue
        if neighbor_name is not None:
            neighbors = {c.name for c in part.children}
            if part.parent is not None:
                neighbors.add(part.parent.name)
            if neighbor_name not in neighbors:
                continue
        log.info("Decoupling %s directly (%s).", part.title, part.name)
        dec.decouple()
        triggered = True
    return triggered


def _dual_copy_low_crew_sweep(
    ctx,
    *,
    target_crew_reports: int = 2,
    max_orbits: float = 6.0,
    warp_factor: int = 3,
    min_science: float = 1.0,
) -> int:
    """Rails-warp in 25 km polar Minmus orbit capturing dual copies of untouched Space Low Crew Reports."""

    def _athena_boxes(vessel) -> list:
        csm = [
            p
            for p in vessel.parts.all
            if p.name == "ScienceBox" and p.parent is not None and p.parent.name == "command-25-1"
        ]
        return csm if csm else [p for p in vessel.parts.all if p.name == "ScienceBox"]

    def _trigger_box(part) -> bool:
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

    def _box_summary(vessel) -> str:
        parts = []
        for idx, box in enumerate(_athena_boxes(vessel), start=1):
            val = "?"
            for mod in box.modules:
                if mod.name == "ModuleScienceContainer":
                    for fld in mod.field_list:
                        if "data" in fld.gui_name.lower() or "stored" in fld.gui_name.lower():
                            val = str(fld.value)
                            break
            parts.append(f"Athena-ESU#{idx}={val}")
        return " | ".join(parts)

    def _dump_repeatables(vessel) -> None:
        for exp in vessel.parts.experiments:
            if not any(t.lower() in exp.name.lower() or t.lower() in exp.title.lower() for t in LOW_SWEEP_EXPS):
                continue
            try:
                if exp.has_data and not exp.inoperable:
                    if hasattr(exp, "dump"):
                        exp.dump()
                    elif hasattr(exp, "reset"):
                        exp.reset()
            except Exception:
                pass

    def _fresh_subjects(vessel, seen_ids: set[str]) -> list[str]:
        fresh = []
        for exp in vessel.parts.experiments:
            if not any(t.lower() in exp.name.lower() or t.lower() in exp.title.lower() for t in LOW_SWEEP_EXPS):
                continue
            try:
                if exp.inoperable or exp.has_data or not exp.available:
                    continue
                subj = exp.science_subject
                if subj is None or subj.id in seen_ids:
                    continue
                if subj.is_complete or max(0.0, subj.science_cap - subj.science) < min_science:
                    seen_ids.add(subj.id)
                    continue
                fresh.append(subj.id)
            except (krpc.error.RemoteError, krpc.error.ServerError):
                continue
        return fresh

    seen: set[str] = set()
    crew_seen: set[str] = set()
    period = ctx.vessel.orbit.period
    if not period or period <= 0.0 or period > 1e7:
        period = 1750.0
    start_ut = ctx.sc.ut
    end_ut = start_ut + max_orbits * period
    total_recorded = 0
    last_info = 0.0
    last_debug = 0.0

    log.info(
        "Starting Minmus Low (25 km) dual-copy Crew Report sweep (target=%d untouched biomes: Flats/Slopes, "
        "max=%.0f orbits / %.1f h). %s",
        target_crew_reports,
        max_orbits,
        (max_orbits * period) / 3600.0,
        _box_summary(ctx.vessel),
    )

    try:
        while len(crew_seen) < target_crew_reports and ctx.sc.ut < end_ut:
            v = ctx.vessel
            now = time.monotonic()
            if _fresh_subjects(v, seen):
                stop_warp(ctx)
                time.sleep(0.35)
                v = ctx.vessel
                fresh_now = _fresh_subjects(v, seen)
                if fresh_now:
                    boxes = _athena_boxes(v)
                    res1 = run_science(
                        ctx,
                        experiments=LOW_SWEEP_EXPS,
                        on_data=KEEP,
                        min_science=min_science,
                        force=False,
                        one_per_type=True,
                    )
                    rec1 = [r for r in res1 if r.status == "recorded"]
                    if rec1 and boxes:
                        _trigger_box(boxes[0])
                        if len(boxes) >= 2:
                            res2 = run_science(
                                ctx,
                                experiments=LOW_SWEEP_EXPS,
                                on_data=KEEP,
                                min_science=min_science,
                                force=False,
                                one_per_type=True,
                            )
                            if any(r.status == "recorded" for r in res2):
                                _trigger_box(boxes[1])
                                still_on_sensor = any(
                                    e.has_data and not e.inoperable
                                    for e in ctx.vessel.parts.experiments
                                    if any(t.lower() in e.name.lower() for t in LOW_SWEEP_EXPS)
                                )
                                if still_on_sensor:
                                    _trigger_box(boxes[0])
                    _dump_repeatables(ctx.vessel)
                    seen.update(fresh_now)
                    for sid in fresh_now:
                        if CREW_REPORT.lower() in sid.lower():
                            crew_seen.add(sid)
                    total_recorded += len(rec1)
                    if rec1:
                        log.info(
                            "Minmus Low [Crew %d/%d | +%d exp]: biome=%s | %s",
                            len(crew_seen),
                            target_crew_reports,
                            len(rec1),
                            v.biome,
                            _box_summary(ctx.vessel),
                        )
                continue

            hold_warp(ctx, rails=warp_factor)
            orbits_done = (ctx.sc.ut - start_ut) / period
            if now - last_debug >= 3.0:
                log.debug(
                    "Minmus Low [Crew %d/%d]: Alt %.1f km | biome=%s | %.1f/%.0f orbits",
                    len(crew_seen),
                    target_crew_reports,
                    v.flight().mean_altitude / 1000.0,
                    v.biome,
                    orbits_done,
                    max_orbits,
                )
                last_debug = now
            if now - last_info >= 25.0:
                log.info(
                    "Minmus Low progress: Crew %d/%d | %.1f/%.0f orbits | %s",
                    len(crew_seen),
                    target_crew_reports,
                    orbits_done,
                    max_orbits,
                    _box_summary(ctx.vessel),
                )
                last_info = now
            time.sleep(0.25)
    finally:
        stop_warp(ctx)

    log.info(
        "Minmus Low sweep complete: %d/%d fresh Crew Reports (%d unique experiments x2 copies). %s",
        len(crew_seen),
        target_crew_reports,
        total_recorded,
        _box_summary(ctx.vessel),
    )
    return len(crew_seen)


def _plan_and_execute_aligned_tei(ctx, craft, kerbin_pe_km: float = KERBIN_CAPTURE_PE_KM) -> None:
    """Find and execute an aligned low-dV polar Minmus return burn (Orion 1 / Artemis 1 pattern)."""
    best_dv = float("inf")
    step_hours = 12.0  # 2 Kerbin days per check; 15 checks (168 h) cover > half Minmus orbital period (~150 h).
    max_checks = 15

    for attempt in range(max_checks):
        clear_nodes(ctx)
        try:
            moon_return(ctx, kerbin_pe_km=kerbin_pe_km, execute=False, wait_comms=True)
        except RuntimeError as exc:
            log.warning("Minmus return check [%d/%d] failed (%s); stepping +%.0fh.", attempt + 1, max_checks, exc, step_hours)
            if attempt + 1 < max_checks:
                warp_to(ctx, ctx.sc.ut + step_hours * 3600.0, label=f"TEI alignment +{step_hours:.0f}h")
            continue

        nodes = ctx.vessel.control.nodes
        if not nodes:
            craft.hand_over("MechJeb moon_return did not create a maneuver node.")
            return
        dv = float(nodes[0].delta_v)
        best_dv = min(best_dv, dv)
        log.info(
            "Minmus return check [%d/%d]: planned dV = %.1f m/s (threshold <= %.0f m/s).",
            attempt + 1,
            max_checks,
            dv,
            TEI_MAX_DV_MS,
        )
        if dv <= TEI_MAX_DV_MS:
            log.info("Aligned polar Minmus return window found (%.1f m/s) — executing burn.", dv)
            res = execute_next_node(ctx, wait_comms=True)
            clear_nodes(ctx)
            if isinstance(res, Ok):
                return
            craft.hand_over(f"Minmus return burn did not complete cleanly: {res}")
            return

        clear_nodes(ctx)
        if attempt + 1 < max_checks:
            warp_to(ctx, ctx.sc.ut + step_hours * 3600.0, label=f"TEI alignment +{step_hours:.0f}h")

    moon_return(ctx, kerbin_pe_km=kerbin_pe_km, execute=False, wait_comms=True)
    dv_now = float(ctx.vessel.control.nodes[0].delta_v) if ctx.vessel.control.nodes else 0.0
    craft.hand_over(
        f"Best polar Minmus return seen was {best_dv:.1f} m/s (current {dv_now:.1f} m/s > {TEI_MAX_DV_MS:.0f} m/s). "
        "Review/execute return node manually, then press Continue to warp to Kerbin SOI."
    )


with Mission("Orion 2") as mission:
    # Stage stop_at is derived dynamically from live cryoengine-vulture-1 on the pad so VAB stage edits
    # can never halt MechJeb autostaging early (VAB/Orion 2: S8 Manatee -> S7 Vulture -> ... -> S0 LES).
    craft = mission.craft()
    ctx = mission.ctx
    assert ctx is not None

    if mission.step("launch_lko"):
        craft.require_vessel(part_name="command-25-1", min_crew=3)
        if craft.vessel.situation.name == "pre_launch":
            if craft.vessel.parts.root.name != "command-25-1":
                craft.abort(
                    f"Root part is '{craft.vessel.parts.root.name}', not Athena 2 'command-25-1' — "
                    "re-root Orion 2 in VAB before rollout."
                )
            lem_cabins = craft.vessel.parts.with_name("mk2LanderCabin.v2")
            lem_crew = [c.name for cab in lem_cabins for c in cab.crew]
            if lem_crew:
                craft.abort(
                    f"Phoebe 2 Mk2 Lander Can has crew onboard at launch ({', '.join(lem_crew)}) — "
                    "seat all crew in Athena 2 Pandora for launch and transfer Bob + Bill in Minmus orbit."
                )
        if not craft.has_contract("Explore Minmus"):
            log.warning("Contract 'Explore Minmus (Crew)' not detected.")

        crew = [c.name for c in craft.vessel.crew]
        log.info("Orion 2 crew manifest (%d in Athena 2): %s.", len(crew), ", ".join(crew))
        craft.set_control_from_root()
        vultures = craft.vessel.parts.with_name("cryoengine-vulture-1")
        stop_stage = vultures[0].stage if vultures else 7
        log.info("Dynamic Kronos 1 S2 autostage stop derived from Vulture: Stage %d.", stop_stage)
        # Keep deploy_panels/deploy_antennas False during ascent so Phoebe 2's 4x SP-L never open inside AE-FF3 truss.
        craft.require(
            craft.launch_to_orbit(
                alt_km=LKO_ALT_KM,
                inc_deg=0.0,
                stop_at=stop_stage,
                fairing_alt_km=55.0,
                les_alt_km=60.0,
                deploy_panels=False,
                deploy_antennas=False,
                open_bays=False,
                countdown_s=10,
                hold_down_s=2,
            ),
            "Launch Orion 2 to 100 km LKO on Kronos 1",
        )
        if not mission.dry_run:
            allowed_parents = {"service-tank-25", "command-25-1", "service-tank-375"}
            sp_n = 0
            for sp in craft.vessel.parts.solar_panels:
                if sp.deployable and not sp.deployed and sp.part.parent and sp.part.parent.name in allowed_parents:
                    sp.deployed = True
                    sp_n += 1
            ant_n = 0
            for ant in craft.vessel.parts.antennas:
                if ant.deployable and not ant.deployed and ant.part.parent and ant.part.parent.name in allowed_parents:
                    ant.deployed = True
                    ant_n += 1
            log.info(
                "Extended Athena 2 + Kronos S2 payloads only (%d solar, %d antenna; Phoebe 2 kept stowed in truss).",
                sp_n,
                ant_n,
            )
            craft.screenshot("orion_2_lko")
            log.info("Circular 100 km LKO achieved on Kronos 1 S2 (%.0f m/s remaining).", craft.stage_dv_ms)

    if mission.step("tmi_burn"):
        craft.require_vessel(part_name="command-25-1", min_crew=3)
        craft.set_control_from_root()
        allowed_parents = {"service-tank-25", "command-25-1", "service-tank-375"}
        for sp in craft.vessel.parts.solar_panels:
            if sp.deployable and not sp.deployed and sp.part.parent and sp.part.parent.name in allowed_parents:
                sp.deployed = True
        for ant in craft.vessel.parts.antennas:
            if ant.deployable and not ant.deployed and ant.part.parent and ant.part.parent.name in allowed_parents:
                ant.deployed = True
        if craft.vessel.parts.with_name("cryoengine-vulture-1"):
            craft.activate_engines(part_name="cryoengine-vulture-1")
            for eng in craft.vessel.parts.engines:
                if eng.part.name in ("liquidEngine2-2.v2", "liquidEngine3.v2", "liquidEngineMini.v2") and eng.active:
                    eng.active = False

        if craft.body_name == "Kerbin":
            nxt = craft.vessel.orbit.next_orbit
            if nxt is None or nxt.body.name != "Minmus":
                craft.require(
                    craft.match_planes("Minmus", at="rel_highest_ad", min_rel_inc_deg=0.5),
                    "Match orbital plane with Minmus",
                )
                craft.require(
                    craft.transfer_to("Minmus", plan_capture=False, avoid_obstruction=True),
                    "Minmus TMI burn on Kronos 1 S2",
                )

            nxt = craft.vessel.orbit.next_orbit
            if nxt is None or nxt.body.name != "Minmus":
                log.warning("No direct Minmus encounter after TMI — attempting MechJeb course correction.")
                ctx.sc.target_body = ctx.sc.bodies["Minmus"]
                time.sleep(0.2)
                try:
                    craft.require(craft.course_correction(MINMUS_LOW_ALT_KM), "Post-TMI Minmus encounter trim")
                except RuntimeError as exc:
                    craft.hand_over(f"Post-TMI Minmus course correction failed ({exc}) — verify Minmus encounter.")

            nxt = craft.vessel.orbit.next_orbit
            if nxt is not None and nxt.body.name == "Minmus":
                log.info(
                    "Minmus TMI nominal: predicted Minmus Pe = %.1f km | Kronos 1 S2 rem dV = %.0f m/s.",
                    nxt.periapsis_altitude / 1000.0,
                    craft.stage_dv_ms,
                )
            else:
                craft.hand_over("No Minmus encounter detected after TMI — establish encounter before Transposition.")

    if mission.step("transposition_and_dock"):
        craft.require_vessel(part_name="command-25-1", min_crew=3)
        mission.disarm_all()
        pods = craft.vessel.parts.with_name("command-25-1")
        if pods and craft.vessel.parts.controlling != pods[0]:
            craft.vessel.parts.controlling = pods[0]
            log.info("Control point set to %s before Transposition & Docking.", pods[0].title)

        if not mission.dry_run:
            mission.wait_for_player(
                "Transposition & Docking handover on Minmus transfer trajectory:\n"
                "  1. Right-click Athena 2 bottom TD-25 (Decoupler.2, Stage 6) -> PAW Decouple\n"
                "     (DO NOT press Spacebar — Stage 6 also ignites Poodle!), back out ~20 m, flip 180 deg,\n"
                "     and dock nose-to-nose onto Phoebe 2's Clamp-O-Tron (manual RCS or MechJeb Docking UI).\n"
                "  2. Right-click Phoebe 2 bottom TD-12 Decoupler (Decoupler.1, Stage 5) -> PAW Decouple\n"
                "     from Kronos 1 S2 and pull Phoebe 2 clear.\n"
                "  3. Switch to Kronos 1 S2 ('[' / ']') and run `orion_2_s2_disposal.py` in Mission Control\n"
                "     for zero-debris Minmus impact (Pe -10 km).\n"
                "  4. Switch focus back to Orion 2 (Athena 2 + Phoebe 2) and press Continue to arm Poodle."
            )

        # Unconditional post-extraction verification & arming (Rule 4).
        craft.require_vessel(part_name="command-25-1", min_crew=3)
        if not craft.vessel.parts.with_name("mk2LanderCabin.v2"):
            craft.abort("Phoebe 2 (mk2LanderCabin.v2) is not docked to Athena 2 — complete T&D before continuing.")
        if craft.vessel.parts.with_name("fairingSize3"):
            craft.abort("Kronos 1 S2 (fairingSize3) is still attached — extract Phoebe 2 from S2 first.")
        pods = craft.vessel.parts.with_name("command-25-1")
        craft.vessel.parts.controlling = pods[0]
        for eng in craft.vessel.parts.engines:
            if eng.part.name in ("liquidEngine3.v2", "liquidEngineMini.v2") and eng.active:
                eng.active = False
                log.info("Safed docked Phoebe 2 engine (%s).", eng.part.title)
        craft.activate_engines(part_name="liquidEngine2-2.v2")
        craft.screenshot("orion_2_td_extracted")
        log.info("Athena 2 + Phoebe 2 stacked and Poodle armed (%.0f m/s dV).", craft.stage_dv_ms)

    if mission.step("minmus_capture_polar"):
        craft.require_vessel(part_name="command-25-1", min_crew=3)
        if not craft.vessel.parts.with_name("mk2LanderCabin.v2"):
            craft.abort("Phoebe 2 (mk2LanderCabin.v2) is not docked to Athena 2.")
        pods = craft.vessel.parts.with_name("command-25-1")
        craft.vessel.parts.controlling = pods[0]
        for eng in craft.vessel.parts.engines:
            if eng.part.name in ("liquidEngine3.v2", "liquidEngineMini.v2") and eng.active:
                eng.active = False
        craft.activate_engines(part_name="liquidEngine2-2.v2")

        if craft.body_name == "Kerbin":
            nxt = craft.vessel.orbit.next_orbit
            if nxt is None or nxt.body.name != "Minmus":
                ctx.sc.target_body = ctx.sc.bodies["Minmus"]
                time.sleep(0.2)
                try:
                    craft.require(craft.course_correction(MINMUS_LOW_ALT_KM), "Minmus course correction")
                except RuntimeError as exc:
                    craft.hand_over(f"Minmus course correction failed ({exc}).")
            else:
                pred_pe = nxt.periapsis_altitude / 1000.0
                log.info("Predicted Minmus Pe = %.1f km (target %.1f km).", pred_pe, MINMUS_LOW_ALT_KM)
                if pred_pe < 15.0 or pred_pe > 55.0:
                    ctx.sc.target_body = ctx.sc.bodies["Minmus"]
                    time.sleep(0.2)
                    try:
                        craft.require(craft.course_correction(MINMUS_LOW_ALT_KM), "Minmus Pe trim (25 km)")
                    except RuntimeError as exc:
                        log.warning("Mid-course trim skipped (%s); Minmus SOI guard will tune Pe.", exc)
            craft.warp_to_soi("Minmus", lead_s=30.0)

        if craft.body_name != "Minmus":
            craft.abort(f"Expected Minmus SOI for capture, currently at {craft.body_name}.")

        o = craft.vessel.orbit
        pe_km = o.periapsis_altitude / 1000.0
        if o.eccentricity >= 1.0 and (pe_km < 18.0 or pe_km > 60.0):
            log.info("Minmus SOI Pe guard: %.1f km -> %.1f km.", pe_km, MINMUS_LOW_ALT_KM)
            craft.require(
                craft.change_periapsis(MINMUS_LOW_ALT_KM, at="x_from_now", lead_time=45.0),
                "Minmus SOI Pe guard",
            )

        o = craft.vessel.orbit
        if o.eccentricity >= 1.0 or o.apoapsis_altitude / 1000.0 > MINMUS_LOW_ALT_KM + 10.0:
            craft.require(craft.circularize(at="periapsis"), "Minmus 25 km circular capture")

        inc_now = math.degrees(craft.vessel.orbit.inclination)
        if abs(inc_now - MINMUS_POLAR_INC_DEG) > 5.0:
            log.info("Cranking Minmus orbit to %.1f deg polar (from %.1f deg).", MINMUS_POLAR_INC_DEG, inc_now)
            craft.require(
                craft.change_inclination(MINMUS_POLAR_INC_DEG, at="eq_highest_ad"),
                "Minmus 85 deg polar plane change",
            )

        o = craft.vessel.orbit
        inc_final = math.degrees(o.inclination)
        if abs(inc_final - MINMUS_POLAR_INC_DEG) > 5.0:
            craft.hand_over(
                f"Minmus inclination is {inc_final:.1f} deg (expected {MINMUS_POLAR_INC_DEG:.0f} +/- 5 deg) — "
                "adjust to polar orbit."
            )
        log.info(
            "Polar Low Minmus orbit achieved: %.1f x %.1f km | inc %.1f deg | CSM dV %.0f m/s.",
            o.apoapsis_altitude / 1000.0,
            o.periapsis_altitude / 1000.0,
            inc_final,
            craft.stage_dv_ms,
        )

    if mission.step("minmus_low_crew_and_park"):
        # Orion 1 Lesson 2 & 3: sweep only the 2 untouched Space Low Crew Report biomes (Flats, Slopes)
        # at 25 km, then climb ONCE to 45 km circular polar park orbit (zero altitude yo-yo; Space High
        # is already 100% done; 45 km park vs 20 km Phoebe ascent gives upward LOR phasing above 5.7 km peaks).
        craft.require_vessel(part_name="command-25-1", min_crew=3)
        if craft.body_name != "Minmus":
            craft.abort(f"Expected Minmus orbit for Low sweep & 45 km park, currently at {craft.body_name}.")
        pods = craft.vessel.parts.with_name("command-25-1")
        craft.vessel.parts.controlling = pods[0]
        craft.activate_engines(part_name="liquidEngine2-2.v2")

        if craft.vessel.orbit.periapsis_altitude / 1000.0 < MINMUS_PARK_ALT_KM - 8.0:
            _dual_copy_low_crew_sweep(
                ctx,
                target_crew_reports=2,
                max_orbits=8.0,
                warp_factor=3,
                min_science=1.0,
            )

        if craft.vessel.orbit.apoapsis_altitude / 1000.0 < MINMUS_PARK_ALT_KM - 3.0:
            craft.require(
                craft.change_apoapsis(MINMUS_PARK_ALT_KM, at="periapsis"),
                "Raise Ap to 45 km LOR park orbit",
            )
        if craft.vessel.orbit.periapsis_altitude / 1000.0 < MINMUS_PARK_ALT_KM - 3.0:
            craft.require(
                craft.circularize(at="apoapsis"),
                "Circularize at 45 km LOR park orbit",
            )

        o = craft.vessel.orbit
        craft.screenshot("orion_2_minmus_45km_park")
        log.info(
            "Parked in %.1f x %.1f km polar Minmus LOR orbit (inc %.1f deg | CSM dV %.0f m/s).",
            o.apoapsis_altitude / 1000.0,
            o.periapsis_altitude / 1000.0,
            math.degrees(o.inclination),
            craft.stage_dv_ms,
        )

    if mission.step("phoebe_lor_handover"):
        craft.require_vessel(part_name="command-25-1", min_crew=3)
        mission.disarm_all()
        if not mission.dry_run:
            mission.wait_for_player(
                "Ready in 45 km polar Minmus LOR park orbit for crewed Phoebe 2 multi-biome landing:\n"
                "  1. Transfer Bob (Scientist) + Bill (Engineer) from Athena 2 into Phoebe 2 Mk2 Lander Can\n"
                "     (leaving Pilot aboard Athena 2 in 45 km polar orbit).\n"
                "  2. Right-click Phoebe 2 / Athena 2 nose Clamp-O-Tron -> Undock.\n"
                "  3. Switch focus to Phoebe 2 ('[' / ']') and run `orion_2_phoebe.py` in Mission Control\n"
                "     (Flats landing -> up to 2 KER-gated 15 km Descent-Stage hops: Greater Flats -> Midlands\n"
                "     within |lat| <= 55 deg -> zero-plane-change wait -> 20 km liftoff -> upward 45 km LOR\n"
                "     dock -> transfer Bob, Bill & science back to Athena 2 -> impact empty Phoebe 2).\n"
                "  4. Return focus to Orion 2 (Athena 2 solo, ALL crew back aboard) and press Continue."
            )

    if mission.step("return_to_hestia"):
        craft.require_vessel(part_name="command-25-1", min_crew=3)
        if craft.vessel.parts.with_name("mk2LanderCabin.v2"):
            craft.abort(
                "Phoebe 2 is still docked to Athena 2 — transfer Bob + Bill + science, undock, "
                "and dispose of empty Phoebe 2 before Minmus TEI."
            )
        pods = craft.vessel.parts.with_name("command-25-1")
        craft.vessel.parts.controlling = pods[0]
        craft.activate_engines(part_name="liquidEngine2-2.v2")

        if craft.body_name == "Minmus":
            _plan_and_execute_aligned_tei(ctx, craft, kerbin_pe_km=KERBIN_CAPTURE_PE_KM)
            craft.warp_to_soi("Kerbin", lead_s=30.0)

        if craft.body_name != "Kerbin":
            craft.abort(f"Expected Kerbin SOI for Hestia 1 capture, currently at {craft.body_name}.")

        o = craft.vessel.orbit
        pe_km = o.periapsis_altitude / 1000.0
        ap_km = o.apoapsis_altitude / 1000.0
        if (o.eccentricity >= 1.0 or ap_km > 400.0) and (pe_km < 90.0 or pe_km > 190.0):
            log.info("Kerbin SOI Pe guard: %.1f km -> %.0f km.", pe_km, KERBIN_CAPTURE_PE_KM)
            craft.require(
                craft.change_periapsis(KERBIN_CAPTURE_PE_KM, at="x_from_now", lead_time=60.0),
                "Kerbin SOI Pe guard",
            )

        # Proven Orion 1 / Hermes 2 sequence: capture Ap -> 6,000 km at Pe first, then flatten inclination at eq_highest_ad.
        inc_deg = math.degrees(craft.vessel.orbit.inclination)
        if inc_deg > 1.0:
            o = craft.vessel.orbit
            if o.eccentricity >= 1.0 or o.apoapsis_altitude / 1000.0 > 7000.0:
                log.info("Capturing to 6,000 km Ap at Pe before equatorial plane change (inc=%.2f deg).", inc_deg)
                craft.require(
                    craft.change_apoapsis(6000.0, at="periapsis"),
                    "Capture Kerbin Ap to 6,000 km for plane change",
                )
            inc_deg = math.degrees(craft.vessel.orbit.inclination)
            if inc_deg > 1.0:
                log.info("Flattening Minmus return inclination (%.2f deg -> 0.0 deg) at eq_highest_ad.", inc_deg)
                craft.require(
                    craft.change_inclination(0.0, at="eq_highest_ad"),
                    "Flatten Kerbin return inclination",
                )

        o = craft.vessel.orbit
        if o.eccentricity >= 1.0 or o.apoapsis_altitude / 1000.0 > KERBIN_CAPTURE_PE_KM + 25.0:
            craft.require(craft.circularize(at="periapsis"), "Kerbin 122 km LKO capture")

        log.info(
            "Captured in LKO (%.0f m/s dV rem) — rendezvousing to %.0f m off Hestia 1.",
            craft.stage_dv_ms,
            HESTIA_STANDOFF_M,
        )
        craft.require(
            craft.rendezvous("Hestia 1", body="Kerbin", distance_m=HESTIA_STANDOFF_M),
            f"Rendezvous {HESTIA_STANDOFF_M:.0f} m off Hestia 1",
        )
        craft.screenshot("orion_2_hestia_standoff")

        if not mission.dry_run:
            mission.wait_for_player(
                f"Holding {HESTIA_STANDOFF_M:.0f} m off Hestia 1 (un-docked standoff protects Explore Minmus vessel GUID\n"
                "and keeps clear of Hestia 1 solar trusses):\n"
                "  1. Optional lab drop: EVA from Athena 2 -> Take Data from Athena ScienceBox #1 (Copy #1) ->\n"
                "     jetpack to Hestia 1 -> board PMA-4 'Nature' -> Process/Store in Lab.\n"
                "  2. Jetpack back to Athena 2 -> verify Copy #2 (incl. Flats Surface Sample & Crew Reports)\n"
                "     stays safe inside Athena ScienceBox #2 / Pandora pod above HeatShield2 for recovery.\n"
                "  3. Confirm ALL Orion 2 crew (Pilot + Bob + Bill) are aboard Athena 2, then press Continue\n"
                "     to deorbit and splash down."
            )

    if mission.step("reentry_and_splashdown"):
        craft.require_vessel(part_name="command-25-1", min_crew=3)
        pods = craft.vessel.parts.with_name("command-25-1")
        craft.vessel.parts.controlling = pods[0]
        craft.activate_engines(part_name="liquidEngine2-2.v2")

        # Handle graceful undock if operator chose to berth during the Hestia 1 pause.
        if any(p.state == ctx.sc.DockingPortState.docked for p in craft.vessel.parts.docking_ports):
            craft.require(craft.undock(settle_s=8.0), "Undock from Hestia 1")
            craft.require_vessel(part_name="command-25-1", min_crew=3)
            pods = craft.vessel.parts.with_name("command-25-1")
            craft.vessel.parts.controlling = pods[0]
            craft.activate_engines(part_name="liquidEngine2-2.v2")

        if craft.vessel.orbit.periapsis_altitude / 1000.0 > 42.0:
            craft.require(craft.change_periapsis(36.0, at="apoapsis"), "Kerbin deorbit burn (Pe 36 km)")

        craft.warp_to_altitude(120.0, falling=True)
        craft.stow_payload(retract_panels=True, retract_antennas=True, close_bays=True)
        craft.lock_sas_retrograde(settle_s=4.0, retract_antennas=True)

        # Control-before-decouple (Rule 4): separate Service Module under HeatShield2 directly by part neighbor.
        pods = craft.vessel.parts.with_name("command-25-1")
        craft.vessel.parts.controlling = pods[0]
        if _decouple_part(craft.vessel, "Decoupler.2", neighbor_name="HeatShield2"):
            time.sleep(1.5)

        craft.require(
            craft.reenter_and_land(collect_science=False, arm_chutes_alt_km=15.0),
            "Athena 2 RealChute reentry & splashdown",
        )
        craft.screenshot("orion_2_splashdown")
