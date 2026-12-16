"""Sisyphus 1 Mun Delivery — Deliver parked Sisyphus 1 + Ast. MPJ-627 to 50 x 50 km Mun orbit.

Starts in flight from Sisyphus 1's eccentric equatorial Kerbin orbit (~3,365 x 395 km,
43.72 t wet with Class B asteroid latched, RE-L10 Poodle, ~723 m/s KER dV).

Operator-authorized exception (this mission only):
  MechJeb's OperationTransfer (Hohmann Transfer planner) is intentionally bypassed for
  the Kerbin -> Mun injection because on Sisyphus 1's e ~ 0.60 eccentric orbit it
  schedules a ~539 m/s burn near apoapsis (3x the ~179 m/s periapsis burn, verified in
  logs/runs/20261216_194806_sisyphus_1_94efbe41.log). Instead, tmi_transfer computes
  the next phase-aligned Kerbin periapsis pass dynamically, rails-warps to T-10 min, and
  places a pure prograde maneuver node verified against KSP's own patched-conic solver
  (node.orbit.next_orbit). All burn execution, attitude hold, course correction, and Mun
  circularization remain strictly under MechJeb (execute_next_node,
  OperationCourseCorrection, OperationCircularize) with zero bespoke flight loops.

Steps:
  1. tmi_transfer: Dynamically locate the earliest Pe pass where Mun leads Lon_Pe by
     ~94.7 deg (<= 18 deg), warp to T-10 min, scan a pure prograde Pe node against
     KSP's patched-conic solver for a prograde Mun encounter near 50 km Pe, guard dV/UT,
     and execute via MechJeb.
  2. course_correction: Skip if post-TMI Mun encounter is already prograde within
     35..65 km Pe; otherwise run guarded MechJeb OperationCourseCorrection(50 km).
  3. visual_check: Log predicted Mun encounter geometry and pause at wait_for_player
     for operator Map View inspection before SOI warp; re-validate safe Mun encounter
     after Continue (abort if invalid).
  4. mun_capture: Rails-warp into Mun SOI, verify safe Pe >= 20 km, plan and execute
     guarded MechJeb OperationCircularize at Mun periapsis into a ~50 x 50 km orbit.
  5. stabilize: Disarm Smart A.S.S., hold stock SAS Stability Assist for 15 s (contract
     10 s stability check), capture photo op, and log final orbit & contract status.
"""

from __future__ import annotations

import math
from pathlib import Path
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fsw import Mission, Ok, maneuver, warp
from fsw.log import get_logger

log = get_logger("sisyphus_1_mun")

CLAW_PART = "GrapplingDevice"
POODLE_PART = "liquidEngine2-2.v2"
CONTRACT_SUBSTR = "Class B asteroid"

# Dynamic Pe-aligned TMI window parameters (Kerbin eccentric orbit -> Mun trailing SOI).
TARGET_MUN_LEAD_DEG = 94.7
MAX_PHASE_ERR_DEG = 18.0
MAX_PE_PASSES = 45
MIN_PE_LEAD_S = 180.0
TMI_WARP_LEAD_S = 600.0

# Target Mun orbit and hard pre/post-burn guard thresholds.
TARGET_MUN_PE_KM = 50.0
SCAN_MIN_PE_KM = 30.0
SCAN_MAX_PE_KM = 250.0
MCC_SKIP_MIN_PE_KM = 35.0
MCC_SKIP_MAX_PE_KM = 65.0

MAX_TMI_DV_MS = 215.0
MAX_TMI_WAIT_S = 3_600.0
MIN_POST_TMI_DV_RESERVE_MS = 250.0
MIN_POST_BURN_DV_MS = 240.0

MAX_MCC_DV_MS = 60.0
MAX_MCC_WAIT_S = 14_400.0
MIN_MCC_PE_KM = 25.0
MAX_MCC_PE_KM = 80.0

MIN_SAFE_MUN_PE_KM = 20.0
MAX_CIRC_DV_MS = 330.0
MAX_CIRC_WAIT_S = 21_600.0
MIN_POST_CIRC_DV_RESERVE_MS = 10.0
MAX_PLANNED_CIRC_ECC = 0.10
MAX_FINAL_CIRC_ECC = 0.15
MAX_FINAL_MUN_AP_KM = 2_000.0
STABILITY_HOLD_S = 15.0


