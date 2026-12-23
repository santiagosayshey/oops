"""Pure-Python closed-form 3D geometry & rotary kinematics solver for OOPS `AF` Skydiver Aero Flaps.

Zero ``bpy`` dependency so all hull clearances, concentric windward cheek gaps, rounded dorsal
teardrop dome clearances, and chiral L/R invariants are verified directly under ``.venv/bin/python``
before invoking Blender.

Architecture (Phase 1 operator-locked simplification):
  - Pure internal rotary hinge drive (pure stock ``ModuleAeroSurface`` rotation around the
    longitudinal hinge axis — zero external push-rod arms, blade clevises, or look-at linkages).
  - Organically rounded 3D aerodynamic teardrop fairing dome hugging ``R = D/2`` with a true
    tapered teardrop hull footprint (narrowing smoothly to a rounded fore ogive nose and slender
    aft tail cone), stepped windward ceramic thermal cheek lip + continuous braided graphite/Inconel
    labyrinth rope seal, and a tight rounded dorsal fairing collar (zero boxy open actuator trench).

Coordinate convention (Blender Z-up; ``io_object_mu`` maps Z-up -> KSP Unity Y-up):
  - ``+Z``: Rocket nose / forward (longitudinal hinge axis)
  - ``+X``: Starboard (``side = +1``) | ``-X``: Port (``side = -1``)
  - ``+Y``: Dorsal / leeward (brushed 304L stainless back)
  - ``-Y``: Windward / belly (matte-charcoal 24 cm hex ceramic TPS face)
  - ``deploy_deg = 0`` (Retracted / Brakes OFF): folded inward/dorsally at ``phi_0 = +80 deg``
    above horizontal (``10 deg`` outboard of vertical, sleek & hull-clear).
  - ``deploy_deg = 45`` (Skydiver Trim): ``phi = +35 deg`` above horizontal.
  - ``deploy_deg = 85`` (Deployed / Brakes ON): ``phi = -5 deg`` (flat broadside coplanar with
    the windward TPS belly; maximum ``SpeedBrake`` drag; thermal cheek lip flush with blade belly).
"""

from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Literal

Vec2 = tuple[float, float]
Vec3 = tuple[float, float, float]

RoleName = Literal["fwd", "aft"]
SideSign = Literal[-1, 1]  # -1 = Port (Left), +1 = Starboard (Right)

# Constant physical hexagonal ceramic TPS tile pitch (meters, flat-to-flat), matched 1:1 to RHF
HEX_TILE_PITCH_M: float = 0.24

# Exact concept_02 Panel C rest & deploy kinematics (0 deg folded dorsal -> 85 deg broadside)
FOLDED_PHI_DEG: float = 80.0
NOMINAL_DEPLOY_DEG: float = 85.0
SAFETY_DEPLOY_DEG: float = 95.0


def smoothstep(t: float) -> float:
    x = max(0.0, min(1.0, t))
    return x * x * (3.0 - 2.0 * x)


def smootherstep(t: float) -> float:
    x = max(0.0, min(1.0, t))
    return x * x * x * (x * (x * 6.0 - 15.0) + 10.0)


