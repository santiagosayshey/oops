"""ALR-12 Phase 2 scene builder, PBR studio renderer and mesh-level verifier (Blender 4.2 LTS).

blender -t 3 --background --python-exit-code 1 --python builder.py -- MODE [--only NAME[,NAME]] [--preview]
  MODE = verify | parity | finishes | closeups | anim
Raw frames land in out/raw/; compose.py adds labels, grids and the GIF.
"""

from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import bpy  # noqa: E402
from mathutils import Matrix, Vector  # noqa: E402
from mathutils.bvhtree import BVHTree  # noqa: E402

import actuator  # noqa: E402
import cad  # noqa: E402
import collar  # noqa: E402
from compose import FRAMES, ORTHO, RAW  # noqa: E402
import footpad  # noqa: E402
import kinematics as K  # noqa: E402
import materials_pbr  # noqa: E402
import parity_scene  # noqa: E402
import primary_leg  # noqa: E402



def _link(name: str, me: bpy.types.Mesh | None, parent: bpy.types.Object | None = None) -> bpy.types.Object:
    ob = bpy.data.objects.new(name, me)
    bpy.context.scene.collection.objects.link(ob)
    ob.parent = parent
    return ob


# ============================================================================================
# Assembly
# ============================================================================================
class Assembly:
    """Leg geometry is authored once and instanced under exactly 8 azimuth roots."""

    def __init__(self, finish: str = "SlateGunmetal") -> None:
        self.mats: dict[str, bpy.types.Material] = {}
        self.meshes: set[bpy.types.Mesh] = set()
        self.root = _link("ALR12_Model", None)
        self.slim = self._add("Frame_SlimFlange", collar.slim_flange(), self.root)
        meshes = {
            "UpperClevis": collar.upper_clevis(), "CollarLugs": collar.lower_lugs(), "CompactRimless_Pad": collar.compact_saddle(),
            "UpperTube": primary_leg.upper_tube(), "InnerPiston": primary_leg.inner_piston(), "DustBoot": primary_leg.dust_boot(),
            "BootCuff": primary_leg.boot_cuff(), "WishboneSleeve": actuator.sleeve(),
            "WishboneRod": actuator.rod(), "Footpad": footpad.footpad(),
            **{f"HoseSeg_{i}": actuator.hose_link(i) for i in range(K.HOSE_LINKS)},
        }
        self.legs: dict[int, dict[str, bpy.types.Object]] = {}
        for az in K.AZIMUTHS:
            root = _link(f"Leg_{az:03d}", None, self.root)
            root.matrix_local = Matrix.Rotation(math.radians(az), 4, "Z")
            leg = {"root": root}
            for key in ("UpperClevis", "CollarLugs", "CompactRimless_Pad", "UpperTube"):
                leg[key] = self._add(f"{key}_{az:03d}", meshes[key], root)
            for key in ("InnerPiston", "DustBoot", "BootCuff"):
                leg[key] = self._add(f"{key}_{az:03d}", meshes[key], leg["UpperTube"])
            leg["AnkleGimbal"] = _link(f"AnkleGimbal_{az:03d}", None, leg["UpperTube"])
            leg["Footpad"] = self._add(f"Footpad_{az:03d}", meshes["Footpad"], leg["AnkleGimbal"])
            for i, tag in enumerate("LR"):
                leg[f"WishboneSleeve{i}"] = self._add(f"WishboneSleeve_{tag}_{az:03d}", meshes["WishboneSleeve"], root)
                leg[f"WishboneRod{i}"] = self._add(f"WishboneRod_{tag}_{az:03d}", meshes["WishboneRod"], root)
            for i in range(K.HOSE_LINKS):
                leg[f"HoseSeg_{i}"] = self._add(f"HoseSeg_{i}_{az:03d}", meshes[f"HoseSeg_{i}"], root)
            self.legs[az] = leg
        self.active: tuple[int, ...] = ()
        self.set_finish(finish)

    def _add(self, name: str, me: bpy.types.Mesh, parent: bpy.types.Object) -> bpy.types.Object:
        self.meshes.add(me)
        ob = _link(name, me, parent)
        return ob

    def set_finish(self, finish: str) -> None:
        """Swap every material slot; geometry, UVs and slot indices never change."""
        if finish not in self.mats:
            self.mats[finish] = materials_pbr.build(finish)
        for me in self.meshes:
            idx = [f.material_index for f in me.polygons]
            me.materials.clear()
            for key in cad.MATS:
                me.materials.append(self.mats[finish][key])
            me.polygons.foreach_set("material_index", idx)
            me.update()

    def configure(self, t: float, leg_count: int = 4, frame_style: str = "SlimFlange") -> K.Pose:
        """Pose every active leg at animation time t and apply the leg-count / frame switches."""
        pose = K.solve_pose(t)
        self.active = K.LAYOUTS[leg_count]
        slim = frame_style == "SlimFlange"
        self.slim.hide_render = self.slim.hide_viewport = not slim
        barrel, foot = Matrix(pose.barrel.matrix()), Matrix(pose.foot.matrix())
        for az, leg in self.legs.items():
            leg["UpperTube"].matrix_local = barrel
            leg["InnerPiston"].matrix_local = Matrix.Translation((0, 0, pose.leg_len))
            leg["DustBoot"].matrix_local = Matrix.Translation((0, 0, K.BOOT_W0)) @ Matrix.Diagonal((1, 1, pose.boot_len, 1))
            leg["BootCuff"].matrix_local = Matrix.Translation((0, 0, K.BOOT_W0 + pose.boot_len))
            leg["AnkleGimbal"].matrix_local = barrel.inverted() @ foot
            for i in (0, 1):
                leg[f"WishboneSleeve{i}"].matrix_local = Matrix(pose.sleeves[i].matrix())
                leg[f"WishboneRod{i}"].matrix_local = Matrix(pose.rods[i].matrix())
            for i, f in enumerate(pose.hose_frames):
                leg[f"HoseSeg_{i}"].matrix_local = Matrix(f.matrix())
            for key, ob in leg.items():
                off = az not in self.active or (key == "CompactRimless_Pad" and slim)
                ob.hide_render = ob.hide_viewport = off
        bpy.context.view_layer.update()
        return pose

    def visible(self) -> dict[str, bpy.types.Object]:
        out = {} if self.slim.hide_viewport else {"Frame_SlimFlange": self.slim}
        for az in self.active:
            out |= {f"{k}@{az}": o for k, o in self.legs[az].items() if o.type == "MESH" and not o.hide_viewport}
        return out


