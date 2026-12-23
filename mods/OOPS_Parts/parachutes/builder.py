"""Blender 4.2.9 LTS builder for the 4-part OOPS `PRS` parachute family.

Turns the watertight tables from `housing_mesh.py` into objects with a non-overlapping bake atlas
(`UVMap`) plus a metric detail projection (`DetailUV`), rigs the hatch pivots, and hangs every role
canopy of a part on one shared 11-bone `CanopyArmature`.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import hashlib
import heapq
import inspect
import math
import os
from pathlib import Path

import bmesh  # type: ignore[import-not-found]
import bpy  # type: ignore[import-not-found]
from mathutils import Matrix, Vector  # type: ignore[import-not-found]
import numpy as np  # type: ignore[import-not-found]

from mods.OOPS_Parts.parachutes.housing_mesh import Mesh, bake_tiles, build_part_meshes
from mods.OOPS_Parts.parachutes.kinematics import (
    ALL_SPECS,
    CanopyRole,
    CanopyShape,
    InlineWaferSpec,
    RadialPodSpec,
    hinge_open_sign,
    hinge_pivot,
    inline_canopy_root,
    radial_canopy_root,
    radial_crown_d,
    radial_crown_normal,
)

PartSpec = RadialPodSpec | InlineWaferSpec
SHARP_DEG = 36.0
UV_CACHE = Path(__file__).resolve().parent / "out" / "uv_cache"
# Atlas texel share: stack faces, bore and undersides are hidden in use, so they get smaller islands.
ISLAND_SCALE = {"cap": 0.30, "underside": 0.30, "bore": 0.45, "pocket": 0.60, "socket": 0.6}


# ---------------------------------------------------------------------------
# Scene helpers
# ---------------------------------------------------------------------------


def ensure_collection(name: str, parent: bpy.types.Collection | None = None) -> bpy.types.Collection:
    coll = bpy.data.collections.get(name)
    if coll is None:
        coll = bpy.data.collections.new(name)
        if parent is None:
            bpy.context.scene.collection.children.link(coll)
        else:
            parent.children.link(coll)
    return coll


def _new_empty(
    name: str,
    coll: bpy.types.Collection,
    *,
    parent: bpy.types.Object | None = None,
    location: tuple[float, float, float] = (0.0, 0.0, 0.0),
    rotation_deg: tuple[float, float, float] = (0.0, 0.0, 0.0),
) -> bpy.types.Object:
    obj = bpy.data.objects.new(name, None)
    obj.empty_display_type = "PLAIN_AXES"
    obj.empty_display_size = 0.04
    coll.objects.link(obj)
    if parent is not None:
        obj.parent = parent
    obj.location = Vector(location)
    obj.rotation_mode = "XYZ"
    obj.rotation_euler = tuple(math.radians(a) for a in rotation_deg)
    return obj


def _add_tube_along_points(
    bm: bmesh.types.BMesh,
    pts: list[Vector],
    radius_x: float,
    radius_y: float,
    mat_idx: int,
    *,
    segments: int = 10,
    taper: list[float] | None = None,
) -> list[bmesh.types.BMFace]:
    rings: list[list[bmesh.types.BMVert]] = []
    prev_u: Vector | None = None
    for idx, p in enumerate(pts):
        if idx == 0:
            t = (pts[1] - pts[0]).normalized()
        elif idx == len(pts) - 1:
            t = (pts[-1] - pts[-2]).normalized()
        else:
            t = (pts[idx + 1] - pts[idx - 1]).normalized()
        if prev_u is None:
            ref = Vector((0.0, 1.0, 0.0)) if abs(t.y) < 0.90 else Vector((1.0, 0.0, 0.0))
            u = t.cross(ref).normalized()
        else:
            u = prev_u - t * prev_u.dot(t)
            if u.length < 1e-6:
                ref = Vector((0.0, 1.0, 0.0)) if abs(t.y) < 0.90 else Vector((1.0, 0.0, 0.0))
                u = t.cross(ref)
            u.normalize()
        prev_u = u
        v = t.cross(u).normalized()
        ring = []
        k = taper[idx] if taper else 1.0
        for s in range(segments):
            a = 2.0 * math.pi * s / segments
            ring.append(bm.verts.new(p + u * (k * radius_x * math.cos(a)) + v * (k * radius_y * math.sin(a))))
        rings.append(ring)

    new_faces: list[bmesh.types.BMFace] = []
    for i in range(len(rings) - 1):
        r0, r1 = rings[i], rings[i + 1]
        for s in range(segments):
            sn = (s + 1) % segments
            new_faces.append(bm.faces.new((r0[s], r0[sn], r1[sn], r1[s])))
    new_faces.append(bm.faces.new(list(reversed(rings[0]))))
    new_faces.append(bm.faces.new(rings[-1]))
    for f in new_faces:
        f.material_index = mat_idx
    return new_faces


# ---------------------------------------------------------------------------
# Bake atlas: charts -> disk-topology islands -> packed, non-overlapping `UVMap`
# ---------------------------------------------------------------------------


def _mark_chart_seams(bm: bmesh.types.BMesh, chart_of: list[int]) -> None:
    """Seam every chart border, then cut multi-boundary charts (tubes, rings, windows) into disks."""
    bm.faces.ensure_lookup_table()
    for e in bm.edges:
        lf = e.link_faces
        e.seam = len(lf) != 2 or chart_of[lf[0].index] != chart_of[lf[1].index]
    by_chart: dict[int, list[bmesh.types.BMFace]] = {}
    for f in bm.faces:
        by_chart.setdefault(chart_of[f.index], []).append(f)
    for faces in by_chart.values():
        fset = set(faces)
        border = {e for f in faces for e in f.edges if e.seam}
        loops: list[set[bmesh.types.BMVert]] = []
        todo = set(border)
        while todo:
            stack, comp = [todo.pop()], set()
            while stack:
                e = stack.pop()
                for v in e.verts:
                    comp.add(v)
                    for e2 in v.link_edges:
                        if e2 in todo:
                            todo.discard(e2)
                            stack.append(e2)
            loops.append(comp)
        # A hole that is tiny next to its chart (the LED socket) needs no cut, and a cut would cross the stencils
        size = [max((v.co - w.co).length for v in lp for w in list(lp)[:1]) for lp in loops]
        loops = [lp for lp, d in zip(loops, size) if d > 0.2 * max(size)]
        joined = loops[0] if loops else set()
        rest = loops[1:]
        while rest:  # Dijkstra from the joined border to the nearest remaining loop
            dist = {v: 0.0 for v in joined}
            prev: dict[bmesh.types.BMVert, bmesh.types.BMEdge] = {}
            heap = [(0.0, v.index, v) for v in joined]
            heapq.heapify(heap)
            hit = None
            while heap:
                d, _, v = heapq.heappop(heap)
                if d > dist.get(v, 1e9):
                    continue
                hit = next((lp for lp in rest if v in lp), None)
                if hit is not None:
                    break
                for e in v.link_edges:
                    if not any(f in fset for f in e.link_faces):
                        continue
                    o = e.other_vert(v)
                    nd = d + e.calc_length()
                    if nd < dist.get(o, 1e9):
                        dist[o], prev[o] = nd, e
                        heapq.heappush(heap, (nd, o.index, o))
            if hit is None:
                break
            while v in prev:
                prev[v].seam = True
                joined.add(v)
                v = prev[v].other_vert(v)
            joined |= hit
            rest.remove(hit)


def _atlas_group(zone: str) -> str:
    return {"trim": "trim", "led": "led"}.get(zone, "housing")


def _unwrap(meshes: dict[str, Mesh], margin: float = 0.004) -> dict[str, np.ndarray]:
    """Unwrap all sub-meshes of a part together; housing and role trim each fill their own 0-1 atlas."""
    verts, faces, zones, charts, owner = [], [], [], [], []
    for name, m in meshes.items():
        base, cbase = len(verts), (max(charts) + 1 if charts else 0)
        verts += m.verts
        faces += [tuple(i + base for i in f) for f in m.faces]
        zones += m.zones
        owner += [name] * len(m.faces)
        # Zone changes inside a chart also split it, so trim can move to its own atlas.
        charts += [cbase + c * 4 + (1 if z == "trim" else 0) for c, z in zip(m.charts, m.zones)]
    me = bpy.data.meshes.new("PRS_UnwrapTmp")
    me.from_pydata(verts, [], faces)
    me.uv_layers.new(name="UVMap")
    ob = bpy.data.objects.new("PRS_UnwrapTmp", me)
    bpy.context.scene.collection.objects.link(ob)
    bm = bmesh.new()
    bm.from_mesh(me)
    _mark_chart_seams(bm, charts)
    bm.to_mesh(me)
    bm.free()

    for o in bpy.context.selected_objects:
        o.select_set(False)
    bpy.context.view_layer.objects.active = ob
    ob.select_set(True)
    bpy.context.scene.tool_settings.use_uv_select_sync = True
    bpy.ops.object.mode_set(mode="EDIT")
    bpy.ops.mesh.select_all(action="SELECT")
    bpy.ops.uv.unwrap(method="ANGLE_BASED", fill_holes=True, margin=0.0)
    bpy.ops.uv.average_islands_scale()
    bpy.ops.object.mode_set(mode="OBJECT")

    starts = np.zeros(len(me.polygons), dtype=np.int32)
    totals = np.zeros_like(starts)
    me.polygons.foreach_get("loop_start", starts)
    me.polygons.foreach_get("loop_total", totals)
    uv = np.empty(len(me.loops) * 2, dtype=np.float32)
    me.uv_layers["UVMap"].data.foreach_get("uv", uv)
    uv = uv.reshape(-1, 2)
    for k, z in enumerate(zones):
        if z in ISLAND_SCALE:
            uv[starts[k]:starts[k] + totals[k]] *= ISLAND_SCALE[z]
    me.uv_layers["UVMap"].data.foreach_set("uv", uv.ravel())

    for group in ("housing", "trim"):
        sel = np.array([_atlas_group(z) == group for z in zones], dtype=bool)
        me.vertices.foreach_set("select", np.zeros(len(me.vertices), dtype=bool))
        me.edges.foreach_set("select", np.zeros(len(me.edges), dtype=bool))
        me.polygons.foreach_set("select", sel)
        bpy.ops.object.mode_set(mode="EDIT")
        bpy.context.tool_settings.mesh_select_mode = (False, False, True)
        bpy.ops.uv.pack_islands(rotate=True, scale=True, margin_method="FRACTION", margin=margin, shape_method="CONCAVE")
        bpy.ops.object.mode_set(mode="OBJECT")
    uv = np.empty(len(me.loops) * 2, dtype=np.float32)
    me.uv_layers["UVMap"].data.foreach_get("uv", uv)
    uv = uv.reshape(-1, 2)
    out: dict[str, np.ndarray] = {}
    own = np.array(owner)
    for name in meshes:
        idx = np.nonzero(own == name)[0]
        out[name] = np.concatenate([uv[starts[k]:starts[k] + totals[k]] for k in idx])
    bpy.data.objects.remove(ob, do_unlink=True)
    bpy.data.meshes.remove(me)
    return out


def unwrap_part(meshes: dict[str, Mesh]) -> dict[str, np.ndarray]:
    """`_unwrap` memoised on disk by geometry + unwrap source, since ABF + packing takes ~15 s per part."""
    h = hashlib.sha256((inspect.getsource(_unwrap) + inspect.getsource(_mark_chart_seams) + repr(ISLAND_SCALE)).encode())
    for name, m in meshes.items():
        h.update(repr((name, m.verts, m.faces, m.zones, m.charts)).encode())
    path = UV_CACHE / f"{h.hexdigest()[:20]}.npz"
    if path.is_file():
        with np.load(path) as z:
            return {k: z[k] for k in z.files}
    out = _unwrap(meshes)
    UV_CACHE.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f"{path.stem}.{os.getpid()}.npz")
    np.savez_compressed(tmp, **out)
    tmp.replace(path)
    return out


def part_meshes_with_tiles(spec: PartSpec) -> dict[str, Mesh]:
    return {**build_part_meshes(spec), "BakeTiles": bake_tiles()}


def family_role_uvs() -> dict[str, dict[str, np.ndarray]]:
    """Trim UVs of all four parts repacked at equal texel density into the one shared role atlas.

    Returns `{code: {mesh: uv}}` where only the loops of `trim` faces are meaningful.
    """
    parts = {s.code: part_meshes_with_tiles(s) for s in ALL_SPECS}
    uvs = {c: unwrap_part(m) for c, m in parts.items()}
    h = hashlib.sha256(inspect.getsource(_pack_role_atlas).encode())
    for c in parts:
        for n in parts[c]:
            h.update(uvs[c][n].tobytes())
    path = UV_CACHE / f"role_{h.hexdigest()[:20]}.npz"
    if not path.is_file():
        packed = _pack_role_atlas(parts, uvs)
        tmp = path.with_name(f"{path.stem}.{os.getpid()}.npz")
        np.savez_compressed(tmp, **{f"{c}|{n}": a for c, d in packed.items() for n, a in d.items()})
        tmp.replace(path)
    out: dict[str, dict[str, np.ndarray]] = {}
    with np.load(path) as z:
        for key in z.files:
            c, n = key.split("|")
            out.setdefault(c, {})[n] = z[key]
    return out


def _pack_role_atlas(parts: dict[str, dict[str, Mesh]], uvs: dict[str, dict[str, np.ndarray]]) -> dict[str, dict[str, np.ndarray]]:
    verts, faces, uv_out, where = [], [], [], []
    for ci, (code, meshes) in enumerate(parts.items()):
        a3 = a2 = 0.0
        block = []
        for name, m in meshes.items():
            k0 = 0
            for f, z in zip(m.faces, m.zones):
                uv = uvs[code][name][k0:k0 + len(f)]
                if z == "trim":
                    pts = [Vector(m.verts[i]) for i in f]
                    a3 += sum((pts[i] - pts[0]).cross(pts[i + 1] - pts[0]).length for i in range(1, len(f) - 1))
                    q = np.roll(uv, -1, axis=0)
                    a2 += abs(float((uv[:, 0] * q[:, 1] - q[:, 0] * uv[:, 1]).sum()))
                    block.append((name, k0, pts, uv))
                k0 += len(f)
        density = math.sqrt(a3 / a2)
        for name, k0, pts, uv in block:
            faces.append(tuple(range(len(verts), len(verts) + len(pts))))
            verts += pts
            uv_out.append(uv * density + np.array([4.0 * ci, 0.0]))
            where.append((code, name, k0, len(pts)))
    me = bpy.data.meshes.new("PRS_RoleTmp")
    me.from_pydata(verts, [], faces)
    me.uv_layers.new(name="UVMap").data.foreach_set("uv", np.concatenate(uv_out).astype(np.float32).ravel())
    ob = bpy.data.objects.new("PRS_RoleTmp", me)
    bpy.context.scene.collection.objects.link(ob)
    for o in bpy.context.selected_objects:
        o.select_set(False)
    bpy.context.view_layer.objects.active = ob
    ob.select_set(True)
    bpy.context.scene.tool_settings.use_uv_select_sync = True
    bpy.ops.object.mode_set(mode="EDIT")
    bpy.ops.mesh.select_all(action="SELECT")
    bpy.ops.mesh.remove_doubles(threshold=1e-6)
    bpy.ops.uv.pack_islands(rotate=True, scale=True, margin_method="FRACTION", margin=0.006, shape_method="CONCAVE")
    bpy.ops.object.mode_set(mode="OBJECT")
    flat = np.empty(len(me.loops) * 2, dtype=np.float32)
    me.uv_layers["UVMap"].data.foreach_get("uv", flat)
    flat = flat.reshape(-1, 2)
    out = {c: {n: np.zeros_like(uvs[c][n]) for n in parts[c]} for c in parts}
    assert len(flat) == sum(w[3] for w in where), "role atlas lost faces while welding"
    k = 0
    for code, name, k0, n in where:
        out[code][name][k0:k0 + n] = flat[k:k + n]
        k += n
    bpy.data.objects.remove(ob, do_unlink=True)
    bpy.data.meshes.remove(me)
    return out


def atlas_overlap_report(meshes: dict[str, Mesh], uvs: dict[str, np.ndarray], size: int = 2048) -> dict[str, dict[str, float]]:
    """Rasterise each atlas at texel centres: no double-covered texels, no collapsed faces, UVs inside 0-1."""
    rep: dict[str, dict[str, float]] = {}
    for group in ("housing", "trim"):
        hits = np.zeros((size, size), dtype=np.uint16)
        lo, hi, flat = 1.0, 0.0, 0
        for name, m in meshes.items():
            k0 = 0
            for f, z in zip(m.faces, m.zones):
                pts = uvs[name][k0:k0 + len(f)]
                k0 += len(f)
                if _atlas_group(z) != group:
                    continue
                rel = pts.astype(np.float64) - pts[0]
                q = np.roll(rel, -1, axis=0)
                flat += abs(float((rel[:, 0] * q[:, 1] - q[:, 0] * rel[:, 1]).sum())) < 1e-12
                lo, hi = min(lo, float(pts.min())), max(hi, float(pts.max()))
                p = pts * size - 0.5
                x0, y0 = np.maximum(np.ceil(p.min(0)).astype(int), 0)
                x1, y1 = np.minimum(np.floor(p.max(0)).astype(int), size - 1)
                if x1 < x0 or y1 < y0:
                    continue
                gx, gy = np.meshgrid(np.arange(x0, x1 + 1), np.arange(y0, y1 + 1))
                wind = np.zeros(gx.shape, dtype=bool)  # Even-odd fill copes with concave n-gon caps
                for a, b in zip(p, np.roll(p, -1, axis=0)):
                    if a[1] == b[1]:
                        continue
                    cross = (a[1] > gy) != (b[1] > gy)
                    wind ^= cross & (gx < (b[0] - a[0]) * (gy - a[1]) / (b[1] - a[1]) + a[0])
                hits[y0:y1 + 1, x0:x1 + 1] += wind
        used = int((hits > 0).sum())
        rep[group] = {"overlap_px": int((hits > 1).sum()), "collapsed_faces": flat, "used_pct": round(100.0 * used / size ** 2, 1),
                      "uv_min": round(lo, 4), "uv_max": round(hi, 4)}
    return rep


# ---------------------------------------------------------------------------
# Table -> object
# ---------------------------------------------------------------------------


def _mesh_object(m: Mesh, uv: np.ndarray, mats: dict[str, bpy.types.Material], coll: bpy.types.Collection,
                 parent: bpy.types.Object, frame: Matrix, local: Matrix) -> bpy.types.Object:
    """Create `m` with vertices re-based into `frame` (part space); `local` is its transform under `parent`."""
    inv = frame.inverted()
    me = bpy.data.meshes.new(m.name)
    me.from_pydata([inv @ Vector(p) for p in m.verts], [], m.faces)
    zones = sorted(set(m.zones))
    for z in zones:
        me.materials.append(mats[z])
    me.polygons.foreach_set("material_index", [zones.index(z) for z in m.zones])
    me.polygons.foreach_set("use_smooth", [True] * len(m.faces))
    me.uv_layers.new(name="UVMap").data.foreach_set("uv", uv.astype(np.float32).ravel())
    me.uv_layers.new(name="DetailUV").data.foreach_set("uv", [c for f in m.duv for p in f for c in p])
    me.uv_layers.active = me.uv_layers["UVMap"]
    me.uv_layers["UVMap"].active_render = True
    bm = bmesh.new()
    bm.from_mesh(me)
    for e in bm.edges:
        e.smooth = not (len(e.link_faces) == 2 and e.calc_face_angle(0.0) > math.radians(SHARP_DEG))
    bm.to_mesh(me)
    bm.free()
    me.update()
    ob = bpy.data.objects.new(m.name, me)
    coll.objects.link(ob)
    ob.parent = parent
    ob.matrix_local = local
    ob["prs_zones"] = zones
    mod = ob.modifiers.new("EdgeSplit", "EDGE_SPLIT")
    mod.use_edge_angle = False
    mod.use_edge_sharp = True
    return ob


def _led_frame(spec: PartSpec) -> Matrix:
    """`StatusLED` local `+Y` = outward on both families (Unity local `+Z`), so the spill light sits outside."""
    if isinstance(spec, RadialPodSpec):
        pos = Vector((0.0, -radial_crown_d(spec, 0.0, spec.led_z_m), spec.led_z_m))
        y = Vector(radial_crown_normal(spec, 0.0, spec.led_z_m)).normalized()
    else:
        a = math.radians(spec.led_azimuth_deg)
        y = Vector((math.sin(a), math.cos(a), 0.0))
        pos = y * spec.drum_r_m
    z = (Vector((0.0, 0.0, 1.0)) - y * y.z).normalized()
    x = y.cross(z).normalized()
    m = Matrix((x, y, z)).transposed().to_4x4()
    m.translation = pos
    return m


@dataclass
class PartRig:
    spec: PartSpec
    root: bpy.types.Object
    housing_root: bpy.types.Object
    objects: dict[str, bpy.types.Object]
    pivots: dict[int, bpy.types.Object]
    canopy_root: bpy.types.Object
    armature: bpy.types.Object | None
    canopies: dict[str, tuple[bpy.types.Object, bpy.types.Object]] = field(default_factory=dict)
    uv_report: dict[str, dict[str, float]] = field(default_factory=dict)

    def all_objects(self) -> list[bpy.types.Object]:
        return [self.root, *self.root.children_recursive]


def build_part(spec: PartSpec, mats: dict[str, bpy.types.Material], coll: bpy.types.Collection, *,
               with_canopies: bool = True, check_uv: bool = True,
               role_uvs: dict[str, dict[str, np.ndarray]] | None = None) -> PartRig:
    """Assemble one complete part at the origin, doors closed, canopies hidden."""
    meshes = part_meshes_with_tiles(spec)
    uvs = dict(unwrap_part(meshes))
    if role_uvs is not None:  # Trim faces move from the per-part layout to the family-wide role atlas
        for name, m in meshes.items():
            trim = np.concatenate([np.full(len(f), z == "trim") for f, z in zip(m.faces, m.zones)])
            uvs[name] = np.where(trim[:, None], role_uvs[spec.code][name], uvs[name])
    led_m = _led_frame(spec)
    inv = led_m.inverted()
    led = meshes["StatusLED"]
    r_led = max(math.hypot((inv @ Vector(p)).x, (inv @ Vector(p)).z) for p in led.verts)
    uvs["StatusLED"] = np.array([  # Centred polar UV drives the emissive hot-spot
        (0.5 + 0.48 * q.x / r_led, 0.5 + 0.48 * q.z / r_led) for f in led.faces for q in (inv @ Vector(led.verts[i]) for i in f)
    ], dtype=np.float32)

    root = _new_empty(f"{spec.code.replace('-', '_')}_Root", coll)
    housing = _new_empty("HousingRoot", coll, parent=root)
    pivots = {s: _new_empty(f"HatchPivot_{t}", coll, parent=housing, location=hinge_pivot(spec, s)) for s, t in ((-1, "L"), (1, "R"))}
    bpy.context.view_layer.update()
    objs: dict[str, bpy.types.Object] = {}
    ident = Matrix.Identity(4)
    for name, m in meshes.items():
        parent, frame, local = housing, ident, ident
        if name.startswith("HatchCover"):
            side = -1 if name.endswith("_L") else 1
            parent, frame = pivots[side], Matrix.Translation(Vector(hinge_pivot(spec, side)))
        elif name.startswith("StatusLED"):
            parent, frame, local = (root if name == "StatusLED" else housing), led_m, led_m
        objs[name] = _mesh_object(m, uvs[name], mats, coll, parent, frame, local)

    tiles = objs["BakeTiles"]
    tiles.hide_render = tiles.hide_viewport = True
    tiles.matrix_local = Matrix.Translation((0.0, 5.0, 0.0))
    root["prs_strap_tile"], root["prs_steel_tile"] = [float(v) for v in uvs["BakeTiles"][:4].ravel()], [float(v) for v in uvs["BakeTiles"][4:8].ravel()]
    objs["COLLIDER_Housing"] = _collider(spec, mats, coll, root)
    radial = isinstance(spec, RadialPodSpec)
    croot = _new_empty("CanopyRoot", coll, parent=root, location=radial_canopy_root(spec) if radial else inline_canopy_root(spec))
    rig = PartRig(spec, root, housing, objs, pivots, croot, None)
    if with_canopies:
        if radial:
            stream = Vector((0.0, -math.sin(math.radians(32.0)), math.cos(math.radians(32.0))))
        else:
            stream = Vector((0.0, -math.sin(math.radians(spec.riser_cant_deg)), math.cos(math.radians(spec.riser_cant_deg))))
        _build_canopies(rig, mats, coll, stream)
    if check_uv:
        rig.uv_report = atlas_overlap_report(meshes, uvs)
    pose_part(rig)
    return rig


def _collider(spec: PartSpec, mats: dict[str, bpy.types.Material], coll: bpy.types.Collection, root: bpy.types.Object) -> bpy.types.Object:
    bm = bmesh.new()
    if isinstance(spec, RadialPodSpec):
        bmesh.ops.create_cube(bm, size=1.0, matrix=Matrix.Translation((0.0, -0.46 * spec.depth_m, 0.0))
                              @ Matrix.Diagonal((spec.width_m * 0.90, spec.depth_m * 0.92, spec.length_m * 0.90, 1.0)))
    else:
        bmesh.ops.create_cone(bm, cap_ends=True, segments=24, radius1=spec.r_out_m, radius2=spec.r_out_m, depth=spec.height_m)
    me = bpy.data.meshes.new("COLLIDER_Housing")
    bm.to_mesh(me)
    bm.free()
    ob = bpy.data.objects.new("COLLIDER_Housing", me)
    coll.objects.link(ob)
    ob.parent = root
    ob.hide_render = ob.hide_viewport = True
    return ob


def assign_zone_materials(rig: PartRig, mats: dict[str, bpy.types.Material]) -> None:
    """Swap finish/role by zone; housing finish and role trim are independent dictionaries."""
    for ob in rig.objects.values():
        for i, z in enumerate(ob.get("prs_zones", [])):
            if z in mats:
                ob.data.materials[i] = mats[z]


def pose_part(rig: PartRig, *, open_deg: float = 0.0, bag: bool = True, canopy: str | None = None) -> None:
    """Pose hatches and show either the packed bag or one deployed role canopy (+ static bridle)."""
    for side, piv in rig.pivots.items():
        piv.rotation_euler = (0.0, 0.0, math.radians(hinge_open_sign(rig.spec, side) * open_deg))
    show = {"PackedCanopyBag": bag, "RiserStrop": canopy is not None}
    for name, on in show.items():
        rig.objects[name].hide_render = rig.objects[name].hide_viewport = not on
    for role, pair in rig.canopies.items():
        for ob in pair:
            ob.hide_render = ob.hide_viewport = role != canopy


# ---------------------------------------------------------------------------
# Role canopies on one shared armature (approved shapes: vented DGB, conical ribbon, cruciform)
# ---------------------------------------------------------------------------


def _build_canopies(rig: PartRig, mats: dict[str, bpy.types.Material], coll: bpy.types.Collection, stream: Vector) -> None:
    rig_root = _new_empty("RiserRig", coll, parent=rig.canopy_root)
    tiles = (rig.root["prs_strap_tile"], rig.root["prs_steel_tile"])
    rig.armature, rig.canopies = build_role_canopies(rig.spec, mats, coll, rig_root, stream, tiles)


def build_role_canopies(spec: PartSpec, mats: dict[str, bpy.types.Material], coll: bpy.types.Collection, parent: bpy.types.Object,
                        stream: Vector, tiles: tuple) -> tuple[bpy.types.Object, dict[str, tuple[bpy.types.Object, bpy.types.Object]]]:
    """Every role canopy of a part, skinned to one 11-bone armature at the part's unified skirt plane."""
    a = stream.normalized()
    swivel, skirt = a * spec.riser_len_m, a * (spec.riser_len_m + spec.skirt_len_m)
    main = spec.roles[0]
    arm = _create_canopy_armature(
        "Canopy", coll, parent, base_pos=Vector((0.0, 0.0, 0.0)), swivel_pos=swivel, axis=a,
        skirt_center=skirt, dome_h=main.radius_m * 0.66, radius_m=main.radius_m)
    rad = spec.riser_half_r_m if isinstance(spec, InlineWaferSpec) else 0.0065
    return arm, {r.role: _build_role_canopy(r, mats, coll, parent, arm, a, swivel, skirt, rad, tiles) for r in spec.roles}


