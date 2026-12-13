"""Daedalus 2 — Western Continental Atmospheric Survey (Uncrewed SPH/Daedalus 1).

Single-vessel uncrewed Mk2 jet (MK2 Drone Core + J-33 'Wheesley' + CRG-04 Science Bay + ESU):
  1. Pre-flight: verify drone core, root control point, close cargo bay (skip already-tapped Runway science).
  2. Autonomous KSC Runway 09 takeoff eastbound over water, climbing to 3,000 m.
  3. Turn WNW to Grasslands waypoint (+1.20, -76.80) while climbing early to 5,800 m MSL over flat terrain
     (sweeping reusable Flying Low sensors and clearing the western foothills with > 1,300 m margin).
  4. Cruise level at 5,800 m MSL across Highlands/Mountains to (+0.60, -82.50), firing single-shot SC-9001R
     on first Highlands/Mountains entry and snapping a mountain-ridge photo op.
  5. Sweep south along Western Highlands foothills to (-2.20, -80.50) at 5,500 m.
  6. Transit east-southeast over the southern coast to open-ocean waypoint (-0.80, -72.00) with a gentle
     -9 m/s step-down to 2,000 m (clearing foothills > 4,600 m and coast ~2,800 m).
  7. Turn NW over open water into the KSC 27 IAF gate (13.9 km descent 2,000 -> 900 m, gentle turn to 270 deg).
  8. Autonomous KSC Runway 27 approach, gear deploy, reverse-thrust landing for 100% Runway recovery.

Instant pilot takeover: tap T (SAS) in KSP at any time to release autopilot immediately.
"""

from __future__ import annotations

from pathlib import Path
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fsw import (
    ALL,
    ATMOSPHERE,
    BAROMETER,
    COLLECT,
    MATERIALS,
    THERMOMETER,
    Mission,
)
from fsw.log import get_logger

log = get_logger("daedalus_2")

REUSABLE_FLYING_SCIENCE = (ATMOSPHERE, THERMOMETER, BAROMETER)
MATERIALS_TARGET_BIOMES = frozenset({"mountains", "highlands"})

# Western Continental Loop waypoints (Kerbin equator: 1 deg = 10.47 km).
WP_GRASSLANDS = (1.20, -76.80)
WP_MOUNTAINS = (0.60, -82.50)
WP_SOUTH_HIGHLANDS = (-2.20, -80.50)
WP_OCEAN_RETURN = (-0.80, -72.00)


def _stored_experiment_count(vessel) -> int:
    """Read total stored experiment count across any ModuleScienceContainer parts (best-effort)."""
    total = 0
    for part in vessel.parts.all:
        for mod in part.modules:
            if mod.name != "ModuleScienceContainer":
                continue
            for fld in mod.field_list:
                if "store" in fld.gui_name.lower() or "data" in fld.gui_name.lower():
                    digits = "".join(ch for ch in str(fld.value) if ch.isdigit())
                    if digits:
                        total += int(digits)
                        break
    return total