# ============================================================================================
# Mesh-level verification (real evaluated geometry, not envelopes)
# ============================================================================================
# Bodies captured by a pin, thread or mount: surfaces legitimately intersect.
JOINED = {frozenset(p) for p in (
    ("UpperTube", "UpperClevis"), ("UpperTube", "WishboneSleeve"), ("CollarLugs", "WishboneRod"), ("InnerPiston", "Footpad"),
    ("UpperTube", "DustBoot"), ("DustBoot", "BootCuff"), ("UpperTube", "HoseSeg_"), ("HoseSeg_", "HoseSeg_"), ("CollarLugs", "HoseSeg_"), ("Frame_SlimFlange", "CollarLugs"),
    ("CompactRimless_Pad", "CollarLugs"))}


def verify(asm: Assembly, extra: dict[str, bpy.types.Object]) -> dict:
    """BVH overlap test between all separate bodies, plus true min-Z, reach and triangle counts."""
    hits: dict[str, float] = {}
    report: dict = {"inverted_shells": []}     # cad.Part._merge raises on any inward-facing shell
    for count, style in ((4, "SlimFlange"), (4, "CompactRimless"), (3, "SlimFlange"), (6, "CompactRimless")):
        for i in range(0, 21, 1 if count == 4 and style == "SlimFlange" else 4):
            t = i / 20
            asm.configure(t, count, style)
            dg = bpy.context.evaluated_depsgraph_get()
            trees, lows, tris = {}, [], 0
            for name, ob in (asm.visible() | extra).items():
                ev = ob.evaluated_get(dg)
                me = ev.to_mesh()
                me.calc_loop_triangles()
                vs = [ob.matrix_world @ v.co for v in me.vertices]
                trees[name] = BVHTree.FromPolygons(vs, [tuple(x.vertices) for x in me.loop_triangles])
                if name not in extra:
                    tris += len(me.loop_triangles)
                    lows.append(min(v.z for v in vs))
                ev.to_mesh_clear()
            names = list(trees)
            for a_i, a in enumerate(names):
                for b in names[a_i + 1:]:
                    base = [n.split("@")[0].rstrip("0123456789") for n in (a, b)]
                    same_leg = "@" not in a or "@" not in b or a.split("@")[1] == b.split("@")[1]
                    if (a in extra and b in extra) or (same_leg and frozenset(base) in JOINED):
                        continue
                    if trees[a].overlap(trees[b]):
                        hits.setdefault(f"{count}/{style}: {a} x {b}", t)
            key = f"{count}/{style}"
            if i == 0:
                report[key] = {"tris": tris, "stowed_min_z": round(min(lows), 4)}
            if t in (0.5, 0.75, 1.0):
                report[key][f"reach_{int(t * 100)}"] = round(-min(lows), 4)
    report["intersections"] = hits
    return report


