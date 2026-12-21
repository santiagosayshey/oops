"""Pure-Python parametric geometry, hinge kinematics, UV layout, and `.cfg` generator for OOPS Straight Big-S Elevons.

All engineering coordinates follow KSP Unity part-local space (matching stock `wingShuttleElevon1` & `wingShuttleElevon2`):
  - X: span (`-span/2 .. +span/2`, symmetrically centered on `X = 0.0`)
  - Y: chord (`y_te` aft trailing edge .. `y_le` forward hinge nose; hinge pivot axis at `Y = 0.0, Z = 0.0`)
  - Z: symmetric airfoil thickness (`-half_thick .. +half_thick`)

Stock `ModuleControlSurface` Hinge Transform Contract (forensically verified from `ShuttleElevonA.mu` & `ShuttleElevonB.mu`):
  - `ModuleControlSurface` rotates `transformName = Elevon` around its **local X axis**.
  - Stock `Elevon` carries Unity local rotation `q_unity_xyzw = (0, -sqrt(0.5), +sqrt(0.5), 0)`,
    which in Blender is `q_blender_wxyz = (0, 0, -sqrt(0.5), +sqrt(0.5))`.
  - Under this rotation, `Elevon`'s local axes map into Unity Part Space as:
        local_X (hinge axis) = (-1,  0,  0)
        local_Y              = ( 0,  0, -1)
        local_Z              = ( 0, -1,  0)
  - Combining `Elevon`'s Blender rotation `R_elev @ (lx, ly, lz) = (-lx, -lz, -ly)` with `io_object_mu`'s
    Blender-to-Unity axis swap `(bx, by, bz) -> (bx, bz, by)` gives the exact coordinate transform:
        `elevon_local_blender(ux, uy, uz) = (-ux, -uy, -uz)`
    so every vertex placed in `Elevon`-local Blender coords exports to exact Unity Part Space `(ux, uy, uz)`
    with 100% identical pitch/roll deflection polarity to stock Big-S Elevon 1 & 2.
"""

from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Sequence

# ---------------------------------------------------------------------------
# Stock Big-S Elevon Ground-Truth Constants (extracted from ShuttleElevonA/B.mu)
# ---------------------------------------------------------------------------

SQRT_HALF: float = math.sqrt(0.5)

# Exact stock `Elevon` transform rotation quaternion matching ShuttleElevonA.mu & ShuttleElevonB.mu.
ELEVON_ROT_QUAT_BLENDER_WXYZ: tuple[float, float, float, float] = (0.0, 0.0, -SQRT_HALF, +SQRT_HALF)
ELEVON_ROT_QUAT_UNITY_XYZW: tuple[float, float, float, float] = (0.0, -SQRT_HALF, +SQRT_HALF, 0.0)

# Exact stock ShuttleElevonB (Big-S Elevon 2, scale=1.2) inboard (big-end) upper half-profile.
# Ordered from Leading Nose (+Y) -> Hinge Crest (Y=0) -> TE Trim Break -> Trailing Edge (-Y).
STOCK_ELEVON2_BIG_BODY_UPPER: tuple[tuple[float, float], ...] = (
    (+0.18635, 0.00000),  # 0: Leading hinge nose tip
    (+0.16709, 0.08416),  # 1: Hinge cylinder arc 1
    (+0.12211, 0.14934),  # 2: Hinge cylinder arc 2
    (+0.06427, 0.17654),  # 3: Hinge cylinder arc 3
    ( 0.00000, 0.19024),  # 4: Hinge crest (full thickness 0.38048 m)
    (-1.58112, 0.07240),  # 5: Main skin aft / dark TE trim break
    (-1.94562, 0.04461),  # 6: Trailing edge upper corner
)

# Exact stock ShuttleElevonB inboard end-cap (25 mm 45-deg perimeter chamfer) upper half-profile.
STOCK_ELEVON2_BIG_CAP_UPPER: tuple[tuple[float, float], ...] = (
    (+0.16161, 0.00000),  # 0: Cap nose
    (+0.14434, 0.07490),  # 1: Cap arc 1
    (+0.10593, 0.13039),  # 2: Cap arc 2
    (+0.05858, 0.15225),  # 3: Cap arc 3
    ( 0.00000, 0.16538),  # 4: Cap crest
    (-1.58576, 0.04733),  # 5: Cap TE trim break
    (-1.95129, 0.01938),  # 6: Cap trailing edge upper corner
)

