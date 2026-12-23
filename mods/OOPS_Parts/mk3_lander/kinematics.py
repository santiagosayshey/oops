"""Pure-Python parametric geometry, sightline, containment, and 3D kinematics solver
for the OOPS Aerospace Mk3 Lander Can (Pure 3.75 m Flat-Top Lander, 3 Crew).

Zero ``bpy`` dependency so every dimensional invariant, clearance assertion, and
closed-form mechanism state is verified directly under ``.venv/bin/python`` and
imported identically inside Blender 4.2.9 LTS.

Coordinate convention (Blender Z-up; ``io_object_mu`` maps (x, y, z) -> KSP (x, z, y)):
  - ``+Z`` (KSP ``+Y``): Up / flat 3.75 m utility roof deck & centered 2.50 m hatch (``+0.980 m``).
  - ``-Z`` (KSP ``-Y``): Down / 3.75 m bolted base mounting flange (``-0.980 m``).
  - ``+Y`` (KSP ``+Z``): Forward cockpit (downward-canted 3+2 Lunar/Duna landing observation suite).
  - ``-Y`` (KSP ``-Z``): Aft recessed EVA / FreeIva hatch & fold-out grated landing patio (``Y = -1.670 m``).
  - ``+X`` / ``-X``: Starboard (Engineer / Snacks & tools) / Port (Scientist / EVA suit locker).
"""

from __future__ import annotations

from dataclasses import dataclass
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


