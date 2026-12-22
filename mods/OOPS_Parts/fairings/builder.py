"""Parametric Blender 4.2.9 LTS 3D builder & animator for OOPS RHF Clamshell Fairings.

Phase 2 high-craft geometry + procedural Cycles PBR support for any ``RHFParams`` family
member (hero focus: ``RHF-37 'Saltie'``, 3.75 m):
  - Stationary CNC base collar with **Option A Flush Recessed Multi-Knuckle Titanium Piano
    Hinges** (5/7/7/9 interlocking Ti-6Al-4V knuckles by tier; 7 on RHF-37 = 4 collar + 3 leaf),
    continuous dark MoS2-coated steel hinge pin with machined hex retaining end-caps, flush
    countersunk socket-head flange bolts, and **zero external protrusion beyond R = D/2 when
    closed (0 deg)**.
  - Symmetrical 2-leaf 0..90 deg clamshell shells for all 5 discrete heights (Short 1.2D ..
    Long 3.0D), C1 blunt tangent-ogive OML, animation-locked physical-meter ``PhysUV`` &
    ``ShellCoords`` UV layers, crisp stepped tongue-and-groove labyrinth thermal seam, braided
    graphite/Inconel rope seal, detailed CNC cam-hook latch claws & tapered striker pins, and
    interior machined X-braced orthogrid/isogrid ribs.
  - Twin recessed 2-body telescoping hydraulic actuators per leaf (ActuatorBarrel + ActuatorRod
    + Heim clevises + braided stainless hydraulic flex hoses + molded accordion elastomer
    wipers) driven by exact closed-form kinematics from ``kinematics.py`` (0.0000 mm drift).
  - All 3 internal Payload Decks with chamfered CNC socket bolts, truss clevis nodes, and
    auto-sizing rings: TrussPedestal, FlatBulkhead, and DeployRail.

Blender 4.2 LTS rules enforced:
  - Smooth polygon shading + EDGE_SPLIT (~34 deg) on hard CNC metal (zero use_auto_smooth).
  - Zero EDGE_SPLIT + smooth SubSurf on molded elastomer wiper boots.
  - recalc_face_normals + normal_update before every bevel; guard f.is_valid on materials.
"""

from __future__ import annotations

import math
from typing import Sequence

import bmesh  # type: ignore[import-not-found]
import bpy  # type: ignore[import-not-found]
from mathutils import Matrix, Quaternion, Vector  # type: ignore[import-not-found]

from mods.OOPS_Parts.fairings.kinematics import (
    HEIGHT_ORDER,
    RHF37_PARAMS,
    RHFParams,
    hinge_pivot_world,
    latch_station_heights,
    ogive_constants,
    oml_radius_and_slope,
    piano_knuckle_spans,
    solve_actuator,
)
from mods.OOPS_Parts.fairings.materials_pbr import (
    FinishName,
    create_phase2_materials,
)


# ---------------------------------------------------------------------------
# Phase 1 fallback clay materials (kept for backwards compatibility)
# ---------------------------------------------------------------------------


