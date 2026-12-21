#!/usr/bin/env python3
"""Headless Blender 4.2 LTS builder, stock-texture rectifier, `.mu` exporter, and Cycles comparison renderer
for the two OOPS Aerospace Straight (constant-chord) Big-S Elevons.

Outputs (colocated in KSP GameData/OOPS_Parts/Parts/bigs_elevons/):
  - oopsBigSElevonLarge.mu / .cfg   (Big-S Straight Elevon 2: 2.925 m span x 2.138 m chord x 0.380 m thick)
  - oopsBigSElevonSmall.mu / .cfg   (Big-S Straight Elevon 1: 1.950 m span x 1.425 m chord x 0.254 m thick)
  - bigs_elevons_white_DIFF.png     (1024x1024 sRGB + Deferred Smoothness Alpha, rectified from stock ShuttleWings.dds)
  - bigs_elevons_dark_DIFF.png      (1024x1024 sRGB + Deferred Smoothness Alpha, rectified from ShuttleWings_Dark.png)

Showcase & debug artifacts:
  - mods/OOPS_Parts/renders/bigs_elevons_stock_comparison.png
  - mods/OOPS_Parts/elevons/out/bigs_elevons_export.blend

Usage:
  /home/schau/.local/bin/blender --background --python-exit-code 1 \
      --python mods/OOPS_Parts/elevons/build_and_export.py -- --threads 6
"""

from __future__ import annotations

import argparse
import math
from pathlib import Path
import struct
import subprocess
import sys
import time
from typing import Any, Sequence
import zlib

_ROOT = Path(__file__).resolve().parents[3]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from mods.OOPS_Parts.elevons.geometry import (  # noqa: E402
    BODY_U_HINGE,
    BODY_U_NOSE,
    BODY_U_TE_BACK,
    BODY_U_TE_BREAK,
    BODY_U_TE_EDGE,
    DIFF_DARK_STEM,
    DIFF_WHITE_STEM,
    ELEVON_ROT_QUAT_BLENDER_WXYZ,
    ELEVON_SPECS,
    ELEVON_SPECS_BY_ID,
    ElevonPartSpec,
    IDX_HINGE_CREST,
    IDX_NOSE,
    IDX_TE_BREAK,
    IDX_TE_EDGE,
    TEX_SIZE,
    UV_ATLAS_REGIONS,
    body_profile_u_coords,
    collider_profile_upper,
    full_closed_loop,
    part_unity_to_elevon_local_blender,
    render_part_cfg,
    validate_cfg_text,
)

import addon_utils  # type: ignore[import-not-found]
import bmesh  # type: ignore[import-not-found]
import bpy  # type: ignore[import-not-found]
from mathutils import Euler, Quaternion, Vector  # type: ignore[import-not-found]
import numpy as np

KSP_GAMEDATA = Path(
    "/mnt/c/Program Files (x86)/Steam/steamapps/common/Kerbal Space Program/GameData"
)
PARTS_OUT_DIR = KSP_GAMEDATA / "OOPS_Parts" / "Parts" / "bigs_elevons"
STOCK_DIR = KSP_GAMEDATA / "Squad" / "Parts" / "Aero" / "shuttleWings"
STOCK_ELEVON1_MU = STOCK_DIR / "ShuttleElevonA.mu"
STOCK_ELEVON2_MU = STOCK_DIR / "ShuttleElevonB.mu"
STOCK_WHITE_DDS = STOCK_DIR / "ShuttleWings.dds"
STOCK_DARK_PNG = KSP_GAMEDATA / "OOPS_Patches" / "Textures" / "ShuttleWings_Dark.png"

RENDERS_DIR = _ROOT / "mods" / "OOPS_Parts" / "renders"
DEBUG_OUT_DIR = _ROOT / "mods" / "OOPS_Parts" / "elevons" / "out"
COMPARISON_PATH = RENDERS_DIR / "bigs_elevons_stock_comparison.png"


# ---------------------------------------------------------------------------
# Exact Stock Texture Extraction & Rectification (RGB + Smoothness Alpha)
# ---------------------------------------------------------------------------


def _load_rgba_array(path: Path, *, flip_v: bool = False) -> np.ndarray:
    """Load an image via Blender into an `(H, W, 4)` float32 array in [0, 1], row 0 = V=0."""
    img = bpy.data.images.load(str(path), check_existing=False)
    w, h = img.size
    arr = np.array(img.pixels[:], dtype=np.float32).reshape((h, w, 4))
    bpy.data.images.remove(img)
    if flip_v:
        arr = arr[::-1, :, :].copy()
    return arr


