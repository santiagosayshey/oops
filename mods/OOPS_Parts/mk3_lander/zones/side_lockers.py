"""Zone 2: High-detail Port & Starboard ModuleCargoBay side lockers, curved bi-fold doors,
and 8 telescoping hydraulic gas-stay struts for the Pure 3.75 m Squat Mk3 Lander Can (1.96 m H).

Visual craft target: Nertea ReStock / Near Future Spacecraft (`concept_02` Panel 1).
All static locker geometry stays strictly within ``c.locker_back_x = 1.350 m`` to
``R = 1.875 m``, ``Y in [-0.600, +0.600]``, ``Z in [-0.560, +0.560]`` (with exterior
titanium hinge barrel fairings at ``locker_door_hinge_world``) and splits cleanly at
``c.z_section_cut = +0.360 m`` into ``Lander_LockersLower`` and ``Lander_LockersUpper``.
"""

from __future__ import annotations

import math
from typing import Sequence

import bmesh  # type: ignore[import-not-found]
import bpy  # type: ignore[import-not-found]
from mathutils import Matrix, Vector  # type: ignore[import-not-found]

from mods.OOPS_Parts.mk3_lander.kinematics import (
    Mk3LanderParams,
    locker_door_hinge_world,
    locker_door_point_world,
)
from mods.OOPS_Parts.mk3_lander.zones._common import (
    add_bent_tube,
    add_cyl,
    add_lathe,
    finalize_mesh,
    set_faces_mat,
)
from mods.OOPS_Parts.mk3_lander.zones.contracts import ZoneContracts


# ---------------------------------------------------------------------------
# Material Tables (Indexed Deterministically Per Mesh)
# ---------------------------------------------------------------------------

_BAY_MAT_KEYS: tuple[str, ...] = (
    "gunmetal",          # 0
    "gunmetal_dark",     # 1
    "rubber_seal",       # 2
    "alu_satin",         # 3
    "alu_bright",        # 4
    "orthogrid_pocket",  # 5
    "titanium",          # 6
    "graphite",          # 7
    "braided_steel",     # 8
    "caution_yellow",    # 9
    "copper_gold",       # 10
    "led_warm",          # 11
    "led_green",         # 12
    "led_amber",         # 13
    "code_red",          # 14
    "code_cyan",         # 15
    "code_amber",        # 16
)
_BM: dict[str, int] = {k: i for i, k in enumerate(_BAY_MAT_KEYS)}

_DOOR_MAT_KEYS: tuple[str, ...] = (
    "white_hull",        # 0
    "white_panel_alt",   # 1
    "gunmetal",          # 2
    "gunmetal_dark",     # 3
    "alu_satin",         # 4
    "alu_bright",        # 5
    "orthogrid_pocket",  # 6
    "titanium",          # 7
    "graphite",          # 8
    "rubber_seal",       # 9
    "caution_yellow",    # 10
)
_DM: dict[str, int] = {k: i for i, k in enumerate(_DOOR_MAT_KEYS)}

_STAY_MAT_KEYS: tuple[str, ...] = (
    "titanium",          # 0
    "titanium_blued",    # 1
    "chrome",            # 2
    "gunmetal",          # 3
    "alu_bright",        # 4
    "graphite",          # 5
    "rubber_seal",       # 6
    "copper_gold",       # 7
    "caution_yellow",    # 8
)
_SM: dict[str, int] = {k: i for i, k in enumerate(_STAY_MAT_KEYS)}


# ---------------------------------------------------------------------------
# Cylindrical Projection & Section-Split Geometry Primitives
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
    """Create a beveled box assigning ``mat_idx`` to EVERY face (including shrunken flat faces)."""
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
        all_f = {f for f in faces if f.is_valid}
        for g in b_res["faces"]:
            if isinstance(g, bmesh.types.BMFace) and g.is_valid:
                all_f.add(g)
        for v in b_res["verts"]:
            if v.is_valid:
                for f in v.link_faces:
                    if f.is_valid:
                        all_f.add(f)
        faces = list(all_f)
    set_faces_mat(faces, mat_idx)


def _cyl_x(side: int, y: float, r: float) -> float:
    return side * math.sqrt(max(1e-4, r * r - y * y))


def _cyl_rot(side: int, y: float, r: float) -> Matrix:
    """Return Z-rotation aligning local +/-X with outward cylinder normal and local Y with tangent."""
    x_abs = math.sqrt(max(1e-4, r * r - y * y))
    return Matrix.Rotation(side * math.atan2(y, x_abs), 4, "Z")


def _rounded_rect_loop_with_zcut(
    half_y: float,
    half_z: float,
    corner_r: float,
    z_cut: float,
    *,
    corner_segs: int = 6,
    straight_segs_y: int = 8,
    straight_segs_z: int = 8,
) -> list[tuple[float, float]]:
    """Return CCW 2D ``(y, z)`` rounded-rect loop containing exact split vertices at ``z = z_cut``."""
    r = max(1e-4, min(corner_r, half_y - 1e-4, half_z - 1e-4))
    cy_max = half_y - r
    cz_max = half_z - r

    pts: list[tuple[float, float]] = []

    def _push(pt: tuple[float, float]) -> None:
        if not pts or math.hypot(pt[0] - pts[-1][0], pt[1] - pts[-1][1]) > 1e-6:
            pts.append(pt)

    def _arc(cy: float, cz: float, a0: float, a1: float) -> None:
        for k in range(corner_segs + 1):
            a = a0 + (a1 - a0) * (k / float(corner_segs))
            _push((cy + r * math.cos(a), cz + r * math.sin(a)))

    def _edge_y(y0: float, y1: float, z: float) -> None:
        for k in range(straight_segs_y + 1):
            t = k / float(straight_segs_y)
            _push((y0 + (y1 - y0) * t, z))

    def _edge_z(y: float, z0: float, z1: float) -> None:
        zs = [z0 + (z1 - z0) * (k / float(straight_segs_z)) for k in range(straight_segs_z + 1)]
        if min(z0, z1) < z_cut < max(z0, z1):
            if all(abs(zv - z_cut) > 1e-6 for zv in zs):
                zs.append(z_cut)
                zs.sort(reverse=(z1 < z0))
        for zv in zs:
            _push((y, zv))

    # Start bottom-right (+Y, -Z) and walk CCW around (Y, Z)
    _edge_z(+half_y, -cz_max, +cz_max)
    _arc(+cy_max, +cz_max, 0.0, 0.5 * math.pi)
    _edge_y(+cy_max, -cy_max, +half_z)
    _arc(-cy_max, +cz_max, 0.5 * math.pi, math.pi)
    _edge_z(-half_y, +cz_max, -cz_max)
    _arc(-cy_max, -cz_max, math.pi, 1.5 * math.pi)
    _edge_y(-cy_max, +cy_max, -half_z)
    _arc(+cy_max, -cz_max, 1.5 * math.pi, 2.0 * math.pi)

    if len(pts) > 1 and math.hypot(pts[0][0] - pts[-1][0], pts[0][1] - pts[-1][1]) < 1e-6:
        pts.pop()
    return pts


def _add_split_swept_profile(
    bm_low: bmesh.types.BMesh,
    bm_up: bmesh.types.BMesh,
    side: int,
    base_half_y: float,
    base_half_z: float,
    base_corner_r: float,
    z_cut: float,
    profile: Sequence[tuple[float, float | None, float | None]],
    *,
    mat_idx: int,
    cap_cut: bool = True,
) -> None:
    """Sweep a closed 2D cross-section ``(inset, r_cyl, flat_x)`` around a curved rounded-rect loop.

    Each profile station specifies either a cylindrical radius ``r_cyl`` (projected onto
    ``R = r_cyl``) OR an exact planar ``flat_x`` (e.g. backplane ``c.locker_back_x``).
    Geometry splits cleanly at ``z_cut`` into ``bm_low`` and ``bm_up`` with solid caps at the cut.
    """
    n_prof = len(profile)
    # Build synchronized point loops for every profile ring using identical parameter topology
    loops_3d: list[list[tuple[float, float, float]]] = []
    for inset, r_cyl, flat_x in profile:
        hy = max(0.02, base_half_y - inset)
        hz = max(0.02, base_half_z - inset)
        cr = max(0.008, base_corner_r - inset)
        loop_yz = _rounded_rect_loop_with_zcut(hy, hz, cr, z_cut)
        ring: list[tuple[float, float, float]] = []
        for y, z in loop_yz:
            x = side * flat_x if flat_x is not None else _cyl_x(side, y, float(r_cyl))
            ring.append((x, y, z))
        loops_3d.append(ring)

    n_loop = len(loops_3d[0])
    # Verify uniform loop length across profile stations (guaranteed when z_cut < cz_max)
    for ring in loops_3d:
        assert len(ring) == n_loop, "Profile rings diverged in vertex count at z_cut"

    created_low: list[bmesh.types.BMFace] = []
    created_up: list[bmesh.types.BMFace] = []

    def _emit_span(bm: bmesh.types.BMesh, acc: list[bmesh.types.BMFace], i0: int, i1: int) -> None:
        v0 = [bm.verts.new(Vector(loops_3d[k][i0])) for k in range(n_prof)]
        v1 = [bm.verts.new(Vector(loops_3d[k][i1])) for k in range(n_prof)]
        for k in range(n_prof):
            kn = (k + 1) % n_prof
            try:
                acc.append(bm.faces.new([v0[k], v0[kn], v1[kn], v1[k]]))
            except ValueError:
                pass

    cut_indices: list[int] = []
    for i in range(n_loop):
        j = (i + 1) % n_loop
        z0 = loops_3d[0][i][2]
        z1 = loops_3d[0][j][2]
        if abs(z0 - z_cut) < 1e-5:
            cut_indices.append(i)
        z_mid = 0.5 * (z0 + z1)
        if z_mid <= z_cut:
            _emit_span(bm_low, created_low, i, j)
        else:
            _emit_span(bm_up, created_up, i, j)

    if cap_cut:
        for ci in cut_indices:
            for bm, acc in ((bm_low, created_low), (bm_up, created_up)):
                cap_vs = [bm.verts.new(Vector(loops_3d[k][ci])) for k in range(n_prof)]
                try:
                    acc.append(bm.faces.new(cap_vs))
                except ValueError:
                    pass

    for bm, acc in ((bm_low, created_low), (bm_up, created_up)):
        if acc:
            bmesh.ops.remove_doubles(bm, verts=list({v for f in acc for v in f.verts}), dist=1e-5)
            acc = [f for f in acc if f.is_valid]
            bmesh.ops.recalc_face_normals(bm, faces=acc)
            set_faces_mat(acc, mat_idx)


