"""Connection, telemetry, CommNet, and safety-gate helpers for OOPS FSW."""

from __future__ import annotations

import math
import re
import subprocess
import time
from collections import deque
from dataclasses import dataclass
from typing import Iterable

import krpc

from .log import get_logger

log = get_logger("connection")

_G0 = 9.80665
_MASSLESS_PROPELLANTS = frozenset({"ElectricCharge", "IntakeAir"})


def detect_wsl_host_ip() -> str | None:
    """Return the Windows host gateway IP when running under WSL2 NAT mode."""
    try:
        out = subprocess.check_output(["ip", "route", "show", "default"], text=True)
        match = re.search(r"default via (\d+\.\d+\.\d+\.\d+)", out)
        if match:
            return match.group(1)
    except Exception:
        pass
    return None


def connect(
    name: str = "OOPS FSW",
    host: str | None = None,
    port: int = 50000,
    handshake_timeout: float = 3.0,
) -> krpc.Connection:
    """Connect to KSP's kRPC 0.8.0 server (tries 127.0.0.1 then WSL gateway)."""
    candidates = [host] if host else ["127.0.0.1"]
    if not host:
        wsl_ip = detect_wsl_host_ip()
        if wsl_ip and wsl_ip not in candidates:
            candidates.append(wsl_ip)

    last_err = None
    for addr in candidates:
        try:
            return krpc.connect(name=name, address=addr, port=port, handshake_timeout=handshake_timeout)
        except Exception as exc:
            last_err = exc
    raise RuntimeError(f"Could not connect to kRPC on {candidates}: {last_err}")


def format_alt(alt_m: float) -> str:
    """Format an altitude in meters as a human-readable m / km / Mm string."""
    if abs(alt_m) >= 1_000_000:
        return f"{alt_m / 1_000_000:.2f} Mm"
    if abs(alt_m) >= 1000:
        return f"{alt_m / 1000:.1f} km"
    return f"{alt_m:.0f} m"


def _finite_float(val: object) -> float | None:
    if isinstance(val, (int, float)) and not isinstance(val, bool):
        fval = float(val)
        if math.isfinite(fval):
            return fval
    return None


def _part_identity(part) -> int:
    """Return a stable integer identity for a live kRPC or mock Part."""
    obj_id = getattr(part, "_object_id", None)
    return int(obj_id) if isinstance(obj_id, int) and not isinstance(obj_id, bool) else id(part)


def _module_crossfeed_state(part) -> bool | None:
    """Inspect ModuleDockingNode / ModuleToggleCrossfeed PAW events & fields; None if absent."""
    modules = getattr(part, "modules", None)
    if not isinstance(modules, (list, tuple)):
        return None
    saw_event = False
    for mod in modules:
        if getattr(mod, "name", "") not in ("ModuleDockingNode", "ModuleToggleCrossfeed"):
            continue
        events = getattr(mod, "event_list", None)
        if isinstance(events, (list, tuple)):
            for ev in events:
                gui = str(getattr(ev, "gui_name", "") or "").lower()
                if "disable crossfeed" in gui:
                    saw_event = True
                    if bool(getattr(ev, "active", False)):
                        return True
                elif "enable crossfeed" in gui:
                    saw_event = True
                    if bool(getattr(ev, "active", False)):
                        return False
        fields = getattr(mod, "field_list", None)
        if isinstance(fields, (list, tuple)):
            for fld in fields:
                fname = str(getattr(fld, "name", "") or "").lower()
                fgui = str(getattr(fld, "gui_name", "") or "").lower()
                if fname not in ("crossfeed", "crossfeedstatus") and "crossfeed" not in fgui:
                    continue
                val = getattr(fld, "value", None)
                if isinstance(val, str):
                    low = val.strip().lower()
                    if low in ("false", "disabled", "off", "no"):
                        return False
                    if low in ("true", "enabled", "on", "yes"):
                        return True
                try:
                    bval = getattr(fld, "bool_value", None)
                    if isinstance(bval, bool):
                        return bval
                except Exception:
                    pass
    if saw_event:
        return False
    return None


