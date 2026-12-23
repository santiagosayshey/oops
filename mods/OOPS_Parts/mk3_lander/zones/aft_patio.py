"""Zone 3 Builder — Aft EVA/FreeIva Hatch, Lander Thermal Alcove & Fold-Out Patio.

Adapted to the Pure 3.75 m Squat Flat-Top Mk3 Lander Can (1.960 m H, Z in [-0.980, +0.980]):
  1. ``Core_AftHatch`` (``coll_core``): Rounded-rect oblong pressure hatch at ``Y = -1.670 m``
     (``0.840 x 1.000 m``, ``R = 175 mm``) with ~33-deg beveled dark-gunmetal outer frame,
     continuous recessed EPDM gasket, stepped ReStock-White door leaf with a real 24 mm circular
     latch recess, single centered upper 6-bolt viewport, 4-spoked machined steel rotary wheel +
     radial crank lever, twin left cast barrel hinges (25%/75% H), right jamb latch-dog housing,
     and crisp 45-deg yellow/black caution-stripe bands. Strictly ``Y <= c.aft_hatch_max_inward_y``.
  2. ``Lander_AftAlcoveLower`` (``Z <= +0.360``) & ``Lander_AftAlcoveUpper`` (``Z = +0.360..+0.560``)
     (``coll_lander``): Beveled dark-gunmetal alcove jamb cheeks bridging +-152 deg on R=1.875 m
     flush to the hatch frame, curved upper soffit + recessed warm EVA light, clean lower sill
     apron, twin 30 mm safety-yellow knurled grab rails at ``X = +-0.585 m`` (cleanly split at
     ``Z = +0.360`` for section-plan purity), twin upper jamb fork clevises at
     ``(+-0.495, -1.670, -0.145)``, double-shear cast threshold hinge knuckles at
     ``(+-0.320, -1.705, -0.525)``, and 2 grooved aluminum recessed ladder rungs at
     ``Z = -0.775, -0.655 m`` (``Y = -1.705 m``) terminating at bolted mounting feet flush
     on top of ``Z = -0.835 m`` (cleanly above the ``Z = -0.840 m`` base collar shelf).
  3. ``Lander_EVAPorchPivot``, ``Lander_EVAPorch``, & ``porch_stays`` (``coll_lander``):
     Animated 0..90 deg fold-out grated titanium patio (``0.900 x 0.405 x 0.036 m``) stowing
     vertically to ``Z >= -0.950 m`` (+30+ mm clear of base) and deploying level at ``Z = -0.489 m``
     (clear below hatch sill), with rounded-corner welded channel perimeter frame, yellow/black
     caution outer bumper, compact front tubular EVA grab-loop, 11 longitudinal titanium load
     bars x 14 sawtooth serrated Duna boot-scraper crossbars with subtle recessed trough ochre
     patina, mating threshold hinge tongues, side outrigger clevises, and twin 2-body telescoping
     stays (``0.440 / 0.425 m``, 0.0000 mm pin drift).
"""

from __future__ import annotations

import math
from typing import Sequence

import bmesh  # type: ignore[import-not-found]
import bpy  # type: ignore[import-not-found]
from mathutils import Matrix, Quaternion, Vector  # type: ignore[import-not-found]

from mods.OOPS_Parts.mk3_lander.kinematics import (
    Mk3LanderParams,
    basis_to_quaternion,
    solve_porch_stay,
)
from mods.OOPS_Parts.mk3_lander.zones._common import (
    add_bent_tube,
    add_box,
    add_cyl,
    add_decal_quad,
    add_hollow_ring,
    add_lathe,
    add_prism_quad,
    add_rounded_rect_frame,
    add_rounded_rect_plate,
    add_thick_quad_bridge,
    add_tube_segment,
    finalize_mesh,
    rounded_rect_loop_2d,
    set_faces_mat,
)
from mods.OOPS_Parts.mk3_lander.zones.contracts import ZoneContracts


# ---------------------------------------------------------------------------
# Private High-Detail BMesh Geometry Helpers
# ---------------------------------------------------------------------------


def _clip_poly_halfplane(
    poly: list[tuple[float, float]],
    a: float,
    b: float,
    c: float,
) -> list[tuple[float, float]]:
    """Clip 2D polygon to half-plane ``a*x + b*y <= c`` (Sutherland-Hodgman)."""
    if not poly:
        return []
    out: list[tuple[float, float]] = []
    n = len(poly)
    for i in range(n):
        p0 = poly[i]
        p1 = poly[(i + 1) % n]
        d0 = a * p0[0] + b * p0[1] - c
        d1 = a * p1[0] + b * p1[1] - c
        in0 = d0 <= 1e-9
        in1 = d1 <= 1e-9
        if in0:
            out.append(p0)
        if in0 != in1:
            t = d0 / (d0 - d1)
            out.append((p0[0] + t * (p1[0] - p0[0]), p0[1] + t * (p1[1] - p0[1])))
    return out


def _add_extruded_poly_local(
    bm: bmesh.types.BMesh,
    pts_xy: Sequence[tuple[float, float]],
    z0: float,
    z1: float,
    xf: Matrix,
    *,
    mat_idx: int = 0,
) -> None:
    """Extrude a convex 2D polygon in local XY from ``z0`` to ``z1`` transformed by ``xf``."""
    if len(pts_xy) < 3:
        return
    vb = [bm.verts.new(xf @ Vector((x, y, z0))) for x, y in pts_xy]
    vt = [bm.verts.new(xf @ Vector((x, y, z1))) for x, y in pts_xy]
    created: list[bmesh.types.BMFace] = []
    n = len(pts_xy)
    try:
        created.append(bm.faces.new(list(reversed(vb))))
        created.append(bm.faces.new(list(vt)))
    except ValueError:
        pass
    for i in range(n):
        j = (i + 1) % n
        try:
            created.append(bm.faces.new([vb[i], vb[j], vt[j], vt[i]]))
        except ValueError:
            pass
    bmesh.ops.recalc_face_normals(bm, faces=created)
    set_faces_mat(created, mat_idx)


def _add_caution_stripe_band(
    bm: bmesh.types.BMesh,
    width: float,
    height: float,
    depth: float,
    center: tuple[float, float, float],
    rot_mat: Matrix,
    *,
    stripe_pitch: float = 0.026,
    border: float = 0.0035,
    mat_yellow: int,
    mat_black: int,
    mat_frame: int,
) -> None:
    """Create a framed horizontal band of crisp 45-deg yellow/black diagonal caution chevrons.

    Local frame: ``X`` = width, ``Y`` = height, ``+Z`` = outward proud direction.
    """
    xf = Matrix.Translation(Vector(center)) @ rot_mat

    add_box(
        bm,
        (width + 2.0 * border, height + 2.0 * border, depth * 0.65),
        center=center,
        rot_mat=rot_mat,
        bevel=0.0015,
        bevel_segments=1,
        mat_idx=mat_frame,
    )

    hw = 0.5 * width
    hh = 0.5 * height
    rect = [(-hw, -hh), (+hw, -hh), (+hw, +hh), (-hw, +hh)]

    u_span = hw + hh + stripe_pitch
    n_start = int(math.floor(-u_span / stripe_pitch))
    n_end = int(math.ceil(u_span / stripe_pitch))
    z_base = 0.25 * depth
    z_top = 0.50 * depth

    for k in range(n_start, n_end):
        u0 = k * stripe_pitch
        u1 = (k + 1) * stripe_pitch
        poly = _clip_poly_halfplane(rect, -1.0, +1.0, -u0)
        poly = _clip_poly_halfplane(poly, +1.0, -1.0, +u1)
        if len(poly) >= 3:
            clean: list[tuple[float, float]] = []
            for pt in poly:
                if not clean or math.hypot(pt[0] - clean[-1][0], pt[1] - clean[-1][1]) > 1e-5:
                    clean.append(pt)
            if len(clean) >= 3 and math.hypot(clean[0][0] - clean[-1][0], clean[0][1] - clean[-1][1]) <= 1e-5:
                clean.pop()
            if len(clean) >= 3:
                is_yellow = (k % 2) == 0
                _add_extruded_poly_local(
                    bm,
                    clean,
                    z_base,
                    z_top + (0.0005 if is_yellow else 0.0),
                    xf,
                    mat_idx=mat_yellow if is_yellow else mat_black,
                )


