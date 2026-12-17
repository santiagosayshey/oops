"""Ares 2 Recovery — Suborbital Duna Rescue into Ike-Free, Kerbin-Visible 5,000 x 1,438 km Orbit.

Self-contained recovery script (0 wait_for_player handovers, zero fsw/ edits) for Ares 2:
  1. circularize_1438       : Circularize at ~1,438 km Ap (~220 m/s, strictly below Ike's
                              1,734 km SOI floor), with immediate x_from_now=20 s fallback if
                              within <90 s of Ap or slightly past Ap.
  2. raise_ap_5000_sideways : Find the earliest Ike-free quadrature burn (±90 deg from the
                              Duna -> Kerbin vector so both Pe and Ap stay in Kerbin LOS) and
                              raise Ap to 5,000 km ready for `ares_2_carrier --from deploy_argus`.
"""

from __future__ import annotations

import math
from pathlib import Path
import sys
import time
from typing import Callable

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fsw import (
    Mission,
    Ok,
    change_apoapsis,
    circularize,
    clear_nodes,
    execute_next_node,
    set_smart_ass,
)
from fsw.log import get_logger

log = get_logger("ares_2_recovery")

CARRIER_CORE = "restock-drone-core-375-1"
S2_ENGINE = "cryoengine-vulture-1"
MIN_LCH4_RESERVE = 1_000.0
TARGET_AP_KM = 5_000.0


def _quadrature_candidates_s(vessel, duna, kerbin) -> list[float]:
    """Return up to 10 ascending lead times (s >= 180) at ±90 deg from Duna -> Kerbin in the orbital plane."""
    rf = duna.non_rotating_reference_frame
    k_pos = kerbin.position(rf)
    v_pos = vessel.position(rf)
    v_vel = vessel.velocity(rf)

    r_norm = math.sqrt(v_pos[0] ** 2 + v_pos[1] ** 2 + v_pos[2] ** 2)
    h_vec = (
        v_pos[1] * v_vel[2] - v_pos[2] * v_vel[1],
        v_pos[2] * v_vel[0] - v_pos[0] * v_vel[2],
        v_pos[0] * v_vel[1] - v_pos[1] * v_vel[0],
    )
    h_norm = math.sqrt(h_vec[0] ** 2 + h_vec[1] ** 2 + h_vec[2] ** 2)
    if r_norm < 1e-6 or h_norm < 1e-6:
        raise RuntimeError("Degenerate orbital state vector while computing quadrature burn times.")

    r_hat = (v_pos[0] / r_norm, v_pos[1] / r_norm, v_pos[2] / r_norm)
    h_hat = (h_vec[0] / h_norm, h_vec[1] / h_norm, h_vec[2] / h_norm)
    t_hat = (
        h_hat[1] * r_hat[2] - h_hat[2] * r_hat[1],
        h_hat[2] * r_hat[0] - h_hat[0] * r_hat[2],
        h_hat[0] * r_hat[1] - h_hat[1] * r_hat[0],
    )

    k_r = k_pos[0] * r_hat[0] + k_pos[1] * r_hat[1] + k_pos[2] * r_hat[2]
    k_t = k_pos[0] * t_hat[0] + k_pos[1] * t_hat[1] + k_pos[2] * t_hat[2]
    alpha_k = math.atan2(k_t, k_r)

    two_pi = 2.0 * math.pi
    ang_plus = (alpha_k + 0.5 * math.pi) % two_pi
    ang_minus = (alpha_k - 0.5 * math.pi) % two_pi
    period = float(vessel.orbit.period)

    raw_dts: list[float] = []
    for k in range(5):
        for ang in (ang_plus, ang_minus):
            dt = (ang / two_pi) * period + k * period
            if dt >= 180.0:
                raw_dts.append(dt)
    raw_dts.sort()
    return raw_dts[:10]


