"""Zone 5: Unified 3-Seat IVA Cabin Shell, Real Installed KSP .mu Props & 8 OOPS Easter Eggs.

Tailored to the Pure 3.75 m Flat-Top Squat Mk3 Lander Can (1.960 m H, Z in [-0.980, +0.980])
and aligned 1:1 with the reverse-raked -19.8 deg upper + -30.5 deg lower 3+2 Lander windows:
  - ``IVA_CabinShell`` (``colls["IVA_Unified"]``): Exposed octagonal machined ribs, true 45-deg
    diamond-quilted off-white acoustic pillow panels, ribbed +18 cm stepped tread-plate deck
    (Pilot footwell Z=-0.840, Scientist/Engineer bench Z=-0.660) with foot pedals & yellow step
    nosing, slim wraparound padded glare-shield & 3-station consoles (Z=-0.22..+0.04, <=0.21 m
    center pedestal with Y<=+1.06 below Z=-0.35 leaving all 5 Lander windows unobstructed),
    Port 2-bay recessed EVA suit/helmet locker, and Starboard expedition utility wall (Snacks
    300/300 dispenser, analog Soil gauge + valves, magnetic tool shadow-board, Sample Drawer).
  - ``IVA_CeilingArch`` (``colls["IVA_Unified"]``): Strictly above Z=+0.50 m so Top-Down Section
    Plan at Z=+0.360 m stays crystal clear — open zenith docking tunnel collar, curved ceiling
    hoops, 45-deg diamond-quilted overhead headliners, and contoured 3-panel overhead breaker
    arch (Z=+0.62..+0.81 m) directly above the upper window brow.
  - ``colls["IVA_Props"]``: 40 real installed KSP ``.mu`` props imported via ``import_ksp_prop_mu``
    with verified local-axis seating, ``is_ceiling`` tagging, and KSP manifest records.
  - ``IVA_EasterEggs`` (``colls["IVA_Unified"]``): All 8 sculpted 3D OOPS career Easter eggs
    cleanly clear of symmetrical aft hatch handrails and framed together at eye level.
  - ``IVA_KerbalCrewRef`` (``colls["IVA_Kerbals"]``): Toggleable 3-Kerbal scale mannequins
    seated cleanly in the 3 real ``NF_SEAT_*`` buckets (+51 cm headroom to Z=+0.830 ceiling).
"""

from __future__ import annotations

import math

import bmesh  # type: ignore[import-not-found]
import bpy  # type: ignore[import-not-found]
from mathutils import Matrix, Vector  # type: ignore[import-not-found]

from mods.OOPS_Parts.mk3_lander.kinematics import Mk3LanderParams
from mods.OOPS_Parts.mk3_lander.zones._common import (
    add_bent_tube,
    add_box,
    add_curved_decal_strip,
    add_cyl,
    add_decal_disc,
    add_decal_quad,
    add_hollow_ring,
    add_lathe,
    add_poly_slab_z,
    add_rounded_rect_frame,
    add_tube_segment,
    finalize_mesh,
    import_ksp_prop_mu,
    set_faces_mat,
)
from mods.OOPS_Parts.mk3_lander.zones.contracts import ZoneContracts


# ---------------------------------------------------------------------------
# Exact Coordinate, Containment & Orientation Helpers
# ---------------------------------------------------------------------------


def _align_rot_mat(
    local_fwd: tuple[float, float, float],
    local_up: tuple[float, float, float],
    world_fwd: tuple[float, float, float],
    world_up: tuple[float, float, float],
) -> Matrix:
    """Return exact 4x4 rotation matrix mapping ``(local_fwd, local_up)`` -> ``(world_fwd, world_up)``."""
    lf = Vector(local_fwd).normalized()
    lu = (Vector(local_up) - lf * Vector(local_up).dot(lf)).normalized()
    lr = lf.cross(lu).normalized()

    wf = Vector(world_fwd).normalized()
    wu = (Vector(world_up) - wf * Vector(world_up).dot(wf)).normalized()
    wr = wf.cross(wu).normalized()

    l_mat = Matrix(((lf.x, lu.x, lr.x), (lf.y, lu.y, lr.y), (lf.z, lu.z, lr.z)))
    w_mat = Matrix(((wf.x, wu.x, wr.x), (wf.y, wu.y, wr.y), (wf.z, wu.z, wr.z)))
    return (w_mat @ l_mat.transposed()).to_4x4()


def _align_euler_deg(
    local_fwd: tuple[float, float, float],
    local_up: tuple[float, float, float],
    world_fwd: tuple[float, float, float],
    world_up: tuple[float, float, float],
) -> tuple[float, float, float]:
    """Return exact XYZ Euler angles (deg) aligning local frame to world frame without order ambiguity."""
    e = _align_rot_mat(local_fwd, local_up, world_fwd, world_up).to_euler("XYZ")
    return (math.degrees(e.x), math.degrees(e.y), math.degrees(e.z))


def _safe_half_x(y: float, z: float, p: Mk3LanderParams, c: ZoneContracts, margin: float = 0.060) -> float:
    """Strict interior half-width at ``(y, z)`` inside the 3.75 m Pure Lander hull & >=130 mm inside lockers."""
    max_r_lander = p.lander_radius - max(margin, 0.065)
    x_lander = math.sqrt(max(0.01, max_r_lander * max_r_lander - y * y))
    x_locker = p.locker_back_x - 0.148 if abs(y) <= p.locker_half_y + 0.06 else x_lander
    if y <= c.iva_rack_y_range[1] + 0.04:
        x_cap = c.iva_max_half_x_rack - 0.006
    else:
        x_cap = c.iva_max_half_x_mid - 0.006
    # Subtle inward chamfer near upper ceiling crown
    if z > 0.52:
        t_top = min(1.0, (z - 0.52) / max(0.05, c.iva_ceiling_max_z - 0.52))
        x_cap *= 1.0 - 0.16 * t_top
    return max(0.30, min(x_lander, x_locker, x_cap))


def _console_frame(
    center: tuple[float, float, float],
    yaw_deg: float,
    pitch_deg: float,
) -> tuple[Vector, Matrix, Vector, Vector, Vector]:
    """Return ``(origin, rot_mat, right_x, up_y, normal_z)`` for a flight-deck console panel face."""
    rz = Matrix.Rotation(math.radians(yaw_deg), 4, "Z")
    rx = Matrix.Rotation(math.radians(90.0 - pitch_deg), 4, "X")
    rm = rz @ rx
    r3 = rm.to_3x3()
    ex = (r3 @ Vector((1.0, 0.0, 0.0))).normalized()
    ey = (r3 @ Vector((0.0, 1.0, 0.0))).normalized()
    ez = (r3 @ Vector((0.0, 0.0, 1.0))).normalized()
    return Vector(center), rm, ex, ey, ez


# ---------------------------------------------------------------------------
# Sculpted Micro-Geometry Primitives (Curled Notes & 45-Deg Diamond Quilting)
# ---------------------------------------------------------------------------


def _add_curled_sheet(
    bm: bmesh.types.BMesh,
    width: float,
    height: float,
    thickness: float,
    curl_depth: float,
    *,
    center: tuple[float, float, float],
    rot_mat: Matrix,
    mat_idx: int,
    front_mat_idx: int | None = None,
    cols: int = 5,
    rows: int = 6,
    uv_name: str = "DecalUV",
) -> None:
    """Create a subtly curled 3D sticky-note sheet (local X=W viewer-right, Y=H up, +Z front peel) with DecalUV."""
    uv_layer = bm.loops.layers.uv.get(uv_name) or bm.loops.layers.uv.new(uv_name)
    xf = Matrix.Translation(Vector(center)) @ rot_mat
    front_grid: list[list[bmesh.types.BMVert]] = []
    back_grid: list[list[bmesh.types.BMVert]] = []
    for ir in range(rows + 1):
        v = ir / float(rows)
        y = 0.5 * height - v * height
        curl = curl_depth * (v ** 2.2)
        f_row: list[bmesh.types.BMVert] = []
        b_row: list[bmesh.types.BMVert] = []
        for ic in range(cols + 1):
            u = ic / float(cols)
            x = -0.5 * width + u * width
            twist = 0.25 * curl_depth * (v ** 2.0) * (2.0 * u - 1.0)
            z = curl + twist
            f_row.append(bm.verts.new(xf @ Vector((x, y, z + 0.5 * thickness))))
            b_row.append(bm.verts.new(xf @ Vector((x, y, z - 0.5 * thickness))))
        front_grid.append(f_row)
        back_grid.append(b_row)

    f_mat = mat_idx if front_mat_idx is None else front_mat_idx
    front_faces: list[bmesh.types.BMFace] = []
    other_faces: list[bmesh.types.BMFace] = []
    for ir in range(rows):
        v0 = 1.0 - (ir / float(rows))
        v1 = 1.0 - ((ir + 1) / float(rows))
        for ic in range(cols):
            u0 = ic / float(cols)
            u1 = (ic + 1) / float(cols)
            try:
                # Winding: bottom-left -> bottom-right -> top-right -> top-left (+Z outward normal!)
                ff = bm.faces.new(
                    [front_grid[ir + 1][ic], front_grid[ir + 1][ic + 1], front_grid[ir][ic + 1], front_grid[ir][ic]]
                )
                ff.loops[0][uv_layer].uv = (u0, v1)
                ff.loops[1][uv_layer].uv = (u1, v1)
                ff.loops[2][uv_layer].uv = (u1, v0)
                ff.loops[3][uv_layer].uv = (u0, v0)
                front_faces.append(ff)
            except ValueError:
                pass
            try:
                other_faces.append(
                    bm.faces.new(
                        [back_grid[ir][ic], back_grid[ir][ic + 1], back_grid[ir + 1][ic + 1], back_grid[ir + 1][ic]]
                    )
                )
            except ValueError:
                pass
    for ic in range(cols):
        for r_idx, flip in ((0, False), (rows, True)):
            vs = (
                [front_grid[r_idx][ic], front_grid[r_idx][ic + 1], back_grid[r_idx][ic + 1], back_grid[r_idx][ic]]
                if not flip
                else [back_grid[r_idx][ic], back_grid[r_idx][ic + 1], front_grid[r_idx][ic + 1], front_grid[r_idx][ic]]
            )
            try:
                other_faces.append(bm.faces.new(vs))
            except ValueError:
                pass
    for ir in range(rows):
        for c_idx, flip in ((0, True), (cols, False)):
            vs = (
                [front_grid[ir][c_idx], front_grid[ir + 1][c_idx], back_grid[ir + 1][c_idx], back_grid[ir][c_idx]]
                if not flip
                else [back_grid[ir][c_idx], back_grid[ir + 1][c_idx], front_grid[ir + 1][c_idx], front_grid[ir][c_idx]]
            )
            try:
                other_faces.append(bm.faces.new(vs))
            except ValueError:
                pass

    bmesh.ops.recalc_face_normals(bm, faces=front_faces + other_faces)
    set_faces_mat(front_faces, f_mat)
    set_faces_mat(other_faces, mat_idx)


def _clip_poly_rect_2d(
    poly: list[tuple[float, float]],
    x0: float,
    x1: float,
    y0: float,
    y1: float,
) -> list[tuple[float, float]]:
    """Sutherland-Hodgman clip a 2D convex polygon against ``[x0, x1] x [y0, y1]``."""
    def _clip_half(pts: list[tuple[float, float]], fn, isect) -> list[tuple[float, float]]:
        if not pts:
            return []
        out: list[tuple[float, float]] = []
        prev = pts[-1]
        prev_in = fn(prev)
        for cur in pts:
            cur_in = fn(cur)
            if cur_in:
                if not prev_in:
                    out.append(isect(prev, cur))
                out.append(cur)
            elif prev_in:
                out.append(isect(prev, cur))
            prev, prev_in = cur, cur_in
        return out

    def _ix_x(a: tuple[float, float], b: tuple[float, float], xv: float) -> tuple[float, float]:
        t = (xv - a[0]) / max(abs(b[0] - a[0]), 1e-12) * (1.0 if b[0] >= a[0] else -1.0)
        return (xv, a[1] + t * (b[1] - a[1]))

    def _ix_y(a: tuple[float, float], b: tuple[float, float], yv: float) -> tuple[float, float]:
        t = (yv - a[1]) / max(abs(b[1] - a[1]), 1e-12) * (1.0 if b[1] >= a[1] else -1.0)
        return (a[0] + t * (b[0] - a[0]), yv)

    pts = list(poly)
    pts = _clip_half(pts, lambda pt: pt[0] >= x0, lambda a, b: _ix_x(a, b, x0))
    pts = _clip_half(pts, lambda pt: pt[0] <= x1, lambda a, b: _ix_x(a, b, x1))
    pts = _clip_half(pts, lambda pt: pt[1] >= y0, lambda a, b: _ix_y(a, b, y0))
    pts = _clip_half(pts, lambda pt: pt[1] <= y1, lambda a, b: _ix_y(a, b, y1))
    clean: list[tuple[float, float]] = []
    for pt in pts:
        if not clean or math.hypot(pt[0] - clean[-1][0], pt[1] - clean[-1][1]) > 1e-4:
            clean.append(pt)
    if len(clean) >= 2 and math.hypot(clean[0][0] - clean[-1][0], clean[0][1] - clean[-1][1]) <= 1e-4:
        clean.pop()
    return clean


