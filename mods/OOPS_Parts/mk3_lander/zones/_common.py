"""Shared high-craft Blender 4.2.9 LTS BMesh modeling primitives, AgX studio materials,
and battle-tested ``io_object_mu`` real KSP prop importer for all 5 Mk3 Lander Can zones.

Blender 4.2 LTS rules enforced across all zones:
  - Zero ``mesh.use_auto_smooth`` (smooth polygon shading + EDGE_SPLIT 34 deg on hard metal).
  - ``recalc_face_normals`` + ``normal_update`` before every bevel; ``f.is_valid`` guards.
  - Principled BSDF v2 socket names only.
  - ``clear_scene_keep_addons()`` instead of ``read_factory_settings()`` so ``io_object_mu``
    RNA properties stay intact when importing real KSP ``.mu`` IVA props.
"""

from __future__ import annotations

import math
from pathlib import Path
from typing import Any, Sequence

import addon_utils  # type: ignore[import-not-found]
import bmesh  # type: ignore[import-not-found]
import bpy  # type: ignore[import-not-found]
from mathutils import Euler, Matrix, Quaternion, Vector  # type: ignore[import-not-found]
import numpy as np


_MU_ADDON_ENABLED = False
_TEX_CACHE: dict[tuple[str, bool, bool], bpy.types.Image] = {}


def ensure_io_object_mu() -> None:
    global _MU_ADDON_ENABLED
    if not _MU_ADDON_ENABLED:
        addon_utils.enable("io_object_mu", default_set=False, persistent=False)
        _MU_ADDON_ENABLED = True


def clear_scene_keep_addons() -> None:
    """Reset Blender scene cleanly without stripping registered ``io_object_mu`` RNA classes."""
    _TEX_CACHE.clear()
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


# ---------------------------------------------------------------------------
# High-Craft Shared Phase 1 Studio Materials (ReStock White Palette + IVA)
# ---------------------------------------------------------------------------


def make_mat(
    name: str,
    color: tuple[float, float, float],
    *,
    metallic: float = 0.0,
    roughness: float = 0.45,
    specular: float = 0.42,
    coat: float = 0.0,
    transmission: float = 0.0,
    ior: float = 1.48,
    emission: tuple[float, float, float] | None = None,
    emission_strength: float = 0.0,
    alpha: float = 1.0,
) -> bpy.types.Material:
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    bsdf = mat.node_tree.nodes.get("Principled BSDF")
    if bsdf is not None:
        if "Base Color" in bsdf.inputs:
            bsdf.inputs["Base Color"].default_value = (*color, 1.0)
        if "Metallic" in bsdf.inputs:
            bsdf.inputs["Metallic"].default_value = metallic
        if "Roughness" in bsdf.inputs:
            bsdf.inputs["Roughness"].default_value = roughness
        if "Specular IOR Level" in bsdf.inputs:
            bsdf.inputs["Specular IOR Level"].default_value = specular
        if "Coat Weight" in bsdf.inputs:
            bsdf.inputs["Coat Weight"].default_value = coat
        if "Transmission Weight" in bsdf.inputs and transmission > 0.0:
            bsdf.inputs["Transmission Weight"].default_value = transmission
        if "IOR" in bsdf.inputs:
            bsdf.inputs["IOR"].default_value = ior
        if "Alpha" in bsdf.inputs and alpha < 1.0:
            bsdf.inputs["Alpha"].default_value = alpha
        if emission is not None and "Emission Color" in bsdf.inputs:
            bsdf.inputs["Emission Color"].default_value = (*emission, 1.0)
            if "Emission Strength" in bsdf.inputs:
                bsdf.inputs["Emission Strength"].default_value = emission_strength
    return mat


