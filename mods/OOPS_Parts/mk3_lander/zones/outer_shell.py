"""Zone 1 — High-Detail Outer Hull & Hull-Conforming ReStock 3+2 Lander Cockpit Suite
for the OOPS Aerospace Mk3 Lander Can (Pure 3.75 m Flat-Top Squat Lander, 1.960 m H).

Builds 7 modular ReStock / Nertea Near Future Spacecraft quality Blender 4.2.9 LTS meshes
adhering strictly to ``zones/contracts.py`` and ``kinematics.py``:
  - ``Core_WindowFrames``   (Core_Shared): Slim dark-gunmetal cast window bezels conforming
    naturally to the smooth R = 1.875 m cylinder (+14 mm raised 45 deg beveled outer rim,
    22 mm shallow glass inset, EPDM gaskets, recessed fasteners & finished 80 mm IVA tunnels)
    for all 5 panes (3 upper cockpit observation windows + 2 compact lower touchdown ports).
  - ``Core_WindowGlass``    (Core_Shared): Smooth curved cylindrical optical panes recessed
    uniformly 22 mm below the bezel crest (R = 1.867 m, only 8 mm inside white OML).
  - ``Core_NosePanels``     (Core_Shared): Watertight curved inner IVA forward bulkhead liner
    (R = 1.792..1.812 m) with exact 1:1 rounded apertures for all 5 cockpit windows.
  - ``Core_PressureVessel`` (Core_Shared): Watertight inner loft via ``CORE_LOFT_STATIONS``
    & ``core_section_ring`` (strictly inside R <= 1.760 m), open zenith FreeIva hatch bore,
    and compact gunmetal aft bulkhead surround strictly Y <= -1.610 m.
  - ``Lander_LowerBarrel``  (Variant_Lander, Z = -0.980..+0.360): Clean stepped 3.75 m
    bolted base collar, seamless continuous R = 1.875 m matte ReStock White barrel (ZERO
    indented pocket, ZERO protruding chin shelf!), exact rounded lower/mid window apertures
    bisected cleanly at Z = +0.360 m, lower thermal accent band, side locker sills, and tight
    ±5.0 deg x ±0.155 m corner RCS cutouts (R_floor = 1.808 m).
  - ``Lander_UpperCrown``   (Variant_Lander, Z = +0.360..+0.860): Seamless upper R = 1.875 m
    white barrel panels with exact upper window cutouts above Z = +0.360 m, side locker & aft
    EVA lintels (152..208 deg).
  - ``Lander_RCSBlankCovers`` (Variant_Lander): Flush ReStock White cover plates for Clean B9.
"""

from __future__ import annotations

import math
from typing import Sequence

import bmesh  # type: ignore[import-not-found]
import bpy  # type: ignore[import-not-found]
from mathutils import Matrix, Vector  # type: ignore[import-not-found]

from mods.OOPS_Parts.mk3_lander.kinematics import (
    CORE_LOFT_STATIONS,
    MK3_PARAMS,
    Mk3LanderParams,
    WindowQuad,
    compute_window_quads,
    core_section_ring,
)
from mods.OOPS_Parts.mk3_lander.zones._common import (
    add_box,
    add_cyl,
    add_hollow_ring,
    add_poly_slab_z,
    finalize_mesh,
    set_faces_mat,
)
from mods.OOPS_Parts.mk3_lander.zones.contracts import CONTRACTS, ZoneContracts


# ---------------------------------------------------------------------------
# Precision 2D/3D Aerospace Geometry Helpers (Zero Boxy Shortcuts)
# ---------------------------------------------------------------------------


def _lerp_v(a: Vector, b: Vector, t: float) -> Vector:
    return a + (b - a) * t


def _cross2(a: tuple[float, float], b: tuple[float, float]) -> float:
    return a[0] * b[1] - a[1] * b[0]


def _poly_signed_area_2d(pts: Sequence[tuple[float, float]]) -> float:
    area = 0.0
    n = len(pts)
    for i in range(n):
        x0, y0 = pts[i]
        x1, y1 = pts[(i + 1) % n]
        area += x0 * y1 - x1 * y0
    return 0.5 * area


def _quad_plane_basis(
    corners: Sequence[tuple[float, float, float]],
    normal_hint: tuple[float, float, float],
) -> tuple[Vector, Vector, Vector, Vector]:
    """Return orthonormal plane basis ``(origin, eu, ev, en)`` aligned with a 3D quad."""
    vs = [Vector(c) for c in corners]
    origin = sum(vs, Vector((0.0, 0.0, 0.0))) / float(len(vs))
    en = Vector(normal_hint).normalized()
    edge = vs[1] - vs[0]
    eu = edge - en * edge.dot(en)
    if eu.length < 1e-6:
        eu = Vector((1.0, 0.0, 0.0)) - en * en.x
    eu.normalize()
    ev = en.cross(eu).normalized()
    return origin, eu, ev, en


def _project_to_2d(
    pts: Sequence[tuple[float, float, float]],
    origin: Vector,
    eu: Vector,
    ev: Vector,
) -> list[tuple[float, float]]:
    out: list[tuple[float, float]] = []
    for pt in pts:
        d = Vector(pt) - origin
        out.append((d.dot(eu), d.dot(ev)))
    return out


def _unproject_from_2d(
    pts_2d: Sequence[tuple[float, float]],
    origin: Vector,
    eu: Vector,
    ev: Vector,
    en: Vector,
    z_n: float = 0.0,
) -> list[Vector]:
    n_off = en * z_n
    return [origin + eu * x + ev * y + n_off for x, y in pts_2d]


def _offset_convex_poly_2d(
    pts_ccw: Sequence[tuple[float, float]],
    inset: float,
) -> list[tuple[float, float]]:
    """Parallel-offset every edge of a CCW convex 2D polygon inward by ``inset`` (negative expands)."""
    pts = list(pts_ccw)
    if _poly_signed_area_2d(pts) < 0.0:
        pts.reverse()
    n = len(pts)
    lines: list[tuple[tuple[float, float], tuple[float, float]]] = []
    for i in range(n):
        p0 = pts[i]
        p1 = pts[(i + 1) % n]
        dx, dy = p1[0] - p0[0], p1[1] - p0[1]
        el = math.hypot(dx, dy)
        if el < 1e-8:
            continue
        tx, ty = dx / el, dy / el
        nx, ny = -ty, tx
        lines.append(((p0[0] + inset * nx, p0[1] + inset * ny), (tx, ty)))

    out: list[tuple[float, float]] = []
    m = len(lines)
    for i in range(m):
        q0, t0 = lines[(i - 1) % m]
        q1, t1 = lines[i]
        det = _cross2(t0, t1)
        if abs(det) < 1e-8:
            out.append(q1)
        else:
            diff = (q1[0] - q0[0], q1[1] - q0[1])
            s = _cross2(diff, t1) / det
            out.append((q0[0] + s * t0[0], q0[1] + s * t0[1]))
    return out


def _fillet_convex_poly_2d(
    pts_ccw: Sequence[tuple[float, float]],
    corner_r: float,
    *,
    corner_segs: int = 6,
) -> list[tuple[float, float]]:
    """Round every corner of a CCW convex polygon with exact tangent circular arcs."""
    pts = list(pts_ccw)
    if _poly_signed_area_2d(pts) < 0.0:
        pts.reverse()
    n = len(pts)
    loop: list[tuple[float, float]] = []
    for i in range(n):
        p_prev = pts[(i - 1) % n]
        p_cur = pts[i]
        p_next = pts[(i + 1) % n]

        v0x, v0y = p_prev[0] - p_cur[0], p_prev[1] - p_cur[1]
        v1x, v1y = p_next[0] - p_cur[0], p_next[1] - p_cur[1]
        l0, l1 = math.hypot(v0x, v0y), math.hypot(v1x, v1y)
        u0x, u0y = v0x / max(l0, 1e-8), v0y / max(l0, 1e-8)
        u1x, u1y = v1x / max(l1, 1e-8), v1y / max(l1, 1e-8)

        dot = max(-0.999, min(0.999, u0x * u1x + u0y * u1y))
        half_a = 0.5 * math.acos(dot)
        tan_h = max(1e-4, math.tan(half_a))
        sin_h = max(1e-4, math.sin(half_a))

        d_tan = min(corner_r / tan_h, 0.42 * min(l0, l1))
        r_eff = d_tan * tan_h

        t0 = (p_cur[0] + d_tan * u0x, p_cur[1] + d_tan * u0y)
        t1 = (p_cur[0] + d_tan * u1x, p_cur[1] + d_tan * u1y)

        bx, by = u0x + u1x, u0y + u1y
        bl = max(1e-8, math.hypot(bx, by))
        ox = p_cur[0] + (r_eff / sin_h) * (bx / bl)
        oy = p_cur[1] + (r_eff / sin_h) * (by / bl)

        a0 = math.atan2(t0[1] - oy, t0[0] - ox)
        a1 = math.atan2(t1[1] - oy, t1[0] - ox)
        da = (a1 - a0) % (2.0 * math.pi)
        if da > math.pi:
            da -= 2.0 * math.pi

        for k in range(corner_segs + 1):
            ang = a0 + da * (k / float(corner_segs))
            loop.append((ox + r_eff * math.cos(ang), oy + r_eff * math.sin(ang)))
    return loop


