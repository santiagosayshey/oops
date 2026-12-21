"""Pure-Python parametric geometry, sweep envelopes, colliders, and `.cfg` generator for
Big-S Delta Wings (`oopsBigSDelta6x6` for stock `wingShuttleDelta` Type A, and `oopsBigSDelta3x6` Type B).

All coordinates follow KSP Unity part-local space (matching `oopsBigSWing*` and stock `wingShuttleDelta`):
  - X: span (`-span_m` outboard tip .. `0.0` root seam .. `+0.097` inboard root tuck-in)
  - Y: chord (`y_min` straight trailing edge .. `y_max` root leading-edge corner)
  - Z: symmetric airfoil thickness (`-0.324` .. `+0.324`, `0.648 m` peak)

Orthogonal `ModuleB9PartSwitch` variants (exact same 4 switches on Type A and Type B):
  1. `shapeSwitch` (Shape):
     - `SweptOgive` (*Swept Ogive*): Curved shuttle-style swept leading edge (stock `DeltaWing` on Type A,
                                     exact scaled ogive leading edge on Type B).
     - `StraightDelta` (*Straight Delta*): True straight right-angle delta (`45 deg` on Type A, `63.4 deg` on Type B).
  2. `backEdgeSwitch` (Back Edge):
     - `ElevonBack` (*Elevon Back*): Tapered Big-S trailing edge for elevons.
     - `FlushBack` (*Flush Back*):   Full-depth squared trailing splice face.
  3. `cornerSwitch` (Outer Corner):
     - `FlushCorner` (*Flush Corner*): Full trailing-edge depth to the outer corner (zero wedge gap).
     - `TaperedTip` (*Tapered Tip*):   Aerodynamic tapered outer tip matching `g(d_side)` for seamless
                                       corner mating with `FlushBlend` connectors or exposed wingtips.
  4. `finishSwitch` (Finish):
     - `ShuttleWhite` (*Delta White*, default)
     - `QuiltedWhite` (*Quilted White*)
     - `DarkThermal`  (*Dark Thermal*)
"""

from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Sequence

from mods.OOPS_Parts.wings.geometry import (
    DIFF_DARK_STEM,
    DIFF_STOCK_WHITE_STEM,
    DIFF_WHITE_STEM,
    FLAT_EDGE_BEVEL_M,
    HALF_THICKNESS_M,
    IDX_CREST_AFT,
    IDX_CREST_FWD,
    IDX_LE_NOSE,
    IDX_RCC_COLLAR,
    IDX_SKIRT_EDGE,
    IDX_TE_SHOULDER,
    LE_BLEND_FULL_WIDTH_M,
    LE_BLEND_SKIRT_WIDTH_M,
    NRM_STEM,
    NRM_STOCK_STEM,
    PARTS_SUBDIR,
    ROOT_TUCK_IN_M,
    STOCK_BIGS_6M_UPPER_PROFILE,
    assert_clean_cfg_ui_strings,
    full_closed_profile,
)

DELTA_SHAPE_STYLES: tuple[str, ...] = ("SweptOgive", "StraightDelta")
DELTA_BACK_STYLES: tuple[str, ...] = ("ElevonBack", "FlushBack")
DELTA_CORNER_STYLES: tuple[str, ...] = ("FlushCorner", "TaperedTip")

# Exact normalized planform leading-edge curve `(u_span in [0..1], f_chord in [1..0])`
# extracted from stock `ShuttleDeltaWing.mu` (strictly concave-down / convex planform).
STOCK_OGIVE_PLANFORM_CURVE: tuple[tuple[float, float], ...] = (
    (0.0000, 1.0000),
    (0.1493, 0.8791),
    (0.4538, 0.6324),
    (0.7247, 0.4110),
    (0.8787, 0.2828),
    (0.9119, 0.2478),
    (0.9351, 0.2080),
    (0.9680, 0.1400),
    (0.9900, 0.0750),
    (1.0000, 0.0140),
)


