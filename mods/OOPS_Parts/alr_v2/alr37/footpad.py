"""Heavy-booster skid-shoe: the ALR-25 curved-lip shoe scaled ~1.45x with heavier structure.

One rigid part on one pin. Origin = ankle pin, +Z = deck normal, +X = toe.
"""
import kinematics as K
import meshutil as M

DECK = -K.H_ANKLE + K.DECK_T            # flat centre deck, shoe-local z
RIB_X = 0.275                           # deck cross-ribs, fore and aft of the clevis base
SIDE_RIB_X = 0.190
TREAD_ROWS, TREAD_COLS, TREAD_GAP = 10, 3, 0.022


def _body(mats, coll):
    """Tray lofted along the ski-lip curve; the cheeks run on around both ends."""
    half, w_end = K.PAD_LEN / 2, 0.026
    xs = sorted(K.foot_stations(M.q(4, 3)) + [half - w_end, half - w_end - 0.010, -half + w_end, -half + w_end + 0.010])
    loops = []
    for x in xs:
        b, d, r = K.foot_profile(x)
        w = K.foot_half_width(x)
        if abs(x) > half - w_end - 1e-6:
            d = r - 0.0005                                  # end wall closes the recessed deck
        z0, t = b + K.SOLE_T - 0.003, K.RAIL_W
        loops.append([(x, -w + 0.014, z0), (x, -w, z0 + 0.016), (x, -w, r - 0.009), (x, -w + 0.009, r),
                      (x, -w + t, r), (x, -w + t + 0.008, d), (x, w - t - 0.008, d), (x, w - t, r),
                      (x, w - 0.009, r), (x, w, r - 0.009), (x, w, z0 + 0.016), (x, w - 0.014, z0)])
    bm = M.new_bm()
    M.loft(bm, loops)
    if M.LOD:               # tray underside is bonded to the sole
        for f in [f for f in bm.faces if all(abs(v.co.z - K.foot_profile(v.co.x)[0] - K.SOLE_T + 0.003) < 1e-3 for v in f.verts)]:
            bm.faces.remove(f)
    return M.to_object("Footpad", bm, mats["foot"], coll, split=32.0)


def _sole(mats, coll):
    """Chamfered backing pad plus a waffle of lugs, both following the lip curve."""
    bm = M.new_bm()
    xs = K.foot_stations(M.q(5, 3))
    e = 0.005
    loops = []
    for x in xs:
        b, w = K.foot_profile(x)[0], K.foot_half_width(x) - 0.010
        xx = min(max(x, xs[0] + e), xs[-1] - e)
        if M.LOD:           # one slab at lug height; the waffle itself is baked
            loops.append([(xx, -w + 0.008, b), (xx, w - 0.008, b), (xx, w, b + 0.010), (xx, w, b + K.SOLE_T),
                          (xx, -w, b + K.SOLE_T), (xx, -w, b + 0.010)])
            continue
        loops.append([(xx, -w + 0.010, b + K.LUG_T - 0.003), (xx, w - 0.010, b + K.LUG_T - 0.003),
                      (xx, w, b + K.LUG_T + 0.006), (xx, w, b + K.SOLE_T), (xx, -w, b + K.SOLE_T),
                      (xx, -w, b + K.LUG_T + 0.006)])
    M.loft(bm, loops)
    for f in [f for f in bm.faces if all(abs(v.co.z - K.foot_profile(v.co.x)[0] - K.SOLE_T) < 2e-3 for v in f.verts)]:
        bm.faces.remove(f)                      # bonded face, buried in the tray
    x0, x1, g = xs[0] + 0.012, xs[-1] - 0.012, TREAD_GAP / 2
    for i in range(M.q(TREAD_ROWS, 0)):
        xa = x0 + (x1 - x0) * i / TREAD_ROWS + g
        xb = x0 + (x1 - x0) * (i + 1) / TREAD_ROWS - g
        w = min(K.foot_half_width(xa), K.foot_half_width(xb)) - 0.018
        za, zb = K.foot_profile(xa)[0], K.foot_profile(xb)[0]
        for j in range(TREAD_COLS):
            ya = -w + 2 * w * j / TREAD_COLS + (g if j else 0.0)
            yb = -w + 2 * w * (j + 1) / TREAD_COLS - (g if j < TREAD_COLS - 1 else 0.0)
            c, t = 0.004, K.LUG_T
            M.loft(bm, [[(xa + c, ya + c, za), (xb - c, ya + c, zb), (xb - c, yb - c, zb), (xa + c, yb - c, za)],
                        [(xa, ya, za + t), (xb, ya, zb + t), (xb, yb, zb + t), (xa, yb, za + t)]],
                   caps=(True, False))
    return M.to_object("FootpadSole", bm, mats["sole"], coll, split=0.0)


