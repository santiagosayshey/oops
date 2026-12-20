"""Phase 3 headless Blender 4.2.9 LTS UV unwrap, Cycles PBR bake, rigid collider, and .mu export pipeline.

Builds the game-ready ``ALR-25 'Insight'`` (``oops-alr-250``) KSP part bundle into:

    tools/oops_parts_blender/out/OOPS_Parts/
    └── Parts/ALR/
        ├── oops-alr-250.mu
        ├── oops-alr-250.cfg
        ├── alr25_flight_metal_DIFF.png   (2048x2048 sRGB albedo + Deferred smoothness in Alpha)
        ├── alr25_dark_thermal_DIFF.png   (2048x2048 sRGB albedo + Deferred smoothness in Alpha)
        └── alr25_NRM.png                 (2048x2048 OpenGL +Y tangent-space normal map)

Note: KSP's ``Load(Model)`` resolves bare texture names stored inside ``.mu`` strictly in the
same directory as the ``.mu`` file, so all textures are colocated alongside ``oops-alr-250.mu``.

Plus inspection outputs:
    tools/oops_parts_blender/out/baked_preview.png           (1024x1024 2x2 texture atlas preview)
    tools/oops_parts_blender/out/alr_25_insight_p3_export.blend

Run via Blender 4.2.9 LTS:
    /home/schau/.local/bin/blender --background --python tools/oops_parts_blender/export_alr_mu.py

Verify .mu structure via:
    .venv/bin/python tools/mu_parser.py --mu tools/oops_parts_blender/out/OOPS_Parts/Parts/ALR/oops-alr-250.mu
"""

from __future__ import annotations

import math
from pathlib import Path
import shutil
import sys
import time
from typing import Sequence

_ROOT = Path(__file__).resolve().parent.parent.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

import addon_utils  # type: ignore[import-not-found]  # noqa: E402
import bmesh  # type: ignore[import-not-found]  # noqa: E402
import bpy  # type: ignore[import-not-found]  # noqa: E402
from mathutils import Matrix, Quaternion, Vector  # type: ignore[import-not-found]  # noqa: E402
import numpy as np  # noqa: E402

from tools.oops_parts_blender.alr_builder import (  # noqa: E402
    _add_barrel_socket_screws,
    _add_box,
    _add_chamfered_cylinder,
    _add_chamfered_octagon_prism,
    _add_chamfered_square_prism,
    _add_clevis_lug_at,
    _add_curved_plate,
    _add_cylinder,
    _add_deformed_rubber_boot,
    _add_extruded_xz_polygon,
    _add_radial_socket_bolt,
    _add_revolved_profile,
    _add_socket_bolt,
    _add_sphere,
    _add_tapered_rib,
    _basis_for_footpad,
    _basis_for_leg_frame,
    _ensure_collection,
    _set_faces_mat,
)
from tools.oops_parts_blender.kinematics import (  # noqa: E402
    ALR25_PARAMS,
    ALRParams,
    aim_basis_z,
    basis_to_quaternion,
    local_to_world,
    make_alr25_params,
    solve_leg,
)
from tools.oops_parts_blender.materials_pbr import (  # noqa: E402
    apply_finish_variant,
    create_pbr_materials,
)

OUT_DIR = _ROOT / "tools" / "oops_parts_blender" / "out"
STAGE_ROOT = OUT_DIR / "OOPS_Parts"
PARTS_DIR = STAGE_ROOT / "Parts" / "ALR"

MU_PATH = PARTS_DIR / "oops-alr-250.mu"
CFG_PATH = PARTS_DIR / "oops-alr-250.cfg"
DIFF_FLIGHT_PATH = PARTS_DIR / "alr25_flight_metal_DIFF.png"
DIFF_DARK_PATH = PARTS_DIR / "alr25_dark_thermal_DIFF.png"
NRM_PATH = PARTS_DIR / "alr25_NRM.png"
PREVIEW_PATH = OUT_DIR / "baked_preview.png"
EXPORT_BLEND_PATH = OUT_DIR / "alr_25_insight_p3_export.blend"

TEX_SIZE = 2048
BAKE_MARGIN = 16
ANIM_CLIP_NAME = "ALR_Deploy"
ANIM_FPS = 24
ANIM_FRAME_END = 100
ANIM_FRAME_STEP = 2  # Samples 0, 2, ..., 100 (hits 0, 40, 70, 100 exactly)


# ---------------------------------------------------------------------------
# Game-ready mesh finalization & modifier baking helpers
# ---------------------------------------------------------------------------


def _triangulate_ngons(bm: bmesh.types.BMesh) -> None:
    """Triangulate any polygon with >4 vertices so Blender calc_tangents() never fails."""
    ngons = [f for f in bm.faces if len(f.verts) > 4]
    if ngons:
        bmesh.ops.triangulate(bm, faces=ngons, quad_method="BEAUTY", ngon_method="BEAUTY")


def _bake_modifiers_to_mesh(obj: bpy.types.Object) -> None:
    """Permanently evaluate all modifiers onto obj.data without UI operator context dependencies."""
    if not obj.modifiers:
        return
    depsgraph = bpy.context.evaluated_depsgraph_get()
    eval_obj = obj.evaluated_get(depsgraph)
    new_mesh = bpy.data.meshes.new_from_object(
        eval_obj, preserve_all_data_layers=True, depsgraph=depsgraph
    )
    old_mesh = obj.data
    old_name = old_mesh.name
    obj.modifiers.clear()
    obj.data = new_mesh
    if old_mesh.users == 0:
        bpy.data.meshes.remove(old_mesh)
    new_mesh.name = old_name


def _finalize_proto_mesh(
    name: str,
    bm: bmesh.types.BMesh,
    coll: bpy.types.Collection,
    materials: Sequence[bpy.types.Material],
    *,
    split_angle_deg: float = 34.0,
    use_edge_split: bool = True,
    subsurf_levels: int = 0,
    recalc_normals: bool = True,
) -> bpy.types.Object:
    """Finalize a prototype BMesh, evaluate Subsurf/EdgeSplit, and guarantee zero N-gons."""
    if recalc_normals:
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    _triangulate_ngons(bm)
    mesh = bpy.data.meshes.new(name)
    bm.to_mesh(mesh)
    bm.free()

    for mat in materials:
        mesh.materials.append(mat)
    if len(mesh.polygons) > 0:
        mesh.polygons.foreach_set("use_smooth", [True] * len(mesh.polygons))
    mesh.update()

    obj = bpy.data.objects.new(name, mesh)
    coll.objects.link(obj)

    if subsurf_levels > 0:
        sub = obj.modifiers.new(name="Subsurf", type="SUBSURF")
        sub.subdivision_type = "CATMULL_CLARK"
        sub.levels = subsurf_levels
        sub.render_levels = subsurf_levels

    if use_edge_split:
        mod = obj.modifiers.new(name="EdgeSplit", type="EDGE_SPLIT")
        mod.use_edge_angle = True
        mod.split_angle = math.radians(split_angle_deg)

    _bake_modifiers_to_mesh(obj)

    # Guarantee zero N-gons after modifier evaluation
    bm_chk = bmesh.new()
    bm_chk.from_mesh(obj.data)
    _triangulate_ngons(bm_chk)
    bm_chk.to_mesh(obj.data)
    bm_chk.free()
    if len(obj.data.polygons) > 0:
        obj.data.polygons.foreach_set("use_smooth", [True] * len(obj.data.polygons))
    obj.data.update()
    return obj


def _join_proto_objects(
    name: str,
    objs: Sequence[bpy.types.Object],
    coll: bpy.types.Collection,
) -> bpy.types.Object:
    """Merge multiple already-evaluated prototype objects into one mesh preserving split seams & materials."""
    mat_list: list[bpy.types.Material] = []
    mat_to_idx: dict[str, int] = {}
    bm_out = bmesh.new()

    for src in objs:
        src_mesh = src.data
        idx_map: list[int] = []
        for m in src_mesh.materials:
            if m.name not in mat_to_idx:
                mat_to_idx[m.name] = len(mat_list)
                mat_list.append(m)
            idx_map.append(mat_to_idx[m.name])

        bm_src = bmesh.new()
        bm_src.from_mesh(src_mesh)
        bm_src.verts.ensure_lookup_table()

        vert_map: list[bmesh.types.BMVert] = [bm_out.verts.new(v.co) for v in bm_src.verts]
        for f in bm_src.faces:
            try:
                nf = bm_out.faces.new([vert_map[v.index] for v in f.verts])
                nf.smooth = f.smooth
                nf.material_index = idx_map[f.material_index] if f.material_index < len(idx_map) else 0
            except ValueError:
                pass
        bm_src.free()

    _triangulate_ngons(bm_out)
    mesh = bpy.data.meshes.new(name)
    bm_out.to_mesh(mesh)
    bm_out.free()
    for m in mat_list:
        mesh.materials.append(m)
    if len(mesh.polygons) > 0:
        mesh.polygons.foreach_set("use_smooth", [True] * len(mesh.polygons))
    mesh.update()

    # Clean up temporary source objects
    for src in objs:
        old_m = src.data
        bpy.data.objects.remove(src, do_unlink=True)
        if old_m.users == 0:
            bpy.data.meshes.remove(old_m)

    out_obj = bpy.data.objects.new(name, mesh)
    coll.objects.link(out_obj)
    return out_obj


def _add_revolved_sector(
    bm: bmesh.types.BMesh,
    profile_rz: Sequence[tuple[float, float]],
    *,
    ang_start: float,
    ang_end: float,
    arc_segments: int = 12,
    closed_profile: bool = True,
    mat_idx: int = 0,
) -> None:
    """Revolve an ``(r, z)`` profile across ``[ang_start, ang_end]`` with open azimuthal ends."""
    n_pts = len(profile_rz)
    rings: list[list[bmesh.types.BMVert]] = []
    for r, z in profile_rz:
        ring: list[bmesh.types.BMVert] = []
        for s in range(arc_segments + 1):
            ang = ang_start + (ang_end - ang_start) * (s / float(arc_segments))
            ring.append(bm.verts.new(Vector((r * math.cos(ang), r * math.sin(ang), z))))
        rings.append(ring)

    faces: list[bmesh.types.BMFace] = []
    pair_count = n_pts if closed_profile else n_pts - 1
    for i in range(pair_count):
        r0 = rings[i]
        r1 = rings[(i + 1) % n_pts]
        for s in range(arc_segments):
            try:
                # Clockwise (r, z) profile with +theta step -> (r0[s], r1[s], r1[s+1], r0[s+1]) points OUTWARD
                faces.append(bm.faces.new((r0[s], r1[s], r1[s + 1], r0[s + 1])))
            except ValueError:
                pass
    _set_faces_mat(faces, mat_idx)


# ---------------------------------------------------------------------------
# 14 High-Texel Game-Ready Prototype Builders (exact Phase 2 silhouette)
# ---------------------------------------------------------------------------


def _build_proto_slim_flange_sector(
    p: ALRParams,
    coll: bpy.types.Collection,
    mats: dict[str, bpy.types.Material],
) -> bpy.types.Object:
    """90-degree CNC Slim Flange sector (4x tiled -> 360 deg ring) for 4x higher UV texel density."""
    bm = bmesh.new()
    m_list = [
        mats["Mat_Alum_CNC"],       # 0
        mats["Mat_Steel_Brushed"],  # 1
        mats["Mat_Ti_Dark"],        # 2
    ]
    r_tank = p.radius
    r_out = p.r_b
    r_in = r_tank - 0.13
    z_lo = p.flange_z_min  # -0.02 m
    z_hi = p.flange_z_max  # +0.10 m
    z_mid = p.flange_z_center  # +0.04 m

    profile = [
        (r_in, z_hi),
        (r_out - 0.009, z_hi),
        (r_out, z_hi - 0.011),
        (r_out, z_lo + 0.011),
        (r_out - 0.009, z_lo),
        (r_out - 0.036, z_lo),
        (r_out - 0.036, z_lo + 0.042),
        (r_in + 0.034, z_lo + 0.042),
        (r_in + 0.034, z_lo),
        (r_in, z_lo),
    ]
    # Build closed webs & bolts first, orient their normals outward, then append open outward ring sector
    r_web_mid = 0.5 * ((r_out - 0.034) + (r_in + 0.032))
    web_rad_len = (r_out - 0.034) - (r_in + 0.032) + 0.008
    for i in range(6):
        ang = math.radians(3.75 + 15.0 * i)
        ca, sa = math.cos(ang), math.sin(ang)
        _add_box(
            bm,
            (web_rad_len, 0.022, 0.040),
            (r_web_mid * ca, r_web_mid * sa, z_lo + 0.021),
            rot_mat=Matrix.Rotation(ang, 4, "Z"),
            bevel=0.0,
            mat_idx=0,
        )

    for i in range(6):
        ang = math.radians(11.25 + 15.0 * i)
        ca, sa = math.cos(ang), math.sin(ang)
        _add_socket_bolt(
            bm,
            ((r_out - 0.020) * ca, (r_out - 0.020) * sa, z_hi),
            (0.0, 0.0, 1.0),
            bolt_r=0.0082,
            bolt_h=0.0048,
            mat_bolt=1,
            mat_recess=2,
            game_lod=True,
        )
        _add_radial_socket_bolt(
            bm,
            r_out - 0.001,
            ang,
            z_mid,
            bolt_r=0.0080,
            bolt_h=0.0045,
            mat_bolt=1,
            mat_recess=2,
            game_lod=True,
        )
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)

    _add_revolved_sector(
        bm,
        profile,
        ang_start=0.0,
        ang_end=0.5 * math.pi,
        arc_segments=10,  # 40 segments around full 360 deg
        closed_profile=True,
        mat_idx=0,
    )

    return _finalize_proto_mesh("Proto_SlimFlangeSector", bm, coll, m_list, recalc_normals=False)


