"""Pure-Python closed-form 3D kinematics solver for OOPS ALR Articulated Landing Rings.

Zero ``bpy`` dependency so the solver can be verified directly under ``.venv/bin/python``
and imported identically inside Blender 4.2 LTS.

Coordinate convention (native Blender Z-up; ``io_object_mu`` maps Z-up -> KSP Y-up):
  - Stack-node seam plane at ``Z = 0``.
  - Tank body extends upward along ``+Z`` with radius ``R = diameter / 2``.
  - Vacuum engine bell extends downward along ``-Z``.
  - Leg-local frame for azimuth ``phi``:
      * ``+x`` = radial outward from vessel centerline
      * ``+y`` = tangential counter-clockwise (+90 deg from +x)
      * ``+z`` = vertical upward
"""

from __future__ import annotations

from dataclasses import dataclass, replace
import math
from typing import Iterable

Vec3 = tuple[float, float, float]
Mat3 = tuple[Vec3, Vec3, Vec3]


def _add(a: Vec3, b: Vec3) -> Vec3:
    return (a[0] + b[0], a[1] + b[1], a[2] + b[2])


def _sub(a: Vec3, b: Vec3) -> Vec3:
    return (a[0] - b[0], a[1] - b[1], a[2] - b[2])


def _scale(a: Vec3, s: float) -> Vec3:
    return (a[0] * s, a[1] * s, a[2] * s)


def _dot(a: Vec3, b: Vec3) -> float:
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def _cross(a: Vec3, b: Vec3) -> Vec3:
    return (
        a[1] * b[2] - a[2] * b[1],
        a[2] * b[0] - a[0] * b[2],
        a[0] * b[1] - a[1] * b[0],
    )


def _norm(a: Vec3) -> float:
    return math.sqrt(a[0] * a[0] + a[1] * a[1] + a[2] * a[2])


def _unit(a: Vec3) -> Vec3:
    n = _norm(a)
    if n < 1e-12:
        raise ValueError("Zero-length vector cannot be normalized")
    return (a[0] / n, a[1] / n, a[2] / n)


def _smoothstep(t: float) -> float:
    t = max(0.0, min(1.0, t))
    return t * t * (3.0 - 2.0 * t)


def _smootherstep(t: float) -> float:
    t = max(0.0, min(1.0, t))
    return t * t * t * (t * (t * 6.0 - 15.0) + 10.0)


def _lerp(a: float, b: float, t: float) -> float:
    return a + (b - a) * t


def local_to_world(pt: Vec3, az_rad: float) -> Vec3:
    """Rotate a leg-local point ``(x_rad, y_tan, z_up)`` into world Z-up coordinates."""
    c = math.cos(az_rad)
    s = math.sin(az_rad)
    return (pt[0] * c - pt[1] * s, pt[0] * s + pt[1] * c, pt[2])


def aim_basis_z(origin: Vec3, target: Vec3, up_hint: Vec3 = (0.0, 0.0, 1.0)) -> Mat3:
    """Return a right-handed 3x3 column basis ``(ex, ey, ez)`` with ``ez`` along ``target - origin``."""
    ez = _unit(_sub(target, origin))
    # Pick a non-collinear reference vector for ex.
    ref = up_hint
    if abs(_dot(ez, _unit(ref))) > 0.98:
        ref = (1.0, 0.0, 0.0) if abs(ez[0]) < 0.9 else (0.0, 1.0, 0.0)
    ex = _unit(_cross(ref, ez))
    ey = _cross(ez, ex)
    return (ex, ey, ez)


