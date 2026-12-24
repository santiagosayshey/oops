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
JOINT, JOINT_DEPTH = 0.016, 0.28  # carbon tile joints of the bay floor and ledge
WEB_MID = 0.21  # atlas column of every spoke centreline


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
    "outer": Region(2000, 0, -0.54, 0.0, 1.08, 5.60, 500.0),
    "side_p": Region(2550, 0, -0.74, 0.0, 0.88, 5.60, 500.0),
    # side_p stores u = -n so both cheeks read un-mirrored from outside
    "side_n": Region(3000, 0, -0.14, 0.0, 0.88, 5.60, 500.0),
    "inner": Region(3450, 0, -0.54, -5.60, 1.08, 5.60, 500.0),
    "bulkhead": Region(0, 2490, -2.46, -2.46, 4.92, 4.92, 300.0),
    "door": Region(1500, 2490, -0.34, K.POCKET_Z0 - 0.02, 0.68, K.POCKET_Z1 - K.POCKET_Z0 + 0.04, 500.0),
    "neutral": Region(3800, 3700, 0.0, 0.0, 4.4, 4.4, 50.0),
    # engine bay: u = developed length across the cut, v = along it
    "cup4": Region(1860, 2830, 0.0, 0.0, 1.10, 1.00, 500.0),
    "cup5": Region(2430, 2830, 0.0, 0.0, 0.90, 0.80, 500.0),
    "cup7": Region(2700, 3420, 0.0, 0.0, 0.80, 0.72, 500.0),
    "cup9": Region(2900, 2830, 0.0, 0.0, 0.80, 0.72, 500.0),
    "ring1": Region(1860, 3360, 0.0, 0.0, 0.52, 0.58, 500.0),
    "hub4": Region(2130, 3360, 0.0, 0.0, 0.63, 0.54, 500.0),
    "hub": Region(2460, 3360, 0.0, 0.0, 0.42, 0.46, 500.0),
    "beam": Region(3320, 2830, 0.0, 0.0, 0.42, 1.96, 500.0),
    "beam1": Region(3770, 2830, 0.0, 0.0, 0.42, 1.25, 500.0),
    "rim": Region(3560, 3430, 2.15, -0.68, 0.38, 1.33, 500.0),
    "skirt": Region(1860, 3660, -0.67, K.Z_AFT, 1.34, 0.20, 500.0),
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
                elif c.z < K.Z_BULKHEAD + K.DECK_H and (nrm.z < -0.7 or radial < -0.7):
                    az = math.degrees(math.atan2(c.y, c.x))
                    rel = (math.degrees(math.atan2(co.y, co.x)) - round(az / 30.0) * 30 + 180.0) % 360.0 - 180.0
                    arc = K.R_TANK * math.radians(rel)
                    uv = REGIONS["rim"].uv(math.hypot(co.x, co.y), arc) if nrm.z < -0.7 else REGIONS["skirt"].uv(arc, co.z)
            elif kind == "blade" and poly.material_index != 7:
                if nrm.x > 0.80:
                    uv = REGIONS["outer"].uv(co.y, co.z)
                elif abs(nrm.y) > 0.45:
                    uv = REGIONS["side_p"].uv(-co.x, co.z) if nrm.y > 0 else REGIONS["side_n"].uv(co.x, co.z)
                elif nrm.x < -0.5:
                    uv = REGIONS["inner"].uv(co.y, -co.z)
            elif kind == "door" and nrm.x > 0.5 and poly.material_index in (0, 1):
                uv = REGIONS["door"].uv(co.y, K.Z_FRAME_HINGE + co.z)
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

    def bolt(self, name: str, u: float, v: float, r: float) -> None:
        """Low-contrast bolt head: the relief does the work, the tone barely moves."""
        win = self._window(REGIONS[name], u - 1.9 * r, v - 1.9 * r, u + 1.9 * r, v + 1.9 * r)
        if win:
            sl, (gu, gv) = win
            d = np.hypot(gu - u, gv - v) / r
            ring = np.clip(1.0 - np.abs(d - 1.22) / 0.42, 0.0, 1.0)
            self.height[sl] = np.where(d < 1.0, 0.5 + 0.16 * np.clip((1.0 - d) / 0.35, 0.0, 1.0), self.height[sl] - 0.27 * ring)
            self.tone[sl] = np.where(d < 1.0, 0.66, self.tone[sl] - 0.14 * ring)

    def bolts(self, name: str, u: float, v0: float, v1: float, pitch: float, r: float) -> None:
        """Evenly spaced row, half a pitch in from both ends so repeated arcs join up."""
        n = max(1, round((v1 - v0) / pitch))
        for k in range(n):
            self.bolt(name, u, v0 + (v1 - v0) * (k + 0.5) / n, r)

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
            if name == "bay" and v == upper - 0.045:  # the taller actuator bay reaches up to this row
                for sgn in (-1, 1):
                    a.rivets(name, [(sgn * 0.250, v), (sgn * (HALF - 0.090), v)], 0.094)
                continue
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
    ss = [0.76 + (5.38 - 0.76) * k / 55 for k in range(56)]
    s0, s1 = K.T_SPINE[1][0], K.T_SPINE[2][0]
    # outer skin: carbon-TPS spine tiles between riveted ceramic borders
    vs = [s0 + (s1 - s0) * k / 15 for k in range(16)]  # same 0.2 m tile pitch as the shorter blade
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
    edges = [c + d for c in K.SEAMS for d in (-0.04, 0.04)]
    for s in (0.80, *edges, s1 + 0.12):
        w = 0.70 * _w(s) - 0.035
        lo = K.interp(K.T_SPINE_W, s) + 0.036 if s0 < s < s1 else 0.0
        for sgn in (-1, 1) if lo else (1,):
            a.rivets("outer", [(sgn * w, s), ((sgn * lo) if lo else -w, s)], 0.075, 0.008)
    # cheeks: long-seam fasteners, hatch, main marking, double pinstripe
    for name, m in (("side_p", -1.0), ("side_n", 1.0)):
        brk = [(K.interp(K.T_N_OUT, s) - 0.38 * (K.interp(K.T_N_OUT, s) - 0.075), s) for s in ss]
        for v0, v1 in zip((0.74, *K.SEAMS), (*K.SEAMS, 5.60)):
            a.tint(name, -0.74, v0, 0.74, v1, 0.5 + float(rng.uniform(-0.07, 0.07)))
        a.rivets(name, [(m * (n - 0.030), s) for n, s in brk], 0.095, 0.008)
        a.rivets(name, [(m * 0.145, s) for s in ss], 0.095, 0.008)
        a.rivets(name, [(m * (n + 0.034), s) for n, s in brk], 0.095, 0.008)
        for s in edges:
            a.rivets(name, [(m * 0.17, s), (m * (K.interp(brk_table(brk), s) - 0.055), s)], 0.075, 0.008)
        for v0, v1 in ((1.040, 1.115), (1.140, 1.158)):
            a.paint(name, -0.74, v0, 0.74, v1)
        for v0, v1 in ((1.78, 2.08), (3.62, 3.88)):
            a.hatch(name, min(m * 0.185, m * 0.365), v0, max(m * 0.185, m * 0.365), v1)
    for v0, v1 in ((1.040, 1.115), (1.140, 1.158)):
        for sgn in (-1, 1):
            edge = K.interp(K.T_SPINE_W, v0) + 0.016
            a.paint("outer", *(sorted((sgn * edge, sgn * 0.54))[0], v0, sorted((sgn * edge, sgn * 0.54))[1], v1))
    # trough side (v = -s, upright for someone looking at the deployed blade from outside)
    for k in range(1, 8):
        s = 0.98 + (2.55 - 0.98) * k / 8
        a.seam("inner", [(-0.40, -s), (0.40, -s)], 0.007, 0.32)
        a.tint("inner", -0.40, -s - 0.17, 0.40, -s, 0.5 + float(rng.uniform(-0.10, 0.10)))
    for sgn in (-1, 1):
        a.rivets("inner", [(sgn * (_w(s) - 0.052), -s) for s in ss], 0.095, 0.008)
    for s in (0.85, 3.215, *edges[3:]):
        a.rivets("inner", [(-_w(s) + 0.10, -s), (_w(s) - 0.10, -s)], 0.075, 0.008)


