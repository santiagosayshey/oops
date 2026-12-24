"""ALR-50 'Altair' (5.00 m, oops-alr-500) Phase 1 kinematics: single source of truth (pure Python, no bpy).

Leg frame (azimuth 0): x = radial outward, y = tangential, z = up (Blender axes). Units: metres, radians internally.

Blade local frame (origin = aft hinge): s = along the blade, n = outward skin normal, y = tangential.
At fold angle phi:  s_hat = (sin phi, 0, cos phi),  n_hat = (cos phi, 0, -sin phi).
  phi = 0 deg   -> stowed: s_hat = +Z, n_hat = +X (sculpted skin outward, U-trough against the hull)
  phi = 135 deg -> deployed: 45 deg from -Z, trough facing up / tank-ward

Actuator frame local (origin = top hinge): d = down the frame, o = outward.
At open angle alpha:  d_hat = (sin alpha, 0, -cos alpha),  o_hat = (cos alpha, 0, sin alpha).
"""

from __future__ import annotations

from dataclasses import dataclass
import math

Vec2 = tuple[float, float]
Vec3 = tuple[float, float, float]
Table = tuple[Vec2, ...]

# --- Tank -----------------------------------------------------------------------------------------
D_TANK = 5.000
R_TANK = D_TANK / 2.0
H_TANK = 4.930
Z_AFT = -H_TANK / 2.0
Z_TOP = H_TANK / 2.0
SKIRT_H = 1.360
Z_SKIRT_TOP = Z_AFT + SKIRT_H
R_SKIRT_INNER = 2.385  # inner edge of the single aft flange

# --- Recessed engine bay. Heights h are measured up from the engine attach plane (Z_BULKHEAD) --------
Z_BULKHEAD = Z_AFT + 0.076  # engine node plane = bottom face of every gimbal cup
DECK_H = 0.104  # TPS floor
DECK_T = 0.050  # solid bulkhead thickness
DECK_R = 2.155
R_RECESS = 2.170  # recess wall; everything deep stays inside, clear of the hinge bay backs
LEDGE_H = 0.012  # quiet carbon ledge between recess and flange, level all round under the hinge bays
CAP_H = 0.164
Z_SHELL_CAP = Z_BULKHEAD + CAP_H

# --- Aft hinge and its arched recessed bay ----------------------------------------------------------
R_HINGE = 2.400
Z_HINGE = Z_AFT + 0.400
ARCH_SEGS = 9  # odd, so every arch ends in a small flat apex facet instead of a point
BEZEL = 0.016  # 45 deg perimeter bezel around both bays
BAY_HALF_W = 0.520
BAY_Z0 = Z_AFT + 0.100
BAY_SPRING_Z = Z_HINGE + 0.420
BAY_Z1 = Z_HINGE + 0.880
BAY_FOOT_R = 0.080
BAY_BACK_X = 2.200
LUG_Y = (0.160, 0.250)
LUG_R = 0.105
EAR_Y = (0.268, 0.400)
EAR_R = 0.120
HINGE_PIN_R = 0.055

# --- Upper capsule bay + top-hinged frame -----------------------------------------------------------
R_FRAME_HINGE = 2.445
Z_FRAME_HINGE = 1.640
POCKET_HALF_LO = 0.325  # half width at the lower arch spring line
POCKET_HALF_HI = 0.250  # half width at the upper arch spring line
POCKET_Z0 = -1.040
POCKET_SPRING_LO = -0.680
POCKET_SPRING_HI = 1.590
POCKET_Z1 = 1.850
POCKET_BACK_X = 1.985
RIB_H = 0.018
RIB_RISE = 0.150
RIB_Z = (-0.52, 0.18, 0.90)
RIB_T = 0.070
DOOR_GAP = 0.010
COVER_R = R_TANK - 0.001
COVER_T = 0.022
CHEEK_Y = (0.196, 0.222)
CHEEK_PROFILE: Table = (  # (o, d)
    (0.028, -0.045), (-0.200, -0.055), (-0.310, 0.010), (-0.350, 0.150), (-0.350, 1.050),
    (-0.320, 1.500), (-0.255, 1.950), (-0.160, 2.290), (-0.050, 2.490), (0.028, 2.550),
)
PIVOT_R = 0.036
PIVOT_BOSS_Y0 = 0.228
PIVOT_BOSS_O = -0.006  # half-moon boss: flat outboard face, so the swinging door skin clears it
PIVOT_PIN_R = 0.017

