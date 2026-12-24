"""One 2048 px UV layout for the canonical ALR-06 leg, shared by all eight leg roots.

Islands come analytically from meshkit (straight strips for turned parts, flat outlines for
plates), get a per-part density weight, and are packed once on a bitmap so small parts nest
around the discs. The result is cached so the bake
and the exporter always use identical coordinates.
"""

from __future__ import annotations

import json
from pathlib import Path

import bmesh
import bpy

import builder as B
import kinematics as K

SIZE = 2048
CELL = 2  # packing grid, px
MARGIN_CELLS = 4  # clear cells between islands (8 px + rounding)
CACHE = Path(__file__).resolve().parent / "textures" / "uv_layout.json"
WEIGHT = (  # first matching prefix wins
    (("MainBolt", "BraceBolt"), 1.75),
    (("MainPinHead", "BracePinHead", "EarPinHead", "Trunnion"), 1.45),
    (("Barrel",), 1.22),
    (("Dish",), 1.08),
    (("GlandNut", "JamNut", "SleeveEye", "RodEye", "Cheek", "BallNeck"), 1.10),
    (("PistonRod", "Rod"), 0.82),
    (("EarBall", "BraceBall", "MainPin"), 0.60),
    (("MainWeb", "BraceWeb"), 0.80),
)


def weight(part, key):
    if key in ("back", "buried") or (part.name in ("PistonRod", "Rod") and key == 0):
        return 0.35  # hull side of the pads, buried rod tips and rib roots
    return next((w for names, w in WEIGHT if part.name.startswith(names)), 1.0)


def _islands():
    """[(part index, [face indices], (faces, corners, 2) flat outlines in weighted metres)]."""
    out = []
    for pi, part in enumerate(B.PARTS):
        assert len(part.uvs) == len(part.faces), part.name
        groups = {}
        for fi, (key, uv) in enumerate(part.uvs):
            assert len(uv) == len(part.faces[fi]), part.name
            groups.setdefault(key, []).append(fi)
        for key, fis in groups.items():
            w = weight(part, key)
            out.append((pi, fis, [[(u * w, v * w) for u, v in part.uvs[fi][1]] for fi in fis]))
    return out


def _area(polys):
    return sum(
        abs(sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(r, r[1:] + r[:1], strict=True))) / 2 for r in polys
    )


def _stamp(polys, scale, pad):
    """Bitmap of an island (cells), grown by ``pad`` cells, plus its (min u, min v)."""
    import numpy as np

    pts = np.array([q for r in polys for q in r]) * scale
    lo = pts.min(0)
    w, h = (np.ceil(pts.max(0) - lo).astype(int) + 1 + 2 * pad)
    m = np.zeros((h, w), bool)
    for r in polys:
        q = np.array(r) * scale - lo + pad
        for k in range(1, len(q) - 1):  # outlines are star-shaped enough for a fan of cells
            a, b, c = q[0], q[k], q[k + 1]
            x0, y0 = np.floor(np.minimum(np.minimum(a, b), c)).astype(int)
            x1, y1 = np.ceil(np.maximum(np.maximum(a, b), c)).astype(int)
            x, y = np.meshgrid(np.arange(x0, x1 + 1), np.arange(y0, y1 + 1))
            e = [(t[0] - o[0]) * (y - o[1]) - (t[1] - o[1]) * (x - o[0]) for o, t in ((a, b), (b, c), (c, a))]
            size = [max(abs(t[0] - o[0]) + abs(t[1] - o[1]), 1e-9) for o, t in ((a, b), (b, c), (c, a))]
            lo_, hi_ = np.minimum.reduce([v + s for v, s in zip(e, size)]), np.maximum.reduce([v - s for v, s in zip(e, size)])
            m[y0 : y1 + 1, x0 : x1 + 1] |= (lo_ >= 0) | (hi_ <= 0)
    for _ in range(pad):
        g = m.copy()
        g[1:] |= m[:-1]
        g[:-1] |= m[1:]
        g[:, 1:] |= m[:, :-1]
        g[:, :-1] |= m[:, 1:]
        m = g
    return m, lo


def pack(coverage):
    """Greedy bottom-left bitmap packing at a target coverage; None if it does not fit."""
    import numpy as np

    isl = _islands()
    cells = SIZE // CELL
    scale = (coverage / sum(_area(p) for _, _, p in isl)) ** 0.5 * cells  # cells per metre
    grow = MARGIN_CELLS
    order = sorted(range(len(isl)), key=lambda i: -_area(isl[i][2]))
    # occupancy carries bare islands, stamps carry the whole margin
    occ = np.zeros((cells, cells), np.float32)
    place = {}
    for i in order:
        best = None
        f_occ = np.fft.rfft2(occ)
        for rot in range(4):
            polys = isl[i][2]
            for _ in range(rot):
                polys = [[(-v, u) for u, v in r] for r in polys]
            m, lo = _stamp(polys, scale, grow)
            h, w = m.shape
            if h > cells or w > cells:
                continue
            hit = np.fft.irfft2(f_occ * np.conj(np.fft.rfft2(m, (cells, cells))), (cells, cells))
            free = hit[: cells - h + 1, : cells - w + 1] < 0.5
            rows = np.flatnonzero(free.any(1))
            if len(rows):
                y = int(rows[0])
                x = int(np.argmax(free[y]))
                if best is None or (y + h, x) < best[0]:
                    best = ((y + h, x), x, y, polys, lo)
        if best is None:
            return None
        _, x, y, polys, lo = best
        bare, _ = _stamp(polys, scale, 0)
        h, w = bare.shape
        occ[y + grow : y + grow + h, x + grow : x + grow + w][bare] = 1.0
        off = (x + grow - lo[0], y + grow - lo[1])
        place[i] = [[((u * scale + off[0]) / cells, (v * scale + off[1]) / cells) for u, v in r] for r in polys]
    out = [[None] * len(p.faces) for p in B.PARTS]
    for i, rows in place.items():
        for fi, row in zip(isl[i][1], rows, strict=True):
            out[isl[i][0]][fi] = [tuple(round(float(c), 7) for c in q) for q in row]
    return out


