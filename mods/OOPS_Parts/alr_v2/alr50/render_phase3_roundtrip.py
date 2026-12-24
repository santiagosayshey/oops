"""ALR-50 proof renders: everything here is the RE-IMPORTED .mu with its baked PNGs, next to live ReStock parts.

blender -t 3 --background --python-exit-code 1 --python render_phase3_roundtrip.py -- shots h9,b1,b4 [--draft]
blender -t 3 ... -- frames 0/5 [--draft]      every fifth GIF frame, starting at 0 (run the five shares side by side)
blender ... -- sheets                         captions, contact sheets and the GIF from the rendered PNGs
"""

from __future__ import annotations

import logging
import math
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import addon_utils  # noqa: E402
import bmesh  # noqa: E402
import bpy  # noqa: E402
from mathutils import Matrix, Vector  # noqa: E402

import bake_phase3 as BK  # noqa: E402
import export_mu as X  # noqa: E402
import kinematics as K  # noqa: E402
import materials_pbr as M  # noqa: E402
import render_phase1 as P1  # noqa: E402
import render_phase2 as P2  # noqa: E402

LOG = logging.getLogger("alr50")
OUT, RAW, polar = P1.OUT, P1.RAW, P1.polar
STOW, DEP = X.FRAME_1, X.FRAME_0
TANK_TURN = 45.0  # the live black/white tank has raceway pods on 0/90/180/270; 45 deg puts them between the legs
BAR_H = 3.34
BOTTOM = ((0.0, 0.0, -30.0), (0.0, 0.0, -2.0))
SIDE = (0.0, -60.0, -1.35)
# key -> (scene, mount, frame, eye, target, lens or -ortho width, (w, h), caption)
SHOTS: dict[str, tuple] = {
    # bay tiles: the ALR-37 render_mounts.py camera, lights, exposure and shader stand-in, scaled 5.00 / 3.75
    "h9": ("bay", "9x", STOW, (3.333, -9.333, K.Z_AFT - 8.0), (0.08, 0.0, K.Z_AFT + 2.16), 54.0, (1200, 1200), "9x OCTAWEB   re-imported .mu + baked PNGs"),
    "b1": ("bay", "1x", STOW, *BOTTOM, -6.067, (600, 600), "1x SINGLE"),
    "b4": ("bay", "4x", STOW, *BOTTOM, -6.067, (600, 600), "4x QUAD"),
    "b5": ("bay", "5x", STOW, *BOTTOM, -6.067, (600, 600), "5x PENT (1+4)"),
    "b7": ("bay", "7x", STOW, *BOTTOM, -6.067, (600, 600), "7x HEX (1+6)   outer ring r 1.72 m"),
    "s1": ("parity", "9x", STOW, SIDE, (0.0, 0.0, -1.35), -14.6, (960, 800), "STOWED   nose tucks 1.02 m onto a live ReStock 5 m tank (turned 45 deg)"),
    "s2": ("parity", "9x", DEP, SIDE, (0.0, 0.0, -1.35), -14.6, (960, 800), "DEPLOYED   45 deg stance, orange bar = 3.34 m Mastodon height"),
    "s3": ("nose", "9x", STOW, (6.6, -6.2, 4.6), (2.15, -0.35, 2.75), 48.0, (960, 640), "NOSE TUCK   24 mm off the tank skin"),
    "s4": ("plate", "9x", STOW, polar(15.0, -62.0, -12.5), (3.0, 1.0, -2.2), 50.0, (960, 640), "9x BAY beside live ReStock EP-50"),
}


def png_material(diffuse: str, normal: str) -> bpy.types.Material:
    """KSP/Bumped Specular stand-in, identical to the one the live ReStock parts use."""
    mat = bpy.data.materials.new("ALR50_FromPNG")
    g = M.Net(mat)
    dif = bpy.data.images.load(str(BK.STAGE / f"{diffuse}.png"))
    dif.alpha_mode = "CHANNEL_PACKED"
    nrm = bpy.data.images.load(str(BK.STAGE / f"{normal}.png"))
    nrm.colorspace_settings.name = "Non-Color"
    tex, bump = g.node("ShaderNodeTexImage", image=dif), g.node("ShaderNodeTexImage", image=nrm)
    metal = g.node("ShaderNodeMath", {0: g.ramp(tex.outputs["Alpha"], 0.30, 0.42), 1: 0.0}, operation="MULTIPLY", name="METAL")
    bsdf = g.node("ShaderNodeBsdfPrincipled", {
        "Base Color": tex.outputs["Color"], "Roughness": g.math("SUBTRACT", 1.0, tex.outputs["Alpha"], clamp=True),
        "Metallic": metal.outputs[0], "Specular IOR Level": 0.5, "Normal": g.node("ShaderNodeNormalMap", {"Color": bump.outputs[0]}).outputs[0]})
    # KSP culls back faces: anything seen from behind turns magenta here instead of quietly looking fine
    flag = g.node("ShaderNodeEmission", {"Color": (1.0, 0.0, 0.8, 1.0), "Strength": 2.0})
    mix = g.node("ShaderNodeMixShader", {0: g.node("ShaderNodeNewGeometry").outputs["Backfacing"], 1: bsdf.outputs[0], 2: flag.outputs[0]})
    g.put(g.node("ShaderNodeOutputMaterial").inputs["Surface"], mix.outputs[0])
    return mat


