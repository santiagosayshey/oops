"""ALR-37 'Intrepid' (3.75 m) parametric dimensions + closed-form kinematics.

Pure Python, zero bpy. Metres / degrees.

Leg-plane frame (inside every Leg_XXX root): +X = radial outward (r), +Y = tangential,
+Z = up / nose. Every part transform is (r, z, rot_y_deg); a positive rotation about +Y maps
local +Z to (sin a, cos a) and local +X to (cos a, -sin a) in (r, z).

deploy_frac: 0.0 = Stowed, 1.0 = Deployed (REST pose = 1.0).
"""
import math

# ------------------------------------------------------------------ tank / collar
D = 3.750
R = D / 2.0
H_TANK = 3.450
H_REF_UPPER = 3.500             # reference tank above H_TANK (render only)
Z_COLLAR_TOP = 0.870
Z_TANK_BOT = 0.862
R_COLLAR_MAX = 1.918
R_BULKHEAD = 1.750
Z_BULKHEAD = 0.100              # recessed engine plate plane above the rim

# collar recess behind each leg root (lets the deep root stow inboard of the collar skin)
R_RECESS_FLOOR = 1.810
Z_RECESS_BOT = 0.112
RECESS_HALF_W = 0.350

# flush recessed upper pusher pocket (cut INTO the shell), sill sloped down and outward
R_POCKET_FLOOR = 1.370
Z_POCKET_BOT = 1.460            # sill height at the tank skin
Z_POCKET_BOT_IN = 1.680         # sill height at the pocket floor
Z_POCKET_TOP = 3.290
POCKET_HALF_W = 0.250
POCKET_CORNER_R = 0.070

# ------------------------------------------------------------------ box beam
# Beam-local frame: origin = hinge, +Z = toward tip (s), +X = OUTER face when stowed
# (lower/thermal face when deployed), -X = inner face (upper face when deployed).
HINGE = (2.075, 0.380)
L_LEG = 2.750                   # hinge -> centre of the rounded white tip, along s
S_ANKLE = 3.050                 # hinge -> ankle pin, carried by the dark tongue
THETA_DEPLOYED = 128.0          # from +Z; stance = 52 deg from -Z
X_OUT = 0.240                   # constant outer spine offset
ROOT_DEPTH = 0.480
TIP_DEPTH = 0.330
ROOT_CAP_R = ROOT_DEPTH / 2.0
TIP_CAP_R = TIP_DEPTH / 2.0
ANKLE_X = X_OUT - TIP_CAP_R     # ankle offset toward the outer spine
S_TIP_FLAT = L_LEG - 0.250      # constant tip depth from here to the ankle
S_KNEE, X_KNEE = 0.460, -0.180  # inner face steps outboard here to pass the tank skin
W_ROOT = 0.640
W_TIP = 0.440

S_ATTACH = 1.180                # pusher pin along the beam
PIN_DEPTH = 0.060               # pin below the inner face
SADDLE_S = (0.820, 2.060)
SADDLE_STEP_S = 1.530           # saddle is wide for the barrel gland up to here
SADDLE_DEPTH = 0.205
SADDLE_HALF_W = 0.196
SADDLE_HALF_W2 = 0.174

WEB_RECESS = 0.040              # side web pocket depth
SPINE_GROOVE = 0.018

EAR_IN = 0.353                  # lower yoke ear tangential span
EAR_OUT = 0.440
EAR_R = 0.185
YOKE_Z = (0.110, 0.740)

# ------------------------------------------------------------------ pusher
P_UPPER = (1.580, 3.100)
LUG_R = 0.100
LUG_IN, LUG_OUT = 0.090, 0.150
EYE_R_UP, EYE_HW_UP = 0.095, 0.082
EYE_R_LO, EYE_HW_LO = 0.090, 0.084
BARREL_R, BARREL_BORE, BARREL_GLAND_R = 0.160, 0.130, 0.182
MID_R, MID_BORE, MID_GLAND_R = 0.124, 0.094, 0.143
ROD_R = 0.088
BARREL_U0 = 0.150               # barrel cap start (from the upper pin)
BORE_U0 = 0.185                 # bore bottom
BARREL_U1 = 1.385               # barrel mouth
MID_U0_STOWED = 0.200           # mid-stage base, stowed
MID_LEN = 1.282
MID_GLAND_LEN = 0.085
MID_PLUG = 0.030
ROD_CUSHION = 0.015
HARDLINE_Y, HARDLINE_R = 0.192, 0.021
HARDLINE_CLAMP = 0.006          # clamp proud of the line
HARDLINE_U = (0.310, 1.110)

