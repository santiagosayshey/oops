"""Thin modular scene assembler for the Pure 3.75 m Flat-Top OOPS Mk3 Lander Can (3 Crew).

Assembles the 5 independent high-detail zone modules strictly adhering to ``zones/contracts.py``:
  - Zone 1: ``zones/outer_shell.py``   (3.75 m x 1.96 m flat-top Lander hull + reverse-raked 3+2 windows)
  - Zone 2: ``zones/side_lockers.py``  (Port/Stbd CNC orthogrid lockers, bi-fold doors & 8 stays)
  - Zone 3: ``zones/aft_patio.py``     (Aft EVA/FreeIva hatch, grated patio, boot-scraper & ladder)
  - Zone 4: ``zones/roof_and_rcs.py``  (Flat-top roof deck, 2.50 m collar, LEDs, umbilical & ReStock quad RCS)
  - Zone 5: ``zones/iva_cabin.py``     (Ribbed diamond-quilted 3-seat IVA, 40 real KSP .mu props & 8 eggs)
"""

from __future__ import annotations

import json
import math
from pathlib import Path

import bmesh  # type: ignore[import-not-found]
import bpy  # type: ignore[import-not-found]
from mathutils import Euler, Quaternion, Vector  # type: ignore[import-not-found]

from mods.OOPS_Parts.mk3_lander.kinematics import (
    MK3_PARAMS,
    Mk3LanderParams,
    StrutState,
    basis_to_quaternion,
    solve_locker_stay,
    solve_porch_stay,
)
from mods.OOPS_Parts.mk3_lander.zones._common import (
    add_cyl,
    add_hollow_ring,
    clear_scene_keep_addons,
    create_shared_materials,
    ensure_collection,
    finalize_mesh,
)
from mods.OOPS_Parts.mk3_lander.zones.aft_patio import build_aft_patio
from mods.OOPS_Parts.mk3_lander.zones.contracts import CONTRACTS, ZoneContracts
from mods.OOPS_Parts.mk3_lander.zones.iva_cabin import build_iva_cabin
from mods.OOPS_Parts.mk3_lander.zones.outer_shell import build_outer_shell
from mods.OOPS_Parts.mk3_lander.zones.roof_and_rcs import build_roof_and_rcs
from mods.OOPS_Parts.mk3_lander.zones.side_lockers import build_side_lockers


def _build_reference_context(
    p: Mk3LanderParams,
    mats: dict[str, bpy.types.Material],
    coll: bpy.types.Collection,
) -> dict[str, bpy.types.Object]:
    """Toggleable ghost 3.75 m descent stage tank beneath node_stack_bottom for stack-fit checks."""
    bm_t = bmesh.new()
    add_cyl(bm_t, p.lander_radius, p.lander_radius, 1.800, center=(0.0, 0.0, p.z_bottom - 0.900), segments=64, mat_idx=0)
    add_hollow_ring(bm_t, p.lander_radius - 0.05, p.lander_radius + 0.015, p.z_bottom - 0.08, p.z_bottom, segments=64, mat_idx=1)
    obj_tank = finalize_mesh("Ref_LanderTank_375", bm_t, coll, [mats["ref_ghost"], mats["alu_satin"]])
    return {"Ref_LanderTank_375": obj_tank}


def _apply_strut_transform(obj_barrel: bpy.types.Object, obj_rod: bpy.types.Object, st: StrutState) -> None:
    obj_barrel.location = Vector(st.anchor_fixed)
    obj_barrel.rotation_quaternion = Quaternion(basis_to_quaternion(st.barrel_basis))
    obj_rod.location = Vector(st.anchor_moving)
    obj_rod.rotation_quaternion = Quaternion(basis_to_quaternion(st.rod_basis))


def clear_mechanism_fcurves(scene_info: dict[str, object]) -> None:
    colls: dict[str, bpy.types.Collection] = scene_info["collections"]  # type: ignore[assignment]
    for obj in colls["Variant_Lander"].objects:
        if obj.animation_data is not None:
            obj.animation_data_clear()


