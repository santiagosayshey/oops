#!/usr/bin/env python3
"""Exact 3D math, node snapping, and Unity Euler conversion helpers for B.A.S. blueprints."""
from __future__ import annotations

import json
import math
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools.mu_parser import (
    PartConfigIndex,
    build_part_mesh,
    quat_from_axis_angle,
    quat_mul,
    quat_normalize,
    quat_rotate_vec,
    unity_euler_to_three_quat,
)
from tools.parts import load_save_rd

Quat = tuple[float, float, float, float]
Vec3 = tuple[float, float, float]


def three_quat_to_unity_euler(q_three: Quat) -> list[float]:
    """Convert a Three.js RH quaternion [x,y,z,w] back to Unity LH Euler [rx,ry,rz] deg.

    Unity Quaternion.Euler(rx, ry, rz) = qy(ry) * qx(rx) * qz(rz), and
    unity_rot_to_three(qu) = (-qu.x, -qu.y, qu.z, qu.w).
    """
    qx, qy, qz, qw = quat_normalize(q_three)
    # Reflect back to Unity LH quaternion
    ux, uy, uz, uw = -qx, -qy, qz, qw

    # Rotation matrix of Unity quaternion (for R = Ry * Rx * Rz):
    # r12 = -sin(rx)  (row 1, col 2) -> Wait: verify column convention!
    # R = Ry * Rx * Rz:
    #   r00 = cy*cz + sy*sx*sz   r01 = -cy*sz + sy*sx*cz   r02 = sy*cx
    #   r10 = cx*sz              r11 = cx*cz               r12 = -sx
    #   r20 = -sy*cz + cy*sx*sz  r21 = sy*sz + cy*sx*cz    r22 = cy*cx
    # Standard quat -> mat3:
    r00 = 1.0 - 2.0 * (uy * uy + uz * uz)
    r01 = 2.0 * (ux * uy - uw * uz)
    r02 = 2.0 * (ux * uz + uw * uy)
    r10 = 2.0 * (ux * uy + uw * uz)
    r11 = 1.0 - 2.0 * (ux * ux + uz * uz)
    r12 = 2.0 * (uy * uz - uw * ux)
    r20 = 2.0 * (ux * uz - uw * uy)
    r21 = 2.0 * (uy * uz + uw * ux)
    r22 = 1.0 - 2.0 * (ux * ux + uy * uy)

    sin_x = max(-1.0, min(1.0, -r12))
    rx = math.asin(sin_x)
    cos_x = math.cos(rx)

    if abs(cos_x) > 1e-6:
        ry = math.atan2(r02, r22)
        rz = math.atan2(r10, r11)
    else:
        # Gimbal lock (rx = +/- 90 deg): set rz = 0
        rz = 0.0
        ry = math.atan2(-r20, r00)

    res = [round(math.degrees(rx), 4), round(math.degrees(ry), 4), round(math.degrees(rz), 4)]
    # Self-verify round-trip
    q_chk = tuple(unity_euler_to_three_quat(res[0], res[1], res[2]))
    dot = abs(q_chk[0] * qx + q_chk[1] * qy + q_chk[2] * qz + q_chk[3] * qw)
    if dot < 0.99999:
        raise ValueError(f"Euler round-trip mismatch: target={q_three}, got={q_chk}, euler={res}, dot={dot}")
    return [0.0 if abs(v) < 1e-4 else v for v in res]


def compose_pose(
    parent_pos: Vec3,
    parent_rot_deg: list[float],
    local_pos: Vec3,
    local_rot_deg: list[float],
) -> tuple[list[float], list[float]]:
    """Transform a part's local (pos3d, rot3d_deg) into world frame under parent rigid transform."""
    qp = tuple(unity_euler_to_three_quat(*parent_rot_deg))
    ql = tuple(unity_euler_to_three_quat(*local_rot_deg))
    qw = quat_normalize(quat_mul(qp, ql))
    dp = quat_rotate_vec(qp, local_pos)
    pw = [
        round(parent_pos[0] + dp[0], 5),
        round(parent_pos[1] + dp[1], 5),
        round(parent_pos[2] + dp[2], 5),
    ]
    rw = three_quat_to_unity_euler(qw)
    return pw, rw


def get_node_y(spec: dict[str, Any], side: str) -> float:
    """Return local Y coordinate of top or bottom stack node for a part spec."""
    nodes = spec.get("nodes", {})
    keys = (
        ("node_stack_top", "node_stack_top01")
        if side == "top"
        else ("node_stack_bottom", "node_stack_bottom01")
    )
    for k in keys:
        if k in nodes:
            return float(nodes[k]["pos"][1])
    raise KeyError(f"Part {spec['name']} missing {side} stack node (available: {list(nodes.keys())})")