def create_shared_materials() -> dict[str, bpy.types.Material]:
    """Master material dictionary shared across all 5 zone builders."""
    return {
        # Clean, bright, genuinely matte ReStock Aerospace White (high roughness, low specular, zero beige cast)
        "white_hull": make_mat("Mat_ReStock_White", (0.84, 0.85, 0.86), metallic=0.0, roughness=0.78, specular=0.19),
        "white_panel_alt": make_mat("Mat_ReStock_WhiteAlt", (0.68, 0.70, 0.72), metallic=0.0, roughness=0.80, specular=0.20),
        # Hard-anodized gunmetal structural frames, window castings, collars (#353940)
        "gunmetal": make_mat("Mat_Gunmetal_Frame", (0.062, 0.070, 0.082), metallic=0.68, roughness=0.36),
        "gunmetal_dark": make_mat("Mat_Gunmetal_Dark", (0.036, 0.040, 0.048), metallic=0.58, roughness=0.44),
        # Machined 7075 aluminum collars, orthogrid ribs, tie-down rails, racks
        "alu_satin": make_mat("Mat_7075_Aluminum", (0.50, 0.53, 0.57), metallic=0.86, roughness=0.30),
        "alu_bright": make_mat("Mat_7075_Bright", (0.72, 0.75, 0.79), metallic=0.92, roughness=0.22),
        "orthogrid_pocket": make_mat("Mat_Orthogrid_Pocket", (0.14, 0.16, 0.19), metallic=0.74, roughness=0.44),
        # Titanium Ti-6Al-4V RCS bells, hinge knuckles, stone-guard mesh
        "titanium": make_mat("Mat_Ti64", (0.26, 0.28, 0.32), metallic=0.88, roughness=0.28),
        "titanium_blued": make_mat("Mat_Ti64_HeatTint", (0.15, 0.17, 0.24), metallic=0.90, roughness=0.26),
        # Dark pyrolytic-graphite RCS blast dish, elastomer gaskets, rubber seals
        "graphite": make_mat("Mat_Pyrolytic_Graphite", (0.018, 0.020, 0.024), metallic=0.06, roughness=0.80, specular=0.18),
        "rubber_seal": make_mat("Mat_EPDM_Seal", (0.016, 0.018, 0.020), metallic=0.0, roughness=0.88, specular=0.14),
        # Mirror-chrome hydraulic actuator rods & braided stainless hoses
        "chrome": make_mat("Mat_Chrome_Rod", (0.88, 0.90, 0.93), metallic=0.98, roughness=0.10),
        "braided_steel": make_mat("Mat_Braided_Steel", (0.36, 0.38, 0.41), metallic=0.90, roughness=0.38),
        # Safety caution amber-yellow (#D9A726) grab bars, caution stripes, drone pad target
        "caution_yellow": make_mat("Mat_Caution_Yellow", (0.80, 0.45, 0.03), metallic=0.16, roughness=0.36),
        "copper_gold": make_mat("Mat_Copper_Gold", (0.78, 0.42, 0.11), metallic=0.90, roughness=0.28),
        # Exterior cockpit glass (dark reflective spacecraft glazing w/ subtle warm interior tint) & cutaway clear glass
        "window_glass": make_mat(
            "Mat_Window_Glass",
            (0.015, 0.028, 0.044),
            metallic=0.12,
            roughness=0.04,
            specular=0.82,
            coat=1.0,
            emission=(1.0, 0.72, 0.36),
            emission_strength=0.22,
        ),
        "window_clear": make_mat(
            "Mat_Window_Clear", (0.28, 0.42, 0.56), metallic=0.0, roughness=0.04, specular=0.22, alpha=0.06
        ),
        # Clear glass / acrylic for mason jar & hinged DO NOT TOUCH MECHJEB switch cover
        "clear_glass": make_mat(
            "Mat_Clear_Glass", (0.86, 0.94, 0.96), metallic=0.0, roughness=0.06, coat=0.90, alpha=0.26
        ),
        "clear_acrylic": make_mat(
            "Mat_Clear_Acrylic", (0.90, 0.95, 1.0), metallic=0.0, roughness=0.08, coat=0.85, alpha=0.30
        ),
        # LED emitters
        "led_cool": make_mat(
            "Mat_LED_Cool", (0.94, 0.97, 1.0), roughness=0.16, emission=(0.88, 0.95, 1.0), emission_strength=4.2
        ),
        "led_warm": make_mat(
            "Mat_LED_Warm", (1.0, 0.90, 0.72), roughness=0.16, emission=(1.0, 0.86, 0.58), emission_strength=3.4
        ),
        "led_amber": make_mat(
            "Mat_LED_Amber", (1.0, 0.54, 0.06), roughness=0.20, emission=(1.0, 0.52, 0.06), emission_strength=3.4
        ),
        "led_green": make_mat(
            "Mat_LED_Green", (0.12, 0.92, 0.36), roughness=0.18, emission=(0.12, 0.95, 0.38), emission_strength=3.8
        ),
        # Umbilical color codes (concept_02 P4B: PWR red, MP blue, DATA amber, ECS green)
        "code_red": make_mat("Mat_Code_Red", (0.76, 0.08, 0.06), metallic=0.22, roughness=0.34),
        "code_blue": make_mat("Mat_Code_Blue", (0.07, 0.32, 0.78), metallic=0.22, roughness=0.34),
        "code_cyan": make_mat("Mat_Code_Cyan", (0.08, 0.64, 0.86), metallic=0.22, roughness=0.34),
        "code_amber": make_mat("Mat_Code_Amber", (0.86, 0.44, 0.04), metallic=0.22, roughness=0.34),
        "code_green": make_mat("Mat_Code_Green", (0.12, 0.64, 0.22), metallic=0.22, roughness=0.34),
        # IVA interior & Easter egg craft materials
        "iva_quilt": make_mat("Mat_IVA_QuiltedLiner", (0.66, 0.65, 0.61), metallic=0.0, roughness=0.80),
        "iva_console": make_mat("Mat_IVA_Console", (0.048, 0.054, 0.064), metallic=0.24, roughness=0.50),
        "iva_floor": make_mat("Mat_IVA_Floor", (0.058, 0.062, 0.068), metallic=0.18, roughness=0.64),
        "iva_mfd_green": make_mat(
            "Mat_IVA_MFD_Green", (0.04, 0.16, 0.08), roughness=0.16, emission=(0.14, 0.88, 0.42), emission_strength=2.2
        ),
        "iva_mfd_cyan": make_mat(
            "Mat_IVA_MFD_Cyan", (0.04, 0.14, 0.20), roughness=0.16, emission=(0.18, 0.72, 1.0), emission_strength=2.2
        ),
        "iva_suit_orange": make_mat("Mat_EVA_Suit_Orange", (0.86, 0.28, 0.04), roughness=0.56),
        "duna_soil": make_mat("Mat_Duna_Soil", (0.46, 0.15, 0.05), roughness=0.92),
        "sticky_yellow": make_mat("Mat_Sticky_Yellow", (0.94, 0.80, 0.12), roughness=0.72),
        "sticky_blue": make_mat("Mat_Sticky_Blue", (0.36, 0.72, 0.94), roughness=0.72),
        "sticky_pink": make_mat("Mat_Sticky_Pink", (0.94, 0.46, 0.62), roughness=0.72),
        "masking_tape": make_mat("Mat_Masking_Tape", (0.82, 0.70, 0.44), roughness=0.68),
        "duct_tape": make_mat("Mat_Duct_Tape", (0.52, 0.55, 0.58), metallic=0.45, roughness=0.42),
        "polaroid_frame": make_mat("Mat_Polaroid_Frame", (0.86, 0.86, 0.84), roughness=0.40),
        "polaroid_blue": make_mat("Mat_Polaroid_Kerbin", (0.10, 0.34, 0.68), roughness=0.30),
        "polaroid_mint": make_mat("Mat_Polaroid_Minmus", (0.32, 0.64, 0.56), roughness=0.30),
        "kerbal_skin": make_mat("Mat_Kerbal_Green", (0.34, 0.62, 0.18), roughness=0.50),
        "kerbal_suit": make_mat("Mat_Kerbal_FlightSuit", (0.20, 0.24, 0.30), roughness=0.62),
        "ref_ghost": make_mat("Mat_Ref_Ghost", (0.11, 0.14, 0.18), metallic=0.20, roughness=0.62),
        "ref_tire": make_mat("Mat_Ref_Tire", (0.036, 0.038, 0.042), metallic=0.10, roughness=0.86),
    }


