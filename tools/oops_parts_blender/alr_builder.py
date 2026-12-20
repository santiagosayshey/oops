"""Parametric Blender 4.2 LTS 3D modeler & animator for ALR-25 'InSight' (2.5 m).

Phase 2 upgrades:
  - Full Cycles PBR procedural aerospace materials (``materials_pbr.py``).
  - Multi-leg-count support (``3``, ``4``, ``6`` legs) using the locked Phase 1 kinematics curve.
  - Flush-bolted curved CNC mounting pads & gusset spines on ``CompactRimless`` (0.0 mm gap).
  - Cleaner telescoping barrel: single restrained crinkled amber-gold Kapton band per leg,
    tight 16-rib stainless corrugated dust bellows, recessed socket-head fasteners, zero floaty
    external wire coil.
  - High-craft organic & machined footpads (smooth 64-seg Subsurf EPDM rubber bellows on #3,
    curved spun dish + tapered ribs on #1, rounded curved sled toes on #4, notched traction
    rim + filleted twin gusset webs on #6).

Usage (inside Blender 4.2.9 LTS):
    from tools.oops_parts_blender.alr_builder import build_alr_phase2_scene
    scene_info = build_alr_phase2_scene()
"""

from __future__ import annotations

import math
from typing import Sequence

import bmesh  # type: ignore[import-not-found]
import bpy  # type: ignore[import-not-found]
from mathutils import Matrix, Quaternion, Vector  # type: ignore[import-not-found]

from tools.oops_parts_blender.kinematics import (
    ALR25_PARAMS,
    ALRParams,
    Vec3,
    aim_basis_z,
    basis_to_quaternion,
    local_to_world,
    make_alr25_params,
    solve_leg,
)
from tools.oops_parts_blender.materials_pbr import create_pbr_materials


def create_materials(finish: str = "flight_metal") -> dict[str, bpy.types.Material]:
    """Create the Phase 2 Cycles PBR procedural aerospace material library (Blender 4.2 LTS)."""
    return create_pbr_materials(finish=finish)


# ---------------------------------------------------------------------------
# Version-safe bmesh procedural geometry helpers (Blender 4.2 LTS)
# ---------------------------------------------------------------------------


def _ensure_collection(name: str, parent: bpy.types.Collection | None = None) -> bpy.types.Collection:
    coll = bpy.data.collections.new(name)
    if parent is None:
        bpy.context.scene.collection.children.link(coll)
    else:
        parent.children.link(coll)
    return coll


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
    """Finalize a BMesh into a Blender 4.2 smooth-shaded object with optional EdgeSplit/Subsurf."""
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
        sub = obj.modifiers.new(name="Subsurf", type="SUBSURF")
        sub.subdivision_type = "CATMULL_CLARK"
        sub.levels = subsurf_levels
        sub.render_levels = subsurf_levels

    if use_edge_split:
        mod = obj.modifiers.new(name="EdgeSplit", type="EDGE_SPLIT")
        mod.use_edge_angle = True
        mod.split_angle = math.radians(split_angle_deg)
    return obj


def _set_faces_mat(faces: Sequence[bmesh.types.BMFace], mat_idx: int) -> None:
    for f in faces:
        if f.is_valid:
            f.material_index = mat_idx


def _add_revolved_profile(
    bm: bmesh.types.BMesh,
    profile_rz: Sequence[tuple[float, float]],
    segments: int = 48,
    *,
    closed_loop: bool = True,
    cap_bottom: bool = False,
    cap_top: bool = False,
    mat_idx: int = 0,
    matrix: Matrix | None = None,
    phase_rad: float = 0.0,
) -> None:
    """Revolve an ``(r, z)`` profile around the local Z axis with clean quad topology."""
    n_pts = len(profile_rz)
    rings: list[list[bmesh.types.BMVert]] = []
    xf = matrix if matrix is not None else Matrix.Identity(4)

    for r, z in profile_rz:
        ring: list[bmesh.types.BMVert] = []
        for s in range(segments):
            ang = phase_rad + (2.0 * math.pi * s) / segments
            pt = xf @ Vector((r * math.cos(ang), r * math.sin(ang), z))
            ring.append(bm.verts.new(pt))
        rings.append(ring)

    created_faces: list[bmesh.types.BMFace] = []
    pair_count = n_pts if closed_loop else n_pts - 1
    for i in range(pair_count):
        r0 = rings[i]
        r1 = rings[(i + 1) % n_pts]
        for s in range(segments):
            sn = (s + 1) % segments
            try:
                f = bm.faces.new((r0[s], r0[sn], r1[sn], r1[s]))
                created_faces.append(f)
            except ValueError:
                pass

    if cap_bottom and rings:
        try:
            created_faces.append(bm.faces.new(list(reversed(rings[0]))))
        except ValueError:
            pass
    if cap_top and rings:
        try:
            created_faces.append(bm.faces.new(rings[-1]))
        except ValueError:
            pass

    _set_faces_mat(created_faces, mat_idx)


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
    """Add a cleanly oriented (and optionally chamfered/filleted) rectangular block."""
    sx, sy, sz = size_xyz
    scale_m = Matrix.Diagonal((sx, sy, sz, 1.0))
    trans_m = Matrix.Translation(Vector(center))
    xf = trans_m @ (rot_mat if rot_mat is not None else Matrix.Identity(4)) @ scale_m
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


def _add_extruded_xz_polygon(
    bm: bmesh.types.BMesh,
    pts_xz: Sequence[tuple[float, float]],
    y0: float,
    y1: float,
    *,
    matrix: Matrix | None = None,
    bevel: float = 0.0,
    bevel_segments: int = 1,
    mat_idx: int = 0,
) -> None:
    """Extrude a closed 2D polygon in the local X-Z plane across ``[y0, y1]`` with optional bevel."""
    xf = matrix if matrix is not None else Matrix.Identity(4)
    n = len(pts_xz)
    front = [bm.verts.new(xf @ Vector((x, y0, z))) for x, z in pts_xz]
    back = [bm.verts.new(xf @ Vector((x, y1, z))) for x, z in pts_xz]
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


def _add_cylinder(
    bm: bmesh.types.BMesh,
    radius1: float,
    radius2: float,
    z0: float,
    z1: float,
    *,
    segments: int = 24,
    center_xy: tuple[float, float] = (0.0, 0.0),
    matrix: Matrix | None = None,
    cap_ends: bool = True,
    mat_idx: int = 0,
) -> None:
    """Add a cylinder or frustum spanning local Z in ``[z0, z1]`` under ``matrix``."""
    depth = abs(z1 - z0)
    if depth < 1e-6:
        return
    z_mid = 0.5 * (z0 + z1)
    r_lo, r_hi = (radius1, radius2) if z1 >= z0 else (radius2, radius1)
    local_trans = Matrix.Translation(Vector((center_xy[0], center_xy[1], z_mid)))
    xf = (matrix if matrix is not None else Matrix.Identity(4)) @ local_trans
    res = bmesh.ops.create_cone(
        bm,
        cap_ends=cap_ends,
        cap_tris=False,
        segments=segments,
        radius1=r_lo,
        radius2=r_hi,
        depth=depth,
        matrix=xf,
    )
    verts = res["verts"]
    faces = list({f for v in verts for f in v.link_faces})
    _set_faces_mat(faces, mat_idx)


def _add_chamfered_cylinder(
    bm: bmesh.types.BMesh,
    radius: float,
    z0: float,
    z1: float,
    chamfer: float = 0.004,
    *,
    segments: int = 32,
    mat_idx: int = 0,
    matrix: Matrix | None = None,
) -> None:
    """Add a crisp chamfered aerospace cylinder from ``z0`` to ``z1``."""
    c = min(chamfer, 0.25 * abs(z1 - z0), 0.3 * radius)
    r_in = max(0.001, radius - c)
    profile = [
        (r_in, z0),
        (radius, z0 + c),
        (radius, z1 - c),
        (r_in, z1),
    ]
    _add_revolved_profile(
        bm,
        profile,
        segments=segments,
        closed_loop=False,
        cap_bottom=True,
        cap_top=True,
        mat_idx=mat_idx,
        matrix=matrix,
    )


def _add_sphere(
    bm: bmesh.types.BMesh,
    radius: float,
    center: tuple[float, float, float] = (0.0, 0.0, 0.0),
    *,
    u_segments: int = 28,
    v_segments: int = 18,
    mat_idx: int = 0,
) -> None:
    xf = Matrix.Translation(Vector(center))
    res = bmesh.ops.create_uvsphere(
        bm,
        u_segments=u_segments,
        v_segments=v_segments,
        radius=radius,
        matrix=xf,
    )
    verts = res["verts"]
    faces = list({f for v in verts for f in v.link_faces})
    _set_faces_mat(faces, mat_idx)


def _add_curved_plate(
    bm: bmesh.types.BMesh,
    r_inner: float,
    r_outer: float,
    z0: float,
    z1: float,
    az_center_rad: float,
    az_half_span_rad: float,
    *,
    arc_segments: int = 12,
    bevel_edge: float = 0.0,
    mat_idx: int = 0,
) -> None:
    """Add a curved cylindrical saddle plate conforming to radius ``r_inner``."""
    in_bot: list[bmesh.types.BMVert] = []
    in_top: list[bmesh.types.BMVert] = []
    out_bot: list[bmesh.types.BMVert] = []
    out_top: list[bmesh.types.BMVert] = []

    for i in range(arc_segments + 1):
        t = i / arc_segments
        ang = az_center_rad - az_half_span_rad + 2.0 * az_half_span_rad * t
        ca, sa = math.cos(ang), math.sin(ang)
        in_bot.append(bm.verts.new(Vector((r_inner * ca, r_inner * sa, z0))))
        in_top.append(bm.verts.new(Vector((r_inner * ca, r_inner * sa, z1))))
        out_bot.append(bm.verts.new(Vector((r_outer * ca, r_outer * sa, z0))))
        out_top.append(bm.verts.new(Vector((r_outer * ca, r_outer * sa, z1))))

    faces: list[bmesh.types.BMFace] = []
    for i in range(arc_segments):
        faces.append(bm.faces.new((out_bot[i], out_bot[i + 1], out_top[i + 1], out_top[i])))
        faces.append(bm.faces.new((in_bot[i + 1], in_bot[i], in_top[i], in_top[i + 1])))
        faces.append(bm.faces.new((in_top[i], out_top[i], out_top[i + 1], in_top[i + 1])))
        faces.append(bm.faces.new((out_bot[i], in_bot[i], in_bot[i + 1], out_bot[i + 1])))

    faces.append(bm.faces.new((in_bot[0], out_bot[0], out_top[0], in_top[0])))
    faces.append(bm.faces.new((out_bot[-1], in_bot[-1], in_top[-1], out_top[-1])))

    if bevel_edge > 0.0:
        bmesh.ops.recalc_face_normals(bm, faces=faces)
        bm.normal_update()
        # Bevel only perimeter border edges on the outer face for crisp CNC chamfers
        outer_border_edges = []
        for f in faces:
            if not f.is_valid:
                continue
            for e in f.edges:
                if e.is_valid and e.calc_face_angle(0.0) > math.radians(60.0):
                    outer_border_edges.append(e)
        outer_border_edges = list(set(outer_border_edges))
        if outer_border_edges:
            b_res = bmesh.ops.bevel(
                bm,
                geom=outer_border_edges,
                offset=bevel_edge,
                segments=1,
                affect="EDGES",
                clamp_overlap=True,
            )
            faces = [f for f in faces if f.is_valid] + [
                f for f in b_res.get("faces", []) if f.is_valid
            ]

    _set_faces_mat(faces, mat_idx)


def _basis_from_normal(normal_dir: Vector) -> Matrix:
    """Return a right-handed 4x4 rotation matrix whose local ``+Z`` equals ``normal_dir``."""
    ez = normal_dir.normalized()
    ref = Vector((0.0, 0.0, 1.0)) if abs(ez.z) < 0.92 else Vector((1.0, 0.0, 0.0))
    ex = ref.cross(ez).normalized()
    ey = ez.cross(ex).normalized()
    return Matrix((ex, ey, ez)).transposed().to_4x4()


