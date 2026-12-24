"""ALR-18 'Phoenix' (1.875 m) dimensions and closed-form 2-phase kinematics.

Pure Python (no bpy). Single source of truth for test_kinematics.py, the four CAD
modules and builder.py. All lengths are metres, all public angles are degrees.

Linkage: H (hip trunnion) - upper arm - K (forked knee) - shank - A (ankle) - footpad.

Frames
------
Leg frame   (r, y, z): r radial outward, y tangential, z up (Blender +Z = nose).
Arm frame   origin H, local +Z runs hip -> knee, local +X is the arm UNDERSIDE
            (deployed: down/inward; stowed: OUTWARD +R), local Y tangential.
Shank frame origin K, local +Z runs knee -> ankle, local +X as the arm frame.
Strut frame local +Z runs C -> E (arm clevis -> free quick-release eye).
Pad frame   origin A, local +Z is the ribbed top deck normal, sole at z = -H_ANKLE.
Every moving frame is a pure rotation about the leg-frame Y axis.
"""

import math
from dataclasses import dataclass

# --------------------------------------------------------------------- envelope
R_TANK = 0.9375
Z_NODE = 0.018
Z_FLOOR_STOW = -Z_NODE  # nothing may hang below this plane when stowed
TANK_HEIGHT = 3.2
NOZZLE_HEIGHT = 1.05  # compact Terrier/Kodiak-class vacuum bell
Z_NOZZLE_EXIT = -Z_NODE - NOZZLE_HEIGHT

LEG_AZIMUTHS = (0, 60, 90, 120, 180, 240, 270, 300)
LEG_SETS = {3: (0, 120, 240), 4: (0, 90, 180, 270), 6: (0, 60, 120, 180, 240, 300)}
DEFAULT_LEGS = 4

# --------------------------------------------------------------------- collar
EMBED = 0.004  # conformal skirts tuck this far inside the tank skin
COLLAR_Z = (-0.018, 0.230)
COLLAR_R_IN = 0.815  # slim-flange annulus bore
# SlimFlange stands 12 mm further out than the brackets so its pocket floors clear the
# 26.5 mm proud pods of the live ReStock 1.875 m tank. Only the narrow socket bays keep the
# original wall, because the latched strut eye needs that depth.
COLLAR_BAND_R = R_TANK + 0.022
COLLAR_RIB_R = R_TANK + 0.042
COLLAR_RIM_R = R_TANK + 0.046  # continuous top/bottom rims, unbroken under the sockets
COLLAR_POCKET_DEPTH = 0.012
SOCKET_BAY_R = R_TANK + 0.010
TANK_POD_R = R_TANK + 0.0265  # measured on restock-fueltank-1875-2.mu
SECTOR_DEG = 30.0  # the ring repeats every 30 deg, so 3/4/6 legs all land on identical bays
PAD_DEG = 3.2  # bolted pad either side of a bay
SECTOR_POCKETS = 3
BRACKET_BAND_R = R_TANK + 0.010
BRACKET_RIB_R = R_TANK + 0.030
BRACKET_RIM_R = R_TANK + 0.034
RIM_LOW = (-0.018, 0.008)
RIM_HIGH = (0.212, 0.230)
PANEL_Z = (0.004, 0.216)
BAY_HALF = 0.076  # rib-free bay either side of a receiver socket
COLLAR_VARIANTS = ("SlimFlange", "CompactRimless")
BRACKET_HALF_DEG = 13.4  # CompactRimless: angular half width of one curved tank bracket
SPACER_R = R_TANK - 0.0055  # CompactRimless: flush seam spacer between the stack nodes

# Receiver socket S, seated on the collar wall
S = (R_TANK + 0.050, 0.058)
SOCKET_LUG_R = 0.038
SOCKET_Y = (0.028, 0.050)
SOCKET_HOLE_R = 0.015
SOCKET_ROOT_Z = (0.022, 0.140)
SOCKET_MIN_RISE = 0.018  # every socket point stays this far above the collar underside
LATCH_Y = (0.047, 0.072)
LATCH_R = 0.022

