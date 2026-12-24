"""ALR-50 surface-detail atlas: UV layout plus painted panel seams, fasteners, TPS tiles and stencils.

tex/alr50_detail.png  R = paint mask (stencils, pinstripes), G = height (0.5 = flush), B = panel tone (0.5 = nominal).
All drawing is in metres on named regions, so every marking lives in UV space: no decal geometry.
Hull sectors are 30 deg wide: SECTOR_BAY sits on active legs, SECTOR_TEXT / SECTOR_PLAIN fill the rest, so one
atlas serves the 3-, 4- and 6-leg shells.
"""

from __future__ import annotations

from dataclasses import dataclass
import math
from pathlib import Path
import subprocess

import bpy
import numpy as np

import kinematics as K

HERE = Path(__file__).resolve().parent
TEX = HERE / "tex"
ATLAS = TEX / "alr50_detail.png"
SIZE = 4096
HEIGHT_M = 0.008  # metres of relief across the full G range
FONT = "/usr/share/fonts/truetype/roboto/unhinted/RobotoCondensed-Bold.ttf"
FFMPEG = "/usr/bin/ffmpeg"
UV_NAME = "Detail"
TEXT_AZ = (150.0, 210.0, 330.0)  # sectors with the lower service hatch
DESIGNATION_AZ = 330.0  # the single "ALR-50" on the whole part sits in this sector's upper band
SECTOR_W = K.R_TANK * math.radians(30.0)
HALF = SECTOR_W / 2


@dataclass(frozen=True)
class Region:
    """Atlas rectangle: pixel origin (bottom-left), metre origin and extent, pixels per metre."""

    x: int
    y: int
    u0: float
    v0: float
    w: float
    h: float
    ppm: float

    def px(self, u: float, v: float) -> tuple[float, float]:
        return self.x + (u - self.u0) * self.ppm, self.y + (v - self.v0) * self.ppm

    def uv(self, u: float, v: float) -> tuple[float, float]:
        x, y = self.px(u, v)
        return x / SIZE, y / SIZE


REGIONS = {
    "bay": Region(0, 0, -HALF, K.Z_AFT, SECTOR_W, K.H_TANK, 500.0),
    "text": Region(666, 0, -HALF, K.Z_AFT, SECTOR_W, K.H_TANK, 500.0),
    "plain": Region(1332, 0, -HALF, K.Z_AFT, SECTOR_W, K.H_TANK, 500.0),
    "outer": Region(2000, 0, -0.54, 0.0, 1.08, 4.30, 500.0),
    "side_p": Region(2550, 0, -0.74, 0.0, 0.88, 4.30, 500.0),
    # side_p stores u = -n so both cheeks read un-mirrored from outside
    "side_n": Region(3000, 0, -0.14, 0.0, 0.88, 4.30, 500.0),
    "inner": Region(3450, 0, -0.54, -4.30, 1.08, 4.30, 500.0),
    "bulkhead": Region(0, 2490, -2.46, -2.46, 4.92, 4.92, 300.0),
    "door": Region(1500, 2490, -0.34, K.POCKET_Z0 - 0.02, 0.68, K.POCKET_Z1 - K.POCKET_Z0 + 0.04, 500.0),
    "neutral": Region(2100, 2300, 0.0, 0.0, 3.8, 3.4, 500.0),
}


# --- UV assignment --------------------------------------------------------------------------------
def _hull_uv(co, normal, az_hint: float, legs: tuple[int, ...]) -> tuple[float, float]:
    sector = round(az_hint / 30.0) * 30
    name = "bay" if sector % 360 in legs else "text" if float(sector % 360) in TEXT_AZ else "plain"
    if name == "text" and co.z > 1.955 and sector % 360 != DESIGNATION_AZ:
        name = "plain"
    rel = (math.degrees(math.atan2(co.y, co.x)) - sector + 180.0) % 360.0 - 180.0
    return REGIONS[name].uv(K.R_TANK * math.radians(rel), co.z)