def _add_beveled_rib_x(
    bm: bmesh.types.BMesh,
    side: int,
    x_base: float,
    x_top: float,
    y0: float,
    y1: float,
    z0: float,
    z1: float,
    *,
    chamfer: float = 0.003,
    mat_idx: int,
) -> None:
    """Add a CNC-milled trapezoidal rib protruding from ``x_base`` to ``x_top`` along ``side * X``."""
    xb = side * x_base
    xt = side * x_top
    c_y = min(chamfer, 0.35 * abs(y1 - y0))
    c_z = min(chamfer, 0.35 * abs(z1 - z0))
    ya, yb = min(y0, y1), max(y0, y1)
    za, zb = min(z0, z1), max(z0, z1)

    b0 = bm.verts.new(Vector((xb, ya, za)))
    b1 = bm.verts.new(Vector((xb, yb, za)))
    b2 = bm.verts.new(Vector((xb, yb, zb)))
    b3 = bm.verts.new(Vector((xb, ya, zb)))

    t0 = bm.verts.new(Vector((xt, ya + c_y, za + c_z)))
    t1 = bm.verts.new(Vector((xt, yb - c_y, za + c_z)))
    t2 = bm.verts.new(Vector((xt, yb - c_y, zb - c_z)))
    t3 = bm.verts.new(Vector((xt, ya + c_y, zb - c_z)))

    faces: list[bmesh.types.BMFace] = []
    for vs in (
        [t0, t1, t2, t3],
        [b3, b2, b1, b0],
        [b0, b1, t1, t0],
        [b1, b2, t2, t1],
        [b2, b3, t3, t2],
        [b3, b0, t0, t3],
    ):
        try:
            faces.append(bm.faces.new(vs))
        except ValueError:
            pass
    bmesh.ops.recalc_face_normals(bm, faces=faces)
    set_faces_mat(faces, mat_idx)


def _add_diagonal_truss_rib_x(
    bm: bmesh.types.BMesh,
    side: int,
    x_base: float,
    x_top: float,
    p0_yz: tuple[float, float],
    p1_yz: tuple[float, float],
    half_w_base: float,
    half_w_top: float,
    *,
    mat_idx: int,
) -> None:
    """Add a beveled diagonal X-brace CNC orthogrid rib between ``p0_yz`` and ``p1_yz``."""
    dy = p1_yz[0] - p0_yz[0]
    dz = p1_yz[1] - p0_yz[1]
    length = math.hypot(dy, dz)
    if length < 1e-5:
        return
    ny = -dz / length
    nz = dy / length
    xb = side * x_base
    xt = side * x_top

    b0 = bm.verts.new(Vector((xb, p0_yz[0] - ny * half_w_base, p0_yz[1] - nz * half_w_base)))
    b1 = bm.verts.new(Vector((xb, p1_yz[0] - ny * half_w_base, p1_yz[1] - nz * half_w_base)))
    b2 = bm.verts.new(Vector((xb, p1_yz[0] + ny * half_w_base, p1_yz[1] + nz * half_w_base)))
    b3 = bm.verts.new(Vector((xb, p0_yz[0] + ny * half_w_base, p0_yz[1] + nz * half_w_base)))

    t0 = bm.verts.new(Vector((xt, p0_yz[0] - ny * half_w_top, p0_yz[1] - nz * half_w_top)))
    t1 = bm.verts.new(Vector((xt, p1_yz[0] - ny * half_w_top, p1_yz[1] - nz * half_w_top)))
    t2 = bm.verts.new(Vector((xt, p1_yz[0] + ny * half_w_top, p1_yz[1] + nz * half_w_top)))
    t3 = bm.verts.new(Vector((xt, p0_yz[0] + ny * half_w_top, p0_yz[1] + nz * half_w_top)))

    faces: list[bmesh.types.BMFace] = []
    for vs in (
        [t0, t1, t2, t3],
        [b3, b2, b1, b0],
        [b0, b1, t1, t0],
        [b1, b2, t2, t1],
        [b2, b3, t3, t2],
        [b3, b0, t0, t3],
    ):
        try:
            faces.append(bm.faces.new(vs))
        except ValueError:
            pass
    bmesh.ops.recalc_face_normals(bm, faces=faces)
    set_faces_mat(faces, mat_idx)


def _add_corner_fillet_gusset_x(
    bm: bmesh.types.BMesh,
    side: int,
    x_base: float,
    x_top: float,
    cy: float,
    cz: float,
    sy: int,
    sz: int,
    fillet_r: float,
    *,
    arc_segs: int = 4,
    mat_idx: int,
) -> None:
    """Add a concave CNC end-mill corner fillet pad inside one orthogrid pocket corner."""
    xb = side * x_base
    xt = side * x_top
    # Corner apex sits at (cy, cz); fillet arc curves inward toward (cy + sy*r, cz + sz*r)
    ac_y = cy + sy * fillet_r
    ac_z = cz + sz * fillet_r
    # Arc connects (cy + sy*r, cz) -> (cy, cz + sz*r)
    pts_yz: list[tuple[float, float]] = [(cy, cz)]
    a0 = math.atan2(cz - ac_z, (cy + sy * fillet_r) - ac_y)
    a1 = math.atan2((cz + sz * fillet_r) - ac_z, cy - ac_y)
    da = a1 - a0
    while da > math.pi:
        da -= 2.0 * math.pi
    while da < -math.pi:
        da += 2.0 * math.pi
    for k in range(arc_segs + 1):
        a = a0 + da * (k / float(arc_segs))
        pts_yz.append((ac_y + fillet_r * math.cos(a), ac_z + fillet_r * math.sin(a)))

    vb = [bm.verts.new(Vector((xb, y, z))) for y, z in pts_yz]
    vt = [bm.verts.new(Vector((xt, y, z))) for y, z in pts_yz]
    n = len(pts_yz)
    faces: list[bmesh.types.BMFace] = []
    try:
        faces.append(bm.faces.new(vt))
        faces.append(bm.faces.new(list(reversed(vb))))
    except ValueError:
        pass
    for i in range(n):
        j = (i + 1) % n
        try:
            faces.append(bm.faces.new([vb[i], vb[j], vt[j], vt[i]]))
        except ValueError:
            pass
    bmesh.ops.recalc_face_normals(bm, faces=faces)
    set_faces_mat(faces, mat_idx)


# ---------------------------------------------------------------------------
# Sub-Assembly 1 & 2: Static Recessed Bay, Orthogrid & Interior Fit-Out
# ---------------------------------------------------------------------------


def _build_bay_perimeter_and_cavity(
    bm_low: bmesh.types.BMesh,
    bm_up: bmesh.types.BMesh,
    side: int,
    p: Mk3LanderParams,
    c: ZoneContracts,
) -> None:
    """Build stepped gunmetal aperture frame, 360° EPDM weatherseal, cavity liner, and sill."""
    hy = c.locker_half_y        # 0.600
    hz = c.locker_half_z        # 0.560
    cr = c.locker_corner_r      # 0.090
    z_cut = c.z_section_cut     # +0.360
    r_oml = c.locker_outer_r    # 1.875

    # 1. Outer stepped dark-gunmetal perimeter bezel (flush with R = 1.8745 m, sleek 42 mm step clearing stays!)
    bezel_profile: tuple[tuple[float, float | None, float | None], ...] = (
        (0.000, r_oml - 0.005, None),   # Outer rim back edge
        (0.003, r_oml - 0.0005, None),  # Outer front chamfer (flush OML)
        (0.020, r_oml - 0.0005, None),  # Outer front face
        (0.022, r_oml - 0.003, None),   # Door-step inner chamfer
        (0.022, 1.811, None),           # Vertical door-pocket bore (receives 60 mm door)
        (0.041, 1.811, None),           # Weatherseal seat shelf (clears stay sightline at Y=0.580!)
        (0.044, 1.807, None),           # Inner aperture chamfer
        (0.044, 1.792, None),           # Inner structural throat
        (0.006, 1.792, None),           # Back lip mating cavity liner
    )
    _add_split_swept_profile(
        bm_low, bm_up, side, hy, hz, cr, z_cut, bezel_profile, mat_idx=_BM["gunmetal"], cap_cut=True
    )

    # 2. Continuous 360° recessed black EPDM elastomer P-bulb weatherseal channel on rabbet seat
    seal_profile: tuple[tuple[float, float | None, float | None], ...] = (
        (0.026, 1.8095, None),
        (0.026, 1.8140, None),
        (0.030, 1.8148, None),
        (0.035, 1.8148, None),
        (0.039, 1.8140, None),
        (0.039, 1.8095, None),
    )
    _add_split_swept_profile(
        bm_low, bm_up, side, hy, hz, cr, z_cut, seal_profile, mat_idx=_BM["rubber_seal"], cap_cut=True
    )

    # 3. Machined satin-aluminum inner throat trim ring (catches interior LED highlights)
    trim_profile: tuple[tuple[float, float | None, float | None], ...] = (
        (0.042, 1.806, None),
        (0.046, 1.806, None),
        (0.046, 1.793, None),
        (0.042, 1.793, None),
    )
    _add_split_swept_profile(
        bm_low, bm_up, side, hy, hz, cr, z_cut, trim_profile, mat_idx=_BM["alu_satin"], cap_cut=True
    )

    # 4. Watertight dark-gunmetal interior cavity liner bridging curved mouth -> flat backwall X = 1.350
    liner_profile: tuple[tuple[float, float | None, float | None], ...] = (
        (0.008, None, c.locker_back_x),  # Outer skin at backplane
        (0.006, 1.793, None),            # Outer skin at mouth
        (0.014, 1.793, None),            # Inner mouth rim (maximizes jamb clearance for stays!)
        (0.014, None, c.locker_back_x),  # Inner cavity wall at backplane
    )
    _add_split_swept_profile(
        bm_low, bm_up, side, hy, hz, cr, z_cut, liner_profile, mat_idx=_BM["gunmetal_dark"], cap_cut=True
    )

    # 5. Recessed perimeter titanium socket-head fasteners around outer bezel flange (24 bolts)
    ry90 = Matrix.Rotation(math.radians(90.0), 4, "Y")
    bolt_pts: list[tuple[float, float]] = []
    for y_b in (-0.45, -0.27, -0.09, +0.09, +0.27, +0.45):
        bolt_pts.append((y_b, -(hz - 0.0115)))
        bolt_pts.append((y_b, +(hz - 0.0115)))
    for z_b in (-0.42, -0.25, -0.08, +0.08, +0.25, +0.44):
        bolt_pts.append((-0.5885, z_b))
        bolt_pts.append((+0.5885, z_b))
    for yb, zb in bolt_pts:
        bm_dst = bm_low if zb < z_cut else bm_up
        r_b = r_oml - 0.0040
        xb = _cyl_x(side, yb, r_b)
        rot = _cyl_rot(side, yb, r_b) @ ry90
        add_cyl(bm_dst, 0.0055, 0.0050, 0.005, center=(xb, yb, zb), segments=6, rot_mat=rot, mat_idx=_BM["titanium"])

    # 6. Yellow caution threshold sill stripe (segmented aerospace hazard bar along curved floor lip)
    sill_z = -0.526
    n_seg = 11
    y_start, y_end = -0.495, +0.495
    seg_w = (y_end - y_start) / float(n_seg)
    for k in range(n_seg):
        ya = y_start + k * seg_w + 0.004
        yb = y_start + (k + 1) * seg_w - 0.004
        ym = 0.5 * (ya + yb)
        r_mid = 1.765
        xm = _cyl_x(side, ym, r_mid)
        rot = _cyl_rot(side, ym, r_mid)
        mat_sill = _BM["caution_yellow"] if k % 2 == 0 else _BM["gunmetal_dark"]
        add_box(bm_low, (0.048, yb - ya, 0.012), center=(xm, ym, sill_z), rot_mat=rot, bevel=0.002, mat_idx=mat_sill)

    # Full-width brushed aluminum front kick-plate trim strip behind the yellow caution sill
    for k in range(7):
        ya = -0.510 + k * (1.020 / 7.0)
        yb = ya + (1.020 / 7.0)
        ym = 0.5 * (ya + yb)
        xm = _cyl_x(side, ym, 1.732)
        rot = _cyl_rot(side, ym, 1.732)
        add_box(bm_low, (0.018, (yb - ya) + 0.002, 0.016), center=(xm, ym, -0.528), rot_mat=rot, mat_idx=_BM["alu_satin"])

    # 7. Flush machined titanium stay-clearance guide liner on jamb wall (strictly outside stay barrel!)
    for ls in (-1, +1):
        for zs in p.locker_stay_z:
            bm_dst = bm_low if zs < z_cut else bm_up
            add_box(
                bm_dst,
                (0.110, 0.006, 0.034),
                center=(side * 1.660, ls * 0.591, zs),
                bevel=0.0015,
                mat_idx=_BM["titanium"],
            )