# Profile indices along upper half-profile
IDX_NOSE: int = 0
IDX_HINGE_CREST: int = 4
IDX_TE_BREAK: int = 5
IDX_TE_EDGE: int = 6

# Exact stock ShuttleElevonB end-cap spanwise bevel & aft corner-clip offsets (m, at profile_scale = 1.0)
STOCK_LARGE_BEVEL_DX: float = 0.02624       # 1.42500 - 1.39876 m (45-deg end-cap bevel depth)
STOCK_LARGE_TE_CLIP_DX: float = 0.05518     # 1.42500 - 1.36982 m (aft trailing-edge corner clip, body)
STOCK_LARGE_TE_CAP_CLIP_DX: float = 0.02930 # 1.42500 - 1.39570 m (aft trailing-edge corner clip, cap)

# Reference stock planform metrics (for exact proportional aero/mass/cost scaling)
STOCK_ELEVON2_SPAN_M: float = 2.92500
STOCK_ELEVON2_BIG_CHORD_M: float = 2.13764
STOCK_ELEVON2_SMALL_CHORD_M: float = 1.45358
STOCK_ELEVON2_AREA_M2: float = STOCK_ELEVON2_SPAN_M * 0.5 * (STOCK_ELEVON2_BIG_CHORD_M + STOCK_ELEVON2_SMALL_CHORD_M)

STOCK_ELEVON1_SPAN_M: float = 1.95000
STOCK_ELEVON1_BIG_CHORD_M: float = 1.42510
STOCK_ELEVON1_SMALL_CHORD_M: float = 0.96905  # Note: stock Elevon 1 outboard tip = 0.969 m chord, 0.170 m thick (scale=0.453)
STOCK_ELEVON1_AREA_M2: float = STOCK_ELEVON1_SPAN_M * 0.5 * (STOCK_ELEVON1_BIG_CHORD_M + STOCK_ELEVON1_SMALL_CHORD_M)

# Shared 1024x1024 UV atlas layout (non-overlapping regions with >= 0.020 [~20 px] bleed margins)
TEX_SIZE: int = 1024
UV_ATLAS_REGIONS: dict[str, tuple[float, float, float, float]] = {
    # (u_min, v_min, u_max, v_max)
    "body": (0.020, 0.020, 0.720, 0.980),     # 717 x 983 px — rectified stock elevon body (hinge + skin + TE)
    "end_cap": (0.760, 0.020, 0.980, 0.980),  # 225 x 983 px — straightened stock dark teardrop end-cap + bevels
}

# Chordwise U landmarks inside `body` (in normalized [0, 1] fraction of body U width [0.020..0.720]).
# Matches exact stock Big-S Elevon proportions: hinge cylinder -> main skin (collar + TPS) -> TE trim -> TE back.
BODY_U_NOSE: float = 0.000
BODY_U_HINGE: float = 0.135
BODY_U_TE_BREAK: float = 0.778
BODY_U_TE_EDGE: float = 0.943
BODY_U_TE_BACK: float = 1.000

DIFF_WHITE_STEM: str = "bigs_elevons_white_DIFF"
DIFF_DARK_STEM: str = "bigs_elevons_dark_DIFF"
PARTS_SUBDIR: str = "OOPS_Parts/Parts/bigs_elevons"


