"""Headless Blender 4.2.9 LTS Phase 1 render driver for OOPS AF-50 'Peregrine' (5.0 m).

Pure rotary hinge + organically rounded teardrop dome shroud (zero external actuator arms).

Run via Blender 4.2.9 LTS (single clean command):
    /home/schau/.local/bin/blender --background --python mods/OOPS_Parts/flaps/render_phase1.py
"""

from __future__ import annotations

import json
from pathlib import Path
import sys
import time

_ROOT = Path(__file__).resolve().parents[3]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

import bpy  # type: ignore[import-not-found]  # noqa: E402
from mathutils import Vector  # type: ignore[import-not-found]  # noqa: E402

from mods.OOPS_Parts.flaps.builder import (  # noqa: E402
    _ensure_collection,
    build_af50_ssto_scene,
    build_axial_cross_section_wafer,
    build_flap_assembly,
    build_ssto_reference_hull,
    create_phase1_materials,
    set_flap_deploy,
)
from mods.OOPS_Parts.flaps.kinematics import (  # noqa: E402
    AF50_AFT,
    AF50_FWD,
    audit_flap_kinematics,
)

OUT_DIR = _ROOT / "mods" / "OOPS_Parts" / "flaps" / "out"
FRAMES_DIR = OUT_DIR / "frames"
BLEND_PATH = OUT_DIR / "af50_phase1.blend"

GIF_FORWARD_ANGLES: tuple[int, ...] = (0, 0, 5, 13, 22, 32, 43, 53, 63, 72, 79, 83, 85, 85)


def _aim_object(
    obj: bpy.types.Object,
    location: tuple[float, float, float],
    target: tuple[float, float, float],
    *,
    up_axis: str = "Y",
) -> None:
    loc = Vector(location)
    direction = Vector(target) - loc
    obj.location = loc
    obj.rotation_mode = "XYZ"
    obj.rotation_euler = direction.to_track_quat("-Z", up_axis).to_euler()


def _configure_cycles(
    scene: bpy.types.Scene,
    *,
    samples: int,
    width: int,
    height: int,
    exposure: float = -0.58,
) -> None:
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
    scene.view_settings.exposure = exposure


def _setup_studio_world(scene: bpy.types.Scene, *, bg_val: float = 0.22) -> None:
    world = bpy.data.worlds.new("AF_StudioWorld")
    scene.world = world
    world.use_nodes = True
    nt = world.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputWorld")
    bg = nt.nodes.new("ShaderNodeBackground")
    bg.inputs["Color"].default_value = (bg_val * 0.94, bg_val * 0.97, bg_val * 1.03, 1.0)
    bg.inputs["Strength"].default_value = 0.85
    nt.links.new(bg.outputs["Background"], out.inputs["Surface"])


def _add_area_light(
    coll: bpy.types.Collection,
    name: str,
    loc: tuple[float, float, float],
    tgt: tuple[float, float, float],
    energy: float,
    size_x: float,
    size_y: float,
    color: tuple[float, float, float] = (1.0, 1.0, 1.0),
) -> bpy.types.Object:
    ldata = bpy.data.lights.new(name=name, type="AREA")
    ldata.shape = "RECTANGLE"
    ldata.energy = energy
    ldata.size = size_x
    ldata.size_y = size_y
    ldata.color = color
    lobj = bpy.data.objects.new(name=name, object_data=ldata)
    coll.objects.link(lobj)
    _aim_object(lobj, loc, tgt)
    return lobj


def _add_camera(
    scene: bpy.types.Scene,
    coll: bpy.types.Collection,
    name: str,
    loc: tuple[float, float, float],
    tgt: tuple[float, float, float],
    *,
    lens: float = 44.0,
    ortho: bool = False,
    ortho_scale: float = 11.4,
    up_axis: str = "Y",
) -> bpy.types.Object:
    cdata = bpy.data.cameras.new(name=name)
    if ortho:
        cdata.type = "ORTHO"
        cdata.ortho_scale = ortho_scale
    else:
        cdata.type = "PERSP"
        cdata.lens = lens
    cdata.clip_start = 0.05
    cdata.clip_end = 400.0
    cobj = bpy.data.objects.new(name=name, object_data=cdata)
    coll.objects.link(cobj)
    _aim_object(cobj, loc, tgt, up_axis=up_axis)
    scene.camera = cobj
    return cobj