def assign_uv(mesh: bpy.types.Mesh, kind: str, legs: tuple[int, ...] = ()) -> None:
    """Metre-true projection of every polygon into its atlas region."""
    layer = mesh.uv_layers.new(name=UV_NAME)
    verts = mesh.vertices
    neutral = REGIONS["neutral"]
    for poly in mesh.polygons:
        c, nrm = poly.center, poly.normal
        for li in poly.loop_indices:
            co = verts[mesh.loops[li].vertex_index].co
            uv = neutral.uv(1.9 + 0.3 * co.x, 1.7 + 0.3 * co.z)
            if kind == "shell":
                proud = max(math.hypot(verts[i].co.x, verts[i].co.y) for i in poly.vertices) > K.R_TANK + 0.004
                radial = (nrm.x * c.x + nrm.y * c.y) / max(1e-6, math.hypot(c.x, c.y))
                if radial > 0.5 and not proud:
                    uv = _hull_uv(co, nrm, math.degrees(math.atan2(c.y, c.x)), legs)
            elif kind == "blade" and poly.material_index != 7:
                if nrm.x > 0.80:
                    uv = REGIONS["outer"].uv(co.y, co.z)
                elif abs(nrm.y) > 0.45:
                    uv = REGIONS["side_p"].uv(-co.x, co.z) if nrm.y > 0 else REGIONS["side_n"].uv(co.x, co.z)
                elif nrm.x < -0.5:
                    uv = REGIONS["inner"].uv(co.y, -co.z)
            elif kind == "door" and nrm.x > 0.5 and poly.material_index in (0, 1):
                uv = REGIONS["door"].uv(co.y, K.Z_FRAME_HINGE + co.z)
            elif kind == "bulkhead":
                uv = REGIONS["bulkhead"].uv(co.x, co.y)
            layer.data[li].uv = uv


