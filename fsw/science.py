"""Composable kRPC science execution, Experiment Return Unit collection, and orbital sweeps."""

from __future__ import annotations

from dataclasses import dataclass
import re
import time
from typing import Callable, Iterable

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
MAGNETOMETER = "magnetometer"

DEFAULT_BOX_PARTS: tuple[str, ...] = ("ScienceBox", "restock-sciencebox-stack-1")

_DIGITS_RE = re.compile(r"\d+")
_DEFAULT_DATA_POLL_STEPS = 100
_DEPLOYABLE_DATA_POLL_STEPS = 200
_DATA_POLL_INTERVAL_S = 0.05


@dataclass(frozen=True)
class ScienceContainer:
    """Classified ModuleScienceContainer discovered on a live vessel."""

    part: object
    module: object
    name: str
    title: str
    role: str
    stored_count: int


def _norm_part_id(name: str) -> str:
    return str(name or "").strip().replace("_", ".")


def _read_container_stored_count(mod) -> int:
    """Read stored experiment count from a kRPC ModuleScienceContainer (field_list -> event_list fallback)."""
    for fld in getattr(mod, "field_list", ()) or ():
        gui = str(getattr(fld, "gui_name", "") or "").lower()
        fname = str(getattr(fld, "name", "") or "").lower()
        if any(k in gui or k in fname for k in ("store", "data", "status")):
            m = _DIGITS_RE.search(str(getattr(fld, "value", "") or ""))
            if m:
                return int(m.group(0))
    for ev in getattr(mod, "event_list", ()) or ():
        gui = str(getattr(ev, "gui_name", "") or "").lower()
        ename = str(getattr(ev, "name", "") or "").lower()
        if "review" in gui or "review" in ename or "store" in gui:
            m = _DIGITS_RE.search(str(getattr(ev, "gui_name", "") or ""))
            if m:
                return int(m.group(0))
    return 0


def _classify_container_role(part, box_names: frozenset[str]) -> str:
    """Classify a part carrying ModuleScienceContainer strictly into 'box', 'lab', 'pod', 'probe', or 'other'."""
    pname = str(getattr(part, "name", "") or "")
    if pname in box_names or _norm_part_id(pname) in box_names:
        return "box"

    mods = list(getattr(part, "modules", ()) or ())
    mod_names = {str(getattr(m, "name", "") or "") for m in mods}
    if "ModuleScienceLab" in mod_names:
        return "lab"

    raw_cap = getattr(part, "crew_capacity", 0)
    crew_cap = int(raw_cap) if isinstance(raw_cap, (int, float)) and not isinstance(raw_cap, bool) else 0
    raw_crew = getattr(part, "crew", None)
    crew_n = len(raw_crew) if isinstance(raw_crew, (list, tuple, set)) else 0
    if crew_cap > 0 or crew_n > 0:
        return "pod"

    if "ModuleCommand" in mod_names:
        return "probe"
    return "other"


def _is_vessel_docked(vessel) -> bool:
    """Return True if any docking port on `vessel` is currently docked."""
    parts = getattr(vessel, "parts", None)
    if parts is None:
        return False
    for dp in getattr(parts, "docking_ports", ()) or ():
        state_name = getattr(getattr(dp, "state", None), "name", None)
        if isinstance(state_name, str) and state_name.lower() == "docked":
            return True
    return False


def _has_deployable_part_module(part) -> bool:
    """Return True if `part` carries a KSP `ModuleDeployablePart` (e.g. Magnetometer boom)."""
    if part is None:
        return False
    for mod in getattr(part, "modules", ()) or ():
        if getattr(mod, "name", None) == "ModuleDeployablePart":
            return True
    return False


