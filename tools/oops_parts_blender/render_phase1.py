"""Headless Blender 4.2.9 LTS Phase 1 look-dev render driver for ALR-25 'InSight'.

Run via Blender 4.2.9 LTS:
    /home/schau/.local/bin/blender --background --python tools/oops_parts_blender/render_phase1.py

Outputs:
  - tools/oops_parts_blender/out/alr_25_insight.blend
  - tools/oops_parts_blender/out/frames/panel_*.png  (4-panel blockout views)
  - tools/oops_parts_blender/out/frames/fp_*.png     (4 macro footpad views)
  - tools/oops_parts_blender/out/frames/gif_*.png    (28 forward kinematics frames)
  - tools/oops_parts_blender/out/frames/manifest.json

Follow with:
    .venv/bin/python tools/oops_parts_blender/assemble_phase1.py
to stitch the final PNG contact sheets and animated GIF into docs/concepts/.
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
    build_alr_scene,
    set_variant_visibility,
)
from tools.oops_parts_blender.kinematics import (  # noqa: E402
    ALR25_PARAMS,
    local_to_world,
    solve_leg,
)

OUT_DIR = _ROOT / "tools" / "oops_parts_blender" / "out"
FRAMES_DIR = OUT_DIR / "frames"
BLEND_PATH = OUT_DIR / "alr_25_insight.blend"

# 28 forward keyframes from Stowed (0) -> Steep (40) -> Nominal (70) -> Wide (100)
# with crisp 2-frame dwell beats on each milestone stance.
GIF_FORWARD_FRAMES: tuple[int, ...] = (
    0, 0,
    3, 7, 11, 15, 19, 23, 27, 31, 35, 38,
    40, 40,
    45, 51, 57, 63, 68,
    70, 70,
    75, 81, 87, 93, 97,
    100, 100,
)


def _aim_object(obj: bpy.types.Object, location: tuple[float, float, float], target: tuple[float, float, float]) -> None:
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
    scene.cycles.adaptive_threshold = 0.03
    scene.cycles.use_denoising = True
    try:
        scene.cycles.denoiser = "OPENIMAGEDENOISE"
    except Exception:
        pass
    try:
        scene.cycles.denoising_input_passes = "RGB_ALBEDO_NORMAL"
    except Exception:
        pass

    scene.cycles.max_bounces = 6
    scene.cycles.diffuse_bounces = 2
    scene.cycles.glossy_bounces = 3
    scene.cycles.transmission_bounces = 2
    scene.cycles.transparent_max_bounces = 2
    scene.cycles.volume_bounces = 0

    scene.render.resolution_x = width
    scene.render.resolution_y = height
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGB"
    scene.render.image_settings.color_depth = "8"

    # Color management (AgX default in Blender 4.2; fallback safely if unavailable)
    try:
        scene.view_settings.view_transform = "AgX"
        scene.view_settings.look = "AgX - Medium High Contrast"
    except Exception:
        try:
            scene.view_settings.view_transform = "Filmic"
            scene.view_settings.look = "None"
        except Exception:
            pass
    scene.view_settings.exposure = 0.15


def _setup_studio(scene: bpy.types.Scene) -> dict[str, bpy.types.Object]:
    """Create dark charcoal studio world, 3-point softbox lighting, ground disc, and camera."""
    coll_studio = bpy.data.collections.new("StudioRig")
    scene.collection.children.link(coll_studio)

    # Dark charcoal matte studio world
    world = bpy.data.worlds.new("StudioWorld")
    scene.world = world
    world.use_nodes = True
    bg = world.node_tree.nodes.get("Background")
    if bg is not None:
        bg.inputs["Color"].default_value = (0.026, 0.029, 0.035, 1.0)
        bg.inputs["Strength"].default_value = 0.65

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
        loc=(5.6, -5.8, 5.2),
        tgt=(0.0, 0.0, 0.35),
        energy=950.0,
        size_x=3.8,
        size_y=2.6,
        color=(1.0, 0.98, 0.95),
    )
    fill_light = _add_area_light(
        "Studio_FillLight",
        loc=(-6.0, -4.5, 2.2),
        tgt=(0.0, 0.0, 0.25),
        energy=380.0,
        size_x=4.8,
        size_y=3.4,
        color=(0.82, 0.90, 1.0),
    )
    rim_light = _add_area_light(
        "Studio_RimLight",
        loc=(-3.2, 6.2, 4.8),
        tgt=(0.0, 0.0, 0.45),
        energy=780.0,
        size_x=3.4,
        size_y=2.2,
        color=(0.90, 0.95, 1.0),
    )
    # Soft under-fill to keep underside CNC flange pockets clearly readable
    under_light = _add_area_light(
        "Studio_UnderFill",
        loc=(1.5, -4.2, -2.4),
        tgt=(0.0, 0.0, -0.2),
        energy=120.0,
        size_x=3.5,
        size_y=2.5,
        color=(0.86, 0.90, 0.96),
    )

    # Subtle matte dark-charcoal studio floor disc
    bm = bmesh.new()
    bmesh.ops.create_cone(
        bm,
        cap_ends=True,
        cap_tris=False,
        segments=64,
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
            bsdf.inputs["Base Color"].default_value = (0.036, 0.040, 0.046, 1.0)
        if "Roughness" in bsdf.inputs:
            bsdf.inputs["Roughness"].default_value = 0.78
        if "Metallic" in bsdf.inputs:
            bsdf.inputs["Metallic"].default_value = 0.04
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
    }


def _render_to(scene: bpy.types.Scene, filepath: Path) -> None:
    filepath.parent.mkdir(parents=True, exist_ok=True)
    scene.render.filepath = str(filepath)
    bpy.ops.render.render(write_still=True)


def main() -> int:
    t0 = time.monotonic()
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    FRAMES_DIR.mkdir(parents=True, exist_ok=True)

    p = ALR25_PARAMS
    build_alr_scene(p, clear_scene=True, frame_end=100)
    scene = bpy.context.scene
    studio = _setup_studio(scene)
    cam = studio["camera"]
    ground = studio["ground"]

    # Park hero state (Nominal f=70, Slim Flange + Saucer) and save clean .blend
    s70 = solve_leg(70, p)
    scene.frame_set(70)
    set_variant_visibility(frame_style="SlimFlange", footpad_style="Footpad_1_Saucer", show_reference=True)
    ground.hide_viewport = False
    ground.hide_render = False
    ground.location.z = s70.footpad_sole_center[2] - 0.022
    cam.data.lens = 45.0
    _aim_object(cam, (1.8, -8.5, 1.75), (0.0, 0.0, 0.45))

    _configure_cycles(scene, samples=40, width=800, height=460)
    bpy.ops.wm.save_as_mainfile(filepath=str(BLEND_PATH))
    print(f"[Phase 1] Saved Blender asset: {BLEND_PATH}")

    manifest: dict[str, object] = {
        "part_name": p.name,
        "part_id": p.part_id,
        "panels": [],
        "footpads": [],
        "gif_frames": [],
    }

    # ------------------------------------------------------------------
    # 1. Render 4-panel blockout grid frames (800x460 @ 40 samples)
    # ------------------------------------------------------------------
    _configure_cycles(scene, samples=40, width=800, height=460)
    panel_specs = [
        {
            "file": "panel_0_stowed.png",
            "title": "STOWED (0%) — Slim Flange",
            "frame": 0,
            "frame_style": "SlimFlange",
            "show_ground": False,
            "cam_loc": (1.65, -6.90, 1.55),
            "cam_tgt": (0.0, 0.0, 0.82),
            "lens": 45.0,
        },
        {
            "file": "panel_1_steep.png",
            "title": "STEEP / TALL (~30°) — High Nozzle Clearance",
            "frame": 40,
            "frame_style": "SlimFlange",
            "show_ground": True,
            "cam_loc": (1.85, -9.20, 1.55),
            "cam_tgt": (0.0, 0.0, 0.42),
            "lens": 45.0,
        },
        {
            "file": "panel_2_wide_slim.png",
            "title": "WIDE / LOW-SLUNG (~60°) — Slim Flange",
            "frame": 100,
            "frame_style": "SlimFlange",
            "show_ground": True,
            "cam_loc": (1.85, -8.50, 1.85),
            "cam_tgt": (0.0, 0.0, 0.56),
            "lens": 45.0,
        },
        {
            "file": "panel_3_wide_rimless.png",
            "title": "COMPACT RIMLESS (~60°) — Zero Ring Wall",
            "frame": 100,
            "frame_style": "CompactRimless",
            "show_ground": True,
            "cam_loc": (1.85, -8.50, 1.85),
            "cam_tgt": (0.0, 0.0, 0.56),
            "lens": 45.0,
        },
    ]

    for spec in panel_specs:
        st = solve_leg(spec["frame"], p)
        scene.frame_set(spec["frame"])
        set_variant_visibility(
            frame_style=spec["frame_style"],
            footpad_style="Footpad_1_Saucer",
            show_reference=True,
        )
        ground.hide_render = not spec["show_ground"]
        ground.hide_viewport = not spec["show_ground"]
        if spec["show_ground"]:
            ground.location.z = st.footpad_sole_center[2] - 0.022
        cam.data.lens = spec["lens"]
        _aim_object(cam, spec["cam_loc"], spec["cam_tgt"])
        out_path = FRAMES_DIR / spec["file"]
        _render_to(scene, out_path)
        print(f"[Phase 1] Rendered {spec['file']} (frame {spec['frame']})")
        manifest["panels"].append(
            {
                "file": spec["file"],
                "title": spec["title"],
                "frame": spec["frame"],
                "splay_deg": round(st.splay_from_down_deg, 1),
                "span_m": round(st.footprint_span_m, 2),
                "belly_clearance_m": round(st.belly_clearance_m, 2),
                "nozzle_clearance_m": round(st.nozzle_clearance_m, 2),
                "l_main_m": round(st.l_main, 2),
                "l_brace_m": round(st.l_brace, 2),
            }
        )

    # ------------------------------------------------------------------
    # 2. Render 4 macro footpad close-ups (700x410 @ 44 samples)
    # ------------------------------------------------------------------
    _configure_cycles(scene, samples=44, width=700, height=410)
    scene.frame_set(70)
    st70 = solve_leg(70, p)
    az0 = math.radians(p.leg_azimuths_deg[0])  # 45 deg
    tip0 = local_to_world(st70.tip, az0)
    ground.hide_render = False
    ground.hide_viewport = False
    ground.location.z = st70.footpad_sole_center[2] - 0.022

    # Position macro camera + close key light onto Leg 0's footpad
    cam_az = az0 + math.radians(28.0)
    macro_tgt = (tip0[0], tip0[1], tip0[2] - 0.028)
    macro_cam_loc = (
        tip0[0] + 0.82 * math.cos(cam_az),
        tip0[1] + 0.82 * math.sin(cam_az),
        tip0[2] + 0.42,
    )
    cam.data.lens = 52.0
    _aim_object(cam, macro_cam_loc, macro_tgt)

    # Bring a dedicated macro key light close for crisp specular highlights on ribs/bolts
    macro_ldata = bpy.data.lights.new(name="Studio_MacroKey", type="AREA")
    macro_ldata.shape = "RECTANGLE"
    macro_ldata.energy = 65.0
    macro_ldata.size = 0.9
    macro_ldata.size_y = 0.7
    macro_ldata.color = (1.0, 0.98, 0.96)
    macro_lobj = bpy.data.objects.new("Studio_MacroKey", macro_ldata)
    scene.collection.objects.link(macro_lobj)
    _aim_object(
        macro_lobj,
        (tip0[0] + 0.95 * math.cos(az0 - 0.6), tip0[1] + 0.95 * math.sin(az0 - 0.6), tip0[2] + 0.95),
        macro_tgt,
    )

    footpad_specs = [
        ("fp_1_saucer.png", "Footpad_1_Saucer", "#1 RIBBED SAUCER — 10-Rib Spun 7075 Dish"),
        ("fp_3_octagonal.png", "Footpad_3_Octagonal", "#3 OCTAGONAL DUST-BOOT — Beveled CNC + EPDM Gaiter"),
        ("fp_4_trilobe.png", "Footpad_4_TriLobe", "#4 TRI-LOBE ROCKER — 3-Toe Articulated Claw"),
        ("fp_6_twinweb.png", "Footpad_6_TwinWeb", "#6 HEAVY TWIN-WEB — Bolted Expedition Gusset Plate"),
    ]
    for fname, coll_name, label in footpad_specs:
        set_variant_visibility(
            frame_style="SlimFlange",
            footpad_style=coll_name,
            show_reference=True,
        )
        _render_to(scene, FRAMES_DIR / fname)
        print(f"[Phase 1] Rendered macro {fname}")
        manifest["footpads"].append({"file": fname, "collection": coll_name, "title": label})

    # Hide macro light before rendering GIF
    macro_lobj.hide_render = True
    macro_lobj.hide_viewport = True

    # ------------------------------------------------------------------
    # 3. Render 28 forward kinematics GIF frames (640x432 @ 16 samples)
    # ------------------------------------------------------------------
    _configure_cycles(scene, samples=16, width=640, height=432)
    set_variant_visibility(
        frame_style="SlimFlange",
        footpad_style="Footpad_1_Saucer",
        show_reference=True,
    )
    ground.hide_render = True
    ground.hide_viewport = True
    cam.data.lens = 45.0
    _aim_object(cam, (1.85, -8.80, 1.60), (0.0, 0.0, 0.44))

    for idx, f_num in enumerate(GIF_FORWARD_FRAMES):
        st = solve_leg(f_num, p)
        scene.frame_set(f_num)
        fname = f"gif_{idx:02d}.png"
        _render_to(scene, FRAMES_DIR / fname)
        manifest["gif_frames"].append(
            {
                "file": fname,
                "frame": f_num,
                "state_label": st.state_label,
                "alpha_deg": round(st.alpha_deg, 1),
                "splay_deg": round(st.splay_from_down_deg, 1),
                "span_m": round(st.footprint_span_m, 2),
                "belly_clearance_m": round(st.belly_clearance_m, 2),
                "l_main_m": round(st.l_main, 2),
                "l_brace_m": round(st.l_brace, 2),
                "footpad_tilt_deg": round(st.footpad_tilt_deg, 1),
            }
        )
    print(f"[Phase 1] Rendered {len(GIF_FORWARD_FRAMES)} kinematics GIF frames")

    manifest_path = FRAMES_DIR / "manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    elapsed = time.monotonic() - t0
    print(f"[Phase 1] Done in {elapsed:.1f}s -> manifest: {manifest_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
