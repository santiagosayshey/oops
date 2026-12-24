"""ALR-25 'Insight' offline kinematics verification (pure Python).  Exit code 0 = zero errors."""
from __future__ import annotations

import math
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import kinematics as K  # noqa: E402

TOL = 0.002
SAMPLES = sorted({i / 60 for i in range(61)} | {0.0, 0.3, 0.6, 0.8, 1.0})
ERRORS: list[str] = []
# Bodies that slide concentrically inside each other: radial clearance is asserted analytically.
NESTED = {frozenset(p) for p in (
    ("strut_rod", "strut_mid"), ("strut_mid", "strut_housing"), ("strut_rod", "strut_housing"),
    ("hose_a", "hose_b"), ("hose_a", "truss"), ("bellows", "strut_rod"), ("bellows", "strut_mid"), ("bellows", "strut_housing"))}
STRUT = ("strut_rod", "strut_mid", "strut_housing", "bellows", "hose_a", "hose_b")


def check(ok, msg):
    if not ok:
        ERRORS.append(msg)


def seg_dist(p, a, b):
    dx, dy = b[0] - a[0], b[1] - a[1]
    k = ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / max(1e-18, dx * dx + dy * dy)
    k = min(1.0, max(0.0, k))
    return math.hypot(p[0] - a[0] - k * dx, p[1] - a[1] - k * dy)


def edges(poly):
    return zip(poly, poly[1:] + poly[:1])


def sat_overlap(p, q):
    """Penetration depth (> 0 when the convex polygons overlap)."""
    depth = 1e9
    for poly in (p, q):
        for a, b in edges(poly):
            n = (a[1] - b[1], b[0] - a[0])
            m = math.hypot(*n)
            if m < 1e-7:
                continue
            pa = [(v[0] * n[0] + v[1] * n[1]) / m for v in p]
            qa = [(v[0] * n[0] + v[1] * n[1]) / m for v in q]
            depth = min(depth, max(pa) - min(qa), max(qa) - min(pa))
            if depth <= 0:
                return depth
    return depth


def poly_dist(p, q):
    if sat_overlap(p, q) > 0:
        return 0.0
    return min(min(seg_dist(v, a, b) for v in p for a, b in edges(q)),
               min(seg_dist(v, a, b) for v in q for a, b in edges(p)))


def bbox(poly):
    xs, zs = [v[0] for v in poly], [v[1] for v in poly]
    return min(xs), max(xs), min(zs), max(zs)


def prim_dist(a, b, cutoff):
    dy = max(0.0, a[2] - b[3], b[2] - a[3])
    ba, bb = bbox(a[1]), bbox(b[1])
    dx = max(0.0, ba[0] - bb[1], bb[0] - ba[1])
    dz = max(0.0, ba[2] - bb[3], bb[2] - ba[3])
    low = math.sqrt(dx * dx + dy * dy + dz * dz)
    if low >= cutoff:
        return cutoff
    return math.hypot(dy, poly_dist(a[1], b[1]))


def sweep():
    names = list(K.world_prims(K.pose(0.0)))
    static = {"tank", "engine"}
    worst: dict = {}
    for t in SAMPLES:
        w = K.world_prims(K.pose(t))
        for i, na in enumerate(names):
            for nb in names[i + 1:]:
                if {na, nb} <= static or frozenset((na, nb)) in NESTED:
                    continue
                best = worst.get((na, nb), (0.25, None, "", ""))
                for a in w[na]:
                    for b in w[nb]:
                        if {na, nb} == {"strut_housing", "hose_b"}:
                            continue  # hose crimp is bolted to the housing port
                        d = prim_dist(a, b, best[0])
                        if d < best[0]:
                            best = (d, t, a[0], b[0])
                worst[(na, nb)] = best
    print("  tightest inter-body clearances (mm):")
    for (na, nb), (d, t, pa, pb) in sorted(worst.items(), key=lambda kv: kv[1][0])[:14]:
        print(f"    {d * 1000:6.1f}  {na}.{pa} <-> {nb}.{pb}  @ t={t:.3f}")
    for (na, nb), (d, t, pa, pb) in worst.items():
        check(d >= TOL, f"collision {na}.{pa} <-> {nb}.{pb}: {d * 1000:.2f} mm @ t={t}")
    check(K.HINGE_PIN_Y[0] - K.CHEEK_Y[1] >= TOL, "hinge stub pins touch the truss cheeks")
    for a, b, what in ((K.R_HOUSING - 0.009, K.R_MID, "housing bore/mid"), (K.R_MID - 0.009, K.R_ROD, "mid bore/rod"),
                       (0.064, K.R_HOUSING, "bellows bore/housing")):
        check(a - b >= TOL, f"radial clearance {what}: {(a - b) * 1000:.1f} mm")
    print("  2. PASS >= 2.0 mm structural clearances" if not ERRORS else "  2. clearance FAILURES")


