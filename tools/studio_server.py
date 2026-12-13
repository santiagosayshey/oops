#!/usr/bin/env python3
"""OOPS Craft Studio local HTTP API & static server (stdlib only).

Serves:
  - GET /api/health
  - GET /api/drafts
  - GET /api/draft/<id>
  - GET /api/draft/<id>/svg2d
  - GET /api/crafts
  - GET /api/craft/<editor>/<name>
  - GET /api/mesh/<part_name>
  - GET / (static files from studio/dist/ with SPA fallback)
"""

from __future__ import annotations

import argparse
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import math
import mimetypes
import os
from pathlib import Path
import re
import sys
import tempfile
import threading
import urllib.parse
import urllib.request
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools.blueprint import compute_metrics as compute_blueprint_metrics, render_html as render_blueprint_html
from tools.inspect_craft import _parse_craft_parts, _simulate_stages
from tools.mu_parser import (
    PartConfigIndex,
    build_part_mesh,
    quat_from_axis_angle,
    quat_mul,
    quat_normalize,
    quat_rotate_vec,
    unity_euler_to_three_quat,
    unity_pos_to_three,
    unity_rot_to_three,
)
from tools.parts import (
    RESOURCE_DENSITY,
    SAVE_DIR,
    _extract_subblocks,
    load_part_catalog,
    norm_name,
)

BLUEPRINTS_DIR = ROOT / "docs/blueprints"
SHIPS_DIR = SAVE_DIR / "Ships"
DEFAULT_DIST_DIR = ROOT / "studio/dist"

# Standard Three.js RH quaternion mapping VAB local +Y (nose) -> SPH world -Z (forward)
# and local +Z -> world +Y (dorsal): rotation of -90 deg about X.
Q_SPH_FWD = quat_from_axis_angle((1.0, 0.0, 0.0), -90.0)
# Reversed along SPH axis (local +Y -> +Z aft, local +X -> -X):
Q_SPH_AFT = quat_normalize(quat_mul(quat_from_axis_angle((0.0, 1.0, 0.0), 180.0), Q_SPH_FWD))
Q_IDENTITY = (0.0, 0.0, 0.0, 1.0)


def _q_list(q: tuple[float, float, float, float]) -> list[float]:
    qn = quat_normalize(q)
    return [round(qn[0], 6), round(qn[1], 6), round(qn[2], 6), round(qn[3], 6)]


def _v_list(v: tuple[float, float, float] | list[float]) -> list[float]:
    return [round(float(v[0]), 5), round(float(v[1]), 5), round(float(v[2]), 5)]


def _infer_role(part_name: str, category: str, spec: dict[str, Any] | None, shape: str = "") -> str:
    low = f"{part_name} {shape}".lower()
    cat = (category or "").lower()
    hints = (spec or {}).get("module_hints", {})
    if hints.get("is_wheel") or "gear" in low or "wheel" in low:
        return "gear"
    if hints.get("is_cargo_bay") or "cargobay" in low or "cargo_bay" in low:
        return "cargo_bay"
    if (spec or {}).get("engine") or cat == "engine" or "engine" in low:
        return "engine"
    if "intake" in low or "shock_cone" in low:
        return "intake"
    if hints.get("is_control_surface") or any(k in low for k in ("elevon", "tailfin", "tail_fin", "airbrake", "winglet")):
        return "control_surface"
    if cat in ("fueltank", "propulsion") or any(k in low for k in ("fuselage", "fueltank", "tank", "adapter")):
        return "fuselage"
    if hints.get("is_lifting_surface") or "wing" in low:
        return "wing"
    if hints.get("has_command") or cat == "pods" or "drone" in low or "command" in low or "probe" in low:
        return "command"
    if cat == "science" or any(k in low for k in ("science", "sensor", "goo", "magnetometer", "scansat")):
        return "science"
    if hints.get("has_antenna") or cat == "communication" or "antenna" in low or "comm" in low:
        return "comms"
    if cat == "electrical" or "solar" in low or "battery" in low:
        return "power"
    if "fairing" in low or "decoupler" in low or "heatshield" in low or "chute" in low:
        return "staging"
    return "structure"


def _control_axes_from_draft(axis: str | None) -> dict[str, Any]:
    a = (axis or "").lower()
    return {
        "pitch": a == "pitch",
        "roll": a == "roll",
        "yaw": a == "yaw",
        "brakes": a == "brakes",
        "active": bool(a),
        "primary": a or None,
    }


def _compute_3d_balance(
    parts_3d: list[dict[str, Any]],
    index: PartConfigIndex,
    mode: str,
) -> dict[str, Any]:
    """Compute exact 3D Wet CoM, Dry CoM, CoM shift vector, and estimated 3D CoL."""
    wet_m = 0.0
    dry_m = 0.0
    wx = wy = wz = 0.0
    dx = dy = dz = 0.0
    lift_sum = 0.0
    lx = ly = lz = 0.0

    for p in parts_3d:
        pos = p["pos"]
        rot_raw = p.get("rot", [0.0, 0.0, 0.0, 1.0])
        rot = (float(rot_raw[0]), float(rot_raw[1]), float(rot_raw[2]), float(rot_raw[3]))
        scl_raw = p.get("scale", [1.0, 1.0, 1.0])
        scl = (float(scl_raw[0]), float(scl_raw[1]), float(scl_raw[2]))
        spec = index.resolve(p.get("part_name", ""))

        com_off = (spec or {}).get("com_offset_rh") or (0.0, 0.0, 0.0)
        if com_off[0] or com_off[1] or com_off[2]:
            com_d = quat_rotate_vec(rot, (com_off[0] * scl[0], com_off[1] * scl[1], com_off[2] * scl[2]))
            com_pos = (pos[0] + com_d[0], pos[1] + com_d[1], pos[2] + com_d[2])
        else:
            com_pos = (pos[0], pos[1], pos[2])

        mw = float(p.get("mass_wet", 0.0))
        md = float(p.get("mass_dry", 0.0))
        wet_m += mw
        dry_m += md
        wx += mw * com_pos[0]
        wy += mw * com_pos[1]
        wz += mw * com_pos[2]
        dx += md * com_pos[0]
        dy += md * com_pos[1]
        dz += md * com_pos[2]

        lr = float((spec or {}).get("module_hints", {}).get("lift_rating", 0.0))
        if lr > 0.0:
            col_off = (spec or {}).get("col_offset_rh") or (0.0, 0.0, 0.0)
            if col_off[0] or col_off[1] or col_off[2]:
                col_d = quat_rotate_vec(rot, (col_off[0] * scl[0], col_off[1] * scl[1], col_off[2] * scl[2]))
                col_pos = (pos[0] + col_d[0], pos[1] + col_d[1], pos[2] + col_d[2])
            else:
                col_pos = (pos[0], pos[1], pos[2])
            # Weight aerodynamic surfaces stronger than fuselage body lift for realistic CoL center
            weight = lr * (2.5 if p.get("role") in ("wing", "control_surface") else 0.5)
            lift_sum += weight
            lx += weight * col_pos[0]
            ly += weight * col_pos[1]
            lz += weight * col_pos[2]

    com_wet = [wx / wet_m, wy / wet_m, wz / wet_m] if wet_m > 1e-6 else [0.0, 0.0, 0.0]
    com_dry = [dx / dry_m, dy / dry_m, dz / dry_m] if dry_m > 1e-6 else list(com_wet)
    shift = [com_dry[i] - com_wet[i] for i in range(3)]
    shift_mag_cm = math.sqrt(shift[0] ** 2 + shift[1] ** 2 + shift[2] ** 2) * 100.0
    col_est = [lx / lift_sum, ly / lift_sum, lz / lift_sum] if lift_sum > 1e-6 else None

    static_margin_m: float | None = None
    if col_est is not None:
        if mode == "sph":
            # In Three.js RH SPH frame, -Z is nose and +Z is aft -> positive static margin means CoL behind CoM (+Z)
            static_margin_m = round(col_est[2] - com_wet[2], 3)
        else:
            # In VAB frame, +Y is nose and -Y is tail -> positive stability margin means CoL below CoM (-Y)
            static_margin_m = round(com_wet[1] - col_est[1], 3)

    return {
        "com_wet": _v_list(com_wet),
        "com_dry": _v_list(com_dry),
        "com_shift": _v_list(shift),
        "com_shift_cm": round(shift_mag_cm, 1),
        "col_est": _v_list(col_est) if col_est is not None else None,
        "static_margin_m": static_margin_m,
    }


