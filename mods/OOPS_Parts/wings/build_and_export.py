#!/usr/bin/env python3
"""Headless Blender 4.2 LTS builder, texture baker, `.mu` exporter, and Cycles showcase renderer
for the 4-part OOPS Aerospace Big-S Wing Connector family (each with 3 orthogonal Edge Style
variants: `CurvedLE`, `FlatLE`, `FlatSlab` + 2 Finish variants: `ShuttleWhite`, `DarkThermal`).

Outputs (colocated in KSP GameData/OOPS_Parts/Parts/bigs_wings/):
  - oopsBigSWingSquare.mu / .cfg
  - oopsBigSWingRect.mu / .cfg
  - oopsBigSWingSquare375.mu / .cfg
  - oopsBigSWingRect188.mu / .cfg
  - bigs_wings_white_DIFF.png  (2048x2048 sRGB + Deferred Smoothness Alpha)
  - bigs_wings_dark_DIFF.png   (2048x2048 sRGB + Deferred Smoothness Alpha)
  - bigs_wings_NRM.png         (2048x2048 tangent-space normal map, OpenGL +Y)

Showcase & debug artifacts:
  - mods/OOPS_Parts/renders/bigs_wings_pbr_showcase.png
  - mods/OOPS_Parts/renders/bigs_wings_edge_variants.png
  - mods/OOPS_Parts/wings/out/bigs_wings_export.blend
  - mods/OOPS_Parts/wings/out/bigs_wings_atlas_preview.png

Usage:
  /home/schau/.local/bin/blender --background --python-exit-code 1 \
      --python mods/OOPS_Parts/wings/build_and_export.py -- --threads 8 --render-mode variants
"""

from __future__ import annotations

import argparse
import math
from pathlib import Path
import subprocess
import sys
import time
from typing import Any, Sequence

_ROOT = Path(__file__).resolve().parents[3]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from mods.OOPS_Parts.wings.delta_geometry import (  # noqa: E402
    DELTA_BACK_STYLES,
    DELTA_CORNER_STYLES,
    DELTA_SHAPE_STYLES,
    DELTA_SPECS,
    DELTA_SPECS_BY_ID,
    DeltaStation,
    DeltaWingPartSpec,
    build_delta_stations,
    delta_collider_vertices_ksp,
    render_delta_part_cfg,
    validate_delta_cfg_text,
)
from mods.OOPS_Parts.wings.geometry import (  # noqa: E402
    BACK_STYLES,
    CORNER_STYLES,
    DIFF_DARK_STEM,
    DIFF_STOCK_WHITE_STEM,
    DIFF_WHITE_STEM,
    EdgeProfileSpec,
    FRONT_STYLES,
    HALF_THICKNESS_M,
    IDX_CREST_AFT,
    IDX_TE_SHOULDER,
    LE_BLEND_CURVE,
    LE_BLEND_FULL_WIDTH_M,
    LE_BLEND_RCC_IDX,
    LE_BLEND_RCC_WIDTH_M,
    LE_BLEND_SKIRT_IDX,
    LE_BLEND_SKIRT_WIDTH_M,
    NRM_STEM,
    NRM_STOCK_STEM,
    ROOT_TUCK_IN_M,
    SKIRT_UV_SPLIT,
    TEX_SIZE,
    UV_ATLAS_REGIONS,
    WING_SPECS,
    WING_SPECS_BY_ID,
    WingPartSpec,
    collider_profile_upper,
    collider_vertices_ksp,
    full_closed_profile,
    ksp_to_blender,
    profile_arc_lengths,
    render_part_cfg,
    validate_cfg_text,
)

import addon_utils  # type: ignore[import-not-found]
import bmesh  # type: ignore[import-not-found]
import bpy  # type: ignore[import-not-found]
from mathutils import Euler, Matrix, Quaternion, Vector  # type: ignore[import-not-found]
import numpy as np

KSP_GAMEDATA = Path(
    "/mnt/c/Program Files (x86)/Steam/steamapps/common/Kerbal Space Program/GameData"
)
PARTS_OUT_DIR = KSP_GAMEDATA / "OOPS_Parts" / "Parts" / "bigs_wings"
ELEVONS_OUT_DIR = KSP_GAMEDATA / "OOPS_Parts" / "Parts" / "bigs_elevons"
STOCK_WINGS_DIR = KSP_GAMEDATA / "Squad" / "Parts" / "Aero" / "shuttleWings"
STOCK_DELTA_MU = STOCK_WINGS_DIR / "ShuttleDeltaWing.mu"
STOCK_WHITE_TEX = STOCK_WINGS_DIR / "ShuttleWings.dds"
STOCK_DARK_TEX = KSP_GAMEDATA / "OOPS_Patches" / "Textures" / "ShuttleWings_Dark.png"
STOCK_WHITE_TILED_TEX = KSP_GAMEDATA / "OOPS_Patches" / "Textures" / "ShuttleWings_WhiteTiled.png"
RENDERS_DIR = _ROOT / "mods" / "OOPS_Parts" / "renders"
SCRATCH_DELTA_RENDERS_DIR = _ROOT / "scratch" / "bigs_delta_renders"
SCRATCH_V2_RENDERS_DIR = _ROOT / "scratch" / "bigs_v2_renders"
SCRATCH_V3_RENDERS_DIR = _ROOT / "scratch" / "bigs_v3_renders"
DEBUG_OUT_DIR = _ROOT / "mods" / "OOPS_Parts" / "wings" / "out"
SHOWCASE_PATH = RENDERS_DIR / "bigs_wings_pbr_showcase.png"
VARIANTS_SHOWCASE_PATH = RENDERS_DIR / "bigs_wings_edge_variants.png"
COMPARISON_SHOWCASE_PATH = RENDERS_DIR / "bigs_wings_stock_comparison.png"

BAKE_MARGIN = 16


# ---------------------------------------------------------------------------
# Mesh & UV Construction (Exact KSP-Aligned Blender Coordinates)
# ---------------------------------------------------------------------------


def _ensure_collection(name: str) -> Any:
    coll = bpy.data.collections.get(name)
    if coll is None:
        coll = bpy.data.collections.new(name)
        bpy.context.scene.collection.children.link(coll)
    return coll


def _segment_zone(i0: int, i1: int, n_upper: int, ep: EdgeProfileSpec) -> str:
    """Return the material/UV zone (`te_trim`, `skin`, `rcc_le`, or `flat_face`) for profile edge `(i0, i1)`."""
    u0 = i0 if i0 < n_upper else (2 * n_upper - 2 - i0)
    u1 = i1 if i1 < n_upper else (2 * n_upper - 2 - i1)
    lo, hi = min(u0, u1), max(u0, u1)
    if hi <= ep.te_end:
        return ep.te_zone
    if lo >= ep.skin_end:
        return ep.le_zone
    return "skin"


def _map_shell_uv(
    zone: str,
    s_span: float,
    t_chord: float,
    spec: WingPartSpec,
) -> tuple[float, float]:
    """Map `(s_span in [0,1], t_chord in [0,1])` into the exact non-overlapping UV atlas region."""
    u0, v0, u1, v1 = UV_ATLAS_REGIONS[zone]
    s_clamped = max(0.0, min(1.0, s_span))
    u = u0 + (s_clamped * spec.uv_span_frac) * (u1 - u0)
    if zone == "skin":
        v_lo = 0.5 * (1.0 - spec.uv_chord_frac)
        v = v0 + (v_lo + t_chord * spec.uv_chord_frac) * (v1 - v0)
    else:
        v = v0 + t_chord * (v1 - v0)
    return (u, v)


def _map_end_rib_uv(y: float, z: float, spec: WingPartSpec) -> tuple[float, float]:
    """Map end-rib `(y, z)` planar coordinates into the dedicated `end_rib` UV island."""
    u0, v0, u1, v1 = UV_ATLAS_REGIONS["end_rib"]
    pad_u = 0.03 * (u1 - u0)
    pad_v = 0.02 * (v1 - v0)
    nu = max(0.0, min(1.0, 0.5 + 0.5 * (z / HALF_THICKNESS_M)))
    nv = max(0.0, min(1.0, (y - spec.y_min) / spec.chord_m))
    return (
        u0 + pad_u + nu * (u1 - u0 - 2.0 * pad_u),
        v0 + pad_v + nv * (v1 - v0 - 2.0 * pad_v),
    )


def _map_flat_face_uv(s_span: float, z: float, is_bevel: bool) -> tuple[float, float]:
    """Map squared-off vertical front/rear faces & 18 mm chamfers onto `end_rib` anodized splice artwork."""
    u0, v0, u1, v1 = UV_ATLAS_REGIONS["end_rib"]
    pad_u = 0.03 * (u1 - u0)
    pad_v = 0.02 * (v1 - v0)
    nv = max(0.0, min(1.0, s_span))
    if is_bevel:
        # Clean dark anodized perimeter frame strip (outside brushed splice plates at lu in [0.18, 0.82])
        nu = 0.06 if z >= 0.0 else 0.94
    else:
        # Full vertical structural splice face: maps thickness [-0.324..+0.324] across end_rib width
        nu = max(0.0, min(1.0, 0.5 + 0.5 * (z / HALF_THICKNESS_M)))
    return (
        u0 + pad_u + nu * (u1 - u0 - 2.0 * pad_u),
        v0 + pad_v + nv * (v1 - v0 - 2.0 * pad_v),
    )


def _cap_profile_ring(
    bm: Any,
    ring: Sequence[Any],
    prof: Sequence[tuple[float, float]],
    n_upper: int,
    spec: WingPartSpec,
    *,
    uv_layer: Any | None,
    flip: bool = False,
) -> None:
    """Cap a closed symmetric airfoil/slab ring cleanly with zero collinear/degenerate triangles."""
    n_loop = len(ring)

    def _emit(indices: Sequence[int]) -> None:
        seq = list(reversed(indices)) if flip else list(indices)
        f = bm.faces.new([ring[idx] for idx in seq])
        f.smooth = False
        f.material_index = 3
        if uv_layer is not None:
            for loop, idx in zip(f.loops, seq):
                loop[uv_layer].uv = _map_end_rib_uv(*prof[idx], spec)

    te_flat = abs(prof[1][0] - prof[0][0]) < 1e-4
    le_flat = abs(prof[n_upper - 1][0] - prof[n_upper - 2][0]) < 1e-4

    # Aft cap closure (TE tip vertex 0)
    if te_flat:
        # Vertical rear face (0, 1, n_loop-1 are collinear) -> bridge cleanly to station 2 / n_loop-2
        _emit((0, 1, 2))
        _emit((0, 2, n_loop - 2))
        _emit((0, n_loop - 2, n_loop - 1))
        k_start = 2
    else:
        _emit((0, 1, n_loop - 1))
        k_start = 1

    # Forward cap closure (LE nose vertex n_upper-1)
    k_end = (n_upper - 3) if le_flat else (n_upper - 2)

    # Interior cross-section quads spanning upper <-> lower symmetric pairs
    for k in range(k_start, k_end):
        lo_k = n_loop - k
        lo_kn = n_loop - (k + 1)
        _emit((k, k + 1, lo_kn, lo_k))

    if le_flat:
        # Vertical front face (n_upper-2, n_upper-1, n_upper are collinear) -> bridge from station n_upper-3
        u_in = n_upper - 3
        u_top = n_upper - 2
        u_mid = n_upper - 1
        u_bot = n_upper
        l_in = n_loop - u_in
        _emit((u_in, u_top, u_mid))
        _emit((u_in, u_mid, l_in))
        _emit((l_in, u_mid, u_bot))
    else:
        _emit((n_upper - 2, n_upper - 1, n_upper))


def _add_end_rib_details(
    bm: Any,
    uv_layer: Any,
    spec: WingPartSpec,
    x_tip: float,
) -> None:
    """Add recessed beveled spar-splice structural plates & bolt bosses inside the tip end-rib pocket."""
    x_recess = x_tip + 0.022
    x_face = x_tip + 0.008  # Stays 8 mm inset behind x_tip so mating wings touch 0.000 m flush!

    for frac in (0.30, 0.68):
        cy = spec.y_min + frac * spec.chord_m
        hy = 0.065 * spec.chord_m
        hz = 0.195
        bev = 0.012
        ring_back = [
            (x_recess, cy - hy, -hz),
            (x_recess, cy + hy, -hz),
            (x_recess, cy + hy, +hz),
            (x_recess, cy - hy, +hz),
        ]
        ring_front = [
            (x_face, cy - (hy - bev), -(hz - bev)),
            (x_face, cy + (hy - bev), -(hz - bev)),
            (x_face, cy + (hy - bev), +(hz - bev)),
            (x_face, cy - (hy - bev), +(hz - bev)),
        ]
        vb = [bm.verts.new(ksp_to_blender(*p)) for p in ring_back]
        vf = [bm.verts.new(ksp_to_blender(*p)) for p in ring_front]

        f_front = bm.faces.new([vf[0], vf[1], vf[2], vf[3]])
        f_front.smooth = False
        f_front.material_index = 3
        for loop, p in zip(f_front.loops, ring_front):
            loop[uv_layer].uv = _map_end_rib_uv(p[1], p[2], spec)

        for k in range(4):
            kn = (k + 1) % 4
            f_side = bm.faces.new([vb[k], vb[kn], vf[kn], vf[k]])
            f_side.smooth = False
            f_side.material_index = 3
            for loop, p in zip(f_side.loops, (ring_back[k], ring_back[kn], ring_front[kn], ring_front[k])):
                loop[uv_layer].uv = _map_end_rib_uv(p[1], p[2], spec)

    y0 = spec.y_min + 0.24 * spec.chord_m
    y1 = spec.y_min + 0.74 * spec.chord_m
    hz_web = 0.055
    x_web = x_tip + 0.012
    ring_wb = [
        (x_recess, y0, -hz_web),
        (x_recess, y1, -hz_web),
        (x_recess, y1, +hz_web),
        (x_recess, y0, +hz_web),
    ]
    ring_wf = [
        (x_web, y0 + 0.008, -(hz_web - 0.008)),
        (x_web, y1 - 0.008, -(hz_web - 0.008)),
        (x_web, y1 - 0.008, +(hz_web - 0.008)),
        (x_web, y0 + 0.008, +(hz_web - 0.008)),
    ]
    vwb = [bm.verts.new(ksp_to_blender(*p)) for p in ring_wb]
    vwf = [bm.verts.new(ksp_to_blender(*p)) for p in ring_wf]
    f_wf = bm.faces.new([vwf[0], vwf[1], vwf[2], vwf[3]])
    f_wf.smooth = False
    f_wf.material_index = 3
    for loop, p in zip(f_wf.loops, ring_wf):
        loop[uv_layer].uv = _map_end_rib_uv(p[1], p[2], spec)
    for k in range(4):
        kn = (k + 1) % 4
        f_ws = bm.faces.new([vwb[k], vwb[kn], vwf[kn], vwf[k]])
        f_ws.smooth = False
        f_ws.material_index = 3
        for loop, p in zip(f_ws.loops, (ring_wb[k], ring_wb[kn], ring_wf[kn], ring_wf[k])):
            loop[uv_layer].uv = _map_end_rib_uv(p[1], p[2], spec)


def _build_wing_mesh_flush_blend(
    spec: WingPartSpec,
    name: str,
    *,
    back_style: str,
) -> Any:
    """Build watertight `FlatFront + FlushBlend` Wing Connector mesh.

    Applies exact `z(X, Y) = z_base(Y) * g(d_side + d_front)` on the outer-front corner
    (`d_side = X - (-span_m)`, `d_front = y_max - Y`) with exact 45-deg mesh contours at every
    `LE_BLEND_CURVE` station (`d = 0.6403 m` RCC collar seam, `d = 1.3301 m` full crest):
      - `d_side + d_front <= 0.6403 m` -> `rcc_le` UV zone
      - `0.6403 < d_side + d_front <= 1.3301 m` -> `skin` UV zone
      - Zero T-junctions, 100% manifold, exact flush match with Delta A (side) and Delta B (front)!
    """
    ep = spec.connector_profile("FlatFront", back_style)
    x_tip = -spec.span_m
    y_min = spec.y_min
    y_max = spec.y_max
    y_mid = 0.5 * (y_min + y_max)
    d_full = LE_BLEND_FULL_WIDTH_M
    x_split = x_tip + d_full
    y_split = y_max - d_full
    bev = 0.018

    # Aft upper profile from y_min up to (y_split, HALF_THICKNESS_M)
    if back_style == "ElevonBack":
        aft_base = list(spec.profile_upper[: IDX_CREST_AFT + 1])
        if y_split > aft_base[-1][0] + 1e-4:
            aft_upper: list[tuple[float, float]] = aft_base + [(y_split, HALF_THICKNESS_M)]
        else:
            aft_upper = aft_base
        aft_te_end = IDX_TE_SHOULDER
        aft_te_zone = "te_trim"
        y_skin_lo = spec.profile_upper[IDX_TE_SHOULDER][0]
    else:
        y_aft_bev = y_min + bev
        n_aft_deck = 3
        aft_deck = [
            (y_aft_bev + (k / n_aft_deck) * (y_split - y_aft_bev), HALF_THICKNESS_M)
            for k in range(n_aft_deck + 1)
        ]
        aft_upper = [(y_min, 0.0), (y_min, HALF_THICKNESS_M - bev)] + aft_deck
        aft_te_end = 2
        aft_te_zone = "flat_face"
        y_skin_lo = y_aft_bev

    y_skin_hi = y_max - bev
    arc_te_aft = profile_arc_lengths(aft_upper, 0, aft_te_end)
    n_aft_up = len(aft_upper)  # Last index (n_aft_up - 1) is (y_split, HALF_THICKNESS_M)

    # Inboard X stations from x_split to 0.0
    n_in = max(2, int(math.ceil(abs(x_split) / 1.5)))
    xs_inboard = [x_split + (k / n_in) * (0.0 - x_split) for k in range(n_in + 1)]
    xs_aft = [x_tip] + xs_inboard  # [x_tip, x_split, ..., 0.0]

    # Arc lengths along LE_BLEND_CURVE[0..LE_BLEND_SKIRT_IDX] from stock skirt edge (idx=7, d=0.785m -> 0.0)
    # through grey RCC collar (idx=6, d=0.6403m -> 0.160) to nose (idx=0, d=0.0m -> 1.0)
    rcc_pts = [(d, HALF_THICKNESS_M * g) for d, g in LE_BLEND_CURVE[: LE_BLEND_SKIRT_IDX + 1]]
    rcc_cum = [0.0]
    for a, b in zip(reversed(rcc_pts), list(reversed(rcc_pts))[1:]):
        rcc_cum.append(rcc_cum[-1] + math.hypot(b[0] - a[0], b[1] - a[1]))
    rcc_tot = max(rcc_cum[-1], 1e-6)
    # t_rcc_by_k[k]: 1.0 at nose (k=0), ~0.160 at RCC collar (k=6), 0.0 at stock black skirt inner edge (k=7)
    t_rcc_by_k = [rcc_cum[LE_BLEND_SKIRT_IDX - k] / rcc_tot for k in range(LE_BLEND_SKIRT_IDX + 1)]

    u_rcc0, v_rcc0, u_rcc1, v_rcc1 = UV_ATLAS_REGIONS["rcc_le"]
    u_te0, v_te0, u_te1, v_te1 = UV_ATLAS_REGIONS["te_trim"]

    def _skin_uv(xv: float, yv: float) -> tuple[float, float]:
        s = max(0.0, min(1.0, -xv / spec.span_m))
        t = max(0.0, min(1.0, (yv - y_skin_lo) / max(y_skin_hi - y_skin_lo, 1e-6)))
        return _map_shell_uv("skin", s, t, spec)

    def _rcc_corner_uv(d_side: float, d_front: float, k_lvl: int) -> tuple[float, float]:
        # Physical-scale U along the 45-deg corner arc so RCC blocks match adjacent Delta A & Delta B
        s_u = max(0.02, min(0.98, 0.5 + (d_side - d_front) / (5.95 * 1.41421356)))
        t_v = t_rcc_by_k[k_lvl]
        return (u_rcc0 + s_u * (u_rcc1 - u_rcc0), v_rcc0 + t_v * (v_rcc1 - v_rcc0))

    bm = bmesh.new()
    uv_layer = bm.loops.layers.uv.new("UVMap")

    # 1. Corner apex vertex (shared by upper, lower, outer side cap, and front splice wall)
    v_apex = bm.verts.new(ksp_to_blender(x_tip, y_max, 0.0))

    # 2. Corner diagonal rings for k=1..8 on upper (+1) and lower (-1)
    M = 8
    n_levels = len(LE_BLEND_CURVE)  # 9 (0..8)
    corner_rings: dict[int, list[list[Any]]] = {+1: [], -1: []}
    corner_coords: dict[int, list[list[tuple[float, float, float]]]] = {+1: [], -1: []}
    for sgn in (+1, -1):
        corner_rings[sgn].append([v_apex])
        corner_coords[sgn].append([(x_tip, y_max, 0.0)])
        for k in range(1, n_levels):
            dk, gk = LE_BLEND_CURVE[k]
            zk = sgn * HALF_THICKNESS_M * gk
            r_v: list[Any] = []
            r_c: list[tuple[float, float, float]] = []
            for j in range(M + 1):
                t = j / M
                ds = t * dk
                df = (1.0 - t) * dk
                px = x_tip + ds
                py = y_max - df
                r_v.append(bm.verts.new(ksp_to_blender(px, py, zk)))
                r_c.append((px, py, zk))
            corner_rings[sgn].append(r_v)
            corner_coords[sgn].append(r_c)

    # 3. Aft loft vertices at xs_aft = [x_tip, x_split, ..., 0.0]
    # Share exact vertices at (x_tip, y_split, ±Z) = corner_rings[sgn][-1][0]!
    aft_te_verts: list[Any] = [bm.verts.new(ksp_to_blender(xv, y_min, 0.0)) for xv in xs_aft]
    aft_grid: dict[int, list[list[Any]]] = {+1: [], -1: []}
    for sgn in (+1, -1):
        for s_idx, xv in enumerate(xs_aft):
            col: list[Any] = [aft_te_verts[s_idx]]
            for p_idx in range(1, n_aft_up):
                py, pz = aft_upper[p_idx]
                if s_idx == 0 and p_idx == n_aft_up - 1:
                    col.append(corner_rings[sgn][-1][0])
                else:
                    col.append(bm.verts.new(ksp_to_blender(xv, py, sgn * pz)))
            aft_grid[sgn].append(col)

    # 4. Forward-inboard front-edge vertices at Y = y_max for xs_inboard = [x_split, ..., 0.0]
    # Share exact vertex at (x_split, y_max, ±Z) = corner_rings[sgn][-1][M]!
    fwd_edge: dict[int, list[Any]] = {+1: [], -1: []}
    for sgn in (+1, -1):
        row = [corner_rings[sgn][-1][M]]
        for xv in xs_inboard[1:]:
            row.append(bm.verts.new(ksp_to_blender(xv, y_max, sgn * HALF_THICKNESS_M)))
        fwd_edge[sgn] = row

    def _emit_face(
        verts_in: Sequence[Any],
        uvs_in: Sequence[tuple[float, float]],
        *,
        smooth: bool,
        mat_idx: int,
        flip: bool = False,
    ) -> None:
        vs = list(reversed(verts_in)) if flip else list(verts_in)
        us = list(reversed(uvs_in)) if flip else list(uvs_in)
        f = bm.faces.new(vs)
        f.smooth = smooth
        f.material_index = mat_idx
        for loop, uv in zip(f.loops, us):
            loop[uv_layer].uv = uv

    # 5. Upper (+1) and Lower (-1) surfaces
    for sgn in (+1, -1):
        # Upper surface faces have outward normal +Z_ksp = -Y_blender; flip on lower (-1)
        fl = (sgn == -1)
        cr = corner_rings[sgn]
        cc = corner_coords[sgn]

        # 5a. Corner apex fan (k=0 -> k=1): rcc_le
        for j in range(M):
            c1 = cc[1][j]
            c2 = cc[1][j + 1]
            _emit_face(
                (v_apex, cr[1][j], cr[1][j + 1]),
                (
                    _rcc_corner_uv(0.0, 0.0, 0),
                    _rcc_corner_uv(c1[0] - x_tip, y_max - c1[1], 1),
                    _rcc_corner_uv(c2[0] - x_tip, y_max - c2[1], 1),
                ),
                smooth=True,
                mat_idx=1,
                flip=fl,
            )

        # 5b. Corner contour strips (k=1..n_levels-2): k < LE_BLEND_SKIRT_IDX (d<=0.785m) -> rcc_le (RCC + stock black skirt!)
        for k in range(1, n_levels - 1):
            is_rcc = k < LE_BLEND_SKIRT_IDX
            for j in range(M):
                p00, p10, p11, p01 = cc[k][j], cc[k + 1][j], cc[k + 1][j + 1], cc[k][j + 1]
                if is_rcc:
                    uvs = (
                        _rcc_corner_uv(p00[0] - x_tip, y_max - p00[1], k),
                        _rcc_corner_uv(p10[0] - x_tip, y_max - p10[1], k + 1),
                        _rcc_corner_uv(p11[0] - x_tip, y_max - p11[1], k + 1),
                        _rcc_corner_uv(p01[0] - x_tip, y_max - p01[1], k),
                    )
                    mat_i = 1
                else:
                    uvs = (
                        _skin_uv(p00[0], p00[1]),
                        _skin_uv(p10[0], p10[1]),
                        _skin_uv(p11[0], p11[1]),
                        _skin_uv(p01[0], p01[1]),
                    )
                    mat_i = 0
                _emit_face(
                    (cr[k][j], cr[k + 1][j], cr[k + 1][j + 1], cr[k][j + 1]),
                    uvs,
                    smooth=True,
                    mat_idx=mat_i,
                    flip=fl,
                )

        # 5c. Complementary lower-right triangle of corner square Q -> V_inner = aft_grid[sgn][1][-1] at (x_split, y_split)
        v_inner = aft_grid[sgn][1][-1]
        uv_inner = _skin_uv(x_split, y_split)
        for j in range(M):
            c0 = cc[-1][j]
            c1 = cc[-1][j + 1]
            _emit_face(
                (v_inner, cr[-1][j + 1], cr[-1][j]),
                (uv_inner, _skin_uv(c1[0], c1[1]), _skin_uv(c0[0], c0[1])),
                smooth=True,
                mat_idx=0,
                flip=fl,
            )

        # 5d. Front-inboard flat deck quads (X in [x_split, 0.0], Y in [y_split, y_max])
        for k_in in range(len(xs_inboard) - 1):
            x0, x1 = xs_inboard[k_in], xs_inboard[k_in + 1]
            v_a0 = aft_grid[sgn][k_in + 1][-1]
            v_a1 = aft_grid[sgn][k_in + 2][-1]
            v_f0 = fwd_edge[sgn][k_in]
            v_f1 = fwd_edge[sgn][k_in + 1]
            _emit_face(
                (v_a0, v_a1, v_f1, v_f0),
                (_skin_uv(x0, y_split), _skin_uv(x1, y_split), _skin_uv(x1, y_max), _skin_uv(x0, y_max)),
                smooth=True,
                mat_idx=0,
                flip=fl,
            )

        # 5e. Aft full-span loft (X in [x_tip, 0.0], Y in [y_min, y_split])
        for s_idx in range(len(xs_aft) - 1):
            x0, x1 = xs_aft[s_idx], xs_aft[s_idx + 1]
            s0 = max(0.0, min(1.0, -x0 / spec.span_m))
            s1 = max(0.0, min(1.0, -x1 / spec.span_m))
            col0 = aft_grid[sgn][s_idx]
            col1 = aft_grid[sgn][s_idx + 1]
            for p_idx in range(n_aft_up - 1):
                py0, pz0 = aft_upper[p_idx]
                py1, pz1 = aft_upper[p_idx + 1]
                if p_idx < aft_te_end:
                    zone = aft_te_zone
                else:
                    zone = "skin"
                if zone == "skin":
                    uvs = (
                        _skin_uv(x0, py0),
                        _skin_uv(x1, py0),
                        _skin_uv(x1, py1),
                        _skin_uv(x0, py1),
                    )
                    mat_i, sm = 0, True
                elif zone == "te_trim":
                    t0, t1 = arc_te_aft[p_idx], arc_te_aft[p_idx + 1]
                    uvs = (
                        (u_te0 + s0 * spec.uv_span_frac * (u_te1 - u_te0), v_te0 + t0 * (v_te1 - v_te0)),
                        (u_te0 + s1 * spec.uv_span_frac * (u_te1 - u_te0), v_te0 + t0 * (v_te1 - v_te0)),
                        (u_te0 + s1 * spec.uv_span_frac * (u_te1 - u_te0), v_te0 + t1 * (v_te1 - v_te0)),
                        (u_te0 + s0 * spec.uv_span_frac * (u_te1 - u_te0), v_te0 + t1 * (v_te1 - v_te0)),
                    )
                    mat_i, sm = 2, True
                else:
                    is_bev = abs(py0 - py1) >= 1e-4
                    uvs = (
                        _map_flat_face_uv(s0, sgn * pz0, is_bev),
                        _map_flat_face_uv(s1, sgn * pz0, is_bev),
                        _map_flat_face_uv(s1, sgn * pz1, is_bev),
                        _map_flat_face_uv(s0, sgn * pz1, is_bev),
                    )
                    mat_i, sm = 3, False
                _emit_face(
                    (col0[p_idx], col1[p_idx], col1[p_idx + 1], col0[p_idx + 1]),
                    uvs,
                    smooth=sm,
                    mat_idx=mat_i,
                    flip=fl,
                )

    # 6. Front vertical splice wall at Y = y_max (X from x_tip -> x_split -> 0.0)
    # Build ordered upper & lower chains along Y = y_max
    front_up_vs = [corner_rings[+1][k][M] for k in range(1, n_levels)] + fwd_edge[+1][1:]
    front_lo_vs = [corner_rings[-1][k][M] for k in range(1, n_levels)] + fwd_edge[-1][1:]
    front_xs = [x_tip + LE_BLEND_CURVE[k][0] for k in range(1, n_levels)] + xs_inboard[1:]
    front_zs = [HALF_THICKNESS_M * LE_BLEND_CURVE[k][1] for k in range(1, n_levels)] + [HALF_THICKNESS_M] * (len(xs_inboard) - 1)

    # First triangle at V_apex -> (front_up_vs[0], front_lo_vs[0])
    s_f0 = max(0.0, min(1.0, -front_xs[0] / spec.span_m))
    _emit_face(
        (v_apex, front_up_vs[0], front_lo_vs[0]),
        (
            _map_flat_face_uv(1.0, 0.0, False),
            _map_flat_face_uv(s_f0, +front_zs[0], False),
            _map_flat_face_uv(s_f0, -front_zs[0], False),
        ),
        smooth=False,
        mat_idx=3,
    )
    for idx_f in range(len(front_up_vs) - 1):
        sa = max(0.0, min(1.0, -front_xs[idx_f] / spec.span_m))
        sb = max(0.0, min(1.0, -front_xs[idx_f + 1] / spec.span_m))
        za, zb = front_zs[idx_f], front_zs[idx_f + 1]
        _emit_face(
            (front_up_vs[idx_f], front_up_vs[idx_f + 1], front_lo_vs[idx_f + 1], front_lo_vs[idx_f]),
            (
                _map_flat_face_uv(sa, +za, False),
                _map_flat_face_uv(sb, +zb, False),
                _map_flat_face_uv(sb, -zb, False),
                _map_flat_face_uv(sa, -za, False),
            ),
            smooth=False,
            mat_idx=3,
        )

    # 7. Outer side end-rib cap at X = x_tip (exact closed Big-S airfoil profile: aft_upper + LE_BLEND_CURVE!)
    side_upper_vs = aft_grid[+1][0] + [corner_rings[+1][k][0] for k in range(n_levels - 2, 0, -1)] + [v_apex]
    side_lower_vs = [corner_rings[-1][k][0] for k in range(1, n_levels - 1)] + list(reversed(aft_grid[-1][0][1:]))
    side_ring = side_upper_vs + side_lower_vs
    side_upper_yz = list(aft_upper) + [
        (y_max - LE_BLEND_CURVE[k][0], HALF_THICKNESS_M * LE_BLEND_CURVE[k][1])
        for k in range(n_levels - 2, 0, -1)
    ] + [(y_max, 0.0)]
    side_prof = full_closed_profile(side_upper_yz)
    _cap_profile_ring(bm, side_ring, side_prof, len(side_upper_yz), spec, uv_layer=uv_layer, flip=False)

    # 8. Root tuck-in from X = 0.0 -> X = +ROOT_TUCK_IN_M + end-cap
    root_upper_yz = list(aft_upper) + [(y_max, HALF_THICKNESS_M), (y_max, 0.0)]
    root_prof = full_closed_profile(root_upper_yz)
    n_root_up = len(root_upper_yz)
    v_root_fwd_mid = bm.verts.new(ksp_to_blender(0.0, y_max, 0.0))
    # Close tiny vertical gap at (0.0, y_max) by inserting v_root_fwd_mid on the root ring
    # Wait: the last front wall quad connects fwd_edge[+1][-1] to fwd_edge[-1][-1] directly, so split?
    # Even cleaner: omit (y_max, 0.0) on the root ring and just loft the exact existing root boundary loop!
    root_ring_0 = (
        aft_grid[+1][-1]
        + [fwd_edge[+1][-1], fwd_edge[-1][-1]]
        + list(reversed(aft_grid[-1][-1][1:]))
    )
    root_ring_yz = (
        list(aft_upper)
        + [(y_max, +HALF_THICKNESS_M), (y_max, -HALF_THICKNESS_M)]
        + [(y, -z) for y, z in reversed(aft_upper[1:])]
    )
    tuck_yz = [(y_mid + (y - y_mid) * 0.985, z * 0.94) for y, z in root_ring_yz]
    root_ring_1 = [bm.verts.new(ksp_to_blender(ROOT_TUCK_IN_M, y, z)) for y, z in tuck_yz]
    n_rr = len(root_ring_0)
    for i in range(n_rr):
        inext = (i + 1) % n_rr
        f_tuck = bm.faces.new([root_ring_0[i], root_ring_1[i], root_ring_1[inext], root_ring_0[inext]])
        f_tuck.smooth = False
        f_tuck.material_index = 3
        for loop, (py, pz) in zip(
            f_tuck.loops, (root_ring_yz[i], tuck_yz[i], tuck_yz[inext], root_ring_yz[inext])
        ):
            loop[uv_layer].uv = _map_end_rib_uv(py, pz, spec)
    # Remove unused temp vertex
    bm.verts.remove(v_root_fwd_mid)
    # Cap root_ring_1 cleanly (convex loop with TE at index 0 and flat front edge at n_aft_up..n_aft_up+1)
    f_rcap = bm.faces.new(list(reversed(root_ring_1)))
    f_rcap.smooth = False
    f_rcap.material_index = 3
    for loop, (py, pz) in zip(f_rcap.loops, reversed(tuck_yz)):
        loop[uv_layer].uv = _map_end_rib_uv(py, pz, spec)

    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.normal_update()
    outer_faces = [f for f in bm.faces if f.calc_center_median().x > x_tip + 0.025]
    bad_top = [f for f in outer_faces if f.calc_center_median().y < -0.02 and f.normal.y > 0.5]
    bad_bot = [f for f in outer_faces if f.calc_center_median().y > +0.02 and f.normal.y < -0.5]
    if bad_top or bad_bot:
        bmesh.ops.reverse_faces(bm, faces=bm.faces)
        bm.normal_update()

    sharp_edges = [
        e for e in bm.edges
        if not e.is_boundary and e.calc_face_angle(0.0) > math.radians(34.0)
    ]
    if sharp_edges:
        bmesh.ops.split_edges(bm, edges=sharp_edges)

    ngons = [f for f in bm.faces if len(f.verts) > 4]
    if ngons:
        bmesh.ops.triangulate(bm, faces=ngons, quad_method="BEAUTY", ngon_method="BEAUTY")

    mesh = bpy.data.meshes.new(name)
    bm.to_mesh(mesh)
    bm.free()
    mesh.calc_loop_triangles()
    mesh.update()
    return mesh


