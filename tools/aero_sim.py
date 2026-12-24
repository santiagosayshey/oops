#!/usr/bin/env python3
"""KSP Aerodynamics & Atmospheric Flight Simulator for OOPS Craft Studio V3.

Pure-stdlib reference solver grounded in stock KSP Physics.cfg curves,
PartDatabase.cfg DRAG_CUBE areas/Cd, and ModuleManager.ConfigCache engine &
lifting-surface specs. Designed for exact 1-to-1 mirroring in the Svelte 5
Wind Tunnel frontend.
"""

from __future__ import annotations

import math
import re
from typing import Any

from tools.mu_parser import PartConfigIndex, quat_rotate_vec

R_GAS = 8.314462618  # J / (mol * K)
KERBIN_RHO0 = 1.225  # kg / m^3 reference density for KSP atmCurve

# ---------------------------------------------------------------------------
# Planet Atmosphere Tables (stock KSP 1.12.5 + OPM Tekto)
# Each altitude_table entry is [alt_m, pressure_kpa, temp_k].
# ---------------------------------------------------------------------------

PLANET_BODIES: dict[str, dict[str, Any]] = {
    "kerbin": {
        "id": "kerbin",
        "name": "Kerbin",
        "tagline": "Homeworld — 1.00 atm O2, 70 km atmo",
        "color": "#38bdf8",
        "gravity_ms2": 9.80665,
        "p0_kpa": 101.325,
        "rho0": 1.225,
        "temp0_k": 287.0,
        "atmo_top_m": 70000.0,
        "oxygen": True,
        "gamma": 1.4,
        "molar_mass": 0.0289644,
        "altitude_table": [
            [0.0, 101.325, 287.0],
            [2500.0, 67.970, 270.6],
            [5000.0, 44.579, 253.7],
            [7500.0, 28.431, 236.4],
            [10000.0, 17.571, 219.5],
            [15000.0, 6.453, 216.6],
            [20000.0, 2.369, 216.6],
            [25000.0, 0.869, 222.5],
            [30000.0, 0.327, 231.0],
            [40000.0, 0.0528, 258.0],
            [50000.0, 0.0085, 248.0],
            [70000.0, 0.0, 187.0],
        ],
    },
    "laythe": {
        "id": "laythe",
        "name": "Laythe",
        "tagline": "Joolian Ocean Moon — 0.60 atm O2, 50 km atmo",
        "color": "#06b6d4",
        "gravity_ms2": 7.84532,
        "p0_kpa": 60.795,
        "rho0": 0.78,
        "temp0_k": 273.0,
        "atmo_top_m": 50000.0,
        "oxygen": True,
        "gamma": 1.4,
        "molar_mass": 0.0289644,
        "altitude_table": [
            [0.0, 60.795, 273.0],
            [2500.0, 41.32, 260.0],
            [5000.0, 27.58, 247.0],
            [7500.0, 18.02, 234.0],
            [10000.0, 11.42, 222.0],
            [15000.0, 4.30, 214.0],
            [20000.0, 1.55, 214.0],
            [25000.0, 0.55, 218.0],
            [30000.0, 0.19, 226.0],
            [40000.0, 0.017, 232.0],
            [50000.0, 0.0, 195.0],
        ],
    },
    "duna": {
        "id": "duna",
        "name": "Duna",
        "tagline": "Thin CO2 Desert — 0.067 atm, NO O2, 50 km atmo",
        "color": "#f97316",
        "gravity_ms2": 2.942,
        "p0_kpa": 6.755,
        "rho0": 0.145,
        "temp0_k": 250.0,
        "atmo_top_m": 50000.0,
        "oxygen": False,
        "gamma": 1.3,
        "molar_mass": 0.04401,
        "altitude_table": [
            [0.0, 6.755, 250.0],
            [2500.0, 4.68, 238.0],
            [5000.0, 3.16, 225.0],
            [7500.0, 2.09, 212.0],
            [10000.0, 1.34, 200.0],
            [15000.0, 0.52, 184.0],
            [20000.0, 0.19, 173.0],
            [30000.0, 0.024, 158.0],
            [40000.0, 0.0025, 146.0],
            [50000.0, 0.0, 130.0],
        ],
    },
    "eve": {
        "id": "eve",
        "name": "Eve",
        "tagline": "Crushing Purple Soup — 5.0 atm, NO O2, 90 km atmo",
        "color": "#a855f7",
        "gravity_ms2": 16.6713,
        "p0_kpa": 506.625,
        "rho0": 6.42,
        "temp0_k": 408.0,
        "atmo_top_m": 90000.0,
        "oxygen": False,
        "gamma": 1.2,
        "molar_mass": 0.043,
        "altitude_table": [
            [0.0, 506.625, 408.0],
            [5000.0, 260.0, 375.0],
            [10000.0, 128.0, 342.0],
            [15000.0, 59.5, 310.0],
            [20000.0, 26.2, 279.0],
            [30000.0, 4.55, 235.0],
            [40000.0, 0.72, 215.0],
            [50000.0, 0.115, 210.0],
            [60000.0, 0.019, 205.0],
            [75000.0, 0.0012, 195.0],
            [90000.0, 0.0, 180.0],
        ],
    },
    "tekto": {
        "id": "tekto",
        "name": "Tekto",
        "tagline": "OPM Titan Analog — 1.23 atm, 0.25 g, NO O2, 95 km atmo",
        "color": "#10b981",
        "gravity_ms2": 2.4546,
        "p0_kpa": 124.63,
        "rho0": 4.633,
        "temp0_k": 93.7,
        "atmo_top_m": 95000.0,
        "oxygen": False,
        "gamma": 1.48,
        "molar_mass": 0.0289644,
        "altitude_table": [
            [0.0, 124.63, 93.7],
            [1000.0, 111.096, 90.89],
            [3000.0, 87.6643, 86.02],
            [6000.0, 60.5584, 80.37],
            [9000.0, 41.3176, 76.4],
            [12000.0, 28.007, 73.78],
            [15000.0, 18.9613, 72.15],
            [20000.0, 9.97089, 70.71],
            [25000.0, 5.3211, 69.47],
            [26250.0, 4.55532, 69.0],
            [30000.0, 2.86917, 67.74],
            [35000.0, 1.56612, 67.0],
            [40000.0, 0.872768, 67.32],
            [45750.0, 0.458947, 69.0],
            [50000.0, 0.297566, 71.75],
            [60000.0, 0.120956, 81.87],
            [67750.0, 0.0669457, 87.0],
            [70000.0, 0.057097, 87.49],
            [80000.0, 0.0290375, 89.12],
            [87500.0, 0.0181146, 89.78],
            [95000.0, 0.0, 90.0],
        ],
    },
}

# ---------------------------------------------------------------------------
# Stock KSP Physics.cfg Aerodynamic Curves (piecewise linear reference knots)
# ---------------------------------------------------------------------------