def _add_diamond_quilted_panel(
    bm: bmesh.types.BMesh,
    width: float,
    height: float,
    depth: float,
    *,
    center: tuple[float, float, float],
    rot_mat: Matrix,
    mat_quilt: int,
    mat_welt: int | None = None,
    diamond_rx: float = 0.088,
    diamond_ry: float = 0.104,
) -> None:
    """Build a true 45-deg diamond-quilted acoustic liner panel with plump domed pillows & zero pins."""
    xf = Matrix.Translation(Vector(center)) @ rot_mat
    hw = 0.5 * width
    hh = 0.5 * height
    z_back = -0.5 * depth
    z_seam = z_back + 0.36 * depth
    puff = max(0.008, 0.64 * depth)

    add_box(
        bm,
        (width, height, max(0.006, z_seam - z_back)),
        center=tuple(xf @ Vector((0.0, 0.0, 0.5 * (z_back + z_seam)))),
        rot_mat=rot_mat,
        mat_idx=mat_quilt,
    )

    nx = int(math.ceil(hw / diamond_rx)) + 1
    ny = int(math.ceil(hh / diamond_ry)) + 1
    centers_2d = [
        (ix * diamond_rx, iy * diamond_ry)
        for ix in range(-nx, nx + 1)
        for iy in range(-ny, ny + 1)
        if (ix + iy) % 2 == 0
    ]

    created: list[bmesh.types.BMFace] = []
    for cx, cy in centers_2d:
        raw_diamond = [
            (cx + diamond_rx, cy),
            (cx, cy + diamond_ry),
            (cx - diamond_rx, cy),
            (cx, cy - diamond_ry),
        ]
        poly = _clip_poly_rect_2d(raw_diamond, -hw, +hw, -hh, +hh)
        n = len(poly)
        if n < 3:
            continue
        area2 = sum(poly[i][0] * poly[(i + 1) % n][1] - poly[(i + 1) % n][0] * poly[i][1] for i in range(n))
        if abs(area2) < 4e-4:
            continue

        mx = sum(pt[0] for pt in poly) / float(n)
        my = sum(pt[1] for pt in poly) / float(n)

        def _ring(blend_to_mid: float, z_val: float) -> list[bmesh.types.BMVert]:
            return [
                bm.verts.new(
                    xf @ Vector((pt[0] + (mx - pt[0]) * blend_to_mid, pt[1] + (my - pt[1]) * blend_to_mid, z_val))
                )
                for pt in poly
            ]

        r_seam = _ring(0.0, z_seam)
        r_shld = _ring(0.42, z_seam + 0.70 * puff)
        r_crwn = _ring(0.76, z_seam + 0.96 * puff)
        v_apex = bm.verts.new(xf @ Vector((mx, my, z_seam + puff)))

        for i in range(n):
            j = (i + 1) % n
            for vs in (
                [r_seam[i], r_seam[j], r_shld[j], r_shld[i]],
                [r_shld[i], r_shld[j], r_crwn[j], r_crwn[i]],
                [r_crwn[i], r_crwn[j], v_apex],
            ):
                try:
                    created.append(bm.faces.new(vs))
                except ValueError:
                    pass

    bmesh.ops.recalc_face_normals(bm, faces=created)
    set_faces_mat(created, mat_quilt)

    welt_m = mat_quilt if mat_welt is None else mat_welt
    welt_t = 0.010
    welt_z = z_seam + 0.25 * puff
    for wy in (-hh + 0.5 * welt_t, +hh - 0.5 * welt_t):
        wp = xf @ Vector((0.0, wy, welt_z))
        add_box(bm, (width, welt_t, 0.5 * depth), center=(wp.x, wp.y, wp.z), rot_mat=rot_mat, bevel=0.002, mat_idx=welt_m)
    for wx in (-hw + 0.5 * welt_t, +hw - 0.5 * welt_t):
        wp = xf @ Vector((wx, 0.0, welt_z))
        add_box(bm, (welt_t, height, 0.5 * depth), center=(wp.x, wp.y, wp.z), rot_mat=rot_mat, bevel=0.002, mat_idx=welt_m)


def _add_half_sphere_cap(
    bm: bmesh.types.BMesh,
    radius: float,
    *,
    center: tuple[float, float, float],
    rot_mat: Matrix | None = None,
    segments: int = 20,
    rings: int = 8,
    mat_idx: int = 0,
) -> None:
    """Revolve a smooth dome (hemisphere) around local +Z."""
    profile = [
        (max(0.002, radius * math.cos(0.5 * math.pi * k / float(rings))), radius * math.sin(0.5 * math.pi * k / float(rings)))
        for k in range(rings + 1)
    ]
    add_lathe(bm, profile, segments=segments, center=center, rot_mat=rot_mat, mat_idx=mat_idx, cap_bottom=True, cap_top=True)


# ---------------------------------------------------------------------------
# Sub-Assemblies: Squat 1.96 m Cabin Shell, Port Suit Locker & Stbd Utility Wall
# ---------------------------------------------------------------------------


