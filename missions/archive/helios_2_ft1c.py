"""Helios 2 FT-1C — Short KSC 09 -> KSC 27 landing circuit verifying takeoff handoff, drag chutes, and 50% brakes."""

from __future__ import annotations

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fsw import Helios2, Mission
from fsw.log import get_logger

log = get_logger("helios_2_ft1c")

# ~6.7 km SE of ksc_27 gate (-0.0486, -73.3440) for a wide left base turn onto heading 270 without circling.
BASE_TURN_LAT = -0.65
BASE_TURN_LON = -72.55


with Mission("helios_2_ft1c") as mission:
    craft = mission.craft()
    ship = Helios2(craft)

    if mission.step("preflight"):
        ship.preflight(max_crew=0)

    if mission.step("takeoff"):
        craft.require_vessel(part_name=ship.DRONE_CORE_PART, max_crew=0)
        craft.require(ship.takeoff(heading_deg=90.0, climb_alt_m=1200.0), "KSC 09 takeoff")

    if mission.step("ksc_approach"):
        craft.require_vessel(part_name=ship.DRONE_CORE_PART, max_crew=0)
        craft.require(
            ship.cruise_to(
                BASE_TURN_LAT,
                BASE_TURN_LON,
                alt_m=1200.0,
                speed_ms=175.0,
                arrival_km=2.0,
            ),
            "KSC 27 base turn",
        )
        craft.require(
            ship.align_gate("ksc_27", transit_alt_m=1200.0, transit_speed_ms=175.0, descent_km=10.0),
            "KSC 27 approach gate",
        )

    if mission.step("ksc_landing"):
        craft.require_vessel(part_name=ship.DRONE_CORE_PART, max_crew=0)
        craft.require(ship.land_at_runway("KSC", prefer_end="27"), "KSC 27 autoland")
        craft.screenshot("ksc_rollout")
        v = craft.vessel
        fl = v.flight()
        log.info(
            "Helios 2 FT-1C complete (%s): parts=%d | mass=%.1f t | LiquidFuel=%.0f | hdg=%.1f deg | lat=%+.3f lon=%+.3f.",
            v.situation.name,
            len(v.parts.all),
            v.mass / 1000.0,
            v.resources.amount("LiquidFuel"),
            fl.heading,
            fl.latitude,
            fl.longitude,
        )
