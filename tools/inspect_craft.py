#!/usr/bin/env python3
"""Pre-flight VAB .craft inspector with ModuleManager-accurate stage mass, TWR, and delta-v checks."""

from __future__ import annotations

import argparse
from collections import defaultdict
import math
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools.parts import (
    RESOURCE_DENSITY,
    SAVE_DIR,
    VAB_DIR,
    _extract_subblocks,
    load_part_catalog,
    norm_name,
)

SUBASSEMBLIES_DIR = SAVE_DIR / "Subassemblies"
SPH_DIR = SAVE_DIR / "Ships" / "SPH"

G0 = 9.80665
G_MUN = 1.628

# Stock KSP celestial bodies: (surface_gravity_ms2, has_atmosphere, surface_atm_clamped_for_thrust)
BODY_SPECS: dict[str, tuple[float, bool, float]] = {
    "Kerbin": (9.80665, True, 1.0),
    "Mun": (1.628, False, 0.0),
    "Minmus": (0.49033, False, 0.0),
    "Duna": (2.942, True, 0.067),
    "Ike": (1.0983, False, 0.0),
    "Eve": (16.6713, True, 1.0),
    "Laythe": (7.8453, True, 0.60),
    "Dres": (1.1278, False, 0.0),
    "Moho": (2.6968, False, 0.0),
    "Eeloo": (1.6867, False, 0.0),
    "Vall": (2.3046, False, 0.0),
    "Tylo": (7.8453, False, 0.0),
    "Pol": (0.3727, False, 0.0),
    "Bop": (0.5884, False, 0.0),
}


def _resolve_body(name: str) -> tuple[str, float, bool, float]:
    q = name.strip().lower()
    for canonical, (g, atmo, p_atm) in BODY_SPECS.items():
        if canonical.lower() == q:
            return canonical, g, atmo, p_atm
    raise ValueError(f"Unknown body '{name}'. Supported: {', '.join(BODY_SPECS.keys())}")


def pick_craft(query: str | None) -> Path:
    if query:
        direct = Path(query)
        if direct.is_file():
            return direct
    crafts = sorted(VAB_DIR.glob("*.craft"), key=lambda p: p.stat().st_mtime, reverse=True)
    crafts = [c for c in crafts if c.name != "Auto-Saved Ship.craft"]
    subs = sorted(SUBASSEMBLIES_DIR.glob("*.craft"), key=lambda p: p.stat().st_mtime, reverse=True) if SUBASSEMBLIES_DIR.is_dir() else []
    if not crafts and not subs:
        raise FileNotFoundError(f"No .craft files found in {VAB_DIR}")
    if not query:
        return crafts[0] if crafts else subs[0]
    q = query.lower()
    for pool in (crafts, subs):
        for c in pool:
            if c.stem.lower() == q:
                return c
    for pool in (crafts, subs):
        for c in pool:
            if q in c.stem.lower():
                return c
    if SPH_DIR.is_dir():
        sph_crafts = [c for c in sorted(SPH_DIR.glob("*.craft"), key=lambda p: p.stat().st_mtime, reverse=True) if c.name != "Auto-Saved Ship.craft"]
        sph_hit = next((c for c in sph_crafts if c.stem.lower() == q), None) or next((c for c in sph_crafts if q in c.stem.lower()), None)
        if sph_hit is not None:
            raise FileNotFoundError(
                f"'{query}' is in SPH (not VAB) — run: .venv/bin/python tools/studio_server.py --inspect-craft \"SPH/{sph_hit.stem}\""
            )
    raise FileNotFoundError(f"No craft matching '{query}'. Available: {[c.stem for c in crafts[:10]]}")


def _parse_kv_top_level(blk: str) -> dict[str, str]:
    """Parse top-level `key = value` pairs in a ConfigNode block, skipping nested subblocks."""
    kv: dict[str, str] = {}
    depth = 0
    for raw in blk.splitlines():
        line = raw.strip()
        if not line:
            continue
        if "{" in line or "}" in line:
            depth += line.count("{") - line.count("}")
            if depth < 0:
                depth = 0
            continue
        if depth == 0 and "=" in line:
            k, v = line.split("=", 1)
            kv[k.strip()] = v.strip()
    return kv


def _safe_float(val: str | None, default: float = 0.0) -> float:
    if val is None or val == "":
        return default
    try:
        return float(val)
    except ValueError:
        return default


_RC_TYPE_MAP = {0: "main", 1: "drogue", 2: "drag"}


def _parse_realchute(rc_mblk: str, proc_mblk: str | None) -> dict:
    """Extract RealChuteModule settings and per-canopy PARACHUTE parameters."""
    kv = _parse_kv_top_level(rc_mblk)
    proc_types: list[str | None] = []
    if proc_mblk:
        for cblk in _extract_subblocks(proc_mblk, "CHUTE"):
            ckv = _parse_kv_top_level(cblk)
            tid_raw = ckv.get("typeID")
            try:
                proc_types.append(_RC_TYPE_MAP.get(int(tid_raw)) if tid_raw is not None else None)
            except ValueError:
                proc_types.append(None)

    canopies: list[dict] = []
    for idx, pblk in enumerate(_extract_subblocks(rc_mblk, "PARACHUTE")):
        pkv = _parse_kv_top_level(pblk)
        material = pkv.get("material", "?")
        ctype = proc_types[idx] if idx < len(proc_types) and proc_types[idx] else None
        if ctype is None:
            mat_l = material.lower()
            if "kevlar" in mat_l:
                ctype = "drogue"
            elif "silk" in mat_l:
                ctype = "drag"
            else:
                ctype = "main"
        canopies.append(
            {
                "type": ctype,
                "material": material,
                "min_is_pressure": pkv.get("minIsPressure", "False").lower() == "true",
                "min_deployment": _safe_float(pkv.get("minDeployment"), 0.0),
                "min_pressure": _safe_float(pkv.get("minPressure"), 0.0),
                "deployment_alt": _safe_float(pkv.get("deploymentAlt"), 0.0),
                "cut_alt": _safe_float(pkv.get("cutAlt"), -1.0),
                "pre_diam": _safe_float(pkv.get("preDeployedDiameter"), 0.0),
                "dep_diam": _safe_float(pkv.get("deployedDiameter"), 0.0),
                "canopy_count": int(_safe_float(pkv.get("canopyCount"), 1.0)),
            }
        )

    return {
        "must_go_down": kv.get("mustGoDown", "True").lower() == "true",
        "cut_speed": _safe_float(kv.get("cutSpeed"), 0.5),
        "deploy_on_ground": kv.get("deployOnGround", "False").lower() == "true",
        "staging_enabled": kv.get("stagingEnabled", "True").lower() == "true",
        "canopies": canopies,
    }