# ---------------------------------------------------------------------------
# Collection & Mesh Finalization Helpers
# ---------------------------------------------------------------------------


def ensure_collection(name: str, parent: bpy.types.Collection | None = None) -> bpy.types.Collection:
    coll = bpy.data.collections.new(name)
    if parent is None:
        bpy.context.scene.collection.children.link(coll)
    else:
        parent.children.link(coll)
    return coll


def set_faces_mat(faces: Sequence[bmesh.types.BMFace], mat_idx: int) -> None:
    for f in faces:
        if f.is_valid:
            f.material_index = mat_idx


def finalize_mesh(
    name: str,
    bm: bmesh.types.BMesh,
    collection: bpy.types.Collection,
    materials: Sequence[bpy.types.Material],
    *,
    split_angle_deg: float = 34.0,
    use_edge_split: bool = True,
    subsurf_levels: int = 0,
) -> bpy.types.Object:
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    mesh = bpy.data.meshes.new(name)
    bm.to_mesh(mesh)
    bm.free()
    for m in materials:
        mesh.materials.append(m)
    if len(mesh.polygons) > 0:
        mesh.polygons.foreach_set("use_smooth", [True] * len(mesh.polygons))
    mesh.update()
    obj = bpy.data.objects.new(name, mesh)
    collection.objects.link(obj)
    if subsurf_levels > 0:
        ss = obj.modifiers.new(name="Subsurf", type="SUBSURF")
        ss.levels = subsurf_levels
        ss.render_levels = subsurf_levels
    elif use_edge_split:
        mod = obj.modifiers.new(name="EdgeSplit", type="EDGE_SPLIT")
        mod.use_edge_angle = True
        mod.split_angle = math.radians(split_angle_deg)
    return obj


# ---------------------------------------------------------------------------
# High-Detail BMesh Sculpting Primitives
# ---------------------------------------------------------------------------


def add_box(
    bm: bmesh.types.BMesh,
    size_xyz: tuple[float, float, float],
    center: tuple[float, float, float] = (0.0, 0.0, 0.0),
    *,
    rot_mat: Matrix | None = None,
    bevel: float = 0.0,
    bevel_segments: int = 2,
    mat_idx: int = 0,
) -> None:
    sx, sy, sz = size_xyz
    xf = (
        Matrix.Translation(Vector(center))
        @ (rot_mat if rot_mat is not None else Matrix.Identity(4))
        @ Matrix.Diagonal((sx, sy, sz, 1.0))
    )
    res = bmesh.ops.create_cube(bm, size=1.0, matrix=xf)
    verts = res["verts"]
    faces = list({f for v in verts for f in v.link_faces})
    bmesh.ops.recalc_face_normals(bm, faces=faces)
    bm.normal_update()
    if bevel > 0.0:
        edges = list({e for f in faces for e in f.edges if e.is_valid})
        b_res = bmesh.ops.bevel(
            bm,
            geom=edges,
            offset=bevel,
            segments=bevel_segments,
            affect="EDGES",
            clamp_overlap=True,
        )
        # In Blender 4.2, bmesh.ops.bevel returns only newly generated bevel strips in b_res["faces"];
        # walk b_res["verts"] -> link_faces as well so the 6 shrunken flat cube faces also get mat_idx!
        bevel_faces: set[bmesh.types.BMFace] = {f for f in faces if f.is_valid}
        for g in b_res.get("faces", ()):
            if isinstance(g, bmesh.types.BMFace) and g.is_valid:
                bevel_faces.add(g)
        for v in b_res.get("verts", ()):
            if isinstance(v, bmesh.types.BMVert) and v.is_valid:
                for lf in v.link_faces:
                    if lf.is_valid:
                        bevel_faces.add(lf)
        faces = list(bevel_faces)
    set_faces_mat(faces, mat_idx)


def add_cyl(
    bm: bmesh.types.BMesh,
    radius1: float,
    radius2: float,
    depth: float,
    center: tuple[float, float, float] = (0.0, 0.0, 0.0),
    *,
    segments: int = 32,
    rot_mat: Matrix | None = None,
    mat_idx: int = 0,
    cap_ends: bool = True,
) -> None:
    xf = Matrix.Translation(Vector(center)) @ (rot_mat if rot_mat is not None else Matrix.Identity(4))
    res = bmesh.ops.create_cone(
        bm,
        cap_ends=cap_ends,
        cap_tris=False,
        segments=segments,
        radius1=radius1,
        radius2=radius2,
        depth=depth,
        matrix=xf,
    )
    verts = res["verts"]
    faces = list({f for v in verts for f in v.link_faces})
    bmesh.ops.recalc_face_normals(bm, faces=faces)
    bm.normal_update()
    set_faces_mat(faces, mat_idx)


def add_lathe(
    bm: bmesh.types.BMesh,
    profile_rz: Sequence[tuple[float, float]],
    *,
    segments: int = 32,
    center: tuple[float, float, float] = (0.0, 0.0, 0.0),
    rot_mat: Matrix | None = None,
    mat_idx: int = 0,
    cap_bottom: bool = False,
    cap_top: bool = False,
    closed_profile: bool = False,
) -> None:
    """Revolve a 2D ``(radius, z)`` profile around local +Z (ideal for De Laval nozzles, jars, mugs, helmets)."""
    xf = Matrix.Translation(Vector(center)) @ (rot_mat if rot_mat is not None else Matrix.Identity(4))
    rings: list[list[bmesh.types.BMVert]] = []
    for r, z in profile_rz:
        rr = max(1e-5, r)
        ring = []
        for i in range(segments):
            ang = 2.0 * math.pi * i / float(segments)
            p = xf @ Vector((rr * math.cos(ang), rr * math.sin(ang), z))
            ring.append(bm.verts.new(p))
        rings.append(ring)

    created: list[bmesh.types.BMFace] = []
    n_r = len(rings)
    n_spans = n_r if closed_profile else n_r - 1
    for k in range(n_spans):
        r0 = rings[k]
        r1 = rings[(k + 1) % n_r]
        for i in range(segments):
            j = (i + 1) % segments
            try:
                created.append(bm.faces.new([r0[i], r0[j], r1[j], r1[i]]))
            except ValueError:
                pass

    if cap_bottom and len(rings) >= 1:
        try:
            created.append(bm.faces.new(list(reversed(rings[0]))))
        except ValueError:
            pass
    if cap_top and len(rings) >= 1:
        try:
            created.append(bm.faces.new(list(rings[-1])))
        except ValueError:
            pass

    bmesh.ops.recalc_face_normals(bm, faces=created)
    set_faces_mat(created, mat_idx)


