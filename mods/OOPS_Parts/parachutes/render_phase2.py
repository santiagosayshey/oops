"""Headless Blender 4.2.9 LTS Phase 2 PBR Look-Dev & Geometry Polish Driver for OOPS `PRS`.

Builds & audits hero `.blend`s:
  - `out/prs_rm1_phase2.blend` (`PRS-RM1 'Levante'` — 0 backplate, 0 side ears, flush LED, PBR, skinned rig)
  - `out/prs_mi12_phase2.blend` (`PRS-MI12 'Alize'` — 0.20 m wafer, flush LED, honest side exit, PBR, skinned rig)
  - `out/phase2_audit.json` (UV, degenerate face, hierarchy, and 11-bone procedural canopy rig audit)

Renders Cycles CPU (`OPENIMAGEDENOISE` + `AgX`) look-dev frames for:
  1. `p2_01_hero_cleanups_and_finishes.png` (RM1 3-cleanup close-ups + all 3 housing finishes)
  2. `p2_02_mi12_finishes_and_leds.png` (MI12 below dockingPort2 in all 3 finishes + 4 flush LED macros)
  3. `p2_03_canopies_and_patterns.png` (All 3 canopy shapes + all 4 custom B9PartSwitch canopy patterns)

Run via Blender 4.2.9 LTS as a single clean command:
    /home/schau/.local/bin/blender --background --python mods/OOPS_Parts/parachutes/render_phase2.py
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

import bpy  # type: ignore[import-not-found]  # noqa: E402
from mathutils import Matrix, Vector  # type: ignore[import-not-found]  # noqa: E402

from mods.OOPS_Parts.parachutes.builder import (  # noqa: E402
    CanopyShape,
    build_inline_wafer,
    build_radial_cartridge,
    build_ref_athena_nose_stack,
    build_ref_tank_wall,
    build_skinned_canopy_assembly,
    ensure_collection,
    set_doors_and_visibility,
    set_housing_finish,
)
from mods.OOPS_Parts.parachutes.kinematics import (  # noqa: E402
    PRS_MI12,
    PRS_RM1,
)
from mods.OOPS_Parts.parachutes.materials_pbr import (  # noqa: E402
    CANOPY_PATTERNS,
    HOUSING_FINISHES,
    create_phase2_pbr_bundle,
    set_pbr_led_state,
)

OUT_DIR = _ROOT / "mods" / "OOPS_Parts" / "parachutes" / "out"
FRAMES_DIR = OUT_DIR / "p2_frames"
BLEND_RM1 = OUT_DIR / "prs_rm1_phase2.blend"
BLEND_MI12 = OUT_DIR / "prs_mi12_phase2.blend"

EXPECTED_CANOPY_BONES = (
    "B_RiserBase", "B_RiserMid", "B_Swivel",
    "B_CanopySkirt", "B_CanopyRing_2", "B_CanopyRing_1", "B_CanopyApex",
    "B_Lobe_N", "B_Lobe_E", "B_Lobe_S", "B_Lobe_W",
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
    exposure: float = -0.42,
) -> None:
    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.cycles.samples = samples
    scene.cycles.use_adaptive_sampling = True
    scene.cycles.adaptive_threshold = 0.025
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
        pass
    scene.view_settings.exposure = exposure


def _setup_studio_world(scene: bpy.types.Scene, bg_val: float = 0.14) -> None:
    world = bpy.data.worlds.new("PRS_PBR_World")
    scene.world = world
    world.use_nodes = True
    nt = world.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputWorld")
    bg = nt.nodes.new("ShaderNodeBackground")
    bg.inputs["Color"].default_value = (bg_val * 0.93, bg_val * 0.97, bg_val * 1.05, 1.0)
    bg.inputs["Strength"].default_value = 0.95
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
    cd.clip_start = 0.01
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


def _audit_part_collection(coll: bpy.types.Collection, part_label: str) -> dict:
    """Verify UV presence, zero NaN UVs, zero degenerate faces, hierarchy & 11-bone canopy rig."""
    mesh_count = 0
    missing_uvs: list[str] = []
    nan_uvs = 0
    zero_area_faces = 0
    total_polys = 0
    armature_bones: list[str] = []
    canopy_weighted_verts = 0

    for obj in coll.objects:
        if obj.type == "ARMATURE":
            armature_bones = [b.name for b in obj.data.bones]
        elif obj.type == "MESH" and not obj.name.startswith("COLLIDER_"):
            mesh_count += 1
            me = obj.data
            total_polys += len(me.polygons)
            if not me.uv_layers:
                missing_uvs.append(obj.name)
            else:
                uv_data = me.uv_layers.active.data
                for d in uv_data:
                    if not (math.isfinite(d.uv.x) and math.isfinite(d.uv.y)):
                        nan_uvs += 1
            for poly in me.polygons:
                if poly.area <= 1e-10:
                    zero_area_faces += 1
            if obj.name.endswith("_Mesh"):
                for v in me.vertices:
                    if len(v.groups) > 0:
                        canopy_weighted_verts += 1

    missing_bones = [b for b in EXPECTED_CANOPY_BONES if b not in armature_bones]
    ok = (
        len(missing_uvs) == 0
        and nan_uvs == 0
        and zero_area_faces == 0
        and len(missing_bones) == 0
        and canopy_weighted_verts > 0
    )
    return {
        "part": part_label,
        "meshes_audited": mesh_count,
        "total_polys": total_polys,
        "missing_uv_meshes": missing_uvs,
        "nan_uvs": nan_uvs,
        "zero_area_faces": zero_area_faces,
        "canopy_bones": len(armature_bones),
        "missing_bones": missing_bones,
        "weighted_canopy_verts": canopy_weighted_verts,
        "pass": ok,
    }


def render_rm1_pbr_suite() -> dict:
    """Build `PRS-RM1` PBR scene, audit UVs/rig, save `.blend`, render cleanups, 3 finishes & 4 LEDs."""
    _clear_scene()
    scene = bpy.context.scene
    _setup_studio_world(scene)
    bundle = create_phase2_pbr_bundle("ReStockWhite", "ClassicOrangeWhite")
    mats = bundle.material_set

    coll_part = ensure_collection("PRS_RM1_Part")
    coll_ref = ensure_collection("Ref_Context")
    coll_rig = ensure_collection("Studio_Rig")

    rig = build_radial_cartridge(PRS_RM1, mats, coll_part, name_prefix="PRS_RM1", canopy_shape="main_dgb")
    build_ref_tank_wall(mats, coll_ref, diameter_m=2.50, height_m=1.40)

    _add_area_light(coll_rig, "Key", (1.3, 2.0, 1.3), (0.0, 0.04, 0.0), 120.0, 1.5, 1.3, (1.0, 0.98, 0.94))
    _add_area_light(coll_rig, "Fill", (-1.5, 1.5, -0.5), (0.0, 0.04, 0.0), 55.0, 1.8, 1.5, (0.85, 0.93, 1.0))
    _add_area_light(coll_rig, "Rim", (0.2, 0.4, 2.0), (0.0, 0.04, 0.0), 75.0, 1.1, 0.8, (0.95, 0.97, 1.0))
    _add_area_light(coll_rig, "LowSpec", (0.9, 0.5, -1.0), (0.0, 0.04, 0.0), 38.0, 0.8, 0.8, (0.96, 0.97, 1.0))

    cam_close = _add_camera(scene, coll_rig, "Cam_RM1_Clean34", (0.54, 0.64, 0.27), (0.0, 0.035, 0.005), lens=45.0)
    cam_open = _add_camera(scene, coll_rig, "Cam_RM1_OpenMacro", (0.54, 0.66, 0.27), (0.0, 0.04, 0.0), lens=45.0)
    cam_fin = _add_camera(scene, coll_rig, "Cam_RM1_Finish", (0.54, 0.64, 0.24), (0.0, 0.035, 0.0), lens=44.0)
    # Ultra-close macro of the 100% flush coplanar sapphire StatusLED window on the titanium bevel!
    cam_led = _add_camera(scene, coll_rig, "Cam_RM1_FlushLED", (0.055, 0.145, 0.195), (0.0, 0.036, 0.152), lens=72.0)

    audit = _audit_part_collection(coll_part, "PRS-RM1 'Levante'")

    # Save clean Phase 2 hero `.blend` (ReStock White default, open packed preview)
    set_doors_and_visibility(rig, open_deg=105.0, show_bag=True, show_canopy=False)
    set_pbr_led_state(mats.led_rm1, "orange")
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    bpy.ops.wm.save_as_mainfile(filepath=str(BLEND_RM1))

    # 1. Hero 3-Cleanup Verification Close-Ups (900x640 @ 56 samples)
    _configure_cycles(scene, samples=56, width=900, height=640, exposure=-0.42)
    scene.camera = cam_close
    set_doors_and_visibility(rig, open_deg=0.0, show_bag=True, show_canopy=False)
    set_pbr_led_state(mats.led_rm1, "blue")
    _render_to(scene, FRAMES_DIR / "rm1_cleanup_closed.png")

    scene.camera = cam_open
    set_doors_and_visibility(rig, open_deg=105.0, show_bag=True, show_canopy=False)
    set_pbr_led_state(mats.led_rm1, "green")
    _render_to(scene, FRAMES_DIR / "rm1_cleanup_open.png")

    # 2. All 3 Housing Finishes Side-by-Side on PRS-RM1 (600x480 @ 52 samples)
    _configure_cycles(scene, samples=52, width=600, height=480, exposure=-0.42)
    scene.camera = cam_fin
    housing_objs = (rig.housing_body, rig.hatch_cover_l, rig.hatch_cover_r)
    for fin in HOUSING_FINISHES:
        shell_m, trim_m = bundle.housing_finishes[fin]
        set_housing_finish(housing_objs, shell_m, trim_m)
        set_doors_and_visibility(rig, open_deg=105.0, show_bag=False, show_canopy=False)
        set_pbr_led_state(mats.led_rm1, "orange")
        _render_to(scene, FRAMES_DIR / f"rm1_finish_{fin}.png")

    # Restore ReStockWhite for 4-State Flush LED Macro Quartet (450x340 @ 48 samples)
    shell_w, trim_w = bundle.housing_finishes["ReStockWhite"]
    set_housing_finish(housing_objs, shell_w, trim_w)
    set_doors_and_visibility(rig, open_deg=0.0, show_bag=True, show_canopy=False)
    _configure_cycles(scene, samples=48, width=450, height=340, exposure=-0.45)
    scene.camera = cam_led
    for led_state in ("red", "orange", "blue", "green"):
        set_pbr_led_state(mats.led_rm1, led_state)
        _render_to(scene, FRAMES_DIR / f"led_macro_{led_state}.png")

    return audit


def render_mi12_pbr_suite() -> dict:
    """Build `PRS-MI12` PBR scene below live dockingPort2, audit UVs/rig, save `.blend`, render 3 finishes."""
    _clear_scene()
    scene = bpy.context.scene
    _setup_studio_world(scene)
    bundle = create_phase2_pbr_bundle("ReStockWhite", "ApolloRingsail")
    mats = bundle.material_set

    coll_part = ensure_collection("PRS_MI12_Part")
    coll_ref = ensure_collection("Ref_Context")
    coll_rig = ensure_collection("Studio_Rig")

    rig = build_inline_wafer(PRS_MI12, mats, coll_part, name_prefix="PRS_MI12", canopy_shape="main_dgb", canopy_radius_m=0.52)
    build_ref_athena_nose_stack(mats, coll_ref, wafer_height_m=PRS_MI12.height_m)

    _add_area_light(coll_rig, "Key", (2.4, 2.8, 2.6), (0.0, 0.2, 0.3), 360.0, 2.4, 2.2, (1.0, 0.98, 0.94))
    _add_area_light(coll_rig, "Fill", (-2.6, 2.2, 0.5), (0.0, 0.2, 0.2), 160.0, 2.6, 2.2, (0.85, 0.93, 1.0))
    _add_area_light(coll_rig, "Rim", (0.0, -2.6, 2.2), (0.0, 0.0, 0.2), 200.0, 2.0, 1.2, (0.95, 0.97, 1.0))

    cam_close = _add_camera(scene, coll_rig, "Cam_MI12_Close", (1.35, 2.20, 0.72), (0.0, 0.14, 0.12), lens=46.0)
    cam_dep = _add_camera(scene, coll_rig, "Cam_MI12_Deploy", (2.55, 2.30, 1.18), (0.0, 0.26, 0.78), lens=38.0)

    audit = _audit_part_collection(coll_part, "PRS-MI12 'Alize'")

    set_doors_and_visibility(rig, open_deg=105.0, show_bag=True, show_canopy=False)
    set_pbr_led_state(mats.led_mi12, "orange")
    bpy.ops.wm.save_as_mainfile(filepath=str(BLEND_MI12))

    # Render 3 hero stack views showcasing all 3 housing finishes on PRS-MI12 below dockingPort2
    _configure_cycles(scene, samples=52, width=620, height=520, exposure=-0.42)
    housing_objs = (rig.housing_body, rig.hatch_cover_l, rig.hatch_cover_r)

    # 1. ReStockWhite Closed (0 deg, Standby/Blue LED, ultra-slim tucked under dockingPort2)
    sh, tr = bundle.housing_finishes["ReStockWhite"]
    set_housing_finish(housing_objs, sh, tr)
    scene.camera = cam_close
    set_doors_and_visibility(rig, open_deg=0.0, show_bag=True, show_canopy=False)
    set_pbr_led_state(mats.led_mi12, "blue")
    _render_to(scene, FRAMES_DIR / "mi12_pbr_ReStockWhite.png")

    # 2. DarkThermal Open (105 deg, tight crescent quilted bag, stainless fairlead, Orange LED)
    sh, tr = bundle.housing_finishes["DarkThermal"]
    set_housing_finish(housing_objs, sh, tr)
    scene.camera = cam_close
    set_doors_and_visibility(rig, open_deg=105.0, show_bag=True, show_canopy=False)
    set_pbr_led_state(mats.led_mi12, "orange")
    _render_to(scene, FRAMES_DIR / "mi12_pbr_DarkThermal.png")

    # 3. BareMetal Deployed (105 deg, honest single-side exit riser clearing dockingPort2 -> Apollo Ringsail dome!)
    sh, tr = bundle.housing_finishes["BareMetal"]
    set_housing_finish(housing_objs, sh, tr)
    scene.camera = cam_dep
    set_doors_and_visibility(rig, open_deg=105.0, show_bag=False, show_canopy=True)
    set_pbr_led_state(mats.led_mi12, "green")
    _render_to(scene, FRAMES_DIR / "mi12_pbr_BareMetal.png")

    return audit


def render_canopy_gallery() -> None:
    """Render all 3 single-canopy shapes (3/4 views) and all 4 custom B9PartSwitch patterns (top-down)."""
    _clear_scene()
    scene = bpy.context.scene
    _setup_studio_world(scene, bg_val=0.18)
    bundle = create_phase2_pbr_bundle("ReStockWhite", "ClassicOrangeWhite")
    mats = bundle.material_set

    coll_can = ensure_collection("Canopy_Showcase")
    coll_rig = ensure_collection("Studio_Rig")

    _add_area_light(coll_rig, "Key", (2.6, -2.2, 3.6), (0.0, 0.0, 1.1), 420.0, 2.8, 2.8, (1.0, 0.98, 0.95))
    _add_area_light(coll_rig, "Fill", (-2.6, 2.2, 2.0), (0.0, 0.0, 1.0), 210.0, 3.0, 2.6, (0.86, 0.93, 1.0))
    _add_area_light(coll_rig, "Under", (0.0, -1.2, -0.4), (0.0, 0.0, 1.1), 110.0, 2.0, 2.0, (0.95, 0.96, 1.0))

    cam_34 = _add_camera(scene, coll_rig, "Cam_Canopy34", (2.45, -2.35, 1.65), (0.0, 0.0, 1.12), lens=44.0)
    cam_top = _add_camera(
        scene, coll_rig, "Cam_CanopyTop", (0.0, 0.0, 3.40), None,
        ortho=True, ortho_scale=1.95, explicit_rot_euler=(0.0, 0.0, 0.0),
    )

    root = bpy.data.objects.new("CanopyStageRoot", None)
    coll_can.objects.link(root)

    # 1. All 3 Aerodynamic Canopy Shapes in 3/4 view (620x520 @ 48 samples)
    _configure_cycles(scene, samples=48, width=620, height=520, exposure=-0.40)
    scene.camera = cam_34
    shape_specs: tuple[tuple[CanopyShape, str, str], ...] = (
        ("drag_cruciform", "HiVisKevlarChecker", "shape_01_cruciform"),
        ("drogue_ribbon", "ClassicOrangeWhite", "shape_02_ribbon"),
        ("main_dgb", "DunaBinary", "shape_03_dgb"),
    )
    for shape, pat, fname in shape_specs:
        # Clear previous showcase canopy
        for obj in list(coll_can.objects):
            if obj is not root:
                bpy.data.objects.remove(obj, do_unlink=True)
        mats.canopy_fabric = bundle.canopy_patterns[pat]  # type: ignore[index]
        build_skinned_canopy_assembly(
            shape=shape,
            mats=mats,
            coll=coll_can,
            parent=root,
            stream_dir=Vector((0.0, 0.0, 1.0)),
            riser_len_m=0.25,
            skirt_len_m=0.82,
            canopy_radius_m=0.82,
            name_prefix=f"Stage_{shape}",
        )
        _render_to(scene, FRAMES_DIR / f"{fname}.png")

    # 2. All 4 Custom B9PartSwitch Canopy Patterns Top-Down on Vented Disk-Gap-Band Main (460x460 @ 48 samples)
    # Reuse the clean DGB canopy already built on stage!
    _configure_cycles(scene, samples=48, width=460, height=460, exposure=-0.38)
    scene.camera = cam_top
    dgb_mesh = next(o for o in coll_can.objects if o.type == "MESH" and o.name.endswith("_Mesh"))
    for pat in CANOPY_PATTERNS:
        dgb_mesh.data.materials[0] = bundle.canopy_patterns[pat]
        _render_to(scene, FRAMES_DIR / f"pattern_{pat}.png")


def main() -> None:
    t0 = time.time()
    FRAMES_DIR.mkdir(parents=True, exist_ok=True)
    rm1_audit = render_rm1_pbr_suite()
    mi12_audit = render_mi12_pbr_suite()
    render_canopy_gallery()

    report = {
        "rm1_audit": rm1_audit,
        "mi12_audit": mi12_audit,
        "all_pass": bool(rm1_audit["pass"] and mi12_audit["pass"]),
        "elapsed_s": round(time.time() - t0, 1),
    }
    (OUT_DIR / "phase2_audit.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(f"Phase 2 PBR render & audit complete in {report['elapsed_s']:.1f}s (all_pass={report['all_pass']})")


if __name__ == "__main__":
    main()
