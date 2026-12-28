#!/usr/bin/env python3
"""KSP career & vessel status tool (live kRPC + offline persistent.sfs reader).

Examples:
  .venv/bin/python tools/status.py                       # Live funds, active vessel, KER dV, contracts
  .venv/bin/python tools/status.py --offered             # Also list offered contracts
  .venv/bin/python tools/status.py --dv-to 150           # Live Hohmann dV to 150 km circular orbit
  .venv/bin/python tools/status.py --deorbit 45          # Live deorbit dV to Pe 45 km + RCS check
  .venv/bin/python tools/status.py --window Duna         # Live dry-run MechJeb transfer window preview (clears node)
  .venv/bin/python tools/status.py --save                # Offline persistent.sfs summary (sandboxed)
  .venv/bin/python tools/status.py --vessel "Hestia 1"   # Offline vessel resources/crew/lab (sandboxed)
  .venv/bin/python tools/status.py --science             # Offline banked + pending lab science (sandboxed)
  .venv/bin/python tools/status.py --biomes Minmus       # Offline per-biome science audit (sandboxed)
  .venv/bin/python tools/status.py --log 20              # Offline tail of logs/latest.log (sandboxed)
  .venv/bin/python tools/status.py --events              # Offline INFO/SAFE/PROMPT/WARN/ERROR/ABORT transitions from logs/latest.log
  .venv/bin/python tools/status.py --containers          # Live active vessel science containers & uncollected data
  .venv/bin/python tools/status.py --containers --vessel "Helios 2"  # Offline .sfs container & duplicate copy audit
  .venv/bin/python tools/status.py --telemetry [PATH|SLUG]           # Offline Schema v2 JSONL telemetry summary (default: latest)
"""

from __future__ import annotations

import argparse
from collections import Counter
import json
import math
from pathlib import Path
import re
import sys
import time

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools.missions import discover_missions
from tools.parts import SAVE_DIR

SFS_PATH = SAVE_DIR / "persistent.sfs"
LATEST_LOG = ROOT / "logs" / "latest.log"
KEY_RESOURCES = ("LiquidFuel", "Oxidizer", "LqdMethane", "LqdHydrogen", "MonoPropellant", "ElectricCharge", "Snacks", "Soil", "Ablator")

KSP_SITUATIONS = ("SrfLanded", "SrfSplashed", "FlyingLow", "FlyingHigh", "InSpaceLow", "InSpaceHigh")
ATMO_BODIES = frozenset({"Kerbin", "Duna", "Eve", "Laythe"})
KNOWN_BIOMES: dict[str, tuple[str, ...]] = {
    "Kerbin": (
        "Water",
        "Shores",
        "Grasslands",
        "Highlands",
        "Mountains",
        "Deserts",
        "Badlands",
        "Tundra",
        "IceCaps",
        "NorthernIceShelf",
        "SouthernIceShelf",
    ),
    "Mun": (
        "Midlands",
        "MidlandCraters",
        "Highlands",
        "HighlandCraters",
        "Lowlands",
        "Poles",
        "PolarLowlands",
        "PolarCrater",
        "NorthernBasin",
        "NorthwestCrater",
        "EastCrater",
        "EastFarsideCrater",
        "FarsideCrater",
        "FarsideBasin",
        "SouthwestCrater",
        "TwinCraters",
        "Canyons",
    ),
    "Minmus": (
        "Flats",
        "GreatFlats",
        "GreaterFlats",
        "LesserFlats",
        "Highlands",
        "Midlands",
        "Lowlands",
        "Slopes",
        "Poles",
    ),
    "Duna": (
        "Poles",
        "PolarHighlands",
        "PolarCraters",
        "Highlands",
        "Midlands",
        "Lowlands",
        "Craters",
        "MidlandSea",
        "MidlandCanyon",
        "EasternCanyon",
        "WesternCanyon",
        "NortheastBasin",
        "SouthernBasin",
        "NorthernShelf",
    ),
}
KEY_BIOME_EXPERIMENTS: tuple[tuple[str, tuple[str, ...], bool], ...] = (
    ("gravityScan", ("InSpaceHigh", "InSpaceLow", "SrfLanded"), False),
    ("atmosphereAnalysis", ("FlyingHigh", "FlyingLow", "SrfLanded"), True),
    ("temperatureScan", ("FlyingLow",), True),
    ("temperatureScan", ("SrfLanded",), False),
    ("seismicScan", ("SrfLanded",), False),
    ("crewReport", ("InSpaceLow", "SrfLanded"), False),
    ("surfaceSample", ("SrfLanded",), False),
)


_DEBUG_LINE_RE = re.compile(r"^(?:\d{4}-\d{2}-\d{2}\s+)?\d{2}:\d{2}:\d{2}(?:[.,]\d{1,6})?\s+DEBUG\b")


def _filter_event_lines(lines: list[str]) -> list[str]:
    """Filter out DEBUG lines while preserving INFO, SAFE, PROMPT, WARN, ERROR, ABORT, and unprefixed lines."""
    return [ln for ln in lines if not _DEBUG_LINE_RE.match(ln) and " DEBUG " not in ln]


def _print_latest_log(n_lines: int, events_only: bool) -> int:
    if not LATEST_LOG.exists():
        print(f"No flight log found at {LATEST_LOG}")
        return 1
    target_name = LATEST_LOG.resolve().name
    lines = LATEST_LOG.read_text(encoding="utf-8", errors="replace").splitlines()
    total = len(lines)
    if events_only:
        lines = _filter_event_lines(lines)
    count = max(1, n_lines)
    shown = lines[-count:]
    mode = "events" if events_only else "all"
    print(f"=== logs/latest.log -> {target_name} ({total} total lines, {len(shown)} {mode} shown) ===")
    for ln in shown:
        print(ln)
    return 0


def _load_sfs() -> str:
    if not SFS_PATH.is_file():
        raise FileNotFoundError(f"persistent.sfs not found at {SFS_PATH}")
    return SFS_PATH.read_text(encoding="utf-8", errors="replace")


