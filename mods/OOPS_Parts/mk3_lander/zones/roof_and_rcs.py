"""Zone 4 Blender 4.2.9 LTS builder for the Pure 3.75 m Squat Flat-Top Mk3 Lander Can (1.96 m H).

Builds 4 clean ReStock-density Lander/Core meshes adhering strictly to ``kinematics.py``
and ``zones/contracts.py`` (Z in [-0.980, +0.980 m], zero Rover hardware):
  - ``Core_TopHatchCollar`` (``Core_Shared``, Z = +0.830..+0.980 m): Stepped 2.50 m bolted
    docking collar (45 deg chamfer, 6 mm recessed bolt channel, 24 hex bolts, 45 deg seams)
    and flush circular FreeIva hatch (R = 0.48 m, 6-bolt viewport, spoked wheel, caution ring).
  - ``Lander_RoofDeck`` (``Variant_Lander``, Z = +0.860..+0.980 m): Crisp 35 deg upper crown
    bevel (R = 1.875 -> 1.795 m), broad clean ReStock-White annular utility roof deck with
    4 cardinal structural seam ribs, bolted satin-7075 perimeter rim, and 4 flush recessed
    tie-down eyelets.
  - ``Lander_ChinLEDsAndUmbilical`` (``Variant_Lander``): Twin compact flush chamfered chin
    LED floodlight bezels at +-22 deg, Z = -0.715 m (6x6 multi-cell LEDs + crisp 5x5 bright
    titanium wire stone-guards) and 4-port color-coded ground service umbilical bay at 138 deg,
    Z = -0.660 m (PWR red, MP blue, DATA amber, ECS green + 4 miniature bleed valves).
  - ``RCS_Lander_Quads`` (``Hardware_RCS_Lander``): 4 flush corner quad RCS thruster clusters
    at +-54/+-126 deg, Z = 0.000, R = 1.855 m (~1,400 faces/quad ReStock density): compact
    0.340 m rounded-rect dark-titanium bezel kissing R = 1.875 m hull with zero moat, clean
    3-step curved concave pyrolytic-graphite blast pocket (45 mm deep, R = 1.810..1.855 m),
    compact central titanium manifold boss, and 4 smooth 30 deg-splayed converging-diverging
    De Laval titanium bells (20 segs, blued thin exit lip, hollow dark throat, R_exit >= 1.880 m).
"""

from __future__ import annotations

import math
from typing import Sequence

import bmesh  # type: ignore[import-not-found]
import bpy  # type: ignore[import-not-found]
from mathutils import Matrix, Vector  # type: ignore[import-not-found]

from mods.OOPS_Parts.mk3_lander.kinematics import (
    MK3_PARAMS,
    Mk3LanderParams,
    rcs_lander_centers,
)
from mods.OOPS_Parts.mk3_lander.zones._common import (
    add_bolted_ring_fasteners,
    add_box,
    add_cyl,
    add_decal_quad,
    add_hollow_ring,
    add_rounded_rect_frame,
    add_rounded_rect_plate,
    add_tube_segment,
    finalize_mesh,
    rounded_rect_loop_2d,
)
from mods.OOPS_Parts.mk3_lander.zones.contracts import CONTRACTS, ZoneContracts


# ---------------------------------------------------------------------------
# Local Coordinate Basis & Precision BMesh Primitives
# ---------------------------------------------------------------------------


def _face_frame(outward_az_deg: float, pitch_deg: float = 0.0) -> Matrix:
    """Return right-handed 4x4 rotation basis ``(right, up, outward)`` at hull azimuth ``az``."""
    az = math.radians(outward_az_deg)
    ex = Vector((-math.cos(az), math.sin(az), 0.0))
    ey0 = Vector((0.0, 0.0, 1.0))
    ez0 = Vector((math.sin(az), math.cos(az), 0.0))

    pr = math.radians(pitch_deg)
    cp, sp = math.cos(pr), math.sin(pr)
    ez = ez0 * cp + ey0 * sp
    ey = -ez0 * sp + ey0 * cp

    return Matrix(
        (
            (ex.x, ey.x, ez.x, 0.0),
            (ex.y, ey.y, ez.y, 0.0),
            (ex.z, ey.z, ez.z, 0.0),
            (0.0, 0.0, 0.0, 1.0),
        )
    )


def _basis_from_z(z_dir: Vector, up_hint: Vector = Vector((0.0, 0.0, 1.0))) -> Matrix:
    """Build a right-handed 4x4 rotation matrix whose local ``+Z`` aligns with ``z_dir``."""
    ez = z_dir.normalized()
    ref = up_hint.normalized()
    if abs(ez.dot(ref)) > 0.96:
        ref = Vector((1.0, 0.0, 0.0)) if abs(ez.x) < 0.85 else Vector((0.0, 1.0, 0.0))
    ex = ref.cross(ez).normalized()
    ey = ez.cross(ex).normalized()
    return Matrix(
        (
            (ex.x, ey.x, ez.x, 0.0),
            (ex.y, ey.y, ez.y, 0.0),
            (ex.z, ey.z, ez.z, 0.0),
            (0.0, 0.0, 0.0, 1.0),
        )
    )


def _add_lathe_banded(
    bm: bmesh.types.BMesh,
    profile_rz_mat: Sequence[tuple[float, float, int]],
    *,
    segments: int = 20,
    center: tuple[float, float, float] = (0.0, 0.0, 0.0),
    rot_mat: Matrix | None = None,
    cap_bottom: bool = False,
    cap_top: bool = False,
    cap_bottom_mat: int | None = None,
    cap_top_mat: int | None = None,
    closed_profile: bool = False,
) -> None:
    """Revolve a ``(radius, z, mat_idx)`` profile into one watertight multi-material lathe shell."""
    xf = Matrix.Translation(Vector(center)) @ (rot_mat if rot_mat is not None else Matrix.Identity(4))
    rings: list[list[bmesh.types.BMVert]] = []
    band_mats: list[int] = []
    for r, z, m_idx in profile_rz_mat:
        rr = max(1e-5, r)
        ring = []
        for i in range(segments):
            ang = 2.0 * math.pi * i / float(segments)
            p = xf @ Vector((rr * math.cos(ang), rr * math.sin(ang), z))
            ring.append(bm.verts.new(p))
        rings.append(ring)
        band_mats.append(m_idx)

    created: list[bmesh.types.BMFace] = []
    n_r = len(rings)
    n_spans = n_r if closed_profile else n_r - 1
    for k in range(n_spans):
        r0 = rings[k]
        r1 = rings[(k + 1) % n_r]
        m_idx = band_mats[k]
        for i in range(segments):
            j = (i + 1) % segments
            try:
                f = bm.faces.new([r0[i], r0[j], r1[j], r1[i]])
                f.material_index = m_idx
                created.append(f)
            except ValueError:
                pass

    if cap_bottom and rings:
        try:
            f = bm.faces.new(list(reversed(rings[0])))
            f.material_index = cap_bottom_mat if cap_bottom_mat is not None else band_mats[0]
            created.append(f)
        except ValueError:
            pass
    if cap_top and rings:
        try:
            f = bm.faces.new(list(rings[-1]))
            f.material_index = cap_top_mat if cap_top_mat is not None else band_mats[-1]
            created.append(f)
        except ValueError:
            pass

    bmesh.ops.recalc_face_normals(bm, faces=created)


