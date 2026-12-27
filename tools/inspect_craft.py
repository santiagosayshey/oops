#!/usr/bin/env python3
"""Pre-flight VAB .craft inspector with ModuleManager-accurate stage mass, TWR, and delta-v checks."""

from __future__ import annotations

import argparse
from collections import defaultdict
from dataclasses import dataclass
import importlib.util
import math
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

try:
    from fsw.bodies import BODIES as FSW_BODIES, body_spec as fsw_body_spec
except ImportError:
    _bodies_spec = importlib.util.spec_from_file_location("_fsw_bodies_standalone", ROOT / "fsw" / "bodies.py")
    assert _bodies_spec is not None and _bodies_spec.loader is not None
    _bodies_mod = importlib.util.module_from_spec(_bodies_spec)
    sys.modules["_fsw_bodies_standalone"] = _bodies_mod
    _bodies_spec.loader.exec_module(_bodies_mod)
    FSW_BODIES = _bodies_mod.BODIES
    fsw_body_spec = _bodies_mod.body_spec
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
G_MUN = FSW_BODIES["mun"].surface_gravity

# CryoTanks ZBO conservative cooling rates (EC/s per 1,000 units) & Kerbin LKO eclipse duration.
_CRYO_LH2_EC_PER_1K = 0.072
_CRYO_LCH4_EC_PER_1K = 0.050
_CRYO_ECLIPSE_MIN_S = 720.0

_OPTIONAL_CATALOG: dict[str, dict] | None = None
_OPTIONAL_CATALOG_LOADED = False

# Stock KSP celestial bodies derived from fsw.bodies: (surface_gravity_ms2, has_atmosphere, surface_atm_clamped)
BODY_SPECS: dict[str, tuple[float, bool, float]] = {
    spec.name: (spec.surface_gravity, spec.has_atmosphere, spec.thrust_pressure_atm)
    for spec in FSW_BODIES.values()
}


def _resolve_body(name: str) -> tuple[str, float, bool, float]:
    spec = fsw_body_spec(name)
    if spec is not None:
        return spec.name, spec.surface_gravity, spec.has_atmosphere, spec.thrust_pressure_atm
    q = name.strip().lower()
    for canonical, (g, atmo, p_atm) in BODY_SPECS.items():
        if canonical.lower() == q:
            return canonical, g, atmo, p_atm
    raise ValueError(f"Unknown body '{name}'. Supported: {', '.join(BODY_SPECS.keys())}")


def _load_catalog_optional() -> dict[str, dict] | None:
    """Load the ModuleManager part catalog once per process, returning None if KSP/cache is absent."""
    global _OPTIONAL_CATALOG, _OPTIONAL_CATALOG_LOADED
    if _OPTIONAL_CATALOG_LOADED:
        return _OPTIONAL_CATALOG
    try:
        _OPTIONAL_CATALOG = load_part_catalog()
    except (FileNotFoundError, OSError):
        _OPTIONAL_CATALOG = None
    _OPTIONAL_CATALOG_LOADED = True
    return _OPTIONAL_CATALOG


def _match_craft_in_dir(directory: Path, stem_or_name: str) -> Path | None:
    if not directory.is_dir():
        return None
    raw = stem_or_name.strip()
    if not raw:
        return None
    filename = raw if raw.lower().endswith(".craft") else f"{raw}.craft"
    direct = directory / filename
    if direct.is_file():
        return direct
    target_stem = Path(filename).stem.lower()
    for cand in sorted(directory.glob("*.craft"), key=lambda p: p.stat().st_mtime, reverse=True):
        if cand.name == "Auto-Saved Ship.craft":
            continue
        if cand.stem.lower() == target_stem:
            return cand
    return None


def resolve_craft_path(ref: str) -> Path | None:
    """Resolve 'VAB/<name>', 'SPH/<name>', 'Subassemblies/<name>', direct paths, or bare stems to a .craft file."""
    if not ref or not ref.strip():
        return None
    raw = ref.strip()

    direct = Path(raw)
    if direct.is_file():
        return direct
    if not raw.lower().endswith(".craft"):
        direct_ext = Path(f"{raw}.craft")
        if direct_ext.is_file():
            return direct_ext

    norm = raw.replace("\\", "/")
    if "/" in norm:
        prefix, rest = norm.split("/", 1)
        prefix_map = {
            "vab": VAB_DIR,
            "sph": SPH_DIR,
            "subassemblies": SUBASSEMBLIES_DIR,
            "subassembly": SUBASSEMBLIES_DIR,
        }
        target_dir = prefix_map.get(prefix.lower())
        if target_dir is not None:
            return _match_craft_in_dir(target_dir, rest)
        rel_root = ROOT / norm
        if rel_root.is_file():
            return rel_root
        if not norm.lower().endswith(".craft"):
            rel_ext = ROOT / f"{norm}.craft"
            if rel_ext.is_file():
                return rel_ext
        return None

    for directory in (VAB_DIR, SPH_DIR, SUBASSEMBLIES_DIR):
        hit = _match_craft_in_dir(directory, norm)
        if hit is not None:
            return hit
    return None


def pick_craft(query: str | None) -> Path:
    if query:
        direct = Path(query)
        if direct.is_file():
            return direct
        if "/" in query.replace("\\", "/"):
            resolved = resolve_craft_path(query)
            if resolved is not None:
                return resolved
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


_PRS_ROLE_DEFAULTS: dict[str, dict[str, float | bool | str]] = {
    "main": {
        "role_id": "Main",
        "ground_only": False,
        "clamp_min_pressure": 0.01,
        "default_min_pressure": 0.04,
        "default_deploy_alt": 1000.0,
        "auto_cut_speed": 0.5,
    },
    "drogue": {
        "role_id": "Drogue",
        "ground_only": False,
        "clamp_min_pressure": 0.005,
        "default_min_pressure": 0.02,
        "default_deploy_alt": 2500.0,
        "auto_cut_speed": 0.5,
    },
    "drag": {
        "role_id": "Drag",
        "ground_only": True,
        "clamp_min_pressure": 0.04,
        "default_min_pressure": 0.04,
        "default_deploy_alt": 50.0,
        "auto_cut_speed": 5.0,
    },
}