# ------------------------------------------------------------------ ankle tongue + skid-shoe
# Shoe-local frame: origin = ankle pin, +Z = deck normal, +X = toe (outward when deployed).
# Scaled-up ALR-25 skid-shoe: one rigid part on one pin.
H_ANKLE = 0.340                 # pin above the ground face
PAD_LEN, PAD_WID = 1.080, 0.600
FOOT_FLAT = 0.290               # half length of the flat centre
FOOT_RISE = 0.052               # ski-lip rise at toe and heel
FOOT_RISE_EXP = 1.6
FOOT_END_W = 0.70               # end width / centre width
SOLE_T = 0.036                  # rubber: lugs + backing pad
LUG_T = 0.018
DECK_T = 0.075                  # ground face -> recessed deck
RAIL_T = (0.126, 0.100)         # ground face -> cheek top, centre / lip ends
RAIL_W = 0.030

TONGUE_R, TONGUE_HW = 0.100, 0.125      # central knuckle on the leg tip
TONGUE_ROOT = (2.790, 0.135)    # (s, half depth) where it is buried in the white tip
WIPER_Y = 0.136                 # elastomer wiper ring face
PAD_EAR_Y = (0.140, 0.196)      # twin clevis ears
PAD_EAR_R = 0.105
PAD_EAR_BASE = 0.215            # half length at the deck
PAD_BOSS_Y, PAD_NUT_Y = 0.213, 0.240
ANKLE_PIN_R = 0.048
SADDLE_WEB = (0.050, 0.032, -0.150)     # cross web between the ears: base / top half, top z

# ------------------------------------------------------------------ schedule
T_LEVEL = 0.85                  # footpad dead level for deploy >= T_LEVEL
PAD_RAMP = 0.25                 # share of the shoe rotation spent on each ease
LEG_RAMP = 0.25                 # same for the leg swing

# ------------------------------------------------------------------ leg layouts
AZIMUTHS = (0, 60, 90, 120, 180, 240, 270, 300)
LEG_LAYOUTS = {3: (0, 120, 240), 4: (0, 90, 180, 270), 6: (0, 60, 120, 180, 240, 300)}
DEFAULT_LEGS = 4

# ------------------------------------------------------------------ engine mounts
def _ring(n, rho, a0=0.0):
    return tuple((rho * math.cos(math.radians(a0 + 360.0 * i / n)),
                  rho * math.sin(math.radians(a0 + 360.0 * i / n))) for i in range(n))


# nodes + largest validated bell OD; "bells" lists every OD the test checks.
ENGINE_MOUNTS = {
    "1x": {"nodes": ((0.0, 0.0),), "bells": (3.75, 2.50)},
    "3x": {"nodes": _ring(3, 0.960, 90.0), "bells": (1.64, 1.25, 1.214)},
    "4x": {"nodes": _ring(4, 1.060, 45.0), "bells": (1.47, 1.25, 1.214)},
    "5x": {"nodes": ((0.0, 0.0),) + _ring(4, 1.240, 0.0), "bells": (1.214,)},
    "7x": {"nodes": ((0.0, 0.0),) + _ring(6, 1.240, 0.0), "bells": (1.214,)},
}
NODE_SIZE = {"1x": 3, "3x": 2, "4x": 2, "5x": 1, "7x": 1}
INTERSTAGE_NODE = (0.0, 0.0, 0.0)
VECTOR_LEN, VECTOR_OD = 1.600, 1.214       # live ReStock KS-25: node to exit, bell OD
VECTOR_CAN_R = 0.604                       # its 1.25 m mount can, which straddles the attach plane