def rounded_rect_loop_2d(
    width: float,
    height: float,
    corner_r: float,
    *,
    corner_segs: int = 5,
) -> list[tuple[float, float]]:
    """Return CCW 2D ``(x, y)`` loop for a rounded rectangle centered at origin."""
    hw = 0.5 * width
    hh = 0.5 * height
    r = max(1e-4, min(corner_r, hw - 1e-4, hh - 1e-4))
    centers = (
        (+hw - r, +hh - r, 0.0, 0.5 * math.pi),
        (-hw + r, +hh - r, 0.5 * math.pi, math.pi),
        (-hw + r, -hh + r, math.pi, 1.5 * math.pi),
        (+hw - r, -hh + r, 1.5 * math.pi, 2.0 * math.pi),
    )
    pts: list[tuple[float, float]] = []
    for cx, cy, a0, a1 in centers:
        for k in range(corner_segs + 1):
            a = a0 + (a1 - a0) * k / float(corner_segs)
            pts.append((cx + r * math.cos(a), cy + r * math.sin(a)))
    return pts


def add_rounded_rect_plate(
    bm: bmesh.types.BMesh,
    width: float,
    height: float,
    thickness: float,
    corner_r: float,
    *,
    center: tuple[float, float, float] = (0.0, 0.0, 0.0),
    rot_mat: Matrix | None = None,
    corner_segs: int = 5,
    chamfer: float = 0.0,
    mat_idx: int = 0,
) -> None:
    """Solid extruded rounded-rect plate (local X=width, Y=height, Z=thickness) with optional front chamfer."""
    xf = Matrix.Translation(Vector(center)) @ (rot_mat if rot_mat is not None else Matrix.Identity(4))
    outer = rounded_rect_loop_2d(width, height, corner_r, corner_segs=corner_segs)
    hz = 0.5 * thickness
    n = len(outer)

    v_bot = [bm.verts.new(xf @ Vector((x, y, -hz))) for x, y in outer]
    created: list[bmesh.types.BMFace] = []

    if chamfer > 1e-4 and chamfer < min(0.45 * width, 0.45 * height, 0.48 * thickness):
        inner = rounded_rect_loop_2d(width - 2.0 * chamfer, height - 2.0 * chamfer, max(1e-3, corner_r - chamfer), corner_segs=corner_segs)
        v_mid = [bm.verts.new(xf @ Vector((x, y, hz - chamfer))) for x, y in outer]
        v_top = [bm.verts.new(xf @ Vector((x, y, hz))) for x, y in inner]
        for i in range(n):
            j = (i + 1) % n
            for vs in ([v_bot[i], v_bot[j], v_mid[j], v_mid[i]], [v_mid[i], v_mid[j], v_top[j], v_top[i]]):
                try:
                    created.append(bm.faces.new(vs))
                except ValueError:
                    pass
        try:
            created.append(bm.faces.new(list(reversed(v_bot))))
            created.append(bm.faces.new(v_top))
        except ValueError:
            pass
    else:
        v_top = [bm.verts.new(xf @ Vector((x, y, hz))) for x, y in outer]
        for i in range(n):
            j = (i + 1) % n
            try:
                created.append(bm.faces.new([v_bot[i], v_bot[j], v_top[j], v_top[i]]))
            except ValueError:
                pass
        try:
            created.append(bm.faces.new(list(reversed(v_bot))))
            created.append(bm.faces.new(v_top))
        except ValueError:
            pass

    bmesh.ops.recalc_face_normals(bm, faces=created)
    set_faces_mat(created, mat_idx)


def add_rounded_rect_frame(
    bm: bmesh.types.BMesh,
    outer_w: float,
    outer_h: float,
    inner_w: float,
    inner_h: float,
    depth: float,
    outer_r: float,
    inner_r: float,
    *,
    center: tuple[float, float, float] = (0.0, 0.0, 0.0),
    rot_mat: Matrix | None = None,
    corner_segs: int = 5,
    front_bevel_inset: float = 0.0,
    mat_idx: int = 0,
) -> None:
    """Hollow beveled rounded-rect bezel/frame (local X=W, Y=H, Z=depth from -depth/2 to +depth/2)."""
    xf = Matrix.Translation(Vector(center)) @ (rot_mat if rot_mat is not None else Matrix.Identity(4))
    out_2d = rounded_rect_loop_2d(outer_w, outer_h, outer_r, corner_segs=corner_segs)
    in_2d = rounded_rect_loop_2d(inner_w, inner_h, inner_r, corner_segs=corner_segs)
    hz = 0.5 * depth
    n = len(out_2d)

    bo = [bm.verts.new(xf @ Vector((x, y, -hz))) for x, y in out_2d]
    bi = [bm.verts.new(xf @ Vector((x, y, -hz))) for x, y in in_2d]
    if front_bevel_inset > 1e-4:
        fo_2d = rounded_rect_loop_2d(
            max(inner_w + 0.004, outer_w - 2.0 * front_bevel_inset),
            max(inner_h + 0.004, outer_h - 2.0 * front_bevel_inset),
            max(1e-3, outer_r - front_bevel_inset),
            corner_segs=corner_segs,
        )
        fo = [bm.verts.new(xf @ Vector((x, y, +hz))) for x, y in fo_2d]
    else:
        fo = [bm.verts.new(xf @ Vector((x, y, +hz))) for x, y in out_2d]
    fi = [bm.verts.new(xf @ Vector((x, y, +hz))) for x, y in in_2d]

    created: list[bmesh.types.BMFace] = []
    for i in range(n):
        j = (i + 1) % n
        for vs in (
            [bo[i], bo[j], fo[j], fo[i]],  # Outer chamfered rim
            [fi[i], fi[j], bi[j], bi[i]],  # Inner aperture bore
            [fo[i], fo[j], fi[j], fi[i]],  # Front face
            [bi[i], bi[j], bo[j], bo[i]],  # Back face
        ):
            try:
                created.append(bm.faces.new(vs))
            except ValueError:
                pass
    bmesh.ops.recalc_face_normals(bm, faces=created)
    set_faces_mat(created, mat_idx)