def build_wing_mesh(
    spec: WingPartSpec,
    name: str,
    *,
    front_style: str = "CurvedFront",
    back_style: str = "ElevonBack",
    corner_style: str = "SquareCorner",
    bake_master_single_side: bool = False,
) -> Any:
    """Build the beveled, UV-mapped Big-S Wing Connector mesh for `(front, back, corner)` in KSP-aligned Blender coords."""
    if not bake_master_single_side and front_style == "FlatFront" and corner_style == "FlushBlend":
        return _build_wing_mesh_flush_blend(spec, name, back_style=back_style)

    ep = spec.connector_profile(front_style, back_style)
    upper = ep.upper
    n_upper = len(upper)
    loop_yz = full_closed_profile(upper)
    n_loop = len(loop_yz)

    arc_te = profile_arc_lengths(upper, 0, ep.te_end)
    arc_skin = profile_arc_lengths(upper, ep.te_end, ep.skin_end)
    arc_le = profile_arc_lengths(upper, ep.skin_end, n_upper - 1)

    y_mid = 0.5 * (spec.y_min + spec.y_max)

    def _scaled_profile(scale_y: float, scale_z: float) -> list[tuple[float, float]]:
        return [(y_mid + (y - y_mid) * scale_y, z * scale_z) for y, z in loop_yz]

    x_tip = -spec.span_m
    x_tip_lip = x_tip + 0.016
    n_span_sub = max(2, int(round(spec.span_m / 1.5)))
    xs = [x_tip, x_tip_lip]
    for k in range(1, n_span_sub):
        xs.append(x_tip_lip + (k / n_span_sub) * (0.0 - x_tip_lip))
    xs.append(0.0)
    xs.append(ROOT_TUCK_IN_M)
    loops_yz = [loop_yz for _ in xs[:-1]] + [_scaled_profile(0.985, 0.94)]

    bm = bmesh.new()
    uv_layer = bm.loops.layers.uv.new("UVMap")

    rings: list[list[Any]] = [
        [bm.verts.new(ksp_to_blender(xv, y, z)) for y, z in prof]
        for xv, prof in zip(xs, loops_yz)
    ]

    zone_to_mat = {"skin": 0, "rcc_le": 1, "te_trim": 2, "flat_face": 3, "end_rib": 3}

    for r_idx in range(len(rings) - 1):
        s0 = max(0.0, min(1.0, -xs[r_idx] / spec.span_m))
        s1 = max(0.0, min(1.0, -xs[r_idx + 1] / spec.span_m))
        ring0 = rings[r_idx]
        ring1 = rings[r_idx + 1]
        prof0 = loops_yz[r_idx]
        prof1 = loops_yz[r_idx + 1]

        for i in range(n_loop):
            inext = (i + 1) % n_loop
            if bake_master_single_side and (i >= n_upper - 1):
                continue

            zone = _segment_zone(i, inext, n_upper, ep)
            mat_idx = zone_to_mat[zone]

            f = bm.faces.new([ring0[i], ring1[i], ring1[inext], ring0[inext]])
            f.smooth = (zone != "flat_face")
            f.material_index = mat_idx

            if zone == "flat_face":
                is_bevel = abs(loop_yz[i][0] - loop_yz[inext][0]) >= 1e-4
                uv_all = (
                    _map_flat_face_uv(s0, prof0[i][1], is_bevel),
                    _map_flat_face_uv(s1, prof1[i][1], is_bevel),
                    _map_flat_face_uv(s1, prof1[inext][1], is_bevel),
                    _map_flat_face_uv(s0, prof0[inext][1], is_bevel),
                )
            else:
                def _t_in_zone(idx_v: int) -> float:
                    u_i = idx_v if idx_v < n_upper else (2 * n_upper - 2 - idx_v)
                    if zone == "te_trim":
                        return arc_te[u_i]
                    if zone == "skin":
                        return arc_skin[u_i - ep.te_end]
                    return arc_le[u_i - ep.skin_end]

                t_i = _t_in_zone(i)
                t_in = _t_in_zone(inext)
                uv_all = (
                    _map_shell_uv(zone, s0, t_i, spec),
                    _map_shell_uv(zone, s1, t_i, spec),
                    _map_shell_uv(zone, s1, t_in, spec),
                    _map_shell_uv(zone, s0, t_in, spec),
                )
            for loop, uv in zip(f.loops, uv_all):
                loop[uv_layer].uv = uv

    # Tip end-rib chamfer + recessed bulkhead pocket
    tip_chamfer_prof = _scaled_profile(0.988, 0.940)
    tip_recess_prof = _scaled_profile(0.968, 0.875)
    ring_tip_outer = rings[0]
    ring_tip_chamf = [bm.verts.new(ksp_to_blender(x_tip, y, z)) for y, z in tip_chamfer_prof]
    ring_tip_recess = [bm.verts.new(ksp_to_blender(x_tip + 0.022, y, z)) for y, z in tip_recess_prof]

    for i in range(n_loop):
        inext = (i + 1) % n_loop
        f_lip = bm.faces.new([ring_tip_outer[i], ring_tip_outer[inext], ring_tip_chamf[inext], ring_tip_chamf[i]])
        f_lip.smooth = False
        f_lip.material_index = 3
        for loop, (py, pz) in zip(
            f_lip.loops,
            (loop_yz[i], loop_yz[inext], tip_chamfer_prof[inext], tip_chamfer_prof[i]),
        ):
            loop[uv_layer].uv = _map_end_rib_uv(py, pz, spec)

        f_wall = bm.faces.new([ring_tip_chamf[i], ring_tip_chamf[inext], ring_tip_recess[inext], ring_tip_recess[i]])
        f_wall.smooth = False
        f_wall.material_index = 3
        for loop, (py, pz) in zip(
            f_wall.loops,
            (tip_chamfer_prof[i], tip_chamfer_prof[inext], tip_recess_prof[inext], tip_recess_prof[i]),
        ):
            loop[uv_layer].uv = _map_end_rib_uv(py, pz, spec)

    _cap_profile_ring(bm, ring_tip_recess, tip_recess_prof, n_upper, spec, uv_layer=uv_layer, flip=False)
    _add_end_rib_details(bm, uv_layer, spec, x_tip)

    # Root end-cap at x = +0.097
    if not bake_master_single_side:
        _cap_profile_ring(bm, rings[-1], loops_yz[-1], n_upper, spec, uv_layer=uv_layer, flip=True)

    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.normal_update()
    if bake_master_single_side:
        skin_faces = [f for f in bm.faces if f.material_index == 0]
        if skin_faces and sum(f.normal.y for f in skin_faces) > 0.0:
            bmesh.ops.reverse_faces(bm, faces=[f for f in bm.faces if f.material_index in (0, 1, 2)])
            bm.normal_update()
        rib_faces = [f for f in bm.faces if f.material_index == 3 and abs(f.normal.x) > 0.8]
        if rib_faces and sum(f.normal.x for f in rib_faces) > 0.0:
            bmesh.ops.reverse_faces(bm, faces=[f for f in bm.faces if f.material_index == 3])
            bm.normal_update()
    else:
        outer_faces = [f for f in bm.faces if f.calc_center_median().x > x_tip + 0.025]
        bad_top = [f for f in outer_faces if f.calc_center_median().y < -0.02 and f.normal.y > 0.5]
        bad_bot = [f for f in outer_faces if f.calc_center_median().y > +0.02 and f.normal.y < -0.5]
        if bad_top or bad_bot:
            bmesh.ops.reverse_faces(bm, faces=bm.faces)
            bm.normal_update()

    sharp_edges = [
        e for e in bm.edges
        if not e.is_boundary and e.calc_face_angle(0.0) > math.radians(34.0)
    ]
    if sharp_edges:
        bmesh.ops.split_edges(bm, edges=sharp_edges)

    ngons = [f for f in bm.faces if len(f.verts) > 4]
    if ngons:
        bmesh.ops.triangulate(bm, faces=ngons, quad_method="BEAUTY", ngon_method="BEAUTY")

    mesh = bpy.data.meshes.new(name)
    bm.to_mesh(mesh)
    bm.free()
    mesh.calc_loop_triangles()
    mesh.update()
    return mesh


def build_collider_mesh(
    spec: WingPartSpec,
    name: str,
    *,
    front_style: str = "CurvedFront",
    back_style: str = "ElevonBack",
    corner_style: str = "SquareCorner",
) -> Any:
    """Build a clean, watertight, strictly convex low-poly MeshCollider matching `(front, back, corner)`."""
    if corner_style == "SquareCorner" or front_style == "CurvedFront":
        ep = spec.connector_profile(front_style, back_style)
        col_up = collider_profile_upper(ep.upper, front_style, back_style)
        n_up = len(col_up)
        loop_yz = full_closed_profile(col_up)
        n_loop = len(loop_yz)

        bm = bmesh.new()
        ring0 = [bm.verts.new(ksp_to_blender(spec.x_min, y, z)) for y, z in loop_yz]
        ring1 = [bm.verts.new(ksp_to_blender(0.02, y, z)) for y, z in loop_yz]

        for i in range(n_loop):
            inext = (i + 1) % n_loop
            bm.faces.new([ring0[i], ring1[i], ring1[inext], ring0[inext]])

        _cap_profile_ring(bm, ring0, loop_yz, n_up, spec, uv_layer=None, flip=False)
        _cap_profile_ring(bm, ring1, loop_yz, n_up, spec, uv_layer=None, flip=True)

        bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
        bmesh.ops.triangulate(bm, faces=bm.faces)
        mesh = bpy.data.meshes.new(name)
        bm.to_mesh(mesh)
        bm.free()
        mesh.update()
        return mesh

    verts_ksp = collider_vertices_ksp(spec, front_style, back_style, corner_style)
    bm = bmesh.new()
    for p in verts_ksp:
        bm.verts.new(ksp_to_blender(*p))
    bm.verts.ensure_lookup_table()
    bmesh.ops.convex_hull(bm, input=bm.verts)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bmesh.ops.triangulate(bm, faces=bm.faces)
    mesh = bpy.data.meshes.new(name)
    bm.to_mesh(mesh)
    bm.free()
    mesh.update()
    return mesh


# ---------------------------------------------------------------------------
# High-Precision Aerospace Texture Synthesis + Cycles 3D AO/Normal Bake Blend
# ---------------------------------------------------------------------------


def _srgb_to_linear(c: np.ndarray) -> np.ndarray:
    c = np.clip(c, 0.0, 1.0)
    return np.where(c <= 0.04045, c / 12.92, np.power((c + 0.055) / 1.055, 2.4))


def _linear_to_srgb(c: np.ndarray) -> np.ndarray:
    c = np.clip(c, 0.0, 1.0)
    return np.where(c <= 0.0031308, c * 12.92, 1.055 * np.power(c, 1.0 / 2.4) - 0.055)


def _hash2d(ix: np.ndarray, iy: np.ndarray, seed: int = 0) -> np.ndarray:
    n = (ix.astype(np.int64) * 374761393 + iy.astype(np.int64) * 668265263 + seed * 1442695041) & 0xFFFFFFFF
    n = ((n ^ (n >> 13)) * 1274126177) & 0xFFFFFFFF
    n = (n ^ (n >> 16)) & 0xFFFFFFFF
    return (n.astype(np.float32) / 4294967296.0)


def _value_noise_2d(u: np.ndarray, v: np.ndarray, freq_u: float, freq_v: float, seed: int) -> np.ndarray:
    x = u * freq_u
    y = v * freq_v
    ix = np.floor(x).astype(np.int64)
    iy = np.floor(y).astype(np.int64)
    fx = x - ix
    fy = y - iy
    sx = fx * fx * (3.0 - 2.0 * fx)
    sy = fy * fy * (3.0 - 2.0 * fy)
    v00 = _hash2d(ix, iy, seed)
    v10 = _hash2d(ix + 1, iy, seed)
    v01 = _hash2d(ix, iy + 1, seed)
    v11 = _hash2d(ix + 1, iy + 1, seed)
    return (v00 * (1.0 - sx) + v10 * sx) * (1.0 - sy) + (v01 * (1.0 - sx) + v11 * sx) * sy


def _fbm_2d(u: np.ndarray, v: np.ndarray, base_u: float, base_v: float, seed: int, octaves: int = 4) -> np.ndarray:
    out = np.zeros_like(u, dtype=np.float32)
    amp = 0.5
    tot = 0.0
    fu, fv = base_u, base_v
    for k in range(octaves):
        out += amp * _value_noise_2d(u, v, fu, fv, seed + 31 * k)
        tot += amp
        amp *= 0.5
        fu *= 2.0
        fv *= 2.0
    return out / max(tot, 1e-6)


def _height_to_normal(height: np.ndarray, strength: float = 3.2) -> np.ndarray:
    dh_du = np.zeros_like(height, dtype=np.float32)
    dh_dv = np.zeros_like(height, dtype=np.float32)
    dh_du[:, 1:-1] = 0.5 * (height[:, 2:] - height[:, :-2])
    dh_dv[1:-1, :] = 0.5 * (height[2:, :] - height[:-2, :])
    nx = -dh_du * strength
    ny = -dh_dv * strength
    nz = np.ones_like(height, dtype=np.float32)
    inv_len = 1.0 / np.sqrt(nx * nx + ny * ny + nz * nz + 1e-8)
    nrm = np.empty((height.shape[0], height.shape[1], 3), dtype=np.float32)
    nrm[:, :, 0] = 0.5 + 0.5 * (nx * inv_len)
    nrm[:, :, 1] = 0.5 + 0.5 * (ny * inv_len)
    nrm[:, :, 2] = 0.5 + 0.5 * (nz * inv_len)
    return nrm


def _blend_normals_rnm(base_01: np.ndarray, detail_01: np.ndarray) -> np.ndarray:
    t = base_01 * 2.0 - 1.0
    t[:, :, 2] += 1.0
    u = detail_01 * 2.0 - 1.0
    u[:, :, 0] *= -1.0
    u[:, :, 1] *= -1.0
    dot = np.sum(t * u, axis=2, keepdims=True)
    r = t * (dot / np.maximum(t[:, :, 2:3], 1e-4)) - u
    r /= np.sqrt(np.sum(r * r, axis=2, keepdims=True) + 1e-8)
    return np.clip(0.5 + 0.5 * r, 0.0, 1.0)


def _save_png_array(arr: np.ndarray, filepath: Path, *, has_alpha: bool = True) -> None:
    h, w, _ = arr.shape
    filepath.parent.mkdir(parents=True, exist_ok=True)
    img = bpy.data.images.new(
        name=f"__save_{filepath.stem}",
        width=w,
        height=h,
        alpha=has_alpha,
        float_buffer=False,
    )
    img.colorspace_settings.name = "Non-Color"
    img.alpha_mode = "STRAIGHT"
    img.pixels.foreach_set(np.clip(arr, 0.0, 1.0).astype(np.float32).ravel())
    img.filepath_raw = str(filepath)
    img.file_format = "PNG"

    scene = bpy.context.scene
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGBA" if has_alpha else "RGB"
    scene.render.image_settings.color_depth = "8"
    scene.render.image_settings.compression = 15
    img.save()
    bpy.data.images.remove(img)


def _bake_3d_ao_and_normal(spec_master: WingPartSpec, threads: int) -> tuple[np.ndarray, np.ndarray]:
    t0 = time.monotonic()
    scene = bpy.context.scene
    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.render.threads_mode = "FIXED"
    scene.render.threads = max(1, int(threads))
    scene.cycles.use_adaptive_sampling = False
    scene.cycles.use_denoising = False
    scene.cycles.max_bounces = 2
    scene.cycles.diffuse_bounces = 1
    scene.cycles.ao_bounces = 1

    coll = _ensure_collection("BakeMaster")
    mesh = build_wing_mesh(
        spec_master,
        "Proto_BakeMaster_Mesh",
        front_style="CurvedFront",
        back_style="ElevonBack",
        corner_style="SquareCorner",
        bake_master_single_side=True,
    )
    obj = bpy.data.objects.new("Proto_BakeMaster", mesh)
    coll.objects.link(obj)

    mats = []
    for idx in range(4):
        m = bpy.data.materials.new(name=f"__BakeMat_{idx}")
        m.use_nodes = True
        mesh.materials.append(m)
        mats.append(m)

    def _run_pass(bake_type: str, samples: int, fill: tuple[float, float, float, float]) -> np.ndarray:
        scene.cycles.samples = samples
        bake_cfg = scene.render.bake
        bake_cfg.use_selected_to_active = False
        bake_cfg.use_clear = False
        bake_cfg.margin = BAKE_MARGIN
        try:
            bake_cfg.margin_type = "EXTEND"
        except Exception:
            pass
        if bake_type == "NORMAL":
            bake_cfg.normal_space = "TANGENT"
            bake_cfg.normal_r = "POS_X"
            bake_cfg.normal_g = "POS_Y"
            bake_cfg.normal_b = "POS_Z"

        img = bpy.data.images.new(
            name=f"__bake_{bake_type}", width=TEX_SIZE, height=TEX_SIZE, alpha=True, float_buffer=True
        )
        img.colorspace_settings.name = "Non-Color"
        buf = np.empty((TEX_SIZE * TEX_SIZE, 4), dtype=np.float32)
        buf[:, 0], buf[:, 1], buf[:, 2], buf[:, 3] = fill
        img.pixels.foreach_set(buf.ravel())

        for m in mats:
            nodes = m.node_tree.nodes
            tex_node = nodes.get("__BAKE_TARGET__")
            if tex_node is None:
                tex_node = nodes.new("ShaderNodeTexImage")
                tex_node.name = "__BAKE_TARGET__"
            tex_node.image = img
            for n in nodes:
                n.select = False
            tex_node.select = True
            nodes.active = tex_node

        bpy.ops.object.select_all(action="DESELECT")
        obj.select_set(True)
        bpy.context.view_layer.objects.active = obj
        bpy.ops.object.bake(type=bake_type)

        out = np.empty(TEX_SIZE * TEX_SIZE * 4, dtype=np.float32)
        img.pixels.foreach_get(out)
        bpy.data.images.remove(img)
        return out.reshape((TEX_SIZE, TEX_SIZE, 4))

    ao_arr = _run_pass("AO", samples=16, fill=(1.0, 1.0, 1.0, 1.0))
    nrm_arr = _run_pass("NORMAL", samples=4, fill=(0.5, 0.5, 1.0, 1.0))

    bpy.data.objects.remove(obj, do_unlink=True)
    bpy.data.meshes.remove(mesh)
    for m in mats:
        bpy.data.materials.remove(m)
    bpy.data.collections.remove(coll)

    print(f"[Bake3D] Cycles AO + Normal baked ({TEX_SIZE}x{TEX_SIZE}) in {time.monotonic() - t0:.1f}s")
    return ao_arr[:, :, 0], nrm_arr[:, :, :3]