# --- Painter --------------------------------------------------------------------------------------
class Atlas:
    def __init__(self) -> None:
        self.mask = np.zeros((SIZE, SIZE), np.float32)
        self.height = np.full((SIZE, SIZE), 0.5, np.float32)
        self.tone = np.full((SIZE, SIZE), 0.5, np.float32)

    def _window(self, r: Region, u0: float, v0: float, u1: float, v1: float):
        """Clipped pixel window plus metre coordinates of its pixel centres."""
        x0, y0 = r.px(u0, v0)
        x1, y1 = r.px(u1, v1)
        ax, bx = max(r.x, math.floor(x0)), min(r.x + math.ceil(r.w * r.ppm), math.ceil(x1) + 1, SIZE)
        ay, by = max(r.y, math.floor(y0)), min(r.y + math.ceil(r.h * r.ppm), math.ceil(y1) + 1, SIZE)
        if ax >= bx or ay >= by:
            return None
        u = r.u0 + (np.arange(ax, bx) + 0.5 - r.x) / r.ppm
        v = r.v0 + (np.arange(ay, by) + 0.5 - r.y) / r.ppm
        return (slice(ay, by), slice(ax, bx)), np.meshgrid(u, v)

    def tint(self, name: str, u0: float, v0: float, u1: float, v1: float, tone: float) -> None:
        win = self._window(REGIONS[name], u0, v0, u1, v1)
        if win:
            self.tone[win[0]] = tone

    def paint(self, name: str, u0: float, v0: float, u1: float, v1: float, value: float = 1.0) -> None:
        win = self._window(REGIONS[name], u0, v0, u1, v1)
        if win:
            self.mask[win[0]] = value

    def _distance(self, name: str, a: K.Vec2, b: K.Vec2, pad: float):
        win = self._window(REGIONS[name], min(a[0], b[0]) - pad, min(a[1], b[1]) - pad,
                           max(a[0], b[0]) + pad, max(a[1], b[1]) + pad)
        if not win:
            return None
        sl, (u, v) = win
        du, dv = b[0] - a[0], b[1] - a[1]
        t = np.clip(((u - a[0]) * du + (v - a[1]) * dv) / max(du * du + dv * dv, 1e-12), 0.0, 1.0)
        return sl, np.hypot(u - a[0] - t * du, v - a[1] - t * dv)

    def seam(self, name: str, pts: list[K.Vec2], width: float = 0.010, depth: float = 0.42, closed: bool = False) -> None:
        """Soft-walled groove along a polyline."""
        for a, b in zip(pts, pts[1:] + (pts[:1] if closed else [])):
            hit = self._distance(name, a, b, width)
            if hit:
                sl, d = hit
                groove = 0.5 - depth * np.clip(1.35 - d / (width / 2), 0.0, 1.0)
                self.height[sl] = np.minimum(self.height[sl], groove)

    def stripe(self, name: str, pts: list[K.Vec2], width: float, dash: float = 0.0, closed: bool = False) -> None:
        """Painted line, optionally dashed."""
        run = 0.0
        for a, b in zip(pts, pts[1:] + (pts[:1] if closed else [])):
            length = math.dist(a, b)
            cuts = [(0.0, length)]
            if dash:
                cuts, s = [], -(run % (2 * dash))
                while s < length:
                    if min(s + dash, length) > max(s, 0.0):
                        cuts.append((max(s, 0.0), min(s + dash, length)))
                    s += 2 * dash
            for s0, s1 in cuts:
                p, q = (tuple(a[i] + (b[i] - a[i]) * s / length for i in (0, 1)) for s in (s0, s1))
                hit = self._distance(name, p, q, width)
                if hit:
                    sl, d = hit
                    self.mask[sl] = np.maximum(self.mask[sl], (d < width / 2).astype(np.float32))
            run += length

    def rivet(self, name: str, u: float, v: float, r: float = 0.008) -> None:
        """Flush fastener: a shallow ring groove around a slightly domed head."""
        win = self._window(REGIONS[name], u - 1.6 * r, v - 1.6 * r, u + 1.6 * r, v + 1.6 * r)
        if win:
            sl, (gu, gv) = win
            d = np.hypot(gu - u, gv - v) / r
            dome = 0.5 + 0.05 * np.sqrt(np.clip(1.0 - d * d, 0.0, 1.0))
            ring = 0.5 - 0.20 * np.clip(1.0 - np.abs(d - 1.15) / 0.35, 0.0, 1.0)
            self.height[sl] = np.where(d < 1.0, dome, np.minimum(self.height[sl], ring))

    def rivets(self, name: str, pts: list[K.Vec2], pitch: float = 0.075, r: float = 0.008, closed: bool = False) -> None:
        path = pts + (pts[:1] if closed else [])
        total = sum(math.dist(a, b) for a, b in zip(path, path[1:]))
        n = max(1, round(total / pitch))
        step, target, walked = total / n, 0.0, 0.0
        for a, b in zip(path, path[1:]):
            length = math.dist(a, b)
            while target <= walked + length + 1e-9:
                k = (target - walked) / max(length, 1e-9)
                self.rivet(name, a[0] + (b[0] - a[0]) * k, a[1] + (b[1] - a[1]) * k, r)
                target += step
            walked += length

    def hatch(self, name: str, u0: float, v0: float, u1: float, v1: float) -> None:
        """Inspection hatch with chamfered corners and a fastener ring."""
        def ring(g: float) -> list[K.Vec2]:
            c = 0.030
            return [(u0 + g + c, v0 + g), (u1 - g - c, v0 + g), (u1 - g, v0 + g + c), (u1 - g, v1 - g - c),
                    (u1 - g - c, v1 - g), (u0 + g + c, v1 - g), (u0 + g, v1 - g - c), (u0 + g, v0 + g + c)]
        self.seam(name, ring(0.0), 0.008, 0.40, closed=True)
        self.rivets(name, ring(0.022), 0.065, 0.007, closed=True)

    def label(self, name: str, text: str, u: float, v: float, cap: float, turn: int = 0) -> None:
        """Centred stencil, `cap` = capital height in metres, turn = quarter turns counter-clockwise."""
        r = REGIONS[name]
        size = max(8, round(cap * r.ppm / 0.711))
        w, h = 2 * round(size * 0.31 * len(text)) + 16, 2 * round(size * 0.65)  # even: ffmpeg pads odd sizes
        path = TEX / "_label.txt"
        path.write_text(text)
        raw = subprocess.run(
            [FFMPEG, "-v", "error", "-f", "lavfi", "-i", f"color=black:s={w}x{h}:d=1:r=1", "-vf",
             f"drawtext=fontfile={FONT}:textfile={path}:expansion=none:x=(w-text_w)/2:y=(h-text_h)/2:"
             f"fontsize={size}:fontcolor=white,format=gray",
             "-frames:v", "1", "-f", "rawvideo", "-pix_fmt", "gray", "-"], check=True, capture_output=True).stdout
        img = np.rot90(np.frombuffer(raw, np.uint8).reshape(h, w)[::-1].astype(np.float32) / 255.0, -turn)
        img = np.clip((img - 16 / 255) / (219 / 255), 0.0, 1.0)
        x, y = r.px(u, v)
        x0, y0 = round(x - img.shape[1] / 2), round(y - img.shape[0] / 2)
        view = self.mask[y0:y0 + img.shape[0], x0:x0 + img.shape[1]]
        np.maximum(view, img[:view.shape[0], :view.shape[1]], out=view)

    def save(self) -> None:
        rgb = (np.clip(np.stack([self.mask, self.height, self.tone], -1), 0, 1) * 255 + 0.5).astype(np.uint8)
        subprocess.run([FFMPEG, "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{SIZE}x{SIZE}",
                        "-i", "-", "-frames:v", "1", "-update", "1", str(ATLAS)], input=rgb[::-1].tobytes(), check=True)


