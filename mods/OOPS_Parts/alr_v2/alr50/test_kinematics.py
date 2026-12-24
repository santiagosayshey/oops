"""Offline proof for ALR-50 'Altair' Phase 1. Run: .venv/bin/python mods/OOPS_Parts/alr_v2/alr50/test_kinematics.py"""

from __future__ import annotations

import itertools
import math
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import kinematics as K  # noqa: E402

MIN_CLEAR = 0.002
STEPS = sorted({i / 120.0 for i in range(121)} | {0.0, K.T_STAGE2, K.T_STAGE1, 1.0})
FAILURES: list[str] = []


def check(name: str, ok: bool, detail: str) -> None:
    sys.stdout.write(f"[{'PASS' if ok else 'FAIL'}] {name}: {detail}\n")
    if not ok:
        FAILURES.append(name)


def lerp3(a: K.Vec3, b: K.Vec3, u: float) -> K.Vec3:
    return (a[0] + (b[0] - a[0]) * u, a[1] + (b[1] - a[1]) * u, a[2] + (b[2] - a[2]) * u)


def densify(loops: list[list[K.Vec3]], step: float) -> list[K.Vec3]:
    """Surface samples of a lofted skin (y >= 0 half, by symmetry)."""
    out = []
    for la, lb in zip(loops, loops[1:]):
        for j in range(len(la)):
            k = (j + 1) % len(la)
            nu = max(1, math.ceil(max(math.dist(la[j], lb[j]), math.dist(la[k], lb[k])) / step))
            nv = max(1, math.ceil(math.dist(la[j], la[k]) / step))
            for iu in range(nu + 1):
                p, q = lerp3(la[j], lb[j], iu / nu), lerp3(la[k], lb[k], iu / nu)
                out.extend(r for iv in range(nv) if (r := lerp3(p, q, iv / nv))[1] >= -1e-9)
    return out


def plate(profile: list[K.Vec2], y0: float, y1: float, step: float) -> list[K.Vec3]:
    """Perimeter samples (a, y, b) of a profile extruded over y."""
    out = []
    for a, b in zip(profile, profile[1:] + profile[:1]):
        m = max(1, math.ceil(math.dist(a, b) / step))
        out.extend((a[0] + (b[0] - a[0]) * i / m, y, a[1] + (b[1] - a[1]) * i / m) for i in range(m) for y in (y0, y1))
    return out


def ear_profile() -> list[K.Vec2]:
    arc = [(K.EAR_R * math.cos(a), K.EAR_R * math.sin(a)) for a in (math.radians(d) for d in range(0, -181, -15))]
    return [(0.125, 0.36), *arc, (-0.09, 0.36)]  # (n, s)


BLADE = densify(K.blade_loops(), 0.045)
SOLE = densify([K.sole_loop(K.SOLE_PAD_T, 0.0), K.sole_loop(K.SOLE_BEVEL, 0.0), K.sole_loop(0.0, K.SOLE_BEVEL)], 0.03)
EARS = plate(ear_profile(), *K.EAR_Y, 0.02)
BLADE_ALL = BLADE + SOLE + EARS


def cover_o(y: float) -> float:
    return math.sqrt(K.COVER_R**2 - y * y) - K.R_FRAME_HINGE


def cover_inner_o(half_w: float) -> float:
    """The door's inner skin is a flat chord between its edges."""
    return math.sqrt((K.COVER_R - K.COVER_T) ** 2 - half_w**2) - K.R_FRAME_HINGE


def frame_points() -> list[K.Vec3]:
    """(o, y, d) samples of the curved door, cheeks and guide shroud."""
    pts = []
    rows = K.door_rows()
    for (d0, w0), (d1, w1) in zip(rows, rows[1:]):
        m = max(1, math.ceil((d1 - d0) / 0.04))
        for i in range(m + 1):
            d, w = d0 + (d1 - d0) * i / m, w0 + (w1 - w0) * i / m
            for k in range(7):
                pts += [(cover_o(w * k / 6), w * k / 6, d), (cover_inner_o(w), w * k / 6, d)]
    pts += plate(list(K.CHEEK_PROFILE), *K.CHEEK_Y, 0.05)
    for d in (K.BARREL_D[0], 0.9, 1.7, K.BARREL_D[1]):
        r = K.BARREL_R if d < 0.0 else K.SHROUD_R
        pts += [(K.AXIS_O + r * math.cos(a), r * math.sin(a), d) for a in (math.pi * i / 12 for i in range(13))]
    return pts


FRAME = frame_points()