def _build_orthogrid_backwall(
    bm_low: bmesh.types.BMesh,
    bm_up: bmesh.types.BMesh,
    side: int,
    c: ZoneContracts,
) -> None:
    """Build CNC-machined 4-col x 6-row X-braced orthogrid waffle backwall at X = +/-1.350 m."""
    x0 = c.locker_back_x        # 1.350 m (outer skin against pressure bulkhead)
    x_floor = x0 + 0.008        # 1.358 m (milled dark pocket floor)
    x_rib = x_floor + 0.018     # 1.376 m (18 mm deep CNC pockets!)
    x_xbrace = x_floor + 0.015  # 1.373 m (stepped X-brace truss ribs for crisp 2-tier relief)
    z_cut = c.z_section_cut     # +0.360 m

    y_cols = (-0.560, -0.280, 0.000, +0.280, +0.560)  # 4 columns @ 280 mm pitch
    # 6 uniform 180 mm rows aligned so boundary 5 sits EXACTLY on z_cut = +0.360 m (zero severed triangles!)
    z_rows = (-0.540, -0.360, -0.180, 0.000, +0.180, +0.360, +0.540)

    # 1. Dark milled orthogrid pocket floor web (split cleanly at z_cut)
    add_box(
        bm_low,
        (x_floor - x0, y_cols[-1] - y_cols[0], z_cut - z_rows[0]),
        center=(side * 0.5 * (x0 + x_floor), 0.0, 0.5 * (z_rows[0] + z_cut)),
        mat_idx=_BM["orthogrid_pocket"],
    )
    add_box(
        bm_up,
        (x_floor - x0, y_cols[-1] - y_cols[0], z_rows[-1] - z_cut),
        center=(side * 0.5 * (x0 + x_floor), 0.0, 0.5 * (z_cut + z_rows[-1])),
        mat_idx=_BM["orthogrid_pocket"],
    )

    # 2. Vertical primary machined aluminum ribs (5 ribs, split cleanly at z_cut)
    for iy, yv in enumerate(y_cols):
        half_w = 0.014 if iy in (0, len(y_cols) - 1) else 0.011
        ya = yv if iy == 0 else yv - half_w
        yb = yv if iy == len(y_cols) - 1 else yv + half_w
        if iy == 0:
            yb = yv + 0.022
        elif iy == len(y_cols) - 1:
            ya = yv - 0.022
        _add_beveled_rib_x(bm_low, side, x_floor, x_rib, ya, yb, z_rows[0], z_cut, chamfer=0.003, mat_idx=_BM["alu_satin"])
        _add_beveled_rib_x(bm_up, side, x_floor, x_rib, ya, yb, z_cut, z_rows[-1], chamfer=0.003, mat_idx=_BM["alu_satin"])

    # 3. Horizontal primary machined aluminum ribs (9 ribs; rib at z_cut splits cleanly half-low/half-up)
    for iz, zv in enumerate(z_rows):
        if abs(zv - z_cut) < 1e-5:
            _add_beveled_rib_x(bm_low, side, x_floor, x_rib, y_cols[0], y_cols[-1], zv - 0.010, z_cut, chamfer=0.0025, mat_idx=_BM["alu_satin"])
            _add_beveled_rib_x(bm_up, side, x_floor, x_rib, y_cols[0], y_cols[-1], z_cut, zv + 0.010, chamfer=0.0025, mat_idx=_BM["alu_satin"])
        else:
            bm_dst = bm_low if zv < z_cut else bm_up
            if iz == 0:
                za, zb = zv, zv + 0.020
            elif iz == len(z_rows) - 1:
                za, zb = zv - 0.020, zv
            else:
                za, zb = zv - 0.0095, zv + 0.0095
            _add_beveled_rib_x(bm_dst, side, x_floor, x_rib, y_cols[0], y_cols[-1], za, zb, chamfer=0.003, mat_idx=_BM["alu_satin"])

    # 4. 32 Individual X-Braced Truss Pockets (diagonal ribs, filleted CNC corners & central nodal boss)
    ry90 = Matrix.Rotation(math.radians(90.0), 4, "Y")
    for ic in range(len(y_cols) - 1):
        y0_c = y_cols[ic] + (0.020 if ic == 0 else 0.009)
        y1_c = y_cols[ic + 1] - (0.020 if ic == len(y_cols) - 2 else 0.009)
        ym = 0.5 * (y0_c + y1_c)
        for ir in range(len(z_rows) - 1):
            z0_c = z_rows[ir] + (0.018 if ir == 0 else 0.008)
            z1_c = z_rows[ir + 1] - (0.018 if ir == len(z_rows) - 2 else 0.008)
            zm = 0.5 * (z0_c + z1_c)
            bm_dst = bm_low if zm < z_cut else bm_up

            # Twin diagonal X-brace truss ribs across the pocket
            _add_diagonal_truss_rib_x(bm_dst, side, x_floor, x_xbrace, (y0_c, z0_c), (y1_c, z1_c), 0.0065, 0.0040, mat_idx=_BM["alu_satin"])
            _add_diagonal_truss_rib_x(bm_dst, side, x_floor, x_xbrace, (y0_c, z1_c), (y1_c, z0_c), 0.0065, 0.0040, mat_idx=_BM["alu_satin"])

            # 4 filleted CNC end-mill corner gussets inside the pocket
            for cy, sy in ((y0_c, +1), (y1_c, -1)):
                for cz, sz in ((z0_c, +1), (z1_c, -1)):
                    _add_corner_fillet_gusset_x(
                        bm_dst, side, x_floor, x_rib - 0.001, cy, cz, sy, sz, 0.016, arc_segs=4, mat_idx=_BM["alu_satin"]
                    )

            # Central circular machined X-intersection node boss + recessed dark threaded socket
            add_cyl(
                bm_dst,
                0.019,
                0.016,
                x_rib - x_floor,
                center=(side * 0.5 * (x_floor + x_rib), ym, zm),
                segments=14,
                rot_mat=ry90,
                mat_idx=_BM["alu_bright"],
            )
            add_cyl(
                bm_dst,
                0.0085,
                0.0085,
                0.005,
                center=(side * (x_rib - 0.001), ym, zm),
                segments=12,
                rot_mat=ry90,
                mat_idx=_BM["gunmetal_dark"],
            )


def _add_l_track_rail(
    bm: bmesh.types.BMesh,
    p0: tuple[float, float, float],
    p1: tuple[float, float, float],
    normal: tuple[float, float, float],
    *,
    width: float = 0.036,
    height: float = 0.013,
    hole_pitch: float = 0.042,
    add_rings: bool = True,
) -> None:
    """Build an extruded aerospace L-track tie-down rail with circular anchor pin holes & D-rings."""
    v0, v1 = Vector(p0), Vector(p1)
    axis = v1 - v0
    length = axis.length
    if length < 0.05:
        return
    u = axis.normalized()
    n = Vector(normal).normalized()
    w = n.cross(u).normalized()
    n = u.cross(w).normalized()
    # Local frame: X = width (w), Y = length (u), Z = height (n)
    rot = Matrix((
        (w.x, u.x, n.x, 0.0),
        (w.y, u.y, n.y, 0.0),
        (w.z, u.z, n.z, 0.0),
        (0.0, 0.0, 0.0, 1.0),
    ))
    mid = 0.5 * (v0 + v1) + n * (0.5 * height)
    xf = Matrix.Translation(mid) @ rot

    # Base satin-aluminum extruded flange
    add_box(bm, (width, length, height * 0.55), center=tuple(xf @ Vector((0.0, 0.0, -0.22 * height))), rot_mat=rot, bevel=0.002, mat_idx=_BM["alu_satin"])
    # Left/right raised bright-aluminum locking lips flanking continuous center slot
    lip_w = 0.34 * width
    for sx in (-1, +1):
        lp = xf @ Vector((sx * (0.5 * width - 0.5 * lip_w), 0.0, +0.20 * height))
        add_box(bm, (lip_w, length, height * 0.60), center=tuple(lp), rot_mat=rot, bevel=0.0015, mat_idx=_BM["alu_bright"])
    # Continuous dark center keyway slot
    sp = xf @ Vector((0.0, 0.0, +0.22 * height))
    add_box(bm, (0.28 * width, length - 0.016, height * 0.50), center=tuple(sp), rot_mat=rot, mat_idx=_BM["gunmetal_dark"])

    # Periodic circular anchor pin cutouts along the L-track
    n_holes = max(2, int((length - 0.05) / hole_pitch))
    for k in range(n_holes):
        ty = -0.5 * (n_holes - 1) * hole_pitch + k * hole_pitch
        hp = xf @ Vector((0.0, ty, +0.26 * height))
        add_cyl(bm, 0.0095, 0.0095, height * 0.56, center=tuple(hp), segments=12, rot_mat=rot, mat_idx=_BM["gunmetal_dark"])

    # Optional clipped titanium tie-down D-ring studs
    if add_rings and n_holes >= 5:
        for idx in (1, n_holes - 2):
            ty = -0.5 * (n_holes - 1) * hole_pitch + idx * hole_pitch
            stud = xf @ Vector((0.0, ty, +0.58 * height))
            add_cyl(bm, 0.011, 0.009, 0.014, center=tuple(stud), segments=10, rot_mat=rot, mat_idx=_BM["titanium"])
            r_a = xf @ Vector((-0.013, ty, +0.017))
            r_b = xf @ Vector((+0.013, ty, +0.017))
            r_c = xf @ Vector((+0.015, ty + 0.018, +0.022))
            r_d = xf @ Vector((-0.015, ty + 0.018, +0.022))
            add_bent_tube(bm, [tuple(r_a), tuple(r_d), tuple(r_c), tuple(r_b)], 0.0035, segments=8, mat_idx=_BM["titanium"])


