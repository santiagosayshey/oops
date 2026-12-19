"""Orion 3 — Crewed 7-Biome Minmus Grand Tour, Kronos 1 S2 Seismic Impact, Hestia 1 Top-Off & KSC Return.

Single-vessel CSM + Kronos 1 mission profile (Athena 3 Pandora + Phoebe 3 on Kronos 1):
  1. ascent: Launch Orion 3 (4 crew in Athena 3 Pandora, 0 crew in Phoebe 3) on Kronos 1 to
     100 km equatorial LKO (fairing drop @ 55 km, LES drop @ 60 km, dynamic Vulture stop_stage).
     Extend ONLY Athena 3 + Kronos 1 S2 payloads while keeping Phoebe 3 stowed for T&D.
  2. tmi: Direct Mun-safe Minmus Hohmann TMI (~930 m/s) on Kronos 1 S2 with NO LKO plane change
     (~1,040 m/s S2 LKO budget). Guarded node check + clean handling if S2 burns out slightly short
     (proceeds cleanly to post-TMI T&D where S2 deorbits on RCS/Vulture and Athena 3 finishes TMI).
  3. post_tmi_tand (Handover #1): Post-TMI Transposition & Docking + Kronos 1 S2 Seismic Disposal.
     Operator PAW-decouples Athena 3 (EnginePlate2 Stage 8), flips 180 deg, hard-docks onto Phoebe 3,
     PAW-decouples Phoebe 3 from Kronos 1 S2 (EnginePlate2 Stage 6), runs `orion_3_s2_disposal.py` on
     S2, switches back to Athena 3 + Phoebe 3, and presses Continue.
  4. minmus_polar_capture: Unconditional Athena 3 arming (command-25-1 + cryoengine-pavonis-1,
     docking crossfeed locked, Phoebe 3 Terriers safed) -> finish TMI if S2 fell short -> guarded
     mid-course Pe trim (45 km) -> warp to Minmus SOI -> guarded SOI Pe check -> economical polar
     capture into 45 x 45 km @ 85 deg polar Minmus LOR park orbit.
  5. phoebe_grand_tour (Handover #2): Operator transfers 3 crew (Val + Bob + Bill, keeping 1 Pilot
     in Athena 3), undocks Phoebe 3, runs `orion_3_phoebe.py` (7-biome tour + Ionographer PD-22 +
     upward 20 -> 45 km polar LOR dock), transfers 3 crew + both science sets into Athena 3, undocks
     & impacts empty Phoebe 3 Ascent Stage, focuses solo Athena 3, and presses Continue.
  6. minmus_return: Unconditional solo Athena 3 arming (preserves Set 1 / Set 2 ScienceBox split) ->
     aligned polar Minmus TEI (Kerbin Pe 122 km, dV <= 220 m/s) -> Kerbin SOI Pe guard -> high-Ap
     equatorial plane flatten (eq_highest_ad) -> 122 km LKO capture.
  7. hestia_dock (Handover #3): Rendezvous (90 m) and hard-dock Hestia 1 (150 km) -> operator
     deposits Copy #1 science into Hestia 1 MPL Lab, keeps Copy #2 aboard Athena 3, undocks & backs
     clear on RCS, and presses Continue.
  8. ksc_reentry: Solo Athena 3 check -> daylight KSC-targeted deorbit (Pe 36 km) -> warp to 95 km ->
     stow payloads -> SAS Retrograde -> direct HeatShield2 Decoupler.2 SM separation -> RealChute
     splashdown & recovery.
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
    warp_to,
)
from fsw.log import get_logger

log = get_logger("orion_3")

LKO_ALT_KM = 100.0
MINMUS_PARK_ALT_KM = 45.0
MINMUS_POLAR_INC_DEG = 85.0
MINMUS_POLAR_ELLIPSE_AP_KM = 600.0  # Intermediate high-Ap capture cuts 85 deg plane-change cost by ~115 m/s.
KERBIN_CAPTURE_PE_KM = 122.0  # Cleanly above KSP's 120 km 100x rails-warp threshold.
HESTIA_STANDOFF_M = 90.0
KSC_DEORBIT_PE_KM = 36.0
TEI_MAX_DV_MS = 220.0  # Aligned polar Minmus return is ~110-205 m/s; avoid costly out-of-plane burn.

# Deploy ONLY Athena 3 + Kronos 1 S2 solar/antennas after LKO insertion (keeps Phoebe 3's 4x solarPanels2 stowed).
CSM_S2_PAYLOAD_PARENTS = frozenset(
    {
        "hydrogen-25-2",
        "hydrogen-25-3",
        "command-25-1",
        "service-tank-375",
        "Size3MediumTank",
        "Size3SmallTank",
    }
)


def _guarded_node_burn(
    ctx,
    craft,
    planner_fn,
    *,
    max_dv_ms: float,
    max_wait_s: float | None = None,
    label: str,
) -> None:
    """Plan, guard (node exists, dV <= budget, UT in bounds), and execute a MechJeb node cleanly.

    Any failure aborts immediately (Rule 10 — never fall through after hand_over).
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
    if wait_s < -5.0 or (max_wait_s is not None and wait_s > max_wait_s):
        clear_nodes(ctx)
        craft.abort(f"{label} node wait {wait_s:.1f} s outside guard [0, {max_wait_s} s].")

    log.info("%s: planned dV=%.1f m/s in T-%.0f s.", label, dv, max(0.0, wait_s))
    res = execute_next_node(ctx, wait_comms=True)
    clear_nodes(ctx)
    if not isinstance(res, Ok):
        craft.abort(f"{label} execution failed: {res}")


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
    """Extend Athena 3 + Kronos 1 S2 deployables while keeping Phoebe 3 stowed until T&D."""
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


