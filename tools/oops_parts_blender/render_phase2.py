"""Headless Blender 4.2.9 LTS Phase 2 Cycles PBR look-dev render driver for ALR-25 'InSight'.

Run via Blender 4.2.9 LTS:
    /home/schau/.local/bin/blender --background --python tools/oops_parts_blender/render_phase2.py

Outputs:
  - tools/oops_parts_blender/out/alr_25_insight_p2.blend  (3-Leg, 4-Leg, 6-Leg + PBR shaders)
  - tools/oops_parts_blender/out/frames_p2/leg_macro_*.png (2x 800x600 @ 64 spp Flight Metal vs Dark Thermal)
  - tools/oops_parts_blender/out/frames_p2/fp2_*.png       (4x 800x460 @ 64 spp footpad macros)
  - tools/oops_parts_blender/out/frames_p2/showcase_*.png  (4x 800x460 @ 48 spp 3/4/6-leg + rimless)
  - tools/oops_parts_blender/out/frames_p2/manifest.json

Follow with:
    .venv/bin/python tools/oops_parts_blender/assemble_phase2.py
to stitch the final contact sheets into docs/concepts/.
"""

from __future__ import annotations

import json
import math
from pathlib import Path
import sys
import time

# Ensure repository root is importable inside Blender's bundled Python
_ROOT = Path(__file__).resolve().parent.parent.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

import bmesh  # type: ignore[import-not-found]  # noqa: E402
import bpy  # type: ignore[import-not-found]  # noqa: E402
from mathutils import Vector  # type: ignore[import-not-found]  # noqa: E402

from tools.oops_parts_blender.alr_builder import (  # noqa: E402
    build_alr_phase2_scene,
    set_phase2_visibility,
)
from tools.oops_parts_blender.kinematics import (  # noqa: E402
    local_to_world,
    make_alr25_params,
    solve_leg,
)
from tools.oops_parts_blender.materials_pbr import apply_finish_variant  # noqa: E402

OUT_DIR = _ROOT / "tools" / "oops_parts_blender" / "out"
FRAMES_DIR = OUT_DIR / "frames_p2"
BLEND_PATH = OUT_DIR / "alr_25_insight_p2.blend"


def _aim_object(
    obj: bpy.types.Object,
    location: tuple[float, float, float],
    target: tuple[float, float, float],
) -> None:
    loc = Vector(location)
    direction = Vector(target) - loc
    obj.location = loc
    obj.rotation_mode = "XYZ"
    obj.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()


def _configure_cycles(scene: bpy.types.Scene, *, samples: int, width: int, height: int) -> None:
    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.cycles.samples = samples
    scene.cycles.use_adaptive_sampling = True
    scene.cycles.adaptive_threshold = 0.02
    scene.cycles.use_denoising = True
    try:
        scene.cycles.denoiser = "OPENIMAGEDENOISE"
    except Exception:
        pass
    try:
        scene.cycles.denoising_input_passes = "RGB_ALBEDO_NORMAL"
    except Exception:
        pass

    scene.cycles.max_bounces = 8
    scene.cycles.diffuse_bounces = 3
    scene.cycles.glossy_bounces = 4
    scene.cycles.transmission_bounces = 2
    scene.cycles.transparent_max_bounces = 2
    scene.cycles.volume_bounces = 0

    scene.render.resolution_x = width
    scene.render.resolution_y = height
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGB"
    scene.render.image_settings.color_depth = "8"

    try:
        scene.view_settings.view_transform = "AgX"
        scene.view_settings.look = "AgX - Medium High Contrast"
    except Exception:
        try:
            scene.view_settings.view_transform = "Filmic"
            scene.view_settings.look = "None"
        except Exception:
            pass
    scene.view_settings.exposure = -0.50


