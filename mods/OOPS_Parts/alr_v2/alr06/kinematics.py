"""ALR-06 'Surveyor' (0.625 m) closed-form kinematics. Pure Python, no bpy.

Leg frame (Blender axes): +X radially outward, +Y tangential, +Z up/nose. Metres, radians
internally, degrees at the API edge. Angles about +Y run from +Z toward +X, so
``rot_y(theta)`` maps local +Z onto the leg axis (hinge A -> ankle P).

Timeline: t=0 stowed (0 deg) | 0.70 wide (120 deg from +Z = 60 from -Z)
          | 1.00 nominal full deploy (134 from +Z = 46 from -Z).
"""

from __future__ import annotations

import math

# --- hull / reference envelopes -------------------------------------------------------
R_TANK = 0.3125
TANK_TOP = 0.620
NODE_H = 0.010
SPARK_Z = -0.400
ANT_Z = -0.282

# --- shared 3/4/6 leg layout ----------------------------------------------------------
LEG_AZIMUTHS = (0, 60, 90, 120, 180, 240, 270, 300)
LEG_SETS = {3: (0, 120, 240), 4: (0, 90, 180, 270), 6: (0, 60, 120, 180, 240, 300)}

# --- main leg -------------------------------------------------------------------------
A = (R_TANK + 0.036, 0.0, 0.022)  # main hinge pin
L_STOWED = 0.380
L_DEPLOYED = 0.620
TUBE_R = 0.0170
TUBE_STEP_R = 0.0188
NUT_R = 0.0210
TUBE_START = 0.0235
TUBE_BORE_FLOOR = 0.028
TUBE_END = 0.320
NUT_SPAN = (0.286, 0.310)
PISTON_R = 0.0095
PISTON_LEN = 0.341  # ankle P -> buried rod tip

# --- twin V-braces --------------------------------------------------------------------
PHI_B_DEG = 19.0
R_B = R_TANK + 0.027
Z_B = 0.018
B_Y = R_B * math.sin(math.radians(PHI_B_DEG))
B_X = R_B * math.cos(math.radians(PHI_B_DEG))
S_Q = 0.029  # ankle ear pin, distance back up the leg from P
Y_Q = 0.0245  # ankle ear pin, lateral offset
SLEEVE_R = 0.0080
SLEEVE_SHOULDER = 0.020
SLEEVE_COLLAR_R = 0.0108
SLEEVE_COLLAR_SPAN = (0.2988, 0.3228)
SLEEVE_BORE_FLOOR = 0.023
SLEEVE_END = 0.3228
BRACE_ROD_R = 0.00525
BRACE_ROD_LEN = 0.3323
EYE_R = 0.0090
EYE_HALF_W = 0.0045

# --- footpad (origin = ankle ball centre, local +Z = dish top normal) ------------------
PAD_R = 0.0520
PAD_DROP = 0.031  # ball centre -> contact sole
PAD_RIM_Z = -0.0185
BALL_R = 0.0090

T_WIDE, T_NOMINAL = 0.70, 1.00
THETA_WIDE, THETA_NOMINAL = 120.0, 134.0  # leg axis from +Z (60 / 46 deg from -Z)
ENGAGE_MIN = 0.035
BOTTOM_MIN = 0.010

PART_GROUPS = (
    "Lugs",
    "UpperTube",
    "InnerPiston",
    "AnkleGimbal",
    "BraceSleeve_L",
    "BraceSleeve_R",
    "BraceRod_L",
    "BraceRod_R",
)


# --- small vector kit -----------------------------------------------------------------
def add(a, b):
    return (a[0] + b[0], a[1] + b[1], a[2] + b[2])


def sub(a, b):
    return (a[0] - b[0], a[1] - b[1], a[2] - b[2])


def mul(a, k):
    return (a[0] * k, a[1] * k, a[2] * k)


def dot(a, b):
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def cross(a, b):
    return (
        a[1] * b[2] - a[2] * b[1],
        a[2] * b[0] - a[0] * b[2],
        a[0] * b[1] - a[1] * b[0],
    )


def norm(a):
    return math.sqrt(dot(a, a))


def unit(a):
    return mul(a, 1.0 / norm(a))


def rot_y(a):
    c, s = math.cos(a), math.sin(a)
    return ((c, 0.0, s), (0.0, 1.0, 0.0), (-s, 0.0, c))


def rot_z(a):
    c, s = math.cos(a), math.sin(a)
    return ((c, -s, 0.0), (s, c, 0.0), (0.0, 0.0, 1.0))


def apply(m, v):
    return (dot(m[0], v), dot(m[1], v), dot(m[2], v))