def _parse_sfs_vessels(text: str) -> list[dict]:
    fs = text.find("FLIGHTSTATE")
    if fs == -1:
        return []
    out: list[dict] = []
    for raw in text[fs:].split("\t\tVESSEL\n")[1:]:
        m_name = re.search(r"^\t\t\tname = ([^\n]+)", raw, re.M)
        m_type = re.search(r"^\t\t\ttype = ([^\n]+)", raw, re.M)
        m_sit = re.search(r"^\t\t\tsit = ([^\n]+)", raw, re.M)
        m_pid = re.search(r"^\t\t\tpid = ([0-9a-f]+)", raw, re.M)
        if not m_name:
            continue
        crew = re.findall(r"^\t\t\t\tcrew = ([^\n]+)", raw, re.M)
        resources: dict[str, list[float]] = {}
        for rm in re.finditer(r"RESOURCE\s*\{\s*name = ([^\n]+)\s*amount = ([\d.eE+-]+)\s*maxAmount = ([\d.eE+-]+)", raw):
            rn, amt, mx = rm.group(1).strip(), float(rm.group(2)), float(rm.group(3))
            cur = resources.setdefault(rn, [0.0, 0.0])
            cur[0] += amt
            cur[1] += mx
        labs = []
        for lm in re.finditer(r"name = ModuleScienceLab\b", raw):
            chunk = raw[lm.start():lm.start() + 2000]
            d = re.search(r"dataStored = ([\d.eE+-]+)", chunk)
            s = re.search(r"storedScience = ([\d.eE+-]+)", chunk)
            if d or s:
                labs.append((float(d.group(1)) if d else 0.0, float(s.group(1)) if s else 0.0))
        m_sma = re.search(r"SMA = ([\d.eE+-]+)", raw)
        m_ecc = re.search(r"ECC = ([\d.eE+-]+)", raw)
        m_inc = re.search(r"INC = ([\d.eE+-]+)", raw)
        m_ref = re.search(r"REF = (\d+)", raw)
        out.append({
            "name": m_name.group(1).strip(),
            "type": m_type.group(1).strip() if m_type else "?",
            "sit": m_sit.group(1).strip() if m_sit else "?",
            "pid": m_pid.group(1).strip() if m_pid else "",
            "crew": [c.strip() for c in crew],
            "resources": resources,
            "labs": labs,
            "sma": float(m_sma.group(1)) if m_sma else 0.0,
            "ecc": float(m_ecc.group(1)) if m_ecc else 0.0,
            "inc": float(m_inc.group(1)) if m_inc else 0.0,
            "ref": int(m_ref.group(1)) if m_ref else -1,
            "raw": raw,
        })
    return out


_SFS_BOX_PARTS = frozenset({"ScienceBox", "restock-sciencebox-stack-1"})
_SFS_POD_HINTS = ("pod", "cockpit", "lander", "cabin", "command-", "mk1", "mk2", "mk3", "mk4")
_SFS_PROBE_HINTS = ("probe", "drone", "hecs", "okto", "stayputnik", "qbe", "rovemate")


def _iter_config_blocks(text: str, block_name: str) -> list[str]:
    """Extract brace-balanced ConfigNode block bodies matching `block_name`."""
    blocks: list[str] = []
    pat = re.compile(rf"(?:^|\n)[ \t]*{re.escape(block_name)}[ \t]*\r?\n?[ \t]*\{{")
    pos = 0
    n = len(text)
    while pos < n:
        m = pat.search(text, pos)
        if not m:
            break
        brace_start = m.end() - 1
        depth = 0
        end = -1
        for i in range(brace_start, n):
            ch = text[i]
            if ch == "{":
                depth += 1
            elif ch == "}":
                depth -= 1
                if depth == 0:
                    end = i
                    break
        if end == -1:
            blocks.append(text[brace_start + 1 :])
            break
        blocks.append(text[brace_start + 1 : end])
        pos = end + 1
    return blocks


def _parse_top_level_kv(block: str) -> list[tuple[str, str]]:
    """Return `(key, value)` pairs at brace depth 0 inside a ConfigNode block."""
    out: list[tuple[str, str]] = []
    depth = 0
    for line in block.splitlines():
        s = line.strip()
        if not s:
            continue
        opens = s.count("{")
        closes = s.count("}")
        if depth == 0 and "=" in s and "{" not in s and "}" not in s:
            k, v = s.split("=", 1)
            out.append((k.strip(), v.strip()))
        depth += opens - closes
    return out


def _parse_sfs_science_data_blocks(mod_block: str) -> list[dict]:
    items: list[dict] = []
    for sd in _iter_config_blocks(mod_block, "ScienceData"):
        kv = dict(_parse_top_level_kv(sd))
        sid = kv.get("subjectID", "").strip()
        if not sid:
            continue
        try:
            data_val = float(kv.get("data", "0") or 0.0)
        except ValueError:
            data_val = 0.0
        items.append({
            "subject_id": sid,
            "title": kv.get("title", "").strip() or sid,
            "data": data_val,
        })
    return items


def _classify_sfs_container_role(
    part_name: str,
    *,
    has_lab: bool,
    has_cmd: bool,
    min_crew: int,
    crew_count: int,
) -> str:
    norm = part_name.replace("_", ".")
    if part_name in _SFS_BOX_PARTS or norm in _SFS_BOX_PARTS:
        return "box"
    if has_lab:
        return "lab"
    low = part_name.lower()
    if crew_count > 0 or min_crew >= 1:
        return "pod"
    if any(h in low for h in _SFS_POD_HINTS) and not any(h in low for h in _SFS_PROBE_HINTS):
        return "pod"
    if has_cmd:
        return "probe"
    return "other"


def parse_sfs_vessel_containers(raw_vessel: str) -> dict:
    """Parse offline `persistent.sfs` vessel science containers, uncollected experiments, docked state, and duplicates."""
    docked = False
    containers: list[dict] = []
    uncollected: list[dict] = []

    for part_blk in _iter_config_blocks(raw_vessel, "PART"):
        kvs = _parse_top_level_kv(part_blk)
        part_name = next((v for k, v in kvs if k == "name"), "unknown")
        crew_list = [v for k, v in kvs if k == "crew"]
        mods = _iter_config_blocks(part_blk, "MODULE")

        parsed_mods: list[tuple[str, dict[str, str], str]] = []
        for mb in mods:
            mkv = dict(_parse_top_level_kv(mb))
            mname = mkv.get("name", "")
            parsed_mods.append((mname, mkv, mb))
            if mname == "ModuleDockingNode":
                st = mkv.get("state", "").lower()
                if st.startswith("docked"):
                    docked = True

        has_lab = any(mn == "ModuleScienceLab" for mn, _, _ in parsed_mods)
        has_cmd = any(mn == "ModuleCommand" for mn, _, _ in parsed_mods)
        min_crew = 0
        for mn, mkv, _ in parsed_mods:
            if mn == "ModuleCommand":
                try:
                    min_crew = max(min_crew, int(float(mkv.get("minimumCrew", "0") or 0)))
                except ValueError:
                    pass

        role = _classify_sfs_container_role(
            part_name,
            has_lab=has_lab,
            has_cmd=has_cmd,
            min_crew=min_crew,
            crew_count=len(crew_list),
        )

        for mn, mkv, mb in parsed_mods:
            if mn == "ModuleScienceContainer":
                items = _parse_sfs_science_data_blocks(mb)
                containers.append({
                    "part": part_name,
                    "role": role,
                    "count": len(items),
                    "items": items,
                })
            elif mn == "ModuleScienceExperiment":
                items = _parse_sfs_science_data_blocks(mb)
                for item in items:
                    uncollected.append({
                        "part": part_name,
                        "inoperable": mkv.get("Inoperable", "").lower() == "true",
                        "subject_id": item["subject_id"],
                        "title": item["title"],
                        "data": item["data"],
                    })

    subject_counts: Counter[str] = Counter()
    for c in containers:
        for item in c["items"]:
            subject_counts[item["subject_id"]] += 1

    total_stored = sum(c["count"] for c in containers)
    duplicate_subjects = sorted(sid for sid, cnt in subject_counts.items() if cnt >= 2)
    single_copy_subjects = sorted(sid for sid, cnt in subject_counts.items() if cnt == 1)

    return {
        "docked": docked,
        "containers": containers,
        "uncollected": uncollected,
        "total_stored": total_stored,
        "unique_subjects": len(subject_counts),
        "duplicate_subjects": duplicate_subjects,
        "single_copy_subjects": single_copy_subjects,
        "subject_counts": dict(subject_counts),
    }


