"""Integrated 3.75 m aft tank shells, wrap-collar, engine bulkhead, yokes, pocket trunnions."""
import math

import kinematics as K
import meshutil as M
from mathutils import Matrix


SEG = 64                # tank shell
SEG_COLLAR = 52
SEG_GAME = 48           # 7.5 deg columns land on every 3x / 4x / 6x sector line
BEZEL_X, BEZEL_W = 1.850, 0.020         # pocket mouth chamfer: start radius, 45 deg width


def build_tank_shell(legs, mats, coll):
    """Tank wall with true recessed pusher pockets at one leg layout's azimuths."""
    ch = 0.010                          # chamfered seam ring at the upper stack node
    bm = M.new_bm()
    M.revolve(bm, [(0, K.Z_TANK_BOT), (K.R, K.Z_TANK_BOT), (K.R, K.H_TANK - ch), (K.R - ch, K.H_TANK), (0, K.H_TANK)],
              M.q(SEG, SEG_GAME))
    ob = M.to_object(f"TankShell_{legs}x", bm, [mats["skin"], mats["recess"], mats["bezel"]], coll)
    w, x0 = K.POCKET_HALF_W, K.R_POCKET_FLOOR
    slope = (K.Z_POCKET_BOT - K.Z_POCKET_BOT_IN) / (K.R - x0)

    def loop(x, g=0.0):     # sill drops outward so the barrel never faces a square lower lip
        zb = K.Z_POCKET_BOT_IN + slope * (x - x0) - g
        zt = K.Z_POCKET_TOP + g
        return [(x, y, z) for y, z in M.round_poly([(-w - g, zb), (w + g, zb), (w + g, zt), (-w - g, zt)],
                                                   K.POCKET_CORNER_R + g, 3)]
    xb = K.R + 0.1
    cutters = []
    for az in K.LEG_LAYOUTS[legs]:
        c = M.new_bm()                  # the mouth flares at 45 deg, always inside the skin radius
        M.loft(c, [loop(x0), loop(BEZEL_X), loop(xb, (xb - BEZEL_X))])
        c.transform(Matrix.Rotation(math.radians(az), 4, "Z"))
        cutters.append(c)
    M.cut(ob, cutters, coll)
    for p in ob.data.polygons:
        r = math.hypot(p.center.x, p.center.y)
        n_r = (p.normal.x * p.center.x + p.normal.y * p.center.y) / max(r, 1e-6)
        flat_cap = abs(p.normal.z) > 0.95 and (p.center.z < 0.9 or p.center.z > K.H_TANK - 0.011)
        in_pocket = K.Z_POCKET_BOT - 0.05 < p.center.z < K.Z_POCKET_TOP + 0.05 and (r < K.R - 0.008 or n_r < 0.9)
        mouth = r > BEZEL_X - 0.004 and 0.3 < n_r < 0.95
        p.material_index = 0 if flat_cap or not in_pocket else 2 if mouth else 1
    return ob


def rib_angles(legs):
    """Collar stiffener azimuths kept clear of one layout's yokes."""
    def off(a):
        return min(abs((a - z + 180) % 360 - 180) for z in K.LEG_LAYOUTS[legs])
    return [a for a in range(0, 360, 15) if off(a) >= 20.0]


def build_collar(legs, mats, coll):
    """Wrap-collar with root recesses at one leg layout's azimuths."""
    bm = M.new_bm()
    rm, zt = K.R_COLLAR_MAX, K.Z_COLLAR_TOP
    prof = [(K.R_BULKHEAD, 0.0), (1.862, 0.0), (1.880, 0.018), (1.880, 0.090), (rm, 0.108), (rm, 0.170),
            (1.895, 0.190), (1.895, 0.715), (rm, 0.735), (rm, 0.805), (1.895, 0.825), (1.895, zt - 0.006),
            (1.889, zt), (K.R_BULKHEAD, zt)]
    if M.LOD:
        prof[-3:-1] = [(1.895, zt)]
    M.revolve(bm, prof, M.q(SEG_COLLAR, SEG_GAME), closed=True)
    ob = M.to_object(f"WrapCollar_{legs}x", bm, [mats["collar"], mats["recess"]], coll)
    cutters = []
    for az in K.LEG_LAYOUTS[legs]:
        c = M.new_bm()
        M.box(c, K.R_RECESS_FLOOR, 2.1, -K.RECESS_HALF_W, K.RECESS_HALF_W, K.Z_RECESS_BOT, zt + 0.1)
        c.transform(Matrix.Rotation(math.radians(az), 4, "Z"))
        cutters.append(c)
    M.cut(ob, cutters, coll)
    for p in ob.data.polygons:
        r = math.hypot(p.center.x, p.center.y)
        p.material_index = 1 if (1.76 < r < 1.862 and abs(p.normal.z) < 0.5) else 0
    return ob


def build_collar_ribs(legs, mats, coll):
    bm = M.new_bm()
    for a in rib_angles(legs):
        r = M.new_bm()
        sec = [(1.885, -0.026), (1.905, -0.022), (1.913, -0.014), (1.913, 0.014), (1.905, 0.022), (1.885, 0.026)]
        if M.LOD:
            sec = [(1.885, -0.024), (1.913, -0.017), (1.913, 0.017), (1.885, 0.024)]
        M.loft(r, [[(x, y, z) for x, y in sec] for z in (0.176, 0.729)], caps=(False, False))
        for f in [f for f in r.faces if all(v.co.x < 1.886 for v in f.verts)]:
            r.faces.remove(f)
        r.transform(Matrix.Rotation(math.radians(a), 4, "Z"))
        me = _tmp_mesh(r)
        bm.from_mesh(me)
        _free(me)
    return M.to_object(f"CollarRibs_{legs}x", bm, mats["collar"], coll)