def _create_canopy_armature(
    name: str,
    coll: bpy.types.Collection,
    parent: bpy.types.Object,
    *,
    base_pos: Vector,
    swivel_pos: Vector,
    axis: Vector,
    skirt_center: Vector,
    dome_h: float,
    radius_m: float,
) -> bpy.types.Object:
    """Create procedural-motion-ready armature aligned with `preview/src/{physics,canopy_rig}.js`.

    Bone chain:
      B_RiserBase -> B_RiserMid -> B_Swivel -> B_CanopySkirt -> B_CanopyRing_2 -> B_CanopyRing_1 -> B_CanopyApex
      and 4 quadrant lobe tips (`B_Lobe_N/E/S/W`) parented to `B_CanopySkirt` for rustling & ground-drape.
    """
    a = axis.normalized()
    ref = Vector((1.0, 0.0, 0.0)) if abs(a.x) < 0.85 else Vector((0.0, 1.0, 0.0))
    u = a.cross(ref).normalized()
    v = a.cross(u).normalized()

    arm_data = bpy.data.armatures.new(f"{name}_ArmatureData")
    arm_obj = bpy.data.objects.new(f"{name}Armature", arm_data)
    coll.objects.link(arm_obj)
    arm_obj.parent = parent

    bpy.context.view_layer.objects.active = arm_obj
    bpy.ops.object.mode_set(mode="EDIT")
    eb = arm_data.edit_bones

    def _bone(bname: str, head: Vector, tail: Vector, bparent: bpy.types.EditBone | None = None) -> bpy.types.EditBone:
        b = eb.new(bname)
        b.head = head
        b.tail = tail if (tail - head).length > 1e-4 else head + a * 0.05
        if bparent is not None:
            b.parent = bparent
        return b

    p_mid = base_pos.lerp(swivel_pos, 0.5)
    b_r0 = _bone("B_RiserBase", base_pos, p_mid)
    b_r1 = _bone("B_RiserMid", p_mid, swivel_pos, b_r0)
    b_sw = _bone("B_Swivel", swivel_pos, skirt_center, b_r1)
    b_sk = _bone("B_CanopySkirt", skirt_center, skirt_center + a * (dome_h * 0.35), b_sw)
    b_r2 = _bone("B_CanopyRing_2", skirt_center + a * (dome_h * 0.35), skirt_center + a * (dome_h * 0.72), b_sk)
    b_r1c = _bone("B_CanopyRing_1", skirt_center + a * (dome_h * 0.72), skirt_center + a * dome_h, b_r2)
    _bone("B_CanopyApex", skirt_center + a * dome_h, skirt_center + a * (dome_h + 0.08), b_r1c)

    for lbl, dvec in (("N", u), ("E", v), ("S", -u), ("W", -v)):
        _bone(f"B_Lobe_{lbl}", skirt_center + dvec * (radius_m * 0.45), skirt_center + dvec * radius_m, b_sk)

    bpy.ops.object.mode_set(mode="OBJECT")
    arm_obj.hide_render = True
    return arm_obj


