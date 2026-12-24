"""ALR-25 'Insight' (2.50 m) - pure-math dimensions, linkage solver and collision primitives.

Single source of truth for collar.py / primary_leg.py / actuator.py / footpad.py / test_kinematics.py.
No bpy.  Units: metres, radians.  Blender axes: +Z up/nose, +X = leg azimuth 0 deg (radially outward).

Every leg joint axis is parallel to local Y, so the linkage is planar in (r, z).  A body frame is
(r0, z0, a): local +x -> (cos a, sin a) and local +z -> (-sin a, cos a), i.e. Blender R_y(-a).
Arm-type bodies run along local -z, with local +x the outward (clamshell) normal.
"""
from __future__ import annotations

import math

# ------------------------------------------------------------------ tank
R_TANK = 1.250
Z_TOP, Z_BOT = 1.000, -1.000
RIM_H = 0.030                          # dark rim-bevel end flanges; everything between is flush skin
SKIN_Z = (Z_BOT + RIM_H, Z_TOP - RIM_H)
SKIN_T = 0.017
BAY_HW = 0.300                         # opening half width
BAY_FLOOR = 0.857
BAY_Z = (-0.900, 0.970)                # interior: sill .. rim underside
SILL_R = 1.218                         # sill nose, hidden behind the door skirt
RAIL_Y = (0.238, 0.272)
RAIL_R = (0.851, 0.892)
RAIL_Z = (-0.880, 0.955)

SOCKET = (1.180, -0.925)               # strut receiver pin (r, z), recessed in the bottom ring
SOCKET_LUG_Y = (0.046, 0.074)
SOCKET_LUG_R = 0.040
NOTCH_HW = 0.122
NOTCH_BACK = 1.135

R_BULKHEAD = 1.150
Z_MATE = -0.994                        # engine attach plane = lowest face of every cup
FLOOR_Z = (-0.940, -0.920)             # flat tiled bulkhead under the leg bays: visible face, back
MOUNTS = {                # count -> (node radius, first azimuth deg, max bell dia)
    1: (0.000, 0.0, 2.200),
    2: (0.580, 0.0, 1.100),
    3: (0.640, 90.0, 1.080),
    4: (0.700, 45.0, 0.970),
}
COLLAR_1X = (0.470, 0.620)             # inner, outer radius
CUP_R = {1: 0.620, 2: 0.360, 3: 0.340, 4: 0.310}
HUB_R = {2: 0.150, 3: 0.186, 4: 0.186}
# live engine bells measured from their .mu: (depth below the top node, largest radius down to that depth); last = nozzle exit
ENGINES = {
    "Hecate": ((0.306, 0.430), (0.706, 0.500), (1.121, 0.529)), "Cheetah": ((0.740, 0.490), (1.140, 0.370), (1.340, 0.420), (1.540, 0.510), (1.960, 0.528)),
    "Sphinx": ((1.037, 0.330), (1.237, 0.410), (1.437, 0.440), (1.784, 0.480)), "Terrier": ((0.807, 0.298),), "Swivel": ((0.700, 0.410), (1.627, 0.320)),
    "Pug": ((0.503, 0.147),), "Spark": ((0.324, 0.177),),
}
FITS = {2: ("Hecate", "Cheetah", "Sphinx", "Terrier", "Swivel"), 3: ("Hecate", "Cheetah", "Terrier", "Sphinx"), 4: ("Terrier", "Pug", "Sphinx", "Spark", "Swivel")}

LEG_AZIMUTHS = (0, 60, 90, 120, 180, 240, 270, 300)
LEG_SETS = {3: (0, 120, 240), 4: (0, 90, 180, 270), 6: (0, 60, 120, 180, 240, 300)}

POODLE_DROP, SKIPPER_DROP = 1.500, 1.945
ENGINE_KEEPOUT_R = 1.100

# ------------------------------------------------------------------ hinge / arm
HINGE_R = 1.170
HINGE_Z_STOW, HINGE_Z_DEP = 0.830, -0.200
HINGE_DIP = 0.020                      # early carriage dip: door top edge clears the upper rim
CARRIAGE_HH = 0.115
YOKE_Y = (0.184, 0.216)
HINGE_BOSS_Y = 0.1795
HINGE_PIN_Y = (0.156, 0.223)           # split stub pins: the truss tail passes between them