# ---------------------------------------------------------------------------
# Parametric Elevon Part Specification
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class ElevonPartSpec:
    """Complete parametric engineering, geometry, aero, and `.cfg` specification for a straight Big-S Elevon."""

    part_id: str
    title: str
    description: str
    span_m: float
    profile_scale: float  # 1.0 = stock Elevon 2 big end (2.138 m chord, 0.380 m thick); 2/3 = stock Elevon 1 big end (1.425 m, 0.254 m)
    deflection_lift_coeff: float
    mass_t: float
    cost: int
    entry_cost: int
    packed_volume: int
    tags: str

    @property
    def root_name(self) -> str:
        return self.part_id

    @property
    def transform_name(self) -> str:
        return "Elevon"

    @property
    def collider_name(self) -> str:
        return "ElevonCOL"

    @property
    def half_span_m(self) -> float:
        return 0.5 * self.span_m

    @property
    def x_min(self) -> float:
        return -self.half_span_m

    @property
    def x_max(self) -> float:
        return +self.half_span_m

    @property
    def bevel_dx(self) -> float:
        return STOCK_LARGE_BEVEL_DX * self.profile_scale

    @property
    def te_clip_dx(self) -> float:
        return STOCK_LARGE_TE_CLIP_DX * self.profile_scale

    @property
    def te_cap_clip_dx(self) -> float:
        return STOCK_LARGE_TE_CAP_CLIP_DX * self.profile_scale

    @property
    def body_upper(self) -> tuple[tuple[float, float], ...]:
        s = self.profile_scale
        return tuple((y * s, z * s) for y, z in STOCK_ELEVON2_BIG_BODY_UPPER)

    @property
    def cap_upper(self) -> tuple[tuple[float, float], ...]:
        s = self.profile_scale
        return tuple((y * s, z * s) for y, z in STOCK_ELEVON2_BIG_CAP_UPPER)

    @property
    def y_le(self) -> float:
        return self.body_upper[IDX_NOSE][0]

    @property
    def y_te(self) -> float:
        return self.cap_upper[IDX_TE_EDGE][0]

    @property
    def chord_m(self) -> float:
        return self.y_le - self.y_te

    @property
    def half_thickness_m(self) -> float:
        return self.body_upper[IDX_HINGE_CREST][1]

    @property
    def full_thickness_m(self) -> float:
        return 2.0 * self.half_thickness_m

    @property
    def planform_area_m2(self) -> float:
        return self.span_m * self.chord_m

    @property
    def com_offset(self) -> tuple[float, float, float]:
        """Exact geometric area centroid of the symmetric cross-section, centered at X = 0."""
        yc = cross_section_centroid_y(self.body_upper)
        return (0.0, round(yc, 5), 0.0)

    @property
    def expected_bounds_ksp(self) -> tuple[tuple[float, float, float], tuple[float, float, float]]:
        return (
            (self.x_min, self.y_te, -self.half_thickness_m),
            (self.x_max, self.y_le, +self.half_thickness_m),
        )


def cross_section_centroid_y(upper: Sequence[tuple[float, float]]) -> float:
    """Compute the exact Y centroid of the symmetric closed 2D cross-section defined by `upper`."""
    # Upper points go from +Y (nose) -> -Y (TE), z >= 0. Integrate 2 * integral(y * z dy) / 2 * integral(z dy).
    area = 0.0
    moment_y = 0.0
    for (y0, z0), (y1, z1) in zip(upper, upper[1:]):
        # Segment goes from y0 -> y1 with y0 > y1; width dy = y0 - y1 > 0
        dy = y0 - y1
        if dy <= 0.0:
            continue
        seg_area = 0.5 * (z0 + z1) * dy
        # Exact centroid of trapezoid on [y1, y0] with heights z1 at y1 and z0 at y0:
        if z0 + z1 > 1e-12:
            y_bar = y1 + dy * (2.0 * z0 + z1) / (3.0 * (z0 + z1))
        else:
            y_bar = 0.5 * (y0 + y1)
        area += seg_area
        moment_y += seg_area * y_bar
    return moment_y / area if area > 1e-12 else 0.0


