"""Pure-Python parametric geometry, sweep envelopes, colliders, and `.cfg` generator for
OOPS Aerospace Flush-Edge Right-Angle Big-S Delta Wings.

All coordinates follow KSP Unity part-local space (matching `oopsBigSWing*` and stock `wingShuttleDelta`):
  - X: span (`-span_m` outboard tip .. `0.0` root seam .. `+0.097` inboard root tuck-in)
  - Y: chord (`y_min` straight trailing edge .. `y_max` root leading-edge corner)
  - Z: symmetric airfoil thickness (`-0.324` .. `+0.324`, `0.648 m` peak)

Orthogonal `ModuleB9PartSwitch` variants:
  1. `edgeSwitch` (Edge Style):
     - `CurvedTE`: Swept dark RCC leading edge + tapered Big-S rounded trailing edge (mates flush
                   spanwise with `CurvedLE`/`FlatLE` connectors and aft with Big-S Elevons).
     - `FlushTE`:  Swept dark RCC leading edge + full-depth `0.648 m` squared-off trailing edge
                   (18 mm chamfer, pure TPS skin to rear edge — tiles flush forward of `FlatLE`/`FlatSlab`).
     - `FlatSlab`: Constant `0.648 m` full-depth structural triangle with 18 mm chamfered vertical faces
                   on both trailing edge and diagonal edge (pure TPS skin edge-to-edge).
  2. `tipSwitch` (Wingtip Geometry):
     - `SharpCorner`: Crisp full diagonal sweep corner reaching `X = -span_m` (no double-angle kink).
     - `ClippedTip`:  Clean streamwise vertical anodized end-rib at `X = -0.88 * span_m` (`12%` tip chord)
                      for wingtip vertical stabilizers / pods while preserving the exact straight sweep angle.
  3. `finishSwitch` (Finish):
     - `ShuttleWhite`: Quilted paneled white AFRSI TPS + tiled normal map.
     - `StockWhite`:   Smooth off-white stock Big-S finish + smooth normal map.
     - `DarkThermal`:  Charcoal HRSI staggered shuttle tiles + tiled normal map.
"""

from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Sequence

from mods.OOPS_Parts.wings.geometry import (
    BIGS_375_UPPER_PROFILE,
    DIFF_DARK_STEM,
    DIFF_SMOOTH_WHITE_STEM,
    DIFF_WHITE_STEM,
    FLAT_EDGE_BEVEL_M,
    HALF_THICKNESS_M,
    IDX_CREST_AFT,
    IDX_RCC_COLLAR,
    IDX_TE_SHOULDER,
    NRM_SMOOTH_STEM,
    NRM_STEM,
    PARTS_SUBDIR,
    ROOT_TUCK_IN_M,
    STOCK_BIGS_6M_UPPER_PROFILE,
    full_closed_profile,
)

DELTA_EDGE_STYLES: tuple[str, ...] = ("CurvedTE", "FlushTE", "FlatSlab")
DELTA_TIP_STYLES: tuple[str, ...] = ("SharpCorner", "ClippedTip")
CLIPPED_TIP_SPAN_FRAC: float = 0.88  # Leaves exact 12% streamwise tip chord at identical sweep angle


