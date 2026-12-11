"""Hestia Hab 1 — Deliver PPD-F412M Hydroponics + Coriolis Centrifuge + 2x G4RD3N + S-1500 Snack Tug to Hestia 1.

Mission profile:
  1. Launch Hestia Hab 1 + Snack Cargo Tug on KL-250 Heavy to 150 km LKO (LaunchToRendezvous -> Hestia 1).
     - Fairing deploys automatically at 55 km; solar & DTS-M1 deploy after orbit.
  2. Rendezvous to 60 m off Hestia 1 -> brief pause so operator can optionally target a specific
     clear port on Hestia Depot 1's pier for Coriolis inflation clearance.
  3. Hard-dock nose Clamp-O-Tron (root port) to Hestia 1 at 0.35 m/s.
  4. Operator checkpoint: transfer 1,500 Snacks from tug's S-1500 (+ any spare LF/Ox, keeping ~150 m/s
     for tug deorbit), inflate Coriolis, activate SoilRecycler, manually fire TD-12 tug decoupler,
     switch to the detached tug, and back clear ~100 m on RCS.
  5. Coast to Apoapsis (quarter-orbit clearance from Hestia 1) and deorbit the empty Snack tug into Kerbin.
"""

from __future__ import annotations

from pathlib import Path
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fsw import Failed, Mission, Ok, dock_with_target, find_vessel_in_soi
from fsw.log import get_logger

log = get_logger("hestia_hab_1")

HESTIA_ALT_KM = 150.0


def _ensure_probe_control(vessel) -> None:
    """Ensure ascent control uses the upright Probodobodyne DSK core on the tug."""
    cores = vessel.parts.with_name("nfex-probe-dsk-1")
    if cores:
        vessel.parts.controlling = cores[0]
        log.info("Control point set to %s.", cores[0].title)


with Mission("Hestia Hab 1") as mission:
    # 4 stages bottom -> top:
    #   3: liftoff (3x Mainsail + 4x launch clamps)
    #   2: side_sep (2x radialDecoupler1-2 + 4x Sepratron I)
    #   1: tug (Decoupler.2 + Poodle)
    #   0: payload_sep (Decoupler.1 — fired manually after docking & Snacks transfer)
    craft = mission.craft(stages=["liftoff", "side_sep", "tug", "payload_sep"])

    if mission.step("launch"):
        _ensure_probe_control(craft.vessel)
        match craft.launch_to_orbit(
            alt_km=HESTIA_ALT_KM,
            inc_deg=0.0,
            stop_at="tug",
            fairing_alt_km=55.0,
            rendezvous_target="Hestia 1",
        ):
            case Ok():
                pass
            case Failed(reason=msg):
                craft.abort(f"Launch failed: {msg}")

    if mission.step("rendezvous"):
        log.info("In LKO with %.0f m/s dV on tug.", craft.stage_dv_ms)
        match craft.rendezvous("Hestia 1", distance_m=60.0):
            case Ok():
                pass
            case Failed(reason=msg):
                craft.hand_over(f"Rendezvous with Hestia 1 failed: {msg}")

        mission.wait_for_player(
            "Holding 60 m off Hestia 1. Optional: right-click your preferred clear Clamp-O-Tron on Hestia 1 "
            "(e.g. Depot pier for Coriolis clearance) -> 'Set as Target', then click Continue to dock."
        )

    if mission.step("dock"):
        target = find_vessel_in_soi(mission.ctx, "Hestia 1", body_name="Kerbin")
        nose_port = craft.vessel.parts.root.docking_port
        if nose_port is None:
            craft.hand_over("Root part is not the nose Clamp-O-Tron — dock manually.")
        else:
            chosen_tgt_port = mission.ctx.sc.target_docking_port
            if chosen_tgt_port is not None:
                log.info("Docking nose Clamp-O-Tron to operator-selected target port on %s.", target.name)
            else:
                log.info("Docking nose Clamp-O-Tron to nearest facing port on %s.", target.name)
            match dock_with_target(
                mission.ctx,
                target,
                speed_limit=0.35,
                my_port=nose_port,
                tgt_port=chosen_tgt_port,
            ):
                case Ok():
                    time.sleep(2.0)
                case Failed(reason=msg):
                    craft.hand_over(f"Docking did not complete cleanly: {msg}")

    if mission.step("transfer_and_detach"):
        mission.wait_for_player(
            "Hestia Hab 1 docked!\n"
            "  1. Transfer 1,500 Snacks from the tug's S-1500 into Hestia 1 (+ spare LF/Ox, keep ~150 m/s for tug deorbit).\n"
            "  2. Optionally deploy/inflate Coriolis & start SoilRecycler on PPD-F412M / Coriolis.\n"
            "  3. Fire TD-12 (Stage 0) to detach the empty Snack tug, switch active vessel to the TUG ('[' / ']'),\n"
            "     back ~100 m clear of Hestia 1 on RCS, then click Continue to deorbit the tug."
        )

    if mission.step("deorbit_tug"):
        v = craft.vessel
        if "hestia 1" == v.name.lower() or len(v.crew) > 0:
            craft.abort(
                f"SAFETY ABORT: Active vessel is '{v.name}' ({len(v.crew)} crew) — refusing to deorbit station! "
                "Switch to the detached uncrewed tug and resume from 'deorbit_tug'."
            )
        log.info("Deorbiting empty Snack tug '%s' (dV %.0f m/s) at Apoapsis -> Pe 15 km.", v.name, craft.stage_dv_ms)
        match craft.change_periapsis(15.0, at="apoapsis"):
            case Ok():
                log.info("Tug on destructive reentry trajectory (Pe %.1f km).", v.orbit.periapsis_altitude / 1000.0)
            case other:
                craft.hand_over(f"Tug deorbit burn did not complete cleanly: {other}")