# ---------------------------------------------------------------------------
# Parametric Flap Specifications (`AF-37`, `AF-50` Hero, `AF-75`)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class FlapParams:
    """Complete parametric geometric, rotary-hinge, and aerodynamic specification for one flap tier."""

    tier_code: str          # e.g. "af50"
    heritage: str           # e.g. "Peregrine"
    role: RoleName          # "fwd" or "aft"
    hull_diameter_m: float  # Target cylinder diameter D (3.75, 5.00, 7.50)

    # Planform dimensions (meters)
    blade_root_m: float     # Blade chord along hinge axis (Z)
    blade_tip_m: float      # Blade chord at outboard wingtip
    blade_span_m: float     # Outboard span from hinge center to wingtip outer edge
    le_sweep_frac: float    # Fraction of (root - tip) taken by upper LE sweep (rest is aft TE rake)
    corner_radius_m: float  # Smooth outer corner fillet radius at tip fore/aft

    # Asymmetric airfoil cross-section & continuous RCC edge cap (meters)
    hinge_barrel_r_m: float # Cylindrical RCC hinge barrel radius at s = 0
    tip_thickness_m: float  # Rounded tip thickness at s = blade_span_m
    rcc_cap_width_m: float  # Dark-graphite RCC C-channel border width around LE/tip/TE

    # Organically rounded 3D teardrop hull hinge shroud (meters & degrees)
    shroud_fore_cone_m: float    # Rounded ogive fore dome length above blade root
    shroud_aft_cone_m: float     # Slender teardrop aft tail cone length below blade root
    shroud_bay_pad_m: float      # Crisp axial thermal expansion clearance past blade root
    pivot_radial_offset_m: float # Pivot radial offset past R_hull (x_p = R_hull + offset)
    pivot_y_m: float             # Pivot Y position (slightly below equator at TPS seam)
    shroud_dome_extra_r_m: float # Peak closed teardrop dome crest past R_hull (fore/aft shoulder)
    dorsal_collar_extra_r_m: float  # Compact rounded dorsal fairing dome crest past R_hull along bay
    wrap_windward_deg: float     # Max angular wrap onto windward TPS belly (negative deg)
    wrap_dorsal_deg: float       # Max angular wrap onto dorsal stainless flank (positive deg)
    cheek_clearance_m: float     # Concentric radial gap around RCC hinge barrel
    cheek_thickness_m: float     # Ceramic TPS thermal cheek lip thickness
    seal_radius_m: float         # Braided dark graphite/Inconel labyrinth rope seal radius

    # Recessed CNC multi-knuckle Ti-6Al-4V rotary piano hinge (zero external actuators)
    knuckle_count: int           # Blade CNC rotary knuckles (shroud gets knuckle_count + 1)
    pin_radius_m: float          # MoS2-lubricated steel rotary hinge pin radius

    # KSP balance metadata (spec.md locked)
    deflection_lift_coeff: float
    mass_t: float
    cost: int
    ctt_tech_node: str

    @property
    def hull_radius_m(self) -> float:
        return 0.5 * self.hull_diameter_m

    @property
    def bay_length_m(self) -> float:
        return self.blade_root_m + 2.0 * self.shroud_bay_pad_m

    @property
    def shroud_total_length_m(self) -> float:
        return self.shroud_fore_cone_m + self.bay_length_m + self.shroud_aft_cone_m

    @property
    def blade_z_fore(self) -> float:
        return 0.5 * self.blade_root_m

    @property
    def blade_z_aft(self) -> float:
        return -0.5 * self.blade_root_m

    @property
    def bay_z_fore(self) -> float:
        return 0.5 * self.bay_length_m

    @property
    def bay_z_aft(self) -> float:
        return -0.5 * self.bay_length_m

    @property
    def shroud_z_fore(self) -> float:
        return self.bay_z_fore + self.shroud_fore_cone_m

    @property
    def shroud_z_aft(self) -> float:
        return self.bay_z_aft - self.shroud_aft_cone_m

    @property
    def tip_z_fore(self) -> float:
        return self.blade_z_fore - (self.blade_root_m - self.blade_tip_m) * self.le_sweep_frac

    @property
    def tip_z_aft(self) -> float:
        return self.blade_z_aft + (self.blade_root_m - self.blade_tip_m) * (1.0 - self.le_sweep_frac)

    @property
    def planform_area_m2(self) -> float:
        return 0.5 * (self.blade_root_m + self.blade_tip_m) * self.blade_span_m

    @property
    def pivot_theta_deg(self) -> float:
        px = self.hull_radius_m + self.pivot_radial_offset_m
        return math.degrees(math.atan2(self.pivot_y_m, px))

    def pivot_xy(self, side: SideSign = 1) -> Vec2:
        """Pivot axis `(x, y)` in hull cross-section frame (rocket center at `(0, 0)`)."""
        return (side * (self.hull_radius_m + self.pivot_radial_offset_m), self.pivot_y_m)


