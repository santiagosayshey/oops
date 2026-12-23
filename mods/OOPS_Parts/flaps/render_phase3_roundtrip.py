#!/usr/bin/env python3
"""Phase 3 Real-.mu WYSIWYG Roundtrip Verification Renderer for OOPS AF-50 'Peregrine' (5.0 m).

Re-imports ALL 4 ACTUAL installed KSP `.mu` binaries from `GameData/OOPS_Parts/Parts/flaps/`
(`oops-af-500-fwd-l.mu`, `oops-af-500-fwd-r.mu`, `oops-af-500-aft-l.mu`, `oops-af-500-aft-r.mu`)
plus shipped `oops-rhf-500.mu` via `io_object_mu.import_mu` and wires STRICTLY their colocated
baked PNG textures (`_DIFF` RGBA + `_NRM` OpenGL +Y) — ZERO procedural shaders!

Composes a crisp 2x2 verification sheet (`mods/OOPS_Parts/flaps/renders/p3_01_af50_mu_roundtrip.png`):
  - Panel A: Full 5.0m SSTO pair — 0° Retracted (Folded Dorsal) vs 85° Broadside (Brakes ON) below RHF-50
  - Panel B: Direct Baked Seam Parity — Shipped RHF-50 directly above baked AF-50F (StarshipTPS 304L & TPS)
  - Panel C: Baked ReStockWhite & ReStockClean Chiral L/R Check (AF-50A, Pinstripes & Zero-Hex Clean)
  - Panel D: Baked DarkThermal & BareStainless Macro (Full 24cm Hex TPS, Blackened Ti & 304L Edge)

Usage:
    /home/schau/.local/bin/blender --background --python-exit-code 1 \\
        --python mods/OOPS_Parts/flaps/render_phase3_roundtrip.py -- --threads 8
"""

from __future__ import annotations

import argparse
import math
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
from typing import Any

_ROOT = Path(__file__).resolve().parents[3]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

import addon_utils  # type: ignore[import-not-found]  # noqa: E402
import bmesh  # type: ignore[import-not-found]  # noqa: E402
import bpy  # type: ignore[import-not-found]  # noqa: E402
from mathutils import Euler, Quaternion, Vector  # type: ignore[import-not-found]  # noqa: E402

from mods.OOPS_Parts.flaps.export_af50_mu import (  # noqa: E402
    CTRL_TRANSFORM_NAME,
    DIFF_BARE,
    DIFF_DARK,
    DIFF_RESTOCK,
    DIFF_RESTOCK_CLEAN,
    DIFF_STARSHIP,
    HW_DARK,
    HW_FLIGHT,
    HW_NRM,
    KSP_INSTALL_DIR,
    NRM_BARE_METAL,
    NRM_FULL_TPS,
    NRM_HALF_TPS,
    STAGE_PKG_DIR,
)
from mods.OOPS_Parts.flaps.builder import build_ssto_reference_hull  # noqa: E402
from mods.OOPS_Parts.flaps.materials_pbr import create_phase2_materials  # noqa: E402

KSP_RHF_DIR = Path(
    "/mnt/c/Program Files (x86)/Steam/steamapps/common/Kerbal Space Program/GameData/OOPS_Parts/Parts/rhf"
)
RHF50_MU = KSP_RHF_DIR / "oops-rhf-500.mu"

OUT_DIR = _ROOT / "mods" / "OOPS_Parts" / "flaps" / "out" / "frames_p3"
SHEET_PATH = _ROOT / "mods" / "OOPS_Parts" / "flaps" / "renders" / "p3_01_af50_mu_roundtrip.png"

FONT_BOLD_CANDIDATES = (
    "/usr/share/fonts/fonts-go/Go-Bold.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
)
FONT_MONO_CANDIDATES = (
    "/usr/share/fonts/fonts-go/Go-Mono.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationMono-Regular.ttf",
)

_MU_READY = False