def _print_sfs_vessel_containers(v: dict, info: dict | None = None) -> None:
    data = info if info is not None else parse_sfs_vessel_containers(v.get("raw", ""))
    dock_tag = "DOCKED" if data["docked"] else "solo"
    print(f"\n=== SCIENCE CONTAINERS: {v['name']} ({v['sit']}, {dock_tag}) ===")
    if not data["containers"] and not data["uncollected"]:
        print("  No ModuleScienceContainer or uncollected experiment data.")
        return

    boxes = [c for c in data["containers"] if c["role"] == "box"]
    passive = [c for c in data["containers"] if c["role"] != "box"]
    print(
        f"  Summary   : {len(boxes)} active box(es), {len(passive)} passive container(s) | "
        f"{data['total_stored']} stored ({data['unique_subjects']} unique, "
        f"{len(data['duplicate_subjects'])} with >=2 copies, {len(data['single_copy_subjects'])} single-copy) | "
        f"{len(data['uncollected'])} uncollected on sensor(s)"
    )
    for idx, c in enumerate(data["containers"]):
        print(f"  [{idx}] [{c['role']:5s}] {c['part']}: {c['count']} stored")
        for item in c["items"][:8]:
            print(f"      - {item['subject_id']} ({item['data']:.1f} data)")
        if len(c["items"]) > 8:
            print(f"      ... +{len(c['items']) - 8} more")

    if data["uncollected"]:
        print(f"  Uncollected Sensor Data ({len(data['uncollected'])}):")
        for u in data["uncollected"]:
            inop = " [inoperable]" if u["inoperable"] else ""
            print(f"    - {u['part']}: {u['subject_id']} ({u['data']:.1f} data){inop}")


def _fmt_met(seconds: float) -> str:
    sec = max(0, int(round(seconds)))
    day_s = 6 * 3600
    d, rem = divmod(sec, day_s)
    h, rem = divmod(rem, 3600)
    m, s = divmod(rem, 60)
    if d > 0:
        return f"{d}d {h:02d}h {m:02d}m {s:02d}s"
    return f"{h:02d}h {m:02d}m {s:02d}s"


def _list_telemetry_files(*, root: Path = ROOT) -> list[tuple[str, Path]]:
    """Discover Schema v2 JSONL telemetry files across active and archived mission log directories."""
    base_root = root.resolve()
    mdir = base_root / "missions"
    seen: set[Path] = set()
    found: list[tuple[str, Path]] = []

    def _add_dir(slug: str, log_dir: Path) -> None:
        if not log_dir.is_dir():
            return
        for jf in sorted(log_dir.glob("*.jsonl")):
            if not jf.is_file():
                continue
            resolved = jf.resolve()
            if resolved in seen:
                continue
            seen.add(resolved)
            found.append((slug, resolved))

    for entry in discover_missions(root=base_root):
        if entry.group and entry.group != "archive":
            _add_dir(entry.group, mdir / entry.group / "logs")

    if mdir.is_dir():
        for child in sorted(mdir.iterdir()):
            if child.is_dir() and not child.name.startswith(("_", ".")):
                _add_dir(child.name, child / "logs")

    return found


def resolve_telemetry_path(spec: str | None = None, *, root: Path = ROOT) -> Path | None:
    """Resolve a `--telemetry` argument (`None`/`latest`, file path, directory, or mission slug) to a `.jsonl` path."""
    raw = (spec or "latest").strip()
    if raw and raw.lower() != "latest":
        cand = Path(raw).expanduser()
        if cand.is_file():
            return cand.resolve()
        rel_cand = (root / raw).resolve()
        if rel_cand.is_file():
            return rel_cand
        for d in (cand, rel_cand):
            if d.is_dir():
                sub = d / "logs" if (d / "logs").is_dir() else d
                files = [p for p in sub.glob("*.jsonl") if p.is_file()]
                if files:
                    files.sort(key=lambda p: (p.stat().st_mtime, p.name), reverse=True)
                    return files[0].resolve()

    all_files = _list_telemetry_files(root=root)
    if not all_files:
        return None

    def _sort_key(item: tuple[str, Path]) -> tuple[float, str]:
        p = item[1]
        try:
            mt = p.stat().st_mtime
        except OSError:
            mt = 0.0
        return (mt, p.name)

    if not raw or raw.lower() == "latest":
        all_files.sort(key=_sort_key, reverse=True)
        return all_files[0][1]

    q = raw.lower()
    exact_slug = [item for item in all_files if item[0].lower() == q]
    if exact_slug:
        exact_slug.sort(key=_sort_key, reverse=True)
        return exact_slug[0][1]

    partial = [item for item in all_files if q in item[0].lower() or q in item[1].stem.lower()]
    if partial:
        partial.sort(key=_sort_key, reverse=True)
        return partial[0][1]

    return None


