"""ALR-37 'Intrepid' Phase 1 assembly, mesh audit and renders.

blender -b -t 3 --python-exit-code 1 --python builder.py -- [audit] [o0..o5 c0..c3 f0..f24] [compose]

No argument runs everything in sequence. Naming stills / frames renders only those, so the
work can be split over several processes and finished with one "compose" run.
"""
import math
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.dont_write_bytecode = True

import bpy  # noqa: E402
from bpy_extras.object_utils import world_to_camera_view  # noqa: E402
from mathutils import Vector  # noqa: E402
from mathutils.bvhtree import BVHTree  # noqa: E402

import actuator  # noqa: E402
import collar  # noqa: E402
import footpad  # noqa: E402
import kinematics as K  # noqa: E402
import meshutil as M  # noqa: E402
import mounts  # noqa: E402
import primary_leg  # noqa: E402

OUT = HERE / "out"
TMP = OUT / "_tmp"
FONT = "/usr/share/fonts/truetype/roboto/unhinted/RobotoTTF/Roboto-Medium.ttf"
MOVING = ("PrimaryLeg", "Pusher_Outer", "Pusher_Mid", "Pusher_Rod", "Footpad")
NAME = "ALR-37 'Intrepid' (3.75 m)"


# ------------------------------------------------------------------ scene
def _lin(c):
    c /= 255.0
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def material(name, rgb, rough, metal=0.0):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    b = m.node_tree.nodes["Principled BSDF"]
    col = tuple(_lin(c) for c in rgb) + (1.0,)
    b.inputs["Base Color"].default_value = col
    b.inputs["Roughness"].default_value = rough
    b.inputs["Metallic"].default_value = metal
    m.diffuse_color = col
    return m


def make_materials():
    """Flat Phase 1 blockout palette; Phase 2 swaps in materials_pbr.make()."""
    white, slate = ((208, 207, 201), 0.62), ((86, 88, 92), 0.50, 0.35)
    spec = {
        "skin": white, "beam": white, "beam_web": ((172, 171, 166), 0.70), "bezel": ((140, 142, 144), 0.70),
        "collar": slate, "yoke": slate, "barrel": slate, "tongue": slate, "foot": slate,
        "midstage": ((116, 119, 124), 0.42, 0.55), "foot_boss": ((116, 119, 124), 0.42, 0.55),
        "rod": ((188, 191, 196), 0.24, 0.90), "pin": ((142, 146, 152), 0.36, 0.60), "bolt": ((142, 146, 152), 0.36, 0.60),
        "spine": ((56, 59, 64), 0.72), "hose": ((56, 59, 64), 0.72),
        "recess": ((78, 80, 84), 0.75), "foot_recess": ((78, 80, 84), 0.75),
        "sole": ((43, 45, 48), 0.85), "wiper": ((43, 45, 48), 0.85),
        "engine": ((70, 70, 74), 0.42, 0.60), "ground": ((196, 199, 204), 0.90), "bay_rim": ((152, 154, 158), 0.45, 0.60),
    }
    for s in {s for _, slots in mounts.PIECES.values() for s in slots}:
        spec[s] = ((52, 54, 57), 0.8) if s in ("bay_tps", "bay_cup_s", "bay_cup_l", "bay_cap", "bay_dome") else ((86, 88, 92), 0.5) if s in ("bay_gun", "bay_line") else ((152, 154, 158), 0.45, 0.6)
    return {k: material(k, *v) for k, v in spec.items()}


def collection(name):
    c = bpy.data.collections.new(name)
    bpy.context.scene.collection.children.link(c)
    return c


def build_engines(mats, coll):
    """5x Vector-class 1.25 m cluster, hung from the cup lips."""
    ro, n = K.VECTOR_OD / 2.0, K.VECTOR_LEN
    dz = K.Z_ENGINE
    prof = [(0, 0.050), (0.240, 0.050), (0.240, 0.020), (0.200, 0.010), (0.200, -0.300), (0.165, -0.380),
            (0.150, -0.470), (0.200, -0.560), (0.290, -0.700), (0.375, -0.880), (0.402, -0.950),
            (0.424, -0.955), (0.424, -0.990), (0.418, -1.000), (0.480, -1.200), (0.527, -1.400),
            (0.548, -1.520), (ro, -1.530), (ro, -n), (ro - 0.020, -n), (0.500, -1.380), (0.350, -0.900), (0, -0.60)]
    for i, (x, y) in enumerate(K.ENGINE_MOUNTS["5x"]["nodes"]):
        bm = M.new_bm()
        M.revolve(bm, [(r, z + dz) for r, z in prof], 32, x=x, y=y)
        M.to_object(f"RefEngine_{i}", bm, mats["engine"], coll)


