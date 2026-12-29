"""Offline unit tests for OOPS FSW modules (zero KSP or network dependencies)."""

from __future__ import annotations

import math
from types import SimpleNamespace
import unittest
from unittest.mock import MagicMock, patch

import krpc
from krpc.services.krpc import ObjectDestroyedException

from fsw import ascent, bodies, connection, geo, hopper, landing, maneuver, payload, phases, reentry, rendezvous, science, specs
from fsw.craft import Craft
from fsw.mission import MissionAbort
from fsw.outcomes import BurnedOut, Failed, Ok


def _make_ctx() -> MagicMock:
    ctx = MagicMock()
    ctx.autowarp = True
    ctx.recorder = None
    ctx.status_line.return_value = "Alt 100.0 km | Pe 100.0 km"
    ctx.diagnostic_line.return_value = "DIAG"
    ctx.sc.ut = 10_000.0
    ctx.sc.rails_warp_factor = 0
    ctx.sc.physics_warp_factor = 0
    ctx.sc.maximum_rails_warp_factor = 7
    ctx.vessel.name = "Test Vessel"
    ctx.vessel.control.nodes = []
    ctx.vessel.control.throttle = 0.0
    ctx.vessel.parts.engines = []
    ctx.vessel.parts.docking_ports = []
    ctx.vessel.parts.parachutes = []
    ctx.vessel.parts.all = []
    ctx.vessel.crew = []
    ctx.vessel.crew_count = 0
    ctx.vessel.type.name = "ship"
    return ctx


class TestBodies(unittest.TestCase):
    def test_key_body_specs(self) -> None:
        kerbin = bodies.body_spec("Kerbin")
        duna = bodies.body_spec("duna")
        eve = bodies.body_spec(" EVE ")
        minmus = bodies.body_spec("Minmus")

        assert kerbin is not None and duna is not None and eve is not None and minmus is not None
        self.assertTrue(kerbin.has_atmosphere)
        self.assertEqual(kerbin.atmo_depth_km, 70.0)
        self.assertEqual(kerbin.safe_warp_km, 122.0)
        self.assertEqual(kerbin.chute_deploy_m, 2600.0)
        self.assertEqual(kerbin.reentry_pe_km, 36.0)

        self.assertTrue(duna.has_atmosphere)
        self.assertEqual(duna.atmo_depth_km, 50.0)
        self.assertEqual(duna.safe_warp_km, 102.0)
        self.assertEqual(duna.chute_deploy_m, 1500.0)
        self.assertEqual(duna.reentry_pe_km, 18.0)

        self.assertTrue(eve.has_atmosphere)
        self.assertEqual(eve.atmo_depth_km, 90.0)
        self.assertEqual(eve.safe_warp_km, 182.0)
        self.assertEqual(eve.chute_deploy_m, 3000.0)
        self.assertEqual(eve.reentry_pe_km, 65.0)

        self.assertFalse(minmus.has_atmosphere)
        self.assertEqual(minmus.atmo_depth_km, 0.0)
        self.assertEqual(minmus.safe_warp_km, 31.0)
        self.assertIsNone(minmus.chute_deploy_m)

    def test_safe_warp_altitude_km(self) -> None:
        self.assertEqual(bodies.safe_warp_altitude_km("Kerbin"), 122.0)
        self.assertEqual(bodies.safe_warp_altitude_km("duna"), 102.0)
        self.assertEqual(bodies.safe_warp_altitude_km("minmus"), 31.0)
        self.assertEqual(bodies.safe_warp_altitude_km("UnknownBody", default_km=88.0), 88.0)
        self.assertIsNone(bodies.body_spec(""))


class TestGeo(unittest.TestCase):
    def test_wrap_deg(self) -> None:
        self.assertAlmostEqual(geo.wrap_deg(0.0), 0.0)
        self.assertAlmostEqual(geo.wrap_deg(180.0), -180.0)
        self.assertAlmostEqual(geo.wrap_deg(-180.0), -180.0)
        self.assertAlmostEqual(geo.wrap_deg(270.0), -90.0)
        self.assertAlmostEqual(geo.wrap_deg(-270.0), 90.0)
        self.assertAlmostEqual(geo.wrap_deg(540.0), -180.0)

    def test_great_circle_distance_bearing_and_nav(self) -> None:
        r = 600_000.0
        self.assertAlmostEqual(geo.great_circle_distance_m(0.0, 0.0, 0.0, 0.0, r), 0.0, places=6)
        self.assertAlmostEqual(
            geo.great_circle_distance_m(0.0, 0.0, 0.0, 90.0, r),
            0.5 * math.pi * r,
            places=2,
        )
        self.assertAlmostEqual(
            geo.great_circle_distance_m(0.0, 0.0, 0.0, 180.0, r),
            math.pi * r,
            places=2,
        )
        self.assertAlmostEqual(geo.great_circle_bearing_deg(0.0, 0.0, 10.0, 0.0), 0.0, places=5)
        self.assertAlmostEqual(geo.great_circle_bearing_deg(0.0, 0.0, 0.0, 10.0), 90.0, places=5)
        self.assertAlmostEqual(geo.great_circle_bearing_deg(0.0, 0.0, -10.0, 0.0), 180.0, places=5)
        self.assertAlmostEqual(geo.great_circle_bearing_deg(0.0, 0.0, 0.0, -10.0), 270.0, places=5)

        dist, brg = geo.great_circle_nav(0.0, -74.0, 0.0, -64.0, r)
        self.assertAlmostEqual(dist, math.radians(10.0) * r, places=2)
        self.assertAlmostEqual(brg, 90.0, places=5)


