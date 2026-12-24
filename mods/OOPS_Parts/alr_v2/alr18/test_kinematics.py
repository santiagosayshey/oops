"""Offline checks for the ALR-18 'Phoenix' kinematics (pure Python, no bpy).

Run: .venv/bin/python mods/OOPS_Parts/alr_v2/alr18/test_kinematics.py

Every solid is a set of convex (r, z) prisms with a |y| range, so clearances are exact
polygon distances. builder.py --mode check repeats the test on the real triangle meshes.
"""

import math
import multiprocessing
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import kinematics as k  # noqa: E402

MIN_GAP = 0.002
SWEEP = sorted({round(i * 0.02, 4) for i in range(51)} | {0.0, 0.60, 1.0})
INF = float("inf")
VARIANTS = {v: k.fixed_prims(v) for v in k.COLLAR_VARIANTS}
FIXED, MOVING = VARIANTS["SlimFlange"], k.moving_prims()

# Pairs that share a pin or slide inside each other, checked by dedicated tests instead.
JOINT_PRIMS = {
    ("shank", "footpad"): {("ankle ear", "ankle barrel")},
    ("arm", "rod"): set(),
}
BODY_PAIRS = (
    ("arm", "shank"), ("arm", "strut"), ("arm", "rod"), ("arm", "footpad"),
    ("shank", "strut"), ("shank", "rod"), ("shank", "footpad"),
    ("hose", "strut"), ("hose", "rod"), ("hose", "shank"), ("hose", "footpad"),
    ("strut", "footpad"), ("rod", "footpad"),
)


# ------------------------------------------------------------- polygon distance
def _segment_gap(p, a, b):
    ex, ez, px, pz = b[0] - a[0], b[1] - a[1], p[0] - a[0], p[1] - a[1]
    t = min(1.0, max(0.0, (px * ex + pz * ez) / (ex * ex + ez * ez)))
    return math.hypot(px - t * ex, pz - t * ez)


def _penetration(a, b):
    """Separating-axis depth: > 0 when a and b are apart along some edge normal of a."""
    best = -INF
    for p, q in zip(a, a[1:] + a[:1]):
        ex, ez = q[0] - p[0], q[1] - p[1]
        n = math.hypot(ex, ez)
        best = max(best, min((ez * (v[0] - p[0]) - ex * (v[1] - p[1])) / n for v in b))
    return best


def polygon_distance(a, b):
    """Signed distance between two CCW convex polygons (negative = overlap)."""
    sep = max(_penetration(a, b), _penetration(b, a))
    if sep <= 0.0:
        return sep
    return min(
        min(_segment_gap(p, c, d) for p in a for c, d in zip(b, b[1:] + b[:1])),
        min(_segment_gap(p, c, d) for p in b for c, d in zip(a, a[1:] + a[:1])),
    )


def _bounds(poly):
    xs, zs = [p[0] for p in poly], [p[1] for p in poly]
    return min(xs), max(xs), min(zs), max(zs)


def prim_gap(a, b, best):
    """Signed clearance of two prisms; skips the exact test once it cannot beat best."""
    lateral = max(a[2] - b[3], b[2] - a[3])
    ba, bb = _bounds(a[1]), _bounds(b[1])
    dx = max(ba[0] - bb[1], bb[0] - ba[1], 0.0)
    dz = max(ba[2] - bb[3], bb[2] - ba[3], 0.0)
    if math.hypot(dx, dz, max(lateral, 0.0)) >= best:
        return best
    planar = polygon_distance(a[1], b[1])
    if planar > 0.0 and lateral > 0.0:
        return math.hypot(planar, lateral)
    return max(planar, lateral)


def body_gap(a, b, ignore=()):
    best = INF
    for pa in a:
        for pb in b:
            if (pa[0], pb[0]) not in ignore:
                best = min(best, prim_gap(pa, pb, best))
    return best