def _add_cannon_connector(
    bm: bmesh.types.BMesh,
    center: tuple[float, float, float],
    axis_dir: tuple[float, float, float],
    *,
    code_mat: int,
    radius: float = 0.019,
) -> None:
    """Add a machined circular MIL-DTL-38999 bulkhead cannon connector with color keying ring."""
    d = Vector(axis_dir).normalized()
    rot = d.to_track_quat("Z", "Y").to_matrix().to_4x4()
    c = Vector(center)
    xf = Matrix.Translation(c) @ rot

    # Square mounting bulkhead flange + 4 corner bolts
    add_box(bm, (radius * 2.5, radius * 2.5, 0.008), center=tuple(xf @ Vector((0.0, 0.0, 0.004))), rot_mat=rot, bevel=0.002, mat_idx=_BM["alu_bright"])
    for sx in (-1, +1):
        for sy in (-1, +1):
            bp = xf @ Vector((sx * radius * 0.92, sy * radius * 0.92, 0.009))
            add_cyl(bm, 0.0032, 0.0032, 0.005, center=tuple(bp), segments=6, rot_mat=rot, mat_idx=_BM["gunmetal"])

    # Knurled titanium coupling barrel
    add_cyl(bm, radius, radius * 0.96, 0.022, center=tuple(xf @ Vector((0.0, 0.0, 0.019))), segments=16, rot_mat=rot, mat_idx=_BM["titanium"])
    # Color-coded keying band (PWR/DATA/SCI)
    add_cyl(bm, radius * 1.04, radius * 1.04, 0.007, center=tuple(xf @ Vector((0.0, 0.0, 0.024))), segments=16, rot_mat=rot, mat_idx=code_mat)
    # Recessed dark socket face + gold contact pins
    add_cyl(bm, radius * 0.72, radius * 0.72, 0.006, center=tuple(xf @ Vector((0.0, 0.0, 0.030))), segments=14, rot_mat=rot, mat_idx=_BM["gunmetal_dark"])
    for k in range(5):
        ang = 2.0 * math.pi * k / 5.0
        pp = xf @ Vector((radius * 0.38 * math.cos(ang), radius * 0.38 * math.sin(ang), 0.032))
        add_cyl(bm, 0.0018, 0.0018, 0.006, center=tuple(pp), segments=6, rot_mat=rot, mat_idx=_BM["copper_gold"])


def _build_perforated_mid_shelf(
    bm_low: bmesh.types.BMesh,
    side: int,
    c: ZoneContracts,
) -> None:
    """Build removable machined perforated aluminum mid-shelf (14 real through-holes) & slide rails."""
    z_shelf = -0.040
    thick = 0.014
    z_bot = z_shelf - 0.5 * thick
    z_top = z_shelf + 0.5 * thick
    x_in = 1.384
    x_out = 1.720
    y_half = 0.548

    # 1. Outer perimeter C-channel extruded frame (front edge has caution stripe & quick-release latches)
    frame_w = 0.018
    # Back & front longitudinal rails
    add_box(bm_low, (frame_w, 2.0 * y_half, 0.022), center=(side * (x_in + 0.5 * frame_w), 0.0, z_shelf), bevel=0.002, mat_idx=_BM["alu_satin"])
    add_box(bm_low, (frame_w, 2.0 * y_half, 0.024), center=(side * (x_out - 0.5 * frame_w), 0.0, z_shelf + 0.001), bevel=0.0025, mat_idx=_BM["alu_bright"])
    # Caution yellow front lip stripe & twin quick-release titanium thumb latches
    add_box(bm_low, (0.005, 0.860, 0.009), center=(side * (x_out + 0.001), 0.0, z_shelf + 0.001), mat_idx=_BM["caution_yellow"])
    ry90 = Matrix.Rotation(math.radians(90.0), 4, "Y")
    for ls in (-1, +1):
        add_box(bm_low, (x_out - x_in, frame_w, 0.022), center=(side * 0.5 * (x_in + x_out), ls * (y_half - 0.5 * frame_w), z_shelf), bevel=0.002, mat_idx=_BM["alu_satin"])
        # Quick-release knurled pull-latch at front corner
        add_cyl(bm_low, 0.011, 0.011, 0.024, center=(side * (x_out + 0.008), ls * 0.485, z_shelf + 0.001), segments=12, rot_mat=ry90, mat_idx=_BM["titanium"])
        add_cyl(bm_low, 0.006, 0.006, 0.008, center=(side * (x_out + 0.020), ls * 0.485, z_shelf + 0.001), segments=10, rot_mat=ry90, mat_idx=_BM["caution_yellow"])

    # 2. Inner deck plate with 2 x 7 = 14 REAL circular through-holes (flanged lightening cutouts!)
    xi0, xi1 = x_in + frame_w, x_out - frame_w
    yi0, yi1 = -(y_half - frame_w), +(y_half - frame_w)
    nx, ny = 2, 7
    dx = (xi1 - xi0) / float(nx)
    dy = (yi1 - yi0) / float(ny)
    r_hole = 0.042
    r_lip = 0.049
    segs = 16  # 4 segments per cell edge

    # Precompute 16 unit-square perimeter points in CCW order starting at angle 0 (+X_local)
    sq_pts: list[tuple[float, float]] = []
    for i in range(segs):
        ang = 2.0 * math.pi * i / float(segs)
        ca, sa = math.cos(ang), math.sin(ang)
        scale = 1.0 / max(abs(ca), abs(sa))
        sq_pts.append((ca * scale, sa * scale))

    shelf_faces: list[bmesh.types.BMFace] = []
    lip_faces: list[bmesh.types.BMFace] = []
    for ix in range(nx):
        xc = xi0 + (ix + 0.5) * dx
        hx_c = 0.5 * dx
        for iy in range(ny):
            yc = yi0 + (iy + 0.5) * dy
            hy_c = 0.5 * dy

            top_out, bot_out = [], []
            top_lip, bot_lip = [], []
            top_in, bot_in = [], []
            for i in range(segs):
                ang = 2.0 * math.pi * i / float(segs)
                ca, sa = math.cos(ang), math.sin(ang)
                sx_u, sy_u = sq_pts[i]
                ox, oy = side * (xc + sx_u * hx_c), yc + sy_u * hy_c
                lx, ly = side * (xc + r_lip * ca), yc + r_lip * sa
                hx, hy_p = side * (xc + r_hole * ca), yc + r_hole * sa

                top_out.append(bm_low.verts.new(Vector((ox, oy, z_top))))
                bot_out.append(bm_low.verts.new(Vector((ox, oy, z_bot))))
                top_lip.append(bm_low.verts.new(Vector((lx, ly, z_top + 0.0015))))
                bot_lip.append(bm_low.verts.new(Vector((lx, ly, z_bot - 0.001))))
                top_in.append(bm_low.verts.new(Vector((hx, hy_p, z_top - 0.0015))))
                bot_in.append(bm_low.verts.new(Vector((hx, hy_p, z_bot + 0.0015))))

            for i in range(segs):
                j = (i + 1) % segs
                for vs, acc in (
                    ([top_out[i], top_out[j], top_lip[j], top_lip[i]], shelf_faces),
                    ([bot_lip[i], bot_lip[j], bot_out[j], bot_out[i]], shelf_faces),
                    ([top_lip[i], top_lip[j], top_in[j], top_in[i]], lip_faces),
                    ([bot_in[i], bot_in[j], bot_lip[j], bot_lip[i]], lip_faces),
                    ([top_in[i], top_in[j], bot_in[j], bot_in[i]], lip_faces),
                ):
                    try:
                        acc.append(bm_low.faces.new(list(reversed(vs)) if side < 0 else vs))
                    except ValueError:
                        pass
                # Close outer perimeter edges of the 2x7 grid so the perforated plate is a closed manifold
                is_outer = (
                    (ix == nx - 1 and i in (0, 1, 14, 15))
                    or (iy == ny - 1 and i in (2, 3, 4, 5))
                    or (ix == 0 and i in (6, 7, 8, 9))
                    or (iy == 0 and i in (10, 11, 12, 13))
                )
                if is_outer:
                    vs_edge = [bot_out[i], bot_out[j], top_out[j], top_out[i]]
                    try:
                        shelf_faces.append(bm_low.faces.new(list(reversed(vs_edge)) if side < 0 else vs_edge))
                    except ValueError:
                        pass

    all_sf = shelf_faces + lip_faces
    bmesh.ops.remove_doubles(bm_low, verts=list({v for f in all_sf for v in f.verts}), dist=1e-5)
    shelf_faces = [f for f in shelf_faces if f.is_valid]
    lip_faces = [f for f in lip_faces if f.is_valid]
    set_faces_mat(shelf_faces, _BM["alu_satin"])
    set_faces_mat(lip_faces, _BM["alu_bright"])

    # 3. Bolted side-jamb L-bracket support slide rails (active rail + alternate height slots)
    for ls in (-1, +1):
        for z_rail, active in ((z_shelf - 0.015, True), (-0.240, False), (+0.175, False)):
            add_box(
                bm_low,
                (0.320, 0.022, 0.014 if active else 0.010),
                center=(side * 1.552, ls * 0.576, z_rail),
                bevel=0.002,
                mat_idx=_BM["alu_satin"] if active else _BM["gunmetal"],
            )
            add_box(
                bm_low,
                (0.320, 0.010, 0.032),
                center=(side * 1.552, ls * 0.584, z_rail + 0.010),
                mat_idx=_BM["gunmetal"],
            )