# ------------------------------------------------------------------ aft bay hardware
# Every solid is closed. z falls toward the engines: floor 0.100, web caps 0.049, hubs 0.045, cup lips 0.040.
Z_SLAB_TOP = 0.145              # 45 mm structural bulkhead slab
R_SLAB = 1.760                  # its edge is buried in the collar wall
Z_ENGINE = 0.040                # engine attach plane = titanium cup lip
Z_BURY = 0.106                  # hardware roots end inside the slab
CUP_FLOOR = 0.096               # dark cup floor at its centre

# (r, z) profiles from the axis outward; revolved profiles are closed over Z_BURY
CUP_S = ((0.0, CUP_FLOOR), (0.236, 0.094), (0.288, Z_ENGINE), (0.338, Z_ENGINE), (0.354, 0.068), (0.394, 0.070), (0.404, Z_BURY))
CUP_L = ((0.0, CUP_FLOOR), (0.340, 0.094), (0.396, Z_ENGINE), (0.466, Z_ENGINE), (0.486, 0.068), (0.546, 0.070), (0.558, Z_BURY))
HUB_3 = ((0.0, 0.056), (0.168, 0.056), (0.180, 0.045), (0.318, 0.045), (0.334, 0.066), (0.372, 0.068), (0.382, Z_BURY))
HUB_4 = ((0.0, 0.043), (0.110, 0.048), (0.210, 0.064), (0.282, 0.088), (0.300, 0.045), (0.372, 0.045), (0.386, 0.068), (0.398, Z_BURY))
HUB_RING = ((0.600, Z_BURY), (0.610, 0.045), (0.690, 0.045), (0.700, Z_BURY))                       # 5x / 7x
RING_1 = ((0.736, Z_BURY), (0.748, 0.052), (0.760, Z_ENGINE), (0.880, Z_ENGINE), (0.892, 0.052), (0.896, 0.070), (0.960, 0.072),
          (0.970, Z_BURY))
LINER = ((1.754, 0.006), (1.714, 0.008), (1.714, 0.024), (1.740, 0.028), (1.740, 0.104), (1.754, 0.104))   # waffle skirt + hoop
STRINGER = (1.704, 1.744, 0.008, 0.012, 0.103)      # r0, r1, half width, z0, z1
STRINGERS = 48
# half sections (|y|, z), root to cap
WEB = ((0.050, Z_BURY), (0.050, 0.090), (0.018, 0.084), (0.018, 0.061), (0.044, 0.056), (0.044, 0.049))
BOX_WEB = ((0.100, Z_BURY), (0.100, 0.055), (0.094, 0.049), (0.070, 0.049), (0.064, 0.078))
R_WEB_OUT = 1.746
WEB_IN = {"1x": 0.940, "3x": 0.310, "4x": 0.310, "5x": 0.680, "7x": 0.680}
WEB_AZ = {"1x": (0, 90, 180, 270), "3x": (30, 150, 270), "4x": (0, 90, 180, 270), "5x": (45, 135, 225, 315),
          "7x": (30, 90, 150, 210, 270, 330)}
WEB_FOOT = (1.600, 0.050, 0.074, 0.062)             # skirt gusset: start r, half width in / out, z
LINE = (0.092, 0.082, 0.014)                        # propellant manifold: y offset, z, radius
LINE_IN = {"3x": 0.360, "4x": 0.360, "5x": 0.690}
CUP = {"3x": CUP_L, "4x": CUP_L, "5x": CUP_S, "7x": CUP_S}
HUB = {"1x": RING_1, "3x": HUB_3, "4x": HUB_4, "5x": HUB_RING, "7x": HUB_RING}