# ------------------------------------------------------------- placement
def placed(pose):
    out = {}
    for body, (origin, rot) in k.prim_frames(pose).items():
        out[body] = []
        for name, poly, y0, y1 in MOVING[body]:
            pts = [k.rot_y(rot, x, z) for x, z in poly]
            # rot_y is a clockwise turn in (r, z); winding is preserved
            out[body].append((name, [(origin[0] + r, origin[1] + z) for r, z in pts], y0, y1))
    return out


def tank_gap(prims):
    """Distance to the tank cylinder (exact: the nearest point has the smallest |y|)."""
    best = INF
    for _, poly, y0, _ in prims:
        for (ar, az), (br, bz) in zip(poly, poly[1:] + poly[:1]):
            for i in range(5):
                r, z = ar + (br - ar) * i / 4, az + (bz - az) * i / 4
                if z >= k.Z_NODE:
                    gap = math.hypot(r, y0) - k.R_TANK if r > 0.0 else -INF
                else:
                    gap = math.hypot(max(0.0, math.hypot(r, y0) - k.R_TANK), k.Z_NODE - z)
                best = min(best, gap)
    return best


def pose_clearances(q):
    """{pair: min gap} at one deploy_pct."""
    bodies = placed(k.solve_leg_pose(q))
    gaps = {}
    for name, prims in bodies.items():
        gaps[f"{name} / tank"] = tank_gap(prims)
        for fixed, fprims in FIXED.items():
            gaps[f"{name} / {fixed}"] = body_gap(prims, fprims)
        gaps[f"{name} / compact bracket"] = body_gap(prims, VARIANTS["CompactRimless"]["collar"])
    for a, b in BODY_PAIRS:
        gaps[f"{a} / {b}"] = body_gap(bodies[a], bodies[b], JOINT_PRIMS.get((a, b), ()))
    s30, c30 = math.sin(math.radians(30)), math.cos(math.radians(30))
    gaps["adjacent legs (6x, 60 deg)"] = 2.0 * min(
        p[0] * s30 - y1 * c30 for prims in bodies.values() for _, poly, _, y1 in prims for p in poly
    )
    return gaps


def sweep_clearances():
    with multiprocessing.get_context("fork").Pool(3) as pool:
        table = dict(zip(SWEEP, pool.map(pose_clearances, SWEEP, chunksize=1)))
    worst = {p: min((table[q][p], q) for q in SWEEP) for p in table[0.0]}
    return worst, table[0.0]


WORST, STOWED = sweep_clearances()


class Clearance(unittest.TestCase):
    def test_distance_helper(self):
        a = [(0, 0), (1, 0), (1, 1), (0, 1)]
        self.assertAlmostEqual(polygon_distance(a, [(3, 0), (4, 0), (4, 1), (3, 1)]), 2.0)
        self.assertAlmostEqual(polygon_distance(a, [(2, 2), (3, 2), (3, 3)]), math.sqrt(2))
        self.assertLess(polygon_distance(a, [(0.5, 0.5), (2, 0.5), (2, 2)]), 0.0)
        for bodies in (*VARIANTS.values(), MOVING):
            for prims in bodies.values():
                for name, poly, y0, y1 in prims:
                    area = sum(p[0] * q[1] - q[0] * p[1] for p, q in zip(poly, poly[1:] + poly[:1]))
                    self.assertGreater(area, 0.0, name)
                    self.assertGreater(y1, y0, name)

    def test_no_collisions_over_full_cycle(self):
        for pair, (gap, q) in WORST.items():
            with self.subTest(pair=pair, deploy=q):
                self.assertGreaterEqual(gap, MIN_GAP)

    def test_footpad_gaps(self):
        self.assertGreaterEqual(WORST["footpad / tank"][0], 0.015 - 1e-9)
        self.assertGreaterEqual(WORST["shank / footpad"][0], 0.012 - 1e-9)
        self.assertGreaterEqual(WORST["arm / footpad"][0], 0.012)

    def test_hose_daylight(self):
        self.assertGreaterEqual(WORST["hose / strut"][0], k.HOSE_DAYLIGHT)

    def test_arm_side_clearance_between_cheeks(self):
        self.assertGreaterEqual(k.CHEEK_Y[0] - max(s[3] for s in k.ARM_STATIONS), 0.010)

    def test_six_leg_spacing(self):
        self.assertGreaterEqual(WORST["adjacent legs (6x, 60 deg)"][0], 0.10)
        # fixed hardware of 60 degree neighbours, for both collar variants
        s30, c30 = math.sin(math.radians(30)), math.cos(math.radians(30))
        for variant, bodies in VARIANTS.items():
            for body, prims in bodies.items():
                if (variant, body) == ("SlimFlange", "collar"):
                    continue  # one continuous ring
                for name, poly, _, y1 in prims:
                    if name != "spacer":
                        gap = 2.0 * min(p[0] * s30 - y1 * c30 for p in poly if p[0] >= k.R_TANK)
                        self.assertGreater(gap, 0.10, (variant, name))


