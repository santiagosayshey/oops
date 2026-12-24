"""ALR-12 'Viking' (1.25 m) kinematics: single source of truth, pure Python (no bpy).

Frames (metres, Blender right-handed Z-up):
  leg root   : +X radial outward at the leg azimuth, +Y tangential, +Z nose/up.
  UpperTube  : origin on the upper wall clevis pin, local +Z along the barrel TOWARD the footpad,
               local +X = side facing away from the tank when stowed (= underside when deployed).
  AnkleGimbal: origin on the ankle ball, local +Z = spoked top-face normal, sole normal = -Z.
  Sleeve/Rod : origin on own eye, local +Z toward the opposite eye.
Blender (X, Y, Z) exports to Unity (X, Z, Y).
"""

from __future__ import annotations

from dataclasses import dataclass
import math

Vec = tuple[float, float, float]

# --- Stack seam, tank and collar -------------------------------------------------------------
TANK_R = 0.625
TANK_Z0, TANK_Z1 = 0.015, 1.890
NODE_TOP_Z, NODE_BOTTOM_Z = 0.015, -0.015
STOW_FLOOR_Z = -0.045
COLLAR_Z0, COLLAR_Z1 = -0.038, 0.085
COLLAR_BORE_R = 0.598          # clears the live LV-909 Basic frame (r 0.590 m at the seam)
COLLAR_SEGS = 40
COLLAR_SKIN_R = 0.6295         # inner face of the wrap band (40-gon flats stay > 2 mm off the tank skin)
COLLAR_WEB_R = 0.646           # recessed pocket floor
COLLAR_FLANGE_R = 0.662
SEAM_AZ = 30.0                 # 2-bolt split seam, clear of every lug in 3/4/6 layouts
SADDLE_HALF_DEG = 23.0

# --- Reference engine (LV-909 Terrier) -------------------------------------------------------
TERRIER_H = 0.83
TERRIER_R = 0.34
TERRIER_EXIT_Z = NODE_BOTTOM_Z - TERRIER_H

# --- Leg layout ------------------------------------------------------------------------------
AZIMUTHS = (0, 60, 90, 120, 180, 240, 270, 300)
LAYOUTS = {3: (0, 120, 240), 4: (0, 90, 180, 270), 6: (0, 60, 120, 180, 240, 300)}

# --- Upper wall clevis -----------------------------------------------------------------------
HINGE_R, HINGE_Z = 0.725, 0.215
PLATE_R0, PLATE_R1 = 0.627, 0.643
PLATE_HALF_W, PLATE_HALF_H = 0.092, 0.095
EAR_Y0, EAR_Y1 = 0.036, 0.049
EAR_TIP_R, EAR_ROOT_HALF_H = 0.036, 0.060
PIN_R = 0.014

# --- Shock barrel (stations are distances along UpperTube +Z) --------------------------------
TONGUE_HALF_Y, TONGUE_R = 0.030, 0.034
BARREL_W0, BARREL_W1 = 0.075, 0.940
BARREL_R, BARREL_GLAND_R = 0.053, 0.057
BORE_R, BORE_FLOOR_W = 0.031, 0.105
BAND_W0, BAND_W1 = 0.330, 0.480
CLAMP_W, CLAMP_HALF_W, CLAMP_R = 0.790, 0.034, 0.065

# --- Sliding shaft, dust boot, ankle ---------------------------------------------------------
SHAFT_R = 0.028
SHAFT_LEN = 1.090              # ankle ball centre to shaft top inside the barrel
LEG_LEN_STOWED, LEG_LEN_DEPLOYED = 1.213, 1.595
BOOT_W0, BOOT_PLEATS = 0.950, 5
BOOT_R_OUT, BOOT_R_IN = 0.0665, 0.046
BOOT_LEN_STOWED, BOOT_LEN_DEPLOYED = 0.105, 0.300
CUFF_LEN, CUFF_R = 0.018, 0.036
ANKLE_RING_W0, ANKLE_RING_W1, ANKLE_RING_R = -0.088, -0.064, 0.0325   # relative to the ball centre
BALL_R = 0.036

