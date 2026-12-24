"""ALR-18 'Phoenix' Phase 1 blockout: assembly, mesh checks, renders, contact sheets.

/home/schau/.local/bin/blender -t 3 --background --python-exit-code 1 \
    --python builder.py -- --mode check|stills|sheets|anim|gif|compose|all [--only name,name] [--draft]
"""

import argparse
import math
import shutil
import subprocess
import sys
from collections import defaultdict
from pathlib import Path

import bpy
from mathutils import Matrix, Vector
from mathutils.bvhtree import BVHTree

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.dont_write_bytecode = True

import actuator  # noqa: E402
import cad  # noqa: E402
import collar  # noqa: E402
import footpad  # noqa: E402
import kinematics as k  # noqa: E402
import primary_leg  # noqa: E402

OUT = HERE / "out"
WORK = Path("/tmp/alr18_phase1")
FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
BACKDROP = "0xC4C8CC"
PANEL = (960, 720)
ANIM_SIZE = (640, 436)
ANIM_BAR = 44
FPS = 15

#            sRGB 0-255, metallic, roughness
METAL = ((86, 90, 96), 0.35, 0.46)
RUBBER = ((47, 47, 49), 0.0, 0.50)
STAINLESS = ((205, 208, 212), 1.0, 0.24)
SHADERS = {
    **dict.fromkeys((cad.ARM, cad.SHELL, cad.MECH, cad.SHANK, cad.JAW, cad.FOOT), METAL),
    **dict.fromkeys((cad.BAND, cad.RING), ((150, 153, 156), 0.35, 0.42)),
    **dict.fromkeys((cad.POCKET, cad.FOOT_POCKET), ((50, 53, 58), 0.25, 0.60)),
    **dict.fromkeys((cad.RUBBER, cad.BOOT, cad.TREAD), RUBBER),
    **dict.fromkeys((cad.PIN, cad.ROD, cad.FITTING), STAINLESS),
    cad.BOLT: ((165, 168, 172), 0.9, 0.34),
    cad.HOSE: ((40, 40, 42), 0.3, 0.42),
    "Ceramic": ((206, 206, 202), 0.0, 0.62),
    "Seam": ((120, 121, 120), 0.0, 0.70),
    "Engine": ((74, 72, 70), 0.75, 0.38),
    "EngineThroat": ((34, 33, 33), 0.4, 0.60),
    "Floor": ((205, 208, 211), 0.0, 0.85),
}


# ------------------------------------------------------------------ scene
def srgb(c):
    c /= 255.0
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def apply_shaders():
    for name, (rgb, metal, rough) in SHADERS.items():
        mat = cad.material(name)
        mat.use_nodes = True
        bsdf = mat.node_tree.nodes["Principled BSDF"]
        bsdf.inputs["Base Color"].default_value = (*(srgb(c) for c in rgb), 1.0)
        bsdf.inputs["Metallic"].default_value = metal
        bsdf.inputs["Roughness"].default_value = rough
        bsdf.inputs["Specular IOR Level"].default_value = 0.4
    for name, rgb in (("DatumGround", (0.02, 0.25, 0.75)), ("DatumNozzle", (0.85, 0.22, 0.02))):
        mat = cad.material(name)
        mat.use_nodes = True
        tree = mat.node_tree
        tree.nodes.clear()
        emit = tree.nodes.new("ShaderNodeEmission")
        emit.inputs["Color"].default_value = (*rgb, 1.0)
        out = tree.nodes.new("ShaderNodeOutputMaterial")
        tree.links.new(emit.outputs[0], out.inputs[0])