def _arc(outline: list[K.Vec2]) -> list[K.Vec2]:
    """Leg-frame (y, z) outline to hull arc length."""
    return [(K.R_TANK * math.asin(y / K.R_TANK), z) for y, z in outline]


def _tiles(a: Atlas, name: str, us: list[float], vs: list[float], rng: np.random.Generator, spread: float,
           width: float = 0.006) -> None:
    for i, (u0, u1) in enumerate(zip(us, us[1:])):
        for v0, v1 in zip(vs, vs[1:]):
            a.tint(name, u0, v0, u1, v1, 0.5 + float(rng.uniform(-spread, spread)))
        if i:
            a.seam(name, [(u0, vs[0]), (u0, vs[-1])], width, 0.30)
    for v in vs[1:-1]:
        a.seam(name, [(us[0], v), (us[-1], v)], width, 0.30)


def _hull(a: Atlas, rng: np.random.Generator) -> None:
    zs, zt = K.Z_SKIRT_TOP + 0.012, K.Z_TOP
    mid, upper = 0.30, 1.950
    for name in ("bay", "text", "plain"):
        # charcoal TPS skirt: tile field, one heavier splice, soot toward the rim
        rows = [K.Z_AFT + 0.070 + (K.Z_SKIRT_TOP - 0.085 - K.Z_AFT) * k / 6 for k in range(7)]
        _tiles(a, name, [-HALF + SECTOR_W * k / 6 for k in range(7)], rows, rng, 0.10)
        a.seam(name, [(-HALF, rows[3]), (HALF, rows[3])], 0.012)
        for dz in (-0.030, 0.030):
            a.rivets(name, [(-HALF + 0.035, rows[3] + dz), (HALF - 0.035, rows[3] + dz)], 0.078, 0.008)
        a.rivets(name, [(-HALF + 0.035, K.Z_SKIRT_TOP - 0.045), (HALF - 0.035, K.Z_SKIRT_TOP - 0.045)], 0.078)
        # ceramic hull panels
        for v0, v1 in ((zs, mid), (mid, upper), (upper, zt)):
            a.tint(name, -HALF, v0, 0.0, v1, 0.5 + float(rng.uniform(-0.07, 0.07)))
            a.tint(name, 0.0, v0, HALF, v1, 0.5 + float(rng.uniform(-0.07, 0.07)))
        if name == "bay":
            for v0, v1 in ((zs, mid), (mid, upper)):
                a.tint(name, -HALF, v0, HALF, v1, 0.5)
        a.seam(name, [(-HALF, mid), (HALF, mid)], 0.008)
        a.seam(name, [(-HALF, zs), (-HALF, zt)], 0.010)
        a.seam(name, [(HALF, zs), (HALF, zt)], 0.010)
        for u in (-HALF + 0.032, HALF - 0.032):
            a.rivets(name, [(u, zs + 0.06), (u, upper - 0.06)], 0.105)
        for v in (zs + 0.038, mid - 0.032, mid + 0.032, upper - 0.045, upper + 0.045, zt - 0.048):
            a.rivets(name, [(-HALF + 0.090, v), (HALF - 0.090, v)], 0.094)
        a.paint(name, -HALF, 2.135, HALF, 2.215)
        a.paint(name, -HALF, 2.245, HALF, 2.265)
    for name in ("text", "plain"):
        a.seam(name, [(0.0, zs), (0.0, mid)], 0.008)
        for u in (-0.032, 0.032):
            a.rivets(name, [(u, zs + 0.10), (u, mid - 0.09)], 0.105)
    # designation: the pinstripes break around one small line of type
    a.paint("text", -0.300, 2.120, 0.300, 2.280, 0.0)
    a.label("text", "ALR-50", 0.0, 2.200, 0.120)
    a.hatch("text", 0.16, -0.62, 0.50, -0.16)
    a.hatch("plain", -0.48, 0.62, -0.18, 1.02)
    # curved bays: fastener rings and a dashed keep-clear band that follow the real outlines
    pocket, bay = K.pocket_outline(), K.bay_outline()[:K.ARCH_SEGS + 1]
    a.rivets("bay", _arc(K.offset_polygon(pocket, -0.050)), 0.082, closed=True)
    a.rivets("bay", _arc(K.offset_polygon(K.bay_outline(), -0.046)[:len(bay)]), 0.085)