def add_hollow_ring(
    bm: bmesh.types.BMesh,
    r_inner: float,
    r_outer: float,
    z0: float,
    z1: float,
    *,
    segments: int = 64,
    az_start_deg: float = 0.0,
    az_end_deg: float = 360.0,
    mat_idx: int = 0,
    rot_mat: Matrix | None = None,
    offset: tuple[float, float, float] = (0.0, 0.0, 0.0),
) -> None:
    full = abs((az_end_deg - az_start_deg) - 360.0) < 1e-4
    n_steps = max(3, segments)
    n_pts = n_steps if full else n_steps + 1
    xf = Matrix.Translation(Vector(offset)) @ (rot_mat if rot_mat is not None else Matrix.Identity(4))

    bo, bi, to, ti = [], [], [], []
    for i in range(n_pts):
        t = i / float(n_steps)
        az = math.radians(az_start_deg + t * (az_end_deg - az_start_deg))
        sx, cy = math.sin(az), math.cos(az)
        bo.append(bm.verts.new(xf @ Vector((r_outer * sx, r_outer * cy, z0))))
        bi.append(bm.verts.new(xf @ Vector((r_inner * sx, r_inner * cy, z0))))
        to.append(bm.verts.new(xf @ Vector((r_outer * sx, r_outer * cy, z1))))
        ti.append(bm.verts.new(xf @ Vector((r_inner * sx, r_inner * cy, z1))))

    created: list[bmesh.types.BMFace] = []
    for i in range(n_steps):
        j = (i + 1) % n_pts
        for vs in (
            [bo[i], bo[j], to[j], to[i]],
            [ti[i], ti[j], bi[j], bi[i]],
            [to[i], to[j], ti[j], ti[i]],
            [bi[i], bi[j], bo[j], bo[i]],
        ):
            try:
                created.append(bm.faces.new(vs))
            except ValueError:
                pass
    if not full:
        for vs in ([bi[0], ti[0], to[0], bo[0]], [bo[-1], to[-1], ti[-1], bi[-1]]):
            try:
                created.append(bm.faces.new(vs))
            except ValueError:
                pass
    bmesh.ops.recalc_face_normals(bm, faces=created)
    set_faces_mat(created, mat_idx)


def add_tube_segment(
    bm: bmesh.types.BMesh,
    p0: tuple[float, float, float],
    p1: tuple[float, float, float],
    radius: float,
    *,
    segments: int = 16,
    mat_idx: int = 0,
) -> None:
    v0, v1 = Vector(p0), Vector(p1)
    dv = v1 - v0
    length = dv.length
    if length < 1e-6:
        return
    mid = 0.5 * (v0 + v1)
    quat = dv.normalized().to_track_quat("Z", "Y")
    add_cyl(
        bm,
        radius,
        radius,
        length,
        center=(mid.x, mid.y, mid.z),
        segments=segments,
        rot_mat=quat.to_matrix().to_4x4(),
        mat_idx=mat_idx,
    )


def add_bent_tube(
    bm: bmesh.types.BMesh,
    pts: Sequence[tuple[float, float, float]],
    radius: float,
    *,
    segments: int = 14,
    mat_idx: int = 0,
) -> None:
    """Create a smooth multi-segment bent grab rail or harness tube with spherical elbow joints."""
    for i in range(len(pts) - 1):
        add_tube_segment(bm, pts[i], pts[i + 1], radius, segments=segments, mat_idx=mat_idx)
    for pt in pts[1:-1]:
        res = bmesh.ops.create_icosphere(bm, subdivisions=2, radius=radius * 1.02, matrix=Matrix.Translation(Vector(pt)))
        faces = list({f for v in res["verts"] for f in v.link_faces})
        set_faces_mat(faces, mat_idx)


def add_prism_quad(
    bm: bmesh.types.BMesh,
    corners: tuple[tuple[float, float, float], ...],
    normal: tuple[float, float, float],
    thickness: float,
    *,
    offset_along_normal: float = 0.0,
    mat_idx: int = 0,
) -> None:
    n = Vector(normal).normalized()
    front = [bm.verts.new(Vector(c) + n * offset_along_normal) for c in corners]
    back = [bm.verts.new(Vector(c) + n * (offset_along_normal - thickness)) for c in corners]
    created: list[bmesh.types.BMFace] = []
    for vs in (
        [front[0], front[1], front[2], front[3]],
        [back[3], back[2], back[1], back[0]],
        [front[0], back[0], back[1], front[1]],
        [front[1], back[1], back[2], front[2]],
        [front[2], back[2], back[3], front[3]],
        [front[3], back[3], back[0], front[0]],
    ):
        try:
            created.append(bm.faces.new(vs))
        except ValueError:
            pass
    bmesh.ops.recalc_face_normals(bm, faces=created)
    set_faces_mat(created, mat_idx)


def add_thick_quad_bridge(
    bm: bmesh.types.BMesh,
    p0: tuple[float, float, float],
    p1: tuple[float, float, float],
    p2: tuple[float, float, float],
    p3: tuple[float, float, float],
    thickness: float,
    *,
    inward_dir: tuple[float, float, float] | None = None,
    mat_idx: int = 0,
) -> None:
    v0, v1, v2, v3 = Vector(p0), Vector(p1), Vector(p2), Vector(p3)
    n = (v1 - v0).cross(v3 - v0)
    if n.length < 1e-8:
        n = (v2 - v1).cross(v0 - v1)
    if n.length < 1e-8:
        return
    n.normalize()
    if inward_dir is not None and n.dot(Vector(inward_dir)) > 0.0:
        n = -n
    add_prism_quad(bm, (p0, p1, p2, p3), (n.x, n.y, n.z), thickness, mat_idx=mat_idx)