class CompactRimless(unittest.TestCase):
    """The bracket variant keeps every clearance and hangs nothing below the rim."""

    def test_brackets_replace_the_ring(self):
        self.assertLess(2 * k.BRACKET_HALF_DEG, 30.0)  # open tank skin between 60 degree legs
        half = k.R_TANK * math.radians(k.BRACKET_HALF_DEG)
        self.assertGreater(half, k.PLATE_HALF)  # at least as wide as the trunnion plate
        self.assertGreater(half, k.BAY_HALF + 0.10)  # room for ribs and bolts beside the socket
        self.assertLess(k.SPACER_R, k.R_TANK)  # seam spacer never stands proud of the tank

    def test_clearances(self):
        rows = {p: g for p, g in WORST.items() if p.endswith("compact bracket")}
        self.assertEqual(len(rows), len(MOVING))
        for pair, (gap, q) in rows.items():
            with self.subTest(pair=pair, deploy=q):
                self.assertGreaterEqual(gap, MIN_GAP)

    def test_slim_pockets_clear_live_tank_pods(self):
        pocket = (k.SECTOR_DEG - 2 * math.degrees(math.asin(k.BAY_HALF / k.COLLAR_RIB_R))
                  - 2 * k.PAD_DEG) / k.SECTOR_POCKETS
        floor = k.COLLAR_RIB_R * math.cos(math.radians(pocket / 2)) - k.COLLAR_POCKET_DEPTH
        self.assertGreaterEqual(floor - k.TANK_POD_R, 0.0015)
        self.assertGreater(k.COLLAR_RIB_R - k.COLLAR_POCKET_DEPTH, k.COLLAR_BAND_R)
        for azimuth in k.LEG_AZIMUTHS:  # every leg sits on a bay of the 12-fold ring
            self.assertEqual(azimuth % k.SECTOR_DEG, 0.0)

    def test_same_sockets_and_trunnions(self):
        slim, compact = (VARIANTS[v] for v in k.COLLAR_VARIANTS)
        self.assertEqual(slim["socket"], compact["socket"])
        self.assertEqual(slim["trunnion"], compact["trunnion"])

    def test_no_overhang(self):
        low = min(z for prims in VARIANTS["CompactRimless"].values()
                  for _, poly, _, _ in prims for _, z in poly)
        self.assertGreaterEqual(low, k.Z_FLOOR_STOW)