def aim_basis_z(origin: Vec3, target: Vec3, up_hint: Vec3 = (0.0, 0.0, 1.0)) -> Mat3:
    """Return right-handed column basis ``(ex, ey, ez)`` with ``ez`` along ``target - origin``."""
    ez = _unit(_sub(target, origin))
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
class Mk3LanderParams:
    """Single source of truth for the pure 3.75 m Flat-Top Mk3 Lander Can (meters)."""

    part_id: str = "oops_mk3_lander_can"
    title: str = "Mk3 Lander Can"

    # Master squat Lander envelope: 3.750 m OD x 1.960 m H (H/D = 0.523)
    lander_diameter: float = 3.750
    top_interface_diameter: float = 2.500
    total_height: float = 1.960  # Z in [-0.980, +0.980]
    z_bottom: float = -0.980
    z_top: float = +0.980

    # Lander flat-top crown & bolted base flange
    lander_base_flange_h: float = 0.115   # Z = -0.980..-0.865
    lander_roof_chamfer_h: float = 0.095  # Z = +0.885..+0.980
    lander_roof_flat_radius: float = 1.795

    # Pressurized cabin core & unified 3-seat IVA walls
    y_aft_bulkhead: float = -1.670        # Recessed aft EVA / FreeIva bulkhead (strictly inside R=1.875)
    core_outer_half_x: float = 1.300      # Outer pressure vessel wall X
    iva_inner_half_x: float = 1.220       # Inner quilted IVA wall X (130 mm wall to side lockers)
    iva_pilot_floor_z: float = -0.840     # Lowered Pilot footwell
    iva_bench_floor_z: float = -0.660     # +0.180 m stepped Scientist/Engineer benches
    iva_ceiling_z: float = +0.830         # Inner cabin ceiling under 150 mm top FreeIva tunnel
    core_belly_z: float = -0.895

    # Pure Lander Cockpit Window Suite — Clean ReStock / Nertea Hull-Conforming 3+2 Suite
    # Mounted directly on the smooth R = 1.875 m cylinder (zero indented pocket / zero chin shelf!):
    #   - 3 upper cockpit observation panes (center trapezoid + symmetric upswept cheek panes)
    #   - 2 compact lower landing / touchdown foot-view ports flanking clean white nose spine
    #   - Slim 14 mm raised beveled dark-gunmetal cast bezels + shallow 22 mm uniform glass inset
    window_bezel_protrude: float = 0.014  # Slim 14 mm raised cast bezel above R = 1.875 m OML
    window_glass_inset: float = 0.022     # Shallow 22 mm glass recess below bezel crown (R_glass = 1.867 m)
    z_brow_bot: float = +0.055            # Bottom sill of upper center & inboard cheek windows
    z_brow_top: float = +0.560            # Top header of upper center & inboard cheek windows
    z_cheek_out_bot: float = +0.125       # Subtle aerodynamic upswept outer cheek sill
    z_cheek_out_top: float = +0.535       # Subtle tapered outer cheek brow header
    az_center_bot_deg: float = 12.8       # Center upper window half-azimuth at bottom (0.838 m arc W)
    az_center_top_deg: float = 10.8       # Center upper window half-azimuth at top (0.707 m arc W)
    az_cheek_in_bot_deg: float = 16.6     # Cheek window inboard edge at bottom (3.8 deg = 124 mm A-pillar)
    az_cheek_in_top_deg: float = 14.6     # Cheek window inboard edge at top (parallel A-pillar)
    az_cheek_out_bot_deg: float = 36.2    # Cheek window outboard edge at bottom (12.5 deg clear of RCS!)
    az_cheek_out_top_deg: float = 34.2    # Cheek window outboard edge at top
    z_chin_bot: float = -0.515            # Bottom sill of twin compact lower touchdown ports
    z_chin_top: float = -0.155            # Top header of twin lower touchdown ports (210 mm beltline below brow)
    az_chin_in_top_deg: float = 6.4       # Chin port inboard edge at top (418 mm clean white nose spine!)
    az_chin_out_top_deg: float = 19.6     # Chin port outboard edge at top (0.432 m arc W)
    az_chin_in_bot_deg: float = 7.4       # Chin port inboard edge at bottom (tapered trapezoid)
    az_chin_out_bot_deg: float = 18.4     # Chin port outboard edge at bottom (0.360 m arc W)
    chin_spine_half_x: float = 0.200      # Robust clean matte-white center spine between chin ports

    # Twin side ModuleCargoBay instrument lockers (Port & Starboard — scaled cleanly to 1.96 m squat height!)
    locker_half_y: float = 0.600          # 1.200 m fore-aft clear opening
    locker_half_z: float = 0.560          # 1.120 m tall clear opening (Z in [-0.560, +0.560])
    locker_back_x: float = 1.350          # 50 mm outside pressure vessel, 130 mm outside IVA wall
    locker_door_inner_r: float = 1.815
    locker_door_thickness: float = 0.060  # Outer face flush at R = 1.875 m
    locker_hinge_x: float = 1.830
    locker_hinge_y: float = 0.605
    locker_door_max_deg: float = 108.0
    locker_stay_z: tuple[float, float] = (-0.380, +0.380)  # Cleanly inside Z=[-0.56,+0.56] & below section cut
    locker_stay_frame_x: float = 1.380
    locker_stay_frame_y: float = 0.580
    locker_stay_door_along: float = 0.220
    locker_stay_door_inboard: float = 0.050
    locker_stay_barrel_len: float = 0.420
    locker_stay_rod_len: float = 0.405

    # Aft recessed EVA / FreeIva hatch & fold-out grated landing patio (scaled to 1.96 m squat height!)
    eva_hatch_w: float = 0.840
    eva_hatch_h: float = 1.000
    eva_hatch_center_z: float = +0.020    # Spans Z = -0.480 to +0.520
    porch_hinge_y: float = -1.705
    porch_hinge_z: float = -0.525         # 13 mm clear below EVA hatch sill when deployed (+32 mm deck)
    porch_width_x: float = 0.900
    porch_depth: float = 0.405            # Stows Z = -0.525..-0.930 (+50 mm clear of base flange!)
    porch_thickness: float = 0.036
    porch_max_deg: float = 90.0
    porch_stay_x: float = 0.495           # Clears hatch hinge (-0.41 m) & yellow grab bars (+/-0.585 m)
    porch_stay_jamb_y: float = -1.670
    porch_stay_jamb_z: float = -0.145
    porch_stay_deck_along: float = 0.305
    porch_stay_deck_offset: float = 0.022
    porch_stay_barrel_len: float = 0.440
    porch_stay_rod_len: float = 0.425

    # Flush corner quad RCS pods (4 corners x 4 jets = 16 jets at CoM plane Z = 0.000)
    rcs_lander_azimuths_deg: tuple[float, ...] = (54.0, 126.0, -126.0, -54.0)
    rcs_lander_r: float = 1.855           # Crisp ReStock-density bezel flush at R = 1.875 OML
    rcs_lander_z: float = 0.000           # Exact CoM plane
    rcs_pocket_size: float = 0.340        # Proportioned cleanly to 1.96 m squat hull

    # Top circular FreeIva hatch
    top_hatch_radius: float = 0.480

    # 3-Seat IVA coordinates (Blender Z-up — tailored for 1.96 m squat Lander Can with full R=1.875 nose!)
    pilot_seat_pos: Vec3 = (0.000, +0.780, -0.440)
    pilot_eye_pos: Vec3 = (0.000, +0.860, +0.120)
    pilot_head_top_z: float = +0.280
    scientist_seat_pos: Vec3 = (-0.750, +0.040, -0.260)
    scientist_yaw_deg: float = -16.0
    scientist_eye_pos: Vec3 = (-0.700, +0.120, +0.300)
    engineer_seat_pos: Vec3 = (+0.750, +0.040, -0.260)
    engineer_yaw_deg: float = +16.0
    engineer_eye_pos: Vec3 = (+0.700, +0.120, +0.300)

    # IVA aft side racks (Port 2-bay EVA suit locker; Starboard Snacks/Soil/Tools/Samples)
    iva_rack_y_range: tuple[float, float] = (-1.180, -0.480)
    iva_rack_depth: float = 0.240

    @property
    def lander_radius(self) -> float:
        return 0.5 * self.lander_diameter

    @property
    def top_interface_radius(self) -> float:
        return 0.5 * self.top_interface_diameter


