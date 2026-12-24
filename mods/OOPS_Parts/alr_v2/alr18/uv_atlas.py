"""Phase 3 UV atlas: isometric unfolding of the canonical parts packed into one 0-1 square.

Each mesh is triangulated and unrolled triangle by triangle across its flattest edges, so
charts keep true lengths (no stretch, even texel density) and shared vertices stay shared.
Moulded sleeves are doubly curved, so they use a plain cylindrical strip instead.
"""

import hashlib
import heapq
import math
from pathlib import Path

import bmesh
import numpy as np

import collar

SIZE = 2048
CELLS = 1024  # packing raster, 2 px per cell
TARGETS = (0.735, 0.72, 0.71, 0.70, 0.68, 0.65)
GROW = 2  # cells kept clear around every placed chart
PROBE = 1  # extra cells a new chart brings itself: gutters are at least 3 cells = 6 px
CACHE = Path("/tmp/alr18_phase3")
FOLD_LIMIT = 84.0  # degrees: never unroll across a sharper edge
MIN_FILL = 0.70  # a chart may not leave more than this share of its bounding box empty
MAX_SPAN = 1.45  # metres, before density scaling
RINGS = ("Frame", "Spacer", "Bracket")
SLEEVES = ("Bellows", "AnkleBoot")
# relative texel density: read-up-close parts high, big simple ring lower
DENSITY = {
    "Frame": 0.80, "Spacer": 0.45, "Bracket": 0.80, "Trunnion": 0.85, "Arm": 1.20,
    "Socket": 0.90, "Pins": 0.80, "AnklePin": 0.80, "Rod": 0.80, "Hose": 1.10,
}


def canonical(leg):
    """{name: object} for the ring, the spacer and one complete leg (bracket included)."""
    return {"Frame": collar.build_frame(), "Spacer": collar.build_spacer(), **leg.objs}


def _triangulate(obj):
    bm = bmesh.new()
    bm.from_mesh(obj.data)
    bmesh.ops.triangulate(bm, faces=bm.faces, quad_method="BEAUTY", ngon_method="BEAUTY")
    bm.to_mesh(obj.data)
    bm.free()


def _overlaps(tri, placed, eps=2e-5):
    """True if tri overlaps any placed triangle (separating axis, touching allowed)."""
    if not len(placed):
        return False
    lo, hi = tri.min(0), tri.max(0)
    near = ((placed.max(1) > lo + eps) & (placed.min(1) < hi - eps)).all(1)
    others = placed[near]
    if not len(others):
        return False
    apart = np.zeros(len(others), bool)
    edge = np.roll(tri, -1, 0) - tri
    normal = np.stack([-edge[:, 1], edge[:, 0]], 1)
    normal /= np.maximum(np.linalg.norm(normal, axis=1, keepdims=True), 1e-12)
    a, b = tri @ normal.T, others @ normal.T
    apart |= ((a.min(0) > b.max(1) - eps) | (a.max(0) < b.min(1) + eps)).any(1)
    edges = np.roll(others, -1, 1) - others
    normals = np.stack([-edges[..., 1], edges[..., 0]], 2)
    normals /= np.maximum(np.linalg.norm(normals, axis=2, keepdims=True), 1e-12)
    a = np.einsum("vk,nek->nev", tri, normals)
    b = np.einsum("nvk,nek->nev", others, normals)
    apart |= ((a.min(2) > b.max(2) - eps) | (a.max(2) < b.min(2) + eps)).any(1)
    return bool((~apart).any())


def _third(pa, pb, la, lb, side):
    """Point at distance la from pa and lb from pb, on the requested side of a->b."""
    d = pb - pa
    base = math.hypot(*d)
    t = (la * la - lb * lb + base * base) / (2 * base)
    h = math.sqrt(max(0.0, la * la - t * t))
    u = d / base
    return pa + u * t + np.array((-u[1], u[0])) * h * side


