"""Hestia Expedition 5 — Athena 2 Crew Rotation, SSOneYear 4-Crew Return & Daylight KSC Reentry.

Single-vessel mission profile (Athena 2 CSM on Atlas 2 Booster):
  1. launch_lko: Verify command-25-1 root + 4 crew (Munbro, Lagergee, Leested, Jouki), launch
     on Atlas 2 to 122 km equatorial LKO (safe_warp_altitude_km('Kerbin'), 60 km LES drop,
     autostage stop derived dynamically from cryoengine-iguanodon-1), photo op, and pause for
     zero-debris Atlas 2 Stage 2 separation & deorbit.
  2. rendezvous_and_dock: Unconditional post-sep control point (command-25-1) + Poodle arming
     + payload deploy -> autonomous 50 m rendezvous and 0.35 m/s hard dock with Hestia 1 ->
     photo op -> safe docked Poodle.
  3. crew_rotation_handover: Operator rotates fresh crew (Munbro, Lagergee, Leested, Jouki)
     into Hestia 1 (2/2 Scientists in PMA-4 'Nature' + overflow Minmus experiments), boards
     returning SSOneYear crew (Podrod, Rodbree, Sivey, Doodry) into Athena 2, optionally tops
     up MP/Snacks, and undocks cleanly with focus on Athena 2.
  4. deorbit_ksc_daylight: Strict vessel/crew guard (forbid_station=True, min_crew=4), re-arm
     Poodle, and execute daylight KSC-targeted deorbit via craft.deorbit_to_ksc (KRPC.Trajectories).
  5. reentry_and_splashdown: Warp to 120 km falling, stow solar/antennas, lock Pilot stock SAS
     Retrograde (plasmaBlackout-safe), control-before-decouple HeatShield2-neighbor Decoupler.2
     for clean SM burn-up, RealChute splashdown off KSC beach, and final photo op.
"""

from __future__ import annotations

from pathlib import Path
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fsw import Mission
from fsw.log import get_logger
from fsw.warp import safe_warp_altitude_km

log = get_logger("hestia_exp_5")

LKO_ALT_KM = safe_warp_altitude_km("Kerbin")  # 122.0 km -> unlocks 100x rails warp during phasing.
HESTIA_TARGET = "Hestia 1"
HESTIA_STANDOFF_M = 50.0
DOCK_SPEED_LIMIT_MS = 0.35

KSC_DEORBIT_PE_KM = 36.0
KSC_TARGET_LAT = -0.05
KSC_TARGET_LON = -73.8
KSC_MAX_SUN_ANGLE_DEG = 65.0
REENTRY_WARP_ALT_KM = 120.0
CHUTE_ARM_ALT_KM = 15.0

POD_PART = "command-25-1"
POODLE_PART = "liquidEngine2-2.v2"
ATLAS_S2_ENGINE = "cryoengine-iguanodon-1"


def _set_control_to_pod(vessel) -> None:
    """Set flight control point to Athena 2's Pandora command pod (immune to post-dock root shifts)."""
    pods = vessel.parts.with_name(POD_PART)
    target = pods[0] if pods else vessel.parts.root
    if vessel.parts.controlling != target:
        vessel.parts.controlling = target
    log.info("Control point set to %s.", target.title)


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