KSP_AERO_CURVES: dict[str, list[list[float]]] = {
    # sin(AoA) -> Cl (Physics.cfg LIFTING_SURFACE_CURVES/Default/lift)
    "lift": [
        [0.0, 0.0],
        [0.08716, 0.171],
        [0.17365, 0.343],
        [0.25882, 0.51148],
        [0.34202, 0.672],
        [0.42262, 0.818],
        [0.5, 0.90266],
        [0.57358, 0.815],
        [0.70711, 0.59266],
        [1.0, 0.0],
    ],
    # Mach -> lift multiplier (Physics.cfg LIFTING_SURFACE_CURVES/Default/liftMach)
    "lift_mach": [
        [0.0, 1.0],
        [0.15, 0.81],
        [0.3, 0.5],
        [0.5, 0.34],
        [0.75, 0.195],
        [1.0, 0.125],
        [2.0, 0.103],
        [3.5, 0.078],
        [5.0, 0.0625],
        [25.0, 0.05],
    ],
    # Mach -> body-lift multiplier (Physics.cfg LIFTING_SURFACE_CURVES/BodyLift/liftMach)
    "body_lift_mach": [
        [0.0, 0.167],
        [0.8, 0.167],
        [1.0, 0.125],
        [2.0, 0.103],
        [5.0, 0.0625],
        [25.0, 0.05],
    ],
    # sin(AoA) -> wing Cd (Physics.cfg LIFTING_SURFACE_CURVES/Default/drag)
    "wing_drag": [
        [0.0, 0.01],
        [0.17365, 0.023],
        [0.34202, 0.06],
        [0.5, 0.24],
        [0.70711, 1.7],
        [1.0, 2.4],
    ],
    # Mach -> wing drag multiplier (Physics.cfg LIFTING_SURFACE_CURVES/Default/dragMach)
    "wing_drag_mach": [
        [0.0, 0.35],
        [0.15, 0.125],
        [0.7, 0.195],
        [0.9, 0.275],
        [1.1, 0.75],
        [1.4, 0.4],
        [1.6, 0.35],
        [2.0, 0.3],
        [5.0, 0.22],
        [25.0, 0.3],
    ],
    # Mach -> overall body drag multiplier (Physics.cfg DRAG_MULTIPLIER)
    "drag_mult": [
        [0.0, 0.5],
        [0.85, 0.5],
        [0.98, 0.95],
        [1.1, 1.3],
        [1.4, 0.98],
        [2.0, 0.7],
        [5.0, 0.6],
        [10.0, 0.85],
        [25.0, 0.95],
    ],
    # Mach -> nose/tip face multiplier (Physics.cfg DRAG_TIP)
    "drag_tip": [
        [0.0, 1.0],
        [0.85, 1.19],
        [1.1, 2.83],
        [2.5, 3.45],
        [5.0, 4.0],
    ],
    # Mach -> parallel skin-friction multiplier (Physics.cfg DRAG_SURFACE)
    "drag_surface": [
        [0.0, 0.02],
        [0.85, 0.02],
        [0.9, 0.01524],
        [1.1, 0.0025],
        [2.0, 0.00208],
        [5.0, 0.00333],
        [25.0, 0.00143],
    ],
    # Mach -> tail/base face multiplier (Physics.cfg DRAG_TAIL)
    "drag_tail": [
        [0.0, 1.0],
        [0.85, 1.0],
        [1.1, 0.25],
        [1.4, 0.22],
        [5.0, 0.15],
        [25.0, 0.14],
    ],
    # Raw DRAG_CUBE Cd -> effective Cd (Physics.cfg DRAG_CD)
    "drag_cd": [
        [0.0, 0.001],
        [0.05, 0.0025],
        [0.4, 0.15],
        [0.7, 0.35],
        [0.75, 0.45],
        [0.8, 0.66],
        [0.85, 0.8],
        [0.9, 0.89],
        [1.0, 1.0],
    ],
    # Mach -> exponent applied to effective Cd (Physics.cfg DRAG_CD_POWER)
    "drag_cd_power": [
        [0.0, 1.0],
        [0.85, 1.25],
        [1.1, 2.5],
        [2.5, 2.75],
        [5.0, 3.0],
    ],
}

# Stock KSP aero scale constants (calibrated against Physics.cfg & Kerbin SL/10km flight data)
LIFT_SCALE_KN_PER_KPA = 15.0        # KSP lifting surface force scale (kN per kPa * liftCoeff * Cl * liftMach)
WING_DRAG_SCALE_KN_PER_KPA = 6.25   # Preserves exact Physics.cfg ratio liftDragMultiplier/liftMultiplier = 0.015/0.036
BODY_DRAG_SCALE = 0.8               # Physics.cfg dragMultiplier (8) * dragCubeMultiplier (0.1) = 0.8

_AUTH_RE = re.compile(r"authority\s+limiter[^0-9]*(\d+(?:\.\d+)?)\s*%", re.I)
_GIMBAL_RE = re.compile(r"gimbal\s+limit[^0-9]*(\d+(?:\.\d+)?)\s*%", re.I)


# ---------------------------------------------------------------------------
# Vector & Curve Helpers
# ---------------------------------------------------------------------------


def _dot(a: tuple[float, float, float] | list[float], b: tuple[float, float, float] | list[float]) -> float:
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def _cross(a: tuple[float, float, float] | list[float], b: tuple[float, float, float] | list[float]) -> tuple[float, float, float]:
    return (
        a[1] * b[2] - a[2] * b[1],
        a[2] * b[0] - a[0] * b[2],
        a[0] * b[1] - a[1] * b[0],
    )


def _norm(v: tuple[float, float, float]) -> tuple[float, float, float]:
    ln = math.sqrt(v[0] * v[0] + v[1] * v[1] + v[2] * v[2])
    if ln < 1e-12:
        return (0.0, 0.0, 0.0)
    inv = 1.0 / ln
    return (v[0] * inv, v[1] * inv, v[2] * inv)


def _r3(v: tuple[float, float, float] | list[float], ndigits: int = 5) -> list[float]:
    return [round(float(v[0]), ndigits) + 0.0, round(float(v[1]), ndigits) + 0.0, round(float(v[2]), ndigits) + 0.0]


def eval_curve(pts: list[list[float]], x: float) -> float:
    """Evaluate a sorted piecewise-linear [[x, y], ...] curve with endpoint clamping."""
    if not pts:
        return 1.0
    if x <= pts[0][0]:
        return float(pts[0][1])
    if x >= pts[-1][0]:
        return float(pts[-1][1])
    lo = 0
    hi = len(pts) - 1
    while lo + 1 < hi:
        mid = (lo + hi) // 2
        if pts[mid][0] <= x:
            lo = mid
        else:
            hi = mid
    x0, y0 = pts[lo][0], pts[lo][1]
    x1, y1 = pts[hi][0], pts[hi][1]
    dx = x1 - x0
    if dx <= 1e-12:
        return float(y0)
    t = (x - x0) / dx
    return float(y0 + t * (y1 - y0))


def sample_atmosphere(body_id: str, alt_m: float) -> dict[str, Any]:
    """Sample pressure, density, temperature, and speed of sound for a body at altitude alt_m."""
    key = (body_id or "kerbin").strip().lower()
    body = PLANET_BODIES.get(key) or PLANET_BODIES["kerbin"]
    alt = max(0.0, float(alt_m))
    top = float(body["atmo_top_m"])
    table: list[list[float]] = body["altitude_table"]
    g = float(body["gravity_ms2"])
    gamma = float(body["gamma"])
    molar = float(body["molar_mass"])
    oxygen = bool(body["oxygen"])

    if alt >= top:
        temp_k = float(table[-1][2])
        a_ms = math.sqrt(gamma * R_GAS * temp_k / molar)
        return {
            "body": body["id"],
            "alt_m": alt,
            "pressure_kpa": 0.0,
            "pressure_atm": 0.0,
            "density_kgm3": 0.0,
            "temp_k": temp_k,
            "sound_speed_ms": a_ms,
            "gravity_ms2": g,
            "oxygen": oxygen,
            "in_atmosphere": False,
        }

    # Locate altitude bracket
    idx = 0
    for i in range(len(table) - 1):
        if table[i][0] <= alt <= table[i + 1][0]:
            idx = i
            break

    a0, p0, t0 = table[idx]
    a1, p1, t1 = table[idx + 1]
    frac = (alt - a0) / max(1e-9, a1 - a0)
    temp_k = t0 + frac * (t1 - t0)
    if p0 > 0.0 and p1 > 0.0:
        # Barometric log-linear pressure interpolation between positive altitude knots
        p_kpa = math.exp(math.log(p0) + frac * (math.log(p1) - math.log(p0)))
    else:
        p_kpa = max(0.0, p0 + frac * (p1 - p0))

    rho = (p_kpa * 1000.0 * molar) / (R_GAS * max(1.0, temp_k))
    a_ms = math.sqrt(gamma * R_GAS * max(1.0, temp_k) / molar)

    return {
        "body": body["id"],
        "alt_m": alt,
        "pressure_kpa": p_kpa,
        "pressure_atm": p_kpa / 101.325,
        "density_kgm3": rho,
        "temp_k": temp_k,
        "sound_speed_ms": a_ms,
        "gravity_ms2": g,
        "oxygen": oxygen,
        "in_atmosphere": p_kpa > 1e-6,
    }


def get_bodies_payload() -> dict[str, Any]:
    """Return payload for GET /api/aero/bodies (planets + Physics.cfg curves + constants)."""
    return {
        "bodies": PLANET_BODIES,
        "curves": KSP_AERO_CURVES,
        "constants": {
            "r_gas": R_GAS,
            "kerbin_rho0": KERBIN_RHO0,
            "lift_scale_kn_per_kpa": LIFT_SCALE_KN_PER_KPA,
            "wing_drag_scale_kn_per_kpa": WING_DRAG_SCALE_KN_PER_KPA,
            "body_drag_scale": BODY_DRAG_SCALE,
        },
    }


# ---------------------------------------------------------------------------
# Aero Model Builder (Drafts & Saved .craft -> compact frontend JSON)
# ---------------------------------------------------------------------------


def _parse_tweak_pct(tweaks: list[str] | None, pattern: re.Pattern[str], default: float = 100.0) -> float:
    if not tweaks:
        return default
    for line in tweaks:
        m = pattern.search(str(line))
        if m:
            try:
                return max(0.0, min(150.0, float(m.group(1))))
            except ValueError:
                pass
    return default


