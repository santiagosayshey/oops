"""Artemis 3 — Crewed Mun 4-Biome Hopper LOR, Kronos 1 S2 BG Seismic Impact, Hestia 1 Stopover & KSC Return.

Single-vessel CSM + Kronos 1 mission profile (Athena 2 Pandora + Phoebe 3 on Kronos 1):
  1. ascent: Launch Artemis 3 (>= 3 crew in Athena 2 Pandora, 0 crew in Phoebe 3) on Kronos 1 to
     100 km equatorial LKO (fairing drop @ 55 km, LES drop @ 60 km, dynamic Vulture stop_stage).
     Extend ONLY Athena 2 + Kronos S2 payloads while keeping Phoebe 3 stowed for T&D.
  2. tli: Kronos 1 S2 executes Mun Hohmann transfer, guarded mid-course trim (Pe 35 km), and warps
     into Mun SOI.
  3. loi: Kronos 1 S2 performs Mun SOI Pe guard + circularization into 35 km Mun orbit (cleanly
     handling S2 BurnedOut if already captured with Pe >= 15 km), plus optional inclination trim to
     15.0 deg (aligns Site #1 Midland Craters at -15.0 deg S and Artemis 2 BG seismic station at
     -12.96 deg S) if S2 retains >= 45 m/s stack reserve (>= 200 m/s solo) for daylight BG impact.
  4. mun_tand_handoff (Checkpoint #1 — single unified stable-orbit handover, Rule 4):
     Operator separates Athena 2 (Separator.2), flips 180 deg & docks onto Phoebe 3, decouples
     Phoebe 3 from Kronos 1 S2 (EnginePlate2), runs `artemis_3_s2_disposal.py` on S2 FIRST,
     transfers landing crew into Phoebe 3 & runs `artemis_3_phoebe.py` (one-way 4-biome H4 hopper:
     Midland Craters -> Midlands -> Highlands -> East Farside Crater + upward Mun LOR), transfers
     all crew + 2x science sets into Athena 2, undocks empty Phoebe 3 ascent stage, focuses solo
     Athena 2, and presses Continue.
  5. mun_return: Unconditional solo Athena 2 arming (preserves Set 1 / Set 2 ScienceBox split) ->
     guarded Mun return (Kerbin Pe 122 km) -> Kerbin SOI Pe guard -> high-Ap equatorial plane
     flatten -> 122 km LKO capture.
  6. hestia_dock: Rendezvous (90 m) and hard-dock with Hestia 1 -> Checkpoint #2: move Set 1
     science into Hestia 1 MPL Lab, optional cooked science transmit & crew rotation, confirm Set 2
     science + returning crew in Athena 2, undock & back ~50 m clear on RCS, press Continue.
  7. ksc_reentry: Solo Athena 2 safety check -> daylight KSC-targeted deorbit (Pe 36 km) -> warp
     to 95 km -> stow payloads -> SAS Retrograde -> direct HeatShield2 Decoupler.2 SM separation ->
     RealChute atmospheric reentry & splashdown.
"""

from __future__ import annotations

import math
from pathlib import Path
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fsw import (
    BurnedOut,
    Mission,
    Ok,
    change_apoapsis,
    change_inclination,
    change_periapsis,
    circularize,
    clear_nodes,
    course_correction,
    execute_next_node,
    moon_return,
    set_smart_ass,
    transfer_to_body,
)
from fsw.log import get_logger

log = get_logger("artemis_3")

LKO_ALT_KM = 100.0
MUN_ORBIT_ALT_KM = 35.0
MUN_TARGET_INC_DEG = 15.0
MUN_ATHENA_TARGET_INC_DEG = 10.0  # Balanced plane trim when flying LOI on Athena 2 (no S2).
MUN_ATHENA_INC_MIN_SKIP_DEG = 8.5
MUN_ATHENA_INC_MAX_DV_MS = 95.0
S2_INC_TRIM_MIN_STACK_DV_MS = 180.0  # Keep >= 45 m/s stack (~200+ m/s solo) for daylight BG impact.
S2_INC_TRIM_RESERVE_MS = 45.0
KERBIN_CAPTURE_PE_KM = 122.0  # Cleanly above KSP's 120 km 100x rails-warp threshold.
HESTIA_STANDOFF_M = 90.0
KSC_DEORBIT_PE_KM = 36.0
CSM_S2_PAYLOAD_PARENTS = frozenset(
    {"service-tank-25", "command-25-1", "service-tank-375", "Size3MediumTank", "Size3SmallTank"}
)


