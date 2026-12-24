"""Merge the four CAD modules into a posable ALR-25 rig and audit the real meshes.

CLI audit:  blender -t 3 --background --python-exit-code 1 --python builder.py -- --audit [shard shards]
"""
from __future__ import annotations

from collections import defaultdict
import math
from pathlib import Path
import sys

import bmesh
import bpy
from mathutils import Matrix, Vector
from mathutils.bvhtree import BVHTree

sys.path.insert(0, str(Path(__file__).resolve().parent))
import actuator  # noqa: E402
import collar  # noqa: E402
import footpad  # noqa: E402
import kinematics as K  # noqa: E402
import primary_leg  # noqa: E402

HARD_SPLIT = math.radians(34.0)


def leg_meshes():
    parts = [primary_leg.carriage(), primary_leg.truss(), *primary_leg.shins(), footpad.build(), *actuator.strut(), *actuator.hose_segments()]
    out = {p.name: p.bake() for p in parts}
    out["clam"] = primary_leg.clam().bake(shell_uv=primary_leg.door_uv)
    boot = actuator.bellows().bake(0.0)
    out["bellows"] = boot
    return out


def add_object(name, me, coll):
    ob = bpy.data.objects.new(name, me)
    coll.objects.link(ob)
    if me.get("split", 0) > 0:
        m = ob.modifiers.new("split", "EDGE_SPLIT")
        m.split_angle = HARD_SPLIT
    return ob


def body_matrix(st, body):
    """Leg-plane matrix of one body (azimuth 0), including the bellows stretch."""
    r, z, a = st["frames"].get(body, st["frames"]["strut_rod"])
    m = Matrix.Translation((r, 0, z)) @ Matrix.Rotation(-a, 4, "Y")
    if body == "bellows":
        b0, b1 = st["bellows"]
        m = m @ Matrix.Translation((0, 0, b0)) @ Matrix.Diagonal((1, 1, b1 - b0, 1))
    return m


def _rays(n=96):
    """Fibonacci hemisphere directions around +Z, coarse-to-fine ordering for early exit."""
    out = []
    for i in range(n):
        z = (i + 0.5) / n
        a = i * math.pi * (3 - math.sqrt(5))
        q = math.sqrt(1 - z * z)
        out.append(Vector((q * math.cos(a), q * math.sin(a), z)))
    return out[::7] + [v for i, v in enumerate(out) if i % 7]


def cull_hidden(rig, poses=(1.0, 0.0, 0.6, 0.8, 0.2, 0.4, 0.1, 0.3, 0.5, 0.7, 0.9), unique=False):
    """Drop faces that no outside viewer can see in any sampled pose (tank + leg 0; legs share meshes)."""
    obs = [*rig.tank, *(o for obs in rig.legs[0][1].values() for o in obs)]
    occ = getattr(rig, "occluders", [])
    hidden = {o.name: set(range(len(o.data.polygons))) for o in obs}
    rays = _rays()
    for t in poses:
        rig.pose(t)
        verts, polys = [], []
        for o in [*obs, *occ]:
            base = len(verts)
            verts += [o.matrix_world @ v.co for v in o.data.vertices]
            polys += [[base + i for i in p.vertices] for p in o.data.polygons]
        tree = BVHTree.FromPolygons(verts, polys)
        for o in obs:
            mw, nm = o.matrix_world, o.matrix_world.to_3x3().inverted().transposed()
            for i in list(hidden[o.name]):
                p = o.data.polygons[i]
                n = (nm @ p.normal).normalized()
                rot = n.to_track_quat("Z", "Y").to_matrix()
                c = mw @ p.center
                pts = [c] + [c.lerp(mw @ o.data.vertices[v].co, k) for v in p.vertices for k in (0.5, 0.93)]
                if any(tree.ray_cast(q + n * 2e-4, rot @ r)[0] is None for r in rays for q in pts):
                    hidden[o.name].discard(i)
    for o in obs:
        bm = bmesh.new()
        bm.from_mesh(o.data)
        bm.faces.ensure_lookup_table()
        bmesh.ops.delete(bm, geom=[bm.faces[i] for i in hidden[o.name]], context="FACES")
        bm.to_mesh(o.data)
        bm.free()
    if not unique:
        rig.pose(1.0)
    return sum(map(len, hidden.values()))


class Rig:
    def __init__(self, leg_count=4, mount_count=1, cull=False):
        self.coll = bpy.data.collections.new(f"ALR25_{leg_count}x")
        bpy.context.scene.collection.children.link(self.coll)
        self.tank = [add_object(m.name, m, self.coll) for m in collar.build(leg_count, mount_count).bake(shell_uv=collar.shell_uv(leg_count))]
        self.meshes = leg_meshes()
        self.legs = []
        for i, az in enumerate(K.LEG_SETS[leg_count]):
            objs = {b: [add_object(f"{m.name}_{az:03d}", m, self.coll) for m in ms] for b, ms in self.meshes.items()}
            for ob in objs["clam"]:
                ob["bay"] = float(i)
            self.legs.append((math.radians(az), objs))
        self.pose(1.0)
        if cull:
            print("culled hidden faces:", cull_hidden(self))

    def pose(self, t):
        st = K.pose(t)
        for az, objs in self.legs:
            rz = Matrix.Rotation(az, 4, "Z")
            for body, obs in objs.items():
                m = rz @ body_matrix(st, body)
                for ob in obs:
                    ob.matrix_world = m
        bpy.context.view_layer.update()
        return st