with Mission("Orion 3") as mission:
    craft = mission.craft()
    ctx = mission.ctx
    assert ctx is not None

    def _plan_mun_safe_minmus_tmi(*, max_dv_ms: float, max_wait_s: float, max_avoid_attempts: int = 8) -> None:
        """Plan a guarded, Mun-obstruction-free Minmus Hohmann transfer node."""
        cur_body = craft.vessel.orbit.body
        target_body = ctx.sc.bodies["Minmus"]
        for attempt in range(max(1, max_avoid_attempts)):
            clear_nodes(ctx)
            try:
                transfer_to_body(
                    ctx,
                    "Minmus",
                    plan_capture=False,
                    execute=False,
                    wait_comms=True,
                    avoid_obstruction=False,
                )
            except RuntimeError as exc:
                clear_nodes(ctx)
                craft.abort(f"Minmus TMI node planning failed: {exc}")

            time.sleep(0.15)
            nodes = craft.vessel.control.nodes
            if not nodes:
                craft.abort("Minmus TMI planner created no maneuver node.")

            node = nodes[0]
            dv = float(node.delta_v)
            wait_s = float(node.ut - ctx.sc.ut)
            n_nxt = node.orbit.next_orbit
            obstructed = (
                n_nxt is not None
                and n_nxt.body != target_body
                and n_nxt.body != cur_body
                and n_nxt.body.orbit is not None
                and n_nxt.body.orbit.body == cur_body
            )
            if obstructed and attempt + 1 < max_avoid_attempts:
                step_s = max(7200.0, 0.5 * float(craft.vessel.orbit.period))
                log.warning(
                    "Planned Minmus TMI #%d clips %s SOI — clearing node and warping %.1f h to clear %s.",
                    attempt + 1,
                    n_nxt.body.name,
                    step_s / 3600.0,
                    n_nxt.body.name,
                )
                clear_nodes(ctx)
                warp_to(ctx, ctx.sc.ut + step_s, lead_s=0.0, label=f"clear {n_nxt.body.name} phase")
                continue

            if obstructed:
                clear_nodes(ctx)
                craft.abort(f"Minmus TMI still obstructed by {n_nxt.body.name} after {max_avoid_attempts} attempts.")
            if dv > max_dv_ms:
                clear_nodes(ctx)
                craft.abort(f"Minmus TMI node dV {dv:.1f} m/s exceeds guard {max_dv_ms:.0f} m/s.")
            if wait_s < -5.0 or wait_s > max_wait_s:
                clear_nodes(ctx)
                craft.abort(f"Minmus TMI node wait {wait_s:.1f} s outside guard [0, {max_wait_s:.0f} s].")
            log.info("Minmus TMI node verified (Mun-clear): dV=%.1f m/s in T-%.0f s.", dv, max(0.0, wait_s))
            return

    def _plan_and_execute_aligned_tei(kerbin_pe_km: float = KERBIN_CAPTURE_PE_KM) -> None:
        """Find and execute an aligned low-dV polar Minmus return burn (aborts if no safe window found)."""
        best_dv = float("inf")
        step_hours = 12.0  # 2 Kerbin days per check; 15 checks cover > half Minmus orbital period (~150 h).
        max_checks = 15

        for attempt in range(max_checks):
            clear_nodes(ctx)
            try:
                moon_return(ctx, kerbin_pe_km=kerbin_pe_km, execute=False, wait_comms=True)
            except RuntimeError as exc:
                log.warning(
                    "Minmus return check [%d/%d] failed (%s); stepping +%.0fh.", attempt + 1, max_checks, exc, step_hours
                )
                if attempt + 1 < max_checks:
                    warp_to(ctx, ctx.sc.ut + step_hours * 3600.0, label=f"TEI alignment +{step_hours:.0f}h")
                continue

            nodes = ctx.vessel.control.nodes
            if not nodes:
                craft.abort("MechJeb moon_return did not create a maneuver node.")

            node = nodes[0]
            dv = float(node.delta_v)
            wait_s = float(node.ut - ctx.sc.ut)
            best_dv = min(best_dv, dv)
            log.info(
                "Minmus return check [%d/%d]: planned dV=%.1f m/s in T-%.0f s (threshold <= %.0f m/s).",
                attempt + 1,
                max_checks,
                dv,
                max(0.0, wait_s),
                TEI_MAX_DV_MS,
            )
            if dv <= TEI_MAX_DV_MS and -5.0 <= wait_s <= 14400.0:
                n_nxt = node.orbit.next_orbit
                if n_nxt is None or n_nxt.body.name != "Kerbin":
                    clear_nodes(ctx)
                    craft.abort("Aligned Minmus TEI node does not escape to Kerbin SOI.")
                log.info("Aligned polar Minmus return window found (%.1f m/s) — executing burn.", dv)
                res = execute_next_node(ctx, wait_comms=True)
                clear_nodes(ctx)
                if not isinstance(res, Ok):
                    craft.abort(f"Minmus TEI return burn failed: {res}")
                return

            clear_nodes(ctx)
            if attempt + 1 < max_checks:
                warp_to(ctx, ctx.sc.ut + step_hours * 3600.0, label=f"TEI alignment +{step_hours:.0f}h")

        craft.abort(
            f"No aligned polar Minmus TEI window <= {TEI_MAX_DV_MS:.0f} m/s found across {max_checks} checks "
            f"(best seen: {best_dv:.1f} m/s)."
        )

    def _set_athena_control() -> None:
        """Explicitly lock flight control to Athena 3 command-25-1 (immune to post-T&D root flips)."""
        pods = craft.vessel.parts.with_name("command-25-1")
        if pods:
            if craft.vessel.parts.controlling != pods[0]:
                craft.vessel.parts.controlling = pods[0]
                log.info("Control point set explicitly to Athena 3 (%s).", pods[0].title)
            return
        craft.set_control_from_root()

    def _arm_s2_or_athena() -> bool:
        """Lock Athena 3 command-25-1 control and arm Kronos 1 S2 Vulture (if attached) or Athena 3 Pavonis."""
        _set_athena_control()
        if craft.vessel.parts.with_name("cryoengine-vulture-1"):
            craft.activate_engines(part_name="cryoengine-vulture-1")
            for eng in craft.vessel.parts.engines:
                if eng.part.name in ("cryoengine-pavonis-1", "liquidEngine3.v2") and eng.active:
                    eng.active = False
            return True

        for dp in craft.vessel.parts.docking_ports:
            for mod in dp.part.modules:
                if mod.name != "ModuleDockingNode":
                    continue
                for ev in mod.event_list:
                    if "disable crossfeed" in ev.gui_name.lower() and ev.active:
                        ev.trigger()
                        log.info("Disabled docking crossfeed on %s (protects Phoebe 3 tanks).", dp.part.title)
                        time.sleep(0.15)
        for eng in craft.vessel.parts.engines:
            if eng.part.name == "liquidEngine3.v2" and eng.active:
                eng.active = False
                log.info("Safed docked Phoebe 3 engine (%s).", eng.part.title)
        craft.activate_engines(part_name="cryoengine-pavonis-1")
        return False

    if mission.step("ascent"):
        craft.require_vessel(part_name="command-25-1", min_crew=3)
        if craft.vessel.situation.name == "pre_launch":
            if craft.vessel.parts.root.name != "command-25-1":
                craft.abort(
                    f"Root part is '{craft.vessel.parts.root.name}', not Athena 3 'command-25-1' — "
                    "re-root Orion 3 in VAB before rollout."
                )
            lem_pods = craft.vessel.parts.with_name("mk1-3pod")
            lem_crew = [c.name for pod in lem_pods for c in pod.crew]
            if lem_crew:
                craft.abort(
                    f"Phoebe 3 mk1-3pod has crew onboard at launch ({', '.join(lem_crew)}) — "
                    "seat all crew in Athena 3 Pandora under LES and transfer in Minmus orbit."
                )
            if len(craft.vessel.crew) < 4:
                log.warning(
                    "Orion 3 launched with %d crew (nominal manifest is 4: 1 CSM Pilot + Val/Bob/Bill for Phoebe 3).",
                    len(craft.vessel.crew),
                )

        crew = [c.name for c in craft.vessel.crew]
        log.info("Orion 3 crew manifest (%d in Athena 3): %s.", len(crew), ", ".join(crew))
        _set_athena_control()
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
            craft.abort(f"Launch Orion 3 to 100 km LKO failed: {res}")

        if not mission.dry_run:
            sp_n, ant_n = _extend_csm_s2_payloads(craft.vessel)
            log.info(
                "Extended Athena 3 + Kronos S2 payloads only (%d solar, %d antenna; Phoebe 3 kept stowed).",
                sp_n,
                ant_n,
            )
            craft.screenshot("orion_3_lko")
            log.info("Circular 100 km LKO achieved on Kronos 1 S2 (%.0f m/s stack dV rem).", craft.stage_dv_ms)

    if mission.step("tmi"):
        craft.require_vessel(part_name="command-25-1", min_crew=3)
        _extend_csm_s2_payloads(craft.vessel)
        has_s2 = _arm_s2_or_athena()

        if craft.body_name == "Kerbin":
            nxt = craft.vessel.orbit.next_orbit
            o = craft.vessel.orbit
            already_high = (nxt is not None and nxt.body.name == "Minmus") or (o.apoapsis_altitude / 1000.0 > 15000.0)
            if not already_high:
                # Direct Mun-safe Minmus Hohmann TMI with NO LKO plane change on S2 (~930 m/s vs ~1,040 m/s S2 LKO budget).
                _plan_mun_safe_minmus_tmi(max_dv_ms=1150.0, max_wait_s=43200.0)
                res = execute_next_node(ctx, wait_comms=True)
                clear_nodes(ctx)
                if isinstance(res, Ok):
                    nxt = craft.vessel.orbit.next_orbit
                    if nxt is not None and nxt.body.name == "Minmus":
                        log.info(
                            "Minmus TMI complete on %s: predicted Minmus Pe=%.1f km | stack dV rem=%.0f m/s.",
                            "Kronos 1 S2" if has_s2 else "Athena 3 Pavonis",
                            nxt.periapsis_altitude / 1000.0,
                            craft.stage_dv_ms,
                        )
                    else:
                        o = craft.vessel.orbit
                        log.info(
                            "Minmus TMI burn complete (Ap %.0f x Pe %.1f km; off-plane arrival) — "
                            "Athena 3 will trim intercept & polar aim after T&D.",
                            o.apoapsis_altitude / 1000.0,
                            o.periapsis_altitude / 1000.0,
                        )
                elif isinstance(res, BurnedOut) and has_s2:
                    o = craft.vessel.orbit
                    log.warning(
                        "Kronos 1 S2 burned out slightly short of full TMI (Ap %.0f x Pe %.1f km) — "
                        "proceeding cleanly to post-TMI T&D (S2 will deorbit on RCS/Vulture and Athena 3 will finish TMI).",
                        o.apoapsis_altitude / 1000.0,
                        o.periapsis_altitude / 1000.0,
                    )
                else:
                    craft.abort(f"Minmus TMI burn failed: {res}")

    if mission.step("post_tmi_tand"):
        craft.require_vessel(part_name="command-25-1", min_crew=3)

        # Safe Kronos 1 S2 Vulture before manual T&D separation.
        for eng in craft.vessel.parts.engines:
            if eng.part.name == "cryoengine-vulture-1" and eng.active:
                eng.active = False

        # Re-validating Handover #1 (Rule 4 & Rule 10): never fall through until Athena 3 + Phoebe 3 are extracted from S2.
        while (
            not craft.vessel.parts.with_name("command-25-1")
            or not craft.vessel.parts.with_name("mk1-3pod")
            or bool(craft.vessel.parts.with_name("cryoengine-vulture-1"))
            or bool(craft.vessel.parts.with_name("service-tank-375"))
            or len(craft.vessel.crew) < 3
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
            pods = v.parts.with_name("command-25-1")
            if pods:
                v.parts.controlling = pods[0]

            if mission.dry_run:
                break

            o = v.orbit
            nxt = o.next_orbit
            enc_str = (
                f"Minmus encounter Pe {nxt.periapsis_altitude / 1000.0:.1f} km"
                if (nxt is not None and nxt.body.name == "Minmus")
                else f"Kerbin transfer Ap {o.apoapsis_altitude / 1000.0:.0f} x Pe {o.periapsis_altitude / 1000.0:.1f} km"
            )
            mission.wait_for_player(
                f"Handover #1 — Post-TMI Transposition & Docking + Kronos 1 S2 Disposal ({enc_str}):\n"
                "  1. SEPARATE ATHENA 3: Right-click Athena 3 bottom EnginePlate2 (Stage 8) -> PAW Decouple\n"
                "     (DO NOT press Spacebar!), back clear ~15-20 m on RCS, and flip 180 deg.\n"
                "  2. HARD-DOCK PHOEBE 3: Open Phoebe 3 shielded nose port (dockingPort1), hard-dock Athena 3\n"
                "     nose Clamp-O-Tron (dockingPort2) onto Phoebe 3, then PAW Decouple Phoebe 3 bottom\n"
                "     EnginePlate2 (Stage 6) from Kronos 1 S2 and pull clear.\n"
                "  3. KRONOS 1 S2 DISPOSAL: Switch focus to Kronos 1 S2 ('[' / ']') and run\n"
                "     `orion_3_s2_disposal.py` in Mission Control (sunlit Minmus BG seismic impact if on\n"
                "     encounter, or Kerbin atmospheric deorbit fallback if S2 burned out short).\n"
                "  4. RESUME: Switch focus back to Orion 3 (Athena 3 + Phoebe 3, S2 detached) and press Continue."
            )

        # Unconditional post-separation arming (Rule 4 — outside any carrier presence guard).
        craft.require_vessel(part_name="command-25-1", min_crew=3)
        if not craft.vessel.parts.with_name("mk1-3pod"):
            craft.abort("Phoebe 3 (mk1-3pod) is not docked to Athena 3 — complete T&D before continuing.")
        if craft.vessel.parts.with_name("cryoengine-vulture-1") or craft.vessel.parts.with_name("service-tank-375"):
            craft.abort("Kronos 1 S2 is still attached — decouple Phoebe 3 from S2 before continuing.")

        _arm_s2_or_athena()
        _extend_csm_s2_payloads(craft.vessel)
        craft.screenshot("orion_3_td_extracted")
        log.info(
            "Athena 3 + Phoebe 3 extracted & Pavonis armed (stacked KER dV %.0f m/s).",
            craft.stage_dv_ms,
        )

    if mission.step("minmus_polar_capture"):
        craft.require_vessel(part_name="command-25-1", min_crew=3)
        if not craft.vessel.parts.with_name("mk1-3pod"):
            craft.abort("Phoebe 3 (mk1-3pod) is not docked to Athena 3.")
        if craft.vessel.parts.with_name("cryoengine-vulture-1") or craft.vessel.parts.with_name("service-tank-375"):
            craft.abort("Kronos 1 S2 is still attached — detach S2 before Minmus capture.")

        # Unconditional arming (Rule 4 — outside any carrier guard).
        _arm_s2_or_athena()
        _extend_csm_s2_payloads(craft.vessel)

        if craft.body_name == "Kerbin":
            nxt = craft.vessel.orbit.next_orbit
            if nxt is None or nxt.body.name != "Minmus":
                o = craft.vessel.orbit
                if o.eccentricity >= 1.0 or o.apoapsis_altitude / 1000.0 > 3000.0:
                    log.info(
                        "No Minmus encounter yet (ecc %.3f, Ap %.0f x Pe %.1f km) — planning intercept on Athena 3 Pavonis.",
                        o.eccentricity,
                        o.apoapsis_altitude / 1000.0,
                        o.periapsis_altitude / 1000.0,
                    )

                    def _try_minmus_course_correction() -> bool:
                        ctx.sc.target_body = ctx.sc.bodies["Minmus"]
                        time.sleep(0.2)
                        clear_nodes(ctx)
                        try:
                            course_correction(ctx, final_pe_km=MINMUS_PARK_ALT_KM, execute=False, wait_comms=True)
                        except RuntimeError as exc:
                            clear_nodes(ctx)
                            log.warning("High-ellipse course_correction skipped (%s).", exc)
                            return False
                        time.sleep(0.15)
                        nodes = craft.vessel.control.nodes
                        if not nodes:
                            log.info("course_correction created no maneuver node.")
                            return False
                        dv = float(nodes[0].delta_v)
                        wait_s = float(nodes[0].ut - ctx.sc.ut)
                        n_nxt = nodes[0].orbit.next_orbit
                        hits_minmus = n_nxt is not None and n_nxt.body.name == "Minmus"
                        if hits_minmus and dv <= 350.0 and -5.0 <= wait_s <= 172800.0:
                            log.info(
                                "Minmus intercept via course_correction: dV=%.1f m/s in T-%.0f s.",
                                dv,
                                max(0.0, wait_s),
                            )
                            res = execute_next_node(ctx, wait_comms=True)
                            clear_nodes(ctx)
                            if not isinstance(res, Ok):
                                craft.abort(f"Minmus intercept completion burn failed: {res}")
                            return True
                        clear_nodes(ctx)
                        log.info(
                            "course_correction rejected (hits_minmus=%s, dV=%.1f m/s, T-%.0f s).",
                            hits_minmus,
                            dv,
                            wait_s,
                        )
                        return False

                    intercept_burned = _try_minmus_course_correction()

                    if not intercept_burned:
                        o = craft.vessel.orbit
                        if o.eccentricity >= 1.0 or o.apoapsis_altitude / 1000.0 > 75000.0:
                            log.warning(
                                "Kerbin escape / overshot Ap detected (ecc %.3f, Ap %.0f km) — pulling Ap back to 46,500 km.",
                                o.eccentricity,
                                o.apoapsis_altitude / 1000.0,
                            )
                            _guarded_node_burn(
                                ctx,
                                craft,
                                lambda: change_apoapsis(
                                    ctx, 46500.0, time_ref="x_from_now", lead_time=45.0, execute=False, wait_comms=True
                                ),
                                max_dv_ms=200.0,
                                max_wait_s=600.0,
                                label="Kerbin escape pullback to Minmus Ap",
                            )
                            time.sleep(0.3)
                            nxt = craft.vessel.orbit.next_orbit
                            if nxt is not None and nxt.body.name == "Minmus":
                                intercept_burned = True
                            else:
                                intercept_burned = _try_minmus_course_correction()

                    if not intercept_burned:
                        _plan_mun_safe_minmus_tmi(max_dv_ms=450.0, max_wait_s=172800.0)
                        res = execute_next_node(ctx, wait_comms=True)
                        clear_nodes(ctx)
                        if not isinstance(res, Ok):
                            craft.abort(f"High-ellipse Minmus transfer completion failed: {res}")
                else:
                    _plan_mun_safe_minmus_tmi(max_dv_ms=1150.0, max_wait_s=43200.0)
                    res = execute_next_node(ctx, wait_comms=True)
                    clear_nodes(ctx)
                    if not isinstance(res, Ok):
                        craft.abort(f"Athena 3 Minmus TMI burn failed: {res}")
                time.sleep(0.3)

            nxt = craft.vessel.orbit.next_orbit
            need_trim = nxt is None or nxt.body.name != "Minmus"
            if not need_trim and nxt is not None:
                pred_pe = nxt.periapsis_altitude / 1000.0
                log.info("Predicted Minmus arrival Pe=%.1f km (target %.0f km).", pred_pe, MINMUS_PARK_ALT_KM)
                need_trim = pred_pe < 25.0 or pred_pe > 90.0

            if need_trim:
                ctx.sc.target_body = ctx.sc.bodies["Minmus"]
                time.sleep(0.2)
                clear_nodes(ctx)
                has_enc = nxt is not None and nxt.body.name == "Minmus"
                try:
                    course_correction(ctx, final_pe_km=MINMUS_PARK_ALT_KM, execute=False, wait_comms=True)
                except RuntimeError as exc:
                    clear_nodes(ctx)
                    if not has_enc:
                        craft.abort(f"Minmus course correction failed with no encounter: {exc}")
                    log.warning("Mid-course trim skipped (%s); Minmus SOI Pe guard will tune Pe.", exc)
                else:
                    nodes = craft.vessel.control.nodes
                    if not nodes:
                        if not has_enc:
                            craft.abort("Minmus course correction created no node and no encounter exists.")
                        log.warning("Mid-course trim created no node — deferring to Minmus SOI Pe guard.")
                    else:
                        dv = float(nodes[0].delta_v)
                        wait_s = float(nodes[0].ut - ctx.sc.ut)
                        n_nxt = nodes[0].orbit.next_orbit
                        hits_minmus = n_nxt is not None and n_nxt.body.name == "Minmus"
                        if hits_minmus and dv <= 250.0 and -5.0 <= wait_s <= 172800.0:
                            log.info("Minmus mid-course Pe trim: dV=%.1f m/s in T-%.0f s.", dv, max(0.0, wait_s))
                            res = execute_next_node(ctx, wait_comms=True)
                            clear_nodes(ctx)
                            if not isinstance(res, Ok):
                                craft.abort(f"Minmus mid-course Pe trim failed: {res}")
                        else:
                            clear_nodes(ctx)
                            if has_enc:
                                log.warning(
                                    "Mid-course trim out of guard bounds (hits=%s, dV=%.1f m/s, T-%.0f s) — "
                                    "deferring to Minmus SOI Pe guard.",
                                    hits_minmus,
                                    dv,
                                    wait_s,
                                )
                            else:
                                craft.abort(
                                    f"Minmus course correction out of guard bounds (hits={hits_minmus}, dV={dv:.1f} m/s, T-{wait_s:.0f} s)."
                                )

            nxt = craft.vessel.orbit.next_orbit
            if nxt is None or nxt.body.name != "Minmus":
                craft.abort("No Minmus SOI encounter established before SOI warp.")
            log.info(
                "Minmus arrival locked: predicted Pe=%.1f km | Athena 3 Pavonis stacked dV=%.0f m/s.",
                nxt.periapsis_altitude / 1000.0,
                craft.stage_dv_ms,
            )
            craft.warp_to_soi("Minmus", lead_s=30.0)

        if craft.body_name != "Minmus":
            craft.abort(f"Expected Minmus SOI for polar capture, currently at {craft.body_name}.")

        # Step 1: Minmus SOI Pe guard to 45 km.
        o = craft.vessel.orbit
        pe_km = o.periapsis_altitude / 1000.0
        if o.eccentricity >= 1.0 and (pe_km < 25.0 or pe_km > 75.0):
            log.info("Minmus SOI Pe guard: %.1f km -> %.0f km.", pe_km, MINMUS_PARK_ALT_KM)
            _guarded_node_burn(
                ctx,
                craft,
                lambda: change_periapsis(
                    ctx, MINMUS_PARK_ALT_KM, time_ref="x_from_now", lead_time=60.0, execute=False, wait_comms=True
                ),
                max_dv_ms=120.0,
                max_wait_s=300.0,
                label="Minmus SOI Pe guard",
            )

        # Step 2: Economical 85 deg polar capture — if arriving off-polar, capture to 600 km Ap ellipse first,
        # crank to 85 deg polar at eq_highest_ad (~50 m/s instead of ~165 m/s), then circularize at 45 km Pe.
        o = craft.vessel.orbit
        inc_now = math.degrees(o.inclination)
        if abs(inc_now - MINMUS_POLAR_INC_DEG) > 5.0:
            if o.eccentricity >= 1.0 or o.apoapsis_altitude / 1000.0 > MINMUS_POLAR_ELLIPSE_AP_KM + 150.0:
                log.info(
                    "Capturing to %.0f km Ap ellipse at Pe before 85 deg polar crank (arrival inc %.1f deg).",
                    MINMUS_POLAR_ELLIPSE_AP_KM,
                    inc_now,
                )
                _guarded_node_burn(
                    ctx,
                    craft,
                    lambda: change_apoapsis(
                        ctx, MINMUS_POLAR_ELLIPSE_AP_KM, time_ref="periapsis", execute=False, wait_comms=True
                    ),
                    max_dv_ms=320.0,
                    max_wait_s=43200.0,
                    label="Minmus 600 km polar-prep capture",
                )
            inc_now = math.degrees(craft.vessel.orbit.inclination)
            if abs(inc_now - MINMUS_POLAR_INC_DEG) > 4.0:
                log.info("Cranking Minmus inclination %.1f -> %.1f deg at eq_highest_ad.", inc_now, MINMUS_POLAR_INC_DEG)
                _guarded_node_burn(
                    ctx,
                    craft,
                    lambda: change_inclination(
                        ctx, MINMUS_POLAR_INC_DEG, time_ref="eq_highest_ad", execute=False, wait_comms=True
                    ),
                    max_dv_ms=260.0,
                    max_wait_s=43200.0,
                    label="Minmus 85 deg polar plane change",
                )

        # Step 3: Circularize at 45 km Pe (and trim Pe if slightly off 45 km).
        o = craft.vessel.orbit
        if o.eccentricity >= 1.0 or o.apoapsis_altitude / 1000.0 > MINMUS_PARK_ALT_KM + 8.0:
            _guarded_node_burn(
                ctx,
                craft,
                lambda: circularize(ctx, time_ref="periapsis", execute=False, wait_comms=True),
                max_dv_ms=350.0,
                max_wait_s=43200.0,
                label="Minmus 45 km polar circularization",
            )

        o = craft.vessel.orbit
        pe_now_km = o.periapsis_altitude / 1000.0
        if pe_now_km < MINMUS_PARK_ALT_KM - 8.0:
            _guarded_node_burn(
                ctx,
                craft,
                lambda: change_apoapsis(
                    ctx, MINMUS_PARK_ALT_KM, time_ref="periapsis", execute=False, wait_comms=True
                ),
                max_dv_ms=80.0,
                max_wait_s=14400.0,
                label="Minmus 45 km Ap raise",
            )
            o = craft.vessel.orbit
            if abs(o.apoapsis_altitude - o.periapsis_altitude) > 5000.0:
                _guarded_node_burn(
                    ctx,
                    craft,
                    lambda: circularize(ctx, time_ref="apoapsis", execute=False, wait_comms=True),
                    max_dv_ms=80.0,
                    max_wait_s=14400.0,
                    label="Minmus 45 km final circularize",
                )
        elif pe_now_km > MINMUS_PARK_ALT_KM + 8.0:
            _guarded_node_burn(
                ctx,
                craft,
                lambda: change_periapsis(
                    ctx, MINMUS_PARK_ALT_KM, time_ref="apoapsis", execute=False, wait_comms=True
                ),
                max_dv_ms=80.0,
                max_wait_s=14400.0,
                label="Minmus 45 km Pe trim",
            )
            o = craft.vessel.orbit
            if abs(o.apoapsis_altitude - o.periapsis_altitude) > 5000.0:
                _guarded_node_burn(
                    ctx,
                    craft,
                    lambda: circularize(ctx, time_ref="periapsis", execute=False, wait_comms=True),
                    max_dv_ms=80.0,
                    max_wait_s=14400.0,
                    label="Minmus 45 km final circularize",
                )

        o = craft.vessel.orbit
        inc_final = math.degrees(o.inclination)
        if o.eccentricity >= 1.0 or o.periapsis_altitude / 1000.0 < 30.0 or abs(inc_final - MINMUS_POLAR_INC_DEG) > 8.0:
            craft.abort(
                f"Minmus polar park orbit out of bounds: {o.apoapsis_altitude / 1000.0:.1f} x "
                f"{o.periapsis_altitude / 1000.0:.1f} km @ {inc_final:.1f} deg."
            )

        craft.screenshot("orion_3_minmus_45km_polar")
        log.info(
            "Parked in %.1f x %.1f km polar Minmus LOR orbit (inc %.1f deg | Athena 3 stacked dV %.0f m/s).",
            o.apoapsis_altitude / 1000.0,
            o.periapsis_altitude / 1000.0,
            inc_final,
            craft.stage_dv_ms,
        )

    if mission.step("phoebe_grand_tour"):
        craft.require_vessel(part_name="command-25-1", min_crew=1)
        if craft.body_name != "Minmus":
            craft.abort(f"Expected Minmus orbit for Phoebe 3 Grand Tour handoff, currently at {craft.body_name}.")

        o = craft.vessel.orbit
        if o.eccentricity >= 1.0 or o.periapsis_altitude / 1000.0 < 25.0:
            craft.abort(
                f"Rule 4 violation: unstable Minmus orbit before Phoebe 3 undock "
                f"(ecc={o.eccentricity:.3f}, Pe={o.periapsis_altitude / 1000.0:.1f} km)."
            )

        # Safe Athena 3 Pavonis engine during Phoebe 3 undock & campaign.
        for eng in craft.vessel.parts.engines:
            if eng.part.name == "cryoengine-pavonis-1" and eng.active:
                eng.active = False

        # Re-validating Handover #2 (Rule 4 & Rule 10): never fall through until solo crewed Athena 3 is ready to depart.
        while (
            not craft.vessel.parts.with_name("command-25-1")
            or bool(craft.vessel.parts.with_name("mk1-3pod"))
            or bool(craft.vessel.parts.with_name("cryoengine-vulture-1"))
            or bool(craft.vessel.parts.with_name("service-tank-375"))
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
            pods = v.parts.with_name("command-25-1")
            if pods:
                v.parts.controlling = pods[0]

            if mission.dry_run:
                break

            o = v.orbit
            mission.wait_for_player(
                f"Handover #2 — Stable {o.apoapsis_altitude / 1000.0:.1f} x {o.periapsis_altitude / 1000.0:.1f} km "
                f"({math.degrees(o.inclination):.1f} deg polar) Minmus LOR park — Phoebe 3 7-Biome Grand Tour:\n"
                "  1. CREW TRANSFER & UNDOCK: Transfer 3 crew (Val + Bob + Bill) into Phoebe 3 mk1-3pod\n"
                "     (keeping 1 Pilot aboard Athena 3 in 45 km polar orbit), then PAW Undock Phoebe 3.\n"
                "  2. RUN GRAND TOUR: Switch focus to Phoebe 3 ('[' / ']') and run `orion_3_phoebe.py` in\n"
                "     Mission Control (7 biomes: Greater Flats -> Great Flats -> Slopes -> Lesser Flats ->\n"
                "     Highlands -> Midlands -> Poles + Ionographer PD-22 RTG kit + upward 20 -> 45 km polar LOR).\n"
                "  3. POST-LOR TRANSFER: Move ALL 3 crew + both science sets (2x ScienceBox -> Copy #1 & #2)\n"
                "     into Athena 3 (command-25-1 + 2x ScienceBox above HeatShield2). Confirm 0 crew and\n"
                "     0 stored data remain aboard Phoebe 3.\n"
                "  4. CONTRACT CHECK & DISPOSE: Undock empty Phoebe 3 Ascent Stage, focus solo Athena 3,\n"
                "     and verify in the Contracts Window BEFORE impacting Phoebe 3 that 'First Crewed Landing\n"
                "     on Minmus' (Land on Minmus + Plant a flag) remains GREEN on solo Athena 3. Then impact\n"
                "     empty Phoebe 3 (zero debris), return focus to solo Athena 3, and press Continue."
            )

        # Unconditional post-separation arming (Rule 4 — outside any carrier/LEM presence guard).
        craft.require_vessel(part_name="command-25-1", min_crew=1)
        if craft.vessel.parts.with_name("mk1-3pod") or craft.vessel.parts.with_name("service-tank-375"):
            craft.abort("Expected solo Athena 3 after Phoebe 3 Grand Tour — undock Phoebe 3 first.")
        _set_athena_control()
        craft.activate_engines(part_name="cryoengine-pavonis-1")
        craft.deploy_payload(open_bays=False)
        log.info(
            "Solo Athena 3 armed for Minmus return (%d crew | Pavonis KER dV %.0f m/s).",
            len(craft.vessel.crew),
            craft.stage_dv_ms,
        )

    if mission.step("minmus_return"):
        craft.require_vessel(part_name="command-25-1", min_crew=1)
        if craft.vessel.parts.with_name("mk1-3pod") or craft.vessel.parts.with_name("service-tank-375"):
            craft.abort("Phoebe 3 or Kronos S2 is still attached — undock before Minmus return.")
        _set_athena_control()
        craft.activate_engines(part_name="cryoengine-pavonis-1")
        craft.deploy_payload(open_bays=False)

        if craft.body_name == "Minmus":
            _plan_and_execute_aligned_tei(kerbin_pe_km=KERBIN_CAPTURE_PE_KM)
            nxt = craft.vessel.orbit.next_orbit
            if nxt is None or nxt.body.name != "Kerbin":
                craft.abort("No Kerbin SOI escape detected after Minmus TEI burn.")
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

        # Proven Orion 2 / Artemis 3 capture sequence: capture Ap -> 6,000 km first, flatten inc at eq_highest_ad, then circularize.
        inc_deg = math.degrees(craft.vessel.orbit.inclination)
        if inc_deg > 0.5:
            o = craft.vessel.orbit
            if o.eccentricity >= 1.0 or o.apoapsis_altitude / 1000.0 > 7000.0:
                log.info("Capturing to 6,000 km Ap at Pe before equatorial plane match (inc=%.2f deg).", inc_deg)
                _guarded_node_burn(
                    ctx,
                    craft,
                    lambda: change_apoapsis(ctx, 6000.0, time_ref="periapsis", execute=False, wait_comms=True),
                    max_dv_ms=800.0,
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
                    label="Kerbin equatorial plane match (Hestia 1)",
                )

        o = craft.vessel.orbit
        if o.eccentricity >= 1.0 or o.apoapsis_altitude / 1000.0 > KERBIN_CAPTURE_PE_KM + 25.0:
            _guarded_node_burn(
                ctx,
                craft,
                lambda: circularize(ctx, time_ref="periapsis", execute=False, wait_comms=True),
                max_dv_ms=1050.0,
                label="Kerbin 122 km LKO capture",
            )

        o = craft.vessel.orbit
        log.info(
            "Captured in LKO: %.1f x %.1f km | inc %.2f deg | Athena 3 Pavonis dV rem %.0f m/s.",
            o.apoapsis_altitude / 1000.0,
            o.periapsis_altitude / 1000.0,
            math.degrees(o.inclination),
            craft.stage_dv_ms,
        )

    if mission.step("hestia_dock"):
        craft.require_vessel(part_name="command-25-1", min_crew=1)
        if craft.body_name != "Kerbin":
            craft.abort(f"Expected Kerbin orbit for Hestia 1 docking, currently at {craft.body_name}.")
        _set_athena_control()
        craft.activate_engines(part_name="cryoengine-pavonis-1")

        res = craft.rendezvous("Hestia 1", body="Kerbin", distance_m=HESTIA_STANDOFF_M)
        if not isinstance(res, Ok):
            craft.abort(f"Rendezvous {HESTIA_STANDOFF_M:.0f} m off Hestia 1 failed: {res}")

        res = craft.dock_with("Hestia 1", body="Kerbin", speed_limit=0.5, auto_select_port=False)
        if not isinstance(res, Ok):
            craft.abort(f"Hard-dock Athena 3 with Hestia 1 failed: {res}")
        time.sleep(2.0)
        craft.screenshot("orion_3_hestia_dock")

        # Safe docked Athena 3 Pavonis engine while berthed at Hestia 1.
        for eng in craft.vessel.parts.engines:
            if eng.part.name == "cryoengine-pavonis-1" and eng.active:
                eng.active = False

        # Re-validating Handover #3 (Rule 4 & Rule 10): operator deposits Copy #1 into Hestia 1 MPL Lab and undocks manually.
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
                "Handover #3 — Athena 3 hard-docked to Hestia 1:\n"
                "  1. LAB DEPOSIT: Move Copy #1 Minmus Grand Tour science into Hestia 1 MPL Lab (PMA-4 'Nature').\n"
                "  2. TRANSMIT / ROTATE: Transmit cooked Hestia 1 Lab science if desired; optional crew rotation.\n"
                "  3. RECOVERY CHECK: Confirm Copy #2 Minmus science (inside Athena 3 ScienceBox / Pandora\n"
                "     above HeatShield2) + all returning crew are aboard Athena 3 (keep >= 150 m/s for KSC deorbit).\n"
                "  4. UNDOCK: Right-click Athena 3 nose Clamp-O-Tron -> Undock, switch focus to Athena 3\n"
                "     ('[' / ']'), back ~50 m clear on RCS, and press Continue for daylight KSC return."
            )

    if mission.step("ksc_reentry"):
        craft.require_vessel(part_name="command-25-1", min_crew=1)
        if craft.body_name != "Kerbin":
            craft.abort(f"Expected Kerbin orbit for KSC reentry, currently at {craft.body_name}.")

        # Graceful undock guard if operator resumed with Athena 3 docked to a non-station port.
        if any(p.state == ctx.sc.DockingPortState.docked for p in craft.vessel.parts.docking_ports):
            res = craft.undock(settle_s=8.0)
            if not isinstance(res, Ok):
                craft.abort(f"Undock before KSC reentry failed: {res}")
            craft.require_vessel(part_name="command-25-1", min_crew=1)

        _set_athena_control()
        craft.activate_engines(part_name="cryoengine-pavonis-1")

        if craft.vessel.orbit.periapsis_altitude / 1000.0 > 45.0:
            res = craft.deorbit_to_ksc(pe_km=KSC_DEORBIT_PE_KM, sm_sep_bias_deg=22.0, daylight=True)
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

        res = craft.reenter_and_land(collect_science=False, arm_chutes_alt_km=15.0)
        if not isinstance(res, Ok):
            craft.abort(f"Athena 3 RealChute reentry & splashdown failed: {res}")
        craft.screenshot("orion_3_splashdown")
        log.info("Orion 3 splashdown confirmed (%s) — ready for recovery.", craft.vessel.situation.name)
