"""UV unwrapping and bitmap packing for the ALR-37 atlas (Blender only)."""
import math

import bmesh
import bpy
import numpy as np


def _islands(bm):
    todo, out = set(bm.faces), []
    while todo:
        isle, stack = set(), [next(iter(todo))]
        while stack:
            f = stack.pop()
            if f in isle:
                continue
            isle.add(f)
            stack += [g for e in f.edges if not e.seam for g in e.link_faces if g not in isle]
        todo -= isle
        out.append(isle)
    return out


def _cut_open(isle):
    """Seam a tube / annulus along its shortest path between two boundary loops until it is a disc."""
    for _ in range(12):
        rim, inner = {}, {}
        for f in isle:
            for e in f.edges:
                d = rim if e.seam else inner
                for v in e.verts:
                    d.setdefault(v, set()).add(e)
        loops, left = [], set(rim)
        while left:
            st, seen = [left.pop()], set()
            while st:
                v = st.pop()
                seen.add(v)
                for e in rim[v]:
                    w = e.other_vert(v)
                    if w in left:
                        left.discard(w)
                        st.append(w)
            loops.append(seen)
        if len(loops) < 2:
            return
        src = min(loops, key=len)
        rest = set().union(*(q for q in loops if q is not src))
        front, prev, hit = sorted(src, key=lambda v: v.index), {v: None for v in src}, None
        while front and hit is None:
            nxt = []
            for v in front:
                for e in sorted(inner.get(v, ()), key=lambda e: e.calc_length()):
                    w = e.other_vert(v)
                    if w not in prev:
                        prev[w] = (v, e)
                        if w in rest:
                            hit = w
                            break
                        nxt.append(w)
                if hit:
                    break
            front = nxt
        if hit is None:
            return
        while prev[hit]:
            hit, e = prev[hit]
            e.seam = True


def mark_seams(me, crease=40.0, facet=0.0):
    """Seams at creases; tubes and annuli are cut open. facet > 0 groups faces by direction instead:
    each island stays within that many degrees of its largest face, so it can never fold over itself."""
    bm = bmesh.new()
    bm.from_mesh(me)
    if facet:
        home, lim = {}, math.cos(math.radians(facet))
        for seed in sorted(bm.faces, key=lambda f: -f.calc_area()):
            if seed in home:
                continue
            stack = [seed]
            while stack:
                f = stack.pop()
                if f in home:
                    continue
                home[f] = seed
                stack += [g for e in f.edges for g in e.link_faces if g not in home and g.normal.dot(seed.normal) > lim
                          and e.calc_face_angle(0) < math.radians(crease)]
        for e in bm.edges:
            e.seam = len(e.link_faces) != 2 or home[e.link_faces[0]] is not home[e.link_faces[1]]
        for s in _islands(bm):
            _cut_open(s) if any(abs(f.normal.dot(next(iter(s)).normal)) < 0.5 for f in s) else None
        bm.to_mesh(me)
        bm.free()
        return
    for e in bm.edges:
        e.seam = len(e.link_faces) != 2 or e.calc_face_angle(0) > math.radians(crease)
    for s in _islands(bm):
        _cut_open(s)
    bm.to_mesh(me)
    bm.free()


