"""Cadmus-Minmus — Atlas 1 Maiden Flight (3-Sat 400 km Minmus RA-2 Relays + Argus-Minmus Polar Mapper).

Single-vessel carrier script (Rule #4: operator decouples payloads via right-click PAW and runs child scripts):
  1. Launch Cadmus-Minmus on Atlas 1 (100.0 t pad, LCH4/Ox) into circular 100 km equatorial LKO.
     Deploy ONLY Atlas 1 Stage 2's external solar panels and DTS-M1 antennas (service-tank-25 parent).
  2. Atlas 1 Stage 2 (Centaur-style dual-use carrier, ~3,050 m/s in LKO) burns Minmus transfer + MCC
     and warps into Minmus SOI.
  3. Capture directly into 400.0 x 182.1 km (0 deg equatorial) 2:3 resonant deployment orbit.
  4. At 3 consecutive Ap passes (Ap - 120 s), align prograde and pause for operator to right-click
     Decouple each relay, switch focus ('[' / ']'), and run `missions/iris_minmus_sat.py`.
  5. Pause for operator to right-click Decouple the empty tri-coupler, then burn 0 -> 85 deg polar
     plane change at 400 km Ap (~73 m/s), lower Pe to 80 km, and pause for operator to right-click
     Decouple Argus-Minmus and run `missions/argus_minmus.py`.
  6. Deorbit spent Atlas 1 Stage 2 into Minmus (Pe -10 km) for zero orbital debris.
"""

from __future__ import annotations

import math
from pathlib import Path
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fsw import Mission, clear_nodes, set_smart_ass, warp_to
from fsw.log import get_logger

log = get_logger("cadmus_minmus")

LKO_ALT_KM = 100.0
RELAY_ALT_KM = 400.0
RESONANT_PE_KM = 182.1  # Exact 2:3 resonant ellipse for 400 km circular Minmus orbit (R_minmus = 60 km)
MAPPER_ALT_KM = 80.0
MAPPER_INC_DEG = 85.0


def _set_carrier_control(vessel) -> None:
    """Select Atlas 1 Stage 2's upright OKTO2 probe core (root is fairingSize2)."""
    cores = vessel.parts.with_name("probeCoreOcto2.v2")
    if not cores:
        raise RuntimeError("Missing Atlas 1 Stage 2 probe core 'probeCoreOcto2.v2'.")
    if vessel.parts.controlling != cores[0]:
        vessel.parts.controlling = cores[0]
    log.info("Carrier control point set to %s.", cores[0].title)


def _deploy_carrier_only(vessel) -> None:
    """Extend ONLY Atlas 1 Stage 2's solar panels and DTS-M1 antennas (parent = service-tank-25)."""
    panels = 0
    for sp in vessel.parts.solar_panels:
        parent = sp.part.parent
        if parent is not None and parent.name == "service-tank-25" and sp.deployable and not sp.deployed:
            sp.deployed = True
            panels += 1
    ants = 0
    for ant in vessel.parts.antennas:
        parent = ant.part.parent
        if parent is not None and parent.name == "service-tank-25" and ant.deployable and not ant.deployed:
            ant.deployed = True
            ants += 1
    log.info("Extended carrier-only payloads: %d solar panel(s), %d DTS-M1 antenna(s).", panels, ants)


def _resonant_pe_km(body, ap_alt_m: float, num: int = 2, den: int = 3) -> float:
    """Compute exact periapsis altitude (km) for a num:den resonant orbit touching ap_alt_m."""
    r_eq = body.equatorial_radius
    r_ap = r_eq + ap_alt_m
    a_res = r_ap * (num / den) ** (2.0 / 3.0)
    r_pe = 2.0 * a_res - r_ap
    return (r_pe - r_eq) / 1000.0