# --- Footpad (heights along AnkleGimbal +Z, ball centre = 0) ---------------------------------
PAD_R = 0.150
PAD_RIM_Z = -0.042             # spoked rim plane
PAD_BASE_Z = -0.066            # underside of the metal dish
PAD_SOLE_Z = -0.079            # rubber contact plane
YOKE_Y0, YOKE_Y1, YOKE_HALF_X, YOKE_TOP_Z = 0.041, 0.054, 0.038, 0.026

# --- Paired telescoping wishbones ------------------------------------------------------------
LUG_DEG, LUG_R, LUG_Z = 18.0, 0.700, 0.030
LUG_POS = (LUG_R * math.cos(math.radians(LUG_DEG)), LUG_R * math.sin(math.radians(LUG_DEG)), LUG_Z)
LUG_EAR_R, LUG_EAR_IN = 0.026, 0.045
LUG_BLOCK_R1, LUG_BLOCK_HALF_DEG = 0.672, 3.2
CLAMP_EYE_Y = 0.105
CLEVIS_GAP, CLEVIS_T = 0.018, 0.012       # half gap to the ear inner face, ear thickness
CLAMP_EAR_HALF = 0.022
EYE_R, EYE_HALF_T = 0.020, 0.010
SLEEVE_R, WIPER_R, WIPER_LEN, ROD_R = 0.017, 0.021, 0.024, 0.011
NECK_R, NECK_LEN = 0.009, 0.042
SLEEVE_LEN, ROD_LEN = 0.590, 0.590        # own eye centre to sleeve mouth / rod tip
SLEEVE_FLOOR = 0.055                      # eye centre to blind bore floor
ROD_FITTING = 0.048                       # eye centre to end of rod-end jam nut
JAM_NUT_W0, JAM_NUT_R = 0.034, 0.014

# --- Braided hose: inextensible chain of equal rigid links between two swivel banjos (axis Y) --
HOSE_LINKS = 8
HOSE_LINK = 0.1111                        # exact joint-to-joint length of every link
HOSE_R, HOSE_CUFF_R, CRIMP_R = 0.0085, 0.0100, 0.0125
BANJO_R, BANJO_HALF, CRIMP_LEN = 0.0155, 0.0110, 0.062
HOSE_COLLAR = (0.706, 0.105, 0.036)       # collar banjo centre in the leg root
HOSE_BRACKET_Y = (0.1175, 0.1330)         # collar bracket slab, outboard of the banjo
HOSE_PORT = (0.006, 0.0765, 0.705)        # barrel banjo centre in UpperTube: rear flank, band < W < clamp
HOSE_PRECURVE = tuple(5.0 + 1.7 * i for i in range(HOSE_LINKS))   # built-in bow of each rigid link (deg)
HOSE_START_MIN = -108.0                   # steepest collar-end hang (deg elevation), keeps off the flange

# --- Timeline --------------------------------------------------------------------------------
T_STEEP, T_NOMINAL, T_WIDE = 0.50, 0.75, 1.00


# ============================================================================================
# Small vector / frame helpers
# ============================================================================================
def dot(a: Vec, b: Vec) -> float:
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def add(a: Vec, b: Vec, k: float = 1.0) -> Vec:
    return (a[0] + k * b[0], a[1] + k * b[1], a[2] + k * b[2])


def sub(a: Vec, b: Vec) -> Vec:
    return (a[0] - b[0], a[1] - b[1], a[2] - b[2])


def scale(a: Vec, k: float) -> Vec:
    return (a[0] * k, a[1] * k, a[2] * k)


def norm(a: Vec) -> float:
    return math.sqrt(dot(a, a))


def unit(a: Vec) -> Vec:
    return scale(a, 1.0 / norm(a))


