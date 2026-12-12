"""Hermes 3 — Autonomous LF/Ox + MP Orbital Refuel Tanker for Athena 2 (Hestia Expedition 4).

Single-vessel mission profile (3.84 t tanker on Hyperion 1 Booster):
  1. Launch on Hyperion 1 Booster to 100 km equatorial LKO (smooth T-3 hold-down ramp,
     55 km fairing jettison, stop on Hyperion 1 Stage 2).
  2. Operator separates Hermes 3 (Stage 0), manually deorbits Hyperion 1 Stage 2, and
     returns focus to Hermes 3.
  3. Rendezvous 80 m off 'Hestia Expedition 4' (271 x 267 km) with 15-orbit phasing cap.
  4. Hard dock nose Clamp-O-Tron to Athena 2 (0.35 m/s) and safe Terrier.
  5. Operator transfers ~145 LF / 177 Ox (+500 m/s Poodle on Athena 2) and ~64 MP
     (Athena 2 170/170 MP), lets solar top Athena 2 EC to 4,250/4,250, then manually
     undocks keeping focus on Hermes 3 and backs ~30 m clear.
  6. Hermes 3 re-enables Terrier and self-deorbits cleanly (Pe 20 km, zero debris).
"""

from __future__ import annotations

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fsw import Mission
from fsw.log import get_logger

log = get_logger("hermes_3")

TARGET_NAME = "Hestia Expedition 4"
LKO_ALT_KM = 100.0
DEORBIT_PE_KM = 20.0


with Mission("Hermes 3") as mission:
    # 3-stage layout (bottom -> top, matching Hermes 3.craft on Hyperion 1):
    #   2: s1     (5x MR-1 'Compsognathus' + 2x launch clamps)
    #   1: s2     (EP-18 + MU-10 'Buzzard')
    #   0: tanker (TD-12 + LV-909 'Terrier')
    craft = mission.craft(stages=["s1", "s2", "tanker"])

    if mission.step("launch"):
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
            ),
            "Hyperion 1 ascent to 100 km LKO",
        )
        if not mission.dry_run:
            craft.screenshot("lko_orbit")
            log.info("100 km LKO achieved on Hyperion 1 Stage 2 (%.0f m/s rem).", craft.stage_dv_ms)

    if mission.step("sep"):
        if craft.current_stage > craft.stage_number("tanker"):
            mission.wait_for_player(
                f"Hyperion 1 Stage 2 in 100 km LKO ({craft.stage_dv_ms:.0f} m/s rem).\n"
                "  1. Press SPACE once (Stage 0) to separate Hermes 3 and arm the Terrier.\n"
                "  2. Switch to Hyperion 1 Stage 2 and manually deorbit it.\n"
                "  3. Switch back to Hermes 3 and press ENTER to rendezvous with Athena 2."
            )

        craft.set_control_from_root()
        craft.activate_engines()
        craft.deploy_payload(open_bays=False)
        log.info("Hermes 3 armed solo (%.0f m/s dV).", craft.stage_dv_ms)

    if mission.step("rendezvous"):
        craft.set_control_from_root()
        craft.activate_engines()
        craft.require(
            craft.rendezvous(TARGET_NAME, distance_m=80.0, max_phasing_orbits=15),
            f"Rendezvous 80 m off {TARGET_NAME}",
        )
        craft.screenshot("athena_approach")
        log.info("Holding 80 m off %s (%.0f m/s dV).", TARGET_NAME, craft.stage_dv_ms)

    if mission.step("dock"):
        craft.set_control_from_root()
        craft.require(
            craft.dock_with(TARGET_NAME, speed_limit=0.35),
            f"Hard dock to {TARGET_NAME}",
        )
        craft.screenshot("athena_docked")
        for eng in craft.vessel.parts.engines:
            if eng.active:
                eng.active = False
        log.info("Docked to %s — Terrier safed.", TARGET_NAME)

    if mission.step("refuel"):
        mission.wait_for_player(
            f"Hermes 3 hard-docked to {TARGET_NAME}.\n"
            "  1. Transfer ~145 LF / 177 Ox into Athena 2 (leave >= 14 LF / 18 Ox in Hermes 3 for deorbit).\n"
            "  2. Transfer ~64 MP into Athena 2 (fills Athena 2 to 170/170 MP).\n"
            "  3. Wait for solar panels to recharge Athena 2 batteries (4,250/4,250 EC).\n"
            "  4. Right-click Clamp-O-Tron -> Undock, keep focus on Hermes 3, back ~30 m clear on RCS,\n"
            "     and press ENTER to self-deorbit Hermes 3 (then switch to Athena 2 for Hestia 1)."
        )

    if mission.step("deorbit"):
        craft.require_vessel(part_name="probeCoreOcto2.v2", max_crew=0)
        craft.set_control_from_root()
        craft.activate_engines()
        craft.require(
            craft.change_periapsis(DEORBIT_PE_KM, at="x_from_now", lead_time=30.0),
            f"Deorbit Hermes 3 to Pe {DEORBIT_PE_KM:.0f} km",
        )
        log.info("Hermes 3 on clean destructive reentry (Pe %.1f km). Zero debris.", craft.vessel.orbit.periapsis_altitude / 1000.0)
