"""Pure-Python parametric geometry, airfoil profiles, UV layout, and `.cfg` generator for OOPS Big-S Wing Connectors.

All coordinates in this module follow KSP Unity part-local space (matching stock `wingShuttleDelta`):
  - X: span (`-span` outboard tip .. `+0.097` inboard root tuck-in; attach seam at `X = 0.0`)
  - Y: chord (`y_te` aft trailing edge .. `y_le` forward leading edge)
  - Z: symmetric airfoil thickness (`-0.324` .. `+0.324`, `0.648 m` peak)

Edge Style variants (orthogonal `ModuleB9PartSwitch` `edgeSwitch`):
  - `CurvedLE`: Stock Big-S airfoil with rounded dark RCC leading edge and rounded trailing edge.
  - `FlatLE`:   Squared-off vertical front face at full `0.648 m` thickness (18 mm chamfer, pure TPS skin to front)
                while retaining the aft Big-S taper + rounded trailing edge for flush elevon mounting.
  - `FlatSlab`: Constant `0.648 m` thickness across the full chord with squared-off front & back faces
                (18 mm chamfers, pure TPS skin edge-to-edge) for seamless fore-to-aft and spanwise tiling.

Blender-to-Unity (`io_object_mu`) conversion:
  - `io_object_mu` maps Blender `(bx, by, bz)` -> Unity `(ux, uy, uz) = (bx, bz, by)`.
  - Therefore KSP-aligned export coordinates in Blender are:
        `(bx, by, bz) = (x_span, -z_thick, y_chord)`
    which is a proper right-handed +90 deg X-rotation of horizontal `(x_span, y_chord, z_thick)`.
"""

from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Sequence

# ---------------------------------------------------------------------------
# Stock Big-S Ground-Truth Constants (extracted from Squad ShuttleDeltaWing.mu)
# ---------------------------------------------------------------------------

ROOT_TUCK_IN_M: float = 0.097
HALF_THICKNESS_M: float = 0.3240
FULL_THICKNESS_M: float = 2.0 * HALF_THICKNESS_M  # 0.6480 m
FLAT_EDGE_BEVEL_M: float = 0.018

EDGE_STYLES: tuple[str, ...] = ("CurvedLE", "FlatLE", "FlatSlab")

# Exact stock ShuttleDeltaWing.mu root cross-section at X = 0.0 (after removing root pos offset y=-3.125).
# Ordered from Trailing Edge (y=-2.1867, z=0) -> upper crest -> Leading Edge (y=+3.7602, z=0).
# Every segment has strictly decreasing slope dz/dy -> mathematically 100% convex.
STOCK_BIGS_6M_UPPER_PROFILE: tuple[tuple[float, float], ...] = (
    (-2.1867, 0.0000),  # 0:  TE tip
    (-2.1741, 0.0791),  # 1:  TE round 1
    (-2.1211, 0.1539),  # 2:  TE round 2
    (-2.0375, 0.2032),  # 3:  TE round 3
    (-1.8992, 0.2198),  # 4:  TE shoulder (0.440 m thick, mates Big-S Elevon 1/2)
    (-1.0455, 0.2702),  # 5:  Aft ramp 1
    (-0.2466, 0.2972),  # 6:  Aft ramp 2
    (+0.9650, 0.3239),  # 7:  Flat structural fuel deck aft crest
    (+2.4301, 0.3240),  # 8:  Flat structural fuel deck fwd crest
    (+2.7816, 0.3127),  # 9:  Fwd shoulder 1
    (+3.1199, 0.2994),  # 10: RCC leading-edge collar seam
    (+3.3539, 0.2468),  # 11: RCC curve 1
    (+3.5448, 0.1951),  # 12: RCC curve 2
    (+3.6497, 0.1456),  # 13: RCC curve 3
    (+3.7043, 0.0971),  # 14: RCC curve 4
    (+3.7440, 0.0485),  # 15: RCC curve 5
    (+3.7602, 0.0000),  # 16: LE nose
)