MK3_PARAMS = Mk3LanderParams()


# ---------------------------------------------------------------------------
# Closed-Form Pure-Lander Window Geometry (Hull-Conforming ReStock 3+2 Suite)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class WindowQuad:
    """Hull-conforming cylindrical window aperture on ``R = 1.875 m`` (BL, BR, TR, TL viewed from +Y)."""

    name: str
    az_z_corners: tuple[tuple[float, float], tuple[float, float], tuple[float, float], tuple[float, float]]
    corners: tuple[Vec3, Vec3, Vec3, Vec3]
    normal: Vec3
    center: Vec3
    az_center_deg: float
    tilt_from_vertical_deg: float


def _cyl_xyz(az_deg: float, z: float, r: float) -> Vec3:
    a = math.radians(az_deg)
    return (r * math.sin(a), r * math.cos(a), z)


def compute_window_quads(p: Mk3LanderParams = MK3_PARAMS) -> dict[str, WindowQuad]:
    """Compute the 5 hull-conforming ReStock/Nertea Lander cockpit windows on ``R = 1.875 m``.

    Corners are ordered ``(BL, BR, TR, TL)`` as viewed from outside looking inward toward ``-Y``,
    so in developed-cylinder ``(u_arc = R * rad(az), z)`` space: ``BL`` is starboard-bottom (``+az``)
    and ``BR`` is port-bottom (``-az``).
    """
    r = p.lander_radius  # 1.875 m — zero inward dent!
    specs: dict[str, tuple[tuple[float, float], tuple[float, float], tuple[float, float], tuple[float, float]]] = {
        "center_brow": (
            (+p.az_center_bot_deg, p.z_brow_bot),
            (-p.az_center_bot_deg, p.z_brow_bot),
            (-p.az_center_top_deg, p.z_brow_top),
            (+p.az_center_top_deg, p.z_brow_top),
        ),
        "stbd_brow": (
            (+p.az_cheek_out_bot_deg, p.z_cheek_out_bot),
            (+p.az_cheek_in_bot_deg, p.z_brow_bot),
            (+p.az_cheek_in_top_deg, p.z_brow_top),
            (+p.az_cheek_out_top_deg, p.z_cheek_out_top),
        ),
        "port_brow": (
            (-p.az_cheek_in_bot_deg, p.z_brow_bot),
            (-p.az_cheek_out_bot_deg, p.z_cheek_out_bot),
            (-p.az_cheek_out_top_deg, p.z_cheek_out_top),
            (-p.az_cheek_in_top_deg, p.z_brow_top),
        ),
        "stbd_chin": (
            (+p.az_chin_out_bot_deg, p.z_chin_bot),
            (+p.az_chin_in_bot_deg, p.z_chin_bot),
            (+p.az_chin_in_top_deg, p.z_chin_top),
            (+p.az_chin_out_top_deg, p.z_chin_top),
        ),
        "port_chin": (
            (-p.az_chin_in_bot_deg, p.z_chin_bot),
            (-p.az_chin_out_bot_deg, p.z_chin_bot),
            (-p.az_chin_out_top_deg, p.z_chin_top),
            (-p.az_chin_in_top_deg, p.z_chin_top),
        ),
    }

    out: dict[str, WindowQuad] = {}
    for name, az_z in specs.items():
        c3 = tuple(_cyl_xyz(az, z, r) for az, z in az_z)
        az_ctr = 0.25 * sum(az for az, _ in az_z)
        z_ctr = 0.25 * sum(z for _, z in az_z)
        r_glass = r + p.window_bezel_protrude - p.window_glass_inset
        ctr = _cyl_xyz(az_ctr, z_ctr, r_glass)
        ar = math.radians(az_ctr)
        n = (math.sin(ar), math.cos(ar), 0.0)
        out[name] = WindowQuad(
            name=name,
            az_z_corners=az_z,
            corners=c3,  # type: ignore[arg-type]
            normal=n,
            center=ctr,
            az_center_deg=az_ctr,
            tilt_from_vertical_deg=0.0,
        )
    return out


