"""Pure-Python parametric geometry, airfoil profiles, UV layout, and `.cfg` generator for OOPS Big-S Wing Connectors.

All coordinates in this module follow KSP Unity part-local space (matching stock `wingShuttleDelta`):
  - X: span (`-span` outboard tip .. `+0.097` inboard root tuck-in; attach seam at `X = 0.0`)
  - Y: chord (`y_te` aft trailing edge .. `y_le` forward leading edge)
  - Z: symmetric airfoil thickness (`-0.324` .. `+0.324`, `0.648 m` peak)

Orthogonal `ModuleB9PartSwitch` variants:
  1. `edgeSwitch` (Fore/Aft Edges — backward-compatible subtype names):
     - `CurvedLE`: Rounded dark RCC leading edge & tapered Big-S trailing edge (acts as front edge).
     - `FlatLE`:   Squared-off vertical front face at full `0.648 m` thickness (accepts another Big-S in front)
                   while keeping the rounded Big-S trailing edge for flush elevon mounting.
     - `FlatSlab`: Constant `0.648 m` thickness fore-to-aft with squared front & back faces (accepts wings fore & aft).
  2. `sideSwitch` (Outer Side / Tip):
     - `FlatSide`:   Full-profile vertical outboard splice face at `X = -span` (accepts another Big-S beside it;
                     zero corner thinning when paired with `FlatLE` / `FlatSlab`).
     - `CurvedSide`: Exposed aerodynamic rounded dark RCC outer wingtip (with smooth quarter-round outer-front corner
                     when paired with `CurvedLE`, and flush fore-aft vertical splice alignment when paired with
                     `FlatLE` / `FlatSlab`).
  3. `finishSwitch` (Finish):
     - `ShuttleWhite`: Quilted paneled white AFRSI TPS + tiled normal map.
     - `StockWhite`:   Stock Geometric White derived from stock `ShuttleWings.dds` + matched geometric normal map.
     - `DarkThermal`:  Charcoal HRSI staggered shuttle tiles + tiled normal map.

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
SIDE_STYLES: tuple[str, ...] = ("FlatSide", "CurvedSide")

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

# Exact stock Big-S RCC tip-rounding profile `(d_inward_m, z_norm)` derived directly from STOCK_BIGS_6M_UPPER_PROFILE[8..16].
# Used for exposed `CurvedSide` rounded outer wingtips so the side tip curvature & dark RCC band match the leading edge 1:1.
SIDE_TIP_RCC_CURVE: tuple[tuple[float, float], ...] = tuple(
    (3.7602 - y, z / HALF_THICKNESS_M) for y, z in reversed(STOCK_BIGS_6M_UPPER_PROFILE[8:])
)
SIDE_TIP_RCC_WIDTH_M: float = 3.7602 - 3.1199   # 0.6403 m (dark RCC wrap width)
SIDE_TIP_FULL_WIDTH_M: float = 3.7602 - 2.4301  # 1.3301 m (full crest transition)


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
DIFF_STOCK_WHITE_STEM: str = "bigs_wings_stock_white_DIFF"
DIFF_DARK_STEM: str = "bigs_wings_dark_DIFF"
NRM_STEM: str = "bigs_wings_NRM"
NRM_STOCK_STEM: str = "bigs_wings_stock_NRM"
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

    def side_mesh_name(self, side_style: str) -> str:
        return "Side_Flat" if side_style == "FlatSide" else "Side_Curved"

    def edge_collider_name(self, style: str, side_style: str = "FlatSide") -> str:
        # Preserve exact legacy `Collider_<style>` names on default FlatSide for 100% Helios 2.craft srfN compatibility
        if side_style == "FlatSide":
            return f"Collider_{style}"
        return f"Collider_{style}_{side_style}"

    def edge_profile(self, style: str) -> EdgeProfileSpec:
        return build_edge_profile(self.profile_upper, style)

    @property
    def side_tip_scale(self) -> float:
        """Scale factor for `CurvedSide` RCC tip width (`1.0` on 3m+ spans, proportional on 1.875m)."""
        return 1.0 if self.span_m >= 2.5 else (0.44 / SIDE_TIP_RCC_WIDTH_M)

    @property
    def side_tip_rcc_width_m(self) -> float:
        return SIDE_TIP_RCC_WIDTH_M * self.side_tip_scale

    @property
    def side_tip_full_width_m(self) -> float:
        return SIDE_TIP_FULL_WIDTH_M * self.side_tip_scale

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
            "airfoil shell with orthogonal Fore/Aft Edge (Curved LE / Flat LE / Flat Slab) and "
            "Outer Side (Flat Splice / Curved Tip) B9 variants."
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
            "spaceplane wingboxes with orthogonal Fore/Aft Edge and Outer Side B9 variants."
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
            "profile with orthogonal Fore/Aft Edge and Outer Side B9 variants."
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
            "1.875 m spaceplane grid. Bridges curved Mk3/Mk4 fuselages cleanly with orthogonal "
            "Fore/Aft Edge and Outer Side B9 variants at full 2400 K thermal rating."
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
# Pure-Python Profile, Curved-Side Station Loft, Coordinate, and Validation Helpers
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


def _interp_curve_mono(d: float, pts: Sequence[tuple[float, float]]) -> float:
    if d <= pts[0][0]:
        return pts[0][1]
    if d >= pts[-1][0]:
        return pts[-1][1]
    for (d0, z0), (d1, z1) in zip(pts, pts[1:]):
        if d <= d1:
            t = (d - d0) / max(d1 - d0, 1e-9)
            return z0 + t * (z1 - z0)
    return pts[-1][1]


def eval_side_tip_norm(d_side: float, side_scale: float = 1.0) -> float:
    """Normalized `[0, 1]` thickness envelope inward from an exposed `CurvedSide` outer tip."""
    return _interp_curve_mono(d_side / max(side_scale, 1e-6), SIDE_TIP_RCC_CURVE)


@dataclass(frozen=True)
class ConnectorStation:
    """One spanwise cross-section station of a Big-S Wing Connector."""

    x: float
    upper: tuple[tuple[float, float], ...]
    in_side_rcc: bool        # True when station lies inside the outer dark RCC tip wrap (CurvedSide only)
    side_rcc_t: float        # [0..1] normalized RCC wrap param (0 = collar seam, 1 = outer tip edge)


def build_connector_stations(
    spec: WingPartSpec,
    edge_style: str,
    side_style: str = "FlatSide",
) -> list[ConnectorStation]:
    """Build ordered spanwise stations from outer tip (`X = -span_m`) -> root (`0.0`) -> tuck-in (`+0.097`).

    Corner geometry guarantees:
      - `FlatLE`/`FlatSlab` + `FlatSide`:  Constant full `0.648 m` thickness right to the outer-front corner (0 thinning).
      - `FlatLE`/`FlatSlab` + `CurvedSide`: Front vertical splice plane stays straight (`Y = y_max`), while ONLY the
                                            exposed outer side rounds down via `eval_side_tip_norm(d_side)`. Two
                                            `CurvedSide` connectors tiled fore-to-aft match 100% flush along their seam.
      - `CurvedLE` + `FlatSide`:            ONLY the front leading edge curves; outer side stays full airfoil profile.
      - `CurvedLE` + `CurvedSide`:          Smooth quarter-round outer-front corner blending both exposed RCC edges!
    """
    if side_style not in SIDE_STYLES:
        raise ValueError(f"Unknown side style: {side_style!r} (expected one of {SIDE_STYLES})")

    ep = spec.edge_profile(edge_style)
    base_up = ep.upper
    y_min = spec.y_min
    y_max = spec.y_max
    y_mid = 0.5 * (y_min + y_max)
    x_tip = -spec.span_m

    if side_style == "FlatSide":
        x_tip_lip = x_tip + 0.016
        n_span_sub = max(2, int(round(spec.span_m / 1.5)))
        xs = [x_tip, x_tip_lip]
        for k in range(1, n_span_sub):
            xs.append(x_tip_lip + (k / n_span_sub) * (0.0 - x_tip_lip))
        xs.append(0.0)
        stations = [ConnectorStation(x=xv, upper=base_up, in_side_rcc=False, side_rcc_t=0.0) for xv in xs]
        tuck_up = tuple((y_mid + (y - y_mid) * 0.985, z * 0.94) for y, z in base_up)
        stations.append(ConnectorStation(x=ROOT_TUCK_IN_M, upper=tuck_up, in_side_rcc=False, side_rcc_t=0.0))
        return stations

    # CurvedSide: smooth aerodynamic rounded dark-RCC outer tip matching stock Big-S leading-edge curvature
    sc = spec.side_tip_scale
    w_rcc = spec.side_tip_rcc_width_m
    w_full = spec.side_tip_full_width_m

    # Sample exact stock RCC nose stations inward from x_tip
    d_rcc_raw = [d * sc for d, _ in SIDE_TIP_RCC_CURVE]  # 0.0 .. w_full
    # Prepend/keep strict ascending order & add clean interior deck stations to x = 0.0
    xs_curved = [x_tip + d for d in d_rcc_raw if x_tip + d < -0.05]
    x_last = xs_curved[-1]
    n_inner = max(2, int(math.ceil(abs(x_last) / 1.5)))
    for k in range(1, n_inner):
        xs_curved.append(x_last + (k / n_inner) * (0.0 - x_last))
    xs_curved.append(0.0)

    # Quarter-round corner radii ONLY on exposed curved front/rear edges (ZERO corner clipping on flat splice edges!)
    r_le = w_rcc if edge_style == "CurvedLE" else 0.0
    r_te = (0.28 * sc) if edge_style in ("CurvedLE", "FlatLE") else 0.0

    stations_c: list[ConnectorStation] = []
    for xv in xs_curved:
        d_side = max(0.0, xv - x_tip)
        f_side = eval_side_tip_norm(d_side, sc)

        # Quarter-round planform retraction on exposed curved edges only
        if r_le > 1e-6 and d_side < r_le:
            u_c = (r_le - d_side) / r_le
            y_le_loc = y_max - r_le * (1.0 - math.sqrt(max(0.0, 1.0 - u_c * u_c)))
        else:
            y_le_loc = y_max

        if r_te > 1e-6 and d_side < r_te:
            u_t = (r_te - d_side) / r_te
            y_te_loc = y_min + r_te * (1.0 - math.sqrt(max(0.0, 1.0 - u_t * u_t)))
        else:
            y_te_loc = y_min

        # Linearly remap base_up Y coordinates into [y_te_loc, y_le_loc] and scale Z by f_side
        chord_base = y_max - y_min
        chord_loc = max(0.05, y_le_loc - y_te_loc)
        up_pts: list[tuple[float, float]] = []
        for idx, (yb, zb) in enumerate(base_up):
            t_y = (yb - y_min) / chord_base
            yl = y_te_loc + t_y * chord_loc
            # Keep exact vertical front/rear faces vertical on FlatLE/FlatSlab
            if idx in (0, len(base_up) - 1):
                zl = 0.0
            else:
                zl = zb * f_side
            up_pts.append((yl, zl))

        in_rcc = d_side <= w_rcc + 1e-4
        rcc_t = max(0.0, min(1.0, 1.0 - d_side / max(w_rcc, 1e-6))) if in_rcc else 0.0
        stations_c.append(
            ConnectorStation(x=xv, upper=tuple(up_pts), in_side_rcc=in_rcc, side_rcc_t=rcc_t)
        )

    # Root tuck-in at X = +0.097
    tuck_up = tuple((y_mid + (y - y_mid) * 0.985, z * 0.94) for y, z in base_up)
    stations_c.append(ConnectorStation(x=ROOT_TUCK_IN_M, upper=tuck_up, in_side_rcc=False, side_rcc_t=0.0))
    return stations_c


def collider_profile_upper(upper: Sequence[tuple[float, float]], style: str = "CurvedLE") -> list[tuple[float, float]]:
    """Return a clean convex upper profile subset for the low-poly convex MeshCollider of `style`."""
    if style == "CurvedLE":
        pick = (0, 4, 6, 7, 8, 10, 16)
        return [upper[i] for i in pick]
    if style == "FlatLE":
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


def collider_vertices_ksp(
    spec: WingPartSpec,
    style: str = "CurvedLE",
    side_style: str = "FlatSide",
) -> list[tuple[float, float, float]]:
    """Return all KSP-space `(x, y, z)` vertices of the convex wing collider for `(style, side_style)`."""
    if side_style == "FlatSide":
        ep = spec.edge_profile(style)
        loop = full_closed_profile(collider_profile_upper(ep.upper, style))
        verts: list[tuple[float, float, float]] = []
        for x in (spec.x_min, 0.02):
            for y, z in loop:
                verts.append((x, y, z))
        return verts

    # CurvedSide: sample tip centerline, RCC collar station, shoulder station, and root
    stations = build_connector_stations(spec, style, side_style)
    pick_indices = sorted({0, 3, 6, len(stations) - 2})
    verts_c: list[tuple[float, float, float]] = []
    for s_idx in pick_indices:
        st = stations[s_idx]
        xv = 0.02 if s_idx == len(stations) - 2 else st.x
        col_up = collider_profile_upper(st.upper, style)
        if s_idx == 0:
            # Outer tip line has z = 0
            verts_c.append((xv, st.upper[0][0], 0.0))
            verts_c.append((xv, st.upper[-1][0], 0.0))
        else:
            for y, z in full_closed_profile(col_up):
                verts_c.append((xv, y, z))
    return verts_c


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
        switcherDescription = Fore/Aft Edges
        affectDragCubes = false

        SUBTYPE
        {{
            name = CurvedLE
            title = Curved Front (Elevon Back)
            defaultSubtypePriority = 10
            descriptionSummary = Rounded RCC leading edge & tapered Big-S trailing edge
            descriptionDetail = Standard Big-S airfoil cross-section acting as an exposed leading edge in front with a 0.44 m elevon-ready trailing edge in back.
            transform = WingMesh_CurvedLE
            primaryColor = #c8ccd0
            secondaryColor = #2b2e33
        }}
        SUBTYPE
        {{
            name = FlatLE
            title = Flat Front (Elevon Back)
            descriptionSummary = Full 0.648 m flat front splice with tapered Big-S trailing edge
            descriptionDetail = Accepts another Big-S wing or Flush Delta directly in front at full 0.648 m thickness with zero corner thinning, while retaining the rounded trailing edge for Big-S Elevons.
            transform = WingMesh_FlatLE
            primaryColor = #aeb4bc
            secondaryColor = #555c66
        }}
        SUBTYPE
        {{
            name = FlatSlab
            title = Flat Slab (Front & Back)
            descriptionSummary = Constant 0.648 m structural slab accepting wings fore & aft
            descriptionDetail = Full-depth structural wingbox panel with squared vertical splice faces fore and aft for seamless multi-row tiling without curved edge breaks.
            transform = WingMesh_FlatSlab
            primaryColor = #8a929c
            secondaryColor = #484f58
        }}
    }}

    MODULE
    {{
        name = ModuleB9PartSwitch
        moduleID = sideSwitch
        switcherDescription = Outer Side
        affectDragCubes = false

        SUBTYPE
        {{
            name = FlatSide
            title = Flat Side (Accepts Wing)
            defaultSubtypePriority = 10
            descriptionSummary = Full-profile vertical outboard splice face with zero corner thinning
            descriptionDetail = Keeps full airfoil or 0.648 m slab thickness right to the outer splice face so another Big-S Connector or Delta Wing mates flush beside it with zero gap.
            transform = Side_Flat
            primaryColor = #b8bec6
            secondaryColor = #4c525a
        }}
        SUBTYPE
        {{
            name = CurvedSide
            title = Curved Tip (Exposed Side)
            descriptionSummary = Aerodynamic rounded dark RCC outer wingtip
            descriptionDetail = Smoothly tapers and rounds the exposed outboard edge with dark charcoal RCC thermal protection. Blends into a quarter-round corner on Curved Front and stays flush fore-to-aft on Flat Front / Flat Slab.
            transform = Side_Curved
            primaryColor = #d0d4d8
            secondaryColor = #26292e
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
            title = Stock Geometric White
            descriptionSummary = Stock Big-S geometric panels & weathering matched to ShuttleWings.dds
            descriptionDetail = Derived directly from stock C7 Aerospace ShuttleWings.dds with authentic irregular aerospace panel lines, subtle beveled shading, inspection hatches, and weathering grain so seams flow seamlessly from stock Big-S Delta Wings.
            primaryColor = #d8dadc
            secondaryColor = #34383e
            TEXTURE
            {{
                texture = {PARTS_SUBDIR}/{DIFF_STOCK_WHITE_STEM}
                currentTexture = {DIFF_WHITE_STEM}
                baseTransform = {spec.model_name}
                shaderProperty = _MainTex
            }}
            TEXTURE
            {{
                texture = {PARTS_SUBDIR}/{NRM_STOCK_STEM}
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
    """Assert structural, aero, resource, VABOrganizer, and triple-B9PartSwitch invariants on a `.cfg` string."""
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
        "name = CurvedLE",
        "transform = WingMesh_CurvedLE",
        "name = FlatLE",
        "transform = WingMesh_FlatLE",
        "name = FlatSlab",
        "transform = WingMesh_FlatSlab",
        "moduleID = sideSwitch",
        "name = FlatSide",
        "transform = Side_Flat",
        "name = CurvedSide",
        "transform = Side_Curved",
        "moduleID = finishSwitch",
        "switcherDescription = Finish",
        f"baseTransform = {spec.model_name}",
        f"currentTexture = {DIFF_WHITE_STEM}",
        f"texture = {PARTS_SUBDIR}/{DIFF_WHITE_STEM}",
        f"texture = {PARTS_SUBDIR}/{DIFF_STOCK_WHITE_STEM}",
        f"texture = {PARTS_SUBDIR}/{DIFF_DARK_STEM}",
        f"currentTexture = {NRM_STEM}",
        f"texture = {PARTS_SUBDIR}/{NRM_STEM}",
        f"texture = {PARTS_SUBDIR}/{NRM_STOCK_STEM}",
        "isNormalMap = true",
        "shaderProperty = _MainTex",
        "shaderProperty = _BumpMap",
        "name = StockWhite",
        "title = Stock Geometric White",
    )
    for needle in required:
        assert needle in text, f"{spec.part_id}: missing {needle!r}"