def build_reference():
    """Matte 1.875 m propellant tank and a compact 1.05 m vacuum engine."""
    r, z0, z1 = k.R_TANK, k.Z_NODE, k.Z_NODE + k.TANK_HEIGHT
    rows, mats = [(r - 0.012, z0), (r, z0 + 0.012)], {}
    for z in (0.82, 1.62, 2.42):
        rows += [(r, z - 0.007), (r - 0.004, z - 0.004), (r - 0.004, z + 0.004), (r, z + 0.007)]
        mats[len(rows) - 3] = "Seam"
    rows += [(r, z1 - 0.012), (r - 0.012, z1)]
    tank = cad.Solid()
    tank.lathe(rows, 192, cad.along_z(), "Ceramic", row_mats=mats)
    tank = tank.finish("RefTank")

    # (radius, depth below the lower stack node)
    outer = [
        (0.27, 0.004), (0.27, 0.08), (0.21, 0.105), (0.21, 0.20), (0.145, 0.235), (0.115, 0.29),
        (0.140, 0.345), (0.200, 0.43), (0.270, 0.54), (0.330, 0.67), (0.378, 0.81), (0.412, 0.94),
        (0.430, k.NOZZLE_HEIGHT),
    ]
    bell = [(a, -k.Z_NODE - b) for a, b in outer]
    inner = [(a - 0.014, z) for a, z in reversed(bell[5:])]
    engine = cad.Solid()
    engine.lathe(bell + inner, 64, cad.along_z(), "Engine", row_mats={
        i: "EngineThroat" for i in range(len(bell), len(bell) + len(inner))
    })
    for a, b in ((0.278, 0.555), (0.336, 0.685), (0.382, 0.825), (0.416, 0.955)):
        z = -k.Z_NODE - b
        engine.lathe(
            [(a - 0.03, z + 0.014), (a + 0.012, z + 0.010), (a + 0.012, z - 0.010),
             (a - 0.03, z - 0.014)],
            64, cad.along_z(), "Engine", closed=True,
        )
    for i in range(3):
        a = math.radians(30 + 120 * i)
        cx, cy = 0.29 * math.cos(a), 0.29 * math.sin(a)
        engine.pin(0.070, -0.31, -0.05, cad.along_z(cx, cy), "Engine", seg=20, chamfer=0.02)
    return [tank, engine.finish("RefEngine")]


class Leg:
    """One leg's objects; pose() is the only thing that moves them."""

    PARTS = {
        "Trunnion": (collar.build_trunnion, "leg"),
        "Socket": (collar.build_socket, "leg"),
        "Bracket": (collar.build_bracket, "leg"),
        "Arm": (primary_leg.build_arm, "arm"),
        "Pins": (primary_leg.build_pins, "arm"),
        "Shank": (primary_leg.build_shank, "shank"),
        "AnklePin": (primary_leg.build_ankle_pin, "shank"),
        "Hose": (actuator.build_hose, "arm"),
        "Housing": (actuator.build_housing, "eye"),
        "Bellows": (actuator.build_bellows, "eye"),
        "Rod": (actuator.build_rod, "rod"),
        "Footpad": (footpad.build_pad, "pad"),
        "AnkleBoot": (footpad.build_boot, "pad"),
    }
    _cache = {}

    def __init__(self, azimuth, bracket=False):
        self.root = bpy.data.objects.new(f"Leg_{azimuth:03d}", None)
        bpy.context.scene.collection.objects.link(self.root)
        self.root.rotation_euler.z = math.radians(azimuth)
        self.objs = {}
        for name, (build, _) in self.PARTS.items():
            if name == "Bracket" and not bracket:
                continue
            if name not in self._cache:
                self._cache[name] = obj = build()
            else:
                obj = self._cache[name].copy()  # linked mesh data
                bpy.context.scene.collection.objects.link(obj)
            obj.parent = self.root
            self.objs[name] = obj

    def pose(self, deploy):
        p = k.solve_leg_pose(deploy)
        frames = {
            "leg": ((0.0, 0.0, 0.0), 0.0),
            "arm": (p.H, p.arm_rot),
            "shank": (p.K, p.shank_rot),
            "eye": (p.E, p.strut_rot),
            "rod": (p.C, p.strut_rot),
            "pad": (p.A, p.pad_rot),
        }
        for name, obj in self.objs.items():
            loc, rot = frames[self.PARTS[name][1]]
            obj.location = loc
            obj.rotation_euler = (0.0, math.radians(rot), 0.0)