ARM_R_STOW = 1.080                     # arm centreline radius when stowed
ARM_OFF = ARM_R_STOW - HINGE_R         # centreline offset (inboard of the hinge pin)
ARM_HD = 0.110                         # truss half depth
CHEEK_Y = (0.120, 0.150)
KNEE_HUB_Y = 0.1535
TRUSS_LEN = 1.130                      # knee pin -> tail (tail passes between the split hinge stubs)
SPINE_X = (0.083, 0.103)
SPINE_Z = (0.345, 1.040)
THETA_DEP = math.radians(38.0)
L_UP_STOW, L_UP_DEP = 1.020, 2.100

CARRIER_LEN = 1.185
CARRIER_TOP_S = -0.070
CARRIER_Y = (0.157, 0.177)
CARRIER_TOP, CARRIER_BOT = 0.133, -0.126
LIP_S = (-0.040, 0.900)

# ------------------------------------------------------------------ flush cylindrical door (stowed radii)
DOOR_GAP = 0.0045
DOOR_HW = BAY_HW - DOOR_GAP
CAP_Z = 0.740                          # fixed flush skin panel above; keeps the hinge in view when deployed
DOOR_Z = (SKIN_Z[0] + DOOR_GAP, CAP_Z - DOOR_GAP)
DOOR_RIBS = (1.360, 1.660)
DOOR_S = (HINGE_Z_STOW - DOOR_Z[1], HINGE_Z_STOW - DOOR_Z[0])   # arm stations: top edge .. skirt
TONGUE_Z, TONGUE_HW = -0.975, 0.117     # dark rim tongue on the skirt, fills the strut notch in the bottom rim

# ------------------------------------------------------------------ shin (split-trunnion, 3 nested stages)
PHI_DEP = math.radians(14.0)
L_SH_DEP = 1.080
A_Q, B_Q = (-0.290, 0.243), (-0.280, 0.233)   # stowed extents along the shin, knee = 0
C_TOP_STOW = -0.270
A_HALF, B_HALF, C_HALF = (0.105, 0.082), (0.088, 0.065), (0.072, 0.049)  # (y, x) half sizes
SHIN_WALL_A, SHIN_WALL_B = 0.014, 0.013
TINE_Y = (0.042, 0.070)

# ------------------------------------------------------------------ foot (ankle-pin origin, z up)
ANKLE_H = 0.215
FOOT_X = (-0.370, 0.370)               # heel (inboard) .. toe (outboard)
FOOT_HW = 0.180
FOOT_FLAT = 0.200
FOOT_RISE = 0.042
SADDLE_Y = (0.109, 0.137)
SADDLE_X = 0.165
FOOT_TOE_Z_STOW = -0.834
L_SH_STOW = (HINGE_Z_STOW - L_UP_STOW) - (FOOT_TOE_Z_STOW + FOOT_X[1])
C_LEN = L_SH_STOW - C_TOP_STOW
SHIN_STROKE = L_SH_DEP - L_SH_STOW

# ------------------------------------------------------------------ strut (2-stage; x measured from the arm clevis)
STRUT_D = 0.200                        # clevis distance above the knee pin
STRUT_C = -0.140                       # aft knee bracket: clevis below the truss underside
STRUT_TILT = math.radians(11.0)        # folded strut leans into the arm channel, over the shin tail
STRUT_LUG_Y = (0.050, 0.078)
STRUT_LUG_R = 0.045
EYE_R, EYE_HY = 0.036, 0.040
R_ROD, R_MID, R_HOUSING, R_COLLAR, R_BELLOWS = 0.033, 0.045, 0.057, 0.072, 0.088
L_ST_RET = 0.800
ROD_X = (0.030, 0.680)
MID_X_RET = (0.280, 0.700)             # everything below the mid-tube mouth is bare chrome rod
HOUSING_BACK = (0.460, 0.052)          # start/end measured back from the free eye
HOUSING_END_WALL = 0.052
MID_RING_END = 0.036                   # lower bellows clamp ring, measured from the mid-tube mouth
BELLOWS_START = 0.039                  # on the mid tube
BELLOWS_BACK = 0.128                   # back from the free eye