def add_poly_slab_z(
    bm: bmesh.types.BMesh,
    pts_xy: Sequence[tuple[float, float]],
    z0: float,
    z1: float,
    *,
    mat_idx: int = 0,
) -> None:
    bot = [bm.verts.new(Vector((x, y, z0))) for x, y in pts_xy]
    top = [bm.verts.new(Vector((x, y, z1))) for x, y in pts_xy]
    created: list[bmesh.types.BMFace] = []
    n = len(pts_xy)
    try:
        created.append(bm.faces.new(list(reversed(bot))))
        created.append(bm.faces.new(list(top)))
    except ValueError:
        pass
    for i in range(n):
        j = (i + 1) % n
        try:
            created.append(bm.faces.new([bot[i], bot[j], top[j], top[i]]))
        except ValueError:
            pass
    bmesh.ops.recalc_face_normals(bm, faces=created)
    set_faces_mat(created, mat_idx)


def add_lofted_shell(
    bm: bmesh.types.BMesh,
    rings: Sequence[Sequence[tuple[float, float, float]]],
    *,
    mat_idx: int = 0,
    solid_thickness: float = 0.0,
) -> None:
    bm_rings = [[bm.verts.new(Vector(pt)) for pt in ring] for ring in rings]
    n_pts = len(bm_rings[0])
    created: list[bmesh.types.BMFace] = []
    for r_idx in range(len(bm_rings) - 1):
        r0, r1 = bm_rings[r_idx], bm_rings[r_idx + 1]
        for i in range(n_pts):
            j = (i + 1) % n_pts
            try:
                created.append(bm.faces.new([r0[i], r0[j], r1[j], r1[i]]))
            except ValueError:
                pass
    bmesh.ops.recalc_face_normals(bm, faces=created)
    if solid_thickness > 0.0:
        bmesh.ops.solidify(bm, geom=created, thickness=solid_thickness)
        created = list(bm.faces)
    set_faces_mat(created, mat_idx)


def add_decal_quad(
    bm: bmesh.types.BMesh,
    width: float,
    height: float,
    *,
    center: tuple[float, float, float],
    rot_mat: Matrix,
    mat_idx: int,
    uv_name: str = "DecalUV",
) -> None:
    """Create a flush UV-mapped decal quad (local X=width viewer-right, Y=height up, +Z outward)."""
    uv_layer = bm.loops.layers.uv.get(uv_name) or bm.loops.layers.uv.new(uv_name)
    xf = Matrix.Translation(Vector(center)) @ rot_mat
    hw, hh = 0.5 * width, 0.5 * height
    coords = ((-hw, -hh), (+hw, -hh), (+hw, +hh), (-hw, +hh))
    uvs = ((0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0))
    verts = [bm.verts.new(xf @ Vector((x, y, 0.0))) for x, y in coords]
    try:
        f = bm.faces.new(verts)
        f.material_index = mat_idx
        for loop, uv in zip(f.loops, uvs):
            loop[uv_layer].uv = uv
    except ValueError:
        pass


def add_decal_disc(
    bm: bmesh.types.BMesh,
    radius: float,
    *,
    center: tuple[float, float, float],
    rot_mat: Matrix,
    mat_idx: int,
    segments: int = 28,
    uv_name: str = "DecalUV",
) -> None:
    """Create a flush UV-mapped circular dial face (local +X right, +Y up, +Z outward)."""
    uv_layer = bm.loops.layers.uv.get(uv_name) or bm.loops.layers.uv.new(uv_name)
    xf = Matrix.Translation(Vector(center)) @ rot_mat
    vc = bm.verts.new(xf @ Vector((0.0, 0.0, 0.0)))
    ring_v: list[bmesh.types.BMVert] = []
    ring_uv: list[tuple[float, float]] = []
    for k in range(segments):
        a = 2.0 * math.pi * k / float(segments)
        ca, sa = math.cos(a), math.sin(a)
        ring_v.append(bm.verts.new(xf @ Vector((radius * ca, radius * sa, 0.0))))
        ring_uv.append((0.5 + 0.5 * ca, 0.5 + 0.5 * sa))
    for k in range(segments):
        k2 = (k + 1) % segments
        try:
            f = bm.faces.new([vc, ring_v[k], ring_v[k2]])
            f.material_index = mat_idx
            f.loops[0][uv_layer].uv = (0.5, 0.5)
            f.loops[1][uv_layer].uv = ring_uv[k]
            f.loops[2][uv_layer].uv = ring_uv[k2]
        except ValueError:
            pass


def add_curved_decal_strip(
    bm: bmesh.types.BMesh,
    radius: float,
    height: float,
    half_arc_deg: float,
    *,
    center: tuple[float, float, float],
    outward_dir_xy: tuple[float, float],
    mat_idx: int,
    segments: int = 16,
    uv_name: str = "DecalUV",
) -> None:
    """Wrap a vertical cylindrical decal strip centered on ``outward_dir_xy`` (u=0 left -> u=1 right)."""
    uv_layer = bm.loops.layers.uv.get(uv_name) or bm.loops.layers.uv.new(uv_name)
    nx, ny = outward_dir_xy
    nlen = max(1e-6, math.hypot(nx, ny))
    n_out = Vector((nx / nlen, ny / nlen, 0.0))
    t_right = Vector((-n_out.y, n_out.x, 0.0))  # (+Z) x n_out = viewer-right tangent!
    ctr = Vector(center)
    hh = 0.5 * height
    half_rad = math.radians(half_arc_deg)

    bot_v: list[bmesh.types.BMVert] = []
    top_v: list[bmesh.types.BMVert] = []
    us: list[float] = []
    for k in range(segments + 1):
        u = k / float(segments)
        th = -half_rad + 2.0 * half_rad * u
        radial = n_out * math.cos(th) + t_right * math.sin(th)
        bot_v.append(bm.verts.new(ctr + radial * radius + Vector((0.0, 0.0, -hh))))
        top_v.append(bm.verts.new(ctr + radial * radius + Vector((0.0, 0.0, +hh))))
        us.append(u)

    for k in range(segments):
        try:
            f = bm.faces.new([bot_v[k], bot_v[k + 1], top_v[k + 1], top_v[k]])
            f.material_index = mat_idx
            f.loops[0][uv_layer].uv = (us[k], 0.0)
            f.loops[1][uv_layer].uv = (us[k + 1], 0.0)
            f.loops[2][uv_layer].uv = (us[k + 1], 1.0)
            f.loops[3][uv_layer].uv = (us[k], 1.0)
        except ValueError:
            pass