def _part_blocks_crossfeed(part) -> bool:
    """Return True if fuel cannot cross through `part` (disabled docking port, decoupler, fairing, heat shield)."""
    if getattr(part, "crossfeed", None) is False:
        return True
    if _module_crossfeed_state(part) is False:
        return True
    return False


def _edge_blocks_crossfeed(part_a, part_b) -> bool:
    """Return True if the structural edge between `part_a` and `part_b` is a decoupled engine-plate boundary."""
    for p, other in ((part_a, part_b), (part_b, part_a)):
        pname = str(getattr(p, "name", "") or "").lower()
        if "engineplate" not in pname:
            continue
        dec = getattr(p, "decoupler", None)
        if dec is None:
            continue
        att = getattr(dec, "attached_part", None)
        if att is not None and _part_identity(att) == _part_identity(other):
            return True
    return False


def _resource_flow_mode(res) -> str:
    fm = getattr(res, "flow_mode", None)
    if fm is None:
        return "adjacent"
    name = getattr(fm, "name", None)
    if isinstance(name, str):
        return name.lower()
    if isinstance(fm, str):
        return fm.lower()
    return "adjacent"


def _reachable_parts(start_part) -> dict[int, object]:
    """BFS fuel-flow-reachable parts from `start_part` (fuel_lines_from bypasses structural crossfeed blocks)."""
    start_id = _part_identity(start_part)
    visited: dict[int, object] = {start_id: start_part}
    queue: deque[object] = deque([start_part])
    while queue:
        u = queue.popleft()
        u_id = _part_identity(u)
        fuel_sources = getattr(u, "fuel_lines_from", None)
        if isinstance(fuel_sources, (list, tuple)):
            for src in fuel_sources:
                if src is None:
                    continue
                sid = _part_identity(src)
                if sid not in visited:
                    visited[sid] = src
                    queue.append(src)
        if u_id != start_id and _part_blocks_crossfeed(u):
            continue
        neighbors: list[object] = []
        par = getattr(u, "parent", None)
        if par is not None:
            neighbors.append(par)
        children = getattr(u, "children", None)
        if isinstance(children, (list, tuple)):
            neighbors.extend(c for c in children if c is not None)
        for nb in neighbors:
            nb_id = _part_identity(nb)
            if nb_id in visited:
                continue
            if _edge_blocks_crossfeed(u, nb) or _part_blocks_crossfeed(nb):
                continue
            visited[nb_id] = nb
            queue.append(nb)
    return visited


def _collect_vessel_parts(vessel, seed_parts: Iterable[object]) -> dict[int, object]:
    """Collect all parts on `vessel` (combining `vessel.parts.all` with full tree traversal from `seed_parts`)."""
    collected: dict[int, object] = {}
    queue: deque[object] = deque()
    raw_all = getattr(getattr(vessel, "parts", None), "all", None)
    if isinstance(raw_all, (list, tuple)):
        for p in raw_all:
            if p is None:
                continue
            pid = _part_identity(p)
            if pid not in collected:
                collected[pid] = p
                queue.append(p)
    for p in seed_parts:
        if p is None:
            continue
        pid = _part_identity(p)
        if pid not in collected:
            collected[pid] = p
            queue.append(p)
    while queue:
        u = queue.popleft()
        candidates: list[object] = []
        par = getattr(u, "parent", None)
        if par is not None:
            candidates.append(par)
        children = getattr(u, "children", None)
        if isinstance(children, (list, tuple)):
            candidates.extend(c for c in children if c is not None)
        fuel_sources = getattr(u, "fuel_lines_from", None)
        if isinstance(fuel_sources, (list, tuple)):
            candidates.extend(s for s in fuel_sources if s is not None)
        for nb in candidates:
            nb_id = _part_identity(nb)
            if nb_id not in collected:
                collected[nb_id] = nb
                queue.append(nb)
    return collected


