"""Shared bmesh helpers for the ALR-18 CAD modules (Blender 4.2.9 LTS).

Everything is authored as closed low-poly solids with explicit chamfer loops, so the
triangle budget stays predictable and smooth vertices stay shared.
"""

import math

import bmesh
import bpy

import kinematics as k

SPLIT_ANGLE = math.radians(34.0)
# Material slots. materials_pbr.py maps every slot to a surface for each finish.
ARM = "Arm"  # upper-arm billet rails
SHELL = "Shell"  # collar band, ribs and trunnion backing plates
MECH = "Mech"  # gusset cheeks, knee fork, knuckles, lugs
SHANK = "Shank"
BAND = "Band"  # stencilled upper-arm band
RING = "Ring"  # satin clamp rings
POCKET = "Pocket"
JAW = "Jaw"  # receiver socket cheeks
RUBBER = "Rubber"
BOOT = "Boot"
TREAD = "Tread"
PIN = "Pin"
ROD = "Rod"
FITTING = "Fitting"
BOLT = "Bolt"
FOOT = "Foot"
FOOT_POCKET = "FootPocket"
HOSE = "Hose"
SLOTS = (ARM, SHELL, MECH, SHANK, BAND, RING, POCKET, JAW, RUBBER, BOOT, TREAD, PIN, ROD, FITTING,
         BOLT, FOOT, FOOT_POCKET, HOSE)


def offset_polygon(poly, dist):
    """Inset a CCW convex polygon by dist (miter joins)."""
    out = []
    n = len(poly)
    for i in range(n):
        (ax, ay), (bx, by), (cx, cy) = poly[i - 1], poly[i], poly[(i + 1) % n]
        e0, e1 = (bx - ax, by - ay), (cx - bx, cy - by)
        l0, l1 = math.hypot(*e0), math.hypot(*e1)
        n0, n1 = (-e0[1] / l0, e0[0] / l0), (-e1[1] / l1, e1[0] / l1)
        s = 1.0 + n0[0] * n1[0] + n0[1] * n1[1]
        out.append((bx + (n0[0] + n1[0]) * dist / s, by + (n0[1] + n1[1]) * dist / s))
    return out


def along_y(cx=0.0, cz=0.0):
    """Map profile (u, v) extruded by w onto (x, z) extruded along Y."""
    return lambda u, v, w: (cx + u, w, cz + v)


def along_z(cx=0.0, cy=0.0, sign=1.0):
    return lambda u, v, w: (cx + u, cy + v, sign * w)


def radial(y, z):
    """Map (u, v, w) so w is the true radius of the 1.875 m cylinder at arc offset y."""
    a = y / k.R_TANK
    c, s = math.cos(a), math.sin(a)
    return lambda u, v, w: (w * c - u * s, w * s + u * c, z + v)


def cylindrical(r, angle, z):
    return (r * math.cos(angle), r * math.sin(angle), z)


