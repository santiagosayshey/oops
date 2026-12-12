"""Athena FT-2 — Uncrewed Hands-Off RealChute Stack Chute (Combo) Recovery Verification.

Single-vessel suborbital flight test on S2-17 'Thoroughbred' (800 SF @ 25% thrust):
  1. Launch uncrewed Pandora + RC_stack (Combo: Kevlar drogue + Nylon main) + Clamp-O-Tron + LES
     holding 90 deg heading / 85 deg pitch until SRB burnout.
  2. Separate Thoroughbred and jettison LES together (Stage 1), lock SAS retrograde, and coast past apogee.
  3. Verify 100% hands-off fsw.reenter_and_land() RealChute deploy(), drogue -> cut -> main sequence,
     physics-warp safety, and Pandora touchdown speed.
"""

from __future__ import annotations

from pathlib import Path
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fsw import BurnedOut, Mission, Ok
from fsw.log import get_logger

log = get_logger("athena_ft_2")


with Mission("Athena FT-2") as mission:
    # 3-stage layout (bottom -> top, matching Athena FT-1/FT-2 craft):
    #   2: booster (Thoroughbred @ 25% + 2x Launch Clamps)
    #   1: sep_les (Decoupler.2 + LaunchEscapeSystem)
    #   0: chutes  (RealChute Stack Chute — Combo: Kevlar drogue + Nylon main)
    craft = mission.craft(stages=["booster", "sep_les", "chutes"])
    ctx = mission.ctx
    assert ctx is not None

    if mission.step("launch"):
        craft.require_vessel(part_name="command-25-1", max_crew=0)
        craft.set_control_from_root()
        mission.countdown(5, "Launching Athena FT-2")
        res = craft.suborbital_hop(min_ap_km=35.0, heading_deg=90.0, pitch_deg=85.0)
        if not isinstance(res, (Ok, BurnedOut)):
            craft.hand_over(f"Suborbital hop did not finish cleanly: {res}")

    if mission.step("separate"):
        craft.require_vessel(part_name="command-25-1", max_crew=0)
        time.sleep(2.0)
        if craft.current_stage > craft.stage_number("sep_les"):
            craft.stage_to("sep_les")
        time.sleep(2.0)
        craft.lock_sas_retrograde(settle_s=3.0, retract_antennas=False)

        srf_ref = craft.vessel.orbit.body.reference_frame
        peak_alt_m = 0.0
        while True:
            fl = craft.vessel.flight(srf_ref)
            peak_alt_m = max(peak_alt_m, fl.mean_altitude)
            if fl.vertical_speed < -2.0:
                log.info(
                    "Past apogee: Peak %.1f km | Alt %.1f km | Vspd %+.1f m/s.",
                    peak_alt_m / 1000.0,
                    fl.mean_altitude / 1000.0,
                    fl.vertical_speed,
                )
                break
            time.sleep(0.25)

    if mission.step("recovery"):
        craft.require_vessel(part_name="command-25-1", max_crew=0)
        craft.reenter_and_land(collect_science=False, arm_chutes_alt_km=25.0)
        v = craft.vessel
        fl = v.flight()
        log.info(
            "Athena FT-2 COMPLETE (%s): parts=%d | pitch=%+.1f deg | lat=%.3f lon=%.3f",
            v.situation.name,
            len(v.parts.all),
            fl.pitch,
            fl.latitude,
            fl.longitude,
        )