HOSE_Y, HOSE_R = 0.104, 0.008
HOSE_PORT_BACK = 0.090
HOSE_ARM = (0.050, 0.897)              # truss-local (x, z)
HOSE_LINK = 0.338                      # each rigid braided segment, swivel to swivel
HOSE_SAG = 0.014                       # built-in curvature of a segment
SWIVEL_R = 0.014

T_SPLIT = 0.60


# ------------------------------------------------------------------ helpers
def lerp(a, b, k):
    return a + (b - a) * k


def smooth(a, b, t):
    k = min(1.0, max(0.0, (t - a) / (b - a)))
    return k * k * (3.0 - 2.0 * k)


def to_world(frame, p):
    r0, z0, a = frame
    c, s = math.cos(a), math.sin(a)
    return (r0 + p[0] * c - p[1] * s, z0 + p[0] * s + p[1] * c)


def to_local(frame, p):
    r0, z0, a = frame
    c, s = math.cos(a), math.sin(a)
    dr, dz = p[0] - r0, p[1] - z0
    return (dr * c + dz * s, -dr * s + dz * c)


def blender_to_unity(v):
    """io_object_mu axis law: Blender (X, Y, Z) -> Unity (X, Z, Y)."""
    return (v[0], v[2], v[1])


def _knee(hinge, theta, length):
    return to_world((hinge[0], hinge[1], theta), (ARM_OFF, -length))


def _latched_strut():
    """Exact strut length and axis angle that put the free eye on the receiver pin at t = 1."""
    knee = _knee((HINGE_R, HINGE_Z_DEP), THETA_DEP, L_UP_DEP)
    p = to_world((knee[0], knee[1], THETA_DEP), (STRUT_C, STRUT_D))
    dr, dz = SOCKET[0] - p[0], SOCKET[1] - p[1]
    return math.hypot(dr, dz), math.atan2(-dr, dz)


L_ST_DEP, ALPHA_DEP = _latched_strut()
STRUT_STROKE = L_ST_DEP - L_ST_RET


# ------------------------------------------------------------------ solver
def pose(t):
    """Full linkage state at deploy_t (0 = stowed, 0.60 = strut tucked, 1 = deployed and latched)."""
    k_theta = smooth(0.00, 0.42, t)
    k_rail = smooth(0.12, 0.54, t)     # starts once the toe has swung past the bottom ring
    k_arm = smooth(0.12, 0.54, t)
    k_shin = smooth(0.14, T_SPLIT, t)
    k_knee = smooth(0.46, T_SPLIT, t)  # knee is straight before the shin tail re-enters the door
    k_foot = smooth(0.16, 0.54, t)
    theta = THETA_DEP * k_theta
    phi = theta - (THETA_DEP - PHI_DEP) * k_knee
    psi = lerp(phi - 0.5 * math.pi, 0.0, k_foot)
    dip = HINGE_DIP * smooth(0.0, math.radians(9.0), theta)
    hinge = (HINGE_R, lerp(HINGE_Z_STOW - dip, HINGE_Z_DEP, k_rail))
    l_up = lerp(L_UP_STOW, L_UP_DEP, k_arm)
    l_sh = lerp(L_SH_STOW, L_SH_DEP, k_shin)
    knee = _knee(hinge, theta, l_up)
    ankle = to_world((knee[0], knee[1], phi), (0.0, -l_sh))
    mid = to_world((knee[0], knee[1], phi), (0.0, -0.5 * (l_sh - L_SH_STOW)))

    l_st = lerp(L_ST_RET, L_ST_DEP, smooth(T_SPLIT, 1.0, t))
    alpha = theta - STRUT_TILT + (ALPHA_DEP - THETA_DEP + STRUT_TILT) * smooth(T_SPLIT, 0.86, t)
    truss = (knee[0], knee[1], theta)
    clevis = to_world(truss, (STRUT_C, STRUT_D))
    strut = (clevis[0], clevis[1], alpha)
    half = 0.5 * (l_st - L_ST_RET)
    hose_a, hose_b, union = hose_frames({"truss": truss, "strut_rod": strut}, l_st)
    return {
        "t": t, "theta": theta, "phi": phi, "psi": psi, "hinge": hinge, "l_up": l_up, "l_sh": l_sh,
        "l_st": l_st, "alpha": alpha, "knee": knee, "ankle": ankle, "clevis": clevis,
        "eye": to_world(strut, (0.0, l_st)), "union": union,
        "bellows": (MID_X_RET[0] + half + BELLOWS_START, l_st - BELLOWS_BACK),
        "frames": {
            "tank": (0.0, 0.0, 0.0),
            "carriage": (hinge[0], hinge[1], 0.0),
            "clam": (hinge[0], hinge[1], theta),
            "truss": truss,
            "shin_a": (knee[0], knee[1], phi),
            "shin_b": (mid[0], mid[1], phi),
            "shin_c": (ankle[0], ankle[1], phi),
            "foot": (ankle[0], ankle[1], psi),
            "strut_rod": strut,
            "strut_mid": (*to_world(strut, (0.0, half)), alpha),
            "strut_housing": (*to_world(strut, (0.0, l_st)), alpha),
            "hose_a": hose_a,
            "hose_b": hose_b,
        },
    }


