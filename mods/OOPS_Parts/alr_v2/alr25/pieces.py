"""Unique export pieces for ALR-25: build once, cull, unwrap to one atlas, then instance onto 8 legs / 3 shells / 4 plates."""
from __future__ import annotations

from collections import defaultdict
import heapq
import json
import math
from pathlib import Path
import sys

import bmesh
import bpy
from mathutils import Matrix, Vector

sys.path.insert(0, str(Path(__file__).resolve().parent))
import actuator  # noqa: E402
import builder as B  # noqa: E402
import collar as C  # noqa: E402
import footpad  # noqa: E402
import kinematics as K  # noqa: E402
import primary_leg as PL  # noqa: E402
from meshkit import IDX, MATS, Part, _extrude, circle, prism_z  # noqa: E402

SPLIT = math.radians(34.0)
SEAM = math.radians(40.0)
LEG_BODIES = ("carriage", "clam", "truss", "shin_a", "shin_b", "shin_c", "foot", "strut_rod", "strut_mid", "strut_housing", "bellows", "hose_a", "hose_b")
BAY_INDEX = {0: 0, 90: 1, 120: 1, 180: 2, 240: 3, 270: 3, 60: 4, 300: 5}   # unique inside every 3x / 4x / 6x set
# texel density weight by material (door = 1); hidden liners need far fewer pixels than the painted shell
DENSITY = {"door": 1.0, "skin": 0.80, "rim": 0.30, "gunmetal": 0.52, "pocket": 0.42, "dark": 0.24, "rubber": 0.50, "chrome": 0.60, "band": 0.40,
           "pin": 0.60, "rail": 0.40, "foot": 0.70, "foot_pocket": 0.60, "hose": 0.70, "sole": 0.62}


def _single(part, uv=None):
    """Bake a Part to one mesh (pins included)."""
    if part.pins.faces:
        me = bpy.data.meshes.new("pins")
        part.pins.to_mesh(me)
        part.pins.clear()
        part.bm.from_mesh(me)
        bpy.data.meshes.remove(me)
    bolts = part.bolts
    me = part.bake(shell_uv=uv)[0]
    me["bolts"] = json.dumps([[*p, *n, r] for p, n, r in bolts])
    return me


def build_unique():
    out = {}
    for p in (PL.carriage(), PL.truss(), *PL.shins(), footpad.build(), *actuator.strut(), *actuator.hose_segments(), actuator.bellows()):
        out[p.name] = _single(p)
    bm = bmesh.new()                                       # bellows bore is never visible: keep the pleated outside only
    bm.from_mesh(out["bellows"])
    bmesh.ops.delete(bm, geom=[f for f in bm.faces if min(math.hypot(v.co.x, v.co.y) for v in f.verts) < 0.0655], context="FACES")
    bm.to_mesh(out["bellows"])
    bm.free()
    out["clam"] = _single(PL.clam(), PL.door_uv)
    out["wall_4"] = _single(C.wall(90.0), C.wall_uv(90.0))
    out["bay"] = _single(C.bay(), lambda co, _m: (math.atan2(co.y, co.x) * K.R_TANK, co.z))
    out["rim_4"] = _single(C.rim(90.0))
    out["top"] = _single(C.top_common())
    out.update(_plate_units())
    return out


RING = (0.60, 0.055, -0.994)             # unit engine boss: outer radius, width, face z
RIB = (0.596, 1.105)


def _open(part, keep):
    """Drop faces that are buried by construction."""
    part.bm.normal_update()
    bmesh.ops.delete(part.bm, geom=[f for f in part.bm.faces if not keep(f)], context="FACES")
    return _single(part)


def _plate_units():
    z0 = K.BULKHEAD_Z[0]
    disc, ring, rib = Part("disc"), Part("ring"), Part("rib")
    disc.add(prism_z(circle(0, 0, 1.126, 40), z0, K.BULKHEAD_Z[1], "dark"))
    ro, w, zb = RING
    ring.lathe([(ro, z0 + 0.004, "gunmetal"), (ro - 0.003, zb, "gunmetal"), (ro - w + 0.003, zb, "gunmetal"), (ro - w, z0 + 0.004, "gunmetal")], 24, close=True)
    for i in range(8):
        a = 2 * math.pi * (i + 0.5) / 8
        ring.bolt(((ro - w / 2) * math.cos(a), (ro - w / 2) * math.sin(a), zb), (0, 0, -1), 0.012)
    x0, x1 = RIB
    rib.add(_extrude([(x0, -0.018, z0 + 0.007), (x1, -0.018, z0 + 0.007), (x1, 0.018, z0 + 0.007), (x0, 0.018, z0 + 0.007)],
                     [(x0, -0.012, -0.988), (x1, -0.012, -0.984), (x1, 0.012, -0.984), (x0, 0.012, -0.988)], "gunmetal"))
    return {"disc": _open(disc, lambda f: f.normal.z < -0.9), "ring": _open(ring, lambda f: f.normal.z < 0.5), "rib": _open(rib, lambda f: f.normal.z < 0.5)}


