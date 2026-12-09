#!/usr/bin/env python3
"""Boreas 2 — 3-in-1 Minmus Impactor (2A) + Polar SCANsat Relay (2B) + Sample Return Lander (2C)."""

from __future__ import annotations

import math
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fsw import ALL, COLLECT, TRANSMIT, BurnedOut, Failed, Mission, Ok, Tipped
from fsw.log import get_logger

log = get_logger("boreas_2")


def _lander_dv_ms(vessel) -> float:
    """Estimate remaining vacuum dV (m/s) on the single-stage lander."""
    isp = vessel.specific_impulse
    m_wet = vessel.mass
    m_dry = vessel.dry_mass
    if isp <= 1.0 or m_dry <= 0.0 or m_wet <= m_dry:
        return 0.0
    return isp * 9.80665 * math.log(m_wet / m_dry)

with Mission("Boreas 2") as mission:
    # Matches Boreas 2.craft staging 9 -> 0 (autostage stops at Stage 7 'transfer', never touching 2B/2A/2C).
    craft = mission.craft(
        stages=[
            "boosters",
            "core",
            "transfer",
            "fairing",
            "relay_sep",
            "impactor_sep",
            "impactor_burn",
            "lander",
            "capsule",
            "chute",
        ]
    )
    craft.set_vessel_type("probe")

    if mission.step("launch"):
        mission.countdown(5)
        match craft.launch_to_orbit(alt_km=100.0, inc_deg=0.0, stop_at="transfer"):
            case Ok():
                pass
            case Failed(reason=msg):
                craft.abort(f"Launch failed: {msg}")

    if mission.step("transfer"):
        # Target 240 km Minmus Pe: optimal simultaneous altitude for SAR-X (70-500 km), R-3B & MS-1 (<=250 km).
        match craft.transfer_to("Minmus", pe_km=240.0, autostage_stop="transfer"):
            case Ok():
                pass
            case BurnedOut(remaining_dv=rem):
                craft.hand_over(f"Ran out of fuel on Minmus transfer ({rem:.1f} m/s remaining).")
            case Failed(reason=msg):
                craft.hand_over(f"Minmus transfer missed encounter: {msg}")

    if mission.step("polar_orbit"):
        if craft.vessel.orbit.eccentricity >= 0.15:
            match craft.circularize(at="periapsis", autostage_stop="transfer"):
                case Ok():
                    pass
                case BurnedOut(remaining_dv=rem):
                    craft.hand_over(f"Ran out of fuel during Minmus capture ({rem:.1f} m/s remaining).")
        # At 240 km around Minmus, v ~ 102 m/s -> 85 deg polar plane change costs only ~138 m/s!
        inc_deg = craft.vessel.orbit.inclination * (180.0 / 3.141592653589793)
        if inc_deg < 80.0:
            match craft.change_inclination(85.0, at="eq_ascending", autostage_stop="transfer"):
                case Ok():
                    pass
                case BurnedOut(remaining_dv=rem):
                    craft.hand_over(f"Ran out of fuel during Minmus polar plane change ({rem:.1f} m/s remaining).")

    if mission.step("deploy_mapper"):
        craft.deploy_payload()
        craft.start_scansat()
        # Reusable orbital temp scan (clears 'Science data from space around Minmus' if accepted).
        craft.do_science(["temperature"], on_data=TRANSMIT, force=True)
        mission.wait_for_player(
            "Boreas 2B SCANsat polar relay active at 240 km @ 85 deg! "
            "1) Right-click decouple Boreas 2A impactor, switch to 2A, burn retrograde with Mite -> Impact Minmus. "
            "2) Optionally warp SCANsat mapping, then switch back to Boreas 2C lander, decouple from 2B, and press ENTER."
        )

    if mission.step("land"):
        craft.set_vessel_type("probe")
        # Minmus Flats are dead-flat 0.0 deg; drop to 40 km orbit first for crisp deorbit if still at 240 km.
        if craft.vessel.orbit.periapsis_altitude > 60_000.0:
            match craft.change_periapsis(30.0, at="x_from_now"):
                case Ok():
                    pass
                case BurnedOut(remaining_dv=rem):
                    craft.hand_over(f"Ran out of fuel lowering Minmus Pe ({rem:.1f} m/s remaining).")
            match craft.circularize(at="periapsis"):
                case Ok():
                    pass
                case BurnedOut(remaining_dv=rem):
                    craft.hand_over(f"Ran out of fuel circularizing low Minmus orbit ({rem:.1f} m/s remaining).")

        match craft.land(biome="Flats", daylight="prefer", touchdown_speed=0.5):
            case Ok():
                pass
            case Tipped(pitch_deg=p):
                craft.abort(f"Lander tipped on touchdown (pitch {p:.1f} deg).")
            case Failed(reason=msg):
                craft.hand_over(f"Landing did not finish cleanly: {msg}")

    if mission.step("science"):
        # Reusable temp transmit clears 'Soft Landing on Minmus (uncrewed)',
        # then record surface experiments (one_per_type=True saves Goo #2 for hop_2!).
        craft.do_science(["temperature"], on_data=TRANSMIT, force=True)
        craft.do_science(ALL, on_data=COLLECT)

    for step_name, target_biome in (("hop_2", "Lowlands"), ("hop_3", "Midlands")):
        if mission.step(step_name):
            if craft.body_name == "Minmus" and craft.vessel.situation.name == "landed":
                match craft.liftoff_to_orbit(alt_km=20.0, heading_deg=90.0):
                    case Ok():
                        pass
                    case Tipped(pitch_deg=p):
                        craft.abort(f"Refused Minmus liftoff before {step_name}: lander tilted ({p:.1f} deg).")
                    case BurnedOut(remaining_dv=rem):
                        craft.hand_over(f"Ran out of fuel during {step_name} ascent ({rem:.1f} m/s remaining).")
                    case Failed(reason=msg):
                        craft.hand_over(f"{step_name} ascent did not reach safe orbit: {msg}")

            rem_dv = _lander_dv_ms(craft.vessel)
            if rem_dv < 900.0:
                log.warning(
                    "Skipping %s (%s): remaining dV %.0f m/s < 900 m/s safety reserve for Kerbin return.",
                    step_name,
                    target_biome,
                    rem_dv,
                )
            else:
                log.info("Starting %s -> Minmus '%s' (remaining dV %.0f m/s).", step_name, target_biome, rem_dv)
                match craft.land(biome=target_biome, daylight="prefer", touchdown_speed=0.5):
                    case Ok():
                        pass
                    case Tipped(pitch_deg=p):
                        craft.abort(f"Lander tipped on {step_name} touchdown (pitch {p:.1f} deg).")
                    case Failed(reason=msg):
                        craft.hand_over(f"{step_name} landing did not finish cleanly: {msg}")
                craft.do_science(ALL, on_data=COLLECT)

    if mission.step("ascent"):
        if craft.body_name == "Minmus" and craft.vessel.situation.name == "landed":
            match craft.liftoff_to_orbit(alt_km=20.0, heading_deg=90.0):
                case Ok():
                    pass
                case Tipped(pitch_deg=p):
                    craft.abort(f"Refused Minmus liftoff: lander tilted ({p:.1f} deg).")
                case BurnedOut(remaining_dv=rem):
                    craft.hand_over(f"Ran out of fuel during Minmus ascent ({rem:.1f} m/s remaining).")
                case Failed(reason=msg):
                    craft.hand_over(f"Minmus ascent did not reach safe orbit: {msg}")

    if mission.step("return"):
        craft.set_vessel_type("probe")
        match craft.return_to_kerbin(pe_km=36.0, interface_alt_km=150.0):
            case Ok():
                pass
            case BurnedOut(remaining_dv=rem):
                craft.hand_over(f"Ran out of fuel on Trans-Kerbin Injection ({rem:.1f} m/s remaining).")
        # Grab untouched Kerbin Space High Magnetometer if aboard before reentry.
        craft.do_science(["magnetometer"], on_data=COLLECT)

    if mission.step("reentry"):
        craft.set_vessel_type("probe")
        craft.reenter_and_land(pe_km=36.0, collect_science=True, decouple=True)