def _find_tmi_pe_window(ctx) -> tuple[int, float, float, float]:
    """Scan upcoming Kerbin Pe passes (k=0..45) for the earliest Mun phase alignment."""
    sc = ctx.sc
    v_orb = ctx.vessel.orbit
    if v_orb.body.name != "Kerbin" or v_orb.eccentricity >= 1.0:
        raise RuntimeError(
            f"Expected closed Kerbin orbit for TMI window scan (body={v_orb.body.name}, ecc={v_orb.eccentricity:.3f})."
        )
    mun_orb = sc.bodies["Mun"].orbit
    ut_now = float(sc.ut)
    t_pe_0 = ut_now + float(v_orb.time_to_periapsis)
    period = float(v_orb.period)
    lon_pe = (float(v_orb.longitude_of_ascending_node) + float(v_orb.argument_of_periapsis)) % (2.0 * math.pi)
    mun_base = float(mun_orb.longitude_of_ascending_node) + float(mun_orb.argument_of_periapsis)

    best: tuple[int, float, float, float] | None = None
    for k in range(MAX_PE_PASSES + 1):
        t_pe = t_pe_0 + k * period
        if (t_pe - ut_now) < MIN_PE_LEAD_S:
            continue
        lon_mun = (mun_base + float(mun_orb.mean_anomaly_at_ut(t_pe))) % (2.0 * math.pi)
        lead_deg = math.degrees((lon_mun - lon_pe) % (2.0 * math.pi))
        err_deg = ((lead_deg - TARGET_MUN_LEAD_DEG + 180.0) % 360.0) - 180.0
        if abs(err_deg) <= MAX_PHASE_ERR_DEG:
            if best is None or abs(err_deg) < abs(best[3]):
                best = (k, t_pe, lead_deg, err_deg)
        elif best is not None:
            # Stop after the first contiguous phase-aligned window so we take the earliest pass.
            break

    if best is None:
        raise RuntimeError(
            f"No Kerbin Pe pass within +/-{MAX_PHASE_ERR_DEG:.0f} deg of {TARGET_MUN_LEAD_DEG:.1f} deg "
            f"Mun lead found in the next {MAX_PE_PASSES} orbits."
        )
    return best


def _plan_pe_tmi_node(ctx) -> tuple[float, float, float, float]:
    """Scan a pure prograde Pe node against KSP's patched-conic solver and leave only the best node."""
    sc = ctx.sc
    v = ctx.vessel
    t_pe_now = float(sc.ut) + float(v.orbit.time_to_periapsis)
    maneuver.clear_nodes(ctx)

    def _scan(ut_offsets: tuple[float, ...], dv_start: float, dv_stop: float, dv_step: float):
        best_hit: tuple[float, float, float, float, float] | None = None
        probe = v.control.add_node(t_pe_now, prograde=dv_start, normal=0.0, radial=0.0)
        try:
            n_steps = int(round((dv_stop - dv_start) / dv_step)) + 1
            for dt in ut_offsets:
                cand_ut = t_pe_now + dt
                if cand_ut < float(sc.ut) + 60.0:
                    continue
                probe.ut = cand_ut
                for i in range(n_steps):
                    dv = dv_start + i * dv_step
                    probe.prograde = dv
                    time.sleep(0.05)
                    nxt = probe.orbit.next_orbit
                    if nxt is None or nxt.body.name != "Mun":
                        continue
                    inc_deg = math.degrees(float(nxt.inclination))
                    if inc_deg >= 90.0:
                        continue
                    pe_km = float(nxt.periapsis_altitude) / 1000.0
                    if SCAN_MIN_PE_KM <= pe_km <= SCAN_MAX_PE_KM:
                        score = abs(pe_km - TARGET_MUN_PE_KM)
                        if best_hit is None or score < best_hit[0]:
                            best_hit = (score, cand_ut, dv, pe_km, inc_deg)
        finally:
            maneuver.clear_nodes(ctx)
        return best_hit

    # Primary scan right at Pe (172.0..188.0 m/s in 0.5 m/s steps).
    hit = _scan((0.0,), 172.0, 188.0, 0.5)
    # Fallback 1: small +/-1.5 min UT micro-trim around Pe if needed.
    if hit is None:
        log.info("Primary Pe scan found no Mun encounter in 30..250 km Pe; trying +/-90 s UT micro-trim.")
        hit = _scan((-90.0, -45.0, 45.0, 90.0), 172.0, 188.0, 1.0)
    # Fallback 2: broadened dV bracket for higher phase-error edge cases.
    if hit is None:
        log.info("Micro-trim scan found no Mun encounter; widening prograde bracket to 168..202 m/s.")
        hit = _scan((0.0, -90.0, 90.0), 168.0, 202.0, 1.0)
    if hit is None:
        raise RuntimeError(
            "Patched-conic scan found no prograde Mun encounter (30..250 km Pe) near upcoming periapsis."
        )

    # Fine 0.1 m/s polish around best_dv at best_ut to tighten Mun Pe toward 50 km.
    _, best_ut, best_dv, best_pe_km, best_inc_deg = hit
    fine = _scan((best_ut - t_pe_now,), max(165.0, best_dv - 0.5), min(210.0, best_dv + 0.5), 0.1)
    if fine is not None:
        _, best_ut, best_dv, best_pe_km, best_inc_deg = fine

    maneuver.clear_nodes(ctx)
    v.control.add_node(best_ut, prograde=best_dv, normal=0.0, radial=0.0)
    time.sleep(0.15)
    return best_ut, best_dv, best_pe_km, best_inc_deg


