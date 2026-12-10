"""Castor 8 — Docked Orbital Maneuvering (Gemini-Agena docked boost with Pollux 1)."""

from __future__ import annotations

from pathlib import Path
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fsw import Failed, Mission, Ok
from fsw.log import get_logger

log = get_logger("castor_8")


def _has_active_contract(sc, title_substr: str) -> bool:
    return any(title_substr.lower() in c.title.lower() for c in sc.contract_manager.active_contracts)


def _configure_pollux_drive(vessel) -> None:
    """Point control along Pollux 1's HECS + Terrier and shut down Castor's opposing Poodle."""
    hecs = vessel.parts.with_name("probeCoreHex.v2")
    if not hecs:
        raise RuntimeError("Pollux 1 HECS core ('probeCoreHex.v2') not found on docked stack.")
    vessel.parts.controlling = hecs[0]

    terrier_found = False
    for eng in vessel.parts.engines:
        if eng.part.name == "liquidEngine2-2.v2":
            eng.active = False
            log.info("Shut down Castor Poodle (%s) for docked burn.", eng.part.title)
        elif eng.part.name == "liquidEngine3.v2":
            eng.active = True
            terrier_found = True
            log.info("Confirmed Pollux 1 Terrier (%s) active.", eng.part.title)
    if not terrier_found:
        raise RuntimeError("Pollux 1 Terrier ('liquidEngine3.v2') not found on docked stack.")
    time.sleep(1.5)


def _restore_castor_csm(vessel) -> None:
    """Restore Mk1-3 control point and re-enable Castor's Poodle prior to undocking."""
    pods = vessel.parts.with_name("mk1-3pod")
    if pods:
        vessel.parts.controlling = pods[0]
        log.info("Restored control point to %s.", pods[0].title)
    for eng in vessel.parts.engines:
        if eng.part.name == "liquidEngine2-2.v2":
            eng.active = True
            log.info("Re-enabled Castor Poodle (%s).", eng.part.title)
    time.sleep(1.0)


with Mission("Castor 8") as mission:
    craft = mission.craft(stages=["boosters", "core", "csm", "les", "sm_sep", "drogues", "mains"])

    if mission.step("launch"):
        if len(craft.vessel.crew) < 2:
            craft.abort("Castor 8 requires at least 2 crewmembers onboard (DockedManeuver).")
        if not _has_active_contract(mission.ctx.sc, "Docked Orbital Maneuvering"):
            craft.abort("Accept 'Docked Orbital Maneuvering' in Mission Control before launching.")
        match craft.launch_to_orbit(alt_km=100.0, inc_deg=0.0, stop_at="csm", rendezvous_target="Pollux 1"):
            case Ok():
                pass
            case Failed(reason=msg):
                craft.abort(f"Launch failed: {msg}")

    if mission.step("rendezvous"):
        craft.stage_to("les")
        match craft.rendezvous("Pollux 1", distance_m=40.0):
            case Ok():
                pass
            case Failed(reason=msg):
                craft.hand_over(f"Rendezvous did not finish cleanly: {msg}")

    if mission.step("dock"):
        match craft.dock_with("Pollux 1", speed_limit=0.5):
            case Ok():
                time.sleep(3.0)
            case Failed(reason=msg):
                craft.hand_over(f"Docking did not complete: {msg}")

    if mission.step("docked_burn"):
        _configure_pollux_drive(craft.vessel)
        match craft.change_apoapsis(520.0, at="periapsis"):
            case Ok():
                pass
            case other:
                craft.hand_over(f"Docked Ap raise did not complete cleanly: {other}")
        ap_km = craft.vessel.orbit.apoapsis_altitude / 1000.0
        if ap_km < 500.0:
            craft.hand_over(f"Docked Ap is {ap_km:.1f} km (< 500 km required for DockedManeuver).")
        log.info("Docked Ap reached %.1f km — holding 5s for contract completion.", ap_km)
        time.sleep(5.0)

    if mission.step("undock"):
        _restore_castor_csm(craft.vessel)
        match craft.undock(settle_s=10.0):
            case Ok():
                pass
            case Failed(reason=msg):
                craft.hand_over(f"Undock failed: {msg}")
        if len(craft.vessel.crew) == 0:
            crewed = [v for v in mission.ctx.sc.vessels if len(v.crew) >= 2 and "castor" in v.name.lower()]
            if crewed:
                mission.ctx.sc.active_vessel = crewed[0]
                time.sleep(1.5)
                log.info("Switched active vessel back to crewed %s.", craft.vessel.name)
            else:
                craft.hand_over("Active vessel has 0 crew after undock — switch to Castor 8 manually.")

    if mission.step("deorbit"):
        craft.change_periapsis(28.0, at="apoapsis")
        craft.warp_to_altitude(80.0, falling=True)
        craft.lock_sas_retrograde(settle_s=4.0, retract_antennas=True)
        craft.stage_to("sm_sep")

    if mission.step("recovery"):
        craft.reenter_and_land(collect_science=False)