def _build_cabin_structure_and_consoles(
    bm: bmesh.types.BMesh,
    p: Mk3LanderParams,
    c: ZoneContracts,
    mi: dict[str, int],
) -> None:
    """Build floor decking, structural ribs, 45-deg diamond liners, pedestals & 1:1 Lander consoles."""
    z_flr_p = p.iva_pilot_floor_z   # -0.840
    z_flr_b = p.iva_bench_floor_z   # -0.660 (+18 cm stepped deck!)
    step_h = z_flr_b - z_flr_p      #  0.180

    # 1. Lowered Pilot Footwell (Z = -0.840..-0.816, extended cleanly inside R = 1.78 m forward nose!)
    footwell_poly = [
        (-0.460, -0.080),
        (+0.460, -0.080),
        (+0.460, +1.280),
        (+0.380, +1.460),
        (-0.380, +1.460),
        (-0.460, +1.280),
    ]
    add_poly_slab_z(bm, footwell_poly, z_flr_p, z_flr_p + 0.024, mat_idx=mi["floor"])
    for k in range(13):
        yt = 0.02 + k * 0.106
        tw = 0.84 if yt < 1.24 else 0.68
        add_box(bm, (tw, 0.018, 0.006), center=(0.0, yt, z_flr_p + 0.027), mat_idx=mi["gunmetal_dark"])

    # Sculpted Pilot Rudder / Hover Brake Foot Pedals (comfortably positioned for Pilot Y=+0.780)
    ped_rot = Matrix.Rotation(math.radians(-28.0), 4, "X")
    for side in (-1, +1):
        px = side * 0.175
        add_box(bm, (0.044, 0.068, 0.016), center=(px, +1.255, z_flr_p + 0.032), bevel=0.004, mat_idx=mi["gunmetal"])
        add_tube_segment(bm, (px, +1.255, z_flr_p + 0.040), (px, +1.235, z_flr_p + 0.108), 0.010, segments=10, mat_idx=mi["chrome"])
        add_box(bm, (0.076, 0.016, 0.108), center=(px, +1.228, z_flr_p + 0.112), rot_mat=ped_rot, bevel=0.004, mat_idx=mi["alu_satin"])
        for g_off in (-0.030, 0.0, +0.030):
            v_g = Vector((px, +1.220, z_flr_p + 0.112)) + ped_rot @ Vector((0.0, -0.008, g_off))
            add_box(bm, (0.062, 0.006, 0.010), center=(v_g.x, v_g.y, v_g.z), rot_mat=ped_rot, mat_idx=mi["rubber_seal"])

    # 2. Stepped +18 cm Scientist/Engineer & Aft Walkway Deck (Z = -0.660, strictly inside R <= 1.78 m!)
    aft_deck_poly = [
        (-0.760, c.iva_aft_wall_y + 0.015),
        (+0.760, c.iva_aft_wall_y + 0.015),
        (+1.100, -1.180),
        (+1.135, -0.480),
        (+1.135, -0.080),
        (-1.135, -0.080),
        (-1.135, -0.480),
        (-1.100, -1.180),
    ]
    add_poly_slab_z(bm, aft_deck_poly, z_flr_p, z_flr_b, mat_idx=mi["floor"])
    # Vertical step riser behind Pilot footwell (Y = -0.080)
    add_box(bm, (0.960, 0.032, step_h), center=(0.0, -0.080, z_flr_b - 0.5 * step_h), mat_idx=mi["gunmetal"])
    # Port & Starboard Scientist/Engineer forward stepped deck wings (Y = -0.08..+0.86)
    for side in (-1, +1):
        wing_poly = [
            (side * 0.460, -0.080),
            (side * 1.135, -0.080),
            (side * 1.125, +0.480),
            (side * 0.980, +0.860),
            (side * 0.460, +0.860),
        ]
        if side < 0:
            wing_poly.reverse()
        add_poly_slab_z(bm, wing_poly, z_flr_p, z_flr_b, mat_idx=mi["floor"])
        # Yellow caution step-edge nosing along Pilot footwell drop-off
        add_box(bm, (0.030, 0.940, 0.014), center=(side * 0.475, +0.390, z_flr_b + 0.005), bevel=0.003, mat_idx=mi["caution_yellow"])
        for k in range(7):
            yt = -0.02 + k * 0.105
            add_box(bm, (0.520, 0.016, 0.006), center=(side * 0.780, yt, z_flr_b + 0.003), mat_idx=mi["gunmetal_dark"])
    add_box(bm, (0.980, 0.030, 0.014), center=(0.0, -0.075, z_flr_b + 0.005), bevel=0.003, mat_idx=mi["caution_yellow"])
    # Aft walkway tread ribs & removable recessed floor inspection plate
    add_box(bm, (0.640, 1.240, 0.008), center=(0.0, -0.820, z_flr_b + 0.002), bevel=0.002, mat_idx=mi["gunmetal"])
    for k in range(11):
        yt = -1.36 + k * 0.108
        add_box(bm, (0.580, 0.018, 0.006), center=(0.0, yt, z_flr_b + 0.007), mat_idx=mi["gunmetal_dark"])

    # 3. Three Machined Aluminum Seat Pedestals (bolted cleanly onto deck under real NF_SEAT_* props)
    seat_scale = 1.62
    seat_cushion_h = 0.071 * seat_scale  # 0.115 m
    seat_peds = (
        (p.pilot_seat_pos, 0.0, z_flr_p + 0.024, p.pilot_seat_pos[2] - seat_cushion_h),
        (p.scientist_seat_pos, p.scientist_yaw_deg, z_flr_b, p.scientist_seat_pos[2] - seat_cushion_h),
        (p.engineer_seat_pos, p.engineer_yaw_deg, z_flr_b, p.engineer_seat_pos[2] - seat_cushion_h),
    )
    for spos, yaw_deg, z_flr, z_top_ped in seat_peds:
        rz = Matrix.Rotation(math.radians(yaw_deg), 4, "Z")
        xf = Matrix.Translation(Vector((spos[0], spos[1], 0.0))) @ rz
        ph = max(0.055, z_top_ped - z_flr)
        zm = 0.5 * (z_flr + z_top_ped)
        bp = xf @ Vector((0.0, -0.03, z_flr + 0.008))
        add_box(bm, (0.350, 0.330, 0.016), center=(bp.x, bp.y, bp.z), rot_mat=rz, bevel=0.004, mat_idx=mi["gunmetal"])
        for sx in (-0.140, +0.140):
            for sy in (-0.130, +0.130):
                fp = xf @ Vector((sx, sy - 0.03, z_flr + 0.018))
                add_cyl(bm, 0.009, 0.009, 0.009, center=(fp.x, fp.y, fp.z), segments=6, mat_idx=mi["alu_bright"])
        for sx in (-0.110, +0.110):
            sp = xf @ Vector((sx, -0.03, zm))
            add_box(bm, (0.032, 0.230, ph), center=(sp.x, sp.y, sp.z), rot_mat=rz, bevel=0.005, mat_idx=mi["alu_satin"])
        cp = xf @ Vector((0.0, -0.03, zm))
        add_cyl(bm, 0.032, 0.036, ph * 0.90, center=(cp.x, cp.y, cp.z), segments=14, mat_idx=mi["gunmetal_dark"])
        add_cyl(bm, 0.017, 0.017, ph, center=(cp.x, cp.y, cp.z), segments=12, mat_idx=mi["chrome"])
        tp = xf @ Vector((0.0, -0.03, z_top_ped - 0.007))
        add_box(bm, (0.330, 0.310, 0.016), center=(tp.x, tp.y, tp.z), rot_mat=rz, bevel=0.004, mat_idx=mi["gunmetal"])

    # 4. Exposed Machined Gunmetal Structural Hoops & Bolt Rows (Z = -0.64..+0.50 in CabinShell; ceiling hoops in CeilingArch!)
    rib_stations = (-1.48, -1.19, -0.47, +0.24, +0.66)
    for yr in rib_stations:
        z_bot_r = -0.640
        z_mid_lo = -0.540
        z_mid_hi = +0.470
        for side in (-1, +1):
            x_bot = _safe_half_x(yr, z_bot_r, p, c, margin=0.070) - 0.024
            x_lo = _safe_half_x(yr, z_mid_lo, p, c, margin=0.065) - 0.024
            x_hi = _safe_half_x(yr, z_mid_hi, p, c, margin=0.065) - 0.024
            pts_rib = [
                (side * x_bot, yr, z_bot_r),
                (side * x_lo, yr, z_mid_lo),
                (side * x_hi, yr, z_mid_hi),
            ]
            for i in range(len(pts_rib) - 1):
                a, b = Vector(pts_rib[i]), Vector(pts_rib[i + 1])
                dv = b - a
                seg_len = dv.length
                if seg_len < 0.02:
                    continue
                mid = 0.5 * (a + b)
                rm = _align_rot_mat((0.0, 0.0, 1.0), (0.0, 1.0, 0.0), (dv.x, dv.y, dv.z), (0.0, 1.0, 0.0))
                add_box(bm, (0.042, 0.052, seg_len + 0.014), center=(mid.x, mid.y, mid.z), rot_mat=rm, bevel=0.005, mat_idx=mi["gunmetal"])
                n_bolts = max(2, int(seg_len / 0.24))
                for kb in range(n_bolts):
                    u = (kb + 0.5) / float(n_bolts)
                    bp = a.lerp(b, u) + Vector((-side * 0.023, 0.0, 0.0))
                    add_cyl(bm, 0.008, 0.008, 0.008, center=(bp.x, bp.y, bp.z), segments=6, rot_mat=Matrix.Rotation(math.radians(90.0), 4, "Y"), mat_idx=mi["alu_satin"])

    # Longitudinal stringers + lower/upper braided wire conduits tying mid-cabin ribs
    for side in (-1, +1):
        for zs in (-0.540, +0.470):
            xs = _safe_half_x(-0.10, zs, p, c, margin=0.065) - 0.024
            add_box(bm, (0.038, 1.120, 0.040), center=(side * xs, +0.100, zs), bevel=0.005, mat_idx=mi["gunmetal"])
            add_tube_segment(
                bm,
                (side * (xs - 0.026), -0.44, zs + (0.026 if zs < 0 else -0.026)),
                (side * (xs - 0.026), +0.64, zs + (0.026 if zs < 0 else -0.026)),
                0.010,
                segments=10,
                mat_idx=mi["braided_steel"],
            )
            for yc in (-0.30, +0.02, +0.34, +0.56):
                add_cyl(
                    bm,
                    0.015,
                    0.015,
                    0.020,
                    center=(side * (xs - 0.026), yc, zs + (0.026 if zs < 0 else -0.026)),
                    segments=10,
                    rot_mat=Matrix.Rotation(math.radians(90.0), 4, "X"),
                    mat_idx=mi["rubber_seal"],
                )

    # 5. True 45-Deg Diamond-Quilted Off-White Acoustic Liner Pillows (Mid-Cabin Sidewalls & Aft Tapered Corners)
    for side in (-1, +1):
        rm_side = _align_rot_mat((0.0, 0.0, 1.0), (0.0, 1.0, 0.0), (-side, 0.0, 0.0), (0.0, 0.0, 1.0))
        x_q = _safe_half_x(0.0, 0.0, p, c, margin=0.060) - 0.022
        for y0, y1 in ((-0.44, +0.21), (+0.27, +0.63)):
            ym = 0.5 * (y0 + y1)
            _add_diamond_quilted_panel(
                bm,
                y1 - y0,
                0.980,
                0.036,
                center=(side * x_q, ym, -0.035),
                rot_mat=rm_side,
                mat_quilt=mi["iva_quilt"],
                diamond_rx=0.090,
                diamond_ry=0.102,
            )
            add_box(bm, (0.008, (y1 - y0) * 0.68, 0.044), center=(side * (x_q - 0.021), ym, +0.115), bevel=0.002, mat_idx=mi["rubber_seal"])

        # Tapered aft corner diamond-quilted panels strictly outboard of +/-0.78 aft bulkhead (0 poke-through!)
        xa_f = _safe_half_x(-1.195, 0.0, p, c, margin=0.070) - 0.036
        xa_a = 0.825
        p_f = Vector((side * xa_f, -1.195, 0.0))
        p_a = Vector((side * xa_a, -1.515, 0.0))
        span_v = p_f - p_a
        span_len = span_v.length
        mid_v = 0.5 * (p_f + p_a)
        n_in = Vector((-side * abs(span_v.y), abs(span_v.x), 0.0)).normalized()
        rm_corner = _align_rot_mat((0.0, 0.0, 1.0), (0.0, 1.0, 0.0), (n_in.x, n_in.y, 0.0), (0.0, 0.0, 1.0))
        _add_diamond_quilted_panel(
            bm,
            max(0.18, span_len - 0.06),
            0.940,
            0.024,
            center=(mid_v.x, mid_v.y, -0.040),
            rot_mat=rm_corner,
            mat_quilt=mi["iva_quilt"],
            diamond_rx=0.082,
            diamond_ry=0.094,
        )

    # 6. Inner Aft Bulkhead Surround & Widened Unobstructed Mounting Jambs (X = +/-0.44..+/-0.78, Y = -1.581)
    y_aft = c.iva_aft_wall_y + 0.014  # -1.581 (14 mm forward of contract wall, 44 mm clear of Zone 3!)
    add_box(bm, (1.520, 0.024, 0.090), center=(0.0, y_aft, +0.515), bevel=0.004, mat_idx=mi["gunmetal"])
    add_box(bm, (1.420, 0.024, 0.165), center=(0.0, y_aft, -0.570), bevel=0.004, mat_idx=mi["gunmetal"])
    # Port & Starboard Aft Hatch Jamb Structural Plates (wide clear zone outboard of X=+/-0.44 symmetrical rails!)
    for side in (-1, +1):
        add_box(bm, (0.355, 0.024, 1.060), center=(side * 0.612, y_aft, -0.015), bevel=0.005, mat_idx=mi["gunmetal"])
        # Brushed aluminum utility skin inlaid outboard of the vertical handrail
        add_box(bm, (0.285, 0.010, 0.990), center=(side * 0.638, y_aft + 0.014, -0.015), bevel=0.003, mat_idx=mi["alu_satin"])
        # Symmetrical safety-yellow anodized handrail backing collar strip at X = +/-0.440
        add_box(bm, (0.032, 0.012, 0.660), center=(side * 0.440, y_aft + 0.015, +0.020), bevel=0.003, mat_idx=mi["caution_yellow"])
    add_box(bm, (0.880, 0.014, 0.022), center=(0.0, y_aft + 0.016, +0.505), mat_idx=mi["caution_yellow"])
    add_box(bm, (0.880, 0.014, 0.022), center=(0.0, y_aft + 0.016, -0.465), mat_idx=mi["caution_yellow"])

    # 7. Sculpted Wraparound Lander Flight Deck Consoles (1:1 Aligned with Hull-Conforming 3+2 Windows!)
    # 7a. Slim <= 0.19 m Center Spine Pedestal (strictly between +/-6.4 deg lower chin ports -> 100% open chin view!)
    add_box(bm, (0.188, 0.125, 0.515), center=(0.0, +1.290, -0.560), bevel=0.012, mat_idx=mi["iva_console"])
    rot_ped_up = Matrix.Rotation(math.radians(-22.0), 4, "X")
    add_box(bm, (0.188, 0.115, 0.220), center=(0.0, +1.345, -0.220), rot_mat=rot_ped_up, bevel=0.010, mat_idx=mi["iva_console"])
    # Pedestal power bus breaker strip + chrome guard bar facing Pilot
    add_box(bm, (0.148, 0.014, 0.260), center=(0.0, +1.224, -0.465), bevel=0.004, mat_idx=mi["gunmetal"])
    for kb in range(4):
        add_cyl(bm, 0.010, 0.010, 0.014, center=(-0.048 + kb * 0.032, +1.214, -0.415), segments=10, rot_mat=Matrix.Rotation(math.radians(90.0), 4, "X"), mat_idx=mi["white_hull"])
    add_bent_tube(bm, [(-0.070, +1.220, -0.460), (-0.070, +1.194, -0.460), (+0.070, +1.194, -0.460), (+0.070, +1.220, -0.460)], 0.006, segments=10, mat_idx=mi["chrome"])

    # 7b. Sleek Pilot Dual-MFD Wing Binnacle + Beltline-Flush Glare-Shield (Z = -0.135..+0.042, Y = +1.42..+1.69!)
    # Leaves ALL 3 upper windows (Z >= +0.055, well below Pilot eye Z=+0.120!) AND BOTH lower chin ports
    # (Z = -0.515..-0.155) 100% unobstructed below the cantilevered wings!
    p_ctr, p_rm, p_ex, p_ey, p_ez = _console_frame((0.0, +1.500, -0.048), yaw_deg=0.0, pitch_deg=26.0)
    # Slim center bridge spine behind IndicatorPanel & rockers
    bridge_p = p_ctr - p_ez * 0.058 + p_ey * 0.008
    add_box(bm, (0.200, 0.175, 0.110), center=(bridge_p.x, bridge_p.y, bridge_p.z), rot_mat=p_rm, bevel=0.011, mat_idx=mi["iva_console"])
    # Twin cantilevered slim glass-cockpit MFD wing pods (bottom edge >= -0.138 m -> clears chin ports 100%!)
    for side in (-1, +1):
        wing_p = p_ctr + p_ex * (side * 0.268) + p_ey * 0.010 - p_ez * 0.060
        add_box(bm, (0.382, 0.184, 0.114), center=(wing_p.x, wing_p.y, wing_p.z), rot_mat=p_rm, bevel=0.013, mat_idx=mi["iva_console"])
        bp = p_ctr + p_ex * (side * 0.244) + p_ey * 0.010 + p_ez * 0.004
        add_rounded_rect_frame(bm, 0.318, 0.194, 0.296, 0.174, 0.012, 0.012, 0.007, center=(bp.x, bp.y, bp.z), rot_mat=p_rm, mat_idx=mi["gunmetal"])
    # Center annunciator bridge housing between dual MFDs
    abp = p_ctr + p_ey * 0.024 + p_ez * 0.004
    add_box(bm, (0.120, 0.170, 0.012), center=(abp.x, abp.y, abp.z), rot_mat=p_rm, bevel=0.004, mat_idx=mi["gunmetal_dark"])
    # Contoured dark-elastomer padded glare-shield cleanly clear of R=1.792 forward bulkhead (top Z = +0.042 < +0.055 sill!)
    add_box(bm, (0.940, 0.275, 0.032), center=(0.0, +1.555, +0.028), rot_mat=Matrix.Rotation(math.radians(-4.0), 4, "X"), bevel=0.012, bevel_segments=2, mat_idx=mi["rubber_seal"])
    # Soft backlit amber under-glareshield map-light strip
    add_box(bm, (0.800, 0.014, 0.008), center=(0.0, +1.425, +0.008), mat_idx=mi["led_warm"])

    # Sleek cantilevered Pilot armrest side-pods (matched to Pilot seat Y=+0.780, Z=-0.440!)
    for side in (-1, +1):
        add_box(bm, (0.104, 0.265, 0.052), center=(side * 0.355, +1.010, -0.275), bevel=0.010, mat_idx=mi["iva_console"])
        add_box(bm, (0.088, 0.100, 0.016), center=(side * 0.355, +0.935, -0.242), bevel=0.006, mat_idx=mi["rubber_seal"])
        add_box(bm, (0.094, 0.104, 0.008), center=(side * 0.355, +1.078, -0.246), bevel=0.003, mat_idx=mi["alu_satin"])
        add_tube_segment(bm, (side * 0.355, +0.915, -0.298), (side * 0.200, +0.760, -0.540), 0.016, segments=10, mat_idx=mi["gunmetal"])

    # 7c. Port Scientist & Starboard Engineer Angled Wraparound Consoles (aligned with seats Z=-0.260 & cheek windows!)
    for side, yaw_c in ((-1, -28.0), (+1, +28.0)):
        c_ctr, c_rm, c_ex, c_ey, c_ez = _console_frame((side * 0.805, +0.665, -0.022), yaw_deg=yaw_c, pitch_deg=22.0)
        body_p = c_ctr - c_ez * 0.110
        add_box(bm, (0.620, 0.280, 0.215), center=(body_p.x, body_p.y, body_p.z), rot_mat=c_rm, bevel=0.015, mat_idx=mi["iva_console"])
        # Padded glare-hood cap cleanly below cheek window sills (Z <= +0.135, well below Sci/Eng eye Z=+0.30!)
        hood_p = c_ctr + c_ey * 0.150 - c_ez * 0.082
        add_box(bm, (0.650, 0.036, 0.265), center=(hood_p.x, hood_p.y, hood_p.z), rot_mat=c_rm, bevel=0.012, mat_idx=mi["rubber_seal"])
        # Slim lower knee-clearance apron & support stanchion down to -0.660 stepped bench
        leg_p = c_ctr - c_ey * 0.235 - c_ez * 0.140
        add_box(bm, (0.480, 0.220, 0.125), center=(leg_p.x, leg_p.y, leg_p.z), rot_mat=c_rm, bevel=0.010, mat_idx=mi["gunmetal"])
        add_tube_segment(bm, (side * 0.905, +0.700, -0.200), (side * 0.920, +0.700, z_flr_b), 0.020, segments=10, mat_idx=mi["alu_satin"])
        tl_p = c_ctr + c_ey * 0.128 + c_ez * 0.030
        add_box(bm, (0.450, 0.009, 0.011), center=(tl_p.x, tl_p.y, tl_p.z), rot_mat=c_rm, mat_idx=mi["led_warm"])

        if side > 0:
            for kb in range(10):
                u = -0.240 + kb * 0.053
                bp = c_ctr + c_ex * u - c_ey * 0.106 + c_ez * 0.008
                add_cyl(bm, 0.0085, 0.0085, 0.011, center=(bp.x, bp.y, bp.z), segments=10, rot_mat=c_rm, mat_idx=mi["alu_satin"])
                cp = bp + c_ez * 0.009
                add_cyl(bm, 0.006, 0.006, 0.009, center=(cp.x, cp.y, cp.z), segments=10, rot_mat=c_rm, mat_idx=mi["white_hull"] if kb != 7 else mi["caution_yellow"])
        else:
            tray_p = c_ctr - c_ey * 0.106 + c_ez * 0.010
            add_box(bm, (0.450, 0.032, 0.013), center=(tray_p.x, tray_p.y, tray_p.z), rot_mat=c_rm, bevel=0.003, mat_idx=mi["gunmetal"])
            for kl, lm in enumerate((mi["led_green"], mi["led_green"], mi["iva_mfd_cyan"], mi["led_amber"], mi["led_green"])):
                lp = c_ctr + c_ex * (-0.155 + kl * 0.078) - c_ey * 0.106 + c_ez * 0.017
                add_box(bm, (0.026, 0.013, 0.006), center=(lp.x, lp.y, lp.z), rot_mat=c_rm, mat_idx=lm)


