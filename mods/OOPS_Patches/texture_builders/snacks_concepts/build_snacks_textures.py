#!/usr/bin/env python3
"""Production ReStock-grade texture, normal-map, and 3D .mu verification builder for OOPS Snacks overhaul."""

from __future__ import annotations

import math
from pathlib import Path
import random
import sys
from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont

sys.path.insert(0, "/home/schau/code/ksp/scratch/snacks_concepts")
from _extract_uvs import parse_mu_full_uvs

GD = Path("/mnt/c/Program Files (x86)/Steam/steamapps/common/Kerbal Space Program/GameData")
TEX_OUT = Path("/home/schau/code/ksp/scratch/snacks_concepts/out_textures")
PREVIEW_OUT = Path("/home/schau/code/ksp/scratch/snacks_concepts")
TEX_OUT.mkdir(parents=True, exist_ok=True)
PREVIEW_OUT.mkdir(parents=True, exist_ok=True)

FONT_NARROW = "/usr/share/fonts/truetype/liberation/LiberationSansNarrow-Bold.ttf"
FONT_BOLD = "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf"


# ---------------------------------------------------------------------------
# 1. Ground-Truth Geometry & Normal-Sign Calibration
# ---------------------------------------------------------------------------

def calibrate_radial_front_uv() -> tuple[float, int]:
    p = GD / "ReStock/Assets/FuelTank/restock-fueltank-rcs-radial-2.mu"
    _, wverts, uvs, _, _ = parse_mu_full_uvs(p)[0]
    bxs = [wverts[i][0] for i in range(len(wverts)) if uvs[2 * i] < 0.50 and uvs[2 * i + 1] < 0.33]
    bzs = [wverts[i][2] for i in range(len(wverts)) if uvs[2 * i] < 0.50 and uvs[2 * i + 1] < 0.33]
    bys = [wverts[i][1] for i in range(len(wverts)) if uvs[2 * i] < 0.50 and uvs[2 * i + 1] < 0.33]
    cx, cy, cz = 0.5 * (min(bxs) + max(bxs)), 0.5 * (min(bys) + max(bys)), 0.5 * (min(bzs) + max(bzs))

    ring = []
    for i in range(len(wverts)):
        u, v = uvs[2 * i], uvs[2 * i + 1]
        dx, dy, dz = wverts[i][0] - cx, wverts[i][1] - cy, wverts[i][2] - cz
        if 0.01 < u < 0.50 and 0.01 < v < 0.325 and dy > 0.45 and math.hypot(dx, dz) > 0.26:
            ring.append((u, dx, dz))
    ring.sort()
    best_front = max(ring, key=lambda r: r[2])
    front_u = best_front[0]
    front_pts = [r for r in ring if r[2] > 0.22]
    slope_dx_du = (front_pts[-1][1] - front_pts[0][1]) / max(1e-6, front_pts[-1][0] - front_pts[0][0])
    u_dir = +1 if slope_dx_du < 0 else -1
    print(f"[CALIB] radial-2 front_u={front_u:.4f}, u_dir={u_dir:+d}")
    return front_u, u_dir


