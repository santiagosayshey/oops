"""Phase 1 studio renders.  blender -t 3 --background --python-exit-code 1 --python render_phase1.py -- <job> [...]

Jobs: view names from VIEWS, or `gif:<start>:<stop>` for a slice of the unique GIF frames.  `--draft` = fast framing check.
"""
from __future__ import annotations

import math
from pathlib import Path
import sys

import bpy
from mathutils import Matrix, Vector

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import kinematics as K  # noqa: E402
from builder import Rig  # noqa: E402

OUT = HERE / "out" / "raw"
SOLE = K.pose(1.0)["ankle"][1] - K.ANKLE_H

# name: (sRGB 0-255, metallic, roughness)
PALETTE = {
    "ceramic": ((193, 194, 192), 0.0, 0.62), "gunmetal": ((96, 101, 108), 0.35, 0.50), "dark": ((47, 50, 55), 0.0, 0.75),
    "rubber": ((36, 37, 40), 0.0, 0.88), "chrome": ((178, 181, 186), 0.92, 0.24), "band": ((126, 130, 135), 0.25, 0.55),
    "pin": ((142, 145, 149), 0.65, 0.38), "pocket": ((70, 74, 80), 0.25, 0.60), "engine": ((58, 57, 56), 0.55, 0.42), "engine_in": ((30, 29, 28), 0.1, 0.8),
    "ref": ((168, 171, 175), 0.0, 0.70), "ground": ((196, 199, 204), 0.0, 0.85),
}
CALLOUT = {"c2": (0.02, 0.55, 0.95), "c3": (0.95, 0.42, 0.02), "c4": (0.12, 0.75, 0.18), "warn": (0.95, 0.12, 0.03), "ink": (0.01, 0.01, 0.012)}


def lin(c):
    c /= 255
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def materials():
    for name, (rgb, metal, rough) in PALETTE.items():
        m = bpy.data.materials.get(name) or bpy.data.materials.new(name)
        m.use_nodes = True
        b = m.node_tree.nodes["Principled BSDF"]
        b.inputs["Base Color"].default_value = (*[lin(c) for c in rgb], 1)
        b.inputs["Metallic"].default_value, b.inputs["Roughness"].default_value = metal, rough
        b.inputs["Specular IOR Level"].default_value = 0.4
    for name, rgb in CALLOUT.items():
        m = bpy.data.materials.new(name)
        m.use_nodes = True
        nt = m.node_tree
        nt.nodes.clear()
        e, o = nt.nodes.new("ShaderNodeEmission"), nt.nodes.new("ShaderNodeOutputMaterial")
        e.inputs["Color"].default_value, e.inputs["Strength"].default_value = (*rgb, 1), 1.0 if name == "ink" else 1.6
        nt.links.new(e.outputs[0], o.inputs[0])


def obj(name, verts, faces, mat, smooth=True, mats=None):
    me = bpy.data.meshes.new(name)
    me.from_pydata(verts, [], faces)
    for m in mat if isinstance(mat, (list, tuple)) else [mat]:
        me.materials.append(bpy.data.materials[m])
    for i, p in enumerate(me.polygons):
        p.use_smooth = smooth
        if mats:
            p.material_index = mats[i]
    ob = bpy.data.objects.new(name, me)
    bpy.context.scene.collection.objects.link(ob)
    if smooth:
        s = ob.modifiers.new("split", "EDGE_SPLIT")
        s.split_angle = math.radians(34)
    return ob


def revolve(name, prof, mat, seg=64, at=(0, 0, 0), mats=None):
    v = [(at[0] + r * math.cos(2 * math.pi * i / seg), at[1] + r * math.sin(2 * math.pi * i / seg), at[2] + z) for r, z in prof for i in range(seg)]
    f = [(j * seg + i, j * seg + (i + 1) % seg, (j + 1) * seg + (i + 1) % seg, (j + 1) * seg + i) for j in range(len(prof) - 1) for i in range(seg)]
    return obj(name, v, f, mat, mats=[m for m in mats for _ in range(seg)] if mats else None)