def list_science_containers(
    vessel,
    *,
    box_parts: Iterable[str] = DEFAULT_BOX_PARTS,
) -> list[ScienceContainer]:
    """List every ModuleScienceContainer on `vessel` classified by role ('box', 'lab', 'pod', 'probe', 'other')."""
    box_names = frozenset(_norm_part_id(p) for p in box_parts if p) | frozenset(p for p in box_parts if p)
    containers: list[ScienceContainer] = []
    parts = getattr(vessel, "parts", None)
    if parts is None:
        return containers
    for part in getattr(parts, "all", ()) or ():
        for mod in getattr(part, "modules", ()) or ():
            if getattr(mod, "name", None) != "ModuleScienceContainer":
                continue
            pname = str(getattr(part, "name", "") or "")
            ptitle = str(getattr(part, "title", None) or pname or "Container")
            role = _classify_container_role(part, box_names)
            stored = _read_container_stored_count(mod)
            containers.append(
                ScienceContainer(
                    part=part,
                    module=mod,
                    name=pname,
                    title=ptitle,
                    role=role,
                    stored_count=stored,
                )
            )
    return containers


def _trigger_container_collect(container: ScienceContainer) -> bool:
    """Trigger CollectAllAction (fallback CollectAllEvent) on a single dedicated ScienceBox."""
    part = container.part
    mod = container.module
    triggered = False

    for act in getattr(mod, "action_list", ()) or ():
        aname = str(getattr(act, "name", "") or "").lower()
        agui = str(getattr(act, "gui_name", "") or "").lower()
        if "collect" in agui or "collect" in aname:
            try:
                act.activated = True
                triggered = True
                log.info("Triggered '%s' on %s.", getattr(act, "gui_name", act.name), container.title)
                time.sleep(0.3)
                break
            except Exception as exc:
                log.warning("Action '%s' failed on %s: %s", getattr(act, "name", "CollectAll"), container.title, exc)

    if not triggered:
        for ev in getattr(mod, "event_list", ()) or ():
            ename = str(getattr(ev, "name", "") or "").lower()
            egui = str(getattr(ev, "gui_name", "") or "").lower()
            if "collect" in egui or "collect" in ename:
                try:
                    ev.trigger()
                    triggered = True
                    log.info("Triggered event '%s' on %s.", getattr(ev, "gui_name", ev.name), container.title)
                    time.sleep(0.3)
                    break
                except Exception as exc:
                    log.warning("Event '%s' failed on %s: %s", getattr(ev, "name", "CollectAll"), container.title, exc)

    for fld in getattr(mod, "field_list", ()) or ():
        fgui = str(getattr(fld, "gui_name", "") or "")
        fname = str(getattr(fld, "name", "") or "")
        if fgui and any(k in fgui.lower() or k in fname.lower() for k in ("data", "stored", "status")):
            log.info("%s -> %s: %s", getattr(part, "title", container.title), fgui, getattr(fld, "value", ""))

    return triggered


def collect_all_science(
    vessel,
    *,
    container_index: int | None = None,
    allow_docked: bool = False,
    allow_pod_drain: bool = False,
    box_parts: Iterable[str] = DEFAULT_BOX_PARTS,
) -> int:
    """Trigger 'Collect All' strictly on active ScienceBox container(s), guarding against docked and passive-pod drains."""
    if not allow_docked and _is_vessel_docked(vessel):
        log.warning(
            "Refusing science Collect All while vessel is docked — undock first or pass allow_docked=True."
        )
        return 0

    containers = list_science_containers(vessel, box_parts=box_parts)
    if not containers:
        log.debug("No ModuleScienceContainer found on vessel.")
        return 0

    passive_with_data = [c for c in containers if c.role != "box" and c.stored_count > 0]
    if not allow_pod_drain and passive_with_data:
        summary = ", ".join(f"{c.title} [{c.role}] ({c.stored_count})" for c in passive_with_data)
        log.warning(
            "Refusing science Collect All: passive container(s) hold data (%s) and CollectAllAction would drain them "
            "(pass allow_pod_drain=True to override).",
            summary,
        )
        return 0

    boxes = [c for c in containers if c.role == "box"]
    if not boxes:
        log.debug("No dedicated ScienceBox found on vessel (found %d passive container(s)).", len(containers))
        return 0

    if container_index is not None:
        if container_index < 0 or container_index >= len(boxes):
            log.warning(
                "Science container_index=%d out of range (vessel has %d ScienceBox(es)).",
                container_index,
                len(boxes),
            )
            return 0
        selected = [boxes[container_index]]
    else:
        selected = boxes

    triggered = 0
    for box in selected:
        if _trigger_container_collect(box):
            triggered += 1

    if triggered == 0:
        log.warning("ScienceBox found, but no Collect All action/event matched.")
    return triggered