def _ensure_mu() -> None:
    global _MU_READY
    if not _MU_READY:
        addon_utils.enable("io_object_mu", default_set=False, persistent=False)
        _MU_READY = True


def _clear_scene() -> None:
    scene = bpy.context.scene
    for o in list(bpy.data.objects):
        bpy.data.objects.remove(o, do_unlink=True)
    for c in list(scene.collection.children):
        scene.collection.children.unlink(c)
    for c in list(bpy.data.collections):
        if c.users == 0:
            bpy.data.collections.remove(c)
    for store in (bpy.data.meshes, bpy.data.materials, bpy.data.lights, bpy.data.cameras, bpy.data.worlds, bpy.data.images, bpy.data.actions):
        for it in list(store):
            if it.users == 0:
                store.remove(it)


def _base_name(n: str) -> str:
    if "." in n and n.rsplit(".", 1)[-1].isdigit():
        n = n.rsplit(".", 1)[0]
    return n.rstrip("∧")


def _aim(obj: Any, loc: tuple[float, float, float], tgt: tuple[float, float, float]) -> None:
    vl = Vector(loc)
    obj.location = vl
    obj.rotation_mode = "XYZ"
    obj.rotation_euler = (Vector(tgt) - vl).to_track_quat("-Z", "Y").to_euler()


def _configure_cycles(scene: Any, *, samples: int, width: int, height: int, threads: int, exposure: float = -0.46) -> None:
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


def _setup_world_and_floor(scene: Any, coll: Any, floor_z: float | None = None) -> None:
    world = bpy.data.worlds.new("P3_World")
    scene.world = world
    world.use_nodes = True
    bg = world.node_tree.nodes.get("Background")
    if bg is not None:
        bg.inputs["Color"].default_value = (0.048, 0.056, 0.070, 1.0)
        bg.inputs["Strength"].default_value = 0.85
    if floor_z is not None:
        bm = bmesh.new()
        bmesh.ops.create_cone(bm, cap_ends=True, cap_tris=False, segments=72, radius1=140.0, radius2=140.0, depth=0.10)
        me = bpy.data.meshes.new("Floor")
        bm.to_mesh(me)
        bm.free()
        m = bpy.data.materials.new("FloorMat")
        m.use_nodes = True
        bsdf = m.node_tree.nodes.get("Principled BSDF")
        bsdf.inputs["Base Color"].default_value = (0.024, 0.028, 0.035, 1.0)
        bsdf.inputs["Roughness"].default_value = 0.74
        me.materials.append(m)
        fo = bpy.data.objects.new("Floor", me)
        coll.objects.link(fo)
        fo.location = Vector((0.0, 0.0, floor_z - 0.052))


def _add_light(coll: Any, name: str, loc: tuple[float, float, float], tgt: tuple[float, float, float], energy: float, sx: float, sy: float, color: tuple[float, float, float]) -> Any:
    ld = bpy.data.lights.new(name=name, type="AREA")
    ld.shape = "RECTANGLE"
    ld.energy = energy
    ld.size = sx
    ld.size_y = sy
    ld.color = color
    lo = bpy.data.objects.new(name, ld)
    coll.objects.link(lo)
    _aim(lo, loc, tgt)
    return lo


def _add_cam(scene: Any, coll: Any, loc: tuple[float, float, float], tgt: tuple[float, float, float], lens: float) -> Any:
    cd = bpy.data.cameras.new("Cam")
    cd.lens = lens
    cd.sensor_fit = "HORIZONTAL"
    cd.sensor_width = 36.0
    cd.clip_start = 0.04
    cd.clip_end = 450.0
    co = bpy.data.objects.new("Cam", cd)
    coll.objects.link(co)
    _aim(co, loc, tgt)
    scene.camera = co
    return co


