"""Numpy painter for the metric `DetailUV` layer: seams, bolts, rivets, access frames and stencils.

Each canvas yields two images. `PAINT` packs cavity (R), edge highlight (G), ink (B) and secondary tone (A);
`HEIGHT` packs relief in millimetres (R)
and a stencil keep-out mask (G) that holds paint scuffs clear of lettering. Phase 2 bakes both, through the shaders, onto the part's own `UVMap`.
"""

from __future__ import annotations

from dataclasses import dataclass
import math
from pathlib import Path
import subprocess
import tempfile

import bpy  # type: ignore[import-not-found]
import numpy as np  # type: ignore[import-not-found]

from mods.OOPS_Parts.parachutes import kinematics as K

FONT = "/usr/share/fonts/opentype/urw-base35/NimbusSans-Bold.otf"
_GLYPHS: dict[str, np.ndarray] = {}


def _text_mask(text: str) -> np.ndarray:
    """Cropped 0-1 mask of `text`, row 0 at the BOTTOM (Blender image order)."""
    if text not in _GLYPHS:
        with tempfile.TemporaryDirectory() as td:
            out, src = Path(td) / "t.png", Path(td) / "t.txt"
            src.write_text(text, encoding="utf-8")
            w = 110 * max(len(line) for line in text.split("\n")) + 80
            h = 200 * (text.count("\n") + 1) + 60
            subprocess.run([
                "/usr/bin/ffmpeg", "-loglevel", "error", "-y", "-f", "lavfi", "-i", f"color=c=black:s={w}x{h}:d=1", "-frames:v", "1",
                "-vf", f"drawtext=fontfile={FONT}:textfile={src}:expansion=none:fontsize=120:fontcolor=white:x=(w-tw)/2:y=(h-th)/2:line_spacing=46",
                str(out)], check=True)
            img = bpy.data.images.load(str(out))
            a = np.empty(w * h * 4, dtype=np.float32)
            img.pixels.foreach_get(a)
            bpy.data.images.remove(img)
        a = a.reshape(h, w, 4)[:, :, 0]
        ys, xs = np.nonzero(a > 0.2)
        _GLYPHS[text] = a[ys.min():ys.max() + 1, xs.min():xs.max() + 1]
    return _GLYPHS[text]


def rrect(u: np.ndarray, v: np.ndarray, cu: float, cv: float, hu: float, hv: float, r: float) -> np.ndarray:
    qu, qv = np.abs(u - cu) - (hu - r), np.abs(v - cv) - (hv - r)
    return np.hypot(np.maximum(qu, 0), np.maximum(qv, 0)) + np.minimum(np.maximum(qu, qv), 0) - r


@dataclass
class DetailImages:
    paint: bpy.types.Image
    height: bpy.types.Image
    origin: K.Vec2
    size: K.Vec2