def _subdivide_quad_for_hole(
    quad_ccw: Sequence[tuple[float, float]],
    *,
    corner_segs: int = 6,
) -> list[tuple[float, float]]:
    """Build a ``4 * (corner_segs + 1)`` CCW perimeter loop matching ``_fillet_convex_poly_2d``."""
    pts = list(quad_ccw)
    if _poly_signed_area_2d(pts) < 0.0:
        pts.reverse()
    half = corner_segs // 2
    after = corner_segs - half
    loop: list[tuple[float, float]] = []
    for i in range(4):
        p_prev = pts[(i - 1) % 4]
        p_cur = pts[i]
        p_next = pts[(i + 1) % 4]
        for k in range(half):
            t = 0.56 + 0.36 * (k / float(max(1, half - 1))) if half > 1 else 0.78
            loop.append((p_prev[0] + t * (p_cur[0] - p_prev[0]), p_prev[1] + t * (p_cur[1] - p_prev[1])))
        loop.append(p_cur)
        for k in range(after):
            t = 0.08 + 0.36 * (k / float(max(1, after - 1))) if after > 1 else 0.22
            loop.append((p_cur[0] + t * (p_next[0] - p_cur[0]), p_cur[1] + t * (p_next[1] - p_cur[1])))
    return loop


def _bridge_closed_rings(
    bm: bmesh.types.BMesh,
    rings: Sequence[Sequence[Vector]],
    *,
    closed_profile: bool = True,
    mat_indices: Sequence[int] | None = None,
    default_mat: int = 0,
    recalc_normals: bool = True,
) -> list[bmesh.types.BMFace]:
    """Connect consecutive equal-length 3D vertex loops into a smooth manifold swept band."""
    bm_rings = [[bm.verts.new(v) for v in ring] for ring in rings]
    n_rings = len(bm_rings)
    n_pts = len(bm_rings[0])
    n_spans = n_rings if closed_profile else n_rings - 1
    created: list[bmesh.types.BMFace] = []
    for k in range(n_spans):
        r0 = bm_rings[k]
        r1 = bm_rings[(k + 1) % n_rings]
        m_idx = mat_indices[k] if (mat_indices is not None and k < len(mat_indices)) else default_mat
        for i in range(n_pts):
            j = (i + 1) % n_pts
            try:
                f = bm.faces.new([r0[i], r0[j], r1[j], r1[i]])
                f.material_index = m_idx
                created.append(f)
            except ValueError:
                pass
    if recalc_normals and created:
        bmesh.ops.recalc_face_normals(bm, faces=created)
    return created


def _add_arc_profile_sweep(
    bm: bmesh.types.BMesh,
    profile_rz: Sequence[tuple[float, float]],
    az_start_deg: float,
    az_end_deg: float,
    *,
    segments: int = 48,
    span_mats: Sequence[int] | None = None,
    cap_mat: int = 0,
    cap_start: bool = True,
    cap_end: bool = True,
    default_mat: int = 0,
) -> None:
    """Sweep a closed 2D ``(radius, z)`` cross-section around azimuth ``az_start_deg..az_end_deg``."""
    full = abs((az_end_deg - az_start_deg) - 360.0) < 1e-4
    n_steps = max(3, segments)
    n_az = n_steps if full else n_steps + 1
    n_prof = len(profile_rz)

    grid: list[list[bmesh.types.BMVert]] = []
    for s in range(n_az):
        t = s / float(n_steps)
        az = math.radians(az_start_deg + t * (az_end_deg - az_start_deg))
        sa, ca = math.sin(az), math.cos(az)
        ring = [bm.verts.new(Vector((r * sa, r * ca, z))) for r, z in profile_rz]
        grid.append(ring)

    created: list[bmesh.types.BMFace] = []
    for s in range(n_steps):
        r0 = grid[s]
        r1 = grid[(s + 1) % n_az]
        for k in range(n_prof):
            k2 = (k + 1) % n_prof
            m_idx = span_mats[k] if (span_mats is not None and k < len(span_mats)) else default_mat
            try:
                f = bm.faces.new([r0[k], r1[k], r1[k2], r0[k2]])
                f.material_index = m_idx
                created.append(f)
            except ValueError:
                pass

    if not full:
        if cap_start:
            try:
                f = bm.faces.new(list(reversed(grid[0])))
                f.material_index = cap_mat
                created.append(f)
            except ValueError:
                pass
        if cap_end:
            try:
                f = bm.faces.new(list(grid[-1]))
                f.material_index = cap_mat
                created.append(f)
            except ValueError:
                pass

    if created:
        bmesh.ops.recalc_face_normals(bm, faces=created)


def _canonical_ccw_quad_2d(pts: Sequence[tuple[float, float]]) -> list[tuple[float, float]]:
    """Order a convex 2D quad CCW starting at its bottom-left (min-u, min-z) corner."""
    q = list(pts)
    if _poly_signed_area_2d(q) < 0.0:
        q.reverse()
    cx = sum(p[0] for p in q) / float(len(q))
    cy = sum(p[1] for p in q) / float(len(q))
    best_i = min(range(len(q)), key=lambda i: abs(math.atan2(q[i][1] - cy, q[i][0] - cx) + 0.75 * math.pi))
    return q[best_i:] + q[:best_i]


def _fillet_convex_poly_2d_subdivided(
    pts_ccw: Sequence[tuple[float, float]],
    corner_r: float,
    *,
    corner_segs: int = 6,
    edge_subdivs: int = 6,
) -> list[tuple[float, float]]:
    """Round every corner of a CCW convex 2D quad with circular arcs and subdivide straight sides."""
    pts = _canonical_ccw_quad_2d(pts_ccw)
    n = len(pts)
    arcs: list[list[tuple[float, float]]] = []
    for i in range(n):
        p_prev = pts[(i - 1) % n]
        p_cur = pts[i]
        p_next = pts[(i + 1) % n]

        v0x, v0y = p_prev[0] - p_cur[0], p_prev[1] - p_cur[1]
        v1x, v1y = p_next[0] - p_cur[0], p_next[1] - p_cur[1]
        l0, l1 = math.hypot(v0x, v0y), math.hypot(v1x, v1y)
        u0x, u0y = v0x / max(l0, 1e-8), v0y / max(l0, 1e-8)
        u1x, u1y = v1x / max(l1, 1e-8), v1y / max(l1, 1e-8)

        dot = max(-0.999, min(0.999, u0x * u1x + u0y * u1y))
        half_a = 0.5 * math.acos(dot)
        tan_h = max(1e-4, math.tan(half_a))
        sin_h = max(1e-4, math.sin(half_a))

        d_tan = min(corner_r / tan_h, 0.42 * min(l0, l1))
        r_eff = d_tan * tan_h

        t0 = (p_cur[0] + d_tan * u0x, p_cur[1] + d_tan * u0y)
        t1 = (p_cur[0] + d_tan * u1x, p_cur[1] + d_tan * u1y)

        bx, by = u0x + u1x, u0y + u1y
        bl = max(1e-8, math.hypot(bx, by))
        ox = p_cur[0] + (r_eff / sin_h) * (bx / bl)
        oy = p_cur[1] + (r_eff / sin_h) * (by / bl)

        a0 = math.atan2(t0[1] - oy, t0[0] - ox)
        a1 = math.atan2(t1[1] - oy, t1[0] - ox)
        da = (a1 - a0) % (2.0 * math.pi)
        if da > math.pi:
            da -= 2.0 * math.pi

        arcs.append(
            [
                (ox + r_eff * math.cos(a0 + da * (k / float(corner_segs))), oy + r_eff * math.sin(a0 + da * (k / float(corner_segs))))
                for k in range(corner_segs + 1)
            ]
        )

    loop: list[tuple[float, float]] = []
    for i in range(n):
        loop.extend(arcs[i])
        p_a = arcs[i][-1]
        p_b = arcs[(i + 1) % n][0]
        for m in range(1, edge_subdivs + 1):
            t = m / float(edge_subdivs + 1)
            loop.append((p_a[0] + t * (p_b[0] - p_a[0]), p_a[1] + t * (p_b[1] - p_a[1])))
    return loop


def _subdivide_quad_for_hole_matched(
    quad_ccw: Sequence[tuple[float, float]],
    *,
    corner_segs: int = 6,
    edge_subdivs: int = 6,
) -> list[tuple[float, float]]:
    """Build a CCW outer quad perimeter matching ``_fillet_convex_poly_2d_subdivided`` 1:1 with zero twist."""
    pts = _canonical_ccw_quad_2d(quad_ccw)
    half = corner_segs // 2
    after = corner_segs - half
    loop: list[tuple[float, float]] = []
    for i in range(4):
        p_prev = pts[(i - 1) % 4]
        p_cur = pts[i]
        p_next = pts[(i + 1) % 4]
        for k in range(half):
            t = 0.85 + 0.11 * (k / float(max(1, half - 1))) if half > 1 else 0.90
            loop.append((p_prev[0] + t * (p_cur[0] - p_prev[0]), p_prev[1] + t * (p_cur[1] - p_prev[1])))
        loop.append(p_cur)
        for k in range(after):
            t = 0.04 + 0.11 * (k / float(max(1, after - 1))) if after > 1 else 0.10
            loop.append((p_cur[0] + t * (p_next[0] - p_cur[0]), p_cur[1] + t * (p_next[1] - p_cur[1])))
        for m in range(1, edge_subdivs + 1):
            t = 0.15 + 0.70 * (m / float(edge_subdivs + 1))
            loop.append((p_cur[0] + t * (p_next[0] - p_cur[0]), p_cur[1] + t * (p_next[1] - p_cur[1])))
    return loop


def _az_z_to_uv(az_z: Sequence[tuple[float, float]], r_ref: float) -> list[tuple[float, float]]:
    """Convert ``(az_deg, z)`` pairs to developed-cylinder 2D ``(u_arc, z)`` coordinates in meters."""
    return [(r_ref * math.radians(az_deg), z) for az_deg, z in az_z]


def _uv_to_cyl_vec(u_arc: float, z: float, r_layer: float, r_ref: float) -> Vector:
    az = u_arc / r_ref
    return Vector((r_layer * math.sin(az), r_layer * math.cos(az), z))


