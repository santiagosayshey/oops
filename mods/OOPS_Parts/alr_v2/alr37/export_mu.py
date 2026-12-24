"""ALR-37 Phase 3: UV atlas, Cycles bake and staged .mu / .cfg export. Never writes to live GameData.

blender -b -t 3 --python-exit-code 1 --python export_mu.py -- pieces | bake <0..3 | normal> [piece prefix] | compose | export
.venv/bin/python export_mu.py cfg
"""
import math
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.dont_write_bytecode = True
import kinematics as K  # noqa: E402

WORK = HERE / "out" / "_tmp3"
STAGE = HERE.parent / "export" / "GameData" / "OOPS_Parts" / "Parts" / "ALR"
URL = "OOPS_Parts/Parts/ALR"
TEX = 2048
STEMS = ("alr37_restock_white_DIFF", "alr37_slate_gunmetal_DIFF", "alr37_matte_thermal_DIFF", "alr37_satin_titanium_DIFF")
NRM = "alr37_NRM"
Z_MID = K.H_TANK / 2.0
FPS, FRAMES, KEYS = 25, 105, 20             # 4.2 s, a key every 5 % of the clip
MOUNTS = ("1x", "3x", "4x", "5x", "7x")
NODES = {"PrimaryLeg": ("PrimaryLeg", "ThermalSpine", "HingeBarrel", "SaddleClevis", "SaddlePin", "AnkleTongue", "WiperRings", "AnklePin"),
         "Pusher_Outer": ("Pusher_Outer", "HydraulicHardLine"), "Pusher_Mid": ("Pusher_Mid",),
         "Pusher_Rod": ("Pusher_Rod", "RodClevisEye"),
         "Footpad": ("Footpad", "FootpadSole", "ClevisEar_L", "ClevisEar_R", "BearingBosses", "ShoeRibs"),
         "LowerYoke": ("LowerYoke", "HingePin"), "UpperTrunnion": ("UpperTrunnion", "TrunnionPin")}
LEG_PARTS = [p for v in NODES.values() for p in v]
# detail that lives only in the textures: ray-baked from the full Phase 2 mesh over the direct bake
FROM_FULL = {"Footpad": ("DeckBolts",), "ThermalSpine": ("ThermalSpine",), "FootpadSole": ("FootpadSole",)}
# linear texel density relative to the legs
DENSITY = {"Footpad": 1.25, "ClevisEar_L": 1.15, "ClevisEar_R": 1.15, "FootpadSole": 1.1, "BearingBosses": 1.2, "AnklePin": 1.3,
           "Pusher_Rod": 0.7, "Pusher_Mid": 0.8, "UpperTrunnion": 0.8, "TrunnionPin": 0.8, "h_skin": 0.92, "h_mark": 1.15,
           "h_pocket": 0.50, "h_collar": 0.92, "h_top": 0.22}


BOXY = ("PrimaryLeg", "ClevisEar_L", "ClevisEar_R", "LowerYoke", "SaddleClevis", "Footpad", "AnkleTongue", "ShoeRibs",
        "UpperTrunnion", "h_pocket", "FootpadSole")


# ================================================================== mesh helpers
def _bake_down(ob, dg):
    """Evaluated, triangulated, welded copy."""
    import bmesh
    import bpy
    me = bpy.data.meshes.new_from_object(ob.evaluated_get(dg))
    bm = bmesh.new()
    bm.from_mesh(me)
    bmesh.ops.triangulate(bm, faces=bm.faces, quad_method="BEAUTY", ngon_method="BEAUTY")
    bmesh.ops.dissolve_degenerate(bm, dist=1e-5, edges=bm.edges)
    bmesh.ops.triangulate(bm, faces=[f for f in bm.faces if len(f.verts) > 3])
    bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=1e-6)     # undo EDGE_SPLIT; _split_hard redoes it after the unwrap
    for f in bm.faces:
        f.smooth = True
    bm.to_mesh(me)
    bm.free()
    for a in [a.name for a in me.attributes if a.name == "bevel_weight_edge"]:
        me.attributes.remove(me.attributes[a])
    return me


def _subset(me, name, keep):
    """Copy of the faces for which keep(polygon) holds."""
    import bmesh
    import bpy
    idx = {p.index for p in me.polygons if keep(p)}
    out = me.copy()
    out.name = name
    bm = bmesh.new()
    bm.from_mesh(out)
    bm.faces.ensure_lookup_table()
    bmesh.ops.delete(bm, geom=[f for f in bm.faces if f.index not in idx], context="FACES")
    bm.to_mesh(out)
    bm.free()
    assert len(out.polygons), name
    return bpy.data.meshes[out.name]


