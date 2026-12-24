"""Engine-mount round trip: renders of the re-imported staged .mu with its baked atlas only.

blender -b --python-exit-code 1 --python render_mounts.py -- hero ortho parity finishes      (any subset, safe to run in parallel)
.venv/bin/python render_mounts.py compose
"""
from __future__ import annotations

import math
from pathlib import Path
import re
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import kinematics as K  # noqa: E402

RAW = HERE / "out" / "raw4"
STAGE = HERE.parent / "export" / "GameData" / "OOPS_Parts" / "Parts" / "ALR"
MOUNT_REF = HERE.parent / "ref" / "mounts"
FIN = ("Restock White", "Slate Gunmetal", "Matte Thermal", "Satin Titanium")
BIG, SMALL, PW, PH = 1240, 620, 1000, 600
BG = "0x161a1f"


def cfg_nodes(count):
    """Engine stack nodes exactly as the staged .cfg states them, converted Unity -> Blender."""
    text = (STAGE / "oops-alr-250.cfg").read_text(encoding="utf-8")
    rows = re.findall(rf"node_stack_(eng{count}[a-d]) = ([-\d.]+), ([-\d.]+), ([-\d.]+)", text)
    return [(n, (float(x), float(z), float(y))) for n, x, y, z in rows]


def rig(old):
    """The ALR-37 mount-sheet light rig (three suns, dim sky), so both sheets compare like for like."""
    import bpy
    from mathutils import Vector
    sc = bpy.context.scene
    sc.view_settings.exposure = -0.15
    sky = sc.world.node_tree.nodes["Background"]
    sky.inputs[0].default_value, sky.inputs[1].default_value = (0.86, 0.89, 0.94, 1), 0.32
    for ob in old:                                        # P1.aim still steers cam_fill, so the old lights stay but emit nothing
        ob.hide_render = True
    made = []

    def suns(under, lineup=False):
        while made:
            bpy.data.objects.remove(made.pop())
        aim = [((-0.75, 0.50, 0.62), 3.6, 7), ((0.8, 0.3, 0.45), 0.6, 25), ((0.2, 0.6, -0.9), 2.0, 10)] if under else [((-0.45, 0.60, -0.75), 3.6, 8), ((0.8, 0.4, -0.2), 0.9, 25)]
        if lineup:
            aim[0] = ((-0.12, 0.62, 0.78 if under else -0.70), 3.4, 7)
        for d, power, soft in aim:
            li = bpy.data.lights.new("sun", "SUN")
            li.energy, li.angle = power, math.radians(soft)
            ob = bpy.data.objects.new("sun", li)
            ob.rotation_euler = Vector(d).to_track_quat("-Z", "Y").to_euler()
            sc.collection.objects.link(ob)
            made.append(ob)
    suns(True)
    return suns


def cull(mat):
    """ALR-37 sheet shader: part-metallic where the smoothness alpha says bare metal, plus Unity-style backface culling."""
    t = mat.node_tree
    bsdf = next(n for n in t.nodes if n.type == "BSDF_PRINCIPLED")
    alpha = next(n for n in t.nodes if n.type == "TEX_IMAGE").outputs["Alpha"]
    ramp = t.nodes.new("ShaderNodeMapRange")
    for i, v in enumerate((0.30, 0.42, 0.0, 0.45), 1):
        ramp.inputs[i].default_value = v
    t.links.new(alpha, ramp.inputs[0])
    t.links.new(ramp.outputs[0], bsdf.inputs["Metallic"])
    bsdf.inputs["Specular IOR Level"].default_value = 0.4
    out = next(n for n in t.nodes if n.type == "OUTPUT_MATERIAL")
    geo, clear, mix = (t.nodes.new(f"ShaderNode{n}") for n in ("NewGeometry", "BsdfTransparent", "MixShader"))
    shader = out.inputs[0].links[0].from_socket
    for a, b in ((geo.outputs["Backfacing"], mix.inputs[0]), (shader, mix.inputs[1]), (clear.outputs[0], mix.inputs[2]), (mix.outputs[0], out.inputs[0])):
        t.links.new(a, b)
    return mat