def _parse_abort_actions(actions_blk: str) -> set[str]:
    """Return action names inside an ACTIONS { ... } block whose actionGroup includes Abort."""
    bound: set[str] = set()
    for m in re.finditer(r"^\s*([A-Za-z0-9_]+)\s*\n\s*\{([^}]*)\}", actions_blk, re.M):
        act_name, body = m.group(1), m.group(2)
        m_grp = re.search(r"^\s*actionGroup\s*=\s*(.+)", body, re.M)
        if not m_grp:
            continue
        tokens = {tok.lower() for tok in re.split(r"[,\s]+", m_grp.group(1).strip()) if tok}
        if "abort" in tokens:
            bound.add(act_name)
    return bound


def _parse_craft_parts(text: str, catalog: dict[str, dict]) -> list[dict]:
    raw_parts = text.split("\nPART\n")[1:]
    parsed: list[dict] = []
    for block in raw_parts:
        lines = block.splitlines()
        uid = next((l.split("=", 1)[1].strip() for l in lines if l.strip().startswith("part =")), "?")
        base_name, craft_id = uid.rsplit("_", 1) if "_" in uid else (uid, "")
        key = norm_name(base_name)
        pos = next((l.split("=", 1)[1].strip() for l in lines if l.strip().startswith("pos =")), "0,0,0")
        y = float(pos.split(",")[1]) if "," in pos else 0.0
        istg = int(next((l.split("=", 1)[1].strip() for l in lines if l.strip().startswith("istg =")), "-1"))
        thrust_str = next(
            (l.split("=", 1)[1].strip() for l in lines if l.strip().startswith("thrustPercentage =")), ""
        )
        fprio = next(
            (l.split("=", 1)[1].strip() for l in lines if l.strip().startswith(("resPri =", "flowPriority ="))),
            "",
        )
        mod_mass_str = next(
            (l.split("=", 1)[1].strip() for l in lines if l.strip().startswith("modMass =")),
            "0",
        )
        mod_mass = float(mod_mass_str) if mod_mass_str else 0.0
        links = [l.split("=", 1)[1].strip() for l in lines if l.strip().startswith("link =")]
        fsm = sum(1 for l in lines if "XSECTION" in l)
        is_engine_plate = "engineplate" in base_name.lower()
        att_nodes: dict[str, str] = {}
        for l in lines:
            ls = l.strip()
            if ls.startswith("attN = "):
                rhs_full = ls.split("=", 1)[1].strip()
                if "," in rhs_full:
                    node_name, rhs = (s.strip() for s in rhs_full.split(",", 1))
                    if not rhs.startswith("Null"):
                        # Format: <part_uid>_<x>|<y>|<z>_...
                        m_att = re.match(r"(.+?_\d+)_", rhs)
                        if m_att:
                            att_nodes[node_name] = m_att.group(1)
        bottom_child = att_nodes.get("bottom")
        decoupler_enabled = True
        fairing_staging_enabled = True
        docking_crossfeed: bool | None = None
        modules: set[str] = set()
        abort_actions: dict[str, set[str]] = defaultdict(set)
        fairing_interstage_id = ""
        rc_mblk: str | None = None
        proc_mblk: str | None = None
        for mblk in _extract_subblocks(block, "MODULE"):
            m_name = re.search(r"^\s*name\s*=\s*(\S+)", mblk, re.M)
            mod_name = m_name.group(1).strip() if m_name else ""
            if mod_name:
                modules.add(mod_name)
            if mod_name == "ModuleDecouple":
                m_se = re.search(r"^\s*stagingEnabled\s*=\s*(\S+)", mblk, re.M)
                if m_se and m_se.group(1).lower() == "false":
                    decoupler_enabled = False
            elif mod_name == "ModuleDockingNode":
                m_cf = re.search(r"^\s*crossfeed\s*=\s*(\S+)", mblk, re.M)
                docking_crossfeed = (m_cf.group(1).strip().lower() != "false") if m_cf else True
            elif mod_name == "ModuleProceduralFairing":
                m_se = re.search(r"^\s*stagingEnabled\s*=\s*(\S+)", mblk, re.M)
                if m_se and m_se.group(1).lower() == "false":
                    fairing_staging_enabled = False
                m_ic = re.search(r"^\s*interstageCraftID\s*=\s*(\S+)", mblk, re.M)
                if m_ic and m_ic.group(1).strip() not in ("", "0"):
                    fairing_interstage_id = m_ic.group(1).strip()
            elif mod_name == "RealChuteModule":
                rc_mblk = mblk
            elif mod_name == "ProceduralChute":
                proc_mblk = mblk
            if mod_name:
                for ablk in _extract_subblocks(mblk, "ACTIONS"):
                    bound = _parse_abort_actions(ablk)
                    if bound:
                        abort_actions[mod_name].update(bound)
        realchute = _parse_realchute(rc_mblk, proc_mblk) if rc_mblk is not None else None

        resources: dict[str, float] = {}
        for rblk in _extract_subblocks(block, "RESOURCE"):
            rn = re.search(r"^\s*name\s*=\s*(\S+)", rblk, re.M)
            ra = re.search(r"^\s*amount\s*=\s*([0-9.eE+-]+)", rblk, re.M)
            if rn and ra:
                resources[rn.group(1)] = float(ra.group(1))

        spec = catalog.get(key, {})
        parsed.append(
            {
                "uid": uid,
                "craft_id": craft_id,
                "base": base_name,
                "key": key,
                "y": y,
                "istg": istg,
                "thrust_pct": float(thrust_str) if thrust_str else 100.0,
                "thrust_str": thrust_str,
                "fprio": fprio,
                "links": links,
                "att_nodes": att_nodes,
                "fsm": fsm,
                "modules": modules,
                "abort_actions": dict(abort_actions),
                "fairing_interstage_id": fairing_interstage_id,
                "resources": resources,
                "dry_mass": max(0.0, float(spec.get("mass", 0.0)) + mod_mass),
                "engine": spec.get("engine"),
                "gimbal": float(spec.get("gimbal", 0.0)),
                "torque": float(spec.get("torque", 0.0)),
                "is_decoupler": bool(spec.get("is_decoupler", False)) and decoupler_enabled,
                "decoupler_enabled": decoupler_enabled,
                "fairing_staging_enabled": fairing_staging_enabled,
                "is_engine_plate": is_engine_plate,
                "decoupled_child": bottom_child if is_engine_plate else None,
                "is_clamp": bool(spec.get("is_clamp", False)),
                "is_fairing": bool(spec.get("is_fairing", False)),
                "category": str(spec.get("category", "")),
                "docking_crossfeed": docking_crossfeed,
                "realchute": realchute,
            }
        )
    return parsed


