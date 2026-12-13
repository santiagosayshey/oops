"""Daedalus 1 — Maiden Autonomous Island Airfield Round-Trip & Atmospheric Science Survey.

Single-vessel uncrewed Mk2 jet (MK2 Drone Core + J-33 'Wheesley' + CRG-04 Science Bay + ESU):
  1. Collect untouched KSC Runway science (saving single-shot SC-9001R for Flying Low 0.7x) & stow cargo bay.
  2. Autonomous KSC Runway 09 takeoff and climb via MechJeb Aircraft Autopilot.
  3. Transit high to the Island 09 open-ocean IAF gate (sweeping Flying Low biome science incl. SC-9001R) and align on 090 deg.
  4. Autonomous Island Airfield 09 approach, gear deploy, reverse-thrust landing, and surface science.
  5. Autonomous Island Airfield takeoff along runway heading, transit high to KSC 27 open-ocean IAF gate, and align on 270 deg.
  6. Autonomous KSC Runway 27 landing ready for 100% Runway recovery.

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
    GRAVIOLI,
    SEISMOMETER,
    THERMOMETER,
    Mission,
)
from fsw.log import get_logger

log = get_logger("daedalus_1")

RUNWAY_REUSABLE_SCIENCE = (ATMOSPHERE, THERMOMETER, BAROMETER, SEISMOMETER, GRAVIOLI)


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


with Mission("daedalus_1") as mission:
    craft = mission.craft()
    recorded_count = 0
    recorded_science = 0.0
    shores_photo_taken = False
    swept_biomes: set[tuple[str, str]] = set()

    def _collect_science(label: str, *, experiments=ALL) -> None:
        global recorded_count, recorded_science
        if mission.dry_run:
            log.info("Dry-run: skipping science collection (%s).", label)
            return
        # Open Mk2 Cargo Bay briefly so Atmosphere Analysis (mounted inside bay) is unshielded.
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
        global shores_photo_taken
        key = (biome.lower(), situation.lower())
        if key not in swept_biomes:
            swept_biomes.add(key)
            _collect_science(f"{biome} / {situation}", experiments=ALL)
        if not shores_photo_taken and biome.lower() in ("shores", "water"):
            craft.screenshot("shores_cruise")
            shores_photo_taken = True

    if mission.step("runway_science"):
        craft.require_vessel(part_name="mk2DroneCore", max_crew=0)
        craft.set_control_from_root()
        craft.stow_payload(retract_panels=False, retract_antennas=False, close_bays=True)
        log.info("Instant takeover: tap T (SAS) in KSP anytime to immediately take manual control.")
        # Exclude single-shot SC-9001R (MATERIALS) on 0.3x KSC Runway; save it for 0.7x Flying Low cruise.
        _collect_science("KSC Runway", experiments=RUNWAY_REUSABLE_SCIENCE)

    if mission.step("takeoff_ksc"):
        craft.require_vessel(part_name="mk2DroneCore", max_crew=0)
        res = craft.takeoff_runway(
            heading_deg=90.0,
            rotate_speed_ms=48.0,
            climb_alt_m=1800.0,
            cruise_speed_ms=155.0,
        )
        craft.require(res, "KSC Runway takeoff")

    if mission.step("cruise_to_island"):
        craft.require_vessel(part_name="mk2DroneCore", max_crew=0)
        res = craft.align_approach_gate(
            "island_09",
            transit_alt_m=1800.0,
            transit_speed_ms=160.0,
            on_biome=_on_cruise_biome,
        )
        craft.require(res, "Transit & align Island 09 gate")
        if not shores_photo_taken:
            craft.screenshot("shores_cruise")
            shores_photo_taken = True

    if mission.step("land_island"):
        craft.require_vessel(part_name="mk2DroneCore", max_crew=0)
        res = craft.autoland_runway(
            "island",
            prefer_end="09",
            glideslope_deg=3.0,
            approach_speed_ms=65.0,
            touchdown_speed_ms=48.0,
            reverse_thrust=True,
        )
        craft.require(res, "Island Airfield 09 autoland")

    if mission.step("island_science"):
        craft.require_vessel(part_name="mk2DroneCore", max_crew=0)
        _collect_science("Island Airfield", experiments=ALL)
        craft.screenshot("island_airfield_landed")

    if mission.step("takeoff_island"):
        craft.require_vessel(part_name="mk2DroneCore", max_crew=0)
        craft.vessel.control.brakes = False
        res = craft.takeoff_runway(
            heading_deg=89.3,
            rotate_speed_ms=48.0,
            climb_alt_m=2000.0,
            cruise_speed_ms=160.0,
        )
        craft.require(res, "Island Airfield takeoff")

    if mission.step("cruise_to_ksc"):
        craft.require_vessel(part_name="mk2DroneCore", max_crew=0)
        res = craft.align_approach_gate(
            "ksc_27",
            transit_alt_m=2000.0,
            transit_speed_ms=165.0,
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
        )
        craft.require(res, "KSC Runway 27 autoland")
        craft.screenshot("ksc_runway_return")
        v = craft.vessel
        fl = v.flight()
        stored = _stored_experiment_count(v)
        log.info(
            "Daedalus 1 COMPLETE (%s): parts=%d | LF=%.1f | ESU stored=%d | run collected=%d (~%.1f sci) | "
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