def basis_to_quaternion(basis: Mat3) -> tuple[float, float, float, float]:
    """Convert right-handed column basis ``(ex, ey, ez)`` to unit quaternion ``(w, x, y, z)``."""
    ex, ey, ez = basis
    m00, m10, m20 = ex
    m01, m11, m21 = ey
    m02, m12, m22 = ez
    trace = m00 + m11 + m22
    if trace > 0.0:
        s = math.sqrt(trace + 1.0) * 2.0
        w = 0.25 * s
        x = (m21 - m12) / s
        y = (m02 - m20) / s
        z = (m10 - m01) / s
    elif m00 > m11 and m00 > m22:
        s = math.sqrt(1.0 + m00 - m11 - m22) * 2.0
        w = (m21 - m12) / s
        x = 0.25 * s
        y = (m01 + m10) / s
        z = (m02 + m20) / s
    elif m11 > m22:
        s = math.sqrt(1.0 + m11 - m00 - m22) * 2.0
        w = (m02 - m20) / s
        x = (m01 + m10) / s
        y = 0.25 * s
        z = (m12 + m21) / s
    else:
        s = math.sqrt(1.0 + m22 - m00 - m11) * 2.0
        w = (m10 - m01) / s
        x = (m02 + m20) / s
        y = (m12 + m21) / s
        z = 0.25 * s
    n = math.sqrt(w * w + x * x + y * y + z * z)
    return (w / n, x / n, y / n, z / n)


@dataclass(frozen=True)
class ALRParams:
    """Parametric geometric & kinematic specification for an ALR landing ring."""

    name: str = "ALR-25 'Insight'"
    part_id: str = "oops-alr-250"
    diameter: float = 2.50
    flange_h: float = 0.12
    flange_z_min: float = -0.02  # Slim Flange spans Z = -0.02..+0.10 m (flush at stack bottom)
    flange_z_max: float = 0.10
    z_brace: float = 0.055  # Lower A-frame side-strut pivot height (centered on flange & compact pad)
    wrap_lug_h: float = 0.34  # Upper clevis hinge height (285 mm vertical triangulation above z_brace)
    anchor_a_radial_offset: float = 0.045  # R_a = R + 0.045
    anchor_b_radial_offset: float = 0.035  # R_b = R + 0.035
    brace_az_deg: float = 24.0  # +/- tangential offset of B1 / B2
    num_legs: int = 4
    leg_azimuths_deg: tuple[float, ...] = (45.0, 135.0, 225.0, 315.0)

    # Main telescoping leg geometry (2-stage inverted-sleeve actuator)
    clevis_axis_offset: float = 0.045  # puts stowed leg centerline at R + 0.090 m
    l_main_min: float = 1.10  # Stowed length from A-projection to ankle ball-joint Tip
    l_main_ext: float = 1.85  # Deployed length (Steep / Nominal / Wide)

    # Stage 1: Upper Fixed Tube (s in [upper_start, upper_end])
    upper_tube_start: float = 0.06
    upper_tube_end: float = 0.80

    # Stage 2: Mid Sliding Barrel + Collar C (sleeves OUTSIDE Upper Fixed Tube)
    collar_s_min: float = 0.62  # Collar C position at frame 0 (stowed)
    collar_s_ext: float = 1.16  # Collar C position at frame 40..100 (deployed)
    mid_sleeve_up: float = 0.54  # Mid sleeve extends [s_C - mid_sleeve_up, s_C + mid_sleeve_down]
    mid_sleeve_down: float = 0.12
    collar_ear_y: float = 0.080  # Lateral clevis ear offset +/-y for B1/B2 side struts
    collar_ear_n: float = 0.015  # Slight outward radial stand-off for clevis ears

    # Stage 3: Inner Polished Chrome Piston Rod (slides inside Mid Sliding Barrel & Upper Fixed Tube)
    # Extended to 1.00 m so 1.35x (+0.2625 m) stays >= 167 mm engaged inside MidSleeve while
    # 0.70x (-0.225 m) and Stowed stay cleanly inside UpperTube without poking past the hinge.
    inner_rod_length: float = 1.00  # Extends [L_main - inner_rod_length, L_main]
    max_stroke_m: float = 0.75  # Matches ModuleOOPSArticulatedLeg.maxStrokeMeters (0.70x..1.35x)

    # Paired Telescoping A-Frame Side Braces (B1 -> C1, B2 -> C2)
    brace_clevis_end: float = 0.055  # Heim joint pin-to-tube shoulder at each end
    brace_outer_len: float = 0.74  # Outer sleeve length (anchored at B1/B2)
    brace_inner_len: float = 0.74  # Inner chrome rod length (anchored at C1/C2)

    # Footpad dimensions (for ground clearance & wall-clearance checks)
    footpad_ankle_h: float = 0.072  # Vertical distance from ankle ball-joint center to flat sole
    footpad_radius: float = 0.23  # Nominal dish radius

    # Stance angles measured outward from -Z (downward):
    # alpha (measured from +Z upward) = 180 - splay_from_down
    steep_splay_deg: float = 30.0  # frame 40 -> alpha = 150 deg
    nominal_splay_deg: float = 45.0  # frame 70 -> alpha = 135 deg
    wide_splay_deg: float = 60.0  # frame 100 -> alpha = 120 deg

    # Reference craft context (non-exported)
    ref_tank_h: float = 2.05
    ref_nozzle_z: float = -0.65

    @property
    def radius(self) -> float:
        return self.diameter * 0.5

    @property
    def r_tank(self) -> float:
        return self.radius

    @property
    def r_a(self) -> float:
        return self.radius + self.anchor_a_radial_offset

    @property
    def r_b(self) -> float:
        return self.radius + self.anchor_b_radial_offset

    @property
    def z_hinge(self) -> float:
        return self.wrap_lug_h

    @property
    def flange_z_center(self) -> float:
        return 0.5 * (self.flange_z_min + self.flange_z_max)