def straighten(me, width=0.050):
    """Lay every narrow triangle strip (chamfers, groove walls) out as a straight rectangle."""
    bm = bmesh.new()
    bm.from_mesh(me)
    lay, done = bm.loops.layers.uv["atlas"], 0
    for isle in _islands(bm):
        rim = sum(e.calc_length() for f in isle for e in f.edges if e.seam)
        area = sum(f.calc_area() for f in isle)
        links = {f: [e for e in f.edges if not e.seam] for f in isle}
        ends = [f for f in isle if len(links[f]) == 1]
        if len(isle) < 2 or 2 * area / rim > width or len(ends) != 2 or any(len(v) > 2 for v in links.values()):
            continue
        f, e = ends[0], links[ends[0]][0]
        p, q = e.verts
        o = next(v for v in f.verts if v not in e.verts)
        walk = [(f, {o: ("a", 0.0), p: ("a", (o.co - p.co).length), q: ("b", 0.0)})]
        sa, sb = (o.co - p.co).length, 0.0
        while True:
            g = next((h for h in e.link_faces if h is not f), None)
            if g is None or g not in isle:
                break
            v = next(w for w in g.verts if w not in e.verts)
            nxt = [x for x in links[g] if x is not e]
            pos = {p: ("a", sa), q: ("b", sb)}
            if nxt and q in nxt[0].verts or not nxt and (v.co - p.co).length < (v.co - q.co).length:
                sa += (v.co - p.co).length      # v extends rail a
                pos[v], p = ("a", sa), v
            else:
                sb += (v.co - q.co).length
                pos[v], q = ("b", sb), v
            walk.append((g, pos))
            if not nxt:
                break
            f, e = g, nxt[0]
        if len(walk) != len(isle) or min(sa, sb) < 1e-6:
            continue
        run = (sa + sb) / 2
        w = area / run
        for g, pos in walk:
            for lp in g.loops:
                rail, d = pos[lp.vert]
                lp[lay].uv = (d * run / (sa if rail == "a" else sb), 0.0 if rail == "a" else w)
        done += 1
    bm.to_mesh(me)
    bm.free()
    return done


def revolve_uv(me, faces, r_ref):
    """Unroll revolved faces to one rectangle: u = angle * r_ref, v = distance along the profile."""
    uv = me.uv_layers["atlas"].data
    pt = lambda i: (round(me.vertices[i].co.xy.length, 5), round(me.vertices[i].co.z, 5))      # noqa: E731
    prof = {pt(i) for p in faces for i in p.vertices}
    mid = (min(z for _, z in prof) + max(z for _, z in prof)) / 2
    ring = max(r for r, _ in prof) - min(r for r, _ in prof) > 1.5 * (max(z for _, z in prof) - min(z for _, z in prof))
    order = sorted(prof) if ring else sorted(prof, key=lambda q: (q[1], q[0] if q[1] < mid else -q[0]))
    v, at = 0.0, {}
    for i, q in enumerate(order):
        v += math.dist(q, order[i - 1]) if i else 0.0
        at[q] = v
    for p in faces:
        c = math.atan2(p.center.y, p.center.x)
        for li in p.loop_indices:
            co = me.vertices[me.loops[li].vertex_index].co
            a = c + (math.atan2(co.y, co.x) - c + math.pi) % (2 * math.pi) - math.pi
            uv[li].uv = (a * r_ref, at[pt(me.loops[li].vertex_index)])


def unwrap(ob, revolved=None, facet=0.0):
    """Angle-based unwrap at true metric scale; revolved = (face predicate, radius) is unrolled analytically."""
    me = ob.data
    for u in [u.name for u in me.uv_layers]:
        me.uv_layers.remove(me.uv_layers[u])
    me.uv_layers.new(name="atlas")
    mark_seams(me, facet=facet)
    bpy.ops.object.select_all(action="DESELECT")
    ob.select_set(True)
    bpy.context.view_layer.objects.active = ob
    bpy.ops.object.mode_set(mode="EDIT")
    bpy.ops.mesh.select_all(action="SELECT")
    bpy.ops.uv.unwrap(method="ANGLE_BASED", margin=0.0)
    bpy.ops.object.mode_set(mode="OBJECT")
    straighten(me)
    if facet:
        fix_flips(me)
    if revolved:
        revolve_uv(me, [p for p in me.polygons if revolved[0](p)], revolved[1])