def _clip_poly_x_slab(
    poly: Sequence[tuple[float, float]],
    x_min: float,
    x_max: float,
) -> list[tuple[float, float]]:
    """Sutherland-Hodgman clip a convex 2D polygon against ``x_min <= x <= x_max``."""
    def _clip_side(pts: list[tuple[float, float]], keep_fn, x_val: float) -> list[tuple[float, float]]:
        if not pts:
            return []
        out: list[tuple[float, float]] = []
        prev = pts[-1]
        prev_in = keep_fn(prev[0])
        for cur in pts:
            cur_in = keep_fn(cur[0])
            if cur_in:
                if not prev_in:
                    t = (x_val - prev[0]) / max(abs(cur[0] - prev[0]), 1e-12) * (1.0 if cur[0] >= prev[0] else -1.0)
                    out.append((x_val, prev[1] + t * (cur[1] - prev[1])))
                out.append(cur)
            elif prev_in:
                t = (x_val - prev[0]) / max(abs(cur[0] - prev[0]), 1e-12) * (1.0 if cur[0] >= prev[0] else -1.0)
                out.append((x_val, prev[1] + t * (cur[1] - prev[1])))
            prev, prev_in = cur, cur_in
        return out

    pts = _clip_side(list(poly), lambda x: x >= x_min - 1e-9, x_min)
    pts = _clip_side(pts, lambda x: x <= x_max + 1e-9, x_max)
    clean: list[tuple[float, float]] = []
    for pt in pts:
        if not clean or math.hypot(pt[0] - clean[-1][0], pt[1] - clean[-1][1]) > 1e-5:
            clean.append(pt)
    if len(clean) >= 2 and math.hypot(clean[0][0] - clean[-1][0], clean[0][1] - clean[-1][1]) <= 1e-5:
        clean.pop()
    return clean


def _add_cyl_curved_glass_pane(
    bm_glass: bmesh.types.BMesh,
    glass_loop_uv: Sequence[tuple[float, float]],
    *,
    r_front: float,
    r_back: float,
    r_ref: float,
    mat_idx: int = 0,
    n_rings: int = 6,
) -> None:
    """Build a 100% manifold concentric-quad curved cylindrical optical glass pane.

    Uses smooth radial-inset quad rings projected onto exact ``r_front`` / ``r_back`` with
    explicit outward/inward winding (zero N-gons, zero T-junctions, zero flipped triangles).
    """
    pts = list(glass_loop_uv)
    if _poly_signed_area_2d(pts) < 0.0:
        pts.reverse()
    n = len(pts)
    if n < 3:
        return

    uc = sum(pt[0] for pt in pts) / float(n)
    zc = sum(pt[1] for pt in pts) / float(n)

    # Concentric smooth quad rings from perimeter (s=1.0) inward to s=0.14 + smooth center hub
    scales = [1.0 - (k / float(n_rings)) * 0.86 for k in range(n_rings)]
    f_rings: list[list[bmesh.types.BMVert]] = []
    b_rings: list[list[bmesh.types.BMVert]] = []
    for s in scales:
        fr: list[bmesh.types.BMVert] = []
        br: list[bmesh.types.BMVert] = []
        for u, z in pts:
            uu = uc + (u - uc) * s
            zz = zc + (z - zc) * s
            fr.append(bm_glass.verts.new(_uv_to_cyl_vec(uu, zz, r_front, r_ref)))
            br.append(bm_glass.verts.new(_uv_to_cyl_vec(uu, zz, r_back, r_ref)))
        f_rings.append(fr)
        b_rings.append(br)

    vf_ctr = bm_glass.verts.new(_uv_to_cyl_vec(uc, zc, r_front, r_ref))
    vb_ctr = bm_glass.verts.new(_uv_to_cyl_vec(uc, zc, r_back, r_ref))

    # NOTE: In (u_arc, z) mapped to (r*sin(u/R), r*cos(u/R), z), +u is clockwise around +Z
    # when viewed from +Z, so a CCW loop in (u, z) winds CLOCKWISE when viewed from outside (+R)!
    # Reversing front loop order gives exact outward (+R) normals; unreversed back gives inward (-R).
    created: list[bmesh.types.BMFace] = []
    for k in range(n_rings - 1):
        r0f, r1f = f_rings[k], f_rings[k + 1]
        r0b, r1b = b_rings[k], b_rings[k + 1]
        for i in range(n):
            j = (i + 1) % n
            try:
                created.append(bm_glass.faces.new([r0f[j], r0f[i], r1f[i], r1f[j]]))
            except ValueError:
                pass
            try:
                created.append(bm_glass.faces.new([r0b[i], r0b[j], r1b[j], r1b[i]]))
            except ValueError:
                pass

    # Smooth center hub triangle fan
    f_in, b_in = f_rings[-1], b_rings[-1]
    for i in range(n):
        j = (i + 1) % n
        try:
            created.append(bm_glass.faces.new([f_in[j], f_in[i], vf_ctr]))
        except ValueError:
            pass
        try:
            created.append(bm_glass.faces.new([b_in[i], b_in[j], vb_ctr]))
        except ValueError:
            pass

    # Outer thickness rim sealing front and back sheets into a watertight closed solid
    f_out, b_out = f_rings[0], b_rings[0]
    for i in range(n):
        j = (i + 1) % n
        try:
            created.append(bm_glass.faces.new([f_out[i], f_out[j], b_out[j], b_out[i]]))
        except ValueError:
            pass

    set_faces_mat(created, mat_idx)


def _add_cyl_window_casting(
    bm_frame: bmesh.types.BMesh,
    bm_glass: bmesh.types.BMesh,
    wq: WindowQuad,
    *,
    r_hull: float,
    bezel_protrude: float,
    glass_inset: float,
    corner_r_inner: float,
    mullion_width: float = 0.032,
    corner_segs: int = 6,
    edge_subdivs: int = 6,
    mat_gunmetal: int = 0,
    mat_gunmetal_dark: int = 1,
    mat_rubber: int = 2,
    mat_bolt: int = 3,
    mat_glass: int = 0,
) -> None:
    """Build one slim ReStock/Nertea hull-conforming dark-gunmetal window bezel & shallow curved pane.

    Radial cross-section relative to ``r_hull = 1.875 m`` (zero indented pocket!):
      - Outer flange overlaps white cylinder aperture by 14 mm (seated inside skin to ``-12 mm``)
      - Crisp 45 deg outer bevel rising smoothly to slim ``+14 mm`` cast bezel crown
      - Shallow ``22 mm`` glass recess below crown (``r_glass = r_hull - 8 mm = 1.867 m``)
      - Flat-black EPDM elastomer perimeter seal + subtle recessed bezel crown fasteners
      - Clean 80 mm inner tunnel & slim IVA interior trim collar at ``R = 1.787..1.795 m``.
    """
    base_uv = _canonical_ccw_quad_2d(_az_z_to_uv(wq.az_z_corners, r_hull))
    r_out_flange = corner_r_inner + mullion_width + 0.014
    dr_top = bezel_protrude                        # +0.014 m above white hull
    dr_glass = bezel_protrude - glass_inset        # -0.008 m (22 mm shallow inset below crown!)

    def _ring(inset: float, dr: float) -> list[Vector]:
        r_eff = max(0.012, r_out_flange - (inset + 0.014))
        poly = _offset_convex_poly_2d(base_uv, inset)
        fil = _fillet_convex_poly_2d_subdivided(poly, r_eff, corner_segs=corner_segs, edge_subdivs=edge_subdivs)
        return [_uv_to_cyl_vec(u, z, r_hull + dr, r_hull) for u, z in fil]

    # 1. Closed manifold hull-conforming dark-gunmetal bezel + finished IVA inner trim collar
    cast_profile = [
        (-0.014, -0.012),             # 0: seated inside white cylinder skin (zero light leak)
        (-0.014, +0.001),             # 1: kisses R = 1.875 m white hull cleanly
        (-0.002, dr_top),             # 2: crisp 45 deg outer chamfer crest (+14 mm)
        (+0.018, dr_top),             # 3: slim 20 mm gunmetal bezel crown
        (+0.025, dr_top - 0.008),     # 4: crisp inner reveal chamfer
        (+0.028, dr_glass + 0.001),   # 5: shallow glass seat shoulder
        (+0.028, -0.088),             # 6: 80 mm deep inner window tunnel into IVA (R = 1.787 m)
        (-0.012, -0.088),             # 7: interior IVA trim collar lip
        (-0.012, -0.078),             # 8: interior IVA collar return into Core_NosePanels
        (-0.004, -0.074),             # 9: outer tunnel barrel backing
    ]
    cast_rings = [_ring(ins, dr) for ins, dr in cast_profile]
    cast_mats = [
        mat_gunmetal,
        mat_gunmetal,
        mat_gunmetal,
        mat_gunmetal_dark,
        mat_gunmetal_dark,
        mat_gunmetal_dark,
        mat_gunmetal,
        mat_gunmetal,
        mat_gunmetal_dark,
        mat_gunmetal_dark,
    ]
    _bridge_closed_rings(bm_frame, cast_rings, closed_profile=True, mat_indices=cast_mats)

    # 2. Separate closed flat-black EPDM elastomer glass gasket ring
    gasket_profile = [
        (+0.026, dr_glass + 0.005),
        (+0.036, dr_glass + 0.004),
        (+0.038, dr_glass - 0.003),
        (+0.038, dr_glass - 0.014),
        (+0.027, dr_glass - 0.014),
    ]
    gasket_rings = [_ring(ins, dr) for ins, dr in gasket_profile]
    _bridge_closed_rings(bm_frame, gasket_rings, closed_profile=True, default_mat=mat_rubber)

    # 3. Restrained recessed micro-fasteners arrayed cleanly along the curved gunmetal bezel crown
    bolt_poly = _offset_convex_poly_2d(base_uv, +0.008)
    for i in range(4):
        p0 = bolt_poly[i]
        p1 = bolt_poly[(i + 1) % 4]
        elen = math.hypot(p1[0] - p0[0], p1[1] - p0[1])
        n_bolts = max(2, min(4, int(round(elen / 0.24))))
        for k in range(n_bolts):
            u_t = 0.22 + 0.56 * (k / float(max(1, n_bolts - 1))) if n_bolts > 1 else 0.5
            bu = p0[0] + u_t * (p1[0] - p0[0])
            bz = p0[1] + u_t * (p1[1] - p0[1])
            az = bu / r_hull
            sa, ca = math.sin(az), math.cos(az)
            en = Vector((sa, ca, 0.0))
            eu = Vector((ca, -sa, 0.0))
            ev = Vector((0.0, 0.0, 1.0))
            rot_b = Matrix(
                (
                    (eu.x, ev.x, en.x, 0.0),
                    (eu.y, ev.y, en.y, 0.0),
                    (eu.z, ev.z, en.z, 0.0),
                    (0.0, 0.0, 0.0, 1.0),
                )
            )
            wp = _uv_to_cyl_vec(bu, bz, r_hull + dr_top + 0.0005, r_hull)
            add_cyl(
                bm_frame, 0.0046, 0.0044, 0.0038,
                center=(wp.x, wp.y, wp.z), segments=6, rot_mat=rot_b, mat_idx=mat_bolt,
            )

    # 4. Smooth curved cylindrical glass pane (22 mm shallow uniform inset below bezel crown)
    glass_uv = _fillet_convex_poly_2d_subdivided(
        _offset_convex_poly_2d(base_uv, +0.032),
        max(0.012, corner_r_inner),
        corner_segs=corner_segs,
        edge_subdivs=edge_subdivs,
    )
    _add_cyl_curved_glass_pane(
        bm_glass,
        glass_uv,
        r_front=r_hull + dr_glass,
        r_back=r_hull + dr_glass - 0.010,
        r_ref=r_hull,
        mat_idx=mat_glass,
        n_rings=6,
    )


