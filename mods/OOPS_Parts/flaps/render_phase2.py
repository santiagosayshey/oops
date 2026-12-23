"""Headless Blender 4.2.9 LTS Phase 2 Cycles PBR look-dev & RHF-50 parity driver for AF-50 'Peregrine'.

Renders:
  1. ``af50_phase2.blend`` (hero StarshipTPS AF-50A + automated UV/bake-readiness audit)
  2. 5-Finish Matrix (5 x 2: Windward 85 deg + Dorsal 45 deg across all 5 RHF-matched finishes)
  3. 2x2 High-Res Shroud & Rotary Hinge PBR Macros (full windward/dorsal with generous margins +
     tight engineering close-ups of chevron-braided labyrinth seal & recessed Ti-6Al-4V knuckles)
  4. 5.0 m SSTO Stack Parity directly below REAL imported ``oops-rhf-500.mu`` (with its baked
     colocated ``rhf50_*.png`` textures) — 3-finish panoramic trio + 2 direct tile/finish seam macros.

Run via Blender 4.2.9 LTS (single clean command):
    /home/schau/.local/bin/blender --background --python-exit-code 1 \\
        --python mods/OOPS_Parts/flaps/render_phase2.py -- --threads 8

Follow with:
    .venv/bin/python mods/OOPS_Parts/flaps/assemble_phase2.py
"""

from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
import sys
import time
from typing import Any

_ROOT = Path(__file__).resolve().parents[3]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

import addon_utils  # type: ignore[import-not-found]  # noqa: E402
import bmesh  # type: ignore[import-not-found]  # noqa: E402
import bpy  # type: ignore[import-not-found]  # noqa: E402
from mathutils import Euler, Vector  # type: ignore[import-not-found]  # noqa: E402

from mods.OOPS_Parts.flaps.builder import (  # noqa: E402
    _ensure_collection,
    build_flap_assembly,
    build_ssto_reference_hull,
    set_flap_deploy,
    verify_uv_bake_readiness,
)
from mods.OOPS_Parts.flaps.kinematics import (  # noqa: E402
    AF50_AFT,
    AF50_FWD,
    audit_flap_kinematics,
)
from mods.OOPS_Parts.flaps.materials_pbr import (  # noqa: E402
    FINISH_ORDER,
    FinishName,
    apply_finish_variant,
    create_phase2_materials,
)

KSP_RHF_DIR = Path(
    "/mnt/c/Program Files (x86)/Steam/steamapps/common/Kerbal Space Program/GameData/OOPS_Parts/Parts/rhf"
)
RHF50_MU = KSP_RHF_DIR / "oops-rhf-500.mu"

OUT_DIR = _ROOT / "mods" / "OOPS_Parts" / "flaps" / "out"
FRAMES_DIR = OUT_DIR / "frames_p2"
BLEND_PATH = OUT_DIR / "af50_phase2.blend"

_MU_ENABLED = False


def _ensure_mu_addon() -> None:
    global _MU_ENABLED
    if not _MU_ENABLED:
        addon_utils.enable("io_object_mu", default_set=False, persistent=False)
        _MU_ENABLED = True


def _clear_scene_keep_addons() -> None:
    """Clear all objects/collections/datablocks without resetting registered io_object_mu RNA properties."""
    scene = bpy.context.scene
    for obj in list(bpy.data.objects):
        bpy.data.objects.remove(obj, do_unlink=True)
    for coll in list(scene.collection.children):
        scene.collection.children.unlink(coll)
    for coll in list(bpy.data.collections):
        if coll.users == 0:
            bpy.data.collections.remove(coll)
    for store in (
        bpy.data.meshes,
        bpy.data.materials,
        bpy.data.lights,
        bpy.data.cameras,
        bpy.data.worlds,
        bpy.data.actions,
        bpy.data.images,
    ):
        for item in list(store):
            if item.users == 0:
                store.remove(item)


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
    threads: int,
    exposure: float = -0.52,
) -> None:
    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.cycles.samples = samples
    scene.cycles.use_adaptive_sampling = True
    scene.cycles.adaptive_threshold = 0.025
    scene.cycles.use_denoising = True
    try:
        scene.cycles.denoiser = "OPENIMAGEDENOISE"
        scene.cycles.denoising_input_passes = "RGB_ALBEDO_NORMAL"
    except Exception:
        pass
    scene.render.threads_mode = "FIXED"
    scene.render.threads = max(1, int(threads))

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


