"""Composable kRPC science execution, Experiment Return Unit collection, and orbital sweeps."""

from __future__ import annotations

from dataclasses import dataclass
import math
import re
import time
from typing import Callable, Iterable

import krpc

from .connection import FlightContext
from .geo import wrap_deg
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


_Vec3 = tuple[float, float, float]


def _finite_float(val: object) -> float | None:
    if isinstance(val, (int, float)) and not isinstance(val, bool) and math.isfinite(val):
        return float(val)
    return None


def _vec3(raw: object) -> _Vec3 | None:
    if not isinstance(raw, (tuple, list)) or len(raw) != 3:
        return None
    x = _finite_float(raw[0])
    y = _finite_float(raw[1])
    z = _finite_float(raw[2])
    if x is None or y is None or z is None:
        return None
    return (x, y, z)


def _dot3(a: _Vec3, b: _Vec3) -> float:
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def _cross3(a: _Vec3, b: _Vec3) -> _Vec3:
    return (
        a[1] * b[2] - a[2] * b[1],
        a[2] * b[0] - a[0] * b[2],
        a[0] * b[1] - a[1] * b[0],
    )


def _norm3(a: _Vec3) -> float:
    return math.sqrt(a[0] * a[0] + a[1] * a[1] + a[2] * a[2])


@dataclass(frozen=True)
class _GroundTrackPredictor:
    """Pure-Python Keplerian + body-rotation ground-track predictor in KSP frames."""

    epoch_ut: float
    a: float
    e: float
    n: float
    period: float
    m0: float
    p_hat: _Vec3
    q_hat: _Vec3
    lon_x_deg: float
    lon_sign: float
    lat_sign: float
    rot_deg_s: float

    @classmethod
    def from_state(
        cls,
        *,
        epoch_ut: float,
        r0: _Vec3,
        v0: _Vec3,
        mu: float,
        rot_speed: float,
        lon_x_deg: float = 0.0,
        lon_sign: float = 1.0,
        lat_sign: float = 1.0,
    ) -> _GroundTrackPredictor | None:
        """Construct a perifocal Keplerian predictor from an inertial `(r0, v0)` state snapshot."""
        r0_mag = _norm3(r0)
        v0_mag = _norm3(v0)
        if r0_mag <= 1e-3 or v0_mag <= 1e-3 or mu <= 0.0:
            return None

        eps = 0.5 * v0_mag * v0_mag - mu / r0_mag
        if eps >= 0.0:
            return None

        a = -mu / (2.0 * eps)
        if a <= 0.0:
            return None

        h_vec = _cross3(r0, v0)
        h_mag = _norm3(h_vec)
        if h_mag <= 1e-6 * r0_mag * v0_mag:
            return None

        rdotv = _dot3(r0, v0)
        c_r = (v0_mag * v0_mag - mu / r0_mag) / mu
        c_v = rdotv / mu
        e_vec: _Vec3 = (
            c_r * r0[0] - c_v * v0[0],
            c_r * r0[1] - c_v * v0[1],
            c_r * r0[2] - c_v * v0[2],
        )
        e = _norm3(e_vec)
        if e >= 0.999:
            return None

        n = math.sqrt(mu / (a * a * a))
        period = (2.0 * math.pi) / n
        w_hat: _Vec3 = (h_vec[0] / h_mag, h_vec[1] / h_mag, h_vec[2] / h_mag)

        # Q_hat = W_hat x P_hat points along +v at periapsis regardless of frame handedness
        # because applying algebraic cross twice preserves the double-cross triple product sign.
        if e <= 1e-8:
            p_hat: _Vec3 = (r0[0] / r0_mag, r0[1] / r0_mag, r0[2] / r0_mag)
            q_raw = _cross3(w_hat, p_hat)
            q_mag = _norm3(q_raw)
            if q_mag <= 1e-9:
                return None
            q_hat: _Vec3 = (q_raw[0] / q_mag, q_raw[1] / q_mag, q_raw[2] / q_mag)
            m0 = 0.0
        else:
            p_hat = (e_vec[0] / e, e_vec[1] / e, e_vec[2] / e)
            q_raw = _cross3(w_hat, p_hat)
            q_mag = _norm3(q_raw)
            if q_mag <= 1e-9:
                return None
            q_hat = (q_raw[0] / q_mag, q_raw[1] / q_mag, q_raw[2] / q_mag)
            cos_e0 = max(-1.0, min(1.0, (1.0 - r0_mag / a) / e))
            sin_e0 = max(-1.0, min(1.0, rdotv / (e * math.sqrt(mu * a))))
            e0 = math.atan2(sin_e0, cos_e0)
            m0 = e0 - e * math.sin(e0)

        return cls(
            epoch_ut=float(epoch_ut),
            a=a,
            e=e,
            n=n,
            period=period,
            m0=m0,
            p_hat=p_hat,
            q_hat=q_hat,
            lon_x_deg=wrap_deg(float(lon_x_deg)),
            lon_sign=1.0 if lon_sign >= 0.0 else -1.0,
            lat_sign=1.0 if lat_sign >= 0.0 else -1.0,
            rot_deg_s=math.degrees(float(rot_speed)),
        )

    def position_at(self, ut: float) -> _Vec3:
        """Propagate inertial position vector in `non_rotating_reference_frame` at `ut`."""
        dt = float(ut) - self.epoch_ut
        if self.e <= 1e-8:
            e_anom = self.m0 + self.n * dt
            x_pf = self.a * math.cos(e_anom)
            y_pf = self.a * math.sin(e_anom)
        else:
            m = (self.m0 + self.n * dt + math.pi) % (2.0 * math.pi) - math.pi
            e_anom = m + self.e * math.sin(m)
            for _ in range(12):
                f = e_anom - self.e * math.sin(e_anom) - m
                if abs(f) < 1e-11:
                    break
                e_anom -= f / (1.0 - self.e * math.cos(e_anom))
            x_pf = self.a * (math.cos(e_anom) - self.e)
            y_pf = self.a * math.sqrt(max(0.0, 1.0 - self.e * self.e)) * math.sin(e_anom)

        px, py, pz = self.p_hat
        qx, qy, qz = self.q_hat
        return (
            x_pf * px + y_pf * qx,
            x_pf * py + y_pf * qy,
            x_pf * pz + y_pf * qz,
        )

    def lat_lon_at(self, ut: float) -> tuple[float, float]:
        """Return predicted body-fixed `(lat_deg, lon_deg)` at `ut`."""
        rx, ry, rz = self.position_at(ut)
        r_mag = math.sqrt(rx * rx + ry * ry + rz * rz)
        if r_mag <= 1e-9:
            return (0.0, 0.0)
        lat_deg = self.lat_sign * math.degrees(math.asin(max(-1.0, min(1.0, ry / r_mag))))
        phi_nr_deg = math.degrees(math.atan2(rz, rx))
        lon_t0 = wrap_deg(self.lon_x_deg + self.lon_sign * phi_nr_deg)
        dt = float(ut) - self.epoch_ut
        # Eastward body spin shifts fixed inertial points westward (-rot_deg_s * dt).
        lon_deg = wrap_deg(lon_t0 - self.rot_deg_s * dt)
        return (lat_deg, lon_deg)