# ============================================================================================
# Studio
# ============================================================================================
def setup_render(samples: int) -> None:
    sc = bpy.context.scene
    sc.render.engine = "CYCLES"
    sc.cycles.device = "CPU"
    sc.cycles.samples = samples
    sc.cycles.use_adaptive_sampling = True
    sc.cycles.use_denoising = True
    sc.cycles.denoiser = "OPENIMAGEDENOISE"
    sc.cycles.max_bounces = 5
    sc.render.threads_mode = "FIXED"
    sc.render.threads = 3
    sc.render.use_persistent_data = True
    sc.render.film_transparent = True
    sc.render.image_settings.file_format = "PNG"
    sc.render.image_settings.color_mode = "RGBA"
    sc.view_settings.view_transform = "AgX"
    sc.view_settings.look = "AgX - Medium High Contrast"
    sc.view_settings.exposure = -0.45
    world = bpy.data.worlds.new("Studio")
    world.use_nodes = True
    nt = world.node_tree          # soft overhead gradient so satin metal has something to reflect
    co, sep, rmp = nt.nodes.new("ShaderNodeTexCoord"), nt.nodes.new("ShaderNodeSeparateXYZ"), nt.nodes.new("ShaderNodeValToRGB")
    nt.links.new(co.outputs["Generated"], sep.inputs[0])
    nt.links.new(sep.outputs[2], rmp.inputs[0])
    rmp.color_ramp.elements[0].color, rmp.color_ramp.elements[1].color = (0.50, 0.51, 0.53, 1.0), (1.0, 1.0, 1.0, 1.0)
    nt.links.new(rmp.outputs[0], nt.nodes["Background"].inputs[0])
    nt.nodes["Background"].inputs[1].default_value = 0.85
    sc.world = world


def add_light(name: str, loc: tuple[float, float, float], size: float, power: float, target: tuple[float, float, float] = (0, 0, 0.2)) -> None:
    data = bpy.data.lights.new(name, "AREA")
    data.size, data.energy = size, power
    ob = bpy.data.objects.new(name, data)
    bpy.context.scene.collection.objects.link(ob)
    ob.location = loc
    ob.rotation_euler = (Vector(target) - Vector(loc)).to_track_quat("-Z", "Y").to_euler()


