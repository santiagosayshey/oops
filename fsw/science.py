"""Generic composable science automation and Experiment Return Unit collection."""

from __future__ import annotations

from collections import Counter
from typing import Callable, Iterable
import time

import krpc

from .connection import FlightContext, format_alt
from .log import get_logger
from .outcomes import ScienceResult
from . import warp

log = get_logger("science")

# Common experiment identifiers / substrings
ALL = None
THERMOMETER = "temperatureScan"
BAROMETER = "barometerScan"
SEISMOMETER = "seismicScan"
GRAVIOLI = "gravityScan"
GOO = "mysteryGoo"
MATERIALS = "mobileMaterialsLab"
TELEMETRY = "telemetryReport"
CREW_REPORT = "crewReport"

DEFAULT_TRANSMIT_PATTERNS = ("temp", "telemetry", "baro", "pressure")


def should_transmit(exp_name: str, exp_title: str, patterns: tuple[str, ...]) -> bool:
    haystack = f"{exp_name} {exp_title}".lower()
    return any(p.lower() in haystack for p in patterns)


def collect_all_science(vessel) -> int:
    """Trigger 'Collect All' on any ModuleScienceContainer (Return/Storage Unit)."""
    containers = 0
    triggered = 0
    for part in vessel.parts.all:
        for mod in part.modules:
            if mod.name != "ModuleScienceContainer":
                continue
            containers += 1
            did_one = False
            for act in mod.action_list:
                if "collect" in act.gui_name.lower() or "collect" in act.name.lower():
                    try:
                        act.activated = True
                        did_one = True
                        triggered += 1
                        log.info("Triggered '%s' on %s.", act.gui_name, part.title)
                        time.sleep(0.3)
                        break
                    except Exception as exc:
                        log.warning("Action '%s' failed on %s: %s", act.name, part.title, exc)

            if not did_one:
                for ev in mod.event_list:
                    if "collect" in ev.gui_name.lower() or "collect" in ev.name.lower():
                        try:
                            ev.trigger()
                            did_one = True
                            triggered += 1
                            log.info("Triggered event '%s' on %s.", ev.gui_name, part.title)
                            time.sleep(0.3)
                            break
                        except Exception as exc:
                            log.warning("Event '%s' failed on %s: %s", ev.name, part.title, exc)

            for fld in mod.field_list:
                if fld.gui_name and any(
                    k in fld.gui_name.lower() or k in fld.name.lower() for k in ("data", "stored", "status")
                ):
                    log.info("%s -> %s: %s", part.title, fld.gui_name, fld.value)

    if containers == 0:
        log.debug("No ModuleScienceContainer found on vessel.")
    elif triggered == 0:
        log.warning("Science container found, but no Collect All action/event matched.")
    return triggered


# Built-in on_data handlers for run_science()
def KEEP(vessel, exp, result: ScienceResult) -> None:
    """Leave recorded data inside the instrument."""
    return


def TRANSMIT(vessel, exp, result: ScienceResult) -> None:
    """Transmit recorded data immediately (requires active comm link and EC)."""
    exp.transmit()
    time.sleep(0.3)


def COLLECT(vessel, exp, result: ScienceResult) -> None:
    """Move recorded data into the vessel's Experiment Return Unit / Science Container."""
    collect_all_science(vessel)


def _matches_experiments(exp, targets: Iterable[str] | None) -> bool:
    if targets is None:
        return True
    name_l = exp.name.lower()
    title_l = exp.title.lower()
    return any(t.lower() in name_l or t.lower() in title_l for t in targets)


