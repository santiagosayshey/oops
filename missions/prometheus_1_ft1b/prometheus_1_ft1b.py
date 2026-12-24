"""Prometheus 1 FT-1B — Uncrewed 1.0 km straight-up Launch Pad Grasshopper hop."""

from __future__ import annotations

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from fsw import LandingPad, Mission, booster, phases
from fsw.geo import great_circle_distance_m
from fsw.specs import MissionContract, PROMETHEUS_1

CONTRACT = MissionContract(
    craft="VAB/Prometheus 1 FT-1",
    stages=(PROMETHEUS_1,),
    crew=(0, 0),
    body="Kerbin",
)

# Level-3 KSC Launch Pad concrete deck (live alt - radar = 72.4 m across FT-1/Orion/Ares runs).
TARGET_PAD = LandingPad(
    "KSC Launch Pad",
    "Kerbin",
    -0.097207,
    -74.557677,
    72.40,
    15.0,
    30.0,
)
HOP_APEX_ALT_M = 1000.0
ASCENT_ENGINES = 3
LANDING_ENGINES = 3
USE_FLAPS = True
TOUCHDOWN_SPEED_MS = 1.5
LEG_DEPLOY_ALT_M = 320.0

with Mission("Prometheus 1 FT-1B", contract=CONTRACT) as mission:
    craft = mission.craft()

    if mission.step("pad_preflight"):
        craft.require_vessel(
            part_name=PROMETHEUS_1.engine_parent,
            min_crew=0,
            max_crew=0,
        )
        phases.verify_contract(craft)
        if PROMETHEUS_1.control_part is not None:
            craft.set_control_from(PROMETHEUS_1.control_part)
        craft.log_status("pad")
        craft.stow_payload(retract_panels=True, retract_antennas=False, close_bays=True)
        booster.set_flaps(craft.vessel, forward=False, aft=False)
        # Only retract landing legs on the pad while launch clamps support the stack.
        if craft.vessel.parts.launch_clamps:
            booster.deploy_landing_legs(craft.vessel, deployed=False)
        mission.countdown(5, label="PROMETHEUS 1 FT-1B")

    if mission.step("booster_vertical_hop"):
        craft.require(
            craft.hop_booster_to_pad(
                TARGET_PAD,
                apex_alt_m=HOP_APEX_ALT_M,
                ascent_engines=ASCENT_ENGINES,
                landing_engines=LANDING_ENGINES,
                use_flaps=USE_FLAPS,
                touchdown_speed=TOUCHDOWN_SPEED_MS,
                leg_deploy_alt_m=LEG_DEPLOY_ALT_M,
            ),
            "vertical booster hop to KSC Launch Pad",
        )

    if mission.step("post_landing_safe"):
        booster.set_flaps(craft.vessel, forward=False, aft=False)
        phases.safe_stages(craft, PROMETHEUS_1)
        craft.vessel.control.rcs = False
        craft.log_status("post-landing")
        vessel = craft.vessel
        body = vessel.orbit.body
        fl_body = vessel.flight(body.reference_frame)
        fl_srf = vessel.flight(vessel.surface_reference_frame)
        miss_m = great_circle_distance_m(
            fl_body.latitude,
            fl_body.longitude,
            TARGET_PAD.lat,
            TARGET_PAD.lon,
            body.equatorial_radius,
        )
        res = vessel.resources
        mission.log.info(
            "Touchdown snapshot: %s | lat=%+.5f lon=%+.5f alt=%.1f m | dist=%.1f m to %s "
            "| pitch=%.1f deg | LH2=%.0f Ox=%.0f MP=%.0f",
            vessel.situation.name,
            fl_body.latitude,
            fl_body.longitude,
            fl_body.mean_altitude,
            miss_m,
            TARGET_PAD.name,
            fl_srf.pitch,
            res.amount("LqdHydrogen"),
            res.amount("Oxidizer"),
            res.amount("MonoPropellant"),
        )
        craft.screenshot("prometheus_1_ft1b_pad_touchdown")
        mission.disarm_all()