@dataclass(frozen=True)
class DeltaWingPartSpec:
    """Complete engineering, geometry, UV, and `.cfg` spec for one Big-S Delta Wing."""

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
    shapes: tuple[str, ...]        # Shapes exported inside this `.mu`
    hidden_legacy: bool = False    # True on oopsBigSDelta6x6 (integrated into stock wingShuttleDelta)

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
    def sweep_ratio(self) -> float:
        """Chord-to-span sweep ratio (`~1.0` on 45-deg Type A, `~2.0` on 63.4-deg Type B)."""
        return self.chord_m / self.span_m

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
        return 5.95

    @property
    def uv_skin_y0(self) -> float:
        return self.profile_upper[IDX_TE_SHOULDER][0]

    @property
    def uv_skin_y1(self) -> float:
        return self.profile_upper[IDX_SKIRT_EDGE][0]

    @property
    def uv_chord_frac(self) -> float:
        return 1.0

    def y_leading_edge(self, x: float, shape_style: str = "StraightDelta") -> float:
        """Exact leading-edge Y coordinate at span `x in [-span_m, 0]` for `StraightDelta` or `SweptOgive`."""
        u_s = max(0.0, min(1.0, -x / self.span_m))
        if shape_style == "StraightDelta":
            return self.y_min + self.chord_m * (1.0 - u_s)
        if shape_style == "SweptOgive":
            f = _interp_curve(u_s, STOCK_OGIVE_PLANFORM_CURVE)
            return self.y_min + self.chord_m * f
        raise ValueError(f"Unknown delta shape style: {shape_style!r}")

    def local_chord(self, x: float, shape_style: str = "StraightDelta") -> float:
        return max(0.0, self.y_leading_edge(x, shape_style) - self.y_min)

    def expected_bounds_ksp(self) -> tuple[tuple[float, float, float], tuple[float, float, float]]:
        return (
            (-self.span_m, self.y_min, -self.half_thickness_m),
            (self.x_max, self.y_max, +self.half_thickness_m),
        )


DELTA_SPECS: tuple[DeltaWingPartSpec, ...] = (
    DeltaWingPartSpec(
        part_id="oopsBigSDelta6x6",
        title="Big-S Delta Wing Type A",
        description=(
            "Full-chord 6 m swept delta wing clad in reentry-grade thermal protection "
            "with internal fuel tankage and configurable trailing and tip geometry."
        ),
        span_m=5.95,
        profile_upper=STOCK_BIGS_6M_UPPER_PROFILE,
        deflection_lift_coeff=5.0,
        mass_t=0.50,
        liquid_fuel=300,
        cost=3000,
        entry_cost=36400,
        tags="bigs big-s aero aircraft delta foil fuel ?lf lift liquid plane shuttle swept wet wing 6m",
        shapes=("StraightDelta",),
        hidden_legacy=True,
    ),
    DeltaWingPartSpec(
        part_id="oopsBigSDelta3x6",
        title="Big-S Delta Wing Type B",
        description=(
            "High-sweep 3 x 6 m wet delta wing and strake sharing the full root chord of "
            "the Big-S Delta Wing Type A. Features selectable swept ogive or straight delta "
            "planforms, flush or elevon trailing edges, and internal Liquid Fuel storage."
        ),
        span_m=2.975,
        profile_upper=STOCK_BIGS_6M_UPPER_PROFILE,
        deflection_lift_coeff=2.5,
        mass_t=0.25,
        liquid_fuel=150,
        cost=1500,
        entry_cost=24000,
        tags="bigs big-s aero aircraft delta strake foil fuel ?lf lift liquid plane shuttle swept wet wing 3x6m",
        shapes=("SweptOgive", "StraightDelta"),
        hidden_legacy=False,
    ),
)

DELTA_SPECS_BY_ID: dict[str, DeltaWingPartSpec] = {s.part_id: s for s in DELTA_SPECS}


# ---------------------------------------------------------------------------
# Pure-Python Analytical Airfoil Thickness Envelopes & Spanwise Station Loft
# ---------------------------------------------------------------------------


def _interp_curve(d: float, pts: Sequence[tuple[float, float]]) -> float:
    """Piecewise-linear interpolation on monotonic `(dist, val)` pairs, clamped to endpoints."""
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
    return tuple((y_max - y, z / HALF_THICKNESS_M) for y, z in reversed(profile_upper[IDX_CREST_FWD:]))


@dataclass(frozen=True)
class DeltaStation:
    """One spanwise cross-section station of a Big-S delta wing."""

    x: float
    upper: tuple[tuple[float, float], ...]
    te_end: int
    skin_end: int
    te_zone: str
    le_zone: str


