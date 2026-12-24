"""Standalone ALR-12 kinematics proof. Exit 0 only when every contract holds over the 101-sample sweep."""

from __future__ import annotations

import math
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))

import kinematics as K  # noqa: E402

N = 101
MIN_GAP = 0.002
FAILS: list[str] = []
ROWS: list[tuple[str, str, bool]] = []


def check(label: str, value: str, ok: bool) -> None:
    ROWS.append((label, value, ok))
    if not ok:
        FAILS.append(label)


def mm(x: float) -> str:
    return f"{x * 1000:.1f} mm"


def close(a: tuple[float, ...], b: tuple[float, ...], tol: float = 1e-9) -> bool:
    return all(abs(x - y) <= tol for x, y in zip(a, b))


# Body pairs that must keep >= 2 mm (or the stated design minimum) at every sample.
# Pin-in-hole and rod-in-sleeve joints are captive by design and covered by the overlap checks.
PAIRS: tuple[tuple[str, tuple[str, ...], tuple[str, ...], float], ...] = (
    ("barrel+clamp vs tank", ("tongue", "barrel", "clamp"), ("tank",), MIN_GAP),
    ("barrel vs collar+lugs", ("tongue", "barrel", "clamp"), ("collar", "lug_ears", "lug_blocks"), MIN_GAP),
    ("barrel vs upper plate+ears", ("barrel", "clamp"), ("plate", "ears"), MIN_GAP),
    ("barrel tongue vs ears+plate", ("tongue",), ("plate", "ears"), MIN_GAP),
    ("boot+shaft vs tank", ("boot", "shaft", "ball"), ("tank",), MIN_GAP),
    ("wishbones vs tank", ("sleeves", "rods"), ("tank",), MIN_GAP),
    ("wishbones vs barrel+boot", ("sleeves", "rods"), ("barrel", "tongue", "boot"), MIN_GAP),
    ("wishbones vs clamp clevis", ("sleeves", "rods"), ("clamp",), MIN_GAP),
    ("wishbones vs upper clevis", ("sleeves", "rods"), ("plate", "ears"), MIN_GAP),
    ("wishbones vs collar+lugs", ("sleeves", "rods"), ("collar", "lug_ears", "lug_blocks", "hose_bracket"), MIN_GAP),
    ("footpad vs shaft", ("foot",), ("shaft",), 0.008),
    ("footpad vs boot+barrel", ("foot", "yoke"), ("boot", "barrel", "clamp"), MIN_GAP),
    ("ankle yoke vs shaft+ball", ("yoke",), ("shaft", "ball"), MIN_GAP),
    ("footpad vs ball", ("foot",), ("ball",), MIN_GAP),
    ("footpad vs tank", ("foot", "yoke"), ("tank",), 0.015),
    ("footpad vs wishbones", ("foot", "yoke"), ("sleeves", "rods"), MIN_GAP),
    ("hose vs tank", ("hose",), ("tank",), MIN_GAP),
    ("hose vs wishbones", ("hose", "port"), ("sleeves", "rods"), MIN_GAP),
    ("hose vs barrel+boot+shaft", ("hose",), ("tongue", "barrel", "boot", "shaft"), MIN_GAP),
    ("hose vs clamp", ("hose", "port"), ("clamp",), MIN_GAP),
    ("hose vs upper plate+ears", ("hose",), ("plate", "ears"), MIN_GAP),
    ("hose vs collar+lugs", ("hose",), ("collar", "lug_ears", "lug_blocks"), MIN_GAP),
    ("hose vs footpad", ("hose",), ("foot", "yoke"), MIN_GAP),
    ("hose bracket vs barrel+plate", ("hose_bracket",), ("tongue", "barrel", "clamp", "boot", "plate", "ears"), MIN_GAP),
    ("whole leg vs Terrier", ("barrel", "clamp", "hose", "boot", "shaft", "foot", "sleeves", "rods"), ("terrier",), MIN_GAP),
)