def _build_port_eva_suit_locker(
    bm: bmesh.types.BMesh,
    c: ZoneContracts,
    mi: dict[str, int],
) -> None:
    """Port Aft Recessed 2-Bay EVA Suit Locker Niche (strictly within c.iva_rack_y_range / z_range & X >= -1.110)."""
    x_back = -c.iva_max_half_x_rack + 0.008  # -1.102
    x_front = -0.862
    depth = x_front - x_back  # 0.240
    x_mid = 0.5 * (x_back + x_front)  # -0.982
    y0, y1 = c.iva_rack_y_range[0] + 0.006, c.iva_rack_y_range[1] - 0.006  # -1.174 .. -0.486
    ym = 0.5 * (y0 + y1)  # -0.830
    r_len = y1 - y0       #  0.688
    z0, z1 = c.iva_rack_z_range[0] + 0.006, c.iva_rack_z_range[1] - 0.006  # -0.574 .. +0.474
    zm = 0.5 * (z0 + z1)  # -0.050
    r_h = z1 - z0         #  1.048
    ry90 = Matrix.Rotation(math.radians(90.0), 4, "Y")

    # 1. Arched Gunmetal Niche Carcass + Machined Aluminum Trim Frame
    add_box(bm, (0.022, r_len, r_h), center=(x_back + 0.011, ym, zm), mat_idx=mi["gunmetal_dark"])
    for yd in (y0 + 0.012, ym, y1 - 0.012):
        add_box(bm, (depth, 0.022, r_h), center=(x_mid, yd, zm), bevel=0.003, mat_idx=mi["gunmetal"])
        add_box(bm, (0.012, 0.024, r_h), center=(x_front - 0.004, yd, zm), bevel=0.002, mat_idx=mi["alu_satin"])
    # Shelves: bottom (-0.562), boot divider (-0.355), helmet shelf (+0.212), top cap (+0.462)
    for zs in (z0 + 0.012, -0.355, +0.212, z1 - 0.012):
        add_box(bm, (depth, r_len, 0.020), center=(x_mid, ym, zs), bevel=0.003, mat_idx=mi["alu_satin"])
    add_box(bm, (0.042, r_len, 0.032), center=(x_front - 0.018, ym, z1 - 0.022), bevel=0.006, mat_idx=mi["gunmetal"])
    add_box(bm, (0.014, r_len - 0.08, 0.008), center=(x_front - 0.038, ym, +0.200), mat_idx=mi["led_warm"])
    # Twin analog suit-O2 gauges on front center mullion
    for zg in (+0.095, -0.005):
        add_cyl(bm, 0.016, 0.016, 0.010, center=(x_front + 0.004, ym, zg), segments=14, rot_mat=ry90, mat_idx=mi["gunmetal"])
        add_cyl(bm, 0.012, 0.012, 0.012, center=(x_front + 0.005, ym, zg), segments=14, rot_mat=ry90, mat_idx=mi["iva_mfd_green"])

    # 2. Populate Both Bays (Bay 1: Y = -1.002, Bay 2: Y = -0.658)
    for yb in (-1.002, -0.658):
        # --- TOP SHELF (Z = +0.222..+0.452): Sculpted Spherical White EVA Bubble Helmet w/ Tinted Visor ---
        add_cyl(bm, 0.056, 0.048, 0.024, center=(-0.980, yb, +0.234), segments=18, mat_idx=mi["gunmetal"])
        add_cyl(bm, 0.082, 0.078, 0.020, center=(-0.980, yb, +0.256), segments=22, mat_idx=mi["alu_satin"])
        helm_r = 0.092
        h_prof = [
            (max(0.003, helm_r * math.sin(math.pi * k / 12.0)), -helm_r * math.cos(math.pi * k / 12.0))
            for k in range(1, 12)
        ]
        add_lathe(bm, h_prof, segments=22, center=(-0.980, yb, +0.348), mat_idx=mi["white_hull"], cap_bottom=True, cap_top=True)
        _add_half_sphere_cap(bm, 0.081, center=(-0.958, yb, +0.348), rot_mat=ry90, segments=18, rings=6, mat_idx=mi["window_glass"])
        add_box(bm, (0.024, 0.140, 0.022), center=(-0.908, yb, +0.404), bevel=0.006, mat_idx=mi["copper_gold"])
        for dy_l in (-0.090, +0.090):
            add_box(bm, (0.034, 0.020, 0.020), center=(-0.960, yb + dy_l, +0.360), bevel=0.004, mat_idx=mi["gunmetal"])

        # --- MID RACK (Z = -0.345..+0.200): Sculpted White/Orange-Stripe Folded EVA Suit behind X-Bungees ---
        add_box(bm, (0.156, 0.268, 0.440), center=(-0.992, yb, -0.080), bevel=0.026, bevel_segments=2, mat_idx=mi["white_hull"])
        for dz_s in (+0.072, -0.072):
            add_box(bm, (0.044, 0.250, 0.082), center=(-0.916, yb, dz_s - 0.055), bevel=0.018, mat_idx=mi["white_hull"])
        add_box(bm, (0.164, 0.274, 0.040), center=(-0.990, yb, +0.078), bevel=0.008, mat_idx=mi["iva_suit_orange"])
        add_box(bm, (0.052, 0.256, 0.024), center=(-0.914, yb, +0.016), bevel=0.006, mat_idx=mi["iva_suit_orange"])
        add_box(bm, (0.164, 0.274, 0.032), center=(-0.990, yb, -0.208), bevel=0.008, mat_idx=mi["iva_suit_orange"])
        add_cyl(bm, 0.056, 0.052, 0.024, center=(-0.990, yb, +0.150), segments=18, mat_idx=mi["alu_satin"])
        add_box(bm, (0.028, 0.094, 0.074), center=(-0.898, yb, +0.006), bevel=0.005, mat_idx=mi["gunmetal"])
        add_box(bm, (0.008, 0.030, 0.017), center=(-0.882, yb + 0.018, +0.018), mat_idx=mi["code_red"])
        add_box(bm, (0.008, 0.030, 0.017), center=(-0.882, yb - 0.018, +0.018), mat_idx=mi["led_green"])
        # X-Crossed Black Elastic Bungee Retention Straps + Bright D-Rings
        xb_str = x_front - 0.014
        p_tl = (xb_str, yb - 0.142, +0.168)
        p_tr = (xb_str, yb + 0.142, +0.168)
        p_bl = (xb_str, yb - 0.142, -0.305)
        p_br = (xb_str, yb + 0.142, -0.305)
        add_tube_segment(bm, p_tl, p_br, 0.007, segments=10, mat_idx=mi["rubber_seal"])
        add_tube_segment(bm, p_tr, p_bl, 0.007, segments=10, mat_idx=mi["rubber_seal"])
        for anch in (p_tl, p_tr, p_bl, p_br):
            add_cyl(bm, 0.012, 0.012, 0.014, center=anch, segments=10, rot_mat=ry90, mat_idx=mi["alu_bright"])
        add_box(bm, (0.018, 0.044, 0.044), center=(xb_str + 0.006, yb, -0.068), bevel=0.004, mat_idx=mi["caution_yellow"])

        # --- BOTTOM TROUGH (Z = -0.558..-0.365): Pair of Sculpted Duna-Dusted EVA Boots (4 total) ---
        for dy_b in (-0.072, +0.072):
            yboot = yb + dy_b
            add_cyl(bm, 0.043, 0.039, 0.125, center=(-1.012, yboot, -0.466), segments=14, mat_idx=mi["white_hull"])
            add_cyl(bm, 0.045, 0.045, 0.018, center=(-1.012, yboot, -0.422), segments=14, mat_idx=mi["iva_suit_orange"])
            add_box(bm, (0.128, 0.082, 0.060), center=(-0.968, yboot, -0.514), bevel=0.017, mat_idx=mi["white_hull"])
            add_box(bm, (0.138, 0.088, 0.020), center=(-0.964, yboot, -0.546), bevel=0.005, mat_idx=mi["graphite"])
            add_box(bm, (0.066, 0.086, 0.034), center=(-0.926, yboot, -0.530), bevel=0.010, mat_idx=mi["duna_soil"])
            add_box(bm, (0.134, 0.090, 0.013), center=(-0.964, yboot, -0.548), bevel=0.003, mat_idx=mi["duna_soil"])


def _build_starboard_utility_wall(
    bm: bmesh.types.BMesh,
    c: ZoneContracts,
    mi: dict[str, int],
) -> None:
    """Starboard Aft Utility Wall (strictly within c.iva_rack_y_range / z_range & X <= +1.110)."""
    x_back = c.iva_max_half_x_rack - 0.008  # +1.102
    x_front = +0.862
    depth = x_back - x_front  # 0.240
    x_mid = 0.5 * (x_back + x_front)  # +0.982
    y0, y1 = c.iva_rack_y_range[0] + 0.006, c.iva_rack_y_range[1] - 0.006  # -1.174 .. -0.486
    ym = 0.5 * (y0 + y1)  # -0.830
    r_len = y1 - y0       #  0.688
    z0, z1 = c.iva_rack_z_range[0] + 0.006, c.iva_rack_z_range[1] - 0.006  # -0.574 .. +0.474
    zm = 0.5 * (z0 + z1)  # -0.050
    r_h = z1 - z0         #  1.048
    ry90 = Matrix.Rotation(math.radians(90.0), 4, "Y")

    # 1. Framed Expedition Utility Rack Chassis (3 Tiers: Snacks/Soil, Tool Shadow-Board, Sample Drawer)
    add_box(bm, (0.022, r_len, r_h), center=(x_back - 0.011, ym, zm), mat_idx=mi["gunmetal_dark"])
    for yd in (y0 + 0.012, y1 - 0.012):
        add_box(bm, (depth, 0.022, r_h), center=(x_mid, yd, zm), bevel=0.003, mat_idx=mi["gunmetal"])
        add_box(bm, (0.012, 0.024, r_h), center=(x_front + 0.004, yd, zm), bevel=0.002, mat_idx=mi["alu_satin"])
    # Shelves: bottom (-0.562), above sample drawer (-0.205), above tool board (+0.145), top cap (+0.462)
    for zs in (z0 + 0.012, -0.205, +0.145, z1 - 0.012):
        add_box(bm, (depth, r_len, 0.020), center=(x_mid, ym, zs), bevel=0.003, mat_idx=mi["alu_satin"])
    add_box(bm, (depth - 0.01, 0.018, 0.300), center=(x_mid, -0.850, +0.304), mat_idx=mi["gunmetal"])
    add_box(bm, (0.014, r_len - 0.06, 0.008), center=(x_front + 0.036, ym, +0.132), mat_idx=mi["led_warm"])

    # 2. UPPER FORE BAY (Y = -0.84..-0.50, Z = +0.155..+0.452): Bolted Brushed-Aluminum SNACKS Dispenser (300/300)
    ys_c = -0.668
    rm_stbd_in = _align_rot_mat((0.0, 0.0, 1.0), (0.0, 1.0, 0.0), (-1.0, 0.0, 0.0), (0.0, 0.0, 1.0))
    add_box(bm, (0.195, 0.320, 0.288), center=(+0.978, ys_c, +0.304), bevel=0.010, mat_idx=mi["alu_satin"])
    for dy_b in (-0.140, +0.140):
        for dz_b in (-0.125, +0.125):
            add_cyl(bm, 0.007, 0.007, 0.008, center=(+0.878, ys_c + dy_b, +0.304 + dz_b), segments=6, rot_mat=ry90, mat_idx=mi["gunmetal"])
    add_box(bm, (0.018, 0.278, 0.068), center=(+0.879, ys_c, +0.408), bevel=0.004, mat_idx=mi["gunmetal"])
    if "decal_snacks_header" in mi:
        add_decal_quad(bm, 0.268, 0.062, center=(+0.8685, ys_c, +0.408), rot_mat=rm_stbd_in, mat_idx=mi["decal_snacks_header"])
    else:
        add_box(bm, (0.010, 0.124, 0.030), center=(+0.872, ys_c + 0.060, +0.410), bevel=0.002, mat_idx=mi["caution_yellow"])
        add_box(bm, (0.012, 0.108, 0.030), center=(+0.872, ys_c - 0.068, +0.410), bevel=0.002, mat_idx=mi["iva_mfd_green"])
    # 5 color-coded crimped foil ration pouches behind chrome spring-gate + clear acrylic
    add_box(bm, (0.022, 0.248, 0.138), center=(+0.892, ys_c, +0.304), mat_idx=mi["gunmetal_dark"])
    pouch_mats = (mi["white_hull"], mi["caution_yellow"], mi["code_blue"], mi["iva_suit_orange"], mi["code_green"])
    for kp, pm in enumerate(pouch_mats):
        zp = +0.252 + kp * 0.025
        add_box(bm, (0.062, 0.214, 0.019), center=(+0.920, ys_c, zp), bevel=0.005, mat_idx=pm)
        for dy_e in (-0.110, +0.110):
            add_box(bm, (0.054, 0.008, 0.015), center=(+0.920, ys_c + dy_e, zp), mat_idx=mi["alu_bright"])
    for dy_r in (-0.076, +0.076):
        add_cyl(bm, 0.004, 0.004, 0.136, center=(+0.882, ys_c + dy_r, +0.304), segments=10, mat_idx=mi["chrome"])
    add_box(bm, (0.006, 0.240, 0.134), center=(+0.876, ys_c, +0.304), mat_idx=mi["clear_acrylic"])
    add_box(bm, (0.070, 0.254, 0.062), center=(+0.908, ys_c, +0.194), bevel=0.005, mat_idx=mi["gunmetal_dark"])
    add_box(bm, (0.012, 0.236, 0.040), center=(+0.880, ys_c, +0.202), rot_mat=Matrix.Rotation(math.radians(16.0), 4, "Y"), mat_idx=mi["gunmetal"])

    # 3. UPPER AFT BAY (Y = -1.16..-0.86, Z = +0.155..+0.452): Circular Analog SOIL Gauge + Valves + Jar Cubby
    y_soil = -1.010
    add_box(bm, (0.032, 0.285, 0.150), center=(+1.066, y_soil, +0.376), bevel=0.005, mat_idx=mi["alu_satin"])
    add_cyl(bm, 0.058, 0.062, 0.026, center=(+1.042, -0.958, +0.384), segments=28, rot_mat=ry90, mat_idx=mi["gunmetal"])
    if "decal_soil_gauge" in mi:
        add_decal_disc(bm, 0.049, center=(+1.0285, -0.958, +0.384), rot_mat=rm_stbd_in, mat_idx=mi["decal_soil_gauge"], segments=28)
    else:
        add_cyl(bm, 0.045, 0.045, 0.006, center=(+1.030, -0.958, +0.384), segments=24, rot_mat=ry90, mat_idx=mi["polaroid_frame"])
    add_box(bm, (0.005, 0.0045, 0.036), center=(+1.024, -0.946, +0.371), rot_mat=Matrix.Rotation(math.radians(135.0), 4, "X"), mat_idx=mi["code_red"])
    add_cyl(bm, 0.007, 0.007, 0.008, center=(+1.024, -0.958, +0.384), segments=12, rot_mat=ry90, mat_idx=mi["gunmetal_dark"])
    add_cyl(bm, 0.050, 0.050, 0.004, center=(+1.020, -0.958, +0.384), segments=28, rot_mat=ry90, mat_idx=mi["clear_glass"])
    # Vertical bar-graph & twin red/blue shutoff valves
    add_box(bm, (0.016, 0.042, 0.082), center=(+1.044, -1.080, +0.398), bevel=0.003, mat_idx=mi["gunmetal_dark"])
    for kp, lm in enumerate((mi["led_green"], mi["led_green"], mi["led_amber"])):
        add_box(bm, (0.006, 0.026, 0.015), center=(+1.035, -1.080, +0.374 + kp * 0.022), mat_idx=lm)
    for yv, vm in ((-1.055, mi["code_red"]), (-1.112, mi["code_blue"])):
        add_cyl(bm, 0.008, 0.008, 0.032, center=(+1.036, yv, +0.328), segments=10, rot_mat=ry90, mat_idx=mi["chrome"])
        add_box(bm, (0.010, 0.036, 0.010), center=(+1.018, yv, +0.328), bevel=0.002, mat_idx=vm)
    # Chrome shelf retaining rail holding Egg 5 Duna Soil Mason Jar in zero-G
    add_bent_tube(bm, [(+0.884, -1.148, +0.158), (+0.884, -1.148, +0.194), (+0.884, -0.868, +0.194), (+0.884, -0.868, +0.158)], 0.006, segments=10, mat_idx=mi["chrome"])

    # 4. MID TIER (Y = -1.16..-0.50, Z = -0.195..+0.135): Perforated Magnetic Tool Shadow-Board w/ Individual 3D Tools
    x_peg = +1.035
    add_box(bm, (0.020, r_len - 0.028, 0.318), center=(x_peg + 0.012, ym, -0.030), bevel=0.004, mat_idx=mi["gunmetal_dark"])
    add_box(bm, (0.026, r_len - 0.024, 0.015), center=(x_peg + 0.008, ym, +0.124), mat_idx=mi["alu_satin"])
    add_box(bm, (0.026, r_len - 0.024, 0.015), center=(x_peg + 0.008, ym, -0.184), mat_idx=mi["alu_satin"])
    for iy in range(11):
        yp = -1.105 + iy * 0.055
        for iz in range(5):
            zp = -0.140 + iz * 0.055
            add_cyl(bm, 0.0035, 0.0035, 0.004, center=(x_peg, yp, zp), segments=6, rot_mat=ry90, mat_idx=mi["alu_satin"])

    x_tool = x_peg - 0.018
    # 4a. 5 Graduated Metallic Open-End Wrenches
    for kw in range(5):
        yw = -1.100 + kw * 0.054
        w_len = 0.205 - kw * 0.022
        w_r = 0.018 - kw * 0.0018
        z_top_w = +0.086
        z_mid_w = z_top_w - 0.5 * w_len
        add_box(bm, (0.007, 0.014 - kw * 0.001, w_len - 2.0 * w_r), center=(x_tool, yw, z_mid_w), bevel=0.002, mat_idx=mi["alu_bright"])
        for z_hd, jaw_s in ((z_top_w, +1), (z_top_w - w_len, -1)):
            add_cyl(bm, w_r, w_r, 0.008, center=(x_tool, yw, z_hd), segments=12, rot_mat=ry90, mat_idx=mi["chrome"])
            add_box(bm, (0.010, w_r * 0.85, w_r * 0.95), center=(x_tool - 0.002, yw, z_hd + jaw_s * w_r * 0.65), mat_idx=mi["gunmetal_dark"])
        add_cyl(bm, 0.004, 0.004, 0.022, center=(x_tool + 0.009, yw, z_top_w), segments=8, rot_mat=ry90, mat_idx=mi["gunmetal"])

    # 4b. T-Handle Hex Driver
    add_cyl(bm, 0.005, 0.005, 0.168, center=(x_tool, -0.805, -0.015), segments=10, mat_idx=mi["chrome"])
    add_cyl(bm, 0.009, 0.009, 0.088, center=(x_tool, -0.805, +0.072), segments=10, rot_mat=Matrix.Rotation(math.radians(90.0), 4, "X"), mat_idx=mi["code_red"])

    # 4c. Needle-Nose Pliers
    for dy_p, ang_p in ((-0.014, +9.0), (+0.014, -9.0)):
        add_box(bm, (0.008, 0.011, 0.094), center=(x_tool, -0.720 + dy_p, -0.050), rot_mat=Matrix.Rotation(math.radians(ang_p), 4, "X"), bevel=0.003, mat_idx=mi["code_red"])
        add_box(bm, (0.006, 0.008, 0.064), center=(x_tool, -0.720 - dy_p * 0.4, +0.028), rot_mat=Matrix.Rotation(math.radians(-ang_p * 0.7), 4, "X"), mat_idx=mi["gunmetal"])
    add_cyl(bm, 0.010, 0.010, 0.010, center=(x_tool, -0.720, -0.004), segments=10, rot_mat=ry90, mat_idx=mi["alu_bright"])

    # 4d. Silver Duct-Tape Roll on Peg
    add_hollow_ring(bm, 0.022, 0.044, -0.022, +0.022, segments=20, rot_mat=ry90, offset=(x_tool - 0.006, -0.625, +0.046), mat_idx=mi["duct_tape"])
    add_hollow_ring(bm, 0.018, 0.023, -0.023, +0.023, segments=18, rot_mat=ry90, offset=(x_tool - 0.006, -0.625, +0.046), mat_idx=mi["masking_tape"])
    add_cyl(bm, 0.007, 0.007, 0.055, center=(x_tool + 0.004, -0.625, +0.046), segments=10, rot_mat=ry90, mat_idx=mi["gunmetal"])

    # 4e. Yellow-Handled Aerospace Dead-Blow Hammer
    add_box(bm, (0.014, 0.020, 0.195), center=(x_tool, -0.548, -0.056), bevel=0.005, mat_idx=mi["caution_yellow"])
    add_box(bm, (0.016, 0.023, 0.065), center=(x_tool, -0.548, -0.120), bevel=0.005, mat_idx=mi["rubber_seal"])
    add_cyl(bm, 0.018, 0.018, 0.090, center=(x_tool, -0.548, +0.048), segments=14, rot_mat=Matrix.Rotation(math.radians(90.0), 4, "X"), mat_idx=mi["gunmetal"])
    for dy_h in (-0.047, +0.047):
        add_cyl(bm, 0.017, 0.017, 0.010, center=(x_tool, -0.548 + dy_h, +0.048), segments=14, rot_mat=Matrix.Rotation(math.radians(90.0), 4, "X"), mat_idx=mi["alu_bright"])

    # 5. LOWER TIER (Y = -1.16..-0.50, Z = -0.56..-0.215): Sealed Geology Sample Drawer
    z_drw = -0.384
    add_box(bm, (0.205, r_len - 0.042, 0.326), center=(+0.985, ym, z_drw), bevel=0.010, mat_idx=mi["alu_satin"])
    add_box(bm, (0.014, r_len - 0.076, 0.282), center=(+0.880, ym, z_drw), bevel=0.005, mat_idx=mi["alu_bright"])
    add_box(bm, (0.008, r_len - 0.096, 0.024), center=(+0.872, ym, z_drw + 0.108), mat_idx=mi["caution_yellow"])
    add_bent_tube(
        bm,
        [(+0.876, ym - 0.175, z_drw + 0.044), (+0.848, ym - 0.175, z_drw + 0.044), (+0.848, ym + 0.175, z_drw + 0.044), (+0.876, ym + 0.175, z_drw + 0.044)],
        0.009,
        segments=12,
        mat_idx=mi["chrome"],
    )
    for dy_c in (-0.250, +0.250):
        add_box(bm, (0.024, 0.036, 0.062), center=(+0.874, ym + dy_c, z_drw + 0.064), bevel=0.004, mat_idx=mi["gunmetal"])
        add_box(bm, (0.020, 0.022, 0.042), center=(+0.862, ym + dy_c, z_drw + 0.078), rot_mat=Matrix.Rotation(math.radians(-18.0), 4, "Y"), bevel=0.003, mat_idx=mi["caution_yellow"])
    add_box(bm, (0.010, r_len - 0.060, 0.036), center=(+0.876, ym, -0.534), bevel=0.004, mat_idx=mi["duna_soil"])


