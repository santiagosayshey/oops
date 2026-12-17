"""Argus Duna Stage-2 — Autonomous Duna -> Ike Polar Hop & Gen-2 SCANsat Survey.

Flies `Argus Duna` from its 350 km polar Duna orbit (1,061 m/s KER dV on Spark) to a
350 x 350 km @ 87 deg polar Ike orbit with all SCANsat scanners forced OFF until Ike
contracts are accepted:
  1. ike_transfer    : Verify Argus Duna, force scanners OFF, scan AN/DN nodal windows over
                       20 h, warp to window, and execute guarded prograde Ike transfer.
  2. ike_mcc         : Target Ike and run guarded mid-course correction for 350 km Ike Pe.
  3. ike_capture     : Warp to Ike SOI (completes Flyby the Moon of Duna), guard low Pe,
                       and execute fast-path direct polar circularize or 750 km Ap capture.
  4. ike_polar_orbit : Tune Ike orbit to 350 x 350 km @ 87 deg polar (scanners kept OFF).
  5. start_mapping   : Single wait_for_player checkpoint (accept SCAN_Significant +
                       SCAN_Exceptional for Ike in Mission Control), then start SCANsat + M700.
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
    change_inclination,
    change_periapsis,
    circularize,
    clear_nodes,
    course_correction,
    execute_next_node,
    set_smart_ass,
    warp_to,
)
from fsw.log import get_logger

log = get_logger("argus_duna_ike")

ARGUS_MARKER = "scansat-resources-hyperion-1"
ARGUS_CORE = "nfex-probe-cyl-1"
CARRIER_CORE = "restock-drone-core-375-1"
SPARK_ENGINE = "liquidEngineMini.v2"
M700_PART = "SurveyScanner"

ORIGIN_BODY = "Duna"
TARGET_BODY = "Ike"
TARGET_INC_DEG = 87.0
TARGET_ALT_KM = 350.0
MIN_RESERVE_MS = 150.0


def _arm_argus(ctx, craft, *, scanners_off: bool = True) -> None:
    """Verify Argus Duna, select nfex-probe-cyl-1 (never EnginePlate1p5 root), arm Spark, optionally force scanners OFF."""
    craft.require_vessel(part_name=ARGUS_MARKER, max_crew=0)
    if craft.vessel.parts.with_name(CARRIER_CORE):
        craft.abort(
            f"SAFETY ABORT: '{craft.vessel.name}' is still attached to Ares 2 carrier ({CARRIER_CORE})."
        )

    cores = craft.vessel.parts.with_name(ARGUS_CORE)
    if not cores:
        craft.abort(f"SAFETY ABORT: Argus Duna '{craft.vessel.name}' missing probe core '{ARGUS_CORE}'.")
    if craft.vessel.parts.controlling != cores[0]:
        craft.vessel.parts.controlling = cores[0]
        log.info("Argus Duna control point set to %s.", cores[0].title)

    craft.vessel.type = ctx.sc.VesselType.probe
    craft.activate_engines(part_name=SPARK_ENGINE)
    craft.deploy_payload(open_bays=False)

    if scanners_off and ctx.conn.scan_sat.available:
        stopped = 0
        for scanner in ctx.conn.scan_sat.scanners(craft.vessel):
            if scanner.active:
                scanner.active = False
                stopped += 1
        if stopped:
            log.info("Forced %d SCANsat scanner(s) OFF (contract protection until Ike orbit).", stopped)


def _validate_and_execute(
    ctx,
    craft,
    label: str,
    *,
    max_dv_ms: float,
    max_wait_s: float,
    min_reserve_ms: float = MIN_RESERVE_MS,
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
        "%s guarded & GO: dV %.1f m/s (budget %.0f) | T-%.1f min | rem dV %.0f m/s.",
        label,
        dv,
        max_dv_ms,
        wait_s / 60.0,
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


def _trigger_m700_survey(vessel) -> bool:
    """Deploy M700 SurveyScanner if needed and trigger active ModuleOrbitalSurveyor event if available."""
    parts = vessel.parts.with_name(M700_PART)
    if not parts:
        log.info("No %s present — skipping M700 orbital resource survey.", M700_PART)
        return False

    for part in parts:
        for mod in part.modules:
            if mod.name == "ModuleAnimationGroup":
                for ev in mod.event_list:
                    if not ev.active:
                        continue
                    if "deploy" in ev.gui_name.lower() or "deploy" in ev.name.lower():
                        try:
                            ev.trigger()
                            log.info("Deployed %s (%s).", part.title, ev.gui_name)
                            time.sleep(1.5)
                        except Exception as exc:
                            log.debug("M700 deploy event skipped: %s", exc)
                        break

        for mod in part.modules:
            if mod.name == "ModuleOrbitalSurveyor":
                for ev in mod.event_list:
                    if not ev.active:
                        continue
                    if "survey" in ev.gui_name.lower() or "survey" in ev.name.lower():
                        try:
                            ev.trigger()
                            log.info("Triggered M700 orbital resource survey (%s).", ev.gui_name)
                            return True
                        except Exception as exc:
                            log.warning("M700 orbital survey event failed (%s): %s", ev.gui_name, exc)
                            return False

    log.info("M700 stock instant survey event not available (handled via SCANsat) — skipping.")
    return False


with Mission("Argus Duna Ike") as mission:
    craft = mission.craft()
    ctx = mission.ctx
    assert ctx is not None

    if mission.step("ike_transfer"):
        _arm_argus(ctx, craft, scanners_off=True)
        time.sleep(0.5)

        o1 = craft.vessel.orbit
        nxt = o1.next_orbit
        if craft.body_name == TARGET_BODY:
            log.info("Already in %s SOI — skipping ike_transfer.", TARGET_BODY)
        elif craft.body_name == ORIGIN_BODY and nxt is not None and nxt.body.name == TARGET_BODY:
            log.info(
                "Already on %s encounter (pred Pe %.1f km) — skipping ike_transfer.",
                TARGET_BODY,
                nxt.periapsis_altitude / 1000.0,
            )
        else:
            if craft.body_name != ORIGIN_BODY:
                craft.abort(f"Expected {ORIGIN_BODY} SOI for ike_transfer, currently at {craft.body_name}.")

            duna = ctx.sc.bodies[ORIGIN_BODY]
            ike = ctx.sc.bodies[TARGET_BODY]
            ref = duna.non_rotating_reference_frame
            o2 = ike.orbit
            mu_duna = float(duna.gravitational_parameter)
            period = float(o1.period)
            if o1.eccentricity >= 0.9 or period <= 0.0:
                craft.abort(
                    f"Cannot scan {TARGET_BODY} nodal windows on unbound/invalid {ORIGIN_BODY} orbit "
                    f"(ecc={o1.eccentricity:.3f}, period={period:.1f} s)."
                )
            ut_now = float(ctx.sc.ut)
            min_burn_ut = ut_now + 360.0
            max_burn_ut = ut_now + 20.0 * 3_600.0

            candidates: list[tuple[float, str, float, float, float]] = []
            for tag, nu in (
                ("AN", float(o1.true_anomaly_at_an(o2))),
                ("DN", float(o1.true_anomaly_at_dn(o2))),
            ):
                t0 = float(o1.ut_at_true_anomaly(nu))
                while t0 < min_burn_ut:
                    t0 += period
                while t0 - period >= min_burn_ut:
                    t0 -= period

                t_burn = t0
                while t_burn <= max_burn_ut:
                    p_v = o1.position_at(t_burn, ref)
                    r_1 = math.sqrt(p_v[0] ** 2 + p_v[1] ** 2 + p_v[2] ** 2)
                    r_2 = float(o2.semi_major_axis)
                    t_tr = math.pi * math.sqrt(((0.5 * (r_1 + r_2)) ** 3) / mu_duna)
                    for _ in range(3):
                        p_ike = o2.position_at(t_burn + t_tr, ref)
                        r_2 = math.sqrt(p_ike[0] ** 2 + p_ike[1] ** 2 + p_ike[2] ** 2)
                        t_tr = math.pi * math.sqrt(((0.5 * (r_1 + r_2)) ** 3) / mu_duna)
                    p_ike = o2.position_at(t_burn + t_tr, ref)
                    ap_x = -(p_v[0] / r_1) * r_2
                    ap_y = -(p_v[1] / r_1) * r_2
                    ap_z = -(p_v[2] / r_1) * r_2
                    miss_m = math.sqrt(
                        (ap_x - p_ike[0]) ** 2 + (ap_y - p_ike[1]) ** 2 + (ap_z - p_ike[2]) ** 2
                    )
                    candidates.append((t_burn, tag, r_2, t_tr, miss_m))
                    t_burn += period

            candidates.sort(key=lambda item: item[0])
            clean_hits = [c for c in candidates if 200_000.0 <= c[4] <= 650_000.0]
            if clean_hits:
                best_t_burn, best_tag, best_r_2, best_t_tr, best_miss_m = clean_hits[0]
            else:
                close_hits = [c for c in candidates if c[4] < 900_000.0]
                if not close_hits:
                    min_miss = min((c[4] for c in candidates), default=float("inf"))
                    craft.abort(
                        f"No {TARGET_BODY} nodal transfer window found in next 20 h "
                        f"(min 3D miss {min_miss / 1000.0:.1f} km >= 900 km)."
                    )
                best_t_burn, best_tag, best_r_2, best_t_tr, best_miss_m = min(close_hits, key=lambda item: item[4])

            log.info(
                "Selected %s nodal window: T+%.2f h | transfer %.2f h | r_Ike %.1f km | pred 3D miss %.1f km.",
                best_tag,
                (best_t_burn - ut_now) / 3_600.0,
                best_t_tr / 3_600.0,
                best_r_2 / 1000.0,
                best_miss_m / 1000.0,
            )

            warp_to(ctx, best_t_burn, lead_s=300.0, label="Ike nodal window")

            alt_ap_km = (best_r_2 - float(duna.equatorial_radius)) / 1000.0
            probe_plan: list[tuple[float, float]] = [
                (0.0, 0.0),
                (80.0, 0.0),
                (-80.0, 0.0),
                (160.0, 0.0),
                (-160.0, 0.0),
                (240.0, 0.0),
                (-240.0, 0.0),
                (0.0, 30.0),
                (0.0, -30.0),
                (80.0, 30.0),
                (-80.0, 30.0),
                (80.0, -30.0),
                (-80.0, -30.0),
                (160.0, 30.0),
                (-160.0, 30.0),
                (160.0, -30.0),
                (-160.0, -30.0),
            ]

            encounter_found = False
            best_grazing: tuple[float, float, float] | None = None
            for trim_km, dt_off in probe_plan:
                lead_s = max(60.0, (best_t_burn + dt_off) - float(ctx.sc.ut))
                try:
                    change_apoapsis(
                        ctx,
                        alt_ap_km + trim_km,
                        time_ref="x_from_now",
                        lead_time=lead_s,
                        execute=False,
                        wait_comms=True,
                    )
                except RuntimeError as exc:
                    log.debug("Ike transfer probe (trim %+.0f km, dt %+.0f s) failed: %s", trim_km, dt_off, exc)
                    clear_nodes(ctx)
                    continue

                time.sleep(0.15)
                nodes = craft.vessel.control.nodes
                if not nodes:
                    continue
                n_nxt = nodes[0].orbit.next_orbit
                if n_nxt is not None and n_nxt.body.name == TARGET_BODY:
                    pred_pe_km = n_nxt.periapsis_altitude / 1000.0
                    if pred_pe_km <= 700.0:
                        log.info(
                            "Locked deep %s encounter (Ap %.1f km, trim %+.0f km, dt %+.0f s -> pred %s Pe %.1f km).",
                            TARGET_BODY,
                            alt_ap_km + trim_km,
                            trim_km,
                            dt_off,
                            TARGET_BODY,
                            pred_pe_km,
                        )
                        encounter_found = True
                        break
                    log.debug(
                        "Grazing %s encounter (trim %+.0f km, dt %+.0f s -> Pe %.1f km > 700 km); continuing search.",
                        TARGET_BODY,
                        trim_km,
                        dt_off,
                        pred_pe_km,
                    )
                    if best_grazing is None or pred_pe_km < best_grazing[0]:
                        best_grazing = (pred_pe_km, trim_km, dt_off)
                clear_nodes(ctx)

            if not encounter_found and best_grazing is not None:
                _, trim_km, dt_off = best_grazing
                lead_s = max(60.0, (best_t_burn + dt_off) - float(ctx.sc.ut))
                try:
                    change_apoapsis(
                        ctx,
                        alt_ap_km + trim_km,
                        time_ref="x_from_now",
                        lead_time=lead_s,
                        execute=False,
                        wait_comms=True,
                    )
                    time.sleep(0.15)
                    nodes = craft.vessel.control.nodes
                    if (
                        nodes
                        and nodes[0].orbit.next_orbit is not None
                        and nodes[0].orbit.next_orbit.body.name == TARGET_BODY
                    ):
                        log.info(
                            "Locked fallback %s encounter (Ap %.1f km, trim %+.0f km, dt %+.0f s -> pred %s Pe %.1f km).",
                            TARGET_BODY,
                            alt_ap_km + trim_km,
                            trim_km,
                            dt_off,
                            TARGET_BODY,
                            nodes[0].orbit.next_orbit.periapsis_altitude / 1000.0,
                        )
                        encounter_found = True
                except RuntimeError as exc:
                    log.debug("Fallback grazing Ike transfer replan failed: %s", exc)
                    clear_nodes(ctx)

            if not encounter_found:
                clear_nodes(ctx)
                craft.abort(
                    f"Failed to lock {TARGET_BODY} encounter at {best_tag} window after prograde/timing trims."
                )

            def _check_transfer(orb) -> str | None:
                n_nxt = orb.next_orbit
                if n_nxt is None or n_nxt.body.name != TARGET_BODY:
                    return f"Planned transfer has no {TARGET_BODY} encounter."
                n_pe_km = n_nxt.periapsis_altitude / 1000.0
                if n_pe_km > 780.0:
                    return f"Planned {TARGET_BODY} encounter too grazing (Pe {n_pe_km:.1f} km > 780 km)."
                return None

            _validate_and_execute(
                ctx,
                craft,
                "Argus Duna -> Ike nodal transfer",
                max_dv_ms=240.0,
                max_wait_s=3_600.0,
                min_reserve_ms=MIN_RESERVE_MS,
                check_orbit=_check_transfer,
            )

            time.sleep(0.5)
            post_nxt = craft.vessel.orbit.next_orbit
            if craft.body_name != TARGET_BODY and (post_nxt is None or post_nxt.body.name != TARGET_BODY):
                craft.abort(f"Post-transfer trajectory lost {TARGET_BODY} SOI encounter.")

    if mission.step("ike_mcc"):
        _arm_argus(ctx, craft, scanners_off=True)

        if craft.body_name == TARGET_BODY:
            log.info("Already in %s SOI — skipping ike_mcc.", TARGET_BODY)
        else:
            o = craft.vessel.orbit
            nxt = o.next_orbit
            if craft.body_name != ORIGIN_BODY or nxt is None or nxt.body.name != TARGET_BODY:
                craft.abort(
                    f"Expected {ORIGIN_BODY} trajectory with {TARGET_BODY} encounter for ike_mcc "
                    f"(body={craft.body_name}, next={nxt.body.name if nxt else 'None'})."
                )

            ctx.sc.target_body = ctx.sc.bodies[TARGET_BODY]
            time.sleep(0.2)

            pred_pe_km = nxt.periapsis_altitude / 1000.0
            if 280.0 <= pred_pe_km <= 420.0:
                log.info("Predicted %s Pe %.1f km already inside [280, 420] km — skipping ike_mcc.", TARGET_BODY, pred_pe_km)
            else:
                try:
                    course_correction(ctx, final_pe_km=TARGET_ALT_KM, execute=False, wait_comms=True)
                except RuntimeError as exc:
                    clear_nodes(ctx)
                    craft.abort(f"Ike course_correction planning failed: {exc}")

                time.sleep(0.15)
                max_wait_s = max(60.0, float(craft.vessel.orbit.time_to_soi_change) - 120.0)

                def _check_mcc(orb) -> str | None:
                    n_nxt = orb.next_orbit
                    if n_nxt is None or n_nxt.body.name != TARGET_BODY:
                        return f"Planned MCC lost {TARGET_BODY} encounter."
                    n_pe = n_nxt.periapsis_altitude / 1000.0
                    if not (120.0 <= n_pe <= 460.0):
                        return f"Planned {TARGET_BODY} Pe {n_pe:.1f} km outside [120, 460] km."
                    return None

                _validate_and_execute(
                    ctx,
                    craft,
                    "Ike mid-course correction (Pe -> 350 km)",
                    max_dv_ms=100.0,
                    max_wait_s=max_wait_s,
                    min_reserve_ms=MIN_RESERVE_MS,
                    check_orbit=_check_mcc,
                )

                time.sleep(0.5)
                post_nxt = craft.vessel.orbit.next_orbit
                if craft.body_name != TARGET_BODY and (post_nxt is None or post_nxt.body.name != TARGET_BODY):
                    craft.abort(f"Post-MCC trajectory lost {TARGET_BODY} encounter.")
                if post_nxt is not None and post_nxt.body.name == TARGET_BODY:
                    log.info("Post-MCC predicted %s Pe: %.1f km.", TARGET_BODY, post_nxt.periapsis_altitude / 1000.0)

    if mission.step("ike_capture"):
        _arm_argus(ctx, craft, scanners_off=True)

        if craft.body_name == ORIGIN_BODY:
            nxt = craft.vessel.orbit.next_orbit
            if nxt is None or nxt.body.name != TARGET_BODY:
                craft.abort(f"No {TARGET_BODY} encounter on current {ORIGIN_BODY} orbit.")
            craft.warp_to_soi(TARGET_BODY, lead_s=30.0)

        if craft.body_name != TARGET_BODY:
            craft.abort(f"Expected {TARGET_BODY} SOI for ike_capture, currently at {craft.body_name}.")

        _arm_argus(ctx, craft, scanners_off=True)
        o = craft.vessel.orbit
        log.info(
            "Entered %s SOI (Flyby the Moon of Duna achieved) — Pe %.1f km | inc %.1f deg | ecc %.3f.",
            TARGET_BODY,
            o.periapsis_altitude / 1000.0,
            math.degrees(o.inclination),
            o.eccentricity,
        )

        if o.eccentricity < 0.9 and o.next_orbit is None:
            log.info(
                "Already captured at %s (%.1f x %.1f km @ %.1f deg) — skipping ike_capture.",
                TARGET_BODY,
                o.apoapsis_altitude / 1000.0,
                o.periapsis_altitude / 1000.0,
                math.degrees(o.inclination),
            )
        else:
            pe_km = o.periapsis_altitude / 1000.0
            if pe_km < 50.0:
                t_pe = float(o.time_to_periapsis)
                log.warning("Low %s Pe %.1f km (< 50 km, T-%.0f s) — executing emergency Pe raise.", TARGET_BODY, pe_km, t_pe)
                if t_pe <= 180.0:
                    craft.abort(
                        f"Ike Pe {pe_km:.1f} km < 50 km with only {t_pe:.0f} s to Pe — cannot raise safely."
                    )
                try:
                    change_periapsis(
                        ctx,
                        TARGET_ALT_KM,
                        time_ref="x_from_now",
                        lead_time=60.0,
                        execute=False,
                        wait_comms=True,
                    )
                except RuntimeError as exc:
                    clear_nodes(ctx)
                    craft.abort(f"Ike emergency Pe raise planning failed: {exc}")

                def _check_pe_raise(orb) -> str | None:
                    n_pe = orb.periapsis_altitude / 1000.0
                    if n_pe < 80.0:
                        return f"Planned Pe raise {n_pe:.1f} km < 80 km."
                    return None

                _validate_and_execute(
                    ctx,
                    craft,
                    "Ike emergency Pe raise",
                    max_dv_ms=150.0,
                    max_wait_s=max(60.0, t_pe - 120.0),
                    min_reserve_ms=MIN_RESERVE_MS,
                    check_orbit=_check_pe_raise,
                )
                o = craft.vessel.orbit

            inc_deg = math.degrees(o.inclination)
            pe_km = o.periapsis_altitude / 1000.0
            t_pe = float(o.time_to_periapsis)
            if t_pe <= 0.0:
                craft.abort(f"Already past {TARGET_BODY} periapsis (time_to_periapsis={t_pe:.1f} s).")

            if 82.0 <= inc_deg <= 95.0 and 300.0 <= pe_km <= 400.0:
                try:
                    circularize(ctx, time_ref="periapsis", execute=False, wait_comms=True)
                except RuntimeError as exc:
                    clear_nodes(ctx)
                    craft.abort(f"Ike direct polar circularization planning failed: {exc}")

                def _check_fast_cap(orb) -> str | None:
                    if orb.next_orbit is not None:
                        return f"Planned circularize still escapes {TARGET_BODY} SOI."
                    if orb.eccentricity >= 0.15:
                        return f"Planned circularize ecc={orb.eccentricity:.4f} >= 0.15."
                    return None

                _validate_and_execute(
                    ctx,
                    craft,
                    "Ike direct 350 km polar capture",
                    max_dv_ms=320.0,
                    max_wait_s=t_pe + 60.0,
                    min_reserve_ms=MIN_RESERVE_MS,
                    check_orbit=_check_fast_cap,
                )
            else:
                try:
                    change_apoapsis(ctx, 750.0, time_ref="periapsis", execute=False, wait_comms=True)
                except RuntimeError as exc:
                    clear_nodes(ctx)
                    craft.abort(f"Ike 750 km Ap capture planning failed: {exc}")

                def _check_gen_cap(orb) -> str | None:
                    if orb.next_orbit is not None:
                        return f"Planned capture still escapes {TARGET_BODY} SOI."
                    if orb.eccentricity >= 0.9:
                        return f"Planned capture ecc={orb.eccentricity:.3f} >= 0.9."
                    n_ap = orb.apoapsis_altitude / 1000.0
                    if n_ap > 820.0:
                        return f"Planned capture Ap {n_ap:.1f} km > 820 km."
                    return None

                _validate_and_execute(
                    ctx,
                    craft,
                    "Ike capture (Ap -> 750 km)",
                    max_dv_ms=320.0,
                    max_wait_s=t_pe + 60.0,
                    min_reserve_ms=MIN_RESERVE_MS,
                    check_orbit=_check_gen_cap,
                )

            post_o = craft.vessel.orbit
            if post_o.eccentricity >= 0.9 or post_o.next_orbit is not None:
                craft.abort(
                    f"Post-capture orbit still unbound (ecc={post_o.eccentricity:.3f}, "
                    f"next={post_o.next_orbit.body.name if post_o.next_orbit else 'None'})."
                )

    if mission.step("ike_polar_orbit"):
        _arm_argus(ctx, craft, scanners_off=True)

        o = craft.vessel.orbit
        if craft.body_name != TARGET_BODY or o.eccentricity >= 0.9 or o.next_orbit is not None:
            craft.abort(
                f"Expected captured {TARGET_BODY} orbit for ike_polar_orbit "
                f"(body={craft.body_name}, ecc={o.eccentricity:.3f})."
            )

        # 1. Polar inclination tune (target 87 deg)
        inc_deg = math.degrees(o.inclination)
        if not (82.0 <= inc_deg <= 95.0):
            ap_km = o.apoapsis_altitude / 1000.0
            alt_km = o.altitude / 1000.0
            max_wait_s = float(o.period) + 120.0
            if ap_km > 0.0 and alt_km >= 0.85 * ap_km and o.time_to_apoapsis > 0.5 * o.period:
                lead_s = 60.0
            else:
                lead_s = max(60.0, float(o.time_to_apoapsis))

            planned_ok = False
            try:
                change_inclination(
                    ctx,
                    TARGET_INC_DEG,
                    time_ref="x_from_now",
                    lead_time=lead_s,
                    execute=False,
                    wait_comms=True,
                )
                nodes = craft.vessel.control.nodes
                if nodes:
                    n = nodes[0]
                    p_inc = math.degrees(n.orbit.inclination)
                    p_wait = n.ut - float(ctx.sc.ut)
                    if (
                        n.delta_v <= 210.0
                        and 82.0 <= p_inc <= 95.0
                        and 0.0 <= p_wait <= max_wait_s
                        and n.orbit.eccentricity < 0.9
                        and n.orbit.next_orbit is None
                    ):
                        planned_ok = True
            except RuntimeError as exc:
                log.warning("Ap-targeted Ike inclination plan failed (%s); trying eq_highest_ad.", exc)

            if not planned_ok:
                clear_nodes(ctx)
                try:
                    change_inclination(
                        ctx,
                        TARGET_INC_DEG,
                        time_ref="eq_highest_ad",
                        execute=False,
                        wait_comms=True,
                    )
                except RuntimeError as exc:
                    clear_nodes(ctx)
                    craft.abort(f"Ike polar plane change planning failed: {exc}")

            def _check_ike_inc(orb) -> str | None:
                p_inc = math.degrees(orb.inclination)
                if not (82.0 <= p_inc <= 95.0):
                    return f"Planned Ike inclination {p_inc:.1f} deg outside [82, 95] deg."
                if orb.eccentricity >= 0.9 or orb.next_orbit is not None:
                    return f"Planned inclination burn escapes or high-ecc (ecc={orb.eccentricity:.3f})."
                return None

            _validate_and_execute(
                ctx,
                craft,
                "Ike 87 deg polar plane change",
                max_dv_ms=210.0,
                max_wait_s=max_wait_s,
                min_reserve_ms=MIN_RESERVE_MS,
                check_orbit=_check_ike_inc,
            )

        # 2. Periapsis tune -> 350 km (raise Ap first if both Ap and Pe are below target band)
        o = craft.vessel.orbit
        pe_km = o.periapsis_altitude / 1000.0
        ap_km = o.apoapsis_altitude / 1000.0
        if not (310.0 <= pe_km <= 390.0):
            if ap_km < 355.0 and pe_km < 310.0:
                try:
                    change_apoapsis(ctx, TARGET_ALT_KM, time_ref="periapsis", execute=False, wait_comms=True)
                except RuntimeError as exc:
                    clear_nodes(ctx)
                    craft.abort(f"Ike Ap pre-raise -> 350 km planning failed: {exc}")

                def _check_ap_pre(orb) -> str | None:
                    n_ap = orb.apoapsis_altitude / 1000.0
                    if orb.next_orbit is not None or not (310.0 <= n_ap <= 420.0):
                        return f"Planned Ike Ap pre-raise {n_ap:.1f} km outside [310, 420] km."
                    return None

                _validate_and_execute(
                    ctx,
                    craft,
                    "Ike Ap pre-raise -> 350 km",
                    max_dv_ms=100.0,
                    max_wait_s=float(o.period) + 120.0,
                    min_reserve_ms=MIN_RESERVE_MS,
                    check_orbit=_check_ap_pre,
                )
            else:
                ike_r = float(o.body.equatorial_radius)
                ut_now = float(ctx.sc.ut)
                pred_alt_60_km = (float(o.radius_at(ut_now + 60.0)) - ike_r) / 1000.0
                alt_floor_km = max(0.85 * ap_km, TARGET_ALT_KM + 15.0)
                burn_pt_safe = pe_km >= TARGET_ALT_KM or pred_alt_60_km >= TARGET_ALT_KM + 5.0
                near_circ = o.eccentricity < 0.02
                near_ap = (
                    ap_km > 0.0
                    and o.altitude / 1000.0 >= alt_floor_km
                    and burn_pt_safe
                    and (o.time_to_apoapsis < 180.0 or o.time_to_apoapsis > 0.5 * o.period)
                )
                if near_circ:
                    cand_lead = max(60.0, float(o.time_to_apoapsis))
                    pred_circ_km = (float(o.radius_at(ut_now + cand_lead)) - ike_r) / 1000.0
                    if pe_km < TARGET_ALT_KM and pred_circ_km < TARGET_ALT_KM + 5.0:
                        t_ref = "apoapsis"
                        lead_s = 60.0
                    else:
                        t_ref = "x_from_now"
                        lead_s = cand_lead
                elif near_ap:
                    t_ref = "x_from_now"
                    lead_s = 60.0
                else:
                    t_ref = "apoapsis"
                    lead_s = 60.0

                try:
                    change_periapsis(
                        ctx,
                        TARGET_ALT_KM,
                        time_ref=t_ref,
                        lead_time=lead_s,
                        execute=False,
                        wait_comms=True,
                    )
                except RuntimeError as exc:
                    clear_nodes(ctx)
                    craft.abort(f"Ike Pe tune -> 350 km planning failed: {exc}")

                def _check_ike_pe(orb) -> str | None:
                    n_pe = orb.periapsis_altitude / 1000.0
                    if orb.next_orbit is not None:
                        return f"Planned Ike Pe tune escapes {TARGET_BODY} SOI."
                    if not (280.0 <= n_pe <= 420.0):
                        return f"Planned Ike Pe {n_pe:.1f} km outside [280, 420] km."
                    return None

                _validate_and_execute(
                    ctx,
                    craft,
                    "Ike Pe tune -> 350 km",
                    max_dv_ms=100.0,
                    max_wait_s=float(o.period) + 120.0,
                    min_reserve_ms=MIN_RESERVE_MS,
                    check_orbit=_check_ike_pe,
                )

        # 3. Circularize at 350 km
        o = craft.vessel.orbit
        pe_km = o.periapsis_altitude / 1000.0
        ap_km = o.apoapsis_altitude / 1000.0
        if not (310.0 <= ap_km <= 390.0 and 310.0 <= pe_km <= 390.0):
            circ_ref = "apoapsis" if (not (310.0 <= pe_km <= 390.0) and 310.0 <= ap_km <= 390.0) else "periapsis"
            try:
                circularize(ctx, time_ref=circ_ref, execute=False, wait_comms=True)
            except RuntimeError as exc:
                clear_nodes(ctx)
                craft.abort(f"Ike 350 km circularization planning failed: {exc}")

            def _check_ike_circ(orb) -> str | None:
                if orb.next_orbit is not None:
                    return f"Planned Ike circularization escapes {TARGET_BODY} SOI."
                if orb.eccentricity >= 0.10:
                    return f"Planned Ike circularization ecc={orb.eccentricity:.4f} >= 0.10."
                n_ap = orb.apoapsis_altitude / 1000.0
                n_pe = orb.periapsis_altitude / 1000.0
                if not (280.0 <= n_ap <= 420.0 and 280.0 <= n_pe <= 420.0):
                    return f"Planned Ike circularization {n_ap:.1f} x {n_pe:.1f} km outside [280, 420] km."
                return None

            _validate_and_execute(
                ctx,
                craft,
                f"Ike 350 km circularization (at {circ_ref})",
                max_dv_ms=120.0,
                max_wait_s=float(o.period) + 120.0,
                min_reserve_ms=MIN_RESERVE_MS,
                check_orbit=_check_ike_circ,
            )

        _arm_argus(ctx, craft, scanners_off=True)
        o = craft.vessel.orbit
        ap_km = o.apoapsis_altitude / 1000.0
        pe_km = o.periapsis_altitude / 1000.0
        inc_deg = math.degrees(o.inclination)
        if not (280.0 <= ap_km <= 420.0 and 280.0 <= pe_km <= 420.0 and 80.0 <= inc_deg <= 96.0) or o.next_orbit is not None:
            craft.abort(f"Final Ike polar orbit out of bounds: {ap_km:.1f} x {pe_km:.1f} km @ {inc_deg:.1f} deg.")

        active_now = (
            [s.part.title for s in ctx.conn.scan_sat.scanners(craft.vessel) if s.active]
            if ctx.conn.scan_sat.available
            else []
        )
        log.info(
            "Ike polar orbit locked: %.1f x %.1f km @ %.2f deg | spare dV %.0f m/s | scanners active: %d (OFF).",
            ap_km,
            pe_km,
            inc_deg,
            craft.remaining_dv_ms,
            len(active_now),
        )

    if mission.step("start_mapping"):
        _arm_argus(ctx, craft, scanners_off=True)
        if craft.body_name != TARGET_BODY:
            craft.abort(f"Expected {TARGET_BODY} SOI for start_mapping, currently at {craft.body_name}.")

        while True:
            mission.wait_for_player(
                "Argus Duna is in 350 km polar Ike orbit with all scanners OFF. "
                "Go to Space Center -> Mission Control, accept SCAN_Significant + SCAN_Exceptional for Ike, "
                "return to Argus Duna in Flight, then press Continue (Enter)."
            )
            try:
                scene = ctx.conn.krpc.game_scene
                if scene != ctx.conn.krpc.GameScene.flight:
                    log.warning(
                        "Cannot start mapping: current scene is '%s' (expected 'flight'). "
                        "Return to Argus Duna in Flight and press Continue.",
                        scene.name,
                    )
                    continue
                v = ctx.sc.active_vessel
                if not v.parts.with_name(ARGUS_MARKER) or v.parts.with_name(CARRIER_CORE) or len(v.crew) > 0:
                    log.warning(
                        "Cannot start mapping: active vessel '%s' is not detached Argus Duna (crew=%d). "
                        "Switch to Argus Duna in Flight and press Continue.",
                        v.name,
                        len(v.crew),
                    )
                    continue
                bname = v.orbit.body.name
                if bname != TARGET_BODY:
                    log.warning(
                        "Cannot start mapping: active vessel '%s' is at %s (expected %s). "
                        "Switch to Argus Duna at %s and press Continue.",
                        v.name,
                        bname,
                        TARGET_BODY,
                        TARGET_BODY,
                    )
                    continue
                mj_ready = False
                for _ in range(10):
                    if ctx.mj.available and ctx.mj.ready:
                        mj_ready = True
                        break
                    time.sleep(0.5)
                if not mj_ready:
                    log.warning(
                        "Cannot start mapping: MechJeb is not ready on '%s' (available=%s, ready=%s). "
                        "Wait for flight unpack to finish and press Continue.",
                        v.name,
                        ctx.mj.available,
                        ctx.mj.ready,
                    )
                    continue
                break
            except Exception as exc:
                log.warning("Flight scene/vessel check failed (%s) — return to Argus Duna in Flight and retry.", exc)

        _arm_argus(ctx, craft, scanners_off=False)
        craft.start_scansat()
        m700_ok = _trigger_m700_survey(craft.vessel)
        craft.screenshot("argus_duna_ike_polar")

        active_scanners: list[str] = []
        if ctx.conn.scan_sat.available:
            active_scanners = [s.part.title for s in ctx.conn.scan_sat.scanners(craft.vessel) if s.active]

        v = craft.vessel
        o = v.orbit
        ec, ec_max = ctx.ec()
        sig_pct = v.comms.signal_strength * 100.0 if v.comms.can_communicate else 0.0
        log.info(
            "Argus Duna IKE ONLINE: %.1f x %.1f km @ %.2f deg | Active SCANsat (%d): %s | M700 triggered=%s.",
            o.apoapsis_altitude / 1000.0,
            o.periapsis_altitude / 1000.0,
            math.degrees(o.inclination),
            len(active_scanners),
            ", ".join(active_scanners) if active_scanners else "none",
            m700_ok,
        )
        log.info(
            "Resources & Comms: spare dV %.0f m/s | EC %.0f/%.0f | Sig %.0f%%.",
            craft.remaining_dv_ms,
            ec,
            ec_max,
            sig_pct,
        )