def test_static() -> None:
    top = K.Z_HINGE + K.L_BLADE
    check("tank height", 4.85 <= K.H_TANK <= 5.05, f"H={K.H_TANK:.3f} m ({K.H_TANK / K.D_TANK:.3f} D)")
    check("stowed collar", 0.25 <= K.Z_TOP - top <= 0.30, f"{K.Z_TOP - top:.3f} m above blade nose")
    check("ground drop", 2.35 <= K.GROUND_DROP <= 2.55, f"{K.GROUND_DROP:.4f} m below Z_aft")
    stance = 2 * max(K.blade_to_leg(s, n, y, K.PHI_DEP)[0] for n, y, s in SOLE)
    check("stance", 10.8 <= stance <= 11.4, f"{stance:.3f} m outer diameter")
    check("Vector clearance", 0.60 <= K.GROUND_DROP - K.VECTOR_BELL_DEPTH <= 0.80,
          f"{K.GROUND_DROP - K.VECTOR_BELL_DEPTH:.3f} m")
    check("Mainsail/Mastodon clearance", K.GROUND_DROP - K.MAINSAIL_BELL_DEPTH >= 0.10,
          f"{K.GROUND_DROP - K.MAINSAIL_BELL_DEPTH:.3f} m")
    gaps = {
        "sleeve/barrel": K.BARREL_BORE - K.SLEEVE_R,
        "rod/sleeve": K.SLEEVE_BORE - K.ROD_R,
        "shroud/cover": cover_inner_o(K.POCKET_HALF_LO) - (K.AXIS_O + K.SHROUD_R),
        "shroud/cheek": K.CHEEK_Y[0] - K.SHROUD_R,
        "sleeve collar/cheek": K.CHEEK_Y[0] - K.SLEEVE_COLLAR_R,
        "rod end/cradle": K.PIN_D_RETRACTED - K.ROD_D[1] - 0.060,
        "trunnion/cheek": K.CHEEK_Y[0] - K.TRUNNION_HALF_L,
        "eye/cradle": K.CRADLE_Y0 - K.EYE_HALF_W,
        "trunnion/slot": K.SLOT_HALF_W - K.TRUNNION_R,
        "ear/lug": K.EAR_Y[0] - K.LUG_Y[1],
        "web/lug": K.S_BODY0 - math.hypot(K.R_HINGE - K.BAY_BACK_X, 0.17),
        "pivot boss/cheek": K.PIVOT_BOSS_Y0 - K.CHEEK_Y[1],
        "bay/ear": K.BAY_HALF_W - K.EAR_Y[1],
        "pivot boss/door": cover_inner_o(K.POCKET_HALF_HI - K.DOOR_GAP) - max(
            K.PIVOT_BOSS_O * math.cos(a) + K.PIVOT_R * math.sin(a) for a in (0.0, K.ALPHA_DEP / 2, K.ALPHA_DEP)),
        "pivot pin/door": cover_inner_o(K.POCKET_HALF_HI - K.DOOR_GAP) - K.PIVOT_PIN_R,
        "bulkhead/cap": K.Z_SHELL_CAP - K.Z_BULKHEAD,
        "bay floor/cap": K.BAY_Z0 - K.Z_SHELL_CAP,
        "collar/barrel mouth": K.SLEEVE_COLLAR_D0 - K.BARREL_D[1],
        "eye/sleeve mouth": K.PIN_D_RETRACTED - K.EYE_R - K.SLEEVE_D[1],
    }
    worst = min(gaps, key=lambda k: gaps[k])
    check("static clearances", gaps[worst] >= MIN_CLEAR, f"min {gaps[worst] * 1e3:.1f} mm ({worst})")
    y_planes = sorted([K.LUG_Y[0], K.LUG_Y[1], *K.EAR_Y, K.interp(K.T_W, 0), K.interp(K.T_W, K.S_PAINT0), K.BAY_HALF_W])
    p_planes = sorted([*K.CHEEK_Y, K.PIVOT_BOSS_Y0, K.POCKET_HALF_HI - K.DOOR_GAP, K.POCKET_HALF_HI])
    r_planes = sorted([K.COVER_R - K.COVER_T, K.COVER_R, K.R_TANK + K.HULL_GAP])
    step = min(b - a for ps in (y_planes, p_planes, r_planes) for a, b in zip(ps, ps[1:]))
    check("no coplanar faces", step >= MIN_CLEAR, f"closest parallel skins {step * 1e3:.1f} mm apart")


