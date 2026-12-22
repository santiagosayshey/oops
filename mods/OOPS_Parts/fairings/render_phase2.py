"""Headless Blender 4.2.9 LTS Phase 2 Cycles PBR look-dev & real KSP tank comparison driver
for RHF-37 'Saltie' (3.75 m) with Option A Flush Recessed 7-Knuckle Titanium Piano Hinges.

Run via Blender 4.2.9 LTS (single clean command):
    /home/schau/.local/bin/blender --background --python-exit-code 1 \
        --python mods/OOPS_Parts/fairings/render_phase2.py

Outputs:
  - mods/OOPS_Parts/fairings/out/rhf37_phase2.blend
  - mods/OOPS_Parts/fairings/out/frames_p2/finish_*.png   (4 finishes @ 25 deg cracked)
  - mods/OOPS_Parts/fairings/out/frames_p2/macro_*.png    (4 high-res PBR macros)
  - mods/OOPS_Parts/fairings/out/frames_p2/ksp_comp_*.png (real imported ReStock/CryoTanks/ALR-37 stacks + seam macros)
  - mods/OOPS_Parts/fairings/out/frames_p2/gif_*.png      (12 forward PBR frames -> 24-frame ping-pong GIF)
  - mods/OOPS_Parts/fairings/out/frames_p2/manifest.json

Follow with:
    .venv/bin/python mods/OOPS_Parts/fairings/assemble_phase2.py
"""

from __future__ import annotations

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
from mathutils import Vector  # type: ignore[import-not-found]  # noqa: E402
import numpy as np  # noqa: E402

from mods.OOPS_Parts.fairings.builder import (  # noqa: E402
    build_rhf_scene,
    set_rhf_angle,
    set_rhf_variant,
)
from mods.OOPS_Parts.fairings.kinematics import (  # noqa: E402
    RHF37_PARAMS,
    latch_station_heights,
    leaf_point_world,
    solve_actuator,
    solve_fairing_state,
)
from mods.OOPS_Parts.fairings.materials_pbr import (  # noqa: E402
    FINISH_ORDER,
    FinishName,
    apply_finish_variant,
)

KSP_GAMEDATA = Path(
    "/mnt/c/Program Files (x86)/Steam/steamapps/common/Kerbal Space Program/GameData"
)
RESTOCK_TANK_MU = KSP_GAMEDATA / "ReStock" / "Assets" / "FuelTank" / "restock-fueltank-375-2.mu"
CRYO_TANK_MU = (
    KSP_GAMEDATA
    / "CryoTanks"
    / "Parts"
    / "HydrogenTanks"
    / "hydrogen-inline"
    / "hydrogen-375-2.mu"
)
ALR37_MU = KSP_GAMEDATA / "OOPS_Parts" / "Parts" / "alr" / "oops-alr-375.mu"

OUT_DIR = _ROOT / "mods" / "OOPS_Parts" / "fairings" / "out"
FRAMES_DIR = OUT_DIR / "frames_p2"
BLEND_PATH = OUT_DIR / "rhf37_phase2.blend"

# 12 forward angles -> 24-frame smooth 0 -> 90 -> 0 deg ping-pong PBR GIF
GIF_FORWARD_ANGLES: tuple[int, ...] = (0, 0, 5, 14, 26, 39, 51, 64, 76, 85, 90, 90)


# ---------------------------------------------------------------------------
# Camera, Cycles CPU + AgX & Studio Lighting Setup
# ---------------------------------------------------------------------------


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


def _configure_cycles(
    scene: bpy.types.Scene,
    *,
    samples: int,
    width: int,
    height: int,
    exposure: float = -0.55,
) -> None:
    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.cycles.samples = samples
    scene.cycles.use_adaptive_sampling = True
    scene.cycles.adaptive_threshold = 0.022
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


def _setup_studio(scene: bpy.types.Scene) -> dict[str, Any]:
    """Create dark aerospace studio world, balanced 3-point softboxes, rim, macro lights & floor."""
    coll_studio = bpy.data.collections.new("StudioRig")
    scene.collection.children.link(coll_studio)

    world = bpy.data.worlds.new("StudioWorld_P2")
    scene.world = world
    world.use_nodes = True
    bg = world.node_tree.nodes.get("Background")
    if bg is not None:
        bg.inputs["Color"].default_value = (0.026, 0.030, 0.038, 1.0)
        bg.inputs["Strength"].default_value = 0.62

    # Balanced softboxes tailored for -Y front-facing hero cameras (large soft key avoids hot steel glare)
    key_light = _add_area_light(
        coll_studio,
        "Studio_KeyLight",
        loc=(11.5, -14.5, 11.0),
        tgt=(0.0, 0.0, 3.2),
        energy=7200.0,
        size_x=12.5,
        size_y=9.0,
        color=(1.0, 0.98, 0.95),
    )
    fill_light = _add_area_light(
        coll_studio,
        "Studio_FillLight",
        loc=(-12.5, -10.5, 6.2),
        tgt=(0.0, 0.0, 2.8),
        energy=4600.0,
        size_x=9.5,
        size_y=7.5,
        color=(0.84, 0.91, 1.0),
    )
    rim_light = _add_area_light(
        coll_studio,
        "Studio_RimLight",
        loc=(-5.5, 14.0, 11.0),
        tgt=(0.0, 0.0, 3.4),
        energy=8000.0,
        size_x=9.5,
        size_y=5.5,
        color=(0.90, 0.95, 1.0),
    )
    # Dedicated macro key & rim softboxes (toggled on strictly for close-up macro shots)
    macro_key = _add_area_light(
        coll_studio,
        "Studio_MacroKey",
        loc=(3.2, -2.4, 2.2),
        tgt=(1.8, 0.0, 0.6),
        energy=260.0,
        size_x=1.4,
        size_y=1.1,
        color=(1.0, 0.98, 0.95),
    )
    macro_rim = _add_area_light(
        coll_studio,
        "Studio_MacroRim",
        loc=(2.2, 2.6, 1.8),
        tgt=(1.8, 0.0, 0.6),
        energy=180.0,
        size_x=1.2,
        size_y=0.9,
        color=(0.86, 0.93, 1.0),
    )
    for ml in (macro_key, macro_rim):
        ml.hide_render = True
        ml.hide_viewport = True

    # Subtle matte dark-charcoal studio floor disc
    bm = bmesh.new()
    bmesh.ops.create_cone(
        bm, cap_ends=True, cap_tris=False, segments=84, radius1=56.0, radius2=56.0, depth=0.08
    )
    mesh = bpy.data.meshes.new("Studio_Ground")
    bm.to_mesh(mesh)
    bm.free()

    gmat = bpy.data.materials.new("Mat_Studio_Ground")
    gmat.use_nodes = True
    bsdf = gmat.node_tree.nodes.get("Principled BSDF")
    if bsdf is not None:
        bsdf.inputs["Base Color"].default_value = (0.028, 0.032, 0.038, 1.0)
        bsdf.inputs["Roughness"].default_value = 0.74
        bsdf.inputs["Metallic"].default_value = 0.06
        if "Specular IOR Level" in bsdf.inputs:
            bsdf.inputs["Specular IOR Level"].default_value = 0.42
    mesh.materials.append(gmat)

    ground_obj = bpy.data.objects.new("Studio_Ground", mesh)
    coll_studio.objects.link(ground_obj)
    ground_obj.location = Vector((0.0, 0.0, -0.042))
    ground_obj.hide_render = False
    ground_obj.hide_viewport = False

    cam_data = bpy.data.cameras.new("Studio_Camera")
    cam_data.lens = 50.0
    cam_data.sensor_fit = "HORIZONTAL"
    cam_data.sensor_width = 36.0
    cam_data.clip_start = 0.04
    cam_data.clip_end = 250.0
    cam_obj = bpy.data.objects.new("Studio_Camera", cam_data)
    coll_studio.objects.link(cam_obj)
    scene.camera = cam_obj

    return {
        "camera": cam_obj,
        "ground": ground_obj,
        "key": key_light,
        "fill": fill_light,
        "rim": rim_light,
        "macro_key": macro_key,
        "macro_rim": macro_rim,
        "coll": coll_studio,
    }