def _add_cyl_panel_with_rounded_hole(
    bm: bmesh.types.BMesh,
    outer_az_z: Sequence[tuple[float, float]],
    hole_az_z: Sequence[tuple[float, float]],
    *,
    r_in: float,
    r_out: float,
    r_ref: float,
    hole_inset: float = 0.002,
    hole_corner_r: float = 0.068,
    corner_segs: int = 6,
    edge_subdivs: int = 6,
    mat_outer: int = 0,
    mat_inner: int = 0,
    mat_edge: int = 0,
    mat_hole_wall: int = 2,
) -> None:
    """Build a watertight curved cylindrical hull tile with an exact rounded window cutout."""
    outer_uv = _canonical_ccw_quad_2d(_az_z_to_uv(outer_az_z, r_ref))
    hole_uv = _canonical_ccw_quad_2d(_az_z_to_uv(hole_az_z, r_ref))

    out_loop = _subdivide_quad_for_hole_matched(outer_uv, corner_segs=corner_segs, edge_subdivs=edge_subdivs)
    in_loop = _fillet_convex_poly_2d_subdivided(
        _offset_convex_poly_2d(hole_uv, hole_inset),
        max(0.012, hole_corner_r),
        corner_segs=corner_segs,
        edge_subdivs=edge_subdivs,
    )

    v_of = [bm.verts.new(_uv_to_cyl_vec(u, z, r_out, r_ref)) for u, z in out_loop]
    v_ob = [bm.verts.new(_uv_to_cyl_vec(u, z, r_in, r_ref)) for u, z in out_loop]
    v_if = [bm.verts.new(_uv_to_cyl_vec(u, z, r_out, r_ref)) for u, z in in_loop]
    v_ib = [bm.verts.new(_uv_to_cyl_vec(u, z, r_in, r_ref)) for u, z in in_loop]

    n_pts = len(out_loop)
    created: list[bmesh.types.BMFace] = []
    for i in range(n_pts):
        j = (i + 1) % n_pts
        for vs, m_idx in (
            ([v_of[i], v_of[j], v_if[j], v_if[i]], mat_outer),
            ([v_ib[i], v_ib[j], v_ob[j], v_ob[i]], mat_inner),
            ([v_ob[i], v_ob[j], v_of[j], v_of[i]], mat_edge),
            ([v_if[i], v_if[j], v_ib[j], v_ib[i]], mat_hole_wall),
        ):
            try:
                f = bm.faces.new(vs)
                f.material_index = m_idx
                created.append(f)
            except ValueError:
                pass
    if created:
        bmesh.ops.recalc_face_normals(bm, faces=created)


def _add_cyl_solid_quad_panel(
    bm: bmesh.types.BMesh,
    quad_az_z: Sequence[tuple[float, float]],
    *,
    r_in: float,
    r_out: float,
    r_ref: float,
    segs_u: int = 8,
    segs_v: int = 4,
    mat_outer: int = 0,
    mat_inner: int = 0,
    mat_edge: int = 0,
) -> None:
    """Build a watertight subdivided curved cylindrical quad tile (supports diagonal A-pillar edges)."""
    q = _canonical_ccw_quad_2d(_az_z_to_uv(quad_az_z, r_ref))
    bl, br, tr, tl = q[0], q[1], q[2], q[3]

    def _eval(s: float, t: float) -> tuple[float, float]:
        bot = (bl[0] + s * (br[0] - bl[0]), bl[1] + s * (br[1] - bl[1]))
        top = (tl[0] + s * (tr[0] - tl[0]), tl[1] + s * (tr[1] - tl[1]))
        return (bot[0] + t * (top[0] - bot[0]), bot[1] + t * (top[1] - bot[1]))

    g_out: list[list[bmesh.types.BMVert]] = []
    g_in: list[list[bmesh.types.BMVert]] = []
    for iv in range(segs_v + 1):
        t = iv / float(segs_v)
        ro: list[bmesh.types.BMVert] = []
        ri: list[bmesh.types.BMVert] = []
        for iu in range(segs_u + 1):
            s = iu / float(segs_u)
            u, z = _eval(s, t)
            ro.append(bm.verts.new(_uv_to_cyl_vec(u, z, r_out, r_ref)))
            ri.append(bm.verts.new(_uv_to_cyl_vec(u, z, r_in, r_ref)))
        g_out.append(ro)
        g_in.append(ri)

    created: list[bmesh.types.BMFace] = []
    for iv in range(segs_v):
        for iu in range(segs_u):
            try:
                f = bm.faces.new([g_out[iv][iu], g_out[iv][iu + 1], g_out[iv + 1][iu + 1], g_out[iv + 1][iu]])
                f.material_index = mat_outer
                created.append(f)
            except ValueError:
                pass
            try:
                f = bm.faces.new([g_in[iv][iu + 1], g_in[iv][iu], g_in[iv + 1][iu], g_in[iv + 1][iu + 1]])
                f.material_index = mat_inner
                created.append(f)
            except ValueError:
                pass

    # Cap all 4 perimeter sides
    for iu in range(segs_u):
        for vs in (
            [g_in[0][iu], g_in[0][iu + 1], g_out[0][iu + 1], g_out[0][iu]],
            [g_out[segs_v][iu], g_out[segs_v][iu + 1], g_in[segs_v][iu + 1], g_in[segs_v][iu]],
        ):
            try:
                f = bm.faces.new(vs)
                f.material_index = mat_edge
                created.append(f)
            except ValueError:
                pass
    for iv in range(segs_v):
        for vs in (
            [g_out[iv][0], g_in[iv][0], g_in[iv + 1][0], g_out[iv + 1][0]],
            [g_in[iv][segs_u], g_out[iv][segs_u], g_out[iv + 1][segs_u], g_in[iv + 1][segs_u]],
        ):
            try:
                f = bm.faces.new(vs)
                f.material_index = mat_edge
                created.append(f)
            except ValueError:
                pass

    if created:
        bmesh.ops.recalc_face_normals(bm, faces=created)


