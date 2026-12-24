"""Phase 3 round trip: re-import the exported `.mu`, audit its own ALR_Deploy clip, render it with only the baked atlas.

blender -t 3 -b --python-exit-code 1 --python render_phase3.py -- [--draft] check | r1 r2 r3 r4a r4b
"""
from __future__ import annotations

import math
from pathlib import Path
import sys

import addon_utils
import bpy
from mathutils import Vector
from mathutils.bvhtree import BVHTree

sys.path.insert(0, str(Path(__file__).resolve().parent))
import export_mu as X  # noqa: E402
import kinematics as K  # noqa: E402
import materials_pbr as M  # noqa: E402
import render_phase1 as P1  # noqa: E402
import render_phase2 as P2  # noqa: E402

OUT = X.HERE / "out" / "raw3"
W, H = 960, 660
SHOWN = {"TankCommon", "TankShell_4x", "AftBulkhead", "MountPlate_1x", "Leg_000", "Leg_090", "Leg_180", "Leg_270"}
SWIVELS = {("HoseSegA", "HoseSegB"), ("CantileverTruss", "HoseSegA"), ("StrutHousing", "HoseSegB")}
PINNED = {("Carriage", "ClamshellArm"), ("CantileverTruss", "ShinA"), ("ShinC", "SkidFoot"), ("CantileverTruss", "StrutRod"), ("Shell", "StrutHousing")}


def base(o):
    return o.name.split(".")[0].rstrip("\u2227")


def load():
    """Import the staged .mu untouched; colliders dropped from view, default 4Leg / 1x subtypes shown."""
    from io_object_mu.import_mu import import_mu
    sc = bpy.context.scene
    sc.render.fps, sc.frame_start = X.FPS, 0
    coll = bpy.data.collections.new("roundtrip")
    sc.collection.children.link(coll)
    root, _ = import_mu(coll, str(X.STAGE / "oops-alr-250.mu"), False, False)
    model = next(c for c in root.children if base(c) == "ALR25_Model")
    nodes = {}
    for top in model.children:
        for o in [top, *top.children_recursive]:
            if o.type == "MESH":
                o.hide_render = base(top) not in SHOWN
                nodes[base(top), base(o)] = o
    for o in bpy.data.objects:                             # play the imported curves directly: NLA strips sample ends early
        ad = o.animation_data
        if ad and ad.nla_tracks:
            act = ad.nla_tracks[0].strips[0].action
            for tr in list(ad.nla_tracks):
                ad.nla_tracks.remove(tr)
            ad.action = act
    return root, nodes


def clip_frames():
    ends = [o.animation_data for o in bpy.data.objects if o.animation_data]
    lo, hi = 1e9, -1e9
    for ad in ends:
        for tr in ad.nla_tracks:
            for st in tr.strips:
                lo, hi = min(lo, st.action.frame_range[0]), max(hi, st.action.frame_range[1])
        if ad.action:
            lo, hi = min(lo, ad.action.frame_range[0]), max(hi, ad.action.frame_range[1])
    return lo, hi


def goto(span, t_clip):
    f = span[0] + (span[1] - span[0]) * t_clip
    bpy.context.scene.frame_set(int(math.floor(f)), subframe=f - math.floor(f))
    bpy.context.view_layer.update()


def _world(o):
    return [o.matrix_world @ v.co for v in o.data.vertices]


def check(nodes, span):
    bodies = [n for leg, n in nodes if leg == "Leg_000"]
    skip = {frozenset(p) for p in SWIVELS | PINNED}
    bad, gap, port = {}, 0.0, 0.0
    shell = nodes["TankShell_4x", "TankShell_4x"]
    polys = {n: [tuple(p.vertices) for p in nodes["Leg_000", n].data.polygons] for n in bodies}
    fixed = {"Shell": BVHTree.FromPolygons(_world(shell), [tuple(p.vertices) for p in shell.data.polygons])}
    n = 150                                                # lands between keyframes on purpose
    for i in range(n + 1):
        goto(span, i / n)
        trees = dict(fixed)
        for b in bodies:
            trees[b] = BVHTree.FromPolygons(_world(nodes["Leg_000", b]), polys[b])
        names = list(trees)
        for j, a in enumerate(names):
            for b in names[j + 1:]:
                if frozenset((a, b)) not in skip and trees[a].overlap(trees[b]):
                    bad.setdefault((a, b), []).append(round(i / n, 3))
        ea, eb = (nodes["Leg_000", s].matrix_world @ Vector((0, 0, K.HOSE_LINK)) for s in ("HoseSegA", "HoseSegB"))
        gap = max(gap, (ea - eb).length)
        port = max(port, (nodes["Leg_000", "HoseSegB"].matrix_world.translation
                          - nodes["Leg_000", "StrutHousing"].matrix_world @ Vector((0, 0, -K.HOSE_PORT_BACK))).length)
    print("CLIP mesh intersections:", bad or 0, f"over {n + 1} clip times")
    print(f"CLIP hose union gap max {gap * 1000:.2f} mm, port gap max {port * 1000:.2f} mm")
    goto(span, 0.0)
    sole = min(v.z for v in _world(nodes["Leg_000", "SkidFoot"]))
    goto(span, 1.0)
    pts = [v for (leg, _), o in nodes.items() if leg.startswith("Leg_") for v in _world(o)]
    print(f"CLIP deployed sole z {sole:.4f}; stowed r_max {max(v.xy.length for v in pts):.4f}, z_min {min(v.z for v in pts):.4f} (8 legs)")
    goto(span, 0.4)
    pin = nodes["Leg_000", "StrutHousing"].matrix_world.translation
    print(f"CLIP t 0.40 strut eye to socket {math.dist((pin.x, pin.z), K.SOCKET) * 1000:.0f} mm")