def _make_principled(
    name: str,
    color: tuple[float, float, float],
    *,
    metallic: float = 0.0,
    roughness: float = 0.45,
    specular: float = 0.5,
    coat: float = 0.0,
    emission: tuple[float, float, float] | None = None,
    emission_strength: float = 0.0,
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
        if emission is not None and "Emission Color" in bsdf.inputs:
            bsdf.inputs["Emission Color"].default_value = (*emission, 1.0)
            if "Emission Strength" in bsdf.inputs:
                bsdf.inputs["Emission Strength"].default_value = emission_strength
    return mat


def create_phase1_materials() -> dict[str, bpy.types.Material]:
    """Create distinct clay/anodized-metal/graphite/gold Phase 1 studio materials."""
    m_steel_shell = _make_principled(
        "Mat_Shell_Stainless", (0.58, 0.62, 0.66), metallic=0.86, roughness=0.29, coat=0.06
    )
    m_tps = _make_principled(
        "Mat_Shell_TPS", (0.030, 0.033, 0.038), metallic=0.04, roughness=0.80, specular=0.18
    )
    m_alu = _make_principled("Mat_Collar_CNC", (0.46, 0.50, 0.54), metallic=0.84, roughness=0.34)
    m_steel = _make_principled("Mat_Steel_Fastener", (0.76, 0.79, 0.83), metallic=0.94, roughness=0.20)
    m_graph = _make_principled(
        "Mat_Graphite_Seal", (0.020, 0.022, 0.026), metallic=0.06, roughness=0.85, specular=0.15
    )
    return {
        "shell_dorsal": m_steel_shell,
        "shell_windward": m_tps,
        "shell_nose_rcc": m_tps,
        "stainless": m_steel_shell,
        "tps": m_tps,
        "collar_alu": m_alu,
        "orthogrid_alu": m_alu,
        "liner_dark": _make_principled("Mat_Interior_Liner", (0.075, 0.088, 0.108), metallic=0.22, roughness=0.62),
        "ti_forged": _make_principled("Mat_Ti_Forged", (0.11, 0.13, 0.16), metallic=0.84, roughness=0.36),
        "pin_mos2": _make_principled("Mat_Pin_MoS2", (0.045, 0.052, 0.062), metallic=0.90, roughness=0.22),
        "chrome": _make_principled("Mat_Chrome_Rod", (0.86, 0.89, 0.92), metallic=0.98, roughness=0.10),
        "braided_hose": m_steel,
        "elastomer_wiper": m_graph,
        "graphite": m_graph,
        "gold": _make_principled("Mat_Gold_Anodize", (0.82, 0.56, 0.14), metallic=0.94, roughness=0.20),
        "steel": m_steel,
        "work_light": _make_principled(
            "Mat_Work_Light",
            (1.0, 0.94, 0.80),
            metallic=0.0,
            roughness=0.18,
            emission=(1.0, 0.92, 0.72),
            emission_strength=3.8,
        ),
        "ref_tank": _make_principled("Mat_Ref_Tank", (0.07, 0.08, 0.10), metallic=0.22, roughness=0.64),
    }


# ---------------------------------------------------------------------------
# Blender 4.2 safe BMesh geometry primitives
# ---------------------------------------------------------------------------


def _ensure_collection(name: str, parent: bpy.types.Collection | None = None) -> bpy.types.Collection:
    coll = bpy.data.collections.new(name)
    if parent is None:
        bpy.context.scene.collection.children.link(coll)
    else:
        parent.children.link(coll)
    return coll


def _set_faces_mat(faces: Sequence[bmesh.types.BMFace], mat_idx: int) -> None:
    for f in faces:
        if f.is_valid:
            f.material_index = mat_idx


def _finalize_mesh(
    name: str,
    bm: bmesh.types.BMesh,
    collection: bpy.types.Collection,
    materials: Sequence[bpy.types.Material],
    *,
    split_angle_deg: float = 34.0,
    use_edge_split: bool = True,
    subsurf_levels: int = 0,
) -> bpy.types.Object:
    """Finalize a BMesh into a smooth-shaded Blender 4.2 mesh with optional EDGE_SPLIT or SUBSURF."""
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    mesh = bpy.data.meshes.new(name)
    bm.to_mesh(mesh)
    bm.free()

    for mat in materials:
        mesh.materials.append(mat)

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


def _add_box(
    bm: bmesh.types.BMesh,
    size_xyz: tuple[float, float, float],
    center: tuple[float, float, float] = (0.0, 0.0, 0.0),
    *,
    rot_mat: Matrix | None = None,
    bevel: float = 0.0,
    bevel_segments: int = 1,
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
        faces = [f for f in faces if f.is_valid] + [
            f for f in b_res.get("faces", []) if f.is_valid
        ]
    _set_faces_mat(faces, mat_idx)


def _add_cylinder_z(
    bm: bmesh.types.BMesh,
    r1: float,
    r2: float,
    z0: float,
    z1: float,
    *,
    segments: int = 28,
    center_xy: tuple[float, float] = (0.0, 0.0),
    matrix: Matrix | None = None,
    cap_ends: bool = True,
    mat_idx: int = 0,
) -> None:
    depth = abs(z1 - z0)
    if depth < 1e-7:
        return
    z_mid = 0.5 * (z0 + z1)
    xf_local = Matrix.Translation(Vector((center_xy[0], center_xy[1], z_mid)))
    if z1 < z0:
        xf_local = xf_local @ Matrix.Rotation(math.pi, 4, "X")
    xf = (matrix if matrix is not None else Matrix.Identity(4)) @ xf_local
    res = bmesh.ops.create_cone(
        bm,
        cap_ends=cap_ends,
        cap_tris=False,
        segments=segments,
        radius1=r1,
        radius2=r2,
        depth=depth,
        matrix=xf,
    )
    verts = res["verts"]
    faces = list({f for v in verts for f in v.link_faces})
    bmesh.ops.recalc_face_normals(bm, faces=faces)
    _set_faces_mat(faces, mat_idx)


def _add_cylinder_between(
    bm: bmesh.types.BMesh,
    p0: tuple[float, float, float],
    p1: tuple[float, float, float],
    r0: float,
    r1: float | None = None,
    *,
    segments: int = 16,
    cap_ends: bool = True,
    mat_idx: int = 0,
) -> None:
    v0 = Vector(p0)
    v1 = Vector(p1)
    dv = v1 - v0
    length = dv.length
    if length < 1e-7:
        return
    mid = 0.5 * (v0 + v1)
    quat = dv.normalized().to_track_quat("Z", "Y")
    xf = Matrix.Translation(mid) @ quat.to_matrix().to_4x4()
    res = bmesh.ops.create_cone(
        bm,
        cap_ends=cap_ends,
        cap_tris=False,
        segments=segments,
        radius1=r0,
        radius2=r0 if r1 is None else r1,
        depth=length,
        matrix=xf,
    )
    verts = res["verts"]
    faces = list({f for v in verts for f in v.link_faces})
    bmesh.ops.recalc_face_normals(bm, faces=faces)
    _set_faces_mat(faces, mat_idx)


def _add_socket_bolt(
    bm: bmesh.types.BMesh,
    origin: tuple[float, float, float],
    normal: tuple[float, float, float],
    radius: float,
    *,
    washer_mat: int,
    head_mat: int,
    recess_mat: int,
    protrusion: float | None = None,
) -> None:
    """Add a chamfered aerospace countersunk washer + socket-head cap bolt along ``normal``."""
    v_o = Vector(origin)
    v_n = Vector(normal).normalized()
    h = (0.65 * radius) if protrusion is None else protrusion
    # Countersunk washer seat
    _add_cylinder_between(
        bm,
        tuple(v_o - v_n * (0.35 * radius)),
        tuple(v_o + v_n * (0.28 * h)),
        radius * 1.38,
        radius * 1.24,
        segments=14,
        mat_idx=washer_mat,
    )
    # Chamfered cylindrical socket cap head
    _add_cylinder_between(
        bm,
        tuple(v_o + v_n * (0.10 * h)),
        tuple(v_o + v_n * (0.82 * h)),
        radius,
        radius * 0.94,
        segments=14,
        mat_idx=head_mat,
    )
    # Beveled crown rim + dark hex-drive center socket
    _add_cylinder_between(
        bm,
        tuple(v_o + v_n * (0.82 * h)),
        tuple(v_o + v_n * h),
        radius * 0.94,
        radius * 0.72,
        segments=14,
        mat_idx=head_mat,
    )
    _add_cylinder_between(
        bm,
        tuple(v_o + v_n * (0.85 * h)),
        tuple(v_o + v_n * (1.03 * h)),
        radius * 0.48,
        radius * 0.44,
        segments=6,
        mat_idx=recess_mat,
    )


def _add_annular_sector(
    bm: bmesh.types.BMesh,
    r_in: float,
    r_out: float,
    z0: float,
    z1: float,
    ang0_rad: float,
    ang1_rad: float,
    *,
    segments: int = 24,
    cap_angles: bool = True,
    mat_idx: int = 0,
) -> None:
    """Create a watertight annular cylindrical arc spanning ``[ang0_rad, ang1_rad]``."""
    full_circle = abs((ang1_rad - ang0_rad) - 2.0 * math.pi) < 1e-5
    n_verts = segments if full_circle else segments + 1
    ring_bi: list[bmesh.types.BMVert] = []
    ring_bo: list[bmesh.types.BMVert] = []
    ring_ti: list[bmesh.types.BMVert] = []
    ring_to: list[bmesh.types.BMVert] = []

    for i in range(n_verts):
        t = i / segments
        ang = ang0_rad + (ang1_rad - ang0_rad) * t
        c, s = math.cos(ang), math.sin(ang)
        ring_bi.append(bm.verts.new(Vector((r_in * c, r_in * s, z0))))
        ring_bo.append(bm.verts.new(Vector((r_out * c, r_out * s, z0))))
        ring_ti.append(bm.verts.new(Vector((r_in * c, r_in * s, z1))))
        ring_to.append(bm.verts.new(Vector((r_out * c, r_out * s, z1))))

    faces: list[bmesh.types.BMFace] = []
    for i in range(segments):
        inext = (i + 1) % n_verts
        faces.append(bm.faces.new((ring_bo[i], ring_bo[inext], ring_to[inext], ring_to[i])))
        faces.append(bm.faces.new((ring_bi[inext], ring_bi[i], ring_ti[i], ring_ti[inext])))
        faces.append(bm.faces.new((ring_ti[i], ring_to[i], ring_to[inext], ring_ti[inext])))
        faces.append(bm.faces.new((ring_bi[inext], ring_bo[inext], ring_bo[i], ring_bi[i])))

    if not full_circle and cap_angles:
        faces.append(bm.faces.new((ring_bi[0], ring_bo[0], ring_to[0], ring_ti[0])))
        faces.append(bm.faces.new((ring_bo[-1], ring_bi[-1], ring_ti[-1], ring_to[-1])))

    bmesh.ops.recalc_face_normals(bm, faces=faces)
    _set_faces_mat(faces, mat_idx)


def _add_extruded_xz_polygon(
    bm: bmesh.types.BMesh,
    pts_xz: Sequence[tuple[float, float]],
    y0: float,
    y1: float,
    *,
    bevel: float = 0.0,
    bevel_segments: int = 1,
    mat_idx: int = 0,
) -> None:
    """Extrude a closed 2D polygon in X-Z across ``[y0, y1]``."""
    n = len(pts_xz)
    front = [bm.verts.new(Vector((x, y0, z))) for x, z in pts_xz]
    back = [bm.verts.new(Vector((x, y1, z))) for x, z in pts_xz]
    faces: list[bmesh.types.BMFace] = [
        bm.faces.new(front),
        bm.faces.new(list(reversed(back))),
    ]
    for k in range(n):
        kn = (k + 1) % n
        faces.append(bm.faces.new((front[k], front[kn], back[kn], back[k])))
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
        faces = [f for f in faces if f.is_valid] + [
            f for f in b_res.get("faces", []) if f.is_valid
        ]
    _set_faces_mat(faces, mat_idx)


def _add_tube_along_points(
    bm: bmesh.types.BMesh,
    points: Sequence[tuple[float, float, float]],
    radius: float,
    *,
    sides: int = 12,
    mat_idx: int = 0,
) -> None:
    """Sweep a circular tube cleanly along a 3D polyline using parallel transport frames."""
    if len(points) < 2:
        return
    vecs = [Vector(pt) for pt in points]
    rings: list[list[bmesh.types.BMVert]] = []
    u_prev: Vector | None = None
    for i, pt in enumerate(vecs):
        if i == 0:
            tang = (vecs[1] - vecs[0]).normalized()
        elif i == len(vecs) - 1:
            tang = (vecs[-1] - vecs[-2]).normalized()
        else:
            tang = (vecs[i + 1] - vecs[i - 1]).normalized()
        if u_prev is None:
            ref = Vector((1.0, 0.0, 0.0)) if abs(tang.x) < 0.9 else Vector((0.0, 1.0, 0.0))
            u_dir = tang.cross(ref).normalized()
        else:
            # Parallel-transport previous normal to prevent twisting along curved flex hoses
            u_proj = u_prev - tang * u_prev.dot(tang)
            if u_proj.length < 1e-6:
                ref = Vector((1.0, 0.0, 0.0)) if abs(tang.x) < 0.9 else Vector((0.0, 1.0, 0.0))
                u_dir = tang.cross(ref).normalized()
            else:
                u_dir = u_proj.normalized()
        v_dir = tang.cross(u_dir).normalized()
        u_prev = u_dir
        ring = []
        for s in range(sides):
            ang = 2.0 * math.pi * s / sides
            offset = radius * (math.cos(ang) * u_dir + math.sin(ang) * v_dir)
            ring.append(bm.verts.new(pt + offset))
        rings.append(ring)

    faces: list[bmesh.types.BMFace] = []
    for i in range(len(rings) - 1):
        r0, r1 = rings[i], rings[i + 1]
        for s in range(sides):
            sn = (s + 1) % sides
            faces.append(bm.faces.new((r0[s], r0[sn], r1[sn], r1[s])))
    faces.append(bm.faces.new(list(reversed(rings[0]))))
    faces.append(bm.faces.new(rings[-1]))
    bmesh.ops.recalc_face_normals(bm, faces=faces)
    _set_faces_mat(faces, mat_idx)


def _add_flush_knuckle_barrel(
    bm: bmesh.types.BMesh,
    x_pin: float,
    z_pin: float,
    y0: float,
    y1: float,
    r_knuck: float,
    r_pin: float,
    *,
    knuck_mat: int,
    bushing_mat: int,
) -> None:
    """Create a precision chamfered Ti-6Al-4V piano-hinge knuckle barrel + end bushings along Y."""
    w = y1 - y0
    bev = min(0.0028 * (r_knuck / 0.017), 0.14 * w)
    # Main cylindrical barrel with chamfered axial ends
    _add_cylinder_between(bm, (x_pin, y0 + bev, z_pin), (x_pin, y1 - bev, z_pin), r_knuck, r_knuck, segments=26, mat_idx=knuck_mat)
    _add_cylinder_between(bm, (x_pin, y0, z_pin), (x_pin, y0 + bev, z_pin), r_knuck * 0.88, r_knuck, segments=26, mat_idx=knuck_mat)
    _add_cylinder_between(bm, (x_pin, y1 - bev, z_pin), (x_pin, y1, z_pin), r_knuck, r_knuck * 0.88, segments=26, mat_idx=knuck_mat)
    # Recessed precision stainless bearing bushing collars visible between interlocking knuckles
    bush_t = 0.0007 * (r_knuck / 0.017)
    _add_cylinder_between(bm, (x_pin, y0 - bush_t, z_pin), (x_pin, y0 + 0.0005, z_pin), r_pin * 1.34, segments=20, mat_idx=bushing_mat)
    _add_cylinder_between(bm, (x_pin, y1 - 0.0005, z_pin), (x_pin, y1 + bush_t, z_pin), r_pin * 1.34, segments=20, mat_idx=bushing_mat)


# ---------------------------------------------------------------------------
# 1. Stationary Base Collar + Option A Flush Multi-Knuckle Piano Hinges
# ---------------------------------------------------------------------------


def _build_base_collar(
    p: RHFParams,
    coll: bpy.types.Collection,
    mats: dict[str, bpy.types.Material],
) -> bpy.types.Object:
    """Build stationary CNC base collar, Option A flush recessed piano hinges, & actuator bays."""
    mat_list = [
        mats["collar_alu"],  # 0: CNC machined collar cylinder & flanges
        mats["ti_forged"],   # 1: Ti-6Al-4V piano hinge knuckles, straps, pocket bezels & clevises
        mats["pin_mos2"],    # 2: MoS2 steel hinge pin & clevis pins
        mats["graphite"],    # 3: perimeter compressible thermal seal strip
        mats["steel"],       # 4: stainless socket-head bolts, bushings & hex pin end-caps
        mats["liner_dark"],  # 5: recessed dark structural bay floors & collar webs
        mats["gold"],        # 6: hydraulic manifold fittings
    ]
    bm = bmesh.new()
    R = p.radius
    r_bore = p.r_bore
    z_top = p.z_collar_top
    z_rec_floor = p.z_hinge_recess_floor
    alpha_rec = p.hinge_recess_half_ang_rad  # 15 deg half-width of chamfered flush hinge pocket
    bay_half_ang = max(alpha_rec, math.asin(min(0.45, max(abs(y) for y in p.actuator_y_fracs) + 0.068)))

    # 1a. Lower continuous mounting base ring & flush lower titanium bezel (ZERO overlap / ZERO Z-fighting!)
    _add_annular_sector(bm, r_bore, R - 0.012 * R, 0.0, 0.044 * R, 0.0, 2.0 * math.pi, segments=96, mat_idx=0)
    # Recessed lower inner shelf lip for payload deck seating
    _add_annular_sector(bm, r_bore - 0.030 * R, r_bore, 0.0, 0.032 * R, 0.0, 2.0 * math.pi, segments=72, mat_idx=1)
    # Flush lower anodized mating bezel band right at Z=0 (exact radius R -> flush on 3.75m KSP tanks!)
    _add_annular_sector(bm, R - 0.012 * R, R, 0.0, 0.024 * R, 0.0, 2.0 * math.pi, segments=128, mat_idx=1)

    # 1b. Unified single-mesh 360-deg outer collar cylinder wall (vertex-shared below hinge pockets with
    #     tight supporting guard loops around recess corners -> dead-smooth cylindrical shading, zero crease!)
    z_strap_bot = z_rec_floor - 0.095 * R  # Lower recess strap landing shelf (0.184 R)
    r_outer_wall_in = R - 0.048 * R
    r_inner_wall_out = r_bore + 0.038 * R

    eps_guard = 0.0045  # ~0.26 deg supporting guard loop flanking each pocket edge
    arc_specs = (
        (-alpha_rec, +alpha_rec, 12, True),
        (+alpha_rec, +alpha_rec + eps_guard, 1, False),
        (+alpha_rec + eps_guard, math.pi - alpha_rec - eps_guard, 50, False),
        (math.pi - alpha_rec - eps_guard, math.pi - alpha_rec, 1, False),
        (math.pi - alpha_rec, math.pi + alpha_rec, 12, True),
        (math.pi + alpha_rec, math.pi + alpha_rec + eps_guard, 1, False),
        (math.pi + alpha_rec + eps_guard, 2.0 * math.pi - alpha_rec - eps_guard, 50, False),
        (2.0 * math.pi - alpha_rec - eps_guard, 2.0 * math.pi - alpha_rec, 1, False),
    )
    ang_ring: list[float] = []
    seg_in_rec: list[bool] = []
    for a_s, a_e, n_s, is_rec in arc_specs:
        for idx_s in range(n_s):
            ang_ring.append(a_s + (a_e - a_s) * (idx_s / n_s))
            seg_in_rec.append(is_rec)
    n_ring = len(ang_ring)
    z_wall_levels = (
        0.024 * R,
        z_strap_bot - 0.012 * R,
        z_strap_bot - 0.004 * R,
        z_strap_bot,
        z_top - 0.012 * R,
    )
    w_out: list[list[bmesh.types.BMVert | None]] = []
    w_in: list[list[bmesh.types.BMVert | None]] = []
    for iz, zv in enumerate(z_wall_levels):
        row_o: list[bmesh.types.BMVert | None] = []
        row_i: list[bmesh.types.BMVert | None] = []
        for k, ang in enumerate(ang_ring):
            if iz == 4 and seg_in_rec[k] and seg_in_rec[(k - 1) % n_ring]:
                row_o.append(None)
                row_i.append(None)
                continue
            ca, sa = math.cos(ang), math.sin(ang)
            row_o.append(bm.verts.new(Vector((R * ca, R * sa, zv))))
            row_i.append(bm.verts.new(Vector((r_outer_wall_in * ca, r_outer_wall_in * sa, zv))))
        w_out.append(row_o)
        w_in.append(row_i)

    wall_faces: list[bmesh.types.BMFace] = []
    for iz in range(3):
        for k in range(n_ring):
            kn = (k + 1) % n_ring
            wall_faces.append(bm.faces.new((w_out[iz][k], w_out[iz][kn], w_out[iz + 1][kn], w_out[iz + 1][k])))
            wall_faces.append(bm.faces.new((w_in[iz][kn], w_in[iz][k], w_in[iz + 1][k], w_in[iz + 1][kn])))
    for k in range(n_ring):
        kn = (k + 1) % n_ring
        wall_faces.append(bm.faces.new((w_in[0][kn], w_out[0][kn], w_out[0][k], w_in[0][k])))
        if seg_in_rec[k]:
            wall_faces.append(bm.faces.new((w_in[3][k], w_out[3][k], w_out[3][kn], w_in[3][kn])))
        else:
            wall_faces.append(bm.faces.new((w_out[3][k], w_out[3][kn], w_out[4][kn], w_out[4][k])))
            wall_faces.append(bm.faces.new((w_in[3][kn], w_in[3][k], w_in[4][k], w_in[4][kn])))
            wall_faces.append(bm.faces.new((w_in[4][k], w_out[4][k], w_out[4][kn], w_in[4][kn])))
        if seg_in_rec[k] != seg_in_rec[(k - 1) % n_ring]:
            if seg_in_rec[k]:
                wall_faces.append(bm.faces.new((w_out[3][k], w_in[3][k], w_in[4][k], w_out[4][k])))
            else:
                wall_faces.append(bm.faces.new((w_in[3][k], w_out[3][k], w_out[4][k], w_in[4][k])))
    bmesh.ops.recalc_face_normals(bm, faces=wall_faces)
    _set_faces_mat(wall_faces, 0)

    # Main solid collar top bezels, inner ring walls, decks, gussets & perimeter flange bolts
    solid_arcs = (
        (bay_half_ang, math.pi - bay_half_ang),
        (math.pi + bay_half_ang, 2.0 * math.pi - bay_half_ang),
    )

    for a0, a1 in solid_arcs:
        # Subtle recessed titanium parting bezel at the collar top edge
        _add_annular_sector(bm, R - 0.024 * R, R, z_top - 0.012 * R, z_top - 0.004 * R, a0, a1, segments=52, mat_idx=1)
        # Inner cylindrical structural ring wall
        _add_annular_sector(bm, r_bore, r_inner_wall_out, 0.044 * R, z_top - 0.018 * R, a0, a1, segments=48, mat_idx=0)
        # Top machined flange deck
        _add_annular_sector(bm, r_bore, R - 0.022 * R, z_top - 0.018 * R, z_top - 0.005 * R, a0, a1, segments=48, mat_idx=0)
        # Perimeter braided graphite thermal gasket strip right along the parting line
        _add_annular_sector(bm, R - 0.034 * R, R - 0.014 * R, z_top - 0.006 * R, z_top + 0.0015 * R, a0, a1, segments=48, mat_idx=3)
        # Internal CNC radial web gussets inside hollow collar box section
        for k in range(1, 8):
            ang = a0 + (a1 - a0) * (k / 8.0)
            rmid = 0.5 * (r_inner_wall_out + r_outer_wall_in)
            w_rad = r_outer_wall_in - r_inner_wall_out + 0.01 * R
            _add_box(
                bm,
                (w_rad, 0.014 * R, z_top - 0.068 * R),
                (rmid * math.cos(ang), rmid * math.sin(ang), 0.5 * (0.044 * R + z_top - 0.018 * R)),
                rot_mat=Matrix.Rotation(ang, 4, "Z"),
                mat_idx=5,
            )
        # Recessed perimeter socket-head bolts on top collar flange
        for k in range(1, 10):
            ang = a0 + (a1 - a0) * (k / 10.0)
            rb = R - 0.056 * R
            _add_socket_bolt(
                bm,
                (rb * math.cos(ang), rb * math.sin(ang), z_top - 0.005 * R),
                (0.0, 0.0, 1.0),
                0.0065 * R,
                washer_mat=1,
                head_mat=4,
                recess_mat=2,
            )

    # 1c. Option A Flush Recessed Multi-Knuckle Titanium Piano Hinge + Actuator Bay (at +X and -X)
    collar_spans, _ = piano_knuckle_spans(p)
    r_pocket_back = R - 0.050 * R  # Recessed inner titanium pocket backing wall
    r_strap_seat = R - 0.011 * R   # Shallow recessed landing pocket for flush knuckle mounting straps

    for side in (+1, -1):
        alpha0 = 0.0 if side == +1 else math.pi
        a_bay0 = alpha0 - bay_half_ang
        a_bay1 = alpha0 + bay_half_ang
        a_rec0 = alpha0 - alpha_rec
        a_rec1 = alpha0 + alpha_rec

        # Recessed titanium lower strap landing shelf (Z in [z_strap_bot .. z_rec_floor], inset to r_strap_seat!)
        _add_annular_sector(bm, r_pocket_back, r_strap_seat, z_strap_bot, z_rec_floor, a_rec0, a_rec1, segments=16, mat_idx=1)
        # Crisp slim titanium lower sill trim lip seated cleanly inside the pocket above z_strap_bot (zero wall overlap!)
        _add_annular_sector(bm, r_strap_seat, R - 0.0015 * R, z_strap_bot, z_strap_bot + 0.0055 * R, a_rec0, a_rec1, segments=16, mat_idx=1)

        # Dark recessed inner pocket back wall behind the piano hinge knuckles (clears rotating heel & actuators!)
        _add_annular_sector(bm, r_pocket_back - 0.014 * R, r_pocket_back, z_strap_bot, z_rec_floor + 0.018 * R, a_rec0, a_rec1, segments=16, mat_idx=5)

        # Crisp chamfered left & right vertical pocket cheek end-plates seated cleanly INSIDE the cutout opening
        for s_edge, ang_e in ((-1, a_rec0), (+1, a_rec1)):
            ang_in = ang_e - s_edge * 0.0040
            c_e, s_e = math.cos(ang_in), math.sin(ang_in)
            r_chk_out = R - 0.0018 * R
            r_mid = 0.5 * (r_pocket_back + r_chk_out)
            w_rad = r_chk_out - r_pocket_back
            # Chamfered cheek wall spanning from z_strap_bot up to z_top - 0.005 R
            _add_box(
                bm,
                (w_rad, 0.0085 * R, (z_top - 0.005 * R) - z_strap_bot),
                (r_mid * c_e, r_mid * s_e, 0.5 * (z_strap_bot + z_top - 0.005 * R)),
                rot_mat=Matrix.Rotation(ang_in, 4, "Z"),
                bevel=0.0020 * R,
                mat_idx=1,
            )

        # Low-profile recessed inner actuator bay sill & dark bay floor (leaves barrels, hoses & fittings clearly visible!)
        _add_annular_sector(bm, r_bore, r_bore + 0.024 * R, 0.044 * R, 0.145 * R, a_bay0, a_bay1, segments=14, mat_idx=1)
        _add_annular_sector(bm, r_bore + 0.022 * R, r_pocket_back, 0.038 * R, 0.050 * R, a_bay0, a_bay1, segments=14, mat_idx=5)

        # Interlocking Stationary Collar Piano Knuckles (4 on RHF-37) + Flush Curved Straps & Socket Bolts!
        x_h = side * p.x_hinge
        z_h = p.z_hinge
        r_knuck = p.hinge_knuckle_radius
        r_pin = p.hinge_pin_radius

        for y0, y1 in collar_spans:
            y_mid = 0.5 * (y0 + y1)
            # 1) Precision beveled Ti-6Al-4V knuckle barrel + bearing bushings
            _add_flush_knuckle_barrel(
                bm,
                x_h,
                z_h,
                y0,
                y1,
                r_knuck,
                r_pin,
                knuck_mat=1,
                bushing_mat=4,
            )
            # 2) Forged titanium gooseneck web bridging barrel cleanly down onto the flush collar strap
            x_back = side * (math.sqrt(max(0.01, (r_pocket_back + 0.004 * R) ** 2 - y_mid ** 2)))
            # Inset strap outer face by 0.0040 R so countersunk socket bolts sit flush inside R with ZERO bump!
            x_outer_strap = side * (math.sqrt(max(0.01, (R - 0.0040 * R) ** 2 - max(abs(y0), abs(y1)) ** 2)))
            poly_collar_strap = [
                (x_back, z_strap_bot + 0.006 * R),
                (x_outer_strap, z_strap_bot + 0.006 * R),
                (x_outer_strap, z_rec_floor + 0.004 * R),
                (x_h + side * r_knuck * 0.92, z_h - 0.002 * R),
                (x_h - side * r_knuck * 0.72, z_h - 0.006 * R),
                (x_back, z_rec_floor - 0.010 * R),
            ]
            _add_extruded_xz_polygon(
                bm,
                poly_collar_strap,
                y0 + 0.001 * R,
                y1 - 0.001 * R,
                bevel=0.0020 * R,
                mat_idx=1,
            )
            # 3) Two crisp flush countersunk stainless hex-socket flange bolts seated cleanly on each collar strap!
            for z_bolt in (z_strap_bot + 0.026 * R, z_strap_bot + 0.068 * R):
                _add_socket_bolt(
                    bm,
                    (x_outer_strap, y_mid, z_bolt),
                    (float(side), 0.0, 0.0),
                    0.0072 * R,
                    washer_mat=2,
                    head_mat=4,
                    recess_mat=2,
                    protrusion=0.0028 * R,
                )

        # Continuous Dark MoS2-Coated Steel Hinge Pin spanning all K knuckles + Machined Hex End-Caps!
        pin_y_max = p.hinge_bank_half_y + 0.010 * R
        _add_cylinder_between(
            bm,
            (x_h, -pin_y_max, z_h),
            (x_h, +pin_y_max, z_h),
            r_pin,
            segments=24,
            mat_idx=2,
        )
        # Machined stainless hex retaining end-caps & circlip washers tucked cleanly inside pocket cheeks
        for sy in (-1, +1):
            _add_cylinder_between(
                bm,
                (x_h, sy * (pin_y_max - 0.002 * R), z_h),
                (x_h, sy * (pin_y_max + 0.006 * R), z_h),
                r_pin * 1.48,
                r_pin * 1.48,
                segments=18,
                mat_idx=1,
            )
            _add_cylinder_between(
                bm,
                (x_h, sy * (pin_y_max + 0.005 * R), z_h),
                (x_h, sy * (pin_y_max + 0.016 * R), z_h),
                r_pin * 1.32,
                r_pin * 1.18,
                segments=6,
                mat_idx=4,
            )

        # Twin lower stationary actuator clevises inside the recessed actuator bay at exact p_base
        for y_f in p.actuator_y_fracs:
            y_act = y_f * R
            x_b = side * p.act_base_x_r * R
            z_b = p.act_base_z_r * R
            ear_gap = 0.015 * R
            ear_t = 0.010 * R
            # Forged base mounting saddle pad with 4 corner socket bolts
            _add_box(
                bm,
                (0.068 * R, 2.0 * (ear_gap + ear_t) + 0.018 * R, 0.016 * R),
                (x_b, y_act, 0.044 * R),
                bevel=0.0022 * R,
                mat_idx=1,
            )
            for sbx in (-0.022 * R, +0.022 * R):
                for sby in (-(ear_gap + ear_t + 0.003 * R), +(ear_gap + ear_t + 0.003 * R)):
                    _add_socket_bolt(
                        bm,
                        (x_b + sbx, y_act + sby, 0.052 * R),
                        (0.0, 0.0, 1.0),
                        0.0042 * R,
                        washer_mat=1,
                        head_mat=4,
                        recess_mat=2,
                    )
            # Dual forged clevis ears flanking the lower Heim rod-end
            for dy in (-(ear_gap + 0.5 * ear_t), +(ear_gap + 0.5 * ear_t)):
                _add_box(
                    bm,
                    (0.046 * R, ear_t, (z_b - 0.040 * R) + 0.022 * R),
                    (x_b, y_act + dy, 0.5 * (0.040 * R + z_b + 0.022 * R)),
                    bevel=0.0025 * R,
                    mat_idx=1,
                )
            # Horizontal lower actuator clevis pin (MoS2 steel) + retaining snap rings
            _add_cylinder_between(
                bm,
                (x_b, y_act - ear_gap - ear_t - 0.007 * R, z_b),
                (x_b, y_act + ear_gap + ear_t + 0.007 * R, z_b),
                0.010 * R,
                segments=16,
                mat_idx=2,
            )
            for sy_r in (-1, +1):
                _add_cylinder_between(
                    bm,
                    (x_b, y_act + sy_r * (ear_gap + ear_t + 0.001 * R), z_b),
                    (x_b, y_act + sy_r * (ear_gap + ear_t + 0.005 * R), z_b),
                    0.013 * R,
                    segments=14,
                    mat_idx=4,
                )
            # Gold hydraulic manifold bulkhead distribution block & hex fitting on bay floor
            _add_box(
                bm,
                (0.032 * R, 0.028 * R, 0.022 * R),
                (x_b + side * 0.042 * R, y_act + 0.026 * R, 0.056 * R),
                bevel=0.002 * R,
                mat_idx=1,
            )
            _add_cylinder_z(
                bm,
                0.009 * R,
                0.009 * R,
                0.066 * R,
                0.084 * R,
                segments=6,
                center_xy=(x_b + side * 0.042 * R, y_act + 0.026 * R),
                mat_idx=6,
            )

    return _finalize_mesh("BaseCollar", bm, coll, mat_list, split_angle_deg=34.0)


# ---------------------------------------------------------------------------
# 2. Clamshell Leaves (All 5 Heights) + Option A Leaf Piano Knuckles + Seam
# ---------------------------------------------------------------------------


def _build_leaf_hinge_hardware(
    p: RHFParams,
    side: int,
    pivot_obj: bpy.types.Object,
    coll: bpy.types.Collection,
    mats: dict[str, bpy.types.Material],
) -> bpy.types.Object:
    """Build pivot-local leaf hinge hardware: interlocking Ti-6Al-4V piano knuckles & actuator gussets."""
    mat_list = [
        mats["ti_forged"],      # 0: Ti-6Al-4V piano knuckles, straps & upper actuator gussets
        mats["orthogrid_alu"],  # 1: curved internal base load ring
        mats["pin_mos2"],       # 2: MoS2 steel clevis pins & bolt sockets
        mats["steel"],          # 3: stainless socket-head bolts & bushings
    ]
    bm = bmesh.new()
    R = p.radius
    piv = Vector(hinge_pivot_world(side, p))

    def to_piv(pt: tuple[float, float, float]) -> tuple[float, float, float]:
        return (pt[0] - piv.x, pt[1] - piv.y, pt[2] - piv.z)

    # 2a. Forged curved inner base load ring on the leaf (ties piano hinge to actuator gussets)
    z0_l = p.z_leaf_base
    z1_l = p.z_leaf_base + 0.058 * R
    ang_start = -0.5 * math.pi if side == +1 else 0.5 * math.pi
    ang_end = +0.5 * math.pi if side == +1 else 1.5 * math.pi
    n_seg = 40
    r_in = R - p.wall_thickness
    r_out = R - p.skin_thickness + 0.002 * R
    rbi, rbo, rti, rto = [], [], [], []
    for i in range(n_seg + 1):
        ang = ang_start + (ang_end - ang_start) * (i / n_seg)
        c, s = math.cos(ang), math.sin(ang)
        rbi.append(bm.verts.new(Vector(to_piv((r_in * c, r_in * s, z0_l)))))
        rbo.append(bm.verts.new(Vector(to_piv((r_out * c, r_out * s, z0_l)))))
        rti.append(bm.verts.new(Vector(to_piv((r_in * c, r_in * s, z1_l)))))
        rto.append(bm.verts.new(Vector(to_piv((r_out * c, r_out * s, z1_l)))))
    faces: list[bmesh.types.BMFace] = []
    for i in range(n_seg):
        faces.append(bm.faces.new((rbo[i], rbo[i + 1], rto[i + 1], rto[i])))
        faces.append(bm.faces.new((rbi[i + 1], rbi[i], rti[i], rti[i + 1])))
        faces.append(bm.faces.new((rti[i], rto[i], rto[i + 1], rti[i + 1])))
        faces.append(bm.faces.new((rbi[i + 1], rbo[i + 1], rbo[i], rbi[i])))
    faces.append(bm.faces.new((rbi[0], rbo[0], rto[0], rti[0])))
    faces.append(bm.faces.new((rbo[-1], rbi[-1], rti[-1], rto[-1])))
    bmesh.ops.recalc_face_normals(bm, faces=faces)
    _set_faces_mat(faces, 1)

    # 2b. Interlocking Pivoting Leaf Piano Knuckles (3 on RHF-37) + Flush Upper Straps & Bolts!
    _, leaf_spans = piano_knuckle_spans(p)
    r_knuck = p.hinge_knuckle_radius * 0.99
    r_pin = p.hinge_pin_radius
    z_strap_top_w = p.z_leaf_base + 0.068 * R

    for y0, y1 in leaf_spans:
        y_mid = 0.5 * (y0 + y1)
        # 1) Concentric beveled Ti-6Al-4V knuckle barrel centered right on local (0, y, 0)
        _add_flush_knuckle_barrel(
            bm,
            0.0,
            0.0,
            y0,
            y1,
            r_knuck,
            r_pin,
            knuck_mat=0,
            bushing_mat=3,
        )
        # 2) Flush CNC mounting strap rising cleanly from knuckle barrel into leaf lower pocket
        x_outer_w = side * math.sqrt(max(0.01, (R - 0.0040 * R) ** 2 - max(abs(y0), abs(y1)) ** 2))
        x_inner_w = side * math.sqrt(max(0.01, (R - p.wall_thickness + 0.004 * R) ** 2 - y_mid ** 2))
        x_out_p = x_outer_w - piv.x
        x_in_p = x_inner_w - piv.x
        z_base_p = p.z_leaf_base - piv.z
        z_top_p = z_strap_top_w - piv.z

        poly_leaf_strap = [
            (-side * r_knuck * 0.72, +0.004 * R),
            (+side * r_knuck * 0.92, +0.004 * R),
            (x_out_p, z_base_p + 0.002 * R),
            (x_out_p, z_top_p),
            (x_in_p, z_top_p),
            (x_in_p, z_base_p - 0.004 * R),
        ]
        _add_extruded_xz_polygon(
            bm,
            poly_leaf_strap,
            y0 + 0.001 * R,
            y1 - 0.001 * R,
            bevel=0.0020 * R,
            mat_idx=0,
        )
        # 3) Two crisp flush countersunk stainless hex-socket flange bolts on each leaf knuckle strap!
        for z_bw in (p.z_leaf_base + 0.020 * R, p.z_leaf_base + 0.049 * R):
            _add_socket_bolt(
                bm,
                (x_out_p, y_mid, z_bw - piv.z),
                (float(side), 0.0, 0.0),
                0.0068 * R,
                washer_mat=2,
                head_mat=3,
                recess_mat=2,
                protrusion=0.0026 * R,
            )

    # 2c. Forged Upper Actuator Gusset Clevises at exact p_leaf_closed
    for y_f in p.actuator_y_fracs:
        y_act = y_f * R
        xl_w = side * p.act_leaf_x0_r * R
        zl_w = p.act_leaf_z0_r * R
        xl, yl, zl = to_piv((xl_w, y_act, zl_w))
        x_wall = side * math.sqrt(max(0.01, (R - p.skin_thickness) ** 2 - y_act ** 2)) - piv.x
        z_ring_bot = p.z_leaf_base - piv.z

        ear_gap = 0.014 * R
        ear_t = 0.010 * R
        for s_ear in (-1, +1):
            ye0 = yl + s_ear * ear_gap
            ye1 = yl + s_ear * (ear_gap + ear_t)
            y_lo, y_hi = (ye0, ye1) if ye0 < ye1 else (ye1, ye0)
            # Swept forged triangular gusset ear tying upper pin solidly into leaf base load ring
            poly = [
                (x_wall, z_ring_bot + 0.004 * R),
                (x_wall, z_ring_bot + 0.095 * R),
                (xl - side * 0.022 * R, zl + 0.026 * R),
                (xl - side * 0.024 * R, zl - 0.018 * R),
                (xl + side * 0.018 * R, zl - 0.020 * R),
                (x_wall - side * 0.014 * R, z_ring_bot + 0.004 * R),
            ]
            _add_extruded_xz_polygon(bm, poly, y_lo, y_hi, bevel=0.0022 * R, mat_idx=0)
        # Upper horizontal actuator clevis pin (MoS2 steel) + snap rings
        _add_cylinder_between(
            bm,
            (xl, yl - ear_gap - ear_t - 0.006 * R, zl),
            (xl, yl + ear_gap + ear_t + 0.006 * R, zl),
            0.0095 * R,
            segments=16,
            mat_idx=2,
        )
        for sy_r in (-1, +1):
            _add_cylinder_between(
                bm,
                (xl, yl + sy_r * (ear_gap + ear_t + 0.001 * R), zl),
                (xl, yl + sy_r * (ear_gap + ear_t + 0.0045 * R), zl),
                0.0125 * R,
                segments=14,
                mat_idx=3,
            )

    tag = "R" if side == +1 else "L"
    obj = _finalize_mesh(f"LeafHingeHardware_{tag}", bm, coll, mat_list, split_angle_deg=34.0)
    obj.parent = pivot_obj
    return obj


def _build_leaf_shell(
    p: RHFParams,
    side: int,
    height_key: str,
    pivot_obj: bpy.types.Object,
    coll: bpy.types.Collection,
    mats: dict[str, bpy.types.Material],
) -> bpy.types.Object:
    """Build one clamshell leaf (OML with PhysUV/ShellCoords, flush upper hinge recess, orthogrid, seam, latches)."""
    mat_list = [
        mats["shell_dorsal"],    # 0: Right (+X) dorsal exterior (304L stainless / ReStockWhite / DarkThermal)
        mats["shell_windward"],  # 1: Left (-X) windward exterior (24 cm hex ceramic TPS / BareStainless)
        mats["shell_nose_rcc"],  # 2: blunt thermal RCC nose cap
        mats["liner_dark"],      # 3: dark acoustic/thermal interior liner
        mats["orthogrid_alu"],   # 4: machined orthogrid/isogrid ribs & frame rings
        mats["ti_forged"],       # 5: labyrinth thermal lip, latch pockets, striker forks, hinge pocket bezel
        mats["graphite"],        # 6: braided graphite/Inconel rope seal
        mats["steel"],           # 7: CNC cam-hook claws, striker pins, socket bolts
        mats["pin_mos2"],        # 8: latch pivot pins & bolt sockets
    ]
    bm = bmesh.new()
    uv_phys = bm.loops.layers.uv.new("PhysUV")
    uv_shell = bm.loops.layers.uv.new("ShellCoords")
    R = p.radius
    piv = Vector(hinge_pivot_world(side, p))

    def to_piv(x: float, y: float, z: float) -> Vector:
        return Vector((x - piv.x, y - piv.y, z - piv.z))

    # High-smoothness OML axial samples including an explicit crisp 45-deg upper hinge-strap pocket bezel!
    z0 = p.z_leaf_base
    z_strap_top = z0 + 0.072 * R
    z_strap_bev = z_strap_top + 0.010 * R
    z_og0 = p.ogive_start_z(height_key)
    h_og = p.ogive_height(height_key)
    og = ogive_constants(p, height_key)
    z_nose_tps = z_og0 + 0.80 * h_og

    prof: list[tuple[float, float]] = [(R, z0), (R, z_strap_top), (R, z_strap_bev)]
    if z_og0 - z_strap_bev > 1e-5:
        n_bar = 12
        for i in range(1, n_bar + 1):
            u = i / n_bar
            s = 1.0 - (1.0 - u) * (0.68 + 0.32 * (1.0 - u))
            prof.append((R, z_strap_bev + (z_og0 - z_strap_bev) * s))
    i_og0 = (len(prof) - 1) if (z_og0 - z_strap_bev > 1e-5) else 0
    n_og = 28
    for i in range(1, n_og + 1):
        u = i / n_og
        s = 0.28 * u * u + 0.72 * u
        dz = og.z_tangent * s
        r_out, _ = oml_radius_and_slope(z_og0 + dz, p, height_key)
        prof.append((r_out, z_og0 + dz))
    n_cap = 10
    ang0_cap = math.atan2(og.r_tangent, og.z_tangent - og.z_sphere)
    for i in range(1, n_cap + 1):
        u = i / n_cap
        ang = ang0_cap * (1.0 - u)
        r_out = og.r_nose * math.sin(ang)
        z = z_og0 + og.z_sphere + og.r_nose * math.cos(ang)
        prof.append((r_out, z))

    # Cumulative meridional surface arc length in true physical meters, zeroed at ogive start z_og0
    # so PhysUV.y < 0 on barrel, 0 at ogive shoulder, and s_og_total at apex across all 5 heights!
    s_merid: list[float] = [0.0]
    for i in range(1, len(prof)):
        dr = prof[i][0] - prof[i - 1][0]
        dz = prof[i][1] - prof[i - 1][1]
        s_merid.append(s_merid[-1] + math.hypot(dr, dz))
    s_og0 = s_merid[i_og0]

    # 56 angular segments across the 180 deg petal (3.21 deg/seg -> silky curved cylinder & ogive!)
    n_phi = 56
    phi0 = -0.5 * math.pi if side == +1 else 0.5 * math.pi
    phi1 = +0.5 * math.pi if side == +1 else 1.5 * math.pi
    phi_spine = 0.0 if side == +1 else math.pi
    alpha_strap_rec = math.asin(min(0.45, p.hinge_bank_half_y_r + 0.015))  # ~9.2 deg around spine

    w_lip = p.seam_lip_overlap_r * R
    c_seam = p.seam_clearance_r * R
    t_skin = p.skin_thickness
    t_wall = p.wall_thickness

    outer_rings: list[list[bmesh.types.BMVert]] = []
    inner_rings: list[list[bmesh.types.BMVert]] = []
    seam_mid_out: list[tuple[bmesh.types.BMVert, bmesh.types.BMVert]] = []
    seam_mid_in: list[tuple[bmesh.types.BMVert, bmesh.types.BMVert]] = []

    for i_ring, (r_out, z) in enumerate(prof):
        r_in = max(0.002 * R, r_out - t_skin)
        r_mid = 0.5 * (r_out + r_in)
        o_ring: list[bmesh.types.BMVert] = []
        i_ring_v: list[bmesh.types.BMVert] = []

        lip_scale = min(1.0, max(0.0, (r_out - 0.08 * R) / (0.16 * R)))
        lip_x = w_lip * lip_scale
        clr_x = c_seam * lip_scale

        mo_pair: list[bmesh.types.BMVert] = []
        mi_pair: list[bmesh.types.BMVert] = []

        for j in range(n_phi + 1):
            phi = phi0 + (phi1 - phi0) * (j / n_phi)
            c, s = math.cos(phi), math.sin(phi)
            # Crisp 12 mm inward pocket indentation on rings 0..1 inside the flush leaf knuckle strap span
            # so the 3 leaf mounting straps + socket bolts seat 100% flush at R with a clean 45-deg upper bezel!
            r_eff = r_out
            if i_ring in (0, 1) and abs(phi - phi_spine) <= alpha_strap_rec:
                r_eff = r_out - 0.012 * R

            xo, yo = r_eff * c, r_eff * s
            xi, yi = r_in * c, r_in * s
            ym = r_mid * s

            if j == 0 or j == n_phi:
                if side == +1:
                    xo = -lip_x
                    x_mo = -lip_x
                    x_mi = +clr_x
                    xi = +clr_x
                else:
                    xo = -(lip_x + clr_x)
                    x_mo = -(lip_x + clr_x)
                    x_mi = -clr_x
                    xi = -clr_x
                mo_pair.append(bm.verts.new(to_piv(x_mo, ym, z)))
                mi_pair.append(bm.verts.new(to_piv(x_mi, ym, z)))

            o_ring.append(bm.verts.new(to_piv(xo, yo, z)))
            i_ring_v.append(bm.verts.new(to_piv(xi, yi, z)))

        outer_rings.append(o_ring)
        inner_rings.append(i_ring_v)
        seam_mid_out.append((mo_pair[0], mo_pair[1]))
        seam_mid_in.append((mi_pair[0], mi_pair[1]))

    def _uv_pair(i_r: int, j_c: int) -> tuple[tuple[float, float], tuple[float, float]]:
        r_o, z_o = prof[i_r]
        u_frac = j_c / n_phi
        phi = phi0 + (phi1 - phi0) * u_frac
        phi_rel = phi - phi_spine  # [-pi/2, +pi/2]
        # True physical surface meters (constant 24 cm hex TPS gauge; V=0 at ogive shoulder!)
        return ((r_o * phi_rel, s_merid[i_r] - s_og0), (u_frac, z_o))

    # Connect outer skin, inner liner, and stepped labyrinth seam with exact PhysUV & ShellCoords!
    # Outer skin uses unified shell_dorsal / shell_windward all the way to the apex so the shader
    # drives both the stepped hex TPS bleed across seams AND the stepped hex-to-RCC nose cap!
    ext_base_mat = 0 if side == +1 else 1  # +X Right = dorsal, -X Left = windward TPS!
    for i in range(len(prof) - 1):
        ro0, ro1 = outer_rings[i], outer_rings[i + 1]
        ri0, ri1 = inner_rings[i], inner_rings[i + 1]

        for j in range(n_phi):
            phi_mid = phi0 + (phi1 - phi0) * ((j + 0.5) / n_phi)
            in_strap_pocket = (i in (0, 1)) and (abs(phi_mid - phi_spine) <= alpha_strap_rec)
            ext_mat = 5 if in_strap_pocket else ext_base_mat

            uv00, sc00 = _uv_pair(i, j)
            uv01, sc01 = _uv_pair(i, j + 1)
            uv11, sc11 = _uv_pair(i + 1, j + 1)
            uv10, sc10 = _uv_pair(i + 1, j)
            try:
                f_out = bm.faces.new((ro0[j], ro0[j + 1], ro1[j + 1], ro1[j]))
                f_out.material_index = ext_mat
                for loop, puv, suv in zip(f_out.loops, (uv00, uv01, uv11, uv10), (sc00, sc01, sc11, sc10)):
                    loop[uv_phys].uv = puv
                    loop[uv_shell].uv = suv
            except ValueError:
                pass
            try:
                f_in = bm.faces.new((ri0[j + 1], ri0[j], ri1[j], ri1[j + 1]))
                f_in.material_index = 3
                for loop, puv, suv in zip(f_in.loops, (uv01, uv00, uv10, uv11), (sc01, sc00, sc10, sc11)):
                    loop[uv_phys].uv = puv
                    loop[uv_shell].uv = suv
            except ValueError:
                pass

        # Crisp 3-face 90-degree stepped labyrinth thermal seam along both split edges
        for edge_idx, edge_j, flip in ((0, 0, False), (1, n_phi, True)):
            mo0, mo1 = seam_mid_out[i][edge_idx], seam_mid_out[i + 1][edge_idx]
            mi0, mi1 = seam_mid_in[i][edge_idx], seam_mid_in[i + 1][edge_idx]
            quads = (
                (ro0[edge_j], ro1[edge_j], mo1, mo0),
                (mo0, mo1, mi1, mi0),
                (mi0, mi1, ri1[edge_j], ri0[edge_j]),
            )
            for q in quads:
                verts_q = tuple(reversed(q)) if flip else q
                try:
                    fq = bm.faces.new(verts_q)
                    fq.material_index = 5
                except ValueError:
                    pass

    # Cap bottom base rim (i = 0) and top nose apex (i = -1)
    for j in range(n_phi):
        try:
            fb = bm.faces.new((outer_rings[0][j + 1], outer_rings[0][j], inner_rings[0][j], inner_rings[0][j + 1]))
            fb.material_index = 5
        except ValueError:
            pass
        try:
            ft = bm.faces.new((outer_rings[-1][j], outer_rings[-1][j + 1], inner_rings[-1][j + 1], inner_rings[-1][j]))
            ft.material_index = 2
        except ValueError:
            pass

    # 2.2 Continuous Braided Graphite/Inconel Rope Seal seated inside Left leaf's labyrinth groove
    if side == -1:
        r_rope = p.rope_seal_radius_r * R * 1.22
        for y_sign in (+1.0, -1.0):
            rope_pts: list[tuple[float, float, float]] = []
            for r_out, z in prof:
                if r_out < 0.14 * R:
                    continue
                r_seal = r_out - 0.48 * t_skin
                pt = to_piv(-(c_seam + 0.44 * w_lip), y_sign * r_seal, z)
                rope_pts.append((pt.x, pt.y, pt.z))
            _add_tube_along_points(bm, rope_pts, r_rope, sides=14, mat_idx=6)

    # 2.3 Detailed CNC Titanium Cam-Hook Latch Assemblies (Left) & Tapered Hardened Striker Pins (Right)
    z_latches = latch_station_heights(p, height_key)
    for z_l in z_latches:
        r_out, dr_dz = oml_radius_and_slope(z_l, p, height_key)
        if r_out < 0.25 * R:
            continue
        r_latch = r_out - 0.66 * t_wall
        tilt_x = math.atan2(dr_dz, 1.0)
        for y_sign in (+1.0, -1.0):
            y_l = y_sign * r_latch
            rot_l = Matrix.Rotation(-y_sign * tilt_x, 4, "X")
            if side == -1:
                # Left leaf: chamfered CNC titanium latch body + recessed mounting flange bolts
                ctr = to_piv(-0.022 * R, y_l, z_l)
                _add_box(bm, (0.044 * R, 0.026 * R, 0.106 * R), (ctr.x, ctr.y, ctr.z), rot_mat=rot_l, bevel=0.0028 * R, mat_idx=5)
                # Articulated upper & lower C-profile stainless rotary cam-hook jaws straddling throat
                for dz_j in (+0.022 * R, -0.022 * R):
                    hc = to_piv(-0.002 * R, y_l, z_l + dz_j)
                    _add_box(bm, (0.026 * R, 0.020 * R, 0.018 * R), (hc.x, hc.y, hc.z), rot_mat=rot_l, bevel=0.0022 * R, mat_idx=7)
                    # Curved hook tip claw facing striker throat
                    tip_c = to_piv(+0.008 * R, y_l, z_l + 0.72 * dz_j)
                    _add_box(bm, (0.009 * R, 0.018 * R, 0.011 * R), (tip_c.x, tip_c.y, tip_c.z), rot_mat=rot_l, bevel=0.0014 * R, mat_idx=7)
                # MoS2 rotary latch pivot pin + micro housing bolts
                p_a = to_piv(-0.018 * R, y_l - 0.015 * R, z_l)
                p_b = to_piv(-0.018 * R, y_l + 0.015 * R, z_l)
                _add_cylinder_between(bm, (p_a.x, p_a.y, p_a.z), (p_b.x, p_b.y, p_b.z), 0.0072 * R, segments=16, mat_idx=8)
                for dz_b in (-0.038 * R, +0.038 * R):
                    bp = to_piv(-0.022 * R, y_l - y_sign * 0.013 * R, z_l + dz_b)
                    _add_socket_bolt(bm, (bp.x, bp.y, bp.z), (0.0, -y_sign, 0.0), 0.0036 * R, washer_mat=5, head_mat=7, recess_mat=8)
            else:
                # Right leaf: chamfered titanium striker fork housing + twin gusset cheeks + tapered striker pin
                ctr = to_piv(+0.021 * R, y_l, z_l)
                _add_box(bm, (0.042 * R, 0.026 * R, 0.094 * R), (ctr.x, ctr.y, ctr.z), rot_mat=rot_l, bevel=0.0028 * R, mat_idx=5)
                for dz_tab in (-0.022 * R, +0.022 * R):
                    tc = to_piv(+0.004 * R, y_l, z_l + dz_tab)
                    _add_box(bm, (0.028 * R, 0.020 * R, 0.013 * R), (tc.x, tc.y, tc.z), rot_mat=rot_l, bevel=0.0018 * R, mat_idx=7)
                # Hex retaining collar + tapered hardened steel striker pin reaching cleanly across X=0
                s_reach = p.striker_protrusion_r * R
                p_root = to_piv(+0.018 * R, y_l, z_l)
                p_col = to_piv(+0.004 * R, y_l, z_l)
                p_shank = to_piv(-0.78 * s_reach, y_l, z_l)
                p_tip = to_piv(-s_reach, y_l, z_l)
                _add_cylinder_between(bm, (p_root.x, p_root.y, p_root.z), (p_col.x, p_col.y, p_col.z), 0.0115 * R, segments=6, mat_idx=5)
                _add_cylinder_between(bm, (p_col.x, p_col.y, p_col.z), (p_shank.x, p_shank.y, p_shank.z), 0.0086 * R, 0.0080 * R, segments=16, mat_idx=7)
                _add_cylinder_between(bm, (p_shank.x, p_shank.y, p_shank.z), (p_tip.x, p_tip.y, p_tip.z), 0.0080 * R, 0.0045 * R, segments=16, mat_idx=7)
                for dz_b in (-0.034 * R, +0.034 * R):
                    bp = to_piv(+0.021 * R, y_l - y_sign * 0.013 * R, z_l + dz_b)
                    _add_socket_bolt(bm, (bp.x, bp.y, bp.z), (0.0, -y_sign, 0.0), 0.0036 * R, washer_mat=5, head_mat=7, recess_mat=8)

    # 2.4 Interior Machined Orthogrid / Isogrid Stiffening Ribs & Forged Nose Apex Bulkhead
    z_rib_min = p.z_leaf_base + 0.058 * R
    z_rib_max = p.ogive_start_z(height_key) + 0.84 * h_og
    rib_depth = t_wall - t_skin
    rib_w = 0.013 * R

    n_rings = max(4, int(round((z_rib_max - z_rib_min) / (p.rib_ring_pitch_r * R))))
    ring_zs = [z_rib_min + (z_rib_max - z_rib_min) * (k / n_rings) for k in range(n_rings + 1)]
    n_bays = p.rib_circ_bays_per_half
    phi_margin = 0.055
    bay_phis = [
        (phi0 + phi_margin) + ((phi1 - phi_margin) - (phi0 + phi_margin)) * (j / n_bays)
        for j in range(n_bays + 1)
    ]

    def _add_surface_rib(
        pt0_pz: tuple[float, float],
        pt1_pz: tuple[float, float],
        width: float,
        depth: float,
        *,
        subdivs: int = 1,
        mat_idx: int = 4,
    ) -> None:
        p_start, z_start = pt0_pz
        p_end, z_end = pt1_pz
        secs: list[list[bmesh.types.BMVert]] = []
        for k in range(subdivs + 1):
            u = k / subdivs
            phi = p_start + (p_end - p_start) * u
            z = z_start + (z_end - z_start) * u
            r_out, _ = oml_radius_and_slope(z, p, height_key)
            r_base = max(0.02 * R, r_out - t_skin + 0.002 * R)
            r_tip = max(0.008 * R, r_out - t_skin - depth)
            c, s = math.cos(phi), math.sin(phi)
            p_b = to_piv(r_base * c, r_base * s, z)
            p_t = to_piv(r_tip * c, r_tip * s, z)
            inward = (p_t - p_b).normalized()

            u_next = min(1.0, u + 0.02) if u < 0.98 else max(0.0, u - 0.02)
            phi_n = p_start + (p_end - p_start) * u_next
            z_n = z_start + (z_end - z_start) * u_next
            r_n, _ = oml_radius_and_slope(z_n, p, height_key)
            p_n = to_piv((r_n - t_skin) * math.cos(phi_n), (r_n - t_skin) * math.sin(phi_n), z_n)
            tang = (p_n - p_b) if u < 0.98 else (p_b - p_n)
            if tang.length < 1e-6:
                continue
            tang.normalize()
            side_v = tang.cross(inward)
            if side_v.length < 1e-6:
                continue
            side_v.normalize()
            hw = 0.5 * width * side_v
            secs.append([
                bm.verts.new(p_b - hw),
                bm.verts.new(p_b + hw),
                bm.verts.new(p_t + hw),
                bm.verts.new(p_t - hw),
            ])
        if len(secs) < 2:
            return
        rfaces: list[bmesh.types.BMFace] = []
        for i in range(len(secs) - 1):
            s0, s1 = secs[i], secs[i + 1]
            for m in range(4):
                mn = (m + 1) % 4
                try:
                    rfaces.append(bm.faces.new((s0[m], s0[mn], s1[mn], s1[m])))
                except ValueError:
                    pass
        try:
            rfaces.append(bm.faces.new(list(reversed(secs[0]))))
            rfaces.append(bm.faces.new(secs[-1]))
        except ValueError:
            pass
        bmesh.ops.recalc_face_normals(bm, faces=rfaces)
        _set_faces_mat(rfaces, mat_idx)

    for idx_r, zr in enumerate(ring_zs):
        is_primary = (idx_r == 0) or (idx_r == len(ring_zs) - 1) or (abs(zr - z_og0) < 0.20 * R)
        rw = rib_w * (1.65 if is_primary else 1.0)
        rd = rib_depth * (1.22 if is_primary else 0.92)
        for j in range(n_bays):
            _add_surface_rib((bay_phis[j], zr), (bay_phis[j + 1], zr), rw, rd, subdivs=4, mat_idx=4)

    for idx_r in range(len(ring_zs) - 1):
        z_a, z_b = ring_zs[idx_r], ring_zs[idx_r + 1]
        r_a, _ = oml_radius_and_slope(z_a, p, height_key)
        step_j = 1 if r_a > 0.52 * R else 2
        for j in range(0, n_bays + 1, step_j):
            _add_surface_rib((bay_phis[j], z_a), (bay_phis[j], z_b), rib_w, rib_depth * 0.90, subdivs=3, mat_idx=4)
        if r_a > 0.52 * R:
            for j in range(n_bays):
                _add_surface_rib((bay_phis[j], z_a), (bay_phis[j + 1], z_b), rib_w * 0.72, rib_depth * 0.65, subdivs=3, mat_idx=4)
                _add_surface_rib((bay_phis[j + 1], z_a), (bay_phis[j], z_b), rib_w * 0.72, rib_depth * 0.65, subdivs=3, mat_idx=4)

    r_apex, _ = oml_radius_and_slope(z_rib_max, p, height_key)
    if r_apex > 0.12 * R:
        apex_r_in = max(0.04 * R, r_apex - t_skin - 0.10 * R)
        apex_r_out = r_apex - t_skin + 0.003 * R
        _add_surface_rib((phi0 + 0.03, z_rib_max), (phi1 - 0.03, z_rib_max), rib_w * 2.2, apex_r_out - apex_r_in, subdivs=12, mat_idx=5)

    tag = "R" if side == +1 else "L"
    obj = _finalize_mesh(f"Leaf_{tag}_{height_key}", bm, coll, mat_list, split_angle_deg=34.0)
    obj.parent = pivot_obj
    return obj


# ---------------------------------------------------------------------------
# 3. Twin Recessed 2-Body Telescoping Hydraulic Actuators + Hoses + Wipers
# ---------------------------------------------------------------------------


def _build_actuator_pair_meshes(
    p: RHFParams,
    side: int,
    idx: int,
    y_pos: float,
    coll: bpy.types.Collection,
    mats: dict[str, bpy.types.Material],
) -> tuple[bpy.types.Object, bpy.types.Object]:
    """Build 2-body telescoping ActuatorBarrel (+ braided stainless flex hose & rubber wiper) and ActuatorRod."""
    mat_list = [
        mats["ti_forged"],       # 0: anodized hydraulic barrel
        mats["chrome"],          # 1: mirror-chrome (or DLC) piston rod
        mats["pin_mos2"],        # 2: spherical Heim bearing ball
        mats["steel"],           # 3: hex gland nut, jam nut, crimped ferrules, clevis shank
        mats["elastomer_wiper"], # 4: molded EPDM elastomer wiper
        mats["gold"],            # 5: anodized gold hydraulic fittings & banjo elbows
        mats["braided_hose"],    # 6: woven braided 316L stainless hydraulic flex hose
    ]
    R = p.radius
    tag = f"{'R' if side == +1 else 'L'}_{idx}"

    # --- 3a. ActuatorBarrel (local +Z points from p_base -> p_leaf) ---
    bm_b = bmesh.new()
    c_b = p.act_clevis_base
    l_b = p.act_barrel_len
    r_b = p.act_barrel_radius

    # Spherical Heim rod-end housing centered at local (0, 0, 0)
    _add_cylinder_between(bm_b, (0.0, -0.012 * R, 0.0), (0.0, +0.012 * R, 0.0), 0.018 * R, segments=22, mat_idx=3)
    _add_cylinder_between(bm_b, (0.0, -0.0135 * R, 0.0), (0.0, +0.0135 * R, 0.0), 0.0135 * R, segments=18, mat_idx=5)
    _add_cylinder_between(bm_b, (0.0, -0.0145 * R, 0.0), (0.0, +0.0145 * R, 0.0), 0.011 * R, segments=16, mat_idx=2)
    # Threaded clevis shank -> machined chamfered base end-cap
    _add_cylinder_z(bm_b, 0.010 * R, 0.011 * R, 0.011 * R, c_b, segments=16, mat_idx=3)
    _add_cylinder_z(bm_b, r_b * 1.15, r_b * 1.15, c_b, c_b + 0.022 * R, segments=24, mat_idx=0)
    # Main anodized titanium cylinder barrel + mid reinforcement collar
    _add_cylinder_z(bm_b, r_b, r_b, c_b + 0.022 * R, c_b + l_b - 0.022 * R, segments=28, mat_idx=0)
    _add_cylinder_z(bm_b, r_b * 1.09, r_b * 1.09, c_b + 0.44 * l_b, c_b + 0.56 * l_b, segments=24, mat_idx=0)

    # Lower & Upper Gold Hydraulic Banjo Fittings + Braided Stainless Flex Hose + Hardline!
    # Route along inboard-facing side (local -X for side=+1, +X for side=-1 -> hero-visible from inside bay!)
    z_port_lo = c_b + 0.036 * R
    z_port_hi = c_b + l_b - 0.030 * R
    y_h_off = (-0.016 * R) if idx == 0 else (+0.016 * R)
    x_in_dir = -1.0 if side == +1 else +1.0

    for z_p in (z_port_lo, z_port_hi):
        _add_cylinder_between(
            bm_b,
            (0.0, 0.0, z_p),
            (x_in_dir * r_b * 1.58, y_h_off * 0.55, z_p),
            0.0076 * R,
            segments=6,
            mat_idx=5,
        )
        _add_cylinder_between(
            bm_b,
            (x_in_dir * r_b * 1.48, y_h_off * 0.55, z_p),
            (x_in_dir * r_b * 1.92, y_h_off * 0.85, z_p),
            0.0064 * R,
            segments=12,
            mat_idx=3,
        )

    # Prominent woven braided 316L stainless hydraulic flex hose curving down the inboard flank
    hose_pts = [
        (x_in_dir * r_b * 1.88, y_h_off * 0.82, z_port_hi),
        (x_in_dir * r_b * 2.38, y_h_off * 1.35, z_port_hi - 0.025 * R),
        (x_in_dir * r_b * 2.52, y_h_off * 1.55, c_b + 0.52 * l_b),
        (x_in_dir * r_b * 2.36, y_h_off * 1.35, z_port_lo + 0.024 * R),
        (x_in_dir * r_b * 2.15, y_h_off * 0.95, z_port_lo - 0.016 * R),
        (x_in_dir * r_b * 1.48, y_h_off * 1.15, c_b - 0.008 * R),
    ]
    _add_tube_along_points(bm_b, hose_pts, 0.0062 * R, sides=14, mat_idx=6)

    # Secondary lower braided flex supply line looping gently from lower port down to base manifold
    hose2_pts = [
        (x_in_dir * r_b * 1.86, y_h_off * 0.82, z_port_lo),
        (x_in_dir * r_b * 2.34, y_h_off * 0.25, z_port_lo - 0.012 * R),
        (x_in_dir * r_b * 2.12, -y_h_off * 0.35, c_b - 0.002 * R),
        (x_in_dir * r_b * 1.50, -y_h_off * 0.75, c_b - 0.014 * R),
    ]
    _add_tube_along_points(bm_b, hose2_pts, 0.0056 * R, sides=14, mat_idx=6)

    # Mid-barrel stainless hose P-clamp holding braided hose cleanly against barrel collar
    _add_box(
        bm_b,
        (r_b * 1.65, 0.013 * R, 0.018 * R),
        (x_in_dir * r_b * 1.75, y_h_off * 1.12, c_b + 0.52 * l_b),
        bevel=0.0020 * R,
        mat_idx=3,
    )

    # Chamfered steel hex gland nut at barrel mouth
    _add_cylinder_z(bm_b, r_b * 1.14, r_b * 1.06, c_b + l_b - 0.022 * R, c_b + l_b - 0.004 * R, segments=12, mat_idx=3)
    barrel_obj = _finalize_mesh(f"ActuatorBarrel_{tag}", bm_b, coll, mat_list, split_angle_deg=34.0)
    barrel_obj.rotation_mode = "QUATERNION"

    # Separate smooth SubSurf molded accordion EPDM elastomer rod wiper boot parented to barrel (ZERO EDGE_SPLIT!)
    bm_w = bmesh.new()
    z_w0 = c_b + l_b - 0.005 * R
    r_w_in = p.act_rod_radius * 1.12
    r_w_out = r_b * 0.96
    # 4 sculpted accordion convolutions tapering cleanly onto the chrome rod
    prof_w = [
        (r_w_out * 1.02, z_w0),
        (r_w_out * 0.98, z_w0 + 0.005 * R),
        (r_w_in * 1.26, z_w0 + 0.009 * R),
        (r_w_out * 0.88, z_w0 + 0.013 * R),
        (r_w_in * 1.22, z_w0 + 0.017 * R),
        (r_w_out * 0.80, z_w0 + 0.021 * R),
        (r_w_in * 1.18, z_w0 + 0.025 * R),
        (r_w_in * 1.28, z_w0 + 0.029 * R),
        (r_w_in * 1.05, z_w0 + 0.032 * R),
    ]
    n_ws = 24
    w_rings = [
        [bm_w.verts.new(Vector((rw * math.cos(2.0 * math.pi * k / n_ws), rw * math.sin(2.0 * math.pi * k / n_ws), zw))) for k in range(n_ws)]
        for rw, zw in prof_w
    ]
    for i in range(len(w_rings) - 1):
        r0_w, r1_w = w_rings[i], w_rings[i + 1]
        for k in range(n_ws):
            kn = (k + 1) % n_ws
            bm_w.faces.new((r0_w[k], r0_w[kn], r1_w[kn], r1_w[k]))
    wiper_obj = _finalize_mesh(
        f"ActuatorWiper_{tag}",
        bm_w,
        coll,
        [mats["elastomer_wiper"]],
        use_edge_split=False,
        subsurf_levels=2,
    )
    wiper_obj.parent = barrel_obj

    # --- 3b. ActuatorRod (local +Z points from p_leaf -> p_base) ---
    bm_r = bmesh.new()
    c_r = p.act_clevis_rod
    l_r = p.act_rod_len
    r_r = p.act_rod_radius

    # Upper spherical Heim rod-end with gold bearing race + MoS2 ball
    _add_cylinder_between(bm_r, (0.0, -0.011 * R, 0.0), (0.0, +0.011 * R, 0.0), 0.0165 * R, segments=22, mat_idx=3)
    _add_cylinder_between(bm_r, (0.0, -0.0125 * R, 0.0), (0.0, +0.0125 * R, 0.0), 0.0125 * R, segments=18, mat_idx=5)
    _add_cylinder_between(bm_r, (0.0, -0.0135 * R, 0.0), (0.0, +0.0135 * R, 0.0), 0.010 * R, segments=16, mat_idx=2)
    # Hex jam nut & machined collar shoulder
    _add_cylinder_z(bm_r, r_r * 1.42, r_r * 1.42, 0.011 * R, c_r, segments=6, mat_idx=3)
    # Mirror-chrome (or DLC) telescoping piston rod
    _add_cylinder_z(bm_r, r_r, r_r, c_r, c_r + l_r, segments=24, mat_idx=1)

    rod_obj = _finalize_mesh(f"ActuatorRod_{tag}", bm_r, coll, mat_list, split_angle_deg=34.0)
    rod_obj.rotation_mode = "QUATERNION"

    st0 = solve_actuator(0.0, side, y_pos, p)
    barrel_obj.location = Vector(st0.p_base)
    barrel_obj.rotation_quaternion = Quaternion(st0.barrel_quat)
    rod_obj.location = Vector(st0.p_leaf)
    rod_obj.rotation_quaternion = Quaternion(st0.rod_quat)

    return barrel_obj, rod_obj


# ---------------------------------------------------------------------------
# 4. All 3 Payload Decks (Chamfered CNC Bolts, Nodes & Auto-Sizing Rings)
# ---------------------------------------------------------------------------


def _build_deck_truss_pedestal(
    p: RHFParams,
    adapter_d: float,
    coll: bpy.types.Collection,
    mats: dict[str, bpy.types.Material],
) -> bpy.types.Object:
    """Build discrete auto-sizing CNC Spaceframe Truss Pedestal (PAF) with chamfered nodes & bolts."""
    mat_list = [
        mats["orthogrid_alu"],  # 0: CNC aluminum top ring & struts
        mats["ti_forged"],      # 1: forged strut clevis nodes & avionics enclosure
        mats["liner_dark"],     # 2: recessed floor & dark avionics chassis
        mats["steel"],          # 3: chamfered socket bolts & clevis pins
        mats["gold"],           # 4: central umbilical plug & connector pins
        mats["pin_mos2"],       # 5: bolt sockets & node pins
    ]
    bm = bmesh.new()
    R = p.radius
    r_bore = p.r_bore - 0.004 * R
    r_top = 0.5 * adapter_d
    z_top = p.deck_node_z("TrussPedestal")
    z_floor = 0.032 * R

    # Lower seating flange ring inside collar bore + 16 perimeter floor bolts
    _add_annular_sector(bm, r_bore - 0.088 * R, r_bore, z_floor, z_floor + 0.044 * R, 0.0, 2.0 * math.pi, segments=64, mat_idx=0)
    _add_cylinder_z(bm, r_bore - 0.075 * R, r_bore - 0.075 * R, z_floor - 0.008 * R, z_floor + 0.014 * R, segments=48, mat_idx=2)
    for k in range(16):
        ang = 2.0 * math.pi * (k + 0.5) / 16.0
        rb = r_bore - 0.044 * R
        _add_socket_bolt(bm, (rb * math.cos(ang), rb * math.sin(ang), z_floor + 0.044 * R), (0.0, 0.0, 1.0), 0.006 * R, washer_mat=1, head_mat=3, recess_mat=5)

    # Central dark avionics / hydraulic distribution hub visible inside open spaceframe cone
    r_av = min(r_top * 0.62, 0.42 * R)
    _add_cylinder_z(bm, r_av, r_av * 0.94, z_floor + 0.014 * R, z_floor + 0.112 * R, segments=8, mat_idx=1)
    for k in range(4):
        ang = math.radians(45.0 + 90.0 * k)
        _add_box(
            bm,
            (0.11 * R, 0.16 * R, 0.085 * R),
            (0.68 * r_av * math.cos(ang), 0.68 * r_av * math.sin(ang), z_floor + 0.062 * R),
            rot_mat=Matrix.Rotation(ang, 4, "Z"),
            bevel=0.0035 * R,
            mat_idx=0 if k % 2 == 0 else 4,
        )

    # Discrete top payload mounting flange ring (exact diameter = adapter_d, top face = z_top)
    ring_w = max(0.058 * R, min(0.105 * R, 0.16 * r_top))
    r_top_in = max(0.08 * R, r_top - ring_w)
    _add_annular_sector(bm, r_top_in, r_top, z_top - 0.046 * R, z_top, 0.0, 2.0 * math.pi, segments=64, mat_idx=0)
    # Chamfered top outer bezel rim
    _add_annular_sector(bm, r_top - 0.014 * R, r_top, z_top - 0.005 * R, z_top + 0.002 * R, 0.0, 2.0 * math.pi, segments=64, mat_idx=1)
    # Central multi-pin gold umbilical connector hub supported by 4 beveled radial cross-spokes
    _add_cylinder_z(bm, 0.080 * R, 0.072 * R, z_top - 0.056 * R, z_top - 0.004 * R, segments=24, mat_idx=1)
    _add_cylinder_z(bm, 0.052 * R, 0.052 * R, z_top - 0.008 * R, z_top + 0.004 * R, segments=20, mat_idx=4)
    _add_cylinder_z(bm, 0.036 * R, 0.036 * R, z_top + 0.001 * R, z_top + 0.006 * R, segments=16, mat_idx=2)
    for k in range(6):
        ang = 2.0 * math.pi * k / 6.0
        _add_cylinder_z(bm, 0.005 * R, 0.005 * R, z_top + 0.004 * R, z_top + 0.010 * R, segments=10, center_xy=(0.020 * R * math.cos(ang), 0.020 * R * math.sin(ang)), mat_idx=4)
    for k in range(4):
        ang = 0.5 * math.pi * k
        span = r_top_in - 0.066 * R
        if span > 0.02 * R:
            rmid = 0.066 * R + 0.5 * span
            _add_box(bm, (span + 0.016 * R, 0.026 * R, 0.026 * R), (rmid * math.cos(ang), rmid * math.sin(ang), z_top - 0.028 * R), rot_mat=Matrix.Rotation(ang, 4, "Z"), bevel=0.0025 * R, mat_idx=0)

    # 16 chamfered aerospace socket-head flange bolts around top payload mounting ring
    r_bolt = 0.5 * (r_top_in + r_top - 0.010 * R)
    for k in range(16):
        ang = 2.0 * math.pi * k / 16.0
        _add_socket_bolt(
            bm,
            (r_bolt * math.cos(ang), r_bolt * math.sin(ang), z_top),
            (0.0, 0.0, 1.0),
            0.0082 * R,
            washer_mat=1,
            head_mat=3,
            recess_mat=5,
        )

    # 8 V-chevron pairs (16 angled machined spaceframe struts) with chamfered CNC clevis nodes & pins
    n_pairs = 8
    r_foot = r_bore - 0.046 * R
    r_head = r_top - 0.5 * ring_w
    z_foot = z_floor + 0.044 * R
    z_head = z_top - 0.044 * R
    r_strut = 0.019 * R
    for k in range(n_pairs):
        a_mid = 2.0 * math.pi * k / n_pairs
        a_next = 2.0 * math.pi * (k + 1) / n_pairs
        a_head = 0.5 * (a_mid + a_next)
        pf0 = (r_foot * math.cos(a_mid), r_foot * math.sin(a_mid), z_foot)
        pf1 = (r_foot * math.cos(a_next), r_foot * math.sin(a_next), z_foot)
        ph = (r_head * math.cos(a_head), r_head * math.sin(a_head), z_head)

        # Chamfered lower node clevis + MoS2 shear pin
        _add_box(bm, (0.058 * R, 0.058 * R, 0.038 * R), (pf0[0], pf0[1], z_foot), rot_mat=Matrix.Rotation(a_mid, 4, "Z"), bevel=0.0035 * R, mat_idx=1)
        p_t0 = (pf0[0] - 0.036 * R * math.sin(a_mid), pf0[1] + 0.036 * R * math.cos(a_mid), z_foot + 0.006 * R)
        p_t1 = (pf0[0] + 0.036 * R * math.sin(a_mid), pf0[1] - 0.036 * R * math.cos(a_mid), z_foot + 0.006 * R)
        _add_cylinder_between(bm, p_t0, p_t1, 0.007 * R, segments=12, mat_idx=5)

        # Chamfered upper node clevis + MoS2 shear pin
        _add_box(bm, (0.052 * R, 0.064 * R, 0.034 * R), (ph[0], ph[1], z_head), rot_mat=Matrix.Rotation(a_head, 4, "Z"), bevel=0.0035 * R, mat_idx=1)
        p_h0 = (ph[0] - 0.038 * R * math.sin(a_head), ph[1] + 0.038 * R * math.cos(a_head), z_head - 0.004 * R)
        p_h1 = (ph[0] + 0.038 * R * math.sin(a_head), ph[1] - 0.038 * R * math.cos(a_head), z_head - 0.004 * R)
        _add_cylinder_between(bm, p_h0, p_h1, 0.007 * R, segments=12, mat_idx=5)

        # Tapered CNC struts + machined end-collar ferrules
        for pf in (pf0, pf1):
            _add_cylinder_between(bm, pf, ph, r_strut, r_strut * 0.92, segments=16, mat_idx=0)
            v0, v1 = Vector(pf), Vector(ph)
            d = (v1 - v0).normalized()
            _add_cylinder_between(bm, tuple(v0 + d * 0.020 * R), tuple(v0 + d * 0.045 * R), r_strut * 1.18, segments=14, mat_idx=1)
            _add_cylinder_between(bm, tuple(v1 - d * 0.045 * R), tuple(v1 - d * 0.020 * R), r_strut * 1.12, segments=14, mat_idx=1)

    d_mm = int(round(adapter_d * 1000))
    return _finalize_mesh(f"Deck_TrussPedestal_{d_mm}", bm, coll, mat_list, split_angle_deg=34.0)


def _build_deck_flat_bulkhead(
    p: RHFParams,
    coll: bpy.types.Collection,
    mats: dict[str, bpy.types.Material],
) -> bpy.types.Object:
    """Build low-profile radial-ribbed FlatBulkhead with chamfered bolts, tiedown rails & LEDs."""
    mat_list = [
        mats["orthogrid_alu"],  # 0
        mats["liner_dark"],     # 1
        mats["ti_forged"],      # 2
        mats["steel"],          # 3
        mats["work_light"],     # 4
        mats["gold"],           # 5
        mats["pin_mos2"],       # 6
    ]
    bm = bmesh.new()
    R = p.radius
    r_bore = p.r_bore - 0.004 * R
    z_top = p.deck_node_z("FlatBulkhead")
    z_bot = 0.024 * R

    _add_cylinder_z(bm, r_bore, r_bore, z_bot, z_top - 0.016 * R, segments=64, mat_idx=1)
    _add_annular_sector(bm, r_bore - 0.065 * R, r_bore, z_top - 0.018 * R, z_top, 0.0, 2.0 * math.pi, segments=64, mat_idx=0)
    r_hub_out = 0.28 * R
    r_hub_in = 0.14 * R
    _add_annular_sector(bm, r_hub_in, r_hub_out, z_top - 0.018 * R, z_top + 0.002 * R, 0.0, 2.0 * math.pi, segments=48, mat_idx=0)
    _add_cylinder_z(bm, r_hub_in, r_hub_in, z_top - 0.022 * R, z_top - 0.006 * R, segments=32, mat_idx=2)
    _add_annular_sector(bm, r_hub_in - 0.018 * R, r_hub_in, z_top - 0.006 * R, z_top + 0.001 * R, 0.0, 2.0 * math.pi, segments=32, mat_idx=5)

    for k in range(16):
        ang = 2.0 * math.pi * k / 16.0
        rb = 0.5 * (r_hub_in + r_hub_out)
        _add_socket_bolt(bm, (rb * math.cos(ang), rb * math.sin(ang), z_top + 0.002 * R), (0.0, 0.0, 1.0), 0.0075 * R, washer_mat=2, head_mat=3, recess_mat=6)

    for r_track in (0.46 * R, 0.65 * R):
        _add_annular_sector(bm, r_track - 0.018 * R, r_track + 0.018 * R, z_top - 0.016 * R, z_top - 0.002 * R, 0.0, 2.0 * math.pi, segments=64, mat_idx=2)
        for k in range(24):
            ang = 2.0 * math.pi * (k + 0.5) / 24.0
            _add_box(bm, (0.018 * R, 0.024 * R, 0.008 * R), (r_track * math.cos(ang), r_track * math.sin(ang), z_top - 0.001 * R), rot_mat=Matrix.Rotation(ang, 4, "Z"), bevel=0.0015 * R, mat_idx=3)

    n_ribs = 12
    rib_span = (r_bore - 0.060 * R) - (r_hub_out - 0.006 * R)
    rib_rmid = r_hub_out - 0.006 * R + 0.5 * rib_span
    for k in range(n_ribs):
        ang = 2.0 * math.pi * k / n_ribs
        _add_box(bm, (rib_span, 0.032 * R, 0.020 * R), (rib_rmid * math.cos(ang), rib_rmid * math.sin(ang), z_top - 0.010 * R), rot_mat=Matrix.Rotation(ang, 4, "Z"), bevel=0.0025 * R, mat_idx=0)
        ang_l = 2.0 * math.pi * (k + 0.5) / n_ribs
        r_l = 0.555 * R
        _add_box(bm, (0.28 * R, 0.022 * R, 0.006 * R), (r_l * math.cos(ang_l), r_l * math.sin(ang_l), z_top - 0.013 * R), rot_mat=Matrix.Rotation(ang_l, 4, "Z"), mat_idx=4)

    return _finalize_mesh("Deck_FlatBulkhead", bm, coll, mat_list, split_angle_deg=34.0)


def _build_deck_deploy_rail(
    p: RHFParams,
    adapter_d: float,
    coll: bpy.types.Collection,
    mats: dict[str, bpy.types.Material],
) -> bpy.types.Object:
    """Build DeployRail deck: twin axial rails, gold rollers, aft pusher yoke, & chamfered top pedestal."""
    mat_list = [
        mats["orthogrid_alu"],  # 0
        mats["ti_forged"],      # 1
        mats["gold"],           # 2
        mats["chrome"],         # 3
        mats["steel"],          # 4
        mats["liner_dark"],     # 5
        mats["pin_mos2"],       # 6
    ]
    bm = bmesh.new()
    R = p.radius
    r_bore = p.r_bore - 0.004 * R
    r_top = 0.5 * adapter_d
    z_top = p.deck_node_z("DeployRail")
    z_sub = 0.056 * R

    _add_cylinder_z(bm, r_bore, r_bore, 0.024 * R, z_sub, segments=64, mat_idx=5)
    _add_annular_sector(bm, r_bore - 0.058 * R, r_bore, z_sub - 0.004 * R, z_sub + 0.022 * R, 0.0, 2.0 * math.pi, segments=64, mat_idx=0)

    x_rail = min(0.54 * r_bore, max(0.24 * R, 0.72 * r_top))
    y_rail_half = math.sqrt(max(0.05, (r_bore - 0.065 * R) ** 2 - x_rail ** 2))
    rail_len = 2.0 * y_rail_half
    z_rail_base = z_sub
    z_rail_top = z_sub + 0.072 * R

    for y_beam in (-0.42 * y_rail_half, 0.0, +0.42 * y_rail_half):
        x_span = 2.0 * math.sqrt(max(0.05, (r_bore - 0.04 * R) ** 2 - y_beam ** 2))
        _add_box(bm, (x_span, 0.044 * R, 0.028 * R), (0.0, y_beam, z_sub + 0.012 * R), bevel=0.0025 * R, mat_idx=0)

    for sx in (-1, +1):
        xr = sx * x_rail
        _add_box(bm, (0.076 * R, rail_len, 0.018 * R), (xr, 0.0, z_rail_base + 0.009 * R), bevel=0.0025 * R, mat_idx=1)
        _add_box(bm, (0.032 * R, rail_len, 0.044 * R), (xr, 0.0, z_rail_base + 0.038 * R), mat_idx=1)
        _add_box(bm, (0.070 * R, rail_len, 0.016 * R), (xr, 0.0, z_rail_top - 0.008 * R), bevel=0.0025 * R, mat_idx=1)
        _add_box(bm, (0.052 * R, rail_len * 0.98, 0.006 * R), (xr, 0.0, z_rail_top + 0.003 * R), mat_idx=4)

        roller_ys = (-0.52 * y_rail_half, 0.0, +0.52 * y_rail_half)
        z_roller = z_rail_top + 0.026 * R
        for yr in roller_ys:
            _add_cylinder_between(bm, (xr - 0.028 * R, yr, z_roller), (xr + 0.028 * R, yr, z_roller), 0.024 * R, segments=22, mat_idx=2)
            for dx_lip in (-0.027 * R, +0.027 * R):
                _add_cylinder_between(bm, (xr + dx_lip - 0.004 * R, yr, z_roller), (xr + dx_lip + 0.004 * R, yr, z_roller), 0.030 * R, segments=22, mat_idx=2)
            _add_cylinder_between(bm, (xr - 0.048 * R, yr, z_roller), (xr + 0.048 * R, yr, z_roller), 0.008 * R, segments=14, mat_idx=6)
            for dx_chk in (-0.040 * R, +0.040 * R):
                _add_box(bm, (0.012 * R, 0.072 * R, 0.052 * R), (xr + dx_chk, yr, z_roller + 0.014 * R), bevel=0.0022 * R, mat_idx=1)

        _add_box(bm, (0.082 * R, 1.18 * y_rail_half, 0.024 * R), (xr, 0.0, z_rail_top + 0.062 * R), bevel=0.0028 * R, mat_idx=0)

    y_aft = -0.84 * y_rail_half
    z_yoke = z_rail_top + 0.022 * R
    _add_box(bm, (2.0 * x_rail + 0.09 * R, 0.048 * R, 0.064 * R), (0.0, y_aft, z_yoke), bevel=0.003 * R, mat_idx=1)
    for sx_p in (-0.42 * x_rail, +0.42 * x_rail):
        y_end = -0.58 * y_rail_half
        _add_cylinder_between(bm, (sx_p, y_aft, z_yoke), (sx_p, y_aft + 0.09 * R, z_yoke), 0.024 * R, segments=16, mat_idx=1)
        _add_cylinder_between(bm, (sx_p, y_aft + 0.09 * R, z_yoke), (sx_p, y_end, z_yoke), 0.013 * R, segments=16, mat_idx=3)
        for k in range(3):
            yc = y_aft + (0.11 + 0.032 * k) * R
            if yc < y_end - 0.01 * R:
                _add_cylinder_between(bm, (sx_p, yc, z_yoke), (sx_p, yc + 0.014 * R, z_yoke), 0.021 * R, segments=16, mat_idx=2)

    z_carr_top = z_rail_top + 0.074 * R
    ring_w = max(0.056 * R, min(0.095 * R, 0.16 * r_top))
    r_top_in = max(0.08 * R, r_top - ring_w)
    _add_annular_sector(bm, r_top_in, r_top, z_top - 0.042 * R, z_top, 0.0, 2.0 * math.pi, segments=64, mat_idx=0)
    _add_cylinder_z(bm, 0.068 * R, 0.064 * R, z_top - 0.048 * R, z_top - 0.004 * R, segments=20, mat_idx=1)
    _add_cylinder_z(bm, 0.040 * R, 0.040 * R, z_top - 0.008 * R, z_top + 0.004 * R, segments=16, mat_idx=2)
    for k in range(4):
        ang = 0.5 * math.pi * k + math.radians(45.0)
        span = r_top_in - 0.058 * R
        if span > 0.02 * R:
            rmid = 0.058 * R + 0.5 * span
            _add_box(bm, (span + 0.012 * R, 0.024 * R, 0.024 * R), (rmid * math.cos(ang), rmid * math.sin(ang), z_top - 0.024 * R), rot_mat=Matrix.Rotation(ang, 4, "Z"), bevel=0.002 * R, mat_idx=0)

    r_bolt = 0.5 * (r_top_in + r_top)
    for k in range(16):
        ang = 2.0 * math.pi * k / 16.0
        _add_socket_bolt(bm, (r_bolt * math.cos(ang), r_bolt * math.sin(ang), z_top), (0.0, 0.0, 1.0), 0.0080 * R, washer_mat=1, head_mat=4, recess_mat=6)

    r_head = r_top - 0.5 * ring_w
    for sx in (-1, +1):
        for sy in (-1, +1):
            p_carr = (sx * x_rail, sy * 0.48 * y_rail_half, z_carr_top)
            ang_p = math.atan2(sy * 0.65, sx * 0.76)
            p_ring = (r_head * math.cos(ang_p), r_head * math.sin(ang_p), z_top - 0.036 * R)
            _add_cylinder_between(bm, p_carr, p_ring, 0.026 * R, 0.022 * R, segments=16, mat_idx=0)
            p_mid = (sx * x_rail, 0.0, z_carr_top)
            _add_cylinder_between(bm, p_mid, p_ring, 0.017 * R, 0.015 * R, segments=12, mat_idx=1)

    _add_box(bm, (2.0 * x_rail - 0.06 * R, 0.42 * y_rail_half, 0.020 * R), (0.0, 0.0, z_carr_top - 0.010 * R), bevel=0.0025 * R, mat_idx=1)

    d_mm = int(round(adapter_d * 1000))
    return _finalize_mesh(f"Deck_DeployRail_{d_mm}", bm, coll, mat_list, split_angle_deg=34.0)


# ---------------------------------------------------------------------------
# 5. Reference Upper Tank Stub (for standalone studio views)
# ---------------------------------------------------------------------------


def _build_reference_tank(
    p: RHFParams,
    coll: bpy.types.Collection,
    mats: dict[str, bpy.types.Material],
) -> bpy.types.Object:
    mat_list = [mats["ref_tank"], mats["ti_forged"]]
    bm = bmesh.new()
    R = p.radius
    tank_h = 1.35 * R
    _add_cylinder_z(bm, R, R, -tank_h, -0.003 * R, segments=84, mat_idx=0)
    _add_cylinder_z(bm, R + 0.001 * R, R + 0.001 * R, -0.052 * R, -0.003 * R, segments=84, mat_idx=1)
    return _finalize_mesh("Ref_UpperTank", bm, coll, mat_list, split_angle_deg=34.0)


# ---------------------------------------------------------------------------
# 6. Full Scene Builder, Animation Keyframing & Variant Visibility Controller
# ---------------------------------------------------------------------------


def _keyframe_linear(obj: bpy.types.Object, data_path: str, frame: int) -> None:
    obj.keyframe_insert(data_path=data_path, frame=frame)


def _set_all_fcurves_linear(obj: bpy.types.Object) -> None:
    if obj.animation_data and obj.animation_data.action:
        for fc in obj.animation_data.action.fcurves:
            for kp in fc.keyframe_points:
                kp.interpolation = "LINEAR"


def set_rhf_angle(scene_info: dict[str, object], theta_deg: float) -> None:
    """Directly pose petals & twin actuators to ``theta_deg`` (useful for multi-instance lineups)."""
    p: RHFParams = scene_info["params"]  # type: ignore[assignment]
    pivots: dict[int, bpy.types.Object] = scene_info["pivots"]  # type: ignore[assignment]
    actuators: list[tuple[int, float, bpy.types.Object, bpy.types.Object]] = scene_info["actuators"]  # type: ignore[assignment]

    pivots[+1].rotation_euler = (0.0, +math.radians(theta_deg), 0.0)
    pivots[-1].rotation_euler = (0.0, -math.radians(theta_deg), 0.0)
    for side, y_pos, barrel, rod in actuators:
        st = solve_actuator(theta_deg, side, y_pos, p)
        barrel.location = Vector(st.p_base)
        barrel.rotation_quaternion = Quaternion(st.barrel_quat)
        rod.location = Vector(st.p_leaf)
        rod.rotation_quaternion = Quaternion(st.rod_quat)


def build_rhf_scene(
    p: RHFParams = RHF37_PARAMS,
    *,
    clear_scene: bool = True,
    build_all_heights: bool = True,
    deck_truss_diameters: tuple[float, ...] = (1.25, 1.875, 2.50),
    deck_rail_diameters: tuple[float, ...] = (1.875,),
    keyframe_animation: bool = True,
    use_pbr: bool = True,
    finish: FinishName = "StarshipTPS",
    name_prefix: str = "",
) -> dict[str, object]:
    """Build the complete parametric RHF Blender hierarchy & 0..90 deg animation."""
    if clear_scene:
        bpy.ops.wm.read_factory_settings(use_empty=True)

    scene = bpy.context.scene
    scene.frame_start = 0
    scene.frame_end = 90
    scene.render.fps = 24

    og_ref = ogive_constants(p, "Medium")
    ang_cap_ref = math.atan2(og_ref.r_tangent, og_ref.z_tangent - og_ref.z_sphere)
    s_og_total_m = (
        og_ref.rho * math.asin(min(1.0, og_ref.z_tangent / max(og_ref.rho, 1e-6)))
        + og_ref.r_nose * ang_cap_ref
    )

    mats = (
        create_phase2_materials(
            finish=finish,
            name_prefix=name_prefix,
            radius_m=p.radius,
            s_og_total=s_og_total_m,
        )
        if use_pbr
        else create_phase1_materials()
    )

    root_coll = _ensure_collection(f"{name_prefix}RHF_{p.part_id}")
    coll_base = _ensure_collection(f"{name_prefix}BaseHardware", root_coll)
    coll_act = _ensure_collection(f"{name_prefix}Actuators", root_coll)
    coll_leaves = _ensure_collection(f"{name_prefix}Leaves", root_coll)
    coll_decks = _ensure_collection(f"{name_prefix}PayloadDecks", root_coll)
    coll_ref = _ensure_collection(f"{name_prefix}ReferenceContext", root_coll)

    root_empty = bpy.data.objects.new(f"{name_prefix}RHF_Root", None)
    root_empty.empty_display_type = "PLAIN_AXES"
    root_empty.empty_display_size = 0.25 * p.radius
    root_coll.objects.link(root_empty)

    collar_obj = _build_base_collar(p, coll_base, mats)
    collar_obj.parent = root_empty

    pivots: dict[int, bpy.types.Object] = {}
    leaf_hw: dict[int, bpy.types.Object] = {}
    leaf_meshes: dict[str, tuple[bpy.types.Object, bpy.types.Object]] = {}

    for side, tag in ((+1, "R"), (-1, "L")):
        piv = bpy.data.objects.new(f"{name_prefix}HingePivot_{tag}", None)
        piv.empty_display_type = "ARROWS"
        piv.empty_display_size = 0.18 * p.radius
        piv.location = Vector(hinge_pivot_world(side, p))
        piv.rotation_mode = "XYZ"
        piv.parent = root_empty
        coll_leaves.objects.link(piv)
        pivots[side] = piv
        leaf_hw[side] = _build_leaf_hinge_hardware(p, side, piv, coll_leaves, mats)

    height_keys = HEIGHT_ORDER if build_all_heights else ("Medium",)
    for h_key in height_keys:
        lr = _build_leaf_shell(p, +1, h_key, pivots[+1], coll_leaves, mats)
        ll = _build_leaf_shell(p, -1, h_key, pivots[-1], coll_leaves, mats)
        leaf_meshes[h_key] = (lr, ll)

    actuators: list[tuple[int, float, bpy.types.Object, bpy.types.Object]] = []
    for side in (+1, -1):
        for idx, y_f in enumerate(p.actuator_y_fracs):
            y_pos = y_f * p.radius
            barrel, rod = _build_actuator_pair_meshes(p, side, idx, y_pos, coll_act, mats)
            barrel.parent = root_empty
            rod.parent = root_empty
            actuators.append((side, y_pos, barrel, rod))

    deck_objects: dict[str, bpy.types.Object] = {}
    for d_truss in deck_truss_diameters:
        d_mm = int(round(d_truss * 1000))
        obj = _build_deck_truss_pedestal(p, d_truss, coll_decks, mats)
        obj.parent = root_empty
        deck_objects[f"TrussPedestal_{d_mm}"] = obj

    flat_obj = _build_deck_flat_bulkhead(p, coll_decks, mats)
    flat_obj.parent = root_empty
    deck_objects["FlatBulkhead"] = flat_obj

    for d_rail in deck_rail_diameters:
        d_mm = int(round(d_rail * 1000))
        obj = _build_deck_deploy_rail(p, d_rail, coll_decks, mats)
        obj.parent = root_empty
        deck_objects[f"DeployRail_{d_mm}"] = obj

    ref_tank = _build_reference_tank(p, coll_ref, mats)
    ref_tank.parent = root_empty

    if keyframe_animation:
        for f in range(0, 91):
            theta = float(f)
            pivots[+1].rotation_euler = (0.0, +math.radians(theta), 0.0)
            pivots[-1].rotation_euler = (0.0, -math.radians(theta), 0.0)
            _keyframe_linear(pivots[+1], "rotation_euler", f)
            _keyframe_linear(pivots[-1], "rotation_euler", f)

            for side, y_pos, barrel, rod in actuators:
                st = solve_actuator(theta, side, y_pos, p)
                barrel.location = Vector(st.p_base)
                barrel.rotation_quaternion = Quaternion(st.barrel_quat)
                rod.location = Vector(st.p_leaf)
                rod.rotation_quaternion = Quaternion(st.rod_quat)
                _keyframe_linear(barrel, "location", f)
                _keyframe_linear(barrel, "rotation_quaternion", f)
                _keyframe_linear(rod, "location", f)
                _keyframe_linear(rod, "rotation_quaternion", f)

        _set_all_fcurves_linear(pivots[+1])
        _set_all_fcurves_linear(pivots[-1])
        for _, _, barrel, rod in actuators:
            _set_all_fcurves_linear(barrel)
            _set_all_fcurves_linear(rod)

    scene_info: dict[str, object] = {
        "params": p,
        "root": root_empty,
        "collar": collar_obj,
        "pivots": pivots,
        "leaf_hw": leaf_hw,
        "leaf_meshes": leaf_meshes,
        "actuators": actuators,
        "decks": deck_objects,
        "ref_tank": ref_tank,
        "materials": mats,
    }
    set_rhf_variant(
        scene_info,
        height_key="Medium",
        deck_key="TrussPedestal_1875" if "TrussPedestal_1875" in deck_objects else "FlatBulkhead",
        show_leaves=True,
        show_ref_tank=True,
    )
    return scene_info


def set_rhf_variant(
    scene_info: dict[str, object],
    *,
    height_key: str = "Medium",
    deck_key: str | None = "TrussPedestal_1875",
    show_leaves: bool = True,
    show_right_leaf: bool = True,
    show_left_leaf: bool = True,
    show_actuators: bool = True,
    show_ref_tank: bool = True,
) -> None:
    """Toggle active height, payload deck, leaf, and reference-tank visibility cleanly."""
    leaf_meshes: dict[str, tuple[bpy.types.Object, bpy.types.Object]] = scene_info["leaf_meshes"]  # type: ignore[assignment]
    leaf_hw: dict[int, bpy.types.Object] = scene_info["leaf_hw"]  # type: ignore[assignment]
    decks: dict[str, bpy.types.Object] = scene_info["decks"]  # type: ignore[assignment]
    actuators: list[tuple[int, float, bpy.types.Object, bpy.types.Object]] = scene_info["actuators"]  # type: ignore[assignment]
    ref_tank: bpy.types.Object = scene_info["ref_tank"]  # type: ignore[assignment]

    for hk, (lr, ll) in leaf_meshes.items():
        vis_r = show_leaves and show_right_leaf and (hk == height_key)
        vis_l = show_leaves and show_left_leaf and (hk == height_key)
        lr.hide_viewport = not vis_r
        lr.hide_render = not vis_r
        ll.hide_viewport = not vis_l
        ll.hide_render = not vis_l

    leaf_hw[+1].hide_viewport = not (show_leaves and show_right_leaf)
    leaf_hw[+1].hide_render = not (show_leaves and show_right_leaf)
    leaf_hw[-1].hide_viewport = not (show_leaves and show_left_leaf)
    leaf_hw[-1].hide_render = not (show_leaves and show_left_leaf)

    for side, _, barrel, rod in actuators:
        vis = show_actuators and (
            (side == +1 and show_right_leaf) or (side == -1 and show_left_leaf)
        )
        barrel.hide_viewport = not vis
        barrel.hide_render = not vis
        for ch in barrel.children:
            ch.hide_viewport = not vis
            ch.hide_render = not vis
        rod.hide_viewport = not vis
        rod.hide_render = not vis

    for dk, dobj in decks.items():
        vis = (deck_key is not None) and (dk == deck_key)
        dobj.hide_viewport = not vis
        dobj.hide_render = not vis

    ref_tank.hide_viewport = not show_ref_tank
    ref_tank.hide_render = not show_ref_tank