def summarize_telemetry(path: Path) -> dict:
    """Parse a Schema v2 `.jsonl` flight recording and return a structured summary dict."""
    meta: dict = {}
    samples: list[dict] = []
    events: list[dict] = []

    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        s = line.strip()
        if not s:
            continue
        try:
            rec = json.loads(s)
        except json.JSONDecodeError:
            continue
        if not isinstance(rec, dict):
            continue
        rtype = rec.get("type")
        if rtype == "meta" and not meta:
            meta = rec
        elif rtype == "sample":
            samples.append(rec)
        elif rtype == "event":
            events.append(rec)

    def _f(rec: dict, key: str, default: float = 0.0) -> float:
        val = rec.get(key, default)
        try:
            f = float(val)
            return f if math.isfinite(f) else default
        except (TypeError, ValueError):
            return default

    ut_candidates: list[float] = []
    if "ut_start" in meta:
        ut_candidates.append(_f(meta, "ut_start", 0.0))
    for rec in samples:
        if "ut" in rec:
            ut_candidates.append(_f(rec, "ut", 0.0))
    for rec in events:
        if "ut" in rec:
            ut_candidates.append(_f(rec, "ut", 0.0))

    ut_start = ut_candidates[0] if ut_candidates else 0.0
    ut_end = max(ut_candidates) if ut_candidates else ut_start
    met_s = max(0.0, ut_end - ut_start)

    bodies: list[str] = []
    for rec in samples:
        b = str(rec.get("body") or "").strip()
        if b and (not bodies or bodies[-1] != b):
            if b not in bodies:
                bodies.append(b)
    if not bodies and meta.get("body"):
        bodies.append(str(meta["body"]))

    overall = {
        "max_alt_km": 0.0,
        "min_alt_km": 0.0,
        "max_spd_ms": 0.0,
        "max_mach": 0.0,
        "max_q_kpa": 0.0,
        "max_g": 0.0,
        "max_skin_k": 0.0,
    }
    phase_map: dict[str, dict] = {}
    phase_order: list[str] = []

    if samples:
        overall["min_alt_km"] = float("inf")
        for srec in samples:
            alt_km = _f(srec, "alt") / 1000.0
            spd = _f(srec, "spd")
            mach = _f(srec, "mach")
            q_kpa = _f(srec, "q_kpa", -1.0)
            if q_kpa < 0.0:
                q_kpa = _f(srec, "q_pa") / 1000.0
            g_val = _f(srec, "g")
            skin_k = _f(srec, "skin_k")
            t_val = _f(srec, "t")

            overall["max_alt_km"] = max(overall["max_alt_km"], alt_km)
            overall["min_alt_km"] = min(overall["min_alt_km"], alt_km)
            overall["max_spd_ms"] = max(overall["max_spd_ms"], spd)
            overall["max_mach"] = max(overall["max_mach"], mach)
            overall["max_q_kpa"] = max(overall["max_q_kpa"], q_kpa)
            overall["max_g"] = max(overall["max_g"], g_val)
            overall["max_skin_k"] = max(overall["max_skin_k"], skin_k)

            ph = str(srec.get("phase") or "unknown")
            if ph not in phase_map:
                phase_order.append(ph)
                phase_map[ph] = {
                    "phase": ph,
                    "samples": 0,
                    "t_first": t_val,
                    "t_last": t_val,
                    "max_alt_km": alt_km,
                    "max_spd_ms": spd,
                    "max_mach": mach,
                    "max_q_kpa": q_kpa,
                    "max_g": g_val,
                    "max_skin_k": skin_k,
                }
            pm = phase_map[ph]
            pm["samples"] += 1
            pm["t_last"] = max(pm["t_last"], t_val)
            pm["max_alt_km"] = max(pm["max_alt_km"], alt_km)
            pm["max_spd_ms"] = max(pm["max_spd_ms"], spd)
            pm["max_mach"] = max(pm["max_mach"], mach)
            pm["max_q_kpa"] = max(pm["max_q_kpa"], q_kpa)
            pm["max_g"] = max(pm["max_g"], g_val)
            pm["max_skin_k"] = max(pm["max_skin_k"], skin_k)

        if not math.isfinite(overall["min_alt_km"]):
            overall["min_alt_km"] = 0.0

    phase_peaks = [
        {
            "phase": ph,
            "samples": phase_map[ph]["samples"],
            "dt_s": max(0.0, phase_map[ph]["t_last"] - phase_map[ph]["t_first"]),
            "max_alt_km": phase_map[ph]["max_alt_km"],
            "max_spd_ms": phase_map[ph]["max_spd_ms"],
            "max_mach": phase_map[ph]["max_mach"],
            "max_q_kpa": phase_map[ph]["max_q_kpa"],
            "max_g": phase_map[ph]["max_g"],
            "max_skin_k": phase_map[ph]["max_skin_k"],
        }
        for ph in phase_order
    ]

    if samples:
        first_s = samples[0]
        last_s = samples[-1]
        ec_vals = [_f(s, "ec_pct") for s in samples]
        resources = {
            "fuel_start": _f(first_s, "fuel"),
            "fuel_end": _f(last_s, "fuel"),
            "fuel_delta": _f(last_s, "fuel") - _f(first_s, "fuel"),
            "fuel_pct_start": _f(first_s, "fuel_pct"),
            "fuel_pct_end": _f(last_s, "fuel_pct"),
            "fuel_pct_delta": _f(last_s, "fuel_pct") - _f(first_s, "fuel_pct"),
            "ec_pct_start": _f(first_s, "ec_pct"),
            "ec_pct_end": _f(last_s, "ec_pct"),
            "ec_pct_min": min(ec_vals),
            "ec_pct_delta": _f(last_s, "ec_pct") - _f(first_s, "ec_pct"),
            "dv_start": _f(first_s, "dv"),
            "dv_end": _f(last_s, "dv"),
            "dv_delta": _f(last_s, "dv") - _f(first_s, "dv"),
        }
        final_state = {
            "phase": str(last_s.get("phase") or "?"),
            "body": str(last_s.get("body") or "?"),
            "sit": str(last_s.get("sit") or "?"),
            "alt_km": _f(last_s, "alt") / 1000.0,
            "radar_m": _f(last_s, "radar", _f(last_s, "agl")),
            "spd_ms": _f(last_s, "spd"),
            "ap_km": _f(last_s, "ap") / 1000.0,
            "pe_km": _f(last_s, "pe") / 1000.0,
            "lat": _f(last_s, "lat"),
            "lon": _f(last_s, "lon"),
            "biome": str(last_s.get("biome") or ""),
            "fuel": _f(last_s, "fuel"),
            "fuel_pct": _f(last_s, "fuel_pct"),
            "ec_pct": _f(last_s, "ec_pct"),
            "dv": _f(last_s, "dv"),
        }
    else:
        resources = {
            "fuel_start": 0.0,
            "fuel_end": 0.0,
            "fuel_delta": 0.0,
            "fuel_pct_start": 0.0,
            "fuel_pct_end": 0.0,
            "fuel_pct_delta": 0.0,
            "ec_pct_start": 0.0,
            "ec_pct_end": 0.0,
            "ec_pct_min": 0.0,
            "ec_pct_delta": 0.0,
            "dv_start": 0.0,
            "dv_end": 0.0,
            "dv_delta": 0.0,
        }
        final_state = None

    event_timeline = [
        {
            "t": _f(ev, "t"),
            "ut": _f(ev, "ut"),
            "phase": str(ev.get("phase") or "?"),
            "body": str(ev.get("body") or "?"),
            "category": str(ev.get("category") or "event"),
            "label": str(ev.get("label") or ""),
            "alt_km": _f(ev, "alt") / 1000.0,
            "spd_ms": _f(ev, "spd"),
        }
        for ev in events
    ]

    return {
        "path": str(path),
        "mission": str(meta.get("mission") or path.stem),
        "vessel": str(meta.get("vessel") or "Unknown"),
        "kind": str(meta.get("kind") or "mission"),
        "schema": int(meta.get("schema", meta.get("version", 0)) or 0),
        "started_at": str(meta.get("started_at") or ""),
        "ut_start": ut_start,
        "ut_end": ut_end,
        "met_s": met_s,
        "sample_count": len(samples),
        "event_count": len(events),
        "bodies": bodies,
        "overall_peaks": overall,
        "phase_peaks": phase_peaks,
        "resources": resources,
        "final": final_state,
        "events": event_timeline,
    }


