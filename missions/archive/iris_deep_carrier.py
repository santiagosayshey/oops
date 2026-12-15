"""Iris-Deep Carrier — Kronos 1 Launch & 2:3 Resonant Deployment of 3x RA-100 Kerbin Deep-Space Relays.

Single-vessel carrier script (Rule #4: operator decouples each relay via right-click PAW and runs `iris_deep_sat.py`):
  1. Launch `Iris Deep Carrier` on Kronos 1 (LCH4/Ox) into circular 100 km equatorial LKO.
     Extend ONLY Kronos 1 Stage 2's 2x `solarPanels2` (keeping the 3 stacked relays' OX-10L panels folded).
  2. Raise Ap to 8,000 km at Pe (~809 m/s), then raise Pe to 3,926.1 km at Ap (~284 m/s) for an
     exact 2/3 resonant deployment orbit (period 56,214.7 s = 2/3 of 84,322.1 s at 8,000 km circular).
  3. On 3 consecutive Ap passes (Ap - 300 s), orient normal_plus, lock stock SAS Normal, and pause
     for operator PAW decoupling + satellite circularization in a second Mission Control V5 tab.
  4. Verify all 3 relays are detached and deorbit spent Kronos 1 Stage 2 to Pe 15 km (zero debris).
"""

from __future__ import annotations

import math
from pathlib import Path
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fsw import Mission, clear_nodes, set_smart_ass, warp_to
from fsw.log import get_logger

log = get_logger("iris_deep_carrier")

LKO_ALT_KM = 100.0
RING_ALT_KM = 8000.0
RESONANT_PE_KM = 3926.1  # Exact 2/3 resonant ellipse for 8,000 km circular Kerbin orbit (R_kerbin = 600 km)
RESONANT_PERIOD_S = 56214.7  # 2/3 of 84,322.1 s
DEORBIT_PE_KM = 15.0

CARRIER_CORE = "restock-drone-core-375-1"
SAT_CORE = "nfex-probe-chfr-1"
CARRIER_PANEL = "solarPanels2"


def _deploy_carrier_panels(vessel) -> None:
    """Extend ONLY Kronos 1 Stage 2's SP-W 3x2 solar panels without deploying stacked satellite OX-10Ls."""
    deployed = 0
    for part in vessel.parts.with_name(CARRIER_PANEL):
        sp = part.solar_panel
        if sp is not None and sp.deployable and not sp.deployed:
            sp.deployed = True
            deployed += 1
    log.info("Extended %d Kronos 1 S2 solar panel(s) (%s).", deployed, CARRIER_PANEL)


def _ensure_carrier_focus(mission: Mission, craft, context: str) -> None:
    """Loop with an operator handover if focus is not back on Iris Deep Carrier, then enforce require_vessel."""
    while not craft.vessel.parts.with_name(CARRIER_CORE):
        mission.wait_for_player(
            f"Active vessel is '{craft.vessel.name}', not Iris Deep Carrier ({context}).\n"
            "Switch focus back to Iris Deep Carrier ('[' / ']' or Map View) and press ENTER."
        )
    craft.require_vessel(part_name=CARRIER_CORE, max_crew=0)