def _setup_studio_world(scene: bpy.types.Scene, *, strength: float = 0.88) -> None:
    world = bpy.data.worlds.new("AF_P2_StudioWorld")
    scene.world = world
    world.use_nodes = True
    nt = world.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputWorld")
    bg = nt.nodes.new("ShaderNodeBackground")
    bg.inputs["Color"].default_value = (0.052, 0.060, 0.074, 1.0)
    bg.inputs["Strength"].default_value = strength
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
    lens: float = 40.0,
) -> bpy.types.Object:
    cdata = bpy.data.cameras.new(name=name)
    cdata.type = "PERSP"
    cdata.lens = lens
    cdata.sensor_fit = "HORIZONTAL"
    cdata.sensor_width = 36.0
    cdata.clip_start = 0.04
    cdata.clip_end = 450.0
    cobj = bpy.data.objects.new(name=name, object_data=cdata)
    coll.objects.link(cobj)
    _aim_object(cobj, loc, tgt)
    scene.camera = cobj
    return cobj


def _add_studio_floor(coll: bpy.types.Collection, z_level: float, radius: float = 140.0) -> bpy.types.Object:
    bm = bmesh.new()
    bmesh.ops.create_cone(
        bm, cap_ends=True, cap_tris=False, segments=72, radius1=radius, radius2=radius, depth=0.10
    )
    mesh = bpy.data.meshes.new("StudioFloor")
    bm.to_mesh(mesh)
    bm.free()
    mat = bpy.data.materials.new("StudioFloorMat")
    mat.use_nodes = True
    bsdf = mat.node_tree.nodes.get("Principled BSDF")
    if bsdf is not None:
        bsdf.inputs["Base Color"].default_value = (0.025, 0.029, 0.036, 1.0)
        bsdf.inputs["Roughness"].default_value = 0.74
        bsdf.inputs["Metallic"].default_value = 0.08
    mesh.materials.append(mat)
    obj = bpy.data.objects.new("StudioFloor", mesh)
    coll.objects.link(obj)
    obj.location = Vector((0.0, 0.0, z_level - 0.052))
    return obj


def _setup_flap_studio_lights(
    coll: bpy.types.Collection,
    center: tuple[float, float, float],
    scale: float = 1.0,
) -> dict[str, bpy.types.Object]:
    """Calibrated aerospace Cycles PBR lighting sculpting both dark hex TPS and brushed 304L."""
    cx, cy, cz = center
    s = scale
    return {
        "dorsal_key": _add_area_light(
            coll,
            "DorsalKey",
            (cx + 10.5 * s, cy + 12.0 * s, cz + 10.0 * s),
            center,
            energy=4200.0 * s * s,
            size_x=12.0 * s,
            size_y=12.0 * s,
            color=(1.0, 0.98, 0.95),
        ),
        "dorsal_fill": _add_area_light(
            coll,
            "DorsalFill",
            (cx - 10.0 * s, cy + 12.0 * s, cz - 3.0 * s),
            center,
            energy=2200.0 * s * s,
            size_x=11.0 * s,
            size_y=10.0 * s,
            color=(0.86, 0.92, 1.0),
        ),
        "windward_key": _add_area_light(
            coll,
            "WindwardKey",
            (cx + 12.0 * s, cy - 12.5 * s, cz + 6.5 * s),
            center,
            energy=5800.0 * s * s,
            size_x=13.0 * s,
            size_y=11.0 * s,
            color=(1.0, 0.98, 0.95),
        ),
        "windward_fill": _add_area_light(
            coll,
            "WindwardFill",
            (cx - 8.0 * s, cy - 14.0 * s, cz - 5.0 * s),
            center,
            energy=3100.0 * s * s,
            size_x=12.0 * s,
            size_y=10.0 * s,
            color=(0.86, 0.93, 1.0),
        ),
        "top_rim": _add_area_light(
            coll,
            "TopRim",
            (cx + 3.0 * s, cy + 1.0 * s, cz + 14.0 * s),
            center,
            energy=2800.0 * s * s,
            size_x=10.0 * s,
            size_y=10.0 * s,
            color=(0.90, 0.95, 1.0),
        ),
        "back_rim": _add_area_light(
            coll,
            "BackSilhouetteRim",
            (cx - 12.0 * s, cy - 8.0 * s, cz + 8.0 * s),
            center,
            energy=3600.0 * s * s,
            size_x=10.0 * s,
            size_y=14.0 * s,
            color=(0.82, 0.90, 1.0),
        ),
    }


def _render_to(scene: bpy.types.Scene, path: Path, *, resume: bool = False) -> None:
    if resume and path.is_file() and path.stat().st_size > 10_000:
        print(f"[AF-50 Phase 2] Reusing existing frame (--resume): {path.name}")
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    scene.render.filepath = str(path)
    bpy.ops.render.render(write_still=True)