def matmul(a, b):
    cols = list(zip(*b, strict=True))
    return tuple(tuple(dot(r, c) for c in cols) for r in a)


def quat_from_matrix(m):
    """(w, x, y, z) from a proper rotation matrix."""
    tr = m[0][0] + m[1][1] + m[2][2]
    if tr > 0:
        s = math.sqrt(tr + 1.0) * 2
        return (
            s / 4,
            (m[2][1] - m[1][2]) / s,
            (m[0][2] - m[2][0]) / s,
            (m[1][0] - m[0][1]) / s,
        )
    i = max(range(3), key=lambda k: m[k][k])
    j, k = (i + 1) % 3, (i + 2) % 3
    s = math.sqrt(1.0 + m[i][i] - m[j][j] - m[k][k]) * 2
    q = [0.0] * 4
    q[0] = (m[k][j] - m[j][k]) / s
    q[1 + i] = s / 4
    q[1 + j] = (m[j][i] + m[i][j]) / s
    q[1 + k] = (m[k][i] + m[i][k]) / s
    if q[0] < 0:
        q = [-c for c in q]
    return tuple(q)


def matrix_from_quat(q):
    w, x, y, z = q
    return (
        (1 - 2 * (y * y + z * z), 2 * (x * y - w * z), 2 * (x * z + w * y)),
        (2 * (x * y + w * z), 1 - 2 * (x * x + z * z), 2 * (y * z - w * x)),
        (2 * (x * z - w * y), 2 * (y * z + w * x), 1 - 2 * (x * x + y * y)),
    )


# --- Blender -> Unity -------------------------------------------------------------------
def to_unity(v):
    return (v[0], v[2], v[1])


def quat_to_unity(q):
    """Swapping Y/Z is a reflection, so the rotation axis is swapped AND negated."""
    w, x, y, z = q
    return (w, -x, -z, -y)


# --- timeline ---------------------------------------------------------------------------
def _hermite(t, t0, t1, p0, p1, m0, m1):
    h = t1 - t0
    s = min(1.0, max(0.0, (t - t0) / h))
    s2, s3 = s * s, s * s * s
    return (
        (2 * s3 - 3 * s2 + 1) * p0
        + (s3 - 2 * s2 + s) * h * m0
        + (3 * s2 - 2 * s3) * p1
        + (s3 - s2) * h * m1
    )


def leg_angle_deg(t):
    """Leg axis angle from +Z (0 stowed -> 120 wide -> 134 nominal). C1 and monotonic."""
    if t <= T_WIDE:
        return _hermite(t, 0.0, T_WIDE, 0.0, THETA_WIDE, 0.0, 60.0)
    return _hermite(t, T_WIDE, T_NOMINAL, THETA_WIDE, THETA_NOMINAL, 60.0, 30.0)


def stance_deg(t):
    """Leg angle from -Z (ground normal)."""
    return 180.0 - leg_angle_deg(t)


def leg_length(t):
    return _hermite(t, 0.0, T_WIDE, L_STOWED, L_DEPLOYED, 0.0, 0.0)


def pad_angle_deg(t):
    """Dish-top normal angle from +Z toward +X.

    Runs 90 (outward) -> 360 (up), NOT 90 -> 0: relative to the leg the short way would
    drag the dish through the piston rod. This way it rolls 150 deg around the free tip.
    """
    return _hermite(t, 0.0, T_WIDE, 90.0, 360.0, 0.0, 0.0)


def leg_axis(t):
    a = math.radians(leg_angle_deg(t))
    return (math.sin(a), 0.0, math.cos(a))


def ankle(t):
    return add(A, mul(leg_axis(t), leg_length(t)))


def brace_ends(t, side):
    """Upper lug pin B and lower ankle-ear pin Q. side = +1 (L, +Y) or -1 (R, -Y)."""
    q = add(A, mul(leg_axis(t), leg_length(t) - S_Q))
    return (B_X, side * B_Y, Z_B), (q[0], side * Y_Q, q[2])


def brace_length(t):
    b, q = brace_ends(t, 1)
    return norm(sub(q, b))


def _brace_matrix(b, q):
    z = unit(sub(q, b))
    y = unit(sub((0.0, 1.0, 0.0), mul(z, z[1])))
    x = cross(y, z)
    return tuple(zip(x, y, z, strict=True))


