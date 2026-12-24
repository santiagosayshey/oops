"""Bay carriage, flush cylindrical door + cantilever carrier, CNC truss arm and the three nested shin stages."""
from __future__ import annotations

import math

import bmesh
import kinematics as K
from meshkit import IDX, Part, circle, prism_x, prism_y, prism_z


def carriage():
    p = Part("carriage")
    h, hh = K.HINGE_R, K.CARRIAGE_HH
    p.plate(K.rect(0.861 - h, 0.880 - h, -0.060, 0.060), 0.0, 0.225, "gunmetal")
    p.add(prism_x(circle(0, 0, 0.045, 10), 0.878 - h, 0.902 - h, "rail"), 0.004)   # circular bay lock boss
    p.add(prism_x(circle(0, 0, 0.020, 6), 0.900 - h, 0.906 - h, "pin"))
    p.plate(K.rect(0.896 - h, 0.922 - h, -hh, hh), 0.181, 0.290, "gunmetal", 0.005)
    p.plate(K.rect(0.864 - h, 0.900 - h, -0.110, 0.110), 0.2765, 0.2885, "gunmetal")
    web = K.hull([(-0.215, -0.066), (-0.215, 0.066), (-0.075, 0.018), (-0.075, -0.018)])
    p.plate(K.yoke_poly(), *K.YOKE_Y, "gunmetal", 0.004, [(web, K.YOKE_Y[1] - 0.007, 0.3)])
    p.plate(circle(0, 0, 0.026, 10), *K.HINGE_PIN_Y, "chrome", 0.003, pin=True)
    for s in (1, -1):
        for z in (-0.085, 0.085):
            p.bolt((0.922 - h, s * 0.253, z), (1, 0, 0), 0.012, 0.006)
    return p


def _arc_panel(r0, r1, hw, n):
    """Cross-section in (x, y) between two radii of the stowed OML cylinder, hinge-relative."""
    def side(r):
        a = math.asin(hw / r)
        return [(r * math.cos(a - 2 * a * i / n) - K.HINGE_R, r * math.sin(a - 2 * a * i / n)) for i in range(n + 1)]
    return side(r1) + side(r0)[::-1]


def clam():
    p = Part("clam")
    s0, s1 = K.DOOR_S
    n = 8
    bm = prism_z(_arc_panel(K.R_TANK - K.SKIN_T, K.R_TANK, K.DOOR_HW, n), -s1, -s0, "door")
    bm.faces.ensure_lookup_table()
    for f in bm.faces:                                       # dark thermal liner on the cavity side
        c = f.calc_center_median()
        if len(f.verts) == 4 and math.hypot(c.x + K.HINGE_R, c.y) < K.R_TANK - 0.6 * K.SKIN_T:
            f.material_index = IDX["dark"]
    # bay-number patch: a separate quad strip so each leg can point it at its own index cell
    strip = [f for f in bm.faces if f.material_index == IDX["door"] and len(f.verts) == 4 and abs(f.calc_center_median().y) < PATCH_HW
             and math.hypot(f.calc_center_median().x + K.HINGE_R, f.calc_center_median().y) > K.R_TANK - 0.002]
    for z in PATCH_Z:
        geom = {e for f in strip for e in (f, *f.edges, *f.verts)}
        cut = bmesh.ops.bisect_plane(bm, geom=list(geom), plane_co=(0, 0, z - K.HINGE_Z_STOW), plane_no=(0, 0, 1))
        del cut
        strip = [f for f in bm.faces if f.material_index == IDX["door"] and f.normal.z == 0 and is_door_front(f)]
    p.add(bm)
    p.add(prism_z(_arc_panel(1.224, 1.249, K.TONGUE_HW, 3), K.TONGUE_Z - K.HINGE_Z_STOW, 0.003 - s1, "rim"))
    for q in K.DOOR_RIBS:
        p.add(prism_z(_arc_panel(K.R_TANK - K.SKIN_T - 0.022, K.R_TANK - K.SKIN_T + 0.003, 0.235, 4), -q - 0.014, -q + 0.014, "gunmetal"))
    for s in (1, -1):                                        # longitudinal stringers
        y0, y1 = 0.206, 0.226
        x = K.oml(y1, K.R_TANK - K.SKIN_T) - K.HINGE_R
        p.add(prism_z([(x - 0.020, s * y0), (x + 0.004, s * y0), (x + 0.004, s * y1), (x - 0.020, s * y1)], -1.285, -0.20, "gunmetal"))

    # cantilever box carrier: U channel with retaining lips, hinge bosses and door stand-offs
    o = K.ARM_OFF
    pocket = [[(o - 0.092, -a), (o - 0.092, -b), (o + 0.100, -b + 0.04), (o + 0.100, -a - 0.04)]
              for a, b in ((0.22, 0.48), (0.53, 0.79), (0.84, 1.13))]
    p.plate(K.carrier_wall_poly(), *K.CARRIER_Y, "gunmetal", 0.0, [(q, 0.169, 0.3) for q in pocket])
    p.plate(circle(0, 0, 0.034, 10), 0.172, K.HINGE_BOSS_Y, "rail")
    p.plate(K.rect(o + 0.114, o + 0.130, -K.CARRIER_LEN + 0.01, -0.200), 0.0, 0.160, "gunmetal")
    p.plate(K.rect(o - 0.124, o - 0.114, -K.LIP_S[1], -K.LIP_S[0]), 0.128, 0.160, "gunmetal")
    for s in (0.26, 1.08):
        p.plate(K.rect(o + 0.127, K.R_TANK - K.SKIN_T - K.HINGE_R + 0.002, -s - 0.025, -s + 0.025), 0.045, 0.095, "gunmetal")
    return p