def _save_rgba_png(arr: np.ndarray, path: Path) -> None:
    """Write an `(H, W, 4)` float32 RGBA array as a bit-exact unpremultiplied 8-bit PNG (row 0 = V=0).

    Uses stdlib `struct` + `zlib` directly to bypass Blender's `imbuf` PNG writer, which zeroes out RGB
    channels whenever Alpha == 0 (a known trap on stock `ShuttleWings.dds` matte white TPS pixels!).
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    # Flip row order: input row 0 is V=0 (bottom), PNG row 0 is top of image (V=1).
    u8 = np.rint(np.clip(arr[::-1, :, :], 0.0, 1.0) * 255.0).astype(np.uint8)
    h, w, c = u8.shape
    assert c == 4
    # Prepend filter byte 0 (None) to each scanline
    raw = np.concatenate([np.zeros((h, 1), dtype=np.uint8), u8.reshape(h, w * 4)], axis=1).tobytes()

    def _chunk(tag: bytes, data: bytes) -> bytes:
        crc = zlib.crc32(tag + data) & 0xFFFFFFFF
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", crc)

    ihdr = struct.pack(">IIBBBBB", w, h, 8, 6, 0, 0, 0)  # 8-bit RGBA
    idat = zlib.compress(raw, level=6)
    png_bytes = b"\x89PNG\r\n\x1a\n" + _chunk(b"IHDR", ihdr) + _chunk(b"IDAT", idat) + _chunk(b"IEND", b"")
    path.write_bytes(png_bytes)


def _sample_bilinear(src: np.ndarray, u: np.ndarray, v: np.ndarray) -> np.ndarray:
    """Vectorized bilinear interpolation of `(H, W, 4)` image at UV coords `u, v` in [0, 1]."""
    h, w, _ = src.shape
    x = np.clip(u, 0.0, 1.0) * (w - 1)
    y = np.clip(v, 0.0, 1.0) * (h - 1)
    x0 = np.floor(x).astype(np.int32)
    y0 = np.floor(y).astype(np.int32)
    x1 = np.minimum(x0 + 1, w - 1)
    y1 = np.minimum(y0 + 1, h - 1)
    fx = (x - x0)[..., None]
    fy = (y - y0)[..., None]

    c00 = src[y0, x0]
    c10 = src[y0, x1]
    c01 = src[y1, x0]
    c11 = src[y1, x1]
    return (c00 * (1.0 - fx) + c10 * fx) * (1.0 - fy) + (c01 * (1.0 - fx) + c11 * fx) * fy


def _rectify_stock_body_and_cap(
    src: np.ndarray,
    size: int = TEX_SIZE,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Rectify the stock tapered Big-S Elevon trapezoid & slanted teardrop end-cap into our straight atlas.

    Returns `(atlas_rgba, c_body_grid, s_body_grid)` where `c_body_grid` and `s_body_grid` are the
    normalized chord/span grids on the body partition `[0..body_split_x]` for optional HRSI de-shearing.
    """
    bu0, bv0, bu1, bv1 = UV_ATLAS_REGIONS["body"]
    eu0, ev0, eu1, ev1 = UV_ATLAS_REGIONS["end_cap"]
    split_u = 0.5 * (bu1 + eu0)  # 0.740: clean midpoint divider between body & end_cap bleed zones
    split_x = int(round(split_u * size))

    atlas = np.zeros((size, size, 4), dtype=np.float32)

    # Pixel-center UV coordinates
    u_1d = (np.arange(size, dtype=np.float32) + 0.5) / size
    v_1d = (np.arange(size, dtype=np.float32) + 0.5) / size

    # --- 1. Rectified Body Region (x in [0, split_x)) with full edge-clamped bleed padding ---
    ub = u_1d[:split_x][None, :]
    vb = v_1d[:, None]
    c = np.clip((ub - bu0) / (bu1 - bu0), 0.0, 1.0)
    s = np.clip((vb - bv0) / (bv1 - bv0), 0.0, 1.0)

    # Exact stock ShuttleElevonB UV trapezoid landmarks (forensically extracted from ShuttleElevonB.mu).
    # Slight 0.0012 inward nudge on `u_te_brk` keeps the crisp dark border line cleanly on the TE trim side.
    v_src = 0.1958 + s * (0.5318 - 0.1958)
    u_nose = 0.7176 + s * (0.7106 - 0.7176)
    u_hinge = np.full_like(s, 0.7323)
    u_te_brk = (0.8571 + s * (0.9168 - 0.8571)) - 0.0012
    u_te_edg = 0.8872 + s * (0.9593 - 0.8872)
    u_te_bck = 0.8942 + s * (0.9698 - 0.8942)

    # Piecewise-linear chordwise mapping from straightened `c` -> stock trapezoid `u_src`
    u_src = np.empty_like(c * s)
    m0 = c <= BODY_U_HINGE
    m1 = (~m0) & (c <= BODY_U_TE_BREAK)
    m2 = (~m0) & (~m1) & (c <= BODY_U_TE_EDGE)
    m3 = ~(m0 | m1 | m2)

    t0 = np.clip((c - BODY_U_NOSE) / (BODY_U_HINGE - BODY_U_NOSE), 0.0, 1.0)
    t1 = np.clip((c - BODY_U_HINGE) / (BODY_U_TE_BREAK - BODY_U_HINGE), 0.0, 1.0)
    t2 = np.clip((c - BODY_U_TE_BREAK) / (BODY_U_TE_EDGE - BODY_U_TE_BREAK), 0.0, 1.0)
    t3 = np.clip((c - BODY_U_TE_EDGE) / (BODY_U_TE_BACK - BODY_U_TE_EDGE), 0.0, 1.0)

    u_src = np.where(
        m0,
        u_nose + t0 * (u_hinge - u_nose),
        np.where(
            m1,
            u_hinge + t1 * (u_te_brk - u_hinge),
            np.where(
                m2,
                u_te_brk + t2 * (u_te_edg - u_te_brk),
                u_te_edg + t3 * (u_te_bck - u_te_edg),
            ),
        ),
    )

    atlas[:, :split_x, :] = _sample_bilinear(src, u_src, v_src)

    # --- 2. Straightened Teardrop End-Cap Region (x in [split_x, size)) ---
    ue = u_1d[split_x:][None, :]
    ve = v_1d[:, None]
    # Normalized end-cap coords:
    #   nz in [-1, +1] across thickness (u in [eu0, eu1])
    #   ny in [0, 1] from trailing edge (v=ev0, y_te=-1.951) to leading nose (v=ev1, y_le=+0.186)
    nz = np.clip(2.0 * (ue - eu0) / (eu1 - eu0) - 1.0, -1.0, 1.0)
    ny = np.clip((ve - ev0) / (ev1 - ev0), 0.0, 1.0)

    # Stock ShuttleElevonB end-cap teardrop in UV space (forensically extracted from ShuttleElevonB.mu):
    #   Hinge center (y=0, z=0) -> (0.5937, 0.2172)
    #   Nose tip (y=+0.186, z=0) -> (0.5879, 0.1991)
    #   TE tip   (y=-1.951, z=0) -> (0.6646, 0.4372)
    #   +Z crest (y=0, z=+0.190) -> (0.6151, 0.2103)  => axis_z = (+0.0214, -0.0069)
    #   -Z crest (y=0, z=-0.190) -> (0.5724, 0.2241)
    # Notice hinge is at fraction f_hinge = (0 - (-1.95129)) / 2.13764 = 0.91282 of ny!
    f_hinge = 1.95129 / 2.13764
    # Distance along teardrop axis from hinge center:
    #   ny = 0 (TE)    -> p = (0.6646, 0.4372)
    #   ny = f_hinge   -> p = (0.5937, 0.2172)
    #   ny = 1 (Nose)  -> p = (0.5879, 0.1991)
    # Linear along axis from hinge:
    d_axis = (ny - f_hinge) / f_hinge  # -1 at TE, 0 at hinge, +0.0955 at nose
    u_axis = 0.5937 - d_axis * (0.6646 - 0.5937)
    v_axis = 0.2172 - d_axis * (0.4372 - 0.2172)

    # Shrink perpendicular half-width slightly inward (0.86) so we stay strictly inside stock dark end-cap
    # artwork even along chamfered corners (zero accidental sampling of adjacent white wing pixels!).
    half_z_scale = 0.86 * np.where(
        ny <= f_hinge,
        0.16 + 0.84 * (ny / f_hinge),
        np.sqrt(np.maximum(0.0, 1.0 - np.square(np.clip((ny - f_hinge) / (1.0 - f_hinge), 0.0, 1.0)))),
    )
    u_cap = u_axis + (nz * half_z_scale) * (+0.0214)
    v_cap = v_axis + (nz * half_z_scale) * (-0.0069)
    atlas[:, split_x:, :] = _sample_bilinear(src, u_cap, v_cap)

    return atlas, c, s