# ---------------------------------------------------------------------------
# Real Shipped RHF-50 'Deinosuchus' .mu + Baked Texture Importer
# ---------------------------------------------------------------------------


def _base_name(name: str) -> str:
    if "." in name and name.rsplit(".", 1)[-1].isdigit():
        name = name.rsplit(".", 1)[0]
    return name.rstrip("∧")


def _make_baked_ksp_material(
    name: str,
    diff_path: Path,
    nrm_path: Path,
    *,
    metallic: float,
    nrm_strength: float = 1.0,
) -> bpy.types.Material:
    """WYSIWYG Cycles material strictly driven by RHF-50's colocated baked PNG maps."""
    if not diff_path.is_file():
        raise FileNotFoundError(f"Missing RHF-50 baked DIFF texture: {diff_path}")
    if not nrm_path.is_file():
        raise FileNotFoundError(f"Missing RHF-50 baked NRM texture: {nrm_path}")

    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    nt = mat.node_tree
    nodes = nt.nodes
    links = nt.links
    nodes.clear()

    out = nodes.new("ShaderNodeOutputMaterial")
    bsdf = nodes.new("ShaderNodeBsdfPrincipled")
    links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])

    t_diff = nodes.new("ShaderNodeTexImage")
    img_d = bpy.data.images.load(str(diff_path), check_existing=False)
    img_d.colorspace_settings.name = "sRGB"
    img_d.alpha_mode = "CHANNEL_PACKED"
    t_diff.image = img_d
    links.new(t_diff.outputs["Color"], bsdf.inputs["Base Color"])

    inv = nodes.new("ShaderNodeMath")
    inv.operation = "SUBTRACT"
    inv.use_clamp = True
    inv.inputs[0].default_value = 1.0
    links.new(t_diff.outputs["Alpha"], inv.inputs[1])
    links.new(inv.outputs["Value"], bsdf.inputs["Roughness"])

    bsdf.inputs["Metallic"].default_value = metallic
    if "Specular IOR Level" in bsdf.inputs:
        bsdf.inputs["Specular IOR Level"].default_value = 0.50

    t_nrm = nodes.new("ShaderNodeTexImage")
    img_n = bpy.data.images.load(str(nrm_path), check_existing=False)
    img_n.colorspace_settings.name = "Non-Color"
    t_nrm.image = img_n

    nm = nodes.new("ShaderNodeNormalMap")
    nm.inputs["Strength"].default_value = nrm_strength
    links.new(t_nrm.outputs["Color"], nm.inputs["Color"])
    links.new(nm.outputs["Normal"], bsdf.inputs["Normal"])
    return mat


def _rhf50_tex_specs(finish: FinishName) -> tuple[str, str, str, float, float]:
    if finish == "StarshipTPS":
        return ("rhf50_starship_tps_DIFF", "rhf50_half_tps_NRM", "rhf50_hw_flight_DIFF", 0.45, 0.78)
    if finish == "ReStockWhite":
        return ("rhf50_restock_white_DIFF", "rhf50_half_tps_NRM", "rhf50_hw_flight_DIFF", 0.14, 0.78)
    if finish == "ReStockClean":
        return ("rhf50_restock_clean_DIFF", "rhf50_bare_metal_NRM", "rhf50_hw_flight_DIFF", 0.10, 0.78)
    if finish == "DarkThermal":
        return ("rhf50_dark_thermal_DIFF", "rhf50_full_tps_NRM", "rhf50_hw_dark_DIFF", 0.06, 0.68)
    if finish == "BareStainless":
        return ("rhf50_bare_stainless_DIFF", "rhf50_bare_metal_NRM", "rhf50_hw_flight_DIFF", 0.82, 0.80)
    raise ValueError(f"Unknown finish: {finish}")


