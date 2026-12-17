"""Iris Duna Sat — Autonomous 5,000 km Circularizer & SMA Period Trim for Detached RA-100 Relays.

Run once on each detached Iris Duna relay in a second Mission Control V5 tab while `ares_2_carrier.py`
is paused at Pe - 600 s (0 wait_for_player prompts; exits cleanly after locking the 5,000 km ring):
  1. circularize : Verify detached Iris Duna relay (abort if still attached to Kronos 1 carrier),
                   select probeStackSmall control point, arm Spark (thrust_limit 15%), deploy K2
                   solar panels, and circularize at 5,000 km Pe (or immediately if just past Pe).
  2. trim_period : Trim semi-major axis to exact 5,320.0 km (5,000.0 km circular altitude) via
                   MechJeb OperationSemiMajor if |SMA - target| > 2 km, capture photo, and log stats.
"""

from __future__ import annotations

import math
from pathlib import Path
import sys
import time
from typing import Callable

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fsw import Mission, Ok, circularize, clear_nodes, execute_next_node, set_smart_ass
from fsw.log import get_logger

log = get_logger("iris_duna_sat")

SAT_ANTENNA = "RelayAntenna100"
SAT_CORE = "probeStackSmall"
CARRIER_CORE = "restock-drone-core-375-1"
SPARK_ENGINE = "liquidEngineMini.v2"
SPARK_THRUST_LIMIT = 0.15

TARGET_ALT_KM = 5_000.0
TARGET_SMA_M = 5_320_000.0  # Duna equatorial radius 320,000 m + 5,000,000 m altitude
KERBIN_YEAR_S = 426.0 * 6.0 * 3_600.0


def _arm_relay(ctx, craft) -> None:
    """Select probeStackSmall control point, arm Spark (15% thrust limiter), and extend K2 panels."""
    cores = craft.vessel.parts.with_name(SAT_CORE)
    if not cores:
        craft.abort(f"SAFETY ABORT: Detached relay '{craft.vessel.name}' missing probe core '{SAT_CORE}'.")
    if craft.vessel.parts.controlling != cores[0]:
        craft.vessel.parts.controlling = cores[0]
        log.info("Relay control point set to %s.", cores[0].title)

    craft.vessel.type = ctx.sc.VesselType.relay
    craft.activate_engines(part_name=SPARK_ENGINE)
    for eng in craft.vessel.parts.engines:
        if eng.part.name == SPARK_ENGINE and abs(eng.thrust_limit - SPARK_THRUST_LIMIT) > 0.01:
            eng.thrust_limit = SPARK_THRUST_LIMIT
            log.info("Set %s thrust_limit = %.0f%%.", eng.part.title, SPARK_THRUST_LIMIT * 100.0)
    craft.deploy_payload(open_bays=False)


def _validate_and_execute(
    ctx,
    craft,
    label: str,
    *,
    max_dv_ms: float,
    max_wait_s: float,
    min_reserve_ms: float = 0.0,
    check_orbit: Callable[[object], str | None] | None = None,
) -> None:
    """Enforce hard pre-execution dV/UT/orbit guards, execute node, and verify zero early cancel."""
    nodes = craft.vessel.control.nodes
    if not nodes:
        clear_nodes(ctx)
        craft.abort(f"{label}: MechJeb created no maneuver node.")

    node = nodes[0]
    dv = float(node.delta_v)
    wait_s = float(node.ut - ctx.sc.ut)
    rem_dv = float(craft.remaining_dv_ms)

    if dv > max_dv_ms:
        clear_nodes(ctx)
        craft.abort(f"{label}: planned dV {dv:.1f} m/s exceeds budget {max_dv_ms:.1f} m/s.")
    if min_reserve_ms > 0.0 and rem_dv > 0.0 and dv > rem_dv - min_reserve_ms:
        clear_nodes(ctx)
        craft.abort(
            f"{label}: planned dV {dv:.1f} m/s breaches reserve "
            f"(rem {rem_dv:.0f} m/s, need {min_reserve_ms:.0f} m/s reserve)."
        )
    if wait_s < 0.0 or wait_s > max_wait_s:
        clear_nodes(ctx)
        craft.abort(
            f"{label}: planned burn wait {wait_s / 3_600.0:.2f} h "
            f"outside [0, {max_wait_s / 3_600.0:.2f} h]."
        )
    if check_orbit is not None:
        err = check_orbit(node.orbit)
        if err:
            clear_nodes(ctx)
            craft.abort(f"{label}: {err}")

    log.info(
        "%s guarded & GO: dV %.1f m/s (budget %.0f) | T-%.0f s | rem dV %.0f m/s.",
        label,
        dv,
        max_dv_ms,
        wait_s,
        rem_dv,
    )
    res = execute_next_node(ctx, wait_comms=True)
    if not isinstance(res, Ok):
        clear_nodes(ctx)
        craft.abort(f"{label} did not complete cleanly: {res}")

    rem_nodes = craft.vessel.control.nodes
    if rem_nodes and rem_nodes[0].remaining_delta_v > 5.0:
        leftover = rem_nodes[0].remaining_delta_v
        clear_nodes(ctx)
        craft.abort(f"{label} exited early with {leftover:.1f} m/s remaining on node (> 5 m/s).")

    set_smart_ass(ctx, "off")
    clear_nodes(ctx)