def _bind_canopy_weights(
    mesh_obj: bpy.types.Object,
    arm_obj: bpy.types.Object,
    skirt_center: Vector,
    axis: Vector,
    dome_h: float,
    radius_m: float,
) -> None:
    """Assign smooth linear skinning weights (summing to 1) to `CanopyArmature`."""
    a = axis.normalized()
    ref = Vector((1.0, 0.0, 0.0)) if abs(a.x) < 0.85 else Vector((0.0, 1.0, 0.0))
    u = a.cross(ref).normalized()
    v = a.cross(u).normalized()

    vgroups = {b.name: mesh_obj.vertex_groups.new(name=b.name) for b in arm_obj.data.bones}
    for vert in mesh_obj.data.vertices:
        rel = vert.co - skirt_center
        h_frac = max(0.0, min(1.0, rel.dot(a) / max(1e-4, dome_h)))
        du, dv = rel.dot(u), rel.dot(v)
        if h_frac < 0.35:
            w_sk = 1.0 - h_frac / 0.35
            # Quadrant lobe influence near the hem drives wind rustle and the ground-drape fold
            lobe = ("B_Lobe_N" if du >= 0 else "B_Lobe_S") if abs(du) >= abs(dv) else ("B_Lobe_E" if dv >= 0 else "B_Lobe_W")
            vgroups["B_CanopySkirt"].add([vert.index], 0.65 * w_sk, "REPLACE")
            vgroups[lobe].add([vert.index], 0.35 * w_sk, "REPLACE")
            vgroups["B_CanopyRing_2"].add([vert.index], 1.0 - w_sk, "REPLACE")
        elif h_frac < 0.72:
            t = (h_frac - 0.35) / 0.37
            vgroups["B_CanopyRing_2"].add([vert.index], 1.0 - t, "REPLACE")
            vgroups["B_CanopyRing_1"].add([vert.index], t, "ADD")
        else:
            t = (h_frac - 0.72) / 0.28
            vgroups["B_CanopyRing_1"].add([vert.index], 1.0 - t, "REPLACE")
            vgroups["B_CanopyApex"].add([vert.index], t, "ADD")

    mod = mesh_obj.modifiers.new("Armature", "ARMATURE")
    mod.object = arm_obj