def _print_telemetry_summary(summary: dict) -> None:
    p = Path(summary["path"])
    print(f"\n=== TELEMETRY SUMMARY: {summary['mission']} ({p.name}) ===")
    print(
        f"  Vessel  : {summary['vessel']} | kind={summary['kind']} | schema=v{summary['schema']} | "
        f"{summary['sample_count']} samples, {summary['event_count']} events"
    )
    print(
        f"  Window  : {_fmt_kerbin_ut(summary['ut_start'])} -> {_fmt_kerbin_ut(summary['ut_end'])} "
        f"| MET {_fmt_met(summary['met_s'])} ({summary['met_s']:.1f} s)"
    )
    print(f"  Bodies  : {', '.join(summary['bodies']) or '(none)'}")

    ov = summary["overall_peaks"]
    print(
        f"  Peaks   : Alt {ov['max_alt_km']:.2f} km (min {ov['min_alt_km']:.2f} km) | "
        f"Spd {ov['max_spd_ms']:.1f} m/s | M{ov['max_mach']:.2f} | "
        f"Max-Q {ov['max_q_kpa']:.2f} kPa | {ov['max_g']:.2f} g | Skin {ov['max_skin_k']:.0f} K"
    )

    res = summary["resources"]
    print(
        f"  Prop/EC : Fuel {res['fuel_start']:.1f} -> {res['fuel_end']:.1f} ({res['fuel_delta']:+.1f}) | "
        f"Fuel% {res['fuel_pct_start']:.1f}% -> {res['fuel_pct_end']:.1f}% ({res['fuel_pct_delta']:+.1f}%) | "
        f"EC {res['ec_pct_start']:.1f}% -> {res['ec_pct_end']:.1f}% (min {res['ec_pct_min']:.1f}%) | "
        f"dV {res['dv_start']:.0f} -> {res['dv_end']:.0f} m/s ({res['dv_delta']:+.0f})"
    )

    if summary["phase_peaks"]:
        print("\n  Per-Phase Peaks:")
        for pp in summary["phase_peaks"]:
            print(
                f"    - {pp['phase']:14s} ({pp['samples']:3d} smp, {pp['dt_s']:6.0f}s): "
                f"Alt {pp['max_alt_km']:7.2f} km | Spd {pp['max_spd_ms']:6.1f} m/s | "
                f"M{pp['max_mach']:4.2f} | Q {pp['max_q_kpa']:5.2f} kPa | "
                f"{pp['max_g']:4.2f} g | Skin {pp['max_skin_k']:4.0f} K"
            )

    fin = summary["final"]
    if fin is not None:
        print(
            f"\n  Final   : {fin['sit']} @ {fin['body']} (phase={fin['phase']}, biome={fin['biome'] or '?'}) | "
            f"Alt {fin['alt_km']:.2f} km (radar {fin['radar_m']:.1f} m) | Spd {fin['spd_ms']:.1f} m/s | "
            f"Ap {fin['ap_km']:.1f} x Pe {fin['pe_km']:.1f} km | ({fin['lat']:+.3f}, {fin['lon']:+.3f})"
        )

    if summary["events"]:
        print(f"\n  Event Timeline ({len(summary['events'])}):")
        for ev in summary["events"]:
            print(
                f"    T+{ev['t']:8.1f}s [{ev['phase']:11s}] ({ev['category']}) {ev['label']} "
                f"[Alt {ev['alt_km']:.1f} km, {ev['spd_ms']:.0f} m/s]"
            )


def _print_live_containers(conn) -> int:
    """Print live active-vessel science containers, roles, docked status, and uncollected experiment data."""
    scene = conn.krpc.game_scene.name
    if scene != "flight":
        print(f"Live --containers requires flight scene (currently {scene}).")
        return 1

    from fsw.science import _is_vessel_docked, list_science_containers

    v = conn.space_center.active_vessel
    body_name = v.orbit.body.name
    docked = _is_vessel_docked(v)
    containers = list_science_containers(v)
    boxes = [c for c in containers if c.role == "box"]
    passive = [c for c in containers if c.role != "box"]

    print(f"\n=== LIVE SCIENCE CONTAINERS: {v.name} ({v.situation.name} @ {body_name}, {'DOCKED' if docked else 'solo'}) ===")
    print(f"  Active Boxes : {len(boxes)} | Passive Containers : {len(passive)}")
    if not containers:
        print("  (No ModuleScienceContainer parts found)")
    for idx, c in enumerate(containers):
        print(f"  [{idx}] [{c.role:5s}] {c.title} ({c.name}): {c.stored_count} stored")

    uncollected: list[str] = []
    for exp in getattr(v.parts, "experiments", ()) or ():
        try:
            if not exp.has_data:
                continue
            subj = getattr(exp, "science_subject", None)
            stitle = getattr(subj, "title", None) or exp.name
            flags = []
            if getattr(exp, "inoperable", False):
                flags.append("inoperable")
            if getattr(getattr(exp, "part", None), "shielded", False) is True:
                flags.append("shielded")
            fstr = f" [{'/'.join(flags)}]" if flags else ""
            uncollected.append(f"{exp.title} ({exp.name}): {stitle}{fstr}")
        except Exception:
            continue

    print(f"  Uncollected  : {len(uncollected)} sensor(s) holding data")
    for line in uncollected:
        print(f"    - {line}")
    return 0


def _print_sfs_science(text: str, vessels: list[dict]) -> None:
    m_sci = re.search(r"name = ResearchAndDevelopment[\s\S]{0,200}?sci = ([\d.eE+-]+)", text)
    banked = float(m_sci.group(1)) if m_sci else 0.0
    print(f"Banked Science : {banked:.1f}")
    pending_total = 0.0
    for v in vessels:
        for data_stored, sci_stored in v["labs"]:
            pend = data_stored * 5.0 + sci_stored
            pending_total += pend
            print(f"  Lab on {v['name']}: data={data_stored:.1f} (~{data_stored * 5.0:.0f} sci) | stored={sci_stored:.1f} sci")
    print(f"Total w/ Labs  : {banked + pending_total:.1f}")


def _extract_rnd_block(text: str) -> str:
    m = re.search(r"SCENARIO\s*\{\s*name = ResearchAndDevelopment\b", text)
    if not m:
        return ""
    brace_start = text.find("{", m.start())
    if brace_start == -1:
        return ""
    depth = 0
    for i in range(brace_start, len(text)):
        ch = text[i]
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return text[brace_start : i + 1]
    return text[brace_start:]


def _parse_sfs_science_entries(text: str) -> list[dict]:
    rnd = _extract_rnd_block(text)
    if not rnd:
        return []
    entries: list[dict] = []
    for m in re.finditer(r"\bScience\s*\{([^{}]*)\}", rnd):
        blk = m.group(1)
        m_id = re.search(r"^\s*id\s*=\s*([^\n]+)", blk, re.M)
        m_sci = re.search(r"^\s*sci\s*=\s*([\d.eE+-]+)", blk, re.M)
        m_cap = re.search(r"^\s*cap\s*=\s*([\d.eE+-]+)", blk, re.M)
        if not m_id:
            continue
        entries.append(
            {
                "id": m_id.group(1).strip(),
                "sci": float(m_sci.group(1)) if m_sci else 0.0,
                "cap": float(m_cap.group(1)) if m_cap else 0.0,
            }
        )
    return entries


def _split_science_id(sid: str, body_name: str) -> tuple[str, str, str] | None:
    if "@" not in sid:
        return None
    exp, rest = sid.split("@", 1)
    if not rest.lower().startswith(body_name.lower()):
        return None
    tail = rest[len(body_name) :]
    for sit in KSP_SITUATIONS:
        if tail.startswith(sit):
            return exp, sit, tail[len(sit) :]
    if exp == "recovery" and tail:
        return exp, tail, ""
    return None