def _build_proto_slim_lower_clevis(
    p: ALRParams,
    coll: bpy.types.Collection,
    mats: dict[str, bpy.types.Material],
) -> bpy.types.Object:
    """Single lower Heim-joint clevis lug at az=0, Z=z_brace (cloned 2*N times into SlimFlange_Clevises)."""
    bm = bmesh.new()
    m_list = [
        mats["Mat_Ti_HeatTint"],  # 0
        mats["Mat_MoS2_Pin"],     # 1
        mats["Mat_Ti_Dark"],      # 2
    ]
    _add_clevis_lug_at(
        bm,
        Vector((p.r_b, 0.0, p.z_brace)),
        Vector((1.0, 0.0, 0.0)),
        cheek_gap=0.034,
        cheek_thick=0.014,
        cheek_depth=0.064,
        cheek_height=0.064,
        pin_radius=0.011,
        mat_body=0,
        mat_pin=1,
        mat_collar=2,
        game_lod=True,
    )
    return _finalize_proto_mesh("Proto_SlimFlange_Clevis", bm, coll, m_list)


def _build_proto_compact_brace_pad(
    p: ALRParams,
    coll: bpy.types.Collection,
    mats: dict[str, bpy.types.Material],
) -> bpy.types.Object:
    """Single flush raised curved CNC brace pad + backing gusset + dead-center lower Heim clevis at az=0."""
    bm = bmesh.new()
    m_list = [
        mats["Mat_Alum_CNC"],       # 0
        mats["Mat_Steel_Brushed"],  # 1
        mats["Mat_Ti_HeatTint"],    # 2
        mats["Mat_MoS2_Pin"],       # 3
        mats["Mat_Ti_Dark"],        # 4
    ]
    # Raised curved CNC pad hugging straight ReStock 2.5 m tank wall (Z=+0.015..+0.135 m, r_inner=R-0.045)
    _add_curved_plate(
        bm,
        p.radius - 0.045,
        p.radius + 0.012,
        +0.015,
        +0.135,
        0.0,
        math.radians(3.4),
        arc_segments=6,
        bevel_edge=0.0,
        mat_idx=0,
    )
    _add_curved_plate(
        bm,
        p.radius + 0.010,
        p.radius + 0.015,
        +0.022,
        +0.128,
        0.0,
        math.radians(2.0),
        arc_segments=6,
        bevel_edge=0.0,
        mat_idx=0,
    )
    for d_az in (-2.55, +2.55):
        for bz in (+0.038, +0.112):
            _add_radial_socket_bolt(
                bm,
                p.radius + 0.0115,
                math.radians(d_az),
                bz,
                bolt_r=0.0075,
                bolt_h=0.0042,
                mat_bolt=1,
                mat_recess=4,
                game_lod=True,
            )

    # Flush backing gusset strictly within raised pad bounds (Z=+0.022..+0.120 m, zero downward drop-ear)
    spine_xz = [
        (p.radius - 0.020, +0.022),
        (p.radius + 0.015, +0.022),
        (p.radius + 0.015, +0.114),
        (p.radius - 0.020, +0.120),
    ]
    _add_extruded_xz_polygon(
        bm,
        spine_xz,
        -0.026,
        +0.026,
        bevel=0.003,
        bevel_segments=1,
        mat_idx=2,
    )
    _add_clevis_lug_at(
        bm,
        Vector((p.r_b, 0.0, p.z_brace)),
        Vector((1.0, 0.0, 0.0)),
        cheek_gap=0.034,
        cheek_thick=0.014,
        cheek_depth=0.056,
        cheek_height=0.060,
        pin_radius=0.011,
        mat_body=2,
        mat_pin=3,
        mat_collar=4,
        game_lod=True,
    )
    return _finalize_proto_mesh("Proto_Compact_BracePad", bm, coll, m_list)


def _build_proto_compact_lug_pad(
    p: ALRParams,
    coll: bpy.types.Collection,
    mats: dict[str, bpy.types.Material],
) -> bpy.types.Object:
    """Single flush raised curved continuation pad under each upper wrap-lug at az=0."""
    bm = bmesh.new()
    m_list = [
        mats["Mat_Alum_CNC"],       # 0
        mats["Mat_Steel_Brushed"],  # 1
        mats["Mat_Ti_Dark"],        # 2
    ]
    # Raised to Z=+0.015..+0.165 m, inner back pulled 45 mm inward; outer stepped 2 mm under UpperWrapLug
    _add_curved_plate(
        bm,
        p.radius - 0.045,
        p.radius + 0.022,
        +0.015,
        +0.165,
        0.0,
        math.radians(5.2),
        arc_segments=6,
        bevel_edge=0.0,
        mat_idx=0,
    )
    for d_az in (-3.4, +3.4):
        _add_radial_socket_bolt(
            bm,
            p.radius + 0.0215,
            math.radians(d_az),
            +0.055,
            bolt_r=0.0082,
            bolt_h=0.0046,
            mat_bolt=1,
            mat_recess=2,
            game_lod=True,
        )
    return _finalize_proto_mesh("Proto_Compact_LugPad", bm, coll, m_list)


def _build_proto_upper_wrap_lug(
    p: ALRParams,
    coll: bpy.types.Collection,
    mats: dict[str, bpy.types.Material],
) -> bpy.types.Object:
    """Single forged upper CNC wrap-lug + rotary actuator drum at az=0."""
    bm = bmesh.new()
    m_list = [
        mats["Mat_Alum_CNC"],       # 0
        mats["Mat_Steel_Brushed"],  # 1
        mats["Mat_Ti_Dark"],        # 2
        mats["Mat_MoS2_Pin"],       # 3
    ]
    r_dir = Vector((1.0, 0.0, 0.0))
    tan_dir = Vector((0.0, 1.0, 0.0))
    up = Vector((0.0, 0.0, 1.0))

    _add_curved_plate(
        bm,
        p.radius - 0.015,
        p.radius + 0.024,
        +0.085,
        p.wrap_lug_h + 0.115,
        0.0,
        math.radians(5.4),
        arc_segments=6,
        bevel_edge=0.0,
        mat_idx=0,
    )
    for d_az in (-3.8, +3.8):
        for bz in (0.14, 0.28, 0.41):
            _add_radial_socket_bolt(
                bm,
                p.radius + 0.0235,
                math.radians(d_az),
                bz,
                bolt_r=0.0085,
                bolt_h=0.0048,
                mat_bolt=1,
                mat_recess=2,
                game_lod=True,
            )

    a_pt = Vector((p.r_a, 0.0, p.wrap_lug_h))
    _add_clevis_lug_at(
        bm,
        a_pt,
        r_dir,
        cheek_gap=0.072,
        cheek_thick=0.022,
        cheek_depth=0.098,
        cheek_height=0.110,
        pin_radius=0.018,
        mat_body=2,
        mat_pin=3,
        mat_collar=0,
        game_lod=True,
    )

    act_rot = Matrix((up, r_dir, tan_dir)).transposed().to_4x4()
    xf_drum = Matrix.Translation(a_pt + tan_dir * 0.068) @ act_rot
    _add_chamfered_cylinder(bm, 0.045, 0.0, 0.052, chamfer=0.004, segments=16, matrix=xf_drum, mat_idx=2)
    _add_chamfered_cylinder(bm, 0.037, 0.050, 0.066, chamfer=0.003, segments=16, matrix=xf_drum, mat_idx=0)
    for k in range(4):
        a_cap = math.radians(45.0 + 90.0 * k)
        local_b = Vector((0.024 * math.cos(a_cap), 0.024 * math.sin(a_cap), 0.066))
        _add_socket_bolt(
            bm,
            xf_drum @ local_b,
            tan_dir,
            bolt_r=0.0042,
            bolt_h=0.0028,
            mat_bolt=1,
            mat_recess=2,
            game_lod=True,
        )

    cap_pos = a_pt - tan_dir * 0.068
    _add_chamfered_cylinder(
        bm,
        0.033,
        -0.018,
        0.0,
        chamfer=0.003,
        segments=14,
        matrix=Matrix.Translation(cap_pos) @ act_rot,
        mat_idx=2,
    )
    return _finalize_proto_mesh("Proto_UpperWrapLug", bm, coll, m_list)


def _build_proto_upper_tube(
    p: ALRParams,
    coll: bpy.types.Collection,
    mats: dict[str, bpy.types.Material],
) -> bpy.types.Object:
    """Game-ready upper gooseneck clevis + outer titanium barrel."""
    bm = bmesh.new()
    m_list = [
        mats["Mat_Ti_Dark"],        # 0
        mats["Mat_Alum_CNC"],       # 1
        mats["Mat_Steel_Brushed"],  # 2
        mats["Mat_MoS2_Pin"],       # 3
        mats["Mat_Ti_Mid"],         # 4
    ]
    e = p.clevis_axis_offset
    pin_rot = Matrix.Rotation(math.radians(90.0), 4, "X")
    _add_chamfered_cylinder(bm, 0.032, -0.034, +0.034, chamfer=0.004, segments=16, matrix=pin_rot, mat_idx=1)
    _add_cylinder(bm, 0.022, 0.022, -0.036, +0.036, segments=14, matrix=pin_rot, mat_idx=3)

    neck_mid = (0.5 * e, 0.0, 0.5 * p.upper_tube_start + 0.01)
    neck_tilt = math.atan2(e, p.upper_tube_start)
    _add_box(
        bm,
        (0.056, 0.060, p.upper_tube_start + 0.036),
        neck_mid,
        rot_mat=Matrix.Rotation(neck_tilt, 4, "Y"),
        bevel=0.005,
        bevel_segments=1,
        mat_idx=1,
    )

    m_axis = Matrix.Translation(Vector((e, 0.0, 0.0)))
    _add_chamfered_cylinder(
        bm, 0.047, p.upper_tube_start, p.upper_tube_end, chamfer=0.004, segments=18, mat_idx=0, matrix=m_axis
    )
    _add_chamfered_cylinder(
        bm, 0.054, p.upper_tube_start, p.upper_tube_start + 0.056, chamfer=0.0045, segments=18, mat_idx=1, matrix=m_axis
    )
    _add_barrel_socket_screws(
        bm,
        0.0535,
        p.upper_tube_start + 0.028,
        count=6,
        bolt_r=0.0048,
        bolt_h=0.0030,
        matrix=m_axis,
        mat_bolt=2,
        mat_recess=0,
        game_lod=True,
    )
    _add_chamfered_cylinder(
        bm, 0.050, p.upper_tube_start + 0.120, p.upper_tube_start + 0.155, chamfer=0.003, segments=18, mat_idx=4, matrix=m_axis
    )
    _add_chamfered_cylinder(
        bm, 0.051, p.upper_tube_end - 0.040, p.upper_tube_end, chamfer=0.0035, segments=18, mat_idx=2, matrix=m_axis
    )
    return _finalize_proto_mesh("Proto_UpperTube", bm, coll, m_list)


def _build_proto_mid_sleeve(
    p: ALRParams,
    coll: bpy.types.Collection,
    mats: dict[str, bpy.types.Material],
) -> bpy.types.Object:
    """Game-ready mid sliding barrel + 1 Kapton band + crisp 12-rib 16-seg stainless bellows + Collar C."""
    bm = bmesh.new()
    m_list = [
        mats["Mat_Ti_Dark"],        # 0
        mats["Mat_Steel_Brushed"],  # 1
        mats["Mat_Kapton_Gold"],    # 2
        mats["Mat_Alum_CNC"],       # 3
        mats["Mat_MoS2_Pin"],       # 4
    ]
    _add_chamfered_cylinder(
        bm, 0.057, -p.mid_sleeve_up, +p.mid_sleeve_down, chamfer=0.004, segments=18, mat_idx=0
    )
    _add_chamfered_cylinder(
        bm, 0.0635, -p.mid_sleeve_up, -p.mid_sleeve_up + 0.046, chamfer=0.005, segments=18, mat_idx=3
    )
    _add_barrel_socket_screws(
        bm,
        0.0630,
        -p.mid_sleeve_up + 0.023,
        count=6,
        bolt_r=0.0050,
        bolt_h=0.0032,
        mat_bolt=1,
        mat_recess=0,
        game_lod=True,
    )

    # Single restrained amber-gold Kapton band
    _add_cylinder(bm, 0.0615, 0.0615, -0.349, -0.340, segments=18, mat_idx=0)
    _add_cylinder(bm, 0.0598, 0.0598, -0.340, -0.300, segments=20, mat_idx=2)
    _add_cylinder(bm, 0.0615, 0.0615, -0.300, -0.291, segments=18, mat_idx=0)

    # 12-rib stainless corrugated bellows (game-LOD 16 segs x 2 samples/rib = crisp alternating pleats)
    _add_cylinder(bm, 0.0615, 0.0615, -0.290, -0.280, segments=16, mat_idx=1)
    n_ribs = 12
    z_b0, z_b1 = -0.280, -0.066
    samples_per_rib = 2
    bellows_prof: list[tuple[float, float]] = [(0.057, z_b0)]
    total_samples = n_ribs * samples_per_rib
    for i in range(total_samples + 1):
        u = i / float(total_samples)
        z = z_b0 + (z_b1 - z_b0) * u
        wave = 0.5 - 0.5 * math.cos(2.0 * math.pi * n_ribs * u)
        r = 0.0575 + 0.0092 * (wave ** 0.82)
        bellows_prof.append((r, z))
    bellows_prof.append((0.057, z_b1))
    _add_revolved_profile(bm, bellows_prof, segments=16, closed_loop=False, mat_idx=1)
    _add_cylinder(bm, 0.0615, 0.0615, -0.068, -0.058, segments=16, mat_idx=1)

    # Collar C boss + lower wiper gland
    _add_chamfered_cylinder(bm, 0.068, -0.054, +0.054, chamfer=0.006, segments=18, mat_idx=3)
    _add_barrel_socket_screws(
        bm,
        0.0675,
        0.0,
        count=4,
        phase_rad=math.radians(45.0),
        bolt_r=0.0052,
        bolt_h=0.0032,
        mat_bolt=1,
        mat_recess=0,
        game_lod=True,
    )
    _add_chamfered_cylinder(bm, 0.061, +0.054, +0.094, chamfer=0.004, segments=18, mat_idx=0)
    _add_chamfered_cylinder(bm, 0.052, +0.092, +p.mid_sleeve_down + 0.014, chamfer=0.004, segments=16, mat_idx=1)
    _add_cylinder(bm, 0.044, 0.044, +p.mid_sleeve_down + 0.012, +p.mid_sleeve_down + 0.024, segments=16, mat_idx=0)

    # Twin lateral Heim-joint clevis ears
    for sign in (-1.0, 1.0):
        _add_box(
            bm,
            (0.046, 0.036, 0.054),
            (0.5 * p.collar_ear_n + 0.006, sign * (p.collar_ear_y - 0.016), 0.0),
            bevel=0.004,
            bevel_segments=1,
            mat_idx=3,
        )
        for dz in (-0.018, +0.018):
            _add_box(
                bm,
                (0.040, 0.038, 0.012),
                (p.collar_ear_n, sign * p.collar_ear_y, dz),
                bevel=0.0028,
                bevel_segments=1,
                mat_idx=0,
            )
        _add_cylinder(
            bm,
            0.0095,
            0.0095,
            -0.029,
            +0.029,
            segments=10,
            matrix=Matrix.Translation(Vector((p.collar_ear_n, sign * p.collar_ear_y, 0.0))),
            mat_idx=4,
        )
    return _finalize_proto_mesh("Proto_MidSleeve", bm, coll, m_list)


