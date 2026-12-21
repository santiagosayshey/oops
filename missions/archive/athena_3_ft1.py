"""Athena 3 FT-1 — Uncrewed LKO reentry test of the upgraded capsule deorbit profile."""

from __future__ import annotations

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fsw import Mission
from fsw.geo import great_circle_distance_m
from fsw.log import get_logger

log = get_logger("athena_3_ft1")

POD_PART = "command-25-1"
PROBE_PART = "probeStackSmall"
S2_ENGINE_PART = "cryoengine-vesuvius-1"
S2_CORE_PART = "nflv-drone-core-5-1"
S2_MOUNT_PART = "nflv-cluster-mount-upper-5-3"
S2_INTERSTAGE_PART = "nflv-decoupler-5-1"
CSM_ENGINE_PART = "cryoengine-pavonis-1"
SM_DECOUPLER_PART = "Decoupler.2"
HEAT_SHIELD_PART = "HeatShield2"

LKO_ALT_KM = 122.0
KSC_COORDS = (-0.05, -74.55)
CAPSULE_AIM_COORDS = (-0.05, -70.0)


with Mission("Athena 3 FT-1") as mission:
    craft = mission.craft()

    if mission.step("ascent"):
        craft.require_vessel(part_name=PROBE_PART, max_crew=0, forbid_station=True)
        if craft.vessel.situation.name == "pre_launch" and craft.vessel.parts.root.name != POD_PART:
            craft.abort(f"Root part is '{craft.vessel.parts.root.name}', expected '{POD_PART}'.")

        # Both Titan 2 S1 and S2 use cryoengine-vesuvius-1; resolve S2 stop_stage from the 5 m interstage (or lowest engine stage).
        interstage_parts = craft.vessel.parts.with_name(S2_INTERSTAGE_PART)
        s2_engines = craft.vessel.parts.with_name(S2_ENGINE_PART)
        if interstage_parts:
            stop_stage = interstage_parts[0].stage
        elif s2_engines:
            stop_stage = min(p.stage for p in s2_engines)
        elif craft.vessel.situation.name == "pre_launch":
            craft.abort(f"Titan 2 S2 interstage '{S2_INTERSTAGE_PART}' and engine '{S2_ENGINE_PART}' missing on launch pad.")
        else:
            stop_stage = craft.current_stage

        craft.set_control_from(POD_PART)
        craft.require(
            craft.launch_to_orbit(
                alt_km=LKO_ALT_KM,
                inc_deg=0.0,
                stop_at=stop_stage,
                les_alt_km=60.0,
                deploy_panels=True,
                deploy_antennas=True,
                open_bays=False,
                countdown_s=10,
                hold_down_s=2,
            ),
            "Titan 2 ascent to 122 km LKO",
        )
        craft.log_status("Athena 3 122 km LKO arrival")
        craft.screenshot("lko_orbit")

    if mission.step("s2_separation"):
        craft.require_vessel(part_name=PROBE_PART, max_crew=0, forbid_station=True)
        while craft.vessel.parts.with_name(S2_CORE_PART) or craft.vessel.parts.with_name(S2_MOUNT_PART):
            shut_down = 0
            for eng in craft.vessel.parts.engines:
                if eng.part.name == S2_ENGINE_PART and eng.active:
                    eng.active = False
                    shut_down += 1
            if shut_down:
                log.info("Shut down %d Titan 2 S2 engine(s) before separation.", shut_down)
            mission.disarm_all()
            mission.wait_for_player(
                "Decouple Titan 2 S2 in orbit (park it for post-flight recovery or recover it now), then ensure Athena 3 is active.\n"
                "Press Continue once clear."
            )

        craft.require_vessel(part_name=PROBE_PART, max_crew=0, forbid_station=True)
        craft.set_control_from(POD_PART)
        craft.disable_docking_crossfeed()
        craft.activate_engines(part_name=CSM_ENGINE_PART)
        craft.deploy_payload(deploy_panels=True, deploy_antennas=True, open_bays=False)
        craft.log_status("Athena 3 free-flying CSM")

    if mission.step("ksc_deorbit"):
        craft.require_vessel(part_name=PROBE_PART, max_crew=0, forbid_station=True)
        if craft.vessel.parts.with_name(S2_CORE_PART) or craft.vessel.parts.with_name(S2_MOUNT_PART):
            craft.abort("Titan 2 S2 is still attached; separate S2 before deorbiting.")
        pe_km = craft.vessel.orbit.periapsis_altitude / 1000.0
        if pe_km <= 70.0:
            craft.abort(f"Periapsis {pe_km:.1f} km <= 70.0 km; vessel is already suborbital.")

        craft.set_control_from(POD_PART)
        craft.activate_engines(part_name=CSM_ENGINE_PART)
        craft.require(craft.deorbit_to_ksc(), "Daylight KSC capsule deorbit")

        post_pe_km = craft.vessel.orbit.periapsis_altitude / 1000.0
        if post_pe_km >= 70.0:
            craft.abort(f"Post-deorbit Pe {post_pe_km:.1f} km >= 70.0 km; refusing to jettison SM.")
        craft.log_status("Post-deorbit trajectory")

    if mission.step("reentry_and_splashdown"):
        craft.require_vessel(part_name=PROBE_PART, max_crew=0, forbid_station=True)
        if craft.vessel.orbit.periapsis_altitude / 1000.0 >= 70.0:
            craft.abort("Periapsis >= 70.0 km; complete deorbit burn before reentry.")

        craft.warp_to_altitude(95.0, falling=True)
        craft.stow_payload(retract_panels=True, retract_antennas=True, close_bays=True)
        craft.lock_sas_retrograde(settle_s=4.0, retract_antennas=True)

        # Lock pod control before decoupling the Service Module.
        craft.set_control_from(POD_PART)
        if craft.vessel.parts.with_name(SM_DECOUPLER_PART):
            craft.decouple_part(SM_DECOUPLER_PART, neighbor_name=HEAT_SHIELD_PART, settle_s=1.5)

        craft.screenshot("reentry_interface")
        # 2x ScienceBox onboard: keep collect_science=False to avoid redundant container grabs.
        craft.require(craft.reenter_and_land(collect_science=False, arm_chutes_alt_km=15.0), "Athena 3 splashdown")
        craft.screenshot("splashdown")

        body = craft.vessel.orbit.body
        flt = craft.vessel.flight(body.reference_frame)
        lat_deg, lon_deg = float(flt.latitude), float(flt.longitude)
        radius_m = float(body.equatorial_radius)
        dist_ksc_km = great_circle_distance_m(lat_deg, lon_deg, *KSC_COORDS, radius_m) / 1000.0
        dist_aim_km = great_circle_distance_m(lat_deg, lon_deg, *CAPSULE_AIM_COORDS, radius_m) / 1000.0
        log.info(
            "Splashdown %s at (%+.3f, %+.3f) | %.1f km from KSC | %.1f km from capsule aimpoint (%+.2f, %+.2f).",
            craft.vessel.situation.name, lat_deg, lon_deg, dist_ksc_km, dist_aim_km, *CAPSULE_AIM_COORDS,
        )