def _guarded_node_burn(
    ctx,
    craft,
    planner_fn,
    *,
    max_dv_ms: float,
    max_wait_s: float,
    label: str,
    allow_burnout_capture: bool = False,
) -> bool:
    """Plan, guard (node exists, dV <= budget, UT in bounds), and execute a MechJeb node cleanly.

    Returns True when completed normally, or False when `allow_burnout_capture=True` and the burn
    ended on BurnedOut in a verified captured stable orbit (ecc < 1.0, Pe >= 15 km). All other
    failures abort immediately (Rule 10 — never fall through after hand_over).
    """
    clear_nodes(ctx)
    try:
        planner_fn()
    except RuntimeError as exc:
        clear_nodes(ctx)
        craft.abort(f"{label} node planning failed: {exc}")

    nodes = craft.vessel.control.nodes
    if not nodes:
        craft.abort(f"{label} did not create a maneuver node.")

    node = nodes[0]
    dv = float(node.delta_v)
    wait_s = float(node.ut - ctx.sc.ut)
    if dv > max_dv_ms:
        clear_nodes(ctx)
        craft.abort(f"{label} node dV {dv:.1f} m/s exceeds guard {max_dv_ms:.0f} m/s.")
    if wait_s < -5.0 or wait_s > max_wait_s:
        clear_nodes(ctx)
        craft.abort(f"{label} node wait {wait_s:.1f} s outside guard [0, {max_wait_s:.0f} s].")

    log.info("%s: planned dV=%.1f m/s in T-%.0f s.", label, dv, max(0.0, wait_s))
    res = execute_next_node(ctx, wait_comms=True)
    clear_nodes(ctx)
    if isinstance(res, Ok):
        return True
    if allow_burnout_capture and isinstance(res, BurnedOut):
        o = craft.vessel.orbit
        pe_km = o.periapsis_altitude / 1000.0
        if o.eccentricity < 1.0 and pe_km >= 15.0:
            log.warning(
                "%s ended on stage burnout, but vessel is safely captured in %.1f x %.1f km orbit.",
                label,
                o.apoapsis_altitude / 1000.0,
                pe_km,
            )
            return False
    craft.abort(f"{label} execution failed: {res}")
    return False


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


def _extend_csm_s2_payloads(vessel) -> tuple[int, int]:
    """Extend Athena 2 + Kronos 1 S2 deployables while keeping Phoebe 3 stowed until T&D."""
    sp_n = 0
    for sp in vessel.parts.solar_panels:
        if sp.deployable and not sp.deployed and sp.part.parent and sp.part.parent.name in CSM_S2_PAYLOAD_PARENTS:
            sp.deployed = True
            sp_n += 1
    ant_n = 0
    for ant in vessel.parts.antennas:
        if ant.deployable and not ant.deployed and ant.part.parent and ant.part.parent.name in CSM_S2_PAYLOAD_PARENTS:
            ant.deployed = True
            ant_n += 1
    return sp_n, ant_n