with Mission("Hestia Expedition 5") as mission:
    # Autostage stop is derived dynamically from live Atlas 2 Stage 2 Iguanodon (default Stage 4),
    # and SM separation uses HeatShield2-neighbor Decoupler.2 lookup (immune to stage renumbering).
    craft = mission.craft()
    ctx = mission.ctx
    assert ctx is not None

    if mission.step("launch_lko"):
        craft.require_vessel(part_name=POD_PART, min_crew=4, forbid_station=True)
        if craft.vessel.situation.name == "pre_launch":
            if craft.vessel.parts.root.name != POD_PART:
                craft.abort(
                    f"Root part is '{craft.vessel.parts.root.name}', not Athena 2 '{POD_PART}' — "
                    "re-root Hestia Expedition 5 in VAB before rollout."
                )
        crew = [c.name for c in craft.vessel.crew]
        log.info("Hestia Expedition 5 crew manifest (%d): %s.", len(crew), ", ".join(crew))
        if not craft.has_contract("Live for One Year in Space"):
            log.warning("Contract 'Live for One Year in Space' (SSOneYear) not active — verify Mission Control.")

        craft.set_control_from_root()
        s2_engines = craft.vessel.parts.with_name(ATLAS_S2_ENGINE)
        stop_stage = s2_engines[0].stage if s2_engines else 4
        log.info("Dynamic Atlas 2 Stage 2 autostage stop derived from %s: Stage %d.", ATLAS_S2_ENGINE, stop_stage)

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
            f"Launch Athena 2 to {LKO_ALT_KM:.0f} km LKO on Atlas 2",
        )
        if not mission.dry_run:
            craft.screenshot("01_hestia_exp_5_lko")
            log.info(
                "Circular %.0f km LKO achieved on Atlas 2 Stage 2 (%.0f m/s remaining).",
                LKO_ALT_KM,
                craft.stage_dv_ms,
            )
            if craft.vessel.parts.with_name(ATLAS_S2_ENGINE):
                _set_control_to_pod(craft.vessel)
                mission.disarm_all()
                mission.wait_for_player(
                    f"Atlas 2 Stage 2 ready for zero-debris disposal in {LKO_ALT_KM:.0f} km LKO "
                    f"({craft.stage_dv_ms:.0f} m/s rem).\n"
                    "  1. Separate Athena 2 from Atlas 2 Stage 2 (press SPACE once for Stage 3, or PAW Decouple\n"
                    "     the TD-25 under Athena 2's Poodle).\n"
                    "  2. Switch focus to Atlas 2 Stage 2 ('[' / ']') and deorbit cleanly for zero debris:\n"
                    "     .venv/bin/python tools/deorbit.py --at x_from_now --pe 15\n"
                    "  3. Switch focus back to Athena 2 (Hestia Expedition 5) and press Continue to rendezvous\n"
                    "     and dock with Hestia 1."
                )

    if mission.step("rendezvous_and_dock"):
        craft.require_vessel(part_name=POD_PART, min_crew=4, forbid_station=True)
        if craft.vessel.parts.with_name(ATLAS_S2_ENGINE):
            craft.abort(
                "Atlas 2 Stage 2 is still attached — separate and deorbit S2 before approaching Hestia 1."
            )

        # Unconditional post-separation control-point selection & CSM arming (Rule 4).
        _set_control_to_pod(craft.vessel)
        craft.activate_engines(part_name=POODLE_PART)
        craft.deploy_payload(open_bays=False)
        log.info(
            "Athena 2 CSM armed solo (%.0f m/s dV) — starting autonomous rendezvous with %s.",
            craft.stage_dv_ms,
            HESTIA_TARGET,
        )

        # craft.rendezvous sets ctx.sc.target_vessel = Hestia 1 so Flight Replay V5.1 records target orbit + live dot.
        craft.require(
            craft.rendezvous(HESTIA_TARGET, body="Kerbin", distance_m=HESTIA_STANDOFF_M),
            f"Rendezvous {HESTIA_STANDOFF_M:.0f} m off {HESTIA_TARGET}",
        )
        craft.require(
            craft.dock_with(HESTIA_TARGET, body="Kerbin", speed_limit=DOCK_SPEED_LIMIT_MS),
            f"Hard-dock Athena 2 with {HESTIA_TARGET}",
        )

        if not mission.dry_run:
            time.sleep(2.5)
            craft.screenshot("02_hestia_exp_5_docked")
            for eng in craft.vessel.parts.engines:
                if eng.part.name == POODLE_PART and eng.active:
                    eng.active = False
                    log.info("Safed docked CSM engine (%s).", eng.part.title)

    if mission.step("crew_rotation_handover"):
        mission.disarm_all()
        if not mission.dry_run:
            mission.wait_for_player(
                "Athena 2 hard-docked to Hestia 1 — Crew Rotation & SSOneYear Return Handover:\n"
                "  1. Transfer fresh crew (Munbro [Pilot], Lagergee [Engineer], Leested [Scientist],\n"
                "     Jouki [Scientist]) into Hestia 1 (seat Leested + Jouki in PMA-4 'Nature' lab,\n"
                "     and load any of the ~8 overflow Minmus experiments from the airlock into the lab).\n"
                "  2. Board returning SSOneYear crew (Podrod [Pilot], Rodbree, Sivey, Doodry) into\n"
                "     Athena 2 (Mk3B 'Pandora').\n"
                "  3. Optional: top up Athena 2 MP / Snacks from Hestia 1 if needed.\n"
                "  4. Undock Athena 2 cleanly from Hestia 1, back ~30-50 m clear on RCS, keep focus\n"
                "     on Athena 2 (NOT Hestia 1), and press Continue for daylight KSC deorbit."
            )

    if mission.step("deorbit_ksc_daylight"):
        craft.require_vessel(part_name=POD_PART, min_crew=4, forbid_station=True)
        if any(p.state == ctx.sc.DockingPortState.docked for p in craft.vessel.parts.docking_ports):
            craft.abort(
                "Athena 2 is still docked — undock cleanly from Hestia 1 and back clear before firing Poodle."
            )

        craft.set_control_from_root()
        _set_control_to_pod(craft.vessel)
        craft.activate_engines(part_name=POODLE_PART)
        time.sleep(0.5)

        ret_crew = [c.name for c in craft.vessel.crew]
        log.info(
            "Returning '%s' (%d crew: %s | CSM dV %.0f m/s) for daylight KSC-targeted deorbit.",
            craft.vessel.name,
            len(ret_crew),
            ", ".join(ret_crew),
            craft.stage_dv_ms,
        )

        pe_now_km = craft.vessel.orbit.periapsis_altitude / 1000.0
        if pe_now_km > 70.0:
            craft.require(
                craft.deorbit_to_ksc(
                    pe_km=KSC_DEORBIT_PE_KM,
                    target_lat=KSC_TARGET_LAT,
                    target_lon=KSC_TARGET_LON,
                    daylight=True,
                    max_sun_angle_deg=KSC_MAX_SUN_ANGLE_DEG,
                ),
                "Daylight KSC-targeted Kerbin deorbit burn",
            )
        else:
            log.info("Already on suborbital reentry trajectory (Pe %.1f km) — skipping deorbit burn.", pe_now_km)

    if mission.step("reentry_and_splashdown"):
        craft.require_vessel(part_name=POD_PART, min_crew=4, forbid_station=True)
        _set_control_to_pod(craft.vessel)

        pe_km = craft.vessel.orbit.periapsis_altitude / 1000.0
        if pe_km >= 70.0:
            craft.abort(
                f"Periapsis is {pe_km:.1f} km (>= 70 km) — refusing to jettison Service Module while orbital."
            )

        craft.warp_to_altitude(REENTRY_WARP_ALT_KM, falling=True)
        craft.stow_payload(retract_panels=True, retract_antennas=True, close_bays=True)
        craft.lock_sas_retrograde(settle_s=4.0, retract_antennas=True)

        # Control-before-decouple (Rule 4): separate SM via HeatShield2-neighbor Decoupler.2 for clean burn-up.
        _set_control_to_pod(craft.vessel)
        if _decouple_part(craft.vessel, "Decoupler.2", neighbor_name="HeatShield2"):
            time.sleep(1.5)

        craft.require(
            craft.reenter_and_land(collect_science=False, arm_chutes_alt_km=CHUTE_ARM_ALT_KM),
            "Athena 2 RealChute reentry and KSC splashdown",
        )
        craft.screenshot("03_hestia_exp_5_ksc_splashdown")

        fl = craft.vessel.flight(craft.vessel.orbit.body.reference_frame)
        log.info(
            "Splashdown/touchdown confirmed at (lat %+.2f, lon %+.2f, situation=%s). "
            "Recover Athena 2 to return Podrod, Rodbree, Sivey, and Doodry and close 'Live for One Year in Space' (SSOneYear).",
            fl.latitude,
            fl.longitude,
            craft.vessel.situation.name,
        )