def _setup_studio(scene: bpy.types.Scene) -> dict[str, bpy.types.Object]:
    """Create dark studio world, crisp 3-point + soft rim lighting, ground disc, camera & macro lights."""
    coll_studio = bpy.data.collections.new("StudioRig")
    scene.collection.children.link(coll_studio)

    world = bpy.data.worlds.new("StudioWorld_P2")
    scene.world = world
    world.use_nodes = True
    bg = world.node_tree.nodes.get("Background")
    if bg is not None:
        bg.inputs["Color"].default_value = (0.020, 0.023, 0.029, 1.0)
        bg.inputs["Strength"].default_value = 0.42

    def _add_area_light(
        name: str,
        loc: tuple[float, float, float],
        tgt: tuple[float, float, float],
        energy: float,
        size_x: float,
        size_y: float,
        color: tuple[float, float, float],
    ) -> bpy.types.Object:
        ldata = bpy.data.lights.new(name=name, type="AREA")
        ldata.shape = "RECTANGLE"
        ldata.energy = energy
        ldata.size = size_x
        ldata.size_y = size_y
        ldata.color = color
        lobj = bpy.data.objects.new(name, ldata)
        coll_studio.objects.link(lobj)
        _aim_object(lobj, loc, tgt)
        return lobj

    key_light = _add_area_light(
        "Studio_KeyLight",
        loc=(5.8, -5.6, 5.4),
        tgt=(0.0, 0.0, 0.35),
        energy=880.0,
        size_x=3.6,
        size_y=2.4,
        color=(1.0, 0.975, 0.945),
    )
    fill_light = _add_area_light(
        "Studio_FillLight",
        loc=(-6.2, -4.4, 2.3),
        tgt=(0.0, 0.0, 0.25),
        energy=240.0,
        size_x=4.8,
        size_y=3.2,
        color=(0.82, 0.90, 1.0),
    )
    rim_light = _add_area_light(
        "Studio_RimLight",
        loc=(-3.0, 6.4, 5.0),
        tgt=(0.0, 0.0, 0.45),
        energy=780.0,
        size_x=3.2,
        size_y=2.0,
        color=(0.90, 0.95, 1.0),
    )
    under_light = _add_area_light(
        "Studio_UnderFill",
        loc=(1.6, -4.4, -2.4),
        tgt=(0.0, 0.0, -0.2),
        energy=105.0,
        size_x=3.6,
        size_y=2.4,
        color=(0.86, 0.90, 0.96),
    )

    # Dedicated close-up softboxes (toggled on for macro & compact close-up renders)
    macro_key = _add_area_light(
        "Studio_MacroKey",
        loc=(2.0, -2.0, 1.0),
        tgt=(0.0, 0.0, 0.0),
        energy=85.0,
        size_x=1.1,
        size_y=0.75,
        color=(1.0, 0.98, 0.95),
    )
    macro_rim = _add_area_light(
        "Studio_MacroRim",
        loc=(-2.0, 2.0, 1.0),
        tgt=(0.0, 0.0, 0.0),
        energy=55.0,
        size_x=0.9,
        size_y=0.65,
        color=(0.84, 0.92, 1.0),
    )
    macro_key.hide_render = True
    macro_key.hide_viewport = True
    macro_rim.hide_render = True
    macro_rim.hide_viewport = True

    # Subtle matte dark-charcoal studio floor disc
    bm = bmesh.new()
    bmesh.ops.create_cone(
        bm,
        cap_ends=True,
        cap_tris=False,
        segments=72,
        radius1=16.0,
        radius2=16.0,
        depth=0.04,
    )
    mesh = bpy.data.meshes.new("Studio_Ground")
    bm.to_mesh(mesh)
    bm.free()

    gmat = bpy.data.materials.new("Mat_Studio_Ground")
    gmat.use_nodes = True
    bsdf = gmat.node_tree.nodes.get("Principled BSDF")
    if bsdf is not None:
        if "Base Color" in bsdf.inputs:
            bsdf.inputs["Base Color"].default_value = (0.032, 0.036, 0.042, 1.0)
        if "Roughness" in bsdf.inputs:
            bsdf.inputs["Roughness"].default_value = 0.76
        if "Metallic" in bsdf.inputs:
            bsdf.inputs["Metallic"].default_value = 0.04
        if "Specular IOR Level" in bsdf.inputs:
            bsdf.inputs["Specular IOR Level"].default_value = 0.40
    mesh.materials.append(gmat)

    ground_obj = bpy.data.objects.new("Studio_Ground", mesh)
    coll_studio.objects.link(ground_obj)
    ground_obj.location = Vector((0.0, 0.0, -1.112))

    # Main camera
    cam_data = bpy.data.cameras.new("Studio_Camera")
    cam_data.lens = 45.0
    cam_data.sensor_fit = "HORIZONTAL"
    cam_data.sensor_width = 36.0
    cam_data.clip_start = 0.05
    cam_data.clip_end = 100.0
    cam_obj = bpy.data.objects.new("Studio_Camera", cam_data)
    coll_studio.objects.link(cam_obj)
    scene.camera = cam_obj

    return {
        "camera": cam_obj,
        "ground": ground_obj,
        "key": key_light,
        "fill": fill_light,
        "rim": rim_light,
        "under": under_light,
        "macro_key": macro_key,
        "macro_rim": macro_rim,
    }


