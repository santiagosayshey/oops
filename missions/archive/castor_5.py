"""Castor 5 — TwoCrew + OrbitOneDay + First Crewed High Orbit (1,600 km Ap) & return."""

from __future__ import annotations

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fsw import CREW_REPORT, Failed, KEEP, Mission, Ok, warp_to


def _one_day_done(sc) -> bool:
    for c in sc.contract_manager.active_contracts:
        if "One Day" in c.title:
            for p in c.parameters:
                for ch in p.children:
                    if any(k in ch.title.lower() for k in ("day", "orbiting for", "orbits complete")):
                        return bool(ch.completed)
    return True


with Mission("Castor 5") as mission:
    craft = mission.craft(stages=["boosters", "core", "csm", "les", "sm_sep", "drogues", "mains"])

    if mission.step("launch"):
        if len(craft.vessel.crew) < 2:
            craft.abort("Castor 5 requires at least 2 crewmembers onboard.")
        mission.countdown(5, "Launching Castor 5")
        match craft.launch_to_orbit(alt_km=100.0, inc_deg=0.0, stop_at="csm"):
            case Ok():
                pass
            case Failed(reason=msg):
                craft.abort(f"Launch failed: {msg}")

    if mission.step("high_orbit"):
        craft.stage_to("les")
        craft.change_apoapsis(1600.0, at="periapsis")
        warp_to(mission.ctx, mission.ctx.sc.ut + craft.vessel.orbit.time_to_apoapsis, label="High Space apoapsis")
        craft.do_science([CREW_REPORT], on_data=KEEP, force=True)

        warp_to(mission.ctx, mission.ctx.sc.ut + 22_000.0, label="1-day orbital endurance")
        while not _one_day_done(mission.ctx.sc):
            warp_to(mission.ctx, mission.ctx.sc.ut + 1_800.0, label="finish 1-day contract")

    if mission.step("deorbit"):
        craft.change_periapsis(30.0, at="apoapsis")
        craft.warp_to_altitude(80.0, falling=True)
        craft.lock_sas_retrograde(settle_s=4.0, retract_antennas=True)
        craft.stage_to("sm_sep")

    if mission.step("recovery"):
        craft.reenter_and_land(collect_science=False)
