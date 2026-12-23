#!/usr/bin/env python3
"""Pure-Python geometry & kinematics gate for the 4-part OOPS `PRS` family (runs on the real mesh tables).

    .venv/bin/python mods/OOPS_Parts/parachutes/test_kinematics.py
"""

from __future__ import annotations

from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass
import math
from pathlib import Path
import sys
import unittest

_ROOT = Path(__file__).resolve().parents[3]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from mods.OOPS_Parts.parachutes import kinematics as K  # noqa: E402
from mods.OOPS_Parts.parachutes.housing_mesh import Mesh, build_part_meshes, triangles  # noqa: E402

CYLINDERS_M = (1.25, 1.875, 2.50, 3.75, 5.00)
CELL = 0.006
# Soft goods that are meant to touch hardware (webbing bears on the pin and roller); shown only when deployed.
CONTACT_PARTS = {"RiserStrop"}
Tri = tuple[K.Vec3, K.Vec3, K.Vec3]


def _pt_tri_dist(p: K.Vec3, t: Tri) -> float:
    a, b, c = t
    ab = (b[0] - a[0], b[1] - a[1], b[2] - a[2])
    ac = (c[0] - a[0], c[1] - a[1], c[2] - a[2])
    ap = (p[0] - a[0], p[1] - a[1], p[2] - a[2])
    d1 = ab[0] * ap[0] + ab[1] * ap[1] + ab[2] * ap[2]
    d2 = ac[0] * ap[0] + ac[1] * ap[1] + ac[2] * ap[2]
    if d1 <= 0 and d2 <= 0:
        v = w = 0.0
    else:
        bp = (p[0] - b[0], p[1] - b[1], p[2] - b[2])
        d3 = ab[0] * bp[0] + ab[1] * bp[1] + ab[2] * bp[2]
        d4 = ac[0] * bp[0] + ac[1] * bp[1] + ac[2] * bp[2]
        cp = (p[0] - c[0], p[1] - c[1], p[2] - c[2])
        d5 = ab[0] * cp[0] + ab[1] * cp[1] + ab[2] * cp[2]
        d6 = ac[0] * cp[0] + ac[1] * cp[1] + ac[2] * cp[2]
        vc, vb, va = d1 * d4 - d3 * d2, d5 * d2 - d1 * d6, d3 * d6 - d5 * d4
        if d3 >= 0 and d4 <= d3:
            v, w = 1.0, 0.0
        elif d6 >= 0 and d5 <= d6:
            v, w = 0.0, 1.0
        elif vc <= 0 and d1 >= 0 and d3 <= 0:
            v, w = d1 / (d1 - d3), 0.0
        elif vb <= 0 and d2 >= 0 and d6 <= 0:
            v, w = 0.0, d2 / (d2 - d6)
        elif va <= 0 and d4 - d3 >= 0 and d5 - d6 >= 0:
            w = (d4 - d3) / ((d4 - d3) + (d5 - d6))
            v = 1.0 - w
        else:
            s = va + vb + vc
            if abs(s) < 1e-30:
                v = w = 0.0
            else:
                v, w = vb / s, vc / s
    q = (a[0] + ab[0] * v + ac[0] * w, a[1] + ab[1] * v + ac[1] * w, a[2] + ab[2] * v + ac[2] * w)
    return math.dist(p, q)


def _cells(lo: list[float], hi: list[float]):
    r = [range(math.floor(lo[a] / CELL), math.floor(hi[a] / CELL) + 1) for a in range(3)]
    return ((i, j, k) for i in r[0] for j in r[1] for k in r[2])


class TriHash:
    """Uniform hash over triangle AABBs padded by `pad`; only covers the `lo..hi` region of interest."""

    def __init__(self, tris: list[Tri], pad: float, lo: list[float], hi: list[float]) -> None:
        self.tris, self.pad = tris, pad
        self.grid: dict[tuple[int, int, int], list[int]] = defaultdict(list)
        for i, t in enumerate(tris):
            a = [max(lo[k], min(v[k] for v in t) - pad) for k in range(3)]
            b = [min(hi[k], max(v[k] for v in t) + pad) for k in range(3)]
            if all(a[k] <= b[k] for k in range(3)):
                for c in _cells(a, b):
                    self.grid[c].append(i)

    def dist(self, p: K.Vec3) -> float:
        best = self.pad
        for i in self.grid.get((math.floor(p[0] / CELL), math.floor(p[1] / CELL), math.floor(p[2] / CELL)), ()):
            best = min(best, _pt_tri_dist(p, self.tris[i]))
        return best