def synthesize_and_save_textures(ao_3d: np.ndarray, nrm_3d: np.ndarray) -> None:
    t0 = time.monotonic()
    H = W = TEX_SIZE
    u_lin = (np.arange(W, dtype=np.float32) + 0.5) / W
    v_lin = (np.arange(H, dtype=np.float32) + 0.5) / H
    U, V = np.meshgrid(u_lin, v_lin)

    white_rgb = np.full((H, W, 3), 0.655, dtype=np.float32)
    white_sm = np.full((H, W), 0.00, dtype=np.float32)
    dark_rgb = np.full((H, W, 3), 0.180, dtype=np.float32)
    dark_sm = np.full((H, W), 0.265, dtype=np.float32)
    height = np.full((H, W), 0.5, dtype=np.float32)

    def _region_coords(key: str, pad: float = 0.014) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        u0, v0, u1, v1 = UV_ATLAS_REGIONS[key]
        mask = (U >= u0 - pad) & (U <= u1 + pad) & (V >= v0 - pad) & (V <= v1 + pad)
        lu = np.clip((U - u0) / (u1 - u0), 0.0, 1.0)
        lv = np.clip((V - v0) / (v1 - v0), 0.0, 1.0)
        return mask, lu, lv

    # 1. MAIN TPS WING SKIN (6 spanwise bays x 6 chordwise rows)
    m_skin, lu, lv = _region_coords("skin", pad=0.012)
    n_bays_u = 6.0
    n_rows_v = 6.0
    bu = np.floor(lu * n_bays_u)
    bv = np.floor(lv * n_rows_v)
    fu = (lu * n_bays_u) - bu
    fv = (lv * n_rows_v) - bv

    major_groove = np.maximum(
        np.clip(1.0 - np.minimum(fu, 1.0 - fu) / 0.011, 0.0, 1.0),
        np.clip(1.0 - np.minimum(fv, 1.0 - fv) / 0.011, 0.0, 1.0),
    )

    sub_u = lu * (n_bays_u * 2.0) + 0.5 * (np.floor(lv * n_rows_v * 2.0) % 2.0)
    sub_v = lv * (n_rows_v * 2.0)
    sbu = np.floor(sub_u)
    sbv = np.floor(sub_v)
    sfu = sub_u - sbu
    sfv = sub_v - sbv
    sub_groove = np.maximum(
        np.clip(1.0 - np.minimum(sfu, 1.0 - sfu) / 0.014, 0.0, 1.0),
        np.clip(1.0 - np.minimum(sfv, 1.0 - sfv) / 0.014, 0.0, 1.0),
    )

    t_rows = 24.0
    t_cols = 24.0
    tv_idx = np.floor(lv * t_rows)
    tu_shifted = lu * t_cols + 0.5 * (tv_idx % 2.0)
    tu_idx = np.floor(tu_shifted)
    tfu = tu_shifted - tu_idx
    tfv = (lv * t_rows) - tv_idx
    tile_edge = np.maximum(
        np.clip(1.0 - np.minimum(tfu, 1.0 - tfu) / 0.055, 0.0, 1.0),
        np.clip(1.0 - np.minimum(tfv, 1.0 - tfv) / 0.055, 0.0, 1.0),
    )
    tile_bevel = np.minimum(
        np.clip(np.minimum(tfu, 1.0 - tfu) / 0.14, 0.0, 1.0),
        np.clip(np.minimum(tfv, 1.0 - tfv) / 0.14, 0.0, 1.0),
    )

    has_hatch = (
        ((bu == 1.0) & (bv == 2.0))
        | ((bu == 2.0) & (bv == 4.0))
        | ((bu == 4.0) & (bv == 2.0))
    )
    hd_u = np.abs(fu - 0.50)
    hd_v = np.abs(fv - 0.50)
    in_hatch = has_hatch & (hd_u < 0.21) & (hd_v < 0.17)
    hatch_rim = has_hatch & (
        ((np.abs(hd_u - 0.21) < 0.013) & (hd_v <= 0.183))
        | ((np.abs(hd_v - 0.17) < 0.013) & (hd_u <= 0.223))
    )

    riv_u = (np.abs(fu - 0.032) < 0.008) | (np.abs(fu - 0.968) < 0.008)
    riv_v_dots = np.abs(((fv * 8.0) % 1.0) - 0.5) < 0.11
    rivets = riv_u & riv_v_dots & (fv > 0.06) & (fv < 0.94)

    streak = _fbm_2d(lu, lv, base_u=42.0, base_v=4.5, seed=101, octaves=4)
    grain = _fbm_2d(lu, lv, base_u=96.0, base_v=96.0, seed=211, octaves=3)
    panel_tone = _hash2d(bu, bv, seed=17) - 0.5
    sub_tone = _hash2d(sbu, sbv, seed=39) - 0.5
    tile_tone = _hash2d(tu_idx, tv_idx, seed=53) - 0.5

    # Calibrated to stock ShuttleWings.dds white delta deck:
    #   Stock flat panels: RGB (0.663, 0.664, 0.663) [169,169,169], seams ~0.55 [141], Alpha = 0.000 (dead matte).
    w_base = (
        0.678
        + 0.022 * panel_tone
        + 0.012 * sub_tone
        + 0.007 * (tile_tone * 0.5)
        - 0.026 * np.clip(streak - 0.45, 0.0, 1.0)
        + 0.012 * (grain - 0.5)
    )
    w_r = np.where(in_hatch, w_base * 1.000 * 0.975, w_base * 1.000)
    w_g = np.where(in_hatch, w_base * 1.002 * 0.975, w_base * 1.002)
    w_b = np.where(in_hatch, w_base * 1.000 * 0.975, w_base * 1.000)
    seam_dark_w = np.clip(0.22 * major_groove + 0.10 * sub_groove + 0.035 * tile_edge, 0.0, 0.30)
    seam_dark_w = np.where(hatch_rim, np.maximum(seam_dark_w, 0.20), seam_dark_w)
    seam_dark_w = np.where(rivets, np.maximum(seam_dark_w, 0.16), seam_dark_w)
    w_r *= 1.0 - seam_dark_w
    w_g *= 1.0 - seam_dark_w
    w_b *= 1.0 - seam_dark_w
    # Dead-matte AFRSI blanket matching stock ShuttleWings.dds (3/255 avoids PNG A=0 RGB-stripping while staying matte)
    w_sm = np.where(in_hatch, 0.020, 0.012)

    # Calibrated to ShuttleWings_Dark.png HRSI tile deck:
    #   Stock dark deck: RGB (0.178, 0.182, 0.190) [45,46,48], tiles ~0.194, grooves ~0.085, Alpha = 0.267 (68/255).
    d_base = (
        0.203
        + 0.042 * tile_tone
        + 0.014 * panel_tone
        - 0.018 * np.clip(streak - 0.45, 0.0, 1.0)
        + 0.015 * (grain - 0.5)
    )
    d_r = d_base * 0.975
    d_g = d_base * 0.995
    d_b = d_base * 1.038
    ti_line = (major_groove > 0.25) & (major_groove < 0.75)
    d_r = np.where(ti_line, d_r + 0.010, d_r)
    d_g = np.where(ti_line, d_g + 0.011, d_g)
    d_b = np.where(ti_line, d_b + 0.013, d_b)
    d_r = np.where(in_hatch, d_r * 1.025, d_r)
    d_g = np.where(in_hatch, d_g * 1.025, d_g)
    d_b = np.where(in_hatch, d_b * 1.035, d_b)
    tile_gap_d = np.clip(0.56 * tile_edge + 0.46 * np.clip((major_groove - 0.55) / 0.45, 0.0, 1.0), 0.0, 0.66)
    tile_gap_d = np.where(hatch_rim, np.maximum(tile_gap_d, 0.50), tile_gap_d)
    d_r *= 1.0 - tile_gap_d
    d_g *= 1.0 - tile_gap_d
    d_b *= 1.0 - tile_gap_d
    d_sm = np.where(in_hatch, 0.290, 0.286 + 0.030 * tile_tone + 0.018 * (0.5 - grain))
    d_sm = np.where(ti_line, 0.260, d_sm)
    d_sm *= 1.0 - 0.60 * tile_edge

    h_skin = (
        0.52
        + 0.07 * tile_bevel
        - 0.24 * major_groove
        - 0.09 * sub_groove
        - 0.14 * tile_edge
        - 0.03 * (grain - 0.5)
    )
    h_skin = np.where(in_hatch, h_skin + 0.03, h_skin)
    h_skin = np.where(hatch_rim, h_skin - 0.26, h_skin)
    h_skin = np.where(rivets, h_skin - 0.16, h_skin)

    white_rgb[m_skin, 0] = w_r[m_skin]
    white_rgb[m_skin, 1] = w_g[m_skin]
    white_rgb[m_skin, 2] = w_b[m_skin]
    white_sm[m_skin] = w_sm[m_skin]
    dark_rgb[m_skin, 0] = d_r[m_skin]
    dark_rgb[m_skin, 1] = d_g[m_skin]
    dark_rgb[m_skin, 2] = d_b[m_skin]
    dark_sm[m_skin] = d_sm[m_skin]
    height[m_skin] = h_skin[m_skin]

    # Load stock ShuttleWings.dds & ShuttleWings_Dark.png up front so RCC skirt, Stock Geometric White,
    # and Dark Thermal RCC sample the exact stock black skirt color, design, and matte glossiness directly!
    dds_ksp = _load_image_raw_rgba(STOCK_WHITE_TEX, flip_v=True)
    dark_stock_ksp = _load_image_raw_rgba(STOCK_DARK_TEX, flip_v=False)
    h_d, w_d, _ = dds_ksp.shape

    def _sample_bilinear_rgba(img_arr: np.ndarray, u_coord: np.ndarray, v_coord: np.ndarray) -> np.ndarray:
        ih, iw, _ = img_arr.shape
        px = np.clip(u_coord * (iw - 1), 0.0, iw - 1.001)
        py = np.clip(v_coord * (ih - 1), 0.0, ih - 1.001)
        x0 = np.floor(px).astype(np.int64)
        y0 = np.floor(py).astype(np.int64)
        x1 = np.minimum(x0 + 1, iw - 1)
        y1 = np.minimum(y0 + 1, ih - 1)
        fx = (px - x0)[:, :, np.newaxis]
        fy = (py - y0)[:, :, np.newaxis]
        c00 = img_arr[y0, x0, :]
        c10 = img_arr[y0, x1, :]
        c01 = img_arr[y1, x0, :]
        c11 = img_arr[y1, x1, :]
        return (c00 * (1.0 - fx) + c10 * fx) * (1.0 - fy) + (c01 * (1.0 - fx) + c11 * fx) * fy

    # 2. STOCK-SAMPLED RCC LEADING EDGE + EXACT-POSITION STOCK JET-BLACK FLUSH SKIRT
    # Measured directly from ShuttleDeltaWing.mu + ShuttleWings.dds at X=0 root seam:
    #   - d = 0.0000..0.6403 m (outer 84% of arc -> lv in [0.160..1.000]): de-skewed ShuttleWings.dds Row 1 RCC blocks
    #   - d = 0.6403..0.7850 m (inner 16% of arc -> lv in [0.000..0.160]): stock flush jet-black trim skirt (14.47 cm)
    # Putting SKIRT_UV_SPLIT = 0.160 matches stock Swept Ogive's RCC edge (64.0 cm) and black skirt edge (78.5 cm)
    # to 0.000 m across the root seam!
    m_le, lu, lv = _region_coords("rcc_le", pad=0.012)
    skirt_split = SKIRT_UV_SPLIT
    lv_rcc = np.clip((lv - skirt_split) / (1.0 - skirt_split), 0.0, 1.0)
    u_src = 0.0090 + lu * (0.6987 - 0.0090)
    v_collar_src = (168.0 - 102.0 * u_src) / 2048.0
    v_nose_src = 20.0 / 2048.0
    v_src = v_collar_src * (1.0 - lv_rcc) + v_nose_src * lv_rcc

    stock_rcc_w = _sample_bilinear_rgba(dds_ksp, u_src, v_src)
    stock_rcc_d = _sample_bilinear_rgba(dark_stock_ksp, u_src, v_src)

    # Stock Swept Ogive flush jet-black skirt profile across lv in [0.00 .. 0.23]:
    #   0.000..0.022 : crisp black groove at white-skin border (RGB ~14)
    #   0.022..0.185 : sleek dark charcoal-black flush skirt (RGB ~21 -> 26, subtle grain)
    #   0.185..0.215 : subtle stock beveled lip highlight (RGB ~39)
    #   0.215..0.235 : crisp black seam dividing skirt from grey RCC blocks (RGB ~13)
    skirt_grain = _fbm_2d(lu, lv, base_u=64.0, base_v=24.0, seed=613, octaves=3)
    t_sk = np.clip(lv / skirt_split, 0.0, 1.0)
    sk_border_in = np.clip(1.0 - t_sk / 0.10, 0.0, 1.0)
    sk_lip_hl = np.clip(1.0 - np.abs(t_sk - 0.86) / 0.09, 0.0, 1.0)
    sk_seam_out = np.clip(1.0 - np.abs(lv - skirt_split) / 0.014, 0.0, 1.0)
    sk_val_w = (
        0.088 + 0.016 * t_sk + 0.055 * sk_lip_hl + 0.010 * (skirt_grain - 0.5)
    ) * (1.0 - 0.45 * sk_border_in) * (1.0 - 0.48 * sk_seam_out)
    sk_val_d = (
        0.078 + 0.014 * t_sk + 0.048 * sk_lip_hl + 0.009 * (skirt_grain - 0.5)
    ) * (1.0 - 0.45 * sk_border_in) * (1.0 - 0.48 * sk_seam_out)
    # Stock black skirt alpha (satin-matte ~65..78/255, dropping to ~10 in grooves)
    sk_sm = (0.28 + 0.04 * sk_lip_hl) * (1.0 - 0.85 * np.maximum(sk_border_in, sk_seam_out))

    in_skirt = lv < skirt_split
    rcc_blend = np.clip((lv - (skirt_split - 0.008)) / 0.016, 0.0, 1.0)
    rcc_blend3 = rcc_blend[:, :, np.newaxis]

    rcc_w_rgb = np.clip(stock_rcc_w[:, :, :3] * 0.83, 0.0, 1.0) * (1.0 - 0.45 * sk_seam_out[:, :, np.newaxis])
    sk_w_rgb = np.stack([sk_val_w, sk_val_w, sk_val_w], axis=2)
    final_le_w = sk_w_rgb * (1.0 - rcc_blend3) + rcc_w_rgb * rcc_blend3
    final_le_w_sm = sk_sm * (1.0 - rcc_blend) + np.clip(stock_rcc_w[:, :, 3] * 0.78, 0.06, 0.24) * rcc_blend

    rcc_d_rgb = np.clip(stock_rcc_d[:, :, :3] * 0.88, 0.0, 1.0) * (1.0 - 0.45 * sk_seam_out[:, :, np.newaxis])
    sk_d_rgb = np.stack([sk_val_d * 0.98, sk_val_d * 1.00, sk_val_d * 1.03], axis=2)
    final_le_d = sk_d_rgb * (1.0 - rcc_blend3) + rcc_d_rgb * rcc_blend3
    final_le_d_sm = sk_sm * (1.0 - rcc_blend) + np.clip(stock_rcc_d[:, :, 3] * 0.78, 0.06, 0.25) * rcc_blend

    white_rgb[m_le, :3] = final_le_w[m_le, :3]
    white_sm[m_le] = np.clip(final_le_w_sm, 0.04, 0.32)[m_le]

    dark_rgb[m_le, :3] = final_le_d[m_le, :3]
    dark_sm[m_le] = np.clip(final_le_d_sm, 0.04, 0.32)[m_le]

    # Keep RCC skirt normal map completely flush/smooth (0.50) matching stock KSP/Specular (zero artificial ridge!)
    height[m_le] = 0.50

    # 3. TRAILING EDGE TRIM (calibrated to stock ShuttleDeltaWing jet-black TE: RGB ~0.100 [25-26], Alpha ~0.35)
    m_te, lu, lv = _region_coords("te_trim", pad=0.012)
    te_idx = np.floor(lu * 6.0)
    te_fu = (lu * 6.0) - te_idx
    te_gap = np.clip(1.0 - np.minimum(te_fu, 1.0 - te_fu) / 0.016, 0.0, 1.0)
    cove_groove = np.clip(1.0 - np.abs(lv - 0.36) / 0.045, 0.0, 1.0)
    shoulder_seam = np.clip(1.0 - np.abs(lv - 0.92) / 0.040, 0.0, 1.0)
    te_grain = _fbm_2d(lu, lv, base_u=64.0, base_v=16.0, seed=173, octaves=3)
    te_tone = _hash2d(te_idx, np.ones_like(te_idx), seed=97) - 0.5

    te_val = 0.104 + 0.014 * te_tone + 0.012 * lv + 0.010 * (te_grain - 0.5)
    te_dark = np.clip(0.45 * te_gap + 0.40 * cove_groove + 0.42 * shoulder_seam, 0.0, 0.58)
    for target_rgb, target_sm, tint in (
        (white_rgb, white_sm, (1.00, 1.00, 1.00)),
        (dark_rgb, dark_sm, (0.98, 1.00, 1.01)),
    ):
        target_rgb[m_te, 0] = (te_val * (1.0 - te_dark) * tint[0])[m_te]
        target_rgb[m_te, 1] = (te_val * (1.0 - te_dark) * tint[1])[m_te]
        target_rgb[m_te, 2] = (te_val * (1.0 - te_dark) * tint[2])[m_te]
        target_sm[m_te] = ((0.34 + 0.03 * lv) * (1.0 - 0.55 * te_dark))[m_te]
    height[m_te] = (0.50 - 0.24 * te_gap - 0.22 * cove_groove - 0.20 * shoulder_seam + 0.02 * (te_grain - 0.5))[m_te]

    # 4. END-RIB BULKHEAD & STRUCTURAL SPLICE FACES (calibrated to stock root_cap: median ~0.20, Alpha ~0.09)
    m_rib, lu, lv = _region_coords("end_rib", pad=0.012)
    rib_grain = _fbm_2d(lu, lv, base_u=28.0, base_v=84.0, seed=241, octaves=3)
    on_pad1 = (np.abs(lv - 0.30) < 0.072) & (np.abs(lu - 0.50) < 0.32)
    on_pad2 = (np.abs(lv - 0.68) < 0.072) & (np.abs(lu - 0.50) < 0.32)
    on_web = (lv > 0.23) & (lv < 0.75) & (np.abs(lu - 0.50) < 0.09)
    on_hardware = on_pad1 | on_pad2 | on_web

    bolts = np.zeros_like(m_rib)
    for pv in (0.30, 0.68):
        for dv in (-0.042, +0.042):
            for du in (-0.21, +0.21):
                bolts |= (((lu - (0.50 + du)) / 0.042) ** 2 + ((lv - (pv + dv)) / 0.014) ** 2) < 1.0

    rib_w = np.where(bolts, 0.10, np.where(on_hardware, 0.35, 0.22) + 0.025 * (rib_grain - 0.5))
    rib_d = np.where(bolts, 0.08, np.where(on_hardware, 0.27, 0.16) + 0.020 * (rib_grain - 0.5))

    white_rgb[m_rib, 0] = (rib_w * 0.99)[m_rib]
    white_rgb[m_rib, 1] = (rib_w * 1.00)[m_rib]
    white_rgb[m_rib, 2] = (rib_w * 1.01)[m_rib]
    white_sm[m_rib] = np.where(on_hardware, 0.18, 0.09)[m_rib]

    dark_rgb[m_rib, 0] = (rib_d * 0.97)[m_rib]
    dark_rgb[m_rib, 1] = (rib_d * 0.99)[m_rib]
    dark_rgb[m_rib, 2] = (rib_d * 1.04)[m_rib]
    dark_sm[m_rib] = np.where(on_hardware, 0.16, 0.09)[m_rib]
    height[m_rib] = (np.where(on_hardware, 0.58, 0.46) - np.where(bolts, 0.24, 0.0) + 0.02 * (rib_grain - 0.5))[m_rib]

    # 5. TRUE STOCK GEOMETRIC WHITE VARIANT (derived from stock ShuttleWings.dds) + MATCHED GEOMETRIC NORMAL MAP
    # Extracts authentic Porkjet matte deck grain & tonal spectrum directly from ShuttleWings.dds, then builds
    # irregular aerospace geometric panels, beveled seam shading, nested rectangular access plates, and seam-
    # intersection diamond hatches whose horizontal spar lines align directly with ShuttleDeltaWing's root seams!
    stock_white_rgb = white_rgb.copy()
    stock_white_sm = white_sm.copy()
    height_stock = height.copy()

    # Sample clean seamless Porkjet deck patch from ShuttleWings.dds (U in [0.09..0.33], V in [0.68..0.88])
    patch_raw = dds_ksp[int(0.68 * h_d) : int(0.88 * h_d), int(0.09 * w_d) : int(0.33 * w_d), :3]
    # Mirror-tile the authentic Porkjet patch so it tiles 100% seamlessly with zero seam discontinuities
    patch_mirror = np.concatenate(
        [
            np.concatenate([patch_raw, patch_raw[:, ::-1, :]], axis=1),
            np.concatenate([patch_raw[::-1, :, :], patch_raw[::-1, ::-1, :]], axis=1),
        ],
        axis=0,
    )
    pm_h, pm_w, _ = patch_mirror.shape

    m_skin, lu, lv = _region_coords("skin", pad=0.012)
    # Sample authentic mirrored ShuttleWings.dds brushwork & micro-grain at 1:1 physical scale
    pu_idx = np.floor((lu * 2.25 * pm_w) % pm_w).astype(np.int64)
    pv_idx = np.floor((lv * 2.25 * pm_h) % pm_h).astype(np.int64)
    dds_tile_rgb = patch_mirror[pv_idx, pu_idx, :]
    dds_mean = float(patch_raw.mean())
    # Pure high/mid-frequency authentic Porkjet surface grain centered at 0
    dds_grain_delta = dds_tile_rgb - dds_mean

    # Irregular Porkjet aerospace geometric panel layout:
    # Horizontal spar seams aligned directly to ShuttleDeltaWing root seams (lv = 0.042, 0.441, 0.805)
    # plus secondary structural stringers (0.245, 0.630)
    h_seams = (0.042, 0.245, 0.441, 0.630, 0.805)
    # Non-uniform staggered spanwise rib breaks per chordwise band (avoids uniform bathroom-tile grid!)
    v_breaks_by_band: tuple[tuple[float, ...], ...] = (
        (0.18, 0.48, 0.78),                 # Band 0: aft trim strip [0.000..0.042]
        (0.16, 0.37, 0.62, 0.83),           # Band 1: [0.042..0.245]
        (0.26, 0.51, 0.72, 0.91),           # Band 2: [0.245..0.441]
        (0.14, 0.36, 0.58, 0.84),           # Band 3: [0.441..0.630]
        (0.22, 0.47, 0.72, 0.89),           # Band 4: [0.630..0.805]
        (0.19, 0.44, 0.68, 0.86),           # Band 5: fwd collar band [0.805..1.000]
    )

    band_idx = np.zeros_like(lv, dtype=np.int64)
    for k_h, vh in enumerate(h_seams):
        band_idx = np.where(lv >= vh, k_h + 1, band_idx)

    # Compute per-pixel irregular panel ID and signed distance to nearest horizontal/vertical panel seam
    panel_col = np.zeros_like(lu, dtype=np.int64)
    d_h_signed = np.full_like(lv, 1.0, dtype=np.float32)
    d_v_signed = np.full_like(lu, 1.0, dtype=np.float32)
    d_h_abs = np.full_like(lv, 1.0, dtype=np.float32)
    d_v_abs = np.full_like(lu, 1.0, dtype=np.float32)

    for vh in h_seams:
        sd = lv - vh
        ad = np.abs(sd)
        closer = ad < d_h_abs
        d_h_abs = np.where(closer, ad, d_h_abs)
        d_h_signed = np.where(closer, sd, d_h_signed)

    # Also treat panel borders at lu=0/1 and lv=0/1 cleanly
    for b_id, breaks in enumerate(v_breaks_by_band):
        in_b = band_idx == b_id
        col_local = np.zeros_like(lu, dtype=np.int64)
        dv_min = np.full_like(lu, 1.0, dtype=np.float32)
        dv_sgn = np.full_like(lu, 1.0, dtype=np.float32)
        for c_k, uv_b in enumerate(breaks):
            col_local = np.where(lu >= uv_b, c_k + 1, col_local)
            sd = lu - uv_b
            ad = np.abs(sd)
            closer = ad < dv_min
            dv_min = np.where(closer, ad, dv_min)
            dv_sgn = np.where(closer, sd, dv_sgn)
        panel_col = np.where(in_b, col_local, panel_col)
        d_v_abs = np.where(in_b, dv_min, d_v_abs)
        d_v_signed = np.where(in_b, dv_sgn, d_v_signed)

    # Add two subtle diagonal structural brace seams (Porkjet's signature diagonal wing-spar lines!)
    # Restricted cleanly to bands 1..4 so they terminate crisply on horizontal spar lines
    diag1_sd = ((lu - 0.37) + (lv - 0.245)) * 0.7071
    in_diag1 = (band_idx == 1) & (lu >= 0.16) & (lu <= 0.37)
    diag2_sd = ((lu - 0.72) - (lv - 0.630)) * 0.7071
    in_diag2 = (band_idx == 4) & (lu >= 0.72) & (lu <= 0.89)
    d_diag_abs = np.where(in_diag1, np.abs(diag1_sd), np.where(in_diag2, np.abs(diag2_sd), 1.0))
    # Split panel ID across diagonal seams so each triangle has distinct subtle tonal step
    diag_side = np.where(in_diag1 & (diag1_sd > 0.0), 10, np.where(in_diag2 & (diag2_sd > 0.0), 20, 0))

    # Signature Porkjet small nested rectangular access plates & seam-intersection diamond inspection hatches
    hatch_groove = np.zeros_like(lu, dtype=np.float32)
    hatch_tone = np.zeros_like(lu, dtype=np.float32)
    hatch_h = np.zeros_like(lu, dtype=np.float32)

    rect_plates = (
        # (u0, v0, u1, v1, tone_delta)
        (0.035, 0.055, 0.088, 0.135, -0.016),   # Aft-root nested plate 1 (matches ShuttleWings.dds top-left!)
        (0.100, 0.055, 0.140, 0.095, +0.014),   # Aft-root nested square 2
        (0.525, 0.275, 0.605, 0.345, -0.014),   # Mid-wing access bay
        (0.215, 0.665, 0.295, 0.735, +0.015),   # Forward inspection hatch
        (0.765, 0.105, 0.818, 0.175, -0.012),   # Outboard aft service panel
    )
    for ru0, rv0, ru1, rv1, td in rect_plates:
        in_r = (lu >= ru0) & (lu <= ru1) & (lv >= rv0) & (lv <= rv1)
        du_e = np.minimum(np.abs(lu - ru0), np.abs(lu - ru1))
        dv_e = np.minimum(np.abs(lv - rv0), np.abs(lv - rv1))
        in_u = (lu >= ru0 - 0.003) & (lu <= ru1 + 0.003)
        in_v = (lv >= rv0 - 0.003) & (lv <= rv1 + 0.003)
        rim = np.maximum(
            np.where(in_v, np.clip(1.0 - du_e / 0.0028, 0.0, 1.0), 0.0),
            np.where(in_u, np.clip(1.0 - dv_e / 0.0028, 0.0, 1.0), 0.0),
        )
        hatch_groove = np.maximum(hatch_groove, rim)
        hatch_tone = np.where(in_r, td, hatch_tone)
        hatch_h = np.where(in_r, 0.018, hatch_h)

    # Small square inspection diamonds centered right on major spar intersections (iconic ShuttleWings.dds detail!)
    for du_c, dv_c, r_d in ((0.36, 0.441, 0.019), (0.72, 0.805, 0.018)):
        d_manh = np.abs(lu - du_c) + np.abs(lv - dv_c)
        in_dm = d_manh <= r_d
        dm_rim = np.clip(1.0 - np.abs(d_manh - r_d) / 0.0032, 0.0, 1.0)
        hatch_groove = np.maximum(hatch_groove, dm_rim)
        hatch_tone = np.where(in_dm, -0.020, hatch_tone)
        hatch_h = np.where(in_dm, -0.015, hatch_h)

    # Seam groove & Porkjet bevel shading (crisp dark groove + subtle bright rim highlight + soft shadow gradient)
    seam_w = 0.0028
    g_h = np.clip(1.0 - d_h_abs / seam_w, 0.0, 1.0)
    g_v = np.clip(1.0 - d_v_abs / seam_w, 0.0, 1.0)
    g_d = np.clip(1.0 - d_diag_abs / seam_w, 0.0, 1.0)
    geo_groove = np.maximum(np.maximum(g_h, g_v), np.maximum(g_d, hatch_groove))

    # Subtle Porkjet panel-edge bevel highlight (+0.022 on positive side) & soft ambient gradient (-0.016 on negative side)
    bevel_h = (
        0.022 * np.clip(1.0 - np.abs(d_h_signed - 0.0045) / 0.0045, 0.0, 1.0)
        - 0.016 * np.clip(1.0 - np.abs(d_h_signed + 0.0055) / 0.0065, 0.0, 1.0)
    )
    bevel_v = (
        0.018 * np.clip(1.0 - np.abs(d_v_signed - 0.0045) / 0.0045, 0.0, 1.0)
        - 0.014 * np.clip(1.0 - np.abs(d_v_signed + 0.0055) / 0.0065, 0.0, 1.0)
    )

    # Distinct subtle per-panel tonal variation + gentle reentry airflow streaks + edge wear near RCC/TE
    geo_panel_tone = (_hash2d(panel_col + diag_side, band_idx, seed=71) - 0.5) * 0.044
    s_broad = _fbm_2d(lu, lv, base_u=6.0, base_v=6.0, seed=307, octaves=3)
    s_streak = _fbm_2d(lu, lv, base_u=38.0, base_v=4.2, seed=409, octaves=4)
    edge_soot = 0.006 * (np.clip((lv - 0.90) / 0.10, 0.0, 1.0) + 0.6 * np.clip((0.08 - lv) / 0.08, 0.0, 1.0))

    sw_base = (
        dds_mean
        + geo_panel_tone
        + hatch_tone
        + bevel_h
        + bevel_v
        + 0.016 * (s_broad - 0.5)
        - 0.022 * np.clip(s_streak - 0.46, 0.0, 1.0)
        - edge_soot
    )
    seam_dark_sw = np.clip(0.19 * geo_groove, 0.0, 0.24)
    for c_i in range(3):
        ch_val = np.clip((sw_base + dds_grain_delta[:, :, c_i]) * (1.0 - seam_dark_sw), 0.0, 1.0)
        stock_white_rgb[m_skin, c_i] = ch_val[m_skin]
    stock_white_sm[m_skin] = 0.012

    # Matched subtle normal map for Stock Geometric White (only geometric seams & hatches, zero 24x24 tiles!)
    h_stock_skin = (
        0.50
        + hatch_h
        - 0.18 * geo_groove
        + 0.012 * (bevel_h + bevel_v) * 15.0
        - 0.012 * (dds_grain_delta[:, :, 0] * 4.0)
    )
    height_stock[m_skin] = h_stock_skin[m_skin]

    # 6. BLEND 3D CYCLES AO/NORMAL & SAVE ALL 5 SHARED OOPS WING TEXTURES
    # Keep ao_gain = 1.0 on rcc_le because stock ShuttleWings.dds RCC skirt already carries its authentic shading!
    ao_clipped = np.clip(ao_3d[:, :, np.newaxis], 0.0, 1.0)
    ao_gain = np.where(m_le[:, :, np.newaxis], 1.0, 0.74 + 0.26 * ao_clipped)
    white_final = _linear_to_srgb(_srgb_to_linear(white_rgb) * ao_gain)
    stock_white_final = _linear_to_srgb(_srgb_to_linear(stock_white_rgb) * ao_gain)
    dark_final = _linear_to_srgb(_srgb_to_linear(dark_rgb) * ao_gain)

    detail_nrm = _height_to_normal(height, strength=3.4)
    combined_nrm = _blend_normals_rnm(np.clip(nrm_3d, 0.0, 1.0), detail_nrm)
    # Keep rcc_le normal flat (0.5, 0.5, 1.0) so the dark skirt sits 100% flush with zero synthetic ridge!
    combined_nrm[m_le, 0] = 0.5
    combined_nrm[m_le, 1] = 0.5
    combined_nrm[m_le, 2] = 1.0

    detail_stock_nrm = _height_to_normal(height_stock, strength=2.6)
    combined_stock_nrm = _blend_normals_rnm(np.clip(nrm_3d, 0.0, 1.0), detail_stock_nrm)
    combined_stock_nrm[m_le, 0] = 0.5
    combined_stock_nrm[m_le, 1] = 0.5
    combined_stock_nrm[m_le, 2] = 1.0

    white_rgba = np.empty((H, W, 4), dtype=np.float32)
    white_rgba[:, :, :3] = np.clip(white_final, 0.0, 1.0)
    white_rgba[:, :, 3] = np.clip(white_sm, 0.0, 0.85)

    stock_white_rgba = np.empty((H, W, 4), dtype=np.float32)
    stock_white_rgba[:, :, :3] = np.clip(stock_white_final, 0.0, 1.0)
    stock_white_rgba[:, :, 3] = np.clip(stock_white_sm, 0.0, 0.85)

    dark_rgba = np.empty((H, W, 4), dtype=np.float32)
    dark_rgba[:, :, :3] = np.clip(dark_final, 0.0, 1.0)
    dark_rgba[:, :, 3] = np.clip(dark_sm, 0.0, 0.85)

    nrm_rgba = np.ones((H, W, 4), dtype=np.float32)
    nrm_rgba[:, :, :3] = combined_nrm

    nrm_stock_rgba = np.ones((H, W, 4), dtype=np.float32)
    nrm_stock_rgba[:, :, :3] = combined_stock_nrm

    PARTS_OUT_DIR.mkdir(parents=True, exist_ok=True)
    DEBUG_OUT_DIR.mkdir(parents=True, exist_ok=True)
    _save_png_array(white_rgba, PARTS_OUT_DIR / f"{DIFF_WHITE_STEM}.png", has_alpha=True)
    _save_png_array(stock_white_rgba, PARTS_OUT_DIR / f"{DIFF_STOCK_WHITE_STEM}.png", has_alpha=True)
    _save_png_array(dark_rgba, PARTS_OUT_DIR / f"{DIFF_DARK_STEM}.png", has_alpha=True)
    _save_png_array(nrm_rgba, PARTS_OUT_DIR / f"{NRM_STEM}.png", has_alpha=False)
    _save_png_array(nrm_stock_rgba, PARTS_OUT_DIR / f"{NRM_STOCK_STEM}.png", has_alpha=False)

    # Clean up deprecated v1 smooth-white filenames if present
    for old_name in ("bigs_wings_smooth_white_DIFF.png", "bigs_wings_smooth_NRM.png"):
        (PARTS_OUT_DIR / old_name).unlink(missing_ok=True)

    # 7. GENERATE `GameData/OOPS_Patches/Textures/ShuttleWings_WhiteTiled.png` FOR ALL 5 STOCK BIG-S PARTS
    # Uses the exact pixel-accurate white-TPS mask (derived from ShuttleWings.dds vs ShuttleWings_Dark.png)
    # and paints our exact Shuttle White (Tiled) 6-bay quilted AFRSI pattern at exact 7.032 m/UV physical scale
    # (7.091 bays/UV, aligned to Delta root U=0.0043 & TE V=0.9497) while preserving 100% of dark RCC/trim/caps!
    dds_luma = 0.299 * dds_ksp[:, :, 0] + 0.587 * dds_ksp[:, :, 1] + 0.114 * dds_ksp[:, :, 2]
    diff_dk = np.linalg.norm(dds_ksp[:, :, :3] - dark_stock_ksp[:, :, :3], axis=2)
    # Crisp anti-aliased mask restricted strictly to the white TPS deck islands across all 5 stock parts
    white_tps_mask = np.where(diff_dk > 0.10, np.clip((dds_luma - 0.34) / 0.14, 0.0, 1.0), 0.0).astype(np.float32)

    # Exact physical meter scale matching oopsBigSWingSquare (1 bay = 0.9917 m, ShuttleWings.dds = 7.032 m/UV)
    bays_per_uv = 7.032 / (5.95 / 6.0)  # 7.09109 bays per full UV unit
    tu_st = (U - 0.0043) * bays_per_uv
    tv_st = (0.9497 - V) * bays_per_uv

    st_bu = np.floor(tu_st)
    st_bv = np.floor(tv_st)
    st_fu = tu_st - st_bu
    st_fv = tv_st - st_bv
    st_major = np.maximum(
        np.clip(1.0 - np.minimum(st_fu, 1.0 - st_fu) / 0.011, 0.0, 1.0),
        np.clip(1.0 - np.minimum(st_fv, 1.0 - st_fv) / 0.011, 0.0, 1.0),
    )

    st_sub_v = tv_st * 2.0
    st_sub_u = tu_st * 2.0 + 0.5 * (np.floor(st_sub_v) % 2.0)
    st_sbu = np.floor(st_sub_u)
    st_sbv = np.floor(st_sub_v)
    st_sfu = st_sub_u - st_sbu
    st_sfv = st_sub_v - st_sbv
    st_sub = np.maximum(
        np.clip(1.0 - np.minimum(st_sfu, 1.0 - st_sfu) / 0.014, 0.0, 1.0),
        np.clip(1.0 - np.minimum(st_sfv, 1.0 - st_sfv) / 0.014, 0.0, 1.0),
    )

    st_tv_idx = np.floor(tv_st * 4.0)
    st_tu_sh = tu_st * 4.0 + 0.5 * (st_tv_idx % 2.0)
    st_tu_idx = np.floor(st_tu_sh)
    st_tfu = st_tu_sh - st_tu_idx
    st_tfv = (tv_st * 4.0) - st_tv_idx
    st_tile = np.maximum(
        np.clip(1.0 - np.minimum(st_tfu, 1.0 - st_tfu) / 0.055, 0.0, 1.0),
        np.clip(1.0 - np.minimum(st_tfv, 1.0 - st_tfv) / 0.055, 0.0, 1.0),
    )

    st_riv_u = (np.abs(st_fu - 0.032) < 0.008) | (np.abs(st_fu - 0.968) < 0.008)
    st_riv_v = np.abs(((st_fv * 8.0) % 1.0) - 0.5) < 0.11
    st_rivets = st_riv_u & st_riv_v & (st_fv > 0.06) & (st_fv < 0.94)

    st_streak = _fbm_2d(U, V, base_u=48.0, base_v=5.5, seed=101, octaves=4)
    st_grain = _fbm_2d(U, V, base_u=112.0, base_v=112.0, seed=211, octaves=3)
    st_ptone = _hash2d(st_bu, st_bv, seed=17) - 0.5
    st_stone = _hash2d(st_sbu, st_sbv, seed=39) - 0.5
    st_ttone = _hash2d(st_tu_idx, st_tv_idx, seed=53) - 0.5

    # Match exact OOPS Shuttle White (Tiled) luminance & AO floor so stock + OOPS blend 100% seamlessly
    st_base = (
        0.676
        + 0.022 * st_ptone
        + 0.012 * st_stone
        + 0.007 * (st_ttone * 0.5)
        - 0.024 * np.clip(st_streak - 0.45, 0.0, 1.0)
        + 0.012 * (st_grain - 0.5)
    )
    st_seam = np.clip(0.22 * st_major + 0.10 * st_sub + 0.035 * st_tile, 0.0, 0.30)
    st_seam = np.where(st_rivets, np.maximum(st_seam, 0.16), st_seam)
    st_tiled_rgb = np.empty((H, W, 3), dtype=np.float32)
    st_tiled_rgb[:, :, 0] = np.clip(st_base * (1.0 - st_seam) * 1.000, 0.0, 1.0)
    st_tiled_rgb[:, :, 1] = np.clip(st_base * (1.0 - st_seam) * 1.002, 0.0, 1.0)
    st_tiled_rgb[:, :, 2] = np.clip(st_base * (1.0 - st_seam) * 1.000, 0.0, 1.0)

    stock_tiled_rgba = dds_ksp.copy()
    m3 = white_tps_mask[:, :, np.newaxis]
    stock_tiled_rgba[:, :, :3] = dds_ksp[:, :, :3] * (1.0 - m3) + st_tiled_rgb * m3
    # Keep matte Alpha=3/255 on white tiled deck (prevents PNG A=0 RGB stripping while matching OOPS matte white)
    stock_tiled_rgba[:, :, 3] = dds_ksp[:, :, 3] * (1.0 - white_tps_mask) + 0.012 * white_tps_mask
    _save_png_array(stock_tiled_rgba, STOCK_WHITE_TILED_TEX, has_alpha=True)

    def _down4(img_rgba: np.ndarray) -> np.ndarray:
        return img_rgba.reshape((512, 4, 512, 4, 4)).mean(axis=(1, 3))

    q_tl = _down4(stock_white_rgba)
    q_tr = _down4(white_rgba)
    q_bl = _down4(dark_rgba)
    q_br = _down4(nrm_stock_rgba)
    preview = np.ones((1024, 1024, 4), dtype=np.float32)
    preview[512:1024, 0:512, :3] = q_tl[:, :, :3]
    preview[512:1024, 512:1024, :3] = q_tr[:, :, :3]
    preview[0:512, 0:512, :3] = q_bl[:, :, :3]
    preview[0:512, 512:1024, :3] = q_br[:, :, :3]
    preview[511:513, :, :3] = 0.08
    preview[:, 511:513, :3] = 0.08
    _save_png_array(preview, DEBUG_OUT_DIR / "bigs_wings_atlas_preview.png", has_alpha=False)

    w_a = white_rgba[:, :, 3] * 255.0
    sw_a = stock_white_rgba[:, :, 3] * 255.0
    d_a = dark_rgba[:, :, 3] * 255.0
    print(
        f"[Textures] Saved {DIFF_WHITE_STEM}.png (A {w_a.min():.0f}/{w_a.mean():.0f}/{w_a.max():.0f}), "
        f"{DIFF_STOCK_WHITE_STEM}.png (A {sw_a.min():.0f}/{sw_a.mean():.0f}/{sw_a.max():.0f}), "
        f"{DIFF_DARK_STEM}.png (A {d_a.min():.0f}/{d_a.mean():.0f}/{d_a.max():.0f}), "
        f"{NRM_STEM}.png, {NRM_STOCK_STEM}.png + {STOCK_WHITE_TILED_TEX.name} in {time.monotonic() - t0:.1f}s"
    )