def _validate_and_execute(
    ctx,
    craft,
    label: str,
    *,
    max_dv_ms: float,
    max_wait_s: float,
    check_orbit: Callable[[object], str | None] | None = None,
) -> None:
    """Enforce LqdMethane reserve + pre-execution dV/UT/orbit guards, execute node, verify zero early cancel."""
    lch4 = float(craft.vessel.resources.amount("LqdMethane"))
    if lch4 < MIN_LCH4_RESERVE:
        clear_nodes(ctx)
        craft.abort(
            f"{label}: insufficient LqdMethane ({lch4:.0f} < {MIN_LCH4_RESERVE:.0f} reserve)."
        )

    nodes = craft.vessel.control.nodes
    if not nodes:
        clear_nodes(ctx)
        craft.abort(f"{label}: MechJeb created no maneuver node.")

    node = nodes[0]
    dv = float(node.delta_v)
    wait_s = float(node.ut - ctx.sc.ut)

    if dv > max_dv_ms:
        clear_nodes(ctx)
        craft.abort(f"{label}: planned dV {dv:.1f} m/s exceeds budget {max_dv_ms:.1f} m/s.")
    if wait_s < 0.0 or wait_s > max_wait_s:
        clear_nodes(ctx)
        craft.abort(
            f"{label}: planned burn wait {wait_s / 3_600.0:.2f} h "
            f"outside [0, {max_wait_s / 3_600.0:.1f} h]."
        )
    if check_orbit is not None:
        err = check_orbit(node.orbit)
        if err:
            clear_nodes(ctx)
            craft.abort(f"{label}: {err}")

    log.info(
        "%s guarded & GO: dV %.1f m/s (budget %.0f) | T-%.1f min | LqdMethane %.0f | KER S2 dV %.0f m/s.",
        label,
        dv,
        max_dv_ms,
        wait_s / 60.0,
        lch4,
        craft.stage_dv_ms,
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


with Mission("Ares 2 Recovery") as mission:
    craft = mission.craft(stages=["s1", "s2", "payload"])
    ctx = mission.ctx
    assert ctx is not None

    if mission.step("circularize_1438"):
        craft.require_vessel(part_name=CARRIER_CORE, max_crew=0)
        craft.set_control_from_root()
        craft.activate_engines(part_name=S2_ENGINE)

        if craft.body_name != "Duna":
            craft.abort(f"Expected Duna SOI for circularize_1438, currently at {craft.body_name}.")

        o = craft.vessel.orbit
        ap_km = o.apoapsis_altitude / 1000.0
        pe_km = o.periapsis_altitude / 1000.0

        # If a manual save lifted Ap > 1,550 km with Pe still low (>= 70 km), pull Ap back to 1,400 km
        # at Kerbin-facing Pe first so circularization stays cleanly <= 1,550 km (below Ike & Argus plane budget).
        if ap_km > 1_550.0 and pe_km < 1_150.0 and pe_km >= 70.0:
            log.info(
                "Ap %.1f km > 1,550 km with Pe %.1f km — lowering Ap -> 1,400 km at Pe first.",
                ap_km,
                pe_km,
            )
            try:
                change_apoapsis(ctx, 1_400.0, time_ref="periapsis", execute=False, wait_comms=True)
            except RuntimeError as exc:
                clear_nodes(ctx)
                craft.abort(f"Lower Ap -> 1,400 km at Pe planning failed: {exc}")

            def _check_lower_ap(orb) -> str | None:
                n_ap = orb.apoapsis_altitude / 1000.0
                if not (1_150.0 <= n_ap <= 1_550.0):
                    return f"Planned lowered Ap {n_ap:.1f} km outside [1,150, 1,550] km."
                if orb.periapsis_altitude / 1000.0 < 70.0:
                    return f"Planned Pe {orb.periapsis_altitude / 1000.0:.1f} km < 70 km."
                if orb.next_orbit is not None and orb.next_orbit.body.name == "Ike":
                    return "Planned lowered-Ap orbit intersects Ike SOI."
                return None

            _validate_and_execute(
                ctx,
                craft,
                "Lower Ap -> 1,400 km at Pe",
                max_dv_ms=300.0,
                max_wait_s=8.0 * 3_600.0,
                check_orbit=_check_lower_ap,
            )
            o = craft.vessel.orbit
            ap_km = o.apoapsis_altitude / 1000.0
            pe_km = o.periapsis_altitude / 1000.0

        if pe_km >= 1_150.0 and ap_km <= 1_700.0:
            log.info("Already circularized below Ike (%.1f x %.1f km) — skipping circularize_1438.", ap_km, pe_km)
        else:
            alt_km = o.altitude / 1000.0
            t_ap = o.time_to_apoapsis
            if t_ap < 90.0 or (alt_km >= 1_150.0 and t_ap > 0.5 * o.period):
                log.info(
                    "Near/past Ap (alt %.1f km, T-Ap %.0f s) — circularizing immediately (x_from_now=20 s).",
                    alt_km,
                    t_ap,
                )
                clear_nodes(ctx)
                op = ctx.mj.maneuver_planner.operation_circularize
                op.time_selector.time_reference = ctx.mj.TimeReference.x_from_now
                op.time_selector.lead_time = 20.0
                op.make_nodes()
                err_msg = (op.error_message or "").strip()
                if err_msg:
                    clear_nodes(ctx)
                    craft.abort(f"Immediate circularization planning failed: {err_msg}")
            else:
                duna = ctx.sc.bodies["Duna"]
                kerbin = ctx.sc.bodies["Kerbin"]
                rf = duna.non_rotating_reference_frame
                ap_pos = o.position_at(ctx.sc.ut + t_ap, rf)
                k_pos = kerbin.position(rf)
                ap_norm = math.sqrt(ap_pos[0] ** 2 + ap_pos[1] ** 2 + ap_pos[2] ** 2)
                k_norm = math.sqrt(k_pos[0] ** 2 + k_pos[1] ** 2 + k_pos[2] ** 2)
                in_shadow_cone = (
                    ap_norm > 1e-6
                    and k_norm > 1e-6
                    and (-(ap_pos[0] * k_pos[0] + ap_pos[1] * k_pos[1] + ap_pos[2] * k_pos[2]) / (ap_norm * k_norm))
                    > math.cos(math.radians(18.0))
                )
                if in_shadow_cone:
                    shifted_lead = t_ap + 900.0
                    log.warning(
                        "Upcoming Ap falls inside anti-Kerbin 18 deg Duna shadow cone — shifting circularization "
                        "to Ap + 15 min (x_from_now=%.0f s) for 100%% Kerbin LOS.",
                        shifted_lead,
                    )
                    clear_nodes(ctx)
                    op = ctx.mj.maneuver_planner.operation_circularize
                    op.time_selector.time_reference = ctx.mj.TimeReference.x_from_now
                    op.time_selector.lead_time = shifted_lead
                    op.make_nodes()
                    err_msg = (op.error_message or "").strip()
                    if err_msg:
                        clear_nodes(ctx)
                        craft.abort(f"Shadow-shifted circularization planning failed: {err_msg}")
                else:
                    try:
                        circularize(ctx, time_ref="apoapsis", execute=False, wait_comms=True)
                    except RuntimeError as exc:
                        clear_nodes(ctx)
                        craft.abort(f"Circularize at Ap planning failed: {exc}")

            def _check_circ(orb) -> str | None:
                n_pe = orb.periapsis_altitude / 1000.0
                n_ap = orb.apoapsis_altitude / 1000.0
                if n_pe < 1_100.0:
                    return f"Planned Pe {n_pe:.1f} km < 1,100 km."
                if n_ap > 1_700.0:
                    return f"Planned Ap {n_ap:.1f} km > 1,700 km (must stay below Ike 1,734 km floor)."
                if orb.next_orbit is not None and orb.next_orbit.body.name == "Ike":
                    return "Planned circularization orbit intersects Ike SOI."
                return None

            _validate_and_execute(
                ctx,
                craft,
                "Circularize at ~1,438 km Duna orbit",
                max_dv_ms=340.0,
                max_wait_s=8.0 * 3_600.0,
                check_orbit=_check_circ,
            )

            o = craft.vessel.orbit
            ap_km = o.apoapsis_altitude / 1000.0
            pe_km = o.periapsis_altitude / 1000.0
            if pe_km < 1_100.0 or ap_km > 1_700.0:
                clear_nodes(ctx)
                craft.abort(
                    f"Post-burn circular orbit out of bounds: {ap_km:.1f} x {pe_km:.1f} km "
                    "(need Pe >= 1,100 km and Ap <= 1,700 km)."
                )
            log.info(
                "Safe parking orbit locked: %.1f x %.1f km @ %.2f deg | LqdMethane %.0f | KER S2 dV %.0f m/s.",
                ap_km,
                pe_km,
                math.degrees(o.inclination),
                craft.vessel.resources.amount("LqdMethane"),
                craft.stage_dv_ms,
            )

    if mission.step("raise_ap_5000_sideways"):
        craft.require_vessel(part_name=CARRIER_CORE, max_crew=0)
        craft.set_control_from_root()
        craft.activate_engines(part_name=S2_ENGINE)

        if craft.body_name != "Duna":
            craft.abort(f"Expected Duna SOI for raise_ap_5000_sideways, currently at {craft.body_name}.")

        o = craft.vessel.orbit
        ap_km = o.apoapsis_altitude / 1000.0
        pe_km = o.periapsis_altitude / 1000.0
        ike_now = o.next_orbit is not None and o.next_orbit.body.name == "Ike"

        if 4_500.0 <= ap_km <= 5_500.0 and pe_km >= 1_100.0 and not ike_now:
            log.info(
                "Already in Ike-free 5,000 km orbit (%.1f x %.1f km) — skipping raise_ap_5000_sideways.",
                ap_km,
                pe_km,
            )
        else:
            lch4 = float(craft.vessel.resources.amount("LqdMethane"))
            if lch4 < MIN_LCH4_RESERVE:
                clear_nodes(ctx)
                craft.abort(f"Insufficient LqdMethane ({lch4:.0f} < {MIN_LCH4_RESERVE:.0f}) before Ap raise.")

            candidates = _quadrature_candidates_s(
                craft.vessel,
                ctx.sc.bodies["Duna"],
                ctx.sc.bodies["Kerbin"],
            )
            if not candidates:
                craft.abort("No valid quadrature burn candidates computed.")

            picked_dt: float | None = None
            for idx, dt in enumerate(candidates, start=1):
                clear_nodes(ctx)
                try:
                    change_apoapsis(
                        ctx,
                        TARGET_AP_KM,
                        time_ref="x_from_now",
                        lead_time=dt,
                        execute=False,
                        wait_comms=True,
                    )
                except RuntimeError as exc:
                    log.debug("Quadrature candidate %d/%d (T-%.1f h) failed: %s", idx, len(candidates), dt / 3_600.0, exc)
                    continue

                time.sleep(0.1)
                nodes = craft.vessel.control.nodes
                if not nodes:
                    continue
                n = nodes[0]
                n_orb = n.orbit
                n_ap = n_orb.apoapsis_altitude / 1000.0
                n_pe = n_orb.periapsis_altitude / 1000.0
                n_ike = n_orb.next_orbit is not None and n_orb.next_orbit.body.name == "Ike"
                if n.delta_v <= 260.0 and 4_500.0 <= n_ap <= 5_500.0 and n_pe >= 1_100.0 and not n_ike:
                    picked_dt = dt
                    log.info(
                        "Selected Ike-free quadrature candidate %d/%d: T-%.2f h | dV %.1f m/s -> %.1f x %.1f km.",
                        idx,
                        len(candidates),
                        dt / 3_600.0,
                        n.delta_v,
                        n_ap,
                        n_pe,
                    )
                    break
                log.info(
                    "Skipping quadrature candidate %d/%d (T-%.2f h): dV %.1f m/s, %.1f x %.1f km, Ike=%s.",
                    idx,
                    len(candidates),
                    dt / 3_600.0,
                    n.delta_v,
                    n_ap,
                    n_pe,
                    n_ike,
                )

            if picked_dt is None:
                clear_nodes(ctx)
                craft.abort("No Ike-free quadrature candidate passed guards for 5,000 km Ap raise.")

            def _check_ap_raise(orb) -> str | None:
                n_ap = orb.apoapsis_altitude / 1000.0
                n_pe = orb.periapsis_altitude / 1000.0
                if not (4_500.0 <= n_ap <= 5_500.0):
                    return f"Planned Ap {n_ap:.1f} km outside [4,500, 5,500] km."
                if n_pe < 1_100.0:
                    return f"Planned Pe {n_pe:.1f} km < 1,100 km."
                if orb.next_orbit is not None and orb.next_orbit.body.name == "Ike":
                    return "Planned 5,000 km Ap orbit intersects Ike SOI."
                return None

            _validate_and_execute(
                ctx,
                craft,
                "Quadrature Ap raise -> 5,000 km (Kerbin-visible)",
                max_dv_ms=260.0,
                max_wait_s=48.0 * 3_600.0,
                check_orbit=_check_ap_raise,
            )

            o = craft.vessel.orbit
            ap_km = o.apoapsis_altitude / 1000.0
            pe_km = o.periapsis_altitude / 1000.0
            if not (4_500.0 <= ap_km <= 5_500.0) or pe_km < 1_100.0:
                clear_nodes(ctx)
                craft.abort(f"Post-burn orbit {ap_km:.1f} x {pe_km:.1f} km outside [4,500–5,500] x >=1,100 km.")
            if o.next_orbit is not None and o.next_orbit.body.name == "Ike":
                clear_nodes(ctx)
                craft.abort("Post-burn 5,000 km orbit intersects Ike SOI — adjust Ap manually.")

        o = craft.vessel.orbit
        log.info(
            "Ares 2 recovery COMPLETE: %.1f x %.1f km @ %.2f deg (Ike-free, Kerbin-visible) | "
            "LqdMethane %.0f | KER S2 dV %.0f m/s. Run `ares_2_carrier --from deploy_argus` next.",
            o.apoapsis_altitude / 1000.0,
            o.periapsis_altitude / 1000.0,
            math.degrees(o.inclination),
            craft.vessel.resources.amount("LqdMethane"),
            craft.stage_dv_ms,
        )