def _tmp_mesh(bm):
    import bpy
    me = bpy.data.meshes.new("_tmp")
    bm.to_mesh(me)
    bm.free()
    return me


def _free(me):
    import bpy
    bpy.data.meshes.remove(me)


def build_bulkhead(mats, coll):
    zb = K.Z_BULKHEAD
    bm = M.new_bm()
    M.revolve(bm, [(0, zb), (K.R_BULKHEAD + 0.010, zb)], M.q(SEG_COLLAR, SEG_GAME))
    M.to_object("AftBulkhead", bm, mats["bulkhead"], coll)
    build_mount("5x", mats, coll)
    bm = M.new_bm()
    for i in range(4):      # chamfered stiffeners between the bosses
        r = M.new_bm()
        prof = [(-0.028, zb + 0.004), (-0.028, zb - 0.007), (-0.018, zb - 0.015), (0.018, zb - 0.015),
                (0.028, zb - 0.007), (0.028, zb + 0.004)]
        M.loft(r, [[(x, y, z) for y, z in prof] for x in (0.420, 1.745)], caps=(True, False))
        r.transform(Matrix.Rotation(math.radians(90 * i), 4, "Z"))
        me = _tmp_mesh(r)
        bm.from_mesh(me)
        _free(me)
    M.to_object("BulkheadRibs", bm, mats["bulkhead"], coll)


def build_mount(pattern, mats, coll):
    """Chamfered mount rings of one EngineMount pattern (1x gets one large ring)."""
    zb = K.Z_BULKHEAD
    bm = M.new_bm()
    r0, seg = (1.180, M.q(48, 32)) if pattern == "1x" else (0.298, M.q(18, 16))
    for x, y in K.ENGINE_MOUNTS[pattern]["nodes"]:
        M.revolve(bm, [(r0, zb + 0.004), (r0 + 0.008, zb - 0.025), (r0 + 0.052, zb - 0.025), (r0 + 0.064, zb - 0.013),
                       (r0 + 0.064, zb + 0.004)], seg, x=x, y=y)
    return M.to_object(f"EngineMountBosses_{pattern}", bm, mats["collar"], coll)


def build_lower_yoke(mats, coll):
    """Twin pivot ears bolted to the collar either side of the root recess."""
    hx, hz = K.HINGE
    z0, z1 = K.YOKE_Z
    bm = M.new_bm()

    def ear(g):
        return M.hull([(hx + (K.EAR_R - g) * math.cos(a), hz + (K.EAR_R - g) * math.sin(a))
                       for a in (math.radians(-100 + 200 * i / M.q(12, 10)) for i in range(M.q(13, 11)))]
                      + [(1.775, z0 + g), (1.885, z0 + g), (1.885, z1 - g), (1.775, z1 - g)])
    ch = 0.010
    for s in (-1, 1):
        a, b = s * K.EAR_IN, s * K.EAR_OUT
        M.loft(bm, [[(x, y, z) for x, z in ear(g)] for y, g in ((a, ch), (a + s * ch, 0), (b - s * ch, 0), (b, ch))[M.q(0, 1):]])
        M.stub_y(bm, hx, hz, 0.132, s * (K.EAR_OUT - 0.006), s * (K.EAR_OUT + 0.018), M.q(18, 14), M.q(0.007, 0.0))
        lo, hi = sorted((s * (K.EAR_OUT - 0.010), s * (K.EAR_OUT + 0.066)))
        M.box(bm, 1.780, 1.908, lo, hi, z0 + 0.084, z1 - 0.078, drop="x0 " + ("y1" if s < 0 else "y0"))  # foot flange
    yoke = M.to_object("LowerYoke", bm, mats["yoke"], coll)
    bm = M.new_bm()
    for s in (-1, 1):
        M.stub_y(bm, hx, hz, 0.084, s * (K.EAR_IN - 0.020), s * (K.EAR_OUT + 0.030), M.q(14, 10), M.q(0.006, 0.0))
    pin = M.to_object("HingePin", bm, mats["pin"], coll)
    return yoke, pin


def build_upper_trunnion(mats, coll):
    """Trunnion housing sunk in the wall pocket; nothing reaches R."""
    ux, uz = K.P_UPPER
    f = K.R_POCKET_FLOOR
    bm = M.new_bm()
    M.box(bm, f - 0.006, f + 0.016, -0.200, 0.200, uz - 0.165, uz + 0.150, drop="x0")
    lug = M.hull(M.circle(ux, uz, K.LUG_R, M.q(16, 10)) + [(f - 0.003, uz - 0.145), (f - 0.003, uz + 0.135)])
    for s in (-1, 1):
        a, b = sorted((s * K.LUG_IN, s * K.LUG_OUT))
        M.prism_y(bm, lug, a, b)
    ob = M.to_object("UpperTrunnion", bm, mats["yoke"], coll)
    bm = M.new_bm()
    for s in (-1, 1):
        M.stub_y(bm, ux, uz, 0.050, s * (K.LUG_IN - 0.006), s * (K.LUG_OUT + 0.018), M.q(10, 8))
    pin = M.to_object("TrunnionPin", bm, mats["pin"], coll)
    return ob, pin