def plate_mesh(me, count):
    """MountPlate_<count>x assembled from the shared units (same atlas texels for every variant); mirrors collar.plate."""
    z0 = K.BULKHEAD_Z[0]
    bm = bmesh.new()

    def put(name, fn):
        m = me[name].copy()
        for v in m.vertices:
            v.co = fn(v.co)
        bm.from_mesh(m)
        bpy.data.meshes.remove(m)

    put("disc", lambda c: c)
    r_boss = 0.60 if count == 1 else 0.40 * K.MOUNTS[count][2]
    ro, w, zb = RING
    for x, y in K.mount_nodes(count):
        for ro2, w2, zb2 in ((r_boss, 0.055, -0.994), (r_boss * 0.5, 0.040, -0.990)):
            def fn(c, ro2=ro2, w2=w2, zb2=zb2, x=x, y=y):
                r = math.hypot(c.x, c.y)
                q = (ro2 - (ro - r) * w2 / w) / r
                return Vector((c.x * q + x, c.y * q + y, zb2 if c.z < z0 else c.z))
            put("ring", fn)
    a0 = K.MOUNTS[count][1]
    ribs = [22.5 + 45 * i for i in range(8)] if count == 1 else [a0 + 180 / count + 360 * i / count for i in range(count)]
    x0 = r_boss - 0.004 if count == 1 else 0.12
    for az in ribs:
        rot = Matrix.Rotation(math.radians(az), 4, "Z")
        put("rib", lambda c, rot=rot: rot @ Vector((K.lerp(x0, RIB[1], (c.x - RIB[0]) / (RIB[1] - RIB[0])), c.y, c.z)))
    out = bpy.data.meshes.new(f"MountPlate_{count}x")
    for m in me["disc"].materials:
        out.materials.append(m)
    bm.to_mesh(out)
    bm.free()
    return out


class _Assembly:
    """Minimal rig for visibility culling: leg 0, its bay, both neighbouring wall / rim sectors, deck and 1x plate."""

    def __init__(self, me):
        coll = bpy.context.scene.collection

        def ob(name, az=0.0):
            o = bpy.data.objects.new(name, me[name])
            coll.objects.link(o)
            o.matrix_world = Matrix.Rotation(math.radians(az), 4, "Z")
            return o

        self.tank = [ob("bay"), ob("top")]
        self.occluders = [ob("disc"), ob("wall_4"), ob("wall_4", -90), ob("rim_4"), ob("rim_4", -90)]
        self.legs = [(0.0, {b: [ob(b)] for b in LEG_BODIES})]

    def pose(self, t):
        st = K.pose(t)
        for body, (o,) in self.legs[0][1].items():
            o.matrix_world = B.body_matrix(st, body)
        bpy.context.view_layer.update()


