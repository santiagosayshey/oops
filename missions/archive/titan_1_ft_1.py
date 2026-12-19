"""Titan 1 FT-1 — 5 m All-Hydrolox Heavy Lifter Qualification, LKO Propellant Depot & S2 Recovery.

Single-vessel mission profile (Titan 1 FT-1: 2x Clydesdale + 4x Fuji S1, 7x Vesuvius S2, 142 t Depot):
  1. ascent: Launch to 110.0 km circular equatorial LKO (0.0 deg inc) with T-10 countdown / 2 s
     Fuji hold-down ramp, dual AE-FF4 fairing jettison at 55 km, auto-staging S5 -> S4 -> S3
     (stop on S2), and payload solar/antenna deployment.
  2. depot_release (Single wait_for_player checkpoint — Rule 4 stable-orbit handoff):
     Re-validating loop parked in stable 110 km LKO while operator verifies Depot 2x Gigantor XL
     solar panels & CryoTanks LH2 cooling ON, confirms control on R-N Guidance Computer Unit (S2),
     decouples TD-37 (Stage 2 / PAW Decouple), and keeps focus on solo Titan 1 S2.
  3. s2_deorbit: Automated MechJeb symmetric plane-change burnoff (if solo S2 dV > 320 m/s,
     burning excess LH2/O down to ~220 m/s for ~27-29 t splashdown mass), then daylight
     KSC-offshore splashdown deorbit (Pe 35.0 km, lat -0.05, lon -71.2, sm_sep_bias_deg=0.0)
     via KRPC.Trajectories + MechJeb, guarded to confirm Pe < 45.0 km.
  4. s2_reentry_recovery: Stow S2 2x SP-10L panels & 2x 88-88 dishes, lock onboard stock SAS
     Retrograde (survives plasmaBlackout), rails-warp to 75.0 km falling, re-settle retrograde,
     enable RCS (airbrakes kept stowed for peak heating), and monitor autonomous 2-stage
     RealChute descent (4x Kevlar drogues @ 8 km -> 4.5 km -> cut 1.2 km; 4x Nylon 70 m
     mains @ 2.5 km -> 1.2 km) to splashdown.
"""

from __future__ import annotations

import math
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fsw import Mission, Ok, clear_nodes, set_smart_ass
from fsw.log import get_logger

log = get_logger("titan_1_ft_1")

LKO_ALT_KM = 110.0
DEORBIT_PE_KM = 35.0
KSC_OFFSHORE_LAT = -0.05
KSC_OFFSHORE_LON = -71.2  # ~35 km east of KSC coastline for clean ocean splashdown.
REENTRY_WARP_ALT_KM = 75.0
ARM_CHUTES_ALT_KM = 15.0

S2_CORE_PART = "nflv-drone-core-5-1"
S2_ENGINE_PART = "cryoengine-vesuvius-1"
# Sentinel parts on the 3.75 m LKO Propellant Depot (covers both current frozen craft and optional RC-XL001).
DEPOT_SENTINEL_PARTS = (
    "restock-drone-core-375-1",
    "Size3LargeTank",
    "snackTin4500",
    "hydrogen-375-2",
    "sspx-hub-25-1",
)


def _depot_attached(vessel) -> bool:
    """Return True if any 3.75 m LKO Propellant Depot part is still attached to the active vessel."""
    return any(bool(vessel.parts.with_name(name)) for name in DEPOT_SENTINEL_PARTS)


def _set_s2_control(craft) -> None:
    """Set flight control point to Titan 1 S2's R-N Guidance Computer Unit (root is AE-FF4 fairing)."""
    v = craft.vessel
    cores = v.parts.with_name(S2_CORE_PART)
    if not cores:
        craft.abort(f"Active vessel '{v.name}' missing S2 drone core '{S2_CORE_PART}'.")
    if v.parts.controlling != cores[0]:
        v.parts.controlling = cores[0]
        log.info("Control point set to %s.", cores[0].title)