def _extract_engine_spec(eng) -> tuple[object, float, float, dict[str, float], set[str]] | None:
    """Validate and extract (part, f_vac_n, isp_vac_s, prop_ratios, ignored_props) from a kRPC Engine."""
    part = getattr(eng, "part", None)
    if part is None:
        return None
    res_all = getattr(getattr(part, "resources", None), "all", None)
    if not isinstance(res_all, (list, tuple)):
        return None

    isp = _finite_float(getattr(eng, "vacuum_specific_impulse", None))
    if isp is None or isp <= 0.0:
        isp = _finite_float(getattr(eng, "specific_impulse", None))
    if isp is None or isp <= 0.0:
        return None

    max_thrust = _finite_float(getattr(eng, "max_vacuum_thrust", None))
    if max_thrust is None or max_thrust <= 0.0:
        max_thrust = _finite_float(getattr(eng, "available_thrust", None))
    if max_thrust is None or max_thrust <= 0.0:
        max_thrust = _finite_float(getattr(eng, "max_thrust", None))
    if max_thrust is None or max_thrust <= 0.0:
        return None

    tlim = _finite_float(getattr(eng, "thrust_limit", None))
    if tlim is None:
        tlim = 1.0
    f_vac = max_thrust * max(0.0, min(1.0, tlim))

    ignored: set[str] = set()
    ratios: dict[str, float] = {}
    raw_props = getattr(eng, "propellants", None)
    if isinstance(raw_props, (list, tuple)):
        for prop in raw_props:
            pname = getattr(prop, "name", None)
            if not isinstance(pname, str) or not pname:
                continue
            if getattr(prop, "ignore_for_isp", False) is True:
                ignored.add(pname)
            pratio = _finite_float(getattr(prop, "ratio", None))
            if pratio is not None and pratio > 0.0:
                ratios[pname] = pratio

    raw_ratios = getattr(eng, "propellant_ratios", None)
    if isinstance(raw_ratios, dict) and raw_ratios:
        parsed_ratios: dict[str, float] = {}
        for k, v in raw_ratios.items():
            rv = _finite_float(v)
            if isinstance(k, str) and rv is not None and rv > 0.0:
                parsed_ratios[k] = rv
        if parsed_ratios:
            ratios = parsed_ratios

    if not ratios:
        return None
    return part, f_vac, isp, ratios, ignored


