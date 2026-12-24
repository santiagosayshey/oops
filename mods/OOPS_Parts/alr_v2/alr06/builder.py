"""ALR-06 Phase 1 blockout: assembly, mesh-level BVH clearance, studio renders, sheets, GIF.

blender -t 3 --background --python-exit-code 1 --python builder.py -- [stage ...]
Stages: check overview closeups anim compose (default: all, in that order).
shot:NAME limits a stage to the named stills; anim0 / anim1 render the even / odd GIF frames, for two parallel processes.
"""

from __future__ import annotations

import json
import math
import shutil
import subprocess
import sys
from pathlib import Path

import bpy
from mathutils import Matrix, Vector
from mathutils.bvhtree import BVHTree

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import actuator  # noqa: E402
import collar  # noqa: E402
import footpad  # noqa: E402
import kinematics as K  # noqa: E402
import primary_leg  # noqa: E402
from meshkit import lathe  # noqa: E402

OUT = HERE / "out"
WORK = OUT / "_work"
FFMPEG = "/usr/bin/ffmpeg"
BACKDROP = "0xb9bdc2"
FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
SPLIT_DEG = 34.0
PARTS = collar.parts() + primary_leg.parts() + actuator.parts() + footpad.parts()

# name: (linear RGB, metallic, roughness)
MATERIALS = {
    "gunmetal": ((0.120, 0.126, 0.138), 0.45, 0.42),
    "sleeve": ((0.155, 0.156, 0.162), 0.55, 0.40),
    "titanium": ((0.250, 0.238, 0.222), 0.70, 0.36),
    "charcoal": ((0.018, 0.019, 0.021), 0.0, 0.85),
    "pin": ((0.045, 0.047, 0.052), 0.55, 0.40),
    "tank": ((0.560, 0.565, 0.555), 0.0, 0.55),
    "seam": ((0.120, 0.122, 0.125), 0.0, 0.60),
    "bell": ((0.040, 0.041, 0.045), 0.70, 0.38),
    "studio": ((0.560, 0.570, 0.585), 0.0, 0.90),
}


CLAY = {
    **dict.fromkeys(("pad", "clevis_lug", "clevis_head", "fork", "tube", "dish", "gland"), "gunmetal"),
    **dict.fromkeys(("accent", "rod", "heim", "ball"), "titanium"),
    **dict.fromkeys(("bolt", "seat"), "pin"),
    "sole": "charcoal",
}


# --- scene ------------------------------------------------------------------------------
def material(role):
    name = CLAY.get(role, role)
    mat = bpy.data.materials.get(name)
    if mat:
        return mat
    rgb, metal, rough = MATERIALS[name]
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    bsdf = mat.node_tree.nodes["Principled BSDF"]
    bsdf.inputs["Base Color"].default_value = (*rgb, 1.0)
    bsdf.inputs["Metallic"].default_value = metal
    bsdf.inputs["Roughness"].default_value = rough
    bsdf.inputs["Specular IOR Level"].default_value = 0.4
    return mat


def mesh_from(name, chunks, split=True, shader=material):
    """One mesh from [(role or per-face roles, verts, faces, soft)]; hard edges marked at SPLIT_DEG."""
    verts, faces, idx, soft, slots = [], [], [], set(), []
    for mat, v, f, s, *_ in chunks:
        roles = [mat] * len(f) if isinstance(mat, str) else mat
        slots += [r for r in dict.fromkeys(roles) if r not in slots]
        base = len(verts)
        verts += v
        faces += [tuple(i + base for i in face) for face in f]
        idx += [slots.index(r) for r in roles]
        soft |= {frozenset(i + base for i in e) for e in s}
    me = bpy.data.meshes.new(name)
    me.from_pydata(verts, [], faces)
    for m in slots:
        me.materials.append(shader(m))
    me["roles"] = slots
    me.polygons.foreach_set("material_index", idx)
    me.polygons.foreach_set("use_smooth", [True] * len(faces))
    import bmesh

    bm = bmesh.new()
    bm.from_mesh(me)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.normal_update()
    lim = math.radians(SPLIT_DEG)
    for e in bm.edges:
        hard = len(e.link_faces) == 2 and e.calc_face_angle(0.0) > lim
        e.smooth = not (split and hard and frozenset(v.index for v in e.verts) not in soft)
    bm.to_mesh(me)
    bm.free()
    return me