# --------------------------------------------------------------------- trunnion
H = (R_TANK + 0.175, 0.500)
PLATE_R = R_TANK + 0.014
PLATE_Z = (0.236, 0.800)
PLATE_HALF = 0.216
CHEEK_Y = (0.130, 0.158)
CHEEK_LUG_R = 0.084
CHEEK_ROOT_Z = (0.254, 0.782)
CHEEK_FOOT = 0.036  # cheek stand-off from the tank skin at its root corners
FLANGE_BOLT_Y = 0.188
FLANGE_BOLT_Z = (0.290, 0.440, 0.590, 0.740)
FLANGE_BOLT_R = 0.015
FLANGE_BOLT_TOP = R_TANK + 0.027
PIN_H_R = 0.044
PIN_H_Y = 0.178

# --------------------------------------------------------------------- upper arm H -> K
L_UPPER = 1.42
THETA_DEPLOYED = 36.0  # from -Z, outward
THETA_STOWED = 180.0
ARM_CHAMFER = 0.012
ARM_TOP, ARM_UNDER, ARM_HW = 0.108, 0.075, 0.118  # billet section (236 x 183 mm)
#  d,      top,   under, half width   (top = local -X, under = local +X)
ARM_STATIONS = (
    (-0.084, 0.030, 0.030, 0.108),
    (-0.058, 0.064, 0.064, 0.116),
    (0.000, 0.088, 0.084, ARM_HW),
    (0.150, ARM_TOP, ARM_UNDER, ARM_HW),
    (1.280, ARM_TOP, ARM_UNDER, ARM_HW),
    (1.318, 0.094, 0.068, 0.1175),
)
BAND_SEGMENT = (0.150, 0.290)  # muted light-grey structural band
POCKET_SPAN = (0.290, 1.280)  # 3 top pockets and 2 pockets per flank share this span
# The strut nests between twin rails: a trough milled into the underside.
TROUGH_D = (0.465, 1.195)
TROUGH_HALF = 0.083
TROUGH_FLOOR = -0.003

# --------------------------------------------------------------------- knee K
K_OFF = 0.050  # knee pin sits toward the underside so the stowed pad hugs the tank
KNEE_EAR_R = 0.096
KNEE_EAR_Y = (0.082, 0.1155)
KNEE_EAR_ROOT = 1.262
KNEE_BOSS_R = 0.074
KNEE_BOSS_Y = 0.130
KNUCKLE_R = 0.078
KNUCKLE_HALF = 0.076
PIN_K_R = 0.046
PIN_K_Y = 0.140

# --------------------------------------------------------------------- shank K -> A
L_SHANK = 0.44
PHI_DEPLOYED = 6.0  # from -Z, outward
SHANK_CHAMFER = 0.020
#  z,     half depth, half width
SHANK_STATIONS = (
    (0.030, 0.066, 0.074),
    (0.110, 0.075, 0.075),
    (0.300, 0.072, 0.0765),
    (0.330, 0.066, 0.0765),
    (0.362, 0.046, 0.0765),
)
SHANK_POCKET = (0.110, 0.300)
SHANK_BAND = (0.300, 0.330)
ANKLE_EAR_Y = (0.052, 0.074)
ANKLE_EAR_R = 0.030
ANKLE_EAR_ROOT = 0.335
PIN_A_R = 0.018
PIN_A_Y = 0.086

# --------------------------------------------------------------------- strut
D_CLEVIS = 1.11  # 78 % of the upper arm, just above the knee fork
C_OFF = 0.080  # clevis pin offset on the arm underside
CLEVIS_Y = (0.033, 0.055)
CLEVIS_R = 0.041
PIN_C_R = 0.018
PIN_C_Y = (-0.066, 0.075)
STRUT_TUCKED = 0.58
EYE_R = 0.032
EYE_HALF = 0.022
EYE_HOLE_R = 0.014
BELLOWS_R = 0.074
BELLOWS_AMP = 0.024
BELLOWS_PLEATS = 8
RING_R = 0.067
# stations measured from the eye E toward C
S_RING_A = (0.070, 0.102)
S_BELLOWS = (0.094, 0.470)
S_RING_B = (0.462, 0.525)
HOUSING_LEN = S_RING_B[1]
ROD_R = 0.030
ROD_LEN = 0.425  # measured from C
ROD_EYE_R = 0.036
ROD_EYE_HALF = 0.028