def cross(a: Vec, b: Vec) -> Vec:
    return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])


def blender_to_unity(v: Vec) -> Vec:
    """io_object_mu axis law: Blender (X, Y, Z) -> Unity (X, Z, Y)."""
    return (v[0], v[2], v[1])


@dataclass(frozen=True)
class Frame:
    """Rigid frame: origin plus orthonormal axes expressed in the parent frame."""

    o: Vec = (0.0, 0.0, 0.0)
    x: Vec = (1.0, 0.0, 0.0)
    y: Vec = (0.0, 1.0, 0.0)
    z: Vec = (0.0, 0.0, 1.0)

    def vec(self, v: Vec) -> Vec:
        return add(add(scale(self.x, v[0]), self.y, v[1]), self.z, v[2])

    def pt(self, p: Vec) -> Vec:
        return add(self.o, self.vec(p))

    def matrix(self) -> tuple[tuple[float, ...], ...]:
        """Row-major 4x4 (ready for mathutils.Matrix)."""
        return tuple((self.x[i], self.y[i], self.z[i], self.o[i]) for i in range(3)) + ((0.0, 0.0, 0.0, 1.0),)


def rot_y(origin: Vec, deg: float) -> Frame:
    c, s = math.cos(math.radians(deg)), math.sin(math.radians(deg))
    return Frame(origin, (c, 0.0, -s), (0.0, 1.0, 0.0), (s, 0.0, c))


def rot_z(deg: float) -> Frame:
    c, s = math.cos(math.radians(deg)), math.sin(math.radians(deg))
    return Frame((0.0, 0.0, 0.0), (c, s, 0.0), (-s, c, 0.0), (0.0, 0.0, 1.0))


def aim(origin: Vec, target: Vec) -> Frame:
    """Frame with +Z at the target and +Y as close as possible to the (tangential) pin axis."""
    z = unit(sub(target, origin))
    y = unit(add((0.0, 1.0, 0.0), z, -z[1]))
    return Frame(origin, cross(y, z), y, z)


# ============================================================================================
# Pose solver
# ============================================================================================
@dataclass(frozen=True)
class Pose:
    t: float
    theta: float               # barrel angle from +Z, swinging radially outward (deg)
    beta: float                # ankle angle: +90 stowed -> -30..-60 deployed (deg)
    leg_len: float
    boot_len: float
    strut_len: float
    barrel: Frame
    foot: Frame
    sleeves: tuple[Frame, Frame]
    rods: tuple[Frame, Frame]
    hose: tuple[Vec, ...]

    @property
    def hose_frames(self) -> list[Frame]:
        """One frame per link: origin on its collar-side joint, +Z along the link."""
        return [aim(p, q) for p, q in zip(self.hose, self.hose[1:])]

    @property
    def splay(self) -> float:
        """Barrel angle from straight down (-Z), deg."""
        return 180.0 - self.theta

    @property
    def sole_normal(self) -> Vec:
        return scale(self.foot.z, -1.0)

    @property
    def reach(self) -> float:
        """Depth of the sole centre below Z = 0."""
        return -self.foot.pt((0.0, 0.0, PAD_SOLE_Z))[2]

    @property
    def stance_diameter(self) -> float:
        return 2.0 * self.foot.o[0]

    @property
    def shaft_overlap(self) -> float:
        return BARREL_W1 - (self.leg_len - SHAFT_LEN)

    @property
    def shaft_bottom_margin(self) -> float:
        return (self.leg_len - SHAFT_LEN) - BORE_FLOOR_W

    @property
    def strut_overlap(self) -> float:
        return SLEEVE_LEN + ROD_LEN - self.strut_len

    @property
    def strut_bottom_margin(self) -> float:
        """Smaller of rod tip -> bore floor and sleeve mouth -> rod-end jam nut."""
        return min(self.strut_len - ROD_LEN - SLEEVE_FLOOR, self.strut_len - SLEEVE_LEN - ROD_FITTING)