class TestReentry(unittest.TestCase):
    def test_estimate_ballistic_deorbit(self) -> None:
        dv_low_pe, t_low_pe, arc_low_pe = reentry._estimate_ballistic_deorbit(100_000.0, 30_000.0)
        dv_high_pe, t_high_pe, _ = reentry._estimate_ballistic_deorbit(100_000.0, 45_000.0)
        self.assertGreater(dv_low_pe, dv_high_pe)
        self.assertGreater(dv_high_pe, 0.0)
        self.assertGreater(t_low_pe, 200.0)
        self.assertGreater(t_high_pe, t_low_pe)
        self.assertGreater(arc_low_pe, 0.0)

    def test_plan_deorbit_window_daylight_and_fallback(self) -> None:
        dt_s, orbits, hour_ang, ok = reentry._plan_deorbit_window(
            lon_now_deg=-150.0,
            target_lon_deg=-74.0,
            surface_arc_deg=90.0,
            flight_time_s=900.0,
            orbit_period_s=2000.0,
            rotational_period_s=21_549.425,
            sun_lon_now_deg=-74.0,
            daylight=True,
            max_sun_angle_deg=65.0,
            max_wait_orbits=18,
        )
        self.assertTrue(ok)
        self.assertGreaterEqual(dt_s, 120.0)
        self.assertGreaterEqual(orbits, 0)
        self.assertLessEqual(abs(hour_ang), 65.0)

        # Target strictly on night side with max_wait_orbits=0 -> returns daylight_satisfied=False
        _, orbits_fb, _, ok_fb = reentry._plan_deorbit_window(
            lon_now_deg=-150.0,
            target_lon_deg=-74.0,
            surface_arc_deg=90.0,
            flight_time_s=900.0,
            orbit_period_s=2000.0,
            rotational_period_s=21_549.425,
            sun_lon_now_deg=106.0,
            daylight=True,
            max_sun_angle_deg=30.0,
            max_wait_orbits=0,
        )
        self.assertFalse(ok_fb)
        self.assertEqual(orbits_fb, 0)

        # Near-synchronous orbit raises ValueError
        with self.assertRaises(ValueError):
            reentry._plan_deorbit_window(
                lon_now_deg=0.0,
                target_lon_deg=-74.0,
                surface_arc_deg=90.0,
                flight_time_s=900.0,
                orbit_period_s=21_549.0,
                rotational_period_s=21_549.425,
                sun_lon_now_deg=-74.0,
            )

    def test_arm_parachutes_skips_cut_chutes(self) -> None:
        ctx = _make_ctx()
        cut_chute = MagicMock()
        cut_chute.state.name = "cut"
        cut_chute.armed = False
        cut_chute.deployed = False
        cut_chute.part.name = "parachuteSingle"
        cut_chute.part.modules = []

        fresh_chute = MagicMock()
        fresh_chute.state.name = "stowed"
        fresh_chute.armed = False
        fresh_chute.deployed = False
        fresh_chute.part.name = "parachuteRadial"
        fresh_chute.part.modules = []

        def _arm() -> None:
            fresh_chute.armed = True

        fresh_chute.arm.side_effect = _arm
        ctx.vessel.parts.parachutes = [cut_chute, fresh_chute]

        self.assertTrue(reentry._is_chute_cut(cut_chute))
        self.assertFalse(reentry._is_chute_cut(fresh_chute))

        armed = reentry.arm_parachutes(ctx)
        self.assertEqual(armed, 1)
        cut_chute.arm.assert_not_called()
        fresh_chute.arm.assert_called_once()

    def test_arm_parachutes_arms_stock_and_oops_chutes_and_filters_by_part_name(self) -> None:
        ctx = _make_ctx()

        prs_inline = MagicMock(state=SimpleNamespace(name="stowed"), armed=False, deployed=False)
        prs_inline.part = SimpleNamespace(
            name="oops-prs-inline-125",
            title="PRS-I12 'Alize' Inline Parachute (1.25m)",
            modules=[SimpleNamespace(name="ModuleOOPSParachute")],
        )
        prs_inline.arm.side_effect = lambda: setattr(prs_inline, "armed", True)

        prs_radial = MagicMock(state=SimpleNamespace(name="stowed"), armed=False, deployed=False)
        prs_radial.part = SimpleNamespace(
            name="oops-prs-radial-1",
            title="PRS-R1 'Levante' Compact Radial Parachute",
            modules=[SimpleNamespace(name="ModuleOOPSParachute")],
        )
        prs_radial.arm.side_effect = lambda: setattr(prs_radial, "armed", True)

        stock_chute = MagicMock(state=SimpleNamespace(name="stowed"), armed=False, deployed=False)
        stock_chute.part = SimpleNamespace(name="parachuteSingle", title="Mk16", modules=[])
        stock_chute.arm.side_effect = lambda: setattr(stock_chute, "armed", True)

        cut_chute = MagicMock(state=SimpleNamespace(name="cut"), armed=False, deployed=False)
        cut_chute.part = SimpleNamespace(name="oops-prs-radial-1", title="Cut PRS", modules=[])

        ctx.vessel.parts.parachutes = [prs_inline, prs_radial, stock_chute, cut_chute]
        # Filtered arm only touches matching non-cut chutes
        armed_filtered = reentry.arm_parachutes(ctx, part_name="oops-prs-radial-1")
        self.assertEqual(armed_filtered, 1)
        prs_radial.arm.assert_called_once()
        prs_inline.arm.assert_not_called()
        stock_chute.arm.assert_not_called()
        cut_chute.arm.assert_not_called()

        # Unfiltered arm arms remaining stowed chutes and counts already-armed without re-arming
        armed_all = reentry.arm_parachutes(ctx)
        self.assertEqual(armed_all, 3)
        prs_radial.arm.assert_called_once()
        prs_inline.arm.assert_called_once()
        stock_chute.arm.assert_called_once()
        cut_chute.arm.assert_not_called()

    @patch("fsw.reentry.time.sleep", return_value=None)
    @patch("fsw.reentry.execute_next_node")
    @patch("fsw.reentry.warp.warp_to")
    def test_deorbit_to_ksc_preserves_sm_sep_bias_via_aim_lon(
        self,
        _mock_warp: MagicMock,
        mock_exec: MagicMock,
        _mock_sleep: MagicMock,
    ) -> None:
        mock_exec.return_value = Ok(detail="burned")
        ctx = _make_ctx()
        ctx.autowarp = False
        ctx.sc.ut = 50_000.0

        body = MagicMock()
        body.name = "Kerbin"
        body.equatorial_radius = 600_000.0
        body.gravitational_parameter = 3.5316e12
        body.atmosphere_depth = 70_000.0
        body.rotational_period = 21_549.425
        body.orbit.period = 9_203_545.0
        body.reference_frame = "srf"
        body.non_rotating_reference_frame = "non_rot"

        def _lon_at_pos(pos, _rf) -> float:
            return float(pos[0])

        def _lat_at_pos(pos, _rf) -> float:
            return float(pos[1])

        body.longitude_at_position.side_effect = _lon_at_pos
        body.latitude_at_position.side_effect = _lat_at_pos
        body.surface_position.side_effect = lambda lat, lon, _rf: (lon, lat, 0.0)

        sun = MagicMock()
        sun.position.return_value = (-73.8, 0.0, 0.0)
        ctx.sc.bodies = {"Sun": sun}

        orbit = MagicMock()
        orbit.body = body
        orbit.eccentricity = 0.001
        orbit.periapsis_altitude = 120_000.0
        orbit.inclination = math.radians(0.2)
        orbit.period = 2040.0
        orbit.semi_major_axis = 720_000.0
        orbit.position_at.return_value = (-170.0, 0.0, 0.0)
        orbit.velocity_at.return_value = (0.0, 2215.0, 0.0)

        v = ctx.vessel
        v.orbit = orbit
        v.flight.return_value.longitude = -165.0
        v.flight.return_value.mean_altitude = 120_000.0

        created_node = MagicMock()
        created_node.orbit.periapsis_altitude = 36_000.0
        v.control.add_node.return_value = created_node

        # Configure Trajectories to report impact right on aim_lon (-73.8 + 9.0 = -64.8)
        tr = MagicMock()
        tr.available = True
        tr.impact_position.return_value = (-64.8, -0.05, 0.0)
        patch_obj = MagicMock()
        patch_obj.body.name = "Kerbin"
        patch_obj.end_ut = 51_500.0
        tr.impact_patch.return_value = patch_obj
        ctx.conn.trajectories = tr

        with patch("fsw.reentry._retrograde_dv_for_pe", return_value=85.0):
            res = reentry.deorbit_to_ksc(
                ctx,
                pe_km=36.0,
                target_lat=-0.05,
                target_lon=-73.8,
                sm_sep_bias_deg=9.0,
                autowarp=False,
                wait_comms=False,
            )

        self.assertIsInstance(res, Ok)
        # Verify Trajectories target was set to aim_lon = target_lon + sm_sep_bias_deg (-64.8)
        body.surface_position.assert_called_once_with(-0.05, -64.8, "srf")
        # Distance from aimpoint should be ~0.0 km since impact was at (-0.05, -64.8)
        self.assertIn("0.0 km", res.detail)

    @patch("fsw.reentry.time.sleep", return_value=None)
    @patch("fsw.reentry.execute_next_node")
    @patch("fsw.reentry.warp.warp_to")
    def test_deorbit_to_ksc_capsule_defaults_and_post_solve_daylight_recheck(
        self,
        _mock_warp: MagicMock,
        mock_exec: MagicMock,
        _mock_sleep: MagicMock,
    ) -> None:
        mock_exec.return_value = Ok(detail="burned")
        ctx = _make_ctx()
        ctx.autowarp = False
        ctx.sc.ut = 50_000.0

        body = MagicMock()
        body.name = "Kerbin"
        body.equatorial_radius = 600_000.0
        body.gravitational_parameter = 3.5316e12
        body.atmosphere_depth = 70_000.0
        body.rotational_period = 21_549.425
        body.orbit.period = 9_203_545.0
        body.reference_frame = "srf"
        body.non_rotating_reference_frame = "non_rot"
        body.longitude_at_position.side_effect = lambda pos, _rf: float(pos[0])
        body.latitude_at_position.side_effect = lambda pos, _rf: float(pos[1])
        body.surface_position.side_effect = lambda lat, lon, _rf: (lon, lat, 0.0)

        sun = MagicMock()
        # Start sun at -66.0 (noon at default capsule target_lon=-66.0)
        sun.position.return_value = (-66.0, 0.0, 0.0)
        ctx.sc.bodies = {"Sun": sun}

        orbit = MagicMock()
        orbit.body = body
        orbit.eccentricity = 0.001
        orbit.periapsis_altitude = 120_000.0
        orbit.inclination = math.radians(0.1)
        orbit.period = 2040.0
        orbit.semi_major_axis = 720_000.0
        orbit.position_at.return_value = (-170.0, 0.0, 0.0)
        orbit.velocity_at.return_value = (0.0, 2215.0, 0.0)

        ctx.vessel.orbit = orbit
        ctx.vessel.flight.return_value.longitude = -165.0
        ctx.vessel.flight.return_value.mean_altitude = 120_000.0

        created_node = MagicMock()
        created_node.orbit.periapsis_altitude = 24_000.0
        ctx.vessel.control.add_node.return_value = created_node

        dp = SimpleNamespace(
            entry=SimpleNamespace(mode=None, angle=None),
            high_altitude=SimpleNamespace(mode=None, angle=None),
            low_altitude=SimpleNamespace(mode=None, angle=None),
            final_approach=SimpleNamespace(mode=None, angle=None),
        )
        tr = MagicMock()
        tr.available = True
        tr.descent_profile = dp
        tr.DescentProfileMode.angle_of_attack = "aoa_enum"
        tr.impact_position.return_value = (-66.0, -0.05, 0.0)
        patch_obj = MagicMock()
        patch_obj.body.name = "Kerbin"
        patch_obj.end_ut = 51_500.0
        tr.impact_patch.return_value = patch_obj
        ctx.conn.trajectories = tr

        pe_radii_seen: list[float] = []

        def _rec_dv(_r, _v, target_pe_r, _mu):
            pe_radii_seen.append(target_pe_r)
            return 95.0

        with patch("fsw.reentry._retrograde_dv_for_pe", side_effect=_rec_dv):
            res = reentry.deorbit_to_ksc(ctx, autowarp=False, wait_comms=False)

        self.assertIsInstance(res, Ok)
        # Capsule defaults: Pe 24 km (624 km radius), target_lon -66.0, bias 0.0
        self.assertTrue(pe_radii_seen)
        self.assertAlmostEqual(pe_radii_seen[0], 624_000.0, places=1)
        body.surface_position.assert_called_once_with(-0.05, -66.0, "srf")

        # Post-solve daylight re-check: if Trajectories solves an impact UT landing in twilight/night (> 65 deg),
        # deorbit_to_ksc shifts by ±1 synodic orbit and re-solves once.
        ctx2 = _make_ctx()
        ctx2.autowarp = False
        ctx2.sc.ut = 50_000.0
        ctx2.sc.bodies = {"Sun": sun}
        # Place sun 70 deg east of -70.0 (at 0.0) so after ~4500 s sun moves westward to ~-75 deg (daylight),
        # whereas at initial imp_ut=50_600 s sun is at -10 deg (| -70 - (-10) | = 60... wait: use +5 deg so
        # initial imp_ut has sun at -5 -> | -70 - (-5) | = 65 -> make sun at +20 -> initial angle = 80 > 65 deg,
        # and +1 synodic orbit (~2253 s -> sun moves -37.5 deg) brings angle down to ~42.5 deg <= 65 deg!).
        sun_shift = MagicMock()
        # At ut_burn=50_200, imp_ut=50_800 (+800 s -> sun moves -13.3 deg from +15 to +1.7 deg -> angle 71.7 > 65 deg).
        # Shifting +1 synodic orbit (~2253 s -> sun moves -37.5 deg to -35.8 deg) lowers angle to 34.2 deg <= 65 deg!
        sun_shift.position.return_value = (15.0, 0.0, 0.0)
        ctx2.sc.bodies = {"Sun": sun_shift}
        ctx2.vessel.orbit = orbit
        ctx2.vessel.flight.return_value.longitude = -165.0
        ctx2.vessel.flight.return_value.mean_altitude = 120_000.0

        node2 = MagicMock()
        node2.ut = 50_200.0
        node2.orbit.periapsis_altitude = 24_000.0
        ctx2.vessel.control.add_node.return_value = node2

        tr2 = MagicMock()
        tr2.available = True
        tr2.descent_profile = dp
        tr2.DescentProfileMode.angle_of_attack = "aoa_enum"
        tr2.impact_position.return_value = (-66.0, -0.05, 0.0)

        def _dynamic_patch():
            p = MagicMock()
            p.body.name = "Kerbin"
            p.end_ut = float(node2.ut) + 600.0
            return p

        tr2.impact_patch.side_effect = _dynamic_patch
        ctx2.conn.trajectories = tr2

        initial_node_uts: list[float] = []

        def _make_node(ut_val, **_kw):
            initial_node_uts.append(float(ut_val))
            node2.ut = float(ut_val)
            return node2

        ctx2.vessel.control.add_node.side_effect = _make_node

        with (
            patch("fsw.reentry._retrograde_dv_for_pe", return_value=95.0),
            patch("fsw.reentry._plan_deorbit_window", return_value=(200.0, 0, 10.0, True)),
            patch("fsw.reentry._surface_lon_at_ut", side_effect=lambda *_a: reentry._wrap_deg(-66.0 - reentry._estimate_ballistic_deorbit(120_000.0, 24_000.0)[2])),
        ):
            res2 = reentry.deorbit_to_ksc(ctx2, max_sun_angle_deg=65.0, autowarp=False, wait_comms=False)

        self.assertIsInstance(res2, Ok)
        self.assertEqual(len(initial_node_uts), 1)
        # Post-solve daylight re-check must have shifted node2.ut by +1 synodic orbit (~2253 s)
        self.assertGreater(node2.ut - initial_node_uts[0], 2000.0)

    @patch("fsw.reentry.time.sleep", return_value=None)
    @patch("fsw.reentry.execute_next_node")
    @patch("fsw.reentry.warp.warp_to")
    def test_deorbit_to_ksc_trim_polls_past_stale_trajectories_cache(
        self,
        _mock_warp: MagicMock,
        mock_exec: MagicMock,
        _mock_sleep: MagicMock,
    ) -> None:
        mock_exec.return_value = Ok(detail="burned")
        ctx = _make_ctx()
        ctx.autowarp = False
        ctx.sc.ut = 50_000.0

        body = MagicMock()
        body.name = "Kerbin"
        body.equatorial_radius = 600_000.0
        body.gravitational_parameter = 3.5316e12
        body.atmosphere_depth = 70_000.0
        body.rotational_period = 21_549.425
        body.orbit.period = 9_203_545.0
        body.reference_frame = "srf"
        body.non_rotating_reference_frame = "non_rot"
        body.longitude_at_position.side_effect = lambda pos, _rf: float(pos[0])
        body.latitude_at_position.side_effect = lambda pos, _rf: float(pos[1])
        body.surface_position.side_effect = lambda lat, lon, _rf: (lon, lat, 0.0)

        sun = MagicMock()
        sun.position.return_value = (-66.0, 0.0, 0.0)
        ctx.sc.bodies = {"Sun": sun}

        orbit = MagicMock()
        orbit.body = body
        orbit.eccentricity = 0.001
        orbit.periapsis_altitude = 120_000.0
        orbit.inclination = math.radians(0.1)
        orbit.period = 2040.0
        orbit.semi_major_axis = 720_000.0
        orbit.position_at.return_value = (-170.0, 0.0, 0.0)
        orbit.velocity_at.return_value = (0.0, 2215.0, 0.0)

        ctx.vessel.orbit = orbit
        ctx.vessel.flight.return_value.longitude = -165.0
        ctx.vessel.flight.return_value.mean_altitude = 115_000.0

        trim_node = MagicMock()
        trim_node.orbit.periapsis_altitude = 24_000.0
        trim_node.time_to = 50.0
        main_node = MagicMock()
        main_node.orbit.periapsis_altitude = 24_000.0
        ctx.vessel.control.add_node.side_effect = [main_node, trim_node]

        # Sequence of Trajectories impact_position calls:
        # 1: pre-burn converged at -66.0
        # 2: post-burn initial impact is +4.0 deg east (-62.0) -> triggers trim
        # 3: FIRST trim poll returns stale -62.0 (old cached impact!)
        # 4: SECOND trim poll returns refreshed -65.9 (within 0.5 deg -> converged!)
        # 5: post-trim verification returns -66.0
        tr = MagicMock()
        tr.available = True
        tr.impact_position.side_effect = [
            (-66.0, -0.05, 0.0),
            (-62.0, -0.05, 0.0),
            (-62.0, -0.05, 0.0),
            (-65.9, -0.05, 0.0),
            (-66.0, -0.05, 0.0),
        ]
        patch_obj = MagicMock()
        patch_obj.body.name = "Kerbin"
        patch_obj.end_ut = 51_500.0
        tr.impact_patch.return_value = patch_obj
        ctx.conn.trajectories = tr

        with patch("fsw.reentry._retrograde_dv_for_pe", return_value=95.0):
            res = reentry.deorbit_to_ksc(ctx, autowarp=False, wait_comms=False)

        self.assertIsInstance(res, Ok)
        # Main burn + trim burn both executed (did not bail out on stale first poll)
        self.assertEqual(mock_exec.call_count, 2)

    @patch("fsw.reentry.play_jingle", return_value=None)
    @patch("fsw.reentry.time.sleep", return_value=None)
    def test_body_aware_warp_thresholds_duna_kerbin_eve(
        self,
        _mock_sleep: MagicMock,
        _mock_jingle: MagicMock,
    ) -> None:
        # Stock / ModuleOOPSParachute deploy_altitude reads directly, with body-aware fallback on RPC error
        prs_chute = SimpleNamespace(deploy_altitude=1200.0)
        self.assertEqual(reentry._deploy_altitude_m(prs_chute, body_name="Duna"), 1200.0)
        bad_chute = MagicMock()
        type(bad_chute).deploy_altitude = property(lambda _self: (_ for _ in ()).throw(RuntimeError("rpc")))
        self.assertEqual(reentry._deploy_altitude_m(bad_chute, body_name="Duna"), 1500.0)
        self.assertEqual(reentry._deploy_altitude_m(bad_chute, body_name="Kerbin"), 2600.0)
        self.assertEqual(reentry._deploy_altitude_m(bad_chute, body_name="Eve"), 3000.0)

        cases = [
            # (body_name, atmo_m, samples[(alt_m, spd_ms, sit)], expected_warp_calls)
            ("Duna", 50_000.0, [(55_000.0, 900.0, "sub_orbital"), (40_000.0, 800.0, "flying"), (0.0, 0.0, "landed")], [(2, 0), (0, 3)]),
            ("Kerbin", 70_000.0, [(75_000.0, 2100.0, "sub_orbital"), (55_000.0, 1800.0, "flying"), (0.0, 0.0, "splashed")], [(2, 0), (0, 3)]),
            # Eve (5 atm dense atmo): physics=3 allowed above 0.85 * 90 km (76.5 km), drops to 1x below 76.5 km!
            ("Eve", 90_000.0, [(95_000.0, 3200.0, "sub_orbital"), (82_000.0, 3100.0, "flying"), (70_000.0, 2500.0, "flying"), (0.0, 0.0, "landed")], [(2, 0), (0, 3)]),
        ]
        for body_name, atmo_m, samples, expected_warps in cases:
            with self.subTest(body=body_name):
                ctx = _make_ctx()
                ctx.vessel.orbit.body.name = body_name
                ctx.vessel.orbit.body.has_atmosphere = True
                ctx.vessel.orbit.body.atmosphere_depth = atmo_m
                ctx.vessel.orbit.body.reference_frame = "srf"
                ctx.sc.ParachuteState.semi_deployed = "semi_deployed"
                ctx.sc.ParachuteState.deployed = "deployed"

                idx = {"i": 0}
                hold_calls: list[tuple[int, int]] = []

                def _fake_hold(_ctx, rails: int = 0, physics: int = 0) -> None:
                    hold_calls.append((rails, physics))

                def _get_flight(_rf=None):
                    alt_m, spd, _ = samples[min(idx["i"], len(samples) - 1)]
                    return SimpleNamespace(
                        mean_altitude=alt_m,
                        surface_altitude=alt_m,
                        speed=spd,
                        vertical_speed=-20.0 if alt_m > 0 else 0.0,
                    )

                class _SitProp:
                    @property
                    def name(self) -> str:
                        cur = samples[min(idx["i"], len(samples) - 1)][2]
                        return cur

                ctx.vessel.situation = _SitProp()
                ctx.vessel.flight.side_effect = _get_flight

                def _advance_sleep(_dt: float) -> None:
                    idx["i"] += 1

                with (
                    patch("fsw.reentry.warp.hold", side_effect=_fake_hold),
                    patch("fsw.reentry.warp.stop"),
                    patch("fsw.reentry.time.sleep", side_effect=_advance_sleep),
                ):
                    reentry.reenter_and_land(ctx, arm_chutes_alt_km=15.0)

                self.assertEqual(hold_calls, expected_warps)

    @patch("fsw.reentry.play_jingle", return_value=None)
    def test_reenter_and_land_drops_to_1x_on_skin_temp_over_900k_and_dense_eve_atmo(
        self,
        _mock_jingle: MagicMock,
    ) -> None:
        # Eve (atmo=90 km, 5 atm):
        # 0: 82 km (> 76.5 km), skin 600 K -> physics 4x (3)
        # 1: 80 km (> 76.5 km), skin 950 K (> 900 K) -> MUST drop to 1x!
        # 2: 70 km (< 76.5 km = 0.85 * 90 km), skin 500 K -> MUST hold 1x in dense 5 atm!
        # 3: 45 km, spd 1800 m/s, skin 1600 K -> MUST hold 1x (never 2x)!
        # 4: landed
        rows = [
            (82_000.0, 3100.0, 600.0, "flying"),
            (80_000.0, 3050.0, 950.0, "flying"),
            (70_000.0, 2700.0, 500.0, "flying"),
            (45_000.0, 1800.0, 1600.0, "flying"),
            (0.0, 0.0, 300.0, "landed"),
        ]
        ctx = _make_ctx()
        ctx.vessel.orbit.body.name = "Eve"
        ctx.vessel.orbit.body.has_atmosphere = True
        ctx.vessel.orbit.body.atmosphere_depth = 90_000.0
        ctx.vessel.orbit.body.reference_frame = "srf"
        ctx.sc.ParachuteState.semi_deployed = "semi_deployed"
        ctx.sc.ParachuteState.deployed = "deployed"
        skin_part = SimpleNamespace(name="HeatShield1", skin_temperature=600.0)
        ctx.vessel.parts.all = [skin_part]

        idx = {"i": 0}
        cur_w = {"v": (0, 0)}
        hist: list[tuple[int, int]] = []

        class _Sit:
            @property
            def name(self) -> str:
                return rows[min(idx["i"], len(rows) - 1)][3]

        ctx.vessel.situation = _Sit()

        def _fl(_rf=None):
            alt_m, spd, skin, _s = rows[min(idx["i"], len(rows) - 1)]
            skin_part.skin_temperature = skin
            return SimpleNamespace(
                mean_altitude=alt_m,
                surface_altitude=alt_m,
                speed=spd,
                vertical_speed=-120.0 if alt_m > 0 else 0.0,
            )

        ctx.vessel.flight.side_effect = _fl

        def _hold(_ctx, rails: int = 0, physics: int = 0) -> None:
            cur_w["v"] = (rails, physics)

        def _stop(_ctx) -> None:
            cur_w["v"] = (0, 0)

        def _sleep(_dt: float) -> None:
            hist.append(cur_w["v"])
            idx["i"] += 1

        with (
            patch("fsw.reentry.warp.hold", side_effect=_hold),
            patch("fsw.reentry.warp.stop", side_effect=_stop),
            patch("fsw.reentry.time.sleep", side_effect=_sleep),
        ):
            reentry.reenter_and_land(ctx, arm_chutes_alt_km=15.0)

        self.assertEqual(hist, [(0, 3), (0, 0), (0, 0), (0, 0)])

    @patch("fsw.reentry.play_jingle", return_value=None)
    def test_reenter_and_land_deploy_legs_triggers_alr50_under_chutes_only(
        self,
        _mock_jingle: MagicMock,
    ) -> None:
        # Step sequence: hypersonic (40 km, 1800 m/s) -> chute arm (5 km, 400 m/s)
        # -> drogue full deploy (2000 m, 38 m/s) -> touchdown (0 m, 0 m/s).
        samples = [
            (40_000.0, 1800.0, "flying", "stowed"),
            (5_000.0, 400.0, "flying", "stowed"),
            (2_000.0, 38.0, "flying", "deployed"),
            (0.0, 0.0, "landed", "cut"),
        ]
        ctx = _make_ctx()
        ctx.vessel.orbit.body.name = "Kerbin"
        ctx.vessel.orbit.body.has_atmosphere = True
        ctx.vessel.orbit.body.atmosphere_depth = 70_000.0
        ctx.vessel.orbit.body.reference_frame = "srf"
        ctx.vessel.control.gear = True
        ctx.vessel.control.rcs = True
        ctx.sc.ParachuteState.semi_deployed = "semi_deployed"
        ctx.sc.ParachuteState.deployed = "deployed"

        idx = {"i": 0}
        deploy_triggered_at: list[int] = []

        ev_deploy = MagicMock(gui_name="Deploy Legs", active=True)
        ev_retract = MagicMock(gui_name="Retract Legs", active=False)

        def _do_deploy() -> None:
            deploy_triggered_at.append(idx["i"])
            ev_deploy.active = False
            ev_retract.active = True

        ev_deploy.trigger.side_effect = _do_deploy
        alr_part = SimpleNamespace(
            name="oops-alr-500",
            modules=[SimpleNamespace(name="ModuleAnimateGeneric", event_list=[ev_deploy, ev_retract])],
        )
        ctx.vessel.parts.all = [alr_part]
        ctx.vessel.parts.legs = []

        chute = MagicMock(armed=False, deployed=False, deploy_altitude=2500.0)
        chute.part = SimpleNamespace(name="oops-prs-radial-2")
        chute.arm.side_effect = lambda: setattr(chute, "armed", True)

        class _StateProp:
            @property
            def name(self) -> str:
                return samples[min(idx["i"], len(samples) - 1)][3]

            def __eq__(self, other: object) -> bool:
                return self.name == other

        chute.state = _StateProp()
        ctx.vessel.parts.parachutes = [chute]

        class _SitProp:
            @property
            def name(self) -> str:
                return samples[min(idx["i"], len(samples) - 1)][2]

        ctx.vessel.situation = _SitProp()
        ctx.vessel.flight.side_effect = lambda _rf=None: SimpleNamespace(
            mean_altitude=samples[min(idx["i"], len(samples) - 1)][0],
            surface_altitude=samples[min(idx["i"], len(samples) - 1)][0],
            speed=samples[min(idx["i"], len(samples) - 1)][1],
            vertical_speed=-samples[min(idx["i"], len(samples) - 1)][1],
        )

        # Fake monotonic clock stepping by 5s per loop tick so cooldown gates don't block.
        clock = {"t": 100.0}

        def _advance_sleep(_dt: float) -> None:
            idx["i"] += 1
            clock["t"] += 5.0

        with (
            patch("fsw.reentry.warp.hold"),
            patch("fsw.reentry.warp.stop"),
            patch("fsw.reentry.time.sleep", side_effect=_advance_sleep),
            patch("fsw.reentry.time.monotonic", side_effect=lambda: clock["t"]),
        ):
            reentry.reenter_and_land(ctx, arm_chutes_alt_km=15.0, deploy_legs=True)

        chute.arm.assert_called_once()
        self.assertFalse(ctx.vessel.control.rcs)
        # Deployed strictly at sample index 2 (2000 m radar, 38 m/s under deployed chutes), never earlier!
        self.assertEqual(deploy_triggered_at, [2])
        # ALR-50 must deploy via ModuleAnimateGeneric PAW event without toggling Gear.
        self.assertTrue(ctx.vessel.control.gear)

        # With deploy_legs=False (default), legs are never touched.
        idx["i"] = 0
        clock["t"] = 100.0
        deploy_triggered_at.clear()
        ev_deploy.active = True
        ev_retract.active = False
        chute.armed = False
        chute.arm.reset_mock()
        with (
            patch("fsw.reentry.warp.hold"),
            patch("fsw.reentry.warp.stop"),
            patch("fsw.reentry.time.sleep", side_effect=_advance_sleep),
            patch("fsw.reentry.time.monotonic", side_effect=lambda: clock["t"]),
        ):
            reentry.reenter_and_land(ctx, arm_chutes_alt_km=15.0, deploy_legs=False)
        self.assertEqual(deploy_triggered_at, [])

    @patch("fsw.reentry.time.sleep", return_value=None)
    @patch("fsw.reentry.execute_next_node")
    @patch("fsw.reentry.warp.warp_to")
    def test_deorbit_to_ksc_tightened_025_deg_exo_atmo_trim_threshold(
        self,
        _mock_warp: MagicMock,
        mock_exec: MagicMock,
        _mock_sleep: MagicMock,
    ) -> None:
        mock_exec.return_value = Ok(detail="burned")

        def _run_with_post_err(post_err_deg: float) -> int:
            mock_exec.reset_mock()
            ctx = _make_ctx()
            ctx.autowarp = False
            ctx.sc.ut = 50_000.0

            body = MagicMock()
            body.name = "Kerbin"
            body.equatorial_radius = 600_000.0
            body.gravitational_parameter = 3.5316e12
            body.atmosphere_depth = 70_000.0
            body.rotational_period = 21_549.425
            body.orbit.period = 9_203_545.0
            body.reference_frame = "srf"
            body.non_rotating_reference_frame = "non_rot"
            body.longitude_at_position.side_effect = lambda pos, _rf: float(pos[0])
            body.latitude_at_position.side_effect = lambda pos, _rf: float(pos[1])
            body.surface_position.side_effect = lambda lat, lon, _rf: (lon, lat, 0.0)

            sun = MagicMock()
            sun.position.return_value = (-74.6, 0.0, 0.0)
            ctx.sc.bodies = {"Sun": sun}

            orbit = MagicMock()
            orbit.body = body
            orbit.eccentricity = 0.001
            orbit.periapsis_altitude = 150_000.0
            orbit.inclination = math.radians(0.05)
            orbit.period = 2160.0
            orbit.semi_major_axis = 750_000.0
            orbit.position_at.return_value = (-170.0, 0.0, 0.0)
            orbit.velocity_at.return_value = (0.0, 2170.0, 0.0)

            ctx.vessel.orbit = orbit
            ctx.vessel.flight.return_value.longitude = 135.0
            ctx.vessel.flight.return_value.mean_altitude = 149_000.0

            main_node = MagicMock()
            main_node.ut = 50_200.0
            main_node.orbit.periapsis_altitude = 35_000.0
            trim_node = MagicMock()
            trim_node.ut = 50_250.0
            trim_node.orbit.periapsis_altitude = 35_000.0
            trim_node.time_to = 50.0
            created_nodes = [main_node, trim_node]
            node_idx = {"k": 0}

            def _add_node(ut_val, **_kw):
                n = created_nodes[min(node_idx["k"], len(created_nodes) - 1)]
                node_idx["k"] += 1
                n.ut = float(ut_val)
                return n

            ctx.vessel.control.add_node.side_effect = _add_node

            tr = MagicMock()
            tr.available = True
            tr.impact_position.side_effect = [
                (-74.6, -0.05, 0.0),
                (-74.6 + post_err_deg, -0.05, 0.0),
                (-74.62, -0.05, 0.0),
                (-74.60, -0.05, 0.0),
            ]

            def _dyn_patch():
                p = MagicMock()
                p.body.name = "Kerbin"
                p.end_ut = max(float(main_node.ut), float(ctx.sc.ut)) + 1200.0
                return p

            tr.impact_patch.side_effect = _dyn_patch
            ctx.conn.trajectories = tr

            def _do_exec(_ctx, **_kw):
                ctx.sc.ut = float(main_node.ut)
                return Ok(detail="burned")

            mock_exec.side_effect = _do_exec
            with patch("fsw.reentry._retrograde_dv_for_pe", return_value=92.0):
                res = reentry.deorbit_to_ksc(
                    ctx, pe_km=35.0, target_lon=-74.6, autowarp=False, wait_comms=False
                )
            self.assertIsInstance(res, Ok)
            return mock_exec.call_count

        # Kronos 2 F6 +0.43 deg error (> 0.25 deg) triggers exo-atmo trim burn.
        self.assertEqual(_run_with_post_err(0.43), 2)
        # +0.20 deg error (<= 0.25 deg) skips trim burn.
        self.assertEqual(_run_with_post_err(0.20), 1)

    def test_deorbit_to_ksc_stows_after_daylight_warp_and_before_trajectories_plan(self) -> None:
        def _make_deorbit_ctx(*, crew_count: int, antennas: list[SimpleNamespace]) -> tuple[MagicMock, SimpleNamespace, SimpleNamespace, SimpleNamespace]:
            ctx = _make_ctx()
            ctx.autowarp = True
            ctx.sc.ut = 50_000.0

            body = MagicMock()
            body.name = "Kerbin"
            body.equatorial_radius = 600_000.0
            body.gravitational_parameter = 3.5316e12
            body.atmosphere_depth = 70_000.0
            body.rotational_period = 21_549.425
            body.orbit.period = 9_203_545.0
            body.reference_frame = "srf"
            body.non_rotating_reference_frame = "non_rot"
            body.longitude_at_position.side_effect = lambda pos, _rf: float(pos[0])
            body.latitude_at_position.side_effect = lambda pos, _rf: float(pos[1])
            body.surface_position.side_effect = lambda lat, lon, _rf: (lon, lat, 0.0)

            # Sun on opposite side so daylight=True forces a multi-orbit warp before planning.
            sun = MagicMock()
            sun.position.return_value = (105.0, 0.0, 0.0)
            ctx.sc.bodies = {"Sun": sun}

            orbit = MagicMock()
            orbit.body = body
            orbit.eccentricity = 0.001
            orbit.periapsis_altitude = 150_000.0
            orbit.inclination = math.radians(0.1)
            orbit.period = 2160.0
            orbit.semi_major_axis = 750_000.0
            orbit.position_at.return_value = (150.0, 0.0, 0.0)
            orbit.velocity_at.return_value = (0.0, 2170.0, 0.0)

            panel = SimpleNamespace(deployable=True, deployed=True)
            bay = SimpleNamespace(open=True)
            v = ctx.vessel
            v.orbit = orbit
            v.crew_count = crew_count
            v.control.state = SimpleNamespace(name="full")
            v.flight.return_value.longitude = -170.0
            v.flight.return_value.mean_altitude = 150_000.0
            v.parts.solar_panels = [panel]
            v.parts.antennas = list(antennas)
            v.parts.cargo_bays = [bay]

            created_node = MagicMock()
            created_node.ut = 55_000.0
            created_node.orbit.periapsis_altitude = 35_000.0
            v.control.add_node.return_value = created_node

            tr = MagicMock()
            tr.available = True
            tr.impact_position.return_value = (-74.6, -0.05, 0.0)
            patch_obj = MagicMock()
            patch_obj.body.name = "Kerbin"
            patch_obj.end_ut = 56_500.0
            tr.impact_patch.return_value = patch_obj
            ctx.conn.trajectories = tr
            return ctx, panel, bay, tr

        # 1. Uncrewed booster with fixed omni SurfAntenna + deployable commDish:
        #    daylight warp runs while deployed -> stow retracts panels/commDish/bay -> settle -> Trajectories plan.
        fixed_omni = SimpleNamespace(
            deployable=False, deployed=True, can_transmit=True, power=250_000.0, state=SimpleNamespace(name="deployed")
        )
        dish = SimpleNamespace(
            deployable=True, deployed=True, can_transmit=True, power=100_000_000_000.0, state=SimpleNamespace(name="deployed")
        )
        ctx1, panel1, bay1, tr1 = _make_deorbit_ctx(crew_count=0, antennas=[fixed_omni, dish])
        events: list[str] = []

        def _rec_warp(_ctx, target_ut: float, lead_s: float = 0.0, **_kw) -> None:
            # Panels and dish MUST remain deployed during the multi-orbit daylight wait.
            self.assertTrue(panel1.deployed)
            self.assertTrue(dish.deployed)
            events.append("warp")
            ctx1.sc.ut = target_ut - lead_s
            tr1.impact_patch.return_value.end_ut = target_ut + 1500.0

        orig_stow = reentry.stow_solar_and_antennas

        def _rec_stow(*args, **kwargs):
            out = orig_stow(*args, **kwargs)
            events.append(f"stow:ant={kwargs.get('retract_antennas')}")
            return out

        def _rec_sleep(dt: float) -> None:
            if events and events[-1].startswith("stow:") and "sleep_after_stow" not in events:
                events.append(f"sleep_after_stow:{dt:.2f}")

        def _rec_traj_update() -> None:
            events.append("traj_update")

        tr1.update_trajectory.side_effect = _rec_traj_update

        with (
            patch("fsw.reentry.warp.warp_to", side_effect=_rec_warp),
            patch("fsw.reentry.stow_solar_and_antennas", side_effect=_rec_stow),
            patch("fsw.reentry.time.sleep", side_effect=_rec_sleep),
            patch("fsw.reentry.execute_next_node", return_value=Ok("burned")),
            patch("fsw.reentry._retrograde_dv_for_pe", return_value=90.0),
        ):
            res1 = reentry.deorbit_to_ksc(ctx1, pe_km=35.0, target_lon=-74.6, daylight=True, autowarp=True, wait_comms=False)

        self.assertIsInstance(res1, Ok)
        self.assertFalse(panel1.deployed)
        self.assertFalse(bay1.open)
        self.assertFalse(dish.deployed)
        self.assertTrue(fixed_omni.deployed)
        self.assertEqual(events[:4], ["warp", "stow:ant=True", "sleep_after_stow:0.75", "traj_update"])

        # 2. Uncrewed vessel with ONLY probe-core internal 5k antenna + deployable commDish (NO fixed omni):
        #    retracts solar panels & closes bay, but MUST keep commDish extended so CommNet stays alive for the burn!
        internal_core = SimpleNamespace(
            deployable=False, deployed=True, can_transmit=False, power=5_000.0, state=SimpleNamespace(name="deployed")
        )
        sole_dish = SimpleNamespace(
            deployable=True, deployed=True, can_transmit=True, power=500_000.0, state=SimpleNamespace(name="deployed")
        )
        ctx2, panel2, bay2, _ = _make_deorbit_ctx(crew_count=0, antennas=[internal_core, sole_dish])
        with (
            patch("fsw.reentry.warp.warp_to"),
            patch("fsw.reentry.time.sleep", return_value=None),
            patch("fsw.reentry.execute_next_node", return_value=Ok("burned")),
            patch("fsw.reentry._retrograde_dv_for_pe", return_value=90.0),
        ):
            res2 = reentry.deorbit_to_ksc(ctx2, pe_km=35.0, target_lon=-74.6, daylight=False, autowarp=False, wait_comms=False)

        self.assertIsInstance(res2, Ok)
        self.assertFalse(panel2.deployed)
        self.assertFalse(bay2.open)
        self.assertTrue(sole_dish.deployed)

        # 3. Crewed vessel with full pilot control retracts deployable antenna safely even without fixed omni.
        crew_dish = SimpleNamespace(deployable=True, deployed=True, can_transmit=True, power=500_000.0)
        ctx3, panel3, bay3, _ = _make_deorbit_ctx(crew_count=3, antennas=[crew_dish])
        with (
            patch("fsw.reentry.warp.warp_to"),
            patch("fsw.reentry.time.sleep", return_value=None),
            patch("fsw.reentry.execute_next_node", return_value=Ok("burned")),
            patch("fsw.reentry._retrograde_dv_for_pe", return_value=90.0),
        ):
            res3 = reentry.deorbit_to_ksc(ctx3, pe_km=24.0, target_lon=-66.0, daylight=False, autowarp=False, wait_comms=False)

        self.assertIsInstance(res3, Ok)
        self.assertFalse(panel3.deployed)
        self.assertFalse(bay3.open)
        self.assertFalse(crew_dish.deployed)

        # 4. Spaceplane profile leaves pre-deorbit stow untouched (owned by Helios2.prepare_for_reentry).
        sp_dish = SimpleNamespace(deployable=True, deployed=True, can_transmit=True, power=500_000.0)
        ctx4, panel4, bay4, _ = _make_deorbit_ctx(crew_count=0, antennas=[fixed_omni, sp_dish])
        with (
            patch("fsw.reentry.warp.warp_to"),
            patch("fsw.reentry.stow_solar_and_antennas") as m_stow_sp,
            patch("fsw.reentry.time.sleep", return_value=None),
            patch("fsw.reentry.execute_next_node", return_value=Ok("burned")),
            patch("fsw.reentry._retrograde_dv_for_pe", return_value=75.0),
        ):
            res4 = reentry.deorbit_to_ksc(ctx4, profile="spaceplane", daylight=False, autowarp=False, wait_comms=False)

        self.assertIsInstance(res4, Ok)
        m_stow_sp.assert_not_called()
        self.assertTrue(panel4.deployed)
        self.assertTrue(bay4.open)
        self.assertTrue(sp_dish.deployed)

    @patch("fsw.reentry.play_jingle", return_value=None)
    def test_reenter_and_land_closed_loop_guidance_airbrakes_trim_and_late_chutes(
        self,
        _mock_jingle: MagicMock,
    ) -> None:
        # Step sequence for Kronos 2 S2 booster:
        # 0: 50 km aero guided (Mach 6.0, skin 700 K, err +1.0 deg E) -> SmartASS +pitch, brakes stowed, warp 2x (physics=1)
        # 1: 16 km subsonic/transonic aero (Mach 1.5, skin 600 K, err +0.8 deg E) -> airbrake1 deployed!
        # 2: 11 km propulsive trim window (Mach 1.1, skin 450 K, err +0.5 deg E) -> engines activated, throttle > 0, warp 1x
        # 3: 9.8 km propulsive trim continues -> burns remaining dV cap (50 m/s)
        # 4: 8.5 km trim dV cap reached -> throttle 0, engines shut down strictly before chutes!
        # 5: 5.5 km high-speed (270 m/s > 250 m/s) -> chutes NOT armed yet
        # 6: 4.8 km (< 5.0 km, 235 m/s < 250 m/s) -> chutes armed late & airbrakes stowed!
        # 7: 0 km landed
        samples = [
            (50_000.0, 1900.0, 6.0, 700.0, -73.6, "flying", "stowed"),
            (16_000.0, 470.0, 1.5, 600.0, -73.8, "flying", "stowed"),
            (11_000.0, 350.0, 1.1, 450.0, -74.1, "flying", "stowed"),
            (9_800.0, 310.0, 0.98, 430.0, -74.35, "flying", "stowed"),
            (8_500.0, 290.0, 0.92, 410.0, -74.55, "flying", "stowed"),
            (5_500.0, 270.0, 0.85, 380.0, -74.58, "flying", "stowed"),
            (4_800.0, 235.0, 0.74, 350.0, -74.59, "flying", "stowed"),
            (0.0, 0.0, 0.0, 300.0, -74.60, "landed", "deployed"),
        ]
        ctx = _make_ctx()
        ctx.vessel.orbit.body.name = "Kerbin"
        ctx.vessel.orbit.body.has_atmosphere = True
        ctx.vessel.orbit.body.atmosphere_depth = 70_000.0
        ctx.vessel.orbit.body.reference_frame = "srf"
        ctx.vessel.orbit.body.latitude_at_position.side_effect = lambda pos, _rf: float(pos[1])
        ctx.vessel.orbit.body.longitude_at_position.side_effect = lambda pos, _rf: float(pos[0])
        ctx.vessel.orbit.body.surface_position.side_effect = lambda lat, lon, _rf: (lon, lat, 0.0)
        ctx.vessel.crew_count = 0
        ctx.vessel.comms.can_communicate = True
        ctx.vessel.comms.signal_strength = 0.85
        ctx.vessel.control.state = SimpleNamespace(name="full")
        ctx.vessel.mass = 23_000.0
        ctx.vessel.thrust = 350_000.0
        ctx.vessel.available_thrust = 350_000.0
        # Equator at 0E (+X=Up, +Y=North, +Z=East), descending eastward -> retrograde is (+Up, 0, -East).
        ctx.vessel.position.return_value = (620_000.0, 0.0, 0.0)
        ctx.vessel.direction.return_value = (0.5, 0.0, -0.866)
        ctx.sc.ut = 10_000.0
        ctx.sc.ParachuteState.semi_deployed = "semi_deployed"
        ctx.sc.ParachuteState.deployed = "deployed"

        idx = {"i": 0}
        clock = {"t": 100.0}

        airbrake_cs = SimpleNamespace(deployed=False, part=SimpleNamespace(name="airbrake1"))
        skin_part = SimpleNamespace(name="Size3SmallTank", skin_temperature=700.0)
        airbrake_part = SimpleNamespace(name="airbrake1", control_surface=airbrake_cs, skin_temperature=700.0)
        eng = SimpleNamespace(active=False, can_restart=True, has_fuel=True, propellant_names=["LiquidFuel", "Oxidizer"])
        ctx.vessel.parts.all = [skin_part, airbrake_part]
        ctx.vessel.parts.control_surfaces = [airbrake_cs]
        ctx.vessel.parts.with_name.side_effect = lambda n: [airbrake_part] if n == "airbrake1" else []
        ctx.vessel.parts.engines = [eng]

        chute = MagicMock(armed=False, deployed=False, deploy_altitude=500.0)
        chute.part = SimpleNamespace(name="oops-prs-radial-2")
        armed_at_idx: list[int] = []

        def _do_arm() -> None:
            armed_at_idx.append(idx["i"])
            chute.armed = True

        chute.arm.side_effect = _do_arm

        class _ChuteState:
            @property
            def name(self) -> str:
                return samples[min(idx["i"], len(samples) - 1)][6]

            def __eq__(self, other: object) -> bool:
                return self.name == other

        chute.state = _ChuteState()
        ctx.vessel.parts.parachutes = [chute]

        class _Sit:
            @property
            def name(self) -> str:
                return samples[min(idx["i"], len(samples) - 1)][5]

        ctx.vessel.situation = _Sit()

        def _flight(_rf=None):
            alt_m, spd, mach, skin, _lon, _sit, _cs = samples[min(idx["i"], len(samples) - 1)]
            skin_part.skin_temperature = skin
            airbrake_part.skin_temperature = skin
            vspd = -spd * 0.5
            hspd = math.sqrt(max(0.0, spd * spd - vspd * vspd))
            return SimpleNamespace(
                mean_altitude=alt_m,
                surface_altitude=alt_m,
                speed=spd,
                vertical_speed=vspd,
                mach=mach,
                velocity=(vspd, 0.0, hspd),
            )

        ctx.vessel.flight.side_effect = _flight

        tr = MagicMock()
        tr.available = True
        tr.always_update = False
        patch_obj = MagicMock()
        patch_obj.body.name = "Kerbin"
        tr.impact_patch.return_value = patch_obj
        tr.impact_position.side_effect = lambda _rf: (samples[min(idx["i"], len(samples) - 1)][4], -0.05, 0.0)
        ctx.conn.trajectories = tr

        airbrake_trace: list[bool] = []
        eng_trace: list[bool] = []
        thr_trace: list[float] = []
        pitch_trace: list[float] = []
        hdg_trace: list[float] = []
        mode_trace: list[object] = []
        warp_trace: list[tuple[int, int]] = []

        def _fake_hold(_ctx, rails: int = 0, physics: int = 0) -> None:
            warp_trace.append((rails, physics))

        def _advance(_dt: float) -> None:
            airbrake_trace.append(airbrake_cs.deployed)
            eng_trace.append(eng.active)
            thr_trace.append(float(ctx.vessel.control.throttle))
            pitch_trace.append(float(ctx.mj.smart_ass.surface_pitch))
            hdg_trace.append(float(ctx.mj.smart_ass.surface_heading))
            mode_trace.append(ctx.mj.smart_ass.autopilot_mode)
            idx["i"] += 1
            clock["t"] += 2.5
            ctx.sc.ut += 2.5

        with (
            self.assertLogs(reentry.log, level="INFO") as captured_logs,
            patch("fsw.reentry.warp.hold", side_effect=_fake_hold),
            patch("fsw.reentry.warp.stop"),
            patch("fsw.reentry.time.sleep", side_effect=_advance),
            patch("fsw.reentry.time.monotonic", side_effect=lambda: clock["t"]),
        ):
            reentry.reenter_and_land(
                ctx,
                arm_chutes_alt_km=5.0,
                target_lat=-0.05,
                target_lon=-74.6,
                airbrake_part="airbrake1",
                propulsive_trim_max_dv_ms=50.0,
                lift_sign=1.0,
            )

        # Guidance mode transition logs include real link= and sig= CommNet state.
        mode_logs = [m for m in captured_logs.output if "Reentry guidance ->" in m]
        self.assertTrue(mode_logs)
        self.assertTrue(all("link=True" in m and "sig=0.85" in m for m in mode_logs))

        # Trajectories always_update restored to False in finally.
        self.assertFalse(tr.always_update)
        # Explicit Smart A.S.S. surface mode commanded (base retro pitch 30 deg + positive offset <= 15 deg -> 30..45 deg).
        self.assertEqual(mode_trace[0], ctx.mj.SmartASSAutopilotMode.surface)
        self.assertAlmostEqual(hdg_trace[0], 270.0, places=2)
        self.assertGreater(pitch_trace[0], 30.0)
        self.assertLessEqual(pitch_trace[0], 45.0)
        self.assertGreater(pitch_trace[1], 30.0)
        self.assertLessEqual(pitch_trace[1], 45.0)
        # During propulsive trim (tick 2), offset is 0 deg -> pure retrograde pitch 30 deg.
        self.assertAlmostEqual(pitch_trace[2], 30.0, places=2)
        # Airbrakes stayed stowed at Mach 6.0 (tick 0), deployed at Mach 1.5 (tick 1), stowed at chute arm.
        self.assertFalse(airbrake_trace[0])
        self.assertTrue(airbrake_trace[1])
        self.assertFalse(airbrake_cs.deployed)
        # Propulsive trim activated engine at 11 km (tick 2) and shut it down at 8.5 km (tick 4) before chutes!
        self.assertTrue(eng_trace[2])
        self.assertGreater(thr_trace[2], 0.0)
        self.assertFalse(eng_trace[4])
        self.assertEqual(thr_trace[4], 0.0)
        # Guided warp stayed <= 2x (physics=1) in 55->6 km band (never 4x).
        self.assertTrue(all(p <= 1 for _r, p in warp_trace))
        # Chutes armed strictly late at tick 6 (4.8 km, 235 m/s < 250 m/s), NOT at 5.5 km / 270 m/s.
        self.assertEqual(armed_at_idx, [6])

    @patch("fsw.reentry.play_jingle", return_value=None)
    def test_reenter_and_land_mixed_drogue_main_chute_warp_fix(
        self,
        _mock_jingle: MagicMock,
    ) -> None:
        # Replays phased main chute descent (both chutes are mains with 1200 m / 500 m deploy_altitude):
        # 0: chute 1 deployed (1200 m), chute 2 semi_deployed (500 m) @ 1050 m -> 1x settle on full transition
        # 1: same state @ 950 m (10 s later, settled >= 9s, > 500+250) -> 4x (physics=3)!
        # 2: approaching chute 2 opening @ 700 m (<= 500 + 250) -> drops to 1x!
        # 3: all chutes deployed @ 420 m -> 1x settle on full transition
        # 4: all chutes deployed @ 320 m (10 s later, settled >= 9s, > 35 m) -> 4x (physics=3)!
        # 5: all chutes deployed @ 120 m (> max(35, 25), ETA 24s > 5s) -> stays 4x (physics=3)!
        # 6: all chutes deployed @ 30 m (<= 35 m) -> drops cleanly to 1x before touchdown!
        # 7: landed @ 0 m
        steps = [
            (1050.0, -13.0, "deployed", "semi_deployed", "flying"),
            (950.0, -13.0, "deployed", "semi_deployed", "flying"),
            (700.0, -13.0, "deployed", "semi_deployed", "flying"),
            (420.0, -5.5, "deployed", "deployed", "flying"),
            (320.0, -5.2, "deployed", "deployed", "flying"),
            (120.0, -5.0, "deployed", "deployed", "flying"),
            (30.0, -5.0, "deployed", "deployed", "flying"),
            (0.0, 0.0, "cut", "cut", "landed"),
        ]
        ctx = _make_ctx()
        ctx.vessel.orbit.body.name = "Kerbin"
        ctx.vessel.orbit.body.has_atmosphere = True
        ctx.vessel.orbit.body.atmosphere_depth = 70_000.0
        ctx.vessel.orbit.body.reference_frame = "srf"
        ctx.sc.ParachuteState.semi_deployed = "semi_deployed"
        ctx.sc.ParachuteState.deployed = "deployed"

        idx = {"i": 0}
        clock = {"t": 100.0}

        def _make_chute(col: int, dep_alt: float) -> MagicMock:
            c = MagicMock(armed=True, deployed=True, deploy_altitude=dep_alt)
            c.part = SimpleNamespace(name="oops-prs-radial-2")

            class _St:
                @property
                def name(self) -> str:
                    return steps[min(idx["i"], len(steps) - 1)][col]

                def __eq__(self, other: object) -> bool:
                    return self.name == other

            c.state = _St()
            return c

        ctx.vessel.parts.parachutes = [_make_chute(2, 1200.0), _make_chute(3, 500.0)]

        class _Sit:
            @property
            def name(self) -> str:
                return steps[min(idx["i"], len(steps) - 1)][4]

        ctx.vessel.situation = _Sit()
        ctx.vessel.flight.side_effect = lambda _rf=None: SimpleNamespace(
            mean_altitude=steps[min(idx["i"], len(steps) - 1)][0],
            surface_altitude=steps[min(idx["i"], len(steps) - 1)][0],
            speed=abs(steps[min(idx["i"], len(steps) - 1)][1]),
            vertical_speed=steps[min(idx["i"], len(steps) - 1)][1],
        )

        tick_warp: list[int] = []
        cur_w = {"p": 0}

        def _hold(_ctx, rails: int = 0, physics: int = 0) -> None:
            cur_w["p"] = physics

        def _stop(_ctx) -> None:
            cur_w["p"] = 0

        def _sleep(_dt: float) -> None:
            tick_warp.append(cur_w["p"])
            idx["i"] += 1
            clock["t"] += 10.0

        with (
            patch("fsw.reentry.warp.hold", side_effect=_hold),
            patch("fsw.reentry.warp.stop", side_effect=_stop),
            patch("fsw.reentry.time.sleep", side_effect=_sleep),
            patch("fsw.reentry.time.monotonic", side_effect=lambda: clock["t"]),
        ):
            reentry.reenter_and_land(ctx, arm_chutes_alt_km=5.0)

        # Tick 0 (chute 1 full settle)=0, Tick 1 (settled semi main @ 950m)=3 (4x),
        # Tick 2 (approaching main @ 700m)=0 (1x!), Tick 3 (main full settle)=0 (1x!),
        # Tick 4 (all full @ 320m)=3 (4x), Tick 5 (all full @ 120m, > 5s ETA)=3 (4x),
        # Tick 6 (final <= 5s / <= 35m @ 30m)=0 (1x!).
        self.assertEqual(tick_warp, [0, 3, 0, 0, 3, 3, 0])

    @patch("fsw.reentry.play_jingle", return_value=None)
    def test_reenter_and_land_trim_tick1_alignment_ut_dv_and_secondary_semi_deploy(
        self,
        _mock_jingle: MagicMock,
    ) -> None:
        # Part A: Tick-1 alignment gate + UT-delta dV integration (frozen UT must NOT burn dV budget).
        # Tick 0: 11.0 km, err +0.5 deg, misaligned 30 deg off retrograde -> throttle MUST stay 0.0 on tick 1!
        # Tick 1: 10.6 km, aligned with retrograde, UT frozen (+0.0 s) while monotonic +10 s -> throttle > 0, dV still 0!
        # Tick 2: 10.2 km, aligned, UT still frozen -> still burning (would have hit 50 m/s cap if monotonic were used!)
        # Tick 3: 9.8 km, aligned, UT advances +5.0 s (76 m/s > 50 m/s cap) -> cutoff & engine shutdown!
        # Tick 4: landed
        rows = [
            (11_000.0, 350.0, (0.866, 0.0, -0.5), 0.0, "flying"),   # misaligned (30 deg off retro (0.5, 0, -0.866))
            (10_600.0, 340.0, (0.5, 0.0, -0.866), 0.0, "flying"),   # aligned, UT frozen
            (10_200.0, 330.0, (0.5, 0.0, -0.866), 0.0, "flying"),   # aligned, UT still frozen
            (9_800.0, 320.0, (0.5, 0.0, -0.866), 5.0, "flying"),    # UT advances +5.0 s -> > 50 m/s -> cutoff!
            (0.0, 0.0, (1.0, 0.0, 0.0), 1.0, "landed"),
        ]
        ctx = _make_ctx()
        ctx.vessel.orbit.body.name = "Kerbin"
        ctx.vessel.orbit.body.has_atmosphere = True
        ctx.vessel.orbit.body.atmosphere_depth = 70_000.0
        ctx.vessel.orbit.body.reference_frame = "srf"
        ctx.vessel.orbit.body.latitude_at_position.side_effect = lambda pos, _rf: float(pos[1])
        ctx.vessel.orbit.body.longitude_at_position.side_effect = lambda pos, _rf: float(pos[0])
        ctx.vessel.orbit.body.surface_position.side_effect = lambda lat, lon, _rf: (lon, lat, 0.0)
        ctx.vessel.crew_count = 0
        ctx.vessel.comms.can_communicate = True
        ctx.vessel.comms.signal_strength = 0.95
        ctx.vessel.control.state = SimpleNamespace(name="full")
        ctx.vessel.mass = 23_000.0
        ctx.vessel.thrust = 350_000.0
        ctx.vessel.available_thrust = 350_000.0
        ctx.vessel.position.return_value = (620_000.0, 0.0, 0.0)
        ctx.sc.ut = 10_000.0
        ctx.sc.ParachuteState.semi_deployed = "semi_deployed"
        ctx.sc.ParachuteState.deployed = "deployed"

        eng = SimpleNamespace(active=False, can_restart=True, has_fuel=True, propellant_names=["LiquidFuel", "Oxidizer"])
        ctx.vessel.parts.engines = [eng]
        ctx.vessel.parts.parachutes = []
        ctx.vessel.parts.all = []

        idx = {"i": 0}
        clock = {"t": 100.0}
        ctx.vessel.direction.side_effect = lambda _rf=None: rows[min(idx["i"], len(rows) - 1)][2]

        class _Sit:
            @property
            def name(self) -> str:
                return rows[min(idx["i"], len(rows) - 1)][4]

        ctx.vessel.situation = _Sit()

        def _fl(_rf=None):
            alt_m, spd, _d, _dut, _s = rows[min(idx["i"], len(rows) - 1)]
            vspd = -spd * 0.5
            hspd = math.sqrt(max(0.0, spd * spd - vspd * vspd))
            return SimpleNamespace(
                mean_altitude=alt_m,
                surface_altitude=alt_m,
                speed=spd,
                vertical_speed=vspd,
                mach=spd / 320.0,
                velocity=(vspd, 0.0, hspd),
            )

        ctx.vessel.flight.side_effect = _fl

        tr = MagicMock()
        tr.available = True
        tr.always_update = False
        patch_obj = MagicMock()
        patch_obj.body.name = "Kerbin"
        tr.impact_patch.return_value = patch_obj
        tr.impact_position.return_value = (-74.1, -0.05, 0.0)
        ctx.conn.trajectories = tr

        thr_hist: list[float] = []
        eng_hist: list[bool] = []

        def _sleep(_dt: float) -> None:
            thr_hist.append(float(ctx.vessel.control.throttle))
            eng_hist.append(bool(eng.active))
            idx["i"] += 1
            clock["t"] += 10.0  # Big wall-clock jump, must NOT affect UT dV!
            ctx.sc.ut += rows[min(idx["i"], len(rows) - 1)][3]

        with (
            patch("fsw.reentry.warp.hold"),
            patch("fsw.reentry.warp.stop"),
            patch("fsw.reentry.time.sleep", side_effect=_sleep),
            patch("fsw.reentry.time.monotonic", side_effect=lambda: clock["t"]),
        ):
            reentry.reenter_and_land(
                ctx,
                arm_chutes_alt_km=5.0,
                target_lat=-0.05,
                target_lon=-74.6,
                propulsive_trim_max_dv_ms=50.0,
                lift_sign=1.0,
            )

        # Tick 0 (misaligned): throttle strictly 0.0!
        self.assertEqual(thr_hist[0], 0.0)
        # Tick 1 & 2 (aligned, UT frozen despite +10 s wall jumps): still burning!
        self.assertGreater(thr_hist[1], 0.0)
        self.assertGreater(thr_hist[2], 0.0)
        self.assertTrue(eng_hist[2])
        # Tick 3 (UT jumped +5.0 s -> > 50 m/s dV): cutoff & engines shut down!
        self.assertEqual(thr_hist[3], 0.0)
        self.assertFalse(eng_hist[3])

        # Part B: Secondary chute semi-deployment resets semi_seen_at and pauses physics warp to 1x.
        semi_steps = [
            (3500.0, -30.0, "semi_deployed", "stowed", "flying"),         # tick 0: main 1 semi-deploys (1/2) -> 1x
            (3200.0, -25.0, "semi_deployed", "stowed", "flying"),         # tick 1: 5 s later -> 4x (physics=3)
            (2900.0, -20.0, "semi_deployed", "semi_deployed", "flying"),  # tick 2: main 2 semi-deploys (2/2) -> MUST drop to 1x!
            (2600.0, -18.0, "semi_deployed", "semi_deployed", "flying"),  # tick 3: 5 s later -> resumes 4x (physics=3)
            (0.0, 0.0, "cut", "cut", "landed"),
        ]
        ctx2 = _make_ctx()
        ctx2.vessel.orbit.body.name = "Kerbin"
        ctx2.vessel.orbit.body.has_atmosphere = True
        ctx2.vessel.orbit.body.atmosphere_depth = 70_000.0
        ctx2.vessel.orbit.body.reference_frame = "srf"
        ctx2.sc.ParachuteState.semi_deployed = "semi_deployed"
        ctx2.sc.ParachuteState.deployed = "deployed"
        idx2 = {"i": 0}
        clock2 = {"t": 100.0}

        def _mk_c(col: int, alt_m: float) -> MagicMock:
            c = MagicMock(armed=True, deployed=False, deploy_altitude=alt_m)
            c.part = SimpleNamespace(name="oops-prs-radial-2")

            class _St:
                @property
                def name(self) -> str:
                    return semi_steps[min(idx2["i"], len(semi_steps) - 1)][col]

                def __eq__(self, other: object) -> bool:
                    return self.name == other

            c.state = _St()
            return c

        ctx2.vessel.parts.parachutes = [_mk_c(2, 1200.0), _mk_c(3, 500.0)]

        class _Sit2:
            @property
            def name(self) -> str:
                return semi_steps[min(idx2["i"], len(semi_steps) - 1)][4]

        ctx2.vessel.situation = _Sit2()
        ctx2.vessel.flight.side_effect = lambda _rf=None: SimpleNamespace(
            mean_altitude=semi_steps[min(idx2["i"], len(semi_steps) - 1)][0],
            surface_altitude=semi_steps[min(idx2["i"], len(semi_steps) - 1)][0],
            speed=abs(semi_steps[min(idx2["i"], len(semi_steps) - 1)][1]),
            vertical_speed=semi_steps[min(idx2["i"], len(semi_steps) - 1)][1],
        )

        w2_hist: list[int] = []
        w2_cur = {"p": 0}

        def _hold2(_ctx, rails: int = 0, physics: int = 0) -> None:
            w2_cur["p"] = physics

        def _stop2(_ctx) -> None:
            w2_cur["p"] = 0

        def _sleep2(_dt: float) -> None:
            w2_hist.append(w2_cur["p"])
            idx2["i"] += 1
            clock2["t"] += 5.0

        with (
            patch("fsw.reentry.warp.hold", side_effect=_hold2),
            patch("fsw.reentry.warp.stop", side_effect=_stop2),
            patch("fsw.reentry.time.sleep", side_effect=_sleep2),
            patch("fsw.reentry.time.monotonic", side_effect=lambda: clock2["t"]),
        ):
            reentry.reenter_and_land(ctx2, arm_chutes_alt_km=5.0)

        self.assertEqual(w2_hist, [0, 3, 0, 3])

    def test_lock_sas_retrograde_clears_target_and_polls_until_aligned(self) -> None:
        # 1. Active target cleared before locking SAS Retrograde, and polls past settle_s=2.0 s
        #    until facing slews inside <= 5 deg of retrograde (~4.0 s).
        ctx = _make_ctx()
        ctx.sc.target_vessel = SimpleNamespace(name="Olympus")
        ctx.sc.SASMode.retrograde = "sas_retro"
        ctx.vessel.orbit.body.reference_frame = "srf"
        ctx.vessel.orbit.body.non_rotating_reference_frame = "orb"
        ctx.vessel.control.speed_mode = SimpleNamespace(name="orbit")
        # Retrograde is (-1, 0, 0) for velocity (+1000, 0, 0).
        ctx.vessel.flight.return_value = SimpleNamespace(velocity=(1000.0, 0.0, 0.0))

        clock = {"t": 100.0}
        # Start 40 deg off retrograde at t=100.3, slewing at 10 deg/s -> reaches <= 5 deg at t=103.8 (3.5 s).
        def _dir(_rf=None) -> tuple[float, float, float]:
            slew_elapsed = max(0.0, clock["t"] - 100.3)
            err_deg = max(2.0, 40.0 - 10.0 * slew_elapsed)
            rad = math.radians(err_deg)
            return (-math.cos(rad), math.sin(rad), 0.0)

        ctx.vessel.direction.side_effect = _dir

        def _sleep(dt: float) -> None:
            clock["t"] += dt

        with (
            patch("fsw.reentry.set_smart_ass"),
            patch("fsw.reentry.warp.stop") as m_warp_stop,
            patch("fsw.reentry.stow_solar_and_antennas"),
            patch("fsw.reentry.time.sleep", side_effect=_sleep),
            patch("fsw.reentry.time.monotonic", side_effect=lambda: clock["t"]),
        ):
            reentry.lock_sas_retrograde(ctx, settle_s=2.0, retract_antennas=False)

        m_warp_stop.assert_called_once_with(ctx)
        ctx.sc.clear_target.assert_called_once()
        self.assertIsNone(ctx.sc.target_vessel)
        self.assertTrue(ctx.vessel.control.sas)
        self.assertEqual(ctx.vessel.control.sas_mode, "sas_retro")
        # Must NOT return at 2.0 s while still slewing (~20 deg off); waited until aligned (~3.5-3.75 s)!
        align_elapsed = clock["t"] - 100.3
        self.assertGreaterEqual(align_elapsed, 3.5)
        self.assertLess(align_elapsed, 5.0)

        # 2. Timeout cap (15 s) exits cleanly if vessel stays unaligned (never hangs).
        ctx_to = _make_ctx()
        ctx_to.sc.target_vessel = None
        ctx_to.vessel.orbit.body.reference_frame = "srf"
        ctx_to.vessel.control.speed_mode = SimpleNamespace(name="surface")
        ctx_to.vessel.flight.return_value = SimpleNamespace(velocity=(1000.0, 0.0, 0.0))
        ctx_to.vessel.direction.return_value = (-math.cos(math.radians(30.0)), math.sin(math.radians(30.0)), 0.0)
        clock_to = {"t": 200.0}
        with (
            patch("fsw.reentry.set_smart_ass"),
            patch("fsw.reentry.warp.stop"),
            patch("fsw.reentry.time.sleep", side_effect=lambda dt: clock_to.__setitem__("t", clock_to["t"] + dt)),
            patch("fsw.reentry.time.monotonic", side_effect=lambda: clock_to["t"]),
        ):
            reentry.lock_sas_retrograde(ctx_to, settle_s=2.0, retract_antennas=False)
        self.assertAlmostEqual(clock_to["t"] - 200.3, 15.0, places=2)

        # 3. Minimal mock without numeric velocity/direction falls back cleanly to settle_s sleep.
        ctx_mock = _make_ctx()
        ctx_mock.sc.target_vessel = SimpleNamespace(name="Hestia 1")
        sleeps: list[float] = []
        with (
            patch("fsw.reentry.set_smart_ass"),
            patch("fsw.reentry.warp.stop"),
            patch("fsw.reentry.time.sleep", side_effect=lambda dt: sleeps.append(dt)),
        ):
            reentry.lock_sas_retrograde(ctx_mock, settle_s=2.0, retract_antennas=False)
        self.assertIsNone(ctx_mock.sc.target_vessel)
        self.assertEqual(sleeps, [0.3, 2.0])

    @patch("fsw.reentry.play_jingle", return_value=None)
    def test_reenter_and_land_holds_1x_before_exo_warp_when_misaligned(
        self,
        _mock_jingle: MagicMock,
    ) -> None:
        # 0: 76 km (> 72 km rails floor), 25 deg off retrograde -> MUST hold 1x (stop), NOT rails=2
        # 1: 75 km (> 72 km rails floor), 2 deg off retrograde -> rails=2 allowed
        # 2: 65 km (exo_coast 72->55 km), 15 deg off retrograde -> MUST hold 1x (stop), NOT physics=3
        # 3: 62 km (exo_coast 72->55 km), 2 deg off retrograde -> physics=3 allowed
        # 4: 0 km landed
        steps = [
            (76_000.0, 2200.0, 25.0, "sub_orbital"),
            (75_000.0, 2200.0, 2.0, "sub_orbital"),
            (65_000.0, 2180.0, 15.0, "flying"),
            (62_000.0, 2150.0, 2.0, "flying"),
            (0.0, 0.0, 0.0, "landed"),
        ]
        ctx = _make_ctx()
        ctx.sc.target_vessel = SimpleNamespace(name="Olympus")
        ctx.vessel.orbit.body.name = "Kerbin"
        ctx.vessel.orbit.body.has_atmosphere = True
        ctx.vessel.orbit.body.atmosphere_depth = 70_000.0
        ctx.vessel.orbit.body.reference_frame = "srf"
        ctx.vessel.orbit.body.non_rotating_reference_frame = "orb"
        ctx.vessel.control.speed_mode = SimpleNamespace(name="orbit")
        ctx.sc.ParachuteState.semi_deployed = "semi_deployed"
        ctx.sc.ParachuteState.deployed = "deployed"

        tr = MagicMock()
        tr.available = True
        tr.always_update = False
        tr.impact_patch.return_value = None
        ctx.conn.trajectories = tr

        idx = {"i": 0}
        clock = {"t": 100.0}

        class _Sit:
            @property
            def name(self) -> str:
                return steps[min(idx["i"], len(steps) - 1)][3]

        ctx.vessel.situation = _Sit()
        ctx.vessel.flight.side_effect = lambda _rf=None: SimpleNamespace(
            mean_altitude=steps[min(idx["i"], len(steps) - 1)][0],
            surface_altitude=steps[min(idx["i"], len(steps) - 1)][0],
            speed=steps[min(idx["i"], len(steps) - 1)][1],
            vertical_speed=-120.0 if steps[min(idx["i"], len(steps) - 1)][0] > 0 else 0.0,
            mach=6.5,
            velocity=(0.0, 0.0, max(10.0, steps[min(idx["i"], len(steps) - 1)][1])),
        )
        ctx.vessel.direction.side_effect = lambda _rf=None: (
            math.sin(math.radians(steps[min(idx["i"], len(steps) - 1)][2])),
            0.0,
            -math.cos(math.radians(steps[min(idx["i"], len(steps) - 1)][2])),
        )

        warp_hist: list[tuple[int, int]] = []
        cur_w = {"v": (0, 0)}

        def _hold(_ctx, rails: int = 0, physics: int = 0) -> None:
            cur_w["v"] = (rails, physics)

        def _stop(_ctx) -> None:
            cur_w["v"] = (0, 0)

        def _sleep(_dt: float) -> None:
            warp_hist.append(cur_w["v"])
            idx["i"] += 1
            clock["t"] += 1.0

        with (
            patch("fsw.reentry.warp.hold", side_effect=_hold),
            patch("fsw.reentry.warp.stop", side_effect=_stop),
            patch("fsw.reentry.time.sleep", side_effect=_sleep),
            patch("fsw.reentry.time.monotonic", side_effect=lambda: clock["t"]),
        ):
            reentry.reenter_and_land(
                ctx,
                arm_chutes_alt_km=5.0,
                target_lat=-0.05,
                target_lon=-74.6,
            )

        self.assertIsNone(ctx.sc.target_vessel)
        self.assertEqual(warp_hist, [(0, 0), (2, 0), (0, 0), (0, 3)])