# ---------------------------------------------------------------------------
# Draft Blueprint 3D Assembler (supports Daedalus 1 + future SPH/VAB drafts)
# ---------------------------------------------------------------------------


def _part_stack_extents(spec: dict[str, Any] | None, mesh: dict[str, Any] | None) -> tuple[float, float]:
    """Return (top_y, bottom_y) along local +Y stack axis from ConfigCache nodes or mesh bounds."""
    nodes = (spec or {}).get("nodes", {})
    top_n = nodes.get("node_stack_top")
    bot_n = nodes.get("node_stack_bottom")
    bmin_y = float(mesh["bounds"]["min"][1]) if mesh else -0.5
    bmax_y = float(mesh["bounds"]["max"][1]) if mesh else 0.5
    top_y = float(top_n["pos"][1]) if top_n else bmax_y
    bot_y = float(bot_n["pos"][1]) if bot_n else bmin_y
    return (top_y, bot_y)


def _assemble_draft_3d(
    draft_spec: dict[str, Any],
    index: PartConfigIndex,
    mesh_getter: Any,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Assemble a declarative blueprint JSON into a cohesive 3D Three.js RH scene."""
    mode = str(draft_spec.get("mode", "sph")).lower()
    dims = draft_spec.get("dimensions", {})
    aero = draft_spec.get("aerodynamics", {})
    raw_parts: list[dict[str, Any]] = draft_spec.get("parts", [])
    y_fuse = float(dims.get("fuselage_z_ref_m", 1.40)) if mode == "sph" else 0.0

    # Identify inline fuselage stack parts (non-internal, non-mirrored stack shapes in forward->aft order)
    inline_shapes = {
        "shock_cone",
        "mk2_adapter",
        "mk2_drone_core",
        "mk2_cargo_bay",
        "mk2_fuselage",
        "wheesley_engine",
        "fuselage",
        "tank",
        "cone",
        "engine",
        "pod",
        "decoupler",
        "adapter",
    }
    inline_items = [
        item
        for item in raw_parts
        if not item.get("is_internal")
        and int(item.get("count", 1)) == 1
        and (item.get("shape", "") in inline_shapes)
        and "pos3d" not in item
    ]

    # Step 1: Snap the inline stack mathematically node-to-node!
    snapped_centers: dict[str, tuple[float, float, float]] = {}  # id -> (z_center, z_front, z_rear) in SPH (-Z fwd)
    snapped_rots: dict[str, tuple[float, float, float, float]] = {}
    cursor_z = 0.0
    bp_x_samples: list[tuple[float, float]] = []  # (blueprint_x_mid, snapped_z_center)

    if mode == "sph" and inline_items:
        # Walk forward -> aft along +Z (nose at smallest Z, tail at largest Z)
        for idx, item in enumerate(inline_items):
            pid = item["id"]
            spec = index.resolve(item.get("part_name") or item["title"])
            mesh = mesh_getter(spec["name"]) if spec else None
            top_y, bot_y = _part_stack_extents(spec, mesh)

            # Determine if adapter is reversed (Mk2 front -> 1.25m rear)
            geom = item.get("geom", {})
            is_aft_adapter = (
                item.get("shape") == "mk2_adapter"
                and float(geom.get("r_front", 0.625)) > float(geom.get("r_rear", 1.25))
            )
            rot_q = Q_SPH_AFT if is_aft_adapter else Q_SPH_FWD

            # Exact signed node-to-node stack snapping in SPH RH frame (-Z forward, +Z aft):
            # - Q_SPH_FWD maps local +Y -> world -Z: z_front = z_c - top_y, z_rear = z_c - bot_y
            #   => z_c = z_front + top_y, z_rear = z_c - bot_y.
            # - Q_SPH_AFT maps local +Y -> world +Z: z_front = z_c + bot_y, z_rear = z_c + top_y
            #   => z_c = z_front - bot_y, z_rear = z_c + top_y.
            z_front = cursor_z
            if is_aft_adapter:
                z_c = z_front - bot_y
                z_rear = z_c + top_y
            else:
                z_c = z_front + top_y
                z_rear = z_c - bot_y

            cursor_z = z_rear
            snapped_centers[pid] = (z_c, z_front, z_rear)
            snapped_rots[pid] = rot_q

            if "x0" in geom and "x1" in geom:
                bp_x_samples.append(((float(geom["x0"]) + float(geom["x1"])) * 0.5, z_c))
            elif "x_com_m" in item:
                bp_x_samples.append((float(item["x_com_m"]), z_c))

        # Recenter the whole inline stack around Z = 0
        all_z_min = min(v[1] for v in snapped_centers.values())
        all_z_max = max(v[2] for v in snapped_centers.values())
        z_mid = (all_z_min + all_z_max) * 0.5
        for pid in list(snapped_centers.keys()):
            zc, zf, zr = snapped_centers[pid]
            snapped_centers[pid] = (zc - z_mid, zf - z_mid, zr - z_mid)
        bp_x_samples = [(bx, sz - z_mid) for bx, sz in bp_x_samples]

    # Build linear mapping from blueprint x_m (nose=0 -> tail=L) to snapped 3D Z (-Z nose -> +Z tail)
    if len(bp_x_samples) >= 2:
        bx0, sz0 = bp_x_samples[0]
        bx1, sz1 = bp_x_samples[-1]
        bp_scale = (sz1 - sz0) / max(1e-5, (bx1 - bx0))
        bp_offset = sz0 - bp_scale * bx0
    else:
        total_len = float(dims.get("length_m", 10.0))
        bp_scale = 1.0
        bp_offset = -total_len * 0.5

    def bp_x_to_z(bx: float) -> float:
        return bp_offset + bp_scale * bx

    # Lookup key anchor stations for Daedalus-style aircraft parts
    cargo_bounds = snapped_centers.get("cargo_bay")
    lf_bounds = snapped_centers.get("lf_fuselage")
    aft_bounds = snapped_centers.get("aft_adapter")
    fwd_bounds = snapped_centers.get("fwd_adapter")

    # Step 2: Place every part (expanding count == 2 mirrored parts into _L / _R instances)
    assembled: list[dict[str, Any]] = []
    placed_by_id: dict[str, dict[str, Any]] = {}
    wing_anchor_port: tuple[tuple[float, float, float], tuple[float, float, float, float]] | None = None

    for item in raw_parts:
        pid = str(item["id"])
        title = str(item["title"])
        spec = index.resolve(item.get("part_name") or title)
        part_name = spec["name"] if spec else (item.get("part_name") or pid)
        mesh = mesh_getter(part_name) if spec else None
        shape = str(item.get("shape", ""))
        geom = item.get("geom", {})
        count = max(1, int(item.get("count", 1)))
        dry_each = float(item.get("dry_mass_t", spec["mass"] if spec else 0.0))
        fuel_each = float(item.get("fuel_mass_t", 0.0))
        wet_each = dry_each + fuel_each
        role = _infer_role(part_name, str(item.get("category", "")), spec, shape=shape)
        ctrl_axes = _control_axes_from_draft(item.get("control_axis"))
        is_internal = bool(item.get("is_internal", False))
        is_cargo_door = bool(item.get("is_cargo_door", False))

        def _emit(
            uid: str,
            pos: tuple[float, float, float],
            rot: tuple[float, float, float, float],
            scale: tuple[float, float, float] = (1.0, 1.0, 1.0),
        ) -> None:
            rec = {
                "uid": uid,
                "spec_id": pid,
                "id": pid,
                "callout": item.get("callout"),
                "part_name": part_name,
                "title": spec["title"] if spec else title,
                "category": item.get("category") or (spec["category"] if spec else "Other"),
                "role": role,
                "pos": _v_list(pos),
                "rot": _q_list(rot),
                "scale": _v_list(scale),
                "mass_wet": round(wet_each, 5),
                "mass_dry": round(dry_each, 5),
                "resources": item.get("resources", {}),
                "fuel_config": item.get("fuel_config", ""),
                "tweaks": item.get("paw_tweaks", []),
                "rationale": item.get("why", ""),
                "symmetry": item.get("symmetry", f"{count}×"),
                "control_axes": ctrl_axes,
                "is_internal": is_internal,
                "is_cargo_door": is_cargo_door,
                "tech_node": item.get("tech_node") or (spec.get("tech_required", "") if spec else ""),
            }
            assembled.append(rec)
            placed_by_id.setdefault(pid, rec)

        # Case 0: Explicit 3D placement override in blueprint JSON (extensible for future drafts)
        if "pos3d" in item:
            base_pos = tuple(float(v) for v in item["pos3d"])
            parent_id = item.get("parent_id")
            if parent_id and parent_id in placed_by_id:
                pp = placed_by_id[parent_id]["pos"]
                base_pos = (base_pos[0] + pp[0], base_pos[1] + pp[1], base_pos[2] + pp[2])
            rdeg = item.get("rot3d_deg", [0.0, 0.0, 0.0])
            rq = tuple(unity_euler_to_three_quat(float(rdeg[0]), float(rdeg[1]), float(rdeg[2])))
            scl = tuple(float(v) for v in item.get("scale3d", [1.0, 1.0, 1.0]))
            if count == 2 and item.get("mirror_x", True):
                _emit(f"{pid}_L", (-abs(base_pos[0]), base_pos[1], base_pos[2]), rq, scl)  # type: ignore[arg-type]
                rq_r = quat_mul(quat_from_axis_angle((0.0, 0.0, 1.0), 180.0), rq)  # type: ignore[arg-type]
                _emit(f"{pid}_R", (abs(base_pos[0]), base_pos[1], base_pos[2]), rq_r, scl)  # type: ignore[arg-type]
            else:
                _emit(pid, base_pos, rq, scl)  # type: ignore[arg-type]
            continue

        # Case 1: Snapped inline fuselage stack part
        if pid in snapped_centers:
            zc, _, _ = snapped_centers[pid]
            _emit(pid, (0.0, y_fuse, zc), snapped_rots[pid])
            continue

        # Case 2: Swept main wings (2x Mirror)
        if shape == "swept_wing":
            z_wing = lf_bounds[0] + 0.12 if lf_bounds else bp_x_to_z(float(item.get("x_com_m", 7.15)))
            x_root = float(geom.get("y_root", 1.22)) - 0.06
            y_wing = y_fuse - 0.04
            # Port (-X) wing: local -X extends outward, local +Y -> -Z (leading edge forward).
            # Add +2 deg dihedral (-2 deg roll around Z on port -> wingtip lifts +Y).
            q_port = quat_mul(quat_from_axis_angle((0.0, 0.0, 1.0), -2.0), Q_SPH_FWD)
            q_stbd = quat_mul(quat_from_axis_angle((0.0, 0.0, 1.0), 182.0), Q_SPH_FWD)
            wing_anchor_port = ((-x_root, y_wing, z_wing), q_port)
            _emit(f"{pid}_L", (-x_root, y_wing, z_wing), q_port)
            _emit(f"{pid}_R", (x_root, y_wing, z_wing), q_stbd)
            continue

        # Case 3: Elevons mounted flush along outer trailing edge of swept wings (2x Mirror)
        if shape == "elevon":
            # sweptWing2 TE connects local (0.0, -0.1875, 0.0) to (-3.75, -2.0625, 0.0) => exact sweep atan(0.5) = 26.565 deg.
            # elevon3 local +X is wider root end, local -X is narrower tip end, local -Y is aft flap.
            sweep_deg = math.degrees(math.atan(0.5))
            x_mid = (float(geom.get("y_root", 2.15)) + float(geom.get("y_tip", 4.65))) * 0.5
            if wing_anchor_port is not None:
                w_pos_l, w_rot_l = wing_anchor_port
                s_mid = max(1.0, min(2.8, x_mid - abs(w_pos_l[0])))
                te_off = quat_rotate_vec(w_rot_l, (-s_mid, -0.1875 - 0.5 * s_mid, 0.0))
                el_pos_l = (w_pos_l[0] + te_off[0], w_pos_l[1] + te_off[1], w_pos_l[2] + te_off[2])
            else:
                z_wing = lf_bounds[0] + 0.12 if lf_bounds else bp_x_to_z(float(item.get("x_com_m", 7.15)))
                el_pos_l = (-x_mid, y_fuse + 0.03, z_wing + 1.30)

            q_port = quat_mul(
                quat_from_axis_angle((0.0, 0.0, 1.0), -2.0),
                quat_mul(quat_from_axis_angle((0.0, 1.0, 0.0), sweep_deg), Q_SPH_FWD),
            )
            # Mirror starboard with 180 deg roll flip so wider root (+X) stays inboard and narrower tip (-X) stays outboard
            q_stbd = quat_mul(
                quat_from_axis_angle((0.0, 0.0, 1.0), 2.0),
                quat_mul(
                    quat_from_axis_angle((0.0, 1.0, 0.0), -sweep_deg),
                    quat_mul(quat_from_axis_angle((0.0, 0.0, 1.0), 180.0), Q_SPH_FWD),
                ),
            )
            _emit(f"{pid}_L", el_pos_l, q_port)
            _emit(f"{pid}_R", (-el_pos_l[0], el_pos_l[1], el_pos_l[2]), q_stbd)
            continue

        # Case 4: Horizontal & Vertical Tail Fins
        if shape == "tail_fin":
            z_tail = aft_bounds[0] + 0.15 if aft_bounds else bp_x_to_z(float(item.get("x_com_m", 9.15)))
            orient = str(geom.get("orientation", "horizontal")).lower()
            if orient == "vertical":
                # tailfin local +X -> world +Y (up), local +Y -> world -Z (leading edge forward)
                q_vert = quat_mul(quat_from_axis_angle((0.0, 0.0, 1.0), 90.0), Q_SPH_FWD)
                _emit(pid, (0.0, y_fuse + 0.58, z_tail), q_vert)
            else:
                # Starboard: local +X -> +X; Port: local +X -> -X (rotated 180 around Z)
                x_root = float(geom.get("y_root", 0.85)) - 0.08
                q_stbd = Q_SPH_FWD
                q_port = quat_mul(quat_from_axis_angle((0.0, 0.0, 1.0), 180.0), Q_SPH_FWD)
                _emit(f"{pid}_L", (-x_root, y_fuse, z_tail), q_port)
                _emit(f"{pid}_R", (x_root, y_fuse, z_tail), q_stbd)
            continue

        # Case 5: Dorsal A.I.R.B.R.A.K.E.S (2x Mirror) — seated forward on lf_fuselage so flap stays clear of Wheesley
        if shape == "airbrake":
            z_ab = (lf_bounds[0] - 0.25) if lf_bounds else bp_x_to_z(float(item.get("x_com_m", 7.90)))
            x_off = float(geom.get("y_offset", 0.64))
            # Mount snugly on dorsal Mk2 shoulder, rolled outward to hug the hull contour
            q_port = quat_mul(quat_from_axis_angle((0.0, 0.0, 1.0), 22.0), Q_SPH_FWD)
            q_stbd = quat_mul(quat_from_axis_angle((0.0, 0.0, 1.0), -22.0), Q_SPH_FWD)
            _emit(f"{pid}_L", (-x_off, y_fuse + 0.54, z_ab), q_port)
            _emit(f"{pid}_R", (x_off, y_fuse + 0.54, z_ab), q_stbd)
            continue

        # Case 6: LY-10 Small Landing Gear (native SPH orientation: identity quat = wheels straight down!)
        if shape == "landing_gear":
            gear_role = str(geom.get("gear_role", "main")).lower()
            tire_drop = abs(float(mesh["bounds"]["min"][1])) if mesh else 1.11
            y_gear = tire_drop
            if gear_role == "nose":
                z_nose = fwd_bounds[0] - 0.08 if fwd_bounds else bp_x_to_z(float(geom.get("x_wheel", 2.55)))
                _emit(pid, (0.0, y_gear, z_nose), Q_IDENTITY)
            else:
                # Seat main gear forward directly under the wing chord so wheel axle (+0.40 m aft of gear origin)
                # sits ~0.30 m aft of real Wet CoM (including Wheesley's -2.30 m CoMOffset).
                z_main = (lf_bounds[0] + 0.22) if lf_bounds else bp_x_to_z(float(geom.get("x_wheel", 7.35)))
                x_track = float(geom.get("y_track", 1.75))
                _emit(f"{pid}_L", (-x_track, y_gear, z_main), Q_IDENTITY)
                _emit(f"{pid}_R", (x_track, y_gear, z_main), Q_IDENTITY)
            continue

        # Case 7: Flush dorsal OX-STAT solar panels (2x Mirror)
        # ReStock solarPanels5 sun-catching face is local -Z; rotate +90 deg about X so local -Z points skyward (+Y),
        # and seat flush on the fixed outer Mk2 chine (|X| ~ 1.15, Y ~ 1.62) clear of opening BayDoorS1/S2.
        if shape == "solar_panel":
            z_sol = cargo_bounds[0] if cargo_bounds else bp_x_to_z(float(item.get("x_com_m", 4.88)))
            x_off = max(1.15, float(geom.get("y_offset", 1.15)))
            q_solar_up = quat_from_axis_angle((1.0, 0.0, 0.0), 90.0)
            q_port = quat_mul(quat_from_axis_angle((0.0, 0.0, 1.0), 22.0), q_solar_up)
            q_stbd = quat_mul(quat_from_axis_angle((0.0, 0.0, 1.0), -22.0), q_solar_up)
            _emit(f"{pid}_L", (-x_off, y_fuse + 0.22, z_sol), q_port)
            _emit(f"{pid}_R", (x_off, y_fuse + 0.22, z_sol), q_stbd)
            continue

        # Case 8: Internal Cargo Bay instruments (neatly laid out inside snapped CRG-04 bay deck)
        if is_internal:
            bp_x = float(geom.get("x", item.get("x_com_m", 4.88)))
            bp_y = float(geom.get("y", 0.0))
            if cargo_bounds:
                bay_z_c, bay_z_f, bay_z_r = cargo_bounds
                # Map blueprint cargo bay x ([3.95..5.825]) cleanly into snapped [bay_z_f+0.22 .. bay_z_r-0.22]
                t_bay = max(0.0, min(1.0, (bp_x - 3.95) / max(0.1, (5.825 - 3.95))))
                z_inst = (bay_z_f + 0.22) + t_bay * max(0.1, (bay_z_r - bay_z_f) - 0.44)
            else:
                z_inst = bp_x_to_z(bp_x)
            # Clamp laterally inside Mk2 cargo bay floor ([-0.58..+0.58] m)
            x_inst = max(-0.56, min(0.56, bp_y * 0.85))
            y_inst = y_fuse - 0.22
            # Compact scaling only if an oversized radial part would clip bay walls visually
            inst_scale = (0.55, 0.55, 0.55) if shape == "science_jr" else (0.78, 0.78, 0.78) if shape in ("exp_storage", "spectro_vario", "comm_16s") else (1.0, 1.0, 1.0)
            _emit(pid, (x_inst, y_inst, z_inst), Q_SPH_FWD, inst_scale)
            continue

        # Default fallback placement for any other part
        z_def = bp_x_to_z(float(item.get("x_com_m", 0.0)))
        if count == 2:
            _emit(f"{pid}_L", (-0.8, y_fuse, z_def), Q_SPH_FWD)
            _emit(f"{pid}_R", (0.8, y_fuse, z_def), Q_SPH_FWD)
        else:
            _emit(pid, (0.0, y_fuse, z_def), Q_SPH_FWD)

    # Combine 2D blueprint metrics with true 3D balance coordinates
    bp_metrics = compute_blueprint_metrics(draft_spec)
    bal_3d = _compute_3d_balance(assembled, index, mode=mode)

    # Anchor blueprint's calibrated aero CoL into the 3D SPH frame if specified in blueprint
    if mode == "sph" and aero.get("col_x_m") is not None:
        col_z_3d = bp_x_to_z(float(aero["col_x_m"]))
        bal_3d["col_est"] = _v_list((0.0, y_fuse, col_z_3d))
        bal_3d["static_margin_m"] = round(col_z_3d - bal_3d["com_wet"][2], 3)

    metrics = {
        "part_count": len(assembled),
        "distinct_parts": len(raw_parts),
        "wet_mass_t": bp_metrics["wet_mass_t"],
        "dry_mass_t": bp_metrics["dry_mass_t"],
        "fuel_mass_t": bp_metrics["fuel_mass_t"],
        "lf_units": bp_metrics["lf_units"],
        "ox_units": bp_metrics["ox_units"],
        "thrust_kn": bp_metrics["thrust_kn"],
        "twr_sl": bp_metrics["twr_sl"],
        "twr_dry": bp_metrics["twr_dry"],
        "total_cost": bp_metrics["total_cost"],
        "com_wet": bal_3d["com_wet"],
        "com_dry": bal_3d["com_dry"],
        "com_shift": bal_3d["com_shift"],
        "com_shift_cm": bal_3d["com_shift_cm"],
        "col_est": bal_3d["col_est"],
        "static_margin_m": bal_3d["static_margin_m"],
    }
    return assembled, metrics


# ---------------------------------------------------------------------------
# Live .craft File Parser & Automated Engineering Diagnostics
# ---------------------------------------------------------------------------


def _safe_int(val: str, default: int = 0) -> int:
    try:
        return int(val.strip())
    except (ValueError, AttributeError):
        return default


def _safe_float(val: str, default: float = 0.0) -> float:
    try:
        return float(val.strip())
    except (ValueError, AttributeError):
        return default


def _parse_vec3_str(val: str, default: tuple[float, float, float] = (0.0, 0.0, 0.0)) -> tuple[float, float, float]:
    toks = [t.strip() for t in val.split(",") if t.strip()]
    if len(toks) < 3:
        return default
    try:
        return (float(toks[0]), float(toks[1]), float(toks[2]))
    except ValueError:
        return default


def _parse_quat_str(val: str, default: tuple[float, float, float, float] = (0.0, 0.0, 0.0, 1.0)) -> tuple[float, float, float, float]:
    toks = [t.strip() for t in val.split(",") if t.strip()]
    if len(toks) < 4:
        return default
    try:
        return (float(toks[0]), float(toks[1]), float(toks[2]), float(toks[3]))
    except ValueError:
        return default


def parse_saved_craft(
    craft_path: Path,
    editor: str,
    index: PartConfigIndex,
    catalog: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    """Live-parse a saved KSP .craft file into 3D Three.js scene + staging + engineering warnings."""
    text = craft_path.read_text(encoding="utf-8", errors="replace").replace("\r\n", "\n")
    header = text.split("\nPART\n", 1)[0]
    m_ship = re.search(r"^\s*ship\s*=\s*(.+)", header, re.M)
    m_type = re.search(r"^\s*type\s*=\s*(\S+)", header, re.M)
    m_ver = re.search(r"^\s*version\s*=\s*(\S+)", header, re.M)
    ship_name = m_ship.group(1).strip() if m_ship else craft_path.stem
    craft_editor = (m_type.group(1).strip().upper() if m_type else editor.upper())
    mode = "sph" if craft_editor == "SPH" else "vab"

    raw_blocks = text.split("\nPART\n")[1:]
    parts_3d: list[dict[str, Any]] = []
    warnings: list[dict[str, Any]] = []

    total_lf = 0.0
    total_ox = 0.0
    total_mp = 0.0
    total_ec = 0.0
    total_thrust_kn = 0.0
    total_cost = 0.0
    total_crew_cap = 0
    total_torque = 0.0
    has_jet = False
    has_rocket = False
    has_external_antenna = False
    crooked_gear_uids: list[str] = []
    ox_tank_uids: list[str] = []

    raw_positions_rh: list[list[float]] = []

    for block in raw_blocks:
        lines = block.splitlines()

        def _field(prefix: str, default: str = "") -> str:
            for ln in lines:
                ls = ln.strip()
                if ls.startswith(prefix):
                    return ls.split("=", 1)[1].strip()
            return default

        uid = _field("part =", "unknown_0")
        base_name = uid.rsplit("_", 1)[0] if "_" in uid else uid
        pos_u = _parse_vec3_str(_field("pos =", "0,0,0"))
        rot_u = _parse_quat_str(_field("rot =", "0,0,0,1"))
        sym_method = _field("symMethod =", "Radial")
        sym_count = sum(1 for ln in lines if ln.strip().startswith("sym ="))
        istg = _safe_int(_field("istg =", "-1"), -1)
        mod_mass = _safe_float(_field("modMass =", "0"), 0.0)
        mod_cost = _safe_float(_field("modCost =", "0"), 0.0)

        pos_rh = unity_pos_to_three(pos_u)
        rot_rh = unity_rot_to_three(rot_u)
        raw_positions_rh.append(pos_rh)

        spec = index.resolve(base_name)
        cat_spec = catalog.get(norm_name(base_name), {})
        part_name = spec["name"] if spec else base_name
        title = spec["title"] if spec else cat_spec.get("title", base_name)
        category = spec["category"] if spec else cat_spec.get("category", "Other")
        hints = (spec or {}).get("module_hints", {})
        role = _infer_role(part_name, category, spec)

        # Resources (actual wet amount vs maxAmount in .craft)
        resources: dict[str, dict[str, float]] = {}
        res_mass = 0.0
        for rblk in _extract_subblocks(block, "RESOURCE"):
            rn = re.search(r"^\s*name\s*=\s*(\S+)", rblk, re.M)
            ra = re.search(r"^\s*amount\s*=\s*([0-9.eE+-]+)", rblk, re.M)
            rm = re.search(r"^\s*maxAmount\s*=\s*([0-9.eE+-]+)", rblk, re.M)
            if rn:
                rname = rn.group(1).strip()
                amt = _safe_float(ra.group(1), 0.0) if ra else 0.0
                max_amt = _safe_float(rm.group(1), amt) if rm else amt
                resources[rname] = {"amount": round(amt, 3), "max": round(max_amt, 3)}
                res_mass += amt * RESOURCE_DENSITY.get(rname, 0.0)
                if rname == "LiquidFuel":
                    total_lf += amt
                elif rname == "Oxidizer":
                    total_ox += amt
                    if amt > 0.1:
                        ox_tank_uids.append(uid)
                elif rname == "MonoPropellant":
                    total_mp += amt
                elif rname == "ElectricCharge":
                    total_ec += amt

        dry_mass = max(0.0, float((spec or {}).get("mass", cat_spec.get("mass", 0.0))) + mod_mass)
        wet_mass = dry_mass + res_mass
        part_cost = float((spec or {}).get("cost", cat_spec.get("cost", 0.0))) + mod_cost
        total_cost += part_cost
        total_crew_cap += int((spec or {}).get("crew_capacity", 0))
        total_torque += float(cat_spec.get("torque", 0.0))

        eng = (spec or {}).get("engine") or cat_spec.get("engine")
        if eng:
            total_thrust_kn += float(eng.get("thrust_vac", 0.0))
            if "has_jet" in eng or "has_rocket" in eng:
                if eng.get("has_jet"):
                    has_jet = True
                if eng.get("has_rocket"):
                    has_rocket = True
            else:
                props = eng.get("propellants", {})
                if "IntakeAir" in props:
                    has_jet = True
                else:
                    has_rocket = True

        if hints.get("antenna_is_external"):
            has_external_antenna = True

        # Extract control surface & landing gear module settings directly from .craft
        control_axes: dict[str, Any] | None = None
        gear_info: dict[str, Any] | None = None
        for mblk in _extract_subblocks(block, "MODULE"):
            mm = re.search(r"^\s*name\s*=\s*(\S+)", mblk, re.M)
            if not mm:
                continue
            mname = mm.group(1).strip()
            if mname in ("ModuleControlSurface", "ModuleAeroSurface"):
                def _mbool(k: str, default: bool) -> bool:
                    mb = re.search(rf"^\s*{k}\s*=\s*(\S+)", mblk, re.M)
                    return (mb.group(1).strip().lower() == "true") if mb else default

                def _mfloat(k: str, default: float) -> float:
                    mf = re.search(rf"^\s*{k}\s*=\s*([0-9.eE+-]+)", mblk, re.M)
                    return _safe_float(mf.group(1), default) if mf else default

                if mname == "ModuleAeroSurface":
                    pitch_on = not _mbool("ignorePitch", True)
                    roll_on = False
                    yaw_on = not _mbool("ignoreYaw", True)
                else:
                    pitch_on = not _mbool("ignorePitch", False)
                    roll_on = not _mbool("ignoreRoll", False)
                    yaw_on = not _mbool("ignoreYaw", False)
                control_axes = {
                    "pitch": pitch_on,
                    "roll": roll_on,
                    "yaw": yaw_on,
                    "brakes": mname == "ModuleAeroSurface",
                    "authority_limiter": round(_mfloat("authorityLimiter", 100.0), 1),
                    "active": pitch_on or roll_on or yaw_on,
                }
            elif mname == "ModuleWheelBase":
                gear_info = gear_info or {
                    "steering_enabled": False,
                    "brakes_pct": 100.0,
                    "friction": None,
                    "gear_tilt_deg": 0.0,
                    "gear_yaw_deg": 0.0,
                }
            elif mname == "ModuleWheelSteering":
                gear_info = gear_info or {
                    "steering_enabled": False,
                    "brakes_pct": 100.0,
                    "friction": None,
                    "gear_tilt_deg": 0.0,
                    "gear_yaw_deg": 0.0,
                }
                ms = re.search(r"^\s*steeringEnabled\s*=\s*(\S+)", mblk, re.M)
                if ms:
                    gear_info["steering_enabled"] = ms.group(1).strip().lower() == "true"
            elif mname == "ModuleWheelBrakes":
                gear_info = gear_info or {
                    "steering_enabled": False,
                    "brakes_pct": 100.0,
                    "friction": None,
                    "gear_tilt_deg": 0.0,
                    "gear_yaw_deg": 0.0,
                }
                mb = re.search(r"^\s*brakeTweakable\s*=\s*([0-9.eE+-]+)", mblk, re.M)
                if mb:
                    gear_info["brakes_pct"] = round(_safe_float(mb.group(1), 100.0), 1)

        if gear_info is not None:
            # Compute signed vertical alignment of wheel/gear local +Y axis against world +Y in Three.js RH
            # (no abs(): inverted gear reports 180 deg!)
            rot_q = (float(rot_rh[0]), float(rot_rh[1]), float(rot_rh[2]), float(rot_rh[3]))
            up_world = quat_rotate_vec(rot_q, (0.0, 1.0, 0.0))
            dot_v = max(-1.0, min(1.0, up_world[1]))
            tilt_deg = round(math.degrees(math.acos(dot_v)), 2)
            # Compute horizontal wheel toe-in/out yaw deviation against SPH runway +-Z axis
            fwd_world = quat_rotate_vec(rot_q, (0.0, 0.0, -1.0))
            horiz = math.hypot(fwd_world[0], fwd_world[2])
            yaw_deg = round(math.degrees(math.atan2(abs(fwd_world[0]), abs(fwd_world[2]))), 2) if horiz > 1e-5 else 0.0
            gear_info["gear_tilt_deg"] = tilt_deg
            gear_info["gear_yaw_deg"] = yaw_deg
            if mode == "sph" and ("gear" in part_name.lower() or "gear" in title.lower()) and (tilt_deg > 1.5 or yaw_deg > 1.5):
                crooked_gear_uids.append(uid)

        sym_label = "1×" if sym_count == 0 else f"{sym_count + 1}× {sym_method}"

        parts_3d.append(
            {
                "uid": uid,
                "id": uid,
                "part_name": part_name,
                "title": title,
                "category": category,
                "role": role,
                "pos": pos_rh,
                "rot": rot_rh,
                "scale": [1.0, 1.0, 1.0],
                "symmetry": sym_label,
                "stage": istg,
                "resources": resources,
                "mass_wet": round(wet_mass, 5),
                "mass_dry": round(dry_mass, 5),
                "control_axes": control_axes,
                "gear_info": gear_info,
                "is_internal": False,
                "is_cargo_door": bool(hints.get("is_cargo_bay", False)),
            }
        )

    # Recenter craft horizontally to X=0, Z=0 and shift Y so lowest part origin sits near ground datum
    raw_offset = [0.0, 0.0, 0.0]
    if parts_3d:
        xs = [p["pos"][0] for p in parts_3d]
        ys = [p["pos"][1] for p in parts_3d]
        zs = [p["pos"][2] for p in parts_3d]
        cx = (min(xs) + max(xs)) * 0.5
        cz = (min(zs) + max(zs)) * 0.5
        min_y = min(ys) - 0.5
        raw_offset = [round(cx, 4), round(min_y, 4), round(cz, 4)]
        for p in parts_3d:
            p["pos"] = _v_list((p["pos"][0] - cx, p["pos"][1] - min_y, p["pos"][2] - cz))

    bal_3d = _compute_3d_balance(parts_3d, index, mode=mode)
    wet_mass_t = round(sum(p["mass_wet"] for p in parts_3d), 4)
    dry_mass_t = round(sum(p["mass_dry"] for p in parts_3d), 4)
    g0 = 9.80665

    # Reuse inspect_craft stage simulation for accurate Δv / TWR / blockers
    stages_out: list[dict[str, Any]] = []
    burn_rows: list[dict[str, Any]] = []
    total_dv_vac = 0.0
    if catalog:
        ic_parts = _parse_craft_parts(text, catalog)
        sim_rows = _simulate_stages(ic_parts, payload_t=0.0)
        burn_rows = [r for r in sim_rows if r["engines"]]
        total_dv_vac = round(sum(r["dv_vac"] for r in burn_rows), 1)
        cum_dv = 0.0
        for idx_r, r in enumerate(burn_rows):
            eng_summary = ", ".join(sorted(set(f"{r['engines'].count(e)}x {e}" for e in r["engines"])))
            stages_out.append(
                {
                    "stage": r["stage"],
                    "wet_mass_t": round(r["m_wet"], 3),
                    "dry_mass_t": round(r["m_dry"], 3),
                    "twr_sl": round(r["twr_sl"], 2),
                    "twr_vac": round(r["twr_vac"], 2),
                    "twr_mun": round(r["twr_mun"], 2),
                    "dv_sl": round(r["dv_sl"], 0),
                    "dv_vac": round(r["dv_vac"], 0),
                    "burn_s": round(r["burn_s"], 1),
                    "torque_knm": round(r.get("torque", 0.0), 1),
                    "engines": eng_summary,
                }
            )
            if mode == "vab":
                if idx_r == 0 and r["twr_sl"] < 1.15:
                    warnings.append(
                        {
                            "severity": "critical",
                            "code": "LOW_PAD_TWR",
                            "message": f"Stage {r['stage']} pad TWR SL is {r['twr_sl']:.2f} (< 1.15 — insufficient liftoff thrust).",
                            "part_uids": [],
                        }
                    )
                if idx_r > 0 and cum_dv < 2400.0 and r["twr_vac"] < 0.85:
                    warnings.append(
                        {
                            "severity": "critical",
                            "code": "LOW_SUSTAINER_TWR",
                            "message": f"Stage {r['stage']} lower-atmosphere TWR Vac is {r['twr_vac']:.2f} (< 0.85 after {cum_dv:.0f} m/s ascent — gravity-turn stall risk).",
                            "part_uids": [],
                        }
                    )
            cum_dv += r["dv_vac"]

    # Automated SPH & general engineering checks
    if crooked_gear_uids:
        warnings.append(
            {
                "severity": "warning",
                "code": "CROOKED_GEAR",
                "message": f"{len(crooked_gear_uids)} landing gear strut(s) tilted or toed > 1.5° off vertical/runway axis — use Rotate Tool + F (Absolute mode) to snap straight.",
                "part_uids": crooked_gear_uids,
            }
        )
    if mode == "sph" and has_jet and not has_rocket and total_ox > 0.1:
        warnings.append(
            {
                "severity": "warning",
                "code": "UNDRAINED_OXIDIZER",
                "message": f"Jet-only SPH craft still carries {total_ox:.0f} units of Oxidizer ({total_ox * 0.005:.2f} t dead weight).",
                "part_uids": ox_tank_uids,
            }
        )
    if total_crew_cap == 0 and not has_external_antenna:
        warnings.append(
            {
                "severity": "warning",
                "code": "MISSING_ANTENNA",
                "message": "No external antenna detected on uncrewed craft (internal 5k probe antenna only).",
                "part_uids": [],
            }
        )
    if mode == "sph" and has_jet and bal_3d["com_shift_cm"] > 35.0:
        warnings.append(
            {
                "severity": "warning",
                "code": "LARGE_COM_SHIFT",
                "message": f"Wet->Dry CoM shifts {bal_3d['com_shift_cm']:.1f} cm (> 35 cm) as fuel burns.",
                "part_uids": [],
            }
        )

    if stages_out and burn_rows:
        s1_thrust_sl = round(burn_rows[0]["twr_sl"] * burn_rows[0]["m_wet"] * g0, 1)
        s1_twr_sl = stages_out[0]["twr_sl"]
        s1_dry_m = burn_rows[0]["m_dry"]
        s1_twr_dry = round(s1_thrust_sl / (s1_dry_m * g0), 2) if s1_dry_m > 0 else 0.0
    else:
        s1_thrust_sl = round(total_thrust_kn, 1)
        s1_twr_sl = round(total_thrust_kn / (wet_mass_t * g0), 2) if wet_mass_t > 0 else 0.0
        s1_twr_dry = round(total_thrust_kn / (dry_mass_t * g0), 2) if dry_mass_t > 0 else 0.0

    metrics = {
        "part_count": len(parts_3d),
        "wet_mass_t": wet_mass_t,
        "dry_mass_t": dry_mass_t,
        "fuel_mass_t": round(max(0.0, wet_mass_t - dry_mass_t), 4),
        "lf_units": round(total_lf, 1),
        "ox_units": round(total_ox, 1),
        "mp_units": round(total_mp, 1),
        "ec_units": round(total_ec, 1),
        "thrust_kn": s1_thrust_sl,
        "twr_sl": s1_twr_sl,
        "twr_dry": s1_twr_dry,
        "total_dv_vac": total_dv_vac,
        "total_cost": int(round(total_cost)),
        "crew_capacity": total_crew_cap,
        "torque_knm": round(total_torque, 2),
        "com_wet": bal_3d["com_wet"],
        "com_dry": bal_3d["com_dry"],
        "com_shift": bal_3d["com_shift"],
        "com_shift_cm": bal_3d["com_shift_cm"],
        "col_est": bal_3d["col_est"],
        "static_margin_m": bal_3d["static_margin_m"],
    }

    return {
        "editor": craft_editor,
        "mode": mode,
        "name": ship_name,
        "filename": craft_path.name,
        "ksp_version": m_ver.group(1).strip() if m_ver else "",
        "mtime": craft_path.stat().st_mtime,
        "raw_pos_offset": raw_offset,
        "parts": parts_3d,
        "stages": stages_out,
        "metrics": metrics,
        "warnings": warnings,
    }


# ---------------------------------------------------------------------------
# Studio Backend State & HTTP Handler
# ---------------------------------------------------------------------------


class StudioState:
    """Shared thread-safe backend state for OOPS Craft Studio."""

    def __init__(self, dist_dir: Path = DEFAULT_DIST_DIR) -> None:
        self.dist_dir = dist_dir
        self.index = PartConfigIndex.load()
        self.catalog = load_part_catalog()
        self._mesh_lock = threading.Lock()
        self._mesh_key_locks: dict[str, threading.Lock] = {}
        self._mesh_cache: dict[str, dict[str, Any]] = {}
        self._svg_lock = threading.Lock()

    def get_mesh(self, part_name_or_title: str) -> dict[str, Any] | None:
        spec = self.index.resolve(part_name_or_title)
        if spec is None:
            return None
        key = norm_name(part_name_or_title)
        canon = norm_name(spec["name"])
        with self._mesh_lock:
            cached = self._mesh_cache.get(canon) or self._mesh_cache.get(key)
            if cached is not None:
                return cached
            key_lock = self._mesh_key_locks.setdefault(canon, threading.Lock())

        with key_lock:
            with self._mesh_lock:
                cached = self._mesh_cache.get(canon) or self._mesh_cache.get(key)
            if cached is not None:
                return cached
            mesh = build_part_mesh(spec["name"], self.index)
            if not mesh.get("fallback", False):
                with self._mesh_lock:
                    self._mesh_cache[canon] = mesh
                    self._mesh_cache[key] = mesh
            return mesh

    def list_drafts(self) -> list[dict[str, Any]]:
        if not BLUEPRINTS_DIR.is_dir():
            return []
        out: list[dict[str, Any]] = []
        for jf in sorted(BLUEPRINTS_DIR.glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True):
            try:
                spec = json.loads(jf.read_text(encoding="utf-8"))
            except Exception:
                continue
            m = compute_blueprint_metrics(spec)
            html_p = jf.with_suffix(".html")
            out.append(
                {
                    "id": spec.get("id") or jf.stem,
                    "name": spec.get("name") or jf.stem,
                    "designation": spec.get("designation", ""),
                    "subtitle": spec.get("subtitle", ""),
                    "mode": str(spec.get("mode", "sph")).lower(),
                    "part_count": m["part_count"],
                    "distinct_parts": m["distinct_entries"],
                    "wet_mass_t": m["wet_mass_t"],
                    "has_svg2d": html_p.is_file(),
                    "mtime": jf.stat().st_mtime,
                }
            )
        return out

    def get_draft(self, draft_id: str) -> dict[str, Any] | None:
        safe_id = re.sub(r"[^a-zA-Z0-9_-]", "", draft_id)
        if not safe_id or safe_id != draft_id:
            return None
        jf = BLUEPRINTS_DIR / f"{safe_id}.json"
        if not jf.is_file():
            return None
        spec = json.loads(jf.read_text(encoding="utf-8"))
        parts_3d, metrics = _assemble_draft_3d(spec, self.index, self.get_mesh)
        return {
            "id": spec.get("id") or safe_id,
            "name": spec.get("name") or safe_id,
            "designation": spec.get("designation", ""),
            "subtitle": spec.get("subtitle", ""),
            "program": spec.get("program", ""),
            "mode": str(spec.get("mode", "sph")).lower(),
            "facility": spec.get("facility", "SPH"),
            "dimensions": spec.get("dimensions", {}),
            "aerodynamics": spec.get("aerodynamics", {}),
            "svg2d_url": f"/api/draft/{safe_id}/svg2d",
            "parts": parts_3d,
            "metrics": metrics,
            "checklist": spec.get("checklist", []),
            "warnings": [],
        }

    def get_draft_svg2d(self, draft_id: str) -> str | None:
        safe_id = re.sub(r"[^a-zA-Z0-9_-]", "", draft_id)
        if not safe_id or safe_id != draft_id:
            return None
        jf = BLUEPRINTS_DIR / f"{safe_id}.json"
        if not jf.is_file():
            return None
        hf = jf.with_suffix(".html")
        with self._svg_lock:
            if not hf.is_file() or hf.stat().st_mtime < jf.stat().st_mtime:
                spec = json.loads(jf.read_text(encoding="utf-8"))
                html_doc = render_blueprint_html(spec)
                tmp_path: Path | None = None
                try:
                    with tempfile.NamedTemporaryFile(
                        mode="w",
                        encoding="utf-8",
                        dir=hf.parent,
                        prefix=f".{safe_id}_",
                        suffix=".html.tmp",
                        delete=False,
                    ) as tf:
                        tmp_path = Path(tf.name)
                        tf.write(html_doc)
                    os.replace(tmp_path, hf)
                except OSError:
                    if tmp_path is not None:
                        try:
                            tmp_path.unlink(missing_ok=True)
                        except OSError:
                            pass
                    raise
                return html_doc
            return hf.read_text(encoding="utf-8")

    def list_crafts(self) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        for editor in ("SPH", "VAB"):
            folder = SHIPS_DIR / editor
            if not folder.is_dir():
                continue
            for cf in folder.glob("*.craft"):
                st = cf.stat()
                out.append(
                    {
                        "editor": editor,
                        "name": cf.stem,
                        "filename": cf.name,
                        "mtime": st.st_mtime,
                        "size_bytes": st.st_size,
                        "is_autosave": cf.name == "Auto-Saved Ship.craft",
                    }
                )
        out.sort(key=lambda r: (r["is_autosave"], -r["mtime"]))
        return out

    def get_craft(self, editor: str, name: str) -> dict[str, Any] | None:
        if "\x00" in editor or "\x00" in name:
            return None
        ed = editor.upper()
        if ed not in ("VAB", "SPH"):
            return None
        trimmed = name.rstrip("/")
        clean = trimmed[:-6] if trimmed.lower().endswith(".craft") else trimmed
        if "/" in clean or "\\" in clean or ".." in clean or not clean:
            return None
        folder = SHIPS_DIR / ed
        if not folder.is_dir():
            return None
        folder_resolved = folder.resolve()
        target = folder / f"{clean}.craft"
        if not target.is_file():
            # Case-insensitive match fallback
            low = f"{clean}.craft".lower()
            matches = [p for p in folder.glob("*.craft") if p.name.lower() == low]
            if not matches:
                return None
            target = matches[0]
        try:
            if not target.resolve().is_relative_to(folder_resolved):
                return None
        except OSError:
            return None
        return parse_saved_craft(target, ed, self.index, self.catalog)

    def health(self) -> dict[str, Any]:
        with self._mesh_lock:
            n_cached = len(self._mesh_cache)
        return {
            "status": "ok",
            "parts_indexed": len(self.index.parts),
            "crafts": len(self.list_crafts()),
            "drafts": len(self.list_drafts()),
            "cached_meshes": n_cached,
        }


_PLACEHOLDER_HTML = """<!doctype html>
<html lang="en">
<head><meta charset="utf-8"><title>OOPS Craft Studio API</title>
<style>body{font-family:ui-monospace,monospace;background:#0b1324;color:#e2e8f0;padding:2rem;line-height:1.6}
a{color:#38bdf8}code{background:#1e293b;padding:2px 6px;border-radius:4px}</style></head>
<body>
<h1>OOPS Craft Studio — Backend Ready</h1>
<p>Frontend bundle not found in <code>studio/dist/</code> yet. Run the Vite dev server or build <code>studio/</code>.</p>
<ul>
  <li><a href="/api/health">/api/health</a></li>
  <li><a href="/api/drafts">/api/drafts</a></li>
  <li><a href="/api/draft/daedalus_1">/api/draft/daedalus_1</a></li>
  <li><a href="/api/draft/daedalus_1/svg2d">/api/draft/daedalus_1/svg2d</a></li>
  <li><a href="/api/crafts">/api/crafts</a></li>
  <li><a href="/api/mesh/mk2DroneCore">/api/mesh/mk2DroneCore</a></li>
</ul>
</body></html>
"""


def _make_handler(state: StudioState) -> type[BaseHTTPRequestHandler]:
    class StudioRequestHandler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"
        timeout = 15

        def log_message(self, format: str, *args: Any) -> None:
            # Keep server stdout concise
            sys.stderr.write(f"[studio] {self.address_string()} - {format % args}\n")

        def _send_cors_headers(self) -> None:
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Access-Control-Allow-Methods", "GET, OPTIONS")
            self.send_header("Access-Control-Allow-Headers", "Content-Type")

        def _send_bytes(
            self,
            body: bytes,
            content_type: str,
            status: int = HTTPStatus.OK,
            cors: bool = False,
            cache_control: str | None = None,
        ) -> None:
            try:
                self.send_response(status)
                self.send_header("Content-Type", content_type)
                self.send_header("Content-Length", str(len(body)))
                if cors:
                    self._send_cors_headers()
                if cache_control:
                    self.send_header("Cache-Control", cache_control)
                self.end_headers()
                self.wfile.write(body)
            except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
                return

        def _send_json(
            self,
            payload: Any,
            status: int = HTTPStatus.OK,
            cache_control: str | None = None,
        ) -> None:
            raw = json.dumps(payload, separators=(",", ":")).encode("utf-8")
            self._send_bytes(
                raw,
                "application/json; charset=utf-8",
                status=status,
                cors=True,
                cache_control=cache_control,
            )

        def do_OPTIONS(self) -> None:
            try:
                self.send_response(HTTPStatus.NO_CONTENT)
                self._send_cors_headers()
                self.send_header("Content-Length", "0")
                self.end_headers()
            except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
                return

        def do_GET(self) -> None:
            try:
                self._handle_get()
            except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
                return
            except Exception as exc:
                sys.stderr.write(f"[studio] internal error handling {self.path}: {exc}\n")
                self._send_json({"error": f"Internal server error: {exc}"}, HTTPStatus.INTERNAL_SERVER_ERROR)

        def _handle_get(self) -> None:
            parsed = urllib.parse.urlsplit(self.path)
            path = parsed.path

            if path == "/api/health":
                self._send_json(state.health())
                return

            if path == "/api/drafts":
                self._send_json({"drafts": state.list_drafts()})
                return

            if path.startswith("/api/draft/"):
                rest = path[len("/api/draft/") :]
                if rest.endswith("/svg2d"):
                    draft_id = urllib.parse.unquote(rest[: -len("/svg2d")])
                    html = state.get_draft_svg2d(draft_id)
                    if html is None:
                        self._send_json({"error": f"Draft '{draft_id}' not found"}, HTTPStatus.NOT_FOUND)
                        return
                    self._send_bytes(html.encode("utf-8"), "text/html; charset=utf-8", cors=True)
                    return
                draft_id = urllib.parse.unquote(rest.rstrip("/"))
                draft = state.get_draft(draft_id)
                if draft is None:
                    self._send_json({"error": f"Draft '{draft_id}' not found"}, HTTPStatus.NOT_FOUND)
                    return
                self._send_json(draft)
                return

            if path == "/api/crafts":
                self._send_json({"crafts": state.list_crafts()})
                return

            if path.startswith("/api/craft/"):
                rest = path[len("/api/craft/") :]
                parts_seg = rest.split("/", 1)
                if len(parts_seg) != 2:
                    self._send_json({"error": "Expected /api/craft/<editor>/<name>"}, HTTPStatus.BAD_REQUEST)
                    return
                editor = urllib.parse.unquote(parts_seg[0])
                name = urllib.parse.unquote(parts_seg[1])
                craft_data = state.get_craft(editor, name)
                if craft_data is None:
                    self._send_json({"error": f"Craft '{editor}/{name}' not found"}, HTTPStatus.NOT_FOUND)
                    return
                self._send_json(craft_data)
                return

            if path.startswith("/api/mesh/"):
                part_key = urllib.parse.unquote(path[len("/api/mesh/") :].rstrip("/"))
                if not part_key:
                    self._send_json({"error": "Missing part name"}, HTTPStatus.BAD_REQUEST)
                    return
                mesh = state.get_mesh(part_key)
                if mesh is None:
                    self._send_json({"error": f"Part '{part_key}' not found"}, HTTPStatus.NOT_FOUND)
                    return
                self._send_json(mesh, cache_control="public, max-age=3600")
                return

            if path.startswith("/api/"):
                self._send_json({"error": f"Unknown API endpoint: {path}"}, HTTPStatus.NOT_FOUND)
                return

            # Static asset serving from studio/dist/
            dist = state.dist_dir.resolve()
            if not dist.is_dir() or not (dist / "index.html").is_file():
                self._send_bytes(_PLACEHOLDER_HTML.encode("utf-8"), "text/html; charset=utf-8")
                return

            rel = urllib.parse.unquote(path).lstrip("/") or "index.html"
            if "\x00" in rel:
                candidate = dist / "index.html"
            else:
                try:
                    candidate = (dist / rel).resolve()
                    if not candidate.is_relative_to(dist) or not candidate.is_file():
                        candidate = dist / "index.html"
                except (ValueError, OSError):
                    candidate = dist / "index.html"
            ctype, _ = mimetypes.guess_type(str(candidate))
            self._send_bytes(candidate.read_bytes(), ctype or "application/octet-stream")

    return StudioRequestHandler


# ---------------------------------------------------------------------------
# Self-Test Runner & CLI
# ---------------------------------------------------------------------------


def run_self_test(dist_dir: Path) -> int:
    """Boot a live ephemeral server and validate every API endpoint and mesh hit rate."""
    state = StudioState(dist_dir=dist_dir)
    server = ThreadingHTTPServer(("127.0.0.1", 0), _make_handler(state))
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{port}"

    def _get_json(ep: str) -> Any:
        with urllib.request.urlopen(f"{base}{ep}", timeout=15) as resp:
            assert resp.status == 200, f"{ep} returned {resp.status}"
            assert resp.headers.get("Access-Control-Allow-Origin") == "*", f"{ep} missing CORS header"
            return json.loads(resp.read().decode("utf-8"))

    errors: list[str] = []
    try:
        health = _get_json("/api/health")
        print(f"[OK] /api/health -> parts_indexed={health['parts_indexed']}, crafts={health['crafts']}, drafts={health['drafts']}")

        drafts_res = _get_json("/api/drafts")
        drafts = drafts_res["drafts"]
        print(f"[OK] /api/drafts -> {len(drafts)} draft(s)")

        # Verify Daedalus 1 full 3D draft + every mesh
        d1 = _get_json("/api/draft/daedalus_1")
        d1_parts = d1["parts"]
        d1_unique = sorted({p["part_name"] for p in d1_parts})
        d1_fallbacks = 0
        for pn in d1_unique:
            m = _get_json(f"/api/mesh/{urllib.parse.quote(pn)}")
            if m["fallback"]:
                d1_fallbacks += 1
                errors.append(f"Daedalus 1 mesh fallback: {pn}")
        print(
            f"[OK] /api/draft/daedalus_1 -> {len(d1_parts)} instances ({len(d1_unique)} unique parts), "
            f"fallbacks={d1_fallbacks}, wet={d1['metrics']['wet_mass_t']:.3f}t, "
            f"CoM_wet={d1['metrics']['com_wet']}, CoL={d1['metrics']['col_est']}, "
            f"margin={d1['metrics']['static_margin_m']}m"
        )

        # Verify 2D SVG HTML route
        with urllib.request.urlopen(f"{base}/api/draft/daedalus_1/svg2d", timeout=15) as resp:
            html_len = len(resp.read())
            assert resp.status == 200 and html_len > 10000
        print(f"[OK] /api/draft/daedalus_1/svg2d -> {html_len:,} bytes HTML")

        # Verify crafts listing + live parsing on real VAB & SPH crafts
        crafts_res = _get_json("/api/crafts")
        crafts = crafts_res["crafts"]
        print(f"[OK] /api/crafts -> {len(crafts)} saved craft(s)")

        test_targets = [
            ("VAB", "Ares 1"),
            ("VAB", "Hestia Expedition 4"),
            ("SPH", "Vigilance 1"),
        ]
        for ed, cname in test_targets:
            ep = f"/api/craft/{ed}/{urllib.parse.quote(cname)}"
            cdata = _get_json(ep)
            cparts = cdata["parts"]
            unique_pn = sorted({p["part_name"] for p in cparts})
            ok_u = 0
            for pn in unique_pn:
                m = _get_json(f"/api/mesh/{urllib.parse.quote(pn)}")
                if not m["fallback"]:
                    ok_u += 1
                else:
                    errors.append(f"{ed}/{cname} mesh fallback: {pn}")
            cm = cdata["metrics"]
            print(
                f"[OK] {ep} -> {len(cparts)} parts ({ok_u}/{len(unique_pn)} unique meshes real), "
                f"wet={cm['wet_mass_t']:.2f}t, dry={cm['dry_mass_t']:.2f}t, "
                f"dV={cm['total_dv_vac']:.0f}m/s, stages={len(cdata['stages'])}, "
                f"warnings={len(cdata['warnings'])}"
            )
    finally:
        server.shutdown()
        server.server_close()

    if errors:
        print(f"SELF-TEST FAILED ({len(errors)} error(s)):")
        for e in errors:
            print(f"  - {e}")
        return 1
    print("SELF-TEST PASSED: 0 errors, 0 mesh fallbacks.")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Run the OOPS Craft Studio local HTTP API & static server.")
    parser.add_argument("--host", default="127.0.0.1", help="Bind host (default: 127.0.0.1)")
    parser.add_argument("--port", type=int, default=8765, help="Bind port (default: 8765)")
    parser.add_argument("--dist", type=Path, default=DEFAULT_DIST_DIR, help="Static UI dist directory")
    parser.add_argument("--self-test", action="store_true", help="Run full API & mesh self-test and exit")
    parser.add_argument("--inspect-draft", default=None, help="Dump assembled 3D part poses for a draft ID")
    args = parser.parse_args()

    if args.self_test:
        return run_self_test(args.dist)

    if args.inspect_draft:
        state = StudioState(dist_dir=args.dist)
        draft = state.get_draft(args.inspect_draft)
        if draft is None:
            print(f"Draft '{args.inspect_draft}' not found", file=sys.stderr)
            return 1
        print(f"=== 3D ASSEMBLY: {draft['name']} ({len(draft['parts'])} instances) ===")
        for p in draft["parts"]:
            print(
                f"  {p['uid']:<20s} {p['part_name']:<28s} pos=({p['pos'][0]:+6.2f},{p['pos'][1]:+6.2f},{p['pos'][2]:+6.2f}) "
                f"scl={p['scale']} role={p['role']}"
            )
        print("METRICS:", json.dumps(draft["metrics"], indent=2))
        return 0

    state = StudioState(dist_dir=args.dist)
    server = ThreadingHTTPServer((args.host, args.port), _make_handler(state))
    h = state.health()
    print(
        f"OOPS Craft Studio listening on http://{args.host}:{args.port} "
        f"(parts={h['parts_indexed']}, crafts={h['crafts']}, drafts={h['drafts']})"
    )
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down OOPS Craft Studio server.")
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