def bay_clearances(name):
    """Plan-view gaps (m) between the separate solids of one mount and its engines."""
    cup, hub = CUP.get(name), HUB[name]
    half = max(y for y, _ in (BOX_WEB if name == "1x" else WEB))
    pitch = math.radians(360.0 / STRINGERS)
    az = min(abs((a - (k + 0.5) * 360.0 / STRINGERS + 180.0) % 360.0 - 180.0) for a in WEB_AZ[name] for k in range(STRINGERS))
    out = {"web_stringer": STRINGER[0] * math.sin(math.radians(az)) - STRINGER[2] - half,
           "stringer_stringer": STRINGER[0] * pitch - 2 * STRINGER[2]}
    if not cup:
        return out
    rc, nodes = cup[-1][0], ENGINE_MOUNTS[name]["nodes"]
    ring = [n for n in nodes if math.hypot(*n) > 0.1]
    out["cup_cup"] = min(math.dist(a, b) for i, a in enumerate(nodes) for b in nodes[:i]) - 2 * rc
    out["cup_hub"] = math.hypot(*ring[0]) - rc - hub[-1][0]
    if len(ring) < len(nodes):
        out["center_cup_hub"] = hub[0][0] - rc
    out["cup_skirt"] = STRINGER[0] - math.hypot(*ring[0]) - rc
    reach = {1: half, -1: half}
    if name in LINE_IN:
        reach[1] = LINE[0] + 0.022
    side = 1e9
    for a in WEB_AZ[name]:
        c, s = math.cos(math.radians(a)), math.sin(math.radians(a))
        for x, y in ring:
            u, v = x * c + y * s, y * c - x * s
            if u > 0:
                side = min(side, abs(v) - rc - reach[1 if v > 0 else -1])
    out["cup_web"] = side
    return out


# ================================================================== profiles
def beam_inner_x(s):
    """Inner-face offset: root -> knee -> gentle taper -> parallel over the tip."""
    if s <= S_KNEE:
        return -ROOT_CAP_R + (X_KNEE + ROOT_CAP_R) * s / S_KNEE
    x_tip = X_OUT - TIP_DEPTH
    return X_KNEE + (x_tip - X_KNEE) * (min(s, S_TIP_FLAT) - S_KNEE) / (S_TIP_FLAT - S_KNEE)


def beam_width(s):
    return W_ROOT + (W_TIP - W_ROOT) * s / L_LEG


def _arc(cx, cz, rad, a0, a1, n):
    return [(cx + rad * math.cos(math.radians(a0 + (a1 - a0) * i / n)),
             cz + rad * math.sin(math.radians(a0 + (a1 - a0) * i / n))) for i in range(n + 1)]


def beam_profile(n=12):
    """Outer side profile (x, s), CCW: root cap -> outer face -> tip cap -> inner face."""
    return (_arc(0.0, 0.0, ROOT_CAP_R, 180.0, 360.0, n)
            + _arc(ANKLE_X, L_LEG, TIP_CAP_R, 0.0, 180.0, n)
            + [(ANKLE_X - TIP_CAP_R, S_TIP_FLAT), (X_KNEE, S_KNEE)])


def beam_profile_center():
    """Section at y = 0 with the pusher saddle removed (CCW)."""
    s0, s1 = SADDLE_S
    return (_arc(0.0, 0.0, ROOT_CAP_R, 180.0, 360.0, 12)
            + _arc(ANKLE_X, L_LEG, TIP_CAP_R, 0.0, 180.0, 12)
            + [(beam_inner_x(S_TIP_FLAT), S_TIP_FLAT),
               (beam_inner_x(s1), s1), (beam_inner_x(s1) + SADDLE_DEPTH, s1),
               (beam_inner_x(s0) + SADDLE_DEPTH, s0), (beam_inner_x(s0), s0), (X_KNEE, S_KNEE)])


# ------------------------------------------------------------------ skid-shoe profile
def _lip(x):
    return max(0.0, (abs(x) - FOOT_FLAT) / (PAD_LEN / 2 - FOOT_FLAT))


def foot_half_width(x):
    return PAD_WID / 2 * (1.0 - (1.0 - FOOT_END_W) * _lip(x) ** 2)


def foot_profile(x):
    """(ground face, deck, cheek top) heights in shoe-local z at station x."""
    k = _lip(x)
    base = -H_ANKLE + FOOT_RISE * k ** FOOT_RISE_EXP
    return base, base + DECK_T, base + RAIL_T[0] + (RAIL_T[1] - RAIL_T[0]) * k


def foot_stations(n=5):
    half = PAD_LEN / 2
    side = [FOOT_FLAT + (half - FOOT_FLAT) * i / n for i in range(n + 1)]
    return [-x for x in reversed(side)] + side