def _simulate_stages(
    parts: list[dict],
    payload_t: float = 0.0,
    *,
    body_g: float = G_MUN,
    body_p_atm: float = 0.0,
) -> list[dict]:
    """Walk the part tree and compute per-stage wet/dry mass, TWR (SL/Vac/body), and delta-v."""
    if not parts:
        return []
    by_uid = {p["uid"]: p for p in parts}
    parent_of: dict[str, str] = {}
    for p in parts:
        for ch in p["links"]:
            if ch in by_uid:
                parent_of[ch] = p["uid"]

    # Determine when each part leaves the vessel (highest ancestor decoupler/clamp istg).
    # Engine plates stay with the upper stage and only drop the subtree attached to their `bottom` node.
    dropped_at: dict[str, int] = {}
    for p in parts:
        uid = p["uid"]
        drop = -1
        cur: str | None = uid
        child_prev: str | None = None
        while cur is not None:
            cp = by_uid[cur]
            if cp["is_clamp"]:
                drop = max(drop, cp["istg"])
            elif cp["is_decoupler"]:
                if cp["is_engine_plate"]:
                    if child_prev is not None and child_prev == cp["decoupled_child"]:
                        drop = max(drop, cp["istg"])
                else:
                    drop = max(drop, cp["istg"])
            child_prev = cur
            cur = parent_of.get(cur)
        dropped_at[uid] = drop

    max_stage = max((p["istg"] for p in parts if p["istg"] >= 0), default=0)
    # Track remaining propellant mass per part & resource across stages.
    rem_res: dict[str, dict[str, float]] = {p["uid"]: dict(p["resources"]) for p in parts}

    def part_res_mass(uid: str) -> float:
        return sum(amt * RESOURCE_DENSITY.get(rn, 0.0) for rn, amt in rem_res[uid].items())

    def _edge_blocks_fuel(parent_uid: str, child_uid: str) -> bool:
        pp = by_uid[parent_uid]
        cp = by_uid[child_uid]
        if pp["is_fairing"] or cp["is_fairing"]:
            return True
        if pp["is_engine_plate"] and child_uid == pp["decoupled_child"]:
            return True
        if cp["is_engine_plate"] and parent_uid == cp["decoupled_child"]:
            return True
        return (pp["is_decoupler"] and not pp["is_engine_plate"]) or (
            cp["is_decoupler"] and not cp["is_engine_plate"]
        )

    def fuel_component(start_uid: str, present_set: set[str]) -> set[str]:
        """Connected parts sharing fuel (stops at decoupler, fairing, and engine-plate bottom boundaries)."""
        visited: set[str] = set()
        stack = [start_uid]
        while stack:
            u = stack.pop()
            if u in visited or u not in present_set:
                continue
            visited.add(u)
            up = by_uid[u]
            for ch in up["links"]:
                if ch in present_set and ch not in visited and not _edge_blocks_fuel(u, ch):
                    stack.append(ch)
            par = parent_of.get(u)
            if par and par in present_set and par not in visited and not _edge_blocks_fuel(par, u):
                stack.append(par)
        return visited

    rows: list[dict] = []
    for st in range(max_stage, -1, -1):
        # Launch clamps drop at liftoff (istg == max_stage); decouplers drop their subtree when st <= drop.
        present = [
            p
            for p in parts
            if not p["is_clamp"]
            and (dropped_at[p["uid"]] < st or (dropped_at[p["uid"]] == st and st == max_stage and p["is_clamp"]))
        ]
        # Wait: if a decoupler fires at stage `st`, its subtree is gone *during* stage `st`.
        present = [p for p in parts if not p["is_clamp"] and dropped_at[p["uid"]] < st]
        present_set = {p["uid"] for p in present}
        if not present:
            continue

        # Identify engines active during stage st (already activated: istg >= st) that have propellant.
        active_engines = []
        for p in present:
            eng = p["engine"]
            if not eng or p["istg"] < st:
                continue
            props = eng["propellants"]
            if eng["is_srb"]:
                comp = {p["uid"]}
            else:
                comp = fuel_component(p["uid"], present_set)
            # Check if every required propellant exists in the connected component
            avail_mass = 0.0
            has_all = True
            for rn in props:
                if rn == "ElectricCharge":
                    continue
                amt = sum(rem_res[u].get(rn, 0.0) for u in comp)
                if amt <= 1e-4:
                    has_all = False
                    break
                avail_mass += amt * RESOURCE_DENSITY.get(rn, 0.0)
            if has_all and avail_mass > 1e-4:
                active_engines.append((p, comp))

        m_wet = sum(p["dry_mass"] + part_res_mass(p["uid"]) for p in present) + payload_t
        if not active_engines:
            rows.append(
                {
                    "stage": st,
                    "engines": [],
                    "m_wet": m_wet,
                    "m_dry": m_wet,
                    "twr_sl": 0.0,
                    "twr_vac": 0.0,
                    "twr_mun": 0.0,
                    "twr_body": 0.0,
                    "dv_sl": 0.0,
                    "dv_vac": 0.0,
                    "burn_s": 0.0,
                    "min_gimbal": None,
                }
            )
            continue

        # Compute stoichiometric burn duration until the FIRST required propellant in any active pool runs empty.
        # Group per-propellant mass flow rates by connected fuel component.
        pool_prop_mdot: dict[frozenset[str], dict[str, float]] = defaultdict(lambda: defaultdict(float))
        total_f_vac = 0.0
        total_f_sl = 0.0
        total_mdot = 0.0
        gimbals: list[float] = []
        eng_names: list[str] = []

        for p, comp in active_engines:
            eng = p["engine"]
            scale = p["thrust_pct"] / 100.0
            f_vac = eng["thrust_vac"] * scale
            f_sl = f_vac * (eng["isp_sl"] / eng["isp_vac"]) if eng["isp_vac"] > 0 else f_vac
            mdot = f_vac / (eng["isp_vac"] * G0)  # tonnes/s
            total_f_vac += f_vac
            total_f_sl += f_sl
            total_mdot += mdot
            gimbals.append(p["gimbal"])
            eng_names.append(p["base"])

            pool_key = frozenset(comp)
            raw_props = eng.get("propellant_ratios") or eng["propellants"]
            prop_items = raw_props.items() if isinstance(raw_props, dict) else ((rn, 1.0) for rn in raw_props)
            prop_weights: dict[str, float] = {}
            for rn, ratio in prop_items:
                if rn == "ElectricCharge":
                    continue
                dens = RESOURCE_DENSITY.get(rn, 0.0)
                if float(ratio) > 0.0 and dens > 0.0:
                    prop_weights[rn] = float(ratio) * dens
            weight_sum = sum(prop_weights.values())
            if weight_sum > 0.0:
                for rn, w_num in prop_weights.items():
                    pool_prop_mdot[pool_key][rn] += mdot * (w_num / weight_sum)

        # Limiting burn time = shortest stoichiometric time for any required propellant in any active pool to empty.
        burn_s = float("inf")
        for pool_key, prop_mdots in pool_prop_mdot.items():
            for rn, mdot_rn in prop_mdots.items():
                if mdot_rn <= 0.0:
                    continue
                dens = RESOURCE_DENSITY.get(rn, 0.0)
                avail_mass = sum(rem_res[u].get(rn, 0.0) * dens for u in pool_key)
                burn_s = min(burn_s, avail_mass / mdot_rn)
        if not math.isfinite(burn_s):
            burn_s = 0.0

        # Subtract exact stoichiometric burned mass per propellant from each active pool.
        prop_burned = 0.0
        for pool_key, prop_mdots in pool_prop_mdot.items():
            for rn, mdot_rn in prop_mdots.items():
                if mdot_rn <= 0.0:
                    continue
                dens = RESOURCE_DENSITY.get(rn, 0.0)
                if dens <= 0.0:
                    continue
                need_mass = mdot_rn * burn_s
                avail_mass = sum(rem_res[u].get(rn, 0.0) * dens for u in pool_key)
                frac = min(1.0, need_mass / avail_mass) if avail_mass > 0.0 else 0.0
                if frac >= 1.0 - 1e-9:
                    frac = 1.0
                prop_burned += avail_mass * frac
                for u in pool_key:
                    if rn in rem_res[u]:
                        rem_res[u][rn] *= 1.0 - frac

        m_dry = max(0.01, m_wet - prop_burned)
        stage_torque = sum(p["torque"] for p in present)
        isp_vac_eff = total_f_vac / (total_mdot * G0) if total_mdot > 0 else 0.0
        isp_sl_eff = total_f_sl / (total_mdot * G0) if total_mdot > 0 else 0.0
        ln_ratio = math.log(m_wet / m_dry) if m_wet > m_dry else 0.0

        f_body = total_f_vac + (total_f_sl - total_f_vac) * body_p_atm
        rows.append(
            {
                "stage": st,
                "engines": eng_names,
                "m_wet": m_wet,
                "m_dry": m_dry,
                "twr_sl": total_f_sl / (m_wet * G0),
                "twr_vac": total_f_vac / (m_wet * G0),
                "twr_mun": total_f_vac / (m_wet * G_MUN),
                "twr_body": f_body / (m_wet * body_g),
                "dv_sl": isp_sl_eff * G0 * ln_ratio,
                "dv_vac": isp_vac_eff * G0 * ln_ratio,
                "burn_s": burn_s,
                "min_gimbal": min(gimbals) if gimbals else None,
                "torque": stage_torque,
            }
        )

    return rows