def main(jobs):
    import addon_utils
    import bpy
    import export_mu as X
    import materials_pbr as M
    import render_phase1 as P1
    import render_phase2 as P2
    import render_phase3 as P3
    bpy.ops.wm.read_factory_settings(use_empty=True)
    RAW.mkdir(parents=True, exist_ok=True)
    addon_utils.enable("io_object_mu", default_set=False, persistent=False)
    root, nodes = P3.load()
    span = P3.clip_frames()

    def dress(i):
        mat = cull(M.textured(f"alr25_{i}", STAGE / f"{X.STEMS[i]}.png", normal=STAGE / f"{X.NRM}.png"))
        for o in nodes.values():
            o.data.materials.clear()
            o.data.materials.append(mat)

    def show(mount):
        for (top, _), o in nodes.items():
            o.hide_render = top not in {"TankCommon", "TankShell_4x", "AftBulkhead", f"MountPlate_{mount}x", "Leg_000", "Leg_090", "Leg_180", "Leg_270"}
    dress(0)
    P1.materials()
    cam, lights = P1.studio(False)
    sc = bpy.context.scene
    sc.render.threads, sc.render.film_transparent, sc.cycles.samples = 5, True, 64
    suns = rig(list(lights.values()))

    def shot(name, loc, tgt, lens, w, h):
        P1.aim(cam, loc, tgt, lens)
        sc.render.resolution_x, sc.render.resolution_y = w, h
        sc.render.filepath = str(RAW / f"{name}.png")
        bpy.ops.render.render(write_still=True)

    P3.goto(span, 1.0)
    if "hero" in jobs:
        show(4)
        shot("hero", (1.667, -4.667, -5.0), (0.02, 0, -0.16), 70, BIG, BIG)
    if "ortho" in jobs:
        cross = []
        for n in K.MOUNTS:
            show(n)
            for o in cross:
                bpy.data.objects.remove(o)
            cross = []
            for _, (x, y, z) in cfg_nodes(n):
                cross += [P1.bar("cross", (x - 0.045, y, z - 0.012), (x + 0.045, y, z - 0.012), 0.0035, "c2"),
                          P1.bar("cross", (x, y - 0.045, z - 0.012), (x, y + 0.045, z - 0.012), 0.0035, "c2")]
            for o in cross:
                o.visible_shadow = False
            shot(f"plan{n}", (0, 0, -12), (0, 0, 0), ("ortho", 3.03), SMALL, SMALL)
    if "finishes" in jobs:
        show(4)
        for i in range(4):
            dress(i)
            shot(f"fin{i}", (*P1.polar(4.7, -38, 0)[:2], -4.4), (0, 0, -0.02), 52, PW // 2, 520)
    if "parity" in jobs:
        dress(0)
        suns(True, True)
        gd = P2.GD / "ReStock/Assets"
        white = M.textured("restock_white", HERE / "ref" / "restock-fuel-tank-25-2.png")
        r1, tank = P2.live(gd / "FuelTank/restock-fueltank-25-3.mu", white, "25TankSmallWhite")
        P2.place(r1, tank, (-3.05, 0), -0.98)
        plate = M.textured("restock_plate", RAW / "ep_rgba.png", normal=MOUNT_REF / "restock-engineplates-1-n-rgb.png")
        r2, ep = P2.live(gd / "Coupling/restock-engineplate-25-1.mu", plate)
        keep = {"Boattail-25-White", "Engineplate-25-White", "N4"}
        for o in ep:
            o.hide_render = P3.base(o) not in keep
        seen = [o for o in ep if not o.hide_render]
        P2.place(r2, seen, (3.05, 0), -1.0)
        show(4)
        shot("par_under", (0, -8.0, -7.0), (0, 0, -0.10), 38, PW, PH)
        P3.goto(span, 0.0)
        suns(False, True)
        show(1)
        P2.place(r1, tank, (-4.3, 0), -0.98)
        P2.place(r2, seen, (4.3, 0), -1.0)
        shot("par_side", (0, -14.5, 0.6), (0, 0, -0.95), 42, PW, PH)
    del root


def prepare():
    """ReStock engine-plate colour + decoded smoothness as one RGBA map (inputs are the decoded reference PNGs)."""
    import compose as C
    RAW.mkdir(parents=True, exist_ok=True)
    C.ff("-i", MOUNT_REF / "restock-engineplates-1-rgb.png", "-i", MOUNT_REF / "restock-engineplates-1-smoothness.png",
         "-filter_complex", "[0]format=rgb24[a];[1]format=gray[b];[a][b]alphamerge,format=rgba", "-frames:v", 1, "-update", 1, RAW / "ep_rgba.png")


def compose():
    import compose as C

    def panel(i, w, h, title, sub="", size=20):
        t = [C.txt(title, 16, 14, size)] + ([C.txt(sub, 16, 14 + size + 8, 15, "0xb9c0c8", C.FONT)] if sub else [])
        return f"color={BG}:s={w}x{h}:d=1[b{i}];[b{i}][{i}]overlay=format=auto,format=rgb24,{','.join(t)},drawbox=x=0:y=0:w=iw:h=ih:color=0x4a535c:t=1[p{i}]"

    def sheet(names, chains, header, dst):
        args = [a for n in names for a in ("-i", RAW / f"{n}.png")]
        C.ff(*args, "-filter_complex", ";".join([*chains, f"[g]pad=iw:ih+54:0:54:0x14171b,{C.txt(header, 18, 15, 24)}[o]"]), "-map", "[o]", "-frames:v", 1, "-update", 1, dst)

    r = {n: K.MOUNTS[n][0] for n in K.MOUNTS}
    subs = {1: "centre", **{n: f"r = {r[n]:.3f} m" for n in (2, 3, 4)}}
    chains = [panel(0, BIG, BIG, "4x quad, stowed", "Restock White, baked textures only", 24)]
    chains += [panel(n, SMALL, SMALL, f"{n}x", subs[n], 22) for n in K.MOUNTS]
    chains += ["[p1][p2]hstack[a];[p3][p4]hstack[b];[a][b]vstack[c];[p0][c]hstack[g]"]
    sheet(("hero", "plan1", "plan2", "plan3", "plan4"), chains, "ALR-25 engine mounts  |  re-imported oops-alr-250.mu  |  backface culling on  |  blue crosses = cfg engine nodes",
          HERE / "out" / "mounts_roundtrip_grid.png")
    chains = [panel(0, PW, PH, "Underside", "ReStock 2.5 m tank shell  |  ALR-25, 4x mount  |  ReStock EP-25, N4 plate"),
              panel(1, PW, PH, "Side, legs deployed", "ReStock 2.5 m tank shell  |  ALR-25  |  ReStock EP-25")]
    chains += [panel(2 + i, PW // 2, 520, FIN[i]) for i in range(4)]
    chains += ["[p0][p1]hstack[a];[p2][p3][p4][p5]hstack=4[b];[a][b]vstack[g]"]
    sheet(("par_under", "par_side", *(f"fin{i}" for i in range(4))), chains, "ALR-25 beside live ReStock parts  |  re-imported oops-alr-250.mu",
          HERE / "out" / "parity_roundtrip_sheet.png")


if __name__ == "__main__":
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]
    if argv == ["prepare"]:
        prepare()
    elif argv == ["compose"]:
        compose()
    else:
        main(argv)