def _samples(m: Mesh, step: float = 0.004) -> list[K.Vec3]:
    out = list(m.verts)
    seen: set[tuple[int, int]] = set()
    for f in m.faces:
        for a, b in zip(f, (*f[1:], f[0])):
            key = (min(a, b), max(a, b))
            if key in seen:
                continue
            seen.add(key)
            p, q = m.verts[a], m.verts[b]
            n = int(math.dist(p, q) / step)
            out += [tuple(p[k] + (q[k] - p[k]) * i / (n + 1) for k in range(3)) for i in range(1, n + 1)]  # type: ignore[misc]
    return out


def _bounds(pts: list[K.Vec3], pad: float = 0.0) -> tuple[list[float], list[float]]:
    return [min(p[k] for p in pts) - pad for k in range(3)], [max(p[k] for p in pts) + pad for k in range(3)]


def min_clearance(a: Mesh, b: Mesh, pad: float = 0.0035) -> float:
    """Two-way sampled surface distance, saturating at `pad`."""
    best = pad
    for s, t in ((a, b), (b, a)):
        lo, hi = _bounds(s.verts, pad)
        grid = TriHash(triangles(t), pad, lo, hi)
        tlo, thi = _bounds(t.verts, pad)
        for p in _samples(s):
            if all(tlo[k] <= p[k] <= thi[k] for k in range(3)):
                best = min(best, grid.dist(p))
    return best


def open_edges(m: Mesh) -> int:
    """Edges not shared by exactly two faces with opposite winding."""
    fwd: dict[tuple[int, int], int] = defaultdict(int)
    for f in m.faces:
        for a, b in zip(f, (*f[1:], f[0])):
            fwd[(a, b)] += 1
    return sum(1 for (a, b), n in fwd.items() if n != 1 or fwd.get((b, a), 0) != 1)


def _clip_area(t0: list[K.Vec2], t1: list[K.Vec2]) -> float:
    """Convex intersection area of two 2D triangles (Sutherland-Hodgman)."""
    def ccw(t: list[K.Vec2]) -> list[K.Vec2]:
        ar = (t[1][0] - t[0][0]) * (t[2][1] - t[0][1]) - (t[2][0] - t[0][0]) * (t[1][1] - t[0][1])
        return t if ar > 0 else t[::-1]
    poly, clip = ccw(t0), ccw(t1)
    for i in range(3):
        a, b = clip[i], clip[(i + 1) % 3]
        side = lambda p: (b[0] - a[0]) * (p[1] - a[1]) - (b[1] - a[1]) * (p[0] - a[0])  # noqa: B023,E731
        out: list[K.Vec2] = []
        for j, p in enumerate(poly):
            q = poly[(j + 1) % len(poly)]
            sp, sq = side(p), side(q)
            if sp >= 0:
                out.append(p)
            if sp * sq < 0:
                u = sp / (sp - sq)
                out.append((p[0] + (q[0] - p[0]) * u, p[1] + (q[1] - p[1]) * u))
        poly = out
        if len(poly) < 3:
            return 0.0
    return 0.5 * abs(sum(p[0] * q[1] - q[0] * p[1] for p, q in zip(poly, poly[1:] + poly[:1])))


def coplanar_overlaps(meshes: dict[str, Mesh], tol: float = 0.0004) -> list[tuple[str, str]]:
    """Every pair of near-parallel triangles closer than `tol` whose projections overlap by > 0.05 mm^2."""
    recs, grid = [], defaultdict(list)
    for name, m in meshes.items():
        for k in range(len(m.faces)):
            for t in triangles(m, [k]):
                e1 = [t[1][i] - t[0][i] for i in range(3)]
                e2 = [t[2][i] - t[0][i] for i in range(3)]
                n = [e1[1] * e2[2] - e1[2] * e2[1], e1[2] * e2[0] - e1[0] * e2[2], e1[0] * e2[1] - e1[1] * e2[0]]
                ln = math.sqrt(sum(c * c for c in n))
                if ln < 1e-9:
                    continue
                n = [c / ln for c in n]
                lo, hi = _bounds(list(t), tol)
                recs.append((name, t, n))
                for c in _cells(lo, hi):
                    grid[c].append(len(recs) - 1)
    hits, seen = [], set()
    for ids in grid.values():
        for x in range(len(ids)):
            na, ta, a_n = recs[ids[x]]
            for y in range(x + 1, len(ids)):
                nb, tb, b_n = recs[ids[y]]
                if abs(a_n[0] * b_n[0] + a_n[1] * b_n[1] + a_n[2] * b_n[2]) < 0.9995:
                    continue
                if max(abs(sum(a_n[k] * (p[k] - ta[0][k]) for k in range(3))) for p in tb) > tol:
                    continue
                if (ids[x], ids[y]) in seen:
                    continue
                seen.add((ids[x], ids[y]))
                ax = max(range(3), key=lambda k: abs(a_n[k]))  # noqa: B023
                u, v = (ax + 1) % 3, (ax + 2) % 3
                if _clip_area([(p[u], p[v]) for p in ta], [(p[u], p[v]) for p in tb]) > 5e-8:
                    hits.append((na, nb))
    return hits