PATCH_Z = (-0.505, -0.375)
PATCH_HW = K.DOOR_HW / 2 + 0.002


def is_door_front(f):
    c = f.calc_center_median()
    return abs(c.y) < PATCH_HW and math.hypot(c.x + K.HINGE_R, c.y) > K.R_TANK - 0.002


def is_patch(f):
    return is_door_front(f) and PATCH_Z[0] < f.calc_center_median().z + K.HINGE_Z_STOW < PATCH_Z[1] and f.calc_area() < 0.012


def door_uv(co, _mid):
    return (math.atan2(co.y, co.x + K.HINGE_R) * K.R_TANK, K.HINGE_Z_STOW + co.z)


def truss():
    p = Part("truss")
    hd = K.ARM_HD - 0.028
    y0, y1 = K.CHEEK_Y
    bays = [(0.140, 0.345), (0.392, 0.597), (0.644, 0.849), (0.896, 1.085)]
    pockets = [([(-hd, a), (hd, a + 0.050), (hd, b), (-hd, b - 0.050)], y1 - 0.012, 0.3) for a, b in bays]
    p.plate(K.cheek_poly(), y0, y1, "gunmetal", 0.006, [*pockets, (circle(0, 0, 0.092, 12), y1 - 0.007, 0.3)])
    p.plate(circle(0, 0, 0.082, 12), y1 - 0.009, K.KNEE_HUB_Y - 0.0025, "gunmetal", 0.003)
    p.plate(circle(0, 0, 0.052, 10), y1 - 0.004, K.KNEE_HUB_Y, "rail", 0.003)
    # recessed spine web with lightening pockets; ends short of the knee (dark cutout above the pin)
    x0, x1 = K.SPINE_X
    sp = [K.rect(x1 - 0.010, x1 + 0.1, a, b) for a, b in ((0.390, 0.580), (0.625, 0.815))]
    p.plate(K.rect(x0, x1, *K.SPINE_Z), 0.0, y0 + 0.002, "gunmetal", 0.0, [(q, -0.085, 0.085) for q in sp])
    # aft knee clevis bracket
    p.plate(K.rect(*K.STRUT_WEB), 0.0, y0 + 0.002, "gunmetal")
    p.plate(K.strut_lug_poly(), *K.STRUT_LUG_Y, "gunmetal", 0.004)
    p.plate(circle(K.STRUT_C, K.STRUT_D, 0.018, 8), 0.0, 0.085, "pin", 0.0, pin=True)
    # braided-hose bulkhead union on the +Y inner cheek
    hx, hz = K.HOSE_ARM
    p.plate(circle(hx, hz, 0.008, 6), 0.112, y0 + 0.003, "pin", 0.0, sides=(1,))
    return p


def _pockets(hw, spans, depth_y, slant=0.02):
    cut = None
    for a, b in spans:
        poly = [(-hw, a), (hw, a + slant), (hw, b), (-hw, b - slant)]
        for s in (1, -1):
            cut = prism_y(poly, s * depth_y, s * 0.3, "pocket", cut)
    return cut


def shins():
    a, b, c = Part("shin_a"), Part("shin_b"), Part("shin_c")
    hy, hx = K.A_HALF
    a.tube_box(hx, hy, K.SHIN_WALL_A, K.SHIN_WALL_A, -K.A_Q[1], -K.A_Q[0], "gunmetal", 0.005,
               _pockets(hx - 0.026, ((-K.A_Q[1] + 0.032, -0.070),), hy - 0.007))
    a.plate(circle(0, 0, 0.044, 8), hy - 0.004, 0.1175, "pin", 0.0, pin=True)
    hy, hx = K.B_HALF
    b.tube_box(hx, hy, K.SHIN_WALL_B, K.SHIN_WALL_B, -K.B_Q[1], -K.B_Q[0], "gunmetal", 0.004,
               _pockets(hx - 0.022, ((-0.200, -0.020),), hy - 0.006))
    hy, hx = K.C_HALF
    cut = _pockets(hx - 0.018, ((0.110, 0.260), (0.290, 0.440)), hy - 0.013)
    for s in (1, -1):
        for z0, z1 in ((0.115, 0.260), (0.290, 0.435)):
            cut = prism_x([(-hy + 0.022, z0), (hy - 0.022, z0), (hy - 0.022, z1), (-hy + 0.022, z1)], s * (hx - 0.010), s * 0.2, "pocket", cut)
    c.add(prism_y(K.rect(-hx, hx, 0.060, K.C_LEN), -hy, hy, "gunmetal"), 0.004, cut)
    c.plate(K.tine_poly(), *K.TINE_Y, "gunmetal", 0.004)
    c.plate(circle(0, 0, 0.020, 8), 0.0, 0.1405, "pin", 0.0, pin=True)
    return a, b, c
