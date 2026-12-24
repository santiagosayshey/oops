"""ALR-18 two-segment leg: CNC-milled upper arm (H -> K) and fluted shank (K -> A).

Both frames run local +Z down the leg with local +X on the strut (under) side.
"""

import cad
import kinematics as k

TOP_KW = {"margin": 0.027, "depth": 0.024, "corner": 0.018}
SIDE_KW = {"margin": 0.026, "depth": 0.015, "corner": 0.018}
SHANK_KW = {"margin": 0.012, "depth": 0.013, "corner": 0.0}
# section edge indices of the arm loop
NEG_Y, TOP, POS_Y, FLOOR = 7, 9, 11, 3


def _arm_section(d, top, under, hw, floor):
    c, t = min(k.ARM_CHAMFER, 0.45 * min(top, under)), k.TROUGH_HALF
    return [
        (x, y, d)
        for x, y in (
            (under - c, hw), (under, hw - c), (under, t), (floor, t), (floor, -t), (under, -t),
            (under, c - hw), (under - c, -hw), (c - top, -hw), (-top, c - hw), (-top, hw - c),
            (c - top, hw),
        )
    ]


def _beam(solid):
    """Billet box beam: open underside trough, 3 top pockets, 2 pockets per flank."""
    st = k.ARM_STATIONS
    b0, b1 = k.BAND_SEGMENT
    p0, p1 = k.POCKET_SPAN
    t0, t1 = k.TROUGH_D
    sunk = {t0 + 0.004, t1 - 0.004}
    cuts = sorted({s[0] for s in st} | {b0, b1, p0, p1, t0, t1} | sunk)
    loops = []
    for d in cuts:
        top, under, hw = k.arm_section(d)
        loops.append(_arm_section(d, top, under, hw, k.TROUGH_FLOOR if d in sunk else under))
    skip, mats = set(), {}
    for i, (a, b) in enumerate(zip(cuts, cuts[1:])):
        if b0 <= a and b <= b1:
            mats[i] = cad.BAND
        if p0 <= a and b <= p1:
            skip |= {(i, e) for e in (NEG_Y, TOP, POS_Y)}
        if a in sunk and b in sunk:
            mats[(i, FLOOR)] = cad.POCKET
    solid.loft(loops, cad.ARM, seg_mats=mats, skip=skip)

    ring = _arm_section(p0, *k.arm_section(p0), 0.0)  # section is constant over the span
    for edge, count, kw in ((TOP, 3, TOP_KW), (NEG_Y, 2, SIDE_KW), (POS_Y, 2, SIDE_KW)):
        a, b = ring[edge], ring[(edge + 1) % 12]
        for i in range(count):
            z0, z1 = (p0 + (p1 - p0) * j / count for j in (i, i + 1))
            quad = [(*a[:2], z0), (*b[:2], z0), (*b[:2], z1), (*a[:2], z1)]
            solid.pocket(*quad, cad.ARM, core=(-0.05, 0.0, (z0 + z1) / 2), **kw)


def build_arm():
    solid = cad.Solid()
    _beam(solid)
    ax = cad.along_y()
    for sign in (1, -1):
        w0, w1 = sorted((sign * k.KNEE_EAR_Y[0], sign * k.KNEE_EAR_Y[1]))
        solid.prism(k.knee_ear_profile(16), w0, w1, ax, cad.MECH, 0.010,
                    outboard=int(sign > 0))
        w0, w1 = sorted((sign * (k.KNEE_EAR_Y[1] - 0.004), sign * k.KNEE_BOSS_Y))
        solid.lathe(
            [(k.KNEE_BOSS_R, w0), (k.KNEE_BOSS_R, w1)], 14, cad.along_y(k.K_OFF, k.L_UPPER), cad.MECH,
            caps=(sign < 0, sign > 0),
        )
        w0, w1 = sorted((sign * k.CLEVIS_Y[0], sign * k.CLEVIS_Y[1]))
        solid.prism(k.clevis_profile(10), w0, w1, ax, cad.MECH)
    solid.box(*k.MANIFOLD, cad.MECH, 0.0)
    solid.box(*k.SWIVEL, cad.MECH, 0.0)
    return solid.finish("Arm")


def build_pins():
    """Hip H, strut clevis C and knee K pins, all fixed in the arm frame."""
    solid = cad.Solid()
    solid.pin(k.PIN_H_R, -k.PIN_H_Y, k.PIN_H_Y, cad.along_y(), seg=12, chamfer=0.006)
    solid.lathe(
        [(k.PIN_C_R, k.PIN_C_Y[0]), (k.PIN_C_R, k.PIN_C_Y[1])], 8,
        cad.along_y(k.C_OFF, k.D_CLEVIS), cad.PIN,
    )
    solid.pin(k.PIN_K_R, -k.PIN_K_Y, k.PIN_K_Y, cad.along_y(k.K_OFF, k.L_UPPER), seg=12,
              chamfer=0.006)
    return solid.finish("Pins")


def _shank_section(z, half, hw):
    c = k.SHANK_CHAMFER
    return [
        (x, y, z)
        for x, y in (
            (half - c, hw), (half, hw - c), (half, c - hw), (half - c, -hw),
            (c - half, -hw), (-half, c - hw), (-half, hw - c), (c - half, hw),
        )
    ]


def build_shank():
    """Fluted octagonal lower column with the knee knuckle and ankle fork."""
    solid = cad.Solid()
    st = k.SHANK_STATIONS
    pockets, mats = {}, {}
    for i, (a, b) in enumerate(zip(st, st[1:])):
        if (a[0], b[0]) == k.SHANK_POCKET:
            pockets = {(i, e): SHANK_KW for e in (1, 3, 5, 7)}
        elif (a[0], b[0]) == k.SHANK_BAND:
            mats[i] = cad.RING
    solid.loft([_shank_section(*s) for s in st], cad.SHANK, pockets=pockets, seg_mats=mats)
    half = k.KNUCKLE_HALF
    solid.lathe([(k.KNUCKLE_R, -half), (k.KNUCKLE_R, half)], 16, cad.along_y(), cad.MECH)
    for sign in (1, -1):
        w0, w1 = sorted((sign * k.ANKLE_EAR_Y[0], sign * k.ANKLE_EAR_Y[1]))
        solid.prism(k.ankle_ear_profile(12), w0, w1, cad.along_y(), cad.SHANK)
    return solid.finish("Shank")


def build_ankle_pin():
    solid = cad.Solid()
    solid.lathe(
        [(k.PIN_A_R, -k.PIN_A_Y), (k.PIN_A_R, k.PIN_A_Y)], 12, cad.along_y(0.0, k.L_SHANK),
        cad.PIN,
    )
    return solid.finish("AnklePin")