# ---------------------------------------------------------------------------
# Right-Angle Big-S Delta Wing Mesh, Convex Collider & Unity Winding Verifier
# ---------------------------------------------------------------------------


def _delta_segment_zone(i0: int, i1: int, n_upper: int, st: DeltaStation) -> str:
    u0 = i0 if i0 < n_upper else (2 * n_upper - 2 - i0)
    u1 = i1 if i1 < n_upper else (2 * n_upper - 2 - i1)
    lo, hi = min(u0, u1), max(u0, u1)
    if hi <= st.te_end:
        return st.te_zone
    if lo >= st.skin_end:
        return st.le_zone
    return "skin"


def _map_delta_skin_uv(
    x: float,
    y: float,
    spec: DeltaWingPartSpec,
    *,
    y_skin_lo: float,
    y_skin_hi: float,
) -> tuple[float, float]:
    """Planar physical-meter UV projection on main TPS skin for 1:1 grid alignment with square/rect connectors."""
    u0, v0, u1, v1 = UV_ATLAS_REGIONS["skin"]
    s_u = max(0.0, min(1.0, -x / spec.uv_span_ref_m))
    t_v = max(0.0, min(1.0, (y - y_skin_lo) / max(y_skin_hi - y_skin_lo, 1e-6)))
    u = u0 + s_u * (u1 - u0)
    v_lo = 0.5 * (1.0 - spec.uv_chord_frac)
    v = v0 + (v_lo + t_v * spec.uv_chord_frac) * (v1 - v0)
    return (u, v)


def _map_delta_end_rib_uv(y: float, z: float, y_min: float, chord: float) -> tuple[float, float]:
    u0, v0, u1, v1 = UV_ATLAS_REGIONS["end_rib"]
    pad_u = 0.03 * (u1 - u0)
    pad_v = 0.02 * (v1 - v0)
    nu = max(0.0, min(1.0, 0.5 + 0.5 * (z / HALF_THICKNESS_M)))
    nv = max(0.0, min(1.0, (y - y_min) / max(chord, 1e-4)))
    return (
        u0 + pad_u + nu * (u1 - u0 - 2.0 * pad_u),
        v0 + pad_v + nv * (v1 - v0 - 2.0 * pad_v),
    )


def _cap_delta_ring(
    bm: Any,
    ring: Sequence[Any],
    prof: Sequence[tuple[float, float]],
    n_upper: int,
    *,
    uv_layer: Any,
    y_min: float,
    chord: float,
    zone: str = "end_rib",
    flip: bool = False,
) -> None:
    """Cap a closed symmetric delta profile ring with zero collinear/degenerate triangles."""
    n_loop = len(ring)

    def _uv_pt(py: float, pz: float) -> tuple[float, float]:
        if zone == "rcc_le":
            u0, v0, u1, v1 = UV_ATLAS_REGIONS["rcc_le"]
            return (u1 - 0.02 * (u1 - u0), v0 + 0.72 * (v1 - v0))
        return _map_delta_end_rib_uv(py, pz, y_min, chord)

    def _emit(indices: Sequence[int]) -> None:
        seq = list(reversed(indices)) if flip else list(indices)
        f = bm.faces.new([ring[idx] for idx in seq])
        f.smooth = False
        f.material_index = 0
        for loop, idx in zip(f.loops, seq):
            loop[uv_layer].uv = _uv_pt(*prof[idx])

    te_flat = abs(prof[1][0] - prof[0][0]) < 1e-4
    le_flat = abs(prof[n_upper - 1][0] - prof[n_upper - 2][0]) < 1e-4

    if te_flat:
        _emit((0, 1, 2))
        _emit((0, 2, n_loop - 2))
        _emit((0, n_loop - 2, n_loop - 1))
        k_start = 2
    else:
        _emit((0, 1, n_loop - 1))
        k_start = 1

    k_end = (n_upper - 3) if le_flat else (n_upper - 2)
    for k in range(k_start, k_end):
        lo_k = n_loop - k
        lo_kn = n_loop - (k + 1)
        _emit((k, k + 1, lo_kn, lo_k))

    if le_flat:
        u_in = n_upper - 3
        u_top = n_upper - 2
        u_mid = n_upper - 1
        u_bot = n_upper
        l_in = n_loop - u_in
        _emit((u_in, u_top, u_mid))
        _emit((u_in, u_mid, l_in))
        _emit((l_in, u_mid, u_bot))
    else:
        _emit((n_upper - 2, n_upper - 1, n_upper))


def build_delta_mesh(
    spec: DeltaWingPartSpec,
    name: str,
    back_style: str,
    corner_style: str,
    *,
    shape_style: str = "StraightDelta",
) -> Any:
    """Build one Big-S Delta Wing mesh (`SweptOgive` or `StraightDelta`, `ElevonBack` or `FlushBack`, `FlushCorner` or `TaperedTip`)."""
    stations = build_delta_stations(spec, back_style, corner_style, shape_style=shape_style)
    n_upper = len(stations[0].upper)
    loops_yz = [full_closed_profile(st.upper) for st in stations]
    n_loop = len(loops_yz[0])

    bm = bmesh.new()
    uv_layer = bm.loops.layers.uv.new("UVMap")

    rings: list[list[Any]] = []
    for st, prof in zip(stations, loops_yz):
        rings.append([bm.verts.new(ksp_to_blender(st.x, y, z)) for y, z in prof])

    u_rcc0, v_rcc0, u_rcc1, v_rcc1 = UV_ATLAS_REGIONS["rcc_le"]
    u_te0, v_te0, u_te1, v_te1 = UV_ATLAS_REGIONS["te_trim"]

    y_skin_lo = (spec.y_min + 0.018) if back_style == "FlushBack" else spec.uv_skin_y0
    y_skin_hi = spec.uv_skin_y1

    # Physical arc-length lookup along LE_BLEND_CURVE[0..LE_BLEND_SKIRT_IDX]
    # (d=0 -> t_v=1.0 nose, d=0.6403 -> t_v=0.160 RCC/skirt seam, d=0.7850 -> t_v=0.0 stock black skirt edge!)
    rcc_arc_d = [LE_BLEND_CURVE[k][0] for k in range(LE_BLEND_SKIRT_IDX + 1)]
    rcc_arc_cum = [0.0]
    for k in range(LE_BLEND_SKIRT_IDX):
        da, ga = LE_BLEND_CURVE[k]
        db, gb = LE_BLEND_CURVE[k + 1]
        rcc_arc_cum.append(rcc_arc_cum[-1] + math.hypot(db - da, HALF_THICKNESS_M * (gb - ga)))
    rcc_arc_tot = max(rcc_arc_cum[-1], 1e-6)

    def _t_rcc_physical(dy_from_le: float) -> float:
        d = max(0.0, min(LE_BLEND_SKIRT_WIDTH_M, dy_from_le))
        for k in range(LE_BLEND_SKIRT_IDX):
            if d <= rcc_arc_d[k + 1]:
                f = (d - rcc_arc_d[k]) / max(rcc_arc_d[k + 1] - rcc_arc_d[k], 1e-9)
                arc_from_nose = rcc_arc_cum[k] + f * (rcc_arc_cum[k + 1] - rcc_arc_cum[k])
                return max(0.0, min(1.0, 1.0 - arc_from_nose / rcc_arc_tot))
        return 0.0

    use_phys_rcc = (back_style == "FlushBack" and corner_style == "TaperedTip")

    for r_idx in range(len(rings) - 1):
        st0 = stations[r_idx]
        st1 = stations[r_idx + 1]
        ring0 = rings[r_idx]
        ring1 = rings[r_idx + 1]
        prof0 = loops_yz[r_idx]
        prof1 = loops_yz[r_idx + 1]

        arc_te0 = profile_arc_lengths(st0.upper, 0, st0.te_end)
        arc_te1 = profile_arc_lengths(st1.upper, 0, st1.te_end)
        arc_le0 = profile_arc_lengths(st0.upper, st0.skin_end, n_upper - 1)
        arc_le1 = profile_arc_lengths(st1.upper, st1.skin_end, n_upper - 1)
        y_le0 = st0.upper[-1][0]
        y_le1 = st1.upper[-1][0]

        s_le0 = max(0.0, min(1.0, -st0.x / spec.span_m))
        s_le1 = max(0.0, min(1.0, -st1.x / spec.span_m))
        s_te0 = max(0.0, min(1.0, -st0.x / spec.uv_span_ref_m))
        s_te1 = max(0.0, min(1.0, -st1.x / spec.uv_span_ref_m))

        for i in range(n_loop):
            inext = (i + 1) % n_loop
            zone0 = _delta_segment_zone(i, inext, n_upper, st0)
            zone1 = _delta_segment_zone(i, inext, n_upper, st1)
            if zone0 == "flat_face" or zone1 == "flat_face":
                zone = "flat_face"
            elif zone0 == "rcc_le" and zone1 == "rcc_le":
                zone = "rcc_le"
            elif zone0 == "skin" or zone1 == "skin":
                zone = "skin"
            else:
                zone = zone0

            f = bm.faces.new([ring0[i], ring1[i], ring1[inext], ring0[inext]])
            f.smooth = (zone != "flat_face")
            f.material_index = 0

            if zone == "skin":
                uvs = (
                    _map_delta_skin_uv(st0.x, prof0[i][0], spec, y_skin_lo=y_skin_lo, y_skin_hi=y_skin_hi),
                    _map_delta_skin_uv(st1.x, prof1[i][0], spec, y_skin_lo=y_skin_lo, y_skin_hi=y_skin_hi),
                    _map_delta_skin_uv(st1.x, prof1[inext][0], spec, y_skin_lo=y_skin_lo, y_skin_hi=y_skin_hi),
                    _map_delta_skin_uv(st0.x, prof0[inext][0], spec, y_skin_lo=y_skin_lo, y_skin_hi=y_skin_hi),
                )
            elif zone == "rcc_le":
                if use_phys_rcc:
                    # Physical sweep-scaled distance from LE -> zero black V-pinch & exact 0.000m match
                    # with Connector FlushBlend on BOTH Type A (6x6, k=1) AND Type B (3x6, k=2)!
                    k_sw = spec.sweep_ratio
                    t0_i = _t_rcc_physical((y_le0 - prof0[i][0]) / k_sw)
                    t1_i = _t_rcc_physical((y_le1 - prof1[i][0]) / k_sw)
                    t1_in = _t_rcc_physical((y_le1 - prof1[inext][0]) / k_sw)
                    t0_in = _t_rcc_physical((y_le0 - prof0[inext][0]) / k_sw)
                else:
                    u_i = i if i < n_upper else (2 * n_upper - 2 - i)
                    u_in = inext if inext < n_upper else (2 * n_upper - 2 - inext)
                    t0_i = arc_le0[max(0, u_i - st0.skin_end)]
                    t1_i = arc_le1[max(0, u_i - st1.skin_end)]
                    t1_in = arc_le1[max(0, u_in - st1.skin_end)]
                    t0_in = arc_le0[max(0, u_in - st0.skin_end)]
                uvs = (
                    (u_rcc0 + s_le0 * (u_rcc1 - u_rcc0), v_rcc0 + t0_i * (v_rcc1 - v_rcc0)),
                    (u_rcc0 + s_le1 * (u_rcc1 - u_rcc0), v_rcc0 + t1_i * (v_rcc1 - v_rcc0)),
                    (u_rcc0 + s_le1 * (u_rcc1 - u_rcc0), v_rcc0 + t1_in * (v_rcc1 - v_rcc0)),
                    (u_rcc0 + s_le0 * (u_rcc1 - u_rcc0), v_rcc0 + t0_in * (v_rcc1 - v_rcc0)),
                )
            elif zone == "te_trim":
                u_i = i if i < n_upper else (2 * n_upper - 2 - i)
                u_in = inext if inext < n_upper else (2 * n_upper - 2 - inext)
                t0_i = arc_te0[u_i]
                t1_i = arc_te1[u_i]
                t1_in = arc_te1[u_in]
                t0_in = arc_te0[u_in]
                uvs = (
                    (u_te0 + s_te0 * (u_te1 - u_te0), v_te0 + t0_i * (v_te1 - v_te0)),
                    (u_te0 + s_te1 * (u_te1 - u_te0), v_te0 + t1_i * (v_te1 - v_te0)),
                    (u_te0 + s_te1 * (u_te1 - u_te0), v_te0 + t1_in * (v_te1 - v_te0)),
                    (u_te0 + s_te0 * (u_te1 - u_te0), v_te0 + t0_in * (v_te1 - v_te0)),
                )
            else:
                is_bevel = abs(prof0[i][0] - prof0[inext][0]) >= 1e-4 or abs(prof1[i][0] - prof1[inext][0]) >= 1e-4
                uvs = (
                    _map_flat_face_uv(s_le0, prof0[i][1], is_bevel),
                    _map_flat_face_uv(s_le1, prof1[i][1], is_bevel),
                    _map_flat_face_uv(s_le1, prof1[inext][1], is_bevel),
                    _map_flat_face_uv(s_le0, prof0[inext][1], is_bevel),
                )

            for loop, uv in zip(f.loops, uvs):
                loop[uv_layer].uv = uv

    # Tip end closure
    tip_st = stations[0]
    tip_prof = loops_yz[0]
    tip_y0 = tip_st.upper[0][0]
    tip_y1 = tip_st.upper[-1][0]
    tip_chord = max(tip_y1 - tip_y0, 1e-4)

    _cap_delta_ring(
        bm, rings[0], tip_prof, n_upper,
        uv_layer=uv_layer, y_min=tip_y0, chord=tip_chord, zone="rcc_le", flip=False,
    )

    # Root tuck-in end-cap at X = +ROOT_TUCK_IN_M
    _cap_delta_ring(
        bm, rings[-1], loops_yz[-1], n_upper,
        uv_layer=uv_layer, y_min=spec.y_min, chord=spec.chord_m, zone="end_rib", flip=True,
    )

    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.normal_update()
    outer_faces = [f for f in bm.faces if f.calc_center_median().x > tip_st.x + 0.025]
    bad_top = [f for f in outer_faces if f.calc_center_median().y < -0.02 and f.normal.y > 0.5]
    bad_bot = [f for f in outer_faces if f.calc_center_median().y > +0.02 and f.normal.y < -0.5]
    if bad_top or bad_bot:
        bmesh.ops.reverse_faces(bm, faces=bm.faces)
        bm.normal_update()
        still_bad = [
            f for f in outer_faces
            if (f.calc_center_median().y < -0.02 and f.normal.y > 0.5)
            or (f.calc_center_median().y > +0.02 and f.normal.y < -0.5)
        ]
        if still_bad:
            raise RuntimeError(f"{name}: {len(still_bad)} inverted top/bottom skin faces after flip")

    sharp_edges = [
        e for e in bm.edges
        if not e.is_boundary and e.calc_face_angle(0.0) > math.radians(34.0)
    ]
    if sharp_edges:
        bmesh.ops.split_edges(bm, edges=sharp_edges)

    ngons = [f for f in bm.faces if len(f.verts) > 4]
    if ngons:
        bmesh.ops.triangulate(bm, faces=ngons, quad_method="BEAUTY", ngon_method="BEAUTY")

    mesh = bpy.data.meshes.new(name)
    bm.to_mesh(mesh)
    bm.free()
    mesh.calc_loop_triangles()
    mesh.update()
    return mesh


def build_delta_collider_mesh(
    spec: DeltaWingPartSpec,
    name: str,
    back_style: str,
    corner_style: str,
    *,
    shape_style: str = "StraightDelta",
) -> Any:
    """Build a strictly convex, watertight low-poly MeshCollider via `bmesh.ops.convex_hull`."""
    verts_ksp = delta_collider_vertices_ksp(spec, back_style, corner_style, shape_style=shape_style)
    bm = bmesh.new()
    for p in verts_ksp:
        bm.verts.new(ksp_to_blender(*p))
    bm.verts.ensure_lookup_table()
    bmesh.ops.convex_hull(bm, input=bm.verts)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bmesh.ops.triangulate(bm, faces=bm.faces)
    mesh = bpy.data.meshes.new(name)
    bm.to_mesh(mesh)
    bm.free()
    mesh.update()
    return mesh