# --------------------------------------------------------------------- hose
HOSE_R = 0.012
FITTING_R = 0.0155
FITTING_LEN = 0.036
MANIFOLD = ((-0.030, 0.030), (0.096, 0.147), (0.900, 0.965))  # arm-frame x, y, z ranges
SWIVEL = ((0.069, 0.114), (0.068, 0.1165), (1.088, 1.134))
HOSE_A = ((0.026, 0.133, 0.940), (0.88, 0.00, 0.47))  # arm-frame point, port direction
HOSE_B = ((0.104, 0.101, 1.092), (0.62, 0.00, -0.785))
HOSE_TENSION = 0.135
HOSE_DAYLIGHT = 0.020  # required gap to the strut housing

# --------------------------------------------------------------------- footpad
H_ANKLE = 0.210
PAD_HALF = 0.240  # octagon apothem (480 mm across flats)
SOLE_HALF = 0.235  # rubber sits just inside the plate edge
SOLE_H = (0.010, 0.031)  # heights above ground plane
TREAD_H = (0.0, 0.013)
PLATE_H = (0.028, 0.047, 0.056, 0.070)  # base, rim, chamfer top, deck crown
PAD_APOTHEM = (0.236, PAD_HALF, 0.227, 0.126)
PAD_BOLT_TOP = 0.072
BOOT_H = (0.050, 0.167)
BOOT_PEAK_R = (0.130, 0.062)
BOOT_AMP = 0.021
BOOT_PLEATS = 5
BOOT_RING = (0.137, 0.074)  # radius, top height of the metal base ring
NECK_RING = (0.064, 0.158, 0.168)
ANKLE_LUG_R = 0.050
ANKLE_LUG_HALF = 0.046

PSI_STOWED = 270.0  # sole normal angle from -Z (270 deg = facing -R)

DEPLOY_UNLATCHED = 0.60


# --------------------------------------------------------------------- helpers
def smoothstep(t):
    t = min(1.0, max(0.0, t))
    return t * t * (3.0 - 2.0 * t)


def rot_y(angle_deg, x, z):
    """Rotate a local (x, z) about +Y (Blender convention: +Z -> +X)."""
    a = math.radians(angle_deg)
    return (x * math.cos(a) + z * math.sin(a), -x * math.sin(a) + z * math.cos(a))


def leg_to_world(p, azimuth_deg):
    a = math.radians(azimuth_deg)
    r, y, z = p
    return (r * math.cos(a) - y * math.sin(a), r * math.sin(a) + y * math.cos(a), z)


def blender_to_unity(p):
    """io_object_mu law: Blender (X, Y, Z) -> Unity (X, Z, Y)."""
    return (p[0], p[2], p[1])


unity_to_blender = blender_to_unity  # the swap is its own inverse


def active_leg_indices(count):
    """Indices into LEG_AZIMUTHS enabled for a 3/4/6 leg ring."""
    return tuple(LEG_AZIMUTHS.index(a) for a in LEG_SETS[count])


def _lerp_table(table, d, col):
    if d <= table[0][0]:
        return table[0][col]
    for a, b in zip(table, table[1:]):
        if d <= b[0]:
            t = (d - a[0]) / (b[0] - a[0])
            return a[col] + (b[col] - a[col]) * t
    return table[-1][col]


def arm_section(d):
    """(top, under, half width) of the beam envelope at station d (trough ignored)."""
    return tuple(_lerp_table(ARM_STATIONS, d, c) for c in (1, 2, 3))