class Canvas:
    """Metric painting surface covering `[u0,u1] x [v0,v1]` at `ppm` pixels per metre."""

    def __init__(self, u0: float, u1: float, v0: float, v1: float, ppm: float) -> None:
        self.u0, self.v0, self.ppm = u0, v0, ppm
        self.w, self.h = int(math.ceil((u1 - u0) * ppm)), int(math.ceil((v1 - v0) * ppm))
        self.cav, self.hi, self.ink, self.tone, self.mm, self.keep = (np.zeros((self.h, self.w), dtype=np.float32) for _ in range(6))

    def win(self, u0: float, u1: float, v0: float, v1: float):
        """`(slices, U, V)` for a sub-window (clipped to the canvas)."""
        x0, x1 = max(0, int((u0 - self.u0) * self.ppm)), min(self.w, int(math.ceil((u1 - self.u0) * self.ppm)) + 1)
        y0, y1 = max(0, int((v0 - self.v0) * self.ppm)), min(self.h, int(math.ceil((v1 - self.v0) * self.ppm)) + 1)
        x1, y1 = max(x0 + 1, x1), max(y0 + 1, y1)
        us = self.u0 + (np.arange(x0, x1, dtype=np.float32) + 0.5) / self.ppm
        vs = self.v0 + (np.arange(y0, y1, dtype=np.float32) + 0.5) / self.ppm
        return (slice(y0, y1), slice(x0, x1)), *np.meshgrid(us, vs)

    def full(self):
        return self.win(self.u0, self.u0 + self.w / self.ppm, self.v0, self.v0 + self.h / self.ppm)

    def groove(self, s, sdf: np.ndarray, w: float = 0.0010, mm: float = 0.55, dark: float = 0.92, glint: float = 0.75,
               mask: np.ndarray | None = None) -> None:
        """Panel seam on `sdf == 0`: dark core, soft grime shoulder, painted bevel glint outside it."""
        k = 1.0 if mask is None else mask
        core = np.exp(-(sdf / (0.55 * w)) ** 2) * k
        grime = 0.20 * np.exp(-np.abs(sdf) / (2.6 * w)) * k
        lip = np.exp(-((sdf - 1.35 * w) / (0.45 * w)) ** 2) * k
        lip2 = 0.45 * np.exp(-((sdf + 1.35 * w) / (0.45 * w)) ** 2) * k
        self.cav[s] = np.maximum(self.cav[s], np.maximum(core * dark, grime))
        self.hi[s] = np.maximum(self.hi[s], np.maximum(lip, lip2) * glint)
        self.mm[s] -= mm * core

    def seam_line(self, u0: float, v0: float, u1: float, v1: float, w: float = 0.0010, **kw) -> None:
        pad = 6 * w
        s, u, v = self.win(min(u0, u1) - pad, max(u0, u1) + pad, min(v0, v1) - pad, max(v0, v1) + pad)
        du, dv = u1 - u0, v1 - v0
        ln = math.hypot(du, dv)
        t = ((u - u0) * du + (v - v0) * dv) / (ln * ln)
        side = ((u - u0) * dv - (v - v0) * du) / ln
        self.groove(s, side, w, mask=((t >= 0) & (t <= 1)).astype(np.float32), **kw)

    def rivet(self, u: float, v: float, r: float = 0.0013) -> None:
        s, x, y = self.win(u - 3 * r, u + 3 * r, v - 3 * r, v + 3 * r)
        d = np.hypot(x - u, y - v)
        ring = np.exp(-((d - r * 1.12) / (0.28 * r)) ** 2)
        dome = np.clip(1 - (d / r) ** 2, 0, 1)
        lit = dome * np.clip(0.35 + 0.65 * ((y - v) - (x - u) * 0.4) / r, 0, 1)
        self.cav[s] = np.maximum(self.cav[s], np.maximum(ring * 0.62, 0.16 * np.exp(-((d / (1.9 * r)) ** 2))))
        self.hi[s] = np.maximum(self.hi[s], lit * 0.75)
        self.mm[s] += 0.30 * dome - 0.10 * ring

    def bolt(self, u: float, v: float, r: float = 0.0034, spin: float = 0.0) -> None:
        """Hex-socket cap screw seated in a counterbore."""
        s, x, y = self.win(u - 2.4 * r, u + 2.4 * r, v - 2.4 * r, v + 2.4 * r)
        dx, dy = x - u, y - v
        d = np.hypot(dx, dy)
        a = np.arctan2(dy, dx) + spin
        hexr = 0.46 * r / np.cos((a + math.pi / 6) % (math.pi / 3) - math.pi / 6)
        ring = np.exp(-((d - r * 1.22) / (0.20 * r)) ** 2)
        head = d < r
        sock = np.clip((hexr - d) / (0.10 * r), 0, 1)
        rim = np.exp(-((d - r * 0.90) / (0.12 * r)) ** 2)
        self.cav[s] = np.maximum(self.cav[s], np.maximum(np.maximum(ring * 0.90, sock * 0.95), 0.28 * np.exp(-((d / (1.9 * r)) ** 2)) * (~head)))
        self.hi[s] = np.maximum(self.hi[s], rim * np.clip(0.55 + 0.45 * dy / r, 0.1, 1) * (1 - sock))
        self.mm[s] += 0.55 * np.clip((r - d) / (0.15 * r), 0, 1) - 0.9 * sock - 0.35 * ring

    def dimple(self, u: float, v: float, r: float) -> None:
        """Recessed bolt hole painted in the surrounding finish: soft shading, no contrasting hardware."""
        s, x, y = self.win(u - 2.2 * r, u + 2.2 * r, v - 2.2 * r, v + 2.2 * r)
        d = np.hypot(x - u, y - v)
        bowl = np.clip(1 - (d / r) ** 2, 0, 1)
        upper = np.clip(0.5 + 0.5 * (y - v) / r, 0, 1)
        rim = np.exp(-((d - 1.05 * r) / (0.16 * r)) ** 2)
        self.cav[s] = np.maximum(self.cav[s], np.maximum(0.62 * np.sqrt(bowl) * (0.55 + 0.45 * upper), 0.10 * np.exp(-((d / (1.8 * r)) ** 2))))
        self.hi[s] = np.maximum(self.hi[s], 0.55 * rim * (1 - upper))
        self.mm[s] -= 0.9 * np.sqrt(bowl)

    def recess(self, cu: float, cv: float, hu: float, hv: float, r: float, mm: float = 0.8, w: float = 0.0011, tone: float = 0.0) -> None:
        """Recessed access frame with a dark upper lip and lit lower lip."""
        pad = 6 * w
        s, u, v = self.win(cu - hu - pad, cu + hu + pad, cv - hv - pad, cv + hv + pad)
        sdf = rrect(u, v, cu, cv, hu, hv, r)
        self.groove(s, sdf, w, mm=0.25)
        ins = np.clip(-sdf / (1.2 * w), 0, 1)
        self.mm[s] -= mm * ins
        self.cav[s] = np.maximum(self.cav[s], ins * 0.26 * np.exp(np.minimum(sdf, 0) / (5 * w)))
        if tone:
            self.tone[s] = np.maximum(self.tone[s], ins * tone)

    def rib(self, cu: float, cv: float, hu: float, hv: float, mm: float = 1.3) -> None:
        """Pressed pill-shaped stiffener, the ReStock tank motif."""
        r = min(hu, hv)
        s, u, v = self.win(cu - hu - 3 * r, cu + hu + 3 * r, cv - hv - 3 * r, cv + hv + 3 * r)
        sdf = rrect(u, v, cu, cv, hu, hv, r)
        body = np.clip(-sdf / (0.8 * r), 0, 1)
        self.mm[s] += mm * np.sqrt(np.clip(1 - (1 - body) ** 2, 0, 1))
        self.cav[s] = np.maximum(self.cav[s], 0.58 * np.exp(-((np.maximum(sdf, 0) + 0.0002) / (0.55 * r)) ** 2) * (sdf > -0.0002))
        self.hi[s] = np.maximum(self.hi[s], 0.62 * np.clip((body - 0.45) / 0.4, 0, 1))

    def text(self, text: str, cu: float, cv: float, h: float, *, rot90: bool = False, layer: str = "ink", gain: float = 1.0) -> None:
        g = _text_mask(text)
        if rot90:
            g = np.rot90(g)
        gh, gw = g.shape
        lines = text.count("\n") + 1
        hv = 0.5 * h * lines * (1.42 if lines > 1 else 1.0)
        hu = hv * gw / gh
        if rot90:
            hu, hv = 0.5 * h, 0.5 * h * gh / gw
        s, u, v = self.win(cu - hu, cu + hu, cv - hv, cv + hv)
        x = np.clip((u - (cu - hu)) / (2 * hu) * (gw - 1), 0, gw - 1.001)
        y = np.clip((v - (cv - hv)) / (2 * hv) * (gh - 1), 0, gh - 1.001)
        xi, yi = x.astype(int), y.astype(int)
        fx, fy = x - xi, y - yi
        m = (g[yi, xi] * (1 - fx) + g[yi, xi + 1] * fx) * (1 - fy) + (g[yi + 1, xi] * (1 - fx) + g[yi + 1, xi + 1] * fx) * fy
        tgt = getattr(self, layer)
        tgt[s] = np.maximum(tgt[s], m * gain)
        pad = 0.7 * h
        s, u, v = self.win(cu - hu - 2 * pad, cu + hu + 2 * pad, cv - hv - 2 * pad, cv + hv + 2 * pad)
        self.keep[s] = np.maximum(self.keep[s], np.clip(1.5 - rrect(u, v, cu, cv, hu + 0.4 * pad, hv + 0.4 * pad, 0.3 * pad) / (0.5 * pad), 0, 1))

    def hatch_panel(self, cu: float, cv: float, hu: float, hv: float, r: float, pitch: float, slope: float = 1.0) -> None:
        """Pale diagonal 'keep clear' stripes, as on ReStock's radial chute covers."""
        s, u, v = self.win(cu - hu, cu + hu, cv - hv, cv + hv)
        sdf = rrect(u, v, cu, cv, hu, hv, r)
        ph = ((u * slope + v) / pitch) % 1.0
        edge = np.clip((0.25 - np.abs(ph - 0.5)) * pitch * 0.7 * self.ppm + 0.5, 0, 1)
        self.tone[s] = np.maximum(self.tone[s], edge * np.clip(-sdf * self.ppm, 0, 1))

    def chips(self, n: int, seed: int, box: tuple[float, float, float, float]) -> None:
        """Sparse paint nicks and hairline scuffs."""
        rng = np.random.default_rng(seed)
        for _ in range(n):
            cu, cv = rng.uniform(box[0], box[1]), rng.uniform(box[2], box[3])
            if self.keep[self.win(cu, cu, cv, cv)[0]].max() > 0:
                continue
            r, asp, th = rng.uniform(0.0005, 0.0012), rng.uniform(1.0, 4.5), rng.uniform(0, math.pi)
            s, u, v = self.win(cu - 5 * r, cu + 5 * r, cv - 5 * r, cv + 5 * r)
            x, y = (u - cu) * math.cos(th) + (v - cv) * math.sin(th), -(u - cu) * math.sin(th) + (v - cv) * math.cos(th)
            d = np.hypot(x / asp, y) / (0.5 * r)
            self.hi[s] = np.maximum(self.hi[s], 0.55 * np.clip(1.5 - d, 0, 1))
            self.cav[s] = np.maximum(self.cav[s], 0.30 * np.exp(-((d - 1.8) / 0.6) ** 2))

    def images(self, name: str) -> DetailImages:
        paint = np.stack([self.cav, self.hi, self.ink, self.tone], axis=-1).clip(0, 1)
        img = bpy.data.images.new(f"{name}_PAINT", self.w, self.h, alpha=True)
        img.alpha_mode = "CHANNEL_PACKED"
        img.colorspace_settings.name = "Non-Color"
        img.pixels.foreach_set(paint.astype(np.float32).ravel())
        img.update()
        hgt = bpy.data.images.new(f"{name}_HEIGHT", self.w, self.h, alpha=False, float_buffer=True)
        hgt.colorspace_settings.name = "Non-Color"
        buf = np.ones((self.h, self.w, 4), dtype=np.float32)
        buf[:, :, 0], buf[:, :, 1], buf[:, :, 2] = self.mm, self.keep, 0.0
        hgt.pixels.foreach_set(buf.ravel())
        hgt.update()
        return DetailImages(img, hgt, (self.u0, self.v0), (self.w / self.ppm, self.h / self.ppm))