def _engine_abort_actions(part: dict) -> set[str]:
    acts = part["abort_actions"]
    return acts.get("ModuleEnginesFX", set()) | acts.get("ModuleEngines", set())


def _severed_abort_edges(
    part: dict,
    parent_of: dict[str, str],
    adj: dict[str, set[str]],
) -> list[frozenset[str]]:
    """Return undirected vessel-graph edges severed when `part` fires its Abort decoupling action."""
    uid = part["uid"]
    neighbors = adj.get(uid, set())
    if not neighbors:
        return []
    att = part["att_nodes"]
    acts = part["abort_actions"]
    dec_abort = acts.get("ModuleDecouple", set()) | acts.get("ModuleAnchoredDecoupler", set())
    dock_abort = acts.get("ModuleDockingNode", set())
    edges: list[frozenset[str]] = []

    if "DecoupleAction" in dec_abort:
        if part["key"] == "launchescapesystem":
            target = att.get("bottom")
            if target and target in neighbors:
                edges.append(frozenset((uid, target)))
            elif parent_of.get(uid) in neighbors:
                edges.append(frozenset((uid, parent_of[uid])))
            else:
                edges.extend(frozenset((uid, nb)) for nb in neighbors)
        elif part["is_engine_plate"]:
            target = part["decoupled_child"]
            if target and target in neighbors:
                edges.append(frozenset((uid, target)))
        elif "separator" in part["base"].lower():
            matched = [att[n] for n in ("top", "bottom") if att.get(n) in neighbors]
            if matched:
                edges.extend(frozenset((uid, nb)) for nb in matched)
            else:
                edges.extend(frozenset((uid, nb)) for nb in neighbors)
        elif "ModuleAnchoredDecoupler" in part["modules"] or "radial" in part["base"].lower():
            children = [ch for ch in part["links"] if ch in neighbors]
            if children:
                edges.extend(frozenset((uid, ch)) for ch in children)
            elif parent_of.get(uid) in neighbors:
                edges.append(frozenset((uid, parent_of[uid])))
        else:
            # Standard stack decoupler / heat shield jettison (KSP explosiveNodeID defaults to `top`).
            for cand in (att.get("top"), att.get("bottom"), parent_of.get(uid)):
                if cand and cand in neighbors:
                    edges.append(frozenset((uid, cand)))
                    break

    if dock_abort & {"DecoupleAction", "UndockAction"}:
        # ModuleDockingNode separates at its docking face (`top`).
        for cand in (att.get("top"), parent_of.get(uid)):
            if cand and cand in neighbors:
                edges.append(frozenset((uid, cand)))
                break

    return edges


def _group_engine_labels(eng_parts: list[dict]) -> str:
    counts: dict[tuple[int, str], int] = defaultdict(int)
    for p in eng_parts:
        counts[(p["istg"], p["base"])] += 1
    items = []
    for (stg, base), cnt in sorted(counts.items(), key=lambda kv: (-kv[0][0], kv[0][1])):
        prefix = f"{cnt}x " if cnt > 1 else ""
        items.append(f"{prefix}{base} (Stage {stg})")
    return ", ".join(items)