def reachable_stage_dv_ms(vessel, *, engines: Iterable[object] | None = None) -> float | None:
    """Compute exact vacuum dV (m/s) reachable by active (or explicit) engines via the live part fuel-flow graph.

    Uses live `vessel.mass` minus stoichiometrically burned propellant (never `vessel.dry_mass`),
    blocks traversal across crossfeed-disabled docking ports/decouplers/fairings, respects `fuel_lines_from`,
    `res.enabled`, and `res.flow_mode`. Returns `None` only when `vessel` lacks a traversable part graph
    (or no engines were selected); returns `0.0` when selected engines exist but reachable propellant is empty.
    """
    try:
        m_wet_kg = _finite_float(getattr(vessel, "mass", None))
        if m_wet_kg is None or m_wet_kg <= 0.0:
            return None

        if engines is None:
            raw_engines = getattr(getattr(vessel, "parts", None), "engines", None)
            if not isinstance(raw_engines, (list, tuple)):
                return None
            target_engines = [e for e in raw_engines if getattr(e, "active", False) is True]
        else:
            target_engines = list(engines)

        if not target_engines:
            return None

        specs_list: list[tuple[object, object, float, float, dict[str, float], set[str]]] = []
        for eng in target_engines:
            parsed = _extract_engine_spec(eng)
            if parsed is None:
                return None
            specs_list.append((eng, *parsed))

        vessel_parts = _collect_vessel_parts(vessel, (s[1] for s in specs_list))
        densities: dict[str, float] = {}
        rem_kg: dict[tuple[int, str], float] = {}
        slot_mode: dict[tuple[int, str], str] = {}

        for pid, part in vessel_parts.items():
            res_all = getattr(getattr(part, "resources", None), "all", None)
            if not isinstance(res_all, (list, tuple)):
                return None
            for res in res_all:
                rname = getattr(res, "name", None)
                if not isinstance(rname, str) or not rname:
                    continue
                dens = _finite_float(getattr(res, "density", None))
                amt = _finite_float(getattr(res, "amount", None))
                if dens is None or dens < 0.0 or amt is None:
                    continue
                if rname not in densities or dens > 0.0:
                    densities[rname] = dens
                if getattr(res, "enabled", True) is False:
                    continue
                if dens > 0.0 and amt > 0.0:
                    key = (pid, rname)
                    rem_kg[key] = rem_kg.get(key, 0.0) + amt * dens
                    slot_mode[key] = _resource_flow_mode(res)

        @dataclass
        class _EngineBurn:
            f_vac: float
            mdot_kg_s: float
            mdot_by_prop: dict[str, float]
            slots_by_prop: dict[str, frozenset[tuple[int, str]]]

        burns: list[_EngineBurn] = []
        for eng, part, f_vac, isp, prop_ratios, ignored in specs_list:
            if f_vac <= 0.0:
                continue
            if "IntakeAir" in prop_ratios:
                if getattr(eng, "flameout", False) is True:
                    continue
                static_p = _finite_float(getattr(part, "static_pressure", None))
                if static_p is not None and static_p <= 0.0:
                    continue
            part_id = _part_identity(part)
            stage_parts = _reachable_parts(part)
            weights: dict[str, float] = {}
            slots_by_prop: dict[str, frozenset[tuple[int, str]]] = {}
            missing_prop = False

            for rname, ratio in prop_ratios.items():
                if rname in ignored or rname in _MASSLESS_PROPELLANTS:
                    continue
                dens = densities.get(rname)
                if dens is None:
                    missing_prop = True
                    break
                if dens <= 0.0:
                    continue
                weights[rname] = ratio * dens
                allowed: set[tuple[int, str]] = set()
                for (pid, srn), mode in slot_mode.items():
                    if srn != rname:
                        continue
                    # KRPC SpaceCenter.ResourceFlowMode:
                    # - vessel (ALL_VESSEL) & stage (STAGE_PRIORITY_FLOW, e.g. MP/Xenon): vessel-wide
                    # - adjacent (STACK_PRIORITY_SEARCH, e.g. LF/Ox): crossfeed-connected graph
                    # - none (NO_FLOW, e.g. SolidFuel): engine part only
                    if mode in ("vessel", "stage"):
                        allowed.add((pid, srn))
                    elif mode == "adjacent":
                        if pid in stage_parts:
                            allowed.add((pid, srn))
                    elif mode == "none":
                        if pid == part_id:
                            allowed.add((pid, srn))
                slots_by_prop[rname] = frozenset(allowed)

            if missing_prop or not weights:
                continue
            w_sum = sum(weights.values())
            if w_sum <= 0.0:
                continue
            mdot_kg_s = f_vac / (isp * _G0)
            mdot_by_prop = {rn: mdot_kg_s * (w / w_sum) for rn, w in weights.items()}
            burns.append(_EngineBurn(f_vac=f_vac, mdot_kg_s=mdot_kg_s, mdot_by_prop=mdot_by_prop, slots_by_prop=slots_by_prop))

        m_cur = m_wet_kg
        total_dv = 0.0
        max_iters = max(1, len(rem_kg) + len(burns) + 2)
        for _ in range(max_iters):
            running = [
                b
                for b in burns
                if all(sum(rem_kg.get(slot, 0.0) for slot in slots) > 1e-6 for slots in b.slots_by_prop.values())
            ]
            if not running:
                break

            # Aggregate mass drain rate per individual (part_id, resource) slot so overlapping fuel-line pools stay exact.
            slot_mdot: dict[tuple[int, str], float] = {}
            for b in running:
                for rn, mdot_rn in b.mdot_by_prop.items():
                    if mdot_rn <= 0.0:
                        continue
                    avail_slots = [s for s in b.slots_by_prop[rn] if rem_kg.get(s, 0.0) > 1e-6]
                    avail_total = sum(rem_kg[s] for s in avail_slots)
                    if avail_total <= 0.0:
                        continue
                    for s in avail_slots:
                        slot_mdot[s] = slot_mdot.get(s, 0.0) + mdot_rn * (rem_kg[s] / avail_total)

            burn_s = float("inf")
            for s, mdot_s in slot_mdot.items():
                if mdot_s > 0.0:
                    burn_s = min(burn_s, rem_kg[s] / mdot_s)

            if not math.isfinite(burn_s) or burn_s <= 0.0:
                break

            f_tot = sum(b.f_vac for b in running)
            mdot_tot = sum(b.mdot_kg_s for b in running)
            if f_tot <= 0.0 or mdot_tot <= 0.0:
                break

            burned_kg = mdot_tot * burn_s
            m_next = m_cur - burned_kg
            if m_next <= 0.0 or m_next >= m_cur:
                break

            isp_eff = f_tot / (mdot_tot * _G0)
            total_dv += isp_eff * _G0 * math.log(m_cur / m_next)
            m_cur = m_next

            for s, mdot_s in slot_mdot.items():
                rem = rem_kg.get(s, 0.0) - mdot_s * burn_s
                rem_kg[s] = 0.0 if rem <= 1e-6 else rem

        return total_dv
    except Exception as exc:
        log.debug("Reachable stage delta-v calculation failed: %s", exc)
        return None


