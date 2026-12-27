#!/usr/bin/env python3
"""OOPS Craft Studio local HTTP API & static server (stdlib only).

Serves:
  - GET /api/health
  - GET /api/drafts
  - GET /api/draft/<id>
  - GET /api/draft/<id>/svg2d
  - GET /api/crafts
  - GET /api/craft/<editor>/<name>
  - GET /api/flights
  - GET /api/flight/<id>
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
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools.aero_sim import build_aero_model, evaluate_aero, get_bodies_payload, sample_atmosphere
from tools.blueprint import compute_metrics as compute_blueprint_metrics, render_html as render_blueprint_html
from tools.inspect_craft import _audit_drill_clearance, _parse_craft_parts, _simulate_stages
from tools.mu_parser import (
    PART_DATABASE,
    PartConfigIndex,
    build_part_mesh,
    build_procedural_fairing,
    compute_instance_visibility,
    mat4_from_trs,
    quat_from_axis_angle,
    quat_mul,
    quat_normalize,
    quat_rotate_vec,
    resolve_part_mu_paths,
    unity_euler_to_three_quat,
    unity_pos_to_three,
    unity_rot_to_three,
)
from tools.parts import (
    MM_CACHE,
    RESOURCE_DENSITY,
    SAVE_DIR,
    _extract_subblocks,
    load_part_catalog,
    norm_name,
)

BLUEPRINTS_DIR = ROOT / "docs/blueprints"
SHIPS_DIR = SAVE_DIR / "Ships"
MISSIONS_DIR = ROOT / "missions"
FLIGHTS_DIR = ROOT / "logs/flights"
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
    resources = (spec or {}).get("resources", {})
    if hints.get("is_wheel") or "gear" in low or "wheel" in low:
        return "gear"
    if hints.get("is_cargo_bay") or "cargobay" in low or "cargo_bay" in low:
        return "cargo_bay"
    if (spec or {}).get("engine") or cat == "engine" or shape in ("engine", "wheesley_engine"):
        return "engine"
    if "IntakeAir" in resources or "intake" in low or "shock_cone" in low:
        return "intake"
    if hints.get("is_control_surface") or any(k in low for k in ("elevon", "tailfin", "tail_fin", "airbrake", "winglet")):
        return "control_surface"
    if hints.get("has_command") or cat == "pods" or "drone" in low or "command" in low or "probe" in low:
        return "command"
    if "heatshield" in low or cat == "thermal" or ("Ablator" in resources and not hints.get("has_command")):
        return "structure"
    if cat in ("fueltank", "propulsion") or any(k in low for k in ("fuselage", "fueltank", "tank", "adapter")):
        return "fuselage"
    if hints.get("is_lifting_surface") or "wing" in low:
        return "wing"
    if cat == "science" or any(k in low for k in ("science", "sensor", "goo", "magnetometer", "scansat")):
        return "science"
    if hints.get("has_antenna") or cat == "communication" or "antenna" in low or "comm" in low:
        return "comms"
    if cat == "electrical" or "solar" in low or "battery" in low:
        return "power"
    if "fairing" in low or "decoupler" in low or "chute" in low:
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
    wing_lift_sum = 0.0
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

        hints = (spec or {}).get("module_hints", {})
        aero_spec = (spec or {}).get("aero") or {}
        lr = float(hints.get("lift_rating", 0.0))
        pn_low = str(p.get("part_name", "")).lower()
        cat_low = str((spec or {}).get("category", "")).lower()
        spec_res = (spec or {}).get("resources") or {}
        is_aero_surface = (
            any(a.get("module") == "ModuleAeroSurface" for a in hints.get("anim_specs", []))
            or "airbrake" in pn_low
        )
        is_blunt_body = (
            "heatshield" in pn_low
            or cat_low == "thermal"
            or ("Ablator" in spec_res and not hints.get("has_command"))
            or (
                hints.get("has_command")
                and not aero_spec.get("use_internal_drag", True)
                and not any(k in pn_low for k in ("cockpit", "mk2", "mk3", "mk4"))
            )
        )
        if lr > 0.0 and not is_aero_surface and not is_blunt_body:
            col_off = (spec or {}).get("col_offset_rh") or (0.0, 0.0, 0.0)
            if col_off[0] or col_off[1] or col_off[2]:
                col_d = quat_rotate_vec(rot, (col_off[0] * scl[0], col_off[1] * scl[1], col_off[2] * scl[2]))
                col_pos = (pos[0] + col_d[0], pos[1] + col_d[1], pos[2] + col_d[2])
            else:
                col_pos = (pos[0], pos[1], pos[2])
            # Weight aerodynamic surfaces stronger than fuselage body lift for realistic CoL center.
            # In SPH mode, project local lift normal (+Z) onto vertical (+Y) so vertical tail fins don't drag pitch CoL aft.
            pitch_factor = 1.0
            if mode == "sph":
                lift_n_world = quat_rotate_vec(rot, (0.0, 0.0, 1.0))
                pitch_factor = abs(lift_n_world[1])
            is_wing_part = p.get("role") in ("wing", "control_surface") or bool(aero_spec.get("use_internal_drag", False))
            weight = lr * (2.5 if is_wing_part else 0.5) * pitch_factor
            if weight > 1e-6:
                lift_sum += weight
                if is_wing_part:
                    wing_lift_sum += lr
                lx += weight * col_pos[0]
                ly += weight * col_pos[1]
                lz += weight * col_pos[2]

    com_wet = [wx / wet_m, wy / wet_m, wz / wet_m] if wet_m > 1e-6 else [0.0, 0.0, 0.0]
    com_dry = [dx / dry_m, dy / dry_m, dz / dry_m] if dry_m > 1e-6 else list(com_wet)
    shift = [com_dry[i] - com_wet[i] for i in range(3)]
    shift_mag_cm = math.sqrt(shift[0] ** 2 + shift[1] ** 2 + shift[2] ** 2) * 100.0
    has_valid_col = lift_sum > 1e-6 and (mode != "vab" or wing_lift_sum >= 0.05)
    col_est = [lx / lift_sum, ly / lift_sum, lz / lift_sum] if has_valid_col else None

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


def _wheel_axle_z_offset(mesh: dict[str, Any] | None) -> float:
    """Return the local RH Z center of the wheel submesh at its deployed base_transform (e.g. +0.3255 m for SmallGearBay)."""
    if not mesh:
        return 0.0
    for sm in mesh.get("submeshes", []):
        if str(sm.get("name", "")).lower() == "wheel":
            pts = sm.get("positions") or []
            if len(pts) < 3:
                continue
            bt = sm.get("base_transform")
            bmat = (
                mat4_from_trs((bt[0], bt[1], bt[2]), (bt[3], bt[4], bt[5], bt[6]), (bt[7], bt[8], bt[9]))
                if bt is not None
                else None
            )
            min_z = float("inf")
            max_z = float("-inf")
            for i in range(0, len(pts), 3):
                vx, vy, vz = pts[i], pts[i + 1], pts[i + 2]
                z = (bmat[2][0] * vx + bmat[2][1] * vy + bmat[2][2] * vz + bmat[2][3]) if bmat is not None else vz
                if z < min_z:
                    min_z = z
                if z > max_z:
                    max_z = z
            if math.isfinite(min_z) and math.isfinite(max_z):
                return (min_z + max_z) * 0.5
    return 0.0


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
        draft_hints = (spec or {}).get("module_hints", {})
        draft_anim_defaults: dict[str, float] = {}
        for aspec in draft_hints.get("anim_specs", []):
            cat = aspec.get("category")
            if cat and cat not in draft_anim_defaults:
                draft_anim_defaults[cat] = float(aspec.get("default_t", 0.0))
        draft_var_name, draft_hidden, draft_visible = compute_instance_visibility(
            spec,
            selected_variant=item.get("variant_name"),
            b9_subtypes=item.get("b9_subtypes"),
        )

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
                "variant_name": draft_var_name,
                "hidden_submeshes": draft_hidden,
                "visible_submeshes": draft_visible,
                "show_shroud": False,
                "show_truss": False,
                "anim_defaults": draft_anim_defaults,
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
                if "rot3d_deg_r" in item:
                    rdeg_r = item["rot3d_deg_r"]
                    rq_r = tuple(unity_euler_to_three_quat(float(rdeg_r[0]), float(rdeg_r[1]), float(rdeg_r[2])))
                else:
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
        if shape in ("landing_gear", "nose_gear", "main_gear"):
            gear_role = (
                "nose" if shape == "nose_gear"
                else "main" if shape == "main_gear"
                else str(geom.get("gear_role", "main")).lower()
            )
            tire_drop = abs(float(mesh["bounds"]["min"][1])) if mesh else 1.11
            wheel_z_off = _wheel_axle_z_offset(mesh)
            y_gear = tire_drop
            if gear_role == "nose":
                z_nose = (
                    (fwd_bounds[0] - 0.08)
                    if fwd_bounds
                    else (bp_x_to_z(float(geom.get("x_wheel", 2.55))) - wheel_z_off)
                )
                _emit(pid, (0.0, y_gear, z_nose), Q_IDENTITY)
            else:
                # Seat main gear forward directly under the wing chord so wheel axle (+0.326 m aft of gear origin)
                # aligns with geom.x_wheel (or sits ~0.30 m aft of real Wet CoM on Daedalus-style Mk2 frames).
                z_main = (
                    (lf_bounds[0] + 0.22)
                    if lf_bounds
                    else (bp_x_to_z(float(geom.get("x_wheel", 7.35))) - wheel_z_off)
                )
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

        # Parse occupied attachment nodes (`attN = <nodeId>,<targetPartUid_...>`)
        attached_nodes: set[str] = set()
        for ln in lines:
            ls = ln.strip()
            if ls.startswith("attN"):
                m_an = re.match(r"^attN\s*=\s*([^,\s]+)\s*,\s*(.+)$", ls)
                if m_an:
                    n_id = m_an.group(1).strip().lower()
                    tgt = m_an.group(2).strip()
                    if tgt and not tgt.startswith(("Null", "-1")):
                        attached_nodes.add(n_id)

        # Extract control surface, landing gear, gimbal, variant, shroud, truss, fairing & anim settings from .craft
        control_axes: dict[str, Any] | None = None
        gear_info: dict[str, Any] | None = None
        gimbal_pct: float | None = None
        selected_variant: str | None = None
        b9_subtypes: dict[str, str] = {}
        dynamic_node_idx: int | None = None
        flag_size: int | None = None
        flag_portrait: bool | None = None
        craft_jettison_mods: list[dict[str, Any]] = []
        truss_show_mesh = True
        truss_any_spawned = False
        procedural_meshes: list[dict[str, Any]] = []
        procedural_animations: list[dict[str, Any]] = []
        anim_defaults: dict[str, float] = {}
        anim_specs: list[dict[str, Any]] = list(hints.get("anim_specs") or [])
        for aspec in anim_specs:
            cat = aspec.get("category")
            if cat and cat not in anim_defaults:
                anim_defaults[cat] = float(aspec.get("default_t", 0.0))

        def _spec_for_mod(mod_names: tuple[str, ...]) -> dict[str, Any] | None:
            for aspec in anim_specs:
                if aspec.get("module") in mod_names:
                    return aspec
            return None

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
                    anim_defaults["brake"] = 1.0 if _mbool("deploy", False) else 0.0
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
                maf = re.search(r"^\s*autoFriction\s*=\s*(\S+)", mblk, re.M)
                mfm = re.search(r"^\s*frictionMultiplier\s*=\s*([0-9.eE+-]+)", mblk, re.M)
                if mfm and (not maf or maf.group(1).strip().lower() != "true"):
                    gear_info["friction"] = round(_safe_float(mfm.group(1), 1.0), 2)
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
            elif mname == "ModuleWheelDeployment":
                aspec = _spec_for_mod((mname,))
                ms = re.search(r"^\s*stateString\s*=\s*(\S+)", mblk, re.M)
                mp = re.search(r"^\s*position\s*=\s*([0-9.eE+-]+)", mblk, re.M)
                if ms:
                    st_low = ms.group(1).strip().lower()
                    if st_low == "deployed":
                        anim_defaults["gear"] = 1.0
                    elif st_low == "retracted":
                        anim_defaults["gear"] = 0.0
                    elif mp:
                        raw_t = max(0.0, min(1.0, _safe_float(mp.group(1), 0.0)))
                        anim_defaults["gear"] = round(1.0 - raw_t, 4) if (aspec and aspec.get("reverse")) else round(raw_t, 4)
                elif mp:
                    raw_t = max(0.0, min(1.0, _safe_float(mp.group(1), 0.0)))
                    anim_defaults["gear"] = round(1.0 - raw_t, 4) if (aspec and aspec.get("reverse")) else round(raw_t, 4)
            elif mname == "ModuleGimbal":
                mgl = re.search(r"^\s*gimbalLimiter\s*=\s*([0-9.eE+-]+)", mblk, re.M)
                mglock = re.search(r"^\s*gimbalLock\s*=\s*(\S+)", mblk, re.M)
                if mglock and mglock.group(1).strip().lower() == "true":
                    gimbal_pct = 0.0
                elif mgl:
                    gimbal_pct = round(_safe_float(mgl.group(1), 100.0), 1)
                elif gimbal_pct is None:
                    gimbal_pct = 100.0
            elif mname == "ModulePartVariants":
                mv = re.search(r"^\s*selectedVariant\s*=\s*(.+)", mblk, re.M)
                if mv:
                    selected_variant = mv.group(1).strip()
            elif mname == "ModuleB9PartSwitch":
                mid = re.search(r"^\s*moduleID\s*=\s*(\S+)", mblk, re.M)
                mst = re.search(r"^\s*currentSubtype\s*=\s*(.+)", mblk, re.M)
                if mid and mst:
                    b9_subtypes[mid.group(1).strip()] = mst.group(1).strip()
            elif mname == "ModuleDynamicNodes":
                mi = re.search(r"^\s*(?:setIndex|NodeSetIdx)\s*=\s*(\d+)", mblk, re.M)
                if mi:
                    dynamic_node_idx = _safe_int(mi.group(1), 0)
            elif mname == "FlagDecalBackground":
                mfs = re.search(r"^\s*flagSize\s*=\s*(\d+)", mblk, re.M)
                mdp = re.search(r"^\s*displayingPortrait\s*=\s*(\S+)", mblk, re.M)
                if mfs:
                    flag_size = _safe_int(mfs.group(1), 0)
                if mdp:
                    flag_portrait = mdp.group(1).strip().lower() == "true"
            elif mname == "RetractableLadder":
                msn = re.search(r"^\s*StateName\s*=\s*(\S+)", mblk, re.M)
                if msn:
                    st_low = msn.group(1).strip().lower()
                    if st_low == "extended":
                        anim_defaults["other"] = 1.0
                    elif st_low == "retracted":
                        anim_defaults["other"] = 0.0
            elif mname == "ModuleJettison":
                mh = re.search(r"^\s*shroudHideOverride\s*=\s*(\S+)", mblk, re.M)
                mj = re.search(r"^\s*isJettisoned\s*=\s*(\S+)", mblk, re.M)
                maj = re.search(r"^\s*activejettisonName\s*=\s*(.+)", mblk, re.M)
                mjn = re.search(r"^\s*jettisonName\s*=\s*(.+)", mblk, re.M)
                craft_jettison_mods.append(
                    {
                        "hide_override": bool(mh and mh.group(1).strip().lower() == "true"),
                        "is_jettisoned": bool(mj and mj.group(1).strip().lower() == "true"),
                        "active_name": maj.group(1).strip() if maj else "",
                        "jettison_name": mjn.group(1).strip() if mjn else "",
                    }
                )
            elif mname == "ModuleStructuralNode":
                msp = re.search(r"^\s*spawnState\s*=\s*(\S+)", mblk, re.M)
                if msp and msp.group(1).strip().lower() == "true":
                    truss_any_spawned = True
            elif mname == "ModuleStructuralNodeToggle":
                msm = re.search(r"^\s*showMesh\s*=\s*(\S+)", mblk, re.M)
                if msm:
                    truss_show_mesh = msm.group(1).strip().lower() == "true"
            elif mname == "ModuleProceduralFairing":
                xsecs: list[tuple[float, float]] = []
                for xblk in _extract_subblocks(mblk, "XSECTION"):
                    mh = re.search(r"^\s*h\s*=\s*([0-9.eE+-]+)", xblk, re.M)
                    mr = re.search(r"^\s*r\s*=\s*([0-9.eE+-]+)", xblk, re.M)
                    if mh and mr:
                        xsecs.append((_safe_float(mh.group(1), 0.0), _safe_float(mr.group(1), 0.0)))
                if len(xsecs) >= 2:
                    mna = re.search(r"^\s*nArcs\s*=\s*(\d+)", mblk, re.M)
                    mic = re.search(r"^\s*isCapped\s*=\s*(\S+)", mblk, re.M)
                    n_arcs_val = _safe_int(mna.group(1), 2) if mna else None
                    is_capped_val = (mic.group(1).strip().lower() == "true") if mic else True
                    pm, pa = build_procedural_fairing(
                        xsecs,
                        hints.get("fairing_cfg"),
                        n_arcs=n_arcs_val,
                        is_capped=is_capped_val,
                    )
                    if pm:
                        procedural_meshes = pm
                        procedural_animations = pa
                        anim_defaults["fairing"] = 0.0
            elif mname in (
                "ModuleDeployableSolarPanel",
                "ModuleDeployableAntenna",
                "ModuleDeployableRadiator",
                "ModuleDeployablePart",
            ):
                mds = re.search(r"^\s*deployState\s*=\s*(\S+)", mblk, re.M)
                mat = re.search(r"^\s*storedAnimationTime\s*=\s*([0-9.eE+-]+)", mblk, re.M)
                aspec = _spec_for_mod((mname,))
                cat = aspec["category"] if aspec else (
                    "solar" if mname == "ModuleDeployableSolarPanel"
                    else "comms" if mname == "ModuleDeployableAntenna"
                    else "thermal" if mname == "ModuleDeployableRadiator"
                    else "science"
                )
                if mds:
                    ds_up = mds.group(1).strip().upper()
                    if ds_up == "EXTENDED":
                        anim_defaults[cat] = 1.0
                    elif ds_up == "RETRACTED":
                        anim_defaults[cat] = 0.0
                    elif mat:
                        raw_t = max(0.0, min(1.0, _safe_float(mat.group(1), 0.0)))
                        anim_defaults[cat] = round(1.0 - raw_t, 4) if (aspec and aspec.get("reverse")) else round(raw_t, 4)
                elif mat:
                    raw_t = max(0.0, min(1.0, _safe_float(mat.group(1), 0.0)))
                    anim_defaults[cat] = round(1.0 - raw_t, 4) if (aspec and aspec.get("reverse")) else round(raw_t, 4)
            elif mname in ("ModuleDeployableCentrifuge", "ModuleDeployableHabitat"):
                aspec = _spec_for_mod((mname,))
                cat = aspec["category"] if aspec else (
                    "centrifuge" if mname == "ModuleDeployableCentrifuge" else "habitat"
                )
                mdep = re.search(r"^\s*Deployed\s*=\s*(\S+)", mblk, re.M)
                if mdep:
                    anim_defaults[cat] = 1.0 if mdep.group(1).strip().lower() == "true" else 0.0
            elif mname in ("ModuleAnimateGeneric", "ModuleAnimationGroup"):
                aspec = _spec_for_mod((mname,))
                if aspec:
                    cat = aspec["category"]
                    mat = re.search(r"^\s*animTime\s*=\s*([0-9.eE+-]+)", mblk, re.M)
                    if mat:
                        raw_t = max(0.0, min(1.0, _safe_float(mat.group(1), 0.0)))
                        anim_defaults[cat] = round(1.0 - raw_t, 4) if aspec.get("reverse") else round(raw_t, 4)
            elif mname in ("SCANsat", "ModuleSCANresourceScanner"):
                msc = re.search(r"^\s*scanning\s*=\s*(\S+)", mblk, re.M)
                if msc:
                    anim_defaults["science"] = 1.0 if msc.group(1).strip().lower() == "true" else 0.0

        # Resolve per-module engine shroud visibility & activejettisonName filtering
        j_mods = hints.get("jettison_modules") or []
        any_shroud_shown = False
        active_jettison_transforms: set[str] = set()
        inactive_jettison_transforms: set[str] = set()
        n_jmods = max(len(craft_jettison_mods), len(j_mods))
        for j_idx in range(n_jmods):
            spec_jm = j_mods[j_idx] if j_idx < len(j_mods) else None
            craft_jm = craft_jettison_mods[j_idx] if j_idx < len(craft_jettison_mods) else None
            bn = (spec_jm.get("bottom_node", "bottom") if spec_jm else "bottom").lower()
            transforms: list[str] = list(spec_jm.get("transforms", [])) if spec_jm else []
            if craft_jm and craft_jm["jettison_name"]:
                for tok in craft_jm["jettison_name"].split(","):
                    t = tok.strip()
                    if t and t not in transforms:
                        transforms.append(t)
            is_mod_hidden = bool(craft_jm and (craft_jm["hide_override"] or craft_jm["is_jettisoned"]))
            is_mod_active = (bn in attached_nodes) and (not is_mod_hidden)
            if is_mod_active:
                any_shroud_shown = True
                active_str = craft_jm["active_name"] if craft_jm else ""
                if active_str:
                    active_toks = [t.strip() for t in active_str.split(",") if t.strip()]
                    active_low_set = {t.lower() for t in active_toks}
                    active_jettison_transforms.update(active_toks)
                    for t in transforms:
                        if t.lower() not in active_low_set:
                            inactive_jettison_transforms.add(t)
                else:
                    active_jettison_transforms.update(transforms)
            else:
                inactive_jettison_transforms.update(transforms)
        show_shroud = any_shroud_shown

        # Resolve per-instance fairing interstage truss visibility (hidden unless interstage nodes are actually used)
        truss_defs = hints.get("truss_nodes") or []
        active_truss_roots: set[str] | None = None
        show_truss = False
        if truss_defs and truss_show_mesh:
            matched_roots: set[str] = set()
            for td in truss_defs:
                anodes = {a.lower() for a in td.get("attach_nodes", [])}
                if anodes & attached_nodes:
                    matched_roots.add(td["root_object"])
            if matched_roots:
                show_truss = True
                active_truss_roots = matched_roots
            elif truss_any_spawned:
                show_truss = True

        variant_name, hidden_submeshes, visible_submeshes = compute_instance_visibility(
            spec,
            selected_variant=selected_variant,
            b9_subtypes=b9_subtypes,
            dynamic_node_idx=dynamic_node_idx,
            show_truss=show_truss,
            active_truss_roots=active_truss_roots,
            flag_size=flag_size,
            flag_portrait=flag_portrait,
        )
        if inactive_jettison_transforms:
            active_jet_low = {t.lower() for t in active_jettison_transforms}
            extra_hidden = {t for t in inactive_jettison_transforms if t.lower() not in active_jet_low}
            if extra_hidden:
                hidden_submeshes = sorted(set(hidden_submeshes) | extra_hidden)
                hidden_low = {h.lower() for h in hidden_submeshes}
                visible_submeshes = sorted(v for v in visible_submeshes if v.lower() not in hidden_low)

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

        # Parse CompoundPart endpoints (strutConnector / fuelLine PARTDATA or cData)
        strut_target_rh: list[float] | None = None
        strut_target_rot_rh: list[float] | None = None
        strut_target_kind: str | None = None
        for pdblk in _extract_subblocks(block, "PARTDATA"):
            m_tgt = re.search(r"^\s*tgt\s*=\s*(\S+)", pdblk, re.M)
            m_ppos = re.search(r"^\s*pos\s*=\s*([^\n]+)", pdblk, re.M)
            if m_tgt and m_ppos:
                tgt_id = m_tgt.group(1).strip()
                if tgt_id and tgt_id not in ("0", "-1", "Null"):
                    local_tgt_u = _parse_vec3_str(m_ppos.group(1), (0.0, 0.0, 0.0))
                    if math.hypot(*local_tgt_u) > 1e-4:
                        rot_off_u = quat_rotate_vec(rot_u, local_tgt_u)
                        world_tgt_u = (
                            pos_u[0] + rot_off_u[0],
                            pos_u[1] + rot_off_u[1],
                            pos_u[2] + rot_off_u[2],
                        )
                        strut_target_rh = unity_pos_to_three(world_tgt_u)
                        strut_target_kind = "fuel_line" if "fuelline" in part_name.lower() else "strut"
                        m_prot = re.search(r"^\s*rot\s*=\s*([^\n]+)", pdblk, re.M)
                        if m_prot:
                            local_trot_u = _parse_quat_str(m_prot.group(1), (0.0, 0.0, 0.0, 1.0))
                            world_trot_u = quat_normalize(quat_mul(rot_u, local_trot_u))
                            strut_target_rot_rh = unity_rot_to_three(world_trot_u)
                        break
        if strut_target_rh is None:
            cdata_raw = _field("cData =", "")
            if cdata_raw:
                m_cpos = re.search(r"pos\s*:\s*([0-9eE.+-]+\s*,\s*[0-9eE.+-]+\s*,\s*[0-9eE.+-]+)", cdata_raw)
                if m_cpos:
                    local_tgt_u = _parse_vec3_str(m_cpos.group(1), (0.0, 0.0, 0.0))
                    if math.hypot(*local_tgt_u) > 1e-4:
                        rot_off_u = quat_rotate_vec(rot_u, local_tgt_u)
                        world_tgt_u = (
                            pos_u[0] + rot_off_u[0],
                            pos_u[1] + rot_off_u[1],
                            pos_u[2] + rot_off_u[2],
                        )
                        strut_target_rh = unity_pos_to_three(world_tgt_u)
                        strut_target_kind = "fuel_line" if "fuelline" in part_name.lower() else "strut"
                        m_crot = re.search(
                            r"rot\s*:\s*([0-9eE.+-]+\s*,\s*[0-9eE.+-]+\s*,\s*[0-9eE.+-]+\s*,\s*[0-9eE.+-]+)",
                            cdata_raw,
                        )
                        if m_crot:
                            local_trot_u = _parse_quat_str(m_crot.group(1), (0.0, 0.0, 0.0, 1.0))
                            world_trot_u = quat_normalize(quat_mul(rot_u, local_trot_u))
                            strut_target_rot_rh = unity_rot_to_three(world_trot_u)

        sym_label = "1×" if sym_count == 0 else f"{sym_count + 1}× {sym_method}"

        part_rec: dict[str, Any] = {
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
            "gimbal_pct": gimbal_pct,
            "is_internal": False,
            "is_cargo_door": bool(hints.get("is_cargo_bay", False)),
            "variant_name": variant_name,
            "hidden_submeshes": hidden_submeshes,
            "visible_submeshes": visible_submeshes,
            "show_shroud": show_shroud,
            "show_truss": show_truss,
            "anim_defaults": anim_defaults,
        }
        if strut_target_rh is not None:
            part_rec["strut_target"] = strut_target_rh
            if strut_target_rot_rh is not None:
                part_rec["strut_target_rot"] = strut_target_rot_rh
            if strut_target_kind is not None:
                part_rec["strut_target_kind"] = strut_target_kind
        if procedural_meshes:
            part_rec["procedural_meshes"] = procedural_meshes
            part_rec["procedural_animations"] = procedural_animations
        parts_3d.append(part_rec)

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
            if p.get("strut_target"):
                st = p["strut_target"]
                p["strut_target"] = _v_list((st[0] - cx, st[1] - min_y, st[2] - cz))

    bal_3d = _compute_3d_balance(parts_3d, index, mode=mode)
    aero_model = build_aero_model(parts_3d, index, mode=mode)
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

        drill_blockers: list[str] = []
        drill_warnings: list[str] = []
        _audit_drill_clearance(ic_parts, drill_blockers, drill_warnings)
        drill_uids = [p["uid"] for p in ic_parts if p["key"] in ("radialdrill", "minidrill")]
        for msg in drill_blockers:
            warnings.append(
                {
                    "severity": "critical",
                    "code": "DRILL_GROUND_CONTACT",
                    "message": msg,
                    "part_uids": drill_uids,
                }
            )
        for msg in drill_warnings:
            warnings.append(
                {
                    "severity": "warning",
                    "code": "DRILL_GROUND_CONTACT",
                    "message": msg,
                    "part_uids": drill_uids,
                }
            )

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
        "aero_model": aero_model,
        "warnings": warnings,
    }


# ---------------------------------------------------------------------------
# Recorded Flight-Data JSONL Parser & Local ENU Projection (Craft Studio V4)
# ---------------------------------------------------------------------------

_FLIGHT_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")


def discover_flight_files(
    *,
    missions_dir: Path | None = None,
    legacy_flights_dir: Path | None = None,
    include_legacy: bool = True,
) -> list[Path]:
    """Discover JSONL telemetry files across `missions/**/logs/*.jsonl` with optional legacy `logs/flights/*.jsonl` fallback."""
    mdir = MISSIONS_DIR if missions_dir is None else Path(missions_dir)
    ldir = FLIGHTS_DIR if legacy_flights_dir is None else Path(legacy_flights_dir)
    found: dict[str, Path] = {}

    if mdir.is_dir():
        mdir_resolved = mdir.resolve()
        for fp in sorted(mdir.rglob("*.jsonl")):
            if not fp.is_file() or fp.parent.name != "logs":
                continue
            try:
                if not fp.resolve().is_relative_to(mdir_resolved):
                    continue
            except OSError:
                continue
            found.setdefault(fp.stem, fp)

    if include_legacy and ldir.is_dir():
        ldir_resolved = ldir.resolve()
        for fp in sorted(ldir.glob("*.jsonl")):
            if not fp.is_file():
                continue
            try:
                if not fp.resolve().is_relative_to(ldir_resolved):
                    continue
            except OSError:
                continue
            found.setdefault(fp.stem, fp)

    return list(found.values())


def find_flight_file(
    flight_id: str,
    *,
    missions_dir: Path | None = None,
    legacy_flights_dir: Path | None = None,
    include_legacy: bool = True,
) -> Path | None:
    """Safely resolve a single flight JSONL path by stem across mission-local logs and optional legacy fallback."""
    if "\x00" in flight_id:
        return None
    trimmed = flight_id.rstrip("/")
    clean = trimmed[:-6] if trimmed.lower().endswith(".jsonl") else trimmed
    if not clean or ".." in clean or "/" in clean or "\\" in clean or not _FLIGHT_ID_RE.match(clean):
        return None
    for fp in discover_flight_files(
        missions_dir=missions_dir,
        legacy_flights_dir=legacy_flights_dir,
        include_legacy=include_legacy,
    ):
        if fp.stem == clean:
            return fp
    return None

_KERBIN_LANDMARKS: tuple[dict[str, Any], ...] = (
    {
        "id": "ksc_runway",
        "type": "runway",
        "name": "KSC Runway 09/27",
        "start_lat": -0.0486,
        "start_lon": -74.7244,
        "end_lat": -0.0486,
        "end_lon": -74.4900,
        "alt_m": 69.0,
        "width_m": 70.0,
        "heading_deg": 90.0,
        "ends": ["09", "27"],
    },
    {
        "id": "island_runway",
        "type": "runway",
        "name": "Island Airfield 09/27",
        "start_lat": -1.5180,
        "start_lon": -72.3000,
        "end_lat": -1.5180,
        "end_lon": -72.1800,
        "alt_m": 133.0,
        "width_m": 60.0,
        "heading_deg": 90.0,
        "ends": ["09", "27"],
    },
    {
        "id": "ksc_pad",
        "type": "pad",
        "name": "KSC Launch Pad",
        "lat": -0.0972,
        "lon": -74.5577,
        "alt_m": 75.0,
        "radius_m": 55.0,
    },
    {
        "id": "desert_runway",
        "type": "runway",
        "name": "Dessert Airfield 18/36",
        "start_lat": -6.5100,
        "start_lon": -143.9500,
        "end_lat": -6.6100,
        "end_lon": -143.9500,
        "alt_m": 822.0,
        "width_m": 60.0,
        "heading_deg": 180.0,
        "ends": ["18", "36"],
    },
)


def _sphere_dist_bearing(
    lat1_deg: float,
    lon1_deg: float,
    lat2_deg: float,
    lon2_deg: float,
    radius_m: float,
) -> tuple[float, float]:
    """Return great-circle (distance_m, initial_bearing_rad) on a sphere of radius_m."""
    phi1 = math.radians(lat1_deg)
    phi2 = math.radians(lat2_deg)
    dphi = phi2 - phi1
    dlam = math.radians(((lon2_deg - lon1_deg + 180.0) % 360.0) - 180.0)
    sin_dphi = math.sin(dphi * 0.5)
    sin_dlam = math.sin(dlam * 0.5)
    a = sin_dphi * sin_dphi + math.cos(phi1) * math.cos(phi2) * sin_dlam * sin_dlam
    c = 2.0 * math.atan2(math.sqrt(max(0.0, a)), math.sqrt(max(0.0, 1.0 - a)))
    dist_m = radius_m * c
    if dist_m <= 1e-6:
        return 0.0, 0.0
    y = math.sin(dlam) * math.cos(phi2)
    x = math.cos(phi1) * math.sin(phi2) - math.sin(phi1) * math.cos(phi2) * math.cos(dlam)
    bearing_rad = math.atan2(y, x)
    return dist_m, bearing_rad


def _latlon_alt_to_local_rh(
    lat_deg: float,
    lon_deg: float,
    alt_m: float,
    origin_lat: float,
    origin_lon: float,
    body_radius_m: float,
) -> tuple[float, float, float]:
    """Project spherical (lat, lon, alt_msl) to Three.js RH local meters (+X East, +Y Up MSL, -Z North).

    Uses azimuthal equidistant great-circle projection horizontally (singularity-free even on
    polar launches) and true MSL altitude on +Y so sea level stays at y=0, runways stay level,
    3-degree aircraft glideslopes stay exact, and rocket gravity turns read cleanly.
    """
    dist_m, brg_rad = _sphere_dist_bearing(origin_lat, origin_lon, lat_deg, lon_deg, body_radius_m)
    x_east = dist_m * math.sin(brg_rad)
    z_south = -dist_m * math.cos(brg_rad)
    return (round(x_east, 2), round(alt_m, 2), round(z_south, 2))


def _num_field(rec: dict[str, Any], key: str, default: float = 0.0) -> float:
    val = rec.get(key, default)
    if val is None:
        return default
    try:
        f = float(val)
        return f if math.isfinite(f) else default
    except (TypeError, ValueError):
        return default


def _int_field(rec: dict[str, Any], key: str, default: int = 0) -> int:
    val = rec.get(key, default)
    if val is None:
        return default
    try:
        return int(round(float(val)))
    except (TypeError, ValueError):
        return default


def parse_flight_jsonl(flight_path: Path, *, include_series: bool = True) -> dict[str, Any]:
    """Parse a recorded flight JSONL into summary metadata, local 3D ENU track, events, and landmarks."""
    flight_id = flight_path.stem
    st = flight_path.stat()
    meta_raw: dict[str, Any] = {}
    raw_samples: list[dict[str, Any]] = []
    raw_events: list[dict[str, Any]] = []

    with flight_path.open("r", encoding="utf-8", errors="replace") as fh:
        for line in fh:
            s = line.strip()
            if not s:
                continue
            try:
                rec = json.loads(s)
            except ValueError:
                continue
            if not isinstance(rec, dict):
                continue
            rtype = rec.get("type")
            if rtype == "meta" and not meta_raw:
                meta_raw = rec
            elif rtype == "sample":
                raw_samples.append(rec)
            elif rtype == "event":
                raw_events.append(rec)

    first_s = raw_samples[0] if raw_samples else {}
    body = str(meta_raw.get("body") or "Kerbin")
    body_radius_m = _num_field(meta_raw, "body_radius_m", 600000.0)
    if body_radius_m <= 1000.0:
        body_radius_m = 600000.0
    origin_lat = _num_field(meta_raw, "origin_lat", _num_field(first_s, "lat", -0.0486))
    origin_lon = _num_field(meta_raw, "origin_lon", _num_field(first_s, "lon", -74.7244))
    origin_alt = _num_field(meta_raw, "origin_alt", _num_field(first_s, "alt", 0.0))
    kind_raw = str(meta_raw.get("kind") or "aircraft").lower()
    kind = "rocket" if kind_raw == "rocket" else "aircraft"
    mission = str(meta_raw.get("mission") or flight_id)
    vessel = str(meta_raw.get("vessel") or mission)
    started_at = str(meta_raw.get("started_at") or "")

    phases: list[str] = []
    phases_seen: set[str] = set()
    max_alt_m = 0.0
    max_spd_ms = 0.0
    cum_dist_m = 0.0
    prev_lat: float | None = None
    prev_lon: float | None = None
    t_first: float | None = None
    t_last: float | None = None

    samples_out: list[dict[str, Any]] = []
    min_x = min_y = min_z = float("inf")
    max_x = max_y = max_z = float("-inf")

    for rec in raw_samples:
        t_val = _num_field(rec, "t", 0.0)
        if t_first is None:
            t_first = t_val
        t_last = t_val
        lat = _num_field(rec, "lat", origin_lat)
        lon = _num_field(rec, "lon", origin_lon)
        alt = _num_field(rec, "alt", origin_alt)
        agl = _num_field(rec, "agl", max(0.0, alt))
        spd = _num_field(rec, "spd", 0.0)
        phase = str(rec.get("phase") or "")
        if phase and phase not in phases_seen:
            phases_seen.add(phase)
            phases.append(phase)
        if alt > max_alt_m:
            max_alt_m = alt
        if spd > max_spd_ms:
            max_spd_ms = spd
        if prev_lat is not None and prev_lon is not None:
            step_m, _ = _sphere_dist_bearing(prev_lat, prev_lon, lat, lon, body_radius_m)
            cum_dist_m += step_m
        prev_lat, prev_lon = lat, lon

        if include_series:
            x, y, z = _latlon_alt_to_local_rh(lat, lon, alt, origin_lat, origin_lon, body_radius_m)
            terrain_y = round(alt - agl, 2)
            if x < min_x:
                min_x = x
            if x > max_x:
                max_x = x
            if y < min_y:
                min_y = y
            if y > max_y:
                max_y = y
            if z < min_z:
                min_z = z
            if z > max_z:
                max_z = z
            samples_out.append(
                {
                    "t": round(t_val, 3),
                    "ut": round(_num_field(rec, "ut", 0.0), 3),
                    "phase": phase,
                    "sit": str(rec.get("sit") or ""),
                    "lat": round(lat, 6),
                    "lon": round(lon, 6),
                    "alt": round(alt, 2),
                    "agl": round(agl, 2),
                    "terrain_y": terrain_y,
                    "x": x,
                    "y": y,
                    "z": z,
                    "dist_km": round(cum_dist_m / 1000.0, 4),
                    "spd": round(spd, 2),
                    "hspd": round(_num_field(rec, "hspd", spd), 2),
                    "vs": round(_num_field(rec, "vs", 0.0), 2),
                    "mach": round(_num_field(rec, "mach", 0.0), 3),
                    "hdg": round(_num_field(rec, "hdg", 0.0), 2),
                    "pitch": round(_num_field(rec, "pitch", 0.0), 2),
                    "roll": round(_num_field(rec, "roll", 0.0), 2),
                    "aoa": round(_num_field(rec, "aoa", 0.0), 2),
                    "q_pa": round(_num_field(rec, "q_pa", 0.0), 1),
                    "thr": round(_num_field(rec, "thr", 0.0), 3),
                    "fuel": round(_num_field(rec, "fuel", 0.0), 2),
                    "warp": max(1, _int_field(rec, "warp", 1)),
                    "biome": str(rec.get("biome") or ""),
                    "gear": bool(rec.get("gear", False)),
                    "ap_km": round(_num_field(rec, "ap_km", 0.0), 3),
                    "pe_km": round(_num_field(rec, "pe_km", 0.0), 3),
                    "stage": _int_field(rec, "stage", 0),
                }
            )

    duration_s = round(max(0.0, (t_last - t_first)) if (t_first is not None and t_last is not None) else 0.0, 2)
    summary = {
        "id": flight_id,
        "mission": mission,
        "vessel": vessel,
        "kind": kind,
        "body": body,
        "started_at": started_at,
        "mtime": st.st_mtime,
        "duration_s": duration_s,
        "sample_count": len(raw_samples),
        "event_count": len(raw_events),
        "max_alt_m": round(max_alt_m, 1),
        "max_spd_ms": round(max_spd_ms, 1),
        "distance_km": round(cum_dist_m / 1000.0, 2),
        "phases": phases,
    }
    if not include_series:
        return summary

    # Project events into local 3D ENU
    events_out: list[dict[str, Any]] = []
    for ev in raw_events:
        t_ev = _num_field(ev, "t", 0.0)
        has_geo = ev.get("lat") is not None and ev.get("lon") is not None
        if has_geo:
            ev_lat = _num_field(ev, "lat", origin_lat)
            ev_lon = _num_field(ev, "lon", origin_lon)
            ev_alt = _num_field(ev, "alt", origin_alt)
            ex, ey, ez = _latlon_alt_to_local_rh(ev_lat, ev_lon, ev_alt, origin_lat, origin_lon, body_radius_m)
            ev_dist_km = 0.0
            if samples_out:
                nearest = min(samples_out, key=lambda s: abs(s["t"] - t_ev))
                ev_dist_km = nearest["dist_km"]
        elif samples_out:
            nearest = min(samples_out, key=lambda s: abs(s["t"] - t_ev))
            ev_lat, ev_lon, ev_alt = nearest["lat"], nearest["lon"], nearest["alt"]
            ex, ey, ez = nearest["x"], nearest["y"], nearest["z"]
            ev_dist_km = nearest["dist_km"]
        else:
            ev_lat, ev_lon, ev_alt = origin_lat, origin_lon, origin_alt
            ex, ey, ez = 0.0, round(origin_alt, 2), 0.0
            ev_dist_km = 0.0

        label_str = str(ev.get("label") or "Event")
        cat_raw = ev.get("category")
        if isinstance(cat_raw, str) and cat_raw.strip():
            ev_category = cat_raw.strip().lower()
        else:
            ev_category = "biome" if label_str.startswith("Biome:") else "behavior"

        events_out.append(
            {
                "t": round(t_ev, 3),
                "ut": round(_num_field(ev, "ut", 0.0), 3),
                "phase": str(ev.get("phase") or ""),
                "label": label_str,
                "category": ev_category,
                "lat": round(ev_lat, 6),
                "lon": round(ev_lon, 6),
                "alt": round(ev_alt, 2),
                "x": ex,
                "y": ey,
                "z": ez,
                "dist_km": ev_dist_km,
            }
        )

    if not samples_out:
        min_x = max_x = 0.0
        min_y = max_y = round(origin_alt, 2)
        min_z = max_z = 0.0

    span_x = max_x - min_x
    span_y = max_y - min_y
    span_z = max_z - min_z
    horiz_span = math.hypot(span_x, span_z)
    bounds = {
        "min": [round(min_x, 2), round(min_y, 2), round(min_z, 2)],
        "max": [round(max_x, 2), round(max_y, 2), round(max_z, 2)],
        "center": [
            round((min_x + max_x) * 0.5, 2),
            round((min_y + max_y) * 0.5, 2),
            round((min_z + max_z) * 0.5, 2),
        ],
        "span_m": round(max(span_x, span_y, span_z, 100.0), 2),
        "horiz_span_m": round(max(horiz_span, 100.0), 2),
    }

    # Include nearby Kerbin runways / launch pad in local ENU coordinates
    landmarks_out: list[dict[str, Any]] = []
    if body.lower() == "kerbin":
        cx = (min_x + max_x) * 0.5
        cz = (min_z + max_z) * 0.5
        max_range_m = max(65000.0, horiz_span * 0.85 + 45000.0)

        def _check_visited(lx: float, lz: float, alt_m: float) -> bool:
            for smp in samples_out:
                d_h = math.hypot(smp["x"] - lx, smp["z"] - lz)
                if (d_h <= 6000.0 and smp["y"] <= alt_m + 1200.0) or (
                    d_h <= 2500.0 and smp["y"] <= alt_m + 2500.0
                ):
                    return True
            return False

        for lm in _KERBIN_LANDMARKS:
            if lm["type"] == "runway":
                sx, sy, sz = _latlon_alt_to_local_rh(
                    lm["start_lat"], lm["start_lon"], lm["alt_m"], origin_lat, origin_lon, body_radius_m
                )
                ex, ey, ez = _latlon_alt_to_local_rh(
                    lm["end_lat"], lm["end_lon"], lm["alt_m"], origin_lat, origin_lon, body_radius_m
                )
                mx, my, mz = round((sx + ex) * 0.5, 2), round((sy + ey) * 0.5, 2), round((sz + ez) * 0.5, 2)
                if math.hypot(mx - cx, mz - cz) > max_range_m:
                    continue
                length_m = round(math.hypot(ex - sx, ez - sz), 1)
                visited = _check_visited(mx, mz, lm["alt_m"])
                approaching = kind == "aircraft" and visited
                default_visible = visited and (kind == "aircraft")
                landmarks_out.append(
                    {
                        "id": lm["id"],
                        "type": "runway",
                        "name": lm["name"],
                        "start": [sx, sy, sz],
                        "end": [ex, ey, ez],
                        "pos": [mx, my, mz],
                        "width_m": lm["width_m"],
                        "length_m": length_m,
                        "heading_deg": lm["heading_deg"],
                        "ends": lm["ends"],
                        "glideslope_deg": 3.0,
                        "approaching": approaching,
                        "visited": visited,
                        "default_visible": default_visible,
                    }
                )
            elif lm["type"] == "pad":
                px, py, pz = _latlon_alt_to_local_rh(
                    lm["lat"], lm["lon"], lm["alt_m"], origin_lat, origin_lon, body_radius_m
                )
                if math.hypot(px - cx, pz - cz) > max_range_m:
                    continue
                visited = _check_visited(px, pz, lm["alt_m"])
                default_visible = visited and (kind == "rocket")
                landmarks_out.append(
                    {
                        "id": lm["id"],
                        "type": "pad",
                        "name": lm["name"],
                        "pos": [px, py, pz],
                        "radius_m": lm["radius_m"],
                        "visited": visited,
                        "default_visible": default_visible,
                    }
                )

    meta_out = {
        "version": int(meta_raw.get("version") or 1),
        "mission": mission,
        "vessel": vessel,
        "kind": kind,
        "body": body,
        "body_radius_m": body_radius_m,
        "started_at": started_at,
        "origin_lat": round(origin_lat, 6),
        "origin_lon": round(origin_lon, 6),
        "origin_alt": round(origin_alt, 2),
    }
    return {
        "id": flight_id,
        "meta": meta_out,
        "summary": summary,
        "bounds": bounds,
        "landmarks": landmarks_out,
        "samples": samples_out,
        "events": events_out,
    }


# ---------------------------------------------------------------------------
# Studio Backend State & HTTP Handler
# ---------------------------------------------------------------------------


def _safe_mtime(path: Path) -> float | None:
    try:
        return path.stat().st_mtime
    except OSError:
        return None


class StudioState:
    """Shared thread-safe backend state for OOPS Craft Studio."""

    def __init__(self, dist_dir: Path = DEFAULT_DIST_DIR) -> None:
        self.dist_dir = dist_dir
        self._reload_lock = threading.RLock()
        self._mm_mtime: float | None = _safe_mtime(MM_CACHE)
        self._pdb_mtime: float | None = _safe_mtime(PART_DATABASE)
        self.index = PartConfigIndex.load()
        self.catalog = load_part_catalog()
        self._mesh_lock = threading.Lock()
        self._mesh_key_locks: dict[str, threading.Lock] = {}
        self._mesh_cache: dict[str, tuple[tuple[tuple[str, float | None], ...], dict[str, Any]]] = {}
        self._svg_lock = threading.Lock()
        self._flight_lock = threading.Lock()
        self._flight_summary_cache: dict[Path, tuple[float, int, dict[str, Any]]] = {}

    def refresh_if_stale(self) -> bool:
        """Reload part index, catalog, and clear mesh cache if KSP caches changed on disk."""
        mm_mtime = _safe_mtime(MM_CACHE)
        pdb_mtime = _safe_mtime(PART_DATABASE)
        if mm_mtime == self._mm_mtime and pdb_mtime == self._pdb_mtime:
            return False

        with self._reload_lock:
            mm_mtime = _safe_mtime(MM_CACHE)
            pdb_mtime = _safe_mtime(PART_DATABASE)
            if mm_mtime == self._mm_mtime and pdb_mtime == self._pdb_mtime:
                return False
            mm_changed = mm_mtime != self._mm_mtime
            force_catalog = (
                mm_changed
                and mm_mtime is not None
                and self._mm_mtime is not None
                and abs(mm_mtime - self._mm_mtime) < 1.0
            )
            new_index = PartConfigIndex.load()
            new_catalog = load_part_catalog(force_rebuild=force_catalog)
            self.index = new_index
            self.catalog = new_catalog
            self._mm_mtime = mm_mtime
            self._pdb_mtime = pdb_mtime
            with self._mesh_lock:
                self._mesh_cache.clear()
            return True

    @staticmethod
    def _part_mu_mtimes(spec: dict[str, Any]) -> tuple[tuple[str, float | None], ...]:
        paths = resolve_part_mu_paths(spec)
        return tuple((str(p), _safe_mtime(p)) for p in paths)

    def get_mesh(self, part_name_or_title: str) -> dict[str, Any] | None:
        self.refresh_if_stale()
        index = self.index
        spec = index.resolve(part_name_or_title)
        if spec is None:
            return None
        key = norm_name(part_name_or_title)
        canon = norm_name(spec["name"])
        mu_mtimes = self._part_mu_mtimes(spec)
        with self._mesh_lock:
            entry = self._mesh_cache.get(canon) or self._mesh_cache.get(key)
            if entry is not None and entry[0] == mu_mtimes:
                return entry[1]
            key_lock = self._mesh_key_locks.setdefault(canon, threading.Lock())

        with key_lock:
            with self._mesh_lock:
                entry = self._mesh_cache.get(canon) or self._mesh_cache.get(key)
            if entry is not None and entry[0] == mu_mtimes:
                return entry[1]
            mu_mtimes = self._part_mu_mtimes(spec)
            mesh = build_part_mesh(spec["name"], index)
            if not mesh.get("fallback", False):
                with self._mesh_lock:
                    if self.index is index:
                        self._mesh_cache[canon] = (mu_mtimes, mesh)
                        self._mesh_cache[key] = (mu_mtimes, mesh)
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
            jf = BLUEPRINTS_DIR / "archive" / f"{safe_id}.json"
        if not jf.is_file():
            return None
        self.refresh_if_stale()
        index = self.index
        spec = json.loads(jf.read_text(encoding="utf-8"))
        mode = str(spec.get("mode", "sph")).lower()
        parts_3d, metrics = _assemble_draft_3d(spec, index, self.get_mesh)
        aero_model = build_aero_model(parts_3d, index, mode=mode)
        return {
            "id": spec.get("id") or safe_id,
            "name": spec.get("name") or safe_id,
            "designation": spec.get("designation", ""),
            "subtitle": spec.get("subtitle", ""),
            "program": spec.get("program", ""),
            "mode": mode,
            "facility": spec.get("facility", "SPH"),
            "dimensions": spec.get("dimensions", {}),
            "aerodynamics": spec.get("aerodynamics", {}),
            "svg2d_url": f"/api/draft/{safe_id}/svg2d",
            "parts": parts_3d,
            "metrics": metrics,
            "aero_model": aero_model,
            "checklist": spec.get("checklist", []),
            "warnings": [],
        }

    def get_draft_svg2d(self, draft_id: str) -> str | None:
        safe_id = re.sub(r"[^a-zA-Z0-9_-]", "", draft_id)
        if not safe_id or safe_id != draft_id:
            return None
        jf = BLUEPRINTS_DIR / f"{safe_id}.json"
        if not jf.is_file():
            jf = BLUEPRINTS_DIR / "archive" / f"{safe_id}.json"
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
        self.refresh_if_stale()
        return parse_saved_craft(target, ed, self.index, self.catalog)

    def list_flights(self) -> list[dict[str, Any]]:
        files = discover_flight_files()
        seen = set(files)
        with self._flight_lock:
            for stale in list(self._flight_summary_cache):
                if stale not in seen:
                    self._flight_summary_cache.pop(stale, None)

        out: list[dict[str, Any]] = []
        for fp in files:
            try:
                st = fp.stat()
            except OSError:
                continue
            cached_summary: dict[str, Any] | None = None
            with self._flight_lock:
                cached = self._flight_summary_cache.get(fp)
                if cached is not None and cached[0] == st.st_mtime and cached[1] == st.st_size:
                    cached_summary = cached[2]
            if cached_summary is not None:
                out.append(cached_summary)
                continue
            try:
                summary = parse_flight_jsonl(fp, include_series=False)
            except OSError:
                continue
            with self._flight_lock:
                self._flight_summary_cache[fp] = (st.st_mtime, st.st_size, summary)
            out.append(summary)

        out.sort(key=lambda r: (r.get("started_at") or "", r.get("mtime", 0.0)), reverse=True)
        return out

    def get_flight(self, flight_id: str) -> dict[str, Any] | None:
        target = find_flight_file(flight_id)
        if target is None:
            return None
        return parse_flight_jsonl(target, include_series=True)

    def health(self) -> dict[str, Any]:
        self.refresh_if_stale()
        with self._mesh_lock:
            n_cached = len(self._mesh_cache)
        return {
            "status": "ok",
            "parts_indexed": len(self.index.parts),
            "crafts": len(self.list_crafts()),
            "drafts": len(self.list_drafts()),
            "flights": len(self.list_flights()),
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


def _make_handler(state: StudioState, *, quiet_ok: bool = False) -> type[BaseHTTPRequestHandler]:
    class StudioRequestHandler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"
        timeout = 15

        def log_request(self, code: int | str = "-", size: int | str = "-") -> None:
            status = code.value if isinstance(code, HTTPStatus) else code
            if quiet_ok and str(status) == "200":
                return
            super().log_request(code, size)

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

            if path == "/api/aero/bodies":
                self._send_json(get_bodies_payload(), cache_control="public, max-age=3600")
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

            if path == "/api/flights":
                self._send_json({"flights": state.list_flights()})
                return

            if path.startswith("/api/flight/"):
                flight_id = urllib.parse.unquote(path[len("/api/flight/") :].rstrip("/"))
                if not flight_id:
                    self._send_json({"error": "Missing flight id"}, HTTPStatus.BAD_REQUEST)
                    return
                flight_data = state.get_flight(flight_id)
                if flight_data is None:
                    self._send_json({"error": f"Flight '{flight_id}' not found"}, HTTPStatus.NOT_FOUND)
                    return
                self._send_json(flight_data)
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
                self._send_json(mesh, cache_control="no-cache")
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
    server = ThreadingHTTPServer(("127.0.0.1", 0), _make_handler(state, quiet_ok=True))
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

        bodies_res = _get_json("/api/aero/bodies")
        body_ids = sorted(bodies_res.get("bodies", {}).keys())
        for req_b in ("kerbin", "laythe", "duna", "eve", "tekto"):
            if req_b not in body_ids:
                errors.append(f"/api/aero/bodies missing body '{req_b}'")
        tekto_sl = sample_atmosphere("tekto", 0.0)
        if abs(tekto_sl["gravity_ms2"] - 2.4546) > 1e-4 or abs(tekto_sl["pressure_kpa"] - 124.63) > 1e-2:
            errors.append(f"Tekto SL gravity/pressure mismatch: {tekto_sl}")
        if not (4.62 <= tekto_sl["density_kgm3"] <= 4.65):
            errors.append(f"Tekto SL density {tekto_sl['density_kgm3']} outside [4.62, 4.65]")
        eve_sl = sample_atmosphere("eve", 0.0)
        if not (6.40 <= eve_sl["density_kgm3"] <= 6.45):
            errors.append(f"Eve SL density {eve_sl['density_kgm3']} outside [6.40, 6.45]")
        print(
            f"[OK] /api/aero/bodies -> bodies={body_ids}, curves={len(bodies_res.get('curves', {}))}, "
            f"Tekto(g={tekto_sl['gravity_ms2']}, p0={tekto_sl['pressure_kpa']:.2f}kPa, rho0={tekto_sl['density_kgm3']:.3f}), "
            f"Eve(rho0={eve_sl['density_kgm3']:.3f})"
        )

        drafts_res = _get_json("/api/drafts")
        drafts = drafts_res["drafts"]
        print(f"[OK] /api/drafts -> {len(drafts)} draft(s)")

        # Verify Daedalus 1 full 3D draft + every mesh + V2 animations + V3 Wind Tunnel aero
        d1 = _get_json("/api/draft/daedalus_1")
        d1_parts = d1["parts"]
        d1_unique = sorted({p["part_name"] for p in d1_parts})
        d1_fallbacks = 0
        d1_anims: dict[str, list[str]] = {}
        for pn in d1_unique:
            m = _get_json(f"/api/mesh/{urllib.parse.quote(pn)}")
            if m["fallback"]:
                d1_fallbacks += 1
                errors.append(f"Daedalus 1 mesh fallback: {pn}")
            if m.get("animations"):
                d1_anims[pn] = [a["category"] for a in m["animations"]]
        for req_pn, req_cat in (("mk2CargoBayS", "bay"), ("airbrake1", "brake"), ("SmallGearBay", "gear")):
            if req_cat not in d1_anims.get(req_pn, []):
                errors.append(f"Daedalus 1 missing expected '{req_cat}' animation on {req_pn}")
        # Verify landing gear & landing leg volumetric light Flare submeshes are filtered out
        for gear_pn in (
            "SmallGearBay",
            "GearSmall",
            "GearMedium",
            "GearLarge",
            "GearFixed",
            "GearFree",
            "landingLeg1",
            "landingLeg1-2",
            "miniLandingLeg",
        ):
            gm = _get_json(f"/api/mesh/{urllib.parse.quote(gear_pn)}?v=9")
            if gm["fallback"]:
                errors.append(f"Landing gear/leg mesh fallback: {gear_pn}")
            flare_subs = [s["name"] for s in gm["submeshes"] if "flare" in s["name"].lower()]
            if flare_subs:
                errors.append(f"{gear_pn} still contains Flare submesh(es): {flare_subs}")
        # Verify CompoundPart (strutConnector / fuelLine) baked floating line & target meshes are filtered out
        for cp_pn, bad_toks in (
            ("strutConnector", ("strut_metal", "strut_white", "strut_target")),
            ("fuelLine", ("line_yellow", "pipe_target")),
        ):
            cm = _get_json(f"/api/mesh/{urllib.parse.quote(cp_pn)}?v=11")
            if cm["fallback"]:
                errors.append(f"CompoundPart mesh fallback: {cp_pn}")
            bad_subs = [
                s["name"] for s in cm["submeshes"] if any(tok in s["name"].lower() for tok in bad_toks)
            ]
            if bad_subs:
                errors.append(f"{cp_pn} still contains floating baked submesh(es): {bad_subs}")
            max_abs = max(
                max(abs(v) for v in cm["bounds"]["min"]),
                max(abs(v) for v in cm["bounds"]["max"]),
            )
            if max_abs > 0.30:
                errors.append(f"{cp_pn} anchor bounds exceed 0.30 m from origin: {cm['bounds']}")
        print(
            f"[OK] /api/draft/daedalus_1 -> {len(d1_parts)} instances ({len(d1_unique)} unique parts), "
            f"fallbacks={d1_fallbacks}, anim_parts={len(d1_anims)}, wet={d1['metrics']['wet_mass_t']:.3f}t, "
            f"CoM_wet={d1['metrics']['com_wet']}, CoL={d1['metrics']['col_est']}, "
            f"margin={d1['metrics']['static_margin_m']}m"
        )

        # Verify Viper F-16 full 3D draft + meshes
        v16 = _get_json("/api/draft/viper_f16")
        v16_parts = v16["parts"]
        v16_unique = sorted({p["part_name"] for p in v16_parts})
        v16_fallbacks = 0
        for pn in v16_unique:
            m = _get_json(f"/api/mesh/{urllib.parse.quote(pn)}")
            if m["fallback"]:
                v16_fallbacks += 1
                errors.append(f"Viper F-16 mesh fallback: {pn}")
        print(
            f"[OK] /api/draft/viper_f16 -> {len(v16_parts)} instances ({len(v16_unique)} unique parts), "
            f"fallbacks={v16_fallbacks}, wet={v16['metrics']['wet_mass_t']:.3f}t, "
            f"CoM_wet={v16['metrics']['com_wet']}, CoL={v16['metrics']['col_est']}, "
            f"margin={v16['metrics']['static_margin_m']}m"
        )

        # Verify SSPXr 3.75m B9PartSwitch outer-wall visibility and ModuleB9DisableTransform filtering
        sspx_outer_checks = (
            ("sspx-adapter-25-375-1", ("375AdapterTall",), ("EndcapInsulated", "EndcapInsulatedBare")),
            ("sspx-tube-375-1", ("CrewTubeLarge",), ()),
            ("sspx-tube-375-2", ("CrewTubeMed",), ()),
            ("sspx-greenhouse-375-1", ("375mGreenhouse", "CommonHatchOblong", "GreenhousePlants"), ()),
            ("sspx-habitation-375-1", ("375HabLong", "CommonHatchOblong"), ()),
            ("sspx-core-375-1", ("375Control",), ()),
        )
        for spn, req_visible, req_hidden in sspx_outer_checks:
            sm_data = _get_json(f"/api/mesh/{urllib.parse.quote(spn)}?v=11")
            if sm_data["fallback"]:
                errors.append(f"SSPXr mesh fallback: {spn}")
                continue
            by_name = {s["name"]: s for s in sm_data["submeshes"]}
            for rname in req_visible:
                sub = by_name.get(rname)
                if not sub or not sub.get("default_visible") or len(sub.get("indices", [])) < 3:
                    errors.append(f"{spn} missing visible outer-wall submesh '{rname}'")
            for hname in req_hidden:
                sub = by_name.get(hname)
                if sub and sub.get("default_visible"):
                    errors.append(f"{spn} disabled transform '{hname}' should not be default_visible")
        print(f"[OK] SSPXr 3.75m B9PartSwitch outer-wall & DisableTransform checks ({len(sspx_outer_checks)}/6 parts)")

        # Verify Thermal Control Systems (ModuleDeployableRadiator) & SSPXr centrifuge/habitat deploy animations
        deploy_anim_checks = (
            ("foldingRadSmall", "thermal"),
            ("foldingRadMed", "thermal"),
            ("foldingRadLarge", "thermal"),
            ("radiator-universal-2", "thermal"),
            ("sspx-expandable-centrifuge-375-1", "centrifuge"),
            ("sspx-expandable-centrifuge-375-2", "centrifuge"),
            ("sspx-inflatable-centrifuge-25-1", "centrifuge"),
            ("sspx-inflatable-centrifuge-125-2", "centrifuge"),
        )
        for apn, want_cat in deploy_anim_checks:
            am_data = _get_json(f"/api/mesh/{urllib.parse.quote(apn)}?v=11")
            if am_data["fallback"]:
                errors.append(f"Deploy animation part mesh fallback: {apn}")
                continue
            matched_anims = [a for a in am_data.get("animations", []) if a.get("category") == want_cat]
            if not matched_anims or not matched_anims[0].get("submesh_indices"):
                errors.append(f"{apn} missing '{want_cat}' deploy animation (got {am_data.get('animations')})")
        print(f"[OK] Radiator & SSPXr centrifuge deploy animations ({len(deploy_anim_checks)}/{len(deploy_anim_checks)} parts)")

        # Verify V3 ctrl_hinge & gimbal_hinge mesh tagging
        for ctrl_pn in ("elevon2", "elevon3", "R8winglet", "tailfin"):
            cm = _get_json(f"/api/mesh/{urllib.parse.quote(ctrl_pn)}")
            hinged = [s for s in cm["submeshes"] if s.get("ctrl_hinge")]
            if not hinged:
                errors.append(f"{ctrl_pn} missing ctrl_hinge on control submesh")
        panther_m = _get_json("/api/mesh/turboJet")
        panther_gim = [s for s in panther_m["submeshes"] if s.get("gimbal_hinge")]
        if not panther_gim:
            errors.append("turboJet (Panther) missing gimbal_hinge on nozzle submeshes")
        harrier_m = _get_json("/api/mesh/cryoengine-harrier-1")
        harrier_pivots = {
            tuple(s["gimbal_hinge"]["pivot"])
            for s in harrier_m["submeshes"]
            if s.get("gimbal_hinge") and s["gimbal_hinge"].get("pivot")
        }
        if len(harrier_pivots) != 4:
            errors.append(f"cryoengine-harrier-1 expected 4 distinct gimbal pivots, got {len(harrier_pivots)}: {harrier_pivots}")
        print(
            f"[OK] V3 hinges -> elevon2/elevon3/R8winglet/tailfin ctrl_hinge OK, "
            f"turboJet gimbal_hinge on {len(panther_gim)}/{len(panther_m['submeshes'])} submeshes, "
            f"cryoengine-harrier-1 has {len(harrier_pivots)} distinct gimbal pivots"
        )

        # Verify V3 aero_sim physics on Daedalus 1 & Viper F-16 across planets
        d1_am = d1.get("aero_model")
        v16_am = v16.get("aero_model")
        if not d1_am or not v16_am:
            errors.append("Missing aero_model on daedalus_1 or viper_f16 draft")
        else:
            d1_k0_wet = evaluate_aero(d1_am, "kerbin", 0.0, 150.0, 5.0, fuel_frac=1.0)
            d1_k0_dry = evaluate_aero(d1_am, "kerbin", 0.0, 150.0, 5.0, fuel_frac=0.0)
            d1_k10 = evaluate_aero(d1_am, "kerbin", 10000.0, 240.0, 6.0, fuel_frac=0.6)
            d1_lay = evaluate_aero(d1_am, "laythe", 0.0, 150.0, 6.0, fuel_frac=1.0)
            d1_duna = evaluate_aero(d1_am, "duna", 0.0, 150.0, 8.0, fuel_frac=1.0)
            d1_eve = evaluate_aero(d1_am, "eve", 0.0, 100.0, 5.0, fuel_frac=1.0)

            v16_k0_dry = evaluate_aero(v16_am, "kerbin", 0.0, 250.0, 4.0, fuel_frac=1.0, afterburner=False)
            v16_k0_wet = evaluate_aero(v16_am, "kerbin", 0.0, 250.0, 4.0, fuel_frac=1.0, afterburner=True)
            v16_k10_dry = evaluate_aero(v16_am, "kerbin", 10000.0, 300.0, 4.0, fuel_frac=0.8, afterburner=False)
            v16_k10_wet = evaluate_aero(v16_am, "kerbin", 10000.0, 600.0, 3.0, fuel_frac=0.8, afterburner=True)
            v16_low_tvc = evaluate_aero(v16_am, "kerbin", 0.0, 70.0, 8.0, fuel_frac=1.0, afterburner=True, gimbal_scale=2.0)
            v16_hi_tvc = evaluate_aero(v16_am, "kerbin", 0.0, 250.0, 4.0, fuel_frac=1.0, afterburner=True, gimbal_scale=2.0)
            v16_lay = evaluate_aero(v16_am, "laythe", 0.0, 200.0, 5.0, fuel_frac=1.0, afterburner=True)
            v16_duna = evaluate_aero(v16_am, "duna", 0.0, 200.0, 8.0, fuel_frac=1.0, afterburner=True)
            v16_eve = evaluate_aero(v16_am, "eve", 0.0, 100.0, 5.0, fuel_frac=1.0, afterburner=True)

            print(
                f"[AERO] Daedalus 1 Kerbin SL Wet: Vstall={d1_k0_wet['envelope']['stall_speed_ms']}m/s, "
                f"Vmax={d1_k0_wet['envelope']['max_level_speed_ms']}m/s (M{d1_k0_wet['envelope']['max_level_mach']}), "
                f"L/D={d1_k0_wet['forces']['ld_ratio']}, margin={d1_k0_wet['stability']['static_margin_m']}m ({d1_k0_wet['stability']['rating']}), "
                f"Dry margin={d1_k0_dry['stability']['static_margin_m']}m ({d1_k0_dry['stability']['rating']})"
            )
            print(
                f"[AERO] Daedalus 1 10km/Laythe/Duna/Eve: "
                f"K10k Vmax={d1_k10['envelope']['max_level_speed_ms']}m/s | "
                f"Laythe Vstall={d1_lay['envelope']['stall_speed_ms']}m/s Vmax={d1_lay['envelope']['max_level_speed_ms']}m/s | "
                f"Duna T={d1_duna['forces']['thrust_kn']}kN Vstall={d1_duna['envelope']['stall_speed_ms']}m/s | "
                f"Eve T={d1_eve['forces']['thrust_kn']}kN Vstall={d1_eve['envelope']['stall_speed_ms']}m/s"
            )
            print(
                f"[AERO] Viper F-16 Kerbin: "
                f"SL Dry Vmax={v16_k0_dry['envelope']['max_level_speed_ms']}m/s (M{v16_k0_dry['envelope']['max_level_mach']}), "
                f"SL Wet Vmax={v16_k0_wet['envelope']['max_level_speed_ms']}m/s (M{v16_k0_wet['envelope']['max_level_mach']}), "
                f"10km Dry Vmax={v16_k10_dry['envelope']['max_level_speed_ms']}m/s (M{v16_k10_dry['envelope']['max_level_mach']}), "
                f"10km Wet Vmax={v16_k10_wet['envelope']['max_level_speed_ms']}m/s (M{v16_k10_wet['envelope']['max_level_mach']}), "
                f"Vstall_SL={v16_k0_dry['envelope']['stall_speed_ms']}m/s, margin={v16_k0_dry['stability']['static_margin_m']}m ({v16_k0_dry['stability']['rating']})"
            )
            print(
                f"[AERO] Viper F-16 TVC (10 deg Wet): "
                f"70 m/s pitch aero={v16_low_tvc['authority']['pitch']['aero_knm']} vs gimbal={v16_low_tvc['authority']['pitch']['gimbal_knm']} kNm | "
                f"250 m/s pitch aero={v16_hi_tvc['authority']['pitch']['aero_knm']} vs gimbal={v16_hi_tvc['authority']['pitch']['gimbal_knm']} kNm"
            )
            print(
                f"[AERO] Viper F-16 Laythe/Duna/Eve: "
                f"Laythe Wet Vmax={v16_lay['envelope']['max_level_speed_ms']}m/s Vstall={v16_lay['envelope']['stall_speed_ms']}m/s | "
                f"Duna T={v16_duna['forces']['thrust_kn']}kN Vstall={v16_duna['envelope']['stall_speed_ms']}m/s | "
                f"Eve T={v16_eve['forces']['thrust_kn']}kN Vstall={v16_eve['envelope']['stall_speed_ms']}m/s"
            )

            # Assert physical realism gates
            d1_vs = d1_k0_wet["envelope"]["stall_speed_ms"]
            if d1_vs is None or not (35.0 <= d1_vs <= 55.0):
                errors.append(f"Daedalus 1 SL stall speed {d1_vs} m/s outside [35, 55]")
            if d1_k0_wet["stability"]["rating"] not in ("STABLE", "NIMBLE"):
                errors.append(f"Daedalus 1 Wet stability {d1_k0_wet['stability']['rating']} not STABLE/NIMBLE")
            if d1_k0_dry["stability"]["rating"] not in ("STABLE", "NIMBLE"):
                errors.append(f"Daedalus 1 Dry stability {d1_k0_dry['stability']['rating']} not STABLE/NIMBLE")
            d1_vmax = d1_k0_wet["envelope"]["max_level_speed_ms"]
            if not (250.0 <= d1_vmax <= 350.0):
                errors.append(f"Daedalus 1 SL top speed {d1_vmax} m/s outside [250, 350]")
            if d1_duna["forces"]["thrust_kn"] != 0.0:
                errors.append(f"Daedalus 1 jet thrust on Duna should be 0 kN, got {d1_duna['forces']['thrust_kn']}")
            if v16_k10_wet["envelope"]["max_level_mach"] < 1.8:
                errors.append(
                    f"Viper F-16 10km Wet Mach {v16_k10_wet['envelope']['max_level_mach']} < 1.8"
                )
            if v16_low_tvc["authority"]["pitch"]["gimbal_knm"] <= 0.5 * v16_low_tvc["authority"]["pitch"]["aero_knm"]:
                errors.append("Viper F-16 low-speed (70 m/s) Panther TVC gimbal pitch boost too small")
            if v16_hi_tvc["authority"]["pitch"]["aero_knm"] <= v16_hi_tvc["authority"]["pitch"]["gimbal_knm"]:
                errors.append("Viper F-16 high-speed (250 m/s) aero pitch authority should dominate gimbal")

            # Verify ceiling/flameout (35 km) and vacuum stability (70 km)
            d1_k35 = evaluate_aero(d1_am, "kerbin", 35000.0, 200.0, 5.0, fuel_frac=0.5)
            d1_k70 = evaluate_aero(d1_am, "kerbin", 70000.0, 200.0, 5.0, fuel_frac=0.5)
            if d1_k35["envelope"]["max_level_speed_ms"] != 0.0:
                errors.append(f"Daedalus 1 at 35km Kerbin expected Vmax=0.0, got {d1_k35['envelope']['max_level_speed_ms']}")
            if (
                d1_k70["stability"]["static_margin_m"] is not None
                or d1_k70["envelope"]["glide_ratio"] != 0.0
                or d1_k70["stability"]["rating"] != "N/A"
            ):
                errors.append(
                    f"Daedalus 1 at 70km vacuum expected margin=None/glide=0/rating=N/A, got "
                    f"{d1_k70['stability']} / glide={d1_k70['envelope']['glide_ratio']}"
                )
            print(
                f"[AERO] Daedalus 1 ceiling/vac: 35km Vmax={d1_k35['envelope']['max_level_speed_ms']}m/s T={d1_k35['forces']['thrust_kn']}kN | "
                f"70km margin={d1_k70['stability']['static_margin_m']} glide={d1_k70['envelope']['glide_ratio']} rating={d1_k70['stability']['rating']}"
            )

        # Verify 2D SVG HTML route
        with urllib.request.urlopen(f"{base}/api/draft/daedalus_1/svg2d", timeout=15) as resp:
            html_len = len(resp.read())
            assert resp.status == 200 and html_len > 10000
        print(f"[OK] /api/draft/daedalus_1/svg2d -> {html_len:,} bytes HTML")

        # Verify OOPS PRS parachutes hide stowed canopies & riser strops cleanly
        for prs_part in ("oops-prs-inline-0625", "oops-prs-inline-125", "oops-prs-radial-1", "oops-prs-radial-2"):
            m = _get_json(f"/api/mesh/{urllib.parse.quote(prs_part)}")
            if m.get("fallback"):
                errors.append(f"PRS parachute mesh fallback: {prs_part}")
            sm_names = [sm["name"] for sm in m.get("submeshes", [])]
            if not sm_names:
                errors.append(f"PRS parachute emitted 0 submeshes: {prs_part}")
            leaked = [n for n in sm_names if "canopy_" in n.lower() or "riserlines_" in n.lower() or n == "RiserStrop"]
            if leaked:
                errors.append(f"PRS parachute leaked stowed canopy/strop submeshes on {prs_part}: {leaked}")
        print("[OK] OOPS PRS parachutes stowed mesh & canopy/strop hide checks (4/4 parts)")

        # Verify crafts listing + live parsing on real VAB & SPH crafts
        crafts_res = _get_json("/api/crafts")
        crafts = crafts_res["crafts"]
        print(f"[OK] /api/crafts -> {len(crafts)} saved craft(s)")

        test_targets = [
            ("VAB", "Ares 3"),
            ("VAB", "Artemis 2"),
            ("VAB", "Athena 3"),
            ("VAB", "Cadmus Minmus"),
            ("VAB", "Phoebe 2"),
            ("SPH", "Helios 2"),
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
            if cname == "Ares 3":
                f2 = [p for p in cparts if p["part_name"] == "fairingSize2"]
                if not f2 or not f2[0].get("procedural_meshes") or f2[0]["show_truss"]:
                    errors.append("Ares 3 fairingSize2 missing procedural_meshes or truss not hidden")
                am = cdata.get("aero_model") or {}
                ares_engs = [e["part_name"] for e in am.get("engines", [])]
                if ares_engs != ["cryoengine-allosaur-1"]:
                    errors.append(f"Ares 3 aero_model.engines expected ['cryoengine-allosaur-1'], got {ares_engs}")
                clamp_count = sum(1 for p in cparts if "launchclamp" in p["part_name"].lower())
                if len(am.get("mass_points", [])) > len(cparts) - clamp_count:
                    errors.append("Ares 3 launchClamp1 not excluded from aero_model.mass_points")
                if len(am.get("drag_bodies", [])) > len(cparts) - clamp_count:
                    errors.append("Ares 3 launchClamp1 not excluded from aero_model.drag_bodies")
            elif cname == "Artemis 2":
                poodles = [p for p in cparts if p["part_name"] == "liquidEngine2-2_v2"]
                if not poodles or poodles[0].get("variant_name") != "SingleBell" or not poodles[0]["show_shroud"]:
                    errors.append("Artemis 2 Poodle variant/shroud check failed")
            elif cname == "Athena 3":
                hs = [p for p in cparts if p["part_name"] == "HeatShield2"]
                if not hs or hs[0]["role"] == "wing":
                    errors.append(f"Athena 3 HeatShield2 misclassified as role={hs[0]['role'] if hs else None}")
                if cdata["metrics"]["static_margin_m"] is not None:
                    errors.append(f"Athena 3 metrics.static_margin_m expected None, got {cdata['metrics']['static_margin_m']}")
                am = cdata.get("aero_model") or {}
                a3_eval = evaluate_aero(am, "kerbin", 0.0, 120.0, 4.0)
                if a3_eval["stability"]["rating"] != "N/A" or a3_eval["stability"]["static_margin_m"] is not None:
                    errors.append(f"Athena 3 expected aero stability rating='N/A' and margin=None, got {a3_eval['stability']}")
            elif cname == "Cadmus Minmus":
                f2 = [p for p in cparts if p["part_name"] == "fairingSize2"]
                if not f2 or not f2[0].get("procedural_meshes") or not f2[0]["show_truss"]:
                    errors.append("Cadmus Minmus fairingSize2 procedural_meshes or active truss check failed")
            elif cname == "Phoebe 2":
                p2_struts = [p for p in cparts if p["part_name"] == "strutConnector"]
                if len(p2_struts) != 4 or not all(p.get("strut_target") for p in p2_struts):
                    errors.append(f"Phoebe 2 expected 4 struts with strut_target, got {len(p2_struts)}")
            elif cname == "Vigilance 1":
                am = cdata.get("aero_model") or {}
                vig_eval = evaluate_aero(am, "kerbin", 0.0, 30.0, 0.0)
                if vig_eval["stability"]["rating"] != "N/A" or vig_eval["stability"]["static_margin_m"] is not None:
                    errors.append(f"Vigilance 1 rover expected stability rating='N/A' and margin=None, got {vig_eval['stability']}")
            cm = cdata["metrics"]
            print(
                f"[OK] {ep} -> {len(cparts)} parts ({ok_u}/{len(unique_pn)} unique meshes real), "
                f"wet={cm['wet_mass_t']:.2f}t, dry={cm['dry_mass_t']:.2f}t, "
                f"dV={cm['total_dv_vac']:.0f}m/s, stages={len(cdata['stages'])}, "
                f"warnings={len(cdata['warnings'])}"
            )

        # Verify V4 Flight Recorder API (/api/flights, /api/flight/<id>, ENU math, landmarks, traversal guard)
        flights_before = _get_json("/api/flights")
        if "flights" not in flights_before or not isinstance(flights_before["flights"], list):
            errors.append("/api/flights missing 'flights' list")

        # Path traversal guard check
        try:
            urllib.request.urlopen(f"{base}/api/flight/..%2F..%2Fetc%2Fpasswd", timeout=5)
            errors.append("Path traversal on /api/flight/ was not rejected")
        except urllib.error.HTTPError as he:
            if he.code not in (400, 404):
                errors.append(f"Path traversal expected 400/404, got {he.code}")

        archive_logs_dir = MISSIONS_DIR / "archive" / "logs"
        created_archive_dir = not (MISSIONS_DIR / "archive").exists()
        created_flights_dir = not archive_logs_dir.exists()
        tmp_flight_id = "selftest_tmp_flight_v4"
        tmp_flight_path = archive_logs_dir / f"{tmp_flight_id}.jsonl"
        try:
            archive_logs_dir.mkdir(parents=True, exist_ok=True)
            synth_lines = [
                {
                    "type": "meta",
                    "version": 1,
                    "mission": "Daedalus Test",
                    "vessel": "Daedalus 2",
                    "kind": "aircraft",
                    "body": "Kerbin",
                    "body_radius_m": 600000.0,
                    "started_at": "2026-12-13T22:00:00Z",
                    "origin_lat": -0.0486,
                    "origin_lon": -74.7244,
                    "origin_alt": 69.0,
                },
                {
                    "type": "sample",
                    "t": 0.0,
                    "ut": 1000.0,
                    "phase": "takeoff",
                    "sit": "landed",
                    "lat": -0.0486,
                    "lon": -74.7244,
                    "alt": 69.0,
                    "agl": 2.0,
                    "spd": 0.0,
                    "hspd": 0.0,
                    "vs": 0.0,
                    "mach": 0.0,
                    "hdg": 90.0,
                    "pitch": 1.0,
                    "roll": 0.0,
                    "aoa": 0.0,
                    "q_pa": 0.0,
                    "thr": 1.0,
                    "fuel": 400.0,
                    "warp": 1,
                    "biome": "Runway",
                    "gear": True,
                    "ap_km": 0.07,
                    "pe_km": -600.0,
                    "stage": 0,
                },
                {
                    "type": "event",
                    "t": 15.0,
                    "ut": 1015.0,
                    "phase": "takeoff",
                    "label": "Rotate",
                    "lat": -0.0486,
                    "lon": -74.6400,
                    "alt": 85.0,
                },
                {
                    "type": "sample",
                    "t": 15.0,
                    "ut": 1015.0,
                    "phase": "takeoff",
                    "sit": "flying",
                    "lat": -0.0486,
                    "lon": -74.6400,
                    "alt": 85.0,
                    "agl": 18.0,
                    "spd": 55.0,
                    "hspd": 54.0,
                    "vs": 8.0,
                    "mach": 0.16,
                    "hdg": 90.0,
                    "pitch": 10.0,
                    "roll": 0.0,
                    "aoa": 5.0,
                    "q_pa": 1850.0,
                    "thr": 1.0,
                    "fuel": 395.0,
                    "warp": 1,
                    "biome": "Runway",
                    "gear": True,
                    "ap_km": 0.12,
                    "pe_km": -599.0,
                    "stage": 0,
                },
                {
                    "type": "sample",
                    "t": 180.0,
                    "ut": 1180.0,
                    "phase": "cruise",
                    "sit": "flying",
                    "lat": -1.5180,
                    "lon": -72.2400,
                    "alt": 1200.0,
                    "agl": 1067.0,
                    "spd": 165.0,
                    "hspd": 165.0,
                    "vs": -2.0,
                    "mach": 0.49,
                    "hdg": 120.0,
                    "pitch": 2.0,
                    "roll": -5.0,
                    "aoa": 3.0,
                    "q_pa": 14200.0,
                    "thr": 0.72,
                    "fuel": 340.0,
                    "warp": 2,
                    "biome": "Shores",
                    "gear": False,
                    "ap_km": 1.25,
                    "pe_km": -590.0,
                    "stage": 0,
                },
                {
                    "type": "event",
                    "t": 180.0,
                    "ut": 1180.0,
                    "phase": "cruise",
                    "label": "Biome: Shores",
                    "lat": -1.5180,
                    "lon": -72.2400,
                    "alt": 1200.0,
                },
            ]
            tmp_flight_path.write_text(
                "\n".join(json.dumps(r) for r in synth_lines) + "\n",
                encoding="utf-8",
            )
            fl_list = _get_json("/api/flights")["flights"]
            matched = [f for f in fl_list if f["id"] == tmp_flight_id]
            if not matched:
                errors.append(f"/api/flights did not list synthetic flight '{tmp_flight_id}'")
            else:
                card = matched[0]
                if card["sample_count"] != 3 or card["event_count"] != 2 or card["duration_s"] != 180.0:
                    errors.append(f"Unexpected synthetic flight summary: {card}")
                if card["distance_km"] < 25.0 or card["distance_km"] > 35.0:
                    errors.append(f"Synthetic KSC->Island distance_km={card['distance_km']} outside [25, 35]")

            fl_detail = _get_json(f"/api/flight/{tmp_flight_id}")
            smps = fl_detail.get("samples", [])
            evs = fl_detail.get("events", [])
            lms = fl_detail.get("landmarks", [])
            if len(smps) != 3 or len(evs) != 2:
                errors.append(f"Synthetic flight detail count mismatch: samples={len(smps)} events={len(evs)}")
            else:
                # Moving east (-74.7244 -> -72.24) => +X > 20 km; moving south (-0.0486 -> -1.5180) => +Z > 10 km
                last_s = smps[-1]
                if last_s["x"] < 20000.0 or last_s["z"] < 10000.0 or abs(last_s["y"] - 1200.0) > 1.0:
                    errors.append(f"Synthetic ENU conversion mismatch on last sample: {last_s}")
                if evs[0]["x"] <= 500.0:
                    errors.append(f"Synthetic event 3D projection mismatch: {evs[0]}")
                if evs[0].get("category") != "behavior" or evs[1].get("category") != "biome":
                    errors.append(f"Synthetic event categories mismatch: {[e.get('category') for e in evs]}")
            lm_by_id = {lm["id"]: lm for lm in lms}
            for req_lm in ("ksc_runway", "island_runway", "ksc_pad"):
                if req_lm not in lm_by_id:
                    errors.append(f"Synthetic Kerbin flight missing landmark '{req_lm}' (got {sorted(lm_by_id)})")
            if lm_by_id.get("ksc_runway", {}).get("default_visible") is not True:
                errors.append("Synthetic aircraft flight ksc_runway should be default_visible=True")
            if lm_by_id.get("ksc_pad", {}).get("default_visible") is not False:
                errors.append("Synthetic aircraft flight ksc_pad should be default_visible=False")
            print(
                f"[OK] V4 Flights API -> /api/flights & /api/flight/{tmp_flight_id} OK "
                f"(dist={fl_detail['summary']['distance_km']}km, landmarks={sorted(lm_by_id)}, "
                f"cats={[e['category'] for e in evs]}, "
                f"end_xyz=({smps[-1]['x']:.0f},{smps[-1]['y']:.0f},{smps[-1]['z']:.0f}))"
            )

            # Verify real Daedalus 2 flight if present in missions/**/logs/ or logs/flights/
            d2_real_id = "daedalus_2_20261214_091841"
            d2_path = find_flight_file(d2_real_id)
            if d2_path is None:
                d2_matches = sorted(
                    fp for fp in discover_flight_files() if fp.stem.startswith("daedalus_2_")
                )
                if d2_matches:
                    d2_path = d2_matches[0]
                    d2_real_id = d2_path.stem
            if d2_path is not None:
                d2_fl = _get_json(f"/api/flight/{d2_real_id}")
                d2_evs = d2_fl.get("events", [])
                d2_beh = [e for e in d2_evs if e.get("category") == "behavior"]
                d2_bio = [e for e in d2_evs if e.get("category") == "biome"]
                d2_lms = {lm["id"]: lm for lm in d2_fl.get("landmarks", [])}
                if len(d2_beh) == 0 or len(d2_bio) == 0:
                    errors.append(f"{d2_real_id} expected both behavior and biome events, got beh={len(d2_beh)} bio={len(d2_bio)}")
                if d2_lms.get("ksc_runway", {}).get("default_visible") is not True:
                    errors.append(f"{d2_real_id} ksc_runway expected default_visible=True, got {d2_lms.get('ksc_runway')}")
                if d2_lms.get("ksc_pad", {}).get("default_visible") is not False:
                    errors.append(f"{d2_real_id} ksc_pad expected default_visible=False, got {d2_lms.get('ksc_pad')}")
                if d2_lms.get("island_runway", {}).get("default_visible") is not False:
                    errors.append(f"{d2_real_id} island_runway expected default_visible=False, got {d2_lms.get('island_runway')}")
                print(
                    f"[OK] Real flight {d2_real_id} -> {len(d2_fl['samples'])} samples, "
                    f"events={len(d2_beh)} behavior / {len(d2_bio)} biome, "
                    f"default_visible={[k for k, v in d2_lms.items() if v.get('default_visible')]}"
                )
        finally:
            try:
                tmp_flight_path.unlink(missing_ok=True)
            except OSError:
                pass
            if created_flights_dir:
                try:
                    archive_logs_dir.rmdir()
                except OSError:
                    pass
            if created_archive_dir:
                try:
                    (MISSIONS_DIR / "archive").rmdir()
                except OSError:
                    pass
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
    parser.add_argument(
        "--inspect-craft",
        default=None,
        help="Inspect a saved KSP craft (e.g. 'SPH/Daedalus 1' or 'VAB/Ares 1') with aero & tail-strike audit",
    )
    args = parser.parse_args()

    if args.self_test:
        return run_self_test(args.dist)

    if args.inspect_craft:
        if "/" in args.inspect_craft:
            editor, cname = args.inspect_craft.split("/", 1)
        else:
            editor, cname = "SPH", args.inspect_craft
        state = StudioState(dist_dir=args.dist)
        cdata = state.get_craft(editor, cname)
        if cdata is None:
            print(f"Craft '{editor}/{cname}' not found", file=sys.stderr)
            return 1
        print(f"=== SAVED CRAFT: {cdata['editor']}/{cdata['name']} ({len(cdata['parts'])} parts) ===")
        gears: list[dict[str, Any]] = []
        aft_tail_y = None
        aft_tail_z = None
        for p in cdata["parts"]:
            res_str = ", ".join(
                f"{k}:{v['amount']:.0f}/{v['max']:.0f}"
                for k, v in p.get("resources", {}).items()
                if k in ("LiquidFuel", "Oxidizer", "MonoPropellant")
            )
            extra: list[str] = []
            if res_str:
                extra.append(res_str)
            ca = p.get("control_axes")
            if ca:
                axes = "".join(
                    lbl
                    for lbl, flag in (("P", ca["pitch"]), ("R", ca["roll"]), ("Y", ca["yaw"]), ("B", ca["brakes"]))
                    if flag
                )
                extra.append(f"ctrl=[{axes or 'NONE'} auth={ca.get('authority_limiter', 100):.0f}%]")
            gi = p.get("gear_info")
            if gi:
                gears.append(p)
                extra.append(
                    f"gear=[steer={gi['steering_enabled']} brk={gi['brakes_pct']:.0f}% "
                    f"fric={gi.get('friction')} tilt={gi['gear_tilt_deg']:.1f}deg yaw={gi.get('gear_yaw_deg', 0.0):.1f}deg]"
                )
            st = p.get("strut_target")
            if st:
                slen = math.sqrt(
                    (st[0] - p["pos"][0]) ** 2
                    + (st[1] - p["pos"][1]) ** 2
                    + (st[2] - p["pos"][2]) ** 2
                )
                extra.append(
                    f"target=({st[0]:+6.2f},{st[1]:+6.2f},{st[2]:+6.2f}) len={slen:.2f}m"
                )
            print(
                f"  {p['part_name']:<26s} {p['title']:<36s} pos=({p['pos'][0]:+6.2f},{p['pos'][1]:+6.2f},{p['pos'][2]:+6.2f}) "
                f"role={p['role']:<15s} {' '.join(extra)}"
            )
            mesh = state.get_mesh(p["part_name"])
            if mesh and p["role"] in ("engine", "fuselage"):
                # Estimate lowest aft point in SPH (+Z aft, +Y up)
                bmin = mesh["bounds"]["min"]
                bmax = mesh["bounds"]["max"]
                # Transform all 8 bbox corners using part rot+pos
                qx, qy, qz, qw = p["rot"]
                px, py, pz = p["pos"]
                for bx in (bmin[0], bmax[0]):
                    for by in (bmin[1], bmax[1]):
                        for bz in (bmin[2], bmax[2]):
                            rx, ry, rz = quat_rotate_vec((qx, qy, qz, qw), (bx, by, bz))
                            wx, wy, wz = px + rx, py + ry, pz + rz
                            if aft_tail_z is None or wz > aft_tail_z:
                                aft_tail_z = wz
                                aft_tail_y = wy
                            elif abs(wz - aft_tail_z) < 0.05 and (aft_tail_y is None or wy < aft_tail_y):
                                aft_tail_y = wy

        print("\nMETRICS:", json.dumps(cdata["metrics"], indent=2))
        if cdata["warnings"]:
            print("\nWARNINGS:")
            for w in cdata["warnings"]:
                print(f"  [{w['severity'].upper()}] {w['code']}: {w['message']}")
        else:
            print("\nWARNINGS: none")

        # Ground clearance & tail-strike check for SPH crafts with landing gear
        if cdata["mode"] == "sph" and gears:
            gear_tires: list[tuple[str, float, float, float]] = []
            for gp in gears:
                gm = state.get_mesh(gp["part_name"])
                bmin = gm["bounds"]["min"] if gm else [0.0, -1.0, 0.0]
                bmax = gm["bounds"]["max"] if gm else [0.0, 0.0, 0.0]
                qx, qy, qz, qw = gp["rot"]
                px, py, pz = gp["pos"]
                min_y = 1e9
                axle_z = pz
                for bx in (bmin[0], bmax[0]):
                    for by in (bmin[1], bmax[1]):
                        for bz in (bmin[2], bmax[2]):
                            rx, ry, rz = quat_rotate_vec((qx, qy, qz, qw), (bx, by, bz))
                            if py + ry < min_y:
                                min_y = py + ry
                # Approximate wheel axle Z
                ax_off = _wheel_axle_z_offset(gm) if gm else 0.0
                rx, ry, rz = quat_rotate_vec((qx, qy, qz, qw), (0.0, 0.0, ax_off))
                axle_z = pz + rz
                gear_tires.append((gp["uid"], px, min_y, axle_z))
            gear_tires.sort(key=lambda t: t[3])
            print("\nLANDING GEAR GEOMETRY (nose -> aft, SPH +Z aft):")
            for uid, gx, gy, gz in gear_tires:
                print(f"  {uid:<24s} X={gx:+6.2f} m | TireMinY={gy:+6.3f} m | AxleZ={gz:+6.2f} m")
            if len(gear_tires) >= 2 and aft_tail_z is not None and aft_tail_y is not None:
                nose_group = [t for t in gear_tires if abs(t[3] - gear_tires[0][3]) < 1.5]
                main_group = [t for t in gear_tires if abs(t[3] - gear_tires[0][3]) >= 1.5] or gear_tires[1:]
                nose_y = sum(t[2] for t in nose_group) / len(nose_group)
                nose_z = sum(t[3] for t in nose_group) / len(nose_group)
                main_y = sum(t[2] for t in main_group) / len(main_group)
                main_z = sum(t[3] for t in main_group) / len(main_group)
                wb = main_z - nose_z
                stance_deg = math.degrees(math.atan2(main_y - nose_y, wb)) if wb > 0.1 else 0.0
                dz_tail = aft_tail_z - main_z
                dy_tail = aft_tail_y - main_y
                ts_deg = math.degrees(math.atan2(dy_tail, dz_tail)) if dz_tail > 0.05 else 90.0
                com_z = cdata["metrics"]["com_wet"][2]
                print(
                    f"  Wheelbase={wb:.2f} m | Static stance={stance_deg:+.2f} deg (+ = nose-up) | "
                    f"Main gear behind Wet CoM={main_z - com_z:+.2f} m | "
                    f"Tail-strike angle={ts_deg:.1f} deg (aft bottom Z={aft_tail_z:+.2f}, Y={aft_tail_y:+.2f}, dz={dz_tail:.2f}, dy={dy_tail:.2f})"
                )

        am = cdata.get("aero_model")
        if am:
            ev_sl_wet = evaluate_aero(am, "kerbin", 0.0, 120.0, 4.0, fuel_frac=1.0)
            ev_sl_dry = evaluate_aero(am, "kerbin", 0.0, 120.0, 4.0, fuel_frac=0.0)
            ev_cr = evaluate_aero(am, "kerbin", 5000.0, 180.0, 3.0, fuel_frac=0.6)
            print("\nAERO AUDIT (Kerbin):")
            print(
                f"  SL Wet (100%): Vstall={ev_sl_wet['envelope']['stall_speed_ms']} m/s | "
                f"Vmax={ev_sl_wet['envelope']['max_level_speed_ms']} m/s (M{ev_sl_wet['envelope']['max_level_mach']}) | "
                f"L/D={ev_sl_wet['envelope']['glide_ratio']} | "
                f"SM={ev_sl_wet['stability']['static_margin_m']} m ({ev_sl_wet['stability']['rating']})"
            )
            print(
                f"  SL Dry (  0%): Vstall={ev_sl_dry['envelope']['stall_speed_ms']} m/s | "
                f"SM={ev_sl_dry['stability']['static_margin_m']} m ({ev_sl_dry['stability']['rating']})"
            )
            print(
                f"  5km 60% Fuel : Vstall={ev_cr['envelope']['stall_speed_ms']} m/s | "
                f"Vmax={ev_cr['envelope']['max_level_speed_ms']} m/s (M{ev_cr['envelope']['max_level_mach']}) | "
                f"TrimAoA={ev_cr['envelope']['trim_aoa_deg']} deg | L/D={ev_cr['envelope']['glide_ratio']}"
            )
        return 0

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