def assemble(azimuths=k.LEG_SETS[k.DEFAULT_LEGS], variant="SlimFlange"):
    """Fresh scene with collar, legs and clay references."""
    bpy.ops.wm.read_factory_settings(use_empty=True)
    Leg._cache = {}
    slim = variant == "SlimFlange"
    ring = collar.build_frame() if slim else collar.build_spacer()
    legs = [Leg(a, bracket=not slim) for a in azimuths]
    refs = build_reference()
    apply_shaders()
    return ring, legs, refs


def pose_all(legs, deploy):
    for leg in legs:
        leg.pose(deploy)
    bpy.context.view_layer.update()


# ------------------------------------------------------------------ mesh checks
def world_tris(obj):
    dg = bpy.context.evaluated_depsgraph_get()
    ev = obj.evaluated_get(dg)
    mesh = ev.to_mesh()
    mesh.calc_loop_triangles()
    mat = obj.matrix_world.copy()
    verts = [mat @ v.co for v in mesh.vertices]
    tris = [tuple(t.vertices) for t in mesh.loop_triangles]
    ev.to_mesh_clear()
    return verts, tris


MOVING = ("Arm", "Shank", "Hose", "Housing", "Bellows", "Rod", "Footpad", "AnkleBoot")
JOINED = {
    frozenset(p)
    for p in (
        ("Arm", "Hose"), ("Housing", "Bellows"), ("Housing", "Rod"), ("Bellows", "Rod"),
        ("Footpad", "AnkleBoot"),
    )
}


def _overlap_2d(a, b):
    """Strict separating-axis overlap of two 2D triangles (shared edges do not count)."""
    for t in (a, b):
        for i in range(3):
            ex, ey = t[(i + 1) % 3][0] - t[i][0], t[(i + 1) % 3][1] - t[i][1]
            n = math.hypot(ex, ey)
            if n < 1e-9:
                return False
            pa = [(-ey * p[0] + ex * p[1]) / n for p in a]
            pb = [(-ey * p[0] + ex * p[1]) / n for p in b]
            if min(max(pa), max(pb)) - max(min(pa), min(pb)) < 2e-4:
                return False
    return True


def coplanar_pairs(meshes, tol=0.0004):
    buckets = defaultdict(list)
    for name, (verts, tris) in meshes.items():
        for t in tris:
            pts = [verts[i] for i in t]
            n = (pts[1] - pts[0]).cross(pts[2] - pts[0])
            if n.length < 1e-9:
                continue
            n.normalize()
            lead = next(c for c in n if abs(c) > 1e-3)
            n = n if lead > 0 else -n
            d = n.dot(pts[0])
            axis = max(range(3), key=lambda i: round(abs(n[i]), 2))  # stable on 45 deg ties
            flat = [tuple(p[i] for i in range(3) if i != axis) for p in pts]
            key = (round(n.x, 2), round(n.y, 2), round(n.z, 2))
            buckets[key].append((d, name, flat, n, pts))
    hits = defaultdict(int)
    for items in buckets.values():
        items.sort(key=lambda it: it[0])
        for i, (d0, na, fa, n0, pa) in enumerate(items):
            for d1, nb, fb, n1, pb in items[i + 1:]:
                # d is measured from the world origin, so tiny tilts shift it by millimetres:
                # use it only as a coarse window and test the true plane distance below
                if d1 - d0 > 0.03:
                    break
                near = max(abs(n0.dot(p - pa[0])) for p in pb) < tol
                if near and _overlap_2d(fa, fb):
                    hits[tuple(sorted((na, nb)))] += 1
    return hits


CHECK_SWEEP = sorted({round(i * 0.04, 2) for i in range(26)} | {0.02, 0.6, 0.98})
# fixed parts that are bolted together on purpose
SEATED = {frozenset(p) for p in (("Collar", "Socket"), ("Collar", "Bracket"), ("Socket", "Bracket"))}


