"""Live kRPC telemetry broker (20 Hz stream fast-loop + independent slow poll thread) for OOPS MC V6."""

from __future__ import annotations

import asyncio
from collections import deque
from dataclasses import dataclass, field
from datetime import datetime
import json
import math
from pathlib import Path
import re
import shutil
import sys
import threading
import time
from typing import Any
from urllib.parse import quote

ROOT = Path(__file__).resolve().parent.parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from fsw.connection import FlightContext, connect
from fsw.log import resolve_mission_dir
from fsw.photo import (
    SCRATCH_PHOTOS_DIR,
    _slug as _photo_slug,
    convert_mission_screenshots_async,
    resolve_photo_run_id,
    take_screenshot,
)
from tools.career_state import write_live_snapshot
from tools.status import SFS_PATH, _parse_sfs_vessels
from tools.studio_server import _latlon_alt_to_local_rh

from .models import (
    CareerSnapshot,
    ContractSummary,
    FlightGuidanceStatus,
    NextOrbitSnapshot,
    PhotoResponse,
    ResourceLevel,
    TelemetryMessage,
    TrajectoryPoint,
    VesselTelemetry,
)
from .photos import archive_staged_photos_async, record_photo_meta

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
_RAILS_WARP_SCENES: frozenset[str] = frozenset(("space_center", "flight", "tracking_station"))

_FAST_FLIGHT_STREAMS: frozenset[str] = frozenset(
    (
        "alt",
        "radar",
        "vspd",
        "surf_spd",
        "orb_spd",
        "pitch",
        "hdg",
        "roll",
        "lat",
        "lon",
        "thr",
        "pos_inertial",
        "vel_inertial",
        "rot_inertial",
        "body_rot",
        "ta",
        "ma",
    )
)
_MEDIUM_FLIGHT_STREAMS: frozenset[str] = frozenset(
    ("body", "ap", "pe", "tta", "ttp", "sma", "ecc", "inc", "lan", "argp", "met")
)
_LOW_FLIGHT_STREAMS: frozenset[str] = frozenset(("vname", "crew"))

_PHOTO_LOCK = threading.Lock()
_PHOTO_SEQ = 0


class PhotoUnavailableError(RuntimeError):
    """Raised when live KSP photo capture is unavailable (offline or non-flight scene)."""


@dataclass(frozen=True)
class _SlowCareerSnapshot:
    active_contracts: list[ContractSummary] = field(default_factory=list)
    vessels_count: int = 0
    debris_count: int | None = None
    crew_available: int = 0
    crew_assigned: int = 0
    offline_career: CareerSnapshot = field(default_factory=CareerSnapshot)


@dataclass(frozen=True)
class _SlowVesselSnapshot:
    vessel_name: str
    body_name: str
    stage_dv_ms: float | None = None
    total_dv_ms: float | None = None
    local_twr: float | None = None
    resources: list[ResourceLevel] = field(default_factory=list)
    science_stored: int = 0
    next_orbit: NextOrbitSnapshot | None = None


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


def _vec3(raw: Any, *, ndigits: int = 2) -> list[float]:
    if not isinstance(raw, (tuple, list)) or len(raw) < 3:
        return [0.0, 0.0, 0.0]
    return [
        round(_finite(raw[0], 0.0), ndigits),
        round(_finite(raw[1], 0.0), ndigits),
        round(_finite(raw[2], 0.0), ndigits),
    ]


def _quat4(raw: Any, *, ndigits: int = 6) -> list[float]:
    if not isinstance(raw, (tuple, list)) or len(raw) < 4:
        return [0.0, 0.0, 0.0, 1.0]
    return [
        round(_finite(raw[0], 0.0), ndigits),
        round(_finite(raw[1], 0.0), ndigits),
        round(_finite(raw[2], 0.0), ndigits),
        round(_finite(raw[3], 1.0), ndigits),
    ]


def _remove_stream(stream: Any) -> None:
    if stream is None:
        return
    try:
        stream.remove()
    except Exception:
        pass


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


def _read_next_orbit(orb: Any) -> NextOrbitSnapshot | None:
    """Read upcoming SOI patch snapshot on the slow thread (returns None when no SOI transition)."""
    try:
        nxt = getattr(orb, "next_orbit", None)
        if nxt is None:
            return None
        t_soi = _finite_opt(getattr(orb, "time_to_soi_change", None))
        if t_soi is None or t_soi < 0.0:
            return None
        nxt_body = getattr(nxt, "body", None)
        body_name = str(getattr(nxt_body, "name", "") or "")
        if not body_name:
            return None
        pe_m = round(_finite(getattr(nxt, "periapsis_altitude", 0.0), 0.0), 2)
        ecc = _finite(getattr(nxt, "eccentricity", 0.0), 0.0)
        ap_raw = _finite_opt(getattr(nxt, "apoapsis_altitude", None))
        ap_m = round(ap_raw, 2) if (ap_raw is not None and ecc < 1.0) else None
        inc_deg = round(math.degrees(_finite(getattr(nxt, "inclination", 0.0), 0.0)), 4)
        return NextOrbitSnapshot(
            body=body_name,
            pe_m=pe_m,
            ap_m=ap_m,
            time_to_soi_s=round(t_soi, 2),
            inc_deg=inc_deg,
        )
    except Exception:
        return None


def _read_local_twr(vessel: Any, body: Any, ker_twr: float | None) -> float | None:
    """Compute local thrust-to-weight ratio on the slow thread with KER fallback."""
    local_twr: float | None = None
    try:
        mass = _finite(vessel.mass, 0.0)
        avail_t = _finite(vessel.available_thrust, 0.0)
        body_radius = _finite(body.equatorial_radius, 600000.0)
        body_mu = _finite(body.gravitational_parameter, 0.0)
        alt_asl = _finite(vessel.flight().mean_altitude, 0.0)
        r_cur = body_radius + max(0.0, alt_asl)
        if mass > 0.0 and body_mu > 0.0 and r_cur > 0.0:
            g_local = body_mu / (r_cur * r_cur)
            local_twr = round(avail_t / (mass * g_local), 3) if g_local > 0.0 else None
    except Exception:
        local_twr = None
    if (local_twr is None or local_twr <= 0.0) and ker_twr is not None and ker_twr > 0.0:
        local_twr = round(ker_twr, 3)
    return local_twr


