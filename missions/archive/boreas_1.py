#!/usr/bin/env python3
"""Boreas 1 — Uncrewed Minmus High/Low Space Flyby & Science Return."""

from __future__ import annotations

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fsw import ALL, COLLECT, BurnedOut, Failed, Mission, Ok

with Mission("Boreas 1") as mission:
    craft = mission.craft(stages=["boosters", "core", "transfer", "fairing", "capsule", "chute"])
    craft.set_vessel_type("probe")

    if mission.step("launch"):
        mission.countdown(5)
        match craft.launch_to_orbit(alt_km=100.0, inc_deg=0.0, stop_at="transfer"):
            case Ok():
                pass
            case Failed(reason=msg):
                craft.abort(f"Launch failed: {msg}")
        # Grab untouched Kerbin Space Low Magnetometer data before leaving LKO.
        craft.do_science(["magnetometer"], on_data=COLLECT)

    if mission.step("transfer"):
        match craft.transfer_to("Minmus", pe_km=15.0, autostage_stop="transfer"):
            case Ok():
                pass
            case BurnedOut(remaining_dv=rem):
                craft.hand_over(f"Ran out of fuel on Minmus transfer ({rem:.1f} m/s remaining).")
            case Failed(reason=msg):
                craft.hand_over(f"Minmus transfer missed encounter: {msg}")

    if mission.step("flyby"):
        # Minmus Space High (> 30 km): fires 1 copy per experiment type (saves 2nd Goo/SC-9001R for Space Low).
        craft.do_science(ALL, on_data=COLLECT)

        # Warp smoothly into Minmus Space Low (< 30 km) and harvest the second set.
        craft.warp_to_altitude(25.0, falling=True)
        craft.do_science(ALL, on_data=COLLECT)

        # Ride the flyby cleanly back out into Kerbin SOI.
        craft.warp_to_soi("Kerbin")

    if mission.step("return"):
        # Grab untouched Kerbin Space High Magnetometer data on the way home.
        craft.do_science(["magnetometer"], on_data=COLLECT)
        cur_pe_km = craft.vessel.orbit.periapsis_altitude / 1000.0
        if cur_pe_km < 28.0 or cur_pe_km > 44.0:
            match craft.change_periapsis(36.0, at="x_from_now", autostage_stop="transfer"):
                case Ok():
                    pass
                case BurnedOut(remaining_dv=rem):
                    craft.hand_over(f"Ran out of fuel setting Kerbin reentry Pe ({rem:.1f} m/s remaining).")
        craft.warp_to_altitude(150.0, falling=True)

    if mission.step("reentry"):
        craft.reenter_and_land(pe_km=36.0, collect_science=True, decouple=True)