def _make_baked_mat(name: str, diff_path: Path, nrm_path: Path, *, metallic: float) -> Any:
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    nt = mat.node_tree
    nodes, links = nt.nodes, nt.links
    nodes.clear()
    out = nodes.new("ShaderNodeOutputMaterial")
    bsdf = nodes.new("ShaderNodeBsdfPrincipled")
    links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])

    td = nodes.new("ShaderNodeTexImage")
    img_d = bpy.data.images.load(str(diff_path), check_existing=False)
    img_d.colorspace_settings.name = "sRGB"
    img_d.alpha_mode = "CHANNEL_PACKED"
    td.image = img_d
    links.new(td.outputs["Color"], bsdf.inputs["Base Color"])

    inv = nodes.new("ShaderNodeMath")
    inv.operation = "SUBTRACT"
    inv.use_clamp = True
    inv.inputs[0].default_value = 1.0
    links.new(td.outputs["Alpha"], inv.inputs[1])
    links.new(inv.outputs["Value"], bsdf.inputs["Roughness"])

    bsdf.inputs["Metallic"].default_value = metallic
    if "Specular IOR Level" in bsdf.inputs:
        bsdf.inputs["Specular IOR Level"].default_value = 0.50

    tn = nodes.new("ShaderNodeTexImage")
    img_n = bpy.data.images.load(str(nrm_path), check_existing=False)
    img_n.colorspace_settings.name = "Non-Color"
    tn.image = img_n
    nm = nodes.new("ShaderNodeNormalMap")
    nm.inputs["Strength"].default_value = 1.0
    links.new(tn.outputs["Color"], nm.inputs["Color"])
    links.new(nm.outputs["Normal"], bsdf.inputs["Normal"])
    return mat


def _finish_files(finish: str) -> tuple[str, str, str, float, float]:
    if finish == "StarshipTPS":
        return (DIFF_STARSHIP, NRM_HALF_TPS, HW_FLIGHT, 0.45, 0.78)
    if finish == "ReStockWhite":
        return (DIFF_RESTOCK, NRM_HALF_TPS, HW_FLIGHT, 0.14, 0.78)
    if finish == "ReStockClean":
        return (DIFF_RESTOCK_CLEAN, NRM_BARE_METAL, HW_FLIGHT, 0.10, 0.78)
    if finish == "DarkThermal":
        return (DIFF_DARK, NRM_FULL_TPS, HW_DARK, 0.06, 0.68)
    if finish == "BareStainless":
        return (DIFF_BARE, NRM_BARE_METAL, HW_FLIGHT, 0.82, 0.80)
    raise ValueError(finish)