def _verify_wing_mu_winding(mu_path: Path) -> None:
    """Parse exported `.mu` via `tools/mu_parser.py` and assert 100% outward top/bottom skin winding in Unity space."""
    from tools.mu_parser import MAT4_IDENTITY, mat4_from_trs, mat4_mul, parse_mu_file

    mu = parse_mu_file(mu_path)
    total_skin = 0
    inward_skin = 0
    mesh_count = 0

    def _walk(node: Any, parent_m: Any, is_root: bool) -> None:
        nonlocal total_skin, inward_skin, mesh_count
        eff_pos = (0.0, 0.0, 0.0) if is_root else node.local_pos
        world_m = mat4_mul(parent_m, mat4_from_trs(eff_pos, node.local_rot, node.local_scale))
        if node.mesh and node.has_renderer:
            mesh_count += 1
            v = node.mesh.verts
            pts = []
            for i in range(0, len(v), 3):
                vx, vy, vz = v[i], v[i + 1], v[i + 2]
                wx = world_m[0][0] * vx + world_m[0][1] * vy + world_m[0][2] * vz + world_m[0][3]
                wy = world_m[1][0] * vx + world_m[1][1] * vy + world_m[1][2] * vz + world_m[1][3]
                wz = world_m[2][0] * vx + world_m[2][1] * vy + world_m[2][2] * vz + world_m[2][3]
                if not (math.isfinite(wx) and math.isfinite(wy) and math.isfinite(wz)):
                    raise RuntimeError(f"{mu_path.name}: non-finite vertex in {node.name}")
                pts.append((wx, wy, wz))
            x_min_mesh = min(p[0] for p in pts)
            for sm in node.mesh.submeshes:
                for k in range(0, len(sm), 3):
                    p0, p1, p2 = pts[sm[k]], pts[sm[k + 1]], pts[sm[k + 2]]
                    e1 = (p1[0] - p0[0], p1[1] - p0[1], p1[2] - p0[2])
                    e2 = (p2[0] - p0[0], p2[1] - p0[1], p2[2] - p0[2])
                    nx = e1[1] * e2[2] - e1[2] * e2[1]
                    ny = e1[2] * e2[0] - e1[0] * e2[2]
                    nz = e1[0] * e2[1] - e1[1] * e2[0]
                    nlen = math.sqrt(nx * nx + ny * ny + nz * nz)
                    if nlen < 1e-10:
                        continue
                    mx = (p0[0] + p1[0] + p2[0]) / 3.0
                    mz = (p0[2] + p1[2] + p2[2]) / 3.0
                    # Outer top/bottom wing skins, slopes & chamfers (skip intentionally concave 22 mm tip-pocket inner walls)
                    if mx > x_min_mesh + 0.025 and abs(mz) > 0.02 and abs(nz) / nlen > 0.5:
                        total_skin += 1
                        if nz * mz <= 0.0:
                            inward_skin += 1
        for ch in node.children:
            _walk(ch, world_m, False)

    _walk(mu.root, MAT4_IDENTITY, True)
    if mesh_count == 0 or total_skin == 0 or inward_skin > 0:
        raise RuntimeError(
            f"{mu_path.name}: Unity skin winding audit failed "
            f"({inward_skin}/{total_skin} skin tris inward across {mesh_count} meshes)"
        )
    print(f"[Winding] {mu_path.name}: {total_skin}/{total_skin} skin tris outward across {mesh_count} meshes (0 inward)")


# ---------------------------------------------------------------------------
# KSP Material & `.mu` + `.cfg` Exporter (3 Edge Variants + Matched Colliders)
# ---------------------------------------------------------------------------


def _create_ksp_wing_material() -> Any:
    mat = bpy.data.materials.new(name="OOPS_BigSWing_Mat")
    mat.use_nodes = False
    mp = mat.mumatprop
    mp.name = "OOPS_BigSWing_Mat"
    mp.shaderName = "KSP/Bumped Specular"

    c_main = mp.color.properties.add()
    c_main.name = "_Color"
    c_main.value = (1.0, 1.0, 1.0, 1.0)

    # Matched directly to stock ShuttleDeltaWing.mu (KSP/Specular: _SpecColor=0.50, _Shininess=0.40)
    # while keeping KSP/Bumped Specular so subtle baked panel/tile normals stay crisp under Deferred.
    c_spec = mp.color.properties.add()
    c_spec.name = "_SpecColor"
    c_spec.value = (0.50, 0.50, 0.50, 1.0)

    f_shin = mp.float3.properties.add()
    f_shin.name = "_Shininess"
    f_shin.value = 0.40

    f_opac = mp.float3.properties.add()
    f_opac.name = "_Opacity"
    f_opac.value = 1.0

    t_main = mp.texture.properties.add()
    t_main.name = "_MainTex"
    t_main.tex = DIFF_STOCK_WHITE_STEM
    t_main.type = False
    t_main.scale = (1.0, 1.0)
    t_main.offset = (0.0, 0.0)

    t_bump = mp.texture.properties.add()
    t_bump.name = "_BumpMap"
    t_bump.tex = NRM_STOCK_STEM
    t_bump.type = True
    t_bump.scale = (1.0, 1.0)
    t_bump.offset = (0.0, 0.0)
    return mat


def _make_empty(name: str, coll: Any, parent: Any = None) -> Any:
    obj = bpy.data.objects.new(name, None)
    obj.empty_display_type = "PLAIN_AXES"
    obj.empty_display_size = 0.25
    obj.rotation_mode = "QUATERNION"
    coll.objects.link(obj)
    if parent is not None:
        obj.parent = parent
    return obj


def export_all_parts() -> dict[tuple[str, str], Any]:
    """Export all 4 connector `.mu`s (Front x Back x Corner) + 2 delta `.mu`s (Shape x Back x Corner) + `.cfg`s."""
    addon_utils.enable("io_object_mu", default_set=False, persistent=False)
    from io_object_mu.export_mu import export as mu_export  # type: ignore[import-not-found]

    # Clean up deleted oopsBigSDelta375 ("Type C") if present
    for stale_dir in (PARTS_OUT_DIR, DEBUG_OUT_DIR):
        for ext in (".mu", ".cfg"):
            (stale_dir / f"oopsBigSDelta375{ext}").unlink(missing_ok=True)

    bpy.context.scene.musceneprops.modelType = "PART"
    ksp_mat = _create_ksp_wing_material()
    coll_exp = _ensure_collection("BigSWings_Export")
    exported_meshes: dict[tuple[str, str], Any] = {}

    for spec in WING_SPECS:
        root = _make_empty(spec.root_name, coll_exp, None)
        root.muproperties.modelType = "PART"
        model = _make_empty(spec.model_name, coll_exp, root)

        tri_summary = []
        for front_style in FRONT_STYLES:
            front_node = _make_empty(f"Front_{front_style}", coll_exp, model)
            for back_style in BACK_STYLES:
                back_node = _make_empty(f"Back_{back_style}", coll_exp, front_node)
                for corner_style in CORNER_STYLES:
                    mesh_db_name = f"{spec.part_id}_{front_style}_{back_style}_{corner_style}_Mesh"
                    wing_mesh = build_wing_mesh(
                        spec,
                        mesh_db_name,
                        front_style=front_style,
                        back_style=back_style,
                        corner_style=corner_style,
                        bake_master_single_side=False,
                    )
                    wing_mesh.materials.clear()
                    wing_mesh.materials.append(ksp_mat)
                    if len(wing_mesh.polygons) > 0:
                        wing_mesh.polygons.foreach_set("material_index", [0] * len(wing_mesh.polygons))
                    wing_mesh.calc_loop_triangles()
                    wing_mesh.update()

                    corner_obj = bpy.data.objects.new(f"Corner_{corner_style}", wing_mesh)
                    corner_obj.rotation_mode = "QUATERNION"
                    coll_exp.objects.link(corner_obj)
                    corner_obj.parent = back_node

                    col_mesh = build_collider_mesh(
                        spec,
                        f"{spec.part_id}_{front_style}_{back_style}_{corner_style}_ColMesh",
                        front_style=front_style,
                        back_style=back_style,
                        corner_style=corner_style,
                    )
                    col_obj = bpy.data.objects.new(
                        spec.collider_name(front_style, back_style, corner_style), col_mesh
                    )
                    col_obj.rotation_mode = "QUATERNION"
                    coll_exp.objects.link(col_obj)
                    col_obj.parent = corner_obj
                    bpy.context.view_layer.objects.active = col_obj
                    col_obj.muproperties.collider = "MU_COL_MESH"
                    col_obj.muproperties.isTrigger = False
                    col_obj.muproperties.separate = True

                    exported_meshes[(spec.part_id, f"{front_style}:{back_style}:{corner_style}")] = wing_mesh
                    tri_summary.append(
                        f"{front_style[:4]}/{back_style[:4]}/{corner_style[:4]}={len(wing_mesh.loop_triangles)}t/{len(col_mesh.polygons)}c"
                    )

        bpy.context.view_layer.update()

        mu_path = PARTS_OUT_DIR / f"{spec.part_id}.mu"
        t0 = time.monotonic()
        mu = mu_export.export_object(root, str(mu_path))
        mu_kb = mu_path.stat().st_size / 1024.0
        print(
            f"[Export] {spec.part_id}.mu ({mu_kb:.1f} KB | {', '.join(tri_summary)}) "
            f"mats={len(mu.materials)} tex={len(mu.textures)} in {time.monotonic() - t0:.2f}s"
        )
        for level, msg in mu.messages:
            print(f"  [io_object_mu {level}] {msg}")
        _verify_wing_mu_winding(mu_path)

        cfg_text = render_part_cfg(spec)
        validate_cfg_text(spec, cfg_text)
        cfg_path = PARTS_OUT_DIR / f"{spec.part_id}.cfg"
        cfg_path.write_text(cfg_text, encoding="utf-8")
        print(f"[CFG]    Wrote {cfg_path.name} ({len(cfg_text.splitlines())} lines)")

    # Export Big-S Delta Wings (`oopsBigSDelta6x6` for stock Type A + `oopsBigSDelta3x6` Type B)
    for dspec in DELTA_SPECS:
        root = _make_empty(dspec.root_name, coll_exp, None)
        root.muproperties.modelType = "PART"
        model = _make_empty(dspec.model_name, coll_exp, root)

        tri_summary = []
        for shape_style in dspec.shapes:
            shape_node = _make_empty(f"Shape_{shape_style}", coll_exp, model)
            for back_style in DELTA_BACK_STYLES:
                back_node = _make_empty(f"Back_{back_style}", coll_exp, shape_node)
                for corner_style in DELTA_CORNER_STYLES:
                    mesh_db_name = f"{dspec.part_id}_{shape_style}_{back_style}_{corner_style}_Mesh"
                    dmesh = build_delta_mesh(
                        dspec, mesh_db_name, back_style, corner_style, shape_style=shape_style
                    )
                    dmesh.materials.clear()
                    dmesh.materials.append(ksp_mat)
                    if len(dmesh.polygons) > 0:
                        dmesh.polygons.foreach_set("material_index", [0] * len(dmesh.polygons))
                    dmesh.calc_loop_triangles()
                    dmesh.update()

                    corner_obj = bpy.data.objects.new(f"Corner_{corner_style}", dmesh)
                    corner_obj.rotation_mode = "QUATERNION"
                    coll_exp.objects.link(corner_obj)
                    corner_obj.parent = back_node

                    col_mesh = build_delta_collider_mesh(
                        dspec,
                        f"{dspec.part_id}_{shape_style}_{back_style}_{corner_style}_ColMesh",
                        back_style,
                        corner_style,
                        shape_style=shape_style,
                    )
                    col_obj = bpy.data.objects.new(
                        f"Collider_{shape_style}_{back_style}_{corner_style}", col_mesh
                    )
                    col_obj.rotation_mode = "QUATERNION"
                    coll_exp.objects.link(col_obj)
                    col_obj.parent = corner_obj
                    bpy.context.view_layer.objects.active = col_obj
                    col_obj.muproperties.collider = "MU_COL_MESH"
                    col_obj.muproperties.isTrigger = False
                    col_obj.muproperties.separate = True

                    exported_meshes[(dspec.part_id, f"{shape_style}:{back_style}:{corner_style}")] = dmesh
                    tri_summary.append(
                        f"{shape_style[:5]}/{back_style[:4]}/{corner_style[:5]}={len(dmesh.loop_triangles)}t/{len(col_mesh.polygons)}c"
                    )

        bpy.context.view_layer.update()

        mu_path = PARTS_OUT_DIR / f"{dspec.part_id}.mu"
        t0 = time.monotonic()
        mu = mu_export.export_object(root, str(mu_path))
        mu_kb = mu_path.stat().st_size / 1024.0
        print(
            f"[Export] {dspec.part_id}.mu ({mu_kb:.1f} KB | {', '.join(tri_summary)}) "
            f"mats={len(mu.materials)} tex={len(mu.textures)} in {time.monotonic() - t0:.2f}s"
        )
        for level, msg in mu.messages:
            print(f"  [io_object_mu {level}] {msg}")
        _verify_wing_mu_winding(mu_path)

        cfg_text = render_delta_part_cfg(dspec)
        validate_delta_cfg_text(dspec, cfg_text)
        cfg_path = PARTS_OUT_DIR / f"{dspec.part_id}.cfg"
        cfg_path.write_text(cfg_text, encoding="utf-8")
        print(f"[CFG]    Wrote {cfg_path.name} ({len(cfg_text.splitlines())} lines)")

    # Mirror BigS_DarkThermal.cfg cleanly into GameData/OOPS_Patches/
    patch_src = _ROOT / "mods" / "OOPS_Patches" / "GameData" / "BigS_DarkThermal.cfg"
    patch_dst = KSP_GAMEDATA / "OOPS_Patches" / "BigS_DarkThermal.cfg"
    if patch_src.exists():
        patch_dst.write_text(patch_src.read_text(encoding="utf-8"), encoding="utf-8")
        print(f"[Patch]  Mirrored {patch_dst}")

    bpy.ops.wm.save_as_mainfile(filepath=str(DEBUG_OUT_DIR / "bigs_wings_export.blend"))
    return exported_meshes


# ---------------------------------------------------------------------------
# Cycles PBR Showcase Renderers (Actual Exported Meshes + Baked KSP Textures)
# ---------------------------------------------------------------------------


def _load_image_raw_rgba(path: Path, *, flip_v: bool = False) -> np.ndarray:
    """Load an image file into a float32 `(H, W, 4)` array in raw stored 0..1 sRGB + linear Alpha."""
    img = bpy.data.images.load(str(path), check_existing=False)
    img.colorspace_settings.name = "Non-Color"
    w, h = img.size
    buf = np.empty(w * h * 4, dtype=np.float32)
    img.pixels.foreach_get(buf)
    bpy.data.images.remove(img)
    arr = buf.reshape((h, w, 4))
    return arr[::-1, :, :].copy() if flip_v else arr


def _make_cycles_baked_material(
    name: str,
    diff_path: Path,
    nrm_path: Path | None = None,
    *,
    flip_v: bool = False,
) -> Any:
    """Create a Cycles PBR material matching KSP Deferred (`KSP/Specular` & `KSP/Bumped Specular`, _SpecColor=0.50)."""
    mat = bpy.data.materials.new(name=name)
    mat.use_nodes = True
    nt = mat.node_tree
    nodes = nt.nodes
    links = nt.links
    nodes.clear()

    out = nodes.new("ShaderNodeOutputMaterial")
    bsdf = nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.inputs["Metallic"].default_value = 0.0
    bsdf.inputs["Specular IOR Level"].default_value = 0.35

    tex_diff = nodes.new("ShaderNodeTexImage")
    if flip_v:
        # KSP flips DDS vertically on load whereas Blender does not; create an in-memory V-flipped copy.
        raw = _load_image_raw_rgba(diff_path, flip_v=True)
        h, w, _ = raw.shape
        img_diff = bpy.data.images.new(name=f"{name}_DiffFlipped", width=w, height=h, alpha=True, float_buffer=False)
        img_diff.colorspace_settings.name = "sRGB"
        img_diff.alpha_mode = "CHANNEL_PACKED"
        img_diff.pixels.foreach_set(raw.ravel())
        img_diff.pack()
    else:
        img_diff = bpy.data.images.load(str(diff_path), check_existing=True)
        img_diff.colorspace_settings.name = "sRGB"
        img_diff.alpha_mode = "CHANNEL_PACKED"
    tex_diff.image = img_diff

    inv_rough = nodes.new("ShaderNodeMath")
    inv_rough.operation = "SUBTRACT"
    inv_rough.inputs[0].default_value = 1.0
    inv_rough.use_clamp = True

    links.new(tex_diff.outputs["Color"], bsdf.inputs["Base Color"])
    links.new(tex_diff.outputs["Alpha"], inv_rough.inputs[1])
    links.new(inv_rough.outputs["Value"], bsdf.inputs["Roughness"])

    if nrm_path is not None:
        tex_nrm = nodes.new("ShaderNodeTexImage")
        img_nrm = bpy.data.images.load(str(nrm_path), check_existing=True)
        img_nrm.colorspace_settings.name = "Non-Color"
        tex_nrm.image = img_nrm

        nrm_map = nodes.new("ShaderNodeNormalMap")
        nrm_map.inputs["Strength"].default_value = 1.0
        links.new(tex_nrm.outputs["Color"], nrm_map.inputs["Color"])
        links.new(nrm_map.outputs["Normal"], bsdf.inputs["Normal"])

    links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    return mat


def _make_ghost_reference_material() -> Any:
    mat = bpy.data.materials.new(name="StockBigS_GhostRef")
    mat.use_nodes = True
    nt = mat.node_tree
    nodes = nt.nodes
    links = nt.links
    nodes.clear()
    out = nodes.new("ShaderNodeOutputMaterial")
    bsdf = nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.inputs["Base Color"].default_value = (0.14, 0.52, 0.78, 1.0)
    bsdf.inputs["Roughness"].default_value = 0.25
    bsdf.inputs["Alpha"].default_value = 0.42
    bsdf.inputs["Emission Color"].default_value = (0.12, 0.58, 0.90, 1.0)
    bsdf.inputs["Emission Strength"].default_value = 0.35
    links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    return mat


def _load_stock_delta_wing_mesh_uv() -> Any | None:
    """Load stock `ShuttleDeltaWing.mu` with exact transforms and UVs in Blender export space."""
    if not STOCK_DELTA_MU.exists():
        return None
    addon_utils.enable("io_object_mu", default_set=False, persistent=False)
    from io_object_mu.mu import Mu  # type: ignore[import-not-found]

    mu = Mu()
    if not mu.read(str(STOCK_DELTA_MU)):
        return None

    verts_out: list[tuple[float, float, float]] = []
    uvs_out: list[tuple[float, float]] = []
    faces_out: list[tuple[int, int, int]] = []

    def walk(obj: Any, parent_m: Matrix, is_root: bool) -> None:
        t = obj.transform
        pos = (0.0, 0.0, 0.0) if is_root else t.localPosition
        m = parent_m @ Matrix.LocRotScale(Vector(pos), Quaternion(t.localRotation), Vector(t.localScale))
        sm = getattr(obj, "shared_mesh", None)
        has_rend = getattr(obj, "renderer", None) is not None
        if sm is not None and has_rend and sm.verts:
            base = len(verts_out)
            for v in sm.verts:
                wv = m @ Vector(v)
                verts_out.append((wv.x, wv.y, wv.z))
            for uv in sm.uvs:
                uvs_out.append((uv[0], uv[1]))
            for sub in sm.submeshes:
                for tri in sub:
                    faces_out.append((base + tri[0], base + tri[1], base + tri[2]))
        for ch in obj.children:
            walk(ch, m, False)

    walk(mu.obj, Matrix.Identity(4), True)
    mesh = bpy.data.meshes.new("Stock_BigS_Delta_UV")
    mesh.from_pydata(verts_out, [], faces_out)
    uv_layer = mesh.uv_layers.new(name="UVMap")
    for poly in mesh.polygons:
        poly.use_smooth = True
        for loop_idx in poly.loop_indices:
            v_idx = mesh.loops[loop_idx].vertex_index
            uv_layer.data[loop_idx].uv = uvs_out[v_idx]
    mesh.update()
    return mesh


def _build_unlit_swatch_panel(
    stock_tex: np.ndarray,
    oops_tex: np.ndarray,
    *,
    is_dark: bool,
    out_path: Path,
) -> None:
    """Build a 1200x760 unlit 1:1 sRGB albedo swatch panel comparing Stock vs Updated OOPS textures."""
    W_out, H_out = 1200, 760
    canvas = np.full((H_out, W_out, 4), 0.075, dtype=np.float32)
    canvas[:, :, 3] = 1.0

    # Note: Blender image arrays have row 0 at bottom (v=0) and row H-1 at top (v=1).
    # We compose in top-down display coordinates (row 0 = top), then flip vertically before _save_png_array.
    disp = np.full((H_out, W_out, 3), 0.075, dtype=np.float32)
    st_top = stock_tex[::-1, :, :]  # row 0 = top of texture (v=1)
    oo_top = oops_tex[::-1, :, :]
    H_s, W_s, _ = st_top.shape
    H_o, W_o, _ = oo_top.shape

    def _crop_topdown(arr: np.ndarray, u0: float, v_top: float, w_px: int, h_px: int) -> np.ndarray:
        """Crop `(h_px, w_px)` 1:1 pixel patch starting at `(u0, v_top)` where v_top=1 is top edge."""
        H_a, W_a, _ = arr.shape
        x0 = int(np.clip(round(u0 * W_a), 0, W_a - w_px))
        y0 = int(np.clip(round((1.0 - v_top) * H_a), 0, H_a - h_px))
        return arr[y0 : y0 + h_px, x0 : x0 + w_px, :]

    def _fmt_stats(patch: np.ndarray) -> str:
        rgb = patch[:, :, :3]
        a = patch[:, :, 3]
        return (
            f"RGB {rgb[:,:,0].mean()*255:.0f}/{rgb[:,:,1].mean()*255:.0f}/{rgb[:,:,2].mean()*255:.0f} "
            f"A={a.mean()*255:.0f}"
        )

    # Top row: Deck / Skin (1:1 560x310 crops side by side)
    w_box, h_deck = 560, 310
    p_st_deck = _crop_topdown(st_top, u0=0.06, v_top=0.90, w_px=w_box, h_px=h_deck)
    p_oo_deck = _crop_topdown(oo_top, u0=0.14, v_top=0.84, w_px=w_box, h_px=h_deck)

    disp[92 : 92 + h_deck, 24 : 24 + w_box] = p_st_deck[:, :, :3]
    disp[92 : 92 + h_deck, 616 : 616 + w_box] = p_oo_deck[:, :, :3]

    # Bottom row: Leading Edge Collar + RCC + TE Trim (1:1 560x250 crops)
    h_le = 250
    # Stock bottom strip has dark black collar at top (v=0.14..0.175) and RCC blocks below (v=0.05..0.14)
    p_st_le = _crop_topdown(st_top, u0=0.06, v_top=0.175, w_px=w_box, h_px=h_le)
    # OOPS rcc_le sits at v=[0.015..0.175] with black collar at bottom (v=0.015..0.063) and RCC blocks above;
    # flip vertically in the swatch so Collar is on top & RCC blocks below, matching stock's visual orientation!
    p_oo_le = _crop_topdown(oo_top, u0=0.14, v_top=0.145, w_px=w_box, h_px=h_le)[::-1, :, :]

    disp[478 : 478 + h_le, 24 : 24 + w_box] = p_st_le[:, :, :3]
    disp[478 : 478 + h_le, 616 : 616 + w_box] = p_oo_le[:, :, :3]

    # Crisp 2px borders around swatch boxes
    for (y0, hh) in ((92, h_deck), (478, h_le)):
        for x0 in (24, 616):
            disp[y0 - 2 : y0, x0 - 2 : x0 + w_box + 2] = 0.25
            disp[y0 + hh : y0 + hh + 2, x0 - 2 : x0 + w_box + 2] = 0.25
            disp[y0 - 2 : y0 + hh + 2, x0 - 2 : x0] = 0.25
            disp[y0 - 2 : y0 + hh + 2, x0 + w_box : x0 + w_box + 2] = 0.25

    canvas[:, :, :3] = disp[::-1, :, :]
    raw_path = out_path.with_suffix(".raw.png")
    _save_png_array(canvas, raw_path, has_alpha=False)

    font = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
    if not Path(font).exists():
        font = "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf"

    deck_st_lbl = f"STOCK {'ShuttleWings_Dark' if is_dark else 'ShuttleWings.dds'} DECK  ({_fmt_stats(p_st_deck)})"
    deck_oo_lbl = f"OOPS {'Dark' if is_dark else 'White'} SKIN  ({_fmt_stats(p_oo_deck)})"
    le_st_lbl = f"STOCK COLLAR + RCC  ({_fmt_stats(p_st_le)})"
    le_oo_lbl = f"OOPS COLLAR + RCC  ({_fmt_stats(p_oo_le)})"

    vf = (
        f"drawtext=fontfile={font}:text='{deck_st_lbl}':expansion=none:fontcolor=0xd0d7de:fontsize=16:x=24:y=64,"
        f"drawtext=fontfile={font}:text='{deck_oo_lbl}':expansion=none:fontcolor=0x7ee787:fontsize=16:x=616:y=64,"
        f"drawtext=fontfile={font}:text='{le_st_lbl}':expansion=none:fontcolor=0xd0d7de:fontsize=16:x=24:y=450,"
        f"drawtext=fontfile={font}:text='{le_oo_lbl}':expansion=none:fontcolor=0x7ee787:fontsize=16:x=616:y=450"
    )
    subprocess.run(
        ["/usr/bin/ffmpeg", "-y", "-v", "error", "-i", str(raw_path), "-vf", vf, str(out_path)],
        check=True,
    )
    raw_path.unlink(missing_ok=True)


def _load_stock_delta_wing_mesh() -> Any | None:
    if not STOCK_DELTA_MU.exists():
        return None
    from tools.mu_parser import MAT4_IDENTITY, mat4_from_trs, mat4_mul, parse_mu_file

    mu = parse_mu_file(STOCK_DELTA_MU)
    verts_out: list[tuple[float, float, float]] = []
    faces_out: list[tuple[int, int, int]] = []

    def walk(node: Any, parent_m: Any, is_root: bool) -> None:
        eff_pos = (0.0, 0.0, 0.0) if is_root else node.local_pos
        world_m = mat4_mul(parent_m, mat4_from_trs(eff_pos, node.local_rot, node.local_scale))
        if node.mesh and node.has_renderer:
            v = node.mesh.verts
            base = len(verts_out)
            for i in range(0, len(v), 3):
                vx, vy, vz = v[i], v[i + 1], v[i + 2]
                wx = world_m[0][0] * vx + world_m[0][1] * vy + world_m[0][2] * vz + world_m[0][3]
                wy = world_m[1][0] * vx + world_m[1][1] * vy + world_m[1][2] * vz + world_m[1][3]
                wz = world_m[2][0] * vx + world_m[2][1] * vy + world_m[2][2] * vz + world_m[2][3]
                verts_out.append((wx, wy, wz))
            for sm in node.mesh.submeshes:
                for k in range(0, len(sm), 3):
                    faces_out.append((base + sm[k], base + sm[k + 1], base + sm[k + 2]))
        for ch in node.children:
            walk(ch, world_m, False)

    walk(mu.root, MAT4_IDENTITY, True)
    mesh = bpy.data.meshes.new("Stock_BigS_Delta_Ref")
    mesh.from_pydata(verts_out, [], faces_out)
    if len(mesh.polygons) > 0:
        mesh.polygons.foreach_set("use_smooth", [True] * len(mesh.polygons))
    mesh.update()
    return mesh


def _setup_studio_world_and_lights(coll: Any) -> None:
    scene = bpy.context.scene
    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.cycles.use_denoising = True
    scene.cycles.denoising_input_passes = "RGB_ALBEDO_NORMAL"
    scene.cycles.samples = 48
    scene.cycles.max_bounces = 6
    scene.view_settings.view_transform = "AgX"
    try:
        scene.view_settings.look = "AgX - Medium High Contrast"
    except Exception:
        pass
    scene.view_settings.exposure = -0.35

    world = bpy.data.worlds.new("StudioWorld")
    scene.world = world
    world.use_nodes = True
    bg = world.node_tree.nodes.get("Background")
    if bg:
        bg.inputs["Color"].default_value = (0.045, 0.052, 0.065, 1.0)
        bg.inputs["Strength"].default_value = 0.75

    def _add_area(
        name: str,
        loc: tuple[float, float, float],
        target: tuple[float, float, float],
        energy: float,
        size: float,
        color: tuple[float, float, float],
    ) -> None:
        ldata = bpy.data.lights.new(name=name, type="AREA")
        ldata.energy = energy
        ldata.size = size
        ldata.color = color
        lobj = bpy.data.objects.new(name, ldata)
        lobj.location = Vector(loc)
        lobj.rotation_euler = (Vector(target) - lobj.location).to_track_quat("-Z", "Y").to_euler()
        coll.objects.link(lobj)

    _add_area("KeyLight", (-14.0, 14.0, 16.0), (0.0, 0.0, 0.0), energy=14500.0, size=10.0, color=(1.0, 0.98, 0.94))
    _add_area("FillLight", (15.0, 8.0, 9.0), (0.0, 0.0, 0.0), energy=5600.0, size=12.0, color=(0.84, 0.91, 1.0))
    _add_area("RimLight", (2.0, -16.0, 7.0), (0.0, 0.0, 0.0), energy=4800.0, size=8.0, color=(0.95, 0.97, 1.0))
    _add_area("UnderBounce", (-4.0, 2.0, -10.0), (0.0, 0.0, 0.0), energy=4200.0, size=12.0, color=(0.88, 0.92, 0.98))


