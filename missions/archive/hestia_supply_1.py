"""Hestia Supply 1 — Permanent Logistics Wing (Snacks + Soil Buffer + MonoPropellant) for Hestia 1.

Single-vessel mission profile (Hestia Supply 1 on KL-250H):
  1. Launch on KL-250H via LaunchToRendezvous -> Hestia 1 into 150 km equatorial LKO
     (fairing jettison @ 55 km; explicit stage_to('tug') guard ensures core never rides to station).
  2. Rendezvous to 150 m off Hestia 1 (station clearance floor inside 200 m port-target range),
     pause so operator can optionally target a specific free Clamp-O-Tron on Hestia 1.
  3. Automated nose-port hard dock @ 0.35 m/s via MechJeb Docking Autopilot.
  4. Operator checkpoint: transfer spare LF/Ox from tug's X200-16 into Hestia 1 (keeping ~150 m/s
     for tug deorbit), check Coriolis SoilRecycler, manually fire Stage 0 (TD-12) to detach the
     disposable tug, switch active vessel to the detached tug ('[' / ']'), and wait ~60 s to drift
     clear of Hestia 1 before continuing.
  5. Safety-verified tug deorbit burn (Pe 15 km at Apoapsis -> destructive Kerbin reentry).
"""

from __future__ import annotations

from pathlib import Path
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fsw import Mission, dock_with_target, find_vessel_in_soi
from fsw.log import get_logger

log = get_logger("hestia_supply_1")

HESTIA_ALT_KM = 150.0


def _is_hestia_station(vessel) -> bool:
    """Safety guard: refuse to deorbit Hestia 1 or any crewed vessel."""
    if vessel.name.strip().lower() == "hestia 1" or len(vessel.crew) > 0:
        return True
    if vessel.parts.with_name("sspx-inflatable-centrifuge-25-1") or vessel.parts.with_name("sspx-greenhouse-25-1"):
        return True
    return False


with Mission("Hestia Supply 1") as mission:
    # 4-stage layout (bottom -> top, matching Hestia Supply 1.craft on KL-250H):
    #   3: boosters    (4x Thumper @ 85%, Mainsail @ 90%, 4x launch clamps)
    #   2: core        (4x radialDecoupler)
    #   1: tug         (Decoupler.2 + Poodle)
    #   0: payload_sep (Decoupler.1 — fired manually after docking & transfer)
    craft = mission.craft(stages=["boosters", "core", "tug", "payload_sep"])
    ctx = mission.ctx
    assert ctx is not None

    if mission.step("launch"):
        craft.set_control_from_root()
        mission.countdown(5, "Launching Hestia Supply 1")
        craft.require(
            craft.launch_to_orbit(
                alt_km=HESTIA_ALT_KM,
                inc_deg=0.0,
                stop_at="tug",
                fairing_alt_km=55.0,
                rendezvous_target="Hestia 1",
            ),
            "Launch to 150 km LKO",
        )
        # Never carry a spent KL-250H core into station rendezvous.
        if not mission.dry_run and craft.current_stage > craft.stage_number("tug"):
            craft.stage_to("tug")
            log.info("Separated booster core cleanly -> Tug dV %.0f m/s.", craft.stage_dv_ms)

    if mission.step("rendezvous"):
        log.info("In LKO with %.0f m/s dV on tug.", craft.stage_dv_ms)
        craft.require(craft.rendezvous("Hestia 1", distance_m=150.0), "Rendezvous with Hestia 1")
        mission.wait_for_player(
            "Holding ~150 m off Hestia 1. Optional: right-click your preferred free Clamp-O-Tron on Hestia 1 "
            "-> 'Set as Target' (otherwise dock auto-picks the closest facing free port), then press ENTER to dock."
        )

    if mission.step("dock"):
        target = find_vessel_in_soi(ctx, "Hestia 1", body_name="Kerbin")
        nose_port = craft.vessel.parts.root.docking_port
        if nose_port is None:
            craft.hand_over("Root part is not the nose Clamp-O-Tron — dock manually.")
        else:
            chosen_tgt_port = ctx.sc.target_docking_port
            if chosen_tgt_port is not None:
                log.info("Docking nose Clamp-O-Tron to operator-selected port on %s.", target.name)
            else:
                log.info("Docking nose Clamp-O-Tron to nearest facing port on %s.", target.name)
            craft.require(
                dock_with_target(ctx, target, speed_limit=0.35, my_port=nose_port, tgt_port=chosen_tgt_port),
                "Dock with Hestia 1",
            )
            time.sleep(2.0)

    if mission.step("transfer_and_detach"):
        mission.wait_for_player(
            "Hestia Supply 1 docked!\n"
            "  1. Optional: transfer spare LF/Ox from the tug's X200-16 into Hestia 1 (keep ~150 m/s for tug deorbit).\n"
            "  2. Check Coriolis SoilRecycler PAW while on Hestia 1.\n"
            "  3. Fire Stage 0 (TD-12) to detach the disposable tug, switch active vessel to the detached tug ('[' / ']'),\n"
            "     let it drift ~50-100 m clear of Hestia 1, then press ENTER to deorbit the tug."
        )

    if mission.step("deorbit_tug"):
        v = craft.vessel
        if _is_hestia_station(v):
            craft.abort(
                f"SAFETY ABORT: Active vessel is '{v.name}' ({len(v.crew)} crew) — refusing to deorbit station! "
                "Switch to the detached uncrewed tug and resume from 'deorbit_tug'."
            )
        log.info("Deorbiting disposable tug '%s' (dV %.0f m/s) at Apoapsis -> Pe 15 km.", v.name, craft.stage_dv_ms)
        craft.require(craft.change_periapsis(15.0, at="apoapsis"), "Tug deorbit burn")
        log.info("Tug on destructive Kerbin reentry (Pe %.1f km).", v.orbit.periapsis_altitude / 1000.0)