def _add_rounded_plate_with_circular_hole(
    bm: bmesh.types.BMesh,
    width: float,
    height: float,
    thickness: float,
    corner_r: float,
    *,
    hole_y_offset: float,
    hole_r: float,
    center: tuple[float, float, float],
    rot_mat: Matrix,
    corner_segs: int = 8,
    chamfer: float = 0.006,
    mat_idx: int = 0,
) -> None:
    """Watertight chamfered rounded-rect door panel with a real circular cutout hole for the latch dish."""
    xf = Matrix.Translation(Vector(center)) @ rot_mat
    outer = rounded_rect_loop_2d(width, height, corner_r, corner_segs=corner_segs)
    chamf = rounded_rect_loop_2d(
        width - 2.0 * chamfer,
        height - 2.0 * chamfer,
        max(1e-3, corner_r - chamfer),
        corner_segs=corner_segs,
    )
    hole = []
    for ox, oy in outer:
        ang = math.atan2(oy - hole_y_offset, ox)
        hole.append((hole_r * math.cos(ang), hole_y_offset + hole_r * math.sin(ang)))

    hz = 0.5 * thickness
    n = len(outer)
    v_ob = [bm.verts.new(xf @ Vector((x, y, -hz))) for x, y in outer]
    v_om = [bm.verts.new(xf @ Vector((x, y, hz - chamfer))) for x, y in outer]
    v_ot = [bm.verts.new(xf @ Vector((x, y, hz))) for x, y in chamf]
    v_ht = [bm.verts.new(xf @ Vector((x, y, hz))) for x, y in hole]
    v_hb = [bm.verts.new(xf @ Vector((x, y, -hz))) for x, y in hole]

    created: list[bmesh.types.BMFace] = []
    for i in range(n):
        j = (i + 1) % n
        for vs in (
            [v_ob[i], v_ob[j], v_om[j], v_om[i]],
            [v_om[i], v_om[j], v_ot[j], v_ot[i]],
            [v_ot[i], v_ot[j], v_ht[j], v_ht[i]],
            [v_ht[i], v_ht[j], v_hb[j], v_hb[i]],
            [v_hb[i], v_hb[j], v_ob[j], v_ob[i]],
        ):
            try:
                created.append(bm.faces.new(vs))
            except ValueError:
                pass
    bmesh.ops.recalc_face_normals(bm, faces=created)
    set_faces_mat(created, mat_idx)


def _add_heim_rod_end(
    bm: bmesh.types.BMesh,
    *,
    eye_r_out: float,
    eye_r_in: float,
    eye_thick: float,
    shank_z1: float,
    shank_r: float,
    nut_r: float,
    mat_eye: int,
    mat_ball: int,
    mat_nut: int,
) -> None:
    """Build a machined Heim spherical rod-end at origin (bore along local Y = World X, shank +Z)."""
    rx90 = Matrix.Rotation(math.radians(90.0), 4, "X")
    add_hollow_ring(
        bm,
        eye_r_in + 0.0018,
        eye_r_out,
        -0.5 * eye_thick,
        +0.5 * eye_thick,
        segments=20,
        rot_mat=rx90,
        mat_idx=mat_eye,
    )
    add_hollow_ring(
        bm,
        eye_r_in,
        eye_r_in + 0.0024,
        -0.5 * (eye_thick + 0.002),
        +0.5 * (eye_thick + 0.002),
        segments=18,
        rot_mat=rx90,
        mat_idx=mat_ball,
    )
    z_neck0 = eye_r_out - 0.003
    if shank_z1 > z_neck0 + 0.002:
        add_cyl(
            bm,
            shank_r * 1.10,
            shank_r,
            shank_z1 - z_neck0,
            center=(0.0, 0.0, 0.5 * (z_neck0 + shank_z1)),
            segments=12,
            mat_idx=mat_eye,
        )
        add_cyl(
            bm,
            nut_r,
            nut_r,
            0.010,
            center=(0.0, 0.0, shank_z1 - 0.005),
            segments=6,
            mat_idx=mat_nut,
        )


def _porch_frame_loop_2d(
    half_x: float,
    depth: float,
    r_front: float,
    r_rear: float,
    *,
    front_segs: int = 6,
    rear_segs: int = 3,
    inset: float = 0.0,
) -> list[tuple[float, float]]:
    """Return CCW 2D ``(lx, lz)`` perimeter loop for the fold-out EVA patio."""
    hx = max(0.02, half_x - inset)
    z_rear = -inset
    z_front = -(depth - inset)
    rf = max(0.006, min(r_front - inset, hx - 0.005, 0.45 * (z_rear - z_front)))
    rr = max(0.004, min(r_rear - inset, hx - 0.005, 0.25 * (z_rear - z_front)))

    arcs = (
        (+hx - rr, z_rear - rr, 0.0, 0.5 * math.pi, rear_segs, rr),
        (-hx + rr, z_rear - rr, 0.5 * math.pi, math.pi, rear_segs, rr),
        (-hx + rf, z_front + rf, math.pi, 1.5 * math.pi, front_segs, rf),
        (+hx - rf, z_front + rf, 1.5 * math.pi, 2.0 * math.pi, front_segs, rf),
    )
    pts: list[tuple[float, float]] = []
    for cx, cz, a0, a1, segs, rad in arcs:
        for k in range(segs + 1):
            a = a0 + (a1 - a0) * k / float(segs)
            pts.append((cx + rad * math.cos(a), cz + rad * math.sin(a)))
    return pts


def _add_porch_perimeter_frame(
    bm: bmesh.types.BMesh,
    width_x: float,
    depth: float,
    thickness: float,
    *,
    frame_w: float = 0.034,
    r_front: float = 0.072,
    r_rear: float = 0.020,
    mat_channel: int,
    mat_top_bevel: int,
) -> None:
    """Build welded rounded-corner box-channel perimeter frame for ``Lander_EVAPorch``.

    Local ``ly = 0`` is underside when deployed; ``ly = -thickness`` is TOP walking surface.
    """
    hx = 0.5 * width_x
    out_2d = _porch_frame_loop_2d(hx, depth, r_front, r_rear, inset=0.0)
    top_out_2d = _porch_frame_loop_2d(hx, depth, r_front, r_rear, inset=0.005)
    in_2d = _porch_frame_loop_2d(hx, depth, r_front, r_rear, inset=frame_w)
    n = len(out_2d)

    y_bot = 0.0
    y_ch = -(thickness - 0.005)
    y_top = -thickness

    v_ob = [bm.verts.new(Vector((x, y_bot, z))) for x, z in out_2d]
    v_oc = [bm.verts.new(Vector((x, y_ch, z))) for x, z in out_2d]
    v_ot = [bm.verts.new(Vector((x, y_top, z))) for x, z in top_out_2d]
    v_it = [bm.verts.new(Vector((x, y_top, z))) for x, z in in_2d]
    v_ib = [bm.verts.new(Vector((x, y_bot, z))) for x, z in in_2d]

    chan_faces: list[bmesh.types.BMFace] = []
    top_faces: list[bmesh.types.BMFace] = []

    for i in range(n):
        j = (i + 1) % n
        for vs in (
            [v_ob[i], v_ob[j], v_oc[j], v_oc[i]],
            [v_it[i], v_it[j], v_ib[j], v_ib[i]],
            [v_ib[i], v_ib[j], v_ob[j], v_ob[i]],
        ):
            try:
                chan_faces.append(bm.faces.new(vs))
            except ValueError:
                pass
        for vs in (
            [v_oc[i], v_oc[j], v_ot[j], v_ot[i]],
            [v_ot[i], v_ot[j], v_it[j], v_it[i]],
        ):
            try:
                top_faces.append(bm.faces.new(vs))
            except ValueError:
                pass

    all_faces = chan_faces + top_faces
    bmesh.ops.recalc_face_normals(bm, faces=all_faces)
    set_faces_mat(chan_faces, mat_channel)
    set_faces_mat(top_faces, mat_top_bevel)


def _porch_inner_half_x_at_z(lz: float, half_x_in: float, depth: float, frame_w: float, r_front: float) -> float:
    """Analytical inner clear half-width at ``lz`` respecting the rounded front corners."""
    r_in = max(0.008, r_front - frame_w)
    z_arc_start = -(depth - frame_w - r_in)
    if lz >= z_arc_start:
        return half_x_in
    dz = z_arc_start - lz
    if dz >= r_in:
        return max(0.0, half_x_in - r_in)
    return (half_x_in - r_in) + math.sqrt(max(0.0, r_in * r_in - dz * dz))


def _porch_inner_min_z_at_x(lx: float, half_x_in: float, depth: float, frame_w: float, r_front: float) -> float:
    """Analytical inner front-most ``lz`` at ``lx`` respecting the rounded front corners."""
    r_in = max(0.008, r_front - frame_w)
    ax = abs(lx)
    x_arc_start = half_x_in - r_in
    z_front_in = -(depth - frame_w)
    if ax <= x_arc_start:
        return z_front_in
    dx = ax - x_arc_start
    if dx >= r_in:
        return z_front_in + r_in
    return (z_front_in + r_in) - math.sqrt(max(0.0, r_in * r_in - dx * dx))