def _deg(p):
    return math.degrees(math.atan2(p.y, p.x))


def _split_hard(me):
    """Physically split hard edges after unwrapping so exported vertex normals stay crisp."""
    import bmesh
    bm = bmesh.new()
    bm.from_mesh(me)
    bmesh.ops.split_edges(bm, edges=[e for e in bm.edges if len(e.link_faces) == 2 and e.calc_face_angle(0) > math.radians(34)])
    bm.to_mesh(me)
    bm.free()


# ================================================================== stage: pieces
def stage_pieces():
    import bmesh
    import bpy
    import atlas as A
    import builder as B
    import meshutil as M
    import mounts
    M.LOD = True
    w = B.build()
    for g in ("shells", "collars", "ribs"):
        for ob in w[g].values():
            ob.hide_viewport = False
    bay = mounts.build_pieces(w["mats"], w["hull"])
    bpy.context.view_layer.update()
    dg = bpy.context.evaluated_depsgraph_get()
    out = {}
    rig = w["rigs"][0]
    for ob in rig["all"]:
        if ob.type == "MESH" and ob.name in LEG_PARTS:
            out[ob.name] = _bake_down(ob, dg)
    assert set(out) == set(LEG_PARTS), set(LEG_PARTS) - set(out)
    for n, ob in w["shells"].items():       # the bottom disc sits inside the collar
        out[f"shell_{n}"] = _subset(_bake_down(ob, dg), f"shell_{n}", lambda p: not (p.normal.z < -0.9 and p.center.z < 0.87)
                                    and not (p.normal.z > 0.9 and p.center.z > K.H_TANK - 1e-3))
    for n, ob in w["collars"].items():      # the bore above the bulkhead is never visible
        out[f"collar_{n}"] = _bake_down(ob, dg)
    top = M.new_bm()
    M.revolve(top, [(K.R - 0.010, K.H_TANK), (0, K.H_TANK)], 48)
    top = _bake_down(M.to_object("top", top, w["mats"]["skin"], w["hull"]), bpy.context.evaluated_depsgraph_get())
    ribs = _bake_down(w["ribs"][4], dg)

    front = lambda p: p.material_index == 0 and p.normal.dot(p.center.xy.to_3d().normalized()) > 0.6      # noqa: E731
    s4, c4 = out["shell_4"], out["collar_4"]
    out["h_skin"] = _subset(s4, "h_skin", lambda p: front(p) and abs(_deg(p.center)) < 45)
    out["h_mark"] = _subset(s4, "h_mark", lambda p: front(p) and -45 < _deg(p.center) < -30)
    out["h_pocket"] = _subset(s4, "h_pocket", lambda p: not front(p) and abs(_deg(p.center)) < 45)
    out["h_collar"] = _subset(c4, "h_collar", lambda p: abs(_deg(p.center)) < 45)
    out["h_rib"] = _subset(ribs, "h_rib", lambda p: abs(_deg(p.center) - 45) < 5)
    out["h_top"] = _subset(top, "h_top", lambda p: 0 < _deg(p.center) < 90)
    for n, ob in bay.items():               # closed solids; round ones keep one 60 deg sector
        out[f"b_{n}"] = _subset(_bake_down(ob, dg), f"b_{n}", lambda p: n not in mounts.ROUND or 0 < _deg(p.center) < mounts.SECTOR)
    marked = bpy.data.materials.new("skin_mark")
    out["h_mark"].materials.clear()
    out["h_mark"].materials.append(marked)

    # ---- unwrap and pack every atlas piece together
    atlas = [n for n in out if not n.startswith(("shell_", "collar_"))]
    for o in list(bpy.data.objects):
        bpy.data.objects.remove(o)
    coll = bpy.context.scene.collection
    round_r = lambda p: abs(p.normal.dot(p.center.xy.to_3d().normalized().cross((0, 0, 1)))) < 0.09      # noqa: E731
    revolved = {
        "Pusher_Outer": (lambda p: p.center.z > 0.1625 or min(out["Pusher_Outer"].vertices[i].co.z for i in p.vertices) > 0.1499
                         and round_r(p) and p.center.xy.length > 0.05, K.BARREL_R),
        "Pusher_Mid": (lambda p: True, K.MID_R), "Pusher_Rod": (lambda p: True, K.ROD_R), "h_skin": (lambda p: True, K.R),
        "h_mark": (lambda p: True, K.R),
        "h_collar": (lambda p: round_r(p) and p.center.xy.length > (1.755 if abs(p.normal.z) > 0.9 else 1.862)
                     and not (abs(p.center.z - K.Z_RECESS_BOT) < 1e-3 and p.normal.z > 0.9), 1.895)}
    obs = {}
    for n in atlas:
        obs[n] = bpy.data.objects.new(n, out[n])
        coll.objects.link(obs[n])
        A.unwrap(obs[n], revolved.get(n), 34.0 if n in BOXY else 0.0)
    density = {**DENSITY, **{f"b_{n}": d for n, (d, _) in mounts.PIECES.items()}}

    def buried(n, p):       # includes the collar bore, which the waffle liner covers
        return mounts.buried(n[2:], p) if n.startswith("b_") else n == "h_collar" and p.center.xy.length < 1.76 and abs(p.normal.z) < 0.5
    print("PACK", A.pack({n: out[n] for n in atlas}, density, TEX, 10, buried))
    # ---- hull variants borrow the canonical 90 deg sector
    canon = {"skin": [out["h_skin"]], "mark": [out["h_mark"]], "pocket": [out["h_pocket"]], "collar": [out["h_collar"]]}
    for n, az in K.LEG_LAYOUTS.items():
        _borrow(out[f"shell_{n}"], az, canon, lambda p: "pocket" if not front(p) else "mark" if -45 < _deg(p.center) < -30 else "skin")
        _borrow(out[f"collar_{n}"], az, canon, lambda p: "collar")
    for n in ("shell", "collar"):
        for k in K.LEG_LAYOUTS:
            obs[f"{n}_{k}"] = bpy.data.objects.new(f"{n}_{k}", out[f"{n}_{k}"])
            coll.objects.link(obs[f"{n}_{k}"])
    for n, o in obs.items():
        o.name = f"lo_{n}"
        _split_hard(o.data)
    leg = sum(len(out[p].polygons) for p in LEG_PARTS)
    print("PIECES leg tris", leg, {n: len(m.polygons) for n, m in out.items() if n not in LEG_PARTS})
    WORK.mkdir(parents=True, exist_ok=True)
    bpy.ops.wm.save_as_mainfile(filepath=str(WORK / "pieces.blend"))