class Stowage(unittest.TestCase):
    def test_nothing_below_collar(self):
        low = min(z for prims in placed(k.solve_leg_pose(0.0)).values()
                  for _, poly, _, _ in prims for _, z in poly)
        self.assertGreater(low, k.COLLAR_Z[1])
        fixed = min(z for prims in FIXED.values() for _, poly, _, _ in prims for _, z in poly)
        self.assertGreaterEqual(fixed, k.Z_FLOOR_STOW)

    def test_socket_sits_above_the_bottom_rim(self):
        floor = k.COLLAR_Z[0] + k.SOCKET_MIN_RISE
        for _, poly, _, _ in FIXED["socket"]:
            for _, z in poly:
                self.assertGreaterEqual(z, floor)
        self.assertGreaterEqual(k.S[1] - k.SOCKET_LUG_R, 0.018)
        self.assertGreaterEqual(k.SOCKET_ROOT_Z[0], 0.012)
        self.assertGreaterEqual(k.S[1] - k.SOCKET_LUG_R - k.RIM_LOW[1], MIN_GAP)
        self.assertTrue(0.055 <= k.S[1] <= 0.065)

    def test_bellows_ride_outer_spine(self):
        pose = k.solve_leg_pose(0.0)
        self.assertGreater(pose.C[0], pose.H[0] + 0.05)
        self.assertGreater(pose.E[0], pose.H[0] + 0.05)
        self.assertGreater(k.C_OFF + k.BELLOWS_R - k.ARM_UNDER, 0.06)  # proud of the rails
        self.assertAlmostEqual(pose.eye_dir[0], 0.0, places=9)
        self.assertAlmostEqual(pose.eye_dir[2], -1.0, places=9)

    def test_leg_is_straight_and_vertical(self):
        pose = k.solve_leg_pose(0.0)
        self.assertAlmostEqual(pose.theta, 180.0, places=9)
        self.assertAlmostEqual(pose.phi, 180.0, places=9)
        self.assertAlmostEqual(pose.K[0], pose.A[0], places=9)

    def test_footpad_faces_outward(self):
        pose = k.solve_leg_pose(0.0)
        for got, want in zip(pose.sole_normal, (-1.0, 0.0, 0.0)):
            self.assertAlmostEqual(got, want, places=9)
        for got, want in zip(pose.top_normal, (1.0, 0.0, 0.0)):
            self.assertAlmostEqual(got, want, places=9)

    def test_compact_height(self):
        self.assertTrue(2.45 <= k.summary()["stowed_top_z"] <= 2.65)


class Deployed(unittest.TestCase):
    def test_latch(self):
        s = (k.S[0], 0.0, k.S[1])
        self.assertLess(math.dist(k.solve_leg_pose(1.0).E, s), 0.0005)
        for q in SWEEP:
            if q <= k.DEPLOY_UNLATCHED:
                self.assertGreaterEqual(math.dist(k.solve_leg_pose(q).E, s), 0.030)

    def test_eye_backs_out_along_strut_axis(self):
        a, b = k.solve_leg_pose(1.0), k.solve_leg_pose(0.94)
        move = (b.E[0] - a.E[0], b.E[2] - a.E[2])
        norm = math.hypot(*move)
        self.assertGreater(-(move[0] * a.eye_dir[0] + move[1] * a.eye_dir[2]) / norm, 0.999)

    def test_load_triangle(self):
        self.assertGreaterEqual(k.STRUT_ANGLE, 18.0)
        self.assertTrue(0.78 <= k.D_CLEVIS / k.L_UPPER <= 0.88)
        self.assertTrue(0.85 <= k.STRUT_DEPLOYED <= 0.98)

    def test_dogleg_stance(self):
        info = k.summary()
        self.assertTrue(1.32 <= k.L_UPPER <= 1.42)
        self.assertTrue(0.36 <= k.L_SHANK <= 0.44)
        self.assertTrue(28.0 <= info["knee_bend"] <= 32.0)
        self.assertTrue(-1.42 <= info["z_sole"] <= -1.32)
        self.assertTrue(2.05 <= info["span_ratio"] <= 2.25)
        self.assertTrue(0.250 <= info["nozzle_clearance"] <= 0.330)

    def test_footpad_level_through_phase_1(self):
        for q in SWEEP:
            if q >= k.DEPLOY_UNLATCHED:
                pose = k.solve_leg_pose(q)
                self.assertAlmostEqual(pose.sole_normal[2], -1.0, places=9)
                self.assertAlmostEqual(pose.theta, k.THETA_DEPLOYED, places=9)
                self.assertAlmostEqual(pose.phi, k.PHI_DEPLOYED, places=9)

    def test_ground_never_penetrated(self):
        z_sole = k.summary()["z_sole"]
        for q in SWEEP:
            for prims in placed(k.solve_leg_pose(q)).values():
                for _, poly, _, _ in prims:
                    self.assertGreaterEqual(min(z for _, z in poly), z_sole - 1e-9)