def engagements(st):
    """Sliding-stage overlap and retraction (bottom-out) margins."""
    half_sh = 0.5 * (st["l_sh"] - L_SH_STOW)
    half_st = 0.5 * (st["l_st"] - L_ST_RET)
    return {
        "arm_overlap": CARRIER_LEN - (st["l_up"] - TRUSS_LEN),
        "arm_tail_gap": st["l_up"] - TRUSS_LEN + 0.130,          # truss tail below the bay ceiling (stowed)
        "shin_ab_overlap": A_Q[1] - (B_Q[0] + half_sh),
        "shin_bc_overlap": (B_Q[1] + half_sh) - (st["l_sh"] - C_LEN),
        "shin_b_top_gap": (B_Q[0] + half_sh) - A_Q[0],
        "shin_c_top_gap": (st["l_sh"] - C_LEN) - (B_Q[0] + half_sh),
        "strut_rod_overlap": ROD_X[1] - (MID_X_RET[0] + half_st),
        "strut_mid_overlap": (MID_X_RET[1] + half_st) - (st["l_st"] - HOUSING_BACK[0]),
        "strut_ring_gap": (st["l_st"] - HOUSING_BACK[0]) - (MID_X_RET[0] + half_st + MID_RING_END),
        "strut_rod_gap": (MID_X_RET[1] + half_st) - ROD_X[1],
        "strut_mid_gap": (st["l_st"] - HOUSING_END_WALL) - (MID_X_RET[1] + half_st),
    }


def hose_frames(st_frames, l_st):
    """Two rigid braided segments (fixed length) joined by a swivel union: planar two-link IK, knee-side branch.

    Each frame has its origin at the outer swivel (truss union / strut port) with local +z towards the mid union.
    """
    truss, strut = st_frames["truss"], st_frames["strut_rod"]
    a, b = to_world(truss, HOSE_ARM), to_world(strut, (0.0, l_st - HOSE_PORT_BACK))
    d = math.dist(a, b)
    ux, uz = (b[0] - a[0]) / d, (b[1] - a[1]) / d
    h = math.sqrt(max(0.0, HOSE_LINK ** 2 - 0.25 * d * d))
    knee = (math.sin(truss[2]), -math.cos(truss[2]))
    side = 1.0 if -uz * knee[0] + ux * knee[1] >= 0 else -1.0
    m = (0.5 * (a[0] + b[0]) - side * uz * h, 0.5 * (a[1] + b[1]) + side * ux * h)
    return ((a[0], a[1], math.atan2(-(m[0] - a[0]), m[1] - a[1])), (b[0], b[1], math.atan2(-(m[0] - b[0]), m[1] - b[1])), m)


def hose_curve(n=8, sign=1.0):
    """Centreline of one rigid segment in its own (x, z) frame."""
    return [(sign * HOSE_SAG * 4 * k * (1 - k), HOSE_LINK * k) for k in (i / n for i in range(n + 1))]


# ------------------------------------------------------------------ shared profiles (mesh + collision)
def arc(cx, cz, r, a0, a1, n):
    return [(cx + r * math.cos(math.radians(lerp(a0, a1, i / n))),
             cz + r * math.sin(math.radians(lerp(a0, a1, i / n)))) for i in range(n + 1)]


