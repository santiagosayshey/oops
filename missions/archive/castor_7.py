"""Castor 7 — First Docking (MechJeb Docking Autopilot with Pollux 1) + OrbitTwoWeeks."""

from __future__ import annotations

from pathlib import Path
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fsw import Failed, Mission, Ok, warp_to


def _two_weeks_done(sc) -> bool:
    for c in sc.contract_manager.active_contracts:
        if "Two Weeks" in c.title:
            for p in c.parameters:
                for ch in p.children:
                    if any(k in ch.title.lower() for k in ("day", "week", "orbiting for", "14 days complete")):
                        return bool(ch.completed)
    return True


with Mission("Castor 7") as mission:
    craft = mission.craft(stages=["boosters", "core", "csm", "les", "sm_sep", "drogues", "mains"])

    if mission.step("launch"):
        if len(craft.vessel.crew) < 2:
            craft.abort("Castor 7 requires at least 2 crewmembers onboard (Orbit for Two Weeks).")
        mission.countdown(3, "Arming timed launch for Castor 7")
        match craft.launch_to_orbit(alt_km=100.0, inc_deg=0.0, stop_at="csm", rendezvous_target="Pollux 1"):
            case Ok():
                pass
            case Failed(reason=msg):
                craft.abort(f"Launch failed: {msg}")

    if mission.step("rendezvous"):
        craft.stage_to("les")
        match craft.rendezvous("Pollux 1", distance_m=40.0):
            case Ok():
                pass
            case Failed(reason=msg):
                craft.hand_over(f"Rendezvous did not finish cleanly: {msg}")

    if mission.step("dock"):
        match craft.dock_with("Pollux 1", speed_limit=0.5):
            case Ok():
                time.sleep(5.0)
                craft.undock(settle_s=10.0)
            case Failed(reason=msg):
                craft.hand_over(f"Docking did not complete: {msg}")

    if mission.step("endurance"):
        if not _two_weeks_done(mission.ctx.sc):
            warp_to(mission.ctx, mission.ctx.sc.ut + 304_000.0, label="14-day orbital endurance")
        while not _two_weeks_done(mission.ctx.sc):
            warp_to(mission.ctx, mission.ctx.sc.ut + 3_600.0, label="finish 2-week contract")

    if mission.step("deorbit"):
        craft.change_periapsis(28.0, at="apoapsis")
        craft.warp_to_altitude(80.0, falling=True)
        craft.lock_sas_retrograde(settle_s=4.0, retract_antennas=True)
        craft.stage_to("sm_sep")

    if mission.step("recovery"):
        craft.reenter_and_land(collect_science=False)