def add_object(name, me, parent=None):
    ob = bpy.data.objects.new(name, me)
    bpy.context.scene.collection.objects.link(ob)
    ob.parent = parent
    if me:
        mod = ob.modifiers.new("EdgeSplit", "EDGE_SPLIT")
        mod.use_edge_angle = False  # flat facets of low-segment lathes stay smooth
        mod.use_edge_sharp = True
    return ob


def build_reference():
    """0.625 m probe tank and 48-7S 'Spark' silhouette (reference only, not exported)."""
    r, top = K.R_TANK, K.TANK_TOP
    seam = top - 0.075
    body = [(0, 0), (r - 0.004, 0), (r, 0.004), (r, seam - 0.002)]
    groove = [(r, seam - 0.002), (r - 0.003, seam - 0.0015), (r - 0.003, seam + 0.0015), (r, seam + 0.002)]
    dome = [(r, seam + 0.002)]
    for i in range(1, 13):
        a = math.radians(90 * i / 12)
        dome.append((r * math.cos(a) ** 0.55 if i < 12 else 0, seam + 0.002 + 0.073 * math.sin(a)))
    add_object(
        "RefTank",
        mesh_from("RefTank", [("tank", *lathe(body, 128)), ("seam", *lathe(groove, 128)), ("tank", *lathe(dome, 128))]),
    )
    z = K.SPARK_Z
    bell = [(0.036, -0.165), (0.030, -0.182), (0.040, -0.205), (0.066, -0.245), (0.090, -0.292)]
    bell += [(0.108, -0.345), (0.118, z + 0.006), (0.121, z + 0.003), (0.121, z), (0.115, z)]
    bell += [(0.104, -0.345), (0.086, -0.292), (0.062, -0.245), (0.036, -0.205), (0.0, -0.186)]
    head = [(0, -0.0015), (0.150, -0.0015), (0.150, -0.016), (0.120, -0.024), (0.070, -0.030)]
    head += [(0.070, -0.100), (0.058, -0.112), (0.058, -0.150), (0.036, -0.166), (0, -0.166)]
    chunks = [("bell", *lathe(bell, 64)), ("pin", *lathe(head, 48))]
    for k in range(4):
        a = math.radians(45 + 90 * k)
        at = (0.090 * math.cos(a), 0.090 * math.sin(a), 0)
        tank = [(0, -0.034), (0.014, -0.038), (0.020, -0.050), (0.020, -0.088), (0.012, -0.102), (0, -0.105)]
        chunks.append(("sleeve", *lathe(tank, 20, origin=at)))
    add_object("RefSpark", mesh_from("RefSpark", chunks))


def build_legs(shader=material):
    """8 shared-mesh leg roots: Leg_xxx/{Lugs, UpperTube/InnerPiston, AnkleGimbal, Brace*}."""
    meshes = {
        g: mesh_from(g, [(p.roles, p.verts, p.faces, p.soft) for p in PARTS if p.group == g], shader=shader)
        for g in K.PART_GROUPS
    }
    root = add_object("ALR06_Model", None)
    legs = {}
    for az in K.LEG_AZIMUTHS:
        leg = add_object(f"Leg_{az:03d}", None, root)
        leg.rotation_euler.z = math.radians(az)
        obs = {}
        for g in K.PART_GROUPS:
            ob = add_object(f"{g}.{az:03d}", meshes[g], obs["UpperTube"] if g == "InnerPiston" else leg)
            ob.rotation_mode = "QUATERNION"
            obs[g] = ob
        legs[az] = obs
    return legs


def set_pose(legs, t):
    pose = K.pose(t)
    for obs in legs.values():
        for g, (o, _, q) in pose.items():
            if g == "InnerPiston":  # child of UpperTube: pure slide along local +Z
                obs[g].location = (0.0, 0.0, K.leg_length(t))
            else:
                obs[g].location, obs[g].rotation_quaternion = o, q


def show_legs(legs, count):
    for az, obs in legs.items():
        for ob in obs.values():
            ob.hide_render = az not in K.LEG_SETS[count]