class TestManeuver(unittest.TestCase):
    @patch("fsw.maneuver.play_jingle", return_value=None)
    @patch("fsw.maneuver.stage_dv_ms", return_value=2000.0)
    def test_execute_next_node_exits_early_returns_failed(
        self,
        _mock_dv: MagicMock,
        _mock_jingle: MagicMock,
    ) -> None:
        ctx = _make_ctx()
        node = MagicMock()
        node.delta_v = 200.0
        node.remaining_delta_v = 120.0
        node.time_to = 30.0
        node.ut = ctx.sc.ut + 30.0
        ctx.vessel.control.nodes = [node]
        ctx.mj.maneuver_planner.executing_node = False

        res = maneuver.execute_next_node(ctx, wait_comms=False)
        self.assertIsInstance(res, Failed)
        assert isinstance(res, Failed)
        self.assertIn("exited early", res.reason)
        node.remove.assert_called_once()
        self.assertEqual(ctx.vessel.control.throttle, 0.0)

    @patch("fsw.maneuver.play_jingle", return_value=None)
    @patch("fsw.maneuver.stage_dv_ms", return_value=5000.0)
    def test_execute_next_node_max_dv_and_max_wait_guards(
        self,
        _mock_dv: MagicMock,
        _mock_jingle: MagicMock,
    ) -> None:
        # max_dv_ms guard
        ctx = _make_ctx()
        node = MagicMock()
        node.delta_v = 450.0
        node.ut = ctx.sc.ut + 60.0
        ctx.vessel.control.nodes = [node]

        res_dv = maneuver.execute_next_node(ctx, wait_comms=False, max_dv_ms=300.0)
        self.assertIsInstance(res_dv, Failed)
        assert isinstance(res_dv, Failed)
        self.assertIn("exceeds guard", res_dv.reason)
        node.remove.assert_called_once()
        ctx.mj.maneuver_planner.execute_next_node.assert_not_called()

        # max_wait_s guard
        ctx2 = _make_ctx()
        node2 = MagicMock()
        node2.delta_v = 100.0
        node2.ut = ctx2.sc.ut + 50_000.0
        ctx2.vessel.control.nodes = [node2]

        res_wait = maneuver.execute_next_node(ctx2, wait_comms=False, max_wait_s=10_000.0)
        self.assertIsInstance(res_wait, Failed)
        assert isinstance(res_wait, Failed)
        self.assertIn("outside guard", res_wait.reason)
        node2.remove.assert_called_once()
        ctx2.mj.maneuver_planner.execute_next_node.assert_not_called()

    @patch("fsw.maneuver.play_jingle", return_value=None)
    def test_check_thrust_control_alignment(self, _mock_jingle: MagicMock) -> None:
        ctx = _make_ctx()
        ctrl = MagicMock()
        ctrl.name = "mk1pod.v2"
        ctrl.title = "Mk1 Command Pod"
        ctrl.direction.return_value = (0.0, 1.0, 0.0)
        ctx.vessel.parts.controlling = ctrl

        thr_ok = MagicMock()
        thr_ok.thrust_direction.return_value = (0.0, 1.0, 0.0)
        eng_ok = SimpleNamespace(active=True, has_fuel=True, flameout=False, max_vacuum_thrust=60.0, thrusters=[thr_ok])
        ctx.vessel.parts.engines = [eng_ok]

        self.assertIsNone(maneuver._check_thrust_control_alignment(ctx))

        # Now flip thrust opposite control part -> Failed and clears nodes
        node = MagicMock()
        ctx.vessel.control.nodes = [node]
        thr_bad = MagicMock()
        thr_bad.thrust_direction.return_value = (0.0, -1.0, 0.0)
        eng_bad = SimpleNamespace(active=True, has_fuel=True, flameout=False, max_vacuum_thrust=60.0, thrusters=[thr_bad])
        ctx.vessel.parts.engines = [eng_bad]

        err = maneuver._check_thrust_control_alignment(ctx)
        self.assertIsInstance(err, Failed)
        assert isinstance(err, Failed)
        self.assertIn("opposes net active thrust", err.reason)
        node.remove.assert_called_once()
        self.assertEqual(ctx.vessel.control.throttle, 0.0)

    @patch("fsw.maneuver.time.sleep", return_value=None)
    @patch("fsw.maneuver.execute_next_node", return_value=Ok(detail="burned"))
    @patch("fsw.maneuver.warp.warp_to")
    def test_moon_return_avoids_sibling_moon_photobomb_and_skips_clear(
        self,
        mock_warp: MagicMock,
        mock_exec: MagicMock,
        _mock_sleep: MagicMock,
    ) -> None:
        kerbin = SimpleNamespace(name="Kerbin", orbit=None)
        mun = SimpleNamespace(name="Mun", orbit=SimpleNamespace(body=kerbin))
        minmus = SimpleNamespace(name="Minmus", orbit=SimpleNamespace(body=kerbin, period=1_077_311.0))

        def _make_return_node(ctx_obj, after_kerbin_body, *, t_soi=170_000.0, t_pe=200_000.0, dv=260.0):
            after_patch = SimpleNamespace(body=after_kerbin_body, next_orbit=None) if after_kerbin_body else None
            kerbin_patch = SimpleNamespace(
                body=kerbin,
                next_orbit=after_patch,
                time_to_soi_change=t_soi if after_kerbin_body else float("nan"),
                time_to_periapsis=t_pe,
            )
            node = MagicMock()
            node.delta_v = dv
            node.ut = ctx_obj.sc.ut + 300.0
            node.orbit = SimpleNamespace(body=minmus, next_orbit=kerbin_patch, time_to_soi_change=25_000.0)
            node.remove.side_effect = lambda: (
                ctx_obj.vessel.control.nodes.remove(node) if node in ctx_obj.vessel.control.nodes else None
            )
            return node

        # 1. Inbound Mun encounter on post-Kerbin-SOI patch -> clears node, warps >= 2 h, replans cleanly.
        ctx = _make_ctx()
        ctx.sc.ut = 10_000.0
        ctx.vessel.orbit = SimpleNamespace(body=minmus, period=2600.0)
        op = ctx.mj.maneuver_planner.operation_moon_return
        op.error_message = ""
        n_bad = _make_return_node(ctx, mun, t_soi=170_000.0, t_pe=200_000.0)
        n_ok = _make_return_node(ctx, None)
        planned = [n_bad, n_ok]
        idx = {"i": 0}

        def _make_nodes() -> None:
            ctx.vessel.control.nodes = [planned[min(idx["i"], len(planned) - 1)]]
            idx["i"] += 1

        def _warp_advance(_ctx, target_ut: float, **_kw) -> None:
            ctx.sc.ut = target_ut

        op.make_nodes.side_effect = _make_nodes
        mock_warp.side_effect = _warp_advance

        res = maneuver.moon_return(ctx, kerbin_pe_km=122.0, execute=True, wait_comms=False, avoid_obstruction=True)
        self.assertIsInstance(res, Ok)
        self.assertEqual(op.make_nodes.call_count, 2)
        mock_warp.assert_called_once()
        self.assertAlmostEqual(mock_warp.call_args.args[1], 17_200.0)
        n_bad.remove.assert_called_once()
        mock_exec.assert_called_once()

        # 2. Clean return (no sibling moon) -> no warp, executes immediately.
        mock_warp.reset_mock()
        mock_exec.reset_mock()
        ctx_ok = _make_ctx()
        ctx_ok.vessel.orbit = SimpleNamespace(body=minmus, period=2600.0)
        op_ok = ctx_ok.mj.maneuver_planner.operation_moon_return
        op_ok.error_message = ""
        op_ok.make_nodes.side_effect = lambda: setattr(ctx_ok.vessel.control, "nodes", [_make_return_node(ctx_ok, None)])

        res_ok = maneuver.moon_return(ctx_ok, kerbin_pe_km=122.0, execute=True, wait_comms=False, avoid_obstruction=True)
        self.assertIsInstance(res_ok, Ok)
        self.assertEqual(op_ok.make_nodes.call_count, 1)
        mock_warp.assert_not_called()
        mock_exec.assert_called_once()

        # 3. Post-periapsis outbound Mun encounter (t_soi > t_pe) -> does not obstruct Kerbin Pe capture/reentry.
        mock_warp.reset_mock()
        mock_exec.reset_mock()
        ctx_post = _make_ctx()
        ctx_post.vessel.orbit = SimpleNamespace(body=minmus, period=2600.0)
        op_post = ctx_post.mj.maneuver_planner.operation_moon_return
        op_post.error_message = ""
        op_post.make_nodes.side_effect = lambda: setattr(
            ctx_post.vessel.control,
            "nodes",
            [_make_return_node(ctx_post, mun, t_soi=230_000.0, t_pe=200_000.0)],
        )

        res_post = maneuver.moon_return(ctx_post, kerbin_pe_km=122.0, execute=True, wait_comms=False, avoid_obstruction=True)
        self.assertIsInstance(res_post, Ok)
        mock_warp.assert_not_called()
        mock_exec.assert_called_once()

        # 4. node.orbit.next_orbit is None -> guards cleanly without error or warp.
        mock_warp.reset_mock()
        mock_exec.reset_mock()
        ctx_none = _make_ctx()
        ctx_none.vessel.orbit = SimpleNamespace(body=minmus, period=2600.0)
        op_none = ctx_none.mj.maneuver_planner.operation_moon_return
        op_none.error_message = ""
        n_none = MagicMock()
        n_none.orbit = SimpleNamespace(body=minmus, next_orbit=None)
        op_none.make_nodes.side_effect = lambda: setattr(ctx_none.vessel.control, "nodes", [n_none])

        res_none = maneuver.moon_return(ctx_none, kerbin_pe_km=122.0, execute=True, wait_comms=False, avoid_obstruction=True)
        self.assertIsInstance(res_none, Ok)
        mock_warp.assert_not_called()
        mock_exec.assert_called_once()

        # 5. Persistent obstruction exhausts max_avoid_attempts -> clears node and returns Failed.
        mock_warp.reset_mock()
        mock_exec.reset_mock()
        ctx_fail = _make_ctx()
        ctx_fail.sc.ut = 10_000.0
        ctx_fail.vessel.orbit = SimpleNamespace(body=minmus, period=9000.0)
        op_fail = ctx_fail.mj.maneuver_planner.operation_moon_return
        op_fail.error_message = ""
        op_fail.make_nodes.side_effect = lambda: setattr(
            ctx_fail.vessel.control,
            "nodes",
            [_make_return_node(ctx_fail, mun, t_soi=170_000.0, t_pe=200_000.0)],
        )

        res_fail = maneuver.moon_return(
            ctx_fail,
            kerbin_pe_km=122.0,
            execute=True,
            wait_comms=False,
            avoid_obstruction=True,
            max_avoid_attempts=2,
        )
        self.assertIsInstance(res_fail, Failed)
        assert isinstance(res_fail, Failed)
        self.assertIn("Mun", res_fail.reason)
        self.assertEqual(op_fail.make_nodes.call_count, 2)
        # Warped once with step_s = max(7200, orb_period=9000) = 9000 s.
        mock_warp.assert_called_once()
        self.assertAlmostEqual(mock_warp.call_args.args[1], 19_000.0)
        self.assertEqual(ctx_fail.vessel.control.nodes, [])
        mock_exec.assert_not_called()

        # 6. Polar return (align_polar=True) skips obstructed window via 2 h step and accepts clean replan.
        mock_warp.reset_mock()
        mock_exec.reset_mock()
        ctx_pol = _make_ctx()
        ctx_pol.sc.ut = 20_000.0
        minmus_pol = SimpleNamespace(
            name="Minmus",
            equatorial_radius=60_000.0,
            gravitational_parameter=1.7658e9,
            orbit=SimpleNamespace(body=kerbin, period=1_077_311.0),
        )
        ctx_pol.vessel.orbit = SimpleNamespace(body=minmus_pol, period=2600.0, semi_major_axis=105_000.0)
        op_pol = ctx_pol.mj.maneuver_planner.operation_moon_return
        op_pol.error_message = ""
        pol_nodes = [
            _make_return_node(ctx_pol, mun, t_soi=170_000.0, t_pe=200_000.0, dv=250.0),
            _make_return_node(ctx_pol, None, dv=255.0),
        ]
        pol_idx = {"i": 0}

        def _make_pol_nodes() -> None:
            ctx_pol.vessel.control.nodes = [pol_nodes[min(pol_idx["i"], len(pol_nodes) - 1)]]
            pol_idx["i"] += 1

        def _warp_pol(_ctx, target_ut: float, **_kw) -> None:
            ctx_pol.sc.ut = target_ut

        op_pol.make_nodes.side_effect = _make_pol_nodes
        mock_warp.side_effect = _warp_pol

        res_pol = maneuver.moon_return(
            ctx_pol,
            kerbin_pe_km=122.0,
            execute=True,
            wait_comms=False,
            align_polar=True,
            avoid_obstruction=True,
            max_dv_ms=300.0,
        )
        self.assertIsInstance(res_pol, Ok)
        self.assertEqual(op_pol.make_nodes.call_count, 2)
        mock_warp.assert_called_once()
        self.assertAlmostEqual(mock_warp.call_args.args[1], 27_200.0)
        mock_exec.assert_called_once()

    @patch("fsw.maneuver.time.sleep", return_value=None)
    @patch("fsw.maneuver.execute_next_node", return_value=Ok(detail="burned"))
    @patch("fsw.maneuver.warp.warp_to")
    def test_interplanetary_transfer_avoids_moon_photobomb_and_aborts_when_blocked(
        self,
        mock_warp: MagicMock,
        mock_exec: MagicMock,
        _mock_sleep: MagicMock,
    ) -> None:
        sun = SimpleNamespace(name="Sun", orbit=None)
        duna = SimpleNamespace(name="Duna", orbit=SimpleNamespace(body=sun))
        ike = SimpleNamespace(name="Ike", orbit=SimpleNamespace(body=duna))
        kerbin = SimpleNamespace(name="Kerbin", orbit=SimpleNamespace(body=sun))
        bodies_map = {"Sun": sun, "Duna": duna, "Ike": ike, "Kerbin": kerbin}

        def _make_ip_node(ctx_obj, next_body, *, dv: float = 510.0, time_to: float = 600.0):
            nxt_patch = SimpleNamespace(body=next_body, next_orbit=None) if next_body is not None else None
            node = MagicMock()
            node.delta_v = dv
            node.time_to = time_to
            node.ut = ctx_obj.sc.ut + time_to
            node.orbit = SimpleNamespace(body=duna, next_orbit=nxt_patch)
            node.remove.side_effect = lambda: (
                ctx_obj.vessel.control.nodes.remove(node) if node in ctx_obj.vessel.control.nodes else None
            )
            return node

        # 1. Duna -> Kerbin escape clips Ike SOI -> clears node, warps +2 h, replans cleanly to Sun SOI.
        ctx = _make_ctx()
        ctx.sc.ut = 10_000.0
        ctx.sc.bodies = bodies_map
        ctx.vessel.orbit = SimpleNamespace(body=duna, period=4_500.0)
        op = ctx.mj.maneuver_planner.operation_interplanetary_transfer
        op.error_message = ""
        n_ike = _make_ip_node(ctx, ike)
        n_sun = _make_ip_node(ctx, sun)
        planned = [n_ike, n_sun]
        idx = {"i": 0}

        def _make_nodes() -> None:
            ctx.vessel.control.nodes = [planned[min(idx["i"], len(planned) - 1)]]
            idx["i"] += 1

        def _warp_advance(_ctx, target_ut: float, **_kw) -> None:
            ctx.sc.ut = target_ut

        op.make_nodes.side_effect = _make_nodes
        mock_warp.side_effect = _warp_advance

        res = maneuver.interplanetary_transfer_to(
            ctx,
            "Kerbin",
            execute=True,
            wait_comms=False,
            avoid_obstruction=True,
        )
        self.assertIsInstance(res, Ok)
        self.assertEqual(op.make_nodes.call_count, 2)
        mock_warp.assert_called_once()
        self.assertAlmostEqual(mock_warp.call_args.args[1], 17_200.0)
        n_ike.remove.assert_called_once()
        mock_exec.assert_called_once()

        # 2. Clean escape directly to Sun -> no warp, executes immediately.
        mock_warp.reset_mock()
        mock_exec.reset_mock()
        ctx_ok = _make_ctx()
        ctx_ok.sc.bodies = bodies_map
        ctx_ok.vessel.orbit = SimpleNamespace(body=duna, period=4_500.0)
        op_ok = ctx_ok.mj.maneuver_planner.operation_interplanetary_transfer
        op_ok.error_message = ""
        op_ok.make_nodes.side_effect = lambda: setattr(ctx_ok.vessel.control, "nodes", [_make_ip_node(ctx_ok, sun)])

        res_ok = maneuver.interplanetary_transfer_to(
            ctx_ok,
            "Kerbin",
            execute=True,
            wait_comms=False,
            avoid_obstruction=True,
        )
        self.assertIsInstance(res_ok, Ok)
        self.assertEqual(op_ok.make_nodes.call_count, 1)
        mock_warp.assert_not_called()
        mock_exec.assert_called_once()

        # 3. Persistent Ike obstruction exhausts max_avoid_attempts -> clears node and returns Failed.
        mock_warp.reset_mock()
        mock_exec.reset_mock()
        ctx_fail = _make_ctx()
        ctx_fail.sc.ut = 10_000.0
        ctx_fail.sc.bodies = bodies_map
        ctx_fail.vessel.orbit = SimpleNamespace(body=duna, period=9_000.0)
        op_fail = ctx_fail.mj.maneuver_planner.operation_interplanetary_transfer
        op_fail.error_message = ""
        op_fail.make_nodes.side_effect = lambda: setattr(
            ctx_fail.vessel.control, "nodes", [_make_ip_node(ctx_fail, ike)]
        )

        res_fail = maneuver.interplanetary_transfer_to(
            ctx_fail,
            "Kerbin",
            execute=True,
            wait_comms=False,
            avoid_obstruction=True,
            max_avoid_attempts=2,
        )
        self.assertIsInstance(res_fail, Failed)
        assert isinstance(res_fail, Failed)
        self.assertIn("Ike", res_fail.reason)
        self.assertEqual(op_fail.make_nodes.call_count, 2)
        # Warped once with step_s = max(7200, orb_period=9000) = 9000 s.
        mock_warp.assert_called_once()
        self.assertAlmostEqual(mock_warp.call_args.args[1], 19_000.0)
        self.assertEqual(ctx_fail.vessel.control.nodes, [])
        mock_exec.assert_not_called()

        # 4. autowarp=False while obstructed -> clears node and returns Failed without warping.
        mock_warp.reset_mock()
        mock_exec.reset_mock()
        ctx_nw = _make_ctx()
        ctx_nw.autowarp = False
        ctx_nw.sc.bodies = bodies_map
        ctx_nw.vessel.orbit = SimpleNamespace(body=duna, period=4_500.0)
        op_nw = ctx_nw.mj.maneuver_planner.operation_interplanetary_transfer
        op_nw.error_message = ""
        op_nw.make_nodes.side_effect = lambda: setattr(
            ctx_nw.vessel.control, "nodes", [_make_ip_node(ctx_nw, ike)]
        )

        res_nw = maneuver.interplanetary_transfer_to(
            ctx_nw,
            "Kerbin",
            execute=True,
            wait_comms=False,
            avoid_obstruction=True,
        )
        self.assertIsInstance(res_nw, Failed)
        assert isinstance(res_nw, Failed)
        self.assertIn("autowarp is disabled", res_nw.reason)
        mock_warp.assert_not_called()
        mock_exec.assert_not_called()
        self.assertEqual(ctx_nw.vessel.control.nodes, [])

        # 5. avoid_obstruction=False skips moon check and executes directly.
        mock_warp.reset_mock()
        mock_exec.reset_mock()
        ctx_off = _make_ctx()
        ctx_off.sc.bodies = bodies_map
        ctx_off.vessel.orbit = SimpleNamespace(body=duna, period=4_500.0)
        op_off = ctx_off.mj.maneuver_planner.operation_interplanetary_transfer
        op_off.error_message = ""
        op_off.make_nodes.side_effect = lambda: setattr(
            ctx_off.vessel.control, "nodes", [_make_ip_node(ctx_off, ike)]
        )

        res_off = maneuver.interplanetary_transfer_to(
            ctx_off,
            "Kerbin",
            execute=True,
            wait_comms=False,
            avoid_obstruction=False,
        )
        self.assertIsInstance(res_off, Ok)
        mock_warp.assert_not_called()
        mock_exec.assert_called_once()

    @patch("fsw.maneuver.time.sleep", return_value=None)
    @patch("fsw.maneuver.execute_next_node", return_value=Ok("burned"))
    def test_transfer_and_course_correction_allow_warnings_and_guard_eve_atmo_pe(
        self,
        mock_exec: MagicMock,
        _mock_sleep: MagicMock,
    ) -> None:
        sun = SimpleNamespace(name="Sun", orbit=None)
        eve = SimpleNamespace(
            name="Eve",
            orbit=SimpleNamespace(body=sun),
            has_atmosphere=True,
            atmosphere_depth=90_000.0,
        )
        gilly = SimpleNamespace(name="Gilly", orbit=SimpleNamespace(body=eve))
        bodies_map = {"Sun": sun, "Eve": eve, "Gilly": gilly}

        def _mk_node(ctx_obj, *, dv: float = 350.0, pe_m: float = 300_000.0, time_to: float = 120.0):
            node = MagicMock()
            node.delta_v = dv
            node.time_to = time_to
            node.ut = ctx_obj.sc.ut + time_to
            node.orbit = SimpleNamespace(body=eve, periapsis_altitude=pe_m, next_orbit=None)
            node.remove.side_effect = lambda: (
                ctx_obj.vessel.control.nodes.remove(node) if node in ctx_obj.vessel.control.nodes else None
            )
            return node

        # 1. transfer_to_body: MechJeb "Warning: ..." with non-empty nodes logs warning and proceeds to guards/exec.
        ctx1 = _make_ctx()
        ctx1.sc.bodies = bodies_map
        ctx1.vessel.orbit = SimpleNamespace(body=eve, period=40_000.0)
        op1 = ctx1.mj.maneuver_planner.operation_transfer
        op1.error_message = "Warning: orbit before maneuver is eccentric, transfer may be inaccurate"
        op1.make_nodes.side_effect = lambda: setattr(ctx1.vessel.control, "nodes", [_mk_node(ctx1, dv=420.0, pe_m=280_000.0)])

        res1 = maneuver.transfer_to_body(ctx1, "Gilly", execute=True, wait_comms=False, max_dv_ms=800.0)
        self.assertIsInstance(res1, Ok)
        mock_exec.assert_called_once()

        # 2. transfer_to_body: warning + non-empty node still enforces max_dv_ms guard cleanly (execute=False).
        mock_exec.reset_mock()
        ctx2 = _make_ctx()
        ctx2.sc.bodies = bodies_map
        ctx2.vessel.orbit = SimpleNamespace(body=eve, period=40_000.0)
        op2 = ctx2.mj.maneuver_planner.operation_transfer
        op2.error_message = "WARNING: high eccentricity transfer"
        op2.make_nodes.side_effect = lambda: setattr(ctx2.vessel.control, "nodes", [_mk_node(ctx2, dv=950.0, pe_m=280_000.0)])

        res2 = maneuver.transfer_to_body(ctx2, "Gilly", execute=False, wait_comms=False, max_dv_ms=800.0)
        self.assertIsInstance(res2, Failed)
        self.assertEqual(ctx2.vessel.control.nodes, [])

        # 3. transfer_to_body: warning with EMPTY nodes or non-warning error still raises RuntimeError.
        ctx3 = _make_ctx()
        ctx3.sc.bodies = bodies_map
        ctx3.vessel.orbit = SimpleNamespace(body=eve, period=40_000.0)
        op3 = ctx3.mj.maneuver_planner.operation_transfer
        op3.error_message = "Warning: could not converge"
        op3.make_nodes.side_effect = lambda: setattr(ctx3.vessel.control, "nodes", [])
        with self.assertRaises(RuntimeError):
            maneuver.transfer_to_body(ctx3, "Gilly", execute=False, wait_comms=False)

        # 4. transfer_to_body: atmosphere-periapsis guard rejects node dipping into Eve's 90 km atmo!
        mock_exec.reset_mock()
        ctx_atmo = _make_ctx()
        ctx_atmo.sc.bodies = bodies_map
        ctx_atmo.vessel.orbit = SimpleNamespace(body=eve, period=40_000.0)
        op_atmo = ctx_atmo.mj.maneuver_planner.operation_transfer
        op_atmo.error_message = ""
        op_atmo.make_nodes.side_effect = lambda: setattr(
            ctx_atmo.vessel.control, "nodes", [_mk_node(ctx_atmo, dv=350.0, pe_m=72_000.0)]
        )
        res_atmo = maneuver.transfer_to_body(ctx_atmo, "Gilly", execute=True, wait_comms=False)
        self.assertIsInstance(res_atmo, Failed)
        assert isinstance(res_atmo, Failed)
        self.assertIn("Eve atmosphere", res_atmo.reason)
        self.assertEqual(ctx_atmo.vessel.control.nodes, [])
        mock_exec.assert_not_called()

        # 5. course_correction: warning with non-empty nodes logs warning and proceeds to guards/exec.
        mock_exec.reset_mock()
        ctx_cc = _make_ctx()
        op_cc = ctx_cc.mj.maneuver_planner.operation_course_correction
        op_cc.error_message = "Warning: target orbit is inclined"
        op_cc.make_nodes.side_effect = lambda: setattr(ctx_cc.vessel.control, "nodes", [_mk_node(ctx_cc, dv=45.0)])
        res_cc = maneuver.course_correction(ctx_cc, 90.0, execute=True, wait_comms=False, max_dv_ms=300.0)
        self.assertIsInstance(res_cc, Ok)
        mock_exec.assert_called_once()

        # Non-warning course_correction error still raises RuntimeError.
        ctx_cc_err = _make_ctx()
        op_cc_err = ctx_cc_err.mj.maneuver_planner.operation_course_correction
        op_cc_err.error_message = "You must select a target."
        op_cc_err.make_nodes.side_effect = lambda: setattr(ctx_cc_err.vessel.control, "nodes", [_mk_node(ctx_cc_err, dv=45.0)])
        with self.assertRaises(RuntimeError):
            maneuver.course_correction(ctx_cc_err, 90.0, execute=False, wait_comms=False)

    @patch("fsw.maneuver.time.sleep", return_value=None)
    @patch("fsw.maneuver.play_jingle", return_value=None)
    @patch("fsw.maneuver.stage_dv_ms", return_value=2000.0)
    def test_execute_next_node_handles_mid_loop_remaining_dv_node_destroyed(
        self,
        _mock_dv: MagicMock,
        _mock_jingle: MagicMock,
        _mock_sleep: MagicMock,
    ) -> None:
        class _VanishingRemNode:
            delta_v = 100.0
            time_to = 5.0
            ut = 10_005.0

            @property
            def remaining_delta_v(self) -> float:
                raise ObjectDestroyedException("Node deleted by MechJeb")

            def remove(self) -> None:
                raise ObjectDestroyedException("Node deleted by MechJeb")

        ctx = _make_ctx()
        node = _VanishingRemNode()
        ctx.vessel.thrust = 0.0
        ctx.vessel.control.nodes = [node]

        exec_states = iter([True, False])

        class _Planner:
            autowarp = True
            lead_time = 3.0
            kill_roll_rotation = True

            @property
            def executing_node(self) -> bool:
                return next(exec_states)

            def execute_next_node(self) -> None:
                pass

        ctx.mj.maneuver_planner = _Planner()
        res = maneuver.execute_next_node(ctx, wait_comms=False)
        self.assertIsInstance(res, Ok)

    @patch("fsw.maneuver.time.sleep", return_value=None)
    @patch("fsw.maneuver.play_jingle", return_value=None)
    @patch("fsw.maneuver.stage_dv_ms", return_value=2000.0)
    def test_execute_next_node_handles_mid_loop_time_to_node_destroyed_without_false_burnout(
        self,
        _mock_dv: MagicMock,
        _mock_jingle: MagicMock,
        _mock_sleep: MagicMock,
    ) -> None:
        class _VanishingTimeToNode:
            delta_v = 200.0
            ut = 10_005.0

            def __init__(self) -> None:
                self._rem_calls = 0
                self._time_to_calls = 0

            @property
            def remaining_delta_v(self) -> float:
                self._rem_calls += 1
                return 150.0 if self._rem_calls == 1 else 10.0

            @property
            def time_to(self) -> float:
                self._time_to_calls += 1
                if self._time_to_calls == 1:
                    return 5.0
                raise ObjectDestroyedException("Node deleted by MechJeb")

            def remove(self) -> None:
                pass

        ctx = _make_ctx()
        node = _VanishingTimeToNode()

        # First loop tick burns (sets burn_started=True); subsequent ticks span > 6.0 s with zero thrust
        # and rem > 3.0 m/s while node.time_to raises ObjectDestroyedException — must not return BurnedOut.
        tick = {"n": 0}
        mono_values = [0.0, 0.0, 3.0, 7.0, 10.0, 10.0]
        mono_idx = {"i": 0}

        def _next_mono() -> float:
            val = mono_values[min(mono_idx["i"], len(mono_values) - 1)]
            mono_idx["i"] += 1
            return val

        class _Vessel(MagicMock):
            @property
            def thrust(self) -> float:
                return 100.0 if tick["n"] == 1 else 0.0

        vessel = _Vessel()
        vessel.name = "Test Vessel"
        vessel.parts.engines = [SimpleNamespace(active=True, has_fuel=True)]
        vessel.control.throttle = 0.0
        vessel.control.nodes = [node]
        ctx.vessel = vessel

        class _Planner:
            autowarp = True
            lead_time = 3.0
            kill_roll_rotation = True

            @property
            def executing_node(self) -> bool:
                tick["n"] += 1
                if tick["n"] > 4:
                    ctx.vessel.control.nodes = []
                    return False
                return True

            def execute_next_node(self) -> None:
                pass

            def abort_node_execution(self) -> None:
                raise AssertionError("abort_node_execution should not be called on vanished node")

        ctx.mj.maneuver_planner = _Planner()

        with patch("fsw.maneuver.time.monotonic", side_effect=_next_mono):
            res = maneuver.execute_next_node(ctx, wait_comms=False)

        self.assertIsInstance(res, Ok)
        self.assertGreaterEqual(node._time_to_calls, 2)

    @patch("fsw.maneuver.play_jingle", return_value=None)
    @patch("fsw.maneuver.stage_dv_ms", return_value=2000.0)
    def test_execute_next_node_post_loop_and_clear_nodes_handle_object_destroyed(
        self,
        _mock_dv: MagicMock,
        _mock_jingle: MagicMock,
    ) -> None:
        class _PostLoopVanishedNode:
            delta_v = 120.0
            time_to = 5.0
            ut = 10_005.0

            def __init__(self) -> None:
                self.remove_called = False

            @property
            def remaining_delta_v(self) -> float:
                raise ObjectDestroyedException("Node deleted by MechJeb")

            def remove(self) -> None:
                self.remove_called = True
                raise ObjectDestroyedException("Node already removed")

        ctx = _make_ctx()
        node = _PostLoopVanishedNode()
        ctx.vessel.control.nodes = [node]
        ctx.mj.maneuver_planner.executing_node = False

        res = maneuver.execute_next_node(ctx, wait_comms=False)
        self.assertIsInstance(res, Ok)
        self.assertTrue(node.remove_called)

        # Direct clear_nodes skips vanished nodes and still removes remaining valid nodes.
        ctx_clear = _make_ctx()
        vanished = MagicMock()
        vanished.remove.side_effect = ObjectDestroyedException("Already gone")
        live = MagicMock()
        ctx_clear.vessel.control.nodes = [vanished, live]

        maneuver.clear_nodes(ctx_clear)
        vanished.remove.assert_called_once()
        live.remove.assert_called_once()

    @patch("fsw.maneuver.play_jingle", return_value=None)
    @patch("fsw.maneuver.stage_dv_ms", return_value=2000.0)
    def test_node_helpers_propagate_non_object_destroyed_exceptions(
        self,
        _mock_dv: MagicMock,
        _mock_jingle: MagicMock,
    ) -> None:
        class _BrokenNode:
            delta_v = 100.0
            time_to = 5.0
            ut = 10_005.0

            @property
            def remaining_delta_v(self) -> float:
                raise RuntimeError("unexpected RPC failure")

            def remove(self) -> None:
                raise RuntimeError("unexpected remove failure")

        broken = _BrokenNode()
        with self.assertRaisesRegex(RuntimeError, "unexpected RPC failure"):
            maneuver._read_node_float(broken, "remaining_delta_v", 0.0)

        ctx = _make_ctx()
        ctx.vessel.control.nodes = [broken]
        ctx.mj.maneuver_planner.executing_node = False
        with self.assertRaisesRegex(RuntimeError, "unexpected RPC failure"):
            maneuver.execute_next_node(ctx, wait_comms=False)

        with self.assertRaisesRegex(RuntimeError, "unexpected remove failure"):
            maneuver.clear_nodes(ctx)


