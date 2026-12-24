"""Small bmesh toolkit shared by the ALR-25 CAD modules (Blender 4.2)."""
from __future__ import annotations

import math

import bmesh
import bpy

MATS = ("skin", "door", "rim", "gunmetal", "pocket", "dark", "rubber", "chrome", "band", "pin", "rail", "foot", "foot_pocket", "hose", "sole", "titan", "stringer", "carbon", "cup")
GEO_BEVEL = False   # chamfers come from the bevel shader (baked to _NRM in Phase 3), not from tris
IDX = {m: i for i, m in enumerate(MATS)}


def circle(cx, cz, r, seg, phase=0.0):
    return [(cx + r * math.cos(2 * math.pi * (i + phase) / seg), cz + r * math.sin(2 * math.pi * (i + phase) / seg))
            for i in range(seg)]


def _finish(bm):
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.normal_update()
    return bm


def _extrude(poly3a, poly3b, mat, bm=None):
    bm = bm or bmesh.new()
    va, vb = [bm.verts.new(p) for p in poly3a], [bm.verts.new(p) for p in poly3b]
    n = len(va)
    faces = [bm.faces.new(va), bm.faces.new(vb[::-1])]
    faces += [bm.faces.new((va[i], vb[i], vb[(i + 1) % n], va[(i + 1) % n])) for i in range(n)]
    for f in faces:
        f.material_index = IDX[mat]
    return bm


def prism_y(poly, y0, y1, mat="dark", bm=None):
    return _extrude([(x, y0, z) for x, z in poly], [(x, y1, z) for x, z in poly], mat, bm)


def prism_z(poly, z0, z1, mat="dark", bm=None):
    return _extrude([(x, y, z0) for x, y in poly], [(x, y, z1) for x, y in poly], mat, bm)


def prism_x(poly, x0, x1, mat="dark", bm=None):
    return _extrude([(x0, y, z) for y, z in poly], [(x1, y, z) for y, z in poly], mat, bm)


def _obj(bm):
    _finish(bm)
    me = bpy.data.meshes.new("tmp")
    bm.to_mesh(me)
    bm.free()
    ob = bpy.data.objects.new("tmp", me)
    bpy.context.scene.collection.objects.link(ob)
    return ob


def rot_z(p, deg):
    a = math.radians(deg)
    return (p[0] * math.cos(a) - p[1] * math.sin(a), p[0] * math.sin(a) + p[1] * math.cos(a), p[2])