# Centered 3.75 m Big-S airfoil profile (Y in [-1.875, +1.875], exact 0.648 m Big-S thickness,
# matching 0.440 m rounded TE for Big-S Elevon compatibility and rounded RCC LE).
BIGS_375_UPPER_PROFILE: tuple[tuple[float, float], ...] = (
    (-1.8750, 0.0000),  # 0:  TE tip
    (-1.8624, 0.0791),  # 1:  TE round 1
    (-1.8094, 0.1539),  # 2:  TE round 2
    (-1.7258, 0.2032),  # 3:  TE round 3
    (-1.5875, 0.2198),  # 4:  TE shoulder (0.440 m thick)
    (-1.0300, 0.2700),  # 5:  Aft ramp 1
    (-0.4600, 0.2990),  # 6:  Aft ramp 2
    (+0.1800, 0.3239),  # 7:  Flat structural fuel deck aft crest
    (+0.9200, 0.3240),  # 8:  Flat structural fuel deck fwd crest
    (+1.1500, 0.3127),  # 9:  Fwd shoulder 1
    (+1.3400, 0.2994),  # 10: RCC leading-edge collar seam
    (+1.5350, 0.2468),  # 11: RCC curve 1
    (+1.6900, 0.1951),  # 12: RCC curve 2
    (+1.7800, 0.1456),  # 13: RCC curve 3
    (+1.8280, 0.0971),  # 14: RCC curve 4
    (+1.8610, 0.0485),  # 15: RCC curve 5
    (+1.8750, 0.0000),  # 16: LE nose
)

# Profile vertex indices delimiting material/UV zones on CurvedLE
IDX_TE_TIP: int = 0
IDX_TE_SHOULDER: int = 4   # Indices 0..4 = Trailing Edge trim/cove
IDX_CREST_AFT: int = 7     # First full-thickness (0.324 m) crest station
IDX_RCC_COLLAR: int = 10   # Indices 4..10 = Main TPS Wing Skin
IDX_LE_NOSE: int = 16      # Indices 10..16 = RCC Leading Edge


@dataclass(frozen=True)
class EdgeProfileSpec:
    """Upper airfoil profile + explicit zone boundaries for one Edge Style variant."""

    style: str
    upper: tuple[tuple[float, float], ...]
    # Zone index boundaries along `upper` (0 .. len(upper)-1):
    #   [0 .. te_end]        -> te_zone (`te_trim` on CurvedLE/FlatLE, `flat_face` on FlatSlab)
    #   [te_end .. skin_end] -> `skin` (main AFRSI / HRSI upper & lower deck)
    #   [skin_end .. end]    -> le_zone (`rcc_le` on CurvedLE, `flat_face` on FlatLE/FlatSlab)
    te_end: int
    skin_end: int
    te_zone: str
    le_zone: str


def build_edge_profile(base_upper: Sequence[tuple[float, float]], style: str) -> EdgeProfileSpec:
    """Derive the exact upper `(y, z)` profile and zone boundaries for `CurvedLE`, `FlatLE`, or `FlatSlab`."""
    if style == "CurvedLE":
        return EdgeProfileSpec(
            style="CurvedLE",
            upper=tuple(base_upper),
            te_end=IDX_TE_SHOULDER,
            skin_end=IDX_RCC_COLLAR,
            te_zone="te_trim",
            le_zone="rcc_le",
        )

    y_min = base_upper[0][0]
    y_max = base_upper[-1][0]
    bev = FLAT_EDGE_BEVEL_M
    z_top = HALF_THICKNESS_M
    z_bev = z_top - bev

    if style == "FlatLE":
        # Preserve exact aft Big-S taper + rounded TE through IDX_CREST_AFT (7), then hold constant
        # full 0.648 m thickness straight to the 18 mm front structural chamfer and vertical front face.
        aft_pts = list(base_upper[: IDX_CREST_AFT + 1])
        y_crest = aft_pts[-1][0]
        y_fwd_bev = y_max - bev
        # Add clean mid-deck station between y_crest and y_fwd_bev for balanced quad aspect ratios
        y_mid_deck = 0.5 * (y_crest + y_fwd_bev)
        pts = tuple(
            aft_pts
            + [
                (y_mid_deck, z_top),
                (y_fwd_bev, z_top),     # skin_end: top of front chamfer
                (y_max, z_bev),         # vertical front face upper corner
                (y_max, 0.0),           # vertical front face centerline
            ]
        )
        return EdgeProfileSpec(
            style="FlatLE",
            upper=pts,
            te_end=IDX_TE_SHOULDER,
            skin_end=len(pts) - 3,
            te_zone="te_trim",
            le_zone="flat_face",
        )

    if style == "FlatSlab":
        # Constant full 0.648 m thickness across entire chord with 18 mm chamfers & vertical front/back faces.
        y_aft_bev = y_min + bev
        y_fwd_bev = y_max - bev
        n_deck_segs = 5
        deck_pts = [
            (y_aft_bev + (k / n_deck_segs) * (y_fwd_bev - y_aft_bev), z_top)
            for k in range(n_deck_segs + 1)
        ]
        pts = tuple(
            [
                (y_min, 0.0),           # 0: vertical rear face centerline
                (y_min, z_bev),         # 1: vertical rear face upper corner
            ]
            + deck_pts                  # 2 .. 2+n_deck_segs: flat 0.648 m TPS deck
            + [
                (y_max, z_bev),         # vertical front face upper corner
                (y_max, 0.0),           # vertical front face centerline
            ]
        )
        return EdgeProfileSpec(
            style="FlatSlab",
            upper=pts,
            te_end=2,
            skin_end=2 + n_deck_segs,
            te_zone="flat_face",
            le_zone="flat_face",
        )

    raise ValueError(f"Unknown edge style: {style!r} (expected one of {EDGE_STYLES})")


