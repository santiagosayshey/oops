"""Pure-Python parametric geometry, airfoil profiles, UV layout, and `.cfg` generator for Big-S Wing Connectors.

All coordinates in this module follow KSP Unity part-local space (matching stock `wingShuttleDelta`):
  - X: span (`-span` outboard tip .. `+0.097` inboard root tuck-in; attach seam at `X = 0.0`)
  - Y: chord (`y_te` aft trailing edge .. `y_le` forward leading edge)
  - Z: symmetric airfoil thickness (`-0.324` .. `+0.324`, `0.648 m` peak)

Orthogonal `ModuleB9PartSwitch` variants:
  1. `frontSwitch` (Front Edge):
     - `CurvedFront`: Rounded carbon-carbon leading edge.
     - `FlatFront`:   Full-depth squared vertical front splice face.
  2. `backSwitch` (Back Edge):
     - `ElevonBack`:  Tapered rounded Big-S trailing edge for elevons.
     - `FlatBack`:    Full-depth squared vertical rear splice face.
  3. `cornerSwitch` (Front Corner):
     - `SquareCorner`: Full-profile outer-front corner.
     - `FlushBlend`:   Diagonal Big-S leading-edge blend `z(X, Y) = z_base(Y) * g(d_side + d_front)`
                       on the outer-front corner when paired with `FlatFront`, with dark RCC mapped
                       to `d_side + d_front <= 0.6403 m` and skin to `0.6403 < d <= 1.3301 m`.
                       On `CurvedFront`, matches `CurvedFront` cleanly.
  4. `finishSwitch` (Finish):
     - `ShuttleWhite` (display title `Delta White`, default): Stock geometric white + matte weathered RCC.
     - `QuiltedWhite` (display title `Quilted White`): Square-tiled white thermal finish.
     - `DarkThermal`  (display title `Dark Thermal`): Charcoal thermal tile finish.
"""

from __future__ import annotations

from dataclasses import dataclass
import math
import re
from typing import Sequence

# ---------------------------------------------------------------------------
# Stock Big-S Ground-Truth Constants (extracted from Squad ShuttleDeltaWing.mu)
# ---------------------------------------------------------------------------

ROOT_TUCK_IN_M: float = 0.097
HALF_THICKNESS_M: float = 0.3240
FULL_THICKNESS_M: float = 2.0 * HALF_THICKNESS_M  # 0.6480 m
FLAT_EDGE_BEVEL_M: float = 0.018

FRONT_STYLES: tuple[str, ...] = ("CurvedFront", "FlatFront")
BACK_STYLES: tuple[str, ...] = ("ElevonBack", "FlatBack")
CORNER_STYLES: tuple[str, ...] = ("SquareCorner", "FlushBlend")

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
    (+2.9752, 0.3051),  # 10: Inner edge of stock flush black skirt (d_le = 0.7850 m)
    (+3.1199, 0.2994),  # 11: RCC leading-edge collar seam (d_le = 0.6403 m)
    (+3.3539, 0.2468),  # 12: RCC curve 1
    (+3.5448, 0.1951),  # 13: RCC curve 2
    (+3.6497, 0.1456),  # 14: RCC curve 3
    (+3.7043, 0.0971),  # 15: RCC curve 4
    (+3.7440, 0.0485),  # 16: RCC curve 5
    (+3.7602, 0.0000),  # 17: LE nose
)

# Centered 3.75 m Big-S airfoil profile (Y in [-1.875, +1.875], exact 0.648 m Big-S thickness,
# matching 0.440 m rounded TE for Big-S Elevon compatibility and rounded RCC LE + black skirt).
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
    (+1.2250, 0.3074),  # 10: Inner edge of stock flush black skirt (d_le = 0.6500 m)
    (+1.3400, 0.2994),  # 11: RCC leading-edge collar seam (d_le = 0.5350 m)
    (+1.5350, 0.2468),  # 12: RCC curve 1
    (+1.6900, 0.1951),  # 13: RCC curve 2
    (+1.7800, 0.1456),  # 14: RCC curve 3
    (+1.8280, 0.0971),  # 15: RCC curve 4
    (+1.8610, 0.0485),  # 16: RCC curve 5
    (+1.8750, 0.0000),  # 17: LE nose
)