# --- Twin-stage pusher (coaxial, axis offset inward of the frame hinge) ---------------------------
AXIS_O = -0.198
BARREL_R, BARREL_BORE = 0.165, 0.143
BARREL_D = (-0.060, 2.280)
BARREL_BORE_D0 = -0.010
GLAND_R = 0.182
SHROUD_R = 0.188
SLEEVE_R, SLEEVE_BORE = 0.130, 0.106
SLEEVE_D = (0.020, 2.330)
SLEEVE_BORE_D0 = 0.050
SLEEVE_COLLAR_R = 0.148
SLEEVE_COLLAR_D0 = 2.290
ROD_R = 0.095
ROD_D = (0.070, 2.400)
PIN_D_RETRACTED = 2.470
EYE_R = 0.085
EYE_HALF_W = 0.070
TRUNNION_R = 0.036
TRUNNION_HALF_L = 0.165

# --- Monolithic blade-beam ------------------------------------------------------------------------
THETA_DEP = math.radians(45.0)
PHI_DEP = math.pi - THETA_DEP
HULL_GAP = 0.024  # clears the 19 mm hoops on live ReStock 5 m tanks above Z_TOP
L_BLADE = 5.550
N_INNER = R_TANK + HULL_GAP - R_HINGE
N_NECK = -0.100
S_BODY0 = 0.320
SOLE_PAD_T = 0.075
SOLE_BEVEL = 0.018
S_SADDLE = 2.950
N_SADDLE = 0.230
CRADLE_Y0 = 0.085
CRADLE_W = 0.088
SLOT_HALF_W = TRUNNION_R + 0.003
S_SECTION_TIP = 5.300  # section whose outline is extruded obliquely into the sole

T_W: Table = (  # half width: recessed neck, wide armoured cover, then a concave sweep to the tip
    (0.36, 0.420), (0.54, 0.462), (0.74, 0.505), (0.92, 0.500), (1.15, 0.466), (1.40, 0.430), (1.65, 0.398),
    (1.90, 0.375), (2.30, 0.356), (3.10, 0.334), (4.00, 0.312), (4.65, 0.288), (L_BLADE, 0.238),
)
T_N_OUT: Table = ((0.32, 0.135), (0.74, 0.665), (1.40, 0.675), (2.30, 0.640), (L_BLADE, 0.490))
T_CONFORMAL: Table = ((0.36, 0.0), (0.54, 1.0))  # 0 = recessed neck, 1 = hull-conformal inner face
T_TROUGH: Table = ((0.92, 0.0), (0.98, 0.150), (2.55, 0.150), (2.60, 0.250), (3.10, 0.250), (3.17, 0.0))
T_RELIEF: Table = ((1.10, 0.0), (1.15, 0.060), (2.55, 0.060), (2.60, 0.0))
T_RELIEF_W: Table = ((0.98, 0.120), (1.10, 0.270), (2.55, 0.150), (2.60, 0.120))
T_SPINE: Table = ((0.92, 0.0), (0.98, 0.026), (3.95, 0.026), (4.02, 0.0))
T_SPINE_W: Table = ((0.92, 0.300), (4.02, 0.165))
SEAMS = (1.65, 3.30, 4.65)
SEAM_HALF, SEAM_DEPTH = 0.007, 0.007
RAIL_W = 0.100
S_PAINT0 = 0.740  # bare charcoal root yoke below, ceramic cover above

# --- Timeline -------------------------------------------------------------------------------------
T_STAGE1 = 0.70
T_STAGE2 = 0.45

# --- Leg layout -----------------------------------------------------------------------------------
LEG_AZIMUTHS = (0, 60, 90, 120, 180, 240, 270, 300)
LEG_SETS: dict[int, tuple[int, ...]] = {
    3: (0, 120, 240),
    4: (0, 90, 180, 270),
    6: (0, 60, 120, 180, 240, 300),
}
DEFAULT_LEG_COUNT = 4

# --- Reference engine heights below the attach plane (operator brief values) -------------------------
ENGINE_HEIGHTS = {"Fuji": 2.90, "Mainsail Full": 2.98, "Porpoise": 3.12, "Ocelot": 3.22, "Orca": 3.29, "Mastodon Full": 3.34,
                  "Allosaur": 3.54, "Lynx": 3.57}