def run_science(
    ctx: FlightContext,
    experiments: Iterable[str] | None = ALL,
    on_data: str | Callable[[object, object, ScienceResult], None] = KEEP,
    min_science: float = 0.0,
    min_ec: float = 15.0,
    force: bool = True,
    one_per_type: bool = True,
) -> list[ScienceResult]:
    """Run selected experiments on the active vessel and invoke on_data for each recorded result.

    on_data can be:
      - KEEP / "keep": leave data inside each instrument
      - TRANSMIT / "transmit": transmit each experiment (checks comms + EC)
      - COLLECT / "collect": record all selected experiments, then collect into Return Unit
      - any callable(vessel, exp, ScienceResult) -> None
    """
    vessel = ctx.vessel
    if isinstance(on_data, str):
        key = on_data.lower()
        handler_map = {"keep": KEEP, "transmit": TRANSMIT, "collect": COLLECT}
        if key not in handler_map:
            raise ValueError(f"Unknown on_data action '{on_data}'. Use keep, transmit, collect, or a callable.")
        handler = handler_map[key]
    else:
        handler = on_data

    # For COLLECT, batch Collect All once at the end instead of per experiment.
    batch_collect = handler is COLLECT
    is_transmit = handler is TRANSMIT

    results: list[ScienceResult] = []
    fired_types: set[str] = set()
    targets = tuple(experiments) if experiments is not None else None

    for exp in vessel.parts.experiments:
        if not _matches_experiments(exp, targets):
            continue
        exp_key = exp.name.lower()
        if one_per_type and exp_key in fired_types:
            continue
        try:
            if exp.inoperable or exp.has_data or not exp.available:
                continue
            subj = exp.science_subject
            if subj is None:
                continue
            remaining = max(0.0, subj.science_cap - subj.science)
            if not force and (subj.is_complete or remaining < min_science):
                results.append(ScienceResult(exp.name, exp.title, subj.title, 0.0, "skipped"))
                continue

            if is_transmit:
                ec, _ = ctx.ec()
                if not vessel.comms.can_transmit_science:
                    log.warning("Skipping transmit for %s (%s): no comm link.", exp.title, subj.title)
                    results.append(ScienceResult(exp.name, exp.title, subj.title, 0.0, "no_signal"))
                    continue
                if ec < min_ec:
                    log.warning("Skipping transmit for %s (%s): low EC (%.0f < %.0f).", exp.title, subj.title, ec, min_ec)
                    results.append(ScienceResult(exp.name, exp.title, subj.title, 0.0, "low_ec"))
                    continue
            else:
                if exp.deployed:
                    continue

            exp.run()
            fired_types.add(exp_key)
            for _ in range(100):
                if exp.has_data:
                    break
                time.sleep(0.05)

            data = exp.data
            if is_transmit:
                val = sum(d.transmit_value for d in data) if data else remaining
                res = ScienceResult(exp.name, exp.title, subj.title, val, "transmitted")
                TRANSMIT(vessel, exp, res)
                log.info("Transmitted %s: %s (~%.1f sci).", exp.title, subj.title, val)
            else:
                val = sum(d.science_value for d in data) if data else remaining
                res = ScienceResult(exp.name, exp.title, subj.title, val, "recorded")
                if not batch_collect:
                    handler(vessel, exp, res)
                log.info("Recorded %s: %s (~%.1f sci).", exp.title, subj.title, val)

            results.append(res)
        except (krpc.error.RemoteError, krpc.error.ServerError) as exc:
            log.warning("Science skipped during vessel change: %s", exc)
            break

    if batch_collect and any(r.status == "recorded" for r in results):
        collect_all_science(vessel)

    return results