def _execute_and_verify_burn(craft, ctx, label: str) -> None:
    """Execute the single active maneuver node via MechJeb and abort on burnout or early cancel."""
    res = maneuver.execute_next_node(ctx)
    if not isinstance(res, Ok):
        maneuver.clear_nodes(ctx)
        craft.abort(f"{label} did not complete cleanly: {res}")

    leftover = list(craft.vessel.control.nodes)
    if leftover and float(leftover[0].remaining_delta_v) > 5.0:
        rem = float(leftover[0].remaining_delta_v)
        maneuver.clear_nodes(ctx)
        craft.abort(
            f"{label} ended early with {rem:.1f} m/s unexecuted on the maneuver node — aborting."
        )
    maneuver.clear_nodes(ctx)


with Mission("Sisyphus 1 Mun Delivery") as mission:
    craft = mission.craft()
    ctx = mission.ctx
    assert ctx is not None

    if mission.step("tmi_transfer"):
        craft.require_vessel(part_name=CLAW_PART, max_crew=0)
        craft.set_control_from_root()
        craft.activate_engines(part_name=POODLE_PART)

        if craft.body_name == "Mun":
            log.info("Already in Mun SOI — skipping TMI.")
        else:
            if craft.body_name != "Kerbin":
                craft.abort(f"Expected Kerbin SOI for TMI, currently in {craft.body_name} SOI.")

            ctx.sc.target_body = ctx.sc.bodies["Mun"]
            time.sleep(0.2)

            cur_nxt = craft.vessel.orbit.next_orbit
            if cur_nxt is not None and cur_nxt.body.name == "Mun":
                log.info(
                    "Existing Mun encounter detected (Pe=%.1f km, Inc=%.1f deg, T-SOI=%.2f h) — skipping TMI burn.",
                    cur_nxt.periapsis_altitude / 1000.0,
                    math.degrees(cur_nxt.inclination),
                    craft.vessel.orbit.time_to_soi_change / 3600.0,
                )
            else:
                ap_km = craft.vessel.orbit.apoapsis_altitude / 1000.0
                if ap_km > 8_000.0:
                    craft.abort(
                        f"Apoapsis is already {ap_km:.1f} km without a Mun encounter — refusing to double-burn TMI."
                    )

                # Operator-authorized bypass of MechJeb OperationTransfer for this mission only:
                # on Sisyphus 1's e ~ 0.60 orbit OperationTransfer places a ~539 m/s burn near
                # apoapsis instead of the ~179 m/s periapsis burn. We locate the phase-aligned
                # Pe pass dynamically, warp to T-10 min, and verify a pure prograde node with
                # KSP's own patched-conic solver before handing execution to MechJeb.
                try:
                    pe_k, t_pe, lead_deg, err_deg = _find_tmi_pe_window(ctx)
                except RuntimeError as exc:
                    craft.abort(str(exc))

                wait_h = (t_pe - float(ctx.sc.ut)) / 3600.0
                log.info(
                    "Selected TMI Pe pass k=%d in %.2f h (Mun lead %.1f deg, err %+.1f deg vs %.1f deg) | KER dV=%.0f m/s.",
                    pe_k,
                    wait_h,
                    lead_deg,
                    err_deg,
                    TARGET_MUN_LEAD_DEG,
                    craft.remaining_dv_ms,
                )
                warp.warp_to(ctx, t_pe, lead_s=TMI_WARP_LEAD_S, label=f"TMI Pe pass k={pe_k}")

                t_pe_upcoming = float(ctx.sc.ut) + float(craft.vessel.orbit.time_to_periapsis)
                if abs(t_pe_upcoming - t_pe) > 900.0:
                    craft.abort(
                        f"Not at target TMI Pe pass k={pe_k} after warp "
                        f"(delta={(t_pe - t_pe_upcoming) / 3600.0:+.2f} h — ensure warp is enabled)."
                    )

                try:
                    _plan_pe_tmi_node(ctx)
                except RuntimeError as exc:
                    maneuver.clear_nodes(ctx)
                    craft.abort(str(exc))

                nodes = list(craft.vessel.control.nodes)
                if not nodes:
                    craft.abort("TMI node disappeared after patched-conic selection.")
                node = nodes[0]
                node_dv = float(node.delta_v)
                node_wait_s = float(node.ut) - float(ctx.sc.ut)
                rem_dv = craft.remaining_dv_ms
                nxt = node.orbit.next_orbit

                if (
                    nxt is None
                    or nxt.body.name != "Mun"
                    or float(nxt.periapsis_altitude) < MIN_MCC_PE_KM * 1000.0
                    or math.degrees(float(nxt.inclination)) >= 90.0
                ):
                    maneuver.clear_nodes(ctx)
                    craft.abort(
                        f"TMI pre-burn guard failed: invalid Mun encounter "
                        f"(body={nxt.body.name if nxt else 'None'}, "
                        f"Pe={(nxt.periapsis_altitude / 1000.0) if nxt else -1.0:.1f} km)."
                    )
                if node_dv > MAX_TMI_DV_MS or node_dv > rem_dv - MIN_POST_TMI_DV_RESERVE_MS:
                    maneuver.clear_nodes(ctx)
                    craft.abort(
                        f"TMI pre-burn dV guard failed: node={node_dv:.1f} m/s "
                        f"(max {MAX_TMI_DV_MS:.0f} m/s, avail {rem_dv:.0f} m/s minus {MIN_POST_TMI_DV_RESERVE_MS:.0f} m/s reserve)."
                    )
                if not (0.0 <= node_wait_s <= MAX_TMI_WAIT_S):
                    maneuver.clear_nodes(ctx)
                    craft.abort(
                        f"TMI pre-burn UT guard failed: T-{node_wait_s:.0f} s outside 0..{MAX_TMI_WAIT_S:.0f} s."
                    )

                log.info(
                    "Planned Pe TMI node: dV=%.1f m/s at T-%.0f s -> Mun Pe=%.1f km (Inc=%.1f deg) | KER dV=%.0f m/s.",
                    node_dv,
                    node_wait_s,
                    float(nxt.periapsis_altitude) / 1000.0,
                    math.degrees(float(nxt.inclination)),
                    rem_dv,
                )
                _execute_and_verify_burn(craft, ctx, "Pe-aligned Mun TMI")

                post_nxt = craft.vessel.orbit.next_orbit
                post_dv = craft.remaining_dv_ms
                if post_nxt is None or post_nxt.body.name != "Mun":
                    craft.abort(
                        f"Post-TMI verification failed: no Mun encounter "
                        f"(next_orbit={post_nxt.body.name if post_nxt else 'None'}, KER dV={post_dv:.0f} m/s)."
                    )
                if post_dv < MIN_POST_BURN_DV_MS:
                    craft.abort(
                        f"Post-TMI dV guard failed: only {post_dv:.0f} m/s remaining (< {MIN_POST_BURN_DV_MS:.0f} m/s capture floor)."
                    )
                log.info(
                    "TMI complete: Mun encounter Pe=%.1f km | Inc=%.1f deg | T-SOI=%.2f h | KER dV=%.0f m/s.",
                    post_nxt.periapsis_altitude / 1000.0,
                    math.degrees(post_nxt.inclination),
                    craft.vessel.orbit.time_to_soi_change / 3600.0,
                    post_dv,
                )

    if mission.step("course_correction"):
        craft.require_vessel(part_name=CLAW_PART, max_crew=0)
        craft.set_control_from_root()
        craft.activate_engines(part_name=POODLE_PART)

        if craft.body_name == "Mun":
            log.info("Already in Mun SOI — skipping course correction.")
        else:
            if craft.body_name != "Kerbin":
                craft.abort(f"Expected Kerbin SOI for course correction, currently in {craft.body_name} SOI.")
            nxt = craft.vessel.orbit.next_orbit
            if nxt is None or nxt.body.name != "Mun":
                craft.abort(
                    f"No Mun encounter active for course correction "
                    f"(next_orbit={nxt.body.name if nxt else 'None'})."
                )

            cur_pe_km = float(nxt.periapsis_altitude) / 1000.0
            cur_inc_deg = math.degrees(float(nxt.inclination))
            if cur_inc_deg < 90.0 and MCC_SKIP_MIN_PE_KM <= cur_pe_km <= MCC_SKIP_MAX_PE_KM:
                log.info(
                    "Mun encounter already inside %.0f..%.0f km prograde corridor (Pe=%.1f km, Inc=%.1f deg) — skipping MCC.",
                    MCC_SKIP_MIN_PE_KM,
                    MCC_SKIP_MAX_PE_KM,
                    cur_pe_km,
                    cur_inc_deg,
                )
            else:
                ctx.sc.target_body = ctx.sc.bodies["Mun"]
                time.sleep(0.2)
                maneuver.clear_nodes(ctx)
                op = ctx.mj.maneuver_planner.operation_course_correction
                op.final_periapsis_altitude = TARGET_MUN_PE_KM * 1000.0
                op.make_nodes()
                time.sleep(0.15)

                nodes = list(craft.vessel.control.nodes)
                err = (op.error_message or "").strip()
                if err and not (nodes and err.lower().startswith("warning:")):
                    maneuver.clear_nodes(ctx)
                    craft.abort(f"MechJeb OperationCourseCorrection({TARGET_MUN_PE_KM:.0f} km) failed: {err}")
                if not nodes:
                    craft.abort("MechJeb OperationCourseCorrection created no maneuver node.")

                node = nodes[0]
                node_dv = float(node.delta_v)
                node_wait_s = float(node.ut) - float(ctx.sc.ut)
                rem_dv = craft.remaining_dv_ms
                n_nxt = node.orbit.next_orbit
                n_pe_km = float(n_nxt.periapsis_altitude) / 1000.0 if n_nxt is not None else -1.0
                n_inc_deg = math.degrees(float(n_nxt.inclination)) if n_nxt is not None else 180.0

                if node_dv > MAX_MCC_DV_MS or node_dv > rem_dv - MIN_POST_BURN_DV_MS:
                    maneuver.clear_nodes(ctx)
                    craft.abort(
                        f"MCC pre-burn dV guard failed: node={node_dv:.1f} m/s "
                        f"(max {MAX_MCC_DV_MS:.0f} m/s, avail {rem_dv:.0f} m/s)."
                    )
                if not (0.0 <= node_wait_s <= MAX_MCC_WAIT_S):
                    maneuver.clear_nodes(ctx)
                    craft.abort(
                        f"MCC pre-burn UT guard failed: T-{node_wait_s:.0f} s outside 0..{MAX_MCC_WAIT_S:.0f} s."
                    )
                if (
                    n_nxt is None
                    or n_nxt.body.name != "Mun"
                    or n_inc_deg >= 90.0
                    or not (MIN_MCC_PE_KM <= n_pe_km <= MAX_MCC_PE_KM)
                ):
                    maneuver.clear_nodes(ctx)
                    craft.abort(
                        f"MCC pre-burn encounter guard failed: body={n_nxt.body.name if n_nxt else 'None'}, "
                        f"Pe={n_pe_km:.1f} km (need {MIN_MCC_PE_KM:.0f}..{MAX_MCC_PE_KM:.0f} km), Inc={n_inc_deg:.1f} deg."
                    )

                log.info(
                    "Executing Mun course correction: dV=%.1f m/s at T-%.0f s -> Mun Pe=%.1f km (Inc=%.1f deg).",
                    node_dv,
                    node_wait_s,
                    n_pe_km,
                    n_inc_deg,
                )
                _execute_and_verify_burn(craft, ctx, "Mun course correction")

                post_nxt = craft.vessel.orbit.next_orbit
                post_dv = craft.remaining_dv_ms
                if (
                    post_nxt is None
                    or post_nxt.body.name != "Mun"
                    or float(post_nxt.periapsis_altitude) < MIN_MCC_PE_KM * 1000.0
                    or math.degrees(float(post_nxt.inclination)) >= 90.0
                ):
                    craft.abort(
                        f"Post-MCC verification failed: body={post_nxt.body.name if post_nxt else 'None'}, "
                        f"Pe={(post_nxt.periapsis_altitude / 1000.0) if post_nxt else -1.0:.1f} km."
                    )
                if post_dv < MIN_POST_BURN_DV_MS:
                    craft.abort(
                        f"Post-MCC dV guard failed: {post_dv:.0f} m/s remaining (< {MIN_POST_BURN_DV_MS:.0f} m/s floor)."
                    )
                log.info(
                    "Course correction complete: Mun Pe=%.1f km | Inc=%.1f deg | KER dV=%.0f m/s.",
                    post_nxt.periapsis_altitude / 1000.0,
                    math.degrees(post_nxt.inclination),
                    post_dv,
                )

    if mission.step("visual_check"):
        craft.require_vessel(part_name=CLAW_PART, max_crew=0)
        if craft.body_name == "Mun":
            pe_km = float(craft.vessel.orbit.periapsis_altitude) / 1000.0
            if pe_km < MIN_SAFE_MUN_PE_KM:
                craft.abort(f"Unsafe Mun Pe {pe_km:.1f} km (< {MIN_SAFE_MUN_PE_KM:.0f} km) in Mun SOI.")
            log.info("Already in Mun SOI (Pe=%.1f km) — proceeding to capture.", pe_km)
        else:
            if craft.body_name != "Kerbin":
                craft.abort(f"Expected Kerbin SOI at visual check, currently in {craft.body_name} SOI.")
            nxt = craft.vessel.orbit.next_orbit
            if nxt is None or nxt.body.name != "Mun":
                craft.abort(
                    f"No Mun encounter present at visual check (next_orbit={nxt.body.name if nxt else 'None'})."
                )
            pred_pe_km = float(nxt.periapsis_altitude) / 1000.0
            pred_inc_deg = math.degrees(float(nxt.inclination))
            t_soi_h = float(craft.vessel.orbit.time_to_soi_change) / 3600.0
            rem_dv = craft.remaining_dv_ms
            log.info(
                "Pre-SOI visual check: Mun Pe=%.1f km | Inc=%.1f deg | T-SOI=%.2f h | KER dV=%.0f m/s.",
                pred_pe_km,
                pred_inc_deg,
                t_soi_h,
                rem_dv,
            )
            mission.wait_for_player(
                f"Map View check before Mun SOI warp: predicted Mun Pe={pred_pe_km:.1f} km, "
                f"Inc={pred_inc_deg:.1f} deg, T-SOI={t_soi_h:.2f} h, KER dV={rem_dv:.0f} m/s. "
                "Verify clean prograde Mun encounter, then press Continue to warp and circularize."
            )

            # Re-validate vessel focus and encounter safety after operator Continue (never fall through).
            craft.require_vessel(part_name=CLAW_PART, max_crew=0)
            if craft.body_name == "Mun":
                pe_after_km = float(craft.vessel.orbit.periapsis_altitude) / 1000.0
                if pe_after_km < MIN_SAFE_MUN_PE_KM:
                    craft.abort(
                        f"Post-check Mun Pe {pe_after_km:.1f} km is below {MIN_SAFE_MUN_PE_KM:.0f} km safety floor."
                    )
            elif craft.body_name == "Kerbin":
                nxt_after = craft.vessel.orbit.next_orbit
                if (
                    nxt_after is None
                    or nxt_after.body.name != "Mun"
                    or float(nxt_after.periapsis_altitude) < MIN_SAFE_MUN_PE_KM * 1000.0
                ):
                    craft.abort(
                        f"Post-check encounter invalid: body={nxt_after.body.name if nxt_after else 'None'}, "
                        f"Pe={(nxt_after.periapsis_altitude / 1000.0) if nxt_after else -1.0:.1f} km "
                        f"(need Mun Pe >= {MIN_SAFE_MUN_PE_KM:.0f} km)."
                    )
            else:
                craft.abort(f"Unexpected SOI after visual check: {craft.body_name}.")

    if mission.step("mun_capture"):
        craft.require_vessel(part_name=CLAW_PART, max_crew=0)
        craft.set_control_from_root()
        craft.activate_engines(part_name=POODLE_PART)

        if craft.body_name == "Kerbin":
            nxt = craft.vessel.orbit.next_orbit
            if (
                nxt is None
                or nxt.body.name != "Mun"
                or float(nxt.periapsis_altitude) < MIN_SAFE_MUN_PE_KM * 1000.0
            ):
                craft.abort(
                    f"Refusing SOI warp without safe Mun encounter: body={nxt.body.name if nxt else 'None'}, "
                    f"Pe={(nxt.periapsis_altitude / 1000.0) if nxt else -1.0:.1f} km."
                )
            craft.warp_to_soi("Mun", lead_s=30.0)

        if craft.body_name != "Mun":
            craft.abort(f"Expected Mun SOI for capture, currently in {craft.body_name} SOI.")

        orb = craft.vessel.orbit
        pe_km = float(orb.periapsis_altitude) / 1000.0
        ap_km = float(orb.apoapsis_altitude) / 1000.0
        ecc = float(orb.eccentricity)
        if pe_km < MIN_SAFE_MUN_PE_KM:
            craft.abort(
                f"Impact trajectory in Mun SOI: Pe={pe_km:.1f} km (< {MIN_SAFE_MUN_PE_KM:.0f} km floor)."
            )

        if ecc < MAX_FINAL_CIRC_ECC and math.isfinite(ap_km) and 0.0 <= ap_km < MAX_FINAL_MUN_AP_KM:
            log.info(
                "Already captured and circularized in Mun orbit (Ap=%.1f km x Pe=%.1f km, ecc=%.4f).",
                ap_km,
                pe_km,
                ecc,
            )
        else:
            maneuver.clear_nodes(ctx)
            op = ctx.mj.maneuver_planner.operation_circularize
            op.time_selector.time_reference = ctx.mj.TimeReference.periapsis
            op.make_nodes()
            time.sleep(0.15)

            nodes = list(craft.vessel.control.nodes)
            err = (op.error_message or "").strip()
            if err and not (nodes and err.lower().startswith("warning:")):
                maneuver.clear_nodes(ctx)
                craft.abort(f"MechJeb OperationCircularize(periapsis) failed: {err}")
            if not nodes:
                craft.abort("MechJeb OperationCircularize created no maneuver node.")

            node = nodes[0]
            node_dv = float(node.delta_v)
            node_wait_s = float(node.ut) - float(ctx.sc.ut)
            rem_dv = craft.remaining_dv_ms
            pred_ecc = float(node.orbit.eccentricity)
            pred_ap_km = float(node.orbit.apoapsis_altitude) / 1000.0
            pred_pe_km = float(node.orbit.periapsis_altitude) / 1000.0

            if node_dv > MAX_CIRC_DV_MS or node_dv > rem_dv - MIN_POST_CIRC_DV_RESERVE_MS:
                maneuver.clear_nodes(ctx)
                craft.abort(
                    f"Mun circularize dV guard failed: node={node_dv:.1f} m/s "
                    f"(max {MAX_CIRC_DV_MS:.0f} m/s, avail {rem_dv:.0f} m/s minus {MIN_POST_CIRC_DV_RESERVE_MS:.0f} m/s)."
                )
            if not (0.0 <= node_wait_s <= MAX_CIRC_WAIT_S):
                maneuver.clear_nodes(ctx)
                craft.abort(
                    f"Mun circularize UT guard failed: T-{node_wait_s:.0f} s outside 0..{MAX_CIRC_WAIT_S:.0f} s."
                )
            if pred_ecc >= MAX_PLANNED_CIRC_ECC or not (math.isfinite(pred_ap_km) and 0.0 <= pred_ap_km < MAX_FINAL_MUN_AP_KM):
                maneuver.clear_nodes(ctx)
                craft.abort(
                    f"Mun circularize post-node orbit guard failed: ecc={pred_ecc:.3f} (need < {MAX_PLANNED_CIRC_ECC:.2f}), "
                    f"Ap={pred_ap_km:.1f} km (need 0..{MAX_FINAL_MUN_AP_KM:.0f} km)."
                )

            log.info(
                "Executing Mun circularization at Pe: dV=%.1f m/s at T-%.0f s -> %.1f x %.1f km (ecc=%.4f) | KER dV=%.0f m/s.",
                node_dv,
                node_wait_s,
                pred_ap_km,
                pred_pe_km,
                pred_ecc,
                rem_dv,
            )
            _execute_and_verify_burn(craft, ctx, "Mun periapsis circularization")

            final_orb = craft.vessel.orbit
            f_ap_km = float(final_orb.apoapsis_altitude) / 1000.0
            f_pe_km = float(final_orb.periapsis_altitude) / 1000.0
            f_ecc = float(final_orb.eccentricity)
            if (
                craft.body_name != "Mun"
                or f_ecc >= MAX_FINAL_CIRC_ECC
                or f_pe_km < MIN_SAFE_MUN_PE_KM
                or not (math.isfinite(f_ap_km) and 0.0 <= f_ap_km < MAX_FINAL_MUN_AP_KM)
            ):
                craft.abort(
                    f"Post-capture verification failed: body={craft.body_name}, "
                    f"Ap={f_ap_km:.1f} km, Pe={f_pe_km:.1f} km, ecc={f_ecc:.4f}."
                )
            log.info(
                "Mun circularization verified: Ap=%.1f km x Pe=%.1f km | Inc=%.2f deg | ecc=%.4f | KER dV=%.0f m/s.",
                f_ap_km,
                f_pe_km,
                math.degrees(final_orb.inclination),
                f_ecc,
                craft.remaining_dv_ms,
            )

    if mission.step("stabilize"):
        craft.require_vessel(part_name=CLAW_PART, max_crew=0)
        orb = craft.vessel.orbit
        ap_km = float(orb.apoapsis_altitude) / 1000.0
        pe_km = float(orb.periapsis_altitude) / 1000.0
        ecc = float(orb.eccentricity)
        if (
            craft.body_name != "Mun"
            or ecc >= MAX_FINAL_CIRC_ECC
            or pe_km < MIN_SAFE_MUN_PE_KM
            or not (math.isfinite(ap_km) and 0.0 <= ap_km < MAX_FINAL_MUN_AP_KM)
        ):
            craft.abort(
                f"Cannot stabilize: vessel not in safe circular Mun orbit "
                f"(body={craft.body_name}, Ap={ap_km:.1f} km, Pe={pe_km:.1f} km, ecc={ecc:.4f})."
            )

        craft.stop_warp()
        craft.vessel.control.throttle = 0.0
        maneuver.set_smart_ass(ctx, "off")
        craft.vessel.control.sas = True
        time.sleep(0.2)
        craft.vessel.control.sas_mode = ctx.sc.SASMode.stability_assist

        log.info("Holding stock SAS Stability Assist with zero thrust/warp for %.0f s (contract stability check)...", STABILITY_HOLD_S)
        time.sleep(STABILITY_HOLD_S)

        craft.screenshot("sisyphus_1_mun_orbit")
        contract_active = craft.has_contract(CONTRACT_SUBSTR)
        contract_note = "still active (check contract panel)" if contract_active else "COMPLETED (cleared from active contracts)"
        log.info(
            "Sisyphus 1 Mun delivery COMPLETE: Ap=%.1f km x Pe=%.1f km | Inc=%.2f deg | ecc=%.4f | "
            "Mass=%.2f t | KER dV=%.0f m/s | Asteroid contract: %s.",
            craft.vessel.orbit.apoapsis_altitude / 1000.0,
            craft.vessel.orbit.periapsis_altitude / 1000.0,
            math.degrees(craft.vessel.orbit.inclination),
            craft.vessel.orbit.eccentricity,
            craft.vessel.mass / 1000.0,
            craft.remaining_dv_ms,
            contract_note,
        )