def extract_and_save_textures() -> tuple[Path, Path]:
    """Extract and rectify Shuttle White & Dark Thermal straight elevon textures directly from stock assets."""
    t0 = time.monotonic()
    PARTS_OUT_DIR.mkdir(parents=True, exist_ok=True)
    DEBUG_OUT_DIR.mkdir(parents=True, exist_ok=True)

    # KSP .dds files are pre-flipped vertically relative to .png; flip_v=True aligns DDS with PNG UV space.
    white_src = _load_rgba_array(STOCK_WHITE_DDS, flip_v=True)
    dark_src = _load_rgba_array(STOCK_DARK_PNG, flip_v=False)

    # 1. Shuttle White straight atlas (100% genuine stock ShuttleWings.dds pixels, rectified)
    white_atlas, c_body, s_body = _rectify_stock_body_and_cap(white_src, TEX_SIZE)
    # Keep a tiny non-zero alpha floor (0.03 ~= 8/255) so no downstream viewer/loader ever treats alpha==0 as transparent
    white_atlas[:, :, 3] = np.maximum(white_atlas[:, :, 3], 0.03)

    # 2. Dark Thermal straight atlas (100% genuine ShuttleWings_Dark.png pixels, with un-sheared HRSI bricks!)
    dark_atlas, _, _ = _rectify_stock_body_and_cap(dark_src, TEX_SIZE)
    dark_atlas[:, :, 3] = np.maximum(dark_atlas[:, :, 3], 0.03)

    # Replace ONLY the interior HRSI brick panel on `dark_atlas` with crisp, axis-aligned HRSI tiles
    # sampled directly from ShuttleWings_Dark.png's clean wing HRSI field — TRANSPOSED so the long edge
    # of every brick runs spanwise (along V), matching stock wingShuttleElevon1/2 Dark Thermal 1:1!
    split_x = c_body.shape[1]
    w_body = white_atlas[:, :split_x, :]
    w_lum = 0.299 * w_body[:, :, 0] + 0.587 * w_body[:, :, 1] + 0.114 * w_body[:, :, 2]

    # Identify the white quilted TPS interior inside the main skin (c between hinge collar & TE break).
    in_skin_band = (c_body >= 0.305) & (c_body <= 0.774) & (s_body >= 0.008) & (s_body <= 0.992)
    mask_raw = np.clip((w_lum - 0.32) / 0.14, 0.0, 1.0) * in_skin_band.astype(np.float32)

    # Smooth 2-pass feather on mask to blend seamlessly into the dark recessed perimeter frame
    mask = mask_raw.copy()
    for _ in range(2):
        p = np.pad(mask, 1, mode="edge")
        mask = (
            p[:-2, :-2] + 2.0 * p[:-2, 1:-1] + p[:-2, 2:]
            + 2.0 * p[1:-1, :-2] + 4.0 * p[1:-1, 1:-1] + 2.0 * p[1:-1, 2:]
            + p[2:, :-2] + 2.0 * p[2:, 1:-1] + p[2:, 2:]
        ) / 16.0
    mask = np.where(in_skin_band, mask, 0.0)

    # Transposed sample from ShuttleWings_Dark.png's flat wing HRSI field (top-left of PNG = U in [0.03..0.37], V in [0.76..0.93]):
    #   - Span (`s_body` in [0,1]) maps along U (brick length direction, ~7.5 bricks across 2.925 m span)
    #   - Chord (`c_panel` in [0,1]) maps along V (brick row direction, ~4.5 brick courses across panel chord)
    # Exact 1:1 match to the brick orientation and scale on stock wingShuttleElevon2 Dark Thermal!
    c_panel = np.clip((c_body - 0.338) / (0.770 - 0.338), 0.0, 1.0)
    u_hrsi = 0.032 + s_body * 0.315
    v_hrsi = 0.768 + c_panel * 0.148
    hrsi_clean = _sample_bilinear(dark_src, u_hrsi, v_hrsi)

    # Clean perimeter-only recessed-bevel darkening (zero ghost quilted-panel seams inside the brick field!)
    d_c = np.minimum(c_panel, 1.0 - c_panel)
    d_s = np.minimum(s_body, 1.0 - s_body)
    edge_ramp = np.clip(np.minimum(d_c / 0.045, d_s / 0.020), 0.0, 1.0)
    ao_border = (0.78 + 0.22 * edge_ramp)[..., None]
    hrsi_shaded = hrsi_clean.copy()
    hrsi_shaded[:, :, :3] = np.clip(hrsi_clean[:, :, :3] * ao_border, 0.0, 1.0)
    hrsi_shaded[:, :, 3] = np.maximum(hrsi_shaded[:, :, 3], 0.03)

    # Blend straight HRSI bricks into dark_atlas body
    m4 = mask[..., None]
    dark_atlas[:, :split_x, :] = dark_atlas[:, :split_x, :] * (1.0 - m4) + hrsi_shaded * m4

    white_path = PARTS_OUT_DIR / f"{DIFF_WHITE_STEM}.png"
    dark_path = PARTS_OUT_DIR / f"{DIFF_DARK_STEM}.png"
    _save_rgba_png(white_atlas, white_path)
    _save_rgba_png(dark_atlas, dark_path)

    # Save RGB-only previews (alpha=1) to debug out for fast visual inspection
    for stem, arr in ((DIFF_WHITE_STEM, white_atlas), (DIFF_DARK_STEM, dark_atlas)):
        prev = arr.copy()
        prev[:, :, 3] = 1.0
        _save_rgba_png(prev, DEBUG_OUT_DIR / f"{stem}_rgb_preview.png")

    print(
        f"[Textures] Rectified {white_path.name} & {dark_path.name} ({TEX_SIZE}x{TEX_SIZE} RGBA) "
        f"in {time.monotonic() - t0:.2f}s"
    )
    return white_path, dark_path


# ---------------------------------------------------------------------------
# Straight Big-S Elevon Mesh & Convex Collider Construction
# ---------------------------------------------------------------------------


def _ensure_collection(name: str) -> Any:
    coll = bpy.data.collections.get(name)
    if coll is None:
        coll = bpy.data.collections.new(name)
        bpy.context.scene.collection.children.link(coll)
    return coll


def _orient_convex_faces_outward(bm: Any, interior_pt: Vector) -> None:
    """Guarantee every face normal points strictly outward from `interior_pt` on a convex part.

    Required because split-normal zones (hinge / flat skins / end-caps) are open islands where
    `bmesh.ops.recalc_face_normals()` cannot reliably infer exterior orientation, causing single-sided
    backface-culled holes in KSP/Unity.
    """
    bm.normal_update()
    flipped = [f for f in bm.faces if f.normal.dot(f.calc_center_median() - interior_pt) < 0.0]
    if flipped:
        bmesh.ops.reverse_faces(bm, faces=flipped)
        bm.normal_update()
    still_bad = [f for f in bm.faces if f.normal.dot(f.calc_center_median() - interior_pt) <= 0.0]
    if still_bad:
        raise RuntimeError(f"Failed to orient {len(still_bad)} convex face(s) outward")


def _verify_exported_mu_winding(mu_path: Path) -> None:
    """Parse exported `.mu` via `tools/mu_parser.py` and assert 100% outward triangle winding in Unity space."""
    from tools.mu_parser import MAT4_IDENTITY, mat4_from_trs, mat4_mul, parse_mu_file

    mu = parse_mu_file(mu_path)
    total_tris = 0
    inward_tris = 0

    def _walk(node: Any, parent_m: Any, is_root: bool) -> None:
        nonlocal total_tris, inward_tris
        eff_pos = (0.0, 0.0, 0.0) if is_root else node.local_pos
        world_m = mat4_mul(parent_m, mat4_from_trs(eff_pos, node.local_rot, node.local_scale))
        if node.mesh and node.has_renderer:
            v = node.mesh.verts
            pts = []
            for i in range(0, len(v), 3):
                vx, vy, vz = v[i], v[i + 1], v[i + 2]
                wx = world_m[0][0] * vx + world_m[0][1] * vy + world_m[0][2] * vz + world_m[0][3]
                wy = world_m[1][0] * vx + world_m[1][1] * vy + world_m[1][2] * vz + world_m[1][3]
                wz = world_m[2][0] * vx + world_m[2][1] * vy + world_m[2][2] * vz + world_m[2][3]
                pts.append((wx, wy, wz))
            cx = sum(p[0] for p in pts) / len(pts)
            cy = sum(p[1] for p in pts) / len(pts)
            cz = sum(p[2] for p in pts) / len(pts)
            for sm in node.mesh.submeshes:
                for k in range(0, len(sm), 3):
                    p0, p1, p2 = pts[sm[k]], pts[sm[k + 1]], pts[sm[k + 2]]
                    e1 = (p1[0] - p0[0], p1[1] - p0[1], p1[2] - p0[2])
                    e2 = (p2[0] - p0[0], p2[1] - p0[1], p2[2] - p0[2])
                    nx = e1[1] * e2[2] - e1[2] * e2[1]
                    ny = e1[2] * e2[0] - e1[0] * e2[2]
                    nz = e1[0] * e2[1] - e1[1] * e2[0]
                    mx = (p0[0] + p1[0] + p2[0]) / 3.0 - cx
                    my = (p0[1] + p1[1] + p2[1]) / 3.0 - cy
                    mz = (p0[2] + p1[2] + p2[2]) / 3.0 - cz
                    total_tris += 1
                    if nx * mx + ny * my + nz * mz <= 0.0:
                        inward_tris += 1
        for ch in node.children:
            _walk(ch, world_m, False)

    _walk(mu.root, MAT4_IDENTITY, True)
    if total_tris == 0 or inward_tris > 0:
        raise RuntimeError(
            f"{mu_path.name}: Unity winding audit failed ({inward_tris}/{total_tris} triangles inward-facing)"
        )
    print(f"[Winding] {mu_path.name}: {total_tris}/{total_tris} triangles outward-facing (0 inward)")


