"""Composable kRPC science execution, Experiment Return Unit collection, and orbital sweeps."""

from __future__ import annotations

from typing import Callable, Iterable
import time

import krpc

from .connection import FlightContext
from .log import get_logger
from .outcomes import ScienceResult
from .recorder import record_event
from . import warp

log = get_logger("science")

ALL = None
ATMOSPHERE = "atmosphereAnalysis"
THERMOMETER = "temperatureScan"
BAROMETER = "barometerScan"
SEISMOMETER = "seismicScan"
GRAVIOLI = "gravityScan"
GOO = "mysteryGoo"
MATERIALS = "mobileMaterialsLab"
TELEMETRY = "telemetryReport"
CREW_REPORT = "crewReport"


def collect_all_science(vessel, *, container_index: int | None = None) -> int:
    """Trigger 'Collect All' on ModuleScienceContainer(s) (optionally selecting a single `container_index`)."""
    containers: list[tuple[object, object]] = []
    for part in vessel.parts.all:
        for mod in part.modules:
            if mod.name == "ModuleScienceContainer":
                containers.append((part, mod))

    if not containers:
        log.debug("No ModuleScienceContainer found on vessel.")
        return 0

    if container_index is not None:
        if container_index < 0 or container_index >= len(containers):
            log.warning(
                "Science container_index=%d out of range (vessel has %d container(s)).",
                container_index,
                len(containers),
            )
            return 0
        selected = [containers[container_index]]
    else:
        selected = containers

    triggered = 0
    for part, mod in selected:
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

    if triggered == 0:
        log.warning("Science container found, but no Collect All action/event matched.")
    return triggered


def KEEP(vessel, exp, result: ScienceResult) -> None:
    """Science on_data handler: leave recorded data on the instrument."""
    return


def TRANSMIT(vessel, exp, result: ScienceResult) -> None:
    """Science on_data handler: transmit recorded data over CommNet."""
    exp.transmit()
    time.sleep(0.3)