def test_contract() -> None:
    check("azimuth set", str(K.AZIMUTHS), K.AZIMUTHS == (0, 60, 90, 120, 180, 240, 270, 300))
    check("layouts 3/4/6", "subset of the 8 roots",
          K.LAYOUTS == {3: (0, 120, 240), 4: (0, 90, 180, 270), 6: (0, 60, 120, 180, 240, 300)}
          and set().union(*K.LAYOUTS.values()) == set(K.AZIMUTHS))
    check("stack nodes", "+0.015 / -0.015 m", (K.NODE_TOP_Z, K.NODE_BOTTOM_Z) == (0.015, -0.015))
    check("collar bore radius", f"{K.COLLAR_BORE_R:.3f} m", K.COLLAR_BORE_R >= 0.56)
    flat = K.COLLAR_SKIN_R * math.cos(math.pi / K.COLLAR_SEGS) - K.TANK_R
    check("collar band to tank skin", mm(flat), flat >= MIN_GAP)
    check("Blender->Unity axes", "+Z->+Y, +X->+X, +Y->+Z",
          K.blender_to_unity((0, 0, 1)) == (0, 1, 0) and K.blender_to_unity((1, 0, 0)) == (1, 0, 0)
          and K.blender_to_unity((0, 1, 0)) == (0, 0, 1))
    stow, nom = K.solve_pose(0.0), K.solve_pose(K.T_NOMINAL)
    c45 = math.sqrt(0.5)
    ok = close(K.blender_to_unity(stow.barrel.z), (0, 1, 0)) and close(K.blender_to_unity(nom.barrel.z), (c45, -c45, 0))
    ok = ok and nom.foot.o[2] < 0 < stow.foot.o[2] and nom.foot.o[0] > stow.foot.o[0]
    check("UpperTube +Z toward footpad", "stowed Unity +Y, nominal outward/down", ok)
    signs = all(
        close(K.rot_z(az).vec((1.0, 0.0, 0.0)), (math.cos(math.radians(az)), math.sin(math.radians(az)), 0.0))
        for az in K.AZIMUTHS)
    check("radial outward at 8 azimuths", "leg +X = outward", signs)
    check("stowed pad faces", "spoked top +X outward, sole -X inward",
          close(stow.foot.z, (1, 0, 0)) and close(stow.sole_normal, (-1, 0, 0)))


def test_timeline(poses: list[K.Pose]) -> None:
    p0, p50, p75, p100 = (K.solve_pose(t) for t in (0.0, 0.5, 0.75, 1.0))
    check("splay 0/50/75/100", "/".join(f"{p.splay:.2f}" for p in (p0, p50, p75, p100)) + " deg from -Z",
          close((p0.splay, p50.splay, p75.splay, p100.splay), (180, 30, 45, 60)))
    for label, p, lo, hi in (("steep 30", p50, 1.18, 1.28), ("nominal 45", p75, 0.94, 1.01), ("wide 60", p100, 0.63, 0.85)):
        check(f"reach {label} deg", f"{p.reach:.4f} m (Terrier exit gap {(p.reach + K.TERRIER_EXIT_Z) * 1000:+.0f} mm)",
              lo <= p.reach <= hi)
    check("Terrier gap at nominal", mm(p75.reach + K.TERRIER_EXIT_Z), 0.100 <= p75.reach + K.TERRIER_EXIT_Z <= 0.165)
    check("nominal stance diameter", f"{p75.stance_diameter:.3f} m", 3.4 <= p75.stance_diameter <= 4.0)
    tilt = max(math.degrees(math.acos(min(1.0, -p.sole_normal[2]))) for p in poses if p.t >= 0.5)
    check("sole tilt over 50-100%", f"{tilt:.5f} deg", tilt <= 0.05)
    betas = [p.beta for p in poses]
    steps = [a - b for a, b in zip(betas, betas[1:])]
    check("ankle beta", f"{betas[0]:+.0f} -> {p50.beta:+.0f} -> {betas[-1]:+.0f} deg, max step {max(steps):.2f}",
          min(steps) >= -1e-9 and max(steps) < 4.0 and close((betas[0], p50.beta, p75.beta, betas[-1]), (90, -30, -45, -60)))