def _body_uv(u_norm: float, v_norm: float) -> tuple[float, float]:
    u0, v0, u1, v1 = UV_ATLAS_REGIONS["body"]
    return (u0 + u_norm * (u1 - u0), v0 + v_norm * (v1 - v0))


def _end_cap_uv(y: float, z: float, spec: ElevonPartSpec) -> tuple[float, float]:
    u0, v0, u1, v1 = UV_ATLAS_REGIONS["end_cap"]
    nu = max(0.0, min(1.0, 0.5 + 0.5 * (z / spec.half_thickness_m)))
    nv = max(0.0, min(1.0, (y - spec.y_te) / spec.chord_m))
    return (u0 + nu * (u1 - u0), v0 + nv * (v1 - v0))


def build_elevon_mesh(spec: ElevonPartSpec, name: str) -> Any:
    """Build the straight Big-S Elevon mesh in `Elevon`-local Blender coordinates.

    Matches stock ShuttleElevonB's exact 13-point cross-section, smooth rounded leading hinge cylinder,
    flat upper/lower aerodynamic wedge, dark trailing-edge trim, blunt TE back face, 25 mm 45-deg beveled
    end caps, and aft trailing-edge corner clips — carried straight with zero taper.
    """
    bm = bmesh.new()
    uv_layer = bm.loops.layers.uv.new("UVMap")

    body_loop = full_closed_loop(spec.body_upper)  # 13 vertices: 0=nose, 1..6=upper(6=TE_up), 7..12=lower(7=TE_lo)
    cap_loop = full_closed_loop(spec.cap_upper)
    n_loop = len(body_loop)  # 13
    u_upper = body_profile_u_coords(spec.body_upper)
    # Mirror U coords for lower loop vertices (indices 7..12 mirror 6..1)
    u_loop = list(u_upper) + list(reversed(u_upper[1:]))

    def _ring_xyz(loop: Sequence[tuple[float, float]], sign: float, x_main: float, x_te: float) -> list[tuple[float, float, float]]:
        pts: list[tuple[float, float, float]] = []
        for idx, (y, z) in enumerate(loop):
            is_te = idx in (IDX_TE_EDGE, IDX_TE_EDGE + 1)
            ux = sign * (x_te if is_te else x_main)
            pts.append((ux, y, z))
        return pts

    x_body = spec.half_span_m - spec.bevel_dx
    x_te_body = spec.half_span_m - spec.te_clip_dx
    x_cap = spec.half_span_m
    x_te_cap = spec.half_span_m - spec.te_cap_clip_dx

    pts_cap_L = _ring_xyz(cap_loop, -1.0, x_cap, x_te_cap)
    pts_body_L = _ring_xyz(body_loop, -1.0, x_body, x_te_body)
    pts_body_R = _ring_xyz(body_loop, +1.0, x_body, x_te_body)
    pts_cap_R = _ring_xyz(cap_loop, +1.0, x_cap, x_te_cap)

    def _make_verts(pts: Sequence[tuple[float, float, float]]) -> list[Any]:
        return [bm.verts.new(part_unity_to_elevon_local_blender(*p)) for p in pts]

    # Separate vertex rings per shading/UV zone so smooth hinge cylinder vs flat skins & beveled caps
    # have 100% crisp, deterministic split normals with zero shading bleed across creases!

    # --- Zone 1: Leading Hinge Cylinder (indices 0..4 upper & 9..12..0 lower; smooth=True) ---
    # Ordered sequentially from lower crest (idx=9) -> lower arc (10,11,12) -> nose (0) -> upper arc (1,2,3) -> upper crest (4)
    hinge_indices = [9, 10, 11, 12, 0, 1, 2, 3, 4]
    vh_L = [bm.verts.new(part_unity_to_elevon_local_blender(*pts_body_L[i])) for i in hinge_indices]
    vh_R = [bm.verts.new(part_unity_to_elevon_local_blender(*pts_body_R[i])) for i in hinge_indices]
    for k in range(len(hinge_indices) - 1):
        i0, i1 = hinge_indices[k], hinge_indices[k + 1]
        f = bm.faces.new([vh_L[k], vh_R[k], vh_R[k + 1], vh_L[k + 1]])
        f.smooth = True
        uvs = [
            _body_uv(u_loop[i0], 0.0),
            _body_uv(u_loop[i0], 1.0),
            _body_uv(u_loop[i1], 1.0),
            _body_uv(u_loop[i1], 0.0),
        ]
        for loop, uv in zip(f.loops, uvs):
            loop[uv_layer].uv = uv

    # --- Zone 2: Main Aerodynamic Skins & TE Trim (flat planar quads, smooth=False) ---
    # Upper skin (4->5), Upper TE trim (5->6), Lower TE trim (7->8), Lower skin (8->9)
    for i0, i1 in ((4, 5), (5, 6), (7, 8), (8, 9)):
        v0L = bm.verts.new(part_unity_to_elevon_local_blender(*pts_body_L[i0]))
        v1L = bm.verts.new(part_unity_to_elevon_local_blender(*pts_body_L[i1]))
        v1R = bm.verts.new(part_unity_to_elevon_local_blender(*pts_body_R[i1]))
        v0R = bm.verts.new(part_unity_to_elevon_local_blender(*pts_body_R[i0]))
        f = bm.faces.new([v0L, v0R, v1R, v1L])
        f.smooth = False
        uvs = [
            _body_uv(u_loop[i0], 0.0),
            _body_uv(u_loop[i0], 1.0),
            _body_uv(u_loop[i1], 1.0),
            _body_uv(u_loop[i1], 0.0),
        ]
        for loop, uv in zip(f.loops, uvs):
            loop[uv_layer].uv = uv

    # --- Zone 3: Blunt Trailing Edge Rear Face (6 -> 7, maps U from BODY_U_TE_EDGE to BODY_U_TE_BACK) ---
    v6L = bm.verts.new(part_unity_to_elevon_local_blender(*pts_body_L[6]))
    v7L = bm.verts.new(part_unity_to_elevon_local_blender(*pts_body_L[7]))
    v7R = bm.verts.new(part_unity_to_elevon_local_blender(*pts_body_R[7]))
    v6R = bm.verts.new(part_unity_to_elevon_local_blender(*pts_body_R[6]))
    f_te = bm.faces.new([v6L, v6R, v7R, v7L])
    f_te.smooth = False
    for loop, uv in zip(
        f_te.loops,
        [
            _body_uv(BODY_U_TE_EDGE, 0.0),
            _body_uv(BODY_U_TE_EDGE, 1.0),
            _body_uv(BODY_U_TE_BACK, 1.0),
            _body_uv(BODY_U_TE_BACK, 0.0),
        ],
    ):
        loop[uv_layer].uv = uv

    # --- Zone 4 & 5: Left & Right 45-deg End-Cap Bevels + Flat End-Cap Faces ---
    for sign, p_body, p_cap in ((-1.0, pts_body_L, pts_cap_L), (+1.0, pts_body_R, pts_cap_R)):
        # 4a. 45-deg perimeter bevel strip (13 quads, mapped onto dark end_cap UV island like stock)
        vb = _make_verts(p_body)
        vc = _make_verts(p_cap)
        for k in range(n_loop):
            kn = (k + 1) % n_loop
            verts_q = [vb[k], vb[kn], vc[kn], vc[k]] if sign > 0 else [vb[kn], vb[k], vc[k], vc[kn]]
            pts_q = [p_body[k], p_body[kn], p_cap[kn], p_cap[k]] if sign > 0 else [p_body[kn], p_body[k], p_cap[k], p_cap[kn]]
            fb = bm.faces.new(verts_q)
            fb.smooth = False
            for loop, pt in zip(fb.loops, pts_q):
                loop[uv_layer].uv = _end_cap_uv(pt[1], pt[2], spec)

        # 4b. Flat end-cap closure (hinge fan around (X_cap, 0, 0) + clean aft quads, zero degenerate tris)
        vf = _make_verts(p_cap)
        center_pt = (sign * x_cap, 0.0, 0.0)
        v_ctr = bm.verts.new(part_unity_to_elevon_local_blender(*center_pt))

        # Hinge semicircle fan: indices 9 -> 10 -> 11 -> 12 -> 0 -> 1 -> 2 -> 3 -> 4
        for k in range(len(hinge_indices) - 1):
            i0, i1 = hinge_indices[k], hinge_indices[k + 1]
            tri_v = [v_ctr, vf[i0], vf[i1]] if sign > 0 else [v_ctr, vf[i1], vf[i0]]
            tri_p = [center_pt, p_cap[i0], p_cap[i1]] if sign > 0 else [center_pt, p_cap[i1], p_cap[i0]]
            fc = bm.faces.new(tri_v)
            fc.smooth = False
            for loop, pt in zip(fc.loops, tri_p):
                loop[uv_layer].uv = _end_cap_uv(pt[1], pt[2], spec)

        # Aft end-cap quads: (crest_up 4, te_break_up 5, te_break_lo 8, crest_lo 9) via center,
        # plus (te_break_up 5, te_up 6, te_lo 7, te_break_lo 8)
        for idxs in ((4, 5, 8, 9), (5, 6, 7, 8)):
            seq = list(idxs) if sign > 0 else list(reversed(idxs))
            # Split (4,5,8,9) cleanly through v_ctr at (0,0) so it shares the hinge fan edge!
            if idxs == (4, 5, 8, 9):
                for tri_i in ((4, 5, -1), (-1, 5, 8), (-1, 8, 9)):
                    tseq = list(tri_i) if sign > 0 else list(reversed(tri_i))
                    tv = [v_ctr if ii == -1 else vf[ii] for ii in tseq]
                    tp = [center_pt if ii == -1 else p_cap[ii] for ii in tseq]
                    fc = bm.faces.new(tv)
                    fc.smooth = False
                    for loop, pt in zip(fc.loops, tp):
                        loop[uv_layer].uv = _end_cap_uv(pt[1], pt[2], spec)
            else:
                fc = bm.faces.new([vf[ii] for ii in seq])
                fc.smooth = False
                for loop, ii in zip(fc.loops, seq):
                    loop[uv_layer].uv = _end_cap_uv(p_cap[ii][1], p_cap[ii][2], spec)

    # Orient every split-normal island strictly outward from the interior centroid (0, -0.5*scale, 0)
    interior_pt = Vector(part_unity_to_elevon_local_blender(0.0, -0.5 * spec.profile_scale, 0.0))
    _orient_convex_faces_outward(bm, interior_pt)

    # Validate zero degenerate faces
    for f in bm.faces:
        if f.calc_area() < 1e-8:
            raise RuntimeError(f"{spec.part_id}: degenerate face detected (area={f.calc_area():.2e})")

    mesh = bpy.data.meshes.new(name)
    bm.to_mesh(mesh)
    bm.free()
    mesh.update()
    return mesh


