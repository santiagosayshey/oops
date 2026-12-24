"""Closed monolithic tapered Concept D box-beam (beam-local frame, see kinematics.py)."""
import kinematics as K
import meshutil as M

WEB_BOUNDS = ((0.47, 0.12), (1.42, -0.60), (2.42, -0.12))   # (s, slope ds/dx)
WEB_GAP = 0.070
RAIL = 0.076                    # white rail left above / below the web pockets


def web_pocket_profiles():
    """Two deep trapezoids split by a diagonal stiffener, as (x, s) polygons."""
    out = []
    for i in range(2):
        (sa, ma), (sb, mb) = WEB_BOUNDS[i], WEB_BOUNDS[i + 1]
        ga = 0.0 if i == 0 else WEB_GAP
        gb = 0.0 if i == 1 else WEB_GAP

        def corner(s, slope, inner):
            x = K.beam_inner_x(s) + RAIL if inner else K.X_OUT - RAIL
            return (x, s + slope * (x - 0.060))
        out.append(M.round_poly([corner(sa + ga, ma, True), corner(sa + ga, ma, False),
                                 corner(sb - gb, mb, False), corner(sb - gb, mb, True)], 0.045, 2))
    return out


def _slab(s0, s1, x0, x1, hw):
    """Tapered slab loop pair; x0/x1/hw are callables of s."""
    return [[(x0(s), -hw(s), s), (x1(s), -hw(s), s), (x1(s), hw(s), s), (x0(s), hw(s), s)]
            for s in (s0, s1)]


def saddle_half_w(s):
    return K.SADDLE_HALF_W if s <= K.SADDLE_STEP_S + 1e-6 else K.SADDLE_HALF_W2