def smoothstep(x: float) -> float:
    x = min(1.0, max(0.0, x))
    return x * x * (3.0 - 2.0 * x)


def solve_pose(t: float) -> Pose:
    """Closed-form leg-root pose at animation time t (0 stowed, 0.5 steep, 0.75 nominal, 1 wide)."""
    t = min(1.0, max(0.0, t))
    fold = smoothstep(t / T_STEEP)
    splay = smoothstep((t - T_STEEP) / (T_WIDE - T_STEEP))
    theta = 150.0 * fold - 30.0 * splay
    # Deployed: beta = theta - 180 keeps the sole dead level. Folding: +90 -> 0 -> -30.
    beta = 90.0 - 120.0 * fold - 30.0 * splay
    leg_len = LEG_LEN_STOWED + (LEG_LEN_DEPLOYED - LEG_LEN_STOWED) * fold
    boot_len = BOOT_LEN_STOWED + (BOOT_LEN_DEPLOYED - BOOT_LEN_STOWED) * fold
    barrel = rot_y((HINGE_R, 0.0, HINGE_Z), theta)
    foot = rot_y(barrel.pt((0.0, 0.0, leg_len)), theta - 180.0 - beta)
    eyes = [barrel.pt((0.0, s * CLAMP_EYE_Y, CLAMP_W)) for s in (1.0, -1.0)]
    lugs = [(LUG_POS[0], s * LUG_POS[1], LUG_POS[2]) for s in (1.0, -1.0)]
    return Pose(
        t, theta, beta, leg_len, boot_len, norm(sub(eyes[0], lugs[0])), barrel, foot,
        (aim(eyes[0], lugs[0]), aim(eyes[1], lugs[1])),
        (aim(lugs[0], eyes[0]), aim(lugs[1], eyes[1])),
        tuple(solve_hose(barrel)),
    )


def solve_hose(barrel: Frame) -> list[Vec]:
    """Joints of the inextensible hose in leg-root coordinates (HOSE_LINKS + 1 points, exact ends).

    Link elevations follow phi(s) = phi0 + a s + b s^2 in the radial plane while the tangential drift is
    shared equally, so every link keeps its exact length. A circular arc seeds the solution; the collar
    end is then eased up to HOSE_START_MIN and (a, b) re-solved so the chain still lands on the port.
    """
    n, q0, q1 = HOSE_LINKS, HOSE_COLLAR, barrel.pt(HOSE_PORT)
    ty = (q1[1] - q0[1]) / (n * HOSE_LINK)
    ell = HOSE_LINK * math.sqrt(1.0 - ty * ty)
    tx, tz = q1[0] - q0[0], q1[2] - q0[2]
    chord = math.hypot(tx, tz)
    if chord >= n * ell:
        raise ValueError(f"hose too short: chord {chord:.4f} m, length {n * ell:.4f} m")
    lo, hi = 1e-6, 2.0 * math.pi / n
    for _ in range(60):
        mid = (lo + hi) / 2
        if ell * math.sin(n * mid / 2) / math.sin(mid / 2) > chord:
            lo = mid
        else:
            hi = mid
    bend = lo
    # Sag side: clockwise from the chord (outward when stowed, hanging under the barrel when deployed).
    start = math.atan2(tz, tx) - bend * n / 2
    a, b = bend * n, 0.0
    floor = math.radians(HOSE_START_MIN)
    width = math.radians(9.0)
    goal = floor + width * math.log1p(math.exp((start - floor) / width))
    ss = [(i + 0.5) / n for i in range(n)]
    phis: list[float] = []
    for k in range(1, 9):
        phi0 = start + (goal - start) * k / 8
        for _ in range(40):
            phis = [phi0 + a * u + b * u * u for u in ss]
            ex = ell * sum(map(math.cos, phis)) - tx
            ez = ell * sum(map(math.sin, phis)) - tz
            if abs(ex) + abs(ez) < 1e-12:
                break
            xa = -ell * sum(math.sin(f) * u for f, u in zip(phis, ss))
            xb = -ell * sum(math.sin(f) * u * u for f, u in zip(phis, ss))
            za = ell * sum(math.cos(f) * u for f, u in zip(phis, ss))
            zb = ell * sum(math.cos(f) * u * u for f, u in zip(phis, ss))
            det = xa * zb - xb * za
            a -= (ex * zb - xb * ez) / det
            b -= (xa * ez - ex * za) / det
    pts = [q0]
    for f in phis:
        pts.append(add(pts[-1], (ell * math.cos(f), ty * HOSE_LINK, ell * math.sin(f))))
    return pts