def attach(ob, parent, coll):
    ob.parent = parent
    if ob.name not in coll.objects:
        coll.objects.link(ob)
    return ob


def build(make_mats=make_materials):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    mats = make_mats()
    hull, legs, ref = collection("Hull"), collection("Legs"), collection("Reference")

    shells = {n: collar.build_tank_shell(n, mats, hull) for n in K.LEG_LAYOUTS}
    collars = {n: collar.build_collar(n, mats, hull) for n in K.LEG_LAYOUTS}
    ribs = {n: collar.build_collar_ribs(n, mats, hull) for n in K.LEG_LAYOUTS}
    mounts.build_scene("5x", mats, hull)
    z0, z1 = K.H_TANK + 0.006, K.H_TANK + K.H_REF_UPPER
    bm = M.new_bm()
    M.revolve(bm, [(0, z0 - 0.003), (K.R - 0.012, z0 - 0.003), (K.R - 0.012, z0 + 0.010), (K.R - 0.004, z0),
                   (K.R, z0 + 0.004), (K.R, z1), (0, z1)], 64)
    M.to_object("RefUpperTank", bm, mats["skin"], ref)
    build_engines(mats, ref)

    yoke, hpin = collar.build_lower_yoke(mats, legs)
    trun, tpin = collar.build_upper_trunnion(mats, legs)
    proto = {
        "static": [yoke, hpin, trun, tpin],
        "PrimaryLeg": primary_leg.build(mats, legs),
        "Pusher_Outer": actuator.build_outer(mats, legs),
        "Pusher_Mid": actuator.build_mid(mats, legs),
        "Pusher_Rod": actuator.build_rod(mats, legs),
        "Footpad": footpad.build(mats, legs),
    }
    rigs = {}
    for az in K.AZIMUTHS:
        root = bpy.data.objects.new(f"Leg_{az:03d}", None)
        legs.objects.link(root)
        root.rotation_euler.z = math.radians(az)
        rig = {"root": root, "all": [root]}

        def inst(src, parent, first=az == K.AZIMUTHS[0]):
            ob = src if first else src.copy()
            attach(ob, parent, legs)
            rig["all"].append(ob)
            return ob
        for ob in proto["static"]:
            inst(ob, root)
        for key in MOVING:
            piv = bpy.data.objects.new(f"{key}_Pivot_{az:03d}", None)
            legs.objects.link(piv)
            piv.parent = root
            rig["all"].append(piv)
            rig[key] = piv
            rig[key + "_parts"] = [inst(ob, piv) for ob in proto[key]]
        rigs[az] = rig
    world = {"rigs": rigs, "shells": shells, "collars": collars, "ribs": ribs, "mats": mats, "ref": ref, "hull": hull}
    set_leg_count(world, K.DEFAULT_LEGS)
    set_pose(world, 1.0)
    return world


def set_leg_count(world, n):
    for az, rig in world["rigs"].items():
        off = az not in K.LEG_LAYOUTS[n]
        for ob in rig["all"]:
            ob.hide_render = ob.hide_viewport = off
    for group in ("shells", "collars", "ribs"):
        for k, ob in world[group].items():
            ob.hide_render = ob.hide_viewport = k != n


def _place(ob, pose):
    ob.location = (pose[0], 0.0, pose[1])
    ob.rotation_euler = (0.0, math.radians(pose[2]), 0.0)


def set_pose(world, t):
    p = K.solve_pose(t)
    for rig in world["rigs"].values():
        for key in MOVING:
            _place(rig[key], p[key])
    bpy.context.view_layer.update()


