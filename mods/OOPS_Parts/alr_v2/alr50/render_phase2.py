"""ALR-50 Phase 2: live ReStock parity, four finishes, PBR macros and the shaded 3-stage GIF.

blender -t 3 --background --python-exit-code 1 --python render_phase2.py -- [--draft] [--calib]
        [--only parity,finishes,closeups,anim] [--shots p1,m3]
"""

from __future__ import annotations

import argparse
import logging
import math
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import addon_utils  # noqa: E402
import bpy  # noqa: E402
import numpy as np  # noqa: E402

import builder  # noqa: E402
import detail_maps  # noqa: E402
import kinematics as K  # noqa: E402
import materials_pbr as M  # noqa: E402
import render_phase1 as P1  # noqa: E402

RESTOCK = Path("/mnt/c/Program Files (x86)/Steam/steamapps/common/Kerbal Space Program/GameData/ReStock/Assets")
LT2_DEPLOYED_FRAME = 56  # last key of the live restock-leg-3-deploy clip
LOG = logging.getLogger("alr50")
OUT, RAW, polar = P1.OUT, P1.RAW, P1.polar

LINE_UP = (polar(31.0, -25.0, 1.4), (0.80, 1.70, -0.12), 50.0)
FINISH_CAM = (polar(24.0, -25.0, 1.2), (0.0, 0.0, -2.05), 50.0)
STILLS: dict[str, dict[str, tuple]] = {
    "parity": {
        "p1": (1.00, *LINE_UP, True, "DEPLOYED 100%   live S4-128 on top, X200-16 and LT-2 alongside"),
        "p2": (0.00, *LINE_UP, True, "STOWED 0%   same light, same ground plane"),
        "p3": (0.00, (8.6, -5.6, 2.9), (1.9, -0.5, 2.15), 48.0, True, "STACK SEAM   ALR-50 below live ReStock S4-128"),
        "p4": (1.00, (12.3, -2.1, -2.5), (5.35, 1.45, -3.80), 38.0, True, "SOLE AND BLADE   beside live LT-2 and X200-16"),
    },
    "finishes": {f"f{i}": (1.00, *FINISH_CAM, True, name.upper()) for i, name in enumerate(M.FINISHES, 1)},
    "closeups": {
        "m1": (1.00, (1.25, -3.35, -4.72), (3.70, 0.20, -4.00), 37.0, True, "1  SOLE AND CARBON-TPS BELLY   100%"),
        "m2": (0.00, (6.1, -3.2, 2.5), (2.75, -0.15, 1.35), 48.0, True, "2  AERO RAMP, SEAMS, STENCILS   0%"),
        "m3": (1.00, (8.4, -8.2, 0.7), (3.10, -0.20, -1.95), 40.0, True, "3  CURVED BAYS, FRAME AND PUSHER   100%"),
        "m4": (0.00, (6.2, -5.4, -6.6), (1.25, -0.75, -1.75), 38.0, False, "4  BLADE COVERAGE AND AFT BULKHEAD   0%"),
    },
}
SHEETS = {"parity": ((960, 640), 2, 20), "finishes": ((960, 640), 2, 24), "closeups": ((800, 600), 2, 22)}
# low bounce light for the two shots that look up at charcoal undersides: key -> (position, watts)
UNDER = {"m1": ((0.6, -3.4, -4.4), 560.0), "m4": ((3.2, -6.0, -8.0), 1500.0)}
GIF_CAM = (polar(26.0, -25.0, 1.6), (0.0, 0.0, -0.62), 42.0)


def import_restock(rel: str, keep: tuple[str, ...], folder: str, stem: str, spec: float) -> bpy.types.Object:
    """Import a live .mu read-only, keep only the named meshes, and hang them on a holder at the origin."""
    from io_object_mu.import_mu import import_mu  # type: ignore[import-not-found]

    coll = bpy.data.collections.new(f"Live_{Path(rel).stem}")
    bpy.context.scene.collection.children.link(coll)
    root, _ = import_mu(coll, str(RESTOCK / rel), False, False)
    holder = bpy.data.objects.new(f"Live_{Path(rel).stem}", None)
    coll.objects.link(holder)
    root.parent = holder
    root.location = (0.0, 0.0, 0.0)  # PartLoader zeroes the root
    mat = M.restock_material(RESTOCK / folder / f"{stem}.dds", RESTOCK / folder / f"{stem}-n.dds", spec)
    kept = 0
    for o in [root, *root.children_recursive]:
        show = o.type == "MESH" and (not keep or any(o.name.startswith(k) for k in keep))
        o.hide_render = not show
        if show:
            o.data.materials.clear()
            o.data.materials.append(mat)
            kept += 1
    if not kept:
        raise RuntimeError(f"no meshes kept from {rel}")
    LOG.info("live %s: %d mesh(es)", Path(rel).name, kept)
    return holder