def _borrow(me, legs, canon, kind):
    """Copy atlas UVs from the canonical sector onto every matching face of a full hull ring."""
    from mathutils import Matrix
    from mathutils.kdtree import KDTree
    if "atlas" not in me.uv_layers:
        me.uv_layers.new(name="atlas")
    dst = me.uv_layers["atlas"].data
    idx = {}
    for key, (src,) in canon.items():
        rows = [(src.vertices[src.loops[i].vertex_index].co, src.uv_layers["atlas"].data[i].uv.copy(), p.normal.copy(), p.center.copy())
                for p in src.polygons for i in p.loop_indices]
        t = KDTree(len(rows))
        for i, q in enumerate(rows):
            t.insert(q[0], i)
        t.balance()
        idx[key] = (t, rows)
    worst = 0.0
    for p in me.polygons:
        key = kind(p)
        ang = _deg(p.center)
        rot = 0.0
        if key != "mark":
            rel = min(((ang - a + 180) % 360 - 180 for a in legs), key=abs)
            rot = rel - ang
            if abs(rel) > 45:
                rot -= math.copysign(90, rel)
        m = Matrix.Rotation(math.radians(rot), 3, "Z")
        c, nrm = m @ p.center, m @ p.normal
        tree, rows = idx[key]
        for i in p.loop_indices:
            co = m @ me.vertices[me.loops[i].vertex_index].co
            near = [(d, rows[j]) for _, j, d in tree.find_range(co, 0.004)] or [(d, rows[j]) for _, j, d in tree.find_n(co, 6)]
            d, best = min(near, key=lambda q: q[0] * 20 + (1 - q[1][2].dot(nrm)) * 4 + (q[1][3] - c).length)
            worst = max(worst, d)
            dst[i].uv = best[1]
    print(f"BORROW {me.name}: worst vertex mismatch {worst * 1000:.2f} mm")


# ================================================================== stage: bake
def _load_low():
    import bpy
    with bpy.data.libraries.load(str(WORK / "pieces.blend")) as (src, dst):
        dst.objects = [n for n in src.objects if n.startswith("lo_")]
    coll = bpy.data.collections.new("Low")
    bpy.context.scene.collection.children.link(coll)
    for o in dst.objects:
        coll.objects.link(o)
    return {o.name[3:]: o for o in dst.objects}


