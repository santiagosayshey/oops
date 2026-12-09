#!/usr/bin/env python3
"""Selene 5 — Mun Lowlands Sample Return & Explore The Mun (Probe) Completion."""

from __future__ import annotations

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fsw import ALL, COLLECT, TRANSMIT, BurnedOut, Failed, Mission, Ok, Tipped

with Mission("Selene 5") as mission:
    craft = mission.craft(stages=["boosters", "core", "transfer", "fairing", "lander", "capsule", "chute"])
    # Ensure KSP doesn't auto-tag the vessel as Relay due to the HG-5 antenna.
    craft.set_vessel_type("probe")

    if mission.step("launch"):
        mission.countdown(5)
        match craft.launch_to_orbit(alt_km=100.0, inc_deg=0.0, stop_at="transfer"):
            case Ok():
                pass
            case Failed(reason=msg):
                craft.abort(f"Launch failed: {msg}")

    if mission.step("transfer"):
        match craft.transfer_to("Mun", pe_km=30.0, autostage_stop="lander"):
            case Ok():
                pass
            case BurnedOut(remaining_dv=rem):
                craft.hand_over(f"Ran out of fuel on Mun transfer ({rem:.1f} m/s remaining).")

    if mission.step("capture"):
        if craft.vessel.orbit.eccentricity >= 0.15:
            match craft.circularize(at="periapsis", autostage_stop="lander"):
                case Ok():
                    pass
                case BurnedOut(remaining_dv=rem):
                    craft.hand_over(f"Ran out of fuel during Mun capture ({rem:.1f} m/s remaining).")
        # Reusable temp scan in Mun orbit (auto-clears Mun orbital science contract if accepted).
        craft.do_science(["temperature"], on_data=TRANSMIT, force=True)

    if mission.step("land"):
        craft.stage_to("lander")
        craft.set_vessel_type("probe")
        match craft.land(exclude_biomes=("northwest crater", "midlands"), touchdown_speed=0.5):
            case Ok():
                pass
            case Tipped(pitch_deg=p):
                craft.abort(f"Lander tipped on touchdown (pitch {p:.1f} deg).")
            case Failed(reason=msg):
                craft.hand_over(f"Landing did not finish cleanly: {msg}")

    if mission.step("science"):
        # Record every available surface experiment and collect into the Return Unit (do not transmit).
        craft.do_science(ALL, on_data=COLLECT)

    if mission.step("ascent"):
        if craft.body_name == "Mun" and craft.vessel.situation.name == "landed":
            match craft.liftoff_to_orbit(alt_km=25.0, heading_deg=90.0):
                case Ok():
                    pass
                case Tipped(pitch_deg=p):
                    craft.abort(f"Refused Mun liftoff: lander tilted ({p:.1f} deg).")
                case BurnedOut(remaining_dv=rem):
                    craft.hand_over(f"Ran out of fuel during Mun ascent ({rem:.1f} m/s remaining).")
                case Failed(reason=msg):
                    craft.hand_over(f"Mun ascent did not reach safe orbit: {msg}")

    if mission.step("return"):
        craft.set_vessel_type("probe")
        match craft.return_to_kerbin(pe_km=38.0, interface_alt_km=150.0):
            case Ok():
                pass
            case BurnedOut(remaining_dv=rem):
                craft.hand_over(f"Ran out of fuel on Trans-Kerbin Injection ({rem:.1f} m/s remaining).")

    if mission.step("reentry"):
        craft.set_vessel_type("probe")
        craft.reenter_and_land(pe_km=38.0, collect_science=True, decouple=True)
