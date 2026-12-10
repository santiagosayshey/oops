"""Castor 6 — ThreeCrew + First Rendezvous (Pollux 1) + First Orbital EVA + OrbitOneWeek."""

from __future__ import annotations

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fsw import Failed, Mission, Ok, warp_to


def _one_week_done(sc) -> bool:
    for c in sc.contract_manager.active_contracts:
        if "One Week" in c.title:
            for p in c.parameters:
                for ch in p.children:
                    if any(k in ch.title.lower() for k in ("day", "week", "orbiting for", "orbits complete")):
                        return bool(ch.completed)
    return True


with Mission("Castor 6") as mission:
    craft = mission.craft(stages=["boosters", "core", "csm", "les", "sm_sep", "drogues", "mains"])

    if mission.step("launch"):
        if len(craft.vessel.crew) < 3:
            craft.abort("Castor 6 requires at least 3 crewmembers onboard.")
        mission.countdown(5, "Launching Castor 6")
        match craft.launch_to_orbit(alt_km=90.0, inc_deg=0.0, stop_at="csm"):
            case Ok():
                pass
            case Failed(reason=msg):
                craft.abort(f"Launch failed: {msg}")

    if mission.step("rendezvous"):
        craft.stage_to("les")
        match craft.rendezvous("Pollux 1", distance_m=50.0):
            case Ok():
                pass
            case Failed(reason=msg):
                craft.hand_over(f"Rendezvous did not finish cleanly: {msg}")

    if mission.step("eva"):
        mission.wait_for_player(
            "Do orbital EVA (EVA Report + optional EVA Science Experiment), board Mk1-3, then press ENTER."
        )

    if mission.step("endurance"):
        if not _one_week_done(mission.ctx.sc):
            warp_to(mission.ctx, mission.ctx.sc.ut + 152_000.0, label="7-day orbital endurance")
        while not _one_week_done(mission.ctx.sc):
            warp_to(mission.ctx, mission.ctx.sc.ut + 3_600.0, label="finish 1-week contract")

    if mission.step("deorbit"):
        craft.change_periapsis(28.0, at="apoapsis")
        craft.warp_to_altitude(80.0, falling=True)
        craft.lock_sas_retrograde(settle_s=4.0, retract_antennas=True)
        craft.stage_to("sm_sep")

    if mission.step("recovery"):
        craft.reenter_and_land(collect_science=False)
