"""Selene 6 — Uncrewed Mun Rover (MoonRover: Site Alpha -> Beta -> Charlie).

Single-vessel mission profile (Selene 6 Rover + X200-8/4x-Twitch Skycrane on KL-250M):
  1. Launch on KL-250M using upright OKTO2 control point to 85 km LKO (fairing sep @ 48 km).
     Separate KL-250M (Stage 2), activate 4x Twitch (Stage 1), switch control to Root
     RoveMate (Control Point: Up — aligned with 4x Twitch thrust), and extend DTS-M1.
  2. TMI -> Mun Pe 30 km course correction -> warp to Mun SOI.
  3. Capture into 30 x 30 km @ 7.5 deg Mun orbit (passes directly over Site Alpha).
  4. Operator daylight check -> MechJeb pinpoint touchdown on rover wheels at Site Alpha
     (-7.1277 S, +128.4082 E) @ 0.5 m/s -> engage brakes.
  5. Operator visual check -> fire Stage 0 (TD-06 + 2x Sepratron I @ 20 deg) to blast
     empty skycrane ~250 m clear while Root RoveMate preserves MoonRover NewVessel GUID.
  6. Transmit Mun surface science (clears MoonRover science req) -> handover for manual
     driving (Alpha -> Beta 1.75 km -> Charlie 1.94 km).
"""

from __future__ import annotations

import math
from pathlib import Path
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fsw import Mission, TRANSMIT
from fsw.log import get_logger

log = get_logger("selene_6")

LKO_ALT_KM = 85.0
MUN_ALT_KM = 30.0
MUN_INC_DEG = 7.5
SITE_ALPHA_LAT = -7.1277
SITE_ALPHA_LON = 128.4082


def _set_launch_okto2_control(vessel) -> None:
    """Select the upright OKTO2 probe core for KL-250M ascent (rover is inverted on pad)."""
    cores = vessel.parts.with_name("probeCoreOcto2.v2")
    if not cores:
        raise RuntimeError("Missing upright launch probe 'probeCoreOcto2.v2' on stack.")
    vessel.parts.controlling = cores[0]
    log.info("Launch control point set to upright %s.", cores[0].title)


def _set_solar_panels(vessel, *, deployed: bool, rover_only: bool = False) -> None:
    """Extend or retract deployable solar panels (keeping DTS-M1 stowed until skycrane detaches)."""
    count = 0
    for sp in vessel.parts.solar_panels:
        if not sp.deployable or sp.deployed == deployed:
            continue
        parent = sp.part.parent
        if rover_only and parent is not None and parent.name == "Rockomax8BW":
            continue
        sp.deployed = deployed
        count += 1
    if count:
        scope = "rover " if rover_only else ""
        log.info("%s %d %sdeployable solar panel(s).", "Extended" if deployed else "Retracted", count, scope)