def build_collider_mesh(spec: ElevonPartSpec, name: str) -> Any:
    """Build the low-poly convex `ElevonCOL` MeshCollider in `Elevon`-local Blender coordinates.

    Matches stock `ElevonCOL` exactly: covers `Y in [y_te, 0.0]` (omitting the leading hinge cylinder
    that tucks inside the parent wing trailing edge) so +/-25 deg deflection has zero physics clipping.
    """
    bm = bmesh.new()
    up = collider_profile_upper(spec)
    # 6-vertex closed convex loop: crest+, te_break+, te_edge+, te_edge-, te_break-, crest-
    loop = list(up) + [(y, -z) for y, z in reversed(up)]
    x_body = spec.half_span_m - spec.bevel_dx
    x_te = spec.half_span_m - spec.te_clip_dx

    def _col_ring(sign: float) -> list[Any]:
        verts = []
        for idx, (y, z) in enumerate(loop):
            is_te = idx in (2, 3)
            ux = sign * (x_te if is_te else x_body)
            verts.append(bm.verts.new(part_unity_to_elevon_local_blender(ux, y, z)))
        return verts

    rL = _col_ring(-1.0)
    rR = _col_ring(+1.0)
    n = len(loop)
    for k in range(n):
        kn = (k + 1) % n
        bm.faces.new([rL[k], rR[k], rR[kn], rL[kn]])
    bm.faces.new(list(reversed(rL)))
    bm.faces.new(list(rR))
    interior_pt = Vector(part_unity_to_elevon_local_blender(0.0, -0.6 * spec.profile_scale, 0.0))
    _orient_convex_faces_outward(bm, interior_pt)

    mesh = bpy.data.meshes.new(name)
    bm.to_mesh(mesh)
    bm.free()
    mesh.update()
    return mesh


# ---------------------------------------------------------------------------
# KSP Material & `.mu` + `.cfg` Exporter (Exact Stock KSP/Specular Match)
# ---------------------------------------------------------------------------


def _create_ksp_elevon_material() -> Any:
    """Create the exact KSP/Specular material matching stock ShuttleElevonA.mu & ShuttleElevonB.mu."""
    mat = bpy.data.materials.new(name="OOPS_BigSElevon_Mat")
    mat.use_nodes = False
    mp = mat.mumatprop
    mp.name = "OOPS_BigSElevon_Mat"
    mp.shaderName = "KSP/Specular"

    c_spec = mp.color.properties.add()
    c_spec.name = "_SpecColor"
    c_spec.value = (0.5, 0.5, 0.5, 1.0)

    f_shin = mp.float3.properties.add()
    f_shin.name = "_Shininess"
    f_shin.value = 0.4

    t_main = mp.texture.properties.add()
    t_main.name = "_MainTex"
    t_main.tex = DIFF_WHITE_STEM
    t_main.type = False
    t_main.scale = (1.0, 1.0)
    t_main.offset = (0.0, 0.0)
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