def _scale_params(
    base: FlapParams,
    *,
    tier_code: str,
    heritage: str,
    hull_diameter_m: float,
    knuckle_count: int,
    deflection_lift_coeff: float,
    mass_t: float,
    cost: int,
    ctt_tech_node: str,
) -> FlapParams:
    k = hull_diameter_m / base.hull_diameter_m
    return FlapParams(
        tier_code=tier_code,
        heritage=heritage,
        role=base.role,
        hull_diameter_m=hull_diameter_m,
        blade_root_m=round(base.blade_root_m * k, 4),
        blade_tip_m=round(base.blade_tip_m * k, 4),
        blade_span_m=round(base.blade_span_m * k, 4),
        le_sweep_frac=base.le_sweep_frac,
        corner_radius_m=round(base.corner_radius_m * k, 4),
        hinge_barrel_r_m=round(base.hinge_barrel_r_m * k, 4),
        tip_thickness_m=round(base.tip_thickness_m * k, 4),
        rcc_cap_width_m=round(base.rcc_cap_width_m * k, 4),
        shroud_fore_cone_m=round(base.shroud_fore_cone_m * k, 4),
        shroud_aft_cone_m=round(base.shroud_aft_cone_m * k, 4),
        shroud_bay_pad_m=round(base.shroud_bay_pad_m * k, 4),
        pivot_radial_offset_m=round(base.pivot_radial_offset_m * k, 4),
        pivot_y_m=round(base.pivot_y_m * k, 4),
        shroud_dome_extra_r_m=round(base.shroud_dome_extra_r_m * k, 4),
        dorsal_collar_extra_r_m=round(base.dorsal_collar_extra_r_m * k, 4),
        wrap_windward_deg=base.wrap_windward_deg,
        wrap_dorsal_deg=base.wrap_dorsal_deg,
        cheek_clearance_m=round(base.cheek_clearance_m * max(0.85, k), 4),
        cheek_thickness_m=round(base.cheek_thickness_m * k, 4),
        seal_radius_m=round(base.seal_radius_m * k, 4),
        knuckle_count=knuckle_count,
        pin_radius_m=round(base.pin_radius_m * k, 4),
        deflection_lift_coeff=deflection_lift_coeff,
        mass_t=mass_t,
        cost=cost,
        ctt_tech_node=ctt_tech_node,
    )


# ---------------------------------------------------------------------------
# Phase 3 Hero (`AF-50 'Peregrine'`, 5.0 m) — Sleek Rounded Teardrop Shroud
# ---------------------------------------------------------------------------

AF50_AFT = FlapParams(
    tier_code="af50",
    heritage="Peregrine",
    role="aft",
    hull_diameter_m=5.00,
    # Exact spec.md area: 0.5 * (6.00 + 3.60) * 2.55 = 12.24 m^2
    blade_root_m=6.00,
    blade_tip_m=3.60,
    blade_span_m=2.55,
    le_sweep_frac=0.84,
    corner_radius_m=0.34,
    hinge_barrel_r_m=0.115,      # 0.230 m root box tapering to 0.074 m rounded RCC tip
    tip_thickness_m=0.074,
    rcc_cap_width_m=0.28,
    # Organically rounded concept_02 teardrop fairing (true elliptical/teardrop footprint on 5.0m hull!)
    shroud_fore_cone_m=1.55,     # Smoothly rounded ogive fore nose dome
    shroud_aft_cone_m=2.05,      # Graceful slender teardrop aft tail cone
    shroud_bay_pad_m=0.030,      # Crisp 30 mm thermal expansion clearance at root ends
    pivot_radial_offset_m=0.25,  # R_pivot = 2.75 m (sleek rotary barrel hub, 100% hull clear)
    pivot_y_m=-0.22,             # ~4.6 deg below equator right at windward TPS / dorsal steel seam
    shroud_dome_extra_r_m=0.39,  # Full organically rounded dome wrapping cleanly over hinge barrel
    dorsal_collar_extra_r_m=0.19,  # Compact sleek dorsal fairing dome clearing 0 deg folded blade cleanly
    wrap_windward_deg=-24.0,     # Smooth 24 deg windward TPS wrap
    wrap_dorsal_deg=21.0,        # Sleek 21 deg dorsal wrap (zero oversized boxy trench!)
    cheek_clearance_m=0.014,     # Exact 14 mm concentric rotary clearance around RCC barrel
    cheek_thickness_m=0.070,     # Stepped dark-ceramic thermal cheek lip
    seal_radius_m=0.022,         # Prominent braided graphite/Inconel labyrinth rope seal
    knuckle_count=6,             # 6 blade + 7 shroud recessed CNC Ti-6Al-4V rotary knuckles
    pin_radius_m=0.050,          # 100 mm continuous MoS2 steel rotary shaft
    deflection_lift_coeff=3.50,
    mass_t=1.25,
    cost=4400,
    ctt_tech_node="aerospaceComposites",
)