def pose_mk3_mechanisms(
    scene_info: dict[str, object],
    *,
    locker_angle_deg: float,
    porch_angle_deg: float,
    frame: int | None = None,
) -> None:
    p: Mk3LanderParams = scene_info["params"]  # type: ignore[assignment]
    lockers: dict[str, object] = scene_info["lockers"]  # type: ignore[assignment]
    patio: dict[str, object] = scene_info["patio"]  # type: ignore[assignment]

    door_pivots: dict[tuple[int, int], bpy.types.Object] = lockers["door_pivots"]  # type: ignore[assignment]
    for (side, leaf_sign), piv in door_pivots.items():
        piv.rotation_euler = Euler((0.0, 0.0, math.radians(side * leaf_sign * locker_angle_deg)), "XYZ")
        if frame is not None:
            piv.keyframe_insert(data_path="rotation_euler", frame=frame)

    locker_stays: list[tuple[int, int, float, bpy.types.Object, bpy.types.Object]] = lockers["locker_stays"]  # type: ignore[assignment]
    for side, leaf_sign, zs, bar_obj, rod_obj in locker_stays:
        st = solve_locker_stay(locker_angle_deg, side, leaf_sign, zs, p)
        _apply_strut_transform(bar_obj, rod_obj, st)
        if frame is not None:
            for obj in (bar_obj, rod_obj):
                obj.keyframe_insert(data_path="location", frame=frame)
                obj.keyframe_insert(data_path="rotation_quaternion", frame=frame)

    porch_pivot: bpy.types.Object = patio["porch_pivot"]  # type: ignore[assignment]
    porch_pivot.rotation_euler = Euler((math.radians(-porch_angle_deg), 0.0, 0.0), "XYZ")
    if frame is not None:
        porch_pivot.keyframe_insert(data_path="rotation_euler", frame=frame)

    porch_stays: list[tuple[int, bpy.types.Object, bpy.types.Object]] = patio["porch_stays"]  # type: ignore[assignment]
    for side, pb_obj, pr_obj in porch_stays:
        st = solve_porch_stay(porch_angle_deg, side, p)
        _apply_strut_transform(pb_obj, pr_obj, st)
        if frame is not None:
            for obj in (pb_obj, pr_obj):
                obj.keyframe_insert(data_path="location", frame=frame)
                obj.keyframe_insert(data_path="rotation_quaternion", frame=frame)


def _set_coll_visible(coll: bpy.types.Collection, visible: bool) -> None:
    coll.hide_viewport = not visible
    coll.hide_render = not visible
    for obj in coll.objects:
        if coll.name == "IVA_Props" and visible and obj.get("_is_ksp_collider", False):
            continue
        obj.hide_viewport = not visible
        obj.hide_render = not visible


def _set_obj_visible(obj: bpy.types.Object | None, visible: bool) -> None:
    if obj is None:
        return
    obj.hide_viewport = not visible
    obj.hide_render = not visible


def set_mk3_variant(
    scene_info: dict[str, object],
    *,
    show_rcs: bool = True,
    show_iva: bool = True,
    show_kerbals: bool = False,
    show_ref_tank: bool = False,
    iva_cutaway: bool = False,
    section_plan: bool = False,
) -> None:
    colls: dict[str, bpy.types.Collection] = scene_info["collections"]  # type: ignore[assignment]
    shells: dict[str, bpy.types.Object] = scene_info["shells"]  # type: ignore[assignment]
    lockers: dict[str, object] = scene_info["lockers"]  # type: ignore[assignment]
    patio: dict[str, object] = scene_info["patio"]  # type: ignore[assignment]
    roof_rcs: dict[str, bpy.types.Object] = scene_info["roof_rcs"]  # type: ignore[assignment]
    iva: dict[str, object] = scene_info["iva"]  # type: ignore[assignment]
    ref_objs: dict[str, bpy.types.Object] = scene_info["ref"]  # type: ignore[assignment]
    mats: dict[str, bpy.types.Material] = scene_info["materials"]  # type: ignore[assignment]

    _set_coll_visible(colls["Core_Shared"], True)
    _set_coll_visible(colls["Variant_Lander"], not iva_cutaway)
    _set_coll_visible(colls["Hardware_RCS_Lander"], show_rcs and not iva_cutaway)
    # Toggle flush ReStock-White RCS pocket blanking covers on when B9 Clean / No RCS is active!
    _set_obj_visible(shells.get("Lander_RCSBlankCovers"), (not show_rcs) and (not iva_cutaway))
    _set_coll_visible(colls["IVA_Unified"], show_iva)
    _set_coll_visible(colls["IVA_Props"], show_iva)
    _set_coll_visible(colls["IVA_Kerbals"], show_kerbals)

    _set_obj_visible(roof_rcs.get("Core_TopHatchCollar"), not (iva_cutaway or section_plan))

    if section_plan:
        _set_obj_visible(shells.get("Lander_UpperCrown"), False)
        _set_obj_visible(lockers.get("upper"), False)  # type: ignore[arg-type]
        _set_obj_visible(patio.get("alcove_upper"), False)  # type: ignore[arg-type]
        _set_obj_visible(roof_rcs.get("Lander_RoofDeck"), False)
        _set_obj_visible(iva.get("ceiling"), False)  # type: ignore[arg-type]
        _set_obj_visible(shells.get("Core_PressureVessel"), False)
        _set_obj_visible(shells.get("Core_NosePanels"), False)
        _set_obj_visible(shells.get("Core_WindowGlass"), False)

        def _is_ceiling_tree(o: bpy.types.Object) -> bool:
            cur: bpy.types.Object | None = o
            while cur is not None:
                if cur.get("is_ceiling", False) or any(k in cur.name.lower() for k in ("hatch_top", "light_tube", "overhead")):
                    return True
                cur = cur.parent
            return False

        for obj in colls["IVA_Props"].objects:
            if _is_ceiling_tree(obj):
                _set_obj_visible(obj, False)
    else:
        _set_obj_visible(iva.get("ceiling"), show_iva)  # type: ignore[arg-type]
        _set_obj_visible(shells.get("Core_PressureVessel"), True)
        _set_obj_visible(shells.get("Core_NosePanels"), True)
        _set_obj_visible(shells.get("Core_WindowGlass"), True)
        if iva_cutaway:
            for obj in colls["IVA_Props"].objects:
                cur: bpy.types.Object | None = obj
                while cur is not None:
                    if "hatch_top" in cur.name.lower():
                        _set_obj_visible(obj, False)
                        break
                    cur = cur.parent

    glass_obj = shells.get("Core_WindowGlass")
    if glass_obj is not None and glass_obj.data.materials:
        glass_obj.data.materials[0] = mats["window_clear"] if iva_cutaway else mats["window_glass"]

    _set_obj_visible(ref_objs.get("Ref_LanderTank_375"), show_ref_tank)