def brk_table(brk: list[K.Vec2]) -> K.Table:
    return tuple((s, n) for n, s in brk)


def _door(a: Atlas) -> None:
    edge = K.offset_polygon(K.pocket_outline(), K.DOOR_GAP)
    a.rivets("door", K.offset_polygon(edge, 0.032), 0.080, 0.008, closed=True)
    a.seam("door", K.offset_polygon(edge, 0.064), 0.008, 0.36, closed=True)
    for z in (1.06, -0.20):
        w = K.pocket_half(z) - 0.074
        a.seam("door", [(-w, z), (w, z)], 0.008)
        for dz in (-0.028, 0.028):
            a.rivets("door", [(-w + 0.03, z + dz), (w - 0.03, z + dz)], 0.070, 0.008)
    a.tint("door", -0.34, -0.20, 0.34, 1.06, 0.53)
    a.tint("door", -0.34, 1.06, 0.34, 1.87, 0.47)
    a.hatch("door", -0.130, 0.22, 0.130, 0.60)


def _bulkhead(a: Atlas, rng: np.random.Generator) -> None:
    """Matte carbon floor: broad staggered polar tiles with faint joints (ALR-37 pattern, repeats every 30 deg)."""
    rows = ((0.0, 0.56, 1), (0.56, 1.07, 1), (1.07, 1.55, 2), (1.55, 1.96, 2), (1.96, 2.20, 3))
    sl, (u, v) = a._window(REGIONS["bulkhead"], -2.46, -2.46, 2.46, 2.46)
    rad, ang = np.hypot(u, v), np.degrees(np.arctan2(v, u)) % 30.0
    tone = np.full(rad.shape, 0.5, np.float32)
    pitch = 0.026
    twill = (np.floor(u / pitch) + np.floor(v / pitch)) % 4 < 2
    for i, (r0, r1, n) in enumerate(rows):
        shift = 15.0 / n * (i % 2)
        if r0:
            cell = np.floor(((ang + shift) % 30.0) / (30.0 / n)).astype(int)
            shades = rng.uniform(0.42, 0.58, n)
            tone = np.where((rad >= r0) & (rad < r1), shades[np.clip(cell, 0, n - 1)], tone)
        circle = [(r1 * math.cos(math.radians(3 * k)), r1 * math.sin(math.radians(3 * k))) for k in range(120)]
        a.seam("bulkhead", circle, JOINT, JOINT_DEPTH, closed=True)
        for k in range(12 * n if r0 else 0):
            t = math.radians(30.0 / n * k - shift)
            a.seam("bulkhead", [(r0 * math.cos(t), r0 * math.sin(t)), (r1 * math.cos(t), r1 * math.sin(t))], JOINT, JOINT_DEPTH)
    a.tone[sl] = tone + np.where(twill, 0.02, -0.02)