def _add_socket_bolt(
    bm: bmesh.types.BMesh,
    pos: Vector | tuple[float, float, float],
    normal_dir: Vector | tuple[float, float, float],
    *,
    bolt_r: float = 0.0085,
    bolt_h: float = 0.0055,
    counterbore_r: float | None = None,
    mat_bolt: int = 1,
    mat_recess: int = 2,
    game_lod: bool = False,
) -> None:
    """Add a recessed aerospace socket-head cap screw (or 6-sided game-LOD hex bolt head)."""
    p_vec = Vector(pos)
    n_vec = Vector(normal_dir).normalized()
    xf = Matrix.Translation(p_vec) @ _basis_from_normal(n_vec)

    if game_lod:
        # Crisp 6-sided un-beveled hex bolt head (~20 tris instead of ~340 tris)
        _add_cylinder(
            bm,
            bolt_r * 1.05,
            bolt_r * 1.02,
            -0.0005,
            bolt_h,
            segments=6,
            matrix=xf,
            cap_ends=True,
            mat_idx=mat_bolt,
        )
        return

    cb_r = counterbore_r if counterbore_r is not None else bolt_r * 1.42
    # Subtle dark recessed counterbore seat ring flush against mounting face
    _add_revolved_profile(
        bm,
        [
            (bolt_r * 0.92, -0.0005),
            (cb_r, -0.0005),
            (cb_r, 0.0014),
            (cb_r - 0.0012, 0.0018),
            (bolt_r * 1.04, 0.0018),
            (bolt_r * 1.04, 0.0002),
        ],
        segments=16,
        closed_loop=True,
        mat_idx=mat_recess,
        matrix=xf,
    )
    # Chamfered cylindrical socket-head cap
    _add_chamfered_cylinder(
        bm,
        bolt_r,
        0.0002,
        bolt_h,
        chamfer=min(0.0014, bolt_h * 0.28),
        segments=16,
        mat_idx=mat_bolt,
        matrix=xf,
    )
    # Dark hexagonal Allen socket recess detail on bolt crown
    _add_cylinder(
        bm,
        bolt_r * 0.54,
        bolt_r * 0.50,
        bolt_h - 0.0006,
        bolt_h + 0.0005,
        segments=6,
        matrix=xf,
        mat_idx=mat_recess,
    )


def _add_radial_socket_bolt(
    bm: bmesh.types.BMesh,
    radius: float,
    az_rad: float,
    z: float,
    *,
    bolt_r: float = 0.0085,
    bolt_h: float = 0.0055,
    mat_bolt: int = 1,
    mat_recess: int = 2,
    game_lod: bool = False,
) -> None:
    ca, sa = math.cos(az_rad), math.sin(az_rad)
    _add_socket_bolt(
        bm,
        Vector((radius * ca, radius * sa, z)),
        Vector((ca, sa, 0.0)),
        bolt_r=bolt_r,
        bolt_h=bolt_h,
        mat_bolt=mat_bolt,
        mat_recess=mat_recess,
        game_lod=game_lod,
    )


def _add_barrel_socket_screws(
    bm: bmesh.types.BMesh,
    radius: float,
    z: float,
    count: int = 6,
    *,
    phase_rad: float = 0.0,
    bolt_r: float = 0.0052,
    bolt_h: float = 0.0032,
    matrix: Matrix | None = None,
    mat_bolt: int = 1,
    mat_recess: int = 0,
    game_lod: bool = False,
) -> None:
    """Place ``count`` radial recessed socket screws cleanly around a cylindrical collar."""
    xf = matrix if matrix is not None else Matrix.Identity(4)
    rot_only = xf.to_3x3()
    for i in range(count):
        ang = phase_rad + (2.0 * math.pi * i) / count
        ca, sa = math.cos(ang), math.sin(ang)
        pos = xf @ Vector((radius * ca, radius * sa, z))
        nrm = (rot_only @ Vector((ca, sa, 0.0))).normalized()
        _add_socket_bolt(
            bm,
            pos,
            nrm,
            bolt_r=bolt_r,
            bolt_h=bolt_h,
            mat_bolt=mat_bolt,
            mat_recess=mat_recess,
            game_lod=game_lod,
        )


def _add_tapered_rib(
    bm: bmesh.types.BMesh,
    r0: float,
    r1: float,
    z_base: float,
    h0: float,
    h1: float,
    w_base: float,
    w_top: float,
    az_rad: float,
    *,
    bevel: float = 0.0022,
    mat_idx: int = 0,
) -> None:
    """Add a sculpted tapered & beveled radial stiffening rib (wider at base, sloping to outer rim)."""
    rot_z = Matrix.Rotation(az_rad, 4, "Z")
    # 3-station sloped profile along X for subtle concave loft from hub -> rim
    r_mid = r0 + 0.45 * (r1 - r0)
    h_mid = h1 + 0.42 * (h0 - h1)
    stations = [
        (r0, h0, w_base, w_top),
        (r_mid, h_mid, w_base * 0.92, w_top * 0.90),
        (r1, h1, w_base * 0.80, w_top * 0.78),
    ]
    rings: list[list[bmesh.types.BMVert]] = []
    for r_s, h_s, wb, wt in stations:
        hb = 0.5 * wb
        ht = 0.5 * wt
        pts = [
            Vector((r_s, -hb, z_base)),
            Vector((r_s, +hb, z_base)),
            Vector((r_s, +ht, z_base + h_s)),
            Vector((r_s, -ht, z_base + h_s)),
        ]
        rings.append([bm.verts.new(rot_z @ pt) for pt in pts])

    faces: list[bmesh.types.BMFace] = []
    for i in range(len(rings) - 1):
        a, b = rings[i], rings[i + 1]
        for k in range(4):
            kn = (k + 1) % 4
            faces.append(bm.faces.new((a[k], a[kn], b[kn], b[k])))
    faces.append(bm.faces.new(list(reversed(rings[0]))))
    faces.append(bm.faces.new(rings[-1]))

    bmesh.ops.recalc_face_normals(bm, faces=faces)
    bm.normal_update()

    if bevel > 0.0:
        edges = list({e for f in faces for e in f.edges if e.is_valid})
        b_res = bmesh.ops.bevel(
            bm,
            geom=edges,
            offset=bevel,
            segments=1,
            affect="EDGES",
            clamp_overlap=True,
        )
        faces = [f for f in faces if f.is_valid] + [
            f for f in b_res.get("faces", []) if f.is_valid
        ]
    _set_faces_mat(faces, mat_idx)


def _add_clevis_lug_at(
    bm: bmesh.types.BMesh,
    center: Vector,
    radial_dir: Vector,
    *,
    cheek_gap: float = 0.032,
    cheek_thick: float = 0.014,
    cheek_depth: float = 0.062,
    cheek_height: float = 0.060,
    pin_radius: float = 0.011,
    mat_body: int = 0,
    mat_pin: int = 1,
    mat_collar: int | None = None,
    game_lod: bool = False,
) -> None:
    """Add twin beveled titanium clevis ears + MoS2 hinge pin with retainer washers at ``center``."""
    r_dir = radial_dir.normalized()
    up = Vector((0.0, 0.0, 1.0))
    tan_dir = up.cross(r_dir).normalized()
    rot_m = Matrix((r_dir, tan_dir, up)).transposed().to_4x4()

    b_segs = 1 if game_lod else 2
    p_segs = 12 if game_lod else 20

    for sign in (-1.0, 1.0):
        y_off = sign * (0.5 * cheek_gap + 0.5 * cheek_thick)
        cheek_center = center - r_dir * (0.30 * cheek_depth) + tan_dir * y_off
        _add_box(
            bm,
            (cheek_depth, cheek_thick, cheek_height),
            (cheek_center.x, cheek_center.y, cheek_center.z),
            rot_mat=rot_m,
            bevel=0.0035,
            bevel_segments=b_segs,
            mat_idx=mat_body,
        )

    # Transverse MoS2-lubricated hinge pin + stepped retaining end caps
    pin_half = 0.5 * cheek_gap + cheek_thick + 0.007
    pin_rot = Matrix((up, r_dir, tan_dir)).transposed().to_4x4()
    xf_pin = Matrix.Translation(center) @ pin_rot
    _add_chamfered_cylinder(
        bm,
        pin_radius,
        -pin_half,
        +pin_half,
        chamfer=0.002,
        segments=p_segs,
        matrix=xf_pin,
        mat_idx=mat_pin,
    )
    cap_mat = mat_collar if mat_collar is not None else mat_body
    for sign in (-1.0, 1.0):
        z_in = sign * (0.5 * cheek_gap + cheek_thick)
        z_out = sign * (0.5 * cheek_gap + cheek_thick + 0.0045)
        if game_lod:
            _add_cylinder(
                bm,
                pin_radius * 1.38,
                pin_radius * 1.38,
                min(z_in, z_out),
                max(z_in, z_out),
                segments=p_segs,
                matrix=xf_pin,
                mat_idx=cap_mat,
            )
        else:
            _add_chamfered_cylinder(
                bm,
                pin_radius * 1.38,
                min(z_in, z_out),
                max(z_in, z_out),
                chamfer=0.0012,
                segments=p_segs,
                matrix=xf_pin,
                mat_idx=cap_mat,
            )


# ---------------------------------------------------------------------------
# Ring & bracket assemblies (3, 4, or 6 legs)
# ---------------------------------------------------------------------------