def _build_front_window_bands_into(
    bm: bmesh.types.BMesh,
    p: Mk3LanderParams,
    windows: dict[str, WindowQuad],
    *,
    az_edge_deg: float,
    r_in: float,
    r_out: float,
    z_band: float,
    z_bar0: float,
    z_bar1: float,
    include_lower_band: bool,
    mat_outer: int,
    mat_alt: int,
    mat_inner: int,
    mat_seam: int,
    mat_hole_wall: int,
) -> None:
    """Populate the smooth continuous ``R = r_out`` front cylinder arc with all 5 rounded window apertures."""
    r_ref = p.lander_radius
    z_c0 = -0.545  # Lower chin window band bottom (30 mm below z_chin_bot = -0.515)
    z_c1 = -0.125  # Lower chin window band top (30 mm above z_chin_top = -0.155)
    z_u0 = +0.025  # Upper cockpit window band bottom (30 mm below z_brow_bot = +0.055)
    z_u1 = +0.595  # Upper cockpit window band top (35 mm above z_brow_top = +0.560)

    # 1. Lower thermal accent band (Z = -0.840..-0.745) + Chin LED band (Z = -0.745..-0.545)
    if include_lower_band:
        _add_clean_barrel_panel(
            bm, -az_edge_deg, +az_edge_deg, z_bar0, z_band - 0.002,
            r_inner=r_in, r_outer=r_out, segments=36, cap_start=False, cap_end=False,
            mat_outer=mat_alt, mat_seam=mat_seam,
        )
        add_hollow_ring(
            bm, r_in, r_out - 0.006, z_band - 0.003, z_band + 0.003,
            segments=36, az_start_deg=-az_edge_deg + 0.14, az_end_deg=+az_edge_deg - 0.14, mat_idx=mat_seam,
        )
        _add_cyl_solid_quad_panel(
            bm, [(-az_edge_deg, z_band + 0.002), (+az_edge_deg, z_band + 0.002), (+az_edge_deg, z_c0), (-az_edge_deg, z_c0)],
            r_in=r_in, r_out=r_out, r_ref=r_ref, segs_u=36, segs_v=3,
            mat_outer=mat_outer, mat_inner=mat_inner, mat_edge=mat_outer,
        )
    else:
        _add_cyl_solid_quad_panel(
            bm, [(-az_edge_deg, z_bar0), (+az_edge_deg, z_bar0), (+az_edge_deg, z_c0), (-az_edge_deg, z_c0)],
            r_in=r_in, r_out=r_out, r_ref=r_ref, segs_u=36, segs_v=4,
            mat_outer=mat_outer, mat_inner=mat_inner, mat_edge=mat_inner,
        )

    # 2. Lower touchdown port band (Z = -0.545..-0.125) with exact cutouts for port_chin & stbd_chin
    _add_cyl_solid_quad_panel(
        bm, [(-az_edge_deg, z_c0), (-22.5, z_c0), (-22.5, z_c1), (-az_edge_deg, z_c1)],
        r_in=r_in, r_out=r_out, r_ref=r_ref, segs_u=10, segs_v=4,
        mat_outer=mat_outer, mat_inner=mat_inner, mat_edge=mat_outer,
    )
    _add_cyl_panel_with_rounded_hole(
        bm, [(-22.5, z_c0), (-4.0, z_c0), (-4.0, z_c1), (-22.5, z_c1)], windows["port_chin"].az_z_corners,
        r_in=r_in, r_out=r_out, r_ref=r_ref, hole_inset=0.002, hole_corner_r=0.056,
        mat_outer=mat_outer, mat_inner=mat_inner, mat_edge=mat_outer, mat_hole_wall=mat_hole_wall,
    )
    _add_cyl_solid_quad_panel(
        bm, [(-4.0, z_c0), (+4.0, z_c0), (+4.0, z_c1), (-4.0, z_c1)],
        r_in=r_in, r_out=r_out, r_ref=r_ref, segs_u=6, segs_v=4,
        mat_outer=mat_outer, mat_inner=mat_inner, mat_edge=mat_outer,
    )
    _add_cyl_panel_with_rounded_hole(
        bm, [(+4.0, z_c0), (+22.5, z_c0), (+22.5, z_c1), (+4.0, z_c1)], windows["stbd_chin"].az_z_corners,
        r_in=r_in, r_out=r_out, r_ref=r_ref, hole_inset=0.002, hole_corner_r=0.056,
        mat_outer=mat_outer, mat_inner=mat_inner, mat_edge=mat_outer, mat_hole_wall=mat_hole_wall,
    )
    _add_cyl_solid_quad_panel(
        bm, [(+22.5, z_c0), (+az_edge_deg, z_c0), (+az_edge_deg, z_c1), (+22.5, z_c1)],
        r_in=r_in, r_out=r_out, r_ref=r_ref, segs_u=10, segs_v=4,
        mat_outer=mat_outer, mat_inner=mat_inner, mat_edge=mat_outer,
    )

    # 3. Clean horizontal beltline band (Z = -0.125..+0.025)
    _add_cyl_solid_quad_panel(
        bm, [(-az_edge_deg, z_c1), (+az_edge_deg, z_c1), (+az_edge_deg, z_u0), (-az_edge_deg, z_u0)],
        r_in=r_in, r_out=r_out, r_ref=r_ref, segs_u=36, segs_v=2,
        mat_outer=mat_outer, mat_inner=mat_inner, mat_edge=mat_outer,
    )

    # 4. Upper 3-pane cockpit window band (Z = +0.025..+0.580) following exact diagonal A-pillar seams
    _add_cyl_solid_quad_panel(
        bm, [(-az_edge_deg, z_u0), (-39.0, z_u0), (-37.5, z_u1), (-az_edge_deg, z_u1)],
        r_in=r_in, r_out=r_out, r_ref=r_ref, segs_u=4, segs_v=4,
        mat_outer=mat_outer, mat_inner=mat_inner, mat_edge=mat_outer,
    )
    _add_cyl_panel_with_rounded_hole(
        bm, [(-39.0, z_u0), (-14.7, z_u0), (-12.7, z_u1), (-37.5, z_u1)], windows["port_brow"].az_z_corners,
        r_in=r_in, r_out=r_out, r_ref=r_ref, hole_inset=0.002, hole_corner_r=0.064,
        mat_outer=mat_outer, mat_inner=mat_inner, mat_edge=mat_outer, mat_hole_wall=mat_hole_wall,
    )
    _add_cyl_panel_with_rounded_hole(
        bm, [(-14.7, z_u0), (+14.7, z_u0), (+12.7, z_u1), (-12.7, z_u1)], windows["center_brow"].az_z_corners,
        r_in=r_in, r_out=r_out, r_ref=r_ref, hole_inset=0.002, hole_corner_r=0.068,
        mat_outer=mat_outer, mat_inner=mat_inner, mat_edge=mat_outer, mat_hole_wall=mat_hole_wall,
    )
    _add_cyl_panel_with_rounded_hole(
        bm, [(+14.7, z_u0), (+39.0, z_u0), (+37.5, z_u1), (+12.7, z_u1)], windows["stbd_brow"].az_z_corners,
        r_in=r_in, r_out=r_out, r_ref=r_ref, hole_inset=0.002, hole_corner_r=0.064,
        mat_outer=mat_outer, mat_inner=mat_inner, mat_edge=mat_outer, mat_hole_wall=mat_hole_wall,
    )
    _add_cyl_solid_quad_panel(
        bm, [(+39.0, z_u0), (+az_edge_deg, z_u0), (+az_edge_deg, z_u1), (+37.5, z_u1)],
        r_in=r_in, r_out=r_out, r_ref=r_ref, segs_u=4, segs_v=4,
        mat_outer=mat_outer, mat_inner=mat_inner, mat_edge=mat_outer,
    )

    # 5. Smooth upper brow crown band (Z = +0.580..z_bar1)
    _add_cyl_solid_quad_panel(
        bm, [(-az_edge_deg, z_u1), (+az_edge_deg, z_u1), (+az_edge_deg, z_bar1), (-az_edge_deg, z_bar1)],
        r_in=r_in, r_out=r_out, r_ref=r_ref, segs_u=36, segs_v=3,
        mat_outer=mat_outer, mat_inner=mat_inner, mat_edge=mat_outer,
    )

    # Weld internal tile boundaries cleanly so smooth cylindrical shading flows continuously!
    bmesh.ops.remove_doubles(bm, verts=list(bm.verts), dist=0.0005)
    bmesh.ops.recalc_face_normals(bm, faces=list(bm.faces))


# ---------------------------------------------------------------------------
# 1. Hull-Conforming ReStock 3+2 Lander Windows & Inner Pressure Vessel (Core_Shared)
# ---------------------------------------------------------------------------


