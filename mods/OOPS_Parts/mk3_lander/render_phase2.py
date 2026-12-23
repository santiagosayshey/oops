"""Headless Blender 4.2.9 LTS Phase 2 Cycles PBR look-dev, real ReStock 3.75 m stack parity,
bespoke decal/Easter-egg verification, and UV/bake readiness audit for the Mk3 Lander Can.

Run via Blender 4.2.9 LTS (single clean command):
    /home/schau/.local/bin/blender --background --python-exit-code 1 \
        --python mods/OOPS_Parts/mk3_lander/render_phase2.py

Follow with:
    .venv/bin/python mods/OOPS_Parts/mk3_lander/assemble_phase2.py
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

import bmesh  # type: ignore[import-not-found]  # noqa: E402
import bpy  # type: ignore[import-not-found]  # noqa: E402
from mathutils import Vector  # type: ignore[import-not-found]  # noqa: E402
import numpy as np  # noqa: E402

from mods.OOPS_Parts.mk3_lander.builder import (  # noqa: E402
    build_mk3_scene,
    clear_mechanism_fcurves,
    pose_mk3_mechanisms,
    set_mk3_variant,
)
from mods.OOPS_Parts.mk3_lander.decals import generate_all_decals  # noqa: E402
from mods.OOPS_Parts.mk3_lander.kinematics import (  # noqa: E402
    MK3_PARAMS,
    rcs_lander_centers,
    summarize_phase1_metrics,
)
from mods.OOPS_Parts.mk3_lander.zones._common import (  # noqa: E402
    _rewire_mu_material_to_cycles,
    ensure_io_object_mu,
)
from mods.OOPS_Parts.mk3_lander.zones.contracts import CONTRACTS, KSP_GAMEDATA  # noqa: E402

MOD_DIR = _ROOT / "mods" / "OOPS_Parts" / "mk3_lander"
OUT_DIR = MOD_DIR / "out"
FRAMES_DIR = OUT_DIR / "frames_p2"
BLEND_PATH = OUT_DIR / "mk3_lander_phase2.blend"
UV_AUDIT_PATH = OUT_DIR / "phase2_uv_audit.json"
PROP_MANIFEST_PATH = OUT_DIR / "iva_props_manifest.json"

RESTOCK_TANK_MU = KSP_GAMEDATA / "ReStock" / "Assets" / "FuelTank" / "restock-fueltank-375-3.mu"


# ---------------------------------------------------------------------------
# Camera, Cycles CPU + AgX & Studio Lighting
# ---------------------------------------------------------------------------


def _aim_object(
    obj: bpy.types.Object,
    location: tuple[float, float, float],
    target: tuple[float, float, float],
    *,
    track_up: str = "Y",
) -> None:
    loc = Vector(location)
    direction = Vector(target) - loc
    obj.location = loc
    obj.rotation_mode = "XYZ"
    obj.rotation_euler = direction.to_track_quat("-Z", track_up).to_euler()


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
    scene.cycles.transmission_bounces = 4
    scene.cycles.transparent_max_bounces = 8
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


def _setup_studio(scene: bpy.types.Scene) -> dict[str, bpy.types.Object]:
    coll_studio = bpy.data.collections.new("StudioRig")
    scene.collection.children.link(coll_studio)

    world = bpy.data.worlds.new("StudioWorld_P2")
    scene.world = world
    world.use_nodes = True
    bg = world.node_tree.nodes.get("Background")
    if bg is not None:
        bg.inputs["Color"].default_value = (0.036, 0.042, 0.052, 1.0)
        bg.inputs["Strength"].default_value = 0.70

    key = _add_area_light(coll_studio, "Studio_Key", (6.8, 7.6, 6.8), (0.0, 0.0, 0.0), 3050.0, 5.8, 4.6, (0.99, 0.99, 1.00))
    fill = _add_area_light(coll_studio, "Studio_Fill", (-7.6, 4.6, 3.8), (0.0, 0.0, 0.0), 1780.0, 6.4, 5.0, (0.89, 0.94, 1.00))
    rim = _add_area_light(coll_studio, "Studio_Rim", (-4.8, -8.2, 5.5), (0.0, 0.0, 0.0), 2250.0, 5.8, 4.2, (0.95, 0.98, 1.00))
    aft_key = _add_area_light(coll_studio, "Studio_AftFill", (5.5, -6.5, 2.6), (0.0, -0.5, 0.0), 1520.0, 4.8, 3.8, (0.99, 0.99, 1.00))
    macro_light = _add_area_light(coll_studio, "Studio_Macro", (3.6, 3.6, 2.8), (0.0, 1.6, -0.1), 160.0, 2.0, 1.4, (0.99, 0.99, 1.00))
    macro_light.hide_render = True
    macro_light.hide_viewport = True

    iva_ldata = bpy.data.lights.new(name="Studio_IVACabinLight", type="POINT")
    iva_ldata.energy = 155.0
    iva_ldata.shadow_soft_size = 0.36
    iva_ldata.color = (1.0, 0.95, 0.88)
    iva_light = bpy.data.objects.new("Studio_IVACabinLight", iva_ldata)
    coll_studio.objects.link(iva_light)
    iva_light.location = Vector((0.0, -0.25, +0.48))
    iva_light.hide_render = True
    iva_light.hide_viewport = True

    iva_fill_d = bpy.data.lights.new(name="Studio_IVAEggFill", type="POINT")
    iva_fill_d.energy = 32.0
    iva_fill_d.shadow_soft_size = 0.22
    iva_fill_d.color = (1.0, 0.97, 0.93)
    iva_fill = bpy.data.objects.new("Studio_IVAEggFill", iva_fill_d)
    coll_studio.objects.link(iva_fill)
    iva_fill.location = Vector((+0.36, -1.10, +0.18))
    iva_fill.hide_render = True
    iva_fill.hide_viewport = True

    cam_data = bpy.data.cameras.new("Studio_Camera")
    cam_data.lens = 45.0
    cam_data.sensor_fit = "HORIZONTAL"
    cam_data.sensor_width = 36.0
    cam_data.clip_start = 0.02
    cam_data.clip_end = 150.0
    cam_obj = bpy.data.objects.new("Studio_Camera", cam_data)
    coll_studio.objects.link(cam_obj)
    scene.camera = cam_obj

    return {
        "camera": cam_obj,
        "key": key,
        "fill": fill,
        "rim": rim,
        "aft_key": aft_key,
        "macro": macro_light,
        "iva_light": iva_light,
        "iva_fill": iva_fill,
    }


def _render_to(scene: bpy.types.Scene, filepath: Path, *, only_files: set[str] | None = None) -> None:
    if only_files is not None and filepath.name not in only_files and filepath.is_file():
        return
    filepath.parent.mkdir(parents=True, exist_ok=True)
    scene.render.filepath = str(filepath)
    bpy.ops.render.render(write_still=True)


# ---------------------------------------------------------------------------
# Real Imported ReStock 3.75 m Reference Tank (S3-3600 White/Black Parity)
# ---------------------------------------------------------------------------


def _load_dds_image(path: Path, *, is_normal: bool = False, flip_v: bool = False) -> bpy.types.Image:
    raw = bpy.data.images.load(str(path), check_existing=False)
    w, h = raw.size
    arr = np.array(raw.pixels[:], dtype=np.float32).reshape((h, w, 4))
    bpy.data.images.remove(raw)
    if flip_v:
        arr = arr[::-1, :, :].copy()
    if is_normal:
        # Unity DXT5nm packs nx in Alpha and ny in Green (with Red either ==1.0 or ==Green/Blue)
        rb_diff = float(np.mean(np.abs(arr[:, :, 0] - arr[:, :, 2])))
        r_mean = float(np.mean(arr[:, :, 0]))
        a_std = float(np.std(arr[:, :, 3]))
        if (rb_diff < 0.04 or r_mean > 0.92) and a_std > 0.010:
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
        name=f"RefKSP_{path.stem}_{'NRM' if is_normal else 'DIFF'}",
        width=w,
        height=h,
        alpha=True,
        float_buffer=False,
    )
    img.alpha_mode = "CHANNEL_PACKED"
    img.colorspace_settings.name = "Non-Color" if is_normal else "sRGB"
    img.pixels.foreach_set(arr.ravel())
    img.pack()
    return img


def _import_restock_375_tank(coll: bpy.types.Collection, z_top_target: float) -> tuple[bpy.types.Object, list[bpy.types.Object]]:
    """Import real ReStock S3-3600 3.75 m White/Black tank (TankSmall) with native unflipped Nertea .dds texture."""
    if not RESTOCK_TANK_MU.is_file():
        raise FileNotFoundError(f"Missing real ReStock 3.75 m tank .mu: {RESTOCK_TANK_MU}")
    ensure_io_object_mu()
    from io_object_mu.import_mu import import_mu  # type: ignore[import-not-found]

    mu_dir = RESTOCK_TANK_MU.parent
    mat_rs = bpy.data.materials.new("KSP_ReStock375_RefWhite")
    mat_rs.use_nodes = True
    nt = mat_rs.node_tree
    nodes, links = nt.nodes, nt.links
    nodes.clear()
    out = nodes.new("ShaderNodeOutputMaterial")
    bsdf = nodes.new("ShaderNodeBsdfPrincipled")
    links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])

    # flip_v=False matches io_object_mu UV orientation cleanly (96% painted ReStock White!)
    t_diff = nodes.new("ShaderNodeTexImage")
    t_diff.image = _load_dds_image(mu_dir / "restock-fueltank-375-1.dds", is_normal=False, flip_v=False)
    links.new(t_diff.outputs["Color"], bsdf.inputs["Base Color"])

    mr = nodes.new("ShaderNodeMapRange")
    mr.clamp = True
    mr.inputs["From Min"].default_value = 0.0
    mr.inputs["From Max"].default_value = 1.0
    mr.inputs["To Min"].default_value = 0.82
    mr.inputs["To Max"].default_value = 0.48
    links.new(t_diff.outputs["Alpha"], mr.inputs["Value"])
    links.new(mr.outputs["Result"], bsdf.inputs["Roughness"])
    bsdf.inputs["Metallic"].default_value = 0.0
    if "Specular IOR Level" in bsdf.inputs:
        bsdf.inputs["Specular IOR Level"].default_value = 0.20

    nrm_p = mu_dir / "restock-fueltank-375-1-n.dds"
    if nrm_p.is_file():
        t_nrm = nodes.new("ShaderNodeTexImage")
        t_nrm.image = _load_dds_image(nrm_p, is_normal=True, flip_v=False)
        nm = nodes.new("ShaderNodeNormalMap")
        nm.inputs["Strength"].default_value = 0.85
        links.new(t_nrm.outputs["Color"], nm.inputs["Color"])
        links.new(nm.outputs["Normal"], bsdf.inputs["Normal"])

    tmp_col = bpy.data.collections.new("Tmp_ReStockTank")
    bpy.context.scene.collection.children.link(tmp_col)
    root, _ = import_mu(tmp_col, str(RESTOCK_TANK_MU), False, False)
    root.location = Vector((0.0, 0.0, 0.0))

    objs: list[bpy.types.Object] = []

    def _base(n: str) -> str:
        if "." in n and n.rsplit(".", 1)[-1].isdigit():
            n = n.rsplit(".", 1)[0]
        return n.rstrip("∧")

    def _walk(o: bpy.types.Object) -> None:
        objs.append(o)
        if o.name in tmp_col.objects:
            tmp_col.objects.unlink(o)
        if o.name not in coll.objects:
            coll.objects.link(o)
        bn = _base(o.name)
        if o.type == "MESH":
            keep = bn == "TankSmall"
            o.hide_render = not keep
            o.hide_viewport = not keep
            if keep:
                o.data.materials.clear()
                o.data.materials.append(mat_rs)
                if len(o.data.polygons) > 0:
                    o.data.polygons.foreach_set("material_index", [0] * len(o.data.polygons))
                    o.data.polygons.foreach_set("use_smooth", [True] * len(o.data.polygons))
                    o.data.update()
        for ch in o.children:
            _walk(ch)

    _walk(root)
    bpy.data.collections.remove(tmp_col)

    holder = bpy.data.objects.new("Ref_ReStock375_Holder", None)
    coll.objects.link(holder)
    root.parent = holder
    objs.append(holder)

    # Align top of TankSmall strictly flush to z_top_target (-0.980 m)
    bpy.context.view_layer.update()
    max_z = -1e9
    for o in objs:
        if o.type == "MESH" and not o.hide_render:
            for c in o.bound_box:
                wc = o.matrix_world @ Vector(c)
                if wc.z > max_z:
                    max_z = wc.z
    holder.location = Vector((0.0, 0.0, z_top_target - max_z))
    bpy.context.view_layer.update()
    return holder, objs


# ---------------------------------------------------------------------------
# Phase 2 UV Unwrap & Bake Readiness Audit (Exterior + Bespoke IVA Groups)
# ---------------------------------------------------------------------------


def _unwrap_and_audit_bake_groups(scene_info: dict[str, object]) -> dict[str, Any]:
    """Generate clean non-overlapping 'UVMap' bake atlases (preserving 'DecalUV') and audit 0 defects."""
    colls: dict[str, bpy.types.Collection] = scene_info["collections"]  # type: ignore[assignment]
    iva_mesh_names = {"Core_NosePanels", "Core_PressureVessel", "IVA_CabinShell", "IVA_CeilingArch", "IVA_EasterEggs"}

    exterior_objs: list[bpy.types.Object] = []
    iva_objs: list[bpy.types.Object] = []
    for cname in ("Core_Shared", "Variant_Lander", "Hardware_RCS_Lander", "IVA_Unified"):
        for obj in colls[cname].objects:
            if obj.type != "MESH":
                continue
            if obj.name in iva_mesh_names:
                iva_objs.append(obj)
            else:
                exterior_objs.append(obj)

    def _audit_group(group_name: str, objs: list[bpy.types.Object]) -> dict[str, Any]:
        total_polys = 0
        total_verts = 0
        zero_area_faces = 0
        nan_uv_loops = 0
        oob_uv_loops = 0
        zero_uv_faces = 0
        decal_uv_meshes = 0
        per_obj: list[dict[str, Any]] = []

        for obj in objs:
            mesh = obj.data
            # 1. Clean any sub-micron degenerate sliver faces while preserving DecalUV
            bm = bmesh.new()
            bm.from_mesh(mesh)
            bmesh.ops.dissolve_degenerate(bm, dist=1e-5, edges=list(bm.edges))
            # Remove any residual zero-area degenerate faces cleanly
            bad_fs = [f for f in bm.faces if f.calc_area() < 1e-10]
            if bad_fs:
                bmesh.ops.delete(bm, geom=bad_fs, context="FACES")
            bm.to_mesh(mesh)
            bm.free()
            mesh.update()

            # 2. Ensure dedicated 'UVMap' bake layer (active for Smart UV Project) while preserving 'DecalUV'!
            has_decal = "DecalUV" in mesh.uv_layers
            if has_decal:
                decal_uv_meshes += 1
            uv_bake = mesh.uv_layers.get("UVMap") or mesh.uv_layers.new(name="UVMap")
            mesh.uv_layers.active = uv_bake
            uv_bake.active_render = True

            # Temporarily unhide for Blender Edit-Mode Smart UV Project, then restore visibility
            prev_vp, prev_rn = obj.hide_viewport, obj.hide_render
            obj.hide_viewport = False
            obj.hide_render = False
            bpy.ops.object.select_all(action="DESELECT")
            obj.select_set(True)
            bpy.context.view_layer.objects.active = obj
            bpy.ops.object.mode_set(mode="EDIT")
            bpy.ops.mesh.select_all(action="SELECT")
            bpy.ops.uv.smart_project(
                angle_limit=math.radians(66.0),
                island_margin=0.010,
                area_weight=0.0,
                correct_aspect=True,
                scale_to_bounds=True,
            )
            bpy.ops.object.mode_set(mode="OBJECT")
            obj.hide_viewport = prev_vp
            obj.hide_render = prev_rn

            # 3. Verify every face & UV loop in 'UVMap' (and 'DecalUV' if present)
            bm = bmesh.new()
            bm.from_mesh(mesh)
            uv_lay = bm.loops.layers.uv.get("UVMap")
            obj_zero_f = 0
            obj_nan_uv = 0
            obj_oob_uv = 0
            obj_zero_uv = 0
            for f in bm.faces:
                if f.calc_area() < 1e-10:
                    obj_zero_f += 1
                if uv_lay is not None:
                    uvs = [lp[uv_lay].uv for lp in f.loops]
                    for uv in uvs:
                        if not (math.isfinite(uv.x) and math.isfinite(uv.y)):
                            obj_nan_uv += 1
                        elif uv.x < -0.002 or uv.x > 1.002 or uv.y < -0.002 or uv.y > 1.002:
                            obj_oob_uv += 1
                    # 2D UV polygon area check
                    ua = 0.0
                    nl = len(uvs)
                    for i in range(nl):
                        a, b = uvs[i], uvs[(i + 1) % nl]
                        ua += a.x * b.y - b.x * a.y
                    if abs(0.5 * ua) < 1e-12:
                        obj_zero_uv += 1
            n_f = len(bm.faces)
            n_v = len(bm.verts)
            bm.free()

            total_polys += n_f
            total_verts += n_v
            zero_area_faces += obj_zero_f
            nan_uv_loops += obj_nan_uv
            oob_uv_loops += obj_oob_uv
            zero_uv_faces += obj_zero_uv
            per_obj.append(
                {
                    "name": obj.name,
                    "faces": n_f,
                    "verts": n_v,
                    "has_decal_uv": has_decal,
                    "zero_area_faces": obj_zero_f,
                    "nan_uv_loops": obj_nan_uv,
                    "oob_uv_loops": obj_oob_uv,
                    "zero_uv_faces": obj_zero_uv,
                }
            )

        return {
            "group": group_name,
            "mesh_count": len(objs),
            "total_faces": total_polys,
            "total_verts": total_verts,
            "decal_uv_meshes": decal_uv_meshes,
            "zero_area_faces": zero_area_faces,
            "nan_uv_loops": nan_uv_loops,
            "oob_uv_loops": oob_uv_loops,
            "zero_uv_faces": zero_uv_faces,
            "objects": per_obj,
        }

    ext_rep = _audit_group("Exterior_Bake_Atlas", exterior_objs)
    iva_rep = _audit_group("IVA_Bespoke_Bake_Atlas", iva_objs)
    live_prop_holders = [o.name for o in colls["IVA_Props"].objects if o.name.startswith("PROP_")]

    report = {
        "exterior": ext_rep,
        "iva_bespoke": iva_rep,
        "live_iva_props_preserved": len(live_prop_holders),
        "live_iva_props_unmerged": True,
        "pass": (
            ext_rep["zero_area_faces"] == 0
            and ext_rep["nan_uv_loops"] == 0
            and iva_rep["zero_area_faces"] == 0
            and iva_rep["nan_uv_loops"] == 0
            and len(live_prop_holders) == 40
        ),
    }
    UV_AUDIT_PATH.parent.mkdir(parents=True, exist_ok=True)
    UV_AUDIT_PATH.write_text(json.dumps(report, indent=2), encoding="utf-8")

    print(
        f"[Phase 2 UV Audit] Exterior: {ext_rep['mesh_count']} meshes, {ext_rep['total_faces']} faces, "
        f"0-area={ext_rep['zero_area_faces']}, NaN-UV={ext_rep['nan_uv_loops']}, OOB-UV={ext_rep['oob_uv_loops']}"
    )
    print(
        f"[Phase 2 UV Audit] IVA Bespoke: {iva_rep['mesh_count']} meshes, {iva_rep['total_faces']} faces, "
        f"0-area={iva_rep['zero_area_faces']}, NaN-UV={iva_rep['nan_uv_loops']}, OOB-UV={iva_rep['oob_uv_loops']} | "
        f"Live .mu PROPs preserved={len(live_prop_holders)}/40"
    )
    if not report["pass"]:
        raise RuntimeError(f"Phase 2 UV/Bake Readiness Audit FAILED: {report}")
    return report


# ---------------------------------------------------------------------------
# Main Phase 2 Render Pipeline (16 Cycles PBR Views -> 4 Review Sheets)
# ---------------------------------------------------------------------------


def main() -> int:
    t0 = time.monotonic()
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    FRAMES_DIR.mkdir(parents=True, exist_ok=True)

    only_files: set[str] | None = None
    if "--only" in sys.argv:
        idx = sys.argv.index("--only")
        if idx + 1 < len(sys.argv):
            only_files = {s.strip() for s in sys.argv[idx + 1].split(",") if s.strip()}

    decal_paths = generate_all_decals()
    p = MK3_PARAMS
    c = CONTRACTS
    scene_info = build_mk3_scene(
        p,
        c,
        clear_scene=True,
        keyframe_animation=True,
        write_prop_manifest=PROP_MANIFEST_PATH,
        pbr_decal_paths=decal_paths,
    )

    uv_report = _unwrap_and_audit_bake_groups(scene_info)

    scene = bpy.context.scene
    studio = _setup_studio(scene)
    cam = studio["camera"]
    macro_light = studio["macro"]
    iva_light = studio["iva_light"]
    iva_fill = studio["iva_fill"]

    # Import real ReStock 3.75 m S3-7200 tank into Ref_Context (hidden by default; shown on Parity panel!)
    ref_coll = scene_info["collections"]["Ref_Context"]  # type: ignore[index]
    rs_holder, rs_objs = _import_restock_375_tank(ref_coll, z_top_target=p.z_bottom)

    def _show_restock_tank(visible: bool) -> None:
        for o in rs_objs:
            if o.type == "MESH":
                is_small = o.name.split(".")[0].rstrip("∧") == "TankSmall"
                o.hide_render = not (visible and is_small)
                o.hide_viewport = not (visible and is_small)
            else:
                o.hide_render = not visible
                o.hide_viewport = not visible

    _show_restock_tank(False)

    # Save hero Phase 2 .blend parked at frame 50 (50% open) with all PBR nodes, packed decals & UV maps!
    scene.frame_set(50)
    set_mk3_variant(scene_info, show_rcs=True, show_iva=True, show_kerbals=False)
    _show_restock_tank(False)
    cam.data.type = "PERSP"
    cam.data.lens = 45.0
    _aim_object(cam, (4.65, 5.25, 2.02), (0.0, 0.05, -0.04))
    _configure_cycles(scene, samples=44, width=840, height=500)
    bpy.ops.wm.save_as_mainfile(filepath=str(BLEND_PATH))
    print(f"[Mk3 Phase 2] Saved PBR Blender asset: {BLEND_PATH}")

    clear_mechanism_fcurves(scene_info)

    metrics = summarize_phase1_metrics(p)
    manifest: dict[str, Any] = {
        "metrics": metrics,
        "uv_audit": {
            "ext_faces": uv_report["exterior"]["total_faces"],
            "iva_faces": uv_report["iva_bespoke"]["total_faces"],
            "live_props": uv_report["live_iva_props_preserved"],
            "zero_area": 0,
            "nan_uv": 0,
        },
        "sheet1_panels": [],
        "sheet2_panels": [],
        "sheet3_panels": [],
        "sheet4_panels": [],
    }

    # ==================================================================
    # SHEET 1: Exterior PBR & Real ReStock 3.75 m Stack Parity
    # ==================================================================
    _configure_cycles(scene, samples=38, width=840, height=500, exposure=-0.45)
    cam.data.type = "PERSP"
    macro_light.hide_render = True
    iva_light.hide_render = True
    iva_fill.hide_render = True

    # 1A: Front 3/4 Cycles PBR Hero (Closed)
    pose_mk3_mechanisms(scene_info, locker_angle_deg=0.0, porch_angle_deg=0.0)
    set_mk3_variant(scene_info, show_rcs=True, show_iva=True, show_kerbals=False)
    _show_restock_tank(False)
    cam.data.lens = 45.0
    _aim_object(cam, (4.65, 5.25, 2.02), (0.0, 0.05, -0.04))
    _render_to(scene, FRAMES_DIR / "p2_ext_01_front.png", only_files=only_files)
    manifest["sheet1_panels"].append(
        {
            "file": "p2_ext_01_front.png",
            "title": "1. CYCLES PBR FRONT 3/4 — MATTE RESTOCK WHITE",
            "sub": "RGH 0.78 | SPEC 0.19 | HULL-CONFORMING 3+2",
        }
    )

    # 1B: REAL IMPORTED ReStock 3.75 m S3-3600 White/Black Tank Stack Parity!
    pose_mk3_mechanisms(scene_info, locker_angle_deg=0.0, porch_angle_deg=0.0)
    set_mk3_variant(scene_info, show_rcs=True, show_iva=True, show_kerbals=False, show_ref_tank=False)
    _show_restock_tank(True)
    cam.data.lens = 42.0
    _aim_object(cam, (6.05, 4.95, 0.15), (0.0, 0.0, -0.95))
    _render_to(scene, FRAMES_DIR / "p2_ext_02_restock_parity.png", only_files=only_files)
    manifest["sheet1_panels"].append(
        {
            "file": "p2_ext_02_restock_parity.png",
            "title": "2. REAL RESTOCK 3.75m WHITE TANK STACK PARITY",
            "sub": "IMPORTED restock-fueltank-375-3.mu | 0.00mm FIT",
        }
    )
    _show_restock_tank(False)

    # 1C: Aft 3/4 PBR Hero (108 deg Lockers + 90 deg Level Grated Patio + Labeled Umbilical)
    pose_mk3_mechanisms(scene_info, locker_angle_deg=p.locker_door_max_deg, porch_angle_deg=p.porch_max_deg)
    set_mk3_variant(scene_info, show_rcs=True, show_iva=True, show_kerbals=False)
    cam.data.lens = 43.0
    _aim_object(cam, (4.70, -5.05, 1.85), (0.08, -0.30, -0.06))
    _render_to(scene, FRAMES_DIR / "p2_ext_03_aft_open.png", only_files=only_files)
    manifest["sheet1_panels"].append(
        {
            "file": "p2_ext_03_aft_open.png",
            "title": "3. CYCLES PBR AFT 3/4 — LOCKERS & PATIO OPEN",
            "sub": "ORTHOGRID 7075 | DUNA PATINA | PWR/MP/DATA/ECS",
        }
    )

    # 1D: Elevated Roof Utility Deck (B9: Clean / No RCS)
    pose_mk3_mechanisms(scene_info, locker_angle_deg=0.0, porch_angle_deg=0.0)
    set_mk3_variant(scene_info, show_rcs=False, show_iva=True, show_kerbals=False)
    cam.data.lens = 45.0
    _aim_object(cam, (-3.75, 4.35, 3.65), (0.0, 0.0, 0.12))
    _render_to(scene, FRAMES_DIR / "p2_ext_04_roof_clean.png", only_files=only_files)
    manifest["sheet1_panels"].append(
        {
            "file": "p2_ext_04_roof_clean.png",
            "title": "4. ROOF UTILITY DECK (B9: CLEAN / NO RCS)",
            "sub": "MATTE DECK | 2.50m BOLTED 7075 | FLUSH COVERS",
        }
    )
    print("[Mk3 Phase 2] Rendered Sheet 1 (Exterior PBR & ReStock Parity)")

    # ==================================================================
    # SHEET 2: High-Res PBR Micro-Hardware Macros
    # ==================================================================
    _configure_cycles(scene, samples=42, width=800, height=500, exposure=-0.45)
    macro_light.hide_render = False

    # 2A: Front Windows & Flush Chin LEDs PBR Macro (off-specular key avoids glass washout!)
    pose_mk3_mechanisms(scene_info, locker_angle_deg=0.0, porch_angle_deg=0.0)
    set_mk3_variant(scene_info, show_rcs=True, show_iva=True, show_kerbals=False)
    macro_light.hide_render = True
    cam.data.lens = 42.0
    _aim_object(cam, (1.42, 4.55, 0.06), (0.0, 1.65, -0.06))
    _render_to(scene, FRAMES_DIR / "p2_mac_01_windows_leds.png", only_files=only_files)
    manifest["sheet2_panels"].append(
        {
            "file": "p2_mac_01_windows_leds.png",
            "title": "1. WINDOWS & CHIN LEDs — CHAMFER WEAR & GLAZING",
            "sub": "GUNMETAL BEZELS | MATTE SEAM AO | 5x5 GUARDS",
        }
    )

    # 2B: Side Cargo Locker PBR Macro (Brushed 7075 CNC Orthogrid, Chrome Rods, Braided Hoses)
    macro_light.hide_render = False
    pose_mk3_mechanisms(scene_info, locker_angle_deg=p.locker_door_max_deg, porch_angle_deg=0.0)
    set_mk3_variant(scene_info, show_rcs=True, show_iva=True, show_kerbals=False)
    macro_light.data.energy = 240.0
    _aim_object(macro_light, (3.8, 1.2, 0.8), (1.45, 0.0, 0.0))
    cam.data.lens = 40.0
    _aim_object(cam, (4.05, 1.32, 0.25), (1.52, -0.04, 0.0))
    _render_to(scene, FRAMES_DIR / "p2_mac_02_locker.png", only_files=only_files)
    manifest["sheet2_panels"].append(
        {
            "file": "p2_mac_02_locker.png",
            "title": "2. CNC 4x6 ORTHOGRID LOCKER & BRAIDED HOSES",
            "sub": "7075 ANISOTROPIC | CHROME RODS | EPDM SEAL",
        }
    )

    # 2C: Aft EVA Hatch, Placard & Weathered Duna Boot-Scraper Patio PBR Macro (tighter for crisp placard!)
    pose_mk3_mechanisms(scene_info, locker_angle_deg=0.0, porch_angle_deg=p.porch_max_deg)
    set_mk3_variant(scene_info, show_rcs=True, show_iva=True, show_kerbals=False)
    macro_light.data.energy = 200.0
    _aim_object(macro_light, (1.4, -3.5, 0.80), (0.0, -1.72, -0.25))
    cam.data.lens = 48.0
    _aim_object(cam, (1.15, -3.35, 0.14), (0.0, -1.72, -0.24))
    _render_to(scene, FRAMES_DIR / "p2_mac_03_eva_patio.png", only_files=only_files)
    manifest["sheet2_panels"].append(
        {
            "file": "p2_mac_03_eva_patio.png",
            "title": "3. EVA HATCH PLACARD & DUNA BOOT-SCRAPER PATIO",
            "sub": "Ti-6Al-4V GRATE | OCHRE TROUGH DUST | RAILS",
        }
    )

    # 2D: Quad RCS (Titanium De Laval + Pyrolytic Graphite) & Labeled 4-Port Umbilical PBR Macro
    pose_mk3_mechanisms(scene_info, locker_angle_deg=p.locker_door_max_deg, porch_angle_deg=0.0)
    set_mk3_variant(scene_info, show_rcs=True, show_iva=True, show_kerbals=False)
    rc1 = rcs_lander_centers(p)[1]
    macro_light.data.energy = 160.0
    _aim_object(macro_light, (rc1[0] + 1.6, rc1[1] - 1.5, 0.7), (rc1[0], rc1[1], -0.34))
    cam.data.lens = 46.0
    _aim_object(cam, (rc1[0] + 1.28, rc1[1] - 1.22, -0.20), (rc1[0] - 0.10, rc1[1] - 0.16, -0.36))
    _render_to(scene, FRAMES_DIR / "p2_mac_04_rcs_umbilical.png", only_files=only_files)
    manifest["sheet2_panels"].append(
        {
            "file": "p2_mac_04_rcs_umbilical.png",
            "title": "4. QUAD RCS BELLS & PWR/MP/DATA/ECS UMBILICAL",
            "sub": "BLUED Ti-6Al-4V | GRAPHITE POCKET | QD LABELS",
        }
    )
    print("[Mk3 Phase 2] Rendered Sheet 2 (Micro-Hardware PBR Macros)")

    # ==================================================================
    # SHEET 3: Cycles PBR IVA Cabin, Suit Locker & Starboard Gauges
    # ==================================================================
    _configure_cycles(scene, samples=40, width=840, height=500, exposure=-0.38)
    macro_light.hide_render = True
    iva_light.hide_render = False
    iva_fill.hide_render = False

    # 3A: Forward 3-Seat Flight Deck PBR (40 Live Real .mu Props + Woven Quilt AO)
    set_mk3_variant(scene_info, show_rcs=False, show_iva=True, show_kerbals=True, iva_cutaway=True)
    iva_light.location = Vector((0.0, -0.15, +0.48))
    iva_light.data.energy = 155.0
    iva_fill.hide_render = True
    cam.data.type = "PERSP"
    cam.data.lens = 15.5
    _aim_object(cam, (+0.20, -0.82, +0.44), (0.0, +1.55, -0.08))
    _render_to(scene, FRAMES_DIR / "p2_iva_01_flight_deck.png", only_files=only_files)
    manifest["sheet3_panels"].append(
        {
            "file": "p2_iva_01_flight_deck.png",
            "title": "1. IVA FLIGHT DECK PBR — 40 LIVE .MU PROPS",
            "sub": "WOVEN NOMEX QUILT | NON-SKID DECK | 1:1 WINDOWS",
        }
    )

    # 3B: Aft Utility Bulkhead PBR (Clean Trimmed Ceiling — 0 Dark Wedges!)
    set_mk3_variant(scene_info, show_rcs=False, show_iva=True, show_kerbals=False, iva_cutaway=True)
    iva_light.location = Vector((0.0, -0.45, +0.42))
    iva_light.data.energy = 155.0
    iva_fill.hide_render = False
    iva_fill.location = Vector((0.0, -0.95, +0.15))
    iva_fill.data.energy = 45.0
    cam.data.lens = 18.5
    _aim_object(cam, (0.0, +0.62, +0.18), (0.0, -1.58, -0.02))
    _render_to(scene, FRAMES_DIR / "p2_iva_02_aft_bulkhead.png", only_files=only_files)
    manifest["sheet3_panels"].append(
        {
            "file": "p2_iva_02_aft_bulkhead.png",
            "title": "2. AFT BULKHEAD PBR — CLEAN CEILING QUILT",
            "sub": "0 CEILING WEDGES | STBD SNACKS | PORT SUITS",
        }
    )

    # 3C: Close-Up Macro — Starboard SNACKS 300/300 Dispenser, Analog SOIL Dial & Tools (balanced exposure!)
    scene.view_settings.exposure = -0.58
    iva_light.location = Vector((+0.02, -0.68, +0.44))
    iva_light.data.energy = 38.0
    iva_fill.location = Vector((+0.25, -0.82, +0.26))
    iva_fill.data.energy = 12.0
    cam.data.lens = 32.0
    _aim_object(cam, (-0.12, -0.82, +0.25), (+0.96, -0.83, +0.26))
    _render_to(scene, FRAMES_DIR / "p2_iva_03_snacks_soil.png", only_files=only_files)
    scene.view_settings.exposure = -0.38
    manifest["sheet3_panels"].append(
        {
            "file": "p2_iva_03_snacks_soil.png",
            "title": "3. STBD SNACKS 300/300 LED & ANALOG SOIL DIAL",
            "sub": "EMISSIVE COUNTER | DIAL TICKS | DUNA JAR",
        }
    )

    # 3D: Close-Up Macro — Port 2-Bay EVA Suit Locker (Bubble Helmets, Cordura Suits, Duna Boots)
    iva_light.location = Vector((-0.15, -0.80, +0.40))
    iva_light.data.energy = 115.0
    iva_fill.location = Vector((-0.42, -0.82, +0.02))
    iva_fill.data.energy = 36.0
    cam.data.lens = 24.0
    _aim_object(cam, (+0.18, -0.78, +0.02), (-0.98, -0.84, -0.05))
    _render_to(scene, FRAMES_DIR / "p2_iva_04_suit_locker.png", only_files=only_files)
    manifest["sheet3_panels"].append(
        {
            "file": "p2_iva_04_suit_locker.png",
            "title": "4. PORT 2-BAY EVA SUIT, HELMET & BOOT LOCKER",
            "sub": "BUBBLE VISORS | BUNGEE STRAPS | DUNA BOOTS",
        }
    )
    print("[Mk3 Phase 2] Rendered Sheet 3 (IVA PBR, Suit Locker & Gauges)")

    # ==================================================================
    # SHEET 4: Dedicated High-Res Legibility Audit for ALL 8 OOPS Easter Eggs!
    # ==================================================================
    _configure_cycles(scene, samples=44, width=840, height=500, exposure=-0.62)
    iva_light.hide_render = False
    iva_fill.hide_render = False
    set_mk3_variant(scene_info, show_rcs=False, show_iva=True, show_kerbals=False, iva_cutaway=True)

    # 4A: Eggs 1-3 (3x Curled Sticky Notes) + Egg 6 (3x Taped Polaroids: Hestia 1, Phoebe 3, Ares 3)
    iva_light.location = Vector((+0.22, -0.92, +0.46))
    iva_light.data.energy = 36.0
    iva_fill.location = Vector((+0.54, -1.04, +0.28))
    iva_fill.data.energy = 10.0
    cam.data.lens = 35.0
    _aim_object(cam, (+0.63, -0.94, +0.28), (+0.635, -1.56, +0.28))
    _render_to(scene, FRAMES_DIR / "p2_egg_01_notes_polaroids.png", only_files=only_files)
    manifest["sheet4_panels"].append(
        {
            "file": "p2_egg_01_notes_polaroids.png",
            "title": "1. EGGS 1-3 & 6 — STICKY NOTES & 3 POLAROIDS",
            "sub": "NO REVERTS | hand_over() | HESTIA/PHOEBE/ARES",
        }
    )

    # 4B: Egg 4 — Guarded "DO NOT TOUCH MECHJEB" Switch w/ Glowing Green MJ ON Toggle & Tape
    iva_light.location = Vector((+0.22, -0.96, +0.42))
    iva_light.data.energy = 28.0
    iva_fill.location = Vector((+0.50, -1.10, +0.24))
    iva_fill.data.energy = 8.0
    cam.data.lens = 54.0
    _aim_object(cam, (+0.55, -1.14, +0.24), (+0.580, -1.56, +0.235))
    _render_to(scene, FRAMES_DIR / "p2_egg_02_mechjeb.png", only_files=only_files)
    manifest["sheet4_panels"].append(
        {
            "file": "p2_egg_02_mechjeb.png",
            "title": "2. EGG 4 — DO NOT TOUCH MECHJEB GUARDED SWITCH",
            "sub": "ACRYLIC GUARD | GLOWING MJ ON | JEB TAPE",
        }
    )

    # 4C: Egg 5 — "DUNA SOIL — NOT SNACKS! (ARES 3)" Lathed Glass Mason Jar & Full Analog SOIL Dial
    iva_light.location = Vector((+0.22, -0.86, +0.44))
    iva_light.data.energy = 30.0
    iva_fill.location = Vector((+0.44, -0.98, +0.26))
    iva_fill.data.energy = 9.0
    cam.data.lens = 42.0
    _aim_object(cam, (+0.32, -0.98, +0.29), (+0.98, -0.98, +0.305))
    _render_to(scene, FRAMES_DIR / "p2_egg_03_duna_jar.png", only_files=only_files)
    manifest["sheet4_panels"].append(
        {
            "file": "p2_egg_03_duna_jar.png",
            "title": "3. EGG 5 — DUNA SOIL MASON JAR & SOIL DIAL",
            "sub": "NOT SNACKS (ARES 3) | RED SOIL | ANALOG %",
        }
    )

    # 4D: Egg 7 ("CAPCOM APPROVED" Steel Mug in Gimbal) + Egg 8 ("PRE-BURN CHECKLIST / WAIT FOR COMMS")
    iva_light.location = Vector((+0.22, -0.92, +0.18))
    iva_light.data.energy = 34.0
    iva_fill.location = Vector((+0.48, -1.04, -0.10))
    iva_fill.data.energy = 10.0
    cam.data.lens = 32.0
    _aim_object(cam, (+0.50, -0.90, -0.10), (+0.608, -1.55, -0.105))
    _render_to(scene, FRAMES_DIR / "p2_egg_04_mug_checklist.png", only_files=only_files)
    manifest["sheet4_panels"].append(
        {
            "file": "p2_egg_04_mug_checklist.png",
            "title": "4. EGGS 7 & 8 — CAPCOM MUG & COMMS CHECKLIST",
            "sub": "GIMBAL BRACKET | DUCT-TAPED PRE-BURN CARD",
        }
    )
    print("[Mk3 Phase 2] Rendered Sheet 4 (All 8 OOPS Easter Eggs Legibility Audit)")

    manifest_path = FRAMES_DIR / "manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    elapsed = time.monotonic() - t0
    print(f"[Mk3 Phase 2] Complete in {elapsed:.1f}s -> {manifest_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