def _check_les_abort(
    parts: list[dict],
    burn_rows: list[dict],
    blockers: list[str],
    warnings: list[str],
) -> str | None:
    """Verify Launch Escape System (LES) and Abort action-group safety invariants."""
    les_parts = [p for p in parts if p["key"] == "launchescapesystem"]
    if not les_parts:
        return None

    b0 = len(blockers)
    w0 = len(warnings)

    by_uid = {p["uid"]: p for p in parts}
    by_craft_id = {p["craft_id"]: p for p in parts if p["craft_id"]}
    parent_of: dict[str, str] = {}
    adj: dict[str, set[str]] = defaultdict(set)
    for p in parts:
        for ch in p["links"]:
            if ch in by_uid:
                parent_of[ch] = p["uid"]
                adj[p["uid"]].add(ch)
                adj[ch].add(p["uid"])

    # 1. LES Ignition & premature LES jettison check.
    les_self_decoupled = False
    for les in les_parts:
        les_eng_abort = _engine_abort_actions(les)
        if not (les_eng_abort & {"ActivateAction", "OnAction", "ToggleAction"}):
            blockers.append(
                f"Abort group missing LES ignition: {les['base']} has no ActivateAction bound to Abort."
            )
        if "DecoupleAction" in les["abort_actions"].get("ModuleDecouple", set()):
            les_self_decoupled = True
            blockers.append(
                f"Abort group binds {les['base']} DecoupleAction — LES would jettison before pulling the capsule clear."
            )

    # 2. Sever Abort-bound decoupler/docking-port edges and trace escaping pod subgraph from LES.
    severed_edges: set[frozenset[str]] = set()
    abort_decouplers: list[dict] = []
    for p in parts:
        edges = _severed_abort_edges(p, parent_of, adj)
        if edges:
            severed_edges.update(edges)
            if p["key"] != "launchescapesystem":
                abort_decouplers.append(p)

    pod_uids: set[str] = set()
    stack = [les["uid"] for les in les_parts]
    while stack:
        u = stack.pop()
        if u in pod_uids:
            continue
        pod_uids.add(u)
        for nb in adj.get(u, ()):
            if nb not in pod_uids and frozenset((u, nb)) not in severed_edges:
                stack.append(nb)
    booster_uids = set(by_uid.keys()) - pod_uids

    if len(pod_uids) <= len(les_parts) and not les_self_decoupled:
        blockers.append(
            "Abort group decouples LaunchEscapeSystem from the capsule — LES would fly away without the pod."
        )

    # Identify Kerbin ascent booster stages (S1 + lower-atmosphere sustainer before 2,400 m/s).
    ascent_stage_nums: set[int] = set()
    cum_dv = 0.0
    for idx_r, r in enumerate(burn_rows):
        if idx_r == 0 or cum_dv < 2400.0:
            ascent_stage_nums.add(r["stage"])
        cum_dv += r["dv_vac"]

    other_engines = [p for p in parts if p["engine"] and p["key"] != "launchescapesystem"]
    ascent_engines = [p for p in other_engines if p["istg"] in ascent_stage_nums] or other_engines

    # 3. Proper pod detachment from booster stack.
    if other_engines and not abort_decouplers:
        blockers.append(
            "Abort group has no pod-separation decoupler bound to Abort — LES would fire while still bolted to the booster."
        )
    elif abort_decouplers:
        stuck_ascent = [p for p in ascent_engines if p["uid"] in pod_uids]
        if stuck_ascent:
            blockers.append(
                f"Abort decoupler leaves booster engine(s) attached to escaping pod ({_group_engine_labels(stuck_ascent)}) "
                "— bind the capsule decoupler above the booster."
            )

    # 4. Accidental activation/toggle of any non-LES engine on Abort.
    bad_eng_by_act: dict[str, list[dict]] = defaultdict(list)
    for p in other_engines:
        bad_acts = sorted(_engine_abort_actions(p) & {"ActivateAction", "ToggleAction", "OnAction"})
        if bad_acts:
            bad_eng_by_act["/".join(bad_acts)].append(p)
    for act_label, bad_parts in bad_eng_by_act.items():
        blockers.append(
            f"Abort group binds {act_label} on {_group_engine_labels(bad_parts)} "
            "— would ignite/toggle a non-LES engine during abort (use ShutdownAction instead)."
        )

    # 5. Fairing weld clearance (ModuleProceduralFairing interstageCraftID welded to escaping pod).
    welded_fairings_ok: list[str] = []
    for fp in parts:
        if "ModuleProceduralFairing" not in fp["modules"] or fp["fsm"] <= 0:
            continue
        ic_id = fp["fairing_interstage_id"]
        if not ic_id or ic_id not in by_craft_id:
            continue
        target = by_craft_id[ic_id]
        welded_to_pod = target["uid"] in pod_uids and (
            fp["uid"] not in pod_uids or (not abort_decouplers and fp["y"] < target["y"])
        )
        if not welded_to_pod:
            continue
        fairing_abort = fp["abort_actions"].get("ModuleProceduralFairing", set())
        if "DeployFairingAction" in fairing_abort:
            welded_fairings_ok.append(fp["base"])
        else:
            blockers.append(
                f"Fairing {fp['base']} is welded to escaping pod ({target['base']}, interstageCraftID={ic_id}) "
                "without DeployFairingAction bound to Abort — capsule cannot clear fairing."
            )

    # 6. Booster ascent engine shutdown check (WARNING for shutdownable liquid engines).
    shutdown_pool = (
        [p for p in ascent_engines if p["uid"] in booster_uids] if abort_decouplers else ascent_engines
    )
    liquid_ascent = [p for p in shutdown_pool if not p["engine"].get("is_srb", False)]
    missing_shutdown = [p for p in liquid_ascent if "ShutdownAction" not in _engine_abort_actions(p)]
    if missing_shutdown:
        warnings.append(
            f"Abort group does not shut down booster ascent engine(s): {_group_engine_labels(missing_shutdown)} "
            "— bind ShutdownAction to Abort."
        )

    les_blockers = len(blockers) - b0
    les_warnings = len(warnings) - w0
    if les_blockers > 0:
        warn_part = f", {les_warnings} warning(s)" if les_warnings else ""
        return f"FAIL ({les_blockers} blocker(s){warn_part}) — see CRITICAL BLOCKERS below"

    details: list[str] = ["LES ignite"]
    if abort_decouplers:
        dec_names = ", ".join(sorted({d["base"] for d in abort_decouplers}))
        details.append(f"decouple={dec_names} ({len(pod_uids)} pod parts)")
    if welded_fairings_ok:
        details.append(f"fairing={', '.join(sorted(set(welded_fairings_ok)))} deploy")
    if liquid_ascent:
        sd_ok = [p for p in liquid_ascent if p not in missing_shutdown]
        if sd_ok:
            details.append(f"shutdown={', '.join(sorted({p['base'] for p in sd_ok}))}")
    elif shutdown_pool:
        details.append("shutdown=N/A (SRB)")

    if les_warnings > 0:
        return f"WARN ({'; '.join(details)}; {les_warnings} warning(s))"
    return f"OK ({'; '.join(details)})"