@dataclass(frozen=True)
class DeltaWingPartSpec:
    """Complete engineering, geometry, UV, and `.cfg` spec for one Right-Angle Big-S Delta Wing."""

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
    tags: str

    @property
    def root_name(self) -> str:
        return f"{self.part_id}_Root"

    @property
    def model_name(self) -> str:
        return f"{self.part_id}_Model"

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
    def area_m2(self) -> float:
        return 0.5 * self.span_m * self.chord_m

    @property
    def sweep_deg(self) -> float:
        return math.degrees(math.atan2(self.chord_m, self.span_m))

    @property
    def cos_sweep(self) -> float:
        return self.span_m / math.hypot(self.span_m, self.chord_m)

    @property
    def com_offset(self) -> tuple[float, float, float]:
        """Exact right-triangle planform centroid `((0 + 0 - span)/3, (y_min + y_max + y_min)/3, 0)`."""
        return (
            round(-self.span_m / 3.0, 4),
            round((2.0 * self.y_min + self.y_max) / 3.0, 4),
            0.0,
        )

    @property
    def uv_span_ref_m(self) -> float:
        """Physical reference span matching the 6-bay UV atlas scale (5.95 m for 6m grid, 5.625 m for 3.75m grid)."""
        return 5.95 if self.chord_m > 4.5 else 5.625

    @property
    def uv_skin_y0(self) -> float:
        return self.profile_upper[IDX_TE_SHOULDER][0]

    @property
    def uv_skin_y1(self) -> float:
        return self.profile_upper[IDX_RCC_COLLAR][0]

    @property
    def uv_chord_frac(self) -> float:
        return 1.0 if self.chord_m > 4.5 else (4.0 / 6.0)

    def y_hypotenuse(self, x: float) -> float:
        """Exact straight diagonal leading-edge Y coordinate at span `x in [-span_m, 0]`."""
        u_s = max(0.0, min(1.0, -x / self.span_m))
        return self.y_min + self.chord_m * (1.0 - u_s)

    def local_chord(self, x: float) -> float:
        return max(0.0, self.y_hypotenuse(x) - self.y_min)

    def expected_bounds_ksp(self, tip_style: str = "SharpCorner") -> tuple[tuple[float, float, float], tuple[float, float, float]]:
        x_lo = -self.span_m if tip_style == "SharpCorner" else (-CLIPPED_TIP_SPAN_FRAC * self.span_m)
        return (
            (x_lo, self.y_min, -self.half_thickness_m),
            (self.x_max, self.y_max, +self.half_thickness_m),
        )


DELTA_SPECS: tuple[DeltaWingPartSpec, ...] = (
    DeltaWingPartSpec(
        part_id="oopsBigSDelta6x6",
        title="Big-S Right-Angle Delta Wing Type A (6x6m)",
        description=(
            "True 45-degree 6 x 6 m right-angle Big-S wet delta wing with straight root, "
            "trailing, and swept edges engineered to tile flush with Type A/B Big-S Wing "
            "Connectors and Straight Elevons. Features switchable Elevon TE, Flush Fore-Aft TE, "
            "and Flat Slab edges plus Sharp Corner or Clipped Streamwise wingtips."
        ),
        span_m=5.95,
        profile_upper=STOCK_BIGS_6M_UPPER_PROFILE,
        deflection_lift_coeff=5.0,
        mass_t=0.50,
        liquid_fuel=300,
        cost=3000,
        entry_cost=36400,
        tags="oops bigs big-s aero aircraft delta foil fuel ?lf lift liquid plane shuttle swept wet wing 6m right-angle",
    ),
    DeltaWingPartSpec(
        part_id="oopsBigSDelta3x6",
        title="Big-S Right-Angle Delta Wing Type B (3x6m)",
        description=(
            "High-sweep 63-degree 3 x 6 m right-angle Big-S wet delta strake matching the "
            "exact 6 m Big-S root chord and 3 m Type B connector width. Mount forward of "
            "Flat LE / Flat Slab wingboxes for compound double-delta spaceplanes or outboard "
            "for compact swept wingtips."
        ),
        span_m=2.975,
        profile_upper=STOCK_BIGS_6M_UPPER_PROFILE,
        deflection_lift_coeff=2.5,
        mass_t=0.25,
        liquid_fuel=150,
        cost=1500,
        entry_cost=24000,
        tags="oops bigs big-s aero aircraft delta strake foil fuel ?lf lift liquid plane shuttle swept wet wing 3x6m right-angle",
    ),
    DeltaWingPartSpec(
        part_id="oopsBigSDelta375",
        title="Big-S Right-Angle Delta Wing Type C (3.75m)",
        description=(
            "Compact 45-degree 3.75 x 3.75 m right-angle Big-S wet delta wing on the standard "
            "1.875 m spaceplane grid. Tiles flush spanwise and fore-to-aft with Type C/D Big-S "
            "Wing Connectors at full 0.648 m Big-S depth and 2400 K reentry thermal rating."
        ),
        span_m=3.75,
        profile_upper=BIGS_375_UPPER_PROFILE,
        deflection_lift_coeff=2.0,
        mass_t=0.20,
        liquid_fuel=120,
        cost=1200,
        entry_cost=18000,
        tags="oops bigs big-s aero aircraft delta foil fuel ?lf lift liquid plane shuttle swept wet wing 375 right-angle",
    ),
)

DELTA_SPECS_BY_ID: dict[str, DeltaWingPartSpec] = {s.part_id: s for s in DELTA_SPECS}