def _render_to(scene: bpy.types.Scene, filepath: Path) -> None:
    filepath.parent.mkdir(parents=True, exist_ok=True)
    scene.render.filepath = str(filepath)
    bpy.ops.render.render(write_still=True)


# ---------------------------------------------------------------------------
# Real KSP .mu + .dds / .png Asset Importer (ReStock, CryoTanks, ALR-37)
# ---------------------------------------------------------------------------


_TEX_CACHE: dict[tuple[str, bool, bool], bpy.types.Image] = {}


def _load_ksp_image(
    path: Path,
    *,
    is_normal: bool = False,
    flip_v: bool | None = None,
) -> bpy.types.Image:
    """Load a KSP .dds or .png texture cleanly into a Blender internal image (auto-unpacks DXT5nm & V-flips DDS)."""
    if flip_v is None:
        flip_v = path.suffix.lower() == ".dds"
    cache_key = (str(path), is_normal, flip_v)
    cached = _TEX_CACHE.get(cache_key)
    if cached is not None and cached.name in bpy.data.images:
        return cached

    raw = bpy.data.images.load(str(path), check_existing=False)
    w, h = raw.size
    arr = np.array(raw.pixels[:], dtype=np.float32).reshape((h, w, 4))
    bpy.data.images.remove(raw)

    if flip_v:
        arr = arr[::-1, :, :].copy()

    if is_normal:
        # Detect Unity DXT5nm normal map (X packed in Alpha, Y packed in Green, R~G~B greyscale!)
        rb_diff = float(np.mean(np.abs(arr[:, :, 0] - arr[:, :, 2])))
        a_std = float(np.std(arr[:, :, 3]))
        if rb_diff < 0.04 and a_std > 0.015:
            nx = np.clip(arr[:, :, 3] * 2.0 - 1.0, -1.0, 1.0)
            ny = np.clip(arr[:, :, 1] * 2.0 - 1.0, -1.0, 1.0)
            nz = np.sqrt(np.clip(1.0 - nx * nx - ny * ny, 0.0, 1.0))
            out_arr = np.empty_like(arr)
            out_arr[:, :, 0] = 0.5 * nx + 0.5
            out_arr[:, :, 1] = 0.5 * ny + 0.5
            out_arr[:, :, 2] = 0.5 * nz + 0.5
            out_arr[:, :, 3] = 1.0
            arr = out_arr
        else:
            arr[:, :, 3] = 1.0

    img = bpy.data.images.new(
        name=f"KSP_{path.stem}_{'NRM' if is_normal else 'DIFF'}",
        width=w,
        height=h,
        alpha=True,
        float_buffer=False,
    )
    img.alpha_mode = "CHANNEL_PACKED"
    img.colorspace_settings.name = "Non-Color" if is_normal else "sRGB"
    img.pixels.foreach_set(arr.ravel())
    img.pack()
    _TEX_CACHE[cache_key] = img
    return img