# ---------------------------------------------------------------------------
# IVA_CeilingArch (Strictly Z >= +0.50 m so Section Plan at Z=+0.36 m Is Clean!)
# ---------------------------------------------------------------------------


def _build_ceiling_arch(
    bm_ceil: bmesh.types.BMesh,
    p: Mk3LanderParams,
    c: ZoneContracts,
    mi: dict[str, int],
) -> None:
    """Build IVA_CeilingArch (zenith tunnel ring, curved ceiling hoops, diamond liners, 3-panel breaker arch)."""
    z_ceil = c.iva_ceiling_max_z - 0.010  # +0.820 (strictly <= c.iva_ceiling_max_z = +0.830!)

    # 1. Zenith FreeIva Docking Tunnel Ring Collar (open central aperture R = 0.475..0.595)
    add_hollow_ring(bm_ceil, 0.475, 0.595, z_ceil - 0.072, z_ceil, segments=48, mat_idx=mi["gunmetal"])
    add_hollow_ring(bm_ceil, 0.468, 0.512, z_ceil - 0.082, z_ceil - 0.062, segments=48, mat_idx=mi["alu_satin"])
    for k in range(4):
        ang = math.radians(45.0 + 90.0 * k)
        add_box(
            bm_ceil,
            (0.105, 0.020, 0.010),
            center=(0.540 * math.sin(ang), 0.540 * math.cos(ang), z_ceil - 0.074),
            rot_mat=Matrix.Rotation(-ang, 4, "Z"),
            mat_idx=mi["caution_yellow"],
        )

    # 2. Curved Ceiling Hoops, Upper Shoulder Diamond Quilts & Cove Lights (Z = +0.50..+0.82)
    for side in (-1, +1):
        for yr in (-1.19, -0.47, +0.24):
            x_outer = _safe_half_x(yr, +0.51, p, c, margin=0.070) - 0.024
            x_mid_h = min(x_outer - 0.14, _safe_half_x(yr, +0.72, p, c, margin=0.080) - 0.024)
            x_inner = 0.585 if abs(yr) < 0.56 else 0.445
            p0 = Vector((side * x_outer, yr, +0.505))
            p1 = Vector((side * max(x_inner + 0.05, x_mid_h), yr, +0.715))
            p2 = Vector((side * x_inner, yr, z_ceil - 0.028))
            for a, b in ((p0, p1), (p1, p2)):
                dv = b - a
                mid = 0.5 * (a + b)
                rm = _align_rot_mat((0.0, 0.0, 1.0), (0.0, 1.0, 0.0), (dv.x, dv.y, dv.z), (0.0, 1.0, 0.0))
                add_box(bm_ceil, (0.040, 0.048, dv.length + 0.014), center=(mid.x, mid.y, mid.z), rot_mat=rm, bevel=0.005, mat_idx=mi["gunmetal"])

        # Flanking ceiling diamond-quilted headliner panels beside zenith hatch tunnel (aft shoulders remain clean dark gunmetal arch)
        rm_c_side = _align_rot_mat((0.0, 0.0, 1.0), (0.0, 1.0, 0.0), (-side * 0.34, 0.0, -0.94), (0.0, 1.0, 0.0))
        _add_diamond_quilted_panel(
            bm_ceil,
            0.300,
            1.140,
            0.026,
            center=(side * 0.765, -0.340, +0.715),
            rot_mat=rm_c_side,
            mat_quilt=mi["iva_quilt"],
            diamond_rx=0.084,
            diamond_ry=0.096,
        )
        # Overhead linear light diffuser cove housing
        add_box(bm_ceil, (0.088, 0.600, 0.024), center=(side * 0.760, -0.250, +0.788), bevel=0.005, mat_idx=mi["gunmetal"])
        add_box(bm_ceil, (0.042, 0.520, 0.009), center=(side * 0.760, -0.250, +0.775), mat_idx=mi["led_warm"])

    # Aft ceiling diamond-quilted bay & aft bulkhead quilted header strictly inside Core_PressureVessel superellipse!
    # rm_aft_in W=0.880 (|X|<=0.44 vs Core_PressureVessel |X_in|>=0.56 at Z=+0.74) -> ZERO 4-lobed pillow poke-through!
    rm_c_down = _align_rot_mat((0.0, 0.0, 1.0), (0.0, 1.0, 0.0), (0.0, 0.0, -1.0), (0.0, 1.0, 0.0))
    _add_diamond_quilted_panel(bm_ceil, 0.720, 0.620, 0.024, center=(0.0, -0.970, +0.774), rot_mat=rm_c_down, mat_quilt=mi["iva_quilt"], diamond_rx=0.088, diamond_ry=0.088)
    add_box(bm_ceil, (1.440, 0.020, 0.270), center=(0.0, c.iva_aft_wall_y + 0.014, +0.675), mat_idx=mi["gunmetal"])
    rm_aft_in = _align_rot_mat((0.0, 0.0, 1.0), (0.0, 1.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0))
    _add_diamond_quilted_panel(bm_ceil, 0.880, 0.205, 0.022, center=(0.0, c.iva_aft_wall_y + 0.032, +0.655), rot_mat=rm_aft_in, mat_quilt=mi["iva_quilt"], diamond_rx=0.082, diamond_ry=0.080)

    # 3. Contoured 3-Panel Curved Overhead Circuit-Breaker Arch (Z = +0.62..+0.81 m directly above upper window brow!)
    n_ov_c = Vector((0.0, -0.407, -0.914)).normalized()
    up_ov_c = Vector((0.0, 0.914, -0.407)).normalized()
    rm_ov_c = _align_rot_mat((0.0, 0.0, 1.0), (0.0, 1.0, 0.0), (n_ov_c.x, n_ov_c.y, n_ov_c.z), (up_ov_c.x, up_ov_c.y, up_ov_c.z))
    ov_c_pos = Vector((0.0, +1.220, +0.720))
    add_box(bm_ceil, (0.640, 0.250, 0.056), center=(ov_c_pos.x, ov_c_pos.y, ov_c_pos.z), rot_mat=rm_ov_c, bevel=0.011, mat_idx=mi["iva_console"])
    # Two rows of 8 white-ringed overhead pull-out circuit breakers
    for row_y in (-0.082, +0.082):
        for kb in range(8):
            bx = -0.245 + kb * 0.070
            bp = ov_c_pos + (rm_ov_c @ Vector((bx, row_y, +0.031)))
            add_cyl(bm_ceil, 0.009, 0.009, 0.010, center=(bp.x, bp.y, bp.z), segments=10, rot_mat=rm_ov_c, mat_idx=mi["alu_satin"])
            cp = bp + (rm_ov_c.to_3x3() @ Vector((0.0, 0.0, 0.007)))
            add_cyl(bm_ceil, 0.006, 0.006, 0.009, center=(cp.x, cp.y, cp.z), segments=10, rot_mat=rm_ov_c, mat_idx=mi["white_hull"] if kb % 4 else mi["caution_yellow"])

    # Port & Starboard canted overhead breaker wing panels curving into side hoops (strictly Z in [+0.62, +0.82]!)
    for side in (-1, +1):
        n_w = Vector((-side * 0.34, -0.36, -0.87)).normalized()
        rm_ov_w = _align_rot_mat((0.0, 0.0, 1.0), (0.0, 1.0, 0.0), (n_w.x, n_w.y, n_w.z), (0.0, 0.90, -0.42))
        add_box(bm_ceil, (0.360, 0.240, 0.054), center=(side * 0.495, +1.100, +0.706), rot_mat=rm_ov_w, bevel=0.010, mat_idx=mi["iva_console"])
        # Yellow bent overhead brow grab rail cleanly above +0.55 upper window brow
        add_bent_tube(
            bm_ceil,
            [
                (side * 0.145, +1.000, +0.725),
                (side * 0.145, +1.000, +0.675),
                (side * 0.540, +0.940, +0.665),
                (side * 0.585, +0.940, +0.715),
            ],
            0.012,
            segments=12,
            mat_idx=mi["caution_yellow"],
        )


