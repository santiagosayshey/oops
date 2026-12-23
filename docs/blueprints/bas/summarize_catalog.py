#!/usr/bin/env python3
"""Print grouped engineering summaries from part_catalog_bas.json + B9 tank types."""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))
from tools.parts import MM_CACHE, _extract_subblocks

rows = json.loads((Path(__file__).parent / "part_catalog_bas.json").read_text())

groups = {
    "SSPX_375": lambda r: r["name"].startswith("sspx-") and ("375" in r["name"] or "pxl" in r["title"].lower()),
    "SSPX_25_HUB_AIRLOCK_CUPOLA": lambda r: r["name"].startswith("sspx-") and any(k in r["name"] for k in ("hub", "airlock", "cupola", "observation", "core-25", "hab-25", "greenhouse-25", "adapter-25-375", "adapter-125-25", "tube-25", "attach-25", "cargo-container-25", "utility-25")),
    "STOCK_LAB_CUPOLA_AIRLOCK_HUB": lambda r: r["name"] in ("Large_Crewed_Lab", "cupola", "crewCabin", "InflatableAirlock", "stationHub", "probeStackLarge", "probeStackSmall", "restock-drone-core-375-1", "asasmodule1-2", "ScienceBox") or "rc-xl001" in r["title"].lower() or "snack" in r["title"].lower() or "r-10k" in r["title"].lower() or "z-10k" in r["title"].lower() or "b-12k" in r["title"].lower(),
    "DOCKING": lambda r: bool(r["docking"]) or "dock" in r["name"].lower(),
    "TRUSS": lambda r: r["name"].startswith("truss-"),
    "TANKS_375_25_CRYO_MP": lambda r: r["name"].startswith(("hydrogen-375", "hydrogen-25", "hydrogen-rad", "Size3", "restock-rcs-tank", "RCS", "FL-S1", "restock-adapter-skeletal-25-375", "nflv-fueltank-375")) or "fl-s1" in r["title"].lower() or "fl-t9000" in r["title"].lower() or "s3-" in r["title"].lower() or "adtp-2-3" in r["title"].lower(),
    "SOLAR_POWER_REACTOR": lambda r: r["solar"] > 0 or r["name"].startswith(("reactor-", "battery", "fuelCell")) or "z-10k" in r["title"].lower() or "b-12k" in r["title"].lower(),
    "RADIATORS": lambda r: r["rad_kw"] > 0 or "rad" in r["name"].lower() and r["cat"] == "Thermal",
    "COMMS_CONTROL": lambda r: bool(r["ant"]) or r["rw"] > 0 or "rcs" in r["name"].lower(),
}

for gname, fn in groups.items():
    print(f"\n=== {gname} ===")
    for r in rows:
        if fn(r):
            n_top = r["nodes"].get("node_stack_top")
            n_bot = r["nodes"].get("node_stack_bottom")
            extra = []
            if r["crew"]:
                extra.append(f"crew={r['crew']}")
            if r["rw"]:
                extra.append(f"RW={r['rw']}")
            if r["solar"]:
                extra.append(f"EC/s={r['solar']}")
            if r["rad_kw"]:
                extra.append(f"rad={r['rad_kw']}kW({r['rad_ec']}EC/s)")
            if r["lab"]:
                extra.append("LAB")
            if r["docking"]:
                extra.append(f"dock={r['docking']}")
            if r["ant"]:
                extra.append(f"ant={r['ant']}")
            if r["conv"]:
                extra.append("conv=" + ";".join(f"{c['module']}:{c['name']}({c['cap']})[{','.join(c['in'])}->{','.join(c['out'])}]" for c in r["conv"]))
            if r["cryo"]:
                extra.append(f"cryo={r['cryo']}")
            if r["b9_fuels"]:
                extra.append("b9=" + ",".join(f"{b['id']}(vol={b['baseVolume']}:{b['subtypes'][:6]})" for b in r["b9_fuels"]))
            if r["res"]:
                extra.append(f"res={r['res']}")
            print(f"  {r['name']:36s} | {r['title'][:38]:38s} | m={r['mass']}/{r['wet']}t | sz={r['size']} | top={n_top} bot={n_bot} | {' | '.join(extra)}")

# Also check B9_TANK_TYPE definitions for LH2, LqdMethane, LFO, Snacks
print("\n=== B9_TANK_TYPE (Cryo & Snacks) ===")
text = MM_CACHE.read_text(encoding="utf-8", errors="replace").replace("\r\n", "\n")
for m in re.finditer(r"(?m)^\tB9_TANK_TYPE\n\t\{", text):
    start = m.end()
    depth = 1
    i = start
    while i < len(text) and depth > 0:
        if text[i] == "{": depth += 1
        elif text[i] == "}": depth -= 1
        i += 1
    blk = text[start:i-1]
    mn = re.search(r"(?m)^\t\tname\s*=\s*(\S+)", blk)
    if not mn: continue
    tname = mn.group(1)
    if any(k in tname.lower() for k in ("lh2", "meth", "lfo", "ox", "mono", "snack", "soil")):
        tm = re.search(r"(?m)^\t\ttankMass\s*=\s*(\S+)", blk)
        res = []
        for rb in _extract_subblocks(blk, "RESOURCE"):
            rn = re.search(r"(?m)^\s*name\s*=\s*(\S+)", rb)
            ru = re.search(r"(?m)^\s*unitsPerVolume\s*=\s*(\S+)", rb)
            if rn and ru:
                res.append(f"{rn.group(1)}:{ru.group(1)}/vol")
        print(f"  {tname:24s} tankMass={tm.group(1) if tm else '?':10s} {' '.join(res)}")