def torus(name, r, tube, mat, at):
    return revolve(name, [(r + tube * math.cos(a * math.pi / 4), tube * math.sin(a * math.pi / 4)) for a in range(9)], mat, 72, at)


def bar(name, p0, p1, w, mat):
    lo, hi = Vector(p0) - Vector((w, w, w)), Vector(p1) + Vector((w, w, w))
    v = [(x, y, z) for x in (lo.x, hi.x) for y in (lo.y, hi.y) for z in (lo.z, hi.z)]
    return obj(name, v, [(0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1), (2, 3, 7, 6), (0, 2, 6, 4), (1, 5, 7, 3)], mat, False)


def text(name, body, loc, size, rot, mat="ink", align="LEFT"):
    cu = bpy.data.curves.new(name, "FONT")
    cu.body, cu.size, cu.align_x, cu.align_y = body, size, align, "CENTER"
    cu.materials.append(bpy.data.materials[mat])
    ob = bpy.data.objects.new(name, cu)
    ob.location, ob.rotation_euler = loc, rot
    bpy.context.scene.collection.objects.link(ob)
    return ob


def references():
    g = {"tank": [], "engine": [], "skipper": [], "ground": [], "side": [], "mounts": []}
    prof = [(1.10, 1.003), (1.247, 1.003), (1.247, 1.060), (1.238, 1.064), (1.238, 2.30), (1.247, 2.304), (1.247, 2.38), (0.0, 2.38)]
    g["tank"].append(revolve("ref_tank", prof, ["ref", "band"], 96, mats=[1, 1, 1, 0, 1, 1, 1]))
    # representative Poodle-class twin-bell engine, 1.50 m below the aft rim
    e = [revolve("eng_plate", [(0.0, -0.996), (0.56, -0.996), (0.56, -1.045), (0.42, -1.075), (0.0, -1.075)], "engine")]
    for s in (1, -1):
        at = (0, s * 0.33, 0)
        bell = [(0.0, -1.06), (0.13, -1.06), (0.15, -1.10), (0.15, -1.30), (0.17, -1.33), (0.17, -1.40), (0.105, -1.52), (0.100, -1.58),
                (0.150, -1.74), (0.160, -1.735), (0.166, -1.76), (0.212, -1.97), (0.224, -1.965), (0.230, -1.99), (0.262, -2.22), (0.274, -2.215),
                (0.278, -2.24), (0.296, -2.47), (0.308, -2.47), (0.308, -2.50), (0.290, -2.50), (0.245, -2.18), (0.095, -1.58), (0.0, -1.55)]
        e.append(revolve("eng_bell", bell, ["engine", "engine_in"], 48, at, [0] * 20 + [1] * 3))
        e.append(torus("eng_manifold", 0.205, 0.022, "engine", (at[0], at[1], -1.80)))
        for a in range(4):
            q = math.pi / 4 + a * math.pi / 2
            x, y = 0.165 * math.cos(q), at[1] + 0.165 * math.sin(q)
            e.append(revolve("eng_feed", [(0.016, -1.10), (0.016, -1.80)], "engine", 10, (x * 1.06, at[1] + (y - at[1]) * 1.06, 0)))
    g["engine"] = e
    g["skipper"].append(torus("skipper", 0.62, 0.008, "warn", (0, 0, K.Z_BOT - K.SKIPPER_DROP)))
    s = 60.0
    g["ground"].append(obj("ground", [(-s, -s, SOLE), (s, -s, SOLE), (s, s, SOLE), (-s, s, SOLE)], [(0, 1, 2, 3)], "ground", False))
    # side-elevation datum lines + labels (camera looks along +Y)
    rot = (math.pi / 2, 0, 0)
    for z, label, m, lx, dz in ((K.Z_BOT, "Z -1.000 aft rim", "warn", -3.45, 0.085), (K.Z_BOT - 1.5, "Z -2.500 Poodle", "ink", 0.45, 0.085),
                                (K.Z_BOT - K.SKIPPER_DROP, "Z -2.945 Skipper", "warn", 0.80, 0.085), (SOLE, f"Z {SOLE:.3f} sole", "ink", -3.45, -0.095)):
        g["side"].append(bar("datum", (-3.6, -4.0, z), (3.6, -4.0, z), 0.004, m))
        g["side"].append(text("lbl", label, (lx, -4.02, z + dz), 0.125, rot, m))
    # 2x / 3x / 4x mount-pattern overlay seen from below
    for n, c in ((2, "c2"), (3, "c3"), (4, "c4")):
        dia = K.MOUNTS[n][2]
        for i, (x, y) in enumerate(K.mount_nodes(n)):
            z = -1.03 - 0.02 * n
            g["mounts"].append(torus("mount", dia / 2, 0.0075, c, (x, y, z)))
            g["mounts"].append(torus("node", 0.030, 0.012, c, (x, y, z)))
            g["mounts"].append(text("mount_lbl", f"{n}x-{i + 1}", (x, y - 0.10, z - 0.01), 0.12, (math.pi, 0, 0), c, "CENTER"))
    g["mounts"].append(torus("node1", 0.045, 0.014, "ceramic", (0, 0, -1.02)))
    return g