def _parse_parachute(
    mod_name: str,
    chute_mblk: str,
    b9_role_subtype: str | None,
    spec: dict,
    base_name: str,
) -> dict:
    """Extract ModuleOOPSParachute or stock ModuleParachute parameters."""
    kv = _parse_kv_top_level(chute_mblk)
    is_oops = mod_name == "ModuleOOPSParachute"
    spec_chute = spec.get("parachute") if isinstance(spec.get("parachute"), dict) else {}

    if is_oops:
        raw_role = kv.get("roleId") or b9_role_subtype or str(spec_chute.get("role_id") or "Main")
        role_key = raw_role.strip().lower()
        roles_map = spec_chute.get("roles") if isinstance(spec_chute.get("roles"), dict) else {}
        role_cfg = roles_map.get(role_key) or _PRS_ROLE_DEFAULTS.get(role_key) or _PRS_ROLE_DEFAULTS["main"]
        role_id = str(role_cfg.get("role_id") or raw_role)
        ground_only = (
            kv["groundOnly"].strip().lower() == "true"
            if "groundOnly" in kv
            else bool(role_cfg.get("ground_only", False))
        )
        clamp_min_p = (
            _safe_float(kv.get("clampMinAirPressure"), float(role_cfg.get("clamp_min_pressure", 0.01)))
            if "clampMinAirPressure" in kv
            else float(role_cfg.get("clamp_min_pressure", 0.01))
        )
        default_min_p = float(role_cfg.get("default_min_pressure", 0.04))
        default_dep_alt = float(role_cfg.get("default_deploy_alt", 1000.0))
        auto_cut_speed = (
            _safe_float(kv.get("autoCutSpeed"), float(role_cfg.get("auto_cut_speed", 0.5)))
            if "autoCutSpeed" in kv
            else float(role_cfg.get("auto_cut_speed", 0.5))
        )
    else:
        role_id = "Drogue" if "drogue" in base_name.lower() else str(spec_chute.get("role_id") or "Main")
        ground_only = False
        default_clamp = float(spec_chute.get("clamp_min_pressure", 0.02 if role_id.lower() == "drogue" else 0.04))
        clamp_min_p = (
            _safe_float(kv.get("clampMinAirPressure"), default_clamp)
            if "clampMinAirPressure" in kv
            else default_clamp
        )
        default_min_p = float(spec_chute.get("min_pressure", 0.04))
        default_dep_alt = float(spec_chute.get("deploy_alt", 1000.0))
        auto_cut_speed = _safe_float(kv.get("autoCutSpeed"), 0.5)

    return {
        "module": mod_name,
        "is_oops": is_oops,
        "role_id": role_id,
        "ground_only": ground_only,
        "clamp_min_pressure": clamp_min_p,
        "min_pressure": _safe_float(kv.get("minAirPressureToOpen"), default_min_p),
        "deploy_alt": _safe_float(kv.get("deployAltitude"), default_dep_alt),
        "auto_cut_speed": auto_cut_speed,
        "safe_deploy": int(_safe_float(kv.get("automateSafeDeploy"), 0.0)),
        "staging_enabled": kv.get("stagingEnabled", "True").lower() == "true",
    }


# Verified .cfg + .mu ground-truth surface-drill reach geometry (Unity LH part-local coords, +Y up).
# KSP ModuleResourceHarvester casts a ray from ImpactTransform along its +Z (forward) axis for ImpactRange m.
_DRILL_REACH_GEOMETRY: dict[str, dict[str, object]] = {
    # RadialDrill.cfg (ImpactRange=5.42) + ReStock/Assets/Resource/restock-drill-radial-2.mu:
    # ImpactTransform=(-1.2000, -0.4000, 0.0), +Z=(0, -1, 0) -> raycast tip y=-5.8200 m (roller pivots -5.627 m).
    "radialdrill": {
        "impact_pos": (-1.2000, -0.4000, 0.0),
        "impact_dir": (0.0, -1.0, 0.0),
        "impact_range": 5.42,
    },
    # MiniDrill.cfg (ImpactRange=1.08) + ReStock/Assets/Resource/restock-drill-radial-1.mu:
    # ImpactTransform=(-0.2769, -0.6872, 0.0), +Z=(0, -1, 0) -> raycast tip y=-1.7672 m.
    "minidrill": {
        "impact_pos": (-0.2769, -0.6872, 0.0),
        "impact_dir": (0.0, -1.0, 0.0),
        "impact_range": 1.08,
    },
}

# Verified .mu deployed landing-leg footpad-bottom coordinates (part-local, rescaleFactor applied).
# OOPS ALR clips start deployed at u=0.0 (revClampPercent=True -> u = 1 - deployPercent/100).
# Stock/ReStock/NearFuture clips finish deployed at u=1.0.
_LANDING_LEG_GEOMETRY: dict[str, dict[str, object]] = {
    "oops-alr-0625": {
        "foot_local": (0.0, -0.4397, 0.0),
        "rev_clamp": True,
        "deploy_curve": (
            (0.0, -0.4397), (0.1, -0.4106), (0.2, -0.3702),
            (0.3, -0.3190), (0.4, -0.2163), (0.5, -0.0337), (0.8, 0.0030), (1.0, 0.0030),
        ),
    },
    "oops-alr-125": {
        "foot_local": (0.0, -0.9918, 0.0),
        "rev_clamp": True,
        "deploy_curve": (
            (0.0, -0.9918), (0.1, -1.1064), (0.2, -1.1909),
            (0.3, -1.2385), (0.4, -1.2124), (0.5, -0.8568), (0.8, -0.0380), (1.0, -0.0380),
        ),
    },
    "oops-alr-1875": {
        "foot_local": (0.0, -1.3258, 0.0),
        "rev_clamp": True,
        "deploy_curve": (
            (0.0, -1.3258), (0.4, -1.3258), (0.5, -1.1954), (0.8, -0.0180), (1.0, -0.0180),
        ),
    },
    "oops-alr-250": {
        "foot_local": (0.0, -3.1732, 0.0),
        "rev_clamp": True,
        "deploy_curve": (
            (0.0, -3.1732), (0.4, -3.1732), (0.5, -2.9053), (0.8, -1.0806), (1.0, -1.0000),
        ),
    },
    "oops-alr-375": {
        "foot_local": (0.0, -3.6219, 0.0),
        "rev_clamp": True,
        "deploy_curve": (
            (0.0, -3.6219), (0.1, -3.4781), (0.2, -3.0149),
            (0.3, -2.2275), (0.4, -1.7250), (1.0, -1.7250),
        ),
    },
    "oops-alr-500": {
        "foot_local": (0.0, -6.0771, 0.0),
        "rev_clamp": True,
        "deploy_curve": (
            (0.0, -6.0771), (0.5, -6.0776), (0.8, -2.4650), (1.0, -2.4650),
        ),
    },
    "minilandingleg": {"foot_local": (-0.5789, -0.9034, 0.0000)},
    "landingleg1": {"foot_local": (0.0000, -1.9594, 0.4080)},
    "landingleg1-2": {"foot_local": (0.1197, -2.2217, 0.2314)},
    "restock-leg-1-rigid": {"foot_local": (-0.5262, -0.9039, 0.0000)},
    "restock-leg-2-rigid": {"foot_local": (0.0000, -1.6840, 0.9525)},
    "restock-leg-3-rigid": {"foot_local": (0.1572, -1.6994, 1.4263)},
    "landingleg-pod-1": {"foot_local": (-0.7186, -0.9024, -0.1020)},
    "nfex-landing-leg-nano-1": {"foot_local": (0.2756, -0.3827, 0.0010)},
}

