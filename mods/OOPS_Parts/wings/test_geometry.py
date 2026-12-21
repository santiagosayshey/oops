"""Pure-Python unit tests for OOPS Big-S Wing Connectors, Flush Right-Angle Deltas, corner/side variants, and `.cfg` generation."""

from __future__ import annotations

from pathlib import Path
import unittest

from mods.OOPS_Parts.wings.delta_geometry import (
    DELTA_EDGE_STYLES,
    DELTA_SPECS,
    DELTA_SPECS_BY_ID,
    DELTA_TIP_STYLES,
    build_delta_station_profile,
    build_delta_stations,
    delta_collider_vertices_ksp,
    render_delta_part_cfg,
    validate_delta_cfg_text,
)
from mods.OOPS_Parts.wings.geometry import (
    BIGS_375_UPPER_PROFILE,
    EDGE_STYLES,
    FLAT_EDGE_BEVEL_M,
    FULL_THICKNESS_M,
    HALF_THICKNESS_M,
    IDX_LE_NOSE,
    IDX_RCC_COLLAR,
    IDX_TE_SHOULDER,
    ROOT_TUCK_IN_M,
    SIDE_STYLES,
    STOCK_BIGS_6M_UPPER_PROFILE,
    UV_ATLAS_REGIONS,
    WING_SPECS,
    WING_SPECS_BY_ID,
    blender_to_ksp,
    build_connector_stations,
    collider_profile_upper,
    collider_vertices_ksp,
    full_closed_profile,
    is_upper_profile_convex,
    is_upper_profile_strictly_convex,
    ksp_to_blender,
    profile_arc_lengths,
    render_part_cfg,
    uv_regions_overlap,
    validate_cfg_text,
)

_ROOT = Path(__file__).resolve().parents[3]