class Mechanism(unittest.TestCase):
    def test_tucked_flat(self):
        pose = k.solve_leg_pose(k.DEPLOY_UNLATCHED)
        self.assertAlmostEqual(pose.gamma, 0.0, places=9)
        self.assertTrue(0.55 <= pose.strut_len <= 0.65)
        self.assertGreater(math.dist(pose.E, pose.H), 0.30)

    def test_rod_sleeved_and_engaged(self):
        exposed = k.STRUT_DEPLOYED - k.HOUSING_LEN
        self.assertGreaterEqual(k.ROD_LEN - exposed, 0.060)
        self.assertGreaterEqual(k.STRUT_TUCKED - k.S_RING_A[1] - k.ROD_LEN, 0.005)
        self.assertTrue(0.34 <= exposed / k.STRUT_DEPLOYED <= 0.42)
        self.assertLessEqual(k.STRUT_TUCKED - k.HOUSING_LEN - k.CLEVIS_R, 0.030)

    def test_hose_span_is_rigid(self):
        ref = math.dist(k.HOSE_A[0], k.HOSE_B[0])
        for q in SWEEP:
            pose = k.solve_leg_pose(q)
            self.assertAlmostEqual(math.dist(pose.hose_a, pose.hose_b), ref, places=9)

    def test_continuity_and_monotonic_joints(self):
        poses = [k.solve_leg_pose(i / 1000) for i in range(1001)]
        for a, b in zip(poses, poses[1:]):
            self.assertLess(math.dist(a.A, b.A), 0.02)
            self.assertLess(math.dist(a.E, b.E), 0.02)
            self.assertLess(abs(a.psi - b.psi), 1.0)
            self.assertGreaterEqual((b.theta - b.phi) - (a.theta - a.phi), -1e-9)  # knee

    def test_lateral_gaps(self):
        """Pin-stacked parts keep >= 2 mm (the thrust washers are not modelled)."""
        self.assertGreaterEqual(k.SOCKET_Y[0] - k.EYE_HALF, MIN_GAP)
        self.assertGreaterEqual(k.CLEVIS_Y[0] - k.ROD_EYE_HALF, MIN_GAP)
        self.assertGreaterEqual(k.KNEE_EAR_Y[0] - k.KNUCKLE_HALF, MIN_GAP)
        self.assertGreaterEqual(k.ANKLE_EAR_Y[0] - k.ANKLE_LUG_HALF, MIN_GAP)
        self.assertGreaterEqual(k.PLATE_Z[0] - k.COLLAR_Z[1], MIN_GAP)

    def test_no_coplanar_faces(self):
        """Parallel faces that overlap in projection sit on distinct planes (>= 0.5 mm)."""
        stacks = {
            "socket pin": (k.EYE_HALF, *k.SOCKET_Y, *k.LATCH_Y, k.BAY_HALF),
            "clevis pin": (
                k.ROD_EYE_HALF, *k.CLEVIS_Y, -k.PIN_C_Y[0], *k.SWIVEL[1], k.PIN_C_Y[1], k.ARM_HW,
            ),
            "hip": (k.ARM_HW, *k.CHEEK_Y, k.PIN_H_Y),
            "knee": (k.KNUCKLE_HALF, *k.KNEE_EAR_Y, k.ARM_STATIONS[-1][3], k.KNEE_BOSS_Y, k.PIN_K_Y),
            "ankle": (k.ANKLE_LUG_HALF, *k.ANKLE_EAR_Y, k.SHANK_STATIONS[-1][2], k.PIN_A_Y),
            "pad height": (*k.TREAD_H, *k.SOLE_H, *k.PLATE_H, k.BOOT_H[0], k.BOOT_RING[1]),
            "tank radial": (
                k.R_TANK - k.EMBED, k.R_TANK, k.SOCKET_BAY_R, k.PLATE_R, k.FLANGE_BOLT_TOP,
                k.COLLAR_RIB_R - k.COLLAR_POCKET_DEPTH, k.COLLAR_RIB_R, k.COLLAR_RIM_R,
            ),
            "collar height": (
                k.COLLAR_Z[0], k.COLLAR_Z[1], *k.PANEL_Z, k.RIM_LOW[1], k.RIM_HIGH[0], k.Z_NODE,
                k.SOCKET_ROOT_Z[0], k.PLATE_Z[0],
            ),
        }
        for name, planes in stacks.items():
            planes = sorted(planes)
            for a, b in zip(planes, planes[1:]):
                with self.subTest(stack=name, planes=(a, b)):
                    self.assertGreaterEqual(b - a, 0.0005)