def _build_proto_inner_piston(
    p: ALRParams,
    coll: bpy.types.Collection,
    mats: dict[str, bpy.types.Material],
) -> bpy.types.Object:
    """Game-ready chrome inner piston rod + ankle fork yoke + spherical ball-joint."""
    bm = bmesh.new()
    m_list = [
        mats["Mat_Chrome_Piston"],  # 0
        mats["Mat_Alum_CNC"],       # 1
        mats["Mat_Ti_Mid"],         # 2
        mats["Mat_MoS2_Pin"],       # 3
        mats["Mat_Ti_Dark"],        # 4
        mats["Mat_Steel_Brushed"],  # 5
    ]
    _add_chamfered_cylinder(bm, 0.036, -p.inner_rod_length, -0.072, chamfer=0.003, segments=16, mat_idx=0)
    _add_chamfered_cylinder(bm, 0.0465, -0.104, -0.070, chamfer=0.004, segments=16, mat_idx=4)
    _add_barrel_socket_screws(
        bm,
        0.0460,
        -0.087,
        count=4,
        phase_rad=math.radians(45.0),
        bolt_r=0.0042,
        bolt_h=0.0028,
        mat_bolt=5,
        mat_recess=4,
        game_lod=True,
    )
    _add_chamfered_cylinder(bm, 0.042, -0.070, -0.044, chamfer=0.004, segments=16, mat_idx=1)
    for sign in (-1.0, 1.0):
        _add_box(
            bm,
            (0.050, 0.016, 0.074),
            (0.0, sign * 0.042, -0.016),
            bevel=0.0035,
            bevel_segments=1,
            mat_idx=1,
        )
    pin_rot = Matrix.Rotation(math.radians(90.0), 4, "X")
    _add_cylinder(bm, 0.012, 0.012, -0.057, +0.057, segments=12, matrix=pin_rot, mat_idx=3)
    for sign in (-1.0, 1.0):
        z0 = sign * 0.050
        z1 = sign * 0.055
        _add_cylinder(bm, 0.017, 0.017, min(z0, z1), max(z0, z1), segments=12, matrix=pin_rot, mat_idx=4)
    _add_sphere(bm, 0.038, (0.0, 0.0, 0.0), u_segments=16, v_segments=10, mat_idx=2)
    return _finalize_proto_mesh("Proto_InnerPiston", bm, coll, m_list)


def _build_proto_brace_outer(
    p: ALRParams,
    coll: bpy.types.Collection,
    mats: dict[str, bpy.types.Material],
) -> bpy.types.Object:
    """Game-ready outer A-frame side-strut barrel."""
    bm = bmesh.new()
    m_list = [
        mats["Mat_Ti_Dark"],        # 0
        mats["Mat_Steel_Brushed"],  # 1
        mats["Mat_Ti_HeatTint"],    # 2
        mats["Mat_Alum_CNC"],       # 3
    ]
    c_end = p.brace_clevis_end
    l_out = p.brace_outer_len
    _add_sphere(bm, 0.017, (0.0, 0.0, 0.0), u_segments=12, v_segments=8, mat_idx=2)
    _add_cylinder(bm, 0.013, 0.013, 0.012, c_end + 0.008, segments=12, mat_idx=1)
    _add_cylinder(bm, 0.023, 0.023, c_end, c_end + 0.022, segments=6, mat_idx=3)
    _add_chamfered_cylinder(bm, 0.0205, c_end + 0.020, c_end + l_out, chamfer=0.003, segments=12, mat_idx=0)
    _add_cylinder(bm, 0.0225, 0.0225, c_end + 0.065, c_end + 0.095, segments=12, mat_idx=3)
    _add_chamfered_cylinder(bm, 0.0245, c_end + l_out - 0.030, c_end + l_out + 0.006, chamfer=0.003, segments=12, mat_idx=3)
    _add_cylinder(bm, 0.0185, 0.0185, c_end + l_out + 0.004, c_end + l_out + 0.014, segments=12, mat_idx=1)
    return _finalize_proto_mesh("Proto_BraceOuter", bm, coll, m_list)


def _build_proto_brace_inner(
    p: ALRParams,
    coll: bpy.types.Collection,
    mats: dict[str, bpy.types.Material],
) -> bpy.types.Object:
    """Game-ready inner A-frame side-strut chrome piston rod."""
    bm = bmesh.new()
    m_list = [
        mats["Mat_Chrome_Piston"],  # 0
        mats["Mat_Steel_Brushed"],  # 1
        mats["Mat_Alum_CNC"],       # 2
    ]
    c_end = p.brace_clevis_end
    l_in = p.brace_inner_len
    _add_sphere(bm, 0.016, (0.0, 0.0, 0.0), u_segments=12, v_segments=8, mat_idx=1)
    _add_cylinder(bm, 0.0145, 0.0145, 0.012, c_end + 0.012, segments=12, mat_idx=2)
    _add_chamfered_cylinder(bm, 0.013, c_end + 0.008, c_end + l_in, chamfer=0.002, segments=12, mat_idx=0)
    return _finalize_proto_mesh("Proto_BraceInner", bm, coll, m_list)


def _build_proto_footpad_1_saucer(
    p: ALRParams,
    coll: bpy.types.Collection,
    mats: dict[str, bpy.types.Material],
) -> bpy.types.Object:
    """Game-ready #1 Ribbed Saucer footpad (28-seg spun dish + 10 tapered ribs + 6 hex bolts)."""
    bm = bmesh.new()
    m_list = [
        mats["Mat_Alum_Pad"],       # 0
        mats["Mat_Ti_Mid"],         # 1
        mats["Mat_Steel_Brushed"],  # 2
        mats["Mat_Ti_Dark"],        # 3
    ]
    z_sole = -p.footpad_ankle_h
    r_pad = p.footpad_radius
    profile = [
        (0.014, z_sole),
        (0.184, z_sole),
        (0.202, z_sole + 0.003),
        (0.216, z_sole + 0.010),
        (0.226, z_sole + 0.021),
        (r_pad, z_sole + 0.034),
        (r_pad - 0.003, z_sole + 0.039),
        (r_pad - 0.010, z_sole + 0.040),
        (r_pad - 0.015, z_sole + 0.035),
        (r_pad - 0.020, z_sole + 0.024),
        (r_pad - 0.032, z_sole + 0.017),
        (0.072, z_sole + 0.015),
        (0.068, z_sole + 0.044),
        (0.048, z_sole + 0.047),
        (0.042, z_sole + 0.024),
        (0.014, z_sole + 0.022),
    ]
    _add_revolved_profile(bm, profile, segments=28, closed_loop=True, mat_idx=0)
    _add_chamfered_cylinder(bm, 0.047, z_sole + 0.020, z_sole + 0.056, chamfer=0.005, segments=20, mat_idx=1)

    for i in range(10):
        ang = (2.0 * math.pi * i) / 10.0
        _add_tapered_rib(
            bm,
            r0=0.063,
            r1=r_pad - 0.017,
            z_base=z_sole + 0.013,
            h0=0.028,
            h1=0.012,
            w_base=0.016,
            w_top=0.0085,
            az_rad=ang,
            bevel=0.0020,
            mat_idx=0,
        )

    for i in range(6):
        ang = (2.0 * math.pi * i) / 6.0 + math.radians(15.0)
        _add_socket_bolt(
            bm,
            (0.057 * math.cos(ang), 0.057 * math.sin(ang), z_sole + 0.045),
            (0.0, 0.0, 1.0),
            bolt_r=0.0055,
            bolt_h=0.0038,
            mat_bolt=2,
            mat_recess=3,
            game_lod=True,
        )
    return _finalize_proto_mesh("Proto_Footpad_1_Saucer", bm, coll, m_list)


def _build_proto_footpad_3_octagonal(
    p: ALRParams,
    coll: bpy.types.Collection,
    mats: dict[str, bpy.types.Material],
) -> bpy.types.Object:
    """Game-ready #3 Octagonal Dust-Boot (sharp EdgeSplit CNC octagon + 24-seg Subsurf-1 smooth EPDM boot)."""
    z_sole = -p.footpad_ankle_h
    r_oct = p.footpad_radius + 0.016

    bm_plate = bmesh.new()
    m_plate = [
        mats["Mat_Alum_Pad"],       # 0
        mats["Mat_Steel_Brushed"],  # 1
        mats["Mat_Ti_Dark"],        # 2
    ]
    oct_profile = [
        (0.020, z_sole),
        (r_oct - 0.014, z_sole),
        (r_oct, z_sole + 0.008),
        (r_oct, z_sole + 0.028),
        (r_oct - 0.007, z_sole + 0.036),
        (r_oct - 0.021, z_sole + 0.036),
        (r_oct - 0.025, z_sole + 0.022),
        (0.020, z_sole + 0.022),
    ]
    _add_chamfered_octagon_prism(bm_plate, oct_profile, corner_chamfer_frac=0.065, mat_idx=0)
    _add_chamfered_cylinder(bm_plate, 0.138, z_sole + 0.020, z_sole + 0.036, chamfer=0.0032, segments=24, mat_idx=0)

    for i in range(8):
        ang_corner = math.radians(22.5) + (2.0 * math.pi * i) / 8.0
        rot_corner = Matrix.Rotation(ang_corner, 4, "Z")
        _add_box(
            bm_plate,
            (0.092, 0.046, 0.0168),
            (0.176 * math.cos(ang_corner), 0.176 * math.sin(ang_corner), z_sole + 0.0264),
            rot_mat=rot_corner,
            bevel=0.0022,
            bevel_segments=1,
            mat_idx=0,
        )
        _add_socket_bolt(
            bm_plate,
            ((r_oct - 0.044) * math.cos(ang_corner), (r_oct - 0.044) * math.sin(ang_corner), z_sole + 0.0348),
            (0.0, 0.0, 1.0),
            bolt_r=0.0068,
            bolt_h=0.0042,
            mat_bolt=1,
            mat_recess=2,
            game_lod=True,
        )
        c_ang = (2.0 * math.pi * i) / 8.0
        rot_flat = Matrix.Rotation(c_ang, 4, "Z")
        _add_box(
            bm_plate,
            (0.022, 0.060, 0.0032),
            (0.175 * math.cos(c_ang), 0.175 * math.sin(c_ang), z_sole + 0.0225),
            rot_mat=rot_flat,
            bevel=0.0,
            mat_idx=2,
        )
        r_cleat = r_oct * math.cos(math.radians(22.5)) - 0.018
        _add_box(
            bm_plate,
            (0.032, 0.104, 0.011),
            (r_cleat * math.cos(c_ang), r_cleat * math.sin(c_ang), z_sole + 0.0045),
            rot_mat=rot_flat,
            bevel=0.0,
            mat_idx=2,
        )

    _add_revolved_profile(
        bm_plate,
        [
            (0.101, z_sole + 0.035),
            (0.132, z_sole + 0.035),
            (0.132, z_sole + 0.042),
            (0.126, z_sole + 0.046),
            (0.104, z_sole + 0.046),
            (0.101, z_sole + 0.041),
        ],
        segments=24,
        closed_loop=True,
        mat_idx=2,
    )
    for i in range(8):
        ang_in = (2.0 * math.pi * i) / 8.0 + math.radians(22.5)
        _add_socket_bolt(
            bm_plate,
            (0.117 * math.cos(ang_in), 0.117 * math.sin(ang_in), z_sole + 0.0458),
            (0.0, 0.0, 1.0),
            bolt_r=0.0054,
            bolt_h=0.0036,
            mat_bolt=1,
            mat_recess=2,
            game_lod=True,
        )

    s45 = math.sqrt(0.5)
    u_shaft = Vector((-s45, 0.0, +s45))
    ex_c = Vector((+s45, 0.0, +s45))
    ey_c = Vector((0.0, 1.0, 0.0))
    clamp_rot = Matrix((ex_c, ey_c, u_shaft)).transposed().to_4x4()
    xf_clamp = Matrix.Translation(u_shaft * 0.0635) @ clamp_rot
    _add_revolved_profile(
        bm_plate,
        [
            (0.0452, -0.0055),
            (0.0496, -0.0055),
            (0.0512, -0.0015),
            (0.0512, +0.0015),
            (0.0496, +0.0055),
            (0.0452, +0.0055),
        ],
        segments=18,
        closed_loop=True,
        mat_idx=1,
        matrix=xf_clamp,
    )
    xf_lug = xf_clamp @ Matrix.Rotation(math.radians(26.0), 4, "Z")
    lug_rot = xf_lug.to_3x3().to_4x4()
    for side in (-1.0, 1.0):
        ear_pos = xf_lug @ Vector((0.0555, side * 0.0058, 0.0))
        _add_box(bm_plate, (0.017, 0.0052, 0.0115), (ear_pos.x, ear_pos.y, ear_pos.z), rot_mat=lug_rot, bevel=0.0, mat_idx=1)
    pinch_axis_rot = xf_lug @ Matrix.Rotation(math.radians(-90.0), 4, "X")
    xf_pinch = Matrix.Translation(xf_lug @ Vector((0.0585, 0.0, 0.0))) @ pinch_axis_rot.to_3x3().to_4x4()
    _add_cylinder(bm_plate, 0.0030, 0.0030, -0.0115, +0.0115, segments=8, matrix=xf_pinch, mat_idx=2)
    _add_cylinder(bm_plate, 0.0052, 0.0052, +0.0086, +0.0142, segments=6, matrix=xf_pinch, mat_idx=1)

    plate_obj = _finalize_proto_mesh("Proto_Footpad_3_Plate", bm_plate, coll, m_plate, use_edge_split=True)

    # Game-LOD organic deformed rubber boot: 12-seg control cage + Subsurf level 1 -> exact 24-seg smooth boot (NO EdgeSplit!)
    bm_boot = bmesh.new()
    _add_deformed_rubber_boot(bm_boot, z_sole=z_sole, segments=12, n_pleats=5, samples_per_pleat=3, mat_idx=0)
    boot_obj = _finalize_proto_mesh(
        "Proto_Footpad_3_Boot",
        bm_boot,
        coll,
        [mats["Mat_Rubber_EPDM"]],
        use_edge_split=False,
        subsurf_levels=1,
    )
    return _join_proto_objects("Proto_Footpad_3_Octagonal", [plate_obj, boot_obj], coll)


