"""Castor 3 — Cross the Karman Line (>70 km suborbital) & First Kerbal in Space."""

from __future__ import annotations

from pathlib import Path
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fsw import CREW_REPORT, KEEP, Mission

with Mission("Castor 3") as mission:
    craft = mission.craft(stages=["booster", "sep", "drogues", "mains"])

    if mission.step("ascent"):
        if not craft.vessel.crew:
            craft.abort("Castor 3 requires at least 1 crewmember onboard.")
        mission.countdown(3, "Launching Castor 3")
        craft.suborbital_hop(min_ap_km=95.0, pitch_deg=80.0)
        craft.stage_to("sep")

    if mission.step("space"):
        while craft.vessel.flight().mean_altitude < 72_000.0:
            if craft.vessel.flight(craft.vessel.orbit.body.reference_frame).vertical_speed < -10.0:
                break
            time.sleep(0.5)
        craft.do_science([CREW_REPORT], on_data=KEEP, force=True)
        craft.lock_sas_retrograde(settle_s=3.0, retract_antennas=False)

    if mission.step("recovery"):
        craft.reenter_and_land(collect_science=False)