def _w(s: float) -> float:
    return K.interp(K.T_W, s)


def _blade(a: Atlas, rng: np.random.Generator) -> None:
    ss = [0.76 + (4.10 - 0.76) * k / 40 for k in range(41)]
    s0, s1 = K.T_SPINE[1][0], K.T_SPINE[2][0]
    # outer skin: carbon-TPS spine tiles between riveted ceramic borders
    vs = [s0 + (s1 - s0) * k / 10 for k in range(11)]
    for i, (v0, v1) in enumerate(zip(vs, vs[1:])):
        us = [-0.34, -0.115, 0.115, 0.34] if i % 2 else [-0.34, 0.0, 0.34]
        for u0, u1 in zip(us, us[1:]):
            a.tint("outer", u0, v0, u1, v1, 0.5 + float(rng.uniform(-0.14, 0.14)))
        for u in us[1:-1]:
            a.seam("outer", [(u, v0), (u, v1)], 0.008, 0.34)
    lim = [K.interp(K.T_SPINE_W, v) for v in vs]
    for v, w in zip(vs[1:-1], lim[1:-1]):
        a.seam("outer", [(-w, v), (w, v)], 0.008, 0.34)
    for sgn in (-1, 1):
        a.rivets("outer", [(sgn * (K.interp(K.T_SPINE_W, s) + 0.036), s) for s in ss if s0 <= s <= s1], 0.085, 0.008)
    for s in (0.80, 1.61, 1.69, 3.07, 3.41, 3.49):
        w = 0.70 * _w(s) - 0.035
        lo = K.interp(K.T_SPINE_W, s) + 0.036 if s0 < s < s1 else 0.0
        for sgn in (-1, 1) if lo else (1,):
            a.rivets("outer", [(sgn * w, s), ((sgn * lo) if lo else -w, s)], 0.075, 0.008)
    # cheeks: long-seam fasteners, hatch, main marking, double pinstripe
    for name, m in (("side_p", -1.0), ("side_n", 1.0)):
        brk = [(K.interp(K.T_N_OUT, s) - 0.38 * (K.interp(K.T_N_OUT, s) - 0.075), s) for s in ss]
        for v0, v1 in ((0.74, 1.65), (1.65, 3.45), (3.45, 4.30)):
            a.tint(name, -0.74, v0, 0.74, v1, 0.5 + float(rng.uniform(-0.07, 0.07)))
        a.rivets(name, [(m * (n - 0.030), s) for n, s in brk], 0.095, 0.008)
        a.rivets(name, [(m * 0.145, s) for s in ss], 0.095, 0.008)
        a.rivets(name, [(m * (n + 0.034), s) for n, s in brk], 0.095, 0.008)
        for s in (1.61, 1.69, 3.41, 3.49):
            a.rivets(name, [(m * 0.17, s), (m * (K.interp(brk_table(brk), s) - 0.055), s)], 0.075, 0.008)
        for v0, v1 in ((1.040, 1.115), (1.140, 1.158)):
            a.paint(name, -0.74, v0, 0.74, v1)
        a.hatch(name, min(m * 0.185, m * 0.385), 1.78, max(m * 0.185, m * 0.385), 2.08)
    for v0, v1 in ((1.040, 1.115), (1.140, 1.158)):
        for sgn in (-1, 1):
            edge = K.interp(K.T_SPINE_W, v0) + 0.016
            a.paint("outer", *(sorted((sgn * edge, sgn * 0.54))[0], v0, sorted((sgn * edge, sgn * 0.54))[1], v1))
    # trough side (v = -s, upright for someone looking at the deployed blade from outside)
    for k in range(1, 8):
        s = 0.98 + (2.40 - 0.98) * k / 8
        a.seam("inner", [(-0.40, -s), (0.40, -s)], 0.007, 0.32)
        a.tint("inner", -0.40, -s - 0.17, 0.40, -s, 0.5 + float(rng.uniform(-0.10, 0.10)))
    for sgn in (-1, 1):
        a.rivets("inner", [(sgn * (_w(s) - 0.052), -s) for s in ss], 0.095, 0.008)
    for s in (0.85, 3.075, 3.41, 3.49):
        a.rivets("inner", [(-_w(s) + 0.10, -s), (_w(s) - 0.10, -s)], 0.075, 0.008)