def build(mats, coll):
    """Returns [beam, *children]; all share the beam-local origin."""
    half = lambda x, s: K.beam_width(s) / 2.0     # noqa: E731
    bm = M.new_bm()
    M.prism_y(bm, K.beam_profile(M.q(12, 11)), lambda x, s: -half(x, s), half)
    beam = M.to_object("PrimaryLeg", bm, [mats["beam"], mats["beam_web"], mats["recess"]],
                       coll, bevel=0.022, seg=1)

    cutters = []
    for prof in web_pocket_profiles():
        for sg in (-1, 1):
            c = M.new_bm()
            M.prism_y(c, prof, lambda x, s, g=sg: g * (half(x, s) - K.WEB_RECESS),
                      lambda x, s, g=sg: g * (half(x, s) + 0.06))
            cutters.append(c)
    c = M.new_bm()          # stepped saddle: wide under the barrel gland, narrower along the barrel
    (sa, sb), sm = K.SADDLE_S, K.SADDLE_STEP_S
    w1, w2 = K.SADDLE_HALF_W, K.SADDLE_HALF_W2
    plan = [(-w1, sa), (w1, sa), (w1, sm), (w2, sm), (w2, sb), (-w2, sb), (-w2, sm), (-w1, sm)]
    M.loft(c, [[(K.beam_inner_x(s) + d, y, s) for y, s in plan] for d in (-0.05, K.SADDLE_DEPTH)])
    cutters.append(c)
    for sg in (-1, 1):       # sculpt the rounded white tip in toward the ankle tongue
        c = M.new_bm()
        sa, sb = 2.700, 2.960
        ya, yb = half(0, sa) + 0.001, 0.142
        M.loft(c, [[(x, sg * ya, sa), (x, sg * yb, sb), (x, sg * 0.32, sb), (x, sg * 0.32, sa)] for x in (-0.3, 0.5)])
        cutters.append(c)
    s0, s1 = 0.12, 2.40
    c = M.new_bm()          # spine inset
    M.loft(c, _slab(s0, s1, lambda s: K.X_OUT - K.SPINE_GROOVE, lambda s: K.X_OUT + 0.05,
                    lambda s: half(0, s) - 0.066))
    cutters.append(c)
    M.cut(beam, cutters, coll)

    for p in beam.data.polygons:
        x, y, s = p.center
        in_saddle = (K.SADDLE_S[0] - 1e-3 <= s <= K.SADDLE_S[1] + 1e-3 and abs(y) <= saddle_half_w(s) + 1e-3
                     and K.beam_inner_x(s) + 0.004 < x <= K.beam_inner_x(s) + K.SADDLE_DEPTH + 2e-3)
        in_web = abs(y) < half(x, s) - 0.008 and abs(p.normal.y) > 0.9 and s < 2.60
        p.material_index = 2 if in_saddle else 1 if in_web else 0

    M.bevel_except(beam, 2)      # saddle edges stay crisp

    parts = [beam]
    bm = M.new_bm()          # riveted thermal spine, 5 mm shadow gap in its inset
    M.loft(bm, _slab(s0 + 0.005, s1 - 0.005, lambda s: K.X_OUT - 0.030, lambda s: K.X_OUT - 0.0025,
                     lambda s: half(0, s) - 0.071), caps=(False, False))
    n = 6
    for i in range(M.q(n, 0)):
        s = s0 + 0.07 + (s1 - s0 - 0.14) * i / (n - 1)
        for sg in (-1, 1):
            pts = M.circle(sg * (half(0, s) - 0.108), s, 0.013, 6)
            M.loft(bm, [[(x, a, b) for a, b in pts] for x in (K.X_OUT - 0.006, K.X_OUT + 0.0025)], caps=(False, True))
    parts.append(M.to_object("ThermalSpine", bm, mats["spine"], coll))

    bm = M.new_bm()          # hinge barrel thrust faces
    w = half(0, 0)
    for sg in (-1, 1):
        M.stub_y(bm, 0.0, 0.0, 0.165, sg * (w - 0.012), sg * (K.EAR_IN - 0.005), M.q(18, 12))
    parts.append(M.to_object("HingeBarrel", bm, mats["yoke"], coll))

    ax, az = K.ATTACH_LOCAL
    bm = M.new_bm()          # saddle clevis lugs
    for sg in (-1, 1):
        a, b = sorted((sg * (K.EYE_HW_LO + 0.007), sg * (K.SADDLE_HALF_W + 0.006)))
        lug = M.hull(M.circle(ax, az, 0.082, M.q(14, 10)) + [(ax + K.SADDLE_DEPTH - K.PIN_DEPTH + 0.004, az - 0.120),
                                                    (ax + K.SADDLE_DEPTH - K.PIN_DEPTH + 0.004, az + 0.120)])
        M.prism_y(bm, lug, a, b)
    parts.append(M.to_object("SaddleClevis", bm, mats["yoke"], coll))
    bm = M.new_bm()
    M.cyl_y(bm, ax, az, 0.044, -K.EYE_HW_LO - 0.012, K.EYE_HW_LO + 0.012, M.q(10, 8), caps=(False, False))
    parts.append(M.to_object("SaddlePin", bm, mats["pin"], coll))

    ax, az = K.ANKLE_X, K.S_ANKLE
    bm = M.new_bm()          # stout central ankle tongue, buried in the white tip
    M.prism_y(bm, K.tongue_poly(M.q(12, 10)), -K.TONGUE_HW, K.TONGUE_HW)
    parts.append(M.to_object("AnkleTongue", bm, mats["tongue"], coll, bevel=0.014, seg=1))
    bm = M.new_bm()          # elastomer wiper rings either side of the pin bore
    for sg in (-1, 1):
        M.stub_y(bm, ax, az, 0.080, sg * (K.TONGUE_HW - 0.006), sg * K.WIPER_Y, M.q(16, 10))
    parts.append(M.to_object("WiperRings", bm, mats["wiper"], coll, split=0.0))
    bm = M.new_bm()          # one heavy transverse pin with hex nuts
    for sg in (-1, 1):
        M.stub_y(bm, ax, az, K.ANKLE_PIN_R, sg * K.WIPER_Y, sg * (K.PAD_NUT_Y + 0.010), M.q(12, 8), M.q(0.005, 0.0))
        M.stub_y(bm, ax, az, 0.066, sg * (K.PAD_BOSS_Y - 0.004), sg * K.PAD_NUT_Y, 6, M.q(0.005, 0.0))
    parts.append(M.to_object("AnklePin", bm, mats["pin"], coll))
    return parts
