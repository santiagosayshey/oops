"""Argus 4 — Kerbin 5-Scanner Polar SCANsat Mapper (Hyperion 1 Gen-2 Maiden Flight).

Single-vessel mission profile (Argus 4 on Hyperion 1 LV):
  1. Launch uncrewed Argus 4 on Hyperion 1 directly to 230 x 230 km @ 84 deg polar orbit
     (fairing jettison at 55 km; MechJeb Classic Ascent + polar-safe Maneuver Planner circularization).
  2. Operator separates Argus 4 (Stage 1 TD-12), switches to Hyperion 1 Stage 2 ('[' / ']'),
     runs `tools/deorbit.py` for zero-debris disposal, and switches back to Argus 4.
  3. Confirm solar panels/antennas deployed and start all 5 SCANsat scanners (M700, SCAN-R,
     VS-1, MS-1, SAR-X) to clear all 5 Kerbin SCANsat contracts passively in background.
"""

from __future__ import annotations

import math
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fsw import Mission
from fsw.log import get_logger

log = get_logger("argus_4")

TARGET_ALT_KM = 230.0
TARGET_INC_DEG = 84.0


with Mission("Argus 4") as mission:
    # 4-stage layout (bottom -> top, matching Argus 4.craft):
    #   3: hyperion_s1 (Bobcat + 2x launch clamps)
    #   2: hyperion_s2 (EP-18 + Cheetah — inserts directly to 230 km polar)
    #   1: sep         (TD-12 Decoupler)
    #   0: argus       (Spark — reserved for future trims / EOL disposal)
    craft = mission.craft(stages=["hyperion_s1", "hyperion_s2", "sep", "argus"])

    if mission.step("launch"):
        craft.require_vessel(part_name="nfex-probe-dsk-1", max_crew=0)
        if not craft.has_contract("Kerbin"):
            log.warning("No active Kerbin SCANsat contracts detected — verify Mission Control.")

        craft.set_control_from_root()
        craft.require(
            craft.launch_to_orbit(
                alt_km=TARGET_ALT_KM,
                inc_deg=TARGET_INC_DEG,
                stop_at="hyperion_s2",
                fairing_alt_km=55.0,
                deploy_panels=True,
                deploy_antennas=True,
                open_bays=False,
                countdown_s=5,
            ),
            "Launch Argus 4 to 230 km polar orbit on Hyperion 1",
        )

        if not mission.dry_run:
            log.info("Circular 230 km polar orbit achieved on Hyperion 1 Stage 2 (%.0f m/s remaining).", craft.stage_dv_ms)
            mission.wait_for_player(
                "In 230 x 230 km @ 84 deg polar orbit on Hyperion 1 Stage 2.\n"
                "  1. Press SPACE once (Stage 1) to separate Argus 4 from Hyperion 1 Stage 2.\n"
                "  2. Switch to Hyperion 1 Stage 2 ('[' / ']') and run `.venv/bin/python tools/deorbit.py` to dispose it.\n"
                "  3. Switch back to Argus 4 and press ENTER to start all 5 SCANsat scanners."
            )

    if mission.step("activate_scanners"):
        craft.require_vessel(part_name="nfex-probe-dsk-1", max_crew=0)
        craft.set_control_from_root()
        craft.deploy_payload(open_bays=False)
        craft.start_scansat()

        o = craft.vessel.orbit
        ec, ec_max = craft.ctx.ec()
        log.info(
            "Argus 4 ONLINE: %.1f x %.1f km @ %.1f deg | EC %.0f/%.0f | Reserve dV %.0f m/s.",
            o.apoapsis_altitude / 1000.0,
            o.periapsis_altitude / 1000.0,
            math.degrees(o.inclination),
            ec,
            ec_max,
            craft.remaining_dv_ms,
        )
