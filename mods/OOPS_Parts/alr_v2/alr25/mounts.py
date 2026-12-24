"""Aft engine bay in the ALR-37 style: quiet tiled floor, narrow single-rim cups, thin straight spokes.

Profiles are the ALR-37 ones scaled to 2.5 m.  Every solid is closed.  Each mount is one rotational sector repeated n times
plus a central hub, so the atlas holds a single copy of every texel while occlusion is still baked per mount.
"""
from __future__ import annotations

import json
import math

import bmesh
import bpy
import kinematics as K
from mathutils import Matrix, Vector
from mathutils.bvhtree import BVHTree
from meshkit import IDX, MATS

SMOOTH = math.radians(34.0)
WALL_R = 1.100                           # spokes end inside the skirt ring
ROOT, HUB_ROOT, SPOKE_ROOT = -0.930, -0.927, -0.932      # hardware ends inside the bulkhead, on separate planes
SPOKE = ((0.033, SPOKE_ROOT), (0.033, -0.946), (0.012, -0.950), (0.012, -0.966), (0.028, -0.970), (0.028, -0.978), (0.025, -0.982))      # half section, root to cap
BOX_SPOKE = ((0.050, SPOKE_ROOT), (0.050, -0.977), (0.046, -0.982), (0.032, -0.982), (0.028, -0.964))


def polar(r, az):
    return r * math.cos(math.radians(az)), r * math.sin(math.radians(az))


class Kit:
    """bmesh builder that also records the brushing direction, the tiled floor and the bolt heads."""

    def __init__(self):
        self.bm = bmesh.new()
        self.brush = self.bm.verts.layers.float_vector.new("brush")
        self.tile = self.bm.verts.layers.float.new("tile")
        self.heads = []

    def vert(self, co, brush, tile=0.0):
        v = self.bm.verts.new(co)
        v[self.brush], v[self.tile] = brush, tile
        return v

    def lathe(self, prof, seg, a0=0.0, a1=360.0, loop=False, at=(0.0, 0.0), tile=0.0):
        """prof = [(r, z, mat of the band starting here)], counter-clockwise in (r, z): solid outside normals."""
        full, rows, s = abs(a1 - a0 - 360.0) < 1e-9, [], 0.0
        for i, (r, z, _) in enumerate(prof):
            s += math.dist(prof[i - 1][:2], (r, z)) if i else 0.0
            if r == 0.0:
                rows.append([self.vert((*at, z), (s * 380, 0, 0), tile)] * (seg + 1))
                continue
            row = []
            for k in range(seg if full else seg + 1):
                c, d = polar(1.0, a0 + (a1 - a0) * k / seg)
                row.append(self.vert((at[0] + r * c, at[1] + r * d, z), (s * 380, 1.5 * c, 1.5 * d), tile))
            rows.append(row + row[:1] if full else row)
        pairs = list(zip(rows, rows[1:], prof)) + ([(rows[-1], rows[0], prof[-1])] if loop else [])
        for p, q, (_, _, m) in pairs:
            for k in range(seg):
                quad = list(dict.fromkeys((p[k + 1], q[k + 1], q[k], p[k])))
                if len(quad) > 2:
                    self.bm.faces.new(quad).material_index = IDX[m]

    def solid(self, a, b, mat, az=0.0):
        """Closed prism between two equal-length polygons, brushed along local x."""
        rot = Matrix.Rotation(math.radians(az), 3, "Z")
        va, vb = ([self.vert(rot @ Vector(p), (p[1] * 380, p[0] * 9, p[2] * 380)) for p in poly] for poly in (a, b))
        n = len(va)
        faces = [self.bm.faces.new(va), self.bm.faces.new(vb[::-1])]
        faces += [self.bm.faces.new((va[i], vb[i], vb[(i + 1) % n], va[(i + 1) % n])) for i in range(n)]
        for f in faces:
            f.material_index = IDX[mat]
        bmesh.ops.recalc_face_normals(self.bm, faces=faces)
        return faces

    def spoke(self, az, r0, r1=WALL_R, half=SPOKE):
        """Straight radial beam: mirrored half section extruded from r0 to r1."""
        sec = [(-y, z) for y, z in half] + [(y, z) for y, z in reversed(half)]
        self.solid([(r0, y, z) for y, z in sec], [(r1, y, z) for y, z in sec], "titan", az)

    def bolts(self, x, y, z, r, count, first, rad, span=360.0):
        """Fastener heads recorded for the atlas stamp (no triangles)."""
        for i in range(count):
            c, s = polar(r, first + span * i / count)
            self.heads.append((x + c, y + s, z, 0.0, 0.0, -1.0, rad))

    def mesh(self, name):
        bmesh.ops.triangulate(self.bm, faces=[f for f in self.bm.faces if len(f.verts) > 4])
        self.bm.normal_update()
        for f in self.bm.faces:
            f.smooth = True
        me = bpy.data.meshes.new(name)
        self.bm.to_mesh(me)
        self.bm.free()
        for m in MATS:
            me.materials.append(bpy.data.materials.get(m) or bpy.data.materials.new(m))
        me["bolts"] = json.dumps(self.heads)
        return me