def _render_to(scene: bpy.types.Scene, filepath: Path) -> None:
    filepath.parent.mkdir(parents=True, exist_ok=True)
    scene.render.filepath = str(filepath)
    bpy.ops.render.render(write_still=True)


def main() -> int:
    t0 = time.monotonic()
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    FRAMES_DIR.mkdir(parents=True, exist_ok=True)

    scene_info = build_alr_phase2_scene(
        leg_counts=(3, 4, 6), clear_scene=True, frame_end=100, finish="flight_metal"
    )
    mats = scene_info["materials"]
    scene = bpy.context.scene
    studio = _setup_studio(scene)
    cam = studio["camera"]
    ground = studio["ground"]
    macro_key = studio["macro_key"]
    macro_rim = studio["macro_rim"]

    p4 = make_alr25_params(4)
    st70 = solve_leg(70, p4)
    az0 = math.radians(p4.leg_azimuths_deg[0])  # 45 deg

    # Park hero view (4-Leg Nominal f=70, SlimFlange + #1 Saucer, Flight Metal default) and save .blend
    scene.frame_set(70)
    set_phase2_visibility(
        leg_count=4,
        frame_style="SlimFlange",
        footpad_style="Footpad_1_Saucer",
        show_reference=True,
    )
    ground.hide_viewport = False
    ground.hide_render = False
    ground.location.z = st70.footpad_sole_center[2] - 0.022
    cam.data.lens = 45.0
    _aim_object(cam, (1.90, -8.70, 1.80), (0.0, 0.0, 0.52))
    _configure_cycles(scene, samples=48, width=800, height=460)
    bpy.ops.wm.save_as_mainfile(filepath=str(BLEND_PATH))
    print(f"[Phase 2] Saved multi-variant PBR Blender asset (Flight Metal default): {BLEND_PATH}")

    manifest: dict[str, object] = {
        "part_name": p4.name,
        "part_id": p4.part_id,
        "leg_macro_panels": [],
        "footpads": [],
        "showcase": [],
    }

    # ------------------------------------------------------------------
    # 1. Side-by-Side Leg Macro Finish Comparison (2x 800x600 @ 64 spp -> 1600x640)
    # ------------------------------------------------------------------
    _configure_cycles(scene, samples=64, width=800, height=600)
    scene.frame_set(70)
    set_phase2_visibility(
        leg_count=4,
        frame_style="SlimFlange",
        footpad_style="Footpad_1_Saucer",
        show_reference=True,
    )
    ground.hide_render = False
    ground.hide_viewport = False
    ground.location.z = st70.footpad_sole_center[2] - 0.022

    # Identical 3/4 hero close-up of deployed Leg 0 for both finish variants
    leg_tgt = local_to_world((1.92, -0.02, -0.32), az0)
    leg_cam = local_to_world((3.10, -2.85, +0.25), az0)
    cam.data.lens = 43.0
    _aim_object(cam, leg_cam, leg_tgt)

    macro_key.hide_render = False
    macro_key.hide_viewport = False
    macro_key.data.energy = 215.0
    macro_key.data.size = 1.6
    macro_key.data.size_y = 1.2
    _aim_object(macro_key, local_to_world((3.60, -1.65, +1.55), az0), leg_tgt)

    macro_rim.hide_render = False
    macro_rim.hide_viewport = False
    macro_rim.data.energy = 185.0
    macro_rim.data.size = 1.5
    macro_rim.data.size_y = 1.0
    _aim_object(macro_rim, local_to_world((2.50, +2.45, +1.10), az0), leg_tgt)

    finish_macro_specs = [
        (
            "flight_metal",
            "leg_macro_flight_metal.png",
            "FLIGHT METAL (Default — Brushed Satin Titanium)",
            "TI SATIN | 1x KAPTON | 16-RIB",
        ),
        (
            "dark_thermal",
            "leg_macro_dark_thermal.png",
            "DARK THERMAL (Variant — Anodized Charcoal)",
            "B9PARTSWITCH | 45° NOMINAL",
        ),
    ]
    for finish_key, fname, title, subtext in finish_macro_specs:
        apply_finish_variant(finish_key, mats)  # type: ignore[arg-type]
        _render_to(scene, FRAMES_DIR / fname)
        print(f"[Phase 2] Rendered hero leg macro ({finish_key}): {fname} (800x600 @ 64 spp)")
        manifest["leg_macro_panels"].append(  # type: ignore[union-attr]
            {
                "finish": finish_key,
                "file": fname,
                "title": title,
                "subtext": subtext,
            }
        )

    # Restore Flight Metal default for footpad & showcase sheets
    apply_finish_variant("flight_metal", mats)  # type: ignore[arg-type]

    # ------------------------------------------------------------------
    # 2. 4 High-Res PBR Footpad Macro Panels (800x460 @ 64 spp each)
    # ------------------------------------------------------------------
    _configure_cycles(scene, samples=64, width=800, height=460)
    tip0 = local_to_world(st70.tip, az0)
    cam_az = az0 + math.radians(28.0)
    fp_tgt = (tip0[0], tip0[1], tip0[2] - 0.030)
    fp_cam = (
        tip0[0] + 0.78 * math.cos(cam_az),
        tip0[1] + 0.78 * math.sin(cam_az),
        tip0[2] + 0.39,
    )
    cam.data.lens = 52.0
    _aim_object(cam, fp_cam, fp_tgt)

    macro_key.data.energy = 68.0
    macro_key.data.size = 0.95
    macro_key.data.size_y = 0.70
    _aim_object(
        macro_key,
        (tip0[0] + 0.92 * math.cos(az0 - 0.55), tip0[1] + 0.92 * math.sin(az0 - 0.55), tip0[2] + 0.88),
        fp_tgt,
    )
    macro_rim.data.energy = 62.0
    macro_rim.data.size = 0.85
    macro_rim.data.size_y = 0.55
    _aim_object(
        macro_rim,
        (tip0[0] - 0.85 * math.cos(cam_az), tip0[1] - 0.85 * math.sin(cam_az), tip0[2] + 0.62),
        fp_tgt,
    )

    footpad_specs = [
        ("fp2_1_saucer.png", "Footpad_1_Saucer", "#1 RIBBED SAUCER — Spun 7075 Dish & Tapered Ribs", "64-SEG SPUN + 10 RIBS"),
        ("fp2_3_octagonal.png", "Footpad_3_Octagonal", "#3 OCTAGONAL DUST-BOOT — Bent Molded EPDM Gaiter", "CNC OCTAGON + HOSE CLAMP"),
        ("fp2_4_trilobe.png", "Footpad_4_TriLobe", "#4 TRI-LOBE ROCKER — Articulated Titanium Claw", "3-TOE CURVED SKIS"),
        ("fp2_6_twinweb.png", "Footpad_6_TwinWeb", "#6 HEAVY TWIN-WEB — Chamfered Square Industrial Pad", "12 CLAMPS + I-BEAMS"),
    ]
    for fname, coll_name, title, subtext in footpad_specs:
        set_phase2_visibility(
            leg_count=4,
            frame_style="SlimFlange",
            footpad_style=coll_name,
            show_reference=True,
        )
        _render_to(scene, FRAMES_DIR / fname)
        print(f"[Phase 2] Rendered PBR footpad macro: {fname} (800x460 @ 64 spp)")
        manifest["footpads"].append(
            {
                "file": fname,
                "collection": coll_name,
                "title": title,
                "subtext": subtext,
            }
        )

    # ------------------------------------------------------------------
    # 3. 4 High-Res Showcase Panels (800x460 @ 48 spp each)
    # ------------------------------------------------------------------
    _configure_cycles(scene, samples=48, width=800, height=460)
    macro_key.hide_render = True
    macro_key.hide_viewport = True
    macro_rim.hide_render = True
    macro_rim.hide_viewport = True

    p3 = make_alr25_params(3)
    p6 = make_alr25_params(6)
    st70_3 = solve_leg(70, p3)
    st70_6 = solve_leg(70, p6)

    showcase_specs = [
        {
            "file": "showcase_0_3leg.png",
            "title": "3-LEG TRIPOD (120°) — Mars Polar Lander Stance",
            "subtext": f"BRACE ±{p3.brace_az_deg:.0f}° | SPAN {st70_3.footprint_span_m:.2f}m | 45° NOMINAL",
            "leg_count": 3,
            "frame_style": "SlimFlange",
            "footpad_style": "Footpad_1_Saucer",
            "cam_loc": (5.45, -7.05, 1.85),
            "cam_tgt": (0.0, 0.0, 0.50),
            "lens": 45.0,
            "use_macro_lights": False,
        },
        {
            "file": "showcase_1_4leg.png",
            "title": "4-LEG STANDARD (90°) — Balanced Workhorse",
            "subtext": f"BRACE ±{p4.brace_az_deg:.0f}° | SPAN {st70.footprint_span_m:.2f}m | 45° NOMINAL",
            "leg_count": 4,
            "frame_style": "SlimFlange",
            "footpad_style": "Footpad_1_Saucer",
            "cam_loc": (1.90, -8.70, 1.80),
            "cam_tgt": (0.0, 0.0, 0.50),
            "lens": 45.0,
            "use_macro_lights": False,
        },
        {
            "file": "showcase_2_6leg.png",
            "title": "6-LEG HEAVY (60°) — Expedition Load Spread",
            "subtext": f"BRACE ±{p6.brace_az_deg:.1f}° | SPAN {st70_6.footprint_span_m:.2f}m | 45° NOMINAL",
            "leg_count": 6,
            "frame_style": "SlimFlange",
            "footpad_style": "Footpad_1_Saucer",
            "cam_loc": (0.45, -8.85, 1.95),
            "cam_tgt": (0.0, 0.0, 0.50),
            "lens": 45.0,
            "use_macro_lights": False,
        },
        {
            "file": "showcase_3_compact_closeup.png",
            "title": "COMPACT RIMLESS — Flush Curved Tank Pads",
            "subtext": "R=1.25m FLUSH FIT | 0.0mm GAP | GUSSET SPINE",
            "leg_count": 4,
            "frame_style": "CompactRimless",
            "footpad_style": "Footpad_1_Saucer",
            "cam_loc": local_to_world((2.16, +0.76, +0.04), az0),
            "cam_tgt": local_to_world((1.22, +0.26, +0.06), az0),
            "lens": 50.0,
            "use_macro_lights": True,
        },
    ]

    for spec in showcase_specs:
        scene.frame_set(70)
        set_phase2_visibility(
            leg_count=spec["leg_count"],
            frame_style=spec["frame_style"],
            footpad_style=spec["footpad_style"],
            show_reference=True,
        )
        ground.hide_render = False
        ground.hide_viewport = False
        ground.location.z = st70.footpad_sole_center[2] - 0.022

        if spec["use_macro_lights"]:
            macro_key.hide_render = False
            macro_key.hide_viewport = False
            macro_key.data.energy = 76.0
            macro_key.data.size = 1.0
            macro_key.data.size_y = 0.7
            _aim_object(macro_key, local_to_world((2.40, +1.25, +0.90), az0), spec["cam_tgt"])
            macro_rim.hide_render = False
            macro_rim.hide_viewport = False
            macro_rim.data.energy = 60.0
            macro_rim.data.size = 0.9
            macro_rim.data.size_y = 0.6
            _aim_object(macro_rim, local_to_world((2.05, -0.75, -0.25), az0), spec["cam_tgt"])
        else:
            macro_key.hide_render = True
            macro_key.hide_viewport = True
            macro_rim.hide_render = True
            macro_rim.hide_viewport = True

        cam.data.lens = spec["lens"]
        _aim_object(cam, spec["cam_loc"], spec["cam_tgt"])
        _render_to(scene, FRAMES_DIR / spec["file"])
        print(f"[Phase 2] Rendered showcase panel: {spec['file']} (800x460 @ 48 spp)")
        manifest["showcase"].append(
            {
                "file": spec["file"],
                "title": spec["title"],
                "subtext": spec["subtext"],
                "leg_count": spec["leg_count"],
                "frame_style": spec["frame_style"],
            }
        )

    manifest_path = FRAMES_DIR / "manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    elapsed = time.monotonic() - t0
    print(f"[Phase 2] Done in {elapsed:.1f}s -> manifest: {manifest_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
