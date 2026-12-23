"""Pure-Python specs, crown surface & hatch/riser kinematics for the 4-part OOPS `PRS` parachute family.

Zero ``bpy`` / ``numpy`` so everything here (and `housing_mesh.py`) runs inside ``.venv/bin/python``.

Axis law (Blender Z-up -> ``io_object_mu`` -> Unity ``(X, Z, Y)``), verified against ReStock `.mu`s:
  - Radial (`PRS-R1/R2`):  OUTWARD = ``-Y`` (doors, crown, LED); INWARD hull tuck = ``+Y``; nose = ``+Z``.
    Heights are written as ``d`` (outward depth, metres), so ``y = -d`` everywhere.
  - Inline (`PRS-I06/I12`): bay mouth faces ``+Y``; stack axis ``Z``; azimuth ``phi`` runs from ``+Y`` toward ``+X``.
"""

from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Literal

Vec2 = tuple[float, float]
Vec3 = tuple[float, float, float]

RoleKind = Literal["main", "drogue", "drag"]
CanopyShape = Literal["main_dgb", "drogue_ribbon", "drag_cruciform"]

NOMINAL_OPEN_DEG: float = 105.0
SAFETY_OPEN_DEG: float = 110.0
MIN_SURFACE_CLEAR_M: float = 0.0020  # Hard floor between distinct sub-meshes (kills Deferred Z-shimmer)
BAY_STENCIL_FRAC: float = 0.55       # Inline tray panel carrying the repack stencil, as a fraction of the bay half arc
SEAM_M: float = 0.0023               # Every door panel seam

# `restock-parachute-radial-1.mu` bounds relative to its root, as imported by io_object_mu (Blender frame).
RESTOCK_RADIAL1_BASE_Y: Vec2 = (-0.0946, +0.0454)
RESTOCK_RADIAL1_CAP_Y: Vec2 = (-0.1222, -0.0560)
RADIAL_NODE_ATTACH: tuple[float, ...] = (0.0, 0.0, 0.0, 0.0, 0.0, -1.0)

# Live `dockingPort2` (SSPXr `sspx-docking-125-2`) radial envelope above `node_stack_bottom`.
DOCKING_PORT_2_HEIGHT_M: float = 0.2829
DOCKING_PORT_2_PROFILE: tuple[Vec2, ...] = (
    (0.0000, 0.6227), (0.0620, 0.6227), (0.0800, 0.4762),
    (0.1600, 0.4577), (0.2400, 0.4567), (0.2829, 0.4567),
)
DOCKING_PORT_2_RECESSED_HATCH_MAX_R_M: float = 0.4114


def docking_port_2_radius_at(y_above_top: float) -> float:
    """Outer radius of live `dockingPort2` at `y_above_top` over the wafer's top node."""
    if y_above_top < 0.0 or y_above_top > DOCKING_PORT_2_HEIGHT_M + 1e-6:
        return 0.0
    for (y0, r0), (y1, r1) in zip(DOCKING_PORT_2_PROFILE, DOCKING_PORT_2_PROFILE[1:]):
        if y0 - 1e-9 <= y_above_top <= y1 + 1e-9:
            return r0 + (r1 - r0) * (y_above_top - y0) / (y1 - y0)
    return DOCKING_PORT_2_PROFILE[-1][1]


# ---------------------------------------------------------------------------
# Canopy roles (one shared riser/skirt plane per part -> one shared armature)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class CanopyRole:
    role: RoleKind
    shape: CanopyShape
    radius_m: float


ROLE_SHAPES: dict[RoleKind, CanopyShape] = {
    "main": "main_dgb", "drogue": "drogue_ribbon", "drag": "drag_cruciform",
}


def _roles(**radii: float) -> tuple[CanopyRole, ...]:
    return tuple(CanopyRole(k, ROLE_SHAPES[k], r) for k, r in radii.items())  # type: ignore[index]