class Studio:
    """Camera and seamless deck, both re-aimed per shot."""

    def __init__(self) -> None:
        self.cam = bpy.data.objects.new("Cam", bpy.data.cameras.new("Cam"))
        bpy.context.scene.collection.objects.link(self.cam)
        bpy.context.scene.camera = self.cam
        me = bpy.data.meshes.new("Floor")
        me.from_pydata([(-200, -200, 0), (200, -200, 0), (200, 200, 0), (-200, 200, 0)], [], [(0, 1, 2, 3)])
        self.floor = _link("Floor", me)
        m = bpy.data.materials.new("deck")
        m.use_nodes = True
        b = m.node_tree.nodes["Principled BSDF"]
        b.inputs["Base Color"].default_value = (0.40, 0.41, 0.43, 1.0)
        b.inputs["Roughness"].default_value = 0.85
        me.materials.append(m)

    def shoot(self, name: str, size: tuple[int, int], target: tuple[float, float, float], direction: tuple[float, float, float],
              dist: float, lens: float = 70.0, ortho: float | None = None, floor_z: float | None = None) -> None:
        """Render one shot. floor_z=None hides the deck (elevation and underside views)."""
        d = Vector(direction).normalized()
        self.cam.location = Vector(target) + d * dist
        self.cam.rotation_euler = (-d).to_track_quat("-Z", "Y").to_euler()
        c = self.cam.data
        c.type = "ORTHO" if ortho else "PERSP"
        if ortho:
            c.ortho_scale = ortho
        c.lens, c.clip_end = lens, 100.0
        self.floor.hide_render = floor_z is None
        self.floor.location.z = floor_z if floor_z is not None else -5.0
        r = bpy.context.scene.render
        r.resolution_x, r.resolution_y, r.resolution_percentage = *size, 100
        r.filepath = str(RAW / f"{name}.png")
        bpy.ops.render.render(write_still=True)


def polar(az: float, el: float) -> tuple[float, float, float]:
    a, e = math.radians(az), math.radians(el)
    return (math.cos(e) * math.cos(a), math.cos(e) * math.sin(a), math.sin(e))


WIDE = (960, 640)
HERO = polar(-63, 13)


def shots_parity(asm: Assembly, st: Studio, want) -> None:
    live: list[parity_scene.LiveLeg] = []
    if want("q1") or want("q2"):
        live = [parity_scene.LiveLeg("Ground/restock-leg-2.mu", 1.25, *LT1), parity_scene.LiveLeg("Ground/restock-leg-3.mu", 1.25, *LT2)]

    def stage(deck: float, deployed: bool) -> None:
        a, b = ((2.45, -0.75), (3.35, -0.10)) if deployed else ((1.60, -0.45), (2.45, 0.10))
        live[0].place(a, math.radians(-35), deck, deployed)
        live[1].place(b, math.radians(-35), deck, deployed)

    if want("q1"):
        pose = asm.configure(0.75)
        stage(-pose.reach, True)
        st.shoot("q1", WIDE, (0.95, 0.0, 0.36), HERO, 16.0, 88, floor_z=-pose.reach)
    if want("q2"):
        asm.configure(0.0)
        stage(K.TERRIER_EXIT_Z - 0.02, False)
        st.shoot("q2", WIDE, (0.85, 0.0, 0.52), HERO, 16.0, 106, floor_z=K.TERRIER_EXIT_Z - 0.02)
    for leg in live:
        leg.show(False)
    if want("q3"):
        asm.set_finish("RestockWhite")
        pose = asm.configure(0.75)
        st.shoot("q3", WIDE, (0, 0, -0.02), HERO, 15.0, 104, floor_z=-pose.reach)
        asm.set_finish("SlateGunmetal")
    if want("q4a"):
        asm.configure(0.75)
        st.shoot("q4a", (480, 640), (0, 0, ORTHO["q4a"][1]), polar(-45, 0), 20, ortho=ORTHO["q4a"][0])
    if want("q4b"):
        asm.configure(0.75)
        st.shoot("q4b", (480, 640), (0.10, 0.0, -0.22), polar(-78, -30), 12.0, 118)