with Mission("Cadmus-Minmus") as mission:
    # 4-stage layout (bottom -> top, matching Cadmus Minmus.craft):
    #   3: atlas_s1 (Allosaur + 4x launch clamps)
    #   2: atlas_s2 (EP-25 + Harrier — dual-use LKO + Minmus carrier)
    #   1: sep      (all 5 payload decouplers — trigger individually via PAW, never press SPACE!)
    #   0: payloads (3x Ant + Argus-Minmus Spark)
    craft = mission.craft(stages=["atlas_s1", "atlas_s2", "sep", "payloads"])
    ctx = mission.ctx
    assert ctx is not None

    if mission.step("launch"):
        craft.require_vessel(part_name="service-tank-25", max_crew=0)
        _set_carrier_control(craft.vessel)
        craft.require(
            craft.launch_to_orbit(
                alt_km=LKO_ALT_KM,
                inc_deg=0.0,
                stop_at="atlas_s2",
                fairing_alt_km=55.0,
                deploy_panels=False,
                deploy_antennas=False,
                open_bays=False,
                countdown_s=5,
            ),
            "Launch Cadmus-Minmus to 100 km LKO on Atlas 1",
        )

        if not mission.dry_run:
            _deploy_carrier_only(craft.vessel)
            log.info("Atlas 1 Stage 2 in 100 km LKO with %.0f m/s dV remaining.", craft.stage_dv_ms)

    if mission.step("tmi"):
        craft.require_vessel(part_name="service-tank-25", max_crew=0)
        _set_carrier_control(craft.vessel)
        _deploy_carrier_only(craft.vessel)

        if craft.body_name == "Kerbin":
            nxt = craft.vessel.orbit.next_orbit
            if nxt is None or nxt.body.name != "Minmus":
                craft.require(craft.transfer_to("Minmus", plan_capture=False), "Minmus transfer burn")

            nxt = craft.vessel.orbit.next_orbit
            if nxt is not None and nxt.body.name == "Minmus":
                pred_pe = nxt.periapsis_altitude / 1000.0
                log.info("Predicted Minmus Pe = %.1f km (target %.1f km).", pred_pe, RESONANT_PE_KM)
                if pred_pe < 80.0 or pred_pe > 320.0:
                    try:
                        craft.course_correction(RESONANT_PE_KM)
                    except RuntimeError as exc:
                        log.warning("Mid-course correction skipped (%s); will tune in Minmus SOI.", exc)

            craft.warp_to_soi("Minmus", lead_s=30.0)

    if mission.step("capture"):
        craft.require_vessel(part_name="service-tank-25", max_crew=0)
        if craft.body_name != "Minmus":
            craft.abort(f"Expected Minmus SOI for capture, currently at {craft.body_name}.")
        _set_carrier_control(craft.vessel)

        o = craft.vessel.orbit
        pe_km = o.periapsis_altitude / 1000.0
        if o.eccentricity >= 1.0 and (pe_km < 100.0 or pe_km > 300.0):
            log.info("Minmus SOI guard: adjusting Pe %.1f km -> %.1f km.", pe_km, RESONANT_PE_KM)
            craft.require(craft.change_periapsis(RESONANT_PE_KM, at="x_from_now", lead_time=60.0), "Minmus SOI Pe guard")

        o = craft.vessel.orbit
        if o.eccentricity >= 1.0 or o.apoapsis_altitude / 1000.0 > RELAY_ALT_KM + 50.0:
            log.info("Capturing at Minmus Pe into %.0f km Ap orbit.", RELAY_ALT_KM)
            craft.require(craft.change_apoapsis(RELAY_ALT_KM, at="periapsis"), "Minmus 400 km Ap capture")

        o = craft.vessel.orbit
        inc_deg = math.degrees(o.inclination)
        if inc_deg > 1.5:
            log.info("Flattening Minmus inclination %.2f deg -> 0.0 deg at highest AN/DN.", inc_deg)
            craft.require(craft.change_inclination(0.0, at="eq_highest_ad"), "Flatten Minmus inclination")

        o = craft.vessel.orbit
        ap_km = o.apoapsis_altitude / 1000.0
        if abs(ap_km - RELAY_ALT_KM) > 10.0:
            log.info("Trimming Ap %.1f km -> %.1f km at Pe.", ap_km, RELAY_ALT_KM)
            craft.require(craft.change_apoapsis(RELAY_ALT_KM, at="periapsis"), "Trim 400 km Ap")

        o = craft.vessel.orbit
        target_pe_km = _resonant_pe_km(o.body, o.apoapsis_altitude, 2, 3)
        pe_km = o.periapsis_altitude / 1000.0
        if abs(pe_km - target_pe_km) > 2.0:
            log.info("Tuning 2:3 resonant Pe %.1f km -> %.1f km at Ap.", pe_km, target_pe_km)
            craft.require(craft.change_periapsis(target_pe_km, at="apoapsis"), "Tune 2:3 resonant Pe")

        o = craft.vessel.orbit
        log.info(
            "Resonant Minmus orbit locked: %.1f x %.1f km, Inc %.2f deg, Period %.2f h (Carrier dV %.0f m/s).",
            o.apoapsis_altitude / 1000.0,
            o.periapsis_altitude / 1000.0,
            math.degrees(o.inclination),
            o.period / 3600.0,
            craft.stage_dv_ms,
        )

    if mission.step("deploy_relays"):
        craft.require_vessel(part_name="service-tank-25", max_crew=0)
        _set_carrier_control(craft.vessel)
        last_drop_ut: float | None = None

        for idx in (1, 2, 3):
            relay_name = f"Iris-Minmus {idx}"
            if any(v.name == relay_name and v.orbit.body.name == "Minmus" for v in ctx.sc.vessels):
                log.info("%s already deployed — skipping.", relay_name)
                continue

            o = craft.vessel.orbit
            if last_drop_ut is not None:
                min_next_ut = last_drop_ut + 0.5 * o.period
                if ctx.sc.ut < min_next_ut:
                    warp_to(ctx, min_next_ut, lead_s=0.0, label=f"clear {relay_name} Ap")
                    o = craft.vessel.orbit

            t_ap = o.time_to_apoapsis
            if t_ap < 110.0:
                warp_to(ctx, ctx.sc.ut + t_ap + 120.0, lead_s=0.0, label=f"past {relay_name} Ap")
                t_ap = craft.vessel.orbit.time_to_apoapsis
            if t_ap > 140.0:
                warp_to(ctx, ctx.sc.ut + t_ap, lead_s=120.0, label=f"{relay_name} Ap")

            ctx.wait_for_comms()
            set_smart_ass(ctx, "prograde")
            time.sleep(8.0)
            set_smart_ass(ctx, "off")
            last_drop_ut = ctx.sc.ut

            mission.wait_for_player(
                f"At 400 km Ap - {craft.vessel.orbit.time_to_apoapsis:.0f}s for {relay_name}.\n"
                "  1. Right-click ONE relay TD-06 decoupler -> Decouple (do NOT press SPACE).\n"
                f"  2. Switch to the detached relay ('[' / ']') and run `missions/iris_minmus_sat.py` ({relay_name}).\n"
                "  3. Switch back to Cadmus Minmus and press ENTER to continue."
            )
            craft.require_vessel(part_name="service-tank-25", max_crew=0)
            _set_carrier_control(craft.vessel)

    if mission.step("deploy_mapper"):
        craft.require_vessel(part_name="service-tank-25", max_crew=0)
        _set_carrier_control(craft.vessel)

        if craft.vessel.parts.with_name("stackTriCoupler.v2"):
            set_smart_ass(ctx, "prograde")
            time.sleep(5.0)
            set_smart_ass(ctx, "off")
            mission.wait_for_player(
                "All 3 relays deployed. Right-click the TD-12 decoupler under the empty Tri-Coupler -> Decouple "
                "to clear the truss ceiling, then press ENTER for the 85 deg polar plane change."
            )
            craft.require_vessel(part_name="service-tank-25", max_crew=0)
            _set_carrier_control(craft.vessel)

        o = craft.vessel.orbit
        inc_now = math.degrees(o.inclination)
        if abs(inc_now - MAPPER_INC_DEG) > 3.0:
            lead = max(60.0, o.time_to_apoapsis)
            log.info("Executing 400 km Ap polar plane change %.1f -> %.1f deg (T-%.0f s).", inc_now, MAPPER_INC_DEG, lead)
            craft.require(
                craft.change_inclination(MAPPER_INC_DEG, at="x_from_now", lead_time=lead),
                "Minmus polar plane change",
            )

        o = craft.vessel.orbit
        if abs(o.periapsis_altitude / 1000.0 - MAPPER_ALT_KM) > 8.0:
            log.info("Lowering Pe %.1f km -> %.1f km at Ap.", o.periapsis_altitude / 1000.0, MAPPER_ALT_KM)
            craft.require(craft.change_periapsis(MAPPER_ALT_KM, at="apoapsis"), "Lower Pe to 80 km")

        set_smart_ass(ctx, "prograde")
        time.sleep(8.0)
        set_smart_ass(ctx, "off")
        clear_nodes(ctx)

        mission.wait_for_player(
            "In 400 x 80 km @ 85 deg polar Minmus orbit for Argus-Minmus release.\n"
            "  1. Right-click the TD-06 decoupler directly beneath Argus-Minmus (Spark engine) -> Decouple.\n"
            "  2. Switch to Argus-Minmus ('[' / ']') and run `missions/argus_minmus.py`.\n"
            "  3. Switch back to Cadmus Minmus and press ENTER to deorbit the carrier into Minmus."
        )

    if mission.step("disposal"):
        craft.require_vessel(part_name="service-tank-25", max_crew=0)
        _set_carrier_control(craft.vessel)
        if craft.stage_dv_ms > 20.0 and craft.vessel.orbit.periapsis_altitude > 0.0:
            log.info("Deorbiting Cadmus-Minmus carrier into Minmus (Pe -> -10 km, %.0f m/s rem).", craft.stage_dv_ms)
            craft.require(craft.change_periapsis(-10.0, at="x_from_now", lead_time=45.0), "Carrier Minmus disposal")
            set_smart_ass(ctx, "off")
            clear_nodes(ctx)
        log.info("Cadmus-Minmus carrier disposed cleanly — zero orbital debris.")