def _make_ksp_cycles_material(
    name: str,
    diff_path: Path,
    *,
    nrm_path: Path | None = None,
    spec_path: Path | None = None,
    metallic: float = 0.14,
    rough_min: float = 0.22,
    rough_max: float = 0.78,
    nrm_strength: float = 0.85,
) -> bpy.types.Material:
    """Create a WYSIWYG Cycles PBR material from genuine KSP Deferred/BumpedSpecular textures."""
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    nt = mat.node_tree
    nodes = nt.nodes
    links = nt.links
    nodes.clear()

    out = nodes.new("ShaderNodeOutputMaterial")
    out.location = (520, 0)
    bsdf = nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.location = (200, 0)
    links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])

    # Diffuse + Smoothness Alpha
    t_diff = nodes.new("ShaderNodeTexImage")
    t_diff.location = (-360, 180)
    t_diff.image = _load_ksp_image(diff_path, is_normal=False)
    links.new(t_diff.outputs["Color"], bsdf.inputs["Base Color"])

    # Smoothness source: dedicated specular/smoothness map if provided, else Diffuse Alpha
    if spec_path is not None and spec_path.is_file():
        t_spec = nodes.new("ShaderNodeTexImage")
        t_spec.location = (-360, -80)
        t_spec.image = _load_ksp_image(spec_path, is_normal=False)
        t_spec.image.colorspace_settings.name = "Non-Color"
        mr = nodes.new("ShaderNodeMapRange")
        mr.clamp = True
        mr.location = (-60, -80)
        mr.inputs["From Min"].default_value = 0.0
        mr.inputs["From Max"].default_value = 1.0
        mr.inputs["To Min"].default_value = rough_max
        mr.inputs["To Max"].default_value = rough_min
        links.new(t_spec.outputs["Color"], mr.inputs["Value"])
        links.new(mr.outputs["Result"], bsdf.inputs["Roughness"])
    else:
        mr = nodes.new("ShaderNodeMapRange")
        mr.clamp = True
        mr.location = (-60, -40)
        mr.inputs["From Min"].default_value = 0.0
        mr.inputs["From Max"].default_value = 1.0
        mr.inputs["To Min"].default_value = rough_max
        mr.inputs["To Max"].default_value = rough_min
        links.new(t_diff.outputs["Alpha"], mr.inputs["Value"])
        links.new(mr.outputs["Result"], bsdf.inputs["Roughness"])

    bsdf.inputs["Metallic"].default_value = metallic
    if "Specular IOR Level" in bsdf.inputs:
        bsdf.inputs["Specular IOR Level"].default_value = 0.48

    if nrm_path is not None and nrm_path.is_file():
        t_nrm = nodes.new("ShaderNodeTexImage")
        t_nrm.location = (-360, -320)
        t_nrm.image = _load_ksp_image(nrm_path, is_normal=True)
        nm = nodes.new("ShaderNodeNormalMap")
        nm.location = (-60, -320)
        nm.inputs["Strength"].default_value = nrm_strength
        links.new(t_nrm.outputs["Color"], nm.inputs["Color"])
        links.new(nm.outputs["Normal"], bsdf.inputs["Normal"])

    return mat


def _world_z_bounds(objs: list[bpy.types.Object]) -> tuple[float, float, float]:
    """Return ``(min_z, max_z, max_r)`` across visible mesh objects in world space."""
    bpy.context.view_layer.update()
    min_z = float("inf")
    max_z = -float("inf")
    max_r = 0.0
    for o in objs:
        if o.type != "MESH" or o.hide_render:
            continue
        mw = o.matrix_world
        for corner in o.bound_box:
            wc = mw @ Vector(corner)
            min_z = min(min_z, wc.z)
            max_z = max(max_z, wc.z)
            max_r = max(max_r, math.hypot(wc.x, wc.y))
    return min_z, max_z, max_r


_MU_ADDON_ENABLED = False


def _ensure_io_object_mu() -> None:
    global _MU_ADDON_ENABLED
    if not _MU_ADDON_ENABLED:
        addon_utils.enable("io_object_mu", default_set=False, persistent=False)
        _MU_ADDON_ENABLED = True


def _clear_scene_keep_addons() -> None:
    """Clear all objects/collections/datablocks without resetting registered addon RNA properties."""
    scene = bpy.context.scene
    for obj in list(bpy.data.objects):
        bpy.data.objects.remove(obj, do_unlink=True)
    for coll in list(scene.collection.children):
        scene.collection.children.unlink(coll)
    for coll in list(bpy.data.collections):
        if coll.users == 0:
            bpy.data.collections.remove(coll)
    for store in (bpy.data.meshes, bpy.data.materials, bpy.data.lights, bpy.data.cameras, bpy.data.worlds, bpy.data.actions):
        for item in list(store):
            if item.users == 0:
                store.remove(item)


def _import_real_mu(
    mu_path: Path,
    coll: bpy.types.Collection,
    label: str,
    *,
    keep_names: set[str] | None = None,
    hide_names: set[str] | None = None,
    hide_subtrees: set[str] | None = None,
    mat_resolver: Any | None = None,
    freeze_anim_frac: float | None = None,
) -> tuple[bpy.types.Object, list[bpy.types.Object]]:
    """Import an authentic KSP ``.mu`` via ``io_object_mu`` cleanly into ``coll``."""
    if not mu_path.is_file():
        raise FileNotFoundError(f"Missing real KSP .mu asset: {mu_path}")
    _ensure_io_object_mu()
    from io_object_mu.import_mu import import_mu  # type: ignore[import-not-found]

    tmp_col = bpy.data.collections.new(f"Tmp_{label}")
    bpy.context.scene.collection.children.link(tmp_col)
    root, _ = import_mu(tmp_col, str(mu_path), False, False)
    # Zero root pos identically to KSP Part.Load(Model)
    root.location = Vector((0.0, 0.0, 0.0))

    all_objs: list[bpy.types.Object] = []

    def _base_name(n: str) -> str:
        # Strip Blender's .001/.002 duplicate suffixes AND io_object_mu's trailing '∧' mesh marker!
        if "." in n and n.rsplit(".", 1)[-1].isdigit():
            n = n.rsplit(".", 1)[0]
        return n.rstrip("∧")

    def _walk(o: bpy.types.Object, parent_hidden: bool) -> None:
        all_objs.append(o)
        if o.name in tmp_col.objects:
            tmp_col.objects.unlink(o)
        if o.name not in coll.objects:
            coll.objects.link(o)

        bn = _base_name(o.name)
        subtree_hidden = parent_hidden or (hide_subtrees is not None and bn in hide_subtrees)

        if o.type == "MESH":
            mu_col = getattr(getattr(o, "muproperties", None), "collider", "MU_COL_NONE")
            is_col = (
                "collider" in bn.lower()
                or bn.lower().startswith("col")
                or (mu_col not in ("MU_COL_NONE", "", None))
            )
            hidden = subtree_hidden or is_col
            if not hidden and hide_names is not None and bn in hide_names:
                hidden = True
            if not hidden and keep_names is not None and bn not in keep_names:
                hidden = True
            o.hide_render = hidden
            o.hide_viewport = hidden
            if not hidden and mat_resolver is not None:
                m = mat_resolver(bn, o)
                if m is not None:
                    o.data.materials.clear()
                    o.data.materials.append(m)
                    if len(o.data.polygons) > 0:
                        o.data.polygons.foreach_set("material_index", [0] * len(o.data.polygons))
            if not hidden and len(o.data.polygons) > 0:
                o.data.polygons.foreach_set("use_smooth", [True] * len(o.data.polygons))
                o.data.update()
        else:
            o.hide_render = subtree_hidden
            o.hide_viewport = subtree_hidden

        for ch in o.children:
            _walk(ch, subtree_hidden)

    _walk(root, False)
    bpy.data.collections.remove(tmp_col)

    # Optionally evaluate imported KSP animation at normalized fraction (e.g. 0.70 = 45 deg ALR-37) and freeze
    if freeze_anim_frac is not None:
        f_min = float("inf")
        f_max = -float("inf")
        n_acts = 0
        for o in all_objs:
            if o.animation_data and o.animation_data.action:
                n_acts += 1
                r0, r1 = o.animation_data.action.frame_range
                f_min = min(f_min, float(r0))
                f_max = max(f_max, float(r1))
        print(f"  [import_mu {label}] actions={n_acts} frame_range=[{f_min}, {f_max}]")
        if f_max > f_min:
            target_f = f_min + float(freeze_anim_frac) * (f_max - f_min)
            scene = bpy.context.scene
            prev_f = scene.frame_current
            scene.frame_set(int(round(target_f)))
            bpy.context.view_layer.update()
            saved_locals = [o.matrix_local.copy() for o in all_objs]
            for o, ml in zip(all_objs, saved_locals):
                if o.animation_data is not None:
                    o.animation_data_clear()
                o.matrix_local = ml
            scene.frame_set(prev_f)
            bpy.context.view_layer.update()

    holder = bpy.data.objects.new(f"Holder_{label}", None)
    coll.objects.link(holder)
    root.parent = holder
    all_objs.append(holder)
    return holder, all_objs