@dataclass
class PartReport:
    code: str
    tris: int
    open_edges: dict[str, int]
    min_gap: float
    min_pair: str
    coplanar: list[tuple[str, str]]
    sweep_min_gap: float
    hull_clear: dict[str, float]
    body_penetrations: int
    y_range: tuple[float, float]
    y_doors_open: tuple[float, float]
    skirt_float: dict[float, float]


def _solid_penetration(spec, p: K.Vec3) -> bool:
    """Exact inside-the-housing test for swept door points (crown/flange heightfield or drum/flange radii)."""
    x, y, z = p
    if isinstance(spec, K.RadialPodSpec):
        if K.radial_outline_sdf(spec, x, z) > 0.0 or K.radial_aperture_sdf(spec, x, z) < 0.0:
            return False
        return -y < K.radial_crown_d(spec, x, z) - 1e-5
    r, az = math.hypot(x, y), abs(math.degrees(math.atan2(x, y)))
    if abs(z) < spec.bay_half_z_m and az < spec.bay_half_arc_deg:
        return False
    return r < (spec.r_out_m if abs(z) > spec.half_h_m - spec.flange_h_m else spec.drum_r_m) - 1e-5


def audit_part(code: str) -> PartReport:
    spec = next(s for s in K.ALL_SPECS if s.code == code)
    parts = build_part_meshes(spec)
    rigid = {k: m for k, m in parts.items() if k not in CONTACT_PARTS}
    names = list(rigid)
    gap, pair = 1.0, ""
    for i, a in enumerate(names):
        for b in names[i + 1:]:
            g = min_clearance(rigid[a], rigid[b])
            if g < gap:
                gap, pair = g, f"{a}/{b}"

    static = [rigid[n] for n in ("HousingBody", "RiserBayInterior", "StatusLEDBezel", "StatusLED") if n in rigid]
    sweep, pen = 1.0, 0
    hull = {"flat": 1.0, **{f"{d:.3f}": 1.0 for d in CYLINDERS_M}}
    ys: list[float] = []
    for side, door in ((-1, rigid["HatchCover_L"]), (1, rigid["HatchCover_R"])):
        pivot, sgn = K.hinge_pivot(spec, side), K.hinge_open_sign(spec, side)
        pts = _samples(door, 0.006)
        lo, hi = _bounds(pts, 0.10)
        hashes = [TriHash(triangles(m), 0.003, lo, hi) for m in static]
        for deg in range(0, int(K.SAFETY_OPEN_DEG) + 1):
            fine = deg <= 12 or deg % 6 == 0 or deg in (105, 110)
            for p in (pts if fine else door.verts):
                q = K.rotate_about_pivot(p, pivot, sgn * deg)
                pen += _solid_penetration(spec, q)
                if fine:
                    sweep = min(sweep, *(h.dist(q) for h in hashes))
                if deg == 105:
                    ys.append(q[1])
                if isinstance(spec, K.RadialPodSpec):
                    hull["flat"] = min(hull["flat"], -q[1])
                    for d in CYLINDERS_M:
                        hull[f"{d:.3f}"] = min(hull[f"{d:.3f}"], K.hull_y_at_x(q[0], d) - q[1])

    body = rigid["HousingBody"]
    skirt = {}
    if isinstance(spec, K.RadialPodSpec):
        foot = [p for p in body.verts if p[1] > spec.tuck_m - 1e-9]
        skirt = {d: max(K.hull_y_at_x(p[0], d) - p[1] for p in foot) for d in CYLINDERS_M}
    yy = [p[1] for m in rigid.values() for p in m.verts]
    return PartReport(
        code=code, tris=sum(len(triangles(m)) for m in rigid.values()),
        open_edges={k: open_edges(m) for k, m in parts.items()}, min_gap=gap, min_pair=pair,
        coplanar=coplanar_overlaps(rigid), sweep_min_gap=sweep, hull_clear=hull, body_penetrations=pen,
        y_range=(min(yy), max(yy)), y_doors_open=(min(ys), max(ys)), skirt_float=skirt,
    )