def _build_bay_interior_fitout(
    bm_low: bmesh.types.BMesh,
    bm_up: bmesh.types.BMesh,
    side: int,
    c: ZoneContracts,
) -> None:
    """Build L-tracks, braided harnesses, cannon connectors, wall-hugging DIN boxes & LEDs."""
    # 1. Extruded Aluminum L-Track Tie-Down Rails (floor + lower side jambs)
    for x_tr in (1.468, 1.618):
        _add_l_track_rail(
            bm_low,
            (side * x_tr, -0.495, -0.534),
            (side * x_tr, +0.495, -0.534),
            (0.0, 0.0, 1.0),
            width=0.036,
            height=0.013,
            hole_pitch=0.044,
            add_rings=True,
        )
    for ls in (-1, +1):
        for z_tr in (-0.285, -0.165):
            _add_l_track_rail(
                bm_low,
                (side * 1.425, ls * 0.582, z_tr),
                (side * 1.680, ls * 0.582, z_tr),
                (0.0, -ls, 0.0),
                width=0.032,
                height=0.012,
                hole_pitch=0.042,
                add_rings=False,
            )

    # 2. Wall-Hugging Peripheral DIN Breakout / Avionics & Science Interface Boxes
    # Strictly tucked into upper/lower edges (|Y| >= 0.35 m, X <= 1.46 m) leaving central cargo open
    # and maintaining clean clearance from mid-shelf (-0.040), z_cut (+0.360), and stays (+/-0.380)!
    ry90 = Matrix.Rotation(math.radians(90.0), 4, "Y")

    # Box A: Upper-Aft Avionics & Science DIN Breakout Unit (Z in [+0.180, +0.320] < z_cut)
    ax, ay, az = side * 1.418, -0.445, +0.250
    add_box(bm_low, (0.080, 0.178, 0.140), center=(ax, ay, az), bevel=0.006, mat_idx=_BM["gunmetal"])
    add_box(bm_low, (0.015, 0.154, 0.118), center=(side * 1.459, ay, az), bevel=0.004, mat_idx=_BM["alu_satin"])
    add_box(bm_low, (0.008, 0.124, 0.018), center=(side * 1.467, ay, az + 0.034), mat_idx=_BM["caution_yellow"])
    for sy in (-0.065, +0.065):
        for sz in (-0.046, +0.046):
            add_box(bm_low, (0.010, 0.016, 0.014), center=(side * 1.467, ay + sy, az + sz), bevel=0.002, mat_idx=_BM["alu_bright"])
    add_box(bm_low, (0.010, 0.110, 0.034), center=(side * 1.467, ay, az - 0.010), mat_idx=_BM["gunmetal_dark"])
    for dy, led_m in ((-0.036, _BM["led_green"]), (-0.012, _BM["led_green"]), (+0.012, _BM["led_amber"])):
        add_cyl(bm_low, 0.006, 0.006, 0.008, center=(side * 1.470, ay + dy, az - 0.042), segments=10, rot_mat=ry90, mat_idx=led_m)
    _add_cannon_connector(bm_low, (side * 1.415, ay - 0.044, az - 0.070), (0.0, 0.0, -1.0), code_mat=_BM["code_cyan"], radius=0.016)
    _add_cannon_connector(bm_low, (side * 1.415, ay + 0.036, az - 0.070), (0.0, 0.0, -1.0), code_mat=_BM["code_red"], radius=0.016)

    # Upper-Aft Machined Aluminum Bulkhead Junction Block (Z in [+0.036, +0.104], +65 mm ABOVE mid-shelf!)
    add_box(bm_low, (0.046, 0.168, 0.068), center=(side * 1.399, ay, +0.070), bevel=0.004, mat_idx=_BM["alu_satin"])
    add_box(bm_low, (0.010, 0.140, 0.044), center=(side * 1.423, ay, +0.070), bevel=0.002, mat_idx=_BM["gunmetal_dark"])
    for sy in (-0.068, +0.068):
        for sz in (-0.022, +0.022):
            add_cyl(bm_low, 0.004, 0.004, 0.008, center=(side * 1.425, ay + sy, +0.070 + sz), segments=6, rot_mat=ry90, mat_idx=_BM["titanium"])
    _add_cannon_connector(bm_low, (side * 1.404, ay - 0.044, +0.104), (0.0, 0.0, +1.0), code_mat=_BM["code_cyan"], radius=0.015)
    _add_cannon_connector(bm_low, (side * 1.404, ay + 0.036, +0.104), (0.0, 0.0, +1.0), code_mat=_BM["code_red"], radius=0.015)

    # Box B: Lower-Fore Power Distribution / Bus Relay Box (Z in [-0.300, -0.170], clear of shelf & lower stay!)
    bx, by, bz = side * 1.418, +0.450, -0.235
    add_box(bm_low, (0.078, 0.168, 0.130), center=(bx, by, bz), bevel=0.006, mat_idx=_BM["gunmetal"])
    add_box(bm_low, (0.014, 0.144, 0.108), center=(side * 1.458, by, bz), bevel=0.003, mat_idx=_BM["alu_satin"])
    for kz in range(4):
        add_box(bm_low, (0.010, 0.120, 0.006), center=(side * 1.466, by, bz + 0.012 + kz * 0.012), mat_idx=_BM["gunmetal_dark"])
    for dy in (-0.036, +0.014):
        add_box(bm_low, (0.015, 0.020, 0.026), center=(side * 1.468, by + dy, bz - 0.026), bevel=0.002, mat_idx=_BM["caution_yellow"])
    add_cyl(bm_low, 0.0065, 0.0065, 0.008, center=(side * 1.468, by + 0.048, bz - 0.026), segments=10, rot_mat=ry90, mat_idx=_BM["led_green"])
    _add_cannon_connector(bm_low, (side * 1.412, by - 0.010, bz - 0.065), (0.0, 0.0, -1.0), code_mat=_BM["code_red"], radius=0.016)

    # Lower-Aft Bulkhead Bus Distribution Manifold (Z in [-0.284, -0.196], clear of shelf & lower stay!)
    add_box(bm_low, (0.050, 0.160, 0.088), center=(side * 1.402, -0.445, -0.240), bevel=0.004, mat_idx=_BM["alu_satin"])
    add_box(bm_low, (0.010, 0.132, 0.060), center=(side * 1.428, -0.445, -0.240), bevel=0.002, mat_idx=_BM["gunmetal"])
    add_cyl(bm_low, 0.006, 0.006, 0.008, center=(side * 1.433, -0.445, -0.240), segments=10, rot_mat=ry90, mat_idx=_BM["led_green"])
    _add_cannon_connector(bm_low, (side * 1.406, -0.480, -0.284), (0.0, 0.0, -1.0), code_mat=_BM["code_cyan"], radius=0.015)
    _add_cannon_connector(bm_low, (side * 1.406, -0.410, -0.284), (0.0, 0.0, -1.0), code_mat=_BM["code_red"], radius=0.015)

    # Box C: Upper-Fore Compact Science / Sensor Patch Panel (Z in [+0.198, +0.318] < z_cut)
    cx, cy, cz = side * 1.410, +0.455, +0.258
    add_box(bm_low, (0.068, 0.154, 0.120), center=(cx, cy, cz), bevel=0.005, mat_idx=_BM["gunmetal"])
    add_box(bm_low, (0.012, 0.132, 0.100), center=(side * 1.446, cy, cz), bevel=0.003, mat_idx=_BM["alu_bright"])
    add_box(bm_low, (0.006, 0.112, 0.016), center=(side * 1.453, cy, cz + 0.032), mat_idx=_BM["caution_yellow"])
    for dy in (-0.036, 0.000, +0.036):
        add_cyl(bm_low, 0.010, 0.009, 0.015, center=(side * 1.456, cy + dy, cz - 0.006), segments=12, rot_mat=ry90, mat_idx=_BM["titanium"])
        add_cyl(bm_low, 0.005, 0.005, 0.008, center=(side * 1.463, cy + dy, cz - 0.006), segments=8, rot_mat=ry90, mat_idx=_BM["copper_gold"])
    add_cyl(bm_low, 0.0055, 0.0055, 0.008, center=(side * 1.454, cy - 0.040, cz - 0.034), segments=10, rot_mat=ry90, mat_idx=_BM["led_green"])
    add_cyl(bm_low, 0.0055, 0.0055, 0.008, center=(side * 1.454, cy - 0.018, cz - 0.034), segments=10, rot_mat=ry90, mat_idx=_BM["led_amber"])
    _add_cannon_connector(bm_low, (side * 1.408, cy + 0.020, cz - 0.060), (0.0, 0.0, -1.0), code_mat=_BM["code_amber"], radius=0.014)

    # Upper-Fore Sensor Bulkhead Junction Block (Z in [+0.048, +0.112], +77 mm ABOVE mid-shelf!)
    add_box(bm_low, (0.044, 0.126, 0.064), center=(side * 1.398, cy, +0.080), bevel=0.004, mat_idx=_BM["alu_satin"])
    add_box(bm_low, (0.008, 0.100, 0.040), center=(side * 1.421, cy, +0.080), bevel=0.002, mat_idx=_BM["gunmetal_dark"])
    _add_cannon_connector(bm_low, (side * 1.402, cy + 0.020, +0.112), (0.0, 0.0, +1.0), code_mat=_BM["code_amber"], radius=0.014)

    # 3. Bulkhead Pass-Through Cannon Connectors & Braided Harnesses (ZERO conduits crossing mid-shelf!)
    _add_cannon_connector(bm_low, (side * 1.376, -0.180, -0.492), (side, 0.0, 0.0), code_mat=_BM["code_red"], radius=0.019)
    _add_cannon_connector(bm_low, (side * 1.376, -0.095, -0.492), (side, 0.0, 0.0), code_mat=_BM["code_cyan"], radius=0.017)
    _add_cannon_connector(bm_low, (side * 1.376, +0.180, -0.492), (side, 0.0, 0.0), code_mat=_BM["code_amber"], radius=0.017)

    # Upper-Aft braided pigtails: Box A bottom plugs -> Upper-Aft Junction Block (Z in [+0.124, +0.162])
    add_bent_tube(
        bm_low,
        [
            (side * 1.415, ay - 0.044, +0.162),
            (side * 1.418, ay - 0.044, +0.143),
            (side * 1.404, ay - 0.044, +0.124),
        ],
        0.0080,
        segments=12,
        mat_idx=_BM["braided_steel"],
    )
    add_bent_tube(
        bm_low,
        [
            (side * 1.415, ay + 0.036, +0.162),
            (side * 1.418, ay + 0.036, +0.143),
            (side * 1.404, ay + 0.036, +0.124),
        ],
        0.0075,
        segments=12,
        mat_idx=_BM["braided_steel"],
    )
    # Upper-Fore braided pigtail: Box C bottom plug -> Upper-Fore Junction Block (Z in [+0.132, +0.180])
    add_bent_tube(
        bm_low,
        [
            (side * 1.408, cy + 0.020, +0.180),
            (side * 1.414, cy + 0.020, +0.156),
            (side * 1.402, cy + 0.020, +0.132),
        ],
        0.0072,
        segments=10,
        mat_idx=_BM["braided_steel"],
    )

    # Lower floor-trough braided stainless power trunk: bulkhead -> floor trough -> Lower-Fore Box B (Z <= -0.320)
    add_bent_tube(
        bm_low,
        [
            (side * 1.404, -0.180, -0.492),
            (side * 1.414, -0.180, -0.514),
            (side * 1.414, +0.440, -0.514),
            (side * 1.412, +0.440, -0.320),
        ],
        0.0095,
        segments=12,
        mat_idx=_BM["braided_steel"],
    )
    # Lower-Fore sensor jumper along floor trough into Box B trunk
    add_bent_tube(
        bm_low,
        [
            (side * 1.404, +0.180, -0.492),
            (side * 1.400, +0.180, -0.504),
            (side * 1.400, +0.400, -0.504),
            (side * 1.400, +0.400, -0.300),
        ],
        0.0072,
        segments=10,
        mat_idx=_BM["braided_steel"],
    )
    # Lower-Aft braided data & power feeders: bulkhead -> floor trough -> Lower-Aft Manifold (Z <= -0.304)
    add_bent_tube(
        bm_low,
        [
            (side * 1.404, -0.095, -0.492),
            (side * 1.400, -0.095, -0.514),
            (side * 1.400, -0.480, -0.514),
            (side * 1.406, -0.480, -0.304),
        ],
        0.0085,
        segments=12,
        mat_idx=_BM["braided_steel"],
    )
    add_bent_tube(
        bm_low,
        [
            (side * 1.414, -0.180, -0.514),
            (side * 1.414, -0.410, -0.514),
            (side * 1.406, -0.410, -0.304),
        ],
        0.0075,
        segments=10,
        mat_idx=_BM["braided_steel"],
    )

    # Cable P-clamp retaining collars along floor trough & lower/upper risers
    for yc in (-0.36, -0.22, 0.00, +0.24, +0.36):
        add_box(bm_low, (0.034, 0.014, 0.020), center=(side * 1.408, yc, -0.514), bevel=0.002, mat_idx=_BM["gunmetal"])
    for yc_r, zc_r in ((-0.480, -0.410), (-0.410, -0.410), (+0.440, -0.410), (-0.489, +0.143), (-0.409, +0.143), (+0.475, +0.156)):
        add_box(bm_low, (0.024, 0.020, 0.012), center=(side * 1.408, yc_r, zc_r), bevel=0.002, mat_idx=_BM["gunmetal"])

    # Dedicated upper ceiling-LED braided feed lead (strictly in Lander_LockersUpper, Z >= +0.425, clear above stay!)
    _add_cannon_connector(bm_up, (side * 1.376, -0.460, +0.450), (side, 0.0, 0.0), code_mat=_BM["code_amber"], radius=0.014)
    add_bent_tube(
        bm_up,
        [
            (side * 1.400, -0.460, +0.450),
            (side * 1.412, -0.460, +0.520),
            (side * 1.495, -0.440, +0.520),
        ],
        0.0068,
        segments=10,
        mat_idx=_BM["braided_steel"],
    )

    # 4. Removable Perforated Aluminum Mid-Shelf (14 through-holes + side slide brackets)
    _build_perforated_mid_shelf(bm_low, side, c)

    # 5. Two Recessed Warm-White Ceiling LED Strip Light Fixtures (Lander_LockersUpper, Z = +0.526 m)
    for x_led in (1.505, 1.655):
        add_box(bm_up, (0.044, 0.860, 0.022), center=(side * x_led, 0.0, +0.528), bevel=0.003, mat_idx=_BM["gunmetal"])
        add_box(bm_up, (0.026, 0.810, 0.013), center=(side * x_led, 0.0, +0.519), mat_idx=_BM["led_warm"])
        for ye in (-0.420, +0.420):
            add_box(bm_up, (0.048, 0.020, 0.024), center=(side * x_led, ye, +0.527), bevel=0.002, mat_idx=_BM["alu_bright"])
        for yl in (-0.27, 0.0, +0.27):
            add_box(bm_up, (0.032, 0.008, 0.015), center=(side * x_led, yl, +0.518), mat_idx=_BM["gunmetal_dark"])

    # 6. Two Subtle Floor-Lip Linear Diffusers (Lander_LockersLower, Z = -0.526 m)
    for y_ctr in (-0.270, +0.270):
        xm = _cyl_x(side, y_ctr, 1.712)
        rot = _cyl_rot(side, y_ctr, 1.712)
        add_box(bm_low, (0.022, 0.360, 0.014), center=(xm, y_ctr, -0.526), rot_mat=rot, bevel=0.002, mat_idx=_BM["gunmetal"])
        xl = _cyl_x(side, y_ctr, 1.706)
        add_box(bm_low, (0.012, 0.330, 0.008), center=(xl, y_ctr, -0.522), rot_mat=rot, mat_idx=_BM["led_warm"])