# ---------------------------------------------------------------------------
# Closed-Form Actuator / Stay-Strut Kinematics
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class StrutState:
    anchor_fixed: Vec3
    anchor_moving: Vec3
    length: float
    barrel_len: float
    rod_len: float
    rod_engagement_m: float
    rod_engagement_ratio: float
    stroke_reserve_m: float
    barrel_basis: Mat3
    rod_basis: Mat3
    pin_drift_m: float


def _solve_two_body_strut(
    anchor_fixed: Vec3,
    anchor_moving: Vec3,
    barrel_len: float,
    rod_len: float,
    up_hint: Vec3,
) -> StrutState:
    vec = _sub(anchor_moving, anchor_fixed)
    length = _norm(vec)
    barrel_basis = aim_basis_z(anchor_fixed, anchor_moving, up_hint=up_hint)
    rod_basis = aim_basis_z(anchor_moving, anchor_fixed, up_hint=up_hint)
    ez = barrel_basis[2]
    reconstructed = _add(anchor_fixed, _scale(ez, length))
    drift = _norm(_sub(reconstructed, anchor_moving))
    engagement_m = (barrel_len + rod_len) - length
    engagement_ratio = engagement_m / rod_len
    stroke_reserve_m = length - barrel_len
    return StrutState(
        anchor_fixed=anchor_fixed,
        anchor_moving=anchor_moving,
        length=length,
        barrel_len=barrel_len,
        rod_len=rod_len,
        rod_engagement_m=engagement_m,
        rod_engagement_ratio=engagement_ratio,
        stroke_reserve_m=stroke_reserve_m,
        barrel_basis=barrel_basis,
        rod_basis=rod_basis,
        pin_drift_m=drift,
    )