# Shared 2048x2048 UV atlas layout (non-overlapping rectangular regions in [0, 1]^2)
# Margins >= 0.015 (~30 px) prevent mipmap bleed across zones.
UV_ATLAS_REGIONS: dict[str, tuple[float, float, float, float]] = {
    # (u_min, v_min, u_max, v_max)
    "rcc_le": (0.015, 0.015, 0.985, 0.175),     # 1987 x 328 px — segmented RCC leading edge
    "te_trim": (0.015, 0.195, 0.985, 0.285),    # 1987 x 184 px — dark trailing-edge trim/cove
    "skin": (0.015, 0.305, 0.725, 0.985),       # 1454 x 1393 px — main upper/lower TPS skin (6 bays x 6 rows)
    "end_rib": (0.745, 0.305, 0.985, 0.985),    # 492 x 1393 px — chamfered end-rib & structural splice faces
}

TEX_SIZE: int = 2048
DIFF_WHITE_STEM: str = "bigs_wings_white_DIFF"
DIFF_SMOOTH_WHITE_STEM: str = "bigs_wings_smooth_white_DIFF"
DIFF_DARK_STEM: str = "bigs_wings_dark_DIFF"
NRM_STEM: str = "bigs_wings_NRM"
NRM_SMOOTH_STEM: str = "bigs_wings_smooth_NRM"
PARTS_SUBDIR: str = "OOPS_Parts/Parts/bigs_wings"


# ---------------------------------------------------------------------------
# Parametric Part Specification Table
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class WingPartSpec:
    """Complete engineering, geometry, UV, and `.cfg` spec for one Big-S Wing Connector."""

    part_id: str
    title: str
    description: str
    span_m: float
    profile_upper: tuple[tuple[float, float], ...]
    deflection_lift_coeff: float
    mass_t: float
    liquid_fuel: int
    cost: int
    entry_cost: int
    com_offset: tuple[float, float, float]
    uv_span_frac: float      # Fraction of UV skin U-width (snaps cleanly to whole panel bays)
    uv_chord_frac: float     # Fraction of UV skin V-height (uniform physical texel scale)
    tags: str

    @property
    def root_name(self) -> str:
        return f"{self.part_id}_Root"

    @property
    def model_name(self) -> str:
        return f"{self.part_id}_Model"

    def edge_mesh_name(self, style: str) -> str:
        return f"WingMesh_{style}"

    def edge_collider_name(self, style: str) -> str:
        return f"Collider_{style}"

    def edge_profile(self, style: str) -> EdgeProfileSpec:
        return build_edge_profile(self.profile_upper, style)

    @property
    def x_min(self) -> float:
        return -self.span_m

    @property
    def x_max(self) -> float:
        return ROOT_TUCK_IN_M

    @property
    def y_min(self) -> float:
        return self.profile_upper[0][0]

    @property
    def y_max(self) -> float:
        return self.profile_upper[-1][0]

    @property
    def chord_m(self) -> float:
        return self.y_max - self.y_min

    @property
    def half_thickness_m(self) -> float:
        return max(z for _, z in self.profile_upper)

    @property
    def full_thickness_m(self) -> float:
        return 2.0 * self.half_thickness_m

    @property
    def expected_bounds_ksp(self) -> tuple[tuple[float, float, float], tuple[float, float, float]]:
        """Exact `(min_xyz, max_xyz)` in KSP Unity & Three.js RH coordinates."""
        return (
            (self.x_min, self.y_min, -self.half_thickness_m),
            (self.x_max, self.y_max, +self.half_thickness_m),
        )