REPORTS: dict[str, PartReport] = {}


def setUpModule() -> None:
    """Audit the four parts in parallel worker processes."""
    codes = [s.code for s in K.ALL_SPECS]
    with ProcessPoolExecutor(max_workers=4) as ex:
        REPORTS.update(zip(codes, ex.map(audit_part, codes)))
    print("\n=== PRS 4-part geometry audit (0..110 deg, real mesh tables) ===")
    for r in REPORTS.values():
        hull = f" | hull clear flat {r.hull_clear['flat'] * 1e3:.1f} mm" if r.skirt_float else ""
        print(f"  {r.code}: {r.tris} tris | open edges {sum(r.open_edges.values())} | coplanar {len(r.coplanar)} | "
              f"closed gap {r.min_gap * 1e3:.2f} mm ({r.min_pair}) | sweep gap {r.sweep_min_gap * 1e3:.2f} mm | "
              f"penetrations {r.body_penetrations}{hull}")
    for s in K.ALL_INLINE_SPECS:
        b, t = K.audit_riser_vs_stack(s)
        print(f"  {s.code}: riser clears stack above by {b * 1e3:.1f} mm base / {t * 1e3:.1f} mm top rim")
    print(flush=True)


class TestFamily(unittest.TestCase):
    def test_watertight(self) -> None:
        for r in REPORTS.values():
            for name, n in r.open_edges.items():
                self.assertEqual(n, 0, f"{r.code} {name}")

    def test_zero_coplanar_overlaps(self) -> None:
        for r in REPORTS.values():
            self.assertEqual(r.coplanar, [], r.code)

    def test_two_mm_between_distinct_submeshes(self) -> None:
        for r in REPORTS.values():
            self.assertGreaterEqual(r.min_gap, K.MIN_SURFACE_CLEAR_M - 1e-6, f"{r.code} {r.min_pair}")

    def test_door_sweep_never_touches_housing(self) -> None:
        for r in REPORTS.values():
            self.assertEqual(r.body_penetrations, 0, r.code)
            self.assertGreaterEqual(r.sweep_min_gap, 0.0015, r.code)


def _unity_yaw(p: K.Vec3, pivot: K.Vec3, deg: float) -> K.Vec3:
    """`Quaternion.AngleAxis(deg, Vector3.up)` about `pivot`, in Unity axes."""
    a = math.radians(deg)
    dx, dz = p[0] - pivot[0], p[2] - pivot[2]
    return (pivot[0] + dx * math.cos(a) + dz * math.sin(a), p[1], pivot[2] - dx * math.sin(a) + dz * math.cos(a))


class TestUnityHatchSigns(unittest.TestCase):
    def test_signs(self) -> None:
        for s in K.ALL_SPECS:
            self.assertEqual(K.unity_hatch_signs(s), (1, -1) if isinstance(s, K.RadialPodSpec) else (-1, 1), s.code)

    def test_plugin_rotation_matches_the_audited_sweep(self) -> None:
        """Both doors land on the exact poses checked above when driven the way the plugin drives them."""
        for s in K.ALL_SPECS:
            parts = build_part_meshes(s)
            for side, tag, sign in ((-1, "L", K.unity_hatch_signs(s)[0]), (1, "R", K.unity_hatch_signs(s)[1])):
                piv = K.hinge_pivot(s, side)
                for p in parts[f"HatchCover_{tag}"].verts[::17]:
                    x, y, z = K.rotate_about_pivot(p, piv, K.hinge_open_sign(s, side) * 105.0)
                    u = _unity_yaw((p[0], p[2], p[1]), (piv[0], piv[2], piv[1]), sign * 105.0)
                    self.assertLess(math.dist(u, (x, z, y)), 1e-9)


