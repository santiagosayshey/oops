"""Aft bay QA from the re-imported staged .mu + PNGs with Unity-style backface culling.

blender -b --python-exit-code 1 --python render_mounts.py -- hero | 1x 3x 4x 7x | p1 p2 p3 p4 | f1 f2 f3 [draft]
Add "sheets" to any run, or use it alone, to compose the two contact sheets.
ALR_THREADS sets the Cycles thread count.
"""
import math
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.dont_write_bytecode = True

import builder as B  # noqa: E402
import bpy  # noqa: E402
import export_mu as X  # noqa: E402
import kinematics as K  # noqa: E402
import materials_pbr as P  # noqa: E402
import meshutil as M  # noqa: E402
import render_phase3 as R3  # noqa: E402
import restock_live as L  # noqa: E402
from mathutils import Vector  # noqa: E402

TMP = B.TMP = X.WORK
HERO, TILE, PAR = 1240, 616, (960, 720)
B.CELLS.update({"h": (HERO, HERO), "o": (TILE, TILE), "p": PAR, "f": PAR})
TITLE = {"1x": "1x SINGLE", "3x": "3x TRI", "4x": "4x QUAD", "7x": "7x HEX (1+6)"}
PART_X = {"alr": 0.0, "ep": 5.2, "tank": 10.0}


def studio(underside, lineup=False):
    """lineup turns the key toward the camera axis so neighbours do not shade each other."""
    sc = bpy.context.scene
    sc.render.engine, sc.cycles.device = "CYCLES", "CPU"
    sc.render.threads_mode, sc.render.threads = "FIXED", int(os.environ.get("ALR_THREADS", 3))
    sc.cycles.use_denoising, sc.cycles.denoiser, sc.cycles.max_bounces = True, "OPENIMAGEDENOISE", 5
    sc.render.use_persistent_data = True
    sc.view_settings.view_transform, sc.view_settings.look = "AgX", "AgX - Medium High Contrast"
    sc.view_settings.exposure = -0.15
    w = sc.world = bpy.data.worlds.new("Bay")
    w.use_nodes = True
    t = w.node_tree
    lit, dark, mix, ray = (t.nodes.new(f"ShaderNode{n}") for n in ("Background", "Background", "MixShader", "LightPath"))
    lit.inputs[0].default_value, lit.inputs[1].default_value = (0.86, 0.89, 0.94, 1), 0.32
    dark.inputs[0].default_value = P.lin((38, 42, 47))
    out = next(n for n in t.nodes if n.type == "OUTPUT_WORLD")
    for a, b in ((ray.outputs[0], mix.inputs[0]), (lit.outputs[0], mix.inputs[1]), (dark.outputs[0], mix.inputs[2]), (mix.outputs[0], out.inputs[0])):
        t.links.new(a, b)
    aim = (((-0.75, 0.50, 0.62), 3.6, 7), ((0.8, 0.3, 0.45), 0.6, 25), ((0.2, 0.6, -0.9), 2.0, 10)) if underside else \
          (((-0.45, 0.60, -0.75), 3.6, 8), ((0.8, 0.4, -0.2), 0.9, 25))
    if lineup:
        aim = (((-0.12, 0.62, 0.78 if underside else -0.70), 3.4, 7), *aim[1:])
    for i, (d, power, soft) in enumerate(aim):
        ld = bpy.data.lights.new(f"Sun{i}", "SUN")
        ld.energy, ld.angle = power, math.radians(soft)
        ob = bpy.data.objects.new(f"Sun{i}", ld)
        ob.rotation_euler = Vector(d).to_track_quat("-Z", "Y").to_euler()
        sc.collection.objects.link(ob)
    cam = bpy.data.objects.new("Cam", bpy.data.cameras.new("Cam"))
    sc.collection.objects.link(cam)
    sc.camera = cam
    return cam


def show(nodes, mount, legs=4):
    on = set() if mount is None else {"AftBulkhead", f"TankShell_{legs}x", f"MountPlate_{mount}", *(f"Leg_{a:03d}" for a in K.LEG_LAYOUTS[legs])}
    for (top, _), o in nodes.items():
        o.hide_render = top not in on


