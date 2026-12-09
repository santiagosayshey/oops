#!/usr/bin/env python3
"""Boreas 3 — Pure Probe Minmus Gravioli Polar Sweeper & Multi-Biome Spider Sample Hopper."""

from __future__ import annotations

import math
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fsw import (
    ALL,
    COLLECT,
    GRAVIOLI,
    TRANSMIT,
    BurnedOut,
    Failed,
    Mission,
    Ok,
    Tipped,
)
from fsw.log import get_logger

log = get_logger("boreas_3")


HOPS: tuple[tuple[str, str, float], ...] = (
    ("hop_1", "Great Flats", 0.0),
    ("hop_2", "Greater Flats", 850.0),
    ("hop_3", "Highlands", 850.0),
    ("hop_4", "Flats", 850.0),
    ("hop_5", "Poles", 950.0),
)


with Mission("Boreas 3") as mission:
    # Matches Boreas 3 VAB staging 6 -> 0:
    #   6 boosters : Mainsail + 2x Thumper + Launch Clamps
    #   5 core     : 2x TT-38K radial decouplers
    #   4 transfer : TD-25 Decoupler + RE-L10 Poodle
    #   3 fairing  : AE-FF2 (2.5m) Fairing (auto-jettisoned at 55 km)
    #   2 lander   : TD-12 Decoupler + LV-909 Terrier
    #   1 capsule  : TD-12 Decoupler (below Heat Shield)
    #   0 chute    : Mk16 Parachute
    craft = mission.craft(
        stages=[
            "boosters",
            "core",
            "transfer",
            "fairing",
            "lander",
            "capsule",
            "chute",
        ]
    )

    if mission.step("launch"):
        mission.countdown(5)
        match craft.launch_to_orbit(alt_km=100.0, inc_deg=0.0, stop_at="transfer"):
            case Ok():
                pass
            case Failed(reason=msg):
                craft.abort(f"Launch failed: {msg}")
        # Opportunistic Kerbin Low Space Gravioli scan before leaving LKO.
        craft.do_science([GRAVIOLI], on_data=COLLECT, force=False)

    if mission.step("transfer"):
        # Target 45 km Minmus Pe (cleanly inside High Space > 30 km for polar Gravioli sweep).
        match craft.transfer_to("Minmus", pe_km=45.0, autostage_stop="lander"):
            case Ok():
                pass
            case BurnedOut(remaining_dv=rem):
                craft.hand_over(f"Ran out of fuel on Minmus transfer ({rem:.1f} m/s remaining).")
            case Failed(reason=msg):
                craft.hand_over(f"Minmus transfer missed encounter: {msg}")

    if mission.step("polar_orbit"):
        if craft.vessel.orbit.eccentricity >= 0.15:
            match craft.circularize(at="periapsis", autostage_stop="lander"):
                case Ok():
                    pass
                case BurnedOut(remaining_dv=rem):
                    craft.hand_over(f"Ran out of fuel during Minmus capture ({rem:.1f} m/s remaining).")
        inc_deg = craft.vessel.orbit.inclination * (180.0 / math.pi)
        if inc_deg < 80.0:
            match craft.change_inclination(85.0, at="eq_ascending", autostage_stop="lander"):
                case Ok():
                    pass
                case BurnedOut(remaining_dv=rem):
                    craft.hand_over(f"Ran out of fuel during Minmus polar plane change ({rem:.1f} m/s remaining).")
        craft.deploy_payload()
        # Transmit one reusable Temperature Scan to clear 'Science data from space around Minmus' if accepted.
        craft.do_science(["temperature"], on_data=TRANSMIT, force=True)

    if mission.step("high_sweep"):
        # Sweep Minmus High Space (> 30 km) Gravioli across biomes into Experiment Return Unit.
        craft.sweep_orbital_science(
            experiments=[GRAVIOLI],
            on_data=COLLECT,
            min_science=1.0,
            target_count=7,
            max_orbits=3.0,
            warp_factor=3,
        )

    if mission.step("low_sweep"):
        # Drop from 45 km -> 18 km circular polar orbit (Minmus Low Space < 30 km, well clear of 5.7 km peaks).
        if craft.vessel.orbit.periapsis_altitude > 24_000.0:
            match craft.change_periapsis(18.0, at="x_from_now", autostage_stop="lander"):
                case Ok():
                    pass
                case BurnedOut(remaining_dv=rem):
                    craft.hand_over(f"Ran out of fuel lowering Minmus Pe to 18 km ({rem:.1f} m/s remaining).")
        if craft.vessel.orbit.apoapsis_altitude > 24_000.0:
            match craft.circularize(at="periapsis", autostage_stop="lander"):
                case Ok():
                    pass
                case BurnedOut(remaining_dv=rem):
                    craft.hand_over(f"Ran out of fuel circularizing 18 km Minmus orbit ({rem:.1f} m/s remaining).")

        craft.sweep_orbital_science(
            experiments=[GRAVIOLI],
            on_data=COLLECT,
            min_science=1.0,
            target_count=7,
            max_orbits=3.5,
            warp_factor=2,
        )

    for step_name, target_biome, min_reserve_dv in HOPS:
        if mission.step(step_name):
            # Ensure transfer stage is jettisoned before touching down on the spider lander.
            if craft.current_stage > craft.stage_number("lander"):
                craft.stage_to("lander")

            if craft.body_name == "Minmus" and craft.vessel.situation.name == "landed":
                # Climb to 30 km (not 18 km) so every Minmus deorbit drops steeply clear of 4-5 km basin rims.
                match craft.liftoff_to_orbit(alt_km=30.0, heading_deg=90.0):
                    case Ok():
                        pass
                    case Tipped(pitch_deg=p):
                        craft.abort(f"Refused Minmus liftoff before {step_name}: lander tilted ({p:.1f} deg).")
                    case BurnedOut(remaining_dv=rem):
                        craft.hand_over(f"Ran out of fuel during {step_name} ascent ({rem:.1f} m/s remaining).")
                    case Failed(reason=msg):
                        craft.hand_over(f"{step_name} ascent did not reach safe orbit: {msg}")
            elif craft.body_name == "Minmus" and craft.vessel.orbit.periapsis_altitude < 25_000.0:
                # Raise from 18 km low_sweep orbit up to 30 km before hop_1 for steeper ridge clearance (~15 m/s).
                match craft.change_apoapsis(30.0, at="x_from_now"):
                    case Ok():
                        pass
                    case BurnedOut(remaining_dv=rem):
                        craft.hand_over(f"Ran out of fuel raising Minmus Ap to 30 km ({rem:.1f} m/s remaining).")
                match craft.circularize(at="apoapsis"):
                    case Ok():
                        pass
                    case BurnedOut(remaining_dv=rem):
                        craft.hand_over(f"Ran out of fuel circularizing 30 km Minmus orbit ({rem:.1f} m/s remaining).")

            # Exact propellant-only / KER delta-v (never counts Heat Shield Ablator as fuel!).
            rem_dv = craft.stage_dv_ms
            if min_reserve_dv > 0.0 and rem_dv < min_reserve_dv:
                log.warning(
                    "Skipping %s (%s): real remaining dV %.0f m/s < %.0f m/s safety reserve for Kerbin return.",
                    step_name,
                    target_biome,
                    rem_dv,
                    min_reserve_dv,
                )
                continue

            log.info("Starting %s -> Minmus '%s' (real remaining dV %.0f m/s).", step_name, target_biome, rem_dv)
            match craft.land(biome=target_biome, daylight="prefer", touchdown_speed=0.5):
                case Ok():
                    pass
                case Tipped(pitch_deg=p):
                    craft.abort(f"Lander tipped on {step_name} touchdown (pitch {p:.1f} deg).")
                case Failed(reason=msg):
                    craft.hand_over(f"{step_name} landing did not finish cleanly: {msg}")

            # One fresh SC-9001 + one fresh Goo + all reusable sensors -> swept into Experiment Return Unit.
            craft.do_science(ALL, on_data=COLLECT)

    if mission.step("ascent"):
        if craft.body_name == "Minmus" and craft.vessel.situation.name == "landed":
            match craft.liftoff_to_orbit(alt_km=25.0, heading_deg=90.0):
                case Ok():
                    pass
                case Tipped(pitch_deg=p):
                    craft.abort(f"Refused final Minmus liftoff: lander tilted ({p:.1f} deg).")
                case BurnedOut(remaining_dv=rem):
                    craft.hand_over(f"Ran out of fuel during final Minmus ascent ({rem:.1f} m/s remaining).")
                case Failed(reason=msg):
                    craft.hand_over(f"Final Minmus ascent did not reach safe orbit: {msg}")

    if mission.step("return"):
        log.info("Starting Kerbin return (real remaining dV %.0f m/s).", craft.stage_dv_ms)
        match craft.return_to_kerbin(pe_km=36.0, interface_alt_km=150.0):
            case Ok():
                pass
            case BurnedOut(remaining_dv=rem):
                craft.hand_over(f"Ran out of fuel on Trans-Kerbin Injection ({rem:.1f} m/s remaining).")
        # Opportunistic Kerbin Low Space Gravioli scan right before atmospheric interface.
        craft.do_science([GRAVIOLI], on_data=COLLECT, force=False)

    if mission.step("reentry"):
        craft.reenter_and_land(pe_km=36.0, collect_science=True, decouple=True)