# ------------------------------------------------------------------ real-mesh audit
def _tris(ob, dg):
    ev = ob.evaluated_get(dg)
    me = ev.to_mesh()
    me.calc_loop_triangles()
    mw = ob.matrix_world
    vs = [mw @ v.co for v in me.vertices]
    ts = [tuple(t.vertices) for t in me.loop_triangles]
    ev.to_mesh_clear()
    return vs, ts


def coplanar_pairs(geo):
    """Overlapping parallel triangles from different faces lying within 0.3 mm of one plane."""
    buckets = {}
    for name, (vs, ts) in geo.items():
        for t in ts:
            a, b, c = (vs[i] for i in t)
            n = (b - a).cross(c - a)
            if n.length < 2e-6:
                continue
            n.normalize()
            lead = max(range(3), key=lambda i: abs(n[i]))
            if n[lead] < 0:
                n = -n
            key = (round(n.x, 2), round(n.y, 2), round(n.z, 2), round(n.dot(a) / 0.001))
            buckets.setdefault(key, []).append((name, n, a, b, c))
    hits = {}

    def within(p, t):
        _, n, a, b, c = t
        if abs((p - a).dot(n)) > 3e-4:
            return False
        s = [(v - u).cross(p - u).dot(n) for u, v in ((a, b), (b, c), (c, a))]
        return min(s) > 1e-7 or max(s) < -1e-7
    for tris in buckets.values():
        for i, t in enumerate(tris):
            ct = (t[2] + t[3] + t[4]) / 3.0
            for u in tris[:i]:
                if within(ct, u) or within((u[2] + u[3] + u[4]) / 3.0, t):
                    k = tuple(sorted((t[0], u[0])))
                    hits[k] = hits.get(k, 0) + 1
    return hits


def audit(world, budget=None):
    """BVH intersection of every moving group vs everything else + coplanar face scan."""
    errors = []
    for n, ob in world["shells"].items():
        azs = set()
        for p in ob.data.polygons:
            if p.material_index == 1 and math.hypot(p.center.x, p.center.y) < K.R_POCKET_FLOOR + 0.02:
                azs.add(round(math.degrees(math.atan2(p.center.y, p.center.x))) % 360)
        ok = azs == set(K.LEG_LAYOUTS[n])
        rmax = max(math.hypot(v.co.x, v.co.y) for v in ob.data.vertices)
        print(f"TankShell_{n}x pockets at {sorted(azs)} ok={ok} r_max={rmax:.4f}")
        if not ok or rmax > K.R + 1e-5:
            errors.append(f"TankShell_{n}x")
    for n in K.LEG_LAYOUTS:
        set_leg_count(world, n)
        vis = [az for az, r in world["rigs"].items() if not r["root"].hide_render]
        if tuple(vis) != K.LEG_LAYOUTS[n]:
            errors.append(f"visibility {n}x {vis}")
    set_leg_count(world, K.DEFAULT_LEGS)

    rig = world["rigs"][0]
    static = [o for o in world["hull"].objects if not o.hide_viewport] + list(world["ref"].objects)
    static += [o for o in rig["all"] if o.name.startswith(("LowerYoke", "UpperTrunnion"))]
    joint = ("SaddlePin", "AnklePin", "HingePin", "TrunnionPin")
    groups = {"static": static}
    for key in MOVING:
        groups[key] = [o for o in rig[key + "_parts"] if not o.name.startswith(joint)]
    seen = {}
    steps = [i / 40.0 for i in range(41)]
    for t in steps:
        set_pose(world, t)
        dg = bpy.context.evaluated_depsgraph_get()
        trees = {}
        for g, obs in groups.items():
            trees[g] = [(o.name, BVHTree.FromPolygons(*_tris(o, dg))) for o in obs]
        names = sorted(groups)
        for i, a in enumerate(names):
            for b in names[i + 1:]:
                for na, ta in trees[a]:
                    for nb, tb in trees[b]:
                        k = len(ta.overlap(tb))
                        if k:
                            seen.setdefault((na, nb), []).append((t, k))
        zmin = min(v.z for g in groups if g != "static" for o in groups[g] for v in _tris(o, dg)[0])
        if t == 0.0:
            print(f"mesh z_min stowed = {zmin:+.4f}")
            if zmin < 0.0:
                errors.append("stow overhang")
        if t == 1.0:
            print(f"mesh z_min deployed = {zmin:+.4f} (kinematics {K.z_ground():+.4f})")
    for k, v in seen.items():
        errors.append(f"mesh intersection {k}: t={[x[0] for x in v]} max tris {max(x[1] for x in v)}")
    for t in (0.0, 1.0):
        set_pose(world, t)
        dg = bpy.context.evaluated_depsgraph_get()
        obs = {o.name: o for g in groups.values() for o in g}
        obs.update({o.name: o for o in rig["all"] if o.name.startswith(joint)})
        for k, n in coplanar_pairs({n: _tris(o, dg) for n, o in obs.items()}).items():
            errors.append(f"coplanar {k} x{n} at t={t}")
    dg = bpy.context.evaluated_depsgraph_get()
    per = {o.name: len(_tris(o, dg)[1]) for o in rig["all"] if o.type == "MESH"}
    hull = {o.name: len(_tris(o, dg)[1]) for o in world["hull"].objects if not o.hide_viewport}
    print("tris per leg part:", per)
    print("tris hull part:", hull)
    leg, h = sum(per.values()), sum(hull.values())
    print(f"tris: leg {leg}, 4 legs {4 * leg}, hull {h}, active 4-leg total {4 * leg + h}")
    if budget and 4 * leg + h > budget:
        errors.append(f"active tris {4 * leg + h} over {budget}")
    for e in errors:
        print("AUDIT FAIL", e)
    print(f"AUDIT {len(errors)} errors")
    set_pose(world, 1.0)
    return errors


