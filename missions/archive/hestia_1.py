"""Hestia 1 — Launch first modular LKO Space Station (150 km equatorial)."""

from __future__ import annotations

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fsw import Failed, Mission, Ok

with Mission("Hestia 1") as mission:
    craft = mission.craft(stages=["boosters", "core", "core_sep", "upper", "release"])

    if mission.step("launch"):
        mission.countdown(5, "Launching Hestia 1")
        match craft.launch_to_orbit(alt_km=150.0, inc_deg=0.0, stop_at="upper"):
            case Ok():
                pass
            case Failed(reason=msg):
                craft.abort(f"Launch failed: {msg}")

    if mission.step("deploy"):
        craft.stage_to("release")
        mission.log.info("Hestia 1 deployed in 150 km equatorial LKO.")