def import_export() -> dict[str, bpy.types.Object]:
    from io_object_mu.import_mu import import_mu  # type: ignore[import-not-found]

    scene = bpy.context.scene
    scene.frame_start, scene.frame_end, scene.render.fps = X.FRAME_0, X.FRAME_1, X.FPS
    coll = bpy.data.collections.new("RoundTrip")
    scene.collection.children.link(coll)
    root, _ = import_mu(coll, str(X.MU), True, False)
    root.location = (0.0, 0.0, 0.0)
    found: dict[str, bpy.types.Object] = {}
    for o in (root, *root.children_recursive):  # parents first, so transforms win over their component children
        found.setdefault(o.name.split("∧")[0].split(".")[0], o)
        o.hide_render = True
    legs = {f"{a:03d}" for a in K.LEG_SETS[4]}
    mat = png_material(X.DIFF_DEFAULT, X.NRM)
    for name, o in found.items():
        if o.type == "MESH" and not name.lower().startswith("col_"):
            o.hide_render = not (name in ("TankShell_4x", "AftBulkhead") or name.rsplit("_", 1)[-1] in legs)
            o.data.materials.clear()
            o.data.materials.append(mat)
    return found


def check_import(found: dict[str, bpy.types.Object]) -> None:
    """Blender-side check on the re-imported file: sole height, stow result and nose height."""
    scene = bpy.context.scene

    def zs(names: list[str]) -> list[float]:
        bpy.context.view_layer.update()
        return [(found[n].matrix_world @ v.co).z for n in names for v in found[n].data.vertices]

    blades = [f"BladeBeam_{a:03d}" for a in K.LEG_AZIMUTHS]
    scene.frame_set(DEP)
    down = min(zs(blades))
    scene.frame_set(STOW)
    up = zs(blades)
    LOG.info("re-import: sole %.4f (want %.4f), stowed %.4f..%.4f (rim %.4f, top %.4f)", down, K.Z_SOLE_DEPLOYED, min(up), max(up),
             K.Z_AFT, K.Z_TOP)
    if abs(down - K.Z_SOLE_DEPLOYED) > 1e-3 or min(up) < K.Z_AFT or abs(max(up) - K.Z_TOP - 1.02) > 0.01:
        raise RuntimeError("re-imported pose does not match the kinematics")


def flat_colour(name: str, rgb: tuple[float, float, float]) -> bpy.types.Material:
    mat = bpy.data.materials.new(name)
    g = M.Net(mat)
    g.put(g.node("ShaderNodeOutputMaterial").inputs["Surface"],
          g.node("ShaderNodeEmission", {"Color": (*rgb, 1.0), "Strength": 1.0}).outputs[0])
    return mat


def solid(name: str, lo: K.Vec3, hi: K.Vec3, mat: bpy.types.Material) -> bpy.types.Object:
    bm = bmesh.new()
    size, mid = [b - a for a, b in zip(lo, hi)], [(a + b) / 2 for a, b in zip(lo, hi)]
    bmesh.ops.create_cube(bm, size=1.0, matrix=Matrix.Translation(mid) @ Matrix.Diagonal((*size, 1.0)))
    mesh = bpy.data.meshes.new(name)
    bm.to_mesh(mesh)
    bm.free()
    mesh.materials.append(mat)
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.scene.collection.objects.link(obj)
    return obj


# direction toward the light, power, angular size: alr37/render_mounts.py studio(underside=True)
BAY_SUNS = (((-0.75, 0.50, 0.62), 3.6, 7.0), ((0.8, 0.3, 0.45), 0.6, 25.0), ((0.2, 0.6, -0.9), 2.0, 10.0))


def sun(name: str, aim: K.Vec3, power: float, soft: float) -> bpy.types.Object:
    data = bpy.data.lights.new(name, "SUN")
    data.energy, data.angle = power, math.radians(soft)
    obj = bpy.data.objects.new(name, data)
    obj.rotation_euler = Vector(aim).to_track_quat("-Z", "Y").to_euler()
    bpy.context.scene.collection.objects.link(obj)
    return obj