# Profile vertex indices delimiting material/UV zones on (CurvedFront, ElevonBack)
IDX_TE_TIP: int = 0
IDX_TE_SHOULDER: int = 4   # Indices 0..4 = Trailing Edge trim/cove
IDX_CREST_AFT: int = 7     # First full-thickness (0.324 m) crest station
IDX_CREST_FWD: int = 8     # Forward full-thickness (0.324 m) crest station
IDX_SKIRT_EDGE: int = 10   # Indices 4..10 = Main TPS Wing Skin; 10..11 = Stock flush black skirt
IDX_RCC_COLLAR: int = 11   # Indices 11..17 = Segmented grey RCC nose
IDX_LE_NOSE: int = 17      # LE nose tip

# Exact normalized stock Big-S leading-edge thickness curve `(d_inward_m, g(d))`:
#   g(0.0000) = 0.0000
#   g(0.6403) = 0.9241  (exact grey RCC / black skirt seam, idx 6)
#   g(0.7850) = 0.9417  (exact stock flush black skirt / white skin seam, idx 7)
#   g(1.3301) = 1.0000  (exact full crest, idx 9)
LE_BLEND_CURVE: tuple[tuple[float, float], ...] = tuple(
    (3.7602 - y, z / HALF_THICKNESS_M) for y, z in reversed(STOCK_BIGS_6M_UPPER_PROFILE[IDX_CREST_FWD:])
)
LE_BLEND_RCC_IDX: int = 6                         # Index in LE_BLEND_CURVE where d = 0.6403 m
LE_BLEND_SKIRT_IDX: int = 7                       # Index in LE_BLEND_CURVE where d = 0.7850 m
LE_BLEND_RCC_WIDTH_M: float = 3.7602 - 3.1199     # 0.6403 m (segmented grey RCC width)
LE_BLEND_SKIRT_WIDTH_M: float = 3.7602 - 2.9752   # 0.7850 m (grey RCC + 14.47 cm stock flush black skirt)
LE_BLEND_FULL_WIDTH_M: float = 3.7602 - 2.4301    # 1.3301 m (full crest transition)
# Exact arc-length fraction of the 14.47 cm stock black skirt inside the 0.7850 m total dark LE band
SKIRT_UV_SPLIT: float = 0.160

# Forbidden developer/code jargon substrings in any player-facing `.cfg` UI string
FORBIDDEN_CFG_UI_TERMS: tuple[str, ...] = (
    "oops",
    "shuttlewings",
    "derived",
    "matched 1:1",
    "1:1",
    "b9",
    "save-compatible",
    "save-compat",
    "legacy",
    "uv",
    "0.648",
    "0.440",
    "0.44 m",
    "18 mm",
    "pixel",
    "mesh",
    "porkjet",
    "wingshuttledelta",
    "flatle",
    "flatslab",
    "curvedle",
    "flushte",
    "curvedte",
    "stockcurved",
    ".dds",
    ".mu",
)

_UI_FIELD_RE = re.compile(
    r"^\s*@?(title|description|switcherDescription|descriptionSummary|descriptionDetail|manufacturer)\s*=\s*(.+)$",
    re.MULTILINE,
)


def assert_clean_cfg_ui_strings(cfg_text: str, label: str = "cfg") -> None:
    """Assert zero developer/code jargon in any player-facing UI field of a `.cfg` file."""
    for match in _UI_FIELD_RE.finditer(cfg_text):
        key = match.group(1)
        val = match.group(2).strip()
        low = val.lower()
        for term in FORBIDDEN_CFG_UI_TERMS:
            if term in ("b9", "uv"):
                # Match standalone token (so words like "surface" don't false-positive on "uv")
                if re.search(rf"\b{re.escape(term)}\b", low):
                    raise AssertionError(f"{label}: forbidden term {term!r} in {key} = {val!r}")
            elif term in low:
                raise AssertionError(f"{label}: forbidden term {term!r} in {key} = {val!r}")