with Mission("Titan 1 FT-1") as mission:
    # 6-stage layout (bottom -> top, matching frozen VAB/Titan 1 FT-1.craft):
    #   5: s1_liftoff (2x Clydesdale + 4x Fuji + 4x launch clamps)
    #   4: srb_sep    (2x radialDecoupler2 + 4x sepMotor1)
    #   3: s2         (TD-500 + 7x Vesuvius)
    #   2: depot_sep  (TD-37 Decoupler.3 — separates 3.75 m LKO Propellant Depot)
    #   1: drogues    (4x RC.radial Kevlar drogues: Pre 8 km, Full 4.5 km, Cut 1.2 km)
    #   0: mains      (4x RC.radial Nylon 70 m mains: Pre 2.5 km, Full 1.2 km)
    craft = mission.craft(stages=["s1_liftoff", "srb_sep", "s2", "depot_sep", "drogues", "mains"])
    ctx = mission.ctx
    assert ctx is not None

    if mission.step("ascent"):
        craft.require_vessel(part_name=S2_CORE_PART, max_crew=0)
        _set_s2_control(craft)
        if not mission.dry_run:
            craft.vessel.control.brakes = False

        res = craft.launch_to_orbit(
            alt_km=LKO_ALT_KM,
            inc_deg=0.0,
            stop_at="s2",
            fairing_alt_km=55.0,
            les_alt_km=None,
            deploy_panels=True,
            deploy_antennas=True,
            open_bays=False,
            countdown_s=10,
            hold_down_s=2,
        )
        if not isinstance(res, Ok):
            craft.abort(f"Titan 1 FT-1 ascent to {LKO_ALT_KM:.0f} km LKO failed: {res}")

        if not mission.dry_run:
            o = craft.vessel.orbit
            ap_km = o.apoapsis_altitude / 1000.0
            pe_km = o.periapsis_altitude / 1000.0
            if o.eccentricity >= 1.0 or pe_km < 75.0:
                craft.abort(f"Ascent ended in unstable orbit (Ap {ap_km:.1f} x Pe {pe_km:.1f} km).")
            craft.screenshot("depot_in_orbit")
            log.info(
                "Circular LKO achieved: %.1f x %.1f km | inc %.2f deg | S2 stack dV rem %.0f m/s.",
                ap_km,
                pe_km,
                math.degrees(o.inclination),
                craft.stage_dv_ms,
            )

    if mission.step("depot_release"):
        craft.require_vessel(part_name=S2_CORE_PART, max_crew=0)
        if craft.body_name != "Kerbin":
            craft.abort(f"Expected Kerbin orbit for Depot release, currently at {craft.body_name}.")

        o = craft.vessel.orbit
        if not mission.dry_run and (o.eccentricity >= 1.0 or o.periapsis_altitude / 1000.0 < 75.0):
            craft.abort(
                f"Rule 4 violation: cannot release Depot in unstable orbit "
                f"(ecc={o.eccentricity:.3f}, Pe={o.periapsis_altitude / 1000.0:.1f} km)."
            )

        # Re-validating handover loop (Rule 4 & Rule 10): never fall through until Depot is detached
        # and active vessel focus is verified on solo uncrewed Titan 1 S2.
        while (
            not craft.vessel.parts.with_name(S2_CORE_PART)
            or _depot_attached(craft.vessel)
            or len(craft.vessel.crew) > 0
        ):
            mission.disarm_all()
            clear_nodes(ctx)
            set_smart_ass(ctx, "off")
            v = craft.vessel
            v.control.throttle = 0.0
            v.control.sas = True
            try:
                v.control.sas_mode = ctx.sc.SASMode.stability_assist
            except Exception:
                pass
            if v.parts.with_name(S2_CORE_PART):
                _set_s2_control(craft)

            if mission.dry_run:
                break

            o = v.orbit
            mission.wait_for_player(
                f"Titan 1 S2 + LKO Propellant Depot parked in {o.apoapsis_altitude / 1000.0:.1f} x "
                f"{o.periapsis_altitude / 1000.0:.1f} km LKO (S2 stack dV {craft.stage_dv_ms:.0f} m/s):\n"
                "  1. Confirm the Depot's 2x Gigantor XL solar panels are deployed and CryoTanks\n"
                "     cooling is ON for both H375-72 LH2 tanks AND the S3-7200 Methalox tank.\n"
                "  2. Right-click R-N Guidance Computer Unit (on Titan 1 S2) -> Control From Here\n"
                "     so KSP keeps focus on S2 after decouple.\n"
                "  3. Decouple TD-37 (Stage 2 / PAW Decouple) to release the LKO Propellant Depot\n"
                "     cleanly, verify focus is on Titan 1 S2, and press Continue for automated\n"
                "     excess-fuel burnoff and KSC-offshore splashdown recovery."
            )

        # Unconditional post-separation verification & arming (Rule 4).
        craft.require_vessel(part_name=S2_CORE_PART, max_crew=0)
        if not mission.dry_run and _depot_attached(craft.vessel):
            craft.abort("LKO Propellant Depot is still attached — decouple TD-37 before S2 recovery.")
        _set_s2_control(craft)
        craft.activate_engines(part_name=S2_ENGINE_PART)
        craft.screenshot("s2_post_release")
        log.info(
            "Solo Titan 1 S2 verified and armed (7x Vesuvius | KER dV %.0f m/s).",
            craft.stage_dv_ms,
        )

    if mission.step("s2_deorbit"):
        craft.require_vessel(part_name=S2_CORE_PART, max_crew=0)
        if not mission.dry_run and _depot_attached(craft.vessel):
            craft.abort("LKO Propellant Depot is still attached — release Depot before S2 deorbit.")
        if craft.body_name != "Kerbin":
            craft.abort(f"Expected Kerbin orbit for S2 deorbit, currently at {craft.body_name}.")

        _set_s2_control(craft)
        craft.activate_engines(part_name=S2_ENGINE_PART)

        pe_now_km = craft.vessel.orbit.periapsis_altitude / 1000.0
        if pe_now_km >= 45.0:
            if not mission.dry_run and craft.stage_dv_ms > 320.0:
                excess_dv = craft.stage_dv_ms - 220.0
                v_orb = craft.vessel.orbit.speed
                half_dv = excess_dv / 2.0
                delta_inc_deg = (
                    min(35.0, math.degrees(2.0 * math.asin(min(0.85, half_dv / (2.0 * v_orb)))))
                    if v_orb > 1.0
                    else 0.0
                )
                if delta_inc_deg >= 2.0:
                    target_inc = math.degrees(craft.vessel.orbit.inclination) + delta_inc_deg
                    log.info(
                        "Automating S2 excess-fuel burnoff: %.1f t wet, %.0f m/s dV (excess %.0f m/s -> "
                        "symmetric %.1f deg plane change, reserving ~220 m/s).",
                        craft.vessel.mass / 1000.0,
                        craft.stage_dv_ms,
                        excess_dv,
                        delta_inc_deg,
                    )
                    craft.require(
                        craft.change_inclination(target_inc, at="x_from_now", lead_time=45.0),
                        "S2 excess-fuel burnoff (outbound)",
                    )
                    craft.require(
                        craft.change_inclination(0.0, at="eq_nearest_ad"),
                        "S2 excess-fuel burnoff (return to equatorial)",
                    )
                    log.info(
                        "S2 excess-fuel burnoff complete: mass %.2f t | KER dV rem %.0f m/s.",
                        craft.vessel.mass / 1000.0,
                        craft.stage_dv_ms,
                    )

            pe_now_km = craft.vessel.orbit.periapsis_altitude / 1000.0
            log.info(
                "Planning daylight KSC-offshore S2 deorbit (Pe %.1f km -> %.1f km | target %+.2f, %+.2f | dV %.0f m/s).",
                pe_now_km,
                DEORBIT_PE_KM,
                KSC_OFFSHORE_LAT,
                KSC_OFFSHORE_LON,
                craft.stage_dv_ms,
            )
            outcome = craft.deorbit_to_ksc(
                pe_km=DEORBIT_PE_KM,
                target_lat=KSC_OFFSHORE_LAT,
                target_lon=KSC_OFFSHORE_LON,
                sm_sep_bias_deg=0.0,
                daylight=True,
            )
            craft.require(outcome, "KSC splashdown deorbit")

        # Hard Rule 10 non-fallthrough guard: never enter atmospheric recovery unless Pe < 45 km.
        if not mission.dry_run:
            pe_after_km = craft.vessel.orbit.periapsis_altitude / 1000.0
            if pe_after_km >= 45.0:
                craft.abort(
                    f"S2 periapsis is {pe_after_km:.1f} km (>= 45.0 km) after deorbit — "
                    "aborting before atmospheric entry."
                )
            log.info(
                "S2 suborbital trajectory verified: %.1f x %.1f km.",
                craft.vessel.orbit.apoapsis_altitude / 1000.0,
                pe_after_km,
            )

    if mission.step("s2_reentry_recovery"):
        craft.require_vessel(part_name=S2_CORE_PART, max_crew=0)
        if not mission.dry_run and _depot_attached(craft.vessel):
            craft.abort("LKO Propellant Depot is still attached — cannot reenter combined stack.")
        if craft.body_name != "Kerbin":
            craft.abort(f"Expected Kerbin SOI for S2 reentry, currently at {craft.body_name}.")
        if not mission.dry_run and craft.vessel.orbit.periapsis_altitude / 1000.0 >= 45.0:
            craft.abort(
                f"S2 periapsis is {craft.vessel.orbit.periapsis_altitude / 1000.0:.1f} km (>= 45.0 km) — "
                "complete deorbit burn before reentry."
            )

        _set_s2_control(craft)
        craft.stow_payload(retract_panels=True, retract_antennas=True)
        craft.lock_sas_retrograde(settle_s=4.0, retract_antennas=True)

        if not mission.dry_run:
            craft.warp_to_altitude(REENTRY_WARP_ALT_KM, falling=True, lead_s=10.0)
            craft.lock_sas_retrograde(settle_s=2.0, retract_antennas=True)
            craft.vessel.control.rcs = True
            craft.vessel.control.brakes = False
            log.info("Engine-first entry armed: SAS Retrograde + RCS ON (airbrakes stowed for 2400 K peak heating).")

            res = craft.reenter_and_land(collect_science=False, arm_chutes_alt_km=ARM_CHUTES_ALT_KM)
            if not isinstance(res, Ok):
                craft.abort(f"Titan 1 S2 reentry and splashdown failed: {res}")

            craft.screenshot("s2_splashdown")
            fl = craft.vessel.flight(craft.vessel.orbit.body.reference_frame)
            log.info(
                "Titan 1 S2 recovery complete (%s at lat %+.2f, lon %+.2f) — ready for recovery.",
                craft.vessel.situation.name,
                fl.latitude,
                fl.longitude,
            )