class TestConnection(unittest.TestCase):
    def test_stage_dv_ms_falls_through_when_current_stage_is_zero(self) -> None:
        ctx = _make_ctx()
        ctx.conn.kerbal_engineer_redux.available = True
        ctx.vessel.control.current_stage = 3
        ctx.conn.kerbal_engineer_redux.stages.return_value = [
            SimpleNamespace(number=0, delta_v=1850.0, total_delta_v=3090.0),
            SimpleNamespace(number=2, delta_v=1240.0, total_delta_v=3090.0),
            SimpleNamespace(number=3, delta_v=0.0, total_delta_v=3090.0),
        ]

        # Active Descent Terriers in stage 2 while current_stage=3 (decoupled EnginePlate2, 0.0 dV) -> returns 1240.0.
        desc_eng = SimpleNamespace(active=True, part=SimpleNamespace(stage=2))
        asc_eng = SimpleNamespace(active=False, part=SimpleNamespace(stage=0))
        ctx.vessel.parts.engines = [desc_eng, asc_eng]
        self.assertAlmostEqual(connection.stage_dv_ms(ctx, total=False), 1240.0)

        # Active Ascent Terrier in stage 0 while current_stage=3 -> prefers active engine stage (1850.0).
        desc_eng.active = False
        asc_eng.active = True
        self.assertAlmostEqual(connection.stage_dv_ms(ctx, total=False), 1850.0)

        # No active engines while current_stage=3 is 0.0 -> falls back to highest-numbered non-zero stage (1240.0).
        asc_eng.active = False
        self.assertAlmostEqual(connection.stage_dv_ms(ctx, total=False), 1240.0)

        # Normal case: current_stage=2 has positive dV -> returns directly.
        ctx.vessel.control.current_stage = 2
        self.assertAlmostEqual(connection.stage_dv_ms(ctx, total=False), 1240.0)

        # All-zero stages return 0.0 cleanly.
        ctx.conn.kerbal_engineer_redux.stages.return_value = [
            SimpleNamespace(number=2, delta_v=0.0, total_delta_v=0.0),
            SimpleNamespace(number=3, delta_v=0.0, total_delta_v=0.0),
        ]
        self.assertEqual(connection.stage_dv_ms(ctx, total=False), 0.0)

        # Dry active stage must return 0.0 and NEVER fall through to an unrelated inactive lower stage.
        ctx.vessel.control.current_stage = 3
        ctx.conn.kerbal_engineer_redux.stages.return_value = [
            SimpleNamespace(number=2, delta_v=580.0, total_delta_v=580.0),
            SimpleNamespace(number=3, delta_v=0.0, total_delta_v=580.0),
        ]
        terrier_dry = SimpleNamespace(active=True, part=SimpleNamespace(stage=3))
        ant_off = SimpleNamespace(active=False, part=SimpleNamespace(stage=2))
        ctx.vessel.parts.engines = [terrier_dry, ant_off]
        self.assertEqual(connection.stage_dv_ms(ctx, total=False), 0.0)

    def test_stage_dv_mechjeb_primary_stock_fallback_and_ker_fallback(self) -> None:
        # 1. MechJeb stage_stats primary: multi-segment stage summed, 1 RPC snapshot, no fallthrough on dry stage.
        class _CountingMJ:
            def __init__(self, vacuum, atmosphere=()):
                self.available = True
                self.ready = True
                self.calls = 0
                self._stats = SimpleNamespace(ut=1000.0, vacuum=list(vacuum), atmosphere=list(atmosphere))

            @property
            def stage_stats(self):
                self.calls += 1
                return self._stats

        ctx = _make_ctx()
        ctx.vessel.control.current_stage = 3
        mj = _CountingMJ(
            vacuum=[
                SimpleNamespace(stage=2, delta_v=580.0),
                SimpleNamespace(stage=3, delta_v=400.0),
                SimpleNamespace(stage=3, delta_v=621.4),
            ],
            atmosphere=[
                SimpleNamespace(stage=2, delta_v=410.0),
                SimpleNamespace(stage=3, delta_v=850.0),
            ],
        )
        ctx.conn.mech_jeb = mj
        ctx.mj = mj
        # Misleading KER values must be ignored when MechJeb stage_stats is ready.
        ctx.conn.kerbal_engineer_redux.available = True
        ctx.conn.kerbal_engineer_redux.stages.return_value = [
            SimpleNamespace(number=3, delta_v=9999.0, total_delta_v=9999.0),
        ]

        snap = connection.stage_dv_snapshot(ctx)
        self.assertIsNotNone(snap)
        assert snap is not None
        self.assertAlmostEqual(snap[0], 1021.4, places=1)
        self.assertAlmostEqual(snap[1], 1601.4, places=1)
        self.assertEqual(mj.calls, 1)

        # stage_dv_ms(total=False) and stage_dv_ms(total=True) each do 1 RPC.
        self.assertAlmostEqual(connection.stage_dv_ms(ctx, total=False), 1021.4, places=1)
        self.assertAlmostEqual(connection.stage_dv_ms(ctx, total=True), 1601.4, places=1)
        self.assertEqual(mj.calls, 3)

        # atmo=True reads stats.atmosphere; atmo=False reads stats.vacuum.
        snap_atmo = connection.stage_dv_snapshot(ctx, atmo=True)
        self.assertEqual(snap_atmo, (850.0, 1260.0))

        # Aphrodite 1 burnout invariant: dry active stage (stage 3 = 0.0 or absent) MUST return 0.0, NEVER 580.0!
        mj_zero = _CountingMJ(
            vacuum=[
                SimpleNamespace(stage=2, delta_v=580.0),
                SimpleNamespace(stage=3, delta_v=0.0),
            ],
        )
        ctx.conn.mech_jeb = mj_zero
        ctx.mj = mj_zero
        self.assertEqual(connection.stage_dv_snapshot(ctx), (0.0, 580.0))
        self.assertEqual(connection.stage_dv_ms(ctx, total=False), 0.0)
        self.assertAlmostEqual(connection.stage_dv_ms(ctx, total=True), 580.0)

        mj_absent = _CountingMJ(vacuum=[SimpleNamespace(stage=2, delta_v=580.0)])
        ctx.conn.mech_jeb = mj_absent
        ctx.mj = mj_absent
        self.assertEqual(connection.stage_dv_snapshot(ctx), (0.0, 580.0))
        self.assertEqual(connection.stage_dv_ms(ctx, total=False), 0.0)
        self.assertAlmostEqual(connection.stage_dv_ms(ctx, total=True), 580.0)

        # 2. Stock VesselDeltaV fallback when MechJeb is unavailable/not ready and delta_v_ready is True.
        ctx_stock = _make_ctx()
        ctx_stock.conn.mech_jeb.available = False
        ctx_stock.conn.mech_jeb.ready = False
        ctx_stock.mj.available = False
        ctx_stock.mj.ready = False
        ctx_stock.vessel.delta_v_ready = True
        ctx_stock.vessel.vacuum_delta_v = 1601.4
        ctx_stock.vessel.delta_v = 1260.0
        ctx_stock.vessel.control.current_stage = 3
        ctx_stock.vessel.stages = [
            SimpleNamespace(number=2, vacuum_delta_v=580.0, delta_v=410.0),
            SimpleNamespace(number=3, vacuum_delta_v=1021.4, delta_v=850.0),
        ]
        self.assertEqual(connection.stage_dv_snapshot(ctx_stock), (1021.4, 1601.4))
        self.assertEqual(connection.stage_dv_snapshot(ctx_stock, atmo=True), (850.0, 1260.0))
        self.assertAlmostEqual(connection.stage_dv_ms(ctx_stock, total=False), 1021.4, places=1)
        self.assertAlmostEqual(connection.stage_dv_ms(ctx_stock, total=True), 1601.4, places=1)

        # Stock fallback also enforces no-fallthrough when current_stage is empty/absent.
        ctx_stock.vessel.stages = [SimpleNamespace(number=2, vacuum_delta_v=580.0, delta_v=410.0)]
        ctx_stock.vessel.vacuum_delta_v = 580.0
        self.assertEqual(connection.stage_dv_ms(ctx_stock, total=False), 0.0)
        self.assertAlmostEqual(connection.stage_dv_ms(ctx_stock, total=True), 580.0)

        # When delta_v_ready is False, skips Stock and falls through to KER fallback.
        ctx_stock.vessel.delta_v_ready = False
        ctx_stock.conn.kerbal_engineer_redux.available = True
        ctx_stock.conn.kerbal_engineer_redux.stages.return_value = [
            SimpleNamespace(number=2, delta_v=580.0, total_delta_v=1600.0),
            SimpleNamespace(number=3, delta_v=1021.0, total_delta_v=1600.0),
        ]
        self.assertEqual(connection.stage_dv_snapshot(ctx_stock), (1021.0, 1600.0))
        self.assertAlmostEqual(connection.stage_dv_ms(ctx_stock, total=False), 1021.0)
        self.assertAlmostEqual(connection.stage_dv_ms(ctx_stock, total=True), 1600.0)

        # 3. pre_launch StageCount off-by-one: current_stage == 5 while next burn is stage 4 (cur - 1), zero part walks.
        ctx_pad = _make_ctx()
        ctx_pad.vessel.situation = SimpleNamespace(name="pre_launch")
        ctx_pad.vessel.control.current_stage = 5
        mj_pad = _CountingMJ(
            vacuum=[
                SimpleNamespace(stage=2, delta_v=2100.0),
                SimpleNamespace(stage=4, delta_v=2000.0),
            ],
        )
        ctx_pad.conn.mech_jeb = mj_pad
        ctx_pad.mj = mj_pad
        self.assertEqual(connection.stage_dv_snapshot(ctx_pad), (2000.0, 4100.0))
        self.assertAlmostEqual(connection.stage_dv_ms(ctx_pad, total=False), 2000.0)
        self.assertEqual(mj_pad.calls, 2)

        # Stock fallback on pre_launch also resolves cur - 1.
        ctx_pad_stock = _make_ctx()
        ctx_pad_stock.conn.mech_jeb.available = False
        ctx_pad_stock.conn.mech_jeb.ready = False
        ctx_pad_stock.mj.available = False
        ctx_pad_stock.mj.ready = False
        ctx_pad_stock.vessel.situation = SimpleNamespace(name="pre_launch")
        ctx_pad_stock.vessel.control.current_stage = 5
        ctx_pad_stock.vessel.delta_v_ready = True
        ctx_pad_stock.vessel.vacuum_delta_v = 4100.0
        ctx_pad_stock.vessel.stages = [
            SimpleNamespace(number=2, vacuum_delta_v=2100.0),
            SimpleNamespace(number=4, vacuum_delta_v=2000.0),
        ]
        self.assertEqual(connection.stage_dv_snapshot(ctx_pad_stock), (2000.0, 4100.0))

        # 4. Stock fallback arm_stage() mismatch (active engine in stage 2 while cur=3 absent) + dry-stage invariant.
        ctx_arm = _make_ctx()
        ctx_arm.conn.mech_jeb.available = False
        ctx_arm.conn.mech_jeb.ready = False
        ctx_arm.mj.available = False
        ctx_arm.mj.ready = False
        ctx_arm.vessel.situation = SimpleNamespace(name="orbiting")
        ctx_arm.vessel.control.current_stage = 3
        ctx_arm.vessel.delta_v_ready = True
        ctx_arm.vessel.vacuum_delta_v = 3090.0
        ctx_arm.vessel.stages = [
            SimpleNamespace(number=0, vacuum_delta_v=1850.0),
            SimpleNamespace(number=2, vacuum_delta_v=1240.0),
        ]
        ctx_arm.vessel.parts.engines = [
            SimpleNamespace(active=True, part=SimpleNamespace(stage=2)),
            SimpleNamespace(active=False, part=SimpleNamespace(stage=0)),
        ]
        self.assertEqual(connection.stage_dv_snapshot(ctx_arm), (1240.0, 3090.0))
        self.assertAlmostEqual(connection.stage_dv_ms(ctx_arm, total=False), 1240.0)

        # Dry active engine in stage 3 while stage 2 has 580 m/s MUST return 0.0 (both cur absent and cur == 0.0).
        ctx_arm.vessel.stages = [SimpleNamespace(number=2, vacuum_delta_v=580.0)]
        ctx_arm.vessel.vacuum_delta_v = 580.0
        ctx_arm.vessel.parts.engines = [
            SimpleNamespace(active=True, part=SimpleNamespace(stage=3)),
            SimpleNamespace(active=False, part=SimpleNamespace(stage=2)),
        ]
        self.assertEqual(connection.stage_dv_ms(ctx_arm, total=False), 0.0)
        ctx_arm.vessel.stages = [
            SimpleNamespace(number=2, vacuum_delta_v=580.0),
            SimpleNamespace(number=3, vacuum_delta_v=0.0),
        ]
        self.assertEqual(connection.stage_dv_ms(ctx_arm, total=False), 0.0)

        # 5. Air-breathing jet: 0 vacuum dV in atmosphere reuses stats.atmosphere in the SAME 1 RPC; stays 0.0 in orbit!
        ctx_jet = _make_ctx()
        ctx_jet.vessel.control.current_stage = 0
        ctx_jet.vessel.orbit.body.has_atmosphere = True
        ctx_jet.vessel.situation = SimpleNamespace(name="flying")
        mj_jet = _CountingMJ(
            vacuum=[],
            atmosphere=[SimpleNamespace(stage=0, delta_v=12500.0)],
        )
        ctx_jet.conn.mech_jeb = mj_jet
        ctx_jet.mj = mj_jet
        self.assertEqual(connection.stage_dv_snapshot(ctx_jet), (12500.0, 12500.0))
        self.assertEqual(mj_jet.calls, 1)

        # Same vessel in orbit (vacuum) MUST NOT leak sea-level jet dV!
        ctx_jet.vessel.situation = SimpleNamespace(name="orbiting")
        self.assertEqual(connection.stage_dv_snapshot(ctx_jet), (0.0, 0.0))
        self.assertEqual(mj_jet.calls, 2)

    def test_execute_next_node_preburn_dv_guard_with_mechjeb_stage_stats(self) -> None:
        def _make_mj_burn_ctx(vacuum_segs, *, cur_stage: int = 3, terrier_active: bool = True):
            ctx = _make_ctx()
            ctx.vessel.control.current_stage = cur_stage
            terrier = SimpleNamespace(active=terrier_active, part=SimpleNamespace(stage=3))
            ctx.vessel.parts.engines = [terrier]
            ctx.conn.mech_jeb.available = True
            ctx.conn.mech_jeb.ready = True
            ctx.conn.mech_jeb.stage_stats = SimpleNamespace(ut=1000.0, vacuum=list(vacuum_segs), atmosphere=[])
            ctx.mj.available = True
            ctx.mj.ready = True
            ctx.mj.stage_stats = ctx.conn.mech_jeb.stage_stats
            ctx.mj.utilities.staging = SimpleNamespace(enabled=False, autostage_limit=0)
            ctx.mj.maneuver_planner.executing_node = False
            return ctx

        # 1. Aborts 1,100 m/s burn pre-ignition when active stage has 1,021.4 m/s (vs 1,601.4 m/s total).
        ctx_burn = _make_mj_burn_ctx([
            SimpleNamespace(stage=2, delta_v=580.0),
            SimpleNamespace(stage=3, delta_v=1021.4),
        ])
        node = MagicMock()
        node.delta_v = 1100.0
        node.ut = ctx_burn.sc.ut + 60.0
        node.time_to = 60.0
        ctx_burn.vessel.control.nodes = [node]
        with patch("fsw.maneuver.play_jingle", return_value=None):
            res = maneuver.execute_next_node(ctx_burn, wait_comms=False)
        self.assertIsInstance(res, BurnedOut)
        node.remove.assert_called_once()
        ctx_burn.mj.maneuver_planner.execute_next_node.assert_not_called()

        # 2. Aborts pre-ignition when active stage is completely dry (0.0 m/s vs 580 m/s lower stage).
        ctx_dry = _make_mj_burn_ctx([SimpleNamespace(stage=2, delta_v=580.0)])
        node_dry = MagicMock()
        node_dry.delta_v = 200.0
        node_dry.ut = ctx_dry.sc.ut + 60.0
        node_dry.time_to = 60.0
        ctx_dry.vessel.control.nodes = [node_dry]
        with patch("fsw.maneuver.play_jingle", return_value=None):
            res_dry = maneuver.execute_next_node(ctx_dry, wait_comms=False)
        self.assertIsInstance(res_dry, BurnedOut)
        node_dry.remove.assert_called_once()
        ctx_dry.mj.maneuver_planner.execute_next_node.assert_not_called()

        # 3. Falls back to total dV when MechJeb autostaging is enabled and current_stage > autostage_limit.
        ctx_auto = _make_mj_burn_ctx([
            SimpleNamespace(stage=2, delta_v=580.0),
            SimpleNamespace(stage=3, delta_v=1021.4),
        ], cur_stage=3)
        ctx_auto.mj.utilities.staging = SimpleNamespace(enabled=True, autostage_limit=2)
        node_auto = MagicMock()
        node_auto.delta_v = 1100.0
        node_auto.remaining_delta_v = 0.0
        node_auto.ut = ctx_auto.sc.ut + 60.0
        node_auto.time_to = 60.0
        ctx_auto.vessel.control.nodes = [node_auto]
        with patch("fsw.maneuver.play_jingle", return_value=None):
            res_auto = maneuver.execute_next_node(ctx_auto, wait_comms=False)
        self.assertIsInstance(res_auto, Ok)
        ctx_auto.mj.maneuver_planner.execute_next_node.assert_called_once()

        # 4. Once current_stage == autostage_limit, active-stage guard still aborts 1,100 m/s burn.
        ctx_lim = _make_mj_burn_ctx([
            SimpleNamespace(stage=2, delta_v=1021.4),
            SimpleNamespace(stage=0, delta_v=580.0),
        ], cur_stage=2)
        ctx_lim.mj.utilities.staging = SimpleNamespace(enabled=True, autostage_limit=2)
        node_lim = MagicMock()
        node_lim.delta_v = 1100.0
        node_lim.ut = ctx_lim.sc.ut + 60.0
        node_lim.time_to = 60.0
        ctx_lim.vessel.control.nodes = [node_lim]
        with patch("fsw.maneuver.play_jingle", return_value=None):
            res_lim = maneuver.execute_next_node(ctx_lim, wait_comms=False)
        self.assertIsInstance(res_lim, BurnedOut)
        ctx_lim.mj.maneuver_planner.execute_next_node.assert_not_called()

    def test_recorder_sample_uses_single_stage_stats_rpc_and_never_walks_parts(self) -> None:
        import io
        import json

        from fsw.recorder import FlightRecorder

        class _StrictParts:
            root = SimpleNamespace(skin_temperature=310.0)

            @property
            def all(self):
                raise AssertionError("FlightRecorder.sample() must never walk vessel.parts.all")

            @property
            def modules(self):
                raise AssertionError("FlightRecorder.sample() must never walk .modules")

            @property
            def engines(self):
                raise AssertionError("FlightRecorder.sample() must never walk vessel.parts.engines when MechJeb is ready")

        class _CountingMJ:
            def __init__(self, vacuum, atmosphere):
                self.available = True
                self.ready = True
                self.calls = 0
                self._stats = SimpleNamespace(ut=1000.0, vacuum=list(vacuum), atmosphere=list(atmosphere))

            @property
            def stage_stats(self):
                self.calls += 1
                return self._stats

        body = SimpleNamespace(
            name="Kerbin",
            has_atmosphere=True,
            atmosphere_depth=70_000.0,
            equatorial_radius=600_000.0,
            reference_frame=object(),
        )
        orbit = SimpleNamespace(
            body=body,
            apoapsis_altitude=100_000.0,
            periapsis_altitude=95_000.0,
            semi_major_axis=697_500.0,
            eccentricity=0.003,
            inclination=0.0,
            longitude_of_ascending_node=0.0,
            argument_of_periapsis=0.0,
            mean_anomaly=0.0,
            true_anomaly=0.0,
            speed=2246.0,
        )
        flt = SimpleNamespace(
            latitude=0.0,
            longitude=-74.5,
            mean_altitude=98_000.0,
            surface_altitude=98_000.0,
            speed=2246.0,
            vertical_speed=0.0,
            horizontal_speed=2246.0,
            pitch=0.0,
            heading=90.0,
            roll=0.0,
            equivalent_air_speed=0.0,
            mach=0.0,
            dynamic_pressure=0.0,
            angle_of_attack=0.0,
            g_force=0.0,
            total_air_temperature=300.0,
        )
        res = SimpleNamespace(amount=lambda _n: 100.0, max=lambda _n: 200.0)
        vessel = SimpleNamespace(
            name="Aphrodite 1",
            situation=SimpleNamespace(name="orbiting"),
            thrust=0.0,
            orbit=orbit,
            flight=lambda _frame=None: flt,
            control=SimpleNamespace(current_stage=3, throttle=0.0, gear=False),
            resources=res,
            parts=_StrictParts(),
            biome="Shores",
        )
        # Active stage 3 is empty (0.0 m/s), lower stage 2 has 580.0 m/s:
        # recorder must read stage_stats STRICTLY ONCE and still record 580.0 m/s total fallback!
        mj = _CountingMJ(
            vacuum=[SimpleNamespace(stage=2, delta_v=580.0)],
            atmosphere=[SimpleNamespace(stage=3, delta_v=2400.0)],
        )
        sc = SimpleNamespace(ut=1000.0, rails_warp_factor=0, physics_warp_factor=0, target_vessel=None, target_docking_port=None)
        ctx = SimpleNamespace(sc=sc, conn=SimpleNamespace(mech_jeb=mj), mj=mj, vessel=vessel)

        buf = io.StringIO()
        rec = FlightRecorder("single-rpc-test", enabled=True)
        rec._fh = buf
        rec._ut0 = 1000.0
        self.assertTrue(rec.sample(ctx, "coast", force=True, now_wall=10.0))
        self.assertEqual(mj.calls, 1)
        row = json.loads(buf.getvalue().strip().splitlines()[-1])
        self.assertEqual(row["dv"], 580.0)

        # Aircraft phase reads stats.atmosphere in 1 RPC (still zero part walks).
        sc.ut = 1005.0
        self.assertTrue(rec.sample(ctx, "cruise", force=True, now_wall=15.0))
        self.assertEqual(mj.calls, 2)
        row_aero = json.loads(buf.getvalue().strip().splitlines()[-1])
        self.assertEqual(row_aero["dv"], 2400.0)

        # SSTO (kind="aircraft") in 100 km orbit (in_atmo=False) reads .vacuum, NOT sea-level .atmosphere!
        rec_ssto = FlightRecorder("ssto-orbit-test", enabled=True)
        buf_ssto = io.StringIO()
        rec_ssto._fh = buf_ssto
        rec_ssto._ut0 = 1000.0
        rec_ssto.kind = "aircraft"
        sc.ut = 1010.0
        flt.mean_altitude = 100_000.0
        self.assertTrue(rec_ssto.sample(ctx, "coast", force=True, now_wall=20.0))
        self.assertEqual(mj.calls, 3)
        row_ssto_orb = json.loads(buf_ssto.getvalue().strip().splitlines()[-1])
        self.assertEqual(row_ssto_orb["dv"], 580.0)

        # Same SSTO (kind="aircraft") inside Kerbin atmosphere (in_atmo=True) reads .atmosphere!
        sc.ut = 1015.0
        flt.mean_altitude = 12_000.0
        self.assertTrue(rec_ssto.sample(ctx, "ascent", force=True, now_wall=25.0))
        self.assertEqual(mj.calls, 4)
        row_ssto_atmo = json.loads(buf_ssto.getvalue().strip().splitlines()[-1])
        self.assertEqual(row_ssto_atmo["dv"], 2400.0)