def _add_serrated_boot_scraper_bar(
    bm: bmesh.types.BMesh,
    half_span_x: float,
    lz: float,
    *,
    y_bot: float = -0.016,
    y_valley: float = -0.0285,
    y_peak: float = -0.0364,
    bar_thick_z: float = 0.0046,
    tooth_pitch: float = 0.023,
    phase_offset: float = 0.0,
    mat_spine: int,
    mat_teeth: int,
) -> None:
    """Build one welded sawtooth-profiled Duna boot-scraper crossbar across ``[-half_span_x, +half_span_x]``."""
    if half_span_x < 0.02:
        return
    add_box(
        bm,
        (2.0 * half_span_x, y_bot - y_valley, bar_thick_z),
        center=(0.0, 0.5 * (y_bot + y_valley), lz),
        mat_idx=mat_spine,
    )

    hz = 0.46 * bar_thick_z
    x_lim = half_span_x - 0.004
    x_start = -x_lim + phase_offset
    k_count = max(1, int((2.0 * x_lim) / tooth_pitch))
    tooth_faces: list[bmesh.types.BMFace] = []

    for k in range(k_count + 1):
        xc = x_start + k * tooth_pitch
        x0 = max(-x_lim, xc - 0.42 * tooth_pitch)
        x1 = min(+x_lim, xc + 0.42 * tooth_pitch)
        if (x1 - x0) < 0.006:
            continue
        xp0 = max(x0 + 0.001, min(x1 - 0.001, xc - 0.10 * tooth_pitch))
        xp1 = max(xp0 + 0.0008, min(x1 - 0.0005, xc + 0.10 * tooth_pitch))

        prof = [
            (x0, y_valley),
            (x1, y_valley),
            (xp1, y_peak),
            (xp0, y_peak),
        ]
        vf = [bm.verts.new(Vector((px, py, lz - hz))) for px, py in prof]
        vb = [bm.verts.new(Vector((px, py, lz + hz))) for px, py in prof]
        for vs in (
            [vf[0], vf[1], vf[2], vf[3]],
            [vb[3], vb[2], vb[1], vb[0]],
            [vf[1], vb[1], vb[2], vf[2]],
            [vf[2], vb[2], vb[3], vf[3]],
            [vf[3], vb[3], vb[0], vf[0]],
            [vf[0], vb[0], vb[1], vf[1]],
        ):
            try:
                tooth_faces.append(bm.faces.new(vs))
            except ValueError:
                pass

    bmesh.ops.recalc_face_normals(bm, faces=tooth_faces)
    set_faces_mat(tooth_faces, mat_teeth)


# ---------------------------------------------------------------------------
# Sub-Assembly 1: Shared Aft Recessed Oblong EVA / FreeIva Pressure Hatch
# ---------------------------------------------------------------------------


