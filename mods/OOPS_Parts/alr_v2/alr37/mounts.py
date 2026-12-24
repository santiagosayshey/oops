"""Aft bay hardware: bulkhead slab, waffle skirt and the five engine mounts (Blender only).

Every piece is modelled once as a closed solid. Rotational pieces repeat every 60 deg, so the atlas holds
one sector and assemble() lists the copies. Visible faces look down (-Z here, -Y in Unity).
"""
import math

import bmesh
import kinematics as K
import meshutil as M
from mathutils import Matrix

SECTOR = 60
STEP = 360.0 / K.STRINGERS
# piece: (atlas density, material slots)
PIECES = {
    "slab": (1.00, ("bay_tps",)), "liner": (1.00, ("bay_gun",)), "stringer": (1.00, ("bay_gun",)),
    "cup_s": (1.75, ("bay_ring_s", "bay_cup_s")), "cup_l": (1.40, ("bay_ring_l", "bay_cup_l")),
    "ring_1": (1.25, ("bay_ring_1",)), "hub_3": (1.55, ("bay_ring_3", "bay_cap")), "hub_4": (1.55, ("bay_ring_4", "bay_dome")),
    "hub_ring": (1.45, ("bay_ring_h",)), "bolt": (2.0, ("bay_ring_1",)), "box_web": (1.25, ("bay_box",)),
    "web_a": (1.45, ("bay_web",)), "web_b": (1.30, ("bay_web",)), "line_a": (0.90, ("bay_line",)), "line_b": (0.90, ("bay_line",)),
}
ROUND = ("slab", "liner", "cup_s", "cup_l", "ring_1", "hub_3", "hub_4", "hub_ring")
CUP = {"3x": "cup_l", "4x": "cup_l", "5x": "cup_s", "7x": "cup_s"}
HUB = {"1x": "ring_1", "3x": "hub_3", "4x": "hub_4", "5x": "hub_ring", "7x": "hub_ring"}
WEB = {"1x": "box_web", "3x": "web_b", "4x": "web_b", "5x": "web_a", "7x": "web_a"}
LINE = {"3x": "line_b", "4x": "line_b", "5x": "line_a"}
BOLTS = {"1x": (24, 0.928), "3x": (12, 0.353)}      # real hex heads on the outer flange land


# ================================================================== solids
def _disc(prof, segs, top=K.Z_BURY):
    bm = M.new_bm()
    M.revolve(bm, [*prof, (0.0, top)], segs)
    return bm


def _ring(prof, segs):
    bm = M.new_bm()
    M.revolve(bm, prof, segs, closed=True)
    return bm


def _beam(half, x0, x1):
    """Prism along X from a mirrored half section listed root -> cap."""
    bm = M.new_bm()
    sec = [(-y, z) for y, z in half] + [(y, z) for y, z in reversed(half)]
    M.loft(bm, [[(x, y, z) for y, z in sec] for x in (x0, x1)])
    return bm


def _web(x0):
    bm = _beam(K.WEB, x0, K.R_WEB_OUT)
    r, a, b, z = K.WEB_FOOT
    M.loft(bm, [[(x, -h, z), (x, h, z), (x, h, 0.104), (x, -h, 0.104)] for x, h in ((r, a), (K.R_WEB_OUT - 0.002, b))])
    return bm


def _line(x0):
    y, z, rad = K.LINE
    bm = M.new_bm()
    hexa = [(y + rad * math.cos(math.radians(60 * i + 30)), z + rad * math.sin(math.radians(60 * i + 30))) for i in range(6)]
    M.loft(bm, [[(x, a, b) for a, b in hexa] for x in (x0, K.R_WEB_OUT)])
    for f in (0.30, 0.72):
        x = x0 + (K.R_WEB_OUT - x0) * f
        M.box(bm, x - 0.018, x + 0.018, y - 0.022, y + 0.022, z - rad - 0.005, 0.104)
    return bm


def _bolt():
    bm = M.new_bm()
    M.loft(bm, [[(r * math.cos(math.radians(60 * i)), r * math.sin(math.radians(60 * i)), z) for i in range(6)]
                for r, z in ((0.0165, 0.078), (0.0165, 0.058), (0.0125, 0.054))])
    return bm


def _stringer():
    r0, r1, w, z0, z1 = K.STRINGER
    bm = M.new_bm()
    M.box(bm, r0, r1, -w, w, z0, z1)
    return bm


def _outward(bm, name):
    """Closed and outward or refuse: an inverted aft face is invisible in KSP."""
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    assert all(len(e.link_faces) == 2 and e.is_contiguous for e in bm.edges), f"{name} is not a closed solid"
    todo = set(bm.faces)
    while todo:
        shell, stack = set(), [todo.pop()]
        while stack:
            f = stack.pop()
            shell.add(f)
            for g in (g for e in f.edges for g in e.link_faces if g in todo):
                todo.discard(g)
                stack.append(g)
        vol = 0.0
        for f in shell:
            v = [q.co for q in f.verts]
            vol += sum(v[0].dot(a.cross(b)) for a, b in zip(v[1:], v[2:])) / 6.0
        if vol < 0:
            bmesh.ops.reverse_faces(bm, faces=list(shell))