# ------------------------------------------------------------------ pieces
def _cup(k, x, y, r, seg, bolts, a0):
    """One narrow bevelled titanium collar (engine face at Z_MATE) around a smooth dark dish."""
    ri = 0.745 * r
    dish = [(f * ri, z, "cup") for f, z in ((0.0, -0.944), (0.40, -0.9443), (0.70, -0.949), (0.86, -0.9595), (0.95, -0.973))]
    k.lathe([*dish, (ri, K.Z_MATE, "titan"), (0.865 * r, K.Z_MATE, "titan"), (0.895 * r, -0.975, "titan"), (0.985 * r, -0.973, "titan"), (r, ROOT, "stringer"), (0.0, ROOT, "stringer")],
            seg, a0, a0 + 360, at=(x, y))
    k.bolts(x, y, -0.974, 0.940 * r, bolts, a0 + 180 / bolts, 0.0085)


def hub(n):
    """Small matte charcoal hub in a narrow titanium rim: flat cap on 2x / 3x, shallow dome on 4x."""
    k, r = Kit(), K.HUB_R[n]
    cap = ((0.0, -0.988), (0.30 * r, -0.985), (0.54 * r, -0.976), (0.69 * r, -0.958)) if n == 4 else ((0.0, -0.974), (0.69 * r, -0.974))
    k.lathe([*((q, z, "carbon") for q, z in cap), (0.73 * r, -0.987, "titan"), (0.86 * r, -0.987, "titan"), (0.90 * r, -0.973, "titan"), (0.98 * r, -0.972, "titan"), (r, HUB_ROOT, "stringer"),
             (0.0, HUB_ROOT, "stringer")], 28)
    k.bolts(0, 0, -0.987, 0.795 * r, 8 if n == 2 else 12, 15.0, 0.0065)
    return k.mesh(f"h{n}")


ORDER = {1: 4, 2: 2, 3: 3, 4: 4}