def studio(draft):
    sc = bpy.context.scene
    sc.render.engine = "CYCLES"
    sc.cycles.device = "CPU"
    sc.render.threads_mode, sc.render.threads = "FIXED", 3
    sc.cycles.use_denoising, sc.cycles.denoiser = True, "OPENIMAGEDENOISE"
    sc.cycles.max_bounces, sc.cycles.diffuse_bounces, sc.cycles.glossy_bounces = 4, 3, 2
    sc.cycles.use_adaptive_sampling, sc.cycles.adaptive_threshold = True, 0.05
    sc.cycles.caustics_reflective = sc.cycles.caustics_refractive = False
    sc.render.use_persistent_data = True
    sc.view_settings.view_transform = "AgX"
    sc.view_settings.look = "AgX - Medium High Contrast"
    sc.view_settings.exposure = -0.50
    sc.render.image_settings.file_format = "PNG"
    sc.render.image_settings.compression = 15
    w = bpy.data.worlds.new("w")
    sc.world = w
    w.use_nodes = True
    w.node_tree.nodes["Background"].inputs[0].default_value = (0.80, 0.84, 0.90, 1)
    w.node_tree.nodes["Background"].inputs[1].default_value = 0.85
    lights = {}
    for name, loc, size, power in (("key", (6, -8, 6.5), 4.0, 1250), ("fill", (-8, -5, 1.5), 5.0, 420), ("rim", (-3, 8, 5), 4.0, 700), ("under", (1.0, -2.0, -9.0), 6.0, 900), ("cam_fill", (0, 0, 0), 1.6, 130)):
        li = bpy.data.lights.new(name, "AREA")
        li.size, li.energy = size, power
        ob = bpy.data.objects.new(name, li)
        ob.location = loc
        ob.rotation_euler = (Vector((0, 0, -0.8)) - Vector(loc)).to_track_quat("-Z", "Y").to_euler()
        sc.collection.objects.link(ob)
        lights[name] = ob
    cam = bpy.data.objects.new("cam", bpy.data.cameras.new("cam"))
    sc.collection.objects.link(cam)
    sc.camera = cam
    return cam, lights


def polar(r, az, z):
    return (r * math.cos(math.radians(az)), r * math.sin(math.radians(az)), z)


