"""Live kRPC telemetry broker with offline persistent.sfs career fallback for OOPS MC V5."""

from __future__ import annotations

import asyncio
from collections import deque
import json
import math
from pathlib import Path
import re
import sys
import threading
import time
from typing import Any

ROOT = Path(__file__).resolve().parent.parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from fsw.connection import FlightContext, connect
from tools.career_state import write_live_snapshot
from tools.status import SFS_PATH, _parse_sfs_vessels
from tools.studio_server import _latlon_alt_to_local_rh

from .models import (
    CareerSnapshot,
    ContractSummary,
    FlightGuidanceStatus,
    ResourceLevel,
    TelemetryMessage,
    TrajectoryPoint,
    VesselTelemetry,
)

GUIDANCE_STATUS_PATH = ROOT / "logs" / "flight_guidance.json"
GUIDANCE_MAX_AGE_S = 15.0

_GUIDANCE_CACHE_LOCK = threading.Lock()
_GUIDANCE_CACHE: tuple[int, int, FlightGuidanceStatus] | None = None


def _read_flight_guidance(
    now: float | None = None,
    *,
    path: Path = GUIDANCE_STATUS_PATH,
) -> FlightGuidanceStatus | None:
    """Read live atmospheric guidance status if present and fresh (<= 15 s old)."""
    global _GUIDANCE_CACHE
    try:
        st = path.stat()
    except OSError:
        return None

    cur = time.time() if now is None else float(now)
    parsed: FlightGuidanceStatus | None = None
    use_cache = path == GUIDANCE_STATUS_PATH
    if use_cache:
        with _GUIDANCE_CACHE_LOCK:
            if _GUIDANCE_CACHE is not None and _GUIDANCE_CACHE[0] == st.st_mtime_ns and _GUIDANCE_CACHE[1] == st.st_size:
                parsed = _GUIDANCE_CACHE[2]

    if parsed is None:
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
            if not isinstance(raw, dict):
                return None
            ts = _finite(raw.get("ts"), 0.0)
            phase = str(raw.get("phase") or "").strip()
            if not phase or ts <= 0.0:
                return None
            parsed = FlightGuidanceStatus(
                phase=phase,
                warp_ok=bool(raw.get("warp_ok", False)),
                warp_reason=str(raw.get("warp_reason") or ""),
                max_warp=max(1, min(4, int(raw.get("max_warp", 1)))),
                ts=ts,
            )
        except Exception:
            return None
        if use_cache:
            with _GUIDANCE_CACHE_LOCK:
                _GUIDANCE_CACHE = (st.st_mtime_ns, st.st_size, parsed)

    if (cur - parsed.ts) > GUIDANCE_MAX_AGE_S:
        return None
    return parsed

STORED_EXP_RE = re.compile(r"(\d+)\s+experiment", re.I)

_TRACKED_RESOURCES: tuple[tuple[str, str], ...] = (
    ("LiquidFuel", "LF"),
    ("Oxidizer", "OX"),
    ("LqdMethane", "CH4"),
    ("LqdHydrogen", "LH2"),
    ("MonoPropellant", "MP"),
    ("ElectricCharge", "EC"),
    ("Snacks", "Snacks"),
)

_RAILS_RATES: tuple[int, ...] = (1, 5, 10, 50, 100, 1000, 10000, 100000)

_FAST_FLIGHT_STREAMS: frozenset[str] = frozenset(
    ("alt", "radar", "vspd", "surf_spd", "orb_spd", "pitch", "hdg", "roll", "lat", "lon", "thr")
)


def _finite(val: Any, default: float = 0.0) -> float:
    try:
        f = float(val)
        return f if math.isfinite(f) else default
    except (TypeError, ValueError):
        return default


def _finite_opt(val: Any) -> float | None:
    if val is None:
        return None
    try:
        f = float(val)
        return f if math.isfinite(f) else None
    except (TypeError, ValueError):
        return None


def _extract_braced_block(text: str, start_pos: int) -> tuple[str, int] | None:
    """Return (inner_text, end_index_after_close) for the `{...}` block starting at/after start_pos."""
    open_idx = text.find("{", start_pos)
    if open_idx == -1:
        return None
    depth = 0
    for i in range(open_idx, len(text)):
        ch = text[i]
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return text[open_idx + 1 : i], i + 1
    return None


def _iter_named_blocks(text: str, block_name: str) -> list[str]:
    """Extract top-level `block_name { ... }` blocks from a ConfigNode slice without crossing siblings."""
    results: list[str] = []
    pattern = re.compile(rf"(?m)^\s*{re.escape(block_name)}\s*$")
    pos = 0
    while True:
        m = pattern.search(text, pos)
        if not m:
            break
        extracted = _extract_braced_block(text, m.end())
        if extracted is None:
            break
        inner, end_pos = extracted
        results.append(inner)
        pos = end_pos
    return results