def _import_real_rhf50(
    coll: bpy.types.Collection,
    *,
    finish: FinishName,
    location: tuple[float, float, float],
    yaw_deg: float = 90.0,
    height_key: str = "Medium",
    parent: bpy.types.Object | None = None,
) -> bpy.types.Object:
    """Import ACTUAL shipped ``oops-rhf-500.mu`` & wire its baked colocated PNGs (yaw=+90 aligns -X -> -Y belly)."""
    if not RHF50_MU.is_file():
        raise FileNotFoundError(f"Missing shipped RHF-50 .mu: {RHF50_MU}")
    _ensure_mu_addon()
    from io_object_mu.import_mu import import_mu  # type: ignore[import-not-found]

    root, _ = import_mu(coll, str(RHF50_MU), False, False)
    if parent is not None:
        root.parent = parent
    root.location = Vector(location)
    root.rotation_mode = "XYZ"
    root.rotation_euler = Euler((0.0, 0.0, math.radians(yaw_deg)), "XYZ")

    shell_objs: list[bpy.types.Object] = []
    hw_objs: list[bpy.types.Object] = []

    def _walk(o: bpy.types.Object, parent_hidden: bool) -> None:
        bn = _base_name(o.name)
        mu_col = getattr(getattr(o, "muproperties", None), "collider", "MU_COL_NONE")
        is_col = bn.startswith("COL_") or ("collider" in bn.lower()) or (mu_col not in ("MU_COL_NONE", "", None))
        hidden = parent_hidden or is_col
        if bn.startswith("PetalShell_P"):
            hidden = hidden or (not bn.endswith(f"_{height_key}"))
        elif bn in ("Deck_Flat_Root", "Deck_Rail_Root"):
            hidden = True
        elif bn.startswith("Deck_Truss_") and bn not in ("Deck_Truss_Root", "Deck_Truss_250"):
            hidden = True

        o.hide_render = hidden
        o.hide_viewport = hidden

        if o.type == "MESH" and not hidden:
            mat_names = [m.name for m in o.data.materials if m is not None]
            if any("ShellMat" in mn for mn in mat_names) or bn.startswith("PetalShell_"):
                shell_objs.append(o)
            else:
                hw_objs.append(o)
            if len(o.data.polygons) > 0:
                o.data.polygons.foreach_set("use_smooth", [True] * len(o.data.polygons))
                o.data.update()

        for ch in o.children:
            _walk(ch, hidden)

    _walk(root, False)

    sh_diff, sh_nrm, hw_diff, sh_met, hw_met = _rhf50_tex_specs(finish)
    m_sh = _make_baked_ksp_material(
        f"RHF50_Baked_{finish}_SH",
        KSP_RHF_DIR / f"{sh_diff}.png",
        KSP_RHF_DIR / f"{sh_nrm}.png",
        metallic=sh_met,
    )
    m_hw = _make_baked_ksp_material(
        f"RHF50_Baked_{finish}_HW",
        KSP_RHF_DIR / f"{hw_diff}.png",
        KSP_RHF_DIR / "rhf50_hw_NRM.png",
        metallic=hw_met,
    )
    for o in shell_objs:
        o.data.materials.clear()
        o.data.materials.append(m_sh)
        if len(o.data.polygons) > 0:
            o.data.polygons.foreach_set("material_index", [0] * len(o.data.polygons))
    for o in hw_objs:
        o.data.materials.clear()
        o.data.materials.append(m_hw)
        if len(o.data.polygons) > 0:
            o.data.polygons.foreach_set("material_index", [0] * len(o.data.polygons))

    # Park at frame 0 (closed OML) so cylindrical seam parity against AF-50F below is razor-clear
    bpy.context.scene.frame_set(0)
    return root


# ---------------------------------------------------------------------------
# Render Stage 1 & 2: 5-Finish Matrix + High-Res Shroud/Hinge PBR Macros
# ---------------------------------------------------------------------------