def calibrate_inline_bulkhead_geometry() -> dict:
    """Compute exact PNG2048 apexes, sector angles, dome rim radius, and flange UV triangles from FL-T400_A.mu."""
    p = GD / "WildBlueIndustries/Snacks/Parts/Payload/FL-T400_A.mu"
    _, wverts, uvs, _, tris = parse_mu_full_uvs(p)[0]
    xs = [v[0] for v in wverts]; ys = [v[1] for v in wverts]; zs = [v[2] for v in wverts]
    cx = 0.5 * (min(xs) + max(xs)); cy = 0.5 * (min(ys) + max(ys)); cz = 0.5 * (min(zs) + max(zs))

    # 1. Exact apex coords of the two pie wedges (r < 0.05)
    ap1_pts, ap2_pts = [], []
    for i, (vx, vy, vz) in enumerate(wverts):
        r = math.hypot(vx - cx, vz - cz)
        if abs(vy - cy) > 0.50 and uvs[2 * i + 1] < 0.24 and r < 0.05:
            px, py = uvs[2 * i] * 2048.0, (1.0 - uvs[2 * i + 1]) * 2048.0
            if px < 1550:
                ap1_pts.append((px, py))
            else:
                ap2_pts.append((px, py))
    a1 = (sum(q[0] for q in ap1_pts) / len(ap1_pts), sum(q[1] for q in ap1_pts) / len(ap1_pts))
    a2 = (sum(q[0] for q in ap2_pts) / len(ap2_pts), sum(q[1] for q in ap2_pts) / len(ap2_pts))

    # 2. Separate dome triangles (belonging to wedge 1 or wedge 2) vs outer bolted flange triangles
    w1_angs, w2_angs = [], []
    w1_rims, w2_rims = [], []
    flange_uv_tris = []
    flange_mid_pts = []
    for ti in range(0, len(tris), 3):
        i0, i1, i2 = tris[ti], tris[ti + 1], tris[ti + 2]
        if max(uvs[2 * i + 1] for i in (i0, i1, i2)) >= 0.24:
            continue
        rs = [math.hypot(wverts[i][0] - cx, wverts[i][2] - cz) for i in (i0, i1, i2)]
        uv_pts = [(uvs[2 * i] * 2048.0, (1.0 - uvs[2 * i + 1]) * 2048.0) for i in (i0, i1, i2)]
        # Outer bolted flange triangles have all vertices at r >= 0.520 and max_x < 1350
        if min(rs) >= 0.520 and max(pt[0] for pt in uv_pts) < 1350.0:
            flange_uv_tris.append(uv_pts)
            for idx_k, rval in enumerate(rs):
                if 0.56 < rval < 0.61:
                    flange_mid_pts.append(uv_pts[idx_k])
        else:
            # Dome pie-wedge triangle: classify by nearer apex
            tcx = sum(pt[0] for pt in uv_pts) / 3.0
            tcy = sum(pt[1] for pt in uv_pts) / 3.0
            d1 = math.hypot(tcx - a1[0], tcy - a1[1])
            d2 = math.hypot(tcx - a2[0], tcy - a2[1])
            for idx_k, (px, py) in enumerate(uv_pts):
                if rs[idx_k] > 0.12:
                    if d1 < d2:
                        w1_angs.append(math.degrees(math.atan2(py - a1[1], px - a1[0])))
                        if rs[idx_k] > 0.50:
                            w1_rims.append(math.hypot(px - a1[0], py - a1[1]))
                    else:
                        w2_angs.append(math.degrees(math.atan2(py - a2[1], px - a2[0])))
                        if rs[idx_k] > 0.50:
                            w2_rims.append(math.hypot(px - a2[0], py - a2[1]))

    def circ_mid_span(angs):
        # All angles in a 60 deg sector sit cleanly without wraparound near -90 or +90
        return 0.5 * (min(angs) + max(angs)), min(angs), max(angs)

    m1, lo1, hi1 = circ_mid_span(w1_angs)
    m2, lo2, hi2 = circ_mid_span(w2_angs)
    rim1 = sum(w1_rims) / len(w1_rims)
    rim2 = sum(w2_rims) / len(w2_rims)
    r_dome = 0.5 * (rim1 + rim2)

    # Fit circle center (fcx, fcy, frad) to flange_mid_pts using 3 well-spaced points (min_y, mid, max_y)
    fpts = sorted(set((round(pt[0], 2), round(pt[1], 2)) for pt in flange_mid_pts), key=lambda q: q[1])
    pA, pB, pC = fpts[0], fpts[len(fpts) // 2], fpts[-1]
    ax_, ay_ = pA; bx_, by_ = pB; cx_, cy_ = pC
    d_det = 2.0 * (ax_ * (by_ - cy_) + bx_ * (cy_ - ay_) + cx_ * (ay_ - by_))
    fcx = ((ax_**2 + ay_**2) * (by_ - cy_) + (bx_**2 + by_**2) * (cy_ - ay_) + (cx_**2 + cy_**2) * (ay_ - by_)) / d_det
    fcy = ((ax_**2 + ay_**2) * (cx_ - bx_) + (bx_**2 + by_**2) * (ax_ - cx_) + (cx_**2 + cy_**2) * (bx_ - ax_)) / d_det
    frad = math.hypot(ax_ - fcx, ay_ - fcy)
    fangs = [(math.degrees(math.atan2(pt[1] - fcy, pt[0] - fcx)) + 360.0) % 360.0 for pt in fpts]
    f_lo, f_hi = min(fangs), max(fangs)

    print(f"[CALIB] wedge1 apex=({a1[0]:.1f},{a1[1]:.1f}) ang=[{lo1:.1f},{hi1:.1f}] mid={m1:.2f} rim={rim1:.1f}")
    print(f"[CALIB] wedge2 apex=({a2[0]:.1f},{a2[1]:.1f}) ang=[{lo2:.1f},{hi2:.1f}] mid={m2:.2f} rim={rim2:.1f}")
    print(f"[CALIB] flange circle=({fcx:.1f},{fcy:.1f}) r={frad:.1f} ang=[{f_lo:.1f},{f_hi:.1f}] tris={len(flange_uv_tris)}")
    return {
        "wedges": [
            {"apex": a1, "mid": m1, "lo": lo1, "hi": hi1},
            {"apex": a2, "mid": m2, "lo": lo2, "hi": hi2},
        ],
        "r_dome": r_dome,
        "flange_tris": flange_uv_tris,
        "flange_arc": (fcx, fcy, frad, f_lo, f_hi),
    }


def calibrate_normal_polarity() -> tuple[float, float]:
    diff = Image.open(GD / "ReStock/Assets/FuelTank/restock-fueltank-125-1.dds").convert("L").transpose(Image.Transpose.FLIP_TOP_BOTTOM)
    nrm = Image.open(GD / "ReStock/Assets/FuelTank/restock-fueltank-125-1-n.dds").convert("RGBA").transpose(Image.Transpose.FLIP_TOP_BOTTOM)
    dp = diff.load(); npix = nrm.load()
    cx_sum = cy_sum = 0.0
    for y in range(40, 160, 2):
        for x in range(20, 480, 2):
            cx_sum += (float(dp[x + 1, y]) - float(dp[x - 1, y])) * (float(npix[x, y][3]) - 128.0)
    for y in range(290, 460, 2):
        for x in range(540, 980, 4):
            cy_sum += (float(dp[x, y + 1]) - float(dp[x, y - 1])) * (float(npix[x, y][1]) - 128.0)
    sx = 1.0 if cx_sum > 0 else -1.0
    sy = 1.0 if cy_sum > 0 else -1.0
    print(f"[CALIB] ReStock normal polarity: sx={sx:+.0f}, sy={sy:+.0f}")
    return sx, sy


# ---------------------------------------------------------------------------
# 2. Procedural Material & Drawing Primitives
# ---------------------------------------------------------------------------

def make_grain(w: int, h: int, seed: int = 42, amp: int = 4, blur: float = 0.7) -> Image.Image:
    rng = random.Random(seed)
    sw, sh = max(16, w // 2), max(16, h // 2)
    data = bytes(max(0, min(255, 128 + rng.randint(-amp, amp))) for _ in range(sw * sh))
    g = Image.frombytes("L", (sw, sh), data).resize((w, h), Image.Resampling.BILINEAR)
    if blur > 0:
        g = g.filter(ImageFilter.GaussianBlur(blur))
    return g


def apply_grain_rgb(img: Image.Image, grain: Image.Image, strength: float = 1.0) -> Image.Image:
    r, g, b, a = img.split()
    gw = grain.resize(img.size)
    pos = gw.point(lambda p: max(0, int(round((p - 128) * strength))))
    neg = gw.point(lambda p: max(0, int(round((128 - p) * strength))))
    def adj(ch):
        return ImageChops.subtract(ImageChops.add(ch, pos), neg)
    return Image.merge("RGBA", (adj(r), adj(g), adj(b), a))


def height_to_normal_rgb(hmap: Image.Image, strength: float = 2.6, sx: float = -1.0, sy: float = 1.0) -> Image.Image:
    w, h = hmap.size
    hs = hmap.filter(ImageFilter.GaussianBlur(0.65))
    px = hs.load()
    out = bytearray(w * h * 3)
    idx = 0
    for y in range(h):
        ym = y - 1 if y > 0 else 0
        yp = y + 1 if y < h - 1 else h - 1
        for x in range(w):
            xm = x - 1 if x > 0 else 0
            xp = x + 1 if x < w - 1 else w - 1
            tl, tc, tr = px[xm, ym], px[x, ym], px[xp, ym]
            ml, mr = px[xm, y], px[xp, y]
            bl, bc, br = px[xm, yp], px[x, yp], px[xp, yp]
            gx = ((tr + 2 * mr + br) - (tl + 2 * ml + bl)) / (8.0 * 255.0)
            gy = ((bl + 2 * bc + br) - (tl + 2 * tc + tr)) / (8.0 * 255.0)
            nx = sx * gx * strength
            ny = sy * gy * strength
            nz = 1.0
            inv = 1.0 / math.sqrt(nx * nx + ny * ny + nz * nz)
            out[idx] = max(0, min(255, int(round(nx * inv * 127.5 + 127.5))))
            out[idx + 1] = max(0, min(255, int(round(ny * inv * 127.5 + 127.5))))
            out[idx + 2] = max(0, min(255, int(round(nz * inv * 127.5 + 127.5))))
            idx += 3
    return Image.frombytes("RGB", (w, h), bytes(out))


def draw_recessed_hatch(
    draw_c: ImageDraw.ImageDraw,
    draw_h: ImageDraw.ImageDraw,
    x0: int, y0: int, x1: int, y1: int,
    *,
    panel_rgba: tuple[int, int, int, int],
    seam_rgba: tuple[int, int, int, int],
    latch_rgba: tuple[int, int, int, int],
    corner_r: int = 8,
    rivet_rx: int = 3,
    rivet_ry: int = 3,
    scale: float = 1.0,
    x_squash: float = 1.0,
) -> None:
    """Draw a 100% horizontally symmetric recessed aerospace cargo access hatch (aspect-compensated!)."""
    sw = max(2, int(round(3 * scale)))
    draw_c.rounded_rectangle([x0 - sw, y0 - sw, x1 + sw, y1 + sw], radius=corner_r + 2, outline=(72, 75, 72, 42), width=sw)
    draw_c.rounded_rectangle([x0, y0, x1, y1], radius=corner_r, fill=panel_rgba, outline=seam_rgba, width=max(2, int(round(3 * scale))))
    draw_h.rounded_rectangle([x0, y0, x1, y1], radius=corner_r, fill=124, outline=55, width=max(3, int(round(4 * scale))))
    ins_x = max(2, int(round(5 * scale / x_squash)))
    ins_y = max(3, int(round(5 * scale)))
    draw_c.rounded_rectangle([x0 + ins_x, y0 + ins_y, x1 - ins_x, y1 - ins_y], radius=max(2, corner_r - 2), outline=(228, 230, 226, 48), width=max(1, int(round(1.5 * scale))))
    draw_h.rounded_rectangle([x0 + ins_x, y0 + ins_y, x1 - ins_x, y1 - ins_y], radius=max(2, corner_r - 2), outline=145, width=max(1, int(round(2 * scale))))

    # Centered symmetric recessed latch pocket
    cx = (x0 + x1) // 2
    cy = (y0 + y1) // 2
    lw = max(8, int((x1 - x0) * 0.24))
    lh = max(14, int((y1 - y0) * 0.22))
    lx0, ly0, lx1, ly1 = cx - lw // 2, cy - lh // 2, cx + lw // 2, cy + lh // 2
    draw_c.rounded_rectangle([lx0, ly0, lx1, ly1], radius=max(2, int(4 * scale)), fill=(74, 78, 76, 62), outline=(42, 45, 44, 50), width=max(1, int(2 * scale)))
    draw_h.rounded_rectangle([lx0, ly0, lx1, ly1], radius=max(2, int(4 * scale)), fill=70, outline=45, width=max(1, int(2 * scale)))
    pad_x = max(2, int(round(4 * scale / x_squash)))
    draw_c.rectangle([lx0 + pad_x, cy - max(2, int(3 * scale)), lx1 - pad_x, cy + max(2, int(3 * scale))], fill=latch_rgba)
    draw_h.rectangle([lx0 + pad_x, cy - max(2, int(3 * scale)), lx1 - pad_x, cy + max(2, int(3 * scale))], fill=185)

    # 4 corner fasteners (aspect-compensated ellipses so they appear circular in 3D!)
    ro_x = max(5, int(round(12 * scale / x_squash)))
    ro_y = max(7, int(round(12 * scale)))
    for rx, ry in [(x0 + ro_x, y0 + ro_y), (x1 - ro_x, y0 + ro_y), (x0 + ro_x, y1 - ro_y), (x1 - ro_x, y1 - ro_y)]:
        draw_c.ellipse([rx - rivet_rx, ry - rivet_ry, rx + rivet_rx, ry + rivet_ry], fill=(95, 98, 95, 115), outline=(58, 60, 58, 60))
        draw_h.ellipse([rx - rivet_rx, ry - rivet_ry, rx + rivet_rx, ry + rivet_ry], fill=175)


def draw_leaf_crate_emblem(
    draw_c: ImageDraw.ImageDraw,
    draw_h: ImageDraw.ImageDraw,
    cx: int, cy: int, size_y: int,
    *,
    x_squash: float = 1.0,
    color: tuple[int, int, int, int] = (62, 72, 60, 44),
    accent: tuple[int, int, int, int] = (90, 116, 84, 44),
) -> None:
    """Draw 100% bilaterally symmetric leaf-and-crate emblem, pre-squashed horizontally by 1/x_squash for 1:1 3D proportions."""
    sy = float(size_y)
    sx = sy / max(0.2, x_squash)
    top_y = cy - int(0.02 * sy)
    mid_y = cy + int(0.18 * sy)
    bot_y = cy + int(0.46 * sy)
    hw = int(0.38 * sx)
    gap = max(1, int(round(0.035 * sx)))
    # Left & right crate facets
    draw_c.polygon([(cx - gap, mid_y), (cx - hw, top_y), (cx - hw, bot_y - int(0.16 * sy)), (cx - gap, bot_y)], fill=color)
    draw_c.polygon([(cx + gap, mid_y), (cx + hw, top_y), (cx + hw, bot_y - int(0.16 * sy)), (cx + gap, bot_y)], fill=color)
    # Center vertical leaf
    draw_c.polygon([
        (cx, cy - int(0.48 * sy)),
        (cx + int(0.11 * sx), cy - int(0.27 * sy)),
        (cx, cy - int(0.05 * sy)),
        (cx - int(0.11 * sx), cy - int(0.27 * sy)),
    ], fill=accent)
    # Left & right symmetric leaves
    draw_c.polygon([
        (cx - int(0.06 * sx), cy - int(0.03 * sy)),
        (cx - int(0.26 * sx), cy - int(0.12 * sy)),
        (cx - int(0.36 * sx), cy - int(0.31 * sy)),
        (cx - int(0.15 * sx), cy - int(0.22 * sy)),
    ], fill=color)
    draw_c.polygon([
        (cx + int(0.06 * sx), cy - int(0.03 * sy)),
        (cx + int(0.26 * sx), cy - int(0.12 * sy)),
        (cx + int(0.36 * sx), cy - int(0.31 * sy)),
        (cx + int(0.15 * sx), cy - int(0.22 * sy)),
    ], fill=color)


def draw_panel_wall(
    w: int, h: int,
    *,
    theme: str,
    bays: int,
    scale: float,
    x_squash: float = 1.0,
) -> tuple[Image.Image, Image.Image]:
    """Render an upright, 100% horizontally symmetric, physically aspect-compensated cylinder wall."""
    is_cargo = (theme == "cargo")
    hull = (216, 218, 214, 40) if is_cargo else (213, 215, 211, 40)
    hull_panel_alt = (206, 208, 204, 42) if is_cargo else (203, 205, 201, 42)
    seam_col = (74, 78, 75, 46)
    ring_col = (84, 87, 84, 78) if is_cargo else (68, 72, 68, 76)
    ring_hi = (118, 122, 118, 104) if is_cargo else (96, 100, 96, 98)
    ring_dark = (52, 55, 53, 62) if is_cargo else (46, 49, 46, 60)
    bolt_col = (152, 156, 152, 145)
    latch_col = (144, 148, 145, 140)
    sage_col = (95, 122, 88, 42) if is_cargo else (96, 120, 90, 40)
    orange_col = (201, 111, 50, 42)

    img = Image.new("RGBA", (w, h), hull)
    hmap = Image.new("L", (w, h), 128)
    dc = ImageDraw.Draw(img)
    dh = ImageDraw.Draw(hmap)

    # 1. Top & Bottom Structural End-Rings + Subtle Vertical AO Grime Gradient
    ring_h = max(24, int(round(h * 0.115)))
    for is_top in (True, False):
        ry0 = 0 if is_top else h - ring_h
        ry1 = ring_h if is_top else h
        dc.rectangle([0, ry0, w, ry1], fill=ring_col)
        dh.rectangle([0, ry0, w, ry1], fill=168)
        bevel_y = ry1 - max(4, int(6 * scale)) if is_top else ry0
        bevel_y2 = ry1 if is_top else ry0 + max(4, int(6 * scale))
        dc.rectangle([0, bevel_y, w, bevel_y2], fill=ring_hi)
        dh.rectangle([0, bevel_y, w, bevel_y2], fill=190)
        # Soft multi-step AO shading below/above structural ring
        for step_i, (shade, dy_s) in enumerate([(148, 4), (176, 8), (196, 13), (206, 19)]):
            dpx = max(2, int(round(dy_s * scale)))
            if is_top:
                y_a = ry1 + (0 if step_i == 0 else int(round([0, 4, 8, 13][step_i] * scale)))
                y_b = ry1 + dpx
            else:
                y_a = ry0 - dpx
                y_b = ry0 - (0 if step_i == 0 else int(round([0, 4, 8, 13][step_i] * scale)))
            dc.rectangle([0, y_a, w, y_b], fill=(shade, shade + 2, shade - 1, 41))
        dh.rectangle([0, ry1 if is_top else ry0 - max(4, int(6 * scale)), w, ry1 + max(4, int(6 * scale)) if is_top else ry0], fill=82)
        edge_y0 = 0 if is_top else h - max(4, int(5 * scale))
        edge_y1 = max(4, int(5 * scale)) if is_top else h
        dc.rectangle([0, edge_y0, w, edge_y1], fill=ring_dark)
        dh.rectangle([0, edge_y0, w, edge_y1], fill=105)

        # Aspect-compensated ribs & bolt pockets
        n_ribs = max(4, bays * 4)
        step = w / n_ribs
        rib_w = max(3, int(round(step * 0.24)))
        br_y = max(3, int(round(5.0 * scale)))
        br_x = max(2, int(round(br_y / x_squash)))
        for k in range(n_ribs):
            rcx = int(round((k + 0.5) * step))
            cy_r = (ry0 + ry1) // 2
            if is_cargo:
                dc.rectangle([rcx - rib_w // 2, ry0 + max(3, int(4 * scale)), rcx + rib_w // 2, ry1 - max(4, int(6 * scale))], fill=ring_dark)
                dh.rectangle([rcx - rib_w // 2, ry0 + max(3, int(4 * scale)), rcx + rib_w // 2, ry1 - max(4, int(6 * scale))], fill=112)
                if k % 2 == 0:
                    lw_x = max(3, int(round(8 * scale / x_squash)))
                    lh_y = max(6, int(round(10 * scale)))
                    dc.rectangle([rcx - lw_x, cy_r - lh_y, rcx + lw_x, cy_r + lh_y], fill=ring_hi, outline=ring_dark)
                    dh.rectangle([rcx - lw_x, cy_r - lh_y, rcx + lw_x, cy_r + lh_y], fill=215)
            else:
                dc.ellipse([rcx - br_x - 1, cy_r - br_y - 2, rcx + br_x + 1, cy_r + br_y + 2], fill=ring_dark)
                dc.ellipse([rcx - br_x, cy_r - br_y, rcx + br_x, cy_r + br_y], fill=bolt_col)
                dh.ellipse([rcx - br_x - 1, cy_r - br_y - 2, rcx + br_x + 1, cy_r + br_y + 2], fill=95)
                dh.ellipse([rcx - br_x, cy_r - br_y, rcx + br_x, cy_r + br_y], fill=200)
                if k % 2 == 1:
                    rw_x = max(1, int(round(3.0 * scale / x_squash)))
                    dc.rectangle([rcx - rw_x, ry0 + 2, rcx + rw_x, ry1 - 2], fill=ring_hi)
                    dh.rectangle([rcx - rw_x, ry0 + 2, rcx + rw_x, ry1 - 2], fill=210)

    # 2. Horizontal Provisions Accent Bands
    body_top = ring_h + max(6, int(8 * scale))
    body_bot = h - ring_h - max(6, int(8 * scale))
    body_h = body_bot - body_top
    if is_cargo:
        band_h = max(14, int(round(body_h * 0.115)))
        oy0 = body_top + int(body_h * 0.08)
        oy1 = oy0 + band_h
        gy1 = body_bot - int(body_h * 0.08)
        gy0 = gy1 - band_h
        trim = max(2, int(round(3 * scale)))
        for by0, by1, col in [(oy0, oy1, orange_col), (gy0, gy1, sage_col)]:
            dc.rectangle([0, by0, w, by1], fill=col)
            dc.rectangle([0, by0 - trim, w, by0], fill=seam_col)
            dc.rectangle([0, by1, w, by1 + trim], fill=seam_col)
            dh.rectangle([0, by0 - trim, w, by0], fill=96)
            dh.rectangle([0, by1, w, by1 + trim], fill=96)
    else:
        band_h = max(28, int(round(body_h * 0.28)))
        by0 = (body_top + body_bot - band_h) // 2
        by1 = by0 + band_h
        trim = max(2, int(round(3.5 * scale)))
        dc.rectangle([0, by0, w, by1], fill=sage_col)
        dc.rectangle([0, by0 - trim, w, by0], fill=(64, 70, 64, 52))
        dc.rectangle([0, by1, w, by1 + trim], fill=(64, 70, 64, 52))
        sub = max(3, int(round(5 * scale)))
        dc.line([(0, by0 + sub), (w, by0 + sub)], fill=(122, 146, 116, 40), width=max(1, int(scale)))
        dc.line([(0, by1 - sub), (w, by1 - sub)], fill=(72, 92, 68, 42), width=max(1, int(scale)))
        dh.rectangle([0, by0 - trim, w, by0], fill=92)
        dh.rectangle([0, by1, w, by1 + trim], fill=92)

    # 3. Vertical Panel Seams & Aspect-Compensated Rivet Rows
    bay_w = w / bays
    seam_w = max(2, int(round(3 * scale / max(1.0, x_squash * 0.6))))
    rr_y = max(2, int(round(2.8 * scale)))
    rr_x = max(1, int(round(rr_y / x_squash)))
    ro_x = max(4, int(round(10 * scale / x_squash)))
    for b in range(bays + 1):
        sx_pos = int(round(b * bay_w))
        x_a = max(0, sx_pos - seam_w // 2)
        x_b = min(w - 1, sx_pos + max(1, seam_w // 2))
        dc.rectangle([x_a, ring_h, x_b, h - ring_h], fill=seam_col)
        dh.rectangle([x_a, ring_h, x_b, h - ring_h], fill=72)
        n_riv = max(5, int(round(body_h / (44 * scale))))
        for ri in range(n_riv):
            ry = body_top + int(round((ri + 0.5) * body_h / n_riv))
            for rx in (sx_pos - ro_x, sx_pos + ro_x):
                if 2 <= rx <= w - 3:
                    dc.ellipse([rx - rr_x, ry - rr_y, rx + rr_x, ry + rr_y], fill=(116, 120, 116, 105))
                    dh.ellipse([rx - rr_x, ry - rr_y, rx + rr_x, ry + rr_y], fill=165)

    # 4. Per-Bay Centerpiece Details (strictly horizontally symmetric + physically aspect-compensated!)
    for b in range(bays):
        bx0 = int(round(b * bay_w))
        bx1 = int(round((b + 1) * bay_w))
        bcx = (bx0 + bx1) // 2
        bcy = (body_top + body_bot) // 2
        bw = bx1 - bx0

        if is_cargo:
            if bays == 1 or (b % 2 == 0):
                # Aspect-compensated geometric leaf-and-crate emblem (looks 1:1 square in 3D!)
                max_sy_from_bw = int(bw * 0.62 * x_squash)
                esize_y = min(int(body_h * 0.44), max_sy_from_bw)
                draw_leaf_crate_emblem(dc, dh, bcx, bcy, esize_y, x_squash=x_squash)
                # Aspect-compensated corner brackets around emblem
                bk_y = max(8, int(esize_y * 0.48))
                bk_x = max(6, int(round(bk_y * 1.12 / x_squash)))
                bl_y = max(5, int(esize_y * 0.14))
                bl_x = max(3, int(round(bl_y / x_squash)))
                lw = max(2, int(2 * scale))
                for dx_s in (-1, 1):
                    for dy_s in (-1, 1):
                        px = bcx + dx_s * bk_x
                        py = bcy + dy_s * bk_y
                        dc.line([(px, py), (px - dx_s * bl_x, py)], fill=(120, 124, 118, 44), width=lw)
                        dc.line([(px, py), (px, py - dy_s * bl_y)], fill=(120, 124, 118, 44), width=lw)
                # Subtle warm-orange handling bar above emblem
                tw = max(8, int(round(28 * scale / x_squash)))
                th = max(4, int(5 * scale))
                ty = body_top + int(body_h * 0.23)
                dc.rectangle([bcx - tw // 2, ty, bcx + tw // 2, ty + th], fill=orange_col)
            else:
                hh = int(body_h * 0.44)
                hw = min(int(bw * 0.64), max(24, int(round(hh * 0.85 / x_squash))))
                draw_recessed_hatch(
                    dc, dh,
                    bcx - hw // 2, bcy - hh // 2, bcx + hw // 2, bcy + hh // 2,
                    panel_rgba=hull_panel_alt, seam_rgba=seam_col, latch_rgba=latch_col,
                    corner_r=max(4, int(8 * scale)), rivet_rx=rr_x, rivet_ry=rr_y, scale=scale, x_squash=x_squash,
                )
        else:
            # Option 1 (ISS Logistics): alternate recessed cargo hatches & technical logistics panels
            is_hatch_bay = (bays == 1) or (b % 2 == 0)
            if is_hatch_bay:
                hh = int(body_h * 0.58)
                hw = min(int(bw * 0.64), max(28, int(round(hh * 0.92 / x_squash))))
                draw_recessed_hatch(
                    dc, dh,
                    bcx - hw // 2, bcy - hh // 2, bcx + hw // 2, bcy + hh // 2,
                    panel_rgba=hull_panel_alt, seam_rgba=seam_col, latch_rgba=latch_col,
                    corner_r=max(5, int(10 * scale)), rivet_rx=rr_x, rivet_ry=rr_y, scale=scale, x_squash=x_squash,
                )
                # Re-stripe sage band across hatch face + re-draw centered latch
                band_h = max(28, int(round(body_h * 0.28)))
                by0 = (body_top + body_bot - band_h) // 2
                by1 = by0 + band_h
                ins_x = max(3, int(round(5 * scale / x_squash)))
                dc.rectangle([bcx - hw // 2 + ins_x, by0, bcx + hw // 2 - ins_x, by1], fill=(92, 115, 86, 40))
                lw = max(8, int(hw * 0.24))
                lh = max(14, int(hh * 0.22))
                lx0, ly0, lx1, ly1 = bcx - lw // 2, bcy - lh // 2, bcx + lw // 2, bcy + lh // 2
                dc.rounded_rectangle([lx0, ly0, lx1, ly1], radius=max(2, int(4 * scale)), fill=(72, 76, 74, 64), outline=(42, 45, 44, 52), width=max(1, int(2 * scale)))
                pad_x = max(2, int(round(4 * scale / x_squash)))
                dc.rectangle([lx0 + pad_x, bcy - max(2, int(3 * scale)), lx1 - pad_x, bcy + max(2, int(3 * scale))], fill=latch_col)
            else:
                # Technical logistics panel bay: symmetric spec bars + circular pressure/umbilical port
                bar_w = int(bw * 0.56)
                bar_h = max(4, int(6 * scale))
                y_u = body_top + int(body_h * 0.18)
                y_l = body_bot - int(body_h * 0.18)
                dc.rectangle([bcx - bar_w // 2, y_u, bcx + bar_w // 2, y_u + bar_h], fill=(64, 70, 64, 44))
                dc.rectangle([bcx - int(bar_w * 0.34), y_u + bar_h + max(4, int(6 * scale)), bcx + int(bar_w * 0.34), y_u + 2 * bar_h + max(4, int(6 * scale))], fill=(104, 110, 104, 42))
                dc.rectangle([bcx - int(bar_w * 0.40), y_l - bar_h, bcx + int(bar_w * 0.40), y_l], fill=(64, 70, 64, 44))
                pr_y = max(10, int(body_h * 0.085))
                pr_x = max(6, int(round(pr_y / x_squash)))
                dc.rounded_rectangle([bcx - pr_x * 2, bcy - pr_y, bcx + pr_x * 2, bcy + pr_y], radius=max(3, int(5 * scale)), fill=(74, 84, 72, 54), outline=(48, 54, 48, 52), width=max(1, int(2 * scale)))
                dh.rounded_rectangle([bcx - pr_x * 2, bcy - pr_y, bcx + pr_x * 2, bcy + pr_y], radius=max(3, int(5 * scale)), fill=88, outline=55, width=max(1, int(2 * scale)))
                dc.ellipse([bcx - pr_x // 2, bcy - pr_y // 2, bcx + pr_x // 2, bcy + pr_y // 2], fill=bolt_col, outline=(52, 56, 52, 60))
                dh.ellipse([bcx - pr_x // 2, bcy - pr_y // 2, bcx + pr_x // 2, bcy + pr_y // 2], fill=185)

        # Subtle symmetric alignment hash ticks near top & bottom rings
        tick_y_top = ring_h + max(7, int(9 * scale))
        tick_y_bot = h - ring_h - max(13, int(16 * scale))
        tw = max(2, int(round(5 * scale / x_squash)))
        th = max(5, int(6 * scale))
        sp = max(4, tw * 2)
        for k in (-2, -1, 0, 1, 2):
            tx = bcx + k * sp
            dc.rectangle([tx - tw // 2, tick_y_top, tx + tw // 2, tick_y_top + th], fill=(82, 86, 82, 46))
            dc.rectangle([tx - tw // 2, tick_y_bot, tx + tw // 2, tick_y_bot + th], fill=(82, 86, 82, 46))

    grain = make_grain(w, h, seed=101 if not is_cargo else 202, amp=5, blur=0.8)
    img = apply_grain_rgb(img, grain, strength=0.85)
    return img, hmap


# ---------------------------------------------------------------------------
# 3. Inline 2048x2048 Atlas Builder (snackTin500 / 1500 / 4500)
# ---------------------------------------------------------------------------

def build_inline_textures(sx: float, sy: float, cap_geom: dict) -> None:
    W = 2048
    hmap_shared = Image.new("L", (W, W), 128)

    for theme, fname in [("logistics", "snacks-inline-logistics.png"), ("cargo", "snacks-inline-cargo.png")]:
        is_cargo = (theme == "cargo")
        bg = (212, 214, 210, 40) if not is_cargo else (216, 218, 214, 40)
        atlas = Image.new("RGBA", (W, W), bg)
        hmap = Image.new("L", (W, W), 128)
        dc = ImageDraw.Draw(atlas)
        dh = ImageDraw.Draw(hmap)

        # A. FL-T400_A (snackTin4500) — x=[1058, 2032], y=[16, 1000] (scale 3,1,3 -> x_squash=3.17, 4 bays = 8 around 360 deg!)
        w400, h400 = 974, 984
        im400, hm400 = draw_panel_wall(w400, h400, theme=theme, bays=4, scale=1.35, x_squash=3.17)
        atlas.paste(im400.resize((w400 + 24, h400 + 24)), (1058 - 12, 16 - 12))
        atlas.paste(im400, (1058, 16))
        hmap.paste(hm400.resize((w400 + 24, h400 + 24)), (1058 - 12, 16 - 12))
        hmap.paste(hm400, (1058, 16))

        # B. FL-T100_A (snackTin500) — x=[1062, 1404], y=[1033, 1375] (scale 1,1,1 -> x_squash=1.05, 1 bay = 6 around 360 deg!)
        w100, h100 = 342, 342
        im100, hm100 = draw_panel_wall(w100, h100, theme=theme, bays=1, scale=0.68, x_squash=1.05)
        atlas.paste(im100.resize((w100 + 18, h100 + 18)), (1062 - 9, 1033 - 9))
        atlas.paste(im100, (1062, 1033))
        hmap.paste(hm100.resize((w100 + 18, h100 + 18)), (1062 - 9, 1033 - 9))
        hmap.paste(hm100, (1062, 1033))

        # C. FL-T200_A (snackTin1500) — x=[1440, 2040], y=[1032, 1544] (ROTATED 90 deg, scale 2,1,2 -> x_squash=2.09, 2 bays = 8 around 360 deg!)
        im200_up, hm200_up = draw_panel_wall(512, 600, theme=theme, bays=2, scale=0.92, x_squash=2.09)
        im200 = im200_up.transpose(Image.Transpose.ROTATE_90)
        hm200 = hm200_up.transpose(Image.Transpose.ROTATE_90)
        atlas.paste(im200.resize((600 + 18, 512 + 18)), (1440 - 9, 1032 - 9))
        atlas.paste(im200, (1440, 1032))
        hmap.paste(hm200.resize((600 + 18, 512 + 18)), (1440 - 9, 1032 - 9))
        hmap.paste(hm200, (1440, 1032))

        # D. Shared Recessed Collar Ring (Island 1: x=[1065, 1407], y=[1408, 1544])
        collar_col = (72, 75, 72, 84) if is_cargo else (62, 66, 63, 84)
        collar_rib = (94, 98, 94, 108) if is_cargo else (84, 88, 85, 104)
        dc.rectangle([1052, 1396, 1420, 1556], fill=collar_col)
        dh.rectangle([1052, 1396, 1420, 1556], fill=118)
        for rx in range(1070, 1406, 28):
            dc.rectangle([rx, 1404, rx + 7, 1548], fill=collar_rib)
            dh.rectangle([rx, 1404, rx + 7, 1548], fill=162)
            dc.rectangle([rx + 7, 1404, rx + 10, 1548], fill=(42, 45, 43, 54))
            dh.rectangle([rx + 7, 1404, rx + 10, 1548], fill=88)

        # E. Shared Bolted Flange Arc & Top/Bottom Bulkheads — STRICTLY CLIPPED TO y >= 1564 so ZERO pixels bleed into FL-T200_A!
        cap_layer = Image.new("RGBA", (1024, 484), (206, 208, 204, 40) if not is_cargo else (210, 212, 208, 40))
        cap_h = Image.new("L", (1024, 484), 132)
        cap_ring = (78, 82, 79, 86) if not is_cargo else (88, 91, 88, 86)

        # Draw EACH pie wedge on its own sector-masked layer using IDENTICAL pixel radii & exact wedge mid-angle!
        # Guarantees 100% seamless concentric rings & radial seams across all 60-deg wedge boundaries on 500/1500/4500!
        r_dome = cap_geom["r_dome"]
        for wd in cap_geom["wedges"]:
            ax, ay = wd["apex"]
            lx, ly = ax - 1024.0, ay - 1564.0
            mid_ang, lo_ang, hi_ang = wd["mid"], wd["lo"], wd["hi"]
            w_col = Image.new("RGBA", (1024, 484), (0, 0, 0, 0))
            w_h = Image.new("L", (1024, 484), 132)
            w_mask = Image.new("L", (1024, 484), 0)
            wdc = ImageDraw.Draw(w_col)
            wdh = ImageDraw.Draw(w_h)
            wdm = ImageDraw.Draw(w_mask)

            # Pie sector mask padded by +4 deg & +20 px radius for clean mipmap bleed, strictly non-overlapping with the other wedge!
            r_pad = r_dome + 22.0
            a_lo_rad = math.radians(lo_ang - 4.0)
            a_hi_rad = math.radians(hi_ang + 4.0)
            poly_pts = [(lx, ly)]
            for step_k in range(25):
                ar = a_lo_rad + (a_hi_rad - a_lo_rad) * step_k / 24.0
                poly_pts.append((lx + r_pad * math.cos(ar), ly + r_pad * math.sin(ar)))
            wdm.polygon(poly_pts, fill=255)

            # Base matte bulkhead fill inside wedge
            wdc.polygon(poly_pts, fill=(206, 208, 204, 40) if not is_cargo else (210, 212, 208, 40))

            # Identical concentric rings (using exact r_dome on BOTH wedges!)
            ring_specs = [
                (0.97, cap_ring, 165, 16),
                (0.89, (140, 144, 140, 58), 102, 4),
                (0.62, (132, 136, 132, 52), 96, 4),
                (0.32, (118, 122, 118, 56), 92, 5),
                (0.16, cap_ring, 165, 9),
            ]
            for frac, col, hv, wline in ring_specs:
                rad = r_dome * frac
                bbox = [lx - rad, ly - rad, lx + rad, ly + rad]
                wdc.ellipse(bbox, outline=col, width=wline)
                wdh.ellipse(bbox, outline=hv, width=wline)

            # Center hub cap disc
            rhub = r_dome * 0.12
            wdc.ellipse([lx - rhub, ly - rhub, lx + rhub, ly + rhub], fill=(176, 180, 176, 52))
            wdh.ellipse([lx - rhub, ly - rhub, lx + rhub, ly + rhub], fill=142)

            # Radial panel seams at exact symmetric 15-deg offsets across the 90-deg quadrant (24 uniform ribs around 360 deg!)
            for off_deg in (-45.0, -30.0, -15.0, 0.0, 15.0, 30.0, 45.0):
                ar = math.radians(mid_ang + off_deg)
                r0 = r_dome * (0.17 if (abs(off_deg) % 30.0 == 0.0) else 0.32)
                r1 = r_dome * 0.94
                p1 = (lx + r0 * math.cos(ar), ly + r0 * math.sin(ar))
                p2 = (lx + r1 * math.cos(ar), ly + r1 * math.sin(ar))
                wdc.line([p1, p2], fill=(122, 126, 122, 48), width=3)
                wdh.line([p1, p2], fill=95, width=4)

            cap_layer.paste(w_col, (0, 0), w_mask)
            cap_h.paste(w_h, (0, 0), w_mask)

        # Outer bolted flange ring: rasterize the EXACT .mu UV triangles (dilated 14 px for zero corner bleed!)
        fl_mask = Image.new("L", (1024, 484), 0)
        fmd = ImageDraw.Draw(fl_mask)
        for tri in cap_geom["flange_tris"]:
            fmd.polygon([(pt[0] - 1024.0, pt[1] - 1564.0) for pt in tri], fill=255)
        # Dilate flange mask generously so mipmaps & UV edges NEVER expose white bulkhead background!
        for _ in range(4):
            fl_mask = fl_mask.filter(ImageFilter.MaxFilter(7))

        fl_col = Image.new("RGBA", (1024, 484), cap_ring)
        fl_h = Image.new("L", (1024, 484), 172)
        flc = ImageDraw.Draw(fl_col)
        flh = ImageDraw.Draw(fl_h)

        # Draw crisp concentric inner/outer flange bevels & dead-center bolts using exact fitted flange circle!
        fcx, fcy, frad, f_lo, f_hi = cap_geom["flange_arc"]
        flx, fly = fcx - 1024.0, fcy - 1564.0
        for dr, col, hv, lw in [
            (-26, (52, 56, 53, 66), 115, 6),
            (+26, (108, 112, 108, 102), 196, 5),
        ]:
            rr = frad + dr
            flc.ellipse([flx - rr, fly - rr, flx + rr, fly + rr], outline=col, width=lw)
            flh.ellipse([flx - rr, fly - rr, flx + rr, fly + rr], outline=hv, width=lw)
        # 6 evenly spaced bolts across the 60-deg flange arc (36 bolts evenly around 360 deg!)
        n_bolts = 6
        span = f_hi - f_lo
        for k in range(n_bolts):
            ang = math.radians(f_lo + (k + 0.5) * span / n_bolts)
            bx = flx + frad * math.cos(ang)
            by = fly + frad * math.sin(ang)
            flc.ellipse([bx - 10, by - 10, bx + 10, by + 10], fill=(46, 49, 47, 64))
            flc.ellipse([bx - 6, by - 6, bx + 6, by + 6], fill=(158, 162, 158, 145))
            flh.ellipse([bx - 10, by - 10, bx + 10, by + 10], fill=105)
            flh.ellipse([bx - 6, by - 6, bx + 6, by + 6], fill=210)

        cap_layer.paste(fl_col, (0, 0), fl_mask)
        cap_h.paste(fl_h, (0, 0), fl_mask)

        g_cap = make_grain(1024, 484, seed=303 if not is_cargo else 404, amp=4, blur=0.8)
        cap_layer = apply_grain_rgb(cap_layer, g_cap, 0.8)
        atlas.paste(cap_layer, (1024, 1564))
        hmap.paste(cap_h, (1024, 1564))

        out_path = TEX_OUT / fname
        atlas.save(out_path, format="PNG", optimize=True)
        print_tex_stats(out_path, atlas)
        nrm_rgb = height_to_normal_rgb(hmap, strength=2.8, sx=sx, sy=sy)
        nrm_path = TEX_OUT / f"snacks-inline-{theme}_NRM.png"
        nrm_rgb.save(nrm_path, format="PNG", optimize=True)
        print(f"[OUT] {nrm_path.name} ({nrm_rgb.size}, mode={nrm_rgb.mode})")


# ---------------------------------------------------------------------------
# 4. Radial 1024x1024 Atlas Builder (radialSnackTin on restock-fueltank-rcs-radial-2)
# ---------------------------------------------------------------------------

def unpack_restock_dds_normal_to_rgb(dds_path: Path, size: tuple[int, int]) -> Image.Image:
    im = Image.open(dds_path).convert("RGBA").transpose(Image.Transpose.FLIP_TOP_BOTTOM).resize(size, Image.Resampling.BILINEAR)
    w, h = im.size
    px = im.load()
    out = bytearray(w * h * 3)
    idx = 0
    for y in range(h):
        for x in range(w):
            _, g, _, a = px[x, y]
            nx = (a - 128.0) / 127.5
            ny = (g - 128.0) / 127.5
            nz = math.sqrt(max(0.0, 1.0 - min(1.0, nx * nx + ny * ny)))
            out[idx] = a
            out[idx + 1] = g
            out[idx + 2] = max(128, min(255, int(round(nz * 127.5 + 127.5))))
            idx += 3
    return Image.frombytes("RGB", (w, h), bytes(out))


def build_radial_textures(front_u: float, u_dir: int, sx: float, sy: float) -> None:
    W = 1024
    base_nrm_rgb = unpack_restock_dds_normal_to_rgb(
        GD / "ReStock/Assets/FuelTank/restock-rcs-tank-1-n.dds", (W, W)
    )
    font_big = ImageFont.truetype(FONT_NARROW, 21)
    font_med = ImageFont.truetype(FONT_NARROW, 15)
    font_sm = ImageFont.truetype(FONT_BOLD, 12)

    bx0, by0, bx1, by1 = 10, 688, 516, 1016
    front_x = int(round(front_u * W))

    for theme, fname in [("logistics", "snacks-radial-logistics.png"), ("cargo", "snacks-radial-cargo.png")]:
        body_hmap = Image.new("L", (W, W), 128)
        dh = ImageDraw.Draw(body_hmap)
        is_cargo = (theme == "cargo")
        hull = (216, 218, 214, 40) if is_cargo else (213, 215, 211, 40)
        cap_col = (88, 91, 88, 76) if is_cargo else (70, 74, 70, 74)
        cap_hi = (118, 122, 118, 98) if is_cargo else (98, 102, 98, 96)
        strap_col = (142, 146, 144, 138) if is_cargo else (72, 76, 78, 126)
        strap_hi = (176, 180, 178, 165) if is_cargo else (106, 110, 112, 148)
        bracket_col = (76, 79, 78, 92) if is_cargo else (64, 68, 70, 95)
        seam_col = (74, 78, 75, 48)
        sage_col = (95, 122, 88, 42) if is_cargo else (96, 120, 90, 40)
        orange_col = (201, 111, 50, 42)

        img = Image.new("RGBA", (W, W), (45, 48, 46, 40))
        dc = ImageDraw.Draw(img)

        # 1. Cylinder Body (clean smooth hull + soft AO only right at top/bottom strap collars)
        dc.rectangle([bx0, by0, bx1, by1], fill=hull)
        dc.rectangle([bx0, by0, bx1, by0 + 22], fill=(172, 174, 170, 44))
        dc.rectangle([bx0, by0 + 22, bx1, by0 + 30], fill=(196, 198, 194, 41))
        dc.rectangle([bx0, by1 - 22, bx1, by1], fill=(172, 174, 170, 44))
        dc.rectangle([bx0, by1 - 30, bx1, by1 - 22], fill=(196, 198, 194, 41))

        if is_cargo:
            dc.rectangle([bx0, 754, bx1, 778], fill=orange_col)
            dc.rectangle([bx0, 752, bx1, 754], fill=seam_col)
            dc.rectangle([bx0, 778, bx1, 780], fill=seam_col)
            dc.rectangle([bx0, 924, bx1, 950], fill=sage_col)
            dc.rectangle([bx0, 922, bx1, 924], fill=seam_col)
            dc.rectangle([bx0, 950, bx1, 952], fill=seam_col)
            for sy_g in (752, 778, 922, 950):
                dh.rectangle([bx0, sy_g, bx1, sy_g + 2], fill=98)
        else:
            dc.rectangle([bx0, 846, bx1, 908], fill=sage_col)
            dc.rectangle([bx0, 843, bx1, 846], fill=(64, 70, 64, 52))
            dc.rectangle([bx0, 908, bx1, 911], fill=(64, 70, 64, 52))
            dh.rectangle([bx0, 843, bx1, 846], fill=95)
            dh.rectangle([bx0, 908, bx1, 911], fill=95)

        # 4 vertical panel seams cleanly framing the front face (bay width ~123 px, plenty of margin for stencils!)
        body_span = 511 - 18
        for k in range(4):
            vx = int(round(18 + ((front_x - 18 + (k + 0.5) * body_span / 4.0) % body_span)))
            dc.rectangle([vx - 1, by0, vx + 1, by1], fill=seam_col)
            dh.rectangle([vx - 1, by0, vx + 1, by1], fill=82)

        # Front-face (+Z outward!) clean graphics & crisp stencil text strictly inside the 123px front bay
        patch_w, patch_h = 114, 180
        patch = Image.new("RGBA", (patch_w, patch_h), (0, 0, 0, 0))
        pd = ImageDraw.Draw(patch)
        if is_cargo:
            draw_leaf_crate_emblem(pd, ImageDraw.Draw(Image.new("L", (patch_w, patch_h), 128)), patch_w // 2, 54, 64, x_squash=1.0)
            pd.text((patch_w // 2, 108), "PROVISIONS", fill=(58, 64, 56, 255), font=font_med, anchor="mm")
            pd.text((patch_w // 2, 152), "S-150R", fill=(232, 234, 228, 255), font=font_sm, anchor="mm")
        else:
            pd.text((patch_w // 2, 28), "PROVISIONS", fill=(50, 54, 50, 255), font=font_big, anchor="mm")
            pd.text((patch_w // 2, 50), "DRY RATIONS", fill=(76, 80, 76, 255), font=font_med, anchor="mm")
            pd.text((patch_w // 2, 105), "S-150R", fill=(232, 234, 228, 255), font=font_med, anchor="mm")
        if u_dir < 0:
            patch = patch.transpose(Image.Transpose.FLIP_LEFT_RIGHT)
        px_dest = front_x - patch_w // 2
        py_dest = 772 if not is_cargo else 784
        sub = img.crop((px_dest, py_dest, px_dest + patch_w, py_dest + patch_h))
        sub_rgb = Image.alpha_composite(sub.convert("RGBA"), patch)
        r_s, g_s, b_s, _ = sub_rgb.split()
        _, _, _, a_orig = sub.split()
        img.paste(Image.merge("RGBA", (r_s, g_s, b_s, a_orig)), (px_dest, py_dest))

        # 2. Domed Endcap Circle
        dc.ellipse([160, 426, 450, 716], fill=cap_col)
        dc.ellipse([195, 461, 415, 681], outline=cap_hi, width=6)
        dc.ellipse([245, 511, 365, 631], outline=(52, 55, 53, 62), width=4)
        dc.ellipse([282, 548, 328, 594], fill=cap_hi, outline=(46, 49, 47, 68), width=3)
        for k in range(12):
            ang = math.radians(k * 30)
            rx = int(305 + 108 * math.cos(ang))
            ry = int(571 + 108 * math.sin(ang))
            dc.ellipse([rx - 4, ry - 4, rx + 4, ry + 4], fill=(154, 158, 154, 142), outline=(44, 47, 45, 64))

        # 3. Rear Mounting Bracket & Saddle
        dc.rectangle([514, 688, 820, 906], fill=bracket_col)
        dc.rectangle([520, 790, 715, 895], outline=(108, 112, 114, 118), width=3)
        dc.rectangle([718, 790, 804, 895], outline=(108, 112, 114, 118), width=3)
        for bx in range(540, 795, 42):
            dc.ellipse([bx - 4, 842 - 4, bx + 4, 842 + 4], fill=(145, 149, 147, 145))

        # 4. Twin Circumferential Straps
        dc.rectangle([516, 904, 878, 1014], fill=strap_col)
        dc.rectangle([516, 906, 878, 916], fill=strap_hi)
        dc.rectangle([516, 998, 878, 1008], fill=strap_hi)
        dc.rectangle([516, 952, 878, 960], fill=(48, 51, 52, 88))

        grain = make_grain(W, W, seed=505 if not is_cargo else 606, amp=4, blur=0.7)
        img = apply_grain_rgb(img, grain, strength=0.8)

        out_path = TEX_OUT / fname
        img.save(out_path, format="PNG", optimize=True)
        print_tex_stats(out_path, img)

        custom_body_nrm = height_to_normal_rgb(body_hmap, strength=2.2, sx=sx, sy=sy)
        merged_nrm = base_nrm_rgb.copy()
        bp = merged_nrm.load()
        cp = custom_body_nrm.load()
        for y in range(695, 1010):
            for x in range(18, 512):
                r0, g0, _ = bp[x, y]
                r1, g1, _ = cp[x, y]
                nx = (r0 - 128.0) / 127.5 + (r1 - 128.0) / 127.5
                ny = (g0 - 128.0) / 127.5 + (g1 - 128.0) / 127.5
                nz = 1.0
                inv = 1.0 / math.sqrt(nx * nx + ny * ny + nz * nz)
                bp[x, y] = (
                    max(0, min(255, int(round(nx * inv * 127.5 + 127.5)))),
                    max(0, min(255, int(round(ny * inv * 127.5 + 127.5)))),
                    max(0, min(255, int(round(nz * inv * 127.5 + 127.5)))),
                )
        rnrm_path = TEX_OUT / f"snacks-radial-{theme}_NRM.png"
        merged_nrm.save(rnrm_path, format="PNG", optimize=True)
        print(f"[OUT] {rnrm_path.name} ({merged_nrm.size}, mode={merged_nrm.mode})")


def print_tex_stats(path: Path, img: Image.Image) -> None:
    ah = img.convert("RGBA").histogram()[768:1024]
    n = img.width * img.height
    mean = sum(i * c for i, c in enumerate(ah)) / n
    def pct(q):
        acc = 0
        for i, c in enumerate(ah):
            acc += c
            if acc >= n * q / 100.0:
                return i
        return 255
    print(f"[OUT] {path.name} ({img.size}) | Alpha p10={pct(10)} med={pct(50)} mean={mean:.1f} p90={pct(90)} max={max(i for i, c in enumerate(ah) if c)}")


# ---------------------------------------------------------------------------
# 5. True 3D Software Rasterizer for Exact .mu UV & Orientation Verification
# ---------------------------------------------------------------------------

def render_mu_turntable(
    mu_rel: str,
    tex_path: Path,
    scale_xyz: tuple[float, float, float],
    yaw_deg: float,
    pitch_deg: float,
    out_w: int = 280,
    out_h: int = 320,
) -> Image.Image:
    meshes = parse_mu_full_uvs(GD / mu_rel)
    tex = Image.open(tex_path).convert("RGBA")
    tw, th = tex.size
    tpx = tex.load()

    all_v = []
    for _, wv, _, _, _ in meshes:
        all_v.extend(wv)
    xs = [v[0] for v in all_v]; ys = [v[1] for v in all_v]; zs = [v[2] for v in all_v]
    cx, cy, cz = 0.5 * (min(xs) + max(xs)), 0.5 * (min(ys) + max(ys)), 0.5 * (min(zs) + max(zs))
    sx, sy, sz = scale_xyz

    cyaw, syaw = math.cos(math.radians(yaw_deg)), math.sin(math.radians(yaw_deg))
    cpit, spit = math.cos(math.radians(pitch_deg)), math.sin(math.radians(pitch_deg))

    def xform(v):
        x = (v[0] - cx) * sx
        y = (v[1] - cy) * sy
        z = (v[2] - cz) * sz
        x1 = x * cyaw + z * syaw
        z1 = -x * syaw + z * cyaw
        y2 = y * cpit - z1 * spit
        z2 = y * spit + z1 * cpit
        return (-x1, y2, z2)

    tv_all = [xform(v) for v in all_v]
    max_r = max(max(abs(v[0]), abs(v[1])) for v in tv_all) * 1.18
    pix_scale = min(out_w, out_h) * 0.46 / max(1e-6, max_r)

    bg = (43, 46, 48)
    buf = [bg] * (out_w * out_h)
    zbuf = [-1e9] * (out_w * out_h)

    l1 = (0.48, 0.62, 0.62)
    l1n = math.sqrt(sum(c * c for c in l1))
    l1 = tuple(c / l1n for c in l1)
    l2 = (-0.55, 0.25, 0.40)
    l2n = math.sqrt(sum(c * c for c in l2))
    l2 = tuple(c / l2n for c in l2)

    for _, wv, uvs, _, tris in meshes:
        tv = [xform(v) for v in wv]
        for ti in range(0, len(tris), 3):
            i0, i1, i2 = tris[ti], tris[ti + 1], tris[ti + 2]
            p0, p1, p2 = tv[i0], tv[i1], tv[i2]
            e1 = (p1[0] - p0[0], p1[1] - p0[1], p1[2] - p0[2])
            e2 = (p2[0] - p0[0], p2[1] - p0[1], p2[2] - p0[2])
            nx = e1[1] * e2[2] - e1[2] * e2[1]
            ny = e1[2] * e2[0] - e1[0] * e2[2]
            nz = e1[0] * e2[1] - e1[1] * e2[0]
            ln = math.sqrt(nx * nx + ny * ny + nz * nz)
            if ln < 1e-9:
                continue
            nx /= ln; ny /= ln; nz /= ln
            if nz < 0:
                nx, ny, nz = -nx, -ny, -nz
            diff_l = 0.30 + 0.62 * max(0.0, nx * l1[0] + ny * l1[1] + nz * l1[2]) + 0.16 * max(0.0, nx * l2[0] + ny * l2[1] + nz * l2[2])

            s0 = (out_w * 0.5 + p0[0] * pix_scale, out_h * 0.5 - p0[1] * pix_scale, p0[2])
            s1 = (out_w * 0.5 + p1[0] * pix_scale, out_h * 0.5 - p1[1] * pix_scale, p1[2])
            s2 = (out_w * 0.5 + p2[0] * pix_scale, out_h * 0.5 - p2[1] * pix_scale, p2[2])

            u0, v0 = uvs[2 * i0], uvs[2 * i0 + 1]
            u1, v1 = uvs[2 * i1], uvs[2 * i1 + 1]
            u2, v2 = uvs[2 * i2], uvs[2 * i2 + 1]

            minx = max(0, int(math.floor(min(s0[0], s1[0], s2[0]))))
            maxx = min(out_w - 1, int(math.ceil(max(s0[0], s1[0], s2[0]))))
            miny = max(0, int(math.floor(min(s0[1], s1[1], s2[1]))))
            maxy = min(out_h - 1, int(math.ceil(max(s0[1], s1[1], s2[1]))))

            denom = (s1[1] - s2[1]) * (s0[0] - s2[0]) + (s2[0] - s1[0]) * (s0[1] - s2[1])
            if abs(denom) < 1e-6:
                continue
            inv_d = 1.0 / denom
            for py in range(miny, maxy + 1):
                for px in range(minx, maxx + 1):
                    w0 = ((s1[1] - s2[1]) * (px - s2[0]) + (s2[0] - s1[0]) * (py - s2[1])) * inv_d
                    w1 = ((s2[1] - s0[1]) * (px - s2[0]) + (s0[0] - s2[0]) * (py - s2[1])) * inv_d
                    w2 = 1.0 - w0 - w1
                    if w0 >= -1e-4 and w1 >= -1e-4 and w2 >= -1e-4:
                        zz = w0 * s0[2] + w1 * s1[2] + w2 * s2[2]
                        idx = py * out_w + px
                        if zz > zbuf[idx]:
                            zbuf[idx] = zz
                            uu = w0 * u0 + w1 * u1 + w2 * u2
                            vv = w0 * v0 + w1 * v1 + w2 * v2
                            tx = max(0, min(tw - 1, int(uu * tw)))
                            ty = max(0, min(th - 1, int((1.0 - vv) * th)))
                            tr, tg, tb, ta = tpx[tx, ty]
                            spec = (ta / 255.0) * 0.25 * (max(0.0, nz) ** 6)
                            buf[idx] = (
                                min(255, int(tr * diff_l + 255 * spec)),
                                min(255, int(tg * diff_l + 255 * spec)),
                                min(255, int(tb * diff_l + 255 * spec)),
                            )

    out = Image.new("RGB", (out_w, out_h))
    out.putdata(buf)
    return out


def build_3d_previews() -> None:
    font_lbl = ImageFont.truetype(FONT_BOLD, 16)
    for theme, inl_name, rad_name, out_name in [
        ("ISS Logistics (Option 1 — Default)", "snacks-inline-logistics.png", "snacks-radial-logistics.png", "preview_3d_logistics.png"),
        ("HTV / Dragon Cargo (Option 4)", "snacks-inline-cargo.png", "snacks-radial-cargo.png", "preview_3d_cargo.png"),
    ]:
        sheet = Image.new("RGB", (1480, 420), (43, 46, 48))
        draw = ImageDraw.Draw(sheet)
        draw.text((24, 14), f"3D .mu UV Verification — {theme}", fill=(225, 228, 224), font=font_lbl)
        views = [
            ("snackTin500 (1.25m)", "WildBlueIndustries/Snacks/Parts/Payload/FL-T100_A.mu", TEX_OUT / inl_name, (1, 1, 1), 25, 22),
            ("snackTin1500 (2.5m)", "WildBlueIndustries/Snacks/Parts/Payload/FL-T200_A.mu", TEX_OUT / inl_name, (2, 1, 2), 25, 22),
            ("snackTin4500 (3.75m)", "WildBlueIndustries/Snacks/Parts/Payload/FL-T400_A.mu", TEX_OUT / inl_name, (3, 1, 3), 25, 22),
            ("radialSnackTin (Front +Z)", "ReStock/Assets/FuelTank/restock-fueltank-rcs-radial-2.mu", TEX_OUT / rad_name, (1, 1, 1), 0, 10),
            ("radialSnackTin (3/4 Bracket)", "ReStock/Assets/FuelTank/restock-fueltank-rcs-radial-2.mu", TEX_OUT / rad_name, (1, 1, 1), 52, 18),
        ]
        for idx, (lbl, mu, tex, sc, yaw, pit) in enumerate(views):
            x0 = 16 + idx * 290
            tile = render_mu_turntable(mu, tex, sc, yaw, pit, 280, 320)
            sheet.paste(tile, (x0, 52))
            draw.text((x0 + 140, 386), lbl, fill=(195, 200, 195), font=font_lbl, anchor="mm")
        out_p = PREVIEW_OUT / out_name
        sheet.save(out_p, format="PNG", optimize=True)
        print(f"[PREVIEW] {out_p}")


def build_endcap_preview() -> None:
    """Render top-down (+86 deg) and bottom-up (-86 deg) views of all 3 inline tins for both variants."""
    font_lbl = ImageFont.truetype(FONT_BOLD, 15)
    sheet = Image.new("RGB", (1120, 740), (43, 46, 48))
    draw = ImageDraw.Draw(sheet)
    draw.text((20, 12), "3D .mu Endcap Verification — Top-Down (+Y) & Bottom-Up (-Y) Alignment", fill=(225, 228, 224), font=font_lbl)
    rows = [
        ("ISS Logistics — Top (+Y)", "snacks-inline-logistics.png", 86),
        ("ISS Logistics — Bottom (-Y)", "snacks-inline-logistics.png", -86),
        ("HTV Cargo — Top (+Y)", "snacks-inline-cargo.png", 86),
    ]
    parts = [
        ("snackTin500 (1.25m)", "WildBlueIndustries/Snacks/Parts/Payload/FL-T100_A.mu", (1, 1, 1)),
        ("snackTin1500 (2.5m)", "WildBlueIndustries/Snacks/Parts/Payload/FL-T200_A.mu", (2, 1, 2)),
        ("snackTin4500 (3.75m)", "WildBlueIndustries/Snacks/Parts/Payload/FL-T400_A.mu", (3, 1, 3)),
    ]
    # 2x3 grid: Row 0 = Top-Down (Logistics), Row 1 = Bottom-Up (Logistics), plus Cargo Top on right col?
    # Better: 2 rows x 3 cols (Top-Down Logistics + Bottom-Up Logistics, and Top-Down Cargo in 3rd row? 3x3 compact!)
    sheet = Image.new("RGB", (980, 960), (43, 46, 48))
    draw = ImageDraw.Draw(sheet)
    draw.text((20, 12), "3D .mu Endcap Alignment — Top (+Y) & Bottom (-Y) on All 3 Inline Tins", fill=(225, 228, 224), font=font_lbl)
    for r_i, (r_lbl, tex_name, pitch) in enumerate(rows):
        y0 = 46 + r_i * 300
        draw.text((20, y0), r_lbl, fill=(190, 210, 186), font=font_lbl)
        for c_i, (p_lbl, mu_rel, sc) in enumerate(parts):
            x0 = 20 + c_i * 315
            tile = render_mu_turntable(mu_rel, TEX_OUT / tex_name, sc, 15, pitch, 260, 250)
            sheet.paste(tile, (x0, y0 + 22))
            if r_i == 0:
                draw.text((x0 + 130, y0 + 276), p_lbl, fill=(195, 200, 195), font=font_lbl, anchor="mm")
    out_p = PREVIEW_OUT / "preview_3d_endcaps.png"
    sheet.save(out_p, format="PNG", optimize=True)
    print(f"[PREVIEW] {out_p}")


def main() -> None:
    front_u, u_dir = calibrate_radial_front_uv()
    cap_geom = calibrate_inline_bulkhead_geometry()
    sx, sy = calibrate_normal_polarity()
    build_inline_textures(sx, sy, cap_geom)
    build_radial_textures(front_u, u_dir, sx, sy)
    build_3d_previews()
    build_endcap_preview()


if __name__ == "__main__":
    main()