def pose(t):
    """{group: (origin, 3x3 rotation, quaternion wxyz)} in the leg frame."""
    t = min(1.0, max(0.0, t))
    th = math.radians(leg_angle_deg(t))
    ph = math.radians(pad_angle_deg(t))
    p = ankle(t)
    ident = ((1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0))
    q_leg = (math.cos(th / 2), 0.0, math.sin(th / 2), 0.0)
    out = {
        "Lugs": ((0.0, 0.0, 0.0), ident, (1.0, 0.0, 0.0, 0.0)),
        "UpperTube": (A, rot_y(th), q_leg),
        "InnerPiston": (p, rot_y(th), q_leg),
        "AnkleGimbal": (p, rot_y(ph), (math.cos(ph / 2), 0.0, math.sin(ph / 2), 0.0)),
    }
    for tag, side in (("L", 1), ("R", -1)):
        b, q = brace_ends(t, side)
        m = _brace_matrix(b, q)
        quat = quat_from_matrix(m)
        out["BraceSleeve_" + tag] = (b, m, quat)
        out["BraceRod_" + tag] = (q, m, quat)
    return out


def telescope(t):
    """Rod-in-sleeve engagement and bottom-out margins (m) for leg and brace."""
    leg_tip = leg_length(t) - PISTON_LEN
    brace_tip = brace_length(t) - BRACE_ROD_LEN
    return {
        "leg_engage": TUBE_END - leg_tip,
        "leg_bottom": leg_tip - TUBE_BORE_FLOOR,
        "brace_engage": SLEEVE_END - brace_tip,
        "brace_bottom": brace_tip - SLEEVE_BORE_FLOOR,
    }


def sole_z(t):
    """Lowest point of the contact sole for a level pad (t >= T_WIDE)."""
    return ankle(t)[2] - PAD_DROP


# --- clearance helpers ------------------------------------------------------------------
def seg_seg(p1, q1, p2, q2):
    """Minimum distance between two 3D segments."""
    d1, d2, r = sub(q1, p1), sub(q2, p2), sub(p1, p2)
    a, e, f = dot(d1, d1), dot(d2, d2), dot(d2, r)
    b, c = dot(d1, d2), dot(d1, r)
    den = a * e - b * b
    s = min(1.0, max(0.0, (b * f - c * e) / den)) if den > 1e-15 else 0.0
    u = (b * s + f) / e
    if u < 0.0:
        u, s = 0.0, min(1.0, max(0.0, -c / a))
    elif u > 1.0:
        u, s = 1.0, min(1.0, max(0.0, (b - c) / a))
    return norm(sub(add(p1, mul(d1, s)), add(p2, mul(d2, u))))


def point_seg(p, a, b):
    d = sub(b, a)
    s = min(1.0, max(0.0, dot(sub(p, a), d) / dot(d, d)))
    return norm(sub(p, add(a, mul(d, s))))


def point_cylinder(p, radius, z0, z1):
    """Signed distance from a point to a solid Z cylinder (negative = inside)."""
    dr = math.hypot(p[0], p[1]) - radius
    dz = max(z0 - p[2], p[2] - z1)
    if dr <= 0 and dz <= 0:
        return max(dr, dz)
    return math.hypot(max(dr, 0.0), max(dz, 0.0))


def capsules(t):
    """{name: (p0, p1, r)} bounding every slender moving member, in the leg frame.

    Axial ends are pulled in by the radius so the round caps end where the metal does.
    """
    d, ln = leg_axis(t), leg_length(t)

    def on_leg(s):
        return add(A, mul(d, s))

    out = {
        "barrel": (on_leg(TUBE_START + TUBE_STEP_R), on_leg(NUT_SPAN[1]), TUBE_STEP_R),
        "gland_nut": (on_leg(NUT_SPAN[0]), on_leg(NUT_SPAN[1]), NUT_R),
        "piston": (on_leg(ln - PISTON_LEN + PISTON_R), on_leg(ln - 0.050 - PISTON_R), PISTON_R),
    }
    for tag, side in (("L", 1), ("R", -1)):
        b, q = brace_ends(t, side)
        u, n = unit(sub(q, b)), brace_length(t)

        def on_b(s, b=b, u=u):
            return add(b, mul(u, s))

        c0, c1 = SLEEVE_COLLAR_SPAN
        out["sleeve_" + tag] = (on_b(SLEEVE_SHOULDER + SLEEVE_R), on_b(SLEEVE_END - SLEEVE_R), SLEEVE_R)
        out["collar_" + tag] = (on_b(c0), on_b(c1), SLEEVE_COLLAR_R)
        out["rod_" + tag] = (on_b(n - BRACE_ROD_LEN), on_b(n - 0.008), BRACE_ROD_R)
    return out


def place(v, azimuth_deg):
    """Leg frame -> part frame for the leg root at the given azimuth."""
    return apply(rot_z(math.radians(azimuth_deg)), v)