def locker_door_hinge_world(side: int, leaf_sign: int, p: Mk3LanderParams = MK3_PARAMS) -> Vec3:
    return (side * p.locker_hinge_x, leaf_sign * p.locker_hinge_y, 0.0)


def locker_door_point_world(
    local_along: float,
    local_inboard: float,
    z: float,
    side: int,
    leaf_sign: int,
    angle_deg: float,
    p: Mk3LanderParams = MK3_PARAMS,
) -> Vec3:
    th = math.radians(angle_deg)
    ct, st = math.cos(th), math.sin(th)
    ex_along, ey_along = side * st, -leaf_sign * ct
    ex_in, ey_in = -side * ct, -leaf_sign * st
    hx, hy, _ = locker_door_hinge_world(side, leaf_sign, p)
    return (
        hx + local_along * ex_along + local_inboard * ex_in,
        hy + local_along * ey_along + local_inboard * ey_in,
        z,
    )


def solve_locker_stay(
    angle_deg: float,
    side: int,
    leaf_sign: int,
    z_station: float,
    p: Mk3LanderParams = MK3_PARAMS,
) -> StrutState:
    fixed = (side * p.locker_stay_frame_x, leaf_sign * p.locker_stay_frame_y, z_station)
    moving = locker_door_point_world(
        p.locker_stay_door_along, p.locker_stay_door_inboard, z_station, side, leaf_sign, angle_deg, p
    )
    return _solve_two_body_strut(fixed, moving, p.locker_stay_barrel_len, p.locker_stay_rod_len, up_hint=(0.0, 0.0, 1.0))


def porch_point_world(
    local_x: float,
    local_along: float,
    local_top_offset: float,
    angle_deg: float,
    p: Mk3LanderParams = MK3_PARAMS,
) -> Vec3:
    ph = math.radians(angle_deg)
    cp, sp = math.cos(ph), math.sin(ph)
    y = p.porch_hinge_y + local_along * (-sp) + local_top_offset * (-cp)
    z = p.porch_hinge_z + local_along * (-cp) + local_top_offset * (+sp)
    return (local_x, y, z)


def solve_porch_stay(angle_deg: float, side: int, p: Mk3LanderParams = MK3_PARAMS) -> StrutState:
    x = side * p.porch_stay_x
    fixed = (x, p.porch_stay_jamb_y, p.porch_stay_jamb_z)
    moving = porch_point_world(x, p.porch_stay_deck_along, p.porch_stay_deck_offset, angle_deg, p)
    return _solve_two_body_strut(fixed, moving, p.porch_stay_barrel_len, p.porch_stay_rod_len, up_hint=(1.0, 0.0, 0.0))


# ---------------------------------------------------------------------------
# Inner Pressure Shell Rings (Strictly Inside 3.75 m Lander OML)
# ---------------------------------------------------------------------------


CORE_LOFT_STATIONS: tuple[tuple[float, float], ...] = (
    (-1.660, 1.00),
    (-1.420, 0.72),
    (-1.050, 0.30),
    (-0.450, 0.00),
    (+0.450, 0.00),
    (+0.920, 0.00),
    (+1.240, 0.00),
)