def _snapshot_state(vessel, orbit, frame, ut: float) -> tuple[_Vec3, _Vec3] | None:
    """Read `(r, v)` in `frame` at `ut`, trying orbit.position_at -> vessel.position -> orbit.position."""
    candidates = (
        (
            lambda: orbit.position_at(ut, frame),
            lambda: orbit.velocity_at(ut, frame),
        ),
        (
            lambda: vessel.position(frame),
            lambda: vessel.velocity(frame),
        ),
        (
            lambda: orbit.position(frame),
            lambda: orbit.velocity(frame),
        ),
    )
    for pos_fn, vel_fn in candidates:
        try:
            r = _vec3(pos_fn())
            v = _vec3(vel_fn())
            if r is not None and v is not None:
                return (r, v)
        except Exception:
            continue
    return None


def _snapshot_pos(vessel, orbit, frame, ut: float) -> _Vec3 | None:
    for fn in (
        lambda: orbit.position_at(ut, frame),
        lambda: vessel.position(frame),
        lambda: orbit.position(frame),
    ):
        try:
            r = _vec3(fn())
            if r is not None:
                return r
        except Exception:
            continue
    return None


def _build_ground_track_predictor(ctx: FlightContext) -> _GroundTrackPredictor | None:
    """Build and calibrate a ground-track predictor for the active vessel, or return None to fall back."""
    if not getattr(ctx, "autowarp", True):
        return None
    try:
        vessel = ctx.vessel
        orbit = vessel.orbit
        body = orbit.body
        biome_at = getattr(body, "biome_at", None)
        if not callable(biome_at):
            return None

        nr_frame = getattr(body, "non_rotating_reference_frame", None)
        if nr_frame is None:
            return None

        mu = _finite_float(getattr(body, "gravitational_parameter", None))
        rot_speed = _finite_float(getattr(body, "rotational_speed", None))
        a_orb = _finite_float(getattr(orbit, "semi_major_axis", None))
        ecc = _finite_float(getattr(orbit, "eccentricity", None))
        period = _finite_float(getattr(orbit, "period", None))
        epoch_ut = _finite_float(getattr(ctx.sc, "ut", None))
        if (
            mu is None
            or mu <= 0.0
            or rot_speed is None
            or a_orb is None
            or a_orb <= 0.0
            or ecc is None
            or ecc < 0.0
            or ecc >= 0.999
            or period is None
            or period <= 0.0
            or period > 1e7
            or epoch_ut is None
        ):
            return None

        state = _snapshot_state(vessel, orbit, nr_frame, epoch_ut)
        if state is None:
            return None
        r0, v0 = state

        r_ref = _finite_float(getattr(body, "equatorial_radius", None))
        if r_ref is None or r_ref <= 0.0:
            r_ref = _norm3(r0)

        lat_y = _finite_float(body.latitude_at_position((0.0, r_ref, 0.0), nr_frame))
        lat_x = _finite_float(body.latitude_at_position((r_ref, 0.0, 0.0), nr_frame))
        lat_z = _finite_float(body.latitude_at_position((0.0, 0.0, r_ref), nr_frame))
        lon_x = _finite_float(body.longitude_at_position((r_ref, 0.0, 0.0), nr_frame))
        lon_z = _finite_float(body.longitude_at_position((0.0, 0.0, r_ref), nr_frame))
        if lat_y is None or lat_x is None or lat_z is None or lon_x is None or lon_z is None:
            return None
        if abs(lat_y) < 85.0 or abs(lat_x) > 5.0 or abs(lat_z) > 5.0:
            return None
        delta_xz = wrap_deg(lon_z - lon_x)
        if abs(abs(delta_xz) - 90.0) > 2.0:
            return None

        lat_sign = 1.0 if lat_y >= 0.0 else -1.0
        lon_sign = 1.0 if delta_xz >= 0.0 else -1.0

        pred = _GroundTrackPredictor.from_state(
            epoch_ut=epoch_ut,
            r0=r0,
            v0=v0,
            mu=mu,
            rot_speed=rot_speed,
            lon_x_deg=lon_x,
            lon_sign=lon_sign,
            lat_sign=lat_sign,
        )
        if pred is None:
            return None
        if abs(pred.period - period) / period > 0.05:
            return None

        # Cross-check frame alignment against body.reference_frame at epoch_ut when available.
        srf_frame = getattr(body, "reference_frame", None)
        if srf_frame is not None:
            r0_bf = _snapshot_pos(vessel, orbit, srf_frame, epoch_ut)
            if r0_bf is not None:
                lat_bf = _finite_float(body.latitude_at_position(r0_bf, srf_frame))
                lon_bf = _finite_float(body.longitude_at_position(r0_bf, srf_frame))
                lat0, lon0 = pred.lat_lon_at(epoch_ut)
                if lat_bf is not None and abs(lat0 - lat_bf) > 2.0:
                    return None
                if lat_bf is not None and lon_bf is not None and abs(lat_bf) < 85.0:
                    lon_err = wrap_deg(lon_bf - lon0)
                    if abs(lon_err) > 1.0:
                        pred = _GroundTrackPredictor.from_state(
                            epoch_ut=epoch_ut,
                            r0=r0,
                            v0=v0,
                            mu=mu,
                            rot_speed=rot_speed,
                            lon_x_deg=wrap_deg(lon_x + lon_err),
                            lon_sign=lon_sign,
                            lat_sign=lat_sign,
                        )
                        if pred is None:
                            return None

        lat0, lon0 = pred.lat_lon_at(epoch_ut)
        probe_biome = biome_at(lat0, lon0)
        if not isinstance(probe_biome, str) or not probe_biome.strip():
            return None
        return pred
    except Exception as exc:
        log.debug("Predictive ground-track unavailable (%s: %s); falling back to polling sweep.", type(exc).__name__, exc)
        return None