def _import_restock_375_tank(
    coll: bpy.types.Collection,
    label: str,
) -> tuple[bpy.types.Object, list[bpy.types.Object]]:
    """Import real 3.75 m ReStock S3-7200 tank (TankMed, White/Black) with genuine restock-fueltank-375-1.dds."""
    mu_dir = RESTOCK_TANK_MU.parent
    mat_restock = _make_ksp_cycles_material(
        f"KSP_ReStock375_{label}",
        mu_dir / "restock-fueltank-375-1.dds",
        nrm_path=mu_dir / "restock-fueltank-375-1-n.dds",
        metallic=0.06,
        rough_min=0.34,
        rough_max=0.68,
        nrm_strength=0.90,
    )
    return _import_real_mu(
        RESTOCK_TANK_MU,
        coll,
        label,
        keep_names={"TankMed"},
        mat_resolver=lambda _bn, _o: mat_restock,
    )


def _import_cryo_375_tank(
    coll: bpy.types.Collection,
    label: str,
    *,
    variant: str = "White",
) -> tuple[bpy.types.Object, list[bpy.types.Object]]:
    """Import real 3.75 m CryoTanks hydrogen-375-2 tank using exact per-mesh .dds textures from the .mu."""
    mu_dir = CRYO_TANK_MU.parent
    mat_truss = _make_ksp_cycles_material(
        f"KSP_Cryo375_Truss_{label}",
        mu_dir / "hydrogen-common-truss.dds",
        nrm_path=mu_dir / "hydrogen-common-truss-n.dds",
        metallic=0.38,
        rough_min=0.28,
        rough_max=0.64,
        nrm_strength=0.92,
    )
    mat_iso = _make_ksp_cycles_material(
        f"KSP_Cryo375_Iso_{label}",
        mu_dir / "hydrogen-375-1.dds",
        nrm_path=mu_dir / "hydrogen-375-1-n.dds",
        metallic=0.06,
        rough_min=0.36,
        rough_max=0.70,
        nrm_strength=0.88,
    )
    mat_foil = _make_ksp_cycles_material(
        f"KSP_Cryo375_Foil_{label}",
        mu_dir / "hydrogen-375-2.dds",
        nrm_path=mu_dir / "hydrogen-375-2-n.dds",
        spec_path=mu_dir / "hydrogen-375-2-s.dds",
        metallic=0.82,
        rough_min=0.16,
        rough_max=0.40,
        nrm_strength=1.0,
    )
    if variant == "Foil":
        keep = {"375mStructure", "375TankExtraStructured", "375TankFoilStructured"}
    else:
        keep = {"375mStructure", "375TankExtraStructured", "375TankIsoStructured"}

    def _resolve(bn: str, _o: bpy.types.Object) -> bpy.types.Material:
        bl = bn.lower()
        if "structure" in bl:
            return mat_truss
        if "foil" in bl:
            return mat_foil
        return mat_iso

    return _import_real_mu(
        CRYO_TANK_MU,
        coll,
        label,
        keep_names=keep,
        mat_resolver=_resolve,
    )


def _import_alr37_ring(
    coll: bpy.types.Collection,
    label: str,
    *,
    dark_thermal: bool = False,
    deploy_frac: float = 0.70,
) -> tuple[bpy.types.Object, list[bpy.types.Object]]:
    """Import real OOPS ALR-37 'Intrepid' 3.75 m landing ring (4-Leg SlimFlange + HeavySquare)."""
    mu_dir = ALR37_MU.parent
    diff_name = "alr37_dark_thermal_DIFF.png" if dark_thermal else "alr37_flight_metal_DIFF.png"
    mat_alr = _make_ksp_cycles_material(
        f"KSP_ALR37_{label}",
        mu_dir / diff_name,
        nrm_path=mu_dir / "alr37_NRM.png",
        metallic=0.58 if dark_thermal else 0.80,
        rough_min=0.22 if dark_thermal else 0.16,
        rough_max=0.72,
        nrm_strength=0.95,
    )
    return _import_real_mu(
        ALR37_MU,
        coll,
        label,
        hide_subtrees={"Legs_3x", "Legs_6x"},
        hide_names={
            "CompactRimless_Pads",
            "Footpad_1_Saucer",
            "Footpad_3_Octagonal",
            "Footpad_4_TriLobe",
        },
        mat_resolver=lambda _bn, _o: mat_alr,
        freeze_anim_frac=deploy_frac,
    )


# ---------------------------------------------------------------------------
# Main Phase 2 Render Pipeline
# ---------------------------------------------------------------------------


