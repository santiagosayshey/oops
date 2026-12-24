"""Phase 2 PBR parity renders.  blender -t 3 --background --python-exit-code 1 --python render_phase2.py -- [--draft] <job> ...

Jobs: names in VIEWS, `fin:<index>` (deployed + stowed pair of one finish), `gif:<start>:<stop>`.
"""
from __future__ import annotations

import math
from pathlib import Path
import sys

import addon_utils
import bpy
from mathutils import Matrix, Vector

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import kinematics as K  # noqa: E402
import materials_pbr as M  # noqa: E402
import render_phase1 as P1  # noqa: E402
from builder import Rig  # noqa: E402

OUT = HERE / "out" / "raw2"
GD = Path("/mnt/c/Program Files (x86)/Steam/steamapps/common/Kerbal Space Program/GameData")
REF = HERE.parent / "ref"
W, H = 960, 660
polar = P1.polar


def live(path, mat, keep=None, scale=1.0):
    """Import a live .mu read-only, zero its root offset, and shade it with its decoded atlas."""
    from io_object_mu.import_mu import import_mu
    coll = bpy.data.collections.new(path.stem)
    bpy.context.scene.collection.children.link(coll)
    root, _ = import_mu(coll, str(path), False, False)
    root.location = (0, 0, 0)
    family = [root, *root.children_recursive]
    acts = [o for o in family if o.animation_data]
    if acts:                                                  # freeze the live deploy clip at its last frame
        ends = [o.animation_data.action.frame_range[1] for o in acts if o.animation_data.action]
        ends += [st.frame_end for o in acts for tr in o.animation_data.nla_tracks for st in tr.strips]
        bpy.context.scene.frame_set(int(max(ends or [1])))
        frozen = [(o, o.matrix_basis.copy()) for o in acts]
        for o, m in frozen:
            o.animation_data_clear()
            o.matrix_basis = m
    root.scale = (scale,) * 3
    objs = []
    for o in family:
        base = o.name.split(".")[0].rstrip("\u2227")
        ok = o.type == "MESH" and "ollider" not in base.lower() and not base.startswith("Sky") and (keep is None or base == keep)
        o.hide_render = not ok
        if ok:
            objs.append(o)
            o.data.materials.clear()
            o.data.materials.append(mat)
    bpy.context.view_layer.update()
    return root, objs


def bounds(objs):
    pts = [o.matrix_world @ Vector(c) for o in objs for c in o.bound_box]
    return Vector([min(p[i] for p in pts) for i in range(3)]), Vector([max(p[i] for p in pts) for i in range(3)])


def place(root, objs, centre_xy, z_bottom, yaw=0.0):
    root.rotation_mode = "XYZ"
    root.rotation_euler = (0, 0, math.radians(yaw))
    bpy.context.view_layer.update()
    lo, hi = bounds(objs)
    root.location += Vector((centre_xy[0] - (lo.x + hi.x) / 2, centre_xy[1] - (lo.y + hi.y) / 2, z_bottom - lo.z))
    bpy.context.view_layer.update()


def references(jobs):
    g = P1.references()
    for o in g.pop("tank"):
        bpy.data.objects.remove(o)
    g.update({"xtank": [], "xtank2": [], "legs": [], "loose": []})
    addon_utils.enable("io_object_mu", default_set=False, persistent=False)
    white = M.textured("restock_white", HERE / "ref" / "restock-fuel-tank-25-2.png")
    tank_mu = GD / "ReStock/Assets/FuelTank/restock-fueltank-25-3.mu"
    root, objs = live(tank_mu, white, "25TankSmallWhite")
    lo, hi = bounds(objs)
    print("LIVE X200-16 size", [round(v, 4) for v in hi - lo])
    place(root, objs, (0, 0), K.Z_TOP)
    g["xtank"] = objs
    if {"q1", "q2"} & set(jobs):
        r2, o2 = live(tank_mu, white, "25TankSmallWhite")
        place(r2, o2, (2.55, 2.15), P1.SOLE)
        g["xtank2"] = o2
        legs = M.textured("restock_legs", REF / "restock-legs-1.png", normal=REF / "restock-legs-1-n-rgb.png")
        pod = M.textured("nf_pod", REF / "landinglegpod-1-rgb.png", smooth_scale=0.37, normal=REF / "landinglegpod-1-n-rgb.png")
        r3, o3 = live(GD / "ReStock/Assets/Ground/restock-leg-3.mu", legs, scale=1.25)
        r4, o4 = live(GD / "NearFutureSpacecraft/Parts/Utility/landingleg-pod/landingleg-pod-1.mu", pod)
        for n, o in (("LT-2", o3), ("NF pod", o4)):
            lo, hi = bounds(o)
            print("LIVE", n, [round(v, 3) for v in hi - lo], [o_.name for o_ in o][:4])
        place(r3, o3, (2.95, 2.15), P1.SOLE, 200)
        place(r4, o4, (3.95, 2.75), P1.SOLE, 120)
        g["legs"] = o3 + o4
    return g


