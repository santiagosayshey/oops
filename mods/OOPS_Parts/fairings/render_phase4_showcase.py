#!/usr/bin/env python3
"""Phase 4 Full 4-Size Family Real-.mu Studio Showcase Renderer for OOPS RHF Fairings.

Re-imports ALL 4 ACTUAL exported KSP `.mu` binaries (`oops-rhf-250.mu`, `oops-rhf-375.mu`,
`oops-rhf-500.mu`, `oops-rhf-750.mu`) via `io_object_mu.import_mu` and wires ONLY their
baked 2048x2048 colocated PNG textures (`_DIFF` RGBA + `_NRM` OpenGL +Y) into WYSIWYG
KSP-Deferred Cycles materials — zero procedural shaders!

Composes a crisp 2-row studio sheet via `/usr/bin/ffmpeg` (`:expansion=none`):
  - Top Hero Row (1920x640): All 4 sizes standing side-by-side at TRUE relative scale
    (2.5 m Hippo -> 7.5 m Megalodon) opened to 70 deg (`2/2/3/4` jaws).
  - Bottom Detail Row (4 x 480x540):
      1. RHF-25 'Hippo' (2.5m, 2P, 5K) — ReStock White + TPS close-up (22 deg)
      2. RHF-50 'Deinosuchus' (5.0m, 3P, 7K) — Starship TPS tri-petal bloom + DeployRail (35 deg)
      3. RHF-75 'Megalodon' (7.5m, 4P, 9K) — Dark Thermal quad-petal + 9-knuckle hinge (30 deg)
      4. RHF-37 'Saltie' (3.75m) — Short (1.2D) StarshipTPS vs Comically Long (4.0D) ReStock White (ReStockClean)

Output:
  - `mods/OOPS_Parts/renders/fairings/p4_01_four_size_mu_showcase.png`

Run via Blender 4.2.9 LTS (single clean command):
    /home/schau/.local/bin/blender --background --python-exit-code 1 \\
        --python mods/OOPS_Parts/fairings/render_phase4_showcase.py -- --threads 8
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
from mathutils import Euler, Vector  # type: ignore[import-not-found]  # noqa: E402

from mods.OOPS_Parts.fairings.export_rhf_mu import (  # noqa: E402
    RHF_INSTALL_DIR,
    RHF_PARTS_DIR,
    RHF_TIER_ORDER,
    RHF_TIERS,
    RHFTierConfig,
    adapter_code,
)

RENDERS_DIR = _ROOT / "mods" / "OOPS_Parts" / "renders" / "fairings"
FRAMES_DIR = _ROOT / "mods" / "OOPS_Parts" / "fairings" / "out" / "frames_p4"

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


def _find_font(candidates: tuple[str, ...]) -> str:
    for p in candidates:
        if Path(p).is_file():
            return p
    raise FileNotFoundError(f"No font found among {candidates}")


def _esc(p: Path) -> str:
    return str(p).replace("\\", "\\\\").replace(":", "\\:").replace("'", "\\'")


def _run_ffmpeg(args: list[str]) -> None:
    ffmpeg = shutil.which("ffmpeg") or "/usr/bin/ffmpeg"
    res = subprocess.run([ffmpeg, "-y", "-hide_banner", "-loglevel", "error", *args], capture_output=True, text=True)
    if res.returncode != 0:
        raise RuntimeError(f"ffmpeg failed ({res.returncode}): {res.stderr.strip()}")


def _aim_object(obj: Any, loc: tuple[float, float, float], tgt: tuple[float, float, float]) -> None:
    v_loc = Vector(loc)
    v_dir = Vector(tgt) - v_loc
    obj.location = v_loc
    obj.rotation_mode = "XYZ"
    obj.rotation_euler = v_dir.to_track_quat("-Z", "Y").to_euler()


def _configure_cycles(scene: Any, *, samples: int, width: int, height: int, threads: int, exposure: float = -0.46) -> None:
    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.cycles.samples = samples
    scene.cycles.use_adaptive_sampling = True
    scene.cycles.adaptive_threshold = 0.022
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


def _add_area_light(
    coll: Any,
    name: str,
    loc: tuple[float, float, float],
    tgt: tuple[float, float, float],
    energy: float,
    sx: float,
    sy: float,
    color: tuple[float, float, float],
) -> Any:
    ld = bpy.data.lights.new(name=name, type="AREA")
    ld.shape = "RECTANGLE"
    ld.energy = energy
    ld.size = sx
    ld.size_y = sy
    ld.color = color
    lo = bpy.data.objects.new(name, ld)
    coll.objects.link(lo)
    _aim_object(lo, loc, tgt)
    return lo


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
) -> Any:
    if not diff_path.is_file():
        raise FileNotFoundError(f"Missing baked DIFF texture: {diff_path}")
    if not nrm_path.is_file():
        raise FileNotFoundError(f"Missing baked NRM texture: {nrm_path}")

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


def _finish_stems_and_metal(cfg: RHFTierConfig, finish: str) -> tuple[str, str, str, float, float]:
    if finish == "StarshipTPS":
        return (cfg.diff_starship_stem, cfg.nrm_half_tps_stem, cfg.hw_flight_stem, 0.45, 0.78)
    if finish == "ReStockWhite":
        return (cfg.diff_restock_stem, cfg.nrm_half_tps_stem, cfg.hw_flight_stem, 0.14, 0.78)
    if finish == "ReStockClean":
        return (cfg.diff_restock_clean_stem, cfg.nrm_bare_metal_stem, cfg.hw_flight_stem, 0.10, 0.78)
    if finish == "DarkThermal":
        return (cfg.diff_dark_stem, cfg.nrm_full_tps_stem, cfg.hw_dark_stem, 0.06, 0.68)
    if finish == "BareStainless":
        return (cfg.diff_bare_stem, cfg.nrm_bare_metal_stem, cfg.hw_flight_stem, 0.82, 0.80)
    raise ValueError(f"Unknown finish: {finish}")


def _import_mu_instance(
    cfg: RHFTierConfig,
    coll: Any,
    *,
    finish: str,
    height_key: str = "Medium",
    deck_kind: str = "Truss",
    adapter_tag: str | None = None,
    location: tuple[float, float, float] = (0.0, 0.0, 0.0),
    yaw_deg: float = 0.0,
) -> dict[str, Any]:
    from io_object_mu.import_mu import import_mu  # type: ignore[import-not-found]

    pkg_dir = RHF_INSTALL_DIR if (RHF_INSTALL_DIR / f"{cfg.params.part_id}.mu").is_file() else RHF_PARTS_DIR
    mu_path = pkg_dir / f"{cfg.params.part_id}.mu"
    if not mu_path.is_file():
        raise FileNotFoundError(f"Missing exported .mu: {mu_path}")

    root, _ = import_mu(coll, str(mu_path), False, False)
    root.location = Vector(location)
    root.rotation_mode = "XYZ"
    root.rotation_euler = Euler((0.0, 0.0, math.radians(yaw_deg)), "XYZ")

    all_objs: list[Any] = []
    shell_objs: list[Any] = []
    hw_objs: list[Any] = []

    def _walk(o: Any) -> None:
        all_objs.append(o)
        if o.type == "MESH":
            bn = _base_name(o.name)
            mu_col = getattr(getattr(o, "muproperties", None), "collider", "MU_COL_NONE")
            is_col = bn.startswith("COL_") or ("collider" in bn.lower()) or (mu_col not in ("MU_COL_NONE", "", None))
            if is_col:
                o.hide_render = True
                o.hide_viewport = True
            else:
                mat_names = [m.name for m in o.data.materials if m is not None]
                if any("ShellMat" in mn for mn in mat_names) or bn.startswith("PetalShell_"):
                    shell_objs.append(o)
                else:
                    hw_objs.append(o)
                if len(o.data.polygons) > 0:
                    o.data.polygons.foreach_set("use_smooth", [True] * len(o.data.polygons))
                    o.data.update()
        for ch in o.children:
            _walk(ch)

    _walk(root)

    # Frame range
    f_min, f_max = float("inf"), -float("inf")
    for o in all_objs:
        ad = o.animation_data
        if ad is None:
            continue
        if ad.action is not None:
            r0, r1 = ad.action.frame_range
            f_min = min(f_min, float(r0))
            f_max = max(f_max, float(r1))
        elif ad.nla_tracks:
            for tr in ad.nla_tracks:
                for st in tr.strips:
                    f_min = min(f_min, float(st.frame_start))
                    f_max = max(f_max, float(st.frame_end))
    if not math.isfinite(f_min) or f_max <= f_min:
        raise RuntimeError(f"Imported {mu_path.name} missing playable RHF_Deploy animation!")

    # Apply visibility for height & deck
    ad_tag = adapter_tag or adapter_code(cfg.params.default_adapter_d)

    def _vis(o: Any, parent_hidden: bool) -> None:
        bn = _base_name(o.name)
        mu_col = getattr(getattr(o, "muproperties", None), "collider", "MU_COL_NONE")
        is_col = bn.startswith("COL_") or ("collider" in bn.lower()) or (mu_col not in ("MU_COL_NONE", "", None))
        hidden = parent_hidden or is_col
        if bn.startswith("PetalShell_P"):
            hidden = hidden or (not bn.endswith(f"_{height_key}"))
        elif bn == "Deck_Truss_Root":
            hidden = hidden or (deck_kind != "Truss")
        elif bn == "Deck_Flat_Root":
            hidden = hidden or (deck_kind != "Flat")
        elif bn == "Deck_Rail_Root":
            hidden = hidden or (deck_kind != "Rail")
        elif bn.startswith("Deck_Truss_") and bn != "Deck_Truss_Root":
            hidden = hidden or (bn != f"Deck_Truss_{ad_tag}")
        elif bn.startswith("Deck_Rail_") and bn != "Deck_Rail_Root":
            hidden = hidden or (bn != f"Deck_Rail_{ad_tag}")

        o.hide_render = hidden
        o.hide_viewport = hidden
        for ch in o.children:
            _vis(ch, hidden)

    _vis(root, False)

    # Wire strictly baked colocated PNG textures
    sh_diff, sh_nrm, hw_diff, sh_met, hw_met = _finish_stems_and_metal(cfg, finish)
    m_sh = _make_baked_ksp_material(
        f"P4_{cfg.prefix}_{finish}_SH",
        pkg_dir / f"{sh_diff}.png",
        pkg_dir / f"{sh_nrm}.png",
        metallic=sh_met,
    )
    m_hw = _make_baked_ksp_material(
        f"P4_{cfg.prefix}_{finish}_HW",
        pkg_dir / f"{hw_diff}.png",
        pkg_dir / f"{cfg.hw_nrm_stem}.png",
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

    return {"root": root, "f_min": f_min, "f_max": f_max}


def _new_studio_scene(*, floor_radius: float = 120.0, bg_strength: float = 0.72) -> dict[str, Any]:
    bpy.ops.wm.read_factory_settings(use_empty=True)
    addon_utils.enable("io_object_mu", default_set=False, persistent=False)
    scene = bpy.context.scene
    coll = bpy.data.collections.new("ShowcaseStudio")
    scene.collection.children.link(coll)

    world = bpy.data.worlds.new("ShowcaseWorld")
    scene.world = world
    world.use_nodes = True
    bg = world.node_tree.nodes.get("Background")
    if bg is not None:
        bg.inputs["Color"].default_value = (0.028, 0.033, 0.042, 1.0)
        bg.inputs["Strength"].default_value = bg_strength

    bm = bmesh.new()
    bmesh.ops.create_cone(bm, cap_ends=True, cap_tris=False, segments=72, radius1=floor_radius, radius2=floor_radius, depth=0.10)
    gmesh = bpy.data.meshes.new("StudioFloor")
    bm.to_mesh(gmesh)
    bm.free()
    gmat = bpy.data.materials.new("StudioFloorMat")
    gmat.use_nodes = True
    bsdf = gmat.node_tree.nodes.get("Principled BSDF")
    bsdf.inputs["Base Color"].default_value = (0.026, 0.030, 0.037, 1.0)
    bsdf.inputs["Roughness"].default_value = 0.72
    bsdf.inputs["Metallic"].default_value = 0.08
    gmesh.materials.append(gmat)
    ground = bpy.data.objects.new("StudioFloor", gmesh)
    coll.objects.link(ground)
    ground.location = Vector((0.0, 0.0, -0.052))

    cam_d = bpy.data.cameras.new("StudioCam")
    cam_d.lens = 40.0
    cam_d.sensor_fit = "HORIZONTAL"
    cam_d.sensor_width = 36.0
    cam_d.clip_start = 0.05
    cam_d.clip_end = 500.0
    cam = bpy.data.objects.new("StudioCam", cam_d)
    coll.objects.link(cam)
    scene.camera = cam

    return {"scene": scene, "coll": coll, "camera": cam, "ground": ground}


def _set_scene_angle(scene: Any, info: dict[str, Any], theta_deg: float) -> None:
    frac = max(0.0, min(1.0, theta_deg / 90.0))
    tf = info["f_min"] + frac * (info["f_max"] - info["f_min"])
    fi = int(math.floor(tf))
    scene.frame_set(fi, subframe=tf - fi)
    bpy.context.view_layer.update()


def _render_hero_lineup(*, threads: int) -> Path:
    """Render Top Hero Row: All 4 ACTUAL .mu sizes side-by-side at true scale, opened to 70 deg."""
    st = _new_studio_scene(floor_radius=160.0, bg_strength=0.72)
    scene, coll, cam = st["scene"], st["coll"], st["camera"]

    # True-scale 4-size lineup along X (generous non-overlapping bloom spacing at 70 deg open)
    lineup = (
        ("250", "ReStockClean", "Truss", -24.5, 32.0),   # 2.5m Hippo (2P, ReStock White clean)
        ("375", "StarshipTPS", "Truss", -11.5, 32.0),    # 3.75m Saltie (2P, Starship TPS)
        ("500", "ReStockWhite", "Rail", +6.5, 22.0),     # 5.0m Deinosuchus (3P, ReStock White + TPS)
        ("750", "StarshipTPS", "Truss", +30.0, 45.0),    # 7.5m Megalodon (4P, Starship TPS)
    )
    inst_ref = None
    for tk, fin, deck, xpos, yaw in lineup:
        inst_ref = _import_mu_instance(
            RHF_TIERS[tk],
            coll,
            finish=fin,
            height_key="Medium",
            deck_kind=deck,
            location=(xpos, 0.0, 0.0),
            yaw_deg=yaw,
        )

    assert inst_ref is not None
    _set_scene_angle(scene, inst_ref, 70.0)

    # Wide panoramic studio lighting illuminating all 4 open blooms & interior decks cleanly
    _add_area_light(coll, "HeroKey", (22.0, -48.0, 36.0), (5.0, 0.0, 2.6), 92000.0, 46.0, 18.0, (1.0, 0.98, 0.95))
    _add_area_light(coll, "HeroFill", (-36.0, -34.0, 22.0), (-4.0, 0.0, 2.0), 54000.0, 32.0, 16.0, (0.85, 0.92, 1.0))
    _add_area_light(coll, "HeroRim", (8.0, 46.0, 32.0), (5.0, 0.0, 2.8), 78000.0, 48.0, 14.0, (0.90, 0.95, 1.0))

    cam.data.lens = 27.5
    _aim_object(cam, (4.2, -64.5, 29.5), (4.2, 0.5, 2.2))

    _configure_cycles(scene, samples=56, width=1920, height=640, threads=threads, exposure=-0.46)
    out = FRAMES_DIR / "p4_hero_4size_lineup.png"
    scene.render.filepath = str(out)
    bpy.ops.render.render(write_still=True)
    print(f"[Phase4] Rendered hero lineup: {out.name}")
    return out


def _render_single_detail(
    tier_key: str,
    *,
    finish: str,
    height_key: str,
    deck_kind: str,
    theta_deg: float,
    yaw_deg: float,
    cam_loc_s: tuple[float, float, float],
    cam_tgt_s: tuple[float, float, float],
    lens: float,
    fname: str,
    threads: int,
    macro_lights: bool = False,
) -> Path:
    cfg = RHF_TIERS[tier_key]
    sc = cfg.params.radius / 1.875

    st = _new_studio_scene(floor_radius=60.0 * sc, bg_strength=0.70)
    scene, coll, cam = st["scene"], st["coll"], st["camera"]
    inst = _import_mu_instance(
        cfg,
        coll,
        finish=finish,
        height_key=height_key,
        deck_kind=deck_kind,
        location=(0.0, 0.0, 0.0),
        yaw_deg=yaw_deg,
    )
    _set_scene_angle(scene, inst, theta_deg)

    # Scale studio lighting energy quadratically with radius so exposure stays uniform across 2.5m..7.5m
    e_sc = sc * sc
    _add_area_light(
        coll, "Key", (11.5 * sc, -14.5 * sc, 11.0 * sc), (0.0, 0.0, 3.0 * sc), 7800.0 * e_sc, 12.5 * sc, 9.0 * sc, (1.0, 0.98, 0.95)
    )
    _add_area_light(
        coll, "Fill", (-12.5 * sc, -10.5 * sc, 6.4 * sc), (0.0, 0.0, 2.6 * sc), 5000.0 * e_sc, 9.5 * sc, 7.5 * sc, (0.85, 0.92, 1.0)
    )
    _add_area_light(
        coll, "Rim", (-5.0 * sc, 14.0 * sc, 11.0 * sc), (0.0, 0.0, 3.2 * sc), 8400.0 * e_sc, 9.5 * sc, 5.5 * sc, (0.90, 0.95, 1.0)
    )
    if macro_lights:
        _add_area_light(
            coll, "MKey", (4.2 * sc, -4.2 * sc, 2.8 * sc), (1.0 * sc, -0.4 * sc, 1.0 * sc), 900.0 * e_sc, 2.4 * sc, 1.8 * sc, (1.0, 0.98, 0.95)
        )

    cam.data.lens = lens
    _aim_object(
        cam,
        (cam_loc_s[0] * sc, cam_loc_s[1] * sc, cam_loc_s[2] * sc),
        (cam_tgt_s[0] * sc, cam_tgt_s[1] * sc, cam_tgt_s[2] * sc),
    )

    _configure_cycles(scene, samples=52, width=480, height=540, threads=threads, exposure=-0.46)
    out = FRAMES_DIR / fname
    scene.render.filepath = str(out)
    bpy.ops.render.render(write_still=True)
    print(f"[Phase4] Rendered detail panel: {out.name}")
    return out


def _render_height_and_clean_panel(*, threads: int) -> Path:
    """Render Panel 4: RHF-37 Short (1.2D, StarshipTPS) beside Comically Long (4.0D = 15.0m, ReStockClean)."""
    cfg = RHF_TIERS["375"]
    st = _new_studio_scene(floor_radius=90.0, bg_strength=0.72)
    scene, coll, cam = st["scene"], st["coll"], st["camera"]

    # Left: Short (1.2D = 4.5m) in StarshipTPS; Right: Comically Long (4.0D = 15.0m) in ReStockClean!
    _import_mu_instance(
        cfg, coll, finish="StarshipTPS", height_key="Short", deck_kind="Truss", location=(-2.75, 0.0, 0.0), yaw_deg=-55.0
    )
    inst_cl = _import_mu_instance(
        cfg, coll, finish="ReStockClean", height_key="ComicallyLong", deck_kind="Truss", location=(+2.35, 0.0, 0.0), yaw_deg=-25.0
    )
    _set_scene_angle(scene, inst_cl, 0.0)

    _add_area_light(coll, "Key", (18.0, -24.0, 18.0), (0.0, 0.0, 7.2), 26000.0, 20.0, 18.0, (1.0, 0.98, 0.95))
    _add_area_light(coll, "Fill", (-20.0, -18.0, 11.0), (0.0, 0.0, 6.8), 16000.0, 16.0, 14.0, (0.85, 0.92, 1.0))
    _add_area_light(coll, "Rim", (-4.0, 22.0, 16.0), (0.0, 0.0, 7.5), 24000.0, 16.0, 14.0, (0.90, 0.95, 1.0))

    cam.data.lens = 42.0
    _aim_object(cam, (0.0, -21.5, 8.1), (-0.1, 0.0, 7.2))

    _configure_cycles(scene, samples=52, width=480, height=540, threads=threads, exposure=-0.46)
    out = FRAMES_DIR / "p4_detail_04_comically_long_clean.png"
    scene.render.filepath = str(out)
    bpy.ops.render.render(write_still=True)
    print(f"[Phase4] Rendered ComicallyLong + ReStockClean panel: {out.name}")
    return out


def _compose_showcase_sheet(
    hero_path: Path,
    detail_panels: list[tuple[Path, str, str]],
    out_path: Path,
) -> None:
    font_bold = _find_font(FONT_BOLD_CANDIDATES)
    font_mono = _find_font(FONT_MONO_CANDIDATES)
    full_w = 1920
    hero_h = 640
    hero_hdr = 44
    tile_w = 480
    tile_h = 540
    tile_hdr = 46
    banner_h = 56

    with tempfile.TemporaryDirectory(prefix="rhf_p4_") as td:
        tmp = Path(td)

        # Stamp hero row with sub-header
        ht = tmp / "ht.txt"
        hs = tmp / "hs.txt"
        ht.write_text(
            "TRUE-SCALE 4-SIZE FAMILY LINEUP (OPEN 70°) — RHF-25 'HIPPO' (2P) | RHF-37 'SALTIE' (2P) | RHF-50 'DEINOSUCHUS' (3P) | RHF-75 'MEGALODON' (4P)",
            encoding="utf-8",
        )
        hs.write_text(
            "ALL 4 REAL .MU BINARIES RE-IMPORTED VIA io_object_mu | 2.5m -> 7.5m | MEDIUM (2.0D) | RHF_Deploy ANIMATION | ZERO PROCEDURAL SHADERS",
            encoding="utf-8",
        )
        hero_stamped = tmp / "hero.png"
        hero_tot_h = hero_h + hero_hdr
        vf_h = ",".join(
            [
                f"scale={full_w}:{hero_h}:flags=lanczos",
                f"pad={full_w}:{hero_tot_h}:0:{hero_hdr}:color=0x141820",
                f"drawbox=x=0:y={hero_hdr - 1}:w={full_w}:h=1:color=0x303846:t=fill",
                f"drawtext=fontfile='{_esc(Path(font_bold))}':textfile='{_esc(ht)}':expansion=none:fontcolor=0xEEF2F7:fontsize=14:x=16:y=6",
                f"drawtext=fontfile='{_esc(Path(font_mono))}':textfile='{_esc(hs)}':expansion=none:fontcolor=0x95A8BC:fontsize=11:x=16:y=26",
            ]
        )
        _run_ffmpeg(["-i", str(hero_path), "-vf", vf_h, "-frames:v", "1", str(hero_stamped)])

        # Stamp 4 bottom detail tiles
        stamped_tiles: list[Path] = []
        tile_tot_h = tile_h + tile_hdr
        for idx, (img_p, title, sub) in enumerate(detail_panels):
            tf = tmp / f"t_{idx}.txt"
            sf = tmp / f"s_{idx}.txt"
            tf.write_text(title, encoding="utf-8")
            sf.write_text(sub, encoding="utf-8")
            out_t = tmp / f"tile_{idx}.png"
            vf = ",".join(
                [
                    f"scale={tile_w}:{tile_h}:flags=lanczos",
                    f"pad={tile_w}:{tile_tot_h}:0:{tile_hdr}:color=0x141820",
                    f"drawbox=x=0:y={tile_hdr - 1}:w={tile_w}:h=1:color=0x303846:t=fill",
                    f"drawtext=fontfile='{_esc(Path(font_bold))}':textfile='{_esc(tf)}':expansion=none:fontcolor=0xEEF2F7:fontsize=13:x=10:y=6",
                    f"drawtext=fontfile='{_esc(Path(font_mono))}':textfile='{_esc(sf)}':expansion=none:fontcolor=0x95A8BC:fontsize=10:x=10:y=26",
                ]
            )
            _run_ffmpeg(["-i", str(img_p), "-vf", vf, "-frames:v", "1", str(out_t)])
            stamped_tiles.append(out_t)

        # Stack 4 detail tiles horizontally, then stack hero + detail row + top banner
        bt = tmp / "bt.txt"
        bs = tmp / "bs.txt"
        bt.write_text(
            "OOPS AEROSPACE RHF REUSABLE HINGED FAIRINGS — PHASE 4 REAL .MU 4-SIZE FAMILY SHOWCASE",
            encoding="utf-8",
        )
        bs.write_text(
            "2/2/3/4 JAWS | 5/7/7/9 FLUSH TI PIANO KNUCKLES | 7 HEIGHTS (1.2D-4.0D) | 5 FINISHES (INCL. RESTOCK WHITE CLEAN) | 3 AUTO-SIZING DECKS | 4x ModuleCargoBay",
            encoding="utf-8",
        )

        body_h = hero_tot_h + tile_tot_h
        final_h = body_h + banner_h
        fc = (
            "[1:v][2:v][3:v][4:v]hstack=inputs=4[bot];"
            f"[bot]drawbox=x={tile_w - 1}:y=0:w=2:h={tile_tot_h}:color=0x343D4D:t=fill,"
            f"drawbox=x={tile_w * 2 - 1}:y=0:w=2:h={tile_tot_h}:color=0x343D4D:t=fill,"
            f"drawbox=x={tile_w * 3 - 1}:y=0:w=2:h={tile_tot_h}:color=0x343D4D:t=fill[bot_d];"
            "[0:v][bot_d]vstack=inputs=2[body];"
            f"[body]drawbox=x=0:y={hero_tot_h - 1}:w={full_w}:h=2:color=0x3D485A:t=fill,"
            f"pad={full_w}:{final_h}:0:{banner_h}:color=0x0E1218,"
            f"drawbox=x=0:y={banner_h - 1}:w={full_w}:h=2:color=0x465468:t=fill,"
            f"drawtext=fontfile='{_esc(Path(font_bold))}':textfile='{_esc(bt)}':expansion=none:fontcolor=0xF2F6FA:fontsize=18:x=16:y=7,"
            f"drawtext=fontfile='{_esc(Path(font_mono))}':textfile='{_esc(bs)}':expansion=none:fontcolor=0x8FA4BA:fontsize=11:x=16:y=33[out]"
        )
        out_path.parent.mkdir(parents=True, exist_ok=True)
        _run_ffmpeg(
            [
                "-i", str(hero_stamped),
                "-i", str(stamped_tiles[0]),
                "-i", str(stamped_tiles[1]),
                "-i", str(stamped_tiles[2]),
                "-i", str(stamped_tiles[3]),
                "-filter_complex", fc,
                "-map", "[out]",
                "-frames:v", "1",
                str(out_path),
            ]
        )


def main() -> int:
    argv = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else sys.argv[1:]
    parser = argparse.ArgumentParser(description="Render Phase 4 real .mu 4-size family showcase sheet.")
    parser.add_argument("--threads", type=int, default=8)
    args = parser.parse_args(argv)

    t0 = time.monotonic()
    FRAMES_DIR.mkdir(parents=True, exist_ok=True)
    RENDERS_DIR.mkdir(parents=True, exist_ok=True)

    # Verify all 4 .mu files exist before starting
    for tk in RHF_TIER_ORDER:
        cfg = RHF_TIERS[tk]
        p_inst = RHF_INSTALL_DIR / f"{cfg.params.part_id}.mu"
        p_pkg = RHF_PARTS_DIR / f"{cfg.params.part_id}.mu"
        if not (p_inst.is_file() or p_pkg.is_file()):
            raise FileNotFoundError(f"Missing {cfg.params.part_id}.mu in {RHF_INSTALL_DIR} and {RHF_PARTS_DIR}")

    hero = _render_hero_lineup(threads=args.threads)

    # Panel 1: RHF-25 'Hippo' (2.5m, 2P, 5K) — ReStock White + TPS close-up showing 5-knuckle flush hinge + stepped TPS + PAF
    p1 = _render_single_detail(
        "250",
        finish="ReStockWhite",
        height_key="Medium",
        deck_kind="Truss",
        theta_deg=26.0,
        yaw_deg=-52.0,
        cam_loc_s=(0.0, -10.8, 4.2),
        cam_tgt_s=(0.0, 0.0, 2.4),
        lens=40.0,
        fname="p4_detail_01_rhf25_hippo.png",
        threads=args.threads,
        macro_lights=True,
    )

    # Panel 2: RHF-50 'Deinosuchus' (5.0m, 3P, 7K) — Starship TPS tri-petal bloom showing stepped TPS across P1/P2 + DeployRail
    p2 = _render_single_detail(
        "500",
        finish="StarshipTPS",
        height_key="Medium",
        deck_kind="Rail",
        theta_deg=50.0,
        yaw_deg=-18.0,
        cam_loc_s=(0.0, -14.2, 8.6),
        cam_tgt_s=(0.0, 0.0, 2.2),
        lens=36.0,
        fname="p4_detail_02_rhf50_deinosuchus.png",
        threads=args.threads,
    )

    # Panel 3: RHF-75 'Megalodon' (7.5m, 4P, 9K) — Dark Thermal quad-petal + flush 9-knuckle Ti hinge + 24cm hex TPS + PAF
    p3 = _render_single_detail(
        "750",
        finish="DarkThermal",
        height_key="Medium",
        deck_kind="Truss",
        theta_deg=48.0,
        yaw_deg=-32.0,
        cam_loc_s=(0.0, -14.2, 8.2),
        cam_tgt_s=(0.0, 0.0, 2.2),
        lens=36.0,
        fname="p4_detail_03_rhf75_megalodon.png",
        threads=args.threads,
        macro_lights=True,
    )

    # Panel 4: RHF-37 'Saltie' — Short (1.2D) StarshipTPS vs Comically Long (4.0D = 15.0m) ReStock White (ReStockClean)
    p4 = _render_height_and_clean_panel(threads=args.threads)

    out_sheet = RENDERS_DIR / "p4_01_four_size_mu_showcase.png"
    _compose_showcase_sheet(
        hero,
        [
            (p1, "1. RHF-25 'HIPPO' (2.5m, 2P, 5K)", "RESTOCK WHITE + TPS | 26° | 1.25m PAF"),
            (p2, "2. RHF-50 'DEINOSUCHUS' (5.0m, 3P, 7K)", "STARSHIP TPS | 50° | 2.5m DEPLOY RAIL"),
            (p3, "3. RHF-75 'MEGALODON' (7.5m, 4P, 9K)", "DARK THERMAL | 48° | 3.75m PAF"),
            (p4, "4. RHF-37: SHORT 1.2D vs COMICALLY LONG 4.0D", "STARSHIP TPS vs RESTOCK WHITE (CLEAN, 0 TPS)"),
        ],
        out_sheet,
    )
    print(f"[Phase4] Wrote showcase sheet: {out_sheet} in {time.monotonic() - t0:.1f}s")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