def _fallback_drag_cube(spec: dict[str, Any] | None) -> dict[str, float]:
    sz = (spec or {}).get("drag_cube_size")
    if sz and len(sz) >= 3:
        sx, sy, sz_d = max(0.1, float(sz[0])), max(0.1, float(sz[1])), max(0.1, float(sz[2]))
    else:
        sx, sy, sz_d = 0.625, 0.8, 0.625
    ax = sy * sz_d * 0.78
    ay = sx * sz_d * 0.78
    az = sx * sy * 0.78
    return {
        "ax": round(ax, 4),
        "cdx": 0.75,
        "ay": round(ay, 4),
        "cdy": 0.75,
        "az": round(az, 4),
        "cdz": 0.75,
        "cdy_pos": 0.75,
        "cdy_neg": 0.75,
    }


def _stack_node_world_positions(
    part: dict[str, Any],
    spec: dict[str, Any] | None,
) -> dict[str, tuple[float, float, float]]:
    """Return world RH positions of node_stack_top* / node_stack_bottom* for stack occlusion checks."""
    out: dict[str, tuple[float, float, float]] = {}
    if not spec:
        return out
    nodes = spec.get("nodes") or {}
    is_bay = bool((spec.get("module_hints") or {}).get("is_cargo_bay"))
    pos = part["pos"]
    rot_raw = part.get("rot", [0.0, 0.0, 0.0, 1.0])
    rot = (float(rot_raw[0]), float(rot_raw[1]), float(rot_raw[2]), float(rot_raw[3]))
    scl_raw = part.get("scale", [1.0, 1.0, 1.0])
    scl = (float(scl_raw[0]), float(scl_raw[1]), float(scl_raw[2]))
    for nkey, nd in nodes.items():
        if not nd:
            continue
        lk = nkey.lower()
        if is_bay and lk in ("node_stack_top2", "node_stack_bottom2"):
            continue
        if not (lk.startswith("node_stack_top") or lk.startswith("node_stack_bottom")):
            continue
        np_lh = nd["pos"]
        local_rh = (float(np_lh[0]) * scl[0], float(np_lh[1]) * scl[1], -float(np_lh[2]) * scl[2])
        d_w = quat_rotate_vec(rot, local_rh)
        out[nkey] = (pos[0] + d_w[0], pos[1] + d_w[1], pos[2] + d_w[2])
    return out


def _is_launch_clamp(part: dict[str, Any]) -> bool:
    pn = str(part.get("part_name", "")).lower()
    tl = str(part.get("title", "")).lower()
    return "launchclamp" in pn or "launch clamp" in tl or "stability enhancer" in tl


def _is_les_engine(part: dict[str, Any]) -> bool:
    pn = str(part.get("part_name", "")).lower()
    tl = str(part.get("title", "")).lower()
    return "launchescape" in pn or "launch escape" in tl


def _is_blunt_reentry_part(part: dict[str, Any], spec: dict[str, Any] | None) -> bool:
    """Return True for blunt-body heat shields & reentry capsules whose ModuleLiftingSurface is not a wing."""
    pn = str(part.get("part_name", "")).lower()
    cat = str((spec or {}).get("category", "")).lower()
    res = (spec or {}).get("resources") or {}
    hints = (spec or {}).get("module_hints") or {}
    aero = (spec or {}).get("aero") or {}
    if "heatshield" in pn or cat == "thermal" or ("Ablator" in res and not hints.get("has_command")):
        return True
    if hints.get("has_command") and not aero.get("use_internal_drag", True):
        if not any(k in pn for k in ("cockpit", "mk2", "mk3", "mk4")):
            return True
    return False


def _has_real_wings(aero_model: dict[str, Any]) -> bool:
    """Return True when the craft has meaningful aerodynamic lifting surfaces for static-margin stability."""
    wing_lc = 0.0
    total_lc = 0.0
    for s in aero_model.get("surfaces", []):
        if s.get("type") == "airbrake":
            continue
        lc = float(s.get("lift_coeff", 0.0))
        if lc <= 1e-6:
            continue
        total_lc += lc
        if s.get("use_internal_drag", True):
            wing_lc += lc
    if str(aero_model.get("mode", "sph")).lower() == "vab":
        return wing_lc >= 0.05
    return total_lc >= 0.05