def _add_recessed_hex_bolt(
    bm: bmesh.types.BMesh,
    xf_panel: Matrix,
    rot_panel: Matrix,
    local_xyz: tuple[float, float, float],
    *,
    bolt_r: float = 0.0095,
    bolt_h: float = 0.0065,
    mat_bolt: int,
    mat_counterbore: int,
) -> None:
    """Place a crisp ReStock-density recessed hex fastener on a panel's ``+Z`` face."""
    lx, ly, lz = local_xyz
    p_w = xf_panel @ Vector((lx, ly, lz - 0.0012))
    add_cyl(bm, bolt_r * 1.45, bolt_r * 1.42, 0.0035, center=tuple(p_w), segments=10, rot_mat=rot_panel, mat_idx=mat_counterbore)
    p_b = xf_panel @ Vector((lx, ly, lz + 0.32 * bolt_h))
    add_cyl(bm, bolt_r, bolt_r * 0.90, bolt_h, center=tuple(p_b), segments=6, rot_mat=rot_panel, mat_idx=mat_bolt)


# ---------------------------------------------------------------------------
# 1. ReStock-Density Flush Corner Quad RCS Pods (~1,400 faces/quad)
# ---------------------------------------------------------------------------


def _add_delaval_nozzle_restock(
    bm: bmesh.types.BMesh,
    base_pt: Vector,
    dir_vec: Vector,
    *,
    segments: int = 20,
    mat_ti: int,
    mat_blued: int,
    mat_dark: int,
) -> None:
    """Build one clean ReStock-density converging-diverging De Laval bell (20 segs, hollow throat)."""
    rot = _basis_from_z(dir_vec)
    # Clean 11-ring watertight profile: chamber -> throat pinch -> smooth parabolic bell -> blued lip -> hollow bore
    profile: list[tuple[float, float, int]] = [
        (0.0145, 0.000, mat_ti),
        (0.0165, 0.009, mat_ti),
        (0.0110, 0.017, mat_ti),     # Clean De Laval throat pinch
        (0.0172, 0.032, mat_ti),
        (0.0220, 0.048, mat_ti),
        (0.0242, 0.060, mat_blued),  # Subtle heat-blued outer exit collar
        (0.0254, 0.074, mat_blued),  # Outer exit rim
        (0.0229, 0.074, mat_dark),   # Thin 2.5 mm machined exit lip
        (0.0188, 0.052, mat_dark),   # Deep dark hollow interior bore
        (0.0102, 0.024, mat_dark),   # Deep throat constriction
        (0.0086, 0.014, mat_dark),   # Combustion chamber floor
    ]
    _add_lathe_banded(
        bm,
        profile,
        segments=segments,
        center=(base_pt.x, base_pt.y, base_pt.z),
        rot_mat=rot,
        cap_bottom=True,
        cap_top=True,
        cap_bottom_mat=mat_ti,
        cap_top_mat=mat_dark,
    )


def _add_rcs_concave_pocket(
    bm: bmesh.types.BMesh,
    xf: Matrix,
    *,
    inner_w: float,
    inner_h: float,
    inner_r: float,
    dish_depth: float,
    z_rim: float,
    mat_bezel: int,
    mat_dark: int,
    mat_graphite: int,
) -> None:
    """Build a crisp 3-step curved concave pyrolytic-graphite blast pocket (45 mm deep, zero clutter)."""
    r_frac = min(0.45, inner_r / max(inner_w, 1e-4))
    unit_loop = rounded_rect_loop_2d(1.0, 1.0, r_frac, corner_segs=5)
    n_pts = len(unit_loop)

    # 4 smooth nested rings (3 curved bowl steps + floor cap -> ~96 faces per quad!)
    ring_specs = (
        (1.020, -0.34, mat_bezel),     # Crisp inner bezel bevel entry (R ~ 1.870 m)
        (0.885,  0.00, mat_dark),      # Specular upper curved concave step (R = 1.855 m)
        (0.640,  0.64, mat_graphite),  # Deep curved pyrolytic-graphite blast wall
        (0.300,  1.00, mat_graphite),  # Flat concave blast dish floor (R = 1.810 m)
    )
    bm_rings: list[list[bmesh.types.BMVert]] = []
    ring_mats: list[int] = []
    for scale_xy, d_frac, bmat in ring_specs:
        lz = z_rim - dish_depth * d_frac
        bm_rings.append(
            [bm.verts.new(xf @ Vector((ux * inner_w * scale_xy, uy * inner_h * scale_xy, lz))) for ux, uy in unit_loop]
        )
        ring_mats.append(bmat)

    created: list[bmesh.types.BMFace] = []
    for k in range(len(bm_rings) - 1):
        r0, r1 = bm_rings[k], bm_rings[k + 1]
        m_idx = ring_mats[k]
        for i in range(n_pts):
            j = (i + 1) % n_pts
            try:
                f = bm.faces.new([r0[i], r0[j], r1[j], r1[i]])
                f.material_index = m_idx
                created.append(f)
            except ValueError:
                pass
    try:
        fc = bm.faces.new(list(bm_rings[-1]))
        fc.material_index = mat_graphite
        created.append(fc)
    except ValueError:
        pass

    outward_world = (xf.to_3x3() @ Vector((0.0, 0.0, 1.0))).normalized()
    for f in created:
        if f.is_valid:
            f.normal_update()
            if f.normal.dot(outward_world) < 0.0:
                f.normal_flip()