def build_studio():
    scene = bpy.context.scene
    # Shadow-catching ground over a transparent film: every panel gets the same flat backdrop.
    disc = lathe([(6.0, 0), (0, 0)], 64)
    floor = add_object("Studio", mesh_from("Studio", [("studio", *disc)], split=False))
    floor.is_shadow_catcher = True
    rig = add_object("LightRig", None)
    # (position, target size, watts); rig +X points at the camera
    for name, pos, size, watts in (
        ("Key", (2.2, -2.0, 2.6), 1.6, 135),
        ("Fill", (2.4, 2.4, 0.9), 2.4, 55),
        ("Rim", (-2.4, 1.2, 2.2), 1.2, 85),
        ("Under", (1.6, -0.6, -2.4), 2.0, 0),
    ):
        data = bpy.data.lights.new(name, "AREA")
        data.size, data.energy = size, watts
        ob = bpy.data.objects.new(name, data)
        scene.collection.objects.link(ob)
        ob.parent, ob.location = rig, pos
        ob.rotation_euler = (-Vector(pos)).to_track_quat("-Z", "Y").to_euler()
    world = bpy.data.worlds.new("Studio")
    world.use_nodes = True
    world.node_tree.nodes["Background"].inputs[0].default_value = (0.80, 0.84, 0.90, 1)
    world.node_tree.nodes["Background"].inputs[1].default_value = 0.75
    scene.world = world
    cam = bpy.data.objects.new("Cam", bpy.data.cameras.new("Cam"))
    cam.data.clip_start = 0.01
    scene.collection.objects.link(cam)
    scene.camera = cam
    r = scene.render
    r.engine = "CYCLES"
    r.threads_mode, r.threads = "FIXED", 3
    r.image_settings.file_format = "PNG"
    r.image_settings.color_mode = "RGBA"
    r.film_transparent = True
    r.use_persistent_data = True
    c = scene.cycles
    c.device, c.max_bounces, c.use_denoising, c.denoiser = "CPU", 4, True, "OPENIMAGEDENOISE"
    scene.view_settings.view_transform = "AgX"
    scene.view_settings.exposure = -0.45
    return cam, rig, floor


class Studio:
    def __init__(self, only=()):
        self.only = only
        bpy.ops.wm.read_factory_settings(use_empty=True)
        build_reference()
        self.legs = build_legs()
        self.cam, self.rig, self.floor = build_studio()
        self.marks = {}

    def shot(self, name, t, res, target, az, el, dist, lens=60, legs=3, ortho=None, floor=None, spp=28, marks=()):
        """Render one still. ``marks`` = Z heights whose pixel rows are recorded (ortho only)."""
        if self.only and name not in self.only:
            return
        scene = bpy.context.scene
        set_pose(self.legs, t)
        show_legs(self.legs, legs)
        a, e = math.radians(az), math.radians(el)
        tgt = Vector(target)
        way = Vector((math.cos(a) * math.cos(e), math.sin(a) * math.cos(e), math.sin(e)))
        self.cam.location = tgt + way * dist
        self.cam.rotation_euler = (-way).to_track_quat("-Z", "Y").to_euler()
        self.cam.data.type = "ORTHO" if ortho else "PERSP"
        self.cam.data.lens = lens
        self.cam.data.ortho_scale = ortho or 1.0
        self.rig.rotation_euler.z = a
        self.floor.hide_render = floor is None
        self.floor.location.z = floor or 0.0
        bpy.data.lights["Under"].energy = 45 if floor is None else 0
        scene.render.resolution_x, scene.render.resolution_y = res
        scene.cycles.samples = spp
        scene.render.filepath = str(WORK / f"{name}.png")
        bpy.ops.render.render(write_still=True)
        if ortho:
            self.marks[name] = [round(res[1] / 2 - (z - target[2]) * res[0] / ortho) for z in marks]


# --- mesh-level clearance proof -----------------------------------------------------------