def core_section_ring(
    y: float, p: Mk3LanderParams = MK3_PARAMS, *, blend_aft: float, n_pts: int = 32
) -> list[Vec3]:
    """Return 32-point inner pressure-vessel cross-section strictly inside the 3.75 m Lander OML & RCS pockets."""
    ring: list[Vec3] = []
    # Keep full aft hull clearance (R <= 1.845 m -> |X| <= 0.805 m at Y=-1.66 so aft jamb stays 100% open),
    # while tucking forward zone (y > +0.60) inside R = 1.760 m to clear forward corner RCS pocket backs!
    max_r_lander = (p.lander_radius - 0.115) if y > 0.60 else (p.lander_radius - 0.041)
    max_x_at_y = math.sqrt(max(0.01, max_r_lander * max_r_lander - y * y))
    rx_mid = min(p.core_outer_half_x - 0.02, max_x_at_y)
    rx_aft = min(0.778, max_x_at_y)
    rx = rx_mid * (1.0 - blend_aft) + rx_aft * blend_aft
    rz_top = p.iva_ceiling_z + 0.025
    rz_bot = p.core_belly_z

    for i in range(n_pts):
        th = 2.0 * math.pi * i / float(n_pts)
        sx, cz = math.sin(th), math.cos(th)
        rz = rz_top if cz >= 0.0 else abs(rz_bot)
        denom = (abs(sx) ** 3.2 + abs(cz) ** 3.2) ** (1.0 / 3.2)
        x = (rx * sx) / max(denom, 1e-4)
        z = (rz * cz) / max(denom, 1e-4)
        x = max(-max_x_at_y, min(max_x_at_y, x))
        z = max(rz_bot, min(rz_top, z))
        ring.append((x, y, z))
    return ring


# ---------------------------------------------------------------------------
# RCS Pod Centers, Clearance & Sightlines
# ---------------------------------------------------------------------------


def rcs_lander_centers(p: Mk3LanderParams = MK3_PARAMS) -> tuple[Vec3, ...]:
    pts: list[Vec3] = []
    for az_deg in p.rcs_lander_azimuths_deg:
        az = math.radians(az_deg)
        pts.append((p.rcs_lander_r * math.sin(az), p.rcs_lander_r * math.cos(az), p.rcs_lander_z))
    return tuple(pts)


def min_door_to_rcs_clearance_m(angle_deg: float, p: Mk3LanderParams = MK3_PARAMS) -> float:
    rcs_pts = rcs_lander_centers(p)
    half_pocket = 0.5 * p.rcs_pocket_size
    min_clr = 1e9
    for side in (-1, +1):
        for leaf_sign in (-1, +1):
            for frac in (0.0, 0.25, 0.5, 0.75, 1.0):
                along = frac * (p.locker_half_y - 0.006)
                for inboard in (0.0, -0.045):
                    pt = locker_door_point_world(along, inboard, 0.0, side, leaf_sign, angle_deg, p)
                    for rpt in rcs_pts:
                        d = math.hypot(pt[0] - rpt[0], pt[1] - rpt[1]) - half_pocket
                        if d < min_clr:
                            min_clr = d
    return min_clr


def evaluate_sightlines(p: Mk3LanderParams = MK3_PARAMS) -> dict[str, float]:
    w = compute_window_quads(p)
    pe = p.pilot_eye_pos
    r_glass = p.lander_radius + p.window_bezel_protrude - p.window_glass_inset

    # Upper sightline through center_brow glass opening (inset 40 mm inside outer bezel)
    brow_top_z = p.z_brow_top - 0.040
    brow_top_y = r_glass
    pilot_brow_up_deg = math.degrees(math.atan2(brow_top_z - pe[2], brow_top_y - pe[1]))

    # Lower sightline through stbd_chin / port_chin glass opening (inset 36 mm inside outer bezel)
    chin = w["stbd_chin"]
    chin_az_mid = math.radians(chin.az_center_deg)
    chin_y = r_glass * math.cos(chin_az_mid)
    chin_bot_z = p.z_chin_bot + 0.036
    chin_top_z = p.z_chin_top - 0.036
    pilot_chin_down_deg = math.degrees(math.atan2(chin_bot_z - pe[2], chin_y - pe[1]))
    pilot_chin_top_deg = math.degrees(math.atan2(chin_top_z - pe[2], chin_y - pe[1]))

    rear_over_pilot_m = p.scientist_eye_pos[2] - p.pilot_head_top_z

    pb = w["port_brow"].center
    sci_dist_xy = math.hypot(pb[0] - p.scientist_eye_pos[0], pb[1] - p.scientist_eye_pos[1])
    sci_cheek_elev_deg = math.degrees(math.atan2(pb[2] - p.scientist_eye_pos[2], sci_dist_xy))

    return {
        "pilot_brow_up_deg": pilot_brow_up_deg,
        "pilot_chin_top_deg": pilot_chin_top_deg,
        "pilot_chin_down_deg": pilot_chin_down_deg,
        "rear_over_pilot_m": rear_over_pilot_m,
        "sci_cheek_elev_deg": sci_cheek_elev_deg,
    }


