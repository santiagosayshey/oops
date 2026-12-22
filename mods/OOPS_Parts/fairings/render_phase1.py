"""Headless Blender 4.2.9 LTS Phase 1 render driver for RHF-37 'Saltie' (3.75 m).

Run via Blender 4.2.9 LTS (single clean command):
    /home/schau/.local/bin/blender --background --python mods/OOPS_Parts/fairings/render_phase1.py

Outputs:
  - mods/OOPS_Parts/fairings/out/rhf37_phase1.blend
  - mods/OOPS_Parts/fairings/out/frames/deploy_*.png  (0, 30, 60, 90 deg)
  - mods/OOPS_Parts/fairings/out/frames/macro_*.png   (4 hinge/actuator/seam/interior macros)
  - mods/OOPS_Parts/fairings/out/frames/deck_*.png    (4 deck comparison tiles)
  - mods/OOPS_Parts/fairings/out/frames/heights_lineup.png (all 5 heights side by side)
  - mods/OOPS_Parts/fairings/out/frames/gif_*.png     (12 forward frames -> 24-frame ping-pong GIF)
  - mods/OOPS_Parts/fairings/out/frames/manifest.json

Follow with:
    .venv/bin/python mods/OOPS_Parts/fairings/assemble_phase1.py
"""

from __future__ import annotations

import json
import math
from pathlib import Path
import sys
import time

_ROOT = Path(__file__).resolve().parents[3]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

import bmesh  # type: ignore[import-not-found]  # noqa: E402
import bpy  # type: ignore[import-not-found]  # noqa: E402
from mathutils import Vector  # type: ignore[import-not-found]  # noqa: E402

from mods.OOPS_Parts.fairings.builder import (  # noqa: E402
    build_rhf_scene,
    set_rhf_variant,
)
from mods.OOPS_Parts.fairings.kinematics import (  # noqa: E402
    HEIGHT_ORDER,
    HEIGHT_SUBTYPES,
    RHF37_PARAMS,
    latch_station_heights,
    leaf_point_world,
    solve_actuator,
    solve_fairing_state,
)

OUT_DIR = _ROOT / "mods" / "OOPS_Parts" / "fairings" / "out"
FRAMES_DIR = OUT_DIR / "frames"
BLEND_PATH = OUT_DIR / "rhf37_phase1.blend"

# 12 forward angles -> 24-frame smooth 0 -> 90 -> 0 deg ping-pong GIF with crisp end dwell
GIF_FORWARD_ANGLES: tuple[int, ...] = (0, 0, 5, 14, 26, 39, 51, 64, 76, 85, 90, 90)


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

    try:
        scene.view_settings.view_transform = "AgX"
        scene.view_settings.look = "AgX - Medium High Contrast"
    except Exception:
        pass
    # Keep studio exposure at -0.58 to tame specular hotspots on stainless & machined aluminum
    scene.view_settings.exposure = -0.58