def build_mk3_scene(
    p: Mk3LanderParams = MK3_PARAMS,
    c: ZoneContracts = CONTRACTS,
    *,
    clear_scene: bool = True,
    keyframe_animation: bool = True,
    write_prop_manifest: Path | None = None,
    pbr_decal_paths: dict[str, Path] | None = None,
) -> dict[str, object]:
    """Assemble all 5 modular Lander zones into a unified Blender 4.2.9 LTS scene."""
    if clear_scene:
        clear_scene_keep_addons()

    scene = bpy.context.scene
    scene.unit_settings.system = "METRIC"
    scene.unit_settings.scale_length = 1.0

    mats = create_shared_materials()
    if pbr_decal_paths is not None:
        from mods.OOPS_Parts.mk3_lander.materials_pbr import upgrade_materials_to_phase2_pbr

        upgrade_materials_to_phase2_pbr(mats, pbr_decal_paths)
    root_coll = ensure_collection("Mk3_Lander_Can")
    colls = {
        "Core_Shared": ensure_collection("Core_Shared", root_coll),
        "Variant_Lander": ensure_collection("Variant_Lander", root_coll),
        "Hardware_RCS_Lander": ensure_collection("Hardware_RCS_Lander", root_coll),
        "IVA_Unified": ensure_collection("IVA_Unified", root_coll),
        "IVA_Props": ensure_collection("IVA_Props", root_coll),
        "IVA_Kerbals": ensure_collection("IVA_Kerbals", root_coll),
        "Ref_Context": ensure_collection("Ref_Context", root_coll),
    }

    shells = build_outer_shell(p, c, mats, colls)
    lockers = build_side_lockers(p, c, mats, colls["Variant_Lander"])
    patio = build_aft_patio(p, c, mats, colls["Core_Shared"], colls["Variant_Lander"])
    roof_rcs = build_roof_and_rcs(p, c, mats, colls)
    iva = build_iva_cabin(p, c, mats, colls)
    ref = _build_reference_context(p, mats, colls["Ref_Context"])

    for obj in colls["IVA_Props"].objects:
        if obj.hide_render:
            obj["_is_ksp_collider"] = True

    if write_prop_manifest is not None:
        write_prop_manifest.parent.mkdir(parents=True, exist_ok=True)
        write_prop_manifest.write_text(json.dumps(iva.get("prop_records", []), indent=2), encoding="utf-8")

    scene_info: dict[str, object] = {
        "params": p,
        "contracts": c,
        "materials": mats,
        "collections": colls,
        "shells": shells,
        "lockers": lockers,
        "patio": patio,
        "roof_rcs": roof_rcs,
        "iva": iva,
        "ref": ref,
    }

    if keyframe_animation:
        scene.frame_start = 0
        scene.frame_end = 100
        for f in range(0, 101, 2):
            u = f / 100.0
            pose_mk3_mechanisms(
                scene_info,
                locker_angle_deg=u * p.locker_door_max_deg,
                porch_angle_deg=u * p.porch_max_deg,
                frame=f,
            )
        for obj in colls["Variant_Lander"].objects:
            if obj.animation_data and obj.animation_data.action:
                for fcu in obj.animation_data.action.fcurves:
                    for kp in fcu.keyframe_points:
                        kp.interpolation = "LINEAR"

    pose_mk3_mechanisms(scene_info, locker_angle_deg=0.0, porch_angle_deg=0.0)
    set_mk3_variant(scene_info, show_rcs=True, show_iva=True, show_kerbals=False)
    return scene_info