AF50_FWD = FlapParams(
    tier_code="af50",
    heritage="Peregrine",
    role="fwd",
    hull_diameter_m=5.00,
    # Exact spec.md area: 0.5 * (4.00 + 2.20) * 2.05 = 6.355 m^2 (Aft/Fwd = 1.926)
    blade_root_m=4.00,
    blade_tip_m=2.20,
    blade_span_m=2.05,
    le_sweep_frac=0.72,
    corner_radius_m=0.26,
    hinge_barrel_r_m=0.094,
    tip_thickness_m=0.062,
    rcc_cap_width_m=0.23,
    shroud_fore_cone_m=1.15,
    shroud_aft_cone_m=1.55,
    shroud_bay_pad_m=0.026,
    pivot_radial_offset_m=0.21,
    pivot_y_m=-0.19,
    shroud_dome_extra_r_m=0.33,
    dorsal_collar_extra_r_m=0.16,
    wrap_windward_deg=-22.5,
    wrap_dorsal_deg=19.5,
    cheek_clearance_m=0.013,
    cheek_thickness_m=0.058,
    seal_radius_m=0.018,
    knuckle_count=4,
    pin_radius_m=0.041,
    deflection_lift_coeff=1.80,
    mass_t=0.65,
    cost=2600,
    ctt_tech_node="aerospaceComposites",
)

# Parametric Phase 4 siblings (`AF-37 'Kestrel'` & `AF-75 'Condor'`)
AF37_FWD = _scale_params(
    AF50_FWD, tier_code="af37", heritage="Kestrel", hull_diameter_m=3.75,
    knuckle_count=3, deflection_lift_coeff=1.02, mass_t=0.36, cost=1600, ctt_tech_node="exoticAlloys",
)
AF37_AFT = _scale_params(
    AF50_AFT, tier_code="af37", heritage="Kestrel", hull_diameter_m=3.75,
    knuckle_count=5, deflection_lift_coeff=1.96, mass_t=0.70, cost=2800, ctt_tech_node="exoticAlloys",
)
AF75_FWD = _scale_params(
    AF50_FWD, tier_code="af75", heritage="Condor", hull_diameter_m=7.50,
    knuckle_count=5, deflection_lift_coeff=4.06, mass_t=1.45, cost=5200, ctt_tech_node="advAerospaceEngineering",
)
AF75_AFT = _scale_params(
    AF50_AFT, tier_code="af75", heritage="Condor", hull_diameter_m=7.50,
    knuckle_count=8, deflection_lift_coeff=7.82, mass_t=2.80, cost=8800, ctt_tech_node="advAerospaceEngineering",
)

ALL_FLAP_SPECS: tuple[FlapParams, ...] = (
    AF37_FWD, AF37_AFT, AF50_FWD, AF50_AFT, AF75_FWD, AF75_AFT,
)


# ---------------------------------------------------------------------------
# Blade Rotary Kinematics, Asymmetric Airfoil Cross-Section & Planform
# ---------------------------------------------------------------------------


def blade_phi_rad(deploy_deg: float) -> float:
    """Elevation angle of blade span above horizontal (+X -> +Y dorsal) for ``deploy_deg``."""
    return math.radians(FOLDED_PHI_DEG - deploy_deg)


def blade_local_to_world_xy(
    params: FlapParams,
    s: float,
    n: float,
    deploy_deg: float,
    side: SideSign = 1,
) -> Vec2:
    """Map blade-local ``(s, n)`` -> hull world ``(x, y)`` (exact chiral mirror ``x -> -x`` when Port)."""
    phi = blade_phi_rad(deploy_deg)
    c, sn = math.cos(phi), math.sin(phi)
    px_abs = params.hull_radius_m + params.pivot_radial_offset_m
    py = params.pivot_y_m
    x_abs = px_abs + s * c - n * sn
    y = py + s * sn + n * c
    return (side * x_abs, y)