# ------------------------------------------------------------------ rendering
def setup_render(world):
    sc = bpy.context.scene
    sc.render.engine = "CYCLES"
    sc.cycles.device = "CPU"
    sc.render.threads_mode, sc.render.threads = "FIXED", 3
    sc.cycles.use_denoising, sc.cycles.denoiser = True, "OPENIMAGEDENOISE"
    sc.cycles.max_bounces = 5
    sc.render.use_persistent_data = True
    sc.view_settings.view_transform = "AgX"
    sc.view_settings.look = "AgX - Medium High Contrast"
    sc.view_settings.exposure = -0.50
    w = bpy.data.worlds.new("Studio")
    sc.world = w
    w.use_nodes = True
    bg = w.node_tree.nodes["Background"]
    bg.inputs[0].default_value = (0.86, 0.87, 0.89, 1.0)
    bg.inputs[1].default_value = 0.95
    for name, rot, power, ang in (("Key", (50, 0, 35), 4.2, 6), ("Fill", (62, 0, -75), 1.1, 25)):
        ld = bpy.data.lights.new(name, "SUN")
        ld.energy, ld.angle = power, math.radians(ang)
        ob = bpy.data.objects.new(name, ld)
        ob.rotation_euler = [math.radians(a) for a in rot]
        sc.collection.objects.link(ob)
    bm = M.new_bm()
    M.revolve(bm, [(0, K.z_ground() - 0.002), (90, K.z_ground() - 0.002)], 64)
    world["ground"] = M.to_object("Ground", bm, world["mats"]["ground"], world["ref"])
    for p in world["ground"].data.polygons:
        if p.normal.z < 0:
            p.flip()
    cd = bpy.data.cameras.new("Cam")
    cam = bpy.data.objects.new("Cam", cd)
    sc.collection.objects.link(cam)
    sc.camera = cam
    return cam


def shoot(cam, path, eye, target, lens=50, ortho=None, res=(960, 720), samples=32):
    sc = bpy.context.scene
    cam.location = eye
    cam.rotation_euler = (Vector(target) - Vector(eye)).to_track_quat("-Z", "Y").to_euler()
    cam.data.type = "ORTHO" if ortho else "PERSP"
    cam.data.clip_end = 400
    if ortho:
        cam.data.ortho_scale = ortho
    else:
        cam.data.lens = lens
    sc.render.resolution_x, sc.render.resolution_y = res
    sc.cycles.samples = samples
    sc.render.filepath = str(path)
    bpy.ops.render.render(write_still=True)