@dataclass(frozen=True)
class EdgeProfileSpec:
    """Upper airfoil profile + explicit zone boundaries for one `(Front, Back)` variant."""

    front_style: str
    back_style: str
    upper: tuple[tuple[float, float], ...]
    # Zone index boundaries along `upper` (0 .. len(upper)-1):
    #   [0 .. te_end]        -> te_zone (`te_trim` on ElevonBack, `flat_face` on FlatBack)
    #   [te_end .. skin_end] -> `skin` (main upper & lower deck)
    #   [skin_end .. end]    -> le_zone (`rcc_le` on CurvedFront, `flat_face` on FlatFront)
    te_end: int
    skin_end: int
    te_zone: str
    le_zone: str


def build_connector_profile(
    base_upper: Sequence[tuple[float, float]],
    front_style: str,
    back_style: str,
) -> EdgeProfileSpec:
    """Derive the exact upper `(y, z)` profile and zone boundaries for `(front_style, back_style)`."""
    if front_style not in FRONT_STYLES:
        raise ValueError(f"Unknown front style: {front_style!r} (expected one of {FRONT_STYLES})")
    if back_style not in BACK_STYLES:
        raise ValueError(f"Unknown back style: {back_style!r} (expected one of {BACK_STYLES})")

    y_min = base_upper[0][0]
    y_max = base_upper[-1][0]
    bev = FLAT_EDGE_BEVEL_M
    z_top = HALF_THICKNESS_M
    z_bev = z_top - bev

    if front_style == "CurvedFront" and back_style == "ElevonBack":
        return EdgeProfileSpec(
            front_style=front_style,
            back_style=back_style,
            upper=tuple(base_upper),
            te_end=IDX_TE_SHOULDER,
            skin_end=IDX_SKIRT_EDGE,
            te_zone="te_trim",
            le_zone="rcc_le",
        )

    if front_style == "CurvedFront" and back_style == "FlatBack":
        # Squared vertical full-depth rear splice face + flat deck forward to fwd crest + stock curved RCC LE
        y_aft_bev = y_min + bev
        y_fwd_crest = base_upper[IDX_CREST_FWD][0]
        n_deck_segs = 3
        deck_pts = [
            (y_aft_bev + (k / n_deck_segs) * (y_fwd_crest - y_aft_bev), z_top)
            for k in range(n_deck_segs + 1)
        ]
        fwd_pts = list(base_upper[IDX_CREST_FWD + 1 :])
        pts = tuple([(y_min, 0.0), (y_min, z_bev)] + deck_pts + fwd_pts)
        # Index of IDX_SKIRT_EDGE inside pts: 2 + n_deck_segs + (IDX_SKIRT_EDGE - IDX_CREST_FWD)
        skin_end = 2 + n_deck_segs + (IDX_SKIRT_EDGE - IDX_CREST_FWD)
        return EdgeProfileSpec(
            front_style=front_style,
            back_style=back_style,
            upper=pts,
            te_end=2,
            skin_end=skin_end,
            te_zone="flat_face",
            le_zone="rcc_le",
        )

    if front_style == "FlatFront" and back_style == "ElevonBack":
        # Preserve exact aft Big-S taper + rounded TE through IDX_CREST_AFT (7), then hold constant
        # full thickness straight to the front structural chamfer and vertical front splice face.
        aft_pts = list(base_upper[: IDX_CREST_AFT + 1])
        y_crest = aft_pts[-1][0]
        y_fwd_bev = y_max - bev
        y_mid_deck = 0.5 * (y_crest + y_fwd_bev)
        pts = tuple(
            aft_pts
            + [
                (y_mid_deck, z_top),
                (y_fwd_bev, z_top),
                (y_max, z_bev),
                (y_max, 0.0),
            ]
        )
        return EdgeProfileSpec(
            front_style=front_style,
            back_style=back_style,
            upper=pts,
            te_end=IDX_TE_SHOULDER,
            skin_end=len(pts) - 3,
            te_zone="te_trim",
            le_zone="flat_face",
        )

    # FlatFront + FlatBack: constant full thickness across entire chord with vertical front & back splice faces
    y_aft_bev = y_min + bev
    y_fwd_bev = y_max - bev
    n_deck_segs = 5
    deck_pts = [
        (y_aft_bev + (k / n_deck_segs) * (y_fwd_bev - y_aft_bev), z_top)
        for k in range(n_deck_segs + 1)
    ]
    pts = tuple(
        [(y_min, 0.0), (y_min, z_bev)]
        + deck_pts
        + [(y_max, z_bev), (y_max, 0.0)]
    )
    return EdgeProfileSpec(
        front_style=front_style,
        back_style=back_style,
        upper=pts,
        te_end=2,
        skin_end=2 + n_deck_segs,
        te_zone="flat_face",
        le_zone="flat_face",
    )