HERO = ("xtank", "engine", "ground")
# name: t, camera, target, lens | ("ortho", width), size, shown groups, hidden leg azimuths
VIEWS = {
    "q1": (1.0, (polar(14.6, -50, 0.5)[0] + 1.0, polar(14.6, -50, 0.5)[1] + 0.84, 0.5), (1.0, 0.84, -0.85), 50, (W, H), (*HERO, "legs"), ()),
    "q2": (0.0, (polar(13.4, -50, 0.75)[0] + 0.95, polar(13.4, -50, 0.75)[1] + 0.8, 0.75), (0.95, 0.80, -0.60), 50, (W, H), (*HERO, "xtank2"), ()),
    "q3": (0.0, polar(4.6, -22, 1.35), (1.02, -0.42, 0.86), 52, (W, H), ("xtank",), ()),
    "q4": (1.0, (0, -12, -1.08), (0, 0, -1.08), ("ortho", 7.3), (W, H), ("xtank", "engine", "side", "skipper"), (270,)),
    "q5": (0.0, (0, -12, -1.08), (0, 0, -1.08), ("ortho", 7.3), (W, H), ("xtank", "engine", "side", "skipper"), ()),
    "q6": (1.0, None, None, ("under", 7.9), (W, H), ("mounts",), ()),
    "m1": (1.0, (4.20, -1.55, -2.38), (2.66, 0, -2.96), 50, (W, H), ("ground",), ()),
    "m2": (0.0, (4.05, -1.75, 0.0), (1.22, 0, -0.25), 46, (W, H), ("xtank",), ()),
    "m3a": (1.0, (2.75, 1.35, 1.00), (1.12, 0, -0.10), 42, (W // 2 - 4, H), ("xtank",), (90,)),
    "m3b": (1.0, (1.95, 4.30, -1.75), (1.80, 0, -1.43), 58, (W // 2 - 4, H), ("ground",), (90,)),
    "m4": (0.6, (0.62, -2.15, -2.85), (1.52, 0, -1.25), 27, (W, H), ("ground",), (270,)),
}


def shot(job, rig, groups, cam, lights, samples):
    sc = bpy.context.scene
    t, loc, tgt, lens, res, shown, hidden = VIEWS[job]
    P1.show(groups, rig, shown, hidden)
    lights["under"].hide_render = "ground" in shown
    rig.pose(t)
    fill = bpy.data.objects["cam_fill"]
    fill.hide_render = isinstance(lens, tuple)
    if isinstance(lens, tuple) and lens[0] == "under":       # straight up, legs on the diagonals, legend margin at left
        rot = Matrix.Rotation(math.radians(45), 4, "Z") @ Matrix.Rotation(math.pi, 4, "X")
        cam.matrix_world = rot @ Matrix.Translation((-0.75, 0.12, 12))
        cam.data.type, cam.data.ortho_scale = "ORTHO", lens[1]
    else:
        P1.aim(cam, loc, tgt, lens)
        if job in ("m3a", "m3b", "m4"):
            fill.data.energy *= 2.0
    sc.render.resolution_x, sc.render.resolution_y = res
    sc.cycles.samples = samples
    sc.render.filepath = str(OUT / f"{job}.png")
    bpy.ops.render.render(write_still=True)


def main(args):
    draft = "--draft" in args
    jobs = [a for a in args if not a.startswith("--")]
    bpy.ops.wm.read_factory_settings(use_empty=True)
    OUT.mkdir(parents=True, exist_ok=True)
    sc = bpy.context.scene
    rig = Rig(cull=True)
    P1.materials()
    M.apply(M.FINISHES[0])
    groups = references(jobs)
    for o in list(groups["mounts"]):                          # D4: markers only, all text lives in the sheet legend
        if o.name.startswith("mount_lbl"):
            groups["mounts"].remove(o)
            bpy.data.objects.remove(o)
    cam, lights = P1.studio(draft)
    sc.render.resolution_percentage = 50 if draft else 100
    n = 8 if draft else 36
    for job in jobs:
        if job.startswith("gif"):
            _, a, b = job.split(":")
            P1.show(groups, rig, (*HERO, "skipper"), ())
            lights["under"].hide_render = True
            P1.aim(cam, polar(12.8, -66, -2.35), (0.12, 0, -1.30), 58)
            sc.render.resolution_x, sc.render.resolution_y, sc.cycles.samples = 640, 480, 6 if draft else 16
            for i in range(int(a), min(int(b), len(P1.GIF_T))):
                rig.pose(P1.GIF_T[i])
                sc.render.filepath = str(OUT / f"gif_{i:02d}.png")
                bpy.ops.render.render(write_still=True)
        elif job.startswith("fin"):
            i = int(job.split(":")[1])
            M.apply(M.FINISHES[i])
            VIEWS[f"f{i}d"] = (1.0, polar(12.4, -50, 0.1), (0, 0, -1.16), 60, (640, 560), ("engine", "ground"), ())
            VIEWS[f"f{i}s"] = (0.0, polar(9.4, -36, 0.5), (0, 0, -0.50), 60, (640, 560), ("engine", "ground"), ())
            for k in "ds":
                shot(f"f{i}{k}", rig, groups, cam, lights, n)
            M.apply(M.FINISHES[0])
        else:
            shot(job, rig, groups, cam, lights, n)


if __name__ == "__main__":
    main(sys.argv[sys.argv.index("--") + 1:])
