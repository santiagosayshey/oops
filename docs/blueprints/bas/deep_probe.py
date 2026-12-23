#!/usr/bin/env python3
"""Deep probe for exact nodes, deployed bounds, centrifuge crew, SystemHeat, Snacks, and CryoTanks."""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))

from tools.mu_parser import PartConfigIndex, build_part_mesh
from tools.parts import MM_CACHE, _extract_subblocks

TARGETS = [
    # 3.75m SSPXr
    "sspx-core-375-1", "sspx-habitation-375-1", "sspx-habitation-375-2", "sspx-habitation-375-3",
    "sspx-lab-375-1", "sspx-cupola-375-1", "sspx-greenhouse-375-1", "sspx-aquaculture-375-1",
    "sspx-expandable-centrifuge-375-1", "sspx-expandable-centrifuge-375-2",
    "sspx-tube-375-1", "sspx-tube-375-2", "sspx-tube-375-3", "sspx-attach-375-1",
    "sspx-adapter-25-375-1", "sspx-adapter-25-375-2",
    # 2.5m / 1.25m SSPXr + stock
    "sspx-hub-25-1", "sspx-airlock-25-1", "sspx-airlock-125-1", "sspx-observation-25-1",
    "sspx-tube-25-1", "sspx-tube-25-2", "sspx-tube-25-3", "sspx-attach-25-1",
    "sspx-adapter-125-25-1", "sspx-adapter-125-25-2", "sspx-cupola-telescope-125-1",
    "sspx-cargo-container-25-2", "sspx-cargo-container-25-3",
    "Large_Crewed_Lab", "cupola", "snackTin4500", "snackTin1500",
    # Docking & control & batteries
    "restock-docking-375-1", "dockingPortLarge", "dockingPort2", "dockingPort1", "sspx-docking-125-1",
    "restock-drone-core-375-1", "restock-battery-375-1", "battery-25", "asasmodule1-2",
    "restock-fuel-tank-rcs-375-1", "RCSTank1-2", "service-tank-375",
    # Trusses
    "truss-octo-01", "truss-octo-02", "truss-octo-03", "truss-octo-04",
    "truss-octo-hub-01", "truss-octo-hub-crew-01", "truss-octo-adapter-01", "truss-octo-adapter-crew-01",
    "truss-octo-docking-25", "truss-octo-docking-octo", "truss-octo-drone-01", "truss-octo-attach-01",
    "truss-spinal-01", "truss-spinal-02", "truss-spinal-03", "truss-spinal-adapter-01", "truss-spinal-adapter-02", "truss-spinal-docking-01",
    # Tanks (Depot!)
    "Size3LargeTank", "Size3MediumTank", "Size3SmallTank", "Size3To2Adapter_v2",
    "restock-fuel-tank-375-4", "restock-adapter-skeletal-25-375-1", "restock-adapter-hollow-25-375-1",
    "hydrogen-375-2", "hydrogen-375-3", "hydrogen-25-1", "hydrogen-25-2", "hydrogen-radial-375-1",
    "nflv-fueltank-5-3", "nflv-fueltank-5-4", "nflv-fueltank-adapter-5-375-1", "nflv-fueltank-adapter-5-375-3",
    # Power, Thermal, Comms
    "nfs-panel-deploying-blanket-nautilus-1", "nfs-panel-deploying-blanket-copernicus-1",
    "largeSolarPanel", "solarPanelSP10L",
    "foldingRadLarge", "foldingRadMed", "radiator-universal-2", "radiator-universal-1", "radiator-fixed-3",
    "RelayAntenna100", "RelayAntenna50", "commDish", "HighGainAntenna", "SurfAntenna",
    "nfex-antenna-phased-array-3", "nfex-antenna-phased-array-2", "nfex-antenna-reflector-large-1",
    "reactor-125", "reactor-1875",
    "ScienceBox", "Magnetometer", "sensorGravimeter", "sensorThermometer", "sensorBarometer",
    "rcsblock-aero-5way-1", "nflv-rcs-heavy-4x-1", "nfa-rcsblister-1", "spotLight1_v2", "navLight1",
]

index = PartConfigIndex.load()
text = MM_CACHE.read_text(encoding="utf-8", errors="replace").replace("\r\n", "\n")