def _build_role_canopy(role: CanopyRole, mats: dict[str, bpy.types.Material], coll: bpy.types.Collection,
                       parent: bpy.types.Object, arm: bpy.types.Object, a: Vector, swivel_pos: Vector,
                       skirt_center: Vector, riser_r: float, tiles: tuple) -> tuple[bpy.types.Object, bpy.types.Object]:
    """Build `Canopy_<Role>` + `RiserLines_<Role>` in `CanopyRoot` space; the riser starts at `(0, 0, 0)`."""
    shape: CanopyShape = role.shape
    canopy_radius_m = role.radius_m
    ref = Vector((1.0, 0.0, 0.0)) if abs(a.x) < 0.85 else Vector((0.0, 1.0, 0.0))
    u = a.cross(ref).normalized()
    v = a.cross(u).normalized()
    lr = max(0.008, min(0.013, 0.0026 * canopy_radius_m))  # Suspension-line radius

    bm_canopy = bmesh.new()
    uv_layer = bm_canopy.loops.layers.uv.verify()
    bm_lines = bmesh.new()

    # Slim where it leaves the roller or bay lip, then thick enough to stay visible from the ground
    run = swivel_pos.length
    _add_tube_along_points(bm_lines, [a * h for h in (0.0, 0.35, 0.9, 0.5 * run, run)], riser_r, riser_r * 0.85, 0, segments=8,
                           taper=[1.0, 1.0, 2.4, 2.4, 2.4])
    _add_tube_along_points(bm_lines, [swivel_pos - a * 0.07, swivel_pos + a * 0.07], 0.036, 0.036, 1, segments=10)

    dome_h = canopy_radius_m * 0.65

    if shape == "main_dgb":
        # Vented Disk-Gap-Band Main (16 gores, physical gap s=0.77..0.84 bridged by 16 Kevlar tapes, apex vent)
        n_gores = 16
        cols = n_gores * 3  # 48 circumferential segments for smooth gore billow
        dome_h = canopy_radius_m * 0.66
        band_rings = [(0.00, 1.00, 1.00), (0.10, 1.02, 0.92), (0.18, 1.03, 0.84)]
        disk_rings = [
            (0.26, 1.03, 0.77),
            (0.42, 0.98, 0.64),
            (0.60, 0.87, 0.50),
            (0.77, 0.68, 0.36),
            (0.92, 0.42, 0.24),
            (1.00, 0.16, 0.14),  # Open circular apex vent
        ]

        def _strip(rdefs: list[tuple[float, float, float]]) -> None:
            grid: list[list[tuple[bmesh.types.BMVert, float, float]]] = []
            for zf, rf, s_uv in rdefs:
                row = []
                for c in range(cols):
                    ang = 2.0 * math.pi * c / cols
                    gore_phase = abs(math.sin(ang * 0.5 * n_gores))
                    rr = canopy_radius_m * rf * (1.0 + 0.035 * gore_phase)
                    pos = skirt_center + a * (zf * dome_h) + (u * math.cos(ang) + v * math.sin(ang)) * rr
                    uu = 0.5 + 0.48 * s_uv * math.cos(ang)
                    vv = 0.5 + 0.48 * s_uv * math.sin(ang)
                    row.append((bm_canopy.verts.new(pos), uu, vv))
                grid.append(row)
            for ri in range(len(grid) - 1):
                for c in range(cols):
                    cn = (c + 1) % cols
                    v00, u00, w00 = grid[ri][c]
                    v01, u01, w01 = grid[ri][cn]
                    v11, u11, w11 = grid[ri + 1][cn]
                    v10, u10, w10 = grid[ri + 1][c]
                    f = bm_canopy.faces.new((v00, v01, v11, v10))
                    f.material_index = 0
                    for lp, (tu, tv) in zip(f.loops, ((u00, w00), (u01, w01), (u11, w11), (u10, w10))):
                        lp[uv_layer].uv = (tu, tv)

        _strip(band_rings)
        _strip(disk_rings)

        # 16 Kevlar load tapes bridging physical Disk-Gap-Band slot + 16 suspension lines
        for g in range(n_gores):
            ang = 2.0 * math.pi * g / n_gores
            rad_dir = u * math.cos(ang) + v * math.sin(ang)
            p_sk = skirt_center + rad_dir * canopy_radius_m
            _add_tube_along_points(bm_lines, [swivel_pos + a * 0.015 + rad_dir * 0.008, p_sk], lr, lr, 0, segments=5)
            p_b = skirt_center + a * (0.17 * dome_h) + rad_dir * (canopy_radius_m * 1.03)
            p_d = skirt_center + a * (0.27 * dome_h) + rad_dir * (canopy_radius_m * 1.03)
            _add_tube_along_points(bm_lines, [p_b, p_d], lr * 2.0, lr, 0, segments=4)

    elif shape == "drogue_ribbon":
        # Conical Ribbon Drogue: 5 concentric Kevlar ribbon bands with open airflow slots + 12 radial tapes
        n_tapes = 12
        cols = 36
        dome_h = canopy_radius_m * 0.92
        ribbon_bands = [
            (0.00, 0.14, 1.00, 0.93),
            (0.20, 0.34, 0.89, 0.80),
            (0.40, 0.54, 0.75, 0.64),
            (0.60, 0.74, 0.58, 0.45),
            (0.80, 0.94, 0.38, 0.22),
        ]
        for z0, z1, r0, r1 in ribbon_bands:
            ring0, ring1 = [], []
            for c in range(cols):
                ang = 2.0 * math.pi * c / cols
                rad_dir = u * math.cos(ang) + v * math.sin(ang)
                p0 = skirt_center + a * (z0 * dome_h) + rad_dir * (canopy_radius_m * r0)
                p1 = skirt_center + a * (z1 * dome_h) + rad_dir * (canopy_radius_m * r1)
                ring0.append((bm_canopy.verts.new(p0), 0.5 + 0.48 * r0 * math.cos(ang), 0.5 + 0.48 * r0 * math.sin(ang)))
                ring1.append((bm_canopy.verts.new(p1), 0.5 + 0.48 * r1 * math.cos(ang), 0.5 + 0.48 * r1 * math.sin(ang)))
            for c in range(cols):
                cn = (c + 1) % cols
                v00, u00, w00 = ring0[c]
                v01, u01, w01 = ring0[cn]
                v11, u11, w11 = ring1[cn]
                v10, u10, w10 = ring1[c]
                f = bm_canopy.faces.new((v00, v01, v11, v10))
                f.material_index = 0
                for lp, (tu, tv) in zip(f.loops, ((u00, w00), (u01, w01), (u11, w11), (u10, w10))):
                    lp[uv_layer].uv = (tu, tv)

        for k in range(n_tapes):
            ang = 2.0 * math.pi * k / n_tapes
            rad_dir = u * math.cos(ang) + v * math.sin(ang)
            p_sk = skirt_center + rad_dir * canopy_radius_m
            p_top = skirt_center + a * (0.96 * dome_h) + rad_dir * (canopy_radius_m * 0.20)
            _add_tube_along_points(bm_lines, [swivel_pos + a * 0.015 + rad_dir * 0.008, p_sk], lr, lr, 0, segments=5)
            _add_tube_along_points(bm_lines, [p_sk, p_top], lr * 2.0, lr, 0, segments=4)

    else:
        # Cruciform (Cross) Drag Chute: reinforced square crown + 4 billowing orthogonal cross arms!
        arm_w = canopy_radius_m * 0.54     # Half-width of central square & each cross arm
        arm_reach = canopy_radius_m / 0.902  # The arms billow in to 0.902 at the tips: finished span = 2 R
        dome_h = canopy_radius_m * 0.62

        def _cross_point(lx: float, ly: float) -> tuple[Vector, float, float]:
            # Map flat cross coords (lx, ly) into natural billowing curved cruciform canopy
            r_norm = min(1.0, math.hypot(lx, ly) / arm_reach)
            # Crown peaks at dome_h, arms curve gracefully down toward skirt_center
            z_off = dome_h * math.cos(r_norm * math.pi * 0.48)
            s_xy = 0.72 + 0.28 * (1.0 - r_norm * 0.35)
            pos = skirt_center + a * z_off + (u * lx + v * ly) * s_xy
            tu = 0.5 + 0.46 * (lx / arm_reach)
            tv = 0.5 + 0.46 * (ly / arm_reach)
            return pos, tu, tv

        def _add_grid_patch(xs: list[float], ys: list[float]) -> None:
            grid = []
            for x in xs:
                row = []
                for y in ys:
                    p, tu, tv = _cross_point(x, y)
                    row.append((bm_canopy.verts.new(p), tu, tv))
                grid.append(row)
            for ix in range(len(xs) - 1):
                for iy in range(len(ys) - 1):
                    v00, u00, w00 = grid[ix][iy]
                    v10, u10, w10 = grid[ix + 1][iy]
                    v11, u11, w11 = grid[ix + 1][iy + 1]
                    v01, u01, w01 = grid[ix][iy + 1]
                    f = bm_canopy.faces.new((v00, v10, v11, v01))
                    f.material_index = 0
                    for lp, (tu, tv) in zip(f.loops, ((u00, w00), (u10, w10), (u11, w11), (u01, w01))):
                        lp[uv_layer].uv = (tu, tv)

        n_c = 5
        c_pts = [-arm_w + 2.0 * arm_w * i / (n_c - 1) for i in range(n_c)]
        a_pos = [arm_w + (arm_reach - arm_w) * i / 4.0 for i in range(5)]
        a_neg = [-arm_reach + (arm_reach - arm_w) * i / 4.0 for i in range(5)]
        _add_grid_patch(c_pts, c_pts)
        _add_grid_patch(a_pos, c_pts)
        _add_grid_patch(a_neg, c_pts)
        _add_grid_patch(c_pts, a_pos)
        _add_grid_patch(c_pts, a_neg)

        # 16 corner/hem suspension lines (4 per cross arm tip) + heavy dark Kevlar arm edge tapes
        for arm_pts in (
            [(arm_reach, -arm_w), (arm_reach, -arm_w * 0.33), (arm_reach, arm_w * 0.33), (arm_reach, arm_w)],
            [(-arm_reach, -arm_w), (-arm_reach, -arm_w * 0.33), (-arm_reach, arm_w * 0.33), (-arm_reach, arm_w)],
            [(-arm_w, arm_reach), (-arm_w * 0.33, arm_reach), (arm_w * 0.33, arm_reach), (arm_w, arm_reach)],
            [(-arm_w, -arm_reach), (-arm_w * 0.33, -arm_reach), (arm_w * 0.33, -arm_reach), (arm_w, -arm_reach)],
        ):
            for lx, ly in arm_pts:
                p_tip, _, _ = _cross_point(lx, ly)
                _add_tube_along_points(bm_lines, [swivel_pos + a * 0.015, p_tip], lr, lr, 0, segments=5)

    tag = role.role.capitalize()
    _make_double_sided(bm_canopy, skirt_center - a * dome_h, 0.006)
    _map_lines_to_tiles(bm_lines, tiles)
    canopy = _finish_soft_mesh(f"Canopy_{tag}", bm_canopy, [mats["canopy"]], coll, parent)
    lines = _finish_soft_mesh(f"RiserLines_{tag}", bm_lines, [mats["strap"]], coll, parent)
    _bind_canopy_weights(canopy, arm, skirt_center, a, dome_h, canopy_radius_m)
    _bind_line_weights(lines, arm, swivel_pos.length, (skirt_center - swivel_pos).length, a)
    return canopy, lines


