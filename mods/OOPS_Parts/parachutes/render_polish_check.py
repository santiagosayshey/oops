"""Headless Blender 4.2.9 LTS renderer for Phase 2 -> 3 Operator Polish Check (`p2_04_polish_check.png`).

Verifies all 3 operator polish tweaks BEFORE texture baking:
  1. All 3 housing finishes (`ReStockWhite`, `DarkThermal`, `BareMetal`) extend seamlessly across
     `PRS-RM1`'s top and bottom end-caps as well as sides and doors.
  2. Closed doors (`0 deg`) sit 100% flush/coplanar on both `PRS-RM1` and `PRS-MI12` (zero raised lip,
     zero exposed hinge channel; crisp hairline panel seam only).
  3. Glowing sapphire-dome `StatusLED` (clear curved sapphire dome over dark parabolic reflector cup,
     white-hot core fading radially into saturated color halo, real point-light spill on surrounding chamfer).

Run via Blender 4.2.9 LTS as a single clean command:
    /home/schau/.local/bin/blender --background --python-exit-code 1 --python mods/OOPS_Parts/parachutes/render_polish_check.py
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
    _rm1_nose_cap_deck_y,
    _rm1_nose_cap_tilt_deg,
    build_inline_wafer,
    build_radial_cartridge,
    build_ref_athena_nose_stack,
    build_ref_tank_wall,
    ensure_collection,
    set_doors_and_visibility,
    set_housing_finish,
)
from mods.OOPS_Parts.parachutes.kinematics import PRS_MI12, PRS_RM1  # noqa: E402
from mods.OOPS_Parts.parachutes.materials_pbr import (  # noqa: E402
    HOUSING_FINISHES,
    LED_PBR_STATES,
    create_phase2_pbr_bundle,
    set_pbr_led_state,
)
from mods.OOPS_Parts.parachutes.render_phase2 import (  # noqa: E402
    BLEND_MI12,
    BLEND_RM1,
    OUT_DIR,
    _add_area_light,
    _add_camera,
    _audit_part_collection,
    _clear_scene,
    _configure_cycles,
    _render_to,
    _setup_studio_world,
)

POLISH_DIR = OUT_DIR / "p2_polish_frames"


def _add_led_point_light(
    coll: bpy.types.Collection,
    name: str,
    loc: tuple[float, float, float],
    *,
    radius: float = 0.0045,
) -> bpy.types.Object:
    ld = bpy.data.lights.new(name=name, type="POINT")
    ld.shadow_soft_size = radius
    ld.energy = 0.0
    lo = bpy.data.objects.new(name=name, object_data=ld)
    coll.objects.link(lo)
    lo.location = Vector(loc)
    return lo


def _set_led_and_spill(
    mat: bpy.types.Material,
    pt_light: bpy.types.Object,
    state: str,
    *,
    energy_scale: float = 1.0,
) -> None:
    set_pbr_led_state(mat, state)
    sat_rgb, _, _, watts = LED_PBR_STATES[state]
    pt_light.data.color = sat_rgb
    pt_light.data.energy = watts * energy_scale


def render_rm1_polish() -> dict:
    _clear_scene()
    scene = bpy.context.scene
    _setup_studio_world(scene, bg_val=0.11)
    bundle = create_phase2_pbr_bundle("ReStockWhite", "ClassicOrangeWhite")
    mats = bundle.material_set

    coll_part = ensure_collection("PRS_RM1_Part")
    coll_ref = ensure_collection("Ref_Context")
    coll_rig = ensure_collection("Studio_Rig")

    rig = build_radial_cartridge(PRS_RM1, mats, coll_part, name_prefix="PRS_RM1", canopy_shape="main_dgb")
    build_ref_tank_wall(mats, coll_ref, diameter_m=2.50, height_m=1.40)

    # Studio lights + real local point light 6.5mm off the sapphire dome along nose-cap normal!
    _add_area_light(coll_rig, "Key", (1.3, 2.0, 1.3), (0.0, 0.04, 0.0), 110.0, 1.5, 1.3, (1.0, 0.98, 0.94))
    _add_area_light(coll_rig, "Fill", (-1.5, 1.5, -0.5), (0.0, 0.04, 0.0), 48.0, 1.8, 1.5, (0.85, 0.93, 1.0))
    _add_area_light(coll_rig, "Rim", (0.2, 0.4, 2.0), (0.0, 0.04, 0.0), 68.0, 1.1, 0.8, (0.95, 0.97, 1.0))
    _add_area_light(coll_rig, "SpecHighlight", (0.28, 0.52, 0.58), (0.0, 0.04, 0.152), 8.0, 0.07, 0.07, (1.0, 1.0, 1.0))

    tilt_rad = math.radians(_rm1_nose_cap_tilt_deg(PRS_RM1))
    cap_y = _rm1_nose_cap_deck_y(PRS_RM1, PRS_RM1.led_z_m)
    ny, nz = math.cos(tilt_rad), math.sin(tilt_rad)
    led_pt = _add_led_point_light(
        coll_rig,
        "LED_Spill_RM1",
        (0.0, cap_y + 0.0075 * ny, PRS_RM1.led_z_m + 0.0075 * nz),
        radius=0.004,
    )

    cam_fin = _add_camera(scene, coll_rig, "Cam_RM1_Fin", (0.50, 0.62, 0.24), (0.0, 0.036, 0.004), lens=45.0)
    cam_led = _add_camera(scene, coll_rig, "Cam_RM1_LEDMacro", (0.042, 0.120, 0.192), (0.0, cap_y + 0.001, PRS_RM1.led_z_m), lens=78.0)

    audit = _audit_part_collection(coll_part, "PRS-RM1 'Levante'")

    # Save updated Phase 2 hero `.blend` (polished geometry + materials)
    set_doors_and_visibility(rig, open_deg=0.0, show_bag=True, show_canopy=False)
    _set_led_and_spill(mats.led_rm1, led_pt, "orange")
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    bpy.ops.wm.save_as_mainfile(filepath=str(BLEND_RM1))

    # 1. All 3 Housing Finishes CLOSED at 0 deg (proves end-caps, finish-matched LED surround, & flush doors!)
    _configure_cycles(scene, samples=64, width=620, height=520, exposure=-0.42)
    scene.cycles.transmission_bounces = 6
    scene.camera = cam_fin
    housing_objs = (rig.housing_body, rig.hatch_cover_l, rig.hatch_cover_r, rig.led_bezel)
    finish_leds = {
        "ReStockWhite": "blue",
        "DarkThermal": "orange",
        "BareMetal": "green",
    }
    for fin in HOUSING_FINISHES:
        shell_m, trim_m = bundle.housing_finishes[fin]
        set_housing_finish(housing_objs, shell_m, trim_m)
        set_doors_and_visibility(rig, open_deg=0.0, show_bag=True, show_canopy=False)
        _set_led_and_spill(mats.led_rm1, led_pt, finish_leds[fin], energy_scale=1.1)
        _render_to(scene, POLISH_DIR / f"rm1_closed_{fin}.png")

    # 2. 4-State Glowing Sapphire Dome LED Macros (DarkThermal & ReStockWhite contrast — use ReStockWhite for crystal clarity!)
    shell_w, trim_w = bundle.housing_finishes["ReStockWhite"]
    set_housing_finish(housing_objs, shell_w, trim_w)
    set_doors_and_visibility(rig, open_deg=0.0, show_bag=True, show_canopy=False)
    # Slightly dimmer studio fill in the LED macro so the colored point-light spill on surrounding chamfer reads crisply!
    bpy.data.objects["Key"].data.energy = 58.0
    bpy.data.objects["Fill"].data.energy = 24.0
    bpy.data.objects["Rim"].data.energy = 42.0
    _configure_cycles(scene, samples=72, width=460, height=350, exposure=-0.35)
    scene.cycles.transmission_bounces = 6
    scene.camera = cam_led
    for state in ("red", "orange", "blue", "green"):
        _set_led_and_spill(mats.led_rm1, led_pt, state, energy_scale=1.35)
        _render_to(scene, POLISH_DIR / f"led_sapphire_{state}.png")

    return audit


def render_mi12_polish() -> dict:
    _clear_scene()
    scene = bpy.context.scene
    _setup_studio_world(scene, bg_val=0.11)
    bundle = create_phase2_pbr_bundle("ReStockWhite", "ApolloRingsail")
    mats = bundle.material_set

    coll_part = ensure_collection("PRS_MI12_Part")
    coll_ref = ensure_collection("Ref_Context")
    coll_rig = ensure_collection("Studio_Rig")

    rig = build_inline_wafer(PRS_MI12, mats, coll_part, name_prefix="PRS_MI12", canopy_shape="main_dgb", canopy_radius_m=0.52)
    build_ref_athena_nose_stack(mats, coll_ref, wafer_height_m=PRS_MI12.height_m)

    _add_area_light(coll_rig, "Key", (2.4, 2.8, 2.6), (0.0, 0.2, 0.3), 330.0, 2.4, 2.2, (1.0, 0.98, 0.94))
    _add_area_light(coll_rig, "Fill", (-2.6, 2.2, 0.5), (0.0, 0.2, 0.2), 140.0, 2.6, 2.2, (0.85, 0.93, 1.0))
    _add_area_light(coll_rig, "Rim", (0.0, -2.6, 2.2), (0.0, 0.0, 0.2), 185.0, 2.0, 1.2, (0.95, 0.97, 1.0))

    r_out = 0.5 * PRS_MI12.diameter_m
    led_rad = math.radians(PRS_MI12.led_azimuth_deg)
    led_pt = _add_led_point_light(
        coll_rig,
        "LED_Spill_MI12",
        ((r_out + 0.0085) * math.sin(led_rad), (r_out + 0.0085) * math.cos(led_rad), 0.0),
        radius=0.005,
    )

    cam_close = _add_camera(scene, coll_rig, "Cam_MI12_Closed", (1.05, 1.85, 0.52), (0.08, 0.32, 0.04), lens=50.0)

    audit = _audit_part_collection(coll_part, "PRS-MI12 'Alize'")

    set_doors_and_visibility(rig, open_deg=0.0, show_bag=True, show_canopy=False)
    _set_led_and_spill(mats.led_mi12, led_pt, "blue", energy_scale=1.2)
    bpy.ops.wm.save_as_mainfile(filepath=str(BLEND_MI12))

    _configure_cycles(scene, samples=64, width=620, height=520, exposure=-0.42)
    scene.cycles.transmission_bounces = 6
    scene.camera = cam_close
    _render_to(scene, POLISH_DIR / "mi12_closed_flush.png")
    return audit


def main() -> None:
    t0 = time.time()
    POLISH_DIR.mkdir(parents=True, exist_ok=True)
    rm1_audit = render_rm1_polish()
    mi12_audit = render_mi12_polish()
    report = {
        "rm1_audit": rm1_audit,
        "mi12_audit": mi12_audit,
        "all_pass": bool(rm1_audit["pass"] and mi12_audit["pass"]),
        "elapsed_s": round(time.time() - t0, 1),
    }
    (OUT_DIR / "phase2_audit.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(f"Polish check frames rendered in {report['elapsed_s']:.1f}s (all_pass={report['all_pass']})")


if __name__ == "__main__":
    main()