# ---------------------------------------------------------------------------
# Radial conformal pods
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class RadialPodSpec:
    """Curved-rectangle pod: parallel flanks, rounded corners, constant-radius shoulders (`-Y` outward)."""

    part_id: str
    code: str
    nickname: str
    width_m: float
    length_m: float
    depth_m: float
    tuck_m: float            # Flange skirt reach into the parent hull (+Y)
    flange_d_m: float        # Flange ledge height off the hull
    ledge_w_m: float         # Bolted flange ledge width outside the shell foot
    # Curved-rectangle crown
    corner_r_m: float        # Plan corner radius of the flange outline
    shoulder_w_m: float      # Width of the rounded shoulder, inboard of the shell foot
    shoulder_p: float        # Shoulder fullness (2 = elliptical)
    crown_x_m: float         # Extra fall from centreline to flank
    crown_z_m: float         # Extra fall from mid-length to either end
    # Bay aperture (rounded rectangle, centred on X)
    ap_half_w_m: float
    ap_z_min_m: float
    ap_z_max_m: float
    ap_corner_r_m: float
    collar_w_m: float        # Role-trim collar around the aperture
    band_z_m: Vec2           # Role-trim band across both doors
    door_t_m: float
    rabbet_w_m: float        # Door landing ledge width
    pocket_floor_d_m: float
    led_z_m: float
    led_hole_r_m: float
    canopy_root_z_m: float
    riser_len_m: float
    skirt_len_m: float
    roles: tuple[CanopyRole, ...]

    @property
    def ap_mid_z_m(self) -> float:
        return 0.5 * (self.ap_z_min_m + self.ap_z_max_m)

    @property
    def ap_half_l_m(self) -> float:
        return 0.5 * (self.ap_z_max_m - self.ap_z_min_m)

    @property
    def hinge_x_m(self) -> float:
        """Hinge axis runs exactly on the door's outer edge, so the seam never closes up in the sweep."""
        return self.ap_half_w_m - SEAM_M

    @property
    def foot_d_m(self) -> float:
        return self.flange_d_m - 0.003


PRS_R1 = RadialPodSpec(
    part_id="oops-prs-radial-1", code="PRS-R1", nickname="Levante",
    width_m=0.240, length_m=0.440, depth_m=0.080, tuck_m=0.015,
    flange_d_m=0.0100, ledge_w_m=0.0130,
    corner_r_m=0.0640, shoulder_w_m=0.0460, shoulder_p=2.15, crown_x_m=0.0150, crown_z_m=0.0080,
    ap_half_w_m=0.0740, ap_z_min_m=-0.1230, ap_z_max_m=0.0930, ap_corner_r_m=0.0200,
    collar_w_m=0.0110, band_z_m=(0.0500, 0.0740),
    door_t_m=0.0040, rabbet_w_m=0.0050, pocket_floor_d_m=0.0040,
    led_z_m=0.1500, led_hole_r_m=0.0095, canopy_root_z_m=0.0550,
    riser_len_m=7.0, skirt_len_m=5.5,
    roles=_roles(main=4.2, drogue=1.95, drag=2.4),
)

PRS_R2 = RadialPodSpec(
    part_id="oops-prs-radial-2", code="PRS-R2", nickname="Monsoon",
    width_m=0.336, length_m=0.620, depth_m=0.108, tuck_m=0.022,
    flange_d_m=0.0130, ledge_w_m=0.0170,
    corner_r_m=0.0890, shoulder_w_m=0.0640, shoulder_p=2.15, crown_x_m=0.0205, crown_z_m=0.0110,
    ap_half_w_m=0.1060, ap_z_min_m=-0.1760, ap_z_max_m=0.1360, ap_corner_r_m=0.0270,
    collar_w_m=0.0150, band_z_m=(0.0760, 0.1080),
    door_t_m=0.0050, rabbet_w_m=0.0065, pocket_floor_d_m=0.0050,
    led_z_m=0.2130, led_hole_r_m=0.0115, canopy_root_z_m=0.0800,
    riser_len_m=9.5, skirt_len_m=6.5,
    roles=_roles(main=6.0, drogue=2.8, drag=3.6),
)

ALL_RADIAL_SPECS: tuple[RadialPodSpec, ...] = (PRS_R1, PRS_R2)


def rounded_rect_sdf(x: float, z: float, hw: float, hl: float, r: float) -> float:
    qx, qz = abs(x) - (hw - r), abs(z) - (hl - r)
    return math.hypot(max(qx, 0.0), max(qz, 0.0)) + min(max(qx, qz), 0.0) - r


def radial_outline_sdf(spec: RadialPodSpec, x: float, z: float) -> float:
    """Signed plan distance to the flange outline (negative inside); offsets stay parallel."""
    return rounded_rect_sdf(x, z, 0.5 * spec.width_m, 0.5 * spec.length_m, spec.corner_r_m)


def radial_crown_d(spec: RadialPodSpec, x: float, z: float) -> float:
    """Outward depth `d` of the continuous crown shared by shell, collar and both doors."""
    foot_w, foot_l = 0.5 * spec.width_m - spec.ledge_w_m, 0.5 * spec.length_m - spec.ledge_w_m
    t = min(1.0, max(0.0, -(radial_outline_sdf(spec, x, z) + spec.ledge_w_m) / spec.shoulder_w_m))
    shoulder = (1.0 - (1.0 - t) ** spec.shoulder_p) ** (1.0 / spec.shoulder_p)
    top = spec.depth_m - spec.crown_x_m * (x / foot_w) ** 2 - spec.crown_z_m * (z / foot_l) ** 2
    return spec.foot_d_m + (top - spec.foot_d_m) * shoulder


