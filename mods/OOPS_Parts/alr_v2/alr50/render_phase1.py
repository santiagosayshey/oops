"""ALR-50 Phase 1 renders: overview sheet, close-up sheet and 3-stage GIF (Cycles CPU, 3 threads).

blender -t 3 --background --python-exit-code 1 --python render_phase1.py -- [--draft] [--only overview,closeups,anim]
        [--shots o1,c3]
"""

from __future__ import annotations

import argparse
import logging
import math
from pathlib import Path
import subprocess
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import bpy  # noqa: E402
from mathutils import Vector  # noqa: E402

import builder  # noqa: E402
import kinematics as K  # noqa: E402

OUT = HERE / "out"
RAW = OUT / "raw"
FFMPEG = "/usr/bin/ffmpeg"
FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
SKY = (0.70, 0.72, 0.75)
SKY_STRENGTH = 1.2
LOG = logging.getLogger("alr50")

Vec3 = tuple[float, float, float]


def polar(radius: float, az_deg: float, z: float) -> Vec3:
    a = math.radians(az_deg)
    return (radius * math.cos(a), radius * math.sin(a), z)


HERO = (polar(21.0, -25.0, 1.6), (0.0, 0.0, -0.75), 50.0)
# key -> (t, camera, target, lens, ground visible, caption)
OVERVIEW: dict[str, tuple[float, Vec3, Vec3, float, bool, str]] = {
    "o1": (1.00, *HERO, True, "1  DEPLOYED 100%"),
    "o2": (K.T_STAGE1, *HERO, True, "2  STAGE 1 (70%)  pushers in frames"),
    "o3": (K.T_STAGE2, *HERO, True, "3  STAGE 2 (45%)  frames flush"),
    "o4": (0.00, *HERO, True, "4  STOWED 0%  blades cover pockets"),
    "o5": (1.00, (0.0, -27.0, -2.2), (0.0, 0.0, -0.55), 70.0, True, "5  SIDE PROFILE  45 deg stance, flat soles"),
    "o6": (1.00, polar(12.5, -38.0, -14.5), (0.0, 0.0, -2.9), 50.0, False, "6  AFT BULKHEAD  7x cluster mount"),
}
CLOSEUPS: dict[str, tuple[float, Vec3, Vec3, float, bool, str]] = {
    "c1": (1.00, (8.1, -3.3, -3.60), (4.95, 0.0, -4.55), 50.0, True, "1  OBLIQUE SOLE  deployed, flat on ground"),
    "c2": (0.00, (5.9, -3.5, 2.9), (2.70, 0.0, 1.70), 50.0, True, "2  SAME SOLE  stowed, leading-edge ramp"),
    "c3": (1.00, (8.3, -9.0, 1.1), (3.20, 0.0, -1.65), 40.0, True, "3  HINGE BAY + OPEN FRAME + PUSHER IN SADDLE"),
    "c4": (0.00, (8.8, -5.6, 0.5), (2.55, 0.15, -0.42), 37.0, True, "4  STOWED  pocket covered, 0 below aft rim"),
}


def setup_world(scene: bpy.types.Scene) -> None:
    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.cycles.use_denoising = True
    scene.cycles.denoiser = "OPENIMAGEDENOISE"
    scene.cycles.max_bounces = 6
    scene.cycles.use_adaptive_sampling = True
    scene.render.threads_mode = "FIXED"
    scene.render.threads = 3
    scene.render.use_persistent_data = True
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGB"
    scene.view_settings.view_transform = "AgX"
    scene.view_settings.look = "AgX - Medium High Contrast"
    scene.view_settings.exposure = -0.45
    world = bpy.data.worlds.new("Studio")
    scene.world = world
    world.use_nodes = True
    bg = world.node_tree.nodes["Background"]
    bg.inputs["Color"].default_value = (*SKY, 1.0)
    bg.inputs["Strength"].default_value = SKY_STRENGTH


def area_light(name: str, loc: Vec3, target: Vec3, size: float, watts: float) -> None:
    data = bpy.data.lights.new(name, "AREA")
    data.size, data.energy = size, watts
    obj = bpy.data.objects.new(name, data)
    obj.location = loc
    obj.rotation_euler = (Vector(target) - Vector(loc)).to_track_quat("-Z", "Y").to_euler()
    obj.visible_camera = False
    bpy.context.scene.collection.objects.link(obj)