def _add_rcs_pod_restock(
    bm: bmesh.types.BMesh,
    center: tuple[float, float, float],
    outward_az_deg: float,
    *,
    back_embed: float = 0.052,
    mat_bezel: int,
    mat_dark: int,
    mat_graphite: int,
    mat_ti: int,
    mat_blued: int,
    mat_yellow: int,
) -> None:
    """Build one clean ReStock-density flush corner quad RCS pod (~1,400 faces/quad).

    - Compact 0.340 m rounded-rect dark-titanium bezel (R = 36 mm corners, 4 flush hex bolts)
      flush at R = 1.855..1.878 m kissing Zone 1's tight ±5.0 deg x ±0.155 m cutout (0 moat!).
    - Smooth 3-step curved concave pyrolytic-graphite blast pocket (45 mm deep, R = 1.810..1.855 m).
    - Compact central titanium manifold boss feeding 4 smooth 30 deg-splayed De Laval titanium
      bells (20 segs, blued thin exit lip, hollow dark throat, R_exit >= 1.880 m).
    """
    rot = _face_frame(outward_az_deg, pitch_deg=0.0)
    xf = Matrix.Translation(Vector(center)) @ rot

    # 0.346 x 0.340 m outer bezel cleanly laps Zone 1's +/-5.0 deg (0.327 m) x +/-0.155 m (0.310 m) cutout!
    bezel_w = 0.346
    bezel_h = 0.340
    bezel_r = 0.036
    inner_w = 0.286
    inner_h = 0.282
    inner_r = 0.044
    z_front = 0.023       # R = 1.855 + 0.023 = 1.878 m (flush +3 mm lip over R = 1.875 m OML)
    z_back = -back_embed  # R = 1.855 - 0.052 = 1.803 m (seats cleanly into R = 1.808 m floor)

    # 1. Rounded-rect dark-titanium outer bezel + slim hull-seal collar (zero moat on curved barrel!)
    add_rounded_rect_frame(
        bm,
        bezel_w,
        bezel_h,
        inner_w,
        inner_h,
        z_front - z_back,
        bezel_r,
        inner_r,
        center=tuple(xf @ Vector((0.0, 0.0, 0.5 * (z_front + z_back)))),
        rot_mat=rot,
        corner_segs=5,
        front_bevel_inset=0.010,
        mat_idx=mat_bezel,
    )
    add_rounded_rect_plate(
        bm,
        bezel_w - 0.008,
        bezel_h - 0.008,
        0.008,
        bezel_r * 0.90,
        center=tuple(xf @ Vector((0.0, 0.0, z_back + 0.004))),
        rot_mat=rot,
        corner_segs=4,
        mat_idx=mat_dark,
    )

    # 2. Four flush recessed corner hex bolts + subtle lower RCS caution tick
    for sx in (-1.0, +1.0):
        for sy in (-1.0, +1.0):
            _add_recessed_hex_bolt(
                bm,
                xf,
                rot,
                (sx * 0.138, sy * 0.135, z_front - 0.001),
                bolt_r=0.0092,
                bolt_h=0.0060,
                mat_bolt=mat_ti,
                mat_counterbore=mat_dark,
            )
    add_box(bm, (0.095, 0.008, 0.0025), center=tuple(xf @ Vector((0.0, -0.155, z_front + 0.0005))), rot_mat=rot, mat_idx=mat_dark)
    for sx in (-1.0, +1.0):
        add_box(bm, (0.020, 0.007, 0.0028), center=tuple(xf @ Vector((sx * 0.060, -0.155, z_front + 0.0008))), rot_mat=rot, mat_idx=mat_yellow)

    # 3. Clean 3-step curved concave pyrolytic-graphite blast pocket (45 mm deep, R = 1.810..1.855 m)
    _add_rcs_concave_pocket(
        bm,
        xf,
        inner_w=inner_w,
        inner_h=inner_h,
        inner_r=inner_r,
        dish_depth=0.045,
        z_rim=0.000,
        mat_bezel=mat_bezel,
        mat_dark=mat_dark,
        mat_graphite=mat_graphite,
    )

    # 4. Compact central titanium valve manifold boss (clean ReStock geometry — zero clutter!)
    add_rounded_rect_plate(
        bm,
        0.076,
        0.076,
        0.032,
        0.020,
        center=tuple(xf @ Vector((0.0, 0.0, -0.022))),
        rot_mat=rot,
        corner_segs=3,
        chamfer=0.006,
        mat_idx=mat_ti,
    )
    add_cyl(bm, 0.022, 0.018, 0.010, center=tuple(xf @ Vector((0.0, 0.0, -0.002))), segments=12, rot_mat=rot, mat_idx=mat_bezel)

    # 5. Four smooth 30 deg-splayed converging-diverging De Laval titanium bells (R_exit >= 1.886 m!)
    splay = math.radians(30.0)
    c_sp, s_sp = math.cos(splay), math.sin(splay)
    for dx, dy in ((0.0, +1.0), (0.0, -1.0), (+1.0, 0.0), (-1.0, 0.0)):
        # Clean cylindrical feed stub bridging manifold to nozzle base
        p0 = xf @ Vector((dx * 0.022, dy * 0.022, -0.018))
        p1 = xf @ Vector((dx * 0.036, dy * 0.036, -0.006))
        add_tube_segment(bm, tuple(p0), tuple(p1), 0.012, segments=10, mat_idx=mat_bezel)

        base_world = xf @ Vector((dx * 0.033, dy * 0.033, -0.006))
        dir_world = (xf.to_3x3() @ Vector((dx * c_sp, dy * c_sp, s_sp))).normalized()
        _add_delaval_nozzle_restock(
            bm,
            base_world,
            dir_world,
            segments=20,
            mat_ti=mat_ti,
            mat_blued=mat_blued,
            mat_dark=mat_graphite,
        )


def _build_rcs_lander_quads(
    p: Mk3LanderParams,
    c: ZoneContracts,
    mats: dict[str, bpy.types.Material],
    coll: bpy.types.Collection,
) -> bpy.types.Object:
    """Build ``RCS_Lander_Quads`` (``Hardware_RCS_Lander``)."""
    rcs_mats = [
        mats["gunmetal"],        # 0: machined dark-titanium outer bezel & manifold cap
        mats["gunmetal_dark"],   # 1: upper concave bowl step & bolt recesses
        mats["graphite"],        # 2: deep pyrolytic-graphite blast pocket & hollow throat
        mats["titanium"],        # 3: De Laval bells, central manifold boss & hex bolts
        mats["titanium_blued"],  # 4: subtle heat-blued thin nozzle exit rim
        mats["caution_yellow"],  # 5: subtle lower RCS caution accent
    ]
    bm = bmesh.new()
    back_embed = max(0.052, (c.rcs_bezel_mount_r - c.rcs_pocket_floor_r) + 0.006)
    for az_deg, ctr in zip(p.rcs_lander_azimuths_deg, rcs_lander_centers(p)):
        _add_rcs_pod_restock(
            bm,
            ctr,
            az_deg,
            back_embed=back_embed,
            mat_bezel=0,
            mat_dark=1,
            mat_graphite=2,
            mat_ti=3,
            mat_blued=4,
            mat_yellow=5,
        )
    return finalize_mesh("RCS_Lander_Quads", bm, coll, rcs_mats)


