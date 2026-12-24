"""ALR-12 footpad CAD: 300 mm 8-spoke dish, segmented tread, captive-ball yoke. One mesh for every pose."""

from __future__ import annotations

import math

import bpy
from mathutils import Matrix

import cad
import kinematics as K

SPOKES = 8


def _spoke(p: cad.Part, az: float) -> None:
    """Drafted radial web, wide at the hub and slim at the rim (tops 1 mm under the rim plane)."""
    r0, r1, top, bot = 0.044, 0.132, K.PAD_RIM_Z - 0.001, K.PAD_BASE_Z + 0.006
    bm = p._new()
    ends, flat = [], []
    for r, h in ((r0, 0.0150), (r1, 0.0085)):
        pts = ((h, bot), (h * 0.62, top), (-h * 0.62, top), (-h, bot))      # base and ends are buried in the dish
        ends.append([bm.verts.new((r, y, z)) for y, z in pts])
        slant = math.dist(pts[0], pts[1])
        flat.append((h * 0.62 + slant, h * 0.62, -h * 0.62, -h * 0.62 - slant))
    org = cad.island()
    for k in range(3):
        p._face(bm, [ends[0][k], ends[0][k + 1], ends[1][k + 1], ends[1][k]],
                [(r0, flat[0][k]), (r0, flat[0][k + 1]), (r1, flat[1][k + 1]), (r1, flat[1][k])], "foot", org, p.dens)
    p._merge(bm, Matrix.Rotation(az, 4, "Z"))


def _tread(p: cad.Part, a0: float, a1: float, n: int = 3) -> None:
    """One rubber sole pad: planar contact face, outer wall and gap walls; top is buried in the dish."""
    r0, r1, z0, z1 = 0.040, K.PAD_R - 0.003, K.PAD_SOLE_Z, K.PAD_BASE_Z + 0.006
    bm = p._new()
    ang = [math.radians(a0 + (a1 - a0) * i / n) for i in range(n + 1)]
    lo0 = [bm.verts.new((r0 * math.cos(a), r0 * math.sin(a), z0)) for a in ang]
    lo1 = [bm.verts.new((r1 * math.cos(a), r1 * math.sin(a), z0)) for a in ang]
    hi1 = [bm.verts.new((r1 * math.cos(a), r1 * math.sin(a), z1)) for a in ang]
    hi0 = [bm.verts.new((r0 * math.cos(ang[i]), r0 * math.sin(ang[i]), z1)) for i in (0, n)]
    org = cad.island()
    p._face(bm, lo0 + lo1[::-1], [(v.co.x, v.co.y) for v in lo0 + lo1[::-1]], "tread", org, p.dens)
    org, w = cad.island(), r1 * (ang[1] - ang[0])
    for i in range(n):
        p._face(bm, [lo1[i], lo1[i + 1], hi1[i + 1], hi1[i]], [(i * w, z0), ((i + 1) * w, z0), ((i + 1) * w, z1), (i * w, z1)], "tread", org, p.dens)
    for i, h in ((0, hi0[0]), (n, hi0[1])):
        p._face(bm, [lo0[i], lo1[i], hi1[i], h], [(r0, z0), (r1, z0), (r1, z1), (r0, z1)], "tread", cad.island(), 0.6 * p.dens)
    p._merge(bm, None)


def footpad() -> bpy.types.Mesh:
    """Origin on the ankle ball; +Z = spoked top normal, contact sole at PAD_SOLE_Z."""
    p = cad.Part("Footpad")
    rim, base, r = K.PAD_RIM_Z, K.PAD_BASE_Z, K.PAD_R
    floor = base + 0.008
    p.lathe([
        (0.0, rim - 0.0004), (0.050, rim - 0.0004), (0.055, floor, "foot_rec"), (0.125, floor), (0.131, rim), (r - 0.007, rim),
        (r, rim - 0.007), (r, base + 0.004), (0.0, base + 0.004),
    ], 32, "foot", cuts={7: 0.35})
    for k in range(SPOKES):
        _spoke(p, 2 * math.pi * (k + 0.5) / SPOKES)
        _tread(p, k * 45.0 + 1.9, (k + 1) * 45.0 - 1.9)
    # Fork yoke either side of the ball: shaft swings freely between the ears from -60 to +90 deg.
    n = 6
    ear = [(K.YOKE_HALF_X, rim - 0.006)]
    ear += [(K.YOKE_TOP_Z * math.cos(a), K.YOKE_TOP_Z * math.sin(a)) for a in (math.pi * i / n for i in range(n + 1))]
    ear += [(-K.YOKE_HALF_X, rim - 0.006)]
    y1 = K.YOKE_Y1
    for s in (1.0, -1.0):
        p.prism(ear, s * K.YOKE_Y0, s * y1, "foot", open_root=True)
        p.lathe([(0.011, s * 0.031), (0.011, s * (K.YOKE_Y0 + 0.002))], 8, "pin", cad.AXIS_Y, dens=0.6)
        p.head(0.0170, s * (y1 + 0.0005), s, 0.0055, 9, cad.AXIS_Y)
    return p.mesh()