def ground_material() -> bpy.types.Material:
    """Matte deck with a 1 m grid that dissolves into the backdrop."""
    mat = bpy.data.materials.new("Ref_Deck")
    mat.use_nodes = True
    nt = mat.node_tree
    nodes, links = nt.nodes, nt.links

    def math_node(op: str, a, b: float | None = None, c: float | None = None):
        node = nodes.new("ShaderNodeMath")
        node.operation = op
        for i, v in enumerate((a, b, c)):
            if v is None:
                continue
            if isinstance(v, (int, float)):
                node.inputs[i].default_value = v
            else:
                links.new(v, node.inputs[i])
        return node.outputs[0]

    pos = nodes.new("ShaderNodeSeparateXYZ")
    links.new(nodes.new("ShaderNodeNewGeometry").outputs["Position"], pos.inputs[0])
    lines = [math_node("LESS_THAN", math_node("PINGPONG", pos.outputs[i], 0.5), 0.010) for i in (0, 1)]
    grid = math_node("MAXIMUM", lines[0], lines[1])
    mix = nodes.new("ShaderNodeMix")
    mix.data_type = "RGBA"
    links.new(grid, mix.inputs["Factor"])
    mix.inputs["A"].default_value = (0.42, 0.43, 0.45, 1.0)
    mix.inputs["B"].default_value = (0.24, 0.25, 0.27, 1.0)
    bsdf = nodes["Principled BSDF"]
    bsdf.inputs["Roughness"].default_value = 0.9
    bsdf.inputs["Specular IOR Level"].default_value = 0.1
    links.new(mix.outputs["Result"], bsdf.inputs["Base Color"])
    rad = nodes.new("ShaderNodeVectorMath")
    rad.operation = "LENGTH"
    links.new(nodes["Separate XYZ"].inputs[0].links[0].from_socket, rad.inputs[0])
    fade = nodes.new("ShaderNodeMapRange")
    fade.interpolation_type = "SMOOTHSTEP"
    fade.inputs["From Min"].default_value, fade.inputs["From Max"].default_value = 9.0, 30.0
    links.new(rad.outputs["Value"], fade.inputs["Value"])
    emit = nodes.new("ShaderNodeEmission")
    emit.inputs["Color"].default_value = (*SKY, 1.0)
    emit.inputs["Strength"].default_value = SKY_STRENGTH
    blend = nodes.new("ShaderNodeMixShader")
    links.new(fade.outputs["Result"], blend.inputs[0])
    links.new(bsdf.outputs[0], blend.inputs[1])
    links.new(emit.outputs[0], blend.inputs[2])
    links.new(blend.outputs[0], nodes["Material Output"].inputs["Surface"])
    return mat


def render(scene: bpy.types.Scene, asm: builder.Assembly, shot, size: tuple[int, int], samples: int,
           path: Path) -> None:
    t, cam_pos, target, lens, ground, _ = shot
    builder.set_state(asm, t)
    asm.props["ground"].hide_render = not ground
    cam = scene.camera
    cam.location = cam_pos
    cam.rotation_euler = (Vector(target) - Vector(cam_pos)).to_track_quat("-Z", "Y").to_euler()
    cam.data.lens = lens
    scene.render.resolution_x, scene.render.resolution_y = size
    scene.cycles.samples = samples
    scene.render.filepath = str(path)
    bpy.ops.render.render(write_still=True)


def ffmpeg(*args: str) -> None:
    subprocess.run([FFMPEG, "-y", "-v", "error", *args], check=True)


def drawtext(text: str, tag: str, x: str, y: str, size: int, color: str = "white") -> str:
    """Caption through a textfile so '%' and punctuation stay literal."""
    path = RAW / f"cap_{tag}.txt"
    path.write_text(text)
    return f"drawtext=fontfile={FONT}:textfile={path}:expansion=none:x={x}:y={y}:fontsize={size}:fontcolor={color}"


def contact_sheet(shots, size: tuple[int, int], cols: int, name: str, font: int) -> None:
    w, h = size
    bar = font * 2
    chains, inputs = [], []
    for i, (key, shot) in enumerate(shots.items()):
        inputs += ["-i", str(RAW / f"{key}.png")]
        chains.append(f"[{i}:v]scale={w}:{h},drawbox=x=0:y={h - bar}:w={w}:h={bar}:color=0x1c1f24@0.88:t=fill,"
                      + drawtext(shot[5], key, str(font), f"{h - bar}+({bar}-text_h)/2", font)
                      + f",drawbox=x=0:y=0:w={w}:h={h}:color=0x1c1f24:t=2[v{i}]")
    layout = "|".join(f"{(i % cols) * w}_{(i // cols) * h}" for i in range(len(shots)))
    joined = "".join(f"[v{i}]" for i in range(len(shots)))
    graph = ";".join(chains) + f";{joined}xstack=inputs={len(shots)}:layout={layout}[out]"
    ffmpeg(*inputs, "-filter_complex", graph, "-map", "[out]", "-frames:v", "1", "-update", "1", str(OUT / name))


def gif_times(count: int) -> list[float]:
    """Even sweep that lands exactly on the stage boundaries."""
    marks = [1.0, K.T_STAGE1, K.T_STAGE2, 0.0]
    out = [1.0]
    for a, b in zip(marks, marks[1:]):
        m = max(2, round(count * (a - b)))
        out += [b if i == m else a + (b - a) * i / m for i in range(1, m + 1)]
    return out