# --------------------------------------------------------------------- solver
def _deployed_strut():
    """Closed-form deployed strut length and angle away from the arm (deg)."""
    hx, hz = rot_y(-(180.0 - THETA_DEPLOYED), S[0] - H[0], S[1] - H[1])
    perp = hx - C_OFF
    along = D_CLEVIS - hz
    return math.hypot(perp, along), math.degrees(math.atan2(perp, along))


STRUT_DEPLOYED, STRUT_ANGLE = _deployed_strut()


@dataclass(frozen=True)
class LegPose:
    deploy: float
    phase: str
    theta: float  # upper arm angle from -Z
    phi: float  # shank angle from -Z
    psi: float  # sole normal angle from -Z
    gamma: float  # strut angle away from the arm underside
    strut_len: float
    arm_rot: float  # Blender rotation_euler.y, degrees
    shank_rot: float
    strut_rot: float
    pad_rot: float
    H: tuple
    C: tuple
    E: tuple
    K: tuple
    A: tuple
    hose_a: tuple
    hose_b: tuple
    sole_normal: tuple
    top_normal: tuple
    eye_dir: tuple

    def arm_point(self, x, y, z):
        dr, dz = rot_y(self.arm_rot, x, z)
        return (self.H[0] + dr, y, self.H[2] + dz)

    def arm_local(self, p):
        x, z = rot_y(-self.arm_rot, p[0] - self.H[0], p[2] - self.H[2])
        return (x, p[1], z)

    def shank_point(self, x, y, z):
        dr, dz = rot_y(self.shank_rot, x, z)
        return (self.K[0] + dr, y, self.K[2] + dz)

    def housing_point(self, x, y, s):
        """s = distance from the eye E toward C."""
        dr, dz = rot_y(self.strut_rot, x, -s)
        return (self.E[0] + dr, y, self.E[2] + dz)

    def rod_point(self, x, y, s):
        """s = distance from C toward E."""
        dr, dz = rot_y(self.strut_rot, x, s)
        return (self.C[0] + dr, y, self.C[2] + dz)

    def pad_point(self, x, y, h):
        """h = height above the sole contact plane."""
        dr, dz = rot_y(self.pad_rot, x, h - H_ANKLE)
        return (self.A[0] + dr, y, self.A[2] + dz)

    def pad_local(self, p):
        x, z = rot_y(-self.pad_rot, p[0] - self.A[0], p[2] - self.A[2])
        return (x, p[1], z + H_ANKLE)


def phase_name(deploy_pct):
    if deploy_pct >= 1.0 - 1e-9:
        return "DEPLOYED"
    if deploy_pct > DEPLOY_UNLATCHED + 1e-9:
        return "PHASE 1: UNLATCH & TUCK"
    if deploy_pct >= DEPLOY_UNLATCHED - 1e-9:
        return "UNLATCHED & TUCKED"
    if deploy_pct > 1e-9:
        return "PHASE 2: FLIP VERTICAL"
    return "STOWED"


