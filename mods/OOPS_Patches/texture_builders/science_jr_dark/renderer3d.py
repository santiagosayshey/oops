#!/usr/bin/env python3
"""Vectorized 3D software renderer for KSP .mu meshes with normal maps & KSP/Bumped Specular."""
from __future__ import annotations

import math
from pathlib import Path
import sys
from typing import Any

import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent))
from mu_uv_reader import parse_mu_full, collect_meshes, load_ksp_dds


def collect_part_meshes(mu_path: Path, y_offset: float = 0.0, yaw_deg: float = 0.0) -> tuple[Any, list[dict]]:
    """Parse .mu, reset root local_pos to (0,0,0), rotate by yaw_deg around Y, and shift by y_offset."""
    model = parse_mu_full(mu_path)
    model.root.local_pos = (0.0, 0.0, 0.0)
    meshes = collect_meshes(model)

    rad = math.radians(yaw_deg)
    c, s = math.cos(rad), math.sin(rad)
    rot_y = np.array([
        [c, 0.0, s],
        [0.0, 1.0, 0.0],
        [-s, 0.0, c],
    ], dtype=np.float64)

    for m in meshes:
        v = m["verts"] @ rot_y.T
        v[:, 1] += y_offset
        m["verts"] = v
        m["normals"] = m["normals"] @ rot_y.T
        if m["tangents"] is not None:
            t_xyz = m["tangents"][:, :3] @ rot_y.T
            m["tangents"] = np.hstack([t_xyz, m["tangents"][:, 3:4]])
    return model, meshes


def decode_dxt5nm(norm_img: Image.Image) -> np.ndarray:
    """Decode KSP/Unity DXT5nm normal map to float32 (H, W, 3) tangent-space normals."""
    arr = np.array(norm_img.convert("RGBA"), dtype=np.float32) / 255.0
    nx = arr[:, :, 3] * 2.0 - 1.0
    ny = arr[:, :, 1] * 2.0 - 1.0
    nz_sq = np.clip(1.0 - nx * nx - ny * ny, 0.0, 1.0)
    nz = np.sqrt(nz_sq)
    return np.stack([nx, ny, nz], axis=-1)


def prepare_texture_rgba(img: Image.Image) -> tuple[np.ndarray, np.ndarray]:
    """Return (linear_rgb float32 [H,W,3], alpha float32 [H,W])."""
    arr = np.array(img.convert("RGBA"), dtype=np.float32) / 255.0
    rgb_lin = np.power(np.clip(arr[:, :, :3], 0.0, 1.0), 2.2)
    alpha = arr[:, :, 3]
    return rgb_lin, alpha


def sample_bilinear(tex: np.ndarray, u: np.ndarray, v: np.ndarray) -> np.ndarray:
    """Bilinear texture lookup with repeat wrapping. KSP DDS: row 0 = v=0."""
    H, W = tex.shape[:2]
    x = np.mod(u, 1.0) * (W - 1)
    y = np.mod(v, 1.0) * (H - 1)
    x0 = np.floor(x).astype(np.int32)
    y0 = np.floor(y).astype(np.int32)
    x1 = np.minimum(x0 + 1, W - 1)
    y1 = np.minimum(y0 + 1, H - 1)
    fx = (x - x0).astype(np.float32)
    fy = (y - y0).astype(np.float32)
    if tex.ndim == 3:
        fx = fx[:, None]
        fy = fy[:, None]
    c00 = tex[y0, x0]
    c10 = tex[y0, x1]
    c01 = tex[y1, x0]
    c11 = tex[y1, x1]
    return (c00 * (1.0 - fx) + c10 * fx) * (1.0 - fy) + (c01 * (1.0 - fx) + c11 * fx) * fy


class RenderPart:
    def __init__(
        self,
        meshes: list[dict],
        materials: dict[int, dict[str, Any]],
        skip_names: tuple[str, ...] = ("Experiments_Used",),
    ):
        self.meshes = meshes
        self.materials = materials
        self.skip_names = skip_names