def _sfs_kv(block: str, key: str) -> str:
    """Read the first top-level `key = value` line inside a ConfigNode block (depth 0 only)."""
    depth = 0
    prefix = f"{key} ="
    for raw in block.splitlines():
        s = raw.strip()
        if s == "{":
            depth += 1
            continue
        if s == "}":
            depth = max(0, depth - 1)
            continue
        if depth == 0 and s.startswith(prefix):
            return s.split("=", 1)[1].strip()
    return ""


def _parse_sfs_active_contracts(text: str) -> list[ContractSummary]:
    m = re.search(r"SCENARIO\s*\{\s*name = ContractSystem\b", text)
    if not m:
        return []
    scen = _extract_braced_block(text, m.start())
    if scen is None:
        return []
    scen_body, _ = scen
    m_c = re.search(r"(?m)^\s*CONTRACTS\s*$", scen_body)
    if not m_c:
        return []
    contracts_blk = _extract_braced_block(scen_body, m_c.end())
    if contracts_blk is None:
        return []

    out: list[ContractSummary] = []
    for c_body in _iter_named_blocks(contracts_blk[0], "CONTRACT"):
        state = _sfs_kv(c_body, "state")
        if state.lower() != "active":
            continue
        title = _sfs_kv(c_body, "title")
        if not title:
            subtype = _sfs_kv(c_body, "subtype")
            ctype = _sfs_kv(c_body, "type")
            title = subtype or ctype or "Active Contract"

        params: list[dict[str, Any]] = []
        fallback_params: list[dict[str, Any]] = []
        for p_body in _iter_named_blocks(c_body, "PARAM"):
            p_state = _sfs_kv(p_body, "state").lower()
            completed = p_state == "complete"
            p_title = _sfs_kv(p_body, "title")
            if p_title:
                params.append({"title": p_title, "completed": completed})
            else:
                # Inspect nested PARAMs (e.g. VesselParameterGroup children)
                nested = _iter_named_blocks(p_body, "PARAM")
                if nested:
                    for sub in nested:
                        sub_title = _sfs_kv(sub, "title") or _sfs_kv(sub, "name")
                        if sub_title:
                            params.append(
                                {
                                    "title": sub_title,
                                    "completed": _sfs_kv(sub, "state").lower() == "complete",
                                }
                            )
                else:
                    p_name = _sfs_kv(p_body, "name")
                    if p_name:
                        fallback_params.append({"title": p_name, "completed": completed})

        out.append(
            ContractSummary(
                title=title,
                state="Active",
                parameters=params if params else fallback_params,
            )
        )
    return out


def _parse_sfs_roster_counts(text: str) -> tuple[int, int]:
    m = re.search(r"(?m)^\tROSTER\s*$", text)
    if not m:
        return 0, 0
    blk = _extract_braced_block(text, m.end())
    if blk is None:
        return 0, 0
    avail = 0
    assigned = 0
    for k_body in _iter_named_blocks(blk[0], "KERBAL"):
        ktype = _sfs_kv(k_body, "type").lower()
        if ktype != "crew":
            continue
        state = _sfs_kv(k_body, "state").lower()
        if state == "available":
            avail += 1
        elif state == "assigned":
            assigned += 1
    return avail, assigned


_SFS_CACHE_LOCK = threading.Lock()
_SFS_CACHE: tuple[float, int, CareerSnapshot] | None = None


def read_sfs_career_snapshot() -> CareerSnapshot:
    """Parse career funds, science, reputation, contracts, vessels, and crew from persistent.sfs."""
    global _SFS_CACHE
    if not SFS_PATH.is_file():
        return CareerSnapshot(source="unavailable")
    try:
        st = SFS_PATH.stat()
    except OSError:
        return CareerSnapshot(source="unavailable")

    with _SFS_CACHE_LOCK:
        if _SFS_CACHE is not None and _SFS_CACHE[0] == st.st_mtime and _SFS_CACHE[1] == st.st_size:
            return _SFS_CACHE[2]

    try:
        raw = SFS_PATH.read_text(encoding="utf-8", errors="replace").replace("\r\n", "\n")
    except OSError:
        return CareerSnapshot(source="unavailable")

    m_f = re.search(r"name = Funding[\s\S]{0,160}?funds = ([\d.eE+-]+)", raw)
    m_s = re.search(r"name = ResearchAndDevelopment[\s\S]{0,160}?sci = ([\d.eE+-]+)", raw)
    m_r = re.search(r"name = Reputation[\s\S]{0,160}?rep = ([\d.eE+-]+)", raw)

    vessels = _parse_sfs_vessels(raw)
    contracts = _parse_sfs_active_contracts(raw)
    crew_avail, crew_assigned = _parse_sfs_roster_counts(raw)

    snap = CareerSnapshot(
        source="save",
        funds=_finite(m_f.group(1), 0.0) if m_f else 0.0,
        science=_finite(m_s.group(1), 0.0) if m_s else 0.0,
        reputation=_finite(m_r.group(1), 0.0) if m_r else 0.0,
        active_contracts=contracts,
        vessels_count=len(vessels),
        crew_available=crew_avail,
        crew_assigned=crew_assigned,
    )
    with _SFS_CACHE_LOCK:
        _SFS_CACHE = (st.st_mtime, st.st_size, snap)
    return snap