with Mission("Iris-Deep Carrier") as mission:
    # 5-stage layout (bottom -> top, matching Iris Deep Carrier.craft):
    #   4: s1   (Manatee + clamps)
    #   3: s2   (EnginePlate3 + Vulture LCH4/Ox carrier stage)
    #   2: sat3 (top TD-06 decoupler — trigger via PAW, never press SPACE)
    #   1: sat2 (mid TD-06 decoupler — trigger via PAW)
    #   0: sat1 (bottom TD-06 decoupler — trigger via PAW)
    craft = mission.craft(stages=["s1", "s2", "sat3", "sat2", "sat1"])
    ctx = mission.ctx
    assert ctx is not None

    if mission.step("launch"):
        craft.require_vessel(part_name=CARRIER_CORE, max_crew=0)
        craft.require(
            craft.launch_to_orbit(
                alt_km=LKO_ALT_KM,
                inc_deg=0.0,
                stop_at="s2",
                fairing_alt_km=55.0,
                les_alt_km=None,
                deploy_panels=False,
                deploy_antennas=False,
            ),
            "Launch Iris Deep Carrier to 100 km LKO",
        )
        if not mission.dry_run:
            _deploy_carrier_panels(craft.vessel)
            log.info("Kronos 1 S2 in 100 km LKO with %.0f m/s vac dV remaining.", craft.stage_dv_ms)

    if mission.step("resonant_orbit"):
        craft.require_vessel(part_name=CARRIER_CORE, max_crew=0)
        _deploy_carrier_panels(craft.vessel)

        if craft.vessel.orbit.apoapsis_altitude / 1000.0 < RING_ALT_KM - 200.0:
            craft.require(craft.change_apoapsis(RING_ALT_KM, at="periapsis"), "Raise Ap to 8,000 km")

        if abs(craft.vessel.orbit.periapsis_altitude / 1000.0 - RESONANT_PE_KM) > 50.0:
            craft.require(
                craft.change_periapsis(RESONANT_PE_KM, at="apoapsis"),
                "Insert 2/3 resonant orbit (8,000 x 3,926.1 km)",
            )
        clear_nodes(ctx)

        o = craft.vessel.orbit
        log.info(
            "Resonant orbit locked: %.1f x %.1f km, Inc %.2f deg, Period %.1f s (target %.1f s, delta %+.1f s) | "
            "S2 rem dV %.0f m/s.",
            o.apoapsis_altitude / 1000.0,
            o.periapsis_altitude / 1000.0,
            math.degrees(o.inclination),
            o.period,
            RESONANT_PERIOD_S,
            o.period - RESONANT_PERIOD_S,
            craft.stage_dv_ms,
        )

    last_drop_ut: float | None = None

    def _deploy_sat(idx: int) -> None:
        global last_drop_ut
        craft.require_vessel(part_name=CARRIER_CORE, max_crew=0)

        o = craft.vessel.orbit
        if last_drop_ut is not None and (ctx.sc.ut - last_drop_ut) < 0.25 * o.period and o.time_to_apoapsis < 600.0:
            warp_to(
                ctx,
                ctx.sc.ut + o.time_to_apoapsis + 120.0,
                lead_s=0.0,
                label=f"clear prior Ap before Sat {idx}",
            )

        t_ap = craft.vessel.orbit.time_to_apoapsis
        if t_ap < 240.0:
            warp_to(ctx, ctx.sc.ut + t_ap + 120.0, lead_s=0.0, label=f"past close Ap before Sat {idx}")
            t_ap = craft.vessel.orbit.time_to_apoapsis
        if t_ap >= 360.0:
            warp_to(ctx, ctx.sc.ut + t_ap, lead_s=300.0, label=f"Sat {idx} Ap")

        ctx.wait_for_comms()
        set_smart_ass(ctx, "normal_plus")
        time.sleep(15.0)
        set_smart_ass(ctx, "off")
        craft.vessel.control.sas = True
        time.sleep(0.2)
        craft.vessel.control.sas_mode = ctx.sc.SASMode.normal
        last_drop_ut = ctx.sc.ut

        mission.wait_for_player(
            f"At 8,000 km Ap - {craft.vessel.orbit.time_to_apoapsis:.0f}s (normal_plus, SAS Normal) for Iris-Deep {idx}:\n"
            "  1. Right-click the topmost remaining TD-06 Decoupler -> Decouple.\n"
            f"  2. Switch focus ('[' / ']') to the detached Iris-Deep relay (use RCS gently to slide clear of the "
            f"interstage truss on Sats 2 & 3; optionally rename to 'Iris-Deep {idx}').\n"
            "  3. Run `iris_deep_sat.py` (in a second Mission Control V5 tab) to circularize into 8,000 x 8,000 km.\n"
            "  4. Switch focus back to Iris Deep Carrier and press Continue (ENTER)."
        )
        _ensure_carrier_focus(mission, craft, f"after Sat {idx} release")

    if mission.step("deploy_sat_1"):
        _deploy_sat(1)

    if mission.step("deploy_sat_2"):
        _deploy_sat(2)

    if mission.step("deploy_sat_3"):
        _deploy_sat(3)

    if mission.step("deorbit_carrier"):
        craft.require_vessel(part_name=CARRIER_CORE, max_crew=0)

        while craft.vessel.parts.with_name(SAT_CORE):
            remaining = len(craft.vessel.parts.with_name(SAT_CORE))
            mission.wait_for_player(
                f"SAFETY HOLD: {remaining} Iris-Deep satellite(s) still attached to Iris Deep Carrier.\n"
                "Detach and deploy all remaining relays before deorbiting the carrier, switch back to "
                "Iris Deep Carrier, and press ENTER."
            )
            _ensure_carrier_focus(mission, craft, "before carrier deorbit")

        log.info(
            "All 3 relays detached. Deorbiting Kronos 1 S2 to Pe %.1f km (rem dV %.0f m/s).",
            DEORBIT_PE_KM,
            craft.stage_dv_ms,
        )
        craft.require(
            craft.change_periapsis(DEORBIT_PE_KM, at="x_from_now", lead_time=45.0),
            "Deorbit Kronos 1 S2 to Pe 15 km",
        )
        set_smart_ass(ctx, "off")
        clear_nodes(ctx)

        pe_km = craft.vessel.orbit.periapsis_altitude / 1000.0
        if pe_km < 22.0:
            log.info("Kronos 1 S2 deorbit confirmed: Pe %.1f km (< 22 km auto-delete) — zero orbital debris.", pe_km)
        else:
            log.warning(
                "Kronos 1 S2 Pe is %.1f km (>= 22 km); burn additional retrograde manually so on-rails auto-delete triggers.",
                pe_km,
            )