def render_finishes_and_macros(*, threads: int, resume: bool = False) -> dict[str, Any]:
    _clear_scene_keep_addons()
    scene = bpy.context.scene
    _setup_studio_world(scene, strength=0.88)

    mats = create_phase2_materials("StarshipTPS", hull_radius_m=2.50, hull_tps_wrap_deg=11.25)
    hull_coll = _ensure_collection("Hull_Section")
    flap_coll = _ensure_collection("AF50A_Hero")
    rig_coll = _ensure_collection("Studio_Rig")

    build_ssto_reference_hull(
        hull_coll,
        mats,
        hull_diameter_m=5.0,
        z_aft_skirt=-8.5,
        z_nose_shoulder=8.5,
        include_nose_ogive=False,
        include_engine_bells=False,
        name="Hull_5m_PBR_Section",
    )
    rig_aft = build_flap_assembly(AF50_AFT, 1, z_offset=0.0, coll=flap_coll, mats=mats, deploy_deg=45.0)
    uv_audit = verify_uv_bake_readiness(rig_aft.all_meshes())
    print(f"[AF-50 Phase 2] UV/Bake Readiness Audit: {uv_audit}")
    if not uv_audit["ok"]:
        raise RuntimeError(f"UV/Bake readiness audit FAILED: {uv_audit}")

    _setup_flap_studio_lights(rig_coll, (2.8, 0.0, -0.35), scale=0.85)

    # Dedicated close-up macro lights (toggled strictly during tight engineering close-ups!)
    seal_key = _add_area_light(
        rig_coll,
        "MacroSealKey",
        (5.5, -2.0, 2.4),
        (2.75, -0.35, 0.20),
        energy=480.0,
        size_x=1.8,
        size_y=2.4,
        color=(1.0, 0.98, 0.94),
    )
    knuckle_key = _add_area_light(
        rig_coll,
        "MacroKnuckleKey",
        (5.0, 2.4, 2.8),
        (2.74, -0.02, 1.05),
        energy=520.0,
        size_x=1.8,
        size_y=2.6,
        color=(1.0, 0.98, 0.95),
    )
    knuckle_rim = _add_area_light(
        rig_coll,
        "MacroKnuckleRim",
        (3.1, 4.2, -0.6),
        (2.74, -0.02, 1.05),
        energy=290.0,
        size_x=1.6,
        size_y=2.2,
        color=(0.86, 0.93, 1.0),
    )
    for ml in (seal_key, knuckle_key, knuckle_rim):
        ml.hide_render = True
        ml.hide_viewport = True

    # Save master Phase 2 PBR .blend asset
    _add_camera(scene, rig_coll, "Cam_Hero", (13.6, 11.4, 1.2), (2.8, 0.25, -0.45), lens=32.0)
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    bpy.ops.wm.save_as_mainfile(filepath=str(BLEND_PATH))
    print(f"[AF-50 Phase 2] Saved high-craft PBR asset: {BLEND_PATH}")

    out: dict[str, Any] = {"uv_audit": uv_audit, "finish_panels": [], "macro_panels": []}

    # --- 1. Complete 5-Finish Matrix (Windward 85 deg + Dorsal 45 deg, crisp ~78% frame fill!) ---
    _configure_cycles(scene, samples=40, width=520, height=680, threads=threads, exposure=-0.50)
    cam_w = _add_camera(scene, rig_coll, "Cam_FinWind", (12.2, -13.6, -0.5), (3.0, -0.35, -0.38), lens=44.0)
    cam_d = _add_camera(scene, rig_coll, "Cam_FinDors", (12.0, 10.4, 1.0), (2.8, 0.22, -0.42), lens=43.0)

    finish_meta: list[tuple[FinishName, str, str]] = [
        ("StarshipTPS", "1. STARSHIP TPS (Default)", "24cm Hex TPS Belly | 304L Dorsal + RCC"),
        ("ReStockWhite", "2. RESTOCK WHITE + TPS", "24cm Hex TPS Belly | Off-White + Pinstripe"),
        ("ReStockClean", "3. RESTOCK WHITE (Clean)", "Full Off-White + Pinstripe | Dark RCC Rim"),
        ("DarkThermal", "4. DARK THERMAL", "Full 360° 24cm Hex TPS | Blackened Ti"),
        ("BareStainless", "5. BARE STAINLESS", "Full 304L Panels + Stainless Edge | Raw Ti"),
    ]
    for f_key, title, sub in finish_meta:
        apply_finish_variant(f_key, mats, hull_radius_m=2.50, hull_tps_wrap_deg=11.25)

        # Windward 85 deg broadside
        set_flap_deploy(rig_aft, 85.0)
        scene.camera = cam_w
        fw = f"fin_{f_key.lower()}_windward.png"
        _render_to(scene, FRAMES_DIR / fw, resume=resume)

        # Dorsal 45 deg skydiver trim
        set_flap_deploy(rig_aft, 45.0)
        scene.camera = cam_d
        fd = f"fin_{f_key.lower()}_dorsal.png"
        _render_to(scene, FRAMES_DIR / fd, resume=resume)

        print(f"[AF-50 Phase 2] Rendered finish pair: {f_key}")
        out["finish_panels"].append(
            {"finish": f_key, "title": title, "sub": sub, "windward": fw, "dorsal": fd}
        )

    # Restore default StarshipTPS for 2x2 engineering macro sheet
    apply_finish_variant("StarshipTPS", mats, hull_radius_m=2.50, hull_tps_wrap_deg=11.25)

    # --- 2. 2x2 High-Res PBR Shroud & Rotary Hinge Macro Sheet (960x720 @ 56 spp) ---
    _configure_cycles(scene, samples=56, width=960, height=720, threads=threads, exposure=-0.50)

    # Panel A: Full Uncropped Windward 3/4 (85 deg) — generous margins around fore dome & aft tail tip!
    set_flap_deploy(rig_aft, 85.0)
    scene.camera = _add_camera(scene, rig_coll, "Cam_MacroA", (13.8, -15.4, -0.9), (3.0, -0.40, -0.45), lens=32.0)
    f_ma = "macro_p2_windward_full.png"
    _render_to(scene, FRAMES_DIR / f_ma, resume=resume)
    print(f"[AF-50 Phase 2] Rendered Macro A: {f_ma}")

    # Panel B: Full Uncropped Dorsal 3/4 (45 deg) — generous bottom margin + zero aft shadow crease!
    set_flap_deploy(rig_aft, 45.0)
    scene.camera = _add_camera(scene, rig_coll, "Cam_MacroB", (13.6, 11.4, 1.2), (2.8, 0.25, -0.45), lens=32.0)
    f_mb = "macro_p2_dorsal_full.png"
    _render_to(scene, FRAMES_DIR / f_mb, resume=resume)
    print(f"[AF-50 Phase 2] Rendered Macro B: {f_mb}")

    # Panel C: Tight Close-Up — Monolithic RCC Cheek Lip, Bold Chevron-Braided Seal & 24 cm Hex TPS (85 deg)
    set_flap_deploy(rig_aft, 85.0)
    seal_key.hide_render = False
    seal_key.hide_viewport = False
    scene.camera = _add_camera(scene, rig_coll, "Cam_MacroC", (4.85, -3.95, -0.15), (2.82, -0.35, 0.18), lens=64.0)
    _configure_cycles(scene, samples=64, width=960, height=720, threads=threads, exposure=-0.46)
    f_mc = "macro_p2_seal_tps_closeup.png"
    _render_to(scene, FRAMES_DIR / f_mc, resume=resume)
    seal_key.hide_render = True
    seal_key.hide_viewport = True
    print(f"[AF-50 Phase 2] Rendered Macro C: {f_mc}")

    # Panel D: Tight Close-Up — Open 85° Dorsal Rotary Bay: Recessed CNC Ti-6Al-4V Knuckles, MoS2 Pin & 3D Bolted Hatch!
    set_flap_deploy(rig_aft, 85.0)
    knuckle_key.hide_render = False
    knuckle_key.hide_viewport = False
    knuckle_rim.hide_render = False
    knuckle_rim.hide_viewport = False
    scene.camera = _add_camera(scene, rig_coll, "Cam_MacroD", (4.50, 3.65, 2.25), (2.74, 0.06, 1.12), lens=44.0)
    _configure_cycles(scene, samples=64, width=960, height=720, threads=threads, exposure=-0.48)
    f_md = "macro_p2_knuckles_closeup.png"
    _render_to(scene, FRAMES_DIR / f_md, resume=resume)
    knuckle_key.hide_render = True
    knuckle_key.hide_viewport = True
    knuckle_rim.hide_render = True
    knuckle_rim.hide_viewport = True
    print(f"[AF-50 Phase 2] Rendered Macro D: {f_md}")

    out["macro_panels"] = [
        {
            "file": f_ma,
            "title": "A. FULL WINDWARD 3/4 TEARDROP SHROUD & 24cm HEX TPS (85°)",
            "sub": "Generous Tail Margin | Mitered RCC Cheek & C-Channel | Braided Seal",
        },
        {
            "file": f_mb,
            "title": "B. FULL DORSAL 3/4 SMOOTH TEARDROP DOME & STAGGERED BORDER (45°)",
            "sub": "C1/C2 Zero Aft Crease | 304L Stacked Panels | Recessed Ti-6Al-4V Bay",
        },
        {
            "file": f_mc,
            "title": "C. MACRO: CHEVRON-BRAIDED LABYRINTH SEAL, RCC CHEEK & 24cm HEX TPS",
            "sub": "Inconel/Graphite Rope Braid | 12.0mm Concentric Gap | RHF 24cm Tile Match",
        },
        {
            "file": f_md,
            "title": "D. MACRO: RECESSED CNC Ti-6Al-4V KNUCKLES, MoS2 SHAFT & BOLTED HATCH",
            "sub": "6+7 Interlocking Rotary Knuckles | Silver Chamfer Wear | 0 External Arms",
        },
    ]
    return out