def _build_core_aft_hatch(
    p: Mk3LanderParams,
    c: ZoneContracts,
    mats: dict[str, bpy.types.Material],
    coll_core: bpy.types.Collection,
) -> bpy.types.Object:
    """Build ``Core_AftHatch`` strictly at ``Y <= c.aft_hatch_max_inward_y (-1.625 m)``."""
    hatch_mats = [
        mats["white_hull"],      # 0: Outer stepped door shell
        mats["white_panel_alt"], # 1: Stepped inner door leaf panel
        mats["gunmetal"],        # 2: Beveled pressure frame, viewport bezel, cast brackets
        mats["gunmetal_dark"],   # 3: Deep dish well, backing seal, latch housing, shadow trim
        mats["rubber_seal"],     # 4: Continuous perimeter EPDM gasket & viewport seal
        mats["alu_satin"],       # 5: Machined wheel spokes, bolts, flange hardware
        mats["alu_bright"],      # 6: Wheel rim, crank lever, viewport bolts
        mats["titanium"],        # 7: Cast hinge barrels, latch striker bolt
        mats["chrome"],          # 8: Hinge pins & center lock cap
        mats["caution_yellow"],  # 9: Caution-stripe chevrons & lock indicator tab
        mats["graphite"],        # 10: Caution-stripe black chevrons
        mats["window_glass"],    # 11: Recessed warm-backlit rounded-rect viewport glass
    ]
    eva_decal_idx: int | None = None
    if "decal_eva_placard" in mats:
        eva_decal_idx = len(hatch_mats)
        hatch_mats.append(mats["decal_eva_placard"])

    bm = bmesh.new()
    hy = c.aft_bulkhead_y          # -1.670 m
    hz = c.aft_hatch_z_center      # +0.020 m
    hw = c.aft_hatch_w             # 0.840 m
    hh = c.aft_hatch_h             # 1.000 m
    hr = c.aft_hatch_corner_r      # 0.175 m

    # Local +X = World +X (width), Local +Y = World +Z (height), Local +Z = World -Y (outward aft)
    rot_aft = Matrix.Rotation(math.radians(90.0), 4, "X")

    # 1. Outer Bulkhead Mounting Flange & Solid Backing Seal (inward max Y = -1.636 <= -1.625!)
    #    Width 0.956 m (+-0.478) seals flush into Lander alcove cheeks (+-0.475); height 1.046 m
    #    (Z in [-0.503, +0.543]) clears lower threshold hinge knuckles (-0.505) & upper soffit (+0.560).
    add_rounded_rect_frame(
        bm,
        outer_w=0.956,
        outer_h=1.046,
        inner_w=0.808,
        inner_h=0.968,
        depth=0.044,
        outer_r=0.196,
        inner_r=0.160,
        center=(0.0, hy + 0.012, hz),  # spans Y in [-1.680, -1.636]
        rot_mat=rot_aft,
        corner_segs=6,
        front_bevel_inset=0.008,
        mat_idx=2,
    )
    add_rounded_rect_plate(
        bm,
        width=0.822,
        height=0.982,
        thickness=0.018,
        corner_r=0.165,
        center=(0.0, hy + 0.025, hz),  # spans Y in [-1.654, -1.636] (zero IVA light leak)
        rot_mat=rot_aft,
        corner_segs=6,
        mat_idx=3,
    )
    flange_bolts = rounded_rect_loop_2d(0.902, 1.018, 0.184, corner_segs=3)
    for bx, bz_loc in flange_bolts:
        add_cyl(
            bm,
            0.0076,
            0.0070,
            0.010,
            center=(bx, hy - 0.012, hz + bz_loc),
            segments=6,
            rot_mat=rot_aft,
            mat_idx=5,
        )

    # 2. Primary Rounded-Rect Oblong Outer Pressure Frame (0.840 W x 1.000 H, R=0.175, ~33-deg beveled reveal)
    add_rounded_rect_frame(
        bm,
        outer_w=hw,
        outer_h=hh,
        inner_w=0.748,
        inner_h=0.908,
        depth=0.034,
        outer_r=hr,
        inner_r=0.129,
        center=(0.0, hy - 0.015, hz),  # spans Y in [-1.702, -1.668]
        rot_mat=rot_aft,
        corner_segs=7,
        front_bevel_inset=0.022,
        mat_idx=2,
    )
    add_rounded_rect_frame(
        bm,
        outer_w=0.754,
        outer_h=0.914,
        inner_w=0.730,
        inner_h=0.890,
        depth=0.022,
        outer_r=0.131,
        inner_r=0.120,
        center=(0.0, hy - 0.008, hz),  # spans Y in [-1.689, -1.667]
        rot_mat=rot_aft,
        corner_segs=7,
        mat_idx=3,
    )

    # 3. Continuous Recessed Black EPDM Perimeter Gasket
    add_rounded_rect_frame(
        bm,
        outer_w=0.746,
        outer_h=0.906,
        inner_w=0.714,
        inner_h=0.874,
        depth=0.026,
        outer_r=0.128,
        inner_r=0.112,
        center=(0.0, hy - 0.011, hz),  # spans Y in [-1.694, -1.668]
        rot_mat=rot_aft,
        corner_segs=7,
        front_bevel_inset=0.004,
        mat_idx=4,
    )

    # 4. Stepped ReStock-White Rounded-Rect Door Leaf + Real 24 mm Deep Circular Dish Cutout
    add_rounded_rect_plate(
        bm,
        width=0.714,
        height=0.874,
        thickness=0.028,
        corner_r=0.112,
        center=(0.0, hy + 0.002, hz),  # spans Y in [-1.682, -1.654]
        rot_mat=rot_aft,
        corner_segs=7,
        chamfer=0.009,
        mat_idx=0,
    )
    wh_z_loc = -0.045
    wh_z = hz + wh_z_loc  # -0.025 m
    _add_rounded_plate_with_circular_hole(
        bm,
        width=0.604,
        height=0.764,
        thickness=0.024,
        corner_r=0.082,
        hole_y_offset=wh_z_loc,
        hole_r=0.120,
        center=(0.0, hy - 0.023, hz),  # spans Y in [-1.705, -1.681], true 24 mm deep latch dish!
        rot_mat=rot_aft,
        corner_segs=8,
        chamfer=0.006,
        mat_idx=1,
    )
    # Flush perimeter fastener dimples on stepped outer white lip
    dimple_pts = (
        (-0.312, hz + 0.285), (+0.312, hz + 0.285),
        (-0.312, hz + 0.095), (+0.312, hz + 0.095),
        (-0.312, hz - 0.115), (+0.312, hz - 0.115),
        (-0.312, hz - 0.295), (+0.312, hz - 0.295),
        (-0.140, hz + 0.398), (+0.140, hz + 0.398),
        (-0.140, hz - 0.398), (+0.140, hz - 0.398),
    )
    for dx, dz in dimple_pts:
        add_cyl(bm, 0.0070, 0.0060, 0.006, center=(dx, hy - 0.015, dz), segments=6, rot_mat=rot_aft, mat_idx=2)

    # Lower recessed instruction placard bezel below lower caution band
    add_rounded_rect_frame(
        bm,
        outer_w=0.228,
        outer_h=0.076,
        inner_w=0.206,
        inner_h=0.056,
        depth=0.008,
        outer_r=0.014,
        inner_r=0.009,
        center=(0.0, hy - 0.036, hz - 0.305),
        rot_mat=rot_aft,
        corner_segs=4,
        front_bevel_inset=0.0025,
        mat_idx=5,
    )
    add_box(bm, (0.208, 0.005, 0.058), center=(0.0, hy - 0.035, hz - 0.305), mat_idx=3)
    if eva_decal_idx is not None:
        add_decal_quad(bm, 0.200, 0.050, center=(0.0, hy - 0.0382, hz - 0.305), rot_mat=rot_aft, mat_idx=eva_decal_idx)
    for sx in (-0.104, +0.104):
        for sz in (-0.028, +0.028):
            add_cyl(bm, 0.0038, 0.0038, 0.006, center=(sx, hy - 0.039, hz - 0.305 + sz), segments=6, rot_mat=rot_aft, mat_idx=6)

    # 5. Single Centered Upper Dark-Bezeled Rounded-Rect Viewport (6-Bolt Bezel + Warm Glass)
    vp_z = hz + 0.242  # +0.262 m
    add_rounded_rect_frame(
        bm,
        outer_w=0.270,
        outer_h=0.152,
        inner_w=0.204,
        inner_h=0.090,
        depth=0.026,
        outer_r=0.048,
        inner_r=0.026,
        center=(0.0, hy - 0.046, vp_z),  # spans Y in [-1.729, -1.703]
        rot_mat=rot_aft,
        corner_segs=6,
        front_bevel_inset=0.009,
        mat_idx=2,
    )
    add_rounded_rect_frame(
        bm,
        outer_w=0.208,
        outer_h=0.094,
        inner_w=0.192,
        inner_h=0.078,
        depth=0.013,
        outer_r=0.028,
        inner_r=0.022,
        center=(0.0, hy - 0.043, vp_z),
        rot_mat=rot_aft,
        corner_segs=6,
        mat_idx=4,
    )
    # Shadow cavity back + recessed warm-backlit glass pane
    add_rounded_rect_plate(
        bm,
        width=0.198,
        height=0.084,
        thickness=0.004,
        corner_r=0.023,
        center=(0.0, hy - 0.037, vp_z),
        rot_mat=rot_aft,
        corner_segs=6,
        mat_idx=3,
    )
    add_rounded_rect_plate(
        bm,
        width=0.194,
        height=0.080,
        thickness=0.006,
        corner_r=0.022,
        center=(0.0, hy - 0.041, vp_z),
        rot_mat=rot_aft,
        corner_segs=6,
        mat_idx=11,
    )
    for bx in (-0.088, 0.0, +0.088):
        for bz_off in (-0.060, +0.060):
            add_cyl(
                bm,
                0.0062,
                0.0056,
                0.008,
                center=(bx, hy - 0.059, vp_z + bz_off),
                segments=6,
                rot_mat=rot_aft,
                mat_idx=6,
            )

    # 6. Deep Circular Recessed Latch Dish + 4-Spoked Machined Steel Rotary Wheel + Radial Crank Lever
    dish_y_face = hy - 0.035  # -1.705 m (door leaf outer face)
    collar_prof = [
        (0.138, -0.002),
        (0.130, +0.014),
        (0.116, +0.014),
        (0.111, +0.004),
    ]
    add_lathe(bm, collar_prof, segments=36, center=(0.0, dish_y_face, wh_z), rot_mat=rot_aft, mat_idx=2)
    bowl_prof = [
        (0.116, +0.004),
        (0.102, -0.020),
        (0.010, -0.022),
    ]
    add_lathe(bm, bowl_prof, segments=36, center=(0.0, dish_y_face, wh_z), rot_mat=rot_aft, mat_idx=3, cap_top=True)
    add_hollow_ring(
        bm, 0.054, 0.078, -0.022, -0.017, segments=32, rot_mat=rot_aft, offset=(0.0, dish_y_face, wh_z), mat_idx=2
    )
    add_hollow_ring(
        bm, 0.118, 0.128, 0.013, 0.0165, segments=36, rot_mat=rot_aft, offset=(0.0, dish_y_face, wh_z), mat_idx=5
    )
    for k in range(8):
        ang = math.radians(22.5 + 45.0 * k)
        add_cyl(
            bm,
            0.0048,
            0.0046,
            0.006,
            center=(0.123 * math.cos(ang), dish_y_face - 0.017, wh_z + 0.123 * math.sin(ang)),
            segments=6,
            rot_mat=rot_aft,
            mat_idx=6,
        )

    # Central spindle, hub & chrome lock nut
    add_cyl(bm, 0.022, 0.020, 0.042, center=(0.0, dish_y_face - 0.001, wh_z), segments=20, rot_mat=rot_aft, mat_idx=7)
    add_cyl(bm, 0.040, 0.034, 0.020, center=(0.0, dish_y_face - 0.015, wh_z), segments=24, rot_mat=rot_aft, mat_idx=5)
    add_cyl(bm, 0.018, 0.016, 0.011, center=(0.0, dish_y_face - 0.027, wh_z), segments=6, rot_mat=rot_aft, mat_idx=8)

    # Machined steel rotary wheel rim (torus via closed lathe)
    r_wheel = 0.090
    r_tube = 0.0105
    rim_prof = [
        (r_wheel + r_tube * math.cos(2.0 * math.pi * i / 12.0), r_tube * 0.92 * math.sin(2.0 * math.pi * i / 12.0))
        for i in range(12)
    ]
    add_lathe(
        bm,
        rim_prof,
        segments=36,
        center=(0.0, dish_y_face - 0.015, wh_z),
        rot_mat=rot_aft,
        mat_idx=6,
        closed_profile=True,
    )
    for k in range(4):
        ang = math.radians(90.0 * k)
        ca, sa = math.cos(ang), math.sin(ang)
        p_in = (0.030 * ca, dish_y_face - 0.013, wh_z + 0.030 * sa)
        p_out = ((r_wheel - 0.004) * ca, dish_y_face - 0.015, wh_z + (r_wheel - 0.004) * sa)
        add_tube_segment(bm, p_in, p_out, 0.0078, segments=12, mat_idx=5)
        add_cyl(
            bm,
            0.010,
            0.010,
            0.012,
            center=(0.078 * ca, dish_y_face - 0.015, wh_z + 0.078 * sa),
            segments=10,
            rot_mat=Matrix.Rotation(math.radians(90.0), 4, "Y") @ Matrix.Rotation(-ang, 4, "X"),
            mat_idx=7,
        )

    # Radial crank lever arm (+10 deg) + knurled grip handle
    crank_ang = math.radians(10.0)
    cc, cs = math.cos(crank_ang), math.sin(crank_ang)
    lever_pts = [
        (0.028 * cc, dish_y_face - 0.022, wh_z + 0.028 * cs),
        (0.104 * cc, dish_y_face - 0.030, wh_z + 0.104 * cs),
        (0.142 * cc, dish_y_face - 0.034, wh_z + 0.142 * cs),
    ]
    add_bent_tube(bm, lever_pts, 0.0088, segments=12, mat_idx=6)
    grip_x = 0.142 * cc
    grip_z = wh_z + 0.142 * cs
    add_cyl(bm, 0.012, 0.011, 0.040, center=(grip_x, dish_y_face - 0.050, grip_z), segments=16, rot_mat=rot_aft, mat_idx=3)
    for g_off in (-0.038, -0.045, -0.052, -0.059):
        add_cyl(bm, 0.0135, 0.0135, 0.0034, center=(grip_x, dish_y_face + g_off, grip_z), segments=16, rot_mat=rot_aft, mat_idx=6)
    add_cyl(bm, 0.010, 0.0075, 0.006, center=(grip_x, dish_y_face - 0.071, grip_z), segments=14, rot_mat=rot_aft, mat_idx=8)

    # 7. Crisp Horizontal Yellow/Black Caution-Stripe Bands (Above & Below Latch Dish)
    for z_band in (hz + 0.122, hz - 0.214):
        _add_caution_stripe_band(
            bm,
            width=0.310,
            height=0.034,
            depth=0.007,
            center=(0.0, hy - 0.036, z_band),
            rot_mat=rot_aft,
            stripe_pitch=0.026,
            border=0.0035,
            mat_yellow=9,
            mat_black=10,
            mat_frame=2,
        )

    # 8. Twin Heavy Cast Barrel Hinges on Left Jamb (-X) at 25% & 75% H (strictly X >= -0.422, +73 mm clear of stay)
    z_hinge_25 = (hz - 0.5 * hh) + 0.25 * hh  # -0.230 m
    z_hinge_75 = (hz - 0.5 * hh) + 0.75 * hh  # +0.270 m
    hx_bar = -0.402
    hy_bar = hy - 0.048  # -1.718 m
    for zh in (z_hinge_25, z_hinge_75):
        add_box(bm, (0.050, 0.032, 0.124), center=(hx_bar - 0.002, hy - 0.023, zh), bevel=0.004, mat_idx=3)
        for zb in (zh - 0.042, zh + 0.042):
            add_cyl(bm, 0.0065, 0.0060, 0.008, center=(hx_bar - 0.015, hy - 0.040, zb), segments=6, rot_mat=rot_aft, mat_idx=5)
        for ze in (zh - 0.043, zh + 0.043):
            add_box(bm, (0.034, 0.034, 0.025), center=(hx_bar, hy - 0.034, ze), bevel=0.004, mat_idx=3)
            add_cyl(bm, 0.0185, 0.0185, 0.025, center=(hx_bar, hy_bar, ze), segments=16, mat_idx=3)
        add_cyl(bm, 0.0195, 0.0195, 0.058, center=(hx_bar, hy_bar, zh), segments=18, mat_idx=7)
        add_box(bm, (0.092, 0.020, 0.050), center=(hx_bar + 0.044, hy - 0.038, zh), bevel=0.004, mat_idx=2)
        for xb in (hx_bar + 0.058, hx_bar + 0.078):
            add_cyl(bm, 0.0060, 0.0056, 0.008, center=(xb, hy - 0.049, zh), segments=6, rot_mat=rot_aft, mat_idx=5)
        add_cyl(bm, 0.0092, 0.0092, 0.132, center=(hx_bar, hy_bar, zh), segments=14, mat_idx=8)
        for zcap in (zh - 0.068, zh + 0.068):
            add_cyl(bm, 0.012, 0.010, 0.007, center=(hx_bar, hy_bar, zcap), segments=6, mat_idx=7)

    # 9. Right Jamb Latch Dog Housing & Striker Clamps (+X, strictly X <= +0.432, +63 mm clear of stay)
    add_box(bm, (0.060, 0.044, 0.130), center=(+0.402, hy - 0.028, wh_z), bevel=0.005, mat_idx=3)
    add_box(bm, (0.072, 0.020, 0.058), center=(+0.374, hy - 0.042, wh_z), bevel=0.004, mat_idx=2)
    add_box(bm, (0.044, 0.016, 0.028), center=(+0.352, hy - 0.048, wh_z), bevel=0.003, mat_idx=7)
    add_box(bm, (0.020, 0.011, 0.022), center=(+0.406, hy - 0.051, wh_z + 0.038), bevel=0.002, mat_idx=9)
    for zb in (wh_z - 0.046, wh_z + 0.046):
        add_cyl(bm, 0.0062, 0.0058, 0.008, center=(+0.412, hy - 0.051, zb), segments=6, rot_mat=rot_aft, mat_idx=5)

    for zs in (z_hinge_25, z_hinge_75):
        add_box(bm, (0.052, 0.034, 0.078), center=(+0.398, hy - 0.023, zs), bevel=0.004, mat_idx=3)
        add_box(bm, (0.060, 0.017, 0.038), center=(+0.370, hy - 0.038, zs), bevel=0.004, mat_idx=2)
        for zb in (zs - 0.023, zs + 0.023):
            add_cyl(bm, 0.0054, 0.0050, 0.007, center=(+0.408, hy - 0.043, zb), segments=6, rot_mat=rot_aft, mat_idx=5)

    return finalize_mesh("Core_AftHatch", bm, coll_core, hatch_mats)


