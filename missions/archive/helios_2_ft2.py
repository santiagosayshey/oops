"""Helios 2 FT-2 — Uncrewed 150 km SSTO shakedown, solar test, Hestia 1 Snacks resupply, and KSC lifting return."""

from __future__ import annotations

from pathlib import Path
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fsw import Helios2, Mission
from fsw.log import get_logger

log = get_logger("helios_2_ft2")

TARGET_ALT_KM = 150.0
TARGET_STATION = "Hestia 1"


def _log_propellants(label: str, craft) -> None:
    v = craft.vessel
    res = v.resources
    log.info(
        "%s: mass=%.1f t | LF=%.0f | Ox=%.0f | MP=%.0f | dV=%.0f m/s.",
        label,
        v.mass / 1000.0,
        res.amount("LiquidFuel"),
        res.amount("Oxidizer"),
        res.amount("MonoPropellant"),
        craft.remaining_dv_ms,
    )


with Mission("helios_2_ft2") as mission:
    craft = mission.craft()
    ship = Helios2(craft)

    if mission.step("preflight"):
        ship.preflight(max_crew=0)

    if mission.step("ascent"):
        craft.require_vessel(part_name=ship.DRONE_CORE_PART, max_crew=0)
        craft.require(
            ship.to_orbit(alt_km=TARGET_ALT_KM, inc_deg=0.0),
            "Helios 2 SSTO ascent to 150 km",
        )
        _log_propellants("Helios 2 150 km orbit arrival", craft)
        craft.screenshot("orbit_150km")

    if mission.step("solar_test"):
        craft.require_vessel(part_name=ship.DRONE_CORE_PART, max_crew=0)
        ship.deploy_solar()
        # Allow SP-10L panels to finish extending before photo op and stow.
        time.sleep(3.5)
        craft.screenshot("solar_deployed")
        ship.stow_solar()

    if mission.step("rendezvous"):
        craft.require_vessel(part_name=ship.DRONE_CORE_PART, max_crew=0)
        craft.require(
            craft.rendezvous(TARGET_STATION, distance_m=100.0),
            "Hestia 1 100 m rendezvous",
        )
        ship.prepare_for_docking()
        craft.screenshot("hestia_standoff")

    if mission.step("dock_and_resupply"):
        mission.wait_for_player(
            "Dock nosecone to Hestia 1, transfer Snacks, undock and back clear > 50 m.\n"
            "Press Continue when clear for KSC reentry."
        )

    if mission.step("deorbit"):
        # Default forbid_station=True + max_crew=0 prevents deorbiting while still docked to Hestia 1.
        craft.require_vessel(part_name=ship.DRONE_CORE_PART, max_crew=0)
        ship.prepare_for_reentry()
        craft.require(
            craft.deorbit_to_ksc(profile="spaceplane"),
            "KSC spaceplane deorbit",
        )

    if mission.step("reentry_and_land"):
        craft.require_vessel(part_name=ship.DRONE_CORE_PART, max_crew=0)
        craft.require(
            ship.return_to_ksc(),
            "KSC lifting reentry & runway autoland",
        )
        craft.screenshot("ksc_rollout")
        v = craft.vessel
        res = v.resources
        fl = v.flight()
        log.info(
            "Helios 2 FT-2 complete (%s): parts=%d | mass=%.1f t | LF=%.0f | Ox=%.0f | MP=%.0f | hdg=%.1f deg | lat=%+.3f lon=%+.3f.",
            v.situation.name,
            len(v.parts.all),
            v.mass / 1000.0,
            res.amount("LiquidFuel"),
            res.amount("Oxidizer"),
            res.amount("MonoPropellant"),
            fl.heading,
            fl.latitude,
            fl.longitude,
        )