def solve_leg_pose(deploy_pct):
    """Exact leg-frame pose for deploy_pct in [0, 1] (1 = deployed, 0 = stowed)."""
    q = min(1.0, max(0.0, float(deploy_pct)))
    p1 = min(1.0, (1.0 - q) / (1.0 - DEPLOY_UNLATCHED))
    p2 = 0.0 if q >= DEPLOY_UNLATCHED else 1.0 - q / DEPLOY_UNLATCHED

    # Phase 1: the eye first backs straight out of the socket along the strut
    # axis, then the shortening strut swings flat onto the arm underside.
    strut_len = STRUT_DEPLOYED + (STRUT_TUCKED - STRUT_DEPLOYED) * smoothstep(p1 / 0.70)
    gamma = STRUT_ANGLE * (1.0 - smoothstep((p1 - 0.15) / 0.85))

    # Phase 2: arm flips up about H while the knee straightens and the pad turns about A.
    s2 = smoothstep(p2)
    theta = THETA_DEPLOYED + (THETA_STOWED - THETA_DEPLOYED) * s2
    phi = PHI_DEPLOYED + (THETA_STOWED - PHI_DEPLOYED) * s2
    psi = PSI_STOWED * s2

    arm_rot = 180.0 - theta
    shank_rot = 180.0 - phi
    strut_rot = -theta - gamma
    pad_rot = -psi

    def arm(x, y, z):
        dr, dz = rot_y(arm_rot, x, z)
        return (H[0] + dr, y, H[1] + dz)

    knee = arm(K_OFF, 0.0, L_UPPER)
    shank = rot_y(shank_rot, 0.0, L_SHANK)
    c = arm(C_OFF, 0.0, D_CLEVIS)
    ev = rot_y(strut_rot, 0.0, 1.0)
    e = (c[0] + ev[0] * strut_len, 0.0, c[2] + ev[1] * strut_len)
    top = rot_y(pad_rot, 0.0, 1.0)
    return LegPose(
        deploy=q,
        phase=phase_name(q),
        theta=theta,
        phi=phi,
        psi=psi,
        gamma=gamma,
        strut_len=strut_len,
        arm_rot=arm_rot,
        shank_rot=shank_rot,
        strut_rot=strut_rot,
        pad_rot=pad_rot,
        H=(H[0], 0.0, H[1]),
        C=c,
        E=e,
        K=knee,
        A=(knee[0] + shank[0], 0.0, knee[2] + shank[1]),
        hose_a=arm(*HOSE_A[0]),
        hose_b=arm(*HOSE_B[0]),
        sole_normal=(-top[0], 0.0, -top[1]),
        top_normal=(top[0], 0.0, top[1]),
        eye_dir=(ev[0], 0.0, ev[1]),
    )


# --------------------------------------------------------------------- shapes
def hose_centerline(n=14):
    """Arm-frame (x, y, z) cubic Bezier between the two arm-fixed ports."""
    (p0, d0), (p3, d3) = HOSE_A, HOSE_B
    p1 = tuple(p + d * HOSE_TENSION for p, d in zip(p0, d0))
    p2 = tuple(p + d * HOSE_TENSION for p, d in zip(p3, d3))
    pts = []
    for i in range(n + 1):
        t = i / n
        w = ((1 - t) ** 3, 3 * t * (1 - t) ** 2, 3 * t * t * (1 - t), t**3)
        pts.append(tuple(sum(k * p[j] for k, p in zip(w, (p0, p1, p2, p3))) for j in range(3)))
    return pts


def convex_hull(points):
    """Counter-clockwise 2D convex hull."""
    pts = sorted(set(points))

    def half(seq):
        out = []
        for p in seq:
            while len(out) >= 2:
                a, b = out[-2], out[-1]
                if (b[0] - a[0]) * (p[1] - a[1]) - (b[1] - a[1]) * (p[0] - a[0]) > 1e-12:
                    break
                out.pop()
            out.append(p)
        return out

    lower, upper = half(pts), half(reversed(pts))
    return lower[:-1] + upper[:-1]


def circle_points(cx, cz, radius, n, start=0.0):
    return [
        (
            cx + radius * math.cos(start + 2 * math.pi * i / n),
            cz + radius * math.sin(start + 2 * math.pi * i / n),
        )
        for i in range(n)
    ]


def trunnion_cheek_profile(n=14):
    """Leg-frame (r, z) outline of one tapered gusset cheek."""
    r0, r1 = R_TANK + 0.006, R_TANK + CHEEK_FOOT
    z0, z1 = CHEEK_ROOT_Z
    return convex_hull(
        [(r0, z0), (r0, z1), (r1, z1), (r1, z0)] + circle_points(H[0], H[1], CHEEK_LUG_R, n)
    )


def socket_cheek_profile(n=12):
    r0 = R_TANK + 0.006
    return convex_hull(
        [(r0, SOCKET_ROOT_Z[0]), (r0, SOCKET_ROOT_Z[1])]
        + circle_points(S[0], S[1], SOCKET_LUG_R, n)
    )