def lip_angle():
    """Ski-lip tip angle, degrees."""
    return math.degrees(math.atan(FOOT_RISE * FOOT_RISE_EXP / (PAD_LEN / 2 - FOOT_FLAT)))


def pad_ear_poly(n=20, inset=0.0):
    """Clevis ear side profile (x, z), CCW: base at the deck, round boss at the pin."""
    base, rad = PAD_EAR_BASE - inset, PAD_EAR_R - inset
    zb = -H_ANKLE + DECK_T - 0.005
    d = math.hypot(base, zb)
    a = math.degrees(math.atan2(zb, base)) + math.degrees(math.acos(rad / d))
    return [(-base, zb), (base, zb)] + _arc(0.0, 0.0, rad, a, 180.0 - a, n)


def tongue_poly(n=16):
    """Ankle tongue side profile in beam-local (x, s), CCW."""
    s0, h = TONGUE_ROOT
    return [(ANKLE_X - h, s0), (ANKLE_X + h, s0)] + _arc(ANKLE_X, S_ANKLE, TONGUE_R, 0.0, 180.0, n)


ATTACH_LOCAL = (beam_inner_x(S_ATTACH) + PIN_DEPTH, S_ATTACH)


# ================================================================== pose solver
def xf(pose, pt):
    """(r, z, rot) applied to a local (x, z) point -> leg-plane (r, z)."""
    r, z, a = pose
    c, s = math.cos(math.radians(a)), math.sin(math.radians(a))
    return (r + pt[0] * c + pt[1] * s, z - pt[0] * s + pt[1] * c)


def _ease(x, ramp):
    """Trapezoidal-velocity ease: the lowest peak rate for a given soft start and stop."""
    x = min(1.0, max(0.0, x))
    v = 1.0 / (1.0 - ramp)
    if x < ramp:
        return 0.5 * v * x * x / ramp
    if x > 1.0 - ramp:
        return 1.0 - 0.5 * v * (1.0 - x) ** 2 / ramp
    return v * (x - 0.5 * ramp)


def leg_angle(t):
    """Beam angle from +Z, near-constant rate with soft ends."""
    return THETA_DEPLOYED * _ease(t, LEG_RAMP)


def pad_angle(t):
    """World shoe angle: one direct turn, -90 stowed (sole +r) -> 0 level at T_LEVEL."""
    return -90.0 * (1.0 - _ease(t / T_LEVEL, PAD_RAMP))


def _pin_distance(t):
    ax, az = xf((HINGE[0], HINGE[1], leg_angle(t)), ATTACH_LOCAL)
    return math.hypot(ax - P_UPPER[0], az - P_UPPER[1])


L_STOWED = _pin_distance(0.0)
L_DEPLOYED = _pin_distance(1.0)
ROD_U0_STOWED = MID_U0_STOWED + MID_PLUG + ROD_CUSHION
ROD_LEN = L_STOWED - ROD_U0_STOWED     # rod base -> lower pin


def solve_pose(deploy_frac):
    """Closed-form transforms (r, z, rot_y_deg) of every moving part.

    Pusher parts: local +Z runs from the upper trunnion toward the lower pin.
    Footpad: rigid on the single ankle pin; 0 deployed -> -90 stowed (sole +r, toe up), which is
    only 52 -> 90 deg of ankle bend relative to the leg.
    """
    t = min(1.0, max(0.0, float(deploy_frac)))
    theta = leg_angle(t)
    leg = (HINGE[0], HINGE[1], theta)
    lower = xf(leg, ATTACH_LOCAL)
    dr, dz = lower[0] - P_UPPER[0], lower[1] - P_UPPER[1]
    length = math.hypot(dr, dz)
    alpha = math.degrees(math.atan2(dr, dz))
    stroke = length - L_STOWED
    outer = (P_UPPER[0], P_UPPER[1], alpha)
    mid_u, rod_u = MID_U0_STOWED + 0.5 * stroke, ROD_U0_STOWED + stroke

    pin = xf(leg, (ANKLE_X, S_ANKLE))
    psi = pad_angle(t)
    return {
        "PrimaryLeg": leg,
        "Pusher_Outer": outer,
        "Pusher_Mid": xf(outer, (0.0, mid_u)) + (alpha,),
        "Pusher_Rod": xf(outer, (0.0, rod_u)) + (alpha,),
        "Footpad": pin + (psi,),
        "theta": theta, "bend": psi - (theta - 180.0), "pusher_len": length,
        "mid_u": mid_u, "rod_u": rod_u, "lower_pin": lower, "ankle": pin,
    }