def build_delta_station_profile(
    spec: DeltaWingPartSpec,
    x: float,
    chord: float,
    back_style: str,
    *,
    scale_z: float = 1.0,
    flush_corner: bool = False,
) -> DeltaStation:
    """Evaluate the exact convex upper `(y, z)` profile at span `x` with local chord `chord`.

    - `back_style = "ElevonBack"`: swept dark RCC leading edge + rounded Big-S trailing edge.
    - `back_style = "FlushBack"`:  swept dark RCC leading edge + full-depth squared trailing splice face.
    - `flush_corner = True`:  holds full trailing-edge depth (`0.648 m` on `FlushBack`, `0.440 m` on `ElevonBack`)
                              to the outer corner (zero wedge gap against `SquareCorner` connectors).
    - `flush_corner = False`: (`TaperedTip`) follows exact `g(y_le - y)` leading-edge taper with full `0.6403 m`
                              RCC wrap to the corner, mating seamlessly with `FlushBlend` connectors!
    """
    if back_style not in DELTA_BACK_STYLES:
        raise ValueError(f"Unknown delta back style: {back_style!r} (expected one of {DELTA_BACK_STYLES})")

    prof = spec.profile_upper
    y_te = spec.y_min
    y_le = y_te + chord
    te_curve = te_envelope_curve(prof)
    le_curve = le_envelope_curve(prof)

    w_te_root = prof[IDX_TE_SHOULDER][0] - prof[0][0]
    w_te_full = prof[IDX_CREST_AFT][0] - prof[0][0]
    w_le_root = prof[-1][0] - prof[IDX_SKIRT_EDGE][0]   # 0.7850 m = 0.6403 m grey RCC + 0.1447 m stock black skirt
    w_le_full = prof[-1][0] - prof[IDX_CREST_FWD][0]

    t_te = [(prof[k][0] - prof[0][0]) / w_te_root for k in range(0, IDX_TE_SHOULDER + 1)]
    t_skin = [
        (prof[k][0] - prof[IDX_TE_SHOULDER][0]) / (prof[IDX_SKIRT_EDGE][0] - prof[IDX_TE_SHOULDER][0])
        for k in range(IDX_TE_SHOULDER, IDX_SKIRT_EDGE + 1)
    ]
    t_le = [(prof[k][0] - prof[IDX_SKIRT_EDGE][0]) / w_le_root for k in range(IDX_SKIRT_EDGE, len(prof))]

    if back_style == "ElevonBack":
        if flush_corner:
            eps_deck = 0.004 * min(1.0, chord / max(w_te_full + w_le_full, 1e-6))
            sum_w = w_te_full + w_le_full
            if chord >= sum_w + eps_deck:
                pts = [
                    (y_te + (prof[k][0] - y_te), prof[k][1] * scale_z)
                    for k in range(0, IDX_CREST_AFT + 1)
                ] + [
                    (y_le - (spec.y_max - prof[k][0]), prof[k][1] * scale_z)
                    for k in range(IDX_CREST_AFT + 1, len(prof))
                ]
            else:
                s = (chord - eps_deck) / max(sum_w, 1e-6)
                pts = [
                    (y_te + (prof[k][0] - y_te) * s, prof[k][1] * scale_z)
                    for k in range(0, IDX_CREST_AFT + 1)
                ] + [
                    (y_le - (spec.y_max - prof[k][0]) * s, prof[k][1] * scale_z)
                    for k in range(IDX_CREST_AFT + 1, len(prof))
                ]
            return DeltaStation(
                x=x,
                upper=tuple(pts),
                te_end=IDX_TE_SHOULDER,
                skin_end=IDX_SKIRT_EDGE,
                te_zone="te_trim",
                le_zone="rcc_le",
            )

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

        pts = []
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
            skin_end=IDX_SKIRT_EDGE,
            te_zone="te_trim",
            le_zone="rcc_le",
        )

    # FlushBack: swept dark RCC leading edge + squared full-depth rear splice face.
    # Scale the chordwise LE/RCC envelope by `k_sw = spec.sweep_ratio` (`1.0` on 45-deg Type A,
    # `2.0` on 63.4-deg Type B) so along the trailing splice edge (`Y = y_min`), BOTH the 3D thickness
    # `z(d_side) = HALF_THICKNESS * g(d_side)` AND the dark RCC + black skirt collar (`d_side = 0.6403 m`)
    # align to 0.0000 m with any `FlatFront + FlushBlend` Wing Connector behind it!
    k_sw = spec.sweep_ratio
    w_le_flush = w_le_root * k_sw
    w_le_full_flush = w_le_full * k_sw
    bev = min(FLAT_EDGE_BEVEL_M, 0.08 * chord)
    avail = max(chord - bev, 1e-4)
    y_skin_start = y_te + bev

    if flush_corner:
        # Hold full 0.648 m trailing depth all the way to the corner
        w_le = min(w_le_flush, 0.68 * avail)
        y_le_start = y_le - w_le
        le_scale = min(1.0, avail / max(w_le_full_flush, 1e-6))

        def _z_flush(yv: float) -> float:
            return HALF_THICKNESS_M * scale_z * _interp_curve(
                ((y_le - yv) / k_sw) / max(le_scale, 1e-6), le_curve
            )
    else:
        # TaperedTip: exact Big-S leading-edge thickness curve g((y_le - y) / k_sw) + full sweep-matched RCC width
        # so at y_te the rear splice matches Connector `FlushBlend` point-for-point with ZERO break or white sliver!
        w_le = min(w_le_flush, avail)
        y_le_start = y_le - w_le

        def _z_flush(yv: float) -> float:
            return HALF_THICKNESS_M * scale_z * _interp_curve((y_le - yv) / k_sw, le_curve)

    z_aft = _z_flush(y_skin_start)
    z_chamf = max(0.001, z_aft - min(bev, 0.25 * z_aft))

    pts_f: list[tuple[float, float]] = [
        (y_te, 0.0),
        (y_te, z_chamf),
        (y_skin_start, z_aft),
    ]
    n_skin_segs = 4
    if y_le_start <= y_skin_start + 1e-4:
        # Entire station lies inside the 0.6403 m RCC leading-edge band: spread tiny non-degenerate steps
        # inside the RCC nose so zero white skin sliver appears along the B/C seam!
        y_le_start = y_skin_start + 0.004 * avail
        w_le_eff = max(y_le - y_le_start, 1e-4)
        for k in range(1, n_skin_segs + 1):
            yv = y_skin_start + (k / n_skin_segs) * (y_le_start - y_skin_start)
            pts_f.append((yv, _z_flush(yv)))
        for idx_le, f in enumerate(t_le[1:], start=1):
            yv = y_le_start + f * w_le_eff
            zv = 0.0 if idx_le == len(t_le) - 1 else _z_flush(yv)
            pts_f.append((yv, zv))
        return DeltaStation(
            x=x,
            upper=tuple(pts_f),
            te_end=2,
            skin_end=2,
            te_zone="flat_face",
            le_zone="rcc_le",
        )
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