def _print_biome_group(
    exp: str,
    sit: str,
    records: dict[str, tuple[float, float]],
    std_biomes: tuple[str, ...] | None,
) -> None:
    done: list[str] = []
    partial: list[tuple[str, float, float, float]] = []
    for bname, (sci, cap) in sorted(records.items()):
        if sci <= 0.0:
            continue
        if cap > 0.0 and sci >= cap - 0.5:
            done.append(bname)
        else:
            rem = max(0.0, cap - sci)
            partial.append((bname, sci, cap, rem))

    recorded_pos = {b for b, (sci, _) in records.items() if sci > 0.0}
    if std_biomes is not None:
        std_set = set(std_biomes)
        std_done = sum(1 for b in done if b in std_set)
        extra_done = sum(1 for b in done if b not in std_set)
        untouched = [b for b in std_biomes if b not in recorded_pos]
        extra_note = f" +{extra_done} extra" if extra_done else ""
        hdr_stat = f"{std_done}/{len(std_biomes)} done{extra_note}"
        if partial:
            hdr_stat += f", {len(partial)} partial"
    else:
        untouched = []
        hdr_stat = f"{len(done)} done"
        if partial:
            hdr_stat += f", {len(partial)} partial"

    print(f"  {exp} @ {sit}  [{hdr_stat}]")
    if done:
        print(f"    Done ({len(done)})      : {', '.join(done)}")
    if partial:
        p_str = ", ".join(f"{b} ({sci:.1f}/{cap:.1f}, +{rem:.1f} left)" for b, sci, cap, rem in partial)
        print(f"    Partial ({len(partial)})   : {p_str}")
    if untouched:
        print(f"    Untouched ({len(untouched)}) : {', '.join(untouched)}")


def _print_sfs_biomes(text: str, body_query: str) -> int:
    q_low = body_query.strip().lower()
    body_name = next((b for b in KNOWN_BIOMES if b.lower() == q_low), None)
    entries = _parse_sfs_science_entries(text)
    if body_name is None:
        # Try matching any body capitalization present in persistent.sfs
        body_name = body_query.strip().capitalize()
        for e in entries:
            if "@" not in e["id"]:
                continue
            rest = e["id"].split("@", 1)[1]
            if rest.lower().startswith(q_low):
                body_name = rest[: len(q_low)]
                break

    biome_map: dict[tuple[str, str], dict[str, tuple[float, float]]] = {}
    global_map: dict[tuple[str, str], tuple[float, float]] = {}
    total_sci = 0.0
    total_cap = 0.0
    partial_rem = 0.0
    total_subjects = 0
    zero_sci_subjects = 0

    for e in entries:
        parsed = _split_science_id(e["id"], body_name)
        if parsed is None:
            continue
        exp, sit, biome = parsed
        sci, cap = e["sci"], e["cap"]
        if sci <= 0.0:
            zero_sci_subjects += 1
            continue
        total_subjects += 1
        total_sci += sci
        total_cap += cap
        if cap > 0.0 and sci < cap - 0.5:
            partial_rem += cap - sci
        if biome:
            biome_map.setdefault((exp, sit), {})[biome] = (sci, cap)
        else:
            global_map[(exp, sit)] = (sci, cap)

    std_biomes = KNOWN_BIOMES.get(body_name)
    if total_subjects == 0 and zero_sci_subjects == 0 and std_biomes is None:
        print(f"No science records found for body '{body_query}' in persistent.sfs.")
        return 1

    biome_note = f"{len(std_biomes)} stock biomes" if std_biomes else "custom/unlisted biomes"
    zero_note = f" (+{zero_sci_subjects} at 0 sci)" if zero_sci_subjects else ""
    print(f"\n=== BIOME SCIENCE AUDIT: {body_name} ({biome_note}) ===")
    print(
        f"  Recorded subjects : {total_subjects}{zero_note} | "
        f"Earned {total_sci:.1f} / {total_cap:.1f} sci (+{partial_rem:.1f} remaining on partial)"
    )

    shown_keys: set[tuple[str, str]] = set()
    if std_biomes is not None:
        has_atmo = body_name in ATMO_BODIES
        print("\nKey Biome-Specific Experiments:")
        for exp, sits, atmo_only in KEY_BIOME_EXPERIMENTS:
            if atmo_only and not has_atmo:
                continue
            for sit in sits:
                key = (exp, sit)
                shown_keys.add(key)
                _print_biome_group(exp, sit, biome_map.get(key, {}), std_biomes)

    other_biome_keys = sorted(k for k in biome_map if k not in shown_keys)
    if other_biome_keys:
        print("\nOther Recorded Biome-Specific Experiments:")
        for exp, sit in other_biome_keys:
            _print_biome_group(exp, sit, biome_map[(exp, sit)], std_biomes if sit != "SrfSplashed" else None)

    if global_map:
        g_done: list[str] = []
        g_partial: list[str] = []
        for (exp, sit), (sci, cap) in sorted(global_map.items()):
            if cap > 0.0 and sci >= cap - 0.5:
                g_done.append(f"{exp}@{sit}")
            else:
                rem = max(0.0, cap - sci)
                g_partial.append(f"{exp}@{sit} ({sci:.1f}/{cap:.1f}, +{rem:.1f} left)")
        print(f"\nGlobal / Non-Biome Subjects ({len(g_done)} done, {len(g_partial)} partial):")
        if g_partial:
            for item in g_partial:
                print(f"  Partial : {item}")
        if g_done:
            print(f"  Done    : {', '.join(g_done)}")
    return 0


def _print_sfs_vessel(v: dict) -> None:
    print(f"\n=== {v['name']} ({v['type']}, {v['sit']}) ===")
    if v["crew"]:
        print(f"  Crew ({len(v['crew'])}) : {', '.join(v['crew'])}")
    if v["sma"] > 0 and v["ref"] == 1:
        r_ap = v["sma"] * (1.0 + v["ecc"])
        r_pe = v["sma"] * (1.0 - v["ecc"])
        print(f"  Kerbin Orbit: Ap {(r_ap - 600e3)/1e3:.1f} km x Pe {(r_pe - 600e3)/1e3:.1f} km | Inc {v['inc']:.2f} deg")
    elif v["sma"] > 0:
        print(f"  Orbit (REF={v['ref']}): SMA {v['sma']/1e3:.1f} km | ECC {v['ecc']:.4f} | Inc {v['inc']:.2f} deg")
    for rname in KEY_RESOURCES:
        if rname in v["resources"]:
            amt, mx = v["resources"][rname]
            print(f"  {rname:15s}: {amt:8.1f} / {mx:8.1f}")
    for data_stored, sci_stored in v["labs"]:
        print(f"  Science Lab    : data={data_stored:.1f} (~{data_stored * 5.0:.0f} sci) | stored={sci_stored:.1f} sci")


def _run_offline(args: argparse.Namespace) -> int:
    text = _load_sfs()
    vessels = _parse_sfs_vessels(text)
    rc = 0
    if args.science:
        _print_sfs_science(text, vessels)
        if not (args.vessel or args.save or args.biomes):
            return 0
    if args.biomes:
        rc = _print_sfs_biomes(text, args.biomes)
        if not (args.vessel or args.save):
            return rc
    if args.save:
        m_f = re.search(r"name = Funding[\s\S]{0,120}?funds = ([\d.eE+-]+)", text)
        m_s = re.search(r"name = ResearchAndDevelopment[\s\S]{0,120}?sci = ([\d.eE+-]+)", text)
        m_r = re.search(r"name = Reputation[\s\S]{0,120}?rep = ([\d.eE+-]+)", text)
        print(f"Funds   : {float(m_f.group(1)):,.0f}" if m_f else "Funds   : ?")
        print(f"Science : {float(m_s.group(1)):.1f}" if m_s else "Science : ?")
        print(f"Rep     : {float(m_r.group(1)):.1f}" if m_r else "Rep     : ?")
        debris = sum(1 for v in vessels if v["type"] == "Debris")
        print(f"Vessels : {len(vessels)} total ({debris} Debris)")
        for v in vessels:
            if v["crew"] or v["type"] == "Station":
                _print_sfs_vessel(v)
                if args.containers:
                    _print_sfs_vessel_containers(v)
            elif args.containers and v["type"] != "Debris":
                cinfo = parse_sfs_vessel_containers(v.get("raw", ""))
                if cinfo["total_stored"] > 0 or cinfo["uncollected"] or any(c["role"] == "box" for c in cinfo["containers"]):
                    _print_sfs_vessel_containers(v, cinfo)
    if args.vessel:
        q = args.vessel.lower()
        matches = [v for v in vessels if q in v["name"].lower() and v["type"] != "Debris"]
        if not matches:
            print(f"No non-debris vessel matching '{args.vessel}' in persistent.sfs.")
            return 1
        for v in matches:
            _print_sfs_vessel(v)
            if args.containers:
                _print_sfs_vessel_containers(v)
    return 0


