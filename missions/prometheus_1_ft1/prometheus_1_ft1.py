"""Prometheus 1 FT-1 — Uncrewed 3.5 km Grasshopper hop from KSC Pad to KSC LZ-1."""

from __future__ import annotations

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from fsw import KSC_LANDING_ZONES, Mission, booster, phases
from fsw.geo import great_circle_distance_m
from fsw.specs import MissionContract, PROMETHEUS_1

CONTRACT = MissionContract(
    craft="VAB/Prometheus 1 FT-1",
    stages=(PROMETHEUS_1,),
    crew=(0, 0),
    body="Kerbin",
)

TARGET_PAD = KSC_LANDING_ZONES["lz_1"]
HOP_APEX_ALT_M = 3500.0
ASCENT_ENGINES = 4
LANDING_ENGINES = 3
TOUCHDOWN_SPEED_MS = 1.5
LEG_DEPLOY_ALT_M = 250.0

with Mission("Prometheus 1 FT-1", contract=CONTRACT) as mission:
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
        mission.countdown(5, label="PROMETHEUS 1 FT-1")

    if mission.step("booster_hop_to_landing_zone"):
        craft.require(
            craft.hop_booster_to_pad(
                TARGET_PAD,
                apex_alt_m=HOP_APEX_ALT_M,
                ascent_engines=ASCENT_ENGINES,
                landing_engines=LANDING_ENGINES,
                use_flaps=True,
                touchdown_speed=TOUCHDOWN_SPEED_MS,
                leg_deploy_alt_m=LEG_DEPLOY_ALT_M,
            ),
            "booster hop to KSC LZ-1",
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
        craft.screenshot("prometheus_1_ft1_lz1_touchdown")
        mission.disarm_all()
