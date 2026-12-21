"""Helios 2 FT-1B — Redesigned dual-bay airframe atmospheric shakedown (KSC 09 -> Island flyby -> KSC 27 autoland)."""

from __future__ import annotations

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fsw import Helios2, Mission
from fsw.log import get_logger

log = get_logger("helios_2_ft1b")

ISLAND_RUNWAY_LAT = -1.5166
ISLAND_RUNWAY_LON = -71.909


with Mission("helios_2_ft1b") as mission:
    craft = mission.craft()
    ship = Helios2(craft)

    if mission.step("preflight"):
        ship.preflight(max_crew=0)

    if mission.step("takeoff"):
        craft.require_vessel(part_name=ship.DRONE_CORE_PART, max_crew=0)
        craft.require(ship.takeoff(heading_deg=90.0), "KSC 09 heavyweight takeoff")

    if mission.step("island_flyby"):
        craft.require_vessel(part_name=ship.DRONE_CORE_PART, max_crew=0)
        craft.require(ship.align_gate("island_09", descent_km=14.0), "Island 09 approach gate")
        craft.require(
            ship.cruise_to(
                ISLAND_RUNWAY_LAT,
                ISLAND_RUNWAY_LON,
                alt_m=600.0,
                speed_ms=140.0,
                arrival_km=1.5,
                min_agl_m=350.0,
                max_warp=1,
            ),
            "Island runway low pass",
        )
        craft.screenshot("island_low_pass")

    if mission.step("ksc_approach"):
        craft.require_vessel(part_name=ship.DRONE_CORE_PART, max_crew=0)
        craft.require(ship.align_gate("ksc_27", descent_km=18.0), "KSC 27 approach gate")

    if mission.step("ksc_landing"):
        craft.require_vessel(part_name=ship.DRONE_CORE_PART, max_crew=0)
        craft.require(ship.land_at_runway("KSC", prefer_end="27"), "KSC 27 heavyweight autoland")
        craft.screenshot("ksc_rollout")
        v = craft.vessel
        fl = v.flight()
        log.info(
            "Helios 2 FT-1B complete (%s): parts=%d | mass=%.1f t | LiquidFuel=%.0f | lat=%+.3f lon=%+.3f.",
            v.situation.name,
            len(v.parts.all),
            v.mass / 1000.0,
            v.resources.amount("LiquidFuel"),
            fl.latitude,
            fl.longitude,
        )