# ---------------------------------------------------------------------------
# Sub-Assembly 2: Lander Aft Thermal Alcove (Lower <= +0.360 & Upper +0.360..+0.560)
# ---------------------------------------------------------------------------


def _build_lander_aft_alcove(
    p: Mk3LanderParams,
    c: ZoneContracts,
    mats: dict[str, bpy.types.Material],
    coll_lander: bpy.types.Collection,
) -> tuple[bpy.types.Object, bpy.types.Object]:
    """Build ``Lander_AftAlcoveLower`` (Z <= +0.360) and ``Lander_AftAlcoveUpper`` (+0.360..+0.560)."""
    alcove_mats = [
        mats["gunmetal"],        # 0: Beveled alcove jamb cheeks, sill apron, ceiling soffit
        mats["gunmetal_dark"],   # 1: Recessed cheek pockets, seam channels, backing trim
        mats["alu_satin"],       # 2: Grooved ladder rungs, threshold scuff strip, hex bolts
        mats["alu_bright"],      # 3: Rung anti-slip ribs & bright hardware
        mats["titanium"],        # 4: Jamb clevises, hinge knuckle forks, stanchion collars
        mats["chrome"],          # 5: Clevis pins & threshold hinge pins
        mats["caution_yellow"],  # 6: Vertical knurled grab rails & ladder side rails
        mats["led_warm"],        # 7: Overhead alcove EVA porch work-light strip
    ]

    bm_low = bmesh.new()
    bm_up = bmesh.new()

    R = p.lander_radius             # 1.875 m
    hy = c.aft_bulkhead_y           # -1.670 m
    z_bot = c.z_base_flange_top     # -0.865 m
    z_cut = c.z_section_cut         # +0.360 m
    z_top_alc = +0.560

    az_edge = math.radians(c.aft_alcove_az_range[0])  # 152.0 deg
    px_out = (R - 0.002) * math.sin(az_edge)          # 0.8793 m (2 mm safety margin inside R=1.875)
    py_out = (R - 0.002) * math.cos(az_edge)          # -1.6538 m
    px_in = 0.475
    py_in = hy                                        # -1.670 m

    def _cheek_y(ax: float) -> float:
        t = max(0.0, min(1.0, (ax - px_in) / (px_out - px_in)))
        return py_in + t * (py_out - py_in)

    # 1. Beveled Dark-Gunmetal Alcove Jamb Cheeks (Lower [-0.865, +0.360] & Upper [+0.360, +0.560])
    #    Inward thickness 22 mm keeps max inward Y <= -1.630 <= -1.625 m!
    cheek_thick = 0.022
    for side in (-1, +1):
        p_o0 = (side * px_out, py_out, z_bot)
        p_os = (side * px_out, py_out, z_cut)
        p_o1 = (side * px_out, py_out, z_top_alc)
        p_i0 = (side * px_in, py_in, z_bot)
        p_is = (side * px_in, py_in, z_cut)
        p_i1 = (side * px_in, py_in, z_top_alc)

        if side > 0:
            add_thick_quad_bridge(bm_low, p_i0, p_o0, p_os, p_is, cheek_thick, inward_dir=(0.0, +1.0, 0.0), mat_idx=0)
            add_thick_quad_bridge(bm_up, p_is, p_os, p_o1, p_i1, cheek_thick, inward_dir=(0.0, +1.0, 0.0), mat_idx=0)
        else:
            add_thick_quad_bridge(bm_low, p_o0, p_i0, p_is, p_os, cheek_thick, inward_dir=(0.0, +1.0, 0.0), mat_idx=0)
            add_thick_quad_bridge(bm_up, p_os, p_is, p_i1, p_o1, cheek_thick, inward_dir=(0.0, +1.0, 0.0), mat_idx=0)

        # Outer chamfered vertical thermal trim rib along +-152 deg pillar seam (R <= 1.872 m, Y <= -1.630 m)
        az_s = math.radians(side * 152.3)
        rib_r = R - 0.017
        rx_rib = rib_r * math.sin(az_s)
        ry_rib = rib_r * math.cos(az_s)
        rot_rib = Matrix.Rotation(-az_s, 4, "Z")
        add_box(bm_low, (0.030, 0.020, z_cut - z_bot), center=(rx_rib, ry_rib, 0.5 * (z_bot + z_cut)), rot_mat=rot_rib, bevel=0.0035, mat_idx=1)
        add_box(bm_up, (0.030, 0.020, z_top_alc - z_cut), center=(rx_rib, ry_rib, 0.5 * (z_cut + z_top_alc)), rot_mat=rot_rib, bevel=0.0035, mat_idx=1)

        # Architectural recessed stiffener channel & horizontal cheek gusset ribs
        cx_mid = side * 0.728
        cy_mid = _cheek_y(0.728)
        add_box(bm_low, (0.125, 0.011, 0.780), center=(cx_mid, cy_mid - 0.004, -0.060), bevel=0.003, mat_idx=1)
        for zg in (-0.420, -0.040, +0.320):
            add_box(bm_low, (0.160, 0.016, 0.020), center=(cx_mid, cy_mid - 0.007, zg), bevel=0.003, mat_idx=0)

    # 2. Watertight Corner Spandrel Backing behind Rounded Hatch Corners (Y in [-1.668, -1.642] <= -1.625)
    add_box(bm_low, (0.970, 0.026, z_cut - (-0.505)), center=(0.0, hy + 0.015, 0.5 * (-0.505 + z_cut)), mat_idx=1)
    add_box(bm_up, (0.970, 0.026, z_top_alc - z_cut), center=(0.0, hy + 0.015, 0.5 * (z_cut + z_top_alc)), mat_idx=1)

    # 3. Curved Upper Alcove Ceiling Soffit & Overhead EVA Work Light (Lander_AftAlcoveUpper)
    n_arc = 14
    az0, az1 = c.aft_alcove_az_range
    z_sof0, z_sof1 = +0.532, z_top_alc
    for i in range(n_arc):
        t0 = i / float(n_arc)
        t1 = (i + 1) / float(n_arc)
        a0 = math.radians(az0 + t0 * (az1 - az0))
        a1 = math.radians(az0 + t1 * (az1 - az0))
        x0_o, y0_o = (R - 0.003) * math.sin(a0), (R - 0.003) * math.cos(a0)
        x1_o, y1_o = (R - 0.003) * math.sin(a1), (R - 0.003) * math.cos(a1)
        x0_i = max(-px_out, min(+px_out, x0_o))
        x1_i = max(-px_out, min(+px_out, x1_o))
        y0_i = _cheek_y(abs(x0_i)) if abs(x0_i) > px_in else py_in
        y1_i = _cheek_y(abs(x1_i)) if abs(x1_i) > px_in else py_in
        add_prism_quad(
            bm_up,
            ((x0_i, y0_i, z_sof1), (x1_i, y1_i, z_sof1), (x1_o, y1_o, z_sof1), (x0_o, y0_o, z_sof1)),
            (0.0, 0.0, 1.0),
            z_sof1 - z_sof0,
            mat_idx=0,
        )

    add_box(bm_up, (0.440, 0.072, 0.020), center=(0.0, -1.735, z_sof0 - 0.008), bevel=0.004, mat_idx=1)
    add_box(bm_up, (0.380, 0.040, 0.011), center=(0.0, -1.735, z_sof0 - 0.015), mat_idx=7)

    # 4. Clean Dark-Gunmetal Lower Sill Apron (Z = -0.865..-0.495, Y in [-1.672, -1.638] <= -1.625)
    apron_top = -0.495
    apron_h = apron_top - z_bot  # 0.370 m
    add_box(bm_low, (0.980, 0.034, apron_h), center=(0.0, -1.655, 0.5 * (z_bot + apron_top)), mat_idx=0)
    add_box(bm_low, (0.490, 0.007, 0.310), center=(0.0, -1.673, -0.715), bevel=0.002, mat_idx=1)
    # Machined aluminum threshold scuff strip right below EVA hatch sill (Z = -0.506..-0.494)
    add_box(bm_low, (0.820, 0.024, 0.012), center=(0.0, -1.677, -0.500), bevel=0.0025, mat_idx=2)
    for k in range(11):
        add_box(bm_low, (0.040, 0.012, 0.003), center=(-0.330 + k * 0.066, -1.681, -0.493), mat_idx=1)

    # 5. Twin Safety-Yellow Knurled Tubular Grab Rails (30 mm OD, X = +-0.585, Z = -0.400..+0.420)
    #    Cleanly split right at z_cut = +0.360 so Lower <= +0.360 and Upper >= +0.360!
    rot_aft = Matrix.Rotation(math.radians(90.0), 4, "X")
    gx_abs = c.aft_grab_bar_x  # 0.585 m
    gy_wall = _cheek_y(gx_abs)  # -1.6656 m
    gy_rail = -1.738            # 72 mm standoff; R_outer = hypot(0.604, 1.757) = 1.858 <= 1.875!
    z_g0, z_g1 = -0.400, +0.420
    r_grab = 0.015              # 30 mm OD

    for side in (-1, +1):
        gx = side * gx_abs
        # Lower portion (Z in [-0.400, +0.360]) in bm_low
        low_pts = [
            (gx, gy_wall, z_g0),
            (gx, gy_rail + 0.018, z_g0),
            (gx, gy_rail, z_g0 + 0.018),
            (gx, gy_rail, z_cut),
        ]
        add_bent_tube(bm_low, low_pts, r_grab, segments=16, mat_idx=6)
        # Upper portion (Z in [+0.360, +0.420]) in bm_up
        up_pts = [
            (gx, gy_rail, z_cut),
            (gx, gy_rail, z_g1 - 0.018),
            (gx, gy_rail + 0.018, z_g1),
            (gx, gy_wall, z_g1),
        ]
        add_bent_tube(bm_up, up_pts, r_grab, segments=16, mat_idx=6)

        # Raised knurling grip collar rings along vertical grip section (respecting z_cut = +0.360!)
        for idx_k in range(12):
            zk = -0.320 + idx_k * 0.060
            target_bm = bm_low if zk < z_cut - 0.010 else bm_up
            if idx_k in (0, 11):
                add_cyl(target_bm, r_grab + 0.0032, r_grab + 0.0032, 0.014, center=(gx, gy_rail, zk), segments=16, mat_idx=4)
            else:
                add_cyl(target_bm, r_grab + 0.0022, r_grab + 0.0022, 0.0085, center=(gx, gy_rail, zk), segments=16, mat_idx=6)
                if zk + 0.012 < z_cut - 0.004 or zk > z_cut + 0.004:
                    add_cyl(target_bm, r_grab + 0.0011, r_grab + 0.0011, 0.0038, center=(gx, gy_rail, zk + 0.012), segments=16, mat_idx=1)

        # Bolted machined gunmetal stanchion collars (lower in bm_low, upper in bm_up)
        for zg, target_bm in ((z_g0, bm_low), (z_g1, bm_up)):
            add_box(target_bm, (0.064, 0.017, 0.068), center=(gx, gy_wall - 0.008, zg), bevel=0.0035, mat_idx=0)
            add_cyl(target_bm, 0.024, 0.021, 0.024, center=(gx, gy_wall - 0.021, zg), segments=16, rot_mat=rot_aft, mat_idx=4)
            for dz_b in (-0.023, +0.023):
                add_cyl(target_bm, 0.0060, 0.0056, 0.008, center=(gx, gy_wall - 0.017, zg + dz_b), segments=6, rot_mat=rot_aft, mat_idx=2)

    # 6. Twin Upper Jamb Clevis Brackets at (+-0.495, -1.670, -0.145)
    ry90 = Matrix.Rotation(math.radians(90.0), 4, "Y")
    for side in (-1, +1):
        cx = side * p.porch_stay_x  # +-0.495 m
        cy = p.porch_stay_jamb_y    # -1.670 m
        cz = p.porch_stay_jamb_z    # -0.145 m
        add_box(bm_low, (0.062, 0.015, 0.092), center=(cx, cy + 0.004, cz), bevel=0.0035, mat_idx=0)
        for sx_b in (-0.020, +0.020):
            for sz_b in (-0.032, +0.032):
                add_cyl(bm_low, 0.0048, 0.0045, 0.007, center=(cx + sx_b, cy - 0.005, cz + sz_b), segments=6, rot_mat=rot_aft, mat_idx=2)
        for ear_dx in (-0.0125, +0.0125):
            add_box(bm_low, (0.0085, 0.030, 0.040), center=(cx + ear_dx, cy - 0.008, cz), bevel=0.002, mat_idx=4)
            add_cyl(bm_low, 0.0165, 0.0165, 0.0085, center=(cx + ear_dx, cy, cz), segments=16, rot_mat=ry90, mat_idx=4)
        add_cyl(bm_low, 0.0070, 0.0070, 0.041, center=(cx, cy, cz), segments=14, rot_mat=ry90, mat_idx=5)
        for cap_dx in (-0.0215, +0.0215):
            add_cyl(bm_low, 0.0095, 0.0086, 0.0055, center=(cx + cap_dx, cy, cz), segments=6, rot_mat=ry90, mat_idx=0)

    # 7. Twin Heavy Cast Lower Threshold Hinge Knuckles at (+-0.320, -1.705, -0.525) (20%/80% width)
    for side in (-1, +1):
        kx = side * 0.320
        ky = p.porch_hinge_y  # -1.705 m
        kz = p.porch_hinge_z  # -0.525 m
        add_box(bm_low, (0.108, 0.034, 0.074), center=(kx, -1.681, kz - 0.008), bevel=0.004, mat_idx=0)
        for sx_b in (-0.038, +0.038):
            for sz_b in (-0.024, +0.022):
                add_cyl(bm_low, 0.0058, 0.0054, 0.007, center=(kx + sx_b, -1.699, kz - 0.008 + sz_b), segments=6, rot_mat=rot_aft, mat_idx=2)
        for fork_dx in (-0.033, +0.033):
            add_box(bm_low, (0.018, 0.042, 0.040), center=(kx + fork_dx, -1.691, kz), bevel=0.0035, mat_idx=4)
            add_cyl(bm_low, 0.020, 0.020, 0.018, center=(kx + fork_dx, ky, kz), segments=18, rot_mat=ry90, mat_idx=4)
        add_cyl(bm_low, 0.009, 0.009, 0.098, center=(kx, ky, kz), segments=14, rot_mat=ry90, mat_idx=5)
        for cap_dx in (-0.050, +0.050):
            add_cyl(bm_low, 0.012, 0.011, 0.0065, center=(kx + cap_dx, ky, kz), segments=6, rot_mat=ry90, mat_idx=0)

    # 8. Recessed Lower Tubular Ladder (2 grooved aluminum rungs at Z = -0.775, -0.655, Y = -1.705)
    #    Stiles terminate cleanly at bolted mounting feet resting flush ON TOP of Z = -0.835 m
    #    (above Zone 1's Z = -0.840 m base collar shelf), tucked strictly inside R <= 1.815 m!
    lad_y = -1.705
    lad_hx = 0.215
    z_foot_base = -0.835
    rung_zs = (-0.775, -0.655)

    for zr in rung_zs:
        add_tube_segment(bm_low, (-lad_hx, lad_y, zr), (+lad_hx, lad_y, zr), 0.0110, segments=14, mat_idx=2)
        for k in range(7):
            rx = -0.144 + k * 0.048
            add_cyl(bm_low, 0.0126, 0.0126, 0.009, center=(rx, lad_y, zr), segments=14, rot_mat=ry90, mat_idx=3)
            add_cyl(bm_low, 0.0116, 0.0116, 0.0045, center=(rx + 0.013, lad_y, zr), segments=14, rot_mat=ry90, mat_idx=1)

    for side in (-1, +1):
        sx = side * lad_hx
        # Vertical yellow stile rising cleanly from socket collar on mounting foot up to top wall bend
        side_pts = [
            (sx, lad_y, z_foot_base + 0.008),
            (sx, lad_y, -0.578),
            (sx, -1.672, -0.572),
        ]
        add_bent_tube(bm_low, side_pts, 0.0118, segments=12, mat_idx=6)

        # Bolted cast mounting foot resting flush ON TOP of Z = -0.835 m (strictly Z >= -0.835 m!)
        add_box(bm_low, (0.056, 0.058, 0.008), center=(sx, lad_y + 0.004, z_foot_base + 0.004), bevel=0.0015, mat_idx=0)
        add_cyl(bm_low, 0.0165, 0.0150, 0.016, center=(sx, lad_y, z_foot_base + 0.016), segments=16, mat_idx=4)
        for dx_b in (-0.019, +0.019):
            add_cyl(bm_low, 0.0048, 0.0044, 0.006, center=(sx + dx_b, lad_y + 0.010, z_foot_base + 0.011), segments=6, mat_idx=2)

        # Wall tie-back stanchions at both rung heights & top stile anchor
        for z_anch in (*rung_zs, -0.572):
            add_tube_segment(bm_low, (sx, -1.672, z_anch), (sx, lad_y, z_anch), 0.0096, segments=10, mat_idx=4)
            add_box(bm_low, (0.036, 0.009, 0.034), center=(sx, -1.674, z_anch), bevel=0.002, mat_idx=0)

    obj_low = finalize_mesh("Lander_AftAlcoveLower", bm_low, coll_lander, alcove_mats)
    obj_up = finalize_mesh("Lander_AftAlcoveUpper", bm_up, coll_lander, alcove_mats)
    return obj_low, obj_up