# Two straight (constant-chord, zero-taper) Big-S Elevons matching stock Big-S Elevon 2 & 1 cross-sections:
#   - Planform area ratio vs tapered stock = 2.13764 / 1.79561 = 1.19048 (+19.05%) for BOTH sizes!
#   - Stock Big-S Elevon 2: lift=1.16, mass=0.23 t, cost=1300 -> Straight Large: lift=1.38, mass=0.27 t, cost=1550
#   - Stock Big-S Elevon 1: lift=0.77, mass=0.15 t, cost=950  -> Straight Small: lift=0.92, mass=0.18 t, cost=1130
ELEVON_SPECS: tuple[ElevonPartSpec, ...] = (
    ElevonPartSpec(
        part_id="oopsBigSElevonLarge",
        title="Big-S Straight Elevon 2",
        description=(
            "Constant-chord heavy Big-S control surface carrying the full 2.14 m inboard chord and "
            "0.38 m profile of the stock Big-S Elevon 2 straight across its 2.925 m span with zero taper. "
            "Mates flush beside stock Big-S Elevon 2 and Big-S Wing Connectors at full 2400 K thermal rating."
        ),
        span_m=STOCK_ELEVON2_SPAN_M,          # 2.925 m
        profile_scale=1.0,                     # 2.138 m chord, 0.380 m thick (exact stock Elevon 2 big end)
        deflection_lift_coeff=1.38,            # 1.16 * 1.1905
        mass_t=0.27,                           # 0.23 * 1.1905
        cost=1550,                             # 1300 * 1.1905
        entry_cost=19500,
        packed_volume=-1,
        tags="oops bigs big-s aero aileron aircraft control (elev flap plane )rudder shuttle spoil stab straight large",
    ),
    ElevonPartSpec(
        part_id="oopsBigSElevonSmall",
        title="Big-S Straight Elevon 1",
        description=(
            "Constant-chord compact Big-S control surface carrying the full 1.43 m inboard chord and "
            "0.25 m profile of the stock Big-S Elevon 1 straight across its 1.950 m span with zero taper. "
            "Mates flush beside stock Big-S Elevon 1 and the outboard end of Big-S Elevon 2 at full 2400 K rating."
        ),
        span_m=STOCK_ELEVON1_SPAN_M,          # 1.950 m
        profile_scale=2.0 / 3.0,               # 1.425 m chord, 0.254 m thick (exact stock Elevon 1 big end)
        deflection_lift_coeff=0.92,            # 0.77 * 1.1905
        mass_t=0.18,                           # 0.15 * 1.1905
        cost=1130,                             # 950 * 1.1905
        entry_cost=16400,
        packed_volume=950,
        tags="oops bigs big-s aero aileron aircraft control (elev flap plane )rudder shuttle spoil stab straight small",
    ),
)

ELEVON_SPECS_BY_ID: dict[str, ElevonPartSpec] = {s.part_id: s for s in ELEVON_SPECS}


# ---------------------------------------------------------------------------
# Coordinate Transform, Cross-Section, Collider, and Validation Helpers
# ---------------------------------------------------------------------------


def quat_rotate_vec_wxyz(
    q_wxyz: tuple[float, float, float, float],
    v: tuple[float, float, float],
) -> tuple[float, float, float]:
    """Rotate 3D vector `v` by unit quaternion `(w, x, y, z)`."""
    w, qx, qy, qz = q_wxyz
    vx, vy, vz = v
    tx = 2.0 * (qy * vz - qz * vy)
    ty = 2.0 * (qz * vx - qx * vz)
    tz = 2.0 * (qx * vy - qy * vx)
    return (
        vx + w * tx + (qy * tz - qz * ty),
        vy + w * ty + (qz * tx - qx * tz),
        vz + w * tz + (qx * ty - qy * tx),
    )


def part_unity_to_elevon_local_blender(ux: float, uy: float, uz: float) -> tuple[float, float, float]:
    """Map KSP Unity Part Space `(ux, uy, uz)` -> `Elevon`-local Blender coordinates `(lx, ly, lz)`.

    With `Elevon.rotation_quaternion = (0, 0, -sqrt(0.5), +sqrt(0.5))`:
      1. `Elevon` rotation maps `(lx, ly, lz) -> root_blender (-lx, -lz, -ly) = (ux, uz, uy)`.
      2. `io_object_mu` exports root_blender `(bx, by, bz) -> Unity (bx, bz, by) = (ux, uy, uz)`.
    """
    return (-ux, -uy, -uz)


def elevon_local_blender_to_part_unity(lx: float, ly: float, lz: float) -> tuple[float, float, float]:
    """Exact forward transform from `Elevon`-local Blender coords -> KSP Unity Part Space."""
    bx, by, bz = quat_rotate_vec_wxyz(ELEVON_ROT_QUAT_BLENDER_WXYZ, (lx, ly, lz))
    return (bx, bz, by)


def full_closed_loop(upper: Sequence[tuple[float, float]]) -> list[tuple[float, float]]:
    """Build closed 13-vertex 2D `(y, z)` cross-section loop: nose -> upper -> TE_up -> TE_lo -> lower.

    Note: unlike a sharp-TE airfoil, stock Big-S Elevons have a blunt trailing edge (`z > 0` at `IDX_TE_EDGE`),
    so `upper[-1]` mirrors to `(y_te, -z_te)` on the lower side while `upper[0]` (`z = 0`) is shared.
    """
    pts: list[tuple[float, float]] = list(upper)
    for y, z in reversed(upper[1:]):
        pts.append((y, -z))
    return pts


