"""Pure-Python audit of the exported oops-alr-375.mu aft bay and its .cfg nodes (Unity space, +Y up).

KSP culls back faces, so a disc whose triangles look up is invisible from below. These checks read the shipped
binary and would have caught the original single-sided AftBulkhead.
"""
import math
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parents[3] / "tools")]
import kinematics as K  # noqa: E402
from mu_parser import parse_mu_file  # noqa: E402

STAGE = HERE.parent / "export" / "GameData" / "OOPS_Parts" / "Parts" / "ALR"
MU, CFG = STAGE / "oops-alr-375.mu", STAGE / "oops-alr-375.cfg"
Z_MID = K.H_TANK / 2.0


def load(path=MU):
    """{name: (points, vertex normals, triangles, outward unit normals)} of the bulkhead and mounts."""
    model = next(c for c in parse_mu_file(path).root.children if c.name == "ALR37_Model")
    out = {}
    for node in model.children:
        if node.name != "AftBulkhead" and not node.name.startswith("MountPlate_"):
            continue
        v, n = node.mesh.verts, node.mesh.normals
        pts = [tuple(v[i:i + 3]) for i in range(0, len(v), 3)]
        nrm = [tuple(n[i:i + 3]) for i in range(0, len(n), 3)]
        idx = [i for s in node.mesh.submeshes for i in s]
        tris, face = [], []
        for t in zip(idx[::3], idx[1::3], idx[2::3]):
            a, b, c = (pts[i] for i in t)
            u, w = [q - p for p, q in zip(a, b)], [q - p for p, q in zip(a, c)]
            f = (u[1] * w[2] - u[2] * w[1], u[2] * w[0] - u[0] * w[2], u[0] * w[1] - u[1] * w[0])    # Unity: clockwise = front
            size = math.sqrt(sum(q * q for q in f))
            if size > 1e-12:
                tris.append(t)
                face.append(tuple(q / size for q in f))
        out[node.name] = pts, nrm, tris, face
    return out


def open_edges(mesh):
    """Edges, welded by position, that do not join exactly two consistently wound triangles."""
    pts, _, tris, _ = mesh
    ids, key = {}, []
    for p in pts:
        cell = tuple(round(q / 1e-4) for q in p)
        near = [ids[c] for c in ((cell[0] + i, cell[1] + j, cell[2] + k) for i in (0, -1, 1) for j in (0, -1, 1) for k in (0, -1, 1)) if c in ids]
        key.append(near[0] if near else ids.setdefault(cell, len(ids)))
    seen = {}
    for t in tris:
        a, b, c = (key[i] for i in t)
        for e in ((a, b), (b, c), (c, a)):
            seen[e] = seen.get(e, 0) + 1
    return sum(1 for (a, b), n in seen.items() if n != seen.get((b, a), 0))


CELL = 0.10


def _grid(meshes):
    grid = {}
    for pts, _, tris, face in meshes:
        for t, f in zip(tris, face):
            if abs(f[1]) < 1e-6:
                continue
            q = [pts[i] for i in t]
            xs, zs = [p[0] for p in q], [p[2] for p in q]
            for i in range(math.floor(min(xs) / CELL), math.floor(max(xs) / CELL) + 1):
                for j in range(math.floor(min(zs) / CELL), math.floor(max(zs) / CELL) + 1):
                    grid.setdefault((i, j), []).append((q, f))
    return grid


def _lowest(grid, x, z):
    """(y, normal y) of the first surface a vertical ray from below meets, culled or not."""
    best = None
    for (a, b, c), f in grid.get((math.floor(x / CELL), math.floor(z / CELL)), ()):
        s = [(q[0] - p[0]) * (z - p[2]) - (q[2] - p[2]) * (x - p[0]) for p, q in ((a, b), (b, c), (c, a))]
        if min(s) >= 0 or max(s) <= 0:
            y = a[1] - (f[0] * (x - a[0]) + f[2] * (z - a[2])) / f[1]
            if best is None or y < best[0]:
                best = y, f[1]
    return best