def export_all_elevons() -> dict[str, Path]:
    """Export both straight Big-S Elevon `.mu` and `.cfg` files to `GameData/OOPS_Parts/Parts/bigs_elevons/`."""
    addon_utils.enable("io_object_mu", default_set=False, persistent=False)
    from io_object_mu.export_mu import export as mu_export  # type: ignore[import-not-found]

    bpy.context.scene.musceneprops.modelType = "PART"
    ksp_mat = _create_ksp_elevon_material()
    coll_exp = _ensure_collection("BigSElevons_Export")
    exported_mu_paths: dict[str, Path] = {}

    for spec in ELEVON_SPECS:
        root = _make_empty(spec.root_name, coll_exp, None)
        root.muproperties.modelType = "PART"

        elev_mesh = build_elevon_mesh(spec, f"{spec.part_id}_Mesh")
        elev_mesh.materials.clear()
        elev_mesh.materials.append(ksp_mat)
        if len(elev_mesh.polygons) > 0:
            elev_mesh.polygons.foreach_set("material_index", [0] * len(elev_mesh.polygons))
        elev_mesh.calc_loop_triangles()
        elev_mesh.update()

        # Blender appends .001 for duplicate object names; io_object_mu strips .NNN -> exact Unity name `Elevon`!
        elev_obj = bpy.data.objects.new(spec.transform_name, elev_mesh)
        elev_obj.rotation_mode = "QUATERNION"
        elev_obj.location = Vector((0.0, 0.0, 0.0))
        elev_obj.rotation_quaternion = Quaternion(ELEVON_ROT_QUAT_BLENDER_WXYZ)
        elev_obj.scale = Vector((1.0, 1.0, 1.0))
        coll_exp.objects.link(elev_obj)
        elev_obj.parent = root

        col_mesh = build_collider_mesh(spec, f"{spec.part_id}_ColMesh")
        col_obj = bpy.data.objects.new(spec.collider_name, col_mesh)
        col_obj.rotation_mode = "QUATERNION"
        col_obj.location = Vector((0.0, 0.0, 0.0))
        col_obj.rotation_quaternion = Quaternion((1.0, 0.0, 0.0, 0.0))
        col_obj.scale = Vector((1.0, 1.0, 1.0))
        coll_exp.objects.link(col_obj)
        col_obj.parent = elev_obj
        bpy.context.view_layer.objects.active = col_obj
        col_obj.muproperties.collider = "MU_COL_MESH"
        col_obj.muproperties.isTrigger = False
        col_obj.muproperties.separate = True

        bpy.context.view_layer.update()

        mu_path = PARTS_OUT_DIR / f"{spec.part_id}.mu"
        t0 = time.monotonic()
        mu = mu_export.export_object(root, str(mu_path))
        mu_kb = mu_path.stat().st_size / 1024.0
        print(
            f"[Export] {spec.part_id}.mu ({mu_kb:.1f} KB | {len(elev_mesh.loop_triangles)}t / {len(col_mesh.polygons)}c) "
            f"mats={len(mu.materials)} tex={len(mu.textures)} in {time.monotonic() - t0:.2f}s"
        )
        for level, msg in mu.messages:
            print(f"  [io_object_mu {level}] {msg}")
        _verify_exported_mu_winding(mu_path)

        cfg_text = render_part_cfg(spec)
        validate_cfg_text(spec, cfg_text)
        cfg_path = PARTS_OUT_DIR / f"{spec.part_id}.cfg"
        cfg_path.write_text(cfg_text, encoding="utf-8")
        print(f"[CFG]    Wrote {cfg_path.name} ({len(cfg_text.splitlines())} lines)")

        exported_mu_paths[spec.part_id] = mu_path

    bpy.ops.wm.save_as_mainfile(filepath=str(DEBUG_OUT_DIR / "bigs_elevons_export.blend"))
    return exported_mu_paths


# ---------------------------------------------------------------------------
# WYSIWYG Cycles PBR Side-by-Side Comparison Renderer (Stock vs New Exported .mu)
# ---------------------------------------------------------------------------


def _make_cycles_ksp_specular_material(name: str, img_path: Path) -> Any:
    """Create a physically consistent Cycles shader matching KSP/Specular (RGB albedo + Smoothness Alpha)."""
    mat = bpy.data.materials.new(name=name)
    mat.use_nodes = True
    nt = mat.node_tree
    nodes = nt.nodes
    links = nt.links
    nodes.clear()

    out = nodes.new("ShaderNodeOutputMaterial")
    bsdf = nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.inputs["Metallic"].default_value = 0.05
    bsdf.inputs["Specular IOR Level"].default_value = 0.45

    tex = nodes.new("ShaderNodeTexImage")
    img = bpy.data.images.load(str(img_path), check_existing=True)
    img.colorspace_settings.name = "sRGB"
    img.alpha_mode = "STRAIGHT"
    tex.image = img

    # Smoothness Alpha -> Roughness = clamp(1.0 - alpha * 0.85, 0.25, 0.92) for realistic KSP/Specular response
    mul_a = nodes.new("ShaderNodeMath")
    mul_a.operation = "MULTIPLY"
    mul_a.inputs[1].default_value = 0.85

    inv_r = nodes.new("ShaderNodeMath")
    inv_r.operation = "SUBTRACT"
    inv_r.inputs[0].default_value = 1.0
    inv_r.use_clamp = True

    links.new(tex.outputs["Color"], bsdf.inputs["Base Color"])
    links.new(tex.outputs["Alpha"], mul_a.inputs[0])
    links.new(mul_a.outputs["Value"], inv_r.inputs[1])
    links.new(inv_r.outputs["Value"], bsdf.inputs["Roughness"])
    links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    return mat


def _import_mu_as_showcase_rig(
    mu_path: Path,
    coll: Any,
    label: str,
    mat: Any,
    *,
    loc_ksp: tuple[float, float, float],
    deflect_deg: float = 0.0,
) -> tuple[Any, list[Any]]:
    """Re-import an actual `.mu` file via `io_object_mu`, place it flat in studio space, and optionally deflect `Elevon`."""
    from io_object_mu.import_mu import import_mu  # type: ignore[import-not-found]

    tmp_col = bpy.data.collections.new(f"Tmp_{label}")
    bpy.context.scene.collection.children.link(tmp_col)
    root, _ = import_mu(tmp_col, str(mu_path), False, False)

    # Zero root pos just like KSP does on Part.Load(Model)!
    root.location = Vector((0.0, 0.0, 0.0))

    # Move all imported objects into `coll`, hide colliders from render, assign WYSIWYG Cycles material
    all_objs: list[Any] = []

    def _walk(o: Any) -> None:
        all_objs.append(o)
        if o.name in tmp_col.objects:
            tmp_col.objects.unlink(o)
        if o.name not in coll.objects:
            coll.objects.link(o)
        if o.type == "MESH":
            is_col = "col" in o.name.lower() or getattr(o.muproperties, "collider", "MU_COL_NONE") != "MU_COL_NONE"
            if is_col:
                o.hide_render = True
            else:
                o.hide_render = False
                o.data.materials.clear()
                o.data.materials.append(mat)
                if len(o.data.polygons) > 0:
                    o.data.polygons.foreach_set("material_index", [0] * len(o.data.polygons))
                # Apply optional hinge deflection around `Elevon`'s actual local X axis!
                if abs(deflect_deg) > 1e-4 and o.name.startswith("Elevon"):
                    o.rotation_mode = "QUATERNION"
                    q_def = Quaternion((1.0, 0.0, 0.0), math.radians(deflect_deg))
                    o.rotation_quaternion = o.rotation_quaternion @ q_def
        for ch in o.children:
            _walk(ch)

    _walk(root)
    bpy.data.collections.remove(tmp_col)

    # Parent root under a studio placement wrapper rotating Unity-Y-up Blender export (X, Z, Y) -> flat horizontal (X, Y, Z)
    # In Blender export space: bx=X_span, by=Z_thick, bz=Y_chord.
    # Rotating +90 deg around X maps (bx, by, bz) -> (bx, -bz, by) = (X_span, -Y_chord, Z_thick),
    # or rotating -90 deg around X maps (bx, by, bz) -> (bx, +bz, -by) = (X_span, +Y_chord, -Z_thick) — flat on table,
    # with Leading Hinge pointing +Y (back) and Trailing Edge pointing -Y (toward camera)!
    holder = _make_empty(f"Holder_{label}", coll, None)
    holder.location = Vector(loc_ksp)
    holder.rotation_quaternion = Quaternion((1.0, 0.0, 0.0), math.radians(-90.0))
    root.parent = holder
    all_objs.append(holder)
    bpy.context.view_layer.update()
    return holder, all_objs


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
    scene.view_settings.exposure = -0.30

    world = bpy.data.worlds.new("ElevonStudioWorld")
    scene.world = world
    world.use_nodes = True
    bg = world.node_tree.nodes.get("Background")
    if bg:
        bg.inputs["Color"].default_value = (0.050, 0.056, 0.068, 1.0)
        bg.inputs["Strength"].default_value = 0.85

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

    _add_area("KeyLight", (-8.0, -9.0, 11.0), (0.0, -0.8, 0.0), energy=8500.0, size=8.0, color=(1.0, 0.98, 0.95))
    _add_area("FillLight", (10.0, -6.0, 7.0), (0.0, -0.8, 0.0), energy=4200.0, size=10.0, color=(0.86, 0.92, 1.0))
    _add_area("RimLight", (0.0, 10.0, 6.0), (0.0, -0.8, 0.0), energy=3600.0, size=8.0, color=(0.96, 0.98, 1.0))