# ---------------------------------------------------------------------------
# 2. Shared Top 2.50 m Stepped Bolted Docking Collar & Flush FreeIva Hatch
# ---------------------------------------------------------------------------


def _build_top_hatch_collar(
    p: Mk3LanderParams,
    c: ZoneContracts,
    mats: dict[str, bpy.types.Material],
    coll: bpy.types.Collection,
) -> bpy.types.Object:
    """Build ``Core_TopHatchCollar`` (``Core_Shared``, Z = +0.830..+0.980 m)."""
    collar_mats = [
        mats["white_panel_alt"],  # 0: recessed inner hatch deck
        mats["alu_satin"],        # 1: machined 7075 aluminum top collar
        mats["gunmetal"],         # 2: lower stepped collar & hatch bezel
        mats["gunmetal_dark"],    # 3: counterbores & panel seams
        mats["titanium"],         # 4: hex bolts & rotary wheel spokes
        mats["rubber_seal"],      # 5: EPDM pressure seal gasket
        mats["caution_yellow"],   # 6: hatch caution ring & lock latch
        mats["window_glass"],     # 7: 6-bolt central hatch viewport glass
        mats["white_hull"],       # 8: flush circular hatch lid
    ]

    bm = bmesh.new()
    z_top = c.z_roof_deck_top       # +0.980 m (node_stack_top)
    z_deck = z_top - 0.026          # +0.954 m recessed deck cleanly below collar rim
    r_col = p.top_interface_radius  # 1.250 m
    r_hat = p.top_hatch_radius      # 0.480 m

    # 1. Pressurized top roof tunnel slab (Z = +0.830..+0.954 m, clears IVA ceiling)
    add_hollow_ring(bm, r_hat - 0.020, r_col - 0.004, p.iva_ceiling_z, z_deck, segments=64, mat_idx=0)

    # 2. Stepped 2.50 m gunmetal + satin-7075 bolted docking collar (64 segs, 45 deg chamfer, 6 mm bolt channel)
    collar_profile: list[tuple[float, float, int]] = [
        (1.105, z_top - 0.075, 2),
        (r_col, z_top - 0.075, 2),
        (r_col, z_top - 0.036, 1),       # Lower gunmetal ends -> satin 7075 outer wall
        (r_col, z_top - 0.014, 1),       # 45 deg outer chamfer (14 mm)
        (r_col - 0.014, z_top, 1),       # Outer mating land (Z = +0.980 m)
        (1.222, z_top, 1),
        (1.218, z_top - 0.006, 1),       # Recessed 6 mm bolt channel
        (1.164, z_top - 0.006, 1),
        (1.160, z_top, 1),
        (1.142, z_top, 1),               # Inner mating land (Z = +0.980 m)
        (1.130, z_top - 0.012, 2),       # Inner gunmetal drop wall
        (1.130, z_deck, 2),
        (1.105, z_deck, 2),
    ]
    _add_lathe_banded(bm, collar_profile, segments=64, closed_profile=True)

    # EPDM inner pressure gasket ring
    add_hollow_ring(bm, 1.114, 1.131, z_deck, z_deck + 0.008, segments=64, mat_idx=5)

    # 8 radial 45 deg thermal expansion seams across collar face (flush <= Z = +0.980 m)
    for k in range(8):
        az = math.radians(45.0 * k)
        rc = 1.190
        add_box(
            bm,
            (0.007, 0.110, 0.0024),
            center=(rc * math.sin(az), rc * math.cos(az), z_top - 0.0012),
            rot_mat=Matrix.Rotation(-az, 4, "Z"),
            mat_idx=3,
        )

    # 24 recessed hex bolts inside the 6 mm bolt channel (Z_top = +0.9795 m <= +0.980 m)
    for i in range(24):
        ang = 2.0 * math.pi * i / 24.0
        bx, by = 1.191 * math.sin(ang), 1.191 * math.cos(ang)
        add_cyl(bm, 0.020, 0.020, 0.002, center=(bx, by, z_top - 0.0052), segments=12, mat_idx=3)
        add_cyl(bm, 0.0135, 0.0125, 0.0052, center=(bx, by, z_top - 0.0032), segments=6, mat_idx=4)

    # 4 clean cardinal inner deck panel seams
    for k in range(4):
        az = math.radians(90.0 * k)
        rc = 0.5 * (r_hat + 0.088 + 1.110)
        span = 1.110 - (r_hat + 0.088)
        add_box(
            bm,
            (0.006, span, 0.0025),
            center=(rc * math.sin(az), rc * math.cos(az), z_deck + 0.0005),
            rot_mat=Matrix.Rotation(-az, 4, "Z"),
            mat_idx=3,
        )

    # 3. Flush central circular FreeIva hatch (R = 0.48 m, Z_max = +0.966 m < +0.980 m)
    hatch_bezel_prof: list[tuple[float, float, int]] = [
        (r_hat, z_deck - 0.024, 2),
        (r_hat + 0.084, z_deck - 0.024, 2),
        (r_hat + 0.084, z_deck + 0.004, 2),
        (r_hat + 0.072, z_deck + 0.010, 2),
        (r_hat + 0.008, z_deck + 0.010, 2),
        (r_hat, z_deck + 0.004, 5),
    ]
    _add_lathe_banded(bm, hatch_bezel_prof, segments=48, closed_profile=True)
    add_bolted_ring_fasteners(bm, r_hat + 0.044, z_deck + 0.010, 12, bolt_r=0.0095, bolt_h=0.0045, mat_idx=4)

    # Flush circular hatch lid + yellow caution ring + hinges/latch
    add_cyl(bm, r_hat - 0.004, r_hat - 0.010, 0.042, center=(0.0, 0.0, z_deck - 0.017), segments=48, mat_idx=8)
    add_hollow_ring(bm, r_hat - 0.054, r_hat - 0.020, z_deck + 0.003, z_deck + 0.007, segments=48, mat_idx=6)
    for sx in (-0.155, +0.155):
        add_box(bm, (0.072, 0.048, 0.013), center=(sx, -(r_hat + 0.022), z_deck + 0.006), bevel=0.003, mat_idx=4)
    add_box(bm, (0.105, 0.045, 0.013), center=(0.0, +(r_hat + 0.022), z_deck + 0.006), bevel=0.003, mat_idx=6)

    # Central 6-bolt recessed circular viewport + rotary spoked cam wheel
    add_hollow_ring(bm, 0.102, 0.164, z_deck + 0.003, z_deck + 0.009, segments=32, mat_idx=2)
    add_cyl(bm, 0.102, 0.102, 0.008, center=(0.0, 0.0, z_deck + 0.002), segments=32, mat_idx=7)
    add_bolted_ring_fasteners(bm, 0.134, z_deck + 0.010, 6, bolt_r=0.008, bolt_h=0.004, mat_idx=4)
    add_hollow_ring(bm, 0.072, 0.092, z_deck + 0.007, z_deck + 0.011, segments=24, mat_idx=1)
    add_cyl(bm, 0.026, 0.022, 0.011, center=(0.0, 0.0, z_deck + 0.006), segments=16, mat_idx=2)
    for k in range(3):
        add_box(
            bm,
            (0.168, 0.013, 0.006),
            center=(0.0, 0.0, z_deck + 0.009),
            rot_mat=Matrix.Rotation(math.radians(60.0 * k), 4, "Z"),
            bevel=0.0015,
            mat_idx=4,
        )

    return finalize_mesh("Core_TopHatchCollar", bm, coll, collar_mats)