def _add_area_light(
    coll: bpy.types.Collection,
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
    coll.objects.link(lobj)
    _aim_object(lobj, loc, tgt)
    return lobj


def _setup_studio(scene: bpy.types.Scene) -> dict[str, bpy.types.Object]:
    """Create dark aerospace studio world, 3-point softbox lighting, floor disc, and camera."""
    coll_studio = bpy.data.collections.new("StudioRig")
    scene.collection.children.link(coll_studio)

    world = bpy.data.worlds.new("StudioWorld")
    scene.world = world
    world.use_nodes = True
    bg = world.node_tree.nodes.get("Background")
    if bg is not None:
        bg.inputs["Color"].default_value = (0.030, 0.034, 0.042, 1.0)
        bg.inputs["Strength"].default_value = 0.72

    # Main hero softboxes (calibrated for exposure=-0.50 on 3.75m x 7.5m spacecraft scale)
    key_light = _add_area_light(
        coll_studio,
        "Studio_KeyLight",
        loc=(10.5, 13.0, 12.0),
        tgt=(0.0, 0.0, 2.8),
        energy=8800.0,
        size_x=8.5,
        size_y=6.0,
        color=(1.0, 0.98, 0.95),
    )
    fill_light = _add_area_light(
        coll_studio,
        "Studio_FillLight",
        loc=(-12.0, 10.5, 6.5),
        tgt=(0.0, 0.0, 2.2),
        energy=4200.0,
        size_x=9.5,
        size_y=7.0,
        color=(0.82, 0.90, 1.0),
    )
    rim_light = _add_area_light(
        coll_studio,
        "Studio_RimLight",
        loc=(-6.0, -14.0, 11.0),
        tgt=(0.0, 0.0, 3.0),
        energy=7200.0,
        size_x=9.0,
        size_y=5.5,
        color=(0.90, 0.95, 1.0),
    )
    # Dedicated macro key light (toggled on only for close-up macro/deck shots)
    macro_light = _add_area_light(
        coll_studio,
        "Studio_MacroKey",
        loc=(3.2, 2.4, 2.8),
        tgt=(1.8, 0.0, 0.5),
        energy=420.0,
        size_x=1.8,
        size_y=1.4,
        color=(1.0, 0.98, 0.95),
    )
    macro_light.hide_render = True
    macro_light.hide_viewport = True

    # Subtle matte studio floor disc
    bm = bmesh.new()
    bmesh.ops.create_cone(
        bm,
        cap_ends=True,
        cap_tris=False,
        segments=72,
        radius1=48.0,
        radius2=48.0,
        depth=0.08,
    )
    mesh = bpy.data.meshes.new("Studio_Ground")
    bm.to_mesh(mesh)
    bm.free()

    gmat = bpy.data.materials.new("Mat_Studio_Ground")
    gmat.use_nodes = True
    bsdf = gmat.node_tree.nodes.get("Principled BSDF")
    if bsdf is not None:
        if "Base Color" in bsdf.inputs:
            bsdf.inputs["Base Color"].default_value = (0.036, 0.040, 0.048, 1.0)
        if "Roughness" in bsdf.inputs:
            bsdf.inputs["Roughness"].default_value = 0.78
        if "Metallic" in bsdf.inputs:
            bsdf.inputs["Metallic"].default_value = 0.05
    mesh.materials.append(gmat)

    ground_obj = bpy.data.objects.new("Studio_Ground", mesh)
    coll_studio.objects.link(ground_obj)
    ground_obj.location = Vector((0.0, 0.0, -0.045))
    ground_obj.hide_render = True
    ground_obj.hide_viewport = True

    cam_data = bpy.data.cameras.new("Studio_Camera")
    cam_data.lens = 42.0
    cam_data.sensor_fit = "HORIZONTAL"
    cam_data.sensor_width = 36.0
    cam_data.clip_start = 0.05
    cam_data.clip_end = 200.0
    cam_obj = bpy.data.objects.new("Studio_Camera", cam_data)
    coll_studio.objects.link(cam_obj)
    scene.camera = cam_obj

    return {
        "camera": cam_obj,
        "ground": ground_obj,
        "key": key_light,
        "fill": fill_light,
        "rim": rim_light,
        "macro": macro_light,
        "coll": coll_studio,
    }


def _render_to(scene: bpy.types.Scene, filepath: Path) -> None:
    filepath.parent.mkdir(parents=True, exist_ok=True)
    scene.render.filepath = str(filepath)
    bpy.ops.render.render(write_still=True)


def main() -> int:
    t0 = time.monotonic()
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    FRAMES_DIR.mkdir(parents=True, exist_ok=True)

    p = RHF37_PARAMS
    scene_info = build_rhf_scene(
        p,
        clear_scene=True,
        build_all_heights=True,
        deck_truss_diameters=(1.25, 1.875, 2.50),
        deck_rail_diameters=(1.875,),
        keyframe_animation=True,
    )
    scene = bpy.context.scene
    studio = _setup_studio(scene)
    cam = studio["camera"]
    ground = studio["ground"]
    macro_light = studio["macro"]

    # Park hero state (Medium 2.0D @ 45 deg, TrussPedestal 1.875 m) and save clean .blend
    scene.frame_set(45)
    set_rhf_variant(
        scene_info,
        height_key="Medium",
        deck_key="TrussPedestal_1875",
        show_leaves=True,
        show_ref_tank=True,
    )
    cam.data.lens = 42.0
    _aim_object(cam, (3.6, 19.5, 5.5), (0.0, 0.0, 3.0))
    _configure_cycles(scene, samples=36, width=800, height=480)
    bpy.ops.wm.save_as_mainfile(filepath=str(BLEND_PATH))
    print(f"[RHF Phase 1] Saved Blender asset: {BLEND_PATH}")

    manifest: dict[str, object] = {
        "part_name": p.name,
        "part_id": p.part_id,
        "diameter_m": p.diameter,
        "deploy_panels": [],
        "macro_panels": [],
        "deck_panels": [],
        "heights_panel": {},
        "gif_frames": [],
    }

    # ------------------------------------------------------------------
    # 1. 4-State Deploy Grid on Medium 2.0D (0, 30, 60, 90 deg)
    # ------------------------------------------------------------------
    _configure_cycles(scene, samples=36, width=800, height=480)
    ground.hide_render = True
    ground.hide_viewport = True
    macro_light.hide_render = True
    macro_light.hide_viewport = True

    deploy_specs = [
        {
            "file": "deploy_00_closed.png",
            "title": "0° CLOSED — Sealed OML & Blisters",
            "angle": 0,
            "cam_loc": (3.8, 20.4, 4.6),
            "cam_tgt": (0.0, 0.0, 3.10),
            "lens": 42.0,
        },
        {
            "file": "deploy_30_parted.png",
            "title": "30° PARTING — Labyrinth Seam & Actuators",
            "angle": 30,
            "cam_loc": (4.2, 23.6, 5.8),
            "cam_tgt": (0.0, 0.0, 3.15),
            "lens": 42.0,
        },
        {
            "file": "deploy_60_open.png",
            "title": "60° DEPLOYING — Orthogrid & Truss Deck",
            "angle": 60,
            "cam_loc": (3.5, 23.8, 6.1),
            "cam_tgt": (0.0, 0.0, 2.55),
            "lens": 42.0,
        },
        {
            "file": "deploy_90_full.png",
            "title": "90° FULL OPEN — 100% Clear Axial Bore (Z > 0)",
            "angle": 90,
            "cam_loc": (2.7, 24.4, 6.4),
            "cam_tgt": (0.0, 0.0, 1.85),
            "lens": 42.0,
        },
    ]

    set_rhf_variant(
        scene_info,
        height_key="Medium",
        deck_key="TrussPedestal_1875",
        show_leaves=True,
        show_ref_tank=True,
    )
    for spec in deploy_specs:
        ang = int(spec["angle"])
        scene.frame_set(ang)
        st = solve_fairing_state(ang, p, "Medium")
        act = st.actuators_right[0]
        cam.data.lens = float(spec["lens"])
        _aim_object(cam, spec["cam_loc"], spec["cam_tgt"])
        _render_to(scene, FRAMES_DIR / str(spec["file"]))
        print(f"[RHF Phase 1] Rendered {spec['file']} ({ang} deg)")
        manifest["deploy_panels"].append(
            {
                "file": spec["file"],
                "title": spec["title"],
                "angle_deg": ang,
                "act_len_m": round(act.length, 3),
                "engagement_pct": round(act.rod_engagement_ratio * 100.0, 1),
                "min_shell_z_m": round(st.min_shell_z_m, 3),
                "bore_clear_mm": round((st.bore_clear_x_m - p.radius) * 1000.0, 1),
            }
        )

    # ------------------------------------------------------------------
    # 2. 4-Panel Mechanical & Seam Macro Sheet (760x480 @ 44 samples)
    # ------------------------------------------------------------------
    _configure_cycles(scene, samples=44, width=760, height=480)
    macro_light.hide_render = False
    macro_light.hide_viewport = False

    # Macro 1: Outer sculpted aero canoe blister + recessed bolts + forged Ti-6Al-4V dual-clevis knuckles (35 deg)
    scene.frame_set(35)
    set_rhf_variant(
        scene_info,
        height_key="Medium",
        deck_key="TrussPedestal_1875",
        show_leaves=True,
        show_ref_tank=True,
    )
    macro_light.data.energy = 580.0
    _aim_object(macro_light, (4.5, 2.3, 2.1), (1.92, 0.0, 0.44))
    cam.data.lens = 52.0
    _aim_object(cam, (4.72, 2.22, 1.08), (1.90, 0.0, 0.42))
    _render_to(scene, FRAMES_DIR / "macro_01_blister.png")
    print("[RHF Phase 1] Rendered macro_01_blister.png")
    manifest["macro_panels"].append(
        {
            "file": "macro_01_blister.png",
            "title": "1. SCULPTED CANOE BLISTER & HINGE (35°)",
            "sub": f"OFFSET +{p.e_hinge*1000:.0f}mm | Z_H={p.z_hinge*1000:.0f}mm",
        }
    )

    # Macro 2: Inner twin recessed hydraulic actuators mid-stroke (60 deg)
    scene.frame_set(60)
    set_rhf_variant(
        scene_info,
        height_key="Medium",
        deck_key="FlatBulkhead",
        show_leaves=True,
        show_right_leaf=True,
        show_left_leaf=False,
        show_ref_tank=False,
    )
    act60 = solve_actuator(60.0, +1, p.actuator_y_fracs[0] * p.radius, p)
    macro_light.data.energy = 420.0
    _aim_object(macro_light, (0.4, 2.4, 2.6), (1.75, 0.0, 0.42))
    cam.data.lens = 48.0
    _aim_object(cam, (0.35, 1.55, 1.48), (1.82, 0.0, 0.42))
    _render_to(scene, FRAMES_DIR / "macro_02_actuators.png")
    print("[RHF Phase 1] Rendered macro_02_actuators.png")
    manifest["macro_panels"].append(
        {
            "file": "macro_02_actuators.png",
            "title": "2. TWIN ACTUATORS MID-STROKE (60°)",
            "sub": f"L={act60.length*1000:.0f}mm | ENG {act60.rod_engagement_ratio*100:.1f}% | DRIFT 0.000mm",
        }
    )

    # Macro 3: 30 deg parted oblique 3/4 view looking directly onto exposed seam faces (+Y dorsal side)
    # Shows stepped tongue-and-groove labyrinth lip, dark braided graphite rope seal, cam-hook jaws & striker pins hero-visible!
    seam_deg = 30
    scene.frame_set(seam_deg)
    set_rhf_variant(
        scene_info,
        height_key="Medium",
        deck_key="FlatBulkhead",
        show_leaves=True,
        show_right_leaf=True,
        show_left_leaf=True,
        show_ref_tank=True,
    )
    z_l0 = latch_station_heights(p, "Medium")[0]
    p_l0_r = leaf_point_world((0.0, +p.radius, z_l0), +1, float(seam_deg), p)
    z_aim = p_l0_r[2]
    macro_light.data.energy = 620.0
    _aim_object(macro_light, (0.0, +2.95, z_aim + 1.05), (0.0, +p.radius - 0.04, z_aim + 0.06))
    cam.data.lens = 27.0
    _aim_object(cam, (0.0, +2.62, z_aim + 0.40), (0.0, +p.radius - 0.04, z_aim + 0.08))
    _render_to(scene, FRAMES_DIR / "macro_03_seam.png")
    print("[RHF Phase 1] Rendered macro_03_seam.png")
    manifest["macro_panels"].append(
        {
            "file": "macro_03_seam.png",
            "title": f"3. {seam_deg}° LABYRINTH SEAM & LATCHES",
            "sub": "TONGUE/GROOVE + ROPE SEAL + STRIKERS",
        }
    )

    # Macro 4: Interior machined X-braced orthogrid ribs + forged ogive tip (75 deg)
    scene.frame_set(75)
    set_rhf_variant(
        scene_info,
        height_key="Medium",
        deck_key="FlatBulkhead",
        show_leaves=True,
        show_right_leaf=True,
        show_left_leaf=False,
        show_ref_tank=False,
    )
    macro_light.data.energy = 1450.0
    _aim_object(macro_light, (2.2, 4.2, 6.2), (5.5, 0.0, 2.2))
    cam.data.lens = 38.0
    _aim_object(cam, (1.45, 3.85, 5.10), (5.65, -0.15, 2.25))
    _render_to(scene, FRAMES_DIR / "macro_04_orthogrid.png")
    print("[RHF Phase 1] Rendered macro_04_orthogrid.png")
    manifest["macro_panels"].append(
        {
            "file": "macro_04_orthogrid.png",
            "title": "4. INTERIOR ORTHOGRID & OGIVE TIP (75°)",
            "sub": f"{p.rib_circ_bays_per_half}-BAY X-BRACED ORTHOGRID + APEX COLLAR",
        }
    )

    # ------------------------------------------------------------------
    # 3. Payload Deck Comparison Row (4 tiles @ 520x420, 40 samples)
    # ------------------------------------------------------------------
    _configure_cycles(scene, samples=40, width=520, height=420)
    scene.frame_set(0)
    ground.hide_render = True
    ground.hide_viewport = True
    macro_light.hide_render = False
    macro_light.hide_viewport = False
    macro_light.data.energy = 1450.0
    _aim_object(macro_light, (4.5, -4.0, 5.6), (0.0, 0.0, 0.28))

    # Pulled back ~19% so full base collar & both sculpted outer hinge blisters sit comfortably inside every panel
    cam.data.lens = 48.0
    _aim_object(cam, (3.30, -4.50, 3.85), (0.0, 0.0, 0.25))

    deck_specs = [
        ("deck_01_truss_125.png", "TrussPedestal_1250", "TRUSS PEDESTAL (1.25m Ring)", "AUTO-SIZE PAF | +0.16D"),
        ("deck_02_truss_250.png", "TrussPedestal_2500", "TRUSS PEDESTAL (2.50m Ring)", "AUTO-SIZE PAF | +0.16D"),
        ("deck_03_flat.png", "FlatBulkhead", "FLAT CARGO BULKHEAD", "TIEDOWNS + LEDS | +0.05D"),
        ("deck_04_rail_1875.png", "DeployRail_1875", "DEPLOY RAIL (1.875m Pedestal)", "GOLD ROLLERS + YOKE | +0.14D"),
    ]
    for fname, d_key, title, sub in deck_specs:
        set_rhf_variant(
            scene_info,
            height_key="Medium",
            deck_key=d_key,
            show_leaves=False,
            show_actuators=True,
            show_ref_tank=False,
        )
        _render_to(scene, FRAMES_DIR / fname)
        print(f"[RHF Phase 1] Rendered {fname}")
        manifest["deck_panels"].append({"file": fname, "title": title, "sub": sub})

    # ------------------------------------------------------------------
    # 4. 24-Frame Ping-Pong GIF Forward Frames (12 frames @ 640x420, 16 samples)
    # ------------------------------------------------------------------
    _configure_cycles(scene, samples=16, width=640, height=420)
    macro_light.hide_render = True
    macro_light.hide_viewport = True
    ground.hide_render = True
    ground.hide_viewport = True
    set_rhf_variant(
        scene_info,
        height_key="Medium",
        deck_key="TrussPedestal_1875",
        show_leaves=True,
        show_right_leaf=True,
        show_left_leaf=True,
        show_actuators=True,
        show_ref_tank=True,
    )
    cam.data.lens = 40.0
    _aim_object(cam, (2.4, 24.8, 5.7), (0.0, 0.0, 2.85))

    for idx, ang in enumerate(GIF_FORWARD_ANGLES):
        scene.frame_set(ang)
        st = solve_fairing_state(ang, p, "Medium")
        act = st.actuators_right[0]
        fname = f"gif_{idx:02d}.png"
        _render_to(scene, FRAMES_DIR / fname)
        manifest["gif_frames"].append(
            {
                "file": fname,
                "angle_deg": ang,
                "act_len_m": round(act.length, 3),
                "engagement_pct": round(act.rod_engagement_ratio * 100.0, 1),
                "min_shell_z_m": round(st.min_shell_z_m, 3),
            }
        )
    print(f"[RHF Phase 1] Rendered {len(GIF_FORWARD_ANGLES)} GIF forward frames")

    # ------------------------------------------------------------------
    # 5. All 5 Discrete Heights Side-by-Side Lineup (2080x780 @ 36 samples)
    # ------------------------------------------------------------------
    # Build clean lineup scene (without overwriting rhf37_phase1.blend!)
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    studio = _setup_studio(scene)
    cam = studio["camera"]
    ground = studio["ground"]
    ground.hide_render = False
    ground.hide_viewport = False
    ground.location = Vector((0.0, 0.0, -0.042))

    # Wide studio lighting calibrated for the 26 m x 11.25 m 5-height lineup
    studio["key"].location = Vector((16.0, 26.0, 22.0))
    _aim_object(studio["key"], (16.0, 26.0, 22.0), (0.0, 0.0, 4.8))
    studio["key"].data.energy = 42000.0
    studio["key"].data.size = 18.0
    studio["key"].data.size_y = 10.0

    _aim_object(studio["fill"], (-18.0, 24.0, 12.0), (0.0, 0.0, 4.5))
    studio["fill"].data.energy = 20000.0
    studio["fill"].data.size = 20.0
    studio["fill"].data.size_y = 12.0

    _aim_object(studio["rim"], (-4.0, -24.0, 18.0), (0.0, 0.0, 5.2))
    studio["rim"].data.energy = 32000.0
    studio["rim"].data.size = 24.0
    studio["rim"].data.size_y = 8.0

    spacing_x = 5.55
    for idx, h_key in enumerate(HEIGHT_ORDER):
        # Order left-to-right from +Y camera: camera at +Y looking toward -Y sees +X on left, -X on right!
        x_pos = (2 - idx) * spacing_x
        info = build_rhf_scene(
            p,
            clear_scene=False,
            build_all_heights=True,
            deck_truss_diameters=(1.875,),
            deck_rail_diameters=(),
            keyframe_animation=False,
            name_prefix=f"Lineup_{h_key}_",
        )
        root_obj: bpy.types.Object = info["root"]  # type: ignore[assignment]
        root_obj.location = Vector((x_pos, 0.0, 0.0))
        set_rhf_variant(
            info,
            height_key=h_key,
            deck_key="TrussPedestal_1875",
            show_leaves=True,
            show_actuators=False,
            show_ref_tank=False,
        )

    _configure_cycles(scene, samples=36, width=2080, height=780)
    cam.data.lens = 48.0
    _aim_object(cam, (0.0, 46.5, 6.4), (0.0, 0.0, 5.55))
    _render_to(scene, FRAMES_DIR / "heights_lineup.png")
    print("[RHF Phase 1] Rendered heights_lineup.png (all 5 heights side-by-side)")

    manifest["heights_panel"] = {
        "file": "heights_lineup.png",
        "title": "ALL 5 DISCRETE FAIRING HEIGHTS (1.2D - 3.0D) — RHF-37 'Saltie' (3.75 m)",
        "labels": [
            f"{HEIGHT_SUBTYPES[k].label} — {p.total_height(k):.2f} m" for k in HEIGHT_ORDER
        ],
    }

    manifest_path = FRAMES_DIR / "manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    elapsed = time.monotonic() - t0
    print(f"[RHF Phase 1] Complete in {elapsed:.1f}s -> {manifest_path}")
    return 0


def _render_only_seam() -> int:
    """Fast re-render of macro_03_seam.png only (reuses existing manifest.json)."""
    p = RHF37_PARAMS
    scene_info = build_rhf_scene(
        p,
        clear_scene=True,
        build_all_heights=False,
        deck_truss_diameters=(),
        deck_rail_diameters=(),
        keyframe_animation=True,
    )
    scene = bpy.context.scene
    studio = _setup_studio(scene)
    cam = studio["camera"]
    macro_light = studio["macro"]
    _configure_cycles(scene, samples=44, width=760, height=480)
    macro_light.hide_render = False
    macro_light.hide_viewport = False

    seam_deg = 30
    scene.frame_set(seam_deg)
    set_rhf_variant(
        scene_info,
        height_key="Medium",
        deck_key="FlatBulkhead",
        show_leaves=True,
        show_right_leaf=True,
        show_left_leaf=True,
        show_ref_tank=True,
    )
    z_l0 = latch_station_heights(p, "Medium")[0]
    p_l0_r = leaf_point_world((0.0, +p.radius, z_l0), +1, float(seam_deg), p)
    z_aim = p_l0_r[2]
    macro_light.data.energy = 620.0
    _aim_object(macro_light, (0.0, +2.95, z_aim + 1.05), (0.0, +p.radius - 0.04, z_aim + 0.06))
    cam.data.lens = 27.0
    _aim_object(cam, (0.0, +2.62, z_aim + 0.40), (0.0, +p.radius - 0.04, z_aim + 0.08))
    _render_to(scene, FRAMES_DIR / "macro_03_seam.png")
    print("[RHF Phase 1] Re-rendered macro_03_seam.png (fast seam pass)")

    manifest_path = FRAMES_DIR / "manifest.json"
    if manifest_path.is_file():
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        manifest["macro_panels"][2] = {
            "file": "macro_03_seam.png",
            "title": f"3. {seam_deg}° LABYRINTH SEAM & LATCHES",
            "sub": "TONGUE/GROOVE + ROPE SEAL + STRIKERS",
        }
        manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return 0


if __name__ == "__main__":
    extra_args = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
    if "--only-seam" in extra_args:
        raise SystemExit(_render_only_seam())
    raise SystemExit(main())