VECTOR_BELL_DEPTH = 1.75
UPPER_TANK_OBSTACLE_R = 2.519  # proudest full-circumference hoop on a live ReStock 5 m tank


def smoothstep(u: float) -> float:
    u = min(1.0, max(0.0, u))
    return u * u * (3.0 - 2.0 * u)


def interp(table: Table, x: float) -> float:
    if x <= table[0][0]:
        return table[0][1]
    for (x0, y0), (x1, y1) in zip(table, table[1:]):
        if x <= x1:
            return y0 + (y1 - y0) * (x - x0) / (x1 - x0)
    return table[-1][1]


# --- Frame transforms -----------------------------------------------------------------------------
def blade_to_leg(s: float, n: float, y: float, phi: float) -> Vec3:
    return (R_HINGE + s * math.sin(phi) + n * math.cos(phi), y, Z_HINGE + s * math.cos(phi) - n * math.sin(phi))


def leg_to_blade(x: float, z: float, phi: float) -> Vec2:
    dx, dz = x - R_HINGE, z - Z_HINGE
    return (dx * math.sin(phi) + dz * math.cos(phi), dx * math.cos(phi) - dz * math.sin(phi))


def frame_to_leg(d: float, o: float, y: float, alpha: float) -> Vec3:
    return (
        R_FRAME_HINGE + d * math.sin(alpha) + o * math.cos(alpha),
        y,
        Z_FRAME_HINGE - d * math.cos(alpha) + o * math.sin(alpha),
    )


def rotate_azimuth(p: Vec3, azimuth_deg: float) -> Vec3:
    a = math.radians(azimuth_deg)
    c, s = math.cos(a), math.sin(a)
    return (p[0] * c - p[1] * s, p[0] * s + p[1] * c, p[2])


def to_unity(p: Vec3) -> Vec3:
    """Blender (X, Y, Z) -> Unity (X, Z, Y)."""
    return (p[0], p[2], p[1])


def quat_to_unity(q: tuple[float, float, float, float]) -> tuple[float, float, float, float]:
    """Blender (w, x, y, z) -> Unity (x, y, z, w); the axis swap flips handedness."""
    w, x, y, z = q
    return (-x, -z, -y, w)


# --- Oblique sole ---------------------------------------------------------------------------------
_SIN, _COS = math.sin(THETA_DEP), math.cos(THETA_DEP)
SOLE_C = L_BLADE * _COS + N_INNER * _SIN  # sole plane in blade frame: s cos(theta) + n sin(theta) = SOLE_C
SOLE_NORMAL_LOCAL: Vec2 = (_COS, _SIN)  # (s, n)
Z_SOLE_DEPLOYED = Z_HINGE - SOLE_C
GROUND_DROP = Z_AFT - Z_SOLE_DEPLOYED
BULKHEAD_DROP = Z_BULKHEAD - Z_SOLE_DEPLOYED


def sole_normal(phi: float) -> Vec3:
    s, n = SOLE_NORMAL_LOCAL
    return (s * math.sin(phi) + n * math.cos(phi), 0.0, s * math.cos(phi) - n * math.sin(phi))


def s_on_plane(n: float, c: float) -> float:
    return (c - n * _SIN) / _COS


# --- Deployed actuator aim ------------------------------------------------------------------------
SADDLE_DEP: Vec3 = blade_to_leg(S_SADDLE, N_SADDLE, 0.0, PHI_DEP)


def _solve_aim() -> Vec2:
    vx, vz = SADDLE_DEP[0] - R_FRAME_HINGE, SADDLE_DEP[2] - Z_FRAME_HINGE
    reach = math.sqrt(vx * vx + vz * vz - AXIS_O * AXIS_O)
    return math.atan2(vx, -vz) + math.atan2(-AXIS_O, reach), reach


ALPHA_DEP, PIN_D_EXTENDED = _solve_aim()
STROKE = PIN_D_EXTENDED - PIN_D_RETRACTED
SLOT_ANGLE = THETA_DEP - ALPHA_DEP  # pusher axis vs blade axis when deployed; the cradle slot is cut along it