class TestCraft(unittest.TestCase):
    def _make_craft(self, stages: list[str] | None = None) -> tuple[Craft, MagicMock, MagicMock]:
        ctx = _make_ctx()
        mission_obj = MagicMock()
        mission_obj.ctx = ctx
        mission_obj.dry_run = False
        return Craft(mission_obj, stages=stages), ctx, mission_obj

    def test_stage_number(self) -> None:
        c, _, _ = self._make_craft(stages=["s1", "s2", "fairing", "payload"])
        self.assertEqual(c.stage_number("s1"), 3)
        self.assertEqual(c.stage_number("S2"), 2)
        self.assertEqual(c.stage_number("fairing"), 1)
        self.assertEqual(c.stage_number("payload"), 0)
        self.assertEqual(c.stage_number(2), 2)
        self.assertIsNone(c.stage_number(None))
        with self.assertRaises(ValueError):
            c.stage_number("nonexistent")

    def test_require_vessel_forbid_station(self) -> None:
        for vname, vtype in [
            ("Hestia 1", "ship"),
            ("Hestia 2 Resupply Station", "ship"),
            ("Minmus Orbital Outpost", "station"),
        ]:
            with self.subTest(vessel=vname, vtype=vtype):
                c, ctx, m = self._make_craft()
                ctx.vessel.name = vname
                ctx.vessel.type.name = vtype
                ctx.vessel.parts.with_name.return_value = []
                with self.assertRaises(MissionAbort):
                    c.require_vessel(forbid_station=True)
                m.disarm_all.assert_called_once()

        # Non-station vessel with matching part & crew count passes
        c_ok, ctx_ok, _ = self._make_craft()
        ctx_ok.vessel.name = "Athena 3"
        ctx_ok.vessel.type.name = "ship"
        ctx_ok.vessel.crew = ["Jeb", "Bill"]
        ctx_ok.vessel.parts.with_name.side_effect = lambda name: [MagicMock()] if name == "mk1-3pod" else []
        c_ok.require_vessel(part_name="mk1-3pod", min_crew=1, max_crew=3, forbid_station=True)

    def test_log_status_milestone_and_dry_run(self) -> None:
        from fsw import craft as fsw_craft

        c, ctx, m = self._make_craft()
        ctx.vessel.mass = 95_400.0
        ctx.vessel.orbit.body.name = "Kerbin"
        ctx.vessel.situation = SimpleNamespace(name="orbiting")
        ctx.vessel.flight.return_value = SimpleNamespace(mean_altitude=100_400.0)
        res_map = {"LiquidFuel": 1200.4, "Oxidizer": 0.0}

        def _amt(name: str) -> float:
            if name not in res_map:
                raise KeyError(name)
            return res_map[name]

        ctx.vessel.resources.amount.side_effect = _amt

        with (
            patch("fsw.craft.stage_dv_ms", return_value=420.0),
            self.assertLogs(fsw_craft.log, level="INFO") as cm,
        ):
            c.log_status("Orbit arrival")

        self.assertEqual(
            cm.records[0].getMessage(),
            "Orbit arrival: mass=95.4 t | LF=1200 | Ox=0 | MP=0 | dV=420 m/s | orbiting @ Kerbin (100.4 km)",
        )

        # Dry-run logs cleanly without touching vessel telemetry
        m.dry_run = True
        with self.assertLogs(fsw_craft.log, level="INFO") as cm_dry:
            c.log_status("Orbit arrival")
        self.assertEqual(cm_dry.records[0].getMessage(), "Orbit arrival: [dry-run]")

    @patch("fsw.craft.play_jingle", return_value=None)
    @patch("fsw.craft.time.sleep", return_value=None)
    def test_decouple_part_and_neighbor_filter(
        self,
        _mock_sleep: MagicMock,
        _mock_jingle: MagicMock,
    ) -> None:
        c, ctx, _ = self._make_craft()
        dec1 = MagicMock(decoupled=False)
        p1 = SimpleNamespace(
            name="Decoupler.1",
            title="TD-12",
            decoupler=dec1,
            parent=SimpleNamespace(name="fuelTank"),
            children=[SimpleNamespace(name="otherPart")],
            modules=[],
        )
        dec2 = MagicMock(decoupled=False)
        p2 = SimpleNamespace(
            name="Decoupler.1",
            title="TD-12 Upper",
            decoupler=dec2,
            parent=SimpleNamespace(name="payloadCore"),
            children=[],
            modules=[],
        )
        ctx.vessel.parts.with_name.return_value = [p1, p2]

        fired = c.decouple_part("Decoupler.1", neighbor_name="payloadCore", settle_s=0.0)
        self.assertTrue(fired)
        dec1.decouple.assert_not_called()
        dec2.decouple.assert_called_once()

        # PAW fallback when part.decoupler is None
        ev_dec = MagicMock(gui_name="Decouple", active=True)
        p3 = SimpleNamespace(
            name="Decoupler.1",
            title="TD-12 PAW",
            decoupler=None,
            parent=None,
            children=[],
            modules=[SimpleNamespace(name="ModuleDecouple", event_list=[ev_dec])],
        )
        ctx.vessel.parts.with_name.return_value = [p3]
        self.assertTrue(c.decouple_part("Decoupler.1", settle_s=0.0))
        ev_dec.trigger.assert_called_once()

    @patch("fsw.craft.time.sleep", return_value=None)
    def test_disable_docking_crossfeed(self, _mock_sleep: MagicMock) -> None:
        c, ctx, _ = self._make_craft()
        ev_disable = MagicMock(gui_name="Disable Crossfeed", active=True)
        ev_inactive = MagicMock(gui_name="Disable Crossfeed", active=False)
        ev_other = MagicMock(gui_name="Control From Here", active=True)

        dp1 = SimpleNamespace(
            part=SimpleNamespace(
                title="Clamp-O-Tron 1",
                modules=[SimpleNamespace(name="ModuleDockingNode", event_list=[ev_other, ev_disable])],
            )
        )
        dp2 = SimpleNamespace(
            part=SimpleNamespace(
                title="Clamp-O-Tron 2",
                modules=[SimpleNamespace(name="ModuleDockingNode", event_list=[ev_inactive])],
            )
        )
        ctx.vessel.parts.docking_ports = [dp1, dp2]

        changed = c.disable_docking_crossfeed()
        self.assertEqual(changed, 1)
        ev_disable.trigger.assert_called_once()
        ev_inactive.trigger.assert_not_called()
        ev_other.trigger.assert_not_called()