def _charts(bm, full_circle=False):
    """Mark seams at hard edges, then cut every closed or tubular chart open along its shortest path."""
    for e in bm.edges:
        if len(e.link_faces) != 2:
            e.seam = True
            continue
        a, b = e.link_faces
        soft = {MATS[a.material_index], MATS[b.material_index]} <= {"rubber"}
        e.seam = not soft and (e.calc_face_angle(3.2) > SEAM or (a.material_index != b.material_index and "door" in (MATS[a.material_index], MATS[b.material_index])))
        if e.seam is False and PL_PATCH in bm.faces.layers.int and a[bm.faces.layers.int[PL_PATCH]] != b[bm.faces.layers.int[PL_PATCH]]:
            e.seam = True
    if full_circle:
        for e in bm.edges:
            a, b = (v.co for v in e.verts)
            if min(a.xy.length, b.xy.length) > 1.0 and abs(math.atan2(a.y, a.x) - math.atan2(b.y, b.x)) < 1e-4 and \
                    abs((math.atan2(a.y, a.x) + math.pi / 4) % (math.pi / 2)) < 1e-3:
                e.seam = True
    seen = set()
    for f0 in bm.faces:
        if f0 in seen:
            continue
        chart, stack = set(), [f0]
        while stack:
            f = stack.pop()
            if f in chart:
                continue
            chart.add(f)
            stack += [g for e in f.edges if not e.seam for g in e.link_faces if g not in chart]
        seen |= chart
        border = defaultdict(list)
        for f in chart:
            for e in f.edges:
                if e.seam:
                    for v in e.verts:
                        border[v].append(e)
        n0 = Vector(f0.normal)
        flat = all(f.normal.dot(n0) > 0.5 for f in chart)
        loops, left = [], set(border)
        while left:
            comp, stack = set(), [left.pop()]
            while stack:
                v = stack.pop()
                comp.add(v)
                for e in border[v]:
                    w = e.other_vert(v)
                    if w in left:
                        left.discard(w)
                        stack.append(w)
            loops.append(comp)
        if flat or len(loops) < 2:
            continue
        inner = {v for f in chart for v in f.verts}       # tube: shortest cut from the first border to the last
        dist, prev = {v: 0.0 for v in loops[0]}, {}
        heap = [(0.0, i, v) for i, v in enumerate(loops[0])]
        tick, goal = len(heap), None
        heapq.heapify(heap)
        targets = set().union(*loops[1:])
        while heap:
            d, _, v = heapq.heappop(heap)
            if v in targets:
                goal = v
                break
            for e in v.link_edges:
                w = e.other_vert(v)
                if w in inner and any(f in chart for f in e.link_faces) and d + e.calc_length() < dist.get(w, 1e9):
                    dist[w], prev[w] = d + e.calc_length(), e
                    tick += 1
                    heapq.heappush(heap, (dist[w], tick, w))
        while goal in prev:
            prev[goal].seam = True
            goal = prev[goal].other_vert(goal)


PL_PATCH = "patch"


def _prepare(me):
    """Triangulate, tag the index patch, seam, and give the mesh its atlas layer."""
    bm = bmesh.new()
    bm.from_mesh(me)
    bm.normal_update()
    lay = bm.faces.layers.int.new(PL_PATCH)
    if me.name.startswith("clam"):
        for f in bm.faces:
            f[lay] = int(MATS[f.material_index] == "door" and PL.is_patch(f))
    bmesh.ops.triangulate(bm, faces=bm.faces, ngon_method="BEAUTY")
    bmesh.ops.dissolve_degenerate(bm, dist=1e-6, edges=bm.edges)
    bmesh.ops.triangulate(bm, faces=bm.faces)
    _charts(bm, me.name.startswith("top"))
    bm.to_mesh(me)
    bm.free()
    for f in me.polygons:
        f.use_smooth = True
    uv = me.uv_layers.new(name="atlas")
    me.uv_layers.active = uv


def _unwrap(objs):
    bpy.ops.object.select_all(action="DESELECT")
    for o in objs:
        o.select_set(True)
        o.data.uv_layers.active = o.data.uv_layers["atlas"]
    bpy.context.view_layer.objects.active = objs[0]
    bpy.ops.object.mode_set(mode="EDIT")
    bpy.ops.mesh.select_all(action="SELECT")
    bpy.ops.uv.select_all(action="SELECT")
    bpy.ops.uv.unwrap(method="ANGLE_BASED", fill_holes=True, margin=0.0)
    bpy.ops.object.mode_set(mode="OBJECT")
    for o in objs:
        _scale_islands(o.data)
    _pack(objs)


GRID, TEX = 512, 2048


def _islands(me):
    """Loop-index lists of every UV island (bounded by seams)."""
    bm = bmesh.new()
    bm.from_mesh(me)
    seen, out = set(), []
    for f0 in bm.faces:
        if f0 in seen:
            continue
        chart, stack = [], [f0]
        seen.add(f0)
        while stack:
            f = stack.pop()
            chart.append(f)
            for e in f.edges:
                if not e.seam:
                    for g in e.link_faces:
                        if g not in seen:
                            seen.add(g)
                            stack.append(g)
        out.append([lp.index for f in chart for lp in f.loops])
    bm.free()
    return out