ALR25_PARAMS = ALRParams()


def default_leg_azimuths(n_legs: int) -> tuple[float, ...]:
    """Return symmetric world azimuths (deg) for ``n_legs`` legs with clean 3/4 framing."""
    if n_legs == 4:
        return (45.0, 135.0, 225.0, 315.0)
    if n_legs == 3:
        return (90.0, 210.0, 330.0)
    if n_legs == 6:
        return (0.0, 60.0, 120.0, 180.0, 240.0, 300.0)
    step = 360.0 / float(n_legs)
    return tuple(step * (i + 0.5) for i in range(n_legs))


def brace_azimuth_for_leg_count(n_legs: int) -> float:
    """Return lower A-frame anchor offset ``+/-theta`` (deg) preventing adjacent clevis crowding."""
    if n_legs not in (3, 4, 6):
        raise ValueError(f"Unsupported leg count {n_legs}; expected one of (3, 4, 6)")
    return min(24.0, 0.38 * (360.0 / float(n_legs)))


def with_leg_count(base: ALRParams, n_legs: int) -> ALRParams:
    """Return a copy of ``base`` configured for ``n_legs`` in ``(3, 4, 6)``."""
    return replace(
        base,
        num_legs=n_legs,
        leg_azimuths_deg=default_leg_azimuths(n_legs),
        brace_az_deg=brace_azimuth_for_leg_count(n_legs),
    )


def make_alr25_params(n_legs: int = 4) -> ALRParams:
    """Create locked-kinematics ALR-25 'Insight' parameters for ``n_legs`` in ``(3, 4, 6)``."""
    if n_legs == 4:
        return ALR25_PARAMS
    return with_leg_count(ALR25_PARAMS, n_legs)