# ---------------------------------------------------------------------------
# All 8 Crafted 3D OOPS Career Easter Eggs (IVA_EasterEggs)
# ---------------------------------------------------------------------------


def _build_easter_eggs(
    bm: bmesh.types.BMesh,
    c: ZoneContracts,
    mi: dict[str, int],
) -> None:
    """Sculpt all 8 authentic 3D OOPS career Easter eggs cleanly clear of aft handrails & visible at eye level."""
    y_jamb = c.iva_aft_wall_y + 0.032  # -1.563 (proud of aft hatch jamb skin)
    rm_aft_face = _align_rot_mat((0.0, 0.0, 1.0), (0.0, 1.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0))
    rx90 = Matrix.Rotation(math.radians(90.0), 4, "X")

    # --- EGGS 1-3: 3x Curled Sticky Notes (Yellow, Light-Blue, Pink) on Unobstructed Starboard Aft Jamb ---
    notes = (
        (+0.692, +0.292, -6.5, mi["sticky_yellow"], mi.get("decal_sticky_1"), 0.009),  # NO REVERTS — CHECK STAGING
        (+0.696, +0.208, +5.5, mi["sticky_blue"], mi.get("decal_sticky_2"), 0.010),    # IF IN DOUBT: hand_over()
        (+0.688, +0.124, -4.0, mi["sticky_pink"], mi.get("decal_sticky_3"), 0.008),    # CHECK KER dV BEFORE BURN
    )
    for nx, nz, roll_deg, m_idx, d_idx, curl_d in notes:
        rm_n = rm_aft_face @ Matrix.Rotation(math.radians(roll_deg), 4, "Z")
        _add_curled_sheet(
            bm, 0.068, 0.068, 0.0016, curl_d,
            center=(nx, y_jamb + 0.002, nz), rot_mat=rm_n,
            mat_idx=m_idx, front_mat_idx=d_idx,
        )
        if d_idx is None:
            for line_i, line_w in enumerate((0.048, 0.040, 0.044)):
                lz = +0.016 - line_i * 0.014
                lp = Vector((nx, y_jamb + 0.002, nz)) + (rm_n @ Vector((-0.003, lz, 0.002 + curl_d * ((0.5 - lz / 0.066) ** 2.2))))
                add_box(bm, (line_w, 0.0038, 0.0012), center=(lp.x, lp.y, lp.z), rot_mat=rm_n, mat_idx=mi["gunmetal_dark"])

    # --- EGG 4: Guarded "DO NOT TOUCH MECHJEB" Switch on Unobstructed Starboard Jamb (X=+0.580, Z=+0.248) ---
    ex4, ey4, ez4 = +0.580, y_jamb + 0.004, +0.248
    add_box(bm, (0.104, 0.008, 0.130), center=(ex4, ey4, ez4), bevel=0.003, mat_idx=mi["alu_satin"])
    if "decal_mechjeb_plate" in mi:
        add_decal_quad(bm, 0.100, 0.126, center=(ex4, ey4 + 0.0046, ez4), rot_mat=rm_aft_face, mat_idx=mi["decal_mechjeb_plate"])
    else:
        add_box(bm, (0.088, 0.006, 0.039), center=(ex4, ey4 + 0.006, ez4 + 0.031), bevel=0.002, mat_idx=mi["code_red"])
        add_box(bm, (0.074, 0.003, 0.007), center=(ex4, ey4 + 0.010, ez4 + 0.039), mat_idx=mi["white_hull"])
        add_box(bm, (0.064, 0.003, 0.007), center=(ex4, ey4 + 0.010, ez4 + 0.024), mat_idx=mi["white_hull"])
    for sx in (-0.040, +0.040):
        for sz in (-0.053, +0.053):
            add_cyl(bm, 0.005, 0.005, 0.006, center=(ex4 + sx, ey4 + 0.006, ez4 + sz), segments=6, rot_mat=rx90, mat_idx=mi["chrome"])
    add_box(bm, (0.042, 0.014, 0.050), center=(ex4, ey4 + 0.009, ez4 - 0.022), bevel=0.003, mat_idx=mi["gunmetal_dark"])
    sw_rot = Matrix.Rotation(math.radians(14.0), 4, "X")
    add_box(bm, (0.025, 0.016, 0.034), center=(ex4, ey4 + 0.016, ez4 - 0.022), rot_mat=sw_rot, bevel=0.003, mat_idx=mi["led_green"])
    if "decal_mechjeb_switch" in mi:
        sw_face_rot = sw_rot @ rm_aft_face
        sw_face_pos = Vector((ex4, ey4 + 0.016, ez4 - 0.022)) + (sw_rot @ Vector((0.0, +0.0086, 0.0)))
        add_decal_quad(bm, 0.022, 0.030, center=(sw_face_pos.x, sw_face_pos.y, sw_face_pos.z), rot_mat=sw_face_rot, mat_idx=mi["decal_mechjeb_switch"])
    add_cyl(bm, 0.005, 0.005, 0.052, center=(ex4, ey4 + 0.010, ez4 + 0.006), segments=10, rot_mat=Matrix.Rotation(math.radians(90.0), 4, "Y"), mat_idx=mi["chrome"])
    cov_rot = Matrix.Rotation(math.radians(-16.0), 4, "X")
    cov_pivot = Vector((ex4, ey4 + 0.010, ez4 + 0.006))
    for loc_off, sz_c in (
        ((0.0, +0.026, -0.029), (0.050, 0.004, 0.062)),
        ((-0.023, +0.013, -0.029), (0.004, 0.026, 0.062)),
        ((+0.023, +0.013, -0.029), (0.004, 0.026, 0.062)),
        ((0.0, +0.013, -0.058), (0.050, 0.026, 0.004)),
    ):
        wp = cov_pivot + (cov_rot @ Vector(loc_off))
        add_box(bm, sz_c, center=(wp.x, wp.y, wp.z), rot_mat=cov_rot, mat_idx=mi["clear_acrylic"])
    rm_tape = rm_aft_face @ Matrix.Rotation(math.radians(-2.8), 4, "Z")
    add_box(bm, (0.096, 0.020, 0.0025), center=(ex4 + 0.003, ey4 + 0.002, ez4 - 0.077), rot_mat=rm_tape, mat_idx=mi["masking_tape"])
    if "decal_mechjeb_tape" in mi:
        add_decal_quad(bm, 0.094, 0.019, center=(ex4 + 0.003, ey4 + 0.0038, ez4 - 0.077), rot_mat=rm_tape, mat_idx=mi["decal_mechjeb_tape"])

    # --- EGG 5: "DUNA SOIL — NOT SNACKS (Ares 3)" Lathed Clear Glass Mason Jar on Starboard Cubby Shelf ---
    jx, jy, jz = +0.978, -1.005, +0.157  # Seated flush on +0.145 shelf top (+0.155)!
    jar_profile = [
        (0.004, 0.000),
        (0.042, 0.000),
        (0.048, 0.008),
        (0.049, 0.094),
        (0.044, 0.108),
        (0.039, 0.116),
        (0.042, 0.124),
        (0.039, 0.129),
    ]
    add_lathe(bm, jar_profile, segments=24, center=(jx, jy, jz), mat_idx=mi["clear_glass"], cap_bottom=True, cap_top=False)
    soil_prof = [
        (0.004, 0.006),
        (0.043, 0.006),
        (0.044, 0.072),
        (0.036, 0.081),
        (0.018, 0.087),
        (0.003, 0.084),
    ]
    add_lathe(bm, soil_prof, segments=18, center=(jx, jy, jz), mat_idx=mi["duna_soil"], cap_bottom=True, cap_top=True)
    for dx_c, dy_c, dz_c, rc in ((-0.014, +0.012, 0.082, 0.012), (+0.016, -0.010, 0.080, 0.011), (+0.002, +0.016, 0.085, 0.009)):
        res = bmesh.ops.create_icosphere(bm, subdivisions=1, radius=rc, matrix=Matrix.Translation(Vector((jx + dx_c, jy + dy_c, jz + dz_c))))
        set_faces_mat(list({f for v in res["verts"] for f in v.link_faces}), mi["duna_soil"])
    add_hollow_ring(bm, 0.036, 0.046, jz + 0.122, jz + 0.130, segments=24, offset=(jx, jy, 0.0), mat_idx=mi["iva_suit_orange"])
    add_cyl(bm, 0.043, 0.038, 0.012, center=(jx, jy, jz + 0.136), segments=24, mat_idx=mi["clear_glass"])
    add_hollow_ring(bm, 0.040, 0.043, jz + 0.112, jz + 0.116, segments=20, offset=(jx, jy, 0.0), mat_idx=mi["chrome"])
    add_bent_tube(
        bm,
        [(jx, jy - 0.044, jz + 0.114), (jx, jy - 0.046, jz + 0.144), (jx, jy, jz + 0.148), (jx, jy + 0.046, jz + 0.144), (jx, jy + 0.044, jz + 0.114)],
        0.0024,
        segments=8,
        mat_idx=mi["chrome"],
    )
    add_bent_tube(
        bm,
        [(jx - 0.043, jy - 0.012, jz + 0.114), (jx - 0.056, jy - 0.012, jz + 0.095), (jx - 0.056, jy + 0.012, jz + 0.095), (jx - 0.043, jy + 0.012, jz + 0.114)],
        0.0022,
        segments=8,
        mat_idx=mi["chrome"],
    )
    if "decal_duna_jar_label" in mi:
        # Curved masking-tape label wrapped snugly around the cabin-facing (-X) front of the Mason Jar!
        add_curved_decal_strip(
            bm, 0.0502, 0.036, 52.0,
            center=(jx, jy, jz + 0.056),
            outward_dir_xy=(-1.0, 0.0),
            mat_idx=mi["decal_duna_jar_label"],
            segments=14,
        )
    else:
        rm_lbl = _align_rot_mat((0.0, 0.0, 1.0), (0.0, 1.0, 0.0), (-1.0, 0.0, 0.0), (0.0, 0.0, 1.0)) @ Matrix.Rotation(math.radians(-6.0), 4, "Z")
        add_box(bm, (0.068, 0.026, 0.003), center=(jx - 0.050, jy, jz + 0.058), rot_mat=rm_lbl, mat_idx=mi["masking_tape"])
        add_box(bm, (0.054, 0.004, 0.0015), center=(jx - 0.052, jy, jz + 0.063), rot_mat=rm_lbl, mat_idx=mi["gunmetal_dark"])
        add_box(bm, (0.044, 0.004, 0.0015), center=(jx - 0.052, jy, jz + 0.053), rot_mat=rm_lbl, mat_idx=mi["gunmetal_dark"])

    # --- EGG 6: 3x Taped Polaroids (Hestia 1, Phoebe 3, Ares 3) at Eye Level on Starboard Aft Jamb ---
    polaroids = (
        (+0.562, +0.402, -4.5, mi["polaroid_blue"], mi["alu_bright"], mi.get("decal_polaroid_1")),
        (+0.630, +0.408, +3.0, mi["polaroid_mint"], mi["white_hull"], mi.get("decal_polaroid_2")),
        (+0.698, +0.400, -5.0, mi["duna_soil"], mi["copper_gold"], mi.get("decal_polaroid_3")),
    )
    for px, pz, tilt_deg, bg_mat, subj_mat, d_pol in polaroids:
        rm_p = rm_aft_face @ Matrix.Rotation(math.radians(tilt_deg), 4, "Z")
        p_o = Vector((px, y_jamb + 0.004, pz))
        add_box(bm, (0.064, 0.078, 0.003), center=(p_o.x, p_o.y, p_o.z), rot_mat=rm_p, bevel=0.001, mat_idx=mi["polaroid_frame"])
        if d_pol is not None:
            fp = p_o + (rm_p @ Vector((0.0, 0.0, +0.0020)))
            add_decal_quad(bm, 0.062, 0.076, center=(fp.x, fp.y, fp.z), rot_mat=rm_p, mat_idx=d_pol)
        else:
            img_p = p_o + (rm_p @ Vector((0.0, +0.006, +0.0022)))
            add_box(bm, (0.052, 0.052, 0.0014), center=(img_p.x, img_p.y, img_p.z), rot_mat=rm_p, mat_idx=bg_mat)
            sub_p = p_o + (rm_p @ Vector((+0.003, +0.009, +0.0034)))
            add_box(bm, (0.018, 0.008, 0.0012), center=(sub_p.x, sub_p.y, sub_p.z), rot_mat=rm_p, mat_idx=subj_mat)
        tp = p_o + (rm_p @ Vector((0.0, +0.040, +0.0030)))
        add_box(bm, (0.034, 0.013, 0.0018), center=(tp.x, tp.y, tp.z), rot_mat=rm_p @ Matrix.Rotation(math.radians(-tilt_deg * 1.4), 4, "Z"), mat_idx=mi["masking_tape"])

    # --- EGG 7: "CapCom Approved" Brushed Steel Space Mug in Bolted C-Cup Gimbal Bracket ---
    mx, my, mz = +0.638, y_jamb + 0.048, -0.235
    add_box(bm, (0.074, 0.010, 0.092), center=(mx, y_jamb + 0.005, mz), bevel=0.003, mat_idx=mi["alu_satin"])
    for sx in (-0.026, +0.026):
        for sz in (-0.034, +0.034):
            add_cyl(bm, 0.0045, 0.0045, 0.006, center=(mx + sx, y_jamb + 0.011, mz + sz), segments=6, rot_mat=rx90, mat_idx=mi["gunmetal"])
    add_box(bm, (0.022, 0.034, 0.018), center=(mx, y_jamb + 0.022, mz - 0.018), mat_idx=mi["gunmetal"])
    add_hollow_ring(bm, 0.036, 0.044, mz - 0.028, mz - 0.008, segments=22, az_start_deg=-130.0, az_end_deg=130.0, offset=(mx, my, 0.0), mat_idx=mi["alu_satin"])
    add_cyl(bm, 0.034, 0.034, 0.008, center=(mx, my, mz - 0.056), segments=18, mat_idx=mi["gunmetal"])
    mug_prof = [(0.004, -0.052), (0.031, -0.052), (0.034, -0.025), (0.038, +0.044), (0.039, +0.052), (0.035, +0.054)]
    add_lathe(bm, mug_prof, segments=24, center=(mx, my, mz), mat_idx=mi["alu_bright"], cap_bottom=True, cap_top=True)
    add_cyl(bm, 0.039, 0.037, 0.016, center=(mx, my, mz + 0.060), segments=24, mat_idx=mi["gunmetal_dark"])
    add_box(bm, (0.016, 0.022, 0.010), center=(mx, my + 0.022, mz + 0.070), bevel=0.003, mat_idx=mi["gunmetal"])
    if "decal_capcom_mug" in mi:
        # Curved "CAPCOM APPROVED" yellow/black badge wrapped cleanly across the cabin-facing (+Y) side of the mug!
        add_curved_decal_strip(
            bm, 0.0386, 0.034, 58.0,
            center=(mx, my, mz + 0.018),
            outward_dir_xy=(-0.22, +0.975),
            mat_idx=mi["decal_capcom_mug"],
            segments=16,
        )
    else:
        add_hollow_ring(bm, 0.037, 0.0395, mz + 0.006, mz + 0.028, segments=24, az_start_deg=-55.0, az_end_deg=55.0, offset=(mx, my, 0.0), mat_idx=mi["caution_yellow"])
    add_bent_tube(
        bm,
        [(mx + 0.036, my, mz + 0.036), (mx + 0.058, my, mz + 0.032), (mx + 0.058, my, mz - 0.014), (mx + 0.034, my, mz - 0.022)],
        0.0055,
        segments=10,
        mat_idx=mi["gunmetal"],
    )

    # --- EGG 8: "WAIT FOR COMMS" Laminated Checklist w/ 4 Wrinkled Diagonal Silver Duct-Tape Corners ---
    cx8, cy8, cz8 = +0.592, y_jamb + 0.003, -0.010
    rm_chk = rm_aft_face @ Matrix.Rotation(math.radians(-1.8), 4, "Z")
    add_box(bm, (0.130, 0.162, 0.003), center=(cx8, cy8, cz8), rot_mat=rm_chk, bevel=0.001, mat_idx=mi["polaroid_frame"])
    if "decal_comms_checklist" in mi:
        cp8 = Vector((cx8, cy8, cz8)) + (rm_chk @ Vector((0.0, 0.0, +0.0020)))
        add_decal_quad(bm, 0.126, 0.158, center=(cp8.x, cp8.y, cp8.z), rot_mat=rm_chk, mat_idx=mi["decal_comms_checklist"])
    else:
        hdr_p = Vector((cx8, cy8, cz8)) + (rm_chk @ Vector((0.0, +0.060, +0.002)))
        add_box(bm, (0.114, 0.020, 0.0014), center=(hdr_p.x, hdr_p.y, hdr_p.z), rot_mat=rm_chk, mat_idx=mi["gunmetal_dark"])
        for ki in range(3):
            zy = +0.020 - ki * 0.038
            bp = Vector((cx8, cy8, cz8)) + (rm_chk @ Vector((-0.044, zy, +0.002)))
            add_box(bm, (0.015, 0.015, 0.0012), center=(bp.x, bp.y, bp.z), rot_mat=rm_chk, mat_idx=mi["gunmetal"])
            gp = Vector((cx8, cy8, cz8)) + (rm_chk @ Vector((-0.044, zy, +0.003)))
            add_box(bm, (0.009, 0.009, 0.0012), center=(gp.x, gp.y, gp.z), rot_mat=rm_chk, mat_idx=mi["code_green"])
            lp = Vector((cx8, cy8, cz8)) + (rm_chk @ Vector((+0.010, zy, +0.002)))
            add_box(bm, (0.080, 0.007, 0.0012), center=(lp.x, lp.y, lp.z), rot_mat=rm_chk, mat_idx=mi["gunmetal_dark"])
    for sx in (-1, +1):
        for sz in (-1, +1):
            t_ang = 45.0 if (sx * sz < 0) else -45.0
            tp = Vector((cx8, cy8, cz8)) + (rm_chk @ Vector((sx * 0.056, sz * 0.072, +0.0038)))
            add_box(
                bm,
                (0.052, 0.017, 0.0030),
                center=(tp.x, tp.y, tp.z),
                rot_mat=rm_chk @ Matrix.Rotation(math.radians(t_ang), 4, "Z"),
                bevel=0.0008,
                mat_idx=mi["duct_tape"],
            )