def _build_slim_flange(
    p: ALRParams,
    coll: bpy.types.Collection,
    mats: dict[str, bpy.types.Material],
    *,
    name: str = "ALR25_SlimFlange",
) -> bpy.types.Object:
    """Build CNC-machined wafer-thin Slim Flange ring with underside pockets & lower clevises."""
    bm = bmesh.new()
    m_list = [
        mats["Mat_Alum_CNC"],     # 0
        mats["Mat_Steel_Brushed"],  # 1
        mats["Mat_Ti_HeatTint"],  # 2 (nozzle-facing lower clevises)
        mats["Mat_MoS2_Pin"],     # 3 (clevis hinge pins)
        mats["Mat_Ti_Dark"],      # 4 (bolt counterbores)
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
    _add_revolved_profile(bm, profile, segments=72, closed_loop=True, mat_idx=0)

    # 24 machined radial stiffening webs dividing underside channel into CNC pockets
    num_webs = 24
    r_web_mid = 0.5 * ((r_out - 0.034) + (r_in + 0.032))
    web_rad_len = (r_out - 0.034) - (r_in + 0.032) + 0.008
    for i in range(num_webs):
        ang = (2.0 * math.pi * i) / num_webs
        ca, sa = math.cos(ang), math.sin(ang)
        rot_z = Matrix.Rotation(ang, 4, "Z")
        _add_box(
            bm,
            (web_rad_len, 0.022, 0.040),
            (r_web_mid * ca, r_web_mid * sa, z_lo + 0.021),
            rot_mat=rot_z,
            bevel=0.0025,
            mat_idx=0,
        )

    # 24 countersunk socket-head bolts along top & radial rim
    for i in range(24):
        ang = (2.0 * math.pi * i) / 24.0 + math.radians(7.5)
        ca, sa = math.cos(ang), math.sin(ang)
        _add_socket_bolt(
            bm,
            ((r_out - 0.020) * ca, (r_out - 0.020) * sa, z_hi),
            (0.0, 0.0, 1.0),
            bolt_r=0.0082,
            bolt_h=0.0048,
            mat_bolt=1,
            mat_recess=4,
        )
        _add_radial_socket_bolt(
            bm,
            r_out - 0.001,
            ang,
            z_mid,
            bolt_r=0.0080,
            bolt_h=0.0045,
            mat_bolt=1,
            mat_recess=4,
        )

    # Forged lower Heim-joint clevis lugs at exact B1/B2 coordinates (Z = z_brace = +0.055 m)
    for az_deg in p.leg_azimuths_deg:
        for sign in (-1.0, 1.0):
            b_az = math.radians(az_deg + sign * p.brace_az_deg)
            b_pt = Vector((p.r_b * math.cos(b_az), p.r_b * math.sin(b_az), p.z_brace))
            r_dir = Vector((math.cos(b_az), math.sin(b_az), 0.0))
            _add_clevis_lug_at(
                bm,
                b_pt,
                r_dir,
                cheek_gap=0.034,
                cheek_thick=0.014,
                cheek_depth=0.064,
                cheek_height=0.064,
                pin_radius=0.011,
                mat_body=2,
                mat_pin=3,
                mat_collar=4,
            )

    return _finalize_mesh(name, bm, coll, m_list)


def _build_compact_rimless(
    p: ALRParams,
    coll: bpy.types.Collection,
    mats: dict[str, bpy.types.Material],
    *,
    name: str = "ALR25_CompactRimless",
) -> bpy.types.Object:
    """Build flush curved CNC mounting pads & gusset spines for Compact Rimless (0.0 mm gap)."""
    bm = bmesh.new()
    m_list = [
        mats["Mat_Alum_CNC"],     # 0 (flush curved CNC tank mounting pads)
        mats["Mat_Steel_Brushed"],  # 1 (socket-head bolts)
        mats["Mat_Ti_HeatTint"],  # 2 (gusset spine & lower nozzle-facing clevis)
        mats["Mat_MoS2_Pin"],     # 3 (hinge pins)
        mats["Mat_Ti_Dark"],      # 4 (counterbore recesses)
    ]

    for az_deg in p.leg_azimuths_deg:
        # 2 flush-bolted curved CNC pads + gusset spines per leg at B1 / B2
        for sign in (-1.0, 1.0):
            b_az = math.radians(az_deg + sign * p.brace_az_deg)
            ca, sa = math.cos(b_az), math.sin(b_az)
            r_dir = Vector((ca, sa, 0.0))
            rot_z = Matrix.Rotation(b_az, 4, "Z")

            # 1. Flush curved CNC base pad hugging the straight ReStock 2.5 m tank wall (Z=+0.015..+0.135 m)
            # Inner wall bites 45 mm inside R=1.25 m; ZERO hardware hangs below the tank seam!
            _add_curved_plate(
                bm,
                p.radius - 0.045,
                p.radius + 0.012,
                +0.015,
                +0.135,
                b_az,
                math.radians(3.4),
                arc_segments=12,
                bevel_edge=0.0022,
                mat_idx=0,
            )
            # Stepped machined central frame boss clearing the rotating Heim eye & stowed brace
            _add_curved_plate(
                bm,
                p.radius + 0.010,
                p.radius + 0.015,
                +0.022,
                +0.128,
                b_az,
                math.radians(2.0),
                arc_segments=10,
                bevel_edge=0.0018,
                mat_idx=0,
            )

            # 4 recessed hex socket bolts anchored cleanly through the raised curved CNC pad
            for d_az in (-2.55, +2.55):
                for bz in (+0.038, +0.112):
                    _add_radial_socket_bolt(
                        bm,
                        p.radius + 0.0115,
                        b_az + math.radians(d_az),
                        bz,
                        bolt_r=0.0075,
                        bolt_h=0.0042,
                        mat_bolt=1,
                        mat_recess=4,
                    )

            # 2. Flush backing gusset strictly within pad bounds (Z=+0.022..+0.120 m, zero drop-ear)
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
                matrix=rot_z,
                bevel=0.003,
                bevel_segments=2,
                mat_idx=2,
            )

            # 3. Twin beveled lower clevis ears seated dead-center on the raised pad at Z = z_brace (+0.055 m)
            b_pt = Vector((p.r_b * ca, p.r_b * sa, p.z_brace))
            _add_clevis_lug_at(
                bm,
                b_pt,
                r_dir,
                cheek_gap=0.034,
                cheek_thick=0.014,
                cheek_depth=0.056,
                cheek_height=0.060,
                pin_radius=0.011,
                mat_body=2,
                mat_pin=3,
                mat_collar=4,
            )

        # Flush curved lower continuation pad directly under each upper wrap-lug (Z=+0.015..+0.165 m)
        # Inner wall bites 45 mm inside R=1.25 m; outer face steps 2 mm under UpperWrapLug (zero Z-fighting)
        u_az = math.radians(az_deg)
        _add_curved_plate(
            bm,
            p.radius - 0.045,
            p.radius + 0.022,
            +0.015,
            +0.165,
            u_az,
            math.radians(5.2),
            arc_segments=12,
            bevel_edge=0.0022,
            mat_idx=0,
        )
        for d_az in (-3.4, +3.4):
            _add_radial_socket_bolt(
                bm,
                p.radius + 0.0215,
                u_az + math.radians(d_az),
                +0.055,
                bolt_r=0.0082,
                bolt_h=0.0046,
                mat_bolt=1,
                mat_recess=4,
            )

    return _finalize_mesh(name, bm, coll, m_list)


def _build_upper_wrap_lugs(
    p: ALRParams,
    coll: bpy.types.Collection,
    mats: dict[str, bpy.types.Material],
    *,
    name: str = "ALR25_UpperWrapLugs",
) -> bpy.types.Object:
    """Build forged upper CNC wrap-lugs hugging R=1.25 m up to Z=+0.34 m with rotary actuators."""
    bm = bmesh.new()
    m_list = [
        mats["Mat_Alum_CNC"],     # 0
        mats["Mat_Steel_Brushed"],  # 1
        mats["Mat_Ti_Dark"],      # 2
        mats["Mat_MoS2_Pin"],     # 3
    ]

    for az_deg in p.leg_azimuths_deg:
        az = math.radians(az_deg)
        ca, sa = math.cos(az), math.sin(az)
        r_dir = Vector((ca, sa, 0.0))
        tan_dir = Vector((-sa, ca, 0.0))
        up = Vector((0.0, 0.0, 1.0))

        # Contoured curved wrap-saddle hugging tank wall R=1.25 m (0.0 mm gap)
        _add_curved_plate(
            bm,
            p.radius - 0.010,
            p.radius + 0.024,
            +0.085,
            p.wrap_lug_h + 0.115,
            az,
            math.radians(5.4),
            arc_segments=12,
            bevel_edge=0.0025,
            mat_idx=0,
        )

        # 6 recessed socket-head structural bolts along saddle flanks
        for d_az in (-3.8, +3.8):
            for bz in (0.14, 0.28, 0.41):
                _add_radial_socket_bolt(
                    bm,
                    p.radius + 0.0235,
                    az + math.radians(d_az),
                    bz,
                    bolt_r=0.0085,
                    bolt_h=0.0048,
                    mat_bolt=1,
                    mat_recess=2,
                )

        # Forged twin hinge cheeks projecting out to Anchor A (R_a = 1.295, Z = 0.340)
        a_pt = Vector((p.r_a * ca, p.r_a * sa, p.wrap_lug_h))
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
        )

        # Side-mounted brushless rotary deployment actuator drum (+tan cheek)
        act_rot = Matrix((up, r_dir, tan_dir)).transposed().to_4x4()
        drum_pos = a_pt + tan_dir * 0.068
        xf_drum = Matrix.Translation(drum_pos) @ act_rot
        _add_chamfered_cylinder(bm, 0.045, 0.0, 0.052, chamfer=0.004, segments=28, matrix=xf_drum, mat_idx=2)
        _add_chamfered_cylinder(bm, 0.037, 0.050, 0.066, chamfer=0.003, segments=28, matrix=xf_drum, mat_idx=0)
        # 4 tiny socket screws on actuator end-cap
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
            )

        # Opposite-side MoS2 bearing retainer cap (-tan cheek)
        cap_pos = a_pt - tan_dir * 0.068
        _add_chamfered_cylinder(
            bm,
            0.033,
            -0.018,
            0.0,
            chamfer=0.003,
            segments=24,
            matrix=Matrix.Translation(cap_pos) @ act_rot,
            mat_idx=2,
        )

    return _finalize_mesh(name, bm, coll, m_list)


# ---------------------------------------------------------------------------
# Animated telescoping leg meshes (clean aerospace barrel, 1 Kapton band, zero flex-coil)
# ---------------------------------------------------------------------------


def _build_upper_leg_mesh(
    name: str,
    p: ALRParams,
    coll: bpy.types.Collection,
    mats: dict[str, bpy.types.Material],
) -> bpy.types.Object:
    """Upper gooseneck clevis + clean dark-anodized titanium outer barrel (zero extra gold)."""
    bm = bmesh.new()
    m_list = [
        mats["Mat_Ti_Dark"],       # 0
        mats["Mat_Alum_CNC"],      # 1
        mats["Mat_Steel_Brushed"], # 2
        mats["Mat_MoS2_Pin"],      # 3
        mats["Mat_Ti_Mid"],        # 4
    ]
    e = p.clevis_axis_offset

    # Upper forged clevis knuckle wrapping Anchor A at (0, 0, 0)
    pin_rot = Matrix.Rotation(math.radians(90.0), 4, "X")
    _add_chamfered_cylinder(bm, 0.032, -0.034, +0.034, chamfer=0.004, segments=28, matrix=pin_rot, mat_idx=1)
    _add_chamfered_cylinder(bm, 0.022, -0.036, +0.036, chamfer=0.002, segments=24, matrix=pin_rot, mat_idx=3)

    # Machined angled gooseneck linking (0,0,0) -> (e, 0, upper_tube_start)
    neck_mid = (0.5 * e, 0.0, 0.5 * p.upper_tube_start + 0.01)
    neck_tilt = math.atan2(e, p.upper_tube_start)
    _add_box(
        bm,
        (0.056, 0.060, p.upper_tube_start + 0.036),
        neck_mid,
        rot_mat=Matrix.Rotation(neck_tilt, 4, "Y"),
        bevel=0.005,
        bevel_segments=2,
        mat_idx=1,
    )

    # Upper fixed dark-anodized titanium barrel along x = e, z in [upper_tube_start, upper_tube_end]
    m_axis = Matrix.Translation(Vector((e, 0.0, 0.0)))
    _add_chamfered_cylinder(
        bm, 0.047, p.upper_tube_start, p.upper_tube_end, chamfer=0.004, segments=36, mat_idx=0, matrix=m_axis
    )
    # Upper CNC clamp collar with 6 recessed radial socket screws
    _add_chamfered_cylinder(
        bm,
        0.054,
        p.upper_tube_start,
        p.upper_tube_start + 0.056,
        chamfer=0.0045,
        segments=36,
        mat_idx=1,
        matrix=m_axis,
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
    )
    # Subtle machined mid-barrel titanium stiffening band (clean monochrome contrast, zero gold)
    _add_chamfered_cylinder(
        bm,
        0.050,
        p.upper_tube_start + 0.120,
        p.upper_tube_start + 0.155,
        chamfer=0.003,
        segments=36,
        mat_idx=4,
        matrix=m_axis,
    )
    # Lower brushed-stainless guide bushing collar at end of upper tube
    _add_chamfered_cylinder(
        bm, 0.051, p.upper_tube_end - 0.040, p.upper_tube_end, chamfer=0.0035, segments=36, mat_idx=2, matrix=m_axis
    )

    return _finalize_mesh(name, bm, coll, m_list)