WING_SPECS: tuple[WingPartSpec, ...] = (
    WingPartSpec(
        part_id="oopsBigSWingSquare",
        title="Big-S Wing Connector Type A (6m)",
        description=(
            "Full-chord 6 m square Big-S wet wing root panel engineered to mate flush with the "
            "stock Big-S Delta Wing. Packs 600 units of Liquid Fuel inside a 2400 K reentry-rated "
            "airfoil shell with selectable Curved LE, Flat LE, and Flat Slab edge profiles."
        ),
        span_m=5.95,
        profile_upper=STOCK_BIGS_6M_UPPER_PROFILE,
        deflection_lift_coeff=10.0,
        mass_t=1.00,
        liquid_fuel=600,
        cost=6000,
        entry_cost=48000,
        com_offset=(-2.975, 0.786, 0.0),
        uv_span_frac=1.0,          # 6 full spanwise bays (0.992 m each)
        uv_chord_frac=1.0,         # Full 6 chordwise rows
        tags="oops bigs big-s aero aircraft connector foil fuel ?lf lift liquid plane shuttle wet wing 6m square",
    ),
    WingPartSpec(
        part_id="oopsBigSWingRect",
        title="Big-S Wing Connector Type B (3x6m)",
        description=(
            "Half-span 3 x 6 m Big-S wet wing root extension matching the exact root airfoil "
            "cross-section of the stock Big-S Delta Wing. Ideal for widening Mk3 and Mk4 "
            "spaceplane wingboxes with switchable Curved LE, Flat LE, and Flat Slab edges."
        ),
        span_m=2.975,
        profile_upper=STOCK_BIGS_6M_UPPER_PROFILE,
        deflection_lift_coeff=5.0,
        mass_t=0.50,
        liquid_fuel=300,
        cost=3000,
        entry_cost=36400,
        com_offset=(-1.4875, 0.786, 0.0),
        uv_span_frac=0.5,          # 3 full spanwise bays (0.992 m each)
        uv_chord_frac=1.0,         # Full 6 chordwise rows
        tags="oops bigs big-s aero aircraft connector foil fuel ?lf lift liquid plane shuttle wet wing 3x6m rect",
    ),
    WingPartSpec(
        part_id="oopsBigSWingSquare375",
        title="Big-S Wing Connector Type C (3.75m)",
        description=(
            "Compact 3.75 m square Big-S wet wing connector on the standard 1.875 m spaceplane "
            "grid. Carries 240 units of Liquid Fuel in the full 0.648 m reentry-rated Big-S "
            "profile with switchable Curved LE, Flat LE, and Flat Slab edges."
        ),
        span_m=3.75,
        profile_upper=BIGS_375_UPPER_PROFILE,
        deflection_lift_coeff=4.0,
        mass_t=0.40,
        liquid_fuel=240,
        cost=2400,
        entry_cost=28000,
        com_offset=(-1.875, 0.0, 0.0),
        uv_span_frac=4.0 / 6.0,    # 4 full spanwise bays (0.9375 m each)
        uv_chord_frac=4.0 / 6.0,   # 4 full chordwise rows (uniform physical tile scale)
        tags="oops bigs big-s aero aircraft connector foil fuel ?lf lift liquid plane shuttle wet wing 375 square",
    ),
    WingPartSpec(
        part_id="oopsBigSWingRect188",
        title="Big-S Wing Connector Type D (1.88x3.75m)",
        description=(
            "Half-span 1.875 x 3.75 m Big-S wet wing fillet and root extender built to the "
            "1.875 m spaceplane grid. Bridges curved Mk3/Mk4 fuselages cleanly with switchable "
            "Curved LE, Flat LE, and Flat Slab edges at full 2400 K thermal rating."
        ),
        span_m=1.875,
        profile_upper=BIGS_375_UPPER_PROFILE,
        deflection_lift_coeff=2.0,
        mass_t=0.20,
        liquid_fuel=120,
        cost=1200,
        entry_cost=18000,
        com_offset=(-0.9375, 0.0, 0.0),
        uv_span_frac=2.0 / 6.0,    # 2 full spanwise bays (0.9375 m each)
        uv_chord_frac=4.0 / 6.0,   # 4 full chordwise rows (uniform physical tile scale)
        tags="oops bigs big-s aero aircraft connector foil fuel ?lf lift liquid plane shuttle wet wing 188 rect",
    ),
)