def radial_crown_normal(spec: RadialPodSpec, x: float, z: float) -> Vec3:
    """Outward unit normal in Blender XYZ (dominant component is `-Y`)."""
    e = 5e-5
    dx = (radial_crown_d(spec, x + e, z) - radial_crown_d(spec, x - e, z)) / (2 * e)
    dz = (radial_crown_d(spec, x, z + e) - radial_crown_d(spec, x, z - e)) / (2 * e)
    n = math.sqrt(dx * dx + dz * dz + 1.0)
    return (-dx / n, -1.0 / n, -dz / n)


def radial_aperture_sdf(spec: RadialPodSpec, x: float, z: float) -> float:
    return rounded_rect_sdf(x, z - spec.ap_mid_z_m, spec.ap_half_w_m, spec.ap_half_l_m, spec.ap_corner_r_m)


def radial_door_x_out(spec: RadialPodSpec, z: float) -> float:
    """Door half-outline X at station `z` (rounded aperture shrunk by one seam)."""
    r = spec.ap_corner_r_m - SEAM_M
    over = abs(z - spec.ap_mid_z_m) - (spec.ap_half_l_m - spec.ap_corner_r_m)
    if over <= 0.0:
        return spec.hinge_x_m
    return spec.hinge_x_m - r + math.sqrt(max(0.0, r * r - over * over))


def radial_hinge_d(spec: RadialPodSpec) -> float:
    """Hinge axis height: the highest crown point along the straight door edge."""
    z0, z1 = spec.ap_z_min_m + spec.ap_corner_r_m, spec.ap_z_max_m - spec.ap_corner_r_m
    return max(radial_crown_d(spec, spec.hinge_x_m, z0 + (z1 - z0) * i / 80.0) for i in range(81))


def radial_canopy_root(spec: RadialPodSpec) -> Vec3:
    """Riser confluence sits just proud of the open bay mouth so a +Z-streaming riser clears the nose."""
    return (0.0, -(spec.depth_m + 0.010), spec.canopy_root_z_m)


def hull_y_at_x(x: float, cylinder_diameter_m: float | None) -> float:
    """Parent hull surface Y (outward is -Y, so curved hulls fall away toward +Y)."""
    if cylinder_diameter_m is None:
        return 0.0
    r = 0.5 * cylinder_diameter_m
    return r if abs(x) >= r else r - math.sqrt(r * r - x * x)


# ---------------------------------------------------------------------------
# Inline stack wafers
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class InlineWaferSpec:
    """Machined stack wafer: bolted flanges, recessed drum, crescent bay on `+Y`, exit fairlead roller."""

    part_id: str
    code: str
    nickname: str
    diameter_m: float
    height_m: float
    free_iva_bore_m: float
    flange_h_m: float
    drum_inset_m: float       # Drum (and closed doors) sit this far inside the flange OD
    bay_half_arc_deg: float
    bay_half_z_m: float
    bay_inner_r_m: float
    door_t_m: float
    rabbet_w_m: float
    band_half_z_m: float      # Role-trim band half height
    band_start_deg: float     # Band restarts after the LED frame
    led_azimuth_deg: float
    led_hole_r_m: float
    fairlead_y_m: float       # Riser centreline where it leaves the roller == CanopyRoot
    fairlead_z_m: float
    roller_r_m: float
    roller_half_l_m: float
    riser_half_r_m: float
    riser_cant_deg: float
    riser_len_m: float
    skirt_len_m: float
    roles: tuple[CanopyRole, ...]

    @property
    def r_out_m(self) -> float:
        return 0.5 * self.diameter_m

    @property
    def drum_r_m(self) -> float:
        return self.r_out_m - self.drum_inset_m

    @property
    def half_h_m(self) -> float:
        return 0.5 * self.height_m

    @property
    def roller_y_m(self) -> float:
        return self.fairlead_y_m - self.riser_half_r_m - self.roller_r_m

    @property
    def seam_deg(self) -> float:
        return math.degrees(SEAM_M / self.drum_r_m)


PRS_I06 = InlineWaferSpec(
    part_id="oops-prs-inline-0625", code="PRS-I06", nickname="Zephyr",
    diameter_m=0.625, height_m=0.140, free_iva_bore_m=0.0,
    flange_h_m=0.0140, drum_inset_m=0.0030,
    bay_half_arc_deg=38.0, bay_half_z_m=0.0490, bay_inner_r_m=0.185,
    door_t_m=0.0050, rabbet_w_m=0.0050, band_half_z_m=0.0135, band_start_deg=51.0,
    led_azimuth_deg=44.6, led_hole_r_m=0.0100,
    fairlead_y_m=0.3420, fairlead_z_m=0.0600, roller_r_m=0.0090, roller_half_l_m=0.0220,
    riser_half_r_m=0.0050, riser_cant_deg=3.0,
    riser_len_m=5.0, skirt_len_m=4.4, roles=_roles(main=2.8, drogue=1.6),
)