def _build_shared_glasshouse_and_core(
    p: Mk3LanderParams,
    c: ZoneContracts,
    mats: dict[str, bpy.types.Material],
    coll: bpy.types.Collection,
) -> dict[str, bpy.types.Object]:
    windows = compute_window_quads(p)

    # 1A & 1B: Slim Hull-Conforming Dark-Gunmetal Cast Window Bezels + Shallow Curved Optical Glass
    bm_frames = bmesh.new()
    bm_glass = bmesh.new()

    corner_radii = {
        "center_brow": 0.052,
        "port_brow": 0.048,
        "stbd_brow": 0.048,
        "port_chin": 0.042,
        "stbd_chin": 0.042,
    }
    for wname, wq in windows.items():
        _add_cyl_window_casting(
            bm_frames,
            bm_glass,
            wq,
            r_hull=p.lander_radius,
            bezel_protrude=p.window_bezel_protrude,
            glass_inset=p.window_glass_inset,
            corner_r_inner=corner_radii[wname],
            mullion_width=0.032 if "brow" in wname else 0.028,
            corner_segs=6,
            edge_subdivs=6,
            mat_gunmetal=0,
            mat_gunmetal_dark=1,
            mat_rubber=2,
            mat_bolt=3,
            mat_glass=0,
        )

    obj_frames = finalize_mesh(
        "Core_WindowFrames",
        bm_frames,
        coll,
        [mats["gunmetal"], mats["gunmetal_dark"], mats["rubber_seal"], mats["alu_satin"]],
        split_angle_deg=34.0,
    )
    obj_glass = finalize_mesh(
        "Core_WindowGlass",
        bm_glass,
        coll,
        [mats["window_glass"]],
        split_angle_deg=34.0,
    )

    # 1C: Watertight Curved Inner IVA Forward Bulkhead Liner (R = 1.792..1.812 m, 1:1 with all 5 windows!)
    bm_nose = bmesh.new()
    # Materials: 0=iva_console (clean slate interior wall), 1=gunmetal_dark, 2=gunmetal
    _build_front_window_bands_into(
        bm_nose,
        p,
        windows,
        az_edge_deg=c.nose_az_half_deg + 1.5,
        r_in=1.792,
        r_out=1.811,
        z_band=-0.745,
        z_bar0=c.iva_floor_min_z,
        z_bar1=c.iva_ceiling_max_z - 0.005,
        include_lower_band=False,
        mat_outer=1,
        mat_alt=1,
        mat_inner=0,
        mat_seam=1,
        mat_hole_wall=2,
    )
    obj_nose = finalize_mesh(
        "Core_NosePanels",
        bm_nose,
        coll,
        [mats["iva_console"], mats["gunmetal_dark"], mats["gunmetal"]],
        split_angle_deg=34.0,
    )

    # 1D: Watertight Inner Core_PressureVessel (CORE_LOFT_STATIONS & core_section_ring, R <= 1.825 m!)
    # Open at zenith FreeIva hatch bore & compact aft bulkhead strictly Y <= -1.610 m!
    bm_core = bmesh.new()
    # Materials: 0=white_hull, 1=gunmetal
    n_cpts = 48
    outer_rings: list[list[Vector]] = []
    inner_rings: list[list[Vector]] = []
    for y_st, ba in CORE_LOFT_STATIONS:
        ring = core_section_ring(y_st, p, blend_aft=ba, n_pts=n_cpts)
        o_ring: list[Vector] = []
        i_ring: list[Vector] = []
        for x, py, z in ring:
            # Strict R <= 1.825 m containment and Z strictly inside cabin shell [-0.895, +0.855]
            zc = max(p.core_belly_z, min(z, p.iva_ceiling_z + 0.025))
            o_ring.append(Vector((x, py, zc)))
            r_xz = math.hypot(x, zc)
            in_scale = max(0.82, (r_xz - 0.038) / max(r_xz, 1e-4))
            ix = x * in_scale
            iz = max(p.core_belly_z + 0.015, min(zc * in_scale, p.iva_ceiling_z - 0.005))
            i_ring.append(Vector((ix, py, iz)))
        outer_rings.append(o_ring)
        inner_rings.append(i_ring)

    bm_o = [[bm_core.verts.new(v) for v in r] for r in outer_rings]
    bm_i = [[bm_core.verts.new(v) for v in r] for r in inner_rings]
    core_faces: list[bmesh.types.BMFace] = []

    def _in_top_hatch(v0: Vector, v1: Vector, v2: Vector, v3: Vector) -> bool:
        ctr = 0.25 * (v0 + v1 + v2 + v3)
        return ctr.z > (p.iva_ceiling_z - 0.04) and math.hypot(ctr.x, ctr.y) < (p.top_hatch_radius + 0.018)

    for r_idx in range(len(CORE_LOFT_STATIONS) - 1):
        for i in range(n_cpts):
            j = (i + 1) % n_cpts
            if _in_top_hatch(
                outer_rings[r_idx][i], outer_rings[r_idx][j],
                outer_rings[r_idx + 1][j], outer_rings[r_idx + 1][i],
            ):
                continue
            for vs, m_idx in (
                ([bm_o[r_idx][i], bm_o[r_idx][j], bm_o[r_idx + 1][j], bm_o[r_idx + 1][i]], 0),
                ([bm_i[r_idx][j], bm_i[r_idx][i], bm_i[r_idx + 1][i], bm_i[r_idx + 1][j]], 1),
            ):
                try:
                    f = bm_core.faces.new(vs)
                    f.material_index = m_idx
                    core_faces.append(f)
                except ValueError:
                    pass

    # Close front & rear annular end-caps of the double-walled loft
    for r_end, flip in ((0, True), (len(CORE_LOFT_STATIONS) - 1, False)):
        for i in range(n_cpts):
            j = (i + 1) % n_cpts
            vs = (
                [bm_o[r_end][j], bm_o[r_end][i], bm_i[r_end][i], bm_i[r_end][j]]
                if flip
                else [bm_o[r_end][i], bm_o[r_end][j], bm_i[r_end][j], bm_i[r_end][i]]
            )
            try:
                f = bm_core.faces.new(vs)
                f.material_index = 1
                core_faces.append(f)
            except ValueError:
                pass
    bmesh.ops.recalc_face_normals(bm_core, faces=core_faces)

    # Top FreeIva hatch structural tunnel ring sealing zenith bore cleanly (Z = +0.825..+0.875)
    add_hollow_ring(
        bm_core, p.top_hatch_radius + 0.012, p.top_hatch_radius + 0.082,
        p.iva_ceiling_z - 0.005, c.z_barrel_top + 0.015, segments=48, mat_idx=1,
    )

    # Compact aft bulkhead surround strictly Y <= -1.610 m (Y in [-1.664, -1.612], gunmetal so zero white IVA leak!)
    # Leaves exact clean oblong aperture for aft EVA hatch (|X| < 0.420, Z in [-0.480, +0.520])
    aft_y_ctr = -1.638
    aft_y_thk = 0.052  # spans [-1.664, -1.612] -> 6 mm behind Y=-1.670 & strictly Y <= -1.610 m!
    hz_bot = c.aft_hatch_z_center - 0.5 * c.aft_hatch_h  # -0.480 m
    hz_top = c.aft_hatch_z_center + 0.5 * c.aft_hatch_h  # +0.520 m
    for side in (-1, +1):
        add_box(bm_core, (0.306, aft_y_thk, 1.560), center=(side * 0.577, aft_y_ctr, +0.020), mat_idx=1)
    add_box(bm_core, (0.860, aft_y_thk, 0.280), center=(0.0, aft_y_ctr, hz_top + 0.142), mat_idx=1)
    add_box(bm_core, (0.860, aft_y_thk, 0.280), center=(0.0, aft_y_ctr, hz_bot - 0.142), mat_idx=1)

    # Tapered structural belly pressure floor strictly inside R <= 1.75 m & below IVA footwell (-0.845 m)
    belly_poly = [
        (-0.56, -1.64), (+0.56, -1.64),
        (+1.05, -1.24), (+1.18, -0.55),
        (+1.18, +0.86), (+0.96, +1.36),
        (+0.52, +1.62), (-0.52, +1.62),
        (-0.96, +1.36), (-1.18, +0.86),
        (-1.18, -0.55), (-1.05, -1.24),
    ]
    add_poly_slab_z(bm_core, belly_poly, p.core_belly_z + 0.004, c.iva_floor_min_z - 0.008, mat_idx=1)

    obj_core = finalize_mesh(
        "Core_PressureVessel",
        bm_core,
        coll,
        [mats["white_hull"], mats["gunmetal"]],
        split_angle_deg=36.0,
    )

    return {
        "Core_WindowFrames": obj_frames,
        "Core_WindowGlass": obj_glass,
        "Core_NosePanels": obj_nose,
        "Core_PressureVessel": obj_core,
    }


# ---------------------------------------------------------------------------
# 2. Pure Squat 3.75 m Flat-Top Lander Outer Hull (LowerBarrel & UpperCrown)
# ---------------------------------------------------------------------------


def _add_clean_barrel_panel(
    bm: bmesh.types.BMesh,
    az0_deg: float,
    az1_deg: float,
    z0: float,
    z1: float,
    *,
    r_inner: float = 1.805,
    r_outer: float = 1.875,
    segments: int = 12,
    chamfer_z: float = 0.004,
    cap_start: bool = True,
    cap_end: bool = True,
    mat_outer: int = 0,
    mat_seam: int = 2,
) -> None:
    """Build a broad, clean uninterrupted ReStock-White curved hull panel with crisp perimeter bevels."""
    r_ch = r_outer - chamfer_z
    z0_c = z0 + chamfer_z
    z1_c = z1 - chamfer_z
    if z1_c <= z0_c + 0.004:
        add_hollow_ring(bm, r_inner, r_outer, z0, z1, segments=segments, az_start_deg=az0_deg, az_end_deg=az1_deg, mat_idx=mat_outer)
        return
    prof = [
        (r_inner, z0),
        (r_ch, z0),
        (r_outer, z0_c),
        (r_outer, z1_c),
        (r_ch, z1),
        (r_inner, z1),
    ]
    mats_span = [mat_seam, mat_outer, mat_outer, mat_outer, mat_seam, mat_seam]
    _add_arc_profile_sweep(
        bm, prof, az0_deg, az1_deg,
        segments=max(3, segments), span_mats=mats_span, cap_mat=mat_seam,
        cap_start=cap_start, cap_end=cap_end, default_mat=mat_outer,
    )


def _add_tight_rcs_pocket(
    bm: bmesh.types.BMesh,
    az_center_deg: float,
    c: ZoneContracts,
    *,
    r_outer: float = 1.875,
    mat_rim: int = 2,
    mat_floor: int = 3,
) -> None:
    """Build a tight vertical-walled RCS recess (`±5.0° × ±0.155 m`, `R_floor = 1.808 m`).

    Zero funnel moat, zero silver corner bosses — white R=1.875 m barrel runs continuously
    right under Zone 4's flush 0.340 m titanium RCS bezel!
    """
    r_fl = c.rcs_pocket_floor_r        # 1.808 m
    r_bk = r_fl - 0.036
    a_h = c.rcs_pocket_az_half_deg     # 5.0 deg
    z_h = c.rcs_pocket_z_half          # 0.155 m
    a_bk = a_h + 0.28
    z_bk = z_h + 0.009

    def _cyl(az_d: float, r: float, z: float) -> Vector:
        a = math.radians(az_d)
        return Vector((r * math.sin(a), r * math.cos(a), z))

    def _rect_loop(ah: float, zh: float, r: float) -> list[Vector]:
        n_arc, n_v = 8, 4
        top = [_cyl((az_center_deg - ah) + (2.0 * ah) * (k / float(n_arc)), r, +zh) for k in range(n_arc + 1)]
        right = [_cyl(az_center_deg + ah, r, +zh - (2.0 * zh) * (k / float(n_v))) for k in range(1, n_v)]
        bot = [_cyl((az_center_deg + ah) - (2.0 * ah) * (k / float(n_arc)), r, -zh) for k in range(n_arc + 1)]
        left = [_cyl(az_center_deg - ah, r, -zh + (2.0 * zh) * (k / float(n_v))) for k in range(1, n_v)]
        return top + right + bot + left

    loop_outer = _rect_loop(a_h, z_h, r_outer)
    loop_inner = _rect_loop(a_h, z_h, r_fl)
    loop_back_in = _rect_loop(a_bk, z_bk, r_fl - 0.008)
    loop_back_out = _rect_loop(a_bk, z_bk, r_outer - 0.008)

    _bridge_closed_rings(
        bm,
        [loop_outer, loop_inner, loop_back_in, loop_back_out],
        closed_profile=True,
        mat_indices=[mat_rim, mat_floor, mat_floor, mat_floor],
    )

    add_hollow_ring(
        bm, r_bk, r_fl, -z_h - 0.004, +z_h + 0.004,
        segments=8, az_start_deg=az_center_deg - a_h - 0.2, az_end_deg=az_center_deg + a_h + 0.2,
        mat_idx=mat_floor,
    )