def stage_dv_ms(
    ctx: FlightContext,
    total: bool = False,
    *,
    vessel=None,
    current_stage: int | None = None,
) -> float:
    """Return vacuum delta-v (m/s) for the active stage (reachable graph first) or all stages via KER."""
    try:
        v = vessel if vessel is not None else ctx.vessel
        if not total:
            graph_dv = reachable_stage_dv_ms(v)
            if graph_dv is not None:
                return graph_dv

        conn = getattr(ctx, "conn", None)
        ker = getattr(conn, "kerbal_engineer_redux", None) if conn is not None else None
        if ker is None or not ker.available:
            return 0.0
        stages = list(ker.stages(v))
        if not stages:
            return 0.0
        if total:
            totals = [float(s.total_delta_v) for s in stages if math.isfinite(float(s.total_delta_v))]
            return max(0.0, max(totals)) if totals else 0.0

        ordered = sorted(stages, key=lambda s: int(s.number), reverse=True)
        active_stages: set[int] = set()
        has_active_engine = False
        try:
            for eng in getattr(getattr(v, "parts", None), "engines", ()) or ():
                if getattr(eng, "active", False) is True:
                    has_active_engine = True
                    part = getattr(eng, "part", None)
                    st_num = getattr(part, "stage", None)
                    if isinstance(st_num, int) and not isinstance(st_num, bool):
                        active_stages.add(st_num)
        except Exception:
            pass
        if has_active_engine:
            for s in ordered:
                if int(s.number) in active_stages:
                    dv = float(s.delta_v)
                    if math.isfinite(dv) and dv > 0.0:
                        return dv
            return 0.0

        cur = int(v.control.current_stage) if current_stage is None else int(current_stage)
        for s in stages:
            if int(s.number) == cur:
                dv = float(s.delta_v)
                if math.isfinite(dv) and dv > 0.0:
                    return dv
                break
        for s in ordered:
            dv = float(s.delta_v)
            if math.isfinite(dv) and dv > 0.0:
                return dv
        return 0.0
    except Exception as exc:
        log.debug("KER delta-v query failed: %s", exc)
        return 0.0