@dataclass(frozen=True)
class LegKinematics:
    """Exact 3D leg-local geometry & telescoping metrics at a single frame."""

    frame: float
    state_label: str
    alpha_deg: float  # Angle from +Z (0 = stowed straight up, 150 = steep, 120 = wide)
    splay_from_down_deg: float  # 180 - alpha_deg (30 steep, 45 nominal, 60 wide)
    footpad_tilt_deg: float  # Angle of footpad normal from +Z (90 stowed, 0 deployed flat)

    # Core 3D points in leg-local coordinates (x=radial, y=tangent, z=up)
    anchor_a: Vec3
    anchor_b1: Vec3
    anchor_b2: Vec3
    leg_origin: Vec3  # A + e * n(alpha)
    leg_dir: Vec3  # u(alpha) unit vector along main leg
    leg_normal: Vec3  # n(alpha) unit vector perpendicular to main leg (outward at alpha=0)
    collar_c: Vec3  # Center of collar C on leg axis
    collar_c1: Vec3  # +Y clevis ear on collar C
    collar_c2: Vec3  # -Y clevis ear on collar C
    tip: Vec3  # Ankle ball-joint center

    # Scalar telescoping dimensions
    l_main: float
    s_collar: float
    l_brace: float

    # Engagement & bottoming margins (all must stay strictly positive)
    mid_sleeve_overlap: float
    mid_sleeve_top_clear: float
    inner_rod_overlap: float
    inner_rod_tail_clear: float
    brace_overlap: float
    brace_tail_clear: float
    brace_mouth_clear: float

    # Footpad ground & footprint metrics
    footpad_normal: Vec3  # Unit normal of footpad top face in leg-local frame
    footpad_sole_center: Vec3  # Center of bottom contact face
    footprint_span_m: float  # 2 * r_tip (opposite-leg ankle span)
    belly_clearance_m: float  # Height of Z=0 seam above footpad sole (positive when deployed)
    nozzle_clearance_m: float  # Clearance between reference nozzle exit and ground plane


def _frame_schedule(frame: float, p: ALRParams) -> tuple[float, float, float, float, str]:
    """Return ``(alpha_deg, l_main, s_collar, footpad_tilt_deg, state_label)`` for ``frame``."""
    f = max(0.0, min(100.0, float(frame)))

    alpha_steep = 180.0 - p.steep_splay_deg  # 150 deg
    alpha_nom = 180.0 - p.nominal_splay_deg  # 135 deg
    alpha_wide = 180.0 - p.wide_splay_deg  # 120 deg

    if f <= 40.0:
        u = f / 40.0
        # Smooth unfold from 0 deg (straight up) to 150 deg (30 deg from -Z)
        alpha = _lerp(0.0, alpha_steep, _smootherstep(u))
        # Delay main-leg & collar extension slightly past horizontal so side struts stay compact
        u_ext = _smootherstep(max(0.0, (u - 0.18) / 0.82))
        l_main = _lerp(p.l_main_min, p.l_main_ext, u_ext)
        s_collar = _lerp(p.collar_s_min, p.collar_s_ext, u_ext)
        # Footpad rotates smoothly from 90 deg (flat against tank) to 0 deg (dead-flat level)
        # Start rotating slightly after leg clears tank wall (u >= 0.08) and finish cleanly by f=40
        u_pad = _smootherstep(max(0.0, (u - 0.08) / 0.92))
        footpad_tilt = _lerp(90.0, 0.0, u_pad)
        if f < 0.5:
            label = "STOWED (0%)"
        elif f < 39.5:
            label = "DEPLOYING"
        else:
            label = "STEEP / TALL (~30°)"
    elif f <= 70.0:
        u = (f - 40.0) / 30.0
        alpha = _lerp(alpha_steep, alpha_nom, _smoothstep(u))
        l_main = p.l_main_ext
        s_collar = p.collar_s_ext
        footpad_tilt = 0.0
        label = "STEEP -> NOMINAL" if f < 69.5 else "NOMINAL (~45°)"
    else:
        u = (f - 70.0) / 30.0
        alpha = _lerp(alpha_nom, alpha_wide, _smoothstep(u))
        l_main = p.l_main_ext
        s_collar = p.collar_s_ext
        footpad_tilt = 0.0
        label = "NOMINAL -> WIDE" if f < 99.5 else "WIDE / LOW-SLUNG (~60°)"

    return alpha, l_main, s_collar, footpad_tilt, label


