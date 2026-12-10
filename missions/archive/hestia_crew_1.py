"""Hestia Crew 1 — First Crew on Hestia 1 (SSFirstCrew) + 14-day stay (OrbitTwoWeeks)."""

from __future__ import annotations

from pathlib import Path
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fsw import Failed, Mission, Ok, warp_to
from fsw.log import get_logger

log = get_logger("hestia_crew_1")


def _has_active_contract(sc, title_substr: str) -> bool:
    return any(title_substr.lower() in c.title.lower() for c in sc.contract_manager.active_contracts)


def _two_weeks_done(sc) -> bool:
    for c in sc.contract_manager.active_contracts:
        if "two weeks" in c.title.lower():
            for p in c.parameters:
                for ch in p.children:
                    if any(k in ch.title.lower() for k in ("day", "week", "orbiting for", "14 days complete")):
                        return bool(ch.completed)
    return True


def _switch_to_csm(sc) -> bool:
    """Ensure active_vessel is the undocked Mk1-3 CSM rather than Hestia 1."""
    if sc.active_vessel.parts.with_name("mk1-3pod") and "hestia 1" not in sc.active_vessel.name.lower():
        return True
    for v in sc.vessels:
        try:
            if v == sc.active_vessel:
                continue
            if v.parts.with_name("mk1-3pod") and "hestia 1" not in v.name.lower():
                sc.active_vessel = v
                time.sleep(1.5)
                log.info("Switched active vessel to %s.", v.name)
                return True
        except Exception:
            continue
    return False


with Mission("Hestia Crew 1") as mission:
    # VAB staging: LaunchEscapeSystem moved into Stage 3 (csm) with Poodle + Decoupler.2; empty LES stage deleted.
    craft = mission.craft(stages=["boosters", "core", "csm", "sm_sep", "drogues", "mains"])

    if mission.step("launch"):
        if len(craft.vessel.crew) < 2:
            craft.abort("Hestia Crew 1 requires at least 2 crewmembers onboard (SSFirstCrew + OrbitTwoWeeks).")
        if not _has_active_contract(mission.ctx.sc, "First Crew on your Space Station"):
            craft.abort("Accept 'First Crew on your Space Station' in Mission Control before launching.")
        match craft.launch_to_orbit(alt_km=150.0, inc_deg=0.0, stop_at="csm", rendezvous_target="Hestia 1"):
            case Ok():
                pass
            case Failed(reason=msg):
                craft.abort(f"Launch failed: {msg}")

    if mission.step("rendezvous"):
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

    if mission.step("station_ops"):
        mission.wait_for_player(
            "Docked with Hestia 1. Confirm 'First Crew on your Space Station' completed, "
            "explore via FreeIVA / run the PMA-4 lab, then press ENTER to start the 14-day stay."
        )

    if mission.step("endurance"):
        if not _two_weeks_done(mission.ctx.sc):
            warp_to(mission.ctx, mission.ctx.sc.ut + 304_000.0, label="14-day Hestia 1 stay")
        ticks = 0
        while not _two_weeks_done(mission.ctx.sc) and ticks < 48:
            warp_to(mission.ctx, mission.ctx.sc.ut + 3_600.0, label="finish 2-week contract")
            ticks += 1
        if not _two_weeks_done(mission.ctx.sc):
            craft.hand_over("Orbit for Two Weeks timer did not complete after 14d+48h — check contract window.")

    if mission.step("undock"):
        while True:
            pods = craft.vessel.parts.with_name("mk1-3pod")
            if not pods:
                craft.hand_over("Mk1-3 pod not found on active vessel — switch to Hestia 1 / CSM.")
                continue
            pod_crew = len(pods[0].crew)
            if pod_crew >= 2:
                break
            mission.wait_for_player(
                f"Only {pod_crew} crew seated in Mk1-3 pod (need >= 2 for Orbit for Two Weeks return). "
                "Transfer crew back to Mk1-3 and press ENTER."
            )

        pods = craft.vessel.parts.with_name("mk1-3pod")
        craft.vessel.parts.controlling = pods[0]
        for eng in craft.vessel.parts.engines:
            if eng.part.name == "liquidEngine2-2.v2":
                eng.active = True
        time.sleep(1.0)

        match craft.undock(settle_s=10.0):
            case Ok():
                pass
            case Failed(reason=msg):
                craft.hand_over(f"Undock failed: {msg}")

        if not _switch_to_csm(mission.ctx.sc):
            craft.hand_over("Could not auto-focus Mk1-3 CSM after undocking — switch vessels manually.")

    if mission.step("deorbit"):
        craft.change_periapsis(28.0, at="apoapsis")
        craft.warp_to_altitude(80.0, falling=True)
        craft.lock_sas_retrograde(settle_s=4.0, retract_antennas=True)
        craft.stage_to("sm_sep")

    if mission.step("recovery"):
        craft.reenter_and_land(collect_science=False)