def hose_link_curve(i: int, n: int = 3) -> list[Vec]:
    """Centreline of rigid link i in its own frame: a fixed shallow arc bowed toward +X (the sag side).

    Links are moulded pre-bent, so the deployed U-loop reads as one curve; the chord stays HOSE_LINK.
    """
    half = math.radians(HOSE_PRECURVE[i]) / 2
    r = HOSE_LINK / (2 * math.sin(half))
    return [(r * (math.cos(a) - math.cos(half)), 0.0, HOSE_LINK / 2 + r * math.sin(a))
            for a in (-half + 2 * half * k / n for k in range(n + 1))]


def hose_kinks(p: Pose) -> list[float]:
    """Visible tangent break at each joint once the moulded link bow is counted (deg)."""
    ends = []
    for i, f in enumerate(p.hose_frames):
        c = hose_link_curve(i, 24)
        ends.append((f.vec(unit(sub(c[1], c[0]))), f.vec(unit(sub(c[-1], c[-2])))))
    return [math.degrees(math.acos(min(1.0, dot(a[1], b[0])))) for a, b in zip(ends, ends[1:])]


def hose_bends(joints: list[Vec]) -> list[float]:
    """Turn angle at every interior joint (deg)."""
    d = [unit(sub(q, p)) for p, q in zip(joints, joints[1:])]
    return [math.degrees(math.acos(max(-1.0, min(1.0, dot(u, v))))) for u, v in zip(d, d[1:])]


# ============================================================================================
# Convex envelope primitives with certified separation distance
# ============================================================================================
@dataclass(frozen=True)
class Cyl:
    """Flat-ended solid cylinder from p along unit axis a."""

    p: Vec
    a: Vec
    h: float
    r: float

    def moved(self, f: Frame) -> Cyl:
        return Cyl(f.pt(self.p), f.vec(self.a), self.h, self.r)

    def closest(self, q: Vec) -> Vec:
        rel = sub(q, self.p)
        s = dot(rel, self.a)
        rad = add(rel, self.a, -s)
        d = norm(rad)
        if d > self.r:
            rad = scale(rad, self.r / d)
        return add(add(self.p, self.a, min(self.h, max(0.0, s))), rad)

    def support(self, n: Vec) -> float:
        an = dot(self.a, n)
        return dot(self.p, n) + max(0.0, self.h * an) + self.r * math.sqrt(max(0.0, dot(n, n) - an * an))

    def sphere(self) -> tuple[Vec, float]:
        return add(self.p, self.a, self.h / 2), math.hypot(self.h / 2, self.r)


@dataclass(frozen=True)
class Box:
    """Oriented box: centre, axes, half extents."""

    f: Frame
    half: Vec

    def moved(self, f: Frame) -> Box:
        return Box(Frame(f.pt(self.f.o), f.vec(self.f.x), f.vec(self.f.y), f.vec(self.f.z)), self.half)

    def closest(self, q: Vec) -> Vec:
        rel = sub(q, self.f.o)
        out = self.f.o
        for axis, h in zip((self.f.x, self.f.y, self.f.z), self.half):
            out = add(out, axis, min(h, max(-h, dot(rel, axis))))
        return out

    def support(self, n: Vec) -> float:
        return dot(self.f.o, n) + sum(
            h * abs(dot(a, n)) for a, h in zip((self.f.x, self.f.y, self.f.z), self.half))

    def sphere(self) -> tuple[Vec, float]:
        return self.f.o, norm(self.half)


