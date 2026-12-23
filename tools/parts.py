#!/usr/bin/env python3
"""KSP Part & Tech-Tree Checker backed by ModuleManager.ConfigCache and persistent.sfs.

Filters out hidden/disabled parts (category = none / TechHidden = True) by default so
every displayed title matches what is actually searchable in the VAB, and cross-references
your OOPS career save to show what is unlocked, unlockable next, or close in the tech tree.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

KSP_ROOT = Path("/mnt/c/Program Files (x86)/Steam/steamapps/common/Kerbal Space Program")
SAVE_DIR = KSP_ROOT / "saves/OOPS"
VAB_DIR = SAVE_DIR / "Ships/VAB"
SFS_PATH = SAVE_DIR / "persistent.sfs"
MM_CACHE = KSP_ROOT / "GameData/ModuleManager.ConfigCache"
CATALOG_CACHE = ROOT / "logs/part_catalog.json"
CATALOG_SCHEMA = 5

CCK_SUITE_LABELS = {
    "cck-oops-rovers": "Rovers",
    "cck-oops-stations": "Stations",
    "cck-oops-bases": "Bases",
    "cck-oops-lifesupport": "LifeSupport",
    "cck-oops-evakas": "EVA&KAS",
    "cck-rovers": "Rovers",
    "cck-lifesupport": "LifeSupport",
    "cck-kas": "KAS",
}

RESOURCE_DENSITY = {
    "LiquidFuel": 0.005,
    "Oxidizer": 0.005,
    "SolidFuel": 0.0075,
    "MonoPropellant": 0.004,
    "Ablator": 0.001,
    "LqdHydrogen": 0.00007085,
    "LqdMethane": 0.0004256,
    "XenonGas": 0.0001,
    "Ore": 0.01,
    "Snacks": 0.001,
}

SIZE_ALIASES = {
    "0": "size0",
    "0.625": "size0",
    "0.625m": "size0",
    "tiny": "size0",
    "1": "size1",
    "1.25": "size1",
    "1.25m": "size1",
    "small": "size1",
    "1.5": "size1p5",
    "1p5": "size1p5",
    "1.875": "size1p5",
    "1.875m": "size1p5",
    "2": "size2",
    "2.5": "size2",
    "2.5m": "size2",
    "large": "size2",
    "3": "size3",
    "3.75": "size3",
    "3.75m": "size3",
    "4": "size4",
    "5": "size4",
    "5m": "size4",
    "srf": "srf",
    "radial": "srf",
    "surface": "srf",
}

BULKHEAD_LABELS = {
    "size0": "0.625m",
    "size1": "1.25m",
    "size1p5": "1.875m",
    "size2": "2.5m",
    "size3": "3.75m",
    "size4": "5m",
    "srf": "srf",
    "mk2": "Mk2",
    "mk3": "Mk3",
}


def norm_name(name: str) -> str:
    return name.replace("_", ".").strip().lower()


def _parse_curve_value(block: str, atmo_key: int) -> float | None:
    m = re.search(rf"^\s*key\s*=\s*{atmo_key}(?:\.0+)?\s+([0-9.]+)", block, re.M)
    return float(m.group(1)) if m else None


def _extract_subblocks(text: str, header: str) -> list[str]:
    blocks: list[str] = []
    pat = re.compile(rf"^\s*{re.escape(header)}\s*\n\s*\{{", re.M)
    for m in pat.finditer(text):
        start = m.end()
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
        blocks.append(text[start : i - 1])
    return blocks


def _parse_tech_tree(raw: str) -> dict[str, dict]:
    nodes: dict[str, dict] = {}
    for tblock in _extract_subblocks(raw, "TechTree"):
        for rblock in _extract_subblocks(tblock, "RDNode"):
            m_id = re.search(r"^\s*id\s*=\s*(\S+)", rblock, re.M)
            if not m_id:
                continue
            nid = m_id.group(1).strip()
            m_title = re.search(r"^\s*title\s*=\s*(.+)", rblock, re.M)
            m_cost = re.search(r"^\s*cost\s*=\s*([0-9.eE+-]+)", rblock, re.M)
            m_any = re.search(r"^\s*anyToUnlock\s*=\s*(\S+)", rblock, re.M)
            m_hide = re.search(r"^\s*hideEmpty\s*=\s*(\S+)", rblock, re.M)
            parents: list[str] = []
            for pblock in _extract_subblocks(rblock, "Parent"):
                mp = re.search(r"^\s*parentID\s*=\s*(\S+)", pblock, re.M)
                if mp:
                    pid = mp.group(1).strip()
                    if pid not in parents:
                        parents.append(pid)
            nodes[nid] = {
                "id": nid,
                "title": m_title.group(1).strip() if m_title else nid,
                "cost": int(round(float(m_cost.group(1)))) if m_cost else 0,
                "any_to_unlock": (m_any.group(1).strip().lower() == "true") if m_any else False,
                "hide_empty": (m_hide.group(1).strip().lower() == "true") if m_hide else False,
                "parents": parents,
            }
    return nodes


def _parse_parts(raw: str) -> dict[str, dict]:
    parts: dict[str, dict] = {}
    for entry in raw.split("\nUrlConfig\n{")[1:]:
        if "\n\tPART\n" not in entry[:400]:
            continue
        pblocks = _extract_subblocks(entry, "PART")
        if not pblocks:
            continue
        pb = pblocks[0]
        m_name = re.search(r"^\s*name\s*=\s*(\S+)", pb, re.M)
        if not m_name:
            continue
        key = norm_name(m_name.group(1))
        m_title = re.search(r"^\s*title\s*=\s*(.+)", pb, re.M)
        m_mass = re.search(r"^\s*mass\s*=\s*([0-9.eE+-]+)", pb, re.M)
        m_cost = re.search(r"^\s*cost\s*=\s*([0-9.eE+-]+)", pb, re.M)
        m_cat = re.search(r"^\s*category\s*=\s*(\S+)", pb, re.M)
        m_tech = re.search(r"^\s*TechRequired\s*=\s*(\S+)", pb, re.M)
        m_hidden = re.search(r"^\s*TechHidden\s*=\s*(\S+)", pb, re.M)
        m_bulk = re.search(r"^\s*bulkheadProfiles\s*=\s*(.+)", pb, re.M)
        m_tags = re.search(r"^\s*tags\s*=\s*(.+)", pb, re.M)

        title = m_title.group(1).strip() if m_title else m_name.group(1)
        mass = float(m_mass.group(1)) if m_mass else 0.0
        cost = float(m_cost.group(1)) if m_cost else 0.0
        category = m_cat.group(1).strip() if m_cat else "none"
        tech_required = m_tech.group(1).strip() if m_tech else ""
        tech_hidden = (m_hidden.group(1).strip().lower() == "true") if m_hidden else False
        bulkhead = (
            [b.strip().lower() for b in m_bulk.group(1).split(",") if b.strip()]
            if m_bulk
            else []
        )
        tags_raw = m_tags.group(1).strip() if m_tags else ""
        cck_tags = [
            tok for tok in re.split(r"[\s,;]+", tags_raw.lower())
            if tok.startswith("cck-")
        ]

        resources: dict[str, float] = {}
        for rblk in _extract_subblocks(pb, "RESOURCE"):
            rn = re.search(r"^\s*name\s*=\s*(\S+)", rblk, re.M)
            ra = re.search(r"^\s*maxAmount\s*=\s*([0-9.eE+-]+)", rblk, re.M)
            if not ra:
                ra = re.search(r"^\s*amount\s*=\s*([0-9.eE+-]+)", rblk, re.M)
            if rn and ra:
                amt = float(ra.group(1))
                if amt > 0:
                    resources[rn.group(1)] = resources.get(rn.group(1), 0.0) + amt

        wet_mass = mass + sum(amt * RESOURCE_DENSITY.get(rname, 0.0) for rname, amt in resources.items())

        engine = None
        gimbal = 0.0
        torque = 0.0
        antenna = None
        is_decoupler = False
        is_clamp = False
        is_fairing = False
        is_heatshield = False
        is_parachute = False
        parachute_info: dict | None = None
        prs_roles: dict[str, dict] = {}
        b9_fuel_vol = 0.0
        b9_fuel_type = ""

        for mod in _extract_subblocks(pb, "MODULE"):
            m_mname = re.search(r"^\s*name\s*=\s*(\S+)", mod, re.M)
            if not m_mname:
                continue
            mname = m_mname.group(1)
            if mname in ("ModuleEngines", "ModuleEnginesFX") and engine is None:
                m_th = re.search(r"^\s*maxThrust\s*=\s*([0-9.eE+-]+)", mod, re.M)
                curves = _extract_subblocks(mod, "atmosphereCurve")
                isp_vac = _parse_curve_value(curves[0], 0) if curves else None
                isp_sl = _parse_curve_value(curves[0], 1) if curves else None
                props: dict[str, float] = {}
                for prop in _extract_subblocks(mod, "PROPELLANT"):
                    mpn = re.search(r"^\s*name\s*=\s*(\S+)", prop, re.M)
                    mpr = re.search(r"^\s*ratio\s*=\s*([0-9.eE+-]+)", prop, re.M)
                    if mpn:
                        props[mpn.group(1)] = float(mpr.group(1)) if mpr else 1.0
                if m_th and isp_vac:
                    engine = {
                        "thrust_vac": float(m_th.group(1)),
                        "isp_vac": isp_vac,
                        "isp_sl": isp_sl if isp_sl is not None else isp_vac,
                        "propellants": props,
                        "is_srb": "SolidFuel" in props,
                    }
            elif mname == "ModuleB9PartSwitch":
                m_mid = re.search(r"^\s*moduleID\s*=\s*(\S+)", mod, re.M)
                mod_id = m_mid.group(1).strip() if m_mid else ""
                if mod_id == "parachuteRole":
                    for sb in _extract_subblocks(mod, "SUBTYPE"):
                        m_sn = re.search(r"^\s*name\s*=\s*(\S+)", sb, re.M)
                        sname = m_sn.group(1).strip() if m_sn else ""
                        data_blks = _extract_subblocks(sb, "DATA")
                        dblk = data_blks[0] if data_blks else sb
                        m_rid = re.search(r"^\s*roleId\s*=\s*(\S+)", dblk, re.M)
                        rid = m_rid.group(1).strip() if m_rid else sname
                        if not rid:
                            continue
                        m_go = re.search(r"^\s*groundOnly\s*=\s*(\S+)", dblk, re.M)
                        m_cp = re.search(r"^\s*clampMinAirPressure\s*=\s*([0-9.eE+-]+)", dblk, re.M)
                        m_dp = re.search(r"^\s*defaultMinAirPressure\s*=\s*([0-9.eE+-]+)", dblk, re.M)
                        m_da = re.search(r"^\s*defaultDeployAltitude\s*=\s*([0-9.eE+-]+)", dblk, re.M)
                        m_cs = re.search(r"^\s*autoCutSpeed\s*=\s*([0-9.eE+-]+)", dblk, re.M)
                        m_mt = re.search(r"^\s*chuteMaxTemp\s*=\s*([0-9.eE+-]+)", dblk, re.M)
                        prs_roles[rid.lower()] = {
                            "role_id": rid,
                            "ground_only": (m_go.group(1).strip().lower() == "true") if m_go else False,
                            "clamp_min_pressure": float(m_cp.group(1)) if m_cp else 0.01,
                            "default_min_pressure": float(m_dp.group(1)) if m_dp else 0.04,
                            "default_deploy_alt": float(m_da.group(1)) if m_da else 1000.0,
                            "auto_cut_speed": float(m_cs.group(1)) if m_cs else 0.5,
                            "chute_max_temp": float(m_mt.group(1)) if m_mt else 650.0,
                        }
                if b9_fuel_vol == 0.0:
                    m_bv = re.search(r"^\s*baseVolume\s*=\s*([0-9.eE+-]+)", mod, re.M)
                    if m_bv:
                        subtypes = _extract_subblocks(mod, "SUBTYPE")
                        first_tt = ""
                        if subtypes:
                            m_tt = re.search(r"^\s*tankType\s*=\s*(\S+)", subtypes[0], re.M)
                            if m_tt:
                                first_tt = m_tt.group(1).strip().upper()
                        if first_tt in ("LFOX", "LF", "OX", "LH2O", "LH2", "LM", "LMOX", "MONOPROPELLANT"):
                            b9_fuel_vol = float(m_bv.group(1))
                            b9_fuel_type = first_tt
            elif mname == "ModuleGimbal":
                m_g = re.search(r"^\s*gimbalRange\s*=\s*([0-9.eE+-]+)", mod, re.M)
                if m_g:
                    gimbal = max(gimbal, float(m_g.group(1)))
            elif mname == "ModuleReactionWheel":
                m_pt = re.search(r"^\s*PitchTorque\s*=\s*([0-9.eE+-]+)", mod, re.M)
                m_yt = re.search(r"^\s*YawTorque\s*=\s*([0-9.eE+-]+)", mod, re.M)
                pt = float(m_pt.group(1)) if m_pt else 0.0
                yt = float(m_yt.group(1)) if m_yt else pt
                torque += min(pt, yt)
            elif mname == "ModuleDataTransmitter" and antenna is None:
                m_ap = re.search(r"^\s*antennaPower\s*=\s*([0-9.eE+-]+)", mod, re.M)
                m_at = re.search(r"^\s*antennaType\s*=\s*(\S+)", mod, re.M)
                if m_ap:
                    antenna = {
                        "power": float(m_ap.group(1)),
                        "type": m_at.group(1).strip() if m_at else "DIRECT",
                    }
            elif mname in ("ModuleDecouple", "ModuleAnchoredDecoupler"):
                is_decoupler = True
            elif mname == "LaunchClamp":
                is_clamp = True
            elif mname == "ModuleProceduralFairing":
                is_fairing = True
            elif mname == "ModuleAblator":
                is_heatshield = True
            elif mname in ("ModuleParachute", "ModuleOOPSParachute"):
                is_parachute = True
                is_oops = mname == "ModuleOOPSParachute"
                m_rid = re.search(r"^\s*roleId\s*=\s*(\S+)", mod, re.M)
                m_go = re.search(r"^\s*groundOnly\s*=\s*(\S+)", mod, re.M)
                m_cp = re.search(r"^\s*clampMinAirPressure\s*=\s*([0-9.eE+-]+)", mod, re.M)
                m_mp = re.search(r"^\s*minAirPressureToOpen\s*=\s*([0-9.eE+-]+)", mod, re.M)
                m_da = re.search(r"^\s*deployAltitude\s*=\s*([0-9.eE+-]+)", mod, re.M)
                default_role = "Drogue" if "drogue" in (m_name.group(1).lower() + " " + title.lower()) else "Main"
                parachute_info = {
                    "module": mname,
                    "is_oops": is_oops,
                    "role_id": m_rid.group(1).strip() if m_rid else default_role,
                    "ground_only": (m_go.group(1).strip().lower() == "true") if m_go else False,
                    "clamp_min_pressure": float(m_cp.group(1)) if m_cp else (0.01 if is_oops else 0.04),
                    "min_pressure": float(m_mp.group(1)) if m_mp else 0.04,
                    "deploy_alt": float(m_da.group(1)) if m_da else 1000.0,
                }

        if not resources and b9_fuel_vol > 0:
            if b9_fuel_type == "LFOX":
                resources["LiquidFuel"] = round(b9_fuel_vol * 0.45, 2)
                resources["Oxidizer"] = round(b9_fuel_vol * 0.55, 2)
            elif b9_fuel_type == "LF":
                resources["LiquidFuel"] = round(b9_fuel_vol, 2)
            elif b9_fuel_type == "OX":
                resources["Oxidizer"] = round(b9_fuel_vol, 2)
            elif b9_fuel_type == "MONOPROPELLANT":
                resources["MonoPropellant"] = round(b9_fuel_vol, 2)
            elif b9_fuel_type == "LH2":
                resources["LqdHydrogen"] = round(b9_fuel_vol * 10.0, 2)
            elif b9_fuel_type == "LH2O":
                resources["LqdHydrogen"] = round(b9_fuel_vol * 7.5, 2)
                resources["Oxidizer"] = round(b9_fuel_vol * 0.5, 2)
            wet_mass = mass + sum(amt * RESOURCE_DENSITY.get(rname, 0.0) for rname, amt in resources.items())

        if parachute_info is not None and prs_roles:
            parachute_info["roles"] = prs_roles

        if is_heatshield:
            is_decoupler = False

        display_category = category
        if category.lower() == "none":
            for ct in cck_tags:
                if ct in CCK_SUITE_LABELS:
                    display_category = CCK_SUITE_LABELS[ct]
                    break
            else:
                if cck_tags:
                    display_category = cck_tags[0].removeprefix("cck-oops-").removeprefix("cck-")

        parts[key] = {
            "name": m_name.group(1),
            "title": title,
            "category": category,
            "display_category": display_category,
            "cck_tags": cck_tags,
            "is_parachute": is_parachute,
            "parachute": parachute_info,
            "tech_required": tech_required,
            "tech_hidden": tech_hidden,
            "bulkhead": bulkhead,
            "cost": cost,
            "mass": mass,
            "wet_mass": round(wet_mass, 5),
            "resources": resources,
            "engine": engine,
            "gimbal": gimbal,
            "torque": round(torque, 3),
            "antenna": antenna,
            "is_decoupler": is_decoupler,
            "is_clamp": is_clamp,
            "is_fairing": is_fairing,
        }
    return parts


def load_catalog(force_rebuild: bool = False) -> dict:
    """Load exact ModuleManager-patched parts + TechTree (cached in logs/part_catalog.json)."""
    mm_exists = MM_CACHE.exists()
    mm_mtime = MM_CACHE.stat().st_mtime if mm_exists else None

    if not force_rebuild and CATALOG_CACHE.exists():
        try:
            cached = json.loads(CATALOG_CACHE.read_text(encoding="utf-8"))
            if cached.get("schema") == CATALOG_SCHEMA and cached.get("parts") and cached.get("tech_tree"):
                if mm_mtime is None or abs(cached.get("mtime", 0.0) - mm_mtime) < 1.0:
                    return cached
        except Exception:
            pass

    if not mm_exists:
        if CATALOG_CACHE.exists():
            cached = json.loads(CATALOG_CACHE.read_text(encoding="utf-8"))
            if cached.get("parts"):
                return cached
        raise FileNotFoundError(f"ModuleManager cache not found at {MM_CACHE}")

    raw = MM_CACHE.read_text(encoding="utf-8", errors="replace").replace("\r\n", "\n")
    data = {
        "schema": CATALOG_SCHEMA,
        "mtime": mm_mtime,
        "parts": _parse_parts(raw),
        "tech_tree": _parse_tech_tree(raw),
    }
    try:
        CATALOG_CACHE.parent.mkdir(parents=True, exist_ok=True)
        CATALOG_CACHE.write_text(json.dumps(data), encoding="utf-8")
    except OSError:
        pass
    return data


def load_part_catalog(force_rebuild: bool = False) -> dict[str, dict]:
    """Compatibility helper returning just the parts dict for inspect_craft.py."""
    return load_catalog(force_rebuild=force_rebuild).get("parts", {})


def load_save_rd(sfs_path: Path = SFS_PATH) -> dict:
    """Read current science, funds, and unlocked Tech nodes from persistent.sfs."""
    if not sfs_path.exists():
        return {"available": False, "science": 0.0, "funds": 0.0, "unlocked_nodes": set(), "purchased_parts": set()}

    text = sfs_path.read_text(encoding="utf-8", errors="replace").replace("\r\n", "\n")

    funds = 0.0
    m_fund = re.search(r"name\s*=\s*Funding\b.*?funds\s*=\s*([0-9.eE+-]+)", text, re.S)
    if m_fund:
        funds = float(m_fund.group(1))

    science = 0.0
    unlocked_nodes: set[str] = set()
    purchased_parts: set[str] = set()

    # Extract ResearchAndDevelopment SCENARIO block safely via brace balancing.
    m_rd = re.search(r"SCENARIO\s*\n\s*\{\s*\n\s*name\s*=\s*ResearchAndDevelopment\b", text)
    if m_rd:
        brace_idx = text.find("{", m_rd.start())
        depth = 1
        i = brace_idx + 1
        n = len(text)
        while i < n and depth > 0:
            if text[i] == "{":
                depth += 1
            elif text[i] == "}":
                depth -= 1
            i += 1
        rd_block = text[brace_idx + 1 : i - 1]
        m_sci = re.search(r"^\s*sci\s*=\s*([0-9.eE+-]+)", rd_block, re.M)
        if m_sci:
            science = float(m_sci.group(1))
        for tblock in _extract_subblocks(rd_block, "Tech"):
            m_id = re.search(r"^\s*id\s*=\s*(\S+)", tblock, re.M)
            m_st = re.search(r"^\s*state\s*=\s*(\S+)", tblock, re.M)
            if m_id and (not m_st or m_st.group(1).strip() == "Available"):
                unlocked_nodes.add(m_id.group(1).strip())
                for mp in re.finditer(r"^\s*part\s*=\s*(\S+)", tblock, re.M):
                    purchased_parts.add(norm_name(mp.group(1)))

    return {
        "available": True,
        "science": science,
        "funds": funds,
        "unlocked_nodes": unlocked_nodes,
        "purchased_parts": purchased_parts,
    }


def is_visible_part(spec: dict) -> bool:
    """Return True if a part actually appears in the VAB (not hidden/disabled)."""
    if spec.get("tech_hidden"):
        return False
    tech = (spec.get("tech_required") or "").lower()
    if tech in ("unresearcheable", "unresearchable", ""):
        return False
    cat = (spec.get("category") or "none").lower()
    if cat == "none":
        cck_tags = spec.get("cck_tags") or []
        if any(t.startswith("cck-") for t in cck_tags):
            return True
        return False
    return True


def compute_node_unlock_plan(
    node_id: str,
    tech_tree: dict[str, dict],
    unlocked_nodes: set[str],
    _visiting: frozenset[str] = frozenset(),
) -> tuple[list[str], int] | None:
    """Return (ordered list of missing nodes to unlock, total science cost), or None if unreachable."""
    if not node_id or node_id not in tech_tree:
        return None
    if node_id in unlocked_nodes:
        return ([], 0)
    if node_id in _visiting:
        return None

    node = tech_tree[node_id]
    parents = [p for p in node.get("parents", []) if p in tech_tree]
    visiting = _visiting | {node_id}

    chosen_prereqs: list[str] = []
    if parents:
        if node.get("any_to_unlock"):
            best: tuple[list[str], int] | None = None
            for pid in parents:
                sub = compute_node_unlock_plan(pid, tech_tree, unlocked_nodes, visiting)
                if sub is None:
                    continue
                if best is None or (sub[1], len(sub[0])) < (best[1], len(best[0])):
                    best = sub
            if best is None:
                return None
            chosen_prereqs = list(best[0])
        else:
            seen: set[str] = set()
            for pid in parents:
                sub = compute_node_unlock_plan(pid, tech_tree, unlocked_nodes, visiting)
                if sub is None:
                    return None
                for req in sub[0]:
                    if req not in seen:
                        seen.add(req)
                        chosen_prereqs.append(req)

    if node_id not in chosen_prereqs:
        chosen_prereqs.append(node_id)
    total_cost = sum(tech_tree[nid]["cost"] for nid in chosen_prereqs)
    return (chosen_prereqs, total_cost)


def format_power(p: float) -> str:
    if p >= 1e9:
        return f"{p / 1e9:.1f}G"
    if p >= 1e6:
        return f"{p / 1e6:.1f}M"
    if p >= 1e3:
        return f"{p / 1e3:.0f}k"
    return f"{p:.0f}"


def format_specs(spec: dict) -> str:
    bits: list[str] = []
    eng = spec.get("engine")
    if eng:
        tag = "SRB " if eng.get("is_srb") else ""
        gimb = spec.get("gimbal", 0.0)
        gstr = f"g{gimb:g}°" if gimb > 0 else "no-gimb"
        bits.append(f"{tag}{eng['thrust_vac']:.0f}kN {eng['isp_sl']:.0f}/{eng['isp_vac']:.0f}s {gstr}")
    res = spec.get("resources") or {}
    if "LiquidFuel" in res or "Oxidizer" in res:
        lf = res.get("LiquidFuel", 0.0)
        ox = res.get("Oxidizer", 0.0)
        if ox > 0:
            bits.append(f"LF {lf:g}/Ox {ox:g}")
        else:
            bits.append(f"LF {lf:g}")
    elif "SolidFuel" in res:
        bits.append(f"SF {res['SolidFuel']:g}")
    elif "MonoPropellant" in res:
        bits.append(f"MP {res['MonoPropellant']:g}")
    elif "ElectricCharge" in res and not eng:
        bits.append(f"EC {res['ElectricCharge']:g}")

    ant = spec.get("antenna")
    if ant:
        bits.append(f"{ant['type']} {format_power(ant['power'])}")
    trq = spec.get("torque", 0.0)
    if trq > 0.0:
        bits.append(f"RW {trq:g}kNm")

    dry = spec.get("mass", 0.0)
    wet = spec.get("wet_mass", dry)
    if wet > dry + 0.001:
        bits.append(f"{wet:.2f}t wet ({dry:.2f}t dry)")
    else:
        bits.append(f"{dry:.2f}t")
    return " | ".join(bits)


def format_bulkhead(profiles: list[str]) -> str:
    if not profiles:
        return "-"
    non_srf = [p for p in profiles if p != "srf"]
    chosen = non_srf if non_srf else profiles
    labels = [BULKHEAD_LABELS.get(p, p) for p in chosen]
    return ",".join(dict.fromkeys(labels))


def format_status(plan: tuple[list[str], int] | None, current_sci: float, rd_available: bool) -> tuple[int, int, str]:
    """Return (sort_rank, total_sci, human_label)."""
    if not rd_available:
        return (1, 0, "?")
    if plan is None:
        return (9, 999999, "UNREACHABLE")
    nodes, total_sci = plan
    if not nodes:
        return (0, 0, "UNLOCKED")
    if len(nodes) == 1:
        if total_sci <= current_sci:
            return (1, total_sci, f"NEXT ({total_sci} sci — BUY NOW)")
        return (2, total_sci, f"NEXT ({total_sci} sci, +{total_sci - current_sci:.0f})")
    tag = "AFFORD" if total_sci <= current_sci else f"+{total_sci - current_sci:.0f}"
    return (3 + len(nodes), total_sci, f"{len(nodes)} nodes ({total_sci} sci, {tag})")


def matches_filters(
    spec: dict,
    queries: list[str],
    category: str | None,
    size_profile: str | None,
    tech_filter: str | None,
    include_hidden: bool,
) -> bool:
    if not include_hidden and not is_visible_part(spec):
        return False
    if category:
        want = category.lower()
        got = spec.get("category", "").lower()
        disp = (spec.get("display_category") or got).lower()
        cck_tags = spec.get("cck_tags") or []
        if got != want and disp != want and not any(want in t for t in cck_tags):
            # Legacy/mod parts sometimes use category=Propulsion for engines or fuel tanks.
            if want == "engine" and got == "propulsion" and spec.get("engine"):
                pass
            elif want == "fueltank" and got == "propulsion" and not spec.get("engine") and spec.get("resources"):
                pass
            else:
                return False
    if size_profile and size_profile not in (spec.get("bulkhead") or []):
        return False
    if tech_filter:
        tf = tech_filter.lower()
        if tf not in (spec.get("tech_required") or "").lower():
            return False
    if queries:
        hay = " ".join(
            [
                spec.get("title", ""),
                spec.get("name", ""),
                spec.get("category", ""),
                spec.get("display_category", ""),
                " ".join(spec.get("cck_tags") or []),
                spec.get("tech_required", ""),
            ]
        ).lower()
        for q in queries:
            if q.lower() not in hay:
                return False
    return True


def cmd_next_tech(
    catalog: dict,
    rd: dict,
    category: str | None,
    size_profile: str | None,
    max_steps: int,
    include_hidden: bool,
) -> int:
    tech_tree = catalog.get("tech_tree", {})
    parts = catalog.get("parts", {})
    unlocked = rd["unlocked_nodes"]
    sci = rd["science"]

    parts_by_node: dict[str, list[dict]] = {}
    for spec in parts.values():
        if not matches_filters(spec, [], category, size_profile, None, include_hidden):
            continue
        tid = spec.get("tech_required", "")
        if tid:
            parts_by_node.setdefault(tid, []).append(spec)

    rows = []
    for nid, node in tech_tree.items():
        if nid in unlocked:
            continue
        plan = compute_node_unlock_plan(nid, tech_tree, unlocked)
        if plan is None:
            continue
        req_nodes, total_sci = plan
        if len(req_nodes) > max_steps:
            continue
        node_parts = sorted(parts_by_node.get(nid, []), key=lambda p: p["title"].lower())
        if (category or size_profile) and not node_parts:
            continue
        if node.get("hide_empty") and not node_parts and not (category or size_profile):
            continue
        rows.append((len(req_nodes), total_sci, node["cost"], nid, node, req_nodes, node_parts))

    rows.sort(key=lambda r: (r[0], r[1], r[4]["title"].lower()))

    print(
        f"=== OOPS TECH TREE ROADMAP (Science: {sci:.1f} | Unlocked: {len(unlocked)}/{len(tech_tree)} nodes) ==="
    )
    if not rows:
        print("  No matching locked tech nodes found.")
        return 0

    for steps, total_sci, cost, nid, node, req_nodes, node_parts in rows:
        if steps == 1:
            badge = "BUY NOW" if total_sci <= sci else f"need +{total_sci - sci:.0f} sci"
            hdr = f"[NEXT | {cost:>3d} sci | {badge:<14s}] {node['title']} ({nid})"
        else:
            path_str = " -> ".join(req_nodes)
            badge = "AFFORDABLE" if total_sci <= sci else f"need +{total_sci - sci:.0f} sci"
            hdr = f"[{steps} STPS | {total_sci:>3d} sci | {badge:<14s}] {node['title']} ({nid})  via {path_str}"
        print(f"\n  {hdr}")
        if node_parts:
            for p in node_parts[:10]:
                cat_lbl = p.get("display_category") or p["category"]
                print(
                    f"      - {p['title']:<42s} [{cat_lbl:<10s} {format_bulkhead(p['bulkhead']):<8s}] {format_specs(p)}"
                )
            if len(node_parts) > 10:
                print(f"      ... +{len(node_parts) - 10} more parts (run: tools/parts.py --node {nid})")
        else:
            print("      (no visible parts)")
    return 0


def cmd_show_node(catalog: dict, rd: dict, node_query: str, include_hidden: bool) -> int:
    tech_tree = catalog.get("tech_tree", {})
    parts = catalog.get("parts", {})
    unlocked = rd["unlocked_nodes"]
    sci = rd["science"]

    q = node_query.lower()
    match_id = None
    for nid, node in tech_tree.items():
        if nid.lower() == q or node["title"].lower() == q:
            match_id = nid
            break
    if match_id is None:
        cands = [nid for nid, n in tech_tree.items() if q in nid.lower() or q in n["title"].lower()]
        if len(cands) == 1:
            match_id = cands[0]
        elif len(cands) > 1:
            print(f"Ambiguous tech node '{node_query}'. Matches:")
            for cid in sorted(cands):
                print(f"  - {cid} ({tech_tree[cid]['title']}, {tech_tree[cid]['cost']} sci)")
            return 1
        else:
            print(f"No tech node matching '{node_query}'.")
            return 1

    node = tech_tree[match_id]
    plan = compute_node_unlock_plan(match_id, tech_tree, unlocked)
    _, _, st_label = format_status(plan, sci, rd["available"])
    print(f"=== TECH NODE: {node['title']} ({match_id}) ===")
    print(f"  Cost     : {node['cost']} sci  |  Current Science: {sci:.1f}")
    print(f"  Status   : {st_label}")
    if plan and plan[0]:
        print(f"  Path     : {' -> '.join(plan[0])} (total {plan[1]} sci)")
    if node.get("parents"):
        pdesc = [
            f"{p} ({'OK' if p in unlocked else 'locked'})"
            for p in node["parents"]
        ]
        rule = "ANY parent" if node.get("any_to_unlock") else "ALL parents"
        print(f"  Parents  : {', '.join(pdesc)}  [{rule}]")

    node_parts = [
        p for p in parts.values()
        if p.get("tech_required") == match_id and (include_hidden or is_visible_part(p))
    ]
    node_parts.sort(key=lambda p: (p.get("display_category") or p["category"], p["title"].lower()))
    print(f"\n  Parts ({len(node_parts)}):")
    for p in node_parts:
        cat_lbl = p.get("display_category") or p["category"]
        print(
            f"    - {p['title']:<44s} [{cat_lbl:<11s} {format_bulkhead(p['bulkhead']):<8s}] "
            f"{format_specs(p)}  (funds: {p['cost']:g})"
        )
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Search verified KSP VAB parts and inspect OOPS career tech-tree reachability."
    )
    parser.add_argument("query", nargs="*", help="Search words matching VAB title, internal name, category, or tech")
    parser.add_argument("-c", "--category", default=None, help="Filter by VAB category (Engine, FuelTank, Pods, Science, ...)")
    parser.add_argument("-s", "--size", default=None, help="Filter by bulkhead size (0.625, 1.25, 1.875, 2.5, 3.75, srf)")
    parser.add_argument("-t", "--tech", default=None, help="Filter by TechRequired node substring")
    parser.add_argument("--unlocked", action="store_true", help="Show only currently unlocked VAB parts")
    parser.add_argument("--near", type=int, nargs="?", const=2, default=None, metavar="STEPS",
                        help="Show only unlocked or within N tech-tree steps (default 2)")
    parser.add_argument("--affordable", action="store_true", help="Show only unlocked or currently affordable parts")
    parser.add_argument("--next", action="store_true", help="Show unlockable tech nodes roadmap (use --steps N for deeper)")
    parser.add_argument("--steps", type=int, default=1, help="Max tech-tree depth for --next roadmap (default 1)")
    parser.add_argument("--node", default=None, help="Inspect one specific tech node and all its parts")
    parser.add_argument("--include-hidden", action="store_true", help="Include hidden/disabled parts (category=none / TechHidden)")
    parser.add_argument("--rebuild", action="store_true", help="Force rebuild of logs/part_catalog.json from ModuleManager")
    parser.add_argument("--limit", type=int, default=60, help="Max rows to print (default 60)")
    args = parser.parse_args()

    try:
        catalog = load_catalog(force_rebuild=args.rebuild)
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    rd = load_save_rd()
    size_profile = SIZE_ALIASES.get(args.size.lower(), args.size.lower()) if args.size else None

    if args.node:
        return cmd_show_node(catalog, rd, args.node, include_hidden=args.include_hidden)

    if args.next:
        return cmd_next_tech(
            catalog,
            rd,
            category=args.category,
            size_profile=size_profile,
            max_steps=args.steps,
            include_hidden=args.include_hidden,
        )

    parts = catalog.get("parts", {})
    tech_tree = catalog.get("tech_tree", {})
    unlocked = rd["unlocked_nodes"]
    sci = rd["science"]

    results = []
    for spec in parts.values():
        if not matches_filters(spec, args.query, args.category, size_profile, args.tech, args.include_hidden):
            continue
        tid = spec.get("tech_required", "")
        plan = compute_node_unlock_plan(tid, tech_tree, unlocked) if rd["available"] else None
        rank, total_sci, status_label = format_status(plan, sci, rd["available"])

        if args.unlocked and rank != 0:
            continue
        if args.near is not None:
            if plan is None or len(plan[0]) > args.near:
                continue
        if args.affordable:
            if plan is None or total_sci > sci:
                continue

        node_title = tech_tree[tid]["title"] if tid in tech_tree else tid
        results.append((rank, total_sci, spec["title"].lower(), spec, status_label, node_title, plan))

    results.sort(key=lambda r: (r[0], r[1], r[2]))

    rd_note = (
        f"Science: {sci:.1f} | Unlocked: {len(unlocked)}/{len(tech_tree)} nodes"
        if rd["available"]
        else "Save not readable (offline catalog mode)"
    )
    print(f"=== OOPS PART CATALOG ({len(results)} matches | {rd_note}) ===")
    if not results:
        print("  No matching visible parts.")
        return 0

    shown = results[: args.limit]
    print(f"  {'Status':<26s} | {'Exact VAB Title':<42s} | {'Size':<12s} | {'Specs':<42s} | Tech Node")
    print(f"  {'-' * 26}-+-{'-' * 42}-+-{'-' * 12}-+-{'-' * 42}-+-{'-' * 22}")
    for _, _, _, spec, status_label, node_title, plan in shown:
        hid = " [HIDDEN]" if not is_visible_part(spec) else ""
        title = (spec["title"] + hid)[:42]
        sz = format_bulkhead(spec.get("bulkhead", []))[:12]
        specs = format_specs(spec)[:42]
        tid = spec.get("tech_required", "")
        tnode = f"{node_title} ({tid})" if tid else "-"
        print(f"  {status_label:<26s} | {title:<42s} | {sz:<12s} | {specs:<42s} | {tnode}")

    if len(results) > args.limit:
        print(f"\n  ... showing {args.limit} of {len(results)} matches (use --limit or refine query).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