def main(*, fast_refresh: bool = False, skip_fleet: bool = False) -> int:
    t0 = time.monotonic()
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    FRAMES_DIR.mkdir(parents=True, exist_ok=True)

    p = RHF37_PARAMS

    # ------------------------------------------------------------------
    # PART A: Hero RHF-37 Phase 2 Asset (.blend), 4 Finishes, 4 Macros, & PBR GIF
    # ------------------------------------------------------------------
    scene_info = build_rhf_scene(
        p,
        clear_scene=True,
        build_all_heights=True,
        deck_truss_diameters=(1.25, 1.875, 2.50),
        deck_rail_diameters=(1.875,),
        keyframe_animation=True,
        use_pbr=True,
        finish="StarshipTPS",
    )
    mats: dict[str, bpy.types.Material] = scene_info["materials"]  # type: ignore[assignment]
    scene = bpy.context.scene
    studio = _setup_studio(scene)
    cam: bpy.types.Object = studio["camera"]
    ground: bpy.types.Object = studio["ground"]
    macro_key: bpy.types.Object = studio["macro_key"]
    macro_rim: bpy.types.Object = studio["macro_rim"]

    # Park hero state (StarshipTPS, Medium 2.0D @ 25 deg cracked, TrussPedestal_1875) & save rhf37_phase2.blend
    scene.frame_set(25)
    set_rhf_variant(
        scene_info,
        height_key="Medium",
        deck_key="TrussPedestal_1875",
        show_leaves=True,
        show_ref_tank=False,
    )
    ground.location = Vector((0.0, 0.0, -0.042))
    cam.data.sensor_fit = "HORIZONTAL"
    cam.data.lens = 104.0
    _aim_object(cam, (2.4, -21.5, 4.35), (0.0, 0.0, 3.65))
    _configure_cycles(scene, samples=48, width=560, height=800, exposure=-0.55)
    bpy.ops.wm.save_as_mainfile(filepath=str(BLEND_PATH))
    print(f"[RHF Phase 2] Saved high-craft PBR Blender asset: {BLEND_PATH}")

    manifest_path = FRAMES_DIR / "manifest.json"
    existing_ksp_comp: dict[str, Any] = {}
    if manifest_path.is_file():
        prev_manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        existing_ksp_comp = dict(prev_manifest.get("ksp_comparison", {}))
    if fast_refresh and manifest_path.is_file():
        manifest: dict[str, Any] = json.loads(manifest_path.read_text(encoding="utf-8"))
        manifest["gif_frames"] = []
    else:
        manifest = {
            "part_name": p.name,
            "part_id": p.part_id,
            "diameter_m": p.diameter,
            "knuckle_count": p.hinge_knuckle_count,
            "imported_ksp_assets": [
                str(RESTOCK_TANK_MU),
                str(CRYO_TANK_MU),
                str(ALR37_MU),
            ],
            "finish_panels": [],
            "macro_panels": [],
            "ksp_comparison": existing_ksp_comp if skip_fleet else {},
            "gif_frames": [],
        }

    # ------------------------------------------------------------------
    # 1. 4-Finish B9PartSwitch Lineup (Medium 2.0D, cracked 25 deg, 560x800 @ 52 spp)
    # ------------------------------------------------------------------
    if not fast_refresh:
        _configure_cycles(scene, samples=52, width=560, height=800, exposure=-0.55)
        scene.frame_set(25)
        set_rhf_variant(
            scene_info,
            height_key="Medium",
            deck_key="TrussPedestal_1875",
            show_leaves=True,
            show_ref_tank=False,
        )
        ground.hide_render = False
        ground.hide_viewport = False
        ground.location = Vector((0.0, 0.0, -0.042))
        macro_key.hide_render = True
        macro_key.hide_viewport = True
        macro_rim.hide_render = True
        macro_rim.hide_viewport = True

        cam.data.sensor_fit = "HORIZONTAL"
        cam.data.lens = 104.0
        _aim_object(cam, (2.4, -21.5, 4.35), (0.0, 0.0, 3.65))

        finish_meta: list[tuple[FinishName, str, str, str]] = [
            (
                "StarshipTPS",
                "finish_01_starship_tps.png",
                "1. STARSHIP TPS (Default)",
                "SEGMENTED 304L RINGS + ~202° STEPPED HEX TPS + RCC",
            ),
            (
                "ReStockWhite",
                "finish_02_restock_white.png",
                "2. RESTOCK WHITE",
                "SEGMENTED WHITE PANELS + ~202° STEPPED HEX TPS + RCC",
            ),
            (
                "DarkThermal",
                "finish_03_dark_thermal.png",
                "3. DARK THERMAL",
                "360° 24cm HEX TPS + STEPPED RCC + DARK TI COLLAR",
            ),
            (
                "BareStainless",
                "finish_04_bare_stainless.png",
                "4. BARE STAINLESS",
                "360° STACKED 304L RINGS + STAGGERED SEAMS + HATCHES",
            ),
        ]
        for f_key, fname, title, sub in finish_meta:
            apply_finish_variant(f_key, mats)
            _render_to(scene, FRAMES_DIR / fname)
            print(f"[RHF Phase 2] Rendered finish lineup panel: {fname} ({f_key})")
            manifest["finish_panels"].append(
                {"finish": f_key, "file": fname, "title": title, "sub": sub}
            )

        apply_finish_variant("StarshipTPS", mats)

    # ------------------------------------------------------------------
    # 2. 4-Panel High-Res PBR Macro Sheet (840x540 @ 64 spp)
    # ------------------------------------------------------------------
    _configure_cycles(scene, samples=64, width=840, height=540, exposure=-0.55)
    cam.data.sensor_fit = "HORIZONTAL"
    macro_key.hide_render = False
    macro_key.hide_viewport = False
    macro_rim.hide_render = False
    macro_rim.hide_viewport = False

    if not fast_refresh:
        # Macro 1: Option A Flush Recessed 7-Knuckle Piano Hinge CLOSED (0 deg)
        scene.frame_set(0)
        set_rhf_variant(
            scene_info,
            height_key="Medium",
            deck_key="TrussPedestal_1875",
            show_leaves=True,
            show_ref_tank=True,
        )
        ground.hide_render = True
        ground.hide_viewport = True
        macro_key.data.energy = 280.0
        macro_key.data.size = 1.5
        macro_key.data.size_y = 1.1
        _aim_object(macro_key, (3.40, -1.85, 1.55), (1.84, 0.0, 0.62))
        macro_rim.data.energy = 220.0
        macro_rim.data.size = 1.3
        macro_rim.data.size_y = 0.9
        _aim_object(macro_rim, (2.60, 2.05, 1.40), (1.84, 0.0, 0.62))
        cam.data.lens = 54.0
        _aim_object(cam, (3.45, -1.08, 0.80), (1.84, 0.0, 0.60))
        _render_to(scene, FRAMES_DIR / "macro_01_hinge_closed.png")
        print("[RHF Phase 2] Rendered macro_01_hinge_closed.png (0 deg flush piano hinge)")
        manifest["macro_panels"].append(
            {
                "file": "macro_01_hinge_closed.png",
                "title": "1. OPTION A FLUSH PIANO HINGE — CLOSED (0°)",
                "sub": f"7 TI-6AL-4V KNUCKLES | PROTR {((p.hinge_knuckle_max_r - p.radius)*1000):+.1f}mm (ZERO BUMP)",
            }
        )

        # Macro 2: Option A Flush Recessed 7-Knuckle Piano Hinge OPEN (70 deg) — unobstructed outer-oblique 3/4 view!
        scene.frame_set(70)
        set_rhf_variant(
            scene_info,
            height_key="Medium",
            deck_key="TrussPedestal_1875",
            show_leaves=True,
            show_ref_tank=True,
        )
        macro_key.data.energy = 320.0
        _aim_object(macro_key, (3.40, -2.50, 0.90), (1.82, 0.0, 0.64))
        macro_rim.data.energy = 240.0
        _aim_object(macro_rim, (2.60, 2.20, 1.40), (1.82, 0.0, 0.64))
        cam.data.lens = 50.0
        _aim_object(cam, (3.42, -1.72, 0.42), (1.82, 0.0, 0.66))
        _render_to(scene, FRAMES_DIR / "macro_02_hinge_open70.png")
        print("[RHF Phase 2] Rendered macro_02_hinge_open70.png (70 deg open piano hinge)")
        manifest["macro_panels"].append(
            {
                "file": "macro_02_hinge_open70.png",
                "title": "2. OPTION A FLUSH PIANO HINGE — OPEN (70°)",
                "sub": "4 COLLAR + 3 LEAF KNUCKLES | MoS2 PIN + HEX END-CAPS",
            }
        )

        # Macro 3: Tight Non-Washed-Out Macro of Parted Labyrinth Seam + Hex TPS Bevel + Graphite Rope + Cam-Hook Latches (20 deg)
        seam_deg = 20
        scene.frame_set(seam_deg)
        set_rhf_variant(
            scene_info,
            height_key="Medium",
            deck_key="TrussPedestal_1875",
            show_leaves=True,
            show_right_leaf=True,
            show_left_leaf=True,
            show_ref_tank=True,
        )
        z_l0 = latch_station_heights(p, "Medium")[0]
        p_l0_r = leaf_point_world((0.0, -p.radius, z_l0), +1, float(seam_deg), p)
        z_aim = p_l0_r[2]
        macro_key.data.energy = 240.0
        macro_key.data.size = 1.6
        macro_key.data.size_y = 1.2
        _aim_object(macro_key, (-1.65, -3.20, z_aim + 0.95), (0.14, -p.radius + 0.04, z_aim))
        macro_rim.data.energy = 175.0
        macro_rim.data.size = 1.4
        macro_rim.data.size_y = 1.0
        _aim_object(macro_rim, (+1.95, -2.85, z_aim + 0.55), (0.14, -p.radius + 0.04, z_aim))
        # Widen slightly & pan right so BOTH the parted labyrinth seam/latches AND the stepped hex-tile
        # honeycomb bleed + graphite edge retainer + segmented 304L stainless panel transition sit hero-framed!
        cam.data.lens = 45.0
        _aim_object(cam, (+0.10, -3.68, z_aim + 0.28), (+0.16, -p.radius + 0.04, z_aim + 0.05))
        _render_to(scene, FRAMES_DIR / "macro_03_seam_tps_latch.png")
        print("[RHF Phase 2] Rendered macro_03_seam_tps_latch.png (seam + stepped hex TPS bleed + retainer + latches)")
        manifest["macro_panels"].append(
            {
                "file": "macro_03_seam_tps_latch.png",
                "title": f"3. SEAM & STEPPED HEX TPS BLEED ({seam_deg}°)",
                "sub": "STEPPED HEX HONEYCOMB + GRAPHITE RETAINER | ROPE & LATCHES",
            }
        )

    # Macro 4: Inner Twin Actuators + Inboard Braided Stainless Flex Hoses + Elastomer Wipers + Orthogrid & TrussPedestal (60 deg)
    scene.frame_set(60)
    set_rhf_variant(
        scene_info,
        height_key="Medium",
        deck_key="TrussPedestal_1875",
        show_leaves=True,
        show_right_leaf=True,
        show_left_leaf=False,
        show_ref_tank=False,
    )
    ground.hide_render = True
    ground.hide_viewport = True
    act60 = solve_actuator(60.0, +1, p.actuator_y_fracs[0] * p.radius, p)
    macro_key.data.energy = 380.0
    macro_key.data.size = 1.6
    macro_key.data.size_y = 1.2
    _aim_object(macro_key, (0.35, -2.50, 2.55), (1.55, 0.0, 0.44))
    macro_rim.data.energy = 230.0
    macro_rim.data.size = 1.5
    macro_rim.data.size_y = 1.0
    _aim_object(macro_rim, (2.20, 2.30, 1.95), (1.55, 0.0, 0.44))
    cam.data.lens = 42.0
    _aim_object(cam, (0.08, -1.74, 1.48), (1.54, 0.02, 0.42))
    _render_to(scene, FRAMES_DIR / "macro_04_actuators_deck.png")
    print("[RHF Phase 2] Rendered macro_04_actuators_deck.png (twin actuators, inboard braided hoses, wipers, PAF)")
    m4_entry = {
        "file": "macro_04_actuators_deck.png",
        "title": "4. TWIN ACTUATORS, HOSES, WIPERS & PAF (60°)",
        "sub": f"L={act60.length*1000:.0f}mm | ENG {act60.rod_engagement_ratio*100:.1f}% | BRAIDED 316L + EPDM",
    }
    if len(manifest["macro_panels"]) >= 4:
        manifest["macro_panels"][3] = m4_entry
    else:
        manifest["macro_panels"].append(m4_entry)

    # ------------------------------------------------------------------
    # 3. 24-Frame PBR Ping-Pong GIF (0 -> 90 -> 0 deg in StarshipTPS on real ReStock 3.75m tank!)
    # ------------------------------------------------------------------
    coll_gif_tank = bpy.data.collections.new("GifRealReStockTank")
    scene.collection.children.link(coll_gif_tank)
    gif_tank_holder, gif_tank_objs = _import_restock_375_tank(coll_gif_tank, "GifReStock")
    _, tz_max, _ = _world_z_bounds(gif_tank_objs)
    gif_tank_holder.location = Vector((0.0, 0.0, -tz_max))

    _configure_cycles(scene, samples=24, width=680, height=460, exposure=-0.55)
    macro_key.hide_render = True
    macro_key.hide_viewport = True
    macro_rim.hide_render = True
    macro_rim.hide_viewport = True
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
        show_ref_tank=False,
    )
    cam.data.sensor_fit = "HORIZONTAL"
    cam.data.lens = 42.0
    _aim_object(cam, (3.2, -23.8, 5.1), (0.0, 0.0, 2.75))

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
    print(f"[RHF Phase 2] Rendered {len(GIF_FORWARD_ANGLES)} PBR GIF forward frames on real ReStock 3.75m tank")

    if skip_fleet:
        manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
        elapsed = time.monotonic() - t0
        print(f"[RHF Phase 2.5] Polish renders complete in {elapsed:.1f}s -> {manifest_path}")
        return 0

    # ------------------------------------------------------------------
    # PART B: Real Imported KSP Stock Tank & Fleet Comparison (p2_03_ksp_stock_comparison.png)
    # ------------------------------------------------------------------
    _clear_scene_keep_addons()
    _TEX_CACHE.clear()
    scene = bpy.context.scene
    studio = _setup_studio(scene)
    cam = studio["camera"]
    ground = studio["ground"]
    macro_key = studio["macro_key"]
    macro_rim = studio["macro_rim"]

    # Wide studio lighting calibrated for the 24 m x 13.5 m 4-stack fleet showcase
    _aim_object(studio["key"], (16.0, -28.0, 22.0), (0.0, 0.0, 5.2))
    studio["key"].data.energy = 52000.0
    studio["key"].data.size = 20.0
    studio["key"].data.size_y = 12.0

    _aim_object(studio["fill"], (-20.0, -24.0, 13.0), (0.0, 0.0, 4.8))
    studio["fill"].data.energy = 26000.0
    studio["fill"].data.size = 22.0
    studio["fill"].data.size_y = 12.0

    _aim_object(studio["rim"], (-4.0, 24.0, 19.0), (0.0, 0.0, 5.6))
    studio["rim"].data.energy = 38000.0
    studio["rim"].data.size = 26.0
    studio["rim"].data.size_y = 9.0

    coll_fleet = bpy.data.collections.new("KSPFleetComparison")
    scene.collection.children.link(coll_fleet)

    stack_specs: list[dict[str, Any]] = [
        {
            "x": -10.20,
            "finish": "StarshipTPS",
            "angle": 0.0,
            "tank_kind": "restock",
            "alr_dark": False,
            "caption": "STARSHIP TPS (0°) + ReStock S3-7200 + ALR-37",
        },
        {
            "x": -3.40,
            "finish": "ReStockWhite",
            "angle": 0.0,
            "tank_kind": "restock",
            "alr_dark": False,
            "caption": "RESTOCK WHITE (0°) + ReStock S3-7200 + ALR-37",
        },
        {
            "x": +3.40,
            "finish": "DarkThermal",
            "angle": 25.0,
            "tank_kind": "cryo_white",
            "alr_dark": True,
            "caption": "DARK THERMAL (25°) + CryoTanks White + ALR-37 Dark",
        },
        {
            "x": +10.20,
            "finish": "BareStainless",
            "angle": 0.0,
            "tank_kind": "cryo_foil",
            "alr_dark": False,
            "caption": "BARE STAINLESS (0°) + CryoTanks Foil + ALR-37",
        },
    ]

    # Build all 4 full stacks, resting every ALR-37 footpad flush on studio ground Z = 0.0!
    seam_z_by_idx: list[float] = []
    for idx, sp in enumerate(stack_specs):
        x_pos = float(sp["x"])
        tag = f"Stack{idx}_{sp['finish']}"

        # 1. Import real ALR-37 'Intrepid' (4-Leg deployed at 45 deg nominal stance)
        alr_h, alr_objs = _import_alr37_ring(
            coll_fleet, f"{tag}_ALR", dark_thermal=bool(sp["alr_dark"]), deploy_frac=0.70
        )
        alr_min_z, _, _ = _world_z_bounds(alr_objs)
        # Shift ALR so deployed footpads touch Z = 0.000 cleanly!
        z_alr_origin = -alr_min_z
        alr_h.location = Vector((x_pos, 0.0, z_alr_origin))
        # ALR-37 node_stack_top sits at +0.025 m above ALR origin (wrap-lugs hug tank above!)
        z_tank_bottom = z_alr_origin + 0.025

        # 2. Import real 3.75 m KSP tank (ReStock S3-7200 or CryoTanks hydrogen-375-2)
        if sp["tank_kind"] == "restock":
            t_h, t_objs = _import_restock_375_tank(coll_fleet, f"{tag}_ReStock")
        elif sp["tank_kind"] == "cryo_white":
            t_h, t_objs = _import_cryo_375_tank(coll_fleet, f"{tag}_CryoWhite", variant="White")
        else:
            t_h, t_objs = _import_cryo_375_tank(coll_fleet, f"{tag}_CryoFoil", variant="Foil")

        t_min_z, t_max_z, t_max_r = _world_z_bounds(t_objs)
        z_tank_origin = z_tank_bottom - t_min_z
        t_h.location = Vector((x_pos, 0.0, z_tank_origin))
        z_rhf_base = z_tank_origin + t_max_z
        seam_z_by_idx.append(z_rhf_base)
        print(
            f"[RHF Phase 2] Stack {idx} ({sp['finish']} / {sp['tank_kind']}): "
            f"ALR_z={z_alr_origin:.3f}m, tank_R={t_max_r:.3f}m, tank_H={t_max_z - t_min_z:.3f}m, "
            f"RHF_base_z={z_rhf_base:.3f}m"
        )

        # 3. Build RHF-37 'Saltie' Medium 2.0D bolted flush at exact Z = z_rhf_base!
        rhf_info = build_rhf_scene(
            p,
            clear_scene=False,
            build_all_heights=False,
            deck_truss_diameters=(1.875,),
            deck_rail_diameters=(),
            keyframe_animation=False,
            use_pbr=True,
            finish=sp["finish"],
            name_prefix=f"{tag}_",
        )
        rhf_root: bpy.types.Object = rhf_info["root"]  # type: ignore[assignment]
        rhf_root.location = Vector((x_pos, 0.0, z_rhf_base))
        set_rhf_angle(rhf_info, float(sp["angle"]))
        set_rhf_variant(
            rhf_info,
            height_key="Medium",
            deck_key="TrussPedestal_1875",
            show_leaves=True,
            show_actuators=(float(sp["angle"]) > 0.1),
            show_ref_tank=False,
        )

    ground.hide_render = False
    ground.hide_viewport = False
    ground.location = Vector((0.0, 0.0, -0.040))

    # Hero 4-Stack Fleet Lineup Render (2080x880 @ 48 spp — clean margin around deployed ALR-37 pads & 25 deg tips!)
    _configure_cycles(scene, samples=48, width=2080, height=880, exposure=-0.55)
    cam.data.sensor_fit = "HORIZONTAL"
    cam.data.lens = 46.0
    _aim_object(cam, (0.0, -47.5, 6.7), (0.0, 0.0, 6.15))
    _render_to(scene, FRAMES_DIR / "ksp_comp_01_fleet.png")
    print("[RHF Phase 2] Rendered ksp_comp_01_fleet.png (4 full stacks on real ReStock/CryoTanks/ALR-37)")

    # Bottom-Left Seam Verification Macro: RHF-37 StarshipTPS & ReStockWhite bolted onto real ReStock S3-7200!
    _configure_cycles(scene, samples=56, width=1040, height=520, exposure=-0.55)
    z_seam_l = 0.5 * (seam_z_by_idx[0] + seam_z_by_idx[1])
    cam.data.lens = 48.0
    _aim_object(cam, (-6.2, -16.8, z_seam_l + 0.45), (-6.8, 0.0, z_seam_l - 0.15))
    _render_to(scene, FRAMES_DIR / "ksp_comp_02_restock_seam.png")
    print("[RHF Phase 2] Rendered ksp_comp_02_restock_seam.png (flush seam on real ReStock S3-7200)")

    # Bottom-Right Seam Verification Macro: RHF-37 DarkThermal & BareStainless on real CryoTanks + ALR-37!
    z_seam_r = 0.5 * (seam_z_by_idx[2] + seam_z_by_idx[3])
    cam.data.lens = 48.0
    _aim_object(cam, (+7.4, -16.8, z_seam_r + 0.45), (+6.8, 0.0, z_seam_r - 0.15))
    _render_to(scene, FRAMES_DIR / "ksp_comp_03_cryo_seam.png")
    print("[RHF Phase 2] Rendered ksp_comp_03_cryo_seam.png (flush seam on real CryoTanks H2-375-2)")

    manifest["ksp_comparison"] = {
        "fleet_file": "ksp_comp_01_fleet.png",
        "restock_seam_file": "ksp_comp_02_restock_seam.png",
        "cryo_seam_file": "ksp_comp_03_cryo_seam.png",
        "captions": [sp["caption"] for sp in stack_specs],
    }

    manifest_path = FRAMES_DIR / "manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    elapsed = time.monotonic() - t0
    print(f"[RHF Phase 2] All renders complete in {elapsed:.1f}s -> {manifest_path}")
    return 0