def knee_ear_profile(n=20):
    """Arm-frame (x, z) outline of one lower U-clevis ear."""
    top, under, _ = arm_section(KNEE_EAR_ROOT)
    return convex_hull(
        [(0.004 - top, KNEE_EAR_ROOT), (under - 0.004, KNEE_EAR_ROOT)]
        + circle_points(K_OFF, L_UPPER, KNEE_EAR_R, n)
    )


def clevis_profile(n=12):
    """Arm-frame (x, z) outline of one strut clevis lug, rooted in the trough floor."""
    x0 = TROUGH_FLOOR - 0.004
    return convex_hull(
        [(x0, D_CLEVIS - 0.030), (x0, D_CLEVIS + 0.070)]
        + circle_points(C_OFF, D_CLEVIS, CLEVIS_R, n)
    )


def ankle_ear_profile(n=16):
    """Shank-frame (x, z) outline of one ankle fork ear."""
    w = ANKLE_EAR_R
    return convex_hull(
        [(-w, ANKLE_EAR_ROOT), (w, ANKLE_EAR_ROOT)]
        + circle_points(0.0, L_SHANK, ANKLE_EAR_R, n)
    )


def boot_peak_radius(h):
    t = (h - BOOT_H[0]) / (BOOT_H[1] - BOOT_H[0])
    return BOOT_PEAK_R[0] + (BOOT_PEAK_R[1] - BOOT_PEAK_R[0]) * t


def pad_apothem(h):
    """Octagon apothem of the sole / plate / deck solid at height h (0 above it)."""
    if h <= SOLE_H[1]:
        return PAD_HALF
    if h <= PLATE_H[1]:
        return PAD_APOTHEM[1]
    if h <= PLATE_H[2]:
        t = (h - PLATE_H[1]) / (PLATE_H[2] - PLATE_H[1])
        return PAD_APOTHEM[1] + (PAD_APOTHEM[2] - PAD_APOTHEM[1]) * t
    if h <= PLATE_H[3]:
        t = (h - PLATE_H[2]) / (PLATE_H[3] - PLATE_H[2])
        return PAD_APOTHEM[2] + (PAD_APOTHEM[3] - PAD_APOTHEM[2]) * t
    return 0.0


def _rect(x0, x1, z0, z1):
    return [(x0, z0), (x1, z0), (x1, z1), (x0, z1)]


def fixed_prims(variant="SlimFlange"):
    """Leg-frame solids as (name, convex CCW (r, z) polygon, |y| min, |y| max)."""
    slim = variant == "SlimFlange"
    wide = 0.6 if slim else (BRACKET_RIM_R + 0.009) * math.sin(math.radians(BRACKET_HALF_DEG))
    rim = COLLAR_RIM_R if slim else BRACKET_RIM_R
    ribs = COLLAR_RIB_R if slim else BRACKET_RIB_R + 0.009  # bracket bolt heads
    spacer = [] if slim else [
        ("spacer", _rect(COLLAR_R_IN, SPACER_R, COLLAR_Z[0], Z_NODE), 0.0, 0.6)
    ]
    return {
        "collar": spacer + [
            ("bay wall", _rect(COLLAR_R_IN, SOCKET_BAY_R, *COLLAR_Z), 0.0, wide),
            ("rim_low", _rect(COLLAR_R_IN, rim, *RIM_LOW), 0.0, wide),
            ("rim_high", _rect(R_TANK, rim, *RIM_HIGH), 0.0, wide),
            ("ribs", _rect(R_TANK, ribs, *PANEL_Z), BAY_HALF, wide),
        ],
        "socket": [
            ("cheek", socket_cheek_profile(24), *SOCKET_Y),
            ("latch", circle_points(*S, LATCH_R, 16), *LATCH_Y),
        ],
        "trunnion": [
            ("plate", _rect(R_TANK, PLATE_R, *PLATE_Z), 0.0, PLATE_HALF),
            ("bolts", _rect(R_TANK, FLANGE_BOLT_TOP, *PLATE_Z), FLANGE_BOLT_Y - FLANGE_BOLT_R,
             PLATE_HALF),
            ("cheek", trunnion_cheek_profile(24), *CHEEK_Y),
        ],
    }