def KEEP(vessel, exp, result: ScienceResult) -> None:
    """Science on_data handler: leave recorded data on the instrument."""
    return


def TRANSMIT(vessel, exp, result: ScienceResult) -> None:
    """Science on_data handler: transmit recorded data over CommNet."""
    exp.transmit()
    time.sleep(0.3)


def COLLECT(vessel, exp, result: ScienceResult) -> None:
    """Science on_data handler: sweep recorded data into dedicated ScienceBox container(s)."""
    collect_all_science(vessel)


def _matches_experiments(exp, targets: Iterable[str] | None) -> bool:
    if targets is None:
        return True
    name_l = exp.name.lower()
    title_l = exp.title.lower()
    return any(t.lower() in name_l or t.lower() in title_l for t in targets)


def _run_science_pass(
    ctx: FlightContext,
    *,
    targets: tuple[str, ...] | None,
    handler: Callable[[object, object, ScienceResult], None],
    batch_collect: bool,
    is_transmit: bool,
    min_science: float,
    min_ec: float,
    force: bool,
    one_per_type: bool,
) -> list[ScienceResult]:
    vessel = ctx.vessel
    results: list[ScienceResult] = []
    fired_types: set[str] = set()

    for exp in vessel.parts.experiments:
        if not _matches_experiments(exp, targets):
            continue
        exp_key = exp.name.lower()
        if one_per_type and exp_key in fired_types:
            continue
        try:
            if exp.inoperable or exp.has_data or not exp.available:
                continue

            part = getattr(exp, "part", None)
            if getattr(part, "shielded", False) is True:
                subj_sh = getattr(exp, "science_subject", None)
                subj_title = str(getattr(subj_sh, "title", "") or "") if subj_sh is not None else ""
                log.warning(
                    "Skipping %s: part '%s' is shielded (open bay/fairing first).",
                    exp.title,
                    getattr(part, "name", "?"),
                )
                results.append(ScienceResult(exp.name, exp.title, subj_title, 0.0, "shielded"))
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
                    log.warning(
                        "Skipping transmit for %s (%s): low EC (%.0f < %.0f).", exp.title, subj.title, ec, min_ec
                    )
                    results.append(ScienceResult(exp.name, exp.title, subj.title, 0.0, "low_ec"))
                    continue
            elif exp.deployed:
                continue

            exp.run()
            fired_types.add(exp_key)
            poll_steps = _DEPLOYABLE_DATA_POLL_STEPS if _has_deployable_part_module(part) else _DEFAULT_DATA_POLL_STEPS
            for _ in range(poll_steps):
                if exp.has_data:
                    break
                time.sleep(_DATA_POLL_INTERVAL_S)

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

    return results


def _has_uncollected_targeted_data(vessel, targets: tuple[str, ...] | None) -> bool:
    for exp in getattr(getattr(vessel, "parts", None), "experiments", ()) or ():
        if not _matches_experiments(exp, targets):
            continue
        try:
            if exp.has_data:
                return True
        except Exception:
            continue
    return False