def _vorb(mu: float, r: float, a: float) -> float:
    return math.sqrt(mu * (2.0 / r - 1.0 / a))


def _print_active_vessel(conn, dv_to_km: float | None, deorbit_pe_km: float | None) -> None:
    sc = conn.space_center
    v = sc.active_vessel
    o = v.orbit
    body = o.body
    mu = body.gravitational_parameter
    rad = body.equatorial_radius
    flt = v.flight()
    alt_km = flt.mean_altitude / 1000.0
    ap_km = o.apoapsis_altitude / 1000.0
    pe_km = o.periapsis_altitude / 1000.0
    inc_deg = math.degrees(o.inclination)

    print(f"\n=== ACTIVE VESSEL: {v.name} ({v.situation.name} @ {body.name}) ===")
    print(f"  Orbit  : Alt {alt_km:.1f} km | Ap {ap_km:.1f} km x Pe {pe_km:.1f} km | Inc {inc_deg:.2f} deg | Period {o.period/60:.1f} min")
    if v.situation.name in ("landed", "pre_launch", "splashed"):
        terrain_m = body.surface_height(flt.latitude, flt.longitude)
        deck_m = flt.mean_altitude - flt.surface_altitude
        print(
            f"  Surface: lat={flt.latitude:.6f}, lon={flt.longitude:.6f} | "
            f"ASL {flt.mean_altitude:.2f} m | radar {flt.surface_altitude:.2f} m | "
            f"deck {deck_m:.2f} m | elev {flt.elevation:.2f} m | terrain {terrain_m:.2f} m"
        )
    print(f"  Mass   : {v.mass/1e3:.2f} t wet ({v.dry_mass/1e3:.2f} t structural dry) | Crew {v.crew_count} | Stage {v.control.current_stage}")

    if v.crew_count > 0:
        by_part: dict[str, list[str]] = {}
        for cm in v.crew:
            ptitle = cm.part.title if cm.part else "?"
            by_part.setdefault(ptitle, []).append(f"{cm.name} ({cm.trait})")
        print("  Crew   :")
        for ptitle, names in by_part.items():
            print(f"    - {ptitle}: {', '.join(names)}")

    from fsw.connection import FlightContext, stage_dv_snapshot

    ctx = FlightContext(conn=conn)
    snap = stage_dv_snapshot(ctx, vessel=v, current_stage=v.control.current_stage)
    if snap is not None:
        active_dv, total_dv = snap
        print(f"  dV     : stage={active_dv:.0f} m/s | total={total_dv:.0f} m/s")

    engs = [(e.part.title, e.active, e.has_fuel, e.vacuum_specific_impulse) for e in v.parts.engines]
    if engs:
        parts_s = ", ".join(f"{t} ({'ON' if a else 'off'}{'' if hf else '/DRY'}, {isp:.0f}s)" for t, a, hf, isp in engs)
        print(f"  Engines: {parts_s}")

    res_bits = []
    for rn in KEY_RESOURCES:
        mx = v.resources.max(rn)
        if mx > 0.01:
            res_bits.append(f"{rn}={v.resources.amount(rn):.1f}/{mx:.0f}")
    if res_bits:
        print(f"  Res    : {' | '.join(res_bits)}")

    sps = list(v.parts.solar_panels)
    ants = [a for a in v.parts.antennas if a.deployable]
    if sps or ants:
        sp_ret = sum(1 for s in sps if s.deployable)
        sp_ext = sum(1 for s in sps if s.deployed)
        ant_ext = sum(1 for a in ants if a.deployed)
        print(f"  Deploy : Solar {sp_ext}/{len(sps)} ext ({sp_ret} retractable) | Antennas {ant_ext}/{len(ants)} ext | Sig {v.comms.signal_strength*100:.0f}%")

    mp = v.resources.amount("MonoPropellant")
    rcs_dv = 240.0 * 9.80665 * math.log(v.mass / (v.mass - mp * 4.0)) if mp > 0.1 and v.mass > mp * 4.0 else 0.0
    if mp > 0.1:
        print(f"  RCS dV : ~{rcs_dv:.0f} m/s unstaged ({mp:.1f} MP @ 240s)")

    if dv_to_km is not None:
        r_ap, r_pe, r_t = o.apoapsis, o.periapsis, rad + dv_to_km * 1000.0
        a0 = 0.5 * (r_ap + r_pe)
        a1 = 0.5 * (r_ap + r_t)
        b1 = abs(_vorb(mu, r_ap, a0) - _vorb(mu, r_ap, a1))
        b2 = abs(_vorb(mu, r_t, a1) - math.sqrt(mu / r_t))
        print(f"  Hohmann -> {dv_to_km:.0f} km: {b1:.1f} + {b2:.1f} = {b1 + b2:.1f} m/s (from Ap {ap_km:.1f} km)")

    if deorbit_pe_km is not None:
        r_ap, r_pe, r_d = o.apoapsis, o.periapsis, rad + deorbit_pe_km * 1000.0
        v_ap = _vorb(mu, r_ap, 0.5 * (r_ap + r_pe))
        dv_d = max(0.0, v_ap - _vorb(mu, r_ap, 0.5 * (r_ap + r_d)))
        print(f"  Deorbit -> Pe {deorbit_pe_km:.0f} km (at Ap {ap_km:.1f} km): {dv_d:.1f} m/s")


def _fmt_kerbin_ut(ut_s: float) -> str:
    """Format KSP UT seconds as 'Y<yr> D<day> HH:MM' (6h days, 426d years)."""
    sec = max(0, int(ut_s))
    day_s = 6 * 3600
    year_s = 426 * day_s
    y = sec // year_s + 1
    rem = sec % year_s
    d = rem // day_s + 1
    rem %= day_s
    h = rem // 3600
    m = (rem % 3600) // 60
    return f"Y{y} D{d:03d} {h:02d}:{m:02d}"


def _describe_encounter(node, target_name: str, dep_ut: float) -> str:
    """Walk node.orbit chain to report predicted target SOI arrival and Pe."""
    orb = node.orbit
    for _ in range(4):
        if orb is None:
            break
        if orb.body.name == target_name:
            pe_km = float(orb.periapsis_altitude) / 1000.0
            return f"encounters {target_name} (Pe {pe_km:,.0f} km)"
        nxt = orb.next_orbit
        if nxt is not None and nxt.body.name == target_name:
            arr_ut = dep_ut + float(orb.time_to_soi_change)
            transit_d = (arr_ut - dep_ut) / 21600.0
            pe_km = float(nxt.periapsis_altitude) / 1000.0
            return f"arrives {_fmt_kerbin_ut(arr_ut)} ({transit_d:.0f}d transit, Pe {pe_km:,.0f} km)"
        orb = nxt
    return "no direct SOI intercept (needs mid-course trim)"