def _table_prims(name, stations, y1):
    """Convex slices of a lofted beam; stations are (z, x low, x high)."""
    return [
        (name, [(a[1], a[0]), (a[2], a[0]), (b[2], b[0]), (b[1], b[0])], 0.0, y1)
        for a, b in zip(stations, stations[1:])
    ]


def _boot_slices():
    """Boot cone cut into |y| slabs so fork ears see its true chord, not a square."""
    out = []
    (h0, h1), (r0, r1) = BOOT_H, BOOT_PEAK_R
    n = 10
    for i in range(n):
        y0, y1 = r0 * i / n, r0 * (i + 1) / n
        top = h1 if y0 <= r1 else h0 + (h1 - h0) * (r0 - y0) / (r0 - r1)
        c0 = math.sqrt(max(0.0, r0 * r0 - y0 * y0))
        c1 = math.sqrt(max(0.0, boot_peak_radius(top) ** 2 - y0 * y0))
        pts = [(-c0, h0), (c0, h0), (c1 + 1e-5, top), (-c1 - 1e-5, top)]
        # chords of a cone are hyperbolic: add mid heights to stay conservative
        for f in (0.33, 0.67):
            h = h0 + (top - h0) * f
            c = math.sqrt(max(0.0, boot_peak_radius(h) ** 2 - y0 * y0))
            pts += [(-c, h), (c, h)]
        out.append(("boot", convex_hull([(x, h - H_ANKLE) for x, h in pts]), y0, y1))
    return out


