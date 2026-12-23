#!/usr/bin/env python3
"""Offline ground-truth part probe for B.A.S. orbital station blueprint design."""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools.mu_parser import PartConfigIndex, build_part_mesh
from tools.parts import MM_CACHE, _extract_subblocks, load_part_catalog, load_save_rd, norm_name


def parse_mm_extras(target_names: set[str]) -> dict[str, dict]:
    """Extract extra module details (docking, B9 tank switches, CryoTank, solar, radiator, snacks, lab, comms)."""
    text = MM_CACHE.read_text(encoding="utf-8", errors="replace").replace("\r\n", "\n")
    out: dict[str, dict] = {}
    # Iterate PART blocks inside UrlConfig
    for m in re.finditer(r"(?m)^\tPART\n\t\{", text):
        start = m.end()
        # Find matching brace at tab depth 1
        depth = 1
        i = start
        n = len(text)
        while i < n and depth > 0:
            ch = text[i]
            if ch == "{":
                depth += 1
            elif ch == "}":
                depth -= 1
            i += 1
        blk = text[start : i - 1]
        mn = re.search(r"(?m)^\t\tname\s*=\s*(\S+)", blk)
        if not mn:
            continue
        pname = mn.group(1).strip()
        if pname not in target_names:
            continue

        info: dict = {
            "crew": 0,
            "resources": {},
            "docking": [],
            "solar_ec_s": 0.0,
            "radiator_kw": 0.0,
            "radiator_ec_s": 0.0,
            "rw_knm": 0.0,
            "cryo": None,
            "b9_fuels": [],
            "converters": [],
            "lab": False,
            "antenna": [],
            "inventory_vol": 0.0,
            "snacks_res": {},
        }
        mc = re.search(r"(?m)^\t\tCrewCapacity\s*=\s*(\d+)", blk)
        if mc:
            info["crew"] = int(mc.group(1))
        for rblk in _extract_subblocks(blk, "RESOURCE"):
            rn = re.search(r"(?m)^\s*name\s*=\s*(\S+)", rblk)
            rm = re.search(r"(?m)^\s*maxAmount\s*=\s*([0-9.eE+-]+)", rblk)
            if rn and rm:
                rname = rn.group(1)
                val = float(rm.group(1))
                info["resources"][rname] = val
                if rname in ("Snacks", "Soil", "FreshAir"):
                    info["snacks_res"][rname] = val

        for mblk in _extract_subblocks(blk, "MODULE"):
            mm = re.search(r"(?m)^\s*name\s*=\s*(\S+)", mblk)
            if not mm:
                continue
            mname = mm.group(1)
            if mname == "ModuleDockingNode":
                nt = re.search(r"(?m)^\s*nodeType\s*=\s*(\S+)", mblk)
                rn = re.search(r"(?m)^\s*referenceAttachNode\s*=\s*(\S+)", mblk)
                info["docking"].append(
                    {"nodeType": nt.group(1) if nt else "?", "refNode": rn.group(1) if rn else ""}
                )
            elif mname == "ModuleDeployableSolarPanel":
                cr = re.search(r"(?m)^\s*chargeRate\s*=\s*([0-9.eE+-]+)", mblk)
                if cr:
                    info["solar_ec_s"] += float(cr.group(1))
            elif mname == "ModuleActiveRadiator":
                me = re.search(r"(?m)^\s*maxEnergyTransfer\s*=\s*([0-9.eE+-]+)", mblk)
                if me:
                    # KSP maxEnergyTransfer is in kW * 50 (or direct kW? Note stock 100000 = 2000 kW; keep raw & /50)
                    info["radiator_kw"] += float(me.group(1)) / 50.0
                for ib in _extract_subblocks(mblk, "RESOURCE"):
                    rn = re.search(r"(?m)^\s*name\s*=\s*(\S+)", ib)
                    rt = re.search(r"(?m)^\s*rate\s*=\s*([0-9.eE+-]+)", ib)
                    if rn and rn.group(1) == "ElectricCharge" and rt:
                        info["radiator_ec_s"] += float(rt.group(1))
            elif mname == "ModuleReactionWheel":
                pt = re.search(r"(?m)^\s*PitchTorque\s*=\s*([0-9.eE+-]+)", mblk)
                if pt:
                    info["rw_knm"] += float(pt.group(1))
            elif mname == "ModuleCryoTank":
                cinfo = {}
                for bf in _extract_subblocks(mblk, "BOILOFFCONFIG"):
                    fn = re.search(r"(?m)^\s*FuelName\s*=\s*(\S+)", bf)
                    cc = re.search(r"(?m)^\s*CoolingCost\s*=\s*([0-9.eE+-]+)", bf)
                    br = re.search(r"(?m)^\s*BoiloffRate\s*=\s*([0-9.eE+-]+)", bf)
                    if fn:
                        cinfo[fn.group(1)] = {
                            "cooling_ec_per_1k": float(cc.group(1)) if cc else 0.0,
                            "boiloff_pct_hr": float(br.group(1)) if br else 0.0,
                        }
                info["cryo"] = cinfo
            elif mname == "ModuleB9PartSwitch":
                mid = re.search(r"(?m)^\s*moduleID\s*=\s*(\S+)", mblk)
                bv = re.search(r"(?m)^\s*baseVolume\s*=\s*([0-9.eE+-]+)", mblk)
                subs = []
                for sb in _extract_subblocks(mblk, "SUBTYPE"):
                    sn = re.search(r"(?m)^\s*name\s*=\s*(\S+)", sb)
                    tt = re.search(r"(?m)^\s*tankType\s*=\s*(\S+)", sb)
                    if sn:
                        subs.append(f"{sn.group(1)}({tt.group(1)})" if tt else sn.group(1))
                if mid and ("fuel" in mid.group(1).lower() or "cargo" in mid.group(1).lower() or bv):
                    info["b9_fuels"].append(
                        {"id": mid.group(1), "baseVolume": float(bv.group(1)) if bv else 0.0, "subtypes": subs[:12]}
                    )
            elif mname in ("SoilRecycler", "SnackProcessor", "SnacksConverter", "ModuleResourceConverter"):
                cn = re.search(r"(?m)^\s*ConverterName\s*=\s*(.+)", mblk)
                rc = re.search(r"(?m)^\s*RecyclerCapacity\s*=\s*(\S+)", mblk)
                ins = []
                outs = []
                for ib in _extract_subblocks(mblk, "INPUT_RESOURCE"):
                    rn = re.search(r"(?m)^\s*ResourceName\s*=\s*(\S+)", ib)
                    rt = re.search(r"(?m)^\s*Ratio\s*=\s*([0-9.eE+-]+)", ib)
                    if rn and rt:
                        ins.append(f"{rn.group(1)}:{rt.group(1)}")
                for ob in _extract_subblocks(mblk, "OUTPUT_RESOURCE"):
                    rn = re.search(r"(?m)^\s*ResourceName\s*=\s*(\S+)", ob)
                    rt = re.search(r"(?m)^\s*Ratio\s*=\s*([0-9.eE+-]+)", ob)
                    if rn and rt:
                        outs.append(f"{rn.group(1)}:{rt.group(1)}")
                info["converters"].append(
                    {
                        "module": mname,
                        "name": cn.group(1).strip() if cn else mname,
                        "cap": rc.group(1) if rc else "",
                        "in": ins,
                        "out": outs,
                    }
                )
            elif mname == "ModuleScienceLab":
                info["lab"] = True
            elif mname == "ModuleDataTransmitter":
                ap = re.search(r"(?m)^\s*antennaPower\s*=\s*([0-9.eE+-]+)", mblk)
                at = re.search(r"(?m)^\s*antennaType\s*=\s*(\S+)", mblk)
                if ap:
                    info["antenna"].append(f"{at.group(1) if at else '?'}:{float(ap.group(1)):.2g}")
            elif mname == "ModuleInventoryPart":
                pv = re.search(r"(?m)^\s*packedVolumeLimit\s*=\s*([0-9.eE+-]+)", mblk)
                if pv:
                    info["inventory_vol"] = float(pv.group(1))
        out[pname] = info
    return out