class _Box:
    """Tightest bounding box of a growing chart over a fan of orientations."""

    TURNS = np.radians(np.arange(0.0, 90.0, 7.5))

    def __init__(self):
        self.axes = np.stack([np.cos(self.TURNS), np.sin(self.TURNS)])  # 2 x n
        self.side = np.stack([-np.sin(self.TURNS), np.cos(self.TURNS)])
        n = len(self.TURNS)
        self.lo, self.hi = np.full((2, n), np.inf), np.full((2, n), -np.inf)
        self.area = self.tried = 0.0

    def grown(self, tri, area):
        p = np.stack([tri @ self.axes, tri @ self.side])  # 2 x 3 x n
        lo, hi = np.minimum(self.lo, p.min(1)), np.maximum(self.hi, p.max(1))
        span = hi - lo
        best = int(np.argmin(span[0] * span[1]))
        fill = (self.area + area) / max(1e-12, float(span[0, best] * span[1, best]))
        return lo, hi, fill, float(span[:, best].max())

    def add(self, tri, area):
        self.lo, self.hi, *_ = self.grown(tri, area)
        self.area += area


def _unfold(mesh, done=()):
    """Greedy charts [{face: 3x2 uv in loop order}] over every face not in done."""
    bm = bmesh.new()
    bm.from_mesh(mesh)
    bm.faces.ensure_lookup_table()
    bm.edges.ensure_lookup_table()
    free = {f.index for f in bm.faces} - set(done)
    order = sorted(free, key=lambda i: -bm.faces[i].calc_area())
    charts = []

    def push(heap, face, uv):
        for loop in face.loops:
            e = loop.edge
            if len(e.link_faces) != 2:
                continue
            other = next(f for f in e.link_faces if f is not face)
            if other.index not in free:
                continue
            bend = math.degrees(face.normal.angle(other.normal, 0.0))
            if bend <= FOLD_LIMIT:
                heapq.heappush(heap, (round(bend / 5.0), -e.calc_length(), other.index, face.index,
                                      e.index))

    for seed in order:
        if seed not in free:
            continue
        face = bm.faces[seed]
        pts = [v.co for v in face.verts]
        longest = max(range(3), key=lambda i: (pts[(i + 1) % 3] - pts[i]).length)
        a, b, c = (pts[(longest + i) % 3] for i in range(3))
        pa, pb = np.zeros(2), np.array(((b - a).length, 0.0))
        pc = _third(pa, pb, (c - a).length, (c - b).length, 1.0)
        tri = np.zeros((3, 2))
        for i, p in enumerate((pa, pb, pc)):
            tri[(longest + i) % 3] = p
        uvs, placed, heap, box = {seed: tri}, [tri], [], _Box()
        box.add(tri, face.calc_area())
        held = []  # triangles that did not fit yet; retried whenever the chart grows
        free.discard(seed)
        push(heap, face, tri)
        while heap:
            _, _, idx, parent, edge = heapq.heappop(heap)
            if idx not in free:
                continue
            f, g, e = bm.faces[idx], bm.faces[parent], bm.edges[edge]
            at = {v: uvs[parent][i] for i, v in enumerate(g.verts)}
            va, vb = e.verts
            tip = next(v for v in f.verts if v not in e.verts)
            opposite = next(v for v in g.verts if v not in e.verts)
            d, w = at[vb] - at[va], at[opposite] - at[va]
            side = -1.0 if d[0] * w[1] - d[1] * w[0] > 0.0 else 1.0
            pt = _third(at[va], at[vb], (tip.co - va.co).length, (tip.co - vb.co).length, side)
            where = {va: at[va], vb: at[vb], tip: pt}
            tri = np.array([where[v] for v in f.verts])
            _, _, fill, span = box.grown(tri, f.calc_area())
            # single triangles of a quad strip dip the fill, so judge them with their partner
            if span > MAX_SPAN or fill < MIN_FILL * (0.75 if len(placed) < 12 else 1.0):
                held.append((idx, parent, edge))
                if not heap and len(held) < 400 and box.area > box.tried:
                    box.tried = box.area
                    for i, p, e_ in held:
                        heapq.heappush(heap, (99, 0.0, i, p, e_))
                    held = []
                continue
            if _overlaps(tri, np.array(placed)):
                continue
            box.add(tri, f.calc_area())
            uvs[idx] = tri
            placed.append(tri)
            free.discard(idx)
            push(heap, f, tri)
        charts.append(_align(uvs))
    bm.free()
    return charts