# ---------------------------------------------------------------------------
# Radial canvases (u = X, v = Z, seen from outside)
# ---------------------------------------------------------------------------


def _walk(fn, n: int) -> list[K.Vec2]:
    """`n` points evenly spaced along a closed curve given as `fn(angle) -> (u, v)`."""
    pts = np.array([fn(2 * math.pi * i / 720) for i in range(721)])
    s = np.concatenate([[0], np.cumsum(np.hypot(*np.diff(pts, axis=0).T))])
    t = np.linspace(0, s[-1], n, endpoint=False)
    return list(zip(np.interp(t, s, pts[:, 0]), np.interp(t, s, pts[:, 1])))


def _ray_curve(spec: K.RadialPodSpec, level):
    zc = spec.ap_mid_z_m

    def fn(a: float) -> K.Vec2:
        lo, hi = 1e-4, 0.6
        for _ in range(40):
            mid = 0.5 * (lo + hi)
            if level(mid * math.sin(a), zc + mid * math.cos(a)) < 0:
                lo = mid
            else:
                hi = mid
        return (lo * math.sin(a), zc + lo * math.cos(a))
    return fn


def radial_canvases(spec: K.RadialPodSpec) -> dict[str, DetailImages]:
    s = spec.width_m / 0.240
    hw, hl = 0.5 * spec.width_m + 0.004, 0.5 * spec.length_m + 0.004
    ppm = 5200 / s
    zc, ahw, ahl = spec.ap_mid_z_m, spec.ap_half_w_m, spec.ap_half_l_m
    zlo, zhi = spec.ap_z_min_m, spec.ap_z_max_m
    b0, b1 = spec.band_z_m

    c = Canvas(-hw, hw, -hl, hl, ppm)
    f, u, v = c.full()
    sdf = rrect(u, v, 0.0, zc, ahw, ahl, spec.ap_corner_r_m)
    c.groove(f, sdf - spec.collar_w_m, 0.0010 * s, mm=0.5)
    shell_edge = _ray_curve(spec, lambda x, z: K.radial_aperture_sdf(spec, x, z) - spec.collar_w_m - 0.0062 * s)
    for p in _walk(shell_edge, 34):  # Fasteners run down the flanks only; the face above the doors stays clean
        if abs(p[1] - zc) < 0.72 * ahl:
            c.rivet(*p, 0.00115 * s)
    for p in _walk(_ray_curve(spec, lambda x, z: K.radial_outline_sdf(spec, x, z) + 0.42 * spec.ledge_w_m), 22):
        c.dimple(*p, 0.0021 * s)
    for zz in (zlo + 0.32 * (zhi - zlo), zlo + 0.76 * (zhi - zlo)):  # Flank butt joints
        for sx in (-1, 1):
            c.seam_line(sx * (ahw + spec.collar_w_m), zz, sx * hw, zz, 0.0009 * s, mm=0.35)
    z_aft = zlo - spec.collar_w_m
    room = z_aft + 0.5 * spec.length_m - spec.ledge_w_m
    c.text(spec.code, 0.0, z_aft - 0.32 * room, 0.0130 * s)
    c.text("OOPS AEROSPACE", 0.0, z_aft - 0.52 * room, 0.0040 * s)

    # Doors: fastener rows, latches, keep-clear hatching, stencils
    ins = 0.0062 * s
    for sx in (-1, 1):
        n = 11
        for i in range(n):
            zz = zlo + ins + 0.012 * s + (zhi - zlo - 2 * ins - 0.024 * s) * i / (n - 1)
            if not b0 - 0.004 * s < zz < b1 + 0.004 * s:
                c.rivet(sx * (ahw - ins - K.SEAM_M), zz, 0.00115 * s)
                if i not in (3, 4):
                    c.rivet(sx * (0.0055 * s), zz, 0.00095 * s)
        for i in range(4):
            xx = sx * (0.016 + 0.0125 * i) * s
            c.rivet(xx, zlo + ins, 0.00115 * s)
            c.rivet(xx, zhi - ins, 0.00115 * s)
        for zz in (b0, b1):
            c.seam_line(sx * 0.0012, zz, sx * (ahw - 0.0024), zz, 0.0008 * s, mm=0.25, dark=0.6)
        c.hatch_panel(sx * 0.5 * (ahw + 0.004 * s), 0.5 * (zlo + b0) + 0.022 * s, 0.5 * ahw - 0.0125 * s, 0.5 * (b0 - zlo) - 0.036 * s,
                      0.006 * s, 0.0165 * s, slope=sx * -1.0)
    zl = zlo + 0.034 * s
    c.recess(0.030 * s, zl, 0.0135 * s, 0.0082 * s, 0.0022 * s, mm=0.7, tone=0.55)
    c.rib(0.030 * s, zl, 0.0075 * s, 0.0017 * s, 0.9)
    c.text("REPACK", 0.030 * s, zl - 0.0128 * s, 0.0044 * s)
    c.text("PARACHUTE\nKEEP CLEAR", -0.034 * s, zl - 0.0010 * s, 0.0042 * s)
    for zz in (zlo + 0.30 * (b0 - zlo), zlo + 0.52 * (b0 - zlo)):
        c.bolt(0.0100 * s, zz, 0.0026 * s)
    c.chips(20, 11, (-0.9 * hw, 0.9 * hw, -0.9 * hl, zhi))

    maps = {"outer": c.images(f"PRS_{spec.code}_outer")}
    for role in spec.roles:  # Role canvas = same relief, role-specific ink on the band
        r = Canvas(-hw, hw, -hl, hl, ppm)
        r.cav, r.hi, r.mm = c.cav, c.hi, c.mm
        zt = 0.5 * (b0 + b1)
        r.text(role.role.upper(), -0.5 * ahw, zt, 0.0098 * s)
        r.text(spec.nickname.upper(), 0.5 * ahw, zt, 0.0064 * s)
        if role.role == "drag":
            _, uu, vv = r.full()
            pitch = 0.0290 * s
            ph = ((vv + np.abs(uu)) / pitch) % 1.0
            r.tone = np.clip((0.25 - np.abs(ph - 0.5)) * pitch * 0.7 * ppm + 0.5, 0, 1).astype(np.float32)
            plate = np.minimum(rrect(uu, vv, -0.5 * ahw, zt, 0.0255 * s, 0.0078 * s, 0.002 * s),
                               rrect(uu, vv, 0.5 * ahw, zt, 0.0255 * s, 0.0078 * s, 0.002 * s))
            r.tone *= np.clip(plate * ppm, 0, 1)
        maps[f"role_{role.role}"] = r.images(f"PRS_{spec.code}_role_{role.role}")

    base = Canvas(-hw, hw, -hl, hl, ppm * 0.4)  # Hull-side face: gasket groove, frame and attach bolts
    w, uu, vv = base.full()
    base.groove(w, rrect(uu, vv, 0.0, zc, ahw - 0.012 * s, ahl + 0.004 * s, 0.024 * s), 0.0016 * s, mm=0.8)
    base.groove(w, rrect(uu, vv, 0.0, zc, ahw - 0.020 * s, ahl - 0.004 * s, 0.018 * s), 0.0012 * s, mm=0.5)
    for p in _walk(_ray_curve(spec, lambda x, z: K.radial_outline_sdf(spec, x, z) + 0.022 * s), 10):
        base.dimple(*p, 0.0046 * s)
    maps["base"] = base.images(f"PRS_{spec.code}_base")

    lid = Canvas(-ahw, ahw, zlo, zhi, ppm * 0.75)
    for sx in (-1, 1):
        cx = sx * 0.5 * ahw
        lid.recess(cx, zc, 0.5 * ahw - 0.0100 * s, ahl - 0.0110 * s, 0.006 * s, mm=1.0)
        for k in range(-2, 3):
            if sx < 0 and k in (0, 1):
                continue  # Stencil goes here
            lid.rib(cx, zc + k * 0.036 * s, 0.5 * ahw - 0.0155 * s, 0.0024 * s, 1.2)
        for i in range(10):
            zz = zlo + 0.014 * s + (zhi - zlo - 0.028 * s) * i / 9
            for e in (0.0052 * s, ahw - 0.0062 * s):
                lid.rivet(sx * e, zz, 0.0012 * s)
    lid.text("REPACK\nPARACHUTE\nHERE", -0.5 * ahw, zc + 0.018 * s, 0.0044 * s)
    maps["lid"] = lid.images(f"PRS_{spec.code}_lid")

    bay = Canvas(-ahw, ahw, zlo, zhi, ppm * 0.7)
    w, uu, vv = bay.full()
    bay.groove(w, rrect(uu, vv, 0, zc, ahw - 0.018 * s, ahl - 0.018 * s, 0.010 * s), 0.0010 * s, mm=0.5)
    for p in _walk(_ray_curve(spec, lambda x, z: K.radial_aperture_sdf(spec, x, z) + 0.0135 * s), 22):
        bay.rivet(*p, 0.0012 * s)
    for k in range(8):
        a = math.pi * k / 4
        bay.bolt(0.0165 * s * math.sin(a), zc + 0.0165 * s * math.cos(a), 0.0017 * s)
    maps["bay"] = bay.images(f"PRS_{spec.code}_bay")

    bag = Canvas(-ahw, ahw, zlo, zhi, ppm * 0.75)
    _paint_bag(bag, 0.0, zc, ahw - 0.012 * s, ahl - 0.012 * s, 2, 3, s, spec)
    maps["bag"] = bag.images(f"PRS_{spec.code}_bag")
    return maps