@dataclass
class FlightContext:
    """Thin live wrapper over an active kRPC 0.8.0 connection."""

    conn: krpc.Connection
    autowarp: bool = True

    @property
    def sc(self):
        return self.conn.space_center

    @property
    def mj(self):
        return self.conn.mech_jeb

    @property
    def vessel(self):
        return self.sc.active_vessel

    @property
    def scene(self) -> str:
        return self.conn.krpc.game_scene.name

    def require_flight(self, require_mechjeb: bool = True) -> None:
        if self.scene != "flight":
            raise RuntimeError(f"Expected 'flight' scene, currently in '{self.scene}'.")
        if require_mechjeb and (not self.mj.available or not self.mj.ready):
            raise RuntimeError(
                f"MechJeb is not ready on {self.vessel.name} "
                f"(available={self.mj.available}, ready={self.mj.ready})."
            )

    def ec(self) -> tuple[float, float]:
        res = self.vessel.resources
        return res.amount("ElectricCharge"), res.max("ElectricCharge")

    def has_comms(self) -> bool:
        comms = self.vessel.comms
        return bool(comms.can_communicate and comms.signal_strength > 0.0)

    def wait_for_comms(self, poll: float = 1.0, min_signal: float = 0.01) -> None:
        """Pause (without forcing warp) until CommNet has a live control link or local crewed control.

        Essential when playing with Extra Ground Stations disabled.
        """
        v = self.vessel
        if v.crew_count > 0 and v.control.state == self.sc.ControlState.full:
            return
        if v.comms.can_communicate and v.comms.signal_strength >= min_signal:
            return
        log.warning("No CommNet signal — waiting for KSC or relay line of sight.")
        while True:
            v = self.vessel
            if v.crew_count > 0 and v.control.state == self.sc.ControlState.full:
                return
            if v.comms.can_communicate and v.comms.signal_strength >= min_signal:
                log.info("CommNet signal acquired (%.0f%%).", v.comms.signal_strength * 100.0)
                return
            time.sleep(poll)

    def status_line(self, extra: str = "") -> str:
        v = self.vessel
        o = v.orbit
        f = v.flight()
        ec, ec_max = self.ec()
        sig = v.comms.signal_strength * 100.0 if v.comms.can_communicate else 0.0
        line = (
            f"Alt {format_alt(f.mean_altitude):>8s} | "
            f"Ap {format_alt(o.apoapsis_altitude):>8s} | "
            f"Pe {format_alt(o.periapsis_altitude):>9s} | "
            f"Inc {math.degrees(o.inclination):5.1f}° | "
            f"EC {ec:4.0f}/{ec_max:.0f} | Sig {sig:3.0f}%"
        )
        return f"{line} | {extra}" if extra else line

    def diagnostic_line(self, label: str = "") -> str:
        """Rich one-line diagnostic snapshot for DEBUG logs at step boundaries and failures."""
        v = self.vessel
        try:
            o = v.orbit
            body = o.body.name
            ctrl = v.control
            engines = list(v.parts.engines)
            active_eng = sum(1 for e in engines if e.active)
            fueled_eng = sum(1 for e in engines if e.active and e.has_fuel)
            res = v.resources
            mp = res.amount("MonoPropellant")
            mp_max = res.max("MonoPropellant")
            mp_str = f"MP {mp:.0f}/{mp_max:.0f}" if mp_max > 0 else "MP -"
            warp = self.sc.rails_warp_factor or self.sc.physics_warp_factor
            sas = ctrl.sas_mode.name if ctrl.sas else "off"
            try:
                sa = self.mj.smart_ass.autopilot_mode.name
            except Exception:
                sa = "?"
            dv_val = stage_dv_ms(self, total=False, vessel=v, current_stage=ctrl.current_stage)
            dv_str = f"{dv_val:.0f}" if dv_val > 0.0 else "0"
            head = f"[{label}] " if label else ""
            return (
                f"{head}{v.name}@{body} ({v.situation.name}) | Stg {ctrl.current_stage} dV {dv_str}m/s | "
                f"Thr {ctrl.throttle * 100:.0f}% ({v.thrust / 1000:.1f}kN) Eng {fueled_eng}/{active_eng} | "
                f"SAS={sas} SA={sa} Warp={warp} | {mp_str} | {self.status_line()}"
            )
        except Exception as exc:
            return f"[{label}] diagnostic snapshot unavailable: {exc}"

    @staticmethod
    def confirm(prompt: str, auto_yes: bool = False) -> bool:
        if auto_yes:
            return True
        try:
            input(f"\n{prompt} (Press ENTER to proceed, Ctrl+C to abort)... ")
            return True
        except KeyboardInterrupt:
            log.abort("Aborted by operator.")
            return False