def _align(uvs):
    """Turn a chart to its tightest box, so long edges (and brushed grain) follow U or V."""
    tris = np.array(list(uvs.values()))
    d = (np.roll(tris, -1, 1) - tris).reshape(-1, 2)
    t = np.unique(np.round(np.arctan2(d[:, 1], d[:, 0]) % (math.pi / 2), 4))
    pts = tris.reshape(-1, 2)
    c, s = np.cos(t), np.sin(t)
    x, y = pts @ np.stack([c, s]), pts @ np.stack([-s, c])
    best = int(np.argmin(np.ptp(x, 0) * np.ptp(y, 0)))
    rot = np.array(((c[best], -s[best]), (s[best], c[best])))
    return {f: uv @ rot for f, uv in uvs.items()}


def _flat_rings(mesh):
    """Axial ring faces of the collar parts as straight polar strips, one per 90 degrees."""
    co = np.array([v.co for v in mesh.vertices])
    rad, ang = np.hypot(co[:, 0], co[:, 1]), np.arctan2(co[:, 1], co[:, 0])
    groups = {}
    for p in mesh.polygons:
        vs = list(p.vertices)
        if abs(p.normal.z) < 0.99 or np.ptp(rad[vs]) < 1e-3 or np.ptp(co[vs, 2]) > 1e-4:
            continue
        th = ang[vs]
        th = np.where(th.max() - th > math.pi, th + 2 * math.pi, th)
        quarter = int((th.mean() % (2 * math.pi)) // (math.pi / 2))
        lo, hi = round(float(rad[vs].min()), 4), round(float(rad[vs].max()), 4)
        key = (round(float(co[vs[0], 2]), 4), round(lo, 2), quarter, p.normal.z > 0)
        flip = -1.0 if p.normal.z > 0 else 1.0
        groups.setdefault(key, {})[p.index] = np.stack(
            [flip * th * (lo + hi) / 2, rad[vs]], 1
        )
    return list(groups.values())


def _sleeve(mesh):
    """Cylindrical strip: U around the mean circumference, V along the pleat slant."""
    co = np.array([v.co for v in mesh.vertices])
    rad = np.hypot(co[:, 0], co[:, 1])
    rows = sorted({round(z, 4) for z in co[:, 2]})
    ring = [rad[np.abs(co[:, 2] - z) < 1e-3].mean() for z in rows]
    slant = [0.0]
    for i in range(1, len(rows)):
        slant.append(slant[-1] + math.hypot(rows[i] - rows[i - 1], ring[i] - ring[i - 1]))
    run = 2 * math.pi * float(np.mean(ring))
    uvs = {}
    for p in mesh.polygons:
        ang = [math.atan2(co[v][1], co[v][0]) / (2 * math.pi) for v in p.vertices]
        ang = [a + 1.0 if max(ang) - a > 0.5 else a for a in ang]
        along = [slant[min(range(len(rows)), key=lambda i: abs(rows[i] - co[v][2]))]
                 for v in p.vertices]
        uvs[p.index] = np.array([(a * run, h) for a, h in zip(ang, along)])
    return [uvs]


def _pieces(mesh, chart):
    """Snap each vertex to one UV per chart and split off parts that are not connected."""
    known, faces = {}, {}
    for f, tri in chart.items():
        ids = []
        for i, v in enumerate(mesh.polygons[f].vertices):
            copies = known.setdefault(v, [])
            hit = next((c for c in copies if math.dist(c, tri[i]) < 2e-4), None)
            if hit is None:
                hit = tuple(tri[i])
                copies.append(hit)
            ids.append((v, hit))
        faces[f] = ids
    owner = {}

    def root(a):
        while owner.setdefault(a, a) != a:
            a = owner[a]
        return a

    for ids in faces.values():
        for b in ids[1:]:
            owner[root(b)] = root(ids[0])
    parts = {}
    for f, ids in faces.items():
        parts.setdefault(root(ids[0]), {})[f] = np.array([uv for _, uv in ids])
    return list(parts.values())


def _signature(objs):
    h = hashlib.sha256(repr((SIZE, CELLS, GROW, FOLD_LIMIT, sorted(DENSITY.items()), MIN_FILL, MAX_SPAN)).encode())
    h.update(Path(__file__).read_bytes())
    for name, o in objs.items():
        h.update(name.encode())
        h.update(np.array([v.co for v in o.data.vertices], np.float32).round(5).tobytes())
        h.update(np.array([p.vertices[:] for p in o.data.polygons], np.int32).tobytes())
    return h.hexdigest()


def build(objs):
    """Write the packed UVMap layer on every canonical object; returns coverage (0-1)."""
    for o in objs.values():
        _triangulate(o)
    key, cache = _signature(objs), CACHE / "atlas.npz"
    if cache.is_file():
        z = np.load(cache, allow_pickle=False)
        if str(z["key"]) == key:
            for name, o in objs.items():
                _write(o.data, z[name])
            return float(z["coverage"])
    groups, where = [], []
    for name, o in objs.items():
        if name in SLEEVES:
            charts = _sleeve(o.data)
        else:
            charts = _flat_rings(o.data) if name in RINGS else []
            charts += _unfold(o.data, {f for c in charts for f in c})
        for chart in (piece for c in charts for piece in _pieces(o.data, c)):
            where.append([(name, f) for f in chart])
            groups.append(np.array(list(chart.values())) * DENSITY.get(name, 1.0))
    count = len(groups)
    uv = np.concatenate(_pack(groups))
    where = [w for g in where for w in g]
    out = {name: np.zeros((len(o.data.polygons), 3, 2), np.float32) for name, o in objs.items()}
    for (name, f), tri in zip(where, uv):
        out[name][f] = tri
    tri = uv
    a, b = tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0]
    signed = (a[:, 0] * b[:, 1] - a[:, 1] * b[:, 0]) / 2
    coverage = float(np.abs(signed).sum())
    flipped = int((signed < -1e-9).sum())
    for name, o in objs.items():
        _write(o.data, out[name])
    CACHE.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(cache, key=key, coverage=coverage, charts=count, flipped=flipped, **out)
    return coverage