def bay_world(scene: bpy.types.Scene) -> None:
    """Dim sky for lighting, plain dark backdrop for the camera."""
    bpy.data.objects["Key"]["studio"] = scene.world
    world = bpy.data.worlds.new("Bay")
    world.use_nodes = True
    g = M.Net(world)
    sky = g.node("ShaderNodeBackground", {0: (0.86, 0.89, 0.94, 1.0), 1: 0.32})
    back = g.node("ShaderNodeBackground", {0: M.linear((38, 42, 47)), 1: 1.0})
    mix = g.node("ShaderNodeMixShader", {0: g.node("ShaderNodeLightPath").outputs[0], 1: sky.outputs[0], 2: back.outputs[0]})
    g.put(g.node("ShaderNodeOutputWorld").inputs[0], mix.outputs[0])


def build_scene() -> tuple[dict[str, bpy.types.Object], dict[str, list[bpy.types.Object]]]:
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    addon_utils.enable("io_object_mu", default_set=False, persistent=False)
    tank = P2.import_restock("FuelTank/restock-fueltank-5-3.mu", ("5mSmallBlackWhite",), "FuelTank", "restock-fueltank-5-1", 0.35)
    tank.location = (0.0, 0.0, K.Z_TOP + 1.875 + 0.002)
    tank.rotation_euler = (0.0, 0.0, math.radians(TANK_TURN))
    plate = P2.import_restock("Coupling/restock-engineplate-5-1.mu", ("Boattail-5-White", "N9"), "Coupling", "restock-engineplates-1", 0.35)
    plate.location = (6.6, 0.0, K.Z_BULKHEAD)
    found = import_export()
    check_import(found)
    P1.setup_world(scene)
    scene.cycles.use_auto_tile = False
    ground = solid("Ground", (-60, -60, K.Z_SOLE_DEPLOYED - 0.5), (60, 60, K.Z_SOLE_DEPLOYED), P1.ground_material())
    orange = flat_colour("Gauge", (0.9, 0.22, 0.02))
    z = K.Z_BULKHEAD
    bar = [solid("Gauge", (1.55, -7.0, z - BAR_H), (1.65, -6.9, z), orange),
           solid("GaugeFoot", (-2.2, 3.0, z - BAR_H), (2.2, 3.1, z - BAR_H + 0.05), orange),
           solid("GaugeTop", (1.35, -7.0, z - 0.05), (1.85, -6.9, z), orange)]
    bar.append(solid("GroundEdge", (-40.0, 7.0, K.Z_SOLE_DEPLOYED - 0.05), (40.0, 7.1, K.Z_SOLE_DEPLOYED + 0.004), flat_colour("Edge", (0.05, 0.05, 0.06))))
    cam = bpy.data.objects.new("Cam", bpy.data.cameras.new("Cam"))
    scene.collection.objects.link(cam)
    scene.camera = cam
    cam.data.clip_end = 300.0
    P1.area_light("Key", polar(17.0, -62.0, 13.0), (0, 0, -1), 6.0, 9000)
    P1.area_light("Fill", polar(18.0, 25.0, 3.0), (0, 0, -2), 12.0, 900)
    P1.area_light("Rim", polar(17.0, 165.0, 12.0), (0, 0, 0), 8.0, 5000)
    P1.area_light("UnderKey", (8.5, -4.5, -8.0), (0, 0, -2.3), 1.2, 2300)
    P1.area_light("UnderRim", (-7.0, 6.0, -11.0), (0, 0, -2.2), 3.0, 700)
    bay_world(scene)
    suns = [sun(f"Bay{i}", *spec) for i, spec in enumerate(BAY_SUNS)]
    live = {"suns": suns, "areas": [bpy.data.objects[n] for n in ("Key", "Fill", "Rim")], "tank": [o for o in tank.children_recursive if not o.hide_render], "plate": [o for o in plate.children_recursive if not o.hide_render],
            "ground": [ground], "bar": bar, "under": [bpy.data.objects["UnderKey"], bpy.data.objects["UnderRim"]]}
    return found, live


SCENES = {"bay": {"suns"}, "parity": {"tank", "ground", "bar", "areas"}, "nose": {"tank", "ground", "areas"}, "plate": {"plate", "under", "areas"},
          "anim": {"tank", "ground", "areas"}}


