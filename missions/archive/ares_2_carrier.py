"""Ares 2 Carrier — Kronos 1 Launch, Duna Transfer, Capture, Argus Duna & 3x Iris Duna Deployment.

Single-vessel carrier script (Rule #4: operator PAW-decouples each payload and runs child scripts):
  1. launch          : Launch Ares 2 (249.3 t) on Kronos 1 to 125 km equatorial LKO (stop_at='s2',
                       fairing @ 55 km; selectively extend S2 + Argus solar arrays while keeping
                       Iris Duna K2 wings stowed inside interstage, and enable S2 cryo cooling).
  2. duna_transfer   : Plan & guard Kerbin -> Duna interplanetary Hohmann transfer (with <=30 d
                       ASAP fallback if wait_for_phase_angle exceeds 30 d) on Kronos 1 S2.
  3. sun_mcc         : Warp to Sun SOI, target Duna, plan & execute guarded 250 km equatorial MCC
                       (verifying prograde arrival and no pre-Pe Ike SOI clip).
  4. duna_capture    : Warp to Duna SOI, guard Pe >= 70 km, capture at Pe into 5,000 km Ap orbit
                       (rejecting Ike SOI photobomb captures), log Orbit Duna contract status.
  5. deploy_argus    : Coast to Ap - 600 s, check for upcoming Ike SOI, orient Normal, pause (#1)
                       for operator PAW decouple of Argus Duna (EP-18) + `argus_duna.py`.
  6. resonant_setup  : Raise Pe -> 5,000 km (immediately if still near Ap, else at Ap; above Ike's
                       4,026 km SOI ceiling), then raise Ap -> 7,249.44 km at Pe (4/3 resonant).
  7. deploy_iris_1..3: On 3 consecutive Pe passes (Pe - 600 s), orient Normal and pause (#2-#4)
                       for operator PAW decouple of each Iris Duna (EP-12) + `iris_duna_sat.py`.
  8. carrier_disposal: Verify 0 payloads remain attached, coast to Ap - 300 s, burn retrograde to
                       Pe -50 km (rejecting Ike SOI intercepts) for zero-debris Duna disposal.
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
    change_periapsis,
    clear_nodes,
    course_correction,
    execute_next_node,
    set_smart_ass,
    warp_to,
)
from fsw.log import get_logger

log = get_logger("ares_2_carrier")

CARRIER_CORE = "restock-drone-core-375-1"
S2_ENGINE = "cryoengine-vulture-1"
ARGUS_MARKER = "scansat-resources-hyperion-1"
IRIS_MARKER = "RelayAntenna100"
SAFE_SOLAR_PARTS = ("solarPanels2", "solarPanelOX10L")

KERBIN_DAY_S = 21_600.0
LKO_ALT_KM = 125.0  # Cleanly above Kerbin's 120 km warp floor (>= 100x rails warp)
MIN_LKO_DV_MS = 2_200.0
DUNA_MCC_PE_KM = 250.0
CAPTURE_AP_KM = 5_000.0
CAPTURE_PARK_AP_KM = 1_400.0  # Strictly below Ike's 1,734 km SOI floor (Ike-safe fallback capture)
RELAY_PE_KM = 5_000.0
RESONANT_AP_KM = 7_249.44  # Exact 4/3 resonant Ap for 5,000 km circular Duna ring (R_duna = 320 km)
DISPOSAL_PE_KM = -50.0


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
    """Enforce hard pre-execution dV/UT/orbit guards (against S2 stage dV), execute, verify zero early cancel."""
    nodes = craft.vessel.control.nodes
    if not nodes:
        clear_nodes(ctx)
        craft.abort(f"{label}: MechJeb created no maneuver node.")

    node = nodes[0]
    dv = float(node.delta_v)
    wait_s = float(node.ut - ctx.sc.ut)
    stage_dv = float(craft.stage_dv_ms)

    if dv > max_dv_ms:
        clear_nodes(ctx)
        craft.abort(f"{label}: planned dV {dv:.1f} m/s exceeds budget {max_dv_ms:.1f} m/s.")
    if min_reserve_ms > 0.0 and stage_dv > 0.0 and dv > stage_dv - min_reserve_ms:
        clear_nodes(ctx)
        craft.abort(
            f"{label}: planned dV {dv:.1f} m/s breaches S2 reserve "
            f"(S2 stage dV {stage_dv:.0f} m/s, need {min_reserve_ms:.0f} m/s reserve)."
        )
    if wait_s < 0.0 or wait_s > max_wait_s:
        clear_nodes(ctx)
        craft.abort(
            f"{label}: planned burn wait {wait_s / KERBIN_DAY_S:.2f} d "
            f"outside [0, {max_wait_s / KERBIN_DAY_S:.1f} d]."
        )
    if check_orbit is not None:
        err = check_orbit(node.orbit)
        if err:
            clear_nodes(ctx)
            craft.abort(f"{label}: {err}")

    log.info(
        "%s guarded & GO: dV %.1f m/s (budget %.0f) | T-%.1f min (%.2f d) | S2 dV %.0f m/s.",
        label,
        dv,
        max_dv_ms,
        wait_s / 60.0,
        wait_s / KERBIN_DAY_S,
        stage_dv,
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


def _deploy_carrier_power(vessel) -> None:
    """Extend ONLY S2 solarPanels2 + Argus OX-10L (keeping Iris K2 wings stowed) and enable S2 cryo cooling."""
    deployed = 0
    for part_name in SAFE_SOLAR_PARTS:
        for part in vessel.parts.with_name(part_name):
            sp = part.solar_panel
            if sp is not None and sp.deployable and not sp.deployed:
                sp.deployed = True
                deployed += 1

    cryo_enabled = 0
    for part in vessel.parts.all:
        for mod in part.modules:
            if mod.name != "ModuleCryoTank":
                continue
            for act in mod.action_list:
                if act.name == "EnableAction":
                    try:
                        act.activated = True
                        cryo_enabled += 1
                    except Exception as exc:
                        log.warning("Failed to enable cryo cooling on %s: %s", part.title, exc)
                    break

    log.info(
        "Carrier power configured: extended %d safe solar panel(s) (Iris K2 wings kept stowed); "
        "enabled ModuleCryoTank cooling on %d LCH4 tank(s).",
        deployed,
        cryo_enabled,
    )


def _pause_and_verify_detach(
    mission: Mission,
    craft,
    *,
    part_name: str,
    expected_max: int,
    payload_label: str,
    prompt: str,
) -> None:
    """Pause for operator PAW decouple + child script and loop until carrier focus & detach confirmed."""
    mission.wait_for_player(prompt)
    while True:
        if not craft.vessel.parts.with_name(CARRIER_CORE):
            mission.wait_for_player(
                f"Active vessel is '{craft.vessel.name}', not Ares 2 carrier (after {payload_label}).\n"
                "Switch focus back to Ares 2 carrier ('[' / ']' or Map View) and press Continue."
            )
            continue
        remaining = len(craft.vessel.parts.with_name(part_name))
        if remaining > expected_max:
            mission.wait_for_player(
                f"SAFETY HOLD: {remaining} '{part_name}' part(s) still attached to Ares 2 carrier "
                f"(expected <= {expected_max} after {payload_label}).\n"
                f"Decouple {payload_label}, run its mission script, switch back to Ares 2 carrier, "
                "and press Continue."
            )
            continue
        break
    craft.require_vessel(part_name=CARRIER_CORE, max_crew=0)
    craft.set_control_from_root()


with Mission("Ares 2 Carrier") as mission:
    # 3-stage layout (bottom -> top, matching frozen Ares 2.craft):
    #   2: s1      (AR1C Manatee + 4x launchClamp1)
    #   1: s2      (EnginePlate3 + Vulture LCH4/Ox carrier stage, ~3,200 m/s in LKO)
    #   0: payload (fairingSize3 jettisoned at 55 km + 4 PAW-decoupled payloads — NEVER auto-staged!)
    craft = mission.craft(stages=["s1", "s2", "payload"])
    ctx = mission.ctx
    assert ctx is not None

    if mission.step("launch"):
        craft.require_vessel(part_name=CARRIER_CORE, max_crew=0)
        craft.set_control_from_root()
        if craft.vessel.situation.name in ("pre_launch", "landed"):
            res = craft.launch_to_orbit(
                alt_km=LKO_ALT_KM,
                inc_deg=0.0,
                stop_at="s2",
                fairing_alt_km=55.0,
                les_alt_km=None,
                deploy_panels=False,
                deploy_antennas=False,
            )
            if not isinstance(res, Ok):
                clear_nodes(ctx)
                craft.abort(f"Launch Ares 2 to {LKO_ALT_KM:.0f} km LKO failed: {res}")

        if not mission.dry_run:
            _deploy_carrier_power(craft.vessel)
            if craft.body_name != "Kerbin":
                craft.abort(f"Expected Kerbin after launch, currently at {craft.body_name}.")
            s2_dv = craft.stage_dv_ms
            if s2_dv < MIN_LKO_DV_MS:
                craft.abort(
                    f"Insufficient S2 LKO dV after ascent: {s2_dv:.0f} m/s (< {MIN_LKO_DV_MS:.0f} m/s minimum)."
                )
            log.info(
                "Ares 2 in LKO: %.1f x %.1f km @ %.2f deg | S2 stage dV %.0f m/s.",
                craft.vessel.orbit.apoapsis_altitude / 1000.0,
                craft.vessel.orbit.periapsis_altitude / 1000.0,
                math.degrees(craft.vessel.orbit.inclination),
                s2_dv,
            )

    if mission.step("duna_transfer"):
        craft.require_vessel(part_name=CARRIER_CORE, max_crew=0)
        craft.set_control_from_root()

        if craft.body_name in ("Sun", "Duna") or (
            craft.body_name == "Kerbin" and craft.vessel.orbit.eccentricity >= 1.0
        ):
            log.info("Already on Kerbin escape / in %s SOI — skipping duna_transfer.", craft.body_name)
        elif craft.body_name != "Kerbin":
            craft.abort(f"Expected Kerbin SOI for duna_transfer, currently at {craft.body_name}.")
        else:
            craft.activate_engines(part_name=S2_ENGINE)
            _deploy_carrier_power(craft.vessel)
            try:
                craft.interplanetary_transfer_to("Duna", wait_for_phase_angle=True, execute=False)
            except RuntimeError as exc:
                clear_nodes(ctx)
                craft.abort(f"Kerbin -> Duna transfer planning failed: {exc}")

            # Port Ares 1 ASAP fallback: if phase-angle wait > 30 d, check immediate ASAP transfer
            # and accept it only when it produces a clean Kerbin -> Sun -> Duna encounter with dV <= 1,350 m/s.
            nodes = craft.vessel.control.nodes
            if nodes and (nodes[0].ut - ctx.sc.ut) > 30.0 * KERBIN_DAY_S:
                waited_dv = nodes[0].delta_v
                waited_days = (nodes[0].ut - ctx.sc.ut) / KERBIN_DAY_S
                log.info(
                    "Phase-angle transfer is T-%.1f d (%.1f m/s); checking immediate ASAP window...",
                    waited_days,
                    waited_dv,
                )
                asap_ok = False
                try:
                    craft.interplanetary_transfer_to("Duna", wait_for_phase_angle=False, execute=False)
                    asap_nodes = craft.vessel.control.nodes
                    if asap_nodes:
                        an = asap_nodes[0]
                        a_sun = an.orbit.next_orbit
                        a_duna = a_sun.next_orbit if a_sun is not None else None
                        a_wait = an.ut - ctx.sc.ut
                        if (
                            an.delta_v <= 1_350.0
                            and 0.0 <= a_wait <= 30.0 * KERBIN_DAY_S
                            and an.orbit.eccentricity >= 1.0
                            and a_sun is not None
                            and a_sun.body.name == "Sun"
                            and a_duna is not None
                            and a_duna.body.name == "Duna"
                        ):
                            asap_ok = True
                            log.info(
                                "Using ASAP transfer inside current window (dV %.1f m/s in T-%.0f s vs T-%.1f d; "
                                "predicted Duna Pe %.0f km).",
                                an.delta_v,
                                a_wait,
                                waited_days,
                                a_duna.periapsis_altitude / 1000.0,
                            )
                except RuntimeError:
                    pass
                if not asap_ok:
                    clear_nodes(ctx)
                    try:
                        craft.interplanetary_transfer_to("Duna", wait_for_phase_angle=True, execute=False)
                    except RuntimeError as exc:
                        clear_nodes(ctx)
                        craft.abort(f"Kerbin -> Duna phase-angle transfer re-plan failed: {exc}")

            def _check_escape(orb) -> str | None:
                if orb.eccentricity < 1.0:
                    return f"Planned transfer does not escape Kerbin (ecc={orb.eccentricity:.3f})."
                nxt = orb.next_orbit
                if nxt is None or nxt.body.name != "Sun":
                    return f"Planned escape next_orbit is {nxt.body.name if nxt else 'None'}, expected Sun."
                return None

            _validate_and_execute(
                ctx,
                craft,
                "Kerbin -> Duna transfer",
                max_dv_ms=1_450.0,
                max_wait_s=950.0 * KERBIN_DAY_S,
                min_reserve_ms=1_000.0,
                check_orbit=_check_escape,
            )

            if craft.body_name == "Kerbin":
                o = craft.vessel.orbit
                if o.eccentricity < 1.0 or o.next_orbit is None or o.next_orbit.body.name != "Sun":
                    clear_nodes(ctx)
                    craft.abort(
                        f"Post-burn Kerbin escape check failed (ecc={o.eccentricity:.3f}, "
                        f"next_orbit={o.next_orbit.body.name if o.next_orbit else 'None'})."
                    )
            log.info("Kerbin -> Duna escape verified (S2 stage dV %.0f m/s).", craft.stage_dv_ms)

    if mission.step("sun_mcc"):
        craft.require_vessel(part_name=CARRIER_CORE, max_crew=0)
        craft.set_control_from_root()

        if craft.body_name == "Kerbin":
            nxt = craft.vessel.orbit.next_orbit
            if nxt is None or nxt.body.name != "Sun":
                craft.abort("Not on a Kerbin -> Sun escape trajectory for sun_mcc.")
            craft.warp_to_soi("Sun", lead_s=60.0)

        if craft.body_name == "Duna":
            log.info("Already in Duna SOI — skipping sun_mcc.")
        elif craft.body_name != "Sun":
            craft.abort(f"Expected Sun SOI for sun_mcc, currently at {craft.body_name}.")
        else:
            craft.activate_engines(part_name=S2_ENGINE)
            cur_nxt = craft.vessel.orbit.next_orbit
            cur_ike_clip = (
                cur_nxt is not None
                and cur_nxt.next_orbit is not None
                and cur_nxt.next_orbit.body.name == "Ike"
                and (
                    cur_nxt.time_to_periapsis < 0.0
                    or (0.0 < cur_nxt.time_to_soi_change <= cur_nxt.time_to_periapsis)
                )
            )
            if (
                cur_nxt is not None
                and cur_nxt.body.name == "Duna"
                and 210.0 <= cur_nxt.periapsis_altitude / 1000.0 <= 290.0
                and math.degrees(cur_nxt.inclination) < 5.0
                and not cur_ike_clip
            ):
                log.info(
                    "Already on clean equatorial Duna encounter (Pe %.1f km, Inc %.2f deg) — skipping sun_mcc.",
                    cur_nxt.periapsis_altitude / 1000.0,
                    math.degrees(cur_nxt.inclination),
                )
            else:
                ctx.sc.target_body = ctx.sc.bodies["Duna"]
                time.sleep(0.3)

                try:
                    course_correction(ctx, DUNA_MCC_PE_KM, execute=False, wait_comms=True)
                except RuntimeError as exc:
                    clear_nodes(ctx)
                    craft.abort(f"Sun -> Duna MCC planning failed: {exc}")

                def _check_mcc(orb) -> str | None:
                    nxt = orb.next_orbit
                    if nxt is None or nxt.body.name != "Duna":
                        return f"Planned MCC next_orbit is {nxt.body.name if nxt else 'None'}, expected Duna."
                    pe_km = nxt.periapsis_altitude / 1000.0
                    if not (80.0 <= pe_km <= 800.0):
                        return f"Planned Duna Pe {pe_km:.1f} km outside [80, 800] km."
                    inc_deg = math.degrees(nxt.inclination)
                    if inc_deg >= 45.0:
                        return f"Planned Duna arrival inclination {inc_deg:.1f} deg >= 45 deg (not prograde equatorial)."
                    after_duna = nxt.next_orbit
                    if after_duna is not None and after_duna.body.name == "Ike":
                        if nxt.time_to_periapsis < 0.0 or (0.0 < nxt.time_to_soi_change <= nxt.time_to_periapsis):
                            return "Planned Duna arrival clips Ike SOI before Duna periapsis."
                    return None

                _validate_and_execute(
                    ctx,
                    craft,
                    "Sun -> Duna 250 km MCC",
                    max_dv_ms=250.0,
                    max_wait_s=200.0 * KERBIN_DAY_S,
                    check_orbit=_check_mcc,
                )

            nxt = craft.vessel.orbit.next_orbit
            if nxt is None or nxt.body.name != "Duna":
                clear_nodes(ctx)
                craft.abort("Post-MCC trajectory has no Duna SOI encounter.")
            pe_km = nxt.periapsis_altitude / 1000.0
            inc_deg = math.degrees(nxt.inclination)
            after_duna = nxt.next_orbit
            post_ike_clip = (
                after_duna is not None
                and after_duna.body.name == "Ike"
                and (nxt.time_to_periapsis < 0.0 or (0.0 < nxt.time_to_soi_change <= nxt.time_to_periapsis))
            )
            if not (80.0 <= pe_km <= 800.0):
                clear_nodes(ctx)
                craft.abort(f"Post-MCC Duna Pe {pe_km:.1f} km outside [80, 800] km.")
            if inc_deg >= 45.0:
                clear_nodes(ctx)
                craft.abort(f"Post-MCC Duna arrival inclination {inc_deg:.1f} deg >= 45 deg.")
            if post_ike_clip:
                clear_nodes(ctx)
                craft.abort("Post-MCC trajectory clips Ike SOI before Duna periapsis.")
            log.info(
                "Duna encounter locked: Pe %.1f km | Inc %.1f deg | T-SOI %.1f d | S2 dV %.0f m/s.",
                pe_km,
                inc_deg,
                craft.vessel.orbit.time_to_soi_change / KERBIN_DAY_S,
                craft.stage_dv_ms,
            )

    if mission.step("duna_capture"):
        craft.require_vessel(part_name=CARRIER_CORE, max_crew=0)
        craft.set_control_from_root()

        if craft.body_name == "Sun":
            craft.warp_to_soi("Duna", lead_s=60.0)
        if craft.body_name != "Duna":
            craft.abort(f"Expected Duna SOI for duna_capture, currently at {craft.body_name}.")

        craft.activate_engines(part_name=S2_ENGINE)
        o = craft.vessel.orbit
        pe_km = o.periapsis_altitude / 1000.0
        if pe_km < 70.0:
            craft.abort(f"Duna arrival Pe is {pe_km:.1f} km (< 70 km — impact/atmo trajectory).")

        def _check_capture(orb) -> str | None:
            if orb.eccentricity >= 0.92:
                return f"Planned capture ecc={orb.eccentricity:.3f} >= 0.92."
            ap_km = orb.apoapsis_altitude / 1000.0
            if not (4_200.0 <= ap_km <= 5_800.0):
                return f"Planned capture Ap {ap_km:.1f} km outside [4,200, 5,800] km."
            if orb.periapsis_altitude / 1000.0 < 70.0:
                return f"Planned capture Pe {orb.periapsis_altitude / 1000.0:.1f} km < 70 km."
            if orb.next_orbit is not None and orb.next_orbit.body.name == "Ike":
                return "Planned capture orbit intersects Ike SOI (Ike photobomb)."
            return None

        if o.eccentricity < 0.95 and 4_200.0 <= o.apoapsis_altitude / 1000.0 <= 6_500.0:
            log.info(
                "Already captured in 5,000 km Duna orbit (%.1f x %.1f km) — skipping capture burn.",
                o.apoapsis_altitude / 1000.0,
                pe_km,
            )
        else:
            # Step 4a: Hyperbolic / high-Ap arrival -> try direct 5,000 km capture; if Ike intercepts
            # the 5,000 km ellipse, capture cleanly into an Ike-safe 1,400 km low parking orbit first.
            if o.eccentricity >= 1.0 or o.apoapsis_altitude / 1000.0 > 6_500.0:
                try:
                    change_apoapsis(ctx, CAPTURE_AP_KM, time_ref="periapsis", execute=False, wait_comms=True)
                except RuntimeError as exc:
                    clear_nodes(ctx)
                    craft.abort(f"Duna capture node planning failed: {exc}")

                time.sleep(0.1)
                nodes = craft.vessel.control.nodes
                ike_hit = bool(
                    nodes
                    and nodes[0].orbit.next_orbit is not None
                    and nodes[0].orbit.next_orbit.body.name == "Ike"
                )
                if not ike_hit:
                    _validate_and_execute(
                        ctx,
                        craft,
                        "Duna 5,000 km Ap capture",
                        max_dv_ms=700.0,
                        max_wait_s=20.0 * KERBIN_DAY_S,
                        check_orbit=_check_capture,
                    )
                    o = craft.vessel.orbit
                    if o.eccentricity >= 0.95 or not (4_200.0 <= o.apoapsis_altitude / 1000.0 <= 6_500.0):
                        clear_nodes(ctx)
                        craft.abort(
                            f"Post-capture Duna orbit out of bounds: ecc={o.eccentricity:.3f}, "
                            f"Ap={o.apoapsis_altitude / 1000.0:.1f} km."
                        )
                else:
                    clear_nodes(ctx)
                    log.warning(
                        "Planned 5,000 km Duna capture intersects Ike SOI — falling back to Ike-safe "
                        "%.0f km low parking capture (below Ike's 1,734 km SOI floor).",
                        CAPTURE_PARK_AP_KM,
                    )
                    try:
                        change_apoapsis(ctx, CAPTURE_PARK_AP_KM, time_ref="periapsis", execute=False, wait_comms=True)
                    except RuntimeError as exc:
                        clear_nodes(ctx)
                        craft.abort(f"Duna 1,400 km Ike-safe capture node planning failed: {exc}")

                    def _check_park(orb) -> str | None:
                        if orb.eccentricity >= 0.90:
                            return f"Planned parking capture ecc={orb.eccentricity:.3f} >= 0.90."
                        ap_km = orb.apoapsis_altitude / 1000.0
                        if not (1_000.0 <= ap_km <= 1_650.0):
                            return f"Planned parking Ap {ap_km:.1f} km outside [1,000, 1,650] km."
                        if orb.periapsis_altitude / 1000.0 < 70.0:
                            return f"Planned parking Pe {orb.periapsis_altitude / 1000.0:.1f} km < 70 km."
                        if orb.next_orbit is not None and orb.next_orbit.body.name == "Ike":
                            return "Planned 1,400 km parking capture intersects Ike SOI."
                        return None

                    _validate_and_execute(
                        ctx,
                        craft,
                        "Duna 1,400 km Ike-safe parking capture",
                        max_dv_ms=850.0,
                        max_wait_s=20.0 * KERBIN_DAY_S,
                        min_reserve_ms=700.0,
                        check_orbit=_check_park,
                    )
                    o = craft.vessel.orbit
                    if o.eccentricity >= 0.90 or o.apoapsis_altitude / 1000.0 > 1_700.0:
                        clear_nodes(ctx)
                        craft.abort(
                            f"Post-parking Duna orbit out of bounds: ecc={o.eccentricity:.3f}, "
                            f"Ap={o.apoapsis_altitude / 1000.0:.1f} km."
                        )

            # Step 4b: Closed low parking orbit (< 4,200 km Ap) -> raise Ap to 5,000 km on first
            # Ike-free periapsis pass (up to 8 orbits = ~23 h > 18.2 h full Ike orbital period).
            o = craft.vessel.orbit
            if o.eccentricity < 0.95 and o.apoapsis_altitude / 1000.0 < 4_200.0:
                raised = False
                for attempt in range(1, 9):
                    try:
                        change_apoapsis(ctx, CAPTURE_AP_KM, time_ref="periapsis", execute=False, wait_comms=True)
                    except RuntimeError as exc:
                        clear_nodes(ctx)
                        craft.abort(f"Duna 5,000 km Ap raise planning failed (attempt {attempt}/8): {exc}")

                    time.sleep(0.1)
                    nodes = craft.vessel.control.nodes
                    if (
                        nodes
                        and nodes[0].orbit.next_orbit is not None
                        and nodes[0].orbit.next_orbit.body.name == "Ike"
                    ):
                        clear_nodes(ctx)
                        if attempt < 8:
                            t_pe = craft.vessel.orbit.time_to_periapsis
                            log.warning(
                                "Ike clearance attempt %d/8: 5,000 km Ap raise clips Ike SOI — "
                                "warping past upcoming Pe (%.1f min).",
                                attempt,
                                (t_pe + 120.0) / 60.0,
                            )
                            warp_to(
                                ctx,
                                ctx.sc.ut + t_pe + 120.0,
                                lead_s=0.0,
                                label=f"Ike clearance orbit {attempt}/8",
                            )
                            continue
                        break

                    _validate_and_execute(
                        ctx,
                        craft,
                        f"Duna 5,000 km Ap raise (attempt {attempt}/8)",
                        max_dv_ms=300.0,
                        max_wait_s=12.0 * 3_600.0,
                        min_reserve_ms=700.0,
                        check_orbit=_check_capture,
                    )
                    o = craft.vessel.orbit
                    if o.eccentricity >= 0.95 or not (4_200.0 <= o.apoapsis_altitude / 1000.0 <= 6_500.0):
                        clear_nodes(ctx)
                        craft.abort(
                            f"Post-raise Duna orbit out of bounds: ecc={o.eccentricity:.3f}, "
                            f"Ap={o.apoapsis_altitude / 1000.0:.1f} km."
                        )
                    if o.next_orbit is not None and o.next_orbit.body.name == "Ike":
                        clear_nodes(ctx)
                        craft.abort("Post-raise 5,000 km orbit still intersects Ike SOI — adjust Ap manually.")
                    raised = True
                    break

                if not raised:
                    clear_nodes(ctx)
                    craft.abort("All 8 Ike-clearance attempts for 5,000 km Ap raise intersected Ike SOI.")

        o = craft.vessel.orbit
        log.info(
            "Duna capture complete: %.1f x %.1f km @ %.2f deg | Orbit Duna contract active=%s | S2 dV %.0f m/s.",
            o.apoapsis_altitude / 1000.0,
            o.periapsis_altitude / 1000.0,
            math.degrees(o.inclination),
            craft.has_contract("Orbit Duna"),
            craft.stage_dv_ms,
        )

    if mission.step("deploy_argus"):
        craft.require_vessel(part_name=CARRIER_CORE, max_crew=0)
        craft.set_control_from_root()

        if not craft.vessel.parts.with_name(ARGUS_MARKER):
            log.info("Argus Duna already detached — skipping deploy_argus.")
        else:
            if craft.body_name != "Duna" or craft.vessel.orbit.eccentricity >= 0.95:
                craft.abort("Ares 2 carrier must be in a closed Duna orbit before releasing Argus Duna.")

            t_ap = craft.vessel.orbit.time_to_apoapsis
            if t_ap > 660.0:
                warp_to(ctx, ctx.sc.ut + t_ap, lead_s=600.0, label="Argus Duna release Ap")

            craft.stop_warp()
            ctx.wait_for_comms()
            set_smart_ass(ctx, "normal_plus")
            time.sleep(15.0)
            set_smart_ass(ctx, "off")
            craft.vessel.control.sas = True
            time.sleep(0.2)
            craft.vessel.control.sas_mode = ctx.sc.SASMode.normal

            ike_warn = ""
            nxt = craft.vessel.orbit.next_orbit
            if nxt is not None and nxt.body.name == "Ike":
                t_ike_h = craft.vessel.orbit.time_to_soi_change / 3_600.0
                log.warning(
                    "IKE PHOTOBOMB WARNING: Ares 2 carrier orbit predicts an Ike SOI intercept in %.1f h!",
                    t_ike_h,
                )
                ike_warn = (
                    f"\n  WARNING: Carrier orbit predicts an Ike SOI intercept in {t_ike_h:.1f} h — "
                    "decouple Argus promptly and press Continue (or raise Pe before running Argus)!"
                )

            _pause_and_verify_detach(
                mission,
                craft,
                part_name=ARGUS_MARKER,
                expected_max=0,
                payload_label="Argus Duna",
                prompt=(
                    f"At 5,000 km Ap - {craft.vessel.orbit.time_to_apoapsis:.0f}s "
                    f"(normal_plus, SAS Normal) for Argus Duna release (checkpoint #1/4):{ike_warn}\n"
                    "  1. Right-click Argus Duna's EP-18 Engine Plate -> Decouple.\n"
                    "  2. Switch focus ('[' / ']') to Argus Duna.\n"
                    "  3. Run `argus_duna` in a second Mission Control V5 tab "
                    "(~8.2 h in-game time from Ap -> Pe; exits cleanly).\n"
                    "  4. Switch focus back to Ares 2 carrier and press Continue."
                ),
            )
            log.info("Argus Duna detachment verified.")

    if mission.step("resonant_setup"):
        craft.require_vessel(part_name=CARRIER_CORE, max_crew=0)
        craft.set_control_from_root()

        if craft.body_name != "Duna":
            craft.abort(f"Expected Duna SOI for resonant_setup, currently at {craft.body_name}.")
        if craft.vessel.parts.with_name(ARGUS_MARKER):
            craft.abort("SAFETY ABORT: Argus Duna is still attached — run deploy_argus before resonant_setup.")

        craft.activate_engines(part_name=S2_ENGINE)

        # 6a. Raise Pe to 5,000 km (strictly above Ike's 4,026 km SOI ceiling).
        # If carrier is still near Ap (e.g. operator continued right after Argus detach), burn
        # immediately via x_from_now=60 s instead of coasting an extra 16.1 h Ike-crossing orbit.
        o = craft.vessel.orbit
        if o.periapsis_altitude / 1000.0 < 4_600.0:
            near_past_ap = (o.altitude / 1000.0 >= 4_600.0) and (o.time_to_apoapsis > 0.5 * o.period)
            t_ref = "x_from_now" if near_past_ap else "apoapsis"
            try:
                change_periapsis(
                    ctx,
                    RELAY_PE_KM,
                    time_ref=t_ref,
                    lead_time=60.0,
                    execute=False,
                    wait_comms=True,
                )
            except RuntimeError as exc:
                clear_nodes(ctx)
                craft.abort(f"Raise Pe to 5,000 km planning failed: {exc}")

            def _check_pe_raise(orb) -> str | None:
                pe_km = orb.periapsis_altitude / 1000.0
                if pe_km < 4_600.0:
                    return f"Planned Pe {pe_km:.1f} km < 4,600 km (must stay above Ike 4,026 km SOI ceiling)."
                if orb.eccentricity >= 0.5:
                    return f"Planned orbit eccentricity {orb.eccentricity:.3f} >= 0.50."
                if orb.next_orbit is not None and orb.next_orbit.body.name == "Ike":
                    return "Planned Pe-raise orbit intersects Ike SOI."
                return None

            _validate_and_execute(
                ctx,
                craft,
                "Raise Pe -> 5,000 km",
                max_dv_ms=300.0,
                max_wait_s=10.0 * KERBIN_DAY_S,
                check_orbit=_check_pe_raise,
            )
            if craft.vessel.orbit.periapsis_altitude / 1000.0 < 4_600.0:
                clear_nodes(ctx)
                craft.abort(
                    f"Post-burn Pe {craft.vessel.orbit.periapsis_altitude / 1000.0:.1f} km < 4,600 km."
                )
        else:
            log.info(
                "Pe already %.1f km (>= 4,600 km) — skipping Pe raise.",
                o.periapsis_altitude / 1000.0,
            )

        # 6b. Raise Ap at Pe into exact 4/3-resonant deployment orbit (7,249.44 x 5,000.0 km).
        o = craft.vessel.orbit
        if not (7_050.0 <= o.apoapsis_altitude / 1000.0 <= 7_450.0 and o.periapsis_altitude / 1000.0 >= 4_700.0):
            try:
                change_apoapsis(ctx, RESONANT_AP_KM, time_ref="periapsis", execute=False, wait_comms=True)
            except RuntimeError as exc:
                clear_nodes(ctx)
                craft.abort(f"4/3 resonant Ap planning failed: {exc}")

            def _check_resonant(orb) -> str | None:
                pe_km = orb.periapsis_altitude / 1000.0
                ap_km = orb.apoapsis_altitude / 1000.0
                if pe_km < 4_700.0:
                    return f"Planned resonant Pe {pe_km:.1f} km < 4,700 km."
                if not (7_050.0 <= ap_km <= 7_450.0):
                    return f"Planned resonant Ap {ap_km:.1f} km outside [7,050, 7,450] km."
                return None

            _validate_and_execute(
                ctx,
                craft,
                "Insert 4/3 resonant orbit (7,249.4 x 5,000 km)",
                max_dv_ms=150.0,
                max_wait_s=10.0 * KERBIN_DAY_S,
                check_orbit=_check_resonant,
            )

            o = craft.vessel.orbit
            if o.periapsis_altitude / 1000.0 < 4_700.0 or not (7_050.0 <= o.apoapsis_altitude / 1000.0 <= 7_450.0):
                clear_nodes(ctx)
                craft.abort(
                    f"Post-burn resonant orbit out of bounds: {o.apoapsis_altitude / 1000.0:.1f} x "
                    f"{o.periapsis_altitude / 1000.0:.1f} km."
                )

        o = craft.vessel.orbit
        ring_sma_m = o.body.equatorial_radius + RELAY_PE_KM * 1000.0
        target_res_period_s = (4.0 / 3.0) * 2.0 * math.pi * math.sqrt(
            (ring_sma_m**3) / o.body.gravitational_parameter
        )
        log.info(
            "4/3 resonant orbit locked: %.1f x %.1f km @ %.2f deg | Period %.1f s (target %.1f s, dT %+.1f s) | "
            "S2 dV %.0f m/s.",
            o.apoapsis_altitude / 1000.0,
            o.periapsis_altitude / 1000.0,
            math.degrees(o.inclination),
            o.period,
            target_res_period_s,
            o.period - target_res_period_s,
            craft.stage_dv_ms,
        )

    last_drop_ut: float | None = None

    def _deploy_iris(idx: int) -> None:
        global last_drop_ut
        craft.require_vessel(part_name=CARRIER_CORE, max_crew=0)
        craft.set_control_from_root()

        expected_after = 3 - idx
        attached = len(craft.vessel.parts.with_name(IRIS_MARKER))
        if attached <= expected_after:
            log.info("Iris Duna %d already detached (%d relay(s) left on carrier) — skipping.", idx, attached)
            return
        if craft.body_name != "Duna":
            craft.abort(f"Expected Duna SOI for Iris Duna {idx} release, currently at {craft.body_name}.")
        if craft.vessel.orbit.periapsis_altitude / 1000.0 < 4_500.0:
            craft.abort(
                f"Carrier Pe is {craft.vessel.orbit.periapsis_altitude / 1000.0:.1f} km (< 4,500 km) "
                f"before Iris Duna {idx} release."
            )

        o = craft.vessel.orbit
        if (
            last_drop_ut is not None
            and (ctx.sc.ut - last_drop_ut) < 0.25 * o.period
            and o.time_to_periapsis < 0.25 * o.period
        ):
            warp_to(
                ctx,
                ctx.sc.ut + o.time_to_periapsis + 180.0,
                lead_s=0.0,
                label=f"clear prior Pe before Iris Duna {idx}",
            )

        t_pe = craft.vessel.orbit.time_to_periapsis
        if t_pe < 480.0:
            warp_to(ctx, ctx.sc.ut + t_pe + 180.0, lead_s=0.0, label=f"past close Pe before Iris Duna {idx}")
            t_pe = craft.vessel.orbit.time_to_periapsis
        if t_pe >= 660.0:
            warp_to(ctx, ctx.sc.ut + t_pe, lead_s=600.0, label=f"Iris Duna {idx} Pe")

        craft.stop_warp()
        ctx.wait_for_comms()
        set_smart_ass(ctx, "normal_plus")
        time.sleep(15.0)
        set_smart_ass(ctx, "off")
        craft.vessel.control.sas = True
        time.sleep(0.2)
        craft.vessel.control.sas_mode = ctx.sc.SASMode.normal
        last_drop_ut = ctx.sc.ut

        _pause_and_verify_detach(
            mission,
            craft,
            part_name=IRIS_MARKER,
            expected_max=expected_after,
            payload_label=f"Iris Duna {idx}",
            prompt=(
                f"At 5,000 km Pe - {craft.vessel.orbit.time_to_periapsis:.0f}s "
                f"(normal_plus, SAS Normal) for Iris Duna {idx} (checkpoint #{idx + 1}/4):\n"
                "  1. Right-click the topmost remaining Iris Duna EP-12 Engine Plate -> Decouple.\n"
                f"  2. Switch focus ('[' / ']') to the detached Iris Duna {idx}.\n"
                "  3. Run `iris_duna_sat` in a second Mission Control V5 tab to circularize into 5,000 km ring.\n"
                "  4. Switch focus back to Ares 2 carrier and press Continue."
            ),
        )

    if mission.step("deploy_iris_1"):
        _deploy_iris(1)

    if mission.step("deploy_iris_2"):
        _deploy_iris(2)

    if mission.step("deploy_iris_3"):
        _deploy_iris(3)

    if mission.step("carrier_disposal"):
        craft.require_vessel(part_name=CARRIER_CORE, max_crew=0)
        craft.set_control_from_root()

        rem_iris = len(craft.vessel.parts.with_name(IRIS_MARKER))
        rem_argus = len(craft.vessel.parts.with_name(ARGUS_MARKER))
        if rem_iris > 0 or rem_argus > 0:
            craft.abort(
                f"SAFETY ABORT: {rem_iris} Iris Duna relay(s) and {rem_argus} Argus Duna payload(s) "
                "still attached — refusing carrier disposal."
            )
        if craft.body_name != "Duna":
            craft.abort(f"Expected Duna SOI for carrier_disposal, currently at {craft.body_name}.")

        if craft.vessel.orbit.periapsis_altitude / 1000.0 < 30.0:
            log.info(
                "Ares 2 carrier already on Duna impact trajectory (Pe %.1f km < 30 km) — zero orbital debris.",
                craft.vessel.orbit.periapsis_altitude / 1000.0,
            )
        else:
            craft.activate_engines(part_name=S2_ENGINE)

            def _check_disposal(orb) -> str | None:
                pe_km = orb.periapsis_altitude / 1000.0
                if pe_km >= 25.0:
                    return f"Planned disposal Pe {pe_km:.1f} km >= 25 km (will not deorbit cleanly)."
                if orb.next_orbit is not None and orb.next_orbit.body.name == "Ike":
                    return "Planned disposal trajectory intersects Ike SOI — wait 1 orbit or adjust manually."
                return None

            disposed = False
            for attempt in range(1, 5):
                try:
                    change_periapsis(ctx, DISPOSAL_PE_KM, time_ref="apoapsis", execute=False, wait_comms=True)
                except RuntimeError as exc:
                    clear_nodes(ctx)
                    craft.abort(f"Carrier disposal node planning failed (attempt {attempt}/4): {exc}")

                time.sleep(0.1)
                nodes = craft.vessel.control.nodes
                if (
                    nodes
                    and nodes[0].orbit.next_orbit is not None
                    and nodes[0].orbit.next_orbit.body.name == "Ike"
                ):
                    clear_nodes(ctx)
                    if attempt < 4:
                        t_ap = craft.vessel.orbit.time_to_apoapsis
                        log.warning(
                            "Disposal Ike clearance attempt %d/4: Pe -50 km clips Ike SOI — "
                            "warping past upcoming Ap (%.1f h).",
                            attempt,
                            (t_ap + 120.0) / 3_600.0,
                        )
                        warp_to(
                            ctx,
                            ctx.sc.ut + t_ap + 120.0,
                            lead_s=0.0,
                            label=f"disposal Ike clearance {attempt}/4",
                        )
                        continue
                    break

                _validate_and_execute(
                    ctx,
                    craft,
                    f"Kronos 1 S2 Duna disposal (Pe -50 km, attempt {attempt}/4)",
                    max_dv_ms=500.0,
                    max_wait_s=12.0 * KERBIN_DAY_S,
                    check_orbit=_check_disposal,
                )
                disposed = True
                break

            if not disposed:
                clear_nodes(ctx)
                craft.abort("All 4 carrier disposal attempts intersected Ike SOI — adjust manually.")

            pe_km = craft.vessel.orbit.periapsis_altitude / 1000.0
            if pe_km >= 30.0:
                clear_nodes(ctx)
                craft.abort(f"Post-disposal Pe is {pe_km:.1f} km (>= 30 km) — burn retrograde manually.")
            log.info(
                "Kronos 1 S2 zero-debris Duna disposal confirmed: Pe %.1f km (< 30 km) | S2 dV %.0f m/s.",
                pe_km,
                craft.stage_dv_ms,
            )