def build_pieces(mats, coll):
    """One closed object per piece, centred on the engine axis (webs, lines and stringers along +X)."""
    bms = {
        "slab": _disc(((0.0, K.Z_BULKHEAD), (K.R_SLAB, K.Z_BULKHEAD), (K.R_SLAB, K.Z_SLAB_TOP)), 48, K.Z_SLAB_TOP),
        "liner": _ring(K.LINER, 48), "stringer": _stringer(), "cup_s": _disc(K.CUP_S, 24), "cup_l": _disc(K.CUP_L, 30),
        "ring_1": _ring(K.RING_1, 48), "hub_3": _disc(K.HUB_3, 24), "hub_4": _disc(K.HUB_4, 24), "hub_ring": _ring(K.HUB_RING, 36),
        "bolt": _bolt(), "box_web": _beam(K.BOX_WEB, K.WEB_IN["1x"], K.R_WEB_OUT), "web_a": _web(K.WEB_IN["5x"]), "web_b": _web(K.WEB_IN["3x"]),
        "line_a": _line(K.LINE_IN["5x"]), "line_b": _line(K.LINE_IN["3x"]),
    }
    dark = {"cup_s": (K.CUP_S[1][0] + K.CUP_S[2][0]) / 2 + 0.005, "cup_l": (K.CUP_L[1][0] + K.CUP_L[2][0]) / 2 + 0.005,
            "hub_3": K.HUB_3[1][0], "hub_4": K.HUB_4[3][0]}
    out = {}
    for n, bm in bms.items():
        _outward(bm, n)
        ob = out[n] = M.to_object(f"bay_{n}", bm, [mats[s] for s in PIECES[n][1]], coll)
        for p in ob.data.polygons:
            if n in dark and p.center.xy.length < dark[n] and p.normal.z < 0:
                p.material_index = 1
    return out


# ================================================================== assembly
def _at(x, y, deg):
    return Matrix.Translation((x, y, 0.0)) @ Matrix.Rotation(math.radians(deg), 4, "Z")


def assemble(what, whole=False):
    """[(piece, matrix)] of "aft" or a mount pattern; whole = full solids instead of 60 deg sectors."""
    rows = []

    def add(n, x=0.0, y=0.0, deg=0.0):
        for k in range(360 // SECTOR if n in ROUND and not whole else 1):
            rows.append((n, _at(x, y, deg + SECTOR * k)))
    if what == "aft":
        add("slab")
        add("liner")
        for k in range(K.STRINGERS):
            add("stringer", deg=(k + 0.5) * STEP)
        return rows
    for x, y in K.ENGINE_MOUNTS[what]["nodes"] if what in CUP else ():
        add(CUP[what], x, y)
    add(HUB[what])
    for a in K.WEB_AZ[what]:
        add(WEB[what], deg=a)
        if what in LINE:
            add(LINE[what], deg=a)
    n, r = BOLTS.get(what, (0, 0.0))
    for k in range(n):
        a = 360.0 * (k + 0.5) / n
        add("bolt", r * math.cos(math.radians(a)), r * math.sin(math.radians(a)), a)
    return rows


def context(n):
    """Neighbours that shade piece n while its texture is baked (the piece itself sits at the identity)."""
    rows = [(n, _at(0, 0, SECTOR * k)) for k in range(1, 360 // SECTOR)] if n in ROUND else []

    def ring(*names):
        return [(q, _at(0, 0, SECTOR * k)) for q in names for k in range(360 // SECTOR)]
    if n == "slab":
        return rows + ring("liner") + [("stringer", _at(0, 0, (k + 0.5) * STEP)) for k in range(K.STRINGERS)]
    if n == "liner":
        return rows + ring("slab") + [("stringer", _at(0, 0, (k + 0.5) * STEP)) for k in range(K.STRINGERS)]
    if n == "stringer":
        return ring("slab", "liner") + [(n, _at(0, 0, s * STEP)) for s in (-1, 1)]
    near = {"ring_1": ("box_web",), "hub_3": (), "hub_4": (), "hub_ring": ()}
    if n in near or n in ("cup_s", "cup_l"):
        return rows + ring("slab") + [(q, _at(0, 0, a)) for q in near.get(n, ()) for a in K.WEB_AZ["1x"]]
    root = {"box_web": ("ring_1",), "web_a": ("hub_ring",), "web_b": ("hub_3",), "line_a": ("hub_ring",), "line_b": ("hub_3",)}.get(n)
    if root:
        extra = [(n.replace("line", "web"), _at(0, 0, 0))] if n.startswith("line") else []
        return ring("slab", "liner", *root) + extra
    return []


def buried(n, p):
    """Faces nobody can see: they get a token patch of the atlas."""
    if n == "slab":
        return p.normal.z > -0.5
    if n == "liner":
        return p.center.xy.length > 1.7435
    return p.center.z > K.Z_BULKHEAD + 0.002 and p.normal.z > 0.5 or p.center.x > K.R_WEB_OUT - 0.003 and p.normal.x > 0.9


def build_scene(pattern, mats, coll):
    """Bulkhead plus one mount as whole solids, for the assembly audit and look-dev."""
    pieces = build_pieces(mats, coll)
    for what in ("aft", pattern):
        for i, (n, mtx) in enumerate(assemble(what, whole=True)):
            ob = pieces[n].copy()
            ob.name = f"bay_{what}_{n}_{i}"
            ob.matrix_world = mtx
            coll.objects.link(ob)
    for ob in pieces.values():
        coll.objects.unlink(ob)


def assert_down(me, name):
    """Every flat face that is the lowest surface at its own centre must look down. Returns how many there are."""
    from mathutils.bvhtree import BVHTree
    tree = BVHTree.FromPolygons([v.co for v in me.vertices], [p.vertices for p in me.polygons])
    low = [p for p in me.polygons if abs(p.normal.z) > 0.9 and abs(tree.ray_cast((*p.center.xy, -9.0), (0, 0, 1))[0].z - p.center.z) < 1e-5]
    up = sum(p.normal.z > -0.9 for p in low)
    assert low and not up, f"{name}: {up} of {len(low)} bottom faces look up"
    return len(low)