def uv_islands(me):
    """Polygon index groups that share UV edges."""
    uv = me.uv_layers["atlas"].data
    key = lambda li: (me.loops[li].vertex_index, round(uv[li].uv.x, 5), round(uv[li].uv.y, 5))      # noqa: E731
    root = list(range(len(me.polygons)))

    def find(i):
        while root[i] != i:
            root[i] = root[root[i]]
            i = root[i]
        return i
    edge = {}
    for p in me.polygons:
        ks = [key(li) for li in p.loop_indices]
        for a, b in zip(ks, ks[1:] + ks[:1]):
            e = (a, b) if a < b else (b, a)
            if e in edge:
                root[find(p.index)] = find(edge[e])
            edge[e] = p.index
    out = {}
    for p in me.polygons:
        out.setdefault(find(p.index), []).append(p.index)
    return list(out.values())


def fix_flips(me):
    """Re-project any island containing a flipped face straight down its mean normal."""
    from mathutils import Vector
    uv, n = me.uv_layers["atlas"].data, 0
    for polys in uv_islands(me):
        sign = [0.0, 0.0]
        for i in polys:
            a, b, c = (uv[li].uv for li in me.polygons[i].loop_indices)
            q = (b - a).cross(c - a)
            sign[q > 0] += abs(q)
        if min(sign) < 1e-9:
            continue
        nrm = sum((me.polygons[i].normal * me.polygons[i].area for i in polys), Vector()).normalized()
        ax = nrm.orthogonal().normalized()
        ay = nrm.cross(ax)
        for i in polys:
            for li in me.polygons[i].loop_indices:
                co = me.vertices[me.loops[li].vertex_index].co
                uv[li].uv = (co.dot(ax), co.dot(ay))
        n += 1
    return n


def fill(mask, tri):
    """Rasterise one triangle (pixel units) into a boolean mask."""
    lo = np.maximum(np.floor(tri.min(0)).astype(int), 0)
    hi = np.minimum(np.ceil(tri.max(0)).astype(int) + 1, mask.shape[::-1])
    if (hi <= lo).any():
        return
    x, y = np.meshgrid(np.arange(lo[0], hi[0]) + 0.5, np.arange(lo[1], hi[1]) + 0.5)
    ar = (tri[1][0] - tri[0][0]) * (tri[2][1] - tri[0][1]) - (tri[1][1] - tri[0][1]) * (tri[2][0] - tri[0][0])
    ok = np.ones(x.shape, bool)
    for k in range(3):
        a, b = tri[k], tri[(k + 1) % 3]
        ok &= ((b[0] - a[0]) * (y - a[1]) - (b[1] - a[1]) * (x - a[0])) * np.sign(ar) >= -0.75 * math.hypot(*(b - a))
    mask[lo[1]:hi[1], lo[0]:hi[0]] |= ok