# name: t, camera, target, lens mm | ('ortho', scale), (w, h), shown groups, hidden leg azimuths
HERO = ("tank", "engine", "skipper", "ground")
W, H = 960, 660
VIEWS = {
    "p1": (1.0, polar(11.5, -52, 0.6), (0, 0, -1.14), 53, (W, H), HERO, ()),
    "p2": (1.0, (0, -12, -1.05), (0, 0, -1.05), ("ortho", 6.6), (W, H), ("tank", "engine", "side", "skipper"), (270,)),
    "p3": (0.6, (0.62, -2.15, -2.85), (1.42, 0, -1.22), 27, (W, H), ("tank", "engine", "ground"), (270,)),
    "p4": (0.0, polar(10.0, -52, 0.7), (0, 0, -0.72), 60, (W, H), HERO, ()),
    "p5": (0.0, (0, -12, -1.05), (0, 0, -1.05), ("ortho", 6.6), (W, H), ("tank", "engine", "side", "skipper"), ()),
    "p6": (1.0, (0, 0, -12), (0, 0, 0), ("ortho", 6.2), (W, H), ("mounts",), ()),
    "c1": (1.0, (3.95, -1.55, -2.25), (2.50, 0, -2.80), 50, (W, H), ("ground",), ()),
    "c2": (0.0, (3.15, -1.45, -1.25), (1.28, 0, -0.78), 50, (W, H), ("tank", "engine"), ()),
    "c3": (1.0, (3.35, 3.05, -2.10), (1.62, 0, -1.10), 56, (W, H), ("tank", "ground"), (90,)),
    "c4a": (0.6, (1.05, 1.35, -2.55), (1.60, 0, -1.15), 36, (W // 2 - 4, H), ("tank", "ground"), (90,)),
    "c4b": (0.0, (4.7, -2.3, 0.55), (1.22, 0, -0.05), 42, (W // 2 - 4, H), ("tank",), ()),
}
GIF_T = [1.0 - 0.4 * i / 10 for i in range(11)] + [0.6 - 0.6 * i / 17 for i in range(1, 18)]


def aim(cam, loc, tgt, lens):
    cam.location = loc
    d = Vector(tgt) - Vector(loc)
    if abs(d.normalized().z) > 0.999:
        cam.matrix_world = Matrix.Translation(loc) @ Matrix.Rotation(math.pi, 4, "X")
    else:
        cam.rotation_euler = d.to_track_quat("-Z", "Y").to_euler()
    if isinstance(lens, tuple):
        cam.data.type, cam.data.ortho_scale = "ORTHO", lens[1]
    else:
        cam.data.type, cam.data.lens = "PERSP", lens
    fill = bpy.data.objects["cam_fill"]
    fill.location = Vector(loc) + Vector((0, 0, 0.5))
    fill.rotation_euler = (Vector(tgt) - fill.location).to_track_quat("-Z", "Y").to_euler()
    fill.data.energy = 5.5 * min(max(d.length, 3.8), 9.0) ** 2


def show(groups, rig, shown, hidden):
    for name, obs in groups.items():
        for o in obs:
            o.hide_render = name not in shown
    for az, objs in rig.legs:
        for obs in objs.values():
            for o in obs:
                o.hide_render = round(math.degrees(az)) in hidden


def main(jobs):
    draft = "--draft" in jobs
    jobs = [j for j in jobs if not j.startswith("--")]
    bpy.ops.wm.read_factory_settings(use_empty=True)
    OUT.mkdir(parents=True, exist_ok=True)
    sc = bpy.context.scene
    rig = Rig()
    materials()
    groups = references()
    cam, lights = studio(draft)
    sc.render.resolution_percentage = 50 if draft else 100
    for job in jobs:
        if job.startswith("gif"):
            _, a, b = job.split(":")
            show(groups, rig, HERO, ())
            lights["under"].hide_render = True
            aim(cam, polar(12.0, -66, -2.25), (0.15, 0, -1.24), 59)
            sc.render.resolution_x, sc.render.resolution_y, sc.cycles.samples = 640, 480, 6 if draft else 16
            for i in range(int(a), min(int(b), len(GIF_T))):
                rig.pose(GIF_T[i])
                sc.render.filepath = str(OUT / f"gif_{i:02d}.png")
                bpy.ops.render.render(write_still=True)
            continue
        t, loc, tgt, lens, res, shown, hidden = VIEWS[job]
        show(groups, rig, shown, hidden)
        lights["under"].hide_render = "ground" in shown
        rig.pose(t)
        aim(cam, loc, tgt, lens)
        sc.render.resolution_x, sc.render.resolution_y = res
        sc.cycles.samples = 8 if draft else 24
        sc.render.filepath = str(OUT / f"{job}.png")
        bpy.ops.render.render(write_still=True)


if __name__ == "__main__":
    main(sys.argv[sys.argv.index("--") + 1:])