class TestBigSWingGeometry(unittest.TestCase):
    def test_four_parts_defined(self) -> None:
        expected_ids = {
            "oopsBigSWingSquare",
            "oopsBigSWingRect",
            "oopsBigSWingSquare375",
            "oopsBigSWingRect188",
        }
        self.assertEqual(set(WING_SPECS_BY_ID.keys()), expected_ids)
        self.assertEqual(len(WING_SPECS), 4)

    def test_profiles_strictly_convex_and_exact_thickness(self) -> None:
        for name, prof in (
            ("6m", STOCK_BIGS_6M_UPPER_PROFILE),
            ("3.75m", BIGS_375_UPPER_PROFILE),
        ):
            with self.subTest(profile=name):
                self.assertEqual(len(prof), IDX_LE_NOSE + 1)
                self.assertTrue(is_upper_profile_strictly_convex(prof))
                self.assertAlmostEqual(max(z for _, z in prof), HALF_THICKNESS_M, places=4)
                self.assertAlmostEqual(2.0 * max(z for _, z in prof), FULL_THICKNESS_M, places=4)
                self.assertAlmostEqual(2.0 * prof[IDX_TE_SHOULDER][1], 0.4396, places=3)
                self.assertAlmostEqual(2.0 * prof[IDX_RCC_COLLAR][1], 0.5988, places=3)
                loop = full_closed_profile(prof)
                self.assertEqual(len(loop), 2 * len(prof) - 2)
                self.assertEqual(len(set(loop)), len(loop))

    def test_all_three_edge_styles_convex_and_bounds_invariant(self) -> None:
        for spec in WING_SPECS:
            for style in EDGE_STYLES:
                with self.subTest(part=spec.part_id, style=style):
                    ep = spec.edge_profile(style)
                    self.assertTrue(is_upper_profile_convex(ep.upper))
                    self.assertAlmostEqual(ep.upper[0][0], spec.y_min, places=4)
                    self.assertAlmostEqual(ep.upper[-1][0], spec.y_max, places=4)
                    self.assertAlmostEqual(max(z for _, z in ep.upper), HALF_THICKNESS_M, places=4)
                    loop = full_closed_profile(ep.upper)
                    self.assertEqual(len(loop), 2 * len(ep.upper) - 2)
                    self.assertEqual(len(set(loop)), len(loop))

                    if style == "CurvedLE":
                        self.assertEqual(ep.te_zone, "te_trim")
                        self.assertEqual(ep.le_zone, "rcc_le")
                    elif style == "FlatLE":
                        self.assertEqual(ep.te_zone, "te_trim")
                        self.assertEqual(ep.le_zone, "flat_face")
                        self.assertAlmostEqual(ep.upper[ep.skin_end][0], spec.y_max - FLAT_EDGE_BEVEL_M, places=4)
                        self.assertAlmostEqual(ep.upper[ep.skin_end][1], HALF_THICKNESS_M, places=4)
                        self.assertAlmostEqual(ep.upper[-2][0], spec.y_max, places=4)
                        self.assertAlmostEqual(ep.upper[-2][1], HALF_THICKNESS_M - FLAT_EDGE_BEVEL_M, places=4)
                    elif style == "FlatSlab":
                        self.assertEqual(ep.te_zone, "flat_face")
                        self.assertEqual(ep.le_zone, "flat_face")
                        for idx in range(ep.te_end, ep.skin_end + 1):
                            self.assertAlmostEqual(ep.upper[idx][1], HALF_THICKNESS_M, places=4)
                        self.assertAlmostEqual(ep.upper[1][0], spec.y_min, places=4)
                        self.assertAlmostEqual(ep.upper[-2][0], spec.y_max, places=4)

    def test_connector_edge_by_side_corner_combinations(self) -> None:
        """Verify all 4 orthogonal Front x Side corner cases on Square & Rect Connectors."""
        for spec in WING_SPECS:
            for edge_style in EDGE_STYLES:
                for side_style in SIDE_STYLES:
                    with self.subTest(part=spec.part_id, edge=edge_style, side=side_style):
                        stations = build_connector_stations(spec, edge_style, side_style)
                        xs = [st.x for st in stations]
                        self.assertEqual(xs, sorted(xs))
                        self.assertEqual(len(set(xs)), len(xs))
                        self.assertAlmostEqual(xs[0], spec.x_min, places=4)
                        self.assertAlmostEqual(xs[-2], 0.0, places=6)
                        self.assertAlmostEqual(xs[-1], ROOT_TUCK_IN_M, places=4)

                        # Every interior station with z > 0 is strictly convex
                        for st in stations[1:]:
                            self.assertTrue(is_upper_profile_convex(st.upper))
                            self.assertLessEqual(max(z for _, z in st.upper), HALF_THICKNESS_M + 1e-6)

                        tip_st = stations[0]
                        if side_style == "FlatSide":
                            # Full thickness right to the outer side at X = -span_m (0 corner thinning!)
                            self.assertAlmostEqual(max(z for _, z in tip_st.upper), HALF_THICKNESS_M, places=4)
                            self.assertAlmostEqual(tip_st.upper[-1][0], spec.y_max, places=4)
                            self.assertAlmostEqual(tip_st.upper[0][0], spec.y_min, places=4)
                            if edge_style in ("FlatLE", "FlatSlab"):
                                ep = spec.edge_profile(edge_style)
                                self.assertAlmostEqual(tip_st.upper[ep.skin_end][1], HALF_THICKNESS_M, places=4)
                        else:
                            # CurvedSide: outer tip tapers cleanly to z = 0 at X = -span_m
                            self.assertAlmostEqual(max(z for _, z in tip_st.upper), 0.0, places=6)
                            if edge_style in ("FlatLE", "FlatSlab"):
                                # Front face stays strictly coplanar at Y = y_max across ALL stations!
                                for st in stations[:-1]:
                                    self.assertAlmostEqual(st.upper[-1][0], spec.y_max, places=4)
                                if edge_style == "FlatSlab":
                                    for st in stations[:-1]:
                                        self.assertAlmostEqual(st.upper[0][0], spec.y_min, places=4)
                            else:
                                # CurvedLE + CurvedSide: quarter-round outer-front corner retracts y_le cleanly
                                self.assertLess(tip_st.upper[-1][0], spec.y_max - 0.30)
                                self.assertAlmostEqual(stations[-2].upper[-1][0], spec.y_max, places=4)

    def test_6m_pair_matches_stock_bigs_delta_root_chord(self) -> None:
        for pid, expected_span in (("oopsBigSWingSquare", 5.95), ("oopsBigSWingRect", 2.975)):
            spec = WING_SPECS_BY_ID[pid]
            self.assertAlmostEqual(spec.span_m, expected_span, places=4)
            self.assertAlmostEqual(spec.x_min, -expected_span, places=4)
            self.assertAlmostEqual(spec.x_max, ROOT_TUCK_IN_M, places=4)
            self.assertAlmostEqual(spec.y_min, -2.1867, places=4)
            self.assertAlmostEqual(spec.y_max, +3.7602, places=4)
            self.assertAlmostEqual(spec.chord_m, 5.9469, places=4)
            self.assertAlmostEqual(spec.full_thickness_m, 0.6480, places=4)

    def test_375_pair_centered_on_porkjet_grid(self) -> None:
        for pid, expected_span in (("oopsBigSWingSquare375", 3.75), ("oopsBigSWingRect188", 1.875)):
            spec = WING_SPECS_BY_ID[pid]
            self.assertAlmostEqual(spec.span_m, expected_span, places=4)
            self.assertAlmostEqual(spec.x_min, -expected_span, places=4)
            self.assertAlmostEqual(spec.x_max, ROOT_TUCK_IN_M, places=4)
            self.assertAlmostEqual(spec.y_min, -1.8750, places=4)
            self.assertAlmostEqual(spec.y_max, +1.8750, places=4)
            self.assertAlmostEqual(spec.chord_m, 3.7500, places=4)
            self.assertAlmostEqual(spec.full_thickness_m, 0.6480, places=4)

    def test_stock_bigs_scaling_ratios(self) -> None:
        for spec in WING_SPECS:
            with self.subTest(part=spec.part_id):
                self.assertAlmostEqual(spec.mass_t / spec.deflection_lift_coeff, 0.10, places=6)
                self.assertAlmostEqual(spec.liquid_fuel / spec.deflection_lift_coeff, 60.0, places=6)
                self.assertAlmostEqual(spec.cost / spec.deflection_lift_coeff, 600.0, places=6)
                self.assertAlmostEqual(spec.com_offset[0], -0.5 * spec.span_m, places=4)
                self.assertAlmostEqual(spec.com_offset[2], 0.0, places=6)

    def test_blender_ksp_axis_mapping(self) -> None:
        for spec in WING_SPECS:
            for style in EDGE_STYLES:
                ep = spec.edge_profile(style)
                b_pts = [
                    ksp_to_blender(x, y, z)
                    for x in (spec.x_min, spec.x_max)
                    for y, z in full_closed_profile(ep.upper)
                ]
                k_pts = [blender_to_ksp(*p) for p in b_pts]
                bmin, bmax = spec.expected_bounds_ksp
                self.assertAlmostEqual(min(p[0] for p in k_pts), bmin[0], places=4)
                self.assertAlmostEqual(max(p[0] for p in k_pts), bmax[0], places=4)
                self.assertAlmostEqual(min(p[1] for p in k_pts), bmin[1], places=4)
                self.assertAlmostEqual(max(p[1] for p in k_pts), bmax[1], places=4)
                self.assertAlmostEqual(min(p[2] for p in k_pts), bmin[2], places=4)
                self.assertAlmostEqual(max(p[2] for p in k_pts), bmax[2], places=4)

    def test_collider_convex_and_enclosed_all_edge_and_side_styles(self) -> None:
        for spec in WING_SPECS:
            for style in EDGE_STYLES:
                for side_style in SIDE_STYLES:
                    with self.subTest(part=spec.part_id, style=style, side=side_style):
                        ep = spec.edge_profile(style)
                        col_up = collider_profile_upper(ep.upper, style)
                        self.assertTrue(is_upper_profile_convex(col_up))
                        verts = collider_vertices_ksp(spec, style, side_style)
                        xs = [v[0] for v in verts]
                        ys = [v[1] for v in verts]
                        zs = [v[2] for v in verts]
                        bmin, bmax = spec.expected_bounds_ksp
                        self.assertGreaterEqual(min(xs), bmin[0] - 1e-6)
                        self.assertLessEqual(max(xs), bmax[0] + 1e-6)
                        self.assertGreaterEqual(min(ys), bmin[1] - 1e-6)
                        self.assertLessEqual(max(ys), bmax[1] + 1e-6)
                        self.assertGreaterEqual(min(zs), bmin[2] - 1e-6)
                        self.assertLessEqual(max(zs), bmax[2] + 1e-6)

    def test_uv_atlas_non_overlapping_and_arc_lengths(self) -> None:
        self.assertEqual(uv_regions_overlap(), [])
        for name, (u0, v0, u1, v1) in UV_ATLAS_REGIONS.items():
            with self.subTest(region=name):
                self.assertGreater(u0, 0.0)
                self.assertGreater(v0, 0.0)
                self.assertLess(u1, 1.0)
                self.assertLess(v1, 1.0)
                self.assertLess(u0, u1)
                self.assertLess(v0, v1)
        for spec in WING_SPECS:
            for style in EDGE_STYLES:
                ep = spec.edge_profile(style)
                for i0, i1 in ((0, ep.te_end), (ep.te_end, ep.skin_end), (ep.skin_end, len(ep.upper) - 1)):
                    ts = profile_arc_lengths(ep.upper, i0, i1)
                    self.assertAlmostEqual(ts[0], 0.0, places=6)
                    self.assertAlmostEqual(ts[-1], 1.0, places=6)
                    self.assertEqual(ts, sorted(ts))

    def test_cfg_generation_and_validation(self) -> None:
        for spec in WING_SPECS:
            with self.subTest(part=spec.part_id):
                cfg_text = render_part_cfg(spec)
                validate_cfg_text(spec, cfg_text)


