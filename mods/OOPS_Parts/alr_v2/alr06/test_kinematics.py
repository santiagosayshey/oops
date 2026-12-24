"""Numeric proof for the ALR-06 contract. Run: .venv/bin/python <this file>"""

from __future__ import annotations

import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import actuator
import collar
import footpad
import kinematics as K
import materials_pbr
import primary_leg

STEPS = 101
TS = [i / (STEPS - 1) for i in range(STEPS)]
MM = 1000.0
MIN_GAP = 0.002
PARTS = collar.parts() + primary_leg.parts() + actuator.parts() + footpad.parts()
FAILS: list[str] = []


def check(label, ok, detail):
    print(f"[{'PASS' if ok else 'FAIL'}] {label:<58} {detail}")
    if not ok:
        FAILS.append(label)


def gap_check(label, best, need=MIN_GAP):
    d, t, who = best
    check(label, d >= need, f"min {d * MM:7.2f} mm at t={t:.2f} ({who}), need >= {need * MM:.1f}")


def world(part, pose):
    o, m, _ = pose[part.group]
    return [K.add(o, K.apply(m, v)) for v in part.verts]


def cloud(part, pose):
    """Vertices plus edge midpoints and face centres of the real mesh, leg frame."""
    v = world(part, pose)
    pts = list(v)
    for f in part.faces:
        pts.append(tuple(sum(v[i][k] for i in f) / len(f) for k in range(3)))
        for a, b in zip(f, f[1:] + f[:1], strict=True):
            if a < b:
                pts.append(K.mul(K.add(v[a], v[b]), 0.5))
    return pts


def on(p, q, n=40):
    return [K.add(p, K.mul(K.sub(q, p), i / n)) for i in range(n + 1)]


