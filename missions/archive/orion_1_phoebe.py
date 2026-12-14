"""Orion 1 Phoebe — Autonomous Uncrewed Phoebe 1 Minmus Landing, Dual Science, Ascent & LOR Dock.

Single-vessel child script run after operator undocks Phoebe 1 from Orion 1 in 25 km polar Minmus orbit:
  1. Prepare descent: verify uncrewed Phoebe 1 solo, control from Mk2 Lander Can, deploy 4x SP-L + DTS-M1,
     ensure Spark is inactive, and arm Descent Terrier.
  2. Autonomous sunlit flat-site landing on Minmus (excluding Lesser Flats already visited by Vigilance 1).
  3. Dual-stack surface science collection: run 2x passes of SC-9001R (MATERIALS), Mystery Goo, GRAVMAX,
     Seismic, and Thermometer into Phoebe 1's 2x ScienceBox on the Ascent Stage (Copy #1 for Hestia 1 lab,
     Copy #2 for Kerbin recovery).
  4. Control-before-decouple (Mk2 Lander Can) -> explicit EP-18 (EnginePlate1p5) separation -> arm Spark ->
     polar Minmus liftoff matching Orion 1's 85 deg orbital plane -> 25 km circular orbit.
  5. Minmus LOR rendezvous (50 m) & hard-dock with Orion 1 -> operator science transfer into Athena 2's
     2x ScienceBox & manual undock of Phoebe 1 Ascent Stage.
  6. Zero-debris impact disposal of Phoebe 1 Ascent Stage (Pe -5 km).
"""

from __future__ import annotations

import math
from pathlib import Path
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fsw import (
    BAROMETER,
    GOO,
    GRAVIOLI,
    KEEP,
    MATERIALS,
    Mission,
    SEISMOMETER,
    THERMOMETER,
    find_vessel_in_soi,
)
from fsw.log import get_logger

log = get_logger("orion_1_phoebe")

ORION_QUERY = "Orion 1"
MINMUS_ORBIT_KM = 25.0
IMPACT_PE_KM = -5.0

SURFACE_EXPS = (MATERIALS, GOO, GRAVIOLI, SEISMOMETER, THERMOMETER, BAROMETER)


def _collect_dual_surface_science(craft) -> None:
    """Collect two complete Minmus surface science stacks into Phoebe 1's 2x ScienceBox on the Ascent Stage."""

    def _trigger_box(part) -> bool:
        for mod in part.modules:
            if mod.name != "ModuleScienceContainer":
                continue
            for act in mod.action_list:
                if "collect" in act.gui_name.lower() or "collect" in act.name.lower():
                    try:
                        act.activated = True
                        time.sleep(0.4)
                        return True
                    except Exception as exc:
                        log.warning("CollectAllAction failed on %s: %s", part.title, exc)
            for ev in mod.event_list:
                if "collect" in ev.gui_name.lower() or "collect" in ev.name.lower():
                    try:
                        ev.trigger()
                        time.sleep(0.4)
                        return True
                    except Exception as exc:
                        log.warning("CollectAllEvent failed on %s: %s", part.title, exc)
        return False

    def _box_counts(boxes: list) -> str:
        out = []
        for idx, box in enumerate(boxes, start=1):
            val = "?"
            for mod in box.modules:
                if mod.name == "ModuleScienceContainer":
                    for fld in mod.field_list:
                        if "data" in fld.gui_name.lower() or "stored" in fld.gui_name.lower():
                            val = str(fld.value)
                            break
            out.append(f"Phoebe-ESU#{idx}={val}")
        return " | ".join(out)

    boxes = [p for p in craft.vessel.parts.all if p.name == "ScienceBox"]
    if len(boxes) < 2:
        log.warning("Expected 2x ScienceBox on Phoebe 1 (found %d); collecting single stack.", len(boxes))

    # Pass 1: SC-9001R #1 + Goo #1 + reusable GRAVMAX/Seismic/Thermometer -> ScienceBox #1.
    craft.do_science(experiments=SURFACE_EXPS, on_data=KEEP, force=True, one_per_type=True)
    if boxes:
        _trigger_box(boxes[0])

    # Pass 2: fresh SC-9001R #2 + Goo #2 + reusable GRAVMAX/Seismic/Thermometer -> ScienceBox #2.
    # Re-triggering ScienceBox #1 handles KSP's quirk where CollectAll on ESU #2 pulls from ESU #1 first.
    if len(boxes) >= 2:
        craft.do_science(experiments=SURFACE_EXPS, on_data=KEEP, force=True, one_per_type=True)
        _trigger_box(boxes[1])
        _trigger_box(boxes[0])

    log.info("Dual-copy Minmus surface science collected on %s (%s).", craft.vessel.biome, _box_counts(boxes))


