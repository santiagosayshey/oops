"""Ares 1 — Hardcore Uncrewed Duna Sample Return Probe (FlybyDuna + KARA Explore Duna).

Single-vessel mission profile (Ares 1 on Atlas 2, 121.75 t pad, 8,679 m/s Vac):
  1. launch        : Launch to 125 km equatorial LKO on Atlas 2 (stop_at='s2', fairing @ 55 km;
                     above Kerbin's 120 km warp cap for >= 100x transfer-window warp).
  2. duna_transfer : Plan interplanetary Hohmann transfer to Duna (preview + operator approval
                     before warping/burning) on Atlas 2 Stage 2 (~1,550 m/s spare).
  3. midcourse_sep : Warp to Sun SOI; zero-debris Atlas 2 S2 disposal (5 km Duna atmospheric impact),
                     align Normal, stage_to('lander') to drop S2 & arm Terrier, raise Duna Pe -> 75 km.
  4. duna_capture  : Warp to Duna SOI, collect High Space science (1x per type -> Storage Unit),
                     verify Kerbin CommNet LOS at Duna Pe, circularize into 75 km LDO, collect Low Space.
  5. duna_land     : Stow solar panels ONLY (NEVER retract both HG-55 dishes at Duna; optionally keep
                     1 of 2 stowed as an indestructible spare), burn ~150 deg west of sunlit Kerbin-facing
                     zone to Pe 15 km, warp to 58 km, lock SAS retrograde, arm ONLY Duna chutes (Stages 4 & 3,
                     leaving Stage 0 RC.stack untouched), verify comms & armed chutes, supervised touchdown.
  6. duna_surface  : Deploy solar panels, sweep any Flying science into Storage Unit BEFORE running
                     Surface science, photo op, operator check (Storage Unit, Parking Brake, EC,
                     Kerbin rising/east of zenith, optional 1-of-2 HG-55 spare for ascent).
  7. duna_ascent   : Sweep science into Storage Unit BEFORE liftoff, upright pitch check (>= 45 deg),
                     stow solar panels ONLY, MechJeb Classic atmospheric ascent to 105 km LDO
                     (above Duna's 100 km warp cap for 1,000x departure-window warp; autostages
                     Terrier -> EP-12 + Spark at stop_at='return_stage' for zero-debris suborbital drop).
  8. kerbin_return : Plan Duna -> Kerbin transfer (preview + operator approval), warp to Sun SOI,
                     course correction -> Kerbin Pe 34 km, warp to Kerbin SOI, fine-tune Pe 34 km,
                     warp to 120 km, stow panels ONLY & lock SAS retrograde while HG-55 has live CommNet,
                     pre-arm Stage 0 RC.stack BEFORE capsule_sep, separate, autonomous Kerbin reentry.
"""

from __future__ import annotations

from pathlib import Path
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fsw import (
    BurnedOut,
    COLLECT,
    Mission,
    clear_nodes,
    collect_all_science,
    execute_next_node,
    set_smart_ass,
    wait_until_settled,
)
from fsw.log import get_logger

log = get_logger("ares_1")

PROBE_ROOT = "restock-drone-core-0625-1"
S2_ENGINE = "cryoengine-iguanodon-1"
LANDER_ENGINE = "liquidEngine3.v2"
RETURN_ENGINE = "liquidEngineMini.v2"
DUNA_CHUTE = "RC.radial"
KERBIN_CHUTE = "RC.stack"

LKO_ALT_KM = 125.0
DUNA_DISPOSAL_PE_KM = 5.0
DUNA_ORBIT_ALT_KM = 75.0
DUNA_DEORBIT_PE_KM = 15.0
DUNA_ASCENT_ALT_KM = 55.0
KERBIN_ENTRY_PE_KM = 34.0