_DRILL_MIN_SLOPE_MARGIN_M = 0.25


def _quat_rotate_vec(
    q: tuple[float, float, float, float],
    v: tuple[float, float, float],
) -> tuple[float, float, float]:
    """Rotate a 3D vector by a Unity (x, y, z, w) quaternion."""
    qx, qy, qz, qw = q
    n = math.sqrt(qx * qx + qy * qy + qz * qz + qw * qw)
    if n < 1e-12:
        return v
    qx, qy, qz, qw = qx / n, qy / n, qz / n, qw / n
    vx, vy, vz = v
    tx = 2.0 * (qy * vz - qz * vy)
    ty = 2.0 * (qz * vx - qx * vz)
    tz = 2.0 * (qx * vy - qy * vx)
    return (
        vx + qw * tx + (qy * tz - qz * ty),
        vy + qw * ty + (qz * tx - qx * tz),
        vz + qw * tz + (qx * ty - qy * tx),
    )


def _eval_deploy_curve(curve: tuple[tuple[float, float], ...], u: float) -> float:
    """Linearly interpolate a verified (u, min_y) animation profile."""
    if u <= curve[0][0]:
        return curve[0][1]
    if u >= curve[-1][0]:
        return curve[-1][1]
    for i in range(len(curve) - 1):
        u0, y0 = curve[i]
        u1, y1 = curve[i + 1]
        if u0 <= u <= u1:
            span = u1 - u0
            frac = (u - u0) / span if span > 1e-9 else 0.0
            return y0 + frac * (y1 - y0)
    return curve[-1][1]


def _leg_foot_world_y(part: dict, *, force_full_deploy: bool = False) -> float | None:
    """Return deployed footpad-bottom Y in vessel coordinates for a known landing leg."""
    spec = _LANDING_LEG_GEOMETRY.get(part["key"])
    if spec is None:
        return None
    curve = spec.get("deploy_curve")
    if isinstance(curve, tuple):
        if force_full_deploy:
            u = 0.0
        else:
            pct = max(0.0, min(100.0, float(part.get("deploy_percent", 100.0))))
            u = (1.0 - pct / 100.0) if spec.get("rev_clamp") else (pct / 100.0)
        foot_local = (0.0, _eval_deploy_curve(curve, u), 0.0)
    else:
        foot_local = spec["foot_local"]  # type: ignore[assignment]
    rot = part.get("rot", (0.0, 0.0, 0.0, 1.0))
    return float(part["y"]) + _quat_rotate_vec(rot, foot_local)[1]


def _drill_reach_world(part: dict) -> tuple[float, float, float] | None:
    """Return (tip_world_y, down_cos, local_reach_m) for a known surface drill."""
    spec = _DRILL_REACH_GEOMETRY.get(part["key"])
    if spec is None:
        return None
    ip = spec["impact_pos"]  # type: ignore[assignment]
    idir = spec["impact_dir"]  # type: ignore[assignment]
    irange = float(spec["impact_range"])  # type: ignore[arg-type]
    tip_local = (
        ip[0] + idir[0] * irange,
        ip[1] + idir[1] * irange,
        ip[2] + idir[2] * irange,
    )
    rot = part.get("rot", (0.0, 0.0, 0.0, 1.0))
    tip_world = _quat_rotate_vec(rot, tip_local)
    dir_world = _quat_rotate_vec(rot, idir)
    down_cos = -dir_world[1]
    return float(part["y"]) + tip_world[1], down_cos, abs(tip_local[1])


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
        rot_str = next((l.split("=", 1)[1].strip() for l in lines if l.strip().startswith("rot =")), "0,0,0,1")
        rot_bits = [x.strip() for x in rot_str.split(",")]
        if len(rot_bits) == 4:
            rot = (
                _safe_float(rot_bits[0], 0.0),
                _safe_float(rot_bits[1], 0.0),
                _safe_float(rot_bits[2], 0.0),
                _safe_float(rot_bits[3], 1.0),
            )
        else:
            rot = (0.0, 0.0, 0.0, 1.0)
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
        chute_mod_name: str | None = None
        chute_mblk: str | None = None
        b9_role_subtype: str | None = None
        deploy_percent = 100.0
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
            elif mod_name == "ModuleOOPSParachute":
                chute_mod_name = mod_name
                chute_mblk = mblk
            elif mod_name == "ModuleParachute" and chute_mod_name is None:
                chute_mod_name = mod_name
                chute_mblk = mblk
            elif mod_name == "ModuleAnimateGeneric":
                m_dp = re.search(r"^\s*deployPercent\s*=\s*([0-9.eE+-]+)", mblk, re.M)
                if m_dp:
                    deploy_percent = max(0.0, min(100.0, _safe_float(m_dp.group(1), 100.0)))
            elif mod_name == "ModuleB9PartSwitch":
                m_mid = re.search(r"^\s*moduleID\s*=\s*(\S+)", mblk, re.M)
                if m_mid and m_mid.group(1).strip() == "parachuteRole":
                    m_sub = re.search(r"^\s*currentSubtype\s*=\s*(\S+)", mblk, re.M)
                    if m_sub:
                        b9_role_subtype = m_sub.group(1).strip()
            if mod_name:
                for ablk in _extract_subblocks(mblk, "ACTIONS"):
                    bound = _parse_abort_actions(ablk)
                    if bound:
                        abort_actions[mod_name].update(bound)

        resources: dict[str, float] = {}
        for rblk in _extract_subblocks(block, "RESOURCE"):
            rn = re.search(r"^\s*name\s*=\s*(\S+)", rblk, re.M)
            ra = re.search(r"^\s*amount\s*=\s*([0-9.eE+-]+)", rblk, re.M)
            if rn and ra:
                resources[rn.group(1)] = float(ra.group(1))

        spec = catalog.get(key, {})
        parachute = (
            _parse_parachute(chute_mod_name, chute_mblk, b9_role_subtype, spec, base_name)
            if chute_mod_name is not None and chute_mblk is not None
            else None
        )
        parsed.append(
            {
                "uid": uid,
                "craft_id": craft_id,
                "base": base_name,
                "key": key,
                "y": y,
                "rot": rot,
                "deploy_percent": deploy_percent,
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
                "parachute": parachute,
            }
        )
    return parsed