def solve_leg(frame: float, p: ALRParams = ALR25_PARAMS) -> LegKinematics:
    """Solve exact closed-form 3D leg kinematics in leg-local coordinates."""
    alpha_deg, l_main, s_collar, footpad_tilt_deg, label = _frame_schedule(frame, p)
    alpha = math.radians(alpha_deg)
    az_b = math.radians(p.brace_az_deg)

    anchor_a: Vec3 = (p.r_a, 0.0, p.wrap_lug_h)
    anchor_b1: Vec3 = (p.r_b * math.cos(az_b), +p.r_b * math.sin(az_b), p.z_brace)
    anchor_b2: Vec3 = (p.r_b * math.cos(az_b), -p.r_b * math.sin(az_b), p.z_brace)

    leg_dir: Vec3 = (math.sin(alpha), 0.0, math.cos(alpha))
    leg_normal: Vec3 = (math.cos(alpha), 0.0, -math.sin(alpha))
    leg_origin: Vec3 = _add(anchor_a, _scale(leg_normal, p.clevis_axis_offset))

    collar_c: Vec3 = _add(leg_origin, _scale(leg_dir, s_collar))
    ear_n_vec = _scale(leg_normal, p.collar_ear_n)
    collar_c1: Vec3 = _add(_add(collar_c, ear_n_vec), (0.0, +p.collar_ear_y, 0.0))
    collar_c2: Vec3 = _add(_add(collar_c, ear_n_vec), (0.0, -p.collar_ear_y, 0.0))

    tip: Vec3 = _add(leg_origin, _scale(leg_dir, l_main))

    l_brace = _norm(_sub(collar_c1, anchor_b1))

    # Telescoping overlap & clearance checks
    mid_top = s_collar - p.mid_sleeve_up
    mid_bot = s_collar + p.mid_sleeve_down
    mid_sleeve_overlap = min(p.upper_tube_end, mid_bot) - max(p.upper_tube_start, mid_top)
    mid_sleeve_top_clear = mid_top - p.upper_tube_start

    rod_top = l_main - p.inner_rod_length
    inner_rod_overlap = min(mid_bot, l_main) - max(mid_top, rod_top)
    inner_rod_tail_clear = rod_top - mid_top

    c_end = p.brace_clevis_end
    brace_overlap = (c_end + p.brace_outer_len) - (l_brace - c_end - p.brace_inner_len)
    brace_tail_clear = (l_brace - c_end - p.brace_inner_len) - c_end
    brace_mouth_clear = (l_brace - c_end) - (c_end + p.brace_outer_len)

    # Footpad normal: tilt=0 -> +Z (flat horizontal), tilt=90 -> +X (flat vertical against tank)
    tilt_rad = math.radians(footpad_tilt_deg)
    footpad_normal: Vec3 = (math.sin(tilt_rad), 0.0, math.cos(tilt_rad))
    footpad_sole_center: Vec3 = _sub(tip, _scale(footpad_normal, p.footpad_ankle_h))

    footprint_span_m = 2.0 * math.hypot(tip[0], tip[1])
    belly_clearance_m = -footpad_sole_center[2]
    nozzle_clearance_m = p.ref_nozzle_z - footpad_sole_center[2]

    return LegKinematics(
        frame=float(frame),
        state_label=label,
        alpha_deg=alpha_deg,
        splay_from_down_deg=180.0 - alpha_deg,
        footpad_tilt_deg=footpad_tilt_deg,
        anchor_a=anchor_a,
        anchor_b1=anchor_b1,
        anchor_b2=anchor_b2,
        leg_origin=leg_origin,
        leg_dir=leg_dir,
        leg_normal=leg_normal,
        collar_c=collar_c,
        collar_c1=collar_c1,
        collar_c2=collar_c2,
        tip=tip,
        l_main=l_main,
        s_collar=s_collar,
        l_brace=l_brace,
        mid_sleeve_overlap=mid_sleeve_overlap,
        mid_sleeve_top_clear=mid_sleeve_top_clear,
        inner_rod_overlap=inner_rod_overlap,
        inner_rod_tail_clear=inner_rod_tail_clear,
        brace_overlap=brace_overlap,
        brace_tail_clear=brace_tail_clear,
        brace_mouth_clear=brace_mouth_clear,
        footpad_normal=footpad_normal,
        footpad_sole_center=footpad_sole_center,
        footprint_span_m=footprint_span_m,
        belly_clearance_m=belly_clearance_m,
        nozzle_clearance_m=nozzle_clearance_m,
    )