def _probe_mu_assets() -> int:
    """Fast 3-second diagnostic verifying imported object trees, textures, UV bounds & anim ranges."""
    _ensure_io_object_mu()
    from io_object_mu.mu import Mu  # type: ignore[import-not-found]
    for name, mp in (("ReStock", RESTOCK_TANK_MU), ("Cryo", CRYO_TANK_MU), ("ALR37", ALR37_MU)):
        mu = Mu()
        mu.read(str(mp))
        tex_names = [t.name for t in getattr(mu, "textures", [])]
        mat_info = []
        for m in getattr(mu, "materials", []):
            props = {k: getattr(v, "index", v) for k, v in getattr(m, "textures", {}).items()}
            mat_info.append((m.name, props))
        print(f"[MU {name}] textures={tex_names} materials={mat_info}")
        # Print which mesh uses which material index + UV V range
        def _walk_mu(o: Any) -> None:
            sm = getattr(o, "shared_mesh", None)
            rend = getattr(o, "renderer", None)
            if sm is not None and rend is not None and sm.uvs:
                vs = [uv[1] for uv in sm.uvs]
                us = [uv[0] for uv in sm.uvs]
                print(
                    f"  mesh={o.transform.name} mats={getattr(rend, 'materials', [])} "
                    f"U=[{min(us):.2f},{max(us):.2f}] V=[{min(vs):.2f},{max(vs):.2f}]"
                )
            for ch in o.children:
                _walk_mu(ch)
        _walk_mu(mu.obj)
    # Also test Blender's DDS pixel row-0 vs row-H-1 colors for ReStock & CryoTanks!
    for label, pth in (
        ("restock-fueltank-375-2.dds", RESTOCK_TANK_MU.parent / "restock-fueltank-375-2.dds"),
        ("hydrogen-375-2.dds", CRYO_TANK_MU.parent / "hydrogen-375-2.dds"),
        ("hydrogen-375-1.dds", CRYO_TANK_MU.parent / "hydrogen-375-1.dds"),
    ):
        if pth.is_file():
            img = bpy.data.images.load(str(pth), check_existing=False)
            w, h = img.size
            arr = np.array(img.pixels[:], dtype=np.float32).reshape((h, w, 4))
            bpy.data.images.remove(img)
            # Sample 4 vertical bands (row 0 = Blender bottom V=0, row H-1 = Blender top V=1)
            q = h // 4
            bands = [arr[i * q : (i + 1) * q, :, :3].mean(axis=(0, 1)).round(2).tolist() for i in range(4)]
            print(f"[DDS {label}] {w}x{h} bands(V=0..1)={bands}")
    return 0


if __name__ == "__main__":
    extra_args = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
    if "--probe-mu" in extra_args:
        raise SystemExit(_probe_mu_assets())
    raise SystemExit(
        main(
            fast_refresh="--fast-refresh" in extra_args,
            skip_fleet=("--phase25" in extra_args or "--skip-fleet" in extra_args),
        )
    )
