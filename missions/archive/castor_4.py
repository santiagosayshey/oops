"""Castor 4 — First Crewed Orbit (100 km LKO, Apollo-style CSM) & safe return."""

from __future__ import annotations

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fsw import ALL, COLLECT, Failed, Mission, Ok

with Mission("Castor 4") as mission:
    craft = mission.craft(stages=["boosters", "core", "csm", "les", "sm_sep", "drogues", "mains"])

    if mission.step("launch"):
        if not craft.vessel.crew:
            craft.abort("Castor 4 requires at least 1 crewmember onboard.")
        mission.countdown(5, "Launching Castor 4")
        match craft.launch_to_orbit(alt_km=100.0, inc_deg=0.0, stop_at="csm"):
            case Ok():
                pass
            case Failed(reason=msg):
                craft.abort(f"Launch failed: {msg}")

    if mission.step("orbit"):
        craft.stage_to("les")
        craft.do_science(ALL, on_data=COLLECT, force=False)

    if mission.step("deorbit"):
        craft.change_periapsis(35.0, at="apoapsis")
        craft.warp_to_altitude(80.0, falling=True)
        craft.lock_sas_retrograde(settle_s=4.0, retract_antennas=True)
        craft.stage_to("sm_sep")

    if mission.step("recovery"):
        craft.reenter_and_land(collect_science=False)