def check_layout(variant, count):
    """Real-mesh collision + coplanar sweep of one leg, its neighbour and the collar."""
    ring, legs, refs = assemble(k.LEG_SETS[count][:2], variant)
    tag, problems = f"{variant} x{count}", []
    leg, other = legs
    fixed = {"Collar": ring, "RefTank": refs[0], "RefEngine": refs[1]}
    hardware = [n for n in ("Trunnion", "Socket", "Bracket") if n in leg.objs]
    fixed |= {n: leg.objs[n] for n in hardware}
    neighbour = {f"{n}*": o for n, o in other.objs.items()}
    pose_all(legs, 1.0)
    static = {n: BVHTree.FromPolygons(*world_tris(o)) for n, o in fixed.items()}
    beside = {n: BVHTree.FromPolygons(*world_tris(neighbour[n])) for n in (f"{h}*" for h in hardware)}
    pairs = [(a, b) for i, a in enumerate(hardware) for b in hardware[i + 1:]]
    pairs += [("Collar", h) for h in hardware] + [("Collar", "RefEngine")]
    pairs += [(a, f"{b}*") for a in hardware for b in hardware]
    for a, b in pairs:
        trees = {**static, **beside}
        if frozenset((a, b)) not in SEATED and trees[a].overlap(trees[b]):
            problems.append(f"{tag}: FIXED COLLISION {(a, b)}")
    hits = defaultdict(list)
    for q in CHECK_SWEEP:
        pose_all(legs, q)
        trees = {n: BVHTree.FromPolygons(*world_tris(leg.objs[n])) for n in MOVING}
        near = {f"{n}*": BVHTree.FromPolygons(*world_tris(other.objs[n])) for n in MOVING} | beside
        for i, a in enumerate(MOVING):
            for b in MOVING[i + 1:]:
                if frozenset((a, b)) not in JOINED and trees[a].overlap(trees[b]):
                    hits[(a, b)].append(q)
            for b, tree in {**static, **near}.items():
                if trees[a].overlap(tree):
                    hits[(a, b)].append(q)
    problems += [f"{tag}: MESH COLLISION {pair} at deploy {qs}" for pair, qs in hits.items()]
    for q in (1.0, k.DEPLOY_UNLATCHED, 0.0):
        pose_all(legs, q)
        meshes = {n: world_tris(o) for n, o in {"Collar": ring, **leg.objs, **neighbour}.items()}
        problems += [
            f"{tag}: COPLANAR {pair}: {n} triangle pairs at deploy {q}"
            for pair, n in coplanar_pairs(meshes).items()
        ]
    low = min(v.z for verts, _ in meshes.values() for v in verts)
    if low < k.Z_FLOOR_STOW - 1e-6:
        problems.append(f"{tag}: stowed min z {low:.4f} is below the rim")
    socket = min(v.z for v in meshes["Socket"][0]) - k.COLLAR_Z[0]
    if socket < k.SOCKET_MIN_RISE:
        problems.append(f"{tag}: socket only {socket * 1000:.1f} mm above the rim")
    per = {n: len(world_tris(o)[1]) for n, o in {"Collar": ring, **leg.objs}.items()}
    total = per["Collar"] + count * sum(v for n, v in per.items() if n != "Collar")
    if count == 4 and total > 16000:
        problems.append(f"{tag}: {total} tris is over the 16,000 cap")
    status = "OK" if not problems else "FAILED"
    note = (f"{tag}: {status}, {total} tris (collar {per['Collar']}), stowed min z {low:.4f} m, "
            f"socket +{socket * 1000:.1f} mm")
    return note, problems, leg, per