class TestBigSDeltaGeometry(unittest.TestCase):
    def test_three_delta_parts_defined_and_6x6_hidden_legacy(self) -> None:
        expected_ids = {"oopsBigSDelta6x6", "oopsBigSDelta3x6", "oopsBigSDelta375"}
        self.assertEqual(set(DELTA_SPECS_BY_ID.keys()), expected_ids)
        self.assertEqual(len(DELTA_SPECS), 3)
        self.assertTrue(DELTA_SPECS_BY_ID["oopsBigSDelta6x6"].hidden_legacy)
        self.assertFalse(DELTA_SPECS_BY_ID["oopsBigSDelta3x6"].hidden_legacy)
        self.assertFalse(DELTA_SPECS_BY_ID["oopsBigSDelta375"].hidden_legacy)

    def test_delta_scaling_and_centroids(self) -> None:
        for spec in DELTA_SPECS:
            with self.subTest(part=spec.part_id):
                self.assertAlmostEqual(spec.mass_t / spec.deflection_lift_coeff, 0.10, places=6)
                self.assertAlmostEqual(spec.liquid_fuel / spec.deflection_lift_coeff, 60.0, places=6)
                self.assertAlmostEqual(spec.cost / spec.deflection_lift_coeff, 600.0, places=6)
                self.assertAlmostEqual(spec.com_offset[0], -spec.span_m / 3.0, places=3)
                self.assertAlmostEqual(spec.com_offset[1], (2.0 * spec.y_min + spec.y_max) / 3.0, places=3)
                self.assertAlmostEqual(spec.com_offset[2], 0.0, places=6)
                self.assertAlmostEqual(spec.full_thickness_m, FULL_THICKNESS_M, places=4)

        self.assertAlmostEqual(DELTA_SPECS_BY_ID["oopsBigSDelta6x6"].sweep_deg, 45.0, places=1)
        self.assertAlmostEqual(DELTA_SPECS_BY_ID["oopsBigSDelta375"].sweep_deg, 45.0, places=2)
        self.assertAlmostEqual(DELTA_SPECS_BY_ID["oopsBigSDelta3x6"].sweep_deg, 63.43, places=1)

    def test_root_profile_matches_connectors_and_stock_delta_exactly(self) -> None:
        for spec in DELTA_SPECS:
            for flush_c in (False, True):
                st = build_delta_station_profile(spec, 0.0, spec.chord_m, "CurvedTE", flush_corner=flush_c)
                self.assertEqual(len(st.upper), len(spec.profile_upper))
                for (y_got, z_got), (y_exp, z_exp) in zip(st.upper, spec.profile_upper):
                    self.assertAlmostEqual(y_got, y_exp, places=4)
                    self.assertAlmostEqual(z_got, z_exp, places=4)

    def test_flush_corner_zero_trailing_thinning(self) -> None:
        """Critical regression test: FlushCorner on FlushTE holds FULL 0.648 m trailing depth all the way to X=-span!"""
        for spec in DELTA_SPECS:
            stations_flush = build_delta_stations(spec, "FlushTE", "FlushCorner")
            # Every non-tuck station from outer corner X=-span_m to root X=0 holds full 0.324 m half-thickness at TE!
            for st in stations_flush[:-1]:
                self.assertAlmostEqual(st.upper[2][1], HALF_THICKNESS_M, places=4)
                self.assertTrue(is_upper_profile_convex(st.upper))

            # Meanwhile SharpCorner (exposed wingtip) tapers cleanly down toward X=-span_m
            stations_sharp = build_delta_stations(spec, "FlushTE", "SharpCorner")
            self.assertLess(stations_sharp[0].upper[2][1], 0.12)
            self.assertAlmostEqual(stations_sharp[-2].upper[2][1], HALF_THICKNESS_M, places=4)

            # CurvedTE + FlushCorner keeps full 0.648 m peak depth all the way to the outer corner!
            stations_cte_flush = build_delta_stations(spec, "CurvedTE", "FlushCorner")
            for st in stations_cte_flush[:-1]:
                self.assertAlmostEqual(max(z for _, z in st.upper), HALF_THICKNESS_M, places=4)
                self.assertTrue(is_upper_profile_convex(st.upper))

    def test_all_delta_stations_convex_and_flush_bounds(self) -> None:
        for spec in DELTA_SPECS:
            for edge_style in DELTA_EDGE_STYLES:
                for tip_style in DELTA_TIP_STYLES:
                    with self.subTest(part=spec.part_id, edge=edge_style, tip=tip_style):
                        stations = build_delta_stations(spec, edge_style, tip_style)
                        self.assertGreaterEqual(len(stations), 6)
                        xs = [st.x for st in stations]
                        self.assertEqual(xs, sorted(xs))
                        self.assertEqual(len(set(xs)), len(xs))
                        bmin, bmax = spec.expected_bounds_ksp(tip_style)
                        self.assertAlmostEqual(xs[0], bmin[0], places=4)
                        self.assertAlmostEqual(xs[-1], bmax[0], places=4)
                        n_up = len(stations[0].upper)
                        for st in stations:
                            self.assertEqual(len(st.upper), n_up)
                            self.assertTrue(is_upper_profile_convex(st.upper))
                            loop = full_closed_profile(st.upper)
                            self.assertEqual(len(set(loop)), len(loop))
                            self.assertLessEqual(max(z for _, z in st.upper), HALF_THICKNESS_M + 1e-6)
                        root_st = stations[-2]
                        self.assertAlmostEqual(root_st.x, 0.0, places=6)
                        self.assertAlmostEqual(root_st.upper[0][0], spec.y_min, places=4)
                        self.assertAlmostEqual(root_st.upper[-1][0], spec.y_max, places=4)
                        self.assertAlmostEqual(max(z for _, z in root_st.upper), HALF_THICKNESS_M, places=4)
                        if edge_style == "FlatSlab":
                            for idx in range(root_st.te_end, root_st.skin_end + 1):
                                self.assertAlmostEqual(root_st.upper[idx][1], HALF_THICKNESS_M, places=4)

    def test_delta_colliders_enclosed_all_variants(self) -> None:
        for spec in DELTA_SPECS:
            for edge_style in DELTA_EDGE_STYLES:
                for tip_style in DELTA_TIP_STYLES:
                    with self.subTest(part=spec.part_id, edge=edge_style, tip=tip_style):
                        verts = delta_collider_vertices_ksp(spec, edge_style, tip_style)
                        self.assertGreaterEqual(len(verts), 8)
                        bmin, bmax = spec.expected_bounds_ksp(tip_style)
                        self.assertAlmostEqual(min(v[0] for v in verts), bmin[0], places=4)
                        self.assertLessEqual(max(v[0] for v in verts), bmax[0] + 1e-6)
                        self.assertAlmostEqual(min(v[1] for v in verts), bmin[1], places=4)
                        self.assertAlmostEqual(max(v[1] for v in verts), bmax[1], places=4)
                        self.assertGreaterEqual(min(v[2] for v in verts), bmin[2] - 1e-6)
                        self.assertLessEqual(max(v[2] for v in verts), bmax[2] + 1e-6)

    def test_delta_cfg_generation_and_validation(self) -> None:
        for spec in DELTA_SPECS:
            with self.subTest(part=spec.part_id):
                cfg_text = render_delta_part_cfg(spec)
                validate_delta_cfg_text(spec, cfg_text)

    def test_stock_bigs_patch_cfg_invariants(self) -> None:
        patch_path = _ROOT / "mods" / "OOPS_Patches" / "GameData" / "BigS_DarkThermal.cfg"
        text = patch_path.read_text(encoding="utf-8")
        self.assertEqual(text.count("{"), text.count("}"))
        for needle in (
            "@PART[wingShuttleStrake|wingShuttleElevon1|wingShuttleElevon2|wingShuttleRudder]:NEEDS[B9PartSwitch]:FINAL",
            "@PART[wingShuttleDelta]:NEEDS[B9PartSwitch]:FINAL",
            "model = OOPS_Parts/Parts/bigs_wings/oopsBigSDelta6x6",
            "moduleID = shapeSwitch",
            "name = StockCurved",
            "transform = DeltaWing",
            "name = FlushElevonTE",
            "transform = Edge_CurvedTE",
            "name = FlushForeAftTE",
            "transform = Edge_FlushTE",
            "name = FlushFlatSlab",
            "transform = Edge_FlatSlab",
            "moduleID = tipSwitch",
            "name = FlushCorner",
            "transform = Tip_FlushCorner",
            "name = SharpCorner",
            "transform = Tip_Sharp",
            "name = ClippedTip",
            "transform = Tip_Clipped",
            "name = ShuttleWhite",
            "name = ShuttleWhiteTiled",
            "name = DarkThermal",
            "texture = OOPS_Patches/Textures/ShuttleWings_WhiteTiled",
            "texture = OOPS_Patches/Textures/ShuttleWings_Dark",
            "texture = OOPS_Parts/Parts/bigs_wings/bigs_wings_stock_white_DIFF",
            "texture = OOPS_Parts/Parts/bigs_wings/bigs_wings_stock_NRM",
            "baseTransform = oopsBigSDelta6x6_Model",
        ):
            self.assertIn(needle, text)


if __name__ == "__main__":
    unittest.main()