def _setup_tamed_studio_lights(
    coll: bpy.types.Collection,
    center: tuple[float, float, float],
    scale: float = 1.0,
) -> None:
    """Balanced off-axis studio softboxes — sculpts the organic teardrop dome with zero white clipping."""
    cx, cy, cz = center
    s = scale
    _add_area_light(
        coll, "KeySoftbox",
        (cx - 3.0 * s, cy + 16.0 * s, cz + 14.0 * s), center,
        energy=2500.0 * s * s, size_x=18.0 * s, size_y=18.0 * s, color=(1.0, 0.98, 0.95),
    )
    _add_area_light(
        coll, "CoolFill",
        (cx - 18.0 * s, cy + 8.0 * s, cz + 4.0 * s), center,
        energy=2100.0 * s * s, size_x=16.0 * s, size_y=16.0 * s, color=(0.86, 0.93, 1.0),
    )
    _add_area_light(
        coll, "WindwardSoftbox",
        (cx + 12.0 * s, cy - 16.0 * s, cz - 1.0 * s), center,
        energy=3500.0 * s * s, size_x=16.0 * s, size_y=16.0 * s, color=(0.94, 0.97, 1.0),
    )
    _add_area_light(
        coll, "TopRim",
        (cx - 5.0 * s, cy - 13.0 * s, cz + 16.0 * s), center,
        energy=2000.0 * s * s, size_x=12.0 * s, size_y=12.0 * s, color=(0.90, 0.95, 1.0),
    )


def _render_to(scene: bpy.types.Scene, path: Path) -> None:
    scene.render.filepath = str(path)
    bpy.ops.render.render(write_still=True)


def render_ssto_deploy_grid() -> dict[str, str]:
    """Render 4-state full 5.0 m SSTO deploy frames (0, 30, 45, 85 deg) & save af50_phase1.blend."""
    ctx = build_af50_ssto_scene(deploy_deg=45.0)
    scene = ctx["scene"]
    rigs = ctx["rigs"]
    _setup_studio_world(scene, bg_val=0.20)
    rig_coll = _ensure_collection("Studio_Rig")
    _setup_tamed_studio_lights(rig_coll, (0.0, 0.0, 1.8), scale=1.6)
    _add_camera(scene, rig_coll, "Cam_SSTO", (16.5, 42.0, 5.5), (0.0, 0.0, 1.6), lens=42.0)

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    bpy.ops.wm.save_as_mainfile(filepath=str(BLEND_PATH))

    _configure_cycles(scene, samples=40, width=840, height=920, exposure=-0.58)
    out_map: dict[str, str] = {}
    for deg in (0, 30, 45, 85):
        for r in rigs.values():
            set_flap_deploy(r, float(deg))
        p = FRAMES_DIR / f"deploy_{deg:02d}.png"
        _render_to(scene, p)
        out_map[f"deploy_{deg:02d}"] = str(p)
    return out_map