def moving_prims():
    """Body-frame solids; frames follow prim_frames(). Joint pins are left out."""
    st = ARM_STATIONS
    beam = _table_prims("beam", [(d, -t, u) for d, t, u, _ in st[:4]], ARM_HW)
    t0, t1 = TROUGH_D
    d3, d4 = st[3][0], st[4][0]
    beam += [
        ("beam", _rect(-ARM_TOP, ARM_UNDER, d3, t0), 0.0, ARM_HW),
        ("trough floor", _rect(-ARM_TOP, TROUGH_FLOOR, t0, t1), 0.0, ARM_HW),
        ("rail", _rect(-ARM_TOP, ARM_UNDER, t0, t1), TROUGH_HALF, ARM_HW),
        ("beam", _rect(-ARM_TOP, ARM_UNDER, t1, d4), 0.0, ARM_HW),
    ]
    beam += _table_prims("beam", [(d, -t, u) for d, t, u, _ in st[4:]], ARM_HW)
    knee = circle_points(K_OFF, L_UPPER, KNEE_BOSS_R, 24)
    pad = [
        ("sole", _rect(-PAD_HALF, PAD_HALF, -H_ANKLE, SOLE_H[1] - H_ANKLE), 0.0, PAD_HALF),
        ("deck", [(x, h - H_ANKLE) for x, h in (
            (-PAD_APOTHEM[1], SOLE_H[1]), (PAD_APOTHEM[1], SOLE_H[1]),
            (PAD_APOTHEM[1], PLATE_H[1]), (PAD_APOTHEM[2], PAD_BOLT_TOP),
            (BOOT_RING[0], BOOT_RING[1]), (-BOOT_RING[0], BOOT_RING[1]),
            (-PAD_APOTHEM[2], PAD_BOLT_TOP), (-PAD_APOTHEM[1], PLATE_H[1]))], 0.0, PAD_HALF),
        ("neck", _rect(-NECK_RING[0], NECK_RING[0], NECK_RING[1] - H_ANKLE,
                       NECK_RING[2] - H_ANKLE), 0.0, NECK_RING[0]),
        ("ankle barrel", circle_points(0.0, 0.0, ANKLE_LUG_R, 24), 0.0, ANKLE_LUG_HALF),
    ]
    shank = _table_prims("column", [(z, -t, t) for z, t, _ in SHANK_STATIONS], SHANK_STATIONS[-1][2])
    # along-strut boxes for the round housing are conservative
    eye = convex_hull(circle_points(0.0, 0.0, EYE_R, 16) + [(-0.026, -0.074), (0.026, -0.074)])
    hose = []
    pts = hose_centerline(20)
    for a, b in zip(pts, pts[1:]):
        poly = convex_hull(
            circle_points(a[0], a[2], HOSE_R, 10) + circle_points(b[0], b[2], HOSE_R, 10)
        )
        hose.append(("hose", poly, min(a[1], b[1]) - HOSE_R, max(a[1], b[1]) + HOSE_R))
    return {
        "arm": beam + [
            ("knee ear", knee_ear_profile(24), *KNEE_EAR_Y),
            ("knee boss", knee, KNEE_EAR_Y[1], KNEE_BOSS_Y),
            ("clevis", clevis_profile(20), *CLEVIS_Y),
            ("junction", _rect(*MANIFOLD[0], *MANIFOLD[2]), *MANIFOLD[1]),
            ("swivel", _rect(*SWIVEL[0], *SWIVEL[2]), *SWIVEL[1]),
        ],
        "hose": hose,
        "shank": shank + [
            ("knuckle", circle_points(0.0, 0.0, KNUCKLE_R, 24), 0.0, KNUCKLE_HALF),
            ("ankle ear", ankle_ear_profile(20), *ANKLE_EAR_Y),
        ],
        "strut": [
            ("eye", eye, 0.0, EYE_HALF),
            ("ring", _rect(-RING_R, RING_R, -S_RING_A[1], -S_RING_A[0]), 0.0, RING_R),
            ("bellows", _rect(-BELLOWS_R, BELLOWS_R, -S_BELLOWS[1], -S_BELLOWS[0]), 0.0, BELLOWS_R),
            ("gland", _rect(-RING_R, RING_R, -S_RING_B[1], -S_RING_B[0]), 0.0, RING_R),
        ],
        "rod": [
            ("rod eye", circle_points(0.0, 0.0, ROD_EYE_R, 20), 0.0, ROD_EYE_HALF),
            ("rod", _rect(-ROD_R, ROD_R, 0.0, ROD_LEN), 0.0, ROD_R),
        ],
        "footpad": pad + _boot_slices(),
    }


def prim_frames(pose):
    """{body: ((r, z) origin, rotation about +Y in degrees)}."""
    return {
        "arm": ((pose.H[0], pose.H[2]), pose.arm_rot),
        "hose": ((pose.H[0], pose.H[2]), pose.arm_rot),
        "shank": ((pose.K[0], pose.K[2]), pose.shank_rot),
        "strut": ((pose.E[0], pose.E[2]), pose.strut_rot),
        "rod": ((pose.C[0], pose.C[2]), pose.strut_rot),
        "footpad": ((pose.A[0], pose.A[2]), pose.pad_rot),
    }


def summary():
    dep, stow = solve_leg_pose(1.0), solve_leg_pose(0.0)
    z_sole = dep.A[2] - H_ANKLE
    return {
        "L_upper": L_UPPER,
        "L_shank": L_SHANK,
        "theta_upper": THETA_DEPLOYED,
        "phi_lower": PHI_DEPLOYED,
        "knee_bend": THETA_DEPLOYED - PHI_DEPLOYED,
        "z_sole": z_sole,
        "foot_radius": dep.A[0],
        "span_m": 2 * dep.A[0],
        "span_ratio": dep.A[0] / R_TANK,
        "nozzle_clearance": Z_NOZZLE_EXIT - z_sole,
        "strut_deployed": STRUT_DEPLOYED,
        "strut_tucked": STRUT_TUCKED,
        "strut_angle": STRUT_ANGLE,
        "stowed_top_z": stow.A[2] + PAD_HALF,
        "stowed_outer_r": stow.C[0] + BELLOWS_R,
    }
