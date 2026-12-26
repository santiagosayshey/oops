"""Aphrodite 1 Lander — Uncrewed Eve drop-probe deorbit, atmospheric entry, and surface science."""

from __future__ import annotations

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from fsw import Mission, TRANSMIT, phases
from fsw.specs import APHRODITE_1_DEORBIT, APHRODITE_1_LANDER, APHRODITE_1_ORBITER

with Mission("Aphrodite 1 Lander") as mission:
    craft = mission.craft()

    if mission.step("eve_deorbit"):
        phases.deorbit(
            craft,
            "Eve",
            actor=APHRODITE_1_DEORBIT,
            capsule=APHRODITE_1_LANDER,
            forbid=(APHRODITE_1_ORBITER,),
            max_dv_ms=450.0,
        )
        craft.log_status("Post-Eve deorbit trajectory")

    if mission.step("eve_landing"):
        phases.reenter(
            craft,
            "Eve",
            actor=APHRODITE_1_LANDER,
            drop=APHRODITE_1_DEORBIT,
            forbid=(APHRODITE_1_ORBITER,),
            separate_before_warp=True,
        )
        craft.log_status("Eve surface touchdown")
        craft.screenshot("eve_surface")

    if mission.step("surface_science"):
        craft.deploy_payload(deploy_panels=False, deploy_antennas=False, open_bays=True)
        craft.wait_for_comms()
        craft.do_science(on_data=TRANSMIT)
        craft.log_status("Eve surface science transmitted")
        craft.screenshot("eve_surface_science")