def _build_mid_sleeve_mesh(
    name: str,
    p: ALRParams,
    coll: bpy.types.Collection,
    mats: dict[str, bpy.types.Material],
) -> bpy.types.Object:
    """Mid sliding titanium barrel + ONE restrained Kapton band + tight 16-rib stainless bellows + Collar C.

    Origin sits at Collar C ``(0, 0, 0)``. Spans ``[-mid_sleeve_up, +mid_sleeve_down]`` along +Z.
    """
    bm = bmesh.new()
    m_list = [
        mats["Mat_Ti_Dark"],       # 0
        mats["Mat_Steel_Brushed"], # 1
        mats["Mat_Kapton_Gold"],   # 2 (ONE single restrained band per leg!)
        mats["Mat_Alum_CNC"],      # 3
        mats["Mat_MoS2_Pin"],      # 4
    ]

    # Main mid-sleeve dark-anodized titanium outer barrel
    _add_chamfered_cylinder(
        bm, 0.057, -p.mid_sleeve_up, +p.mid_sleeve_down, chamfer=0.004, segments=36, mat_idx=0
    )
    # Upper machined CNC wiper gland collar + 6 radial socket screws
    _add_chamfered_cylinder(
        bm, 0.0635, -p.mid_sleeve_up, -p.mid_sleeve_up + 0.046, chamfer=0.005, segments=36, mat_idx=3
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
    )

    # ONE single restrained crinkled amber-gold Kapton thermal band (40 mm narrow)
    # framed tightly by slim dark titanium retention clamp rings
    _add_chamfered_cylinder(bm, 0.0615, -0.349, -0.340, chamfer=0.002, segments=36, mat_idx=0)
    _add_chamfered_cylinder(bm, 0.0598, -0.340, -0.300, chamfer=0.002, segments=48, mat_idx=2)
    _add_chamfered_cylinder(bm, 0.0615, -0.300, -0.291, chamfer=0.002, segments=36, mat_idx=0)

    # Crisp tight 16-rib corrugated stainless-steel dust-bellows collar (z in [-0.282, -0.066])
    _add_chamfered_cylinder(bm, 0.0615, -0.290, -0.280, chamfer=0.002, segments=40, mat_idx=1)
    n_ribs = 16
    z_b0, z_b1 = -0.280, -0.066
    samples_per_rib = 6
    bellows_prof: list[tuple[float, float]] = [(0.057, z_b0)]
    total_samples = n_ribs * samples_per_rib
    for i in range(total_samples + 1):
        u = i / float(total_samples)
        z = z_b0 + (z_b1 - z_b0) * u
        wave = 0.5 - 0.5 * math.cos(2.0 * math.pi * n_ribs * u)
        # Sharpened stainless convolution crest for crisp metallic specular gleam
        r = 0.0575 + 0.0092 * (wave ** 0.82)
        bellows_prof.append((r, z))
    bellows_prof.append((0.057, z_b1))
    _add_revolved_profile(bm, bellows_prof, segments=48, closed_loop=False, mat_idx=1)
    _add_chamfered_cylinder(bm, 0.0615, -0.068, -0.058, chamfer=0.002, segments=40, mat_idx=1)

    # Heavy CNC Collar C boss at z = 0 + 4 radial socket screws
    _add_chamfered_cylinder(bm, 0.068, -0.054, +0.054, chamfer=0.006, segments=32, mat_idx=3)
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
    )

    # Clean dark-titanium & stainless lower piston wiper gland (NO gold!)
    _add_chamfered_cylinder(bm, 0.061, +0.054, +0.094, chamfer=0.004, segments=36, mat_idx=0)
    _add_chamfered_cylinder(bm, 0.052, +0.092, +p.mid_sleeve_down + 0.014, chamfer=0.004, segments=32, mat_idx=1)
    _add_chamfered_cylinder(bm, 0.044, +p.mid_sleeve_down + 0.012, +p.mid_sleeve_down + 0.024, chamfer=0.003, segments=32, mat_idx=0)

    # Twin lateral Heim-joint clevis ears at (x = +collar_ear_n, y = +/-collar_ear_y, z = 0)
    for sign in (-1.0, 1.0):
        _add_box(
            bm,
            (0.046, 0.036, 0.054),
            (0.5 * p.collar_ear_n + 0.006, sign * (p.collar_ear_y - 0.016), 0.0),
            bevel=0.004,
            bevel_segments=2,
            mat_idx=3,
        )
        for dz in (-0.018, +0.018):
            _add_box(
                bm,
                (0.040, 0.038, 0.012),
                (p.collar_ear_n, sign * p.collar_ear_y, dz),
                bevel=0.0028,
                bevel_segments=2,
                mat_idx=0,
            )
        _add_chamfered_cylinder(
            bm,
            0.0095,
            -0.029,
            +0.029,
            chamfer=0.0018,
            segments=20,
            matrix=Matrix.Translation(Vector((p.collar_ear_n, sign * p.collar_ear_y, 0.0))),
            mat_idx=4,
        )

    return _finalize_mesh(name, bm, coll, m_list)


def _build_inner_piston_mesh(
    name: str,
    p: ALRParams,
    coll: bpy.types.Collection,
    mats: dict[str, bpy.types.Material],
) -> bpy.types.Object:
    """Mirror-chrome inner piston rod + clean dark-Ti stop collar + ankle fork & ball-joint."""
    bm = bmesh.new()
    m_list = [
        mats["Mat_Chrome_Piston"], # 0
        mats["Mat_Alum_CNC"],      # 1
        mats["Mat_Ti_Mid"],        # 2
        mats["Mat_MoS2_Pin"],      # 3
        mats["Mat_Ti_Dark"],       # 4
        mats["Mat_Steel_Brushed"], # 5
    ]

    # Mirror-chrome inner telescoping piston rod extending back up to -inner_rod_length
    _add_chamfered_cylinder(bm, 0.036, -p.inner_rod_length, -0.072, chamfer=0.003, segments=36, mat_idx=0)
    # Clean machined dark-titanium lower stop collar with 4 recessed radial socket screws (no gold)
    _add_chamfered_cylinder(bm, 0.0465, -0.104, -0.070, chamfer=0.004, segments=32, mat_idx=4)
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
    )

    # Forged CNC ankle fork yoke embracing the spherical ball-joint at (0, 0, 0)
    _add_chamfered_cylinder(bm, 0.042, -0.070, -0.044, chamfer=0.004, segments=32, mat_idx=1)
    for sign in (-1.0, 1.0):
        _add_box(
            bm,
            (0.050, 0.016, 0.074),
            (0.0, sign * 0.042, -0.016),
            bevel=0.0035,
            bevel_segments=2,
            mat_idx=1,
        )
    # Transverse MoS2-lubricated titanium ankle pin + retaining end-cap washers
    pin_rot = Matrix.Rotation(math.radians(90.0), 4, "X")
    _add_chamfered_cylinder(bm, 0.012, -0.057, +0.057, chamfer=0.002, segments=20, matrix=pin_rot, mat_idx=3)
    for sign in (-1.0, 1.0):
        z0 = sign * 0.050
        z1 = sign * 0.055
        _add_chamfered_cylinder(
            bm, 0.017, min(z0, z1), max(z0, z1), chamfer=0.0015, segments=20, matrix=pin_rot, mat_idx=4
        )

    # Captive spherical titanium ankle ball-joint centered at exact Tip (0, 0, 0)
    _add_sphere(bm, 0.038, (0.0, 0.0, 0.0), u_segments=32, v_segments=20, mat_idx=2)

    return _finalize_mesh(name, bm, coll, m_list)


def _build_brace_outer_mesh(
    name: str,
    p: ALRParams,
    coll: bpy.types.Collection,
    mats: dict[str, bpy.types.Material],
) -> bpy.types.Object:
    """Clean outer side-strut dark titanium barrel (pinned at B1/B2 at Z=0; ZERO gold bands)."""
    bm = bmesh.new()
    m_list = [
        mats["Mat_Ti_Dark"],       # 0
        mats["Mat_Steel_Brushed"], # 1
        mats["Mat_Ti_HeatTint"],   # 2 (lower Heim rod-end near engine plume)
        mats["Mat_Alum_CNC"],      # 3
    ]

    c_end = p.brace_clevis_end
    l_out = p.brace_outer_len
    # Heim rod-end eye at origin (0, 0, 0)
    _add_sphere(bm, 0.017, (0.0, 0.0, 0.0), u_segments=20, v_segments=14, mat_idx=2)
    _add_chamfered_cylinder(bm, 0.013, 0.012, c_end + 0.008, chamfer=0.002, segments=20, mat_idx=1)
    # Hex jam nut + chamfered shoulder transition
    _add_chamfered_cylinder(bm, 0.023, c_end, c_end + 0.022, chamfer=0.0025, segments=6, mat_idx=3)
    # Clean dark hard-anodized titanium outer barrel
    _add_chamfered_cylinder(bm, 0.0205, c_end + 0.020, c_end + l_out, chamfer=0.003, segments=28, mat_idx=0)
    # Subtle machined titanium stiffening band mid-tube (monochrome, zero gold)
    _add_chamfered_cylinder(
        bm, 0.0225, c_end + 0.065, c_end + 0.095, chamfer=0.0025, segments=28, mat_idx=3
    )
    # Crisp CNC + stainless mouth wiper gland collar
    _add_chamfered_cylinder(
        bm, 0.0245, c_end + l_out - 0.030, c_end + l_out + 0.006, chamfer=0.003, segments=28, mat_idx=3
    )
    _add_chamfered_cylinder(
        bm, 0.0185, c_end + l_out + 0.004, c_end + l_out + 0.014, chamfer=0.002, segments=24, mat_idx=1
    )

    return _finalize_mesh(name, bm, coll, m_list)


def _build_brace_inner_mesh(
    name: str,
    p: ALRParams,
    coll: bpy.types.Collection,
    mats: dict[str, bpy.types.Material],
) -> bpy.types.Object:
    """Inner side-strut mirror-chrome piston rod (pinned at C1/C2 at Z=0, extending along +Z)."""
    bm = bmesh.new()
    m_list = [
        mats["Mat_Chrome_Piston"], # 0
        mats["Mat_Steel_Brushed"], # 1
        mats["Mat_Alum_CNC"],      # 2
    ]

    c_end = p.brace_clevis_end
    l_in = p.brace_inner_len
    _add_sphere(bm, 0.016, (0.0, 0.0, 0.0), u_segments=20, v_segments=14, mat_idx=1)
    _add_chamfered_cylinder(bm, 0.0145, 0.012, c_end + 0.012, chamfer=0.002, segments=20, mat_idx=2)
    _add_chamfered_cylinder(bm, 0.013, c_end + 0.008, c_end + l_in, chamfer=0.002, segments=24, mat_idx=0)

    return _finalize_mesh(name, bm, coll, m_list)


# ---------------------------------------------------------------------------
# 4 Upgraded Selectable Footpad Variants (sole at local z = -footpad_ankle_h)
# ---------------------------------------------------------------------------


def _build_footpad_1_saucer(
    name: str,
    p: ALRParams,
    coll: bpy.types.Collection,
    mats: dict[str, bpy.types.Material],
) -> list[bpy.types.Object]:
    """#1 Ribbed Saucer — 64-seg curved spun 7075 dish, 10 tapered/filleted ribs, recessed bolts."""
    bm = bmesh.new()
    m_list = [
        mats["Mat_Alum_Pad"],      # 0 (weathered spun 7075 dish & ribs)
        mats["Mat_Ti_Mid"],        # 1 (central titanium ball-joint yoke collar)
        mats["Mat_Steel_Brushed"], # 2 (recessed socket-head bolts)
        mats["Mat_Ti_Dark"],       # 3 (bolt counterbores)
    ]
    z_sole = -p.footpad_ankle_h  # -0.072 m
    r_pad = p.footpad_radius  # 0.23 m

    # Smooth curved spun-aluminum bowl profile with rolled ski lip (64 radial segments)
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
    _add_revolved_profile(bm, profile, segments=64, closed_loop=True, mat_idx=0)

    # Chamfered central titanium ball-joint socket collar
    _add_chamfered_cylinder(bm, 0.047, z_sole + 0.020, z_sole + 0.056, chamfer=0.005, segments=36, mat_idx=1)

    # 10 smoothly tapered & filleted radial stiffening ribs sloping from hub into outer ski rim
    n_ribs = 10
    for i in range(n_ribs):
        ang = (2.0 * math.pi * i) / n_ribs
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
            bevel=0.0022,
            mat_idx=0,
        )

    # 6 recessed socket-head bolt counterbores around the central hub flange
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
        )

    return [_finalize_mesh(name, bm, coll, m_list)]


def _add_chamfered_octagon_prism(
    bm: bmesh.types.BMesh,
    radii_z: Sequence[tuple[float, float]],
    *,
    corner_chamfer_frac: float = 0.14,
    phase_rad: float = math.radians(22.5),
    mat_idx: int = 0,
) -> None:
    """Build a crisp 16-vertex chamfered-corner octagonal CNC plate by lofting ``(r, z)`` rings."""
    rings: list[list[bmesh.types.BMVert]] = []
    # Compute unit 16-vertex chamfered octagon loop once
    base_oct: list[tuple[float, float]] = [
        (math.cos(phase_rad + 2.0 * math.pi * i / 8.0), math.sin(phase_rad + 2.0 * math.pi * i / 8.0))
        for i in range(8)
    ]
    chamfer_loop: list[tuple[float, float]] = []
    f = corner_chamfer_frac
    for i in range(8):
        p_prev = base_oct[(i - 1) % 8]
        p_curr = base_oct[i]
        p_next = base_oct[(i + 1) % 8]
        c0 = (p_curr[0] + (p_prev[0] - p_curr[0]) * f, p_curr[1] + (p_prev[1] - p_curr[1]) * f)
        c1 = (p_curr[0] + (p_next[0] - p_curr[0]) * f, p_curr[1] + (p_next[1] - p_curr[1]) * f)
        chamfer_loop.append(c0)
        chamfer_loop.append(c1)

    n_seg = len(chamfer_loop)
    for r, z in radii_z:
        rings.append([bm.verts.new(Vector((r * ux, r * uy, z))) for ux, uy in chamfer_loop])

    faces: list[bmesh.types.BMFace] = []
    n_rings = len(rings)
    for i in range(n_rings):
        r0 = rings[i]
        r1 = rings[(i + 1) % n_rings]
        for s in range(n_seg):
            sn = (s + 1) % n_seg
            try:
                faces.append(bm.faces.new((r0[s], r0[sn], r1[sn], r1[s])))
            except ValueError:
                pass
    _set_faces_mat(faces, mat_idx)