def _cells(tri, scale):
    """Conservative raster of an island in grid cells, grown one cell up/right as the gutter."""
    import numpy as np
    t = tri * scale * GRID
    w, h = (int(v) + 2 for v in np.ceil(t.reshape(-1, 2).max(0)))
    m = np.zeros((h, w), bool)
    gx, gy = np.meshgrid(np.arange(w) + 0.5, np.arange(h) + 0.5)
    for a, b, c in t:
        lo, hi = np.floor(np.minimum(np.minimum(a, b), c)).astype(int), np.ceil(np.maximum(np.maximum(a, b), c)).astype(int)
        x, y = gx[lo[1]:hi[1] + 1, lo[0]:hi[0] + 1], gy[lo[1]:hi[1] + 1, lo[0]:hi[0] + 1]
        ar = (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])
        if ar < 0:
            b, c = c, b
        ok = np.ones(x.shape, bool)
        for p, q in ((a, b), (b, c), (c, a)):
            dx, dy = q[0] - p[0], q[1] - p[1]
            ok &= dx * (y - p[1]) - dy * (x - p[0]) >= -0.5 * (abs(dx) + abs(dy))
        m[lo[1]:hi[1] + 1, lo[0]:hi[0] + 1] |= ok
    g = m.copy()
    g[1:] |= m[:-1]
    g[:, 1:] |= g[:, :-1].copy()
    return g


def _try_pack(tris, order, scale):
    import numpy as np
    occ = np.zeros((GRID, GRID), np.float32)
    fo = np.fft.rfft2(occ)
    spots = {}
    for i in order:
        best = None
        for rot in (0, 1):
            t = tris[i]
            if rot:
                t = np.stack([-t[..., 1], t[..., 0]], -1)
                t = t - t.reshape(-1, 2).min(0)
            m = _cells(t, scale)
            h, w = m.shape
            if h > GRID or w > GRID:
                continue
            pad = np.zeros((GRID, GRID), np.float32)
            pad[:h, :w] = m
            hit = np.fft.irfft2(fo * np.conj(np.fft.rfft2(pad)), s=(GRID, GRID))[:GRID - h + 1, :GRID - w + 1]
            free = np.argwhere(hit < 0.5)
            if len(free):
                y, x = free[np.argmin(np.maximum(free[:, 0] + h, free[:, 1] + w) * 4096.0 + free.sum(1))]
                key = max(y + h, x + w)
                if best is None or key < best[0]:
                    best = (key, rot, int(x), int(y), m)
        if best is None:
            return None
        _, rot, x, y, m = best
        occ[y:y + m.shape[0], x:x + m.shape[1]] += m
        fo = np.fft.rfft2(occ)
        spots[i] = (rot, x, y)
    return spots


def _pack(objs):
    """Shape-nesting packer: largest uniform scale whose islands all fit the atlas with a >= 4 px gutter."""
    import numpy as np
    refs, tris = [], []
    for o in objs:
        uv = np.empty(len(o.data.loops) * 2)
        o.data.uv_layers["atlas"].data.foreach_get("uv", uv)
        uv = uv.reshape(-1, 2)
        for loops in _islands(o.data):
            t = uv[loops].reshape(-1, 3, 2)
            tris.append(t - t.reshape(-1, 2).min(0))
            refs.append((o, loops))
    area = [float(np.abs(np.cross(t[:, 1] - t[:, 0], t[:, 2] - t[:, 0])).sum() / 2) for t in tris]
    big = sorted(((float(np.ptp(t.reshape(-1, 2), 0).max()), refs[i][0].name, len(t), round(area[i], 5)) for i, t in enumerate(tris)), reverse=True)[:8]
    print("longest islands:", [(round(a, 2), *b) for a, *b in big])
    order = sorted(range(len(tris)), key=lambda i: -(np.ptp(tris[i].reshape(-1, 2), 0).max() * 0.6 + math.sqrt(area[i])))
    scale, spots = math.sqrt(0.86 / sum(area)), None
    while spots is None:
        spots = _try_pack(tris, order, scale)
        if spots is None:
            scale *= 0.975
    for i, (o, loops) in enumerate(refs):
        rot, x, y = spots[i]
        t = tris[i]
        if rot:
            t = np.stack([-t[..., 1], t[..., 0]], -1)
            t = t - t.reshape(-1, 2).min(0)
        t = (t * scale + np.array((x + 0.25, y + 0.25)) / GRID).reshape(-1, 2)
        data = o.data.uv_layers["atlas"].data
        for k, uv in zip(loops, t):
            data[k].uv = uv
    print(f"atlas: {len(tris)} islands, {sum(area) * scale * scale * 100:.1f}% packed, door {scale * TEX:.0f} px/m")