def blade_profile_half_thickness(params: FlapParams, s: float) -> tuple[float, float]:
    """Asymmetric airfoil ``(n_windward, n_dorsal)`` at span ``s``: dead-flat windward + sloped convex dorsal."""
    r_b = params.hinge_barrel_r_m
    span = params.blade_span_m
    n_wind_flat = -r_b
    n_dors_root = +r_b
    n_dors_tip = n_wind_flat + params.tip_thickness_m
    u = max(0.0, min(1.0, s / max(span, 1e-6)))
    n_dors = n_dors_root + (n_dors_tip - n_dors_root) * (u ** 0.88)
    return (n_wind_flat, n_dors)


def blade_cross_section_points(
    params: FlapParams,
    *,
    n_barrel_arc: int = 18,
    n_span_pts: int = 16,
    n_tip_arc: int = 12,
) -> list[Vec2]:
    """Closed CCW 2D airfoil loop ``[(s, n), ...]`` in blade-local coords."""
    r_b = params.hinge_barrel_r_m
    span = params.blade_span_m
    tip_r = 0.5 * params.tip_thickness_m
    tip_center_s = span - tip_r
    tip_center_n = -r_b + tip_r

    pts: list[Vec2] = []
    for i in range(n_barrel_arc + 1):
        ang = math.radians(90.0 + 180.0 * (i / n_barrel_arc))
        pts.append((r_b * math.cos(ang), r_b * math.sin(ang)))
    for i in range(1, n_span_pts + 1):
        pts.append((tip_center_s * (i / n_span_pts), -r_b))
    for i in range(1, n_tip_arc):
        ang = math.radians(-90.0 + 180.0 * (i / n_tip_arc))
        pts.append((tip_center_s + tip_r * math.cos(ang), tip_center_n + tip_r * math.sin(ang)))
    for i in range(n_span_pts, 0, -1):
        s = tip_center_s * (i / n_span_pts)
        _, n_dors = blade_profile_half_thickness(params, s)
        pts.append((s, n_dors))
    return pts


def blade_chord_bounds_z(params: FlapParams, s: float) -> tuple[float, float]:
    """Return ``(z_aft, z_fore)`` of the swept blade planform at span ``s`` with flush root shoulder & rounded tip corners."""
    span = params.blade_span_m
    # Horizontal hinge-box root shoulder matching shroud cheek overlap so blade seals flush against fore/aft cones
    s_shoulder = min(0.18 * (params.hull_diameter_m / 5.0), 0.10 * span)
    u = 0.0 if s <= s_shoulder else max(0.0, min(1.0, (s - s_shoulder) / max(span - s_shoulder, 1e-6)))
    z_fore_lin = params.blade_z_fore + (params.tip_z_fore - params.blade_z_fore) * u
    z_aft_lin = params.blade_z_aft + (params.tip_z_aft - params.blade_z_aft) * u

    rc = min(params.corner_radius_m, 0.35 * params.blade_tip_m, 0.35 * span)
    dist_from_tip = max(0.0, span - s)
    if dist_from_tip < rc:
        dx = rc - dist_from_tip
        inset = rc - math.sqrt(max(0.0, rc * rc - dx * dx))
        z_fore_lin -= inset
        z_aft_lin += inset
    return (z_aft_lin, z_fore_lin)


# ---------------------------------------------------------------------------
# Organically Rounded 3D Teardrop Shroud Equations (True Elliptical Hull Footprint!)
# ---------------------------------------------------------------------------