with Mission("Artemis 3") as mission:
    craft = mission.craft()
    ctx = mission.ctx
    assert ctx is not None

    def _arm_transfer_engine() -> bool:
        """Lock root control and arm Kronos 1 S2 Vulture (if attached) or Athena 2 Poodle (Apollo T&D stack).

        Returns True when Kronos 1 S2 is attached, False when flying on Athena 2 Poodle.
        """
        craft.set_control_from_root()
        if craft.vessel.parts.with_name("cryoengine-vulture-1"):
            craft.activate_engines(part_name="cryoengine-vulture-1")
            for eng in craft.vessel.parts.engines:
                if eng.part.name in ("liquidEngine2-2.v2", "liquidEngine3.v2") and eng.active:
                    eng.active = False
            return True

        # CRITICAL (Apollo T&D crossfeed lock): Phoebe 3 has 4x spherical tanks at prio=10 vs Athena 2
        # at prio=0 — disable crossfeed on EVERY docking port BEFORE arming Poodle!
        for dp in craft.vessel.parts.docking_ports:
            for mod in dp.part.modules:
                if mod.name != "ModuleDockingNode":
                    continue
                for ev in mod.event_list:
                    if "disable crossfeed" in ev.gui_name.lower() and ev.active:
                        ev.trigger()
                        log.info("Disabled docking crossfeed on %s (protects Phoebe 3 lander tanks).", dp.part.title)
                        time.sleep(0.15)

        for eng in craft.vessel.parts.engines:
            if eng.part.name == "liquidEngine3.v2" and eng.active:
                eng.active = False
                log.info("Safed docked Phoebe 3 engine (%s).", eng.part.title)
        craft.activate_engines(part_name="liquidEngine2-2.v2")
        return False

    if mission.step("ascent"):
        craft.require_vessel(part_name="command-25-1", min_crew=3)
        if craft.vessel.situation.name == "pre_launch":
            if craft.vessel.parts.root.name != "command-25-1":
                craft.abort(
                    f"Root part is '{craft.vessel.parts.root.name}', not Athena 2 'command-25-1' — "
                    "re-root Artemis 3 in VAB before rollout."
                )
            lem_pods = craft.vessel.parts.with_name("mk1-3pod")
            lem_crew = [c.name for pod in lem_pods for c in pod.crew]
            if lem_crew:
                craft.abort(
                    f"Phoebe 3 mk1-3pod has crew onboard at launch ({', '.join(lem_crew)}) — "
                    "seat all crew in Athena 2 Pandora under LES and transfer in Mun orbit."
                )

        crew = [c.name for c in craft.vessel.crew]
        log.info("Artemis 3 crew manifest (%d in Athena 2): %s.", len(crew), ", ".join(crew))
        craft.set_control_from_root()
        vultures = craft.vessel.parts.with_name("cryoengine-vulture-1")
        stop_stage = vultures[0].stage if vultures else 9
        log.info("Dynamic Kronos 1 S2 autostage stop derived from Vulture: Stage %d.", stop_stage)

        res = craft.launch_to_orbit(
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
        )
        if not isinstance(res, Ok):
            craft.abort(f"Launch Artemis 3 to 100 km LKO failed: {res}")

        if not mission.dry_run:
            sp_n, ant_n = _extend_csm_s2_payloads(craft.vessel)
            log.info(
                "Extended Athena 2 + Kronos S2 payloads only (%d solar, %d antenna; Phoebe 3 kept stowed).",
                sp_n,
                ant_n,
            )
            craft.screenshot("artemis_3_lko")
            log.info("Circular 100 km LKO achieved on Kronos 1 S2 (%.0f m/s stack dV rem).", craft.stage_dv_ms)

    if mission.step("tli"):
        craft.require_vessel(part_name="command-25-1", min_crew=3)
        _extend_csm_s2_payloads(craft.vessel)
        has_s2 = _arm_transfer_engine()

        if craft.body_name == "Kerbin":
            nxt = craft.vessel.orbit.next_orbit
            if nxt is None or nxt.body.name != "Mun":
                o = craft.vessel.orbit
                if o.apoapsis_altitude / 1000.0 > 3000.0:
                    # Resuming from a near-TLI high Kerbin ellipse (e.g. post-S2 burnout Apollo T&D):
                    # try direct course_correction first, then guarded transfer_to_body fallback.
                    log.info(
                        "High Kerbin ellipse detected (Ap %.0f x Pe %.1f km) — planning Mun intercept completion.",
                        o.apoapsis_altitude / 1000.0,
                        o.periapsis_altitude / 1000.0,
                    )
                    ctx.sc.target_body = ctx.sc.bodies["Mun"]
                    time.sleep(0.2)
                    intercept_burned = False
                    clear_nodes(ctx)
                    try:
                        course_correction(ctx, final_pe_km=MUN_ORBIT_ALT_KM, execute=False, wait_comms=True)
                    except RuntimeError as exc:
                        clear_nodes(ctx)
                        log.warning("High-ellipse course_correction planning skipped (%s) — trying transfer planner.", exc)
                    else:
                        time.sleep(0.15)
                        nodes = craft.vessel.control.nodes
                        if nodes:
                            dv = float(nodes[0].delta_v)
                            wait_s = float(nodes[0].ut - ctx.sc.ut)
                            n_nxt = nodes[0].orbit.next_orbit
                            hits_mun = n_nxt is not None and n_nxt.body.name == "Mun"
                            if hits_mun and dv <= 200.0 and -5.0 <= wait_s <= 28800.0:
                                log.info(
                                    "High-ellipse Mun intercept via course_correction: dV=%.1f m/s in T-%.0f s.",
                                    dv,
                                    max(0.0, wait_s),
                                )
                                res = execute_next_node(ctx, wait_comms=True)
                                clear_nodes(ctx)
                                if not isinstance(res, Ok):
                                    craft.abort(f"High-ellipse Mun intercept burn failed: {res}")
                                intercept_burned = True
                            else:
                                clear_nodes(ctx)
                                log.info(
                                    "course_correction node rejected (hits_mun=%s, dV=%.1f m/s, T-%.0f s) — "
                                    "falling back to guarded transfer_to_body.",
                                    hits_mun,
                                    dv,
                                    wait_s,
                                )

                    if not intercept_burned:
                        clear_nodes(ctx)
                        try:
                            transfer_to_body(
                                ctx,
                                "Mun",
                                plan_capture=False,
                                execute=False,
                                wait_comms=True,
                                avoid_obstruction=True,
                            )
                        except RuntimeError as exc:
                            clear_nodes(ctx)
                            craft.abort(f"High-ellipse Mun transfer planning failed: {exc}")
                        time.sleep(0.15)
                        nodes = craft.vessel.control.nodes
                        if not nodes:
                            craft.abort("High-ellipse Mun transfer planner created no maneuver node.")
                        dv = float(nodes[0].delta_v)
                        wait_s = float(nodes[0].ut - ctx.sc.ut)
                        if dv > 250.0 or wait_s < 0.0 or wait_s > 86400.0:
                            clear_nodes(ctx)
                            craft.abort(
                                f"High-ellipse Mun transfer node out of guard bounds (dV={dv:.1f} m/s, T-{wait_s:.0f} s)."
                            )
                        log.info(
                            "High-ellipse Mun intercept via transfer_to_body: dV=%.1f m/s in T-%.0f s.",
                            dv,
                            wait_s,
                        )
                        res = execute_next_node(ctx, wait_comms=True)
                        clear_nodes(ctx)
                        if not isinstance(res, Ok):
                            craft.abort(f"High-ellipse Mun transfer burn failed: {res}")
                else:
                    res = craft.transfer_to("Mun", plan_capture=False, avoid_obstruction=True)
                    if not isinstance(res, Ok):
                        craft.abort(f"Mun TLI burn failed: {res}")
                time.sleep(0.3)

            nxt = craft.vessel.orbit.next_orbit
            need_corr = nxt is None or nxt.body.name != "Mun"
            if not need_corr and nxt is not None:
                pred_pe = nxt.periapsis_altitude / 1000.0
                log.info("Predicted Mun arrival Pe = %.1f km (target %.0f km).", pred_pe, MUN_ORBIT_ALT_KM)
                need_corr = pred_pe < 20.0 or pred_pe > 65.0

            if need_corr:
                ctx.sc.target_body = ctx.sc.bodies["Mun"]
                time.sleep(0.2)
                clear_nodes(ctx)
                try:
                    course_correction(ctx, final_pe_km=MUN_ORBIT_ALT_KM, execute=False, wait_comms=True)
                except RuntimeError as exc:
                    clear_nodes(ctx)
                    if nxt is None or nxt.body.name != "Mun":
                        craft.abort(f"Mun course correction failed with no SOI encounter: {exc}")
                    log.warning("Mid-course trim skipped (%s); Mun SOI Pe guard will tune Pe.", exc)
                else:
                    nodes = craft.vessel.control.nodes
                    has_mun_enc = nxt is not None and nxt.body.name == "Mun"
                    if not nodes:
                        if has_mun_enc:
                            log.warning("Mun course correction created no node — deferring to Mun SOI Pe guard.")
                        else:
                            craft.abort("Mun course correction created no maneuver node (and no Mun encounter).")
                    else:
                        dv = float(nodes[0].delta_v)
                        wait_s = float(nodes[0].ut - ctx.sc.ut)
                        if dv > 180.0 or wait_s < -5.0 or wait_s > 28800.0:
                            clear_nodes(ctx)
                            if has_mun_enc:
                                log.warning(
                                    "Mid-course trim node out of guard bounds (dV=%.1f m/s, T-%.0f s) — "
                                    "clearing node and deferring to Mun SOI Pe guard.",
                                    dv,
                                    wait_s,
                                )
                            else:
                                craft.abort(
                                    f"Mun course correction out of guard bounds (dV={dv:.1f} m/s, T-{wait_s:.0f} s)."
                                )
                        else:
                            log.info("Mun course correction: dV=%.1f m/s in T-%.0f s.", dv, max(0.0, wait_s))
                            res = execute_next_node(ctx, wait_comms=True)
                            clear_nodes(ctx)
                            if not isinstance(res, Ok):
                                craft.abort(f"Mun course correction execution failed: {res}")

            nxt = craft.vessel.orbit.next_orbit
            if nxt is None or nxt.body.name != "Mun":
                craft.abort("No Mun SOI encounter established after TLI and course correction.")
            stage_lbl = "Kronos 1 S2 stack" if has_s2 else "Athena 2 Poodle"
            log.info(
                "Mun TLI nominal: predicted Mun Pe = %.1f km | %s dV rem = %.0f m/s.",
                nxt.periapsis_altitude / 1000.0,
                stage_lbl,
                craft.stage_dv_ms,
            )
            craft.warp_to_soi("Mun", lead_s=30.0)

    if mission.step("loi"):
        craft.require_vessel(part_name="command-25-1", min_crew=3)
        if craft.body_name != "Mun":
            craft.abort(f"Expected Mun SOI for LOI, currently at {craft.body_name}.")
        has_s2 = _arm_transfer_engine()

        o = craft.vessel.orbit
        pe_km = o.periapsis_altitude / 1000.0
        if o.eccentricity >= 1.0 and (pe_km < 20.0 or pe_km > 65.0):
            _guarded_node_burn(
                ctx,
                craft,
                lambda: change_periapsis(
                    ctx, MUN_ORBIT_ALT_KM, time_ref="x_from_now", lead_time=60.0, execute=False, wait_comms=True
                ),
                max_dv_ms=150.0,
                max_wait_s=300.0,
                label="Mun SOI Pe guard",
            )

        o = craft.vessel.orbit
        if o.eccentricity >= 1.0 or o.apoapsis_altitude / 1000.0 > MUN_ORBIT_ALT_KM + 12.0:
            _guarded_node_burn(
                ctx,
                craft,
                lambda: circularize(ctx, time_ref="periapsis", execute=False, wait_comms=True),
                max_dv_ms=550.0,
                max_wait_s=36000.0,
                label="Mun 35 km LOI circularization",
                allow_burnout_capture=True,
            )

        # Plane trim after 35 km Mun capture:
        #   - On Kronos 1 S2: target 15.0 deg if S2 retains >= 45 m/s stack reserve for BG impact.
        #   - On Athena 2 (no S2): target 10.0 deg only if arrival inc < 8.5 deg and node dV <= 95 m/s.
        inc_now = math.degrees(craft.vessel.orbit.inclination)
        if has_s2:
            s2_dv = craft.stage_dv_ms
            if abs(inc_now - MUN_TARGET_INC_DEG) > 1.5 and s2_dv >= S2_INC_TRIM_MIN_STACK_DV_MS:
                max_trim_dv = min(180.0, max(0.0, s2_dv - S2_INC_TRIM_RESERVE_MS))
                clear_nodes(ctx)
                try:
                    change_inclination(
                        ctx, MUN_TARGET_INC_DEG, time_ref="eq_highest_ad", execute=False, wait_comms=True
                    )
                except RuntimeError as exc:
                    clear_nodes(ctx)
                    log.warning("Mun %.0f deg inclination trim planning skipped (%s).", MUN_TARGET_INC_DEG, exc)
                else:
                    nodes = craft.vessel.control.nodes
                    if nodes:
                        dv_inc = float(nodes[0].delta_v)
                        wait_inc = float(nodes[0].ut - ctx.sc.ut)
                        if dv_inc <= max_trim_dv and -5.0 <= wait_inc <= 7200.0:
                            log.info(
                                "Trimming Mun inclination %.1f -> %.1f deg on Kronos 1 S2 (dV %.1f m/s, budget %.0f m/s).",
                                inc_now,
                                MUN_TARGET_INC_DEG,
                                dv_inc,
                                max_trim_dv,
                            )
                            res = execute_next_node(ctx, wait_comms=True)
                            clear_nodes(ctx)
                            if not isinstance(res, Ok):
                                log.warning("Mun inclination trim ended early (%s); keeping current stable orbit.", res)
                        else:
                            clear_nodes(ctx)
                            log.info(
                                "Skipping S2 %.0f deg plane trim (need %.1f m/s > %.0f m/s reserve-protected budget).",
                                MUN_TARGET_INC_DEG,
                                dv_inc,
                                max_trim_dv,
                            )
            elif abs(inc_now - MUN_TARGET_INC_DEG) > 1.5:
                log.info(
                    "Holding Mun arrival inclination %.1f deg (S2 stack dV %.0f m/s < %.0f m/s to preserve BG impact fuel).",
                    inc_now,
                    s2_dv,
                    S2_INC_TRIM_MIN_STACK_DV_MS,
                )
        elif inc_now < MUN_ATHENA_INC_MIN_SKIP_DEG:
            clear_nodes(ctx)
            try:
                change_inclination(
                    ctx, MUN_ATHENA_TARGET_INC_DEG, time_ref="eq_highest_ad", execute=False, wait_comms=True
                )
            except RuntimeError as exc:
                clear_nodes(ctx)
                log.warning("Athena 2 Mun %.0f deg inclination trim planning skipped (%s).", MUN_ATHENA_TARGET_INC_DEG, exc)
            else:
                nodes = craft.vessel.control.nodes
                if nodes:
                    dv_inc = float(nodes[0].delta_v)
                    wait_inc = float(nodes[0].ut - ctx.sc.ut)
                    if dv_inc <= MUN_ATHENA_INC_MAX_DV_MS and -5.0 <= wait_inc <= 7200.0:
                        log.info(
                            "Trimming Mun inclination %.1f -> %.1f deg on Athena 2 Poodle (dV %.1f m/s <= %.0f m/s).",
                            inc_now,
                            MUN_ATHENA_TARGET_INC_DEG,
                            dv_inc,
                            MUN_ATHENA_INC_MAX_DV_MS,
                        )
                        res = execute_next_node(ctx, wait_comms=True)
                        clear_nodes(ctx)
                        if not isinstance(res, Ok):
                            log.warning("Athena 2 inclination trim ended early (%s); keeping current stable orbit.", res)
                    else:
                        clear_nodes(ctx)
                        log.info(
                            "Skipping Athena 2 %.0f deg plane trim (need %.1f m/s > %.0f m/s cap).",
                            MUN_ATHENA_TARGET_INC_DEG,
                            dv_inc,
                            MUN_ATHENA_INC_MAX_DV_MS,
                        )
        else:
            log.info(
                "Holding Mun arrival inclination %.1f deg on Athena 2 (>= %.1f deg — saves CSM dV).",
                inc_now,
                MUN_ATHENA_INC_MIN_SKIP_DEG,
            )

        o = craft.vessel.orbit
        craft.screenshot("artemis_3_mun_loi")
        stage_lbl = "Kronos 1 S2" if has_s2 else "Athena 2 Poodle"
        log.info(
            "Stable Mun orbit achieved on %s: %.1f x %.1f km | inc %.1f deg | dV %.0f m/s.",
            stage_lbl,
            o.apoapsis_altitude / 1000.0,
            o.periapsis_altitude / 1000.0,
            math.degrees(o.inclination),
            craft.stage_dv_ms,
        )

    if mission.step("mun_tand_handoff"):
        craft.require_vessel(part_name="command-25-1", min_crew=1)
        if craft.body_name != "Mun":
            craft.abort(f"Expected Mun orbit for T&D / Phoebe 3 handoff, currently at {craft.body_name}.")

        o = craft.vessel.orbit
        if o.eccentricity >= 1.0 or o.periapsis_altitude / 1000.0 < 15.0:
            craft.abort(
                f"Rule 4 violation: cannot perform manual separation in unstable orbit "
                f"(ecc={o.eccentricity:.3f}, Pe={o.periapsis_altitude / 1000.0:.1f} km)."
            )

        # Safe Kronos 1 S2 engine before manual T&D separation.
        for eng in craft.vessel.parts.engines:
            if eng.part.name == "cryoengine-vulture-1" and eng.active:
                eng.active = False

        # Re-validating loop (Rule 10): never fall through until active vessel is solo crewed Athena 2.
        while (
            not craft.vessel.parts.with_name("command-25-1")
            or bool(craft.vessel.parts.with_name("service-tank-375"))
            or bool(craft.vessel.parts.with_name("mk1-3pod"))
            or len(craft.vessel.crew) < 1
        ):
            mission.disarm_all()
            clear_nodes(ctx)
            set_smart_ass(ctx, "off")
            v = craft.vessel
            v.control.throttle = 0.0
            v.control.sas = True
            try:
                v.control.sas_mode = ctx.sc.SASMode.stability_assist
            except Exception:
                pass
            if v.parts.with_name("command-25-1"):
                pods = v.parts.with_name("command-25-1")
                v.parts.controlling = pods[0]

            if mission.dry_run:
                break

            o = v.orbit
            if v.parts.with_name("service-tank-375"):
                handoff_prompt = (
                    f"Stable {o.apoapsis_altitude / 1000.0:.1f} x {o.periapsis_altitude / 1000.0:.1f} km Mun orbit "
                    f"(inc {math.degrees(o.inclination):.1f} deg) — unified Mun T&D + Phoebe 3 campaign handover:\n"
                    "  1. T&D EXTRACTION: Right-click Separator.2 between Athena 2 & Phoebe 3 -> PAW Decouple\n"
                    "     (DO NOT press Spacebar), back clear, flip 180 deg, open Phoebe 3 shielded nose port\n"
                    "     (dockingPort1), hard-dock Athena 2 nose (dockingPort2) onto Phoebe 3, then PAW Decouple\n"
                    "     Phoebe 3 bottom EnginePlate2 from Kronos 1 S2.\n"
                    "  2. KRONOS S2 DISPOSAL (RUN FIRST — before Phoebe 3): Switch to Kronos 1 S2 ('[' / ']')\n"
                    "     and run `artemis_3_s2_disposal.py` in Mission Control for a daylight BG seismic impact\n"
                    "     near Artemis 2 (-12.96 S, +143.04 E) so S2 clears Mun orbit before LOR.\n"
                    "  3. PHOEBE 3 CAMPAIGN: Transfer landing crew (Pilot + Bob + Bill) into Phoebe 3 mk1-3pod,\n"
                    "     undock Phoebe 3, switch focus to Phoebe 3, and run `artemis_3_phoebe.py` (one-way 4-biome\n"
                    "     H4 hopper: Midland Craters -> Midlands -> Highlands -> East Farside Crater + Mun LOR dock).\n"
                    "  4. RETURN PREP: Transfer ALL crew + both science sets (2x ScienceBox) back into Athena 2\n"
                    "     (Pandora + 2x ScienceBox above HeatShield2), undock & dispose of spent Phoebe 3 ascent\n"
                    "     stage, switch focus to solo Athena 2, and press Continue for Mun return."
                )
            else:
                handoff_prompt = (
                    f"Stable {o.apoapsis_altitude / 1000.0:.1f} x {o.periapsis_altitude / 1000.0:.1f} km Mun orbit "
                    f"(inc {math.degrees(o.inclination):.1f} deg) — Phoebe 3 Mun campaign handover:\n"
                    "  1. PHOEBE 3 CAMPAIGN: Transfer landing crew (Pilot + Bob + Bill) into Phoebe 3 mk1-3pod,\n"
                    "     undock Phoebe 3, switch focus to Phoebe 3, and run `artemis_3_phoebe.py` (one-way 4-biome\n"
                    "     H4 hopper: Midland Craters -> Midlands -> Highlands -> East Farside Crater + Mun LOR dock).\n"
                    "  2. RETURN PREP: Transfer ALL crew + both science sets (2x ScienceBox) back into Athena 2\n"
                    "     (Pandora + 2x ScienceBox above HeatShield2), undock & dispose of spent Phoebe 3 ascent\n"
                    "     stage, switch focus to solo Athena 2, and press Continue for Mun return."
                )
            mission.wait_for_player(handoff_prompt)

        # Unconditional post-separation arming (Rule 4 — outside any carrier/LEM presence guard).
        craft.require_vessel(part_name="command-25-1", min_crew=1)
        if craft.vessel.parts.with_name("mk1-3pod") or craft.vessel.parts.with_name("service-tank-375"):
            craft.abort("Expected solo Athena 2 after Mun handoff — detach Phoebe 3 and Kronos S2 first.")
        craft.set_control_from_root()
        craft.activate_engines(part_name="liquidEngine2-2.v2")
        craft.deploy_payload(open_bays=False)
        log.info(
            "Solo Athena 2 armed for Mun return (%d crew | Poodle KER dV %.0f m/s).",
            len(craft.vessel.crew),
            craft.stage_dv_ms,
        )

    if mission.step("mun_return"):
        craft.require_vessel(part_name="command-25-1", min_crew=1)
        if craft.vessel.parts.with_name("mk1-3pod") or craft.vessel.parts.with_name("service-tank-375"):
            craft.abort("Phoebe 3 or Kronos S2 is still attached — undock before Mun return.")
        craft.set_control_from_root()
        craft.activate_engines(part_name="liquidEngine2-2.v2")
        craft.deploy_payload(open_bays=False)

        if craft.body_name == "Mun":
            _guarded_node_burn(
                ctx,
                craft,
                lambda: moon_return(ctx, kerbin_pe_km=KERBIN_CAPTURE_PE_KM, execute=False, wait_comms=True),
                max_dv_ms=480.0,
                max_wait_s=14400.0,
                label="Mun TEI return burn (Kerbin Pe 122 km)",
            )
            nxt = craft.vessel.orbit.next_orbit
            if nxt is None or nxt.body.name != "Kerbin":
                craft.abort("No Kerbin SOI escape detected after Mun TEI burn.")
            craft.warp_to_soi("Kerbin", lead_s=30.0)

        if craft.body_name != "Kerbin":
            craft.abort(f"Expected Kerbin SOI for Hestia 1 capture, currently at {craft.body_name}.")

        o = craft.vessel.orbit
        pe_km = o.periapsis_altitude / 1000.0
        ap_km = o.apoapsis_altitude / 1000.0
        if (o.eccentricity >= 1.0 or ap_km > 400.0) and abs(pe_km - KERBIN_CAPTURE_PE_KM) > 15.0:
            log.info("Kerbin SOI Pe guard: %.1f km -> %.0f km.", pe_km, KERBIN_CAPTURE_PE_KM)
            _guarded_node_burn(
                ctx,
                craft,
                lambda: change_periapsis(
                    ctx, KERBIN_CAPTURE_PE_KM, time_ref="x_from_now", lead_time=60.0, execute=False, wait_comms=True
                ),
                max_dv_ms=180.0,
                max_wait_s=300.0,
                label="Kerbin SOI Pe guard",
            )

        # Proven Orion 2 capture sequence: capture Ap -> 6,000 km first, flatten inclination to Hestia 1 (0 deg), then circularize.
        inc_deg = math.degrees(craft.vessel.orbit.inclination)
        if inc_deg > 0.5:
            o = craft.vessel.orbit
            if o.eccentricity >= 1.0 or o.apoapsis_altitude / 1000.0 > 7000.0:
                log.info("Capturing to 6,000 km Ap at Pe before equatorial plane match (inc=%.2f deg).", inc_deg)
                _guarded_node_burn(
                    ctx,
                    craft,
                    lambda: change_apoapsis(ctx, 6000.0, time_ref="periapsis", execute=False, wait_comms=True),
                    max_dv_ms=650.0,
                    max_wait_s=86400.0,
                    label="Kerbin 6,000 km Ap capture",
                )
            inc_deg = math.degrees(craft.vessel.orbit.inclination)
            if inc_deg > 0.5:
                log.info("Flattening Kerbin return inclination (%.2f deg -> 0.0 deg) at eq_highest_ad.", inc_deg)
                _guarded_node_burn(
                    ctx,
                    craft,
                    lambda: change_inclination(ctx, 0.0, time_ref="eq_highest_ad", execute=False, wait_comms=True),
                    max_dv_ms=350.0,
                    max_wait_s=86400.0,
                    label="Kerbin equatorial plane match (Hestia 1)",
                )

        o = craft.vessel.orbit
        if o.eccentricity >= 1.0 or o.apoapsis_altitude / 1000.0 > KERBIN_CAPTURE_PE_KM + 25.0:
            _guarded_node_burn(
                ctx,
                craft,
                lambda: circularize(ctx, time_ref="periapsis", execute=False, wait_comms=True),
                max_dv_ms=950.0,
                max_wait_s=86400.0,
                label="Kerbin 122 km LKO capture",
            )

        o = craft.vessel.orbit
        log.info(
            "Captured in LKO: %.1f x %.1f km | inc %.2f deg | Athena 2 Poodle dV rem %.0f m/s.",
            o.apoapsis_altitude / 1000.0,
            o.periapsis_altitude / 1000.0,
            math.degrees(o.inclination),
            craft.stage_dv_ms,
        )

    if mission.step("hestia_dock"):
        craft.require_vessel(part_name="command-25-1", min_crew=1)
        if craft.body_name != "Kerbin":
            craft.abort(f"Expected Kerbin orbit for Hestia 1 docking, currently at {craft.body_name}.")
        craft.set_control_from_root()
        craft.activate_engines(part_name="liquidEngine2-2.v2")

        res = craft.rendezvous("Hestia 1", body="Kerbin", distance_m=HESTIA_STANDOFF_M)
        if not isinstance(res, Ok):
            craft.abort(f"Rendezvous {HESTIA_STANDOFF_M:.0f} m off Hestia 1 failed: {res}")

        res = craft.dock_with("Hestia 1", body="Kerbin", speed_limit=0.5, auto_select_port=False)
        if not isinstance(res, Ok):
            craft.abort(f"Hard-dock Athena 2 with Hestia 1 failed: {res}")
        time.sleep(2.0)
        craft.screenshot("artemis_3_hestia_dock")

        # Safe docked Athena 2 Poodle engine while berthed at Hestia 1.
        for eng in craft.vessel.parts.engines:
            if eng.part.name == "liquidEngine2-2.v2" and eng.active:
                eng.active = False

        # Re-validating Checkpoint #2 (Rule 4 & Rule 10): operator handles station lab transfer + manual undock
        # so multi-port Hestia 1 can never undock the wrong station module.
        while (
            not craft.vessel.parts.with_name("command-25-1")
            or bool(craft.vessel.parts.with_name("sspx-inflatable-centrifuge-25-1"))
            or bool(craft.vessel.parts.with_name("sspx-greenhouse-25-1"))
            or len(craft.vessel.crew) < 1
        ):
            mission.disarm_all()
            if mission.dry_run:
                break
            mission.wait_for_player(
                "Athena 2 hard-docked to Hestia 1:\n"
                "  1. LAB DEPOSIT: Move Set 1 Mun science into Hestia 1 MPL Lab (PMA-4 'Nature').\n"
                "  2. TRANSMIT / ROTATE: Transmit cooked Hestia 1 Lab science if desired, optional crew\n"
                "     rotation and LFO/MP top-off (keep >= 150 m/s on Athena 2 for KSC deorbit).\n"
                "  3. RECOVERY CHECK: Confirm Set 2 Mun science (inside Athena 2 ScienceBox / Pandora\n"
                "     above HeatShield2) + all returning crew are aboard Athena 2.\n"
                "  4. UNDOCK: Right-click Athena 2 nose Clamp-O-Tron -> Undock, switch focus to Athena 2\n"
                "     ('[' / ']'), back ~50 m clear on RCS, and press Continue for daylight KSC return."
            )

    if mission.step("ksc_reentry"):
        craft.require_vessel(part_name="command-25-1", min_crew=1)
        if craft.body_name != "Kerbin":
            craft.abort(f"Expected Kerbin orbit for KSC reentry, currently at {craft.body_name}.")

        # Graceful undock guard if operator resumed with Athena 2 docked to a non-station port.
        if any(p.state == ctx.sc.DockingPortState.docked for p in craft.vessel.parts.docking_ports):
            res = craft.undock(settle_s=8.0)
            if not isinstance(res, Ok):
                craft.abort(f"Undock before KSC reentry failed: {res}")
            craft.require_vessel(part_name="command-25-1", min_crew=1)

        craft.set_control_from_root()
        craft.activate_engines(part_name="liquidEngine2-2.v2")

        if craft.vessel.orbit.periapsis_altitude / 1000.0 > 45.0:
            res = craft.deorbit_to_ksc(pe_km=KSC_DEORBIT_PE_KM, sm_sep_bias_deg=35.0, daylight=True)
            if not isinstance(res, Ok):
                craft.abort(f"Daylight KSC deorbit burn failed: {res}")

        craft.warp_to_altitude(95.0, falling=True)
        craft.stow_payload(retract_panels=True, retract_antennas=True, close_bays=True)
        craft.lock_sas_retrograde(settle_s=4.0, retract_antennas=True)

        # Control-before-decouple (Rule 4): separate Service Module under HeatShield2 directly by neighbor.
        pods = craft.vessel.parts.with_name("command-25-1")
        craft.vessel.parts.controlling = pods[0]
        if _decouple_part(craft.vessel, "Decoupler.2", neighbor_name="HeatShield2"):
            time.sleep(1.5)

        res = craft.reenter_and_land(collect_science=True, arm_chutes_alt_km=15.0)
        if not isinstance(res, Ok):
            craft.abort(f"Athena 2 RealChute reentry & splashdown failed: {res}")
        craft.screenshot("artemis_3_splashdown")
        log.info("Artemis 3 splashdown confirmed (%s) — ready for recovery.", craft.vessel.situation.name)
