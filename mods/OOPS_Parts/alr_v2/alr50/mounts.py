"""ALR-50 engine bay in the ALR-37 style: solid aft bulkhead, single-rim gimbal cups, one hub and thin straight spokes.

Every builder returns a watertight solid that already carries metre-true Detail UVs (u across, v along the machining
direction). `solids()` names the pieces and their smallest repeating arc; `layout()` says where the copies go.
"""

from __future__ import annotations

import math
from typing import Callable, Sequence

import bmesh
import bpy
from mathutils import Matrix, Vector

import detail_maps as D
import kinematics as K
from mesh_utils import BULKHEAD, DARK, FRAME, LINER, TITAN, finish

Z = K.Z_BULKHEAD
Canon = Callable[[bmesh.types.BMFace], bool]


def _grid(bm: bmesh.types.BMesh, rows: list[list[Vector]], u: Sequence[float], v: Sequence[float],
          mats: Sequence[int], regions: Sequence[str], wrap: bool) -> None:
    """Skin rows[i][j]; i runs across the section, j along it. Single-vertex rows are poles, wrap closes j."""
    lay = bm.loops.layers.uv.get(D.UV_NAME) or bm.loops.layers.uv.new(D.UV_NAME)
    verts = [[bm.verts.new(p) for p in row] for row in rows]
    n = max(len(r) for r in rows)
    closed = len(u) == len(rows) + 1
    for i in range(len(rows) if closed else len(rows) - 1):
        a, b = verts[i], verts[(i + 1) % len(rows)]
        for j in range(n if wrap else n - 1):
            k = (j + 1) % n
            quad = [(a[j % len(a)], u[i], v[j]), (a[k % len(a)], u[i], v[j + 1]), (b[k % len(b)], u[i + 1], v[j + 1]),
                    (b[j % len(b)], u[i + 1], v[j])]
            corners = list({id(c[0]): c for c in quad}.values())
            f = bm.faces.new([c[0] for c in corners])
            f.material_index = mats[i]
            for loop, (_, cu, cv) in zip(f.loops, corners):
                loop[lay].uv = D.REGIONS[regions[i]].uv(cu, cv)


def _revolve(bm: bmesh.types.BMesh, prof: list[K.Vec2], segs: int, scale_r: float, mats: Sequence[int],
             regions: Sequence[str], closed: bool = False) -> None:
    rows = [[Vector((0.0, 0.0, Z + h))] if r < 1e-6 else
            [Vector((r * math.cos(2 * math.pi * j / segs), r * math.sin(2 * math.pi * j / segs), Z + h)) for j in range(segs)]
            for r, h in prof]
    v = [2 * math.pi * j / segs * scale_r for j in range(segs + 1)]
    _grid(bm, rows, K.lengths(prof, closed), v, mats, regions, True)


def _solid(bm: bmesh.types.BMesh, name: str) -> bpy.types.Mesh:
    if any(not e.is_manifold for e in bm.edges):
        raise RuntimeError(f"{name} is not watertight")
    return finish(bm, name)


def build_bulkhead() -> bpy.types.Mesh:
    """50 mm solid deck; nothing on it but faint tile joints."""
    d = K.DECK_H
    prof = [(0.0, d), (0.72, d), (1.44, d), (K.DECK_R, d), (K.DECK_R, d + K.DECK_T), (0.0, d + K.DECK_T)]
    bm = bmesh.new()
    _revolve(bm, prof, 36, K.DECK_R, [BULKHEAD] * 3 + [DARK] * 2, ["neutral"] * 5)
    lay = bm.loops.layers.uv[D.UV_NAME]
    for f in bm.faces:
        if f.material_index == BULKHEAD:
            for loop in f.loops:
                loop[lay].uv = D.REGIONS["bulkhead"].uv(loop.vert.co.x, loop.vert.co.y)
    return _solid(bm, "AftBulkhead")