def _build_proto_footpad_4_trilobe(
    p: ALRParams,
    coll: bpy.types.Collection,
    mats: dict[str, bpy.types.Material],
) -> bpy.types.Object:
    """Game-ready #4 Tri-Lobe Rocker Claw footpad."""
    bm = bmesh.new()
    m_list = [
        mats["Mat_Ti_Mid"],         # 0
        mats["Mat_Alum_Pad"],       # 1
        mats["Mat_MoS2_Pin"],       # 2
        mats["Mat_Ti_Dark"],        # 3
        mats["Mat_Steel_Brushed"],  # 4
    ]
    z_sole = -p.footpad_ankle_h
    _add_chamfered_cylinder(bm, 0.065, z_sole + 0.016, z_sole + 0.044, chamfer=0.006, segments=20, mat_idx=0)
    _add_chamfered_cylinder(bm, 0.047, z_sole + 0.040, z_sole + 0.060, chamfer=0.0045, segments=20, mat_idx=3)

    for k in range(3):
        b_ang = math.radians(60.0 + 120.0 * k)
        _add_socket_bolt(
            bm,
            (0.052 * math.cos(b_ang), 0.052 * math.sin(b_ang), z_sole + 0.0435),
            (0.0, 0.0, 1.0),
            bolt_r=0.0048,
            bolt_h=0.0032,
            mat_bolt=4,
            mat_recess=3,
            game_lod=True,
        )

    for k in range(3):
        ang = math.radians(120.0 * k)
        ca, sa = math.cos(ang), math.sin(ang)
        r_dir = Vector((ca, sa, 0.0))
        tan_dir = Vector((-sa, ca, 0.0))
        up = Vector((0.0, 0.0, 1.0))
        rot_z = Matrix.Rotation(ang, 4, "Z")

        _add_box(bm, (0.070, 0.056, 0.028), (0.068 * ca, 0.068 * sa, z_sole + 0.030), rot_mat=rot_z, bevel=0.0045, bevel_segments=1, mat_idx=0)
        pin_rot = Matrix((up, r_dir, tan_dir)).transposed().to_4x4()
        xf_kn = Matrix.Translation(Vector((0.105 * ca, 0.105 * sa, z_sole + 0.026))) @ pin_rot
        _add_chamfered_cylinder(bm, 0.0175, -0.037, +0.037, chamfer=0.003, segments=12, matrix=xf_kn, mat_idx=3)
        _add_cylinder(bm, 0.0095, 0.0095, -0.047, +0.047, segments=10, matrix=xf_kn, mat_idx=2)
        for side in (-1.0, 1.0):
            z0 = side * 0.037
            z1 = side * 0.043
            _add_cylinder(bm, 0.0145, 0.0145, min(z0, z1), max(z0, z1), segments=10, matrix=xf_kn, mat_idx=0)

        _add_box(bm, (0.140, 0.106, 0.018), (0.163 * ca, 0.163 * sa, z_sole + 0.009), rot_mat=rot_z, bevel=0.0045, bevel_segments=1, mat_idx=1)
        for side in (-1.0, 1.0):
            rail_pos = Vector((0.166 * ca, 0.166 * sa, z_sole + 0.024)) + tan_dir * (side * 0.044)
            _add_box(bm, (0.130, 0.015, 0.020), (rail_pos.x, rail_pos.y, rail_pos.z), rot_mat=rot_z, bevel=0.0035, bevel_segments=1, mat_idx=0)

        toe_xz = [
            (0.226, z_sole + 0.000),
            (0.244, z_sole + 0.005),
            (0.258, z_sole + 0.018),
            (0.267, z_sole + 0.035),
            (0.257, z_sole + 0.041),
            (0.246, z_sole + 0.026),
            (0.236, z_sole + 0.017),
            (0.226, z_sole + 0.017),
        ]
        _add_extruded_xz_polygon(bm, toe_xz, -0.052, +0.052, matrix=rot_z, bevel=0.0028, bevel_segments=1, mat_idx=1)
    return _finalize_proto_mesh("Proto_Footpad_4_TriLobe", bm, coll, m_list)


def _build_proto_footpad_6_square(
    p: ALRParams,
    coll: bpy.types.Collection,
    mats: dict[str, bpy.types.Material],
) -> bpy.types.Object:
    """Game-ready #6 Heavy Square Outrigger footpad (chamfered square deck + 12 1-seg clamps + I-beams)."""
    bm = bmesh.new()
    m_list = [
        mats["Mat_Alum_Pad"],       # 0
        mats["Mat_Ti_Mid"],         # 1
        mats["Mat_Steel_Brushed"],  # 2
        mats["Mat_Ti_Dark"],        # 3
        mats["Mat_MoS2_Pin"],       # 4
    ]
    z_sole = -p.footpad_ankle_h
    hs = 0.195
    c0 = 0.048

    sq_profile = [
        (0.175, z_sole),
        (0.012, z_sole),
        (0.000, z_sole + 0.010),
        (0.000, z_sole + 0.026),
        (0.006, z_sole + 0.032),
        (0.032, z_sole + 0.032),
        (0.037, z_sole + 0.018),
        (0.175, z_sole + 0.018),
    ]
    _add_chamfered_square_prism(bm, hs, c0, sq_profile, mat_idx=0)

    d_diag_blk = 0.228
    for k in range(4):
        ang_c = math.radians(45.0 + 90.0 * k)
        ca, sa = math.cos(ang_c), math.sin(ang_c)
        rot_c = Matrix.Rotation(ang_c, 4, "Z")
        _add_box(bm, (0.034, 0.054, 0.026), (d_diag_blk * ca, d_diag_blk * sa, z_sole + 0.023), rot_mat=rot_c, bevel=0.0032, bevel_segments=1, mat_idx=0)
        _add_socket_bolt(bm, (d_diag_blk * ca, d_diag_blk * sa, z_sole + 0.036), (0.0, 0.0, 1.0), bolt_r=0.0068, bolt_h=0.0044, mat_bolt=2, mat_recess=3, game_lod=True)
        _add_box(bm, (0.028, 0.048, 0.011), (0.210 * ca, 0.210 * sa, z_sole + 0.0025), rot_mat=rot_c, bevel=0.0, mat_idx=3)

    for side_idx in range(4):
        ang_s = math.radians(90.0 * side_idx)
        ca, sa = math.cos(ang_s), math.sin(ang_s)
        tx, ty = -sa, ca
        rot_s = Matrix.Rotation(ang_s, 4, "Z")
        for off in (-0.076, +0.076):
            bx = 0.181 * ca + off * tx
            by = 0.181 * sa + off * ty
            _add_box(bm, (0.036, 0.054, 0.026), (bx, by, z_sole + 0.023), rot_mat=rot_s, bevel=0.0032, bevel_segments=1, mat_idx=0)
            _add_socket_bolt(bm, (bx, by, z_sole + 0.036), (0.0, 0.0, 1.0), bolt_r=0.0068, bolt_h=0.0044, mat_bolt=2, mat_recess=3, game_lod=True)
            cx = 0.164 * ca + off * tx
            cy = 0.164 * sa + off * ty
            _add_box(bm, (0.028, 0.050, 0.011), (cx, cy, z_sole + 0.0025), rot_mat=rot_s, bevel=0.0, mat_idx=3)
        _add_box(bm, (0.016, 0.068, 0.0042), (0.176 * ca, 0.176 * sa, z_sole + 0.0311), rot_mat=rot_s, bevel=0.0, mat_idx=3)

    for x_bar in (-0.105, 0.0, +0.105):
        _add_box(bm, (0.020, 0.250, 0.011), (x_bar, 0.0, z_sole + 0.0025), bevel=0.0, mat_idx=3)

    for sign_y in (-1.0, 1.0):
        _add_box(bm, (0.018, 0.082, 0.015), (0.0, sign_y * 0.118, z_sole + 0.0245), bevel=0.0, mat_idx=0)
        for sx in (-1.0, 1.0):
            _add_box(bm, (0.015, 0.082, 0.013), (sx * 0.092, sign_y * 0.118, z_sole + 0.0235), bevel=0.0, mat_idx=0)
            _add_box(bm, (0.056, 0.052, 0.0040), (sx * 0.046, sign_y * 0.118, z_sole + 0.0185), bevel=0.0, mat_idx=3)

    for sx in (-1.0, 1.0):
        _add_box(bm, (0.112, 0.018, 0.015), (sx * 0.102, 0.0, z_sole + 0.0245), bevel=0.0, mat_idx=0)

    web_xz = [
        (-0.156, z_sole + 0.017),
        (+0.156, z_sole + 0.017),
        (+0.150, z_sole + 0.035),
        (+0.048, z_sole + 0.074),
        (-0.048, z_sole + 0.074),
        (-0.150, z_sole + 0.035),
    ]
    slope_ang = math.atan2(0.039, 0.102)
    slope_len = math.hypot(0.102, 0.039) + 0.008
    pin_rot = Matrix.Rotation(math.radians(90.0), 4, "X")

    for sign in (-1.0, 1.0):
        y_mid = sign * 0.064
        _add_extruded_xz_polygon(bm, web_xz, y_mid - 0.0055, y_mid + 0.0055, bevel=0.0020, bevel_segments=1, mat_idx=3)
        _add_box(bm, (0.312, 0.034, 0.010), (0.0, y_mid, z_sole + 0.0225), bevel=0.0025, bevel_segments=1, mat_idx=1)
        for bx in (-0.134, -0.078, +0.078, +0.134):
            _add_socket_bolt(bm, (bx, y_mid + sign * 0.0115, z_sole + 0.0275), (0.0, 0.0, 1.0), bolt_r=0.0044, bolt_h=0.0030, mat_bolt=2, mat_recess=3, game_lod=True)
        for sx in (-1.0, 1.0):
            rot_slope = Matrix.Rotation(sx * slope_ang, 4, "Y")
            _add_box(bm, (slope_len, 0.024, 0.011), (sx * 0.099, y_mid, z_sole + 0.0555), rot_mat=rot_slope, bevel=0.0024, bevel_segments=1, mat_idx=1)
            _add_box(bm, (0.012, 0.024, 0.022), (sx * 0.150, y_mid, z_sole + 0.028), bevel=0.0, mat_idx=1)
            _add_box(bm, (0.011, 0.022, 0.044), (sx * 0.058, y_mid, z_sole + 0.045), bevel=0.0, mat_idx=1)
            xf_hole = Matrix.Translation(Vector((sx * 0.104, y_mid, z_sole + 0.0405))) @ pin_rot
            _add_cylinder(bm, 0.0126, 0.0126, -0.0092, +0.0092, segments=12, matrix=xf_hole, mat_idx=1)
            _add_cylinder(bm, 0.0076, 0.0076, -0.0098, +0.0098, segments=12, matrix=xf_hole, mat_idx=3)

        _add_box(bm, (0.088, 0.026, 0.024), (0.0, y_mid, z_sole + 0.060), bevel=0.0030, bevel_segments=1, mat_idx=1)
        _add_box(bm, (0.084, 0.024, 0.017), (0.0, y_mid, z_sole + 0.0825), bevel=0.0028, bevel_segments=1, mat_idx=3)
        xf_brg = Matrix.Translation(Vector((0.0, y_mid, 0.0))) @ pin_rot
        _add_cylinder(bm, 0.022, 0.022, -0.0135, +0.0135, segments=14, matrix=xf_brg, mat_idx=3)
        _add_cylinder(bm, 0.0155, 0.0155, -0.0152, +0.0152, segments=12, matrix=xf_brg, mat_idx=2)
        _add_cylinder(bm, 0.0105, 0.0105, -0.0165, +0.0165, segments=10, matrix=xf_brg, mat_idx=4)
        for sx in (-1.0, 1.0):
            _add_socket_bolt(bm, (sx * 0.029, y_mid, z_sole + 0.091), (0.0, 0.0, 1.0), bolt_r=0.0052, bolt_h=0.0038, mat_bolt=2, mat_recess=3, game_lod=True)

    _add_box(bm, (0.094, 0.096, 0.019), (0.0, 0.0, z_sole + 0.0265), bevel=0.0038, bevel_segments=1, mat_idx=3)
    for sx in (-1.0, 1.0):
        for sy in (-1.0, 1.0):
            _add_socket_bolt(bm, (sx * 0.032, sy * 0.032, z_sole + 0.0360), (0.0, 0.0, 1.0), bolt_r=0.0046, bolt_h=0.0030, mat_bolt=2, mat_recess=3, game_lod=True)
    return _finalize_proto_mesh("Proto_Footpad_6_Square", bm, coll, m_list)


