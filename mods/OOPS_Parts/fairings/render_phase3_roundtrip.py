#!/usr/bin/env python3
"""Phase 3 .mu Round-Trip Verification Renderer for OOPS RHF Fairings (`RHF-37 'Saltie'`).

Re-imports the ACTUAL exported KSP `.mu` binary via `io_object_mu.import_mu` and wires ONLY
the baked 2048x2048 colocated PNG textures (`_DIFF` RGBA + `_NRM` OpenGL +Y) into WYSIWYG
KSP-Deferred Cycles materials — zero procedural shaders — to verify baked UVs, normals,
smoothness alpha, dual-atlas material assignment, and `RHF_Deploy` animation fidelity.

Outputs:
  - `mods/OOPS_Parts/renders/fairings/p3_01_rhf37_mu_roundtrip.png` (2x2 proof sheet)

Run via Blender 4.2.9 LTS (single clean command):
    /home/schau/.local/bin/blender --background --python-exit-code 1 \\
        --python mods/OOPS_Parts/fairings/render_phase3_roundtrip.py -- --tier 375 --threads 8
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
from mathutils import Vector  # type: ignore[import-not-found]  # noqa: E402

from mods.OOPS_Parts.fairings.export_rhf_mu import (  # noqa: E402
    RHF_INSTALL_DIR,
    RHF_PARTS_DIR,
    RHF_TIERS,
    RHFTierConfig,
    adapter_code,
)

RENDERS_DIR = _ROOT / "mods" / "OOPS_Parts" / "renders" / "fairings"
FRAMES_DIR = _ROOT / "mods" / "OOPS_Parts" / "fairings" / "out" / "frames_p3"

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


def _configure_cycles(scene: Any, *, samples: int, width: int, height: int, threads: int, exposure: float = -0.45) -> None:
    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.cycles.samples = samples
    scene.cycles.use_adaptive_sampling = True
    scene.cycles.adaptive_threshold = 0.020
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


def _setup_studio(scene: Any) -> dict[str, Any]:
    coll = bpy.data.collections.new("RoundTripStudio")
    scene.collection.children.link(coll)

    world = bpy.data.worlds.new("RoundTripWorld")
    scene.world = world
    world.use_nodes = True
    bg = world.node_tree.nodes.get("Background")
    if bg is not None:
        bg.inputs["Color"].default_value = (0.028, 0.033, 0.042, 1.0)
        bg.inputs["Strength"].default_value = 0.68

    key = _add_area_light(coll, "Key", (11.5, -14.5, 11.0), (0.0, 0.0, 3.2), 7600.0, 12.5, 9.0, (1.0, 0.98, 0.95))
    fill = _add_area_light(coll, "Fill", (-12.5, -10.5, 6.2), (0.0, 0.0, 2.8), 4900.0, 9.5, 7.5, (0.85, 0.92, 1.0))
    rim = _add_area_light(coll, "Rim", (-5.5, 14.0, 11.0), (0.0, 0.0, 3.4), 8200.0, 9.5, 5.5, (0.90, 0.95, 1.0))
    m_key = _add_area_light(coll, "MacroKey", (3.6, -2.2, 1.8), (1.82, 0.0, 0.62), 340.0, 1.6, 1.2, (1.0, 0.98, 0.95))
    m_rim = _add_area_light(coll, "MacroRim", (2.6, 2.4, 1.6), (1.82, 0.0, 0.62), 260.0, 1.4, 1.0, (0.86, 0.93, 1.0))
    for ml in (m_key, m_rim):
        ml.hide_render = True
        ml.hide_viewport = True

    bm = bmesh.new()
    bmesh.ops.create_cone(bm, cap_ends=True, cap_tris=False, segments=72, radius1=45.0, radius2=45.0, depth=0.08)
    gmesh = bpy.data.meshes.new("StudioFloor")
    bm.to_mesh(gmesh)
    bm.free()
    gmat = bpy.data.materials.new("StudioFloorMat")
    gmat.use_nodes = True
    bsdf = gmat.node_tree.nodes.get("Principled BSDF")
    bsdf.inputs["Base Color"].default_value = (0.028, 0.032, 0.038, 1.0)
    bsdf.inputs["Roughness"].default_value = 0.74
    bsdf.inputs["Metallic"].default_value = 0.06
    gmesh.materials.append(gmat)
    ground = bpy.data.objects.new("StudioFloor", gmesh)
    coll.objects.link(ground)
    ground.location = Vector((0.0, 0.0, -0.042))

    cam_d = bpy.data.cameras.new("StudioCam")
    cam_d.lens = 50.0
    cam_d.sensor_fit = "HORIZONTAL"
    cam_d.sensor_width = 36.0
    cam_d.clip_start = 0.04
    cam_d.clip_end = 250.0
    cam = bpy.data.objects.new("StudioCam", cam_d)
    coll.objects.link(cam)
    scene.camera = cam

    return {"camera": cam, "ground": ground, "key": key, "fill": fill, "rim": rim, "m_key": m_key, "m_rim": m_rim}


def _make_baked_ksp_material(
    name: str,
    diff_path: Path,
    nrm_path: Path,
    *,
    metallic: float,
    nrm_strength: float = 1.0,
) -> Any:
    """Build WYSIWYG Cycles material strictly from baked colocated KSP _DIFF (RGBA) + _NRM (RGB) PNGs."""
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
    out.location = (540, 0)
    bsdf = nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.location = (220, 0)
    links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])

    t_diff = nodes.new("ShaderNodeTexImage")
    t_diff.location = (-360, 180)
    img_d = bpy.data.images.load(str(diff_path), check_existing=False)
    img_d.colorspace_settings.name = "sRGB"
    img_d.alpha_mode = "CHANNEL_PACKED"
    t_diff.image = img_d
    links.new(t_diff.outputs["Color"], bsdf.inputs["Base Color"])

    # Deferred smoothness in Alpha -> Roughness = 1.0 - Alpha
    inv = nodes.new("ShaderNodeMath")
    inv.operation = "SUBTRACT"
    inv.use_clamp = True
    inv.inputs[0].default_value = 1.0
    inv.location = (-60, 40)
    links.new(t_diff.outputs["Alpha"], inv.inputs[1])
    links.new(inv.outputs["Value"], bsdf.inputs["Roughness"])

    bsdf.inputs["Metallic"].default_value = metallic
    if "Specular IOR Level" in bsdf.inputs:
        bsdf.inputs["Specular IOR Level"].default_value = 0.50

    t_nrm = nodes.new("ShaderNodeTexImage")
    t_nrm.location = (-360, -240)
    img_n = bpy.data.images.load(str(nrm_path), check_existing=False)
    img_n.colorspace_settings.name = "Non-Color"
    t_nrm.image = img_n

    nm = nodes.new("ShaderNodeNormalMap")
    nm.location = (-60, -240)
    nm.inputs["Strength"].default_value = nrm_strength
    links.new(t_nrm.outputs["Color"], nm.inputs["Color"])
    links.new(nm.outputs["Normal"], bsdf.inputs["Normal"])

    return mat


def _base_name(name: str) -> str:
    if "." in name and name.rsplit(".", 1)[-1].isdigit():
        name = name.rsplit(".", 1)[0]
    return name.rstrip("∧")


def _assemble_2x2_sheet(
    panels: list[tuple[Path, str, str]],
    out_path: Path,
    *,
    banner_title: str,
    banner_sub: str,
) -> None:
    font_bold = _find_font(FONT_BOLD_CANDIDATES)
    font_mono = _find_font(FONT_MONO_CANDIDATES)
    tile_w, tile_h, hdr_h = 840, 540, 48
    tot_h = tile_h + hdr_h
    banner_h = 54

    with tempfile.TemporaryDirectory(prefix="rhf37_p3_") as td:
        tmp = Path(td)
        stamped: list[Path] = []
        for idx, (img_p, title, sub) in enumerate(panels):
            tf = tmp / f"t_{idx}.txt"
            sf = tmp / f"s_{idx}.txt"
            tf.write_text(title, encoding="utf-8")
            sf.write_text(sub, encoding="utf-8")
            out_t = tmp / f"tile_{idx}.png"
            vf = ",".join(
                [
                    f"scale={tile_w}:{tile_h}:flags=lanczos",
                    f"pad={tile_w}:{tot_h}:0:{hdr_h}:color=0x141820",
                    f"drawbox=x=0:y={hdr_h - 1}:w={tile_w}:h=1:color=0x303846:t=fill",
                    f"drawtext=fontfile='{_esc(Path(font_bold))}':textfile='{_esc(tf)}':expansion=none:fontcolor=0xEEF2F7:fontsize=15:x=14:y=7",
                    f"drawtext=fontfile='{_esc(Path(font_mono))}':textfile='{_esc(sf)}':expansion=none:fontcolor=0x95A8BC:fontsize=11:x=14:y=29",
                ]
            )
            _run_ffmpeg(["-i", str(img_p), "-vf", vf, "-frames:v", "1", str(out_t)])
            stamped.append(out_t)

        bt = tmp / "bt.txt"
        bs = tmp / "bs.txt"
        bt.write_text(banner_title, encoding="utf-8")
        bs.write_text(banner_sub, encoding="utf-8")
        full_w = tile_w * 2
        grid_h = tot_h * 2
        final_h = grid_h + banner_h

        fc = (
            "[0:v][1:v][2:v][3:v]xstack=inputs=4:layout=0_0|w0_0|0_h0|w0_h0[grid];"
            f"[grid]drawbox=x={tile_w - 1}:y=0:w=2:h={grid_h}:color=0x343D4D:t=fill,"
            f"drawbox=x=0:y={tot_h - 1}:w={full_w}:h=2:color=0x343D4D:t=fill,"
            f"pad={full_w}:{final_h}:0:{banner_h}:color=0x0E1218,"
            f"drawbox=x=0:y={banner_h - 1}:w={full_w}:h=2:color=0x3D485A:t=fill,"
            f"drawtext=fontfile='{_esc(Path(font_bold))}':textfile='{_esc(bt)}':expansion=none:fontcolor=0xF2F6FA:fontsize=18:x=16:y=7,"
            f"drawtext=fontfile='{_esc(Path(font_mono))}':textfile='{_esc(bs)}':expansion=none:fontcolor=0x8FA4BA:fontsize=12:x=16:y=32[out]"
        )
        out_path.parent.mkdir(parents=True, exist_ok=True)
        _run_ffmpeg(
            [
                "-i", str(stamped[0]),
                "-i", str(stamped[1]),
                "-i", str(stamped[2]),
                "-i", str(stamped[3]),
                "-filter_complex", fc,
                "-map", "[out]",
                "-frames:v", "1",
                str(out_path),
            ]
        )


def render_roundtrip(cfg: RHFTierConfig, *, threads: int = 8) -> Path:
    t0 = time.monotonic()
    FRAMES_DIR.mkdir(parents=True, exist_ok=True)
    RENDERS_DIR.mkdir(parents=True, exist_ok=True)

    # Prefer installed GameData .mu + colocated PNGs (verifies exact KSP directory layout!)
    pkg_dir = RHF_INSTALL_DIR if (RHF_INSTALL_DIR / f"{cfg.params.part_id}.mu").is_file() else RHF_PARTS_DIR
    mu_path = pkg_dir / f"{cfg.params.part_id}.mu"
    if not mu_path.is_file():
        raise FileNotFoundError(f"Missing exported .mu: {mu_path}")

    bpy.ops.wm.read_factory_settings(use_empty=True)
    addon_utils.enable("io_object_mu", default_set=False, persistent=False)
    from io_object_mu.import_mu import import_mu  # type: ignore[import-not-found]

    scene = bpy.context.scene
    coll_mu = bpy.data.collections.new("ImportedMU")
    scene.collection.children.link(coll_mu)
    root, _ = import_mu(coll_mu, str(mu_path), False, False)
    root.location = Vector((0.0, 0.0, 0.0))

    # Inspect imported objects, classify ShellMat vs HardwareMat meshes, and discover animation frame range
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

    # Discover imported RHF_Deploy frame range across all imported actions / NLA tracks
    f_min = float("inf")
    f_max = -float("inf")
    n_anim_objs = 0
    for o in all_objs:
        ad = o.animation_data
        if ad is None:
            continue
        if ad.action is not None:
            n_anim_objs += 1
            r0, r1 = ad.action.frame_range
            f_min = min(f_min, float(r0))
            f_max = max(f_max, float(r1))
        elif ad.nla_tracks:
            for tr in ad.nla_tracks:
                for st in tr.strips:
                    n_anim_objs += 1
                    f_min = min(f_min, float(st.frame_start))
                    f_max = max(f_max, float(st.frame_end))
    if not math.isfinite(f_min) or f_max <= f_min:
        raise RuntimeError(f"Imported .mu missing playable RHF_Deploy animation! objs={n_anim_objs}")
    print(
        f"[RoundTrip] Imported {mu_path.name}: total={len(all_objs)} objs, "
        f"shell_meshes={len(shell_objs)}, hw_meshes={len(hw_objs)}, "
        f"animated_objs={n_anim_objs}, frame_range=[{f_min:.1f}, {f_max:.1f}]"
    )

    def _set_angle(theta_deg: float) -> None:
        frac = max(0.0, min(1.0, theta_deg / 90.0))
        tf = f_min + frac * (f_max - f_min)
        fi = int(math.floor(tf))
        scene.frame_set(fi, subframe=tf - fi)
        bpy.context.view_layer.update()

    def _set_visibility(*, height_key: str = "Medium", deck_kind: str = "Truss", adapter_tag: str | None = None) -> None:
        ad_tag = adapter_tag or adapter_code(cfg.params.default_adapter_d)

        def _rec(o: Any, parent_hidden: bool) -> None:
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
                _rec(ch, hidden)

        _rec(root, False)

    def _apply_baked_finish(
        shell_diff: str,
        shell_nrm: str,
        hw_diff: str,
        *,
        shell_metallic: float,
        hw_metallic: float,
    ) -> None:
        m_sh = _make_baked_ksp_material(
            f"RT_{shell_diff}",
            pkg_dir / f"{shell_diff}.png",
            pkg_dir / f"{shell_nrm}.png",
            metallic=shell_metallic,
        )
        m_hw = _make_baked_ksp_material(
            f"RT_{hw_diff}",
            pkg_dir / f"{hw_diff}.png",
            pkg_dir / f"{cfg.hw_nrm_stem}.png",
            metallic=hw_metallic,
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

    studio = _setup_studio(scene)
    cam = studio["camera"]
    ground = studio["ground"]
    m_key = studio["m_key"]
    m_rim = studio["m_rim"]
    R = cfg.params.radius
    sc = R / 1.875  # scales cameras cleanly for Phase 4 sizes too

    _configure_cycles(scene, samples=56, width=840, height=540, threads=threads, exposure=-0.45)

    panels: list[tuple[Path, str, str]] = []

    def _render_panel(fname: str) -> Path:
        p_out = FRAMES_DIR / fname
        scene.render.filepath = str(p_out)
        bpy.ops.render.render(write_still=True)
        print(f"[RoundTrip] Rendered {fname}")
        return p_out

    # Panel 1: Closed (0 deg) StarshipTPS — full height from flush 0mm base collar/hinge up to RCC nose cap tip
    _set_visibility(height_key="Medium", deck_kind="Truss")
    _set_angle(0.0)
    _apply_baked_finish(
        cfg.diff_starship_stem, cfg.nrm_half_tps_stem, cfg.hw_flight_stem,
        shell_metallic=0.45, hw_metallic=0.78,
    )
    ground.hide_render = False
    m_key.hide_render = True
    m_rim.hide_render = True
    cam.data.lens = 40.0
    _aim_object(cam, (3.6 * sc, -18.2 * sc, 4.1 * sc), (0.0, 0.0, 3.75 * sc))
    p1 = _render_panel("p3_panel_01_starship_closed.png")
    panels.append(
        (
            p1,
            "1. IMPORTED .MU — STARSHIP TPS CLOSED (0°)",
            f"{cfg.diff_starship_stem} + {cfg.nrm_half_tps_stem} | FLUSH 0mm HINGE",
        )
    )

    # Panel 2: Open (70 deg) ReStockWhite — verifies RHF_Deploy animation, off-white + TPS + orthogrid
    _set_visibility(height_key="Medium", deck_kind="Truss")
    _set_angle(70.0)
    _apply_baked_finish(
        cfg.diff_restock_stem, cfg.nrm_half_tps_stem, cfg.hw_flight_stem,
        shell_metallic=0.14, hw_metallic=0.78,
    )
    cam.data.lens = 36.0
    _aim_object(cam, (3.8 * sc, -17.8 * sc, 5.2 * sc), (0.0, 0.0, 2.9 * sc))
    p2 = _render_panel("p3_panel_02_restock_open70.png")
    panels.append(
        (
            p2,
            "2. IMPORTED .MU — RESTOCK WHITE OPEN (70°)",
            f"ANIM RHF_Deploy | {cfg.diff_restock_stem} + ORTHOGRID",
        )
    )

    # Panel 3: Macro on DarkThermal (25 deg cracked) — flush 7-knuckle Ti piano hinge + staggered 24cm hex TPS
    _set_visibility(height_key="Medium", deck_kind="Truss")
    _set_angle(25.0)
    _apply_baked_finish(
        cfg.diff_dark_stem, cfg.nrm_full_tps_stem, cfg.hw_dark_stem,
        shell_metallic=0.06, hw_metallic=0.68,
    )
    ground.hide_render = True
    m_key.hide_render = False
    m_rim.hide_render = False
    m_key.data.energy = 240.0
    _aim_object(m_key, (3.6 * sc, -2.4 * sc, 1.8 * sc), (1.80 * sc, 0.0, 0.65 * sc))
    m_rim.data.energy = 240.0
    _aim_object(m_rim, (2.4 * sc, 2.5 * sc, 1.6 * sc), (1.80 * sc, 0.0, 0.65 * sc))
    cam.data.lens = 48.0
    _aim_object(cam, (3.75 * sc, -1.55 * sc, 0.92 * sc), (1.82 * sc, -0.05 * sc, 0.68 * sc))
    p3 = _render_panel("p3_panel_03_dark_hinge_macro.png")
    panels.append(
        (
            p3,
            "3. MACRO — DARK THERMAL FLUSH HINGE + HEX TPS (25°)",
            f"{cfg.diff_dark_stem} + {cfg.nrm_full_tps_stem} + {cfg.hw_dark_stem}",
        )
    )

    # Panel 4: BareStainless (65 deg open) + TrussPedestal interior — zero ghost hex tiles + PAF + actuators
    _set_visibility(height_key="Medium", deck_kind="Truss")
    _set_angle(65.0)
    _apply_baked_finish(
        cfg.diff_bare_stem, cfg.nrm_bare_metal_stem, cfg.hw_flight_stem,
        shell_metallic=0.82, hw_metallic=0.80,
    )
    ground.hide_render = False
    m_key.hide_render = False
    m_rim.hide_render = False
    m_key.data.energy = 420.0
    _aim_object(m_key, (1.2 * sc, -4.6 * sc, 3.8 * sc), (0.2 * sc, 0.0, 0.75 * sc))
    m_rim.data.energy = 260.0
    _aim_object(m_rim, (-2.6 * sc, 3.2 * sc, 3.0 * sc), (0.2 * sc, 0.0, 0.75 * sc))
    cam.data.lens = 42.0
    _aim_object(cam, (2.1 * sc, -5.6 * sc, 3.35 * sc), (0.35 * sc, 0.0, 0.68 * sc))
    p4 = _render_panel("p3_panel_04_bare_truss_interior.png")
    panels.append(
        (
            p4,
            "4. BARE STAINLESS (65°) + TRUSS PEDESTAL INTERIOR",
            f"{cfg.diff_bare_stem} + {cfg.nrm_bare_metal_stem} (ZERO HEX GHOSTS) + PAF",
        )
    )

    out_sheet = RENDERS_DIR / f"p3_01_{cfg.prefix}_mu_roundtrip.png"
    _assemble_2x2_sheet(
        panels,
        out_sheet,
        banner_title=f"{cfg.params.name.upper()} ({cfg.params.part_id}.mu) — PHASE 3 KSP .MU ROUND-TRIP VERIFICATION",
        banner_sub="RE-IMPORTED VIA io_object_mu | BAKED 2048x2048 DUAL ATLASES ONLY (ZERO PROCEDURAL SHADERS) | RHF_Deploy CLIP",
    )
    print(f"[RoundTrip] Wrote proof sheet: {out_sheet} in {time.monotonic() - t0:.1f}s")
    return out_sheet


def main() -> int:
    argv = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else sys.argv[1:]
    parser = argparse.ArgumentParser(description="Render 4-panel .mu round-trip proof sheet.")
    parser.add_argument("--tier", default="375", choices=list(RHF_TIERS.keys()))
    parser.add_argument("--threads", type=int, default=8)
    args = parser.parse_args(argv)
    render_roundtrip(RHF_TIERS[args.tier], threads=args.threads)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