def _paint_bag(c: Canvas, cu: float, cv: float, hu: float, hv: float, nu: int, nv: int, s: float, spec) -> None:
    """Quilting stitches, Kevlar compression straps, lacing grommets and a rigger's label."""
    f, u, v = c.full()
    for i in range(1, 2 * nu):
        x = cu - hu + 2 * hu * i / (2 * nu)
        c.groove(f, u - x, 0.0012 * s, mm=0.7, dark=0.45, glint=0.2)
    for i in range(1, 2 * nv):
        y = cv - hv + 2 * hv * i / (2 * nv)
        c.groove(f, v - y, 0.0012 * s, mm=0.7, dark=0.45, glint=0.2)
    straps = [(None, cv + k * hv * 0.5) for k in (-1, 1)] + [(cu + hu * k, None) for k in ((0.0,) if nu <= 2 else (-0.5, 0.0, 0.5))]
    for su, sv in straps:
        d = np.abs(u - su) if sv is None else np.abs(v - sv)
        t = v if sv is None else u
        w = 0.0062 * s
        body = np.clip((w - d) * c.ppm, 0, 1)
        weave = 0.5 + 0.5 * np.sin(t * 2 * math.pi / (0.0021 * s) + d * 2 * math.pi / (0.0021 * s))
        c.cav[f] = np.where(body > 0.5, 0.10 + 0.16 * weave, c.cav[f])
        c.hi[f] = np.where(body > 0.5, 0.0, c.hi[f])
        c.mm[f] = np.where(body > 0.5, 1.2 + 0.12 * weave, c.mm[f])
        stitch = np.exp(-((d - w * 0.74) / (0.0005 * s)) ** 2) * ((t / (0.0036 * s)) % 1.0 < 0.62) * body
        c.hi[f] = np.maximum(c.hi[f], stitch * 0.9)
        c.cav[f] = np.maximum(c.cav[f], 0.5 * np.exp(-((d - w * 1.1) / (0.10 * w)) ** 2))
        c.tone[f] = np.maximum(c.tone[f], body)
    c.text(f"{spec.code}\nDO NOT CUT", cu + hu * (0.25 if nu > 2 else 0.5), cv + (0.0 if nu > 2 else hv * 0.17), 0.0030 * s)