def shoot(cam, key, title, draft, res, spp, **kw):
    B.shoot(cam, TMP / f"{key}_raw.png", res=res, samples=spp // 4 if draft else spp, **kw)
    B.label(TMP / f"{key}_raw.png", TMP / f"{key}.png", title, key)


def bay_views(keys, draft, finish=0):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    nodes, span = R3.load(bpy.context.scene.collection, finish=finish)
    cam = studio(True)
    R3.goto(span, 1)                                    # stowed legs, like the concept sheet
    eye = dict(eye=(2.5, -7.0, -6.0), target=(0.06, 0.0, 1.62), lens=54)
    for k in keys:
        if k == "hero":
            show(nodes, "5x")
            shoot(cam, "hero", "5x PENT (1+4)", draft, (HERO, HERO), 72, **eye)
        elif k[0] == "f":
            show(nodes, "5x")
            shoot(cam, k, P.FINISHES[finish] + "  |  5x", draft, PAR, 40, **{**eye, "lens": 44})
        else:
            show(nodes, k)
            shoot(cam, f"o{k}", TITLE[k], draft, (TILE, TILE), 64, eye=(0, 0, -20), target=(0, 0, 0), ortho=4.55)


def parity(keys, draft):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    nodes, span = R3.load(bpy.context.scene.collection)
    show(nodes, "5x")
    ep_mat = L.material("live_ep", "Coupling/restock-engineplates-1", 0.30)
    ep_root, ep = L.part("Coupling/restock-engineplate-375-1.mu", ("Boattail-375-White", "Engineplate-375-White", "N5"), ep_mat)
    L.stand(ep_root, ep, (PART_X["ep"], 0), 0.0)
    tank_root, tank = L.part("FuelTank/restock-fueltank-375-3.mu", "TankSmall", L.material("live_375", "FuelTank/restock-fueltank-375-1", 0.0))
    L.stand(tank_root, tank, (PART_X["tank"], 0), 0.0)
    home = {o.name: o.location.copy() for o in (ep_root, tank_root)}
    bm = M.new_bm()
    M.revolve(bm, [(60.0, K.z_ground() - 0.002), (0.0, K.z_ground() - 0.002)], 48)
    ground = M.to_object("Ground", bm, B.material("ground", (74, 78, 84), 0.9), bpy.context.scene.collection)
    if ground.data.polygons[0].normal.z < 0:
        ground.data.flip_normals()
    for tag, obs in (("EP-37", ep), ("S3-3600", tank)):
        lo, hi = L.bounds(obs)
        print(f"LIVE {tag} dia {hi.x - lo.x:.3f} m, height {hi.z - lo.z:.3f} m")
    for k in keys:
        under = k != "p2"
        for o in [o for o in bpy.data.objects if o.type in ("LIGHT", "CAMERA")]:
            bpy.data.objects.remove(o)
        cam = studio(under, k in ("p1", "p2"))
        R3.goto(span, 1 if under else 0)
        show(nodes, "5x" if k != "p4" else None)
        for o in (ep_root, tank_root):
            o.location.x = home[o.name].x + (0.0 if under else 2.9)        # clear of the deployed feet
            o.location.z = home[o.name].z + (0.0 if under else K.z_ground())
        for o in ep:
            o.hide_render = k == "p3"
        ground.hide_render = under
        title, kw = {
            "p1": ("Underside  |  re-imported ALR-37 5x, live ReStock EP-37 N5, live S3-3600", dict(eye=(5.1, -16.0, -12.5), target=(5.1, 0, 2.0), lens=49)),
            "p2": ("Deployed  |  re-imported ALR-37, live EP-37, live S3-3600", dict(eye=(2.5, -25.0, 6.5), target=(4.9, 0, 0.55), lens=45)),
            "p3": ("Bay macro  |  re-imported ALR-37 5x", dict(eye=(1.7, -3.6, -3.5), target=(0.15, -0.25, 0.05), lens=52)),
            "p4": ("Bay macro  |  live ReStock EP-37 N5", dict(eye=(PART_X["ep"] + 1.7, -3.6, -3.5), target=(PART_X["ep"] + 0.15, -0.25, 0.05), lens=52)),
        }[k]
        shoot(cam, k, title, draft, PAR, 56, **kw)


def sheets():
    T = [TMP / f"{n}.png" for n in ("hero", "o1x", "o3x", "o4x", "o7x")]
    pos = f"0_0|{HERO + 8}_0|{HERO + TILE + 16}_0|{HERO + 8}_{TILE + 8}|{HERO + TILE + 16}_{TILE + 8}"
    args = [a for t in T for a in ("-i", t)]
    B.ff(*args, "-filter_complex", "".join(f"[{i}:v]" for i in range(5)) + f"xstack=inputs=5:layout={pos}:fill=0x30343a,pad=iw:ih+64:0:64:0x24282d,"
         + B.text("grid", "ALR-37 'Intrepid' (3.75 m)  |  Engine mounts, re-imported oops-alr-375.mu + staged PNGs, backface culling on", 20, 18, 28, color="white"),
         "-frames:v", 1, B.OUT / "mounts_roundtrip_grid.png")
    B.sheet([TMP / f"p{i}.png" for i in range(1, 5)], 2, B.OUT / "parity_roundtrip_sheet.png",
            "ALR-37 round-trip parity  |  staged .mu beside live ReStock, backface culling on", PAR)


if __name__ == "__main__":
    a = sys.argv[sys.argv.index("--") + 1:]
    draft = "draft" in a
    bay = [k for k in a if k == "hero" or k in TITLE]
    if bay:
        bay_views(bay, draft)
    for i in (1, 2, 3):
        if f"f{i}" in a:
            bay_views([f"f{i}"], draft, i)
    par = [k for k in a if k in ("p1", "p2", "p3", "p4")]
    if par:
        parity(par, draft)
    if "sheets" in a:
        sheets()
