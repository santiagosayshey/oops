"""Headless Blender 4.2.9 LTS Phase 1 Rev 2 render driver for OOPS `PRS` Hero Pair.

Builds & saves `.blend` files for BOTH Phase 1 Rev 2 hero parts:
  - `out/prs_rm1_phase1.blend` (`PRS-RM1 'Levante'` 0.24 x 0.44 x 0.065 m faceted mortar cartridge)
  - `out/prs_mi12_phase1.blend` (`PRS-MI12 'Alize'` 1.25 x 0.20 m ultra-slim wafer + single-side exit)

Renders:
  - 4-state grid for `PRS-RM1` (Stowed / Open Packed / Deployed + Canopy / Cut Compact Dish)
  - 4-state grid for `PRS-MI12` (Stowed / Open Packed / Deployed Single-Side Riser / Cut Tight Bay)
  - 4 mechanical macros (RM1 faceted bevel & hull gap, RM1 tight mortar dish & Blue LED,
    MI12 top ortho FreeIva + ±32 deg pocket, MI12 true side elevation single-side fairlead & 5 deg riser)
  - Full 14-step chute extraction -> reefed streaming -> inflated Disk-Gap-Band animation GIF!

Run via Blender 4.2.9 LTS as a single clean command:
    /home/schau/.local/bin/blender --background --python mods/OOPS_Parts/parachutes/render_phase1.py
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

from mods.OOPS_Parts.parachutes.builder import (  # noqa: E402
    build_inline_wafer,
    build_radial_cartridge,
    build_ref_athena_nose_stack,
    build_ref_tank_wall,
    create_phase1_materials,
    ensure_collection,
    set_inline_wafer_state,
    set_radial_cartridge_state,
)
from mods.OOPS_Parts.parachutes.kinematics import (  # noqa: E402
    PRS_MI12,
    PRS_RM1,
    audit_inline_wafer,
    audit_radial_cartridge,
)

OUT_DIR = _ROOT / "mods" / "OOPS_Parts" / "parachutes" / "out"
FRAMES_DIR = OUT_DIR / "frames"
BLEND_RM1 = OUT_DIR / "prs_rm1_phase1.blend"
BLEND_MI12 = OUT_DIR / "prs_mi12_phase1.blend"

# Full deployment extraction sequence: (open_deg, show_bag, extract_t, led_state, label)
GIF_SEQUENCE: tuple[tuple[int, bool, float, str, str], ...] = (
    (0,   True,  0.00, "standby", "STOWED (0 deg)"),
    (0,   True,  0.00, "orange",  "ARMED · STANDBY"),
    (42,  True,  0.00, "orange",  "HATCH POPPING (42 deg)"),
    (105, True,  0.00, "orange",  "HATCH OPEN (105 deg)"),
    (105, False, 0.14, "blue",    "MORTAR EJECT · EXTRACTING"),
    (105, False, 0.28, "blue",    "BAG & RISER EXTRACTING"),
    (105, False, 0.44, "blue",    "SEMI-DEPLOY · REEFED"),
    (105, False, 0.58, "blue",    "SEMI-DEPLOY · STREAMING"),
    (105, False, 0.72, "blue",    "DISREEFING · INFLATING"),
    (105, False, 0.86, "green",   "INFLATING · BILLOWING"),
    (105, False, 1.00, "green",   "DEPLOYED · FULL CANOPY"),
    (105, False, 1.00, "green",   "DEPLOYED · FULL CANOPY"),
    (105, False, 1.00, "green",   "DEPLOYED · FULL CANOPY"),
)


def _clear_scene() -> None:
    bpy.ops.wm.read_factory_settings(use_empty=True)


def _aim(
    obj: bpy.types.Object,
    loc: tuple[float, float, float],
    tgt: tuple[float, float, float],
    *,
    world_up: tuple[float, float, float] = (0.0, 0.0, 1.0),
) -> None:
    v_loc = Vector(loc)
    fwd = (Vector(tgt) - v_loc).normalized()
    up_ref = Vector(world_up).normalized()
    right = fwd.cross(up_ref).normalized()
    up = right.cross(fwd).normalized()
    # Blender camera local axes: +X=right, +Y=up, -Z=fwd (so +Z=-fwd)
    from mathutils import Matrix  # type: ignore[import-not-found]
    rot_m = Matrix((
        (right.x, up.x, -fwd.x),
        (right.y, up.y, -fwd.y),
        (right.z, up.z, -fwd.z),
    ))
    obj.location = v_loc
    obj.rotation_mode = "XYZ"
    obj.rotation_euler = rot_m.to_euler()


def _configure_cycles(
    scene: bpy.types.Scene,
    *,
    samples: int,
    width: int,
    height: int,
    exposure: float = -0.45,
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
    scene.cycles.transmission_bounces = 1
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


def _setup_studio_world(scene: bpy.types.Scene, bg_val: float = 0.16) -> None:
    world = bpy.data.worlds.new("PRS_StudioWorld")
    scene.world = world
    world.use_nodes = True
    nt = world.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputWorld")
    bg = nt.nodes.new("ShaderNodeBackground")
    bg.inputs["Color"].default_value = (bg_val * 0.94, bg_val * 0.98, bg_val * 1.05, 1.0)
    bg.inputs["Strength"].default_value = 0.92
    nt.links.new(bg.outputs["Background"], out.inputs["Surface"])


def _add_area_light(
    coll: bpy.types.Collection,
    name: str,
    loc: tuple[float, float, float],
    tgt: tuple[float, float, float],
    energy: float,
    sx: float,
    sy: float,
    color: tuple[float, float, float] = (1.0, 1.0, 1.0),
) -> bpy.types.Object:
    ld = bpy.data.lights.new(name=name, type="AREA")
    ld.shape = "RECTANGLE"
    ld.energy = energy
    ld.size = sx
    ld.size_y = sy
    ld.color = color
    lo = bpy.data.objects.new(name=name, object_data=ld)
    coll.objects.link(lo)
    _aim(lo, loc, tgt)
    return lo


def _add_camera(
    scene: bpy.types.Scene,
    coll: bpy.types.Collection,
    name: str,
    loc: tuple[float, float, float],
    tgt: tuple[float, float, float] | None,
    *,
    lens: float = 48.0,
    ortho: bool = False,
    ortho_scale: float = 1.6,
    explicit_rot_euler: tuple[float, float, float] | None = None,
    world_up: tuple[float, float, float] = (0.0, 0.0, 1.0),
) -> bpy.types.Object:
    cd = bpy.data.cameras.new(name=name)
    if ortho:
        cd.type = "ORTHO"
        cd.ortho_scale = ortho_scale
    else:
        cd.type = "PERSP"
        cd.lens = lens
    cd.clip_start = 0.02
    cd.clip_end = 100.0
    co = bpy.data.objects.new(name=name, object_data=cd)
    coll.objects.link(co)
    if explicit_rot_euler is not None:
        co.location = Vector(loc)
        co.rotation_mode = "XYZ"
        co.rotation_euler = explicit_rot_euler
    elif tgt is not None:
        _aim(co, loc, tgt, world_up=world_up)
    scene.camera = co
    return co


def _render_to(scene: bpy.types.Scene, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    scene.render.filepath = str(path)
    bpy.ops.render.render(write_still=True)


def render_rm1_suite() -> None:
    """Build compact faceted `PRS-RM1` cartridge, save `.blend`, render 4-state + macros + extraction GIF."""
    _clear_scene()
    scene = bpy.context.scene
    _setup_studio_world(scene)
    mats = create_phase1_materials()

    coll_part = ensure_collection("PRS_RM1_Part")
    coll_ref = ensure_collection("Ref_Context")
    coll_rig = ensure_collection("Studio_Rig")

    rig = build_radial_cartridge(PRS_RM1, mats, coll_part, name_prefix="PRS_RM1")
    build_ref_tank_wall(mats, coll_ref, diameter_m=2.50, height_m=1.40)

    _add_area_light(coll_rig, "Key", (1.4, 2.0, 1.3), (0.0, 0.05, 0.0), 165.0, 1.5, 1.3, (1.0, 0.98, 0.95))
    _add_area_light(coll_rig, "Fill", (-1.6, 1.5, -0.4), (0.0, 0.05, 0.0), 80.0, 1.8, 1.5, (0.86, 0.93, 1.0))
    _add_area_light(coll_rig, "BayFill", (0.0, 1.2, 0.0), (0.0, 0.02, 0.0), 42.0, 0.8, 0.8, (0.95, 0.98, 1.0))
    _add_area_light(coll_rig, "Rim", (0.2, 0.5, 2.0), (0.0, 0.05, 0.0), 100.0, 1.1, 0.8, (0.95, 0.97, 1.0))

    # Tight product 3/4 view for 0.24 x 0.44 x 0.065 m faceted cartridge
    cam_close = _add_camera(scene, coll_rig, "Cam_RM1_Close", (0.56, 0.68, 0.30), (0.0, 0.04, 0.0), lens=48.0)
    # Wider dynamic extraction view framing BOTH compact cartridge & uncropped full inflated canopy!
    cam_extract = _add_camera(scene, coll_rig, "Cam_RM1_Extract", (1.62, 1.02, 0.58), (0.0, 0.48, 0.26), lens=34.0)
    # Clean upright axial-end ortho: curved 2.5m tank horizontal at bottom (+Y up), 0.065m cartridge + 47.4mm open door air gap!
    cam_profile = _add_camera(
        scene, coll_rig, "Cam_RM1_Profile", (0.14, 0.14, -1.10), (0.0, 0.07, 0.0),
        ortho=True, ortho_scale=0.46, world_up=(0.0, 1.0, 0.0),
    )
    # Unobstructed compact mortar dish (piston plate + forged shackle) + glowing Blue nose-cap micro-LED
    cam_dish = _add_camera(scene, coll_rig, "Cam_RM1_DishLED", (0.34, 0.52, 0.24), (0.0, 0.04, 0.04), lens=48.0)

    # Save clean Phase 1 Rev 2 working .blend
    set_radial_cartridge_state(rig, open_deg=105.0, show_bag=True, extract_t=0.0, led_state="orange")
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    bpy.ops.wm.save_as_mainfile(filepath=str(BLEND_RM1))

    # 1. 4-State Grid Frames (900x680 @ 44 samples)
    _configure_cycles(scene, samples=44, width=900, height=680, exposure=-0.45)
    states = [
        ("rm1_s1_stowed", cam_close, 0.0, True, 0.0, "standby"),
        ("rm1_s2_open_packed", cam_close, 105.0, True, 0.0, "orange"),
        ("rm1_s3_deployed", cam_extract, 105.0, False, 1.0, "green"),
        ("rm1_s4_cut_empty", cam_close, 105.0, False, 0.0, "off"),
    ]
    for fname, cam, deg, bag, ext, led in states:
        scene.camera = cam
        set_radial_cartridge_state(rig, open_deg=deg, show_bag=bag, extract_t=ext, led_state=led)
        _render_to(scene, FRAMES_DIR / f"{fname}.png")

    # 2. Macro Frames (900x680 @ 52 samples)
    _configure_cycles(scene, samples=52, width=900, height=680, exposure=-0.42)
    scene.camera = cam_profile
    set_radial_cartridge_state(rig, open_deg=105.0, show_bag=True, extract_t=0.0, led_state="blue")
    _render_to(scene, FRAMES_DIR / "macro_01_rm1_hinge_clear.png")

    scene.camera = cam_dish
    set_radial_cartridge_state(rig, open_deg=105.0, show_bag=False, extract_t=0.0, led_state="blue")
    _render_to(scene, FRAMES_DIR / "macro_02_rm1_bay_led.png")

    # 3. Full Extraction -> Reefed -> Inflated GIF Frames for RM1 (520x440 @ 22 samples)
    _configure_cycles(scene, samples=22, width=520, height=440, exposure=-0.45)
    scene.camera = cam_extract
    for idx, (deg, bag, ext, led, _) in enumerate(GIF_SEQUENCE):
        set_radial_cartridge_state(rig, open_deg=float(deg), show_bag=bag, extract_t=ext, led_state=led)
        _render_to(scene, FRAMES_DIR / f"gif_rm1_{idx:02d}.png")


def render_mi12_suite() -> None:
    """Build `PRS-MI12` wafer with honest single-side exit riser, save `.blend`, render sheets & GIF."""
    _clear_scene()
    scene = bpy.context.scene
    _setup_studio_world(scene)
    mats = create_phase1_materials()

    coll_part = ensure_collection("PRS_MI12_Part")
    coll_ref = ensure_collection("Ref_Context")
    coll_rig = ensure_collection("Studio_Rig")

    rig = build_inline_wafer(PRS_MI12, mats, coll_part, name_prefix="PRS_MI12")
    ref_cm, ref_dp = build_ref_athena_nose_stack(mats, coll_ref, wafer_height_m=PRS_MI12.height_m)

    _add_area_light(coll_rig, "Key", (2.4, 2.8, 2.6), (0.0, 0.2, 0.4), 340.0, 2.4, 2.2, (1.0, 0.98, 0.95))
    _add_area_light(coll_rig, "Fill", (-2.6, 2.2, 0.5), (0.0, 0.2, 0.3), 155.0, 2.6, 2.2, (0.86, 0.93, 1.0))
    _add_area_light(coll_rig, "Rim", (0.0, -2.6, 2.2), (0.0, 0.0, 0.3), 190.0, 2.0, 1.2, (0.95, 0.97, 1.0))

    # Crisp close 3/4 view showing tight ±32 deg mortar bay, stainless fairlead & LED boss
    cam_stack = _add_camera(scene, coll_rig, "Cam_MI12_Stack", (1.42, 2.30, 0.78), (0.0, 0.14, 0.12), lens=44.0)
    # Full vertical extraction view framing CM -> 0.20m wafer -> dockingPort2 -> 5 deg riser -> inflated canopy!
    cam_extract = _add_camera(scene, coll_rig, "Cam_MI12_Extract", (2.55, 2.35, 1.22), (0.0, 0.28, 0.78), lens=38.0)
    # True straight-down top ortho showing 0.66 m FreeIva bore + tight ±32 deg doors clearing rim
    cam_top = _add_camera(
        scene, coll_rig, "Cam_MI12_TopFreeIva", (0.0, 0.12, 2.60), None,
        ortho=True, ortho_scale=2.20, explicit_rot_euler=(0.0, 0.0, 0.0),
    )
    # True UPRIGHT side elevation from +X looking toward origin: +Y open bay & stainless fairlead are on the RIGHT,
    # directly proving the single-side exit riser clears dockingPort2 (+14.8 mm base / +160 mm top rim) at 5 deg cant!
    cam_side = _add_camera(
        scene, coll_rig, "Cam_MI12_SideElev", (3.80, 0.20, 0.56), (0.0, 0.20, 0.56),
        ortho=True, ortho_scale=2.30,
    )

    set_inline_wafer_state(rig, open_deg=105.0, show_bag=True, extract_t=0.0, led_state="orange")
    bpy.ops.wm.save_as_mainfile(filepath=str(BLEND_MI12))

    # 1. 4-State Grid Frames (900x680 @ 44 samples)
    _configure_cycles(scene, samples=44, width=900, height=680, exposure=-0.45)
    states = [
        ("mi12_s1_stowed", cam_stack, 0.0, True, 0.0, "standby"),
        ("mi12_s2_open_packed", cam_stack, 105.0, True, 0.0, "orange"),
        ("mi12_s3_deployed", cam_extract, 105.0, False, 1.0, "green"),
        ("mi12_s4_cut_empty", cam_stack, 105.0, False, 0.0, "off"),
    ]
    for fname, cam, deg, bag, ext, led in states:
        scene.camera = cam
        set_inline_wafer_state(rig, open_deg=deg, show_bag=bag, extract_t=ext, led_state=led)
        _render_to(scene, FRAMES_DIR / f"{fname}.png")

    # 2. Macro 3: Top-Down Ortho FreeIva Bore + Compact ±32 deg Doors
    _configure_cycles(scene, samples=52, width=900, height=680, exposure=-0.45)
    ref_cm.hide_render = True
    ref_dp.hide_render = True
    scene.camera = cam_top
    set_inline_wafer_state(rig, open_deg=105.0, show_bag=True, extract_t=0.0, led_state="blue")
    _render_to(scene, FRAMES_DIR / "macro_03_mi12_top_freeiva.png")

    # 3. Macro 4: True Upright Side Elevation proving single-side fairlead exit & 5 deg clearance past dockingPort2!
    ref_cm.hide_render = False
    ref_dp.hide_render = False
    scene.camera = cam_side
    set_inline_wafer_state(rig, open_deg=105.0, show_bag=False, extract_t=0.72, led_state="green")
    _render_to(scene, FRAMES_DIR / "macro_04_mi12_side_stackup.png")

    # 4. Full Extraction -> Reefed -> Inflated GIF Frames for MI12 (520x440 @ 22 samples)
    _configure_cycles(scene, samples=22, width=520, height=440, exposure=-0.45)
    scene.camera = cam_extract
    for idx, (deg, bag, ext, led, _) in enumerate(GIF_SEQUENCE):
        set_inline_wafer_state(rig, open_deg=float(deg), show_bag=bag, extract_t=ext, led_state=led)
        _render_to(scene, FRAMES_DIR / f"gif_mi12_{idx:02d}.png")


def main() -> None:
    t0 = time.time()
    FRAMES_DIR.mkdir(parents=True, exist_ok=True)
    render_rm1_suite()
    render_mi12_suite()

    rm1_audit = audit_radial_cartridge(PRS_RM1)
    mi12_audit = audit_inline_wafer(PRS_MI12)
    meta = {
        "gif_sequence": [
            {"deg": d, "bag": b, "ext": e, "led": led, "label": lbl}
            for d, b, e, led, lbl in GIF_SEQUENCE
        ],
        "rm1_flat_clear_mm": round(rm1_audit.min_flat_hull_clear_m * 1000.0, 1),
        "rm1_fill_pct": round(rm1_audit.pack_fill_fraction * 100.0, 1),
        "mi12_port_z_clear_mm": round(mi12_audit.door_axial_clear_to_top_m * 1000.0, 1),
        "mi12_riser_base_mm": round(mi12_audit.riser_min_base_clear_m * 1000.0, 1),
        "mi12_riser_top_mm": round(mi12_audit.riser_min_upper_rim_clear_m * 1000.0, 1),
        "mi12_fill_pct": round(mi12_audit.pack_fill_fraction * 100.0, 1),
        "elapsed_s": round(time.time() - t0, 1),
    }
    (OUT_DIR / "phase1_meta.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
    print(f"Phase 1 Rev 2 Blender render complete in {meta['elapsed_s']:.1f}s -> {OUT_DIR}")


if __name__ == "__main__":
    main()