# ---------------------------------------------------------------------------
# Render Stage 3: 5.0 m SSTO Stack Parity Directly Below REAL RHF-50 .mu!
# ---------------------------------------------------------------------------


def _build_ssto_stack_with_rhf50(
    coll: bpy.types.Collection,
    *,
    finish: FinishName,
    x_pos: float,
    yaw_deg: float,
    deploy_deg: float,
    tag: str,
) -> dict[str, Any]:
    """Assemble one full 32 m 5.0 m SSTO stack: REAL baked RHF-50 atop 5.0m hull + AF-50F + AF-50A."""
    holder = bpy.data.objects.new(f"SSTO_Stack_{tag}", None)
    coll.objects.link(holder)
    holder.location = Vector((x_pos, 0.0, 0.0))
    holder.rotation_mode = "XYZ"
    holder.rotation_euler = Euler((0.0, 0.0, math.radians(yaw_deg)), "XYZ")

    mats = create_phase2_materials(finish, name_prefix=f"{tag}_", hull_radius_m=2.50, hull_tps_wrap_deg=11.25)

    # 5.0m SSTO cylindrical hull: z = -12.0 .. +10.0 m (22.0 m), with RHF-50 mounting flush at z = +10.0 m!
    hull = build_ssto_reference_hull(
        coll,
        mats,
        hull_diameter_m=5.0,
        z_aft_skirt=-12.0,
        z_nose_shoulder=10.0,
        include_nose_ogive=False,
        include_engine_bells=True,
        name=f"Hull_5m_{tag}",
    )
    hull.parent = holder

    # Import ACTUAL shipped oops-rhf-500.mu (Medium 2.0D = 10.0m tall -> z = +10.0 .. +20.0 m)
    # yaw_deg = +90 aligns RHF-50's -X windward belly cleanly onto AF-50's -Y windward belly!
    rhf_root = _import_real_rhf50(
        coll,
        finish=finish,
        location=(0.0, 0.0, 10.0),
        yaw_deg=90.0,
        height_key="Medium",
        parent=holder,
    )

    # AF-50F Forward L/R mounted cleanly below RHF-50 base collar (fore tip z = 6.15 + 3.18 = +9.33 m < +10.0 m!)
    # AF-50A Aft L/R mounted cleanly above aft engine skirt (aft tip z = -6.70 - 5.08 = -11.78 m > -12.0 m!)
    rigs: list[Any] = []
    for spec, z_off in ((AF50_FWD, 6.15), (AF50_AFT, -6.70)):
        for side in (-1, 1):
            r = build_flap_assembly(
                spec,
                side,
                z_offset=z_off,
                coll=coll,
                mats=mats,
                deploy_deg=deploy_deg,
                prefix=f"{tag}_{spec.role.upper()}_{'R' if side > 0 else 'L'}",
            )
            r.root_empty.parent = holder
            rigs.append(r)

    return {"holder": holder, "hull": hull, "rhf": rhf_root, "rigs": rigs, "mats": mats}