def test_proportions() -> None:
    w = {s: 2.0 * K.interp(K.T_W, s) for s in (0.74, 2.30, K.L_BLADE)}
    check("blade root width", 0.94 <= w[0.74] <= 1.04, f"{w[0.74]:.3f} m")
    check("blade mid width", 0.62 <= w[2.30] <= 0.70, f"{w[2.30]:.3f} m at s=2.30")
    check("blade tip width", 0.44 <= w[K.L_BLADE] <= 0.50, f"{w[K.L_BLADE]:.3f} m, ratio {w[0.74] / w[K.L_BLADE]:.2f}:1")
    slopes = [(b[1] - a[1]) / (b[0] - a[0]) for a, b in itertools.pairwise(K.T_W) if a[0] >= K.S_PAINT0]
    check("blade narrows monotonically", all(m < 0.0 for m in slopes), f"{len(slopes)} spans")
    n0, n1 = K.interp(K.T_N_OUT, 0.74), K.interp(K.T_N_OUT, K.L_BLADE)
    check("blade depth", 0.66 <= n0 <= 0.74 and 0.46 <= n1 <= 0.52, f"n_out {n0:.3f} m root, {n1:.3f} m tip")
    check("blade aspect", K.L_BLADE / w[0.74] <= 4.35, f"{K.L_BLADE / w[0.74]:.2f}:1")
    half = math.radians(30.0)
    gaps = {}
    for t in (0.0, 0.2, K.T_STAGE2, 1.0):
        phi = K.evaluate_state(t).phi
        pts = (K.blade_to_leg(s, n, y, phi) for n, y, s in BLADE_ALL)
        gaps[t] = 2.0 * min(x * math.sin(half) - y * math.cos(half) for x, y, _ in pts)  # mirror plane at 30 deg
    check("6-leg neighbour clearance", min(gaps.values()) >= 1.20,
          ", ".join(f"t={t:.2f}: {g:.3f} m" for t, g in gaps.items()))


def blade_floor_clearance(s: float, n: float, y: float) -> float:
    """Distance from a trough-side point to the blade solid (floor polyline + rail walls)."""
    wall = K.interp(K.T_W, s) - K.RAIL_W - abs(y)
    if n < K.n_inner(s, 0.2):
        wall = math.hypot(max(0.0, wall), K.n_inner(s, 0.2) - n)
    best = wall
    pts = [(x, K.n_inner(x, 0.15) + K.interp(K.T_TROUGH, x)) for x in K.BLADE_STATIONS if x > 0.8] + [(4.0, 0.1)]
    if n >= K.interp(tuple(pts), s):
        return -1.0
    for (s0, n0), (s1, n1) in zip(pts, pts[1:]):
        l2 = (s1 - s0) ** 2 + (n1 - n0) ** 2
        u = min(1.0, max(0.0, ((s - s0) * (s1 - s0) + (n - n0) * (n1 - n0)) / l2))
        best = min(best, math.hypot(s - s0 - u * (s1 - s0), n - n0 - u * (n1 - n0)))
    return best


def pusher_points(rod_ext: float, sleeve_ext: float) -> list[K.Vec3]:
    """(o, y, d) samples of sleeve, rod, eye and trunnion."""
    pts = []
    angles = [math.pi * i / 8 for i in range(9)]
    for r, (d0, d1), ext in ((K.SLEEVE_COLLAR_R, K.SLEEVE_D, sleeve_ext), (K.ROD_R, K.ROD_D, rod_ext)):
        pts += [(K.AXIS_O + r * math.cos(a), r * math.sin(a), d1 + ext - (d1 - d0) * i / 40)
                for i in range(41) for a in angles]
    pin = K.PIN_D_RETRACTED + rod_ext
    for r, y in ((K.EYE_R, K.EYE_HALF_W), (K.TRUNNION_R, K.TRUNNION_HALF_L)):
        pts += [(K.AXIS_O + r * math.cos(2 * a), y, pin + r * math.sin(2 * a)) for a in angles]
    return pts