def _aim_camera(cam_obj: Any, loc: tuple[float, float, float], target: tuple[float, float, float], lens: float = 42.0) -> None:
    cam_obj.location = Vector(loc)
    cam_obj.rotation_euler = (Vector(target) - cam_obj.location).to_track_quat("-Z", "Y").to_euler()
    cam_obj.data.lens = lens


def _composite_2x2_sheet(
    panel_paths: Sequence[Path],
    panel_titles: Sequence[str],
    header_title: str,
    header_subtitle: str,
    out_path: Path,
) -> None:
    font = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
    if not Path(font).exists():
        font = "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf"

    filter_complex = (
        f"[0:v]drawbox=x=0:y=0:w=iw:h=42:color=0x0d1117@0.82:t=fill,"
        f"drawtext=fontfile={font}:text='{panel_titles[0]}':expansion=none:fontcolor=0xe6edf3:fontsize=20:x=18:y=11[p0];"
        f"[1:v]drawbox=x=0:y=0:w=iw:h=42:color=0x0d1117@0.82:t=fill,"
        f"drawtext=fontfile={font}:text='{panel_titles[1]}':expansion=none:fontcolor=0xe6edf3:fontsize=20:x=18:y=11[p1];"
        f"[2:v]drawbox=x=0:y=0:w=iw:h=42:color=0x0d1117@0.82:t=fill,"
        f"drawtext=fontfile={font}:text='{panel_titles[2]}':expansion=none:fontcolor=0xe6edf3:fontsize=20:x=18:y=11[p2];"
        f"[3:v]drawbox=x=0:y=0:w=iw:h=42:color=0x0d1117@0.82:t=fill,"
        f"drawtext=fontfile={font}:text='{panel_titles[3]}':expansion=none:fontcolor=0xe6edf3:fontsize=20:x=18:y=11[p3];"
        "[p0][p1]hstack=inputs=2[top];"
        "[p2][p3]hstack=inputs=2[bot];"
        "[top][bot]vstack=inputs=2,"
        "pad=2400:1600:0:80:color=0x0d1117,"
        f"drawtext=fontfile={font}:text='{header_title}':expansion=none:fontcolor=0xf0f6fc:fontsize=28:x=(w-text_w)/2:y=14,"
        f"drawtext=fontfile={font}:text='{header_subtitle}':expansion=none:fontcolor=0x8b949e:fontsize=18:x=(w-text_w)/2:y=50[out]"
    )

    cmd = [
        "/usr/bin/ffmpeg",
        "-y",
        "-v",
        "error",
        "-i", str(panel_paths[0]),
        "-i", str(panel_paths[1]),
        "-i", str(panel_paths[2]),
        "-i", str(panel_paths[3]),
        "-filter_complex", filter_complex,
        "-map", "[out]",
        str(out_path),
    ]
    subprocess.run(cmd, check=True)