def sample_wall_clearance(leg: LegKinematics, p: ALRParams = ALR25_PARAMS, samples: int = 25) -> float:
    """Return minimum radial clearance ``(r - R)`` across all leg, strut, and footpad points with ``z >= 0``."""
    min_clear = float("inf")

    def _check_pt(pt: Vec3) -> None:
        nonlocal min_clear
        if pt[2] >= 0.0:
            r = math.hypot(pt[0], pt[1])
            min_clear = min(min_clear, r - p.radius)

    def _check_seg(p0: Vec3, p1: Vec3) -> None:
        for i in range(samples + 1):
            t = i / samples
            pt = (
                _lerp(p0[0], p1[0], t),
                _lerp(p0[1], p1[1], t),
                _lerp(p0[2], p1[2], t),
            )
            _check_pt(pt)

    # Gooseneck from A to barrel start + entire main leg barrel & rod to Tip
    barrel_start = _add(leg.leg_origin, _scale(leg.leg_dir, p.upper_tube_start))
    _check_seg(leg.anchor_a, barrel_start)
    _check_seg(barrel_start, leg.tip)

    # Both paired side-strut centerlines
    _check_seg(leg.anchor_b1, leg.collar_c1)
    _check_seg(leg.anchor_b2, leg.collar_c2)

    # Footpad sole center and perimeter ring (16 radial samples)
    _check_pt(leg.footpad_sole_center)
    pad_n = leg.footpad_normal
    # Two orthogonal tangents in the footpad plane
    t1: Vec3 = (pad_n[2], 0.0, -pad_n[0])
    t2: Vec3 = (0.0, 1.0, 0.0)
    for k in range(16):
        ang = 2.0 * math.pi * k / 16.0
        rim = _add(
            leg.footpad_sole_center,
            _add(
                _scale(t1, p.footpad_radius * math.cos(ang)),
                _scale(t2, p.footpad_radius * math.sin(ang)),
            ),
        )
        _check_pt(rim)

    return min_clear