def summarize_phase1_metrics(p: Mk3LanderParams = MK3_PARAMS) -> dict[str, object]:
    locker_angles = range(0, int(p.locker_door_max_deg) + 1)
    locker_states = [solve_locker_stay(float(a), +1, +1, p.locker_stay_z[1], p) for a in locker_angles]
    porch_angles = range(0, int(p.porch_max_deg) + 1)
    porch_states = [solve_porch_stay(float(a), +1, p) for a in porch_angles]

    min_rcs_clr = min(min_door_to_rcs_clearance_m(float(a), p) for a in locker_angles)

    porch_stowed_corners = [
        porch_point_world(sx * 0.5 * p.porch_width_x, al, off, 0.0, p)
        for sx in (-1, +1)
        for al in (0.0, p.porch_depth)
        for off in (0.0, p.porch_thickness)
    ]
    porch_stowed_max_r = max(math.hypot(c[0], c[1]) for c in porch_stowed_corners)
    porch_stowed_min_z = min(c[2] for c in porch_stowed_corners)
    porch_dep_tip = porch_point_world(0.0, p.porch_depth, 0.0, p.porch_max_deg, p)

    iva_to_locker_wall_m = p.locker_back_x - p.iva_inner_half_x
    core_to_locker_gap_m = p.locker_back_x - p.core_outer_half_x

    return {
        "lander_diameter_m": p.lander_diameter,
        "total_height_m": p.total_height,
        "aspect_h_over_d": p.total_height / p.lander_diameter,
        "top_interface_m": p.top_interface_diameter,
        "locker_min_eng_pct": min(s.rod_engagement_ratio for s in locker_states) * 100.0,
        "locker_min_reserve_mm": min(s.stroke_reserve_m for s in locker_states) * 1000.0,
        "locker_max_drift_mm": max(s.pin_drift_m for s in locker_states) * 1000.0,
        "locker_min_rcs_clr_mm": min_rcs_clr * 1000.0,
        "porch_min_eng_pct": min(s.rod_engagement_ratio for s in porch_states) * 100.0,
        "porch_min_reserve_mm": min(s.stroke_reserve_m for s in porch_states) * 1000.0,
        "porch_max_drift_mm": max(s.pin_drift_m for s in porch_states) * 1000.0,
        "porch_stowed_oml_margin_mm": (p.lander_radius - porch_stowed_max_r) * 1000.0,
        "porch_stowed_flange_clr_mm": (porch_stowed_min_z - p.z_bottom) * 1000.0,
        "porch_deployed_y_reach_m": abs(porch_dep_tip[1]) - abs(p.y_aft_bulkhead),
        "iva_to_locker_wall_mm": iva_to_locker_wall_m * 1000.0,
        "core_to_locker_gap_mm": core_to_locker_gap_m * 1000.0,
        "sightlines": evaluate_sightlines(p),
    }


def iter_all_locker_checks(p: Mk3LanderParams = MK3_PARAMS) -> Iterable[tuple[int, int, int, float, StrutState]]:
    for ang in range(0, int(p.locker_door_max_deg) + 1):
        for side in (-1, +1):
            for leaf_sign in (-1, +1):
                for zs in p.locker_stay_z:
                    yield ang, side, leaf_sign, zs, solve_locker_stay(float(ang), side, leaf_sign, zs, p)