def test_sweep() -> None:
    lo = {"blade/tank": (9.0, 0.0), "frame/pocket": (9.0, 0.0), "blade/closed frame": (9.0, 0.0),
          "pusher/blade": (9.0, 0.0), "frame/blade": (9.0, 0.0)}

    def note(key: str, v: float, t: float) -> None:
        if v < lo[key][0]:
            lo[key] = (v, t)

    r_min_low = 9.0
    for t in STEPS:
        st = K.evaluate_state(t)
        blade_moving = t <= K.T_STAGE2 or t == 1.0
        if blade_moving:
            for n, y, s in BLADE_ALL:
                x, yy, z = K.blade_to_leg(s, n, y, st.phi)
                note("blade/tank", K.tank_clearance(x, yy, z), t)
                if t <= K.T_STAGE2 and K.POCKET_Z0 < z < K.POCKET_Z1 and yy < K.POCKET_HALF_LO:
                    note("blade/closed frame", math.hypot(x, yy) - K.COVER_R, t)
                if z < K.Z_AFT:
                    r_min_low = min(r_min_low, x)
        if t >= K.T_STAGE2:
            for o, y, d in FRAME:
                x, yy, z = K.frame_to_leg(d, o, y, st.alpha)
                note("frame/pocket", K.tank_clearance(x, yy, z), t)
                s, n = K.leg_to_blade(x, z, st.phi)
                # The planted blade lies in s >= -EAR_R, n >= inner skin; either half-space separates it.
                note("frame/blade", max(K.n_inner(max(s, 0.74), 0.3) - n, -s - K.EAR_R), t)
        if t >= K.T_STAGE1:
            for o, y, d in pusher_points(st.rod_ext, st.sleeve_ext):
                x, yy, z = K.frame_to_leg(d, o, y, st.alpha)
                s, n = K.leg_to_blade(x, z, st.phi)
                if s > 0.9 and n > -0.3:
                    note("pusher/blade", blade_floor_clearance(s, n, yy), t)
    for key, (v, t) in lo.items():
        need = 0.003 if key == "blade/closed frame" else MIN_CLEAR
        check(f"sweep {key}", need <= v < 9.0, f"min {v * 1e3:.2f} mm at t={t:.3f} over {len(STEPS)} steps")
    check("blade clears engine envelope", r_min_low > K.R_SKIRT_INNER, f"min radius below Z_aft {r_min_low:.3f} m")


def test_stages() -> None:
    dep, s1, s2, sto = (K.evaluate_state(t) for t in (1.0, K.T_STAGE1, K.T_STAGE2, 0.0))
    err = math.dist(dep.pin, dep.saddle)
    check("stage 1 pin engagement", err < 0.001, f"{err * 1e6:.3f} um, alpha={math.degrees(K.ALPHA_DEP):.3f} deg")
    tip = K.PIN_D_RETRACTED + s1.rod_ext + K.EYE_R
    check("stage 1 full retraction", tip < K.door_rows()[-1][0] and s1.rod_ext < 1e-9 and s1.phi == dep.phi
          and s1.alpha == dep.alpha, f"eye tip d={tip:.3f} m inside frame d={K.door_rows()[-1][0]:.3f} m")
    eng1 = K.BARREL_D[1] - (K.SLEEVE_D[0] + K.STROKE / 2)
    eng2 = (K.SLEEVE_D[1] + K.STROKE / 2) - (K.ROD_D[0] + K.STROKE)
    check("stage engagement at full stroke", min(eng1, eng2) >= 0.25, f"{eng1:.3f} / {eng2:.3f} m, stroke {K.STROKE:.3f} m")
    mono = all(a.rod_ext <= b.rod_ext + 1e-12 and a.alpha <= b.alpha + 1e-12 and a.phi <= b.phi + 1e-12
               for a, b in itertools.pairwise(K.evaluate_state(t) for t in STEPS))
    check("monotonic sequenced motion", mono, "phi, alpha and stroke never reverse")
    closed = [K.frame_to_leg(d, o, y, s2.alpha) for o, y, d in FRAME]
    r_max = max(math.hypot(x, y) for x, y, _ in closed)
    check("stage 2 flush closure", abs(s2.alpha) < 1e-9 and r_max <= K.R_TANK and s2.phi == dep.phi,
          f"r_max={r_max:.4f} m <= {K.R_TANK:.3f} m")
    z = [K.blade_to_leg(s, n, y, sto.phi)[2] for n, y, s in BLADE_ALL]
    check("stowed flush vertical", abs(sto.phi) < 1e-9, f"phi={math.degrees(sto.phi):.6f} deg")
    check("stowed no aft overhang", min(z) >= K.Z_AFT and max(z) <= K.Z_TOP,
          f"z in [{min(z):.3f}, {max(z):.3f}], tank [{K.Z_AFT:.3f}, {K.Z_TOP:.3f}]")
    rim = K.offset_polygon(K.pocket_outline(), -K.BEZEL)  # full bezel, not just the opening
    zs = [z for _, z in rim]
    side = min(K.interp(K.T_W, z - K.Z_HINGE) - abs(y) for y, z in rim)
    s_nose = K.s_on_plane(K.interp(K.T_N_OUT, K.S_SECTION_TIP), K.SOLE_C)
    ends = min(min(zs) - K.Z_HINGE - K.S_PAINT0, s_nose - (max(zs) - K.Z_HINGE))
    check("pocket coverage", min(side, ends) >= 0.025, f"side margin {side * 1e3:.1f} mm, end margin {ends * 1e3:.0f} mm")
    want = (math.sin(K.THETA_DEP), 0.0, math.cos(K.THETA_DEP))
    e1, e0 = math.dist(dep.sole_n, (0, 0, -1)), math.dist(sto.sole_n, want)
    check("rigid oblique sole normal", max(e0, e1) < 1e-9, f"deployed (0,0,-1), stowed ({want[0]:.4f},0,{want[2]:.4f})")
    flat = [K.blade_to_leg(s, n, y, dep.phi)[2] for n, y, s in K.sole_loop(0.0, K.SOLE_BEVEL)]
    check("sole flat on ground", max(abs(v - K.Z_SOLE_DEPLOYED) for v in flat) < 1e-9, f"z={K.Z_SOLE_DEPLOYED:.4f} m")
    base = K.sole_loop(0.0, 0.0)
    for inset in (K.SOLE_BEVEL, 0.046, 0.056):
        ring = K.sole_loop(0.0, inset)
        along = [sum((b[k] - a[k]) * (d[k] - c[k]) for k in range(3))
                 for a, b, c, d in zip(base, base[1:] + base[:1], ring, ring[1:] + ring[:1])]
        check(f"sole inset {inset * 1e3:.0f} mm never crosses itself", min(along) > 0.0, f"{len(ring)} corners")
    low = min(K.blade_to_leg(s, n, y, dep.phi)[2] for n, y, s in BLADE_ALL)
    check("nothing below sole", low >= K.Z_SOLE_DEPLOYED - 1e-9, f"lowest {low:.4f} m")


