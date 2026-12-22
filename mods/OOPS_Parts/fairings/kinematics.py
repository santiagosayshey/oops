"""Pure-Python closed-form 3D kinematics solver for OOPS RHF Reusable Hinged Fairings.

Zero ``bpy`` dependency so the solver is verified directly under ``.venv/bin/python``
and imported identically inside Blender 4.2.9 LTS.

Coordinate convention (Blender Z-up; ``io_object_mu`` maps Z-up -> KSP Y-up):
  - ``Z = 0.0``: Base mounting seam (``node_stack_bottom``, flush on upper tank).
  - ``+Z``: Forward toward the nose apex.
  - Parametric ``N``-petal symmetry (``petal_count`` = 2, 2, 3, 4 for 2.5m, 3.75m, 5.0m, 7.5m):
      * Petal ``k`` (``k = 0..N-1``) is centered at azimuth ``psi_k = 2*pi*k / N``,
        spanning ``phi in [-pi/N, +pi/N]`` around its outward radial axis ``u_r(k)``,
        and pivots outward by ``+theta`` around its flush tangent piano-hinge axis
        ``u_t(k)`` recessed at ``R + e_hinge`` (``e_hinge < 0`` so knuckles sit
        strictly flush inside ``R = D/2`` with zero external protrusion at ``0 deg``).
      * For ``N = 2`` (``RHF-25`` / ``RHF-37``), ``k = 0`` (``side = +1``, ``+X`` Right leaf)
        and ``k = 1`` (``side = -1``, ``-X`` Left leaf) are mirror-symmetric across ``X = 0``.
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


def aim_basis_z(origin: Vec3, target: Vec3, up_hint: Vec3 = (0.0, 1.0, 0.0)) -> Mat3:
    """Return right-handed column basis ``(ex, ey, ez)`` with ``ez`` along ``target - origin``."""
    ez = _unit(_sub(target, origin))
    ref = up_hint
    if abs(_dot(ez, _unit(ref))) > 0.98:
        ref = (0.0, 0.0, 1.0) if abs(ez[2]) < 0.9 else (1.0, 0.0, 0.0)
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


def rotate_point_by_basis(pt: Vec3, origin: Vec3, basis: Mat3) -> Vec3:
    """Transform local point ``pt`` in frame ``(origin, basis)`` back to world coordinates."""
    ex, ey, ez = basis
    return (
        origin[0] + ex[0] * pt[0] + ey[0] * pt[1] + ez[0] * pt[2],
        origin[1] + ex[1] * pt[0] + ey[1] * pt[1] + ez[1] * pt[2],
        origin[2] + ex[2] * pt[0] + ey[2] * pt[1] + ez[2] * pt[2],
    )


@dataclass(frozen=True)
class HeightSpec:
    """Discrete engine-plate-style height subtype for RHF fairings."""

    key: str
    label: str
    total_ratio_d: float  # Total height from Z=0 to apex in units of diameter D
    barrel_ratio_d: float  # Cylindrical lower barrel length above Short baseline (in D)
    latch_stations: int  # Number of cam-hook latch / striker pairs per vertical seam


HEIGHT_SUBTYPES: dict[str, HeightSpec] = {
    "Short": HeightSpec("Short", "Short (1.2D)", 1.2, 0.0, 3),
    "MedShort": HeightSpec("MedShort", "Med-Short (1.6D)", 1.6, 0.4, 4),
    "Medium": HeightSpec("Medium", "Medium (2.0D)", 2.0, 0.8, 4),
    "MedLong": HeightSpec("MedLong", "Med-Long (2.5D)", 2.5, 1.3, 5),
    "Long": HeightSpec("Long", "Long (3.0D)", 3.0, 1.8, 6),
    "ExtraLong": HeightSpec("ExtraLong", "Extra Long (3.5D)", 3.5, 2.3, 7),
    "ComicallyLong": HeightSpec("ComicallyLong", "Comically Long (4.0D)", 4.0, 2.8, 8),
}

HEIGHT_ORDER: tuple[str, ...] = (
    "Short",
    "MedShort",
    "Medium",
    "MedLong",
    "Long",
    "ExtraLong",
    "ComicallyLong",
)


@dataclass(frozen=True)
class DeckSpec:
    """Internal payload deck subtype definition."""

    key: str
    label: str
    node_offset_ratio_d: float  # node_stack_bottom2 Z offset in units of diameter D
    auto_sizing: bool


DECK_SUBTYPES: dict[str, DeckSpec] = {
    "TrussPedestal": DeckSpec("TrussPedestal", "Truss Pedestal (PAF)", 0.16, True),
    "FlatBulkhead": DeckSpec("FlatBulkhead", "Flat Cargo Bulkhead", 0.05, False),
    "DeployRail": DeckSpec("DeployRail", "Deploy Rail + Top Pedestal", 0.14, True),
}


@dataclass(frozen=True)
class RHFParams:
    """Parametric geometric & kinematic specification for an RHF N-petal clamshell fairing size."""

    name: str
    part_id: str
    diameter: float  # Outer diameter D (m)
    petal_count: int  # Symmetrical petals N (2, 2, 3, 4 across RHF-25/37/50/75)
    hinge_knuckle_count: int  # Interlocking Ti-6Al-4V piano knuckles per petal (5/7/7/9 by tier)
    hinge_bank_half_y_r: float  # Half-span along tangent axis of flush piano hinge bank (fraction of R)
    hinge_y_fracs: tuple[float, ...]  # Nominal outer hinge bank anchor stations (fractions of R)
    actuator_y_fracs: tuple[float, ...]  # Tangential positions of actuators per petal (fractions of R)
    adapter_diameters: tuple[float, ...]  # Supported auto-sizing mounting ring diameters (m)
    default_adapter_d: float  # Default mounting ring diameter when empty (m)

    # Dimensionless shell & collar proportions (fractions of radius R = D/2)
    # Option A: Flush Recessed Multi-Knuckle Titanium Piano Hinge (ZERO external bump beyond R!)
    z_hinge_r: float = 0.335  # Piano hinge pin centerline Z = 0.335 R (= 0.1675 D)
    leaf_base_above_hinge_r: float = 0.036  # Hairline horizontal parting seam slightly above pin so 90 deg bore > R
    collar_gap_r: float = 0.005  # Compressible thermal seal gap below leaf base outside hinge recess
    hinge_recess_depth_r: float = 0.056  # Recess pocket floor depth below z_hinge clearing 0..90 deg knuckle/heel swing
    hinge_recess_half_ang_deg: float = 15.0  # Angular half-width of chamfered flush hinge recess pocket
    hinge_offset_r: float = -0.030  # Recessed pin centerline inset (-0.030 R -> x_hinge = 0.970 R)
    hinge_pin_radius_r: float = 0.0095  # MoS2 steel hinge pin radius (35.6 mm dia on RHF-37)
    hinge_knuckle_radius_r: float = 0.0170  # Interlocking Ti-6Al-4V knuckle radius (outer R_max <= 0.998 R < R!)
    wall_thickness_r: float = 0.042  # Total shell structural depth (outer skin -> inner rib tips)
    skin_thickness_r: float = 0.018  # Outer structural skin thickness before orthogrid pocket
    collar_bore_r: float = 0.785  # Clear circular inner deck/bore radius (100% inboard of actuators)
    nose_tip_radius_r: float = 0.120  # Blunt thermal nose radius = 0.06 D = 0.12 R

    # Labyrinth thermal seam & cam-hook latch parameters (fractions of R)
    seam_lip_overlap_r: float = 0.010  # Stepped outer tongue overlap across X=0
    seam_clearance_r: float = 0.0015  # Nominal thermal gasket clearance between tongue & groove
    rope_seal_radius_r: float = 0.0045  # Braided graphite/Inconel rope seal radius
    striker_protrusion_r: float = 0.013  # Hardened steel striker pin reach into cam-hook pocket

    # Recessed 2-body telescoping actuator geometry (fractions of R)
    # Calibrated for flush-hinge x_hinge = 0.970 R: monotonic 0->90 deg extension, ~27% rod engagement,
    # >= 16 mm stroke reserve across all 4 sizes, generous hinge-pin & bore clearances, zero collisions.
    act_base_x_r: float = 0.822  # Lower stationary clevis X (recessed inside collar box wall, outboard of r_bore)
    act_base_z_r: float = 0.056  # Lower stationary clevis Z
    act_leaf_x0_r: float = 0.838  # Upper moving clevis X at 0 deg (on inner leaf gusset)
    act_leaf_z0_r: float = 0.336  # Upper moving clevis Z at 0 deg (tucked into actuator bay pocket)
    act_clevis_base_r: float = 0.020  # Heim rod-end + base cap dead length
    act_clevis_rod_r: float = 0.020  # Heim rod-end + jam nut dead length
    act_barrel_len_r: float = 0.228  # Outer hydraulic barrel length
    act_rod_len_r: float = 0.228  # Inner chrome piston rod length
    act_barrel_radius_r: float = 0.017  # Outer hydraulic barrel radius
    act_rod_radius_r: float = 0.010  # Inner chrome piston rod radius

    # Orthogrid density scaling
    rib_circ_bays_per_half: int = 8  # Circumferential bays around 180 deg leaf
    rib_ring_pitch_r: float = 0.28  # Axial pitch between circumferential stiffening rings

    @property
    def radius(self) -> float:
        return self.diameter * 0.5

    @property
    def petal_sector_rad(self) -> float:
        return 2.0 * math.pi / self.petal_count

    @property
    def petal_half_angle_rad(self) -> float:
        return math.pi / self.petal_count

    @property
    def total_hinges(self) -> int:
        return self.petal_count * len(self.hinge_y_fracs)

    @property
    def total_actuators(self) -> int:
        return self.petal_count * len(self.actuator_y_fracs)

    @property
    def z_hinge(self) -> float:
        return self.z_hinge_r * self.radius

    @property
    def z_leaf_base(self) -> float:
        return (self.z_hinge_r + self.leaf_base_above_hinge_r) * self.radius

    @property
    def z_collar_top(self) -> float:
        return self.z_leaf_base - self.collar_gap_r * self.radius

    @property
    def z_hinge_recess_floor(self) -> float:
        return (self.z_hinge_r - self.hinge_recess_depth_r) * self.radius

    @property
    def hinge_recess_half_ang_rad(self) -> float:
        return math.radians(self.hinge_recess_half_ang_deg)

    @property
    def hinge_bank_half_y(self) -> float:
        return self.hinge_bank_half_y_r * self.radius

    @property
    def hinge_knuckle_max_r(self) -> float:
        """Maximum radial extent of the recessed piano knuckles at the outer bank ends (must be <= R)."""
        return math.hypot(self.x_hinge + self.hinge_knuckle_radius, self.hinge_bank_half_y)

    @property
    def e_hinge(self) -> float:
        return self.hinge_offset_r * self.radius

    @property
    def x_hinge(self) -> float:
        return self.radius + self.e_hinge

    @property
    def wall_thickness(self) -> float:
        return self.wall_thickness_r * self.radius

    @property
    def skin_thickness(self) -> float:
        return self.skin_thickness_r * self.radius

    @property
    def r_bore(self) -> float:
        return self.collar_bore_r * self.radius

    @property
    def max_payload_radius(self) -> float:
        return max(self.adapter_diameters) * 0.5

    @property
    def act_barrel_len(self) -> float:
        return self.act_barrel_len_r * self.radius

    @property
    def act_rod_len(self) -> float:
        return self.act_rod_len_r * self.radius

    @property
    def act_clevis_base(self) -> float:
        return self.act_clevis_base_r * self.radius

    @property
    def act_clevis_rod(self) -> float:
        return self.act_clevis_rod_r * self.radius

    @property
    def act_barrel_radius(self) -> float:
        return self.act_barrel_radius_r * self.radius

    @property
    def act_rod_radius(self) -> float:
        return self.act_rod_radius_r * self.radius

    @property
    def hinge_pin_radius(self) -> float:
        return self.hinge_pin_radius_r * self.radius

    @property
    def hinge_knuckle_radius(self) -> float:
        return self.hinge_knuckle_radius_r * self.radius

    def total_height(self, height_key: str = "Medium") -> float:
        return HEIGHT_SUBTYPES[height_key].total_ratio_d * self.diameter

    def barrel_height(self, height_key: str = "Medium") -> float:
        return HEIGHT_SUBTYPES[height_key].barrel_ratio_d * self.diameter

    def ogive_start_z(self, height_key: str = "Medium") -> float:
        return self.z_leaf_base + self.barrel_height(height_key)

    def ogive_height(self, height_key: str = "Medium") -> float:
        return self.total_height(height_key) - self.ogive_start_z(height_key)

    def deck_node_z(self, deck_key: str) -> float:
        return DECK_SUBTYPES[deck_key].node_offset_ratio_d * self.diameter


RHF25_PARAMS = RHFParams(
    name="RHF-25 'Hippo'",
    part_id="oops-rhf-250",
    diameter=2.50,
    petal_count=2,
    hinge_knuckle_count=5,
    hinge_bank_half_y_r=0.140,
    hinge_y_fracs=(-0.140, +0.140),
    actuator_y_fracs=(-0.085, +0.085),
    adapter_diameters=(0.625, 1.25, 1.875),
    default_adapter_d=1.25,
    rib_circ_bays_per_half=6,
)

RHF37_PARAMS = RHFParams(
    name="RHF-37 'Saltie'",
    part_id="oops-rhf-375",
    diameter=3.75,
    petal_count=2,
    hinge_knuckle_count=7,
    hinge_bank_half_y_r=0.145,
    hinge_y_fracs=(-0.145, +0.145),
    actuator_y_fracs=(-0.095, +0.095),
    adapter_diameters=(0.625, 1.25, 1.875, 2.50),
    default_adapter_d=1.875,
    rib_circ_bays_per_half=8,
)

RHF50_PARAMS = RHFParams(
    name="RHF-50 'Deinosuchus'",
    part_id="oops-rhf-500",
    diameter=5.00,
    petal_count=3,
    hinge_knuckle_count=7,
    hinge_bank_half_y_r=0.145,
    hinge_y_fracs=(-0.145, +0.145),
    actuator_y_fracs=(-0.095, +0.095),
    adapter_diameters=(1.25, 1.875, 2.50, 3.75),
    default_adapter_d=2.50,
    rib_circ_bays_per_half=10,
)

RHF75_PARAMS = RHFParams(
    name="RHF-75 'Megalodon'",
    part_id="oops-rhf-750",
    diameter=7.50,
    petal_count=4,
    hinge_knuckle_count=9,
    hinge_bank_half_y_r=0.145,
    hinge_y_fracs=(-0.145, +0.145),
    actuator_y_fracs=(-0.095, +0.095),
    adapter_diameters=(1.875, 2.50, 3.75, 5.00),
    default_adapter_d=3.75,
    rib_circ_bays_per_half=12,
)

FAMILY_PARAMS: dict[str, RHFParams] = {
    "oops-rhf-250": RHF25_PARAMS,
    "oops-rhf-375": RHF37_PARAMS,
    "oops-rhf-500": RHF50_PARAMS,
    "oops-rhf-750": RHF75_PARAMS,
}


# ---------------------------------------------------------------------------
# C1-continuous spherically-blunted tangent-ogive Outer Mold Line (OML)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class OgiveConstants:
    """Closed-form geometry constants for the spherically-blunted tangent ogive."""

    r_base: float
    length: float
    r_nose: float
    rho: float  # Ogive arc radius
    z_sphere: float  # Center Z of spherical nose cap (relative to ogive start)
    z_tangent: float  # C1 tangent join height (relative to ogive start)
    r_tangent: float  # C1 tangent join radius


def ogive_constants(p: RHFParams, height_key: str = "Medium") -> OgiveConstants:
    """Compute exact C1 tangent-ogive parameters for ``(p, height_key)``."""
    r = p.radius
    length = p.ogive_height(height_key)
    r_n = p.nose_tip_radius_r * r
    z_s = length - r_n
    rho = ((r * r - r_n * r_n) + z_s * z_s) / (2.0 * (r - r_n))
    r_t = r_n * (rho - r) / (rho - r_n)
    z_t = z_s * rho / (rho - r_n)
    return OgiveConstants(
        r_base=r,
        length=length,
        r_nose=r_n,
        rho=rho,
        z_sphere=z_s,
        z_tangent=z_t,
        r_tangent=r_t,
    )


def oml_radius_and_slope(z: float, p: RHFParams, height_key: str = "Medium") -> tuple[float, float]:
    """Return ``(r_outer, dr_dz)`` at height ``z`` along the fairing OML."""
    z_og0 = p.ogive_start_z(height_key)
    h_tot = p.total_height(height_key)
    if z <= z_og0:
        return (p.radius, 0.0)
    if z >= h_tot:
        return (0.0, -1e6)

    og = ogive_constants(p, height_key)
    dz = z - z_og0
    if dz <= og.z_tangent:
        rad = math.sqrt(max(0.0, og.rho * og.rho - dz * dz))
        r_out = rad - (og.rho - og.r_base)
        slope = -dz / max(rad, 1e-9)
        return (max(0.0, r_out), slope)

    # Spherical blunt thermal nose cap
    ds = dz - og.z_sphere
    rad = math.sqrt(max(0.0, og.r_nose * og.r_nose - ds * ds))
    slope = -ds / max(rad, 1e-6)
    return (rad, slope)


def oml_profile_samples(
    p: RHFParams,
    height_key: str = "Medium",
    barrel_steps: int = 8,
    ogive_steps: int = 24,
    cap_steps: int = 6,
) -> list[tuple[float, float]]:
    """Return ordered ``(r_outer, z)`` OML samples from ``z_leaf_base`` to apex ``total_height``."""
    z0 = p.z_leaf_base
    z_og0 = p.ogive_start_z(height_key)
    og = ogive_constants(p, height_key)
    pts: list[tuple[float, float]] = [(p.radius, z0)]

    # Barrel section (skip intermediate points if Short with zero barrel)
    if z_og0 - z0 > 1e-5:
        for i in range(1, barrel_steps + 1):
            z = z0 + (z_og0 - z0) * (i / barrel_steps)
            pts.append((p.radius, z))

    # Ogive curve up to C1 nose-cap tangent join
    for i in range(1, ogive_steps + 1):
        u = i / ogive_steps
        dz = og.z_tangent * u
        r_out, _ = oml_radius_and_slope(z_og0 + dz, p, height_key)
        pts.append((r_out, z_og0 + dz))

    # Spherical blunt thermal nose cap up to apex (stopping just before r=0 for clean cap)
    ang0 = math.atan2(og.r_tangent, og.z_tangent - og.z_sphere)
    for i in range(1, cap_steps + 1):
        u = i / cap_steps
        ang = ang0 * (1.0 - u)
        r_out = og.r_nose * math.sin(ang)
        z = z_og0 + og.z_sphere + og.r_nose * math.cos(ang)
        pts.append((r_out, z))

    return pts


def latch_station_heights(p: RHFParams, height_key: str = "Medium") -> list[float]:
    """Return Z coordinates of the alternating cam-hook latch / striker stations along the seam."""
    spec = HEIGHT_SUBTYPES[height_key]
    z_start = p.z_leaf_base + 0.14 * p.radius
    z_end = p.ogive_start_z(height_key) + 0.62 * p.ogive_height(height_key)
    n = spec.latch_stations
    if n == 1:
        return [0.5 * (z_start + z_end)]
    return [z_start + (z_end - z_start) * (i / (n - 1)) for i in range(n)]


def piano_knuckle_spans(
    p: RHFParams,
    gap_r: float = 0.0022,
) -> tuple[list[tuple[float, float]], list[tuple[float, float]]]:
    """Return ``(collar_spans, leaf_spans)`` of ``(y0, y1)`` tangential bounds for interlocking knuckles.

    Even indices (``0, 2, ..., K-1``) belong to the stationary base collar so both outer ends of the
    MoS2 steel hinge pin are captured cleanly; odd indices (``1, 3, ..., K-2``) belong to the pivoting leaf.
    """
    k_tot = p.hinge_knuckle_count
    if k_tot < 3 or k_tot % 2 == 0:
        raise ValueError(f"hinge_knuckle_count must be odd >= 3, got {k_tot}")
    gap = gap_r * p.radius
    w_tot = 2.0 * p.hinge_bank_half_y
    w_knuck = (w_tot - (k_tot - 1) * gap) / k_tot
    if w_knuck <= 0.0:
        raise ValueError("Piano knuckle width non-positive")
    y_start = -p.hinge_bank_half_y
    collar_spans: list[tuple[float, float]] = []
    leaf_spans: list[tuple[float, float]] = []
    for i in range(k_tot):
        y0 = y_start + i * (w_knuck + gap)
        y1 = y0 + w_knuck
        if i % 2 == 0:
            collar_spans.append((y0, y1))
        else:
            leaf_spans.append((y0, y1))
    return collar_spans, leaf_spans


# ---------------------------------------------------------------------------
# Parametric N-petal clamshell pivot & 2-body telescoping actuator kinematics
# ---------------------------------------------------------------------------


def petal_azimuth_rad(petal_idx: int, p: RHFParams) -> float:
    """Return centerline azimuth ``psi_k = 2*pi*k / N`` for petal ``petal_idx``."""
    if not (0 <= petal_idx < p.petal_count):
        raise ValueError(f"petal_idx must be in [0, {p.petal_count - 1}], got {petal_idx}")
    return 2.0 * math.pi * petal_idx / p.petal_count


def petal_hinge_pivot_world(petal_idx: int, p: RHFParams) -> Vec3:
    """Return world tangent-hinge pivot origin for petal ``petal_idx``."""
    psi = petal_azimuth_rad(petal_idx, p)
    return (p.x_hinge * math.cos(psi), p.x_hinge * math.sin(psi), p.z_hinge)


def petal_point_world(
    pt_closed: Vec3,
    petal_idx: int,
    theta_deg: float,
    p: RHFParams,
) -> Vec3:
    """Transform a point fixed on petal ``petal_idx`` from closed (``0 deg``) to ``theta_deg``."""
    psi = petal_azimuth_rad(petal_idx, p)
    cp, sp = math.cos(psi), math.sin(psi)
    # Outward radial u_r = (cp, sp, 0), tangent hinge axis u_t = (-sp, cp, 0)
    px = p.x_hinge * cp
    py = p.x_hinge * sp
    pz = p.z_hinge
    rx = pt_closed[0] - px
    ry = pt_closed[1] - py
    dz = pt_closed[2] - pz

    dr = rx * cp + ry * sp
    dt = -rx * sp + ry * cp

    ang = math.radians(theta_deg)
    ca, sa = math.cos(ang), math.sin(ang)
    dr_rot = dr * ca + dz * sa
    dz_rot = -dr * sa + dz * ca
    return (
        px + dr_rot * cp - dt * sp,
        py + dr_rot * sp + dt * cp,
        pz + dz_rot,
    )


def hinge_pivot_world(side: int, p: RHFParams) -> Vec3:
    """Return world pivot origin for ``side = +1`` (Right +X) or ``side = -1`` (Left -X)."""
    if side not in (-1, 1):
        raise ValueError(f"side must be +1 or -1, got {side}")
    return (side * p.x_hinge, 0.0, p.z_hinge)


def leaf_rotation_y_rad(side: int, theta_deg: float) -> float:
    """Return Blender Y-axis Euler rotation (rad) opening leaf ``side`` by ``theta_deg``."""
    return side * math.radians(theta_deg)


def leaf_point_world(pt_closed: Vec3, side: int, theta_deg: float, p: RHFParams) -> Vec3:
    """Transform a point fixed on leaf ``side`` from closed (``0 deg``) to open ``theta_deg``."""
    pivot_x = side * p.x_hinge
    pivot_z = p.z_hinge
    dx = pt_closed[0] - pivot_x
    dz = pt_closed[2] - pivot_z
    ang = leaf_rotation_y_rad(side, theta_deg)
    c = math.cos(ang)
    s = math.sin(ang)
    return (
        pivot_x + dx * c + dz * s,
        pt_closed[1],
        pivot_z - dx * s + dz * c,
    )


@dataclass(frozen=True)
class ActuatorState:
    """Exact 3D 2-body telescoping actuator state for one cylinder at ``theta_deg``."""

    side: int
    y_pos: float
    theta_deg: float
    p_base: Vec3
    p_leaf: Vec3
    length: float
    axis_unit: Vec3

    barrel_basis: Mat3
    barrel_quat: tuple[float, float, float, float]
    rod_basis: Mat3
    rod_quat: tuple[float, float, float, float]

    # Exact pin alignment verification (must be 0.000 mm)
    pin_drift_base_m: float
    pin_drift_leaf_m: float

    # Telescoping internal clearances (all must remain positive)
    rod_engagement_m: float
    rod_engagement_ratio: float  # engaged length / L_rod
    stroke_reserve_m: float  # piston head to barrel base cap clearance
    mouth_clearance_m: float  # barrel gland mouth to rod clevis shoulder clearance

    # Spatial collision clearances (all must remain positive)
    hinge_pin_clearance_m: float
    bore_clearance_m: float
    deck_clearance_m: float
    hull_clearance_m: float
    collar_rim_clearance_m: float


def _point_to_segment_dist_2d(px: float, pz: float, ax: float, az: float, bx: float, bz: float) -> float:
    vx = bx - ax
    vz = bz - az
    len2 = vx * vx + vz * vz
    if len2 < 1e-12:
        return math.hypot(px - ax, pz - az)
    t = max(0.0, min(1.0, ((px - ax) * vx + (pz - az) * vz) / len2))
    cx = ax + t * vx
    cz = az + t * vz
    return math.hypot(px - cx, pz - cz)


def solve_actuator(theta_deg: float, side: int, y_pos: float, p: RHFParams) -> ActuatorState:
    """Solve closed-form 3D 2-body telescoping actuator kinematics at ``theta_deg``."""
    p_base: Vec3 = (side * p.act_base_x_r * p.radius, y_pos, p.act_base_z_r * p.radius)
    p_leaf_closed: Vec3 = (side * p.act_leaf_x0_r * p.radius, y_pos, p.act_leaf_z0_r * p.radius)
    p_leaf = leaf_point_world(p_leaf_closed, side, theta_deg, p)

    vec = _sub(p_leaf, p_base)
    length = _norm(vec)
    axis_unit = _unit(vec)

    # Local +Z of Barrel points from p_base -> p_leaf; local +Z of Rod points from p_leaf -> p_base
    barrel_basis = aim_basis_z(p_base, p_leaf, up_hint=(0.0, 1.0, 0.0))
    rod_basis = aim_basis_z(p_leaf, p_base, up_hint=(0.0, 1.0, 0.0))
    barrel_quat = basis_to_quaternion(barrel_basis)
    rod_quat = basis_to_quaternion(rod_basis)

    # Verify exact pin reconstruction (0.000 mm drift check)
    recon_leaf_from_barrel = rotate_point_by_basis((0.0, 0.0, length), p_base, barrel_basis)
    recon_base_from_rod = rotate_point_by_basis((0.0, 0.0, length), p_leaf, rod_basis)
    pin_drift_leaf_m = _norm(_sub(recon_leaf_from_barrel, p_leaf))
    pin_drift_base_m = _norm(_sub(recon_base_from_rod, p_base))

    # Telescoping geometry along axis s in [0, length]
    barrel_start = p.act_clevis_base
    barrel_end = barrel_start + p.act_barrel_len
    rod_end = length - p.act_clevis_rod
    rod_start = rod_end - p.act_rod_len

    rod_engagement_m = min(barrel_end, rod_end) - max(barrel_start, rod_start)
    rod_engagement_ratio = rod_engagement_m / p.act_rod_len
    stroke_reserve_m = rod_start - barrel_start
    mouth_clearance_m = rod_end - barrel_end

    # Distance from hinge pin centerline to actuator centerline in X-Z plane
    hx = side * p.x_hinge
    hz = p.z_hinge
    d_hinge_center = _point_to_segment_dist_2d(hx, hz, p_base[0], p_base[2], p_leaf[0], p_leaf[2])
    hinge_pin_clearance_m = d_hinge_center - (p.act_barrel_radius + p.hinge_pin_radius)

    # Check radial bore clearance against max supported payload diameter along the actuator body
    min_r_outer_cyl = float("inf")
    max_r_outer_cyl_inside_shell = -float("inf")
    for k in range(21):
        u = k / 20.0
        s = barrel_start + (rod_end - barrel_start) * u
        cyl_r = p.act_barrel_radius if s <= barrel_end else p.act_rod_radius
        pt = _add(p_base, _scale(axis_unit, s))
        r_cyl_axis = math.hypot(pt[0], pt[1])
        min_r_outer_cyl = min(min_r_outer_cyl, r_cyl_axis - cyl_r)
        if theta_deg <= 0.5:
            max_r_outer_cyl_inside_shell = max(max_r_outer_cyl_inside_shell, r_cyl_axis + cyl_r)

    bore_clearance_m = min_r_outer_cyl - p.max_payload_radius
    deck_clearance_m = min_r_outer_cyl - p.r_bore
    hull_clearance_m = (
        p.radius - max_r_outer_cyl_inside_shell if theta_deg <= 0.5 else p.radius
    )

    # Clearance above stationary collar outer rim at x = side * R (only meaningful when actuator crosses |x|=R)
    if abs(p_leaf[0]) > p.radius and abs(p_leaf[0] - p_base[0]) > 1e-9:
        t_rim = (side * p.radius - p_base[0]) / (p_leaf[0] - p_base[0])
        z_at_rim = p_base[2] + t_rim * (p_leaf[2] - p_base[2])
        # Account for barrel/rod radius projected vertically onto collar rim
        s_at_rim = t_rim * length
        cyl_r = p.act_barrel_radius if s_at_rim <= barrel_end else p.act_rod_radius
        cos_slope = abs(axis_unit[0])
        z_bottom_at_rim = z_at_rim - cyl_r / max(cos_slope, 0.35)
        collar_rim_clearance_m = z_bottom_at_rim - p.z_collar_top
    else:
        # Actuator stays entirely inside collar pocket; check pocket rim wall clearance
        collar_rim_clearance_m = p.radius - max(abs(p_base[0]), abs(p_leaf[0]))

    return ActuatorState(
        side=side,
        y_pos=y_pos,
        theta_deg=float(theta_deg),
        p_base=p_base,
        p_leaf=p_leaf,
        length=length,
        axis_unit=axis_unit,
        barrel_basis=barrel_basis,
        barrel_quat=barrel_quat,
        rod_basis=rod_basis,
        rod_quat=rod_quat,
        pin_drift_base_m=pin_drift_base_m,
        pin_drift_leaf_m=pin_drift_leaf_m,
        rod_engagement_m=rod_engagement_m,
        rod_engagement_ratio=rod_engagement_ratio,
        stroke_reserve_m=stroke_reserve_m,
        mouth_clearance_m=mouth_clearance_m,
        hinge_pin_clearance_m=hinge_pin_clearance_m,
        bore_clearance_m=bore_clearance_m,
        deck_clearance_m=deck_clearance_m,
        hull_clearance_m=hull_clearance_m,
        collar_rim_clearance_m=collar_rim_clearance_m,
    )


@dataclass(frozen=True)
class FairingState:
    """Complete parametric N-petal fairing kinematic state at opening angle ``theta_deg``."""

    theta_deg: float
    height_key: str
    petal_count: int
    actuators_right: tuple[ActuatorState, ...]
    actuators_left: tuple[ActuatorState, ...]
    min_shell_z_m: float
    min_shell_collar_clearance_m: float
    min_neighbor_petal_clearance_m: float  # Min gap between adjacent petals across seam plane (0 at 0 deg, >0 for theta>0)
    min_seam_x_gap_m: float  # Min labyrinth tongue-to-groove normal gap between adjacent petals
    min_striker_x_gap_m: float  # Min striker-pin-to-pocket normal gap between adjacent petals
    bore_clear_x_m: float  # Min radial bore clearance of petal shell along u_r(0) (must be > R at 90 deg)


def solve_fairing_state(
    theta_deg: float,
    p: RHFParams = RHF37_PARAMS,
    height_key: str = "Medium",
) -> FairingState:
    """Solve full N-petal clamshell kinematics and clearance checks at ``theta_deg``."""
    act_r = tuple(solve_actuator(theta_deg, +1, y_f * p.radius, p) for y_f in p.actuator_y_fracs)
    act_l = tuple(solve_actuator(theta_deg, -1, y_f * p.radius, p) for y_f in p.actuator_y_fracs)

    # Sample petal 0 across its true sector phi in [-pi/N, +pi/N] for Z, collar, bore, & neighbor clearance
    profile = oml_profile_samples(p, height_key, barrel_steps=6, ogive_steps=16, cap_steps=4)
    half_ang = p.petal_half_angle_rad
    recess_half_ang = p.hinge_recess_half_ang_rad
    # Unit normal to the symmetry plane at azimuth +pi/N pointing INTO petal 0's half-space
    n_sep_x = math.sin(half_ang)
    n_sep_y = -math.cos(half_ang)

    min_shell_z = float("inf")
    min_collar_clear = float("inf")
    min_radial_bore = float("inf")
    min_neighbor_clear = float("inf")

    # 13 azimuth samples spanning petal 0 including right at the hinge spine (0) and recess edges
    phi_samples = sorted(
        {
            -half_ang + (2.0 * half_ang) * (i / 10.0)
            for i in range(11)
        }
        | {-recess_half_ang, 0.0, +recess_half_ang, -(recess_half_ang + 0.02), +(recess_half_ang + 0.02)}
    )
    phi_samples = [ph for ph in phi_samples if -half_ang - 1e-9 <= ph <= half_ang + 1e-9]

    for r_out, z in profile:
        r_in = max(0.0, r_out - p.wall_thickness)
        for phi in phi_samples:
            c_phi, s_phi = math.cos(phi), math.sin(phi)
            for rad in (r_out, r_in):
                x_closed = rad * c_phi
                y_closed = rad * s_phi
                pt0 = petal_point_world((x_closed, y_closed, z), 0, theta_deg, p)
                min_shell_z = min(min_shell_z, pt0[2])
                min_radial_bore = min(min_radial_bore, math.hypot(pt0[0], pt0[1]))

                # Neighbor-petal separation across symmetry plane alpha = +pi/N (doubled by N-fold symmetry)
                # Also verify against symmetry plane alpha = -pi/N (via |y| symmetry)
                d_plane_pos = pt0[0] * n_sep_x + pt0[1] * n_sep_y
                d_plane_neg = pt0[0] * n_sep_x - pt0[1] * n_sep_y
                min_neighbor_clear = min(min_neighbor_clear, 2.0 * min(d_plane_pos, d_plane_neg))

                # Distance above stationary stepped collar cylinder:
                # Inside flush hinge recess arc (|ang| <= recess_half_ang) collar drops to z_hinge_recess_floor;
                # outside recess arc collar rises to z_collar_top for a crisp hairline horizontal seam.
                r_pt = math.hypot(pt0[0], pt0[1])
                ang_pt = abs(math.atan2(pt0[1], pt0[0]))
                z_col_local = p.z_hinge_recess_floor if ang_pt <= recess_half_ang + 1e-4 else p.z_collar_top
                if r_pt <= p.radius + 1e-6:
                    min_collar_clear = min(min_collar_clear, pt0[2] - z_col_local)
                else:
                    dz_c = max(0.0, pt0[2] - z_col_local)
                    dr_c = r_pt - p.radius
                    min_collar_clear = min(min_collar_clear, math.hypot(dr_c, dz_c))

    # Direct 3D check between seam-edge points on petal 0 (+pi/N) and adjacent petal 1 (+pi/N)
    c_sep, s_sep = math.cos(half_ang), math.sin(half_ang)
    for r_out, z in profile:
        r_in = max(0.0, r_out - p.wall_thickness)
        for rad in (r_out, r_in):
            p_seam_closed = (rad * c_sep, rad * s_sep, z)
            p0_seam = petal_point_world(p_seam_closed, 0, theta_deg, p)
            p1_seam = petal_point_world(p_seam_closed, 1, theta_deg, p)
            normal_sep = (p0_seam[0] - p1_seam[0]) * n_sep_x + (p0_seam[1] - p1_seam[1]) * n_sep_y
            min_neighbor_clear = min(min_neighbor_clear, normal_sep)

    # Also check lowest point of rotating hinge clevis tang around hinge pin
    min_knuckle_z = p.z_hinge - p.hinge_knuckle_radius
    min_shell_z = min(min_shell_z, min_knuckle_z)

    # Check stepped labyrinth seam tongue (petal 0) vs groove (adjacent petal 1) along true seam normal n_sep
    w_lip = p.seam_lip_overlap_r * p.radius
    c_seam = p.seam_clearance_r * p.radius
    min_seam_gap = float("inf")
    for r_out, z in profile:
        if r_out < p.wall_thickness * 1.2:
            continue
        r_mid = r_out - 0.25 * p.wall_thickness
        sx, sy = r_mid * c_sep, r_mid * s_sep
        p_tongue = petal_point_world((sx - w_lip * n_sep_x, sy - w_lip * n_sep_y, z), 0, theta_deg, p)
        p_groove = petal_point_world(
            (sx - (w_lip + c_seam) * n_sep_x, sy - (w_lip + c_seam) * n_sep_y, z), 1, theta_deg, p
        )
        gap_n = (p_tongue[0] - p_groove[0]) * n_sep_x + (p_tongue[1] - p_groove[1]) * n_sep_y
        min_seam_gap = min(min_seam_gap, gap_n)

    # Check striker pin tip (petal 0) vs cam-hook pocket back wall (adjacent petal 1) along true seam normal n_sep
    s_reach = p.striker_protrusion_r * p.radius
    min_striker_gap = float("inf")
    for z_latch in latch_station_heights(p, height_key):
        r_out, _ = oml_radius_and_slope(z_latch, p, height_key)
        r_latch = max(0.0, r_out - 0.5 * p.wall_thickness)
        sx, sy = r_latch * c_sep, r_latch * s_sep
        p_striker_tip = petal_point_world((sx - s_reach * n_sep_x, sy - s_reach * n_sep_y, z_latch), 0, theta_deg, p)
        p_pocket_wall = petal_point_world(
            (sx - (s_reach + 0.004 * p.radius) * n_sep_x, sy - (s_reach + 0.004 * p.radius) * n_sep_y, z_latch),
            1,
            theta_deg,
            p,
        )
        gap_n = (p_striker_tip[0] - p_pocket_wall[0]) * n_sep_x + (p_striker_tip[1] - p_pocket_wall[1]) * n_sep_y
        min_striker_gap = min(min_striker_gap, gap_n)

    return FairingState(
        theta_deg=float(theta_deg),
        height_key=height_key,
        petal_count=p.petal_count,
        actuators_right=act_r,
        actuators_left=act_l,
        min_shell_z_m=min_shell_z,
        min_shell_collar_clearance_m=min_collar_clear,
        min_neighbor_petal_clearance_m=min_neighbor_clear,
        min_seam_x_gap_m=min_seam_gap,
        min_striker_x_gap_m=min_striker_gap,
        bore_clear_x_m=min_radial_bore,
    )


def verify_fairing(
    p: RHFParams = RHF37_PARAMS,
    height_key: str = "Medium",
    angles_deg: Iterable[int] = range(0, 91),
) -> dict[str, float]:
    """Run full 0..90 deg kinematic verification and return engineering summary metrics."""
    states = [solve_fairing_state(a, p, height_key) for a in angles_deg]
    all_acts = [act for st in states for act in (*st.actuators_right, *st.actuators_left)]

    s0 = solve_fairing_state(0.0, p, height_key)
    s1 = solve_fairing_state(1.0, p, height_key)
    s90 = solve_fairing_state(90.0, p, height_key)

    # Angular margin between flush piano-hinge recess pocket and adjacent petal's sector boundary (+/- pi/N)
    blister_sector_margin_deg = math.degrees(p.petal_half_angle_rad - p.hinge_recess_half_ang_rad)
    # Flushness protrusion beyond outer mold line R = D/2 (must be <= 0.0 mm for Option A flush piano hinge!)
    hinge_protrusion_mm = (p.hinge_knuckle_max_r - p.radius) * 1000.0
    open_states = [st for st in states if st.theta_deg >= 1.0]

    return {
        "diameter_m": p.diameter,
        "petal_count": float(p.petal_count),
        "hinge_knuckle_count": float(p.hinge_knuckle_count),
        "hinge_protrusion_mm": hinge_protrusion_mm,
        "total_height_m": p.total_height(height_key),
        "z_hinge_m": p.z_hinge,
        "x_hinge_m": p.x_hinge,
        "max_pin_drift_mm": max(max(a.pin_drift_base_m, a.pin_drift_leaf_m) for a in all_acts) * 1000.0,
        "act_len_closed_m": s0.actuators_right[0].length,
        "act_len_open_m": s90.actuators_right[0].length,
        "act_stroke_m": s90.actuators_right[0].length - s0.actuators_right[0].length,
        "min_rod_engagement_mm": min(a.rod_engagement_m for a in all_acts) * 1000.0,
        "min_rod_engagement_pct": min(a.rod_engagement_ratio for a in all_acts) * 100.0,
        "min_stroke_reserve_mm": min(a.stroke_reserve_m for a in all_acts) * 1000.0,
        "min_mouth_clearance_mm": min(a.mouth_clearance_m for a in all_acts) * 1000.0,
        "min_hinge_pin_clearance_mm": min(a.hinge_pin_clearance_m for a in all_acts) * 1000.0,
        "min_act_bore_clearance_mm": min(a.bore_clearance_m for a in all_acts) * 1000.0,
        "min_act_deck_clearance_mm": min(a.deck_clearance_m for a in all_acts) * 1000.0,
        "min_act_hull_clearance_mm": min(a.hull_clearance_m for a in all_acts) * 1000.0,
        "min_collar_rim_clearance_mm": min(a.collar_rim_clearance_m for a in all_acts) * 1000.0,
        "min_shell_z_mm": min(st.min_shell_z_m for st in states) * 1000.0,
        "min_shell_collar_clearance_mm": min(st.min_shell_collar_clearance_m for st in states) * 1000.0,
        "min_neighbor_petal_clearance_mm": min(st.min_neighbor_petal_clearance_m for st in states) * 1000.0,
        "min_neighbor_open_gap_mm": (
            min(st.min_neighbor_petal_clearance_m for st in open_states) * 1000.0
            if open_states
            else s1.min_neighbor_petal_clearance_m * 1000.0
        ),
        "open90_neighbor_gap_mm": s90.min_neighbor_petal_clearance_m * 1000.0,
        "blister_sector_margin_deg": blister_sector_margin_deg,
        "min_seam_x_gap_mm": min(st.min_seam_x_gap_m for st in states) * 1000.0,
        "min_striker_x_gap_mm": min(st.min_striker_x_gap_m for st in states) * 1000.0,
        "open90_bore_clearance_mm": (s90.bore_clear_x_m - p.radius) * 1000.0,
        "open90_min_shell_z_mm": s90.min_shell_z_m * 1000.0,
    }


def smooth_deploy_angle(u: float) -> float:
    """Smootherstep easing mapping normalized timeline ``u in [0, 1]`` to ``0..90 deg``."""
    t = max(0.0, min(1.0, float(u)))
    s = t * t * t * (t * (t * 6.0 - 15.0) + 10.0)
    return 90.0 * s