PRS_I12 = InlineWaferSpec(
    part_id="oops-prs-inline-125", code="PRS-I12", nickname="Alize",
    diameter_m=1.250, height_m=0.200, free_iva_bore_m=0.660,
    flange_h_m=0.0180, drum_inset_m=0.0035,
    bay_half_arc_deg=32.0, bay_half_z_m=0.0740, bay_inner_r_m=0.465,
    door_t_m=0.0070, rabbet_w_m=0.0060, band_half_z_m=0.0180, band_start_deg=41.0,
    led_azimuth_deg=36.5, led_hole_r_m=0.0130,
    fairlead_y_m=0.6620, fairlead_z_m=0.0870, roller_r_m=0.0115, roller_half_l_m=0.0300,
    riser_half_r_m=0.0065, riser_cant_deg=3.0,
    riser_len_m=7.2, skirt_len_m=6.8, roles=_roles(main=5.4, drogue=2.1),
)

ALL_INLINE_SPECS: tuple[InlineWaferSpec, ...] = (PRS_I06, PRS_I12)
ALL_SPECS: tuple[InlineWaferSpec | RadialPodSpec, ...] = (*ALL_INLINE_SPECS, *ALL_RADIAL_SPECS)


def inline_canopy_root(spec: InlineWaferSpec) -> Vec3:
    """`CanopyRoot` lives AT the bay-mouth fairlead, so stock LookRotation roll cannot move the exit."""
    return (0.0, spec.fairlead_y_m, spec.fairlead_z_m)


def inline_riser_y_at_z(spec: InlineWaferSpec, z: float) -> float:
    return spec.fairlead_y_m - max(0.0, z - spec.fairlead_z_m) * math.tan(math.radians(spec.riser_cant_deg))


def audit_riser_vs_stack(spec: InlineWaferSpec, n: int = 300) -> tuple[float, float]:
    """Return `(base_clear, top_rim_clear)` of the riser against whatever stacks above the wafer.

    `1.25 m` wafers use the live `dockingPort2` profile; `0.625 m` uses a straight `0.625 m` cylinder.
    """
    base, top = float("inf"), float("inf")
    for i in range(n + 1):
        h = DOCKING_PORT_2_HEIGHT_M * i / n
        inner = inline_riser_y_at_z(spec, spec.half_h_m + h) - spec.riser_half_r_m
        clear = inner - (docking_port_2_radius_at(h) if spec.diameter_m > 1.0 else spec.r_out_m)
        base = min(base, clear)
        if h >= 0.235:
            top = min(top, clear)
    return base, top


# ---------------------------------------------------------------------------
# Hinge rotation (identical sign on both families: about +Z at the door's outer edge)
# ---------------------------------------------------------------------------


def hinge_pivot(spec: RadialPodSpec | InlineWaferSpec, side: int) -> Vec3:
    """Blender `HatchPivot_L/R` (`side` -1/+1 = X sign) location."""
    if isinstance(spec, RadialPodSpec):
        return (side * spec.hinge_x_m, -radial_hinge_d(spec), spec.ap_mid_z_m)
    a = math.radians(spec.bay_half_arc_deg - spec.seam_deg)
    return (side * spec.drum_r_m * math.sin(a), spec.drum_r_m * math.cos(a), 0.0)


def hinge_open_sign(spec: RadialPodSpec | InlineWaferSpec, side: int) -> int:
    """Sign of the Blender Z rotation that swings the `side` door OUTWARD.

    Outward is `-Y` on radials but `+Y` on inlines, so the two families open with opposite signs.
    """
    return side if isinstance(spec, RadialPodSpec) else -side


def unity_hatch_signs(spec: RadialPodSpec | InlineWaferSpec) -> tuple[int, int]:
    """`(leftSign, rightSign)` for `ModuleOOPSParachuteHousing`.

    Mapping Blender `(x, y, z)` to Unity `(x, z, y)` mirrors the frame, so rotations about up change sign.
    """
    return (-hinge_open_sign(spec, -1), -hinge_open_sign(spec, 1))


def rotate_about_pivot(p: Vec3, pivot: Vec3, deg: float) -> Vec3:
    a = math.radians(deg)
    c, s = math.cos(a), math.sin(a)
    dx, dy = p[0] - pivot[0], p[1] - pivot[1]
    return (pivot[0] + dx * c - dy * s, pivot[1] + dx * s + dy * c, p[2])