@dataclass(frozen=True)
class Ball:
    """Solid sphere."""

    c: Vec
    r: float

    def moved(self, f: Frame) -> Ball:
        return Ball(f.pt(self.c), self.r)

    def closest(self, q: Vec) -> Vec:
        rel = sub(q, self.c)
        d = norm(rel)
        return q if d <= self.r else add(self.c, rel, self.r / d)

    def support(self, n: Vec) -> float:
        return dot(self.c, n) + self.r * norm(n)

    def sphere(self) -> tuple[Vec, float]:
        return self.c, self.r


Prim = Cyl | Box | Ball


def aabb(x0: float, x1: float, y0: float, y1: float, z0: float, z1: float) -> Box:
    return Box(Frame(((x0 + x1) / 2, (y0 + y1) / 2, (z0 + z1) / 2)), ((x1 - x0) / 2, (y1 - y0) / 2, (z1 - z0) / 2))


def separation(a: Prim, b: Prim, iters: int = 400) -> float:
    """Certified LOWER bound on the gap between two convex solids (0.0 = touching or overlapping).

    Alternating projection finds the closest pair; the separating slab normal to that pair then
    gives a rigorous lower bound, so an unconverged search can only under-report clearance.
    """
    q = b.sphere()[0]
    best = 0.0
    for _ in range(iters):
        p = a.closest(q)
        q = b.closest(p)
        d = norm(sub(q, p))
        if d < 1e-7:
            return 0.0
        n = scale(sub(q, p), 1.0 / d)
        best = max(best, -b.support(scale(n, -1.0)) - a.support(n))
        if d - best < 2e-5:
            break
    return best


def min_gap(aa: list[Prim], bb: list[Prim], cutoff: float = math.inf) -> float:
    """Smallest certified gap between two primitive sets, pruned by bounding spheres."""
    best = cutoff
    for a in aa:
        ca, ra = a.sphere()
        for b in bb:
            cb, rb = b.sphere()
            if norm(sub(ca, cb)) - ra - rb < best:
                best = min(best, separation(a, b))
    return best


# ============================================================================================
# Envelopes (each one encloses the matching CAD geometry)
# ============================================================================================
Y_AXIS: Vec = (0.0, 1.0, 0.0)
Z_AXIS: Vec = (0.0, 0.0, 1.0)


def _pin(y0: float, y1: float, r: float, x: float = 0.0, z: float = 0.0) -> Cyl:
    return Cyl((x, min(y0, y1), z), Y_AXIS, abs(y1 - y0), r)


def tank_prims() -> list[Prim]:
    return [Cyl((0.0, 0.0, TANK_Z0), Z_AXIS, TANK_Z1 - TANK_Z0, TANK_R)]


def collar_prims() -> list[Prim]:
    return [Cyl((0.0, 0.0, COLLAR_Z0), Z_AXIS, COLLAR_Z1 - COLLAR_Z0, COLLAR_FLANGE_R)]


def terrier_prims() -> list[Prim]:
    return [Cyl((0.0, 0.0, TERRIER_EXIT_Z), Z_AXIS, TERRIER_H, TERRIER_R)]