# ---------------------------------------------------------------------------
# All 40 Real Installed KSP .mu Props (Verified Local Axes, Squat 1.96 m Fit!)
# ---------------------------------------------------------------------------


def _hide_freeiva_helper_meshes(holder: bpy.types.Object) -> int:
    """Hide FreeIva shader-mask ``cutout`` and exterior ``tube`` helper volumes; return visible mesh count."""
    vis = 0

    def _walk(o: bpy.types.Object) -> None:
        nonlocal vis
        nl = o.name.lower()
        if o.type == "MESH":
            if nl.startswith("cutout") or nl.startswith("tube"):
                o.hide_render = True
                o.hide_viewport = True
            elif not o.hide_render:
                vis += 1
        for ch in o.children:
            _walk(ch)

    _walk(holder)
    return vis


def _place_real_ksp_props(
    p: Mk3LanderParams,
    c: ZoneContracts,
    coll_props: bpy.types.Collection,
    obj_ceiling: bpy.types.Object,
) -> list[dict[str, object]]:
    """Import and accurately seat all 40 verified real installed KSP ``.mu`` props."""
    props = c.real_props
    records: list[dict[str, object]] = []

    def _add(
        slot_key: str,
        label: str,
        *,
        location: tuple[float, float, float],
        rotation_deg: tuple[float, float, float],
        scale: tuple[float, float, float] = (1.0, 1.0, 1.0),
        is_ceiling: bool = False,
        hide_freeiva_helpers: bool = False,
    ) -> bpy.types.Object:
        pname, mu_path = props[slot_key]
        holder, rec = import_ksp_prop_mu(
            pname,
            mu_path,
            coll_props,
            label,
            location=location,
            rotation_deg=rotation_deg,
            scale=scale,
        )
        if hide_freeiva_helpers:
            rec["visible_mesh_count"] = _hide_freeiva_helper_meshes(holder)
        if is_ceiling:
            holder.parent = obj_ceiling
            rec["is_ceiling"] = True
        else:
            rec["is_ceiling"] = False
        records.append(rec)
        return holder

    # 1. Three Real Aerospace Bucket Seats (NF_SEAT_Pilot & NF_SEAT_Crew x2)
    seat_scale = 1.62
    for slot_key, label, spos, yaw_deg, x_ctr_off in (
        ("seat_pilot", "Seat_Pilot", p.pilot_seat_pos, 0.0, 0.033),
        ("seat_crew", "Seat_Scientist", p.scientist_seat_pos, p.scientist_yaw_deg, 0.035),
        ("seat_crew", "Seat_Engineer", p.engineer_seat_pos, p.engineer_yaw_deg, 0.035),
    ):
        rz = Matrix.Rotation(math.radians(yaw_deg), 4, "Z")
        shift = rz @ Vector((-x_ctr_off * seat_scale, 0.0, -0.071 * seat_scale))
        loc = (spos[0] + shift.x, spos[1] + shift.y, spos[2] + shift.z)
        _add(slot_key, label, location=loc, rotation_deg=(0.0, 0.0, yaw_deg), scale=(seat_scale, seat_scale, seat_scale))

    # 2. Pilot Main Console Real MFDs, Annunciator Bar & Guarded Switchgear (Z = -0.135..+0.035, Y = +1.50!)
    p_ctr, p_rm, p_ex, p_ey, p_ez = _console_frame((0.0, +1.500, -0.048), yaw_deg=0.0, pitch_deg=26.0)
    rot_pilot_z = _align_euler_deg((0.0, 0.0, 1.0), (0.0, 1.0, 0.0), (p_ez.x, p_ez.y, p_ez.z), (p_ey.x, p_ey.y, p_ey.z))
    for side, tag in ((-1, "Pilot_MFD_Left"), (+1, "Pilot_MFD_Right")):
        mp = p_ctr + p_ex * (side * 0.244 - 0.013) + p_ey * 0.010 + p_ez * 0.003
        _add("mfd_large", tag, location=(mp.x, mp.y, mp.z), rotation_deg=rot_pilot_z, scale=(0.75, 0.75, 0.75))

    ind_p = p_ctr + p_ey * 0.038 + p_ez * 0.011
    _add("indicator_bar", "Pilot_IndicatorBar", location=(ind_p.x, ind_p.y, ind_p.z), rotation_deg=rot_pilot_z, scale=(1.00, 1.02, 1.00))

    for side, tag in ((-1, "Pilot_SwitchCover_L"), (+1, "Pilot_SwitchCover_R")):
        sp = p_ctr + p_ex * (side * 0.425) + p_ey * 0.036 + p_ez * 0.002
        _add("switch_cover", tag, location=(sp.x, sp.y, sp.z), rotation_deg=rot_pilot_z, scale=(1.06, 1.06, 1.06))
    for kx, (skey, tag) in enumerate(
        (
            ("switch_rocker_g", "Pilot_Rocker_Green_1"),
            ("switch_rocker_g", "Pilot_Rocker_Green_2"),
            ("switch_rocker_r", "Pilot_Rocker_Red_1"),
            ("switch_rocker_r", "Pilot_Rocker_Red_2"),
        )
    ):
        rp = p_ctr + p_ex * (-0.045 + kx * 0.030) - p_ey * 0.064 + p_ez * 0.004
        _add(skey, tag, location=(rp.x, rp.y, rp.z), rotation_deg=rot_pilot_z, scale=(1.06, 1.06, 1.06))

    # 3. Pilot Hand Controllers (SideStick right, orion_translationController left on slim armrests)
    _add("stick_rot", "Pilot_Stick_Rot", location=(+0.355, +1.078, -0.242), rotation_deg=(0.0, 0.0, 0.0), scale=(1.10, 1.10, 1.10))
    _add("stick_rcs", "Pilot_Stick_RCS", location=(-0.355, +1.078, -0.242), rotation_deg=(0.0, 0.0, 0.0), scale=(1.20, 1.20, 1.20))

    # 4. Port Scientist Angled Console Real Screens & Breaker Panel
    s_ctr, s_rm, s_ex, s_ey, s_ez = _console_frame((-0.805, +0.665, -0.022), yaw_deg=-28.0, pitch_deg=22.0)
    rot_sci_z = _align_euler_deg((0.0, 0.0, 1.0), (0.0, 1.0, 0.0), (s_ez.x, s_ez.y, s_ez.z), (s_ey.x, s_ey.y, s_ey.z))
    rot_sci_ht = _align_euler_deg((0.0, -1.0, 0.0), (0.0, 0.0, 1.0), (s_ez.x, s_ez.y, s_ez.z), (s_ey.x, s_ey.y, s_ey.z))
    sp_main = s_ctr + s_ex * (+0.112) + s_ey * 0.014 + s_ez * 0.008
    _add("scrn_science", "Scientist_Screen_Main", location=(sp_main.x, sp_main.y, sp_main.z), rotation_deg=rot_sci_z, scale=(0.90, 0.90, 1.0))
    sp_nav = s_ctr + s_ex * (-0.148) + s_ey * 0.020 + s_ez * 0.003
    _add("ht_mfd_nav", "Scientist_MFD_Nav", location=(sp_nav.x, sp_nav.y, sp_nav.z), rotation_deg=rot_sci_ht, scale=(0.88, 0.88, 0.88))
    sp_pnl = s_ctr + s_ex * (-0.270) + s_ey * 0.018 + s_ez * 0.004
    _add("panel_grey2", "Scientist_BreakerPanel", location=(sp_pnl.x, sp_pnl.y, sp_pnl.z), rotation_deg=rot_sci_z, scale=(0.86, 0.90, 1.0))

    # 5. Starboard Engineer Angled Console Real Power/Fuel MFDs & Engineering Screen
    e_ctr, e_rm, e_ex, e_ey, e_ez = _console_frame((+0.805, +0.665, -0.022), yaw_deg=+28.0, pitch_deg=22.0)
    rot_eng_z = _align_euler_deg((0.0, 0.0, 1.0), (0.0, 1.0, 0.0), (e_ez.x, e_ez.y, e_ez.z), (e_ey.x, e_ey.y, e_ey.z))
    rot_eng_ht = _align_euler_deg((0.0, -1.0, 0.0), (0.0, 0.0, 1.0), (e_ez.x, e_ez.y, e_ez.z), (e_ey.x, e_ey.y, e_ey.z))
    ep_pwr = e_ctr + e_ex * (-0.162) + e_ey * 0.070 + e_ez * 0.006
    _add("mfd_power", "Engineer_MFD_Power", location=(ep_pwr.x, ep_pwr.y, ep_pwr.z), rotation_deg=rot_eng_z, scale=(1.18, 1.18, 1.0))
    ep_fuel = e_ctr + e_ex * (-0.162) - e_ey * 0.024 + e_ez * 0.006
    _add("mfd_fuel", "Engineer_MFD_Fuel", location=(ep_fuel.x, ep_fuel.y, ep_fuel.z), rotation_deg=rot_eng_z, scale=(0.92, 0.88, 1.0))
    ep_ops = e_ctr + e_ex * (+0.052) + e_ey * 0.020 + e_ez * 0.003
    _add("ht_mfd_ops", "Engineer_MFD_Ops", location=(ep_ops.x, ep_ops.y, ep_ops.z), rotation_deg=rot_eng_ht, scale=(0.88, 0.88, 0.88))
    ep_scrn = e_ctr + e_ex * (+0.222) + e_ey * 0.020 + e_ez * 0.008
    _add("scrn_eng", "Engineer_Screen_Tall", location=(ep_scrn.x, ep_scrn.y, ep_scrn.z), rotation_deg=rot_eng_z, scale=(0.84, 0.88, 1.0))

    # 6. Overhead Curved Circuit-Breaker Arch (Z = +0.62..+0.81), Lights, Ceiling Rails & Top FreeIva Hatch
    # All 10 tagged is_ceiling=True & parented to IVA_CeilingArch so section cut at Z=+0.36 m is crystal clear!
    n_ov_c = Vector((0.0, -0.407, -0.914)).normalized()
    up_ov_c = Vector((0.0, 0.914, -0.407)).normalized()
    rot_ov_horiz = _align_euler_deg((0.0, 0.0, 1.0), (0.0, 1.0, 0.0), (n_ov_c.x, n_ov_c.y, n_ov_c.z), (1.0, 0.0, 0.0))
    rot_ov_vert = _align_euler_deg((0.0, 0.0, 1.0), (0.0, 1.0, 0.0), (n_ov_c.x, n_ov_c.y, n_ov_c.z), (up_ov_c.x, up_ov_c.y, up_ov_c.z))
    ov_c_surf = Vector((0.0, +1.220, +0.720)) + n_ov_c * 0.031
    _add("panel_grey1", "CEIL_Ovhd_Panel_Center", location=(ov_c_surf.x, ov_c_surf.y, ov_c_surf.z), rotation_deg=rot_ov_horiz, scale=(1.10, 1.40, 1.0), is_ceiling=True)
    for side, tag in ((-1, "CEIL_Ovhd_Switch_L"), (+1, "CEIL_Ovhd_Switch_R")):
        sw_p = ov_c_surf + Vector((side * 0.250, 0.0, 0.0))
        _add("switch_cover", tag, location=(sw_p.x, sw_p.y, sw_p.z), rotation_deg=rot_ov_vert, scale=(1.10, 1.10, 1.10), is_ceiling=True)

    for side, skey, tag in ((-1, "panel_grey2", "CEIL_Ovhd_Panel_Port"), (+1, "panel_grey3", "CEIL_Ovhd_Panel_Stbd")):
        nw = Vector((-side * 0.34, -0.36, -0.87)).normalized()
        rot_w = _align_euler_deg((0.0, 0.0, 1.0), (0.0, 1.0, 0.0), (nw.x, nw.y, nw.z), (0.0, 0.90, -0.42))
        wp = Vector((side * 0.495, +1.100, +0.706)) + nw * 0.030
        _add(skey, tag, location=(wp.x, wp.y, wp.z), rotation_deg=rot_w, scale=(1.18, 1.18, 1.0), is_ceiling=True)

    # Zenith Top Circular FreeIva Hatch (handle_interior at +Z -> flip 180 deg around X to face -Z into cabin!)
    _add(
        "hatch_top",
        "CEIL_Hatch_Top_FreeIva",
        location=(0.0, 0.0, c.iva_ceiling_max_z - 0.092),
        rotation_deg=(180.0, 0.0, 0.0),
        scale=(0.96, 0.96, 0.96),
        is_ceiling=True,
        hide_freeiva_helpers=True,
    )

    rot_light = _align_euler_deg((0.0, 0.0, 1.0), (1.0, 0.0, 0.0), (0.0, 0.0, -1.0), (0.0, 1.0, 0.0))
    for side, tag in ((-1, "CEIL_LightTube_Port"), (+1, "CEIL_LightTube_Stbd")):
        _add("light_tube", tag, location=(side * 0.760, -0.250, +0.762), rotation_deg=rot_light, scale=(1.32, 1.0, 1.0), is_ceiling=True)

    for side, tag in ((-1, "CEIL_GrabRail_Port"), (+1, "CEIL_GrabRail_Stbd")):
        _add("rail_long", tag, location=(side * 0.635, -0.260, +0.772), rotation_deg=(0.0, 0.0, 0.0), scale=(1.0, 1.12, 1.0), is_ceiling=True)

    # 7. Aft Bulkhead FreeIva/EVA Hatch (Z=+0.02, H=1.00 m), Symmetrical Handrails (X=+/-0.44) & Stowed Props
    rot_aft_hatch = _align_euler_deg((0.0, 0.0, 1.0), (0.0, 1.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0))
    _add(
        "hatch_aft",
        "Aft_Hatch_EVA",
        location=(0.0, c.iva_aft_wall_y + 0.060, c.aft_hatch_z_center),
        rotation_deg=rot_aft_hatch,
        scale=(1.72, 1.72, 1.0),
    )

    rot_rail_aft = _align_euler_deg((0.0, 0.0, -1.0), (0.0, 1.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0))
    for side, tag in ((-1, "Aft_GrabRail_Port"), (+1, "Aft_GrabRail_Stbd")):
        _add("rail_long", tag, location=(side * 0.440, c.iva_aft_wall_y + 0.030, +0.020), rotation_deg=rot_rail_aft, scale=(1.0, 0.96, 1.0))

    for side, tag in ((-1, "Side_GrabRail_Port"), (+1, "Side_GrabRail_Stbd")):
        rot_rs = _align_euler_deg((0.0, 0.0, -1.0), (0.0, 1.0, 0.0), (-side, 0.0, 0.0), (0.0, 1.0, 0.0))
        _add("rail_short", tag, location=(side * 1.080, +0.020, +0.180), rotation_deg=rot_rs, scale=(1.12, 1.30, 1.12))

    # Port Aft Jamb Fire Extinguisher & First-Aid Bag (cleanly outboard of Port handrail at X=-0.44!)
    rot_fext = _align_euler_deg((1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0))
    _add("fire_ext", "Aft_FireExtinguisher", location=(-0.635, c.iva_aft_wall_y + 0.030, -0.155), rotation_deg=rot_fext, scale=(1.02, 1.02, 1.02))

    rot_bag = _align_euler_deg((0.0, 0.0, 1.0), (0.0, 1.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0))
    _add("cargo_firstaid", "Aft_Cargo_FirstAid", location=(-0.640, c.iva_aft_wall_y + 0.092, +0.215), rotation_deg=rot_bag, scale=(1.08, 1.08, 1.08))

    # Stowed Science Cases cleanly on -0.660 stepped bench beneath side consoles
    rot_case = _align_euler_deg((0.0, 1.0, 0.0), (0.0, 0.0, 1.0), (-0.88, -0.47, 0.0), (0.0, 0.0, 1.0))
    _add("sample_case", "Stbd_SampleCase", location=(+0.780, +0.440, p.iva_bench_floor_z + 0.092), rotation_deg=rot_case, scale=(0.94, 0.94, 0.94))

    rot_spec = _align_euler_deg((0.0, 1.0, 0.0), (0.0, 0.0, 1.0), (+0.88, -0.47, 0.0), (0.0, 0.0, 1.0))
    _add("specimen_box", "Port_SpecimenBox", location=(-0.785, +0.440, p.iva_bench_floor_z + 0.090), rotation_deg=rot_spec, scale=(0.78, 0.78, 0.78))

    return records