def render_view(
    parts: list[RenderPart],
    width: int = 600,
    height: int = 860,
    ssaa: int = 2,
    cam_pos: tuple[float, float, float] = (0.0, 0.72, -3.55),
    cam_target: tuple[float, float, float] = (0.0, 0.62, 0.0),
    fov_deg: float = 38.0,
    bg_top: tuple[float, float, float] = (0.14, 0.15, 0.17),
    bg_bot: tuple[float, float, float] = (0.08, 0.09, 0.10),
    seam_y: float | None = 0.6125,
) -> Image.Image:
    """Render parts into an anti-aliased PIL Image using perspective camera + Blinn-Phong + normal maps."""
    W = width * ssaa
    H = height * ssaa

    # Camera basis (Unity LH: +X right, +Y up, +Z forward from -Z camera looking at 0)
    cp = np.array(cam_pos, dtype=np.float64)
    ct = np.array(cam_target, dtype=np.float64)
    fwd = ct - cp
    fwd /= np.linalg.norm(fwd)
    up_ref = np.array([0.0, 1.0, 0.0], dtype=np.float64)
    # Right vector in LH: cross(up, fwd) -> when fwd=(0,0,+1), cross((0,1,0),(0,0,1)) = (+1,0,0) = +X right!
    right = np.cross(up_ref, fwd)
    right /= np.linalg.norm(right)
    up = np.cross(fwd, right)

    fy = 0.5 * H / math.tan(math.radians(fov_deg) * 0.5)
    fx = fy
    cx = 0.5 * W
    cy = 0.5 * H

    # Background vertical gradient in linear space
    grad = np.linspace(0.0, 1.0, H, dtype=np.float32)[:, None, None]
    bg_t = np.power(np.array(bg_top, dtype=np.float32), 2.2)[None, None, :]
    bg_b = np.power(np.array(bg_bot, dtype=np.float32), 2.2)[None, None, :]
    color_buf = np.broadcast_to(bg_t * (1.0 - grad) + bg_b * grad, (H, W, 3)).copy()
    z_buf = np.full((H, W), 1e9, dtype=np.float32)

    # Studio 3-point lighting (in Unity world coords where front is -Z, up is +Y, right is +X)
    def norm3(v):
        a = np.array(v, dtype=np.float32)
        return a / np.linalg.norm(a)

    # Key light: upper-left-front (clean sunlit KSP VAB/orbit feel)
    L_key = norm3([-0.55, 0.58, -0.60])
    C_key = np.array([1.18, 1.16, 1.12], dtype=np.float32)
    # Fill light: soft cool fill from right-front
    L_fill = norm3([0.72, 0.25, -0.65])
    C_fill = np.array([0.34, 0.38, 0.44], dtype=np.float32)
    # Rim light: subtle upper-back-right rim to define dark silhouette
    L_rim = norm3([0.45, 0.45, 0.77])
    C_rim = np.array([0.36, 0.40, 0.46], dtype=np.float32)
    # Hemisphere ambient
    C_sky = np.array([0.22, 0.24, 0.27], dtype=np.float32)
    C_gnd = np.array([0.11, 0.11, 0.12], dtype=np.float32)

    cp32 = cp.astype(np.float32)

    for part in parts:
        for mesh in part.meshes:
            if any(sk.lower() in mesh["name"].lower() for sk in part.skip_names):
                continue
            verts = mesh["verts"]
            normals = mesh["normals"]
            tangents = mesh["tangents"]
            uvs = mesh["uvs"]
            if len(verts) == 0:
                continue

            # Project all vertices of this mesh
            rel = verts - cp[None, :]
            vx = rel @ right
            vy = rel @ up
            vz = rel @ fwd
            valid_z = vz > 0.05
            inv_z = np.where(valid_z, 1.0 / np.maximum(vz, 1e-4), 0.0)
            sx = cx + fx * vx * inv_z
            sy = cy - fy * vy * inv_z

            for sm_i, tris in enumerate(mesh["submeshes"]):
                mat_idx = mesh["material_indices"][sm_i] if sm_i < len(mesh["material_indices"]) else 0
                mat = part.materials.get(mat_idx)
                if mat is None:
                    continue
                if mat.get("skip", False):
                    continue

                rgb_tex = mat["rgb_lin"]
                alpha_tex = mat["alpha"]
                norm_tex = mat.get("norm_map")
                spec_col = np.array(mat.get("spec_color", (0.5, 0.5, 0.5)), dtype=np.float32)
                shininess = float(mat.get("shininess", 0.30))
                spec_exp = max(12.0, 128.0 * shininess)
                spec_scale = float(mat.get("spec_scale", 1.0))

                # Triangle loop (vectorized per-triangle bounding box)
                t0 = tris[:, 0]
                t1 = tris[:, 1]
                t2 = tris[:, 2]

                # Cull behind camera
                ok = valid_z[t0] & valid_z[t1] & valid_z[t2]
                # Screen-space backface culling (check both signs? Actually compute geometric normal vs view!)
                v0_all = verts[t0]
                v1_all = verts[t1]
                v2_all = verts[t2]
                # In Unity LH, triangle winding (v0, v1, v2) has outward normal along cross(v1-v0, v2-v0)
                # Let's check against average vertex normal to be winding-agnostic!
                sx0, sy0 = sx[t0], sy[t0]
                sx1, sy1 = sx[t1], sy[t1]
                sx2, sy2 = sx[t2], sy[t2]
                area2 = (sx1 - sx0) * (sy2 - sy0) - (sx2 - sx0) * (sy1 - sy0)

                # View-dot backface cull using vertex normals (robust regardless of winding)
                tri_c = (v0_all + v1_all + v2_all) * (1.0 / 3.0)
                tri_n = normals[t0] + normals[t1] + normals[t2]
                to_cam = cp[None, :] - tri_c
                # Keep front-facing or near-silhouette triangles
                facing = np.einsum("ij,ij->i", tri_n, to_cam) > -0.15
                keep_idx = np.nonzero(ok & facing & (np.abs(area2) > 0.25))[0]

                for k in keep_idx:
                    i0, i1, i2 = int(t0[k]), int(t1[k]), int(t2[k])
                    x0, y0 = float(sx0[k]), float(sy0[k])
                    x1, y1 = float(sx1[k]), float(sy1[k])
                    x2, y2 = float(sx2[k]), float(sy2[k])

                    xmin = max(0, int(math.floor(min(x0, x1, x2))))
                    xmax = min(W - 1, int(math.ceil(max(x0, x1, x2))))
                    ymin = max(0, int(math.floor(min(y0, y1, y2))))
                    ymax = min(H - 1, int(math.ceil(max(y0, y1, y2))))
                    if xmin > xmax or ymin > ymax:
                        continue

                    a2 = float(area2[k])
                    inv_a2 = 1.0 / a2

                    px = np.arange(xmin, xmax + 1, dtype=np.float32) + 0.5
                    py = np.arange(ymin, ymax + 1, dtype=np.float32) + 0.5
                    gx, gy = np.meshgrid(px, py)

                    w0 = ((x1 - gx) * (y2 - gy) - (x2 - gx) * (y1 - gy)) * inv_a2
                    w1 = ((x2 - gx) * (y0 - gy) - (x0 - gx) * (y2 - gy)) * inv_a2
                    w2 = 1.0 - w0 - w1

                    eps = -1e-4
                    inside = (w0 >= eps) & (w1 >= eps) & (w2 >= eps)
                    if not np.any(inside):
                        continue

                    iy, ix = np.nonzero(inside)
                    bw0 = w0[iy, ix]
                    bw1 = w1[iy, ix]
                    bw2 = w2[iy, ix]

                    # Perspective-correct interpolation
                    iz0, iz1, iz2 = float(inv_z[i0]), float(inv_z[i1]), float(inv_z[i2])
                    p_iz = bw0 * iz0 + bw1 * iz1 + bw2 * iz2
                    depth = 1.0 / np.maximum(p_iz, 1e-6)

                    sy_idx = ymin + iy
                    sx_idx = xmin + ix
                    z_pass = depth < z_buf[sy_idx, sx_idx]
                    if not np.any(z_pass):
                        continue

                    sy_idx = sy_idx[z_pass]
                    sx_idx = sx_idx[z_pass]
                    depth = depth[z_pass]
                    pw0 = (bw0[z_pass] * iz0) * depth
                    pw1 = (bw1[z_pass] * iz1) * depth
                    pw2 = (bw2[z_pass] * iz2) * depth

                    # Interpolate world pos, normal, UV
                    pos = (
                        pw0[:, None] * verts[i0].astype(np.float32)
                        + pw1[:, None] * verts[i1].astype(np.float32)
                        + pw2[:, None] * verts[i2].astype(np.float32)
                    )
                    N = (
                        pw0[:, None] * normals[i0].astype(np.float32)
                        + pw1[:, None] * normals[i1].astype(np.float32)
                        + pw2[:, None] * normals[i2].astype(np.float32)
                    )
                    N /= np.maximum(np.linalg.norm(N, axis=1, keepdims=True), 1e-6)

                    u = pw0 * float(uvs[i0, 0]) + pw1 * float(uvs[i1, 0]) + pw2 * float(uvs[i2, 0])
                    v = pw0 * float(uvs[i0, 1]) + pw1 * float(uvs[i1, 1]) + pw2 * float(uvs[i2, 1])

                    albedo = sample_bilinear(rgb_tex, u, v)
                    spec_a = sample_bilinear(alpha_tex, u, v)

                    # Normal mapping via TBN if available
                    if norm_tex is not None and tangents is not None:
                        T = (
                            pw0[:, None] * tangents[i0, :3].astype(np.float32)
                            + pw1[:, None] * tangents[i1, :3].astype(np.float32)
                            + pw2[:, None] * tangents[i2, :3].astype(np.float32)
                        )
                        # Gram-Schmidt orthogonalize T against N
                        T = T - np.sum(T * N, axis=1, keepdims=True) * N
                        t_len = np.linalg.norm(T, axis=1, keepdims=True)
                        T = np.where(t_len > 1e-5, T / np.maximum(t_len, 1e-5), np.array([1.0, 0.0, 0.0], dtype=np.float32))
                        tw = float(tangents[i0, 3])
                        # Unity LH bitangent = cross(N, T) * tangent.w
                        B = np.cross(N, T) * tw
                        nm = sample_bilinear(norm_tex, u, v)
                        # Subtle normal strength (0.9) matching KSP Bumped Specular
                        N_bump = T * (nm[:, 0:1] * 0.9) + B * (nm[:, 1:2] * 0.9) + N * nm[:, 2:3]
                        N = N_bump / np.maximum(np.linalg.norm(N_bump, axis=1, keepdims=True), 1e-6)

                    # Lighting (Blinn-Phong)
                    V = cp32[None, :] - pos
                    V /= np.maximum(np.linalg.norm(V, axis=1, keepdims=True), 1e-6)

                    ndotl_key = np.maximum(0.0, N @ L_key)
                    ndotl_fill = np.maximum(0.0, N @ L_fill)
                    ndotl_rim = np.maximum(0.0, N @ L_rim)

                    # Hemisphere ambient
                    hemi_t = np.clip(N[:, 1] * 0.5 + 0.5, 0.0, 1.0)[:, None]
                    amb = C_gnd[None, :] * (1.0 - hemi_t) + C_sky[None, :] * hemi_t

                    diff = (
                        amb
                        + ndotl_key[:, None] * C_key[None, :]
                        + ndotl_fill[:, None] * C_fill[None, :]
                        + ndotl_rim[:, None] * C_rim[None, :] * 0.55
                    )

                    # Specular (key + fill + subtle rim Fresnel)
                    H_key = L_key[None, :] + V
                    H_key /= np.maximum(np.linalg.norm(H_key, axis=1, keepdims=True), 1e-6)
                    s_key = np.power(np.maximum(0.0, np.sum(N * H_key, axis=1)), spec_exp)

                    H_fill = L_fill[None, :] + V
                    H_fill /= np.maximum(np.linalg.norm(H_fill, axis=1, keepdims=True), 1e-6)
                    s_fill = np.power(np.maximum(0.0, np.sum(N * H_fill, axis=1)), spec_exp * 0.6)

                    H_rim = L_rim[None, :] + V
                    H_rim /= np.maximum(np.linalg.norm(H_rim, axis=1, keepdims=True), 1e-6)
                    s_rim = np.power(np.maximum(0.0, np.sum(N * H_rim, axis=1)), spec_exp * 0.5)

                    # KSP/Bumped Specular: specular = _SpecColor * tex.a * pow(NdotH, shininess*128)
                    spec_w = (spec_a * spec_scale)[:, None] * spec_col[None, :]
                    spec = spec_w * (
                        s_key[:, None] * C_key[None, :] * 1.15
                        + s_fill[:, None] * C_fill[None, :] * 0.65
                        + s_rim[:, None] * C_rim[None, :] * 0.90
                    )

                    col = albedo * diff + spec

                    # Subtle contact AO at the stack seam between FL-T200 and Science Jr.
                    if seam_y is not None:
                        dy = np.abs(pos[:, 1] - seam_y)
                        seam_ao = 1.0 - 0.18 * np.exp(-dy / 0.018)
                        col *= seam_ao[:, None]

                    z_buf[sy_idx, sx_idx] = depth
                    color_buf[sy_idx, sx_idx] = col

    # Soft filmic highlight compression (keeps midtones/darks faithful while preventing specular clip)
    # x / (1 + 0.15 * x) style gentle shoulder above 0.85
    c = np.clip(color_buf, 0.0, None)
    c = np.where(c > 0.85, 0.85 + (c - 0.85) / (1.0 + (c - 0.85) * 1.6), c)
    srgb = np.power(np.clip(c, 0.0, 1.0), 1.0 / 2.2)
    img_hi = Image.fromarray((srgb * 255.0 + 0.5).astype(np.uint8), "RGB")
    if ssaa > 1:
        return img_hi.resize((width, height), Image.Resampling.LANCZOS)
    return img_hi