class Solid:
    """Accumulates closed solids into one mesh object."""

    def __init__(self):
        self.bm = bmesh.new()
        self.mats = []
        self.uv = self.bm.loops.layers.uv.new("Detail")
        self.outward = []  # (face, normal) hints for open strips

    def _slot(self, mat):
        if mat not in self.mats:
            self.mats.append(mat)
        return self.mats.index(mat)

    def face(self, pts, mat, uvs=None):
        f = self.bm.faces.new([self.bm.verts.new(p) for p in pts])
        f.material_index = self._slot(mat)
        f.smooth = True
        if uvs:
            for loop, uv in zip(f.loops, uvs):
                loop[self.uv].uv = uv
        return f

    # ---- pockets
    def pocket(self, a, b, c, d, mat, margin, depth, corner, core, floor=POCKET, wall=0.004):
        """Quad abcd with a milled pocket sunk along -normal (corner=0: square corners).

        core is any point inside the parent solid; the pocket always sinks toward it."""
        pts = [_vec(p) for p in (a, b, c, d)]
        nrm = (pts[1] - pts[0]).cross(pts[3] - pts[0]).normalized()
        if nrm.dot(pts[0] - _vec(core)) < 0.0:
            nrm.negate()
        lu = ((pts[1] - pts[0]).length + (pts[2] - pts[3]).length) / 2
        lv = ((pts[3] - pts[0]).length + (pts[2] - pts[1]).length) / 2

        def at(u, v, w=0.0):
            u, v = u / lu, v / lv
            p = (pts[0] * (1 - u) + pts[1] * u) * (1 - v) + (pts[3] * (1 - u) + pts[2] * u) * v
            return p - nrm * w

        def ring(m, q, w):
            x0, x1, y0, y1 = m, lu - m, m, lv - m
            if not q:
                return [at(x0, y0, w), at(x1, y0, w), at(x1, y1, w), at(x0, y1, w)]
            return [
                at(x0 + q, y0, w), at(x1 - q, y0, w), at(x1, y0 + q, w), at(x1, y1 - q, w),
                at(x1 - q, y1, w), at(x0 + q, y1, w), at(x0, y1 - q, w), at(x0, y0 + q, w),
            ]

        lip, base = ring(margin, corner, 0.0), ring(margin + wall, corner, depth)
        n = len(lip)
        for i in range(4):
            j = (i + 1) % 4
            if n == 4:
                self.face([pts[i], pts[j], lip[j], lip[i]], mat)
                continue
            self.face([pts[i], pts[j], lip[2 * i + 1], lip[2 * i]], mat)
            self.face([pts[j], lip[(2 * i + 2) % 8], lip[2 * i + 1]], mat)
        for i in range(n):
            j = (i + 1) % n
            self.face([lip[i], lip[j], base[j], base[i]], mat)
        self.outward.append((self.face(base, floor), nrm))

    def hint(self, face, core):
        """Record that an open face must point away from core."""
        face.normal_update()
        nrm = face.normal.copy()
        if nrm.dot(face.verts[0].co - _vec(core)) < 0.0:
            nrm.negate()
        self.outward.append((face, nrm))

    # ---- lofts
    def loft(self, loops, mat, caps=(True, True), closed=False, pockets=None, seg_mats=None,
             skip=(), uv=False):
        """Skin equal-length closed loops. pockets[(segment, edge)] = pocket() kwargs.

        skip lists loop edges, or (segment, edge) pairs, whose faces are buried in a
        parent or built separately. seg_mats maps a segment or (segment, edge) to a
        material. uv=True writes u along the loft and v around it (0..1)."""
        pockets, seg_mats = pockets or {}, seg_mats or {}
        n = len(loops[0])
        for i in range(len(loops) if closed else len(loops) - 1):
            lo, hi = loops[i], loops[(i + 1) % len(loops)]
            m = seg_mats.get(i, mat)
            core = [sum(p[a] for p in lo) / n for a in range(3)]
            for j in range(n):
                if j in skip or (i, j) in skip:
                    continue
                q = (j + 1) % n
                fm = seg_mats.get((i, j), m)
                corners = (lo[j], lo[q], hi[q], hi[j])
                if (i, j) in pockets:
                    self.pocket(*corners, fm, core=core, **pockets[(i, j)])
                else:
                    span = len(loops) - 1
                    uvs = ((i / span, j / n), (i / span, (j + 1) / n),
                           ((i + 1) / span, (j + 1) / n), ((i + 1) / span, j / n)) if uv else None
                    self.face(corners, fm, uvs)
        if not closed:
            if caps[0]:
                self.face(loops[0][::-1], mat)
            if caps[1]:
                self.face(loops[-1], mat)

    def prism(self, poly, w0, w1, xf, mat, chamfer=0.0, recess=None, caps=(True, True), outboard=None):
        """Chamfered extrusion of a CCW convex polygon.

        recess = (cap side 0/1, margin, depth) mills a pocket into that cap.
        outboard = 0/1 chamfers only that cap; the other one faces a hidden gap."""
        loops = []
        if chamfer:
            inner = offset_polygon(poly, chamfer)
            loops = [(inner, w0), (poly, w0 + chamfer), (poly, w1 - chamfer), (inner, w1)]
            if outboard == 1:
                loops[:2] = [(poly, w0)]
            elif outboard == 0:
                loops[2:] = [(poly, w1)]
        else:
            loops = [(poly, w0), (poly, w1)]
        pts = [[xf(u, v, w) for u, v in lp] for lp, w in loops]
        caps = list(caps)
        if recess:
            side, margin, depth = recess
            caps[side] = False
            sgn = 1.0 if side == 0 else -1.0
            w = (w0, w1)[side]
            lip = offset_polygon(poly, margin)
            base = offset_polygon(poly, margin + 0.003)
            chain = [
                pts[0 if side == 0 else -1],
                [xf(u, v, w) for u, v in lip],
                [xf(u, v, w + sgn * depth) for u, v in base],
            ]
            self.loft(chain, mat, caps=(False, False))
            self.face(chain[-1], POCKET)
        self.loft(pts, mat, caps=caps)

    def ring_plate(self, poly, centre, hole_r, w0, w1, xf, mat, chamfer):
        """Chamfered convex plate with a round through-hole."""
        hole = []
        for u, v in poly:
            a = math.atan2(v - centre[1], u - centre[0])
            hole.append((centre[0] + hole_r * math.cos(a), centre[1] + hole_r * math.sin(a)))
        inner = offset_polygon(poly, chamfer)
        chain = [
            (inner, w0), (poly, w0 + chamfer), (poly, w1 - chamfer), (inner, w1),
            (hole, w1), (hole, w0),
        ]
        if not chamfer:
            chain = [(poly, w0), (poly, w1), (hole, w1), (hole, w0)]
        self.loft([[xf(u, v, w) for u, v in lp] for lp, w in chain], mat, closed=True)

    def lathe(self, profile, seg, xf, mat, caps=(True, True), closed=False, row_mats=None):
        """Revolve (radius, w) rows about the w axis."""
        loops = [
            [xf(u, v, w) for u, v in k.circle_points(0.0, 0.0, r, seg)] for r, w in profile
        ]
        self.loft(loops, mat, caps=caps, closed=closed, seg_mats=row_mats)

    def pin(self, radius, w0, w1, xf, mat=PIN, seg=12, chamfer=0.004):
        self.lathe(
            [(radius - chamfer, w0), (radius, w0 + chamfer), (radius, w1 - chamfer),
             (radius - chamfer, w1)],
            seg, xf, mat,
        )

    def hex_bolt(self, radius, w0, w1, xf):
        """w0 is buried in the parent, so only the top cap exists."""
        self.lathe([(radius, w0), (radius, w1)], 6, xf, BOLT, caps=(False, True))

    def box(self, x, y, z, mat, chamfer):
        rect = [(x[0], z[0]), (x[1], z[0]), (x[1], z[1]), (x[0], z[1])]
        self.prism(rect, y[0], y[1], along_y(), mat, chamfer)

    # ---- output
    def finish(self, name, split=True, subsurf=False):
        bm = self.bm
        bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=1e-6)
        bmesh.ops.dissolve_degenerate(bm, edges=bm.edges, dist=1e-6)
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
        for f, nrm in self.outward:  # recalc cannot orient open strips reliably
            if f.is_valid and f.normal.dot(nrm) < 0.0:
                bmesh.ops.reverse_faces(bm, faces=_island(f))
        bm.normal_update()
        mesh = bpy.data.meshes.new(name)
        bm.to_mesh(mesh)
        bm.free()
        for mat in self.mats:
            mesh.materials.append(material(mat))
        obj = bpy.data.objects.new(name, mesh)
        bpy.context.scene.collection.objects.link(obj)
        if subsurf:
            mod = obj.modifiers.new("Subsurf", "SUBSURF")
            mod.levels = mod.render_levels = 1
            mod.use_limit_surface = False  # the cage is solved for plain level-1 positions
            bpy.context.view_layer.update()
            dg = bpy.context.evaluated_depsgraph_get()
            obj.data = bpy.data.meshes.new_from_object(obj.evaluated_get(dg), depsgraph=dg)
            obj.modifiers.clear()
            bpy.data.meshes.remove(mesh)
        elif split:
            mod = obj.modifiers.new("EdgeSplit", "EDGE_SPLIT")
            mod.split_angle = SPLIT_ANGLE
            mod.use_edge_sharp = False
        return obj


