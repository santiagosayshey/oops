"""Offline proof for ALR-50 'Altair': 5.55 m legs at 45 deg, ALR-37 style mounts and the staged .mu. Run: .venv/bin/python mods/OOPS_Parts/alr_v2/alr50/test_kinematics.py"""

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
    for d in (K.BARREL_D[0], 0.9, 1.8, K.BARREL_D[1]):
        r = K.BARREL_R if d < 0.0 else K.SHROUD_R
        pts += [(K.AXIS_O + r * math.cos(a), r * math.sin(a), d) for a in (math.pi * i / 12 for i in range(13))]
    return pts


FRAME = frame_points()


def test_static() -> None:
    top = K.Z_HINGE + K.L_BLADE
    check("tank height", 4.85 <= K.H_TANK <= 5.05, f"H={K.H_TANK:.3f} m ({K.H_TANK / K.D_TANK:.3f} D)")
    check("stowed nose tuck", 1.00 <= top - K.Z_TOP <= 1.04, f"{top - K.Z_TOP:.3f} m above Z_top, beside the upper tank")
    check("leg spec", K.L_BLADE == 5.55 and abs(math.degrees(K.THETA_DEP) - 45.0) < 1e-9, f"{K.L_BLADE} m at 45 deg")
    check("ground drop", K.GROUND_DROP >= 3.58 and K.BULKHEAD_DROP >= 3.66,
          f"{K.GROUND_DROP:.4f} m below aft rim, {K.BULKHEAD_DROP:.4f} m below the engine plane")
    stance = 2 * max(K.blade_to_leg(s, n, y, K.PHI_DEP)[0] for n, y, s in SOLE)
    check("stance", 12.4 <= stance <= 12.6, f"{stance:.3f} m outer diameter")
    for name, height in K.ENGINE_HEIGHTS.items():
        check(f"engine height {name}", K.BULKHEAD_DROP - height >= 0.10, f"{height:.2f} m, {K.BULKHEAD_DROP - height:.3f} m to ground")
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
        "bulkhead/cap": K.CAP_H - K.DECK_H - K.DECK_T,
        "bay floor/housing": K.BAY_Z0 - K.Z_BULKHEAD - K.LEDGE_H,
        "bay floor/spoke strap": K.BAY_Z0 - K.Z_BULKHEAD - K.WEB_STRAP_TOP,
        "bay floor/cup rim": K.BAY_Z0 - K.Z_BULKHEAD - K.CUP_RIM_T,
        "bay back/recess wall": K.BAY_BACK_X - 0.012 - K.R_RECESS,
        "recess wall/deck": K.R_RECESS * math.cos(math.radians(3.75)) - K.DECK_R,
        "spoke/ledge": K.LEDGE_H - K.WEB_H,
        "ledge/cup lip": K.LEDGE_H - K.CUP_LIP,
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
    check("blade mid width", 0.62 <= w[2.30] <= 0.72, f"{w[2.30]:.3f} m at s=2.30")
    check("blade tip width", 0.44 <= w[K.L_BLADE] <= 0.50, f"{w[K.L_BLADE]:.3f} m, ratio {w[0.74] / w[K.L_BLADE]:.2f}:1")
    slopes = [(b[1] - a[1]) / (b[0] - a[0]) for a, b in itertools.pairwise(K.T_W) if a[0] >= K.S_PAINT0]
    check("blade narrows monotonically", all(m < 0.0 for m in slopes), f"{len(slopes)} spans")
    n0, n1 = K.interp(K.T_N_OUT, 0.74), K.interp(K.T_N_OUT, K.L_BLADE)
    check("blade depth", 0.66 <= n0 <= 0.74 and 0.46 <= n1 <= 0.52, f"n_out {n0:.3f} m root, {n1:.3f} m tip")
    check("blade aspect", K.L_BLADE / w[0.74] <= 5.60, f"{K.L_BLADE / w[0.74]:.2f}:1")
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
    pts = [(x, K.n_inner(x, 0.15) + K.interp(K.T_TROUGH, x)) for x in K.BLADE_STATIONS if x > 0.8] + [(5.3, 0.1)]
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
    lo = {"blade/tank": (9.0, 0.0), "nose/upper tank": (9.0, 0.0), "nose/live tank hoop": (9.0, 0.0), "frame/pocket": (9.0, 0.0), "blade/closed frame": (9.0, 0.0),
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
                if z > K.Z_TOP:
                    note("nose/upper tank", math.hypot(x, yy) - K.R_TANK, t)
                    note("nose/live tank hoop", math.hypot(x, yy) - K.UPPER_TANK_OBSTACLE_R, t)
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
    share = min(eng1 / (K.BARREL_D[1] - K.BARREL_D[0]), eng2 / (K.SLEEVE_D[1] - K.SLEEVE_D[0]))
    check("stage engagement at full stroke", share >= 0.15,
          f"{eng1:.3f} / {eng2:.3f} m = {share * 100:.1f}% of cylinder, stroke {K.STROKE:.3f} m")
    mono = all(a.rod_ext <= b.rod_ext + 1e-12 and a.alpha <= b.alpha + 1e-12 and a.phi <= b.phi + 1e-12
               for a, b in itertools.pairwise(K.evaluate_state(t) for t in STEPS))
    check("monotonic sequenced motion", mono, "phi, alpha and stroke never reverse")
    closed = [K.frame_to_leg(d, o, y, s2.alpha) for o, y, d in FRAME]
    r_max = max(math.hypot(x, y) for x, y, _ in closed)
    check("stage 2 flush closure", abs(s2.alpha) < 1e-9 and r_max <= K.R_TANK and s2.phi == dep.phi,
          f"r_max={r_max:.4f} m <= {K.R_TANK:.3f} m")
    z = [K.blade_to_leg(s, n, y, sto.phi)[2] for n, y, s in BLADE_ALL]
    check("stowed flush vertical", abs(sto.phi) < 1e-9, f"phi={math.degrees(sto.phi):.6f} deg")
    check("stowed no aft overhang", min(z) >= K.Z_AFT and max(z) <= K.Z_TOP + 1.04,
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
    unity = [K.to_unity(p) for p in ((1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0))]
    check("Blender->Unity axes", unity == [(1, 0, 0), (0, 0, 1), (0, 1, 0)], "+Z->+Y up, +Y->+Z, +X->+X")
    h = math.sqrt(0.5)
    x, y, z, w = K.quat_to_unity((h, 0.0, h, 0.0))  # Blender +90 deg about +Y maps +Z -> +X
    # Rotating Unity up (0,1,0) by the converted quaternion must land on Unity +X.
    up = (2 * (x * y - w * z), 1 - 2 * (x * x + z * z), 2 * (y * z + w * x))
    check("Unity rotation handedness", math.dist(up, (1, 0, 0)) < 1e-9, f"up -> ({up[0]:.1f}, {up[1]:.1f}, {up[2]:.1f})")
    for fuel, res in K.FUEL_TYPES.items():
        sys.stdout.write(f"       {fuel:15s} {res}  dry {K.dry_mass(fuel):.2f} t  prop {K.propellant_mass(fuel):.2f} t\n")
    check("fuel class unchanged", K.FUEL_UNITS == 11680 and abs(K.FUEL_ESTIMATE / K.FUEL_UNITS - 1.0) < 0.01,
          f"{K.FUEL_UNITS} units locked, geometry says {K.FUEL_ESTIMATE:.0f}")


def test_mounts() -> None:
    check("mount roster", tuple(K.ENGINE_MOUNTS) == ("1x", "4x", "5x", "7x", "9x"), "13x removed")
    radius = {"4x": 1.380, "5x": 1.620, "7x": 1.720, "9x": 1.780}
    for name, m in K.ENGINE_MOUNTS.items():
        pairs = [math.dist(a, b) for a, b in itertools.combinations(m.nodes, 2)]
        chord, r_max = min(pairs, default=math.inf), max(math.hypot(*p) for p in m.nodes)
        room = {e: chord - od for e, od in m.fits}
        ok = (len(m.nodes) == int(name[:-1]) and min(room.values()) >= -1e-9 and abs(r_max - radius.get(name, 0.0)) < 1e-9
              and (name == "7x" or r_max + m.max_od / 2 <= K.R_TANK + 1e-9))  # Fuji bells overhang, but only below the rim
        check(f"EngineMount {name}", ok, f"r {r_max:.3f} m, chord {chord:.3f} m, " + ", ".join(
            f"{e} {od:.3f}: gap {room[e]:.3f}" for e, od in m.fits))
        if m.cup:
            c = K.CUPS[m.cup]
            check(f"{name} cups", chord - 2 * c.r >= 0.02 and K.R_SKIRT_INNER - r_max - c.r >= 0.080
                  and r_max + c.bore <= K.R_RECESS * math.cos(math.radians(3.75)) - 0.005 and r_max + c.bore + K.CUP_WALL <= K.BAY_BACK_X - 0.012 and 0.065 <= K.CUP_DEPTH <= 0.095,
                  f"rim OD {2 * c.r:.2f} m, {chord - 2 * c.r:.3f} m apart, {K.CUP_DEPTH * 1e3:.0f} mm deep, {(K.R_SKIRT_INNER - r_max - c.r) * 1e3:.0f} mm of dark ledge to the flange")
        st = K.web_stations(name)
        half, hub = K.WEB_HALF[K.WEBS[name]], K.HUBS[K.HUB[name]].prof
        gap = min(K.web_room(name, st[0][0] + (st[-1][0] - st[0][0]) * k / 200) - half for k in range(201))
        hub_r = [r for r, _ in hub if r > 0.0]
        rim = min((math.hypot(*p) - K.CUPS[m.cup].r for p in m.nodes if p != (0.0, 0.0)), default=math.inf) if m.cup else math.inf
        core = min(hub_r) - K.CUPS[m.cup].r if (0.0, 0.0) in m.nodes and m.cup else math.inf
        check(f"{name} hub", min(rim - max(hub_r), core) >= 0.080, f"{K.HUB[name]}: {(rim - max(hub_r)) * 1e3:.0f} mm to the outer cups, {core * 1e3:.0f} mm to the centre cup")
        check(f"{name} blast dividers", gap >= 0.080 and len(m.webs) == {"1x": 4, "4x": 4, "5x": 4, "7x": 6, "9x": 8}[name] and 0.080 <= K.DECK_H - K.WEB_H <= 0.100,
              f"{len(m.webs)} webs, {(K.DECK_H - K.WEB_H) * 1e3:.0f} mm deep, {gap * 1e3:.1f} mm from the nearest cup rim")
    seven = K.ENGINE_MOUNTS["7x"]
    chord = min(math.dist(a, b) for a, b in itertools.combinations(seven.nodes, 2))
    check("7x Fuji cluster", chord - 1.69 >= 0.030 - 1e-9 and K.BULKHEAD_DROP - 2.90 >= 0.75,
          f"{(chord - 1.69) * 1e3:.0f} mm between 1.69 m envelopes at any yaw, {K.BULKHEAD_DROP - 2.90:.3f} m to ground")
    for fuel, (units, tank) in K.CRYO_TANKS.items():
        prop = sum(n * K.FUEL_UNITS * (K.DENSITY_LH2 if r == "LqdHydrogen" else K.DENSITY[r]) for r, n in units.items())
        dry = K.dry_mass("Structural") + tank * K.FUEL_UNITS
        want = {"LH2O": (23.58, 8.94), "LH2": (6.21, 6.93)}[fuel]
        check(f"{fuel} masses", abs(prop - want[0]) < 0.01 and abs(dry - want[1]) < 0.01, f"{prop:.2f} t propellant, {dry:.2f} t dry")
    check("bulkhead thickness", K.DECK_T >= 0.045, f"{K.DECK_T * 1e3:.0f} mm solid, floor {(K.Z_BULKHEAD + K.DECK_H - K.Z_AFT) * 1e3:.0f} mm above the aft rim")
    overlaps = (K.CUP_LIP, K.LEDGE_H, K.CUP_RIM_T)  # everything stacked under one outer cup
    check("cup clears the ledge", all(b - a >= MIN_CLEAR for a, b in itertools.pairwise(overlaps)),
          "lip, ledge and rim back in that order from below")
    layers = sorted([0.0, 0.002, K.WEB_H, K.LEDGE_H, K.CUP_RIM_T, K.WEB_STRAP_TOP, K.BAY_Z0 - K.Z_BULKHEAD, K.DECK_H, K.BURY])
    step = min(b - a for a, b in itertools.pairwise(layers))
    check("mount layers never coplanar", step >= MIN_CLEAR, f"parallel faces at least {step * 1e3:.1f} mm apart")


# --- Binary audit of the staged .mu ---------------------------------------------------------------
def _triangles(node) -> list[tuple[K.Vec3, K.Vec3, K.Vec3, float]]:
    """Mesh-space triangles plus the mean stored normal Y."""
    v, n = node.mesh.verts, node.mesh.normals
    out = []
    for sub in node.mesh.submeshes:
        for i in range(0, len(sub), 3):
            ids = sub[i:i + 3]
            out.append((*(tuple(v[3 * k:3 * k + 3]) for k in ids), sum(n[3 * k + 1] for k in ids) / 3))
    return out


def _face(a: K.Vec3, b: K.Vec3, c: K.Vec3) -> K.Vec3:
    """Front-face normal times twice the area. Unity winds front faces clockwise in left-handed axes, so e1 x e2 is outward."""
    u, w = [b[i] - a[i] for i in range(3)], [c[i] - a[i] for i in range(3)]
    return (u[1] * w[2] - u[2] * w[1], u[2] * w[0] - u[0] * w[2], u[0] * w[1] - u[1] * w[0])


def _seen_from_below(tris, step: float) -> tuple[int, int, int]:
    """Rays cast straight up: how many hit, how many first hits face down, and how many also store a downward normal."""
    first: dict[tuple[int, int], tuple[float, bool, bool]] = {}
    for a, b, c, stored in tris:
        f = _face(a, b, c)
        if abs(f[1]) < 1e-9:
            continue
        xs, zs = [p[0] for p in (a, b, c)], [p[2] for p in (a, b, c)]
        for ix in range(math.ceil(min(xs) / step - 0.37), math.floor(max(xs) / step - 0.37) + 1):
            for iz in range(math.ceil(min(zs) / step - 0.41), math.floor(max(zs) / step - 0.41) + 1):
                x, z = (ix + 0.37) * step, (iz + 0.41) * step
                w = [((q[0] - p[0]) * (z - p[2]) - (q[2] - p[2]) * (x - p[0])) for p, q in ((b, c), (c, a), (a, b))]
                if min(w) < 0.0 < max(w):
                    continue
                y = sum(k * p[1] for k, p in zip(w, (a, b, c))) / sum(w)
                if (ix, iz) not in first or y < first[ix, iz][0]:
                    first[ix, iz] = (y, f[1] < 0.0, stored < 0.0)
    return len(first), sum(d for _, d, _ in first.values()), sum(s for _, _, s in first.values())


def _inside_out(tris) -> tuple[int, int]:
    """(closed shells, shells enclosing negative volume) of one mesh; those would vanish under backface culling."""
    up: dict[tuple, tuple] = {}

    def root(k: tuple) -> tuple:
        while up.setdefault(k, k) != k:
            up[k] = up[up[k]]
            k = up[k]
        return k

    keyed = [[tuple(round(x * 2e4) for x in p) for p in t[:3]] for t in tris]
    for ks in keyed:
        for k in ks[1:]:
            up[root(k)] = root(ks[0])
    shells: dict[tuple, list[int]] = {}
    for i, ks in enumerate(keyed):
        shells.setdefault(root(ks[0]), []).append(i)
    closed = bad = 0
    for ids in shells.values():
        edges: dict[tuple, int] = {}
        for i in ids:
            for p, q in zip(keyed[i], keyed[i][1:] + keyed[i][:1]):
                edges[p, q] = edges.get((p, q), 0) + 1
        if any(edges.get((q, p), 0) != n for (p, q), n in edges.items()):
            continue
        o = tris[ids[0]][0]
        volume = sum(sum(f * (x - y) for f, x, y in zip(_face(*tris[i][:3]), tris[i][0], o)) for i in ids)
        closed, bad = closed + 1, bad + (volume < 0.0)
    return closed, bad


def test_mu_normals() -> None:
    """AftBulkhead and every MountPlate must be closed solids whose underside faces Unity -Y."""
    sys.path.insert(0, str(Path(__file__).resolve().parents[4]))
    from tools.mu_parser import parse_mu_file

    path = Path(__file__).resolve().parent.parent / "export/GameData/OOPS_Parts/Parts/ALR/oops-alr-500.mu"
    found, stack = {}, [parse_mu_file(path).root]
    while stack:
        node = stack.pop()
        stack += node.children
        if node.mesh:
            found[node.name] = node
    plates = sorted(n for n in found if n.startswith("MountPlate_"))
    shells = {n: _inside_out(_triangles(o)) for n, o in found.items() if n[-4:] == "_000" or "_0" not in n and n[-3:].isdigit() is False}
    bad = {n: b for n, (_, b) in shells.items() if b}
    check(".mu no inside-out solids", not bad, f"{sum(c for c, _ in shells.values())} closed shells in {len(shells)} meshes {bad or ''}")
    check(".mu mount roster", plates == [f"MountPlate_{p}" for p in K.ENGINE_MOUNTS], ", ".join(plates))
    for name in sorted(n for n in found if n.startswith("TankShell_")):
        hits, down, _ = _seen_from_below(_triangles(found[name]), 0.017)
        check(f".mu {name} underside", hits > 500 and down == hits, f"{hits} rays from below, {hits - down} hit a back face")
    for name in ("AftBulkhead", *plates):
        if name not in found:
            check(f".mu {name}", False, "missing")
            continue
        tris = _triangles(found[name])
        edges: dict[tuple, int] = {}
        volume = 0.0
        for a, b, c, _ in tris:
            f = _face(a, b, c)
            volume += sum(f[i] * a[i] for i in range(3)) / 6
            ks = [tuple(round(x * 2e4) for x in p) for p in (a, b, c)]
            for p, q in zip(ks, ks[1:] + ks[:1]):
                edges[p, q] = edges.get((p, q), 0) + 1
        loose = sum(1 for (p, q), n in edges.items() if edges.get((q, p), 0) != n)
        hits, down, stored = _seen_from_below(tris, 0.021)
        check(f".mu {name} faces -Y", hits > 500 and down == hits and stored == hits and volume > 0.0 and loose == 0,
              f"{hits} rays from below: {down} hit a downward face, {stored} a downward stored normal; "
              f"{loose} open edges, volume {volume:.3f} m3")


def main() -> int:
    test_static()
    test_proportions()
    test_stages()
    test_sweep()
    test_layout()
    test_mounts()
    test_mu_normals()
    sys.stdout.write(f"\n{'PASS' if not FAILURES else 'FAIL'}: {len(FAILURES)} errors {FAILURES or ''}\n")
    return 1 if FAILURES else 0


if __name__ == "__main__":
    raise SystemExit(main())