def build_aero_model(
    parts_3d: list[dict[str, Any]],
    index: PartConfigIndex,
    mode: str,
) -> dict[str, Any]:
    """Build a compact, self-contained aerodynamic & propulsion model for a 3D craft."""
    is_sph = str(mode or "sph").lower() == "sph"
    fwd: tuple[float, float, float] = (0.0, 0.0, -1.0) if is_sph else (0.0, 1.0, 0.0)
    up: tuple[float, float, float] = (0.0, 1.0, 0.0) if is_sph else (0.0, 0.0, 1.0)
    right: tuple[float, float, float] = (1.0, 0.0, 0.0)

    resolved: list[tuple[dict[str, Any], dict[str, Any] | None, dict[str, float], dict[str, tuple[float, float, float]]]] = []
    for p in parts_3d:
        if _is_launch_clamp(p):
            continue
        spec = index.resolve(p.get("part_name", ""))
        dc = (spec or {}).get("drag_cube") or _fallback_drag_cube(spec)
        snodes = _stack_node_world_positions(p, spec)
        resolved.append((p, spec, dc, snodes))

    # On multi-stage VAB .craft files, restrict active engines to the bottom pad burn stage
    # (excluding LaunchEscapeSystem and upper-stage shrouded engines; SPH & single-stage keep all).
    vab_pad_stage: int | None = None
    if not is_sph:
        vab_eng_stages: set[int] = set()
        for p, spec, _dc, _sn in resolved:
            if _is_les_engine(p) or p.get("show_shroud"):
                continue
            eng = (spec or {}).get("engine")
            if not (eng and eng.get("modes")):
                continue
            stg = p.get("stage")
            if isinstance(stg, int) and stg >= 0:
                vab_eng_stages.add(stg)
        if len(vab_eng_stages) > 1:
            vab_pad_stage = max(vab_eng_stages)

    # Build flat list of external stack nodes (idx, nkey, pos, cross_section_ay) for occlusion detection
    all_nodes: list[tuple[int, str, tuple[float, float, float], float]] = []
    for idx, (p, _spec, dc, snodes) in enumerate(resolved):
        if p.get("is_internal"):
            continue
        ay = float(dc.get("ay", 0.0))
        for nk, npos in snodes.items():
            all_nodes.append((idx, nk, npos, ay))

    mass_points: list[list[float]] = []
    surfaces: list[dict[str, Any]] = []
    drag_bodies: list[list[float]] = []
    engines: list[dict[str, Any]] = []
    rw_total = [0.0, 0.0, 0.0]

    for idx, (p, spec, dc, snodes) in enumerate(resolved):
        pos = p["pos"]
        rot_raw = p.get("rot", [0.0, 0.0, 0.0, 1.0])
        rot = (float(rot_raw[0]), float(rot_raw[1]), float(rot_raw[2]), float(rot_raw[3]))
        scl_raw = p.get("scale", [1.0, 1.0, 1.0])
        scl = (float(scl_raw[0]), float(scl_raw[1]), float(scl_raw[2]))
        is_internal = bool(p.get("is_internal", False))

        # 1. Mass point (with real CoMOffset)
        com_off = (spec or {}).get("com_offset_rh") or (0.0, 0.0, 0.0)
        if com_off[0] or com_off[1] or com_off[2]:
            cd = quat_rotate_vec(rot, (com_off[0] * scl[0], com_off[1] * scl[1], com_off[2] * scl[2]))
            com_pos = (pos[0] + cd[0], pos[1] + cd[1], pos[2] + cd[2])
        else:
            com_pos = (float(pos[0]), float(pos[1]), float(pos[2]))

        m_wet = max(0.0, float(p.get("mass_wet", 0.0)))
        m_dry = max(0.0, float(p.get("mass_dry", m_wet)))
        m_fuel = max(0.0, m_wet - m_dry)
        dsize = (spec or {}).get("drag_cube_size")
        if dsize and len(dsize) >= 3:
            radius_m = max(0.15, (float(dsize[0]) + float(dsize[1]) + float(dsize[2])) / 6.0)
        else:
            radius_m = 0.5
        if m_wet > 1e-6 or m_dry > 1e-6:
            mass_points.append(
                [
                    round(com_pos[0], 4) + 0.0,
                    round(com_pos[1], 4) + 0.0,
                    round(com_pos[2], 4) + 0.0,
                    round(m_dry, 5),
                    round(m_fuel, 5),
                    round(radius_m, 3),
                ]
            )

        # 2. Reaction wheels
        rwt = (spec or {}).get("rw_torque")
        if rwt and len(rwt) >= 3:
            rw_total[0] += float(rwt[0])
            rw_total[1] += float(rwt[1])
            rw_total[2] += float(rwt[2])

        # 3. Lifting / Control / Airbrake surfaces (external only, excluding blunt-body reentry capsules/heat shields)
        aero = (spec or {}).get("aero")
        uses_internal_drag = False
        if aero and not is_internal and not _is_blunt_reentry_part(p, spec):
            uses_internal_drag = bool(aero.get("use_internal_drag", True))
            col_off = (spec or {}).get("col_offset_rh") or (0.0, 0.0, 0.0)
            if col_off[0] or col_off[1] or col_off[2]:
                cld = quat_rotate_vec(rot, (col_off[0] * scl[0], col_off[1] * scl[1], col_off[2] * scl[2]))
                col_pos = (pos[0] + cld[0], pos[1] + cld[1], pos[2] + cld[2])
            else:
                col_pos = (float(pos[0]), float(pos[1]), float(pos[2]))

            lift_n = _norm(quat_rotate_vec(rot, (0.0, 0.0, 1.0)))
            span_ax = _norm(quat_rotate_vec(rot, (1.0, 0.0, 0.0)))
            atype = str(aero.get("type", "lifting"))

            c_axes_raw = p.get("control_axes")
            if isinstance(c_axes_raw, dict):
                axes_dict = {
                    "pitch": bool(c_axes_raw.get("pitch", False)),
                    "roll": bool(c_axes_raw.get("roll", False)),
                    "yaw": bool(c_axes_raw.get("yaw", False)),
                    "brakes": bool(c_axes_raw.get("brakes", atype == "airbrake")),
                }
                if "authority_limiter" in c_axes_raw:
                    auth_pct = float(c_axes_raw["authority_limiter"])
                else:
                    auth_pct = _parse_tweak_pct(p.get("tweaks"), _AUTH_RE, 100.0)
            elif atype == "control":
                axes_dict = {"pitch": True, "roll": True, "yaw": True, "brakes": False}
                auth_pct = _parse_tweak_pct(p.get("tweaks"), _AUTH_RE, 100.0)
            elif atype == "airbrake":
                axes_dict = {"pitch": False, "roll": False, "yaw": False, "brakes": True}
                auth_pct = 100.0
            else:
                axes_dict = {"pitch": False, "roll": False, "yaw": False, "brakes": False}
                auth_pct = 100.0

            surfaces.append(
                {
                    "uid": p["uid"],
                    "part_name": p["part_name"],
                    "title": p["title"],
                    "type": atype,
                    "pos": _r3(col_pos, 4),
                    "normal": _r3(lift_n, 5),
                    "span_axis": _r3(span_ax, 5),
                    "lift_coeff": float(aero.get("lift_coeff", 0.0)),
                    "ctrl_area": float(aero.get("ctrl_area", 0.0)),
                    "ctrl_range_deg": float(aero.get("ctrl_range_deg", 0.0)),
                    "use_internal_drag": uses_internal_drag,
                    "drag_max": float(aero.get("drag_max", 0.5)),
                    "drag_min": float(aero.get("drag_min", 0.0)),
                    "authority_pct": round(auth_pct, 1),
                    "axes": axes_dict,
                }
            )

        # 4. Drag body (for parts not handled purely by lifting surface internal drag, and not shielded in cargo bay)
        if not is_internal and not uses_internal_drag:
            ax_a = float(dc.get("ax", 0.2)) * scl[1] * scl[2]
            ay_a = float(dc.get("ay", 0.2)) * scl[0] * scl[2]
            az_a = float(dc.get("az", 0.2)) * scl[0] * scl[1]
            cdx = float(dc.get("cdx", 0.75))
            cdy_pos = float(dc.get("cdy_pos", dc.get("cdy", 0.75)))
            cdy_neg = float(dc.get("cdy_neg", dc.get("cdy", 0.75)))
            cdz = float(dc.get("cdz", 0.75))

            # Determine stack-node occlusion along local +Y (top*) and -Y (bottom*)
            top_occ = 0.0
            bot_occ = 0.0
            for nk, npos in snodes.items():
                best_occ = 0.0
                for oidx, _onk, onpos, o_ay in all_nodes:
                    if oidx == idx:
                        continue
                    dx = npos[0] - onpos[0]
                    dy = npos[1] - onpos[1]
                    dz = npos[2] - onpos[2]
                    if dx * dx + dy * dy + dz * dz <= 0.06 * 0.06:
                        best_occ = max(best_occ, min(ay_a, o_ay))
                lk = nk.lower()
                if lk.startswith("node_stack_top"):
                    top_occ = min(ay_a, top_occ + best_occ)
                elif lk.startswith("node_stack_bottom"):
                    bot_occ = min(ay_a, bot_occ + best_occ)

            # World orientation of local axes X, Y, Z
            xw = quat_rotate_vec(rot, (1.0, 0.0, 0.0))
            yw = quat_rotate_vec(rot, (0.0, 1.0, 0.0))
            zw = quat_rotate_vec(rot, (0.0, 0.0, 1.0))

            y_fwd_dot = _dot(yw, fwd)
            if y_fwd_dot >= 0.0:
                nose_exp = max(0.0, ay_a - top_occ)
                tail_exp = max(0.0, ay_a - bot_occ)
                cd_nose = cdy_pos
                cd_tail = cdy_neg
            else:
                nose_exp = max(0.0, ay_a - bot_occ)
                tail_exp = max(0.0, ay_a - top_occ)
                cd_nose = cdy_neg
                cd_tail = cdy_pos

            # Project X, Y, Z areas onto (forward, up/planform, side/wetted)
            fx = abs(_dot(xw, fwd))
            fy = abs(y_fwd_dot)
            fz = abs(_dot(zw, fwd))

            ux = abs(_dot(xw, up))
            uy = abs(_dot(yw, up))
            uz = abs(_dot(zw, up))

            # Exposed frontal area: nose face + unoccluded radial projections + weighted tail base.
            # Tapered adapters (e.g. 1.25m -> Mk2) expose their full step cross-section at a streamlined taper Cd.
            is_taper_adapter = (top_occ > 0.1 and bot_occ > 0.1)
            if is_taper_adapter:
                cd_nose = min(cd_nose, 0.38)
                cd_tail = min(cd_tail, 0.38)

            frontal_area = ax_a * fx + (nose_exp + 0.45 * tail_exp) * fy + az_a * fz
            planform_area = ax_a * ux + ay_a * uy + az_a * uz
            # Wetted skin-friction area parallel to airflow (faces perpendicular to fwd)
            side_area = ax_a * (1.0 - fx) + ay_a * (1.0 - fy) + az_a * (1.0 - fz)

            # Weighted frontal Cd (weighted by exposed face areas)
            cd_num = ax_a * fx * cdx + nose_exp * fy * cd_nose + 0.45 * tail_exp * fy * cd_tail + az_a * fz * cdz
            cd_front = (cd_num / frontal_area) if frontal_area > 1e-5 else 0.5
            cd_side = (ax_a * cdx + az_a * cdz) / max(1e-5, ax_a + az_a)

            drag_bodies.append(
                [
                    round(float(pos[0]), 4) + 0.0,
                    round(float(pos[1]), 4) + 0.0,
                    round(float(pos[2]), 4) + 0.0,
                    round(frontal_area, 4),
                    round(planform_area, 4),
                    round(side_area, 4),
                    round(cd_front, 4),
                    round(cd_side, 4),
                ]
            )

        # 5. Engines (thrust curves, oxygen requirement, gimbal range)
        eng = (spec or {}).get("engine")
        if eng and eng.get("modes"):
            if not is_sph:
                if _is_les_engine(p) or p.get("show_shroud"):
                    continue
                stg = p.get("stage")
                if vab_pad_stage is not None and isinstance(stg, int) and stg >= 0 and stg != vab_pad_stage:
                    continue
            thrust_dir = _norm(quat_rotate_vec(rot, (0.0, 1.0, 0.0)))
            gim = (spec or {}).get("gimbal")
            gim_range = float(gim.get("range_deg", 0.0)) if gim else 0.0
            if "gimbal_pct" in p and p["gimbal_pct"] is not None:
                gim_pct = float(p["gimbal_pct"])
            else:
                gim_pct = _parse_tweak_pct(p.get("tweaks"), _GIMBAL_RE, 100.0)

            # Place thrust vector pivot at nozzle throat (offset aft from node_stack_top if part extends along -Y)
            eng_pos = (float(pos[0]), float(pos[1]), float(pos[2]))
            dsize_e = (spec or {}).get("drag_cube_size")
            if dsize_e and len(dsize_e) >= 2:
                top_n = (spec or {}).get("nodes", {}).get("node_stack_top")
                top_y = float(top_n["pos"][1]) if top_n else 0.0
                nozzle_y = top_y - float(dsize_e[1]) * 0.55
                nd_w = quat_rotate_vec(rot, (0.0, nozzle_y * scl[1], 0.0))
                eng_pos = (pos[0] + nd_w[0], pos[1] + nd_w[1], pos[2] + nd_w[2])

            modes_out: list[dict[str, Any]] = []
            for m in eng["modes"]:
                modes_out.append(
                    {
                        "id": str(m.get("engine_id") or ("Jet" if m.get("requires_oxygen") else "Rocket")),
                        "max_thrust_kn": round(float(m.get("max_thrust_kn", m.get("thrust_vac", 0.0))), 3),
                        "isp_vac": round(float(m.get("isp_vac", 0.0)), 1),
                        "isp_sl": round(float(m.get("isp_sl", m.get("isp_vac", 0.0))), 1),
                        "requires_oxygen": bool(m.get("requires_oxygen", m.get("is_jet", False))),
                        "vel_curve": m.get("vel_curve") or [],
                        "atm_curve": m.get("atm_curve") or [],
                        "flow_mult_cap": m.get("flow_mult_cap"),
                    }
                )
            engines.append(
                {
                    "uid": p["uid"],
                    "part_name": p["part_name"],
                    "title": p["title"],
                    "pos": _r3(eng_pos, 4),
                    "thrust_dir": _r3(thrust_dir, 5),
                    "gimbal_range_deg": round(gim_range, 2),
                    "gimbal_pct": round(gim_pct, 1),
                    "modes": modes_out,
                }
            )

    return {
        "mode": "sph" if is_sph else "vab",
        "forward_axis": list(fwd),
        "up_axis": list(up),
        "right_axis": list(right),
        "mass_points": mass_points,
        "surfaces": surfaces,
        "drag_bodies": drag_bodies,
        "engines": engines,
        "rw_torque": [round(rw_total[0], 2), round(rw_total[1], 2), round(rw_total[2], 2)],
    }