def _aim_camera(cam_obj: Any, loc: tuple[float, float, float], target: tuple[float, float, float], lens: float = 45.0) -> None:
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
        f"[0:v]drawbox=x=0:y=0:w=iw:h=42:color=0x0d1117@0.84:t=fill,"
        f"drawtext=fontfile={font}:text='{panel_titles[0]}':expansion=none:fontcolor=0xe6edf3:fontsize=19:x=18:y=11[p0];"
        f"[1:v]drawbox=x=0:y=0:w=iw:h=42:color=0x0d1117@0.84:t=fill,"
        f"drawtext=fontfile={font}:text='{panel_titles[1]}':expansion=none:fontcolor=0xe6edf3:fontsize=19:x=18:y=11[p1];"
        f"[2:v]drawbox=x=0:y=0:w=iw:h=42:color=0x0d1117@0.84:t=fill,"
        f"drawtext=fontfile={font}:text='{panel_titles[2]}':expansion=none:fontcolor=0xe6edf3:fontsize=19:x=18:y=11[p2];"
        f"[3:v]drawbox=x=0:y=0:w=iw:h=42:color=0x0d1117@0.84:t=fill,"
        f"drawtext=fontfile={font}:text='{panel_titles[3]}':expansion=none:fontcolor=0xe6edf3:fontsize=19:x=18:y=11[p3];"
        "[p0][p1]hstack=inputs=2[top];"
        "[p2][p3]hstack=inputs=2[bot];"
        "[top][bot]vstack=inputs=2,"
        "pad=2400:1600:0:80:color=0x0d1117,"
        f"drawtext=fontfile={font}:text='{header_title}':expansion=none:fontcolor=0xf0f6fc:fontsize=27:x=(w-text_w)/2:y=14,"
        f"drawtext=fontfile={font}:text='{header_subtitle}':expansion=none:fontcolor=0x8b949e:fontsize=17:x=(w-text_w)/2:y=50[out]"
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


