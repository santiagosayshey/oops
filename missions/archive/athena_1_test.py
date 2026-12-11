"""Athena 1 Pad Systems & LES Abort Qualification Test (Uncrewed).

Tests on the launchpad before committing crew:
  1. systems_check:
     - Verifies 0 crew aboard.
     - Opens FL-T6000 Service Bay doors, deploys OX-10L solar panels & DTS-M1 antenna.
     - Runs pad science sensors and tests ScienceBox CollectAllAction storage.
     - Retracts panels & antenna, closes Service Bay doors cleanly.
     - Pauses briefly for visual inspection before firing LES.
  2. pad_abort:
     - Triggers Decoupler.2 + LaunchEscapeSystem directly (keeps Poodle cold on pad!).
     - Logs peak altitude, speed, and G-load; jettisons spent LES off Clamp-O-Tron near apogee.
     - Arms 2x Drogues and 4x Mains, monitors capsule pitch/hang under chutes, and logs touchdown.
"""

from __future__ import annotations

from pathlib import Path
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fsw import KEEP, Mission, run_science
from fsw.log import get_logger

log = get_logger("athena_1_test")


def _box_statuses(vessel) -> list[str]:
    out = []
    for idx, p in enumerate([p for p in vessel.parts.all if p.name == "ScienceBox"], start=1):
        val = "?"
        for m in p.modules:
            if m.name == "ModuleScienceContainer":
                for f in m.field_list:
                    if f.gui_name == "Status":
                        val = str(f.value)
                        break
        out.append(f"ESU#{idx}={val}")
    return out


def _collect_box(part) -> bool:
    for m in part.modules:
        if m.name != "ModuleScienceContainer":
            continue
        for act in m.action_list:
            if "collect" in act.gui_name.lower() or "collect" in act.name.lower():
                act.activated = True
                time.sleep(0.4)
                return True
    return False