def _build_static_hinges_and_fixed_clevises(
    bm_low: bmesh.types.BMesh,
    bm_up: bmesh.types.BMesh,
    side: int,
    p: Mk3LanderParams,
    c: ZoneContracts,
) -> None:
    """Build static exterior titanium hinge barrel fairings (4/bay) & 4 bay-side gas-stay clevises."""
    z_cut = c.z_section_cut
    for ls in (-1, +1):
        hx, hy, _ = locker_door_hinge_world(side, ls, p)

        # 2 exterior machined titanium hinge barrel fairings per leaf (Z = -0.260 & +0.260, clear of stays & z_cut!)
        for zh in (-0.260, +0.260):
            # Paired upper & lower static barrel knuckles leaving center 38 mm slot for moving door knuckle
            for dz_k in (-0.036, +0.036):
                add_cyl(bm_low, 0.0165, 0.0165, 0.032, center=(hx, hy, zh + dz_k), segments=18, mat_idx=_BM["titanium"])
                # Streamlined mounting foot fairing tucking cleanly onto the gunmetal aperture jamb
                p_jamb = Vector((side * 1.768, ls * 0.592, zh + dz_k))
                p_hinge = Vector((hx, hy, zh + dz_k))
                dv = p_hinge - p_jamb
                ang = math.atan2(dv.y, dv.x)
                mid = 0.5 * (p_jamb + p_hinge)
                add_box(
                    bm_low,
                    (dv.length, 0.026, 0.028),
                    center=(mid.x, mid.y, mid.z),
                    rot_mat=Matrix.Rotation(ang, 4, "Z"),
                    bevel=0.004,
                    mat_idx=_BM["titanium"],
                )
            # Continuous dark MoS2 dry-lubricated hinge pin through all 3 knuckles
            add_cyl(bm_low, 0.0085, 0.0085, 0.112, center=(hx, hy, zh), segments=14, mat_idx=_BM["graphite"])
            # Machined pin retaining end-caps (top & bottom)
            for dz_c in (-0.055, +0.055):
                add_cyl(bm_low, 0.0115, 0.0105, 0.006, center=(hx, hy, zh + dz_c), segments=12, mat_idx=_BM["gunmetal_dark"])

        # Fixed bay-side machined titanium clevis fork brackets at exact stay anchor_fixed (Z = +/-0.380)
        # Upper fixed clevis (+0.380) sits strictly >= +0.362 in Lander_LockersUpper; lower (-0.380) in Lower!
        for zs in p.locker_stay_z:
            bm_dst = bm_low if zs < z_cut else bm_up
            fx = side * p.locker_stay_frame_x   # +/-1.380
            fy = ls * p.locker_stay_frame_y     # +/-0.580
            # Mounting base plate bolted to bay jamb wall (strictly |Y| <= 0.596, half-h 18 mm -> clears z_cut!)
            add_box(bm_dst, (0.046, 0.012, 0.036), center=(fx, ls * 0.590, zs), bevel=0.0025, mat_idx=_BM["titanium"])
            # Paired upper & lower clevis fork ears straddling barrel eye (+/-14.5 mm in Z)
            for dz_e in (-0.0145, +0.0145):
                add_box(bm_dst, (0.034, 0.024, 0.0065), center=(fx, fy + ls * 0.004, zs + dz_e), bevel=0.0015, mat_idx=_BM["titanium"])
                add_cyl(bm_dst, 0.0155, 0.0155, 0.0065, center=(fx, fy, zs + dz_e), segments=16, mat_idx=_BM["titanium"])
            # Vertical MoS2 clevis pin at exact anchor_fixed
            add_cyl(bm_dst, 0.0065, 0.0065, 0.036, center=(fx, fy, zs), segments=12, mat_idx=_BM["graphite"])


# ---------------------------------------------------------------------------
# Sub-Assembly 3: High-Detail Curved Bi-Fold Clamshell Doors (4 Leaves)
# ---------------------------------------------------------------------------


def _warp_hinge_corner(y_abs: float, z: float, yc: float, zc: float) -> tuple[float, float]:
    """Map hinge-side corner quadrant concentrically onto exact quarter-circle arc (zero poles)."""
    dy = y_abs - yc
    dz = abs(z) - zc
    if dy > 1e-6 and dz > 1e-6:
        m = max(dy, dz)
        d = math.hypot(dy, dz)
        scale = m / d
        y_abs = yc + dy * scale
        z = math.copysign(zc + dz * scale, z)
    return (y_abs, z)


def _door_r_profiles(
    y_abs: float, z: float, r_out: float, r_in: float, z_max: float, corner_r: float, z_stay: float
) -> tuple[float, float, int, int]:
    """Evaluate exact outer/inner cylinder radii and material indices for restrained ReStock door skin."""
    y_min, y_max = 0.006, 0.576
    yc, zc = y_max - corner_r, z_max - corner_r

    # Distance inside perimeter boundary (for clean 6 mm outer chamfer)
    if y_abs > yc and abs(z) > zc:
        edge_d = corner_r - math.hypot(y_abs - yc, abs(z) - zc)
    else:
        edge_d = min(y_abs - y_min, y_max - y_abs, z_max - abs(z))

    ro = r_out
    mat_out = _DM["white_hull"]

    # Restrained ReStock outer skin: broad uninterrupted matte white + clean perimeter chamfer + handle pocket only
    if edge_d < 0.0065:
        t = max(0.0, edge_d / 0.0065)
        ro = r_out - 0.006 * (1.0 - t)
    elif 0.034 <= y_abs <= 0.126 and abs(z) <= 0.090:
        if 0.044 <= y_abs <= 0.116 and abs(z) <= 0.078:
            ro = r_out - 0.022
            mat_out = _DM["gunmetal_dark"]
        else:
            ro = r_out - 0.006
            mat_out = _DM["gunmetal"]

    # Inner face: 3 deep concave stamped stiffening cavity bays + continuous stay-sweep relief channel
    # from the door clevis (|Y| = 0.335) all the way to the hinge edge (|Y| = 0.576) at Z = +/-z_stay!
    ri = r_in
    mat_in = _DM["alu_satin"]
    in_stay_channel = (0.335 <= y_abs <= 0.576) and (abs(abs(z) - z_stay) <= 0.042)
    if in_stay_channel:
        ri = r_out - 0.008  # 1.867 m (crisp 8 mm outer skin backing; clears 108 deg stay sweep!)
        mat_in = _DM["gunmetal_dark"]
    else:
        for zb0, zb1 in ((-0.314, -0.155), (-0.115, +0.115), (+0.155, +0.314)):
            if 0.068 <= y_abs <= 0.505 and zb0 <= z <= zb1:
                if 0.082 <= y_abs <= 0.491 and (zb0 + 0.014) <= z <= (zb1 - 0.014):
                    ri = r_in + 0.029
                    mat_in = _DM["orthogrid_pocket"]
                else:
                    ri = r_in + 0.014
                    mat_in = _DM["white_panel_alt"]
                break

    return (ro, ri, mat_out, mat_in)