WING_SPECS_BY_ID: dict[str, WingPartSpec] = {s.part_id: s for s in WING_SPECS}


# ---------------------------------------------------------------------------
# Pure-Python Profile, Coordinate, Collider, and Validation Helpers
# ---------------------------------------------------------------------------


def ksp_to_blender(x: float, y: float, z: float) -> tuple[float, float, float]:
    """Convert KSP Unity `(x_span, y_chord, z_thick)` -> Blender export `(bx, by, bz) = (x, -z, y)`.

    Verified against `io_object_mu`: `(bx, by, bz) -> Unity (bx, bz, by) = (x, y, -z)`.
    """
    return (x, -z, y)


def blender_to_ksp(bx: float, by: float, bz: float) -> tuple[float, float, float]:
    """Inverse of `ksp_to_blender` matching `io_object_mu` export `(bx, bz, by)`."""
    return (bx, bz, by)


def full_closed_profile(upper: Sequence[tuple[float, float]]) -> list[tuple[float, float]]:
    """Build a closed CCW 2D `(y, z)` airfoil loop from TE -> upper -> LE -> lower (no duplicate endpoints)."""
    pts: list[tuple[float, float]] = list(upper)
    for y, z in reversed(upper[1:-1]):
        pts.append((y, -z))
    return pts


def profile_arc_lengths(upper: Sequence[tuple[float, float]], i0: int, i1: int) -> list[float]:
    """Return normalized [0, 1] cumulative arc-length parameters along `upper[i0..i1]` inclusive."""
    sub = upper[i0 : i1 + 1]
    cum = [0.0]
    for a, b in zip(sub, sub[1:]):
        cum.append(cum[-1] + math.hypot(b[0] - a[0], b[1] - a[1]))
    total = cum[-1] if cum[-1] > 1e-9 else 1.0
    return [d / total for d in cum]


def collider_profile_upper(upper: Sequence[tuple[float, float]], style: str = "CurvedLE") -> list[tuple[float, float]]:
    """Return a clean convex upper profile subset for the low-poly convex MeshCollider of `style`."""
    if style == "CurvedLE":
        pick = (0, 4, 6, 7, 8, 10, 16)
        return [upper[i] for i in pick]
    if style == "FlatLE":
        # TE tip (0), TE shoulder (4), aft ramp (6), aft crest (7), top-front corner (y_max, z_top), front center (y_max, 0)
        y_max = upper[-1][0]
        return [upper[0], upper[4], upper[6], upper[7], (y_max, HALF_THICKNESS_M), (y_max, 0.0)]
    if style == "FlatSlab":
        y_min = upper[0][0]
        y_max = upper[-1][0]
        return [(y_min, 0.0), (y_min, HALF_THICKNESS_M), (y_max, HALF_THICKNESS_M), (y_max, 0.0)]
    raise ValueError(f"Unknown edge style: {style!r}")