class TestScience(unittest.TestCase):
    @patch("fsw.science.time.sleep", return_value=None)
    def test_run_science_collect_does_not_dump_when_container_missing(self, _mock_sleep: MagicMock) -> None:
        ctx = _make_ctx()
        subj = SimpleNamespace(title="Temperature Scan from Space", science_cap=10.0, science=0.0, is_complete=False)
        exp = MagicMock()
        exp.name = "temperatureScan"
        exp.title = "2HOT Thermometer"
        exp.inoperable = False
        exp.has_data = False
        exp.available = True
        exp.deployed = False
        exp.science_subject = subj
        exp.data = [SimpleNamespace(science_value=8.0, transmit_value=4.0)]

        def _run_exp() -> None:
            exp.has_data = True

        exp.run.side_effect = _run_exp
        ctx.vessel.parts.experiments = [exp]
        ctx.vessel.parts.all = []  # No ModuleScienceContainer -> collect_all_science returns 0

        results = science.run_science(ctx, experiments=(science.THERMOMETER,), on_data=science.COLLECT)
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0].status, "recorded")
        self.assertTrue(exp.has_data)
        exp.dump.assert_not_called()
        exp.reset.assert_not_called()

    def _make_container_part(
        self,
        name: str,
        title: str,
        *,
        stored: int = 0,
        crew_capacity: int = 0,
        has_cmd: bool = False,
        has_lab: bool = False,
        on_collect=None,
    ):
        act = MagicMock(name="CollectAllAction", gui_name="Collect All")
        act.name = "CollectAllAction"
        act.gui_name = "Collect All"
        fld = SimpleNamespace(name="status", gui_name="Status", value=f"{stored} experiments")
        if on_collect is not None:
            def _set_act(val: bool) -> None:
                if val:
                    on_collect(fld)
            type(act).activated = property(lambda _s: False, lambda _s, v: _set_act(v))
        c_mod = SimpleNamespace(
            name="ModuleScienceContainer",
            action_list=[act],
            event_list=[],
            field_list=[fld],
        )
        mods = [c_mod]
        if has_cmd:
            mods.append(SimpleNamespace(name="ModuleCommand"))
        if has_lab:
            mods.append(SimpleNamespace(name="ModuleScienceLab"))
        part = SimpleNamespace(
            name=name,
            title=title,
            crew_capacity=crew_capacity,
            crew=[],
            modules=mods,
        )
        return part, act, fld

    def test_list_science_containers_classifies_probe_stack_small_as_probe_not_box(self) -> None:
        import fsw

        self.assertEqual(fsw.MAGNETOMETER, "magnetometer")
        self.assertEqual(science.MAGNETOMETER, "magnetometer")

        box1, _, _ = self._make_container_part("ScienceBox", "ESU #1", stored=3)
        box2, _, _ = self._make_container_part("restock-sciencebox-stack-1", "ReStock ESU", stored=1)
        probe, _, _ = self._make_container_part("probeStackSmall", "RC-001S", stored=0, crew_capacity=0, has_cmd=True)
        pod, _, _ = self._make_container_part("mk4cockpit-1", "Mk4 Cockpit", stored=5, crew_capacity=4, has_cmd=True)
        lab, _, _ = self._make_container_part("Large_Crewed_Lab", "MPL-LG-2", stored=2, crew_capacity=2, has_lab=True)

        vessel = SimpleNamespace(parts=SimpleNamespace(all=[box1, box2, probe, pod, lab], docking_ports=[]))
        listed = science.list_science_containers(vessel)
        by_name = {c.name: (c.role, c.stored_count) for c in listed}
        self.assertEqual(by_name["ScienceBox"], ("box", 3))
        self.assertEqual(by_name["restock-sciencebox-stack-1"], ("box", 1))
        self.assertEqual(by_name["probeStackSmall"], ("probe", 0))
        self.assertEqual(by_name["mk4cockpit-1"], ("pod", 5))
        self.assertEqual(by_name["Large_Crewed_Lab"], ("lab", 2))

    @patch("fsw.science.time.sleep", return_value=None)
    def test_collect_all_science_guards_docked_and_passive_pod_drain(self, _mock_sleep: MagicMock) -> None:
        box_hits: list[str] = []
        pod_hits: list[str] = []
        probe_hits: list[str] = []

        box, _, _ = self._make_container_part("ScienceBox", "ESU #1", stored=0, on_collect=lambda _f: box_hits.append("box"))
        pod, _, pod_fld = self._make_container_part(
            "mk4cockpit-1", "Mk4 Cockpit", stored=7, crew_capacity=4, has_cmd=True, on_collect=lambda _f: pod_hits.append("pod")
        )
        probe, _, _ = self._make_container_part(
            "probeStackSmall", "RC-001S", stored=0, crew_capacity=0, has_cmd=True, on_collect=lambda _f: probe_hits.append("probe")
        )
        dp = SimpleNamespace(state=SimpleNamespace(name="docked"))
        vessel = SimpleNamespace(parts=SimpleNamespace(all=[box, pod, probe], docking_ports=[dp]))

        # 1. Docked vessel blocked when allow_docked=False.
        self.assertEqual(science.collect_all_science(vessel), 0)
        self.assertEqual(box_hits, [])

        # 2. Undocked, but cockpit holds 7 stored experiments -> passive pod drain guard blocks!
        dp.state = SimpleNamespace(name="ready")
        self.assertEqual(science.collect_all_science(vessel), 0)
        self.assertEqual(box_hits, [])

        # 3. With allow_pod_drain=True, ONLY active ScienceBox triggers (pod & probe NEVER triggered).
        self.assertEqual(science.collect_all_science(vessel, allow_pod_drain=True), 1)
        self.assertEqual(box_hits, ["box"])
        self.assertEqual(pod_hits, [])
        self.assertEqual(probe_hits, [])

        # 4. Docked with allow_docked=True and empty passive pod succeeds.
        box_hits.clear()
        dp.state = SimpleNamespace(name="docked")
        pod_fld.value = "0 experiments"
        self.assertEqual(science.collect_all_science(vessel, allow_docked=True), 1)
        self.assertEqual(box_hits, ["box"])

    @patch("fsw.science.time.sleep", return_value=None)
    def test_run_science_shielded_skip_deployable_poll_and_two_box_copies_swap(self, _mock_sleep: MagicMock) -> None:
        ctx = _make_ctx()
        ctx.vessel.parts.docking_ports = []

        # 1. Shielded experiment skipped without calling exp.run(); Magnetometer with ModuleDeployablePart polls > 100 steps.
        subj_sh = SimpleNamespace(title="Atmo Scan", science_cap=10.0, science=0.0, is_complete=False)
        exp_sh = MagicMock()
        exp_sh.name = science.ATMOSPHERE
        exp_sh.title = "Atmosphere Fluid Spectro-Variometer"
        exp_sh.inoperable = False
        exp_sh.has_data = False
        exp_sh.available = True
        exp_sh.deployed = False
        exp_sh.science_subject = subj_sh
        exp_sh.part = SimpleNamespace(name="sensorAtmosphere", shielded=True, modules=[])

        subj_mag = SimpleNamespace(title="Magnetometer Report", science_cap=20.0, science=0.0, is_complete=False)
        mag_polls = {"n": 0}

        class _SlowMagExp:
            name = science.MAGNETOMETER
            title = "Magnetometer Boom"
            inoperable = False
            available = True
            deployed = False
            science_subject = subj_mag
            data = [SimpleNamespace(science_value=18.0, transmit_value=18.0)]
            part = SimpleNamespace(
                name="magnetometer",
                shielded=False,
                modules=[SimpleNamespace(name="ModuleDeployablePart")],
            )

            def __init__(self) -> None:
                self._started = False
                self._collected = False

            def run(self) -> None:
                self._started = True

            @property
            def has_data(self) -> bool:
                if not self._started or self._collected:
                    return False
                mag_polls["n"] += 1
                # Magnetometer finishes deploying at poll 130 (~6.5 s > 5.0 s default, < 10.0 s extended).
                return mag_polls["n"] >= 130

        exp_mag = _SlowMagExp()
        ctx.vessel.parts.experiments = [exp_sh, exp_mag]
        ctx.vessel.parts.all = []

        res_sh_mag = science.run_science(ctx, experiments=(science.ATMOSPHERE, science.MAGNETOMETER), on_data=science.KEEP)
        exp_sh.run.assert_not_called()
        self.assertEqual([r.status for r in res_sh_mag], ["shielded", "recorded"])
        self.assertGreaterEqual(mag_polls["n"], 130)

        # 2. copies=2 with 1 box warns & falls back to 1 pass.
        box_calls: list[int] = []
        subj_t = SimpleNamespace(title="Temp Scan", science_cap=10.0, science=0.0, is_complete=False)
        exp_t = MagicMock()
        exp_t.name = science.THERMOMETER
        exp_t.title = "2HOT Thermometer"
        exp_t.inoperable = False
        exp_t.has_data = False
        exp_t.available = True
        exp_t.deployed = False
        exp_t.science_subject = subj_t
        exp_t.data = [SimpleNamespace(science_value=8.0, transmit_value=4.0)]
        exp_t.part = SimpleNamespace(name="sensorThermometer", shielded=False, modules=[])
        exp_t.run.side_effect = lambda: setattr(exp_t, "has_data", True)

        def _collect_b1(_fld) -> None:
            box_calls.append(0)
            exp_t.has_data = False

        box1, _, _ = self._make_container_part("ScienceBox", "ESU #1", stored=0, on_collect=_collect_b1)
        ctx.vessel.parts.experiments = [exp_t]
        ctx.vessel.parts.all = [box1]
        res_fallback = science.run_science(ctx, experiments=(science.THERMOMETER,), on_data=science.COLLECT, copies=2)
        self.assertEqual(len(res_fallback), 1)
        self.assertEqual(exp_t.run.call_count, 1)
        self.assertEqual(box_calls, [0])

        # 3. copies=2 with 2 boxes: Pass 1 -> box[0], Pass 2 -> box[1] (simulates KSP ESU #2 ping-pong leaving
        #    sensor data) -> automatically re-triggers box[0]!
        exp_t.run.reset_mock()
        exp_t.has_data = False
        box_calls.clear()
        box1_has = {"copy": False}

        def _swap_b0(_fld) -> None:
            box_calls.append(0)
            exp_t.has_data = False
            box1_has["copy"] = True

        def _swap_b1(_fld) -> None:
            box_calls.append(1)
            # KSP quirk: ESU #2 pulls from ESU #1 first, leaving Copy #2 on exp_t!
            if box1_has["copy"]:
                box1_has["copy"] = False
            else:
                exp_t.has_data = False

        sbox0, _, _ = self._make_container_part("ScienceBox", "ESU #1", stored=0, on_collect=_swap_b0)
        sbox1, _, _ = self._make_container_part("ScienceBox", "ESU #2", stored=0, on_collect=_swap_b1)
        ctx.vessel.parts.all = [sbox0, sbox1]

        res_dual = science.run_science(ctx, experiments=(science.THERMOMETER,), on_data=science.COLLECT, copies=2)
        self.assertEqual(len(res_dual), 2)
        self.assertEqual(exp_t.run.call_count, 2)
        self.assertEqual(box_calls, [0, 1, 0])
        self.assertFalse(exp_t.has_data)

    @patch("fsw.science.time.sleep", return_value=None)
    def test_run_science_copies_2_non_rerunnable_and_pass1_duplicate_edge(self, _mock_sleep: MagicMock) -> None:
        ctx = _make_ctx()
        ctx.vessel.parts.docking_ports = []

        def _make_oneshot(exp_name: str, title: str, subj_title: str) -> MagicMock:
            e = MagicMock()
            e.name = exp_name
            e.title = title
            e.inoperable = False
            e.has_data = False
            e.available = True
            e.deployed = False
            e.rerunnable = False
            e.science_subject = SimpleNamespace(title=subj_title, science_cap=20.0, science=0.0, is_complete=False)
            e.data = [SimpleNamespace(science_value=12.0, transmit_value=4.0)]
            e.part = SimpleNamespace(name=exp_name, shielded=False, modules=[])

            def _fire() -> None:
                e.has_data = True
                e.deployed = True

            e.run.side_effect = _fire
            return e

        # 1. Single 1x Goo (rerunnable=False) with copies=2: Pass 1 runs & collects (Goo becomes inoperable),
        #    Pass 2 cleanly skips inoperable Goo and returns 1 recorded copy without error.
        goo_solo = _make_oneshot(science.GOO, "Mystery Goo #1", "Mystery Goo from Mun")
        b_calls: list[int] = []

        def _collect_solo(idx: int) -> None:
            b_calls.append(idx)
            if goo_solo.has_data:
                goo_solo.has_data = False
                goo_solo.inoperable = True

        sb0, _, _ = self._make_container_part("ScienceBox", "ESU #1", stored=0, on_collect=lambda _f: _collect_solo(0))
        sb1, _, _ = self._make_container_part("ScienceBox", "ESU #2", stored=0, on_collect=lambda _f: _collect_solo(1))
        ctx.vessel.parts.experiments = [goo_solo]
        ctx.vessel.parts.all = [sb0, sb1]

        res_1goo = science.run_science(ctx, experiments=(science.GOO,), on_data=science.COLLECT, copies=2)
        self.assertEqual([r.status for r in res_1goo], ["recorded"])
        self.assertEqual(goo_solo.run.call_count, 1)
        self.assertTrue(goo_solo.inoperable)
        self.assertEqual(b_calls, [0])

        # 2. 2x Goo + 2x Science Jr. (rerunnable=False) with copies=2: Pass 1 fires #1 -> box[0],
        #    Pass 2 fires fresh #2 -> box[1] (with KSP ping-pong re-triggering box[0]) -> 4 copies total.
        goo1 = _make_oneshot(science.GOO, "Mystery Goo #1", "Mystery Goo from Mun")
        goo2 = _make_oneshot(science.GOO, "Mystery Goo #2", "Mystery Goo from Mun")
        mat1 = _make_oneshot(science.MATERIALS, "Science Jr #1", "Materials Study from Mun")
        mat2 = _make_oneshot(science.MATERIALS, "Science Jr #2", "Materials Study from Mun")
        all_oneshots = [goo1, goo2, mat1, mat2]
        b_calls.clear()
        box0_set: set[str] = set()
        box1_set: set[str] = set()

        def _collect_pair_b0(_f) -> None:
            b_calls.append(0)
            for e in all_oneshots:
                if e.has_data and e.name not in box0_set:
                    box0_set.add(e.name)
                    e.has_data = False
                    e.inoperable = True

        def _collect_pair_b1(_f) -> None:
            b_calls.append(1)
            # Simulate KSP ESU #2 pulling from ESU #1 first (leaving Pass 2 sensor data for re-trigger of box[0]).
            for s in list(box0_set):
                if s not in box1_set:
                    box1_set.add(s)
                    box0_set.remove(s)

        pb0, _, _ = self._make_container_part("ScienceBox", "ESU #1", stored=0, on_collect=_collect_pair_b0)
        pb1, _, _ = self._make_container_part("ScienceBox", "ESU #2", stored=0, on_collect=_collect_pair_b1)
        ctx.vessel.parts.experiments = all_oneshots
        ctx.vessel.parts.all = [pb0, pb1]

        res_2pair = science.run_science(
            ctx, experiments=(science.GOO, science.MATERIALS), on_data=science.COLLECT, copies=2
        )
        self.assertEqual(len(res_2pair), 4)
        self.assertTrue(all(e.run.call_count == 1 for e in all_oneshots))
        self.assertEqual(b_calls, [0, 1, 0])
        self.assertEqual(box0_set, {science.GOO, science.MATERIALS})
        self.assertEqual(box1_set, {science.GOO, science.MATERIALS})
        self.assertTrue(all(not e.has_data and e.inoperable for e in all_oneshots))

        # 3. Duplicate-on-Pass-1 edge: box[0] ALREADY holds subject S, box[1] does not.
        #    Pass 1 leaves data on sensor after box[0]; Pass 2 MUST still trigger box[1] so Copy 2 lands cleanly!
        exp_dup = MagicMock()
        exp_dup.name = science.THERMOMETER
        exp_dup.title = "2HOT Thermometer"
        exp_dup.inoperable = False
        exp_dup.has_data = False
        exp_dup.available = True
        exp_dup.deployed = False
        exp_dup.science_subject = SimpleNamespace(title="Temp Scan", science_cap=10.0, science=0.0, is_complete=False)
        exp_dup.data = [SimpleNamespace(science_value=8.0, transmit_value=4.0)]
        exp_dup.part = SimpleNamespace(name="sensorThermometer", shielded=False, modules=[])
        exp_dup.run.side_effect = lambda: setattr(exp_dup, "has_data", True)

        dup_calls: list[int] = []
        dup_b0: set[str] = {"Temp Scan"}  # Already present in box[0]!
        dup_b1: set[str] = set()          # Missing from box[1]!

        def _dup_collect_b0(_f) -> None:
            dup_calls.append(0)
            if exp_dup.has_data and "Temp Scan" not in dup_b0:
                dup_b0.add("Temp Scan")
                exp_dup.has_data = False

        def _dup_collect_b1(_f) -> None:
            dup_calls.append(1)
            if exp_dup.has_data and "Temp Scan" not in dup_b1:
                dup_b1.add("Temp Scan")
                exp_dup.has_data = False

        db0, _, _ = self._make_container_part("ScienceBox", "ESU #1", stored=1, on_collect=_dup_collect_b0)
        db1, _, _ = self._make_container_part("ScienceBox", "ESU #2", stored=0, on_collect=_dup_collect_b1)
        ctx.vessel.parts.experiments = [exp_dup]
        ctx.vessel.parts.all = [db0, db1]

        res_dup = science.run_science(ctx, experiments=(science.THERMOMETER,), on_data=science.COLLECT, copies=2)
        self.assertEqual(len(res_dup), 1)
        self.assertEqual(dup_calls, [0, 1])
        self.assertEqual(dup_b0, {"Temp Scan"})
        self.assertEqual(dup_b1, {"Temp Scan"})
        self.assertFalse(exp_dup.has_data)

    def test_ground_track_predictor_polar_circular_and_eccentric_westward_drift(self) -> None:
        from fsw import pdg

        # Mun parameters in KSP left-handed frame (+X=0E, +Y=North, +Z=90E).
        r_mun = 200_000.0
        mu_mun = 6.5138398e10
        rot_period = 138_984.38
        rot_speed = (2.0 * math.pi) / rot_period
        rot_deg_s = math.degrees(rot_speed)

        # 1. 88 deg polar circular orbit at 80 km with non-zero sidereal prime-meridian offset.
        a_circ = r_mun + 80_000.0
        v_circ = math.sqrt(mu_mun / a_circ)
        inc_rad = math.radians(88.0)
        r0_circ = (a_circ, 0.0, 0.0)
        v0_circ = (0.0, v_circ * math.sin(inc_rad), v_circ * math.cos(inc_rad))
        lon_x0 = 137.4
        t0 = 10_000.0

        pred_c = science._GroundTrackPredictor.from_state(
            epoch_ut=t0,
            r0=r0_circ,
            v0=v0_circ,
            mu=mu_mun,
            rot_speed=rot_speed,
            lon_x_deg=lon_x0,
            lon_sign=1.0,
            lat_sign=1.0,
        )
        assert pred_c is not None
        period_c = 2.0 * math.pi * math.sqrt((a_circ ** 3) / mu_mun)
        self.assertAlmostEqual(pred_c.period, period_c, places=6)

        # Epoch match
        lat0, lon0 = pred_c.lat_lon_at(t0)
        self.assertAlmostEqual(lat0, 0.0, places=6)
        self.assertAlmostEqual(lon0, lon_x0, places=6)

        # Quarter orbit -> northern apex (+88 deg lat) + westward Mun rotation drift
        lat_q, lon_q = pred_c.lat_lon_at(t0 + 0.25 * period_c)
        self.assertAlmostEqual(lat_q, 88.0, places=5)
        self.assertAlmostEqual(lon_q, geo.wrap_deg(lon_x0 + 90.0 - rot_deg_s * 0.25 * period_c), places=5)

        # Multi-orbit ascending node crossings shift strictly westward by rot_deg_s * k * period
        for k in (1, 5, 27):
            lat_k, lon_k = pred_c.lat_lon_at(t0 + k * period_c)
            self.assertAlmostEqual(lat_k, 0.0, places=5)
            expected_lon = geo.wrap_deg(lon_x0 - rot_deg_s * k * period_c)
            self.assertAlmostEqual(geo.wrap_deg(lon_k - expected_lon), 0.0, places=5)

        # Cross-check rotation sign directly against fsw/pdg.py::rotate_around_omega (lon_x0 = 0 frame).
        pred_zero = science._GroundTrackPredictor.from_state(
            epoch_ut=t0,
            r0=r0_circ,
            v0=v0_circ,
            mu=mu_mun,
            rot_speed=rot_speed,
            lon_x_deg=0.0,
        )
        assert pred_zero is not None
        omega_vec = (0.0, -rot_speed, 0.0)
        for dt in (123.0, 910.0, 4_200.0, 21_500.0):
            r_nr = pred_zero.position_at(t0 + dt)
            r_bf = pdg.rotate_around_omega(r_nr, omega_vec, -dt)
            lat_ref = math.degrees(math.asin(max(-1.0, min(1.0, r_bf[1] / pdg.norm(r_bf)))))
            lon_ref = math.degrees(math.atan2(r_bf[2], r_bf[0]))
            lat_p, lon_p = pred_zero.lat_lon_at(t0 + dt)
            self.assertAlmostEqual(lat_p, lat_ref, places=6)
            self.assertAlmostEqual(geo.wrap_deg(lon_p - lon_ref), 0.0, places=6)

        # 2. Eccentric inclined orbit (e=0.25, inc=60 deg) starting off-periapsis (nu0=40 deg).
        a_ecc = 320_000.0
        ecc = 0.25
        inc_e = math.radians(60.0)
        p_slr = a_ecc * (1.0 - ecc * ecc)
        nu0 = math.radians(40.0)
        r_nu0 = p_slr / (1.0 + ecc * math.cos(nu0))
        # Perifocal unit vectors in KSP frame: P=(1,0,0), Q=(0, sin(i), cos(i))
        p_hat = (1.0, 0.0, 0.0)
        q_hat = (0.0, math.sin(inc_e), math.cos(inc_e))
        x_pf0 = r_nu0 * math.cos(nu0)
        y_pf0 = r_nu0 * math.sin(nu0)
        v_scale = math.sqrt(mu_mun / p_slr)
        vx_pf0 = -v_scale * math.sin(nu0)
        vy_pf0 = v_scale * (ecc + math.cos(nu0))
        r0_ecc = tuple(x_pf0 * p_hat[i] + y_pf0 * q_hat[i] for i in range(3))
        v0_ecc = tuple(vx_pf0 * p_hat[i] + vy_pf0 * q_hat[i] for i in range(3))

        pred_e = science._GroundTrackPredictor.from_state(
            epoch_ut=t0,
            r0=r0_ecc,
            v0=v0_ecc,
            mu=mu_mun,
            rot_speed=rot_speed,
            lon_x_deg=-25.0,
        )
        assert pred_e is not None
        self.assertAlmostEqual(pred_e.a, a_ecc, places=3)
        self.assertAlmostEqual(pred_e.e, ecc, places=7)
        # Epoch position exact
        r_check = pred_e.position_at(t0)
        for i in range(3):
            self.assertAlmostEqual(r_check[i], r0_ecc[i], places=3)
        # Time from epoch back to periapsis (-m0 / n) -> next periapsis & apoapsis radii exact
        t_pe = t0 + (2.0 * math.pi - pred_e.m0) / pred_e.n
        t_ap = t_pe + 0.5 * pred_e.period
        self.assertAlmostEqual(pdg.norm(pred_e.position_at(t_pe)), a_ecc * (1.0 - ecc), places=3)
        self.assertAlmostEqual(pdg.norm(pred_e.position_at(t_ap)), a_ecc * (1.0 + ecc), places=3)
        # Apoapsis is at (-P_hat) -> lat=0, lon = wrap(-25 + 180 - rot_deg_s * (t_ap - t0))
        lat_ap, lon_ap = pred_e.lat_lon_at(t_ap)
        self.assertAlmostEqual(lat_ap, 0.0, places=5)
        self.assertAlmostEqual(
            geo.wrap_deg(lon_ap - geo.wrap_deg(-25.0 + 180.0 - rot_deg_s * (t_ap - t0))),
            0.0,
            places=5,
        )

    def _make_predictive_sweep_harness(
        self,
        *,
        biome_map,
        live_biome_override=None,
        complete_biomes: set[str] | None = None,
        all_biomes: set[str] | None = None,
        lon_x0: float = 35.0,
    ):
        """Build a realistic Mun 80 km polar-orbit mock with live UT progression and dual ScienceBoxes."""
        r_mun = 200_000.0
        mu_mun = 6.5138398e10
        rot_period = 138_984.38
        rot_speed = (2.0 * math.pi) / rot_period
        a = r_mun + 80_000.0
        v_circ = math.sqrt(mu_mun / a)
        inc_rad = math.radians(88.0)
        period = 2.0 * math.pi * math.sqrt((a ** 3) / mu_mun)
        t0 = 20_000.0

        r0_nr = (a, 0.0, 0.0)
        v0_nr = (0.0, v_circ * math.sin(inc_rad), v_circ * math.cos(inc_rad))
        truth = science._GroundTrackPredictor.from_state(
            epoch_ut=t0,
            r0=r0_nr,
            v0=v0_nr,
            mu=mu_mun,
            rot_speed=rot_speed,
            lon_x_deg=lon_x0,
        )
        assert truth is not None

        ctx = _make_ctx()
        clock = {"ut": t0}
        warp_targets: list[float] = []

        type(ctx.sc).ut = property(lambda _s: clock["ut"])

        def _do_warp_to(final_ut: float) -> None:
            warp_targets.append(float(final_ut))
            clock["ut"] = max(clock["ut"], float(final_ut))

        ctx.sc.warp_to.side_effect = _do_warp_to

        nr_frame = "mun_nr"
        srf_frame = "mun_srf"
        body = MagicMock()
        body.name = "Mun"
        body.has_atmosphere = False
        body.atmosphere_depth = 0.0
        body.equatorial_radius = r_mun
        body.gravitational_parameter = mu_mun
        body.rotational_speed = rot_speed
        body.non_rotating_reference_frame = nr_frame
        body.reference_frame = srf_frame
        if all_biomes is not None:
            body.biomes = set(all_biomes)
        else:
            body.biomes = None

        def _lat_at(pos, _rf) -> float:
            rm = math.sqrt(pos[0] ** 2 + pos[1] ** 2 + pos[2] ** 2)
            return math.degrees(math.asin(max(-1.0, min(1.0, pos[1] / max(1e-9, rm)))))

        def _lon_at(pos, rf) -> float:
            base = math.degrees(math.atan2(pos[2], pos[0]))
            if rf == nr_frame:
                return geo.wrap_deg(lon_x0 + base - math.degrees(rot_speed) * (clock["ut"] - t0))
            return geo.wrap_deg(base)

        body.latitude_at_position.side_effect = _lat_at
        body.longitude_at_position.side_effect = _lon_at
        body.biome_at.side_effect = biome_map

        orbit = MagicMock()
        orbit.body = body
        orbit.semi_major_axis = a
        orbit.eccentricity = 0.0
        orbit.period = period

        def _pos_at(ut: float, rf):
            p_nr = truth.position_at(ut)
            if rf == nr_frame:
                return p_nr
            # Rotate into body-fixed srf_frame at ut
            lat, lon = truth.lat_lon_at(ut)
            rm = math.sqrt(p_nr[0] ** 2 + p_nr[1] ** 2 + p_nr[2] ** 2)
            cl = math.cos(math.radians(lat))
            return (
                rm * cl * math.cos(math.radians(lon)),
                rm * math.sin(math.radians(lat)),
                rm * cl * math.sin(math.radians(lon)),
            )

        orbit.position_at.side_effect = _pos_at
        orbit.velocity_at.side_effect = lambda _ut, _rf: v0_nr

        ctx.vessel.orbit = orbit
        ctx.vessel.flight.return_value = SimpleNamespace(mean_altitude=80_000.0)

        def _current_biome() -> str:
            if live_biome_override is not None:
                return live_biome_override(clock["ut"], truth)
            lat, lon = truth.lat_lon_at(clock["ut"])
            return biome_map(lat, lon)

        type(ctx.vessel).biome = property(lambda _s: _current_biome())

        done_set = set(complete_biomes or ())

        class _LiveGravioli:
            name = science.GRAVIOLI
            title = "GRAVMAX"
            inoperable = False
            available = True
            deployed = False
            has_data = False
            part = SimpleNamespace(name="sensorGravimeter", shielded=False, modules=[])

            @property
            def science_subject(self):
                b = _current_biome()
                is_done = b in done_set
                return SimpleNamespace(
                    id=f"gravityScan@MunInSpaceHigh{b}",
                    title=f"Gravity Scan from Space high over Mun's {b}",
                    science_cap=88.0,
                    science=88.0 if is_done else 0.0,
                    is_complete=is_done,
                )

            @property
            def data(self):
                return [SimpleNamespace(science_value=88.0, transmit_value=35.0)]

            def run(self) -> None:
                self.has_data = True

            def dump(self) -> None:
                self.has_data = False

        grav = _LiveGravioli()
        box_store = [set(), set()]

        def _collect_box(idx: int) -> None:
            b = _current_biome()
            if idx == 1 and grav.has_data and b in box_store[0] and b not in box_store[1]:
                # Simulate KSP ESU #2 ping-pong pulling from ESU #1 first
                box_store[1].add(b)
                box_store[0].remove(b)
            elif grav.has_data and b not in box_store[idx]:
                box_store[idx].add(b)
                grav.has_data = False

        sb0, _, _ = self._make_container_part("ScienceBox", "ESU #1", stored=0, on_collect=lambda _f: _collect_box(0))
        sb1, _, _ = self._make_container_part("ScienceBox", "ESU #2", stored=0, on_collect=lambda _f: _collect_box(1))
        ctx.vessel.parts.experiments = [grav]
        ctx.vessel.parts.all = [sb0, sb1]
        ctx.vessel.parts.docking_ports = []

        return ctx, truth, clock, warp_targets, box_store, period

    def test_sweep_orbital_science_predictive_warps_to_narrow_biome_copies_2_and_skips_complete(self) -> None:
        # Midlands (already complete at start) -> Highlands -> narrow Canyons (~18 s wide) -> East Crater (on orbit 2).
        def _biome_map(lat: float, lon: float) -> str:
            if 25.0 <= lat <= 55.0:
                return "Highlands"
            if -22.0 <= lat <= -19.5:
                return "Canyons"
            # East Crater sits west of orbit 1's descending track so it is only crossed after ~1 orbit of Mun spin.
            if -65.0 <= lat <= -40.0 and -152.0 <= lon <= -145.0:
                return "East Crater"
            return "Midlands"

        ctx, truth, clock, warp_targets, box_store, period = self._make_predictive_sweep_harness(
            biome_map=_biome_map,
            complete_biomes={"Midlands"},
            all_biomes={"Midlands", "Highlands", "Canyons", "East Crater", "Poles"},
            lon_x0=35.0,
        )

        # Compute exact ground-truth first crossing UTs for each fresh biome (1 s resolution).
        t0 = clock["ut"]
        expected_entries: dict[str, float] = {}
        for sec in range(1, int(3.0 * period)):
            b = _biome_map(*truth.lat_lon_at(t0 + sec))
            if b != "Midlands" and b not in expected_entries:
                expected_entries[b] = t0 + sec
        self.assertEqual(set(expected_entries.keys()), {"Highlands", "Canyons", "East Crater"})

        def _sleep_advance(dt: float) -> None:
            # Advance UT during 1x coasting (0.2 s polls -> +1.0 s UT step for fast test execution).
            if dt <= 0.25:
                clock["ut"] += 1.0

        with (
            patch("fsw.science.time.sleep", side_effect=_sleep_advance),
            patch("fsw.science.warp.hold") as mock_hold,
        ):
            results = science.sweep_orbital_science(
                ctx,
                experiments=(science.GRAVIOLI,),
                on_data=science.COLLECT,
                min_science=1.0,
                target_count=4,  # 1 already-complete (Midlands) + 3 fresh (Highlands, Canyons, East Crater)
                max_orbits=5.0,
                warp_factor=4,
                copies=2,
            )

        # Slow constant-warp polling must NOT be used in predictive mode.
        mock_hold.assert_not_called()

        # Exactly 3 warp_to calls — one per fresh unvisited biome, never re-visiting Midlands.
        ordered_expected = sorted(expected_entries.items(), key=lambda kv: kv[1])
        self.assertEqual(len(warp_targets), 3)
        for idx, (bname, true_entry_ut) in enumerate(ordered_expected):
            # warp_to targets entry_ut - 5.0 with <= 2 s bisection error.
            self.assertAlmostEqual(warp_targets[idx], true_entry_ut - 5.0, delta=3.0, msg=f"mismatch for {bname}")

        # copies=2 -> 2 recorded results per fresh biome (6 total), and both ESUs hold all 3 fresh biomes!
        self.assertEqual(len(results), 6)
        self.assertEqual(box_store[0], {"Highlands", "Canyons", "East Crater"})
        self.assertEqual(box_store[1], {"Highlands", "Canyons", "East Crater"})
        # Early exit right after target_count=4 hit (well before 5-orbit limit).
        self.assertLess(clock["ut"] - t0, 2.5 * period)

    def test_sweep_orbital_science_predictive_miss_advances_without_infinite_loop_and_fallback_works(self) -> None:
        # 1. Missed predicted biome: predictor predicts Canyons on orbit 1, but live vessel stays in Midlands
        #    (simulates minor drift grazing a narrow edge), while Farside Basin arrives cleanly later.
        def _biome_map(lat: float, _lon: float) -> str:
            if 20.0 <= lat <= 22.5:
                return "Canyons"
            if -55.0 <= lat <= -35.0:
                return "Farside Basin"
            return "Midlands"

        def _live_biome(ut: float, truth) -> str:
            b = _biome_map(*truth.lat_lon_at(ut))
            # Vessel grazes past Canyons without ever entering it; Farside Basin enters normally.
            return "Midlands" if b == "Canyons" else b

        ctx, _truth, clock, warp_targets, box_store, _period = self._make_predictive_sweep_harness(
            biome_map=_biome_map,
            live_biome_override=_live_biome,
            complete_biomes={"Midlands"},
            all_biomes={"Midlands", "Canyons", "Farside Basin"},
        )

        def _sleep_advance(dt: float) -> None:
            if dt <= 0.25:
                clock["ut"] += 1.0

        with (
            patch("fsw.science.time.sleep", side_effect=_sleep_advance),
            patch("fsw.science.warp.hold") as mock_hold,
        ):
            results = science.sweep_orbital_science(
                ctx,
                experiments=(science.GRAVIOLI,),
                on_data=science.COLLECT,
                min_science=1.0,
                target_count=3,
                max_orbits=1.2,
                copies=1,
            )

        mock_hold.assert_not_called()
        # Caught Farside Basin despite missing Canyons, and never re-warped to the same Canyons UT twice!
        self.assertEqual(len(results), 1)
        self.assertEqual(box_store[0], {"Farside Basin"})
        # Strictly increasing warp targets (zero stuck/repeated UT infinite loop).
        for prev_ut, next_ut in zip(warp_targets, warp_targets[1:]):
            self.assertGreater(next_ut, prev_ut + 25.0)

        # 2. Backwards-compatible fallback to polling loop when predictive APIs are absent (legacy bare mock).
        ctx_fb = _make_ctx()
        fb_clock = {"ut": 1000.0}
        type(ctx_fb.sc).ut = property(lambda _s: fb_clock["ut"])
        ctx_fb.vessel.orbit.period = 2000.0
        ctx_fb.vessel.orbit.body.name = "Mun"
        ctx_fb.vessel.orbit.body.has_atmosphere = False
        ctx_fb.vessel.orbit.body.biome_at = None  # No predictive API
        ctx_fb.vessel.flight.return_value = SimpleNamespace(mean_altitude=50_000.0)
        type(ctx_fb.vessel).biome = property(lambda _s: "Highlands" if fb_clock["ut"] >= 1050.0 else "Midlands")

        exp_fb = MagicMock()
        exp_fb.name = science.GRAVIOLI
        exp_fb.title = "GRAVMAX"
        exp_fb.inoperable = False
        exp_fb.has_data = False
        exp_fb.available = True
        exp_fb.deployed = False
        exp_fb.part = SimpleNamespace(name="sensorGravimeter", shielded=False, modules=[])
        exp_fb.data = [SimpleNamespace(science_value=40.0, transmit_value=20.0)]
        exp_fb.run.side_effect = lambda: setattr(exp_fb, "has_data", True)
        type(exp_fb).science_subject = property(
            lambda _s: SimpleNamespace(
                id=f"gravityScan@Mun{ctx_fb.vessel.biome}",
                title=f"Gravity Scan {ctx_fb.vessel.biome}",
                science_cap=40.0,
                science=40.0 if ctx_fb.vessel.biome == "Midlands" else 0.0,
                is_complete=ctx_fb.vessel.biome == "Midlands",
            )
        )
        sb_fb, _, _ = self._make_container_part(
            "ScienceBox", "ESU #1", stored=0, on_collect=lambda _f: setattr(exp_fb, "has_data", False)
        )
        ctx_fb.vessel.parts.experiments = [exp_fb]
        ctx_fb.vessel.parts.all = [sb_fb]
        ctx_fb.vessel.parts.docking_ports = []

        hold_calls: list[int] = []

        def _fake_hold(_ctx, rails: int = 0, physics: int = 0) -> None:
            hold_calls.append(rails)
            fb_clock["ut"] += 30.0

        with (
            patch("fsw.science.time.sleep", return_value=None),
            patch("fsw.science.warp.hold", side_effect=_fake_hold),
        ):
            res_fb = science.sweep_orbital_science(
                ctx_fb,
                experiments=(science.GRAVIOLI,),
                on_data=science.COLLECT,
                target_count=2,
                max_orbits=1.0,
                warp_factor=3,
            )

        self.assertEqual(len(res_fb), 1)
        self.assertTrue(hold_calls and all(r == 3 for r in hold_calls))
        ctx_fb.sc.warp_to.assert_not_called()


class TestRendezvous(unittest.TestCase):
    @patch("fsw.rendezvous.time.sleep", return_value=None)
    def test_dock_with_target_returns_failed_on_connection_error(self, _mock_sleep: MagicMock) -> None:
        ctx = _make_ctx()
        ready = SimpleNamespace(name="ready")
        docked = SimpleNamespace(name="docked")
        ctx.sc.DockingPortState.ready = ready
        ctx.sc.DockingPortState.docked = docked

        my_port = MagicMock(state=ready)
        tgt_port = MagicMock(state=ready)
        target = MagicMock()
        target.name = "Hestia 1"
        target.parts.all = [1, 2, 3]
        tgt_port.part.vessel = target

        ctx.vessel.parts.all = [1, 2]
        ctx.vessel.parts.controlling.docking_port = my_port
        ctx.sc.target_docking_port = tgt_port
        ctx.mj.target_controller.normal_target_exists = True
        ctx.mj.docking_autopilot.enabled = True

        with patch("fsw.rendezvous.relative_state", side_effect=krpc.error.ConnectionError("socket closed")):
            res = rendezvous.dock_with_target(ctx, target, wait_comms=False, my_port=my_port, tgt_port=tgt_port)

        self.assertIsInstance(res, Failed)
        assert isinstance(res, Failed)
        self.assertIn("connection lost", res.reason.lower())

    @patch("fsw.rendezvous.time.sleep", return_value=None)
    def test_undock_fails_safely_on_ambiguous_multi_port_dock(self, _mock_sleep: MagicMock) -> None:
        ctx = _make_ctx()
        docked = SimpleNamespace(name="docked")
        ctx.sc.DockingPortState.docked = docked

        p1 = MagicMock(state=docked, part=SimpleNamespace(name="dockingPort2", title="Port A"))
        p2 = MagicMock(state=docked, part=SimpleNamespace(name="dockingPort3", title="Port B"))
        ctx.vessel.parts.docking_ports = [p1, p2]
        ctx.vessel.parts.rcs = []

        res_amb = rendezvous.undock(ctx, settle_s=0.0, backaway_s=0.0)
        self.assertIsInstance(res_amb, Failed)
        assert isinstance(res_amb, Failed)
        self.assertIn("Multiple docked ports", res_amb.reason)
        p1.undock.assert_not_called()
        p2.undock.assert_not_called()

        # Specifying part_name disambiguates cleanly
        res_ok = rendezvous.undock(ctx, settle_s=0.0, backaway_s=0.0, part_name="dockingPort3")
        self.assertIsInstance(res_ok, Ok)
        p1.undock.assert_not_called()
        p2.undock.assert_called_once()

    @patch("fsw.rendezvous.time.sleep", return_value=None)
    def test_rendezvous_with_target_early_standoff_exits_cleanly_at_560m(self, _mock_sleep: MagicMock) -> None:
        ctx = _make_ctx()
        target = MagicMock()
        target.name = "Hestia 1"
        target.orbit.body = ctx.vessel.orbit.body
        ctx.mj.target_controller.normal_target_exists = True
        ctx.mj.rendezvous_autopilot.enabled = True
        ctx.mj.rendezvous_autopilot.status = "Close to target, plotting intercept"
        stray_node = MagicMock()
        ctx.vessel.control.nodes = [stray_node]
        ctx.vessel.control.throttle = 0.5

        with patch("fsw.rendezvous.relative_state", return_value=(560.0, 0.4)):
            res = rendezvous.rendezvous_with_target(
                ctx,
                target,
                desired_distance=100.0,
                wait_comms=False,
                early_standoff_m=600.0,
            )

        self.assertIsInstance(res, Ok)
        assert isinstance(res, Ok)
        self.assertEqual(res.detail, "early standoff 560.0 m, 0.40 m/s")
        self.assertFalse(ctx.mj.rendezvous_autopilot.enabled)
        ctx.mj.maneuver_planner.abort_node_execution.assert_called_once()
        self.assertEqual(ctx.vessel.control.throttle, 0.0)
        stray_node.remove.assert_called_once()

        # Consecutive-tick trigger (status not matching keywords, 2 ticks inside early_standoff_m with rel_v <= 1.5)
        ctx2 = _make_ctx()
        target2 = MagicMock()
        target2.name = "Hestia 1"
        target2.orbit.body = ctx2.vessel.orbit.body
        ctx2.mj.target_controller.normal_target_exists = True
        ctx2.mj.rendezvous_autopilot.enabled = True
        ctx2.mj.rendezvous_autopilot.status = "Getting closer"

        states = [(560.0, 2.5), (560.0, 0.4), (560.0, 0.4), (560.0, 0.4)]
        call_i = {"i": 0}

        def _rel(_v, _t):
            val = states[min(call_i["i"], len(states) - 1)]
            call_i["i"] += 1
            return val

        with patch("fsw.rendezvous.relative_state", side_effect=_rel):
            res2 = rendezvous.rendezvous_with_target(
                ctx2,
                target2,
                desired_distance=100.0,
                wait_comms=False,
                early_standoff_m=600.0,
            )

        self.assertIsInstance(res2, Ok)
        assert isinstance(res2, Ok)
        self.assertIn("early standoff 560.0 m, 0.40 m/s", res2.detail)
        self.assertFalse(ctx2.mj.rendezvous_autopilot.enabled)

    @patch("fsw.rendezvous.time.sleep", return_value=None)
    def test_phases_rendezvous_default_early_standoff_stops_olympus_f6_fine_approach(
        self, _mock_sleep: MagicMock
    ) -> None:
        """Cross-layer Olympus F6 replay: phases.rendezvous -> Craft.rendezvous -> rendezvous_with_target."""
        ctx = _make_ctx()
        ctx.vessel.orbit.body.name = "Kerbin"
        target = MagicMock()
        target.name = "Olympus"
        target.orbit.body = ctx.vessel.orbit.body
        target.situation.name = "orbiting"
        target.orbit.apoapsis_altitude = 150_000.0
        ctx.sc.vessels = [ctx.vessel, target]
        ctx.mj.target_controller.normal_target_exists = True
        ctx.mj.rendezvous_autopilot.status = "Close to target: plotting intercept"

        stray_node = MagicMock()
        ctx.vessel.control.nodes = [stray_node]
        ctx.vessel.control.throttle = 0.25

        mission_obj = MagicMock()
        mission_obj.ctx = ctx
        mission_obj.dry_run = False
        craft = Craft(mission_obj)

        # Call 0: dist0 log; Call 1: 560 m (> 250 m default, stays active); Call 2: Olympus F6 state (107.2 m, 0.0 m/s).
        seq = [(1500.0, 12.0), (560.0, 0.4), (107.2, 0.0), (99.0, 0.1)]
        state = {"i": 0, "extra_burns": 0}

        def _rel(_v, _t):
            idx = state["i"]
            state["i"] += 1
            if idx == 2:
                ctx.vessel.control.throttle = 0.25
            elif idx >= 3:
                state["extra_burns"] += 1
                ctx.mj.rendezvous_autopilot.enabled = False
            return seq[min(idx, len(seq) - 1)]

        with patch("fsw.rendezvous.relative_state", side_effect=_rel):
            phases.rendezvous(craft, "Olympus", actor=specs.KRONOS_2_S2)

        self.assertEqual(state["extra_burns"], 0)
        self.assertEqual(state["i"], 3)
        self.assertFalse(ctx.mj.rendezvous_autopilot.enabled)
        ctx.mj.maneuver_planner.abort_node_execution.assert_called_once()
        self.assertEqual(ctx.vessel.control.throttle, 0.0)
        stray_node.remove.assert_called_once()
        mission_obj.wait_for_player.assert_not_called()

    @patch("fsw.rendezvous.time.sleep", return_value=None)
    def test_phases_rendezvous_default_early_standoff_allows_412m_close_in_and_stops_within_250m(
        self, _mock_sleep: MagicMock
    ) -> None:
        """Cross-layer Olympus F8 replay: 412.7 m (> 250 m) closes in; 210 m (<= 250 m, 0.1 m/s) stops early."""
        ctx = _make_ctx()
        ctx.vessel.orbit.body.name = "Kerbin"
        target = MagicMock()
        target.name = "Olympus"
        target.orbit.body = ctx.vessel.orbit.body
        target.situation.name = "orbiting"
        target.orbit.apoapsis_altitude = 150_000.0
        ctx.sc.vessels = [ctx.vessel, target]
        ctx.mj.target_controller.normal_target_exists = True
        ctx.mj.rendezvous_autopilot.status = "Close to target: plotting intercept"

        stray_node = MagicMock()
        ctx.vessel.control.nodes = [stray_node]
        ctx.vessel.control.throttle = 0.2

        mission_obj = MagicMock()
        mission_obj.ctx = ctx
        mission_obj.dry_run = False
        craft = Craft(mission_obj)

        # Call 0: dist0 log; Call 1: Olympus F8 412.7 m (> 250 m default, closes in); Call 2: 210 m (<= 250 m, stops).
        seq = [(1800.0, 14.0), (412.7, 0.1), (210.0, 0.1), (105.0, 0.1)]
        state = {"i": 0, "extra_burns": 0}

        def _rel(_v, _t):
            idx = state["i"]
            state["i"] += 1
            if idx == 2:
                ctx.vessel.control.throttle = 0.2
            elif idx >= 3:
                state["extra_burns"] += 1
                ctx.mj.rendezvous_autopilot.enabled = False
            return seq[min(idx, len(seq) - 1)]

        with patch("fsw.rendezvous.relative_state", side_effect=_rel):
            phases.rendezvous(craft, "Olympus", actor=specs.KRONOS_2_S2)

        self.assertEqual(state["extra_burns"], 0)
        self.assertEqual(state["i"], 3)
        self.assertFalse(ctx.mj.rendezvous_autopilot.enabled)
        ctx.mj.maneuver_planner.abort_node_execution.assert_called_once()
        self.assertEqual(ctx.vessel.control.throttle, 0.0)
        stray_node.remove.assert_called_once()
        mission_obj.wait_for_player.assert_not_called()

    @patch("fsw.rendezvous.time.sleep", return_value=None)
    def test_phases_rendezvous_early_standoff_zero_opts_out(self, _mock_sleep: MagicMock) -> None:
        """Explicit early_standoff_m=0.0 opts out of shared early standoff and lets MechJeb finish."""
        ctx = _make_ctx()
        ctx.vessel.orbit.body.name = "Kerbin"
        target = MagicMock()
        target.name = "Olympus"
        target.orbit.body = ctx.vessel.orbit.body
        target.situation.name = "orbiting"
        target.orbit.apoapsis_altitude = 150_000.0
        ctx.sc.vessels = [ctx.vessel, target]
        ctx.mj.target_controller.normal_target_exists = True
        ctx.mj.rendezvous_autopilot.status = "Close to target: plotting intercept"

        stray_node = MagicMock()
        ctx.vessel.control.nodes = [stray_node]

        mission_obj = MagicMock()
        mission_obj.ctx = ctx
        mission_obj.dry_run = False
        craft = Craft(mission_obj)

        seq = [(500.0, 4.0), (107.2, 0.0), (107.2, 0.0), (98.0, 0.2), (98.0, 0.2)]
        idx = {"i": 0}

        def _rel(_v, _t):
            val = seq[min(idx["i"], len(seq) - 1)]
            idx["i"] += 1
            if idx["i"] >= 4:
                ctx.mj.rendezvous_autopilot.enabled = False
            return val

        with patch("fsw.rendezvous.relative_state", side_effect=_rel):
            phases.rendezvous(craft, "Olympus", actor=specs.KRONOS_2_S2, early_standoff_m=0.0)

        self.assertGreaterEqual(idx["i"], 4)
        self.assertFalse(ctx.mj.rendezvous_autopilot.enabled)
        ctx.mj.maneuver_planner.abort_node_execution.assert_not_called()
        stray_node.remove.assert_not_called()
        mission_obj.wait_for_player.assert_not_called()

    @patch("fsw.rendezvous.time.sleep", return_value=None)
    def test_rendezvous_does_not_abort_active_match_burn_inside_standoff(self, _mock_sleep: MagicMock) -> None:
        """Never abort while MechJeb is actively matching/executing or above 0.5 m/s generic threshold."""
        ctx = _make_ctx()
        target = MagicMock()
        target.name = "Olympus"
        target.orbit.body = ctx.vessel.orbit.body
        ctx.mj.target_controller.normal_target_exists = True

        # Call 0: dist0 log.
        # Calls 1-2: active match burn inside 250 m at 1.2 m/s -> must NOT abort.
        # Call 3: active executing burn inside 250 m at 0.3 m/s -> must NOT abort.
        # Calls 4-5: generic non-hop status inside 250 m at 1.2 m/s (> 0.5 m/s limit) -> must NOT abort.
        # Call 6: match complete, MechJeb transitions to "Close to target: plotting intercept" at 107.2 m, 0.0 m/s -> exits cleanly.
        timeline = [
            (1200.0, 10.0, "Matching velocities with target"),
            (180.0, 1.2, "Matching velocities with target"),
            (175.0, 1.2, "Matching velocities with target"),
            (170.0, 0.3, "Executing match velocities burn"),
            (165.0, 1.2, "Getting closer"),
            (162.0, 1.2, "Getting closer"),
            (107.2, 0.0, "Close to target: plotting intercept"),
        ]
        state = {"i": 0}

        def _rel(_v, _t):
            idx = state["i"]
            state["i"] += 1
            dist, rspd, status = timeline[min(idx, len(timeline) - 1)]
            ctx.mj.rendezvous_autopilot.status = status
            return dist, rspd

        with patch("fsw.rendezvous.relative_state", side_effect=_rel):
            res = rendezvous.rendezvous_with_target(
                ctx,
                target,
                desired_distance=100.0,
                wait_comms=False,
            )

        self.assertIsInstance(res, Ok)
        assert isinstance(res, Ok)
        self.assertEqual(state["i"], len(timeline))
        self.assertEqual(res.detail, "early standoff 107.2 m, 0.00 m/s")
        self.assertFalse(ctx.mj.rendezvous_autopilot.enabled)
        ctx.mj.maneuver_planner.abort_node_execution.assert_called_once()


