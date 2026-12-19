"""Hermes 4 — Uncrewed Athena 2 Rescue of Stranded Artemis 3 (4 Crew) & Daylight KSC Return.

Single-vessel rescue mission profile (uncrewed Athena 2 CSM on Atlas 2 Booster, 0/4 seats occupied):
  1. ascent: Verify OKTO2 probe core + 0 crew + command-25-1 root, launch on Atlas 2 to 122 km
     equatorial LKO (60 km LES drop, dynamic Iguanodon autostage stop), and take LKO photo op.
  2. s2_separation (Checkpoint #1 — stable 122 km LKO manual separation, Rule 4): Safe Atlas 2
     Stage 2 engine and pause in a re-validating loop until S2 is separated & deorbited cleanly;
     unconditionally re-arm solo Hermes 4 (control point, Poodle, solar/DTS-M1) outside the loop.
  3. rescue_dock (Checkpoint #2): Locate exact crewed 'Artemis 3' in Kerbin SOI (ignoring spent
     'Artemis 3 Ship' S2 hulks), rendezvous to 90 m, and hard-dock at 0.35 m/s (auto_select_port).
     Safe Poodle, lock SAS stability assist, and pause in a re-validating loop until all 4 crew
     (Jeb, Bill, Bob, Val) are aboard solo undocked Hermes 4; unconditionally re-arm outside loop.
  4. circularize_lko: From Artemis 3's ~488 x 85.3 km orbit, run guarded Apoapsis Pe-raise to
     122 km (if Pe < 110 km) and guarded Periapsis circularization (if Ap > 140 km) to prep for
     KRPC.Trajectories KSC targeting.
  5. ksc_reentry: Verify 4 rescued crew aboard solo Hermes 4, execute daylight KSC-targeted
     deorbit (Pe 36 km), warp to 105 km falling, stow solar/antennas, lock Pilot SAS Retrograde,
     separate Service Module directly via HeatShield2-neighbor Decoupler.2, and splash down under
     RealChute off KSC.
"""

from __future__ import annotations

from pathlib import Path
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fsw import (
    Mission,
    Ok,
    change_periapsis,
    circularize,
    clear_nodes,
    dock_with_target,
    execute_next_node,
    rendezvous_with_target,
)
from fsw.log import get_logger
from fsw.warp import safe_warp_altitude_km

log = get_logger("hermes_4")

LKO_ALT_KM = safe_warp_altitude_km("Kerbin")  # 122.0 km -> unlocks 100x rails warp during phasing.
LKO_MIN_PE_KM = 110.0
LKO_MAX_AP_KM = 140.0
PE_RAISE_MAX_DV_MS = 120.0
CIRC_MAX_DV_MS = 350.0
LKO_BURN_MAX_WAIT_S = 5400.0

ARTEMIS_TARGET_NAME = "Artemis 3"
RESCUE_CREW_COUNT = 4
RENDEZVOUS_STANDOFF_M = 90.0
MAX_PHASING_ORBITS = 10
DOCK_SPEED_LIMIT_MS = 0.35

KSC_DEORBIT_PE_KM = 36.0
REENTRY_WARP_ALT_KM = 105.0
CHUTE_ARM_ALT_KM = 15.0

POD_PART = "command-25-1"
PROBE_CORE_PART = "probeCoreOcto2.v2"
POODLE_PART = "liquidEngine2-2.v2"
ATLAS_S2_ENGINE = "cryoengine-iguanodon-1"
ATLAS_S2_PLATE = "EnginePlate2"


def _find_stranded_artemis_3(ctx, craft):
    """Locate stranded crewed 'Artemis 3' in Kerbin SOI (exact name + crew >= 1; ignores S2 hulks)."""
    matches = []
    for v in ctx.sc.vessels:
        try:
            if v == ctx.vessel:
                continue
            if v.name == ARTEMIS_TARGET_NAME and v.crew_count >= 1 and v.orbit.body.name == "Kerbin":
                matches.append(v)
        except Exception:
            continue
    if not matches:
        craft.abort(
            f"Could not find stranded '{ARTEMIS_TARGET_NAME}' (exact name, crew >= 1) in Kerbin SOI."
        )
    if len(matches) > 1:
        craft.abort(
            f"Ambiguous target: found {len(matches)} crewed vessels named '{ARTEMIS_TARGET_NAME}' in Kerbin SOI."
        )
    return matches[0]


