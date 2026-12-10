"""Castor 1 — Crewed Mach 1+ hop (Break the Sound Barrier) & safe recovery."""

from __future__ import annotations

from pathlib import Path
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fsw import CREW_REPORT, KEEP, Mission

with Mission("Castor 1") as mission:
    craft = mission.craft(stages=["booster", "les", "decoupler", "drogues", "mains"])

    if mission.step("climb"):
        if not craft.vessel.crew:
            craft.abort("Castor 1 requires at least 1 crewmember onboard.")
        mission.countdown(3, "Launching Castor 1")
        craft.suborbital_hop(min_speed_ms=370.0, pitch_deg=85.0)

    if mission.step("separate"):
        craft.do_science([CREW_REPORT], on_data=KEEP, force=True)
        craft.stage_to("les")
        time.sleep(1.5)
        craft.stage_to("decoupler")

    if mission.step("recovery"):
        craft.reenter_and_land(collect_science=False)
