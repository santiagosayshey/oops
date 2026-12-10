"""Pollux 1 tug rescue — dock Pollux 1 onto Hestia Depot 1's aft pier and push the depot onto Hestia 1."""

from __future__ import annotations

from pathlib import Path
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fsw import Failed, Mission, Ok
from fsw.log import get_logger
from fsw.rendezvous import dock_with_target, find_vessel_in_soi

log = get_logger("pollux_tug_depot")


def _find_depot_aft_port(ctx, depot):
    """Find Hestia Depot 1's aft axial Clamp-O-Tron (minimum Y in depot vessel frame)."""
    ready = ctx.sc.DockingPortState.ready
    ports = [p for p in depot.parts.docking_ports if p.state == ready]
    if not ports:
        return None
    ref = depot.reference_frame
    return min(ports, key=lambda p: p.position(ref)[1])


def _find_depot_nose_port(ctx, vessel):
    """Find Hestia Depot 1's nose Clamp-O-Tron (directly attached to Probodobodyne DSK)."""
    ready = ctx.sc.DockingPortState.ready
    for dsk in vessel.parts.with_name("nfex-probe-dsk-1"):
        for p in [dsk.parent, *list(dsk.children)]:
            if p is not None and p.docking_port is not None and p.docking_port.state == ready:
                return p.docking_port
    return None


with Mission("Pollux Tug Depot") as mission:
    craft = mission.craft()

    if mission.step("rendezvous_depot"):
        if "pollux" not in craft.vessel.name.lower():
            craft.abort(f"Switch active vessel to 'Pollux 1' first (currently '{craft.vessel.name}').")
        for eng in craft.vessel.parts.engines:
            if eng.part.name == "liquidEngine3.v2":
                eng.active = True
        match craft.rendezvous("Hestia Depot 1", distance_m=80.0):
            case Ok():
                pass
            case Failed(reason=msg):
                craft.hand_over(f"Rendezvous with Hestia Depot 1 failed: {msg}")

    if mission.step("dock_depot"):
        depot = find_vessel_in_soi(mission.ctx, "Hestia Depot 1", body_name="Kerbin")
        aft_port = _find_depot_aft_port(mission.ctx, depot)
        if aft_port is None:
            craft.hand_over("No ready aft docking port found on Hestia Depot 1.")
        log.info("Targeting Hestia Depot 1 aft axial port for inline tug push.")
        match dock_with_target(mission.ctx, depot, speed_limit=0.5, tgt_port=aft_port):
            case Ok():
                time.sleep(3.0)
            case Failed(reason=msg):
                craft.hand_over(f"Docking to Hestia Depot 1 failed: {msg}")

    if mission.step("rendezvous_hestia"):
        # Point control forward along Depot's Probodobodyne DSK (aligned with Pollux 1's Terrier).
        dsks = craft.vessel.parts.with_name("nfex-probe-dsk-1")
        if dsks:
            craft.vessel.parts.controlling = dsks[0]
            log.info("Set tug-depot control point to %s.", dsks[0].title)
        for eng in craft.vessel.parts.engines:
            if eng.part.name == "liquidEngine3.v2":
                eng.active = True
                log.info("Confirmed Pollux 1 Terrier active for depot transfer.")
        time.sleep(1.5)

        match craft.rendezvous("Hestia 1", distance_m=80.0):
            case Ok():
                pass
            case Failed(reason=msg):
                craft.hand_over(f"Rendezvous with Hestia 1 failed: {msg}")

    if mission.step("dock_hestia"):
        hestia = find_vessel_in_soi(mission.ctx, "Hestia 1", body_name="Kerbin")
        nose_port = _find_depot_nose_port(mission.ctx, craft.vessel)
        if nose_port is None:
            craft.hand_over("Could not locate Hestia Depot 1 nose Clamp-O-Tron.")
        log.info("Docking Hestia Depot 1 nose port onto Hestia 1 using Pollux 1 RCS.")
        match dock_with_target(mission.ctx, hestia, speed_limit=0.5, my_port=nose_port):
            case Ok():
                time.sleep(3.0)
            case Failed(reason=msg):
                craft.hand_over(f"Docking onto Hestia 1 failed: {msg}")

        # Safe Pollux 1 Terrier while parked on Hestia 1's aft refueling pier.
        for eng in craft.vessel.parts.engines:
            if eng.part.name == "liquidEngine3.v2" and eng.active:
                eng.active = False
                log.info("Safed Pollux 1 Terrier while parked on Hestia 1.")
        log.info("Hestia Depot 1 + Pollux 1 tug docked cleanly onto Hestia 1.")