def coplanar():
    """Same-facing coplanar faces with real area overlap, any body, at the four key poses."""
    before = len(ERRORS)
    for t in (0.0, 0.6, 0.8, 1.0):
        flat = [(b, *p) for b, ps in K.world_prims(K.pose(t)).items() if b not in ("engine", "hose_a", "hose_b") for p in ps]
        for i, (ba, na, pa, a0, a1) in enumerate(flat):
            for bb, nb, pb, b0, b1 in flat[i + 1:]:
                if ba == bb and na.split("_")[0] == nb.split("_")[0] and na.split("_")[0] in ("door", "sled", "cap"):
                    continue  # tessellation strips of one continuous welded skin
                tag = f"{ba}.{na} / {bb}.{nb} @ t={t}"
                if not {"door", "cap", "door_tongue"} & {na, nb} and (abs(a1 - b1) < 5e-4 or (abs(a0 - b0) < 5e-4 and a0 > 0)) and sat_overlap(pa, pb) > 1e-3:
                    check(False, f"coplanar side faces {tag}")
                if min(a1, b1) - max(a0, b0) <= 1e-3:
                    continue
                for p, q in edges(pa):
                    m = math.dist(p, q)
                    if m < 0.004:
                        continue
                    u = ((q[0] - p[0]) / m, (q[1] - p[1]) / m)
                    for r, s in edges(pb):
                        if math.dist(r, s) < 0.004:
                            continue
                        off = [abs((v[0] - p[0]) * u[1] - (v[1] - p[1]) * u[0]) for v in (r, s)]
                        if max(off) > 5e-4:
                            continue
                        k = sorted((v[0] - p[0]) * u[0] + (v[1] - p[1]) * u[1] for v in (r, s))
                        if min(k[1], m) - max(k[0], 0.0) > 1e-3 and ba != "tank":
                            check(False, f"coplanar edge faces {tag}")
    print(f"  2b. {'PASS' if len(ERRORS) == before else 'FAIL'} coplanar-overlap scan")


def z_min(st):
    w = K.world_prims(st)
    return min(v[1] for b, ps in w.items() if b not in ("tank", "engine") for p in ps for v in p[1])