def _compute_dropped_at(parts: list[dict]) -> tuple[dict[str, dict], dict[str, str], dict[str, int]]:
    """Build part-tree maps and determine the stage index at which each part leaves the vessel."""
    by_uid = {p["uid"]: p for p in parts}
    parent_of: dict[str, str] = {}
    for p in parts:
        for ch in p["links"]:
            if ch in by_uid:
                parent_of[ch] = p["uid"]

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
    return by_uid, parent_of, dropped_at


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
    by_uid, parent_of, dropped_at = _compute_dropped_at(parts)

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
        if pp.get("docking_crossfeed") is False or cp.get("docking_crossfeed") is False:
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

    # 4. Accidental activation/toggle of any booster / non-escape engine on Abort.
    #    Dragon-2 style abort engines mounted on the escaping pod itself may bind ActivateAction/OnAction.
    bad_eng_by_act: dict[str, list[dict]] = defaultdict(list)
    for p in other_engines:
        on_escaping_pod = bool(abort_decouplers) and p["uid"] in pod_uids
        disallowed = {"ToggleAction"} if on_escaping_pod else {"ActivateAction", "ToggleAction", "OnAction"}
        bad_acts = sorted(_engine_abort_actions(p) & disallowed)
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


def _audit_parachutes(
    parts: list[dict],
    body_name: str,
    blockers: list[str],
    warnings: list[str],
) -> list[str]:
    """Audit ModuleOOPSParachute and stock ModuleParachute parts; returns formatted report lines."""
    chute_parts = [p for p in parts if p.get("parachute")]
    if not chute_parts:
        return []
    chute_parts.sort(key=lambda p: (-p["y"], p["base"], p["uid"]))

    part_w = max(10, max(len(p["base"]) for p in chute_parts))
    lines = [
        f"  {'Part':<{part_w}s} | Stg | Mod   | Role   | Ground | ClampP | MinP     | DepAlt",
        f"  {'-' * part_w}-+-----+-------+--------+--------+--------+----------+-------",
    ]

    blocker_counts: dict[tuple[str, int, str], int] = defaultdict(int)
    warning_counts: dict[tuple[str, int, str], int] = defaultdict(int)

    for p in chute_parts:
        ch = p["parachute"]
        base = p["base"]
        stg = p["istg"]
        mod_lbl = "PRS" if ch["is_oops"] else "Stock"
        role = ch["role_id"]
        role_l = role.lower()
        ground_only = bool(ch["ground_only"])
        clamp_p = float(ch["clamp_min_pressure"])
        min_p = float(ch["min_pressure"])
        dep_alt = float(ch["deploy_alt"])

        lines.append(
            f"  {base:<{part_w}s} | {stg:3d} | {mod_lbl:<5s} | {role:<6s} | "
            f"{str(ground_only):<6s} | {clamp_p:6.3g} | {min_p:4.3g} atm | {dep_alt:4.0f} m"
        )

        if role_l == "drag" and not ground_only:
            warning_counts[(base, stg, "(Drag) groundOnly is False — runway drag chute may deploy airborne.")] += 1

        if body_name == "Duna" and role_l != "drag":
            if clamp_p >= 0.04:
                blocker_counts[
                    (
                        base,
                        stg,
                        f"({role}) clampMinAirPressure = {clamp_p:.3g} atm (>= 0.04 atm on Duna — "
                        "cannot open in Duna highlands; use PRS Main/Drogue with <= 0.01 atm clamp).",
                    )
                ] += 1
            elif min_p > 0.04:
                blocker_counts[
                    (
                        base,
                        stg,
                        f"({role}) minAirPressureToOpen = {min_p:.3g} atm (> 0.04 atm on Duna; "
                        "datum surface is 0.067 atm — lower opening pressure in VAB PAW).",
                    )
                ] += 1
            elif min_p > 0.02:
                warning_counts[
                    (
                        base,
                        stg,
                        f"({role}) minAirPressureToOpen = {min_p:.3g} atm on Duna — "
                        f"lower toward {clamp_p:.3g} atm in VAB PAW for highland inflation margin.",
                    )
                ] += 1
            if role_l == "main" and dep_alt < 800.0:
                warning_counts[
                    (
                        base,
                        stg,
                        f"({role}) deployAltitude = {dep_alt:.0f} m (< 800 m on Duna — low inflation margin in thin air).",
                    )
                ] += 1
        elif body_name == "Kerbin" and role_l != "drag":
            if dep_alt < 400.0:
                warning_counts[
                    (
                        base,
                        stg,
                        f"({role}) deployAltitude = {dep_alt:.0f} m (< 400 m on Kerbin — low inflation margin).",
                    )
                ] += 1

    for (base, stg, detail), cnt in blocker_counts.items():
        prefix = f"{cnt}x " if cnt > 1 else ""
        blockers.append(f"Parachute {prefix}{base} (Stage {stg}): {detail}")
    for (base, stg, detail), cnt in warning_counts.items():
        prefix = f"{cnt}x " if cnt > 1 else ""
        warnings.append(f"Parachute {prefix}{base} (Stage {stg}): {detail}")

    return lines