def shots_finishes(asm: Assembly, st: Studio, want) -> None:
    for name in materials_pbr.FINISHES:
        if want(name):
            asm.set_finish(name)
            pose = asm.configure(0.75)
            st.shoot(f"fin_{name}", WIDE, (0, 0, 0.33), HERO, 15.0, 86, floor_z=-pose.reach)


def shots_closeups(asm: Assembly, st: Studio, want) -> None:
    size = (800, 600)
    if want("c1"):
        pose = asm.configure(0.75)
        st.shoot("c1", size, pose.barrel.pt((0, 0, 1.30)), polar(-52, 24), 4.1, 132, floor_z=-pose.reach)
    if want("c2"):
        pose = asm.configure(0.0)
        st.shoot("c2", size, pose.barrel.pt((0, 0, 1.14)), polar(-60, 8), 3.0, 132)
        st.shoot("c2i", (270, 270), (0.70, 0, pose.foot.o[2]), polar(-90, 0), 3.0, ortho=0.37)
    if want("c3"):
        asm.configure(0.75)
        st.shoot("c3", size, (0.97, 0.10, -0.09), polar(60, 5), 4.4, 112)
        hx, hy, hz = K.HOSE_COLLAR
        st.shoot("c3i", (270, 270), (hx, hy, hz - 0.035), polar(22, 12), 3.0, ortho=0.25)
    if want("c4"):
        asm.configure(0.0)
        st.shoot("c4", size, (0.60, 0.12, 0.59), polar(38, 8), 6.1, 112)


def shots_anim(asm: Assembly, st: Studio, want) -> None:
    for i, t in enumerate(FRAMES):
        if want(f"f{i:02d}"):
            asm.configure(t)
            st.shoot(f"f{i:02d}", (640, 480), (0, 0, 0.16), polar(-58, 11), 15.0, 88, floor_z=-1.27)


# (rest tilt, (stowed frame, deployed frame)) that stands each live leg foot-down on the deck.
LT1 = ((math.radians(22.0), 0.0, 0.0), (1, 55))
LT2 = ((math.radians(35.0), 0.0, 0.0), (1, 56))


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("mode", choices=("verify", "parity", "finishes", "closeups", "anim"))
    ap.add_argument("--only", default="")
    ap.add_argument("--preview", action="store_true")
    args = ap.parse_args(sys.argv[sys.argv.index("--") + 1:])
    only = set(filter(None, args.only.split(",")))
    RAW.mkdir(parents=True, exist_ok=True)

    bpy.ops.wm.read_factory_settings(use_empty=True)
    asm = Assembly()
    refs = {o.name: o for o in parity_scene.tank() + parity_scene.terrier()}
    if args.mode == "verify":
        rep = verify(asm, refs)
        (HERE / "out" / "mesh_verify.json").write_text(json.dumps(rep, indent=2))
        sys.stdout.write(json.dumps(rep, indent=2) + "\n")
        if rep["intersections"] or rep["inverted_shells"]:
            raise SystemExit(1)
        return
    setup_render(12 if args.preview else (22 if args.mode == "anim" else 56))
    add_light("Key", (4.5, -6.5, 6.5), 2.6, 1050)
    add_light("Fill", (-6.5, -4.0, 2.5), 5.0, 260)
    add_light("Rim", (-2.0, 7.0, 5.0), 3.0, 800)
    st = Studio()
    shots = {"parity": shots_parity, "finishes": shots_finishes, "closeups": shots_closeups, "anim": shots_anim}[args.mode]
    shots(asm, st, lambda n: not only or n in only)


if __name__ == "__main__":
    main()
