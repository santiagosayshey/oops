"""Phoebe 4 FT-1 — Zero-ignition pad science, dual-copy ScienceBox, and pod-drain guard verification."""

from __future__ import annotations

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from fsw import (
    ATMOSPHERE, BAROMETER, COLLECT, GRAVIOLI, SEISMOMETER, TELEMETRY,
    THERMOMETER, Mission, get_logger, list_science_containers, phases,
)
from fsw.specs import MissionContract, PHOEBE_4

CONTRACT = MissionContract(
    craft="VAB/Phoebe 4",
    stages=(PHOEBE_4,),
    crew=(0, 3),
    body="Mun",  # Operational body for offline TWR audit; zero-ignition test runs on Kerbin pad.
)

PAD_EXPERIMENTS = (THERMOMETER, BAROMETER, GRAVIOLI, SEISMOMETER, ATMOSPHERE, TELEMETRY)
log = get_logger("phoebe_4")

with Mission("Phoebe 4 FT-1", contract=CONTRACT, warp=False, require_mechjeb=False) as mission:
    craft = mission.craft()
    phases.verify_contract(craft)

    if mission.step("pad_dual_copy_science"):
        results = phases.do_science(
            craft,
            actor=PHOEBE_4,
            experiments=PAD_EXPERIMENTS,
            on_data=COLLECT,
            copies=2,
        )
        log.info("Dual-copy pad science returned %d result(s).", len(results))
        containers = list_science_containers(craft.vessel)
        for c in containers:
            log.info("Container [%s] %s (%s): %d stored", c.role, c.title, c.name, c.stored_count)
        boxes = [c.stored_count for c in containers if c.role == "box"]
        probes = [c.stored_count for c in containers if c.role == "probe"]
        log.info(
            "Dual-copy check: boxes=%s (equal=%s) | probes=%s (zero=%s)",
            boxes,
            len(boxes) >= 2 and len(set(boxes)) == 1 and boxes[0] > 0,
            probes,
            all(n == 0 for n in probes),
        )

    if mission.step("pad_pod_drain_guard"):
        if craft.vessel.crew_count > 0:
            mission.wait_for_player(
                "Optional: EVA to take a pad sample and board the pod to test the pod-drain guard.\n"
                "Press Continue to check containers."
            )
            passive = [c for c in list_science_containers(craft.vessel) if c.role != "box" and c.stored_count > 0]
            if passive:
                before_total = sum(c.stored_count for c in passive)
                collected = craft.collect_science()
                after = list_science_containers(craft.vessel)
                after_total = sum(c.stored_count for c in after if c.role != "box")
                passed = collected == 0 and after_total >= before_total
                log.info(
                    "Pod-drain guard check: collect_science()=%d, passive stored %d -> %d (%s).",
                    collected,
                    before_total,
                    after_total,
                    "PASS" if passed else "FAIL",
                )
                for c in after:
                    log.info("Container [%s] %s (%s): %d stored", c.role, c.title, c.name, c.stored_count)
            else:
                log.info("Skipping pod-drain guard check: no passive pod data stored.")
        else:
            log.info("Skipping pod-drain guard check: vessel is uncrewed (crew_count=0).")

    if mission.step("pad_stow_and_summary"):
        craft.stow_payload()
        for c in list_science_containers(craft.vessel):
            log.info("Final container [%s] %s (%s): %d stored", c.role, c.title, c.name, c.stored_count)
        craft.log_status("Phoebe 4 FT-1 pad science test complete")
        log.info("Pad science verification complete — ready for pad recovery.")