# ---------------------------------------------------------------------------
# Sub-Assembly 3: Animated Fold-Out Grated Titanium Patio & Twin Support Stays
# ---------------------------------------------------------------------------


def _build_porch_and_stays(
    p: Mk3LanderParams,
    mats: dict[str, bpy.types.Material],
    coll_lander: bpy.types.Collection,
) -> tuple[bpy.types.Object, bpy.types.Object, list[tuple[int, bpy.types.Object, bpy.types.Object]]]:
    """Build ``Lander_EVAPorchPivot``, ``Lander_EVAPorch``, and 2 detailed telescoping stays."""
    porch_mats = [
        mats["gunmetal"],        # 0: Welded channel perimeter frame, clevis baseplates, crossbar spines
        mats["gunmetal_dark"],   # 1: Underside gussets, caution frame trim
        mats["titanium"],        # 2: Top frame bevel, load bars, serrated teeth, hinge tongues, clevis forks
        mats["alu_satin"],       # 3: Front grab-loop tube & brushed hardware
        mats["alu_bright"],      # 4: Fastener bolts
        mats["chrome"],          # 5: Clevis pins
        mats["caution_yellow"],  # 6: Outer bumper caution chevrons & grab-loop sleeve
        mats["graphite"],        # 7: Outer bumper black chevrons
        mats["duna_soil"],       # 8: Subtle recessed trough ochre patina inside central boot-scraper
    ]

    porch_pivot = bpy.data.objects.new("Lander_EVAPorchPivot", None)
    porch_pivot.empty_display_type = "ARROWS"
    porch_pivot.empty_display_size = 0.14
    porch_pivot.location = Vector((0.0, p.porch_hinge_y, p.porch_hinge_z))
    porch_pivot.rotation_mode = "XYZ"
    coll_lander.objects.link(porch_pivot)

    bm = bmesh.new()
    w_x = p.porch_width_x      # 0.900 m
    hx = 0.5 * w_x             # 0.450 m
    depth = p.porch_depth      # 0.405 m
    thick = p.porch_thickness  # 0.036 m
    frame_w = 0.034
    r_front = 0.072
    r_rear = 0.020
    hx_in = hx - frame_w       # 0.416 m

    # 1. Welded 34 mm Channel Gunmetal Perimeter Frame with Smooth Rounded Outer Corners
    _add_porch_perimeter_frame(
        bm,
        width_x=w_x,
        depth=depth,
        thickness=thick,
        frame_w=frame_w,
        r_front=r_front,
        r_rear=r_rear,
        mat_channel=0,
        mat_top_bevel=2,
    )

    # Underside rear stiffener bar & corner gussets
    add_box(bm, (w_x - 0.10, 0.009, 0.028), center=(0.0, -0.006, -0.044), bevel=0.002, mat_idx=1)
    for side in (-1, +1):
        add_box(bm, (0.060, 0.007, 0.060), center=(side * (hx_in - 0.028), -0.005, -0.060), bevel=0.002, mat_idx=1)

    # 2. Yellow/Black Caution Outer Bumper Trim (Front Face + Upper Lip Highlight)
    rot_front_face = Matrix.Rotation(math.radians(180.0), 4, "X")
    _add_caution_stripe_band(
        bm,
        width=0.660,
        height=0.022,
        depth=0.006,
        center=(0.0, -0.5 * thick, -depth - 0.001),
        rot_mat=rot_front_face,
        stripe_pitch=0.028,
        border=0.0025,
        mat_yellow=6,
        mat_black=7,
        mat_frame=1,
    )
    rot_top_face = Matrix.Rotation(math.radians(90.0), 4, "X")
    _add_caution_stripe_band(
        bm,
        width=0.650,
        height=0.015,
        depth=0.0035,
        center=(0.0, -thick - 0.0005, -depth + 0.016),
        rot_mat=rot_top_face,
        stripe_pitch=0.028,
        border=0.0022,
        mat_yellow=6,
        mat_black=7,
        mat_frame=1,
    )

    # 3. Compact Centered Front Tubular EVA Grab-Loop (strictly stowed Z >= -0.949 >= -0.950 m!)
    gx_loop = 0.115
    z_loop_tip = -depth - 0.010  # -0.415 m; sleeve r=0.0088 -> Z_stowed = -0.525 - 0.4238 = -0.9488 >= -0.950 m!
    y_loop = -0.5 * thick
    loop_pts = [
        (-gx_loop, y_loop, -depth + 0.003),
        (-gx_loop, y_loop, z_loop_tip + 0.006),
        (-gx_loop + 0.008, y_loop, z_loop_tip),
        (+gx_loop - 0.008, y_loop, z_loop_tip),
        (+gx_loop, y_loop, z_loop_tip + 0.006),
        (+gx_loop, y_loop, -depth + 0.003),
    ]
    add_bent_tube(bm, loop_pts, 0.0065, segments=12, mat_idx=3)
    ry90 = Matrix.Rotation(math.radians(90.0), 4, "Y")
    add_cyl(bm, 0.0082, 0.0082, 0.116, center=(0.0, y_loop, z_loop_tip), segments=14, rot_mat=ry90, mat_idx=6)
    for k in range(5):
        add_cyl(bm, 0.0088, 0.0088, 0.0032, center=(-0.042 + k * 0.021, y_loop, z_loop_tip), segments=14, rot_mat=ry90, mat_idx=1)
    for sx in (-gx_loop, +gx_loop):
        add_cyl(bm, 0.012, 0.0105, 0.010, center=(sx, y_loop, -depth - 0.003), segments=12, mat_idx=2)

    # 4. Rich Infill Grating: 11 Longitudinal Load Bars x 14 Welded Serrated Duna Boot-Scraper Crossbars
    #    + subtle recessed trough ochre dust accents (toned down — never a solid bright orange band!)
    n_long = 11
    long_xs = [-0.360 + i * (0.720 / float(n_long - 1)) for i in range(n_long)]
    for lx in long_xs:
        z_rear_bar = -(frame_w - 0.002)
        z_front_bar = _porch_inner_min_z_at_x(lx, hx_in, depth, frame_w, r_front) - 0.002
        bar_len = z_rear_bar - z_front_bar
        if bar_len > 0.04:
            add_box(
                bm,
                (0.0070, 0.023, bar_len),
                center=(lx, -0.0185, 0.5 * (z_rear_bar + z_front_bar)),
                mat_idx=2,
            )

    n_cross = 14
    z_c0, z_c1 = -0.052, -0.354
    for idx_c in range(n_cross):
        lz = z_c0 + (z_c1 - z_c0) * idx_c / float(n_cross - 1)
        span_hx = _porch_inner_half_x_at_z(lz, hx_in, depth, frame_w, r_front) + 0.002
        _add_serrated_boot_scraper_bar(
            bm,
            span_hx,
            lz,
            y_bot=-0.016,
            y_valley=-0.0285,
            y_peak=-0.0364,
            bar_thick_z=0.0046,
            tooth_pitch=0.023,
            phase_offset=0.0115 if (idx_c % 2) else 0.0,
            mat_spine=0,   # dark gunmetal spine
            mat_teeth=2,   # dark machined titanium serrated teeth
        )

        # Subtle, recessed corner dust deposits tucked deep in central trough intersections
        if 4 <= idx_c <= 9:
            for b_idx, lx_d in enumerate(long_xs[3:-3]):
                # Sparse organic pocket distribution deep inside the grating troughs (ly = -0.020)
                if (idx_c + b_idx) % 2 == 0:
                    add_box(
                        bm,
                        (0.012, 0.0036, 0.0052),
                        center=(lx_d + (0.008 if (idx_c % 2) else -0.008), -0.0205, lz + 0.0042),
                        bevel=0.0010,
                        bevel_segments=1,
                        mat_idx=8,
                    )

    # 5. Mating Cast Threshold Hinge Tongues at X = +-0.320 m (concentric inside +-0.320 forks)
    for side in (-1, +1):
        kx = side * 0.320
        add_cyl(bm, 0.0195, 0.0195, 0.044, center=(kx, 0.0, 0.0), segments=18, rot_mat=ry90, mat_idx=2)
        add_box(bm, (0.044, 0.028, 0.036), center=(kx, -0.014, -0.016), bevel=0.0035, mat_idx=2)

    # 6. Side Outrigger Clevis Lugs at X = +-0.495 m (pin center EXACTLY at (side*0.495, -0.022, -0.305))
    for side in (-1, +1):
        pin_x = side * p.porch_stay_x       # +-0.495 m
        pin_y = -p.porch_stay_deck_offset   # -0.022 m
        pin_z = -p.porch_stay_deck_along    # -0.305 m
        rail_x = side * hx                  # +-0.450 m

        add_box(bm, (0.011, thick - 0.004, 0.092), center=(rail_x + side * 0.005, -0.5 * thick, pin_z), bevel=0.002, mat_idx=0)
        for sz_b in (-0.032, +0.032):
            add_cyl(bm, 0.0046, 0.0044, 0.006, center=(rail_x + side * 0.011, -0.5 * thick, pin_z + sz_b), segments=6, rot_mat=ry90, mat_idx=4)

        arm_mid_x = 0.5 * (rail_x + (pin_x - side * 0.011))
        arm_len = abs((pin_x - side * 0.011) - rail_x) + 0.007
        add_box(bm, (arm_len, 0.025, 0.042), center=(arm_mid_x, pin_y, pin_z), bevel=0.0035, mat_idx=2)

        for ear_dx in (-0.0115, +0.0115):
            add_box(bm, (0.0075, 0.029, 0.034), center=(pin_x + ear_dx, pin_y, pin_z), bevel=0.002, mat_idx=2)
            add_cyl(bm, 0.0155, 0.0155, 0.0075, center=(pin_x + ear_dx, pin_y, pin_z), segments=16, rot_mat=ry90, mat_idx=2)

        add_cyl(bm, 0.0068, 0.0068, 0.037, center=(pin_x, pin_y, pin_z), segments=14, rot_mat=ry90, mat_idx=5)
        for cap_dx in (-0.0195, +0.0195):
            add_cyl(bm, 0.0090, 0.0082, 0.005, center=(pin_x + cap_dx, pin_y, pin_z), segments=6, rot_mat=ry90, mat_idx=0)

    porch_obj = finalize_mesh("Lander_EVAPorch", bm, coll_lander, porch_mats)
    porch_obj.parent = porch_pivot

    # 7. Twin Detailed 2-Body Telescoping Side Support Struts (0.440 / 0.425 m, 0.0000 mm Pin Drift)
    strut_mats = [
        mats["titanium"],      # 0: Machined hydraulic cylinder barrel & jam nuts
        mats["chrome"],        # 1: Mirror-chrome telescoping piston rod
        mats["gunmetal"],      # 2: End cap, gland nut collar, Heim eye housing
        mats["alu_bright"],    # 3: Spherical bearing ball & rod shoulder
        mats["rubber_seal"],   # 4: Hydraulic wiper seal lip
    ]

    porch_stays: list[tuple[int, bpy.types.Object, bpy.types.Object]] = []
    b_len = p.porch_stay_barrel_len  # 0.440 m
    r_len = p.porch_stay_rod_len     # 0.425 m

    for side in (-1, +1):
        tag = "R" if side > 0 else "L"

        bm_bar = bmesh.new()
        _add_heim_rod_end(
            bm_bar,
            eye_r_out=0.0155,
            eye_r_in=0.0072,
            eye_thick=0.014,
            shank_z1=0.040,
            shank_r=0.0095,
            nut_r=0.0138,
            mat_eye=2,
            mat_ball=3,
            mat_nut=0,
        )
        add_cyl(bm_bar, 0.015, 0.018, 0.020, center=(0.0, 0.0, 0.050), segments=18, mat_idx=2)
        tube_len = b_len - 0.094
        add_cyl(bm_bar, 0.0165, 0.0165, tube_len, center=(0.0, 0.0, 0.060 + 0.5 * tube_len), segments=20, mat_idx=0)
        for frac in (0.28, 0.55, 0.80):
            add_cyl(bm_bar, 0.0180, 0.0180, 0.010, center=(0.0, 0.0, frac * b_len), segments=20, mat_idx=2)
        add_cyl(bm_bar, 0.0198, 0.0198, 0.020, center=(0.0, 0.0, b_len - 0.024), segments=6, mat_idx=2)
        add_cyl(bm_bar, 0.0175, 0.0150, 0.009, center=(0.0, 0.0, b_len - 0.0095), segments=18, mat_idx=3)
        add_cyl(bm_bar, 0.0142, 0.0132, 0.005, center=(0.0, 0.0, b_len - 0.0025), segments=18, mat_idx=4)

        pb_obj = finalize_mesh(f"Lander_PorchStayBarrel_{tag}", bm_bar, coll_lander, strut_mats)
        pb_obj.rotation_mode = "QUATERNION"

        bm_rod = bmesh.new()
        _add_heim_rod_end(
            bm_rod,
            eye_r_out=0.0145,
            eye_r_in=0.0070,
            eye_thick=0.013,
            shank_z1=0.034,
            shank_r=0.0090,
            nut_r=0.0128,
            mat_eye=2,
            mat_ball=3,
            mat_nut=0,
        )
        add_cyl(bm_rod, 0.0120, 0.0100, 0.010, center=(0.0, 0.0, 0.039), segments=16, mat_idx=3)
        add_cyl(bm_rod, 0.0096, 0.0096, r_len - 0.043, center=(0.0, 0.0, 0.043 + 0.5 * (r_len - 0.043)), segments=18, mat_idx=1)

        pr_obj = finalize_mesh(f"Lander_PorchStayRod_{tag}", bm_rod, coll_lander, strut_mats)
        pr_obj.rotation_mode = "QUATERNION"

        st0 = solve_porch_stay(0.0, side, p)
        pb_obj.location = Vector(st0.anchor_fixed)
        pb_obj.rotation_quaternion = Quaternion(basis_to_quaternion(st0.barrel_basis))
        pr_obj.location = Vector(st0.anchor_moving)
        pr_obj.rotation_quaternion = Quaternion(basis_to_quaternion(st0.rod_basis))

        porch_stays.append((side, pb_obj, pr_obj))

    return porch_pivot, porch_obj, porch_stays


# ---------------------------------------------------------------------------
# Public Zone 3 Entry Point
# ---------------------------------------------------------------------------


def build_aft_patio(
    p: Mk3LanderParams,
    c: ZoneContracts,
    mats: dict[str, bpy.types.Material],
    coll_core: bpy.types.Collection,
    coll_lander: bpy.types.Collection,
) -> dict[str, object]:
    """Build Zone 3 (Aft EVA/FreeIva Hatch, Lander Thermal Alcove & Fold-Out Patio)."""
    aft_hatch = _build_core_aft_hatch(p, c, mats, coll_core)
    alcove_lower, alcove_upper = _build_lander_aft_alcove(p, c, mats, coll_lander)
    porch_pivot, porch_mesh, porch_stays = _build_porch_and_stays(p, mats, coll_lander)

    return {
        "aft_hatch": aft_hatch,
        "alcove_lower": alcove_lower,
        "alcove_upper": alcove_upper,
        "porch_pivot": porch_pivot,
        "porch_mesh": porch_mesh,
        "porch_stays": porch_stays,
    }