# ---------------------------------------------------------------------------
# Pure-Python Analytical Airfoil Thickness Envelopes & Spanwise Station Loft
# ---------------------------------------------------------------------------


def _interp_curve(d: float, pts: Sequence[tuple[float, float]]) -> float:
    """Piecewise-linear interpolation on monotonic `(dist, norm_z)` pairs, clamped to `[0, 1]`."""
    if d <= pts[0][0]:
        return pts[0][1]
    if d >= pts[-1][0]:
        return pts[-1][1]
    for (d0, z0), (d1, z1) in zip(pts, pts[1:]):
        if d <= d1:
            t = (d - d0) / max(d1 - d0, 1e-9)
            return z0 + t * (z1 - z0)
    return pts[-1][1]


def te_envelope_curve(profile_upper: Sequence[tuple[float, float]]) -> tuple[tuple[float, float], ...]:
    """Normalized `[0, 1]` aft thickness curve `(dy_from_te, z / HALF_THICKNESS_M)` from TE tip to peak crest."""
    y0 = profile_upper[0][0]
    return tuple((y - y0, z / HALF_THICKNESS_M) for y, z in profile_upper[: IDX_CREST_AFT + 2])


def le_envelope_curve(profile_upper: Sequence[tuple[float, float]]) -> tuple[tuple[float, float], ...]:
    """Normalized `[0, 1]` forward thickness curve `(dy_from_le, z / HALF_THICKNESS_M)` from LE nose to fwd crest."""
    y_max = profile_upper[-1][0]
    # Index 8 is the forward flat-deck crest (z = 0.3240) on both 6 m and 3.75 m Big-S profiles.
    return tuple((y_max - y, z / HALF_THICKNESS_M) for y, z in reversed(profile_upper[8:]))


def eval_te_norm(dy_te: float, profile_upper: Sequence[tuple[float, float]]) -> float:
    return _interp_curve(dy_te, te_envelope_curve(profile_upper))


def eval_le_norm(dy_le: float, profile_upper: Sequence[tuple[float, float]]) -> float:
    return _interp_curve(dy_le, le_envelope_curve(profile_upper))


@dataclass(frozen=True)
class DeltaStation:
    """One spanwise cross-section station of a right-angle delta wing."""

    x: float
    upper: tuple[tuple[float, float], ...]  # `(y, z)` pairs from TE -> upper -> LE
    te_end: int
    skin_end: int
    te_zone: str
    le_zone: str