# ---------------------------------------------------------------------------
# Deterministic Non-Overlapping Shared-UV Atlas Packer (Headless-Safe)
# ---------------------------------------------------------------------------


def _pack_squares_into_unit_uv(
    weights: Sequence[tuple[str, float]],
    *,
    margin: float = 0.008,
) -> dict[str, tuple[float, float, float]]:
    """Shelf-pack square UV tiles sized proportionally to ``weights`` into ``[margin, 1-margin]^2``.

    Uses binary search over global scale so the tiles tightly fill the ``[0, 1] x [0, 1]`` atlas
    with guaranteed zero overlap and generous mipmap bleed gutters.
    """
    ordered = sorted(weights, key=lambda kv: kv[1], reverse=True)
    usable = 1.0 - 2.0 * margin

    def _try_pack(scale: float) -> dict[str, tuple[float, float, float]] | None:
        placed: dict[str, tuple[float, float, float]] = {}
        x = margin
        y = margin
        row_h = 0.0
        for name, w in ordered:
            side = w * scale
            if side > usable:
                return None
            if x + side > 1.0 - margin + 1e-9:
                x = margin
                y += row_h + margin
                row_h = 0.0
            if y + side > 1.0 - margin + 1e-9:
                return None
            placed[name] = (x, y, side)
            x += side + margin
            row_h = max(row_h, side)
        return placed

    lo = 0.01
    hi = 2.0
    best: dict[str, tuple[float, float, float]] | None = None
    for _ in range(42):
        mid = 0.5 * (lo + hi)
        res = _try_pack(mid)
        if res is not None:
            best = res
            lo = mid
        else:
            hi = mid
    if best is None:
        raise RuntimeError("Failed to pack prototype UV tiles into unit square")
    return best


def _unwrap_and_pack_prototypes(
    protos: dict[str, bpy.types.Object],
    *,
    margin: float = 0.008,
) -> dict[str, tuple[float, float, float]]:
    """Smart-project each prototype individually and pack all 14 onto one shared [0, 1]^2 atlas."""
    # Ensure clean object mode
    if bpy.context.mode != "OBJECT":
        bpy.ops.object.mode_set(mode="OBJECT")

    weights: list[tuple[str, float]] = []
    for key, obj in protos.items():
        mesh = obj.data
        if not mesh.uv_layers:
            mesh.uv_layers.new(name="UVMap")
        mesh.uv_layers.active_index = 0

        bpy.ops.object.select_all(action="DESELECT")
        obj.select_set(True)
        bpy.context.view_layer.objects.active = obj
        bpy.ops.object.mode_set(mode="EDIT")
        bpy.ops.mesh.select_all(action="SELECT")
        bpy.ops.uv.smart_project(
            angle_limit=math.radians(60.0),
            island_margin=0.015,
            area_weight=0.0,
            correct_aspect=True,
            scale_to_bounds=True,
        )
        bpy.ops.object.mode_set(mode="OBJECT")

        area = sum(poly.area for poly in mesh.polygons)
        # Floor linear weight at 0.24 so small hero details (clevises/bolts) keep sharp texels
        weights.append((key, max(0.24, math.sqrt(max(area, 1e-4)))))

    tiles = _pack_squares_into_unit_uv(weights, margin=margin)

    for key, obj in protos.items():
        u0, v0, side = tiles[key]
        uv_layer = obj.data.uv_layers[0].data
        # Normalize current UV bounds cleanly into [0, 1] then map into assigned tile
        us = [d.uv.x for d in uv_layer]
        vs = [d.uv.y for d in uv_layer]
        if not us:
            continue
        umin, umax = min(us), max(us)
        vmin, vmax = min(vs), max(vs)
        span = max(umax - umin, vmax - vmin, 1e-6)
        u_pad = 0.5 * (span - (umax - umin))
        v_pad = 0.5 * (span - (vmax - vmin))
        for d in uv_layer:
            nu = (d.uv.x - umin + u_pad) / span
            nv = (d.uv.y - vmin + v_pad) / span
            d.uv.x = u0 + nu * side
            d.uv.y = v0 + nv * side
        obj.data.update()

    bpy.ops.object.select_all(action="DESELECT")
    return tiles