def capture_photo_krpc(
    *,
    label: str | None = None,
    hide_ui: bool = True,
    scale: int = 1,
    active_run_id: str | None = None,
    active_mission_dir: Path | None = None,
    defer_convert: bool = True,
    vessel_meta: dict[str, Any] | None = None,
) -> PhotoResponse:
    """Capture a live HUD-free KSP screenshot via a short-lived kRPC connection.

    By default (`defer_convert=True`), stages the raw PNG in `oops_tmp/` without running
    CPU-heavy WebP encoding mid-flight; archiving runs on mission exit, scene idle, or explicit request.
    """
    global _PHOTO_SEQ
    clean_label = (label or "").strip() or "manual"
    eff_scale = max(1, min(4, int(scale)))
    norm_run_id = resolve_photo_run_id(active_run_id, use_env=False) if active_run_id else None
    if norm_run_id:
        eff_mission_dir: Path | None = (
            Path(active_mission_dir).resolve()
            if active_mission_dir is not None
            else resolve_mission_dir(use_env=False)
        )
        dest_base = eff_mission_dir / "screenshots"
        photo_dir_rel = norm_run_id
    else:
        eff_mission_dir = None
        dest_base = SCRATCH_PHOTOS_DIR
        photo_dir_rel = datetime.now().strftime("%Y%m%d")

    with _PHOTO_LOCK:
        conn = None
        try:
            try:
                conn = connect(name="OOPS MC V6 Photo", handshake_timeout=1.5)
            except Exception as exc:
                raise PhotoUnavailableError(
                    f"kRPC offline ({type(exc).__name__}: {exc})."
                ) from exc

            ctx = FlightContext(conn)
            try:
                scene = ctx.scene
            except Exception as exc:
                raise PhotoUnavailableError(
                    f"kRPC scene unavailable ({type(exc).__name__}: {exc})."
                ) from exc
            if scene != "flight":
                raise PhotoUnavailableError(
                    f"Live photo capture requires 'flight' scene (currently '{scene}')."
                )

            _PHOTO_SEQ += 1
            seq = _PHOTO_SEQ
            stamp = datetime.now().strftime("%H%M%S")
            fname = f"manual_{stamp}_{seq:02d}_{_photo_slug(clean_label)}.png"
            raw_png = take_screenshot(
                ctx,
                photo_dir_rel,
                seq,
                clean_label,
                hide_ui=hide_ui,
                scale=eff_scale,
                filename=fname,
                use_env_run_id=False,
            )
        finally:
            if conn is not None:
                try:
                    conn.close()
                except Exception:
                    pass

    if raw_png is None:
        raise RuntimeError(f"KSP screenshot capture failed for label '{clean_label}'.")

    ext = ".webp" if shutil.which("ffmpeg") else ".png"
    archived_name = f"{raw_png.stem}{ext}"
    archived_abs = dest_base / photo_dir_rel / archived_name
    try:
        rel_path = archived_abs.relative_to(ROOT).as_posix()
    except ValueError:
        if eff_mission_dir is not None:
            if eff_mission_dir.parent.name == "missions":
                rel_path = f"missions/{eff_mission_dir.name}/screenshots/{photo_dir_rel}/{archived_name}"
            else:
                rel_path = f"{eff_mission_dir.name}/screenshots/{photo_dir_rel}/{archived_name}"
        else:
            rel_path = f"scratch/photos/{photo_dir_rel}/{archived_name}"

    staged_rel = f"oops_tmp/{photo_dir_rel}/{raw_png.name}"
    meta = vessel_meta or {}
    mission_dir_rel: str | None = None
    if eff_mission_dir is not None:
        try:
            mission_dir_rel = eff_mission_dir.relative_to(ROOT).as_posix()
        except ValueError:
            mission_dir_rel = str(eff_mission_dir)
    record_photo_meta(
        photo_dir_rel,
        raw_png.stem,
        label=clean_label,
        source="manual",
        scope="mission" if norm_run_id else "scratch",
        run_id=norm_run_id,
        mission=eff_mission_dir.name if eff_mission_dir is not None else None,
        mission_dir=mission_dir_rel,
        archive_path=rel_path,
        hide_ui=hide_ui,
        scale=eff_scale,
        body=meta.get("body"),
        alt_m=meta.get("alt_m"),
        speed_ms=meta.get("speed_ms"),
        met_s=meta.get("met_s"),
        phase=meta.get("phase"),
    )

    if not defer_convert:
        convert_mission_screenshots_async(
            [raw_png],
            photo_dir_rel,
            use_env_run_id=False,
            base_dir=dest_base,
        )
        return PhotoResponse(
            ok=True,
            detail=f"Captured {archived_name} -> {rel_path}",
            label=clean_label,
            run_id=norm_run_id,
            filename=archived_name,
            path=rel_path,
            staging_path=str(raw_png),
            staged_rel_path=staged_rel,
            file_url=f"/api/photos/file?path={quote(staged_rel, safe='/')}",
            status="converting",
            converting=True,
        )

    return PhotoResponse(
        ok=True,
        detail=f"Staged {raw_png.name} (WebP deferred until post-flight)",
        label=clean_label,
        run_id=norm_run_id,
        filename=raw_png.name,
        path=rel_path,
        staging_path=str(raw_png),
        staged_rel_path=staged_rel,
        file_url=f"/api/photos/file?path={quote(staged_rel, safe='/')}",
        status="staged_png",
        converting=False,
    )