def build_delta_stations(
    spec: DeltaWingPartSpec,
    back_style: str,
    corner_style: str,
    *,
    shape_style: str = "StraightDelta",
) -> list[DeltaStation]:
    """Generate ordered spanwise stations from outboard tip -> root (`X = 0`) -> root tuck-in (`+0.097`)."""
    if corner_style not in DELTA_CORNER_STYLES:
        raise ValueError(f"Unknown delta corner style: {corner_style!r} (expected one of {DELTA_CORNER_STYLES})")
    if shape_style not in DELTA_SHAPE_STYLES:
        raise ValueError(f"Unknown delta shape style: {shape_style!r} (expected one of {DELTA_SHAPE_STYLES})")

    use_flush = corner_style == "FlushCorner"
    stations: list[DeltaStation] = []

    if shape_style == "SweptOgive":
        # Follow exact stock ShuttleDeltaWing ogive planform stations densely around the curved outer wingtip
        u_samples = [1.0000, 0.9900, 0.9680, 0.9351, 0.9119, 0.8787, 0.8000, 0.7247, 0.5900, 0.4538, 0.3000, 0.1493, 0.0000]
        for u_s in u_samples:
            xv = -u_s * spec.span_m
            ch = max(0.048, spec.local_chord(xv, shape_style="SweptOgive"))
            # On TaperedTip + FlushBack, taper the outer curved tip smoothly to match stock wingtip aesthetics
            sz = 1.0
            if not use_flush and u_s > 0.90:
                sz = max(0.22, 1.0 - 0.78 * ((u_s - 0.90) / 0.10))
            stations.append(
                build_delta_station_profile(spec, xv, ch, back_style, scale_z=sz, flush_corner=use_flush)
            )
    else:
        # StraightDelta: exact straight hypotenuse all the way to X = -span_m
        x_tip = -spec.span_m
        if use_flush:
            c_cap = 0.056
            x_near = -0.972 * spec.span_m
            c_near = max(c_cap + 0.02, spec.local_chord(x_near, shape_style="StraightDelta"))
            stations.append(
                build_delta_station_profile(spec, x_tip, c_cap, back_style, scale_z=1.0, flush_corner=True)
            )
            stations.append(
                build_delta_station_profile(spec, x_near, c_near, back_style, scale_z=1.0, flush_corner=True)
            )
            fracs = (0.94, 0.88, 0.80)
        else:
            # TaperedTip: exact unscaled g(d_side) convergence right to X=-span_m (matches Connector FlushBlend!)
            c_cap = 0.008
            stations.append(
                build_delta_station_profile(spec, x_tip, c_cap, back_style, scale_z=1.0, flush_corner=False)
            )
            # Sample densely through the 0..1.33 m spanwise RCC + black skirt + crest transition
            # On FlushBack, stock black skirt edge is at spanwise d_side = 0.7850 m for BOTH Type A & B!
            if back_style == "FlushBack":
                u_skirt = max(0.0, min(0.995, 1.0 - LE_BLEND_SKIRT_WIDTH_M / spec.span_m))
                u_crest = max(0.0, min(0.990, 1.0 - LE_BLEND_FULL_WIDTH_M / spec.span_m))
            else:
                u_skirt = max(0.0, min(0.995, 1.0 - LE_BLEND_SKIRT_WIDTH_M / spec.chord_m))
                u_crest = max(0.0, min(0.990, 1.0 - LE_BLEND_FULL_WIDTH_M / spec.chord_m))
            raw_fracs = sorted(
                {0.994, 0.985, 0.970, 0.945, round(u_skirt, 4), 0.860, round(u_crest, 4), 0.720, 0.550},
                reverse=True,
            )
            fracs = tuple(f for f in raw_fracs if 0.05 < f < 0.996)

        for frac in fracs:
            xf = -frac * spec.span_m
            if xf > stations[-1].x + 0.015:
                stations.append(
                    build_delta_station_profile(
                        spec, xf, spec.local_chord(xf, shape_style="StraightDelta"), back_style, flush_corner=use_flush
                    )
                )

        x_start = stations[-1].x
        n_mid = max(5, int(math.ceil(abs(x_start) / 0.95)))
        for k in range(1, n_mid):
            xv = x_start + (k / n_mid) * (0.0 - x_start)
            stations.append(
                build_delta_station_profile(
                    spec, xv, spec.local_chord(xv, shape_style="StraightDelta"), back_style, flush_corner=use_flush
                )
            )
        stations.append(
            build_delta_station_profile(spec, 0.0, spec.chord_m, back_style, flush_corner=use_flush)
        )

    # Tapered root tuck-in at X = +0.097 m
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
    back_style: str,
    corner_style: str,
    *,
    shape_style: str = "StraightDelta",
) -> list[tuple[float, float, float]]:
    """Return all KSP-space `(x, y, z)` vertices of the strictly convex delta wing MeshCollider."""
    x_tip = -spec.span_m
    x_root = 0.02
    use_flush = corner_style == "FlushCorner"

    def _pick_upper(st: DeltaStation) -> list[tuple[float, float]]:
        u = st.upper
        if back_style == "ElevonBack":
            return [u[0], u[4], u[7], u[8], u[IDX_RCC_COLLAR], u[IDX_LE_NOSE]]
        return [u[0], u[2], u[6], u[-1]]

    root_st = build_delta_station_profile(spec, 0.0, spec.chord_m, back_style, flush_corner=use_flush)
    root_loop = full_closed_profile(_pick_upper(root_st))
    verts: list[tuple[float, float, float]] = [(x_root, y, z) for y, z in root_loop]

    if shape_style == "SweptOgive":
        # Sample intermediate curved-tip stations so convex hull hugs the ogive sweep tightly
        for u_s in (0.7247, 0.8787, 0.9680):
            xv = -u_s * spec.span_m
            st_mid = build_delta_station_profile(
                spec, xv, spec.local_chord(xv, shape_style="SweptOgive"), back_style, flush_corner=use_flush
            )
            for y, z in full_closed_profile(_pick_upper(st_mid)):
                verts.append((xv, y, z))

    if use_flush:
        c_cap = 0.056 if shape_style == "StraightDelta" else max(0.056, spec.local_chord(x_tip, shape_style="SweptOgive"))
        tip_st = build_delta_station_profile(spec, x_tip, c_cap, back_style, scale_z=1.0, flush_corner=True)
        verts.extend((x_tip, y, z) for y, z in full_closed_profile(_pick_upper(tip_st)))
    else:
        verts.append((x_tip, spec.y_min, 0.0))
        verts.append((x_tip, spec.y_min + 0.048, 0.0))

    return verts