def _read_ker_metrics(conn: Any, vessel: Any) -> tuple[float | None, float | None, float | None]:
    """Query KER for (stage_dv_ms, total_dv_ms, ker_stage_twr)."""
    try:
        ker = getattr(conn, "kerbal_engineer_redux", None)
        if ker is None or not ker.available:
            return None, None, None
        stages = list(ker.stages(vessel))
        if not stages:
            return 0.0, 0.0, None
        cur = vessel.control.current_stage
        tot = max((max(0.0, _finite(s.total_delta_v, 0.0)) for s in stages), default=0.0)
        if tot <= 0.0:
            tot = sum(max(0.0, _finite(s.delta_v, 0.0)) for s in stages)
        stg_dv: float | None = None
        stg_twr: float | None = None
        for s in stages:
            if s.number == cur:
                stg_dv = max(0.0, _finite(s.delta_v, 0.0))
                stg_twr = _finite_opt(getattr(s, "twr", None))
                break
        if stg_dv is None:
            for s in reversed(stages):
                dv = _finite(s.delta_v, 0.0)
                if dv > 0.0:
                    stg_dv = dv
                    stg_twr = _finite_opt(getattr(s, "twr", None))
                    break
        return (0.0 if stg_dv is None else stg_dv), tot, stg_twr
    except Exception:
        return None, None, None


def _read_stored_experiments(vessel: Any) -> int:
    total = 0
    try:
        for mod in vessel.parts.modules_with_name("ModuleScienceContainer"):
            for fld in mod.field_list:
                if fld.gui_name == "Status":
                    m = STORED_EXP_RE.search(str(fld.value))
                    if m:
                        total += int(m.group(1))
                    break
    except Exception:
        pass
    return total


def _read_resources(vessel: Any) -> list[ResourceLevel]:
    out: list[ResourceLevel] = []
    try:
        res = vessel.resources
        for rname, label in _TRACKED_RESOURCES:
            mx = _finite(res.max(rname), 0.0)
            if mx > 0.01:
                amt = max(0.0, _finite(res.amount(rname), 0.0))
                out.append(
                    ResourceLevel(
                        name=rname,
                        label=label,
                        amount=round(amt, 2),
                        max_amount=round(mx, 2),
                    )
                )
    except Exception:
        pass
    return out


def disarm_vessel_krpc() -> tuple[bool, str]:
    """Independent kRPC emergency disarm: cut throttle, stop warp, disable ALL MechJeb autopilots."""
    conn = None
    try:
        conn = connect(name="OOPS MC V5 Safe", handshake_timeout=1.5)
        ctx = FlightContext(conn)
        if ctx.scene != "flight":
            return True, f"Scene is {ctx.scene} (no active flight vessel)."
        sc = ctx.sc
        v = ctx.vessel
        actions: list[Any] = [
            lambda: setattr(v.control, "throttle", 0.0),
            lambda: setattr(sc, "rails_warp_factor", 0),
            lambda: setattr(sc, "physics_warp_factor", 0),
        ]
        try:
            mj = ctx.mj
            actions.extend(
                [
                    lambda: mj.ascent_guidance.abort_timed_launch(),
                    lambda: setattr(mj.ascent_guidance, "enabled", False),
                    lambda: mj.maneuver_planner.abort_node_execution(),
                    lambda: mj.landing_guidance.abort_autoland(),
                    lambda: mj.aircraft_approach.abort(),
                    lambda: setattr(mj.aircraft_autopilot, "enabled", False),
                    lambda: setattr(mj.rendezvous_autopilot, "enabled", False),
                    lambda: setattr(mj.docking_autopilot, "enabled", False),
                    lambda: (
                        setattr(mj.smart_ass, "autopilot_mode", mj.SmartASSAutopilotMode.off),
                        mj.smart_ass.update(False),
                    ),
                ]
            )
        except Exception:
            pass
        for act in actions:
            try:
                act()
            except Exception:
                pass
        return True, f"Safed {v.name}: throttle=0, warp=1x, all MechJeb autopilots disarmed."
    except Exception as exc:
        return False, f"kRPC disarm unavailable ({type(exc).__name__}: {exc})."
    finally:
        if conn is not None:
            try:
                conn.close()
            except Exception:
                pass


