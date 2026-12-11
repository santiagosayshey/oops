"""Hestia Expedition 3 — Athena 1 maiden crewed flight (SSSixMonths rotation + Coriolis inflation + OG 4 return).

Mission profile:
  1. Launch Athena 1 (4 crew: Erlo Engineer, Leested & Lumy Scientists, 1 Pilot) on KL-250 M to 150 km LKO
     via LaunchToRendezvous -> Hestia 1 (LES jettisons at Stage 3 core sep with Poodle).
  2. Rendezvous to 150 m off Hestia 1 (safe station clearance + inside 200 m docking-port range) and pause
     so the operator can optionally target a specific free Clamp-O-Tron on Hestia 1.
  3. Hard-dock nose Clamp-O-Tron to Hestia 1 at 0.4 m/s and safe docked Poodle engine.
  4. Operator handover: confirm 180-day SSSixMonths timer started, move relief crew onto Hestia 1 (Scientists
     into PMA-4 'Nature'), inflate + spin up + start SoilRecycler on Coriolis using Bill + Erlo, board all 4
     outgoing crew (Val, Bill, Bob, Sivey) into Athena's Pandora pod, manually undock, switch to Athena, and
     back ~50-100 m clear on RCS.
  5. Safety-verified deorbit burn (Pe 30 km at Apoapsis), warp to 80 km, SAS Retrograde, retract antennas,
     and separate Service Module (immune to post-docking stage renumbering).
  6. Atmospheric reentry, auto-armed drogues + main chutes, and recovery of the OG 4 crew.
"""

from __future__ import annotations

from pathlib import Path
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fsw import Failed, Mission, Ok, dock_with_target, find_vessel_in_soi
from fsw.log import get_logger

log = get_logger("hestia_exp_3")

HESTIA_ALT_KM = 150.0


def _has_active_contract(sc, title_substr: str) -> bool:
    return any(title_substr.lower() in c.title.lower() for c in sc.contract_manager.active_contracts)


def _is_hestia_station(vessel) -> bool:
    """True if vessel is Hestia 1 (refuse to deorbit the station)."""
    if vessel.name.strip().lower() == "hestia 1":
        return True
    if vessel.parts.with_name("sspx-inflatable-centrifuge-25-1"):
        return True
    if vessel.parts.with_name("sspx-greenhouse-25-1"):
        return True
    return False


