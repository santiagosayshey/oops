"""Pure-Python unit tests for OOPS Straight Big-S Elevon geometry, hinge kinematics, aero scaling, and `.cfg` generation."""

from __future__ import annotations

import math
import unittest

from mods.OOPS_Parts.elevons.geometry import (
    BODY_U_HINGE,
    BODY_U_NOSE,
    BODY_U_TE_BREAK,
    BODY_U_TE_EDGE,
    ELEVON_ROT_QUAT_BLENDER_WXYZ,
    ELEVON_SPECS,
    ELEVON_SPECS_BY_ID,
    IDX_HINGE_CREST,
    IDX_NOSE,
    IDX_TE_BREAK,
    IDX_TE_EDGE,
    STOCK_ELEVON1_AREA_M2,
    STOCK_ELEVON1_BIG_CHORD_M,
    STOCK_ELEVON1_SPAN_M,
    STOCK_ELEVON2_AREA_M2,
    STOCK_ELEVON2_BIG_CHORD_M,
    STOCK_ELEVON2_SPAN_M,
    UV_ATLAS_REGIONS,
    body_profile_u_coords,
    collider_profile_upper,
    collider_vertices_ksp,
    elevon_local_blender_to_part_unity,
    full_closed_loop,
    is_upper_profile_convex,
    part_unity_to_elevon_local_blender,
    quat_rotate_vec_wxyz,
    render_part_cfg,
    uv_regions_overlap,
    validate_cfg_text,
)