# Shared 2048x2048 UV atlas layout (non-overlapping rectangular regions in [0, 1]^2)
UV_ATLAS_REGIONS: dict[str, tuple[float, float, float, float]] = {
    # (u_min, v_min, u_max, v_max)
    "rcc_le": (0.015, 0.015, 0.985, 0.175),     # 1987 x 328 px — segmented RCC leading edge
    "te_trim": (0.015, 0.195, 0.985, 0.285),    # 1987 x 184 px — dark trailing-edge trim/cove
    "skin": (0.015, 0.305, 0.725, 0.985),       # 1454 x 1393 px — main upper/lower TPS skin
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
    uv_span_frac: float
    uv_chord_frac: float
    tags: str

    @property
    def root_name(self) -> str:
        return f"{self.part_id}_Root"

    @property
    def model_name(self) -> str:
        return f"{self.part_id}_Model"

    def collider_name(self, front_style: str, back_style: str, corner_style: str) -> str:
        # Preserve legacy collider names on the 3 SquareCorner combos referenced in existing craft files
        if corner_style == "SquareCorner":
            if front_style == "CurvedFront" and back_style == "ElevonBack":
                return "Collider_CurvedLE"
            if front_style == "FlatFront" and back_style == "ElevonBack":
                return "Collider_FlatLE"
            if front_style == "FlatFront" and back_style == "FlatBack":
                return "Collider_FlatSlab"
        return f"Collider_{front_style}_{back_style}_{corner_style}"

    def connector_profile(self, front_style: str, back_style: str) -> EdgeProfileSpec:
        return build_connector_profile(self.profile_upper, front_style, back_style)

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
        return (
            (self.x_min, self.y_min, -self.half_thickness_m),
            (self.x_max, self.y_max, +self.half_thickness_m),
        )


WING_SPECS: tuple[WingPartSpec, ...] = (
    WingPartSpec(
        part_id="oopsBigSWingSquare",
        title="Big-S Wing Connector Type A (6m)",
        description=(
            "Full-chord 6 m square Big-S wet wing panel built to mate flush with the "
            "Big-S Delta Wing. Carries 600 units of Liquid Fuel inside a reentry-rated "
            "thermal shell with configurable front, back, and corner geometry."
        ),
        span_m=5.95,
        profile_upper=STOCK_BIGS_6M_UPPER_PROFILE,
        deflection_lift_coeff=10.0,
        mass_t=1.00,
        liquid_fuel=600,
        cost=6000,
        entry_cost=48000,
        com_offset=(-2.975, 0.786, 0.0),
        uv_span_frac=1.0,
        uv_chord_frac=1.0,
        tags="bigs big-s aero aircraft connector foil fuel ?lf lift liquid plane shuttle wet wing 6m square",
    ),
    WingPartSpec(
        part_id="oopsBigSWingRect",
        title="Big-S Wing Connector Type B (3x6m)",
        description=(
            "Half-span 3 x 6 m Big-S wet wing root extension sharing the exact chord and "
            "profile of the Big-S Delta Wing. Ideal for widening heavy spaceplane wingboxes "
            "with configurable front, back, and corner geometry."
        ),
        span_m=2.975,
        profile_upper=STOCK_BIGS_6M_UPPER_PROFILE,
        deflection_lift_coeff=5.0,
        mass_t=0.50,
        liquid_fuel=300,
        cost=3000,
        entry_cost=36400,
        com_offset=(-1.4875, 0.786, 0.0),
        uv_span_frac=0.5,
        uv_chord_frac=1.0,
        tags="bigs big-s aero aircraft connector foil fuel ?lf lift liquid plane shuttle wet wing 3x6m rect",
    ),
    WingPartSpec(
        part_id="oopsBigSWingSquare375",
        title="Big-S Wing Connector Type C (3.75m)",
        description=(
            "Compact 3.75 m square Big-S wet wing connector sized for mid-chord spaceplane "
            "layouts. Packs 240 units of Liquid Fuel inside a full-depth reentry-rated wing "
            "section with configurable front, back, and corner edges."
        ),
        span_m=3.75,
        profile_upper=BIGS_375_UPPER_PROFILE,
        deflection_lift_coeff=4.0,
        mass_t=0.40,
        liquid_fuel=240,
        cost=2400,
        entry_cost=28000,
        com_offset=(-1.875, 0.0, 0.0),
        uv_span_frac=4.0 / 6.0,
        uv_chord_frac=4.0 / 6.0,
        tags="bigs big-s aero aircraft connector foil fuel ?lf lift liquid plane shuttle wet wing 375 square",
    ),
    WingPartSpec(
        part_id="oopsBigSWingRect188",
        title="Big-S Wing Connector Type D (1.88x3.75m)",
        description=(
            "Half-span 1.875 x 3.75 m Big-S wet wing fillet and root extender built for "
            "tight fuselage transitions. Bridges large Mk3 fuselages cleanly with full "
            "reentry thermal protection and configurable edges."
        ),
        span_m=1.875,
        profile_upper=BIGS_375_UPPER_PROFILE,
        deflection_lift_coeff=2.0,
        mass_t=0.20,
        liquid_fuel=120,
        cost=1200,
        entry_cost=18000,
        com_offset=(-0.9375, 0.0, 0.0),
        uv_span_frac=2.0 / 6.0,
        uv_chord_frac=4.0 / 6.0,
        tags="bigs big-s aero aircraft connector foil fuel ?lf lift liquid plane shuttle wet wing 188 rect",
    ),
)

WING_SPECS_BY_ID: dict[str, WingPartSpec] = {s.part_id: s for s in WING_SPECS}


# ---------------------------------------------------------------------------
# Pure-Python Profile, FlushBlend Math, Coordinate, and Validation Helpers
# ---------------------------------------------------------------------------


def ksp_to_blender(x: float, y: float, z: float) -> tuple[float, float, float]:
    """Convert KSP Unity `(x_span, y_chord, z_thick)` -> Blender export `(bx, by, bz) = (x, -z, y)`."""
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


def eval_le_blend_norm(d: float) -> float:
    """Exact normalized `[0, 1]` Big-S leading-edge thickness curve `g(d)`.

    Ground truth:
      - `g(0.000 m) = 0.000`
      - `g(0.640 m) = 0.924` (dark matte RCC collar seam)
      - `g(d >= 1.330 m) = 1.000` (full wing deck thickness)
    """
    return _interp_curve_mono(d, LE_BLEND_CURVE)


def eval_base_profile_z(spec: WingPartSpec, front_style: str, back_style: str, y: float) -> float:
    """Evaluate exact upper half-thickness `z_base(y)` on `(front_style, back_style)`."""
    ep = spec.connector_profile(front_style, back_style)
    up = ep.upper
    if y <= up[0][0]:
        return up[0][1]
    if y >= up[-1][0]:
        return up[-1][1]
    for (y0, z0), (y1, z1) in zip(up, up[1:]):
        if y <= y1 + 1e-9:
            if abs(y1 - y0) < 1e-9:
                return max(z0, z1)
            t = max(0.0, min(1.0, (y - y0) / (y1 - y0)))
            return z0 + t * (z1 - z0)
    return up[-1][1]


def eval_flush_blend_z(
    spec: WingPartSpec,
    front_style: str,
    back_style: str,
    x: float,
    y: float,
) -> float:
    """Exact `FlushBlend` half-thickness `z(X, Y) = z_base(Y) * g(d_side + d_front)` on `FlatFront`."""
    z_base = eval_base_profile_z(spec, front_style, back_style, y)
    if front_style != "FlatFront":
        return z_base
    # On FlatFront, the vertical front splice face has bevel at y_max; inside FlushBlend corner
    # d_front = y_max - y, d_side = x - (-span_m), and z_base is constant HALF_THICKNESS_M across the corner.
    d_side = max(0.0, x - spec.x_min)
    d_front = max(0.0, spec.y_max - y)
    if d_side + d_front < LE_BLEND_FULL_WIDTH_M:
        # Use un-beveled deck height HALF_THICKNESS_M inside the corner so the front & side curves meet z_base smoothly
        z_deck = HALF_THICKNESS_M if y >= spec.profile_upper[IDX_CREST_AFT][0] else z_base
        return z_deck * eval_le_blend_norm(d_side + d_front)
    return z_base


def flush_blend_zone(d_side: float, d_front: float) -> str:
    """Return UV zone (`rcc_le` for `d_side + d_front <= 0.7850 m` [RCC + stock black skirt], `skin` beyond)."""
    return "rcc_le" if (d_side + d_front) <= LE_BLEND_SKIRT_WIDTH_M + 1e-4 else "skin"


def collider_profile_upper(
    upper: Sequence[tuple[float, float]],
    front_style: str,
    back_style: str,
) -> list[tuple[float, float]]:
    """Return a clean convex upper profile subset for the low-poly convex MeshCollider."""
    y_min = upper[0][0]
    y_max = upper[-1][0]
    if front_style == "CurvedFront" and back_style == "ElevonBack":
        return [upper[i] for i in (0, 4, 6, 7, 8, IDX_RCC_COLLAR, IDX_LE_NOSE)]
    if front_style == "CurvedFront" and back_style == "FlatBack":
        return [(y_min, 0.0), (y_min, HALF_THICKNESS_M), upper[5], upper[8], upper[-1]]
    if front_style == "FlatFront" and back_style == "ElevonBack":
        return [upper[0], upper[4], upper[6], upper[7], (y_max, HALF_THICKNESS_M), (y_max, 0.0)]
    return [(y_min, 0.0), (y_min, HALF_THICKNESS_M), (y_max, HALF_THICKNESS_M), (y_max, 0.0)]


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
    front_style: str = "CurvedFront",
    back_style: str = "ElevonBack",
    corner_style: str = "SquareCorner",
) -> list[tuple[float, float, float]]:
    """Return all KSP-space `(x, y, z)` vertices of the strictly convex wing collider."""
    ep = spec.connector_profile(front_style, back_style)
    col_up = collider_profile_upper(ep.upper, front_style, back_style)

    if corner_style == "SquareCorner" or front_style == "CurvedFront":
        loop = full_closed_profile(col_up)
        verts: list[tuple[float, float, float]] = []
        for x in (spec.x_min, 0.02):
            for y, z in loop:
                verts.append((x, y, z))
        return verts

    # FlatFront + FlushBlend: strictly convex hull with outer-front corner beveled down along g(d_side + d_front)
    verts_fb: list[tuple[float, float, float]] = []
    # Root station at x = 0.02 (full profile)
    for y, z in full_closed_profile(col_up):
        verts_fb.append((0.02, y, z))

    # Aft points along outer side x = x_min (y < y_max - LE_BLEND_FULL_WIDTH_M)
    y_cut = spec.y_max - LE_BLEND_FULL_WIDTH_M
    for y, z in full_closed_profile(col_up):
        if y <= y_cut + 1e-4:
            verts_fb.append((spec.x_min, y, z))

    # Curved corner vertices along outer side (d_side=0) and front face (d_front=0) at key LE_BLEND_CURVE stations
    verts_fb.append((spec.x_min, spec.y_max, 0.0))  # Corner nose apex
    for k_idx in (3, LE_BLEND_RCC_IDX, len(LE_BLEND_CURVE) - 1):  # d = 0.1105, 0.6403 (RCC), 1.3301 (full crest)
        dk, gk = LE_BLEND_CURVE[k_idx]
        zk = HALF_THICKNESS_M * gk
        for sgn in (+1.0, -1.0):
            verts_fb.append((spec.x_min, spec.y_max - dk, sgn * zk))
            verts_fb.append((spec.x_min + dk, spec.y_max, sgn * zk))
    return verts_fb