with Mission("Hestia Expedition 3") as mission:
    # 6-stage layout (bottom -> top, LES moved to Stage 3 with Poodle + booster Decoupler.2):
    #   5: boosters (2x Thumper @ 75%, Mainsail @ 75%, 2x launch clamps)
    #   4: core     (2x radialDecoupler)
    #   3: csm      (Poodle, booster Decoupler.2, LaunchEscapeSystem)
    #   2: sm_sep   (SM Decoupler.2)
    #   1: drogues  (2x radialDrogue)
    #   0: mains    (4x parachuteRadial)
    craft = mission.craft(stages=["boosters", "core", "csm", "sm_sep", "drogues", "mains"])

    if mission.step("launch"):
        crew = [c.name for c in craft.vessel.crew]
        if len(crew) < 2:
            craft.abort("Hestia Expedition 3 requires at least 2 crewmembers onboard (SSSixMonths).")
        if len(crew) < 4:
            log.warning("Launching with %d crew (%s); 4 recommended for full crew swap.", len(crew), ", ".join(crew))
        else:
            log.info("Crew manifest (%d): %s.", len(crew), ", ".join(crew))

        if not _has_active_contract(mission.ctx.sc, "Live for 180 Days in Space"):
            craft.abort("Accept 'Live for 180 Days in Space' (SSSixMonths) in Mission Control before launching.")

        match craft.launch_to_orbit(
            alt_km=HESTIA_ALT_KM,
            inc_deg=0.0,
            stop_at="csm",
            rendezvous_target="Hestia 1",
        ):
            case Ok():
                pass
            case Failed(reason=msg):
                craft.abort(f"Launch failed: {msg}")

    if mission.step("rendezvous"):
        log.info("In LKO with %.0f m/s dV on Athena CSM.", craft.stage_dv_ms)
        match craft.rendezvous("Hestia 1", distance_m=150.0):
            case Ok():
                pass
            case Failed(reason=msg):
                craft.hand_over(f"Rendezvous with Hestia 1 failed: {msg}")

        mission.wait_for_player(
            "Holding ~150 m off Hestia 1. Optional: right-click your preferred free Clamp-O-Tron on Hestia 1 "
            "-> 'Set as Target' (otherwise dock auto-picks the closest facing free port), then click Continue."
        )

    if mission.step("dock"):
        target = find_vessel_in_soi(mission.ctx, "Hestia 1", body_name="Kerbin")
        chosen_tgt_port = mission.ctx.sc.target_docking_port
        if chosen_tgt_port is not None:
            log.info("Docking Athena nose Clamp-O-Tron to operator-selected port on %s.", target.name)
        else:
            log.info("Docking Athena nose Clamp-O-Tron to nearest facing port on %s.", target.name)

        match dock_with_target(
            mission.ctx,
            target,
            speed_limit=0.4,
            tgt_port=chosen_tgt_port,
        ):
            case Ok():
                time.sleep(2.5)
            case Failed(reason=msg):
                craft.hand_over(f"Docking did not complete cleanly: {msg}")

        # Safe docked CSM Poodle engine while berthed at Hestia 1.
        for eng in craft.vessel.parts.engines:
            if eng.part.name == "liquidEngine2-2.v2" and eng.active:
                eng.active = False
                log.info("Safed docked CSM engine (%s) for station handover.", eng.part.title)

    if mission.step("rotate_and_inflate"):
        mission.wait_for_player(
            "Hestia Expedition 3 docked to Hestia 1.\n"
            "  1. Confirm 'Live for 180 Days in Space' (SSSixMonths) 180-day timer started ticking.\n"
            "  2. Move the 4 relief crew (Erlo, Leested, Lumy, Pilot) into Hestia 1 (seat Scientists in PMA-4 lab).\n"
            "  3. With Bill + Erlo both aboard Hestia 1, on Coriolis click: Inflate -> Start Rotation -> Start Soil Recycler.\n"
            "  4. Board the 4 outgoing crew (Val, Bill, Bob, Sivey) into Athena's Pandora pod.\n"
            "  5. Manually undock Athena's nose Clamp-O-Tron, switch focus to Athena ('[' / ']'), back ~50-100 m clear\n"
            "     on RCS, confirm the 180-day timer is still ticking in Contracts, then click Continue to deorbit."
        )

    if mission.step("deorbit"):
        v = craft.vessel
        if _is_hestia_station(v):
            craft.abort(
                f"SAFETY ABORT: Active vessel is '{v.name}' (Hestia 1) — refusing to deorbit station. "
                "Switch to the undocked Athena CSM and resume from 'deorbit'."
            )

        pods = v.parts.with_name("command-25-1")
        if not pods:
            craft.abort(
                f"SAFETY ABORT: Active vessel '{v.name}' has no Pandora pod — switch to Athena CSM and resume from 'deorbit'."
            )

        v.parts.controlling = pods[0]
        for eng in v.parts.engines:
            if eng.part.name == "liquidEngine2-2.v2" and not eng.active:
                eng.active = True
                log.info("Re-enabled returning Athena CSM engine (%s).", eng.part.title)
        time.sleep(1.0)

        ret_crew = [c.name for c in v.crew]
        log.info("Deorbiting '%s' (%d crew: %s | dV %.0f m/s).", v.name, len(ret_crew), ", ".join(ret_crew), craft.stage_dv_ms)

        match craft.change_periapsis(30.0, at="apoapsis"):
            case Ok():
                pass
            case other:
                craft.hand_over(f"Deorbit burn did not complete cleanly: {other}")

        craft.warp_to_altitude(80.0, falling=True)
        craft.lock_sas_retrograde(settle_s=4.0, retract_antennas=True)

        # Separate Service Module (handles KSP post-docking stage renumbering cleanly).
        sm_decs = [p for p in craft.vessel.parts.with_name("Decoupler.2") if p.decoupler and not p.decoupler.decoupled]
        if sm_decs:
            if craft.current_stage > craft.stage_number("sm_sep"):
                craft.stage_to("sm_sep")
            sm_decs = [p for p in craft.vessel.parts.with_name("Decoupler.2") if p.decoupler and not p.decoupler.decoupled]
            for p in sm_decs:
                log.info("Decoupling Service Module directly (%s).", p.title)
                p.decoupler.decouple()
            time.sleep(1.5)

    if mission.step("recovery"):
        craft.reenter_and_land(collect_science=False)