# ---------------------------------------------------------------------------
# Aerodynamic & Propulsion Evaluator (Reference Python Solver)
# ---------------------------------------------------------------------------


def _compute_mass_and_inertia(
    aero_model: dict[str, Any],
    fuel_frac: float,
) -> tuple[float, tuple[float, float, float], dict[str, float]]:
    ff = max(0.0, min(1.0, float(fuel_frac)))
    fwd = aero_model["forward_axis"]
    up = aero_model["up_axis"]
    right = aero_model["right_axis"]
    mps = aero_model["mass_points"]

    total_m = 0.0
    cx = cy = cz = 0.0
    for mp in mps:
        m = mp[3] + ff * mp[4]
        total_m += m
        cx += m * mp[0]
        cy += m * mp[1]
        cz += m * mp[2]

    if total_m <= 1e-6:
        return 0.001, (0.0, 0.0, 0.0), {"pitch": 1.0, "yaw": 1.0, "roll": 1.0}

    com = (cx / total_m, cy / total_m, cz / total_m)
    i_pitch = 0.0
    i_yaw = 0.0
    i_roll = 0.0
    for mp in mps:
        m = mp[3] + ff * mp[4]
        if m <= 1e-8:
            continue
        dp = (mp[0] - com[0], mp[1] - com[1], mp[2] - com[2])
        r_right = _dot(dp, right)
        r_up = _dot(dp, up)
        r_fwd = _dot(dp, fwd)
        r_self = 0.4 * mp[5] * mp[5]
        i_pitch += m * (r_up * r_up + r_fwd * r_fwd + r_self)
        i_yaw += m * (r_right * r_right + r_fwd * r_fwd + r_self)
        i_roll += m * (r_right * r_right + r_up * r_up + r_self)

    return total_m, com, {
        "pitch": max(0.05, i_pitch),
        "yaw": max(0.05, i_yaw),
        "roll": max(0.05, i_roll),
    }


def _select_engine_mode(modes: list[dict[str, Any]], afterburner: bool) -> dict[str, Any]:
    if len(modes) == 1:
        return modes[0]
    if afterburner:
        for m in modes:
            if m["id"].lower() in ("wet", "afterburner", "closedcycle"):
                return m
        return max(modes, key=lambda m: m["max_thrust_kn"])
    for m in modes:
        if m["id"].lower() in ("dry", "airbreathing", "cruise"):
            return m
    return modes[0]


def _eval_engine_thrust(
    eng: dict[str, Any],
    atmo: dict[str, Any],
    mach: float,
    afterburner: bool,
) -> float:
    mode = _select_engine_mode(eng["modes"], afterburner)
    if mode["requires_oxygen"]:
        if not atmo["oxygen"] or not atmo["in_atmosphere"]:
            return 0.0
        rho_ratio = atmo["density_kgm3"] / KERBIN_RHO0
        v_mult = eval_curve(mode["vel_curve"], mach) if mode["vel_curve"] else 1.0
        a_mult = eval_curve(mode["atm_curve"], rho_ratio) if mode["atm_curve"] else rho_ratio
        if a_mult < 0.005:
            return 0.0
        flow_mult = max(0.0, v_mult * a_mult)
        fcap = mode.get("flow_mult_cap")
        if fcap is not None and fcap > 0.0 and flow_mult > fcap:
            # Stock KSP soft flowMultCap (sharpness = 2.0)
            excess = flow_mult - fcap
            flow_mult = fcap + excess / (2.0 + excess / fcap)
        return float(mode["max_thrust_kn"]) * flow_mult

    # Non-airbreathing rocket engine
    isp_vac = float(mode.get("isp_vac", 0.0))
    isp_sl = float(mode.get("isp_sl", isp_vac))
    if isp_vac > 1e-3:
        p_atm = float(atmo["pressure_atm"])
        if p_atm <= 1.0:
            isp = isp_vac + (isp_sl - isp_vac) * p_atm
        else:
            # High-pressure atmosphere (Eve): Isp falls off proportionally past 1 atm
            slope = isp_vac - isp_sl
            isp = max(0.05 * isp_vac, isp_sl - slope * (p_atm - 1.0) * 0.5)
        return float(mode["max_thrust_kn"]) * max(0.0, isp / isp_vac)
    return float(mode["max_thrust_kn"])