def _write(mesh, uv):
    layer = mesh.uv_layers.get("UVMap") or mesh.uv_layers.new(name="UVMap")
    layer.data.foreach_set("uv", uv.astype(np.float32).ravel())
    mesh.uv_layers.active = layer
    layer.active_render = True


def _raster(tris, cells, grow):
    """Conservative occupancy mask of a chart with an empty border of grow cells."""
    span = np.ceil(tris.reshape(-1, 2).max(0) * cells).astype(int) + 1
    w, h = int(span[0]) + 2 * grow, int(span[1]) + 2 * grow
    mask = np.zeros((h, w), bool)
    for t in tris * cells + grow:
        lo = np.floor(t.min(0)).astype(int)
        hi = np.ceil(t.max(0)).astype(int) + 1
        gx, gy = np.meshgrid(np.arange(lo[0], hi[0]) + 0.5, np.arange(lo[1], hi[1]) + 0.5)
        ok = np.ones(gx.shape, bool)
        area = (t[1][0] - t[0][0]) * (t[2][1] - t[0][1]) - (t[1][1] - t[0][1]) * (t[2][0] - t[0][0])
        for a, b in ((0, 1), (1, 2), (2, 0)):
            d = t[b] - t[a]
            cross = (d[0] * (gy - t[a][1]) - d[1] * (gx - t[a][0])) * (1.0 if area >= 0 else -1.0)
            ok &= cross >= -0.71 * math.hypot(*d)  # half a cell diagonal: touch counts
        sub = mask[lo[1]:hi[1], lo[0]:hi[0]]
        sub |= ok[: sub.shape[0], : sub.shape[1]]
    return mask


def _dilate(mask, cells):
    out = mask.copy()
    for _ in range(cells):
        m = out.copy()
        out[1:] |= m[:-1]
        out[:-1] |= m[1:]
        out[:, 1:] |= m[:, :-1]
        out[:, :-1] |= m[:, 1:]
    return out


def _first_fit(busy, table, mask, exact):
    """Lowest, then leftmost, free corner for mask, or None."""
    n = busy.shape[0]
    h, w = mask.shape
    if h > n or w > n:
        return None
    if exact:  # large concave chart: true shape against true shape
        kernel = np.zeros((n, n), np.float32)
        kernel[:h, :w] = mask
        spec = np.fft.rfft2(busy.astype(np.float32)) * np.conj(np.fft.rfft2(kernel))
        free = np.fft.irfft2(spec, s=(n, n))[: n - h + 1, : n - w + 1] < 0.5
    else:  # bounding box against true occupancy
        free = (table[h:, w:] + table[:-h, :-w]) == (table[:-h, w:] + table[h:, :-w])
    rows = free.any(1)
    y = int(rows.argmax())
    if not rows[y]:
        return None
    return y, int(free[y].argmax())