def shroud_envelope_scale(params: FlapParams, z: float) -> float:
    """Smooth longitudinal teardrop dome height factor in ``[0, 1]`` along shroud axis ``z``.

    - ``1.0`` across the rotary hinge bay ``[bay_z_aft, bay_z_fore]``.
    - Fuller rounded ogive nose dome over ``shroud_fore_cone_m`` (elliptical dome profile).
    - Graceful slender teardrop tail cone over ``shroud_aft_cone_m`` (aerodynamic taper).
    """
    if params.bay_z_aft <= z <= params.bay_z_fore:
        return 1.0
    if z > params.bay_z_fore:
        t = (z - params.bay_z_fore) / max(params.shroud_fore_cone_m, 1e-6)
        if t >= 1.0:
            return 0.0
        # Organically rounded C1-tangent ogive dome: zero slope kink at bay_z_fore (t=0), full rounded nose
        return math.sqrt(max(0.0, 1.0 - t * t)) * (1.0 - 0.16 * t * t)
    t = (params.bay_z_aft - z) / max(params.shroud_aft_cone_m, 1e-6)
    if t >= 1.0:
        return 0.0
    # Slender C2-smooth teardrop aerodynamic tail cone (zero aft shadow crease or tip pinch)
    return max(0.0, 1.0 - smootherstep(t))


def shroud_wrap_bounds_deg(params: FlapParams, z: float) -> tuple[float, float]:
    """Return ``(theta_windward_deg, theta_dorsal_deg)`` narrowing smoothly into a true teardrop footprint!

    Instead of a boxy rectangular perimeter on the cylinder, the circumferential footprint narrows
    organically toward ``pivot_theta_deg`` along the fore ogive dome and slender aft tail cone.
    """
    env = shroud_envelope_scale(params, z)
    tc = params.pivot_theta_deg
    # Narrow cleanly along fore/aft cones -> rounded bullet nose & slender pointed teardrop tail!
    w_scale = 1.0 if env >= 0.999 else math.pow(max(0.0, env), 0.62)
    t_w = tc + (params.wrap_windward_deg - tc) * w_scale
    t_d = tc + (params.wrap_dorsal_deg - tc) * w_scale
    return (t_w, t_d)


def shroud_closed_dome_radius(params: FlapParams, u_norm: float, env: float) -> float:
    """Outer radius of the closed rounded teardrop dome for normalized wrap ``u_norm in [0, 1]``.

    Uses a smooth rounded dome bell curve with C1-tangent concave fillet skirts at ``u = 0`` and ``u = 1``
    so the teardrop fairing rises organically out of the ``R = D/2`` cylinder with zero flat walls.
    """
    r_hull = params.hull_radius_m
    if env <= 0.0 or u_norm <= 0.0 or u_norm >= 1.0:
        return r_hull
    # Smooth concave-to-convex rounded dome: sin^1.65 blends tangently into R_hull while keeping a full round crown!
    # Slight crest bias toward the rotary hinge centerline (u ~ 0.43)
    s_bell = math.sin(math.pi * u_norm) ** 1.55
    crown = 0.94 + 0.14 * math.exp(-((u_norm - 0.44) / 0.25) ** 2)
    return r_hull + params.shroud_dome_extra_r_m * env * s_bell * crown


def shroud_bay_windward_radius(params: FlapParams, theta_deg: float) -> float:
    """Smooth windward teardrop flank radius from ``wrap_windward_deg`` up to the thermal cheek shoulder."""
    r_hull = params.hull_radius_m
    t0 = params.wrap_windward_deg
    t_top = -8.8  # Outer cheek crest azimuth
    if theta_deg <= t0:
        return r_hull
    u = max(0.0, min(1.0, (theta_deg - t0) / (t_top - t0)))
    # Smooth C2 half-bell S-curve rising tangently from R_hull at t0 right up to the cheek outer crest
    px_abs = r_hull + params.pivot_radial_offset_m
    py = params.pivot_y_m
    r_cheek_out = params.hinge_barrel_r_m + params.cheek_clearance_m + params.cheek_thickness_m
    ang_tip = math.radians(-(90.0 + (NOMINAL_DEPLOY_DEG - FOLDED_PHI_DEG)))
    r_target = math.hypot(px_abs + r_cheek_out * math.cos(ang_tip), py + r_cheek_out * math.sin(ang_tip))
    return r_hull + (r_target - r_hull) * smootherstep(u)