def _make_double_sided(bm: bmesh.types.BMesh, inside: Vector, gap: float) -> None:
    """KSP culls back faces: add an inner cloth layer `gap` inside the outer one with flipped winding."""
    bm.normal_update()
    flip = [f for f in bm.faces if f.normal.dot(f.calc_center_median() - inside) < 0.0]
    bmesh.ops.reverse_faces(bm, faces=flip)
    bm.normal_update()
    off = {v: v.co - v.normal * gap for v in bm.verts}
    order = list(off)
    dup = bmesh.ops.duplicate(bm, geom=[*bm.verts, *bm.edges, *bm.faces])
    vmap = dup["vert_map"]
    for v in order:
        vmap[v].co = off[v]
    bmesh.ops.reverse_faces(bm, faces=[g for g in dup["geom"] if isinstance(g, bmesh.types.BMFace)])


def _map_lines_to_tiles(bm: bmesh.types.BMesh, tiles: tuple) -> None:
    """Lines and swivels use the `PRS_HousingMat` strap / steel swatches (material slots 0 / 1 -> tiles)."""
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    uv = bm.loops.layers.uv.verify()
    for f in bm.faces:
        c = np.array(tiles[1 if f.material_index == 1 else 0], dtype=float).reshape(4, 2)
        mid = c.mean(axis=0)
        n = len(f.loops)
        for i, lp in enumerate(f.loops):
            q = c[i] if n == 4 else mid + (c[0] - mid) * math.cos(2 * math.pi * i / n) + (c[1] - mid) * math.sin(2 * math.pi * i / n)
            lp[uv].uv = mid + (q - mid) * 0.70
        f.material_index = 0


