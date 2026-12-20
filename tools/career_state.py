#!/usr/bin/env python3
"""Event-driven KSP career state cache, freshness evaluator, and delta generator.

Maintains a compact atomic JSON snapshot at `logs/career_state.json` (~2-4 KB)
updated either live by Mission Control V5's kRPC TelemetryBroker (merging live
fields over the unloaded persistent.sfs baseline) or on-demand from
`persistent.sfs` when its mtime advances.
"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
import math
import os
from pathlib import Path
import re
import sys
import threading
import time
from typing import Any
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools.parts import CATALOG_CACHE, _extract_subblocks, load_catalog
from tools.status import SFS_PATH, _extract_rnd_block, _parse_sfs_vessels

SCHEMA_VERSION = 1
CACHE_PATH = ROOT / "logs" / "career_state.json"
DEFAULT_MC_CAREER_URL = "http://127.0.0.1:8765/api/career"

# Kerbin calendar: 6 hours/day (21,600 s), 426 days/year (1-indexed Y/D)
_SEC_PER_DAY = 6 * 3600
_DAYS_PER_YEAR = 426

# Live cache freshness window when MC V5 writes <= every 30 s
_LIVE_MAX_AGE_S = 120.0
_SFS_MTIME_EPS_S = 0.5
_DELTA_UT_THRESHOLD_S = 300.0

_GAME_SCENE_MAP: dict[int, str] = {
    2: "main_menu",
    5: "space_center",
    6: "editor",
    7: "flight",
    8: "tracking_station",
}

_BODY_REF_MAP: dict[int, tuple[str, float]] = {
    0: ("Sun", 261_600_000.0),
    1: ("Kerbin", 600_000.0),
    2: ("Mun", 200_000.0),
    3: ("Minmus", 60_000.0),
    4: ("Moho", 250_000.0),
    5: ("Eve", 700_000.0),
    6: ("Duna", 320_000.0),
    7: ("Ike", 130_000.0),
    8: ("Jool", 6_000_000.0),
    9: ("Laythe", 500_000.0),
    10: ("Vall", 300_000.0),
    11: ("Bop", 65_000.0),
    12: ("Tylo", 600_000.0),
    13: ("Gilly", 13_000.0),
    14: ("Pol", 44_000.0),
    15: ("Dres", 138_000.0),
    16: ("Eeloo", 210_000.0),
}

_TECH_COUNT_LOCK = threading.Lock()
_TECH_COUNT_CACHE: tuple[float, int] | None = None

_BASELINE_LOCK = threading.Lock()
_SFS_BASELINE_CACHE: dict[str, tuple[float, dict[str, Any]]] = {}


def _finite(val: Any, default: float = 0.0) -> float:
    try:
        f = float(val)
        return f if math.isfinite(f) else default
    except (TypeError, ValueError):
        return default


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _parse_iso_ts(raw: str | None) -> float | None:
    if not raw or not isinstance(raw, str):
        return None
    try:
        s = raw[:-1] + "+00:00" if raw.endswith("Z") else raw
        return datetime.fromisoformat(s).timestamp()
    except ValueError:
        return None


def format_kerbin_time(ut_s: float) -> str:
    """Format KSP Universal Time (seconds) as Kerbin `Y# D### HH:MM` (6 h/day, 426 d/yr)."""
    ut = max(0.0, _finite(ut_s, 0.0))
    total_sec = int(ut)
    total_days, rem = divmod(total_sec, _SEC_PER_DAY)
    years, day_idx = divmod(total_days, _DAYS_PER_YEAR)
    hours, rem = divmod(rem, 3600)
    minutes = rem // 60
    return f"Y{years + 1} D{day_idx + 1:03d} {hours:02d}:{minutes:02d}"


def _format_duration(seconds: float) -> str:
    sec = int(round(abs(seconds)))
    if sec < 60:
        return f"{sec}s"
    days, rem = divmod(sec, _SEC_PER_DAY)
    hours, rem = divmod(rem, 3600)
    mins = rem // 60
    if days > 0:
        return f"{days}d {hours}h"
    if hours > 0:
        return f"{hours}h {mins:02d}m"
    return f"{mins}m"


def _extract_braced_block(text: str, start_pos: int) -> tuple[str, int] | None:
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


def _get_total_tech_nodes() -> int:
    global _TECH_COUNT_CACHE
    try:
        if CATALOG_CACHE.is_file():
            mtime = CATALOG_CACHE.stat().st_mtime
            with _TECH_COUNT_LOCK:
                if _TECH_COUNT_CACHE is not None and _TECH_COUNT_CACHE[0] == mtime:
                    return _TECH_COUNT_CACHE[1]
            data = json.loads(CATALOG_CACHE.read_text(encoding="utf-8"))
            count = len(data.get("tech_tree") or {})
            with _TECH_COUNT_LOCK:
                _TECH_COUNT_CACHE = (mtime, count)
            return count
    except Exception:
        pass
    try:
        cat = load_catalog(force_rebuild=False)
        return len(cat.get("tech_tree") or {})
    except Exception:
        return 0


def _parse_sfs_active_contracts(text: str) -> list[dict[str, Any]]:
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

    out: list[dict[str, Any]] = []
    for c_body in _iter_named_blocks(contracts_blk[0], "CONTRACT"):
        if _sfs_kv(c_body, "state").lower() != "active":
            continue
        title = _sfs_kv(c_body, "title")
        if not title:
            title = _sfs_kv(c_body, "subtype") or _sfs_kv(c_body, "type") or "Active Contract"

        done = 0
        total = 0
        fb_done = 0
        fb_total = 0
        for p_body in _iter_named_blocks(c_body, "PARAM"):
            p_complete = _sfs_kv(p_body, "state").lower() == "complete"
            p_title = _sfs_kv(p_body, "title")
            if p_title:
                total += 1
                if p_complete:
                    done += 1
            else:
                nested = _iter_named_blocks(p_body, "PARAM")
                if nested:
                    for sub in nested:
                        if _sfs_kv(sub, "title") or _sfs_kv(sub, "name"):
                            total += 1
                            if _sfs_kv(sub, "state").lower() == "complete":
                                done += 1
                elif _sfs_kv(p_body, "name"):
                    fb_total += 1
                    if p_complete:
                        fb_done += 1
        if total == 0 and fb_total > 0:
            done, total = fb_done, fb_total
        out.append({"title": title, "done": done, "total": total})
    return out


def _parse_sfs_roster(text: str, vessels: list[dict[str, Any]]) -> dict[str, Any]:
    crew_to_vessel: dict[str, str] = {}
    for v in vessels:
        for member in v.get("crew") or ():
            crew_to_vessel[member] = v["name"]

    available: list[str] = []
    assigned: list[dict[str, str]] = []

    m = re.search(r"(?m)^\tROSTER\s*$", text)
    if not m:
        return {"available": available, "assigned": assigned}
    blk = _extract_braced_block(text, m.end())
    if blk is None:
        return {"available": available, "assigned": assigned}

    for k_body in _iter_named_blocks(blk[0], "KERBAL"):
        if _sfs_kv(k_body, "type").lower() != "crew":
            continue
        name = _sfs_kv(k_body, "name")
        if not name:
            continue
        state = _sfs_kv(k_body, "state").lower()
        if state == "available":
            available.append(name)
        elif state == "assigned":
            assigned.append({"name": name, "vessel": crew_to_vessel.get(name, "?")})
    return {"available": available, "assigned": assigned}


def _parse_sfs_unlocked_nodes(text: str) -> tuple[float, int]:
    rnd = _extract_rnd_block(text)
    if not rnd:
        return 0.0, 0
    m_sci = re.search(r"^\s*sci\s*=\s*([0-9.eE+-]+)", rnd, re.M)
    science = _finite(m_sci.group(1), 0.0) if m_sci else 0.0
    unlocked: set[str] = set()
    for tblock in _extract_subblocks(rnd, "Tech"):
        m_id = re.search(r"^\s*id\s*=\s*(\S+)", tblock, re.M)
        m_st = re.search(r"^\s*state\s*=\s*(\S+)", tblock, re.M)
        if m_id and (not m_st or m_st.group(1).strip() == "Available"):
            unlocked.add(m_id.group(1).strip())
    return science, len(unlocked)


def _format_orbit_from_sfs(v: dict[str, Any]) -> tuple[str, float, float, str]:
    ref = int(v.get("ref", -1))
    body_name, radius_m = _BODY_REF_MAP.get(ref, (f"Body#{ref}", 600_000.0))
    sma = _finite(v.get("sma"), 0.0)
    ecc = _finite(v.get("ecc"), 0.0)
    inc = _finite(v.get("inc"), 0.0)
    if sma > 0.0 and ecc < 1.0:
        ap_km = round((sma * (1.0 + ecc) - radius_m) / 1000.0, 1)
        pe_km = round((sma * (1.0 - ecc) - radius_m) / 1000.0, 1)
        return body_name, ap_km, pe_km, f"{ap_km:.1f} x {pe_km:.1f} km, {inc:.1f} deg"
    if sma != 0.0:
        pe_km = round((abs(sma) * abs(1.0 - ecc) - radius_m) / 1000.0, 1)
        return body_name, 0.0, pe_km, f"Escaping Pe {pe_km:.1f} km, {inc:.1f} deg"
    return body_name, 0.0, 0.0, str(v.get("sit") or "unknown")


def _extract_hestia_summary(vessels: list[dict[str, Any]]) -> dict[str, Any] | None:
    target = None
    for v in vessels:
        if v.get("name", "").strip().lower() == "hestia 1":
            target = v
            break
    if target is None:
        for v in vessels:
            if v.get("type") == "Station" and "hestia" in v.get("name", "").lower():
                target = v
                break
    if target is None:
        return None

    _, _, _, orbit_str = _format_orbit_from_sfs(target)
    res = target.get("resources") or {}

    def _pair(rname: str) -> list[float]:
        vals = res.get(rname)
        if not vals:
            return [0.0, 0.0]
        return [round(_finite(vals[0], 0.0), 1), round(_finite(vals[1], 0.0), 1)]

    labs = target.get("labs") or []
    lab_data = round(sum(_finite(d, 0.0) for d, _ in labs), 1)
    lab_stored = round(sum(_finite(s, 0.0) for _, s in labs), 1)

    return {
        "orbit": orbit_str,
        "crew": list(target.get("crew") or []),
        "lf": _pair("LiquidFuel"),
        "ox": _pair("Oxidizer"),
        "mp": _pair("MonoPropellant"),
        "snacks": _pair("Snacks"),
        "soil": _pair("Soil"),
        "lab_data": lab_data,
        "lab_stored": lab_stored,
    }


def _parse_full_sfs(raw: str, *, sfs_mtime: float) -> dict[str, Any]:
    head = raw[:4096]
    m_scene = re.search(r"^\tscene = (\d+)", head, re.M)
    scene_num = int(m_scene.group(1)) if m_scene else -1
    scene = _GAME_SCENE_MAP.get(scene_num, f"scene_{scene_num}" if scene_num >= 0 else "unknown")

    fs_idx = raw.find("\tFLIGHTSTATE\n")
    fs_head = raw[fs_idx : fs_idx + 512] if fs_idx != -1 else ""
    m_ut = re.search(r"^\t\tUT = ([\d.eE+-]+)", fs_head, re.M)
    m_av = re.search(r"^\t\tactiveVessel = (-?\d+)", fs_head, re.M)
    game_ut = round(_finite(m_ut.group(1), 0.0), 2) if m_ut else 0.0
    active_idx = int(m_av.group(1)) if m_av else -1

    m_f = re.search(r"name = Funding[\s\S]{0,160}?funds = ([\d.eE+-]+)", raw)
    m_r = re.search(r"name = Reputation[\s\S]{0,160}?rep = ([\d.eE+-]+)", raw)
    funds = round(_finite(m_f.group(1), 0.0), 1) if m_f else 0.0
    reputation = round(_finite(m_r.group(1), 0.0), 1) if m_r else 0.0

    science, unlocked_nodes = _parse_sfs_unlocked_nodes(raw)
    total_nodes = _get_total_tech_nodes()

    vessels = _parse_sfs_vessels(raw)
    vessels_total = len(vessels)
    vessels_debris = sum(1 for v in vessels if v.get("type") == "Debris")

    active_vessel: dict[str, Any] | None = None
    if scene == "flight" and 0 <= active_idx < len(vessels):
        av = vessels[active_idx]
        body_name, ap_km, pe_km, _ = _format_orbit_from_sfs(av)
        active_vessel = {
            "name": av["name"],
            "body": body_name,
            "situation": str(av.get("sit") or "").lower(),
            "ap_km": ap_km,
            "pe_km": pe_km,
            "crew": len(av.get("crew") or []),
        }

    contracts = _parse_sfs_active_contracts(raw)
    roster = _parse_sfs_roster(raw, vessels)
    hestia = _extract_hestia_summary(vessels)

    return {
        "schema_version": SCHEMA_VERSION,
        "source": "sfs_fallback",
        "captured_at": _utc_now_iso(),
        "game_ut": game_ut,
        "game_time": format_kerbin_time(game_ut),
        "sfs_mtime": round(float(sfs_mtime), 3),
        "scene": scene,
        "active_vessel": active_vessel,
        "career": {
            "funds": funds,
            "science": round(science, 1),
            "reputation": reputation,
            "unlocked_nodes": unlocked_nodes,
            "total_nodes": total_nodes,
            "vessels_total": vessels_total,
            "vessels_debris": vessels_debris,
        },
        "active_contracts": contracts,
        "roster": roster,
        "hestia": hestia,
    }


def _write_json_atomic(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.parent / f".{path.name}.{os.getpid()}.{threading.get_ident()}.tmp"
    encoded = json.dumps(payload, indent=2, sort_keys=False) + "\n"
    try:
        tmp.write_text(encoded, encoding="utf-8")
        os.replace(tmp, path)
    finally:
        if tmp.exists():
            try:
                tmp.unlink()
            except OSError:
                pass


def _read_cache_file(cache_path: Path) -> dict[str, Any] | None:
    if not cache_path.is_file():
        return None
    try:
        raw = json.loads(cache_path.read_text(encoding="utf-8"))
        if isinstance(raw, dict) and raw.get("schema_version") == SCHEMA_VERSION:
            return raw
    except Exception:
        return None
    return None


def _normalize_contracts(contracts: Any) -> list[dict[str, Any]]:
    if not isinstance(contracts, list):
        return []
    out: list[dict[str, Any]] = []
    for item in contracts:
        if not isinstance(item, dict):
            continue
        title = str(item.get("title") or "").strip()
        if not title:
            continue
        if "done" in item and "total" in item:
            done = int(item.get("done") or 0)
            total = int(item.get("total") or 0)
        else:
            params = item.get("parameters") or []
            total = len(params)
            done = sum(1 for p in params if isinstance(p, dict) and p.get("completed"))
        out.append({"title": title, "done": done, "total": total})
    return out


def refresh_from_sfs(
    retries: int = 2,
    *,
    sfs_path: Path = SFS_PATH,
    cache_path: Path = CACHE_PATH,
    write_cache: bool = True,
) -> dict[str, Any] | None:
    """Safely parse `persistent.sfs` (retrying mid-save transient reads) and update cache."""
    if not sfs_path.is_file():
        return None

    for attempt in range(max(1, retries + 1)):
        try:
            st1 = sfs_path.stat()
            raw = sfs_path.read_text(encoding="utf-8", errors="replace").replace("\r\n", "\n")
            st2 = sfs_path.stat()
        except OSError:
            if attempt < retries:
                time.sleep(0.15)
                continue
            return None

        if st1.st_mtime != st2.st_mtime or st1.st_size != st2.st_size:
            if attempt < retries:
                time.sleep(0.15)
                continue
            return None

        if "FLIGHTSTATE" not in raw or "name = Funding" not in raw or not raw.rstrip().endswith("}"):
            if attempt < retries:
                time.sleep(0.15)
                continue
            return None

        snap = _parse_full_sfs(raw, sfs_mtime=st2.st_mtime)
        with _BASELINE_LOCK:
            _SFS_BASELINE_CACHE[str(sfs_path)] = (round(st2.st_mtime, 3), snap)
        if write_cache:
            try:
                _write_json_atomic(cache_path, snap)
            except OSError:
                pass
        return snap
    return None


def _get_sfs_baseline(sfs_path: Path, cache_path: Path) -> dict[str, Any] | None:
    """Return cached .sfs baseline, refreshing ONLY when persistent.sfs mtime changes."""
    sfs_mtime: float | None = None
    if sfs_path.is_file():
        try:
            sfs_mtime = round(sfs_path.stat().st_mtime, 3)
        except OSError:
            sfs_mtime = None

    key = str(sfs_path)
    with _BASELINE_LOCK:
        cached_entry = _SFS_BASELINE_CACHE.get(key)
        if cached_entry is not None and (sfs_mtime is None or abs(cached_entry[0] - sfs_mtime) <= _SFS_MTIME_EPS_S):
            return cached_entry[1]

    disk = _read_cache_file(cache_path)
    if disk is not None and sfs_mtime is not None:
        disk_mtime = _finite(disk.get("sfs_mtime"), -1.0)
        if abs(disk_mtime - sfs_mtime) <= _SFS_MTIME_EPS_S:
            with _BASELINE_LOCK:
                _SFS_BASELINE_CACHE[key] = (sfs_mtime, disk)
            return disk

    if sfs_mtime is not None:
        fresh = refresh_from_sfs(retries=2, sfs_path=sfs_path, cache_path=cache_path, write_cache=False)
        if fresh is not None:
            return fresh
    return disk


def write_live_snapshot(
    live_dict: dict[str, Any],
    *,
    sfs_path: Path = SFS_PATH,
    cache_path: Path = CACHE_PATH,
) -> dict[str, Any]:
    """Merge live kRPC fields over the latest unloaded `.sfs` baseline and write atomically."""
    base = _get_sfs_baseline(sfs_path, cache_path) or {}
    base_career = dict(base.get("career") or {})

    game_ut = round(_finite(live_dict.get("game_ut"), _finite(base.get("game_ut"), 0.0)), 2)
    scene = str(live_dict.get("scene") or base.get("scene") or "unknown")

    if "active_vessel" in live_dict:
        av_in = live_dict["active_vessel"]
        if isinstance(av_in, dict):
            active_vessel: dict[str, Any] | None = {
                "name": str(av_in.get("name") or ""),
                "body": str(av_in.get("body") or ""),
                "situation": str(av_in.get("situation") or ""),
                "ap_km": round(_finite(av_in.get("ap_km"), 0.0), 1),
                "pe_km": round(_finite(av_in.get("pe_km"), 0.0), 1),
                "crew": int(av_in.get("crew") or 0),
            }
        else:
            active_vessel = None
    else:
        active_vessel = base.get("active_vessel")

    funds = round(_finite(live_dict.get("funds"), _finite(base_career.get("funds"), 0.0)), 1)
    science = round(_finite(live_dict.get("science"), _finite(base_career.get("science"), 0.0)), 1)
    reputation = round(_finite(live_dict.get("reputation"), _finite(base_career.get("reputation"), 0.0)), 1)

    base_vessels_total = int(base_career.get("vessels_total", 0) or 0)
    base_vessels_debris = int(base_career.get("vessels_debris", 0) or 0)
    live_vessels_total = live_dict.get("vessels_total")
    live_vessels_debris = live_dict.get("vessels_debris")
    if (
        scene != "flight"
        or live_vessels_total is None
        or (int(live_vessels_total) == 0 and base_vessels_total > 0)
    ):
        vessels_total = base_vessels_total
        vessels_debris = base_vessels_debris
    else:
        vessels_total = int(live_vessels_total)
        vessels_debris = int(live_vessels_debris) if live_vessels_debris is not None else base_vessels_debris

    if "active_contracts" in live_dict and live_dict["active_contracts"] is not None:
        contracts = _normalize_contracts(live_dict["active_contracts"])
    else:
        contracts = list(base.get("active_contracts") or [])

    sfs_mtime = _finite(base.get("sfs_mtime"), 0.0)
    if sfs_mtime == 0.0 and sfs_path.is_file():
        try:
            sfs_mtime = round(sfs_path.stat().st_mtime, 3)
        except OSError:
            pass

    merged: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "source": "krpc_live",
        "captured_at": _utc_now_iso(),
        "game_ut": game_ut,
        "game_time": format_kerbin_time(game_ut),
        "sfs_mtime": sfs_mtime,
        "scene": scene,
        "active_vessel": active_vessel,
        "career": {
            "funds": funds,
            "science": science,
            "reputation": reputation,
            "unlocked_nodes": int(base_career.get("unlocked_nodes", 0)),
            "total_nodes": int(base_career.get("total_nodes", 0)),
            "vessels_total": vessels_total,
            "vessels_debris": vessels_debris,
        },
        "active_contracts": contracts,
        "roster": base.get("roster") or {"available": [], "assigned": []},
        "hestia": base.get("hestia"),
    }
    _write_json_atomic(cache_path, merged)
    return merged


def _probe_mc_career(url: str | None, timeout_s: float = 0.25) -> dict[str, Any] | None:
    if not url:
        return None
    try:
        with urlopen(url, timeout=timeout_s) as resp:
            if getattr(resp, "status", 200) != 200:
                return None
            payload = json.loads(resp.read().decode("utf-8", errors="replace"))
            if isinstance(payload, dict) and payload.get("source") == "live":
                return payload
    except Exception:
        return None
    return None


def get_career_state(
    *,
    allow_sfs_refresh: bool = True,
    probe_mc_url: str | None = DEFAULT_MC_CAREER_URL,
    sfs_path: Path = SFS_PATH,
    cache_path: Path = CACHE_PATH,
) -> dict[str, Any]:
    """Load the freshest available career snapshot with explicit freshness metadata."""
    now = time.time()
    cached = _read_cache_file(cache_path)

    sfs_mtime_now: float | None = None
    if sfs_path.is_file():
        try:
            sfs_mtime_now = sfs_path.stat().st_mtime
        except OSError:
            sfs_mtime_now = None

    def _age_of(snap: dict[str, Any] | None) -> float | None:
        if snap is None:
            return None
        ts = _parse_iso_ts(snap.get("captured_at"))
        return max(0.0, round(now - ts, 1)) if ts is not None else None

    def _sfs_newer(snap: dict[str, Any] | None) -> float:
        if sfs_mtime_now is None:
            return 0.0
        if snap is None:
            return round(sfs_mtime_now, 1)
        return max(0.0, round(sfs_mtime_now - _finite(snap.get("sfs_mtime"), 0.0), 1))

    # 1. Optional low-latency live MC V5 HTTP probe (<= 0.25 s; silently skipped offline)
    live_probe = _probe_mc_career(probe_mc_url, timeout_s=0.25)
    if live_probe is not None:
        # Re-read cache in case MC V5 just flushed it
        cached = _read_cache_file(cache_path) or cached
        if cached is None and allow_sfs_refresh:
            cached = refresh_from_sfs(retries=1, sfs_path=sfs_path, cache_path=cache_path, write_cache=False)
        if cached is not None:
            merged = json.loads(json.dumps(cached))
            merged["source"] = "krpc_live"
            merged["captured_at"] = _utc_now_iso()
            mc_career = merged.setdefault("career", {})
            mc_career["funds"] = round(_finite(live_probe.get("funds"), mc_career.get("funds", 0.0)), 1)
            mc_career["science"] = round(_finite(live_probe.get("science"), mc_career.get("science", 0.0)), 1)
            mc_career["reputation"] = round(_finite(live_probe.get("reputation"), mc_career.get("reputation", 0.0)), 1)
            if "vessels_count" in live_probe and live_probe["vessels_count"]:
                mc_career["vessels_total"] = int(live_probe["vessels_count"])
            if live_probe.get("active_contracts") is not None:
                merged["active_contracts"] = _normalize_contracts(live_probe["active_contracts"])
            return {
                "data": merged,
                "freshness": {
                    "status": "live",
                    "age_s": 0.0,
                    "sfs_newer_s": 0.0,
                    "reason": "confirmed live via Mission Control /api/career",
                },
            }

    # 2. Recent krpc_live cache (works even inside offline sandboxes where localhost HTTP is blocked)
    age_s = _age_of(cached)
    sfs_newer_s = _sfs_newer(cached)
    if (
        cached is not None
        and cached.get("source") == "krpc_live"
        and age_s is not None
        and age_s <= _LIVE_MAX_AGE_S
        and sfs_newer_s <= _SFS_MTIME_EPS_S
    ):
        return {
            "data": cached,
            "freshness": {
                "status": "live",
                "age_s": age_s,
                "sfs_newer_s": 0.0,
                "reason": f"recent krpc_live cache ({age_s:.0f}s old)",
            },
        }

    # 3. Missing cache or persistent.sfs is newer -> refresh from .sfs if permitted
    if cached is None or sfs_newer_s > _SFS_MTIME_EPS_S:
        if allow_sfs_refresh and sfs_mtime_now is not None:
            fresh = refresh_from_sfs(retries=2, sfs_path=sfs_path, cache_path=cache_path, write_cache=True)
            if fresh is not None:
                return {
                    "data": fresh,
                    "freshness": {
                        "status": "fresh_sfs",
                        "age_s": 0.0,
                        "sfs_newer_s": 0.0,
                        "reason": "refreshed from persistent.sfs",
                    },
                }
            return {
                "data": cached,
                "freshness": {
                    "status": "stale",
                    "age_s": age_s,
                    "sfs_newer_s": sfs_newer_s,
                    "reason": "persistent.sfs newer than cache; refresh failed",
                },
            }
        return {
            "data": cached,
            "freshness": {
                "status": "stale",
                "age_s": age_s,
                "sfs_newer_s": sfs_newer_s,
                "reason": "no cache or persistent.sfs is newer than cache",
            },
        }

    # 4. Cache exists and persistent.sfs has not advanced since cached sfs_mtime
    if cached.get("source") == "krpc_live":
        return {
            "data": cached,
            "freshness": {
                "status": "stale",
                "age_s": age_s,
                "sfs_newer_s": 0.0,
                "reason": f"krpc_live cache aged out ({age_s:.0f}s old; MC offline)",
            },
        }

    return {
        "data": cached,
        "freshness": {
            "status": "fresh_sfs",
            "age_s": age_s,
            "sfs_newer_s": 0.0,
            "reason": "matches current persistent.sfs",
        },
    }


def _short_kerbal_name(full: str) -> str:
    return full[:-7].strip() if full.endswith(" Kerman") else full


def format_brief_block(state: dict[str, Any]) -> str:
    """Format a compact markdown `### Career State (Auto-Derived)` section."""
    if "data" in state and "freshness" in state:
        data = state.get("data")
        freshness = state.get("freshness") or {}
    else:
        data = state
        freshness = {
            "status": "live" if state.get("source") == "krpc_live" else "fresh_sfs",
            "reason": "",
        }

    status = freshness.get("status", "stale")
    tag = {"live": "[LIVE kRPC]", "fresh_sfs": "[OFFLINE SFS]"}.get(status, "[STALE]")
    if not data:
        reason = freshness.get("reason") or "career cache unavailable"
        return f"### Career State (Auto-Derived) {tag}\n- Unavailable ({reason})."

    career = data.get("career") or {}
    ut = _finite(data.get("game_ut"), 0.0)
    gtime = data.get("game_time") or format_kerbin_time(ut)
    scene = data.get("scene") or "unknown"
    av = data.get("active_vessel")
    if isinstance(av, dict) and av.get("name"):
        av_str = (
            f"`{av['name']}` ({av.get('situation', '?')} @ {av.get('body', '?')}, "
            f"{_finite(av.get('ap_km')):,.1f} x {_finite(av.get('pe_km')):,.1f} km, crew {av.get('crew', 0)})"
        )
    else:
        av_str = "`(none)`"

    funds = _finite(career.get("funds"), 0.0)
    sci = _finite(career.get("science"), 0.0)
    rep = _finite(career.get("reputation"), 0.0)
    unodes = int(career.get("unlocked_nodes", 0))
    tnodes = int(career.get("total_nodes", 0))
    vtot = int(career.get("vessels_total", 0))
    vdeb = int(career.get("vessels_debris", 0))

    tech_str = f"`{unodes}/{tnodes}` nodes" if tnodes > 0 else f"`{unodes}` nodes"
    lines = [
        f"### Career State (Auto-Derived) {tag}",
        f"- **Clock & Scene:** `{gtime}` (`UT {ut:,.0f}s`) | Scene: `{scene}` | Active vessel: {av_str}",
        f"- **Economy & Tech:** `${funds:,.0f}` funds | `{sci:.1f}` sci | `{rep:.1f}` rep | {tech_str} | `{vtot}` vessels (`{vdeb}` Debris)",
    ]

    contracts = data.get("active_contracts") or []
    if contracts:
        c_parts = [f"`{c['title']}` ({c.get('done', 0)}/{c.get('total', 0)})" for c in contracts]
        lines.append(f"- **Active Contracts ({len(contracts)}):** {', '.join(c_parts)}")
    else:
        lines.append("- **Active Contracts (0):** (none)")

    roster = data.get("roster") or {}
    avail = roster.get("available") or []
    assigned = roster.get("assigned") or []
    avail_names = ", ".join(_short_kerbal_name(n) for n in avail)
    if assigned:
        by_vessel: dict[str, list[str]] = {}
        for item in assigned:
            by_vessel.setdefault(item.get("vessel", "?"), []).append(_short_kerbal_name(item.get("name", "?")))
        asg_str = "; ".join(f"{', '.join(names)} on `{vname}`" for vname, names in by_vessel.items())
    else:
        asg_str = "(none)"
    lines.append(f"- **Roster:** `{len(avail)}` Available ({avail_names}) | `{len(assigned)}` Assigned ({asg_str})")

    hestia = data.get("hestia")
    if isinstance(hestia, dict):
        lf = hestia.get("lf") or [0.0, 0.0]
        ox = hestia.get("ox") or [0.0, 0.0]
        mp = hestia.get("mp") or [0.0, 0.0]
        sn = hestia.get("snacks") or [0.0, 0.0]
        so = hestia.get("soil") or [0.0, 0.0]
        ld = _finite(hestia.get("lab_data"), 0.0)
        ls = _finite(hestia.get("lab_stored"), 0.0)
        hcrew = hestia.get("crew") or []
        lines.append(
            f"- **Hestia 1:** `{hestia.get('orbit', '?')}` | `{len(hcrew)}` crew | "
            f"LF `{lf[0]:.0f}/{lf[1]:.0f}` | Ox `{ox[0]:.0f}/{ox[1]:.0f}` | MP `{mp[0]:.0f}/{mp[1]:.0f}` | "
            f"Snacks `{sn[0]:.0f}/{sn[1]:.0f}` | Soil `{so[0]:.1f}/{so[1]:.0f}` | "
            f"Lab `{ld:.1f}` data (`~{ld * 5.0:.0f}` sci) + `{ls:.1f}` stored"
        )

    if status == "stale" and freshness.get("reason"):
        lines.append(f"- **Freshness warning:** {freshness['reason']}")
    return "\n".join(lines)


def _fmt_vessel_short(av: dict[str, Any] | None) -> str:
    if not isinstance(av, dict) or not av.get("name"):
        return "(none)"
    return (
        f"{av['name']} ({av.get('situation', '?')} @ {av.get('body', '?')}, "
        f"{_finite(av.get('ap_km')):.1f}x{_finite(av.get('pe_km')):.1f} km, crew {av.get('crew', 0)})"
    )


def compute_delta(prev: dict[str, Any] | None, curr: dict[str, Any] | None) -> str | None:
    """Return a compact 2-5 line `[STATE UPDATE ...]` diff when meaningful state changed, else None."""
    if not curr:
        return None

    gtime = curr.get("game_time") or format_kerbin_time(_finite(curr.get("game_ut"), 0.0))
    source = curr.get("source") or "unknown"
    header = f"[STATE UPDATE @ {gtime} | {source}]"

    # Initial snapshot (no prior cursor)
    if prev is None:
        c = curr.get("career") or {}
        funds = _finite(c.get("funds"), 0.0)
        sci = _finite(c.get("science"), 0.0)
        rep = _finite(c.get("reputation"), 0.0)
        unodes = int(c.get("unlocked_nodes", 0))
        tnodes = int(c.get("total_nodes", 0))
        tech_s = f"{unodes}/{tnodes}" if tnodes > 0 else f"{unodes}"
        contracts = curr.get("active_contracts") or []
        c_str = ", ".join(f"{ct['title']} ({ct.get('done', 0)}/{ct.get('total', 0)})" for ct in contracts) or "(none)"
        lines = [
            header,
            f"Funds ${funds:,.0f} | Sci {sci:.1f} | Rep {rep:.1f} | Tech {tech_s} | Scene {curr.get('scene', '?')} | Vessel {_fmt_vessel_short(curr.get('active_vessel'))}",
            f"Contracts: {c_str}",
        ]
        hestia = curr.get("hestia")
        if isinstance(hestia, dict):
            lines.append(
                f"Hestia 1: {len(hestia.get('crew') or [])} crew | Lab {_finite(hestia.get('lab_data')):.1f} data + {_finite(hestia.get('lab_stored')):.1f} stored"
            )
        return "\n".join(lines)

    changes: list[str] = []
    pc = prev.get("career") or {}
    cc = curr.get("career") or {}

    # Economy & tech
    econ_bits: list[str] = []
    pf, cf = _finite(pc.get("funds"), 0.0), _finite(cc.get("funds"), 0.0)
    if abs(cf - pf) >= 1.0:
        sign = "+" if cf > pf else "-"
        econ_bits.append(f"Funds ${pf:,.0f} -> ${cf:,.0f} ({sign}${abs(cf - pf):,.0f})")

    ps, cs = _finite(pc.get("science"), 0.0), _finite(cc.get("science"), 0.0)
    if abs(cs - ps) >= 0.05:
        econ_bits.append(f"Sci {ps:.1f} -> {cs:.1f} ({cs - ps:+.1f})")

    pr, cr = _finite(pc.get("reputation"), 0.0), _finite(cc.get("reputation"), 0.0)
    if abs(cr - pr) >= 0.1:
        econ_bits.append(f"Rep {pr:.1f} -> {cr:.1f} ({cr - pr:+.1f})")

    pu, cu = int(pc.get("unlocked_nodes", 0)), int(cc.get("unlocked_nodes", 0))
    tnodes = int(cc.get("total_nodes", 0))
    if cu != pu:
        denom = f"/{tnodes}" if tnodes > 0 else ""
        econ_bits.append(f"Tech {pu}{denom} -> {cu}{denom} ({cu - pu:+d})")

    if econ_bits:
        changes.append(" | ".join(econ_bits))

    # Scene & active vessel
    sv_bits: list[str] = []
    pscn, cscn = str(prev.get("scene") or ""), str(curr.get("scene") or "")
    if cscn != pscn:
        sv_bits.append(f"Scene {pscn} -> {cscn}")

    pav, cav = prev.get("active_vessel"), curr.get("active_vessel")
    av_changed = False
    if (pav is None) != (cav is None):
        av_changed = True
    elif isinstance(pav, dict) and isinstance(cav, dict):
        if (
            pav.get("name") != cav.get("name")
            or pav.get("body") != cav.get("body")
            or pav.get("situation") != cav.get("situation")
            or int(pav.get("crew") or 0) != int(cav.get("crew") or 0)
            or abs(_finite(cav.get("ap_km")) - _finite(pav.get("ap_km"))) >= 1.0
            or abs(_finite(cav.get("pe_km")) - _finite(pav.get("pe_km"))) >= 1.0
        ):
            av_changed = True
    if av_changed:
        sv_bits.append(f"Vessel {_fmt_vessel_short(pav)} -> {_fmt_vessel_short(cav)}")

    if sv_bits:
        changes.append(" | ".join(sv_bits))

    # Active contracts
    p_map = {str(c.get("title")): (int(c.get("done", 0)), int(c.get("total", 0))) for c in (prev.get("active_contracts") or [])}
    c_map = {str(c.get("title")): (int(c.get("done", 0)), int(c.get("total", 0))) for c in (curr.get("active_contracts") or [])}
    if p_map != c_map:
        c_bits: list[str] = []
        for title, (dn, tot) in c_map.items():
            if title not in p_map:
                c_bits.append(f"+{title} ({dn}/{tot})")
            elif p_map[title] != (dn, tot):
                pdn, ptot = p_map[title]
                c_bits.append(f"{title} {pdn}/{ptot} -> {dn}/{tot}")
        for title in p_map:
            if title not in c_map:
                c_bits.append(f"-{title}")
        if c_bits:
            changes.append("Contracts: " + "; ".join(c_bits))

    # Hestia lab & game clock jump
    misc_bits: list[str] = []
    ph, ch = prev.get("hestia") or {}, curr.get("hestia") or {}
    pld, cld = _finite(ph.get("lab_data"), 0.0), _finite(ch.get("lab_data"), 0.0)
    pls, cls = _finite(ph.get("lab_stored"), 0.0), _finite(ch.get("lab_stored"), 0.0)
    if abs(cld - pld) >= 0.1 or abs(cls - pls) >= 0.1:
        misc_bits.append(f"Hestia Lab data {pld:.1f}->{cld:.1f}, stored {pls:.1f}->{cls:.1f}")

    put, cut = _finite(prev.get("game_ut"), 0.0), _finite(curr.get("game_ut"), 0.0)
    if abs(cut - put) >= _DELTA_UT_THRESHOLD_S:
        sign = "+" if cut >= put else "-"
        misc_bits.append(f"Clock {sign}{_format_duration(cut - put)}")

    if misc_bits:
        changes.append(" | ".join(misc_bits))

    if not changes:
        return None
    return "\n".join([header, *changes[:4]])


def main() -> int:
    parser = argparse.ArgumentParser(description="Inspect or refresh the OOPS career state cache (logs/career_state.json).")
    parser.add_argument("--refresh", action="store_true", help="Force re-parse from persistent.sfs and update cache.")
    parser.add_argument("--json", action="store_true", help="Emit JSON output instead of formatted markdown.")
    parser.add_argument("--no-probe", action="store_true", help="Skip Mission Control HTTP /api/career probe.")
    args = parser.parse_args()

    if args.refresh:
        snap = refresh_from_sfs()
        state: dict[str, Any] = {
            "data": snap,
            "freshness": {
                "status": "fresh_sfs" if snap is not None else "stale",
                "age_s": 0.0 if snap is not None else None,
                "sfs_newer_s": 0.0,
                "reason": "refreshed from persistent.sfs" if snap is not None else "persistent.sfs unavailable",
            },
        }
    else:
        probe_url = None if args.no_probe else DEFAULT_MC_CAREER_URL
        state = get_career_state(allow_sfs_refresh=True, probe_mc_url=probe_url)

    if args.json:
        print(json.dumps(state, indent=2))
    else:
        print(format_brief_block(state))
    return 0 if state.get("data") is not None else 1


if __name__ == "__main__":
    raise SystemExit(main())