def is_upper_profile_convex(upper: Sequence[tuple[float, float]], eps: float = 1e-4) -> bool:
    """Verify non-decreasing Y and concave-down upper boundary (every closed mirror loop is 100% convex)."""
    if len(upper) < 3:
        return False
    if abs(upper[0][1]) > 1e-6 or abs(upper[-1][1]) > 1e-6:
        return False
    # Check non-negative z and CCW/right-turn convexity via 2D cross products on consecutive edges:
    # From TE -> upper -> LE, tangent turns strictly clockwise (or stays collinear): cross(v1, v2) <= eps.
    for (y0, z0), (y1, z1) in zip(upper, upper[1:]):
        if y1 < y0 - 1e-6:
            return False
        if z0 < -1e-6 or z1 < -1e-6:
            return False
        if math.hypot(y1 - y0, z1 - z0) < 1e-6:
            return False
    for (y0, z0), (y1, z1), (y2, z2) in zip(upper, upper[1:], upper[2:]):
        dy1, dz1 = y1 - y0, z1 - z0
        dy2, dz2 = y2 - y1, z2 - z1
        cross = dy1 * dz2 - dz1 * dy2
        if cross > eps * (math.hypot(dy1, dz1) * math.hypot(dy2, dz2) + 1.0):
            return False
    return True


def is_upper_profile_strictly_convex(upper: Sequence[tuple[float, float]], eps: float = 1e-4) -> bool:
    """Verify strictly increasing Y and non-increasing slope dz/dy (for curved airfoils)."""
    if not is_upper_profile_convex(upper, eps=eps):
        return False
    for (y0, _), (y1, _) in zip(upper, upper[1:]):
        if y1 <= y0 + 1e-6:
            return False
    return True


def uv_regions_overlap() -> list[tuple[str, str]]:
    """Return any overlapping `(name_a, name_b)` pairs in `UV_ATLAS_REGIONS`."""
    items = list(UV_ATLAS_REGIONS.items())
    overlaps: list[tuple[str, str]] = []
    for i, (na, (ua0, va0, ua1, va1)) in enumerate(items):
        for nb, (ub0, vb0, ub1, vb1) in items[i + 1 :]:
            if ua0 < ub1 and ub0 < ua1 and va0 < vb1 and vb0 < va1:
                overlaps.append((na, nb))
    return overlaps


def collider_vertices_ksp(spec: WingPartSpec, style: str = "CurvedLE") -> list[tuple[float, float, float]]:
    """Return all KSP-space `(x, y, z)` vertices of the convex wing collider prism for `style`."""
    ep = spec.edge_profile(style)
    loop = full_closed_profile(collider_profile_upper(ep.upper, style))
    verts: list[tuple[float, float, float]] = []
    for x in (spec.x_min, 0.02):
        for y, z in loop:
            verts.append((x, y, z))
    return verts