def pixel_y(cam, z, res):
    bpy.context.view_layer.update()
    return round((1.0 - world_to_camera_view(bpy.context.scene, cam, Vector((0, 0, z))).y) * res[1])


def ff(*args):
    subprocess.run(["/usr/bin/ffmpeg", "-y", "-v", "error", *map(str, args)], check=True)


def text(idx, s, x, y, size, color="0x1d2126", box=None):
    f = TMP / f"txt_{idx}.txt"
    f.write_text(s)
    bx = f":box=1:boxcolor={box}:boxborderw=8" if box else ""
    return (f"drawtext=fontfile={FONT}:textfile={f}:expansion=none:x={x}:y={y}:fontsize={size}"
            f":fontcolor={color}{bx}")


CELLS = {"o": (640, 480), "c": (960, 720)}      # sheets stay near 1936 px so viewers never resample text


def label(src, dst, title, idx, extra=()):
    """Scale first, then draw text at the sheet's native pixels on an opaque plate."""
    w, h = CELLS[idx[0]]
    ff("-i", src, "-vf", ",".join([f"scale={w}:{h}:flags=lanczos", "format=rgb24", *extra,
                                   text(f"l{idx}", title, 14, 13, 20 if w < 800 else 25, box="0xf4f5f6")]),
       "-frames:v", 1, dst)


def sheet(cells, cols, dst, title, size):
    args = []
    for c in cells:
        args += ["-i", c]
    w, h = size
    pos = "|".join(f"{(i % cols) * (w + 8)}_{(i // cols) * (h + 8)}" for i in range(len(cells)))
    chain = "".join(f"[{i}:v]" for i in range(len(cells)))
    ff(*args, "-filter_complex",
       f"{chain}xstack=inputs={len(cells)}:layout={pos}:fill=0x30343a,pad=iw:ih+64:0:64:0x24282d,"
       + text("sheet", title, 20, 18, 28, color="white"), "-frames:v", 1, dst)


def stills(world, cam, only=None):
    q = (11.5, -14.5, 5.2)
    mid = (0.0, 0.0, 1.15)
    over = [
        ("Deployed 100% 3/4", 1.0, dict(eye=q, target=mid, lens=50)),
        ("Deployed 100% Side", 1.0, dict(eye=(0, -40, 1.45), target=(0, 0, 1.45), ortho=10.4)),
        ("Mid-Fold 50% 3/4", 0.5, dict(eye=q, target=(0, 0, 1.7), lens=47)),
        ("Stowed 0% 3/4", 0.0, dict(eye=q, target=(0, 0, 1.75), lens=58)),
        ("Stowed 0% Side", 0.0, dict(eye=(0, -40, 1.45), target=(0, 0, 1.45), ortho=10.4)),
        ("Underside 5x Engine Mount & Collar", 1.0, dict(eye=(4.4, -5.6, -5.4), target=(0.1, 0.0, -0.30), lens=48)),
    ]
    a1, a0 = K.solve_pose(1.0)["ankle"], K.solve_pose(0.0)["ankle"]
    close = [
        ("Skid-Shoe & Single-Pin Clevis — Deployed 100%", 1.0,
         dict(eye=(a1[0] + 1.85, -2.75, a1[1] + 1.00), target=(a1[0] - 0.08, 0, a1[1] - 0.10), lens=70)),
        ("Skid-Shoe & Single-Pin Clevis — Stowed 0%", 0.0,
         dict(eye=(a0[0] + 1.75, -3.10, a0[1] + 0.75), target=(a0[0] + 0.08, 0, a0[1] - 0.06), lens=66)),
        ("Lower Yoke & Flush Recessed Upper Pocket — Deployed 100%", 1.0,
         dict(eye=(8.2, -8.6, 3.5), target=(2.30, 0, 1.55), lens=68)),
        ("Lower Yoke & Flush Recessed Upper Pocket — Stowed 0%", 0.0,
         dict(eye=(6.4, -9.6, 3.0), target=(1.95, 0, 1.95), lens=66)),
    ]
    for tag, jobs in (("o", over), ("c", close)):
        for i, (title, t, kw) in enumerate(jobs):
            key = f"{tag}{i}"
            raw, lab = TMP / f"{key}_raw.png", TMP / f"{key}.png"
            if only and key not in only:
                continue
            set_pose(world, t)
            world["ground"].hide_render = title.startswith("Underside")
            shoot(cam, raw, res=CELLS[tag], **kw)
            extra = []
            if "Side" in title:
                cell = CELLS[tag]
                yg, yn = pixel_y(cam, K.z_ground(), cell), pixel_y(cam, K.Z_ENGINE - K.VECTOR_LEN, cell)
                extra = [f"drawbox=x=0:y={yg}:w=iw:h=2:color=0xc0392b:t=fill",
                         f"drawbox=x=200:y={yn}:w=240:h=2:color=0x1f6fb2:t=fill",
                         text(f"g{i}", f"Ground Z = {K.z_ground():.2f} m", 14, yg + 7, 15, "0x9a2a1e"),
                         text(f"n{i}", f"Nozzle exit to ground {K.nozzle_ground_clearance():.2f} m",
                              225, yg + 7, 15, "0x14507f")]
            label(raw, lab, title, key, extra)
    world["ground"].hide_render = False


