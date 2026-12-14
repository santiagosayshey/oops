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


def _parse_craft_parts(text: str, catalog: dict[str, dict]) -> list[dict]:
    raw_parts = text.split("\nPART\n")[1:]
    parsed: list[dict] = []
    for block in raw_parts:
        lines = block.splitlines()
        uid = next((l.split("=", 1)[1].strip() for l in lines if l.strip().startswith("part =")), "?")
        base_name = uid.rsplit("_", 1)[0] if "_" in uid else uid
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
        links = [l.split("=", 1)[1].strip() for l in lines if l.strip().startswith("link =")]
        fsm = sum(1 for l in lines if "XSECTION" in l)
        is_engine_plate = "engineplate" in base_name.lower()
        bottom_child = None
        for l in lines:
            ls = l.strip()
            if ls.startswith("attN = bottom,"):
                rhs = ls.split("attN = bottom,", 1)[1].strip()
                if not rhs.startswith("Null"):
                    # Format: <part_uid>_<x>|<y>|<z>_...
                    m_att = re.match(r"(.+?_\d+)_", rhs)
                    if m_att:
                        bottom_child = m_att.group(1)
        decoupler_enabled = True
        for mblk in _extract_subblocks(block, "MODULE"):
            if re.search(r"^\s*name\s*=\s*ModuleDecouple\b", mblk, re.M):
                m_se = re.search(r"^\s*stagingEnabled\s*=\s*(\S+)", mblk, re.M)
                if m_se and m_se.group(1).lower() == "false":
                    decoupler_enabled = False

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
                "base": base_name,
                "key": key,
                "y": y,
                "istg": istg,
                "thrust_pct": float(thrust_str) if thrust_str else 100.0,
                "thrust_str": thrust_str,
                "fprio": fprio,
                "links": links,
                "fsm": fsm,
                "resources": resources,
                "dry_mass": float(spec.get("mass", 0.0)),
                "engine": spec.get("engine"),
                "gimbal": float(spec.get("gimbal", 0.0)),
                "torque": float(spec.get("torque", 0.0)),
                "is_decoupler": bool(spec.get("is_decoupler", False)) and decoupler_enabled,
                "decoupler_enabled": decoupler_enabled,
                "is_engine_plate": is_engine_plate,
                "decoupled_child": bottom_child if is_engine_plate else None,
                "is_clamp": bool(spec.get("is_clamp", False)),
                "is_fairing": bool(spec.get("is_fairing", False)),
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
        if pp["is_engine_plate"]:
            return child_uid == pp["decoupled_child"]
        return cp["is_decoupler"] and not cp["is_engine_plate"]

    def fuel_component(start_uid: str, present_set: set[str]) -> set[str]:
        """Connected parts sharing fuel (stops at decoupler / engine-plate bottom boundaries)."""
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

        # Compute burn duration until the FIRST active fuel pool runs empty during this stage.
        # Group engines by their fuel pool (component + propellant set).
        pool_mdot: dict[frozenset[str], float] = defaultdict(float)
        pool_res_names: dict[frozenset[str], set[str]] = defaultdict(set)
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
            pool_mdot[pool_key] += mdot
            for rn in eng["propellants"]:
                if rn != "ElectricCharge":
                    pool_res_names[pool_key].add(rn)

        # Limiting burn time = shortest time for any active fuel pool to empty.
        burn_s = float("inf")
        for pool_key, mdot in pool_mdot.items():
            if mdot <= 0:
                continue
            pool_mass = sum(
                rem_res[u].get(rn, 0.0) * RESOURCE_DENSITY.get(rn, 0.0)
                for u in pool_key
                for rn in pool_res_names[pool_key]
            )
            burn_s = min(burn_s, pool_mass / mdot)
        if not math.isfinite(burn_s):
            burn_s = 0.0

        # Subtract burned propellant proportionally from each active pool.
        prop_burned = 0.0
        for pool_key, mdot in pool_mdot.items():
            need_mass = mdot * burn_s
            pool_mass = sum(
                rem_res[u].get(rn, 0.0) * RESOURCE_DENSITY.get(rn, 0.0)
                for u in pool_key
                for rn in pool_res_names[pool_key]
            )
            frac = min(1.0, need_mass / pool_mass) if pool_mass > 0 else 0.0
            prop_burned += pool_mass * frac
            for u in pool_key:
                for rn in pool_res_names[pool_key]:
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
    if root_part is not None:
        print(f"  ROOT : {root_part['uid']} (y={root_part['y']:.2f} m)")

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
        if "solar" in low:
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
            stages.setdefault(p["istg"], []).append((y, uid, " ".join(bits)))

    print("\nStaging (bottom -> top):")
    for st in sorted(stages.keys(), reverse=True):
        if st < 0:
            continue
        print(f"  Stage {st}:")
        for y, uid, extra in sorted(stages[st], reverse=True):
            print(f"    y={y:6.2f}  {uid:38s} {extra}")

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

    print(
        f"\nSubsystems: Solar={'YES' if has_solar else 'NO'} | Antenna={'YES' if has_antenna else 'NO'} | "
        f"ReturnUnit={'YES' if has_container else 'NO'} | HeatShield={'YES' if has_heatshield else 'NO'}"
    )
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
        stg_s = "off" if not p["decoupler_enabled"] else str(p["istg"])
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