def _ears(mats, coll):
    """Twin gusseted clevis ears; fore and aft triangular windows milled into both faces."""
    y0, y1 = K.PAD_EAR_Y
    zb, xb = DECK + 0.026, 0.142
    out = []
    for sg in (-1, 1):
        ch = 0.008                                          # chamfer built into the profile
        bm = M.new_bm()
        M.loft(bm, [[(x, sg * y, z) for x, z in K.pad_ear_poly(M.q(12, 11), i)]
                    for y, i in ((y0, ch), (y0 + ch, 0.0), (y1 - ch, 0.0), (y1, ch))])
        ob = M.to_object(f"ClevisEar_{'LR'[sg > 0]}", bm, [mats["foot"], mats["foot_recess"]], coll)
        cutters = []
        for fa in (-1, 1):
            tri = M.round_poly([(fa * 0.030, zb), (fa * xb, zb), (fa * 0.030, zb + 0.124)], 0.014, 2)
            for y_in, y_out in ((sg * (y1 - 0.022), sg * (y1 + 0.05)), (sg * (y0 + 0.022), sg * (y0 - 0.05)))[:M.q(2, 1)]:
                c = M.new_bm()
                M.prism_y(c, tri, *sorted((y_in, y_out)))
                cutters.append(c)
        M.cut(ob, cutters, coll)
        for p in ob.data.polygons:
            p.material_index = 1 if (
                y0 + 0.003 < abs(p.center.y) < y1 - 0.003 and zb - 1e-3 <= p.center.z <= zb + 0.126
                and abs(p.center.x) < xb + 1e-3) else 0
        out.append(ob)
    return out


def build(mats, coll):
    parts = [_body(mats, coll), _sole(mats, coll), *_ears(mats, coll)]
    y0, y1 = K.PAD_EAR_Y
    cheek = K.PAD_WID / 2 - K.RAIL_W + 0.006

    bm = M.new_bm()          # bearing boss rings around the pin
    for sg in (-1, 1):
        M.stub_y(bm, 0.0, 0.0, 0.086, sg * (y1 - 0.005), sg * K.PAD_BOSS_Y, M.q(18, 14), M.q(0.005, 0.0))
    parts.append(M.to_object("BearingBosses", bm, mats["foot_boss"], coll))

    bm = M.new_bm()
    for sg in (-1, 1):       # 6 lateral stiffeners, ear to cheek
        for x, h in ((-SIDE_RIB_X, 0.062), (0.0, 0.150), (SIDE_RIB_X, 0.062)):
            prof = [(sg * (y1 - 0.005), DECK - 0.004), (sg * cheek, DECK - 0.004), (sg * cheek, DECK + 0.040),
                    (sg * (y1 - 0.005), DECK + h)]
            M.loft(bm, [[(x + e, y, z) for y, z in prof] for e in (-0.012, 0.012)])
    for x in (-RIB_X, RIB_X):    # 2 full-width deck cross-ribs
        prof = [(x - 0.018, DECK - 0.004), (x + 0.018, DECK - 0.004), (x + 0.011, DECK + 0.034), (x - 0.011, DECK + 0.034)]
        M.prism_y(bm, prof, -cheek, cheek)
    b0, b1, zt = K.SADDLE_WEB    # cross web tying the ears together under the pin
    M.prism_y(bm, [(-b0, DECK - 0.004), (b0, DECK - 0.004), (b1, zt), (-b1, zt)], -y0 - 0.004, y0 + 0.004)
    parts.append(M.to_object("ShoeRibs", bm, mats["foot"], coll))

    bm = M.new_bm()          # 8 hex deck bolts seated in the fore / aft pockets
    for x in M.q((0.345, 0.435), ()):
        for sx in (-1, 1):
            for y in (-0.125, 0.125):
                d = K.foot_profile(x)[1]
                M.cyl_z(bm, sx * x, y, 0.018, d - 0.010, d + 0.014, 6, caps=(False, True))
    parts.append(M.to_object("DeckBolts", bm, mats["bolt"], coll))
    return parts