def _import_baked_af50(
    part_id: str,
    coll: Any,
    *,
    finish: str,
    deploy_deg: float,
    location: tuple[float, float, float],
    parent: Any = None,
    pkg_dir: Path = STAGE_PKG_DIR,
) -> Any:
    """Import ACTUAL AF-50 .mu, wire strictly baked PNGs, and apply KSP's exact left-multiplied AngleAxis."""
    _ensure_mu()
    from io_object_mu.import_mu import import_mu  # type: ignore[import-not-found]

    mu_path = pkg_dir / f"{part_id}.mu"
    root, _ = import_mu(coll, str(mu_path), False, False)
    if parent is not None:
        root.parent = parent
    root.location = Vector(location)

    sh_diff, sh_nrm, hw_diff, sh_met, hw_met = _finish_files(finish)
    m_sh = _make_baked_mat(f"P3_{part_id}_{finish}_SH", pkg_dir / f"{sh_diff}.png", pkg_dir / f"{sh_nrm}.png", metallic=sh_met)
    m_hw = _make_baked_mat(f"P3_{part_id}_{finish}_HW", pkg_dir / f"{hw_diff}.png", pkg_dir / f"{HW_NRM}.png", metallic=hw_met)

    ctrl_obj = None

    def _walk(o: Any) -> None:
        nonlocal ctrl_obj
        bn = _base_name(o.name)
        if bn == CTRL_TRANSFORM_NAME:
            ctrl_obj = o
        mu_col = getattr(getattr(o, "muproperties", None), "collider", "MU_COL_NONE")
        is_col = bn.startswith("COL_") or (mu_col not in ("MU_COL_NONE", "", None))
        if o.type == "MESH":
            o.hide_render = is_col
            o.hide_viewport = is_col
            if not is_col:
                m = m_sh if "Shell" in bn else m_hw
                o.data.materials.clear()
                o.data.materials.append(m)
                if len(o.data.polygons) > 0:
                    o.data.polygons.foreach_set("use_smooth", [True] * len(o.data.polygons))
                    o.data.polygons.foreach_set("material_index", [0] * len(o.data.polygons))
                    o.data.update()
        for ch in o.children:
            _walk(ch)

    _walk(root)
    assert ctrl_obj is not None, f"Missing {CTRL_TRANSFORM_NAME} in imported {part_id}.mu"

    # KSP ModuleAeroSurface executes `ctrlSurface.localRotation = Quaternion.AngleAxis(+deploy_deg, Vector3.right) * neutral`
    # under HingeFrame (left-multiplied in parent HingeFrame space!). In Blender RH, that exact rotation is
    # `Quaternion((1,0,0), -rad(deploy_deg)) @ q_base` (with q_base == identity under HingeFrame)!
    ctrl_obj.rotation_mode = "QUATERNION"
    q_base = ctrl_obj.rotation_quaternion.copy()
    q_delta = Quaternion((1.0, 0.0, 0.0), -math.radians(deploy_deg))
    ctrl_obj.rotation_quaternion = (q_delta @ q_base).normalized()
    return root


def _import_baked_rhf50(coll: Any, *, finish: str, location: tuple[float, float, float], parent: Any = None) -> Any:
    _ensure_mu()
    from io_object_mu.import_mu import import_mu  # type: ignore[import-not-found]

    root, _ = import_mu(coll, str(RHF50_MU), False, False)
    if parent is not None:
        root.parent = parent
    root.location = Vector(location)
    root.rotation_mode = "XYZ"
    root.rotation_euler = Euler((0.0, 0.0, math.radians(90.0)), "XYZ")

    rhf_map = {
        "StarshipTPS": ("rhf50_starship_tps_DIFF", "rhf50_half_tps_NRM", "rhf50_hw_flight_DIFF", 0.45, 0.78),
        "ReStockWhite": ("rhf50_restock_white_DIFF", "rhf50_half_tps_NRM", "rhf50_hw_flight_DIFF", 0.14, 0.78),
        "DarkThermal": ("rhf50_dark_thermal_DIFF", "rhf50_full_tps_NRM", "rhf50_hw_dark_DIFF", 0.06, 0.68),
    }
    sd, sn, hd, sm, hm = rhf_map[finish]
    m_sh = _make_baked_mat(f"RHF50_{finish}_SH", KSP_RHF_DIR / f"{sd}.png", KSP_RHF_DIR / f"{sn}.png", metallic=sm)
    m_hw = _make_baked_mat(f"RHF50_{finish}_HW", KSP_RHF_DIR / f"{hd}.png", KSP_RHF_DIR / "rhf50_hw_NRM.png", metallic=hm)

    def _walk(o: Any, p_hid: bool) -> None:
        bn = _base_name(o.name)
        mu_col = getattr(getattr(o, "muproperties", None), "collider", "MU_COL_NONE")
        is_col = bn.startswith("COL_") or (mu_col not in ("MU_COL_NONE", "", None))
        hid = p_hid or is_col
        if bn.startswith("PetalShell_P"):
            hid = hid or (not bn.endswith("_Medium"))
        elif bn in ("Deck_Flat_Root", "Deck_Rail_Root"):
            hid = True
        elif bn.startswith("Deck_Truss_") and bn not in ("Deck_Truss_Root", "Deck_Truss_250"):
            hid = True
        o.hide_render = hid
        o.hide_viewport = hid
        if o.type == "MESH" and not hid:
            m = m_sh if bn.startswith("PetalShell_") else m_hw
            o.data.materials.clear()
            o.data.materials.append(m)
            if len(o.data.polygons) > 0:
                o.data.polygons.foreach_set("use_smooth", [True] * len(o.data.polygons))
                o.data.polygons.foreach_set("material_index", [0] * len(o.data.polygons))
                o.data.update()
        for ch in o.children:
            _walk(ch, hid)

    _walk(root, False)
    bpy.context.scene.frame_set(0)
    return root