@dataclass(frozen=True)
class LegState:
    t: float
    stage: str
    phi: float  # blade fold, 0 = stowed vertical, PHI_DEP = deployed
    alpha: float  # frame opening, 0 = flush
    sleeve_ext: float
    rod_ext: float  # rod travel relative to the frame (sleeve + rod stage)
    pin: Vec3
    saddle: Vec3
    sole_n: Vec3


def stage_name(t: float) -> str:
    if t >= 1.0:
        return "DEPLOYED"
    if t >= T_STAGE1:
        return "STAGE 1  PUSHER RETRACT"
    if t >= T_STAGE2:
        return "STAGE 2  FRAME CLOSE"
    if t > 0.0:
        return "STAGE 3  BLADE FOLD"
    return "STOWED"


def evaluate_state(t: float) -> LegState:
    """t = 1 deployed (rest pose), t = 0 stowed."""
    if not 0.0 <= t <= 1.0:
        raise ValueError(f"t={t} outside [0, 1]")
    ext = STROKE * (1.0 - smoothstep((1.0 - t) / (1.0 - T_STAGE1)))
    alpha = ALPHA_DEP * (1.0 - smoothstep((T_STAGE1 - t) / (T_STAGE1 - T_STAGE2)))
    phi = PHI_DEP * (1.0 - smoothstep((T_STAGE2 - t) / T_STAGE2))
    return LegState(
        t=t,
        stage=stage_name(t),
        phi=phi,
        alpha=alpha,
        sleeve_ext=ext / 2.0,
        rod_ext=ext,
        pin=frame_to_leg(PIN_D_RETRACTED + ext, AXIS_O, 0.0, alpha),
        saddle=blade_to_leg(S_SADDLE, N_SADDLE, 0.0, phi),
        sole_n=sole_normal(phi),
    )


# --- Blade section (shared by the CAD loft and the collision proof) -------------------------------
def n_inner(s: float, y: float) -> float:
    r = R_TANK + HULL_GAP
    k = interp(T_CONFORMAL, s)
    return N_NECK + (math.sqrt(r * r - y * y) - R_HINGE - N_NECK) * k


def blade_half_section(s: float) -> list[Vec2]:
    """10 (y, n) points for y > 0, from the trough centre round to the outer-skin centre."""
    seam = SEAM_DEPTH if any(abs(s - c) < SEAM_HALF * 0.75 for c in SEAMS) else 0.0
    full_w = interp(T_W, s)
    w = full_w - seam
    wt = full_w - RAIL_W
    dep = interp(T_TROUGH, s)
    rel = interp(T_RELIEF, s)
    wr = min(interp(T_RELIEF_W, s), wt - 0.030)
    n_out = interp(T_N_OUT, s) - seam
    ws = interp(T_SPINE_W, s)
    rec = max(0.0, interp(T_SPINE, s) - seam)
    flat = 0.70 * full_w - seam  # outer flat; the bold cheek chamfer spans flat .. w
    side = 0.38 * (n_out - n_inner(s, w))
    return [
        (wr - 0.020, n_inner(s, wr - 0.020) + dep + rel),
        (wr, n_inner(s, wr) + dep),
        (wt, n_inner(s, wt) + dep),
        (wt + 0.014, n_inner(s, wt + 0.014)),
        (w - 0.020, n_inner(s, w - 0.020)),
        (w, n_inner(s, w) + 0.026),
        (w - 0.030, n_out - side),
        (flat, n_out),
        (min(ws + 0.016, flat - 0.012), n_out),
        (min(ws, flat - 0.028), n_out - rec),
    ]


def mirror_loop(half: list[Vec2]) -> list[Vec2]:
    return half + [(-y, n) for y, n in reversed(half)]


def _stations() -> tuple[float, ...]:
    pts = {S_BODY0, S_PAINT0}
    for table in (T_W[:-1], T_CONFORMAL, T_TROUGH, T_RELIEF, T_SPINE):
        pts.update(x for x, _ in table)
    for c in SEAMS:
        pts.update((c - SEAM_HALF, c, c + SEAM_HALF))
    return tuple(sorted(pts))


BLADE_STATIONS = _stations()


def blade_loops() -> list[list[Vec3]]:
    """Closed loops of (n, y, s) = Blender blade-local (x, y, z); the last loop is cut by the oblique plane."""
    loops = [[(n, y, s) for y, n in mirror_loop(blade_half_section(s))] for s in BLADE_STATIONS]
    tip = mirror_loop(blade_half_section(S_SECTION_TIP))
    loops.append([(n, y, s_on_plane(n, SOLE_C - SOLE_PAD_T)) for y, n in tip])
    return loops