def _body_biomes_set(body) -> set[str] | None:
    raw = getattr(body, "biomes", None)
    if isinstance(raw, (set, frozenset, list, tuple)) and raw:
        cleaned = {b.strip() for b in raw if isinstance(b, str) and b.strip()}
        if len(cleaned) == len(raw):
            return cleaned
    return None


def _safe_biome_at(body, predictor: _GroundTrackPredictor, ut: float) -> str:
    lat, lon = predictor.lat_lon_at(ut)
    raw = body.biome_at(lat, lon)
    return raw.strip() if isinstance(raw, str) else ""


def _find_next_biome_crossing(
    body,
    predictor: _GroundTrackPredictor,
    visited_biomes: set[str],
    *,
    start_ut: float,
    end_ut: float,
    step_s: float,
    skip_start: bool = True,
) -> tuple[float, str] | None:
    """Scan forward from `start_ut` to `end_ut` and bisect the first unvisited biome entry to <= 2 s."""
    if start_ut >= end_ut:
        return None

    t_prev = start_ut
    t = start_ut + step_s if skip_start else start_ut
    hit_ut: float | None = None
    target_biome = ""

    while t <= end_ut:
        bname = _safe_biome_at(body, predictor, t)
        if bname and bname not in visited_biomes:
            hit_ut = t
            target_biome = bname
            break
        t_prev = t
        t += step_s

    if hit_ut is None and t_prev < end_ut:
        bname = _safe_biome_at(body, predictor, end_ut)
        if bname and bname not in visited_biomes:
            hit_ut = end_ut
            target_biome = bname

    if hit_ut is None:
        return None

    # Bisect [t_prev, hit_ut] to <= 2 s accuracy for crisp entry into narrow biomes (e.g. Canyons).
    lo = t_prev
    hi = hit_ut
    if hi > lo:
        while hi - lo > 2.0:
            mid = 0.5 * (lo + hi)
            b_mid = _safe_biome_at(body, predictor, mid)
            if b_mid and b_mid not in visited_biomes:
                hi = mid
                target_biome = b_mid
            else:
                lo = mid

    return (hi, target_biome)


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
    start_ut = float(ctx.sc.ut)
    end_ut = start_ut + max_orbits * period

    collected: list[ScienceResult] = []
    covered_subjects: set[str] = set()
    fresh_subjects: set[str] = set()
    already_complete_subjects: set[str] = set()
    last_debug = 0.0
    last_info = 0.0
    body = ctx.vessel.orbit.body
    body_name = body.name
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

    def _collect_ready(vessel, ready_now: list[tuple[object, object, float]]) -> None:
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
                    vessel.biome,
                )
        is_collect_mode = on_data is COLLECT or (isinstance(on_data, str) and on_data.lower() == "collect")
        if is_collect_mode:
            containers = list_science_containers(vessel, box_parts=box_parts)
            has_box = any(c.role == "box" for c in containers)
            blocked_dock = (not allow_docked) and _is_vessel_docked(vessel)
            blocked_pod = (not allow_pod_drain) and any(
                c.role != "box" and c.stored_count > 0 for c in containers
            )
            if has_box and not blocked_dock and not blocked_pod:
                for exp in vessel.parts.experiments:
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

    predictor = _build_ground_track_predictor(ctx)

    try:
        if predictor is not None:
            visited_biomes: set[str] = set()
            all_biomes = _body_biomes_set(body)
            step_s = max(5.0, min(20.0, period / 180.0))
            search_floor_ut = start_ut
            log.info(
                "Predictive ground-track biome sweep enabled (step=%.1f s, rot=%.4f deg/s).",
                step_s,
                predictor.rot_deg_s,
            )

            def _evaluate_here() -> None:
                for _ in range(4):
                    if len(covered_subjects) >= target_count:
                        return
                    v_cur = ctx.vessel
                    biome_before = str(getattr(v_cur, "biome", "") or "").strip()
                    ready = _ready_subjects(v_cur)
                    if ready:
                        warping_now = (
                            getattr(ctx.sc, "rails_warp_factor", 0) != 0
                            or getattr(ctx.sc, "physics_warp_factor", 0) != 0
                        )
                        if warping_now:
                            warp.stop(ctx)
                            time.sleep(0.35)
                            v_cur = ctx.vessel
                            ready_now = _ready_subjects(v_cur)
                        else:
                            ready_now = ready
                        biome_now = str(getattr(v_cur, "biome", "") or "").strip()
                        if ready_now:
                            _collect_ready(v_cur, ready_now)
                        if biome_now:
                            visited_biomes.add(biome_now)
                        biome_after = str(getattr(ctx.vessel, "biome", "") or "").strip()
                        if biome_after and biome_after not in visited_biomes:
                            continue
                        return
                    if biome_before:
                        visited_biomes.add(biome_before)
                    return

            while len(covered_subjects) < target_count and float(ctx.sc.ut) < end_ut:
                _evaluate_here()
                if len(covered_subjects) >= target_count:
                    break
                if all_biomes is not None and all_biomes.issubset(visited_biomes):
                    log.info("All %d %s biomes visited.", len(all_biomes), body_name)
                    break

                now_ut = float(ctx.sc.ut)
                scan_start = max(now_ut, search_floor_ut)
                if scan_start >= end_ut:
                    break

                try:
                    nxt = _find_next_biome_crossing(
                        body,
                        predictor,
                        visited_biomes,
                        start_ut=scan_start,
                        end_ut=end_ut,
                        step_s=step_s,
                        skip_start=(search_floor_ut <= now_ut),
                    )
                except Exception as exc:
                    log.warning("Predictive biome scan failed (%s: %s) — falling back to polling.", type(exc).__name__, exc)
                    predictor = None
                    break

                if nxt is None:
                    log.info(
                        "No more unvisited biomes on %s before %.1f-orbit limit (%d/%d covered).",
                        body_name,
                        max_orbits,
                        len(covered_subjects),
                        target_count,
                    )
                    break

                entry_ut, target_biome = nxt
                wait_s = entry_ut - float(ctx.sc.ut)
                if wait_s >= 90.0:
                    log.info(
                        "Next biome '%s' in %.1f min -> warping (%d/%d covered).",
                        target_biome,
                        wait_s / 60.0,
                        len(covered_subjects),
                        target_count,
                    )
                elif wait_s > 8.0:
                    log.info(
                        "Next biome '%s' in %.0f s -> warping (%d/%d covered).",
                        target_biome,
                        wait_s,
                        len(covered_subjects),
                        target_count,
                    )
                else:
                    log.info(
                        "Next biome '%s' in %.0f s -> coasting at 1x (%d/%d covered).",
                        target_biome,
                        max(0.0, wait_s),
                        len(covered_subjects),
                        target_count,
                    )

                if wait_s > 8.0:
                    warp.warp_to(ctx, entry_ut, lead_s=5.0, label=f"Next biome: {target_biome}")

                warp.stop(ctx)
                arrival_start_ut = float(ctx.sc.ut)
                deadline_ut = min(end_ut, max(entry_ut + 25.0, arrival_start_ut + 30.0))
                caught = False
                for _ in range(200):
                    if len(covered_subjects) >= target_count:
                        caught = True
                        break
                    v_arr = ctx.vessel
                    cur_biome = str(getattr(v_arr, "biome", "") or "").strip()
                    if cur_biome and cur_biome not in visited_biomes:
                        _evaluate_here()
                        caught = True
                        break
                    if float(ctx.sc.ut) >= deadline_ut:
                        break
                    time.sleep(0.2)

                if caught:
                    search_floor_ut = max(search_floor_ut, float(ctx.sc.ut))
                else:
                    log.info(
                        "Predicted biome '%s' missed at arrival (current biome=%s); advancing search.",
                        target_biome,
                        getattr(ctx.vessel, "biome", "?"),
                    )
                    adv_ut = max(search_floor_ut, float(ctx.sc.ut), entry_ut) + max(step_s, 30.0)
                    try:
                        while adv_ut < end_ut and _safe_biome_at(body, predictor, adv_ut) == target_biome:
                            adv_ut += step_s
                    except Exception:
                        pass
                    search_floor_ut = adv_ut

        if predictor is None:
            while len(covered_subjects) < target_count and ctx.sc.ut < end_ut:
                v = ctx.vessel
                now = time.monotonic()
                if _ready_subjects(v):
                    warp.stop(ctx)
                    time.sleep(0.35)
                    v = ctx.vessel
                    ready_now = _ready_subjects(v)
                    if ready_now:
                        _collect_ready(v, ready_now)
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