def render_delta_part_cfg(spec: DeltaWingPartSpec) -> str:
    """Generate the complete KSP `PART { ... }` `.cfg` file for one Big-S Delta Wing."""
    cx, cy, cz = spec.com_offset

    def _fmt(v: float) -> str:
        s = f"{v:.4f}".rstrip("0").rstrip(".")
        return s if "." in s else f"{s}.0"

    com_str = f"{_fmt(cx)}, {_fmt(cy)}, {_fmt(cz)}"
    mass_str = f"{spec.mass_t:.2f}"
    lift_str = f"{spec.deflection_lift_coeff:.1f}"

    if spec.hidden_legacy:
        # Hidden compatibility part for existing SPH crafts referencing oopsBigSDelta6x6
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
    TechHidden = True
    entryCost = {spec.entry_cost}
    cost = {spec.cost}
    category = none
    subcategory = 0
    title = {spec.title}
    manufacturer = C7 Aerospace Division
    description = {spec.description}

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
        switcherDescription = Back Edge
        affectDragCubes = false

        SUBTYPE
        {{
            name = CurvedTE
            title = Elevon Back
            defaultSubtypePriority = 10
            transform = Back_ElevonBack
            primaryColor = #c8ccd0
            secondaryColor = #383b40
        }}
        SUBTYPE
        {{
            name = FlushTE
            title = Flush Back
            transform = Back_FlushBack
            primaryColor = #aeb4bc
            secondaryColor = #555c66
        }}
    }}

    MODULE
    {{
        name = ModuleB9PartSwitch
        moduleID = tipSwitch
        switcherDescription = Outer Corner
        affectDragCubes = false

        SUBTYPE
        {{
            name = FlushCorner
            title = Flush Corner
            defaultSubtypePriority = 10
            transform = Corner_FlushCorner
            primaryColor = #d0d4d8
            secondaryColor = #525964
        }}
        SUBTYPE
        {{
            name = SharpCorner
            title = Tapered Tip
            transform = Corner_TaperedTip
            primaryColor = #c2c8ce
            secondaryColor = #3e444c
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

    # Visible catalog part: Big-S Delta Wing Type B (exact same 4 switches as Type A)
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
        moduleID = shapeSwitch
        switcherDescription = Shape
        affectDragCubes = false

        SUBTYPE
        {{
            name = SweptOgive
            title = Swept Ogive
            defaultSubtypePriority = 10
            descriptionSummary = Curved shuttle-style swept leading edge
            descriptionDetail = Swept ogive leading edge curving cleanly toward the outer wingtip for classic high-speed spaceplane silhouettes.
            transform = Shape_SweptOgive
            primaryColor = #d4d7da
            secondaryColor = #383b40
        }}
        SUBTYPE
        {{
            name = StraightDelta
            title = Straight Delta
            descriptionSummary = Straight high-sweep right-angle delta
            descriptionDetail = Unbroken straight swept leading edge built to align cleanly with forward wing connectors and compound delta layouts.
            transform = Shape_StraightDelta
            primaryColor = #c8ccd0
            secondaryColor = #383b40
        }}
    }}

    MODULE
    {{
        name = ModuleB9PartSwitch
        moduleID = backEdgeSwitch
        switcherDescription = Back Edge
        affectDragCubes = false

        SUBTYPE
        {{
            name = ElevonBack
            title = Elevon Back
            defaultSubtypePriority = 10
            descriptionSummary = Tapered Big-S trailing edge for control surfaces
            descriptionDetail = Standard tapered trailing edge sized for flush mounting of Big-S elevons along the rear of the wing.
            transform = Back_ElevonBack
            primaryColor = #c8ccd0
            secondaryColor = #2b2e33
        }}
        SUBTYPE
        {{
            name = FlushBack
            title = Flush Back
            descriptionSummary = Squared full-depth aft structural splice
            descriptionDetail = Carries full wing depth straight back to a squared trailing splice face for seamless mounting ahead of flat-front wing connectors.
            transform = Back_FlushBack
            primaryColor = #aeb4bc
            secondaryColor = #555c66
        }}
    }}

    MODULE
    {{
        name = ModuleB9PartSwitch
        moduleID = cornerSwitch
        switcherDescription = Outer Corner
        affectDragCubes = false

        SUBTYPE
        {{
            name = FlushCorner
            title = Flush Corner
            defaultSubtypePriority = 10
            descriptionSummary = Full trailing-edge depth out to the corner
            descriptionDetail = Holds full trailing-edge thickness right to the outer corner so wing connectors or elevons mate behind with zero gap.
            transform = Corner_FlushCorner
            primaryColor = #d0d4d8
            secondaryColor = #525964
        }}
        SUBTYPE
        {{
            name = TaperedTip
            title = Tapered Tip
            descriptionSummary = Sleek tapered aerodynamic outer wingtip
            descriptionDetail = Smoothly tapers thickness down to a refined outer wingtip apex for exposed tips or flush-blended compound delta corners.
            transform = Corner_TaperedTip
            primaryColor = #c2c8ce
            secondaryColor = #3e444c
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


def validate_delta_cfg_text(spec: DeltaWingPartSpec, text: str) -> None:
    """Assert structural, aero, resource, zero-jargon, and B9PartSwitch invariants."""
    assert text.count("{") == text.count("}"), f"{spec.part_id}: unbalanced braces"
    assert_clean_cfg_ui_strings(text, label=spec.part_id)
    for bad in ("FlatSlab", "ClippedTip", "Tip_Clipped", "Edge_FlatSlab"):
        assert bad not in text, f"{spec.part_id}: unexpected removed variant {bad!r}"

    required = [
        f"name = {spec.part_id}",
        f"model = {PARTS_SUBDIR}/{spec.part_id}",
        f"title = {spec.title}",
        "manufacturer = C7 Aerospace Division",
        "TechRequired = experimentalAerodynamics",
        "bulkheadProfiles = srf",
        "attachRules = 0,1,0,1,1",
        "node_attach = 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 1",
        "dragModelType = none",
        "maxTemp = 2400",
        "thermalMassModifier = 8.0",
        "heatConductivity = 0.06",
        "emissiveConstant = 0.95",
        "fuelCrossFeed = True",
        f"deflectionLiftCoeff = {spec.deflection_lift_coeff:.1f}",
        f"amount = {spec.liquid_fuel}",
        f"maxAmount = {spec.liquid_fuel}",
        "transform = Back_ElevonBack",
        "transform = Back_FlushBack",
        "transform = Corner_FlushCorner",
        "transform = Corner_TaperedTip",
        "moduleID = finishSwitch",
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
    ]
    if spec.hidden_legacy:
        required.extend(["category = none", "TechHidden = True"])
        assert "organizerSubcategory = wings" not in text, f"{spec.part_id}: hidden part must not be in VABOrganizer"
    else:
        required.extend(
            [
                "category = Aero",
                "organizerSubcategory = wings",
                "moduleID = shapeSwitch",
                "switcherDescription = Shape",
                "name = SweptOgive",
                "title = Swept Ogive",
                "transform = Shape_SweptOgive",
                "name = StraightDelta",
                "title = Straight Delta",
                "transform = Shape_StraightDelta",
                "moduleID = backEdgeSwitch",
                "switcherDescription = Back Edge",
                "name = ElevonBack",
                "title = Elevon Back",
                "name = FlushBack",
                "title = Flush Back",
                "moduleID = cornerSwitch",
                "switcherDescription = Outer Corner",
                "name = FlushCorner",
                "title = Flush Corner",
                "name = TaperedTip",
                "title = Tapered Tip",
            ]
        )
    for needle in required:
        assert needle in text, f"{spec.part_id}: missing {needle!r}"