# Extract PART blocks for targets
tset = set(TARGETS)
mm_info = {}
for m in re.finditer(r"(?m)^\tPART\n\t\{", text):
    start = m.end()
    depth = 1
    i = start
    while i < len(text) and depth > 0:
        if text[i] == "{": depth += 1
        elif text[i] == "}": depth -= 1
        i += 1
    blk = text[start:i-1]
    mn = re.search(r"(?m)^\t\tname\s*=\s*(\S+)", blk)
    if not mn or mn.group(1) not in tset:
        continue
    pn = mn.group(1)
    d = {}
    # Centrifuge deployed crew
    for mblk in _extract_subblocks(blk, "MODULE"):
        mm = re.search(r"(?m)^\s*name\s*=\s*(\S+)", mblk)
        if not mm: continue
        mname = mm.group(1)
        if mname == "ModuleDeployableCentrifuge":
            cc = re.search(r"(?m)^\s*DeployedCrewCapacity\s*=\s*(\d+)", mblk)
            cr = re.search(r"(?m)^\s*Radius\s*=\s*([0-9.eE+-]+)", mblk)
            d["centrifuge"] = f"deployedCrew={cc.group(1) if cc else '?'} R={cr.group(1) if cr else '?'}"
        elif mname == "ModuleSystemHeatRadiator":
            tr = re.search(r"(?m)^\s*maxTempAnimation\s*=\s*(\S+)", mblk)
            ec = re.search(r"(?m)^\s*RESOURCE[\s\S]*?rate\s*=\s*([0-9.eE+-]+)", mblk)
            # parse temperatureCurve
            tc = re.findall(r"(?m)^\s*key\s*=\s*([0-9.]+)\s+([0-9.]+)", mblk)
            d["sysheat_rad"] = f"curve={tc[-3:] if tc else []} ec={ec.group(1) if ec else '0'}"
        elif mname == "ModuleSystemHeatFissionReactor":
            pw = re.search(r"(?m)^\s*NominalTemperature\s*=\s*(\S+)", mblk)
            go = re.search(r"(?m)^\s*ElectricalGeneration[\s\S]*?key\s*=\s*100\s+([0-9.]+)", mblk)
            ht = re.search(r"(?m)^\s*HeatGeneration[\s\S]*?key\s*=\s*100\s+([0-9.]+)", mblk)
            d["reactor"] = f"EC={go.group(1) if go else '?'} heat={ht.group(1) if ht else '?'}kW"
        elif mname == "ModuleActiveRadiator":
            me = re.search(r"(?m)^\s*maxEnergyTransfer\s*=\s*([0-9.eE+-]+)", mblk)
            d["stock_rad"] = f"maxET={me.group(1) if me else '?'}"
    mm_info[pn] = d

# Check resource densities & LM tank type
print("=== RESOURCE DENSITIES ===")
for rname in ("LiquidFuel", "Oxidizer", "MonoPropellant", "LqdHydrogen", "LqdMethane", "Snacks", "Soil"):
    m = re.search(rf"RESOURCE_DEFINITION\s*\n\s*\{{[^}}]*name\s*=\s*{rname}\b[^}}]*density\s*=\s*([0-9.eE+-]+)", text)
    print(f"  {rname:16s}: density={m.group(1) if m else '?'} t/u")

print("\n=== B9_TANK_TYPE LM ===")
for m in re.finditer(r"(?m)^\tB9_TANK_TYPE\n\t\{", text):
    start = m.end(); depth = 1; i = start
    while i < len(text) and depth > 0:
        if text[i] == "{": depth += 1
        elif text[i] == "}": depth -= 1
        i += 1
    blk = text[start:i-1]
    mn = re.search(r"(?m)^\t\tname\s*=\s*(\S+)", blk)
    if mn and mn.group(1) in ("LM", "LMOx", "LH2Cryo", "LH2OCryo", "LFOX", "LH2", "LH2O"):
        tm = re.search(r"(?m)^\t\ttankMass\s*=\s*(\S+)", blk)
        res = [(re.search(r"name\s*=\s*(\S+)", rb).group(1), re.search(r"unitsPerVolume\s*=\s*(\S+)", rb).group(1))
               for rb in _extract_subblocks(blk, "RESOURCE") if re.search(r"name\s*=\s*(\S+)", rb) and re.search(r"unitsPerVolume\s*=\s*(\S+)", rb)]
        print(f"  {mn.group(1):12s} tankMass={tm.group(1) if tm else '?'} res={res}")

print("\n=== TARGET PARTS EXACT NODES & BOUNDS ===")
for pn in TARGETS:
    spec = index.resolve(pn)
    if not spec:
        print(f"  [MISSING] {pn}")
        continue
    mesh = build_part_mesh(spec["name"], index)
    b = mesh["bounds"]
    nodes_s = ", ".join(f"{k}=({v['pos'][0]:.3f},{v['pos'][1]:.3f},{v['pos'][2]:.3f})@{v['dir']}" for k, v in spec.get("nodes", {}).items())
    ex = mm_info.get(spec["name"], {})
    ex_s = " ".join(f"{k}={v}" for k, v in ex.items())
    # Also check deployed bounds if animations exist
    anims = [f"{a['category']}:{a['label']}" for a in mesh.get("animations", [])]
    print(f"  {spec['name']:38s} | m={spec['mass']:6.3f}t c={int(spec['cost']):6d} | sz=({b['size'][0]:.2f},{b['size'][1]:.2f},{b['size'][2]:.2f}) min=({b['min'][0]:.2f},{b['min'][1]:.2f},{b['min'][2]:.2f}) max=({b['max'][0]:.2f},{b['max'][1]:.2f},{b['max'][2]:.2f}) | fb={mesh['fallback']} | {ex_s} | anim={anims}")
    if nodes_s:
        print(f"      nodes: {nodes_s}")