def _eval_aero_forces_and_moments(
    aero_model: dict[str, Any],
    com: tuple[float, float, float],
    q_kpa: float,
    mach: float,
    aoa_deg: float,
    stick: tuple[float, float, float],
    auth_scale: float,
    airbrakes: float,
) -> tuple[float, float, float, float, float, tuple[float, float, float], dict[str, float]]:
    """Return (lift_kn, total_drag_kn, wing_drag_kn, body_drag_kn, brake_drag_kn, torque_xyz, surf_deflections)."""
    fwd = aero_model["forward_axis"]
    up = aero_model["up_axis"]
    right = aero_model["right_axis"]
    pitch_cmd, roll_cmd, yaw_cmd = stick

    aoa_rad = math.radians(aoa_deg)
    ca = math.cos(aoa_rad)
    sa = math.sin(aoa_rad)
    # Direction of craft motion through air (nose tilted +aoa above velocity -> v_craft = cos*fwd - sin*up)
    v_craft = (
        fwd[0] * ca - up[0] * sa,
        fwd[1] * ca - up[1] * sa,
        fwd[2] * ca - up[2] * sa,
    )
    # Lift direction perpendicular to velocity in the pitch plane (+sin*fwd + cos*up)
    lift_axis_glob = (
        fwd[0] * sa + up[0] * ca,
        fwd[1] * sa + up[1] * ca,
        fwd[2] * sa + up[2] * ca,
    )
    drag_dir_glob = (-v_craft[0], -v_craft[1], -v_craft[2])

    lift_mach_wing = eval_curve(KSP_AERO_CURVES["lift_mach"], mach)
    lift_mach_body = eval_curve(KSP_AERO_CURVES["body_lift_mach"], mach)
    wing_drag_mach = eval_curve(KSP_AERO_CURVES["wing_drag_mach"], mach)

    fx_tot = fy_tot = fz_tot = 0.0
    tx_tot = ty_tot = tz_tot = 0.0
    wing_drag_kn = 0.0
    brake_drag_kn = 0.0
    surf_deflections: dict[str, float] = {}

    for s in aero_model["surfaces"]:
        lc = float(s["lift_coeff"])
        if lc <= 1e-6:
            continue
        pos = s["pos"]
        n = s["normal"]
        r = (pos[0] - com[0], pos[1] - com[1], pos[2] - com[2])
        stype = s["type"]
        use_int = bool(s["use_internal_drag"])

        # Local incidence sin(aoa_local) = -dot(v_craft, n)
        sin_loc = max(-1.0, min(1.0, -_dot(v_craft, n)))
        aoa_loc_rad = math.asin(sin_loc)

        # Control deflection from stick (pitch, roll, yaw) — sign derived geometrically from r x n!
        deflection_deg = 0.0
        if stype == "control":
            max_def = float(s["ctrl_range_deg"]) * (float(s["authority_pct"]) / 100.0) * auth_scale
            axes = s["axes"]
            tau_unit = _cross(r, n)  # torque per unit +lift force along surface normal +n
            cmd = 0.0
            if axes.get("pitch") and abs(pitch_cmd) > 1e-6:
                proj = _dot(tau_unit, right)
                if abs(proj) > 1e-4:
                    cmd += pitch_cmd * (1.0 if proj > 0.0 else -1.0)
            if axes.get("roll") and abs(roll_cmd) > 1e-6:
                proj = _dot(tau_unit, fwd)
                if abs(proj) > 1e-4:
                    cmd += roll_cmd * (1.0 if proj > 0.0 else -1.0)
            if axes.get("yaw") and abs(yaw_cmd) > 1e-6:
                proj = _dot(tau_unit, up)
                if abs(proj) > 1e-4:
                    # Positive yaw right = negative rotation around +up (nose swings toward +right)
                    cmd += yaw_cmd * (-1.0 if proj > 0.0 else 1.0)
            cmd = max(-1.0, min(1.0, cmd))
            deflection_deg = cmd * max_def
            surf_deflections[s["uid"]] = round(deflection_deg, 2)
        elif stype == "airbrake":
            br = max(0.0, min(1.0, airbrakes))
            deflection_deg = br * float(s["ctrl_range_deg"])
            surf_deflections[s["uid"]] = round(deflection_deg, 2)
            if br > 1e-4:
                # Airbrake drag force along -v_craft
                d_ab = (
                    WING_DRAG_SCALE_KN_PER_KPA
                    * q_kpa
                    * lc
                    * float(s.get("drag_max", 0.6))
                    * 2.2
                    * br
                    * max(0.35, wing_drag_mach * 2.0)
                )
                brake_drag_kn += d_ab
                fx_tot += drag_dir_glob[0] * d_ab
                fy_tot += drag_dir_glob[1] * d_ab
                fz_tot += drag_dir_glob[2] * d_ab
                t_ab = _cross(r, (drag_dir_glob[0] * d_ab, drag_dir_glob[1] * d_ab, drag_dir_glob[2] * d_ab))
                tx_tot += t_ab[0]
                ty_tot += t_ab[1]
                tz_tot += t_ab[2]
            continue

        # Split surface into fixed portion (1 - ctrl_area) and deflected flap portion (ctrl_area)
        ctrl_frac = max(0.0, min(1.0, float(s.get("ctrl_area", 0.0)))) if stype == "control" else 0.0
        fixed_frac = 1.0 - ctrl_frac
        lm = lift_mach_wing if use_int else lift_mach_body

        # Fixed part lift/drag
        abs_s_fix = abs(sin_loc)
        sgn_fix = 1.0 if sin_loc >= 0.0 else -1.0
        cl_fix = sgn_fix * eval_curve(KSP_AERO_CURVES["lift"], abs_s_fix)
        cd_fix = eval_curve(KSP_AERO_CURVES["wing_drag"], abs_s_fix) if use_int else 0.0

        # Deflected flap lift/drag
        if ctrl_frac > 1e-4:
            aoa_ctrl = max(-math.pi * 0.49, min(math.pi * 0.49, aoa_loc_rad + math.radians(deflection_deg)))
            sin_ctrl = math.sin(aoa_ctrl)
            abs_s_ctrl = abs(sin_ctrl)
            sgn_ctrl = 1.0 if sin_ctrl >= 0.0 else -1.0
            cl_ctrl = sgn_ctrl * eval_curve(KSP_AERO_CURVES["lift"], abs_s_ctrl)
            cd_ctrl = eval_curve(KSP_AERO_CURVES["wing_drag"], abs_s_ctrl) if use_int else 0.0
        else:
            cl_ctrl = 0.0
            cd_ctrl = 0.0

        cl_eff = fixed_frac * cl_fix + ctrl_frac * cl_ctrl
        cd_eff = fixed_frac * cd_fix + ctrl_frac * cd_ctrl

        # Lift vector is perpendicular to velocity in the (n, v_craft) plane: n_perp = normalize(n - dot(n, v_craft) * v_craft)
        nv = _dot(n, v_craft)
        np_raw = (n[0] - nv * v_craft[0], n[1] - nv * v_craft[1], n[2] - nv * v_craft[2])
        n_perp = _norm(np_raw)

        f_lift = LIFT_SCALE_KN_PER_KPA * q_kpa * lc * cl_eff * lm
        f_drag = (WING_DRAG_SCALE_KN_PER_KPA * q_kpa * lc * cd_eff * wing_drag_mach) if use_int else 0.0
        wing_drag_kn += f_drag

        fx = n_perp[0] * f_lift + drag_dir_glob[0] * f_drag
        fy = n_perp[1] * f_lift + drag_dir_glob[1] * f_drag
        fz = n_perp[2] * f_lift + drag_dir_glob[2] * f_drag

        fx_tot += fx
        fy_tot += fy
        fz_tot += fz
        tau = _cross(r, (fx, fy, fz))
        tx_tot += tau[0]
        ty_tot += tau[1]
        tz_tot += tau[2]

    # Body drag-cube drag (with Physics.cfg Mach curves + realistic Sears-Haack transonic wave drag)
    d_mult = eval_curve(KSP_AERO_CURVES["drag_mult"], mach)
    d_tip = eval_curve(KSP_AERO_CURVES["drag_tip"], mach)
    d_surf = eval_curve(KSP_AERO_CURVES["drag_surface"], mach)
    d_cd_pow = eval_curve(KSP_AERO_CURVES["drag_cd_power"], mach)
    # Transonic wave-drag bump peaking near Mach 1.05 (prevents unphysical zero-drag supersonic nosecones)
    wave_bump = math.exp(-((mach - 1.05) / 0.22) ** 2)
    sa2 = sa * sa
    ca2 = ca * ca

    body_drag_kn = 0.0
    for db in aero_model["drag_bodies"]:
        a_front, a_plan, a_side, cd_f, cd_s = db[3], db[4], db[5], db[6], db[7]
        cd_f_base = eval_curve(KSP_AERO_CURVES["drag_cd"], cd_f) ** d_cd_pow
        # Even pointed Sears-Haack cones retain finite pressure/wave Cd in transonic & supersonic flow
        cd_f_eff = max(cd_f_base, 0.09 + 0.22 * wave_bump)
        cd_s_eff = max(eval_curve(KSP_AERO_CURVES["drag_cd"], cd_s) ** d_cd_pow, 0.18)
        # Pressure drag on frontal face + crossflow drag at AoA + parallel wetted skin friction
        cda_front = a_front * cd_f_eff * d_tip * ca2
        cda_cross = a_plan * cd_s_eff * d_tip * sa2
        cda_skin = a_side * max(d_surf, 0.008)
        d_part = BODY_DRAG_SCALE * q_kpa * d_mult * (cda_front + cda_cross + cda_skin)
        body_drag_kn += d_part

        r = (db[0] - com[0], db[1] - com[1], db[2] - com[2])
        fdx = drag_dir_glob[0] * d_part
        fdy = drag_dir_glob[1] * d_part
        fdz = drag_dir_glob[2] * d_part
        fx_tot += fdx
        fy_tot += fdy
        fz_tot += fdz
        tau = _cross(r, (fdx, fdy, fdz))
        tx_tot += tau[0]
        ty_tot += tau[1]
        tz_tot += tau[2]

    total_lift_kn = _dot((fx_tot, fy_tot, fz_tot), lift_axis_glob)
    total_drag_kn = _dot((fx_tot, fy_tot, fz_tot), drag_dir_glob)
    return (
        total_lift_kn,
        max(0.0, total_drag_kn),
        max(0.0, wing_drag_kn),
        max(0.0, body_drag_kn),
        max(0.0, brake_drag_kn),
        (tx_tot, ty_tot, tz_tot),
        surf_deflections,
    )


