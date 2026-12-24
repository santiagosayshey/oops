"""Small bmesh toolkit shared by the ALR-50 CAD modules (Blender 4.2.9 LTS)."""

from __future__ import annotations

import math
from typing import Callable, Sequence

import bmesh
import bpy
from mathutils import Matrix, Vector

import kinematics as K

WHITE, CHARCOAL, GUNMETAL, DARK, STEEL, CHROME, PIN, SOLE, BULKHEAD, TITAN, FRAME, LINER = range(12)
MATERIAL_NAMES = ("ALR50_CeramicWhite", "ALR50_CharcoalTPS", "ALR50_SlateGunmetal",
                  "ALR50_DarkRecess", "ALR50_SatinSteel", "ALR50_PolishedChrome",
                  "ALR50_DryFilmPin", "ALR50_ThermalSole", "ALR50_ThermalBulkhead",
                  "ALR50_BrushedTitanium", "ALR50_SkirtFrame", "ALR50_CupLiner")
EDGE_SPLIT_DEG = 34.0

MatFn = Callable[[int, int], int]


def loft(bm: bmesh.types.BMesh, loops: Sequence[Sequence[Sequence[float]]], mat: int | MatFn,
         cap0: int | None = None, cap1: int | None = None) -> None:
    """Skin closed loops of equal length; cap materials close the ends."""
    rings = [[bm.verts.new(p) for p in loop] for loop in loops]
    n = len(rings[0])
    for i, (a, b) in enumerate(zip(rings, rings[1:])):
        for j in range(n):
            k = (j + 1) % n
            f = bm.faces.new((a[j], a[k], b[k], b[j]))
            f.material_index = mat if isinstance(mat, int) else mat(i, j)
    for ring, m in ((rings[0], cap0), (rings[-1], cap1)):
        if m is not None:
            bm.faces.new(ring).material_index = m


def lathe(bm: bmesh.types.BMesh, profile: Sequence[K.Vec2], segs: int, matrix: Matrix,
          mat: int | Callable[[int], int]) -> None:
    """Revolve an (r, axial) profile about local +Z; r = 0 end points become poles."""
    rings = []
    for r, h in profile:
        if r < 1e-6:
            rings.append([bm.verts.new(matrix @ Vector((0, 0, h)))])
        else:
            rings.append([bm.verts.new(matrix @ Vector((r * math.cos(2 * math.pi * i / segs),
                                                        r * math.sin(2 * math.pi * i / segs), h)))
                          for i in range(segs)])
    for i, (a, b) in enumerate(zip(rings, rings[1:])):
        m = mat if isinstance(mat, int) else mat(i)
        for j in range(segs):
            k = (j + 1) % segs
            quad = [a[j % len(a)], a[k % len(a)], b[k % len(b)], b[j % len(b)]]
            f = bm.faces.new(list(dict.fromkeys(quad)))
            f.material_index = m


def plate(bm: bmesh.types.BMesh, poly: list[K.Vec2], t0: float, t1: float, chamfer: float,
          place: Callable[[float, float, float], Sequence[float]], mat: int) -> None:
    """Extrude polygon (a, b) over thickness t0..t1 with chamfered rims; place(a, b, t) -> xyz."""
    if chamfer <= 0.0:
        loft(bm, [[place(a, b, t) for a, b in poly] for t in (t0, t1)], mat, mat, mat)
        return
    inner = K.offset_polygon(poly, chamfer)
    loops = [(inner, t0), (poly, t0 + chamfer), (poly, t1 - chamfer), (inner, t1)]
    loft(bm, [[place(a, b, t) for a, b in p] for p, t in loops], mat, mat, mat)


def box(bm: bmesh.types.BMesh, lo: Sequence[float], hi: Sequence[float], chamfer: float, mat: int,
        matrix: Matrix | None = None) -> None:
    """Axis-aligned box, chamfered on its +X/-X rims."""
    m = matrix or Matrix.Identity(4)
    poly = [(lo[1], lo[2]), (hi[1], lo[2]), (hi[1], hi[2]), (lo[1], hi[2])]
    plate(bm, poly, lo[0], hi[0], chamfer, lambda a, b, t: m @ Vector((t, a, b)), mat)


def along_y(x: float, z: float) -> Matrix:
    """Lathe matrix whose axis is +Y through (x, z)."""
    return Matrix.Translation((x, 0, z)) @ Matrix.Rotation(-math.pi / 2, 4, "X")


def rod_y(bm: bmesh.types.BMesh, x: float, z: float, r: float, y0: float, y1: float, chamfer: float,
          segs: int, mat: int) -> None:
    rim = [(r, y0), (r, y1)] if chamfer <= 0.0 else [
        (r - chamfer, y0), (r, y0 + chamfer), (r, y1 - chamfer), (r - chamfer, y1)]
    lathe(bm, [(0, y0), *rim, (0, y1)], segs, along_y(x, z), mat)


def _face_outward(bm: bmesh.types.BMesh) -> None:
    """recalc_face_normals guesses wrong on some interlocked solids; a closed shell must enclose positive volume."""
    bm.faces.index_update()
    seen: set[int] = set()
    for start in bm.faces:
        if start.index in seen:
            continue
        stack, shell = [start], []
        seen.add(start.index)
        while stack:
            f = stack.pop()
            shell.append(f)
            for g in (g for e in f.edges for g in e.link_faces if g.index not in seen):
                seen.add(g.index)
                stack.append(g)
        if any(e.is_boundary for f in shell for e in f.edges):
            continue
        origin = shell[0].verts[0].co.copy()
        if sum(f.normal.dot(f.verts[0].co - origin) * f.calc_area() for f in shell) < 0.0:
            bmesh.ops.reverse_faces(bm, faces=shell)


def finish(bm: bmesh.types.BMesh, name: str) -> bpy.types.Mesh:
    """Recalculate normals, smooth-shade and return a mesh with the shared material slots."""
    bm.normal_update()
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    _face_outward(bm)
    bm.normal_update()
    for f in bm.faces:
        f.smooth = True
    mesh = bpy.data.meshes.new(name)
    bm.to_mesh(mesh)
    bm.free()
    for mat in MATERIAL_NAMES:
        mesh.materials.append(bpy.data.materials[mat])
    return mesh


def add_object(name: str, mesh: bpy.types.Mesh | None, parent: bpy.types.Object | None) -> bpy.types.Object:
    """Link an object (or an Empty) under parent; meshes get the hard-surface EDGE_SPLIT."""
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.scene.collection.objects.link(obj)
    obj.parent = parent
    if mesh is not None:
        mod = obj.modifiers.new("EdgeSplit", "EDGE_SPLIT")
        mod.split_angle = math.radians(EDGE_SPLIT_DEG)
    return obj


def tri_count(mesh: bpy.types.Mesh) -> int:
    return sum(len(p.vertices) - 2 for p in mesh.polygons)