def is_upper_profile_convex(upper: Sequence[tuple[float, float]], eps: float = 1e-4) -> bool:
    """Verify strictly decreasing Y (LE -> TE) and convex upper boundary (closed mirror loop is 100% convex)."""
    if len(upper) < 3:
        return False
    if abs(upper[0][1]) > 1e-6:
        return False
    for (y0, z0), (y1, z1) in zip(upper, upper[1:]):
        if y1 >= y0 - 1e-6:
            return False
        if z0 < -1e-6 or z1 < -1e-6:
            return False
    # Moving LE -> TE (y decreasing), tangent turns strictly counter-clockwise (cross(v1, v2) >= -eps):
    for (y0, z0), (y1, z1), (y2, z2) in zip(upper, upper[1:], upper[2:]):
        dy1, dz1 = y1 - y0, z1 - z0
        dy2, dz2 = y2 - y1, z2 - z1
        cross = dy1 * dz2 - dz1 * dy2
        if cross < -eps * (math.hypot(dy1, dz1) * math.hypot(dy2, dz2) + 1.0):
            return False
    return True


def body_profile_u_coords(upper: Sequence[tuple[float, float]]) -> list[float]:
    """Return normalized [0, 1] chordwise U parameters inside `body` for each vertex of `upper` (0..IDX_TE_EDGE)."""
    # Hinge arc (0..IDX_HINGE_CREST) mapped by cumulative arc length onto [BODY_U_NOSE .. BODY_U_HINGE]
    sub = upper[: IDX_HINGE_CREST + 1]
    cum = [0.0]
    for a, b in zip(sub, sub[1:]):
        cum.append(cum[-1] + math.hypot(b[0] - a[0], b[1] - a[1]))
    total = cum[-1] if cum[-1] > 1e-9 else 1.0
    u_coords = [BODY_U_NOSE + (d / total) * (BODY_U_HINGE - BODY_U_NOSE) for d in cum]
    # Main skin aft break and trailing edge
    u_coords.append(BODY_U_TE_BREAK)
    u_coords.append(BODY_U_TE_EDGE)
    return u_coords


def uv_regions_overlap() -> list[tuple[str, str]]:
    """Return any overlapping `(name_a, name_b)` pairs in `UV_ATLAS_REGIONS`."""
    items = list(UV_ATLAS_REGIONS.items())
    overlaps: list[tuple[str, str]] = []
    for i, (na, (ua0, va0, ua1, va1)) in enumerate(items):
        for nb, (ub0, vb0, ub1, vb1) in items[i + 1 :]:
            if ua0 < ub1 and ub0 < ua1 and va0 < vb1 and vb0 < va1:
                overlaps.append((na, nb))
    return overlaps


def collider_profile_upper(spec: ElevonPartSpec) -> list[tuple[float, float]]:
    """Return the exact low-poly convex upper collider profile (hinge crest -> TE break -> TE edge).

    Matches stock `ElevonCOL`: omits the forward hinge cylinder (`Y > 0`) so the collider never clips
    the parent wing's trailing edge during +/-25 deg control deflection.
    """
    up = spec.body_upper
    return [up[IDX_HINGE_CREST], up[IDX_TE_BREAK], up[IDX_TE_EDGE]]


def collider_vertices_ksp(spec: ElevonPartSpec) -> list[tuple[float, float, float]]:
    """Return all KSP Unity part-space `(x, y, z)` vertices of the convex `ElevonCOL` prism."""
    up = collider_profile_upper(spec)
    # Closed 6-vertex loop: crest+, te_break+, te_edge+, te_edge-, te_break-, crest-
    loop = list(up) + [(y, -z) for y, z in reversed(up)]
    x_body = spec.half_span_m - spec.bevel_dx
    x_te = spec.half_span_m - spec.te_clip_dx
    verts: list[tuple[float, float, float]] = []
    for sign in (-1.0, +1.0):
        for idx, (y, z) in enumerate(loop):
            is_te = idx in (2, 3)
            x = sign * (x_te if is_te else x_body)
            verts.append((x, y, z))
    return verts