def sole_outline() -> list[Vec2]:
    """Pad outline (y, n), convex up to the hull-conformal inner edge."""
    half = blade_half_section(S_SECTION_TIP)
    inner = [(y, n_inner(S_SECTION_TIP, y)) for y in (0.0, 0.110)]
    pos = inner + half[4:8]
    return pos + [(-y, n) for y, n in reversed(pos) if y > 0.0]


def offset_polygon(poly: list[Vec2], inset: float) -> list[Vec2]:
    """Mitred inset (> 0 shrinks) of a simple polygon."""
    area = sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(poly, poly[1:] + poly[:1]))
    sign = 1.0 if area > 0 else -1.0
    out = []
    for i, p in enumerate(poly):
        a, b = poly[i - 1], poly[(i + 1) % len(poly)]
        e0, e1 = (p[0] - a[0], p[1] - a[1]), (b[0] - p[0], b[1] - p[1])
        l0, l1 = math.hypot(*e0), math.hypot(*e1)
        n0, n1 = (-e0[1] / l0 * sign, e0[0] / l0 * sign), (-e1[1] / l1 * sign, e1[0] / l1 * sign)
        k = inset / max(0.25, 1.0 + n0[0] * n1[0] + n0[1] * n1[1])
        out.append((p[0] + (n0[0] + n1[0]) * k, p[1] + (n0[1] + n1[1]) * k))
    return _uncross(poly, out)


def _uncross(poly: list[Vec2], out: list[Vec2]) -> list[Vec2]:
    """An inset wider than a short corner edge flips that edge; pin it to a 2 mm nub where its neighbours meet."""
    n = len(poly)
    fixed = list(out)
    for i in range(n):
        j = (i + 1) % n
        ex, ey = poly[j][0] - poly[i][0], poly[j][1] - poly[i][1]
        if (out[j][0] - out[i][0]) * ex + (out[j][1] - out[i][1]) * ey > 0.0:
            continue
        a, b, c, d = out[i - 1], out[i], out[j], out[(j + 1) % n]
        r, s = (b[0] - a[0], b[1] - a[1]), (d[0] - c[0], d[1] - c[1])
        det = r[0] * s[1] - r[1] * s[0]
        t = ((c[0] - a[0]) * s[1] - (c[1] - a[1]) * s[0]) / det
        x, y, length = a[0] + r[0] * t, a[1] + r[1] * t, math.hypot(ex, ey)
        fixed[i] = (x - 0.001 * ex / length, y - 0.001 * ey / length)
        fixed[j] = (x + 0.001 * ex / length, y + 0.001 * ey / length)
    return fixed


def sole_loop(depth: float, inset: float) -> list[Vec3]:
    """Pad outline on the plane `depth` above the contact face, inset in-plane; returns (n, y, s)."""
    c = SOLE_C - depth
    flat = [(y, (n - c * _SIN) / _COS) for y, n in sole_outline()]
    return [(q * _COS + c * _SIN, y, c * _COS - q * _SIN) for y, q in offset_polygon(flat, inset)]


# --- Curved bay outlines, (y, z) in the leg frame, counter-clockwise and convex ----------------------
def _arch(half_w: float, z_spring: float, rise: float) -> list[Vec2]:
    """Half-ellipse from +half_w to -half_w; rise > 0 arches up, < 0 arches down."""
    return [(half_w * math.cos(math.pi * k / ARCH_SEGS), z_spring + rise * math.sin(math.pi * k / ARCH_SEGS))
            for k in range(ARCH_SEGS + 1)]


def pocket_outline() -> list[Vec2]:
    """Teardrop capsule: full lower arch, sides tapering with the blade, near-circular upper arch."""
    lower = _arch(POCKET_HALF_LO, POCKET_SPRING_LO, POCKET_Z0 - POCKET_SPRING_LO)
    return _arch(POCKET_HALF_HI, POCKET_SPRING_HI, POCKET_Z1 - POCKET_SPRING_HI) + lower[::-1]


