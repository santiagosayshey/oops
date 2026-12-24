"""Small bmesh toolkit shared by the ALR-37 CAD modules (Blender only)."""
import math

import bmesh
import bpy


LOD = False         # True while building the game mesh; the full mesh stays the bake source


def q(full, game):
    """Pick a tessellation / feature value for the current level of detail."""
    return game if LOD else full


def new_bm():
    return bmesh.new()


def round_poly(pts, rad, n=4):
    """Fillet every corner of a closed 2D polygon."""
    out = []
    m = len(pts)
    for i, p in enumerate(pts):
        a, b = pts[i - 1], pts[(i + 1) % m]
        ua = (a[0] - p[0], a[1] - p[1])
        ub = (b[0] - p[0], b[1] - p[1])
        la, lb = math.hypot(*ua), math.hypot(*ub)
        ua, ub = (ua[0] / la, ua[1] / la), (ub[0] / lb, ub[1] / lb)
        ang = math.acos(max(-1.0, min(1.0, ua[0] * ub[0] + ua[1] * ub[1])))
        cut = min(rad / math.tan(ang / 2.0), 0.45 * la, 0.45 * lb)
        p0 = (p[0] + ua[0] * cut, p[1] + ua[1] * cut)
        p1 = (p[0] + ub[0] * cut, p[1] + ub[1] * cut)
        for k in range(n + 1):
            f = k / n
            out.append(tuple((1 - f) ** 2 * p0[j] + 2 * f * (1 - f) * p[j] + f * f * p1[j]
                             for j in (0, 1)))
    return out


def hull(pts):
    pts = sorted(set(pts))

    def half(seq):
        h = []
        for p in seq:
            while len(h) > 1 and ((h[-1][0] - h[-2][0]) * (p[1] - h[-2][1])
                                  - (h[-1][1] - h[-2][1]) * (p[0] - h[-2][0])) <= 1e-12:
                h.pop()
            h.append(p)
        return h[:-1]
    return half(pts) + half(reversed(pts))


def circle(cx, cz, rad, n=24):
    return [(cx + rad * math.cos(2 * math.pi * i / n), cz + rad * math.sin(2 * math.pi * i / n))
            for i in range(n)]


def loft(bm, loops, cap=True, caps=(True, True)):
    """Skin equal-length vertex loops; caps = keep the (first, last) end cap."""
    rows = [[bm.verts.new(p) for p in lp] for lp in loops]
    n = len(rows[0])
    for a, b in zip(rows, rows[1:]):
        for i in range(n):
            bm.faces.new((a[i], a[(i + 1) % n], b[(i + 1) % n], b[i]))
    if cap and caps[0]:
        bm.faces.new(list(reversed(rows[0])))
    if cap and caps[1]:
        bm.faces.new(rows[-1])
    return rows


def prism_y(bm, prof, y0, y1, caps=(True, True)):
    """Extrude an (x, z) profile along Y. y0 / y1 may be callables of (x, z)."""
    f0 = y0 if callable(y0) else (lambda x, z: y0)
    f1 = y1 if callable(y1) else (lambda x, z: y1)
    loft(bm, [[(x, f0(x, z), z) for x, z in prof], [(x, f1(x, z), z) for x, z in prof]], caps=caps)


def box(bm, x0, x1, y0, y1, z0, z1, drop=""):
    """Axis-aligned box; drop names buried faces to leave out, e.g. "x0 z1"."""
    v = {(i, j, k): bm.verts.new(((x0, x1)[i], (y0, y1)[j], (z0, z1)[k]))
         for i in (0, 1) for j in (0, 1) for k in (0, 1)}
    quads = {"x0": ((0, 0, 0), (0, 0, 1), (0, 1, 1), (0, 1, 0)), "x1": ((1, 0, 0), (1, 1, 0), (1, 1, 1), (1, 0, 1)),
             "y0": ((0, 0, 0), (1, 0, 0), (1, 0, 1), (0, 0, 1)), "y1": ((0, 1, 0), (0, 1, 1), (1, 1, 1), (1, 1, 0)),
             "z0": ((0, 0, 0), (0, 1, 0), (1, 1, 0), (1, 0, 0)), "z1": ((0, 0, 1), (1, 0, 1), (1, 1, 1), (0, 1, 1))}
    for name, q in quads.items():
        if name not in drop.split():
            bm.faces.new([v[c] for c in q])


def cyl_y(bm, x, z, rad, y0, y1, n=24, caps=(True, True)):
    prism_y(bm, circle(x, z, rad, n), y0, y1, caps)