def render_macros_and_gif() -> dict[str, str]:
    out_map: dict[str, str] = {}

    # ------------------------------------------------------------------
    # Scene A: Single AF-50A Starboard on clean 13 m 5.0 m hull section
    # Renders: (A) Windward Teardrop Shroud + Cheek + Seal (85 deg),
    #          (B) Dorsal Teardrop Dome + Rotary Piano-Hinge Seam + Bolted Hatches (45 deg),
    #          (GIF) 14-frame smooth rotary 0..85 deg ping-pong sweep
    # ------------------------------------------------------------------
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    mats = create_phase1_materials()
    _setup_studio_world(scene, bg_val=0.22)

    hull_coll = _ensure_collection("Hull_Section")
    flap_coll = _ensure_collection("AF50A_Hero")
    rig_coll = _ensure_collection("Studio_Rig")

    build_ssto_reference_hull(
        hull_coll, mats, hull_diameter_m=5.0, z_aft_skirt=-6.6, z_nose_shoulder=6.6,
        include_nose_ogive=False, name="Hull_5m_Section",
    )
    rig_aft = build_flap_assembly(AF50_AFT, 1, z_offset=0.0, coll=flap_coll, mats=mats, deploy_deg=85.0)
    _setup_tamed_studio_lights(rig_coll, (2.8, 0.0, -0.2), scale=0.80)

    # Panel A — Full Uncropped Windward 3/4 Organic Teardrop Shroud, Cheek Lip & Braided Seal (85 deg)
    rake_w = _add_area_light(
        rig_coll, "WindwardRakeKey",
        (13.5, -5.0, 7.5), (2.9, -0.45, -0.25),
        energy=2600.0, size_x=7.0, size_y=9.0, color=(1.0, 0.98, 0.94),
    )
    _configure_cycles(scene, samples=48, width=1024, height=768, exposure=-0.50)
    set_flap_deploy(rig_aft, 85.0)
    _add_camera(scene, rig_coll, "Cam_Windward", (13.2, -13.6, -1.1), (3.0, -0.45, -0.25), lens=35.0)
    p_wind = FRAMES_DIR / "macro_windward_cheek.png"
    _render_to(scene, p_wind)
    out_map["macro_windward_cheek"] = str(p_wind)
    rake_w.hide_render = True

    # Panel B — Full Uncropped Dorsal 3/4 Rounded Teardrop Dome, Rotary Knuckles & Bolted Hatches (45 deg)
    # Soft off-axis grazing light sculpts the rounded teardrop dome & rotary knuckles cleanly with zero glare!
    dors_fill = _add_area_light(
        rig_coll, "DorsalSeamFill",
        (6.4, 3.8, -1.5), (2.7, 0.15, -0.20),
        energy=520.0, size_x=3.5, size_y=5.0, color=(0.96, 0.98, 1.0),
    )
    set_flap_deploy(rig_aft, 45.0)
    _configure_cycles(scene, samples=52, width=1024, height=768, exposure=-0.56)
    _add_camera(scene, rig_coll, "Cam_DorsalDome", (11.8, 9.4, 1.8), (2.9, 0.25, -0.25), lens=37.0)
    p_dors = FRAMES_DIR / "macro_dorsal_hinge.png"
    _render_to(scene, p_dors)
    out_map["macro_dorsal_hinge"] = str(p_dors)

    # 14-Frame Smooth Ping-Pong Rotary Deploy GIF (entire rounded teardrop dome + full blade sweep 0 <-> 85 deg!)
    _configure_cycles(scene, samples=28, width=720, height=540, exposure=-0.58)
    _add_camera(scene, rig_coll, "Cam_GIF", (13.4, 10.6, 3.8), (3.0, 0.25, -0.25), lens=37.0)
    gif_paths: list[str] = []
    for idx, deg in enumerate(GIF_FORWARD_ANGLES):
        set_flap_deploy(rig_aft, float(deg))
        pg = FRAMES_DIR / f"gif_{idx:02d}.png"
        _render_to(scene, pg)
        gif_paths.append(str(pg))
    out_map["gif_frames"] = json.dumps(gif_paths)
    _ = dors_fill

    # ------------------------------------------------------------------
    # Scene B: True Sunlit Axial Cross-Section Wafer (concept_02 Panel C match!)
    # ------------------------------------------------------------------
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    mats = create_phase1_materials()
    _setup_studio_world(scene, bg_val=0.22)

    slice_coll = _ensure_collection("Axial_CrossSection")
    rig_coll = _ensure_collection("Studio_Rig")
    build_axial_cross_section_wafer(AF50_AFT, slice_coll, mats)

    _add_area_light(rig_coll, "OrthoTopKey", (0.0, 1.5, 9.0), (0.0, 0.0, 0.0), energy=4200.0, size_x=14.0, size_y=12.0, color=(1.0, 0.99, 0.97))
    _add_area_light(rig_coll, "OrthoRim", (6.0, -6.0, 6.0), (0.0, 0.0, 0.0), energy=2200.0, size_x=10.0, size_y=10.0, color=(0.88, 0.94, 1.0))

    cdata = bpy.data.cameras.new("Cam_AxialOrtho")
    cdata.type = "ORTHO"
    cdata.ortho_scale = 11.4
    cdata.clip_start = 0.1
    cdata.clip_end = 50.0
    cobj = bpy.data.objects.new("Cam_AxialOrtho", cdata)
    rig_coll.objects.link(cobj)
    cobj.location = (0.0, 0.30, 10.0)
    cobj.rotation_mode = "XYZ"
    cobj.rotation_euler = (0.0, 0.0, 0.0)
    scene.camera = cobj

    _configure_cycles(scene, samples=44, width=1024, height=768, exposure=-0.45)
    p_axial = FRAMES_DIR / "macro_axial_kinematics.png"
    _render_to(scene, p_axial)
    out_map["macro_axial_kinematics"] = str(p_axial)

    # ------------------------------------------------------------------
    # Scene C: Chiral 4-Part Lineup (AF-50F Fwd L/R + AF-50A Aft L/R)
    # ------------------------------------------------------------------
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    mats = create_phase1_materials()
    _setup_studio_world(scene, bg_val=0.22)

    lineup_coll = _ensure_collection("Chiral_Lineup")
    rig_coll = _ensure_collection("Studio_Rig")

    for cx, spec, hull_h in ((-5.6, AF50_FWD, 4.4), (+5.6, AF50_AFT, 5.8)):
        h_obj = build_ssto_reference_hull(
            lineup_coll, mats, hull_diameter_m=5.0, z_aft_skirt=-hull_h, z_nose_shoulder=hull_h,
            include_nose_ogive=False, name=f"RefHull_{spec.role}",
        )
        h_obj.location.x = cx
        for side in (-1, 1):
            r_fl = build_flap_assembly(
                spec, side, z_offset=0.0, coll=lineup_coll, mats=mats,
                deploy_deg=78.0, prefix=f"Lineup_{spec.role}_{'R' if side > 0 else 'L'}",
            )
            r_fl.root_empty.location.x = cx

    _setup_tamed_studio_lights(rig_coll, (0.0, 0.0, 0.0), scale=1.5)
    _add_camera(scene, rig_coll, "Cam_Lineup", (0.0, -32.5, 4.0), (0.0, 0.0, -0.15), lens=44.0)
    _configure_cycles(scene, samples=44, width=1024, height=768, exposure=-0.56)
    p_chiral = FRAMES_DIR / "macro_chiral_pairs.png"
    _render_to(scene, p_chiral)
    out_map["macro_chiral_pairs"] = str(p_chiral)

    return out_map


def main() -> None:
    t0 = time.monotonic()
    FRAMES_DIR.mkdir(parents=True, exist_ok=True)
    rep_fwd = audit_flap_kinematics(AF50_FWD, side=1)
    rep_aft = audit_flap_kinematics(AF50_AFT, side=1)

    manifest: dict[str, object] = {
        "af50_fwd_audit": rep_fwd.__dict__,
        "af50_aft_audit": rep_aft.__dict__,
        "gif_forward_angles": list(GIF_FORWARD_ANGLES),
        "frames": {},
    }
    frames: dict[str, str] = {}
    frames.update(render_ssto_deploy_grid())
    frames.update(render_macros_and_gif())
    manifest["frames"] = frames
    manifest["elapsed_s"] = round(time.monotonic() - t0, 1)

    (FRAMES_DIR / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    print(f"AF-50 Phase 1 render complete in {manifest['elapsed_s']}s -> {FRAMES_DIR}")


if __name__ == "__main__":
    main()