def _lowest(holder: bpy.types.Object) -> float:
    bpy.context.view_layer.update()
    return min((o.matrix_world @ v.co).z for o in holder.children_recursive
               if o.type == "MESH" and not o.hide_render for v in o.data.vertices)


def add_live_references() -> dict[str, bpy.types.Object]:
    addon_utils.enable("io_object_mu", default_set=False, persistent=False)
    refs = {
        "x200": import_restock("FuelTank/restock-fueltank-25-2.mu", ("25TankMedWhite",), "FuelTank",
                               "restock-fuel-tank-25-2", 0.35),
        "s4": import_restock("FuelTank/restock-fueltank-5-3.mu", ("5mSmallBlackWhite",), "FuelTank",
                             "restock-fueltank-5-1", 0.35),
        "lt2": import_restock("Ground/restock-leg-3.mu", (), "Ground", "restock-legs-1", 0.5),
    }
    refs["s4"].location = (0.0, 0.0, K.Z_TOP + 1.875 + 0.002)
    refs["x200"].location = (4.6, 7.4, 0.0)
    refs["lt2"].scale = (1.25,) * 3
    refs["lt2"].rotation_euler = (0.0, 0.0, math.radians(-70.0))
    bpy.context.scene.frame_set(LT2_DEPLOYED_FRAME)
    refs["lt2"].location = (6.35, 2.15, 0.0)
    for key in ("x200", "lt2"):
        refs[key].location.z += K.Z_SOLE_DEPLOYED - _lowest(refs[key])
    return refs


def show(holder: bpy.types.Object, on: bool) -> None:
    """Toggle only the meshes kept at import."""
    for o in holder.children_recursive:
        if o.type == "MESH" and o.data.materials and o.data.materials[0].name.startswith("ReStock_"):
            o.hide_render = not on


def calibrate(scene: bpy.types.Scene) -> None:
    """Write the noise-free albedo pass and log median codes for ALR-50 against the live tanks."""
    scene.view_layers[0].use_pass_diffuse_color = True
    scene.use_nodes = True
    nt = scene.node_tree
    nt.nodes.clear()
    layers = nt.nodes.new("CompositorNodeRLayers")
    sink = nt.nodes.new("CompositorNodeOutputFile")
    sink.base_path = str(RAW)
    sink.format.file_format = "OPEN_EXR"
    sink.file_slots[0].path = "albedo_"
    nt.links.new(layers.outputs["DiffCol"], sink.inputs[0])
    nt.links.new(layers.outputs["Image"], nt.nodes.new("CompositorNodeComposite").inputs[0])