def _guarded_node_burn(
    ctx,
    craft,
    planner_fn,
    *,
    max_dv_ms: float,
    max_wait_s: float,
    label: str,
) -> None:
    """Plan, guard (node exists, dV <= budget, 0 <= wait <= max_wait_s), and execute a MechJeb node."""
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
    if wait_s < 0.0 or wait_s > max_wait_s:
        clear_nodes(ctx)
        craft.abort(f"{label} node wait {wait_s:.1f} s outside guard [0, {max_wait_s:.0f} s].")

    log.info("%s: planned dV=%.1f m/s in T-%.0f s.", label, dv, wait_s)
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


with Mission("Hermes 4") as mission:
    craft = mission.craft()
    ctx = mission.ctx
    assert ctx is not None

    if mission.step("ascent"):
        craft.require_vessel(part_name=PROBE_CORE_PART, max_crew=0, forbid_station=True)
        if not craft.vessel.parts.with_name(POD_PART):
            craft.abort(f"Expected Athena 2 command pod '{POD_PART}' on Hermes 4.")
        if craft.vessel.situation.name == "pre_launch" and craft.vessel.parts.root.name != POD_PART:
            craft.abort(
                f"Root part is '{craft.vessel.parts.root.name}', not Athena 2 '{POD_PART}' — "
                "re-root Hermes 4 in VAB before rollout."
            )

        craft.set_control_from_root()
        s2_engines = craft.vessel.parts.with_name(ATLAS_S2_ENGINE)
        stop_stage = s2_engines[0].stage if s2_engines else 4
        log.info(
            "Hermes 4 uncrewed (0/4 seats) — dynamic Atlas 2 Stage 2 autostage stop: Stage %d.",
            stop_stage,
        )

        craft.require(
            craft.launch_to_orbit(
                alt_km=LKO_ALT_KM,
                inc_deg=0.0,
                stop_at=stop_stage,
                les_alt_km=60.0,
                deploy_panels=True,
                deploy_antennas=True,
                open_bays=False,
                countdown_s=10,
                hold_down_s=3,
            ),
            f"Launch uncrewed Hermes 4 to {LKO_ALT_KM:.0f} km LKO on Atlas 2",
        )
        if not mission.dry_run:
            pe_km = craft.vessel.orbit.periapsis_altitude / 1000.0
            if pe_km < 70.0:
                craft.abort(f"Post-ascent periapsis is {pe_km:.1f} km (< 70 km) — not in stable LKO.")
            craft.screenshot("01_hermes_4_lko")
            log.info(
                "Circular %.0f km LKO achieved on Atlas 2 Stage 2 (%.0f m/s remaining).",
                LKO_ALT_KM,
                craft.stage_dv_ms,
            )

    if mission.step("s2_separation"):
        if not mission.dry_run:
            while craft.vessel.parts.with_name(ATLAS_S2_ENGINE) or craft.vessel.parts.with_name(ATLAS_S2_PLATE):
                pods = craft.vessel.parts.with_name(POD_PART)
                if pods and craft.vessel.parts.controlling != pods[0]:
                    craft.vessel.parts.controlling = pods[0]
                for eng in craft.vessel.parts.engines:
                    if eng.part.name == ATLAS_S2_ENGINE and eng.active:
                        eng.active = False
                        log.info("Safed Atlas 2 Stage 2 engine (%s).", eng.part.title)
                mission.disarm_all()
                mission.wait_for_player(
                    f"Atlas 2 Stage 2 ready for zero-debris disposal in {LKO_ALT_KM:.0f} km LKO "
                    f"({craft.stage_dv_ms:.0f} m/s rem).\n"
                    "  1. Decouple Hermes 4 from Atlas 2 Stage 2 (right-click the TD-25 under Hermes 4's\n"
                    "     Poodle -> Decouple, or press SPACE once).\n"
                    "  2. Switch focus to Atlas 2 Stage 2 ('[' / ']') and deorbit cleanly for zero debris:\n"
                    "     .venv/bin/python tools/deorbit.py --at x_from_now --pe 15\n"
                    "  3. Switch focus back to Hermes 4 (0 crew) and press Continue."
                )
                if craft.vessel.parts.with_name(ATLAS_S2_ENGINE) or craft.vessel.parts.with_name(ATLAS_S2_PLATE):
                    log.warning("Atlas 2 Stage 2 is still attached — re-prompting before arming Hermes 4.")

        # Unconditional post-separation arming outside loop (Rule 4).
        craft.require_vessel(part_name=PROBE_CORE_PART, max_crew=0, forbid_station=True)
        craft.set_control_from_root()
        pods = craft.vessel.parts.with_name(POD_PART)
        if pods and craft.vessel.parts.controlling != pods[0]:
            craft.vessel.parts.controlling = pods[0]
        craft.activate_engines(part_name=POODLE_PART)
        craft.deploy_payload(open_bays=False)
        log.info("Hermes 4 CSM armed solo (%.0f m/s dV, 0/4 seats occupied).", craft.stage_dv_ms)

    if mission.step("rescue_dock"):
        if craft.vessel.parts.with_name(ATLAS_S2_ENGINE) or craft.vessel.parts.with_name(ATLAS_S2_PLATE):
            craft.abort("Atlas 2 Stage 2 is still attached — separate and deorbit S2 before rendezvous.")

        already_docked = (
            len(craft.vessel.parts.with_name(POD_PART)) >= 2
            or any(p.state == ctx.sc.DockingPortState.docked for p in craft.vessel.parts.docking_ports)
        )
        if not already_docked:
            craft.require_vessel(part_name=PROBE_CORE_PART, max_crew=0, forbid_station=True)
            pods = craft.vessel.parts.with_name(POD_PART)
            if pods and craft.vessel.parts.controlling != pods[0]:
                craft.vessel.parts.controlling = pods[0]
            craft.activate_engines(part_name=POODLE_PART)
            craft.deploy_payload(open_bays=False)

            target = _find_stranded_artemis_3(ctx, craft)
            log.info(
                "Target acquired: '%s' (%.1f x %.1f km, %.2f deg inc, %d crew).",
                target.name,
                target.orbit.apoapsis_altitude / 1000.0,
                target.orbit.periapsis_altitude / 1000.0,
                target.orbit.inclination * 57.2957795,
                target.crew_count,
            )

            craft.require(
                rendezvous_with_target(
                    ctx,
                    target,
                    desired_distance=RENDEZVOUS_STANDOFF_M,
                    max_phasing_orbits=MAX_PHASING_ORBITS,
                    wait_comms=True,
                ),
                f"Rendezvous {RENDEZVOUS_STANDOFF_M:.0f} m off {ARTEMIS_TARGET_NAME}",
            )

            still_undocked = (
                len(craft.vessel.parts.with_name(POD_PART)) < 2
                and not any(p.state == ctx.sc.DockingPortState.docked for p in craft.vessel.parts.docking_ports)
            )
            if still_undocked:
                target = _find_stranded_artemis_3(ctx, craft)
                craft.require(
                    dock_with_target(
                        ctx,
                        target,
                        speed_limit=DOCK_SPEED_LIMIT_MS,
                        auto_select_port=True,
                        wait_comms=True,
                    ),
                    f"Hard-dock Hermes 4 with {ARTEMIS_TARGET_NAME}",
                )

        if not mission.dry_run:
            time.sleep(2.5)
            craft.screenshot("02_hermes_4_docked_artemis_3")

            while (
                len(craft.vessel.crew) < RESCUE_CREW_COUNT
                or len(craft.vessel.parts.with_name(POD_PART)) != 1
                or not craft.vessel.parts.with_name(POODLE_PART)
                or any(p.state == ctx.sc.DockingPortState.docked for p in craft.vessel.parts.docking_ports)
            ):
                for eng in craft.vessel.parts.engines:
                    if eng.part.name == POODLE_PART and eng.active:
                        eng.active = False
                        log.info("Safed docked CSM engine (%s).", eng.part.title)
                mission.disarm_all()
                try:
                    craft.vessel.control.sas = True
                    craft.vessel.control.sas_mode = ctx.sc.SASMode.stability_assist
                except Exception:
                    pass
                mission.wait_for_player(
                    "Hermes 4 hard-docked to Artemis 3 — Crew Rescue & Undock Handover:\n"
                    "  1. Transfer Jebediah, Bill, Bob, and Valentina (and any stored science) from\n"
                    "     Artemis 3 into Hermes 4 (Mk3B 'Pandora').\n"
                    "  2. Right-click Hermes 4's dockingPort2 (Clamp-O-Tron) -> Undock, confirm focus is\n"
                    "     on Hermes 4 (4 crew), back 30-50 m clear on RCS ('N'), and press Continue.\n"
                    "     (The dead 6-part Artemis 3 hulk can be cleaned up in Tracking Station afterward.)"
                )
                if (
                    len(craft.vessel.crew) < RESCUE_CREW_COUNT
                    or len(craft.vessel.parts.with_name(POD_PART)) != 1
                    or not craft.vessel.parts.with_name(POODLE_PART)
                    or any(p.state == ctx.sc.DockingPortState.docked for p in craft.vessel.parts.docking_ports)
                ):
                    log.warning(
                        "Post-undock check failed (crew=%d, pods=%d, poodle=%s) — re-prompting.",
                        len(craft.vessel.crew),
                        len(craft.vessel.parts.with_name(POD_PART)),
                        bool(craft.vessel.parts.with_name(POODLE_PART)),
                    )

        # Unconditional post-undock arming outside loop (Rule 4).
        craft.require_vessel(part_name=POD_PART, min_crew=RESCUE_CREW_COUNT, forbid_station=True)
        craft.set_control_from_root()
        pods = craft.vessel.parts.with_name(POD_PART)
        if pods and craft.vessel.parts.controlling != pods[0]:
            craft.vessel.parts.controlling = pods[0]
        craft.activate_engines(part_name=POODLE_PART)
        time.sleep(0.5)
        rescued = [c.name for c in craft.vessel.crew]
        log.info(
            "Hermes 4 solo with %d rescued crew (%s | CSM dV %.0f m/s).",
            len(rescued),
            ", ".join(rescued),
            craft.stage_dv_ms,
        )

    if mission.step("circularize_lko"):
        craft.require_vessel(part_name=POD_PART, min_crew=RESCUE_CREW_COUNT, forbid_station=True)
        if craft.body_name != "Kerbin":
            craft.abort(f"Expected Kerbin SOI for LKO circularization, currently in {craft.body_name} SOI.")
        if any(p.state == ctx.sc.DockingPortState.docked for p in craft.vessel.parts.docking_ports):
            craft.abort("Hermes 4 is still docked — undock cleanly from Artemis 3 before circularizing.")
        if craft.vessel.orbit.eccentricity >= 1.0:
            craft.abort("Hermes 4 is on a hyperbolic trajectory — refusing LKO circularization.")

        pods = craft.vessel.parts.with_name(POD_PART)
        if pods and craft.vessel.parts.controlling != pods[0]:
            craft.vessel.parts.controlling = pods[0]
        craft.activate_engines(part_name=POODLE_PART)
        time.sleep(0.5)

        pe_km = craft.vessel.orbit.periapsis_altitude / 1000.0
        ap_km = craft.vessel.orbit.apoapsis_altitude / 1000.0
        log.info("Rescue orbit before LKO prep: %.1f x %.1f km (CSM dV %.0f m/s).", ap_km, pe_km, craft.stage_dv_ms)

        if pe_km < LKO_MIN_PE_KM:
            if ap_km >= LKO_ALT_KM:
                _guarded_node_burn(
                    ctx,
                    craft,
                    lambda: change_periapsis(ctx, LKO_ALT_KM, time_ref="apoapsis", execute=False),
                    max_dv_ms=PE_RAISE_MAX_DV_MS,
                    max_wait_s=LKO_BURN_MAX_WAIT_S,
                    label=f"Raise LKO periapsis to {LKO_ALT_KM:.0f} km",
                )
            else:
                _guarded_node_burn(
                    ctx,
                    craft,
                    lambda: circularize(ctx, time_ref="apoapsis", execute=False),
                    max_dv_ms=PE_RAISE_MAX_DV_MS,
                    max_wait_s=LKO_BURN_MAX_WAIT_S,
                    label="Circularize LKO at apoapsis",
                )

        ap_km = craft.vessel.orbit.apoapsis_altitude / 1000.0
        if ap_km > LKO_MAX_AP_KM:
            _guarded_node_burn(
                ctx,
                craft,
                lambda: circularize(ctx, time_ref="periapsis", execute=False),
                max_dv_ms=CIRC_MAX_DV_MS,
                max_wait_s=LKO_BURN_MAX_WAIT_S,
                label="Circularize LKO at periapsis",
            )

        log.info(
            "LKO ready for KSC targeting: %.1f x %.1f km (CSM dV %.0f m/s).",
            craft.vessel.orbit.apoapsis_altitude / 1000.0,
            craft.vessel.orbit.periapsis_altitude / 1000.0,
            craft.stage_dv_ms,
        )

    if mission.step("ksc_reentry"):
        craft.require_vessel(part_name=POD_PART, min_crew=RESCUE_CREW_COUNT, forbid_station=True)
        if craft.body_name != "Kerbin":
            craft.abort(f"Expected Kerbin SOI for KSC reentry, currently in {craft.body_name} SOI.")
        if any(p.state == ctx.sc.DockingPortState.docked for p in craft.vessel.parts.docking_ports):
            craft.abort("Hermes 4 is still docked — undock cleanly before deorbiting.")

        pods = craft.vessel.parts.with_name(POD_PART)
        if pods and craft.vessel.parts.controlling != pods[0]:
            craft.vessel.parts.controlling = pods[0]

        pe_now_km = craft.vessel.orbit.periapsis_altitude / 1000.0
        if pe_now_km >= 70.0:
            craft.activate_engines(part_name=POODLE_PART)
            time.sleep(0.5)
            craft.require(
                craft.deorbit_to_ksc(pe_km=KSC_DEORBIT_PE_KM, daylight=True),
                "Daylight KSC-targeted Kerbin deorbit burn",
            )
        else:
            log.info("Already on suborbital reentry trajectory (Pe %.1f km) — skipping deorbit burn.", pe_now_km)

        pe_km = craft.vessel.orbit.periapsis_altitude / 1000.0
        if pe_km >= 70.0:
            craft.abort(
                f"Periapsis is {pe_km:.1f} km (>= 70 km) — refusing to jettison Service Module while orbital."
            )

        craft.warp_to_altitude(REENTRY_WARP_ALT_KM, falling=True)
        craft.stow_payload(retract_panels=True, retract_antennas=True)
        craft.lock_sas_retrograde(settle_s=4.0, retract_antennas=True)

        # Control-before-decouple (Rule 4): direct HeatShield2-neighbor Decoupler.2 SM separation.
        pods = craft.vessel.parts.with_name(POD_PART)
        if pods and craft.vessel.parts.controlling != pods[0]:
            craft.vessel.parts.controlling = pods[0]
        if _decouple_part(craft.vessel, "Decoupler.2", neighbor_name="HeatShield2"):
            time.sleep(1.5)

        craft.require(
            craft.reenter_and_land(collect_science=False, arm_chutes_alt_km=CHUTE_ARM_ALT_KM),
            "Hermes 4 RealChute reentry and KSC splashdown",
        )
        craft.screenshot("03_hermes_4_ksc_splashdown")

        fl = craft.vessel.flight(craft.vessel.orbit.body.reference_frame)
        log.info(
            "Hermes 4 splashdown/touchdown confirmed at (lat %+.2f, lon %+.2f, situation=%s). "
            "Recover Hermes 4 to bring Jebediah, Bill, Bob, and Valentina home.",
            fl.latitude,
            fl.longitude,
            craft.vessel.situation.name,
        )