def pack(meshes, density, size, gap_px, buried=None):
    """Bitmap packer: densest scale at which every island fits. meshes: {name: mesh}. Writes final UVs.
    buried(name, polygon) marks faces nobody sees; islands made only of those shrink to a token patch."""
    isles = []
    for n, me in meshes.items():
        uv = me.uv_layers["atlas"].data
        for polys in uv_islands(me):
            loops = [li for i in polys for li in me.polygons[i].loop_indices]
            pts = np.array([uv[li].uv for li in loops], float)
            dens = density.get(n, 1.0) * (0.12 if buried and all(buried(n, me.polygons[i]) for i in polys) else 1.0)
            t = pts.reshape(-1, 3, 2)
            a2 = np.abs(np.cross(t[:, 1] - t[:, 0], t[:, 2] - t[:, 0])).sum() / 2
            a3 = sum(me.polygons[i].area for i in polys)
            s = math.sqrt(a3 / max(a2, 1e-12)) * dens
            if np.cross(t[:, 1] - t[:, 0], t[:, 2] - t[:, 0]).sum() < 0:      # never mirror: keeps tangents and text true
                pts[:, 0] *= -1
            # best of 45 rotations: tightest bounding box, long side horizontal
            ang = min(np.radians(np.arange(0, 90, 2.0)), key=lambda q: np.ptp(pts @ [math.cos(q), -math.sin(q)]) * np.ptp(pts @ [math.sin(q), math.cos(q)]))
            rot = np.array([[math.cos(ang), math.sin(ang)], [-math.sin(ang), math.cos(ang)]])
            pts = pts @ rot * s
            if np.ptp(pts[:, 1]) > np.ptp(pts[:, 0]):
                pts = pts @ np.array([[0.0, 1.0], [-1.0, 0.0]])
            pts -= pts.min(0)
            isles.append((me, loops, pts, a3 * dens ** 2))
    isles.sort(key=lambda q: -(np.ptp(q[2][:, 0]) + 0.5 * np.ptp(q[2][:, 1])) * math.sqrt(q[3]))
    total = sum(q[3] for q in isles)

    def attempt(scale, n, gap):
        """scale: pixels per metre on an n-pixel grid."""
        occ = np.zeros((n, n), np.float32)
        occ[:2] = occ[-2:] = occ[:, :2] = occ[:, -2:] = 1
        spots, spectrum, area = [], None, None
        for _, _, pts, _ in isles:
            best = None
            if area is None:
                area = np.pad(np.cumsum(np.cumsum(occ > 0, 0, dtype=np.int32), 1), ((1, 0), (1, 0)))
            for quarter in range(4 if len(spots) > 0 else 2):
                c, s = ((1, 0), (0, 1), (-1, 0), (0, -1))[quarter]
                q = pts @ np.array([[c, s], [-s, c]], float) * scale
                off = q.min(0)
                q = q - off + gap
                w, h = (np.ceil(q.max(0)).astype(int) + gap + 1)
                if w >= n or h >= n:
                    continue
                m = np.zeros((h, w), bool)
                for t in q.reshape(-1, 3, 2):
                    fill(m, t)
                for _ in range(gap):
                    m[1:] |= m[:-1].copy()
                    m[:-1] |= m[1:].copy()
                    m[:, 1:] |= m[:, :-1].copy()
                    m[:, :-1] |= m[:, 1:].copy()
                if m.mean() > 0.82 or m.size < 900 * (n / 1024) ** 2:     # near-rectangles: a summed-area table is exact enough
                    if quarter > 1:
                        continue
                    free = area[h:n, w:n] - area[:n - h, w:n] - area[h:n, :n - w] + area[:n - h, :n - w] == 0
                else:
                    if spectrum is None:
                        spectrum = np.fft.rfft2(np.minimum(occ, 1))
                    free = np.fft.irfft2(spectrum * np.conj(np.fft.rfft2(m, (n, n))), (n, n))[:n - h, :n - w] < 0.5
                if not free.any():
                    continue
                y, x = np.nonzero(free)
                cost = (y + h) + 0.15 * (x + w)
                k = int(np.argmin(cost))
                if best is None or cost[k] < best[0]:
                    best = (cost[k], x[k], y[k], m, (c, s), off)
            if best is None:
                return None
            _, x, y, m, cs, off = best
            occ[y:y + m.shape[0], x:x + m.shape[1]] += m
            spectrum = area = None
            spots.append((x + gap, y + gap, cs, off))
        return spots
    gap = lambda n: max(1, round(gap_px / 2 * n / size))        # noqa: E731
    lo, hi, n2 = math.sqrt(0.56 / total) * 512, math.sqrt(0.80 / total) * 512, 1024
    while not attempt(lo, 512, gap(512)):
        lo, hi = lo * 0.94, lo
    for _ in range(3):
        mid = (lo + hi) / 2
        lo, hi = (mid, hi) if attempt(mid, 512, gap(512)) else (lo, mid)
    scale = lo * 2 * 1.01
    spots = attempt(scale, n2, gap(n2))
    while spots is None:
        scale *= 0.980
        spots = attempt(scale, n2, gap(n2))
    for (me, loops, pts, _), (x, y, (c, s), off) in zip(isles, spots):
        q = pts @ np.array([[c, s], [-s, c]], float) * scale - off + (x, y)
        uv = me.uv_layers["atlas"].data
        for li, p in zip(loops, q / n2):
            uv[li].uv = p
    return dict(islands=len(isles), px_per_m=round(scale * size / n2), nominal=round(total * scale ** 2 / n2 ** 2 * 100, 1))