def _island(face):
    seen, stack = {face}, [face]
    while stack:
        for e in stack.pop().edges:
            for f in e.link_faces:
                if f not in seen:
                    seen.add(f)
                    stack.append(f)
    return list(seen)


def _vec(p):
    from mathutils import Vector

    return Vector(p)


def material(name):
    """Get-or-create by name; builder.py assigns the actual shader."""
    return bpy.data.materials.get(name) or bpy.data.materials.new(name)


def pleated_sleeve(peak, amp, w0, w1, pleats, seg, xf, name, mat=RUBBER):
    """Moulded bellows: a control cage whose level-1 SUBSURF peaks land on peak(w).

    SUBSURF also inserts a ring halfway down every pleat flank; those sit on the straight
    line between crest and root, so they are dissolved again (half the tris, same shape).
    Normals stay continuous; the pleat relief is an analytic normal in materials_pbr.py that
    is baked into the normal map."""
    shrink = (6.0 + 2.0 * math.cos(2.0 * math.pi / seg)) / 8.0
    rows = 2 * pleats
    profile = []
    for i in range(rows + 1):
        w = w0 + (w1 - w0) * i / rows
        swing = 0.0 if i in (0, rows) else (amp if i % 2 else -amp)
        if i in (1, rows - 1):
            swing *= 5.0 / 6.0  # end crests neighbour a mid-height row, not a root
        profile.append(((peak(w) - amp / 2 + swing) / shrink, w))
    s = Solid()
    s.lathe(profile, seg, xf, mat, caps=(False, False))
    obj = s.finish(name, split=False, subsurf=True)
    bm = bmesh.new()
    bm.from_mesh(obj.data)
    zs = sorted({round(v.co.z, 5) for v in bm.verts})
    extra = set(zs[1::2])
    edges = [e for e in bm.edges if all(round(v.co.z, 5) in extra for v in e.verts)]
    bmesh.ops.dissolve_edges(bm, edges=edges, use_verts=True)
    for f in bm.faces:
        f.smooth = True
    bm.to_mesh(obj.data)
    bm.free()
    return obj