# ---------------------------------------------------------------------------
# 3. Clean Restrained Squat Lander Flat-Top 3.75 m Roof Deck (Z = +0.860..+0.980 m)
# ---------------------------------------------------------------------------


def _build_lander_roof_deck(
    p: Mk3LanderParams,
    c: ZoneContracts,
    mats: dict[str, bpy.types.Material],
    coll: bpy.types.Collection,
) -> bpy.types.Object:
    """Build ``Lander_RoofDeck`` (``Variant_Lander``, Z = +0.860..+0.980 m, R = 1.250..1.875 m)."""
    roof_mats = [
        mats["white_hull"],       # 0: clean ReStock Aerospace White crown & flat utility deck
        mats["gunmetal"],         # 1: 4 cardinal seam ribs, trim band & eyelet cups
        mats["gunmetal_dark"],    # 2: subtle panel seams & bolt recesses
        mats["alu_satin"],        # 3: bolted perimeter satin-7075 rim & rib cap trim
        mats["titanium"],         # 4: perimeter fasteners & flush tie-down crossbar pins
        mats["caution_yellow"],   # 5: 4 tie-down eyelet warning rings
    ]

    bm = bmesh.new()
    r_out = p.lander_radius             # 1.875 m
    r_flat = p.lander_roof_flat_radius  # 1.795 m
    r_in = p.top_interface_radius       # 1.250 m
    z_bot = c.z_barrel_top              # +0.860 m
    z_top = c.z_roof_deck_top           # +0.980 m
    z_deck = z_top - 0.010              # +0.970 m broad clean flat white deck

    # 1. Watertight 3.75 m crown with crisp 35 deg bevel (dR = 80 mm over dZ = 110 mm) & bolted 7075 rim
    crown_profile: list[tuple[float, float, int]] = [
        (r_in, z_bot, 1),
        (r_out, z_bot, 1),
        (r_out, z_bot + 0.010, 0),          # Crisp dark barrel-to-crown seam trim band
        (r_flat, z_top - 0.004, 3),         # Crisp 35 deg ReStock-White crown bevel -> 7075 rim
        (r_flat - 0.005, z_top, 3),         # Outer satin-7075 perimeter rim land (Z = +0.980 m)
        (r_flat - 0.018, z_top, 3),
        (r_flat - 0.021, z_top - 0.005, 3), # Recessed perimeter bolt shelf (Z = +0.975 m)
        (r_flat - 0.056, z_top - 0.005, 3),
        (r_flat - 0.059, z_top, 3),
        (r_flat - 0.070, z_top, 3),         # Inner rim step down to clean white utility deck
        (r_flat - 0.078, z_deck, 0),        # Broad flat ReStock-White annular deck
        (r_in, z_deck, 1),                  # Inner collar drop wall
    ]
    _add_lathe_banded(bm, crown_profile, segments=64, closed_profile=True)

    # 24 clean recessed hex bolts inside the satin-7075 perimeter bolt shelf (Z <= +0.980 m)
    for i in range(24):
        ang = 2.0 * math.pi * i / 24.0
        bx, by = (r_flat - 0.0385) * math.sin(ang), (r_flat - 0.0385) * math.cos(ang)
        add_cyl(bm, 0.015, 0.015, 0.002, center=(bx, by, z_top - 0.0042), segments=10, mat_idx=2)
        add_cyl(bm, 0.010, 0.0092, 0.0045, center=(bx, by, z_top - 0.0026), segments=6, mat_idx=4)

    # 2. ONLY 4 clean cardinal structural radial seam ribs (0, 90, 180, 270 deg — restrained ReStock deck!)
    r_deck_outer = r_flat - 0.080
    rib_len = r_deck_outer - r_in - 0.020
    rib_rc = 0.5 * (r_in + r_deck_outer)
    for k in range(4):
        az = math.radians(90.0 * k)
        rz = Matrix.Rotation(-az, 4, "Z")
        add_box(
            bm,
            (0.048, rib_len, 0.010),
            center=(rib_rc * math.sin(az), rib_rc * math.cos(az), z_deck + 0.0025),
            rot_mat=rz,
            bevel=0.002,
            mat_idx=1,
        )
        add_box(
            bm,
            (0.024, rib_len - 0.024, 0.003),
            center=(rib_rc * math.sin(az), rib_rc * math.cos(az), z_deck + 0.0075),
            rot_mat=rz,
            mat_idx=3,
        )

    # Subtle concentric mid-deck panel seam line
    add_hollow_ring(bm, 1.486, 1.492, z_deck, z_deck + 0.0016, segments=64, mat_idx=2)

    # 3. ONLY 4 flush recessed tie-down eyelets (45, 135, 225, 315 deg, R = 1.540 m, Z_max = +0.979 m)
    for k in range(4):
        az = math.radians(45.0 + 90.0 * k)
        ex, ey = 1.540 * math.sin(az), 1.540 * math.cos(az)
        rz = Matrix.Rotation(-az, 4, "Z")
        add_hollow_ring(bm, 0.044, 0.056, z_deck + 0.0005, z_deck + 0.0042, segments=20, offset=(ex, ey, 0.0), mat_idx=5)
        add_hollow_ring(bm, 0.028, 0.045, z_deck + 0.0005, z_deck + 0.0058, segments=20, offset=(ex, ey, 0.0), mat_idx=1)
        add_cyl(bm, 0.028, 0.028, 0.004, center=(ex, ey, z_deck + 0.0005), segments=16, mat_idx=2)
        p0 = Vector((ex, ey, z_deck + 0.0045)) + (rz @ Vector((-0.030, 0.0, 0.0)))
        p1 = Vector((ex, ey, z_deck + 0.0045)) + (rz @ Vector((+0.030, 0.0, 0.0)))
        add_tube_segment(bm, tuple(p0), tuple(p1), 0.0045, segments=10, mat_idx=4)

    return finalize_mesh("Lander_RoofDeck", bm, coll, roof_mats)