with Mission("Athena 1 Test", require_mechjeb=False) as mission:
    craft = mission.craft()

    if mission.step("systems_check"):
        v = craft.vessel
        if len(v.crew) > 0:
            craft.abort(f"Athena 1 test must be UNCREWED (found {[c.name for c in v.crew]} aboard).")

        log.info("Opening FL-T6000 Service Bay doors...")
        for bay in v.parts.cargo_bays:
            bay.open = True
        time.sleep(3.0)
        log.info("Cargo bay open states: %s", [b.open for b in v.parts.cargo_bays])

        log.info("Deploying solar panels and DTS-M1 antenna...")
        for sp in v.parts.solar_panels:
            if sp.deployable:
                sp.deployed = True
        for ant in v.parts.antennas:
            if ant.deployable:
                ant.deployed = True
        time.sleep(4.5)
        log.info(
            "Solar deployed: %s | Antennas deployed: %s",
            [sp.state.name for sp in v.parts.solar_panels],
            [ant.deployed for ant in v.parts.antennas],
        )

        log.info("Testing pad science sensors & ScienceBox collection...")
        res = run_science(mission.ctx, on_data=KEEP, force=True, one_per_type=True)
        log.info("Sensors triggered: %d (%s)", len(res), ", ".join(f"{r.title}:{r.status}" for r in res))
        boxes = [p for p in v.parts.all if p.name == "ScienceBox"]
        if boxes:
            _collect_box(boxes[0])
        log.info("ScienceBox status after collect: %s", " | ".join(_box_statuses(v)))

        log.info("Retracting panels/antenna and closing Service Bay for abort test...")
        for sp in v.parts.solar_panels:
            if sp.deployable:
                sp.deployed = False
        for ant in v.parts.antennas:
            if ant.deployable:
                ant.deployed = False
        for bay in v.parts.cargo_bays:
            bay.open = False
        time.sleep(4.0)

        mission.wait_for_player(
            "Pad systems check complete (check bay doors, panels, antenna, and science visually). "
            "Click Continue to fire the UNCREWED LES Pad Abort + Chute Hang test."
        )

    if mission.step("pad_abort"):
        v = craft.vessel
        if len(v.crew) > 0:
            craft.abort("Refusing to fire pad abort with crew aboard.")

        les_parts = [p for p in v.parts.all if p.name == "LaunchEscapeSystem"]
        dec_parts = [p for p in v.parts.all if p.name == "Decoupler.2"]
        if not les_parts or not dec_parts:
            craft.abort(f"Missing LES ({len(les_parts)}) or Decoupler.2 ({len(dec_parts)}).")

        # Ensure throttle is zero so Poodle stays cold on the pad.
        v.control.throttle = 0.0
        v.control.sas = True
        time.sleep(0.3)

        log.info("FIRING PAD ABORT: Decoupler.2 decouple + LaunchEscapeSystem ignition.")
        dec_parts[0].decoupler.decouple()
        les_parts[0].engine.active = True

        srf_ref = v.orbit.body.reference_frame
        peak_alt_m = 0.0
        peak_spd = 0.0
        peak_g = 0.0
        les_jettisoned = False
        chutes_armed = False
        last_log = 0.0
        start_t = time.monotonic()

        while True:
            v = craft.vessel
            fl = v.flight(srf_ref)
            fl_s = v.flight()
            alt_m = fl_s.mean_altitude
            radar_m = fl_s.surface_altitude
            spd = fl.speed
            vspd = fl.vertical_speed
            g_force = fl.g_force
            pitch = fl_s.pitch
            sit = v.situation.name

            peak_alt_m = max(peak_alt_m, alt_m)
            peak_spd = max(peak_spd, spd)
            peak_g = max(peak_g, g_force)

            # Jettison spent LES off Clamp-O-Tron once motor burns out and vertical speed drops near apogee.
            if not les_jettisoned and (time.monotonic() - start_t) > 2.5 and vspd < 40.0:
                for p in list(v.parts.all):
                    if p.name == "LaunchEscapeSystem":
                        for m in p.modules:
                            if "decouple" in m.name.lower():
                                for ev in m.event_list:
                                    if "decouple" in ev.gui_name.lower():
                                        ev.trigger()
                                        les_jettisoned = True
                                        log.info("Jettisoned spent LES at %.0f m (vspd %.1f m/s).", alt_m, vspd)
                                        break
                if not les_jettisoned:
                    for dp in v.parts.docking_ports:
                        try:
                            dp.undock()
                            les_jettisoned = True
                            log.info("Decoupled spent LES via Clamp-O-Tron at %.0f m.", alt_m)
                            break
                        except Exception:
                            pass

            # Arm drogues & mains once falling past apogee.
            if not chutes_armed and (time.monotonic() - start_t) > 3.5 and vspd < 5.0:
                v.control.sas = False
                armed_n = 0
                for ch in v.parts.parachutes:
                    if not ch.armed and not ch.deployed:
                        ch.arm()
                        armed_n += 1
                chutes_armed = True
                log.info("Armed %d parachutes at %.0f m (vspd %.1f m/s).", armed_n, alt_m, vspd)

            now = time.monotonic()
            if now - last_log >= 2.0:
                states = [c.state.name for c in v.parts.parachutes]
                log.info(
                    "Abort: Alt %5.0f m (radar %4.0f m) | Vspd %+6.1f m/s | Pitch %+5.1f° | Chutes: %s",
                    alt_m,
                    radar_m,
                    vspd,
                    pitch,
                    ",".join(sorted(set(states))) if states else "none",
                )
                last_log = now

            if sit in ("landed", "splashed") and (time.monotonic() - start_t) > 6.0:
                log.info(
                    "PAD ABORT TEST COMPLETE (%s): Peak Alt %.0f m | Peak Speed %.1f m/s | Peak %.1f G | "
                    "Final Pitch %+.1f° | Intact parts: %d",
                    sit,
                    peak_alt_m,
                    peak_spd,
                    peak_g,
                    pitch,
                    len(v.parts.all),
                )
                break
            time.sleep(0.25)