def _build_door_leaf_object(
    side: int,
    leaf_sign: int,
    p: Mk3LanderParams,
    c: ZoneContracts,
    door_mats: Sequence[bpy.types.Material],
    coll: bpy.types.Collection,
) -> tuple[bpy.types.Object, bpy.types.Object]:
    """Build one animated curved bi-fold clamshell door leaf + its pivot Empty."""
    tag = f"{'R' if side > 0 else 'L'}_{'F' if leaf_sign > 0 else 'A'}"
    hx, hy, _ = locker_door_hinge_world(side, leaf_sign, p)

    pivot = bpy.data.objects.new(f"Lander_DoorPivot_{tag}", None)
    pivot.empty_display_type = "ARROWS"
    pivot.empty_display_size = 0.14
    pivot.location = Vector((hx, hy, 0.0))
    pivot.rotation_mode = "XYZ"
    coll.objects.link(pivot)

    bm = bmesh.new()
    r_out = c.locker_outer_r          # 1.875 m
    r_in = p.locker_door_inner_r      # 1.815 m
    z_stay = abs(p.locker_stay_z[1])  # 0.380 m
    y_max = 0.576
    z_max = c.locker_half_z - 0.024   # 0.536 m (fits cleanly inside +/-0.560 bezel!)
    corner_r = max(0.020, c.locker_corner_r - 0.024)  # 0.066 m
    yc, zc = y_max - corner_r, z_max - corner_r

    def _to_local(wx: float, wy: float, wz: float) -> Vector:
        return Vector((wx - hx, wy - hy, wz))

    # 1. Structured watertight sculpted curved door body (clean ReStock outer skin + sculpted inner bays)
    ys_raw = (
        0.006, 0.012, 0.034, 0.044, 0.068, 0.082, 0.116, 0.126,
        0.195, 0.265, 0.335, 0.385, 0.435,
        0.491, 0.505, 0.510, 0.532, 0.554, 0.570, 0.576,
    )
    zs_raw = (
        -0.536, -0.530, -0.510, -0.490, -0.470,
        -0.442, -0.422, -0.380, -0.338,
        -0.314, -0.300, -0.235, -0.169, -0.155,
        -0.115, -0.101, -0.090, -0.078, 0.000, +0.078, +0.090, +0.101, +0.115,
        +0.155, +0.169, +0.235, +0.300, +0.314,
        +0.338, +0.380, +0.422, +0.442,
        +0.470, +0.490, +0.510, +0.530, +0.536,
    )
    ny = len(ys_raw)
    nz = len(zs_raw)

    v_out: list[list[bmesh.types.BMVert]] = []
    v_in: list[list[bmesh.types.BMVert]] = []
    grid_yz: list[list[tuple[float, float]]] = []

    for iy, yr in enumerate(ys_raw):
        col_o, col_i, col_yz = [], [], []
        for iz, zr in enumerate(zs_raw):
            ya, z = _warp_hinge_corner(yr, zr, yc, zc)
            ro, ri, _, _ = _door_r_profiles(ya, z, r_out, r_in, z_max, corner_r, z_stay)
            wy = leaf_sign * ya
            col_o.append(bm.verts.new(_to_local(_cyl_x(side, wy, ro), wy, z)))
            col_i.append(bm.verts.new(_to_local(_cyl_x(side, wy, ri), wy, z)))
            col_yz.append((ya, z))
        v_out.append(col_o)
        v_in.append(col_i)
        grid_yz.append(col_yz)

    body_faces: list[bmesh.types.BMFace] = []
    face_mats: list[tuple[bmesh.types.BMFace, int]] = []
    flip_w = (side * leaf_sign) < 0

    def _emit_body_quad(vs: list[bmesh.types.BMVert], mat_idx: int) -> None:
        try:
            f = bm.faces.new(list(reversed(vs)) if flip_w else vs)
            body_faces.append(f)
            face_mats.append((f, mat_idx))
        except ValueError:
            pass

    for iy in range(ny - 1):
        for iz in range(nz - 1):
            ym = 0.25 * (grid_yz[iy][iz][0] + grid_yz[iy + 1][iz][0] + grid_yz[iy + 1][iz + 1][0] + grid_yz[iy][iz + 1][0])
            zm = 0.25 * (grid_yz[iy][iz][1] + grid_yz[iy + 1][iz][1] + grid_yz[iy + 1][iz + 1][1] + grid_yz[iy][iz + 1][1])
            _, _, mo, mi = _door_r_profiles(ym, zm, r_out, r_in, z_max, corner_r, z_stay)
            _emit_body_quad([v_out[iy][iz], v_out[iy + 1][iz], v_out[iy + 1][iz + 1], v_out[iy][iz + 1]], mo)
            _emit_body_quad([v_in[iy][iz], v_in[iy][iz + 1], v_in[iy + 1][iz + 1], v_in[iy + 1][iz]], mi)

    # Stitch closed perimeter rim around all 4 edges with exact consistent outward manifold winding
    for iz in range(nz - 1):
        _emit_body_quad([v_out[0][iz], v_out[0][iz + 1], v_in[0][iz + 1], v_in[0][iz]], _DM["gunmetal"])
        _emit_body_quad([v_out[-1][iz + 1], v_out[-1][iz], v_in[-1][iz], v_in[-1][iz + 1]], _DM["gunmetal"])
    for iy in range(ny - 1):
        _emit_body_quad([v_out[iy + 1][0], v_out[iy][0], v_in[iy][0], v_in[iy + 1][0]], _DM["gunmetal"])
        _emit_body_quad([v_out[iy][-1], v_out[iy + 1][-1], v_in[iy + 1][-1], v_in[iy][-1]], _DM["gunmetal"])

    bmesh.ops.recalc_face_normals(bm, faces=body_faces)
    for f, m_idx in face_mats:
        if f.is_valid:
            f.material_index = m_idx

    # 2. Outer Flush Pull-Handle Bezel + Safety-Yellow Spring Latch Lever (strictly <= R = 1.875 m)
    y_h = leaf_sign * 0.080
    rot_h = _cyl_rot(side, y_h, r_out - 0.008)
    for dz_f in (-0.082, +0.082):
        p_loc = _to_local(_cyl_x(side, y_h, r_out - 0.007), y_h, dz_f)
        add_box(bm, (0.012, 0.088, 0.010), center=tuple(p_loc), rot_mat=rot_h, bevel=0.002, mat_idx=_DM["gunmetal"])
    y_lev = leaf_sign * 0.068
    p_lev = _to_local(_cyl_x(side, y_lev, r_out - 0.009), y_lev, 0.0)
    add_box(bm, (0.012, 0.036, 0.118), center=tuple(p_lev), rot_mat=rot_h, bevel=0.003, mat_idx=_DM["caution_yellow"])
    for dz_p in (-0.064, +0.064):
        p_pin = _to_local(_cyl_x(side, leaf_sign * 0.056, r_out - 0.012), leaf_sign * 0.056, dz_p)
        add_cyl(bm, 0.005, 0.005, 0.016, center=tuple(p_pin), segments=10, mat_idx=_DM["alu_bright"])
    p_grip = _to_local(_cyl_x(side, leaf_sign * 0.092, r_out - 0.016), leaf_sign * 0.092, 0.0)
    add_box(bm, (0.008, 0.014, 0.088), center=tuple(p_grip), rot_mat=rot_h, mat_idx=_DM["gunmetal"])

    # 3. Extruded EPDM Labyrinth Rubber Seal Lip along 12 mm Center Split Seam (0.0 mm overlap!)
    seal_h = 2.0 * z_max - 0.008  # 1.064 m
    if leaf_sign > 0:
        p_seal = _to_local(_cyl_x(side, +0.0035, 1.846), +0.0035, 0.0)
        add_box(bm, (0.052, 0.006, seal_h), center=tuple(p_seal), bevel=0.0012, mat_idx=_DM["rubber_seal"])
        p_lip = _to_local(_cyl_x(side, -0.0015, 1.8635), -0.0015, 0.0)
        add_box(bm, (0.015, 0.007, seal_h), center=tuple(p_lip), bevel=0.0012, mat_idx=_DM["rubber_seal"])
    else:
        p_seal = _to_local(_cyl_x(side, -0.0035, 1.8345), -0.0035, 0.0)
        add_box(bm, (0.037, 0.006, seal_h), center=tuple(p_seal), bevel=0.0012, mat_idx=_DM["rubber_seal"])

    # 4. Inner Sculpted Stiffener Mini-Ribs inside Each Concave Bay + Inner Perimeter EPDM Gasket Bead
    for zb0, zb1 in ((-0.300, -0.169), (-0.101, +0.101), (+0.169, +0.300)):
        zm = 0.5 * (zb0 + zb1)
        bh = zb1 - zb0 - 0.012
        for y_rib in (0.195, 0.375):
            wy = leaf_sign * y_rib
            p_r = _to_local(_cyl_x(side, wy, r_in + 0.022), wy, zm)
            add_box(
                bm,
                (0.014, 0.016, bh),
                center=tuple(p_r),
                rot_mat=_cyl_rot(side, wy, r_in + 0.022),
                bevel=0.0025,
                mat_idx=_DM["alu_satin"],
            )
        for k in range(5):
            yk = leaf_sign * (0.110 + k * 0.088)
            p_h = _to_local(_cyl_x(side, yk, r_in + 0.023), yk, zm)
            add_box(
                bm,
                (0.012, 0.090, 0.014),
                center=tuple(p_h),
                rot_mat=_cyl_rot(side, yk, r_in + 0.023),
                bevel=0.002,
                mat_idx=_DM["alu_satin"],
            )

    # Inner perimeter extruded black EPDM gasket bead (interrupted cleanly at stay channels +/-z_stay)
    for zg in (-(z_max - 0.018), +(z_max - 0.018)):
        for k in range(6):
            yk = leaf_sign * (0.048 + k * 0.088)
            p_g = _to_local(_cyl_x(side, yk, r_in - 0.001), yk, zg)
            add_box(bm, (0.008, 0.092, 0.014), center=tuple(p_g), rot_mat=_cyl_rot(side, yk, r_in), mat_idx=_DM["rubber_seal"])
    for za, zb in ((-0.506, -0.430), (-0.330, +0.330), (+0.430, +0.506)):
        p_gh = _to_local(_cyl_x(side, leaf_sign * 0.558, r_in - 0.001), leaf_sign * 0.558, 0.5 * (za + zb))
        add_box(bm, (0.008, 0.014, zb - za), center=tuple(p_gh), rot_mat=_cyl_rot(side, leaf_sign * 0.558, r_in), mat_idx=_DM["rubber_seal"])

    # 5. Reinforced Upper & Lower Gas-Stay Clevis Mount Brackets at EXACT moving pin (p.locker_stay_z = +/-0.380 m)
    for zs in p.locker_stay_z:
        mx, my, mz = locker_door_point_world(
            p.locker_stay_door_along, p.locker_stay_door_inboard, zs, side, leaf_sign, 0.0, p
        )
        ml = _to_local(mx, my, mz)
        rot_c = _cyl_rot(side, my, math.hypot(mx, my))
        p_back = _to_local(_cyl_x(side, my, r_out - 0.012), my, zs)
        add_box(bm, (0.014, 0.088, 0.050), center=tuple(p_back), rot_mat=rot_c, bevel=0.0025, mat_idx=_DM["titanium"])
        for dz_e in (-0.0145, +0.0145):
            p_ear = Vector((ml.x + side * 0.022, ml.y, ml.z + dz_e))
            add_box(bm, (0.056, 0.032, 0.0065), center=tuple(p_ear), rot_mat=rot_c, bevel=0.0015, mat_idx=_DM["titanium"])
            add_cyl(bm, 0.0155, 0.0155, 0.0065, center=(ml.x, ml.y, ml.z + dz_e), segments=16, mat_idx=_DM["titanium"])
        add_cyl(bm, 0.0065, 0.0065, 0.036, center=(ml.x, ml.y, ml.z), segments=12, mat_idx=_DM["graphite"])

    # 6. Moving Exterior Titanium Center Hinge Knuckles & Swan-Neck Straps (2 per leaf, Z = +/-0.260)
    for zh in (-0.260, +0.260):
        # Center barrel coaxial with pivot at local (0, 0, zh) — rotates smoothly around static MoS2 pin!
        add_cyl(bm, 0.0165, 0.0165, 0.035, center=(0.0, 0.0, zh), segments=18, mat_idx=_DM["titanium"])
        # Swan-neck titanium strap connecting hinge barrel to door outer hinge margin
        p_door_edge = _to_local(_cyl_x(side, leaf_sign * 0.548, r_out - 0.006), leaf_sign * 0.548, zh)
        p_piv = Vector((0.0, 0.0, zh))
        dv = p_door_edge - p_piv
        ang = math.atan2(dv.y, dv.x)
        mid = 0.5 * (p_piv + p_door_edge)
        add_box(
            bm,
            (dv.length + 0.010, 0.020, 0.030),
            center=(mid.x, mid.y, mid.z),
            rot_mat=Matrix.Rotation(ang, 4, "Z"),
            bevel=0.0035,
            mat_idx=_DM["titanium"],
        )
        # Flush bolted strap pad on door outer cheek (strictly <= R = 1.875 m)
        p_pad = _to_local(_cyl_x(side, leaf_sign * 0.538, r_out - 0.006), leaf_sign * 0.538, zh)
        add_box(
            bm,
            (0.010, 0.042, 0.046),
            center=tuple(p_pad),
            rot_mat=_cyl_rot(side, leaf_sign * 0.538, r_out),
            bevel=0.002,
            mat_idx=_DM["titanium"],
        )

    door_obj = finalize_mesh(f"Lander_LockerDoor_{tag}", bm, coll, door_mats)
    door_obj.parent = pivot
    return (pivot, door_obj)