def render_rhf50_ssto_parity(*, threads: int, resume: bool = False) -> dict[str, Any]:
    out: dict[str, Any] = {}
    f_trio = "parity_ssto_trio.png"

    # --- A. Full 3-Stack 5.0 m SSTO Panoramic Lineup (StarshipTPS | ReStockWhite | DarkThermal) ---
    if not (resume and (FRAMES_DIR / f_trio).is_file() and (FRAMES_DIR / f_trio).stat().st_size > 10_000):
        _clear_scene_keep_addons()
        scene = bpy.context.scene
        _setup_studio_world(scene, strength=0.70)
        coll = _ensure_collection("RHF50_SSTO_Lineup")
        rig_coll = _ensure_collection("Studio_Rig")

        _add_studio_floor(rig_coll, z_level=-13.10, radius=180.0)

        # Left: StarshipTPS (windward-3/4 facing camera at -Y -> yaw = -28 deg shows windward TPS + starboard flank!)
        _build_ssto_stack_with_rhf50(
            coll, finish="StarshipTPS", x_pos=-19.5, yaw_deg=-28.0, deploy_deg=45.0, tag="Stack_Starship"
        )
        # Center: ReStockWhite (dorsal-3/4 facing camera at -Y -> yaw = +152 deg shows dorsal ReStock White + pinstripes + TPS wrap!)
        _build_ssto_stack_with_rhf50(
            coll, finish="ReStockWhite", x_pos=0.0, yaw_deg=+152.0, deploy_deg=45.0, tag="Stack_ReStock"
        )
        # Right: DarkThermal (85 deg broadside windward-3/4 -> yaw = +28 deg shows full hex TPS + blackened Ti!)
        _build_ssto_stack_with_rhf50(
            coll, finish="DarkThermal", x_pos=+19.5, yaw_deg=+28.0, deploy_deg=85.0, tag="Stack_Dark"
        )

        _add_area_light(rig_coll, "Key", (28.0, -58.0, 30.0), (0.0, 0.0, 3.5), 145000.0, 52.0, 30.0, (1.0, 0.98, 0.95))
        _add_area_light(rig_coll, "Fill", (-34.0, -48.0, 12.0), (0.0, 0.0, 3.0), 92000.0, 44.0, 26.0, (0.86, 0.92, 1.0))
        _add_area_light(rig_coll, "Rim", (0.0, 56.0, 28.0), (0.0, 0.0, 4.0), 125000.0, 62.0, 26.0, (0.90, 0.95, 1.0))

        # Exact uncropped framing for full 33.1 m stacks (-13.1 .. +20.0 m) with generous top/bottom margins!
        _add_camera(scene, rig_coll, "Cam_Trio", (0.0, -68.5, 4.8), (0.0, 0.0, 3.45), lens=32.0)
        _configure_cycles(scene, samples=48, width=1800, height=920, threads=threads, exposure=-0.48)
        _render_to(scene, FRAMES_DIR / f_trio)
        print(f"[AF-50 Phase 2] Rendered RHF-50 + AF-50 SSTO Trio: {f_trio}")
    else:
        print(f"[AF-50 Phase 2] Reusing existing frame (--resume): {f_trio}")
    out["trio_file"] = f_trio

    # --- B. Direct RHF-50 <-> AF-50F Tile-Gauge & Finish Parity Seam Macros ---
    _clear_scene_keep_addons()
    scene = bpy.context.scene
    _setup_studio_world(scene, strength=0.70)
    coll = _ensure_collection("RHF50_Parity_Macro")
    rig_coll = _ensure_collection("Studio_Rig")

    stack = _build_ssto_stack_with_rhf50(
        coll, finish="StarshipTPS", x_pos=0.0, yaw_deg=0.0, deploy_deg=85.0, tag="ParityHero"
    )
    _setup_flap_studio_lights(rig_coll, (0.0, 0.0, 9.2), scale=1.25)

    # Seam Macro 1: Windward 24cm Hex TPS Tile Parity (RHF-50 lower windward petals directly above AF-50F windward!)
    for r in stack["rigs"]:
        set_flap_deploy(r, 85.0)
    _add_camera(scene, rig_coll, "Cam_SeamWind", (7.8, -14.8, 9.4), (1.2, -1.6, 8.8), lens=44.0)
    _configure_cycles(scene, samples=56, width=900, height=620, threads=threads, exposure=-0.48)
    f_sw = "parity_seam_windward_tps.png"
    _render_to(scene, FRAMES_DIR / f_sw, resume=resume)
    print(f"[AF-50 Phase 2] Rendered Windward Tile Parity Seam: {f_sw}")

    # Seam Macro 2: Dorsal 304L Stainless & Staggered Honeycomb Border Parity (RHF-50 dorsal directly above AF-50F!)
    for r in stack["rigs"]:
        set_flap_deploy(r, 45.0)
    _add_camera(scene, rig_coll, "Cam_SeamDors", (8.8, 13.8, 10.0), (1.2, 1.4, 8.8), lens=44.0)
    _configure_cycles(scene, samples=56, width=900, height=620, threads=threads, exposure=-0.50)
    f_sd = "parity_seam_dorsal_304l.png"
    _render_to(scene, FRAMES_DIR / f_sd, resume=resume)
    print(f"[AF-50 Phase 2] Rendered Dorsal 304L & Border Parity Seam: {f_sd}")

    out["seam_windward_file"] = f_sw
    out["seam_dorsal_file"] = f_sd
    return out