def _audit_drill_clearance(
    parts: list[dict],
    blockers: list[str],
    warnings: list[str],
) -> list[str]:
    """Verify deployed surface-drill ground reach against same-stage landing legs using verified .mu geometry."""
    drill_parts = [p for p in parts if p["key"] in _DRILL_REACH_GEOMETRY]
    if not drill_parts:
        return []

    _, _, dropped_at = _compute_dropped_at(parts)
    leg_parts = [p for p in parts if p["key"] in _LANDING_LEG_GEOMETRY]

    # Group identical drill placements for clean summary rows & deduplicated warnings/blockers.
    groups: dict[tuple[str, float, float, float, str, float | None, float | None], int] = defaultdict(int)
    blocker_counts: dict[tuple[str, str], int] = defaultdict(int)
    warning_counts: dict[tuple[str, str], int] = defaultdict(int)

    for dp in sorted(drill_parts, key=lambda x: (-x["y"], x["base"], x["uid"])):
        reach = _drill_reach_world(dp)
        if reach is None:
            continue
        tip_y, down_cos, _ = reach
        d_drop = dropped_at.get(dp["uid"], -1)

        # Match only legs still attached with this drill on the surface (smallest dropped_at >= drill's dropped_at).
        cand_legs = [lp for lp in leg_parts if dropped_at.get(lp["uid"], -1) >= d_drop]
        matched_legs: list[dict] = []
        if cand_legs:
            min_leg_drop = min(dropped_at.get(lp["uid"], -1) for lp in cand_legs)
            matched_legs = [lp for lp in cand_legs if dropped_at.get(lp["uid"], -1) == min_leg_drop]

        ground_y: float | None = None
        ground_full_y: float | None = None
        leg_label = "no legs"
        if matched_legs:
            cfg_hits: list[tuple[float, dict]] = []
            full_hits: list[float] = []
            for lp in matched_legs:
                fy = _leg_foot_world_y(lp, force_full_deploy=False)
                ff = _leg_foot_world_y(lp, force_full_deploy=True)
                if fy is not None:
                    cfg_hits.append((fy, lp))
                if ff is not None:
                    full_hits.append(ff)
            if cfg_hits:
                ground_y, lowest_leg = min(cfg_hits, key=lambda t: t[0])
                pct = float(lowest_leg.get("deploy_percent", 100.0))
                spec_leg = _LANDING_LEG_GEOMETRY.get(lowest_leg["key"], {})
                if isinstance(spec_leg.get("deploy_curve"), tuple) and pct < 99.5:
                    leg_label = f"{lowest_leg['base']} {pct:.0f}%"
                else:
                    leg_label = lowest_leg["base"]
            if full_hits:
                ground_full_y = min(full_hits)

        key_row = (
            dp["base"],
            round(float(dp["y"]), 2),
            round(tip_y, 2),
            round(down_cos, 3),
            leg_label,
            round(ground_y, 2) if ground_y is not None else None,
            round(ground_full_y, 2) if ground_full_y is not None else None,
        )
        groups[key_row] += 1

        if down_cos < 0.5:
            tilt_deg = math.degrees(math.acos(max(-1.0, min(1.0, down_cos))))
            blocker_counts[
                (
                    dp["base"],
                    f"(y={dp['y']:.2f} m) is tilted {tilt_deg:.0f} deg off vertical — "
                    "re-orient drill pointing straight down (-Y) for surface contact.",
                )
            ] += 1
        elif ground_y is not None:
            pen_m = ground_y - tip_y
            if pen_m < 0.0:
                short_m = -pen_m
                blocker_counts[
                    (
                        dp["base"],
                        f"(y={dp['y']:.2f} m, tip y={tip_y:.2f} m) stops {short_m:.2f} m ABOVE "
                        f"deployed {leg_label} ground plane (y={ground_y:.2f} m) — "
                        f"lower drill by >= {short_m + _DRILL_MIN_SLOPE_MARGIN_M:.2f} m in VAB.",
                    )
                ] += 1
            elif pen_m < _DRILL_MIN_SLOPE_MARGIN_M:
                warning_counts[
                    (
                        dp["base"],
                        f"(y={dp['y']:.2f} m, tip y={tip_y:.2f} m) penetrates only +{pen_m:.2f} m past "
                        f"{leg_label} ground plane (y={ground_y:.2f} m; < {_DRILL_MIN_SLOPE_MARGIN_M:.2f} m slope margin) — "
                        "lower slightly for uneven terrain.",
                    )
                ] += 1

    for (base, detail), cnt in blocker_counts.items():
        prefix = f"{cnt}x " if cnt > 1 else ""
        blockers.append(f"Drill {prefix}{base} {detail}")
    for (base, detail), cnt in warning_counts.items():
        prefix = f"{cnt}x " if cnt > 1 else ""
        warnings.append(f"Drill {prefix}{base} {detail}")

    part_labels = [f"{cnt}x {row[0]}" if cnt > 1 else row[0] for row, cnt in groups.items()]
    part_w = max(10, max(len(lbl) for lbl in part_labels))
    ground_labels = [
        f"{row[5]:.2f} m ({row[4]})" if row[5] is not None else "N/A (no legs)"
        for row in groups
    ]
    gnd_w = max(16, max(len(lbl) for lbl in ground_labels))

    lines = [
        f"  {'Part':<{part_w}s} | Mount Y | Tip Y   | {'Ground Y (Legs)':<{gnd_w}s} | Margin   | Status",
        f"  {'-' * part_w}-+---------+---------+{'-' * (gnd_w + 2)}+----------+-------",
    ]
    for (row, cnt), plbl, glbl in zip(groups.items(), part_labels, ground_labels):
        _, mount_y, tip_y, down_cos, _, ground_y, ground_full_y = row
        if down_cos < 0.5:
            margin_str = "   N/A  "
            status_str = "BLOCKER (tilted)"
        elif ground_y is None:
            margin_str = "   N/A  "
            status_str = "INFO (no legs)"
        else:
            pen_m = ground_y - tip_y
            margin_str = f"{pen_m:+6.2f} m"
            if pen_m < 0.0:
                status_str = "BLOCKER (no ground contact)"
            elif pen_m < _DRILL_MIN_SLOPE_MARGIN_M:
                status_str = "WARN (marginal slope reach)"
            else:
                if ground_full_y is not None and abs(ground_full_y - ground_y) >= 0.05:
                    full_pen = ground_full_y - tip_y
                    status_str = f"OK (100% legs: {full_pen:+.2f} m)"
                else:
                    status_str = "OK"
        lines.append(
            f"  {plbl:<{part_w}s} | {mount_y:5.2f} m | {tip_y:5.2f} m | {glbl:<{gnd_w}s} | {margin_str:>8s} | {status_str}"
        )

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


def _part_wet_mass_t(part: dict) -> float:
    return part["dry_mass"] + sum(amt * RESOURCE_DENSITY.get(rn, 0.0) for rn, amt in part["resources"].items())


def _is_rcs_part(part: dict) -> bool:
    if "ModuleRCSFX" in part["modules"] or "ModuleRCS" in part["modules"]:
        return True
    key = part["key"]
    return any(tok in key for tok in ("rcsblock", "linearrcs", "vernier", "rcsjet", "rcsthruster"))