def render_showcases(
    exported_meshes: dict[tuple[str, str], Any],
    *,
    threads: int,
    render_mode: str = "variants",
) -> None:
    """Render WYSIWYG Cycles PBR showcases (`variants`, `showcase`, or `all`)."""
    t0 = time.monotonic()
    RENDERS_DIR.mkdir(parents=True, exist_ok=True)
    panel_dir = DEBUG_OUT_DIR / "panels"
    panel_dir.mkdir(parents=True, exist_ok=True)

    for obj in list(bpy.context.scene.objects):
        obj.hide_render = True

    coll = _ensure_collection("Showcase")
    _setup_studio_world_and_lights(coll)
    bpy.context.scene.render.threads_mode = "FIXED"
    bpy.context.scene.render.threads = max(1, int(threads))
    bpy.context.scene.render.resolution_x = 1200
    bpy.context.scene.render.resolution_y = 760
    bpy.context.scene.render.image_settings.file_format = "PNG"
    bpy.context.scene.render.image_settings.color_mode = "RGB"

    mat_white = _make_cycles_baked_material(
        "Cycles_ShuttleWhite",
        PARTS_OUT_DIR / f"{DIFF_WHITE_STEM}.png",
        PARTS_OUT_DIR / f"{NRM_STEM}.png",
    )
    mat_stock_white = _make_cycles_baked_material(
        "Cycles_StockWhiteGeo",
        PARTS_OUT_DIR / f"{DIFF_STOCK_WHITE_STEM}.png",
        PARTS_OUT_DIR / f"{NRM_STOCK_STEM}.png",
    )
    mat_dark = _make_cycles_baked_material(
        "Cycles_DarkThermal",
        PARTS_OUT_DIR / f"{DIFF_DARK_STEM}.png",
        PARTS_OUT_DIR / f"{NRM_STEM}.png",
    )
    mat_ghost = _make_ghost_reference_material()

    finish_mats = {
        "white": mat_white,
        "smooth": mat_stock_white,
        "stock": mat_stock_white,
        "dark": mat_dark,
    }
    show_meshes: dict[tuple[str, str, str], Any] = {}
    for (pid, style), base_mesh in exported_meshes.items():
        for fin_key, fmat in finish_mats.items():
            m = base_mesh.copy()
            m.materials.clear()
            m.materials.append(fmat)
            show_meshes[(pid, style, fin_key)] = m

    bm_floor = bmesh.new()
    bmesh.ops.create_grid(bm_floor, x_segments=1, y_segments=1, size=35.0)
    m_floor = bpy.data.meshes.new("StudioFloor")
    bm_floor.to_mesh(m_floor)
    bm_floor.free()
    mat_floor = bpy.data.materials.new("StudioFloorMat")
    mat_floor.use_nodes = True
    bsdf_f = mat_floor.node_tree.nodes.get("Principled BSDF")
    if bsdf_f:
        bsdf_f.inputs["Base Color"].default_value = (0.045, 0.050, 0.058, 1.0)
        bsdf_f.inputs["Roughness"].default_value = 0.72
    m_floor.materials.append(mat_floor)
    floor_obj = bpy.data.objects.new("StudioFloor", m_floor)
    floor_obj.location = Vector((0.0, 0.0, -0.85))
    coll.objects.link(floor_obj)

    cam_data = bpy.data.cameras.new("ShowcaseCam")
    cam_obj = bpy.data.objects.new("ShowcaseCam", cam_data)
    coll.objects.link(cam_obj)
    bpy.context.scene.camera = cam_obj

    def _spawn(
        pid: str,
        style: str,
        dark: bool | str,
        loc: tuple[float, float, float],
        extra_rot_deg: tuple[float, float, float] = (0.0, 0.0, 0.0),
    ) -> Any:
        fin_key = dark if isinstance(dark, str) else ("dark" if dark else "white")
        obj = bpy.data.objects.new(f"Show_{pid}_{style}_{fin_key}", show_meshes[(pid, style, fin_key)])
        obj.location = Vector(loc)
        q_base = Quaternion((1.0, 0.0, 0.0), math.radians(-90.0))
        q_extra = Euler([math.radians(a) for a in extra_rot_deg], "XYZ").to_quaternion()
        obj.rotation_mode = "QUATERNION"
        obj.rotation_quaternion = q_extra @ q_base
        coll.objects.link(obj)
        return obj

    def _clear(objs: list[Any]) -> None:
        for o in objs:
            bpy.data.objects.remove(o, do_unlink=True)

    # -------------------------------------------------------------------------
    # V3 REFINEMENT VERIFICATION SHEETS (`scratch/bigs_v3_renders/`)
    # -------------------------------------------------------------------------
    if render_mode in ("v3_verify", "all"):
        SCRATCH_V3_RENDERS_DIR.mkdir(parents=True, exist_ok=True)
        v3_dir = SCRATCH_V3_RENDERS_DIR / "panels"
        v3_dir.mkdir(parents=True, exist_ok=True)

        addon_utils.enable("io_object_mu", default_set=False, persistent=False)
        from io_object_mu.mu import Mu  # type: ignore[import-not-found]

        def _load_mu_v3(mu_path: Path, mat: Any) -> Any:
            mu = Mu()
            if not mu.read(str(mu_path)):
                raise RuntimeError(f"Failed to read {mu_path}")
            v_out: list[tuple[float, float, float]] = []
            uv_out: list[tuple[float, float]] = []
            f_out: list[tuple[int, int, int]] = []

            def _walk(obj: Any, pm: Matrix, is_root: bool) -> None:
                t = obj.transform
                pos = (0.0, 0.0, 0.0) if is_root else t.localPosition
                m = pm @ Matrix.LocRotScale(Vector(pos), Quaternion(t.localRotation), Vector(t.localScale))
                sm = getattr(obj, "shared_mesh", None)
                if sm is not None and getattr(obj, "renderer", None) is not None and sm.verts:
                    base = len(v_out)
                    for vv in sm.verts:
                        wv = m @ Vector(vv)
                        v_out.append((wv.x, wv.y, wv.z))
                    for uv in sm.uvs:
                        uv_out.append((uv[0], uv[1]))
                    for sub in sm.submeshes:
                        for tri in sub:
                            f_out.append((base + tri[0], base + tri[1], base + tri[2]))
                for ch in obj.children:
                    _walk(ch, m, False)

            _walk(mu.obj, Matrix.Identity(4), True)
            em = bpy.data.meshes.new(f"V3_{mu_path.stem}_{mat.name}")
            em.from_pydata(v_out, [], f_out)
            uvl = em.uv_layers.new(name="UVMap")
            for poly in em.polygons:
                poly.use_smooth = True
                for li in poly.loop_indices:
                    uvl.data[li].uv = uv_out[em.loops[li].vertex_index]
            em.materials.append(mat)
            em.update()
            return em

        mat_st_geo = _make_cycles_baked_material("Cycles_V3_StockGeo", STOCK_WHITE_TEX, nrm_path=None, flip_v=True)
        mat_st_tiled = _make_cycles_baked_material("Cycles_V3_StockTiled", STOCK_WHITE_TILED_TEX, nrm_path=None, flip_v=False)
        mat_st_dark = _make_cycles_baked_material("Cycles_V3_StockDark", STOCK_DARK_TEX, nrm_path=None, flip_v=False)

        st_delta_v3 = {
            "stock": _load_mu_v3(STOCK_DELTA_MU, mat_st_geo),
            "white": _load_mu_v3(STOCK_DELTA_MU, mat_st_tiled),
            "dark": _load_mu_v3(STOCK_DELTA_MU, mat_st_dark),
        }

        def _spawn_m_v3(
            mesh_obj: Any,
            name: str,
            loc: tuple[float, float, float],
            extra_rot_deg: tuple[float, float, float] = (0.0, 0.0, 0.0),
        ) -> Any:
            obj = bpy.data.objects.new(name, mesh_obj)
            obj.location = Vector(loc)
            q_base = Quaternion((1.0, 0.0, 0.0), math.radians(-90.0))
            q_extra = Euler([math.radians(a) for a in extra_rot_deg], "XYZ").to_quaternion()
            obj.rotation_mode = "QUATERNION"
            obj.rotation_quaternion = q_extra @ q_base
            coll.objects.link(obj)
            return obj

        # ------------------------------------------------------------------
        # SHEET 1: B / AC Helios 2 Corner Closeup (FlushBlend vs Square) + Connector Matrix
        # ------------------------------------------------------------------
        # Layout B / AC:
        #   C = Square Connector (`FlatFront:ElevonBack:FlushBlend`) at X in [0, 5.95], Y in [-2.1867, +3.7602]
        #   B = Delta Type A (`StraightDelta:FlushBack:TaperedTip`) in front of C at (5.95, +5.9469, 0)
        #   A = Stock Delta Type A (`SweptOgive`) outboard (left) of C at (0.0, 0.0, 0)
        def _spawn_bac_assembly(corner_mode: str, fin: str, x_off: float = 0.0, flip_bot: bool = False) -> list[Any]:
            rot = (180.0, 0.0, 0.0) if flip_bot else (0.0, 0.0, 0.0)
            ys = -1.0 if flip_bot else 1.0
            return [
                _spawn("oopsBigSWingSquare", f"FlatFront:ElevonBack:{corner_mode}", fin, (x_off + 5.95, 0.0, 0.0), rot),
                _spawn("oopsBigSDelta6x6", "StraightDelta:FlushBack:TaperedTip", fin, (x_off + 5.95, ys * 5.9469, 0.0), rot),
                _spawn_m_v3(st_delta_v3[fin], f"V3_BAC_DeltaA_{corner_mode}_{'B' if flip_bot else 'T'}", (x_off, 0.0, 0.0), rot),
            ]

        # Panel 1A: Exact B / AC Helios 2 full corner view (FlushBlend, Delta White)
        b1a = _spawn_bac_assembly("FlushBlend", "stock", 0.0, False)
        _aim_camera(cam_obj, (-4.2, 14.2, 9.8), (0.8, 3.2, 0.0), lens=40.0)
        p_b1a = v3_dir / "v3_1a_bac_overview.png"
        bpy.context.scene.render.filepath = str(p_b1a)
        bpy.ops.render.render(write_still=True)
        _clear(b1a)

        # Panel 1B: Tight Macro on B / AC Outer-Front Corner (`FlushBlend` continuous matte RCC, ZERO protruding box!)
        b1b = _spawn_bac_assembly("FlushBlend", "stock", 0.0, False)
        _aim_camera(cam_obj, (-2.8, 7.3, 2.45), (0.15, 3.65, 0.04), lens=54.0)
        p_b1b = v3_dir / "v3_1b_bac_corner_macro.png"
        bpy.context.scene.render.filepath = str(p_b1b)
        bpy.ops.render.render(write_still=True)
        _clear(b1b)

        # Panel 1C: Top Type B (3x6) -> Rect (3x6, FlushBlend) -> Type A (6x6) Junction Closeup!
        # Reproduces the exact forward Helios 2 wing junction from the user's live SPH screenshot!
        b1c = [
            _spawn("oopsBigSWingRect", "FlatFront:FlatBack:FlushBlend", "stock", (2.975, 0.0, 0.0)),
            _spawn("oopsBigSDelta3x6", "StraightDelta:FlushBack:TaperedTip", "stock", (2.975, 5.9469, 0.0)),
            _spawn("oopsBigSDelta6x6", "StraightDelta:FlushBack:TaperedTip", "stock", (0.0, 0.0, 0.0)),
        ]
        _aim_camera(cam_obj, (-3.6, 8.2, 3.2), (0.0, 3.6, 0.0), lens=50.0)
        p_b1c = v3_dir / "v3_1c_top_typeb_junction.png"
        bpy.context.scene.render.filepath = str(p_b1c)
        bpy.ops.render.render(write_still=True)
        _clear(b1c)

        # Panel 1D: Full Helios 2 Port Compound Wing (Type B 3x6 -> Rect FlushBlend -> Type A 6x6 -> Square FlushBlend -> Stock Delta A)
        b1d = [
            _spawn("oopsBigSWingRect", "FlatFront:ElevonBack:SquareCorner", "stock", (8.925, 0.0, 0.0)),
            _spawn("oopsBigSWingSquare", "FlatFront:ElevonBack:FlushBlend", "stock", (5.95, 0.0, 0.0)),
            _spawn_m_v3(st_delta_v3["stock"], "V3_FullH2_StockA", (0.0, 0.0, 0.0)),
            _spawn("oopsBigSWingRect", "FlatFront:FlatBack:FlushBlend", "stock", (8.925, 5.9469, 0.0)),
            _spawn("oopsBigSDelta6x6", "StraightDelta:FlushBack:TaperedTip", "stock", (5.95, 5.9469, 0.0)),
            _spawn("oopsBigSDelta3x6", "StraightDelta:FlushBack:TaperedTip", "stock", (8.925, 11.8938, 0.0)),
        ]
        _aim_camera(cam_obj, (-9.4, 15.8, 12.6), (3.0, 3.8, 0.0), lens=36.0)
        p_b1d = v3_dir / "v3_1d_helios2_full_wing.png"
        bpy.context.scene.render.filepath = str(p_b1d)
        bpy.ops.render.render(write_still=True)
        _clear(b1d)

        _composite_2x2_sheet(
            [p_b1a, p_b1b, p_b1c, p_b1d],
            [
                "HELIOS 2 B / AC LAYOUT - DELTA B (FWD) + STOCK DELTA A (OUT) + CONNECTOR C (FlushBlend)",
                "REAR CORNER MACRO - STOCK BLACK SKIRT + RCC FLOWING CONTINUOUSLY ACROSS B / C / STOCK A",
                "TOP JUNCTION MACRO - TYPE B (3x6) + RECT (FlushBlend) + TYPE A (6x6) [ZERO SKIRT BREAK!]",
                "FULL HELIOS 2 PORT WING - UNBROKEN STOCK BLACK SKIRT FROM TYPE B NOSE TO STOCK DELTA TIP",
            ],
            "BIG-S V3 - STOCK BLACK SKIRT & ZERO-BREAK TOP (3x6) + REAR (6x6) JUNCTIONS",
            "Exact Stock Swept Ogive Black Skirt (11cm) on ALL Variants | Exact 0.000m Type B (63.4 deg) -> FlushBlend Alignment",
            SCRATCH_V3_RENDERS_DIR / "01_helios2_bac_corner.png",
        )

        # ------------------------------------------------------------------
        # SHEET 2: Delta Type A & Type B Switch Matrix + Matte RCC Color/Gloss Match
        # ------------------------------------------------------------------
        # Panel 2A: Delta Type A (top row) & Type B (bottom row) Shape x Back x Corner Matrix
        b2a = [
            # Type A (6x6m): Swept Ogive (stock) | Straight + ElevonBack + FlushCorner | Straight + FlushBack + TaperedTip
            _spawn_m_v3(st_delta_v3["stock"], "V3_TypeA_Ogive", (9.2, +3.4, 0.0)),
            _spawn("oopsBigSDelta6x6", "StraightDelta:ElevonBack:FlushCorner", "stock", (3.0, +3.4, 0.0)),
            _spawn("oopsBigSDelta6x6", "StraightDelta:FlushBack:TaperedTip", "stock", (-3.8, +3.4, 0.0)),
            # Type B (3x6m): Swept Ogive (Elevon+Tapered) | Straight (Elevon+Flush) | Straight (Flush+Tapered)
            _spawn("oopsBigSDelta3x6", "SweptOgive:ElevonBack:TaperedTip", "stock", (7.6, -3.5, 0.0)),
            _spawn("oopsBigSDelta3x6", "StraightDelta:ElevonBack:FlushCorner", "stock", (2.6, -3.5, 0.0)),
            _spawn("oopsBigSDelta3x6", "StraightDelta:FlushBack:TaperedTip", "stock", (-2.4, -3.5, 0.0)),
        ]
        _aim_camera(cam_obj, (-2.8, 17.5, 13.8), (0.6, 0.4, 0.0), lens=36.0)
        p_b2a = v3_dir / "v3_2a_delta_ab_matrix.png"
        bpy.context.scene.render.filepath = str(p_b2a)
        bpy.ops.render.render(write_still=True)
        _clear(b2a)

        # Panel 2B: Raking Sunlight RCC Color & Matte Gloss Match (Stock Delta A vs OOPS Square + OOPS Type B)
        b2b = [
            _spawn("oopsBigSDelta3x6", "SweptOgive:ElevonBack:TaperedTip", "stock", (8.925, 0.0, 0.0)),
            _spawn("oopsBigSWingSquare", "CurvedFront:ElevonBack:SquareCorner", "stock", (5.95, 0.0, 0.0)),
            _spawn_m_v3(st_delta_v3["stock"], "V3_RCC_StockDelta", (0.0, 0.0, 0.0)),
        ]
        _aim_camera(cam_obj, (-1.8, 11.4, 4.4), (1.8, 2.2, 0.0), lens=48.0)
        p_b2b = v3_dir / "v3_2b_rcc_sunlight_match.png"
        bpy.context.scene.render.filepath = str(p_b2b)
        bpy.ops.render.render(write_still=True)
        _clear(b2b)

        # Panel 2C: All 3 Finishes side-by-side (Delta White | Quilted White | Dark Thermal) — Stock + OOPS Pairs
        b2c = [
            # Delta White pair
            _spawn("oopsBigSWingRect", "CurvedFront:ElevonBack:SquareCorner", "stock", (9.2, 0.0, 0.0)),
            _spawn_m_v3(st_delta_v3["stock"], "V3_Fin_DeltaWhite", (6.225, 0.0, 0.0)),
            # Quilted White pair
            _spawn("oopsBigSWingRect", "CurvedFront:ElevonBack:SquareCorner", "white", (1.2, 0.0, 0.0)),
            _spawn_m_v3(st_delta_v3["white"], "V3_Fin_QuiltedWhite", (-1.775, 0.0, 0.0)),
            # Dark Thermal pair
            _spawn("oopsBigSWingRect", "CurvedFront:ElevonBack:SquareCorner", "dark", (-6.8, 0.0, 0.0)),
            _spawn_m_v3(st_delta_v3["dark"], "V3_Fin_DarkThermal", (-9.775, 0.0, 0.0)),
        ]
        _aim_camera(cam_obj, (-3.0, 19.2, 12.2), (-2.2, 0.6, 0.0), lens=38.0)
        p_b2c = v3_dir / "v3_2c_three_finishes.png"
        bpy.context.scene.render.filepath = str(p_b2c)
        bpy.ops.render.render(write_still=True)
        _clear(b2c)

        # Panel 2D: Unlit 1:1 sRGB + Alpha Swatch (Stock ShuttleWings.dds vs Updated OOPS Delta White RCC + Deck)
        sw_dds = _load_image_raw_rgba(STOCK_WHITE_TEX, flip_v=True)
        oo_geo = _load_image_raw_rgba(PARTS_OUT_DIR / f"{DIFF_STOCK_WHITE_STEM}.png", flip_v=False)
        p_b2d = v3_dir / "v3_2d_rcc_swatch.png"
        _build_unlit_swatch_panel(sw_dds, oo_geo, is_dark=False, out_path=p_b2d)

        _composite_2x2_sheet(
            [p_b2a, p_b2b, p_b2c, p_b2d],
            [
                "DELTA TYPE A (BACK) & TYPE B (FRONT) - Swept Ogive | Straight+Elevon+Flush | Straight+Flush+Tapered",
                "RAKING SUNLIGHT RCC CHECK - TYPE B (L) + CONNECTOR (C) + STOCK DELTA A (R) [MATTE RCC MATCH]",
                "ALL 3 FINISHES (STOCK+CONNECTOR PAIRS) - Delta White (L) | Quilted White (C) | Dark Thermal (R)",
                "UNLIT 1x1 ALBEDO & ALPHA SWATCH - STOCK ShuttleWings.dds vs UPDATED DELTA WHITE RCC",
            ],
            "BIG-S V3 - DELTA TYPE A & B SWITCH MATRIX & MATTE RCC LEADING-EDGE CALIBRATION",
            "Identical 4 Switches on Type A & Type B (Shape / Back Edge / Outer Corner / Finish) | Calibrated Matte Weathered RCC",
            SCRATCH_V3_RENDERS_DIR / "02_delta_switches_and_rcc.png",
        )
        print(f"[V3Verify] Rendered 2 verification sheets to {SCRATCH_V3_RENDERS_DIR} in {time.monotonic() - t0:.1f}s")

    # -------------------------------------------------------------------------
    # V2 POLISH VERIFICATION SHEETS (`scratch/bigs_v2_renders/`)
    # -------------------------------------------------------------------------
    if render_mode in ("v2_verify", "all"):
        SCRATCH_V2_RENDERS_DIR.mkdir(parents=True, exist_ok=True)
        v2_dir = SCRATCH_V2_RENDERS_DIR / "panels"
        v2_dir.mkdir(parents=True, exist_ok=True)

        addon_utils.enable("io_object_mu", default_set=False, persistent=False)
        from io_object_mu.mu import Mu  # type: ignore[import-not-found]

        def _load_any_mu_uv(mu_path: Path, mat: Any) -> Any:
            mu = Mu()
            if not mu.read(str(mu_path)):
                raise RuntimeError(f"Failed to read {mu_path}")
            v_out: list[tuple[float, float, float]] = []
            uv_out: list[tuple[float, float]] = []
            f_out: list[tuple[int, int, int]] = []

            def _walk(obj: Any, pm: Matrix, is_root: bool) -> None:
                t = obj.transform
                pos = (0.0, 0.0, 0.0) if is_root else t.localPosition
                m = pm @ Matrix.LocRotScale(Vector(pos), Quaternion(t.localRotation), Vector(t.localScale))
                sm = getattr(obj, "shared_mesh", None)
                if sm is not None and getattr(obj, "renderer", None) is not None and sm.verts:
                    base = len(v_out)
                    for vv in sm.verts:
                        wv = m @ Vector(vv)
                        v_out.append((wv.x, wv.y, wv.z))
                    for uv in sm.uvs:
                        uv_out.append((uv[0], uv[1]))
                    for sub in sm.submeshes:
                        for tri in sub:
                            f_out.append((base + tri[0], base + tri[1], base + tri[2]))
                for ch in obj.children:
                    _walk(ch, m, False)

            _walk(mu.obj, Matrix.Identity(4), True)
            em = bpy.data.meshes.new(f"V2_{mu_path.stem}_{mat.name}")
            em.from_pydata(v_out, [], f_out)
            uvl = em.uv_layers.new(name="UVMap")
            for poly in em.polygons:
                poly.use_smooth = True
                for li in poly.loop_indices:
                    uvl.data[li].uv = uv_out[em.loops[li].vertex_index]
            em.materials.append(mat)
            em.update()
            return em

        mat_st_geo = _make_cycles_baked_material("Cycles_V2_StockGeo", STOCK_WHITE_TEX, nrm_path=None, flip_v=True)
        mat_st_tiled = _make_cycles_baked_material("Cycles_V2_StockTiled", STOCK_WHITE_TILED_TEX, nrm_path=None, flip_v=False)
        mat_st_dark = _make_cycles_baked_material("Cycles_V2_StockDark", STOCK_DARK_TEX, nrm_path=None, flip_v=False)
        mat_el_w = _make_cycles_baked_material(
            "Cycles_V2_ElevWhite", ELEVONS_OUT_DIR / "bigs_elevons_white_DIFF.png", nrm_path=None
        )

        st_delta_meshes = {
            "stock": _load_any_mu_uv(STOCK_DELTA_MU, mat_st_geo),
            "white": _load_any_mu_uv(STOCK_DELTA_MU, mat_st_tiled),
            "dark": _load_any_mu_uv(STOCK_DELTA_MU, mat_st_dark),
        }
        st_tiled_all = {
            "delta": st_delta_meshes["white"],
            "strake": _load_any_mu_uv(STOCK_WINGS_DIR / "ShuttleStrake.mu", mat_st_tiled),
            "elev1": _load_any_mu_uv(STOCK_WINGS_DIR / "ShuttleElevonA.mu", mat_st_tiled),
            "elev2": _load_any_mu_uv(STOCK_WINGS_DIR / "ShuttleElevonB.mu", mat_st_tiled),
            "rudder": _load_any_mu_uv(STOCK_WINGS_DIR / "ShuttleRudder.mu", mat_st_tiled),
        }
        oops_elev_l = (
            _load_any_mu_uv(ELEVONS_OUT_DIR / "oopsBigSElevonLarge.mu", mat_el_w)
            if (ELEVONS_OUT_DIR / "oopsBigSElevonLarge.mu").exists()
            else None
        )

        def _spawn_mesh(
            mesh_obj: Any,
            name: str,
            loc: tuple[float, float, float],
            extra_rot_deg: tuple[float, float, float] = (0.0, 0.0, 0.0),
        ) -> Any:
            obj = bpy.data.objects.new(name, mesh_obj)
            obj.location = Vector(loc)
            q_base = Quaternion((1.0, 0.0, 0.0), math.radians(-90.0))
            q_extra = Euler([math.radians(a) for a in extra_rot_deg], "XYZ").to_quaternion()
            obj.rotation_mode = "QUATERNION"
            obj.rotation_quaternion = q_extra @ q_base
            coll.objects.link(obj)
            return obj

        # ------------------------------------------------------------------
        # SHEET 1: Stock Geometric White Derivation + Tiled Seam Closeups
        # ------------------------------------------------------------------
        sw_dds = _load_image_raw_rgba(STOCK_WHITE_TEX, flip_v=True)
        sw_tiled_st = _load_image_raw_rgba(STOCK_WHITE_TILED_TEX, flip_v=False)
        oo_geo = _load_image_raw_rgba(PARTS_OUT_DIR / f"{DIFF_STOCK_WHITE_STEM}.png", flip_v=False)
        oo_tiled = _load_image_raw_rgba(PARTS_OUT_DIR / f"{DIFF_WHITE_STEM}.png", flip_v=False)

        p1a = v2_dir / "v2_1a_swatch_stock_geo.png"
        _build_unlit_swatch_panel(sw_dds, oo_geo, is_dark=False, out_path=p1a)

        p1b = v2_dir / "v2_1b_swatch_tiled.png"
        _build_unlit_swatch_panel(sw_tiled_st, oo_tiled, is_dark=False, out_path=p1b)

        # Panel 1C: 3D Seam Closeup — Stock Delta (Stock Geometric White) + OOPS Square (Stock Geometric White)
        o1c = [
            _spawn("oopsBigSWingSquare", "CurvedLE:FlatSide", "stock", (5.95, 0.0, 0.0)),
            _spawn_mesh(st_delta_meshes["stock"], "V2_StockDelta_Geo", (0.0, 0.0, 0.0)),
        ]
        _aim_camera(cam_obj, (-0.8, 7.6, 5.4), (0.35, 0.65, 0.0), lens=44.0)
        p1c = v2_dir / "v2_1c_seam_geo_white.png"
        bpy.context.scene.render.filepath = str(p1c)
        bpy.ops.render.render(write_still=True)
        _clear(o1c)

        # Panel 1D: 3D Seam Closeup — Stock Delta (ShuttleWhiteTiled) + OOPS Square (ShuttleWhite Tiled)
        o1d = [
            _spawn("oopsBigSWingSquare", "CurvedLE:FlatSide", "white", (5.95, 0.0, 0.0)),
            _spawn_mesh(st_delta_meshes["white"], "V2_StockDelta_Tiled", (0.0, 0.0, 0.0)),
        ]
        _aim_camera(cam_obj, (-0.8, 7.6, 5.4), (0.35, 0.65, 0.0), lens=44.0)
        p1d = v2_dir / "v2_1d_seam_tiled_white.png"
        bpy.context.scene.render.filepath = str(p1d)
        bpy.ops.render.render(write_still=True)
        _clear(o1d)

        _composite_2x2_sheet(
            [p1a, p1b, p1c, p1d],
            [
                "UNLIT 1x1 SWATCH - STOCK ShuttleWings.dds vs OOPS STOCK GEOMETRIC WHITE",
                "UNLIT 1x1 SWATCH - STOCK ShuttleWings_WhiteTiled vs OOPS SHUTTLE WHITE (TILED)",
                "3D SEAM CLOSEUP - OOPS SQUARE (L) + STOCK BIG-S DELTA (R) [STOCK GEOMETRIC WHITE]",
                "3D SEAM CLOSEUP - OOPS SQUARE (L) + STOCK BIG-S DELTA (R) [TILED WHITE 1x1 SCALE]",
            ],
            "BIG-S V2 TEXTURE CALIBRATION - STOCK GEOMETRIC WHITE & STOCK TILED WHITE SEAM VERIFICATION",
            "bigs_wings_stock_white_DIFF.png (derived from ShuttleWings.dds) | ShuttleWings_WhiteTiled.png (7.032 m/UV physical match)",
            SCRATCH_V2_RENDERS_DIR / "01_stock_white_and_seam.png",
        )

        # ------------------------------------------------------------------
        # SHEET 2: Stock wingShuttleDelta 3 Finishes x Shape Toggle + All 5 Stock Parts Tiled
        # ------------------------------------------------------------------
        # Panel 2A: Stock wingShuttleDelta (StockCurved) in all 3 finishes
        o2a = [
            _spawn_mesh(st_delta_meshes["stock"], "V2_Curved_Geo", (6.2, 0.0, 0.0)),
            _spawn_mesh(st_delta_meshes["white"], "V2_Curved_Tiled", (0.2, 0.0, 0.0)),
            _spawn_mesh(st_delta_meshes["dark"], "V2_Curved_Dark", (-5.8, 0.0, 0.0)),
        ]
        _aim_camera(cam_obj, (-1.8, 16.0, 10.6), (-1.9, 0.6, 0.0), lens=38.0)
        p2a = v2_dir / "v2_2a_stock_curved_3fin.png"
        bpy.context.scene.render.filepath = str(p2a)
        bpy.ops.render.render(write_still=True)
        _clear(o2a)

        # Panel 2B: Stock wingShuttleDelta toggled to Flush Triangle (FlushElevonTE + FlushCorner) in all 3 finishes
        o2b = [
            _spawn("oopsBigSDelta6x6", "CurvedTE:FlushCorner", "stock", (6.8, 0.0, 0.0)),
            _spawn("oopsBigSDelta6x6", "CurvedTE:FlushCorner", "white", (0.2, 0.0, 0.0)),
            _spawn("oopsBigSDelta6x6", "CurvedTE:FlushCorner", "dark", (-6.4, 0.0, 0.0)),
        ]
        _aim_camera(cam_obj, (-2.6, 17.5, 11.4), (-2.5, 0.6, 0.0), lens=38.0)
        p2b = v2_dir / "v2_2b_flush_tri_3fin.png"
        bpy.context.scene.render.filepath = str(p2b)
        bpy.ops.render.render(write_still=True)
        _clear(o2b)

        # Panel 2C: Shape Toggle Alignment Check (all 4 wingShuttleDelta shapeSwitch options on identical Y=-2.1867 datum)
        o2c = [
            _spawn_mesh(st_delta_meshes["stock"], "V2_Shape_Curved", (10.5, 0.0, 0.0)),
            _spawn("oopsBigSDelta6x6", "CurvedTE:FlushCorner", "stock", (3.8, 0.0, 0.0)),
            _spawn("oopsBigSDelta6x6", "FlushTE:FlushCorner", "stock", (-2.8, 0.0, 0.0)),
            _spawn("oopsBigSDelta6x6", "FlatSlab:FlushCorner", "stock", (-9.4, 0.0, 0.0)),
        ]
        cam_data.type = "ORTHO"
        cam_data.ortho_scale = 28.0
        cam_obj.location = Vector((-1.6, 0.75, 18.0))
        cam_obj.rotation_euler = Euler((0.0, 0.0, 0.0), "XYZ")
        p2c = v2_dir / "v2_2c_shape_toggle_ortho.png"
        bpy.context.scene.render.filepath = str(p2c)
        bpy.ops.render.render(write_still=True)
        cam_data.type = "PERSP"
        _clear(o2c)

        # Panel 2D: All 5 Stock Big-S Parts rendered in new `ShuttleWhiteTiled` finish
        o2d = [
            _spawn_mesh(st_tiled_all["delta"], "V2_All5_Delta", (5.5, 0.2, 0.0)),
            _spawn_mesh(st_tiled_all["strake"], "V2_All5_Strake", (-1.5, 0.2, 0.0)),
            _spawn_mesh(st_tiled_all["elev2"], "V2_All5_Elev2", (3.5, -2.5, 0.0)),
            _spawn_mesh(st_tiled_all["elev1"], "V2_All5_Elev1", (0.6, -2.5, 0.0)),
            _spawn_mesh(st_tiled_all["rudder"], "V2_All5_Rudder", (-4.2, -0.2, 0.0)),
        ]
        _aim_camera(cam_obj, (-1.8, 14.5, 10.2), (-1.4, -0.1, 0.0), lens=38.0)
        p2d = v2_dir / "v2_2d_all5_stock_tiled.png"
        bpy.context.scene.render.filepath = str(p2d)
        bpy.ops.render.render(write_still=True)
        _clear(o2d)

        _composite_2x2_sheet(
            [p2a, p2b, p2c, p2d],
            [
                "STOCK wingShuttleDelta (StockCurved) - GEO WHITE (L) | TILED (C) | DARK (R)",
                "STOCK wingShuttleDelta (FlushElevonTE) - GEO WHITE (L) | TILED (C) | DARK (R)",
                "TOP ORTHO ALIGNMENT - StockCurved | FlushElevonTE | FlushForeAftTE | FlushFlatSlab",
                "ALL 5 STOCK BIG-S PARTS IN ShuttleWhiteTiled (Delta, Strake, Elevon 1 & 2, Rudder)",
            ],
            "STOCK BIG-S DELTA WING - B9 SHAPE SWITCH & 3-FINISH SUITE (wingShuttleDelta + ALL 5 STOCK PARTS)",
            "Save-safe defaults (StockCurved + Stock Geometric White) | Exact 0.000 m root/chord/thickness alignment | Zero UV distortion",
            SCRATCH_V2_RENDERS_DIR / "02_stock_delta_variants.png",
        )

        # ------------------------------------------------------------------
        # SHEET 3: Corner/Edge Matrix + Non-Thinning Flush Delta + Helios 2 Exact Layout
        # ------------------------------------------------------------------
        # Panel 3A: 2x2 Square Connector Corner Matrix (Type C 3.75m for crisp close framing)
        # Front row (closer to +Y camera): FlatLE+FlatSide (L), FlatLE+CurvedSide (R)
        # Back row: CurvedLE+FlatSide (L), CurvedLE+CurvedSide (R)
        o3a = [
            _spawn("oopsBigSWingSquare375", "FlatLE:FlatSide", "stock", (4.5, +2.6, 0.0)),
            _spawn("oopsBigSWingSquare375", "FlatLE:CurvedSide", "stock", (-0.6, +2.6, 0.0)),
            _spawn("oopsBigSWingSquare375", "CurvedLE:FlatSide", "stock", (4.5, -2.5, 0.0)),
            _spawn("oopsBigSWingSquare375", "CurvedLE:CurvedSide", "stock", (-0.6, -2.5, 0.0)),
        ]
        _aim_camera(cam_obj, (-4.2, 12.2, 7.6), (0.0, 0.1, 0.0), lens=40.0)
        p3a = v2_dir / "v2_3a_square_corner_matrix.png"
        bpy.context.scene.render.filepath = str(p3a)
        bpy.ops.render.render(write_still=True)
        _clear(o3a)

        # Panel 3B: Flush Delta Corner Macro — FlushTE+FlushCorner vs FlushTE+SharpCorner mated to Square(FlatLE+FlatSide)!
        # Camera positioned aft-outboard looking right at the outer trailing corner junction!
        o3b = [
            # Left pair (camera right / +X): FlushCorner mated to FlatLE Square -> ZERO wedge gap!
            _spawn("oopsBigSWingSquare", "FlatLE:FlatSide", "stock", (8.2, 0.0, 0.0)),
            _spawn("oopsBigSDelta6x6", "FlushTE:FlushCorner", "stock", (8.2, 5.9469, 0.0)),
            # Right pair (camera left / -X): SharpCorner (exposed tapered) for contrast
            _spawn("oopsBigSWingSquare", "FlatLE:FlatSide", "stock", (0.8, 0.0, 0.0)),
            _spawn("oopsBigSDelta6x6", "FlushTE:SharpCorner", "stock", (0.8, 5.9469, 0.0)),
        ]
        _aim_camera(cam_obj, (-9.8, 7.2, 3.2), (-0.5, 3.7, 0.0), lens=46.0)
        p3b = v2_dir / "v2_3b_delta_flush_corner_macro.png"
        bpy.context.scene.render.filepath = str(p3b)
        bpy.ops.render.render(write_still=True)
        _clear(o3b)

        # Panel 3C: Helios 2 Exact Port Wing Layout (top 3/4 view, Stock Geometric White)
        # Reproduces SPH/Helios 2.craft exact tiling:
        #   Aft row (Y=0): Rect(FlatLE+FlatSide, X in [5.95..8.925]) + Square(FlatLE+FlatSide, X in [0..5.95])
        #                  + Outboard wingShuttleDelta(StockCurved, X in [-4.97..0])
        #   Mid row (Y=+5.9469): Rect(FlatSlab+FlatSide, X in [5.95..8.925]) + FlushDelta6x6(FlushTE+FlushCorner, X in [0..5.95])
        #   Fwd row (Y=+11.8938): Delta3x6(FlushTE+FlushCorner, X in [5.95..8.925])
        def _build_helios2_port_wing(fin: str, flip_bottom: bool = False) -> list[Any]:
            rot = (180.0, 0.0, 0.0) if flip_bottom else (0.0, 0.0, 0.0)
            y_sgn = -1.0 if flip_bottom else 1.0
            items = [
                _spawn("oopsBigSWingRect", "FlatLE:FlatSide", fin, (8.925, 0.0, 0.0), rot),
                _spawn("oopsBigSWingSquare", "FlatLE:FlatSide", fin, (5.95, 0.0, 0.0), rot),
                _spawn_mesh(st_delta_meshes[fin], f"V2_H2_OutDelta_{'B' if flip_bottom else 'T'}", (0.0, 0.0, 0.0), rot),
                _spawn("oopsBigSWingRect", "FlatSlab:FlatSide", fin, (8.925, y_sgn * 5.9469, 0.0), rot),
                _spawn("oopsBigSDelta6x6", "FlushTE:FlushCorner", fin, (5.95, y_sgn * 5.9469, 0.0), rot),
                _spawn("oopsBigSDelta3x6", "FlushTE:FlushCorner", fin, (8.925, y_sgn * 11.8938, 0.0), rot),
            ]
            if oops_elev_l is not None:
                items.append(_spawn_mesh(oops_elev_l, f"V2_H2_Elev1_{'B' if flip_bottom else 'T'}", (4.5, y_sgn * -2.1867, 0.0), rot))
                items.append(_spawn_mesh(oops_elev_l, f"V2_H2_Elev2_{'B' if flip_bottom else 'T'}", (1.6, y_sgn * -2.1867, 0.0), rot))
            return items

        o3c = _build_helios2_port_wing("stock", flip_bottom=False)
        _aim_camera(cam_obj, (-9.2, 16.2, 13.5), (3.2, 3.8, 0.0), lens=36.0)
        p3c = v2_dir / "v2_3c_helios2_top.png"
        bpy.context.scene.render.filepath = str(p3c)
        bpy.ops.render.render(write_still=True)
        _clear(o3c)

        # Panel 3D: Helios 2 Exact Port Wing Layout — 180-deg Underside Flip (zero inverted normals, zero wedge gap!)
        floor_obj.hide_render = True
        o3d = _build_helios2_port_wing("stock", flip_bottom=True)
        _aim_camera(cam_obj, (-9.2, -16.2, 13.5), (3.2, -3.8, 0.0), lens=36.0)
        p3d = v2_dir / "v2_3d_helios2_bottom.png"
        bpy.context.scene.render.filepath = str(p3d)
        bpy.ops.render.render(write_still=True)
        _clear(o3d)
        floor_obj.hide_render = False

        _composite_2x2_sheet(
            [p3a, p3b, p3c, p3d],
            [
                "SQUARE 2x2 CORNERS - Flat+Flat / Flat+Curved (FRONT) | Curved+Flat / Curved+Curved (BACK)",
                "FLUSH DELTA CORNER MACRO - FlushCorner ZERO GAP (BACK) vs SharpCorner TAPERED (FRONT)",
                "HELIOS 2 PORT WING LAYOUT - TOP VIEW (Stock Geometric White, Zero Wedge Gaps)",
                "HELIOS 2 PORT WING LAYOUT - 180-DEG UNDERSIDE FLIP (Outward Normals & Flush Seams)",
            ],
            "BIG-S V2 CORNER MATRIX & HELIOS 2 COMPOUND WINGBOX VERIFICATION",
            "Orthogonal Front x Side Corners | Non-Thinning FlushCorner Delta Mated to FlatLE Square | 0 Inverted Normals",
            SCRATCH_V2_RENDERS_DIR / "03_corner_and_helios2_layout.png",
        )
        print(f"[V2Verify] Rendered 3 verification sheets to {SCRATCH_V2_RENDERS_DIR} in {time.monotonic() - t0:.1f}s")

    # -------------------------------------------------------------------------
    # SHEET D: Right-Angle Delta + Smooth White Verification (`scratch/bigs_delta_renders/`)
    # -------------------------------------------------------------------------
    if render_mode in ("delta_verify", "all"):
        SCRATCH_DELTA_RENDERS_DIR.mkdir(parents=True, exist_ok=True)
        dv_dir = SCRATCH_DELTA_RENDERS_DIR / "panels"
        dv_dir.mkdir(parents=True, exist_ok=True)

        # Load stock Big-S Delta Wing & OOPS Straight Big-S Elevon 2 for true-to-game seam verification
        stock_uv_mesh = _load_stock_delta_wing_mesh_uv()
        mat_stock_white = _make_cycles_baked_material(
            "Cycles_DV_StockWhite", STOCK_WHITE_TEX, nrm_path=None, flip_v=True
        )
        mat_stock_dark = _make_cycles_baked_material(
            "Cycles_DV_StockDark", STOCK_DARK_TEX, nrm_path=None, flip_v=False
        )
        stock_white_m = stock_uv_mesh.copy() if stock_uv_mesh else None
        if stock_white_m:
            stock_white_m.materials.clear()
            stock_white_m.materials.append(mat_stock_white)
        stock_dark_m = stock_uv_mesh.copy() if stock_uv_mesh else None
        if stock_dark_m:
            stock_dark_m.materials.clear()
            stock_dark_m.materials.append(mat_stock_dark)

        def _spawn_stock_dv(dark: bool, loc: tuple[float, float, float]) -> Any:
            m = stock_dark_m if dark else stock_white_m
            assert m is not None
            obj = bpy.data.objects.new(f"DV_Stock_{'Dark' if dark else 'White'}", m)
            obj.location = Vector(loc)
            obj.rotation_mode = "QUATERNION"
            obj.rotation_quaternion = Quaternion((1.0, 0.0, 0.0), math.radians(-90.0))
            coll.objects.link(obj)
            return obj

        def _load_elevon_mesh(mu_path: Path, mat: Any) -> Any | None:
            if not mu_path.exists():
                return None
            addon_utils.enable("io_object_mu", default_set=False, persistent=False)
            from io_object_mu.mu import Mu  # type: ignore[import-not-found]
            mu = Mu()
            if not mu.read(str(mu_path)):
                return None
            v_out: list[tuple[float, float, float]] = []
            uv_out: list[tuple[float, float]] = []
            f_out: list[tuple[int, int, int]] = []

            def _walk_e(obj: Any, pm: Matrix, is_root: bool) -> None:
                t = obj.transform
                pos = (0.0, 0.0, 0.0) if is_root else t.localPosition
                m = pm @ Matrix.LocRotScale(Vector(pos), Quaternion(t.localRotation), Vector(t.localScale))
                sm = getattr(obj, "shared_mesh", None)
                if sm is not None and getattr(obj, "renderer", None) is not None and sm.verts:
                    base = len(v_out)
                    for vv in sm.verts:
                        wv = m @ Vector(vv)
                        v_out.append((wv.x, wv.y, wv.z))
                    for uv in sm.uvs:
                        uv_out.append((uv[0], uv[1]))
                    for sub in sm.submeshes:
                        for tri in sub:
                            f_out.append((base + tri[0], base + tri[1], base + tri[2]))
                for ch in obj.children:
                    _walk_e(ch, m, False)

            _walk_e(mu.obj, Matrix.Identity(4), True)
            em = bpy.data.meshes.new(f"DV_{mu_path.stem}")
            em.from_pydata(v_out, [], f_out)
            uvl = em.uv_layers.new(name="UVMap")
            for poly in em.polygons:
                poly.use_smooth = False
                for li in poly.loop_indices:
                    uvl.data[li].uv = uv_out[em.loops[li].vertex_index]
            em.materials.append(mat)
            em.update()
            return em

        mat_elev_w = _make_cycles_baked_material(
            "Cycles_DV_ElevWhite", ELEVONS_OUT_DIR / "bigs_elevons_white_DIFF.png", nrm_path=None
        )
        mat_elev_d = _make_cycles_baked_material(
            "Cycles_DV_ElevDark", ELEVONS_OUT_DIR / "bigs_elevons_dark_DIFF.png", nrm_path=None
        )
        elev_w_mesh = _load_elevon_mesh(ELEVONS_OUT_DIR / "oopsBigSElevonLarge.mu", mat_elev_w)
        elev_d_mesh = _load_elevon_mesh(ELEVONS_OUT_DIR / "oopsBigSElevonLarge.mu", mat_elev_d)

        def _spawn_elevon(dark: bool, loc: tuple[float, float, float]) -> Any | None:
            em = elev_d_mesh if dark else elev_w_mesh
            if em is None:
                return None
            obj = bpy.data.objects.new(f"DV_Elev_{'D' if dark else 'W'}", em)
            obj.location = Vector(loc)
            obj.rotation_mode = "QUATERNION"
            obj.rotation_quaternion = Quaternion((1.0, 0.0, 0.0), math.radians(-90.0))
            coll.objects.link(obj)
            return obj

        def _render_ortho_top(objs: list[Any], center: tuple[float, float], ortho_scale: float, out_p: Path) -> None:
            cam_data.type = "ORTHO"
            cam_data.ortho_scale = ortho_scale
            cam_obj.location = Vector((center[0], center[1], 18.0))
            cam_obj.rotation_euler = Euler((0.0, 0.0, 0.0), "XYZ")
            bpy.context.scene.render.filepath = str(out_p)
            bpy.ops.render.render(write_still=True)
            cam_data.type = "PERSP"
            _clear(objs)

        # --- SHEET 1: 01_top_ortho_family.png (Top Ortho of all 3 Delta parts x Finishes & Tips) ---
        # Panel 1A: All 3 Right-Angle Deltas (SharpCorner) in Shuttle White (Tiled)
        s1a = [
            _spawn("oopsBigSDelta6x6", "CurvedTE:SharpCorner", "white", (7.6, 0.0, 0.0)),
            _spawn("oopsBigSDelta3x6", "CurvedTE:SharpCorner", "white", (0.8, 0.0, 0.0)),
            _spawn("oopsBigSDelta375", "CurvedTE:SharpCorner", "white", (-3.2, -0.3117, 0.0)),
        ]
        p_s1a = dv_dir / "s1a_top_tiled.png"
        _render_ortho_top(s1a, (0.3, 0.65), 16.5, p_s1a)

        # Panel 1B: All 3 Right-Angle Deltas (SharpCorner) in Stock White (Smooth)
        s1b = [
            _spawn("oopsBigSDelta6x6", "CurvedTE:SharpCorner", "smooth", (7.6, 0.0, 0.0)),
            _spawn("oopsBigSDelta3x6", "CurvedTE:SharpCorner", "smooth", (0.8, 0.0, 0.0)),
            _spawn("oopsBigSDelta375", "CurvedTE:SharpCorner", "smooth", (-3.2, -0.3117, 0.0)),
        ]
        p_s1b = dv_dir / "s1b_top_smooth.png"
        _render_ortho_top(s1b, (0.3, 0.65), 16.5, p_s1b)

        # Panel 1C: All 3 Right-Angle Deltas (ClippedTip) in Dark Thermal
        s1c = [
            _spawn("oopsBigSDelta6x6", "CurvedTE:ClippedTip", "dark", (7.6, 0.0, 0.0)),
            _spawn("oopsBigSDelta3x6", "CurvedTE:ClippedTip", "dark", (0.8, 0.0, 0.0)),
            _spawn("oopsBigSDelta375", "CurvedTE:ClippedTip", "dark", (-3.2, -0.3117, 0.0)),
        ]
        p_s1c = dv_dir / "s1c_top_dark_clipped.png"
        _render_ortho_top(s1c, (0.3, 0.65), 16.5, p_s1c)

        # Panel 1D: Perspective Hero of all 3 Deltas (Tiled, Smooth, Dark)
        s1d = [
            _spawn("oopsBigSDelta6x6", "CurvedTE:SharpCorner", "white", (7.4, 0.0, 0.0)),
            _spawn("oopsBigSDelta3x6", "CurvedTE:SharpCorner", "smooth", (0.6, 0.0, 0.0)),
            _spawn("oopsBigSDelta375", "CurvedTE:ClippedTip", "dark", (-3.4, -0.3117, 0.0)),
        ]
        _aim_camera(cam_obj, (-2.8, 13.8, 8.8), (0.6, 0.5, 0.0), lens=40.0)
        p_s1d = dv_dir / "s1d_persp_trio.png"
        bpy.context.scene.render.filepath = str(p_s1d)
        bpy.ops.render.render(write_still=True)
        _clear(s1d)

        _composite_2x2_sheet(
            [p_s1a, p_s1b, p_s1c, p_s1d],
            [
                "TOP ORTHO - SHUTTLE WHITE (TILED) | 3.75m (L) | 3x6m (C) | 6x6m (R)",
                "TOP ORTHO - STOCK WHITE (SMOOTH) | 3.75m (L) | 3x6m (C) | 6x6m (R)",
                "TOP ORTHO - DARK THERMAL (CLIPPED TIP) | 3.75m (L) | 3x6m (C) | 6x6m (R)",
                "PERSPECTIVE HERO - TILED WHITE (L) | SMOOTH WHITE (C) | DARK THERMAL (R)",
            ],
            "OOPS AEROSPACE - FLUSH-EDGE RIGHT-ANGLE BIG-S DELTA WING FAMILY (TOP ORTHO & FINISHES)",
            "oopsBigSDelta6x6 (45 deg, 17.7 m2, 300 LF) | oopsBigSDelta3x6 (63.4 deg, 8.8 m2, 150 LF) | oopsBigSDelta375 (45 deg, 7.0 m2, 120 LF)",
            SCRATCH_DELTA_RENDERS_DIR / "01_top_ortho_family.png",
        )

        # --- SHEET 2: 02_bottom_and_variants.png (Underside Normals + Edge x Tip Matrix) ---
        # Panel 2A: Explicit Underside Verification (180 deg X-flip) — verify zero inverted normals / backface holes!
        floor_obj.hide_render = True
        s2a = [
            _spawn("oopsBigSDelta6x6", "CurvedTE:SharpCorner", "white", (7.4, 0.0, 0.0), extra_rot_deg=(180.0, 0.0, 0.0)),
            _spawn("oopsBigSDelta6x6", "FlushTE:ClippedTip", "smooth", (0.2, 0.0, 0.0), extra_rot_deg=(180.0, 0.0, 0.0)),
            _spawn("oopsBigSDelta375", "FlatSlab:SharpCorner", "dark", (-6.2, 0.0, 0.0), extra_rot_deg=(180.0, 0.0, 0.0)),
        ]
        _aim_camera(cam_obj, (-1.8, -16.2, 10.6), (-0.8, -0.4, 0.0), lens=36.0)
        p_s2a = dv_dir / "s2a_bottom_normals.png"
        bpy.context.scene.render.filepath = str(p_s2a)
        bpy.ops.render.render(write_still=True)
        _clear(s2a)
        floor_obj.hide_render = False

        # Panel 2B: Edge Style Trio (FlatSlab L | FlushTE C | CurvedTE R from aft -Y camera, SharpCorner, Tiled White)
        s2b = [
            _spawn("oopsBigSDelta375", "CurvedTE:SharpCorner", "white", (6.0, 0.0, 0.0)),
            _spawn("oopsBigSDelta375", "FlushTE:SharpCorner", "white", (1.6, 0.0, 0.0)),
            _spawn("oopsBigSDelta375", "FlatSlab:SharpCorner", "white", (-2.8, 0.0, 0.0)),
        ]
        _aim_camera(cam_obj, (-0.4, -12.6, 6.0), (-0.3, -0.2, 0.0), lens=36.0)
        p_s2b = dv_dir / "s2b_edge_trio_aft.png"
        bpy.context.scene.render.filepath = str(p_s2b)
        bpy.ops.render.render(write_still=True)
        _clear(s2b)

        # Panel 2C: Wingtip Comparison Macro (SharpCorner vs ClippedTip anodized end-rib, framed cleanly)
        s2c = [
            _spawn("oopsBigSDelta6x6", "CurvedTE:SharpCorner", "white", (5.95, 2.2, 0.0)),
            _spawn("oopsBigSDelta6x6", "CurvedTE:ClippedTip", "white", (5.95, -2.0, 0.0)),
        ]
        _aim_camera(cam_obj, (-3.8, -4.6, 2.5), (1.1, -1.6, 0.0), lens=42.0)
        p_s2c = dv_dir / "s2c_tip_macro.png"
        bpy.context.scene.render.filepath = str(p_s2c)
        bpy.ops.render.render(write_still=True)
        _clear(s2c)

        # Panel 2D: Edge Style Trio (CurvedTE L | FlushTE C | FlatSlab R from fwd +Y camera, ClippedTip, Dark Thermal)
        s2d = [
            _spawn("oopsBigSDelta375", "CurvedTE:ClippedTip", "dark", (6.0, 0.0, 0.0)),
            _spawn("oopsBigSDelta375", "FlushTE:ClippedTip", "dark", (1.6, 0.0, 0.0)),
            _spawn("oopsBigSDelta375", "FlatSlab:ClippedTip", "dark", (-2.8, 0.0, 0.0)),
        ]
        _aim_camera(cam_obj, (-0.4, 12.6, 6.0), (-0.3, 0.2, 0.0), lens=36.0)
        p_s2d = dv_dir / "s2d_edge_trio_dark.png"
        bpy.context.scene.render.filepath = str(p_s2d)
        bpy.ops.render.render(write_still=True)
        _clear(s2d)

        _composite_2x2_sheet(
            [p_s2a, p_s2b, p_s2c, p_s2d],
            [
                "UNDERSIDE 180-DEG FLIP - BOTTOM SKIN NORMAL & WINDING VERIFICATION",
                "AFT VIEW - FLAT SLAB (L) | FLUSH TE (C) | CURVED TE (R) [SHARP CORNER]",
                "WINGTIP MACRO - CRISP 45-DEG SHARP CORNER (BACK) vs CLIPPED TIP RIB (FRONT)",
                "FWD VIEW - CURVED TE (L) | FLUSH TE (C) | FLAT SLAB (R) [CLIPPED, DARK]",
            ],
            "OOPS BIG-S RIGHT-ANGLE DELTA - UNDERSIDE AUDIT, EDGE STYLES & WINGTIP VARIANTS",
            "Orthogonal B9PartSwitch - edgeSwitch (CurvedTE / FlushTE / FlatSlab) x tipSwitch (SharpCorner / ClippedTip) x finishSwitch",
            SCRATCH_DELTA_RENDERS_DIR / "02_bottom_and_variants.png",
        )

        # --- SHEET 3: 03_seam_closeup_assembly.png (Square + Delta + FlushTE + Straight Elevon) ---
        def _build_wing_assembly(fin: str) -> list[Any]:
            is_dark = fin == "dark"
            items = [
                # Aft inboard: 6x6 Square Connector (FlatLE) spanning X in [0, 5.95], Y in [-2.1867, +3.7602]
                _spawn("oopsBigSWingSquare", "FlatLE", fin, (5.95, 0.0, 0.0)),
                # Fwd inboard: 6x6 Right-Angle Delta (FlushTE) mated flush at Y = +3.7602!
                _spawn("oopsBigSDelta6x6", "FlushTE:SharpCorner", fin, (5.95, 5.9469, 0.0)),
                # Outboard: 6x6 Right-Angle Delta (CurvedTE) mated flush at X = 0.0!
                _spawn("oopsBigSDelta6x6", "CurvedTE:SharpCorner", fin, (0.0, 0.0, 0.0)),
            ]
            # Two Big-S Straight Elevons mounted flush along the continuous 11.9 m trailing edge (Y = -2.1867)
            e1 = _spawn_elevon(is_dark, (3.0, -2.1867, 0.0))
            e2 = _spawn_elevon(is_dark, (-1.6, -2.1867, 0.0))
            if e1:
                items.append(e1)
            if e2:
                items.append(e2)
            return items

        # Panel 3A: Full Seamless Spaceplane Wingbox — Shuttle White (Tiled)
        s3a = _build_wing_assembly("white")
        _aim_camera(cam_obj, (-5.5, 16.5, 12.5), (0.6, 2.0, 0.0), lens=38.0)
        p_s3a = dv_dir / "s3a_assembly_tiled.png"
        bpy.context.scene.render.filepath = str(p_s3a)
        bpy.ops.render.render(write_still=True)
        _clear(s3a)

        # Panel 3B: Full Seamless Spaceplane Wingbox — Stock White (Smooth)
        s3b = _build_wing_assembly("smooth")
        _aim_camera(cam_obj, (-5.5, 16.5, 12.5), (0.6, 2.0, 0.0), lens=38.0)
        p_s3b = dv_dir / "s3b_assembly_smooth.png"
        bpy.context.scene.render.filepath = str(p_s3b)
        bpy.ops.render.render(write_still=True)
        _clear(s3b)

        # Panel 3C: Seam Closeup — Square (FlatLE) + Delta (FlushTE) + Delta (CurvedTE) Triple Junction (Tiled)
        s3c = _build_wing_assembly("white")
        _aim_camera(cam_obj, (-3.6, 8.8, 3.8), (0.4, 3.4, 0.05), lens=50.0)
        p_s3c = dv_dir / "s3c_seam_junction_tiled.png"
        bpy.context.scene.render.filepath = str(p_s3c)
        bpy.ops.render.render(write_still=True)
        _clear(s3c)

        # Panel 3D: Seam Closeup — Square + Delta + Straight Elevon Trailing Edge Mate (Smooth White)
        s3d = _build_wing_assembly("smooth")
        _aim_camera(cam_obj, (-3.8, -7.8, 3.1), (0.5, -2.1, 0.0), lens=50.0)
        p_s3d = dv_dir / "s3d_seam_elevon_smooth.png"
        bpy.context.scene.render.filepath = str(p_s3d)
        bpy.ops.render.render(write_still=True)
        _clear(s3d)

        _composite_2x2_sheet(
            [p_s3a, p_s3b, p_s3c, p_s3d],
            [
                "FULL 12m COMPOUND DELTA ASSEMBLY - SHUTTLE WHITE (TILED)",
                "FULL 12m COMPOUND DELTA ASSEMBLY - STOCK WHITE (SMOOTH)",
                "SEAM CLOSEUP - SQUARE (FlatLE) + DELTA (FlushTE) + DELTA (CurvedTE) [TILED]",
                "SEAM CLOSEUP - SQUARE + DELTA + STRAIGHT ELEVON TRAILING EDGE [SMOOTH]",
            ],
            "OOPS BIG-S MODULAR WINGBOX SEAM VERIFICATION (SQUARE + RIGHT-ANGLE DELTAS + ELEVONS)",
            "Zero Z-Fighting | Flush 0.648m Fore-Aft & Spanwise Seams | Aligned 1x1 Panel Grid | Seamless Straight Elevon Trailing Edge",
            SCRATCH_DELTA_RENDERS_DIR / "03_seam_closeup_assembly.png",
        )

        # --- SHEET 4: 04_finish_comparison.png (Stock White Match + Cross-Matched Finishes) ---
        # Panel 4A: Stock Delta (R) mated flush to OOPS Rect (C, Stock White Smooth) + OOPS Delta 6x6 (L, Stock White Smooth)
        s4a = [
            _spawn("oopsBigSDelta6x6", "CurvedTE:SharpCorner", "smooth", (8.925, 0.0, 0.0)),
            _spawn("oopsBigSWingRect", "CurvedLE", "smooth", (2.975, 0.0, 0.0)),
            _spawn_stock_dv(False, (0.0, 0.0, 0.0)),
        ]
        _aim_camera(cam_obj, (0.5, 14.5, 9.2), (1.8, 0.6, 0.0), lens=38.0)
        p_s4a = dv_dir / "s4a_stock_smooth_match.png"
        bpy.context.scene.render.filepath = str(p_s4a)
        bpy.ops.render.render(write_still=True)
        _clear(s4a)

        # Panel 4B: OOPS Square (L) + OOPS Delta 6x6 (R) in Tiled Shuttle White vs Dark Thermal
        s4b = [
            _spawn("oopsBigSWingRect", "CurvedLE", "white", (6.2, 0.0, 0.0)),
            _spawn("oopsBigSDelta6x6", "CurvedTE:SharpCorner", "white", (3.225, 0.0, 0.0)),
            _spawn("oopsBigSWingRect", "CurvedLE", "dark", (-3.8, 0.0, 0.0)),
            _spawn("oopsBigSDelta6x6", "CurvedTE:SharpCorner", "dark", (-6.775, 0.0, 0.0)),
        ]
        _aim_camera(cam_obj, (-2.8, 17.2, 11.2), (-2.2, 0.5, 0.0), lens=38.0)
        p_s4b = dv_dir / "s4b_tiled_and_dark.png"
        bpy.context.scene.render.filepath = str(p_s4b)
        bpy.ops.render.render(write_still=True)
        _clear(s4b)

        # Panel 4C & 4D: Unlit 1:1 sRGB Albedo Swatch Comparisons (Stock White vs OOPS Smooth White & OOPS Tiled White)
        sw_arr = _load_image_raw_rgba(STOCK_WHITE_TEX, flip_v=True)
        sm_arr = _load_image_raw_rgba(PARTS_OUT_DIR / f"{DIFF_STOCK_WHITE_STEM}.png", flip_v=False)
        tw_arr = _load_image_raw_rgba(PARTS_OUT_DIR / f"{DIFF_WHITE_STEM}.png", flip_v=False)

        p_s4c = dv_dir / "s4c_swatch_smooth.png"
        _build_unlit_swatch_panel(sw_arr, sm_arr, is_dark=False, out_path=p_s4c)

        p_s4d = dv_dir / "s4d_swatch_tiled.png"
        _build_unlit_swatch_panel(sw_arr, tw_arr, is_dark=False, out_path=p_s4d)

        _composite_2x2_sheet(
            [p_s4a, p_s4b, p_s4c, p_s4d],
            [
                "SMOOTH WHITE MATCH - OOPS DELTA (L) + OOPS RECT (C) + STOCK DELTA (R)",
                "CROSS-MATCHED FINISHES - TILED WHITE PAIR (L) vs DARK THERMAL PAIR (R)",
                "UNLIT 1x1 SWATCH - STOCK ShuttleWings.dds vs OOPS STOCK WHITE (SMOOTH)",
                "UNLIT 1x1 SWATCH - STOCK ShuttleWings.dds vs OOPS SHUTTLE WHITE (TILED)",
            ],
            "OOPS BIG-S WING FAMILY - CROSS-MATCHED B9 FINISH CALIBRATION (SMOOTH / TILED / DARK)",
            "All 7 OOPS Big-S Wings share 5 colocated 2048x2048 textures (_DIFF + _NRM) with independent Smooth vs Tiled normal maps",
            SCRATCH_DELTA_RENDERS_DIR / "04_finish_comparison.png",
        )
        print(f"[DeltaVerify] Rendered 4 verification sheets to {SCRATCH_DELTA_RENDERS_DIR} in {time.monotonic() - t0:.1f}s")

    # -------------------------------------------------------------------------
    # SHEET C: Stock Big-S Side-by-Side Comparison (`bigs_wings_stock_comparison.png`)
    # -------------------------------------------------------------------------
    if render_mode in ("comparison", "all"):
        stock_uv_mesh = _load_stock_delta_wing_mesh_uv()
        if stock_uv_mesh is None:
            raise RuntimeError(f"Stock Big-S Delta Wing not found at {STOCK_DELTA_MU}")

        mat_stock_white = _make_cycles_baked_material(
            "Cycles_StockBigS_White",
            STOCK_WHITE_TEX,
            nrm_path=None,
            flip_v=True,
        )
        mat_stock_dark = _make_cycles_baked_material(
            "Cycles_StockBigS_Dark",
            STOCK_DARK_TEX,
            nrm_path=None,
            flip_v=False,
        )

        stock_white_mesh = stock_uv_mesh.copy()
        stock_white_mesh.materials.clear()
        stock_white_mesh.materials.append(mat_stock_white)

        stock_dark_mesh = stock_uv_mesh.copy()
        stock_dark_mesh.materials.clear()
        stock_dark_mesh.materials.append(mat_stock_dark)

        def _spawn_stock(dark: bool, loc: tuple[float, float, float]) -> Any:
            obj = bpy.data.objects.new(
                f"Show_StockDelta_{'Dark' if dark else 'White'}",
                stock_dark_mesh if dark else stock_white_mesh,
            )
            obj.location = Vector(loc)
            obj.rotation_mode = "QUATERNION"
            obj.rotation_quaternion = Quaternion((1.0, 0.0, 0.0), math.radians(-90.0))
            coll.objects.link(obj)
            return obj

        # Flush spaceplane wingbox assembly:
        #   Left  (+X): oopsBigSWingSquare375 (FlatLE)  X in [2.975, 6.822], TE aligned at Y=-2.1867
        #   Mid   (+X): oopsBigSWingRect      (CurvedLE) X in [0.000, 3.072], Y in [-2.1867, +3.7602]
        #   Right (-X): Stock ShuttleDeltaWing           X in [-4.973, +0.097], Y in [-2.1867, +3.788]
        # Panel 1: Shuttle White 3D Side-by-Side
        c1 = [
            _spawn("oopsBigSWingSquare375", "FlatLE", False, (2.975 + 3.75, -0.3117, 0.0)),
            _spawn("oopsBigSWingRect", "CurvedLE", False, (2.975, 0.0, 0.0)),
            _spawn_stock(False, (0.0, 0.0, 0.0)),
        ]
        _aim_camera(cam_obj, (-0.6, 12.6, 8.2), (0.85, 0.65, -0.05), lens=38.0)
        p_c1 = panel_dir / "comp_1_white_3d.png"
        bpy.context.scene.render.filepath = str(p_c1)
        bpy.ops.render.render(write_still=True)
        _clear(c1)

        # Panel 2: Dark Thermal 3D Side-by-Side
        c2 = [
            _spawn("oopsBigSWingSquare375", "FlatLE", True, (2.975 + 3.75, -0.3117, 0.0)),
            _spawn("oopsBigSWingRect", "CurvedLE", True, (2.975, 0.0, 0.0)),
            _spawn_stock(True, (0.0, 0.0, 0.0)),
        ]
        _aim_camera(cam_obj, (-0.6, 12.6, 8.2), (0.85, 0.65, -0.05), lens=38.0)
        p_c2 = panel_dir / "comp_2_dark_3d.png"
        bpy.context.scene.render.filepath = str(p_c2)
        bpy.ops.render.render(write_still=True)
        _clear(c2)

        # Panel 3 & 4: Direct Unlit 1:1 sRGB Albedo Swatch Comparisons
        sw_arr = _load_image_raw_rgba(STOCK_WHITE_TEX, flip_v=True)
        sd_arr = _load_image_raw_rgba(STOCK_DARK_TEX, flip_v=False)
        ow_arr = _load_image_raw_rgba(PARTS_OUT_DIR / f"{DIFF_WHITE_STEM}.png", flip_v=False)
        od_arr = _load_image_raw_rgba(PARTS_OUT_DIR / f"{DIFF_DARK_STEM}.png", flip_v=False)

        p_c3 = panel_dir / "comp_3_white_swatches.png"
        _build_unlit_swatch_panel(sw_arr, ow_arr, is_dark=False, out_path=p_c3)

        p_c4 = panel_dir / "comp_4_dark_swatches.png"
        _build_unlit_swatch_panel(sd_arr, od_arr, is_dark=True, out_path=p_c4)

        _composite_2x2_sheet(
            [p_c1, p_c2, p_c3, p_c4],
            [
                "SHUTTLE WHITE 3D - OOPS FlatLE (L) + CurvedLE (C) MATED FLUSH TO STOCK DELTA (R)",
                "DARK THERMAL 3D - OOPS FlatLE (L) + CurvedLE (C) MATED FLUSH TO STOCK DELTA (R)",
                "UNLIT 1x1 ALBEDO SWATCHES - SHUTTLE WHITE DECK & BLACK COLLAR / RCC",
                "UNLIT 1x1 ALBEDO SWATCHES - DARK THERMAL HRSI TILES & BLACK COLLAR / RCC",
            ],
            "OOPS BIG-S WING CONNECTORS vs STOCK BIG-S DELTA WING - COLOR & MATERIAL CALIBRATION",
            "Matched KSP Deferred Specular (_SpecColor=0.50, _Shininess=0.40) | Matte White Deck (A=3) | Deep Black Collar/TE & HRSI Dark Tiles",
            COMPARISON_SHOWCASE_PATH,
        )
        print(f"[Showcase] Rendered {COMPARISON_SHOWCASE_PATH} in {time.monotonic() - t0:.1f}s")

    # -------------------------------------------------------------------------
    # SHEET A: Edge Style Variants Showcase (`bigs_wings_edge_variants.png`)
    # -------------------------------------------------------------------------
    if render_mode in ("variants", "all"):
        # Panel V1: Shuttle White — Curved LE | Flat LE | Flat Slab side-by-side (Type B 3x6m)
        v1 = [
            _spawn("oopsBigSWingRect", "CurvedLE", False, (5.2, 0.0, 0.0)),
            _spawn("oopsBigSWingRect", "FlatLE", False, (1.45, 0.0, 0.0)),
            _spawn("oopsBigSWingRect", "FlatSlab", False, (-2.3, 0.0, 0.0)),
        ]
        _aim_camera(cam_obj, (-2.6, 12.2, 6.2), (-0.1, 0.8, 0.0), lens=42.0)
        p_v1 = panel_dir / "var_1_white_trio.png"
        bpy.context.scene.render.filepath = str(p_v1)
        bpy.ops.render.render(write_still=True)
        _clear(v1)

        # Panel V2: Dark Thermal — Curved LE | Flat LE | Flat Slab side-by-side (Type B 3x6m)
        v2 = [
            _spawn("oopsBigSWingRect", "CurvedLE", True, (5.2, 0.0, 0.0)),
            _spawn("oopsBigSWingRect", "FlatLE", True, (1.45, 0.0, 0.0)),
            _spawn("oopsBigSWingRect", "FlatSlab", True, (-2.3, 0.0, 0.0)),
        ]
        _aim_camera(cam_obj, (-2.6, 12.2, 6.2), (-0.1, 0.8, 0.0), lens=42.0)
        p_v2 = panel_dir / "var_2_dark_trio.png"
        bpy.context.scene.render.filepath = str(p_v2)
        bpy.ops.render.render(write_still=True)
        _clear(v2)

        # Panel V3: Flush Fore-to-Aft & Spanwise Tiling (Type C 3.75m FlatSlab + FlatLE + Type D FlatSlab)
        # White tiled wingbox on left-camera (+X), Dark tiled wingbox on right-camera (-X)!
        # Note: Type C chord = 3.75 m (Y in [-1.875, +1.875]), span = 3.75 m (X in [-3.75, +0.097]).
        v3 = [
            # Shuttle White fore-to-aft tiled pair: FlatSlab forward (Y=+1.875) mated flush onto FlatLE aft (Y=-1.875)
            # Wait: put CurvedLE/FlatSlab forward (Y=+1.875..+5.625) and FlatLE aft (Y=-1.875..+1.875) -> meets at Y=+1.875!
            _spawn("oopsBigSWingSquare375", "FlatSlab", False, (5.8, +1.875, 0.0)),
            _spawn("oopsBigSWingSquare375", "FlatLE", False, (5.8, -1.875, 0.0)),
            # Plus spanwise mated Type D FlatSlab alongside!
            _spawn("oopsBigSWingRect188", "FlatSlab", False, (5.8 - 3.75, +1.875, 0.0)),
            # Dark Thermal fore-to-aft tiled pair: FlatSlab forward + FlatLE aft
            _spawn("oopsBigSWingSquare375", "FlatSlab", True, (-0.8, +1.875, 0.0)),
            _spawn("oopsBigSWingSquare375", "FlatLE", True, (-0.8, -1.875, 0.0)),
            _spawn("oopsBigSWingRect188", "FlatSlab", True, (-0.8 - 3.75, +1.875, 0.0)),
        ]
        _aim_camera(cam_obj, (-3.6, 13.8, 8.8), (0.0, 0.4, 0.0), lens=38.0)
        p_v3 = panel_dir / "var_3_tiled_deck.png"
        bpy.context.scene.render.filepath = str(p_v3)
        bpy.ops.render.render(write_still=True)
        _clear(v3)

        # Panel V4: Macro Close-Up of Squared Vertical Front/Rear Edges, 18 mm Chamfers & Clean TPS Skin
        v4 = [
            _spawn("oopsBigSWingSquare375", "FlatLE", False, (3.85, 0.0, 0.0)),
            _spawn("oopsBigSWingSquare375", "FlatSlab", True, (-0.15, 0.0, 0.0)),
        ]
        _aim_camera(cam_obj, (-2.5, 4.9, 1.55), (-0.1, 1.65, -0.02), lens=54.0)
        p_v4 = panel_dir / "var_4_macro_flat.png"
        bpy.context.scene.render.filepath = str(p_v4)
        bpy.ops.render.render(write_still=True)
        _clear(v4)

        _composite_2x2_sheet(
            [p_v1, p_v2, p_v3, p_v4],
            [
                "SHUTTLE WHITE - CURVED LE (L) | FLAT LE (C) | FLAT SLAB (R)",
                "DARK THERMAL - CURVED LE (L) | FLAT LE (C) | FLAT SLAB (R)",
                "FLUSH FORE-TO-AFT + SPANWISE TILING (FLAT SLAB + FLAT LE)",
                "MACRO - SQUARED 0.648m SPLICE FACES, 18mm CHAMFERS & ZERO RCC BLEED",
            ],
            "OOPS AEROSPACE - BIG-S WING CONNECTORS EDGE STYLE VARIANTS (B9PartSwitch edgeSwitch)",
            "Orthogonal Edge Style (Curved LE / Flat LE / Flat Slab) x Finish (Shuttle White / Dark Thermal) | Matched Per-Variant Convex Colliders",
            VARIANTS_SHOWCASE_PATH,
        )
        print(f"[Showcase] Rendered {VARIANTS_SHOWCASE_PATH} in {time.monotonic() - t0:.1f}s")

    # -------------------------------------------------------------------------
    # SHEET B: Family Overview Showcase (`bigs_wings_pbr_showcase.png`)
    # -------------------------------------------------------------------------
    if render_mode in ("showcase", "all"):
        stock_delta_mesh = _load_stock_delta_wing_mesh()
        p1 = [
            _spawn("oopsBigSWingSquare", "CurvedLE", False, (7.6, -1.6, 0.0)),
            _spawn("oopsBigSWingRect", "CurvedLE", False, (0.4, -1.6, 0.0)),
            _spawn("oopsBigSWingSquare375", "CurvedLE", False, (5.2, 4.9, 0.0)),
            _spawn("oopsBigSWingRect188", "CurvedLE", False, (-0.1, 4.9, 0.0)),
        ]
        if stock_delta_mesh is not None:
            stock_delta_mesh.materials.clear()
            stock_delta_mesh.materials.append(mat_ghost)
            ref_obj = bpy.data.objects.new("StockBigS_Ref", stock_delta_mesh)
            ref_obj.location = Vector((0.4 - 2.975, -1.6, 0.0))
            coll.objects.link(ref_obj)
            p1.append(ref_obj)
        _aim_camera(cam_obj, (-3.2, 16.5, 11.8), (0.5, 1.3, -0.1), lens=38.0)
        f1 = panel_dir / "panel_1_white.png"
        bpy.context.scene.render.filepath = str(f1)
        bpy.ops.render.render(write_still=True)
        _clear(p1)

        p2 = [
            _spawn("oopsBigSWingSquare", "CurvedLE", True, (6.8, -1.6, 0.0)),
            _spawn("oopsBigSWingRect", "CurvedLE", True, (-0.5, -1.6, 0.0)),
            _spawn("oopsBigSWingSquare375", "CurvedLE", True, (5.2, 4.6, 0.0)),
            _spawn("oopsBigSWingRect188", "CurvedLE", True, (0.2, 4.6, 0.0)),
        ]
        _aim_camera(cam_obj, (-2.6, 14.8, 10.4), (1.4, 1.3, -0.1), lens=40.0)
        f2 = panel_dir / "panel_2_dark.png"
        bpy.context.scene.render.filepath = str(f2)
        bpy.ops.render.render(write_still=True)
        _clear(p2)

        floor_obj.hide_render = True
        p3 = [
            _spawn("oopsBigSWingRect", "CurvedLE", False, (3.4, 0.9, 1.15), extra_rot_deg=(166.0, 0.0, -8.0)),
            _spawn("oopsBigSWingSquare375", "CurvedLE", True, (-0.6, -1.0, -0.25), extra_rot_deg=(162.0, 0.0, 10.0)),
        ]
        _aim_camera(cam_obj, (-8.4, -6.2, 3.9), (-0.4, 0.0, 0.35), lens=44.0)
        f3 = panel_dir / "panel_3_underside_rib.png"
        bpy.context.scene.render.filepath = str(f3)
        bpy.ops.render.render(write_still=True)
        _clear(p3)
        floor_obj.hide_render = False

        p4 = [
            _spawn("oopsBigSWingRect", "CurvedLE", False, (3.05, 0.0, 0.0)),
            _spawn("oopsBigSWingSquare375", "CurvedLE", True, (-0.15, 1.88, 0.0)),
        ]
        _aim_camera(cam_obj, (-2.6, 6.2, 2.35), (0.0, 2.25, 0.02), lens=55.0)
        f4 = panel_dir / "panel_4_macro.png"
        bpy.context.scene.render.filepath = str(f4)
        bpy.ops.render.render(write_still=True)
        _clear(p4)

        _composite_2x2_sheet(
            [f1, f2, f3, f4],
            [
                "SHUTTLE WHITE (DEFAULT) + FLUSH STOCK BIG-S DELTA MATE",
                "DARK THERMAL (HRSI STAGGERED SHUTTLE TILES)",
                "UNDERSIDE 2x-SYMMETRY SKIN & CHAMFERED END-RIB SPLICE",
                "MACRO - RCC LEADING EDGE, AFRSI SEAMS & HRSI TILE GROOVES",
            ],
            "OOPS AEROSPACE - BIG-S WING CONNECTOR FAMILY (TYPE A 6m / B 3x6m / C 3.75m / D 1.88x3.75m)",
            "Cycles PBR WYSIWYG (2048x2048 _DIFF+Alpha / _NRM) | Exact 0.648m Stock Big-S Profile | B9PartSwitch Edge Style x Finish",
            SHOWCASE_PATH,
        )
        print(f"[Showcase] Rendered {SHOWCASE_PATH} in {time.monotonic() - t0:.1f}s")