# ---------------------------------------------------------------------------
# 4. Compact Flush Chin LED Floodlights & 4-Port Ground Service Umbilical
# ---------------------------------------------------------------------------


def _add_dual_led_floodlight_pod(
    bm: bmesh.types.BMesh,
    center: tuple[float, float, float],
    rot_mat: Matrix,
    *,
    width: float = 0.340,
    height: float = 0.160,
    depth: float = 0.054,
    wire_r: float = 0.0040,
    mat_housing: int,
    mat_dark: int,
    mat_reflector: int,
    mat_led: int,
    mat_guard: int,
    mat_wire: int,
    mat_rivet: int,
) -> None:
    """Build a compact concept_02 Panel 4A dual-beam LED pod (6x6 LEDs + 5x5 bright wire guards)."""
    xf = Matrix.Translation(Vector(center)) @ rot_mat
    z_front = 0.5 * depth
    z_back = -0.5 * depth

    add_rounded_rect_plate(
        bm,
        width,
        height,
        depth - 0.020,
        0.022,
        center=tuple(xf @ Vector((0.0, 0.0, z_back + 0.5 * (depth - 0.020)))),
        rot_mat=rot_mat,
        corner_segs=5,
        chamfer=0.005,
        mat_idx=mat_housing,
    )
    add_rounded_rect_frame(
        bm,
        width,
        height,
        width - 0.026,
        height - 0.024,
        0.024,
        0.022,
        0.017,
        center=tuple(xf @ Vector((0.0, 0.0, z_front - 0.010))),
        rot_mat=rot_mat,
        corner_segs=5,
        front_bevel_inset=0.005,
        mat_idx=mat_housing,
    )
    add_box(
        bm,
        (0.015, height - 0.020, 0.024),
        center=tuple(xf @ Vector((0.0, 0.0, z_front - 0.010))),
        rot_mat=rot_mat,
        bevel=0.002,
        mat_idx=mat_housing,
    )

    for sx in (-1.0, 0.0, +1.0):
        for sy in (-1.0, +1.0):
            pr = xf @ Vector((sx * (0.5 * width - 0.016), sy * (0.5 * height - 0.009), z_front + 0.002))
            add_cyl(bm, 0.0038, 0.0038, 0.003, center=tuple(pr), segments=8, rot_mat=rot_mat, mat_idx=mat_rivet)

    lamp_w = 0.5 * (width - 0.044)
    lamp_h = height - 0.030
    lamp_r = min(0.018, 0.25 * min(lamp_w, lamp_h))
    lamp_dx = 0.5 * lamp_w + 0.0085

    for side in (-1.0, +1.0):
        cx = side * lamp_dx
        add_rounded_rect_frame(
            bm,
            lamp_w,
            lamp_h,
            lamp_w - 0.015,
            lamp_h - 0.015,
            0.016,
            lamp_r,
            max(0.007, lamp_r - 0.006),
            center=tuple(xf @ Vector((cx, 0.0, z_front - 0.004))),
            rot_mat=rot_mat,
            corner_segs=4,
            front_bevel_inset=0.003,
            mat_idx=mat_guard,
        )
        add_rounded_rect_frame(
            bm,
            lamp_w - 0.013,
            lamp_h - 0.013,
            lamp_w - 0.024,
            lamp_h - 0.024,
            0.013,
            max(0.007, lamp_r - 0.006),
            max(0.005, lamp_r - 0.011),
            center=tuple(xf @ Vector((cx, 0.0, z_front - 0.014))),
            rot_mat=rot_mat,
            corner_segs=4,
            mat_idx=mat_reflector,
        )
        add_rounded_rect_plate(
            bm,
            lamp_w - 0.016,
            lamp_h - 0.016,
            0.005,
            max(0.006, lamp_r - 0.008),
            center=tuple(xf @ Vector((cx, 0.0, z_front - 0.019))),
            rot_mat=rot_mat,
            corner_segs=4,
            mat_idx=mat_dark,
        )

        # Genuine 6x6 multi-cell LED emitter/reflector micro-grid
        grid_w = lamp_w - 0.026
        grid_h = lamp_h - 0.026
        cell_w = grid_w / 6.0
        cell_h = grid_h / 6.0
        z_led = z_front - 0.0155
        for k in range(1, 6):
            vx = cx - 0.5 * grid_w + k * cell_w
            add_box(bm, (0.0020, grid_h, 0.005), center=tuple(xf @ Vector((vx, 0.0, z_led))), rot_mat=rot_mat, mat_idx=mat_reflector)
            vy = -0.5 * grid_h + k * cell_h
            add_box(bm, (grid_w, 0.0020, 0.005), center=tuple(xf @ Vector((cx, vy, z_led))), rot_mat=rot_mat, mat_idx=mat_reflector)
        for ix in range(6):
            ex = cx - 0.5 * grid_w + (ix + 0.5) * cell_w
            for iy in range(6):
                ey = -0.5 * grid_h + (iy + 0.5) * cell_h
                add_box(
                    bm,
                    (cell_w * 0.72, cell_h * 0.72, 0.0042),
                    center=tuple(xf @ Vector((ex, ey, z_led + 0.001))),
                    rot_mat=rot_mat,
                    mat_idx=mat_led,
                )

        # Crisp 5x5 bright titanium wire-mesh stone-guard grille
        mesh_w = lamp_w - 0.014
        mesh_h = lamp_h - 0.014
        z_wire_h = z_front - 0.0018
        z_wire_v = z_front + 0.0012
        for k in range(5):
            frac = (k + 0.5) / 5.0 - 0.5
            wy = frac * (mesh_h - 0.008)
            p0 = xf @ Vector((cx - 0.5 * mesh_w, wy, z_wire_h))
            p1 = xf @ Vector((cx + 0.5 * mesh_w, wy, z_wire_h))
            add_tube_segment(bm, tuple(p0), tuple(p1), wire_r, segments=8, mat_idx=mat_wire)
            wx = cx + frac * (mesh_w - 0.008)
            q0 = xf @ Vector((wx, -0.5 * mesh_h, z_wire_v))
            q1 = xf @ Vector((wx, +0.5 * mesh_h, z_wire_v))
            add_tube_segment(bm, tuple(q0), tuple(q1), wire_r, segments=8, mat_idx=mat_wire)