def _finish_soft_mesh(name: str, bm: bmesh.types.BMesh, mats: list[bpy.types.Material], coll: bpy.types.Collection,
                      parent: bpy.types.Object) -> bpy.types.Object:
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    me.uv_layers[0].name = "UVMap"
    me.polygons.foreach_set("use_smooth", [True] * len(me.polygons))
    for mt in mats:
        me.materials.append(mt)
    ob = bpy.data.objects.new(name, me)
    coll.objects.link(ob)
    ob.parent = parent
    return ob


def _bind_line_weights(ob: bpy.types.Object, arm: bpy.types.Object, riser: float, skirt: float, a: Vector) -> None:
    """Riser and suspension lines follow the same bone chain as the cloth they are sewn to."""
    chain = [(0.0, "B_RiserBase"), (0.5 * riser, "B_RiserMid"), (riser, "B_Swivel"), (riser + skirt, "B_CanopySkirt")]
    groups = {b: ob.vertex_groups.new(name=b) for _, b in chain}
    for vert in ob.data.vertices:
        h = max(0.0, min(riser + skirt, vert.co.dot(a)))
        for (h0, b0), (h1, b1) in zip(chain, chain[1:]):
            if h <= h1:
                t = (h - h0) / (h1 - h0)
                groups[b0].add([vert.index], 1.0 - t, "REPLACE")
                groups[b1].add([vert.index], t, "REPLACE")
                break
    ob.modifiers.new("Armature", "ARMATURE").object = arm