# 8-stage layout (bottom -> top, matching Ares 1.craft):
#   7: s1           (Allosaur + 4x Launch Clamps)
#   6: s2           (Atlas 2 EP-25 + Iguanodon, ~1,550 m/s spare in LKO)
#   5: lander       (Bottom Decoupler.1 + Terrier, 1,885 m/s Vac, 2.03 Duna TWR)
#   4: duna_drogues (2x RC.radial Kevlar drogues: minDeployment 30 km, full 2.5 km)
#   3: duna_mains   (2x RC.radial Nylon mains: minDeployment 25 km, full 700 m, 6 m/s)
#   2: return_stage (EP-12 EnginePlate5 + Spark, 1,783 m/s Vac, 3.00 Duna TWR)
#   1: capsule_sep  (Top Decoupler.1 below HeatShield1)
#   0: kerbin_chute (RC.stack Kerbin return combo chute)
STAGES = [
    "s1",
    "s2",
    "lander",
    "duna_drogues",
    "duna_mains",
    "return_stage",
    "capsule_sep",
    "kerbin_chute",
]


def _arm_active_engine(craft) -> None:
    """Activate only the lowest still-attached propulsion stage engine (never upper stages)."""
    if craft.vessel.parts.with_name(S2_ENGINE):
        craft.activate_engines(stage="s2")
    elif craft.vessel.parts.with_name(LANDER_ENGINE):
        craft.activate_engines(stage="lander")
    elif craft.vessel.parts.with_name(RETURN_ENGINE):
        craft.activate_engines(stage="return_stage")


def _plan_and_confirm_transfer(mission: Mission, craft, target_body: str) -> None:
    """Plan an interplanetary transfer node and pause for operator approval before warp/burn."""
    try:
        craft.interplanetary_transfer_to(target_body, wait_for_phase_angle=True, execute=False)
    except RuntimeError as exc:
        craft.hand_over(
            f"{craft.body_name} -> {target_body} transfer planning failed ({exc}) — plot node manually."
        )
        if craft.vessel.orbit.eccentricity >= 1.0:
            return

    nodes = craft.vessel.control.nodes
    if nodes and (nodes[0].time_to / 21600.0) > 30.0:
        waited_dv = nodes[0].delta_v
        waited_days = nodes[0].time_to / 21600.0
        log.info(
            "Phase-angle transfer is T-%.1f d (%.1f m/s); checking immediate ASAP window...",
            waited_days,
            waited_dv,
        )
        asap_ok = False
        try:
            craft.interplanetary_transfer_to(target_body, wait_for_phase_angle=False, execute=False)
            asap_nodes = craft.vessel.control.nodes
            if asap_nodes and asap_nodes[0].delta_v <= max(craft.stage_dv_ms - 200.0, waited_dv + 350.0):
                asap_ok = True
                log.info(
                    "Using ASAP transfer inside current window (dV %.1f m/s in T-%.0f s vs T-%.1f d).",
                    asap_nodes[0].delta_v,
                    asap_nodes[0].time_to,
                    waited_days,
                )
        except RuntimeError:
            pass
        if not asap_ok:
            craft.interplanetary_transfer_to(target_body, wait_for_phase_angle=True, execute=False)

    nodes = craft.vessel.control.nodes
    if not nodes:
        craft.hand_over(f"No {craft.body_name} -> {target_body} maneuver node present — plot node manually.")
        return

    n = nodes[0]
    wait_days = n.time_to / 21600.0
    log.info(
        "Planned %s -> %s transfer: dV %.1f m/s in T-%.1f Kerbin days.",
        craft.body_name,
        target_body,
        n.delta_v,
        wait_days,
    )
    mission.wait_for_player(
        f"Planned {craft.body_name} -> {target_body} transfer: dV {n.delta_v:.1f} m/s in T-{wait_days:.1f} Kerbin days "
        f"(stage dV {craft.stage_dv_ms:.0f} m/s | total {craft.remaining_dv_ms:.0f} m/s).\n"
        "  Inspect Map View (and verify warp duration / Hestia 1 Snacks if applicable).\n"
        "  You may adjust the node or leave it as planned, then press ENTER to warp & execute."
    )