def main():
    print("ALR-25 test_kinematics")
    s0, s6, s1 = K.pose(0.0), K.pose(0.6), K.pose(1.0)

    print("1. collision sweep,", len(SAMPLES), "samples")
    sweep()
    coplanar()

    z0 = z_min(s0)
    check(z0 >= K.Z_BOT + 0.015, f"stowed overhang z_min={z0:.4f}")
    check(z0 >= -0.975, f"stowed margin < 25 mm: {z0:.4f}")
    lug = min(v[1] for v in K.socket_lug_poly())
    check(lug >= -0.980, f"socket lug below limit {lug:.4f}")
    print(f"3. stowed z_min = {z0:.4f} m ({(z0 - K.Z_BOT) * 1000:.0f} mm above rim); socket lug z_min = {lug:.4f}")

    # flush stow: every non-door primitive inboard of 1.230 m, door skin exactly on the OML
    w0, r_max = K.world_prims(s0), 0.0
    for b, ps in w0.items():
        if b in ("tank", "engine"):
            continue
        for n, poly, _, y1 in ps:
            if n in ("door", "door_tongue"):
                check(max(v[0] for v in poly) <= K.R_TANK + 1e-9, "door proud of OML")
                continue
            r_max = max(r_max, max(math.hypot(v[0], y1) for v in poly))
    check(r_max <= 1.234, f"stowed mechanism outboard of the door inner face: {r_max:.4f}")
    door = [v[1] for n, p, _, _ in w0["clam"] if n == "door" for v in p]
    check(abs(max(door) - K.DOOR_Z[1]) < 1e-9 and min(door) >= -0.975 and K.TONGUE_Z >= -0.975 - 1e-9, "door z span")
    print(f"3b. flush: door R={K.R_TANK:.3f} z=[{min(door):.4f}, {max(door):.4f}] gap {K.DOOR_GAP * 1000:.1f} mm; mechanism r_max={r_max:.4f}")

    lows: dict = {}
    for t in SAMPLES:
        for k, v in K.engagements(K.pose(t)).items():
            lows[k] = min(lows.get(k, 9.0), v)
    need = {"arm_overlap": 0.200, "arm_tail_gap": 0.010, "shin_ab_overlap": 0.080, "shin_bc_overlap": 0.080,
            "strut_rod_overlap": 0.080, "strut_mid_overlap": 0.080}
    for k, v in lows.items():
        check(v >= need.get(k, 0.005) - 1e-9, f"engagement {k} = {v * 1000:.1f} mm")
    print("4. min engagement (mm):", {k: round(v * 1000, 1) for k, v in lows.items()})

    pin = math.dist(s1["eye"], K.SOCKET)
    check(pin <= 0.0005, f"latch pin error {pin * 1000:.3f} mm")
    empty = math.dist(s6["eye"], K.SOCKET)
    check(empty >= 0.25, f"socket not visibly empty at 0.60: {empty:.3f}")
    clam = s6["frames"]["clam"]
    wp = K.world_prims(s6)
    sag = 0.0
    for b in STRUT:
        for n, poly, _, y1 in wp[b]:
            for v in poly:
                x, z = K.to_local(clam, v)
                # the rod end stays pinned at the knee clevis, so it only slides under the skirt as the arm retracts
                check((b == "strut_rod" or K.DOOR_S[0] <= -z <= K.DOOR_S[1]) and x <= K.oml(y1, K.R_TANK - K.SKIN_T) - K.HINGE_R and y1 <= K.CHEEK_Y[0],
                      f"{b}.{n} outside door cavity at 0.60: s={-z:.3f} n={x:.3f}")
                sag = max(sag, K.ARM_OFF - K.ARM_HD - x)
    check(sag <= 0.080, f"folded strut hangs {sag * 1000:.0f} mm below the truss cheeks")
    print(f"   folded strut: between both cheeks, {sag * 1000:.0f} mm max below their lower edge")
    tuck = next(t for t in sorted(SAMPLES, reverse=True) if t <= 0.6 and max(
        -K.to_local(K.pose(t)["frames"]["clam"], v)[1] for _, p, _, _ in K.world_prims(K.pose(t))["strut_rod"] for v in p) <= K.DOOR_S[1])
    check(tuck >= 0.40, f"knee clevis under the skirt only at t={tuck}")
    past = max(-K.to_local(clam, v)[1] for _, p, _, _ in wp["strut_rod"] for v in p) - K.DOOR_S[1]
    print(f"   rod eye {past * 1000:.0f} mm past the skirt at 0.60, fully under it from t <= {tuck:.2f}")
    # rigid with the arm through phase 2 -> stays tucked for every t <= 0.60
    for t in (x for x in SAMPLES if x <= 0.6):
        st = K.pose(t)
        check(abs(st["alpha"] - st["theta"] + K.STRUT_TILT) < 1e-9 and abs(st["l_st"] - K.L_ST_RET) < 1e-9, f"strut not tucked at t={t}")
    for t in (x for x in SAMPLES if x >= 0.6):
        st = K.pose(t)
        for k in ("theta", "phi", "psi", "l_up", "l_sh", "hinge"):
            check(st[k] == s1[k], f"{k} moves during phase 1 at t={t}")
    prev, step, reach = None, 0.0, 0.0
    for i in range(401):
        st = K.pose(i / 400)
        fa, fb, port = st["frames"]["hose_a"], st["frames"]["hose_b"], K.to_world(st["frames"]["strut_housing"], (0.0, -K.HOSE_PORT_BACK))
        ends = (K.to_world(fa, (0.0, K.HOSE_LINK)), K.to_world(fb, (0.0, K.HOSE_LINK)))
        check(math.dist(*ends) < 1e-6 and math.dist(fb[:2], port) < 1e-6, f"hose union or crimp open at t={i / 400}")
        ang = [K.to_local(st["frames"]["truss"], e) for e in ends[:1]][0]
        if prev:
            step = max(step, math.dist(prev, ang))
        prev, reach = ang, max(reach, math.dist(fa[:2], fb[:2]))
    check(step < 0.03, f"hose union jumps {step * 1000:.0f} mm between samples")
    print(f"   rigid hose: 2 x {K.HOSE_LINK * 1000:.0f} mm links, max chord {reach * 1000:.0f} mm, both crimps and union closed at every t")
    print(f"5. latch error {pin * 1000:.4f} mm; eye-to-socket at 0.60 = {empty * 1000:.0f} mm; "
          f"strut {K.L_ST_RET:.3f} -> {K.L_ST_DEP:.3f} m, fold {math.degrees(K.ALPHA_DEP - K.THETA_DEP + K.STRUT_TILT):.1f} deg")

    check(K.blender_to_unity((0, 0, 1)) == (0, 1, 0), "+Z must map to Unity +Y")
    check(K.blender_to_unity((0, 0, -1)) == (0, -1, 0), "-Z must map to Unity -Y")
    foot0 = K.blender_to_unity((s0["ankle"][0], 0.0, s0["ankle"][1]))
    foot1 = K.blender_to_unity((s1["ankle"][0], 0.0, s1["ankle"][1]))
    check(foot1[0] > foot0[0] + 1.0 and foot1[1] < foot0[1] - 1.5, "deploy must move outward and Unity -Y")
    print("6. axis law: Blender +Z -> Unity +Y; deploy moves outward and toward Unity -Y")

    check(sorted({a for s in K.LEG_SETS.values() for a in s}) == list(K.LEG_AZIMUTHS), "azimuth union != 8 transforms")
    half_w = K.BAY_HW
    for n, az in K.LEG_SETS.items():
        check(len(az) == n, f"{n}x count")
        gap = 360 / n
        check(all((b - a) % 360 == gap for a, b in zip(az, az[1:] + az[:1])), f"{n}x spacing")
        wall = math.radians(gap) * K.R_TANK - 2 * K.R_TANK * math.asin(half_w / K.R_TANK)
        corner = math.atan2(K.BAY_HW, K.BAY_FLOOR)
        check(math.radians(gap / 2) - corner > 0.1, f"{n}x bay floors break into each other")
        check(wall >= 0.40, f"{n}x solid wall {wall:.3f}")
        # a leg confined to |y| <= half_w, r >= bay floor never reaches the bisector plane
        check(K.BAY_FLOOR * math.tan(math.radians(gap / 2)) > half_w + 0.05 if n > 3 else True, f"{n}x legs touch")
        print(f"7. {n}x: arc {math.radians(gap) * K.R_TANK:.3f} m, solid wall between bays {wall:.3f} m")

    for n, (_, _, dia) in K.MOUNTS.items():
        pts = K.mount_nodes(n)
        check(len(pts) == n, f"{n}x mount count")
        for i, p in enumerate(pts):
            check(math.hypot(*p) + dia / 2 <= K.R_BULKHEAD, f"{n}x bell outside bulkhead")
            for q in pts[i + 1:]:
                check(math.dist(p, q) >= dia, f"{n}x bells overlap")
            for az in K.LEG_AZIMUTHS:
                a = math.radians(az)
                x, y = p[0] * math.cos(a) + p[1] * math.sin(a), -p[0] * math.sin(a) + p[1] * math.cos(a)
                d = math.hypot(max(0.0, K.NOTCH_BACK - x), max(0.0, abs(y) - K.NOTCH_HW))
                check(d - dia / 2 >= TOL, f"{n}x bell hits socket {az}: {(d - dia / 2) * 1000:.1f} mm")
    print("8. mounts:", {n: f"r={v[0]} bell<={v[2]}" for n, v in K.MOUNTS.items()})

    sole = s1["ankle"][1] - K.ANKLE_H
    drop = K.Z_BOT - sole
    check(2.15 <= drop <= 2.25 and drop - K.POODLE_DROP >= 0.65 and drop - K.SKIPPER_DROP >= 0.20, f"drop {drop:.4f}")
    check(5.15 <= 2 * s1["ankle"][0] <= 5.40, "stance diameter")
    check(abs(math.degrees(s1["psi"])) <= 0.1, "sole tilt")
    for t in SAMPLES:
        check(z_min(K.pose(t)) >= sole - 1e-6, f"hardware below ground plane at t={t}")
    print(f"9. sole z={sole:.4f} drop={drop:.4f} stance R={s1['ankle'][0]:.4f} (dia {2 * s1['ankle'][0]:.3f}); "
          f"Poodle +{drop - K.POODLE_DROP:.3f}, Skipper Bare +{drop - K.SKIPPER_DROP:.3f}; "
          f"shin {K.L_SH_STOW:.3f} -> {K.L_SH_DEP:.3f}, arm {K.L_UP_STOW:.3f} -> {K.L_UP_DEP:.3f}")

    print(f"\n{len(ERRORS)} errors")
    for e in ERRORS[:30]:
        print("  ERROR", e)
    return 1 if ERRORS else 0


if __name__ == "__main__":
    sys.exit(main())