class TestPayload(unittest.TestCase):
    def test_deploy_solar_and_antennas_independent_flags(self) -> None:
        ctx_p = _make_ctx()
        payload.deploy_solar_and_antennas(ctx_p, deploy_panels=True, deploy_antennas=False)
        ctx_p.mj.utilities.solar_panels.extend_all.assert_called_once()
        ctx_p.mj.utilities.antennas.extend_all.assert_not_called()

        ctx_a = _make_ctx()
        payload.deploy_solar_and_antennas(ctx_a, deploy_panels=False, deploy_antennas=True)
        ctx_a.mj.utilities.solar_panels.extend_all.assert_not_called()
        ctx_a.mj.utilities.antennas.extend_all.assert_called_once()

        ctx_n = _make_ctx()
        payload.deploy_solar_and_antennas(ctx_n, deploy_panels=False, deploy_antennas=False)
        ctx_n.mj.utilities.solar_panels.extend_all.assert_not_called()
        ctx_n.mj.utilities.antennas.extend_all.assert_not_called()

    def _make_boom_part(self, initial_state: str = "Extended", *, log_events: list[str] | None = None):
        fld = SimpleNamespace(name="deployState", gui_name="Status", value=initial_state)
        toggle_act = MagicMock()
        toggle_act.name = "ToggleAction"
        toggle_act.gui_name = "Toggle Boom"
        toggle_called = {"n": 0}
        type(toggle_act).activated = property(
            lambda _s: False,
            lambda _s, _v: toggle_called.__setitem__("n", toggle_called["n"] + 1),
        )

        retract_act = MagicMock()
        retract_act.name = "RetractAction"
        retract_act.gui_name = "Retract Boom"
        extend_act = MagicMock()
        extend_act.name = "ExtendAction"
        extend_act.gui_name = "Extend Boom"

        def _do_retract(val: bool) -> None:
            if val:
                fld.value = "Retracting"
                if log_events is not None:
                    log_events.append("boom:retract")

        def _do_extend(val: bool) -> None:
            if val:
                fld.value = "Extended"
                if log_events is not None:
                    log_events.append("boom:extend")

        type(retract_act).activated = property(lambda _s: False, lambda _s, v: _do_retract(v))
        type(extend_act).activated = property(lambda _s: False, lambda _s, v: _do_extend(v))
        mod = SimpleNamespace(
            name="ModuleDeployablePart",
            action_list=[toggle_act, retract_act, extend_act],
            event_list=[],
            field_list=[fld],
        )
        part = SimpleNamespace(name="magnetometer", title="Magnetometer Boom", modules=[mod])
        return part, fld, toggle_called

    def test_stow_payload_retracts_booms_polls_before_closing_bays_and_never_toggles(self) -> None:
        order: list[str] = []
        boom, boom_fld, toggle_called = self._make_boom_part("Extended", log_events=order)

        class _Bay:
            def __init__(self) -> None:
                self._open = True
                self.part = SimpleNamespace(name="mk4cargo-2", title="Mk4 Cargo Bay")
                self.state = SimpleNamespace(name="deployed")

            @property
            def open(self) -> bool:
                return self._open

            @open.setter
            def open(self, val: bool) -> None:
                self._open = val
                order.append(f"bay:{'open' if val else 'close'}")
                self.state = SimpleNamespace(name="deployed" if val else "retracted")

        class _Panel:
            def __init__(self) -> None:
                self.deployable = True
                self._deployed = True
                self.part = SimpleNamespace(name="solarPanels1", title="SP-10L")
                self.state = SimpleNamespace(name="deployed")

            @property
            def deployed(self) -> bool:
                return self._deployed

            @deployed.setter
            def deployed(self, val: bool) -> None:
                self._deployed = val
                self.state = SimpleNamespace(name="deploying" if val else "retracting")
                order.append(f"panel:{'extend' if val else 'retract'}")

        bay = _Bay()
        panel = _Panel()
        ctx = _make_ctx()
        ctx.vessel.parts.all = [boom]
        ctx.vessel.parts.solar_panels = [panel]
        ctx.vessel.parts.antennas = []
        ctx.vessel.parts.cargo_bays = [bay]

        polls = {"n": 0}

        def _sleep(_dt: float) -> None:
            polls["n"] += 1
            if polls["n"] == 1 and panel.state.name == "retracting":
                panel.state = SimpleNamespace(name="retracted")
                order.append("panel:retracted")
            if polls["n"] == 2 and boom_fld.value == "Retracting":
                boom_fld.value = "Retracted"
                order.append("boom:retracted")

        with patch("fsw.payload.time.sleep", side_effect=_sleep):
            payload.stow_solar_and_antennas(ctx, retract_panels=True, retract_antennas=False, close_bays=True, retract_booms=True)

        self.assertEqual(toggle_called["n"], 0)
        self.assertEqual(order, ["panel:retract", "boom:retract", "panel:retracted", "boom:retracted", "bay:close"])
        self.assertFalse(bay.open)

    def test_deploy_payload_polls_bay_state_and_blocks_booms_in_atmosphere(self) -> None:
        # 1. In atmosphere -> opens bay (polling DeployableState deploying -> deployed), SKIPS boom extension with warning.
        order: list[str] = []
        boom_atmo, boom_fld_a, toggle_a = self._make_boom_part("Retracted", log_events=order)

        class _AnimBay:
            def __init__(self) -> None:
                self._open = False
                self.part = SimpleNamespace(name="mk4cargo-2", title="Mk4 Cargo Bay")
                self.state = SimpleNamespace(name="retracted")

            @property
            def open(self) -> bool:
                return self._open

            @open.setter
            def open(self, val: bool) -> None:
                self._open = val
                self.state = SimpleNamespace(name="deploying" if val else "retracting")
                order.append(f"bay_cmd:{'open' if val else 'close'}")

        bay = _AnimBay()
        ctx = _make_ctx()
        ctx.vessel.orbit.body.has_atmosphere = True
        ctx.vessel.orbit.body.atmosphere_depth = 70_000.0
        ctx.vessel.flight.return_value = SimpleNamespace(mean_altitude=10_000.0)
        ctx.vessel.parts.all = [boom_atmo]
        ctx.vessel.parts.cargo_bays = [bay]
        ctx.vessel.parts.solar_panels = []

        def _sleep_open(_dt: float) -> None:
            if bay.state.name == "deploying":
                bay.state = SimpleNamespace(name="deployed")
                order.append("bay_opened")

        with (
            patch("fsw.payload.time.sleep", side_effect=_sleep_open),
            self.assertLogs("oops.payload", level="WARNING") as cm_warn,
        ):
            payload.deploy_solar_and_antennas(
                ctx, deploy_panels=False, deploy_antennas=False, open_bays=True, deploy_booms=True
            )

        self.assertEqual(order, ["bay_cmd:open", "bay_opened"])
        self.assertEqual(boom_fld_a.value, "Retracted")
        self.assertEqual(toggle_a["n"], 0)
        self.assertTrue(any("atmosphere" in msg.lower() for msg in cm_warn.output))

        # 2. In vacuum -> extends boom cleanly via ExtendAction (never Toggle).
        ctx.vessel.flight.return_value = SimpleNamespace(mean_altitude=120_000.0)
        with patch("fsw.payload.time.sleep", return_value=None):
            payload.deploy_solar_and_antennas(
                ctx, deploy_panels=False, deploy_antennas=False, open_bays=False, deploy_booms=True
            )
        self.assertEqual(boom_fld_a.value, "Extended")
        self.assertEqual(toggle_a["n"], 0)


class TestHopper(unittest.TestCase):
    MUN_R = 200_000.0
    MUN_MU = 6.5138398e10
    MUN_OMEGA = (0.0, -2.0 * math.pi / 138_984.38, 0.0)

    def test_minimum_energy_hop_dv(self) -> None:
        self.assertEqual(hopper.minimum_energy_hop_dv(self.MUN_R, self.MUN_MU, 0.0), 0.0)
        dv_10km = hopper.minimum_energy_hop_dv(self.MUN_R, self.MUN_MU, 10_000.0)
        dv_50km = hopper.minimum_energy_hop_dv(self.MUN_R, self.MUN_MU, 50_000.0)
        self.assertGreater(dv_10km, 100.0)
        self.assertGreater(dv_50km, dv_10km)

    def test_predict_ballistic_impact(self) -> None:
        r0 = (self.MUN_R + 100.0, 0.0, 0.0)
        v_sub = (150.0, 0.0, 150.0)
        imp = hopper.predict_ballistic_impact(r0, v_sub, self.MUN_MU, self.MUN_R, self.MUN_OMEGA)
        self.assertIsNotNone(imp)
        assert imp is not None
        r_imp, t_imp = imp
        self.assertGreater(t_imp, 50.0)
        self.assertAlmostEqual(math.sqrt(sum(c * c for c in r_imp)), self.MUN_R, delta=50.0)

        # Circular orbit above target radius -> never impacts
        v_circ = math.sqrt(self.MUN_MU / (self.MUN_R + 20_000.0))
        no_imp = hopper.predict_ballistic_impact(
            (self.MUN_R + 20_000.0, 0.0, 0.0),
            (0.0, 0.0, v_circ),
            self.MUN_MU,
            self.MUN_R,
            self.MUN_OMEGA,
        )
        self.assertIsNone(no_imp)

    def test_compute_boost_guidance(self) -> None:
        r_start = (self.MUN_R, 0.0, 0.0)
        theta = 20_000.0 / self.MUN_R
        r_tgt = (self.MUN_R * math.cos(theta), 0.0, self.MUN_R * math.sin(theta))
        cmd_dir, thr, dv_rem = hopper.compute_boost_guidance(
            r_start, (0.0, 0.0, 0.0), r_tgt, self.MUN_MU, self.MUN_OMEGA, max_accel=8.0
        )
        self.assertAlmostEqual(math.sqrt(sum(c * c for c in cmd_dir)), 1.0, places=5)
        self.assertGreater(cmd_dir[0], 0.0)  # Points upward off surface
        self.assertGreater(cmd_dir[2], 0.0)  # Points downrange (+Z)
        self.assertEqual(thr, 1.0)
        self.assertGreater(dv_rem, 50.0)

    def test_compute_pdg_command_and_should_start_braking(self) -> None:
        r_aim = (self.MUN_R + 25.0, 0.0, 0.0)
        v_aim = (-1.5, 0.0, 0.0)
        g_vec = (-self.MUN_MU / (self.MUN_R * self.MUN_R), 0.0, 0.0)

        # Falling fast close to aim -> PDG commands strong upward braking and should_start_braking triggers
        r_low = (self.MUN_R + 600.0, 0.0, -500.0)
        v_low = (-60.0, 0.0, 60.0)
        cmd_dir, thr, t_go = hopper.compute_pdg_command(r_low, v_low, r_aim, v_aim, g_vec, max_accel=8.0)
        self.assertAlmostEqual(math.sqrt(sum(c * c for c in cmd_dir)), 1.0, places=5)
        self.assertGreater(cmd_dir[0], 0.0)
        self.assertGreater(thr, 0.2)
        self.assertLessEqual(thr, 1.0)
        self.assertGreater(t_go, 0.5)

        ignite_now, _, _, _, _ = hopper.should_start_braking(
            r_low, v_low, r_aim, v_aim, self.MUN_MU, self.MUN_OMEGA, max_accel=8.0
        )
        self.assertTrue(ignite_now)

        # High and rising -> should NOT ignite braking yet
        r_high = (self.MUN_R + 8_000.0, 0.0, -8_000.0)
        v_high = (40.0, 0.0, 70.0)
        ignite_early, _, _, _, _ = hopper.should_start_braking(
            r_high, v_high, r_aim, v_aim, self.MUN_MU, self.MUN_OMEGA, max_accel=8.0
        )
        self.assertFalse(ignite_early)


class TestSemanticLogging(unittest.TestCase):
    def test_custom_levels_registration_and_logger_methods(self) -> None:
        import logging
        from fsw import log as fsw_log

        self.assertEqual(fsw_log.SAFE, 22)
        self.assertEqual(fsw_log.PROMPT, 25)
        self.assertEqual(fsw_log.ABORT, 45)
        self.assertEqual(logging.getLevelName(fsw_log.SAFE), "SAFE")
        self.assertEqual(logging.getLevelName(fsw_log.PROMPT), "PROMPT")
        self.assertEqual(logging.getLevelName(fsw_log.ABORT), "ABORT")

        lgr = fsw_log.get_logger("test_semantic")
        self.assertIsInstance(lgr, fsw_log.OopsLogger)
        with self.assertLogs(lgr, level="INFO") as cm:
            lgr.safe("Disarm ok: %s", "clean")
            lgr.prompt("Takeover: %s", "T/SAS")
            lgr.abort("Safety abort: %s", "station")

        self.assertEqual(
            [(r.levelno, r.levelname, r.getMessage()) for r in cm.records],
            [
                (22, "SAFE", "Disarm ok: clean"),
                (25, "PROMPT", "Takeover: T/SAS"),
                (45, "ABORT", "Safety abort: station"),
            ],
        )

        # Console formatter (plain + color) handles all custom levels cleanly
        plain_fmt = fsw_log.ColorConsoleFormatter(use_color=False)
        color_fmt = fsw_log.ColorConsoleFormatter(use_color=True)
        for rec in cm.records:
            plain = plain_fmt.format(rec)
            colored = color_fmt.format(rec)
            self.assertIn(rec.levelname, plain)
            self.assertIn(rec.getMessage(), plain)
            self.assertIn("\033[", colored)

    def test_mc_runner_and_status_parse_semantic_levels(self) -> None:
        import logging
        from fsw import log as fsw_log
        from mc.server import runner
        from tools import status

        file_fmt = logging.Formatter(
            "%(asctime)s %(levelname)-6s [%(name)s] %(message)s",
            datefmt="%Y-%m-%d %H:%M:%S",
        )
        console_fmt = fsw_log.ColorConsoleFormatter(use_color=False)

        samples = [
            (logging.DEBUG, "DEBUG", "debug tick"),
            (logging.INFO, "INFO", "nominal info"),
            (fsw_log.SAFE, "SAFE", "Mission finished cleanly."),
            (fsw_log.PROMPT, "PROMPT", "PLAYER ACTION REQUIRED: Confirm."),
            (logging.WARNING, "WARN", "low margin"),
            (logging.ERROR, "ERROR", "burn failed"),
            (fsw_log.ABORT, "ABORT", "Mission aborted: station guard"),
        ]
        file_lines: list[str] = []
        for levelno, expected_norm, msg in samples:
            rec = logging.LogRecord("oops.mission", levelno, __file__, 1, msg, (), None)
            fline = file_fmt.format(rec)
            file_lines.append(fline)
            m = runner.LOG_LINE_RE.match(fline)
            self.assertIsNotNone(m, f"LOG_LINE_RE failed on: {fline!r}")
            assert m is not None
            self.assertEqual(runner._normalize_level(m.group(2)), expected_norm)
            self.assertEqual(m.group(4), msg)

            cline = console_fmt.format(rec)
            self.assertIsNotNone(runner.CONSOLE_LOG_RE.match(cline), f"CONSOLE_LOG_RE failed on: {cline!r}")

        # Verify _LEVEL_ORDER respects custom level ordering
        self.assertLess(runner._LEVEL_ORDER["INFO"], runner._LEVEL_ORDER["SAFE"])
        self.assertLess(runner._LEVEL_ORDER["SAFE"], runner._LEVEL_ORDER["PROMPT"])
        self.assertLess(runner._LEVEL_ORDER["PROMPT"], runner._LEVEL_ORDER["WARN"])
        self.assertLess(runner._LEVEL_ORDER["ERROR"], runner._LEVEL_ORDER["ABORT"])

        # Verify tools/status.py --events filtering keeps all non-DEBUG semantic lines
        events = status._filter_event_lines(file_lines)
        self.assertEqual(len(events), len(samples) - 1)
        self.assertTrue(all("DEBUG" not in ln for ln in events))
        for lvl in ("INFO", "SAFE", "PROMPT", "WARNING", "ERROR", "ABORT"):
            self.assertTrue(any(lvl in ln for ln in events), f"Missing {lvl} in filtered events: {events}")


class TestAscent(unittest.TestCase):
    def _setup_ascent_run(
        self,
        ticks: list[dict],
        *,
        has_atmosphere: bool = True,
        atm_alt: float = 70_000.0,
        body_name: str = "Kerbin",
        fairing: MagicMock | None = None,
        les_part: MagicMock | None = None,
        post_alt_m: float = 71_000.0,
        post_pe_m: float = 100_000.0,
        post_ap_m: float = 100_000.0,
        ctx_autowarp: bool = True,
        raise_on_tick: tuple[int, BaseException] | None = None,
        minimal_flight: bool = False,
    ):
        ctx = _make_ctx()
        ctx.autowarp = ctx_autowarp
        ctx.ec.return_value = (1000.0, 1000.0)
        ctx.confirm.return_value = True

        v = ctx.vessel
        v.name = "Kronos 1"
        v.orbit.body.name = body_name
        v.orbit.body.has_atmosphere = has_atmosphere
        v.orbit.body.atmosphere_depth = atm_alt
        v.orbit.body.reference_frame = "srf"
        v.parts.fairings = [fairing] if fairing is not None else []
        v.parts.launch_clamps = []
        v.parts.all = [les_part] if les_part is not None else []
        v.parts.controlling = SimpleNamespace(title="Pod")

        state = {"i": 0, "done": False}
        ag = ctx.mj.ascent_guidance
        ag.launch_phase_angle = 12.0
        ag.warp_count_down = 5

        def _cur_tick() -> dict:
            if state["done"] or not ticks:
                return {
                    "alt_m": post_alt_m,
                    "ap_m": post_ap_m,
                    "pe_m": post_pe_m,
                    "inc_deg": 0.1,
                    "status": "Coasting to edge of atmosphere",
                    "pitch": 0.0,
                    "roll": 0.0,
                    "heading": 90.0,
                    "speed": 2250.0,
                    "mach": 0.0,
                    "q_pa": 0.0,
                    "throttle": 0.0,
                    "thrust": 0.0,
                    "stage": ticks[-1].get("stage", 3) if ticks else 3,
                    "sit": "sub_orbital",
                    "rails_warp": 0,
                }
            return ticks[min(state["i"], len(ticks) - 1)]

        def _apply_tick() -> None:
            t = _cur_tick()
            ag.status = t.get("status", "Gravity turn")
            v.orbit.apoapsis_altitude = t.get("ap_m", 100_000.0)
            v.orbit.periapsis_altitude = t.get("pe_m", -200_000.0)
            v.orbit.inclination = math.radians(t.get("inc_deg", 0.1))
            v.control.throttle = t.get("throttle", 1.0)
            v.thrust = t.get("thrust", 500_000.0)
            v.control.current_stage = t.get("stage", 4)
            v.situation = SimpleNamespace(name=t.get("sit", "flying"))
            ctx.sc.rails_warp_factor = t.get("rails_warp", 0)

        def _flight(_rf=None):
            t = _cur_tick()
            if minimal_flight:
                return SimpleNamespace(mean_altitude=t.get("alt_m", 0.0))
            return SimpleNamespace(
                mean_altitude=t.get("alt_m", 0.0),
                speed=t.get("speed", 0.0),
                mach=t.get("mach", 0.0),
                dynamic_pressure=t.get("q_pa", 0.0),
                pitch=t.get("pitch", 89.5),
                roll=t.get("roll", 0.0),
                heading=t.get("heading", 90.0),
            )

        v.flight.side_effect = _flight
        _apply_tick()

        def _advance_sleep(_dt: float) -> None:
            state["i"] += 1
            if raise_on_tick is not None and state["i"] == raise_on_tick[0]:
                raise raise_on_tick[1]
            if state["i"] >= len(ticks):
                state["done"] = True
                ag.enabled = False
            _apply_tick()

        return ctx, _advance_sleep

    def test_ascent_telemetry_and_milestones(self) -> None:
        fairing = MagicMock(jettisoned=False)
        fairing.jettison.side_effect = lambda: setattr(fairing, "jettisoned", True)
        les = MagicMock()
        les.name = "LaunchEscapeSystem"
        les.title = "LES"
        les.decoupler = MagicMock(decoupled=False)
        les.engine = MagicMock(active=False)

        ticks = [
            # 0: initial climb (sets last_stage=4, peak_q=8.0 kPa)
            {
                "alt_m": 1_500.0,
                "ap_m": 8_000.0,
                "pe_m": -500_000.0,
                "status": "Gravity turn",
                "pitch": 68.0,
                "roll": 1.2,
                "heading": 90.1,
                "speed": 180.0,
                "mach": 0.55,
                "q_pa": 8_000.0,
                "throttle": 1.0,
                "thrust": 900_000.0,
                "stage": 4,
            },
            # 1: 45 deg pitch crossed + Max-Q peak (18.0 kPa)
            {
                "alt_m": 11_000.0,
                "ap_m": 32_000.0,
                "pe_m": -420_000.0,
                "status": "Gravity turn",
                "pitch": 44.5,
                "roll": 0.5,
                "heading": 90.2,
                "speed": 520.0,
                "mach": 1.45,
                "q_pa": 18_000.0,
                "throttle": 1.0,
                "thrust": 850_000.0,
                "stage": 4,
            },
            # 2: Max-Q passed (15.5 kPa <= 18.0 * 0.90)
            {
                "alt_m": 16_000.0,
                "ap_m": 55_000.0,
                "pe_m": -350_000.0,
                "status": "Gravity turn",
                "pitch": 36.0,
                "roll": 0.3,
                "heading": 90.0,
                "speed": 740.0,
                "mach": 2.10,
                "q_pa": 15_500.0,
                "throttle": 1.0,
                "thrust": 820_000.0,
                "stage": 4,
            },
            # 3: Stage separation (4 -> 3)
            {
                "alt_m": 28_000.0,
                "ap_m": 78_000.0,
                "pe_m": -200_000.0,
                "status": "Gravity turn",
                "pitch": 22.0,
                "roll": 0.0,
                "heading": 90.0,
                "speed": 1300.0,
                "mach": 3.80,
                "q_pa": 3_000.0,
                "throttle": 1.0,
                "thrust": 300_000.0,
                "stage": 3,
            },
            # 4: MECO at 52 km
            {
                "alt_m": 52_000.0,
                "ap_m": 100_200.0,
                "pe_m": -20_000.0,
                "status": "Coasting to edge of atmosphere",
                "pitch": 5.0,
                "roll": 0.1,
                "heading": 90.0,
                "speed": 2150.0,
                "mach": 6.50,
                "q_pa": 100.0,
                "throttle": 0.0,
                "thrust": 0.0,
                "stage": 3,
            },
            # 5: Fairing pops at 57 km
            {
                "alt_m": 57_000.0,
                "ap_m": 100_100.0,
                "pe_m": -15_000.0,
                "status": "Coasting to edge of atmosphere",
                "pitch": 4.0,
                "roll": 0.0,
                "heading": 90.0,
                "speed": 2140.0,
                "mach": 6.40,
                "q_pa": 40.0,
                "throttle": 0.0,
                "thrust": 0.0,
                "stage": 3,
            },
            # 6: LES drops at 61 km
            {
                "alt_m": 61_000.0,
                "ap_m": 100_000.0,
                "pe_m": -10_000.0,
                "status": "Coasting to edge of atmosphere",
                "pitch": 3.0,
                "roll": 0.0,
                "heading": 90.0,
                "speed": 2130.0,
                "mach": 6.30,
                "q_pa": 10.0,
                "throttle": 0.0,
                "thrust": 0.0,
                "stage": 3,
            },
            # 7: Upper atmospheric coast near edge
            {
                "alt_m": 69_100.0,
                "ap_m": 100_000.0,
                "pe_m": -5_000.0,
                "status": "Coasting to edge of atmosphere",
                "pitch": 1.0,
                "roll": 0.0,
                "heading": 90.0,
                "speed": 2125.0,
                "mach": 6.10,
                "q_pa": 0.0,
                "throttle": 0.0,
                "thrust": 0.0,
                "stage": 3,
            },
        ]

        ctx, advance = self._setup_ascent_run(ticks, fairing=fairing, les_part=les)
        recorded_events: list[str] = []
        clock = {"t": 100.0}

        def _fake_mono() -> float:
            clock["t"] += 2.5
            return clock["t"]

        cfg = ascent.AscentConfig(
            alt_km=100.0,
            stop_stage=3,
            fairing_alt_km=55.0,
            les_alt_km=60.0,
            turn_start_vel=95.0,
            countdown_s=0,
            deploy_panels=False,
            deploy_antennas=False,
        )

        with (
            patch("fsw.ascent.time.sleep", side_effect=advance),
            patch("fsw.ascent.time.monotonic", side_effect=_fake_mono),
            patch("fsw.ascent.play_jingle"),
            patch("fsw.ascent.record_sample"),
            patch("fsw.ascent.record_event", side_effect=lambda _c, _ph, lbl, **_kw: recorded_events.append(lbl)),
            self.assertLogs(ascent.log, level="DEBUG") as cm,
        ):
            ok = ascent.launch_to_orbit(ctx, cfg, auto_yes=True)

        self.assertTrue(ok)
        self.assertFalse(ctx.mj.ascent_guidance.classic_path.auto_path)
        self.assertEqual(ctx.mj.ascent_guidance.classic_path.turn_start_velocity, 95.0)
        fairing.jettison.assert_called_once()
        les.decoupler.decouple.assert_called_once()

        info_msgs = [r.getMessage() for r in cm.records if r.levelname == "INFO"]
        debug_msgs = [r.getMessage() for r in cm.records if r.levelname == "DEBUG"]

        # Enriched status INFO & periodic DEBUG include Pitch, Roll, Spd, q (kPa).
        status_infos = [m for m in info_msgs if m.startswith("Ascent [")]
        self.assertGreaterEqual(len(status_infos), 2)
        for m in status_infos:
            for token in ("Pitch", "Roll", "Spd", "q "):
                self.assertIn(token, m)
        self.assertTrue(debug_msgs)
        for m in debug_msgs:
            for token in ("Pitch", "Roll", "Spd", "q "):
                self.assertIn(token, m)

        # Exactly one-shot milestones logged for 45 deg pitch, Max-Q, stage sep, and MECO.
        self.assertEqual(sum("Milestone [45 deg pitch]" in m for m in info_msgs), 1)
        self.assertEqual(sum("Milestone [Max-Q passed]" in m for m in info_msgs), 1)
        self.assertTrue(any("Peak 18.0 kPa at 11.0 km (Mach 1.45)" in m for m in info_msgs))
        self.assertEqual(sum("Milestone [Stage separation]: Stage 4 -> 3" in m for m in info_msgs), 1)
        self.assertEqual(sum("Milestone [MECO]" in m for m in info_msgs), 1)

        self.assertIn("Pitch 45 deg", recorded_events)
        self.assertIn("Max-Q (18.0 kPa @ 11.0 km)", recorded_events)
        self.assertIn("Stage Sep (4 -> 3)", recorded_events)
        self.assertEqual(recorded_events.count("MECO"), 1)

    def test_ascent_timed_launch_autowarp_airless_and_minimal_stub_resilience(self) -> None:
        coast_tick = {
            "alt_m": 64_000.0,
            "ap_m": 100_000.0,
            "pe_m": -5_000.0,
            "status": "Coasting to edge of atmosphere",
            "pitch": 2.0,
            "roll": 0.0,
            "heading": 90.0,
            "speed": 2150.0,
            "mach": 6.2,
            "q_pa": 5.0,
            "throttle": 0.0,
            "thrust": 0.0,
            "stage": 3,
        }
        cfg1 = ascent.AscentConfig(
            alt_km=100.0,
            stop_stage=3,
            les_alt_km=None,
            countdown_s=0,
            deploy_panels=False,
            deploy_antennas=False,
        )

        # 1. KeyboardInterrupt disarms MechJeb and cuts throttle cleanly.
        ctx_kb, adv_kb = self._setup_ascent_run(
            [coast_tick, coast_tick],
            raise_on_tick=(1, KeyboardInterrupt()),
        )
        with (
            patch("fsw.ascent.time.sleep", side_effect=adv_kb),
            patch("fsw.ascent.play_jingle"),
            patch("fsw.ascent.record_sample"),
            patch("fsw.ascent.record_event"),
        ):
            with self.assertRaises(KeyboardInterrupt):
                ascent.launch_to_orbit(ctx_kb, cfg1, auto_yes=True)
        self.assertFalse(ctx_kb.mj.ascent_guidance.enabled)
        self.assertEqual(ctx_kb.vessel.control.throttle, 0.0)

        # 2. Timed launch "Awaiting liftoff" transitions cleanly to liftoff.
        timed_ticks = [
            {**coast_tick, "alt_m": 75.0, "pitch": 90.0, "status": "Awaiting liftoff", "rails_warp": 3, "stage": 5, "sit": "pre_launch"},
            {**coast_tick, "alt_m": 75.0, "pitch": 90.0, "status": "Awaiting liftoff", "rails_warp": 3, "stage": 5, "sit": "pre_launch"},
            {**coast_tick, "alt_m": 2_000.0, "status": "Vertical ascent", "throttle": 1.0, "thrust": 800_000.0, "pitch": 88.0, "stage": 4},
        ]
        ctx_t, adv_t = self._setup_ascent_run(timed_ticks)
        ctx_t.mj.target_controller.normal_target_exists = True
        cfg_t = ascent.AscentConfig(
            alt_km=100.0,
            stop_stage=3,
            les_alt_km=None,
            countdown_s=5,
            rendezvous_target="Hestia 1",
            deploy_panels=False,
            deploy_antennas=False,
        )
        with (
            patch("fsw.ascent.find_vessel_in_soi", return_value=SimpleNamespace(name="Hestia 1")),
            patch("fsw.ascent.time.sleep", side_effect=adv_t),
            patch("fsw.ascent.play_jingle"),
            patch("fsw.ascent.record_sample"),
            patch("fsw.ascent.record_event"),
        ):
            self.assertTrue(ascent.launch_to_orbit(ctx_t, cfg_t, auto_yes=True))

        # 3. Respects autowarp=False (both AscentConfig.autowarp and ctx.autowarp).
        for cfg_aw, ctx_aw in ((False, True), (True, False)):
            with self.subTest(cfg_autowarp=cfg_aw, ctx_autowarp=ctx_aw):
                ctx_nw, adv_nw = self._setup_ascent_run([coast_tick], ctx_autowarp=ctx_aw)
                cfg_nw = ascent.AscentConfig(
                    alt_km=100.0,
                    stop_stage=3,
                    les_alt_km=None,
                    autowarp=cfg_aw,
                    countdown_s=0,
                    deploy_panels=False,
                    deploy_antennas=False,
                )
                with (
                    patch("fsw.ascent.time.sleep", side_effect=adv_nw),
                    patch("fsw.ascent.play_jingle"),
                    patch("fsw.ascent.record_sample"),
                    patch("fsw.ascent.record_event"),
                ):
                    self.assertTrue(ascent.launch_to_orbit(ctx_nw, cfg_nw, auto_yes=True))
                self.assertFalse(ctx_nw.mj.ascent_guidance.settings.autowarp)

        # 4. Airless body skips aero milestones and logs fallback MECO after loop.
        airless_ticks = [
            {**coast_tick, "alt_m": 5_000.0, "status": "Gravity turn", "throttle": 1.0, "thrust": 50_000.0, "pitch": 30.0, "q_pa": 0.0},
        ]
        ctx_al, adv_al = self._setup_ascent_run(
            airless_ticks,
            has_atmosphere=False,
            atm_alt=0.0,
            body_name="Minmus",
            post_alt_m=30_000.0,
            post_pe_m=30_000.0,
            post_ap_m=30_000.0,
        )
        ev_al: list[str] = []
        cfg_al = ascent.AscentConfig(alt_km=30.0, stop_stage=0, les_alt_km=None, countdown_s=0, deploy_panels=False, deploy_antennas=False)
        with (
            patch("fsw.ascent.time.sleep", side_effect=adv_al),
            patch("fsw.ascent.play_jingle"),
            patch("fsw.ascent.record_sample"),
            patch("fsw.ascent.record_event", side_effect=lambda _c, _ph, lbl, **_kw: ev_al.append(lbl)),
        ):
            self.assertTrue(ascent.launch_to_orbit(ctx_al, cfg_al, auto_yes=True))
        self.assertEqual(ev_al.count("MECO"), 1)
        self.assertNotIn("Pitch 45 deg", ev_al)

        # 5. Minimal flight stub lacking pitch/roll/speed/mach/dynamic_pressure does not crash.
        ctx_min, adv_min = self._setup_ascent_run([coast_tick], minimal_flight=True)
        with (
            patch("fsw.ascent.time.sleep", side_effect=adv_min),
            patch("fsw.ascent.play_jingle"),
            patch("fsw.ascent.record_sample"),
            patch("fsw.ascent.record_event"),
        ):
            self.assertTrue(ascent.launch_to_orbit(ctx_min, cfg1, auto_yes=True))

    def test_suborbital_unspent_s1_drop_before_circularization(self) -> None:
        def _run_case(
            *,
            start_stage: int,
            stop_stage: int,
            post_pe_m: float,
            drop_unspent_s1: bool = True,
        ) -> tuple[bool, list[str], list[str], int]:
            coast_tick = {
                "alt_m": 69_000.0,
                "ap_m": 115_000.0,
                "pe_m": post_pe_m,
                "status": "Coasting to edge of atmosphere",
                "pitch": 1.0,
                "roll": 0.0,
                "heading": 90.0,
                "speed": 2150.0,
                "mach": 6.0,
                "q_pa": 0.0,
                "throttle": 0.0,
                "thrust": 0.0,
                "stage": start_stage,
                "sit": "sub_orbital",
                "rails_warp": 3,
            }
            ctx, _ = self._setup_ascent_run(
                [coast_tick],
                post_alt_m=71_000.0,
                post_ap_m=115_000.0,
                post_pe_m=post_pe_m,
            )
            v = ctx.vessel
            v.control.current_stage = start_stage
            v.control.nodes = []
            ctx.sc.rails_warp_factor = 3
            ctx.sc.physics_warp_factor = 1
            call_order: list[str] = []
            recorded_events: list[str] = []

            def _stage_next() -> None:
                v.control.current_stage -= 1
                call_order.append(f"stage:{v.control.current_stage}")

            v.control.activate_next_stage.side_effect = _stage_next

            def _fake_sleep(_dt: float) -> None:
                if ctx.mj.ascent_guidance.enabled:
                    ctx.mj.ascent_guidance.enabled = False
                    v.flight.side_effect = lambda _rf=None: SimpleNamespace(
                        mean_altitude=71_000.0,
                        speed=2150.0,
                        mach=0.0,
                        dynamic_pressure=0.0,
                        pitch=0.0,
                        roll=0.0,
                        heading=90.0,
                    )

            def _fake_circ(_ctx, **_kw):
                call_order.append(f"circularize:stage={v.control.current_stage}")
                v.control.nodes = [SimpleNamespace(prograde=120.0, delta_v=120.0)]

            def _fake_exec(_ctx, **_kw):
                call_order.append("execute_node")
                v.orbit.periapsis_altitude = 114_500.0
                return Ok("circ")

            cfg = ascent.AscentConfig(
                alt_km=115.0,
                stop_stage=stop_stage,
                les_alt_km=None,
                countdown_s=0,
                deploy_panels=False,
                deploy_antennas=False,
                drop_unspent_s1=drop_unspent_s1,
            )
            with (
                patch("fsw.ascent.time.sleep", side_effect=_fake_sleep),
                patch("fsw.ascent.circularize", side_effect=_fake_circ),
                patch("fsw.ascent.execute_next_node", side_effect=_fake_exec),
                patch("fsw.ascent.play_jingle"),
                patch("fsw.ascent.record_sample"),
                patch("fsw.ascent.record_event", side_effect=lambda _c, _ph, lbl, **_kw: recorded_events.append(lbl)),
            ):
                ok = ascent.launch_to_orbit(ctx, cfg, auto_yes=True)
            return ok, call_order, recorded_events, int(v.control.current_stage)

        # 1. Suborbital coast with unspent S1 (7 > 5) drops S1 before circularization.
        ok, order, events, final_stg = _run_case(start_stage=7, stop_stage=5, post_pe_m=-20_000.0)
        self.assertTrue(ok)
        self.assertEqual(final_stg, 5)
        self.assertEqual(order, ["stage:6", "stage:5", "circularize:stage=5", "execute_node"])
        self.assertIn("Suborbital Stage Drop (7 -> 5)", events)

        # 2. Already at stop_stage (5 == 5) does not stage during coast.
        ok_at, order_at, events_at, final_at = _run_case(start_stage=5, stop_stage=5, post_pe_m=-20_000.0)
        self.assertTrue(ok_at)
        self.assertEqual(final_at, 5)
        self.assertEqual(order_at, ["circularize:stage=5", "execute_node"])
        self.assertFalse(any("Suborbital Stage Drop" in e for e in events_at))

        # 3. Already orbital (Pe >= atm_alt) never drops S1 as orbital debris.
        ok_orb, order_orb, events_orb, final_orb = _run_case(start_stage=7, stop_stage=5, post_pe_m=80_000.0)
        self.assertTrue(ok_orb)
        self.assertEqual(final_orb, 7)
        self.assertEqual(order_orb, [])
        self.assertFalse(any("Suborbital Stage Drop" in e for e in events_orb))

        # 4. Explicit opt-out (drop_unspent_s1=False) preserves unspent S1.
        ok_opt, order_opt, events_opt, final_opt = _run_case(
            start_stage=7, stop_stage=5, post_pe_m=-20_000.0, drop_unspent_s1=False
        )
        self.assertTrue(ok_opt)
        self.assertEqual(final_opt, 7)
        self.assertEqual(order_opt, ["circularize:stage=7", "execute_node"])
        self.assertFalse(any("Suborbital Stage Drop" in e for e in events_opt))