def _add_deformed_rubber_boot(
    bm: bmesh.types.BMesh,
    *,
    z_sole: float,
    segments: int = 64,
    n_pleats: int = 5,
    samples_per_pleat: int = 12,
    mat_idx: int = 0,
) -> None:
    """Build an organically bent, asymmetrically deformed molded EPDM rubber CV-boot.

    Follows a smooth curved S-axis from the flat horizontal base retaining flange up into
    the 45-deg tilted ankle-fork shank (verified zero ring-reversals & +3.75 mm fork clearance),
    pinching pleats tightly on the inner compression side (-X), stretching them on the outer
    tension side (+X), and adding subtle asymmetric organic buckling ripples plus twin
    vertical mold-parting seam beads.
    """
    s45 = math.sqrt(0.5)
    u_shaft = Vector((-s45, 0.0, +s45))

    p0 = Vector((0.0, 0.0, z_sole + 0.039))
    p1 = u_shaft * 0.0595

    rings: list[list[bmesh.types.BMVert]] = []

    def _append_horizontal_ring(r_val: float, z_val: float) -> None:
        ring: list[bmesh.types.BMVert] = []
        for s in range(segments):
            ang = (2.0 * math.pi * s) / segments
            ring.append(bm.verts.new(Vector((r_val * math.cos(ang), r_val * math.sin(ang), z_val))))
        rings.append(ring)

    def _append_shaft_ring(d_val: float, r_val: float) -> None:
        ex = Vector((+s45, 0.0, +s45))
        ey = Vector((0.0, 1.0, 0.0))
        ctr = u_shaft * d_val
        ring: list[bmesh.types.BMVert] = []
        for s in range(segments):
            ang = (2.0 * math.pi * s) / segments
            pt = ctr + ex * (r_val * math.cos(ang)) + ey * (r_val * math.sin(ang))
            ring.append(bm.verts.new(pt))
        rings.append(ring)

    # Lower molded elastomer flange tucked cleanly under the bolted titanium retaining ring
    _append_horizontal_ring(0.114, z_sole + 0.034)
    _append_horizontal_ring(0.114, z_sole + 0.037)
    _append_horizontal_ring(0.105, z_sole + 0.0385)

    total_pts = n_pleats * samples_per_pleat
    for i in range(total_pts + 1):
        u = i / float(total_pts)
        s_curve = u * u * (3.0 - 2.0 * u)
        cx = p0.x + (p1.x - p0.x) * (0.68 * u + 0.32 * s_curve) - 0.0040 * math.sin(math.pi * u)
        cz = p0.z + (p1.z - p0.z) * u + 0.0045 * math.sin(math.pi * u)
        center = Vector((cx, 0.0, cz))

        # Stiffness-matched progressive tilt (gentle at wide base -> 45 deg at narrow neck)
        tilt = (0.25 * math.pi) * (0.70 * u + 0.30 * u * u)
        ct_t, st_t = math.cos(tilt), math.sin(tilt)
        n_ring = Vector((-st_t, 0.0, ct_t))
        e_x = Vector((ct_t, 0.0, st_t))
        e_y = Vector((0.0, 1.0, 0.0))

        # Smooth S-taper keeping +3.75 mm clearance around internal ball-joint & fork cheeks
        if u <= 0.91:
            t_s = u / 0.91
            sc = t_s * t_s * (3.0 - 2.0 * t_s)
            r_mid = 0.098 + (0.061 - 0.098) * (0.60 * t_s + 0.40 * sc)
        else:
            t_n = (u - 0.91) / 0.09
            sn = t_n * t_n * (3.0 - 2.0 * t_n)
            r_mid = 0.061 + (0.0462 - 0.061) * sn

        env = math.sin(math.pi * u)
        pleat_env = math.sin(math.pi * min(1.0, u / 0.91)) if u < 0.91 else 0.0
        amp_base = (0.0135 + (0.0075 - 0.0135) * u) * (0.20 + 0.80 * pleat_env) if u < 0.91 else 0.0

        ring: list[bmesh.types.BMVert] = []
        for s in range(segments):
            theta = (2.0 * math.pi * s) / segments
            ct = math.cos(theta)
            st = math.sin(theta)

            # Shear-skewed bellows phase + compressed inner (-X) vs stretched outer (+X) folds
            u_pleat = u + 0.014 * ct * pleat_env
            raw_w = 0.5 - 0.5 * math.cos(2.0 * math.pi * n_pleats * (u_pleat / 0.91)) if u < 0.91 else 0.0
            wave = raw_w ** 0.84 if u < 0.91 else 0.0

            # Subtle asymmetric organic buckling/creasing + twin mold-parting seam ridge at +/-Y
            buckle_r = (
                0.0018 * math.cos(2.0 * theta + 0.35)
                + 0.0012 * math.sin(3.0 * theta - 0.55)
                + 0.0008 * math.cos(5.0 * theta + 2.2 * u)
            ) * pleat_env * (0.40 + 0.60 * wave)
            buckle_ax = (
                0.0005 * math.cos(2.0 * theta - 0.25)
                + 0.0003 * math.sin(3.0 * theta + 0.40)
            ) * pleat_env
            seam_rib = 0.0009 * math.exp(-((ct / 0.055) ** 2)) * (0.35 + 0.65 * env)

            # Compression side (-X) bulges deeper outward; tension side (+X) pulls smoother/tauter
            r_pt = r_mid + amp_base * (1.0 - 0.24 * ct * pleat_env) * wave + buckle_r + seam_rib
            pt = center + e_x * (r_pt * ct) + e_y * (r_pt * st) + n_ring * buckle_ax
            ring.append(bm.verts.new(pt))
        rings.append(ring)

    # Upper molded rubber neck cuff seated snugly under the stainless hose clamp (d = 0.060..0.0695)
    _append_shaft_ring(0.0610, 0.0462)
    _append_shaft_ring(0.0645, 0.0460)
    _append_shaft_ring(0.0680, 0.0458)
    _append_shaft_ring(0.0695, 0.0432)
    _append_shaft_ring(0.0695, 0.0418)

    faces: list[bmesh.types.BMFace] = []
    for i in range(len(rings) - 1):
        r0 = rings[i]
        r1 = rings[i + 1]
        for s in range(segments):
            sn = (s + 1) % segments
            try:
                faces.append(bm.faces.new((r0[s], r0[sn], r1[sn], r1[s])))
            except ValueError:
                pass
    _set_faces_mat(faces, mat_idx)


def _build_footpad_3_octagonal(
    name: str,
    p: ALRParams,
    coll: bpy.types.Collection,
    mats: dict[str, bpy.types.Material],
) -> list[bpy.types.Object]:
    """#3 Octagonal Dust-Boot — sharp CNC pocketed octagon + deformed bent EPDM boot & hose clamp."""
    z_sole = -p.footpad_ankle_h  # -0.072 m
    r_oct = p.footpad_radius + 0.016  # 0.246 m sharp geometric octagon circumradius

    # ------------------------------------------------------------------
    # Object A: Crisp machined CNC octagonal aluminum plate & clamp hardware
    # ------------------------------------------------------------------
    bm_plate = bmesh.new()
    m_plate = [
        mats["Mat_Alum_Pad"],      # 0 (machined sharp-beveled octagonal CNC plate & bosses)
        mats["Mat_Steel_Brushed"], # 1 (countersunk socket-head bolts & stainless hose clamp)
        mats["Mat_Ti_Dark"],       # 2 (retaining flange, cleats, counterbores, pocket liners)
    ]

    # Sharp 8-sided CNC octagon with raised outer rim & recessed perimeter lightening floor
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

    # Central raised CNC circular boss island supporting the bolted boot retention flange
    _add_chamfered_cylinder(
        bm_plate, 0.138, z_sole + 0.020, z_sole + 0.036, chamfer=0.0032, segments=64, mat_idx=0
    )

    # 8 radial CNC corner bolt bosses (carving 8 crisp recessed perimeter lightening pockets)
    # Trimmed cleanly inside the octagonal inner rim wall (x = 0.130..0.222 m) and stepped 1.2 mm
    # below the z_sole+0.036 rim top (z = 0.0180..0.0348 m) for zero corner overhang & zero Z-fighting.
    for i in range(8):
        ang_corner = math.radians(22.5) + (2.0 * math.pi * i) / 8.0
        rot_corner = Matrix.Rotation(ang_corner, 4, "Z")
        x_boss_in = 0.130
        x_boss_out = 0.222
        r_boss_mid = 0.5 * (x_boss_in + x_boss_out)
        boss_len = x_boss_out - x_boss_in
        _add_box(
            bm_plate,
            (boss_len, 0.046, 0.0168),
            (r_boss_mid * math.cos(ang_corner), r_boss_mid * math.sin(ang_corner), z_sole + 0.0264),
            rot_mat=rot_corner,
            bevel=0.0022,
            bevel_segments=2,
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
        )

        # Flat-face recessed pocket detail boss + chunky underside traction cleat
        c_ang = (2.0 * math.pi * i) / 8.0
        rot_flat = Matrix.Rotation(c_ang, 4, "Z")
        _add_box(
            bm_plate,
            (0.022, 0.060, 0.0032),
            (0.175 * math.cos(c_ang), 0.175 * math.sin(c_ang), z_sole + 0.0225),
            rot_mat=rot_flat,
            bevel=0.0010,
            mat_idx=2,
        )
        r_cleat = r_oct * math.cos(math.radians(22.5)) - 0.018
        _add_box(
            bm_plate,
            (0.032, 0.104, 0.011),
            (r_cleat * math.cos(c_ang), r_cleat * math.sin(c_ang), z_sole + 0.0045),
            rot_mat=rot_flat,
            bevel=0.0025,
            bevel_segments=2,
            mat_idx=2,
        )

    # Bolted circular titanium boot retaining flange ring + 8 countersunk socket screws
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
        segments=64,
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
        )

    # Upper machined stainless hose-clamp / bolted pinch band coaxial with tilted 45-deg neck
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
            (0.0504, -0.0040),
            (0.0504, -0.0020),
            (0.0512, -0.0015),
            (0.0512, +0.0015),
            (0.0504, +0.0020),
            (0.0504, +0.0040),
            (0.0496, +0.0055),
            (0.0452, +0.0055),
        ],
        segments=48,
        closed_loop=True,
        mat_idx=1,
        matrix=xf_clamp,
    )

    # Bolted pinch-clamp lug ears & tangent tension screw on visible front-outward side
    ang_lug = math.radians(26.0)
    xf_lug = xf_clamp @ Matrix.Rotation(ang_lug, 4, "Z")
    lug_rot = xf_lug.to_3x3().to_4x4()
    for side in (-1.0, 1.0):
        ear_pos = xf_lug @ Vector((0.0555, side * 0.0058, 0.0))
        _add_box(
            bm_plate,
            (0.017, 0.0052, 0.0115),
            (ear_pos.x, ear_pos.y, ear_pos.z),
            rot_mat=lug_rot,
            bevel=0.0014,
            mat_idx=1,
        )
    # Clamping tension bolt & barrel nut spanning the pinch gap
    pinch_axis_rot = xf_lug @ Matrix.Rotation(math.radians(-90.0), 4, "X")
    xf_pinch_bolt = Matrix.Translation(xf_lug @ Vector((0.0585, 0.0, 0.0))) @ pinch_axis_rot.to_3x3().to_4x4()
    _add_chamfered_cylinder(
        bm_plate, 0.0030, -0.0115, +0.0115, chamfer=0.0006, segments=16, matrix=xf_pinch_bolt, mat_idx=2
    )
    _add_chamfered_cylinder(
        bm_plate, 0.0052, +0.0086, +0.0142, chamfer=0.0010, segments=16, matrix=xf_pinch_bolt, mat_idx=1
    )
    _add_cylinder(
        bm_plate, 0.0028, 0.0026, +0.0138, +0.0146, segments=6, matrix=xf_pinch_bolt, mat_idx=2
    )

    plate_obj = _finalize_mesh(f"{name}_Plate", bm_plate, coll, m_plate, use_edge_split=True)

    # ------------------------------------------------------------------
    # Object B: Deformed bent 64-segment molded EPDM rubber CV-boot
    #           (NO EdgeSplit modifier + Subdivision Surface level 2!)
    # ------------------------------------------------------------------
    bm_boot = bmesh.new()
    m_boot = [mats["Mat_Rubber_EPDM"]]
    _add_deformed_rubber_boot(bm_boot, z_sole=z_sole, segments=64, n_pleats=5, samples_per_pleat=12, mat_idx=0)
    boot_obj = _finalize_mesh(
        f"{name}_Boot",
        bm_boot,
        coll,
        m_boot,
        use_edge_split=False,
        subsurf_levels=2,
    )
    return [plate_obj, boot_obj]