def sweep_orbital_science(
    ctx: FlightContext,
    experiments: Iterable[str] | None = (GRAVIOLI,),
    on_data: str | Callable[[object, object, ScienceResult], None] = COLLECT,
    min_science: float = 1.0,
    target_count: int = 7,
    max_orbits: float = 3.0,
    warp_factor: int = 3,
    seen_subjects: set[str] | None = None,
) -> list[ScienceResult]:
    """Rails-warp in orbit and auto-collect biome-specific orbital science (e.g. GRAVMAX) into Return Unit."""
    ctx.require_flight()
    targets = tuple(experiments) if experiments is not None else None
    seen = seen_subjects if seen_subjects is not None else set()

    period = ctx.vessel.orbit.period
    if not period or period <= 0.0 or period > 1e7:
        period = 3600.0
    start_ut = ctx.sc.ut
    end_ut = start_ut + max_orbits * period

    collected: list[ScienceResult] = []
    last_debug = 0.0
    last_info = 0.0
    body_name = ctx.vessel.orbit.body.name
    alt_km = ctx.vessel.flight().mean_altitude / 1000.0
    log.info(
        "Starting orbital science sweep on %s (alt %.1f km, target=%d, max=%.1f orbits / %.0f min).",
        body_name,
        alt_km,
        target_count,
        max_orbits,
        (max_orbits * period) / 60.0,
    )

    def _ready_subjects(vessel) -> list[tuple[object, object, float]]:
        ready = []
        for exp in vessel.parts.experiments:
            if not _matches_experiments(exp, targets):
                continue
            try:
                if exp.inoperable or exp.has_data or not exp.available:
                    continue
                subj = exp.science_subject
                if subj is None or subj.id in seen:
                    continue
                remaining = max(0.0, subj.science_cap - subj.science)
                if subj.is_complete or remaining < min_science:
                    seen.add(subj.id)
                    continue
                ready.append((exp, subj, remaining))
            except (krpc.error.RemoteError, krpc.error.ServerError):
                continue
        return ready

    try:
        while len(collected) < target_count and ctx.sc.ut < end_ut:
            v = ctx.vessel
            now = time.monotonic()
            ready = _ready_subjects(v)

            if ready:
                warp.stop(ctx)
                time.sleep(0.35)
                # Re-verify after coming out of warp in case we crossed a biome edge.
                v = ctx.vessel
                ready_now = _ready_subjects(v)
                if ready_now:
                    subj_ids = {subj.id for _, subj, _ in ready_now}
                    res_list = run_science(
                        ctx,
                        experiments=targets,
                        on_data=on_data,
                        min_science=min_science,
                        force=False,
                        one_per_type=True,
                    )
                    seen.update(subj_ids)
                    for r in res_list:
                        if r.status in ("recorded", "transmitted"):
                            collected.append(r)
                            log.info(
                                "Orbital sweep [%d/%d]: %s (~%.1f sci) [biome=%s]",
                                len(collected),
                                target_count,
                                r.subject,
                                r.value,
                                v.biome,
                            )
                    # If Return Unit already held a duplicate of this subject, free reusable sensor for next biome.
                    for exp in v.parts.experiments:
                        if _matches_experiments(exp, targets):
                            try:
                                if exp.has_data and not exp.inoperable:
                                    if hasattr(exp, "dump"):
                                        exp.dump()
                                    elif hasattr(exp, "reset"):
                                        exp.reset()
                            except Exception:
                                pass
                continue

            warp.hold(ctx, rails=warp_factor)
            orbits_done = (ctx.sc.ut - start_ut) / period
            if now - last_debug >= 2.0:
                log.debug(
                    "Sweep [%d/%d]: Alt %.1f km | biome=%s | %.2f/%.1f orbits | %s",
                    len(collected),
                    target_count,
                    v.flight().mean_altitude / 1000.0,
                    v.biome,
                    orbits_done,
                    max_orbits,
                    ctx.status_line(),
                )
                last_debug = now
            if now - last_info >= 20.0:
                log.info(
                    "Orbital sweep: %d/%d collected | biome=%s | %.1f/%.1f orbits",
                    len(collected),
                    target_count,
                    v.biome,
                    orbits_done,
                    max_orbits,
                )
                last_info = now
            time.sleep(0.25)
    finally:
        warp.stop(ctx)

    total_sci = sum(r.value for r in collected)
    log.info(
        "Orbital science sweep complete on %s: %d results (~%.1f sci).",
        body_name,
        len(collected),
        total_sci,
    )
    return collected