with Mission("Selene 6") as mission:
    # 5-stage layout (bottom -> top, matching Selene 6 Rover.craft):
    #   4: boosters    (2x Thumper @ 75%, Mainsail @ 75%, 2x launch clamps)
    #   3: core        (2x radialDecoupler)
    #   2: booster_sep (Decoupler.2 — drops KL-250M + AE-FF2 fairing base)
    #   1: skycrane    (4x 24-77 Twitch)
    #   0: drop        (TD-06 + 2x Sepratron I skycrane fly-away)
    craft = mission.craft(stages=["boosters", "core", "booster_sep", "skycrane", "drop"])

    if mission.step("launch"):
        if not craft.has_contract("Robotic Rover on The Mun"):
            log.warning("Contract 'Robotic Rover on The Mun' not detected — proceeding anyway.")
        _set_launch_okto2_control(craft.vessel)
        mission.countdown(5, "Launching Selene 6")

        craft.require(
            craft.launch_to_orbit(
                alt_km=LKO_ALT_KM,
                inc_deg=0.0,
                stop_at="core",
                fairing_alt_km=48.0,
                deploy_panels=False,
                deploy_antennas=False,
            ),
            "Launch to 85 km LKO",
        )

        if not mission.dry_run:
            craft.stage_to("booster_sep")
            craft.stage_to("skycrane")
            craft.set_control_from_root()
            _set_solar_panels(craft.vessel, deployed=True, rover_only=False)
            log.info("Skycrane armed on RoveMate (Up) with %.0f m/s dV (DTS-M1 kept stowed).", craft.stage_dv_ms)

    if mission.step("tmi"):
        craft.set_control_from_root()
        if craft.body_name == "Kerbin":
            nxt = craft.vessel.orbit.next_orbit
            if nxt is None or nxt.body.name != "Mun":
                craft.require(craft.transfer_to("Mun", plan_capture=False), "TMI transfer")

            nxt = craft.vessel.orbit.next_orbit
            if nxt is not None and nxt.body.name == "Mun":
                pred_pe = nxt.periapsis_altitude / 1000.0
                log.info("Predicted Mun Pe = %.1f km (target %.0f km).", pred_pe, MUN_ALT_KM)
                if pred_pe < 20.0 or pred_pe > 90.0:
                    try:
                        craft.course_correction(MUN_ALT_KM)
                    except RuntimeError as exc:
                        log.warning("Mid-course correction skipped (%s); will adjust in Mun SOI.", exc)

            craft.warp_to_soi("Mun", lead_s=30.0)

    if mission.step("capture"):
        if craft.body_name != "Mun":
            craft.abort(f"Expected Mun SOI for capture, currently in {craft.body_name}.")
        craft.set_control_from_root()

        o = craft.vessel.orbit
        pe_km = o.periapsis_altitude / 1000.0
        if o.eccentricity >= 1.0 and (pe_km < 20.0 or pe_km > 60.0):
            log.info("Mun SOI guard: adjusting Pe %.1f km -> %.0f km.", pe_km, MUN_ALT_KM)
            craft.require(craft.change_periapsis(MUN_ALT_KM, at="x_from_now", lead_time=45.0), "Mun SOI Pe guard")

        if craft.vessel.orbit.eccentricity >= 1.0 or craft.vessel.orbit.apoapsis_altitude / 1000.0 > MUN_ALT_KM + 15.0:
            craft.require(craft.circularize(at="periapsis"), "Mun 30 km capture")

        inc_deg = math.degrees(craft.vessel.orbit.inclination)
        if abs(inc_deg - MUN_INC_DEG) > 1.5:
            log.info("Adjusting Mun inclination %.1f -> %.1f deg for Site Alpha pass.", inc_deg, MUN_INC_DEG)
            craft.require(craft.change_inclination(MUN_INC_DEG, at="eq_nearest_ad"), "Match 7.5 deg inc")

        log.info("Ready in Mun orbit (%.0f m/s dV remaining).", craft.stage_dv_ms)

    if mission.step("land"):
        craft.set_control_from_root()
        mission.wait_for_player(
            "In 30 km Mun orbit (7.5 deg). Check Map View: if Site Alpha (-7.13 S, +128.41 E) is in darkness, "
            "warp until sunlit, then press ENTER for automated pinpoint touchdown."
        )
        _set_solar_panels(craft.vessel, deployed=False, rover_only=True)

        craft.require(
            craft.land(lat=SITE_ALPHA_LAT, lon=SITE_ALPHA_LON, touchdown_speed=0.5),
            "Pinpoint landing at Site Alpha",
        )
        craft.vessel.control.throttle = 0.0
        craft.vessel.control.brakes = True
        log.info("Rover brakes ENGAGED at Site Alpha.")

    if mission.step("release_skycrane"):
        mission.wait_for_player(
            "Landed at Site Alpha with brakes ON. Visually confirm all 4 wheels are planted and stable, "
            "then press ENTER to fire Stage 0 (TD-06 + 2x Sepratron I skycrane fly-away)."
        )
        craft.stage_to("drop")
        time.sleep(5.0)
        log.info("Skycrane jettisoned cleanly. Active vessel: %s.", craft.vessel.name)

    if mission.step("surface_ops"):
        # Idle-only deployables: extend DTS-M1 + SP-L 1x6 while parked, transmit, then stow for driving.
        craft.deploy_payload()
        craft.do_science(on_data=TRANSMIT, force=True)
        _set_solar_panels(craft.vessel, deployed=False, rover_only=True)
        for ant in craft.vessel.parts.antennas:
            if ant.part.name == "mediumDishAntenna" and ant.deployable and ant.deployed:
                ant.deployed = False
        log.info(
            "Surface science transmitted and deployables stowed for driving. Handover to manual drive: "
            "(1) Right-click RoveMate -> Control Point: Default, "
            "(2) Set Small Inline Reaction Wheel -> SAS Only, "
            "(3) Release Brakes (B) and drive Alpha -> Beta (1.75 km) -> Charlie (1.94 km)."
        )
