"""Argus Duna — Autonomous Polar Plane Change, 350 km Circularization & Gen-2 SCANsat Activation.

Run on detached Argus Duna in a second Mission Control V5 tab while `ares_2_carrier.py` is paused
at 5,000 km Ap - 600 s (0 wait_for_player prompts; ~8.2 h in-game time Ap -> Pe, then exits cleanly):
  1. polar_plane   : Verify detached Argus Duna, select nfex-probe-cyl-1 control point, arm Spark
                     unconditionally, deploy OX-10L solar, and burn 87 deg polar plane change at Ap.
  2. tune_pe       : Tune Pe to 350 km at Ap (~20 m/s) for optimal 6-scanner Duna coverage.
  3. circularize   : Circularize at 350 km Pe (~223 m/s), reserving ~950-1,000 m/s for Stage-2 Ike hop.
  4. start_mapping : Activate all SCANsat scanners + M700 orbital survey, capture photo, and log status.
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
    change_inclination,
    change_periapsis,
    circularize,
    clear_nodes,
    execute_next_node,
    set_smart_ass,
)
from fsw.log import get_logger

log = get_logger("argus_duna")

ARGUS_MARKER = "scansat-resources-hyperion-1"
ARGUS_CORE = "nfex-probe-cyl-1"
CARRIER_CORE = "restock-drone-core-375-1"
SPARK_ENGINE = "liquidEngineMini.v2"
M700_PART = "SurveyScanner"

TARGET_INC_DEG = 87.0
TARGET_ALT_KM = 350.0


def _arm_argus(ctx, craft) -> None:
    """Select nfex-probe-cyl-1 control point (never EnginePlate1p5 root), arm Spark, deploy panels."""
    cores = craft.vessel.parts.with_name(ARGUS_CORE)
    if not cores:
        craft.abort(f"SAFETY ABORT: Detached Argus Duna '{craft.vessel.name}' missing probe core '{ARGUS_CORE}'.")
    if craft.vessel.parts.controlling != cores[0]:
        craft.vessel.parts.controlling = cores[0]
        log.info("Argus Duna control point set to %s.", cores[0].title)

    craft.vessel.type = ctx.sc.VesselType.probe
    craft.activate_engines(part_name=SPARK_ENGINE)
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
            f"outside [0, {max_wait_s / 3_600.0:.1f} h]."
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


with Mission("Argus Duna") as mission:
    craft = mission.craft()
    ctx = mission.ctx
    assert ctx is not None

    if mission.step("polar_plane"):
        craft.require_vessel(part_name=ARGUS_MARKER, max_crew=0)
        if craft.vessel.parts.with_name(CARRIER_CORE):
            craft.abort(
                f"SAFETY ABORT: '{craft.vessel.name}' is still attached to Ares 2 carrier ({CARRIER_CORE}) "
                "— decouple and switch focus to detached Argus Duna first."
            )

        # Unconditional post-sep arming (Rule 4 — explicit nfex-probe-cyl-1 control, never EnginePlate1p5 root).
        _arm_argus(ctx, craft)
        time.sleep(1.0)

        if craft.body_name != "Duna":
            craft.abort(f"Expected Duna SOI, currently at {craft.body_name}.")

        o = craft.vessel.orbit
        inc_deg = math.degrees(o.inclination)
        if inc_deg >= 82.0:
            log.info("Already in polar inclination (%.1f deg >= 82 deg) — skipping polar_plane.", inc_deg)
        else:
            ap_km = o.apoapsis_altitude / 1000.0
            if ap_km < 3_500.0:
                craft.abort(
                    f"Apoapsis is {ap_km:.1f} km (< 3,500 km) — refusing low-altitude polar plane change."
                )

            # OperationInclination does not support TimeReference.apoapsis directly, and eq_highest_ad
            # on a near-equatorial ellipse can land near Pe (>600 m/s). Burn right at Ap via x_from_now
            # (or immediately if just past Ap and still >= 85% of Ap), falling back to eq_highest_ad only
            # if the Ap-targeted node fails guards.
            alt_km = o.altitude / 1000.0
            max_wait_s = max(20.0 * 3_600.0, 1.25 * float(o.period))
            if alt_km >= 0.85 * ap_km and o.time_to_apoapsis > 0.5 * o.period:
                lead_s = 60.0
            else:
                lead_s = max(60.0, o.time_to_apoapsis)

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
                    p_wait = n.ut - ctx.sc.ut
                    if n.delta_v <= 260.0 and 82.0 <= p_inc <= 92.0 and 0.0 <= p_wait <= max_wait_s:
                        planned_ok = True
            except RuntimeError as exc:
                log.warning("Ap-targeted inclination plan failed (%s); trying eq_highest_ad.", exc)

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
                    craft.abort(f"Polar plane change planning failed: {exc}")

            def _check_polar(orb) -> str | None:
                p_inc = math.degrees(orb.inclination)
                if not (82.0 <= p_inc <= 92.0):
                    return f"Planned inclination {p_inc:.1f} deg outside [82, 92] deg."
                if orb.eccentricity >= 0.95:
                    return f"Planned orbit eccentricity {orb.eccentricity:.3f} >= 0.95."
                if orb.periapsis_altitude / 1000.0 < 70.0:
                    return f"Planned Pe {orb.periapsis_altitude / 1000.0:.1f} km < 70 km."
                return None

            _validate_and_execute(
                ctx,
                craft,
                "Argus Duna 87 deg polar plane change",
                max_dv_ms=260.0,
                max_wait_s=max_wait_s,
                min_reserve_ms=500.0,
                check_orbit=_check_polar,
            )

            post_inc = math.degrees(craft.vessel.orbit.inclination)
            if not (80.0 <= post_inc <= 95.0):
                clear_nodes(ctx)
                craft.abort(f"Post-burn inclination {post_inc:.1f} deg outside [80, 95] deg.")

    if mission.step("tune_pe"):
        craft.require_vessel(part_name=ARGUS_MARKER, max_crew=0)
        if craft.vessel.parts.with_name(CARRIER_CORE):
            craft.abort(f"SAFETY ABORT: '{craft.vessel.name}' is still attached to Ares 2 carrier ({CARRIER_CORE}).")
        if craft.body_name != "Duna":
            craft.abort(f"Expected Duna SOI for tune_pe, currently at {craft.body_name}.")

        _arm_argus(ctx, craft)

        o = craft.vessel.orbit
        pe_km = o.periapsis_altitude / 1000.0
        ap_km = o.apoapsis_altitude / 1000.0
        if 320.0 <= pe_km <= 380.0 and ap_km <= 420.0:
            log.info("Already in ~350 km circular orbit (%.1f x %.1f km) — skipping tune_pe.", ap_km, pe_km)
        elif pe_km < 310.0 or pe_km > 390.0:
            # Guard both sides of Ap boundary: if within 180 s before Ap or just past Ap (still >= 85% of Ap),
            # burn immediately via x_from_now=60 s to avoid an apsis-boundary race or an extra orbit.
            near_ap = (o.altitude / 1000.0 >= 0.85 * ap_km) and (
                o.time_to_apoapsis < 180.0 or o.time_to_apoapsis > 0.5 * o.period
            )
            t_ref = "x_from_now" if near_ap else "apoapsis"
            try:
                change_periapsis(
                    ctx,
                    TARGET_ALT_KM,
                    time_ref=t_ref,
                    lead_time=60.0,
                    execute=False,
                    wait_comms=True,
                )
            except RuntimeError as exc:
                clear_nodes(ctx)
                craft.abort(f"Tune Pe -> 350 km planning failed: {exc}")

            def _check_pe(orb) -> str | None:
                n_pe = orb.periapsis_altitude / 1000.0
                if not (300.0 <= n_pe <= 400.0):
                    return f"Planned Pe {n_pe:.1f} km outside [300, 400] km."
                return None

            _validate_and_execute(
                ctx,
                craft,
                "Argus Duna tune Pe -> 350 km",
                max_dv_ms=90.0,
                max_wait_s=max(20.0 * 3_600.0, 1.25 * float(craft.vessel.orbit.period)),
                min_reserve_ms=450.0,
                check_orbit=_check_pe,
            )

            post_pe = craft.vessel.orbit.periapsis_altitude / 1000.0
            if not (300.0 <= post_pe <= 400.0):
                clear_nodes(ctx)
                craft.abort(f"Post-burn Pe {post_pe:.1f} km outside [300, 400] km.")
        else:
            log.info("Pe %.1f km already inside [310, 390] km — skipping tune_pe.", pe_km)

    if mission.step("circularize"):
        craft.require_vessel(part_name=ARGUS_MARKER, max_crew=0)
        if craft.vessel.parts.with_name(CARRIER_CORE):
            craft.abort(f"SAFETY ABORT: '{craft.vessel.name}' is still attached to Ares 2 carrier ({CARRIER_CORE}).")
        if craft.body_name != "Duna":
            craft.abort(f"Expected Duna SOI for circularize, currently at {craft.body_name}.")

        _arm_argus(ctx, craft)

        o = craft.vessel.orbit
        pe_km = o.periapsis_altitude / 1000.0
        ap_km = o.apoapsis_altitude / 1000.0
        if 300.0 <= pe_km <= 400.0 and 300.0 <= ap_km <= 400.0:
            log.info("Already circularized in 300-400 km band (%.1f x %.1f km) — skipping.", ap_km, pe_km)
        else:
            try:
                circularize(ctx, time_ref="periapsis", execute=False, wait_comms=True)
            except RuntimeError as exc:
                clear_nodes(ctx)
                craft.abort(f"Argus Duna 350 km circularization planning failed: {exc}")

            def _check_circ(orb) -> str | None:
                if orb.eccentricity >= 0.05:
                    return f"Planned circularization ecc={orb.eccentricity:.4f} >= 0.05."
                n_ap = orb.apoapsis_altitude / 1000.0
                n_pe = orb.periapsis_altitude / 1000.0
                if not (300.0 <= n_ap <= 400.0 and 300.0 <= n_pe <= 400.0):
                    return f"Planned orbit {n_ap:.1f} x {n_pe:.1f} km outside [300, 400] km."
                return None

            _validate_and_execute(
                ctx,
                craft,
                "Argus Duna 350 km polar circularization",
                max_dv_ms=350.0,
                max_wait_s=max(20.0 * 3_600.0, 1.25 * float(craft.vessel.orbit.period)),
                min_reserve_ms=450.0,
                check_orbit=_check_circ,
            )

            o = craft.vessel.orbit
            ap_km = o.apoapsis_altitude / 1000.0
            pe_km = o.periapsis_altitude / 1000.0
            inc_deg = math.degrees(o.inclination)
            if not (300.0 <= ap_km <= 420.0 and 300.0 <= pe_km <= 420.0) or inc_deg < 80.0:
                clear_nodes(ctx)
                craft.abort(
                    f"Post-circularization orbit out of bounds: {ap_km:.1f} x {pe_km:.1f} km @ {inc_deg:.1f} deg."
                )

    if mission.step("start_mapping"):
        craft.require_vessel(part_name=ARGUS_MARKER, max_crew=0)
        if craft.vessel.parts.with_name(CARRIER_CORE):
            craft.abort(f"SAFETY ABORT: '{craft.vessel.name}' is still attached to Ares 2 carrier ({CARRIER_CORE}).")
        if craft.body_name != "Duna":
            craft.abort(f"Expected Duna SOI for start_mapping, currently at {craft.body_name}.")

        _arm_argus(ctx, craft)
        craft.start_scansat()
        m700_ok = _trigger_m700_survey(craft.vessel)
        craft.screenshot("argus_duna_polar")

        active_scanners: list[str] = []
        if ctx.conn.scan_sat.available:
            active_scanners = [s.part.title for s in ctx.conn.scan_sat.scanners(craft.vessel) if s.active]

        v = craft.vessel
        o = v.orbit
        ec, ec_max = ctx.ec()
        sig_pct = v.comms.signal_strength * 100.0 if v.comms.can_communicate else 0.0
        log.info(
            "Argus Duna ONLINE: %.1f x %.1f km @ %.2f deg | Active SCANsat (%d): %s | M700 triggered=%s.",
            o.apoapsis_altitude / 1000.0,
            o.periapsis_altitude / 1000.0,
            math.degrees(o.inclination),
            len(active_scanners),
            ", ".join(active_scanners) if active_scanners else "none",
            m700_ok,
        )
        log.info(
            "Resources & Comms: rem dV %.0f m/s (~950-1,000 m/s reserved for Stage-2 Ike hop once Duna hits 100%%) | "
            "EC %.0f/%.0f | Sig %.0f%%.",
            craft.remaining_dv_ms,
            ec,
            ec_max,
            sig_pct,
        )