def render_part_cfg(spec: WingPartSpec) -> str:
    """Generate the complete KSP `PART { ... }` `.cfg` file for one Big-S Wing Connector."""
    cx, cy, cz = spec.com_offset

    def _fmt(v: float) -> str:
        s = f"{v:.4f}".rstrip("0").rstrip(".")
        return s if "." in s else f"{s}.0"

    com_str = f"{_fmt(cx)}, {_fmt(cy)}, {_fmt(cz)}"
    mass_str = f"{spec.mass_t:.2f}"
    lift_str = f"{spec.deflection_lift_coeff:.1f}"

    return f"""// C7 Aerospace Division - {spec.title}

PART
{{
    name = {spec.part_id}
    module = Part
    author = C7 Aerospace Division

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
    manufacturer = C7 Aerospace Division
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
        moduleID = frontSwitch
        switcherDescription = Front Edge
        affectDragCubes = false

        SUBTYPE
        {{
            name = CurvedFront
            title = Curved Front
            defaultSubtypePriority = 10
            descriptionSummary = Rounded carbon-carbon leading edge
            descriptionDetail = Standard Big-S rounded leading edge clad in reinforced carbon-carbon thermal shielding for exposed forward wing sections.
            transform = Front_CurvedFront
            primaryColor = #c8ccd0
            secondaryColor = #383b40
        }}
        SUBTYPE
        {{
            name = FlatFront
            title = Flat Front
            descriptionSummary = Squared full-depth forward structural splice
            descriptionDetail = Full-depth squared forward bulkhead engineered to mate seamlessly behind another Big-S delta wing or wing connector.
            transform = Front_FlatFront
            primaryColor = #aeb4bc
            secondaryColor = #555c66
        }}
    }}

    MODULE
    {{
        name = ModuleB9PartSwitch
        moduleID = backSwitch
        switcherDescription = Back Edge
        affectDragCubes = false

        SUBTYPE
        {{
            name = ElevonBack
            title = Elevon Back
            defaultSubtypePriority = 10
            descriptionSummary = Tapered Big-S trailing edge for control surfaces
            descriptionDetail = Classic tapered trailing edge profile sized for flush mounting of Big-S elevons along the rear of the wing.
            transform = Back_ElevonBack
            primaryColor = #c8ccd0
            secondaryColor = #2b2e33
        }}
        SUBTYPE
        {{
            name = FlatBack
            title = Flat Back
            descriptionSummary = Squared full-depth aft structural splice
            descriptionDetail = Full-depth squared aft bulkhead built for multi-row wingboxes where additional wing panels attach directly behind.
            transform = Back_FlatBack
            primaryColor = #8a929c
            secondaryColor = #484f58
        }}
    }}

    MODULE
    {{
        name = ModuleB9PartSwitch
        moduleID = cornerSwitch
        switcherDescription = Front Corner
        affectDragCubes = false

        SUBTYPE
        {{
            name = SquareCorner
            title = Square
            defaultSubtypePriority = 10
            descriptionSummary = Full-depth squared outer-front corner
            descriptionDetail = Holds full wing profile out to the outer-front corner for clean rectangular wing layouts and flush side-by-side panels.
            transform = Corner_SquareCorner
            primaryColor = #b8bec6
            secondaryColor = #4c525a
        }}
        SUBTYPE
        {{
            name = FlushBlend
            title = Flush Blend
            descriptionSummary = Tapered leading-edge corner blend for compound deltas
            descriptionDetail = Curves the outer-front corner down with continuous carbon-carbon leading-edge shielding so adjacent swept delta wings blend together smoothly with no protruding corner.
            transform = Corner_FlushBlend
            primaryColor = #d0d4d8
            secondaryColor = #383b40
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
            title = Delta White
            defaultSubtypePriority = 10
            descriptionSummary = Classic off-white paneled thermal finish
            descriptionDetail = C7 Aerospace off-white reentry thermal panels with weathered carbon-carbon leading edges and subtle inspection seams.
            primaryColor = #d8dadc
            secondaryColor = #383b40
            TEXTURE
            {{
                texture = {PARTS_SUBDIR}/{DIFF_STOCK_WHITE_STEM}
                currentTexture = {DIFF_STOCK_WHITE_STEM}
                baseTransform = {spec.model_name}
                shaderProperty = _MainTex
            }}
            TEXTURE
            {{
                texture = {PARTS_SUBDIR}/{NRM_STOCK_STEM}
                currentTexture = {NRM_STOCK_STEM}
                baseTransform = {spec.model_name}
                isNormalMap = true
                shaderProperty = _BumpMap
            }}
        }}
        SUBTYPE
        {{
            name = QuiltedWhite
            title = Quilted White
            descriptionSummary = Square-tiled white thermal blanket finish
            descriptionDetail = Quilted white thermal tiles arranged in a uniform structural grid with weathered carbon-carbon leading edges.
            primaryColor = #d2d5d8
            secondaryColor = #3a3f46
            TEXTURE
            {{
                texture = {PARTS_SUBDIR}/{DIFF_WHITE_STEM}
                currentTexture = {DIFF_STOCK_WHITE_STEM}
                baseTransform = {spec.model_name}
                shaderProperty = _MainTex
            }}
            TEXTURE
            {{
                texture = {PARTS_SUBDIR}/{NRM_STEM}
                currentTexture = {NRM_STOCK_STEM}
                baseTransform = {spec.model_name}
                isNormalMap = true
                shaderProperty = _BumpMap
            }}
        }}
        SUBTYPE
        {{
            name = DarkThermal
            title = Dark Thermal
            descriptionSummary = Full charcoal ceramic thermal tile finish
            descriptionDetail = Staggered dark charcoal ceramic reentry tiles across upper and lower surfaces with weathered dark leading-edge blocks.
            primaryColor = #26292e
            secondaryColor = #4b515a
            TEXTURE
            {{
                texture = {PARTS_SUBDIR}/{DIFF_DARK_STEM}
                currentTexture = {DIFF_STOCK_WHITE_STEM}
                baseTransform = {spec.model_name}
                shaderProperty = _MainTex
            }}
            TEXTURE
            {{
                texture = {PARTS_SUBDIR}/{NRM_STEM}
                currentTexture = {NRM_STOCK_STEM}
                baseTransform = {spec.model_name}
                isNormalMap = true
                shaderProperty = _BumpMap
            }}
        }}
    }}
}}
"""