def _print_transfer_window(conn, body_query: str) -> int:
    """Dry-run MechJeb interplanetary planners from active orbiting vessel, then clear nodes."""
    sc = conn.space_center
    scene = conn.krpc.game_scene.name
    if scene != "flight":
        print(f"Transfer window preview requires flight scene (currently {scene}). Switch to any LKO ship (e.g. Hestia 2) and re-run.")
        return 1

    v = sc.active_vessel
    if v.situation.name != "orbiting":
        print(f"Active vessel '{v.name}' is {v.situation.name}; switch to an orbiting vessel (e.g. Hestia 2) and re-run.")
        return 1

    if v.control.nodes:
        print(f"Refusing to overwrite {len(v.control.nodes)} existing maneuver node(s) on '{v.name}'. Clear nodes or switch to an idle LKO vessel.")
        return 1

    target = next((b for name, b in sc.bodies.items() if name.lower() == body_query.strip().lower()), None)
    if target is None:
        print(f"Unknown body '{body_query}'. Available: {', '.join(sorted(sc.bodies.keys()))}")
        return 1

    mj = conn.mech_jeb
    mp = mj.maneuver_planner
    now_ut = float(sc.ut)
    prev_target = None
    try:
        prev_target = sc.target_body
    except Exception:
        prev_target = None

    print(f"=== MECHJEB TRANSFER WINDOW PREVIEW: {v.orbit.body.name} -> {target.name} ===")
    print(f"Vessel  : {v.name} ({v.orbit.apoapsis_altitude/1000:.1f} x {v.orbit.periapsis_altitude/1000:.1f} km)")
    print(f"Now     : {_fmt_kerbin_ut(now_ut)} (UT {now_ut:,.0f}s)")

    def _clear() -> None:
        for n in list(v.control.nodes):
            try:
                n.remove()
            except Exception:
                pass

    try:
        sc.target_body = target
        time.sleep(0.2)

        # Query OperationInterplanetaryTransfer (exact solver used by craft.interplanetary_transfer_to).
        _clear()
        op_ip = mp.operation_interplanetary_transfer
        op_ip.wait_for_phase_angle = True
        op_ip.make_nodes()
        err_ip = (op_ip.error_message or "").strip()
        time.sleep(0.15)
        nodes = list(v.control.nodes)
        if err_ip or not nodes:
            print(f"  Window  : failed ({err_ip or 'no node created'})")
            return 1
        nd = nodes[0]
        dep_ut = float(nd.ut)
        wait_d = (dep_ut - now_ut) / 21600.0
        enc = _describe_encounter(nd, target.name, dep_ut)
        print(f"  Window  : {_fmt_kerbin_ut(dep_ut)} (+{wait_d:.1f}d) | dV {nd.delta_v:.1f} m/s | {enc}")
        _clear()
    finally:
        _clear()
        try:
            if prev_target is not None:
                sc.target_body = prev_target
        except Exception:
            pass

    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Inspect live KSP or offline persistent.sfs career/vessel status.")
    parser.add_argument("--offered", action="store_true", help="Also list offered contracts (live)")
    parser.add_argument("--all", action="store_true", help="Show active, offered, and vessel details (live)")
    parser.add_argument("--dv-to", type=float, default=None, metavar="KM", help="Compute Hohmann dV to target circular alt (live)")
    parser.add_argument("--deorbit", type=float, default=None, metavar="PE_KM", help="Compute deorbit dV at Ap to target Pe (live)")
    parser.add_argument("--window", type=str, default=None, metavar="BODY", help="Dry-run MechJeb transfer window preview to BODY from active orbiting vessel (live, clears node)")
    parser.add_argument("--save", action="store_true", help="Offline persistent.sfs summary (no kRPC)")
    parser.add_argument("--vessel", type=str, default=None, metavar="QUERY", help="Offline persistent.sfs vessel lookup (no kRPC)")
    parser.add_argument("--science", action="store_true", help="Offline banked + pending lab science (no kRPC)")
    parser.add_argument("--biomes", type=str, default=None, metavar="BODY", help="Offline per-biome science audit for BODY from persistent.sfs (no kRPC)")
    parser.add_argument("--log", nargs="?", const=20, type=int, default=None, metavar="N", help="Offline tail of logs/latest.log (default 20 lines, no kRPC)")
    parser.add_argument("--events", action="store_true", help="Offline INFO/SAFE/PROMPT/WARN/ERROR/ABORT transitions from logs/latest.log (combine with --log N, default 30)")
    parser.add_argument("--containers", action="store_true", help="Inspect science containers and stored/uncollected experiments (live, or offline with --vessel/--save)")
    parser.add_argument("--telemetry", nargs="?", const="latest", default=None, metavar="PATH|SLUG", help="Offline Schema v2 JSONL flight telemetry summary (default: latest)")
    args = parser.parse_args()

    offline_only = False
    rc = 0
    if args.telemetry is not None:
        tpath = resolve_telemetry_path(args.telemetry)
        if tpath is None:
            print(f"No Schema v2 telemetry file found matching '{args.telemetry}'.")
            rc = 1
        else:
            _print_telemetry_summary(summarize_telemetry(tpath))
        offline_only = True

    if args.log is not None or args.events:
        n = args.log if args.log is not None else 30
        log_rc = _print_latest_log(n, events_only=args.events)
        rc = rc or log_rc
        offline_only = True

    if args.save or args.vessel or args.science or args.biomes:
        sfs_rc = _run_offline(args)
        return rc or sfs_rc

    if offline_only and not args.containers:
        return rc

    from fsw import connect

    with connect(name="OOPS Status") as conn:
        if args.window:
            return _print_transfer_window(conn, args.window)

        if args.containers:
            return _print_live_containers(conn)

        sc = conn.space_center
        scene = conn.krpc.game_scene.name
        print(f"Scene   : {scene}")
        print(f"Funds   : {sc.funds:,.0f}")
        print(f"Science : {sc.science:.1f}")
        print(f"Rep     : {sc.reputation:.1f}")

        if scene == "flight":
            _print_active_vessel(conn, args.dv_to, args.deorbit)

        cm = sc.contract_manager
        print(f"\n=== ACTIVE CONTRACTS ({len(cm.active_contracts)}) ===")
        for c in cm.active_contracts:
            print(f"  * {c.title}  [+{c.funds_advance:,.0f} adv / +{c.funds_completion:,.0f} comp / +{c.science_completion:.0f} sci]")
            if c.synopsis:
                print(f"      {c.synopsis}")
            for p in c.parameters:
                mark = "OK" if p.completed else ".."
                print(f"      [{mark}] {p.title}")

        if args.offered or args.all:
            print(f"\n=== OFFERED CONTRACTS ({len(cm.offered_contracts)}) ===")
            for c in cm.offered_contracts:
                print(f"  - {c.title}  [+{c.funds_advance:,.0f} adv / +{c.funds_completion:,.0f} comp / +{c.science_completion:.0f} sci]")
                if c.synopsis:
                    print(f"      {c.synopsis}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