def render_comparison_sheet(
    exported_mu_paths: dict[str, Path],
    white_tex: Path,
    dark_tex: Path,
    *,
    threads: int,
) -> None:
    """Render the 2x2 WYSIWYG Cycles PBR side-by-side comparison sheet (Stock vs New Straight Elevons)."""
    t0 = time.monotonic()
    RENDERS_DIR.mkdir(parents=True, exist_ok=True)
    panel_dir = DEBUG_OUT_DIR / "panels"
    panel_dir.mkdir(parents=True, exist_ok=True)

    # Save V-flipped stock ShuttleWings.dds with bit-exact unpremultiplied RGBA so Cycles renders stock white accurately
    stock_white_arr = _load_rgba_array(STOCK_WHITE_DDS, flip_v=True)
    stock_white_arr[:, :, 3] = np.maximum(stock_white_arr[:, :, 3], 0.03)
    stock_white_png = DEBUG_OUT_DIR / "stock_shuttlewings_vflipped.png"
    _save_rgba_png(stock_white_arr, stock_white_png)

    # Hide export collection objects
    for obj in list(bpy.context.scene.objects):
        obj.hide_render = True

    coll = _ensure_collection("ComparisonShowcase")
    _setup_studio_world_and_lights(coll)
    bpy.context.scene.render.threads_mode = "FIXED"
    bpy.context.scene.render.threads = max(1, int(threads))
    bpy.context.scene.render.resolution_x = 1200
    bpy.context.scene.render.resolution_y = 760
    bpy.context.scene.render.image_settings.file_format = "PNG"
    bpy.context.scene.render.image_settings.color_mode = "RGB"

    mat_stock_white = _make_cycles_ksp_specular_material("Cycles_StockWhite", stock_white_png)
    mat_stock_dark = _make_cycles_ksp_specular_material("Cycles_StockDark", STOCK_DARK_PNG)
    mat_new_white = _make_cycles_ksp_specular_material("Cycles_NewWhite", white_tex)
    mat_new_dark = _make_cycles_ksp_specular_material("Cycles_NewDark", dark_tex)

    # Matte dark studio backdrop floor
    bm_floor = bmesh.new()
    bmesh.ops.create_grid(bm_floor, x_segments=1, y_segments=1, size=30.0)
    m_floor = bpy.data.meshes.new("StudioFloor")
    bm_floor.to_mesh(m_floor)
    bm_floor.free()
    mat_floor = bpy.data.materials.new("StudioFloorMat")
    mat_floor.use_nodes = True
    bsdf_f = mat_floor.node_tree.nodes.get("Principled BSDF")
    if bsdf_f:
        bsdf_f.inputs["Base Color"].default_value = (0.042, 0.047, 0.055, 1.0)
        bsdf_f.inputs["Roughness"].default_value = 0.78
    m_floor.materials.append(mat_floor)
    floor_obj = bpy.data.objects.new("StudioFloor", m_floor)
    floor_obj.location = Vector((0.0, 0.0, -0.55))
    coll.objects.link(floor_obj)

    cam_data = bpy.data.cameras.new("CompCam")
    cam_obj = bpy.data.objects.new("CompCam", cam_data)
    coll.objects.link(cam_obj)
    bpy.context.scene.camera = cam_obj

    mu_large = exported_mu_paths["oopsBigSElevonLarge"]
    mu_small = exported_mu_paths["oopsBigSElevonSmall"]

    def _clear(objs: list[Any]) -> None:
        for o in objs:
            if o.name in bpy.data.objects:
                bpy.data.objects.remove(o, do_unlink=True)

    # Note on camera framing:
    # Camera sits at -Y looking toward +Y (so +X is to the RIGHT of the image, -X is to the LEFT!).
    # Wait: let's verify! From camera at (0, -9, +7) looking at (0, -0.8, 0):
    #   forward = (0, +1, -0.7), world up = (0, 0, +1) => camera RIGHT = cross(forward, up) = (+1, 0, 0) = +X!
    # So left-to-right on screen is -X -> +X!
    # Also on each part: Leading Hinge sits at Y = 0 (top of screen), Trailing Edge extends toward -Y (bottom of screen)!

    # -------------------------------------------------------------------------
    # PANEL 1: SHUTTLE WHITE — 4-Part Side-by-Side (L->R: Stock E2 | New Straight E2 | Stock E1 | New Straight E1)
    # -------------------------------------------------------------------------
    # X spans (compact 0.40 m gaps so all 4 parts sit cleanly inside frame with generous margins):
    #   Stock E2:    [-1.500, +1.425] -> center -3.95 => [-5.45, -2.525]
    #   New Large:   [-1.462, +1.462] -> center -0.66 => [-2.12, +0.80]
    #   Stock E1:    [-1.300, +0.650] -> center +2.50 => [+1.20, +3.15]
    #   New Small:   [-0.975, +0.975] -> center +4.52 => [+3.55, +5.50]
    p1_objs: list[Any] = []
    for mu_p, lbl, mat, cx in (
        (STOCK_ELEVON2_MU, "P1_StockE2", mat_stock_white, -3.95),
        (mu_large, "P1_NewLarge", mat_new_white, -0.66),
        (STOCK_ELEVON1_MU, "P1_StockE1", mat_stock_white, +2.50),
        (mu_small, "P1_NewSmall", mat_new_white, +4.52),
    ):
        _, objs = _import_mu_as_showcase_rig(mu_p, coll, lbl, mat, loc_ksp=(cx, 0.0, 0.0))
        p1_objs.extend(objs)
    _aim_camera(cam_obj, (0.02, -10.8, 10.2), (0.02, -0.85, 0.0), lens=38.0)
    f1 = panel_dir / "comp_1_white.png"
    bpy.context.scene.render.filepath = str(f1)
    bpy.ops.render.render(write_still=True)
    _clear(p1_objs)

    # -------------------------------------------------------------------------
    # PANEL 2: DARK THERMAL — 4-Part Side-by-Side (Exact Same Framing)
    # -------------------------------------------------------------------------
    p2_objs: list[Any] = []
    for mu_p, lbl, mat, cx in (
        (STOCK_ELEVON2_MU, "P2_StockE2", mat_stock_dark, -3.95),
        (mu_large, "P2_NewLarge", mat_new_dark, -0.66),
        (STOCK_ELEVON1_MU, "P2_StockE1", mat_stock_dark, +2.50),
        (mu_small, "P2_NewSmall", mat_new_dark, +4.52),
    ):
        _, objs = _import_mu_as_showcase_rig(mu_p, coll, lbl, mat, loc_ksp=(cx, 0.0, 0.0))
        p2_objs.extend(objs)
    _aim_camera(cam_obj, (0.02, -10.8, 10.2), (0.02, -0.85, 0.0), lens=38.0)
    f2 = panel_dir / "comp_2_dark.png"
    bpy.context.scene.render.filepath = str(f2)
    bpy.ops.render.render(write_still=True)
    _clear(p2_objs)

    # -------------------------------------------------------------------------
    # PANEL 3: FLUSH END-TO-END MATING + +25 deg HINGE DEFLECTION CHECK
    # -------------------------------------------------------------------------
    p3_objs: list[Any] = []
    for mu_p, lbl, mat, pos, defl in (
        # Mated flush chain (back row, Shuttle White)
        (STOCK_ELEVON1_MU, "P3_Chain_StockE1", mat_stock_white, (-3.65, +1.30, 0.0), 0.0),
        (mu_small, "P3_Chain_NewSmall", mat_new_white, (-2.005, +1.30, 0.0), 0.0),
        (STOCK_ELEVON2_MU, "P3_Chain_StockE2", mat_stock_white, (+0.49, +1.30, 0.0), 0.0),
        (mu_large, "P3_Chain_NewLarge", mat_new_white, (+3.40, +1.30, 0.0), 0.0),
        # Deflected +25 deg pair (front row, Dark Thermal) — proves identical deflection direction & clean hinge clearance!
        (STOCK_ELEVON2_MU, "P3_Defl_StockE2", mat_stock_dark, (-1.60, -1.60, 0.15), +25.0),
        (mu_large, "P3_Defl_NewLarge", mat_new_dark, (+1.45, -1.60, 0.15), +25.0),
    ):
        _, objs = _import_mu_as_showcase_rig(mu_p, coll, lbl, mat, loc_ksp=pos, deflect_deg=defl)
        p3_objs.extend(objs)
    _aim_camera(cam_obj, (-0.15, -11.2, 5.4), (-0.05, -0.6, 0.0), lens=38.0)
    f3 = panel_dir / "comp_3_mate_deflect.png"
    bpy.context.scene.render.filepath = str(f3)
    bpy.ops.render.render(write_still=True)
    _clear(p3_objs)

    # -------------------------------------------------------------------------
    # PANEL 4: MACRO PROFILE & TEXTURE MATCH (Stock E2 big end flush beside New Straight E2)
    # -------------------------------------------------------------------------
    # Back pair (Shuttle White): Stock E2 big end at X=-0.02, New Large at X=+0.02 (4 cm gap showing identical end-cap profiles!)
    # Front pair (Dark Thermal): Stock E2 big end at X=-0.02, New Large at X=+0.02
    p4_objs: list[Any] = []
    for mu_p, lbl, mat, pos in (
        # White pair (left-back)
        (STOCK_ELEVON2_MU, "P4_W_StockE2", mat_stock_white, (-1.455, +0.90, 0.0)),
        (mu_large, "P4_W_NewLarge", mat_new_white, (+1.495, +0.90, 0.0)),
        # Dark pair (front)
        (STOCK_ELEVON2_MU, "P4_D_StockE2", mat_stock_dark, (-1.455, -1.55, 0.0)),
        (mu_large, "P4_D_NewLarge", mat_new_dark, (+1.495, -1.55, 0.0)),
    ):
        _, objs = _import_mu_as_showcase_rig(mu_p, coll, lbl, mat, loc_ksp=pos)
        p4_objs.extend(objs)
    _aim_camera(cam_obj, (0.35, -5.6, 2.35), (0.02, -0.85, -0.02), lens=50.0)
    f4 = panel_dir / "comp_4_macro.png"
    bpy.context.scene.render.filepath = str(f4)
    bpy.ops.render.render(write_still=True)
    _clear(p4_objs)

    _composite_2x2_sheet(
        [f1, f2, f3, f4],
        [
            "SHUTTLE WHITE - STOCK E2 | NEW STRAIGHT E2 | STOCK E1 | NEW STRAIGHT E1",
            "DARK THERMAL - STOCK E2 | NEW STRAIGHT E2 | STOCK E1 | NEW STRAIGHT E1",
            "FLUSH END-TO-END MATING CHAIN (TOP) + IDENTICAL +25 DEG HINGE DEFLECTION (BOT)",
            "MACRO PROFILE & TEXTURE MATCH - STOCK E2 BIG END (L) vs NEW STRAIGHT E2 (R)",
        ],
        "OOPS AEROSPACE - STRAIGHT BIG-S ELEVONS vs STOCK BIG-S ELEVON 1 & 2 (WYSIWYG .mu COMPARISON)",
        "Exact Stock Cross-Section, Hinge Polarity & KSP/Specular Shader | Straightened Shuttle White & Dark Thermal Textures (B9PartSwitch)",
        COMPARISON_PATH,
    )
    print(f"[Showcase] Rendered {COMPARISON_PATH} in {time.monotonic() - t0:.1f}s")


# ---------------------------------------------------------------------------
# Entrypoint
# ---------------------------------------------------------------------------


def _parse_args(argv: list[str]) -> argparse.Namespace:
    cli = argv[argv.index("--") + 1 :] if "--" in argv else []
    parser = argparse.ArgumentParser(description="Build, texture, export, and render OOPS Straight Big-S Elevons.")
    parser.add_argument("--threads", type=int, default=6, help="Cycles CPU thread count.")
    parser.add_argument("--no-render", action="store_true", help="Skip Cycles comparison render.")
    return parser.parse_args(cli)


def main() -> int:
    args = _parse_args(sys.argv)
    t_start = time.monotonic()

    bpy.ops.wm.read_factory_settings(use_empty=True)

    white_tex, dark_tex = extract_and_save_textures()
    exported_mu_paths = export_all_elevons()

    if not args.no_render:
        render_comparison_sheet(exported_mu_paths, white_tex, dark_tex, threads=args.threads)

    print(f"[Done] Complete Straight Big-S Elevon pipeline finished in {time.monotonic() - t_start:.1f}s")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