def test_telescopes(poses: list[K.Pose]) -> None:
    lens = [p.strut_len for p in poses]
    check("wishbone Lmax / Lmin", f"{max(lens):.4f} / {min(lens):.4f} m = {max(lens) / min(lens):.3f}", max(lens) / min(lens) <= 1.65)
    i_max, i_min = lens.index(max(lens)), lens.index(min(lens))
    check("wishbone extremes", f"0%: {lens[0]:.4f} m, Lmax at {i_max}%, Lmin at {i_min}%",
          i_min == 50 and max(lens) - lens[0] < 0.010)
    check("wishbone min overlap", mm(min(p.strut_overlap for p in poses)), min(p.strut_overlap for p in poses) >= 0.030)
    check("wishbone bottom-out margin", mm(min(p.strut_bottom_margin for p in poses)), min(p.strut_bottom_margin for p in poses) >= 0.005)
    check("shaft min overlap", mm(min(p.shaft_overlap for p in poses)), min(p.shaft_overlap for p in poses) >= 0.100)
    check("shaft bottom-out margin", mm(min(p.shaft_bottom_margin for p in poses)), min(p.shaft_bottom_margin for p in poses) >= 0.005)
    stroke = 0.42   # live oops-alr-125 maxStrokeMeters, legLength 0.70x..1.35x on the deployed range
    p = K.solve_pose(K.T_NOMINAL)
    lo, hi = p.shaft_bottom_margin - 0.30 * stroke, p.shaft_overlap - 0.35 * stroke
    check("shaft at plugin 0.70x/1.35x", f"bottom {mm(lo)} / overlap {mm(hi)}", lo >= 0.005 and hi >= 0.100)


def test_hose(poses: list[K.Pose]) -> None:
    """Swivel-banjo hose: exact link lengths, closed ends, even bends, tucked stow, underside U-loop."""
    err = max(abs(K.norm(K.sub(b, a)) - K.HOSE_LINK) for p in poses for a, b in zip(p.hose, p.hose[1:]))
    end = max(K.norm(K.sub(p.hose[-1], p.barrel.pt(K.HOSE_PORT))) for p in poses)
    check("hose arc length", f"{K.HOSE_LINKS * K.HOSE_LINK * 1000:.1f} mm, link error {err * 1e6:.4f} um, end error {end * 1e6:.4f} um",
          err < 1e-9 and end < 1e-9)
    worst = max((max(K.hose_bends(p.hose)), p.t) for p in poses)
    check("hose max joint bend", f"{worst[0]:.1f} deg at {worst[1] * 100:.0f}%, stowed {max(K.hose_bends(poses[0].hose)):.1f} deg", worst[0] <= 40.0)
    kink = {t: max(K.hose_kinks(K.solve_pose(t))) for t in (0.0, 0.5, 0.75, 1.0)}
    check("hose visible kink 0/50/75/100", "/".join(f"{v:.1f}" for v in kink.values()) + " deg", max(kink.values()) <= 24.0)
    step = max(K.norm(K.sub(u, v)) for p, q in zip(poses, poses[1:]) for u, v in zip(p.hose, q.hose))
    check("hose motion continuity", f"max joint travel {mm(step)} per 1%", step < 0.080)
    bow = max(q[0] for q in poses[0].hose) + K.HOSE_CUFF_R - K.HINGE_R
    check("hose stowed bow vs barrel edge", f"{mm(bow)} <= {mm(K.BARREL_R)}", bow <= K.BARREL_R)
    under = [K.dot(K.sub(q, p.barrel.o), p.barrel.x) for p in poses if p.t >= 0.5 for q in p.hose[1:-1]]
    check("hose stays on barrel underside", f"min {mm(min(under))} off axis over 50-100%", min(under) > 0.0)
    check("hose port between band and clamp", f"W {K.HOSE_PORT[2]:.3f} m",
          K.BAND_W1 + K.BANJO_R < K.HOSE_PORT[2] < K.CLAMP_W - K.CLAMP_HALF_W - K.BANJO_R)


def test_proportions() -> None:
    p = K.solve_pose(K.T_NOMINAL)
    bare = p.leg_len + K.ANKLE_RING_W0 - (K.BOOT_W0 + p.boot_len + K.CUFF_LEN)
    check("barrel / shaft / boot / pad dia", " / ".join(f"{2000 * r:.0f}" for r in (K.BARREL_R, K.SHAFT_R, K.BOOT_R_OUT, K.PAD_R)) + " mm",
          0.052 <= K.BARREL_R <= 0.055 and 0.028 <= K.SHAFT_R <= 0.029 and 0.065 <= K.BOOT_R_OUT <= 0.068 and 0.145 <= K.PAD_R <= 0.155)
    check("deployed leg length", f"{p.leg_len:.3f} m", 1.54 <= p.leg_len <= 1.60)
    check("bare shaft < boot", f"{mm(bare)} < {mm(p.boot_len)}", 0.18 <= bare <= 0.24 and bare < p.boot_len)