# ---------------------------------------------------------------------------
# Inline canvases (u = arc length seen from outside, v = Z)
# ---------------------------------------------------------------------------


def _bay_stencil_u(spec: K.InlineWaferSpec) -> float:
    """Centre of the double-width tray panel that `housing_mesh.inline_bay` leaves free of ribs."""
    return math.radians(K.BAY_STENCIL_FRAC * spec.bay_half_arc_deg) * spec.drum_r_m


def inline_canvases(spec: K.InlineWaferSpec) -> dict[str, DetailImages]:
    big = spec.diameter_m > 1.0
    s = 1.0 if big else 0.72
    rd, hh, zo, tb = spec.drum_r_m, spec.half_h_m, spec.bay_half_z_m, spec.band_half_z_m
    zb = hh - spec.flange_h_m
    span = math.pi * rd * 1.04
    ppm = 2700 if big else 4200
    uo = lambda deg: -math.radians(deg) * rd  # noqa: E731
    half = spec.bay_half_arc_deg

    c = Canvas(-span, span, -hh - 0.002, hh + 0.002, ppm)
    n_bolt = 24 if big else 16
    for k in range(-n_bolt // 2, n_bolt // 2 + 1):
        for sz in (-1, 1):
            c.bolt(uo((k + 0.5) * 360 / n_bolt), sz * (hh - 0.5 * spec.flange_h_m), 0.0040 * s, spin=0.4 * k)
    # Drum panels between the bay jambs, mirrored so both sides read the same
    n_pan = 6 if big else 4
    a0 = half + (6.5 if big else 13.5)
    width = (360 - 2 * a0) / n_pan
    zone_lo, zone_hi = tb + 0.0040 * s, zb - 0.0040 * s
    zm, hv = 0.5 * (zone_lo + zone_hi), 0.5 * (zone_hi - zone_lo)
    for k in range(n_pan):
        mid = a0 + (k + 0.5) * width
        mid = mid if mid <= 180 else mid - 360
        cu, hu = uo(mid), 0.5 * math.radians(width) * rd
        for sz in (-1, 1):
            c.seam_line(cu + hu, sz * tb, cu + hu, sz * zb, 0.0011 * s, mm=0.5)
            c.seam_line(cu - hu, sz * tb, cu - hu, sz * zb, 0.0011 * s, mm=0.5)
            n_r = int(2 * hu / (0.030 * s))
            for i in range(n_r + 1):
                x = cu - hu + 0.008 * s + (2 * hu - 0.016 * s) * i / n_r
                c.rivet(x, sz * (zb - 0.0062 * s), 0.0013 * s)
        ribs = int((2 * hu - 0.050 * s) / (0.0165 * s))
        lower = -zm + 0.001 * s
        if k % 2 == 0:
            for i in range(ribs):
                c.rib(cu + (i - 0.5 * (ribs - 1)) * 0.0165 * s, lower, 0.0044 * s, hv - 0.0085 * s, 1.5)
            c.text(spec.code, cu, zm - 0.004 * s, 0.0170 * s)
        else:
            c.recess(cu, lower, hu - 0.030 * s, hv - 0.0090 * s, 0.006 * s, mm=0.8, tone=0.45)
            for i in range(5):
                for e in (-1, 1):
                    c.rivet(cu + (hu - 0.036 * s) * (i - 2) / 2, lower + e * (hv - 0.0135 * s), 0.0013 * s)
            for i in range(ribs):
                c.rib(cu + (i - 0.5 * (ribs - 1)) * 0.0165 * s, zm - 0.001 * s, 0.0044 * s, hv - 0.0085 * s, 1.5)
    w, u, v = c.win(-span, span, -tb - 0.008, tb + 0.008)
    off_bay = (np.abs(u) > -uo(half)).astype(np.float32)
    for sz in (-1, 1):
        c.groove(w, sz * v - tb, 0.0010 * s, mm=0.35, dark=0.7, mask=off_bay)
    # LED access frame
    ul, lr = uo(spec.led_azimuth_deg), spec.led_hole_r_m
    w, u, v = c.win(ul - 3 * lr, ul + 3 * lr, -3 * lr, 3 * lr)
    c.groove(w, np.hypot(u - ul, v) - lr * 1.34, 0.0008 * s, mm=0.3)
    c.text("STATUS", ul, tb + 0.0085 * s, 0.0052 * s)
    # Bay surround + doors
    umax = -uo(half)
    w, u, v = c.win(-umax - 0.02, umax + 0.02, -zb, zb)
    ins = 0.0075 * s
    for side in (-1, 1):
        cu = side * 0.5 * umax
        nx = 9 if big else 6
        for i in range(nx):
            x = side * (0.010 * s + (umax - 0.022 * s) * i / (nx - 1))
            for e in (-1, 1):
                c.rivet(x, e * (zo - ins), 0.0013 * s)
        for zz in (-0.62 * zo, 0.62 * zo):
            c.rivet(side * (umax - ins), zz, 0.0013 * s)
        for sz in (-1, 1):
            c.seam_line(side * 0.0014, sz * tb, side * (umax - 0.0026), sz * tb, 0.0009 * s, mm=0.25, dark=0.6)
        zu, hu_v = 0.5 * (tb + zo), 0.5 * (zo - tb) - 0.0125 * s
        c.hatch_panel(cu, zu, 0.5 * umax - 0.026 * s, hu_v, 0.005 * s, 0.0230 * s, slope=side * 1.0)
    c.recess(0.052 * s, -0.5 * (tb + zo) + 0.002 * s, 0.0230 * s, 0.0110 * s, 0.003 * s, mm=0.8, tone=0.55)
    c.rib(0.052 * s, -0.5 * (tb + zo) + 0.002 * s, 0.0130 * s, 0.0024 * s, 1.0)
    c.text("REPACK\nPARACHUTE HERE", 0.140 * s, -0.5 * (tb + zo), 0.0078 * s)
    c.text(spec.code, -0.5 * umax, -0.5 * (tb + zo), 0.0180 * s)
    for zz in (-0.5 * (tb + zo), 0.5 * (tb + zo)):
        c.bolt(0.0120 * s, zz, 0.0036 * s)
        c.bolt(-0.0120 * s, zz, 0.0036 * s)
    c.chips(70 if big else 40, 7, (-span, span, -zb, zb))
    maps = {"outer": c.images(f"PRS_{spec.code}_outer")}

    for role in spec.roles:
        r = Canvas(-span, span, -hh - 0.002, hh + 0.002, ppm)
        r.cav, r.hi, r.mm = c.cav, c.hi, c.mm
        for x in (-0.5 * umax, 0.5 * umax):
            r.text(role.role.upper() if x > 0 else spec.nickname.upper(), x, 0.0, 0.0165 * s)
        for k in range(n_pan):
            mid = a0 + (k + 0.5) * width
            r.text(f"{role.role.upper()}  PARACHUTE", uo(mid if mid <= 180 else mid - 360), 0.0, 0.0130 * s)
        maps[f"role_{role.role}"] = r.images(f"PRS_{spec.code}_role_{role.role}")

    ro = spec.r_out_m
    cap = Canvas(-ro, ro, -ro, ro, 1150 if big else 1900)
    w, u, v = cap.full()
    rr = np.hypot(u, v)
    r_in = 0.5 * spec.free_iva_bore_m or 0.075
    for rad in (ro - 0.046 * s, r_in + 0.022 * s):
        cap.groove(w, rr - rad, 0.0016 * s, mm=0.6)
    for k in range(n_bolt):
        a = 2 * math.pi * k / n_bolt
        cap.bolt((ro - 0.023 * s) * math.sin(a), (ro - 0.023 * s) * math.cos(a), 0.0062 * s)
    for k in range(12):
        a = 2 * math.pi * (k + 0.5) / 12
        s_, c_ = math.sin(a), math.cos(a)
        cap.seam_line((r_in + 0.022 * s) * s_, (r_in + 0.022 * s) * c_, (ro - 0.046 * s) * s_, (ro - 0.046 * s) * c_, 0.0014 * s)
        cap.rivet((r_in + 0.011 * s) * s_, (r_in + 0.011 * s) * c_, 0.0024 * s)
    maps["cap"] = cap.images(f"PRS_{spec.code}_cap")

    lid = Canvas(-umax, umax, -zo, zo, ppm)
    for side in (-1, 1):
        cu = side * 0.5 * umax
        lid.recess(cu, 0.0, 0.5 * umax - 0.013 * s, zo - 0.013 * s, 0.007 * s, mm=1.0)
        n = 7 if big else 5
        for i in range(n):
            x = cu + (i - 0.5 * (n - 1)) * (umax - 0.060 * s) / n
            if not (side < 0 and abs(i - 0.5 * (n - 1)) < 1.6):
                lid.rib(x, 0.0, 0.0034 * s, zo - 0.022 * s, 1.4)
        for i in range(11):
            for e in (-1, 1):
                lid.rivet(cu + (0.5 * umax - 0.009 * s) * (i - 5) / 5, e * (zo - 0.0070 * s), 0.0014 * s)
    lid.text("REPACK\nPARACHUTE\nHERE", -0.5 * umax, 0.0, 0.0125 * s)
    maps["lid"] = lid.images(f"PRS_{spec.code}_lid")

    bay = Canvas(-umax * 1.02, umax * 1.02, -zo, zo, ppm * 0.8)
    for i in range(17):
        for e in (-1, 1):
            bay.rivet(umax * 0.90 * (i - 8) / 8, e * (zo - 0.022 * s), 0.0016 * s)
    for k in range(8):
        a = math.pi * k / 4
        bay.bolt(0.0205 * s * math.sin(a), 0.0205 * s * math.cos(a), 0.0022 * s)
    bay.text("REPACK\nPARACHUTE\nHERE", _bay_stencil_u(spec), 0.0, 0.0125 * s)
    maps["bay"] = bay.images(f"PRS_{spec.code}_bay")

    bag = Canvas(-umax, umax, -zo, zo, ppm * 0.9)
    _paint_bag(bag, 0.0, 0.0, umax - 0.020 * s, zo - 0.015 * s, 4, 1, s * 1.25, spec)
    maps["bag"] = bag.images(f"PRS_{spec.code}_bag")
    return maps


def build_detail_maps(spec: K.RadialPodSpec | K.InlineWaferSpec) -> dict[str, DetailImages]:
    return radial_canvases(spec) if isinstance(spec, K.RadialPodSpec) else inline_canvases(spec)