def _add_qd_plug(
    bm: bmesh.types.BMesh,
    xf_panel: Matrix,
    rot_panel: Matrix,
    local_xyz: tuple[float, float, float],
    *,
    mat_code: int,
    mat_ti: int,
    mat_alu: int,
    mat_dark: int,
    mat_pin: int,
) -> None:
    """Build one lathed knurled push-pull quick-disconnect umbilical plug with contact pins."""
    lx, ly, lz = local_xyz
    base_w = xf_panel @ Vector((lx, ly, lz))

    p_nut = xf_panel @ Vector((lx, ly, lz + 0.0035))
    add_cyl(bm, 0.026, 0.026, 0.007, center=tuple(p_nut), segments=6, rot_mat=rot_panel, mat_idx=mat_alu)

    qd_profile: list[tuple[float, float, int]] = [
        (0.0235, 0.006, mat_code),
        (0.0240, 0.012, mat_code),
        (0.0218, 0.014, mat_ti),
        (0.0232, 0.016, mat_ti),
        (0.0232, 0.025, mat_ti),
        (0.0205, 0.028, mat_ti),
        (0.0185, 0.032, mat_ti),
        (0.0150, 0.032, mat_dark),
        (0.0145, 0.020, mat_dark),
    ]
    _add_lathe_banded(
        bm,
        qd_profile,
        segments=18,
        center=tuple(base_w),
        rot_mat=rot_panel,
        cap_bottom=True,
        cap_top=True,
        cap_bottom_mat=mat_code,
        cap_top_mat=mat_dark,
    )

    for k in range(10):
        ang = 2.0 * math.pi * k / 10.0
        kp = xf_panel @ Vector((lx + 0.0232 * math.cos(ang), ly + 0.0232 * math.sin(ang), lz + 0.0205))
        add_cyl(bm, 0.0016, 0.0016, 0.009, center=tuple(kp), segments=6, rot_mat=rot_panel, mat_idx=mat_alu)

    for k in range(4):
        ang = math.radians(45.0 + 90.0 * k)
        pp = xf_panel @ Vector((lx + 0.0068 * math.cos(ang), ly + 0.0068 * math.sin(ang), lz + 0.026))
        add_cyl(bm, 0.0020, 0.0016, 0.009, center=tuple(pp), segments=8, rot_mat=rot_panel, mat_idx=mat_pin)


def _add_umbilical_panel(
    bm: bmesh.types.BMesh,
    center: tuple[float, float, float],
    outward_az_deg: float,
    *,
    back_embed: float = 0.044,
    mat_frame: int,
    mat_dark: int,
    mat_alu: int,
    mat_ti: int,
    mat_yellow: int,
    mat_red: int,
    mat_blue: int,
    mat_amber: int,
    mat_green: int,
    mat_pin: int,
    mat_label_decal: int | None = None,
) -> None:
    """Build concept_02 Panel 4B recessed 4-port ground service umbilical bay (scaled to 1.96 m H)."""
    rot = _face_frame(outward_az_deg, pitch_deg=0.0)
    xf = Matrix.Translation(Vector(center)) @ rot

    w, h, cr = 0.380, 0.210, 0.022
    z_front = 0.010
    z_back = -back_embed
    depth = z_front - z_back

    add_rounded_rect_frame(
        bm,
        w,
        h,
        w - 0.040,
        h - 0.040,
        depth,
        cr,
        0.013,
        center=tuple(xf @ Vector((0.0, 0.0, 0.5 * (z_front + z_back)))),
        rot_mat=rot,
        corner_segs=5,
        front_bevel_inset=0.005,
        mat_idx=mat_frame,
    )
    add_rounded_rect_plate(
        bm,
        w - 0.028,
        h - 0.028,
        depth - 0.022,
        0.015,
        center=tuple(xf @ Vector((0.0, 0.0, z_back + 0.5 * (depth - 0.022)))),
        rot_mat=rot,
        corner_segs=4,
        mat_idx=mat_alu,
    )

    for sx in (-1.0, +1.0):
        for sy in (-1.0, +1.0):
            _add_recessed_hex_bolt(
                bm,
                xf,
                rot,
                (sx * (0.5 * w - 0.017), sy * (0.5 * h - 0.017), z_front - 0.0008),
                bolt_r=0.0065,
                bolt_h=0.0050,
                mat_bolt=mat_ti,
                mat_counterbore=mat_dark,
            )

    add_box(bm, (0.130, 0.010, 0.0025), center=tuple(xf @ Vector((0.0, +0.5 * h - 0.011, z_front + 0.0012))), rot_mat=rot, mat_idx=mat_yellow)

    z_plate = z_front - 0.022
    if mat_label_decal is not None:
        # Crisp GROUND SERVICE UMBILICAL + PWR / MP / DATA / ECS strip strictly clear of top bezel bevel (+0.085)!
        add_decal_quad(
            bm,
            0.312,
            0.038,
            center=tuple(xf @ Vector((0.0, +0.056, z_plate + 0.0018))),
            rot_mat=rot,
            mat_idx=mat_label_decal,
        )
    port_specs = (
        (-0.118, mat_red),    # PWR
        (-0.039, mat_blue),   # MP
        (+0.039, mat_amber),  # DATA
        (+0.118, mat_green),  # ECS
    )
    for dx, m_code in port_specs:
        _add_qd_plug(
            bm,
            xf,
            rot,
            (dx, +0.008, z_plate),
            mat_code=m_code,
            mat_ti=mat_ti,
            mat_alu=mat_alu,
            mat_dark=mat_dark,
            mat_pin=mat_pin,
        )
        # Miniature lower bleed / pressure-test valve
        add_cyl(bm, 0.014, 0.014, 0.009, center=tuple(xf @ Vector((dx, -0.054, z_plate + 0.0045))), segments=6, rot_mat=rot, mat_idx=mat_alu)
        add_cyl(bm, 0.012, 0.012, 0.005, center=tuple(xf @ Vector((dx, -0.054, z_plate + 0.011))), segments=12, rot_mat=rot, mat_idx=m_code)
        add_cyl(bm, 0.010, 0.009, 0.012, center=tuple(xf @ Vector((dx, -0.054, z_plate + 0.019))), segments=12, rot_mat=rot, mat_idx=mat_ti)
        add_cyl(bm, 0.0058, 0.0058, 0.0035, center=tuple(xf @ Vector((dx, -0.054, z_plate + 0.0255))), segments=10, rot_mat=rot, mat_idx=mat_dark)


