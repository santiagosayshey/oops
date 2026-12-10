"""Pollux 1 — Uncrewed Agena-style orbital tug & docking target (120 km equatorial LKO)."""

from __future__ import annotations

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fsw import Failed, Mission, Ok

with Mission("Pollux 1") as mission:
    craft = mission.craft(stages=["boosters", "core", "fairing", "tug"])

    if mission.step("launch"):
        mission.countdown(5, "Launching Pollux 1")
        match craft.launch_to_orbit(alt_km=120.0, inc_deg=0.0, stop_at="tug"):
            case Ok():
                pass
            case Failed(reason=msg):
                craft.abort(f"Launch failed: {msg}")

    if mission.step("park"):
        craft.stage_to("tug")
        mission.log.info("Pollux 1 parked in 120 km equatorial LKO (dV=%.0f m/s).", craft.stage_dv_ms)