# ---------------------------------------------------------------------------
# Sub-Assembly 4: 8 Detailed 2-Body Telescoping Hydraulic Gas-Stay Struts
# ---------------------------------------------------------------------------


def _build_gas_stay_pair(
    tag: str,
    p: Mk3LanderParams,
    stay_mats: Sequence[bpy.types.Material],
    coll: bpy.types.Collection,
) -> tuple[bpy.types.Object, bpy.types.Object]:
    """Build one hero-visible 2-body telescoping gas-stay strut (R=20 mm barrel + R=12 mm chrome rod).

    Local basis (guaranteed by ``solve_locker_stay``):
      - ``+Z`` runs along strut from pin center (``z = 0``) to opposite end.
      - ``Y`` is exact world ``+Z`` (vertical clevis hinge pin axis).
    """
    rx90 = Matrix.Rotation(math.radians(90.0), 4, "X")
    l_bar = p.locker_stay_barrel_len   # 0.420 m
    l_rod = p.locker_stay_rod_len      # 0.405 m

    # --- 1. Dark Anodized Titanium Hydraulic Barrel (`R = 0.020 m`, `z = 0.0 -> 0.420 m`) ---
    bm_bar = bmesh.new()

    # Fixed clevis eye centered at exact pin origin (0, 0, 0), pin axis along local Y
    add_cyl(bm_bar, 0.0150, 0.0150, 0.019, center=(0.0, 0.0, 0.0), segments=18, rot_mat=rx90, mat_idx=_SM["titanium"])
    add_cyl(bm_bar, 0.0102, 0.0102, 0.020, center=(0.0, 0.0, 0.0), segments=16, rot_mat=rx90, mat_idx=_SM["copper_gold"])
    add_cyl(bm_bar, 0.0068, 0.0068, 0.021, center=(0.0, 0.0, 0.0), segments=12, rot_mat=rx90, mat_idx=_SM["graphite"])

    # Tapered base end-cap shoulder (`z = 0.012 .. 0.038`)
    add_lathe(
        bm_bar,
        [
            (0.0100, 0.012),
            (0.0135, 0.020),
            (0.0215, 0.026),
            (0.0215, 0.036),
            (0.0200, 0.038),
        ],
        segments=20,
        mat_idx=_SM["gunmetal"],
        cap_bottom=True,
        cap_top=True,
    )

    # Main dark anodized titanium pressure cylinder tube (`R = 0.020 m`, `z = 0.038 .. 0.374`)
    add_lathe(
        bm_bar,
        [
            (0.0200, 0.038),
            (0.0204, 0.042),
            (0.0204, 0.072),
            (0.0190, 0.074),
            (0.0190, 0.080),
            (0.0204, 0.082),
            (0.0204, 0.358),
            (0.0190, 0.360),
            (0.0190, 0.366),
            (0.0204, 0.368),
            (0.0200, 0.374),
        ],
        segments=24,
        mat_idx=_SM["titanium_blued"],
        cap_bottom=True,
        cap_top=True,
    )

    # Bright machined aluminum reinforcement rings framing the dark anodized tube
    add_cyl(bm_bar, 0.0210, 0.0210, 0.008, center=(0.0, 0.0, 0.095), segments=24, mat_idx=_SM["alu_bright"])
    add_cyl(bm_bar, 0.0210, 0.0210, 0.008, center=(0.0, 0.0, 0.345), segments=24, mat_idx=_SM["alu_bright"])

    # High-visibility safety-yellow machined gland collar ring & hex nut (`z = 0.374 .. 0.404`)
    add_cyl(bm_bar, 0.0235, 0.0235, 0.016, center=(0.0, 0.0, 0.382), segments=6, mat_idx=_SM["caution_yellow"])
    add_lathe(
        bm_bar,
        [
            (0.0228, 0.390),
            (0.0222, 0.402),
            (0.0180, 0.404),
        ],
        segments=24,
        mat_idx=_SM["caution_yellow"],
        cap_bottom=True,
        cap_top=True,
    )

    # Recessed black EPDM dust-wiper seal ring at barrel mouth (`z = 0.404 .. l_bar`)
    add_lathe(
        bm_bar,
        [
            (0.0178, 0.404),
            (0.0178, l_bar - 0.003),
            (0.0142, l_bar),
            (0.0124, l_bar),
        ],
        segments=24,
        mat_idx=_SM["rubber_seal"],
        cap_bottom=True,
        cap_top=True,
    )

    bar_obj = finalize_mesh(f"Lander_LockerStayBarrel_{tag}", bm_bar, coll, stay_mats)
    bar_obj.rotation_mode = "QUATERNION"

    # --- 2. Bright Mirror-Chrome Piston Rod (`R = 0.012 m`) + Heim Rod-End Eye (`z = 0.0 -> 0.405 m`) ---
    bm_rod = bmesh.new()

    # Machined titanium Heim rod-end eye centered at exact moving pin (0, 0, 0), pin axis along local Y
    add_cyl(bm_rod, 0.0140, 0.0140, 0.018, center=(0.0, 0.0, 0.0), segments=18, rot_mat=rx90, mat_idx=_SM["titanium"])
    add_cyl(bm_rod, 0.0102, 0.0102, 0.0195, center=(0.0, 0.0, 0.0), segments=16, rot_mat=rx90, mat_idx=_SM["chrome"])
    add_cyl(bm_rod, 0.0068, 0.0068, 0.0205, center=(0.0, 0.0, 0.0), segments=12, rot_mat=rx90, mat_idx=_SM["graphite"])

    # Compact hex jam-nut & seating washer (`z = 0.013 .. 0.023` — clears barrel wiper at 0.025 m at 0°!)
    add_cyl(bm_rod, 0.0095, 0.0095, 0.010, center=(0.0, 0.0, 0.016), segments=14, mat_idx=_SM["titanium"])
    add_cyl(bm_rod, 0.0145, 0.0145, 0.0065, center=(0.0, 0.0, 0.0175), segments=6, mat_idx=_SM["gunmetal"])
    add_cyl(bm_rod, 0.0136, 0.0136, 0.0025, center=(0.0, 0.0, 0.0218), segments=18, mat_idx=_SM["alu_bright"])

    # Bright mirror-chrome precision-ground piston rod (`R = 0.012 m`, `z = 0.023 .. 0.405 m`)
    rod_shaft_len = l_rod - 0.023
    add_cyl(
        bm_rod,
        0.0120,
        0.0120,
        rod_shaft_len,
        center=(0.0, 0.0, 0.023 + 0.5 * rod_shaft_len),
        segments=24,
        mat_idx=_SM["chrome"],
    )

    rod_obj = finalize_mesh(f"Lander_LockerStayRod_{tag}", bm_rod, coll, stay_mats)
    rod_obj.rotation_mode = "QUATERNION"
    return (bar_obj, rod_obj)


# ---------------------------------------------------------------------------
# Public Zone Entry Point
# ---------------------------------------------------------------------------


def build_side_lockers(
    p: Mk3LanderParams,
    c: ZoneContracts,
    mats: dict[str, bpy.types.Material],
    coll_lander: bpy.types.Collection,
) -> dict[str, object]:
    """Build Port & Starboard ModuleCargoBay lockers, 4 curved bi-fold doors, and 8 gas stays."""
    bay_mats = [mats[k] for k in _BAY_MAT_KEYS]
    door_mats = [mats[k] for k in _DOOR_MAT_KEYS]
    stay_mats = [mats[k] for k in _STAY_MAT_KEYS]

    bm_low = bmesh.new()
    bm_up = bmesh.new()

    for side in (-1, +1):
        _build_bay_perimeter_and_cavity(bm_low, bm_up, side, p, c)
        _build_orthogrid_backwall(bm_low, bm_up, side, c)
        _build_bay_interior_fitout(bm_low, bm_up, side, c)
        _build_static_hinges_and_fixed_clevises(bm_low, bm_up, side, p, c)

    obj_low = finalize_mesh("Lander_LockersLower", bm_low, coll_lander, bay_mats)
    obj_up = finalize_mesh("Lander_LockersUpper", bm_up, coll_lander, bay_mats)

    door_pivots: dict[tuple[int, int], bpy.types.Object] = {}
    locker_stays: list[tuple[int, int, float, bpy.types.Object, bpy.types.Object]] = []

    for side in (-1, +1):
        for leaf_sign in (-1, +1):
            piv, _door_obj = _build_door_leaf_object(side, leaf_sign, p, c, door_mats, coll_lander)
            door_pivots[(side, leaf_sign)] = piv

            for z_idx, zs in enumerate(p.locker_stay_z):
                tag = f"{'R' if side > 0 else 'L'}_{'F' if leaf_sign > 0 else 'A'}_{'U' if z_idx == 1 else 'D'}"
                bar_obj, rod_obj = _build_gas_stay_pair(tag, p, stay_mats, coll_lander)
                locker_stays.append((side, leaf_sign, zs, bar_obj, rod_obj))

    return {
        "lower": obj_low,
        "upper": obj_up,
        "door_pivots": door_pivots,
        "locker_stays": locker_stays,
    }