def hull(points):
    pts = sorted(set(points))

    def half(seq):
        out = []
        for p in seq:
            while len(out) > 1 and ((out[-1][0] - out[-2][0]) * (p[1] - out[-2][1])
                                    - (out[-1][1] - out[-2][1]) * (p[0] - out[-2][0])) <= 1e-12:
                out.pop()
            out.append(p)
        return out[:-1]

    return half(pts) + half(pts[::-1])


def rect(x0, x1, z0, z1):
    return [(x0, z0), (x1, z0), (x1, z1), (x0, z1)]


def cheek_poly():
    return [(-ARM_HD, TRUSS_LEN), *arc(0, 0, ARM_HD, 180, 360, 6), (ARM_HD, TRUSS_LEN)]


def strut_lug_poly():
    return hull(arc(STRUT_C, STRUT_D, STRUT_LUG_R, 0, 360, 10) + [(-0.100, 0.095), (-0.100, 0.150)])


STRUT_WEB = (-0.112, -0.092, 0.095, 0.150)   # x0, x1, z0, z1 cross web tying the lugs to both cheeks


def carrier_wall_poly():
    o = ARM_OFF
    return [(o + CARRIER_BOT, -CARRIER_TOP_S), (o + CARRIER_BOT, -CARRIER_LEN), (o + CARRIER_TOP, -CARRIER_LEN),
            (o + CARRIER_TOP, -0.190), (o + 0.108, -0.060), (o + 0.108, -CARRIER_TOP_S)]   # relieved under the cap panel


def yoke_poly():
    b = BAY_FLOOR + 0.030 - HINGE_R
    return hull([(b, -0.105), (b, 0.105), (b + 0.05, -0.105), (b + 0.05, 0.105), *arc(0, 0, 0.036, -90, 90, 5)])


def socket_lug_poly():
    r, z = SOCKET
    return hull(arc(r, z, SOCKET_LUG_R, 0, 360, 10) + [(NOTCH_BACK - 0.02, z - 0.040), (NOTCH_BACK - 0.02, z + 0.012)])


def saddle_poly():
    return hull(arc(0, 0, 0.046, 0, 360, 8) + [(-SADDLE_X, -ANKLE_H + 0.050), (SADDLE_X, -ANKLE_H + 0.050)])


def tine_poly():
    return hull(arc(0, 0, 0.038, 0, 360, 8) + [(-0.038, 0.075), (0.038, 0.075)])


def foot_profile(x):
    """(sole bottom, deck top, rail top) in ankle-local z; ski lips curve up at both ends."""
    mid, half = 0.5 * (FOOT_X[0] + FOOT_X[1]), 0.5 * (FOOT_X[1] - FOOT_X[0])
    k = max(0.0, (abs(x - mid) - FOOT_FLAT) / (half - FOOT_FLAT))
    lift = FOOT_RISE * k ** 1.6
    base = -ANKLE_H + lift
    return base, base + lerp(0.055, 0.034, k), base + lerp(0.078, 0.041, k)


def foot_stations():
    mid, half = 0.5 * (FOOT_X[0] + FOOT_X[1]), 0.5 * (FOOT_X[1] - FOOT_X[0])
    outer = [lerp(FOOT_FLAT, half, k / 4) for k in range(5)]
    return [mid - v for v in reversed(outer)] + [mid + v for v in outer]


def oml(y, r=R_TANK):
    return math.sqrt(r * r - y * y)