def _build_footpad_4_trilobe(
    name: str,
    p: ALRParams,
    coll: bpy.types.Collection,
    mats: dict[str, bpy.types.Material],
) -> list[bpy.types.Object]:
    """#4 Tri-Lobe Rocker Claw — preserved silhouette with smooth bevels, pin caps & curved sled toes."""
    bm = bmesh.new()
    m_list = [
        mats["Mat_Ti_Mid"],        # 0 (forged titanium Y-yoke & side rails)
        mats["Mat_Alum_Pad"],      # 1 (articulated aluminum sled sole plates)
        mats["Mat_MoS2_Pin"],      # 2 (knuckle hinge pins)
        mats["Mat_Ti_Dark"],       # 3 (hinge knuckles, pin caps & counterbores)
        mats["Mat_Steel_Brushed"], # 4 (socket-head bolts)
    ]
    z_sole = -p.footpad_ankle_h  # -0.072 m

    # Central forged titanium Y-yoke hub & socket cup
    _add_chamfered_cylinder(bm, 0.065, z_sole + 0.016, z_sole + 0.044, chamfer=0.006, segments=32, mat_idx=0)
    _add_chamfered_cylinder(bm, 0.047, z_sole + 0.040, z_sole + 0.060, chamfer=0.0045, segments=32, mat_idx=3)

    # 3 recessed socket bolts between the Y-yoke arms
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
        )

    # 3 articulated rocker sled toes at 0, 120, 240 deg
    for k in range(3):
        ang = math.radians(120.0 * k)
        ca, sa = math.cos(ang), math.sin(ang)
        r_dir = Vector((ca, sa, 0.0))
        tan_dir = Vector((-sa, ca, 0.0))
        up = Vector((0.0, 0.0, 1.0))
        rot_z = Matrix.Rotation(ang, 4, "Z")

        # Y-yoke arm with smooth 2-segment bevel
        _add_box(
            bm,
            (0.070, 0.056, 0.028),
            (0.068 * ca, 0.068 * sa, z_sole + 0.030),
            rot_mat=rot_z,
            bevel=0.0045,
            bevel_segments=2,
            mat_idx=0,
        )

        # Toe hinge knuckle, MoS2 hinge pin, and recessed bearing end-cap washers
        pin_rot = Matrix((up, r_dir, tan_dir)).transposed().to_4x4()
        knuckle_pos = Vector((0.105 * ca, 0.105 * sa, z_sole + 0.026))
        xf_kn = Matrix.Translation(knuckle_pos) @ pin_rot
        _add_chamfered_cylinder(bm, 0.0175, -0.037, +0.037, chamfer=0.003, segments=24, matrix=xf_kn, mat_idx=3)
        _add_chamfered_cylinder(bm, 0.0095, -0.047, +0.047, chamfer=0.0018, segments=20, matrix=xf_kn, mat_idx=2)
        for side in (-1.0, 1.0):
            z0 = side * 0.037
            z1 = side * 0.043
            _add_chamfered_cylinder(
                bm, 0.0145, min(z0, z1), max(z0, z1), chamfer=0.0015, segments=20, matrix=xf_kn, mat_idx=0
            )

        # Articulated sled sole plate (smooth 2-segment bevels)
        _add_box(
            bm,
            (0.140, 0.106, 0.018),
            (0.163 * ca, 0.163 * sa, z_sole + 0.009),
            rot_mat=rot_z,
            bevel=0.0045,
            bevel_segments=2,
            mat_idx=1,
        )
        # Twin raised beveled side rails along each rocker toe
        for side in (-1.0, 1.0):
            rail_pos = Vector((0.166 * ca, 0.166 * sa, z_sole + 0.024)) + tan_dir * (side * 0.044)
            _add_box(
                bm,
                (0.130, 0.015, 0.020),
                (rail_pos.x, rail_pos.y, rail_pos.z),
                rot_mat=rot_z,
                bevel=0.0035,
                bevel_segments=2,
                mat_idx=0,
            )

        # Smoothly rounded curved upturned ski-tip sled toe (6-point curved profile extruded along Y)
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
        _add_extruded_xz_polygon(
            bm,
            toe_xz,
            -0.052,
            +0.052,
            matrix=rot_z,
            bevel=0.0028,
            bevel_segments=2,
            mat_idx=1,
        )

    return [_finalize_mesh(name, bm, coll, m_list)]


def _add_chamfered_square_prism(
    bm: bmesh.types.BMesh,
    outer_half_size: float,
    outer_chamfer: float,
    inset_z_profile: Sequence[tuple[float, float]],
    *,
    mat_idx: int = 0,
) -> None:
    """Loft a crisp 45-deg chamfered square industrial plate with uniform wall thickness along all 8 faces."""
    rings: list[list[bmesh.types.BMVert]] = []
    # Uniform perpendicular inset d shifts h -> h - d and corner cut c -> c - (2 - sqrt(2)) * d
    k_cham = 2.0 - math.sqrt(2.0)  # ~0.585786

    for d_in, z in inset_z_profile:
        h = max(0.012, outer_half_size - d_in)
        c = max(0.006, min(h * 0.48, outer_chamfer - k_cham * d_in))
        pts_xy = [
            (+h, -h + c),
            (+h, +h - c),
            (+h - c, +h),
            (-h + c, +h),
            (-h, +h - c),
            (-h, -h + c),
            (-h + c, -h),
            (+h - c, -h),
        ]
        rings.append([bm.verts.new(Vector((x, y, z))) for x, y in pts_xy])

    faces: list[bmesh.types.BMFace] = []
    n_rings = len(rings)
    for i in range(n_rings):
        r0 = rings[i]
        r1 = rings[(i + 1) % n_rings]
        for s in range(8):
            sn = (s + 1) % 8
            try:
                faces.append(bm.faces.new((r0[s], r0[sn], r1[sn], r1[s])))
            except ValueError:
                pass
    _set_faces_mat(faces, mat_idx)


