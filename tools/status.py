#!/usr/bin/env python3
"""KSP career & vessel status tool (live kRPC + offline persistent.sfs reader).

Examples:
  .venv/bin/python tools/status.py                       # Live funds, active vessel, KER dV, contracts
  .venv/bin/python tools/status.py --offered             # Also list offered contracts
  .venv/bin/python tools/status.py --dv-to 150           # Live Hohmann dV to 150 km circular orbit
  .venv/bin/python tools/status.py --deorbit 45          # Live deorbit dV to Pe 45 km + RCS check
  .venv/bin/python tools/status.py --save                # Offline persistent.sfs summary (sandboxed)
  .venv/bin/python tools/status.py --vessel "Hestia 1"   # Offline vessel resources/crew/lab (sandboxed)
  .venv/bin/python tools/status.py --science             # Offline banked + pending lab science (sandboxed)
  .venv/bin/python tools/status.py --log 20              # Offline tail of logs/latest.log (sandboxed)
  .venv/bin/python tools/status.py --events              # Offline INFO/WARN/ERROR transitions from logs/latest.log
"""

from __future__ import annotations

import argparse
import math
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools.parts import SAVE_DIR

SFS_PATH = SAVE_DIR / "persistent.sfs"
LATEST_LOG = ROOT / "logs" / "latest.log"
KEY_RESOURCES = ("LiquidFuel", "Oxidizer", "LqdMethane", "LqdHydrogen", "MonoPropellant", "ElectricCharge", "Snacks", "Soil", "Ablator")


def _print_latest_log(n_lines: int, events_only: bool) -> int:
    if not LATEST_LOG.exists():
        print(f"No flight log found at {LATEST_LOG}")
        return 1
    target_name = LATEST_LOG.resolve().name
    lines = LATEST_LOG.read_text(encoding="utf-8", errors="replace").splitlines()
    total = len(lines)
    if events_only:
        lines = [ln for ln in lines if " DEBUG " not in ln]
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
    if args.science:
        _print_sfs_science(text, vessels)
        if not args.vessel and not args.save:
            return 0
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
    alt_km = v.flight().mean_altitude / 1000.0
    ap_km = o.apoapsis_altitude / 1000.0
    pe_km = o.periapsis_altitude / 1000.0
    inc_deg = math.degrees(o.inclination)

    print(f"\n=== ACTIVE VESSEL: {v.name} ({v.situation.name} @ {body.name}) ===")
    print(f"  Orbit  : Alt {alt_km:.1f} km | Ap {ap_km:.1f} km x Pe {pe_km:.1f} km | Inc {inc_deg:.2f} deg | Period {o.period/60:.1f} min")
    print(f"  Mass   : {v.mass/1e3:.2f} t wet ({v.dry_mass/1e3:.2f} t structural dry) | Crew {v.crew_count} | Stage {v.control.current_stage}")

    if v.crew_count > 0:
        by_part: dict[str, list[str]] = {}
        for cm in v.crew:
            ptitle = cm.part.title if cm.part else "?"
            by_part.setdefault(ptitle, []).append(f"{cm.name} ({cm.trait})")
        print("  Crew   :")
        for ptitle, names in by_part.items():
            print(f"    - {ptitle}: {', '.join(names)}")

    ker = conn.kerbal_engineer_redux
    if ker.available:
        stages = ker.stages(v)
        if stages:
            s0 = stages[0]
            print(f"  KER dV : stage={s0.delta_v:.0f} m/s | total={s0.total_delta_v:.0f} m/s")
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


def main() -> int:
    parser = argparse.ArgumentParser(description="Inspect live KSP or offline persistent.sfs career/vessel status.")
    parser.add_argument("--offered", action="store_true", help="Also list offered contracts (live)")
    parser.add_argument("--all", action="store_true", help="Show active, offered, and vessel details (live)")
    parser.add_argument("--dv-to", type=float, default=None, metavar="KM", help="Compute Hohmann dV to target circular alt (live)")
    parser.add_argument("--deorbit", type=float, default=None, metavar="PE_KM", help="Compute deorbit dV at Ap to target Pe (live)")
    parser.add_argument("--save", action="store_true", help="Offline persistent.sfs summary (no kRPC)")
    parser.add_argument("--vessel", type=str, default=None, metavar="QUERY", help="Offline persistent.sfs vessel lookup (no kRPC)")
    parser.add_argument("--science", action="store_true", help="Offline banked + pending lab science (no kRPC)")
    parser.add_argument("--log", nargs="?", const=20, type=int, default=None, metavar="N", help="Offline tail of logs/latest.log (default 20 lines, no kRPC)")
    parser.add_argument("--events", action="store_true", help="Offline INFO/WARN/ERROR transitions from logs/latest.log (combine with --log N, default 30)")
    args = parser.parse_args()

    if args.log is not None or args.events:
        n = args.log if args.log is not None else 30
        rc = _print_latest_log(n, events_only=args.events)
        if not (args.save or args.vessel or args.science):
            return rc

    if args.save or args.vessel or args.science:
        return _run_offline(args)

    from fsw import connect

    with connect(name="OOPS Status") as conn:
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