def main() -> None:
    index = PartConfigIndex.load()
    unlocked = load_save_rd()["unlocked_nodes"]
    catalog = load_part_catalog()

    # Gather all SSPXr 3.75/2.5/1.25 station parts, hubs, docking ports, trusses, tanks, solar, radiators, comms, labs, snacks, control
    patterns = [
        r"^sspx-.*(375|25|airlock|hub|cupola|lab|hab|core|observation|centrifuge|greenhouse|aquaculture|tube|adapter|utility)",
        r"^restock-docking-",
        r"^dockingPort",
        r"^mk4nose-docking$",
        r"^truss-(octo|spinal|circular|hex)",
        r"^hydrogen-(375|25|rad)",
        r"^Size3(Large|Medium|Small)Tank$",
        r"^Size3To2Adapter",
        r"^restock-adapter-skeletal-25-375",
        r"^restock-rcs-tank-375",
        r"^RCS.*Tank",
        r"^FL-S1",
        r"^restock-.*375",
        r"^nflv-fueltank-375",
        r"^nflv-.*375",
        r"^nfex-antenna",
        r"^RelayAntenna",
        r"^commDish$",
        r"^SurfAntenna$",
        r"^HighGainAntenna",
        r"^nfs-panel-deploying-blanket",
        r"^largeSolarPanel$",
        r"^solarPanelSP10L$",
        r"^radPanel",
        r"^foldingRad",
        r"^radiator-",
        r"^heatcontrol",
        r"^Large_Crewed_Lab$",
        r"^cupola$",
        r"^crewCabin$",
        r"^probeStackLarge$",
        r"^probeStackSmall$",
        r"^RC-XL001",
        r"^probeCore",
        r"^asasmodule1-2$",
        r"^batteryBank",
        r"^battery-375",
        r"^battery-25",
        r"^snackTin",
        r"^radialSnackTin",
        r"^S-4500",
        r"^reactor-",
        r"^fuelCell",
        r"^InflatableAirlock$",
        r"^stationHub$",
    ]
    rx = re.compile("|".join(patterns), re.I)

    # Also match by title keywords for parts whose internal names don't match regex
    title_kw = (
        "pxl-", "ppd-", "snack", "grande", "mondo", "xr-500", "xr-175", "vf-325",
        "thermal control system", "fl-s1", "rc-xl001", "z-10k", "b-12k", "s3-14400",
        "s3-7200", "s3-3600", "s3-1800", "okeb-45", "okeb-15", "gigantor", "garnet",
        "prometheus", "octo-girder", "spinal", "airlock", "cupola", "mobile processing lab",
        "telescopic clamp", "skeletal xl", "adtp-2-3", "fl-t9000", "h375-", "h250-64", "hr-64",
        "kerbodyne", "hubmax", "ra-100", "ra-15", "communotron 88", "hg-55", "rfl-",
        "large reaction wheel", "micro control moment", "small radial gyroscope",
        "rv-105", "rq-5", "rj-88", "arv-100", "illuminator", "lightstrip", "domelight",
        "navigation light", "experiment storage",
    )

    matched = {}
    for _key, spec in index.parts.items():
        pname = spec["name"]
        title = str(spec.get("title", ""))
        tlow = title.lower()
        if rx.search(pname) or any(k in tlow for k in title_kw):
            tech = str(spec.get("tech_required", ""))
            is_un = tech in unlocked
            if is_un and not spec.get("tech_hidden", False):
                matched[pname] = spec

    extras = parse_mm_extras(set(matched.keys()))

    rows = []
    for pname in sorted(matched.keys()):
        spec = matched[pname]
        ex = extras.get(pname, {})
        mesh = build_part_mesh(pname, index)
        b = mesh["bounds"]
        fb = bool(mesh.get("fallback", False))
        nodes = {k: [round(v["pos"][0], 4), round(v["pos"][1], 4), round(v["pos"][2], 4)] for k, v in spec.get("nodes", {}).items()}
        rows.append(
            {
                "name": pname,
                "title": spec["title"],
                "cat": spec["category"],
                "tech": spec["tech_required"],
                "mass": round(float(spec["mass"]), 3),
                "wet": round(float(spec["wet_mass"]), 3),
                "cost": int(spec["cost"]),
                "crew": ex.get("crew", spec.get("crew_capacity", 0)),
                "size": [round(x, 3) for x in b["size"]],
                "min": [round(x, 3) for x in b["min"]],
                "max": [round(x, 3) for x in b["max"]],
                "fallback": fb,
                "nodes": nodes,
                "docking": ex.get("docking", []),
                "solar": round(ex.get("solar_ec_s", 0.0), 1),
                "rad_kw": round(ex.get("radiator_kw", 0.0), 1),
                "rad_ec": round(ex.get("radiator_ec_s", 0.0), 2),
                "rw": round(ex.get("rw_knm", 0.0), 1),
                "cryo": ex.get("cryo"),
                "b9_fuels": ex.get("b9_fuels", []),
                "conv": ex.get("converters", []),
                "lab": ex.get("lab", False),
                "ant": ex.get("antenna", []),
                "res": {k: round(v, 1) for k, v in ex.get("resources", {}).items()},
            }
        )

    out_path = Path(__file__).parent / "part_catalog_bas.json"
    out_path.write_text(json.dumps(rows, indent=2), encoding="utf-8")
    print(f"Wrote {len(rows)} unlocked parts to {out_path}")
    fb_count = sum(1 for r in rows if r["fallback"])
    print(f"Fallbacks among probed parts: {fb_count}")
    for r in rows:
        if r["fallback"]:
            print(f"  [FALLBACK] {r['name']} ({r['title']})")


if __name__ == "__main__":
    main()