def make_gif(times: list[float], fps: int, name: str = "phase1_anim.gif") -> None:
    w, h, bar = 640, 480, 44
    for i, t in enumerate(times):
        bar_w = max(1, round((w - 32) * t))
        graph = (f"drawbox=x=0:y={h - bar}:w={w}:h={bar}:color=0x1c1f24@0.9:t=fill,"
                 f"drawbox=x=16:y={h - 7}:w={bar_w}:h=3:color=0xd9dde3:t=fill,"
                 + drawtext(f"{round(t * 100):3d}%", f"p{i}", "16", str(h - 32), 18) + ","
                 + drawtext(K.stage_name(t), f"s{i}", "84", str(h - 32), 18))
        ffmpeg("-i", str(RAW / f"g{i:03d}.png"), "-vf", graph, "-frames:v", "1", "-update", "1",
               str(RAW / f"gc{i:03d}.png"))
    hold = fps
    last = len(times) - 1
    order = [0] * hold + list(range(1, last)) + [last] * hold + list(range(last - 1, 0, -1))
    concat = RAW / "gif.txt"
    concat.write_text("".join(f"file 'gc{i:03d}.png'\nduration {1 / fps:.5f}\n" for i in order))
    src = ["-f", "concat", "-safe", "0", "-i", str(concat)]
    pal = RAW / "palette.png"
    ffmpeg(*src, "-vf", "palettegen=stats_mode=full", "-frames:v", "1", "-update", "1", str(pal))
    ffmpeg(*src, "-i", str(pal), "-lavfi", f"fps={fps}[x];[x][1:v]paletteuse=dither=bayer:bayer_scale=4",
           "-loop", "0", str(OUT / name))


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="ALR50 %(message)s", stream=sys.stdout)
    parser = argparse.ArgumentParser()
    parser.add_argument("--draft", action="store_true", help="half-size, 10-sample previews into out/raw only")
    parser.add_argument("--only", default="overview,closeups,anim")
    parser.add_argument("--shots", default="")
    args = parser.parse_args(sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else [])
    groups = set(args.only.split(","))
    wanted = {s for s in args.shots.split(",") if s}
    RAW.mkdir(parents=True, exist_ok=True)

    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    asm = builder.build_assembly()
    builder.add_reference_props(asm)
    for key, val in builder.triangle_report(asm).items():
        LOG.info("tris %-16s %6d", key, val)
    hits = [h for t in (1.0, 0.97, 0.85, 0.70, 0.62, 0.55, 0.45, 0.40, 0.30, 0.20, 0.10, 0.05, 0.0)
            for h in builder.mesh_collisions(asm, t)]
    for count in (3, 6, 4):
        builder.set_leg_count(asm, count)
        hits += [f"{count} legs {h}" for t in (1.0, 0.45, 0.2, 0.0) for h in builder.cluster_collisions(asm, t)]
    LOG.info("mesh collisions: %s", hits or "0 across 13 states, plus 3/4/6-leg clusters")
    if hits and not args.draft:
        raise RuntimeError("mesh collisions found")

    setup_world(scene)
    asm.props["ground"].data.materials.append(ground_material())
    cam = bpy.data.objects.new("Cam", bpy.data.cameras.new("Cam"))
    scene.collection.objects.link(cam)
    scene.camera = cam
    area_light("Key", polar(17.0, -62.0, 13.0), (0, 0, -1), 6.0, 9000)
    area_light("Fill", polar(18.0, 25.0, 3.0), (0, 0, -2), 12.0, 700)
    area_light("Rim", polar(17.0, 165.0, 12.0), (0, 0, 0), 8.0, 5000)

    stills = 10 if args.draft else 44
    for group, shots, size, cols, name, font in (
        ("overview", OVERVIEW, (640, 640), 3, "phase1_overview.png", 19),
        ("closeups", CLOSEUPS, (800, 600), 2, "phase1_closeups.png", 22),
    ):
        if group not in groups:
            continue
        res = (size[0] // 2, size[1] // 2) if args.draft else size
        for key, shot in shots.items():
            if not wanted or key in wanted:
                render(scene, asm, shot, res, stills, RAW / f"{key}.png")
        contact_sheet(shots, size, cols, f"raw/draft_{group}.png" if args.draft else name, font)
    if "anim" in groups:
        times = gif_times(34)
        shot = (polar(24.5, -25.0, 1.6), (0.0, 0.0, -1.05), 44.0, True, "")
        for i, t in enumerate(times):
            render(scene, asm, (t, *shot), (640, 480), 20, RAW / f"g{i:03d}.png")
        make_gif(times, 14)
    if not args.draft:
        builder.set_state(asm, 1.0)  # save in the deployed VAB rest pose
        bpy.ops.wm.save_as_mainfile(filepath=str(OUT / "alr50_phase1.blend"))
    LOG.info("done")


if __name__ == "__main__":
    main()