def mesh_check():
    """BVH overlap + vertex-to-surface distance between every pair of rigid groups."""
    worst, hits = {}, 0
    solid = [p for p in PARTS if not p.joint]
    for step in range(0, 41):
        t = step / 40
        pose, trees = K.pose(t), {}
        for g in K.PART_GROUPS:
            o, m, _ = pose[g]
            mat = Matrix.Translation(o) @ Matrix(m).to_4x4()
            verts, faces = [], []
            for p in solid:
                if p.group == g:
                    base = len(verts)
                    verts += [mat @ Vector(v) for v in p.verts]
                    faces += [tuple(i + base for i in f) for f in p.faces]
            trees[g] = (BVHTree.FromPolygons(verts, faces), verts)
        names = list(trees)
        for i, a in enumerate(names):
            for b in names[i + 1 :]:
                over = len(trees[a][0].overlap(trees[b][0]))
                if over:
                    hits += 1
                    print(f"OVERLAP {a} / {b} t={t:.3f} faces={over}")
                gap = min(
                    min(trees[y][0].find_nearest(v)[3] for v in trees[x][1]) for x, y in ((a, b), (b, a))
                )
                if gap < worst.get((a, b), (9, 0))[0]:
                    worst[(a, b)] = (gap, t)
    print(f"MESH CHECK: {hits} overlapping pair-samples over 41 poses")
    for (a, b), (gap, t) in sorted(worst.items(), key=lambda x: x[1]):
        if gap < 0.02:
            print(f"  {a:>14} / {b:<14} min {gap * 1000:6.2f} mm at t={t:.3f}")
    if hits:
        raise RuntimeError("mesh overlap")


# --- shot lists ---------------------------------------------------------------------------
EPS = 0.0006  # ground sits just under the sole so the two never z-fight
GROUND = K.sole_z(1.0) - EPS


def render_overview(s):
    big, mid, g = (640, 400), (640, 320), GROUND
    s.shot("ov_dep_hero", 1.0, big, (0, 0, 0.03), 191, 12, 3.9, floor=g)
    s.shot("ov_dep_side", 1.0, big, (0.10, 0, 0.07), -90, 0, 3.5, ortho=1.86, marks=(0, K.SPARK_Z, K.sole_z(1.0)))
    s.shot("ov_dep_under", 1.0, big, (0, 0, -0.06), 205, -33, 4.0)
    s.shot("ov_sto_hero", 0.0, mid, (0, 0, 0.11), 215, 13, 4.0, floor=g)
    s.shot("ov_sto_side", 0.0, mid, (0, 0, 0.11), -90, 0, 3.5, ortho=2.24, marks=(0, K.SPARK_Z))
    s.shot("ov_six_sto", 0.0, mid, (0, 0, 0.11), 215, 13, 4.0, legs=6, floor=g)
    s.shot("ov_seq_35", 0.35, mid, (0, 0, 0.04), 197, 11, 4.8, floor=g)
    s.shot("ov_seq_70", 0.70, mid, (0, 0, 0.04), 197, 11, 4.8, floor=g)
    s.shot("ov_six_dep", 1.0, mid, (0, 0, -0.05), 205, 18, 5.3, legs=6, floor=g)


def render_closeups(s):
    res, g = (800, 580), GROUND
    p, q = K.ankle(1.0), K.ankle(0.0)
    s.shot("cu_foot_dep", 1.0, res, (p[0] - 0.018, 0, p[2] + 0.014), -48, 24, 0.55, floor=g, spp=32)
    s.shot("cu_foot_sto", 0.0, res, (q[0] - 0.004, 0, q[2] - 0.024), -91, 0, 0.49, spp=32)
    s.shot("cu_foot_sto_in", 0.0, (280, 230), (q[0], 0, q[2] - 0.016), -48, 12, 0.50, spp=32)
    s.shot("cu_lug_dep", 1.0, res, (0.340, 0, 0.000), -32, 8, 0.70, floor=g, spp=32)
    s.shot("cu_lug_sto", 0.0, res, (0.328, 0, 0.055), -36, -1, 0.70, spp=32)


def anim_times():
    """36 unique samples 0 -> 100 %, hitting 70 % exactly."""
    return [0.7 * i / 24 for i in range(24)] + [0.7 + 0.3 * i / 11 for i in range(12)]


def render_anim(s, half):
    """Even or odd frames, so two processes can share the sequence."""
    for i, t in list(enumerate(anim_times()))[half::2]:
        s.shot(f"an_{i:02d}", t, (640, 480), (0, 0, -0.02), 203, 11, 4.2, floor=GROUND, spp=16)


# --- ffmpeg composition --------------------------------------------------------------------
def run(cmd):
    subprocess.run([str(c) for c in cmd], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)