def COLLECT(vessel, exp, result: ScienceResult) -> None:
    """Science on_data handler: sweep recorded data into any ModuleScienceContainer."""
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
    """Run selected experiments on the active vessel and handle each result via KEEP/TRANSMIT/COLLECT/callable."""
    vessel = ctx.vessel
    if isinstance(on_data, str):
        key = on_data.lower()
        handler_map = {"keep": KEEP, "transmit": TRANSMIT, "collect": COLLECT}
        if key not in handler_map:
            raise ValueError(f"Unknown on_data action '{on_data}'. Use keep, transmit, collect, or a callable.")
        handler = handler_map[key]
    else:
        handler = on_data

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
            elif exp.deployed:
                continue

            exp.run()
            fired_types.add(exp_key)
            for _ in range(100):
                if exp.has_data:
                    break
                time.sleep(0.05)

            if not exp.has_data:
                log.warning("Skipping %s (%s): produced no data (stowed/shielded?).", exp.title, subj.title)
                results.append(ScienceResult(exp.name, exp.title, subj.title, 0.0, "no_data"))
                continue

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
        except Exception as exc:
            log.debug("Skipping experiment %s (%s: %s).", exp.title, type(exc).__name__, exc)
            continue

    if batch_collect and any(r.status == "recorded" for r in results):
        collected = collect_all_science(vessel)
        if collected == 0:
            log.warning("No science container accepted collected data — keeping recorded data on instrument(s).")
        else:
            for exp in vessel.parts.experiments:
                if not _matches_experiments(exp, targets):
                    continue
                try:
                    if exp.has_data and not exp.inoperable:
                        log.debug(
                            "Keeping uncollected data on %s (duplicate already in container or container full).",
                            exp.title,
                        )
                except Exception:
                    pass
    fresh = [r for r in results if r.status == "recorded"]
    if fresh:
        rec = getattr(ctx, "recorder", None)
        if rec is not None and getattr(rec, "is_open", False):
            sum_sci = sum(float(r.value) for r in fresh)
            record_event(
                ctx,
                phase="science",
                label=f"Science: {len(fresh)} exp (+{sum_sci:.1f} sci)",
                category="behavior",
            )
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
    """Rails-warp in orbit and collect biome-specific orbital science (e.g. GRAVMAX) into Return Unit."""
    ctx.require_flight(require_mechjeb=False)
    targets = tuple(experiments) if experiments is not None else None
    seen = seen_subjects if seen_subjects is not None else set()

    period = ctx.vessel.orbit.period
    if not period or period <= 0.0 or period > 1e7:
        period = 3600.0
    start_ut = ctx.sc.ut
    end_ut = start_ut + max_orbits * period

    collected: list[ScienceResult] = []
    covered_subjects: set[str] = set()
    fresh_subjects: set[str] = set()
    already_complete_subjects: set[str] = set()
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
                    if subj.id not in covered_subjects:
                        covered_subjects.add(subj.id)
                        already_complete_subjects.add(subj.id)
                        log.info(
                            "Orbital sweep [%d/%d covered]: %s already complete (rem=%.1f < %.1f) [biome=%s]",
                            len(covered_subjects),
                            target_count,
                            subj.title,
                            remaining,
                            min_science,
                            vessel.biome,
                        )
                    continue
                ready.append((exp, subj, remaining))
            except (krpc.error.RemoteError, krpc.error.ServerError):
                continue
        return ready

    try:
        while len(covered_subjects) < target_count and ctx.sc.ut < end_ut:
            v = ctx.vessel
            now = time.monotonic()
            if _ready_subjects(v):
                warp.stop(ctx)
                time.sleep(0.35)
                v = ctx.vessel
                ready_now = _ready_subjects(v)
                if ready_now:
                    subj_ids = {subj.id for _, subj, _ in ready_now}
                    ready_id_map = {(exp.name.lower(), subj.title): subj.id for exp, subj, _ in ready_now}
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
                            sid = ready_id_map.get((r.experiment.lower(), r.subject), f"{r.experiment}:{r.subject}")
                            covered_subjects.add(sid)
                            fresh_subjects.add(sid)
                            log.info(
                                "Orbital sweep [%d/%d covered]: %s (~%.1f sci) [biome=%s]",
                                len(covered_subjects),
                                target_count,
                                r.subject,
                                r.value,
                                v.biome,
                            )
                    is_collect_mode = on_data is COLLECT or (isinstance(on_data, str) and on_data.lower() == "collect")
                    has_container = is_collect_mode and any(
                        m.name == "ModuleScienceContainer" for p in v.parts.all for m in p.modules
                    )
                    if has_container:
                        for exp in v.parts.experiments:
                            if _matches_experiments(exp, targets):
                                try:
                                    if exp.has_data and not exp.inoperable:
                                        log.debug(
                                            "Clearing duplicate uncollected data on %s so orbital sweep can continue.",
                                            exp.title,
                                        )
                                        if hasattr(exp, "dump"):
                                            exp.dump()
                                        elif hasattr(exp, "reset"):
                                            exp.reset()
                                except Exception:
                                    pass
                continue

            if len(covered_subjects) >= target_count:
                break

            warp.hold(ctx, rails=warp_factor)
            orbits_done = (ctx.sc.ut - start_ut) / period
            if now - last_debug >= 2.0:
                log.debug(
                    "Sweep [%d/%d covered: %d fresh, %d done]: Alt %.1f km | biome=%s | %.2f/%.1f orbits | %s",
                    len(covered_subjects),
                    target_count,
                    len(fresh_subjects),
                    len(already_complete_subjects),
                    v.flight().mean_altitude / 1000.0,
                    v.biome,
                    orbits_done,
                    max_orbits,
                    ctx.status_line(),
                )
                last_debug = now
            if now - last_info >= 20.0:
                log.info(
                    "Orbital sweep: %d/%d covered (%d fresh, %d already-complete) | biome=%s | %.1f/%.1f orbits",
                    len(covered_subjects),
                    target_count,
                    len(fresh_subjects),
                    len(already_complete_subjects),
                    v.biome,
                    orbits_done,
                    max_orbits,
                )
                last_info = now
            time.sleep(0.25)
    finally:
        warp.stop(ctx)

    log.info(
        "Orbital sweep complete on %s: %d/%d covered (%d fresh / ~%.1f sci, %d already-complete).",
        body_name,
        len(covered_subjects),
        target_count,
        len(fresh_subjects),
        sum(r.value for r in collected),
        len(already_complete_subjects),
    )
    return collected
