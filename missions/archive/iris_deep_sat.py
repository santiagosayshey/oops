"""Iris-Deep Sat — Circularizer & Constellation Verification for Detached 8,000 km RA-100 Relays.

Run once on each detached Iris-Deep relay (in a second Mission Control V5 tab while `iris_deep_carrier.py`
is paused at Ap - 240 s):
  1. Verify active vessel is a detached Iris-Deep relay (not attached to Kronos 1 carrier).
  2. Set root control point, arm Spark engine unconditionally (without touching staging), extend 2x OX-10L
     solar panels (keeping all G-01L hinges and M-06 servos locked), and circularize at 8,000 km Ap (~109 m/s).
  3. Log final orbit, exact period vs 84,322.1 s, 10-year phase drift estimate, remaining dV/MP/EC, and CommNet.
"""

from __future__ import annotations

import math
from pathlib import Path
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fsw import Mission, clear_nodes, set_smart_ass
from fsw.log import get_logger

log = get_logger("iris_deep_sat")

SAT_CORE = "nfex-probe-chfr-1"
CARRIER_CORE = "restock-drone-core-375-1"
TARGET_ALT_KM = 8000.0
TARGET_PERIOD_S = 84322.1  # Exact circular orbital period at 8,000 km altitude around Kerbin
KERBIN_YEAR_S = 426.0 * 6.0 * 3600.0  # 9,201,600 s per Kerbin year


with Mission("Iris-Deep Sat") as mission:
    craft = mission.craft()
    ctx = mission.ctx
    assert ctx is not None

    if mission.step("circularize"):
        craft.require_vessel(part_name=SAT_CORE, max_crew=0)
        if craft.vessel.parts.with_name(CARRIER_CORE):
            craft.abort(
                f"SAFETY ABORT: '{craft.vessel.name}' is still attached to Kronos 1 carrier ({CARRIER_CORE}) "
                "— decouple and switch focus to the detached Iris-Deep relay first."
            )

        craft.vessel.type = ctx.sc.VesselType.relay
        cores = craft.vessel.parts.with_name(SAT_CORE)
        if cores and craft.vessel.parts.controlling != cores[0]:
            craft.vessel.parts.controlling = cores[0]
        craft.activate_engines()
        craft.deploy_payload()
        time.sleep(1.0)

        o = craft.vessel.orbit
        if abs(o.periapsis_altitude / 1000.0 - TARGET_ALT_KM) > 100.0:
            t_ap = o.time_to_apoapsis
            if t_ap > 900.0:
                past_ap = o.period - t_ap
                craft.hand_over(
                    f"Already {past_ap:.0f} s past Ap (next Ap in {t_ap / 3600.0:.1f} h) — do NOT let MechJeb "
                    "autowarp a full 15.6 h orbit or two relays will share the same 120 deg slot. "
                    "Burn ~109 m/s prograde manually now to circularize at ~8,000 km, then press ENTER to verify."
                )
            else:
                craft.require(craft.circularize(at="apoapsis"), f"Circularize at {TARGET_ALT_KM:,.0f} km")
        else:
            log.info("Already circularized near %.0f km — skipping burn.", TARGET_ALT_KM)
        set_smart_ass(ctx, "off")
        clear_nodes(ctx)

    if mission.step("verify_orbit"):
        craft.require_vessel(part_name=SAT_CORE, max_crew=0)
        v = craft.vessel
        o = v.orbit
        ap_km = o.apoapsis_altitude / 1000.0
        pe_km = o.periapsis_altitude / 1000.0
        inc_deg = math.degrees(o.inclination)
        period_s = o.period
        delta_t = period_s - TARGET_PERIOD_S
        orbits_per_10yr = (10.0 * KERBIN_YEAR_S) / TARGET_PERIOD_S
        drift_10yr_deg = orbits_per_10yr * (delta_t / TARGET_PERIOD_S) * 360.0

        res = v.resources
        mp = res.amount("MonoPropellant")
        mp_max = res.max("MonoPropellant")
        ec, ec_max = ctx.ec()
        sig_pct = v.comms.signal_strength * 100.0 if v.comms.can_communicate else 0.0

        log.info(
            "%s ONLINE: %.1f x %.1f km, Inc %.2f deg | Period %.2f s (target %.1f s, dT %+.2f s, 10-yr drift %+.1f deg).",
            v.name,
            ap_km,
            pe_km,
            inc_deg,
            period_s,
            TARGET_PERIOD_S,
            delta_t,
            drift_10yr_deg,
        )
        log.info(
            "Resources & Comms: rem dV %.0f m/s | MP %.1f/%.1f | EC %.0f/%.0f | Sig %.0f%%.",
            craft.stage_dv_ms,
            mp,
            mp_max,
            ec,
            ec_max,
            sig_pct,
        )

        if abs(delta_t) > 1.5:
            direction = "retrograde" if delta_t > 0.0 else "prograde"
            state = "too slow (period long)" if delta_t > 0.0 else "too fast (period short)"
            log.info(
                "Period offset is %+.2f s (%s) — orient %s and gently tap RCS if you want sub-second period sync.",
                delta_t,
                state,
                direction,
            )
