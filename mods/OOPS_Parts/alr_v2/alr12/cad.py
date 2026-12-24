"""bmesh helpers for the ALR-12 CAD modules: every shell is built with its own clean UV islands.

UVs are authored in metres times a texel-density weight, one island per grid cell far apart; uv_bake.py
packs them. Lathes unroll to straight strips (grain stays aligned), flat faces project undistorted.
"""

from __future__ import annotations

import itertools
import math

import bmesh
import bpy
from mathutils import Matrix, Vector

MATS = ("shell", "barrel", "band", "mech", "recess", "rubber", "tread", "titanium", "steel", "pin", "hose", "foot", "foot_rec", "bolt")
SPLIT_DEG = 34.0
AXIS_Y = Matrix.Rotation(-math.pi / 2, 4, "X")   # maps lathe +Z onto +Y
CELL = 2.5
_ISLAND = itertools.count()


def slot(name: str) -> int:
    return MATS.index(name)


def island() -> tuple[float, float]:
    """Origin of a fresh, isolated UV cell."""
    k = next(_ISLAND)
    return (k % 24) * CELL, (k // 24) * CELL


class Part:
    """Accumulates shells into one rigid mesh with shared material slots and per-shell UV islands."""

    def __init__(self, name: str, dens: float = 1.0) -> None:
        self.name, self.dens = name, dens
        self.bm = self._new()

    @staticmethod
    def _new() -> bmesh.types.BMesh:
        bm = bmesh.new()
        bm.loops.layers.uv.new("UVMap")
        bm.loops.layers.uv.new("Detail")      # unit-disc coordinates on bolt caps, bake-time only
        return bm

    def _face(self, bm: bmesh.types.BMesh, verts: list, uvs: list[tuple[float, float]], mat: str, org: tuple[float, float],
              dens: float, detail: list[tuple[float, float]] | None = None) -> None:
        f = bm.faces.new(verts)
        f.material_index = slot(mat)
        uv, det = bm.loops.layers.uv["UVMap"], bm.loops.layers.uv["Detail"]
        for k, lp in enumerate(f.loops):
            lp[uv].uv = (org[0] + uvs[k][0] * dens, org[1] + uvs[k][1] * dens)
            lp[det].uv = detail[k] if detail else (9.0, 9.0)

    def _merge(self, bm: bmesh.types.BMesh, m: Matrix | None) -> None:
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
        bm.normal_update()
        if m is not None:
            bm.transform(m)
            bm.normal_update()
        c = sum((v.co for v in bm.verts), Vector()) / len(bm.verts)
        if sum((f.calc_center_median() - c).dot(f.normal) * f.calc_area() for f in bm.faces) < -1e-9:
            raise ValueError(f"{self.name}: inverted shell")
        me = bpy.data.meshes.new("tmp")
        bm.to_mesh(me)
        bm.free()
        self.bm.from_mesh(me)
        bpy.data.meshes.remove(me)

    def lathe(self, profile: list[tuple], segs: int, mat: str, m: Matrix | None = None, dens: float | None = None,
              arcs: int = 1, cuts: dict[int, float] | None = None, one_strip: bool = False, socket: bool = False) -> None:
        """Revolve (r, z[, mat]) points about +Z; r = 0 closes with a flat cap or a pole.

        cuts maps a profile index to the density of a new UV island starting there. arcs splits long strips.
        """
        bm = self._new()
        rings = []
        for p in profile:
            if p[0] <= 1e-9:
                rings.append([bm.verts.new((0.0, 0.0, p[1]))])
            else:
                rings.append([bm.verts.new((p[0] * math.cos(a), p[0] * math.sin(a), p[1]))
                              for a in (2 * math.pi * i / segs for i in range(segs))])
        cuts = cuts or {}
        groups: list[dict] = []
        d = (dens or 1.0) * self.dens
        for i, (p, q) in enumerate(zip(profile, profile[1:])):
            r0, r1 = p[0], q[0]
            if i in cuts:
                d = cuts[i] * self.dens
            disc = not one_strip and abs(r1 - r0) > 1.2 * abs(q[1] - p[1]) and min(r0, r1) < 0.8 * max(r0, r1)
            g = groups[-1] if groups else None
            lo, hi = min(r0, r1), max(r0, r1)
            if g is None or disc or g["disc"] or i in cuts or (not one_strip and max(hi, g["hi"]) > 1.5 * min(lo, g["lo"])):
                g = {"disc": disc, "bands": [], "lo": lo, "hi": hi, "d": d}
                groups.append(g)
            g["bands"].append(i)
            g["lo"], g["hi"] = min(g["lo"], lo), max(g["hi"], hi)
        step = segs // arcs
        for g in groups:
            for arc in range(1 if g["disc"] else arcs):
                org, v = island(), 0.0
                ks = range(segs) if g["disc"] else range(arc * step, (arc + 1) * step)
                for i in g["bands"]:
                    p, q = profile[i], profile[i + 1]
                    a, b = rings[i], rings[i + 1]
                    name = p[2] if len(p) > 2 else mat
                    dv = math.hypot(q[0] - p[0], q[1] - p[1])
                    if g["disc"]:
                        def at(r: float, k: int) -> tuple[float, float]:
                            t = 2 * math.pi * k / segs
                            return r * math.cos(t), r * math.sin(t)
                        if q[0] <= 1e-9 and abs(q[1] - p[1]) < 1e-9 or p[0] <= 1e-9 and abs(q[1] - p[1]) < 1e-9:
                            ring, r = (a, p[0]) if q[0] <= 1e-9 else (b, q[0])
                            unit = [at(1.0, k) for k in range(segs)]
                            self._face(bm, ring, [at(r, k) for k in range(segs)], "bolt" if socket else name, org, g["d"], unit if socket else None)
                            continue
                    for k in ks:
                        n = (k + 1) % segs
                        corner = [(a, p[0], k, 0.0), (a, p[0], n, 0.0), (b, q[0], n, dv), (b, q[0], k, dv)]
                        verts, uvs = [], []
                        for (ring, r, kk, h), kr in zip(corner, (k, k + 1, k + 1, k)):
                            vert = ring[kk % len(ring)]
                            if vert in verts:
                                continue
                            verts.append(vert)
                            if g["disc"]:
                                uvs.append(at(r, kr))
                            else:
                                mid = 0.5 if len(ring) == 1 else 0.0
                                uvs.append((g["hi"] * 2 * math.pi * (kr - arc * step + mid) / segs, v + h))
                        if len(verts) >= 3:
                            self._face(bm, verts, uvs, name, org, g["d"])
                    v += dv
        used = {v for f in bm.faces for v in f.verts}
        for v in [v for v in bm.verts if v not in used]:
            bm.verts.remove(v)
        self._merge(bm, m)

    def prism(self, poly: list[tuple[float, float]], y0: float, y1: float, mat: str, m: Matrix | None = None,
              open_root: bool = False, caps: tuple[bool, bool] = (True, True), dens: float = 1.0) -> None:
        """Extrude an (x, z) polygon from y0 to y1. open_root drops the buried closing side (last to first point)."""
        y0, y1 = min(y0, y1), max(y0, y1)
        d = dens * self.dens
        bm = self._new()
        lo = [bm.verts.new((x, y0, z)) for x, z in poly]
        hi = [bm.verts.new((x, y1, z)) for x, z in poly]
        for ring, on, s in ((lo, caps[0], 1.0), (hi, caps[1], -1.0)):
            if on:
                self._face(bm, ring, [(s * x, z) for x, z in poly], mat, island(), d)
        org, u, n = island(), 0.0, len(poly)
        for i in range(n - 1 if open_root else n):
            j = (i + 1) % n
            du = math.dist(poly[i], poly[j])
            self._face(bm, [lo[i], lo[j], hi[j], hi[i]], [(u, 0.0), (u + du, 0.0), (u + du, y1 - y0), (u, y1 - y0)], mat, org, d)
            u += du
        self._merge(bm, m)

    def box(self, x: tuple[float, float], y: tuple[float, float], z: tuple[float, float], mat: str, m: Matrix | None = None,
            open_root: bool = False, caps: tuple[bool, bool] = (True, True), dens: float = 1.0) -> None:
        """Axis-aligned block; open_root drops the x[0] side."""
        self.prism([(x[0], z[0]), (x[1], z[0]), (x[1], z[1]), (x[0], z[1])], y[0], y[1], mat, m, open_root, caps, dens)

    def sector(self, r: tuple[float, float], z: tuple[float, float], az: tuple[float, float], n: int, mat: str,
               chamfer: float = 0.0, dens: float = 1.0, m: Matrix | None = None) -> None:
        """Conformal arc block (degrees). The inner wall sits on the tank or inside the ring and is left open."""
        d = dens * self.dens
        c = chamfer
        prof = [(r[0], z[0]), (r[1] - c, z[0])] + ([(r[1], z[0] + c), (r[1], z[1] - c)] if c else []) + [(r[1] - c, z[1]), (r[0], z[1])]
        bm = self._new()
        cols = []
        for i in range(n + 1):
            a = math.radians(az[0] + (az[1] - az[0]) * i / n)
            cols.append([bm.verts.new((rr * math.cos(a), rr * math.sin(a), zz)) for rr, zz in prof])
        org, v = island(), 0.0
        arc = r[1] * math.radians(az[1] - az[0]) / n
        for k in range(len(prof) - 1):
            dv = math.dist(prof[k], prof[k + 1])
            for i in range(n):
                self._face(bm, [cols[i][k], cols[i + 1][k], cols[i + 1][k + 1], cols[i][k + 1]],
                           [(i * arc, v), ((i + 1) * arc, v), ((i + 1) * arc, v + dv), (i * arc, v + dv)], mat, org, d)
            v += dv
        for col, s in ((cols[0], 1.0), (cols[-1], -1.0)):
            self._face(bm, col, [(s * q[0], q[1]) for q in prof], mat, island(), d)
        self._merge(bm, m)

    def bolt(self, pos: tuple[float, float, float], direction: tuple[float, float, float], r: float, h: float) -> None:
        """Socket-head cap bolt: open base sunk 2 mm, hex drive carried by the baked cap."""
        q = Vector(direction).to_track_quat("Z", "Y").to_matrix().to_4x4()
        self.lathe([(r, -0.002, "steel"), (r, h, "steel"), (0.0, h)], 8, "steel", Matrix.Translation(pos) @ q, socket=True)

    def head(self, r: float, y: float, s: float, h: float, segs: int, m: Matrix) -> None:
        """Pin head whose seat is at y, growing toward s * Y."""
        self.lathe([(r, y), (r, y + s * h), (0.0, y + s * h)], segs, "steel", m, socket=True)

    def pin(self, r: float, y0: float, y1: float, x: float = 0.0, z: float = 0.0, segs: int = 6) -> None:
        """Dry-film-lubed clevis pin along Y with a steel head outside each end."""
        m = Matrix.Translation((x, 0.0, z)) @ AXIS_Y
        self.lathe([(r, y0), (r, y1)], segs, "pin", m, dens=0.6)
        self.head(r * 1.7, y0 - 0.0005, -1.0, 0.0055, segs + 1, m)
        self.head(r * 1.7, y1 + 0.0005, 1.0, 0.0055, segs + 1, m)

    def rib(self, x: tuple[float, float], half_y: float, z: tuple[float, float], mat: str, m: Matrix) -> None:
        """Three-sided web (front and flanks) whose back and ends are buried in the parent body."""
        bm = self._new()
        pts = ((x[0], -half_y), (x[1], -half_y), (x[1], half_y), (x[0], half_y))
        cols = [[bm.verts.new((xx, yy, zz)) for zz in z] for xx, yy in pts]
        org, u = island(), 0.0
        for i in range(3):
            du = math.dist(pts[i], pts[i + 1])
            self._face(bm, [cols[i][0], cols[i + 1][0], cols[i + 1][1], cols[i][1]],
                       [(u, z[0]), (u + du, z[0]), (u + du, z[1]), (u, z[1])], mat, org, self.dens)
            u += du
        self._merge(bm, m)

    def sweep(self, path: list[Vector], radii: list[float], segs: int, mat: str, dens: float = 1.0) -> None:
        """Open round tube along a path in the XZ plane, one radius per station."""
        bm = self._new()
        side = Vector((0.0, 1.0, 0.0))
        rings = []
        for i, q in enumerate(path):
            tan = (path[min(i + 1, len(path) - 1)] - path[max(i - 1, 0)]).normalized()
            up = side.cross(tan)
            rings.append([bm.verts.new(q + radii[i] * (math.cos(a) * up + math.sin(a) * side))
                          for a in (2 * math.pi * k / segs for k in range(segs))])
        org, v, w = island(), 0.0, 2 * math.pi * max(radii) / segs
        for i, (a, b) in enumerate(zip(rings, rings[1:])):
            dv = (path[i + 1] - path[i]).length
            for k in range(segs):
                self._face(bm, [a[k], a[(k + 1) % segs], b[(k + 1) % segs], b[k]],
                           [(k * w, v), ((k + 1) * w, v), ((k + 1) * w, v + dv), (k * w, v + dv)], mat, org, dens * self.dens)
            v += dv
        self._merge(bm, None)

    def mesh(self, soft: bool = False) -> bpy.types.Mesh:
        """Final triangulated mesh: smooth shared vertices, split only along hard CNC edges (never on soft rubber)."""
        bm = self.bm
        bmesh.ops.triangulate(bm, faces=bm.faces, quad_method="BEAUTY", ngon_method="BEAUTY")
        bm.normal_update()
        if not soft:
            hard = [e for e in bm.edges if e.is_manifold and e.calc_face_angle(0.0) > math.radians(SPLIT_DEG)]
            bmesh.ops.split_edges(bm, edges=hard)
        me = bpy.data.meshes.new(self.name)
        bm.to_mesh(me)
        bm.free()
        for p in me.polygons:
            p.use_smooth = True
        return me


def rounded_lug(tip_x: float, tip_r: float, root_x: float, root_half: float, z: float = 0.0, n: int = 4) -> list[tuple[float, float]]:
    """(x, z) outline: semicircular nose around (tip_x, z), tapering to a flat root at root_x."""
    sgn = 1.0 if tip_x >= root_x else -1.0
    angles = [-math.pi / 2 + math.pi * i / n for i in range(n + 1)]
    arc = [(tip_x + sgn * tip_r * math.cos(a), z + tip_r * math.sin(a)) for a in angles]
    return [(root_x, z - root_half)] + arc + [(root_x, z + root_half)]