def _audit_realchutes(
    parts: list[dict],
    body_name: str,
    blockers: list[str],
    warnings: list[str],
) -> list[str]:
    """Audit RealChuteModule parts and append any blockers/warnings; returns formatted report lines."""
    rc_parts = [p for p in parts if p.get("realchute")]
    if not rc_parts:
        return []
    rc_parts.sort(key=lambda p: (-p["y"], p["base"], p["uid"]))

    part_w = max(10, max(len(p["base"]) for p in rc_parts))
    lines = [
        f"  {'Part':<{part_w}s} | Stg | Type   | Mat    | GoDown | MinP  | MinTrig    | DepAlt | CutAlt | PreD   | DepD",
        f"  {'-' * part_w}-+-----+--------+--------+--------+-------+------------+--------+--------+--------+-------",
    ]

    blocker_counts: dict[tuple[str, int, str], int] = defaultdict(int)
    warning_counts: dict[tuple[str, int, str], int] = defaultdict(int)

    for p in rc_parts:
        rc = p["realchute"]
        base = p["base"]
        stg = p["istg"]
        go_down = rc["must_go_down"]
        if not go_down:
            blocker_counts[(base, stg, "mustGoDown = False — parachute can pre-deploy on ascent!")] += 1

        for can in rc["canopies"]:
            ctype = can["type"]
            mat = can["material"]
            min_is_p = can["min_is_pressure"]
            min_dep = can["min_deployment"]
            min_p = can["min_pressure"]
            dep_alt = can["deployment_alt"]
            cut_alt = can["cut_alt"]
            pre_d = can["pre_diam"]
            dep_d = can["dep_diam"]

            trig_s = f"{min_p:.3g} atm" if min_is_p else f"{min_dep:.0f} m"
            cut_s = f"{cut_alt:.0f} m" if cut_alt > 0.0 else "off"
            lines.append(
                f"  {base:<{part_w}s} | {stg:3d} | {ctype:<6s} | {mat:<6s} | "
                f"{str(go_down):<6s} | {str(min_is_p):<5s} | {trig_s:<10s} | "
                f"{dep_alt:4.0f} m | {cut_s:>6s} | {pre_d:4.1f} m | {dep_d:4.1f} m"
            )

            if cut_alt > 0.0 and cut_alt >= dep_alt:
                warning_counts[
                    (
                        base,
                        stg,
                        f"({ctype}) cutAlt ({cut_alt:.0f} m) >= deploymentAlt ({dep_alt:.0f} m) "
                        "— chute would cut before full inflation.",
                    )
                ] += 1

            if body_name == "Duna":
                if min_is_p and min_p > 0.04:
                    blocker_counts[
                        (
                            base,
                            stg,
                            f"({ctype}) minIsPressure = True with minPressure = {min_p:.3g} atm "
                            "(> 0.04 atm on Duna; datum surface is 0.067 atm — chute may fail to open in time!).",
                        )
                    ] += 1
                elif min_is_p:
                    warning_counts[
                        (
                            base,
                            stg,
                            f"({ctype}) minIsPressure = True ({min_p:.3g} atm) on Duna — prefer altitude trigger (minIsPressure = False).",
                        )
                    ] += 1
                if ctype == "main" and dep_alt < 800.0:
                    warning_counts[
                        (
                            base,
                            stg,
                            f"(main) deploymentAlt = {dep_alt:.0f} m (< 800 m on Duna — low inflation margin in thin air).",
                        )
                    ] += 1
                if ctype == "main" and dep_d < 20.0:
                    warning_counts[
                        (
                            base,
                            stg,
                            f"(main) deployedDiameter = {dep_d:.1f} m (< 20 m on Duna — high terminal velocity in thin air).",
                        )
                    ] += 1
            elif body_name == "Kerbin":
                if ctype != "drag" and dep_alt < 400.0:
                    warning_counts[
                        (
                            base,
                            stg,
                            f"({ctype}) deploymentAlt = {dep_alt:.0f} m (< 400 m on Kerbin — low inflation margin).",
                        )
                    ] += 1

    for (base, stg, detail), cnt in blocker_counts.items():
        prefix = f"{cnt}x " if cnt > 1 else ""
        blockers.append(f"RealChute {prefix}{base} (Stage {stg}): {detail}")
    for (base, stg, detail), cnt in warning_counts.items():
        prefix = f"{cnt}x " if cnt > 1 else ""
        warnings.append(f"RealChute {prefix}{base} (Stage {stg}): {detail}")

    return lines


def _fuel_label(resources: dict[str, float]) -> str:
    if "LqdMethane" in resources and "Oxidizer" in resources:
        return "LCH4/Ox"
    if "LqdHydrogen" in resources and "Oxidizer" in resources:
        return "LH2/Ox"
    if "LiquidFuel" in resources and "Oxidizer" in resources:
        return "LF/Ox"
    if "LqdMethane" in resources:
        return "LCH4"
    if "LqdHydrogen" in resources:
        return "LH2"
    if "LiquidFuel" in resources:
        return "LF"
    return "Other"