def add_bolted_ring_fasteners(
    bm: bmesh.types.BMesh,
    radius: float,
    z: float,
    count: int,
    bolt_r: float = 0.015,
    bolt_h: float = 0.012,
    *,
    mat_idx: int = 0,
    rot_mat: Matrix | None = None,
    offset: tuple[float, float, float] = (0.0, 0.0, 0.0),
) -> None:
    xf_base = Matrix.Translation(Vector(offset)) @ (rot_mat if rot_mat is not None else Matrix.Identity(4))
    for i in range(count):
        ang = 2.0 * math.pi * i / float(count)
        wp = xf_base @ Vector((radius * math.sin(ang), radius * math.cos(ang), z))
        add_cyl(bm, bolt_r, bolt_r * 0.92, bolt_h, center=(wp.x, wp.y, wp.z), segments=6, rot_mat=rot_mat, mat_idx=mat_idx)


def add_quilted_pad_panel(
    bm: bmesh.types.BMesh,
    width: float,
    height: float,
    depth: float,
    cols: int,
    rows: int,
    *,
    center: tuple[float, float, float] = (0.0, 0.0, 0.0),
    rot_mat: Matrix | None = None,
    mat_quilt: int = 0,
    mat_tuft: int = 1,
) -> None:
    """Create a plump diamond/square quilted acoustic liner bay with stitched bevel pillows & tuft dimples.

    Local frame: X = width, Y = height, +Z = outward into cabin.
    """
    xf = Matrix.Translation(Vector(center)) @ (rot_mat if rot_mat is not None else Matrix.Identity(4))
    cw = width / float(max(1, cols))
    ch = height / float(max(1, rows))
    gap = 0.008
    for ix in range(cols):
        for iy in range(rows):
            cx = -0.5 * width + (ix + 0.5) * cw
            cy = -0.5 * height + (iy + 0.5) * ch
            wp = xf @ Vector((cx, cy, 0.0))
            add_box(
                bm,
                (cw - gap, ch - gap, depth),
                center=(wp.x, wp.y, wp.z),
                rot_mat=rot_mat,
                bevel=min(0.014, 0.22 * min(cw, ch), 0.42 * depth),
                bevel_segments=2,
                mat_idx=mat_quilt,
            )
            # Corner micro button-tuft
            if ix < cols - 1 and iy < rows - 1:
                tp = xf @ Vector((cx + 0.5 * cw, cy + 0.5 * ch, 0.32 * depth))
                add_cyl(bm, 0.008, 0.008, 0.008, center=(tp.x, tp.y, tp.z), segments=8, rot_mat=rot_mat, mat_idx=mat_tuft)


# ---------------------------------------------------------------------------
# Battle-Tested Real KSP `.mu` Prop Importer (Cycles CPU Material Auto-Rewire)
# ---------------------------------------------------------------------------


def _load_ksp_image_cached(path: Path, *, is_normal: bool = False, flip_v: bool = True) -> bpy.types.Image | None:
    if not path.is_file():
        return None
    key = (str(path), is_normal, flip_v)
    cached = _TEX_CACHE.get(key)
    if cached is not None and cached.name in bpy.data.images:
        return cached
    try:
        raw = bpy.data.images.load(str(path), check_existing=False)
        w, h = raw.size
        if w <= 0 or h <= 0:
            bpy.data.images.remove(raw)
            return None
        arr = np.array(raw.pixels[:], dtype=np.float32).reshape((h, w, 4))
        bpy.data.images.remove(raw)
    except Exception:
        return None

    if flip_v and path.suffix.lower() == ".dds":
        arr = arr[::-1, :, :].copy()

    if is_normal:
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
        name=f"Prop_{path.stem}_{'NRM' if is_normal else 'DIFF'}",
        width=w,
        height=h,
        alpha=True,
        float_buffer=False,
    )
    img.alpha_mode = "CHANNEL_PACKED"
    img.colorspace_settings.name = "Non-Color" if is_normal else "sRGB"
    img.pixels.foreach_set(arr.ravel())
    img.pack()
    _TEX_CACHE[key] = img
    return img


def _find_texture_file(tex_name: str, search_dirs: Sequence[Path]) -> Path | None:
    if not tex_name:
        return None
    stem = Path(tex_name).stem
    for d in search_dirs:
        if not d.is_dir():
            continue
        for ext in (".dds", ".png", ".tga", ".mbm"):
            cand = d / f"{stem}{ext}"
            if cand.is_file():
                return cand
    return None