def build_delta_station_profile(
    spec: DeltaWingPartSpec,
    x: float,
    chord: float,
    edge_style: str,
    *,
    scale_z: float = 1.0,
) -> DeltaStation:
    """Evaluate the exact convex upper `(y, z)` profile at span `x` with local chord `chord`."""
    prof = spec.profile_upper
    y_te = spec.y_min
    y_le = y_te + chord
    te_curve = te_envelope_curve(prof)
    le_curve = le_envelope_curve(prof)

    w_te_root = prof[IDX_TE_SHOULDER][0] - prof[0][0]
    w_le_root = prof[-1][0] - prof[IDX_RCC_COLLAR][0]
    t_te = [(prof[k][0] - prof[0][0]) / w_te_root for k in range(0, IDX_TE_SHOULDER + 1)]
    t_skin = [
        (prof[k][0] - prof[IDX_TE_SHOULDER][0]) / (prof[IDX_RCC_COLLAR][0] - prof[IDX_TE_SHOULDER][0])
        for k in range(IDX_TE_SHOULDER, IDX_RCC_COLLAR + 1)
    ]
    t_le = [(prof[k][0] - prof[IDX_RCC_COLLAR][0]) / w_le_root for k in range(IDX_RCC_COLLAR, len(prof))]

    if edge_style == "CurvedTE":
        w_te = min(w_te_root, 0.28 * chord)
        w_le = min(w_le_root, 0.56 * chord)
        y_te_end = y_te + w_te
        y_le_start = y_le - w_le
        ys: list[float] = []
        for f in t_te:
            ys.append(y_te + f * w_te)
        for f in t_skin[1:]:
            ys.append(y_te_end + f * (y_le_start - y_te_end))
        for f in t_le[1:]:
            ys.append(y_le_start + f * w_le)

        pts: list[tuple[float, float]] = []
        for idx, yv in enumerate(ys):
            if idx == 0 or idx == len(ys) - 1:
                zv = 0.0
            else:
                f_te = _interp_curve(yv - y_te, te_curve)
                f_le = _interp_curve(y_le - yv, le_curve)
                zv = HALF_THICKNESS_M * scale_z * f_te * f_le
            pts.append((yv, zv))

        return DeltaStation(
            x=x,
            upper=tuple(pts),
            te_end=IDX_TE_SHOULDER,
            skin_end=IDX_RCC_COLLAR,
            te_zone="te_trim",
            le_zone="rcc_le",
        )

    if edge_style == "FlushTE":
        bev = min(FLAT_EDGE_BEVEL_M, 0.08 * chord)
        w_le = min(w_le_root, 0.62 * chord)
        y_skin_start = y_te + bev
        y_le_start = y_le - w_le

        def _z_flush(yv: float) -> float:
            return HALF_THICKNESS_M * scale_z * _interp_curve(y_le - yv, le_curve)

        z_aft = _z_flush(y_skin_start)
        z_chamf = max(0.002, z_aft - min(bev, 0.25 * z_aft))

        # 0: TE center, 1: TE upper bevel corner, 2: skin start, 3..5: deck, 6: RCC collar, 7..12: RCC nose
        pts_f: list[tuple[float, float]] = [
            (y_te, 0.0),
            (y_te, z_chamf),
            (y_skin_start, z_aft),
        ]
        n_skin_segs = 4
        for k in range(1, n_skin_segs + 1):
            yv = y_skin_start + (k / n_skin_segs) * (y_le_start - y_skin_start)
            pts_f.append((yv, _z_flush(yv)))
        for idx_le, f in enumerate(t_le[1:], start=1):
            yv = y_le_start + f * w_le
            zv = 0.0 if idx_le == len(t_le) - 1 else _z_flush(yv)
            pts_f.append((yv, zv))

        return DeltaStation(
            x=x,
            upper=tuple(pts_f),
            te_end=2,
            skin_end=2 + n_skin_segs,
            te_zone="flat_face",
            le_zone="rcc_le",
        )

    if edge_style == "FlatSlab":
        bev_te = min(FLAT_EDGE_BEVEL_M, 0.15 * chord)
        bev_le = min(FLAT_EDGE_BEVEL_M / max(spec.cos_sweep, 0.25), 0.15 * chord)
        z_top = HALF_THICKNESS_M * scale_z
        z_bev = max(0.002, z_top - min(FLAT_EDGE_BEVEL_M, 0.25 * z_top))
        y_s0 = y_te + bev_te
        y_s1 = y_le - bev_le
        n_deck_segs = 5
        deck_pts = [
            (y_s0 + (k / n_deck_segs) * (y_s1 - y_s0), z_top)
            for k in range(n_deck_segs + 1)
        ]
        pts_s = tuple([(y_te, 0.0), (y_te, z_bev)] + deck_pts + [(y_le, z_bev), (y_le, 0.0)])
        return DeltaStation(
            x=x,
            upper=pts_s,
            te_end=2,
            skin_end=2 + n_deck_segs,
            te_zone="flat_face",
            le_zone="flat_face",
        )

    raise ValueError(f"Unknown delta edge style: {edge_style!r} (expected one of {DELTA_EDGE_STYLES})")