def static_bodies() -> dict[str, list[Prim]]:
    """Leg-root-fixed hardware: upper wall plate, plate ears, lower lug blocks and lug ears."""
    ears: list[Prim] = []
    lug_ears: list[Prim] = []
    lug_blocks: list[Prim] = []
    for s in (1.0, -1.0):
        y0, y1 = sorted((s * EAR_Y0, s * EAR_Y1))
        ears.append(_pin(y0, y1, EAR_TIP_R, HINGE_R, HINGE_Z))
        ears.append(aabb(PLATE_R1 - 0.004, HINGE_R, y0, y1, HINGE_Z - EAR_ROOT_HALF_H, HINGE_Z + EAR_ROOT_HALF_H))
        x, y, z = LUG_POS[0], s * LUG_POS[1], LUG_POS[2]
        for e in (1.0, -1.0):
            a, b = sorted((y + e * CLEVIS_GAP, y + e * (CLEVIS_GAP + CLEVIS_T)))
            lug_ears.append(_pin(a, b, LUG_EAR_R, x, z))
            lug_ears.append(aabb(x - LUG_EAR_IN, x, a, b, z - LUG_EAR_R, z + LUG_EAR_R))
        half = math.radians(LUG_BLOCK_HALF_DEG)
        r_mid = (COLLAR_SKIN_R + LUG_BLOCK_R1) / 2
        lug_blocks.append(aabb(r_mid - 0.0225, LUG_BLOCK_R1, -LUG_BLOCK_R1 * math.sin(half),
                               LUG_BLOCK_R1 * math.sin(half), z - 0.032, z + 0.032).moved(rot_z(s * LUG_DEG)))
    return {
        "plate": [aabb(TANK_R, PLATE_R1, -PLATE_HALF_W, PLATE_HALF_W, HINGE_Z - PLATE_HALF_H, HINGE_Z + PLATE_HALF_H)],
        "hose_bracket": [aabb(0.650, HOSE_COLLAR[0] + 0.015, *HOSE_BRACKET_Y, HOSE_COLLAR[2] - 0.022, HOSE_COLLAR[2] + 0.018)],
        "ears": ears, "lug_ears": lug_ears, "lug_blocks": lug_blocks,
    }