def run_checks():
    lines, problems = [], []
    for variant in k.COLLAR_VARIANTS:
        for count in (4, 6):
            note, bad, leg, per = check_layout(variant, count)
            lines.append(note)
            problems += bad
    lines.append("tris: " + ", ".join(f"{n} {v}" for n, v in per.items()))
    pose_all([leg], 0.0)
    gap = min(math.hypot(v.x, v.y) for v in world_tris(leg.objs["Footpad"])[0]) - k.R_TANK
    lines.append(f"stowed footpad vertex-to-tank gap >= {gap * 1000:.1f} mm")
    # the fattest boot crest is the first one up from the clamped base row
    first_crest = k.BOOT_H[0] + (k.BOOT_H[1] - k.BOOT_H[0]) / (2 * k.BOOT_PLEATS)
    for name, want in (("Bellows", k.BELLOWS_R), ("AnkleBoot", k.boot_peak_radius(first_crest))):
        got = max(math.hypot(v.co.x, v.co.y) for v in leg.objs[name].data.vertices)
        lines.append(f"{name} mesh OD = {2000 * got:.1f} mm (design {2000 * want:.1f} mm)")
        if abs(want - got) > 0.001:
            problems.append(f"{name} mesh does not match its design radius")
    lines += problems + ["MESH CHECK " + ("FAILED" if problems else "OK")]
    sys.stdout.write("\n".join(lines) + "\n")
    if problems:
        raise SystemExit(1)


# ------------------------------------------------------------------ rendering
def setup_render(samples, size):
    sc = bpy.context.scene
    sc.render.engine = "CYCLES"
    sc.cycles.device = "CPU"
    sc.cycles.samples = samples
    sc.cycles.use_adaptive_sampling = True
    sc.cycles.adaptive_threshold = 0.02
    sc.cycles.use_denoising = True
    sc.cycles.denoiser = "OPENIMAGEDENOISE"
    sc.cycles.max_bounces = 6
    sc.render.threads_mode = "FIXED"
    sc.render.threads = 3
    sc.render.use_persistent_data = True
    sc.render.film_transparent = True
    sc.render.image_settings.file_format = "PNG"
    sc.render.image_settings.color_mode = "RGBA"
    sc.render.resolution_x, sc.render.resolution_y = size
    sc.view_settings.view_transform = "AgX"
    sc.view_settings.exposure = -0.45

    world = bpy.data.worlds.new("Studio")
    sc.world = world
    world.use_nodes = True
    bg = world.node_tree.nodes["Background"]
    bg.inputs[0].default_value = (0.86, 0.90, 0.95, 1.0)
    bg.inputs[1].default_value = 0.62

    def area(name, az, elev, dist, size_m, power, target=(0, 0, 0.3)):
        data = bpy.data.lights.new(name, "AREA")
        data.size, data.energy = size_m, power
        obj = bpy.data.objects.new(name, data)
        sc.collection.objects.link(obj)
        obj.matrix_world = look_from(az, elev, dist, target)
        return obj

    area("Key", -95, 48, 9.0, 4.0, 1500)
    area("Fill", -5, 22, 9.0, 5.0, 520)
    area("Rim", 130, 40, 9.0, 4.0, 900)
    under = area("Under", -50, -55, 7.0, 5.0, 650)

    s = cad.Solid()
    z = k.solve_leg_pose(1.0).A[2] - k.H_ANKLE - 0.001
    s.face([(-25, -25, z), (25, -25, z), (25, 25, z), (-25, 25, z)], "Floor")
    floor = s.finish("Floor", split=False)
    floor.is_shadow_catcher = True

    cam = bpy.data.objects.new("Cam", bpy.data.cameras.new("Cam"))
    cam.data.clip_end = 100
    sc.collection.objects.link(cam)
    sc.camera = cam
    return cam, floor, under


def look_from(az, elev, dist, target):
    a, e = math.radians(az), math.radians(elev)
    d = Vector((math.cos(e) * math.cos(a), math.cos(e) * math.sin(a), math.sin(e)))
    t = Vector(target)
    quat = (-d).to_track_quat("-Z", "Y")
    return Matrix.Translation(t + d * dist) @ quat.to_matrix().to_4x4()


def datum_lines():
    """Thin emissive rulers for the orthographic nozzle-clearance panel."""
    objs = []
    ground = k.solve_leg_pose(1.0).A[2] - k.H_ANKLE
    for name, z in (("DatumGround", ground), ("DatumNozzle", k.Z_NOZZLE_EXIT)):
        s = cad.Solid()
        s.face([(-2.4, -4, z - 0.004), (2.4, -4, z - 0.004), (2.4, -4, z + 0.004),
                (-2.4, -4, z + 0.004)], name)
        objs.append(s.finish(name, split=False))
    return objs