def shroud_bay_dorsal_radius(params: FlapParams, theta_deg: float) -> float:
    """Compact, strictly monotonic C1-tangent rounded dorsal fairing skirt (`+2.4 deg -> wrap_dorsal_deg`).

    Opens a clean dorsal rotary hinge channel while keeping zero concave inflection dip and
    generous clearance to the `0 deg` folded blade.
    """
    r_hull = params.hull_radius_m
    t_lip = 2.4
    t1 = params.wrap_dorsal_deg
    if theta_deg >= t1 or theta_deg < t_lip:
        return r_hull
    u = (theta_deg - t_lip) / (t1 - t_lip)  # 0 at rounded dorsal hinge lip -> 1 at feathered dorsal skirt
    # Strictly monotonic cosine-bell dome: horizontal tangent at u=0 (crest=0.78), C1-tangent feather at u=1 (0.0)
    arch = 0.78 * math.pow(0.5 * (1.0 + math.cos(math.pi * u)), 1.25)
    return r_hull + params.dorsal_collar_extra_r_m * arch


def cheek_lip_inner_arc_xy(
    params: FlapParams,
    *,
    side: SideSign = 1,
    n_pts: int = 16,
) -> list[Vec2]:
    """Inner concentric windward thermal cheek arc wrapping beneath the RCC hinge barrel in hull ``(x, y)``."""
    px_abs = params.hull_radius_m + params.pivot_radial_offset_m
    py = params.pivot_y_m
    r_in = params.hinge_barrel_r_m + params.cheek_clearance_m
    ang_start = -168.0
    ang_end = -(90.0 + (NOMINAL_DEPLOY_DEG - FOLDED_PHI_DEG))  # -95 deg -> dead flush with 85 deg blade belly!
    pts: list[Vec2] = []
    for i in range(n_pts + 1):
        ang = math.radians(ang_start + (ang_end - ang_start) * (i / n_pts))
        pts.append((side * (px_abs + r_in * math.cos(ang)), py + r_in * math.sin(ang)))
    return pts


def dorsal_collar_inner_arc_xy(
    params: FlapParams,
    *,
    side: SideSign = 1,
    n_pts: int = 12,
) -> list[Vec2]:
    """Inner concentric dorsal rotary collar arc wrapping behind the hinge barrel (`+180 -> +152 deg`)."""
    px_abs = params.hull_radius_m + params.pivot_radial_offset_m
    py = params.pivot_y_m
    r_in = params.hinge_barrel_r_m + params.cheek_clearance_m
    ang_start = 186.0
    ang_end = 152.0
    pts: list[Vec2] = []
    for i in range(n_pts + 1):
        ang = math.radians(ang_start + (ang_end - ang_start) * (i / n_pts))
        pts.append((side * (px_abs + r_in * math.cos(ang)), py + r_in * math.sin(ang)))
    return pts


def seal_center_xy(params: FlapParams, side: SideSign = 1) -> Vec2:
    """Center `(x, y)` of the continuous braided graphite/Inconel labyrinth rope seal seated in the cheek mouth."""
    px_abs = params.hull_radius_m + params.pivot_radial_offset_m
    py = params.pivot_y_m
    r_seal_center = params.hinge_barrel_r_m + params.cheek_clearance_m + 0.36 * params.cheek_thickness_m
    ang = math.radians(-(86.5 + (NOMINAL_DEPLOY_DEG - FOLDED_PHI_DEG)))  # -91.5 deg: visible & sheltered in cheek mouth
    return (side * (px_abs + r_seal_center * math.cos(ang)), py + r_seal_center * math.sin(ang))


# ---------------------------------------------------------------------------
# Recessed CNC Rotary Piano-Hinge Station Planner
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class KnuckleStation:
    """Axial span ``(z0, z1)`` of one CNC Ti-6Al-4V rotary piano-hinge knuckle."""

    z0: float
    z1: float
    owner: Literal["shroud", "blade"]
    index: int