def bay_outline() -> list[Vec2]:
    """Arched shoulders above, small rounded feet at the skirt rim."""
    c = BAY_FOOT_R
    foot = [(BAY_HALF_W - c + c * math.cos(a), BAY_Z0 + c + c * math.sin(a))
            for a in (math.radians(d) for d in (-90, -45, 0))]
    return _arch(BAY_HALF_W, BAY_SPRING_Z, BAY_Z1 - BAY_SPRING_Z) + [(-y, z) for y, z in reversed(foot)] + foot


def door_rows() -> list[Vec2]:
    """(d, half width) of the door edge from its top to its bottom, DOOR_GAP inside the pocket outline."""
    edge = offset_polygon(pocket_outline(), DOOR_GAP)
    return sorted((Z_FRAME_HINGE - z, y) for y, z in edge if y > 0.0)


def _half_planes(poly: list[Vec2]) -> tuple[tuple[float, float, float], ...]:
    out = []
    for (ya, za), (yb, zb) in zip(poly, poly[1:] + poly[:1]):
        length = math.hypot(yb - ya, zb - za)
        ny, nz = -(zb - za) / length, (yb - ya) / length
        out.append((ny, nz, -(ya * ny + za * nz)))
    return tuple(out)


_POCKET_PLANES = _half_planes(pocket_outline())
_BAY_PLANES = _half_planes(bay_outline())


def _inside(planes: tuple[tuple[float, float, float], ...], y: float, z: float) -> float:
    """Signed distance to a convex outline, positive inside."""
    return min(ny * y + nz * z + c for ny, nz, c in planes)


def pocket_half(z: float) -> float:
    """Half width of the pocket outline at height z."""
    lo, hi = 0.0, 0.6
    for _ in range(40):
        mid = (lo + hi) / 2
        lo, hi = (mid, hi) if _inside(_POCKET_PLANES, mid, z) > 0.0 else (lo, mid)
    return lo


def rib_x(y: float) -> float:
    """Inner edge of the curved pocket bulkhead ribs: flat at the back, sweeping out to the side walls."""
    return POCKET_BACK_X + RIB_H + RIB_RISE * (y / POCKET_HALF_LO) ** 4


# --- Tank solid (cylinder minus hinge bay minus actuator pocket; bezels ignored, so conservative) ---
def tank_clearance(x: float, y: float, z: float) -> float:
    """Distance from a leg-frame point to the tank solid; <= 0 means contact/penetration."""
    rho = math.hypot(x, y)
    out = max(0.0, rho - R_TANK)
    if out > 0.1:
        return out
    if BAY_Z0 < z < BAY_Z1 and x > BAY_BACK_X:
        edge = _inside(_BAY_PLANES, y, z)
        if edge > 0.0:
            return min(math.hypot(edge, out), x - BAY_BACK_X)
    if POCKET_Z0 < z < POCKET_Z1 and x > POCKET_BACK_X:
        edge = _inside(_POCKET_PLANES, y, z)
        if edge > 0.0:
            slope = 4.0 * RIB_RISE * abs(y) ** 3 / POCKET_HALF_LO**4
            return min(math.hypot(edge, out), (x - rib_x(y)) / math.hypot(1.0, slope))
    below = max(0.0, Z_AFT - z)
    if out == 0.0 and below == 0.0:
        return -min(R_TANK - rho, z - Z_AFT)
    return math.hypot(out, below)


# --- Engine mounts --------------------------------------------------------------------------------
def _ring(count: int, radius: float, start_deg: float) -> list[Vec2]:
    return [
        (radius * math.cos(math.radians(start_deg + 360.0 * k / count)),
         radius * math.sin(math.radians(start_deg + 360.0 * k / count)))
        for k in range(count)
    ]


@dataclass(frozen=True)
class Cup:
    """Single-rim gimbal cup: one bevelled collar around a smooth dark bowl."""

    r: float  # rim outer radius
    bore: float  # where the bowl starts to fall away; the shallow lip outside it passes under the ledge
    segs: int
    arc: int  # segments of the unwrapped, repeated arc


@dataclass(frozen=True)
class MountPattern:
    nodes: tuple[Vec2, ...]
    cup: str | None
    max_od: float  # largest engine/bell diameter the pattern accepts
    fits: tuple[tuple[str, float], ...]  # engines the brief requires, with their diameters
    webs: tuple[float, ...]  # blast-divider azimuths, degrees
    web_r0: float
    node_size: int