def bottom(mesh):
    """(flat faces that are the lowest surface at their own centre, those with normal.y < -0.9, worst vertex normal y)."""
    pts, nrm, tris, face = mesh
    grid, low = _grid([mesh]), []
    for t, f in zip(tris, face):
        x, y, z = (sum(pts[i][k] for i in t) / 3 for k in range(3))
        if abs(f[1]) > 0.9 and abs(_lowest(grid, x, z)[0] - y) < 1e-5:
            low.append((t, f))
    down = [t for t, f in low if f[1] < -0.9]
    return len(low), len(down), max((nrm[i][1] for t in down for i in t), default=1.0)


def first_hits(meshes, step=0.0437):
    """Vertical rays from below: (rays, misses, rays whose first surface is a back face)."""
    grid = _grid(meshes)
    n = int(1.745 / step)
    spots = [(i * step + 0.0031, j * step + 0.0017) for i in range(-n, n + 1) for j in range(-n, n + 1)]
    hits = [_lowest(grid, x, z) for x, z in spots if math.hypot(x, z) < 1.735]
    return len(hits), hits.count(None), sum(h is not None and h[1] > 0 for h in hits)


def cfg_nodes(path=CFG):
    text = path.read_text()
    nodes = {m[0]: [float(q) for q in m[1].split(",")] for m in re.findall(r"node_stack_(\S+) = (.+)", text)}
    subs = {m[0]: (m[1], re.findall(r"node = (\S+)", m[2])) for m in
            re.findall(r"name = (\dx)\n(?:.*\n)*?\s*transform = (MountPlate_\dx)\n((?:\s*node = .*\n)+)", text)}
    return nodes, subs


def run(check):
    """Feed every assertion to check(ok, message) and return the summary lines."""
    meshes, rows = load(), []
    names = ["AftBulkhead"] + [f"MountPlate_{n}" for n in K.ENGINE_MOUNTS]
    check(set(meshes) == set(names), f"aft nodes {sorted(meshes)}")
    for n in names:
        flat, down, vy = bottom(meshes[n])
        gaps = open_edges(meshes[n])
        low = min(p[1] for p in meshes[n][0])
        check(flat > 0 and down == flat, f"{n}: {flat - down} of {flat} bottom faces look up")
        check(vy < -0.55, f"{n}: a bottom vertex normal has y = {vy:.2f}")
        check(gaps == 0, f"{n}: {gaps} open or inverted edges, not a closed solid")
        rows.append(f"{n:<14} tris {len(meshes[n][2]):5d}  bottom faces {down}/{flat} down, open edges {gaps}, lowest y {low:+.3f}")
    slab = [p[1] for p in meshes["AftBulkhead"][0] if math.hypot(p[0], p[2]) < 1e-3]
    check(len(slab) >= 2 and max(slab) - min(slab) >= 0.040, f"bulkhead slab thickness {slab}")
    for n in K.ENGINE_MOUNTS:
        rays, miss, back = first_hits([meshes["AftBulkhead"], meshes[f"MountPlate_{n}"]])
        check(rays > 4000 and miss == back == 0, f"{n} from below: {miss} holes, {back} culled faces in {rays} rays")
        rows.append(f"from below {n}: {rays} rays, {miss} holes, {back} back faces")
    nodes, subs = cfg_nodes()
    check(nodes["top"][:3] == [0.0, 1.725, 0.0] and nodes["bottom"][:3] == [0.0, -1.725, 0.0], "stack nodes moved")
    want = 0
    for m, spec in K.ENGINE_MOUNTS.items():
        ids = [f"eng{m[0]}{c}" for c in "abcdefg"[:len(spec["nodes"])]]
        want += len(ids)
        check(subs.get(m) == (f"MountPlate_{m}", ids), f"{m} subtype {subs.get(m)}")
        ys = [p[1] for p in meshes[f"MountPlate_{m}"][0]]
        for nid, (x, y) in zip(ids, spec["nodes"]):
            q = nodes.get(nid, [9.0] * 7)
            check(math.dist(q[:3], (x, K.Z_ENGINE - Z_MID, y)) < 2e-4 and q[4] == -1.0 and q[6] == K.NODE_SIZE[m], f"{nid} = {q}")
            check(abs(min(ys) - q[1]) < 2e-4, f"{nid} floats {1000 * (min(ys) - q[1]):.1f} mm off the cup lip")
    check(len(nodes) == want + 2 and not any("_" in n for n in nodes), f"node ids {sorted(nodes)}")
    rows.append(f"cfg: {want} engine nodes at y = {K.Z_ENGINE - Z_MID:.3f}, all on their lips, no underscores")
    return rows