def _polar_launch_heading(ctx, target_name: str = ORION_QUERY) -> float:
    """Compute northbound/southbound polar liftoff heading matching target's orbital inclination & hemisphere pass."""
    try:
        target = find_vessel_in_soi(ctx, target_name, body_name="Minmus")
    except RuntimeError as exc:
        log.warning("Could not find '%s' in Minmus SOI (%s) — defaulting liftoff heading to 5.0 deg.", target_name, exc)
        return 5.0

    body = ctx.vessel.orbit.body
    non_rot = body.non_rotating_reference_frame
    r_me = ctx.vessel.position(non_rot)

    best_ta = 0
    best_dot = -1e30
    for ta_deg in range(0, 360, 5):
        pos = target.orbit.position_at_true_anomaly(math.radians(ta_deg), non_rot)
        dot = r_me[0] * pos[0] + r_me[1] * pos[1] + r_me[2] * pos[2]
        if dot > best_dot:
            best_dot = dot
            best_ta = ta_deg

    p_now = target.orbit.position_at_true_anomaly(math.radians(best_ta), non_rot)
    p_next = target.orbit.position_at_true_anomaly(math.radians((best_ta + 2) % 360), non_rot)
    northbound = body.latitude_at_position(p_next, non_rot) >= body.latitude_at_position(p_now, non_rot)
    inc_deg = math.degrees(target.orbit.inclination)

    if inc_deg <= 90.0:
        heading = max(0.0, 90.0 - inc_deg) if northbound else min(180.0, 90.0 + inc_deg)
    else:
        delta = 180.0 - inc_deg
        heading = (270.0 + delta) % 360.0 if northbound else (270.0 - delta) % 360.0

    log.info(
        "Target '%s' inc=%.1f deg (%s on our hemisphere) -> Minmus liftoff heading %.1f deg.",
        target.name,
        inc_deg,
        "northbound" if northbound else "southbound",
        heading,
    )
    return heading