def build_delta_stations(
    spec: DeltaWingPartSpec,
    edge_style: str,
    tip_style: str,
) -> list[DeltaStation]:
    """Generate ordered spanwise stations from outboard tip -> root (`X = 0`) -> root tuck-in (`+0.097`)."""
    if tip_style not in DELTA_TIP_STYLES:
        raise ValueError(f"Unknown delta tip style: {tip_style!r} (expected one of {DELTA_TIP_STYLES})")

    stations: list[DeltaStation] = []

    if tip_style == "ClippedTip":
        x_tip = -CLIPPED_TIP_SPAN_FRAC * spec.span_m
        x_lip = x_tip + 0.016
        # Include intermediate stations spaced <= 1.0 m so curved sweep thickness & RCC transitions stay crisp
        n_mid = max(4, int(math.ceil(abs(x_tip) / 0.95)))
        xs = [x_tip, x_lip]
        for k in range(1, n_mid):
            xs.append(x_lip + (k / n_mid) * (0.0 - x_lip))
        xs.append(0.0)
        for xv in xs:
            stations.append(build_delta_station_profile(spec, xv, spec.local_chord(xv), edge_style))
    else:
        # SharpCorner: straight hypotenuse runs cleanly to X = -span_m with a subtle 45 mm aerodynamic/bevel tip cap
        x_tip = -spec.span_m
        if edge_style == "FlatSlab":
            c_cap = 0.042
            x_near = x_tip + 0.018
            c_near = max(0.080, spec.local_chord(x_near))
            stations.append(build_delta_station_profile(spec, x_tip, c_cap, edge_style, scale_z=0.944))
            stations.append(build_delta_station_profile(spec, x_near, c_near, edge_style, scale_z=1.0))
        else:
            c_cap = 0.048
            x_near = -0.972 * spec.span_m
            c_near = spec.local_chord(x_near)
            # Let the analytical Big-S airfoil envelope taper z naturally to the tip with zero artificial pinch kink
            stations.append(build_delta_station_profile(spec, x_tip, c_cap, edge_style, scale_z=1.0))
            stations.append(build_delta_station_profile(spec, x_near, c_near, edge_style, scale_z=1.0))

        # Span stations from x_near -> 0.0 (denser near outboard tip for smooth sweep curvature)
        x_shoulder = -0.90 * spec.span_m
        if x_near < x_shoulder - 0.02:
            stations.append(build_delta_station_profile(spec, x_shoulder, spec.local_chord(x_shoulder), edge_style))
            x_start = x_shoulder
        else:
            x_start = x_near
        n_mid = max(5, int(math.ceil(abs(x_start) / 0.95)))
        for k in range(1, n_mid):
            xv = x_start + (k / n_mid) * (0.0 - x_start)
            stations.append(build_delta_station_profile(spec, xv, spec.local_chord(xv), edge_style))
        stations.append(build_delta_station_profile(spec, 0.0, spec.chord_m, edge_style))

    # Tapered root tuck-in at X = +0.097 m (matches oopsBigSWing* and stock ShuttleDeltaWing seamlessly!)
    root_st = stations[-1]
    y_mid = 0.5 * (spec.y_min + spec.y_max)
    tuck_upper = tuple((y_mid + (y - y_mid) * 0.985, z * 0.94) for y, z in root_st.upper)
    stations.append(
        DeltaStation(
            x=ROOT_TUCK_IN_M,
            upper=tuck_upper,
            te_end=root_st.te_end,
            skin_end=root_st.skin_end,
            te_zone=root_st.te_zone,
            le_zone=root_st.le_zone,
        )
    )
    return stations


def delta_collider_vertices_ksp(
    spec: DeltaWingPartSpec,
    edge_style: str,
    tip_style: str,
) -> list[tuple[float, float, float]]:
    """Return all KSP-space `(x, y, z)` vertices of the strictly convex delta wing MeshCollider."""
    x_tip = -spec.span_m if tip_style == "SharpCorner" else (-CLIPPED_TIP_SPAN_FRAC * spec.span_m)
    x_root = 0.02

    def _pick_upper(st: DeltaStation) -> list[tuple[float, float]]:
        u = st.upper
        if edge_style == "CurvedTE":
            return [u[0], u[4], u[7], u[8], u[10], u[16]]
        if edge_style == "FlushTE":
            return [u[0], u[2], u[6], u[-1]]
        # FlatSlab
        return [u[0], (u[0][0], HALF_THICKNESS_M), (u[-1][0], HALF_THICKNESS_M), u[-1]]

    root_st = build_delta_station_profile(spec, 0.0, spec.chord_m, edge_style)
    root_loop = full_closed_profile(_pick_upper(root_st))
    verts: list[tuple[float, float, float]] = [(x_root, y, z) for y, z in root_loop]

    if tip_style == "ClippedTip":
        tip_st = build_delta_station_profile(spec, x_tip, spec.local_chord(x_tip), edge_style)
        tip_loop = full_closed_profile(_pick_upper(tip_st))
        verts.extend((x_tip, y, z) for y, z in tip_loop)
    else:
        # SharpCorner: wedge converges cleanly to tip apex line at X = -span_m
        if edge_style == "FlatSlab":
            c_cap = 0.042
            tip_st = build_delta_station_profile(spec, x_tip, c_cap, edge_style, scale_z=0.944)
            tip_loop = full_closed_profile(_pick_upper(tip_st))
            verts.extend((x_tip, y, z) for y, z in tip_loop)
        else:
            verts.append((x_tip, spec.y_min, 0.0))
            verts.append((x_tip, spec.y_min + 0.048, 0.0))

    return verts