def z_ground():
    return solve_pose(1.0)["ankle"][1] - H_ANKLE


def footprint_diameter():
    """Tip-to-tip diameter over opposing deployed pads."""
    return 2.0 * (solve_pose(1.0)["ankle"][0] + PAD_LEN / 2.0)


def phase_name(t):
    if t >= 0.999:
        return "Deployed"
    if t <= 0.001:
        return "Stowed"
    return "Skid-shoe level" if t >= T_LEVEL else "Leg fold"


# ================================================================== 2D geometry
def _seg_pt(p, a, b):
    vx, vz = b[0] - a[0], b[1] - a[1]
    q = vx * vx + vz * vz
    k = 0.0 if q == 0.0 else max(0.0, min(1.0, ((p[0] - a[0]) * vx + (p[1] - a[1]) * vz) / q))
    return math.hypot(p[0] - a[0] - k * vx, p[1] - a[1] - k * vz)


def _cross(a, b, c):
    return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])


def _seg_hit(a, b, c, d):
    return (_cross(a, b, c) * _cross(a, b, d) < 0.0) and (_cross(c, d, a) * _cross(c, d, b) < 0.0)


def _inside(p, poly):
    hit = False
    for i, a in enumerate(poly):
        b = poly[i - 1]
        if (a[1] > p[1]) != (b[1] > p[1]):
            if p[0] < (b[0] - a[0]) * (p[1] - a[1]) / (b[1] - a[1]) + a[0]:
                hit = not hit
    return hit


def poly_gap(pa, pb):
    """Gap between two simple polygons; -1.0 if they intersect or nest."""
    if _inside(pa[0], pb) or _inside(pb[0], pa):
        return -1.0
    best = 1e9
    for i, a1 in enumerate(pa):
        a0 = pa[i - 1]
        for j, b1 in enumerate(pb):
            b0 = pb[j - 1]
            if _seg_hit(a0, a1, b0, b1):
                return -1.0
            best = min(best, _seg_pt(a0, b0, b1), _seg_pt(b0, a0, a1))
    return best


def _rect(x0, x1, z0, z1):
    return [(x0, z0), (x1, z0), (x1, z1), (x0, z1)]


def _disc(rad, n=24):
    return _arc(0.0, 0.0, rad, 0.0, 360.0 - 360.0 / n, n - 1)


TANK_SECTION = [(1.2, Z_TANK_BOT), (R, Z_TANK_BOT), (R, Z_POCKET_BOT),
                (R_POCKET_FLOOR, Z_POCKET_BOT_IN), (R_POCKET_FLOOR, Z_POCKET_TOP),
                (R, Z_POCKET_TOP), (R, H_TANK + H_REF_UPPER), (1.2, H_TANK + H_REF_UPPER)]
SILL_SECTION = [(1.2, Z_TANK_BOT), (R, Z_TANK_BOT), (R, Z_POCKET_BOT),
                (R_POCKET_FLOOR, Z_POCKET_BOT_IN), (1.2, Z_POCKET_BOT_IN)]
TANK_SOLID = _rect(1.2, R, Z_TANK_BOT, H_TANK + H_REF_UPPER)
COLLAR_SECTION = [(1.2, 0.0), (R_COLLAR_MAX, 0.0), (R_COLLAR_MAX, Z_RECESS_BOT),
                  (R_RECESS_FLOOR, Z_RECESS_BOT), (R_RECESS_FLOOR, Z_COLLAR_TOP), (1.2, Z_COLLAR_TOP)]
SHOE_SECTION = ([(x, foot_profile(x)[0]) for x in foot_stations()]
                + [(x, foot_profile(x)[2]) for x in reversed(foot_stations())])