def stage_bake(what, only=""):
    """only = comma separated piece name prefixes: rebake just those islands over the saved result."""
    only = tuple(q for q in only.split(",") if q)
    import bpy
    import builder as B
    import materials_pbr as P
    import mounts
    import numpy as np
    jobs = [("normal", 0)] if what == "normal" else [("albedo", int(what)), ("smooth", int(what))]
    for mode, fin in jobs:
        P.BAKE["mode"] = mode
        w = B.build(lambda: P.make(P.FINISHES[fin]))
        rig = {o.name: o for o in w["rigs"][0]["all"] if o.type == "MESH"}
        for n, wide in (("DeckBolts", 0.0065), ("ThermalSpine", 0.0040)):     # domed heads: straight sides leave no normals
            md = rig[n].modifiers.new("Dome", "BEVEL")
            md.width, md.segments, md.limit_method = wide, 1, "ANGLE"
            rig[n].modifiers.move(len(rig[n].modifiers) - 1, 0)
        low = _load_low()
        sc = bpy.context.scene
        sc.render.engine, sc.cycles.device = "CYCLES", "CPU"
        sc.render.threads_mode, sc.render.threads = "FIXED", int(os.environ.get("ALR_THREADS", 3))
        sc.cycles.use_denoising = sc.cycles.use_adaptive_sampling = False
        sc.cycles.samples = 20
        img = bpy.data.images.new("target", TEX, TEX, alpha=False, float_buffer=True, is_data=True)
        start = np.full((TEX, TEX, 4), -1.0, np.float32)
        if only:
            start[..., :3] = np.load(WORK / f"{mode}_{fin}.npy")
        img.pixels.foreach_set(start.ravel())
        tgt = bpy.data.materials.new("tgt")
        tgt.use_nodes = True
        for m in [tgt, *w["mats"].values()]:
            n = m.node_tree.nodes.new("ShaderNodeTexImage")
            n.image = img
            uv = m.node_tree.nodes.new("ShaderNodeUVMap")
            uv.uv_map = "atlas"
            m.node_tree.links.new(uv.outputs[0], n.inputs[0])
            m.node_tree.nodes.active = n
        for o in bpy.data.objects:
            o.hide_render = o.hide_viewport = True
        kind = "NORMAL" if mode == "normal" else "EMIT"

        def go(active, sources, shade=()):
            extra = []
            for q, mtx in shade:                # neighbours only cast occlusion
                e = bpy.data.objects.new("shade", low[f"b_{q}"].data)
                sc.collection.objects.link(e)
                e.matrix_world = mtx
                extra.append(e)
            for o in (active, *sources):
                o.hide_render = o.hide_viewport = False
                o.parent = None
                o.matrix_world.identity()
            bpy.context.view_layer.update()
            bpy.ops.object.select_all(action="DESELECT")
            for o in (active, *sources):
                o.select_set(True)
            bpy.context.view_layer.objects.active = active
            kw = dict(use_selected_to_active=True, cage_extrusion=0.022, max_ray_distance=0.060) if sources else {}
            bpy.ops.object.bake(type=kind, margin=0, use_clear=False, normal_space="TANGENT", **kw)
            for o in (active, *sources):
                o.hide_render = o.hide_viewport = True
            for e in extra:
                bpy.data.objects.remove(e)
        for name, o in low.items():
            if name.startswith(("shell_", "collar_")) or only and not name.startswith(only):
                continue
            slots = [m.name.split(".")[0] for m in o.data.materials]
            for i, s in enumerate(slots):       # own surface first: borders stay exact
                o.data.materials[i] = w["mats"][s]
            go(o, [], mounts.context(name[2:]) if name.startswith("b_") else ())
            if name in FROM_FULL:
                for i in range(len(slots)):
                    o.data.materials[i] = tgt
                go(o, [rig[e] for e in FROM_FULL[name]])
        px = np.empty(TEX * TEX * 4, np.float32)
        img.pixels.foreach_get(px)
        np.save(WORK / f"{mode}_{fin}.npy", px.reshape(TEX, TEX, 4)[..., :3])
        print("BAKED", mode, fin, "texels", int((px.reshape(-1, 4)[:, 0] >= 0).sum()))


if __name__ == "__main__":
    from export_stages import stage_compose, stage_export, write_cfg
    if "--" in sys.argv:
        args = sys.argv[sys.argv.index("--") + 1:]
        {"pieces": stage_pieces, "compose": lambda: stage_compose(*args[1:]), "export": stage_export,
         "bake": lambda: stage_bake(*args[1:])}[args[0]]()
    elif sys.argv[1:] == ["cfg"]:
        write_cfg()