def build_cup(name: str) -> bpy.types.Mesh:
    cup = K.CUPS[name]
    inner = len(K.BOWL) + 1
    bm = bmesh.new()
    _revolve(bm, K.cup_profile(cup), cup.segs, cup.r, [LINER] * inner + [TITAN] * 4 + [FRAME] * 3, [name] * (inner + 4) + ["neutral"] * 3)
    return _solid(bm, name)


def build_hub(name: str) -> bpy.types.Mesh:
    hub = K.HUBS[name]
    n = len(hub.prof)
    dome = 0 if hub.ring else 3
    mats = [BULKHEAD] * dome + [TITAN] * (n - dome - (1 if hub.ring else 2)) + [FRAME]
    bm = bmesh.new()
    _revolve(bm, list(hub.prof), hub.segs, hub.prof[hub.land][0], mats, [name] * (len(mats) - 1) + ["neutral"], hub.ring)
    return _solid(bm, name)


def build_web(pattern: str) -> bpy.types.Mesh:
    """One thin straight spoke along +X, a flat strap where it crosses the ledge to the aft flange."""
    name = K.WEBS[pattern]
    st = K.web_stations(pattern)
    secs = [K.web_section(K.WEB_HALF[name], top) for _, top in st]
    u = K.lengths(secs[0], True)
    shift = D.WEB_MID - (u[3] + u[4]) / 2  # the cap centreline sits on the same atlas column for every width
    bm = bmesh.new()
    rows = [[Vector((r, secs[j][i][0], Z + secs[j][i][1])) for j, (r, _) in enumerate(st)] for i in range(len(secs[0]))]
    region = "beam1" if name == "web1" else "beam"
    _grid(bm, rows, [x + shift for x in u], [r - st[0][0] for r, _ in st], [FRAME, *[TITAN] * 5, FRAME, FRAME],
          ["neutral", *[region] * 5, "neutral", "neutral"], False)
    bmesh.ops.contextual_create(bm, geom=[e for e in bm.edges if e.is_boundary and e.verts[0].co.x < st[0][0] + 1e-6])
    bmesh.ops.contextual_create(bm, geom=[e for e in bm.edges if e.is_boundary])
    for f in bm.faces:
        if len(f.verts) > 4:
            f.material_index = FRAME
    return _solid(bm, name)


# --- Repeating pieces and their placement -----------------------------------------------------------
def solids() -> dict[str, tuple[bpy.types.Mesh, float]]:
    """name -> (full solid, angular width of the repeating piece in degrees; 360 = not repeated around itself)."""
    out: dict[str, tuple[bpy.types.Mesh, float]] = {n: (build_cup(n), 360.0 * c.arc / c.segs) for n, c in K.CUPS.items()}
    out |= {n: (build_hub(n), 360.0 * h.arc / h.segs) for n, h in K.HUBS.items()}
    out |= {K.WEBS[p]: (build_web(p), 360.0) for p in ("1x", "4x", "7x")}
    return out


def layout(pattern: str) -> list[tuple[str, Matrix, float]]:
    """(piece, placement, repeat width) for one MountPlate."""
    m, hub = K.ENGINE_MOUNTS[pattern], K.HUBS[K.HUB[pattern]]
    out: list[tuple[str, Matrix, float]] = [(K.WEBS[pattern], Matrix.Rotation(math.radians(a), 4, "Z"), 360.0) for a in m.webs]
    if m.cup:
        c = K.CUPS[m.cup]
        out += [(m.cup, Matrix.Translation((x, y, 0.0)), 360.0 * c.arc / c.segs) for x, y in m.nodes]
    out.append((K.HUB[pattern], Matrix.Identity(4), 360.0 * hub.arc / hub.segs))
    return out


# each piece is baked in the mount where its surroundings are most representative; hubs are baked on the bare deck, because
# a spoke beside the one textured arc would repeat its shadow all round the ring
OWNER = {"cup4": "4x", "cup5": "5x", "cup7": "7x", "cup9": "9x", "web1": "1x", "web4": "4x", "web": "7x"}