def test_layout_and_axes():
    used = set().union(*K.LEG_SETS.values())
    check("8 leg roots cover 3/4/6 sets exactly", used == set(K.LEG_AZIMUTHS) and len(used) == 8, str(K.LEG_AZIMUTHS))
    even = all(
        {(b - a) % 360 for a, b in zip(s, s[1:] + s[:1], strict=True)} == {360 // n} and len(s) == n
        for n, s in K.LEG_SETS.items()
    )
    check("3/4/6 sets evenly spaced", even, "120 / 90 / 60 deg")
    axes = [K.to_unity(a) for a in ((1, 0, 0), (0, 1, 0), (0, 0, 1))]
    check("Blender (X,Y,Z) -> Unity (X,Z,Y)", axes == [(1, 0, 0), (0, 0, 1), (0, 1, 0)], "+Z -> +Y up, +Y -> +Z")
    err = quat = ortho = jump = 0.0
    prev = None
    for t in TS:
        pose = K.pose(t)
        for g, (_, m, q) in pose.items():
            mq = K.matrix_from_quat(q)
            quat = max(quat, max(abs(m[i][j] - mq[i][j]) for i in range(3) for j in range(3)))
            det = K.dot(K.cross(m[0], m[1]), m[2])
            ortho = max(ortho, abs(det - 1.0))
            mu = K.matrix_from_quat(K.quat_to_unity(q))
            for v in ((0.3, 0.1, 0.7), (-0.2, 0.9, 0.4)):
                a, b = K.to_unity(K.apply(m, v)), K.apply(mu, K.to_unity(v))
                err = max(err, K.norm(K.sub(a, b)))
            if prev:
                jump = max(jump, K.norm(K.sub(q[1:], prev[g][2][1:])) + abs(q[0] - prev[g][2][0]))
        prev = pose
    check("Quaternions match matrices, det = +1", quat < 1e-9 and ortho < 1e-9, f"max err {max(quat, ortho):.1e}")
    check("Unity quaternion conversion consistent", err < 1e-9, f"max err {err:.1e}")
    check("Quaternions continuous (no sign flips)", jump < 0.2, f"max step {jump:.3f}")


def test_timeline():
    ang = [K.leg_angle_deg(t) for t in TS]
    ln = [K.leg_length(t) for t in TS]
    check("Leg angle strictly monotonic", all(b > a for a, b in zip(ang, ang[1:], strict=False)), f"{ang[0]:.1f} -> {ang[-1]:.1f} deg")
    check("Leg length monotonic", all(b >= a - 1e-12 for a, b in zip(ln, ln[1:], strict=False)), f"{ln[0]:.3f} -> {ln[-1]:.3f} m")
    got = [K.stance_deg(t) for t in (0.0, K.T_WIDE, 1.0)]
    check("Stance at 0/70/100 %", all(abs(a - b) < 1e-9 for a, b in zip(got, (180, 60, 46), strict=True)), f"{got} deg from -Z")
    worst = 0.0
    for t in TS:
        pose = K.pose(t)
        z = K.apply(pose["UpperTube"][1], (0, 0, 1))
        worst = max(worst, K.norm(K.sub(z, K.unit(K.sub(pose["InnerPiston"][0], pose["UpperTube"][0])))))
    check("UpperTube local +Z points hinge A -> ankle P", worst < 1e-9, f"max err {worst:.1e}")


def test_pad():
    worst = 0.0
    for t in TS:
        if t >= K.T_WIDE:
            sole = K.apply(K.pose(t)["AnkleGimbal"][1], (0, 0, -1))
            worst = max(worst, math.degrees(math.acos(min(1.0, -sole[2]))))
    check("Sole normal = -Z over t 0.70..1.00", worst < 0.05, f"max tilt {worst:.6f} deg")
    m = K.pose(0.0)["AnkleGimbal"][1]
    sole, top = K.apply(m, (0, 0, -1)), K.apply(m, (0, 0, 1))
    ok = K.norm(K.sub(sole, (-1, 0, 0))) < 1e-9 and K.norm(K.sub(top, (1, 0, 0))) < 1e-9
    check("Stowed: sole inward -X, dish top outward +X", ok, f"sole {tuple(round(c, 6) for c in sole)}")
    z = K.sole_z(1.0)
    spark, ant = K.SPARK_Z - z, K.ANT_Z - z
    check("Nominal sole 35..60 mm below Spark exit", 0.035 <= spark <= 0.060, f"z = {z:.4f} m, gap {spark * MM:.1f} mm")
    check("Nominal sole > 150 mm below Ant exit", ant > 0.150, f"gap {ant * MM:.1f} mm")
    first = next(t / 1000 for t in range(700, 1001) if K.sole_z(t / 1000) <= K.SPARK_Z)
    print(f"       note: soles drop below the Spark exit from {first * 100:.0f} % deploy ({K.stance_deg(first):.1f} deg)")
    hi = max(K.sole_z(t) for t in TS if t >= K.T_WIDE)
    check("Ant cleared over 70..100 %", hi <= K.ANT_Z, f"highest sole z = {hi:.4f} m")


def test_telescopes():
    rows = [(t, K.telescope(t)) for t in TS]
    for key, need in (
        ("leg_engage", K.ENGAGE_MIN),
        ("brace_engage", K.ENGAGE_MIN),
        ("leg_bottom", K.BOTTOM_MIN),
        ("brace_bottom", K.BOTTOM_MIN),
    ):
        t, v = min(((t, r[key]) for t, r in rows), key=lambda x: x[1])
        check(f"Telescope {key}", v >= need, f"min {v * MM:.1f} mm at t={t:.2f}, need >= {need * MM:.0f}")
    spare = min(r["leg_engage"] for _, r in rows) - K.ENGAGE_MIN
    print(f"       note: runtime leg over-extension available before 35 mm engagement: {spare * MM:.1f} mm")


def test_clearances():
    inf = (9.0, 0.0, "")
    tank = brace = foot = lug = engine = stow_foot_rod = inf
    lugs = [(p.name, cloud(p, K.pose(0.0))) for p in PARTS if p.group == "Lugs" and not p.joint]
    # One "leg" here = everything that moves; neighbours are compared as capsules + pad sphere.
    neigh = dict.fromkeys(K.LEG_SETS, inf)
    neigh_lug = dict.fromkeys(K.LEG_SETS, inf)
    lug_pts = [q for _, c in lugs for q in c]
    for t in TS:
        caps, pose = K.capsules(t), K.pose(t)
        moving = [p for p in PARTS if p.group != "Lugs" and not p.joint]
        clouds = {(p.group, p.name): cloud(p, pose) for p in moving if p.group in ("AnkleGimbal", "InnerPiston")}
        for n, (a, b, r) in caps.items():
            for q in on(a, b):
                tank = min(tank, (K.point_cylinder(q, K.R_TANK, 0.0, K.TANK_TOP) - r, t, n))
                engine = min(engine, (K.point_cylinder(q, K.R_TANK - 0.0125, K.SPARK_Z, 0.0) - r, t, n))
            for name, pts in lugs:
                d = min(K.point_seg(q, a, b) for q in pts) - r
                lug = min(lug, (d, t, f"{n} / {name}"))
        for (g, n), pts in clouds.items():
            for q in pts:
                tank = min(tank, (K.point_cylinder(q, K.R_TANK, 0.0, K.TANK_TOP), t, n))
                engine = min(engine, (K.point_cylinder(q, K.R_TANK - 0.0125, K.SPARK_Z, 0.0), t, n))
            if g == "AnkleGimbal":
                for c, (a, b, r) in caps.items():
                    d = min(K.point_seg(q, a, b) for q in pts) - r
                    foot = min(foot, (d, t, f"{n} / {c}"))
                    if t == 0.0 and c in ("piston", "barrel", "gland_nut"):
                        stow_foot_rod = min(stow_foot_rod, (d, t, f"{n} / {c}"))
        for m in ("barrel", "gland_nut", "piston"):
            for c in caps:
                if c[-2:] in ("_L", "_R"):
                    d = K.seg_seg(*caps[m][:2], *caps[c][:2]) - caps[m][2] - caps[c][2]
                    brace = min(brace, (d, t, f"{m} / {c}"))
        d = min(
            K.seg_seg(*caps[a][:2], *caps[b][:2]) - caps[a][2] - caps[b][2]
            for a in caps
            for b in caps
            if a.endswith("_L") and b.endswith("_R")
        )
        brace = min(brace, (d, t, "brace L / brace R"))
        # neighbouring legs, conservative 61 mm sphere for the whole pad
        pad = (pose["AnkleGimbal"][0], K.add(pose["AnkleGimbal"][0], (0, 0, 1e-6)), 0.061)
        full = {**caps, "footpad": pad}
        for n, azs in K.LEG_SETS.items():
            step = azs[1] - azs[0]
            other = {k: (K.place(a, step), K.place(b, step), r) for k, (a, b, r) in full.items()}
            for a, ca in full.items():
                for b, cb in other.items():
                    d = K.seg_seg(*ca[:2], *cb[:2]) - ca[2] - cb[2]
                    neigh[n] = min(neigh[n], (d, t, f"{a} / {b}'"))
    gap_check("Tank vs moving parts (need 4 mm at pad, 2 mm all)", tank, 0.004)
    gap_check("Main leg vs V-braces, brace vs brace", brace)
    gap_check("Footpad vs rod / barrel / braces", foot)
    gap_check("Stowed footpad vs piston rod & barrel", stow_foot_rod, 0.004)
    gap_check("Moving members vs lug hardware", lug)
    gap_check("Everything vs full 0.600 m column to Spark Z=-0.40", engine)
    for n, azs in K.LEG_SETS.items():
        gap_check(f"{n}-leg: neighbouring moving legs", neigh[n])
        step = azs[1] - azs[0]
        half = max(math.atan2(q[1], q[0]) for q in lug_pts)
        d = 2 * K.R_TANK * math.sin(math.radians(step) / 2 - half)
        neigh_lug[n] = (d, 0.0, "lug / lug'")
        gap_check(f"{n}-leg: neighbouring lug edges", neigh_lug[n], 0.020)
    seat = min(math.hypot(q[0], q[1]) for p in PARTS if p.group == "Lugs" for q in world(p, K.pose(0.0)))
    gap = seat - K.R_TANK
    check("Lug pads seated on hull (fixed contact, no intersection)", 0 < gap <= 0.001, f"bond line {gap * MM:.2f} mm")


def test_brace_shoulder():
    """Exact revolved-sleeve surface vs densely sampled lug cheek edges."""
    prof = [(r, h, 0.0) for r, h in actuator.SLEEVE_PROFILE]
    pose0 = K.pose(0.0)
    edges = []
    for p in PARTS:
        if p.name.startswith("BraceEar") and p.name.endswith("_1"):
            v = world(p, pose0)
            es = {tuple(sorted(e)) for f in p.faces for e in zip(f, f[1:] + f[:1], strict=True)}
            edges += [(p.name, q) for a, b in es for q in on(v[a], v[b], 12)]
    best = {}
    for t in TS:
        o, m, _ = K.pose(t)["BraceSleeve_L"]
        x, y, z = zip(*m, strict=True)
        for name, q in edges:
            d = K.sub(q, o)
            rh = (math.hypot(K.dot(d, x), K.dot(d, y)), K.dot(d, z), 0.0)
            gap = min(K.point_seg(rh, a, b) for a, b in zip(prof, prof[1:], strict=False))
            for key in ("sweep", "stowed") if t == 0.0 else ("sweep",):
                best[key] = min(best.get(key, (9.0, 0.0, "")), (gap, t, name))
    gap_check("Stowed brace shoulder vs lug cheeks", best["stowed"], 0.004)
    gap_check("Brace sleeve vs lug cheeks, full sweep", best["sweep"])


def test_stowed_floor():
    pose = K.pose(0.0)
    z, who = min((q[2], p.name) for p in PARTS for q in world(p, pose))
    check("Zero hardware below Z = 0 when stowed", z >= 0.0, f"lowest mesh point {z * MM:.2f} mm ({who})")
    z = min(q[2] for p in PARTS if p.group == "Lugs" for q in world(p, pose))
    check("Lug housing Z >= 0, hinge pin Z >= 18 mm", z >= 0 and K.A[2] >= 0.018, f"{z * MM:.1f} / {K.A[2] * MM:.1f} mm")


def _faces(pose):
    for i, p in enumerate(PARTS):
        v = world(p, pose)
        for f in p.faces:
            pts = [v[k] for k in f]
            n = (0.0, 0.0, 0.0)
            for a, b in zip(pts[1:], pts[2:], strict=False):
                n = K.add(n, K.cross(K.sub(a, pts[0]), K.sub(b, pts[0])))
            area = K.norm(n) / 2
            if area > 2e-7:
                n = K.mul(n, 0.5 / area)
                yield i, n, K.dot(n, pts[0]), pts


def _inside(p, poly, n):
    k = max(range(3), key=lambda a: abs(n[a]))
    a, b = [i for i in range(3) if i != k]
    hit = False
    for u, w in zip(poly, poly[1:] + poly[:1], strict=True):
        if (u[b] > p[b]) != (w[b] > p[b]):
            if p[a] < (w[a] - u[a]) * (p[b] - u[b]) / (w[b] - u[b]) + u[a]:
                hit = not hit
    return hit


def test_coplanar():
    total = 0
    for t in (0.0, 0.35, 0.7, 1.0):
        fs = list(_faces(K.pose(t)))
        for x, (i, n, d, pts) in enumerate(fs):
            for j, m, e, qts in fs[x + 1 :]:
                c = K.dot(n, m)
                if i == j or abs(c) < 0.999998 or abs(d - math.copysign(e, c * e)) > 5e-5:
                    continue
                for a, b in ((pts, qts), (qts, pts)):
                    mid = tuple(sum(p[k] for p in a) / len(a) for k in range(3))
                    probe = [mid] + [K.add(K.mul(p, 0.98), K.mul(mid, 0.02)) for p in a]
                    if any(_inside(p, b, n) for p in probe):
                        total += 1
                        print("       coplanar:", PARTS[i].name, PARTS[j].name, f"t={t}")
                        break
    check("Coplanar overlapping faces between parts", total == 0, f"{total} at t = 0, .35, .7, 1")


def test_polygons():
    """Any face with more than 4 corners must be planar-convex so every triangulator agrees."""
    bad = []
    for p in PARTS:
        for f in p.faces:
            if len(f) <= 4:
                continue
            v = [p.verts[i] for i in f]
            turns = [K.cross(K.sub(v[i], v[i - 1]), K.sub(v[(i + 1) % len(v)], v[i])) for i in range(len(v))]
            if any(K.dot(turns[0], c) <= 0 for c in turns[1:]):
                bad.append(p.name)
    check("Every n-gon convex (safe to triangulate)", not bad, f"{len(bad)} bad {bad[:4]}")


def test_budget():
    by = {}
    for p in PARTS:
        by[p.group] = by.get(p.group, 0) + p.tris
    n = sum(by.values())
    check("Tris per leg (incl. lugs) <= 3400", n <= 3400, f"{n} {by}")


def test_finishes():
    """Authored albedo / smoothness bands vs the Phase 2 ReStock targets (RGB lo-hi, smooth lo-hi)."""
    paint = {
        "slate": ((100, 112), (95, 127)),
        "white": ((189, 198), (46, 56)),
        "thermal": ((46, 56), (28, 42)),
        "titanium": ((148, 160), (105, 135)),
    }
    roles = {r for p in PARTS for r in p.roles}
    for name, ((c0, c1), (s0, s1)) in paint.items():
        spec = {r: materials_pbr.role_spec(name, r) for r in roles}
        ok = all(
            c0 <= min(spec[r].lo) and max(spec[r].hi) <= c1 and s0 <= spec[r].smooth[0] and spec[r].smooth[1] <= s1
            for r in ("tube", "sleeve")
        )
        same = all(spec[r] == materials_pbr.role_spec("slate", r) for r in ("dish", "sole", "fork"))
        calm = max(s.smooth[1] for s in spec.values()) <= 165 and max(max(s.hi) for s in spec.values()) <= 198
        check(f"Finish '{name}': bands, unpainted feet, no chrome", ok and same and calm, f"{len(roles)} roles")


def main():
    for fn in (
        test_layout_and_axes,
        test_timeline,
        test_pad,
        test_telescopes,
        test_clearances,
        test_brace_shoulder,
        test_stowed_floor,
        test_coplanar,
        test_polygons,
        test_budget,
        test_finishes,
    ):
        print(f"--- {fn.__name__}")
        fn()
    print(f"=== {len(FAILS)} errors ===")
    return 1 if FAILS else 0


if __name__ == "__main__":
    raise SystemExit(main())