def _build_lander_chin_leds_and_umbilical(
    p: Mk3LanderParams,
    c: ZoneContracts,
    mats: dict[str, bpy.types.Material],
    coll: bpy.types.Collection,
) -> bpy.types.Object:
    """Build ``Lander_ChinLEDsAndUmbilical`` (``Variant_Lander``)."""
    hw_mats = [
        mats["gunmetal"],        # 0: bezels & housings
        mats["gunmetal_dark"],   # 1: inner recesses & bores
        mats["alu_satin"],       # 2: umbilical backplate & jam nuts
        mats["alu_bright"],      # 3: LED reflectors, bright 5x5 stone-guard wire & rivets
        mats["titanium"],        # 4: stone-guard micro-bezel, QD sleeves & bolts
        mats["led_cool"],        # 5: cool-white 6x6 touchdown LEDs
        mats["caution_yellow"],  # 6: NO STEP trim
        mats["code_red"],        # 7: PWR
        mats["code_blue"],       # 8: MP
        mats["code_amber"],      # 9: DATA
        mats["code_green"],      # 10: ECS
        mats["copper_gold"],     # 11: QD internal contact pins
    ]
    umb_decal_idx: int | None = None
    if "decal_umbilical_labels" in mats:
        umb_decal_idx = len(hw_mats)
        hw_mats.append(mats["decal_umbilical_labels"])

    bm = bmesh.new()

    # 1. Twin compact flush chamfered dark-gunmetal chin LED floodlight bezels (+-25 deg, Z = -0.642)
    #    mounted directly on the smooth R = 1.875 m white cylinder (aimed -10 deg downward, zero ledge!)
    for side in (-1.0, +1.0):
        az_ctr = side * c.lander_led_az_deg  # +/-25.0 deg
        az_r = math.radians(az_ctr)
        p_surf = Vector((p.lander_radius * math.sin(az_r), p.lander_radius * math.cos(az_r), c.lander_led_z))
        lrot = _face_frame(az_ctr, pitch_deg=-10.0)
        n_surf = (lrot.to_3x3() @ Vector((0.0, 0.0, 1.0))).normalized()

        # Compact flush chamfered bezel (0.314 m W x 0.148 m H, +16 mm proud, 40 mm back-embed into R=1.875 wall)
        pod_depth = 0.056
        pod_ctr = p_surf + n_surf * (0.016 - 0.5 * pod_depth)
        pod_xf = Matrix.Translation(pod_ctr) @ lrot
        add_rounded_rect_frame(
            bm,
            0.314,
            0.148,
            0.290,
            0.126,
            0.048,
            0.018,
            0.015,
            center=tuple(p_surf - n_surf * 0.018),
            rot_mat=lrot,
            corner_segs=5,
            front_bevel_inset=0.005,
            mat_idx=0,
        )
        _add_dual_led_floodlight_pod(
            bm,
            tuple(pod_ctr),
            lrot,
            width=0.298,
            height=0.136,
            depth=pod_depth,
            wire_r=0.0036,
            mat_housing=0,
            mat_dark=1,
            mat_reflector=3,
            mat_led=5,
            mat_guard=4,
            mat_wire=3,
            mat_rivet=3,
        )
        for sx in (-0.140, +0.140):
            for sy in (-0.058, +0.058):
                _add_recessed_hex_bolt(
                    bm,
                    pod_xf,
                    lrot,
                    (sx, sy, 0.5 * pod_depth - 0.013),
                    bolt_r=0.0038,
                    bolt_h=0.0030,
                    mat_bolt=4,
                    mat_counterbore=1,
                )

    # 2. Clean 4-port ground service umbilical bay (138 deg, Z = -0.660)
    #    Seated at r_u = 1.892 m so z_plate (R = 1.880 m) clears R = 1.875 m white barrel while
    #    back housing (R = 1.848 m) stays 27 mm watertight embedded into the cylinder wall!
    az_u = math.radians(c.lander_umbilical_az_deg)
    r_u = 1.892
    _add_umbilical_panel(
        bm,
        (r_u * math.sin(az_u), r_u * math.cos(az_u), c.lander_umbilical_z),
        c.lander_umbilical_az_deg,
        back_embed=0.044,
        mat_frame=0,
        mat_dark=1,
        mat_alu=2,
        mat_ti=4,
        mat_yellow=6,
        mat_red=7,
        mat_blue=8,
        mat_amber=9,
        mat_green=10,
        mat_pin=11,
        mat_label_decal=umb_decal_idx,
    )

    return finalize_mesh("Lander_ChinLEDsAndUmbilical", bm, coll, hw_mats)


# ---------------------------------------------------------------------------
# Public Zone 4 Entrypoint (Pure 3.75 m Flat-Top Mk3 Lander Can — 4 Keys Only!)
# ---------------------------------------------------------------------------


def build_roof_and_rcs(
    p: Mk3LanderParams = MK3_PARAMS,
    c: ZoneContracts = CONTRACTS,
    mats: dict[str, bpy.types.Material] | None = None,
    colls: dict[str, bpy.types.Collection] | None = None,
) -> dict[str, bpy.types.Object]:
    """Build all 4 pure-Lander Zone 4 mesh objects across Core, Lander, and RCS collections."""
    if mats is None or colls is None:
        raise ValueError("build_roof_and_rcs requires initialized 'mats' and 'colls' dicts")

    return {
        "Core_TopHatchCollar": _build_top_hatch_collar(p, c, mats, colls["Core_Shared"]),
        "Lander_RoofDeck": _build_lander_roof_deck(p, c, mats, colls["Variant_Lander"]),
        "Lander_ChinLEDsAndUmbilical": _build_lander_chin_leds_and_umbilical(p, c, mats, colls["Variant_Lander"]),
        "RCS_Lander_Quads": _build_rcs_lander_quads(p, c, mats, colls["Hardware_RCS_Lander"]),
    }