def test_layout() -> None:
    used = sorted({a for s in K.LEG_SETS.values() for a in s})
    check("8 shared leg transforms", tuple(used) == K.LEG_AZIMUTHS and len(used) == 8, str(K.LEG_AZIMUTHS))
    even = all(len(s) == n and {b - a for a, b in itertools.pairwise((*s, 360))} == {360 // n}
               for n, s in K.LEG_SETS.items())
    check("3/4/6 sets evenly spaced", even, str(K.LEG_SETS))
    for name, m in K.ENGINE_MOUNTS.items():
        pairs = list(itertools.combinations(m.nodes, 2))
        gap = min((math.dist(a, b) for a, b in pairs), default=math.inf) - m.max_od
        edge = K.R_TANK - max(math.hypot(*p) for p in m.nodes) - m.max_od / 2
        ok = len(m.nodes) == int(name[:-1]) and gap >= 0.0 and edge >= 0.0
        check(f"EngineMount {name}", ok, f"OD {m.max_od:.3f} m, {len(pairs)} pairs, gap {gap:.3f} m, edge {edge:.3f} m")
    unity = [K.to_unity(p) for p in ((1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0))]
    check("Blender->Unity axes", unity == [(1, 0, 0), (0, 0, 1), (0, 1, 0)], "+Z->+Y up, +Y->+Z, +X->+X")
    h = math.sqrt(0.5)
    x, y, z, w = K.quat_to_unity((h, 0.0, h, 0.0))  # Blender +90 deg about +Y maps +Z -> +X
    # Rotating Unity up (0,1,0) by the converted quaternion must land on Unity +X.
    up = (2 * (x * y - w * z), 1 - 2 * (x * x + z * z), 2 * (y * z + w * x))
    check("Unity rotation handedness", math.dist(up, (1, 0, 0)) < 1e-9, f"up -> ({up[0]:.1f}, {up[1]:.1f}, {up[2]:.1f})")
    for fuel, res in K.FUEL_TYPES.items():
        sys.stdout.write(f"       {fuel:15s} {res}  dry {K.dry_mass(fuel):.2f} t  prop {K.propellant_mass(fuel):.2f} t\n")
    check("fuel between S4-64 and S4-128", 6400 < K.FUEL_UNITS < 12800, f"{K.FUEL_UNITS} units")


def main() -> int:
    test_static()
    test_proportions()
    test_stages()
    test_sweep()
    test_layout()
    sys.stdout.write(f"\n{'PASS' if not FAILURES else 'FAIL'}: {len(FAILURES)} errors {FAILURES or ''}\n")
    return 1 if FAILURES else 0


if __name__ == "__main__":
    raise SystemExit(main())