def main() -> int:
    parser = argparse.ArgumentParser(description="AF-50 Phase 2 Cycles PBR look-dev renderer")
    parser.add_argument("--threads", type=int, default=8, help="Cycles CPU render threads")
    parser.add_argument("--resume", action="store_true", help="Reuse existing rendered frames in out/frames_p2")
    argv = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
    args = parser.parse_args(argv)

    t0 = time.monotonic()
    FRAMES_DIR.mkdir(parents=True, exist_ok=True)

    rep_fwd = audit_flap_kinematics(AF50_FWD, side=1)
    rep_aft = audit_flap_kinematics(AF50_AFT, side=1)

    res_main = render_finishes_and_macros(threads=args.threads, resume=args.resume)
    res_parity = render_rhf50_ssto_parity(threads=args.threads, resume=args.resume)

    manifest = {
        "af50_fwd_audit": rep_fwd.__dict__,
        "af50_aft_audit": rep_aft.__dict__,
        "uv_audit": res_main["uv_audit"],
        "finish_panels": res_main["finish_panels"],
        "macro_panels": res_main["macro_panels"],
        "rhf50_parity": res_parity,
        "rhf50_mu_path": str(RHF50_MU),
        "elapsed_s": round(time.monotonic() - t0, 1),
    }
    (FRAMES_DIR / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    print(f"[AF-50 Phase 2] COMPLETE in {manifest['elapsed_s']}s -> {FRAMES_DIR}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
