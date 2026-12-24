"""ALR-50 Phase 3 geometry pieces and their shared, non-overlapping 2048 bake layout.

The hull is cut into 30 deg sectors. Each unique sector is unwrapped once; TankShell_{3,4,6}x are assembled from
rotated copies, so every variant shares the same baked texels by construction. Legs share one unwrapped rig.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
import heapq
import math
from pathlib import Path
from typing import Callable, Iterable

import bmesh
import bpy
from mathutils import Matrix, Vector
import numpy as np

import actuator
import collar
import detail_maps
import footpad
import kinematics as K
from mesh_utils import DARK, EDGE_SPLIT_DEG, finish, FRAME, GUNMETAL
import mounts
import primary_leg
import uv_pack

TEX = 2048
UV = "UVMap"
SCALE_HINT = Path(__file__).resolve().parent / "out" / "p3" / "pack_scale.txt"
SHARP = math.radians(EDGE_SPLIT_DEG)
PLAIN_A, PLAIN_B, BAND_TEXT = 60, 150, int(detail_maps.DESIGNATION_AZ)
SERVICE_AZ = tuple(int(a) for a in detail_maps.TEXT_AZ)
BAND_Z = (collar.SEAM_Z + 0.012, K.Z_TOP - 0.020)
BEND = math.radians(12.0)
SLIVER = 0.032  # metres; narrower strips stay attached to a neighbour
GUTTER_PX = 6.0  # guaranteed clear space between islands
WEDGE_SEGS = 3  # bulkhead lathe segments per 30 deg wedge
Part = tuple[bpy.types.Mesh, Matrix, bool]  # mesh, placement, canonical (owns its texels)


@dataclass
class Pieces:
    mesh: dict[str, bpy.types.Mesh]


def _turn(deg: float) -> Matrix:
    return Matrix.Rotation(math.radians(deg), 4, "Z")


def _azimuth(v: Vector) -> float:
    return math.degrees(math.atan2(v.y, v.x))


def _delta(a: float, b: float) -> float:
    return abs((a - b + 180.0) % 360.0 - 180.0)


def _subset(src: bpy.types.Mesh, name: str, keep: Callable[[bmesh.types.BMFace], bool]) -> bpy.types.Mesh:
    bm = bmesh.new()
    bm.from_mesh(src)
    bmesh.ops.delete(bm, geom=[f for f in bm.faces if not keep(f)], context="FACES")
    out = bpy.data.meshes.new(name)
    bm.to_mesh(out)
    bm.free()
    for mat in src.materials:
        out.materials.append(mat)
    return out


def _is_cap(f: bmesh.types.BMFace) -> bool:
    return len(f.verts) == 3 and min(v.co.xy.length for v in f.verts) < 1e-6


def _mesh_from(name: str, build: Callable[[bmesh.types.BMesh], None], kind: str,
               legs: tuple[int, ...] = ()) -> bpy.types.Mesh:
    bm = bmesh.new()
    build(bm)
    mesh = finish(bm, name)
    detail_maps.assign_uv(mesh, kind, legs)
    return mesh


def make_pieces() -> Pieces:
    """Every uniquely textured mesh, with materials and Detail UVs but before unwrapping."""
    legs = K.LEG_SETS[4]
    hull = _mesh_from("hull4", lambda bm: collar.add_hull(bm, legs), "shell", legs)

    def sector(az: int, band: bool) -> Callable[[bmesh.types.BMFace], bool]:
        def keep(f: bmesh.types.BMFace) -> bool:
            c = f.calc_center_median()
            in_band = BAND_Z[0] < c.z < BAND_Z[1]
            return not _is_cap(f) and _delta(_azimuth(c), az) < 14.99 and in_band == band
        return keep

    def bay(f: bmesh.types.BMFace) -> bool:
        return not _is_cap(f) and _delta(_azimuth(f.calc_center_median()), 0) < 15.01

    def blade(bm: bmesh.types.BMesh) -> None:
        primary_leg.add_blade(bm)
        footpad.add_sole(bm)

    mesh = {
        "bay": _subset(hull, "bay", bay),
        "plain_a": _subset(hull, "plain_a", sector(PLAIN_A, False)),
        "plain_b": _subset(hull, "plain_b", sector(PLAIN_B, False)),
        "band": _subset(hull, "band", sector(PLAIN_A, True)),
        "band_text": _subset(hull, "band_text", sector(BAND_TEXT, True)),
        "caps": _subset(hull, "caps", lambda f: _is_cap(f) and _delta(_azimuth(f.calc_center_median()), 0) < 15.0),
        "hardware": _mesh_from("hardware", lambda bm: collar.leg_hardware(bm, Matrix.Identity(4)), "neutral"),
        "conduit": _mesh_from("conduit", collar.add_conduit, "shell", legs),
        "latch": _mesh_from("latch", lambda bm: collar.add_latch(bm, collar.LATCH_AZ[0]), "shell", legs),
        "blade": _mesh_from("blade", blade, "blade"),
    }
    for name, built, kind in (("frame", actuator.build_frame(), "door"), ("sleeve", actuator.build_sleeve(), "neutral"),
                              ("rod", actuator.build_rod(), "neutral"), ("pins", collar.build_hinge_pins(), "neutral")):
        detail_maps.assign_uv(built, kind)
        mesh[name] = built
    mesh["wedge"] = _subset(mounts.build_bulkhead(), "wedge", lambda f: 0.0 < _azimuth(f.calc_center_median()) < 30.0)
    for name, (solid, width) in mounts.solids().items():
        mesh[name] = solid if width == 360.0 else _subset(
            solid, name, lambda f, w=width: _azimuth(f.calc_center_median()) % 360.0 < w)
    return Pieces(mesh)


# --- Unwrap ---------------------------------------------------------------------------------------
def _weight(piece: str, f: bmesh.types.BMFace) -> float:
    """Texel priority: hidden or permanently shaded faces give their space to the visible skin."""
    c, n, m = f.calc_center_median(), f.normal, f.material_index
    if piece == "caps":
        return 0.02 if c.z < 0 else 0.45
    if piece in ("bay", "hardware") and m == DARK:
        return 0.60
    if piece in ("bay", "hardware") and m == GUNMETAL:
        return 0.75
    if piece == "frame":
        if m == DARK:
            return 0.12
        if n.x < -0.9 and c.x > -0.02:  # inner skin of the door, behind the barrel
            return 0.45
        if abs(c.y) < 0.19 and c.z > -0.06 and c.x < -0.02:
            return 0.35
    if piece == "sleeve" and m == DARK:
        return 0.12
    if piece == "wedge" or piece in mounts.OWNER or piece in K.HUBS:
        if n.z > 0.15 or (piece.startswith("web") and abs(n.x) > 0.9):
            return 0.08  # buried in the deck or the hub
        if piece.startswith("cup") and m == FRAME and n.x * c.x + n.y * c.y > 0.0:
            return 0.35  # back of the cup body, behind its rim
        return 1.25
    if m == DARK and c.z < K.Z_SHELL_CAP and c.xy.length < K.R_RECESS + 0.01 and piece in ("bay", "plain_a", "plain_b"):
        return 0.30
    if piece == "blade" and (c.z < 0.34 or (m == DARK and n.x > -0.2)):
        return 0.60
    return 1.0


def _components(bm: bmesh.types.BMesh) -> list[list[bmesh.types.BMFace]]:
    """Face groups connected across edges that are not UV seams."""
    seen: set[int] = set()
    out = []
    for start in bm.faces:
        if start.index in seen:
            continue
        stack, comp = [start], []
        seen.add(start.index)
        while stack:
            f = stack.pop()
            comp.append(f)
            for e in f.edges:
                if e.seam:
                    continue
                for g in e.link_faces:
                    if g.index not in seen:
                        seen.add(g.index)
                        stack.append(g)
        out.append(comp)
    return out


def _mark_seams(bm: bmesh.types.BMesh, corner, veto: set[int], bends: set[int]) -> None:
    """Seam every CNC edge, then re-attach slivers (chamfers, V-grooves) to their widest neighbour.

    Shading still splits on those edges; they just do not deserve an island of their own. Faces whose first corner
    is in `veto` folded over themselves when attached, so they stay separate; `bends` are also cut at every kink.
    """
    for e in bm.edges:
        kink = all(f.loops[0][corner] in bends for f in e.link_faces)
        e.seam = len(e.link_faces) != 2 or e.calc_face_angle(0.0) > (BEND if kink else SHARP)
    comps = _components(bm)
    home = {f.index: k for k, c in enumerate(comps) for f in c}
    width = []
    for k, comp in enumerate(comps):
        rim = sum(e.calc_length() for f in comp for e in f.edges if e.seam)
        width.append(2.0 * sum(f.calc_area() for f in comp) / max(rim, 1e-9))
    planar = [sum((f.normal * f.calc_area() for f in c), Vector()).length / sum(f.calc_area() for f in c) for c in comps]
    for k in sorted(range(len(comps)), key=lambda n: width[n]):
        if width[k] > SLIVER:
            break
        if any(f.loops[0][corner] in veto for f in comps[k]):
            continue
        shared: dict[int, list[bmesh.types.BMEdge]] = defaultdict(list)
        for f in comps[k]:
            for e in f.edges:
                if e.seam and len(e.link_faces) == 2:
                    for g in e.link_faces:
                        if home[g.index] != k:
                            shared[home[g.index]].append(e)
        rim = sum(e.calc_length() for es in shared.values() for e in es)
        options = {n: es for n, es in shared.items()
                   if width[n] > width[k] * 1.3 and sum(e.calc_length() for e in es) > 0.25 * rim}
        if options:
            longest = max(sum(e.calc_length() for e in es) for es in options.values())
            near = [n for n, es in options.items() if sum(e.calc_length() for e in es) > 0.6 * longest]
            for e in options[max(near, key=lambda n: (planar[n] > 0.9, width[n]))]:
                e.seam = False


def _cut_bay_walls(bm: bmesh.types.BMesh, corner, owner: list[tuple[str, int]]) -> None:
    """Open the bay wall loops at the arch springs, so they pack as short straight strips."""
    springs = []
    for outline in (K.pocket_outline(), K.bay_outline()):
        n = K.ARCH_SEGS
        springs += [outline[0], outline[n], outline[n + 1], outline[-1]] if len(outline) == 2 * n + 2 else [
            outline[0], outline[n], outline[n + 2], outline[-2]]
    for e in bm.edges:
        if owner[e.link_loops[0][corner]][0] != "bay":
            continue
        a, b = (v.co for v in e.verts)
        if abs(a.x - b.x) > 0.010 and math.hypot(a.y - b.y, a.z - b.z) < 0.03 and any(
                math.hypot(a.y - y, a.z - z) < 0.03 and math.hypot(b.y - y, b.z - z) < 0.03 for y, z in springs):
            e.seam = True


def _cut_tube(comp: list[bmesh.types.BMFace]) -> None:
    """Seam one shortest edge path between the two rims of a closed tube so it can lie flat."""
    area = sum(f.calc_area() for f in comp)
    if sum((f.normal * f.calc_area() for f in comp), Vector()).length / area > 0.93:
        return  # already (near) planar or an open developable patch
    rim_edges = {e for f in comp for e in f.edges if e.is_boundary}
    rims, left = [], set(rim_edges)
    while left:
        stack, verts = [left.pop()], set()
        while stack:
            e = stack.pop()
            for v in e.verts:
                verts.add(v)
                for g in v.link_edges:
                    if g in left:
                        left.discard(g)
                        stack.append(g)
        rims.append(verts)
    if len(rims) < 2:
        return
    goal = set().union(*rims[1:])
    dist = {v: 0.0 for v in rims[0]}
    prev: dict[bmesh.types.BMVert, bmesh.types.BMEdge] = {}
    heap = [(0.0, v.index, v) for v in rims[0]]
    heapq.heapify(heap)
    while heap:
        d, _, v = heapq.heappop(heap)
        if d > dist[v]:
            continue
        if v in goal:
            while v in prev:
                prev[v].seam = True
                v = prev[v].other_vert(v)
            return
        for e in v.link_edges:
            if e in rim_edges:
                continue
            w = e.other_vert(v)
            nd = d + e.calc_length()
            if nd < dist.get(w, math.inf):
                dist[w], prev[w] = nd, e
                heapq.heappush(heap, (nd, w.index, w))


def unwrap(pieces: Pieces, gap: float = GUTTER_PX / TEX) -> bpy.types.Object:
    """Unwrap and pack all canonical faces together, then write UVMap back to every piece."""
    bm = bmesh.new()
    corner = bm.loops.layers.int.new("corner")
    weight = bm.faces.layers.float.new("weight")
    owner: list[tuple[str, int]] = []
    for name, mesh in pieces.mesh.items():
        first = len(bm.faces)
        bm.from_mesh(mesh)
        bm.faces.ensure_lookup_table()
        for f in bm.faces[first:]:
            f[weight] = _weight(name, f)
            for loop in f.loops:
                loop[corner] = len(owner)
                owner.append((name, 0))
    # corners were numbered in mesh loop order, so rebuild (piece, loop index) in one pass
    start: dict[str, int] = {}
    for i, (name, _) in enumerate(owner):
        start.setdefault(name, i)
    owner = [(name, i - start[name]) for i, (name, _) in enumerate(owner)]
    for layer in [u for u in bm.loops.layers.uv]:
        bm.loops.layers.uv.remove(layer)
    corner, weight = bm.loops.layers.int["corner"], bm.faces.layers.float["weight"]
    veto: set[int] = set()
    bends: set[int] = set()
    while True:
        obj = _flatten(bm, owner, veto, bends)
        folded = _folded(obj.data) - bends
        if not folded:
            break
        bends |= folded & veto
        veto |= folded
        bpy.data.meshes.remove(obj.data)  # takes the object with it
    bm.free()
    flat = obj.data
    _pack(flat, gap)

    uv = np.empty(len(flat.loops) * 2, np.float32)
    flat.uv_layers[UV].data.foreach_get("uv", uv)
    ids = np.empty(len(flat.loops), np.int32)
    flat.attributes["corner"].data.foreach_get("value", ids)
    layers = {n: m.uv_layers.new(name=UV).data for n, m in pieces.mesh.items()}
    for cid, co in zip(ids, uv.reshape(-1, 2)):
        name, loop = owner[cid]
        layers[name][loop].uv = co
    return obj


def _flatten(source: bmesh.types.BMesh, owner: list[tuple[str, int]], veto: set[int],
             bends: set[int]) -> bpy.types.Object:
    """Seam, split and unwrap a copy of the joined pieces (no packing yet)."""
    bm = source.copy()
    corner = bm.loops.layers.int["corner"]
    bm.verts.index_update()
    bm.faces.index_update()
    bm.normal_update()
    _mark_seams(bm, corner, veto, bends)
    _cut_bay_walls(bm, corner, owner)
    bmesh.ops.split_edges(bm, edges=[e for e in bm.edges if e.seam])
    for e in bm.edges:
        e.seam = False
    bm.verts.index_update()
    bm.faces.index_update()
    for comp in _components(bm):
        _cut_tube(comp)
    bm.loops.layers.uv.new(UV)
    flat = bpy.data.meshes.new("ALR50_BakeLayout")
    bm.to_mesh(flat)
    bm.free()
    obj = bpy.data.objects.new("ALR50_BakeLayout", flat)
    bpy.context.scene.collection.objects.link(obj)
    bpy.context.view_layer.update()
    for o in bpy.context.view_layer.objects:
        o.select_set(o is obj)
    bpy.context.view_layer.objects.active = obj
    bpy.context.scene.tool_settings.use_uv_select_sync = True
    bpy.ops.object.mode_set(mode="EDIT")
    bpy.ops.mesh.select_all(action="SELECT")
    bpy.ops.uv.unwrap(method="ANGLE_BASED", fill_holes=False, correct_aspect=False, margin=0.001)
    bpy.ops.object.mode_set(mode="OBJECT")
    return obj


def _folded(mesh: bpy.types.Mesh) -> set[int]:
    """First-corner ids of all faces in islands that overlap themselves."""
    mesh.calc_loop_triangles()
    by_face: dict[int, list[tuple[int, ...]]] = defaultdict(list)
    for t in mesh.loop_triangles:
        by_face[t.polygon_index].append(tuple(t.loops))
    uv = np.empty(len(mesh.loops) * 2, np.float32)
    mesh.uv_layers[UV].data.foreach_get("uv", uv)
    uv = uv.reshape(-1, 2)
    ids = mesh.attributes["corner"].data
    bm = bmesh.new()
    bm.from_mesh(mesh)
    bm.faces.index_update()
    out: set[int] = set()
    for comp in _components(bm):
        if len(comp) < 2:
            continue
        tris = np.array([uv[list(t)] for f in comp for t in by_face[f.index]], np.float64)
        area3 = sum(f.calc_area() for f in comp)
        e1, e2 = tris[:, 1] - tris[:, 0], tris[:, 2] - tris[:, 0]
        signed = (e1[:, 0] * e2[:, 1] - e1[:, 1] * e2[:, 0]) / 2
        tris = (tris - tris.reshape(-1, 2).min(0)) * math.sqrt(area3 / max(np.abs(signed).sum(), 1e-12)) * 220.0
        size = np.ceil(tris.reshape(-1, 2).max(0)).astype(int) + 1
        hits = np.zeros((size[1], size[0]), np.uint8)
        for t in tris:
            _stamp(hits, t)
        if (hits > 1).sum() > 2 or (signed < -1e-9).any():
            out |= {ids[mesh.polygons[f.index].loop_indices[0]].value for f in comp}
    bm.free()
    return out


def _stamp(hits: np.ndarray, t: np.ndarray) -> None:
    lo = np.maximum(np.floor(t.min(0)).astype(int), 0)
    hi = np.minimum(np.ceil(t.max(0)).astype(int) + 1, hits.shape[::-1])
    gx, gy = np.meshgrid(np.arange(lo[0], hi[0]) + 0.5, np.arange(lo[1], hi[1]) + 0.5)
    s = math.copysign(1.0, (t[1, 0] - t[0, 0]) * (t[2, 1] - t[0, 1]) - (t[1, 1] - t[0, 1]) * (t[2, 0] - t[0, 0]))
    ok = np.ones(gx.shape, bool)
    for k in range(3):
        a, b = t[k], t[(k + 1) % 3]
        ok &= ((b[0] - a[0]) * (gy - a[1]) - (b[1] - a[1]) * (gx - a[0])) * s > 1e-3
    hits[lo[1]:hi[1], lo[0]:hi[0]] += ok.astype(np.uint8)


def _pack(mesh: bpy.types.Mesh, gap: float) -> None:
    """Uniform texel density times face weight, tight boxes, then raster packing."""
    bm = bmesh.new()
    bm.from_mesh(mesh)
    lay, weight = bm.loops.layers.uv[UV], bm.faces.layers.float["weight"]
    bm.faces.index_update()
    comps, islands, frames = _components(bm), [], []
    for comp in comps:
        area = sum(f.calc_area() for f in comp)
        tris = []
        for f in comp:
            p = [np.array(loop[lay].uv, np.float64) for loop in f.loops]
            tris += [(p[0], p[k], p[k + 1]) for k in range(1, len(p) - 1)]
        t = np.array(tris)
        e1, e2 = t[:, 1] - t[:, 0], t[:, 2] - t[:, 0]
        flat = float(np.abs((e1[:, 0] * e2[:, 1] - e1[:, 1] * e2[:, 0]).sum())) / 2
        k = math.sqrt(area / max(flat, 1e-12)) * sum(f[weight] * f.calc_area() for f in comp) / area
        angle = uv_pack.align(t.reshape(-1, 2))
        t = uv_pack.rotate(t * k, angle)
        frames.append((k, angle))
        islands.append(uv_pack.Island(t, flat * k * k))
    hint = SCALE_HINT.read_text() if SCALE_HINT.exists() else 0.0
    scale, spots = uv_pack.pack(islands, gap, float(hint))
    SCALE_HINT.write_text(f"{scale:.9f}")
    for comp, (k, angle), island, (q, x, y) in zip(comps, frames, islands, spots):
        base = uv_pack.rotate(island.tris * scale, q * math.pi / 2).reshape(-1, 2).min(0)
        for f in comp:
            for loop in f.loops:
                p = uv_pack.rotate(np.array(loop[lay].uv, np.float64)[None] * k, angle) * scale
                p = uv_pack.rotate(p, q * math.pi / 2)[0] - base
                loop[lay].uv = (p[0] + x, p[1] + y)
    bm.to_mesh(mesh)
    bm.free()


# --- Assembly -------------------------------------------------------------------------------------
def assemble(name: str, parts: Iterable[Part], weld: bool, bake: bool = False) -> bpy.types.Mesh:
    """Join placed pieces, weld sector borders, split only CNC edges, triangulate.

    With bake=True the copies that do not own their texels are pushed off the 0-1 tile.
    """
    bm = bmesh.new()
    mats: list[bpy.types.Material] = []
    for mesh, place, canon in parts:
        first = len(bm.verts)
        nf = len(bm.faces)
        bm.from_mesh(mesh)
        bm.verts.ensure_lookup_table()
        bm.faces.ensure_lookup_table()
        for v in bm.verts[first:]:
            v.co = place @ v.co
        mats = mats or list(mesh.materials)
        if bake and not canon:
            lay = bm.loops.layers.uv[UV]
            for f in bm.faces[nf:]:
                for loop in f.loops:
                    loop[lay].uv.x += 4.0
    if weld:
        bmesh.ops.remove_doubles(bm, verts=bm.verts[:], dist=2e-5)
    bm.normal_update()
    bmesh.ops.split_edges(bm, edges=[e for e in bm.edges if len(e.link_faces) == 2 and e.calc_face_angle(0.0) > SHARP])
    bmesh.ops.triangulate(bm, faces=bm.faces[:], quad_method="FIXED", ngon_method="EAR_CLIP")
    for f in bm.faces:
        f.smooth = True
    out = bpy.data.meshes.new(name)
    bm.to_mesh(out)
    bm.free()
    for m in mats:
        out.materials.append(m)
    return out


def shell_parts(p: Pieces, leg_count: int) -> tuple[list[Part], list[Part]]:
    """(hull sectors to weld, loose hardware) for one TankShell variant."""
    legs = K.LEG_SETS[leg_count]
    hull: list[Part] = []
    owned: set[str] = set()

    def put(name: str, az: int, home: int) -> None:
        hull.append((p.mesh[name], _turn(az - home), name not in owned))
        owned.add(name)

    for az in range(0, 360, 30):
        put("caps", az, 0)
        if az in legs:
            put("bay", az, 0)
            continue
        if az in SERVICE_AZ:
            put("plain_b", az, PLAIN_B)
        else:
            put("plain_a", az, PLAIN_A)
        put("band_text" if az == BAND_TEXT else "band", az, BAND_TEXT if az == BAND_TEXT else PLAIN_A)
    loose = [(p.mesh["hardware"], _turn(az), i == 0) for i, az in enumerate(legs)]
    return hull, loose


def fittings(p: Pieces) -> list[Part]:
    """Conduit and latches: identical on every variant, baked on their own."""
    home = collar.LATCH_AZ[0]
    return [(p.mesh["conduit"], Matrix.Identity(4), True)] + [
        (p.mesh["latch"], _turn(az - home), i == 0) for i, az in enumerate(collar.LATCH_AZ)]


def join(name: str, meshes: list[bpy.types.Mesh]) -> bpy.types.Mesh:
    bm = bmesh.new()
    for m in meshes:
        bm.from_mesh(m)
    out = bpy.data.meshes.new(name)
    bm.to_mesh(out)
    bm.free()
    for mat in meshes[0].materials:
        out.materials.append(mat)
    return out


def tank_shell(p: Pieces, leg_count: int) -> bpy.types.Mesh:
    hull, loose = shell_parts(p, leg_count)
    return join(f"TankShell_{leg_count}x", [assemble("h", hull, True), assemble("l", loose + fittings(p), False)])


def bulkhead(p: Pieces, bake: bool = False) -> bpy.types.Mesh:
    return assemble("AftBulkhead", [(p.mesh["wedge"], _turn(30 * k), k == 0) for k in range(12)], True, bake)


def mount(p: Pieces, pattern: str, bake: bool = False) -> bpy.types.Mesh:
    """One MountPlate from its repeating pieces; the owner pattern bakes the first copy of each."""
    parts: list[Part] = []
    owned: set[str] = set()
    for name, place, width in mounts.layout(pattern):
        for k in range(round(360.0 / width)):
            parts.append((p.mesh[name], place @ _turn(k * width), mounts.OWNER.get(name) == pattern and name not in owned))
            owned.add(name)
    return assemble(f"MountPlate_{pattern}", parts, True, bake)


def hub(p: Pieces, name: str) -> bpy.types.Mesh:
    """One complete hub on its own, first arc canonical (bake only)."""
    h = K.HUBS[name]
    return assemble(name, [(p.mesh[name], _turn(k * 360.0 * h.arc / h.segs), k == 0) for k in range(h.segs // h.arc)], True, True)


def single(mesh: bpy.types.Mesh, name: str) -> bpy.types.Mesh:
    return assemble(name, [(mesh, Matrix.Identity(4), True)], False)


# --- Layout audit ---------------------------------------------------------------------------------
def raster(obj: bpy.types.Object) -> tuple[np.ndarray, dict[str, float]]:
    """Material index per texel (255 = gutter) and packing / overlap / mirroring / stretch numbers."""
    mesh = obj.data
    mesh.calc_loop_triangles()
    uv = np.empty(len(mesh.loops) * 2, np.float32)
    mesh.uv_layers[UV].data.foreach_get("uv", uv)
    uv = uv.reshape(-1, 2) * TEX
    ids = np.full((TEX, TEX), 255, np.uint8)
    hits = np.zeros((TEX, TEX), np.uint8)
    mirrored, stretch = 0, defaultdict(float)
    for tri in mesh.loop_triangles:
        t = uv[list(tri.loops)]
        area2 = (t[1, 0] - t[0, 0]) * (t[2, 1] - t[0, 1]) - (t[1, 1] - t[0, 1]) * (t[2, 0] - t[0, 0])
        mirrored += area2 < -0.5
        co = [np.array(mesh.vertices[v].co) for v in tri.vertices]
        if tri.area > 1e-4:
            for a, b in ((0, 1), (1, 2), (2, 0)):
                length = np.linalg.norm(co[a] - co[b])
                r = np.linalg.norm(t[a] - t[b]) / max(length, 1e-9)
                stretch["n"] += tri.area
                stretch["sum"] += tri.area * r
        lo = np.maximum(np.floor(t.min(0)).astype(int), 0)
        hi = np.minimum(np.ceil(t.max(0)).astype(int), TEX - 1)
        gx, gy = np.meshgrid(np.arange(lo[0], hi[0] + 1) + 0.5, np.arange(lo[1], hi[1] + 1) + 0.5)
        ok = np.ones(gx.shape, bool)
        s = 1.0 if area2 > 0 else -1.0
        for k in range(3):
            a, b = t[k], t[(k + 1) % 3]
            ok &= ((b[0] - a[0]) * (gy - a[1]) - (b[1] - a[1]) * (gx - a[0])) * s > 1e-3
        window = np.s_[lo[1]:hi[1] + 1, lo[0]:hi[0] + 1]
        ids[window][ok] = mesh.polygons[tri.polygon_index].material_index
        hits[window] += ok.astype(np.uint8)
    bm = bmesh.new()
    bm.from_mesh(mesh)
    islands = len(_components(bm))
    bm.free()
    return ids, {"pack_pct": round(float((hits > 0).mean() * 100), 2), "overlap_texels": int((hits > 1).sum()),
                 "mirrored_tris": int(mirrored), "islands": islands,
                 "mean_px_per_m": round(stretch["sum"] / max(stretch["n"], 1e-9), 1)}