EAR_SECTION = pad_ear_poly()
WEB_SECTION = [(-SADDLE_WEB[0], -H_ANKLE + DECK_T), (SADDLE_WEB[0], -H_ANKLE + DECK_T),
               (SADDLE_WEB[1], SADDLE_WEB[2]), (-SADDLE_WEB[1], SADDLE_WEB[2])]
ENGINE_SECTION = _rect(-1.0, 1.240 + VECTOR_OD / 2, Z_ENGINE - VECTOR_LEN, 0.0)


def _pusher_sections(p):
    out, mid, rod = p["Pusher_Outer"], p["Pusher_Mid"], p["Pusher_Rod"]
    return [
        [xf(out, q) for q in _disc(EYE_R_UP)],
        [xf(out, q) for q in _rect(-BARREL_GLAND_R, BARREL_GLAND_R, BARREL_U0, BARREL_U1)],
        [xf(mid, q) for q in _rect(-MID_GLAND_R, MID_GLAND_R, 0.0, MID_LEN)],
        [xf(rod, q) for q in _rect(-ROD_R, ROD_R, 0.0, ROD_LEN)],
        [xf(rod, (q[0], q[1] + ROD_LEN)) for q in _disc(EYE_R_LO)],
    ]


def clearances(t):
    """Every analytic gap (m) at one deploy fraction."""
    p = solve_pose(t)
    leg, pad = p["PrimaryLeg"], p["Footpad"]
    full = [xf(leg, q) for q in beam_profile()]
    center = [xf(leg, q) for q in beam_profile_center()]
    tongue = [xf(leg, q) for q in tongue_poly()]
    shoe, ears, web = ([xf(pad, q) for q in sec] for sec in (SHOE_SECTION, EAR_SECTION, WEB_SECTION))
    pusher = _pusher_sections(p)
    return {
        "beam_tank": poly_gap(full, TANK_SOLID),
        "beam_collar": poly_gap(full, COLLAR_SECTION),
        "pusher_beam": min(poly_gap(s, center) for s in pusher),
        "pusher_tank": min(poly_gap(s, TANK_SECTION) for s in pusher),
        "pusher_sill": min(poly_gap(s, SILL_SECTION) for s in pusher),
        "pad_tank": min(poly_gap(s, TANK_SOLID) for s in (shoe, ears)),
        "pad_collar": poly_gap(shoe, COLLAR_SECTION),
        "shoe_beam": poly_gap(shoe, full),
        "ears_beam": poly_gap(ears, full),
        "tongue_shoe": min(poly_gap(tongue, shoe), poly_gap(tongue, web)),
        "pad_pusher": min(poly_gap(a, b) for a in (shoe, ears) for b in pusher),
        "pad_engine": poly_gap(shoe, ENGINE_SECTION),
        "beam_engine": poly_gap(full, ENGINE_SECTION),
    }


def lateral_gaps():
    """Constant tangential (y) gaps between nested/side-by-side parts."""
    return {
        "beam_root_to_yoke_ear": EAR_IN - beam_width(-ROOT_CAP_R) / 2,
        "barrel_gland_to_saddle": SADDLE_HALF_W - BARREL_GLAND_R,
        "barrel_to_saddle_step": SADDLE_HALF_W2 - BARREL_R,
        "barrel_gland_to_pocket": POCKET_HALF_W - BARREL_GLAND_R,
        "hardline_to_pocket": POCKET_HALF_W - (HARDLINE_Y + HARDLINE_R + HARDLINE_CLAMP),
        "hardline_to_barrel": HARDLINE_Y - HARDLINE_R - BARREL_R,
        "upper_eye_to_lug": LUG_IN - EYE_HW_UP,
        "lower_eye_to_saddle": SADDLE_HALF_W - EYE_HW_LO,
        "tongue_to_clevis_ear": PAD_EAR_Y[0] - TONGUE_HW,
        "wiper_to_clevis_ear": PAD_EAR_Y[0] - WIPER_Y,
        "ear_to_recess_edge": EAR_IN - RECESS_HALF_W,
        "beam_root_to_recess": RECESS_HALF_W - beam_width(-ROOT_CAP_R) / 2,
        "mid_in_barrel": BARREL_BORE - MID_R,
        "rod_in_mid": MID_BORE - ROD_R,
        "saddle_wall_web": min(beam_width(SADDLE_STEP_S) / 2 - SADDLE_HALF_W,
                               beam_width(SADDLE_S[1]) / 2 - SADDLE_HALF_W2) - WEB_RECESS,
    }