def run_science(
    ctx: FlightContext,
    experiments: Iterable[str] | None = ALL,
    on_data: str | Callable[[object, object, ScienceResult], None] = KEEP,
    min_science: float = 0.0,
    min_ec: float = 15.0,
    force: bool = True,
    one_per_type: bool = True,
    *,
    copies: int = 1,
    allow_docked: bool = False,
    allow_pod_drain: bool = False,
    box_parts: Iterable[str] = DEFAULT_BOX_PARTS,
) -> list[ScienceResult]:
    """Run selected experiments on the active vessel and handle each result via KEEP/TRANSMIT/COLLECT/callable."""
    if copies not in (1, 2):
        raise ValueError(f"copies must be 1 or 2, got {copies!r}.")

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
    targets = tuple(experiments) if experiments is not None else None

    effective_copies = copies
    active_boxes: list[ScienceContainer] = []
    if batch_collect:
        active_boxes = [c for c in list_science_containers(vessel, box_parts=box_parts) if c.role == "box"]
        if effective_copies == 2 and len(active_boxes) < 2:
            log.warning(
                "copies=2 requested but only %d active ScienceBox(es) found — falling back to 1 copy.",
                len(active_boxes),
            )
            effective_copies = 1
    elif effective_copies == 2:
        log.warning("copies=2 requires on_data=COLLECT — falling back to 1 copy.")
        effective_copies = 1

    # Pass 1
    results = _run_science_pass(
        ctx,
        targets=targets,
        handler=handler,
        batch_collect=batch_collect,
        is_transmit=is_transmit,
        min_science=min_science,
        min_ec=min_ec,
        force=force,
        one_per_type=one_per_type,
    )

    if batch_collect and any(r.status == "recorded" for r in results):
        idx_pass1 = 0 if active_boxes else None
        collected_1 = collect_all_science(
            vessel,
            container_index=idx_pass1,
            allow_docked=allow_docked,
            allow_pod_drain=allow_pod_drain,
            box_parts=box_parts,
        )
        if collected_1 == 0:
            log.warning("No science container accepted collected data — keeping recorded data on instrument(s).")
        elif effective_copies == 2:
            # Pass 2 -> box[1]: run sensors cleared by box[0], AND if any targeted sensor still
            # holds data (already in box[0] but missing from box[1], or newly recorded in Pass 2),
            # trigger box[1]; if KSP's ESU #2 CollectAll pulled from ESU #1 leaving sensor data, re-trigger box[0].
            pass2_results = _run_science_pass(
                ctx,
                targets=targets,
                handler=handler,
                batch_collect=True,
                is_transmit=False,
                min_science=min_science,
                min_ec=min_ec,
                force=force,
                one_per_type=one_per_type,
            )
            results.extend(pass2_results)
            if any(r.status == "recorded" for r in pass2_results) or _has_uncollected_targeted_data(vessel, targets):
                collected_2 = collect_all_science(
                    vessel,
                    container_index=1,
                    allow_docked=allow_docked,
                    allow_pod_drain=allow_pod_drain,
                    box_parts=box_parts,
                )
                if collected_2 > 0 and _has_uncollected_targeted_data(vessel, targets):
                    log.debug(
                        "Targeted sensor(s) still hold data after box[1] Collect All — re-triggering box[0] for 2-box swap."
                    )
                    collect_all_science(
                        vessel,
                        container_index=0,
                        allow_docked=allow_docked,
                        allow_pod_drain=allow_pod_drain,
                        box_parts=box_parts,
                    )

        if collected_1 > 0:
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
    *,
    copies: int = 1,
    allow_docked: bool = False,
    allow_pod_drain: bool = False,
    box_parts: Iterable[str] = DEFAULT_BOX_PARTS,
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
        "Starting orbital science sweep on %s (alt %.1f km, target=%d, max=%.1f orbits / %.0f min, copies=%d).",
        body_name,
        alt_km,
        target_count,
        max_orbits,
        (max_orbits * period) / 60.0,
        copies,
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
                        copies=copies,
                        allow_docked=allow_docked,
                        allow_pod_drain=allow_pod_drain,
                        box_parts=box_parts,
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
                    if is_collect_mode:
                        containers = list_science_containers(v, box_parts=box_parts)
                        has_box = any(c.role == "box" for c in containers)
                        blocked_dock = (not allow_docked) and _is_vessel_docked(v)
                        blocked_pod = (not allow_pod_drain) and any(
                            c.role != "box" and c.stored_count > 0 for c in containers
                        )
                        if has_box and not blocked_dock and not blocked_pod:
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