def stub_y(bm, x, z, rad, y_in, y_out, n=16, ch=0.0):
    """Cylinder along Y whose inner end is buried: no inner cap, optional outer chamfer."""
    s = 1.0 if y_out > y_in else -1.0
    rows = [(y_in, rad), (y_out - s * ch, rad)] + ([(y_out, rad - ch)] if ch else [])
    loft(bm, [[(a, y, c) for a, c in circle(x, z, r, n)] for y, r in rows], caps=(False, True))


def cyl_z(bm, x, y, rad, z0, z1, n=16, caps=(True, True)):
    c = circle(x, y, rad, n)
    loft(bm, [[(a, b, z0) for a, b in c], [(a, b, z1) for a, b in c]], caps=caps)


def revolve(bm, prof, segs=48, closed=False, x=0.0, y=0.0):
    """Revolve an (r, z) polyline about Z. r = 0 points become poles."""
    rows = []
    for r, z in prof:
        if r < 1e-6:
            rows.append([bm.verts.new((x, y, z))])
        else:
            rows.append([bm.verts.new((x + r * math.cos(2 * math.pi * i / segs),
                                       y + r * math.sin(2 * math.pi * i / segs), z))
                         for i in range(segs)])
    pairs = list(zip(rows, rows[1:])) + ([(rows[-1], rows[0])] if closed else [])
    for a, b in pairs:
        for i in range(segs):
            j = (i + 1) % segs
            f = [a[0]] if len(a) == 1 else [a[i], a[j]]
            f += [b[0]] if len(b) == 1 else [b[j], b[i]]
            if len(f) > 2:
                bm.faces.new(f)


def to_object(name, bm, mats, coll, bevel=0.0, seg=2, split=34.0):
    """Finish: outward normals, smooth shading, optional bevel, EDGE_SPLIT (0 = soft rubber)."""
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    bm.normal_update()
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    for m in (mats if isinstance(mats, (list, tuple)) else [mats]):
        me.materials.append(m)
    me.polygons.foreach_set("use_smooth", [True] * len(me.polygons))
    ob = bpy.data.objects.new(name, me)
    coll.objects.link(ob)
    if bevel:
        md = ob.modifiers.new("Bevel", "BEVEL")
        md.width, md.segments, md.limit_method = bevel, seg, "ANGLE"
        md.angle_limit = math.radians(35.0)
    if split:
        md = ob.modifiers.new("Split", "EDGE_SPLIT")
        md.split_angle = math.radians(split)
    return ob


def cut(ob, cutter_bms, coll):
    """Exact boolean difference, applied before the finishing modifiers."""
    tmp = []
    for i, bm in enumerate(cutter_bms):
        c = to_object(f"_cut{i}", bm, [], coll, split=0.0)
        tmp.append(c)
        md = ob.modifiers.new(f"Cut{i}", "BOOLEAN")
        md.object, md.operation, md.solver = c, "DIFFERENCE", "EXACT"
        ob.modifiers.move(len(ob.modifiers) - 1, i)
    keep = [m for m in ob.modifiers if m.type != "BOOLEAN"]
    for m in keep:
        m.show_viewport = False
    dg = bpy.context.evaluated_depsgraph_get()
    dg.update()
    me = bpy.data.meshes.new_from_object(ob.evaluated_get(dg))
    old, name = ob.data, ob.data.name
    ob.data = me
    bpy.data.meshes.remove(old)
    me.name = name
    for m in [m for m in ob.modifiers if m.type == "BOOLEAN"]:
        ob.modifiers.remove(m)
    for m in keep:
        m.show_viewport = True
    for c in tmp:
        bpy.data.objects.remove(c, do_unlink=True)
    me.polygons.foreach_set("use_smooth", [True] * len(me.polygons))
    return ob


def bevel_except(ob, skip_mat):
    """Limit the Bevel modifier to sharp edges that do not touch faces of material slot skip_mat
    (bevels spike at the concave corners of deep cuts)."""
    me = ob.data
    faces = {}
    for p in me.polygons:
        for k in p.edge_keys:
            faces.setdefault(k, []).append(p)
    wt = me.attributes.new("bevel_weight_edge", "FLOAT", "EDGE")
    for e in me.edges:
        fs = faces.get(e.key, [])
        sharp = len(fs) == 2 and fs[0].normal.angle(fs[1].normal) > 0.61
        wt.data[e.index].value = 1.0 if sharp and all(f.material_index != skip_mat for f in fs) else 0.0
    ob.modifiers["Bevel"].limit_method = "WEIGHT"
