"""Pure-Python unit tests for Big-S Wing Connectors, Delta Wings (Type A & Type B), FlushBlend math,
zero-jargon `.cfg` UI validation, and Unity `.mu` outward skin winding verification."""

from __future__ import annotations

import math
from pathlib import Path
import unittest

from mods.OOPS_Parts.wings.delta_geometry import (
    DELTA_BACK_STYLES,
    DELTA_CORNER_STYLES,
    DELTA_SHAPE_STYLES,
    DELTA_SPECS,
    DELTA_SPECS_BY_ID,
    build_delta_station_profile,
    build_delta_stations,
    delta_collider_vertices_ksp,
    render_delta_part_cfg,
    validate_delta_cfg_text,
)
from mods.OOPS_Parts.wings.geometry import (
    BACK_STYLES,
    BIGS_375_UPPER_PROFILE,
    CORNER_STYLES,
    FLAT_EDGE_BEVEL_M,
    FRONT_STYLES,
    FULL_THICKNESS_M,
    HALF_THICKNESS_M,
    IDX_LE_NOSE,
    IDX_RCC_COLLAR,
    IDX_TE_SHOULDER,
    LE_BLEND_CURVE,
    LE_BLEND_FULL_WIDTH_M,
    LE_BLEND_RCC_WIDTH_M,
    LE_BLEND_SKIRT_WIDTH_M,
    ROOT_TUCK_IN_M,
    STOCK_BIGS_6M_UPPER_PROFILE,
    UV_ATLAS_REGIONS,
    WING_SPECS,
    WING_SPECS_BY_ID,
    assert_clean_cfg_ui_strings,
    blender_to_ksp,
    collider_profile_upper,
    collider_vertices_ksp,
    eval_flush_blend_z,
    eval_le_blend_norm,
    flush_blend_zone,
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
_KSP_PARTS_DIR = Path(
    "/mnt/c/Program Files (x86)/Steam/steamapps/common/Kerbal Space Program/GameData/OOPS_Parts/Parts/bigs_wings"
)


class TestBigSWingGeometry(unittest.TestCase):
    def test_four_connector_parts_defined(self) -> None:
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

    def test_all_front_x_back_profiles_convex_and_bounds_invariant(self) -> None:
        for spec in WING_SPECS:
            for front in FRONT_STYLES:
                for back in BACK_STYLES:
                    with self.subTest(part=spec.part_id, front=front, back=back):
                        ep = spec.connector_profile(front, back)
                        self.assertTrue(is_upper_profile_convex(ep.upper))
                        self.assertAlmostEqual(ep.upper[0][0], spec.y_min, places=4)
                        self.assertAlmostEqual(ep.upper[-1][0], spec.y_max, places=4)
                        self.assertAlmostEqual(max(z for _, z in ep.upper), HALF_THICKNESS_M, places=4)
                        loop = full_closed_profile(ep.upper)
                        self.assertEqual(len(loop), 2 * len(ep.upper) - 2)
                        self.assertEqual(len(set(loop)), len(loop))

                        self.assertEqual(ep.te_zone, "te_trim" if back == "ElevonBack" else "flat_face")
                        self.assertEqual(ep.le_zone, "rcc_le" if front == "CurvedFront" else "flat_face")
                        if front == "FlatFront":
                            self.assertAlmostEqual(ep.upper[ep.skin_end][0], spec.y_max - FLAT_EDGE_BEVEL_M, places=4)
                            self.assertAlmostEqual(ep.upper[ep.skin_end][1], HALF_THICKNESS_M, places=4)
                        if back == "FlatBack":
                            self.assertAlmostEqual(ep.upper[1][0], spec.y_min, places=4)
                            self.assertAlmostEqual(ep.upper[ep.te_end][1], HALF_THICKNESS_M, places=4)

    def test_flush_blend_exact_3d_math_and_rcc_zones(self) -> None:
        """Verify exact g(d) curve, B/AC boundary matching, and RCC/skin UV split."""
        self.assertAlmostEqual(eval_le_blend_norm(0.0), 0.0, places=6)
        self.assertAlmostEqual(eval_le_blend_norm(LE_BLEND_RCC_WIDTH_M), 0.9241, places=3)
        self.assertAlmostEqual(eval_le_blend_norm(LE_BLEND_FULL_WIDTH_M), 1.0, places=6)
        self.assertAlmostEqual(eval_le_blend_norm(3.0), 1.0, places=6)

        # Strictly monotonic and concave-down LE_BLEND_CURVE
        for (d0, g0), (d1, g1) in zip(LE_BLEND_CURVE, LE_BLEND_CURVE[1:]):
            self.assertGreater(d1, d0)
            self.assertGreater(g1, g0)

        for spec in WING_SPECS:
            # Corner region [0, 1.3301]^2 fits strictly inside every connector's flat deck
            self.assertLess(LE_BLEND_FULL_WIDTH_M, spec.span_m)
            self.assertLess(LE_BLEND_FULL_WIDTH_M, spec.y_max - spec.profile_upper[7][0])

            for back in BACK_STYLES:
                # At corner apex (x_min, y_max): z == 0 (zero protruding box!)
                self.assertAlmostEqual(
                    eval_flush_blend_z(spec, "FlatFront", back, spec.x_min, spec.y_max), 0.0, places=6
                )
                # Along front edge (d_front=0, d_side=0.6403): z == 0.924 * HALF_THICKNESS_M (matches Delta B!)
                self.assertAlmostEqual(
                    eval_flush_blend_z(spec, "FlatFront", back, spec.x_min + LE_BLEND_RCC_WIDTH_M, spec.y_max),
                    HALF_THICKNESS_M * 0.9241,
                    places=3,
                )
                # Along outer side (d_side=0, d_front=0.6403): z == 0.924 * HALF_THICKNESS_M (matches Delta A!)
                self.assertAlmostEqual(
                    eval_flush_blend_z(spec, "FlatFront", back, spec.x_min, spec.y_max - LE_BLEND_RCC_WIDTH_M),
                    HALF_THICKNESS_M * 0.9241,
                    places=3,
                )
                # Diagonal midpoint: d_side + d_front <= 0.7850 m (grey RCC + stock black skirt) -> rcc_le; > 0.7850 m -> skin
                self.assertEqual(flush_blend_zone(0.39, 0.39), "rcc_le")
                self.assertEqual(flush_blend_zone(0.42, 0.42), "skin")
                # Beyond d_side + d_front >= 1.3301: full HALF_THICKNESS_M
                self.assertAlmostEqual(
                    eval_flush_blend_z(spec, "FlatFront", back, spec.x_min + 0.70, spec.y_max - 0.70),
                    HALF_THICKNESS_M,
                    places=4,
                )
                # On CurvedFront, FlushBlend matches CurvedFront cleanly
                self.assertAlmostEqual(
                    eval_flush_blend_z(spec, "CurvedFront", back, spec.x_min, spec.y_max),
                    0.0,
                    places=6,
                )

    def test_6m_pair_and_375_pair_dimensions(self) -> None:
        for pid, expected_span in (("oopsBigSWingSquare", 5.95), ("oopsBigSWingRect", 2.975)):
            spec = WING_SPECS_BY_ID[pid]
            self.assertAlmostEqual(spec.span_m, expected_span, places=4)
            self.assertAlmostEqual(spec.y_min, -2.1867, places=4)
            self.assertAlmostEqual(spec.y_max, +3.7602, places=4)
            self.assertAlmostEqual(spec.full_thickness_m, 0.6480, places=4)

        for pid, expected_span in (("oopsBigSWingSquare375", 3.75), ("oopsBigSWingRect188", 1.875)):
            spec = WING_SPECS_BY_ID[pid]
            self.assertAlmostEqual(spec.span_m, expected_span, places=4)
            self.assertAlmostEqual(spec.y_min, -1.8750, places=4)
            self.assertAlmostEqual(spec.y_max, +1.8750, places=4)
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
            for front in FRONT_STYLES:
                for back in BACK_STYLES:
                    ep = spec.connector_profile(front, back)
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

    def test_collider_convex_and_enclosed_all_variants(self) -> None:
        for spec in WING_SPECS:
            for front in FRONT_STYLES:
                for back in BACK_STYLES:
                    for corner in CORNER_STYLES:
                        with self.subTest(part=spec.part_id, front=front, back=back, corner=corner):
                            ep = spec.connector_profile(front, back)
                            col_up = collider_profile_upper(ep.upper, front, back)
                            self.assertTrue(is_upper_profile_convex(col_up))
                            verts = collider_vertices_ksp(spec, front, back, corner)
                            bmin, bmax = spec.expected_bounds_ksp
                            self.assertGreaterEqual(min(v[0] for v in verts), bmin[0] - 1e-6)
                            self.assertLessEqual(max(v[0] for v in verts), bmax[0] + 1e-6)
                            self.assertGreaterEqual(min(v[1] for v in verts), bmin[1] - 1e-6)
                            self.assertLessEqual(max(v[1] for v in verts), bmax[1] + 1e-6)
                            self.assertGreaterEqual(min(v[2] for v in verts), bmin[2] - 1e-6)
                            self.assertLessEqual(max(v[2] for v in verts), bmax[2] + 1e-6)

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
            for front in FRONT_STYLES:
                for back in BACK_STYLES:
                    ep = spec.connector_profile(front, back)
                    for i0, i1 in ((0, ep.te_end), (ep.te_end, ep.skin_end), (ep.skin_end, len(ep.upper) - 1)):
                        ts = profile_arc_lengths(ep.upper, i0, i1)
                        self.assertAlmostEqual(ts[0], 0.0, places=6)
                        self.assertAlmostEqual(ts[-1], 1.0, places=6)
                        self.assertEqual(ts, sorted(ts))

    def test_connector_cfg_generation_and_zero_jargon(self) -> None:
        for spec in WING_SPECS:
            with self.subTest(part=spec.part_id):
                cfg_text = render_part_cfg(spec)
                validate_cfg_text(spec, cfg_text)


class TestBigSDeltaGeometry(unittest.TestCase):
    def test_only_two_delta_specs_and_no_delta375(self) -> None:
        self.assertEqual(set(DELTA_SPECS_BY_ID.keys()), {"oopsBigSDelta6x6", "oopsBigSDelta3x6"})
        self.assertNotIn("oopsBigSDelta375", DELTA_SPECS_BY_ID)
        self.assertTrue(DELTA_SPECS_BY_ID["oopsBigSDelta6x6"].hidden_legacy)
        self.assertFalse(DELTA_SPECS_BY_ID["oopsBigSDelta3x6"].hidden_legacy)
        self.assertEqual(DELTA_SPECS_BY_ID["oopsBigSDelta3x6"].title, "Big-S Delta Wing Type B")
        self.assertEqual(DELTA_SPECS_BY_ID["oopsBigSDelta3x6"].shapes, ("SweptOgive", "StraightDelta"))
        # Verify deleted oopsBigSDelta375 files do not exist in GameData
        self.assertFalse((_KSP_PARTS_DIR / "oopsBigSDelta375.mu").exists())
        self.assertFalse((_KSP_PARTS_DIR / "oopsBigSDelta375.cfg").exists())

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
        self.assertAlmostEqual(DELTA_SPECS_BY_ID["oopsBigSDelta3x6"].sweep_deg, 63.43, places=1)

    def test_root_profile_matches_connectors_and_stock_delta(self) -> None:
        for spec in DELTA_SPECS:
            for flush_c in (False, True):
                st = build_delta_station_profile(spec, 0.0, spec.chord_m, "ElevonBack", flush_corner=flush_c)
                self.assertEqual(len(st.upper), len(spec.profile_upper))
                for (y_got, z_got), (y_exp, z_exp) in zip(st.upper, spec.profile_upper):
                    self.assertAlmostEqual(y_got, y_exp, places=4)
                    self.assertAlmostEqual(z_got, z_exp, places=4)

    def test_flush_corner_and_tapered_tip_behavior(self) -> None:
        for spec in DELTA_SPECS:
            stations_flush = build_delta_stations(spec, "FlushBack", "FlushCorner", shape_style="StraightDelta")
            for st in stations_flush[:-1]:
                self.assertAlmostEqual(st.upper[2][1], HALF_THICKNESS_M, places=4)
                self.assertTrue(is_upper_profile_convex(st.upper))

            stations_tap = build_delta_stations(spec, "FlushBack", "TaperedTip", shape_style="StraightDelta")
            self.assertLess(stations_tap[0].upper[2][1], 0.06)
            self.assertAlmostEqual(stations_tap[-2].upper[2][1], HALF_THICKNESS_M, places=4)

            stations_el_flush = build_delta_stations(spec, "ElevonBack", "FlushCorner", shape_style="StraightDelta")
            for st in stations_el_flush[:-1]:
                self.assertAlmostEqual(max(z for _, z in st.upper), HALF_THICKNESS_M, places=4)
                self.assertTrue(is_upper_profile_convex(st.upper))

        # Regression: BOTH Type A (6x6, 45 deg) AND Type B (3x6, 63.4 deg) on FlushBack+TaperedTip
        # must match stock Swept Ogive & Connector FlushBlend at d_side=0.6403 m (RCC) and d_side=0.7850 m (black skirt)!
        for pid in ("oopsBigSDelta6x6", "oopsBigSDelta3x6"):
            spec = DELTA_SPECS_BY_ID[pid]
            x_skirt = -spec.span_m + LE_BLEND_SKIRT_WIDTH_M
            st_sk = build_delta_station_profile(
                spec, x_skirt, spec.local_chord(x_skirt, "StraightDelta"), "FlushBack", flush_corner=False
            )
            self.assertAlmostEqual(st_sk.upper[2][1], HALF_THICKNESS_M * 0.9417, places=2)
            # Just outboard of d_side=0.7850 m, entire station is inside rcc_le (RCC + black skirt, 0 white sliver!)
            x_out = -spec.span_m + 0.65
            st_out = build_delta_station_profile(
                spec, x_out, spec.local_chord(x_out, "StraightDelta"), "FlushBack", flush_corner=False
            )
            self.assertEqual(st_out.skin_end, 2)

    def test_all_delta_shapes_backs_corners_convex(self) -> None:
        for spec in DELTA_SPECS:
            for shape in spec.shapes:
                for back in DELTA_BACK_STYLES:
                    for corner in DELTA_CORNER_STYLES:
                        with self.subTest(part=spec.part_id, shape=shape, back=back, corner=corner):
                            stations = build_delta_stations(spec, back, corner, shape_style=shape)
                            self.assertGreaterEqual(len(stations), 6)
                            xs = [st.x for st in stations]
                            self.assertEqual(xs, sorted(xs))
                            self.assertEqual(len(set(xs)), len(xs))
                            bmin, bmax = spec.expected_bounds_ksp()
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

    def test_delta_colliders_enclosed_all_variants(self) -> None:
        for spec in DELTA_SPECS:
            for shape in spec.shapes:
                for back in DELTA_BACK_STYLES:
                    for corner in DELTA_CORNER_STYLES:
                        with self.subTest(part=spec.part_id, shape=shape, back=back, corner=corner):
                            verts = delta_collider_vertices_ksp(spec, back, corner, shape_style=shape)
                            self.assertGreaterEqual(len(verts), 8)
                            bmin, bmax = spec.expected_bounds_ksp()
                            self.assertAlmostEqual(min(v[0] for v in verts), bmin[0], places=4)
                            self.assertLessEqual(max(v[0] for v in verts), bmax[0] + 1e-6)
                            self.assertAlmostEqual(min(v[1] for v in verts), bmin[1], places=4)
                            self.assertAlmostEqual(max(v[1] for v in verts), bmax[1], places=4)
                            self.assertGreaterEqual(min(v[2] for v in verts), bmin[2] - 1e-6)
                            self.assertLessEqual(max(v[2] for v in verts), bmax[2] + 1e-6)

    def test_delta_cfg_generation_and_zero_jargon(self) -> None:
        for spec in DELTA_SPECS:
            with self.subTest(part=spec.part_id):
                cfg_text = render_delta_part_cfg(spec)
                validate_delta_cfg_text(spec, cfg_text)

    def test_stock_bigs_patch_cfg_invariants_and_zero_jargon(self) -> None:
        patch_path = _ROOT / "mods" / "OOPS_Patches" / "GameData" / "BigS_DarkThermal.cfg"
        text = patch_path.read_text(encoding="utf-8")
        self.assertEqual(text.count("{"), text.count("}"))
        assert_clean_cfg_ui_strings(text, label="BigS_DarkThermal.cfg")
        for bad in ("FlatSlab", "ClippedTip", "Tip_Clipped", "Edge_FlatSlab", "Stock Geometric White"):
            self.assertNotIn(bad, text)
        for needle in (
            "@PART[wingShuttleStrake|wingShuttleElevon1|wingShuttleElevon2|wingShuttleRudder]:NEEDS[B9PartSwitch]:FINAL",
            "@PART[wingShuttleDelta]:NEEDS[B9PartSwitch]:FINAL",
            "@title = Big-S Delta Wing Type A",
            "model = OOPS_Parts/Parts/bigs_wings/oopsBigSDelta6x6",
            "moduleID = shapeSwitch",
            "switcherDescription = Shape",
            "name = SweptOgive",
            "title = Swept Ogive",
            "transform = DeltaWing",
            "name = StraightDelta",
            "title = Straight Delta",
            "transform = Shape_StraightDelta",
            "moduleID = backEdgeSwitch",
            "switcherDescription = Back Edge",
            "name = ElevonBack",
            "title = Elevon Back",
            "transform = Back_ElevonBack",
            "name = FlushBack",
            "title = Flush Back",
            "transform = Back_FlushBack",
            "moduleID = cornerSwitch",
            "switcherDescription = Outer Corner",
            "name = FlushCorner",
            "title = Flush Corner",
            "transform = Corner_FlushCorner",
            "name = TaperedTip",
            "title = Tapered Tip",
            "transform = Corner_TaperedTip",
            "moduleID = finishSwitch",
            "name = ShuttleWhite",
            "title = Delta White",
            "name = QuiltedWhite",
            "title = Quilted White",
            "name = DarkThermal",
            "title = Dark Thermal",
            "texture = OOPS_Patches/Textures/ShuttleWings_WhiteTiled",
            "texture = OOPS_Patches/Textures/ShuttleWings_Dark",
            "texture = OOPS_Parts/Parts/bigs_wings/bigs_wings_stock_white_DIFF",
            "texture = OOPS_Parts/Parts/bigs_wings/bigs_wings_stock_NRM",
            "baseTransform = oopsBigSDelta6x6_Model",
        ):
            self.assertIn(needle, text)

    def test_exported_mu_outward_skin_winding(self) -> None:
        """Verify 0 inward top/bottom skin triangles across every exported Big-S `.mu` in GameData."""
        from tools.mu_parser import MAT4_IDENTITY, mat4_from_trs, mat4_mul, parse_mu_file

        expected_mus = (
            "oopsBigSWingSquare.mu",
            "oopsBigSWingRect.mu",
            "oopsBigSWingSquare375.mu",
            "oopsBigSWingRect188.mu",
            "oopsBigSDelta6x6.mu",
            "oopsBigSDelta3x6.mu",
        )
        for mu_name in expected_mus:
            mu_path = _KSP_PARTS_DIR / mu_name
            if not mu_path.exists():
                self.fail(f"Missing exported {mu_path}")
            with self.subTest(mu=mu_name):
                mu = parse_mu_file(mu_path)
                total_skin = 0
                inward_skin = 0
                mesh_count = 0

                def _walk(node: object, parent_m: object, is_root: bool) -> None:
                    nonlocal total_skin, inward_skin, mesh_count
                    eff_pos = (0.0, 0.0, 0.0) if is_root else node.local_pos  # type: ignore[attr-defined]
                    world_m = mat4_mul(
                        parent_m,  # type: ignore[arg-type]
                        mat4_from_trs(eff_pos, node.local_rot, node.local_scale),  # type: ignore[attr-defined]
                    )
                    if node.mesh and node.has_renderer:  # type: ignore[attr-defined]
                        mesh_count += 1
                        v = node.mesh.verts  # type: ignore[attr-defined]
                        pts = []
                        for i in range(0, len(v), 3):
                            vx, vy, vz = v[i], v[i + 1], v[i + 2]
                            wx = world_m[0][0] * vx + world_m[0][1] * vy + world_m[0][2] * vz + world_m[0][3]
                            wy = world_m[1][0] * vx + world_m[1][1] * vy + world_m[1][2] * vz + world_m[1][3]
                            wz = world_m[2][0] * vx + world_m[2][1] * vy + world_m[2][2] * vz + world_m[2][3]
                            self.assertTrue(math.isfinite(wx) and math.isfinite(wy) and math.isfinite(wz))
                            pts.append((wx, wy, wz))
                        x_min_mesh = min(p[0] for p in pts)
                        for sm in node.mesh.submeshes:  # type: ignore[attr-defined]
                            for k in range(0, len(sm), 3):
                                p0, p1, p2 = pts[sm[k]], pts[sm[k + 1]], pts[sm[k + 2]]
                                e1 = (p1[0] - p0[0], p1[1] - p0[1], p1[2] - p0[2])
                                e2 = (p2[0] - p0[0], p2[1] - p0[1], p2[2] - p0[2])
                                nx = e1[1] * e2[2] - e1[2] * e2[1]
                                ny = e1[2] * e2[0] - e1[0] * e2[2]
                                nz = e1[0] * e2[1] - e1[1] * e2[0]
                                nlen = math.sqrt(nx * nx + ny * ny + nz * nz)
                                if nlen < 1e-10:
                                    continue
                                mx = (p0[0] + p1[0] + p2[0]) / 3.0
                                mz = (p0[2] + p1[2] + p2[2]) / 3.0
                                if mx > x_min_mesh + 0.025 and abs(mz) > 0.02 and abs(nz) / nlen > 0.5:
                                    total_skin += 1
                                    if nz * mz <= 0.0:
                                        inward_skin += 1
                    for ch in node.children:  # type: ignore[attr-defined]
                        _walk(ch, world_m, False)

                _walk(mu.root, MAT4_IDENTITY, True)
                self.assertGreater(mesh_count, 0)
                self.assertGreater(total_skin, 0)
                self.assertEqual(inward_skin, 0, f"{mu_name}: {inward_skin}/{total_skin} skin tris inward")


if __name__ == "__main__":
    unittest.main()