def _tris(me):
    me.calc_loop_triangles()
    return len(me.loop_triangles)


def _bvh(ob, mw):
    ev = ob.evaluated_get(bpy.context.evaluated_depsgraph_get())
    me = ev.to_mesh()
    tree = BVHTree.FromPolygons([mw @ v.co for v in me.vertices], [tuple(p.vertices) for p in me.polygons], epsilon=0.0)
    zs = min((mw @ v.co).z for v in me.vertices)
    ev.to_mesh_clear()
    return tree, zs


def _coplanar(me):
    """Overlapping coplanar triangle pairs (any facing) that share no vertex position."""
    bm = bmesh.new()
    bm.from_mesh(me)
    bmesh.ops.triangulate(bm, faces=bm.faces)
    planes = defaultdict(list)
    for f in bm.faces:
        if f.calc_area() < 2e-6:
            continue
        n = f.normal.copy()
        if (n.x, n.y, n.z) < (-n.x, -n.y, -n.z):
            n = -n
        d = n.dot(f.verts[0].co)
        planes[(round(n.x, 2), round(n.y, 2), round(n.z, 2), round(d / 0.0008))].append((n, [v.co.copy() for v in f.verts], f.material_index))
    hits = []
    for tris in planes.values():
        for i, (n, a, _) in enumerate(tris):
            u = n.orthogonal().normalized()
            v = n.cross(u)
            pa = [(p.dot(u), p.dot(v)) for p in a]
            for _, b, _ in tris[i + 1:]:
                if abs((b[0] - a[0]).dot(n)) > 4e-4 or abs((b[1] - a[0]).dot(n)) > 4e-4:
                    continue
                pb = [(p.dot(u), p.dot(v)) for p in b]
                if _sat(pa, pb) > 1.5e-3:
                    hits.append(tuple(round(c, 3) for c in sum(b, Vector()) / 3))
    bm.free()
    return hits


def _sat(p, q):
    depth = 9.0
    for poly in (p, q):
        for (x0, y0), (x1, y1) in zip(poly, poly[1:] + poly[:1]):
            nx, ny = y0 - y1, x1 - x0
            m = math.hypot(nx, ny)
            if m < 1e-9:
                continue
            a, b = [(x * nx + y * ny) / m for x, y in p], [(x * nx + y * ny) / m for x, y in q]
            depth = min(depth, max(a) - min(b), max(b) - min(a))
            if depth <= 0:
                return depth
    return depth


def audit(shard=0, shards=1):
    """Mesh-level proof: BVH intersection of every body pair (joint pins excluded), stow floor, coplanar faces, tris."""
    rig = Rig()
    bad = defaultdict(list)
    skip = {frozenset(("strut_housing", "hose_b")), frozenset(("truss", "hose_a")), frozenset(("hose_a", "hose_b"))}   # swivel joints
    z0 = 0.0
    n = 31
    for i in range(shard, n, shards):
        t = i / (n - 1)
        rig.pose(t)
        trees = {"tank": _bvh(rig.tank[0], rig.tank[0].matrix_world)[0]}
        zs = {}
        for body, obs in rig.legs[0][1].items():
            trees[body], zs[body] = _bvh(obs[0], obs[0].matrix_world)
        if i == 0:
            z0 = min(zs.values())
        names = list(trees)
        for k, a in enumerate(names):
            for b in names[k + 1:]:
                if frozenset((a, b)) not in skip and trees[a].overlap(trees[b]):
                    bad[(a, b)].append(round(t, 3))
    for pair, ts in bad.items():
        print("MESH OVERLAP", pair, len(ts), ts[:4])
    print(f"mesh audit shard {shard}/{shards}: {len(bad)} intersecting pairs over {len(range(shard, n, shards))} poses"
          + (f"; stowed mesh z_min = {z0:.4f}" if shard == 0 else ""))
    if shard:
        return len(bad)
    total = 0
    for name, ms in {"tank": [o.data for o in rig.tank], **rig.meshes}.items():
        hits = _coplanar(ms[0])
        total += len(hits)
        print(f"  {name:14s} tris={sum(_tris(m) for m in ms):6d} coplanar_overlaps={len(hits)} {hits[:4]}")
    leg = sum(_tris(m) for ms in rig.meshes.values() for m in ms)
    tank = sum(_tris(o.data) for o in rig.tank)
    print(f"tris: tank {tank}, per leg {leg}, 4-leg total {tank + 4 * leg}")
    print("culled hidden faces:", cull_hidden(rig))
    leg, tank = sum(_tris(m) for ms in rig.meshes.values() for m in ms), sum(_tris(o.data) for o in rig.tank)
    print(f"RENDER/EXPORT tris: tank {tank}, per leg {leg}, 4-leg total {tank + 4 * leg}",
          {k: sum(_tris(m) for m in ms) for k, ms in rig.meshes.items()})
    for n_leg, n_mount in ((3, 3), (6, 4), (4, 2)):
        ms = collar.build(n_leg, n_mount).bake()
        hits = _coplanar(ms[0])
        total += len(hits)
        print(f"  tank variant {n_leg} legs / {n_mount}x mount: tris={_tris(ms[0])} coplanar={len(hits)} {hits[:5]}")
    return len(bad) + total


if __name__ == "__main__" and "--audit" in sys.argv:
    bpy.ops.wm.read_factory_settings(use_empty=True)
    i = sys.argv.index("--audit") + 1
    if audit(*map(int, sys.argv[i:i + 2])):
        raise SystemExit(1)