def _rewire_mu_material_to_cycles(
    mat: bpy.types.Material,
    search_dirs: Sequence[Path],
    fallback_color: tuple[float, float, float] = (0.28, 0.30, 0.34),
) -> None:
    """Convert an ``io_object_mu`` KSP material into a clean Cycles Principled BSDF preserving real textures."""
    muprops = getattr(mat, "mumatprop", None)
    main_tex_name = ""
    emiss_tex_name = ""
    bump_tex_name = ""
    if muprops is not None and hasattr(muprops, "texture"):
        for item in muprops.texture.properties:
            if item.name == "_MainTex" and item.tex:
                main_tex_name = str(item.tex)
            elif item.name == "_Emissive" and item.tex:
                emiss_tex_name = str(item.tex)
            elif item.name == "_BumpMap" and item.tex:
                bump_tex_name = str(item.tex)

    # Also inspect existing image texture nodes if io_object_mu already created them
    if mat.use_nodes and mat.node_tree:
        for node in mat.node_tree.nodes:
            if node.type == "TEX_IMAGE" and node.image is not None:
                nlow = (node.name + " " + node.image.name).lower()
                if not main_tex_name and ("main" in nlow or "diff" in nlow or "emiss" not in nlow and "nrm" not in nlow and "bump" not in nlow):
                    main_tex_name = node.image.name
                elif not emiss_tex_name and "emiss" in nlow:
                    emiss_tex_name = node.image.name

    diff_path = _find_texture_file(main_tex_name, search_dirs)
    emiss_path = _find_texture_file(emiss_tex_name, search_dirs)
    nrm_path = _find_texture_file(bump_tex_name, search_dirs)

    mat.use_nodes = True
    nt = mat.node_tree
    nodes = nt.nodes
    links = nt.links
    nodes.clear()

    out = nodes.new("ShaderNodeOutputMaterial")
    bsdf = nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.inputs["Base Color"].default_value = (*fallback_color, 1.0)
    bsdf.inputs["Metallic"].default_value = 0.22
    bsdf.inputs["Roughness"].default_value = 0.44
    links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])

    if diff_path is not None:
        img = _load_ksp_image_cached(diff_path, is_normal=False, flip_v=True)
        if img is not None:
            t = nodes.new("ShaderNodeTexImage")
            t.image = img
            links.new(t.outputs["Color"], bsdf.inputs["Base Color"])

    if emiss_path is not None:
        img_e = _load_ksp_image_cached(emiss_path, is_normal=False, flip_v=True)
        if img_e is not None:
            te = nodes.new("ShaderNodeTexImage")
            te.image = img_e
            links.new(te.outputs["Color"], bsdf.inputs["Emission Color"])
            bsdf.inputs["Emission Strength"].default_value = 1.6

    if nrm_path is not None:
        img_n = _load_ksp_image_cached(nrm_path, is_normal=True, flip_v=True)
        if img_n is not None:
            tn = nodes.new("ShaderNodeTexImage")
            tn.image = img_n
            nmap = nodes.new("ShaderNodeNormalMap")
            nmap.inputs["Strength"].default_value = 0.75
            links.new(tn.outputs["Color"], nmap.inputs["Color"])
            links.new(nmap.outputs["Normal"], bsdf.inputs["Normal"])


def import_ksp_prop_mu(
    prop_cfg_name: str,
    mu_path: Path,
    coll: bpy.types.Collection,
    label: str,
    *,
    location: tuple[float, float, float] = (0.0, 0.0, 0.0),
    rotation_deg: tuple[float, float, float] = (0.0, 0.0, 0.0),
    scale: tuple[float, float, float] = (1.0, 1.0, 1.0),
    extra_tex_dirs: Sequence[Path] = (),
) -> tuple[bpy.types.Object, dict[str, object]]:
    """Import a real installed KSP prop ``.mu`` into ``coll``, rewire Cycles shaders, and return placement record."""
    if not mu_path.is_file():
        raise FileNotFoundError(f"Missing real installed KSP prop .mu: {mu_path}")

    ensure_io_object_mu()
    from io_object_mu.import_mu import import_mu  # type: ignore[import-not-found]

    tmp_col = bpy.data.collections.new(f"TmpProp_{label}")
    bpy.context.scene.collection.children.link(tmp_col)
    root, _ = import_mu(tmp_col, str(mu_path), False, False)
    root.location = Vector((0.0, 0.0, 0.0))

    search_dirs = [mu_path.parent, mu_path.parent.parent, *extra_tex_dirs]
    visited_mats: set[str] = set()
    visible_meshes: list[bpy.types.Object] = []

    def _base_name(n: str) -> str:
        if "." in n and n.rsplit(".", 1)[-1].isdigit():
            n = n.rsplit(".", 1)[0]
        return n.rstrip("∧")

    def _walk(o: bpy.types.Object) -> None:
        if o.name in tmp_col.objects:
            tmp_col.objects.unlink(o)
        if o.name not in coll.objects:
            coll.objects.link(o)

        bn = _base_name(o.name)
        if o.type == "MESH":
            mu_col = getattr(getattr(o, "muproperties", None), "collider", "MU_COL_NONE")
            is_col = (
                "collider" in bn.lower()
                or bn.lower().startswith("col")
                or (mu_col not in ("MU_COL_NONE", "", None))
            )
            o.hide_render = is_col
            o.hide_viewport = is_col
            if not is_col:
                visible_meshes.append(o)
                if len(o.data.polygons) > 0:
                    o.data.polygons.foreach_set("use_smooth", [True] * len(o.data.polygons))
                    o.data.update()
                for mat in o.data.materials:
                    if mat is not None and mat.name not in visited_mats:
                        visited_mats.add(mat.name)
                        _rewire_mu_material_to_cycles(mat, search_dirs)
        for ch in o.children:
            _walk(ch)

    _walk(root)
    bpy.data.collections.remove(tmp_col)

    holder = bpy.data.objects.new(f"PROP_{label}", None)
    coll.objects.link(holder)
    root.parent = holder
    holder.location = Vector(location)
    holder.rotation_mode = "XYZ"
    holder.rotation_euler = Euler(tuple(math.radians(a) for a in rotation_deg), "XYZ")
    holder.scale = Vector(scale)

    # Record KSP INTERNAL.cfg-ready PROP transform (Blender Z-up -> KSP InternalModel convention documented)
    q = holder.rotation_euler.to_quaternion()
    record: dict[str, object] = {
        "label": label,
        "ksp_prop_name": prop_cfg_name,
        "mu_path": str(mu_path),
        "blender_pos": [round(v, 4) for v in location],
        "blender_rot_deg": [round(a, 2) for a in rotation_deg],
        "blender_quat_wxyz": [round(q.w, 5), round(q.x, 5), round(q.y, 5), round(q.z, 5)],
        "scale": [round(s, 4) for s in scale],
        "visible_mesh_count": len(visible_meshes),
    }
    return holder, record