def moving_bodies(p: Pose) -> dict[str, list[Prim]]:
    """Moving hardware of one leg, in leg-root coordinates."""
    b = p.barrel
    clamp: list[Prim] = [Cyl((0.0, 0.0, CLAMP_W - CLAMP_HALF_W), Z_AXIS, 2 * CLAMP_HALF_W, CLAMP_R)]
    for s in (1.0, -1.0):
        for y0, y1 in ((0.050, CLAMP_EYE_Y - CLEVIS_GAP), (CLAMP_EYE_Y + CLEVIS_GAP, CLAMP_EYE_Y + CLEVIS_GAP + CLEVIS_T)):
            a0, a1 = sorted((s * y0, s * y1))
            clamp.append(aabb(-CLAMP_EAR_HALF, CLAMP_EAR_HALF, a0, a1, CLAMP_W - CLAMP_EAR_HALF, CLAMP_W + 0.044))
        a0, a1 = sorted((s * 0.050, s * (CLAMP_EYE_Y + CLEVIS_GAP + CLEVIS_T)))
        clamp.append(aabb(-CLAMP_EAR_HALF, CLAMP_EAR_HALF, a0, a1, CLAMP_W + 0.030, CLAMP_W + 0.044))
    clamp.append(aabb(0.050, 0.082, -0.016, 0.016, CLAMP_W - 0.022, CLAMP_W + 0.022))   # split-clamp bolt ears
    hose: list[Prim] = []
    for i, f in enumerate(p.hose_frames):
        c = [f.pt(q) for q in hose_link_curve(i)]
        hose += [Cyl(u, unit(sub(v, u)), norm(sub(v, u)), HOSE_R) for u, v in zip(c, c[1:])]
        hose += [Ball(f.o, HOSE_CUFF_R), Ball(f.pt((0.0, 0.0, HOSE_LINK)), HOSE_CUFF_R)]
    first, last = p.hose_frames[0], p.hose_frames[-1]
    hose += [_pin(-BANJO_HALF, BANJO_HALF, BANJO_R).moved(Frame(HOSE_COLLAR)),
             Cyl(first.o, first.z, CRIMP_LEN, CRIMP_R), Cyl(last.pt((0.0, 0.0, HOSE_LINK - CRIMP_LEN)), last.z, CRIMP_LEN, CRIMP_R)]
    port = [_pin(BARREL_R - 0.004, HOSE_PORT[1] + BANJO_HALF + 0.0045, BANJO_R, HOSE_PORT[0], HOSE_PORT[2])]
    yoke = [aabb(-YOKE_HALF_X, YOKE_HALF_X, *sorted((s * YOKE_Y0, s * YOKE_Y1)), PAD_RIM_Z, YOKE_TOP_Z) for s in (1.0, -1.0)]
    local: dict[str, tuple[Frame, list[Prim]]] = {
        "tongue": (b, [_pin(-TONGUE_HALF_Y, TONGUE_HALF_Y, TONGUE_R),
                       aabb(-TONGUE_R, TONGUE_R, -TONGUE_HALF_Y, TONGUE_HALF_Y, 0.0, BARREL_W0)]),
        "barrel": (b, [Cyl((0.0, 0.0, BARREL_W0), Z_AXIS, BARREL_W1 - BARREL_W0, BARREL_R),
                       Cyl((0.0, 0.0, 0.925), Z_AXIS, BOOT_W0 - 0.925, 0.057)]),
        "clamp": (b, clamp),
        "port": (b, port),
        "boot": (b, [Cyl((0.0, 0.0, BOOT_W0), Z_AXIS, p.boot_len, BOOT_R_OUT),
                     Cyl((0.0, 0.0, BOOT_W0 + p.boot_len), Z_AXIS, CUFF_LEN, CUFF_R)]),
        "shaft": (b, [Cyl((0.0, 0.0, BARREL_W1), Z_AXIS, p.leg_len - BARREL_W1, SHAFT_R),
                      Cyl((0.0, 0.0, p.leg_len + ANKLE_RING_W0), Z_AXIS, ANKLE_RING_W1 - ANKLE_RING_W0, ANKLE_RING_R)]),
        "ball": (b, [Ball((0.0, 0.0, p.leg_len), BALL_R)]),
        "foot": (p.foot, [Cyl((0.0, 0.0, PAD_SOLE_Z), Z_AXIS, PAD_RIM_Z - PAD_SOLE_Z, PAD_R)]),
        "yoke": (p.foot, yoke),
    }
    out = {k: [q.moved(f) for q in prims] for k, (f, prims) in local.items()}
    out["hose"] = hose
    eye = _pin(-EYE_HALF_T, EYE_HALF_T, EYE_R)
    neck = Cyl((0.0, 0.0, 0.0), Z_AXIS, NECK_LEN, NECK_R)
    sleeve = [eye, neck, Cyl((0.0, 0.0, NECK_LEN), Z_AXIS, SLEEVE_LEN - NECK_LEN, SLEEVE_R),
              Cyl((0.0, 0.0, SLEEVE_LEN - WIPER_LEN), Z_AXIS, WIPER_LEN, WIPER_R)]
    rod = [eye, neck, Cyl((0.0, 0.0, JAM_NUT_W0), Z_AXIS, ROD_FITTING - JAM_NUT_W0, JAM_NUT_R),
           Cyl((0.0, 0.0, NECK_LEN), Z_AXIS, p.strut_len - SLEEVE_LEN - NECK_LEN, ROD_R)]
    out["sleeves"] = [q.moved(f) for f in p.sleeves for q in sleeve]
    out["rods"] = [q.moved(f) for f in p.rods for q in rod]
    return out


def min_z(prims: list[Prim]) -> float:
    return min(-q.support((0.0, 0.0, -1.0)) for q in prims)


def rotated(bodies: dict[str, list[Prim]], az: float) -> list[Prim]:
    f = rot_z(az)
    return [q.moved(f) for prims in bodies.values() for q in prims]