def plan_hinge_knuckles(params: FlapParams) -> list[KnuckleStation]:
    """Return evenly interleaved stationary shroud & rotating blade CNC Ti-6Al-4V rotary knuckles."""
    z_a = params.blade_z_aft + 0.14 * (params.hull_diameter_m / 5.0)
    z_f = params.blade_z_fore - 0.14 * (params.hull_diameter_m / 5.0)
    span_z = z_f - z_a
    n_blade = params.knuckle_count
    n_total = 2 * n_blade + 1
    slot_w = span_z / n_total
    axial_gap = 0.008

    knuckles: list[KnuckleStation] = []
    s_idx = 0
    b_idx = 0
    for i in range(n_total):
        owner: Literal["shroud", "blade"] = "shroud" if (i % 2 == 0) else "blade"
        k_z0 = z_a + i * slot_w + 0.5 * axial_gap
        k_z1 = z_a + (i + 1) * slot_w - 0.5 * axial_gap
        mid = 0.5 * (k_z0 + k_z1)
        half = 0.44 * (k_z1 - k_z0)
        if owner == "shroud":
            knuckles.append(KnuckleStation(mid - half, mid + half, "shroud", s_idx))
            s_idx += 1
        else:
            knuckles.append(KnuckleStation(mid - half, mid + half, "blade", b_idx))
            b_idx += 1
    return knuckles


# ---------------------------------------------------------------------------
# Full-Sweep Collision & Clearance Auditor (0..95 deg, 1 deg steps)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class SweepAuditReport:
    """Aggregate mathematical verification metrics across the full 0..95 deg rotary sweep."""

    min_blade_hull_clearance_m: float
    worst_blade_hull_deg: float
    min_cheek_radial_clearance_m: float
    min_dorsal_collar_clearance_m: float
    worst_dorsal_collar_deg: float
    planform_area_m2: float


def audit_flap_kinematics(params: FlapParams, side: SideSign = 1) -> SweepAuditReport:
    """Verify zero hull collision, zero windward cheek clash, and zero dorsal fairing clash across 0..95 deg."""
    profile_pts = blade_cross_section_points(params, n_barrel_arc=24, n_span_pts=22, n_tip_arc=12)
    cheek_pts = cheek_lip_inner_arc_xy(params, side=side, n_pts=20)
    px, py = params.pivot_xy(side)

    min_hull_clr = float("inf")
    worst_hull_deg = 0.0
    min_cheek_clr = float("inf")
    min_dorsal_clr = float("inf")
    worst_dorsal_deg = 0.0

    for deg in range(0, int(SAFETY_DEPLOY_DEG) + 1):
        for s, n in profile_pts:
            wx, wy = blade_local_to_world_xy(params, s, n, float(deg), side=side)
            r_w = math.hypot(wx, wy)
            clr = r_w - params.hull_radius_m
            if clr < min_hull_clr:
                min_hull_clr = clr
                worst_hull_deg = float(deg)

            # Check concentric barrel gap inside windward cheek & dorsal rotary sleeve
            if s <= 0.015:
                r_p = math.hypot(wx - px, wy - py)
                min_cheek_clr = min(min_cheek_clr, (params.hinge_barrel_r_m + params.cheek_clearance_m) - r_p)

            # Check blade clears rounded dorsal fairing dome strictly across theta in [+2.4 .. wrap_dorsal_deg]
            if s >= 0.06:
                th_b = math.degrees(math.atan2(wy, abs(wx)))
                if 2.4 <= th_b <= params.wrap_dorsal_deg:
                    r_dome = shroud_bay_dorsal_radius(params, th_b)
                    d_clr = r_w - r_dome
                    if d_clr < min_dorsal_clr:
                        min_dorsal_clr = d_clr
                        worst_dorsal_deg = float(deg)

        # Also check windward cheek inner arc stays strictly outside blade windward surface
        phi = blade_phi_rad(float(deg))
        for cx, cy in cheek_pts:
            dx = side * (cx - px)
            dy = cy - py
            s_chk = dx * math.cos(phi) + dy * math.sin(phi)
            n_chk = -dx * math.sin(phi) + dy * math.cos(phi)
            if s_chk > 0.0:
                n_wind, _ = blade_profile_half_thickness(params, s_chk)
                min_cheek_clr = min(min_cheek_clr, n_wind - n_chk)

    return SweepAuditReport(
        min_blade_hull_clearance_m=min_hull_clr,
        worst_blade_hull_deg=worst_hull_deg,
        min_cheek_radial_clearance_m=min_cheek_clr,
        min_dorsal_collar_clearance_m=min_dorsal_clr,
        worst_dorsal_collar_deg=worst_dorsal_deg,
        planform_area_m2=params.planform_area_m2,
    )