with Mission("Ares 1") as mission:
    craft = mission.craft(stages=STAGES)
    ctx = mission.ctx
    assert ctx is not None

    if mission.step("launch"):
        craft.require_vessel(part_name=PROBE_ROOT, max_crew=0)
        if not craft.has_contract("Duna"):
            log.warning("No active Duna contract detected — verify Mission Control.")

        craft.set_control_from_root()
        craft.require(
            craft.launch_to_orbit(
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
            ),
            f"Launch Ares 1 to {LKO_ALT_KM:.0f} km LKO on Atlas 2",
        )
        if not mission.dry_run:
            craft.screenshot("lko_orbit")
            log.info(
                "Ares 1 in %.0f km LKO on Atlas 2 S2 (S2 dV %.0f m/s | total %.0f m/s).",
                LKO_ALT_KM,
                craft.stage_dv_ms,
                craft.remaining_dv_ms,
            )

    if mission.step("duna_transfer"):
        craft.require_vessel(part_name=PROBE_ROOT, max_crew=0)
        craft.set_control_from_root()
        craft.deploy_payload(open_bays=False)
        _arm_active_engine(craft)

        if craft.body_name == "Kerbin" and craft.vessel.orbit.eccentricity < 1.0:
            log.info("Planning Duna interplanetary transfer from LKO (stage dV %.0f m/s).", craft.stage_dv_ms)
            _plan_and_confirm_transfer(mission, craft, "Duna")
            if craft.vessel.orbit.eccentricity < 1.0 and craft.vessel.control.nodes:
                res = execute_next_node(ctx, wait_comms=True)
                if isinstance(res, BurnedOut) and craft.vessel.parts.with_name(S2_ENGINE):
                    log.warning("Atlas 2 S2 burned out mid-transfer — staging to Terrier (lander) to finish burn.")
                    craft.set_control_from_root()
                    craft.stage_to("lander")
                    craft.activate_engines(stage="lander")
                    craft.require(execute_next_node(ctx, wait_comms=True), "Finish Duna transfer on Terrier")
                else:
                    craft.require(res, "Duna interplanetary transfer burn")
            clear_nodes(ctx)
            log.info("Kerbin escape achieved (stage dV %.0f m/s rem).", craft.stage_dv_ms)

    if mission.step("midcourse_sep"):
        craft.require_vessel(part_name=PROBE_ROOT, max_crew=0)
        craft.set_control_from_root()

        if craft.body_name == "Kerbin":
            craft.warp_to_soi("Sun", lead_s=30.0)

        if craft.body_name == "Duna":
            log.info("Already in Duna SOI — skipping solar midcourse separation.")
        elif craft.body_name != "Sun":
            craft.abort(f"Expected Sun SOI for midcourse_sep, currently at {craft.body_name}.")
        else:
            ctx.sc.target_body = ctx.sc.bodies["Duna"]
            time.sleep(0.3)

            # Zero-debris Atlas 2 S2 disposal: put S2 onto a 5 km Duna atmospheric impact,
            # align Normal, separate onto Terrier, then raise Ares 1 Pe cleanly to 75 km.
            if craft.vessel.parts.with_name(S2_ENGINE):
                craft.activate_engines(stage="s2")
                if craft.stage_dv_ms >= 20.0:
                    log.info(
                        "Targeting Atlas 2 S2 onto %.0f km Duna impact (S2 dV %.0f m/s).",
                        DUNA_DISPOSAL_PE_KM,
                        craft.stage_dv_ms,
                    )
                    try:
                        res = craft.course_correction(DUNA_DISPOSAL_PE_KM)
                    except RuntimeError as exc:
                        craft.hand_over(f"Atlas 2 S2 Duna impact course correction failed ({exc}).")
                    else:
                        if isinstance(res, BurnedOut):
                            log.warning("Atlas 2 S2 ran dry during disposal burn — proceeding to separation.")
                        else:
                            craft.require(res, "Atlas 2 S2 Duna impact burn")
                    clear_nodes(ctx)
                else:
                    log.info("Atlas 2 S2 nearly dry (%.0f m/s) — separating directly.", craft.stage_dv_ms)

                set_smart_ass(ctx, "normal_plus")
                time.sleep(8.0)
                set_smart_ass(ctx, "off")

                # Control-before-decouple: root probe core stays on Ares 1.
                craft.set_control_from_root()
                craft.stage_to("lander")
                log.info("Separated spent Atlas 2 S2 — drifting 3 s clear.")
                time.sleep(3.0)

                if craft.vessel.parts.with_name(S2_ENGINE):
                    mission.wait_for_player(
                        "Atlas 2 Stage 2 is still attached or focused.\n"
                        "  Separate Stage 5 (Bottom Decoupler.1) and ensure focus is on Ares 1, then press ENTER."
                    )

            # Unconditional post-sep arming (outside carrier guard for clean --from resume).
            craft.require_vessel(part_name=PROBE_ROOT, max_crew=0)
            craft.set_control_from_root()
            _arm_active_engine(craft)
            ctx.sc.target_body = ctx.sc.bodies["Duna"]
            time.sleep(0.3)

            nxt = craft.vessel.orbit.next_orbit
            need_tune = (
                nxt is None
                or nxt.body.name != "Duna"
                or not (65.0 <= nxt.periapsis_altitude / 1000.0 <= 90.0)
            )
            if need_tune:
                log.info("Course-correcting on Terrier to %.0f km Duna Pe (above 50 km atmo).", DUNA_ORBIT_ALT_KM)
                try:
                    craft.require(
                        craft.course_correction(DUNA_ORBIT_ALT_KM),
                        "Raise Duna Pe to 75 km on Terrier",
                    )
                except RuntimeError as exc:
                    craft.hand_over(f"Terrier 75 km Duna course correction failed ({exc}).")
            clear_nodes(ctx)

            nxt = craft.vessel.orbit.next_orbit
            if nxt is None or nxt.body.name != "Duna":
                craft.hand_over("No Duna SOI encounter plotted after midcourse correction — adjust manually.")
            else:
                log.info(
                    "Duna encounter locked: predicted Pe %.1f km (Terrier dV %.0f m/s | total %.0f m/s).",
                    nxt.periapsis_altitude / 1000.0,
                    craft.stage_dv_ms,
                    craft.remaining_dv_ms,
                )

    if mission.step("duna_capture"):
        craft.require_vessel(part_name=PROBE_ROOT, max_crew=0)
        craft.set_control_from_root()
        _arm_active_engine(craft)

        if craft.body_name == "Sun":
            craft.warp_to_soi("Duna", lead_s=60.0)
        if craft.body_name != "Duna":
            craft.abort(f"Expected Duna SOI for capture, currently at {craft.body_name}.")

        # High Space Duna science (> 140 km) — 1x per experiment type -> Experiment Storage Unit.
        alt_km = craft.vessel.flight().mean_altitude / 1000.0
        if alt_km > 145.0:
            log.info("Collecting Duna High Space science at %.0f km (1x per type -> Storage Unit).", alt_km)
            craft.do_science(on_data=COLLECT, force=True, one_per_type=True)
            collect_all_science(craft.vessel)
            craft.screenshot("duna_high_space")

        o = craft.vessel.orbit
        pe_km = o.periapsis_altitude / 1000.0
        if o.eccentricity >= 1.0 and (pe_km < 60.0 or pe_km > 120.0):
            log.info("Duna SOI Pe guard: tuning Pe %.1f km -> %.0f km.", pe_km, DUNA_ORBIT_ALT_KM)
            craft.require(
                craft.change_periapsis(DUNA_ORBIT_ALT_KM, at="x_from_now", lead_time=60.0),
                "Duna SOI Pe guard",
            )

        if craft.vessel.orbit.eccentricity >= 1.0 or craft.vessel.orbit.apoapsis_altitude / 1000.0 > 120.0:
            mission.wait_for_player(
                f"Entered Duna SOI (Pe {craft.vessel.orbit.periapsis_altitude / 1000.0:.1f} km | "
                f"Terrier dV {craft.stage_dv_ms:.0f} m/s).\n"
                "  1. Check Map View: verify green Kerbin CommNet line-of-sight at Duna periapsis.\n"
                "     (If Duna will occlude Kerbin at Pe, tweak Pe/timing manually before continuing.)\n"
                "  2. Press ENTER to execute Duna 75 km orbital capture at periapsis."
            )
            craft.require(craft.circularize(at="periapsis"), "Duna 75 km orbital capture")

        # Low Space Duna science (50 km < alt < 140 km) — 1x per type -> Experiment Storage Unit.
        alt_km = craft.vessel.flight().mean_altitude / 1000.0
        if 50.0 < alt_km < 140.0:
            log.info("Collecting Duna Low Space science at %.1f km (1x per type -> Storage Unit).", alt_km)
            craft.do_science(on_data=COLLECT, force=True, one_per_type=True)
            collect_all_science(craft.vessel)
            craft.screenshot("duna_low_orbit")

        log.info(
            "In Low Duna Orbit (Terrier dV %.0f m/s | total %.0f m/s).",
            craft.stage_dv_ms,
            craft.remaining_dv_ms,
        )

    if mission.step("duna_land"):
        craft.require_vessel(part_name=PROBE_ROOT, max_crew=0)
        if craft.body_name != "Duna":
            craft.abort(f"Expected Duna for landing, currently at {craft.body_name}.")

        craft.set_control_from_root()
        if craft.vessel.situation.name not in ("landed", "splashed"):
            _arm_active_engine(craft)
            # HARDCORE RULE: Retract solar panels ONLY — NEVER retract both HG-55 antennas at Duna
            # (requireSignalForControl=True would permanently brick the probe!).
            craft.stow_payload(retract_panels=True, retract_antennas=False, close_bays=True)

            if craft.vessel.orbit.periapsis_altitude / 1000.0 > 25.0:
                mission.wait_for_player(
                    f"Ready for Duna deorbit from {craft.vessel.flight().mean_altitude / 1000.0:.1f} km LDO "
                    f"(Terrier dV {craft.stage_dv_ms:.0f} m/s | total {craft.remaining_dv_ms:.0f} m/s).\n"
                    "  1. Solar panels are STOWED; HG-55 dishes remain EXTENDED (NEVER retract both at Duna!).\n"
                    "     TIP: You may retract 1 of the 2 HG-55 dishes via PAW as an indestructible spare\n"
                    "     for atmospheric entry (1x HG-55 = 35.36 Gm range, plenty for Duna CommNet).\n"
                    "  2. Check Map View: warp until ~150 deg WEST of a sunlit, flat Kerbin-facing\n"
                    "     Lowlands/Midlands landing zone so entry brings Ares 1 down in Kerbin LOS.\n"
                    "  3. Press ENTER to burn Pe -> 15 km, warp to 58 km, and arm ONLY Duna chutes (Stages 4 & 3)."
                )
                craft.require(
                    craft.change_periapsis(DUNA_DEORBIT_PE_KM, at="x_from_now", lead_time=45.0),
                    "Duna deorbit burn (Pe 15 km)",
                )

            if craft.vessel.flight().mean_altitude / 1000.0 > 58.5:
                craft.warp_to_altitude(58.0, falling=True, lead_s=10.0)
            craft.lock_sas_retrograde(settle_s=4.0, retract_antennas=False)

            # Arm ONLY Stage 4 (duna_drogues) & Stage 3 (duna_mains) via explicit staging so Stage 0
            # RC.stack (Kerbin return chute) remains untouched (never call reenter_and_land() on Duna!).
            duna_mains_stage = craft.stage_number("duna_mains")
            if duna_mains_stage is not None and craft.current_stage > duna_mains_stage:
                craft.stage_to("duna_drogues")
                craft.stage_to("duna_mains")
            craft.vessel.control.gear = True

            duna_chutes = [c for c in craft.vessel.parts.parachutes if c.part.name == DUNA_CHUTE]
            armed_duna = sum(1 for c in duna_chutes if c.armed or c.deployed)
            if duna_chutes and armed_duna < len(duna_chutes) and ctx.has_comms():
                armed_duna = craft.arm_parachutes(part_name=DUNA_CHUTE)
            comms_live = ctx.has_comms()
            if not comms_live:
                log.warning("At 58 km above Duna with NO CommNet signal!")
            if duna_chutes and armed_duna < len(duna_chutes):
                log.warning("Only %d/%d Duna RC.radial chutes report armed at 58 km!", armed_duna, len(duna_chutes))
            else:
                log.info(
                    "Duna drogues & mains armed (%d/%d RC.radial; Stage 0 RC.stack untouched), LT-2 gear extended.",
                    armed_duna,
                    len(duna_chutes),
                )

            # Monitor atmospheric descent, automatically sweeping High Flying (12-45 km, rerunnables)
            # and Low Flying (<11 km, 1x all incl. 3rd SC-9001 & Goo, leaving 4th for Surface) into
            # the Experiment Storage Unit. Operator remains free to apply gentle Terrier puffs manually.
            log.info(
                "Monitoring Duna descent (CommNet %s | chutes %d/%d) — auto-collecting High & Low Flying science.",
                "LIVE" if comms_live else "NO SIGNAL",
                armed_duna,
                len(duna_chutes),
            )
            high_fly_done = False
            low_fly_done = False
            while craft.vessel.situation.name not in ("landed", "splashed"):
                alt_km = craft.vessel.flight().mean_altitude / 1000.0
                if not high_fly_done and 12.5 < alt_km < 45.0:
                    log.info("Collecting Duna High Flying science at %.1f km (rerunnables -> Storage Unit).", alt_km)
                    craft.do_science(
                        experiments=("barometerScan", "temperatureScan", "atmosphereAnalysis", "telemetryReport"),
                        on_data=COLLECT,
                        force=True,
                        one_per_type=True,
                    )
                    collect_all_science(craft.vessel)
                    high_fly_done = True
                elif not low_fly_done and alt_km < 11.0:
                    log.info("Collecting Duna Low Flying science at %.1f km (1x all -> Storage Unit).", alt_km)
                    craft.do_science(on_data=COLLECT, force=True, one_per_type=True)
                    collect_all_science(craft.vessel)
                    craft.screenshot("duna_chutes_descent")
                    low_fly_done = True
                time.sleep(0.5)

            craft.vessel.control.throttle = 0.0
            craft.vessel.control.sas = True
            craft.require(wait_until_settled(ctx, hold_sec=3.0), "Confirm upright settle on Duna")

    if mission.step("duna_surface"):
        craft.require_vessel(part_name=PROBE_ROOT, max_crew=0)
        if craft.body_name != "Duna" or craft.vessel.situation.name != "landed":
            craft.abort(f"Expected landed on Duna, currently {craft.vessel.situation.name} on {craft.body_name}.")

        craft.set_control_from_root()
        craft.deploy_payload(open_bays=False)
        time.sleep(3.5)

        # Sweep any Flying/atmosphere science into the Experiment Storage Unit BEFORE running
        # Surface science so full instruments cannot block Surface collection.
        collect_all_science(craft.vessel)
        log.info("Running Duna surface science (1x per type -> Experiment Storage Unit).")
        craft.do_science(on_data=COLLECT, force=True, one_per_type=True)
        collect_all_science(craft.vessel)
        craft.screenshot("duna_surface")

        mission.wait_for_player(
            f"Duna surface science collected (Terrier dV {craft.stage_dv_ms:.0f} m/s | total {craft.remaining_dv_ms:.0f} m/s).\n"
            "  1. Right-click Experiment Storage Unit ('restock-sciencebox-stack-1') and confirm High Space,\n"
            "     Low Space, and Surface Duna experiments are safely stored inside.\n"
            "  2. Check EC is topped up and verify Parking Brake is DISENGAGED before liftoff.\n"
            "  3. Optional spare: you may retract 1 of the 2 HG-55 dishes via PAW for atmospheric ascent\n"
            "     (1x HG-55 stays live; launch_to_orbit auto-deploys both once safely above 50.5 km).\n"
            "  4. Confirm Kerbin is RISING / EAST of zenith (continuous CommNet LOS during 90 deg climb),\n"
            f"     then press ENTER for Duna atmospheric ascent -> {DUNA_ASCENT_ALT_KM:.0f} km LDO."
        )

    if mission.step("duna_ascent"):
        craft.require_vessel(part_name=PROBE_ROOT, max_crew=0)
        if craft.body_name != "Duna":
            craft.abort(f"Expected Duna for ascent, currently at {craft.body_name}.")

        craft.set_control_from_root()
        # Sweep all science into Experiment Storage Unit BEFORE liftoff so nothing is lost when Terrier drops.
        collect_all_science(craft.vessel)

        if craft.vessel.situation.name == "landed":
            pitch = craft.vessel.flight().pitch
            if pitch < 45.0:
                craft.hand_over(
                    f"Ares 1 pitch on Duna is {pitch:.1f} deg (< 45 deg — tilted on slope). "
                    "Orient upright or fly liftoff manually, then press ENTER."
                )

            if craft.vessel.situation.name == "landed":
                # Keep live HG-55 extended for CommNet; stow solar panels ONLY for atmospheric ascent.
                craft.stow_payload(retract_panels=True, retract_antennas=False, close_bays=True)
                _arm_active_engine(craft)
                craft.require(
                    craft.launch_to_orbit(
                        alt_km=DUNA_ASCENT_ALT_KM,
                        inc_deg=0.0,
                        stop_at="return_stage",
                        fairing_alt_km=55.0,
                        les_alt_km=None,
                        deploy_panels=True,
                        deploy_antennas=True,
                        countdown_s=5,
                        hold_down_s=0,
                    ),
                    f"Duna atmospheric ascent to {DUNA_ASCENT_ALT_KM:.0f} km orbit",
                )

        # Resume guard if already off surface with Pe still inside atmosphere.
        if craft.vessel.orbit.periapsis_altitude / 1000.0 < 55.0:
            _arm_active_engine(craft)
            vspd = craft.vessel.flight(craft.vessel.orbit.body.reference_frame).vertical_speed
            if craft.vessel.orbit.time_to_apoapsis >= 20.0 and vspd >= 0.0:
                res = craft.circularize(at="apoapsis")
            else:
                res = craft.change_periapsis(DUNA_ASCENT_ALT_KM, at="x_from_now", lead_time=10.0)
            if isinstance(res, BurnedOut) and craft.vessel.parts.with_name(LANDER_ENGINE):
                log.warning("Terrier burned out during Duna circularization — staging to return_stage (Spark).")
                craft.set_control_from_root()
                craft.stage_to("return_stage")
                craft.activate_engines(stage="return_stage")
                craft.require(
                    craft.change_periapsis(DUNA_ASCENT_ALT_KM, at="x_from_now", lead_time=10.0),
                    "Complete Duna orbit insertion on Spark",
                )
            else:
                craft.require(res, f"Duna {DUNA_ASCENT_ALT_KM:.0f} km circularization")

        clear_nodes(ctx)
        craft.deploy_payload(open_bays=False)
        craft.screenshot("duna_departure_orbit")
        if craft.vessel.parts.with_name(LANDER_ENGINE):
            log.info(
                "In %.0f km Duna orbit with Terrier still attached (%.0f m/s rem | total %.0f m/s) — "
                "will expend/stage lander during Kerbin departure.",
                DUNA_ASCENT_ALT_KM,
                craft.stage_dv_ms,
                craft.remaining_dv_ms,
            )
        else:
            log.info(
                "In %.0f km Duna orbit on return_stage Spark (%.0f m/s dV remaining; lander disposed suborbitally).",
                DUNA_ASCENT_ALT_KM,
                craft.stage_dv_ms,
            )

    if mission.step("kerbin_return"):
        craft.require_vessel(part_name=PROBE_ROOT, max_crew=0)
        craft.set_control_from_root()

        if craft.body_name == "Duna":
            if craft.vessel.parts.with_name(LANDER_ENGINE):
                if craft.stage_dv_ms < 25.0:
                    log.warning(
                        "Lander stage is dry in Duna orbit (%.0f m/s) — staging to return_stage (Spark); "
                        "spent lander will remain as Duna orbital debris.",
                        craft.stage_dv_ms,
                    )
                    craft.set_control_from_root()
                    craft.stage_to("return_stage")
                    time.sleep(2.0)
                else:
                    log.info(
                        "Retaining fueled Terrier lander (%.0f m/s) for Duna -> Kerbin departure burn "
                        "(avoiding Duna orbital debris).",
                        craft.stage_dv_ms,
                    )

            _arm_active_engine(craft)
            craft.deploy_payload(open_bays=False)

            if craft.vessel.orbit.eccentricity < 1.0:
                log.info(
                    "Planning Duna -> Kerbin interplanetary transfer (stage dV %.0f m/s | total %.0f m/s).",
                    craft.stage_dv_ms,
                    craft.remaining_dv_ms,
                )
                _plan_and_confirm_transfer(mission, craft, "Kerbin")
                if craft.vessel.orbit.eccentricity < 1.0 and craft.vessel.control.nodes:
                    res = execute_next_node(ctx, wait_comms=True)
                    if isinstance(res, BurnedOut) and craft.vessel.parts.with_name(LANDER_ENGINE):
                        log.warning("Lander stage spent mid-ejection — staging to return_stage (Spark) to finish burn.")
                        craft.set_control_from_root()
                        craft.stage_to("return_stage")
                        craft.activate_engines(stage="return_stage")
                        craft.require(execute_next_node(ctx, wait_comms=True), "Finish Kerbin transfer on Spark")
                    else:
                        craft.require(res, "Duna -> Kerbin interplanetary transfer")
                clear_nodes(ctx)

            craft.warp_to_soi("Sun", lead_s=30.0)

        if craft.body_name == "Sun":
            if craft.vessel.parts.with_name(LANDER_ENGINE):
                log.info("Shedding remaining lander stage in Sun SOI before Kerbin course correction.")
                set_smart_ass(ctx, "normal_plus")
                time.sleep(5.0)
                set_smart_ass(ctx, "off")
                craft.set_control_from_root()
                craft.stage_to("return_stage")
                time.sleep(2.0)

            craft.set_control_from_root()
            craft.activate_engines(stage="return_stage")
            ctx.sc.target_body = ctx.sc.bodies["Kerbin"]
            time.sleep(0.3)

            nxt = craft.vessel.orbit.next_orbit
            need_tune = (
                nxt is None
                or nxt.body.name != "Kerbin"
                or not (30.0 <= nxt.periapsis_altitude / 1000.0 <= 38.0)
            )
            if need_tune:
                log.info("Course-correcting in Sun SOI to Kerbin Pe %.0f km.", KERBIN_ENTRY_PE_KM)
                try:
                    craft.require(
                        craft.course_correction(KERBIN_ENTRY_PE_KM),
                        "Mid-course correction to Kerbin Pe 34 km",
                    )
                except RuntimeError as exc:
                    craft.hand_over(f"Kerbin 34 km course correction failed ({exc}).")
            clear_nodes(ctx)

            nxt = craft.vessel.orbit.next_orbit
            if nxt is None or nxt.body.name != "Kerbin":
                craft.hand_over("No Kerbin SOI encounter plotted — adjust trajectory manually.")
            else:
                log.info("Kerbin encounter locked: predicted Pe %.1f km.", nxt.periapsis_altitude / 1000.0)
            craft.warp_to_soi("Kerbin", lead_s=60.0)

        if craft.body_name != "Kerbin":
            craft.abort(f"Expected Kerbin SOI for reentry, currently at {craft.body_name}.")

        craft.set_control_from_root()
        if craft.vessel.parts.with_name(RETURN_ENGINE):
            craft.activate_engines(stage="return_stage")
            pe_km = craft.vessel.orbit.periapsis_altitude / 1000.0
            if pe_km < 28.0 or pe_km > 40.0:
                log.info("Fine-tuning Kerbin entry Pe %.1f km -> %.0f km.", pe_km, KERBIN_ENTRY_PE_KM)
                craft.require(
                    craft.change_periapsis(KERBIN_ENTRY_PE_KM, at="x_from_now", lead_time=60.0),
                    "Fine-tune Kerbin entry Pe to 34 km",
                )

            collect_all_science(craft.vessel)
            craft.warp_to_altitude(120.0, falling=True, lead_s=10.0)
            craft.screenshot("kerbin_reentry_interface")

            # HARDCORE COMMNET RULE: Keep HG-55 extended while locking SAS Retrograde and pre-arming
            # Stage 0 RC.stack BEFORE capsule_sep (RC-XS1 5k internal antenna loses Iris 1-6 link
            # on the non-KSC hemisphere once HG-55 is jettisoned!). RC.stack has mustGoDown=True
            # (30 km drogue / 900 m main) and deploys autonomously through plasma + 0% CommNet blackout.
            craft.stow_payload(retract_panels=True, retract_antennas=False, close_bays=True)
            craft.lock_sas_retrograde(settle_s=4.0, retract_antennas=False)
            armed = craft.arm_parachutes(part_name=KERBIN_CHUTE)
            if armed < 1:
                craft.hand_over(
                    "Failed to pre-arm Stage 0 RC.stack before capsule_sep! "
                    "Arm RC.stack manually while HG-55 still has CommNet, then press ENTER to separate."
                )

            # Control-before-decouple: root RC-XS1 stays on the return capsule.
            craft.set_control_from_root()
            craft.stage_to("capsule_sep")
            log.info(
                "Separated return_stage (Spark) — return capsule locked SAS Retrograde with RC.stack pre-armed."
            )
            time.sleep(2.0)

        craft.require(
            craft.reenter_and_land(collect_science=False, arm_chutes_alt_km=15.0),
            "Kerbin atmospheric reentry & touchdown",
        )
        craft.screenshot("kerbin_touchdown")
        log.info("Ares 1 sample return capsule safely recovered on Kerbin!")