class TestLandingChuteTrigger(unittest.TestCase):
    def test_land_on_body_arms_only_matching_chute_when_alt_speed_vspd_gate_met(self) -> None:
        ctx = _make_ctx()
        ctx.ec.return_value = (1000.0, 1000.0)
        v = ctx.vessel
        v.orbit.body.name = "Duna"
        v.orbit.body.reference_frame = "srf"
        v.comms.signal_strength = 0.9
        v.parts.legs = []

        lg = ctx.mj.landing_guidance
        lg.enabled = False
        lg.status = "Braking burn"
        lg.land_at_target.side_effect = lambda: setattr(lg, "enabled", True)

        prs_mod = SimpleNamespace(name="ModuleOOPSParachute", action_list=[], event_list=[])

        prs1 = MagicMock()
        prs1.state = SimpleNamespace(name="stowed")
        prs1.armed = False
        prs1.deployed = False
        prs1.part = SimpleNamespace(name="oops-prs-radial-1", title="PRS-R1 Levante 1", modules=[prs_mod])

        prs2 = MagicMock()
        prs2.state = SimpleNamespace(name="stowed")
        prs2.armed = False
        prs2.deployed = False
        prs2.part = SimpleNamespace(name="oops-prs-radial-1", title="PRS-R1 Levante 2", modules=[prs_mod])

        kerbin_chute = MagicMock()
        kerbin_chute.state = SimpleNamespace(name="stowed")
        kerbin_chute.armed = False
        kerbin_chute.deployed = False
        kerbin_chute.part = SimpleNamespace(name="parachuteSingle", title="Mk16 Parachute", modules=[])

        # First arm attempt arms only prs1 (forcing retry after 2.0 s); second attempt arms prs2.
        prs1_calls = {"n": 0}
        prs2_calls = {"n": 0}

        def _arm_prs1() -> None:
            prs1_calls["n"] += 1
            prs1.armed = True

        def _arm_prs2() -> None:
            prs2_calls["n"] += 1
            if prs2_calls["n"] >= 2:
                prs2.armed = True

        prs1.arm.side_effect = _arm_prs1
        prs2.arm.side_effect = _arm_prs2
        v.parts.parachutes = [prs1, prs2, kerbin_chute]

        # Sequence of ticks: (mono_t, alt_m, radar_m, speed, vspd, sit)
        ticks = [
            (10.0, 15_000.0, 14_000.0, 380.0, -90.0, "flying"),   # too high (> 12 km) -> skip
            (10.5, 11_000.0, 10_000.0, 520.0, -90.0, "flying"),   # too fast (>= 450 m/s) -> skip
            (11.0, 10_500.0, 9_500.0, 300.0, +5.0, "flying"),     # climbing (vspd >= 0) -> skip
            (11.5, 10_000.0, 9_000.0, 390.0, -80.0, "flying"),    # PASS -> attempt #1 (arms prs1, prs2 still stowed)
            (12.5, 9_000.0, 8_000.0, 350.0, -70.0, "flying"),     # < 2.0 s since attempt #1 -> throttled
            (14.0, 7_500.0, 6_500.0, 280.0, -60.0, "flying"),     # >= 2.0 s -> attempt #2 (arms prs2; now all armed)
            (17.0, 4_000.0, 3_000.0, 140.0, -40.0, "flying"),     # already armed -> must NOT call arm_parachutes again
            (20.0, 1_000.0, 0.0, 0.0, 0.0, "landed"),             # touchdown
        ]
        idx = {"i": 0}
        arm_calls: list[str | None] = []
        orig_arm = reentry.arm_parachutes

        def _spy_arm(c_ctx, *, part_name: str | None = None) -> int:
            arm_calls.append(part_name)
            return orig_arm(c_ctx, part_name=part_name)

        def _cur():
            return ticks[min(idx["i"], len(ticks) - 1)]

        class _Sit:
            @property
            def name(self) -> str:
                return _cur()[5]

        v.situation = _Sit()
        v.flight.side_effect = lambda _rf=None: SimpleNamespace(
            mean_altitude=_cur()[1],
            surface_altitude=_cur()[2],
            speed=_cur()[3],
            vertical_speed=_cur()[4],
            horizontal_speed=10.0,
            latitude=6.60,
            longitude=89.70,
        )

        def _advance(dt: float) -> None:
            if dt >= 0.4:
                idx["i"] += 1

        with (
            patch("fsw.landing.arm_parachutes", side_effect=_spy_arm),
            patch("fsw.landing.time.monotonic", side_effect=lambda: _cur()[0]),
            patch("fsw.landing.time.sleep", side_effect=_advance),
            patch("fsw.landing.play_jingle"),
            patch("fsw.landing.record_sample"),
            patch("fsw.landing.record_event"),
            patch("fsw.landing.wait_until_settled", return_value=Ok("settled")),
        ):
            res = landing.land_on_body(
                ctx,
                lat=6.60,
                lon=89.70,
                touchdown_speed=1.0,
                wait_comms=False,
                chute_part="oops-prs-radial-1",
                chute_max_alt_km=12.0,
                chute_max_speed_ms=450.0,
            )

        self.assertIsInstance(res, Ok)
        self.assertFalse(lg.deploy_chutes)
        self.assertEqual(arm_calls, ["oops-prs-radial-1", "oops-prs-radial-1"])
        self.assertTrue(prs1.armed)
        self.assertTrue(prs2.armed)
        # Kerbin parachuteSingle must NEVER be armed or deployed during Duna landing.
        kerbin_chute.arm.assert_not_called()
        kerbin_chute.deploy.assert_not_called()
        self.assertFalse(kerbin_chute.armed)

    @patch("fsw.maneuver.time.sleep", return_value=None)
    @patch("fsw.maneuver.execute_next_node", return_value=Ok(detail="burned"))
    def test_match_planes_supports_vessel_target_and_coplanar_skip(
        self,
        mock_exec: MagicMock,
        _mock_sleep: MagicMock,
    ) -> None:
        kerbin = SimpleNamespace(name="Kerbin")
        tgt_sat = SimpleNamespace(
            name="Aging Kerbin AS-P Satellite 0-4T8",
            situation=SimpleNamespace(name="orbiting"),
            orbit=SimpleNamespace(body=kerbin, apoapsis_altitude=10_686_000.0),
        )
        ctx = _make_ctx()
        ctx.sc.bodies = {"Kerbin": kerbin}
        ctx.sc.vessels = [ctx.vessel, tgt_sat]
        ctx.mj.target_controller.normal_target_exists = True
        ctx.mj.maneuver_planner.operation_plane.error_message = ""
        ctx.vessel.orbit = SimpleNamespace(
            body=kerbin,
            relative_inclination=lambda _orb: math.radians(15.12),
        )

        res = maneuver.match_planes(ctx, "Aging Kerbin AS-P Satellite 0-4T8", time_ref="rel_highest_ad", wait_comms=False)
        self.assertIsInstance(res, Ok)
        self.assertIs(ctx.sc.target_vessel, tgt_sat)
        ctx.mj.maneuver_planner.operation_plane.make_nodes.assert_called_once()
        mock_exec.assert_called_once()

        # Co-planar vessel skips burn before touching TargetController.
        mock_exec.reset_mock()
        ctx.mj.maneuver_planner.operation_plane.make_nodes.reset_mock()
        ctx.vessel.orbit.relative_inclination = lambda _orb: math.radians(0.2)
        res_skip = maneuver.match_planes(ctx, "0-4T8", min_rel_inc_deg=0.5, wait_comms=False)
        self.assertIsInstance(res_skip, Ok)
        ctx.mj.maneuver_planner.operation_plane.make_nodes.assert_not_called()
        mock_exec.assert_not_called()

        # Unknown body/vessel raises ValueError.
        with self.assertRaises(ValueError):
            maneuver.match_planes(ctx, "Nonexistent Craft", wait_comms=False)

    @patch("fsw.maneuver.time.sleep", return_value=None)
    @patch("fsw.maneuver.execute_next_node", return_value=Ok(detail="burned"))
    @patch("fsw.maneuver.warp.warp_to")
    def test_change_apoapsis_target_node_and_moon_obstruction_avoidance(
        self,
        mock_warp: MagicMock,
        mock_exec: MagicMock,
        _mock_sleep: MagicMock,
    ) -> None:
        kerbin = SimpleNamespace(name="Kerbin", orbit=None)
        minmus = SimpleNamespace(name="Minmus", orbit=SimpleNamespace(body=kerbin))
        tgt_sat = SimpleNamespace(
            name="Damaged Kerbin SecS Satellite 9549V",
            situation=SimpleNamespace(name="orbiting"),
            orbit=SimpleNamespace(body=kerbin, apoapsis_altitude=16_880_000.0),
        )

        # 1. Target vessel locked and rel_nearest_ad resolved analytically to x_from_now (never raw rel_* to OpApoapsis).
        ctx = _make_ctx()
        ctx.sc.bodies = {"Kerbin": kerbin, "Minmus": minmus}
        ctx.sc.vessels = [ctx.vessel, tgt_sat]
        ctx.sc.ut = 5_000.0
        ctx.mj.target_controller.normal_target_exists = True
        ctx.vessel.orbit = SimpleNamespace(
            body=kerbin,
            period=1958.0,
            true_anomaly_at_an=lambda _tgt: 1.0,
            true_anomaly_at_dn=lambda _tgt: 4.14,
            ut_at_true_anomaly=lambda nu: 5_400.0 if nu < 2.0 else 6_380.0,
        )
        op = ctx.mj.maneuver_planner.operation_apoapsis
        op.error_message = ""
        res_tgt = maneuver.change_apoapsis(
            ctx,
            70_000.0,
            time_ref="rel_nearest_ad",
            target="9549V",
            wait_comms=False,
        )
        self.assertIsInstance(res_tgt, Ok)
        self.assertIs(ctx.sc.target_vessel, tgt_sat)
        self.assertEqual(op.new_apoapsis, 70_000_000.0)
        self.assertIs(op.time_selector.time_reference, ctx.mj.TimeReference.x_from_now)
        self.assertAlmostEqual(op.time_selector.lead_time, 400.0)
        mock_exec.assert_called_once()

        # 1b. rel_nearest_ad + avoid_obstruction recomputes lead_time after warping past Minmus SOI.
        mock_exec.reset_mock()
        mock_warp.reset_mock()
        op.make_nodes.reset_mock()
        ctx.sc.ut = 5_000.0
        ctx.vessel.orbit.ut_at_true_anomaly = lambda nu: (ctx.sc.ut + 300.0) if nu < 2.0 else (ctx.sc.ut + 1_200.0)
        n_rel_obs = MagicMock()
        n_rel_obs.orbit = SimpleNamespace(body=kerbin, next_orbit=SimpleNamespace(body=minmus))
        n_rel_obs.remove.side_effect = lambda: ctx.vessel.control.nodes.remove(n_rel_obs) if n_rel_obs in ctx.vessel.control.nodes else None
        n_rel_ok = MagicMock()
        n_rel_ok.orbit = SimpleNamespace(body=kerbin, next_orbit=None)
        n_rel_ok.remove.side_effect = lambda: ctx.vessel.control.nodes.remove(n_rel_ok) if n_rel_ok in ctx.vessel.control.nodes else None
        rel_seq = [n_rel_obs, n_rel_ok]
        rel_leads: list[float] = []

        def _make_rel_node() -> None:
            rel_leads.append(float(op.time_selector.lead_time))
            ctx.vessel.control.nodes = [rel_seq[min(len(rel_leads) - 1, len(rel_seq) - 1)]]

        op.make_nodes.side_effect = _make_rel_node
        mock_warp.side_effect = lambda _c, t_ut, **_kw: setattr(ctx.sc, "ut", t_ut)
        res_rel_avoid = maneuver.change_apoapsis(
            ctx,
            70_000.0,
            time_ref="rel_nearest_ad",
            target="9549V",
            avoid_obstruction=True,
            wait_comms=False,
        )
        self.assertIsInstance(res_rel_avoid, Ok)
        self.assertEqual(len(rel_leads), 2)
        self.assertAlmostEqual(rel_leads[0], 300.0)
        self.assertAlmostEqual(rel_leads[1], 300.0)
        self.assertAlmostEqual(mock_warp.call_args.args[1], 5_000.0 + 7_200.0)
        mock_warp.reset_mock()

        # 2. avoid_obstruction=True on x_from_now warps by integer LKO periods to preserve longitude phasing.
        mock_exec.reset_mock()
        op.make_nodes.reset_mock()
        ctx.sc.ut = 5_000.0
        n_obs = MagicMock()
        n_obs.orbit = SimpleNamespace(body=kerbin, next_orbit=SimpleNamespace(body=minmus))
        n_obs.remove.side_effect = lambda: ctx.vessel.control.nodes.remove(n_obs) if n_obs in ctx.vessel.control.nodes else None
        n_clear = MagicMock()
        n_clear.orbit = SimpleNamespace(body=kerbin, next_orbit=None)
        n_clear.remove.side_effect = lambda: ctx.vessel.control.nodes.remove(n_clear) if n_clear in ctx.vessel.control.nodes else None
        seq = [n_obs, n_clear]
        idx = {"i": 0}
        op.make_nodes.side_effect = lambda: (
            setattr(ctx.vessel.control, "nodes", [seq[min(idx["i"], len(seq) - 1)]]),
            idx.__setitem__("i", idx["i"] + 1),
        )
        mock_warp.side_effect = lambda _c, t_ut, **_kw: setattr(ctx.sc, "ut", t_ut)

        res_avoid = maneuver.change_apoapsis(
            ctx,
            47_609.0,
            time_ref="x_from_now",
            lead_time=450.0,
            avoid_obstruction=True,
            wait_comms=False,
        )
        self.assertIsInstance(res_avoid, Ok)
        mock_warp.assert_called_once()
        # ceil(7200 / 1958) = 4 integer orbits -> 4 * 1958 = 7832 s added to UT 5000.
        self.assertAlmostEqual(mock_warp.call_args.args[1], 5_000.0 + 4 * 1958.0)
        mock_exec.assert_called_once()

    @patch("fsw.maneuver.time.sleep", return_value=None)
    @patch("fsw.maneuver.execute_next_node", return_value=Ok(detail="burned"))
    def test_change_inclination_target_lan_deg_selects_sign_or_aborts(
        self,
        mock_exec: MagicMock,
        mock_sleep: MagicMock,
    ) -> None:
        ctx = _make_ctx()
        ctx.vessel.orbit = SimpleNamespace(time_to_apoapsis=18_500.0)
        op = ctx.mj.maneuver_planner.operation_inclination
        op.error_message = ""
        lan_by_sign = {1: 251.1, -1: 71.2}

        def _make_lan_node() -> None:
            sign = 1 if op.new_inclination >= 0 else -1
            node = MagicMock()
            node.orbit = SimpleNamespace(longitude_of_ascending_node=math.radians(lan_by_sign[sign]))
            node.remove.side_effect = lambda: ctx.vessel.control.nodes.clear()
            ctx.vessel.control.nodes = [node]

        op.make_nodes.side_effect = _make_lan_node

        # 1. apoapsis resolves to x_from_now(time_to_apoapsis); mirrored LAN flips sign and burns after 0.1 s settle.
        res = maneuver.change_inclination(
            ctx,
            156.21,
            time_ref="apoapsis",
            target_lan_deg=71.11,
            wait_comms=False,
        )
        self.assertIsInstance(res, Ok)
        self.assertIs(op.time_selector.time_reference, ctx.mj.TimeReference.x_from_now)
        self.assertAlmostEqual(op.time_selector.lead_time, 18_500.0)
        self.assertAlmostEqual(op.new_inclination, -156.21)
        self.assertEqual(mock_sleep.call_count, 2)
        mock_exec.assert_called_once()

        # 2. Both signs miss target LAN -> aborts cleanly BEFORE ignition.
        mock_exec.reset_mock()
        lan_by_sign[-1] = 250.5
        res_fail = maneuver.change_inclination(
            ctx,
            156.21,
            time_ref="apoapsis",
            target_lan_deg=71.11,
            wait_comms=False,
        )
        self.assertIsInstance(res_fail, Failed)
        self.assertEqual(ctx.vessel.control.nodes, [])
        mock_exec.assert_not_called()

    def test_craft_wait_skips_on_dry_run_and_sleeps_live(self) -> None:
        from fsw.craft import Craft

        mission = SimpleNamespace(ctx=_make_ctx(), dry_run=True)
        craft = Craft(mission)
        with patch("fsw.craft.time.sleep") as mock_sleep:
            craft.wait(10.0, label="hold")
        mock_sleep.assert_not_called()

        mission.dry_run = False
        now = {"t": 100.0}

        def _fake_sleep(dt: float) -> None:
            now["t"] += dt

        with (
            patch("fsw.craft.time.monotonic", side_effect=lambda: now["t"]),
            patch("fsw.craft.time.sleep", side_effect=_fake_sleep) as mock_sleep,
        ):
            craft.wait(1.2, label="contract hold")
        self.assertGreaterEqual(now["t"], 101.2)
        self.assertEqual(mock_sleep.call_count, 3)

    @patch("fsw.maneuver.execute_next_node", return_value=Ok(detail="burned"))
    def test_circularize_supports_x_from_now_lead_time(self, mock_exec: MagicMock) -> None:
        ctx = _make_ctx()
        op = ctx.mj.maneuver_planner.operation_circularize
        op.error_message = ""

        res = maneuver.circularize(ctx, time_ref="x_from_now", lead_time=60.0, wait_comms=False)
        self.assertIsInstance(res, Ok)
        self.assertIs(op.time_selector.time_reference, ctx.mj.TimeReference.x_from_now)
        self.assertAlmostEqual(op.time_selector.lead_time, 60.0)
        op.make_nodes.assert_called_once()
        mock_exec.assert_called_once()


class TestWarpDaylight(unittest.TestCase):
    @staticmethod
    def _make_orbital_ctx(
        *,
        ut_now: float = 10_000.0,
        period: float = 2160.0,
        orbit_radius: float = 750_000.0,
        body_radius: float = 600_000.0,
        start_angle_deg: float = 0.0,
        polar_sunlit: bool = False,
        situation: str = "orbiting",
        autowarp: bool = True,
        dry_run: bool = False,
    ) -> MagicMock:
        ctx = _make_ctx()
        ctx.autowarp = autowarp
        ctx.dry_run = dry_run
        ctx.sc.ut = ut_now
        ctx.vessel.situation = SimpleNamespace(name=situation)

        frame = object()
        body = MagicMock()
        body.name = "Kerbin"
        body.is_star = False
        body.equatorial_radius = body_radius
        body.has_atmosphere = True
        body.atmosphere_depth = 70_000.0
        body.non_rotating_reference_frame = frame
        body.position.return_value = (0.0, 0.0, 0.0)

        sun = MagicMock()
        sun.position.return_value = (1.0e10, 0.0, 0.0)
        ctx.sc.bodies = {"Sun": sun, "Kerbin": body}

        theta0 = math.radians(start_angle_deg)
        omega = 2.0 * math.pi / period

        def _pos_at(ut: float, _frame: object) -> tuple[float, float, float]:
            ang = theta0 + omega * (ut - ut_now)
            if polar_sunlit:
                return (0.0, orbit_radius * math.cos(ang), orbit_radius * math.sin(ang))
            return (orbit_radius * math.cos(ang), 0.0, orbit_radius * math.sin(ang))

        orbit = MagicMock()
        orbit.body = body
        orbit.eccentricity = 0.0
        orbit.period = period
        orbit.position_at.side_effect = _pos_at
        ctx.vessel.orbit = orbit
        ctx.vessel.flight.return_value.mean_altitude = orbit_radius - body_radius
        return ctx

    def test_daylight_with_sufficient_time_remaining_does_not_warp(self) -> None:
        from fsw import warp

        # At 0 deg (noon): sunset is at ~125.3 deg (~752 s away >= 600 s).
        ctx = self._make_orbital_ctx(start_angle_deg=0.0)
        with patch("fsw.warp.warp_to") as mock_warp_to:
            warped = warp.warp_to_daylight(ctx, min_daylight_s=600.0)
        self.assertFalse(warped)
        mock_warp_to.assert_not_called()

    def test_near_sunset_warps_across_night_to_sunrise(self) -> None:
        from fsw import warp

        # At 90 deg: sunset is ~212 s away (< 600 s); sunrise is at ~234.7 deg (~868 s away).
        ctx = self._make_orbital_ctx(start_angle_deg=90.0)
        with patch("fsw.warp.warp_to") as mock_warp_to:
            warped = warp.warp_to_daylight(ctx, min_daylight_s=600.0)
        self.assertTrue(warped)
        mock_warp_to.assert_called_once()
        target_ut = mock_warp_to.call_args.args[1]
        expected_sunrise = 10_000.0 + (234.7 - 90.0) / 360.0 * 2160.0 + 15.0
        self.assertAlmostEqual(target_ut, expected_sunrise, delta=5.0)
        self.assertEqual(mock_warp_to.call_args.kwargs["label"], "orbital sunrise")

    def test_in_shadow_warps_to_sunrise(self) -> None:
        from fsw import warp

        # At 180 deg (midnight): sunrise is at ~234.7 deg (~328 s away).
        ctx = self._make_orbital_ctx(start_angle_deg=180.0)
        with patch("fsw.warp.warp_to") as mock_warp_to:
            warped = warp.warp_to_daylight(ctx, min_daylight_s=600.0)
        self.assertTrue(warped)
        mock_warp_to.assert_called_once()
        target_ut = mock_warp_to.call_args.args[1]
        expected_sunrise = 10_000.0 + (234.7 - 180.0) / 360.0 * 2160.0 + 15.0
        self.assertAlmostEqual(target_ut, expected_sunrise, delta=5.0)

    def test_always_sunlit_polar_orbit_does_not_warp(self) -> None:
        from fsw import warp

        ctx = self._make_orbital_ctx(start_angle_deg=0.0, polar_sunlit=True)
        with patch("fsw.warp.warp_to") as mock_warp_to:
            warped = warp.warp_to_daylight(ctx, min_daylight_s=600.0)
        self.assertFalse(warped)
        mock_warp_to.assert_not_called()

    def test_guards_dry_run_no_autowarp_and_non_orbital(self) -> None:
        from fsw import warp

        for kwargs in (
            {"start_angle_deg": 180.0, "dry_run": True},
            {"start_angle_deg": 180.0, "autowarp": False},
            {"start_angle_deg": 180.0, "situation": "landed"},
        ):
            ctx = self._make_orbital_ctx(**kwargs)
            with patch("fsw.warp.warp_to") as mock_warp_to:
                self.assertFalse(warp.warp_to_daylight(ctx, min_daylight_s=600.0))
            mock_warp_to.assert_not_called()

        # Craft wrapper also respects mission.dry_run
        mission = SimpleNamespace(ctx=self._make_orbital_ctx(start_angle_deg=180.0), dry_run=True)
        craft = Craft(mission)
        with patch("fsw.warp.warp_to") as mock_warp_to:
            self.assertFalse(craft.warp_to_daylight(min_daylight_s=600.0))
        mock_warp_to.assert_not_called()


if __name__ == "__main__":
    unittest.main()