def _solve_trim_aoa(
    aero_model: dict[str, Any],
    com: tuple[float, float, float],
    rho: float,
    sound_speed: float,
    speed_ms: float,
    weight_kn: float,
) -> tuple[float | None, float]:
    """Return (trim_aoa_deg or None if stalled, max_lift_kn at speed_ms)."""
    if rho <= 1e-7 or speed_ms <= 0.5:
        return None, 0.0
    q_kpa = 0.0005 * rho * speed_ms * speed_ms
    mach = speed_ms / max(1.0, sound_speed)

    # Sample coarse AoA grid [0..30 deg] to find peak lift and bracket level flight
    best_lift = -1e9
    best_aoa = 0.0
    prev_aoa = 0.0
    prev_lift = 0.0
    bracket: tuple[float, float] | None = None

    for step in range(0, 31, 3):
        a = float(step)
        l_kn, *_ = _eval_aero_forces_and_moments(aero_model, com, q_kpa, mach, a, (0.0, 0.0, 0.0), 1.0, 0.0)
        if l_kn > best_lift:
            best_lift = l_kn
            best_aoa = a
        if bracket is None and step > 0 and prev_lift <= weight_kn <= l_kn:
            bracket = (prev_aoa, a)
        prev_aoa = a
        prev_lift = l_kn

    if best_lift < weight_kn:
        return None, max(0.0, best_lift)

    if bracket is None:
        return 0.0, max(0.0, best_lift)

    lo, hi = bracket
    for _ in range(12):
        mid = 0.5 * (lo + hi)
        l_mid, *_ = _eval_aero_forces_and_moments(aero_model, com, q_kpa, mach, mid, (0.0, 0.0, 0.0), 1.0, 0.0)
        if l_mid >= weight_kn:
            hi = mid
        else:
            lo = mid
    return round(0.5 * (lo + hi), 2), max(0.0, best_lift)


def _solve_stall_speed(
    aero_model: dict[str, Any],
    com: tuple[float, float, float],
    rho: float,
    sound_speed: float,
    weight_kn: float,
) -> float | None:
    """Solve minimum level-flight speed (at optimal stall AoA ~28 deg) where L_max == weight_kn."""
    if rho <= 1e-7 or weight_kn <= 1e-6:
        return None
    # Check if craft has meaningful lift at all (e.g. rockets without wings)
    q_probe = 0.0005 * rho * 300.0 * 300.0
    l_probe, *_ = _eval_aero_forces_and_moments(
        aero_model, com, q_probe, 300.0 / max(1.0, sound_speed), 26.0, (0.0, 0.0, 0.0), 1.0, 0.0
    )
    if l_probe <= 1e-3:
        return None

    lo, hi = 5.0, 600.0
    # Check upper bound
    q_hi = 0.0005 * rho * hi * hi
    l_hi, *_ = _eval_aero_forces_and_moments(
        aero_model, com, q_hi, hi / max(1.0, sound_speed), 27.0, (0.0, 0.0, 0.0), 1.0, 0.0
    )
    if l_hi < weight_kn:
        return None

    for _ in range(18):
        mid = 0.5 * (lo + hi)
        q_mid = 0.0005 * rho * mid * mid
        l_mid, *_ = _eval_aero_forces_and_moments(
            aero_model, com, q_mid, mid / max(1.0, sound_speed), 27.0, (0.0, 0.0, 0.0), 1.0, 0.0
        )
        if l_mid >= weight_kn:
            hi = mid
        else:
            lo = mid
    return round(0.5 * (lo + hi), 1)


def _solve_max_level_speed(
    aero_model: dict[str, Any],
    com: tuple[float, float, float],
    atmo: dict[str, Any],
    weight_kn: float,
    afterburner: bool,
    stall_speed_ms: float | None = None,
) -> float:
    """Find maximum steady level-flight speed (m/s) where Thrust(V) >= Drag(V, trim_aoa)."""
    if not aero_model["engines"] or not atmo["in_atmosphere"]:
        return 0.0
    rho = atmo["density_kgm3"]
    a_ms = atmo["sound_speed_ms"]
    fwd = aero_model["forward_axis"]
    has_lifting_surfaces = any(
        float(s.get("lift_coeff", 0.0)) > 1e-6 and s.get("type") != "airbrake"
        for s in aero_model["surfaces"]
    )

    def _net_thrust(v_ms: float) -> float:
        mach = v_ms / max(1.0, a_ms)
        t_tot = 0.0
        for eng in aero_model["engines"]:
            t_eng = _eval_engine_thrust(eng, atmo, mach, afterburner)
            t_tot += t_eng * max(0.0, _dot(eng["thrust_dir"], fwd))
        if t_tot <= 1e-6:
            return -1e6
        trim_a, _ = _solve_trim_aoa(aero_model, com, rho, a_ms, v_ms, weight_kn)
        if has_lifting_surfaces and trim_a is None:
            return -1e6
        aoa = trim_a if trim_a is not None else 6.0
        q_kpa = 0.0005 * rho * v_ms * v_ms
        _, d_kn, *_ = _eval_aero_forces_and_moments(aero_model, com, q_kpa, mach, aoa, (0.0, 0.0, 0.0), 1.0, 0.0)
        return t_tot - d_kn

    # Walk upward from minimum flight speed: stop at the FIRST crossing where Drag exceeds Thrust
    # (an aircraft cannot tunnel through a transonic drag barrier where D > T in level flight).
    v_max_scan = min(1800.0, 4.5 * a_ms)
    step = 15.0
    found_pos = False
    last_pos_v = 0.0
    v = max(15.0, float(stall_speed_ms) if stall_speed_ms is not None else 20.0)
    while v <= v_max_scan:
        nt = _net_thrust(v)
        if nt >= 0.0:
            found_pos = True
            last_pos_v = v
        elif found_pos:
            break
        v += step

    if not found_pos or last_pos_v <= 0.0:
        return 0.0

    # Refine crossing between last_pos_v and last_pos_v + step
    lo = last_pos_v
    hi = min(v_max_scan, last_pos_v + step)
    if _net_thrust(hi) >= 0.0:
        return round(hi, 1)
    for _ in range(12):
        mid = 0.5 * (lo + hi)
        if _net_thrust(mid) >= 0.0:
            lo = mid
        else:
            hi = mid
    return round(0.5 * (lo + hi), 1)


def _grade_static_margin(margin: float | None) -> str:
    if margin is None:
        return "N/A"
    if margin < 0.0:
        return "UNSTABLE"
    if margin < 0.45:
        return "NIMBLE"
    if margin < 1.60:
        return "STABLE"
    return "SLUGGISH"