def make_part_entry(
    idx: PartConfigIndex,
    *,
    pid: str,
    callout: int,
    part_name: str,
    pos3d: list[float],
    rot3d_deg: list[float] = [0.0, 0.0, 0.0],
    symmetry: str = "1×",
    dry_mass_t: float | None = None,
    fuel_mass_t: float = 0.0,
    cost: int | None = None,
    resources: dict[str, float] | None = None,
    fuel_config: str = "",
    paw_tweaks: list[str] | None = None,
    why: str = "",
    variant_name: str | None = None,
    fill_color: str = "#cbd5e1",
    stroke_color: str = "#475569",
) -> dict[str, Any]:
    """Build a schema-valid VAB blueprint part entry verified against PartConfigIndex."""
    spec = idx.resolve(part_name)
    if spec is None:
        raise ValueError(f"Unknown part_name: {part_name}")
    mesh = build_part_mesh(spec["name"], idx)
    if mesh.get("fallback"):
        raise ValueError(f"Part {spec['name']} fell back to bounding box mesh!")

    dm = round(float(spec["mass"] if dry_mass_t is None else dry_mass_t), 4)
    fm = round(float(fuel_mass_t), 4)
    c = int(round(spec["cost"] if cost is None else cost))

    # Compute 2D side projection box from rotated mesh bounds (X vs Y for VAB SVG)
    bmin = mesh["bounds"]["min"]
    bmax = mesh["bounds"]["max"]
    q = tuple(unity_euler_to_three_quat(*rot3d_deg))
    corners = [
        (x, y, z)
        for x in (bmin[0], bmax[0])
        for y in (bmin[1], bmax[1])
        for z in (bmin[2], bmax[2])
    ]
    wpts = [quat_rotate_vec(q, pt) for pt in corners]
    xs = [pos3d[0] + p[0] for p in wpts]
    ys = [pos3d[1] + p[1] for p in wpts]

    entry: dict[str, Any] = {
        "id": pid,
        "callout": callout,
        "part_name": spec["name"],
        "title": spec["title"],
        "category": spec["category"] if spec["category"] != "none" else "Utility",
        "tech_node": spec["tech_required"],
        "symmetry": symmetry,
        "count": 1,
        "dry_mass_t": dm,
        "fuel_mass_t": fm,
        "thrust_kn": 0.0,
        "cost": c,
        "z_com_m": round(float(pos3d[1]), 4),
        "resources": resources if resources is not None else {},
        "fuel_config": fuel_config,
        "control_axis": None,
        "is_cargo_door": False,
        "is_internal": False,
        "shape": "custom_svg",
        "pos3d": [round(float(v), 5) for v in pos3d],
        "rot3d_deg": [round(float(v), 4) for v in rot3d_deg],
        "geom": {
            "side_shapes": [
                {
                    "type": "rect",
                    "x": round(min(xs), 3),
                    "y": round(min(ys), 3),
                    "w": round(max(xs) - min(xs), 3),
                    "h": round(max(ys) - min(ys), 3),
                    "fill": fill_color,
                    "stroke": stroke_color,
                    "stroke_width": 1.0,
                }
            ]
        },
        "paw_tweaks": paw_tweaks or [],
        "why": why,
    }
    if variant_name:
        entry["variant_name"] = variant_name
    return entry


def verify_module_unlocked_and_meshes(bp_path: Path) -> tuple[int, list[str]]:
    """Verify every part in a blueprint JSON is UNLOCKED and has fallback=False."""
    idx = PartConfigIndex.load()
    unlocked = load_save_rd()["unlocked_nodes"]
    spec_json = json.loads(bp_path.read_text(encoding="utf-8"))
    errors: list[str] = []
    count = 0
    for item in spec_json.get("parts", []):
        count += int(item.get("count", 1))
        pn = item.get("part_name")
        sp = idx.resolve(pn)
        if sp is None:
            errors.append(f"Unresolved part: {pn}")
            continue
        if sp["tech_required"] not in unlocked:
            errors.append(f"LOCKED part: {pn} (tech={sp['tech_required']})")
        mesh = build_part_mesh(sp["name"], idx)
        if mesh.get("fallback"):
            errors.append(f"FALLBACK mesh: {pn}")
    return count, errors


if __name__ == "__main__":
    # Quick self-test of quaternion <-> Unity Euler round-trip across all station orientations
    tests = [
        (0, 0, 0), (0, 0, 180), (180, 0, 0), (0, 0, -90), (0, 0, 90),
        (-90, 0, 0), (90, 0, 0), (0, 0, -120), (0, 0, 120),
        (90, 45, 0), (-90, 0, 120), (45, -30, 60), (0, 90, 90),
    ]
    for a in tests:
        for b in [(0, 0, 0), (90, 0, 0), (-90, 0, 0), (0, 0, -120), (0, 0, 120), (0, 0, 90), (0, 0, -90)]:
            p, r = compose_pose((1.0, 2.0, 3.0), list(a), (0.5, -1.2, 0.7), list(b))
    print(f"OK: {len(tests) * 7} rigid-body quaternion/Euler compositions verified to < 1e-5!")