_texts = []


def text(msg, x, y, size=16, color="white", box=None):
    path = WORK / f"txt_{len(_texts):03d}.txt"
    path.write_text(msg)
    _texts.append(path)
    tail = f":box=1:boxborderw=6:boxcolor={box}" if box else ""
    return f"drawtext=fontfile={FONT}:textfile={path}:expansion=none:fontsize={size}:fontcolor={color}:x={x}:y={y}{tail}"


def rule(x, y, w, color):
    return f"drawbox=x={x}:y={y}:w={w}:h=1:color={color}:t=fill"


def png_size(path):
    head = path.read_bytes()[16:24]
    return int.from_bytes(head[:4], "big"), int.from_bytes(head[4:], "big")


def sheet(path, size, title, panels, extra):
    """panels = [(image, x, y, label)]"""
    cmd = [FFMPEG, "-y", "-f", "lavfi", "-i", f"color=c=0x16191d:s={size[0]}x{size[1]}"]
    for img, *_ in panels:
        cmd += ["-i", WORK / f"{img}.png"]
    chain, last = [], "0:v"
    for i, (_, x, y, _) in enumerate(panels):
        w, h = png_size(WORK / f"{panels[i][0]}.png")
        chain.append(f"[{last}]drawbox=x={x}:y={y}:w={w}:h={h}:color={BACKDROP}:t=fill[b{i}]")
        frame = f"drawbox=x={x}:y={y}:w={w}:h={h}:color=0x16191d:t=1"
        chain.append(f"[b{i}][{i + 1}:v]overlay={x}:{y},{frame}[v{i}]")
        last = f"v{i}"
    draw = [text(title, 14, 11, 18)]
    draw += [text(label, x + 10, y + 11, 13, box="black@0.62") for _, x, y, label in panels]
    chain.append(f"[{last}]" + ",".join(draw + extra) + "[out]")
    run(cmd + ["-filter_complex", ";".join(chain), "-map", "[out]", "-frames:v", "1", path])


def compose(marks):
    y1, y2, y3 = 40, 440, 760
    panels = [
        ("ov_dep_hero", 0, y1, "DEPLOYED 100%  NOMINAL 46°"),
        ("ov_dep_side", 640, y1, "DEPLOYED 100%  SIDE PROFILE"),
        ("ov_dep_under", 1280, y1, "DEPLOYED 100%  UNDERSIDE / NOZZLE"),
        ("ov_sto_hero", 0, y2, "STOWED 0%"),
        ("ov_sto_side", 640, y2, "STOWED 0%  SIDE PROFILE"),
        ("ov_six_sto", 1280, y2, "6-LEG CHECK  STOWED 0%"),
        ("ov_seq_35", 0, y3, "35%  MID-SWING"),
        ("ov_seq_70", 640, y3, "70%  WIDE 60°"),
        ("ov_six_dep", 1280, y3, "6-LEG CHECK  DEPLOYED 100%"),
    ]
    sole = K.sole_z(1.0)
    extra = []
    names = ("STACK SEAM Z = 0", "SPARK Z = -0.400", f"SOLE Z = {sole:.3f}")
    for img, oy in (("ov_dep_side", y1), ("ov_sto_side", y2)):
        for k, (row, label) in enumerate(zip(marks[img], names, strict=False)):
            extra.append(rule(640, oy + row, 640, "0xc8401c"))
            dy = 7 if k == 2 else -17  # the sole label hangs below its line
            extra.append(text(label, 648, oy + row + dy, 10, "0xffb59a", "0x16191d"))
    gap = (K.SPARK_Z - sole) * 1000
    y = y1 + marks["ov_dep_side"][2] + 7
    extra.append(text(f"SPARK CLEARANCE {gap:.1f} mm", 840, y, 10, "0xffb59a", "0x16191d"))
    title = "ALR-06 'SURVEYOR'  0.625 m  PHASE 1 REV B  |  Spark bell reference  |  stance = leg angle from ground normal"
    sheet(OUT / "phase1_overview.png", (1920, 1080), title, panels, extra)

    cu = [
        ("cu_foot_dep", 0, 40, "FOOTPAD + BALL ANKLE  DEPLOYED 100%"),
        ("cu_foot_sto", 800, 40, f"FOOTPAD + BALL ANKLE  STOWED 0%  ({(K.A[0] - K.PAD_DROP - K.R_TANK) * 1000:.1f} mm sole-to-tank gap)"),
        ("cu_foot_sto_in", 1312, 382, "DISH TOP"),
        ("cu_lug_dep", 0, 620, "RIMLESS LUGS + HINGES  DEPLOYED 100%"),
        ("cu_lug_sto", 800, 620, "RIMLESS LUGS + V-BRACE FOLD  STOWED 0%"),
    ]
    extra = ["drawbox=x=1311:y=381:w=282:h=232:color=0x16191d:t=1"]
    sheet(OUT / "phase1_closeups.png", (1600, 1200), "ALR-06 'SURVEYOR'  PHASE 1 REV B CLOSE-UPS", cu, extra)