def render_part_cfg(spec: ElevonPartSpec) -> str:
    """Generate the complete KSP `PART { ... }` `.cfg` file for one Straight Big-S Elevon."""
    cx, cy, cz = spec.com_offset

    def _fmt(v: float) -> str:
        s = f"{v:.5f}".rstrip("0").rstrip(".")
        return s if "." in s else f"{s}.0"

    com_str = f"{_fmt(cx)}, {_fmt(cy)}, {_fmt(cz)}"
    cargo_block = (
        f"""    MODULE
    {{
        name = ModuleCargoPart
        stackableQuantity = 1
        packedVolume = {spec.packed_volume}
    }}"""
        if spec.packed_volume < 0
        else f"""    MODULE
    {{
        name = ModuleCargoPart
        packedVolume = {spec.packed_volume}
    }}"""
    )

    return f"""// OOPS Aerospace - {spec.title}
// Straight (constant-chord, zero-taper) Big-S control surface matching stock Big-S Elevon geometry, hinge polarity, thermal rating, and aero scaling.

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

    node_attach = 0.0, 0.0, 0.0, 1.0, 0.0, 0.0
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

    mass = {spec.mass_t:.2f}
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
        organizerSubcategory = controlSurfaces
    }}

    MODULE
    {{
        name = ModuleControlSurface
        useInternalDragModel = True
        dragCoeff = 0.5
        deflectionLiftCoeff = {spec.deflection_lift_coeff:.2f}
        ctrlSurfaceRange = 25
        ctrlSurfaceArea = 1
        actuatorSpeed = 40
        transformName = {spec.transform_name}
    }}

{cargo_block}

    MODULE
    {{
        name = ModuleB9PartSwitch
        moduleID = finishSwitch
        switcherDescription = Finish
        affectDragCubes = false

        SUBTYPE
        {{
            name = ShuttleWhite
            title = Shuttle White
            defaultSubtypePriority = 10
            descriptionSummary = Stock Big-S off-white TPS with charcoal hinge & trailing edge
            descriptionDetail = Stock C7 Aerospace off-white reentry thermal skin with segmented dark charcoal hinge collar and trailing-edge trim, matched to stock Big-S Elevon 1 & 2.
            primaryColor = #d2d5d8
            secondaryColor = #2b2e33
            TEXTURE
            {{
                texture = {PARTS_SUBDIR}/{DIFF_WHITE_STEM}
                currentTexture = {DIFF_WHITE_STEM}
                baseTransform = {spec.transform_name}
                shaderProperty = _MainTex
            }}
        }}
        SUBTYPE
        {{
            name = DarkThermal
            title = Dark Thermal
            descriptionSummary = Full charcoal HRSI shuttle thermal tile finish
            descriptionDetail = Staggered dark charcoal HRSI ceramic thermal tiles across upper and lower control surfaces with gunmetal hinge collar and trailing-edge blocks, matched to Dark Thermal Big-S wings and elevons.
            primaryColor = #26292e
            secondaryColor = #4b515a
            TEXTURE
            {{
                texture = {PARTS_SUBDIR}/{DIFF_DARK_STEM}
                currentTexture = {DIFF_WHITE_STEM}
                baseTransform = {spec.transform_name}
                shaderProperty = _MainTex
            }}
        }}
    }}
}}
"""


def validate_cfg_text(spec: ElevonPartSpec, text: str) -> None:
    """Assert structural, aero, VABOrganizer, ModuleControlSurface, and B9PartSwitch invariants."""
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
        "node_attach = 0.0, 0.0, 0.0, 1.0, 0.0, 0.0",
        "dragModelType = none",
        "maxTemp = 2400",
        "thermalMassModifier = 8.0",
        "heatConductivity = 0.06",
        "emissiveConstant = 0.95",
        "crashTolerance = 15",
        "fuelCrossFeed = True",
        "organizerSubcategory = controlSurfaces",
        "name = ModuleControlSurface",
        "useInternalDragModel = True",
        "dragCoeff = 0.5",
        f"deflectionLiftCoeff = {spec.deflection_lift_coeff:.2f}",
        "ctrlSurfaceRange = 25",
        "ctrlSurfaceArea = 1",
        "actuatorSpeed = 40",
        f"transformName = {spec.transform_name}",
        "moduleID = finishSwitch",
        "switcherDescription = Finish",
        "affectDragCubes = false",
        "name = ShuttleWhite",
        "name = DarkThermal",
        f"baseTransform = {spec.transform_name}",
        f"currentTexture = {DIFF_WHITE_STEM}",
        f"texture = {PARTS_SUBDIR}/{DIFF_WHITE_STEM}",
        f"texture = {PARTS_SUBDIR}/{DIFF_DARK_STEM}",
        "shaderProperty = _MainTex",
    )
    for needle in required:
        assert needle in text, f"{spec.part_id}: missing {needle!r}"