def report_albedo(scene: bpy.types.Scene, boxes: dict[str, tuple[int, int, int, int]]) -> None:
    img = bpy.data.images.load(str(RAW / f"albedo_{scene.frame_current:04d}.exr"))
    w, h = img.size
    px = np.array(img.pixels[:], np.float32).reshape(h, w, 4)[::-1, :, :3]
    code = np.where(px <= 0.0031308, px * 12.92, 1.055 * np.maximum(px, 1e-9) ** (1 / 2.4) - 0.055) * 255
    for name, (x0, y0, x1, y1) in boxes.items():
        med = np.median(code[y0:y1, x0:x1].reshape(-1, 3), axis=0)
        LOG.info("albedo %-22s sRGB (%.0f, %.0f, %.0f)", name, *med)
    bpy.data.images.remove(img)


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="ALR50 %(message)s", stream=sys.stdout)
    parser = argparse.ArgumentParser()
    parser.add_argument("--draft", action="store_true", help="half-size, 12-sample previews into out/raw only")
    parser.add_argument("--calib", action="store_true", help="log the median albedo of the seam shot")
    parser.add_argument("--only", default="parity,finishes,closeups,anim")
    parser.add_argument("--shots", default="")
    args = parser.parse_args(sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else [])
    groups, wanted = set(args.only.split(",")), {s for s in args.shots.split(",") if s}
    RAW.mkdir(parents=True, exist_ok=True)

    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    detail_maps.paint_atlas()
    asm = builder.build_assembly()
    builder.add_reference_props(asm)
    M.apply_finish(asm, M.DEFAULT_FINISH)
    tris = builder.triangle_report(asm)
    LOG.info("tris active 1x %d, active 7x %d, serialized %d", tris["active_4leg_1x"], tris["active_4leg_7x"],
             tris["serialized"])
    hits = [h for t in (1.0, 0.97, 0.85, 0.70, 0.62, 0.55, 0.45, 0.40, 0.30, 0.20, 0.10, 0.05, 0.0)
            for h in builder.mesh_collisions(asm, t)]
    for count in (3, 6, 4):
        builder.set_leg_count(asm, count)
        hits += [f"{count} legs {h}" for t in (1.0, 0.45, 0.2, 0.0) for h in builder.cluster_collisions(asm, t)]
    LOG.info("mesh collisions: %s", hits or "0 across 13 states, plus 3/4/6-leg clusters")
    if hits or tris["active_4leg_7x"] > 16000 or tris["serialized"] > 65000:
        raise RuntimeError("geometry gate failed")

    P1.setup_world(scene)
    asm.props["ground"].data.materials.append(P1.ground_material())
    asm.props["tank"].hide_render = True  # the live S4-128 takes its place
    refs = add_live_references()
    cam = bpy.data.objects.new("Cam", bpy.data.cameras.new("Cam"))
    scene.collection.objects.link(cam)
    scene.camera = cam
    P1.area_light("Key", polar(17.0, -62.0, 13.0), (0, 0, -1), 6.0, 9000)
    P1.area_light("Fill", polar(18.0, 25.0, 3.0), (0, 0, -2), 12.0, 900)
    P1.area_light("Rim", polar(17.0, 165.0, 12.0), (0, 0, 0), 8.0, 5000)
    P1.area_light("Under", (3.2, -6.0, -8.0), (0.5, -0.5, -2.4), 4.0, 420)
    under = bpy.data.objects["Under"]
    under.hide_render = True

    for group, shots in STILLS.items():
        if group not in groups:
            continue
        size, cols, font = SHEETS[group]
        res = (size[0] // 2, size[1] // 2) if args.draft else size
        for key in ("x200", "lt2"):
            show(refs[key], group == "parity")
        show(refs["s4"], group != "finishes")
        for key, shot in shots.items():
            if wanted and key not in wanted:
                continue
            if group == "finishes":
                M.apply_finish(asm, list(M.FINISHES)[int(key[1]) - 1])
            asm.props["engines"].hide_render = key == "m4"
            under.hide_render = key not in UNDER
            if key in UNDER:
                under.location, under.data.energy = UNDER[key]
            P1.render(scene, asm, shot, res, 12 if args.draft else 52, RAW / f"{key}.png")
        M.apply_finish(asm, M.DEFAULT_FINISH)
        asm.props["engines"].hide_render = False
        under.hide_render = True
        P1.contact_sheet(shots, size, cols, f"raw/draft2_{group}.png" if args.draft else f"phase2_{group}.png", font)

    if args.calib:
        calibrate(scene)
        P1.render(scene, asm, STILLS["parity"]["p3"], (480, 320), 8, RAW / "calib.png")
        report_albedo(scene, {"live S4-128 white": (240, 20, 280, 90), "live S4-128 black": (90, 20, 140, 90),
                              "ALR-50 armour": (170, 262, 235, 290)})
        scene.use_nodes = False

    if "anim" in groups:
        for key in ("x200", "lt2"):
            show(refs[key], False)
        show(refs["s4"], True)
        times = P1.gif_times(34)
        for i, t in enumerate(times):
            if not wanted or f"g{i:03d}" in wanted:
                P1.render(scene, asm, (t, *GIF_CAM, True, ""), (640, 480), 24, RAW / f"g{i:03d}.png")
        if not wanted:
            P1.make_gif(times, 14, "phase2_anim.gif")
    if not args.draft:
        builder.set_state(asm, 1.0)
        bpy.ops.wm.save_as_mainfile(filepath=str(OUT / "alr50_phase2.blend"))
    LOG.info("done")


if __name__ == "__main__":
    main()