def _place(charts, scale):
    """Bottom-left placement of every chart at one scale; None if any does not fit."""
    n = CELLS
    busy = np.zeros((n, n), bool)
    table = np.zeros((n + 1, n + 1), np.int32)
    spots = []
    for tris in charts:
        best = None
        for turn in (0, 1):
            t = tris * scale
            if turn:
                t = np.stack([-t[..., 1], t[..., 0]], -1)
            low = t.reshape(-1, 2).min(0)
            solid = _raster(t - low, n, GROW)
            mask = _dilate(solid, PROBE)[GROW - PROBE:PROBE - GROW, GROW - PROBE:PROBE - GROW]
            spot = _first_fit(busy, table, mask, mask.size > 6000 and mask.mean() < 0.86)
            if spot and (best is None or spot[0] + mask.shape[0] < best[0]):
                best = (spot[0] + mask.shape[0], turn, low, spot[1], spot[0], solid)
        if best is None:
            return None
        _, turn, low, x, y, solid = best
        full = _dilate(solid, GROW)
        lead = GROW - PROBE
        y0, x0 = max(0, y - lead), max(0, x - lead)
        cut = full[y0 - y + lead:, x0 - x + lead:][: n - y0, : n - x0]
        busy[y0:y0 + cut.shape[0], x0:x0 + cut.shape[1]] |= cut
        np.cumsum(busy[y0:], 0, dtype=np.int32, out=table[y0 + 1:, 1:])
        y = y0
        np.cumsum(table[y + 1:, 1:], 1, out=table[y + 1:, 1:])
        table[y + 1:] += table[y]
        spots.append((turn, low, (x + PROBE) / n, (best[4] + PROBE) / n))
    return spots


def _pack(charts):
    """Densest of a few coverage targets at which all charts nest into the unit square."""
    size = [np.ptp(c.reshape(-1, 2), 0) for c in charts]
    order = sorted(range(len(charts)), key=lambda i: (-size[i].max(), -size[i].min()))
    ranked = [charts[i] for i in order]
    d1, d2 = (np.concatenate([c[:, i] - c[:, 0] for c in charts]) for i in (1, 2))
    area = float(np.abs(d1[:, 0] * d2[:, 1] - d1[:, 1] * d2[:, 0]).sum() / 2)
    for target in TARGETS:
        scale = math.sqrt(target / area)
        spots = _place(ranked, scale)
        if spots is not None:
            break
    else:
        raise RuntimeError("charts do not fit at any coverage target")
    out = [None] * len(charts)
    for i, (turn, low, x, y) in zip(order, spots):
        t = charts[i] * scale
        if turn:
            t = np.stack([-t[..., 1], t[..., 0]], -1)
        out[i] = t - low + np.array((x, y))
    return out


def layout_png(objs, path, size=1024):
    """Flat-colour chart map for a quick look at the packing."""
    img = np.full((size, size, 3), 24, np.uint8)
    palette = np.random.default_rng(4).integers(70, 245, (len(objs), 3))
    for colour, o in zip(palette, objs.values()):
        uv = np.empty(len(o.data.loops) * 2, np.float32)
        o.data.uv_layers["UVMap"].data.foreach_get("uv", uv)
        for t in uv.reshape(-1, 3, 2) * size:
            lo = np.floor(t.min(0)).astype(int).clip(0, size - 1)
            hi = np.ceil(t.max(0)).astype(int).clip(0, size)
            if (hi <= lo).any():
                continue
            gx, gy = np.meshgrid(np.arange(lo[0], hi[0]) + 0.5, np.arange(lo[1], hi[1]) + 0.5)
            e = [(t[(i + 1) % 3][0] - t[i][0]) * (gy - t[i][1])
                 - (t[(i + 1) % 3][1] - t[i][1]) * (gx - t[i][0]) for i in range(3)]
            inside = np.minimum.reduce(e) >= -1e-3
            img[lo[1]:hi[1], lo[0]:hi[0]][inside] = colour
    return img