class TestRadial(unittest.TestCase):
    def test_envelope(self) -> None:
        for s, dims in zip(K.ALL_RADIAL_SPECS, ((0.24, 0.44, 0.080), (0.34, 0.62, 0.108))):
            for got, want in zip((s.width_m, s.length_m, s.depth_m), dims):
                self.assertAlmostEqual(got, want, delta=0.005)

    def test_outward_is_minus_y_like_restock(self) -> None:
        """Same sign convention as `restock-parachute-radial-1.mu`: cap in -Y, conformal skirt in +Y."""
        self.assertEqual(K.RADIAL_NODE_ATTACH, (0.0, 0.0, 0.0, 0.0, 0.0, -1.0))
        self.assertLess(K.RESTOCK_RADIAL1_CAP_Y[1], 0.0)
        self.assertGreater(K.RESTOCK_RADIAL1_BASE_Y[1], 0.0)
        for s in K.ALL_RADIAL_SPECS:
            r = REPORTS[s.code]
            self.assertAlmostEqual(r.y_range[0], -s.depth_m, delta=0.001)
            self.assertTrue(0.012 <= r.y_range[1] <= 0.022 + 1e-9)
            self.assertLess(r.y_doors_open[0], -s.depth_m)      # Doors swing away from the hull ...
            self.assertLess(r.y_doors_open[1], -0.030)          # ... and never back toward it
            self.assertLess(K.radial_crown_normal(s, 0.0, s.led_z_m)[1], -0.7)

    def test_curved_rectangle_planform(self) -> None:
        """Parallel flanks, symmetric ends, rounded corners: neither an egg nor a brick."""
        for s in K.ALL_RADIAL_SPECS:
            def half_w(z: float) -> float:
                lo, hi = 0.0, s.width_m
                for _ in range(40):
                    mid = 0.5 * (lo + hi)
                    lo, hi = (mid, hi) if K.radial_outline_sdf(s, mid, z) < 0.0 else (lo, mid)  # noqa: B023
                return lo
            hl = 0.5 * s.length_m
            for f in (0.0, 0.35, 0.65):
                self.assertAlmostEqual(half_w(f * hl), 0.5 * s.width_m, places=6)
            for f in (0.5, 0.8, 0.95):
                self.assertAlmostEqual(half_w(f * hl), half_w(-f * hl), places=9)
            self.assertLess(half_w(0.97 * hl), 0.40 * s.width_m)
            self.assertLess(s.shoulder_w_m, s.corner_r_m - s.ledge_w_m + 1e-9)  # Shoulders never crease in the corners

    def test_door_hull_clearance_flat_and_cylinders(self) -> None:
        for s in K.ALL_RADIAL_SPECS:
            for hull, clear in REPORTS[s.code].hull_clear.items():
                self.assertGreaterEqual(clear, 0.030, f"{s.code} hull {hull}")

    def test_skirt_never_floats_off_a_curved_hull(self) -> None:
        for s in K.ALL_RADIAL_SPECS:
            for d, gap in REPORTS[s.code].skirt_float.items():
                self.assertLessEqual(gap, 0.0002, f"{s.code} on {d} m")


class TestInline(unittest.TestCase):
    def test_envelope_and_bore(self) -> None:
        for s, dims in zip(K.ALL_INLINE_SPECS, ((0.625, 0.140, 0.0), (1.250, 0.200, 0.660))):
            self.assertEqual((s.diameter_m, s.height_m, s.free_iva_bore_m), dims)
        self.assertGreater(K.PRS_I12.bay_inner_r_m, K.DOCKING_PORT_2_RECESSED_HATCH_MAX_R_M + 0.05)

    def test_canopy_root_sits_at_open_bay_mouth(self) -> None:
        for s in K.ALL_INLINE_SPECS:
            x, y, z = K.inline_canopy_root(s)
            self.assertEqual((x, y, z), (0.0, s.fairlead_y_m, s.fairlead_z_m))
            self.assertGreater(y, s.r_out_m)                    # Outside the wall on the bay (+Y) side
            self.assertLessEqual(z + s.roller_r_m, s.half_h_m)  # Roller stays under the stack plane
            self.assertGreaterEqual(z - s.roller_r_m, s.bay_half_z_m)
            self.assertGreater(REPORTS[s.code].y_doors_open[1], s.drum_r_m)  # Doors open toward the same +Y side

    def test_riser_clears_stack_above(self) -> None:
        for s in K.ALL_INLINE_SPECS:
            base, top = K.audit_riser_vs_stack(s)
            if s.diameter_m > 1.0:
                self.assertGreaterEqual(base, 0.020)
                self.assertGreaterEqual(top, 0.180)
            else:
                self.assertGreater(base, 0.008)


if __name__ == "__main__":
    unittest.main(verbosity=2)