with Mission("daedalus_2") as mission:
    craft = mission.craft()
    recorded_count = 0
    recorded_science = 0.0
    materials_used = False
    mountains_photo_taken = False
    swept_biomes: set[tuple[str, str]] = set()

    def _collect_science(label: str, *, experiments=ALL) -> None:
        global recorded_count, recorded_science, materials_used
        if mission.dry_run:
            log.info("Dry-run: skipping science collection (%s).", label)
            return
        # Drop physics warp before cycling Mk2 Cargo Bay so Atmosphere Analysis is unshielded at 1x.
        craft.stop_warp()
        opened_bay = False
        try:
            if not craft.vessel.control.cargo_bays:
                craft.vessel.control.cargo_bays = True
                opened_bay = True
                time.sleep(2.5)
            results = craft.do_science(experiments=experiments, on_data=COLLECT, force=False)
        finally:
            if opened_bay:
                craft.vessel.control.cargo_bays = False
        if any(
            r.status == "recorded"
            and (MATERIALS.lower() in r.experiment.lower() or "materials" in r.title.lower())
            for r in results
        ):
            materials_used = True
            log.info(
                "SC-9001R (Materials Study) recorded on %s; remaining biomes will use reusable sensors.",
                label,
            )
        fresh = [r for r in results if r.status == "recorded"]
        if fresh:
            recorded_count += len(fresh)
            recorded_science += sum(r.value for r in fresh)
            log.info(
                "Science (%s): collected %d experiment(s) (~%.1f sci) | mission total: %d (~%.1f sci).",
                label,
                len(fresh),
                sum(r.value for r in fresh),
                recorded_count,
                recorded_science,
            )

    def _on_cruise_biome(biome: str, situation: str) -> None:
        global mountains_photo_taken
        biome_l = biome.lower()
        key = (biome_l, situation.lower())
        if key not in swept_biomes:
            swept_biomes.add(key)
            use_materials = (not materials_used) and (biome_l in MATERIALS_TARGET_BIOMES)
            exps = ALL if use_materials else REUSABLE_FLYING_SCIENCE
            _collect_science(f"{biome} / {situation}", experiments=exps)
        if not mountains_photo_taken and biome_l == "mountains":
            craft.stop_warp()
            craft.screenshot("western_mountains")
            mountains_photo_taken = True

    if mission.step("pre_flight"):
        craft.require_vessel(part_name="mk2DroneCore", max_crew=0)
        craft.set_control_from_root()
        craft.stow_payload(retract_panels=False, retract_antennas=False, close_bays=True)
        log.info("Instant takeover: tap T (SAS) in KSP anytime to immediately release autopilot.")
        log.info(
            "Auto-warp enabled: up to 3x in cruise, 2x in climb/outer approach; "
            "1x on ground roll, <500 m AGL, and final 2.5 km."
        )
        log.info(
            "Skipping KSC Runway science (already tapped on Daedalus 1); "
            "holding single-shot SC-9001R for Highlands or Mountains."
        )

    if mission.step("takeoff_ksc"):
        craft.require_vessel(part_name="mk2DroneCore", max_crew=0)
        res = craft.takeoff_runway(
            heading_deg=90.0,
            rotate_speed_ms=48.0,
            climb_alt_m=3000.0,
            cruise_speed_ms=165.0,
            max_warp=2,
        )
        craft.require(res, "KSC Runway takeoff")

    if mission.step("survey_grasslands_west"):
        craft.require_vessel(part_name="mk2DroneCore", max_crew=0)
        res = craft.cruise_to_coords(
            WP_GRASSLANDS[0],
            WP_GRASSLANDS[1],
            alt_m=5800.0,
            speed_ms=185.0,
            climb_vs_ms=14.0,
            arrival_km=5.0,
            max_warp=3,
            on_biome=_on_cruise_biome,
        )
        craft.require(res, "Survey Grasslands & climb to 5,800 m")

    if mission.step("climb_and_survey_mountains"):
        craft.require_vessel(part_name="mk2DroneCore", max_crew=0)
        res = craft.cruise_to_coords(
            WP_MOUNTAINS[0],
            WP_MOUNTAINS[1],
            alt_m=5800.0,
            speed_ms=210.0,
            arrival_km=6.0,
            max_warp=3,
            on_biome=_on_cruise_biome,
        )
        craft.require(res, "Survey Western Mountains at 5,800 m")
        if not mountains_photo_taken:
            craft.stop_warp()
            craft.screenshot("western_mountains")
            mountains_photo_taken = True

    if mission.step("south_highlands_turn"):
        craft.require_vessel(part_name="mk2DroneCore", max_crew=0)
        res = craft.cruise_to_coords(
            WP_SOUTH_HIGHLANDS[0],
            WP_SOUTH_HIGHLANDS[1],
            alt_m=5500.0,
            speed_ms=200.0,
            arrival_km=6.0,
            max_warp=3,
            on_biome=_on_cruise_biome,
        )
        craft.require(res, "South Highlands turn")

    if mission.step("return_to_ocean"):
        craft.require_vessel(part_name="mk2DroneCore", max_crew=0)
        res = craft.cruise_to_coords(
            WP_OCEAN_RETURN[0],
            WP_OCEAN_RETURN[1],
            alt_m=2000.0,
            speed_ms=200.0,
            climb_vs_ms=9.0,
            arrival_km=4.0,
            max_warp=3,
            on_biome=_on_cruise_biome,
        )
        craft.require(res, "Step-down transit to open-ocean return waypoint")

    if mission.step("return_to_ksc_gate"):
        craft.require_vessel(part_name="mk2DroneCore", max_crew=0)
        res = craft.align_approach_gate(
            "ksc_27",
            transit_alt_m=2000.0,
            transit_speed_ms=165.0,
            descent_km=16.0,
            max_warp=3,
            on_biome=_on_cruise_biome,
        )
        craft.require(res, "Transit & align KSC 27 gate")

    if mission.step("land_ksc"):
        craft.require_vessel(part_name="mk2DroneCore", max_crew=0)
        res = craft.autoland_runway(
            "ksc",
            prefer_end="27",
            glideslope_deg=3.0,
            approach_speed_ms=65.0,
            touchdown_speed_ms=48.0,
            reverse_thrust=True,
            max_warp=2,
        )
        craft.require(res, "KSC Runway 27 autoland")
        craft.screenshot("ksc_runway_return")
        v = craft.vessel
        fl = v.flight()
        stored = _stored_experiment_count(v)
        log.info(
            "Daedalus 2 COMPLETE (%s): parts=%d | LF=%.1f | ESU stored=%d | run collected=%d (~%.1f sci) | "
            "lat=%+.3f lon=%+.3f — ready for 100%% Runway recovery.",
            v.situation.name,
            len(v.parts.all),
            v.resources.amount("LiquidFuel"),
            stored,
            recorded_count,
            recorded_science,
            fl.latitude,
            fl.longitude,
        )