def render_part_cfg(spec: WingPartSpec) -> str:
    """Generate the complete KSP `PART { ... }` `.cfg` file for one Big-S Wing Connector."""
    cx, cy, cz = spec.com_offset

    def _fmt(v: float) -> str:
        s = f"{v:.4f}".rstrip("0").rstrip(".")
        return s if "." in s else f"{s}.0"

    com_str = f"{_fmt(cx)}, {_fmt(cy)}, {_fmt(cz)}"
    mass_str = f"{spec.mass_t:.2f}"
    lift_str = f"{spec.deflection_lift_coeff:.1f}"

    return f"""// OOPS Aerospace - {spec.title}
// Wet Big-S structural wing connector matching stock Big-S Delta Wing profile, thermal rating, and aero scaling.

PART
{{
    name = {spec.part_id}
    module = Part
    author = OOPS Aerospace

    MODEL
    {{
        model = {PARTS_SUBDIR}/{spec.part_id}
    }}
    scale = 1.0
    rescaleFactor = 1.0

    node_attach = 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 1
    CoMOffset = {com_str}
    CoLOffset = {com_str}
    CoPOffset = {com_str}

    TechRequired = experimentalAerodynamics
    entryCost = {spec.entry_cost}
    cost = {spec.cost}
    category = Aero
    subcategory = 0
    title = {spec.title}
    manufacturer = OOPS Aerospace
    description = {spec.description}

    // attachment rules: stack, srfAttach, allowStack, allowSrfAttach, allowCollision
    attachRules = 0,1,0,1,1

    mass = {mass_str}
    thermalMassModifier = 8.0
    heatConductivity = 0.06
    emissiveConstant = 0.95
    dragModelType = none
    maximum_drag = 0.02
    minimum_drag = 0.02
    angularDrag = 2
    crashTolerance = 15
    maxTemp = 2400
    explosionPotential = 0.1
    fuelCrossFeed = True
    bulkheadProfiles = srf
    tags = {spec.tags}

    VABORGANIZER
    {{
        organizerSubcategory = wings
    }}

    MODULE
    {{
        name = ModuleLiftingSurface
        useInternalDragModel = True
        deflectionLiftCoeff = {lift_str}
        dragAtMaxAoA = 0.6
        dragAtMinAoA = 0.0
    }}

    RESOURCE
    {{
        name = LiquidFuel
        amount = {spec.liquid_fuel}
        maxAmount = {spec.liquid_fuel}
    }}

    MODULE
    {{
        name = ModuleB9PartSwitch
        moduleID = edgeSwitch
        switcherDescription = Edge Style
        affectDragCubes = false

        SUBTYPE
        {{
            name = CurvedLE
            title = Curved LE
            defaultSubtypePriority = 10
            descriptionSummary = Rounded RCC leading edge & tapered Big-S trailing edge
            descriptionDetail = Standard Big-S airfoil cross-section with dark segmented RCC leading edge and 0.44 m elevon-ready trailing edge. Mates flush spanwise with the stock Big-S Delta Wing.
            transform = WingMesh_CurvedLE
            primaryColor = #c8ccd0
            secondaryColor = #2b2e33
        }}
        SUBTYPE
        {{
            name = FlatLE
            title = Flat LE
            descriptionSummary = Squared full-depth front face with tapered Big-S trailing edge
            descriptionDetail = Full 0.648 m structural thickness carried straight to a chamfered vertical front splice face for flush fore-to-aft wingbox assembly, keeping the rounded aft trailing edge for Big-S Elevons.
            transform = WingMesh_FlatLE
            primaryColor = #aeb4bc
            secondaryColor = #555c66
        }}
        SUBTYPE
        {{
            name = FlatSlab
            title = Flat Slab (LE & TE)
            descriptionSummary = Constant 0.648 m structural slab with squared front & back edges
            descriptionDetail = Full-depth structural wingbox connector with chamfered vertical splice faces fore and aft, enabling seamless fore-to-aft and spanwise wing deck tiling without curved edge breaks.
            transform = WingMesh_FlatSlab
            primaryColor = #8a929c
            secondaryColor = #484f58
        }}
    }}

    MODULE
    {{
        name = ModuleB9PartSwitch
        moduleID = finishSwitch
        switcherDescription = Finish
        affectDragCubes = false

        SUBTYPE
        {{
            name = ShuttleWhite
            title = Shuttle White (Tiled)
            defaultSubtypePriority = 10
            descriptionSummary = Quilted paneled white AFRSI TPS with charcoal RCC leading edge
            descriptionDetail = Reentry-rated quilted white AFRSI thermal skin with panel seams, access hatches, segmented dark charcoal RCC leading-edge tiles, and trailing-edge trim.
            primaryColor = #d2d5d8
            secondaryColor = #2b2e33
            TEXTURE
            {{
                texture = {PARTS_SUBDIR}/{DIFF_WHITE_STEM}
                currentTexture = {DIFF_WHITE_STEM}
                baseTransform = {spec.model_name}
                shaderProperty = _MainTex
            }}
            TEXTURE
            {{
                texture = {PARTS_SUBDIR}/{NRM_STEM}
                currentTexture = {NRM_STEM}
                baseTransform = {spec.model_name}
                isNormalMap = true
                shaderProperty = _BumpMap
            }}
        }}
        SUBTYPE
        {{
            name = StockWhite
            title = Stock White (Smooth)
            descriptionSummary = Smooth off-white TPS matching stock Big-S Delta Wing
            descriptionDetail = Clean, smooth off-white thermal skin calibrated directly to stock C7 Aerospace Big-S wings with subtle weathering grain, dark charcoal RCC leading edge, and zero heavy panel grid lines.
            primaryColor = #d8dadc
            secondaryColor = #34383e
            TEXTURE
            {{
                texture = {PARTS_SUBDIR}/{DIFF_SMOOTH_WHITE_STEM}
                currentTexture = {DIFF_WHITE_STEM}
                baseTransform = {spec.model_name}
                shaderProperty = _MainTex
            }}
            TEXTURE
            {{
                texture = {PARTS_SUBDIR}/{NRM_SMOOTH_STEM}
                currentTexture = {NRM_STEM}
                baseTransform = {spec.model_name}
                isNormalMap = true
                shaderProperty = _BumpMap
            }}
        }}
        SUBTYPE
        {{
            name = DarkThermal
            title = Dark Thermal
            descriptionSummary = Full charcoal HRSI shuttle thermal tile finish
            descriptionDetail = Staggered dark charcoal HRSI ceramic thermal tiles across upper and lower wing surfaces with gunmetal RCC leading-edge blocks and titanium structural splice seams.
            primaryColor = #26292e
            secondaryColor = #4b515a
            TEXTURE
            {{
                texture = {PARTS_SUBDIR}/{DIFF_DARK_STEM}
                currentTexture = {DIFF_WHITE_STEM}
                baseTransform = {spec.model_name}
                shaderProperty = _MainTex
            }}
            TEXTURE
            {{
                texture = {PARTS_SUBDIR}/{NRM_STEM}
                currentTexture = {NRM_STEM}
                baseTransform = {spec.model_name}
                isNormalMap = true
                shaderProperty = _BumpMap
            }}
        }}
    }}
}}
"""