class Part:
    """One rigid body: accumulates solids into a bmesh; joint pins live in a second mesh (`<name>_pins`)."""

    def __init__(self, name):
        self.name = name
        self.bm = bmesh.new()
        self.pins = bmesh.new()
        self.bolts = []

    # -- commit a temporary solid: optional boolean cut, bevel, azimuth rotation
    def add(self, bm, bevel=0.0, cut=None, az=0.0, pin=False, limit=40.0):
        ob = _obj(bm)
        cutter = None
        if cut is not None:
            cutter = _obj(cut)
            m = ob.modifiers.new("cut", "BOOLEAN")
            m.operation, m.solver, m.object = "DIFFERENCE", "EXACT", cutter
        if bevel > 0 and GEO_BEVEL:
            m = ob.modifiers.new("bev", "BEVEL")
            m.width, m.segments, m.limit_method = bevel, 1, "ANGLE"
            m.angle_limit = math.radians(limit)
            m.use_clamp_overlap = True
        ev = ob.evaluated_get(bpy.context.evaluated_depsgraph_get())
        me = bpy.data.meshes.new_from_object(ev)
        if az:
            for v in me.vertices:
                v.co = rot_z(v.co, az)
        (self.pins if pin else self.bm).from_mesh(me)
        for o in (ob, cutter):
            if o:
                data = o.data
                bpy.data.objects.remove(o)
                bpy.data.meshes.remove(data)
        bpy.data.meshes.remove(me)

    def plate(self, poly, y0, y1, mat, bevel=0.0, cuts=(), sides=(1, -1), az=0.0, pin=False, cut_mat="pocket"):
        """Prism over |y| in [y0, y1]; `cuts` = [(poly, ya, yb)] machined pockets.  Mirrored when y0 > 0."""
        if y0 <= 0:
            sides, y0 = (1,), (-y1 if y0 == 0 else y0)
        for s in sides:
            cut = None
            for cp, ya, yb in cuts:
                cut = prism_y(cp, s * ya, s * yb, cut_mat, cut)
            self.add(prism_y(poly, s * y0, s * y1, mat), bevel, cut, az, pin)

    def box(self, x, y, z, mat, bevel=0.0, az=0.0, cut=None):
        self.add(prism_z([(x[0], y[0]), (x[1], y[0]), (x[1], y[1]), (x[0], y[1])], z[0], z[1], mat), bevel, cut, az)

    def lathe(self, prof, seg, bevel=0.0, pin=False, close=False, at=(0, 0, 0)):
        """prof = [(r, z, mat)] revolved around +Z; mat colours the band that starts at that point."""
        bm = bmesh.new()
        rows = []
        for r, z, _ in prof:
            rows.append([bm.verts.new((at[0] + r * math.cos(2 * math.pi * i / seg),
                                       at[1] + r * math.sin(2 * math.pi * i / seg), at[2] + z)) for i in range(seg)])
        pairs = list(zip(rows, rows[1:], prof))
        if close:
            pairs.append((rows[-1], rows[0], prof[-1]))
        for a, b, (_, _, m) in pairs:
            for i in range(seg):
                bm.faces.new((a[i], a[(i + 1) % seg], b[(i + 1) % seg], b[i])).material_index = IDX[m]
        if not close:
            bm.faces.new(rows[0][::-1]).material_index = IDX[prof[0][2]]
            bm.faces.new(rows[-1]).material_index = IDX[prof[-2][2]]
        self.add(bm, bevel, pin=pin)

    def loft(self, loops, mat_fn, bevel=0.0, cut=None, ngon_caps=False):
        """Closed cross-section loops (equal length) skinned with quads; mat_fn(section, index) -> material."""
        bm = bmesh.new()
        rows = [[bm.verts.new(p) for p in lp] for lp in loops]
        n = len(rows[0])
        for j, (a, b) in enumerate(zip(rows, rows[1:])):
            for i in range(n):
                bm.faces.new((a[i], a[(i + 1) % n], b[(i + 1) % n], b[i])).material_index = IDX[mat_fn(j, i)]
        half = n // 2
        if ngon_caps:
            bm.faces.new(rows[0]).material_index = bm.faces.new(rows[-1]).material_index = IDX[mat_fn(0, 0)]
        for row, j in () if ngon_caps else ((rows[0], 0), (rows[-1], len(rows) - 2)):  # strip caps keep C-sections planar and convex
            for i in range(half - 1):
                bm.faces.new((row[i], row[i + 1], row[n - 2 - i], row[n - 1 - i])).material_index = IDX[mat_fn(j, 0)]
        self.add(bm, bevel, cut)

    def tube_box(self, hx, hy, wx, wy, z0, z1, mat, bevel=0.0, cut=None):
        """Rectangular channel (open both ends) along Z."""
        bm = bmesh.new()

        def ring(ax, ay, z):
            return [bm.verts.new(p) for p in ((-ax, -ay, z), (ax, -ay, z), (ax, ay, z), (-ax, ay, z))]

        o0, o1, i0, i1 = ring(hx, hy, z0), ring(hx, hy, z1), ring(hx - wx, hy - wy, z0), ring(hx - wx, hy - wy, z1)
        for i in range(4):
            k = (i + 1) % 4
            for quad, m in (((o0[i], o0[k], o1[k], o1[i]), mat), ((i0[i], i0[k], i1[k], i1[i]), "dark"),
                            ((o0[i], o0[k], i0[k], i0[i]), mat), ((o1[i], o1[k], i1[k], i1[i]), mat)):
                bm.faces.new(quad).material_index = IDX[m]
        self.add(bm, bevel, cut)

    def bolt(self, p, n, r=0.008, h=0.005, mat="pin", seg=6, az=0.0):
        """Fastener head: recorded here, stamped into the baked atlas (no triangles)."""
        self.bolts.append((rot_z(p, az), rot_z(n, az), r))

    def merge(self, other, az=0.0):
        """Append another part rotated about the stack axis."""
        from mathutils import Matrix
        m = Matrix.Rotation(math.radians(az), 4, "Z")
        for src, dst in ((other.bm, self.bm), (other.pins, self.pins)):
            me = bpy.data.meshes.new("merge")
            src.to_mesh(me)
            me.transform(m)
            dst.from_mesh(me)
            bpy.data.meshes.remove(me)
        self.bolts += [(rot_z(p, az), rot_z(n, az), r) for p, n, r in other.bolts]

    def cull_buried(self):
        """Delete faces lying completely inside another closed solid of the same rigid body."""
        from mathutils import Vector
        from mathutils.bvhtree import BVHTree
        bm = self.bm
        bm.faces.index_update()
        seen, islands = set(), []
        for f in bm.faces:
            if f.index in seen:
                continue
            stack, isl = [f], []
            seen.add(f.index)
            while stack:
                g = stack.pop()
                isl.append(g)
                for e in g.edges:
                    for h in e.link_faces:
                        if h.index not in seen:
                            seen.add(h.index)
                            stack.append(h)
            islands.append(isl)
        solids = []
        for k, isl in enumerate(islands):
            if all(len(e.link_faces) == 2 for f in isl for e in f.edges):
                vs = {v: i for i, v in enumerate({v for f in isl for v in f.verts})}
                tree = BVHTree.FromPolygons([v.co for v in vs], [[vs[v] for v in f.verts] for f in isl])
                co = [v.co for v in vs]
                solids.append((k, tree, [min(c[i] for c in co) for i in range(3)], [max(c[i] for c in co) for i in range(3)]))
        d = Vector((0.3713, 0.5571, 0.7429)).normalized()

        def inside(p, tree):
            hits, q = 0, p.copy()
            for _ in range(40):
                loc, _n, _i, _d = tree.ray_cast(q, d)
                if loc is None:
                    break
                hits += 1
                q = loc + d * 1e-5
            return hits % 2 == 1

        dead = []
        for k, isl in enumerate(islands):
            for f in isl:
                mid = f.calc_center_median()
                pts = [mid + f.normal * 2e-4] + [v.co.lerp(mid, 0.004) + f.normal * 2e-4 for v in f.verts]
                pts += [(a.co + b.co) / 2 + f.normal * 2e-4 for a, b in (e.verts for e in f.edges)]
                for j, tree, lo, hi in solids:
                    if j != k and all(lo[i] <= p[i] <= hi[i] for p in pts for i in range(3)) and all(inside(p, tree) for p in pts):
                        dead.append(f)
                        break
        bmesh.ops.delete(bm, geom=dead, context="FACES")
        return len(dead)

    def bake(self, smooth_angle=34.0, shell_uv=None):
        """shell_uv(co, face_centre) -> (metres around the OML, z) for the stencil / panel maps."""
        out = []
        self.bm.normal_update()
        self.cull_buried()
        if shell_uv:
            lay = self.bm.loops.layers.uv.new("shell")
            for f in self.bm.faces:
                mid = f.calc_center_median()
                for lp in f.loops:
                    lp[lay].uv = shell_uv(lp.vert.co, mid)
        for bm, name in ((self.bm, self.name), (self.pins, self.name + "_pins")):
            if not bm.faces:
                continue
            for f in bm.faces:
                f.smooth = True
            me = bpy.data.meshes.new(name)
            bm.to_mesh(me)
            for m in MATS:
                me.materials.append(bpy.data.materials.get(m) or bpy.data.materials.new(m))
            me["split"] = smooth_angle
            out.append(me)
        self.bm.free()
        self.pins.free()
        return out