def test_clearances(poses: list[K.Pose]) -> None:
    fixed = K.static_bodies() | {"tank": K.tank_prims(), "collar": K.collar_prims(), "terrier": K.terrier_prims()}
    best = {name: (math.inf, 0.0) for name, *_ in PAIRS}
    for p in poses:
        bodies = fixed | K.moving_bodies(p)
        for name, aa, bb, _ in PAIRS:
            gap = K.min_gap([q for k in aa for q in bodies[k]], [q for k in bb for q in bodies[k]], best[name][0])
            if gap < best[name][0]:
                best[name] = (gap, p.t)
    for name, _, _, need in PAIRS:
        gap, t = best[name]
        check(name, f"{mm(gap)} at {t * 100:.0f}%  (need {need * 1000:.0f})", gap >= need)


def test_neighbours(poses: list[K.Pose]) -> None:
    static = K.static_bodies()
    for count, azs in K.LAYOUTS.items():
        pitch = 360 / count
        moving, lugs, feet = (math.inf, 0.0), math.inf, math.inf
        for p in poses:
            body = K.moving_bodies(p)
            mine = [q for v in body.values() for q in v]
            other = K.rotated(body | static, pitch)
            gap = K.min_gap(mine, other, moving[0])
            if gap < moving[0]:
                moving = (gap, p.t)
            feet = K.min_gap(body["foot"], K.rotated({"f": body["foot"]}, pitch), feet)
        lugs = K.min_gap([q for v in static.values() for q in v], K.rotated(static, pitch))
        check(f"{len(azs)}-leg neighbour gap", f"leg {mm(moving[0])} at {moving[1] * 100:.0f}%, foot {mm(feet)}, lug {mm(lugs)}",
              min(moving[0], lugs, feet) >= MIN_GAP)
    check("Compact saddle arc gap (6-leg)", f"{60 - 2 * K.SADDLE_HALF_DEG:.0f} deg", 60 - 2 * K.SADDLE_HALF_DEG > 2)
    seam = min(abs((K.SEAM_AZ - az - s * K.LUG_DEG + 180) % 360 - 180) for az in K.AZIMUTHS for s in (1, -1)
               if az not in (90, 270))
    check("split seam to nearest lug", f"{seam:.0f} deg", seam > 2 * K.LUG_BLOCK_HALF_DEG)


def test_stowed_envelope() -> None:
    p = K.solve_pose(0.0)
    prims = [q for v in (K.moving_bodies(p) | K.static_bodies()).values() for q in v] + K.collar_prims()
    low = K.min_z(prims)
    check("stowed min Z", f"{low:+.4f} m (floor {K.STOW_FLOOR_Z:+.3f})", low >= K.STOW_FLOOR_Z)
    top = max(q.support((0.0, 0.0, 1.0)) for q in prims)
    check("stowed max Z inside tank height", f"{top:+.4f} m", top <= 1.58)


def test_solver() -> None:
    a = K.Cyl((0, 0, 0), (0, 0, 1), 1.0, 0.1)
    b = K.Cyl((0.5, -1, 0.5), (0, 1, 0), 2.0, 0.1)
    c = K.aabb(0.05, 1, -1, 1, 0.2, 0.4)
    check("distance solver sanity", "crossed cylinders 0.3 m, overlap 0",
          abs(K.separation(a, b) - 0.3) < 1e-4 and K.separation(a, c) == 0.0)


def main() -> int:
    poses = [K.solve_pose(i / (N - 1)) for i in range(N)]
    test_solver()
    test_contract()
    test_timeline(poses)
    test_telescopes(poses)
    test_hose(poses)
    test_proportions()
    test_clearances(poses)
    test_neighbours(poses)
    test_stowed_envelope()
    out = [f"ALR-12 kinematics: {N} samples, certified lower-bound clearances"]
    out += [f"  {'ok  ' if ok else 'FAIL'} {label:<34} {value}" for label, value, ok in ROWS]
    out.append(f"{'PASS' if not FAILS else 'FAIL'}: {len(ROWS) - len(FAILS)}/{len(ROWS)} checks")
    sys.stdout.write("\n".join(out) + "\n")
    return 1 if FAILS else 0


if __name__ == "__main__":
    raise SystemExit(main())