def _check_cryo_eclipse(parts: list[dict], burn_rows: list[dict]) -> str | None:
    """Estimate CryoTanks ZBO EC endurance over a 720 s Kerbin LKO eclipse for orbital/loiter stages."""
    if not parts:
        return None
    _, _, dropped_at = _compute_dropped_at(parts)

    candidate_stages: list[tuple[str, list[dict]]] = []
    if len(burn_rows) >= 2:
        cum_dv = 0.0
        for idx_r, r in enumerate(burn_rows):
            is_last = idx_r == len(burn_rows) - 1
            if cum_dv >= 2400.0 or is_last:
                st = r["stage"]
                present = [p for p in parts if not p["is_clamp"] and dropped_at[p["uid"]] < st]
                if present:
                    candidate_stages.append((f"Stage {st}", present))
            cum_dv += r["dv_vac"]
        final_parts = [p for p in parts if not p["is_clamp"] and dropped_at[p["uid"]] < 0]
        if final_parts:
            candidate_stages.append(("Final stage", final_parts))
    else:
        all_non_clamp = [p for p in parts if not p["is_clamp"]]
        if all_non_clamp:
            lbl = f"Stage {burn_rows[0]['stage']}" if burn_rows else "Vessel"
            candidate_stages.append((lbl, all_non_clamp))

    worst: tuple[float, str, float, float] | None = None
    for lbl, present in candidate_stages:
        lh2 = sum(p["resources"].get("LqdHydrogen", 0.0) for p in present)
        lch4 = sum(p["resources"].get("LqdMethane", 0.0) for p in present)
        if lh2 <= 0.0 and lch4 <= 0.0:
            continue
        has_solar_or_probe = any(
            "solar" in p["uid"].lower()
            or "ModuleDeployableSolarPanel" in p["modules"]
            or "ModuleCommand" in p["modules"]
            or "probe" in p["uid"].lower()
            or p.get("category", "").lower() == "pods"
            for p in present
        )
        if not has_solar_or_probe:
            continue
        cool_ec_s = (lh2 / 1000.0) * _CRYO_LH2_EC_PER_1K + (lch4 / 1000.0) * _CRYO_LCH4_EC_PER_1K
        if cool_ec_s <= 0.0:
            continue
        total_ec = sum(p["resources"].get("ElectricCharge", 0.0) for p in present)
        endurance_s = total_ec / cool_ec_s
        if endurance_s < _CRYO_ECLIPSE_MIN_S:
            if worst is None or endurance_s < worst[0]:
                worst = (endurance_s, lbl, total_ec, cool_ec_s)

    if worst is None:
        return None
    endurance_s, lbl, total_ec, cool_ec_s = worst
    return (
        f"CryoTanks ZBO eclipse risk ({lbl}): {total_ec:.0f} EC / {cool_ec_s:.2f} EC/s "
        f"= {endurance_s:.0f} s (< {_CRYO_ECLIPSE_MIN_S:.0f} s Kerbin LKO eclipse) "
        "— add batteries to prevent LH2/LCH4 boiloff."
    )


@dataclass(frozen=True)
class CraftSnapshot:
    """Structured offline pre-flight analysis snapshot of a saved KSP .craft file."""

    name: str
    path: Path
    body: str
    payload_t: float
    is_sph: bool
    parts: list[dict]
    root_part: dict | None
    part_names: frozenset[str]
    part_counts: dict[str, int]
    rows: list[dict]
    burn_rows: list[dict]
    wet_mass_t: float
    total_dv_vac: float
    blockers: list[str]
    warnings: list[str]
    has_solar: bool
    has_antenna: bool
    has_science_box: bool
    science_box_count: int
    has_heatshield: bool
    has_legs: bool
    has_les: bool
    has_rcs: bool
    crossfeed_ports: list[str]
    les_summary: str | None
    parachute_lines: list[str]
    drill_lines: list[str]
    cryo_eclipse_warning: str | None

    def has_part(self, name: str) -> bool:
        """Return True if a part matching `name` (exact or dot-normalized) exists in this craft."""
        if name in self.part_names:
            return True
        needle = norm_name(name)
        return any(norm_name(pn) == needle for pn in self.part_names)

    def stages_for_part(self, name: str) -> tuple[int, ...]:
        """Return sorted non-negative KSP stage numbers containing parts matching `name`."""
        needle = norm_name(name)
        stages = {
            int(p["istg"])
            for p in self.parts
            if (p["base"] == name or p["key"] == needle) and int(p["istg"]) >= 0
        }
        return tuple(sorted(stages))

    def stage_dv_sum(self, min_stage: int, max_stage: int | None = None) -> float:
        """Return total vacuum delta-v (m/s) across burn stages in `[min_stage, max_stage]`."""
        return sum(
            float(r["dv_vac"])
            for r in self.burn_rows
            if int(r["stage"]) >= min_stage and (max_stage is None or int(r["stage"]) <= max_stage)
        )

    def payload_mass_above_stage(self, s2_stage: int) -> float | None:
        """Estimate payload wet mass (t) sitting above `s2_stage` (with part-tree walk fallback for disabled decouplers)."""
        if not self.parts:
            return None
        by_uid, parent_of, dropped_at = _compute_dropped_at(self.parts)
        s2_present = {
            p["uid"] for p in self.parts if not p["is_clamp"] and dropped_at[p["uid"]] < s2_stage
        }
        if not s2_present:
            return None

        s2_engines = [
            p for p in self.parts if p["uid"] in s2_present and p["engine"] and int(p["istg"]) == s2_stage
        ]
        if not s2_engines:
            s2_engines = [
                p for p in self.parts if p["uid"] in s2_present and p["engine"] and int(p["istg"]) >= s2_stage
            ]
        if not s2_engines:
            return None

        adj: dict[str, set[str]] = defaultdict(set)
        for p in self.parts:
            u = p["uid"]
            if u not in s2_present:
                continue
            for ch in p["links"]:
                if ch in s2_present:
                    adj[u].add(ch)
                    adj[ch].add(u)

        s2_engine_parents = {
            parent_of[e["uid"]] for e in s2_engines if e["uid"] in parent_of
        }

        def _is_stack_sep(part: dict) -> bool:
            if "ModuleAblator" in part["modules"]:
                return False
            if "ModuleDockingNode" in part["modules"]:
                return True
            if "ModuleDecouple" in part["modules"] and not part["is_engine_plate"]:
                return True
            return False

        def _is_payload_engine_plate(part: dict) -> bool:
            if not part["is_engine_plate"]:
                return False
            if part["uid"] in s2_engine_parents:
                return False
            dc = part.get("decoupled_child")
            return bool(dc and dc in s2_present)

        visited: set[str] = set()
        stack: list[str] = [e["uid"] for e in s2_engines]
        while stack:
            u = stack.pop()
            if u in visited:
                continue
            visited.add(u)
            up = by_uid[u]

            # Entering a stack decoupler or docking port marks the S2-side separator without crossing into payload.
            if _is_stack_sep(up):
                continue

            is_fairing = up["is_fairing"] or ("ModuleProceduralFairing" in up["modules"])
            bottom_uid = up["att_nodes"].get("bottom")

            for nb in adj.get(u, ()):
                if nb in visited:
                    continue
                nbp = by_uid[nb]
                # Do not step into a payload-side EnginePlate across its decoupled bottom node.
                if _is_payload_engine_plate(nbp) and nbp.get("decoupled_child") == u:
                    continue
                # From a fairing base, stay inside S2/adjacent fairings; do not cross out the upper side into payload.
                if is_fairing:
                    nb_is_fairing = nbp["is_fairing"] or ("ModuleProceduralFairing" in nbp["modules"])
                    if not nb_is_fairing and nb != bottom_uid and nbp["y"] >= up["y"] - 0.15:
                        continue
                stack.append(nb)

        payload_uids = s2_present - visited
        payload_wet = sum(_part_wet_mass_t(by_uid[u]) for u in payload_uids)
        return round(payload_wet + self.payload_t, 3)