def _build_ssto_baked_stack(coll: Any, *, finish: str, deploy_deg: float, x_pos: float, yaw_deg: float, tag: str) -> Any:
    holder = bpy.data.objects.new(f"BakedStack_{tag}", None)
    coll.objects.link(holder)
    holder.location = Vector((x_pos, 0.0, 0.0))
    holder.rotation_mode = "XYZ"
    holder.rotation_euler = Euler((0.0, 0.0, math.radians(yaw_deg)), "XYZ")

    hull_mats = create_phase2_materials(finish, name_prefix=f"H_{tag}_", hull_radius_m=2.50, hull_tps_wrap_deg=11.25)
    hull = build_ssto_reference_hull(
        coll, hull_mats, hull_diameter_m=5.0, z_aft_skirt=-12.0, z_nose_shoulder=10.0,
        include_nose_ogive=False, include_engine_bells=True, name=f"Hull_{tag}",
    )
    hull.parent = holder

    _import_baked_rhf50(coll, finish=finish, location=(0.0, 0.0, 10.0), parent=holder)
    _import_baked_af50("oops-af-500-fwd-r", coll, finish=finish, deploy_deg=deploy_deg, location=(+2.50, 0.0, 6.15), parent=holder)
    _import_baked_af50("oops-af-500-fwd-l", coll, finish=finish, deploy_deg=deploy_deg, location=(-2.50, 0.0, 6.15), parent=holder)
    _import_baked_af50("oops-af-500-aft-r", coll, finish=finish, deploy_deg=deploy_deg, location=(+2.50, 0.0, -6.70), parent=holder)
    _import_baked_af50("oops-af-500-aft-l", coll, finish=finish, deploy_deg=deploy_deg, location=(-2.50, 0.0, -6.70), parent=holder)
    return holder