CUPS = {"cup4": Cup(0.780, 0.655, 36, 6), "cup5": Cup(0.600, 0.485, 30, 5), "cup7": Cup(0.560, 0.435, 30, 5),
        "cup9": Cup(0.520, 0.375, 24, 4)}
CUP_DEPTH = 0.088
CUP_RIM_T = 0.018
CUP_LIP = 0.0095  # must stay below LEDGE_H, or the ledge shows through the cup
CUP_WALL = 0.020
RIM_W = 0.090
BOWL = (18.0, 36.0, 54.0, 72.0, 81.0, 90.0)  # degrees round the elliptical bowl, axis to lip


def _spokes(count: int, start: float) -> tuple[float, ...]:
    return tuple(start + 360.0 * k / count for k in range(count))


ENGINE_MOUNTS: dict[str, MountPattern] = {
    "1x": MountPattern(((0.0, 0.0),), None, 5.000, (("5 m sustainer", 5.0),), _spokes(4, 0.0), 1.165, 4),
    "4x": MountPattern(tuple(_ring(4, 1.38, 45.0)), "cup4", 1.950, (("Mainsail", 1.84),), _spokes(4, 0.0), 0.455, 2),
    "5x": MountPattern(((0.0, 0.0), *_ring(4, 1.62, 0.0)), "cup5", 1.620, (("Mastodon class", 1.62), ("Walrus", 1.26)),
                       _spokes(4, 45.0), 0.865, 2),
    "7x": MountPattern(((0.0, 0.0), *_ring(6, 1.72, 30.0)), "cup7", 1.690, (("Fuji with ducts", 1.69), ("Vector", 1.214)),
                       _spokes(6, 0.0), 0.865, 2),
    "9x": MountPattern(((0.0, 0.0), *_ring(8, 1.78, 0.0)), "cup9", 1.300, (("Walrus", 1.26), ("Vector", 1.214)),
                       _spokes(8, 22.5), 0.865, 1),
}
BURY = DECK_H + 0.006  # hardware roots end inside the deck


@dataclass(frozen=True)
class Hub:
    """Lathe-turned centre piece; rings are closed (r, h) sections, the dome is closed over the axis."""

    prof: tuple[Vec2, ...]
    ring: bool
    land: int  # profile index where the bolted land starts
    segs: int
    arc: int


HUBS = {
    "ring1": Hub(((1.000, BURY), (1.012, 0.012), (1.026, 0.0), (1.170, 0.0), (1.184, 0.012), (1.190, 0.026), (1.262, 0.029), (1.272, BURY)),
                 True, 2, 48, 4),
    "hub4": Hub(((0.0, 0.010), (0.140, 0.016), (0.260, 0.034), (0.352, 0.062), (0.366, 0.012), (0.376, 0.002), (0.462, 0.002), (0.474, 0.012),
                 (0.490, BURY), (0.0, BURY)), False, 5, 36, 6),
    "hub": Hub(((0.776, BURY), (0.776, 0.012), (0.786, 0.002), (0.874, 0.002), (0.884, 0.012), (0.884, BURY)), True, 2, 48, 4),
}
HUB = {"1x": "ring1", "4x": "hub4", "5x": "hub", "7x": "hub", "9x": "hub"}
WEBS = {"1x": "web1", "4x": "web4", "5x": "web", "7x": "web", "9x": "web"}
WEB_H = 0.005
WEB_HALF = {"web1": 0.085, "web4": 0.050, "web": 0.050}
WEB_R1 = 2.392  # ends inside the aft flange
WEB_STEP = (2.148, 2.154)  # outboard of this the spoke is a flat strap, thin enough to pass under a hinge bay
WEB_STRAP_TOP = 0.0215


def cup_profile(cup: Cup) -> list[Vec2]:
    """Closed solid (r, h): bowl floor, smooth concave wall, lip, one bevelled rim, buried back."""
    r, g, b, body, d = cup.r, cup.bore, cup.r - RIM_W, cup.bore + CUP_WALL, CUP_DEPTH - CUP_LIP
    bowl = [(g * math.sin(math.radians(a)), CUP_LIP + d * math.cos(math.radians(a))) for a in BOWL]
    return [(0.0, CUP_DEPTH), *bowl, (b, 0.005), (b + 0.010, 0.0), (r - 0.010, 0.0), (r, 0.008), (r, CUP_RIM_T),
            (body, CUP_RIM_T), (body, BURY + 0.002), (0.0, BURY + 0.002)]