def _build_lander_outer_hull(
    p: Mk3LanderParams,
    c: ZoneContracts,
    mats: dict[str, bpy.types.Material],
    coll: bpy.types.Collection,
) -> dict[str, bpy.types.Object]:
    lander_mats = [
        mats["white_hull"],       # 0: ReStock Aerospace White primary
        mats["white_panel_alt"],  # 1: Restrained ReStock accent band & locker border
        mats["gunmetal"],         # 2: Hard-anodized gunmetal collars & structural seams
        mats["gunmetal_dark"],    # 3: Dark recessed pockets & shadow gaps
        mats["alu_satin"],        # 4: Machined 7075 aluminum base mating flange
        mats["alu_bright"],       # 5: Recessed base collar hex bolts
    ]

    R = p.lander_radius             # 1.875 m
    z_bot = c.z_bottom              # -0.980 m
    z_fl_top = c.z_base_flange_top  # -0.865 m
    z_bar0 = c.z_barrel_bot         # -0.840 m
    z_split = c.z_section_cut       # +0.360 m
    z_bar1 = c.z_barrel_top         # +0.860 m
    z_band = -0.745                 # Intentional lower thermal accent band (-0.840..-0.745)

    bm_low = bmesh.new()
    bm_top = bmesh.new()

    # ------------------------------------------------------------------
    # 1. Clean Stepped 3.75 m Bolted Base Collar (Z = -0.980..-0.865 + dark transition to -0.840)
    # ------------------------------------------------------------------
    collar_profile = [
        (1.680, z_bot),              # 0: inner nadir step
        (R - 0.012, z_bot),          # 1: 45 deg bottom mating chamfer start
        (R, z_bot + 0.012),          # 2: outer 3.750 m 7075 flange bottom
        (R, z_bot + 0.022),          # 3: lower bolt-channel rim
        (R - 0.018, z_bot + 0.027),  # 4: recessed circumferential hex-bolt channel bottom
        (R - 0.018, z_bot + 0.053),  # 5: recessed circumferential hex-bolt channel top
        (R, z_bot + 0.058),          # 6: upper bolt-channel rim
        (R, z_bot + 0.068),          # 7: 7075 flange top rim
        (R - 0.012, z_bot + 0.080),  # 8: 45 deg top chamfer into dark gunmetal adapter
        (R - 0.008, z_bot + 0.084),  # 9: stepped gunmetal collar ring
        (R - 0.008, z_fl_top - 0.005),  # 10: stepped gunmetal collar top
        (R - 0.018, z_fl_top),       # 11: upper shadow step (-0.865)
        (R - 0.015, z_bar0),         # 12: dark transition belt to white barrel (-0.840 exact)
        (1.680, z_bar0),             # 13: inner return
    ]
    collar_mats = [4, 4, 4, 2, 3, 2, 4, 4, 2, 2, 3, 3, 3, 3]
    _add_arc_profile_sweep(bm_low, collar_profile, 0.0, 360.0, segments=96, span_mats=collar_mats, default_mat=4)

    # Solid nadir closure bulkhead (Z = -0.976..-0.865) with clean radial stiffening webs
    add_cyl(bm_low, 1.700, 1.700, 0.110, center=(0.0, 0.0, z_bot + 0.058), segments=64, mat_idx=3)
    add_hollow_ring(bm_low, 1.180, 1.240, z_bot + 0.004, z_bot + 0.020, segments=48, mat_idx=2)
    for k in range(8):
        az_w = math.radians(k * 45.0)
        add_box(
            bm_low, (0.042, 0.480, 0.020),
            center=(1.44 * math.sin(az_w), 1.44 * math.cos(az_w), z_bot + 0.012),
            rot_mat=Matrix.Rotation(-az_w, 4, "Z"), mat_idx=2,
        )

    # 32 recessed hex-socket bolts arrayed cleanly inside the base collar channel (Z = -0.940)
    z_bolt = z_bot + 0.040
    for i in range(32):
        az = math.radians(i * (360.0 / 32.0))
        rz = Matrix.Rotation(-az, 4, "Z")
        rx90 = rz @ Matrix.Rotation(math.radians(90.0), 4, "X")
        r_b = R - 0.012
        add_cyl(bm_low, 0.0115, 0.0115, 0.014, center=(r_b * math.sin(az), r_b * math.cos(az), z_bolt), segments=6, rot_mat=rx90, mat_idx=5)
        add_cyl(bm_low, 0.0055, 0.0055, 0.006, center=((r_b + 0.005) * math.sin(az), (r_b + 0.005) * math.cos(az), z_bolt), segments=6, rot_mat=rx90, mat_idx=3)

    # ------------------------------------------------------------------
    # 2. Four Broad Uninterrupted ReStock-White Corner Pillars + Tight Corner RCS Cutouts
    # ------------------------------------------------------------------
    nose_az = c.nose_az_half_deg         # 43.0 deg
    aft0, aft1 = c.aft_alcove_az_range   # (152.0, 208.0)
    aft_edge = aft0                      # 152.0 deg
    pillar_specs = (
        (+nose_az, c.locker_az_range_stbd[0], +54.0),
        (c.locker_az_range_stbd[1], +aft_edge, +126.0),
        (-aft_edge, c.locker_az_range_port[0], -126.0),
        (c.locker_az_range_port[1], -nose_az, -54.0),
    )
    z_rcs0 = -c.rcs_pocket_z_half        # -0.155 m
    z_rcs1 = +c.rcs_pocket_z_half        # +0.155 m
    r_shell_in = 1.808                   # Keeps pillar walls 100% clear of Zone 2 lockers & Zone 3 aft alcove!

    for a0, a1, az_rcs in pillar_specs:
        ap0 = az_rcs - c.rcs_pocket_az_half_deg
        ap1 = az_rcs + c.rcs_pocket_az_half_deg
        # Omit dark end-cap on the ±43 deg nose transition edges so zero coplanar Z-fighting occurs with white cheeks!
        c_start = abs(abs(a0) - nose_az) > 0.5
        c_end = abs(abs(a1) - nose_az) > 0.5
        g0 = a0 + (0.14 if not c_start else 0.0)
        g1 = a1 - (0.14 if not c_end else 0.0)

        # Subtle lower thermal accent band (Z = -0.840..-0.745, white_panel_alt)
        _add_clean_barrel_panel(bm_low, a0, a1, z_bar0, z_band - 0.002, r_inner=r_shell_in, r_outer=R, segments=12, cap_start=c_start, cap_end=c_end, mat_outer=1, mat_seam=2)
        add_hollow_ring(bm_low, r_shell_in, R - 0.006, z_band - 0.003, z_band + 0.003, segments=12, az_start_deg=g0, az_end_deg=g1, mat_idx=3)

        # Broad uninterrupted ReStock-White lower panel below RCS cutout (NO random mid-pillar splits!)
        _add_clean_barrel_panel(bm_low, a0, a1, z_band + 0.002, z_rcs0, r_inner=r_shell_in, r_outer=R, segments=12, cap_start=c_start, cap_end=c_end, mat_outer=0, mat_seam=2)

        # Tight RCS pocket band: continuous white barrel cheeks right up to ±5.0° × ±0.155 m!
        _add_clean_barrel_panel(bm_low, a0, ap0, z_rcs0, z_rcs1, r_inner=r_shell_in, r_outer=R, segments=6, cap_start=c_start, cap_end=True, mat_outer=0, mat_seam=2)
        _add_clean_barrel_panel(bm_low, ap1, a1, z_rcs0, z_rcs1, r_inner=r_shell_in, r_outer=R, segments=6, cap_start=True, cap_end=c_end, mat_outer=0, mat_seam=2)
        _add_tight_rcs_pocket(bm_low, az_rcs, c, r_outer=R, mat_rim=2, mat_floor=3)

        # Broad uninterrupted white panel up to real structural section-cut ring (Z = +0.360)
        _add_clean_barrel_panel(bm_low, a0, a1, z_rcs1, z_split - 0.003, r_inner=r_shell_in, r_outer=R, segments=12, cap_start=c_start, cap_end=c_end, mat_outer=0, mat_seam=2)
        add_hollow_ring(bm_low, r_shell_in, R - 0.006, z_split - 0.004, z_split, segments=12, az_start_deg=g0, az_end_deg=g1, mat_idx=3)
        add_hollow_ring(bm_top, r_shell_in, R - 0.006, z_split, z_split + 0.004, segments=12, az_start_deg=g0, az_end_deg=g1, mat_idx=3)

        # Broad uninterrupted UpperCrown white barrel panel (Z = +0.363..+0.860)
        _add_clean_barrel_panel(bm_top, a0, a1, z_split + 0.003, z_bar1, r_inner=r_shell_in, r_outer=R, segments=12, cap_start=c_start, cap_end=c_end, mat_outer=0, mat_seam=2)

        # Crisp recessed structural seam trim strictly at real feature borders (locker jambs & aft alcove edges)
        for az_edge_line in (a0, a1):
            if abs(abs(az_edge_line) - nose_az) < 0.5:
                continue  # Nose transition stays seamless white composite
            ar = math.radians(az_edge_line)
            rz = Matrix.Rotation(-ar, 4, "Z")
            add_box(
                bm_low, (0.016, 0.018, z_split - z_bar0 - 0.010),
                center=((R - 0.011) * math.sin(ar), (R - 0.011) * math.cos(ar), 0.5 * (z_bar0 + z_split)),
                rot_mat=rz, mat_idx=2,
            )
            add_box(
                bm_top, (0.016, 0.018, z_bar1 - z_split - 0.010),
                center=((R - 0.011) * math.sin(ar), (R - 0.011) * math.cos(ar), 0.5 * (z_split + z_bar1)),
                rot_mat=rz, mat_idx=2,
            )

    # ------------------------------------------------------------------
    # 3. Clean Side Locker Surrounds (with subtle white_panel_alt trim border) & Aft EVA Lintel
    # ------------------------------------------------------------------
    for a0, a1 in (c.locker_az_range_stbd, c.locker_az_range_port):
        # Lower sill fascia (Z = -0.840..-0.562): lower thermal accent band + clean white + trim border
        _add_clean_barrel_panel(bm_low, a0, a1, z_bar0, z_band - 0.002, r_inner=c.locker_back_x + 0.010, r_outer=R, segments=12, mat_outer=1, mat_seam=2)
        add_hollow_ring(bm_low, c.locker_back_x + 0.010, R - 0.006, z_band - 0.003, z_band + 0.003, segments=12, az_start_deg=a0, az_end_deg=a1, mat_idx=3)
        _add_clean_barrel_panel(bm_low, a0, a1, z_band + 0.002, -c.locker_half_z - 0.044, r_inner=c.locker_back_x + 0.010, r_outer=R, segments=12, mat_outer=0, mat_seam=2)
        # Subtle white_panel_alt locker sill trim border + crisp gunmetal seal lip
        _add_clean_barrel_panel(bm_low, a0, a1, -c.locker_half_z - 0.044, -c.locker_half_z - 0.002, r_inner=c.locker_back_x + 0.010, r_outer=R, segments=12, chamfer_z=0.002, mat_outer=1, mat_seam=2)
        add_hollow_ring(bm_low, R - 0.068, R - 0.004, -c.locker_half_z - 0.012, -c.locker_half_z - 0.002, segments=12, az_start_deg=a0, az_end_deg=a1, mat_idx=2)

        # Upper lintel fascia (Z = +0.562..+0.860): subtle white_panel_alt border + broad white lintel
        _add_clean_barrel_panel(bm_top, a0, a1, +c.locker_half_z + 0.002, +c.locker_half_z + 0.044, r_inner=c.locker_back_x + 0.010, r_outer=R, segments=12, chamfer_z=0.002, mat_outer=1, mat_seam=2)
        _add_clean_barrel_panel(bm_top, a0, a1, +c.locker_half_z + 0.044, z_bar1, r_inner=c.locker_back_x + 0.010, r_outer=R, segments=12, mat_outer=0, mat_seam=2)
        add_hollow_ring(bm_top, R - 0.068, R - 0.004, +c.locker_half_z + 0.002, +c.locker_half_z + 0.012, segments=12, az_start_deg=a0, az_end_deg=a1, mat_idx=2)

    # Aft EVA alcove upper lintel (152..208 deg, Z = +0.580..+0.860; Zone 3 owns hatch & alcove Z <= +0.580!)
    z_aft_lintel_bot = c.aft_hatch_z_center + 0.5 * c.aft_hatch_h + 0.060  # +0.580 m
    _add_clean_barrel_panel(bm_top, aft0, aft1, z_aft_lintel_bot + 0.002, z_bar1, r_inner=1.640, r_outer=R, segments=16, mat_outer=0, mat_seam=2)
    add_hollow_ring(bm_top, 1.645, R - 0.004, z_aft_lintel_bot + 0.002, z_aft_lintel_bot + 0.016, segments=16, az_start_deg=aft0, az_end_deg=aft1, mat_idx=2)

    # ------------------------------------------------------------------
    # 4. Seamless Continuous R = 1.875 m Forward Nose Cylinder (-43..+43 deg)
    #    ZERO indented pocket, ZERO cheek cliffs, ZERO protruding chin shelf!
    #    Split cleanly at Z = +0.360 m into LowerBarrel / UpperCrown via exact plane bisect!
    # ------------------------------------------------------------------
    windows = compute_window_quads(p)

    def _copy_bisected_front(dst_bm: bmesh.types.BMesh, *, keep_upper: bool) -> None:
        bm_tmp = bmesh.new()
        _build_front_window_bands_into(
            bm_tmp,
            p,
            windows,
            az_edge_deg=nose_az,
            r_in=1.812,
            r_out=R,
            z_band=z_band,
            z_bar0=z_bar0,
            z_bar1=z_bar1,
            include_lower_band=True,
            mat_outer=0,
            mat_alt=1,
            mat_inner=3,
            mat_seam=3,
            mat_hole_wall=2,
        )
        geom_all = list(bm_tmp.verts) + list(bm_tmp.edges) + list(bm_tmp.faces)
        res_cut = bmesh.ops.bisect_plane(
            bm_tmp,
            geom=geom_all,
            plane_co=Vector((0.0, 0.0, z_split)),
            plane_no=Vector((0.0, 0.0, 1.0)),
            clear_inner=keep_upper,
            clear_outer=not keep_upper,
        )
        cut_edges = [g for g in res_cut.get("geom_cut", ()) if isinstance(g, bmesh.types.BMEdge) and g.is_valid]
        if cut_edges:
            res_fill = bmesh.ops.edgeloop_fill(bm_tmp, edges=cut_edges)
            for f_cap in res_fill.get("faces", ()):
                if f_cap.is_valid:
                    f_cap.material_index = 2
        bmesh.ops.recalc_face_normals(bm_tmp, faces=list(bm_tmp.faces))
        vmap = {v: dst_bm.verts.new(v.co) for v in bm_tmp.verts}
        for f in bm_tmp.faces:
            try:
                nf = dst_bm.faces.new([vmap[v] for v in f.verts])
                nf.material_index = f.material_index
            except ValueError:
                pass
        bm_tmp.free()

    _copy_bisected_front(bm_low, keep_upper=False)
    _copy_bisected_front(bm_top, keep_upper=True)

    # ------------------------------------------------------------------
    # 5. Flush Clean / No RCS Blanking Cover Plates (B9PartSwitch: Clean / No RCS)
    # ------------------------------------------------------------------
    bm_blank = bmesh.new()
    blank_mats = [
        mats["white_hull"],     # 0: Flush ReStock White cover plate
        mats["gunmetal_dark"],  # 1: Recessed 2 mm perimeter panel seam gasket
        mats["alu_satin"],      # 2: Flush corner quarter-turn fasteners
    ]
    a_cov = c.rcs_pocket_az_half_deg - 0.04   # 4.96 deg (~1.3 mm clean seam gap inside ±5.00 deg cutout)
    z_cov = c.rcs_pocket_z_half - 0.002       # 0.153 m (2 mm clean seam gap inside ±0.155 m cutout)
    a_gask = c.rcs_pocket_az_half_deg + 0.04  # 5.04 deg backing gasket overlaps pocket edge cleanly
    z_gask = c.rcs_pocket_z_half + 0.001      # 0.156 m backing gasket prevents any dark gap/light leak
    for az_rcs in p.rcs_lander_azimuths_deg:
        # Recessed dark-gunmetal perimeter seam backing (R = 1.810..1.8720 m)
        add_hollow_ring(
            bm_blank, 1.810, R - 0.003, -z_gask, +z_gask,
            segments=8, az_start_deg=az_rcs - a_gask, az_end_deg=az_rcs + a_gask, mat_idx=1,
        )
        # Flush ReStock-White curved cover plate (R = 1.810..1.8750 m) with 2.5 mm perimeter seam bevel!
        _add_clean_barrel_panel(
            bm_blank, az_rcs - a_cov, az_rcs + a_cov, -z_cov, +z_cov,
            r_inner=1.810, r_outer=R, segments=8, chamfer_z=0.0025, mat_outer=0, mat_seam=1,
        )
        # 4 tiny flush satin-aluminum corner quarter-turn fasteners
        for s_az in (-3.85, +3.85):
            a_f = math.radians(az_rcs + s_az)
            rfz = Matrix.Rotation(-a_f, 4, "Z")
            rx90 = rfz @ Matrix.Rotation(math.radians(90.0), 4, "X")
            for s_z in (-0.118, +0.118):
                add_cyl(
                    bm_blank, 0.006, 0.0058, 0.004,
                    center=((R - 0.0022) * math.sin(a_f), (R - 0.0022) * math.cos(a_f), s_z),
                    segments=6, rot_mat=rx90, mat_idx=2,
                )

    obj_low = finalize_mesh("Lander_LowerBarrel", bm_low, coll, lander_mats, split_angle_deg=34.0)
    obj_top = finalize_mesh("Lander_UpperCrown", bm_top, coll, lander_mats, split_angle_deg=34.0)
    obj_blank = finalize_mesh("Lander_RCSBlankCovers", bm_blank, coll, blank_mats, split_angle_deg=34.0)
    return {
        "Lander_LowerBarrel": obj_low,
        "Lander_UpperCrown": obj_top,
        "Lander_RCSBlankCovers": obj_blank,
    }


# ---------------------------------------------------------------------------
# Public Zone 1 Entrypoint (Pure 3.75 m Flat-Top Squat Lander Can — 7 Objects)
# ---------------------------------------------------------------------------


def build_outer_shell(
    p: Mk3LanderParams = MK3_PARAMS,
    c: ZoneContracts = CONTRACTS,
    mats: dict[str, bpy.types.Material] | None = None,
    colls: dict[str, bpy.types.Collection] | None = None,
) -> dict[str, bpy.types.Object]:
    """Build all 7 Zone 1 Pure-Lander outer shell objects into ``Core_Shared`` & ``Variant_Lander``."""
    if mats is None or colls is None:
        raise ValueError("build_outer_shell requires shared mats and colls dicts")

    out: dict[str, bpy.types.Object] = {}
    out.update(_build_shared_glasshouse_and_core(p, c, mats, colls["Core_Shared"]))
    out.update(_build_lander_outer_hull(p, c, mats, colls["Variant_Lander"]))
    return out