class Conventions(unittest.TestCase):
    def test_blender_to_unity(self):
        self.assertEqual(k.blender_to_unity((1.0, 2.0, 3.0)), (1.0, 3.0, 2.0))
        self.assertEqual(k.blender_to_unity((0, 0, 1)), (0, 1, 0))  # nose
        self.assertEqual(k.blender_to_unity((0, 0, -1)), (0, -1, 0))  # engine
        self.assertEqual(k.blender_to_unity((0, 1, 0)), (0, 0, 1))
        self.assertEqual(k.unity_to_blender(k.blender_to_unity((1, 2, 3))), (1, 2, 3))

    def test_leg_layout(self):
        self.assertEqual(k.LEG_AZIMUTHS, (0, 60, 90, 120, 180, 240, 270, 300))
        self.assertEqual(k.active_leg_indices(3), (0, 3, 5))
        self.assertEqual(k.active_leg_indices(4), (0, 2, 4, 6))
        self.assertEqual(k.active_leg_indices(6), (0, 1, 3, 4, 5, 7))
        self.assertEqual({a for s in k.LEG_SETS.values() for a in s}, set(k.LEG_AZIMUTHS))

    def test_rotational_symmetry(self):
        foot = k.solve_leg_pose(1.0).A
        for count, azimuths in k.LEG_SETS.items():
            pts = [k.leg_to_world(foot, a) for a in azimuths]
            self.assertAlmostEqual(sum(p[0] for p in pts), 0.0, places=9)
            self.assertAlmostEqual(sum(p[1] for p in pts), 0.0, places=9)
            step = 2 * foot[0] * math.sin(math.pi / count)
            for a, b in zip(pts, pts[1:] + pts[:1]):
                self.assertAlmostEqual(math.dist(a, b), step, places=9)

    def test_segment_axes_point_down_the_leg(self):
        """ModuleOOPSArticulatedLeg contract: local +Z runs hip -> knee -> ankle."""
        for q in (1.0, 0.6, 0.3, 0.0):
            pose = k.solve_leg_pose(q)
            for got, want in zip(pose.arm_point(k.K_OFF, 0, k.L_UPPER), pose.K):
                self.assertAlmostEqual(got, want, places=9)
            for got, want in zip(pose.shank_point(0, 0, k.L_SHANK), pose.A):
                self.assertAlmostEqual(got, want, places=9)


def report():
    lines = [f"  {name:<18} {value:9.4f}" for name, value in k.summary().items()]
    lines.append("  worst clearance over the sweep (mm @ deploy %):")
    for pair, (gap, q) in sorted(WORST.items(), key=lambda kv: kv[1][0]):
        lines.append(f"    {pair:<28} {gap * 1000:8.1f} @ {q * 100:3.0f}%")
    sys.stdout.write("\n".join(lines) + "\n")


if __name__ == "__main__":
    report()
    unittest.main(verbosity=1)