def analyze_craft(
    path: Path,
    *,
    payload_t: float = 0.0,
    body: str = "Kerbin",
    catalog: dict[str, dict] | None = None,
) -> CraftSnapshot:
    """Run full offline pre-flight analysis on a .craft file and return a structured `CraftSnapshot`."""
    body_name, body_g, body_atmo, body_p_atm = _resolve_body(body)
    is_kerbin = body_name == "Kerbin"
    text = path.read_text(encoding="utf-8", errors="replace").replace("\r\n", "\n")
    cat = catalog if catalog is not None else (_load_catalog_optional() or {})
    parts = _parse_craft_parts(text, cat)

    is_sph = (
        path.parent == SPH_DIR
        or path.parent.name.upper() == "SPH"
        or bool(re.search(r"^\s*type\s*=\s*SPH\b", text[:600], re.M))
    )
    is_subassembly = path.parent == SUBASSEMBLIES_DIR

    blockers: list[str] = []
    warnings: list[str] = []

    all_children = {ch for p in parts for ch in p["links"]}
    roots = [p for p in parts if p["uid"] not in all_children]
    root_part = roots[0] if roots else (parts[0] if parts else None)
    if root_part is not None and payload_t <= 0.0 and not is_subassembly:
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

    part_counts: dict[str, int] = defaultdict(int)
    has_rnd = False
    has_rw = False
    has_solar = False
    has_antenna = False
    science_box_count = 0
    has_heatshield = False
    has_legs = False
    has_les = False
    has_rcs = False
    has_tanks = False

    for p in parts:
        base = p["base"]
        part_counts[base] += 1
        low = p["uid"].lower()

        is_prop_tank = any(r in p["resources"] for r in ("LiquidFuel", "LqdMethane", "LqdHydrogen")) and not p["engine"]
        if is_prop_tank or "fueltank" in low or "adapter" in low or "rockomax" in low or "size1p5" in low:
            has_tanks = True

        if "probe-rnd" in low:
            has_rnd = True
        if any(k in low for k in ("sasmodule", "advsasmodule", "probecorehex", "probecoreocto")):
            has_rw = True
        if "solar" in low or "ModuleDeployableSolarPanel" in p["modules"]:
            has_solar = True
        if "antenna" in low or "relay" in low or "dish" in low:
            has_antenna = True
        if "sciencebox" in low:
            science_box_count += 1
        if "heatshield" in low or "ModuleAblator" in p["modules"]:
            has_heatshield = True
        if "landingleg" in low or "restock-leg" in low:
            has_legs = True
        if p["key"] == "launchescapesystem":
            has_les = True
        if _is_rcs_part(p):
            has_rcs = True

    has_science_box = science_box_count > 0

    rows: list[dict] = []
    burn_rows: list[dict] = []
    if cat:
        sim_g = G_MUN if is_kerbin else body_g
        sim_p = 0.0 if is_kerbin else body_p_atm
        rows = _simulate_stages(parts, payload_t=payload_t, body_g=sim_g, body_p_atm=sim_p)
        burn_rows = [r for r in rows if r["engines"]]
        cum_dv = 0.0
        for idx_r, r in enumerate(burn_rows):
            eng_summary = ", ".join(sorted(set(f"{r['engines'].count(e)}x {e}" for e in r["engines"])))
            trq = r.get("torque", 0.0)
            twr_col_val = r["twr_mun"] if is_kerbin else r["twr_body"]
            if is_kerbin:
                if not is_sph:
                    if idx_r == 0 and r["twr_sl"] < 1.15:
                        blockers.append(
                            f"Stage {r['stage']} pad TWR SL is {r['twr_sl']:.2f} (< 1.15 — insufficient liftoff thrust)."
                        )
                    elif idx_r == 0 and r["twr_sl"] < 1.25:
                        warnings.append(
                            f"Stage {r['stage']} pad TWR SL is {r['twr_sl']:.2f} (< 1.25 — sluggish liftoff)."
                        )
                    if idx_r == 0 and r["twr_sl"] > 2.50:
                        warnings.append(
                            f"Stage {r['stage']} pad TWR SL is {r['twr_sl']:.2f} (> 2.50 — high Max-Q)."
                        )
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

    total_dv_vac = sum(float(r["dv_vac"]) for r in burn_rows)
    wet_mass_t = (
        float(rows[0]["m_wet"])
        if rows
        else sum(_part_wet_mass_t(p) for p in parts if not p["is_clamp"]) + payload_t
    )

    parachute_lines = _audit_parachutes(parts, body_name, blockers, warnings)
    drill_lines = _audit_drill_clearance(parts, blockers, warnings)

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
    crossfeed_ports = [
        f"{p['base']} (y={p['y']:.2f}m)" for p in sorted(cf_ports, key=lambda x: -x["y"])
    ]
    if has_tanks and crossfeed_ports:
        port_list = ", ".join(crossfeed_ports)
        warnings.append(
            f"Docking port crossfeed ENABLED on fueled craft: {port_list} — "
            "disable crossfeed in VAB PAW to prevent cross-draining propellant across docked stages."
        )

    cryo_eclipse_warning = _check_cryo_eclipse(parts, burn_rows)
    if cryo_eclipse_warning:
        warnings.append(cryo_eclipse_warning)

    les_summary = _check_les_abort(parts, burn_rows, blockers, warnings) if (is_kerbin and not is_sph) else None

    return CraftSnapshot(
        name=path.stem,
        path=path,
        body=body_name,
        payload_t=payload_t,
        is_sph=is_sph,
        parts=parts,
        root_part=root_part,
        part_names=frozenset(part_counts.keys()),
        part_counts=dict(part_counts),
        rows=rows,
        burn_rows=burn_rows,
        wet_mass_t=wet_mass_t,
        total_dv_vac=total_dv_vac,
        blockers=blockers,
        warnings=warnings,
        has_solar=has_solar,
        has_antenna=has_antenna,
        has_science_box=has_science_box,
        science_box_count=science_box_count,
        has_heatshield=has_heatshield,
        has_legs=has_legs,
        has_les=has_les,
        has_rcs=has_rcs,
        crossfeed_ports=crossfeed_ports,
        les_summary=les_summary,
        parachute_lines=parachute_lines,
        drill_lines=drill_lines,
        cryo_eclipse_warning=cryo_eclipse_warning,
    )