def verify_all_frames(
    p: ALRParams = ALR25_PARAMS,
    frames: Iterable[int] = range(0, 101),
) -> dict[str, float]:
    """Run full kinematic verification across all frames and return key engineering metrics."""
    states = [solve_leg(f, p) for f in frames]
    min_wall_clear = min(sample_wall_clearance(s, p) for s in states)
    min_mid_overlap = min(s.mid_sleeve_overlap for s in states)
    min_rod_overlap = min(s.inner_rod_overlap for s in states)
    min_brace_overlap = min(s.brace_overlap for s in states)
    min_mid_top_clear = min(s.mid_sleeve_top_clear for s in states)
    min_rod_tail_clear = min(s.inner_rod_tail_clear for s in states)
    min_brace_tail_clear = min(s.brace_tail_clear for s in states)
    min_brace_mouth_clear = min(s.brace_mouth_clear for s in states)
    max_deployed_tilt = max(abs(s.footpad_tilt_deg) for s in states if s.frame >= 40.0)

    s0 = solve_leg(0, p)
    s40 = solve_leg(40, p)
    s70 = solve_leg(70, p)
    s100 = solve_leg(100, p)

    # Stowed radial envelope (outermost point of stowed footpad/leg, scaled proportionally to p)
    stowed_outer_r = max(
        s0.tip[0] + p.footpad_radius * 0.22,
        s0.collar_c[0] + p.diameter * 0.024,
    )
    stowed_top_z = s0.tip[2] + p.footpad_radius
    sector_deg = 360.0 / float(p.num_legs)
    adjacent_clevis_gap_deg = sector_deg - 2.0 * p.brace_az_deg
    adjacent_clevis_gap_m = p.r_b * math.radians(adjacent_clevis_gap_deg)

    # Independent leg-length stroke verification (0.70x = -0.225 m to 1.35x = +0.2625 m at deployed)
    mid_bot_dep = p.collar_s_ext + p.mid_sleeve_down
    l_main_135 = p.l_main_ext + 0.35 * p.max_stroke_m
    l_main_070 = p.l_main_ext - 0.30 * p.max_stroke_m
    ext_135_rod_overlap = mid_bot_dep - (l_main_135 - p.inner_rod_length)
    ret_070_upper_clear = (l_main_070 - p.inner_rod_length) - p.upper_tube_start
    stowed_upper_clear = (p.l_main_min - p.inner_rod_length) - p.upper_tube_start

    return {
        "num_legs": float(p.num_legs),
        "z_brace_m": p.z_brace,
        "z_hinge_m": p.z_hinge,
        "brace_az_deg": p.brace_az_deg,
        "adjacent_clevis_gap_deg": adjacent_clevis_gap_deg,
        "adjacent_clevis_gap_m": adjacent_clevis_gap_m,
        "stowed_alpha_deg": s0.alpha_deg,
        "stowed_outer_radius_m": stowed_outer_r,
        "stowed_outer_diameter_m": 2.0 * stowed_outer_r,
        "stowed_top_z_m": stowed_top_z,
        "stowed_l_main_m": s0.l_main,
        "stowed_l_brace_m": s0.l_brace,
        "stowed_footpad_tilt_deg": s0.footpad_tilt_deg,
        "steep_splay_deg": s40.splay_from_down_deg,
        "steep_span_m": s40.footprint_span_m,
        "steep_belly_clearance_m": s40.belly_clearance_m,
        "steep_nozzle_clearance_m": s40.nozzle_clearance_m,
        "steep_l_brace_m": s40.l_brace,
        "nominal_splay_deg": s70.splay_from_down_deg,
        "nominal_span_m": s70.footprint_span_m,
        "nominal_belly_clearance_m": s70.belly_clearance_m,
        "nominal_l_brace_m": s70.l_brace,
        "wide_splay_deg": s100.splay_from_down_deg,
        "wide_span_m": s100.footprint_span_m,
        "wide_belly_clearance_m": s100.belly_clearance_m,
        "wide_nozzle_clearance_m": s100.nozzle_clearance_m,
        "wide_l_brace_m": s100.l_brace,
        "delta_belly_height_m": s40.belly_clearance_m - s100.belly_clearance_m,
        "delta_span_m": s100.footprint_span_m - s40.footprint_span_m,
        "min_wall_clearance_m": min_wall_clear,
        "min_mid_sleeve_overlap_m": min_mid_overlap,
        "min_inner_rod_overlap_m": min_rod_overlap,
        "min_brace_overlap_m": min_brace_overlap,
        "min_overall_rod_engagement_m": min(min_mid_overlap, min_rod_overlap, min_brace_overlap),
        "min_mid_top_clear_m": min_mid_top_clear,
        "min_rod_tail_clear_m": min_rod_tail_clear,
        "min_brace_tail_clear_m": min_brace_tail_clear,
        "min_brace_mouth_clear_m": min_brace_mouth_clear,
        "max_deployed_footpad_tilt_deg": max_deployed_tilt,
        "ext_135_rod_overlap_m": ext_135_rod_overlap,
        "ret_070_upper_clear_m": ret_070_upper_clear,
        "stowed_upper_clear_m": stowed_upper_clear,
    }
