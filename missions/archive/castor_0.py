"""Castor 0 — Uncrewed Mk1-3 in-flight Max-Q Launch Escape System (LES) abort test."""

from __future__ import annotations

from pathlib import Path
import sys
import time

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from fsw import (
    Craft,
    Mission,
    MissionAbort,
    countdown,
    set_smart_ass,
)

ABORT_ALT_M = 2500.0
ABORT_SPEED_MS = 250.0


def _find_les(vessel):
    for p in vessel.parts.all:
        if "LaunchEscapeSystem" in p.name or "les" in p.name.lower():
            return p
    return None


def main() -> int:
    with Mission("Castor 0") as mission:
        ctx = mission.ctx
        assert ctx is not None
        craft = Craft(mission)
        v = ctx.vessel
        srf_ref = v.orbit.body.reference_frame

        with mission.step("preflight"):
            if v.crew:
                names = ", ".join(c.name for c in v.crew)
                raise MissionAbort(f"Castor 0 must be uncrewed (found crew: {names}).")

            les = _find_les(v)
            if les is None:
                raise MissionAbort("Launch Escape System not found on vessel.")

            les_sf = les.resources.amount("SolidFuel")
            mission.log.info(
                "Pre-flight OK: %s | uncrewed | mass=%.2ft | LES SolidFuel=%.1f | stage=%d | dV=%.0f m/s",
                v.name,
                v.mass / 1000.0,
                les_sf,
                craft.current_stage,
                craft.stage_dv_ms,
            )
            if mission.dry_run:
                mission.log.info("Dry-run complete.")
                return 0

        with mission.step("climb"):
            sa = ctx.mj.smart_ass
            sa.surface_heading = 90.0
            sa.surface_pitch = 85.0
            sa.surface_roll = 0.0
            sa.autopilot_mode = ctx.mj.SmartASSAutopilotMode.surface
            sa.update(False)

            v.control.throttle = 1.0
            countdown(3, "Igniting test booster")
            craft.stage_next(settle_s=0.3)

            t0 = time.monotonic()
            last_log = 0.0
            while True:
                fl = v.flight(srf_ref)
                alt_m = fl.mean_altitude
                spd = fl.speed
                q_kpa = fl.dynamic_pressure / 1000.0
                now = time.monotonic()

                if now - last_log >= 2.0:
                    mission.log.info(
                        "Climb: Alt %6.0f m | Speed %5.1f m/s | Q %4.1f kPa | G %.2f",
                        alt_m,
                        spd,
                        q_kpa,
                        fl.g_force,
                    )
                    last_log = now

                if alt_m >= ABORT_ALT_M or spd >= ABORT_SPEED_MS:
                    mission.log.info(
                        "Abort trigger reached: Alt %.0f m | Speed %.1f m/s | Q %.1f kPa.",
                        alt_m,
                        spd,
                        q_kpa,
                    )
                    break
                if now - t0 > 45.0:
                    raise MissionAbort("Climb timeout before abort threshold.")
                time.sleep(0.15)

        with mission.step("abort"):
            # Release attitude hold so the LES pitch-over motor pulls capsule cleanly off the booster path.
            set_smart_ass(ctx, "off")
            v.control.sas = False
            v.control.throttle = 0.0

            parts_before = len(v.parts.all)
            mission.log.info("Triggering ABORT action group (booster shutdown + decouple + LES ignition).")
            v.control.abort = True

            t_abort = time.monotonic()
            peak_g = 0.0
            peak_spd = 0.0
            while time.monotonic() - t_abort < 2.5:
                fl = v.flight(srf_ref)
                peak_g = max(peak_g, fl.g_force)
                peak_spd = max(peak_spd, fl.speed)
                time.sleep(0.05)

            parts_after = len(v.parts.all)
            les = _find_les(v)
            sf_left = les.resources.amount("SolidFuel") if les is not None else 0.0
            mission.log.info(
                "Abort burn complete: parts %d -> %d | peak %.1f G | peak %.1f m/s | LES SF left=%.1f",
                parts_before,
                parts_after,
                peak_g,
                peak_spd,
                sf_left,
            )

            # Coast to near apogee before jettisoning the spent LES tower.
            max_alt = 0.0
            t_coast = time.monotonic()
            while time.monotonic() - t_coast < 40.0:
                fl = v.flight(srf_ref)
                max_alt = max(max_alt, fl.mean_altitude)
                if fl.vertical_speed <= 15.0:
                    mission.log.info(
                        "Near apogee: Alt %.0f m (peak %.0f m) | Vspd %.1f m/s | Speed %.1f m/s.",
                        fl.mean_altitude,
                        max_alt,
                        fl.vertical_speed,
                        fl.speed,
                    )
                    break
                time.sleep(0.2)

        with mission.step("jettison_les"):
            les = _find_les(v)
            if les is not None:
                mission.log.info("Jettisoning spent Launch Escape System (stage %d -> %d).", craft.current_stage, craft.current_stage - 1)
                craft.stage_next(settle_s=0.8)
                if _find_les(v) is not None and les.decoupler is not None:
                    mission.log.warning("LES still attached after staging; firing built-in decoupler directly.")
                    les.decoupler.decouple()
                    time.sleep(0.8)
                if _find_les(v) is None:
                    mission.log.info("LES cleanly jettisoned; Clamp-O-Tron docking port clear.")
                else:
                    mission.log.warning("LES still detected on vessel after decouple attempt.")
            else:
                mission.log.info("LES already detached.")

        with mission.step("recovery"):
            craft.reenter_and_land(collect_science=False, arm_chutes_alt_km=15.0)
            fl = v.flight(srf_ref)
            has_hs = any("HeatShield" in p.name for p in v.parts.all)
            has_port = any("dockingPort" in p.name for p in v.parts.all)
            mission.log.info(
                "Castor 0 recovered state: %s | parts=%d | HeatShield=%s | DockingPort=%s | lat=%.3f lon=%.3f",
                v.situation.name,
                len(v.parts.all),
                "OK" if has_hs else "MISSING",
                "OK" if has_port else "MISSING",
                fl.latitude,
                fl.longitude,
            )

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