def inspect_craft(path: Path, payload_t: float = 0.0, body: str = "Kerbin") -> int:
    body_name, body_g, body_atmo, body_p_atm = _resolve_body(body)
    is_kerbin = body_name == "Kerbin"
    text = path.read_text(encoding="utf-8", errors="replace").replace("\r\n", "\n")
    catalog = load_part_catalog()
    parts = _parse_craft_parts(text, catalog)

    pay_note = f", +{payload_t:.1f}t dummy payload" if payload_t > 0 else ""
    body_note = "" if is_kerbin else f", body={body_name} (g={body_g:.2f} m/s^2)"
    print(f"=== CRAFT PRE-FLIGHT: {path.stem} ({len(parts)} parts{pay_note}{body_note}) ===")
    stages: dict[int, list[tuple[float, str, str]]] = {}
    tanks: list[tuple[float, str, str]] = []
    payload_parts: list[tuple[float, str]] = []
    blockers: list[str] = []
    warnings: list[str] = []

    has_rnd = False
    has_rw = False
    has_solar = False
    has_antenna = False
    has_container = False
    has_heatshield = False
    has_legs = False

    all_children = {ch for p in parts for ch in p["links"]}
    roots = [p for p in parts if p["uid"] not in all_children]
    root_part = roots[0] if roots else (parts[0] if parts else None)
    is_subassembly = path.parent == SUBASSEMBLIES_DIR
    if root_part is not None:
        print(f"  ROOT : {root_part['uid']} (y={root_part['y']:.2f} m)")
        if payload_t <= 0.0 and not is_subassembly:
            root_is_cmd = (
                "ModuleCommand" in root_part["modules"]
                or root_part.get("category", "").lower() == "pods"
            )
            if not root_is_cmd:
                warnings.append(
                    f"ROOT part '{root_part['base']}' ({root_part['uid']}) has no ModuleCommand — "
                    "non-command roots break staging/dV calculation and post-separation focus retention "
                    "(re-root to the primary command pod or probe core)."
                )

    for p in parts:
        uid = p["uid"]
        low = uid.lower()
        y = p["y"]

        is_prop_tank = any(r in p["resources"] for r in ("LiquidFuel", "LqdMethane", "LqdHydrogen")) and not p["engine"]
        if is_prop_tank or "fueltank" in low or "adapter" in low or "rockomax" in low or "size1p5" in low:
            tanks.append((y, p["base"], f"{_fuel_label(p['resources']):7s} prio={p['fprio'] or '0'}"))
        if any(k in low for k in ("antenna", "relay", "dish", "solar", "battery", "scansat", "science")):
            payload_parts.append((y, p["base"]))

        if "probe-rnd" in low:
            has_rnd = True
        if any(k in low for k in ("sasmodule", "advsasmodule", "probecorehex", "probecoreocto")):
            has_rw = True
        if "solar" in low or "ModuleDeployableSolarPanel" in p["modules"]:
            has_solar = True
        if "antenna" in low or "relay" in low or "dish" in low:
            has_antenna = True
        if "sciencebox" in low:
            has_container = True
        if "heatshield" in low:
            has_heatshield = True
        if "landingleg" in low:
            has_legs = True

        interesting = (
            "fairing",
            "decoupler",
            "separator",
            "engine",
            "pug",
            "booster",
            "shrimp",
            "mite",
            "clamp",
            "parachute",
            "heatshield",
            "science",
            "goo",
            "antenna",
            "relay",
            "solar",
            "winglet",
            "fin",
        )
        if any(k in low for k in interesting) or p["engine"] or p["is_decoupler"]:
            bits = []
            if p["thrust_str"]:
                bits.append(f"thrust={p['thrust_str']}%")
            if p["fsm"]:
                bits.append(f"fairing_xs={p['fsm']}")
            if not p["fairing_staging_enabled"]:
                bits.append("staging=off")
            stages.setdefault(p["istg"], []).append((y, uid, " ".join(bits)))

    print("\nStaging (bottom -> top):")
    for st in sorted(stages.keys(), reverse=True):
        if st < 0:
            continue
        print(f"  Stage {st}:")
        for y, uid, extra in sorted(stages[st], reverse=True):
            print(f"    y={y:6.2f}  {uid:38s} {extra}")

    burn_rows: list[dict] = []
    if catalog:
        sim_g = G_MUN if is_kerbin else body_g
        sim_p = 0.0 if is_kerbin else body_p_atm
        rows = _simulate_stages(parts, payload_t=payload_t, body_g=sim_g, body_p_atm=sim_p)
        burn_rows = [r for r in rows if r["engines"]]
        total_dv_vac = sum(r["dv_vac"] for r in burn_rows)
        body_col_lbl = "TWR Mun" if is_kerbin else f"TWR {body_name}"
        body_col_w = max(7, len(body_col_lbl))
        print("\nStage Performance (ModuleManager part specs):")
        print(f"  Stg | Wet (t) | Dry (t) | TWR SL | TWR Vac | {body_col_lbl:>{body_col_w}s} | dV SL  | dV Vac | Burn | RW (kNm) | Engines")
        print(f"  ----+---------+---------+--------+---------+{'-' * (body_col_w + 2)}+--------+--------+------+----------+--------")
        cum_dv = 0.0
        for idx_r, r in enumerate(burn_rows):
            eng_summary = ", ".join(sorted(set(f"{r['engines'].count(e)}x {e}" for e in r["engines"])))
            trq = r.get("torque", 0.0)
            twr_col_val = r["twr_mun"] if is_kerbin else r["twr_body"]
            print(
                f"  {r['stage']:3d} | {r['m_wet']:7.2f} | {r['m_dry']:7.2f} | "
                f"{r['twr_sl']:6.2f} | {r['twr_vac']:7.2f} | {twr_col_val:{body_col_w}.2f} | "
                f"{r['dv_sl']:6.0f} | {r['dv_vac']:6.0f} | {r['burn_s']:4.0f}s | {trq:8.1f} | {eng_summary}"
            )
            if is_kerbin:
                if idx_r == 0 and r["twr_sl"] < 1.15:
                    blockers.append(f"Stage {r['stage']} pad TWR SL is {r['twr_sl']:.2f} (< 1.15 — insufficient liftoff thrust).")
                elif idx_r == 0 and r["twr_sl"] < 1.25:
                    warnings.append(f"Stage {r['stage']} pad TWR SL is {r['twr_sl']:.2f} (< 1.25 — sluggish liftoff).")
                if idx_r == 0 and r["twr_sl"] > 2.50:
                    warnings.append(f"Stage {r['stage']} pad TWR SL is {r['twr_sl']:.2f} (> 2.50 — high Max-Q).")
                if idx_r > 0 and cum_dv < 2400.0 and r["twr_vac"] < 0.85:
                    blockers.append(
                        f"Stage {r['stage']} lower-atmosphere sustainer TWR Vac is {r['twr_vac']:.2f} "
                        f"(< 0.85 after {cum_dv:.0f} m/s ascent — WILL STALL in gravity turn; use larger booster/engine)."
                    )
                elif idx_r > 0 and cum_dv < 2400.0 and r["twr_vac"] < 1.15:
                    warnings.append(
                        f"Stage {r['stage']} lower-atmosphere sustainer TWR Vac is {r['twr_vac']:.2f} "
                        f"(< 1.15 after {cum_dv:.0f} m/s ascent — marginal climb margin)."
                    )
            else:
                min_body_twr = 1.2 if body_atmo else 1.3
                if r["twr_body"] < min_body_twr:
                    kind = "atmospheric" if body_atmo else "airless landing/ascent"
                    blockers.append(
                        f"Stage {r['stage']} {body_name} TWR is {r['twr_body']:.2f} "
                        f"(< {min_body_twr:.1f} — insufficient {kind} thrust on {body_name})."
                    )
            if cum_dv >= 2400.0 or idx_r == len(burn_rows) - 1:
                trq_ratio = trq / max(0.1, r["m_wet"])
                if trq <= 0.0:
                    warnings.append(
                        f"Stage {r['stage']} orbital stage has ZERO reaction-wheel torque — uncontrollable in vacuum!"
                    )
                elif trq_ratio < 0.25:
                    warnings.append(
                        f"Stage {r['stage']} orbital attitude torque is {trq:.1f} kNm ({trq_ratio:.2f} kNm/t < 0.25 kNm/t "
                        f"on {r['m_wet']:.2f}t) — slow slews; add Small Inline Reaction Wheel (5 kNm) or Advanced Inline Stabilizer (15 kNm)."
                    )
            if has_legs and idx_r == len(burn_rows) - 1:
                lander_body = "Mun" if is_kerbin else body_name
                if twr_col_val < 2.0:
                    warnings.append(f"Final lander Stage {r['stage']} {lander_body} TWR is {twr_col_val:.2f} (< 2.0).")
                if r["min_gimbal"] == 0.0:
                    warnings.append(
                        f"Final lander Stage {r['stage']} uses a 0-deg gimbal engine ({eng_summary}) — unstable if asymmetric."
                    )
            cum_dv += r["dv_vac"]
        print(f"  TOTAL VAC dV: {total_dv_vac:.0f} m/s")

    if tanks:
        print("\nFuel Tanks (top -> bottom):")
        for y, name, extra in sorted(tanks, reverse=True):
            print(f"    y={y:6.2f}  {name:32s} {extra}")

    if payload_parts:
        print("\nPayload / Power / Comms:")
        for y, name in sorted(payload_parts, reverse=True):
            print(f"    y={y:6.2f}  {name}")

    rc_lines = _audit_realchutes(parts, body_name, blockers, warnings)
    if rc_lines:
        print("\nRealChute Audit:")
        for line in rc_lines:
            print(line)

    fairing_parts = [p for p in parts if "fairing" in p["uid"].lower()]
    decoupler_parts = [p for p in parts if p["is_decoupler"] and "radial" not in p["uid"].lower()]
    for fp in fairing_parts:
        above_decs = [d for d in decoupler_parts if d["y"] > fp["y"] + 0.2 and d["istg"] > 0]
        if above_decs:
            warnings.append(
                f"Fairing {fp['base']} (y={fp['y']:.2f}m) sits BELOW decoupler {above_decs[0]['base']} "
                f"(y={above_decs[0]['y']:.2f}m, stage {above_decs[0]['istg']}) — mount fairing above core decoupler "
                f"or set fairing_alt_km below core-burnout altitude!"
            )

    if has_rnd and not has_rw:
        warnings.append("Probodobodyne RND has NO built-in reaction wheel — add a sasModule!")
    if not has_solar:
        warnings.append("No solar panels detected — verify battery lasts the entire mission!")
    if not has_antenna:
        warnings.append("No external antenna detected (probe core internal 5k only).")

    cf_ports = [p for p in parts if p.get("docking_crossfeed") is True]
    if tanks and cf_ports:
        port_list = ", ".join(
            f"{p['base']} (y={p['y']:.2f}m)" for p in sorted(cf_ports, key=lambda x: -x["y"])
        )
        warnings.append(
            f"Docking port crossfeed ENABLED on fueled craft: {port_list} — "
            "disable crossfeed in VAB PAW to prevent cross-draining propellant across docked stages."
        )

    les_summary = _check_les_abort(parts, burn_rows, blockers, warnings) if is_kerbin else None

    print(
        f"\nSubsystems: Solar={'YES' if has_solar else 'NO'} | Antenna={'YES' if has_antenna else 'NO'} | "
        f"ReturnUnit={'YES' if has_container else 'NO'} | HeatShield={'YES' if has_heatshield else 'NO'}"
    )
    if les_summary:
        print(f"Abort Group (LES): {les_summary}")
    if blockers:
        print("\nCRITICAL BLOCKERS (DO NOT LAUNCH):")
        for b in blockers:
            print(f"  X {b}")
    if warnings:
        print("\nWARNINGS:")
        for w in warnings:
            print(f"  ! {w}")
    if not blockers and not warnings:
        print("\nNo obvious pre-flight hazards detected.")
    return 1 if blockers else 0