class TelemetryBroker:
    """Single persistent kRPC client broadcasting live vessel & career telemetry over WebSockets."""

    def __init__(
        self,
        *,
        poll_interval_s: float = 0.10,
        idle_poll_interval_s: float = 0.50,
        reconnect_backoff_s: float = 2.0,
    ) -> None:
        self._poll_interval_s = poll_interval_s
        self._idle_poll_interval_s = idle_poll_interval_s
        self._reconnect_backoff_s = reconnect_backoff_s
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None

        self._lock = threading.Lock()
        self._loop: asyncio.AbstractEventLoop | None = None
        self._subscribers: set[asyncio.Queue[dict[str, Any]]] = set()

        self._trail: deque[TrajectoryPoint] = deque(maxlen=600)
        self._cached_trail_list: list[TrajectoryPoint] = []
        self._trail_version: int = 0
        self._last_published_trail_version: int = -1
        self._trail_vessel_key: tuple[int, str] | None = None
        self._trail_origin: tuple[float, float] | None = None
        self._trail_t0: float = 0.0
        self._last_trail_append: float = 0.0

        self._state_writer_event = threading.Event()
        self._state_writer_lock = threading.Lock()
        self._state_writer_pending: dict[str, Any] | None = None
        self._state_writer_thread: threading.Thread | None = None
        self._last_state_core_sig: tuple[Any, ...] | None = None
        self._last_state_orbit_sig: tuple[Any, ...] | None = None
        self._last_state_write_mono: float = -1e9
        self._last_state_write_ut: float = -1e9

        initial_career = read_sfs_career_snapshot()
        self._latest: TelemetryMessage = TelemetryMessage(
            ts=time.time(),
            connected=False,
            scene="offline",
            career=initial_career,
            vessel=None,
            trail=[],
            trail_unchanged=False,
            error=None,
        )

    def start(self, loop: asyncio.AbstractEventLoop | None = None) -> None:
        if loop is not None:
            self._loop = loop
        if self._thread is not None and self._thread.is_alive():
            return
        self._stop_event.clear()
        self._state_writer_event.clear()
        self._state_writer_thread = threading.Thread(
            target=self._state_writer_loop, daemon=True, name="career-state-writer"
        )
        self._state_writer_thread.start()
        self._thread = threading.Thread(target=self._run_loop, daemon=True, name="krpc-telemetry-v5")
        self._thread.start()

    def stop(self) -> None:
        self._stop_event.set()
        self._state_writer_event.set()
        if self._thread is not None and self._thread.is_alive():
            self._thread.join(timeout=2.5)
        self._thread = None
        if self._state_writer_thread is not None and self._state_writer_thread.is_alive():
            self._state_writer_thread.join(timeout=1.5)
        self._state_writer_thread = None

    def _state_writer_loop(self) -> None:
        """Background coalescing writer for logs/career_state.json off the 10 Hz kRPC hot loop."""
        while not self._stop_event.is_set():
            self._state_writer_event.wait(timeout=1.0)
            self._state_writer_event.clear()
            while True:
                with self._state_writer_lock:
                    payload = self._state_writer_pending
                    self._state_writer_pending = None
                if payload is None:
                    break
                try:
                    write_live_snapshot(payload)
                except Exception:
                    pass

    def _maybe_enqueue_career_state(
        self,
        *,
        tick_mono: float,
        game_ut: float,
        scene: str,
        career: CareerSnapshot,
        vessel_telem: VesselTelemetry | None,
        debris_count: int | None,
    ) -> None:
        contracts_sig = tuple(
            (
                c.title,
                sum(1 for p in c.parameters if isinstance(p, dict) and p.get("completed")),
                len(c.parameters),
            )
            for c in career.active_contracts
        )
        if vessel_telem is not None:
            v_core: tuple[Any, ...] | None = (
                vessel_telem.name,
                vessel_telem.body,
                vessel_telem.situation,
                vessel_telem.crew_count,
            )
            v_orbit: tuple[float, float] | None = (
                round(vessel_telem.apoapsis_m / 1000.0, 0),
                round(vessel_telem.periapsis_m / 1000.0, 0),
            )
        else:
            v_core = None
            v_orbit = None

        core_sig = (
            scene,
            round(career.funds, 0),
            round(career.science, 1),
            round(career.reputation, 1),
            contracts_sig,
            v_core,
        )
        elapsed_wall = tick_mono - self._last_state_write_mono
        ut_jump = abs(game_ut - self._last_state_write_ut)
        should_write = (
            core_sig != self._last_state_core_sig
            or (v_orbit != self._last_state_orbit_sig and elapsed_wall >= 5.0)
            or (ut_jump >= 60.0 and elapsed_wall >= 1.0)
            or elapsed_wall >= 30.0
        )
        if not should_write:
            return

        self._last_state_core_sig = core_sig
        self._last_state_orbit_sig = v_orbit
        self._last_state_write_mono = tick_mono
        self._last_state_write_ut = game_ut

        active_vessel_dict: dict[str, Any] | None = None
        if vessel_telem is not None:
            active_vessel_dict = {
                "name": vessel_telem.name,
                "body": vessel_telem.body,
                "situation": vessel_telem.situation,
                "ap_km": round(vessel_telem.apoapsis_m / 1000.0, 1),
                "pe_km": round(vessel_telem.periapsis_m / 1000.0, 1),
                "crew": vessel_telem.crew_count,
            }

        live_dict: dict[str, Any] = {
            "funds": career.funds,
            "science": career.science,
            "reputation": career.reputation,
            "game_ut": game_ut,
            "scene": scene,
            "active_vessel": active_vessel_dict,
            "active_contracts": [
                {
                    "title": c.title,
                    "done": sum(1 for p in c.parameters if isinstance(p, dict) and p.get("completed")),
                    "total": len(c.parameters),
                }
                for c in career.active_contracts
            ],
            "vessels_total": career.vessels_count,
        }
        if debris_count is not None:
            live_dict["vessels_debris"] = debris_count

        with self._state_writer_lock:
            self._state_writer_pending = live_dict
        self._state_writer_event.set()

    def latest(self) -> TelemetryMessage:
        with self._lock:
            msg = self._latest
        guidance = _read_flight_guidance()
        if guidance != msg.guidance:
            return msg.model_copy(update={"guidance": guidance})
        return msg

    def career(self) -> CareerSnapshot:
        with self._lock:
            if self._latest.connected:
                return self._latest.career
        return read_sfs_career_snapshot()

    def disarm_vessel_krpc(self) -> tuple[bool, str]:
        return disarm_vessel_krpc()

    def subscribe(self) -> asyncio.Queue[dict[str, Any]]:
        q: asyncio.Queue[dict[str, Any]] = asyncio.Queue(maxsize=4)
        with self._lock:
            self._subscribers.add(q)
        return q

    def unsubscribe(self, q: asyncio.Queue[dict[str, Any]]) -> None:
        with self._lock:
            self._subscribers.discard(q)

    def _publish(
        self,
        msg: TelemetryMessage,
        *,
        ws_payload: dict[str, Any] | None = None,
    ) -> None:
        with self._lock:
            self._latest = msg
            loop = self._loop
            subs = list(self._subscribers)
        if loop is None or loop.is_closed() or not subs:
            return
        payload = ws_payload if ws_payload is not None else msg.model_dump()

        def _deliver() -> None:
            for q in subs:
                if q.full():
                    try:
                        q.get_nowait()
                    except asyncio.QueueEmpty:
                        pass
                try:
                    q.put_nowait(payload)
                except asyncio.QueueFull:
                    pass

        try:
            loop.call_soon_threadsafe(_deliver)
        except RuntimeError:
            pass

    def _reset_trail(self) -> None:
        had_data = bool(self._trail) or self._trail_vessel_key is not None or bool(self._cached_trail_list)
        self._trail.clear()
        self._cached_trail_list = []
        self._trail_vessel_key = None
        self._trail_origin = None
        self._trail_t0 = 0.0
        self._last_trail_append = 0.0
        if had_data:
            self._trail_version += 1

    def _run_loop(self) -> None:
        while not self._stop_event.is_set():
            conn = None
            try:
                conn = connect(name="OOPS MC V5", handshake_timeout=1.5)
                self._stream_loop(conn)
            except Exception as exc:
                self._reset_trail()
                self._last_published_trail_version = self._trail_version
                offline_msg = TelemetryMessage(
                    ts=time.time(),
                    connected=False,
                    scene="offline",
                    warp_factor=1,
                    physics_warp=False,
                    career=read_sfs_career_snapshot(),
                    vessel=None,
                    guidance=_read_flight_guidance(),
                    trail=[],
                    trail_unchanged=False,
                    error=f"KSP offline ({type(exc).__name__})",
                )
                self._publish(offline_msg)
                self._stop_event.wait(self._reconnect_backoff_s)
            finally:
                if conn is not None:
                    try:
                        conn.close()
                    except Exception:
                        pass

    def _stream_loop(self, conn: Any) -> None:
        sc = conn.space_center

        # Only subscribe to all-scene streams at top level; rails_warp_factor is
        # unavailable in VAB/SPH/Mission Control and physics_warp_factor is FLIGHT-only.
        s_scene = conn.add_stream(getattr, conn.krpc, "game_scene")
        s_funds = conn.add_stream(getattr, sc, "funds")
        s_sci = conn.add_stream(getattr, sc, "science")
        s_rep = conn.add_stream(getattr, sc, "reputation")
        for st in (s_scene, s_funds, s_sci, s_rep):
            st.rate = 3.0
        s_ut = None
        try:
            s_ut = conn.add_stream(getattr, sc, "ut")
            s_ut.rate = 1.0
        except Exception:
            s_ut = None

        flight_streams: dict[str, Any] = {}
        tracked_vessel_id: int | None = None
        tracked_body_name: str | None = None
        cached_vessel_name = ""
        cached_crew_count = 0
        cached_body_radius = 600000.0
        cached_body_mu = 0.0
        cached_stg_dv: float | None = None
        cached_tot_dv: float | None = None
        cached_local_twr: float | None = None
        cached_resources: list[ResourceLevel] = []
        cached_stored_exps = 0
        last_ker_refresh = -1e9
        last_res_refresh = -1e9
        last_sci_refresh = -1e9
        last_career_refresh = -1e9
        cached_contracts: list[ContractSummary] = []
        cached_vessels_count = 0
        cached_debris_count: int | None = None
        cached_crew_avail = 0
        cached_crew_assigned = 0

        def _clear_flight_streams() -> None:
            nonlocal tracked_vessel_id, tracked_body_name
            nonlocal cached_vessel_name, cached_crew_count, cached_body_radius, cached_body_mu
            nonlocal cached_stg_dv, cached_tot_dv, cached_local_twr
            nonlocal cached_resources, cached_stored_exps
            nonlocal last_ker_refresh, last_res_refresh, last_sci_refresh
            for st in flight_streams.values():
                try:
                    st.remove()
                except Exception:
                    pass
            flight_streams.clear()
            tracked_vessel_id = None
            tracked_body_name = None
            cached_vessel_name = ""
            cached_crew_count = 0
            cached_body_radius = 600000.0
            cached_body_mu = 0.0
            cached_stg_dv = None
            cached_tot_dv = None
            cached_local_twr = None
            cached_resources = []
            cached_stored_exps = 0
            last_ker_refresh = -1e9
            last_res_refresh = -1e9
            last_sci_refresh = -1e9

        try:
            while not self._stop_event.is_set():
                tick_mono = time.monotonic()
                now = time.time()
                scene_obj = s_scene()
                scene = scene_obj.name if scene_obj else "unknown"

                rw = 0
                pw = 0
                if scene in ("space_center", "flight", "tracking_station"):
                    try:
                        rw = int(sc.rails_warp_factor or 0)
                    except Exception:
                        rw = 0
                if scene == "flight":
                    try:
                        pw = int(sc.physics_warp_factor or 0)
                    except Exception:
                        pw = 0
                if pw > 0:
                    physics_warp = True
                    warp_factor = pw + 1
                else:
                    physics_warp = False
                    warp_factor = _RAILS_RATES[min(max(0, rw), len(_RAILS_RATES) - 1)]

                if tick_mono - last_career_refresh >= 5.0:
                    last_career_refresh = tick_mono
                    try:
                        cm = sc.contract_manager
                        live_contracts: list[ContractSummary] = []
                        for c in cm.active_contracts:
                            params = [
                                {"title": str(p.title), "completed": bool(p.completed)}
                                for p in c.parameters
                                if getattr(p, "title", "")
                            ]
                            c_state = c.state.name if hasattr(c.state, "name") else str(c.state)
                            live_contracts.append(
                                ContractSummary(title=str(c.title), state=c_state, parameters=params)
                            )
                        cached_contracts = live_contracts
                    except Exception:
                        pass
                    try:
                        all_vessels = list(sc.vessels)
                        cached_vessels_count = len(all_vessels)
                        cached_debris_count = sum(
                            1
                            for vs in all_vessels
                            if getattr(getattr(vs, "type", None), "name", "").lower() == "debris"
                        )
                        cached_crew_assigned = sum(int(getattr(vs, "crew_count", 0)) for vs in all_vessels)
                    except Exception:
                        pass
                    sfs_fallback = read_sfs_career_snapshot()
                    cached_crew_avail = sfs_fallback.crew_available
                    if cached_crew_assigned == 0 and sfs_fallback.crew_assigned > 0:
                        cached_crew_assigned = sfs_fallback.crew_assigned

                career = CareerSnapshot(
                    source="live",
                    funds=_finite(s_funds(), 0.0),
                    science=_finite(s_sci(), 0.0),
                    reputation=_finite(s_rep(), 0.0),
                    active_contracts=cached_contracts,
                    vessels_count=cached_vessels_count,
                    crew_available=cached_crew_avail,
                    crew_assigned=cached_crew_assigned,
                )

                vessel_telem: VesselTelemetry | None = None
                if scene == "flight":
                    v = sc.active_vessel
                    body = v.orbit.body
                    body_name = str(body.name)
                    vid = getattr(v, "_object_id", id(v))

                    if vid != tracked_vessel_id or body_name != tracked_body_name:
                        _clear_flight_streams()
                        srf = body.reference_frame
                        fl_body = v.flight(srf)
                        fl_surf = v.flight()
                        flight_streams = {
                            "alt": conn.add_stream(getattr, fl_surf, "mean_altitude"),
                            "radar": conn.add_stream(getattr, fl_surf, "surface_altitude"),
                            "vspd": conn.add_stream(getattr, fl_body, "vertical_speed"),
                            "surf_spd": conn.add_stream(getattr, fl_body, "speed"),
                            "orb_spd": conn.add_stream(getattr, v.orbit, "speed"),
                            "ap": conn.add_stream(getattr, v.orbit, "apoapsis_altitude"),
                            "pe": conn.add_stream(getattr, v.orbit, "periapsis_altitude"),
                            "tta": conn.add_stream(getattr, v.orbit, "time_to_apoapsis"),
                            "ttp": conn.add_stream(getattr, v.orbit, "time_to_periapsis"),
                            "inc": conn.add_stream(getattr, v.orbit, "inclination"),
                            "ecc": conn.add_stream(getattr, v.orbit, "eccentricity"),
                            "sit": conn.add_stream(getattr, v, "situation"),
                            "biome": conn.add_stream(getattr, v, "biome"),
                            "met": conn.add_stream(getattr, v, "met"),
                            "stage": conn.add_stream(getattr, v.control, "current_stage"),
                            "thr": conn.add_stream(getattr, v.control, "throttle"),
                            "ctrl_state": conn.add_stream(getattr, v.control, "state"),
                            "pitch": conn.add_stream(getattr, fl_surf, "pitch"),
                            "hdg": conn.add_stream(getattr, fl_surf, "heading"),
                            "roll": conn.add_stream(getattr, fl_surf, "roll"),
                            "lat": conn.add_stream(getattr, fl_surf, "latitude"),
                            "lon": conn.add_stream(getattr, fl_surf, "longitude"),
                            "sig": conn.add_stream(getattr, v.comms, "signal_strength"),
                            "comms": conn.add_stream(getattr, v.comms, "can_communicate"),
                        }
                        for key, st in flight_streams.items():
                            st.rate = 10.0 if key in _FAST_FLIGHT_STREAMS else 3.0
                        tracked_vessel_id = vid
                        tracked_body_name = body_name
                        cached_vessel_name = str(v.name)
                        cached_crew_count = int(getattr(v, "crew_count", 0))
                        cached_body_radius = _finite(body.equatorial_radius, 600000.0)
                        cached_body_mu = _finite(body.gravitational_parameter, 0.0)
                        self._reset_trail()

                    body_radius = cached_body_radius
                    alt_asl = _finite(flight_streams["alt"](), 0.0)
                    alt_agl = _finite(flight_streams["radar"](), 0.0)
                    surf_spd = _finite(flight_streams["surf_spd"](), 0.0)
                    orb_spd = _finite(flight_streams["orb_spd"](), 0.0)
                    vert_spd = _finite(flight_streams["vspd"](), 0.0)
                    ap_m = _finite(flight_streams["ap"](), 0.0)
                    pe_m = _finite(flight_streams["pe"](), 0.0)
                    tta_s = _finite(flight_streams["tta"](), 0.0)
                    ttp_s = _finite(flight_streams["ttp"](), 0.0)
                    inc_deg = math.degrees(_finite(flight_streams["inc"](), 0.0))
                    ecc = _finite(flight_streams["ecc"](), 0.0)
                    met_s = _finite(flight_streams["met"](), 0.0)
                    thr = max(0.0, min(1.0, _finite(flight_streams["thr"](), 0.0)))
                    pitch_deg = _finite(flight_streams["pitch"](), 0.0)
                    hdg_deg = _finite(flight_streams["hdg"](), 0.0)
                    roll_deg = _finite(flight_streams["roll"](), 0.0)
                    lat_deg = _finite(flight_streams["lat"](), 0.0)
                    lon_deg = _finite(flight_streams["lon"](), 0.0)
                    sig_val = _finite(flight_streams["sig"](), 0.0) if flight_streams["comms"]() else 0.0
                    ctrl_obj = flight_streams["ctrl_state"]()
                    ctrl_state = ctrl_obj.name if hasattr(ctrl_obj, "name") else str(ctrl_obj or "")
                    sit_obj = flight_streams["sit"]()
                    sit_name = sit_obj.name if hasattr(sit_obj, "name") else str(sit_obj or "")

                    # Throttled heavy polls (KER dV + TWR at 1 Hz, resources at 2 Hz, science containers at 0.33 Hz)
                    if tick_mono - last_ker_refresh >= 1.0:
                        last_ker_refresh = tick_mono
                        try:
                            cached_vessel_name = str(v.name)
                            cached_crew_count = int(getattr(v, "crew_count", 0))
                        except Exception:
                            pass
                        stg_dv, tot_dv, ker_twr = _read_ker_metrics(conn, v)
                        local_twr: float | None = None
                        try:
                            mass = _finite(v.mass, 0.0)
                            avail_t = _finite(v.available_thrust, 0.0)
                            r_cur = body_radius + max(0.0, alt_asl)
                            if mass > 0.0 and cached_body_mu > 0.0 and r_cur > 0.0:
                                g_local = cached_body_mu / (r_cur * r_cur)
                                local_twr = round(avail_t / (mass * g_local), 3) if g_local > 0.0 else None
                        except Exception:
                            local_twr = None
                        if (local_twr is None or local_twr <= 0.0) and ker_twr is not None and ker_twr > 0.0:
                            local_twr = round(ker_twr, 3)
                        cached_stg_dv = round(stg_dv, 1) if stg_dv is not None else None
                        cached_tot_dv = round(tot_dv, 1) if tot_dv is not None else None
                        cached_local_twr = local_twr

                    if tick_mono - last_res_refresh >= 0.5:
                        last_res_refresh = tick_mono
                        cached_resources = _read_resources(v)

                    if tick_mono - last_sci_refresh >= 3.0:
                        last_sci_refresh = tick_mono
                        cached_stored_exps = _read_stored_experiments(v)

                    # Compute exact current local ENU pose every 10 Hz tick
                    vkey = (vid, body_name)
                    if self._trail_vessel_key != vkey or self._trail_origin is None:
                        self._trail.clear()
                        self._cached_trail_list = []
                        self._trail_vessel_key = vkey
                        self._trail_origin = (lat_deg, lon_deg)
                        self._trail_t0 = now
                        self._last_trail_append = 0.0
                        self._trail_version += 1

                    ox, oy = self._trail_origin
                    tx, ty, tz = _latlon_alt_to_local_rh(lat_deg, lon_deg, alt_asl, ox, oy, body_radius)

                    vessel_telem = VesselTelemetry(
                        name=cached_vessel_name,
                        body=body_name,
                        body_radius_m=body_radius,
                        situation=sit_name,
                        biome=str(flight_streams["biome"]() or ""),
                        met_s=round(met_s, 1),
                        crew_count=cached_crew_count,
                        current_stage=int(flight_streams["stage"]() or 0),
                        alt_asl_m=round(alt_asl, 2),
                        alt_agl_m=round(alt_agl, 2),
                        surf_speed_ms=round(surf_spd, 2),
                        orb_speed_ms=round(orb_spd, 2),
                        vert_speed_ms=round(vert_spd, 2),
                        apoapsis_m=round(ap_m, 2),
                        periapsis_m=round(pe_m, 2),
                        time_to_apoapsis_s=round(tta_s, 1),
                        time_to_periapsis_s=round(ttp_s, 1),
                        inclination_deg=round(inc_deg, 2),
                        eccentricity=round(ecc, 5),
                        stage_dv_ms=cached_stg_dv,
                        total_dv_ms=cached_tot_dv,
                        local_twr=cached_local_twr,
                        throttle=round(thr, 3),
                        pitch_deg=round(pitch_deg, 2),
                        heading_deg=round(hdg_deg, 2),
                        roll_deg=round(roll_deg, 2),
                        signal_strength=round(max(0.0, min(1.0, sig_val)), 4),
                        comm_control_state=ctrl_state,
                        science_stored=cached_stored_exps,
                        lat_deg=round(lat_deg, 6),
                        lon_deg=round(lon_deg, 6),
                        pos_x=tx,
                        pos_y=ty,
                        pos_z=tz,
                        resources=cached_resources,
                    )

                    # Append live 3D trajectory point in local ENU meters when moved enough
                    should_append = not self._trail
                    if not should_append:
                        prev = self._trail[-1]
                        moved = math.sqrt((tx - prev.x) ** 2 + (ty - prev.y) ** 2 + (tz - prev.z) ** 2)
                        if moved >= 2.0 or (now - self._last_trail_append >= 1.5 and surf_spd >= 0.5):
                            should_append = True
                    if should_append:
                        t_pt = round(met_s, 2) if met_s > 0.0 else round(now - self._trail_t0, 2)
                        self._trail.append(
                            TrajectoryPoint(
                                t=t_pt,
                                lat=round(lat_deg, 6),
                                lon=round(lon_deg, 6),
                                alt_asl=round(alt_asl, 2),
                                alt_agl=round(alt_agl, 2),
                                speed=round(surf_spd, 2),
                                pitch=round(pitch_deg, 2),
                                heading=round(hdg_deg, 2),
                                roll=round(roll_deg, 2),
                                throttle=round(thr, 3),
                                x=tx,
                                y=ty,
                                z=tz,
                            )
                        )
                        self._last_trail_append = now
                        self._trail_version += 1
                else:
                    _clear_flight_streams()
                    if self._trail or self._trail_vessel_key is not None:
                        self._reset_trail()

                guidance_status = _read_flight_guidance(now)
                if self._trail_version != self._last_published_trail_version:
                    self._cached_trail_list = list(self._trail)
                    full_msg = TelemetryMessage(
                        ts=now,
                        connected=True,
                        scene=scene,
                        warp_factor=warp_factor,
                        physics_warp=physics_warp,
                        career=career,
                        vessel=vessel_telem,
                        guidance=guidance_status,
                        trail=self._cached_trail_list,
                        trail_unchanged=False,
                        error=None,
                    )
                    self._last_published_trail_version = self._trail_version
                    self._publish(full_msg)
                else:
                    ws_msg = TelemetryMessage(
                        ts=now,
                        connected=True,
                        scene=scene,
                        warp_factor=warp_factor,
                        physics_warp=physics_warp,
                        career=career,
                        vessel=vessel_telem,
                        guidance=guidance_status,
                        trail=[],
                        trail_unchanged=True,
                        error=None,
                    )
                    ws_payload = ws_msg.model_dump()
                    full_msg = ws_msg.model_copy(
                        update={"trail": self._cached_trail_list, "trail_unchanged": False}
                    )
                    self._publish(full_msg, ws_payload=ws_payload)

                game_ut = 0.0
                if s_ut is not None:
                    try:
                        game_ut = _finite(s_ut(), 0.0)
                    except Exception:
                        game_ut = 0.0
                self._maybe_enqueue_career_state(
                    tick_mono=tick_mono,
                    game_ut=game_ut,
                    scene=scene,
                    career=career,
                    vessel_telem=vessel_telem,
                    debris_count=cached_debris_count,
                )

                target_wait = self._poll_interval_s if scene == "flight" else self._idle_poll_interval_s
                elapsed = time.monotonic() - tick_mono
                self._stop_event.wait(max(0.01, target_wait - elapsed))
        finally:
            _clear_flight_streams()