def render_delta_part_cfg(spec: DeltaWingPartSpec) -> str:
    """Generate the complete KSP `PART { ... }` `.cfg` file for one Right-Angle Big-S Delta Wing."""
    cx, cy, cz = spec.com_offset

    def _fmt(v: float) -> str:
        s = f"{v:.4f}".rstrip("0").rstrip(".")
        return s if "." in s else f"{s}.0"

    com_str = f"{_fmt(cx)}, {_fmt(cy)}, {_fmt(cz)}"
    mass_str = f"{spec.mass_t:.2f}"
    lift_str = f"{spec.deflection_lift_coeff:.1f}"

    return f"""// OOPS Aerospace - {spec.title}
// Flush-edge right-angle wet Big-S delta wing matching stock Big-S profile, thermal rating, and aero scaling.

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
            name = CurvedTE
            title = Standard (Elevon TE)
            defaultSubtypePriority = 10
            descriptionSummary = Swept RCC leading edge & elevon-ready Big-S trailing edge
            descriptionDetail = Full swept dark RCC leading edge paired with the standard 0.44 m rounded Big-S trailing edge. Mates flush spanwise with Big-S Wing Connectors and aft with Big-S Straight Elevons.
            transform = Edge_CurvedTE
            primaryColor = #c8ccd0
            secondaryColor = #2b2e33
        }}
        SUBTYPE
        {{
            name = FlushTE
            title = Flush TE (Fore-Aft Tile)
            descriptionSummary = Swept RCC leading edge with squared 0.648 m trailing splice face
            descriptionDetail = Keeps the swept dark RCC leading edge while carrying full 0.648 m structural thickness straight to a chamfered vertical trailing face for seamless fore-to-aft tiling ahead of Flat LE or Flat Slab wing connectors.
            transform = Edge_FlushTE
            primaryColor = #aeb4bc
            secondaryColor = #555c66
        }}
        SUBTYPE
        {{
            name = FlatSlab
            title = Flat Slab (All Flush)
            descriptionSummary = Constant 0.648 m structural triangle with squared edges
            descriptionDetail = Constant 0.648 m structural deck with 18 mm chamfered vertical splice faces on both trailing and diagonal edges, enabling seamless multi-part wingbox decks with zero curved edge breaks.
            transform = Edge_FlatSlab
            primaryColor = #8a929c
            secondaryColor = #484f58
        }}
    }}

    MODULE
    {{
        name = ModuleB9PartSwitch
        moduleID = tipSwitch
        switcherDescription = Wingtip
        affectDragCubes = false

        SUBTYPE
        {{
            name = SharpCorner
            title = Crisp Diagonal Corner
            defaultSubtypePriority = 10
            descriptionSummary = Clean unbroken sweep all the way to the wingtip corner
            descriptionDetail = Straight hypotenuse runs continuously to a crisp right-angle wingtip apex with zero awkward double-angle taper or blunted step.
            transform = Tip_Sharp
            primaryColor = #d0d4d8
            secondaryColor = #4a5058
        }}
        SUBTYPE
        {{
            name = ClippedTip
            title = Clipped Tip Rib
            descriptionSummary = Streamwise vertical tip bulkhead (12% chord) for wingtip fins
            descriptionDetail = Clean streamwise anodized end-rib at 88% span preserving the exact straight sweep angle while providing a flat mounting bulkhead for wingtip vertical stabilizers or thruster pods.
            transform = Tip_Clipped
            primaryColor = #9ea6b0
            secondaryColor = #383d44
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
            descriptionDetail = Reentry-rated quilted white AFRSI thermal skin with panel seams, access hatches, segmented dark charcoal RCC leading-edge tiles, and trailing-edge trim matched to OOPS Big-S Wing Connectors.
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


def validate_delta_cfg_text(spec: DeltaWingPartSpec, text: str) -> None:
    """Assert structural, aero, resource, VABOrganizer, and triple-B9PartSwitch invariants on a delta `.cfg`."""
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
        "transform = Edge_CurvedTE",
        "transform = Edge_FlushTE",
        "transform = Edge_FlatSlab",
        "moduleID = tipSwitch",
        "transform = Tip_Sharp",
        "transform = Tip_Clipped",
        "moduleID = finishSwitch",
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
    )
    for needle in required:
        assert needle in text, f"{spec.part_id}: missing {needle!r}"