with Mission("Orion 1 Phoebe") as mission:
    craft = mission.craft()
    ctx = mission.ctx
    assert ctx is not None

    if mission.step("prepare_descent"):
        craft.require_vessel(part_name="mk2LanderCabin.v2", max_crew=0)
        if craft.vessel.parts.with_name("command-25-1"):
            craft.abort("Phoebe 1 is still docked to Athena 2 — undock via PAW and switch focus to Phoebe 1 first.")

        cabins = craft.vessel.parts.with_name("mk2LanderCabin.v2")
        craft.vessel.parts.controlling = cabins[0]
        craft.deploy_payload(open_bays=False)
        for eng in craft.vessel.parts.engines:
            if eng.part.name == "liquidEngineMini.v2" and eng.active:
                eng.active = False
        craft.activate_engines(part_name="liquidEngine3.v2")
        log.info("Phoebe 1 Descent Stage armed (Terrier %.0f m/s dV).", craft.stage_dv_ms)

    if mission.step("land_minmus"):
        craft.require_vessel(part_name="mk2LanderCabin.v2", max_crew=0)
        if craft.vessel.parts.with_name("command-25-1"):
            craft.abort("Phoebe 1 is still docked to Athena 2 — undock before landing.")
        if craft.body_name != "Minmus":
            craft.abort(f"Expected Minmus SOI for landing, currently at {craft.body_name}.")

        cabins = craft.vessel.parts.with_name("mk2LanderCabin.v2")
        craft.vessel.parts.controlling = cabins[0]
        craft.deploy_payload(open_bays=False)
        for eng in craft.vessel.parts.engines:
            if eng.part.name == "liquidEngineMini.v2" and eng.active:
                eng.active = False
        craft.activate_engines(part_name="liquidEngine3.v2")

        craft.require(
            craft.land(exclude_biomes=("Lesser Flats",), daylight="prefer", touchdown_speed=0.5, use_rcs=False),
            "Phoebe 1 autonomous Minmus landing",
        )
        craft.screenshot("phoebe_1_minmus_landed")
        log.info("Phoebe 1 landed upright on Minmus (%s).", craft.vessel.biome)

    if mission.step("surface_science"):
        craft.require_vessel(part_name="mk2LanderCabin.v2", max_crew=0)
        _collect_dual_surface_science(craft)

    if mission.step("ascent_liftoff"):
        craft.require_vessel(part_name="mk2LanderCabin.v2", max_crew=0)
        if craft.body_name != "Minmus":
            craft.abort(f"Expected Minmus surface for ascent liftoff, currently at {craft.body_name}.")

        # Compute polar liftoff heading BEFORE decoupling EP-18 (avoid 72 RPCs while drifting unpowered in 0.05 g).
        heading_deg = _polar_launch_heading(ctx, ORION_QUERY)

        # Control-before-decouple (Rule 4): lock Mk2 Lander Can on the retained Ascent Stage before EP-18 sep.
        cabins = craft.vessel.parts.with_name("mk2LanderCabin.v2")
        craft.vessel.parts.controlling = cabins[0]
        craft.vessel.control.throttle = 0.0

        for eng in craft.vessel.parts.engines:
            if eng.part.name == "liquidEngine3.v2" and eng.active:
                eng.active = False

        # Explicit EP-18 decouple by part name (immune to KSP post-undock stage renumbering).
        for ep in craft.vessel.parts.with_name("EnginePlate1p5"):
            if ep.decoupler is not None and not ep.decoupler.decoupled:
                log.info("Separating Phoebe 1 Descent Stage via %s.", ep.title)
                ep.decoupler.decouple()
                time.sleep(0.2)

        # Unconditional post-sep arming (Rule 4): always re-select control point and arm Spark outside guards.
        cabins = craft.vessel.parts.with_name("mk2LanderCabin.v2")
        craft.vessel.parts.controlling = cabins[0]
        craft.activate_engines(part_name="liquidEngineMini.v2")
        log.info("Phoebe 1 Ascent Stage armed (Spark %.0f m/s dV).", craft.stage_dv_ms)

        craft.require(
            craft.liftoff_to_orbit(alt_km=MINMUS_ORBIT_KM, heading_deg=heading_deg),
            "Phoebe 1 polar Minmus liftoff to 25 km orbit",
        )
        log.info(
            "Phoebe 1 Ascent Stage in %.1f x %.1f km Minmus orbit (%.0f m/s dV rem).",
            craft.vessel.orbit.apoapsis_altitude / 1000.0,
            craft.vessel.orbit.periapsis_altitude / 1000.0,
            craft.stage_dv_ms,
        )

    if mission.step("lor_dock"):
        craft.require_vessel(part_name="mk2LanderCabin.v2", max_crew=0)
        if craft.body_name != "Minmus":
            craft.abort(f"Expected Minmus orbit for LOR docking, currently at {craft.body_name}.")

        cabins = craft.vessel.parts.with_name("mk2LanderCabin.v2")
        craft.vessel.parts.controlling = cabins[0]
        craft.activate_engines(part_name="liquidEngineMini.v2")

        # MechJeb Rendezvous Autopilot automatically aligns orbital planes with target vessel Orion 1.
        craft.require(
            craft.rendezvous(ORION_QUERY, body="Minmus", distance_m=50.0),
            "Minmus LOR rendezvous with Orion 1",
        )
        craft.require(
            craft.dock_with(ORION_QUERY, body="Minmus", speed_limit=0.35),
            "Minmus LOR hard-dock Phoebe 1 with Orion 1",
        )
        time.sleep(2.0)
        craft.screenshot("phoebe_1_minmus_lor_dock")

        if not mission.dry_run:
            mission.disarm_all()
            mission.wait_for_player(
                "Phoebe 1 Ascent Stage hard-docked to Orion 1 in Minmus orbit:\n"
                "  1. Trigger 'Collect All' on Athena 2's ScienceBox #1 and #2 (or transfer surface science\n"
                "     from Phoebe 1's 2x ScienceBox into Athena 2's 2x ScienceBox above HeatShield2).\n"
                "  2. Undock Phoebe 1 Ascent Stage via PAW, switch focus to Phoebe 1 ('[' / ']'), and\n"
                "     back 30-50 m clear of Orion 1 on RCS.\n"
                "  3. Press ENTER to burn Phoebe 1 Ascent Stage onto a zero-debris Minmus impact (Pe -5 km)."
            )

    if mission.step("impact_disposal"):
        craft.require_vessel(part_name="mk2LanderCabin.v2", max_crew=0)
        if craft.vessel.parts.with_name("command-25-1"):
            craft.abort(
                "SAFETY ABORT: Phoebe 1 is still docked to Athena 2 — undock and switch focus to Phoebe 1 first."
            )
        if craft.body_name != "Minmus":
            craft.abort(f"Expected Minmus orbit for impact disposal, currently at {craft.body_name}.")

        cabins = craft.vessel.parts.with_name("mk2LanderCabin.v2")
        craft.vessel.parts.controlling = cabins[0]
        craft.activate_engines(part_name="liquidEngineMini.v2")

        if craft.vessel.orbit.periapsis_altitude >= 0.0:
            craft.require(
                craft.change_periapsis(IMPACT_PE_KM, at="x_from_now", lead_time=30.0),
                "Phoebe 1 Ascent Stage Minmus impact burn",
            )

        pe_km = craft.vessel.orbit.periapsis_altitude / 1000.0
        if pe_km >= 0.0:
            craft.hand_over(f"Expected negative Minmus Pe on Phoebe 1 Ascent Stage, got {pe_km:.1f} km.")
        else:
            log.info(
                "Phoebe 1 Ascent Stage on clean Minmus impact trajectory (Pe = %.1f km). "
                "Switch focus back to Orion 1 and press ENTER in orion_1.py for Minmus return.",
                pe_km,
            )