def _build_footpad_6_twinweb(
    name: str,
    p: ALRParams,
    coll: bpy.types.Collection,
    mats: dict[str, bpy.types.Material],
) -> list[bpy.types.Object]:
    """#6 Heavy Twin-Web — chamfered square industrial outrigger pad, 12 bolted clamps & I-beam pillow-blocks."""
    bm = bmesh.new()
    m_list = [
        mats["Mat_Alum_Pad"],      # 0 (heavy chamfered square industrial deck, ribs & bolted perimeter clamps)
        mats["Mat_Ti_Mid"],        # 1 (I-beam flange caps, pillow-block saddles, lightening rings)
        mats["Mat_Steel_Brushed"], # 2 (recessed socket-head bolts & bearing races)
        mats["Mat_Ti_Dark"],       # 3 (I-beam webs, bearing caps, cleats, recessed pocket plates, counterbores)
        mats["Mat_MoS2_Pin"],      # 4 (pillow-block pin journal ends)
    ]
    z_sole = -p.footpad_ankle_h  # -0.072 m
    hs = 0.195  # 0.390 m outer skirt (~0.38 m top rim) aligned cleanly with leg radial (+X) axis
    c0 = 0.048  # crisp 45-deg beveled corners (68 mm diagonal corner face)

    # 1. Heavy-duty chamfered square industrial expedition base plate with thick edge skirt & recessed deck
    sq_profile = [
        (0.175, z_sole),          # inner sole edge (covered by central saddle)
        (0.012, z_sole),          # flat heavy sole (h = 0.183 m)
        (0.000, z_sole + 0.010),  # 45-deg lower ski bevel up to thick armor edge skirt (h = 0.195 m)
        (0.000, z_sole + 0.026),  # vertical machined edge skirt (16 mm tall)
        (0.006, z_sole + 0.032),  # crisp top outer chamfer (h = 0.189 m -> 0.378 m top frame!)
        (0.032, z_sole + 0.032),  # wide 26 mm heavy square perimeter frame top rail (h = 0.163 m)
        (0.037, z_sole + 0.018),  # sloped inner pocket wall down to recessed deck (h = 0.158 m)
        (0.175, z_sole + 0.018),  # heavy recessed expedition deck floor
    ]
    _add_chamfered_square_prism(bm, hs, c0, sq_profile, mat_idx=0)

    # 2. 12 chunky bolted perimeter clamping blocks (4 angled 45-deg corners + 8 straight-edge clamps)
    #    Every block sits 4 mm proud of the z_sole+0.032 top rail (z in [z_sole+0.010, z_sole+0.036])
    #    for bold silhouette and zero coplanar faces.
    d_diag_blk = 0.228  # 45-deg corner skirt is at 0.2418 m -> spans 0.211..0.245 m (3 mm proud)
    for k in range(4):
        ang_c = math.radians(45.0 + 90.0 * k)
        ca, sa = math.cos(ang_c), math.sin(ang_c)
        rot_c = Matrix.Rotation(ang_c, 4, "Z")
        _add_box(
            bm,
            (0.034, 0.054, 0.026),
            (d_diag_blk * ca, d_diag_blk * sa, z_sole + 0.023),
            rot_mat=rot_c,
            bevel=0.0032,
            bevel_segments=2,
            mat_idx=0,
        )
        _add_socket_bolt(
            bm,
            (d_diag_blk * ca, d_diag_blk * sa, z_sole + 0.036),
            (0.0, 0.0, 1.0),
            bolt_r=0.0068,
            bolt_h=0.0044,
            mat_bolt=2,
            mat_recess=3,
        )
        # Heavy dark-Ti 45-deg corner underside traction cleat (strictly inside sole chamfer)
        _add_box(
            bm,
            (0.028, 0.048, 0.011),
            (0.210 * ca, 0.210 * sa, z_sole + 0.0025),
            rot_mat=rot_c,
            bevel=0.0022,
            bevel_segments=2,
            mat_idx=3,
        )

    # 8 straight-edge clamping blocks (2 per side at +/-0.076 m) + 4 centered dark-Ti recessed rim pocket plates
    for side_idx in range(4):
        ang_s = math.radians(90.0 * side_idx)
        ca, sa = math.cos(ang_s), math.sin(ang_s)
        tx, ty = -sa, ca
        rot_s = Matrix.Rotation(ang_s, 4, "Z")

        for off in (-0.076, +0.076):
            bx = 0.181 * ca + off * tx
            by = 0.181 * sa + off * ty
            _add_box(
                bm,
                (0.036, 0.054, 0.026),
                (bx, by, z_sole + 0.023),
                rot_mat=rot_s,
                bevel=0.0032,
                bevel_segments=2,
                mat_idx=0,
            )
            _add_socket_bolt(
                bm,
                (bx, by, z_sole + 0.036),
                (0.0, 0.0, 1.0),
                bolt_r=0.0068,
                bolt_h=0.0044,
                mat_bolt=2,
                mat_recess=3,
            )
            # Heavy underside perimeter traction tread cleat beneath each edge clamp
            cx = 0.164 * ca + off * tx
            cy = 0.164 * sa + off * ty
            _add_box(
                bm,
                (0.028, 0.050, 0.011),
                (cx, cy, z_sole + 0.0025),
                rot_mat=rot_s,
                bevel=0.0022,
                bevel_segments=2,
                mat_idx=3,
            )

        # Cleanly inset dark-Ti machined recessed pocket plate centered on each rim rail (zero clipping)
        _add_box(
            bm,
            (0.016, 0.068, 0.0042),
            (0.176 * ca, 0.176 * sa, z_sole + 0.0311),
            rot_mat=rot_s,
            bevel=0.0012,
            mat_idx=3,
        )

    # 3. Underside heavy ribbed traction tread bars (3 transverse cleats spanning the sole)
    for x_bar in (-0.105, 0.0, +0.105):
        _add_box(
            bm,
            (0.020, 0.250, 0.011),
            (x_bar, 0.0, z_sole + 0.0025),
            bevel=0.0022,
            bevel_segments=2,
            mat_idx=3,
        )

    # 4. Orthogonal structural deck stiffening ribs + 4 inset dark-Ti deck armor pocket plates
    #    All cleanly inside h <= 0.157 m and z_base = z_sole+0.017 (zero coplanar faces)
    for sign_y in (-1.0, 1.0):
        # Center transverse rib tying I-beam base flange into +/-Y square rim wall
        _add_box(
            bm,
            (0.018, 0.082, 0.015),
            (0.0, sign_y * 0.118, z_sole + 0.0245),
            bevel=0.0022,
            bevel_segments=2,
            mat_idx=0,
        )
        # Pair of outer transverse wing ribs tying I-beam ends into +/-Y rim wall
        for sx in (-1.0, 1.0):
            _add_box(
                bm,
                (0.015, 0.082, 0.013),
                (sx * 0.092, sign_y * 0.118, z_sole + 0.0235),
                bevel=0.0020,
                bevel_segments=2,
                mat_idx=0,
            )
            # Dark-Ti recessed pocket insert cleanly inset inside each deck quadrant
            _add_box(
                bm,
                (0.056, 0.052, 0.0040),
                (sx * 0.046, sign_y * 0.118, z_sole + 0.0185),
                bevel=0.0012,
                mat_idx=3,
            )

    # Twin longitudinal centerline ribs along +/-X linking central bridge saddle to +/-X rim walls
    for sx in (-1.0, 1.0):
        _add_box(
            bm,
            (0.112, 0.018, 0.015),
            (sx * 0.102, 0.0, z_sole + 0.0245),
            bevel=0.0022,
            bevel_segments=2,
            mat_idx=0,
        )

    # 5. Twin heavy flanged I-beam structural gusset webs (y = +/-0.064 m; clears fork cheeks +/-0.050 m)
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

        # Recessed dark-titanium I-beam web core plate
        _add_extruded_xz_polygon(
            bm,
            web_xz,
            y_mid - 0.0055,
            y_mid + 0.0055,
            bevel=0.0020,
            bevel_segments=1,
            mat_idx=3,
        )

        # Bolted heavy bottom base foot-flange anchored solidly across the square deck
        _add_box(
            bm,
            (0.312, 0.034, 0.010),
            (0.0, y_mid, z_sole + 0.0225),
            bevel=0.0025,
            bevel_segments=2,
            mat_idx=1,
        )
        for bx in (-0.134, -0.078, +0.078, +0.134):
            _add_socket_bolt(
                bm,
                (bx, y_mid + sign * 0.0115, z_sole + 0.0275),
                (0.0, 0.0, 1.0),
                bolt_r=0.0044,
                bolt_h=0.0030,
                mat_bolt=2,
                mat_recess=3,
            )

        # Heavy overhanging I-beam sloped top flange caps + vertical stiffener ribs
        for sx in (-1.0, 1.0):
            rot_slope = Matrix.Rotation(sx * slope_ang, 4, "Y")
            _add_box(
                bm,
                (slope_len, 0.024, 0.011),
                (sx * 0.099, y_mid, z_sole + 0.0555),
                rot_mat=rot_slope,
                bevel=0.0024,
                bevel_segments=2,
                mat_idx=1,
            )
            # End toe-cap & mid-span vertical I-beam web stiffeners
            _add_box(
                bm,
                (0.012, 0.024, 0.022),
                (sx * 0.150, y_mid, z_sole + 0.028),
                bevel=0.0020,
                mat_idx=1,
            )
            _add_box(
                bm,
                (0.011, 0.022, 0.044),
                (sx * 0.058, y_mid, z_sole + 0.045),
                bevel=0.0018,
                mat_idx=1,
            )

            # Machined circular flanged lightening cutout boss centered cleanly on each gusset wing
            xf_hole = Matrix.Translation(Vector((sx * 0.104, y_mid, z_sole + 0.0405))) @ pin_rot
            _add_revolved_profile(
                bm,
                [
                    (0.0076, -0.0092),
                    (0.0122, -0.0092),
                    (0.0130, -0.0074),
                    (0.0130, +0.0074),
                    (0.0122, +0.0092),
                    (0.0076, +0.0092),
                    (0.0076, +0.0062),
                    (0.0086, +0.0062),
                    (0.0086, -0.0062),
                    (0.0076, -0.0062),
                ],
                segments=24,
                closed_loop=True,
                mat_idx=1,
                matrix=xf_hole,
            )
            _add_chamfered_cylinder(
                bm, 0.0076, -0.0068, +0.0068, chamfer=0.0008, segments=24, matrix=xf_hole, mat_idx=3
            )

        # 6. Chunky bolted industrial split pillow-block bearing cap clamping the ankle pin (z = 0.0)
        # Lower machined bearing saddle
        _add_box(
            bm,
            (0.088, 0.026, 0.024),
            (0.0, y_mid, z_sole + 0.060),
            bevel=0.0030,
            bevel_segments=2,
            mat_idx=1,
        )
        # Upper bolted split bearing cap (leaves crisp split-line seam at z = 0.0)
        _add_box(
            bm,
            (0.084, 0.024, 0.017),
            (0.0, y_mid, z_sole + 0.0825),
            bevel=0.0028,
            bevel_segments=2,
            mat_idx=3,
        )
        # Cylindrical bearing journal housing boss + outer steel race & MoS2 pin cap
        xf_brg = Matrix.Translation(Vector((0.0, y_mid, 0.0))) @ pin_rot
        _add_chamfered_cylinder(
            bm, 0.022, -0.0135, +0.0135, chamfer=0.0028, segments=28, matrix=xf_brg, mat_idx=3
        )
        _add_chamfered_cylinder(
            bm, 0.0155, -0.0152, +0.0152, chamfer=0.0018, segments=24, matrix=xf_brg, mat_idx=2
        )
        _add_chamfered_cylinder(
            bm, 0.0105, -0.0165, +0.0165, chamfer=0.0014, segments=20, matrix=xf_brg, mat_idx=4
        )
        # Twin vertical clamping cap-screws bolting down the split pillow-block cap
        for sx in (-1.0, 1.0):
            _add_socket_bolt(
                bm,
                (sx * 0.029, y_mid, z_sole + 0.091),
                (0.0, 0.0, 1.0),
                bolt_r=0.0052,
                bolt_h=0.0038,
                mat_bolt=2,
                mat_recess=3,
            )

    # Heavy beveled central cross-bridge saddle block under ball-joint + 4 anchor socket bolts
    _add_box(
        bm,
        (0.094, 0.096, 0.019),
        (0.0, 0.0, z_sole + 0.0265),
        bevel=0.0038,
        bevel_segments=2,
        mat_idx=3,
    )
    for sx in (-1.0, 1.0):
        for sy in (-1.0, 1.0):
            _add_socket_bolt(
                bm,
                (sx * 0.032, sy * 0.032, z_sole + 0.0360),
                (0.0, 0.0, 1.0),
                bolt_r=0.0046,
                bolt_h=0.0030,
                mat_bolt=2,
                mat_recess=3,
            )

    return [_finalize_mesh(name, bm, coll, m_list)]


# ---------------------------------------------------------------------------
# Reference Craft (non-exported visual context only)
# ---------------------------------------------------------------------------


def _build_reference_craft(
    p: ALRParams,
    coll: bpy.types.Collection,
    mats: dict[str, bpy.types.Material],
) -> None:
    """Build clean 2.5 m tank (vertical skirt down to Z=-0.025 m) + dark vacuum nozzle."""
    bm_t = bmesh.new()
    m_tank = [mats["Mat_Ref_Tank"], mats["Mat_Ref_Tank_Seam"]]
    r = p.radius

    # Keep cylindrical outer skirt flush at R=1.25 m down to Z=-0.024 m so CompactRimless
    # lower mounting pads (Z=-0.02..+0.09 m) mate cleanly with 0.0 mm floating gap
    tank_prof: list[tuple[float, float]] = [
        (0.28, -0.145),
        (0.65, -0.135),
        (1.02, -0.100),
        (1.20, -0.056),
        (r - 0.010, -0.032),
        (r, -0.024),
        (r, p.ref_tank_h - 0.02),
        (r - 0.012, p.ref_tank_h),
    ]
    for k in range(1, 9):
        u = k / 8.0
        ang = u * 0.5 * math.pi
        tank_prof.append((max(0.02, (r - 0.03) * math.cos(ang)), p.ref_tank_h + 0.22 * math.sin(ang)))
    _add_revolved_profile(bm_t, tank_prof, segments=72, closed_loop=False, cap_bottom=True, cap_top=True, mat_idx=0)

    # Subtle aerospace panel seam bands on tank cylinder
    for z_seam in (0.14, 0.98, 1.88):
        _add_revolved_profile(
            bm_t,
            [
                (r - 0.002, z_seam - 0.008),
                (r + 0.003, z_seam - 0.005),
                (r + 0.003, z_seam + 0.005),
                (r - 0.002, z_seam + 0.008),
            ],
            segments=72,
            closed_loop=False,
            mat_idx=1,
        )
    # Crisp lower tank-to-engine seam trim ring at Z=-0.025..-0.018
    _add_revolved_profile(
        bm_t,
        [(r - 0.014, -0.028), (r + 0.002, -0.024), (r + 0.002, -0.016), (r - 0.004, -0.016)],
        segments=72,
        closed_loop=True,
        mat_idx=1,
    )
    # Upper rim lip ring
    _add_revolved_profile(
        bm_t,
        [
            (r - 0.03, p.ref_tank_h - 0.01),
            (r + 0.008, p.ref_tank_h - 0.01),
            (r + 0.008, p.ref_tank_h + 0.03),
            (r - 0.03, p.ref_tank_h + 0.03),
        ],
        segments=72,
        closed_loop=True,
        mat_idx=1,
    )
    _finalize_mesh("Ref_Tank_250", bm_t, coll, m_tank)

    # Dark metallic vacuum engine bell (Z = -0.10 .. ref_nozzle_z = -0.65)
    bm_n = bmesh.new()
    m_noz = [mats["Mat_Ref_Nozzle"], mats["Mat_Steel_Brushed"]]
    z_top = -0.10
    z_bot = p.ref_nozzle_z
    noz_prof: list[tuple[float, float]] = []
    n_s = 16
    for i in range(n_s + 1):
        u = i / n_s
        z = z_top + (z_bot - z_top) * u
        r_bell = 0.145 + 0.210 * math.sqrt(u)
        noz_prof.append((r_bell, z))
    for i in range(n_s, -1, -1):
        u = i / n_s
        z = z_top + (z_bot - z_top) * u
        r_bell = 0.145 + 0.210 * math.sqrt(u) - 0.012
        noz_prof.append((max(0.05, r_bell), z))
    _add_revolved_profile(bm_n, noz_prof, segments=56, closed_loop=True, mat_idx=0)

    _add_chamfered_cylinder(bm_n, 0.22, -0.16, -0.09, chamfer=0.005, segments=36, mat_idx=1)
    for u_band in (0.32, 0.66, 0.94):
        zb = z_top + (z_bot - z_top) * u_band
        rb = 0.145 + 0.210 * math.sqrt(u_band) + 0.007
        _add_revolved_profile(
            bm_n,
            [(rb - 0.008, zb - 0.010), (rb, zb - 0.008), (rb, zb + 0.008), (rb - 0.008, zb + 0.010)],
            segments=56,
            closed_loop=True,
            mat_idx=1,
        )
    _finalize_mesh("Ref_Nozzle_Vac", bm_n, coll, m_noz)


# ---------------------------------------------------------------------------
# Full parametric scene & exact keyframe animation builders
# ---------------------------------------------------------------------------