# ---------------------------------------------------------------------------
# Toggleable 3-Kerbal Scale Reference Mannequins (+51 cm Headroom!)
# ---------------------------------------------------------------------------


def _add_kerbal_mannequin(
    bm: bmesh.types.BMesh,
    seat_pos: tuple[float, float, float],
    yaw_deg: float,
    *,
    mat_skin: int,
    mat_suit: int,
    mat_orange: int,
    mat_eye: int,
    mat_dark: int,
) -> None:
    """Build one seated KSP Kerbal mannequin aligned to MK3_PARAMS eye heights (zero backrest clip)."""
    rot_z = Matrix.Rotation(math.radians(yaw_deg), 4, "Z")
    xf = Matrix.Translation(Vector(seat_pos)) @ rot_z

    def _p(loc: tuple[float, float, float]) -> tuple[float, float, float]:
        v = xf @ Vector(loc)
        return (v.x, v.y, v.z)

    add_box(bm, (0.280, 0.210, 0.128), center=_p((0.0, +0.015, +0.078)), rot_mat=rot_z, bevel=0.032, mat_idx=mat_suit)
    rot_torso = rot_z @ Matrix.Rotation(math.radians(-5.0), 4, "X")
    add_box(bm, (0.300, 0.192, 0.275), center=_p((0.0, +0.015, +0.268)), rot_mat=rot_torso, bevel=0.042, mat_idx=mat_suit)
    add_box(bm, (0.310, 0.152, 0.052), center=_p((0.0, +0.010, +0.382)), rot_mat=rot_torso, bevel=0.018, mat_idx=mat_orange)
    add_cyl(bm, 0.086, 0.082, 0.030, center=_p((0.0, +0.024, +0.418)), segments=16, rot_mat=rot_z, mat_idx=mat_dark)
    for sx in (-0.074, +0.074):
        add_box(bm, (0.025, 0.014, 0.255), center=_p((sx, +0.110, +0.278)), rot_mat=rot_torso, mat_idx=mat_dark)

    for sx in (-0.092, +0.092):
        add_box(bm, (0.104, 0.260, 0.096), center=_p((sx, +0.182, +0.086)), rot_mat=rot_z, bevel=0.024, mat_idx=mat_suit)
        add_box(bm, (0.094, 0.100, 0.235), center=_p((sx, +0.290, -0.052)), rot_mat=rot_z, bevel=0.020, mat_idx=mat_suit)
        add_box(bm, (0.100, 0.142, 0.064), center=_p((sx, +0.315, -0.178)), rot_mat=rot_z, bevel=0.016, mat_idx=mat_dark)
        add_box(bm, (0.080, 0.230, 0.080), center=_p((sx * 2.10, +0.122, +0.258)), rot_mat=rot_z @ Matrix.Rotation(math.radians(-10.0), 4, "X"), bevel=0.022, mat_idx=mat_suit)
        add_box(bm, (0.062, 0.070, 0.062), center=_p((sx * 2.10, +0.248, +0.228)), rot_mat=rot_z, bevel=0.018, mat_idx=mat_skin)

    # Head centered at Z=+0.560 matching exact MK3_PARAMS eye_z = seat_z + 0.560 (head top +0.715)!
    head_prof = [
        (0.004, -0.118),
        (0.094, -0.112),
        (0.130, -0.072),
        (0.136, +0.028),
        (0.126, +0.102),
        (0.080, +0.142),
        (0.004, +0.152),
    ]
    add_lathe(bm, head_prof, segments=22, center=_p((0.0, +0.045, +0.560)), rot_mat=rot_z, mat_idx=mat_skin, cap_bottom=True, cap_top=True)
    for ex in (-0.048, +0.048):
        res = bmesh.ops.create_icosphere(bm, subdivisions=2, radius=0.029, matrix=Matrix.Translation(Vector(_p((ex, +0.166, +0.572)))))
        set_faces_mat(list({f for v in res["verts"] for f in v.link_faces}), mat_eye)
        res_p = bmesh.ops.create_icosphere(bm, subdivisions=1, radius=0.012, matrix=Matrix.Translation(Vector(_p((ex, +0.192, +0.572)))))
        set_faces_mat(list({f for v in res_p["verts"] for f in v.link_faces}), mat_dark)
    add_box(bm, (0.200, 0.162, 0.034), center=_p((0.0, +0.020, +0.700)), rot_mat=rot_z, bevel=0.014, mat_idx=mat_dark)


# ---------------------------------------------------------------------------
# Public Zone 5 Entrypoint
# ---------------------------------------------------------------------------


def build_iva_cabin(
    p: Mk3LanderParams,
    c: ZoneContracts,
    mats: dict[str, bpy.types.Material],
    colls: dict[str, bpy.types.Collection],
) -> dict[str, object]:
    """Build Squat 1.96 m Unified 3-Seat IVA Cabin, Ceiling Arch, 40 Real Props, 8 Eggs & Crew Ref."""
    coll_iva = colls["IVA_Unified"]
    coll_props = colls.get("IVA_Props", coll_iva)
    coll_kerbals = colls["IVA_Kerbals"]

    mat_keys = [
        "iva_quilt",        # 0
        "iva_console",      # 1
        "iva_floor",        # 2
        "gunmetal",         # 3
        "gunmetal_dark",    # 4
        "alu_satin",        # 5
        "alu_bright",       # 6
        "chrome",           # 7
        "braided_steel",    # 8
        "graphite",         # 9
        "rubber_seal",      # 10
        "caution_yellow",   # 11
        "copper_gold",      # 12
        "white_hull",       # 13
        "window_glass",     # 14
        "clear_glass",      # 15
        "clear_acrylic",    # 16
        "led_warm",         # 17
        "led_amber",        # 18
        "led_green",        # 19
        "iva_mfd_green",    # 20
        "iva_mfd_cyan",     # 21
        "code_red",         # 22
        "code_blue",        # 23
        "code_green",       # 24
        "iva_suit_orange",  # 25
        "duna_soil",        # 26
        "sticky_yellow",    # 27
        "sticky_blue",      # 28
        "sticky_pink",      # 29
        "masking_tape",     # 30
        "duct_tape",        # 31
        "polaroid_frame",   # 32
        "polaroid_blue",    # 33
        "polaroid_mint",    # 34
    ]
    # Append Phase 2 bespoke decal materials when available
    for dkey in (
        "decal_snacks_header",
        "decal_soil_gauge",
        "decal_sticky_1",
        "decal_sticky_2",
        "decal_sticky_3",
        "decal_mechjeb_plate",
        "decal_mechjeb_tape",
        "decal_mechjeb_switch",
        "decal_duna_jar_label",
        "decal_polaroid_1",
        "decal_polaroid_2",
        "decal_polaroid_3",
        "decal_capcom_mug",
        "decal_comms_checklist",
    ):
        if dkey in mats:
            mat_keys.append(dkey)
    mi = {k: idx for idx, k in enumerate(mat_keys)}
    mi["floor"] = mi["iva_floor"]
    mat_list = [mats[k] for k in mat_keys]

    bm_cabin = bmesh.new()
    _build_cabin_structure_and_consoles(bm_cabin, p, c, mi)
    _build_port_eva_suit_locker(bm_cabin, c, mi)
    _build_starboard_utility_wall(bm_cabin, c, mi)
    obj_cabin = finalize_mesh("IVA_CabinShell", bm_cabin, coll_iva, mat_list, split_angle_deg=34.0)

    bm_ceil = bmesh.new()
    _build_ceiling_arch(bm_ceil, p, c, mi)
    obj_ceiling = finalize_mesh("IVA_CeilingArch", bm_ceil, coll_iva, mat_list, split_angle_deg=34.0)

    bm_eggs = bmesh.new()
    _build_easter_eggs(bm_eggs, c, mi)
    obj_eggs = finalize_mesh("IVA_EasterEggs", bm_eggs, coll_iva, mat_list, split_angle_deg=36.0)

    prop_records = _place_real_ksp_props(p, c, coll_props, obj_ceiling)

    bm_k = bmesh.new()
    for pos, yaw_deg in (
        (p.pilot_seat_pos, 0.0),
        (p.scientist_seat_pos, p.scientist_yaw_deg),
        (p.engineer_seat_pos, p.engineer_yaw_deg),
    ):
        _add_kerbal_mannequin(
            bm_k,
            pos,
            yaw_deg,
            mat_skin=0,
            mat_suit=1,
            mat_orange=2,
            mat_eye=3,
            mat_dark=4,
        )
    obj_kerbals = finalize_mesh(
        "IVA_KerbalCrewRef",
        bm_k,
        coll_kerbals,
        [mats["kerbal_skin"], mats["kerbal_suit"], mats["iva_suit_orange"], mats["white_hull"], mats["gunmetal_dark"]],
        split_angle_deg=38.0,
    )

    return {
        "cabin": obj_cabin,
        "ceiling": obj_ceiling,
        "eggs": obj_eggs,
        "kerbals": obj_kerbals,
        "prop_records": prop_records,
    }