class TestStraightBigSElevonGeometry(unittest.TestCase):
    def test_two_parts_defined(self) -> None:
        self.assertEqual(
            set(ELEVON_SPECS_BY_ID.keys()),
            {"oopsBigSElevonLarge", "oopsBigSElevonSmall"},
        )
        self.assertEqual(len(ELEVON_SPECS), 2)

    def test_profiles_convex_and_exact_stock_cross_section_match(self) -> None:
        large = ELEVON_SPECS_BY_ID["oopsBigSElevonLarge"]
        small = ELEVON_SPECS_BY_ID["oopsBigSElevonSmall"]

        # Large matches stock Big-S Elevon 2 big (inboard) cross-section & span
        self.assertAlmostEqual(large.span_m, STOCK_ELEVON2_SPAN_M, places=4)
        self.assertAlmostEqual(large.chord_m, STOCK_ELEVON2_BIG_CHORD_M, places=4)
        self.assertAlmostEqual(large.full_thickness_m, 0.38048, places=4)
        self.assertAlmostEqual(large.y_le, +0.18635, places=4)
        self.assertAlmostEqual(large.y_te, -1.95129, places=4)

        # Small matches stock Big-S Elevon 1 big (inboard) cross-section & span (exact 2/3 ratio)
        self.assertAlmostEqual(small.span_m, STOCK_ELEVON1_SPAN_M, places=4)
        self.assertAlmostEqual(small.chord_m, STOCK_ELEVON1_BIG_CHORD_M, places=4)
        self.assertAlmostEqual(small.full_thickness_m, 0.25365, places=4)
        self.assertAlmostEqual(large.span_m / small.span_m, 1.5, places=6)
        self.assertAlmostEqual(large.chord_m / small.chord_m, 1.5, places=6)
        self.assertAlmostEqual(large.full_thickness_m / small.full_thickness_m, 1.5, places=6)

        for spec in ELEVON_SPECS:
            with self.subTest(part=spec.part_id):
                self.assertTrue(is_upper_profile_convex(spec.body_upper))
                self.assertTrue(is_upper_profile_convex(spec.cap_upper))
                # Closed loop has 13 unique vertices (1 nose + 6 upper + 6 lower)
                loop_body = full_closed_loop(spec.body_upper)
                loop_cap = full_closed_loop(spec.cap_upper)
                self.assertEqual(len(loop_body), 13)
                self.assertEqual(len(set(loop_body)), 13)
                self.assertEqual(len(loop_cap), 13)
                self.assertEqual(len(set(loop_cap)), 13)
                # Cap perimeter is strictly inset inside body perimeter in Z (positive chamfer)
                for (_, zb), (_, zc) in zip(spec.body_upper[1:], spec.cap_upper[1:]):
                    self.assertGreater(zb, zc)
                # Symmetric around X = 0
                self.assertAlmostEqual(spec.x_min, -spec.x_max, places=6)
                self.assertAlmostEqual(spec.com_offset[0], 0.0, places=6)
                self.assertAlmostEqual(spec.com_offset[2], 0.0, places=6)
                self.assertLess(spec.com_offset[1], 0.0)

    def test_hinge_axis_and_roundtrip_coordinate_transform(self) -> None:
        # Stock `Elevon` quaternion must be unit length
        q = ELEVON_ROT_QUAT_BLENDER_WXYZ
        self.assertAlmostEqual(math.sqrt(sum(c * c for c in q)), 1.0, places=7)

        # Verify `Elevon` local X axis (the ModuleControlSurface hinge axis) maps to Unity (-1, 0, 0),
        # matching stock ShuttleElevonA.mu & ShuttleElevonB.mu polarity identically!
        lx_root_blender = quat_rotate_vec_wxyz(q, (1.0, 0.0, 0.0))
        lx_part_unity = (lx_root_blender[0], lx_root_blender[2], lx_root_blender[1])
        self.assertAlmostEqual(lx_part_unity[0], -1.0, places=6)
        self.assertAlmostEqual(lx_part_unity[1], 0.0, places=6)
        self.assertAlmostEqual(lx_part_unity[2], 0.0, places=6)

        # Round-trip all body & cap vertices through part_unity <-> elevon_local_blender
        for spec in ELEVON_SPECS:
            bmin, bmax = spec.expected_bounds_ksp
            pts = []
            for sign in (-1.0, +1.0):
                for idx, (y, z) in enumerate(full_closed_loop(spec.body_upper)):
                    is_te = idx in (IDX_TE_EDGE, IDX_TE_EDGE + 1)
                    x = sign * (spec.half_span_m - (spec.te_clip_dx if is_te else spec.bevel_dx))
                    pts.append((x, y, z))
                for idx, (y, z) in enumerate(full_closed_loop(spec.cap_upper)):
                    is_te = idx in (IDX_TE_EDGE, IDX_TE_EDGE + 1)
                    x = sign * (spec.half_span_m - (spec.te_cap_clip_dx if is_te else 0.0))
                    pts.append((x, y, z))

            rt = [elevon_local_blender_to_part_unity(*part_unity_to_elevon_local_blender(*p)) for p in pts]
            for a, b in zip(pts, rt):
                for ca, cb in zip(a, b):
                    self.assertAlmostEqual(ca, cb, places=6)

            self.assertAlmostEqual(min(p[0] for p in rt), bmin[0], places=4)
            self.assertAlmostEqual(max(p[0] for p in rt), bmax[0], places=4)
            self.assertAlmostEqual(min(p[1] for p in rt), bmin[1], places=4)
            self.assertAlmostEqual(max(p[1] for p in rt), bmax[1], places=4)
            self.assertAlmostEqual(min(p[2] for p in rt), bmin[2], places=4)
            self.assertAlmostEqual(max(p[2] for p in rt), bmax[2], places=4)

    def test_collider_convex_and_hinge_clearance(self) -> None:
        for spec in ELEVON_SPECS:
            with self.subTest(part=spec.part_id):
                col_up = collider_profile_upper(spec)
                self.assertEqual(len(col_up), 3)
                # Collider must NOT protrude forward of Y = 0 (hinge axis) so it never clips parent wing
                for y, z in col_up:
                    self.assertLessEqual(y, 1e-6)
                    self.assertGreater(z, 0.0)
                verts = collider_vertices_ksp(spec)
                self.assertEqual(len(verts), 12)
                bmin, bmax = spec.expected_bounds_ksp
                self.assertGreater(min(v[0] for v in verts), bmin[0])
                self.assertLess(max(v[0] for v in verts), bmax[0])
                self.assertGreaterEqual(min(v[1] for v in verts), bmin[1] - 1e-6)
                self.assertLessEqual(max(v[1] for v in verts), 1e-6)
                self.assertAlmostEqual(max(v[2] for v in verts), bmax[2], places=4)

    def test_proportional_aero_and_mass_scaling(self) -> None:
        large = ELEVON_SPECS_BY_ID["oopsBigSElevonLarge"]
        small = ELEVON_SPECS_BY_ID["oopsBigSElevonSmall"]

        ratio_large = large.planform_area_m2 / STOCK_ELEVON2_AREA_M2
        ratio_small = small.planform_area_m2 / STOCK_ELEVON1_AREA_M2
        self.assertAlmostEqual(ratio_large, ratio_small, places=4)
        self.assertAlmostEqual(ratio_large, 1.1905, places=3)

        self.assertAlmostEqual(large.deflection_lift_coeff, round(1.16 * ratio_large, 2), places=2)
        self.assertAlmostEqual(large.mass_t, round(0.23 * ratio_large, 2), places=2)
        self.assertAlmostEqual(small.deflection_lift_coeff, round(0.77 * ratio_small, 2), places=2)
        self.assertAlmostEqual(small.mass_t, round(0.15 * ratio_small, 2), places=2)

    def test_uv_atlas_non_overlapping_and_monotonic_chord_u(self) -> None:
        self.assertEqual(uv_regions_overlap(), [])
        for name, (u0, v0, u1, v1) in UV_ATLAS_REGIONS.items():
            with self.subTest(region=name):
                self.assertGreaterEqual(u0, 0.02)
                self.assertGreaterEqual(v0, 0.02)
                self.assertLessEqual(u1, 0.98)
                self.assertLessEqual(v1, 0.98)
                self.assertLess(u0, u1)
                self.assertLess(v0, v1)
        for spec in ELEVON_SPECS:
            us = body_profile_u_coords(spec.body_upper)
            self.assertEqual(len(us), len(spec.body_upper))
            self.assertAlmostEqual(us[IDX_NOSE], BODY_U_NOSE, places=6)
            self.assertAlmostEqual(us[IDX_HINGE_CREST], BODY_U_HINGE, places=6)
            self.assertAlmostEqual(us[IDX_TE_BREAK], BODY_U_TE_BREAK, places=6)
            self.assertAlmostEqual(us[IDX_TE_EDGE], BODY_U_TE_EDGE, places=6)
            for a, b in zip(us, us[1:]):
                self.assertLess(a, b)

    def test_cfg_generation_and_validation(self) -> None:
        for spec in ELEVON_SPECS:
            with self.subTest(part=spec.part_id):
                cfg_text = render_part_cfg(spec)
                validate_cfg_text(spec, cfg_text)


if __name__ == "__main__":
    unittest.main()