def inspect_craft(path: Path, payload_t: float = 0.0, body: str = "Kerbin") -> int:
    catalog = load_part_catalog()
    snap = analyze_craft(path, payload_t=payload_t, body=body, catalog=catalog)
    body_name, body_g, _, _ = _resolve_body(snap.body)
    is_kerbin = body_name == "Kerbin"

    pay_note = f", +{payload_t:.1f}t dummy payload" if payload_t > 0 else ""
    body_note = "" if is_kerbin else f", body={body_name} (g={body_g:.2f} m/s^2)"
    print(f"=== CRAFT PRE-FLIGHT: {snap.name} ({len(snap.parts)} parts{pay_note}{body_note}) ===")
    if snap.root_part is not None:
        print(f"  ROOT : {snap.root_part['uid']} (y={snap.root_part['y']:.2f} m)")

    stages: dict[int, list[tuple[float, str, str]]] = {}
    tanks: list[tuple[float, str, str]] = []
    payload_parts: list[tuple[float, str]] = []
    for p in snap.parts:
        uid = p["uid"]
        low = uid.lower()
        y = p["y"]

        is_prop_tank = any(r in p["resources"] for r in ("LiquidFuel", "LqdMethane", "LqdHydrogen")) and not p["engine"]
        if is_prop_tank or "fueltank" in low or "adapter" in low or "rockomax" in low or "size1p5" in low:
            tanks.append((y, p["base"], f"{_fuel_label(p['resources']):7s} prio={p['fprio'] or '0'}"))
        if any(k in low for k in ("antenna", "relay", "dish", "solar", "battery", "scansat", "science")):
            payload_parts.append((y, p["base"]))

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
        if any(k in low for k in interesting) or p["engine"] or p["is_decoupler"] or p.get("parachute"):
            bits = []
            if p["thrust_str"]:
                bits.append(f"thrust={p['thrust_str']}%")
            if p["fsm"]:
                bits.append(f"fairing_xs={p['fsm']}")
            if not p["fairing_staging_enabled"]:
                bits.append("staging=off")
            if p.get("parachute"):
                ch = p["parachute"]
                bits.append(f"role={ch['role_id']}")
                if not ch.get("staging_enabled", True):
                    bits.append("staging=off")
            stages.setdefault(p["istg"], []).append((y, uid, " ".join(bits)))

    print("\nStaging (bottom -> top):")
    for st in sorted(stages.keys(), reverse=True):
        if st < 0:
            continue
        print(f"  Stage {st}:")
        for y, uid, extra in sorted(stages[st], reverse=True):
            print(f"    y={y:6.2f}  {uid:38s} {extra}")

    if snap.burn_rows:
        body_col_lbl = "TWR Mun" if is_kerbin else f"TWR {body_name}"
        body_col_w = max(7, len(body_col_lbl))
        print("\nStage Performance (ModuleManager part specs):")
        print(f"  Stg | Wet (t) | Dry (t) | TWR SL | TWR Vac | {body_col_lbl:>{body_col_w}s} | dV SL  | dV Vac | Burn | RW (kNm) | Engines")
        print(f"  ----+---------+---------+--------+---------+{'-' * (body_col_w + 2)}+--------+--------+------+----------+--------")
        for r in snap.burn_rows:
            eng_summary = ", ".join(sorted(set(f"{r['engines'].count(e)}x {e}" for e in r["engines"])))
            trq = r.get("torque", 0.0)
            twr_col_val = r["twr_mun"] if is_kerbin else r["twr_body"]
            print(
                f"  {r['stage']:3d} | {r['m_wet']:7.2f} | {r['m_dry']:7.2f} | "
                f"{r['twr_sl']:6.2f} | {r['twr_vac']:7.2f} | {twr_col_val:{body_col_w}.2f} | "
                f"{r['dv_sl']:6.0f} | {r['dv_vac']:6.0f} | {r['burn_s']:4.0f}s | {trq:8.1f} | {eng_summary}"
            )
        print(f"  TOTAL VAC dV: {snap.total_dv_vac:.0f} m/s")

    if tanks:
        print("\nFuel Tanks (top -> bottom):")
        for y, name, extra in sorted(tanks, reverse=True):
            print(f"    y={y:6.2f}  {name:32s} {extra}")

    if payload_parts:
        print("\nPayload / Power / Comms:")
        for y, name in sorted(payload_parts, reverse=True):
            print(f"    y={y:6.2f}  {name}")

    if snap.parachute_lines:
        print("\nParachute Audit:")
        for line in snap.parachute_lines:
            print(line)

    if snap.drill_lines:
        print("\nDrill Ground-Clearance Audit:")
        for line in snap.drill_lines:
            print(line)

    print(
        f"\nSubsystems: Solar={'YES' if snap.has_solar else 'NO'} | Antenna={'YES' if snap.has_antenna else 'NO'} | "
        f"ReturnUnit={'YES' if snap.has_science_box else 'NO'} | HeatShield={'YES' if snap.has_heatshield else 'NO'}"
    )
    if snap.les_summary:
        print(f"Abort Group (LES): {snap.les_summary}")
    if snap.blockers:
        print("\nCRITICAL BLOCKERS (DO NOT LAUNCH):")
        for b in snap.blockers:
            print(f"  X {b}")
    if snap.warnings:
        print("\nWARNINGS:")
        for w in snap.warnings:
            print(f"  ! {w}")
    if not snap.blockers and not snap.warnings:
        print("\nNo obvious pre-flight hazards detected.")
    return 1 if snap.blockers else 0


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