def _scale_islands(me):
    """Metric scale per island times the material density weight."""
    bm = bmesh.new()
    bm.from_mesh(me)
    lay = bm.loops.layers.uv["atlas"]
    shell = bm.loops.layers.uv.get("shell")
    seen = set()
    for f0 in bm.faces:
        if f0 in seen:
            continue
        chart, stack = [], [f0]
        seen.add(f0)
        while stack:
            f = stack.pop()
            chart.append(f)
            for e in f.edges:
                if not e.seam:
                    for g in e.link_faces:
                        if g not in seen:
                            seen.add(g)
                            stack.append(g)
        area = sum(f.calc_area() for f in chart)
        name = max(MATS, key=lambda m: sum(f.calc_area() for f in chart if f.material_index == IDX[m]))
        def uv_area(layer):
            return sum(abs(_tri_area(*(lp[layer].uv for lp in f.loops))) for f in chart)

        if shell and name in ("skin", "door") and uv_area(shell) > 0.8 * area:   # painted shell: exact cylindrical metres
            for f in chart:
                for lp in f.loops:
                    lp[lay].uv = lp[shell].uv
        finite = all(math.isfinite(c) for f in chart for lp in f.loops for c in lp[lay].uv)
        ext3 = max((v.co - f0.verts[0].co).length for f in chart for v in f.verts)
        k = math.sqrt(area / uv_area(lay)) if finite and uv_area(lay) > 1e-10 else 0.0
        ext2 = max(((lp[lay].uv - f0.loops[0][lay].uv).length for f in chart for lp in f.loops), default=0) * k if k else 0.0
        if not k or ext2 > 1.7 * ext3 + 0.05 and len(chart) <= 8:                # sliver the solver stretched: project it flat
            n = sum((f.normal * f.calc_area() for f in chart), Vector())
            q = n.normalized().to_track_quat("Z", "Y").inverted()
            for f in chart:
                for lp in f.loops:
                    lp[lay].uv = (q @ lp.vert.co).xy
            k = 1.0
        for f in chart:
            for lp in f.loops:
                lp[lay].uv *= k * DENSITY[name]
    bm.to_mesh(me)
    bm.free()


def _tri_area(a, b, c):
    return 0.5 * ((b.x - a.x) * (c.y - a.y) - (c.x - a.x) * (b.y - a.y))


def _harden(me):
    """Physical split at hard edges: exported vertex normals stay smooth everywhere else."""
    bm = bmesh.new()
    bm.from_mesh(me)
    bmesh.ops.split_edges(bm, edges=[e for e in bm.edges if len(e.link_faces) == 2 and e.calc_face_angle(0.0) > SPLIT
                                     and not all(MATS[f.material_index] == "rubber" for f in e.link_faces)])
    bm.to_mesh(me)
    bm.free()


def make():
    """Return {piece: mesh} with final triangles, hard splits and the packed `atlas` UV layer."""
    me = build_unique()
    asm = _Assembly(me)
    print("culled hidden faces:", B.cull_hidden(asm, unique=True))
    for o in [*asm.tank, *asm.occluders, *(o for obs in asm.legs[0][1].values() for o in obs)]:
        bpy.data.objects.remove(o)
    for m in me.values():
        _prepare(m)
    clam = me["clam"]                                      # five extra index cells: copies of the patch faces only
    for i in range(1, 6):
        bm = bmesh.new()
        bm.from_mesh(clam)
        lay = bm.faces.layers.int[PL_PATCH]
        bmesh.ops.delete(bm, geom=[f for f in bm.faces if not f[lay]], context="FACES")
        m = clam.copy()
        bm.to_mesh(m)
        bm.free()
        m.name = f"index_{i}"
        me[m.name] = m
    objs = []
    for name, m in me.items():
        o = bpy.data.objects.new(name, m)
        bpy.context.scene.collection.objects.link(o)
        o["bay"] = float(name[-1]) if name.startswith("index_") else 0.0
        objs.append(o)
    _unwrap(objs)
    for m in me.values():
        _harden(m)
    return me, objs


def tri_report(me):
    t = {n: len(m.polygons) for n, m in me.items()}
    leg = sum(t[b] for b in LEG_BODIES)
    active = {n: t["top"] + t["disc"] + 2 * t["ring"] + 8 * t["rib"] + n * (leg + t["bay"]) + n * (t["wall_4"] + t["rim_4"]) for n in (4,)}
    return t, leg, active[4]
