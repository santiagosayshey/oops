"""Iris-Minmus Relay Circularizer — run once on each detached RA-2 relay (Iris-Minmus 1 / 2 / 3)."""

from __future__ import annotations

import math
from pathlib import Path
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fsw import Mission, clear_nodes, set_smart_ass
from fsw.log import get_logger

log = get_logger("iris_minmus_sat")


def _next_relay_name(sc) -> str:
    existing = {v.name for v in sc.vessels if v.orbit.body.name == "Minmus"}
    for idx in (1, 2, 3):
        cand = f"Iris-Minmus {idx}"
        if cand not in existing:
            return cand
    return "Iris-Minmus Relay"


with Mission("Iris-Minmus Sat") as mission:
    craft = mission.craft()
    ctx = mission.ctx
    assert ctx is not None

    if mission.step("circularize_relay"):
        craft.require_vessel(part_name="RelayAntenna5", max_crew=0)
        v = craft.vessel
        if v.parts.with_name("service-tank-25") or v.parts.with_name("SurveyScanner"):
            craft.abort(f"SAFETY ABORT: '{v.name}' is still attached to the carrier/mapper — switch to a detached relay.")

        if not v.name.startswith("Iris-Minmus"):
            v.name = _next_relay_name(ctx.sc)
        v.type = ctx.sc.VesselType.relay
        relay_name = v.name

        craft.set_control_from_root()
        time.sleep(3.0)
        craft.deploy_payload(open_bays=False)
        craft.activate_engines()
        time.sleep(1.0)

        craft.require(craft.circularize(at="apoapsis"), f"{relay_name} 400 km circularization")
        set_smart_ass(ctx, "off")
        clear_nodes(ctx)

        o = craft.vessel.orbit
        log.info(
            "%s ONLINE: %.1f x %.1f km, Inc %.2f deg, Period %.2f h (rem dV %.0f m/s).",
            relay_name,
            o.apoapsis_altitude / 1000.0,
            o.periapsis_altitude / 1000.0,
            math.degrees(o.inclination),
            o.period / 3600.0,
            craft.stage_dv_ms,
        )
