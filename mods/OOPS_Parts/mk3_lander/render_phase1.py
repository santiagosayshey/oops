"""Headless Blender 4.2.9 LTS Phase 1 render driver for the Pure 3.75 m Flat-Top Mk3 Lander Can.

Renders 3 high-detail 2x2 inspection sheets (12 views) + 12-frame ping-pong deploy GIF sequence:
  - p1_01_lander_overview.png      (Front 3/4 closed, Aft 3/4 open, Roof/Clean B9 view, 3.75 m tank stack fit)
  - p1_02_microhardware_macro.png  (Reverse-raked windows & chin LEDs, Side locker, Aft EVA patio, Quad RCS + umbilical)
  - p1_03_iva_and_eggs.png         (IVA flight deck, IVA aft bulkhead, 8 OOPS Easter eggs macro, Top-down Z=+0.36m section)
  - p1_04_deploy_anim.gif          (24-frame ping-pong 0% -> 100% -> 0% deploy animation)

Run via Blender 4.2.9 LTS (single clean command):
    /home/schau/.local/bin/blender --background --python mods/OOPS_Parts/mk3_lander/render_phase1.py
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
from mathutils import Vector  # type: ignore[import-not-found]  # noqa: E402

from mods.OOPS_Parts.mk3_lander.builder import (  # noqa: E402
    build_mk3_scene,
    clear_mechanism_fcurves,
    pose_mk3_mechanisms,
    set_mk3_variant,
)
from mods.OOPS_Parts.mk3_lander.kinematics import (  # noqa: E402
    MK3_PARAMS,
    rcs_lander_centers,
    solve_locker_stay,
    solve_porch_stay,
    summarize_phase1_metrics,
)
from mods.OOPS_Parts.mk3_lander.zones.contracts import CONTRACTS  # noqa: E402

MOD_DIR = _ROOT / "mods" / "OOPS_Parts" / "mk3_lander"
OUT_DIR = MOD_DIR / "out"
FRAMES_DIR = OUT_DIR / "frames"
BLEND_PATH = OUT_DIR / "mk3_lander_phase1.blend"
PROP_MANIFEST_PATH = OUT_DIR / "iva_props_manifest.json"

GIF_FORWARD_PCTS: tuple[int, ...] = (0, 0, 10, 22, 36, 50, 64, 78, 90, 100, 100, 100)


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
    scene.cycles.transmission_bounces = 4
    scene.cycles.transparent_max_bounces = 6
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
    scene.view_settings.exposure = -0.45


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

    world = bpy.data.worlds.new("StudioWorld")
    scene.world = world
    world.use_nodes = True
    bg = world.node_tree.nodes.get("Background")
    if bg is not None:
        bg.inputs["Color"].default_value = (0.040, 0.046, 0.056, 1.0)
        bg.inputs["Strength"].default_value = 0.72

    key = _add_area_light(coll_studio, "Studio_Key", (6.5, 7.5, 6.5), (0.0, 0.0, 0.0), 3050.0, 5.6, 4.6, (0.99, 0.99, 1.00))
    fill = _add_area_light(coll_studio, "Studio_Fill", (-7.5, 4.5, 3.6), (0.0, 0.0, 0.0), 1750.0, 6.2, 5.0, (0.88, 0.93, 1.00))
    rim = _add_area_light(coll_studio, "Studio_Rim", (-4.8, -8.2, 5.5), (0.0, 0.0, 0.0), 2250.0, 5.8, 4.2, (0.95, 0.98, 1.00))
    aft_key = _add_area_light(coll_studio, "Studio_AftFill", (5.5, -6.5, 2.6), (0.0, -0.5, 0.0), 1500.0, 4.8, 3.8, (0.99, 0.99, 1.00))
    macro_light = _add_area_light(coll_studio, "Studio_Macro", (3.2, 1.2, 1.4), (1.6, 0.0, 0.0), 240.0, 2.2, 1.6, (0.99, 0.99, 1.00))
    macro_light.hide_render = True
    macro_light.hide_viewport = True

    iva_ldata = bpy.data.lights.new(name="Studio_IVACabinLight", type="POINT")
    iva_ldata.energy = 120.0
    iva_ldata.shadow_soft_size = 0.38
    iva_ldata.color = (1.0, 0.93, 0.84)
    iva_light = bpy.data.objects.new("Studio_IVACabinLight", iva_ldata)
    coll_studio.objects.link(iva_light)
    iva_light.location = Vector((0.0, -0.25, +0.48))
    iva_light.hide_render = True
    iva_light.hide_viewport = True

    cam_data = bpy.data.cameras.new("Studio_Camera")
    cam_data.lens = 45.0
    cam_data.sensor_fit = "HORIZONTAL"
    cam_data.sensor_width = 36.0
    cam_data.clip_start = 0.03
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
    }


def _render_to(scene: bpy.types.Scene, filepath: Path) -> None:
    filepath.parent.mkdir(parents=True, exist_ok=True)
    scene.render.filepath = str(filepath)
    bpy.ops.render.render(write_still=True)


def main() -> int:
    t0 = time.monotonic()
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    FRAMES_DIR.mkdir(parents=True, exist_ok=True)

    p = MK3_PARAMS
    c = CONTRACTS
    scene_info = build_mk3_scene(
        p,
        c,
        clear_scene=True,
        keyframe_animation=True,
        write_prop_manifest=PROP_MANIFEST_PATH,
    )
    scene = bpy.context.scene
    studio = _setup_studio(scene)
    cam = studio["camera"]
    macro_light = studio["macro"]
    iva_light = studio["iva_light"]

    # Park hero .blend at frame 50 (50% open) WITH full 0..100 keyframes intact & save
    scene.frame_set(50)
    set_mk3_variant(scene_info, show_rcs=True, show_iva=True, show_kerbals=False)
    cam.data.type = "PERSP"
    cam.data.lens = 45.0
    _aim_object(cam, (4.5, 5.0, 2.2), (0.0, 0.0, 0.0))
    _configure_cycles(scene, samples=36, width=800, height=480)
    bpy.ops.wm.save_as_mainfile(filepath=str(BLEND_PATH))
    print(f"[Mk3 Pure Lander Phase 1] Saved Blender asset: {BLEND_PATH}")

    clear_mechanism_fcurves(scene_info)

    metrics = summarize_phase1_metrics(p)
    prop_count = len(scene_info["iva"].get("prop_records", []))  # type: ignore[union-attr]
    manifest: dict[str, object] = {
        "metrics": metrics,
        "real_prop_count": prop_count,
        "overview_panels": [],
        "macro_panels": [],
        "iva_panels": [],
        "gif_frames": [],
    }

    # ==================================================================
    # SHEET 1: Pure Lander Overview & Stack Fit (p1_01_lander_overview.png)
    # ==================================================================
    _configure_cycles(scene, samples=38, width=800, height=480)
    cam.data.type = "PERSP"
    macro_light.hide_render = True
    iva_light.hide_render = True

    # 1A: Front-Starboard 3/4 (Closed 0 deg — squat 3.75x1.96 m flat-top, hull-conforming 3+2 windows, matte white)
    pose_mk3_mechanisms(scene_info, locker_angle_deg=0.0, porch_angle_deg=0.0)
    set_mk3_variant(scene_info, show_rcs=True, show_iva=True, show_kerbals=False)
    cam.data.lens = 45.0
    _aim_object(cam, (4.65, 5.25, 2.02), (0.0, 0.05, -0.04))
    _render_to(scene, FRAMES_DIR / "ov_01_front_closed.png")
    manifest["overview_panels"].append(
        {
            "file": "ov_01_front_closed.png",
            "title": "1. FRONT 3/4 — RESTOCK MATTE & HULL WINDOWS",
            "sub": "3.75m x 1.96m | FLUSH 3+2 BEZELS | QUAD RCS",
        }
    )

    # 1B: True Side Profile on 3.75 m Descent Tank (proving ZERO indented pocket, clean silhouette & uncropped roof!)
    pose_mk3_mechanisms(scene_info, locker_angle_deg=0.0, porch_angle_deg=0.0)
    set_mk3_variant(scene_info, show_rcs=True, show_iva=True, show_ref_tank=True)
    cam.data.lens = 44.0
    _aim_object(cam, (7.45, 2.15, 0.25), (0.0, 0.0, -0.45))
    _render_to(scene, FRAMES_DIR / "ov_02_side_profile.png")
    manifest["overview_panels"].append(
        {
            "file": "ov_02_side_profile.png",
            "title": "2. SIDE PROFILE — ZERO INDENT + 3.75m STACK FIT",
            "sub": "SMOOTH CYLINDER NOSE | 0.00mm BASE COLLAR FIT",
        }
    )

    # 1C: Aft-Starboard 3/4 (Open 108 deg lockers + 90 deg level grated patio + 4-port umbilical)
    pose_mk3_mechanisms(scene_info, locker_angle_deg=p.locker_door_max_deg, porch_angle_deg=p.porch_max_deg)
    set_mk3_variant(scene_info, show_rcs=True, show_iva=True, show_kerbals=False)
    cam.data.lens = 43.0
    _aim_object(cam, (4.70, -5.05, 1.85), (0.08, -0.30, -0.06))
    _render_to(scene, FRAMES_DIR / "ov_03_aft_open.png")
    manifest["overview_panels"].append(
        {
            "file": "ov_03_aft_open.png",
            "title": "3. AFT 3/4 — LOCKERS 108° & LEVEL PATIO 90°",
            "sub": "BI-FOLD BAYS | GRATED PATIO | 4-PORT UMBILICAL",
        }
    )

    # 1D: Elevated Front-Port 3/4 (Clean / No RCS B9 toggle — showcases flat 3.75 m utility roof & matte white!)
    pose_mk3_mechanisms(scene_info, locker_angle_deg=0.0, porch_angle_deg=0.0)
    set_mk3_variant(scene_info, show_rcs=False, show_iva=True, show_kerbals=False)
    cam.data.lens = 45.0
    _aim_object(cam, (-3.75, 4.35, 3.65), (0.0, 0.0, 0.12))
    _render_to(scene, FRAMES_DIR / "ov_04_roof_clean.png")
    manifest["overview_panels"].append(
        {
            "file": "ov_04_roof_clean.png",
            "title": "4. ROOF UTILITY DECK (B9: CLEAN / NO RCS)",
            "sub": "3.75m FLAT DECK | 2.50m HATCH | MATTE WHITE",
        }
    )
    print("[Mk3 Pure Lander Phase 1] Rendered Sheet 1 (Overview, Side Profile & Roof)")

    # ==================================================================
    # SHEET 2: Zone 1, 2, 3 & 4 Micro-Hardware Macros (p1_02_microhardware_macro.png)
    # ==================================================================
    _configure_cycles(scene, samples=44, width=760, height=480)
    macro_light.hide_render = False

    # 2A: Zone 1/4 Macro — Hull-Conforming 3+2 ReStock Window Bezels & Flush Chin LEDs (full uncropped framing!)
    pose_mk3_mechanisms(scene_info, locker_angle_deg=0.0, porch_angle_deg=0.0)
    set_mk3_variant(scene_info, show_rcs=True, show_iva=True, show_kerbals=False)
    macro_light.data.energy = 190.0
    _aim_object(macro_light, (3.6, 3.6, 2.4), (0.0, 1.65, -0.08))
    cam.data.lens = 42.0
    _aim_object(cam, (1.42, 4.55, 0.06), (0.0, 1.65, -0.06))
    _render_to(scene, FRAMES_DIR / "macro_01_windows_leds.png")
    manifest["macro_panels"].append(
        {
            "file": "macro_01_windows_leds.png",
            "title": "1. ZONE 1/4 — HULL WINDOWS & FLUSH CHIN LEDs",
            "sub": "+14mm BEZELS | 22mm INSET | 6x6 LED WIRE GUARDS",
        }
    )

    # 2B: Zone 2 Macro — Side Cargo Locker Open 108 deg (4x6 X-braced orthogrid, visible stays, DIN, shelf)
    pose_mk3_mechanisms(scene_info, locker_angle_deg=p.locker_door_max_deg, porch_angle_deg=0.0)
    set_mk3_variant(scene_info, show_rcs=True, show_iva=True, show_kerbals=False)
    st_loc = solve_locker_stay(p.locker_door_max_deg, +1, +1, p.locker_stay_z[1], p)
    macro_light.data.energy = 280.0
    _aim_object(macro_light, (3.8, 1.2, 0.8), (1.45, 0.0, 0.0))
    cam.data.lens = 40.0
    _aim_object(cam, (4.05, 1.32, 0.25), (1.52, -0.04, 0.0))
    _render_to(scene, FRAMES_DIR / "macro_02_locker.png")
    manifest["macro_panels"].append(
        {
            "file": "macro_02_locker.png",
            "title": "2. ZONE 2 — SIDE CARGO LOCKER (108° OPEN)",
            "sub": f"4x6 ORTHOGRID + 8 STAYS | ENG {st_loc.rod_engagement_ratio*100:.1f}%",
        }
    )

    # 2C: Zone 3 Macro — Aft EVA Hatch (single 6-bolt viewport, spoked wheel) + Level 90 deg Grated Patio & Ladder
    pose_mk3_mechanisms(scene_info, locker_angle_deg=0.0, porch_angle_deg=p.porch_max_deg)
    set_mk3_variant(scene_info, show_rcs=True, show_iva=True, show_kerbals=False)
    st_por = solve_porch_stay(p.porch_max_deg, +1, p)
    macro_light.data.energy = 280.0
    _aim_object(macro_light, (1.5, -3.7, 0.85), (0.0, -1.78, -0.22))
    cam.data.lens = 42.0
    _aim_object(cam, (1.55, -3.75, 0.28), (0.0, -1.78, -0.22))
    _render_to(scene, FRAMES_DIR / "macro_03_eva_patio.png")
    manifest["macro_panels"].append(
        {
            "file": "macro_03_eva_patio.png",
            "title": "3. ZONE 3 — EVA HATCH, GRATED PATIO & LADDER",
            "sub": f"90° LEVEL | BOOT-SCRAPER | RESERVE +{st_por.stroke_reserve_m*1000:.0f}mm",
        }
    )

    # 2D: Zone 4 Macro — ReStock-Density Flush Corner Quad RCS Pod + 4-Port Color Umbilical
    pose_mk3_mechanisms(scene_info, locker_angle_deg=p.locker_door_max_deg, porch_angle_deg=0.0)
    set_mk3_variant(scene_info, show_rcs=True, show_iva=True, show_kerbals=False)
    # Frame aft-starboard corner (126 deg RCS + 138 deg umbilical right below it!)
    rc1 = rcs_lander_centers(p)[1]
    macro_light.data.energy = 260.0
    _aim_object(macro_light, (rc1[0] + 1.5, rc1[1] - 1.4, 0.6), (rc1[0], rc1[1], -0.28))
    cam.data.lens = 44.0
    _aim_object(cam, (rc1[0] + 1.40, rc1[1] - 1.30, -0.10), (rc1[0] - 0.08, rc1[1] - 0.14, -0.26))
    _render_to(scene, FRAMES_DIR / "macro_04_rcs_umbilical.png")
    manifest["macro_panels"].append(
        {
            "file": "macro_04_rcs_umbilical.png",
            "title": "4. ZONE 4 — RESTOCK QUAD RCS & 4-PORT UMBILICAL",
            "sub": f"16 DE LAVAL BELLS (Z=0) | CLR +{metrics['locker_min_rcs_clr_mm']:.0f}mm",
        }
    )
    print("[Mk3 Pure Lander Phase 1] Rendered Sheet 2 (Micro-Hardware Macros)")

    # ==================================================================
    # SHEET 3: Zone 5 Unified IVA, Real Props, 8 Eggs & Section (p1_03_iva_and_eggs.png)
    # ==================================================================
    _configure_cycles(scene, samples=42, width=800, height=480)
    macro_light.hide_render = True
    iva_light.hide_render = False

    # 3A: Interior Forward-Looking 3-Seat Flight Deck (40 real .mu props + 1:1 3+2 hull-conforming windows!)
    set_mk3_variant(scene_info, show_rcs=False, show_iva=True, show_kerbals=True, iva_cutaway=True)
    iva_light.location = Vector((0.0, -0.15, +0.48))
    iva_light.data.energy = 155.0
    cam.data.type = "PERSP"
    cam.data.lens = 15.5
    _aim_object(cam, (+0.20, -0.82, +0.44), (0.0, +1.55, -0.08))
    _render_to(scene, FRAMES_DIR / "iva_01_flight_deck.png")
    manifest["iva_panels"].append(
        {
            "file": "iva_01_flight_deck.png",
            "title": "1. ZONE 5 — IVA FLIGHT DECK (1:1 5-WINDOW FOV)",
            "sub": f"{prop_count} INSTALLED .MU PROPS | 3 UPPER + 2 CHIN",
        }
    )

    # 3B: Interior Aft-Looking Utility Bulkhead (Real NF_HTCH_EVA_Basic, symmetrical grab rails, Suit Locker & Snacks)
    set_mk3_variant(scene_info, show_rcs=False, show_iva=True, show_kerbals=False, iva_cutaway=True)
    iva_light.location = Vector((0.0, -0.45, +0.42))
    iva_light.data.energy = 150.0
    cam.data.type = "PERSP"
    cam.data.lens = 18.5
    _aim_object(cam, (0.0, +0.62, +0.18), (0.0, -1.58, -0.05))
    _render_to(scene, FRAMES_DIR / "iva_02_aft_bulkhead.png")
    manifest["iva_panels"].append(
        {
            "file": "iva_02_aft_bulkhead.png",
            "title": "2. ZONE 5 — AFT HATCH, SUIT LOCKER & SNACKS",
            "sub": "L: STBD SNACKS/TOOLS | R: PORT 2-BAY SUITS",
        }
    )

    # 3C: Close-Up Macro of Starboard Utility & All 8 Sculpted 3D OOPS Easter Eggs!
    set_mk3_variant(scene_info, show_rcs=False, show_iva=True, show_kerbals=False, iva_cutaway=True)
    iva_light.location = Vector((+0.12, -0.95, +0.34))
    iva_light.data.energy = 120.0
    cam.data.lens = 21.0
    _aim_object(cam, (-0.36, -0.52, +0.10), (+0.78, -1.28, +0.02))
    _render_to(scene, FRAMES_DIR / "iva_03_eggs_macro.png")
    manifest["iva_panels"].append(
        {
            "file": "iva_03_eggs_macro.png",
            "title": "3. ZONE 5 — 8 OOPS EASTER EGGS & TOOLS MACRO",
            "sub": "DUNA JAR | ACRYLIC MECHJEB | POLAROIDS | MUG",
        }
    )

    # 3D: Top-Down Horizontal Section Plan at Z = +0.36 m (3.75 m OML, 130 mm wall, open doors, patio & 3-seat IVA)
    pose_mk3_mechanisms(scene_info, locker_angle_deg=p.locker_door_max_deg, porch_angle_deg=p.porch_max_deg)
    set_mk3_variant(scene_info, show_rcs=True, show_iva=True, show_kerbals=True, iva_cutaway=False, section_plan=True)
    iva_light.location = Vector((0.0, 0.0, +2.4))
    iva_light.data.energy = 340.0
    cam.data.type = "ORTHO"
    cam.data.ortho_scale = 7.4
    cam.location = Vector((0.0, -0.18, 6.0))
    cam.rotation_euler = (0.0, 0.0, 0.0)
    _render_to(scene, FRAMES_DIR / "iva_04_plan_section.png")
    manifest["iva_panels"].append(
        {
            "file": "iva_04_plan_section.png",
            "title": "4. TOP-DOWN SECTION (Z=+0.36m CUT)",
            "sub": f"3.75m OML | {metrics['iva_to_locker_wall_mm']:.0f}mm WALL | 0 CLIP",
        }
    )
    print("[Mk3 Pure Lander Phase 1] Rendered Sheet 3 (Unified IVA, Easter Eggs & Section)")

    # ==================================================================
    # SHEET 4: 12 Forward Frames -> 24-Frame Ping-Pong Deploy GIF
    # ==================================================================
    _configure_cycles(scene, samples=26, width=640, height=420)
    iva_light.hide_render = True
    set_mk3_variant(scene_info, show_rcs=True, show_iva=True, show_kerbals=False)
    cam.data.type = "PERSP"
    cam.data.lens = 43.0
    _aim_object(cam, (4.65, -4.95, 1.75), (0.10, -0.30, -0.05))

    for idx, pct in enumerate(GIF_FORWARD_PCTS):
        u = pct / 100.0
        la = u * p.locker_door_max_deg
        pa = u * p.porch_max_deg
        pose_mk3_mechanisms(scene_info, locker_angle_deg=la, porch_angle_deg=pa)
        st_l = solve_locker_stay(la, +1, +1, p.locker_stay_z[1], p)
        st_p = solve_porch_stay(pa, +1, p)
        fname = f"gif_{idx:02d}.png"
        _render_to(scene, FRAMES_DIR / fname)
        manifest["gif_frames"].append(
            {
                "file": fname,
                "pct": pct,
                "locker_deg": round(la, 1),
                "porch_deg": round(pa, 1),
                "locker_eng_pct": round(st_l.rod_engagement_ratio * 100.0, 1),
                "porch_eng_pct": round(st_p.rod_engagement_ratio * 100.0, 1),
            }
        )
    print(f"[Mk3 Pure Lander Phase 1] Rendered {len(GIF_FORWARD_PCTS)} GIF frames")

    manifest_path = FRAMES_DIR / "manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    elapsed = time.monotonic() - t0
    print(f"[Mk3 Pure Lander Phase 1] Complete in {elapsed:.1f}s -> {manifest_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