def validate_cfg_text(spec: WingPartSpec, text: str) -> None:
    """Assert structural, aero, resource, VABOrganizer, zero-jargon, and 4-switch invariants on a `.cfg` string."""
    assert text.count("{") == text.count("}"), f"{spec.part_id}: unbalanced braces"
    assert_clean_cfg_ui_strings(text, label=spec.part_id)
    forbidden_modules = ("moduleID = edgeSwitch", "moduleID = sideSwitch", "Side_Curved", "Side_Flat")
    for bad in forbidden_modules:
        assert bad not in text, f"{spec.part_id}: unexpected removed switch/transform {bad!r}"

    required = (
        f"name = {spec.part_id}",
        f"model = {PARTS_SUBDIR}/{spec.part_id}",
        f"title = {spec.title}",
        "manufacturer = C7 Aerospace Division",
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
        "moduleID = frontSwitch",
        "switcherDescription = Front Edge",
        "name = CurvedFront",
        "title = Curved Front",
        "transform = Front_CurvedFront",
        "name = FlatFront",
        "title = Flat Front",
        "transform = Front_FlatFront",
        "moduleID = backSwitch",
        "switcherDescription = Back Edge",
        "name = ElevonBack",
        "title = Elevon Back",
        "transform = Back_ElevonBack",
        "name = FlatBack",
        "title = Flat Back",
        "transform = Back_FlatBack",
        "moduleID = cornerSwitch",
        "switcherDescription = Front Corner",
        "name = SquareCorner",
        "title = Square",
        "transform = Corner_SquareCorner",
        "name = FlushBlend",
        "title = Flush Blend",
        "transform = Corner_FlushBlend",
        "moduleID = finishSwitch",
        "switcherDescription = Finish",
        "name = ShuttleWhite",
        "title = Delta White",
        "name = QuiltedWhite",
        "title = Quilted White",
        "name = DarkThermal",
        "title = Dark Thermal",
        f"baseTransform = {spec.model_name}",
        f"currentTexture = {DIFF_STOCK_WHITE_STEM}",
        f"texture = {PARTS_SUBDIR}/{DIFF_STOCK_WHITE_STEM}",
        f"texture = {PARTS_SUBDIR}/{DIFF_WHITE_STEM}",
        f"texture = {PARTS_SUBDIR}/{DIFF_DARK_STEM}",
        f"currentTexture = {NRM_STOCK_STEM}",
        f"texture = {PARTS_SUBDIR}/{NRM_STOCK_STEM}",
        f"texture = {PARTS_SUBDIR}/{NRM_STEM}",
        "isNormalMap = true",
        "shaderProperty = _MainTex",
        "shaderProperty = _BumpMap",
    )
    for needle in required:
        assert needle in text, f"{spec.part_id}: missing {needle!r}"