def _throat(a: Atlas, name: str, reach: float) -> None:
    """Cup liner tone: soft charcoal at the lip, falling smoothly to a near-black throat."""
    sl, (u, _) = a._window(REGIONS[name], 0.0, 0.0, reach, REGIONS[name].h)
    q = np.clip((u / reach - 0.12) / 0.88, 0.0, 1.0)
    a.tone[sl] = 0.02 + 0.62 * q * q * (3.0 - 2.0 * q)


def _mounts(a: Atlas) -> None:
    """One quiet bolt circle per ring, rivet rows on the spokes, plain ribs in the skirt shadow."""
    for name, cup in K.CUPS.items():
        s = K.lengths(K.cup_profile(cup))
        lip = len(K.BOWL) + 1  # profile index where the liner meets the rim
        v1 = cup.r * 2 * math.pi * cup.arc / cup.segs
        _throat(a, name, s[lip])
        for q in (0.34, 0.58, 0.80):
            a.seam(name, [(q * s[lip], 0.0), (q * s[lip], v1)], 0.010, 0.13)
        a.bolts(name, (s[lip + 1] + s[lip + 2]) / 2, 0.0, v1, 0.200, 0.0180)
    for name, hub in K.HUBS.items():
        s = K.lengths(list(hub.prof), hub.ring)
        v1 = hub.prof[hub.land][0] * 2 * math.pi * hub.arc / hub.segs
        a.bolts(name, (s[hub.land] + s[hub.land + 1]) / 2, 0.0, v1, 0.150, 0.0190)
        if not hub.ring:
            a.seam(name, [(0.62 * s[3], 0.0), (0.62 * s[3], v1)], 0.012, 0.18)
    for name, row, length in (("beam", 0.029, 1.96), ("beam1", 0.060, 1.25)):
        for du in (-row, row):
            a.bolts(name, WEB_MID + du, 0.0, length, 0.140, 0.0125)
    a.bolts("rim", (K.R_SKIRT_INNER + 0.008 + K.R_TANK - 0.018) / 2, -HALF, HALF, SECTOR_W / 6, 0.0210)
    for v in (-HALF, 0.0, HALF):  # ledge: same tile joints as the floor
        a.seam("rim", [(2.150, v), (K.R_SKIRT_INNER, v)], JOINT, JOINT_DEPTH)
    for k in range(4):  # skirt wall: low vertical ribs, one per hull facet
        u = -HALF + SECTOR_W * (k + 0.5) / 4
        a.tint("skirt", u - 0.016, K.Z_AFT, u + 0.016, K.Z_AFT + 0.20, 0.54)
        for du in (-0.018, 0.018):
            a.seam("skirt", [(u + du, K.Z_AFT), (u + du, K.Z_AFT + 0.20)], 0.012, 0.22)


def paint_atlas() -> Path:
    TEX.mkdir(exist_ok=True)
    rng = np.random.default_rng(50)
    a = Atlas()
    _hull(a, rng)
    _blade(a, rng)
    _door(a)
    _bulkhead(a, rng)
    _mounts(a)
    a.save()
    (TEX / "_label.txt").unlink()
    return ATLAS