class ScienceManager:
    """Stateful background science runner usable standalone (auto_science.py) or ticked in loops."""

    def __init__(
        self,
        mode: str = "auto",
        transmit_patterns: tuple[str, ...] = DEFAULT_TRANSMIT_PATTERNS,
        min_alt_km: float = 0.0,
        min_science: float = 0.1,
        min_ec: float = 15.0,
        force: bool = False,
    ) -> None:
        if mode not in ("auto", "keep", "transmit"):
            raise ValueError(f"Invalid science mode: {mode}")
        self.mode = mode
        self.transmit_patterns = transmit_patterns
        self.min_alt_km = min_alt_km
        self.min_science = min_science
        self.min_ec = min_ec
        self.force = force

        self.done_subjects: set[str] = set()
        self.low_ec_warned: set[str] = set()
        self._last_vessel_name: str | None = None
        self._last_zone: tuple[str, str, str] | None = None

    def print_manifest(self, vessel) -> None:
        counts: Counter[tuple[str, str, str]] = Counter()
        for exp in vessel.parts.experiments:
            tx = self._will_transmit(exp.name, exp.title)
            counts[(exp.title, exp.name, "TRANSMIT" if tx else "KEEP")] += 1
        if not counts:
            log.info("Detected science experiments: none")
            return
        summary = ", ".join(f"{n}x {title} ({action})" for (title, _name, action), n in sorted(counts.items()))
        log.info("Detected science experiments: %s", summary)

    def _will_transmit(self, name: str, title: str) -> bool:
        if self.mode == "keep":
            return False
        if self.mode == "transmit":
            return True
        return should_transmit(name, title, self.transmit_patterns)

    def tick(self, ctx: FlightContext, quiet_zones: bool = False) -> None:
        """Run one non-blocking science check pass on the active vessel."""
        if ctx.scene != "flight":
            self._last_vessel_name = None
            self._last_zone = None
            return

        vessel = ctx.vessel
        if vessel.name != self._last_vessel_name:
            self._last_vessel_name = vessel.name
            self.done_subjects.clear()
            self.low_ec_warned.clear()
            self._last_zone = None
            if not quiet_zones:
                log.info("ScienceManager tracking %s (mode=%s, min_alt=%.1f km).", vessel.name, self.mode, self.min_alt_km)
                self.print_manifest(vessel)

        alt = vessel.flight().mean_altitude
        situation = vessel.situation.name
        biome = vessel.biome
        ec, ec_max = ctx.ec()

        band = ("high" if alt >= 18000 else "low") if situation == "flying" else ""
        zone_key = (situation, band, biome)
        if not quiet_zones and zone_key != self._last_zone:
            self._last_zone = zone_key
            label = f"{situation}_{band}" if band else situation
            log.info("Science zone: %s | %s | %s | EC %.0f/%.0f", format_alt(alt), label, biome, ec, ec_max)

        if alt < self.min_alt_km * 1000.0:
            return

        for exp in vessel.parts.experiments:
            try:
                if exp.inoperable or exp.has_data or not exp.available:
                    continue
                subj = exp.science_subject
                if subj is None or subj.id in self.done_subjects:
                    continue

                remaining = max(0.0, subj.science_cap - subj.science)
                if not self.force and (subj.is_complete or remaining < self.min_science):
                    self.done_subjects.add(subj.id)
                    continue

                tx = self._will_transmit(exp.name, exp.title)
                if tx:
                    if not vessel.comms.can_transmit_science:
                        if subj.id not in self.low_ec_warned:
                            log.debug("Holding transmit for %s (%s): no comm link.", exp.title, subj.title)
                            self.low_ec_warned.add(subj.id)
                        continue
                    if ec < self.min_ec:
                        if subj.id not in self.low_ec_warned:
                            log.debug("Holding transmit for %s (%s): low EC %.0f.", exp.title, subj.title, ec)
                            self.low_ec_warned.add(subj.id)
                        continue

                    exp.run()
                    for _ in range(40):
                        if exp.has_data:
                            break
                        time.sleep(0.05)

                    data = exp.data
                    tx_val = sum(d.transmit_value for d in data) if data else remaining
                    exp.transmit()
                    self.done_subjects.add(subj.id)
                    self.low_ec_warned.discard(subj.id)
                    log.info("Transmitted %s: %s (~%.1f sci).", exp.title, subj.title, tx_val)
                    time.sleep(0.3)
                    ec, _ = ctx.ec()
                else:
                    if exp.deployed:
                        continue
                    exp.run()
                    for _ in range(40):
                        if exp.has_data:
                            break
                        time.sleep(0.05)

                    data = exp.data
                    sci_val = sum(d.science_value for d in data) if data else remaining
                    self.done_subjects.add(subj.id)
                    log.info("Recorded %s: %s (~%.1f sci).", exp.title, subj.title, sci_val)
            except (krpc.error.RemoteError, krpc.error.ServerError) as exc:
                log.debug("Science tick skipped during vessel change: %s", exc)
                break