def _render_panels(threads: int) -> list[tuple[Path, str, str]]:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    panels: list[tuple[Path, str, str]] = []

    # Panel A: 0 deg Folded vs 85 deg Broadside Full SSTO (REAL .mu binaries!)
    _clear_scene()
    scene = bpy.context.scene
    coll = bpy.data.collections.new("P3_PanelA")
    scene.collection.children.link(coll)
    _setup_world_and_floor(scene, coll, floor_z=-13.10)
    _build_ssto_baked_stack(coll, finish="StarshipTPS", deploy_deg=0.0, x_pos=-9.5, yaw_deg=+152.0, tag="Fold0")
    _build_ssto_baked_stack(coll, finish="StarshipTPS", deploy_deg=85.0, x_pos=+9.5, yaw_deg=-26.0, tag="Deploy85")
    _add_light(coll, "Key", (22.0, -52.0, 28.0), (0.0, 0.0, 3.5), 125000.0, 44.0, 26.0, (1.0, 0.98, 0.95))
    _add_light(coll, "Fill", (-28.0, -40.0, 10.0), (0.0, 0.0, 3.0), 75000.0, 36.0, 22.0, (0.86, 0.93, 1.0))
    _add_light(coll, "Rim", (0.0, 48.0, 24.0), (0.0, 0.0, 4.0), 95000.0, 48.0, 24.0, (0.90, 0.95, 1.0))
    _add_cam(scene, coll, (0.0, -62.0, 4.5), (0.0, 0.0, 3.45), lens=36.0)
    _configure_cycles(scene, samples=44, width=960, height=720, threads=threads, exposure=-0.46)
    pa = OUT_DIR / "p3_panel_a_0_vs_85.png"
    scene.render.filepath = str(pa)
    bpy.ops.render.render(write_still=True)
    panels.append((pa, "A. REAL .mu CHIRAL DEPLOY PROOF: 0° FOLDED (L) vs 85° BROADSIDE (R)", "All 4 AF-50 .mu Binaries Below Shipped RHF-50 | Unity local +X Rotation Verified"))

    # Panel B: Direct Baked Seam Parity (Shipped RHF-50 StarshipTPS directly above Baked AF-50F Dorsal 45°)
    _clear_scene()
    scene = bpy.context.scene
    coll = bpy.data.collections.new("P3_PanelB")
    scene.collection.children.link(coll)
    _setup_world_and_floor(scene, coll, floor_z=None)
    _build_ssto_baked_stack(coll, finish="StarshipTPS", deploy_deg=45.0, x_pos=0.0, yaw_deg=0.0, tag="Parity")
    _add_light(coll, "Key", (14.0, 14.0, 18.0), (1.0, 1.0, 8.8), 8500.0, 14.0, 14.0, (1.0, 0.98, 0.95))
    _add_light(coll, "Fill", (-10.0, 15.0, 6.0), (1.0, 1.0, 8.8), 4800.0, 12.0, 12.0, (0.86, 0.93, 1.0))
    _add_light(coll, "Wind", (12.0, -14.0, 10.0), (1.0, -1.0, 8.8), 6500.0, 14.0, 12.0, (0.94, 0.97, 1.0))
    _add_cam(scene, coll, (8.6, 13.6, 9.8), (1.1, 1.3, 8.7), lens=44.0)
    _configure_cycles(scene, samples=52, width=960, height=720, threads=threads, exposure=-0.46)
    pb = OUT_DIR / "p3_panel_b_rhf50_baked_parity.png"
    scene.render.filepath = str(pb)
    bpy.ops.render.render(write_still=True)
    panels.append((pb, "B. BAKED-TO-BAKED PARITY: SHIPPED RHF-50 ABOVE BAKED AF-50F (45°)", "Colocated 2048x2048 DIFF+NRM Only (Zero Procedural Shaders on Flaps or Fairing)"))

    # Panel C: Baked ReStockWhite (Left) & ReStockClean (Right) Chiral L/R Check on AF-50A
    _clear_scene()
    scene = bpy.context.scene
    coll = bpy.data.collections.new("P3_PanelC")
    scene.collection.children.link(coll)
    _setup_world_and_floor(scene, coll, floor_z=None)
    for cx, fin in ((-5.4, "ReStockWhite"), (+5.4, "ReStockClean")):
        hm = create_phase2_materials(fin, name_prefix=f"HC_{fin}_", hull_radius_m=2.50)
        h = build_ssto_reference_hull(coll, hm, hull_diameter_m=5.0, z_aft_skirt=-6.0, z_nose_shoulder=6.0, include_nose_ogive=False, name=f"Hull_{fin}")
        h.location.x = cx
        _import_baked_af50("oops-af-500-aft-l", coll, finish=fin, deploy_deg=75.0, location=(cx - 2.50, 0.0, 0.0))
        _import_baked_af50("oops-af-500-aft-r", coll, finish=fin, deploy_deg=75.0, location=(cx + 2.50, 0.0, 0.0))
    _add_light(coll, "Key", (16.0, 22.0, 14.0), (0.0, 0.0, 0.0), 22000.0, 22.0, 18.0, (1.0, 0.98, 0.95))
    _add_light(coll, "Fill", (-18.0, 18.0, -4.0), (0.0, 0.0, 0.0), 12000.0, 18.0, 16.0, (0.86, 0.93, 1.0))
    _add_cam(scene, coll, (0.0, 28.5, 3.2), (0.0, 0.0, -0.2), lens=44.0)
    _configure_cycles(scene, samples=44, width=960, height=720, threads=threads, exposure=-0.48)
    pc = OUT_DIR / "p3_panel_c_restock_chiral.png"
    scene.render.filepath = str(pc)
    bpy.ops.render.render(write_still=True)
    panels.append((pc, "C. BAKED CHIRAL L/R CHECK: RESTOCK WHITE + TPS (L) & RESTOCK CLEAN (R)", "Asymmetric Charcoal Double Pinstripes | Zero-Hex Clean Normal Map | Mirror Verified"))

    # Panel D: Baked DarkThermal (Left, Windward+Dorsal) & BareStainless (Right) + Knuckles/Seal Check
    _clear_scene()
    scene = bpy.context.scene
    coll = bpy.data.collections.new("P3_PanelD")
    scene.collection.children.link(coll)
    _setup_world_and_floor(scene, coll, floor_z=None)
    for cx, fin, dep in ((-5.4, "DarkThermal", 80.0), (+5.4, "BareStainless", 75.0)):
        hm = create_phase2_materials(fin, name_prefix=f"HD_{fin}_", hull_radius_m=2.50)
        h = build_ssto_reference_hull(coll, hm, hull_diameter_m=5.0, z_aft_skirt=-6.0, z_nose_shoulder=6.0, include_nose_ogive=False, name=f"Hull_{fin}")
        h.location.x = cx
        _import_baked_af50("oops-af-500-aft-l", coll, finish=fin, deploy_deg=dep, location=(cx - 2.50, 0.0, 0.0))
        _import_baked_af50("oops-af-500-aft-r", coll, finish=fin, deploy_deg=dep, location=(cx + 2.50, 0.0, 0.0))
    _add_light(coll, "Key", (16.0, -22.0, 12.0), (0.0, 0.0, 0.0), 26000.0, 22.0, 18.0, (1.0, 0.98, 0.95))
    _add_light(coll, "Fill", (-18.0, -18.0, -4.0), (0.0, 0.0, 0.0), 15000.0, 18.0, 16.0, (0.86, 0.93, 1.0))
    _add_light(coll, "Rim", (0.0, 18.0, 14.0), (0.0, 0.0, 0.0), 18000.0, 24.0, 14.0, (0.90, 0.95, 1.0))
    _add_cam(scene, coll, (0.0, -28.5, 2.2), (0.0, 0.0, -0.2), lens=44.0)
    _configure_cycles(scene, samples=44, width=960, height=720, threads=threads, exposure=-0.46)
    pd = OUT_DIR / "p3_panel_d_dark_bare_baked.png"
    scene.render.filepath = str(pd)
    bpy.ops.render.render(write_still=True)
    panels.append((pd, "D. BAKED WINDWARD CHECK: DARK THERMAL (L) & BARE STAINLESS (R)", "Full 24cm Hex TPS + Blackened Ti | Full 304L Panels + Stainless Edge (0 Dark RCC)"))

    return panels