def phase_name(t):
    for at, name in ((0.0, "STOWED"), (0.7, "WIDE 60°"), (1.0, "NOMINAL 46°")):
        if abs(t - at) < 1e-6:
            return name
    return "SWING + TELESCOPE" if t < K.T_WIDE else "LANDING RANGE  SOLES LEVEL"


def compose_gif(prefix="an", out=OUT / "phase1_anim.gif", title="ALR-06 'SURVEYOR'  PHASE 1 REV B"):
    times = anim_times()
    for i, t in enumerate(times):
        vf = ["drawbox=x=0:y=0:w=640:h=34:color=0x16191d:t=fill", "drawbox=x=0:y=446:w=640:h=34:color=0x16191d:t=fill"]
        vf += [f"drawbox=x=0:y=446:w={max(1, round(640 * t))}:h=3:color=0xd9763a:t=fill"]
        vf += [text(title, 12, 10, 15), text(f"DEPLOY {round(t * 100)}%", 510, 10, 15)]
        vf += [text(phase_name(t), 12, 457, 14), text(f"{K.stance_deg(t):.0f}° from ground normal", 430, 457, 14)]
        base = ["-f", "lavfi", "-i", f"color=c={BACKDROP}:s=640x480", "-i", WORK / f"{prefix}_{i:02d}.png"]
        graph = "[0:v][1:v]overlay=0:0," + ",".join(vf)
        run([FFMPEG, "-y", *base, "-filter_complex", graph, "-frames:v", "1", WORK / f"cap_{i:02d}.png"])
    n = len(times)
    hold = {0: 8, n - 1: 10, 24: 3}
    order = [i for i in range(n - 1, -1, -1) for _ in range(hold.get(i, 1))]
    order += [i for i in range(1, n - 1) for _ in range(hold.get(i, 1))]
    for k, i in enumerate(order):
        shutil.copy(WORK / f"cap_{i:02d}.png", WORK / f"seq_{k:03d}.png")
    src = ["-framerate", "15", "-start_number", "0", "-i", WORK / "seq_%03d.png", "-frames:v", len(order)]
    run([FFMPEG, "-y", *src[:-2], "-vf", "palettegen=max_colors=200:stats_mode=full", "-update", "1", WORK / "pal.png"])
    run(
        [FFMPEG, "-y", *src[:-2], "-i", WORK / "pal.png", "-lavfi", "paletteuse=dither=sierra2_4a:diff_mode=rectangle"]
        + ["-frames:v", len(order), "-loop", "0", out]
    )


def main():
    argv = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
    only = [a[5:] for a in argv if a.startswith("shot:")]
    stages = argv or ["check", "overview", "closeups", "anim", "compose"]
    WORK.mkdir(parents=True, exist_ok=True)
    marks_file = WORK / "marks.json"
    if "check" in stages:
        mesh_check()
    if {"overview", "closeups", "anim", "anim0", "anim1"} & set(stages):
        s = Studio(only)
        if "overview" in stages:
            render_overview(s)
            old = json.loads(marks_file.read_text()) if marks_file.exists() else {}
            marks_file.write_text(json.dumps({**old, **s.marks}))
        if "closeups" in stages:
            render_closeups(s)
        for half in (0, 1):
            if {"anim", f"anim{half}"} & set(stages):
                render_anim(s, half)
    if "compose" in stages:
        compose(json.loads(marks_file.read_text()))
        if (WORK / "an_35.png").exists():
            compose_gif()


if __name__ == "__main__":
    main()