def stage_margins(t):
    """Telescopic overlap and bottom-out margin of each nested stage."""
    p = solve_pose(t)
    mid0, rod0 = p["mid_u"], p["rod_u"]
    return {
        "mid_overlap": BARREL_U1 - mid0,
        "rod_overlap": mid0 + MID_LEN - rod0,
        "mid_bottom": mid0 - BORE_U0,
        "rod_bottom": rod0 - (mid0 + MID_PLUG),
        "mid_gland_to_barrel": mid0 + MID_LEN - MID_GLAND_LEN - BARREL_U1,
        "eye_to_mid": p["pusher_len"] - EYE_R_LO - (mid0 + MID_LEN),
    }


def z_min_hardware(t):
    """Lowest z of any leg / shoe / yoke / pusher geometry."""
    p = solve_pose(t)
    pts = [xf(p["PrimaryLeg"], q) for q in beam_profile()]
    pts += [xf(p["Footpad"], q) for q in SHOE_SECTION + EAR_SECTION]
    for s in _pusher_sections(p):
        pts += s
    return min(min(q[1] for q in pts), HINGE[1] - EAR_R, YOKE_Z[0])


def pad_hull_gap_3d(t):
    """True 3D gap of the full-width shoe (ground face and cheek tops) to the round hull."""
    pose = solve_pose(t)["Footpad"]
    best = 1e9
    for x in foot_stations():
        base, _, rail = foot_profile(x)
        for h in (base, rail):
            for g in (0.0, 0.25, 0.5, 0.75, 1.0):
                r, z = xf(pose, (x, h))
                if z > 0.0:
                    best = min(best, math.hypot(r, g * foot_half_width(x)) - (R if z > Z_COLLAR_TOP else R_COLLAR_MAX))
    return best


def stack_planes():
    """Parallel planes of overlapping sub-parts, for the coplanarity check.
    Values in one family belong to faces that overlap in the other two axes."""
    return {
        "shoe_z": [0.0, LUG_T - 0.003, LUG_T, SOLE_T - 0.003, SOLE_T, DECK_T - 0.005, DECK_T, DECK_T + 0.030, RAIL_T[1],
                   RAIL_T[0]],
        "collar_r": [R_RECESS_FLOOR, R, 1.895, R_COLLAR_MAX],
        "spine_x": [X_OUT, X_OUT - 0.0025, X_OUT - SPINE_GROOVE],
        "bulkhead_z": [0.0, 0.006, 0.012, Z_ENGINE, HUB_RING[1][1], WEB[-1][1], CUP_FLOOR, Z_BULKHEAD, Z_BURY, Z_SLAB_TOP],
        "skirt_r": [R_SLAB, LINER[0][0], R_BULKHEAD, R_WEB_OUT, LINER[3][0], LINER[1][0], STRINGER[0]],
        "tank_z": [Z_COLLAR_TOP, Z_TANK_BOT, H_TANK, H_TANK + 0.006],
    }


# ================================================================== engines / axes
def mount_metrics(name, bell):
    nodes = ENGINE_MOUNTS[name]["nodes"]
    gap = min((math.dist(a, b) - bell for i, a in enumerate(nodes) for b in nodes[:i]),
              default=float("inf"))
    return gap, max(math.hypot(*n) for n in nodes) + bell / 2.0


def nozzle_ground_clearance():
    return Z_ENGINE - VECTOR_LEN - z_ground()


def blender_to_unity(v):
    return (v[0], v[2], v[1])


def leg_to_world(azimuth_deg, r, y, z):
    a = math.radians(azimuth_deg)
    return (r * math.cos(a) - y * math.sin(a), r * math.sin(a) + y * math.cos(a), z)