HALF = (PANEL[0] // 2, PANEL[1])
#  name: deploy, size, az, elev, target, distance | ortho width, lens, options
VIEWS = {
    "dep34": (1.0, PANEL, -58, 11, (0, 0, -0.30), 8.4, 50, ""),
    "depside": (1.0, PANEL, -90, 0, (0, 0, -0.10), 4.9, 0, "ortho datum"),
    "depunder": (1.0, PANEL, -58, -32, (0, 0, -0.40), 7.6, 50, "nofloor"),
    "p1": (0.6, PANEL, -58, 11, (0, 0, -0.30), 8.4, 50, ""),
    "stow34": (0.0, PANEL, -58, 11, (0, 0, 0.90), 9.0, 50, ""),
    "stowside": (0.0, HALF, -90, 0, (0.55, 0, 1.25), 2.05, 0, "ortho"),
    "stowgap": (0.0, HALF, -90, 0, (1.10, 0, 2.36), 0.52, 0, "ortho"),
    "foot_dep": (1.0, PANEL, -36, 9, (0, -1.90, -0.94), 2.05, 50, ""),
    "foot_stow": (0.0, PANEL, -46, 10, (0, -1.08, 2.16), 2.15, 50, ""),
    "hinge_dep": (1.0, PANEL, -20, 3, (0.0, -1.43, -0.06), 3.05, 50, ""),
    "hinge_stow": (0.0, PANEL, -30, 7, (0.0, -1.12, 0.84), 3.45, 50, ""),
}


def aim(cam, spec):
    _, size, az, elev, target, extent, lens, opts = spec
    sc = bpy.context.scene
    sc.render.resolution_x, sc.render.resolution_y = size
    if "ortho" in opts:
        cam.data.type = "ORTHO"
        cam.data.sensor_fit = "HORIZONTAL"
        cam.data.ortho_scale = extent
        cam.matrix_world = look_from(az, elev, 12.0, target)
    else:
        cam.data.type = "PERSP"
        cam.data.lens = lens
        cam.data.clip_start = 0.05
        cam.matrix_world = look_from(az, elev, extent, target)


def render_to(path):
    bpy.context.scene.render.filepath = str(path)
    bpy.ops.render.render(write_still=True)


def render_stills(only, draft):
    _, legs, _ = assemble()
    cam, floor, under = setup_render(12 if draft else 48, PANEL)
    datums = datum_lines()
    for name, spec in VIEWS.items():
        if only and name not in only:
            continue
        pose_all(legs, spec[0])
        floor.hide_render = "nofloor" in spec[-1]
        under.hide_render = not floor.hide_render
        for d in datums:
            d.hide_render = "datum" not in spec[-1]
        aim(cam, spec)
        bpy.context.scene.render.resolution_percentage = 50 if draft else 100
        render_to(WORK / f"{name}.png")


N1, N2 = 13, 20  # unique frames in phase 1 and phase 2


def anim_deploys():
    u = k.DEPLOY_UNLATCHED
    first = [1.0 - (1.0 - u) * i / (N1 - 1) for i in range(N1)]
    return first + [u * (1.0 - i / (N2 - 1)) for i in range(1, N2)]


def render_anim(draft, frames=""):
    _, legs, _ = assemble()
    cam, _, under = setup_render(8 if draft else 28, ANIM_SIZE)
    under.hide_render = True
    aim(cam, (0, ANIM_SIZE, -58, 9, (0.03, 0, 0.50), 10.9, 50, ""))
    first, last = (int(v) for v in (frames or f"0:{N1 + N2 - 1}").split(":"))
    for i, q in list(enumerate(anim_deploys()))[first:last]:
        pose_all(legs, q)
        render_to(WORK / f"anim_{i:02d}.png")


# ------------------------------------------------------------------ compositing
def ffmpeg(*args):
    cmd = ["/usr/bin/ffmpeg", "-nostdin", "-y", "-v", "error", *map(str, args)]
    subprocess.run(cmd, check=True, timeout=60)


def text(value, x, y, size, color="0x1C2024", box=""):
    """drawtext via textfile so ':' and '%' never need escaping."""
    d = WORK / "text"
    d.mkdir(exist_ok=True)
    f = d / f"{abs(hash((value, x, y, size))):x}.txt"
    f.write_text(value)
    return (
        f"drawtext=fontfile={FONT}:textfile={f}:expansion=none:"
        f"x={x}:y={y}:fontsize={size}:fontcolor={color}{box}"
    )


def flatten(name, size, extra=""):
    out = WORK / f"{name}_flat.png"
    ffmpeg(
        "-f", "lavfi", "-i", f"color={BACKDROP}:s={size[0]}x{size[1]}", "-i", WORK / f"{name}.png",
        "-filter_complex", f"[1]scale={size[0]}:{size[1]}[a];[0][a]overlay=format=rgb{',' + extra if extra else ''}",
        "-frames:v", 1, out,
    )
    return out


def sheet(title, cells, cols, out):
    """cells: [(png, label)], all PANEL sized."""
    w, h, bar, head, gap = *PANEL, 46, 64, 6
    rows = math.ceil(len(cells) / cols)
    full = (cols * w + (cols + 1) * gap, head + rows * (h + bar) + (rows + 1) * gap)
    inputs, chain, last = [], [], "[0]"
    for i, (png, label) in enumerate(cells):
        inputs += ["-i", png]
        x, y = gap + (i % cols) * (w + gap), head + gap + (i // cols) * (h + bar + gap)
        chain.append(f"{last}[{i + 1}]overlay={x}:{y + bar}[v{i}]")
        last = f"[v{i}]"
        size = min(24, int(1.42 * (w - 32) / len(label)))  # DejaVu Bold runs ~0.70 em per glyph
        chain.append(f"{last}{text(label, x + 16, y + 11, size, '0xF2F4F6')}[t{i}]")
        last = f"[t{i}]"
    chain.append(f"{last}{text(title, 22, 17, 30, '0xFFFFFF')}")
    ffmpeg(
        "-f", "lavfi", "-i", f"color=0x23272C:s={full[0]}x{full[1]}", *inputs,
        "-filter_complex", ";".join(chain), "-frames:v", 1, out,
    )


def compose_stills():
    info = k.summary()
    px = PANEL[0] / VIEWS["depside"][5]
    row = {
        n: PANEL[1] / 2 - (z - VIEWS["depside"][4][2]) * px
        for n, z in (("ground", info["z_sole"]), ("nozzle", k.Z_NOZZLE_EXIT))
    }
    notes = ",".join(
        [
            text(f"GROUND  Z {info['z_sole']:.3f} m", 14, int(row["ground"] + 8), 17, "0x1B4FB0"),
            text(f"NOZZLE EXIT  Z {k.Z_NOZZLE_EXIT:.3f} m", 588, int(row["nozzle"] - 25), 17,
                 "0xB4490F"),
            text(f"CLEARANCE {info['nozzle_clearance'] * 1000:.0f} mm", 700,
                 int(row["ground"] + 8), 17, "0x1C2024"),
        ]
    )
    pad_gap = (k.solve_leg_pose(0.0).A[0] - k.H_ANKLE - k.R_TANK) * 1000
    left = flatten("stowside", HALF)
    right = flatten(
        "stowgap", HALF, text(f"ZOOM - SOLE TO TANK {pad_gap:.0f} mm", 150, 40, 17)
    )
    split = WORK / "stowsplit.png"
    ffmpeg("-i", left, "-i", right, "-filter_complex",
           "[1]drawbox=x=0:y=0:w=3:h=ih:color=0x23272C:t=fill[r];[0][r]hstack", split)
    sheet(
        "ALR-18 'PHOENIX'  1.875 m  -  PHASE 1 BLOCKOUT",
        [
            (flatten("dep34", PANEL), "DEPLOYED 100% (3/4)"),
            (flatten("depside", PANEL, notes), "DEPLOYED 100% (SIDE + NOZZLE CLEARANCE)"),
            (flatten("depunder", PANEL), "DEPLOYED 100% (UNDERSIDE / NOZZLE)"),
            (flatten("p1", PANEL), "PHASE 1 UNLATCHED 60% (3/4)"),
            (flatten("stow34", PANEL), "STOWED 0% (3/4)"),
            (split, "STOWED 0% (SIDE + TANK/COLLAR GAP)"),
        ],
        3, OUT / "phase1_overview.png",
    )
    sheet(
        "ALR-18 'PHOENIX'  1.875 m  -  PHASE 1 CLOSEUPS",
        [
            (flatten("foot_dep", PANEL), "FOOTPAD & KNEE / BOOT \u2014 DEPLOYED 100%"),
            (flatten("foot_stow", PANEL), "FOOTPAD & KNEE / BOOT \u2014 STOWED 0%"),
            (flatten("hinge_dep", PANEL),
             "COLLAR SOCKET / HINGE / BELLOWS & HOSE \u2014 DEPLOYED 100%"),
            (flatten("hinge_stow", PANEL),
             "EMPTY SOCKET / STRADDLING GUSSET / BELLOWS \u2014 STOWED 0%"),
        ],
        2, OUT / "phase1_closeups.png",
    )


def compose_gif(name="phase1_anim.gif"):
    deploys = anim_deploys()
    w, h = ANIM_SIZE
    seq = WORK / "seq"
    shutil.rmtree(seq, ignore_errors=True)
    seq.mkdir()
    for i, q in enumerate(deploys):
        label = [
            text(k.phase_name(q), 14, h + 13, 18, "0xF2F4F6"),
            text(f"{q * 100:.0f}%", "w-tw-14", h + 11, 22, "0xF2F4F6"),
            f"drawbox=x=0:y={h}:w={max(2, round(w * q))}:h=4:color=0xE08A3C:t=fill",
        ]
        ffmpeg(
            "-f", "lavfi", "-i", f"color={BACKDROP}:s={w}x{h}", "-i", WORK / f"anim_{i:02d}.png",
            "-filter_complex",
            f"[0][1]overlay=format=rgb,pad={w}:{h + ANIM_BAR}:0:0:0x23272C,{','.join(label)}",
            "-frames:v", 1, WORK / f"cap_{i:02d}.png",
        )
    last, mid = len(deploys) - 1, N1 - 1
    down = [0] * 14 + list(range(1, mid)) + [mid] * 5 + list(range(mid + 1, last)) + [last] * 7
    order = down + down[::-1][:-7]
    for n, i in enumerate(order):
        (seq / f"{n:03d}.png").symlink_to(WORK / f"cap_{i:02d}.png")
    src = ("-framerate", FPS, "-i", seq / "%03d.png")
    pal = WORK / "palette.png"
    ffmpeg(*src, "-vf", "palettegen=max_colors=200:stats_mode=full", pal)
    ffmpeg(*src, "-i", pal, "-lavfi", "paletteuse=dither=bayer:bayer_scale=4:diff_mode=rectangle",
           "-loop", 0, OUT / name)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", default="all")
    ap.add_argument("--only", default="")
    ap.add_argument("--frames", default="", help="anim slice a:b of unique frames")
    ap.add_argument("--draft", action="store_true")
    args = ap.parse_args(sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else [])
    WORK.mkdir(parents=True, exist_ok=True)
    OUT.mkdir(exist_ok=True)
    if args.mode in ("check", "all"):
        run_checks()
    if args.mode in ("stills", "all"):
        render_stills(set(filter(None, args.only.split(","))), args.draft)
    if args.mode in ("anim", "all"):
        render_anim(args.draft, args.frames)
    if args.mode in ("compose", "sheets", "all"):
        compose_stills()
    if args.mode in ("compose", "gif", "all"):
        compose_gif()


if __name__ == "__main__":
    main()
