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
"""

from __future__ import annotations

import argparse
import math
from pathlib import Path
import re
import sys
import time

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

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
        })
    return out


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
    if args.vessel:
        q = args.vessel.lower()
        matches = [v for v in vessels if q in v["name"].lower() and v["type"] != "Debris"]
        if not matches:
            print(f"No non-debris vessel matching '{args.vessel}' in persistent.sfs.")
            return 1
        for v in matches:
            _print_sfs_vessel(v)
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

    from fsw.connection import FlightContext, reachable_stage_dv_ms, stage_dv_ms

    ctx = FlightContext(conn=conn)
    reach_dv = reachable_stage_dv_ms(v)
    total_dv = stage_dv_ms(ctx, total=True, vessel=v)
    ker = conn.kerbal_engineer_redux
    if reach_dv is not None:
        if ker.available and total_dv > 0.0:
            print(f"  dV     : active={reach_dv:.0f} m/s (reachable) | total={total_dv:.0f} m/s (KER)")
        else:
            print(f"  dV     : active={reach_dv:.0f} m/s (reachable)")
    elif ker.available:
        stages = list(ker.stages(v))
        if stages:
            active_dv = stage_dv_ms(ctx, total=False, vessel=v, current_stage=v.control.current_stage)
            print(f"  KER dV : stage={active_dv:.0f} m/s | total={total_dv:.0f} m/s")
        else:
            print("  KER dV : (no active stages)")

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
    args = parser.parse_args()

    if args.log is not None or args.events:
        n = args.log if args.log is not None else 30
        rc = _print_latest_log(n, events_only=args.events)
        if not (args.save or args.vessel or args.science or args.biomes):
            return rc

    if args.save or args.vessel or args.science or args.biomes:
        return _run_offline(args)

    from fsw import connect

    with connect(name="OOPS Status") as conn:
        if args.window:
            return _print_transfer_window(conn, args.window)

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