def _place_prototypes_for_baking(protos: dict[str, bpy.types.Object]) -> None:
    """Space prototypes >= 2.0 m apart in XY while preserving Z=0.0 for Mat_Ti_HeatTint accuracy."""
    cols = 4
    spacing = 2.6
    for idx, obj in enumerate(protos.values()):
        verts = obj.data.vertices
        if verts:
            cx = 0.5 * (min(v.co.x for v in verts) + max(v.co.x for v in verts))
            cy = 0.5 * (min(v.co.y for v in verts) + max(v.co.y for v in verts))
        else:
            cx, cy = 0.0, 0.0
        gx = (idx % cols) * spacing
        gy = (idx // cols) * spacing
        obj.location = Vector((gx - cx, gy - cy, 0.0))


# ---------------------------------------------------------------------------
# Cycles CPU PBR Baking (Albedo + AO + Deferred Smoothness Alpha + Normal)
# ---------------------------------------------------------------------------


def _new_bake_buffer(
    name: str,
    size: int = TEX_SIZE,
    fill_rgba: tuple[float, float, float, float] = (0.0, 0.0, 0.0, 1.0),
) -> bpy.types.Image:
    img = bpy.data.images.new(name=name, width=size, height=size, alpha=True, float_buffer=True)
    img.colorspace_settings.name = "Non-Color"
    arr = np.empty((size * size, 4), dtype=np.float32)
    arr[:, 0] = fill_rgba[0]
    arr[:, 1] = fill_rgba[1]
    arr[:, 2] = fill_rgba[2]
    arr[:, 3] = fill_rgba[3]
    img.pixels.foreach_set(arr.ravel())
    return img


def _read_image_rgba(img: bpy.types.Image) -> np.ndarray:
    w, h = img.size
    arr = np.empty(w * h * 4, dtype=np.float32)
    img.pixels.foreach_get(arr)
    return arr.reshape((h, w, 4))


def _save_png_array(
    arr: np.ndarray,
    filepath: Path,
    *,
    has_alpha: bool = True,
) -> None:
    """Save an [H, W, 4] float32 array in [0, 1] directly to an 8-bit PNG without color-transform distortion."""
    h, w, _ = arr.shape
    filepath.parent.mkdir(parents=True, exist_ok=True)
    img = bpy.data.images.new(
        name=f"__save_{filepath.stem}",
        width=w,
        height=h,
        alpha=has_alpha,
        float_buffer=False,
    )
    img.colorspace_settings.name = "Non-Color"
    img.alpha_mode = "STRAIGHT"
    clamped = np.clip(arr, 0.0, 1.0).astype(np.float32)
    img.pixels.foreach_set(clamped.ravel())
    img.filepath_raw = str(filepath)
    img.file_format = "PNG"

    scene = bpy.context.scene
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGBA" if has_alpha else "RGB"
    scene.render.image_settings.color_depth = "8"
    scene.render.image_settings.compression = 15
    img.save()
    bpy.data.images.remove(img)


def _linear_to_srgb(rgb: np.ndarray) -> np.ndarray:
    c = np.clip(rgb, 0.0, 1.0)
    return np.where(c <= 0.0031308, c * 12.92, 1.055 * np.power(c, 1.0 / 2.4) - 0.055)


def _bind_bake_target_nodes(
    mats: Sequence[bpy.types.Material],
    target_img: bpy.types.Image,
) -> None:
    """Attach/select a disconnected ShaderNodeTexImage targeting ``target_img`` in every material."""
    for mat in mats:
        if not mat.use_nodes or mat.node_tree is None:
            continue
        nodes = mat.node_tree.nodes
        node = nodes.get("__BAKE_TARGET__")
        if node is None:
            node = nodes.new("ShaderNodeTexImage")
            node.name = "__BAKE_TARGET__"
            node.location = (600, -320)
        node.image = target_img
        for n in nodes:
            n.select = False
        node.select = True
        nodes.active = node


def _route_bsdf_socket_to_emission(
    mats: Sequence[bpy.types.Material],
    socket_name: str,
) -> dict[str, tuple[bpy.types.Node, bpy.types.NodeSocket]]:
    """Temporarily route Principled BSDF ``socket_name`` -> Emission -> Material Output for Cycles EMIT bake."""
    saved: dict[str, tuple[bpy.types.Node, bpy.types.NodeSocket]] = {}
    for mat in mats:
        if not mat.use_nodes or mat.node_tree is None:
            continue
        nt = mat.node_tree
        nodes = nt.nodes
        links = nt.links

        out_node = next((n for n in nodes if n.type == "OUTPUT_MATERIAL"), None)
        bsdf = next((n for n in nodes if n.type == "BSDF_PRINCIPLED"), None)
        if out_node is None or bsdf is None:
            continue

        orig_links = list(out_node.inputs["Surface"].links)
        if not orig_links:
            continue
        saved[mat.name] = (out_node, orig_links[0].from_socket)

        emit = nodes.get("__BAKE_EMIT__")
        if emit is None:
            emit = nodes.new("ShaderNodeEmission")
            emit.name = "__BAKE_EMIT__"
            emit.location = (420, -180)
        emit.inputs["Strength"].default_value = 1.0
        for ln in list(emit.inputs["Color"].links):
            links.remove(ln)

        sock = bsdf.inputs.get(socket_name)
        if sock is not None and sock.is_linked:
            links.new(sock.links[0].from_socket, emit.inputs["Color"])
        elif sock is not None:
            val = sock.default_value
            if isinstance(val, (int, float)):
                emit.inputs["Color"].default_value = (float(val), float(val), float(val), 1.0)
            else:
                emit.inputs["Color"].default_value = (float(val[0]), float(val[1]), float(val[2]), 1.0)
        else:
            emit.inputs["Color"].default_value = (0.5, 0.5, 0.5, 1.0)

        for ln in orig_links:
            links.remove(ln)
        links.new(emit.outputs["Emission"], out_node.inputs["Surface"])
    return saved


def _restore_material_outputs(
    mats: Sequence[bpy.types.Material],
    saved: dict[str, tuple[bpy.types.Node, bpy.types.NodeSocket]],
) -> None:
    """Restore original Material Output links and delete temporary __BAKE_EMIT__ nodes."""
    for mat in mats:
        if not mat.use_nodes or mat.node_tree is None:
            continue
        nt = mat.node_tree
        nodes = nt.nodes
        links = nt.links
        if mat.name in saved:
            out_node, orig_sock = saved[mat.name]
            for ln in list(out_node.inputs["Surface"].links):
                links.remove(ln)
            links.new(orig_sock, out_node.inputs["Surface"])
        emit = nodes.get("__BAKE_EMIT__")
        if emit is not None:
            nodes.remove(emit)


def _select_bake_objects(protos: dict[str, bpy.types.Object]) -> None:
    bpy.ops.object.select_all(action="DESELECT")
    first: bpy.types.Object | None = None
    for obj in protos.values():
        obj.hide_viewport = False
        obj.hide_render = False
        obj.select_set(True)
        if first is None:
            first = obj
    if first is not None:
        bpy.context.view_layer.objects.active = first


def _run_cycles_bake_pass(
    protos: dict[str, bpy.types.Object],
    active_mats: Sequence[bpy.types.Material],
    *,
    bake_type: str,
    samples: int,
    fill_rgba: tuple[float, float, float, float],
    label: str,
) -> np.ndarray:
    """Execute one Cycles CPU bake pass across all 14 non-overlapping prototypes and return [H, W, 4]."""
    t0 = time.monotonic()
    scene = bpy.context.scene
    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.cycles.samples = samples
    scene.cycles.use_adaptive_sampling = False
    scene.cycles.use_denoising = False
    scene.cycles.max_bounces = 2
    scene.cycles.diffuse_bounces = 1
    scene.cycles.glossy_bounces = 1
    scene.cycles.ao_bounces = 1

    bake_cfg = scene.render.bake
    bake_cfg.use_selected_to_active = False
    bake_cfg.use_clear = False
    bake_cfg.margin = BAKE_MARGIN
    try:
        bake_cfg.margin_type = "EXTEND"
    except Exception:
        pass
    if bake_type == "NORMAL":
        bake_cfg.normal_space = "TANGENT"
        bake_cfg.normal_r = "POS_X"
        bake_cfg.normal_g = "POS_Y"  # OpenGL +Y (KSP/Unity PNG normal convention)
        bake_cfg.normal_b = "POS_Z"

    buf = _new_bake_buffer(f"__buf_{label}", TEX_SIZE, fill_rgba=fill_rgba)
    _bind_bake_target_nodes(active_mats, buf)
    _select_bake_objects(protos)
    bpy.ops.object.bake(type=bake_type)
    arr = _read_image_rgba(buf)
    bpy.data.images.remove(buf)
    print(f"[Bake] {label:<24s} ({bake_type:<6s}, {samples:2d} spp, {TEX_SIZE}x{TEX_SIZE}) in {time.monotonic() - t0:.1f}s")
    return arr


def _bake_all_textures(
    protos: dict[str, bpy.types.Object],
    mats: dict[str, bpy.types.Material],
) -> None:
    """Bake Flight Metal DIFF, Dark Thermal DIFF (with Deferred Smoothness Alpha), shared NRM, and preview."""
    active_mats = list({m for obj in protos.values() for m in obj.data.materials if m is not None})

    # 1. Shared Geometric AO + Tangent-Space Normal (identical across both finish variants)
    ao_arr = _run_cycles_bake_pass(
        protos, active_mats, bake_type="AO", samples=16, fill_rgba=(1.0, 1.0, 1.0, 1.0), label="shared_AO"
    )
    nrm_arr = _run_cycles_bake_pass(
        protos, active_mats, bake_type="NORMAL", samples=4, fill_rgba=(0.5, 0.5, 1.0, 1.0), label="shared_NRM"
    )
    # Normalize RGB vectors cleanly and save 8-bit RGB PNG
    nrm_out = np.ones((TEX_SIZE, TEX_SIZE, 4), dtype=np.float32)
    nrm_out[:, :, :3] = np.clip(nrm_arr[:, :, :3], 0.0, 1.0)
    _save_png_array(nrm_out, NRM_PATH, has_alpha=False)

    # 2. Shared Metallic pass (identical across both finishes except minor Ti delta; bake per finish for accuracy)
    def _bake_finish_diff(finish_key: str, out_path: Path) -> np.ndarray:
        apply_finish_variant(finish_key, mats)

        saved = _route_bsdf_socket_to_emission(active_mats, "Base Color")
        try:
            albedo_lin = _run_cycles_bake_pass(
                protos, active_mats, bake_type="EMIT", samples=4, fill_rgba=(0.18, 0.19, 0.21, 1.0), label=f"{finish_key}_albedo"
            )
        finally:
            _restore_material_outputs(active_mats, saved)

        saved = _route_bsdf_socket_to_emission(active_mats, "Roughness")
        try:
            rough_arr = _run_cycles_bake_pass(
                protos, active_mats, bake_type="EMIT", samples=4, fill_rgba=(0.40, 0.40, 0.40, 1.0), label=f"{finish_key}_rough"
            )
        finally:
            _restore_material_outputs(active_mats, saved)

        saved = _route_bsdf_socket_to_emission(active_mats, "Metallic")
        try:
            metal_arr = _run_cycles_bake_pass(
                protos, active_mats, bake_type="EMIT", samples=4, fill_rgba=(0.85, 0.85, 0.85, 1.0), label=f"{finish_key}_metal"
            )
        finally:
            _restore_material_outputs(active_mats, saved)

        # Gentle geometric AO crease emphasis + linear -> sRGB conversion
        ao_gain = 0.72 + 0.28 * np.clip(ao_arr[:, :, :1], 0.0, 1.0)
        rgb_srgb = _linear_to_srgb(albedo_lin[:, :, :3] * ao_gain)

        # Deferred + KSP/Bumped Specular Smoothness in Alpha (Phase 3.6 crisp metallic curve):
        #   Chrome ~235-242, Kapton ~215, Stainless/DLC Bellows ~205-220, Alum/Ti ~170-195, EPDM Rubber ~17
        rough = np.clip(rough_arr[:, :, 0], 0.0, 1.0)
        metal = np.clip(metal_arr[:, :, 0], 0.0, 1.0)
        smoothness = np.clip(np.power(1.0 - rough, 1.15) * (0.35 + 0.65 * metal), 0.065, 0.96)

        rgba = np.empty((TEX_SIZE, TEX_SIZE, 4), dtype=np.float32)
        rgba[:, :, :3] = rgb_srgb
        rgba[:, :, 3] = smoothness
        _save_png_array(rgba, out_path, has_alpha=True)

        a_u8 = (smoothness * 255.0).astype(np.float32)
        print(
            f"[Bake] Saved {out_path.name}: RGB mean=({rgb_srgb[:,:,0].mean()*255:.0f},"
            f"{rgb_srgb[:,:,1].mean()*255:.0f},{rgb_srgb[:,:,2].mean()*255:.0f}), "
            f"Smoothness Alpha min/mean/max={a_u8.min():.0f}/{a_u8.mean():.0f}/{a_u8.max():.0f}"
        )
        return rgba

    flight_rgba = _bake_finish_diff("flight_metal", DIFF_FLIGHT_PATH)
    dark_rgba = _bake_finish_diff("dark_thermal", DIFF_DARK_PATH)

    # 3. 1024x1024 2x2 Visual Inspection Preview Composite (Flight | Dark / Smoothness | Normal)
    # Note: Blender image arrays are bottom-up (row 0 = bottom), so row 512..1024 is TOP!
    def _down4(img_rgba: np.ndarray) -> np.ndarray:
        # Clean 4x4 box downsample: 2048 -> 512
        return img_rgba.reshape((512, 4, 512, 4, 4)).mean(axis=(1, 3))

    q_tl = _down4(flight_rgba)
    q_tr = _down4(dark_rgba)
    q_bl_alpha = _down4(flight_rgba)[:, :, 3:4]
    q_bl = np.concatenate([q_bl_alpha, q_bl_alpha, q_bl_alpha, np.ones((512, 512, 1), dtype=np.float32)], axis=2)
    q_br = _down4(nrm_out)

    preview = np.ones((1024, 1024, 4), dtype=np.float32)
    preview[512:1024, 0:512, :3] = q_tl[:, :, :3]
    preview[512:1024, 512:1024, :3] = q_tr[:, :, :3]
    preview[0:512, 0:512, :3] = q_bl[:, :, :3]
    preview[0:512, 512:1024, :3] = q_br[:, :, :3]
    # Crisp 2px dark divider cross
    preview[511:513, :, :3] = 0.08
    preview[:, 511:513, :3] = 0.08
    _save_png_array(preview, PREVIEW_PATH, has_alpha=False)
    print(f"[Bake] Saved 1024x1024 atlas preview: {PREVIEW_PATH}")


# ---------------------------------------------------------------------------
# KSP Material, Rigid Colliders & Export Hierarchy Builders
# ---------------------------------------------------------------------------


def _create_ksp_material() -> bpy.types.Material:
    """Create the single io_object_mu KSP/Bumped Specular material shared by all ALR-25 meshes."""
    mat = bpy.data.materials.new(name="ALR25_Mat")
    mat.use_nodes = False
    mp = mat.mumatprop
    mp.name = "ALR25_Mat"
    mp.shaderName = "KSP/Bumped Specular"

    c_main = mp.color.properties.add()
    c_main.name = "_Color"
    c_main.value = (1.0, 1.0, 1.0, 1.0)

    c_spec = mp.color.properties.add()
    c_spec.name = "_SpecColor"
    c_spec.value = (0.80, 0.80, 0.80, 1.0)

    f_shin = mp.float3.properties.add()
    f_shin.name = "_Shininess"
    f_shin.value = 0.65

    f_opac = mp.float3.properties.add()
    f_opac.name = "_Opacity"
    f_opac.value = 1.0

    t_main = mp.texture.properties.add()
    t_main.name = "_MainTex"
    t_main.tex = "alr25_flight_metal_DIFF"
    t_main.type = False  # TT_TEXTURE
    t_main.scale = (1.0, 1.0)
    t_main.offset = (0.0, 0.0)

    t_bump = mp.texture.properties.add()
    t_bump.name = "_BumpMap"
    t_bump.tex = "alr25_NRM"
    t_bump.type = True  # TT_NORMAL_MAP
    t_bump.scale = (1.0, 1.0)
    t_bump.offset = (0.0, 0.0)

    return mat


def _assign_single_material(mesh: bpy.types.Mesh, mat: bpy.types.Material) -> None:
    mesh.materials.clear()
    mesh.materials.append(mat)
    if len(mesh.polygons) > 0:
        mesh.polygons.foreach_set("material_index", [0] * len(mesh.polygons))
    mesh.update()


def _clone_merged_radial(
    name: str,
    src_meshes_and_angles: Sequence[tuple[bpy.types.Mesh, float]],
    ksp_mat: bpy.types.Material,
    *,
    weld_ring_seams: bool = False,
) -> bpy.types.Mesh:
    """Clone UV-unwrapped prototype meshes rotated around Z into one single static Mesh."""
    bm_out = bmesh.new()
    uv_out = bm_out.loops.layers.uv.new("UVMap")

    for src_mesh, az_rad in src_meshes_and_angles:
        rot = Matrix.Rotation(az_rad, 4, "Z")
        bm_src = bmesh.new()
        bm_src.from_mesh(src_mesh)
        bm_src.verts.ensure_lookup_table()
        uv_src = bm_src.loops.layers.uv.active

        vert_map = [bm_out.verts.new(rot @ v.co) for v in bm_src.verts]
        for f in bm_src.faces:
            try:
                nf = bm_out.faces.new([vert_map[v.index] for v in f.verts])
                nf.smooth = True
                nf.material_index = 0
                if uv_src is not None:
                    for src_l, dst_l in zip(f.loops, nf.loops):
                        dst_l[uv_out].uv = src_l[uv_src].uv.copy()
            except ValueError:
                pass
        bm_src.free()

    if weld_ring_seams:
        # Weld open boundary vertices on the 4 azimuthal cut planes (0, 90, 180, 270 deg),
        # then re-split only sharp (>34 deg) edges so the 360-deg cylinder is seamless while CNC steps stay crisp
        bm_out.edges.ensure_lookup_table()
        seam_verts = list(
            {
                v
                for e in bm_out.edges
                if e.is_boundary
                for v in e.verts
                if abs(v.co.x) < 1e-3 or abs(v.co.y) < 1e-3
            }
        )
        if seam_verts:
            bmesh.ops.remove_doubles(bm_out, verts=seam_verts, dist=5e-4)
            bm_out.normal_update()
            sharp = [
                e
                for e in bm_out.edges
                if not e.is_boundary and e.calc_face_angle(0.0) > math.radians(34.0)
            ]
            if sharp:
                bmesh.ops.split_edges(bm_out, edges=sharp)

    _triangulate_ngons(bm_out)
    out_mesh = bpy.data.meshes.new(name)
    bm_out.to_mesh(out_mesh)
    bm_out.free()
    _assign_single_material(out_mesh, ksp_mat)
    if len(out_mesh.polygons) > 0:
        out_mesh.polygons.foreach_set("use_smooth", [True] * len(out_mesh.polygons))
    out_mesh.calc_loop_triangles()
    out_mesh.update()
    return out_mesh


def _make_empty(
    name: str,
    coll: bpy.types.Collection,
    parent: bpy.types.Object | None = None,
    *,
    location: tuple[float, float, float] = (0.0, 0.0, 0.0),
    rotation_quat: tuple[float, float, float, float] | None = None,
) -> bpy.types.Object:
    obj = bpy.data.objects.new(name, None)
    obj.empty_display_type = "PLAIN_AXES"
    obj.empty_display_size = 0.05
    obj.rotation_mode = "QUATERNION"
    obj.location = Vector(location)
    if rotation_quat is not None:
        obj.rotation_quaternion = Quaternion(rotation_quat).normalized()
    coll.objects.link(obj)
    if parent is not None:
        obj.parent = parent
    return obj


def _make_box_collider(
    name: str,
    coll: bpy.types.Collection,
    parent: bpy.types.Object,
    *,
    size: tuple[float, float, float],
    center: tuple[float, float, float] = (0.0, 0.0, 0.0),
    location: tuple[float, float, float] = (0.0, 0.0, 0.0),
    rotation_z_rad: float = 0.0,
) -> bpy.types.Object:
    """Create a rigid io_object_mu MU_COL_BOX primitive collider (no ModuleWheelSuspension)."""
    col = _make_empty(name, coll, parent, location=location)
    if abs(rotation_z_rad) > 1e-9:
        col.rotation_quaternion = Quaternion((0.0, 0.0, 1.0), rotation_z_rad)
    bpy.context.view_layer.objects.active = col
    mp = col.muproperties
    mp.collider = "MU_COL_BOX"
    mp.isTrigger = False
    mp.separate = True
    mp.size = size
    mp.center = center
    return col


def _make_capsule_collider(
    name: str,
    coll: bpy.types.Collection,
    parent: bpy.types.Object,
    *,
    radius: float,
    height: float,
    direction: str = "MU_Z",
    center: tuple[float, float, float] = (0.0, 0.0, 0.0),
) -> bpy.types.Object:
    """Create a rigid io_object_mu MU_COL_CAPSULE primitive collider aligned along local Z."""
    col = _make_empty(name, coll, parent)
    bpy.context.view_layer.objects.active = col
    mp = col.muproperties
    mp.collider = "MU_COL_CAPSULE"
    mp.isTrigger = False
    mp.separate = True
    mp.radius = radius
    mp.height = height
    mp.direction = direction  # MU_Z -> Unity Y-axis (dir_map['MU_Z'] == 1)
    mp.center = center
    return col


def _set_quat_key(
    obj: bpy.types.Object,
    quat_wxyz: tuple[float, float, float, float],
    frame: int,
    prev_quats: dict[str, Quaternion],
) -> None:
    q = Quaternion(quat_wxyz).normalized()
    prev = prev_quats.get(obj.name)
    if prev is not None and q.dot(prev) < 0.0:
        q = -q
    prev_quats[obj.name] = q.copy()
    obj.rotation_quaternion = q
    obj.keyframe_insert(data_path="rotation_quaternion", frame=frame)


def _finalize_nla_clip(obj: bpy.types.Object, clip_name: str = ANIM_CLIP_NAME) -> None:
    """Convert fcurves to safe linear Hermite tangents (zero div-by-zero) and push to named NLA track."""
    ad = obj.animation_data
    if ad is None or ad.action is None:
        return
    action = ad.action
    for fc in action.fcurves:
        kps = fc.keyframe_points
        n = len(kps)
        for kp in kps:
            kp.interpolation = "LINEAR"
            kp.handle_left_type = "FREE"
            kp.handle_right_type = "FREE"
        # Set explicit finite-difference tangent handles with strictly non-zero dx = 0.5 frames
        # so io_object_mu's `dy / dx` matches exact piecewise-linear slopes with zero overshoot.
        for i, kp in enumerate(kps):
            x, y = float(kp.co.x), float(kp.co.y)
            if i > 0:
                xp, yp = float(kps[i - 1].co.x), float(kps[i - 1].co.y)
                slope_in = (y - yp) / max(x - xp, 1e-4)
            else:
                slope_in = 0.0
            if i + 1 < n:
                xn, yn = float(kps[i + 1].co.x), float(kps[i + 1].co.y)
                slope_out = (yn - y) / max(xn - x, 1e-4)
            else:
                slope_out = 0.0
            kp.handle_left = (x - 0.5, y - 0.5 * slope_in)
            kp.handle_right = (x + 0.5, y + 0.5 * slope_out)
        fc.update()

    track = ad.nla_tracks.new()
    track.name = clip_name
    strip = track.strips.new(name=clip_name, start=0, action=action)
    strip.frame_start = 0
    strip.frame_end = ANIM_FRAME_END
    ad.action = None


def _build_export_hierarchy(
    proto_meshes: dict[str, bpy.types.Mesh],
    ksp_mat: bpy.types.Material,
) -> tuple[bpy.types.Object, dict[str, int]]:
    """Assemble the clean KSP export hierarchy under ALR25_Root -> ALR25_Model with rigid colliders & ALR_Deploy."""
    coll_exp = _ensure_collection("ALR25_Export")

    # Prepare shared prototype Mesh datablocks with single KSP/Bumped Specular material
    for m in proto_meshes.values():
        _assign_single_material(m, ksp_mat)

    root = _make_empty("ALR25_Root", coll_exp, None)
    root.muproperties.modelType = "PART"
    bpy.context.scene.musceneprops.modelType = "PART"

    # Intermediate model container: keeps exact name "ALR25_Model" inside KSP (since KSP renames the .mu root)
    # and gives io_object_mu a clean animation root ("ALR25_Root/ALR25_Model") with zero warnings!
    model = _make_empty("ALR25_Model", coll_exp, root)

    # 1. Frame_SlimFlange (4x tiled 90-deg ring sectors + 8 hollow-bore perimeter box colliders)
    flange_mesh = _clone_merged_radial(
        "Frame_SlimFlange_Mesh",
        [(proto_meshes["SlimFlangeSector"], math.radians(90.0 * i)) for i in range(4)],
        ksp_mat,
        weld_ring_seams=True,
    )
    flange_obj = bpy.data.objects.new("Frame_SlimFlange", flange_mesh)
    flange_obj.rotation_mode = "QUATERNION"
    coll_exp.objects.link(flange_obj)
    flange_obj.parent = model

    # 8 tangent box colliders around the 2.5 m rim (keeps central r < 1.13 m engine bore 100% open!)
    r_col_mid = 1.205
    for i in range(8):
        ang = math.radians(22.5 + 45.0 * i)
        _make_box_collider(
            f"Ring_Collider_{i}",
            coll_exp,
            flange_obj,
            size=(0.15, 0.92, ALR25_PARAMS.flange_h),
            center=(0.0, 0.0, 0.0),
            location=(r_col_mid * math.cos(ang), r_col_mid * math.sin(ang), ALR25_PARAMS.flange_z_center),
            rotation_z_rad=ang,
        )

    # 2. Legs_3x, Legs_4x, Legs_6x groups (each with matched SlimFlange_Clevises, CompactRimless_Pads,
    #    UpperWrapLugs, animated legs + rigid colliders + 4 toggleable footpads)
    frames = list(range(0, ANIM_FRAME_END + 1, ANIM_FRAME_STEP))
    stats: dict[str, int] = {"flange_tris": len(flange_mesh.loop_triangles)}

    for n_legs in (3, 4, 6):
        p = make_alr25_params(n_legs)
        group = _make_empty(f"Legs_{n_legs}x", coll_exp, model)

        # Matched SlimFlange lower clevises (Blender strips .NNN -> Unity name "SlimFlange_Clevises")
        clevis_specs = [
            (proto_meshes["SlimFlange_Clevis"], math.radians(az_deg + sign * p.brace_az_deg))
            for az_deg in p.leg_azimuths_deg
            for sign in (-1.0, 1.0)
        ]
        clevis_mesh = _clone_merged_radial(f"SlimFlange_Clevises_{n_legs}x_Mesh", clevis_specs, ksp_mat)
        clevis_obj = bpy.data.objects.new("SlimFlange_Clevises", clevis_mesh)
        clevis_obj.rotation_mode = "QUATERNION"
        coll_exp.objects.link(clevis_obj)
        clevis_obj.parent = group

        # Matched CompactRimless flush curved pads (Unity name "CompactRimless_Pads")
        compact_specs = [
            (proto_meshes["Compact_BracePad"], math.radians(az_deg + sign * p.brace_az_deg))
            for az_deg in p.leg_azimuths_deg
            for sign in (-1.0, 1.0)
        ] + [
            (proto_meshes["Compact_LugPad"], math.radians(az_deg))
            for az_deg in p.leg_azimuths_deg
        ]
        compact_mesh = _clone_merged_radial(f"CompactRimless_Pads_{n_legs}x_Mesh", compact_specs, ksp_mat)
        compact_obj = bpy.data.objects.new("CompactRimless_Pads", compact_mesh)
        compact_obj.rotation_mode = "QUATERNION"
        coll_exp.objects.link(compact_obj)
        compact_obj.parent = group

        # Matched UpperWrapLugs + grab/attachment box colliders (active in BOTH SlimFlange & CompactRimless!)
        lug_specs = [(proto_meshes["UpperWrapLug"], math.radians(az_deg)) for az_deg in p.leg_azimuths_deg]
        lug_mesh = _clone_merged_radial(f"UpperWrapLugs_{n_legs}x_Mesh", lug_specs, ksp_mat)
        lug_obj = bpy.data.objects.new(f"UpperWrapLugs_{n_legs}x", lug_mesh)
        lug_obj.rotation_mode = "QUATERNION"
        coll_exp.objects.link(lug_obj)
        lug_obj.parent = group

        for k, az_deg in enumerate(p.leg_azimuths_deg):
            az = math.radians(az_deg)
            _make_box_collider(
                f"Lug_Collider_{n_legs}x_{k}",
                coll_exp,
                lug_obj,
                size=(0.14, 0.24, 0.38),
                center=(0.0, 0.0, 0.0),
                location=((p.radius + 0.03) * math.cos(az), (p.radius + 0.03) * math.sin(az), 0.27),
                rotation_z_rad=az,
            )

        # Build animated leg assemblies Leg0..LegN-1
        s0 = solve_leg(0, p)
        leg_rigs: list[dict[str, bpy.types.Object]] = []
        for k, az_deg in enumerate(p.leg_azimuths_deg):
            az = math.radians(az_deg)
            leg_empty = _make_empty(f"Leg{k}", coll_exp, group)

            upper = bpy.data.objects.new("UpperTube", proto_meshes["UpperTube"])
            upper.rotation_mode = "QUATERNION"
            upper.location = Vector(local_to_world(s0.anchor_a, az))
            coll_exp.objects.link(upper)
            upper.parent = leg_empty

            mid = bpy.data.objects.new("MidSleeve", proto_meshes["MidSleeve"])
            mid.rotation_mode = "QUATERNION"
            mid.location = Vector((p.clevis_axis_offset, 0.0, s0.s_collar))
            coll_exp.objects.link(mid)
            mid.parent = upper

            # Rigid telescoping capsule collider tracking the main leg barrel
            _make_capsule_collider(
                "Leg_Collider",
                coll_exp,
                mid,
                radius=0.062,
                height=1.10,
                direction="MU_Z",
                center=(0.0, 0.0, 0.0),
            )

            rod = bpy.data.objects.new("InnerPiston", proto_meshes["InnerPiston"])
            rod.rotation_mode = "QUATERNION"
            rod.location = Vector((p.clevis_axis_offset, 0.0, s0.l_main))
            coll_exp.objects.link(rod)
            rod.parent = upper

            b1_out = bpy.data.objects.new("Brace1_Outer", proto_meshes["BraceOuter"])
            b1_out.rotation_mode = "QUATERNION"
            coll_exp.objects.link(b1_out)
            b1_out.parent = leg_empty

            b1_in = bpy.data.objects.new("Brace1_Inner", proto_meshes["BraceInner"])
            b1_in.rotation_mode = "QUATERNION"
            coll_exp.objects.link(b1_in)
            b1_in.parent = leg_empty

            b2_out = bpy.data.objects.new("Brace2_Outer", proto_meshes["BraceOuter"])
            b2_out.rotation_mode = "QUATERNION"
            coll_exp.objects.link(b2_out)
            b2_out.parent = leg_empty

            b2_in = bpy.data.objects.new("Brace2_Inner", proto_meshes["BraceInner"])
            b2_in.rotation_mode = "QUATERNION"
            coll_exp.objects.link(b2_in)
            b2_in.parent = leg_empty

            gimbal = _make_empty("AnkleGimbal", coll_exp, leg_empty)

            # Rigid flat box collider seated at exact footpad ground sole (z = -0.072 m)
            _make_box_collider(
                "Footpad_Collider",
                coll_exp,
                gimbal,
                size=(0.36, 0.36, 0.044),
                center=(0.0, 0.0, -p.footpad_ankle_h + 0.022),
            )

            # 4 independent B9PartSwitch-toggleable footpads (strip_nnn exports exact shared names)
            for fp_name in (
                "Footpad_1_Saucer",
                "Footpad_3_Octagonal",
                "Footpad_4_TriLobe",
                "Footpad_6_Square",
            ):
                fp_obj = bpy.data.objects.new(fp_name, proto_meshes[fp_name])
                fp_obj.rotation_mode = "QUATERNION"
                coll_exp.objects.link(fp_obj)
                fp_obj.parent = gimbal

            leg_rigs.append(
                {
                    "upper": upper,
                    "mid": mid,
                    "rod": rod,
                    "b1_out": b1_out,
                    "b1_in": b1_in,
                    "b2_out": b2_out,
                    "b2_in": b2_in,
                    "gimbal": gimbal,
                }
            )

        # Keyframe exact closed-form kinematics across frames 0..100
        prev_quats: dict[str, Quaternion] = {}
        for frame in frames:
            st = solve_leg(frame, p)
            for k, az_deg in enumerate(p.leg_azimuths_deg):
                az = math.radians(az_deg)
                objs = leg_rigs[k]

                _set_quat_key(objs["upper"], _basis_for_leg_frame(st.leg_dir, st.leg_normal, az), frame, prev_quats)

                objs["mid"].location = Vector((p.clevis_axis_offset, 0.0, st.s_collar))
                objs["mid"].keyframe_insert(data_path="location", frame=frame)

                objs["rod"].location = Vector((p.clevis_axis_offset, 0.0, st.l_main))
                objs["rod"].keyframe_insert(data_path="location", frame=frame)

                for b_loc, c_loc, o_key, i_key in (
                    (st.anchor_b1, st.collar_c1, "b1_out", "b1_in"),
                    (st.anchor_b2, st.collar_c2, "b2_out", "b2_in"),
                ):
                    b_w = local_to_world(b_loc, az)
                    c_w = local_to_world(c_loc, az)
                    up_hint = (0.0, 0.0, 1.0)

                    objs[o_key].location = Vector(b_w)
                    objs[o_key].keyframe_insert(data_path="location", frame=frame)
                    _set_quat_key(objs[o_key], basis_to_quaternion(aim_basis_z(b_w, c_w, up_hint)), frame, prev_quats)

                    objs[i_key].location = Vector(c_w)
                    objs[i_key].keyframe_insert(data_path="location", frame=frame)
                    _set_quat_key(objs[i_key], basis_to_quaternion(aim_basis_z(c_w, b_w, up_hint)), frame, prev_quats)

                objs["gimbal"].location = Vector(local_to_world(st.tip, az))
                objs["gimbal"].keyframe_insert(data_path="location", frame=frame)
                _set_quat_key(objs["gimbal"], _basis_for_footpad(st.footpad_normal, az), frame, prev_quats)

        # Convert every animated leg object to an NLA track named "ALR_Deploy"
        for objs in leg_rigs:
            for obj in objs.values():
                _finalize_nla_clip(obj, ANIM_CLIP_NAME)

        # Track active visible 4-leg triangle budget
        if n_legs == 4:
            leg_tris = (
                len(proto_meshes["UpperTube"].loop_triangles)
                + len(proto_meshes["MidSleeve"].loop_triangles)
                + len(proto_meshes["InnerPiston"].loop_triangles)
                + 2 * len(proto_meshes["BraceOuter"].loop_triangles)
                + 2 * len(proto_meshes["BraceInner"].loop_triangles)
            )
            stats["4leg_clevis_tris"] = len(clevis_mesh.loop_triangles)
            stats["4leg_lug_tris"] = len(lug_mesh.loop_triangles)
            stats["4leg_legs_tris"] = 4 * leg_tris
            stats["4leg_fp1_tris"] = 4 * len(proto_meshes["Footpad_1_Saucer"].loop_triangles)
            stats["4leg_fp3_tris"] = 4 * len(proto_meshes["Footpad_3_Octagonal"].loop_triangles)
            stats["4leg_fp4_tris"] = 4 * len(proto_meshes["Footpad_4_TriLobe"].loop_triangles)
            stats["4leg_fp6_tris"] = 4 * len(proto_meshes["Footpad_6_Square"].loop_triangles)

    return root, stats


# ---------------------------------------------------------------------------
# KSP Part Config Generator (oops-alr-250.cfg)
# ---------------------------------------------------------------------------


def _write_part_cfg(cfg_path: Path) -> None:
    cfg_text = """// OOPS Aerospace — ALR-25 'Insight' Articulated Landing Ring (2.5 m)
// Rigid-collider articulated landing ring with 3/4/6-leg symmetry, Slim Flange / Compact Rimless
// wrap-collar frames, four selectable footpads, and continuous 30-60 deg stance control.

PART
{
    name = oops-alr-250
    module = Part
    author = OOPS Aerospace

    MODEL
    {
        model = OOPS_Parts/Parts/ALR/oops-alr-250
    }
    scale = 1.0
    rescaleFactor = 1.0

    // Stack-node wrap-collar seam (adds only 40 mm stack height; upper wrap-lugs hug tank above)
    node_stack_top = 0.0, 0.02, 0.0, 0.0, 1.0, 0.0, 2
    node_stack_bottom = 0.0, -0.02, 0.0, 0.0, -1.0, 0.0, 2

    // attachment rules: stack, srfAttach, allowStack, allowSrfAttach, allowCollision
    attachRules = 1,0,1,1,0

    TechRequired = advLanding
    entryCost = 11200
    cost = 2800
    category = Ground
    subcategory = 0
    title = ALR-25 'Insight' Articulated Landing Ring
    manufacturer = OOPS Aerospace
    description = Born after OOPS Flight Dynamics grew tired of watching perfectly good 2.5 m landers pogo-stick back into orbit on spring-loaded toothpicks. This low-profile CNC landing ring hugs the tank seam cleanly, locks out zero-bounce rigid legs at any stance between 30 and 60 degrees, and stretches to clear even your most over-ambitious vacuum bell. Warranty void if used to kick boulders on Minmus.

    mass = 0.58
    dragModelType = default
    maximum_drag = 0.2
    minimum_drag = 0.2
    angularDrag = 2
    crashTolerance = 14
    maxTemp = 2000
    breakingForce = 200
    breakingTorque = 200
    bulkheadProfiles = size2
    tags = oops alr insight landing leg ring gear tripod quad hex lander duna mun minmus

    VABORGANIZER
    {
        organizerSubcategory = legs
    }

    MODULE
    {
        name = ModuleOOPSArticulatedLeg
        animationName = ALR_Deploy
        targetSplayDeg = 45
        minSplayDeg = 30
        maxSplayDeg = 60
        splayMinNorm = 0.40
        splayMaxNorm = 1.00
        baseDurationSec = 4.0
        maxStrokeMeters = 0.75
    }

    MODULE
    {
        name = ModuleB9PartSwitch
        moduleID = legCount
        switcherDescription = Leg Count
        affectDragCubes = false

        SUBTYPE
        {
            name = 3Leg
            title = 3-Leg Tripod
            descriptionSummary = 120-deg tripod stance (-0.11 t)
            descriptionDetail = Three legs mathematically cannot wobble on uneven ground. Flight Directors still squint nervously until the engine shuts down.
            transform = Legs_3x
            addedMass = -0.11
            addedCost = -550
            primaryColor = #7a838e
            secondaryColor = #48505a
        }
        SUBTYPE
        {
            name = 4Leg
            title = 4-Leg Standard
            defaultSubtypePriority = 10
            descriptionSummary = 90-deg standard quad stance
            descriptionDetail = The sensible default for crews who enjoy waking up with the hatch still pointing at the sky.
            transform = Legs_4x
            addedMass = 0.0
            addedCost = 0
            primaryColor = #9aa4b0
            secondaryColor = #555f6b
        }
        SUBTYPE
        {
            name = 6Leg
            title = 6-Leg Heavy
            descriptionSummary = 60-deg heavy hex stance (+0.24 t)
            descriptionDetail = Six points of contact for heavy descent stages, steep crater walls, and pilots whose idea of a gentle touchdown is 13.9 m/s.
            transform = Legs_6x
            addedMass = 0.24
            addedCost = 1100
            primaryColor = #c2cbd6
            secondaryColor = #5c6673
        }
    }

    MODULE
    {
        name = ModuleB9PartSwitch
        moduleID = frameStyle
        switcherDescription = Frame Style
        affectDragCubes = false

        SUBTYPE
        {
            name = SlimFlange
            title = Slim Flange
            defaultSubtypePriority = 10
            descriptionSummary = Continuous CNC-machined structural ring
            descriptionDetail = A wafer-thin milled collar with hollow engine bore and underside lightening pockets, mostly so the machinists could show off.
            transform = Frame_SlimFlange
            transform = SlimFlange_Clevises
            addedMass = 0.0
            addedCost = 0
            primaryColor = #b8c0c8
            secondaryColor = #555d66
        }
        SUBTYPE
        {
            name = CompactRimless
            title = Compact Rimless
            descriptionSummary = Flush curved tank brackets (-0.08 t)
            descriptionDetail = Leaves the entire ring back at the VAB and bolts curved CNC pads straight onto the tank seam. Mass engineers wept with joy.
            transform = CompactRimless_Pads
            addedMass = -0.08
            addedCost = -250
            primaryColor = #6c7580
            secondaryColor = #383e46
        }
    }

    MODULE
    {
        name = ModuleB9PartSwitch
        moduleID = footpadStyle
        switcherDescription = Footpad
        affectDragCubes = false

        SUBTYPE
        {
            name = RibbedSaucer
            title = Ribbed Saucer
            defaultSubtypePriority = 10
            descriptionSummary = Classic spun aluminum dish
            descriptionDetail = Ten radial ribs and an upturned ski lip. Doubles as an emergency sled if horizontal velocity was not quite zero.
            transform = Footpad_1_Saucer
            primaryColor = #c4ccd4
            secondaryColor = #6d7680
        }
        SUBTYPE
        {
            name = OctagonalBoot
            title = Octagonal Dust-Boot
            descriptionSummary = Octagon pad with EPDM dust gaiter
            descriptionDetail = Keeps abrasive Duna regolith out of the ankle bearings and looks suspiciously tactical in press photos.
            transform = Footpad_3_Octagonal
            primaryColor = #9aa3ad
            secondaryColor = #25282e
        }
        SUBTYPE
        {
            name = TriLobeRocker
            title = Tri-Lobe Rocker
            descriptionSummary = Articulated 3-toe titanium claw
            descriptionDetail = Grips jagged basalt and suspiciously lumpy crater floors without pitching the whole lander onto its solar panels.
            transform = Footpad_4_TriLobe
            primaryColor = #8a94a0
            secondaryColor = #4e5660
        }
        SUBTYPE
        {
            name = HeavySquare
            title = Heavy Square Outrigger
            descriptionSummary = Twin-webbed expedition outrigger (+0.06 t)
            descriptionDetail = Overbuilt chamfered square pads with twin I-beam gussets, rated for parking an entire outpost where no road was ever planned.
            transform = Footpad_6_Square
            addedMass = 0.06
            addedCost = 220
            primaryColor = #78828e
            secondaryColor = #3a4048
        }
    }

    MODULE
    {
        name = ModuleB9PartSwitch
        moduleID = finish
        switcherDescription = Finish
        affectDragCubes = false

        SUBTYPE
        {
            name = FlightMetal
            title = Flight Metal
            defaultSubtypePriority = 10
            descriptionSummary = Brushed satin titanium and 7075 aluminum
            descriptionDetail = Bare aerospace metalwork with gold Kapton accents. Reflects sunlight cleanly and hides minor scorch marks from optimistic staging.
            primaryColor = #c0c8d2
            secondaryColor = #c89428
            TEXTURE
            {
                texture = OOPS_Parts/Parts/ALR/alr25_flight_metal_DIFF
                currentTexture = alr25_flight_metal_DIFF
                baseTransform = ALR25_Model
                shaderProperty = _MainTex
            }
        }
        SUBTYPE
        {
            name = DarkThermal
            title = Dark Thermal
            descriptionSummary = Hard-anodized charcoal-graphite finish
            descriptionDetail = Glossy stealth-anodized dark hardware for thermal control, dramatic Munar silhouettes, and crews who insist everything match the heatshield.
            primaryColor = #2b3038
            secondaryColor = #b88422
            TEXTURE
            {
                texture = OOPS_Parts/Parts/ALR/alr25_dark_thermal_DIFF
                currentTexture = alr25_flight_metal_DIFF
                baseTransform = ALR25_Model
                shaderProperty = _MainTex
            }
        }
    }
}
"""
    cfg_path.parent.mkdir(parents=True, exist_ok=True)
    cfg_path.write_text(cfg_text, encoding="utf-8")
    print(f"[CFG] Wrote {cfg_path}")


# ---------------------------------------------------------------------------
# Main Pipeline Entry Point
# ---------------------------------------------------------------------------


def main() -> int:
    t0 = time.monotonic()
    PARTS_DIR.mkdir(parents=True, exist_ok=True)
    stale_tex_dir = STAGE_ROOT / "Textures"
    if stale_tex_dir.exists():
        shutil.rmtree(stale_tex_dir)

    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.frame_start = 0
    scene.frame_end = ANIM_FRAME_END
    scene.render.fps = ANIM_FPS

    # Enable Taniwha's io_object_mu add-on
    addon_utils.enable("io_object_mu", default_set=False, persistent=False)
    from io_object_mu.export_mu import export as mu_export  # type: ignore[import-not-found]

    # 1. Build 14 unique game-ready prototype meshes with Phase 2 Cycles PBR materials
    mats = create_pbr_materials(finish="flight_metal")
    coll_proto = _ensure_collection("BakePrototypes")
    p = ALR25_PARAMS

    protos: dict[str, bpy.types.Object] = {
        "SlimFlangeSector": _build_proto_slim_flange_sector(p, coll_proto, mats),
        "SlimFlange_Clevis": _build_proto_slim_lower_clevis(p, coll_proto, mats),
        "Compact_BracePad": _build_proto_compact_brace_pad(p, coll_proto, mats),
        "Compact_LugPad": _build_proto_compact_lug_pad(p, coll_proto, mats),
        "UpperWrapLug": _build_proto_upper_wrap_lug(p, coll_proto, mats),
        "UpperTube": _build_proto_upper_tube(p, coll_proto, mats),
        "MidSleeve": _build_proto_mid_sleeve(p, coll_proto, mats),
        "InnerPiston": _build_proto_inner_piston(p, coll_proto, mats),
        "BraceOuter": _build_proto_brace_outer(p, coll_proto, mats),
        "BraceInner": _build_proto_brace_inner(p, coll_proto, mats),
        "Footpad_1_Saucer": _build_proto_footpad_1_saucer(p, coll_proto, mats),
        "Footpad_3_Octagonal": _build_proto_footpad_3_octagonal(p, coll_proto, mats),
        "Footpad_4_TriLobe": _build_proto_footpad_4_trilobe(p, coll_proto, mats),
        "Footpad_6_Square": _build_proto_footpad_6_square(p, coll_proto, mats),
    }

    for k, obj in protos.items():
        obj.data.calc_loop_triangles()
        print(f"[Proto] {k:<22s} verts={len(obj.data.vertices):5d} tris={len(obj.data.loop_triangles):5d}")

    # 2. Unwrap & pack all 14 prototypes onto one high-texel 2048x2048 UV atlas
    tiles = _unwrap_and_pack_prototypes(protos, margin=0.008)
    print(f"[UV] Packed {len(tiles)} prototype tiles onto [0, 1]^2 (margin=0.008):")
    for k, (u0, v0, side) in tiles.items():
        print(f"     {k:<22s} u={u0:.3f} v={v0:.3f} size={side:.3f} ({side * TEX_SIZE:.0f} px)")

    # 3. Space prototypes cleanly in XY (keeping Z=0.0) and bake Cycles PBR maps
    _place_prototypes_for_baking(protos)
    _bake_all_textures(protos, mats)

    # Detach UV-unwrapped prototype Mesh datablocks and remove temporary bake objects
    proto_meshes: dict[str, bpy.types.Mesh] = {}
    for k, obj in protos.items():
        mesh = obj.data
        mesh.use_fake_user = True
        proto_meshes[k] = mesh
        bpy.data.objects.remove(obj, do_unlink=True)
    bpy.data.collections.remove(coll_proto)

    # 4. Build final KSP export hierarchy with single KSP/Bumped Specular material, rigid colliders & ALR_Deploy
    ksp_mat = _create_ksp_material()
    root_obj, stats = _build_export_hierarchy(proto_meshes, ksp_mat)

    # Park at frame 0 (Stowed) so exported .mu base pose matches animation t=0.0
    scene.frame_set(0)
    bpy.context.view_layer.update()

    # Save inspection .blend before export
    bpy.ops.wm.save_as_mainfile(filepath=str(EXPORT_BLEND_PATH))
    print(f"[Export] Saved export rig .blend: {EXPORT_BLEND_PATH}")

    # 5. Export binary KSP .mu via Taniwha's io_object_mu
    t_exp = time.monotonic()
    mu = mu_export.export_object(root_obj, str(MU_PATH))
    print(f"[Export] Exported {MU_PATH} ({MU_PATH.stat().st_size / 1024:.1f} KB) in {time.monotonic() - t_exp:.1f}s")
    print(f"[Export] Materials={len(mu.materials)}, Textures={len(mu.textures)}, AnimRoot={mu.anim_root!r}")
    for level, msg in mu.messages:
        print(f"[io_object_mu {level}] {msg}")

    # Print active visible 4-Leg triangle budget summary
    base_4leg = stats["flange_tris"] + stats["4leg_clevis_tris"] + stats["4leg_lug_tris"] + stats["4leg_legs_tris"]
    print(
        "[Budget] Active visible 4-Leg Standard (SlimFlange) tris: "
        f"#1 Saucer={base_4leg + stats['4leg_fp1_tris']:,} | "
        f"#3 Octagonal={base_4leg + stats['4leg_fp3_tris']:,} | "
        f"#4 Tri-Lobe={base_4leg + stats['4leg_fp4_tris']:,} | "
        f"#6 Square={base_4leg + stats['4leg_fp6_tris']:,}"
    )

    # 6. Write KSP part config
    _write_part_cfg(CFG_PATH)

    print(f"[Phase 3] Complete in {time.monotonic() - t0:.1f}s -> staged bundle: {STAGE_ROOT}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