def shoot(found, live, kind: str, mount: str, frame: float, eye, target, lens: float, size: tuple[int, int], samples: int, path: Path) -> None:
    scene, cam = bpy.context.scene, bpy.context.scene.camera
    scene.frame_set(int(frame), subframe=frame - int(frame))
    for key, objs in live.items():
        for o in objs:
            o.hide_render = key not in SCENES[kind] or (key == "bar" and frame != DEP)
    for p in K.ENGINE_MOUNTS:
        found[f"MountPlate_{p}"].hide_render = p != mount
    scene.world = bpy.data.worlds["Bay"] if kind == "bay" else live["areas"][0]["studio"]
    scene.view_settings.exposure = -0.15 if kind == "bay" else -0.45
    shader = bpy.data.materials["ALR50_FromPNG"].node_tree.nodes
    shader["METAL"].inputs[1].default_value = 0.45 if kind == "bay" else 0.0
    if kind != "bay":
        world = scene.world.node_tree.nodes["Background"]
        world.inputs["Strength"].default_value = 0.55 if kind == "plate" else P1.SKY_STRENGTH
        world.inputs["Color"].default_value = (*((0.40, 0.42, 0.45) if kind == "plate" else P1.SKY), 1.0)
    cam.location = eye
    look = Vector(target) - Vector(eye)
    # plan views: Unity +Z (Blender +Y) up on the page
    cam.rotation_euler = (math.pi, 0.0, 0.0) if abs(look.x) + abs(look.y) < 1e-6 else look.to_track_quat("-Z", "Y").to_euler()
    cam.data.type = "ORTHO" if lens < 0 else "PERSP"
    if lens < 0:
        cam.data.ortho_scale = -lens
    else:
        cam.data.lens = lens
    scene.render.resolution_x, scene.render.resolution_y = size
    scene.cycles.samples = samples
    scene.render.filepath = str(path)
    bpy.ops.render.render(write_still=True)


def caption(key: str, w: int, h: int, font: int) -> str:
    bar = font * 2
    return (f"scale={w}:{h},drawbox=x=0:y={h - bar}:w={w}:h={bar}:color=0x1c1f24@0.88:t=fill,"
            + P1.drawtext(SHOTS[key][-1], key, str(font), f"{h - bar}+({bar}-text_h)/2", font)
            + f",drawbox=x=0:y=0:w={w}:h={h}:color=0x1c1f24:t=2")


def tile(keys: dict[str, tuple[int, int, int, int]], font: int, name: str) -> None:
    """keys: shot -> (x, y, w, h)."""
    inputs = [a for k in keys for a in ("-i", str(RAW / f"{k}.png"))]
    chains = [f"[{i}:v]{caption(k, w, h, font)}[v{i}]" for i, (k, (_, _, w, h)) in enumerate(keys.items())]
    where = "|".join(f"{x}_{y}" for x, y, _, _ in keys.values())
    graph = ";".join(chains) + ";" + "".join(f"[v{i}]" for i in range(len(keys))) + f"xstack=inputs={len(keys)}:layout={where}[out]"
    P1.ffmpeg(*inputs, "-filter_complex", graph, "-map", "[out]", "-frames:v", "1", "-update", "1", str(OUT / name))


GIF_CAM = (polar(27.0, -25.0, 1.4), (0.0, 0.0, -0.85), 42.0)


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="ALR50 %(message)s", stream=sys.stdout)
    argv = sys.argv[sys.argv.index("--") + 1:]
    draft = "--draft" in argv
    RAW.mkdir(parents=True, exist_ok=True)
    times = P1.gif_times(34)
    if argv[0] == "sheets":
        tile({"h9": (0, 0, 1200, 1200), "b1": (1200, 0, 600, 600), "b4": (1800, 0, 600, 600), "b5": (1200, 600, 600, 600),
              "b7": (1800, 600, 600, 600)}, 19, "mounts_roundtrip_grid.png")
        tile({"s1": (0, 0, 960, 800), "s2": (960, 0, 960, 800), "s3": (0, 800, 960, 640), "s4": (960, 800, 960, 640)}, 19,
             "parity_roundtrip_sheet.png")
        if len(argv) > 1:
            P1.make_gif(times, 14, "alr50_longleg_deploy.gif")
        return
    found, live = build_scene()
    if argv[0] == "shots":
        for key in argv[1].split(","):
            kind, mount, frame, eye, target, lens, size, _ = SHOTS[key]
            res = tuple(s // 2 for s in size) if draft else size
            shoot(found, live, kind, mount, frame, eye, target, lens, res, 12 if draft else 56, RAW / f"{key}.png")
    else:
        first, share = (int(v) for v in argv[1].split("/"))
        for i in range(first, len(times), share):
            frame = X.FRAME_0 + (1.0 - times[i]) * (X.FRAME_1 - X.FRAME_0)
            shoot(found, live, "anim", "9x", frame, *GIF_CAM, (640, 480), 20, RAW / f"g{i:03d}.png")
    LOG.info("done")


if __name__ == "__main__":
    main()