def _print_parts_table(craft_path: Path) -> int:
    catalog = load_part_catalog()
    text = craft_path.read_text(encoding="utf-8", errors="replace")
    parts = _parse_craft_parts(text, catalog)
    print(f"=== PARTS TABLE: {craft_path.stem} ({len(parts)} parts) ===")
    total_wet = 0.0
    for p in sorted(parts, key=lambda x: x["y"], reverse=True):
        wet = p["dry_mass"] + sum(amt * RESOURCE_DENSITY.get(rn, 0.0) for rn, amt in p["resources"].items())
        total_wet += wet
        res_s = ", ".join(f"{rn}={amt:.0f}" for rn, amt in p["resources"].items() if amt > 0.01)
        stg_s = "off" if (not p["decoupler_enabled"] or not p["fairing_staging_enabled"]) else str(p["istg"])
        print(f"  y={p['y']:6.2f} stg={stg_s:>3s} wet={wet:6.3f}t  {p['base']:34s} {res_s}")
    print(f"TOTAL WET: {total_wet:.3f} t")
    return 0


def _list_crafts() -> int:
    vabs = sorted(VAB_DIR.glob("*.craft"), key=lambda p: p.stat().st_mtime, reverse=True)
    subs = sorted(SUBASSEMBLIES_DIR.glob("*.craft"), key=lambda p: p.stat().st_mtime, reverse=True) if SUBASSEMBLIES_DIR.is_dir() else []
    print(f"=== VAB CRAFTS ({len(vabs)}) ===")
    for p in vabs[:20]:
        if p.name != "Auto-Saved Ship.craft":
            print(f"  {p.stem}")
    print(f"\n=== SUBASSEMBLIES ({len(subs)}) ===")
    for p in subs:
        print(f"  {p.stem}")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Pre-flight inspect a saved OOPS VAB or Subassembly .craft file.")
    parser.add_argument("craft", nargs="?", default=None, help="Craft name substring or file path (default: newest VAB craft)")
    parser.add_argument("--payload", type=float, default=0.0, help="Optional simulated payload mass in tonnes on top of root")
    parser.add_argument(
        "--body",
        type=str,
        default="Kerbin",
        help="Target celestial body for TWR/blocker checks (default: Kerbin; e.g. Minmus, Mun, Duna)",
    )
    parser.add_argument("--parts", action="store_true", help="Dump full per-part mass, staging, and resource table")
    parser.add_argument("--list", action="store_true", help="List available VAB crafts and subassemblies")
    args = parser.parse_args()
    try:
        if args.list:
            return _list_crafts()
        path = pick_craft(args.craft)
        if args.parts:
            return _print_parts_table(path)
        return inspect_craft(path, payload_t=args.payload, body=args.body)
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