def sheets():
    sheet([TMP / f"o{i}.png" for i in range(6)], 3, OUT / "phase1_overview.png",
          f"{NAME} | Phase 1 Blockout | Overview", CELLS["o"])
    sheet([TMP / f"c{i}.png" for i in range(4)], 2, OUT / "phase1_closeups.png",
          f"{NAME} | Phase 1 Blockout | Closeups", CELLS["c"])


N_FRAMES = 25


def frames(world, cam, only=None):
    n, res = N_FRAMES, (640, 480)
    for i in range(n):
        if only and f"f{i}" not in only:
            continue
        t = 1.0 - i / (n - 1)
        set_pose(world, t)
        raw = TMP / f"a{i:02d}_raw.png"
        shoot(cam, raw, (11.5, -14.5, 5.2), (0, 0, 0.95), lens=42, res=res, samples=16)


def gif(dst=OUT / "phase1_anim.gif"):
    n = N_FRAMES
    for i in range(n):      # captioned here, not in frames(): parallel shards must not share text files
        t = 1.0 - i / (n - 1)
        cap = f"{NAME} | Deploy: {round(t * 100):d}% | {K.phase_name(t)}"
        ff("-i", TMP / f"a{i:02d}_raw.png", "-vf", "drawbox=x=0:y=ih-38:w=iw:h=38:color=0x20242a@0.88:t=fill,"
           + text(f"hud{i:02d}", cap, 16, 451, 18, "white"), "-frames:v", 1, TMP / f"a{i:02d}.png")
    order = [0] * 10 + list(range(1, n - 1)) + [n - 1] * 10 + list(range(n - 2, 0, -1))
    lst = TMP / "anim.txt"
    lst.write_text("".join(f"file '{TMP}/a{i:02d}.png'\nduration 0.08\n" for i in order))
    src = ["-f", "concat", "-safe", 0, "-i", lst]
    ff(*src, "-vf", "palettegen=max_colors=192:stats_mode=full", TMP / "pal.png")
    ff(*src, "-i", TMP / "pal.png", "-lavfi", "fps=12.5[x];[x][1:v]paletteuse=dither=bayer:bayer_scale=4",
       "-loop", 0, dst)


def main():
    args = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    only = {a for a in args if a[0] in "ocf" and a[1:].isdigit()}
    modes = [a for a in args if a not in only]
    full = not args
    TMP.mkdir(parents=True, exist_ok=True)
    if full or only or "audit" in modes:
        world = build()
        if "audit" in modes:            # the game mesh must be exactly as clean as the full mesh
            M.LOD = True
            low = audit(build(), 18500)
            M.LOD = False
            if low:
                raise SystemExit("game mesh audit failed")
            world = build()
        if (full or "audit" in modes) and audit(world):
            raise SystemExit("mesh audit failed")
        if full or only:
            cam = setup_render(world)
            if full or any(a[0] in "oc" for a in only):
                stills(world, cam, only)
            if full or any(a[0] == "f" for a in only):
                frames(world, cam, only)
    if full or "compose" in modes:
        sheets()
        gif()


if __name__ == "__main__":
    main()