def _set_quat_keyframe(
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


def _set_linear_interpolation(obj: bpy.types.Object) -> None:
    if obj.animation_data and obj.animation_data.action:
        for fc in obj.animation_data.action.fcurves:
            for kp in fc.keyframe_points:
                kp.interpolation = "LINEAR"


def _basis_for_leg_frame(leg_dir: Vec3, leg_normal: Vec3, az_rad: float) -> tuple[float, float, float, float]:
    ex = local_to_world(leg_normal, az_rad)
    ey = local_to_world((0.0, 1.0, 0.0), az_rad)
    ez = local_to_world(leg_dir, az_rad)
    return basis_to_quaternion((ex, ey, ez))


def _basis_for_footpad(pad_normal: Vec3, az_rad: float) -> tuple[float, float, float, float]:
    ex_loc = (pad_normal[2], 0.0, -pad_normal[0])
    ey_loc = (0.0, 1.0, 0.0)
    ez_loc = pad_normal
    return basis_to_quaternion(
        (
            local_to_world(ex_loc, az_rad),
            local_to_world(ey_loc, az_rad),
            local_to_world(ez_loc, az_rad),
        )
    )


def _build_alr_variant_rig(
    p: ALRParams,
    mats: dict[str, bpy.types.Material],
    *,
    prefix: str = "ALR25",
    parent_coll: bpy.types.Collection | None = None,
    coll_prefix: str = "",
    frame_end: int = 100,
) -> dict[str, object]:
    """Build one complete animated ALR rig (SlimFlange + CompactRimless + 4 footpads) for ``p``."""
    cp = f"{coll_prefix}_" if coll_prefix else ""
    coll_slim = _ensure_collection(f"{cp}SlimFlange", parent_coll)
    coll_rimless = _ensure_collection(f"{cp}CompactRimless", parent_coll)
    coll_lugs = _ensure_collection(f"{cp}UpperWrapLugs", parent_coll)
    coll_legs = _ensure_collection(f"{cp}LegAssembly", parent_coll)
    coll_fp1 = _ensure_collection(f"{cp}Footpad_1_Saucer", parent_coll)
    coll_fp3 = _ensure_collection(f"{cp}Footpad_3_Octagonal", parent_coll)
    coll_fp4 = _ensure_collection(f"{cp}Footpad_4_TriLobe", parent_coll)
    coll_fp6 = _ensure_collection(f"{cp}Footpad_6_TwinWeb", parent_coll)

    _build_slim_flange(p, coll_slim, mats, name=f"{prefix}_SlimFlange")
    _build_compact_rimless(p, coll_rimless, mats, name=f"{prefix}_CompactRimless")
    _build_upper_wrap_lugs(p, coll_lugs, mats, name=f"{prefix}_UpperWrapLugs")

    leg_objs: list[dict[str, bpy.types.Object]] = []
    s0 = solve_leg(0, p)
    for k, az_deg in enumerate(p.leg_azimuths_deg):
        az = math.radians(az_deg)
        a_world = local_to_world(s0.anchor_a, az)

        upper_obj = _build_upper_leg_mesh(f"{prefix}_Leg{k}_UpperTube", p, coll_legs, mats)
        upper_obj.rotation_mode = "QUATERNION"
        upper_obj.location = Vector(a_world)

        mid_obj = _build_mid_sleeve_mesh(f"{prefix}_Leg{k}_MidSleeve", p, coll_legs, mats)
        mid_obj.parent = upper_obj
        mid_obj.location = Vector((p.clevis_axis_offset, 0.0, s0.s_collar))

        rod_obj = _build_inner_piston_mesh(f"{prefix}_Leg{k}_InnerPiston", p, coll_legs, mats)
        rod_obj.parent = upper_obj
        rod_obj.location = Vector((p.clevis_axis_offset, 0.0, s0.l_main))

        b1_out = _build_brace_outer_mesh(f"{prefix}_Leg{k}_Brace1_Outer", p, coll_legs, mats)
        b1_out.rotation_mode = "QUATERNION"
        b1_in = _build_brace_inner_mesh(f"{prefix}_Leg{k}_Brace1_Inner", p, coll_legs, mats)
        b1_in.rotation_mode = "QUATERNION"

        b2_out = _build_brace_outer_mesh(f"{prefix}_Leg{k}_Brace2_Outer", p, coll_legs, mats)
        b2_out.rotation_mode = "QUATERNION"
        b2_in = _build_brace_inner_mesh(f"{prefix}_Leg{k}_Brace2_Inner", p, coll_legs, mats)
        b2_in.rotation_mode = "QUATERNION"

        gimbal = bpy.data.objects.new(f"{prefix}_Leg{k}_AnkleGimbal", None)
        gimbal.empty_display_type = "PLAIN_AXES"
        gimbal.empty_display_size = 0.05
        gimbal.rotation_mode = "QUATERNION"
        coll_legs.objects.link(gimbal)

        for fp_obj in _build_footpad_1_saucer(f"{prefix}_Leg{k}_Footpad_1_Saucer", p, coll_fp1, mats):
            fp_obj.parent = gimbal
        for fp_obj in _build_footpad_3_octagonal(f"{prefix}_Leg{k}_Footpad_3_Octagonal", p, coll_fp3, mats):
            fp_obj.parent = gimbal
        for fp_obj in _build_footpad_4_trilobe(f"{prefix}_Leg{k}_Footpad_4_TriLobe", p, coll_fp4, mats):
            fp_obj.parent = gimbal
        for fp_obj in _build_footpad_6_twinweb(f"{prefix}_Leg{k}_Footpad_6_TwinWeb", p, coll_fp6, mats):
            fp_obj.parent = gimbal

        leg_objs.append(
            {
                "upper": upper_obj,
                "mid": mid_obj,
                "rod": rod_obj,
                "b1_out": b1_out,
                "b1_in": b1_in,
                "b2_out": b2_out,
                "b2_in": b2_in,
                "gimbal": gimbal,
            }
        )

    # Keyframe exact closed-form kinematics across every integer frame 0..frame_end
    prev_quats: dict[str, Quaternion] = {}
    for frame in range(0, frame_end + 1):
        st = solve_leg(frame, p)
        for k, az_deg in enumerate(p.leg_azimuths_deg):
            az = math.radians(az_deg)
            objs = leg_objs[k]

            q_leg = _basis_for_leg_frame(st.leg_dir, st.leg_normal, az)
            _set_quat_keyframe(objs["upper"], q_leg, frame, prev_quats)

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

                q_out = basis_to_quaternion(aim_basis_z(b_w, c_w, up_hint))
                objs[o_key].location = Vector(b_w)
                objs[o_key].keyframe_insert(data_path="location", frame=frame)
                _set_quat_keyframe(objs[o_key], q_out, frame, prev_quats)

                q_in = basis_to_quaternion(aim_basis_z(c_w, b_w, up_hint))
                objs[i_key].location = Vector(c_w)
                objs[i_key].keyframe_insert(data_path="location", frame=frame)
                _set_quat_keyframe(objs[i_key], q_in, frame, prev_quats)

            tip_w = local_to_world(st.tip, az)
            q_pad = _basis_for_footpad(st.footpad_normal, az)
            objs["gimbal"].location = Vector(tip_w)
            objs["gimbal"].keyframe_insert(data_path="location", frame=frame)
            _set_quat_keyframe(objs["gimbal"], q_pad, frame, prev_quats)

    for objs in leg_objs:
        for obj in objs.values():
            _set_linear_interpolation(obj)

    return {
        "params": p,
        "collections": {
            "SlimFlange": coll_slim,
            "CompactRimless": coll_rimless,
            "UpperWrapLugs": coll_lugs,
            "LegAssembly": coll_legs,
            "Footpad_1_Saucer": coll_fp1,
            "Footpad_3_Octagonal": coll_fp3,
            "Footpad_4_TriLobe": coll_fp4,
            "Footpad_6_TwinWeb": coll_fp6,
        },
        "legs": leg_objs,
    }


def build_alr_scene(
    p: ALRParams = ALR25_PARAMS,
    *,
    clear_scene: bool = True,
    frame_end: int = 100,
) -> dict[str, object]:
    """Build a single-leg-count ALR-25 scene & 0..100 kinematic rig (Phase 1 compatible)."""
    if clear_scene:
        bpy.ops.wm.read_factory_settings(use_empty=True)

    scene = bpy.context.scene
    scene.frame_start = 0
    scene.frame_end = frame_end
    scene.render.fps = 24

    mats = create_materials()
    rig = _build_alr_variant_rig(p, mats, prefix="ALR25", parent_coll=None, coll_prefix="", frame_end=frame_end)
    coll_ref = _ensure_collection("ReferenceCraft")
    _build_reference_craft(p, coll_ref, mats)
    rig["collections"]["ReferenceCraft"] = coll_ref

    set_variant_visibility(frame_style="SlimFlange", footpad_style="Footpad_1_Saucer")
    scene.frame_set(70)
    return rig


def build_alr_phase2_scene(
    leg_counts: Sequence[int] = (3, 4, 6),
    *,
    clear_scene: bool = True,
    frame_end: int = 100,
    finish: str = "flight_metal",
) -> dict[str, object]:
    """Build complete Phase 2 .blend scene with 3-Leg, 4-Leg & 6-Leg collections + PBR shaders."""
    if clear_scene:
        bpy.ops.wm.read_factory_settings(use_empty=True)

    scene = bpy.context.scene
    scene.frame_start = 0
    scene.frame_end = frame_end
    scene.render.fps = 24

    mats = create_pbr_materials(finish=finish)
    coll_ref = _ensure_collection("ReferenceCraft")
    _build_reference_craft(ALR25_PARAMS, coll_ref, mats)

    variants: dict[int, dict[str, object]] = {}
    for n_legs in leg_counts:
        p = make_alr25_params(n_legs)
        tag = f"{n_legs}Leg"
        parent_coll = _ensure_collection(f"ALR25_{tag}")
        rig = _build_alr_variant_rig(
            p,
            mats,
            prefix=f"ALR25_{tag}",
            parent_coll=parent_coll,
            coll_prefix=tag,
            frame_end=frame_end,
        )
        rig["root_collection"] = parent_coll
        variants[n_legs] = rig

    set_phase2_visibility(leg_count=4, frame_style="SlimFlange", footpad_style="Footpad_1_Saucer", show_reference=True)
    scene.frame_set(70)
    return {
        "materials": mats,
        "reference_collection": coll_ref,
        "variants": variants,
    }


def set_variant_visibility(
    *,
    frame_style: str = "SlimFlange",
    footpad_style: str = "Footpad_1_Saucer",
    show_reference: bool = True,
) -> None:
    """Toggle SlimFlange vs CompactRimless and active footpad collection (single-variant scene)."""
    for name in ("SlimFlange", "CompactRimless"):
        coll = bpy.data.collections.get(name)
        if coll is not None:
            vis = name == frame_style
            coll.hide_viewport = not vis
            coll.hide_render = not vis

    for name in (
        "Footpad_1_Saucer",
        "Footpad_3_Octagonal",
        "Footpad_4_TriLobe",
        "Footpad_6_TwinWeb",
    ):
        coll = bpy.data.collections.get(name)
        if coll is not None:
            vis = name == footpad_style
            coll.hide_viewport = not vis
            coll.hide_render = not vis

    ref_coll = bpy.data.collections.get("ReferenceCraft")
    if ref_coll is not None:
        ref_coll.hide_viewport = not show_reference
        ref_coll.hide_render = not show_reference


def set_phase2_visibility(
    *,
    leg_count: int = 4,
    frame_style: str = "SlimFlange",
    footpad_style: str = "Footpad_1_Saucer",
    show_reference: bool = True,
) -> None:
    """Toggle active leg-count collection (3/4/6), frame style, and footpad in Phase 2 scene."""
    for n in (3, 4, 6):
        tag = f"{n}Leg"
        root = bpy.data.collections.get(f"ALR25_{tag}")
        active = n == leg_count
        if root is not None:
            root.hide_viewport = not active
            root.hide_render = not active

        for fname in ("SlimFlange", "CompactRimless"):
            sub = bpy.data.collections.get(f"{tag}_{fname}")
            if sub is not None:
                vis = active and (fname == frame_style)
                sub.hide_viewport = not vis
                sub.hide_render = not vis

        for fp_name in (
            "Footpad_1_Saucer",
            "Footpad_3_Octagonal",
            "Footpad_4_TriLobe",
            "Footpad_6_TwinWeb",
        ):
            sub = bpy.data.collections.get(f"{tag}_{fp_name}")
            if sub is not None:
                vis = active and (fp_name == footpad_style)
                sub.hide_viewport = not vis
                sub.hide_render = not vis

        for always_name in ("UpperWrapLugs", "LegAssembly"):
            sub = bpy.data.collections.get(f"{tag}_{always_name}")
            if sub is not None:
                sub.hide_viewport = not active
                sub.hide_render = not active

    ref_coll = bpy.data.collections.get("ReferenceCraft")
    if ref_coll is not None:
        ref_coll.hide_viewport = not show_reference
        ref_coll.hide_render = not show_reference