def validate_cfg_text(spec: WingPartSpec, text: str) -> None:
    """Assert structural, aero, resource, VABOrganizer, and dual-B9PartSwitch invariants on a `.cfg` string."""
    assert text.count("{") == text.count("}"), f"{spec.part_id}: unbalanced braces"
    required = (
        f"name = {spec.part_id}",
        f"model = {PARTS_SUBDIR}/{spec.part_id}",
        f"title = {spec.title}",
        "manufacturer = OOPS Aerospace",
        "TechRequired = experimentalAerodynamics",
        "category = Aero",
        "bulkheadProfiles = srf",
        "attachRules = 0,1,0,1,1",
        "node_attach = 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 1",
        "dragModelType = none",
        "maxTemp = 2400",
        "thermalMassModifier = 8.0",
        "heatConductivity = 0.06",
        "emissiveConstant = 0.95",
        "fuelCrossFeed = True",
        "organizerSubcategory = wings",
        f"deflectionLiftCoeff = {spec.deflection_lift_coeff:.1f}",
        f"amount = {spec.liquid_fuel}",
        f"maxAmount = {spec.liquid_fuel}",
        "moduleID = edgeSwitch",
        "switcherDescription = Edge Style",
        "name = CurvedLE",
        "title = Curved LE",
        "transform = WingMesh_CurvedLE",
        "name = FlatLE",
        "title = Flat LE",
        "transform = WingMesh_FlatLE",
        "name = FlatSlab",
        "title = Flat Slab (LE & TE)",
        "transform = WingMesh_FlatSlab",
        "moduleID = finishSwitch",
        "switcherDescription = Finish",
        f"baseTransform = {spec.model_name}",
        f"currentTexture = {DIFF_WHITE_STEM}",
        f"texture = {PARTS_SUBDIR}/{DIFF_WHITE_STEM}",
        f"texture = {PARTS_SUBDIR}/{DIFF_SMOOTH_WHITE_STEM}",
        f"texture = {PARTS_SUBDIR}/{DIFF_DARK_STEM}",
        f"currentTexture = {NRM_STEM}",
        f"texture = {PARTS_SUBDIR}/{NRM_STEM}",
        f"texture = {PARTS_SUBDIR}/{NRM_SMOOTH_STEM}",
        "isNormalMap = true",
        "shaderProperty = _MainTex",
        "shaderProperty = _BumpMap",
        "name = StockWhite",
        "title = Stock White (Smooth)",
    )
    for needle in required:
        assert needle in text, f"{spec.part_id}: missing {needle!r}"