# ------------------------------------------------------------------ collision primitives
# (name, convex polygon in the body-local (x, z) plane, |y| min, |y| max).  Mirror-symmetric in y.
def body_prims():
    prims = {
        "tank": [
            ("bay_floor", rect(0.60, BAY_FLOOR, *BAY_Z), 0.0, BAY_HW),
            ("wall", rect(0.60, R_TANK, *SKIN_Z), BAY_HW, 0.60),
            *(("cap", rect(oml(y0 + 0.05, R_TANK - SKIN_T), oml(y0), CAP_Z, SKIN_Z[1]), y0, y0 + 0.05) for y0 in (0.0, 0.05, 0.1, 0.15, 0.2, 0.25)),
            ("rail", rect(*RAIL_R, *RAIL_Z), *RAIL_Y),
            ("rim_top", rect(0.60, R_TANK, SKIN_Z[1], 3.0), 0.0, 0.60),
            ("rim_bot", rect(0.60, R_TANK, Z_BOT, SKIN_Z[0]), NOTCH_HW, 0.60),
            *(("sill", rect(0.60, oml(max(y0, NOTCH_HW), SILL_R), SKIN_Z[0], BAY_Z[0]), max(y0, NOTCH_HW), y0 + DOOR_HW / 10)
              for y0 in (DOOR_HW * i / 10 for i in range(4, 10))),
            ("notch_back", rect(0.60, NOTCH_BACK, Z_BOT, BAY_Z[0]), 0.0, NOTCH_HW),
            ("socket_lug", socket_lug_poly(), *SOCKET_LUG_Y),
        ],
        "engine": [("keepout", rect(0.0, ENGINE_KEEPOUT_R, Z_BOT - SKIPPER_DROP, Z_BOT), 0.0, ENGINE_KEEPOUT_R)],
        "carriage": [
            ("crossbar", rect(0.861 - HINGE_R, 0.880 - HINGE_R, -0.060, 0.060), 0.0, 0.225),
            ("lock_boss", rect(0.878 - HINGE_R, 0.906 - HINGE_R, -0.045, 0.045), 0.0, 0.045),
            ("plate", rect(0.896 - HINGE_R, 0.922 - HINGE_R, -CARRIAGE_HH, CARRIAGE_HH), 0.181, 0.290),
            ("shoe", rect(0.864 - HINGE_R, 0.900 - HINGE_R, -0.110, 0.110), 0.2765, 0.2885),
            ("yoke", yoke_poly(), *YOKE_Y),
        ],
        "clam": [
            ("carrier_wall", hull(carrier_wall_poly()), *CARRIER_Y),
            ("hinge_boss", arc(0, 0, 0.034, 0, 345, 23), 0.170, HINGE_BOSS_Y),
            ("carrier_web", rect(ARM_OFF + 0.114, ARM_OFF + 0.130, -CARRIER_LEN + 0.01, -0.200), 0.0, 0.160),
            ("carrier_lip", rect(ARM_OFF - 0.124, ARM_OFF - 0.114, -LIP_S[1], -LIP_S[0]), 0.128, 0.160),
        ],
        "truss": [
            ("cheek", hull(cheek_poly()), *CHEEK_Y),
            ("knee_hub", arc(0, 0, 0.088, 0, 345, 23), CHEEK_Y[1], KNEE_HUB_Y),
            ("spine", rect(*SPINE_X, *SPINE_Z), 0.0, 0.122),
            ("strut_web", rect(*STRUT_WEB), 0.0, 0.122),
            ("strut_lug", strut_lug_poly(), *STRUT_LUG_Y),
        ],
        "shin_a": [
            ("side", rect(-A_HALF[1], A_HALF[1], -A_Q[1], -A_Q[0]), A_HALF[0] - SHIN_WALL_A, A_HALF[0]),
            ("face_out", rect(A_HALF[1] - SHIN_WALL_A, A_HALF[1] - 0.002, -A_Q[1] + 0.004, -A_Q[0] - 0.004), 0.0, 0.094),
            ("face_in", rect(-A_HALF[1] + 0.002, -A_HALF[1] + SHIN_WALL_A, -A_Q[1] + 0.004, -A_Q[0] - 0.004), 0.0, 0.094),
        ],
        "shin_b": [
            ("side", rect(-B_HALF[1], B_HALF[1], -B_Q[1], -B_Q[0]), B_HALF[0] - SHIN_WALL_B, B_HALF[0]),
            ("face_out", rect(B_HALF[1] - SHIN_WALL_B, B_HALF[1] - 0.002, -B_Q[1] + 0.004, -B_Q[0] - 0.004), 0.0, 0.077),
            ("face_in", rect(-B_HALF[1] + 0.002, -B_HALF[1] + SHIN_WALL_B, -B_Q[1] + 0.004, -B_Q[0] - 0.004), 0.0, 0.077),
        ],
        "shin_c": [
            ("body", rect(-C_HALF[1], C_HALF[1], 0.060, C_LEN), 0.0, C_HALF[0]),
            ("tine", tine_poly(), *TINE_Y),
        ],
        "foot": [("saddle", saddle_poly(), *SADDLE_Y)],
        "strut_rod": [
            ("eye", arc(0, 0, EYE_R, 0, 345, 23), 0.0, EYE_HY),
            ("rod", rect(-R_ROD, R_ROD, *ROD_X), 0.0, R_ROD),
        ],
        "strut_mid": [("tube", rect(-R_MID, R_MID, *MID_X_RET), 0.0, R_MID)],
        "strut_housing": [
            ("eye", arc(0, 0, EYE_R, 0, 345, 23), 0.0, EYE_HY),
            ("neck", rect(-0.030, 0.030, -0.066, 0.0), 0.0, EYE_HY - 0.003),
            ("barrel", rect(-R_HOUSING, R_HOUSING, -HOUSING_BACK[0], -HOUSING_BACK[1]), 0.0, R_HOUSING),
            ("collar", rect(-R_COLLAR, R_COLLAR, -0.124, -0.060), 0.0, R_COLLAR),
        ],
    }
    # flush cylindrical door skin: conservative y slabs, plus the stiffener arches
    n_y = 10
    for i in range(n_y):
        y0, y1 = DOOR_HW * i / n_y, DOOR_HW * (i + 1) / n_y
        prims["clam"].append(("door", rect(oml(y1, R_TANK - SKIN_T) - HINGE_R, oml(y0) - HINGE_R, -DOOR_S[1], -DOOR_S[0]), y0, y1))
        if y1 <= TONGUE_HW + 0.002:
            prims["clam"].append(("door_tongue", rect(oml(y1, 1.224) - HINGE_R, oml(y0, 1.249) - HINGE_R, TONGUE_Z - HINGE_Z_STOW, 0.01 - DOOR_S[1]), y0, y1))
        if y1 <= 0.24:
            for q in DOOR_RIBS:
                prims["clam"].append(("door_rib", rect(oml(y1, R_TANK - SKIN_T - 0.022) - HINGE_R, oml(y1, R_TANK - SKIN_T) - HINGE_R,
                                                       -q - 0.014, -q + 0.014), y0, y1))
    for body, sign in (("hose_a", -1.0), ("hose_b", 1.0)):
        pts, r_h = hose_curve(8, sign), HOSE_R
        prims[body] = [("hose", hull([(p[0] + dx, p[1] + dz) for p in (u, v) for dx in (-r_h, r_h) for dz in (0.0, 0.001)]), HOSE_Y - r_h, HOSE_Y + r_h)
                       for u, v in zip(pts, pts[1:])]
        prims[body] += [("swivel", arc(0, z, SWIVEL_R, 0, 345, 23), HOSE_Y - 0.010, HOSE_Y + 0.010) for z in (0.0, HOSE_LINK)]
    st = foot_stations()
    for xa, xb in zip(st, st[1:]):
        (ba, da, ra), (bb, db, rb) = foot_profile(xa), foot_profile(xb)
        prims["foot"].append(("sled", hull([(xa, ba), (xb, bb), (xb, db), (xa, da)]), 0.0, FOOT_HW))
        prims["foot"].append(("sled_rail", hull([(xa, ba), (xb, bb), (xb, rb), (xa, ra)]), 0.154, FOOT_HW))
    return prims


def dynamic_prims(st):
    """World-space primitives that change shape with t (bellows)."""
    f = st["frames"]["strut_rod"]
    b0, b1 = st["bellows"]
    out = {"bellows": [("bellows", [to_world(f, p) for p in rect(-R_BELLOWS, R_BELLOWS, b0, b1)], 0.0, R_BELLOWS)]}
    return out


_PRIMS = body_prims()


def world_prims(st):
    out = {}
    for body, items in _PRIMS.items():
        frame = st["frames"].get(body, (0.0, 0.0, 0.0))
        out[body] = [(n, [to_world(frame, p) for p in poly], y0, y1) for n, poly, y0, y1 in items]
    out.update(dynamic_prims(st))
    return out


def mount_nodes(count):
    r, a0, _ = MOUNTS[count]
    n = 1 if count == 1 else count
    return [(r * math.cos(math.radians(a0 + 360.0 * i / n)), r * math.sin(math.radians(a0 + 360.0 * i / n)))
            for i in range(n)]


def node_id(count, index):
    """B9PartSwitch-safe stack node id without underscores: eng1a, eng2a, eng2b ..."""
    return f"eng{count}{'abcd'[index]}"