def brk_table(brk: list[K.Vec2]) -> K.Table:
    return tuple((s, n) for n, s in brk)


def _door(a: Atlas) -> None:
    edge = K.offset_polygon(K.pocket_outline(), K.DOOR_GAP)
    a.rivets("door", K.offset_polygon(edge, 0.032), 0.080, 0.008, closed=True)
    a.seam("door", K.offset_polygon(edge, 0.064), 0.008, 0.36, closed=True)
    for z in (0.92, -0.20):
        w = K.pocket_half(z) - 0.074
        a.seam("door", [(-w, z), (w, z)], 0.008)
        for dz in (-0.028, 0.028):
            a.rivets("door", [(-w + 0.03, z + dz), (w - 0.03, z + dz)], 0.070, 0.008)
    a.tint("door", -0.34, -0.20, 0.34, 0.92, 0.53)
    a.tint("door", -0.34, 0.92, 0.34, 1.67, 0.47)
    a.hatch("door", -0.130, 0.22, 0.130, 0.60)


def _bulkhead(a: Atlas) -> None:
    def circle(r: float, x: float = 0.0, y: float = 0.0, n: int = 72) -> list[K.Vec2]:
        return [(x + r * math.cos(2 * math.pi * k / n), y + r * math.sin(2 * math.pi * k / n)) for k in range(n)]

    for r in (0.98, 1.30, 1.62, 2.16, 2.36):
        a.seam("bulkhead", circle(r), 0.018, 0.40, closed=True)
    for r, count in ((0.86, 36), (1.76, 72), (2.04, 72), (2.27, 96)):
        a.rivets("bulkhead", circle(r), 2 * math.pi * r / count, 0.018, closed=True)
    for k in range(24):
        ang = math.radians(7.5 + 15 * k)
        a.seam("bulkhead", [(r * math.cos(ang), r * math.sin(ang)) for r in (0.98, 2.36)], 0.012, 0.30)
    # plume temper: a soft radial band, neutral to whichever mount pattern is fitted
    sl, (u, v) = a._window(REGIONS["bulkhead"], -2.46, -2.46, 2.46, 2.46)
    a.tone[sl] = 0.55 - 0.26 * np.exp(-((np.hypot(u, v) - 1.45) / 0.55) ** 2)


def paint_atlas() -> Path:
    TEX.mkdir(exist_ok=True)
    rng = np.random.default_rng(50)
    a = Atlas()
    _hull(a, rng)
    _blade(a, rng)
    _door(a)
    _bulkhead(a)
    a.save()
    (TEX / "_label.txt").unlink()
    return ATLAS
