"""Argus-Minmus Polar SCANsat Mapper — run after decoupling from Cadmus-Minmus in 400 x 80 km @ 85 deg."""

from __future__ import annotations

import math
from pathlib import Path
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fsw import Mission, clear_nodes, set_smart_ass
from fsw.log import get_logger

log = get_logger("argus_minmus")

MAPPER_ALT_KM = 80.0


with Mission("Argus-Minmus") as mission:
    craft = mission.craft()
    ctx = mission.ctx
    assert ctx is not None

    if mission.step("circularize_and_scan"):
        craft.require_vessel(part_name="SurveyScanner", max_crew=0)
        v = craft.vessel
        if v.parts.with_name("service-tank-25"):
            craft.abort(f"SAFETY ABORT: '{v.name}' is still attached to Cadmus-Minmus — switch to detached Argus-Minmus.")

        v.name = "Argus-Minmus"
        v.type = ctx.sc.VesselType.probe

        craft.set_control_from_root()
        log.info("Drifting 10 s clear of carrier truss before deploying OX-10L panels and DTS-M1.")
        time.sleep(10.0)
        craft.deploy_payload(open_bays=False)
        craft.activate_engines()
        time.sleep(1.0)

        if craft.vessel.orbit.apoapsis_altitude / 1000.0 > MAPPER_ALT_KM + 15.0:
            craft.require(craft.circularize(at="periapsis"), "Argus-Minmus 80 km polar circularization")

        set_smart_ass(ctx, "off")
        clear_nodes(ctx)
        craft.start_scansat()

        o = craft.vessel.orbit
        ec, ec_max = ctx.ec()
        log.info(
            "Argus-Minmus ONLINE: %.1f x %.1f km @ %.1f deg | EC %.0f/%.0f | Reserve dV %.0f m/s.",
            o.apoapsis_altitude / 1000.0,
            o.periapsis_altitude / 1000.0,
            math.degrees(o.inclination),
            ec,
            ec_max,
            craft.remaining_dv_ms,
        )