p2 = P2.VIEWS
VIEWS = {   # clip time, camera, target, lens, size, shown extras, hidden legs
    "r1": (0.0, *p2["q1"][1:4], (W, H), ("xtank", "engine", "ground", "lt2"), ()),
    "r2": (1.0, *p2["q2"][1:4], (W, H), ("xtank", "engine", "ground", "xtank2"), ()),
    "r3": (0.0, *p2["m1"][1:4], (W, H), ("ground",), ()),
    "r4a": (0.0, *p2["m3a"][1:4], (W // 2 - 4, H), ("xtank",), ("Leg_090",)),
    "r4b": (0.0, *p2["m3b"][1:4], (W // 2 - 4, H), ("ground",), ("Leg_090",)),
}


def main(args):
    draft = "--draft" in args
    jobs = [a for a in args if not a.startswith("--")]
    bpy.ops.wm.read_factory_settings(use_empty=True)
    OUT.mkdir(parents=True, exist_ok=True)
    addon_utils.enable("io_object_mu", default_set=False, persistent=False)
    root, nodes = load()
    span = clip_frames()
    print("CLIP frames", span, "mesh nodes", len(nodes))
    if "check" in jobs:
        check(nodes, span)
        jobs.remove("check")
    if not jobs:
        return
    baked = M.textured("alr25_baked", X.STAGE / f"{X.STEMS[0]}.png", normal=X.STAGE / f"{X.NRM}.png")
    for o in nodes.values():
        o.data.materials.clear()
        o.data.materials.append(baked)
    P1.materials()
    g = P1.references()
    for o in [*g.pop("tank"), *g.pop("mounts"), *g.pop("side"), *g.pop("skipper")]:
        bpy.data.objects.remove(o)
    goto(span, 0.0)
    white = M.textured("restock_white", X.HERE / "ref" / "restock-fuel-tank-25-2.png")
    tank = P2.GD / "ReStock/Assets/FuelTank/restock-fueltank-25-3.mu"
    r1, g["xtank"] = P2.live(tank, white, "25TankSmallWhite")
    P2.place(r1, g["xtank"], (0, 0), K.Z_TOP)
    r2, g["xtank2"] = P2.live(tank, white, "25TankSmallWhite")
    P2.place(r2, g["xtank2"], (2.55, 2.15), P1.SOLE)
    legs = M.textured("restock_legs", P2.REF / "restock-legs-1.png", normal=P2.REF / "restock-legs-1-n-rgb.png")
    r3, g["lt2"] = P2.live(P2.GD / "ReStock/Assets/Ground/restock-leg-3.mu", legs, scale=1.25)
    P2.place(r3, g["lt2"], (2.95, 2.15), P1.SOLE, 200)
    cam, lights = P1.studio(draft)
    lights["under"].hide_render = True
    sc = bpy.context.scene
    sc.render.resolution_percentage = 50 if draft else 100
    for job in jobs:
        t, loc, tgt, lens, res, shown, hidden = VIEWS[job]
        goto(span, t)
        for name, obs in g.items():
            for o in obs:
                o.hide_render = name not in shown
        for (top, _), o in nodes.items():
            o.hide_render = top not in SHOWN or top in hidden
        P1.aim(cam, loc, tgt, lens)
        if job in ("r4a", "r4b"):
            bpy.data.objects["cam_fill"].data.energy *= 2.0
        sc.render.resolution_x, sc.render.resolution_y = res
        sc.cycles.samples = 8 if draft else 40
        sc.render.filepath = str(OUT / f"{job}.png")
        bpy.ops.render.render(write_still=True)
    del root


if __name__ == "__main__":
    main(sys.argv[sys.argv.index("--") + 1:])