def evaluate_aero(
    aero_model: dict[str, Any],
    body_id: str,
    alt_m: float,
    speed_ms: float,
    aoa_deg: float,
    fuel_frac: float = 1.0,
    stick: tuple[float, float, float] = (0.0, 0.0, 0.0),
    afterburner: bool = False,
    auth_scale: float = 1.0,
    gimbal_scale: float = 1.0,
    airbrakes: float = 0.0,
) -> dict[str, Any]:
    """Evaluate complete flight mechanics, stability, control authority, and envelope."""
    atmo = sample_atmosphere(body_id, alt_m)
    rho = atmo["density_kgm3"]
    a_ms = atmo["sound_speed_ms"]
    g = atmo["gravity_ms2"]
    spd = max(0.0, float(speed_ms))
    mach = spd / max(1.0, a_ms)
    q_pa = 0.5 * rho * spd * spd
    q_kpa = q_pa * 0.001

    fwd = aero_model["forward_axis"]
    up = aero_model["up_axis"]
    right = aero_model["right_axis"]

    mass_t, com, inertia = _compute_mass_and_inertia(aero_model, fuel_frac)
    weight_kn = mass_t * g

    # 1. Aero forces & moments at requested AoA and stick
    lift_kn, drag_kn, wing_drag_kn, body_drag_kn, brake_drag_kn, tau_aero, surf_deflections = _eval_aero_forces_and_moments(
        aero_model, com, q_kpa, mach, aoa_deg, stick, auth_scale, airbrakes
    )

    # 2. Propulsion & thrust-vectoring gimbal authority
    thrust_kn = 0.0
    gimbal_pitch_knm = 0.0
    gimbal_yaw_knm = 0.0
    gimbal_roll_knm = 0.0
    gimbal_deflections: dict[str, list[float]] = {}
    pitch_cmd, roll_cmd, yaw_cmd = stick

    for eng in aero_model["engines"]:
        t_eng = _eval_engine_thrust(eng, atmo, mach, afterburner)
        thrust_kn += t_eng * max(0.0, _dot(eng["thrust_dir"], fwd))
        grange = float(eng.get("gimbal_range_deg", 0.0))
        gpct = float(eng.get("gimbal_pct", 100.0))
        eff_g_deg = grange * (gpct / 100.0) * gimbal_scale
        if eff_g_deg > 1e-4:
            ep = eng["pos"]
            r = (ep[0] - com[0], ep[1] - com[1], ep[2] - com[2])
            arm_fwd = abs(_dot(r, fwd))
            arm_lat = abs(_dot(r, right))
            f_lat_max = t_eng * math.sin(math.radians(eff_g_deg))
            gimbal_pitch_knm += f_lat_max * arm_fwd
            gimbal_yaw_knm += f_lat_max * arm_fwd
            gimbal_roll_knm += f_lat_max * arm_lat
            gimbal_deflections[eng["uid"]] = [
                round(max(-1.0, min(1.0, pitch_cmd)) * eff_g_deg, 2),
                round(max(-1.0, min(1.0, yaw_cmd)) * eff_g_deg, 2),
            ]

    # 3. Static longitudinal stability (central finite difference around aoa_deg, neutral stick)
    static_margin_m: float | None = None
    col_world: list[float] | None = None
    cm_alpha_knm_deg = 0.0
    if atmo["in_atmosphere"] and _has_real_wings(aero_model):
        q_stab = max(q_kpa, 1.0)
        da = 1.0
        l_p, _, _, _, _, tau_p, _ = _eval_aero_forces_and_moments(
            aero_model, com, q_stab, mach, aoa_deg + da, (0.0, 0.0, 0.0), 1.0, 0.0
        )
        l_m, _, _, _, _, tau_m, _ = _eval_aero_forces_and_moments(
            aero_model, com, q_stab, mach, aoa_deg - da, (0.0, 0.0, 0.0), 1.0, 0.0
        )
        dl_da = (l_p - l_m) / (2.0 * da)
        dtau_da_stab = (_dot(tau_p, right) - _dot(tau_m, right)) / (2.0 * da)
        # Scale Cm_alpha back to actual dynamic pressure q_kpa
        cm_alpha_knm_deg = dtau_da_stab * (q_kpa / q_stab)
        if abs(dl_da) > 1e-4:
            # Moment about right axis from a +lift force at forward offset x_fwd:
            # cross(x_fwd * fwd, +up) = x_fwd * cross(fwd, up) = +x_fwd * right (SPH: cross((0,0,-1),(0,1,0)) = (+1,0,0) = +right!)
            # Therefore x_ac_fwd = d(tau_right)/d(lift) -> negative means CoL is AFT of CoM -> STABLE!
            x_ac_fwd = dtau_da_stab / dl_da
            static_margin_m = round(-x_ac_fwd, 3)
            col_world = _r3(
                (
                    com[0] + fwd[0] * x_ac_fwd,
                    com[1] + fwd[1] * x_ac_fwd,
                    com[2] + fwd[2] * x_ac_fwd,
                ),
                4,
            )
    rating = _grade_static_margin(static_margin_m)

    # 4. Full-stick control authority breakdown per axis (aero + gimbal + RW)
    _, _, _, _, _, tau_0, _ = _eval_aero_forces_and_moments(
        aero_model, com, q_kpa, mach, aoa_deg, (0.0, 0.0, 0.0), auth_scale, airbrakes
    )
    _, _, _, _, _, tau_pitch_1, _ = _eval_aero_forces_and_moments(
        aero_model, com, q_kpa, mach, aoa_deg, (1.0, 0.0, 0.0), auth_scale, airbrakes
    )
    _, _, _, _, _, tau_roll_1, _ = _eval_aero_forces_and_moments(
        aero_model, com, q_kpa, mach, aoa_deg, (0.0, 1.0, 0.0), auth_scale, airbrakes
    )
    _, _, _, _, _, tau_yaw_1, _ = _eval_aero_forces_and_moments(
        aero_model, com, q_kpa, mach, aoa_deg, (0.0, 0.0, 1.0), auth_scale, airbrakes
    )

    aero_pitch_knm = abs(_dot(tau_pitch_1, right) - _dot(tau_0, right))
    aero_roll_knm = abs(_dot(tau_roll_1, fwd) - _dot(tau_0, fwd))
    aero_yaw_knm = abs(_dot(tau_yaw_1, up) - _dot(tau_0, up))

    rw = aero_model["rw_torque"]

    def _axis_auth(aero_t: float, gim_t: float, rw_t: float, i_axis: float) -> dict[str, float]:
        tot = aero_t + gim_t + rw_t
        return {
            "aero_knm": round(aero_t, 2),
            "gimbal_knm": round(gim_t, 2),
            "rw_knm": round(rw_t, 2),
            "total_knm": round(tot, 2),
            "accel_deg_s2": round(math.degrees(tot / max(0.05, i_axis)), 1),
        }

    authority = {
        "pitch": _axis_auth(aero_pitch_knm, gimbal_pitch_knm, float(rw[0]), inertia["pitch"]),
        "yaw": _axis_auth(aero_yaw_knm, gimbal_yaw_knm, float(rw[1]), inertia["yaw"]),
        "roll": _axis_auth(aero_roll_knm, gimbal_roll_knm, float(rw[2]), inertia["roll"]),
    }

    # 5. Flight envelope metrics (stall speed, trim AoA, max level speed, climb rate, max G)
    stall_speed_ms = _solve_stall_speed(aero_model, com, rho, a_ms, weight_kn)
    trim_aoa_deg, max_lift_kn = _solve_trim_aoa(aero_model, com, rho, a_ms, spd, weight_kn)
    max_level_speed_ms = _solve_max_level_speed(
        aero_model, com, atmo, weight_kn, afterburner, stall_speed_ms=stall_speed_ms
    )

    excess_thrust_kn = thrust_kn - drag_kn
    climb_rate_ms = (excess_thrust_kn * spd) / max(1e-3, weight_kn)
    max_g = max_lift_kn / max(1e-3, weight_kn)
    ld_ratio = (lift_kn / drag_kn) if drag_kn > 1e-4 else 0.0

    # Best glide ratio (L/D at trim AoA or 6 deg probe) — 0.0 in vacuum
    if atmo["in_atmosphere"]:
        glide_aoa = trim_aoa_deg if trim_aoa_deg is not None else 6.0
        gl_l, gl_d, *_ = _eval_aero_forces_and_moments(
            aero_model, com, max(q_kpa, 1.0), mach, glide_aoa, (0.0, 0.0, 0.0), 1.0, 0.0
        )
        glide_ratio = (gl_l / gl_d) if gl_d > 1e-4 else 0.0
    else:
        glide_ratio = 0.0

    return {
        "atmosphere": atmo,
        "flight": {
            "speed_ms": round(spd, 1),
            "mach": round(mach, 3),
            "q_pa": round(q_pa, 1),
            "q_kpa": round(q_kpa, 3),
            "aoa_deg": round(float(aoa_deg), 2),
            "fuel_frac": round(max(0.0, min(1.0, float(fuel_frac))), 3),
            "afterburner": bool(afterburner),
            "airbrakes": round(max(0.0, min(1.0, float(airbrakes))), 2),
        },
        "mass": {
            "mass_t": round(mass_t, 4),
            "weight_kn": round(weight_kn, 2),
            "com": _r3(com, 4),
            "inertia_tm2": {
                "pitch": round(inertia["pitch"], 2),
                "yaw": round(inertia["yaw"], 2),
                "roll": round(inertia["roll"], 2),
            },
        },
        "forces": {
            "lift_kn": round(lift_kn, 2),
            "drag_kn": round(drag_kn, 2),
            "thrust_kn": round(thrust_kn, 2),
            "excess_thrust_kn": round(excess_thrust_kn, 2),
            "ld_ratio": round(ld_ratio, 2),
            "twr": round(thrust_kn / max(1e-3, weight_kn), 2),
            "wing_drag_kn": round(wing_drag_kn, 2),
            "body_drag_kn": round(body_drag_kn, 2),
            "airbrake_drag_kn": round(brake_drag_kn, 2),
        },
        "stability": {
            "col": col_world,
            "static_margin_m": static_margin_m,
            "cm_alpha_knm_deg": round(cm_alpha_knm_deg, 3),
            "pitch_moment_knm": round(_dot(tau_aero, right), 2),
            "rating": rating,
        },
        "envelope": {
            "stall_speed_ms": stall_speed_ms,
            "trim_aoa_deg": trim_aoa_deg,
            "max_level_speed_ms": max_level_speed_ms,
            "max_level_mach": round(max_level_speed_ms / max(1.0, a_ms), 2) if a_ms > 1.0 else 0.0,
            "climb_rate_ms": round(climb_rate_ms, 1),
            "max_g": round(max_g, 2),
            "glide_ratio": round(glide_ratio, 2),
        },
        "authority": authority,
        "surface_deflections": surf_deflections,
        "gimbal_deflections": gimbal_deflections,
    }