def save(layout):
    CACHE.parent.mkdir(exist_ok=True)
    CACHE.write_text(json.dumps(layout, separators=(",", ":")))


def load():
    return json.loads(CACHE.read_text())


def group_mesh(group, layout, shader):
    """Triangulated, welded mesh for one moving group with hard edges, roles and atlas UVs."""
    parts = [(p, rows) for p, rows in zip(B.PARTS, layout, strict=True) if p.group == group]
    me = B.mesh_from(group, [(p.roles, p.verts, p.faces, p.soft) for p, _ in parts], shader=shader)
    want, base = [], 0
    for p, rows in parts:
        for f, row in zip(p.faces, rows, strict=True):
            want.append({v + base: uv for v, uv in zip(f, row, strict=True)})
        base += len(p.verts)
    layer = me.uv_layers.new(name="UVMap")
    for poly, table in zip(me.polygons, want, strict=True):
        for li in poly.loop_indices:
            layer.data[li].uv = table[me.loops[li].vertex_index]
    bm = bmesh.new()
    bm.from_mesh(me)
    bmesh.ops.triangulate(bm, faces=bm.faces, quad_method="FIXED", ngon_method="EAR_CLIP")
    bm.to_mesh(me)
    bm.free()
    return me


def raster(meshes):
    """(role id map, island id map, overlap pixels) at SIZE, row 0 = bottom. Role id 0 = empty."""
    import numpy as np

    names = sorted({r for me in meshes for r in me["roles"]})
    role, isle, over = np.zeros((SIZE, SIZE), np.uint8), np.zeros((SIZE, SIZE), np.int32), 0
    next_id = 1
    for me in meshes:
        uv = me.uv_layers["UVMap"].data
        # UV islands = triangles sharing a (vertex, uv) corner
        link, parent = {}, list(range(len(me.polygons)))

        def find(i, parent=parent):
            while parent[i] != i:
                parent[i] = parent[parent[i]]
                i = parent[i]
            return i

        for p in me.polygons:
            for li in p.loop_indices:
                at = (me.loops[li].vertex_index, round(uv[li].uv.x, 6), round(uv[li].uv.y, 6))
                parent[find(p.index)] = find(link.setdefault(at, p.index))
        ids = {}
        for p in me.polygons:
            root = find(p.index)
            if root not in ids:
                ids[root] = next_id
                next_id += 1
            a, b, c = (np.array(uv[li].uv) * SIZE - 0.5 for li in p.loop_indices)
            lo = np.maximum(np.ceil(np.minimum(np.minimum(a, b), c)).astype(int), 0)
            hi = np.minimum(np.floor(np.maximum(np.maximum(a, b), c)).astype(int), SIZE - 1)
            if (hi < lo).any():
                continue
            x, y = np.meshgrid(np.arange(lo[0], hi[0] + 1), np.arange(lo[1], hi[1] + 1))
            e = [(q[0] - p_[0]) * (y - p_[1]) - (q[1] - p_[1]) * (x - p_[0]) for p_, q in ((a, b), (b, c), (c, a))]
            inside = np.minimum(np.minimum(*e[:2]), e[2]) >= 0
            inside |= np.maximum(np.maximum(*e[:2]), e[2]) <= 0
            box = np.s_[lo[1] : hi[1] + 1, lo[0] : hi[0] + 1]
            held = isle[box]
            over += int((inside & (held != 0) & (held != ids[root])).sum())
            held[inside] = ids[root]
            role[box][inside] = names.index(me["roles"][p.material_index]) + 1
    return role, isle, over, names


def report(meshes):
    import numpy as np

    role, isle, over, names = raster(meshes)
    area = sum(
        abs((b.x - a.x) * (c.y - a.y) - (b.y - a.y) * (c.x - a.x)) / 2
        for me in meshes
        for p in me.polygons
        for a, b, c in [[me.uv_layers["UVMap"].data[li].uv for li in p.loop_indices]]
    )
    # smallest gap between islands: grow labels until two different ones meet
    grow, gap = isle.copy(), 0
    while gap < 24:
        clash = False
        nxt = grow.copy()
        for ax, d in ((0, 1), (0, -1), (1, 1), (1, -1)):
            nb = np.roll(grow, d, ax)
            if ((grow != 0) & (nb != 0) & (grow != nb)).any():
                clash = True
            nxt = np.where((nxt == 0) & (nb != 0), nb, nxt)
        if clash:
            break
        grow, gap = nxt, gap + 1
    dens = {}
    for me in meshes:
        me.calc_loop_triangles()
        uv = me.uv_layers["UVMap"].data
        for p in me.polygons:
            a, b, c = (uv[li].uv for li in p.loop_indices)
            r = me["roles"][p.material_index]
            t = dens.setdefault(r, [0.0, 0.0])
            t[0] += abs((b.x - a.x) * (c.y - a.y) - (b.y - a.y) * (c.x - a.x)) / 2 * SIZE**2
            t[1] += p.area * 1e6
    return {
        "coverage_pct": round(100 * area, 2),
        "islands": int(isle.max()),
        "overlap_px": over,
        "min_gap_px": 2 * gap,
        "px_per_mm": {r: round((a / m) ** 0.5, 2) for r, (a, m) in sorted(dens.items())},
    }


def meshes(layout, shader=B.material):
    return {g: group_mesh(g, layout, shader) for g in K.PART_GROUPS}
