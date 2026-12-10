"""Hestia Expedition 2 — SSThreeMonths relief launch, on-orbit handover, and Expedition 1 return."""

from __future__ import annotations

from pathlib import Path
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fsw import Failed, KEEP, Mission, Ok
from fsw.log import get_logger

log = get_logger("hestia_exp_2")


def _has_active_contract(sc, title_substr: str) -> bool:
    return any(title_substr.lower() in c.title.lower() for c in sc.contract_manager.active_contracts)


def _find_returning_pod_and_port(ctx):
    """Locate the single crewed Mk1-3 capsule on Hestia 1 and its directly attached docked port."""
    docked = ctx.sc.DockingPortState.docked
    pods = [p for p in ctx.vessel.parts.with_name("mk1-3pod") if len(p.crew) > 0]
    if len(pods) != 1:
        return None, None, len(pods)
    pod = pods[0]
    neighbors = [p for p in [pod.parent, *list(pod.children)] if p is not None]
    ports = [p.docking_port for p in neighbors if p.docking_port is not None and p.docking_port.state == docked]
    return pod, (ports[0] if ports else None), 1


def _switch_to_returning_csm(sc) -> bool:
    """Focus the newly undocked crewed Mk1-3 capsule (leaving Hestia 1 in orbit)."""
    if (
        "hestia 1" not in sc.active_vessel.name.lower()
        and sc.active_vessel.parts.with_name("mk1-3pod")
        and len(sc.active_vessel.crew) > 0
    ):
        return True
    for v in sc.vessels:
        try:
            if v == sc.active_vessel or "hestia 1" in v.name.lower():
                continue
            if v.parts.with_name("mk1-3pod") and len(v.crew) > 0:
                sc.active_vessel = v
                time.sleep(1.5)
                log.info("Switched active vessel to returning CSM '%s' (%d crew).", v.name, len(v.crew))
                return True
        except Exception:
            continue
    return False


with Mission("Hestia Expedition 2") as mission:
    # Same 6-stage layout as Hestia Crew 1 (LES in Stage 3 with Poodle + Decoupler.2).
    craft = mission.craft(stages=["boosters", "core", "csm", "sm_sep", "drogues", "mains"])

    if mission.step("launch"):
        if len(craft.vessel.crew) < 2:
            craft.abort("Hestia Expedition 2 requires at least 2 crewmembers onboard (SSThreeMonths).")
        if not _has_active_contract(mission.ctx.sc, "Live for 90 Days in Space"):
            craft.abort("Accept 'Live for 90 Days in Space' in Mission Control before launching.")
        match craft.launch_to_orbit(alt_km=150.0, inc_deg=0.0, stop_at="csm", rendezvous_target="Hestia 1"):
            case Ok():
                pass
            case Failed(reason=msg):
                craft.abort(f"Launch failed: {msg}")

    if mission.step("rendezvous"):
        results = craft.do_science(on_data=KEEP)
        kept = [r for r in results if r.status == "recorded"]
        if kept:
            log.info("Recorded %d LKO experiment(s) for PMA-4 'Nature' lab.", len(kept))
        match craft.rendezvous("Hestia 1", distance_m=100.0):
            case Ok():
                pass
            case Failed(reason=msg):
                craft.hand_over(f"Rendezvous did not finish cleanly: {msg}")

    if mission.step("dock"):
        match craft.dock_with("Hestia 1", speed_limit=0.5):
            case Ok():
                time.sleep(3.0)
            case Failed(reason=msg):
                craft.hand_over(f"Docking did not complete: {msg}")

        # Safe all docked CSM Poodle engines during handover.
        for eng in craft.vessel.parts.engines:
            if eng.part.name == "liquidEngine2-2.v2" and eng.active:
                eng.active = False
                log.info("Safed docked CSM engine (%s) for station handover.", eng.part.title)

    if mission.step("handover"):
        mission.wait_for_player(
            "Expedition 2 docked to Hestia 1! Confirm the 90-day timer started ticking. "
            "Move Expedition 2's relief crew into Hestia 1 modules (e.g. PMA-4 lab), and seat ONLY "
            "the returning Expedition 1 crew inside their parked Mk1-3 capsule, then press ENTER to undock and bring them home."
        )

    if mission.step("undock_exp1"):
        while True:
            pod, port, count = _find_returning_pod_and_port(mission.ctx)
            if count == 1 and port is not None:
                crew_names = [c.name for c in pod.crew]
                log.info("Returning capsule confirmed (%s) via %s.", ", ".join(crew_names), port.part.title)
                break
            mission.wait_for_player(
                f"Expected exactly 1 crewed Mk1-3 capsule ready to undock (found {count}). "
                "Move Expedition 2 crew into Hestia 1 modules and seat Expedition 1 crew in their Mk1-3, then press ENTER."
            )

        log.info("Undocking Expedition 1 return capsule from Hestia 1.")
        port.undock()
        time.sleep(10.0)

        if not _switch_to_returning_csm(mission.ctx.sc):
            craft.hand_over("Could not auto-focus returning Expedition 1 CSM — switch to it manually.")

        pods = craft.vessel.parts.with_name("mk1-3pod")
        if pods:
            craft.vessel.parts.controlling = pods[0]
        for eng in craft.vessel.parts.engines:
            if eng.part.name == "liquidEngine2-2.v2":
                eng.active = True
                log.info("Re-enabled returning CSM engine (%s).", eng.part.title)
        time.sleep(1.5)

    if mission.step("deorbit"):
        craft.change_periapsis(28.0, at="apoapsis")
        craft.warp_to_altitude(80.0, falling=True)
        craft.lock_sas_retrograde(settle_s=4.0, retract_antennas=True)
        craft.stage_to("sm_sep")

    if mission.step("recovery"):
        craft.reenter_and_land(collect_science=False)
