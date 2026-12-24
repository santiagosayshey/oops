"""Stepped two-stage (3-section) central pusher. Local +Z = upper trunnion -> lower pin."""
import kinematics as K
import meshutil as M


def build_outer(mats, coll):
    b, g, u0, u1 = K.BARREL_R, K.BARREL_GLAND_R, K.BARREL_U0, K.BARREL_U1
    bm = M.new_bm()
    prof = [(0.060, u0), (0.118, u0), (g, u0 + 0.034), (g, u0 + 0.112), (b, u0 + 0.130),
            (b, u1 - 0.128), (g, u1 - 0.110), (g, u1 - 0.014), (g - 0.014, u1),
            (K.BARREL_BORE, u1), (K.BARREL_BORE, u1 - 0.050)]
    M.revolve(bm, M.q(prof, prof[:-1]), M.q(22, 18))
    M.cyl_y(bm, 0, 0, K.EYE_R_UP, -K.EYE_HW_UP, K.EYE_HW_UP, M.q(16, 12))
    M.box(bm, -0.070, 0.070, -0.074, 0.074, 0.040, u0 + 0.012, drop="z0 z1")
    outer = M.to_object("Pusher_Outer", bm, mats["barrel"], coll)

    y, r, c = K.HARDLINE_Y, K.HARDLINE_R, K.HARDLINE_CLAMP
    a, e = K.HARDLINE_U
    bm = M.new_bm()
    M.cyl_z(bm, 0, y, r, a, e, 8, caps=(False, False))
    for u in (a, e):            # banjo blocks into the barrel wall
        M.box(bm, -0.032, 0.032, b - 0.014, y + r + c, u - 0.032, u + 0.032, drop="y0")
    for u in (0.580, 0.850):    # clamps
        M.box(bm, -0.040, 0.040, b - 0.017, y + r + c - 0.0025, u - 0.024, u + 0.024, drop="y0")
    line = M.to_object("HydraulicHardLine", bm, mats["hose"], coll)
    return [outer, line]


def build_mid(mats, coll):
    r, g, n, gl = K.MID_R, K.MID_GLAND_R, K.MID_LEN, K.MID_GLAND_LEN
    bm = M.new_bm()
    prof = [(r, 0), (r, n - gl), (g, n - gl + 0.012), (g, n - 0.014), (g - 0.012, n),
            (K.MID_BORE, n), (K.MID_BORE, n - 0.050)]
    M.revolve(bm, M.q(prof, prof[:-1]), M.q(20, 18))
    return [M.to_object("Pusher_Mid", bm, mats["midstage"], coll)]


def build_rod(mats, coll):
    n = K.ROD_LEN
    bm = M.new_bm()
    M.revolve(bm, [(K.ROD_R, 0), (K.ROD_R, n - 0.052)], M.q(20, 16))
    rod = M.to_object("Pusher_Rod", bm, mats["rod"], coll)
    bm = M.new_bm()
    M.cyl_y(bm, 0, n, K.EYE_R_LO, -K.EYE_HW_LO, K.EYE_HW_LO, M.q(16, 12))
    eye = M.to_object("RodClevisEye", bm, mats["yoke"], coll)
    return [rod, eye]
