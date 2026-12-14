"""Orion 2 S2 Disposal — Zero-Debris Kronos 1 Stage 2 (S-IVB) Minmus Impact.

Single-vessel child script run after Apollo-style Transposition & Docking extraction:
  1. Verify active vessel is spent uncrewed Kronos 1 S2 (Vulture) with neither Athena 2 nor Phoebe 2 attached.
  2. Aim Minmus encounter periapsis to -10 km via MechJeb course correction (or direct Pe burn in Minmus SOI)
     so the spent S-IVB impacts Minmus cleanly with zero orbital debris.
"""

from __future__ import annotations

from pathlib import Path
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fsw import Mission, clear_nodes, course_correction, execute_next_node
from fsw.log import get_logger

log = get_logger("orion_2_s2_disposal")

IMPACT_PE_KM = -10.0
MAX_BURN_WAIT_S = 6.0 * 3600.0


with Mission("Orion 2 S2 Disposal") as mission:
    craft = mission.craft()
    ctx = mission.ctx
    assert ctx is not None

    if mission.step("impact_minmus"):
        craft.require_vessel(part_name="cryoengine-vulture-1", max_crew=0)
        if craft.vessel.parts.with_name("command-25-1") or craft.vessel.parts.with_name("mk2LanderCabin.v2"):
            craft.abort(
                "SAFETY ABORT: Athena 2 or Phoebe 2 is still attached to Kronos 1 S2 — "
                "complete Transposition & Docking extraction before running S2 disposal."
            )

        probes = craft.vessel.parts.with_name("probeCoreOcto2.v2")
        if probes:
            craft.vessel.parts.controlling = probes[0]
            log.info("Control point set to %s.", probes[0].title)
        craft.activate_engines(part_name="cryoengine-vulture-1")

        if craft.body_name == "Kerbin":
            nxt = craft.vessel.orbit.next_orbit
            if nxt is None or nxt.body.name != "Minmus":
                craft.hand_over(
                    "Kronos 1 S2 has no Minmus encounter — plot a manual Minmus impact or Kerbin deorbit."
                )
            else:
                pe_km = nxt.periapsis_altitude / 1000.0
                if pe_km >= 0.0:
                    log.info(
                        "Kronos 1 S2 Minmus encounter Pe = %.1f km (%.0f m/s rem) -> plotting %.1f km impact.",
                        pe_km,
                        craft.stage_dv_ms,
                        IMPACT_PE_KM,
                    )
                    ctx.sc.target_body = ctx.sc.bodies["Minmus"]
                    time.sleep(0.2)
                    try:
                        course_correction(ctx, final_pe_km=IMPACT_PE_KM, execute=False, wait_comms=True)
                    except RuntimeError as exc:
                        craft.hand_over(
                            f"MechJeb course_correction failed ({exc}) — plot a small retrograde/radial burn to set Minmus Pe < 0 km."
                        )
                    else:
                        nodes = craft.vessel.control.nodes
                        if not nodes:
                            craft.hand_over("MechJeb course_correction created no node — aim Minmus Pe < 0 km manually.")
                        elif nodes[0].time_to > MAX_BURN_WAIT_S:
                            t_h = nodes[0].time_to / 3600.0
                            dv = nodes[0].delta_v
                            clear_nodes(ctx)
                            craft.hand_over(
                                f"Planned S2 impact node is T-{t_h:.1f} h away (> 6 h, dV {dv:.1f} m/s) — "
                                "refusing to warp Orion 2 along. Nudge Minmus Pe < 0 km manually now."
                            )
                        else:
                            log.info(
                                "S2 impact trim node: dV=%.1f m/s, T-%.1f min — executing.",
                                nodes[0].delta_v,
                                nodes[0].time_to / 60.0,
                            )
                            craft.require(
                                execute_next_node(ctx, wait_comms=True),
                                "Kronos 1 S2 Minmus impact course correction",
                            )
                            clear_nodes(ctx)

                nxt = craft.vessel.orbit.next_orbit
                if nxt is None or nxt.body.name != "Minmus" or nxt.periapsis_altitude >= 0.0:
                    pred = nxt.periapsis_altitude / 1000.0 if nxt is not None else float("nan")
                    craft.hand_over(f"Expected negative Minmus Pe on Kronos 1 S2, got {pred:.1f} km.")
                else:
                    log.info(
                        "Clean Apollo S-IVB impact confirmed: Minmus Pe = %.1f km (SOI in %.1f h). "
                        "Switch back to Orion 2 and press Continue in orion_2.py.",
                        nxt.periapsis_altitude / 1000.0,
                        craft.vessel.orbit.time_to_soi_change / 3600.0,
                    )

        elif craft.body_name == "Minmus":
            if craft.vessel.orbit.periapsis_altitude >= 0.0:
                craft.require(
                    craft.change_periapsis(IMPACT_PE_KM, at="x_from_now", lead_time=30.0),
                    "Kronos 1 S2 Minmus impact burn",
                )
            pe_km = craft.vessel.orbit.periapsis_altitude / 1000.0
            if pe_km >= 0.0:
                craft.hand_over(f"Expected negative Minmus Pe on Kronos 1 S2, got {pe_km:.1f} km.")
            else:
                log.info(
                    "Clean Apollo S-IVB impact confirmed in Minmus SOI (Pe = %.1f km). "
                    "Switch back to Orion 2.",
                    pe_km,
                )
        else:
            craft.abort(f"Unexpected SOI '{craft.body_name}' for Kronos 1 S2 disposal.")