with Mission("Iris Duna Sat") as mission:
    craft = mission.craft()
    ctx = mission.ctx
    assert ctx is not None

    if mission.step("circularize"):
        craft.require_vessel(part_name=SAT_ANTENNA, max_crew=0)
        if craft.vessel.parts.with_name(CARRIER_CORE):
            craft.abort(
                f"SAFETY ABORT: '{craft.vessel.name}' is still attached to Ares 2 carrier ({CARRIER_CORE}) "
                "— decouple and switch focus to the detached Iris Duna relay first."
            )

        # Unconditional post-sep arming (Rule 4 — explicit probeStackSmall control, never EnginePlate5 root).
        _arm_relay(ctx, craft)
        time.sleep(1.0)

        if craft.body_name != "Duna":
            craft.abort(f"Expected Duna SOI, currently at {craft.body_name}.")
        o = craft.vessel.orbit
        pe_km = o.periapsis_altitude / 1000.0
        ap_km = o.apoapsis_altitude / 1000.0
        if pe_km < 4_500.0:
            craft.abort(f"Relay Pe is {pe_km:.1f} km (< 4,500 km — too close to Ike SOI).")

        if o.eccentricity < 0.01 and 4_850.0 <= ap_km <= 5_150.0 and 4_850.0 <= pe_km <= 5_150.0:
            log.info("Already circularized near %.0f km (%.1f x %.1f km) — skipping burn.", TARGET_ALT_KM, ap_km, pe_km)
        else:
            if o.time_to_periapsis > 0.5 * o.period and o.altitude / 1000.0 <= 5_150.0:
                log.info(
                    "Drifted slightly past Pe (alt %.1f km <= 5,150 km) — circularizing immediately (T-30 s).",
                    o.altitude / 1000.0,
                )
                clear_nodes(ctx)
                op = ctx.mj.maneuver_planner.operation_circularize
                op.time_selector.time_reference = ctx.mj.TimeReference.x_from_now
                op.time_selector.lead_time = 30.0
                op.make_nodes()
                err_msg = (op.error_message or "").strip()
                if err_msg:
                    clear_nodes(ctx)
                    craft.abort(f"Iris Duna immediate circularization failed: {err_msg}")
            elif o.time_to_periapsis > 1_800.0:
                clear_nodes(ctx)
                craft.abort(
                    f"120-deg slot protection: next Pe is in {o.time_to_periapsis / 3_600.0:.2f} h (> 30 min) "
                    f"at altitude {o.altitude / 1000.0:.1f} km — refusing to warp a full resonant orbit onto "
                    "another relay's 120-deg slot."
                )
            else:
                try:
                    circularize(ctx, time_ref="periapsis", execute=False, wait_comms=True)
                except RuntimeError as exc:
                    clear_nodes(ctx)
                    craft.abort(f"Iris Duna circularization node planning failed: {exc}")

            def _check_circ(orb) -> str | None:
                if orb.eccentricity >= 0.02:
                    return f"Planned circularization ecc={orb.eccentricity:.4f} >= 0.02."
                n_ap = orb.apoapsis_altitude / 1000.0
                n_pe = orb.periapsis_altitude / 1000.0
                if not (4_800.0 <= n_ap <= 5_200.0 and 4_800.0 <= n_pe <= 5_200.0):
                    return f"Planned orbit {n_ap:.1f} x {n_pe:.1f} km outside [4,800, 5,200] km."
                return None

            _validate_and_execute(
                ctx,
                craft,
                "Iris Duna 5,000 km circularization",
                max_dv_ms=80.0,
                max_wait_s=1_800.0,
                min_reserve_ms=50.0,
                check_orbit=_check_circ,
            )

            o = craft.vessel.orbit
            ap_km = o.apoapsis_altitude / 1000.0
            pe_km = o.periapsis_altitude / 1000.0
            if not (4_800.0 <= ap_km <= 5_200.0 and 4_800.0 <= pe_km <= 5_200.0):
                clear_nodes(ctx)
                craft.abort(f"Post-circularization orbit {ap_km:.1f} x {pe_km:.1f} km outside [4,800, 5,200] km.")

    if mission.step("trim_period"):
        craft.require_vessel(part_name=SAT_ANTENNA, max_crew=0)
        if craft.vessel.parts.with_name(CARRIER_CORE):
            craft.abort(
                f"SAFETY ABORT: '{craft.vessel.name}' is still attached to Ares 2 carrier ({CARRIER_CORE})."
            )
        if craft.body_name != "Duna":
            craft.abort(f"Expected Duna SOI for trim_period, currently at {craft.body_name}.")

        # Unconditional arming for clean --from trim_period resume.
        _arm_relay(ctx, craft)

        sma_err_m = craft.vessel.orbit.semi_major_axis - TARGET_SMA_M
        if abs(sma_err_m) > 2_000.0:
            log.info(
                "SMA offset %+.1f m (> 2,000 m) — planning MechJeb OperationSemiMajor to %.1f km.",
                sma_err_m,
                TARGET_SMA_M / 1000.0,
            )
            clear_nodes(ctx)
            op = ctx.mj.maneuver_planner.operation_semi_major
            op.new_semi_major_axis = TARGET_SMA_M
            op.time_selector.time_reference = ctx.mj.TimeReference.x_from_now
            op.time_selector.lead_time = 60.0
            op.make_nodes()
            err_msg = (op.error_message or "").strip()
            if err_msg:
                clear_nodes(ctx)
                craft.abort(f"MechJeb OperationSemiMajor failed: {err_msg}")

            def _check_sma(orb) -> str | None:
                if abs(orb.semi_major_axis - TARGET_SMA_M) > 25_000.0:
                    return f"Planned SMA {orb.semi_major_axis / 1000.0:.2f} km > 25 km off target."
                n_ap = orb.apoapsis_altitude / 1000.0
                n_pe = orb.periapsis_altitude / 1000.0
                if not (4_750.0 <= n_ap <= 5_250.0 and 4_750.0 <= n_pe <= 5_250.0):
                    return f"Planned trim orbit {n_ap:.1f} x {n_pe:.1f} km outside [4,750, 5,250] km."
                return None

            _validate_and_execute(
                ctx,
                craft,
                "Iris Duna SMA period trim",
                max_dv_ms=40.0,
                max_wait_s=3_600.0,
                min_reserve_ms=50.0,
                check_orbit=_check_sma,
            )

            post_sma_err_m = craft.vessel.orbit.semi_major_axis - TARGET_SMA_M
            if abs(post_sma_err_m) > 25_000.0:
                clear_nodes(ctx)
                craft.abort(
                    f"Post-trim SMA error {post_sma_err_m / 1000.0:+.2f} km exceeds 25 km limit."
                )
        else:
            log.info("SMA within 2 km of target (%+.1f m) — skipping SMA trim burn.", sma_err_m)

        craft.screenshot("iris_duna_online")

        v = craft.vessel
        o = v.orbit
        ap_km = o.apoapsis_altitude / 1000.0
        pe_km = o.periapsis_altitude / 1000.0
        sma_km = o.semi_major_axis / 1000.0
        inc_deg = math.degrees(o.inclination)
        period_s = o.period
        target_period_s = 2.0 * math.pi * math.sqrt((TARGET_SMA_M**3) / o.body.gravitational_parameter)
        delta_t = period_s - target_period_s
        orbits_per_10yr = (10.0 * KERBIN_YEAR_S) / target_period_s
        drift_10yr_deg = orbits_per_10yr * (delta_t / target_period_s) * 360.0

        res = v.resources
        mp = res.amount("MonoPropellant")
        mp_max = res.max("MonoPropellant")
        ec, ec_max = ctx.ec()
        sig_pct = v.comms.signal_strength * 100.0 if v.comms.can_communicate else 0.0

        log.info(
            "%s ONLINE: %.1f x %.1f km | SMA %.3f km | Inc %.2f deg | Period %.2f s "
            "(target %.2f s, dT %+.2f s, 10-yr drift %+.1f deg).",
            v.name,
            ap_km,
            pe_km,
            sma_km,
            inc_deg,
            period_s,
            target_period_s,
            delta_t,
            drift_10yr_deg,
        )
        log.info(
            "Resources & Comms: rem dV %.0f m/s | MP %.1f/%.1f | EC %.0f/%.0f | Sig %.0f%%.",
            craft.remaining_dv_ms,
            mp,
            mp_max,
            ec,
            ec_max,
            sig_pct,
        )
        if abs(delta_t) > 1.5:
            direction = "retrograde" if delta_t > 0.0 else "prograde"
            log.info(
                "Period offset %+.2f s — orient %s and gently tap RCS if sub-second ring sync is desired.",
                delta_t,
                direction,
            )