# ---------------------------------------------------------------------------
# Entrypoint
# ---------------------------------------------------------------------------


def _parse_args(argv: list[str]) -> argparse.Namespace:
    cli = argv[argv.index("--") + 1 :] if "--" in argv else []
    parser = argparse.ArgumentParser(description="Build, bake, export, and render OOPS Big-S Wing Connectors.")
    parser.add_argument("--threads", type=int, default=8, help="Cycles CPU thread count.")
    parser.add_argument(
        "--render-mode",
        choices=("variants", "showcase", "comparison", "delta_verify", "v2_verify", "v3_verify", "all", "none"),
        default="v3_verify",
        help="Which Cycles PBR showcase sheet(s) to render.",
    )
    parser.add_argument(
        "--skip-bake",
        action="store_true",
        help="Reuse existing colocated 2048x2048 textures in GameData/OOPS_Parts/Parts/bigs_wings/.",
    )
    return parser.parse_args(cli)


def main() -> int:
    args = _parse_args(sys.argv)
    t_start = time.monotonic()

    bpy.ops.wm.read_factory_settings(use_empty=True)

    textures_exist = (
        all(
            (PARTS_OUT_DIR / f"{stem}.png").exists()
            for stem in (DIFF_WHITE_STEM, DIFF_STOCK_WHITE_STEM, DIFF_DARK_STEM, NRM_STEM, NRM_STOCK_STEM)
        )
        and STOCK_WHITE_TILED_TEX.exists()
    )
    if not (args.skip_bake and textures_exist):
        master_spec = WING_SPECS_BY_ID["oopsBigSWingSquare"]
        ao_3d, nrm_3d = _bake_3d_ao_and_normal(master_spec, threads=args.threads)
        synthesize_and_save_textures(ao_3d, nrm_3d)
    else:
        print(f"[Bake] Reusing existing colocated 2048x2048 textures in {PARTS_OUT_DIR}")

    exported_meshes = export_all_parts()

    if args.render_mode != "none":
        render_showcases(exported_meshes, threads=args.threads, render_mode=args.render_mode)

    print(f"[Done] Complete Big-S Wing Connector pipeline finished in {time.monotonic() - t_start:.1f}s")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