def sector(count):
    """One rotational sector of MountPlate_<count>x: flat tiled floor, one cup and its spokes."""
    k, n = Kit(), ORDER[count]
    a0 = 45.0 if count == 1 else K.MOUNTS[count][1]
    z0, z1 = K.FLOOR_Z
    k.lathe([(0.0, z0, "carbon"), (1.106, z0, "stringer"), (1.106, z1, "stringer"), (0.0, z1, "stringer")], 48 // n, a0 - 180 / n, a0 + 180 / n, tile=1.0)
    if count == 1:
        ri, ro = K.COLLAR_1X
        k.lathe([(ri, HUB_ROOT, "titan"), (ri + 0.008, -0.986, "titan"), (ri + 0.016, K.Z_MATE, "titan"), (ro - 0.054, K.Z_MATE, "titan"), (ro - 0.046, -0.986, "titan"), (ro - 0.043, -0.974, "titan"),
                 (ro - 0.004, -0.972, "titan"), (ro, HUB_ROOT, "stringer")], 14, 0, 90, loop=True)
        k.bolts(0, 0, -0.973, ro - 0.023, 6, 7.5, 0.0095, 90.0)
        k.spoke(0.0, ro - 0.044, half=BOX_SPOKE)
        return k.mesh("m1")
    r, cup = K.MOUNTS[count][0], K.CUP_R[count]
    _cup(k, *polar(r, a0), cup, 28, {2: 18, 3: 18, 4: 16}[count], a0)
    if count == 2:                                        # one straight transverse beam: hub, cup, skirt ring
        k.spoke(a0, 0.88 * K.HUB_R[2], r - 0.90 * cup)
        k.spoke(a0, r + 0.90 * cup)
    else:
        k.spoke(a0 + 180 / n, 0.88 * K.HUB_R[count])
    return k.mesh(f"m{count}")


def aft():
    """30 degree sector of AftBulkhead: dark skirt liner, short stringers and a slim hoop that seals against the rim flange."""
    k = Kit()
    k.lathe([(1.084, -0.996, "stringer"), (1.116, -0.996, "stringer"), (1.116, -0.966, "stringer"), (1.128, -0.966, "stringer"), (1.128, -0.925, "stringer"), (1.097, -0.925, "stringer"),
             (1.097, -0.976, "stringer"), (1.084, -0.978, "stringer")], 5, 0, 30, loop=True)
    for i in range(4):
        az, sec = 3.75 + 7.5 * i, ((-0.005, -0.935), (-0.005, -0.986), (0.005, -0.986), (0.005, -0.935))
        k.solid([(1.078, y, z) for y, z in sec], [(1.100, y, z) for y, z in sec], "stringer", az)
    return k.mesh("aft")


def build_all():
    return {"aft": aft(), **{f"m{n}": sector(n) for n in K.MOUNTS}, **{f"h{n}": hub(n) for n in (2, 3, 4)}}


# ------------------------------------------------------------------ assembly
def rot(az):
    return Matrix.Rotation(math.radians(az), 4, "Z")


def layout(count):
    """[(piece, matrix)] of one complete mount; the first entry of every piece is the baked one."""
    n = ORDER[count]
    return [(f"m{count}", rot(360 * i / n)) for i in range(n)] + ([(f"h{count}", rot(0))] if count > 1 else [])


def aft_layout():
    return [("aft", rot(30 * i)) for i in range(12)]


def weld_sectors(bm):
    """Join sector borders into closed solids without touching the hard-edge splits."""
    groups = {}
    for v in bm.verts:
        if any(len(e.link_faces) == 1 for e in v.link_edges):
            groups.setdefault(tuple(round(c * 5e3) for c in v.co), []).append((v, sum((f.normal * f.calc_area() for f in v.link_faces), Vector()).normalized()))
    target = {}
    for vs in groups.values():
        while len(vs) > 1:
            (v, n), *vs = vs
            same = [w for w, m in vs if m.dot(n) > math.cos(SMOOTH)]
            target.update({w: v for w in same})
            vs = [(w, m) for w, m in vs if w not in target]
    bmesh.ops.weld_verts(bm, targetmap=target)


def assemble(me, entries, name="full"):
    bm = bmesh.new()
    for piece, m in entries:
        t = me[piece].copy()
        t.transform(m)
        bm.from_mesh(t)
        bpy.data.meshes.remove(t)
    bm.normal_update()
    weld_sectors(bm)
    out = bpy.data.meshes.new(name)
    bm.to_mesh(out)
    bm.free()
    for m in MATS:
        out.materials.append(bpy.data.materials[m])
    return out


def tag_hidden(me, rays):
    """Mark faces no viewer below the rim can see (`hid`): they stay in the solid but get almost no atlas area."""
    for count in K.MOUNTS:
        verts, polys = [], []
        for piece, m in layout(count) + aft_layout():
            base = len(verts)
            verts += [m @ v.co for v in me[piece].vertices]
            polys += [[base + i for i in p.vertices] for p in me[piece].polygons]
        tree = BVHTree.FromPolygons(verts, polys)
        for piece in dict.fromkeys(p for p, _ in layout(count) + (aft_layout() if count == 4 else [])):
            t = me[piece]
            hid = t.attributes.new("hid", "INT", "FACE")
            for p in t.polygons:
                q = p.normal.to_track_quat("Z", "Y").to_matrix()
                pts = [p.center] + [p.center.lerp(t.vertices[v].co, s) for v in p.vertices for s in (0.5, 0.93)]
                dirs = [d for d in (q @ r for r in rays) if d.z < -0.08]
                hid.data[p.index].value = int(not any(tree.ray_cast(c + p.normal * 2e-4, d)[0] is None for d in dirs for c in pts))


def stage_scene(objs, link):
    """Bake layout: every new piece moves to its own spot with unselected neighbours around it for true occlusion."""
    def put(piece, m, x):
        o = bpy.data.objects.new(f"ctx_{piece}", objs[piece].data)
        link(o)
        o.matrix_world = Matrix.Translation((x, 0, 0)) @ m
    spots = {f"m{n}": 10.0 * n for n in K.MOUNTS}
    spots.update(aft=60.0, rim_4=70.0)
    for name, x in spots.items():
        objs[name].matrix_world = Matrix.Translation((x, 0, 0))
        count = int(name[1]) if name[0] == "m" else 1
        near = layout(count) + aft_layout() + [("rim_4", rot(90 * i)) for i in range(4)]
        near.remove((name, rot(0)))
        for piece, m in near:
            if piece[0] == "h":
                objs[piece].matrix_world = Matrix.Translation((x, 0, 0))
            else:
                put(piece, m, x)
    bpy.context.view_layer.update()