def web_section(w: float, top: float) -> list[Vec2]:
    """Closed spoke section (t, h): flat bevelled cap below, narrowing to its root."""
    n, h = 0.40 * w, WEB_H
    return [(-n, top), (-w, h + 0.012), (-w, h + 0.006), (-w + 0.006, h), (w - 0.006, h), (w, h + 0.006), (w, h + 0.012), (n, top)]


def lengths(profile: list[Vec2], closed: bool = False) -> list[float]:
    """Developed length at every profile point."""
    out = [0.0]
    for a, b in zip(profile, profile[1:] + (profile[:1] if closed else [])):
        out.append(out[-1] + math.dist(a, b))
    return out


def web_room(pattern: str, r: float) -> float:
    """Gap from a point on the web centreline to the nearest cup rim."""
    m = ENGINE_MOUNTS[pattern]
    if m.cup is None:
        return math.inf
    a = math.radians(m.webs[0])
    return min(math.dist((r * math.cos(a), r * math.sin(a)), n) for n in m.nodes) - CUPS[m.cup].r


def web_stations(pattern: str) -> list[Vec2]:
    """(r, top of the section): straight and parallel from the hub to the flange."""
    return [(ENGINE_MOUNTS[pattern].web_r0, BURY), (WEB_STEP[0], BURY), (WEB_STEP[1], WEB_STRAP_TOP), (WEB_R1, WEB_STRAP_TOP)]


DEFAULT_ENGINE_MOUNT = "1x"
NODE_BOTTOM: Vec3 = (0.0, 0.0, Z_AFT)
NODE_TOP: Vec3 = (0.0, 0.0, Z_TOP)

# --- Fuel / mass (scaled from live S4-128: 3.75 m, 12800 units LFO, 8.0 t dry) --------------------
S4_UNITS_PER_M = 12800.0 / 3.75
S4_DRY_PER_UNIT = 8.0 / 12800.0
_PO = pocket_outline()
POCKET_AREA = 0.5 * sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(_PO, _PO[1:] + _PO[:1]))
POCKET_VOLUME = POCKET_AREA * (R_TANK - POCKET_BACK_X)
TANK_EFFECTIVE_H = (Z_TOP - BAY_Z1) - 6.0 * POCKET_VOLUME / (math.pi * R_TANK**2)
FUEL_ESTIMATE = S4_UNITS_PER_M * TANK_EFFECTIVE_H
FUEL_UNITS = 11680  # locked: the leg stretch must not change the tank class or existing craft
MONO_PER_LFO_UNIT = 750.0 / 800.0  # FL-R1 vs X200-8, near-equal 2.5 m volumes
DENSITY = {"LiquidFuel": 0.005, "Oxidizer": 0.005, "MonoPropellant": 0.004}
MASS_PER_LEG = 0.45  # design estimate
MASS_BULKHEAD = 0.60  # design estimate
STRUCTURAL_SHELL_FRACTION = 0.45  # design estimate: no domes, baffles or insulation

FUEL_TYPES: dict[str, dict[str, float]] = {
    "LFO": {"LiquidFuel": FUEL_UNITS * 0.45, "Oxidizer": FUEL_UNITS * 0.55},
    "LiquidFuel": {"LiquidFuel": float(FUEL_UNITS)},
    "Monopropellant": {"MonoPropellant": FUEL_UNITS * MONO_PER_LFO_UNIT},
    "Structural": {},
}

# CryoTanks B9 tank types: resource units per volume unit, and tank mass per volume unit
CRYO_TANKS: dict[str, tuple[dict[str, float], float]] = {
    "LH2O": ({"LqdHydrogen": 4.995, "Oxidizer": 0.333}, 0.000278904),
    "LH2": ({"LqdHydrogen": 7.5}, 0.000106275),
}
DENSITY_LH2 = 7.085e-5


def dry_mass(fuel: str = "LFO", legs: int = DEFAULT_LEG_COUNT) -> float:
    shell = FUEL_UNITS * S4_DRY_PER_UNIT * (STRUCTURAL_SHELL_FRACTION if fuel == "Structural" else 1.0)
    return shell + MASS_BULKHEAD + MASS_PER_LEG * legs


def propellant_mass(fuel: str) -> float:
    return sum(DENSITY[name] * units for name, units in FUEL_TYPES[fuel].items())