def disarm_vessel_krpc() -> tuple[bool, str]:
    """Independent kRPC emergency disarm: cut throttle, stop warp, disable ALL MechJeb autopilots."""
    conn = None
    try:
        conn = connect(name="OOPS MC V6 Safe", handshake_timeout=1.5)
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
    """Dual-connection kRPC broker: 20 Hz stream-only fast loop + independent slow-poll thread."""

    def __init__(
        self,
        *,
        poll_interval_s: float = 0.05,
        idle_poll_interval_s: float = 0.50,
        slow_poll_interval_s: float = 0.50,
        reconnect_backoff_s: float = 2.0,
    ) -> None:
        self._poll_interval_s = poll_interval_s
        self._idle_poll_interval_s = idle_poll_interval_s
        self._slow_poll_interval_s = slow_poll_interval_s
        self._reconnect_backoff_s = reconnect_backoff_s
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None
        self._slow_thread: threading.Thread | None = None
        self._slow_wake_event = threading.Event()

        self._lock = threading.Lock()
        self._loop: asyncio.AbstractEventLoop | None = None
        self._subscribers: set[asyncio.Queue[dict[str, Any]]] = set()

        self._trail: deque[TrajectoryPoint] = deque(maxlen=600)
        self._cached_trail_list: list[TrajectoryPoint] = []
        self._pending_trail_delta: list[TrajectoryPoint] = []
        self._pending_trail_reset: bool = False
        self._trail_seq: int = 0
        self._trail_vessel_key: tuple[int, str] | None = None
        self._trail_origin: tuple[float, float] | None = None
        self._trail_t0: float = 0.0
        self._last_trail_append: float = 0.0

        initial_career = read_sfs_career_snapshot()
        self._slow_lock = threading.Lock()
        self._slow_career: _SlowCareerSnapshot = _SlowCareerSnapshot(
            active_contracts=list(initial_career.active_contracts),
            vessels_count=initial_career.vessels_count,
            debris_count=None,
            crew_available=initial_career.crew_available,
            crew_assigned=initial_career.crew_assigned,
            offline_career=initial_career,
        )
        self._slow_vessel: _SlowVesselSnapshot | None = None

        self._state_writer_event = threading.Event()
        self._state_writer_lock = threading.Lock()
        self._state_writer_pending: dict[str, Any] | None = None
        self._state_writer_thread: threading.Thread | None = None
        self._last_state_core_sig: tuple[Any, ...] | None = None
        self._last_state_orbit_sig: tuple[Any, ...] | None = None
        self._last_state_write_mono: float = -1e9
        self._last_state_write_ut: float = -1e9

        self._latest: TelemetryMessage = TelemetryMessage(
            ts=time.time(),
            ut=0.0,
            connected=False,
            scene="offline",
            warp_factor=1,
            rails_warp=0,
            physics_warp=False,
            physics_warp_factor=0,
            career=initial_career,
            vessel=None,
            trail=[],
            trail_delta=[],
            trail_seq=0,
            trail_reset=False,
            trail_unchanged=False,
            error=None,
        )

    def start(self, loop: asyncio.AbstractEventLoop | None = None) -> None:
        if loop is not None:
            self._loop = loop
        if self._thread is not None and self._thread.is_alive():
            return
        self._stop_event.clear()
        self._slow_wake_event.clear()
        self._state_writer_event.clear()
        self._state_writer_thread = threading.Thread(
            target=self._state_writer_loop, daemon=True, name="career-state-writer"
        )
        self._state_writer_thread.start()
        self._slow_thread = threading.Thread(
            target=self._slow_run_loop, daemon=True, name="krpc-telemetry-slow"
        )
        self._slow_thread.start()
        self._thread = threading.Thread(
            target=self._run_loop, daemon=True, name="krpc-telemetry-fast"
        )
        self._thread.start()

    def stop(self) -> None:
        self._stop_event.set()
        self._slow_wake_event.set()
        self._state_writer_event.set()
        deadline = time.monotonic() + 2.5
        for attr in ("_thread", "_slow_thread", "_state_writer_thread"):
            thr = getattr(self, attr, None)
            if thr is not None and thr.is_alive():
                thr.join(timeout=max(0.1, deadline - time.monotonic()))
            setattr(self, attr, None)

    def _state_writer_loop(self) -> None:
        """Background coalescing writer for logs/career_state.json off the 20 Hz kRPC hot loop."""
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

    def _get_slow_snapshots(self) -> tuple[_SlowCareerSnapshot, _SlowVesselSnapshot | None]:
        with self._slow_lock:
            return self._slow_career, self._slow_vessel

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

    def take_photo_krpc(
        self,
        *,
        label: str | None = None,
        hide_ui: bool = True,
        scale: int = 1,
        active_run_id: str | None = None,
        active_mission_dir: Path | None = None,
        defer_convert: bool = True,
    ) -> PhotoResponse:
        snap = self.latest()
        vessel_meta: dict[str, Any] = {}
        if snap.vessel is not None:
            v = snap.vessel
            vessel_meta = {
                "body": v.body,
                "alt_m": v.alt_asl_m,
                "speed_ms": v.orb_speed_ms if v.situation in ("orbiting", "escaping") else v.surf_speed_ms,
                "met_s": v.met_s,
                "phase": snap.guidance.phase if snap.guidance is not None else v.situation,
            }
        return capture_photo_krpc(
            label=label,
            hide_ui=hide_ui,
            scale=scale,
            active_run_id=active_run_id,
            active_mission_dir=active_mission_dir,
            defer_convert=defer_convert,
            vessel_meta=vessel_meta,
        )

    def subscribe(self) -> asyncio.Queue[dict[str, Any]]:
        q: asyncio.Queue[dict[str, Any]] = asyncio.Queue(maxsize=16)
        with self._lock:
            self._subscribers.add(q)
        return q

    def subscribe_with_snapshot(self) -> tuple[asyncio.Queue[dict[str, Any]], dict[str, Any]]:
        """Atomically register a WS subscriber and capture the full-trail initial snapshot."""
        q: asyncio.Queue[dict[str, Any]] = asyncio.Queue(maxsize=16)
        with self._lock:
            self._subscribers.add(q)
            msg = self._latest
        guidance = _read_flight_guidance()
        snap = msg.model_copy(
            update={
                "guidance": guidance,
                "trail_delta": [],
                "trail_reset": True,
                "trail_unchanged": False,
            }
        )
        return q, snap.model_dump()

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
            full_trail_dump: list[dict[str, Any]] | None = None
            for q in subs:
                to_send = payload
                if q.full():
                    drained: list[dict[str, Any]] = []
                    while True:
                        try:
                            drained.append(q.get_nowait())
                        except asyncio.QueueEmpty:
                            break
                    if drained and not payload.get("trail_reset"):
                        if any(item.get("trail_reset") for item in drained):
                            if full_trail_dump is None:
                                full_trail_dump = [p.model_dump() for p in msg.trail]
                            to_send = {
                                **payload,
                                "trail": full_trail_dump,
                                "trail_delta": [],
                                "trail_reset": True,
                                "trail_unchanged": False,
                            }
                        else:
                            acc_delta: list[dict[str, Any]] = []
                            for item in drained:
                                item_delta = item.get("trail_delta")
                                if item_delta:
                                    acc_delta.extend(item_delta)
                            cur_delta = payload.get("trail_delta") or []
                            if acc_delta:
                                merged = [*acc_delta, *cur_delta][-600:]
                                to_send = {
                                    **payload,
                                    "trail_delta": merged,
                                    "trail_unchanged": False,
                                }
                try:
                    q.put_nowait(to_send)
                except asyncio.QueueFull:
                    pass

        try:
            loop.call_soon_threadsafe(_deliver)
        except RuntimeError:
            pass

    def _reset_trail(self) -> None:
        had_data = (
            bool(self._trail)
            or self._trail_vessel_key is not None
            or bool(self._cached_trail_list)
            or bool(self._pending_trail_delta)
        )
        self._trail.clear()
        self._cached_trail_list = []
        self._pending_trail_delta.clear()
        self._trail_vessel_key = None
        self._trail_origin = None
        self._trail_t0 = 0.0
        self._last_trail_append = 0.0
        if had_data:
            self._trail_seq += 1
            self._pending_trail_reset = True

    def _publish_frame(
        self,
        *,
        ts: float,
        ut: float,
        connected: bool,
        scene: str,
        warp_factor: int,
        rails_warp: int,
        physics_warp: bool,
        physics_warp_factor: int,
        career: CareerSnapshot,
        vessel: VesselTelemetry | None,
        guidance: FlightGuidanceStatus | None,
        error: str | None = None,
    ) -> None:
        """Build latest full snapshot + incremental WS delta frame and fan out to subscribers."""
        if self._pending_trail_reset:
            self._cached_trail_list = list(self._trail)
            self._pending_trail_delta.clear()
            self._pending_trail_reset = False
            ws_msg = TelemetryMessage(
                ts=ts,
                ut=ut,
                connected=connected,
                scene=scene,
                warp_factor=warp_factor,
                rails_warp=rails_warp,
                physics_warp=physics_warp,
                physics_warp_factor=physics_warp_factor,
                career=career,
                vessel=vessel,
                guidance=guidance,
                trail=self._cached_trail_list,
                trail_delta=[],
                trail_seq=self._trail_seq,
                trail_reset=True,
                trail_unchanged=False,
                error=error,
            )
            ws_payload = ws_msg.model_dump()
            full_msg = ws_msg.model_copy(update={"trail_reset": False})
            self._publish(full_msg, ws_payload=ws_payload)
            return

        if self._pending_trail_delta:
            delta = list(self._pending_trail_delta)
            self._pending_trail_delta.clear()
            self._cached_trail_list = list(self._trail)
            ws_msg = TelemetryMessage(
                ts=ts,
                ut=ut,
                connected=connected,
                scene=scene,
                warp_factor=warp_factor,
                rails_warp=rails_warp,
                physics_warp=physics_warp,
                physics_warp_factor=physics_warp_factor,
                career=career,
                vessel=vessel,
                guidance=guidance,
                trail=[],
                trail_delta=delta,
                trail_seq=self._trail_seq,
                trail_reset=False,
                trail_unchanged=False,
                error=error,
            )
            ws_payload = ws_msg.model_dump()
            full_msg = ws_msg.model_copy(
                update={"trail": self._cached_trail_list, "trail_delta": []}
            )
            self._publish(full_msg, ws_payload=ws_payload)
            return

        ws_msg = TelemetryMessage(
            ts=ts,
            ut=ut,
            connected=connected,
            scene=scene,
            warp_factor=warp_factor,
            rails_warp=rails_warp,
            physics_warp=physics_warp,
            physics_warp_factor=physics_warp_factor,
            career=career,
            vessel=vessel,
            guidance=guidance,
            trail=[],
            trail_delta=[],
            trail_seq=self._trail_seq,
            trail_reset=False,
            trail_unchanged=True,
            error=error,
        )
        ws_payload = ws_msg.model_dump()
        full_msg = ws_msg.model_copy(
            update={"trail": self._cached_trail_list, "trail_unchanged": False}
        )
        self._publish(full_msg, ws_payload=ws_payload)

    def _slow_run_loop(self) -> None:
        """Dedicated slow-poll thread with its own kRPC connection (never stalls the fast loop)."""
        last_offline_sfs = -1e9
        while not self._stop_event.is_set():
            conn = None
            try:
                conn = connect(name="OOPS MC V6 Slow", handshake_timeout=1.5)
                self._slow_poll_loop(conn)
            except Exception:
                now_mono = time.monotonic()
                if now_mono - last_offline_sfs >= 5.0:
                    last_offline_sfs = now_mono
                    sfs_snap = read_sfs_career_snapshot()
                    with self._slow_lock:
                        self._slow_career = _SlowCareerSnapshot(
                            active_contracts=list(sfs_snap.active_contracts),
                            vessels_count=sfs_snap.vessels_count,
                            debris_count=self._slow_career.debris_count,
                            crew_available=sfs_snap.crew_available,
                            crew_assigned=sfs_snap.crew_assigned,
                            offline_career=sfs_snap,
                        )
                        self._slow_vessel = None
                else:
                    with self._slow_lock:
                        self._slow_vessel = None
                self._stop_event.wait(self._reconnect_backoff_s)
            finally:
                if conn is not None:
                    try:
                        conn.close()
                    except Exception:
                        pass

    def _slow_poll_loop(self, conn: Any) -> None:
        """Poll heavy/blocking kRPC & SFS queries on the background connection and swap under lock."""
        sc = conn.space_center
        last_career_refresh = -1e9
        last_ker_refresh = -1e9
        last_res_refresh = -1e9
        last_sci_refresh = -1e9
        last_next_orb_refresh = -1e9
        prev_scene = ""
        tracked_key: tuple[str, str] | None = None

        cached_contracts: list[ContractSummary] = []
        cached_vessels_count = 0
        cached_debris_count: int | None = None
        cached_crew_avail = 0
        cached_crew_assigned = 0
        cached_offline = read_sfs_career_snapshot()

        cached_stg_dv: float | None = None
        cached_tot_dv: float | None = None
        cached_local_twr: float | None = None
        cached_resources: list[ResourceLevel] = []
        cached_stored_exps = 0
        cached_next_orbit: NextOrbitSnapshot | None = None
        woken = True

        while not self._stop_event.is_set():
            tick_mono = time.monotonic()
            scene_obj = conn.krpc.game_scene
            scene = scene_obj.name if scene_obj else "unknown"
            scene_changed = scene != prev_scene
            prev_scene = scene

            if scene_changed or (tick_mono - last_career_refresh >= 5.0):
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
                cached_offline = read_sfs_career_snapshot()
                cached_crew_avail = cached_offline.crew_available
                if cached_crew_assigned == 0 and cached_offline.crew_assigned > 0:
                    cached_crew_assigned = cached_offline.crew_assigned

                with self._slow_lock:
                    self._slow_career = _SlowCareerSnapshot(
                        active_contracts=list(cached_contracts),
                        vessels_count=cached_vessels_count,
                        debris_count=cached_debris_count,
                        crew_available=cached_crew_avail,
                        crew_assigned=cached_crew_assigned,
                        offline_career=cached_offline,
                    )

            if scene == "flight":
                try:
                    v = sc.active_vessel
                except Exception:
                    v = None
                if v is None:
                    tracked_key = None
                    with self._slow_lock:
                        self._slow_vessel = None
                else:
                    try:
                        orb = v.orbit
                        body = orb.body
                        v_name = str(v.name)
                        b_name = str(body.name)
                    except Exception:
                        v_name = ""
                        b_name = ""
                        orb = None
                        body = None

                    if v_name and b_name and orb is not None and body is not None:
                        vkey = (v_name, b_name)
                        if vkey != tracked_key:
                            tracked_key = vkey
                            cached_stg_dv = None
                            cached_tot_dv = None
                            cached_local_twr = None
                            cached_resources = []
                            cached_stored_exps = 0
                            cached_next_orbit = None
                            last_ker_refresh = -1e9
                            last_res_refresh = -1e9
                            last_sci_refresh = -1e9
                            last_next_orb_refresh = -1e9

                        updated = False
                        if tick_mono - last_res_refresh >= 0.5:
                            last_res_refresh = tick_mono
                            cached_resources = _read_resources(v)
                            updated = True

                        if woken or (tick_mono - last_next_orb_refresh >= 0.5):
                            last_next_orb_refresh = tick_mono
                            cached_next_orbit = _read_next_orbit(orb)
                            updated = True

                        if tick_mono - last_ker_refresh >= 1.0:
                            last_ker_refresh = tick_mono
                            stg_dv, tot_dv, ker_twr = _read_ker_metrics(conn, v)
                            cached_stg_dv = round(stg_dv, 1) if stg_dv is not None else None
                            cached_tot_dv = round(tot_dv, 1) if tot_dv is not None else None
                            cached_local_twr = _read_local_twr(v, body, ker_twr)
                            updated = True

                        if tick_mono - last_sci_refresh >= 3.0:
                            last_sci_refresh = tick_mono
                            cached_stored_exps = _read_stored_experiments(v)
                            updated = True

                        if updated:
                            with self._slow_lock:
                                self._slow_vessel = _SlowVesselSnapshot(
                                    vessel_name=v_name,
                                    body_name=b_name,
                                    stage_dv_ms=cached_stg_dv,
                                    total_dv_ms=cached_tot_dv,
                                    local_twr=cached_local_twr,
                                    resources=list(cached_resources),
                                    science_stored=cached_stored_exps,
                                    next_orbit=cached_next_orbit,
                                )
            else:
                if tracked_key is not None:
                    tracked_key = None
                    with self._slow_lock:
                        self._slow_vessel = None

            wait_s = min(0.25, self._slow_poll_interval_s) if scene == "flight" else max(0.5, self._slow_poll_interval_s)
            elapsed = time.monotonic() - tick_mono
            woken = self._slow_wake_event.wait(timeout=max(0.05, wait_s - elapsed))
            if woken:
                self._slow_wake_event.clear()

    def _run_loop(self) -> None:
        while not self._stop_event.is_set():
            conn = None
            try:
                conn = connect(name="OOPS MC V6 Fast", handshake_timeout=1.5)
                self._stream_loop(conn)
            except Exception as exc:
                self._reset_trail()
                slow_career, _ = self._get_slow_snapshots()
                self._publish_frame(
                    ts=time.time(),
                    ut=0.0,
                    connected=False,
                    scene="offline",
                    warp_factor=1,
                    rails_warp=0,
                    physics_warp=False,
                    physics_warp_factor=0,
                    career=slow_career.offline_career,
                    vessel=None,
                    guidance=_read_flight_guidance(),
                    error=f"KSP offline ({type(exc).__name__})",
                )
                self._stop_event.wait(self._reconnect_backoff_s)
            finally:
                if conn is not None:
                    try:
                        conn.close()
                    except Exception:
                        pass

    def _stream_loop(self, conn: Any) -> None:
        sc = conn.space_center

        # Top-level all-scene streams (never make blocking inline RPCs inside the 20 Hz tick loop).
        s_scene = conn.add_stream(getattr, conn.krpc, "game_scene")
        s_scene.rate = 5.0
        s_funds = conn.add_stream(getattr, sc, "funds")
        s_sci = conn.add_stream(getattr, sc, "science")
        s_rep = conn.add_stream(getattr, sc, "reputation")
        for st in (s_funds, s_sci, s_rep):
            st.rate = 2.0
        s_ut = None
        try:
            s_ut = conn.add_stream(getattr, sc, "ut")
            s_ut.rate = 20.0
        except Exception:
            s_ut = None

        # Scene-scoped warp & active-vessel streams (added/removed strictly on scene transitions).
        s_rails_warp: Any = None
        s_physics_warp: Any = None
        s_active_vessel: Any = None

        flight_streams: dict[str, Any] = {}
        tracked_vessel_id: int | None = None
        tracked_body_id: int | None = None
        tracked_body_name: str = ""
        cached_vessel_name = ""
        cached_crew_count = 0
        cached_body_radius = 600000.0
        prev_scene = ""
        prev_has_soi = False

        def _clear_flight_streams() -> None:
            nonlocal tracked_vessel_id, tracked_body_id, tracked_body_name
            nonlocal cached_vessel_name, cached_crew_count, cached_body_radius, prev_has_soi
            for st in flight_streams.values():
                _remove_stream(st)
            flight_streams.clear()
            tracked_vessel_id = None
            tracked_body_id = None
            tracked_body_name = ""
            cached_vessel_name = ""
            cached_crew_count = 0
            cached_body_radius = 600000.0
            prev_has_soi = False

        def _clear_scene_streams() -> None:
            nonlocal s_rails_warp, s_physics_warp, s_active_vessel
            _remove_stream(s_rails_warp)
            _remove_stream(s_physics_warp)
            _remove_stream(s_active_vessel)
            s_rails_warp = None
            s_physics_warp = None
            s_active_vessel = None

        try:
            while not self._stop_event.is_set():
                tick_mono = time.monotonic()
                now = time.time()
                scene_obj = s_scene()
                scene = scene_obj.name if scene_obj else "unknown"
                if scene != prev_scene:
                    was_flight = prev_scene == "flight"
                    prev_scene = scene
                    self._slow_wake_event.set()
                    if was_flight and scene != "flight":
                        # Archive deferred free-flight scratch PNGs once KSP leaves flight scene
                        archive_staged_photos_async(scope="scratch")

                # Manage scene-scoped rails_warp_factor stream (valid in space_center/flight/tracking_station).
                if scene in _RAILS_WARP_SCENES:
                    if s_rails_warp is None:
                        try:
                            s_rails_warp = conn.add_stream(getattr, sc, "rails_warp_factor")
                            s_rails_warp.rate = 10.0
                        except Exception:
                            s_rails_warp = None
                elif s_rails_warp is not None:
                    _remove_stream(s_rails_warp)
                    s_rails_warp = None

                # Manage flight-scoped physics_warp_factor & active_vessel streams.
                if scene == "flight":
                    if s_physics_warp is None:
                        try:
                            s_physics_warp = conn.add_stream(getattr, sc, "physics_warp_factor")
                            s_physics_warp.rate = 10.0
                        except Exception:
                            s_physics_warp = None
                    if s_active_vessel is None:
                        try:
                            s_active_vessel = conn.add_stream(getattr, sc, "active_vessel")
                            s_active_vessel.rate = 5.0
                        except Exception:
                            s_active_vessel = None
                else:
                    if s_physics_warp is not None:
                        _remove_stream(s_physics_warp)
                        s_physics_warp = None
                    if s_active_vessel is not None:
                        _remove_stream(s_active_vessel)
                        s_active_vessel = None

                rw = 0
                pw = 0
                if s_rails_warp is not None:
                    try:
                        rw = max(0, int(s_rails_warp() or 0))
                    except Exception:
                        _remove_stream(s_rails_warp)
                        s_rails_warp = None
                        rw = 0
                if s_physics_warp is not None:
                    try:
                        pw = max(0, int(s_physics_warp() or 0))
                    except Exception:
                        _remove_stream(s_physics_warp)
                        s_physics_warp = None
                        pw = 0

                if pw > 0:
                    physics_warp = True
                    warp_factor = pw + 1
                else:
                    physics_warp = False
                    warp_factor = _RAILS_RATES[min(rw, len(_RAILS_RATES) - 1)]

                game_ut = 0.0
                if s_ut is not None:
                    try:
                        game_ut = _finite(s_ut(), 0.0)
                    except Exception:
                        game_ut = 0.0

                slow_career, slow_vessel = self._get_slow_snapshots()
                career = CareerSnapshot(
                    source="live",
                    funds=_finite(s_funds(), 0.0),
                    science=_finite(s_sci(), 0.0),
                    reputation=_finite(s_rep(), 0.0),
                    active_contracts=list(slow_career.active_contracts),
                    vessels_count=slow_career.vessels_count,
                    crew_available=slow_career.crew_available,
                    crew_assigned=slow_career.crew_assigned,
                )

                vessel_telem: VesselTelemetry | None = None
                if scene == "flight":
                    v = None
                    if s_active_vessel is not None:
                        try:
                            v = s_active_vessel()
                        except Exception:
                            _remove_stream(s_active_vessel)
                            s_active_vessel = None
                            v = None
                    if v is None:
                        _clear_flight_streams()
                        if self._trail or self._trail_vessel_key is not None:
                            self._reset_trail()
                    else:
                        vid = getattr(v, "_object_id", id(v))
                        needs_setup = vid != tracked_vessel_id or "body" not in flight_streams
                        if not needs_setup:
                            try:
                                cur_body = flight_streams["body"]()
                            except Exception:
                                cur_body = None
                                needs_setup = True
                            if cur_body is None:
                                needs_setup = True
                            else:
                                cur_body_id = getattr(cur_body, "_object_id", id(cur_body))
                                if cur_body_id != tracked_body_id:
                                    needs_setup = True

                        if needs_setup:
                            try:
                                _clear_flight_streams()
                                orb = v.orbit
                                body = orb.body
                                body_id = getattr(body, "_object_id", id(body))
                                body_name = str(body.name)
                                srf = body.reference_frame
                                non_rot = body.non_rotating_reference_frame
                                fl_body = v.flight(srf)
                                fl_surf = v.flight()
                                flight_streams = {
                                    "body": conn.add_stream(getattr, orb, "body"),
                                    "alt": conn.add_stream(getattr, fl_surf, "mean_altitude"),
                                    "radar": conn.add_stream(getattr, fl_surf, "surface_altitude"),
                                    "vspd": conn.add_stream(getattr, fl_body, "vertical_speed"),
                                    "surf_spd": conn.add_stream(getattr, fl_body, "speed"),
                                    "orb_spd": conn.add_stream(getattr, orb, "speed"),
                                    "ap": conn.add_stream(getattr, orb, "apoapsis_altitude"),
                                    "pe": conn.add_stream(getattr, orb, "periapsis_altitude"),
                                    "tta": conn.add_stream(getattr, orb, "time_to_apoapsis"),
                                    "ttp": conn.add_stream(getattr, orb, "time_to_periapsis"),
                                    "sma": conn.add_stream(getattr, orb, "semi_major_axis"),
                                    "ecc": conn.add_stream(getattr, orb, "eccentricity"),
                                    "inc": conn.add_stream(getattr, orb, "inclination"),
                                    "lan": conn.add_stream(getattr, orb, "longitude_of_ascending_node"),
                                    "argp": conn.add_stream(getattr, orb, "argument_of_periapsis"),
                                    "ta": conn.add_stream(getattr, orb, "true_anomaly"),
                                    "ma": conn.add_stream(getattr, orb, "mean_anomaly"),
                                    "t_soi": conn.add_stream(getattr, orb, "time_to_soi_change"),
                                    "pos_inertial": conn.add_stream(v.position, non_rot),
                                    "vel_inertial": conn.add_stream(v.velocity, non_rot),
                                    "rot_inertial": conn.add_stream(v.rotation, non_rot),
                                    "body_rot": conn.add_stream(getattr, body, "rotation_angle"),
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
                                    "vname": conn.add_stream(getattr, v, "name"),
                                    "crew": conn.add_stream(getattr, v, "crew_count"),
                                }
                                for key, st in flight_streams.items():
                                    if key in _FAST_FLIGHT_STREAMS:
                                        st.rate = 20.0
                                    elif key in _MEDIUM_FLIGHT_STREAMS:
                                        st.rate = 5.0
                                    elif key in _LOW_FLIGHT_STREAMS:
                                        st.rate = 1.0
                                    else:
                                        st.rate = 3.0
                                tracked_vessel_id = vid
                                tracked_body_id = body_id
                                tracked_body_name = body_name
                                cached_vessel_name = str(v.name)
                                cached_crew_count = int(getattr(v, "crew_count", 0))
                                cached_body_radius = _finite(body.equatorial_radius, 600000.0)
                                self._reset_trail()
                                self._slow_wake_event.set()
                            except Exception:
                                # Re-probe scene stream; only treat as transient if connection is still alive.
                                s_scene()
                                _clear_flight_streams()
                                self._stop_event.wait(0.02)
                                continue

                        try:
                            body_name = tracked_body_name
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
                            sma_m = _finite(flight_streams["sma"](), 0.0)
                            ecc_val = _finite(flight_streams["ecc"](), 0.0)
                            inc_deg = math.degrees(_finite(flight_streams["inc"](), 0.0))
                            lan_deg = math.degrees(_finite(flight_streams["lan"](), 0.0))
                            argp_deg = math.degrees(_finite(flight_streams["argp"](), 0.0))
                            ta_rad = _finite(flight_streams["ta"](), 0.0)
                            ma_rad = _finite(flight_streams["ma"](), 0.0)
                            t_soi = _finite_opt(flight_streams["t_soi"]())
                            pos_inertial = _vec3(flight_streams["pos_inertial"](), ndigits=2)
                            vel_inertial = _vec3(flight_streams["vel_inertial"](), ndigits=3)
                            rot_inertial = _quat4(flight_streams["rot_inertial"](), ndigits=6)
                            body_rot = _finite(flight_streams["body_rot"](), 0.0)
                            met_s = _finite(flight_streams["met"](), 0.0)
                            thr = max(0.0, min(1.0, _finite(flight_streams["thr"](), 0.0)))
                            pitch_deg = _finite(flight_streams["pitch"](), 0.0)
                            hdg_deg = _finite(flight_streams["hdg"](), 0.0)
                            roll_deg = _finite(flight_streams["roll"](), 0.0)
                            lat_deg = _finite(flight_streams["lat"](), 0.0)
                            lon_deg = _finite(flight_streams["lon"](), 0.0)
                            sig_val = (
                                _finite(flight_streams["sig"](), 0.0)
                                if flight_streams["comms"]()
                                else 0.0
                            )
                            ctrl_obj = flight_streams["ctrl_state"]()
                            ctrl_state = (
                                ctrl_obj.name if hasattr(ctrl_obj, "name") else str(ctrl_obj or "")
                            )
                            sit_obj = flight_streams["sit"]()
                            sit_name = (
                                sit_obj.name if hasattr(sit_obj, "name") else str(sit_obj or "")
                            )
                            biome_str = str(flight_streams["biome"]() or "")
                            cur_stage = int(flight_streams["stage"]() or 0)
                            vessel_name = str(flight_streams["vname"]() or cached_vessel_name)
                            crew_count = int(flight_streams["crew"]() or 0)
                            cached_vessel_name = vessel_name
                            cached_crew_count = crew_count
                        except Exception:
                            # Scene switch or vessel destroyed mid-tick: verify connection via s_scene()
                            s_scene()
                            _clear_flight_streams()
                            _remove_stream(s_physics_warp)
                            _remove_stream(s_active_vessel)
                            s_physics_warp = None
                            s_active_vessel = None
                            self._stop_event.wait(0.02)
                            continue

                        has_soi = t_soi is not None and t_soi >= 0.0
                        if has_soi != prev_has_soi:
                            prev_has_soi = has_soi
                            self._slow_wake_event.set()

                        # Merge cached slow-thread vessel metrics (zero RPCs on fast thread).
                        stg_dv: float | None = None
                        tot_dv: float | None = None
                        local_twr: float | None = None
                        resources: list[ResourceLevel] = []
                        science_stored = 0
                        next_orbit: NextOrbitSnapshot | None = None
                        if (
                            slow_vessel is not None
                            and slow_vessel.vessel_name == vessel_name
                            and slow_vessel.body_name == body_name
                        ):
                            stg_dv = slow_vessel.stage_dv_ms
                            tot_dv = slow_vessel.total_dv_ms
                            local_twr = slow_vessel.local_twr
                            resources = list(slow_vessel.resources)
                            science_stored = slow_vessel.science_stored
                            if (
                                t_soi is not None
                                and t_soi >= 0.0
                                and slow_vessel.next_orbit is not None
                            ):
                                next_orbit = slow_vessel.next_orbit.model_copy(
                                    update={"time_to_soi_s": round(t_soi, 2)}
                                )

                        # Compute local ENU pose & track vessel/body origin for incremental trail.
                        vkey = (vid, body_name)
                        if self._trail_vessel_key != vkey or self._trail_origin is None:
                            self._trail.clear()
                            self._cached_trail_list = []
                            self._pending_trail_delta.clear()
                            self._trail_vessel_key = vkey
                            self._trail_origin = (lat_deg, lon_deg)
                            self._trail_t0 = now
                            self._last_trail_append = 0.0
                            if not self._pending_trail_reset:
                                self._trail_seq += 1
                                self._pending_trail_reset = True

                        ox, oy = self._trail_origin
                        tx, ty, tz = _latlon_alt_to_local_rh(
                            lat_deg, lon_deg, alt_asl, ox, oy, body_radius
                        )

                        vessel_telem = VesselTelemetry(
                            name=vessel_name,
                            body=body_name,
                            body_radius_m=body_radius,
                            body_rotation_angle=round(body_rot, 6),
                            situation=sit_name,
                            biome=biome_str,
                            met_s=round(met_s, 1),
                            crew_count=crew_count,
                            current_stage=cur_stage,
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
                            eccentricity=round(ecc_val, 5),
                            sma_m=round(sma_m, 2),
                            ecc=round(ecc_val, 6),
                            inc_deg=round(inc_deg, 4),
                            lan_deg=round(lan_deg, 4),
                            argp_deg=round(argp_deg, 4),
                            ta_rad=round(ta_rad, 6),
                            ma_rad=round(ma_rad, 6),
                            next_orbit=next_orbit,
                            pos_inertial=pos_inertial,
                            vel_inertial=vel_inertial,
                            rot_inertial=rot_inertial,
                            stage_dv_ms=stg_dv,
                            total_dv_ms=tot_dv,
                            local_twr=local_twr,
                            throttle=round(thr, 3),
                            pitch_deg=round(pitch_deg, 2),
                            heading_deg=round(hdg_deg, 2),
                            roll_deg=round(roll_deg, 2),
                            signal_strength=round(max(0.0, min(1.0, sig_val)), 4),
                            comm_control_state=ctrl_state,
                            science_stored=science_stored,
                            lat_deg=round(lat_deg, 6),
                            lon_deg=round(lon_deg, 6),
                            pos_x=tx,
                            pos_y=ty,
                            pos_z=tz,
                            resources=resources,
                        )

                        # Append incremental trajectory point (both inertial [x,y,z]+UT and legacy ENU).
                        should_append = not self._trail
                        if not should_append:
                            prev = self._trail[-1]
                            dt_wall = now - self._last_trail_append
                            if sit_name in ("orbiting", "escaping"):
                                d_inert = math.sqrt(
                                    (pos_inertial[0] - prev.pos_inertial[0]) ** 2
                                    + (pos_inertial[1] - prev.pos_inertial[1]) ** 2
                                    + (pos_inertial[2] - prev.pos_inertial[2]) ** 2
                                )
                                if (dt_wall >= 0.25 and d_inert >= 50.0) or abs(game_ut - prev.ut) >= 5.0:
                                    should_append = True
                            else:
                                moved = math.sqrt(
                                    (tx - prev.x) ** 2 + (ty - prev.y) ** 2 + (tz - prev.z) ** 2
                                )
                                if (dt_wall >= 0.10 and moved >= 2.0) or (
                                    dt_wall >= 1.5 and surf_spd >= 0.5
                                ):
                                    should_append = True

                        if should_append:
                            t_pt = round(met_s, 2) if met_s > 0.0 else round(now - self._trail_t0, 2)
                            pt = TrajectoryPoint(
                                t=t_pt,
                                ut=round(game_ut, 3),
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
                                pos_inertial=list(pos_inertial),
                            )
                            self._trail.append(pt)
                            self._pending_trail_delta.append(pt)
                            self._last_trail_append = now
                            self._trail_seq += 1
                else:
                    _clear_flight_streams()
                    if self._trail or self._trail_vessel_key is not None:
                        self._reset_trail()

                guidance_status = _read_flight_guidance(now)
                self._publish_frame(
                    ts=now,
                    ut=round(game_ut, 3),
                    connected=True,
                    scene=scene,
                    warp_factor=warp_factor,
                    rails_warp=rw,
                    physics_warp=physics_warp,
                    physics_warp_factor=pw,
                    career=career,
                    vessel=vessel_telem,
                    guidance=guidance_status,
                    error=None,
                )

                self._maybe_enqueue_career_state(
                    tick_mono=tick_mono,
                    game_ut=game_ut,
                    scene=scene,
                    career=career,
                    vessel_telem=vessel_telem,
                    debris_count=slow_career.debris_count,
                )

                target_wait = self._poll_interval_s if scene == "flight" else self._idle_poll_interval_s
                elapsed = time.monotonic() - tick_mono
                self._stop_event.wait(max(0.002, target_wait - elapsed))
        finally:
            _clear_flight_streams()
            _clear_scene_streams()
            for st in (s_scene, s_funds, s_sci, s_rep, s_ut):
                _remove_stream(st)