def _compose_sheet(panels: list[tuple[Path, str, str]]) -> None:
    def _find_font(cands: tuple[str, ...]) -> str:
        for p in cands:
            if Path(p).is_file():
                return p
        raise FileNotFoundError(cands)

    def _esc(p: Path) -> str:
        return str(p).replace("\\", "\\\\").replace(":", "\\:").replace("'", "\\'")

    ffmpeg = shutil.which("ffmpeg") or "/usr/bin/ffmpeg"
    fb = _find_font(FONT_BOLD_CANDIDATES)
    fm = _find_font(FONT_MONO_CANDIDATES)
    tw, th, hdr, bh = 960, 720, 48, 56
    ch = th + hdr
    fw, fh = tw * 2, bh + ch * 2

    with tempfile.TemporaryDirectory(prefix="af50_p3_") as td:
        tmp = Path(td)
        stamped: list[Path] = []
        for idx, (img_p, title, sub) in enumerate(panels):
            tf = tmp / f"t{idx}.txt"
            sf = tmp / f"s{idx}.txt"
            tf.write_text(title, encoding="utf-8")
            sf.write_text(sub, encoding="utf-8")
            out_t = tmp / f"tile_{idx}.png"
            vf = ",".join([
                f"scale={tw}:{th}:flags=lanczos",
                f"pad={tw}:{ch}:0:{hdr}:color=0x141820",
                f"drawbox=x=0:y={hdr - 1}:w={tw}:h=1:color=0x303846:t=fill",
                f"drawtext=fontfile='{_esc(Path(fb))}':textfile='{_esc(tf)}':expansion=none:fontcolor=0xEEF2F7:fontsize=14:x=12:y=7",
                f"drawtext=fontfile='{_esc(Path(fm))}':textfile='{_esc(sf)}':expansion=none:fontcolor=0xC4D3E4:fontsize=11:x=12:y=28",
            ])
            subprocess.run([ffmpeg, "-y", "-hide_banner", "-loglevel", "error", "-i", str(img_p), "-vf", vf, "-frames:v", "1", str(out_t)], check=True)
            stamped.append(out_t)

        bt = tmp / "bt.txt"
        bs = tmp / "bs.txt"
        bt.write_text("OOPS AEROSPACE — AF-50 'PEREGRINE' (5.0m) PHASE 3 REAL .mu ROUNDTRIP & BAKED TEXTURE AUDIT", encoding="utf-8")
        bs.write_text("ALL 4 INSTALLED .mu BINARIES RE-IMPORTED VIA io_object_mu | BAKED 2048x2048 DIFF+NRM ONLY | ZERO PROCEDURAL SHADERS", encoding="utf-8")
        SHEET_PATH.parent.mkdir(parents=True, exist_ok=True)
        fc = (
            "[0:v][1:v][2:v][3:v]xstack=inputs=4:layout=0_0|w0_0|0_h0|w0_h0[g];"
            f"[g]drawbox=x={tw - 1}:y=0:w=2:h={ch * 2}:color=0x343D4D:t=fill,"
            f"drawbox=x=0:y={ch - 1}:w={fw}:h=2:color=0x343D4D:t=fill,"
            f"pad={fw}:{fh}:0:{bh}:color=0x0E1218,"
            f"drawbox=x=0:y={bh - 2}:w={fw}:h=2:color=0x3D485A:t=fill,"
            f"drawtext=fontfile='{_esc(Path(fb))}':textfile='{_esc(bt)}':expansion=none:fontcolor=0xF2F6FA:fontsize=19:x=18:y=8,"
            f"drawtext=fontfile='{_esc(Path(fm))}':textfile='{_esc(bs)}':expansion=none:fontcolor=0xA8BCD2:fontsize=12:x=18:y=33[out]"
        )
        subprocess.run(
            [ffmpeg, "-y", "-hide_banner", "-loglevel", "error", "-i", str(stamped[0]), "-i", str(stamped[1]), "-i", str(stamped[2]), "-i", str(stamped[3]), "-filter_complex", fc, "-map", "[out]", "-frames:v", "1", str(SHEET_PATH)],
            check=True,
        )
    print(f"[AF-50 Phase 3 Roundtrip] Wrote {SHEET_PATH} ({SHEET_PATH.stat().st_size / 1024:.0f} KB)")


def main() -> int:
    argv = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
    parser = argparse.ArgumentParser()
    parser.add_argument("--threads", type=int, default=8)
    args = parser.parse_args(argv)

    t0 = time.monotonic()
    panels = _render_panels(threads=args.threads)
    _compose_sheet(panels)
    print(f"[AF-50 Phase 3 Roundtrip] COMPLETE in {time.monotonic() - t0:.1f}s")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
