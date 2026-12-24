"""Offline unit tests for SSTO, spaceplane return, atmospheric AGL floor, and runway upgrades."""

from __future__ import annotations

import json
import math
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import MagicMock, patch

from fsw import aircraft, geo, recorder, reentry, spaceplane
from fsw.outcomes import BurnedOut, Failed, Ok


def _make_ctx() -> MagicMock:
    ctx = MagicMock()
    ctx.autowarp = False
    ctx.recorder = None
    ctx.status_line.return_value = "Alt 100.0 km | Pe 100.0 km"
    ctx.diagnostic_line.return_value = "DIAG"
    ctx.sc.ut = 10_000.0
    ctx.sc.rails_warp_factor = 0
    ctx.sc.physics_warp_factor = 0
    ctx.sc.SASMode.stability_assist = "stability_assist"
    ctx.mj.SmartASSInterfaceMode.surface = "surface_iface"
    ctx.mj.SmartASSAutopilotMode.surface = "surface"
    ctx.mj.SmartASSAutopilotMode.surface_prograde = "surface_prograde"
    ctx.mj.SmartASSAutopilotMode.prograde = "prograde"
    ctx.mj.SmartASSAutopilotMode.off = "off"
    ctx.vessel.name = "Helios 2"
    ctx.vessel.crew_count = 0
    ctx.vessel.comms.can_communicate = True
    ctx.vessel.control.state = SimpleNamespace(name="full")
    ctx.vessel.control.sas = False
    ctx.vessel.control.rcs = False
    ctx.vessel.control.abort = False
    ctx.vessel.control.brakes = False
    ctx.vessel.control.gear = False
    ctx.vessel.control.throttle = 0.0
    ctx.vessel.control.nodes = []
    ctx.vessel.parts.engines = []
    ctx.vessel.parts.all = []
    ctx.vessel.resources.amount.return_value = 500.0
    ctx.vessel.available_thrust = 400_000.0
    ctx.vessel.orbit.body.name = "Kerbin"
    ctx.vessel.orbit.body.equatorial_radius = 600_000.0
    ctx.vessel.orbit.body.reference_frame = "srf"
    return ctx


class _FakeRapier:
    """Minimal mock for a KSP RAPIER multimodal engine."""

    def __init__(self, mode: str = "AirBreathing", *, raise_on_set: bool = False) -> None:
        self.has_modes = True
        self.auto_mode_switch = True
        self.active = True
        self.flameout = False
        self.available_thrust = 180_000.0
        self.modes = {"AirBreathing": object(), "ClosedCycle": object()}
        self._mode = mode
        self._raise_on_set = raise_on_set
        self.toggled = 0

    @property
    def mode(self) -> str:
        return self._mode

    @mode.setter
    def mode(self, value: str) -> None:
        if self._raise_on_set:
            raise RuntimeError("readonly")
        self._mode = value

    def toggle_mode(self) -> None:
        self.toggled += 1
        self._mode = "ClosedCycle" if self._mode == "AirBreathing" else "AirBreathing"


class TestAircraftRunwayAndAgl(unittest.TestCase):
    def tearDown(self) -> None:
        recorder.clear_guidance_status()

    def test_desert_runway_gates_geometry_and_clearance(self) -> None:
        self.assertIn("desert_18", aircraft.RUNWAY_GATES)
        self.assertIn("desert_36", aircraft.RUNWAY_GATES)

        g18 = aircraft.RUNWAY_GATES["desert_18"]
        g36 = aircraft.RUNWAY_GATES["desert_36"]

        # Runway 18: north of threshold (-6.448288, -144.038171), heading 180, >= 600 m AGL over 822 m floor
        self.assertEqual(g18.heading_deg, 180.0)
        self.assertEqual(g18.runway_query, "desert")
        self.assertEqual(g18.prefer_end, "18")
        self.assertGreaterEqual(g18.alt_m - 822.05, 600.0)
        d18 = geo.great_circle_distance_m(g18.lat_deg, g18.lon_deg, -6.448288, -144.038171, 600_000.0)
        self.assertAlmostEqual(d18, 12_000.0, delta=400.0)

        # Runway 36: south of threshold (-6.599329, -144.040598), heading 360, >= 600 m AGL over 822 m floor
        self.assertEqual(g36.heading_deg, 360.0)
        self.assertEqual(g36.runway_query, "desert")
        self.assertEqual(g36.prefer_end, "36")
        self.assertGreaterEqual(g36.alt_m - 821.93, 600.0)
        d36 = geo.great_circle_distance_m(g36.lat_deg, g36.lon_deg, -6.599329, -144.040598, 600_000.0)
        self.assertAlmostEqual(d36, 12_000.0, delta=400.0)

        # _match_runway auto-selects Desert 18 vs 36 by heading and explicit prefer_end
        runways = ["Desert Runway 18", "Desert Runway 36"]
        self.assertEqual(aircraft._match_runway(runways, "desert", 175.0), "Desert Runway 18")
        self.assertEqual(aircraft._match_runway(runways, "desert", 5.0), "Desert Runway 36")
        self.assertEqual(aircraft._match_runway(runways, "desert", 175.0, prefer_end="36"), "Desert Runway 36")

    def test_agl_floor_clamping_and_cruise_bump(self) -> None:
        # Flat sea-level terrain -> base altitude preserved
        self.assertEqual(aircraft._clamp_cruise_altitude_m(1800.0, 0.0, 400.0), 1800.0)
        # Mountain 2200 m -> climbs immediately to 2600 m
        bumped = aircraft._clamp_cruise_altitude_m(1800.0, 2200.0, 400.0, prev_cmd_alt_m=1800.0)
        self.assertEqual(bumped, 2600.0)
        # After ridge drops back to 100 m -> steps down smoothly by max_descent_step_m
        step1 = aircraft._clamp_cruise_altitude_m(1800.0, 100.0, 400.0, prev_cmd_alt_m=bumped, max_descent_step_m=150.0)
        self.assertEqual(step1, 2450.0)
        # Floor disabled (min_agl_m=0) -> base altitude
        self.assertEqual(aircraft._clamp_cruise_altitude_m(1800.0, 2200.0, 0.0), 1800.0)

        # End-to-end cruise_to_coords bumps ap.altitude_target over high terrain
        ctx = _make_ctx()
        body = ctx.vessel.orbit.body
        body.surface_height.return_value = 2100.0
        ctx.vessel.situation.name = "flying"
        ctx.vessel.biome = "Mountains"
        ctx.mj.aircraft_autopilot.enabled = True

        step_state = {"i": 0}
        samples = [
            SimpleNamespace(
                latitude=0.0,
                longitude=-76.0,
                mean_altitude=2300.0,
                surface_altitude=200.0,
                speed=155.0,
                horizontal_speed=155.0,
                vertical_speed=5.0,
                heading=90.0,
                pitch=4.0,
                roll=0.0,
            ),
            SimpleNamespace(
                latitude=0.0,
                longitude=-74.7,
                mean_altitude=2500.0,
                surface_altitude=400.0,
                speed=155.0,
                horizontal_speed=155.0,
                vertical_speed=0.0,
                heading=90.0,
                pitch=0.0,
                roll=0.0,
            ),
        ]

        def _flight(_rf=None):
            return samples[min(step_state["i"], len(samples) - 1)]

        ctx.vessel.flight.side_effect = _flight

        def _advance(_dt: float) -> None:
            step_state["i"] += 1

        with (
            patch("fsw.aircraft.time.sleep", side_effect=_advance),
            patch("fsw.aircraft.time.monotonic", side_effect=[10.0, 12.0, 14.0, 16.0, 18.0]),
        ):
            res = aircraft.cruise_to_coords(ctx, 0.0, -74.6, alt_m=1800.0, min_agl_m=400.0, arrival_km=2.0)

        self.assertIsInstance(res, Ok)
        self.assertEqual(ctx.mj.aircraft_autopilot.altitude_target, 2500.0)

    def test_clear_aircraft_thrust_limiters_clears_all_seven_sticky_flags(self) -> None:
        ctx = _make_ctx()
        thrust = SimpleNamespace(
            limit_dynamic_pressure=True,
            limit_acceleration=True,
            limit_to_prevent_overheats=True,
            limit_to_prevent_flameout=True,
            differential_throttle=True,
            limit_throttle=True,
            limiter_min_throttle=True,
        )
        ctx.mj.utilities.thrust = thrust

        aircraft._clear_aircraft_thrust_limiters(ctx)

        for attr in (
            "limit_dynamic_pressure",
            "limit_acceleration",
            "limit_to_prevent_overheats",
            "limit_to_prevent_flameout",
            "differential_throttle",
            "limit_throttle",
            "limiter_min_throttle",
        ):
            self.assertFalse(getattr(thrust, attr), f"{attr} should be cleared to False")

    def test_island_27_mm_patch_exists_and_balanced(self) -> None:
        patch_path = Path(__file__).resolve().parent.parent / "mods" / "OOPS_Patches" / "GameData" / "MechJeb_Island27Fix.cfg"
        self.assertTrue(patch_path.is_file())
        text = patch_path.read_text(encoding="utf-8")
        self.assertEqual(text.count("{"), text.count("}"))
        self.assertIn("Island?Runway?27", text)
        self.assertIn("-71.852408", text)
        self.assertIn("-71.965488", text)


class TestReentrySpaceplaneProfile(unittest.TestCase):
    @patch("fsw.reentry.time.sleep", return_value=None)
    @patch("fsw.reentry.execute_next_node")
    @patch("fsw.reentry.warp.warp_to")
    def test_deorbit_to_ksc_spaceplane_profile_configures_aoa_and_zero_bias(
        self,
        _mock_warp: MagicMock,
        mock_exec: MagicMock,
        _mock_sleep: MagicMock,
    ) -> None:
        mock_exec.return_value = Ok(detail="burned")
        ctx = _make_ctx()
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
        sun.position.return_value = (-73.8, 0.0, 0.0)
        ctx.sc.bodies = {"Sun": sun}

        orbit = MagicMock()
        orbit.body = body
        orbit.eccentricity = 0.001
        orbit.periapsis_altitude = 100_000.0
        orbit.inclination = math.radians(0.1)
        orbit.period = 1950.0
        orbit.semi_major_axis = 700_000.0
        orbit.position_at.return_value = (-170.0, 0.0, 0.0)
        orbit.velocity_at.return_value = (0.0, 2245.0, 0.0)

        ctx.vessel.orbit = orbit
        ctx.vessel.flight.return_value.longitude = -165.0
        ctx.vessel.flight.return_value.mean_altitude = 100_000.0

        created_node = MagicMock()
        created_node.orbit.periapsis_altitude = 36_000.0
        ctx.vessel.control.add_node.return_value = created_node

        dp = SimpleNamespace(
            entry=SimpleNamespace(mode=None, angle=None),
            high_altitude=SimpleNamespace(mode=None, angle=None),
            low_altitude=SimpleNamespace(mode=None, angle=None),
            final_approach=SimpleNamespace(mode=None, angle=None),
            save=MagicMock(),
        )
        tr = MagicMock()
        tr.available = True
        tr.descent_profile = dp
        tr.DescentProfileMode.angle_of_attack = "aoa_enum"
        tr.impact_position.return_value = (-73.8, -0.05, 0.0)
        patch_obj = MagicMock()
        patch_obj.body.name = "Kerbin"
        patch_obj.end_ut = 51_500.0
        patch_obj.atmospheric_trajectory.return_value = []
        tr.impact_patch.return_value = patch_obj
        ctx.conn.trajectories = tr

        with patch("fsw.reentry._retrograde_dv_for_pe", return_value=75.0):
            res = reentry.deorbit_to_ksc(
                ctx,
                pe_km=36.0,
                target_lat=-0.05,
                target_lon=-73.8,
                profile="spaceplane",
                autowarp=False,
                wait_comms=False,
            )

        self.assertIsInstance(res, Ok)
        self.assertEqual(
            (dp.entry.angle, dp.high_altitude.angle, dp.low_altitude.angle, dp.final_approach.angle),
            reentry.SPACEPLANE_DESCENT_ANGLES,
        )
        self.assertEqual(reentry.SPACEPLANE_DESCENT_ANGLES, (25.0, 25.0, 15.0, 15.0))
        dp.save.assert_called_once()
        for node in (dp.entry, dp.high_altitude, dp.low_altitude, dp.final_approach):
            self.assertEqual(node.mode, "aoa_enum")
        # Default sm_sep_bias_deg for spaceplane is 0.0 -> aims directly at target_lon (-73.8)
        body.surface_position.assert_called_once_with(-0.05, -73.8, "srf")

        # Spaceplane profile defaults (when pe_km & target_lon omitted): Pe 34 km, lon -79.5, 8 km gate crossing
        body.surface_position.reset_mock()
        dp.save.reset_mock()
        # Surface impact is far east (-73.0), while atmospheric_trajectory crosses 8.0 km right over ridge (-79.5).
        # Use spherical coordinates on radius 600 km so sqrt(x^2+y^2+z^2)-R equals exact altitude.
        r0 = 600_000.0
        body.longitude_at_position.side_effect = lambda pos, _rf: (
            math.degrees(math.atan2(pos[2], pos[0]))
            if math.sqrt(pos[0] ** 2 + pos[1] ** 2 + pos[2] ** 2) > 100_000.0
            else float(pos[0])
        )
        body.latitude_at_position.side_effect = lambda pos, _rf: (
            math.degrees(math.asin(max(-1.0, min(1.0, pos[1] / math.sqrt(pos[0] ** 2 + pos[1] ** 2 + pos[2] ** 2)))))
            if math.sqrt(pos[0] ** 2 + pos[1] ** 2 + pos[2] ** 2) > 100_000.0
            else float(pos[1])
        )

        def _sph(alt_m: float, lat_deg: float, lon_deg: float) -> tuple[float, float, float]:
            r = r0 + alt_m
            lat_r, lon_r = math.radians(lat_deg), math.radians(lon_deg)
            return (
                r * math.cos(lat_r) * math.cos(lon_r),
                r * math.sin(lat_r),
                r * math.cos(lat_r) * math.sin(lon_r),
            )

        p_hi = _sph(12_000.0, -0.05, -81.5)
        p_lo = _sph(4_000.0, -0.05, -77.5)
        patch_obj.atmospheric_trajectory.return_value = [
            (51_100.0, p_hi[0], p_hi[1], p_hi[2]),
            (51_300.0, p_lo[0], p_lo[1], p_lo[2]),
        ]
        tr.impact_position.return_value = (-73.0, -0.05, 0.0)
        pe_radii_seen: list[float] = []

        def _rec_sp_dv(_r, _v, target_pe_r, _mu):
            pe_radii_seen.append(target_pe_r)
            return 70.0

        with patch("fsw.reentry._retrograde_dv_for_pe", side_effect=_rec_sp_dv):
            res_def = reentry.deorbit_to_ksc(ctx, profile="spaceplane", autowarp=False, wait_comms=False)

        self.assertIsInstance(res_def, Ok)
        self.assertAlmostEqual(pe_radii_seen[0], 634_000.0, places=1)
        body.surface_position.assert_called_once_with(-0.05, -79.5, "srf")
        dp.save.assert_called_once()
        # Converged directly on the 8.0 km interpolated ridge crossing (~-79.5 deg), ignoring -73.0 surface impact
        self.assertIn("-79.5", res_def.detail)

        # Invalid profile returns Failed cleanly
        bad = reentry.deorbit_to_ksc(ctx, profile="glider", autowarp=False, wait_comms=False)
        self.assertIsInstance(bad, Failed)


class TestSpaceplaneHelpersAndFlights(unittest.TestCase):
    def tearDown(self) -> None:
        recorder.clear_guidance_status()

    def test_multimodal_sync_switchover_and_fallback(self) -> None:
        r1 = _FakeRapier("AirBreathing")
        r2 = _FakeRapier("AirBreathing", raise_on_set=True)
        non_mm = SimpleNamespace(has_modes=False, auto_mode_switch=True)
        vessel = SimpleNamespace(parts=SimpleNamespace(engines=[r1, r2, non_mm]))

        disabled = spaceplane._disable_auto_mode_switch(vessel)
        self.assertEqual(disabled, 2)
        self.assertFalse(r1.auto_mode_switch)
        self.assertFalse(r2.auto_mode_switch)

        switched = spaceplane._switch_multimodal_mode(vessel, "ClosedCycle")
        self.assertEqual(switched, 2)
        self.assertEqual(r1.mode, "ClosedCycle")
        self.assertEqual(r2.mode, "ClosedCycle")
        self.assertEqual(r2.toggled, 1)

        # Switching back to AirBreathing
        switched_back = spaceplane._switch_multimodal_mode(vessel, "AirBreathing")
        self.assertEqual(switched_back, 2)
        self.assertEqual(r1.mode, "AirBreathing")
        self.assertEqual(r2.mode, "AirBreathing")

    def test_launch_azimuth_and_ksc_gate_picker(self) -> None:
        self.assertAlmostEqual(spaceplane._launch_azimuth_deg(0.0, 0.0), 90.0)
        self.assertAlmostEqual(spaceplane._launch_azimuth_deg(30.0, 0.0), 60.0)
        self.assertAlmostEqual(spaceplane._launch_azimuth_deg(-30.0, 0.0), 120.0)
        self.assertAlmostEqual(spaceplane._launch_azimuth_deg(90.0, 0.0), 0.0)

        self.assertEqual(spaceplane._pick_ksc_runway_gate(-82.0, "auto"), ("ksc_09", "09"))
        self.assertEqual(spaceplane._pick_ksc_runway_gate(-70.0, "auto"), ("ksc_27", "27"))
        self.assertEqual(spaceplane._pick_ksc_runway_gate(-82.0, "27"), ("ksc_27", "27"))
        self.assertEqual(spaceplane._pick_ksc_runway_gate(-70.0, "09"), ("ksc_09", "09"))

    @patch("fsw.spaceplane.play_jingle", return_value=None)
    @patch("fsw.spaceplane.clear_nodes")
    @patch("fsw.spaceplane.circularize", return_value=Ok(detail="circ"))
    @patch("fsw.spaceplane.takeoff_runway", return_value=Ok(detail="airborne"))
    def test_ssto_to_orbit_full_state_transitions_and_thermal_pitchup(
        self,
        mock_takeoff: MagicMock,
        mock_circ: MagicMock,
        _mock_clear: MagicMock,
        _mock_jingle: MagicMock,
    ) -> None:
        ctx = _make_ctx()
        r1 = _FakeRapier("AirBreathing")
        r2 = _FakeRapier("AirBreathing")
        ctx.vessel.parts.engines = [r1, r2]
        hot_part = SimpleNamespace(skin_temperature=800.0)
        ctx.vessel.parts.all = [hot_part]
        ctx.vessel.situation.name = "landed"

        # Sequence of flight telemetry frames:
        # 0: initial check (on runway)
        # 1: climb < 12 km -> climb_pitch_deg (12)
        # 2: speedrun >= 12 km + overtemp -> speedrun_pitch_deg (6) + 3 deg thermal bias = 9
        # 3: switchover at 24 km >= switch_max_alt_km -> ClosedCycle + rocket_pitch_deg (18) + bias
        # 4: 40 km -> surface_prograde
        # 5: 55 km, Ap >= 100 km -> MECO + prograde
        # 6: 71 km, Ap 100 km -> exit to circularize
        frames = [
            (100.0, 100.0, 0.0, 0.0, 800.0),
            (6_000.0, 8_000.0, -500_000.0, 450.0, 900.0),
            (14_000.0, 18_000.0, -450_000.0, 1050.0, 2200.0),
            (24_000.0, 35_000.0, -300_000.0, 1380.0, 1800.0),
            (40_000.0, 72_000.0, -100_000.0, 1850.0, 1200.0),
            (55_000.0, 101_000.0, 10_000.0, 2150.0, 900.0),
            (71_000.0, 100_500.0, 20_000.0, 2120.0, 600.0),
        ]
        idx = {"i": 0}
        pitches_seen: list[float] = []
        modes_seen: list[str] = []

        orig_surf = spaceplane._set_smart_ass_surface
        orig_aoa = spaceplane._set_smart_ass_aoa

        def _rec_surf(c, hdg, pitch, roll=0.0):
            pitches_seen.append(pitch)
            modes_seen.append("surf")
            orig_surf(c, hdg, pitch, roll)

        def _rec_aoa(c, aoa, roll=0.0):
            modes_seen.append(f"aoa:{aoa}")
            orig_aoa(c, aoa, roll)

        def _flight(_rf=None):
            alt_m, ap_m, pe_m, spd, skin = frames[min(idx["i"], len(frames) - 1)]
            ctx.vessel.orbit.apoapsis_altitude = ap_m
            ctx.vessel.orbit.periapsis_altitude = pe_m
            hot_part.skin_temperature = skin
            return SimpleNamespace(
                latitude=0.0,
                longitude=-74.5,
                mean_altitude=alt_m,
                surface_altitude=alt_m,
                speed=spd,
                vertical_speed=120.0,
                pitch=10.0,
                roll=0.0,
                heading=90.0,
            )

        ctx.vessel.flight.side_effect = _flight

        def _advance(_dt: float) -> None:
            idx["i"] += 1
            ctx.sc.ut += 2.0

        with (
            patch("fsw.spaceplane._set_smart_ass_surface", side_effect=_rec_surf),
            patch("fsw.spaceplane._set_smart_ass_aoa", side_effect=_rec_aoa),
            patch("fsw.spaceplane.time.sleep", side_effect=_advance),
            patch("fsw.spaceplane.time.monotonic", side_effect=[float(t * 2) for t in range(1, 30)]),
        ):
            res = spaceplane.ssto_to_orbit(ctx, alt_km=100.0, max_skin_temp_k=2100.0)

        self.assertIsInstance(res, Ok)
        mock_takeoff.assert_called_once()
        mock_circ.assert_called_once_with(ctx, time_ref="apoapsis", execute=True, wait_comms=True)
        # Both RAPIERs switched synchronously to ClosedCycle with auto_mode_switch disabled
        self.assertEqual(r1.mode, "ClosedCycle")
        self.assertEqual(r2.mode, "ClosedCycle")
        self.assertFalse(r1.auto_mode_switch)
        self.assertFalse(r2.auto_mode_switch)
        # Pitch schedule: climb 12 -> speedrun 6+3 thermal=9 -> rocket 18+2 (decayed thermal) = 20
        self.assertIn(12.0, pitches_seen)
        self.assertIn(9.0, pitches_seen)
        self.assertTrue(any(m.startswith("aoa:") for m in modes_seen))

    @patch("fsw.spaceplane.takeoff_runway", return_value=Ok(detail="airborne"))
    @patch("fsw.spaceplane.time.sleep", return_value=None)
    def test_ssto_to_orbit_returns_burned_out_when_propellant_empty(
        self,
        _mock_sleep: MagicMock,
        _mock_takeoff: MagicMock,
    ) -> None:
        ctx = _make_ctx()
        r1 = _FakeRapier("ClosedCycle")
        ctx.vessel.parts.engines = [r1]
        ctx.vessel.situation.name = "flying"
        ctx.vessel.available_thrust = 0.0
        ctx.vessel.orbit.apoapsis_altitude = 45_000.0
        ctx.vessel.orbit.periapsis_altitude = -100_000.0
        ctx.vessel.flight.return_value = SimpleNamespace(
            latitude=0.0,
            longitude=-74.0,
            mean_altitude=25_000.0,
            surface_altitude=25_000.0,
            speed=1300.0,
            vertical_speed=50.0,
            pitch=15.0,
            roll=0.0,
            heading=90.0,
        )

        res = spaceplane.ssto_to_orbit(ctx, alt_km=100.0)
        self.assertIsInstance(res, BurnedOut)

    @patch("fsw.spaceplane.autoland_runway", return_value=Ok(detail="Stopped on KSC Runway 09"))
    @patch("fsw.spaceplane.align_approach_gate", return_value=Ok(detail="Gate ksc_09"))
    @patch("fsw.spaceplane.warp.warp_to_altitude")
    def test_land_spaceplane_at_ksc_aoa_blackout_airbrakes_and_handoff(
        self,
        mock_warp_alt: MagicMock,
        mock_gate: MagicMock,
        mock_autoland: MagicMock,
    ) -> None:
        ctx = _make_ctx()
        ctx.vessel.crew_count = 0  # Uncrewed -> exercises plasmaBlackout SAS handoff
        r1 = _FakeRapier("ClosedCycle")
        r2 = _FakeRapier("ClosedCycle")
        ctx.vessel.parts.engines = [r1, r2]
        skin_part = SimpleNamespace(skin_temperature=500.0)
        ctx.vessel.parts.all = [skin_part]
        ctx.vessel.situation.name = "sub_orbital"
        ctx.vessel.orbit.periapsis_altitude = 32_000.0

        # Frames: (alt_m, spd_ms, mach, skin_k, lon_deg, can_comm)
        # 0: initial 80 km -> triggers warp_to_altitude(72.0)
        # 1: 65 km, 2100 m/s -> AoA 30 deg, Smart A.S.S. active, airbrakes off
        # 2: 50 km, 1950 m/s, M6.0, 1400 K, can_comm=False -> uncrewed blackout SAS handoff (stability_assist), brakes off
        # 3: 24 km, 1100 m/s, M3.5, 950 K, can_comm=True -> blackout cleared -> Smart A.S.S. AoA 20 deg, brakes still off (M>=1.8 & skin>=900)
        # 4: 13 km, 420 m/s, M1.4, 700 K, lon=-82.0 (7.4 deg W of KSC) -> AoA 15 deg, airbrakes DEPLOYED (M<1.8 & skin<900)
        # 5: 12 km, 410 m/s, M1.4, 950 K -> skin spike >= 900 K -> airbrakes RETRACTED
        # 6: 9 km, 260 m/s, M0.8, 400 K, lon=-80.0 -> AirBreathing switch + ksc_09 gate + autoland
        frames = [
            (80_000.0, 2200.0, 7.0, 400.0, -110.0, True),
            (65_000.0, 2100.0, 6.8, 500.0, -100.0, True),
            (50_000.0, 1950.0, 6.0, 1400.0, -92.0, False),
            (24_000.0, 1100.0, 3.5, 950.0, -86.0, True),
            (13_000.0, 420.0, 1.4, 700.0, -82.0, True),
            (12_000.0, 410.0, 1.4, 950.0, -81.0, True),
            (9_000.0, 260.0, 0.8, 400.0, -80.0, True),
        ]
        idx = {"i": 0}
        aoas_seen: list[float] = []
        sas_history: list[bool] = []
        brakes_history: list[bool] = []

        orig_aoa = spaceplane._set_smart_ass_aoa

        def _rec_aoa(c, aoa, roll=0.0):
            aoas_seen.append(aoa)
            orig_aoa(c, aoa, roll)

        def _flight(_rf=None):
            alt_m, spd, mach, skin, lon, can_comm = frames[min(idx["i"], len(frames) - 1)]
            skin_part.skin_temperature = skin
            ctx.vessel.comms.can_communicate = can_comm
            return SimpleNamespace(
                latitude=-0.05,
                longitude=lon,
                mean_altitude=alt_m,
                surface_altitude=alt_m,
                speed=spd,
                mach=mach,
                vertical_speed=-40.0,
                pitch=10.0,
                roll=0.0,
                heading=90.0,
            )

        ctx.vessel.flight.side_effect = _flight

        def _advance(_dt: float) -> None:
            sas_history.append(bool(ctx.vessel.control.sas))
            brakes_history.append(bool(ctx.vessel.control.brakes))
            idx["i"] += 1

        def _after_warp(*_args, **_kwargs) -> None:
            idx["i"] = 1

        mock_warp_alt.side_effect = _after_warp

        with (
            patch("fsw.spaceplane._set_smart_ass_aoa", side_effect=_rec_aoa),
            patch("fsw.spaceplane.time.sleep", side_effect=_advance),
        ):
            res = spaceplane.land_spaceplane_at_ksc(ctx, drag_chute_parts=("oops-prs-radial-2",))

        # Verify 4-band AoA matches flat Trajectories spaceplane bands (25, 25, 15, 15)
        self.assertEqual(spaceplane._reentry_target_aoa(40.0), 25.0)
        self.assertEqual(spaceplane._reentry_target_aoa(24.0), 25.0)
        self.assertEqual(spaceplane._reentry_target_aoa(13.0), 15.0)
        self.assertEqual(spaceplane._reentry_target_aoa(2.0), 15.0)

        self.assertIsInstance(res, Ok)
        mock_warp_alt.assert_called_once_with(ctx, 72.0, falling=True, lead_s=10.0)
        # Fallback stepped AoA (Trajectories unavailable): 65 km -> 25, blackout resumed at 24 km -> 25, 13 km -> 15
        self.assertEqual(aoas_seen, [25.0, 25.0, 15.0])
        # Uncrewed blackout engaged SAS stability_assist then released it
        self.assertIn(True, sas_history)
        self.assertEqual(ctx.vessel.control.sas_mode, "stability_assist")
        self.assertFalse(ctx.vessel.control.sas)
        # Airbrakes deployed on safe sub-Mach-1.8/cool frame and retracted on skin spike
        self.assertEqual(brakes_history, [False, False, False, True, False])
        self.assertFalse(ctx.vessel.control.brakes)
        # Multimodal engines switched back to AirBreathing
        self.assertEqual(r1.mode, "AirBreathing")
        self.assertEqual(r2.mode, "AirBreathing")
        # West of KSC (-80.0) selected ksc_09 and KSC prefer_end='09'
        mock_gate.assert_called_once()
        self.assertEqual(mock_gate.call_args.args[1], "ksc_09")
        mock_autoland.assert_called_once()
        self.assertEqual(mock_autoland.call_args.args[1], "KSC")
        self.assertEqual(mock_autoland.call_args.kwargs["prefer_end"], "09")
        self.assertEqual(mock_autoland.call_args.kwargs["drag_chute_parts"], ("oops-prs-radial-2",))

    @patch("fsw.spaceplane.autoland_runway", return_value=Ok(detail="Stopped on KSC Runway 09"))
    @patch("fsw.spaceplane.align_approach_gate", return_value=Ok(detail="Gate ksc_09"))
    def test_land_spaceplane_signal_gated_blackout_and_distance_gated_airbrakes(
        self,
        _mock_gate: MagicMock,
        _mock_autoland: MagicMock,
    ) -> None:
        ctx = _make_ctx()
        ctx.vessel.crew_count = 0
        skin_part = SimpleNamespace(skin_temperature=600.0)
        ctx.vessel.parts.all = [skin_part]
        ctx.vessel.situation.name = "flying"
        ctx.vessel.orbit.periapsis_altitude = 32_000.0

        # (alt_m, spd_ms, mach, skin_k, lon_deg, can_comm, ctrl_state)
        # 0: 50 km, 1950 m/s, CommNet GREEN -> stays on Smart A.S.S. (SAS False!)
        # 1: 45 km, 1800 m/s, CommNet LOST -> drops to SAS stability_assist (SAS True!)
        # 2: 40 km, 1650 m/s, CommNet RESTORED -> immediately resumes Smart A.S.S. (SAS False!)
        # 3: 22 km, 420 m/s, M1.4, 600 K, lon=-119.0 (44.4 deg W of KSC) -> airbrakes RETRACTED (too far west!)
        # 4: 18 km, 410 m/s, M1.4, 600 K, lon=-78.0 (3.4 deg W of KSC) -> airbrakes DEPLOYED (within 8 deg west!)
        # 5: 9 km, 250 m/s, M0.8, 400 K, lon=-76.0 -> exits reentry loop to KSC approach
        frames = [
            (50_000.0, 1950.0, 6.0, 1200.0, -135.0, True, "full"),
            (45_000.0, 1800.0, 5.5, 1300.0, -130.0, False, "none"),
            (40_000.0, 1650.0, 5.0, 1100.0, -125.0, True, "full"),
            (22_000.0, 420.0, 1.4, 600.0, -119.0, True, "full"),
            (18_000.0, 410.0, 1.4, 600.0, -78.0, True, "full"),
            (9_000.0, 250.0, 0.8, 400.0, -76.0, True, "full"),
        ]
        idx = {"i": 0}
        sas_trace: list[bool] = []
        brakes_trace: list[bool] = []

        def _flight(_rf=None):
            alt_m, spd, mach, skin, lon, can_comm, st = frames[min(idx["i"], len(frames) - 1)]
            skin_part.skin_temperature = skin
            ctx.vessel.comms.can_communicate = can_comm
            ctx.vessel.control.state = SimpleNamespace(name=st)
            return SimpleNamespace(
                latitude=-0.05,
                longitude=lon,
                mean_altitude=alt_m,
                surface_altitude=alt_m,
                speed=spd,
                mach=mach,
                vertical_speed=-35.0,
                pitch=15.0,
                roll=0.0,
                heading=90.0,
            )

        ctx.vessel.flight.side_effect = _flight

        def _advance(_dt: float) -> None:
            sas_trace.append(bool(ctx.vessel.control.sas))
            brakes_trace.append(bool(ctx.vessel.control.brakes))
            idx["i"] += 1

        with patch("fsw.spaceplane.time.sleep", side_effect=_advance):
            res = spaceplane.land_spaceplane_at_ksc(ctx)

        self.assertIsInstance(res, Ok)
        # SAS stayed False at 50 km with green CommNet, engaged only on frame 1 blackout, resumed on frame 2 link restore
        self.assertEqual(sas_trace, [False, True, False, False, False])
        # Airbrakes stayed False at lon=-119 (frame 3) despite M1.4 & 600 K, then deployed at lon=-78 (frame 4)
        self.assertEqual(brakes_trace, [False, False, False, False, True])


class TestSpaceplaneControlsAndFleet(unittest.TestCase):
    def tearDown(self) -> None:
        recorder.clear_guidance_status()

    def test_apply_aircraft_pid_clamps_zero_ki_against_nan(self) -> None:
        ap = SimpleNamespace()
        ctx = SimpleNamespace(mj=SimpleNamespace(aircraft_autopilot=ap))
        pid = aircraft.AircraftPidConfig(
            pit_kp=1.1, pit_ki=0.0, pit_kd=0.8,
            rol_kp=0.35, rol_ki=-0.5, rol_kd=0.6,
            yaw_kp=0.6, yaw_ki=0.05, yaw_kd=0.15,
            acc_kp=0.25, acc_ki=0.0, acc_kd=0.05,
        )
        aircraft.apply_aircraft_pid(ctx, pid)
        self.assertEqual(ap.pit_kp, 1.1)
        self.assertAlmostEqual(ap.pit_ki, 1e-4)
        self.assertAlmostEqual(ap.rol_ki, 1e-4)
        self.assertAlmostEqual(ap.yaw_ki, 0.05)
        self.assertAlmostEqual(ap.acc_ki, 1e-4)

    def test_authority_schedule_and_scheduler_rate_limit_deadband_and_airbrake_skip(self) -> None:
        sched = aircraft.AuthoritySchedule()
        # Pitch: q_ref=5, max=100, min=12
        self.assertAlmostEqual(sched.target_pct(5.0, pitch=True, roll=False, yaw=False), 100.0)
        self.assertAlmostEqual(sched.target_pct(20.0, pitch=True, roll=False, yaw=False), 25.0)
        self.assertAlmostEqual(sched.target_pct(100.0, pitch=True, roll=False, yaw=False), 12.0)
        # Mixed pitch+roll takes min(auth_pitch, auth_roll): at q=10 kPa -> pitch=50, roll=32 -> 32
        self.assertAlmostEqual(sched.target_pct(10.0, pitch=True, roll=True, yaw=False), 32.0)

        airbrake = SimpleNamespace(
            part=SimpleNamespace(name="airbrake1"),
            pitch_enabled=True, roll_enabled=False, yaw_enabled=False,
            authority_limiter=100.0,
        )
        elevon = SimpleNamespace(
            part=SimpleNamespace(name="elevon"),
            pitch_enabled=True, roll_enabled=True, yaw_enabled=False,
            authority_limiter=100.0,
        )
        disabled_cs = SimpleNamespace(
            part=SimpleNamespace(name="inactive"),
            pitch_enabled=False, roll_enabled=False, yaw_enabled=False,
            authority_limiter=100.0,
        )
        vessel = SimpleNamespace(
            situation=SimpleNamespace(name="flying"),
            parts=SimpleNamespace(
                all=[airbrake, elevon, disabled_cs],
                control_surfaces=[airbrake, elevon, disabled_cs],
            ),
        )

        dyn = aircraft.DynamicAuthorityScheduler(sched)
        # First tick at q=10 kPa -> elevon=32.0, airbrake/disabled untouched
        self.assertEqual(dyn.update(vessel, q_kpa=10.0, now=1.0), 1)
        self.assertAlmostEqual(elevon.authority_limiter, 32.0)
        self.assertAlmostEqual(airbrake.authority_limiter, 100.0)
        self.assertAlmostEqual(disabled_cs.authority_limiter, 100.0)
        # Rate-limited (< 0.5 s)
        self.assertEqual(dyn.update(vessel, q_kpa=20.0, now=1.2), 0)
        # Deadband (< 1.0% change)
        self.assertEqual(dyn.update(vessel, q_kpa=10.1, now=2.0), 0)
        # Significant change after 0.5 s -> q=20 kPa -> roll=16.0
        self.assertEqual(dyn.update(vessel, q_kpa=20.0, now=2.6), 1)
        self.assertAlmostEqual(elevon.authority_limiter, 16.0)
        # restore(only_if_landed=True) refuses while flying, restores when landed
        self.assertEqual(dyn.restore(vessel, only_if_landed=True), 0)
        self.assertAlmostEqual(elevon.authority_limiter, 16.0)
        vessel.situation.name = "landed"
        self.assertEqual(dyn.restore(vessel, only_if_landed=True), 1)
        self.assertAlmostEqual(elevon.authority_limiter, 100.0)

    def test_autoland_part_loss_guard_and_pid_clamp_application(self) -> None:
        from fsw.outcomes import Failed

        ap = SimpleNamespace(
            enabled=False,
            pitch_up_limit=15.0,
            pitch_down_limit=10.0,
            roll_limit=25.0,
            bank_angle=25.0,
        )
        approach = MagicMock()
        approach.runways = ["KSC Runway 27"]
        approach.distance_to_runway = 3000.0
        approach.state = "Proceeding"
        approach.enabled = True

        parts_list = [object() for _ in range(100)]
        vessel = MagicMock()
        vessel.name = "Helios 2"
        vessel.situation = SimpleNamespace(name="flying")
        vessel.orbit.body = SimpleNamespace(name="Kerbin", reference_frame="srf")
        vessel.control = SimpleNamespace(
            sas=False, abort=False, gear=False, brakes=False, thrust_reversers=False, throttle=0.5,
        )
        vessel.parts = SimpleNamespace(all=parts_list, control_surfaces=[])
        vessel.flight.return_value = SimpleNamespace(
            heading=270.0, pitch=2.0, roll=0.0, speed=95.0, horizontal_speed=94.0,
            vertical_speed=-3.0, surface_altitude=250.0, mean_altitude=320.0,
            latitude=-0.05, longitude=-74.5, dynamic_pressure=5000.0,
        )

        ctx = MagicMock()
        ctx.vessel = vessel
        ctx.autowarp = False
        ctx.mj.aircraft_autopilot = ap
        ctx.mj.aircraft_approach = approach
        ctx.mj.utilities.thrust = SimpleNamespace()
        ctx.recorder = None

        # Drop 2 parts on the first poll after _engage_approach()
        def _drop_parts():
            parts_list.pop()
            parts_list.pop()

        approach.autoland.side_effect = _drop_parts
        from fsw.fleet import HELIOS2_PID

        with patch("fsw.aircraft.time.sleep", return_value=None):
            res = aircraft.autoland_runway(
                ctx,
                "KSC",
                prefer_end="27",
                pid_config=HELIOS2_PID,
                pitch_up_limit=12.0,
                pitch_down_limit=8.0,
                roll_limit=20.0,
            )

        self.assertIsInstance(res, Failed)
        self.assertIn("100 -> 98 parts", res.reason)
        self.assertEqual(ap.pitch_up_limit, 12.0)
        self.assertEqual(ap.pitch_down_limit, 8.0)
        self.assertEqual(ap.roll_limit, 20.0)
        self.assertEqual(ap.pit_kp, HELIOS2_PID.pit_kp)
        self.assertTrue(vessel.control.brakes)

    def test_aero_warp_governor_user_warp_mode_never_ramps_and_enforces_safety(self) -> None:
        ctx = _make_ctx()
        ctx.autowarp = True
        ctx.sc.physics_warp_factor = 0
        gov = aircraft.AeroWarpGovernor(
            max_warp=4,
            step_up_s=1.0,
            min_agl_m=1000.0,
            max_roll_deg=6.0,
            max_hdg_err_deg=6.0,
            max_pitch_deg=15.0,
            max_vs_ms=15.0,
            tiered=True,
            auto_ramp=False,
            label="test_user_warp",
        )

        # Calm flight at 1x -> never ramps up even well past step_up_s
        self.assertEqual(
            gov.update(ctx, roll_deg=0.0, pitch_deg=1.0, vs_ms=0.0, agl_m=1800.0, hdg_err_deg=0.5, now=1.0),
            1,
        )
        self.assertEqual(
            gov.update(ctx, roll_deg=0.0, pitch_deg=1.0, vs_ms=0.0, agl_m=1800.0, hdg_err_deg=0.5, now=10.0),
            1,
        )
        self.assertEqual(ctx.sc.physics_warp_factor, 0)

        # User manually presses Alt+. twice -> 3x (physics_warp_factor=2); calm flight keeps 3x untouched
        ctx.sc.physics_warp_factor = 2
        self.assertEqual(
            gov.update(ctx, roll_deg=1.0, pitch_deg=1.0, vs_ms=0.0, agl_m=1800.0, hdg_err_deg=1.0, now=12.0),
            3,
        )
        self.assertEqual(ctx.sc.physics_warp_factor, 2)

        # Steady turn (max_roll_deg < |roll| <= 25 deg, AGL >= 300 m) -> caps user's 3x down to 2x
        self.assertEqual(
            gov.update(ctx, roll_deg=12.0, pitch_deg=1.0, vs_ms=0.0, agl_m=1800.0, hdg_err_deg=15.0, now=12.5),
            2,
        )
        self.assertEqual(ctx.sc.physics_warp_factor, 1)
        self.assertTrue(gov.warp_ok)
        self.assertEqual(gov.max_warp, 2)

        # Steep bank (|roll| > 25 deg) -> immediately snaps user's warp to 1x
        self.assertEqual(
            gov.update(ctx, roll_deg=27.0, pitch_deg=1.0, vs_ms=0.0, agl_m=1800.0, hdg_err_deg=15.0, now=12.8),
            1,
        )
        self.assertEqual(ctx.sc.physics_warp_factor, 0)
        self.assertFalse(gov.warp_ok)
        self.assertEqual(gov.warp_reason, "Banking")

        # Low AGL (< min_agl_m) -> immediately snaps user's warp to 1x
        ctx.sc.physics_warp_factor = 1
        self.assertEqual(
            gov.update(ctx, roll_deg=0.0, pitch_deg=1.0, vs_ms=0.0, agl_m=600.0, hdg_err_deg=0.0, now=13.0),
            1,
        )
        self.assertEqual(ctx.sc.physics_warp_factor, 0)

        # Phase lock (allow_warp=False) -> immediately snaps user's warp to 1x
        ctx.sc.physics_warp_factor = 2
        self.assertEqual(
            gov.update(
                ctx,
                roll_deg=0.0,
                pitch_deg=1.0,
                vs_ms=0.0,
                agl_m=1800.0,
                allow_warp=False,
                phase_lock_reason="gear deploy",
                now=13.5,
            ),
            1,
        )
        self.assertEqual(ctx.sc.physics_warp_factor, 0)

        # Oscillation rate spike -> immediately snaps user's warp to 1x
        ctx.sc.physics_warp_factor = 1  # 2x
        self.assertEqual(
            gov.update(ctx, roll_deg=0.0, pitch_deg=0.0, vs_ms=0.0, agl_m=1800.0, now=20.0),
            2,
        )
        # +4 deg pitch in 0.2 s real-time (0.4 s sim-time -> 10 deg/s > 5 deg/s limit)
        self.assertEqual(
            gov.update(ctx, roll_deg=0.0, pitch_deg=4.0, vs_ms=0.0, agl_m=1800.0, now=20.2),
            1,
        )
        self.assertEqual(ctx.sc.physics_warp_factor, 0)

        # force_drop detects user's live physics_warp_factor and drops to 1x
        ctx.sc.physics_warp_factor = 2
        gov.force_drop(ctx, reason="touchdown", now=25.0)
        self.assertEqual(ctx.sc.physics_warp_factor, 0)
        self.assertEqual(gov.current_warp, 1)

    def test_deploy_drag_chutes_only_deploys_drag_and_drogue_chutes(self) -> None:
        stock_drogue = MagicMock(deployed=False, armed=False, state=SimpleNamespace(name="stowed"))
        stock_drogue.part = SimpleNamespace(name="radialDrogue", title="Mk12-R Radial-Mount Drogue Chute", modules=[])

        stock_main = MagicMock(deployed=False, armed=False, state=SimpleNamespace(name="stowed"))
        stock_main.part = SimpleNamespace(name="parachuteSingle", title="Mk16 Parachute", modules=[])

        prs_drag_role = MagicMock(deployed=False, armed=False, state=SimpleNamespace(name="stowed"))
        prs_drag_role.part = SimpleNamespace(
            name="oops-prs-radial-2",
            title="PRS-R2 'Monsoon' Heavy Radial Parachute",
            modules=[
                SimpleNamespace(
                    name="ModuleOOPSParachute",
                    field_list=[SimpleNamespace(name="roleId", gui_name="Role", value="Drag", bool_value=False)],
                    config="roleId = Drag\ngroundOnly = true",
                )
            ],
        )

        prs_drag_ground = MagicMock(deployed=False, armed=False, state=SimpleNamespace(name="stowed"))
        prs_drag_ground.part = SimpleNamespace(
            name="oops-prs-radial-1",
            title="PRS-R1 'Levante' Compact Radial Parachute",
            modules=[
                SimpleNamespace(
                    name="ModuleOOPSParachute",
                    field_list=[SimpleNamespace(name="groundOnly", gui_name="Ground Only", value="True", bool_value=True)],
                    config="",
                )
            ],
        )

        prs_main = MagicMock(deployed=False, armed=False, state=SimpleNamespace(name="stowed"))
        prs_main.part = SimpleNamespace(
            name="oops-prs-radial-2",
            title="PRS-R2 'Monsoon' Heavy Radial Parachute",
            modules=[
                SimpleNamespace(
                    name="ModuleOOPSParachute",
                    field_list=[SimpleNamespace(name="roleId", gui_name="Role", value="Main", bool_value=False)],
                    config="roleId = Main\ngroundOnly = false",
                )
            ],
        )

        prs_drogue = MagicMock(deployed=False, armed=False, state=SimpleNamespace(name="stowed"))
        prs_drogue.part = SimpleNamespace(
            name="oops-prs-radial-1",
            title="PRS-R1 'Levante' Compact Radial Parachute",
            modules=[
                SimpleNamespace(
                    name="ModuleOOPSParachute",
                    field_list=[SimpleNamespace(name="roleId", gui_name="Role", value="Drogue", bool_value=False)],
                    config="roleId = Drogue\ngroundOnly = false",
                )
            ],
        )

        cut_drogue = MagicMock(deployed=False, armed=False, state=SimpleNamespace(name="cut"))
        cut_drogue.part = SimpleNamespace(name="parachuteDrogue", title="Mk25 Parachute", modules=[])

        vessel = SimpleNamespace(
            parts=SimpleNamespace(
                parachutes=[stock_drogue, stock_main, prs_drag_role, prs_drag_ground, prs_main, prs_drogue, cut_drogue]
            )
        )
        deployed = aircraft._deploy_drag_chutes(vessel)

        self.assertEqual(deployed, 3)
        stock_drogue.deploy.assert_called_once()
        prs_drag_role.deploy.assert_called_once()
        prs_drag_ground.deploy.assert_called_once()
        stock_main.deploy.assert_not_called()
        prs_main.deploy.assert_not_called()
        prs_drogue.deploy.assert_not_called()
        cut_drogue.deploy.assert_not_called()

    def test_deploy_drag_chutes_explicit_part_names_bypasses_heuristic_and_logs_miss(self) -> None:
        # ModuleOOPSParachute without non-GUI roleId/groundOnly fields exposed via kRPC
        prs_a = MagicMock(deployed=False, armed=False, state=SimpleNamespace(name="stowed"))
        prs_a.part = SimpleNamespace(
            name="oops-prs-radial-2",
            title="PRS-R2 'Monsoon' Heavy Radial Parachute",
            modules=[SimpleNamespace(name="ModuleOOPSParachute", field_list=[], config="")],
        )
        prs_b = MagicMock(deployed=False, armed=False, state=SimpleNamespace(name="stowed"))
        prs_b.part = SimpleNamespace(
            name="OOPS-PRS-RADIAL-2",
            title="PRS-R2 'Monsoon' Heavy Radial Parachute",
            modules=[SimpleNamespace(name="ModuleOOPSParachute", field_list=[], config="")],
        )
        other_chute = MagicMock(deployed=False, armed=False, state=SimpleNamespace(name="stowed"))
        other_chute.part = SimpleNamespace(name="oops-prs-inline-125", title="PRS-I12 'Alize' Inline Parachute", modules=[])

        vessel = SimpleNamespace(parts=SimpleNamespace(parachutes=[prs_a, prs_b, other_chute]))

        # Heuristic mode (part_names=None) skips unconfirmed PRS chutes safely and logs DEBUG
        with self.assertLogs(aircraft.log, level="DEBUG") as cm:
            self.assertEqual(aircraft._deploy_drag_chutes(vessel), 0)
        self.assertTrue(any("Drag chute check: 0/3 chute(s) deployed" in line for line in cm.output))

        # Explicit part_names=("oops-prs-radial-2",) matches case-insensitively and skips inline chutes
        deployed = aircraft._deploy_drag_chutes(vessel, part_names=("oops-prs-radial-2",))
        self.assertEqual(deployed, 2)
        prs_a.deploy.assert_called_once()
        prs_b.deploy.assert_called_once()
        other_chute.deploy.assert_not_called()

    def test_takeoff_runway_smart_ass_handoff_holds_pitch_down_and_ramps_vs(self) -> None:
        ctx = _make_ctx()
        ctx.vessel.situation.name = "landed"
        ctx.vessel.control.gear = True
        ap = SimpleNamespace(
            enabled=False,
            heading_target=90.0,
            heading_hold_enabled=False,
            speed_target=0.0,
            speed_hold_enabled=False,
            vert_speed_target=0.0,
            altitude_target=0.0,
            altitude_hold_enabled=False,
            vert_speed_hold_enabled=False,
            roll_target=0.0,
            roll_hold_enabled=False,
            pitch_up_limit=15.0,
            pitch_down_limit=10.0,
            roll_limit=25.0,
            bank_angle=25.0,
        )
        ctx.mj.aircraft_autopilot = ap

        # Timeline: (t, sit, agl_m, mean_alt_m, hspd, vs)
        # 0: pre-checks (landed, hdg 90)
        # 1: roll -> rotate (landed, hspd 95 >= 92)
        # 2: handoff at t=10.0 (flying, agl 160 > 150, vs 18.0 -> init_vs=18.0, pitch_down_limit=0.0, roll_limit=22.0)
        # 3: t=10.2 (0.2s -> target_vs=17.8, delta=0.2 <= 0.5 -> no VS write, pitch_down still 0.0)
        # 4: t=12.0 (2.0s -> target_vs=16.0, pitch_down still 0.0)
        # 5: t=14.0 (4.0s -> target_vs=14.0, pitch_down still 0.0)
        # 6: t=15.0 (5.0s -> target_vs=13.0, pitch_down restored to 10.0!)
        # 7: t=18.0 (8.0s -> target_vs=10.0, ramp complete)
        # 8: t=19.0 (alt 1700 >= 1800-150 -> climb complete)
        timeline = [
            (0.0, "landed", 2.0, 72.0, 0.0, 0.0),
            (5.0, "landed", 2.0, 72.0, 95.0, 0.0),
            (10.0, "flying", 160.0, 230.0, 120.0, 18.0),
            (10.2, "flying", 165.0, 235.0, 122.0, 17.5),
            (12.0, "flying", 200.0, 270.0, 130.0, 16.0),
            (14.0, "flying", 240.0, 310.0, 140.0, 14.0),
            (15.0, "flying", 260.0, 330.0, 145.0, 13.0),
            (18.0, "flying", 320.0, 390.0, 155.0, 10.0),
            (19.0, "flying", 1650.0, 1720.0, 175.0, 10.0),
        ]
        idx = {"i": 0}
        snapshots: list[tuple[float, float, float, float]] = []

        def _flight(_rf=None):
            _t, sit, agl, alt, hspd, vs = timeline[min(idx["i"], len(timeline) - 1)]
            ctx.vessel.situation.name = sit
            return SimpleNamespace(
                latitude=-0.05,
                longitude=-74.5,
                mean_altitude=alt,
                surface_altitude=agl,
                speed=hspd,
                horizontal_speed=hspd,
                vertical_speed=vs,
                heading=90.0,
                pitch=8.0,
                roll=0.0,
                dynamic_pressure=4000.0,
            )

        ctx.vessel.flight.side_effect = _flight

        def _monotonic() -> float:
            return timeline[min(idx["i"], len(timeline) - 1)][0]

        def _sleep(dt: float) -> None:
            if abs(dt - 0.15) < 1e-6:
                t_cur = timeline[min(idx["i"], len(timeline) - 1)][0]
                if t_cur >= 10.0:
                    snapshots.append((t_cur, ap.pitch_down_limit, ap.roll_limit, ap.vert_speed_target))
                idx["i"] += 1

        with (
            patch("fsw.aircraft.play_jingle", return_value=None),
            patch("fsw.aircraft.time.monotonic", side_effect=_monotonic),
            patch("fsw.aircraft.time.sleep", side_effect=_sleep),
        ):
            res = aircraft.takeoff_runway(
                ctx,
                heading_deg=90.0,
                rotate_speed_ms=92.0,
                climb_alt_m=1800.0,
                cruise_speed_ms=185.0,
                climb_vs_ms=10.0,
                pitch_up_limit=12.0,
                pitch_down_limit=10.0,
                roll_limit=22.0,
                ground_roll_smart_ass=True,
            )

        self.assertIsInstance(res, Ok)
        # Snapshots at t=10.0, 10.2, 12.0, 14.0, 15.0, 18.0
        by_t = {t: (pdown, rlim, vs) for t, pdown, rlim, vs in snapshots}
        # Immediately at handoff: pitch_down held at 0.0, roll_limit immediately 22.0, VS=18.0
        self.assertEqual(by_t[10.0], (0.0, 22.0, 18.0))
        # At +0.2 s: delta 0.2 <= 0.5 -> VS untouched at 18.0, pitch_down still 0.0
        self.assertEqual(by_t[10.2], (0.0, 22.0, 18.0))
        # At +2.0 s and +4.0 s: VS linearly ramping down (16.0, 14.0), pitch_down still 0.0
        self.assertEqual(by_t[12.0], (0.0, 22.0, 16.0))
        self.assertEqual(by_t[14.0], (0.0, 22.0, 14.0))
        # At +5.0 s: pitch_down restored to 10.0, VS=13.0
        self.assertEqual(by_t[15.0], (10.0, 22.0, 13.0))
        # At +8.0 s: VS reaches final climb_vs_ms=10.0
        self.assertEqual(by_t[18.0], (10.0, 22.0, 10.0))

    def test_helios2_satisfies_spaceplane_protocol_and_mass_routing(self) -> None:
        from fsw import Helios2, Spaceplane

        craft = MagicMock()
        craft.vessel.mass = 235_000.0
        craft.vessel.crew = []
        craft.vessel.reference_frame = "vref"
        craft.vessel.parts.with_name.return_value = []
        craft.vessel.parts.control_surfaces = []
        front_wheel = SimpleNamespace(
            has_brakes=True,
            brakes=100.0,
            part=SimpleNamespace(position=lambda _ref: (0.0, 12.0, 0.0)),
        )
        rear_wheel = SimpleNamespace(
            has_brakes=True,
            brakes=70.0,
            part=SimpleNamespace(position=lambda _ref: (0.0, -4.0, 0.0)),
        )
        craft.vessel.parts.wheels = [front_wheel, rear_wheel]
        craft.vessel.parts.all = [front_wheel.part, rear_wheel.part]
        craft.vessel.resources.amount.return_value = 5000.0
        craft.set_engine_mode.return_value = 4
        craft.start_fuel_cells.return_value = 1
        craft.mission.dry_run = False
        craft.takeoff_runway.return_value = Ok()
        craft.ssto_to_orbit.return_value = Ok()
        craft.autoland_runway.return_value = Ok()
        craft.align_approach_gate.return_value = Ok()
        craft.cruise_to_coords.return_value = Ok()
        craft.land_spaceplane_at_ksc.return_value = Ok()

        ship = Helios2(craft)
        self.assertIsInstance(ship, Spaceplane)
        self.assertEqual(Helios2.CARGO_BAY_PART, "mk4cargo-1")
        self.assertEqual(Helios2.CARGO_BAY_PARTS, ("mk4cargo-1", "mk4cargo-2"))
        self.assertEqual(Helios2.SERVICE_BAY_PART, "mk4servicebay-1")
        self.assertEqual(Helios2.SOLAR_PANEL_PART, "solarPanelSP10L")
        self.assertEqual(Helios2.DRAG_CHUTE_PARTS, ("oops-prs-radial-2",))
        self.assertEqual(Helios2.TAIL_STRIKE_DEG, 14.6)

        # Preflight sets 0% front nose brakes and 45% rear main brakes
        ship.preflight(max_crew=0)
        self.assertEqual(front_wheel.brakes, 0.0)
        self.assertEqual(rear_wheel.brakes, 45.0)

        # Heavy auto-detection (>= 160 t) + user_warp=True & atmospheric max_warp defaults
        ship.takeoff()
        self.assertEqual(craft.takeoff_runway.call_args.kwargs["climb_vs_ms"], 18.0)
        self.assertEqual(craft.takeoff_runway.call_args.kwargs["rotate_pitch_deg"], 7.0)
        self.assertTrue(craft.takeoff_runway.call_args.kwargs["user_warp"])
        self.assertEqual(craft.takeoff_runway.call_args.kwargs["max_warp"], 4)

        ship.to_orbit()
        self.assertEqual(craft.ssto_to_orbit.call_args.kwargs["rotate_pitch_deg"], 7.0)
        self.assertEqual(craft.ssto_to_orbit.call_args.kwargs["pitch_up_limit"], 12.0)
        self.assertEqual(craft.ssto_to_orbit.call_args.kwargs["climb_pitch_deg"], 18.0)
        self.assertEqual(craft.ssto_to_orbit.call_args.kwargs["speedrun_alt_km"], 15.0)
        self.assertTrue(craft.ssto_to_orbit.call_args.kwargs["user_warp"])
        self.assertEqual(craft.ssto_to_orbit.call_args.kwargs["max_warp"], 4)

        craft.rendezvous.return_value = Ok()
        ship.rendezvous("Hestia 1")
        self.assertEqual(craft.rendezvous.call_args.kwargs["early_standoff_m"], 600.0)

        ship.cruise_to(-1.5, -71.9)
        self.assertTrue(craft.cruise_to_coords.call_args.kwargs["user_warp"])
        self.assertEqual(craft.cruise_to_coords.call_args.kwargs["max_warp"], 4)

        ship.return_to_ksc()
        self.assertTrue(craft.land_spaceplane_at_ksc.call_args.kwargs["user_warp"])
        self.assertEqual(craft.land_spaceplane_at_ksc.call_args.kwargs["max_warp"], 4)
        self.assertEqual(craft.land_spaceplane_at_ksc.call_args.kwargs["runway_end"], "auto")
        self.assertEqual(craft.land_spaceplane_at_ksc.call_args.kwargs["glideslope_deg"], 4.5)
        self.assertEqual(craft.land_spaceplane_at_ksc.call_args.kwargs["roll_limit"], 12.0)
        self.assertEqual(craft.land_spaceplane_at_ksc.call_args.kwargs["approach_roll_limit"], 35.0)
        self.assertEqual(craft.land_spaceplane_at_ksc.call_args.kwargs["progressive_brakes"], (45.0, 130.0))
        self.assertEqual(craft.land_spaceplane_at_ksc.call_args.kwargs["drag_chute_parts"], ("oops-prs-radial-2",))

        ship.land_at_runway("KSC", prefer_end="27")
        kw = craft.autoland_runway.call_args.kwargs
        self.assertEqual(kw["glideslope_deg"], 4.5)
        self.assertEqual(kw["approach_speed_ms"], 108.0)
        self.assertEqual(kw["touchdown_speed_ms"], 92.0)
        self.assertEqual(kw["pitch_up_limit"], 12.0)
        self.assertEqual(kw["pitch_down_limit"], 8.0)
        self.assertEqual(kw["roll_limit"], 12.0)
        self.assertEqual(kw["progressive_brakes"], (45.0, 130.0))
        self.assertEqual(kw["drag_chute_parts"], ("oops-prs-radial-2",))
        self.assertFalse(kw["reverse_thrust"])
        self.assertTrue(kw["user_warp"])
        self.assertEqual(kw["max_warp"], 2)

        ship.align_gate("ksc_27")
        self.assertEqual(craft.align_approach_gate.call_args.kwargs["gate_speed_ms"], 125.0)
        self.assertEqual(craft.align_approach_gate.call_args.kwargs["roll_limit"], 22.0)
        self.assertTrue(craft.align_approach_gate.call_args.kwargs["user_warp"])
        self.assertEqual(craft.align_approach_gate.call_args.kwargs["max_warp"], 4)

        # Light auto-detection (< 160 t)
        craft.vessel.mass = 105_000.0
        ship.land_at_runway("KSC", prefer_end="27")
        kw_light = craft.autoland_runway.call_args.kwargs
        self.assertEqual(kw_light["approach_speed_ms"], 78.0)
        self.assertEqual(kw_light["touchdown_speed_ms"], 64.0)

        ship.align_gate("ksc_27")
        self.assertIsNone(craft.align_approach_gate.call_args.kwargs["gate_speed_ms"])

    def test_helios2_solar_and_payload_bay_deployment_and_stow(self) -> None:
        from fsw import Helios2, Spaceplane

        cargo_1 = SimpleNamespace(cargo_bay=SimpleNamespace(open=False))
        cargo_2 = SimpleNamespace(cargo_bay=SimpleNamespace(open=False))
        service_bay = SimpleNamespace(cargo_bay=SimpleNamespace(open=False))
        sp_left = SimpleNamespace(solar_panel=SimpleNamespace(deployable=True, deployed=False))
        sp_right = SimpleNamespace(solar_panel=SimpleNamespace(deployable=True, deployed=False))
        dish = SimpleNamespace(antenna=SimpleNamespace(deployable=True, deployed=False))
        nose = SimpleNamespace(docking_port=SimpleNamespace(has_shield=True, shielded=False), modules=[])

        parts_map = {
            "mk4cargo-1": [cargo_1],
            "mk4cargo-2": [cargo_2],
            "mk4servicebay-1": [service_bay],
            "solarPanelSP10L": [sp_left, sp_right],
            "mediumDishAntenna": [dish],
            "mk4nose-docking": [nose],
        }
        craft = MagicMock()
        craft.vessel.parts.with_name.side_effect = lambda name: parts_map.get(name, [])

        ship = Helios2(craft)
        self.assertIsInstance(ship, Spaceplane)

        with patch("fsw.fleet.helios2.time.sleep") as mock_sleep:
            # deploy_solar opens mk4servicebay-1, waits 1.5 s, and extends both SP-10L panels
            ship.deploy_solar()
            self.assertTrue(service_bay.cargo_bay.open)
            self.assertTrue(sp_left.solar_panel.deployed)
            self.assertTrue(sp_right.solar_panel.deployed)
            self.assertFalse(cargo_1.cargo_bay.open)
            self.assertFalse(cargo_2.cargo_bay.open)
            self.assertFalse(dish.antenna.deployed)
            mock_sleep.assert_called_once_with(2.5)

            # stow_solar(close_service_bay=False) retracts panels, waits 2.0 s, leaves bay open
            mock_sleep.reset_mock()
            ship.stow_solar(close_service_bay=False)
            self.assertFalse(sp_left.solar_panel.deployed)
            self.assertFalse(sp_right.solar_panel.deployed)
            self.assertTrue(service_bay.cargo_bay.open)
            mock_sleep.assert_called_once_with(2.0)

            # stow_solar(close_service_bay=True) closes bay cleanly after retracting deployed panels
            sp_left.solar_panel.deployed = True
            sp_right.solar_panel.deployed = True
            mock_sleep.reset_mock()
            ship.stow_solar()
            self.assertFalse(sp_left.solar_panel.deployed)
            self.assertFalse(sp_right.solar_panel.deployed)
            self.assertFalse(service_bay.cargo_bay.open)
            mock_sleep.assert_called_once_with(2.0)

            # deploy_payload opens both mk4cargo-1 & mk4cargo-2 plus mk4servicebay-1, sleeps once, extends dish
            mock_sleep.reset_mock()
            ship.deploy_payload()
            self.assertTrue(cargo_1.cargo_bay.open)
            self.assertTrue(cargo_2.cargo_bay.open)
            self.assertTrue(service_bay.cargo_bay.open)
            self.assertTrue(dish.antenna.deployed)
            self.assertFalse(sp_left.solar_panel.deployed)
            self.assertFalse(sp_right.solar_panel.deployed)
            mock_sleep.assert_called_once_with(1.5)

            # deploy_payload(open_bay=False, deploy_dish=False, deploy_solar=True) deploys solar panels
            service_bay.cargo_bay.open = False
            mock_sleep.reset_mock()
            ship.deploy_payload(open_bay=False, deploy_dish=False, deploy_solar=True)
            self.assertTrue(service_bay.cargo_bay.open)
            self.assertTrue(sp_left.solar_panel.deployed)
            self.assertTrue(sp_right.solar_panel.deployed)
            mock_sleep.assert_called_once_with(1.5)

            # stow_payload with deployed solar retracts first (close_bays=False), sleeps 2.0 s, then closes bays + nose shield
            mock_sleep.reset_mock()
            craft.stow_payload.reset_mock()
            ship.stow_payload()
            self.assertFalse(sp_left.solar_panel.deployed)
            self.assertFalse(sp_right.solar_panel.deployed)
            self.assertTrue(nose.docking_port.shielded)
            mock_sleep.assert_called_once_with(2.0)
            self.assertEqual(craft.stow_payload.call_count, 2)
            self.assertEqual(
                craft.stow_payload.call_args_list[0].kwargs,
                {"retract_panels": True, "retract_antennas": True, "close_bays": False},
            )
            self.assertEqual(
                craft.stow_payload.call_args_list[1].kwargs,
                {"retract_panels": True, "retract_antennas": True, "close_bays": True},
            )

            # stow_payload with solar already retracted skips 2.0 s delay and calls craft.stow_payload once
            mock_sleep.reset_mock()
            craft.stow_payload.reset_mock()
            ship.stow_payload()
            mock_sleep.assert_not_called()
            craft.stow_payload.assert_called_once_with(
                retract_panels=True,
                retract_antennas=True,
                close_bays=True,
            )

            # stow_solar waits for kRPC DeployableState "deploying" -> "deployed", commands retract, waits for "retracted", THEN closes bay
            events: list[str] = []

            class _StatePanel:
                def __init__(self) -> None:
                    self.deployable = True
                    self._deployed = False
                    self.state = SimpleNamespace(name="deploying")

                @property
                def deployed(self) -> bool:
                    return self._deployed

                @deployed.setter
                def deployed(self, val: bool) -> None:
                    self._deployed = val
                    events.append(f"set_deployed={val}@{self.state.name}")
                    if not val:
                        self.state = SimpleNamespace(name="retracting")

            class _TrackedBay:
                def __init__(self) -> None:
                    self._open = True

                @property
                def open(self) -> bool:
                    return self._open

                @open.setter
                def open(self, val: bool) -> None:
                    self._open = val
                    events.append(f"bay_open={val}@{sp_stateful.state.name}")

            sp_stateful = _StatePanel()
            tracked_bay = _TrackedBay()
            parts_map["solarPanelSP10L"] = [SimpleNamespace(solar_panel=sp_stateful)]
            parts_map["mk4servicebay-1"] = [SimpleNamespace(cargo_bay=tracked_bay)]

            poll_i = {"n": 0}

            def _advance_panel(_dt: float) -> None:
                poll_i["n"] += 1
                if sp_stateful.state.name == "deploying" and poll_i["n"] >= 2:
                    sp_stateful.state = SimpleNamespace(name="deployed")
                    sp_stateful._deployed = True
                elif sp_stateful.state.name == "retracting" and poll_i["n"] >= 4:
                    sp_stateful.state = SimpleNamespace(name="retracted")

            mock_sleep.reset_mock()
            mock_sleep.side_effect = _advance_panel
            ship.stow_solar()
            self.assertFalse(sp_stateful.deployed)
            self.assertEqual(sp_stateful.state.name, "retracted")
            self.assertFalse(tracked_bay.open)
            # Retract was issued ONLY after deploying -> deployed, and bay closed ONLY after retracting -> retracted
            self.assertEqual(events, ["set_deployed=False@deployed", "bay_open=False@retracted"])
            self.assertEqual(mock_sleep.call_count, 4)

    def test_helios2_docking_engine_shutdown_and_reentry_preserves_rcs(self) -> None:
        from fsw import Helios2

        nose = SimpleNamespace(
            docking_port=SimpleNamespace(has_shield=True, shielded=True),
            modules=[SimpleNamespace(name="ModuleDockingNode")],
        )
        eng_active_1 = SimpleNamespace(active=True, has_modes=True, auto_mode_switch=False)
        eng_active_2 = SimpleNamespace(active=True, has_modes=True, auto_mode_switch=False)
        eng_inactive = SimpleNamespace(active=False, has_modes=True, auto_mode_switch=False)

        craft = MagicMock()
        craft.mission.dry_run = False
        craft.vessel.crew = []
        craft.vessel.control.rcs = True
        craft.vessel.parts.engines = [eng_active_1, eng_active_2, eng_inactive]
        craft.vessel.parts.with_name.side_effect = lambda name: [nose] if name == "mk4nose-docking" else []

        ship = Helios2(craft)
        with patch("fsw.fleet.helios2.time.sleep", return_value=None):
            ship.prepare_for_docking()

        self.assertFalse(nose.docking_port.shielded)
        craft.set_control_from.assert_called_with("mk4nose-docking")
        self.assertFalse(eng_active_1.active)
        self.assertFalse(eng_active_2.active)
        self.assertFalse(eng_inactive.active)

        # prepare_for_reentry keeps RCS enabled through orbital deorbit burn and activates engines in ClosedCycle
        craft.vessel.control.rcs = True
        with patch("fsw.fleet.helios2.time.sleep", return_value=None):
            ship.prepare_for_reentry()

        self.assertTrue(craft.vessel.control.rcs)
        craft.set_engine_mode.assert_called_once_with("ClosedCycle", auto_switch=False)
        craft.activate_engines.assert_called_once()

    def test_start_fuel_cells_filters_by_fuel_input(self) -> None:
        from fsw.payload import start_fuel_cells

        rc = MagicMock()
        rc.count = 2
        rc.inputs.side_effect = lambda idx: ["LiquidFuel", "Oxidizer"] if idx == 0 else ["MonoPropellant"]
        rc.active.side_effect = lambda idx: False
        vessel = SimpleNamespace(name="Helios 2", parts=SimpleNamespace(resource_converters=[rc]))

        started = start_fuel_cells(vessel, fuel="LiquidFuel")
        self.assertEqual(started, 1)
        rc.start.assert_called_once_with(0)

    def test_aero_warp_300m_floor_cap_gear_lock_and_status_reporting(self) -> None:
        ctx = _make_ctx()
        ctx.autowarp = True

        # 300 m floor + 4x cap in user-warp mode
        gov = aircraft.AeroWarpGovernor(
            max_warp=4,
            min_agl_m=300.0,
            max_roll_deg=4.0,
            max_hdg_err_deg=5.0,
            max_pitch_deg=15.0,
            max_vs_ms=15.0,
            tiered=False,
            auto_ramp=False,
            label="takeoff",
        )
        # Below 300 m -> 1x locked with plain-English reason
        ctx.sc.physics_warp_factor = 3  # 4x
        self.assertEqual(
            gov.update(ctx, roll_deg=0.0, pitch_deg=5.0, vs_ms=8.0, agl_m=280.0, hdg_err_deg=0.5, now=1.0),
            1,
        )
        self.assertEqual(ctx.sc.physics_warp_factor, 0)
        self.assertFalse(gov.warp_ok)
        self.assertEqual(gov.warp_reason, "Low height (<300 m)")

        # Above 300 m, calm -> allows up to 4x and reports warp_ok=True
        ctx.sc.physics_warp_factor = 3  # 4x
        self.assertEqual(
            gov.update(ctx, roll_deg=0.5, pitch_deg=5.0, vs_ms=8.0, agl_m=320.0, hdg_err_deg=0.5, now=2.0),
            4,
        )
        self.assertEqual(ctx.sc.physics_warp_factor, 3)
        self.assertTrue(gov.warp_ok)
        self.assertEqual(gov.warp_reason, "Clear (up to 4x)")

        # Gear down phase lock -> 1x locked with exact "Gear down" reason
        self.assertEqual(
            gov.update(
                ctx,
                roll_deg=0.0,
                pitch_deg=5.0,
                vs_ms=8.0,
                agl_m=450.0,
                hdg_err_deg=0.5,
                allow_warp=False,
                phase_lock_reason="Gear down",
                now=3.0,
            ),
            1,
        )
        self.assertEqual(ctx.sc.physics_warp_factor, 0)
        self.assertFalse(gov.warp_ok)
        self.assertEqual(gov.warp_reason, "Gear down")

        # Steady banked turn (<= 25 deg, AGL >= 300 m) -> caps 3x down to 2x with warp_ok=True
        ctx.sc.physics_warp_factor = 2  # 3x
        self.assertEqual(
            gov.update(ctx, roll_deg=9.0, pitch_deg=2.0, vs_ms=1.0, agl_m=500.0, hdg_err_deg=0.5, now=4.0),
            2,
        )
        self.assertEqual(ctx.sc.physics_warp_factor, 1)
        self.assertTrue(gov.warp_ok)
        self.assertEqual(gov.max_warp, 2)
        self.assertEqual(gov.warp_reason, "Steady turn (up to 2x)")

        # Steep banking (> 25 deg) -> drops to 1x with "Banking"
        ctx.sc.physics_warp_factor = 1  # 2x
        self.assertEqual(
            gov.update(ctx, roll_deg=26.5, pitch_deg=2.0, vs_ms=1.0, agl_m=500.0, hdg_err_deg=0.5, now=4.5),
            1,
        )
        self.assertEqual(ctx.sc.physics_warp_factor, 0)
        self.assertFalse(gov.warp_ok)
        self.assertEqual(gov.warp_reason, "Banking")

        # Low-altitude banking (AGL < 300 m, |roll| > max_roll_deg) -> drops to 1x
        gov_low = aircraft.AeroWarpGovernor(
            max_warp=2, min_agl_m=180.0, max_roll_deg=4.0, auto_ramp=False, label="approach"
        )
        ctx.sc.physics_warp_factor = 1  # 2x
        self.assertEqual(
            gov_low.update(ctx, roll_deg=9.0, pitch_deg=1.0, vs_ms=-3.0, agl_m=220.0, now=4.8),
            1,
        )
        self.assertEqual(ctx.sc.physics_warp_factor, 0)
        self.assertFalse(gov_low.warp_ok)
        self.assertEqual(gov_low.warp_reason, "Banking")

        # User warp above max_warp (e.g. 4x when max_warp=2) -> capped down to 2x while remaining warp_ok=True
        gov2 = aircraft.AeroWarpGovernor(max_warp=2, min_agl_m=300.0, auto_ramp=False, label="approach")
        ctx.sc.physics_warp_factor = 3  # user tried 4x
        self.assertEqual(
            gov2.update(ctx, roll_deg=0.0, pitch_deg=1.0, vs_ms=-2.0, agl_m=600.0, now=5.0),
            2,
        )
        self.assertEqual(ctx.sc.physics_warp_factor, 1)  # 2x = physics_warp_factor 1
        self.assertTrue(gov2.warp_ok)
        self.assertEqual(gov2.warp_reason, "Clear (up to 2x)")

    def test_airbrakes_helper_hysteresis_and_gate_speed_exit(self) -> None:
        ab1 = SimpleNamespace(part=SimpleNamespace(name="airbrake1"), deployed=False)
        ab2 = SimpleNamespace(part=SimpleNamespace(name="airbrake1"), deployed=False)
        elevon = SimpleNamespace(part=SimpleNamespace(name="elevon"), deployed=False)
        vessel = SimpleNamespace(
            parts=SimpleNamespace(control_surfaces=[ab1, ab2, elevon]),
            control=SimpleNamespace(brakes=False),
        )

        # _set_airbrakes toggles only airbrake1 and never touches wheel brakes or elevons
        self.assertEqual(aircraft._set_airbrakes(vessel, True), 2)
        self.assertTrue(ab1.deployed and ab2.deployed)
        self.assertFalse(elevon.deployed)
        self.assertFalse(vessel.control.brakes)
        self.assertEqual(aircraft._set_airbrakes(vessel, True), 0)
        self.assertEqual(aircraft._set_airbrakes(vessel, False), 2)
        self.assertFalse(ab1.deployed or ab2.deployed)

        # align_approach_gate Leg 2: overspeed deploys airbrakes, blocks exit until <= gate_spd+25, retracts <= +10
        ctx = _make_ctx()
        ctx.vessel.situation.name = "flying"
        ctx.vessel.control.brakes = False
        ctx.vessel.parts.control_surfaces = [ab1, ab2, elevon]
        ctx.mj.aircraft_autopilot.enabled = True
        # Start inside arrival_km so cruise_to_coords returns immediately, entering Leg 2 directly
        gate = aircraft.RUNWAY_GATES["ksc_27"]
        frames = [
            # Initial distance check + Leg 1b cruise_to_coords check (already within arrival_km)
            SimpleNamespace(
                latitude=gate.lat_deg, longitude=gate.lon_deg, mean_altitude=920.0,
                surface_altitude=850.0, speed=165.0, horizontal_speed=165.0, vertical_speed=0.0,
                heading=270.0, pitch=1.0, roll=0.0, dynamic_pressure=4000.0,
            ),
            # Leg 2 tick 1: aligned heading/roll/alt, but speed 160 > 125+25 -> deploys airbrakes, does NOT exit yet
            SimpleNamespace(
                latitude=gate.lat_deg, longitude=gate.lon_deg, mean_altitude=920.0,
                surface_altitude=850.0, speed=160.0, horizontal_speed=160.0, vertical_speed=0.0,
                heading=270.0, pitch=1.0, roll=0.0, dynamic_pressure=4000.0,
            ),
            # Leg 2 tick 2: speed 152 > 150 -> airbrakes stay deployed (hysteresis), still blocks exit
            SimpleNamespace(
                latitude=gate.lat_deg, longitude=gate.lon_deg, mean_altitude=920.0,
                surface_altitude=850.0, speed=152.0, horizontal_speed=152.0, vertical_speed=0.0,
                heading=270.0, pitch=1.0, roll=0.0, dynamic_pressure=4000.0,
            ),
            # Leg 2 tick 3: speed 134 <= 125+10 -> retracts airbrakes and satisfies <= 150 exit check!
            SimpleNamespace(
                latitude=gate.lat_deg, longitude=gate.lon_deg, mean_altitude=920.0,
                surface_altitude=850.0, speed=134.0, horizontal_speed=134.0, vertical_speed=0.0,
                heading=270.0, pitch=1.0, roll=0.0, dynamic_pressure=4000.0,
            ),
        ]
        state = {"i": 0}
        ab_trace: list[bool] = []

        def _flight(_rf=None):
            return frames[min(state["i"], len(frames) - 1)]

        ctx.vessel.flight.side_effect = _flight

        def _advance(_dt: float) -> None:
            if state["i"] >= 1:
                ab_trace.append(bool(ab1.deployed))
            state["i"] += 1

        with tempfile.TemporaryDirectory() as tmp:
            gpath = Path(tmp) / "flight_guidance.json"
            with (
                patch.object(recorder, "GUIDANCE_STATUS_PATH", gpath),
                patch("fsw.aircraft.time.sleep", side_effect=_advance),
            ):
                recorder.clear_guidance_status(path=gpath)
                res = aircraft.align_approach_gate(
                    ctx,
                    "ksc_27",
                    gate_speed_ms=125.0,
                    arrival_km=5.0,
                    descent_km=12.0,
                )

        self.assertIsInstance(res, Ok)
        self.assertEqual(ab_trace, [True, True])
        self.assertFalse(ab1.deployed)
        self.assertFalse(ab2.deployed)
        self.assertFalse(ctx.vessel.control.brakes)

        # autoland_runway: hot approach deploys airbrakes, retracts before flare, never touches wheel brakes in flight
        ctx2 = _make_ctx()
        ab_auto = SimpleNamespace(part=SimpleNamespace(name="airbrake1"), deployed=False)
        ctx2.vessel.situation.name = "flying"
        ctx2.vessel.control.brakes = False
        ctx2.vessel.control.gear = False
        ctx2.vessel.parts.all = [ab_auto.part]
        ctx2.vessel.parts.control_surfaces = [ab_auto]
        ctx2.mj.aircraft_approach.runways = ["KSC Runway 27"]
        ctx2.mj.aircraft_approach.enabled = True
        ctx2.mj.aircraft_approach.distance_to_runway = 4000.0
        auto_states = ["Proceeding", "Proceeding", "Flaring", "Rolling out"]
        auto_frames = [
            # Initial heading check + tick 0: hot (145 > 108+25) at 400 m AGL -> deploy airbrakes
            ("flying", 400.0, 145.0, 145.0),
            # Tick 1: still flying (140 > 108+10) at 250 m AGL -> stay deployed
            ("flying", 250.0, 140.0, 140.0),
            # Tick 2: Flaring at 90 m AGL -> retract airbrakes cleanly before touchdown
            ("flying", 90.0, 100.0, 100.0),
            # Tick 3: Landed and stopped -> full stop Ok
            ("landed", 2.0, 0.2, 0.2),
        ]
        idx2 = {"i": 0}
        auto_ab_trace: list[bool] = []
        auto_brakes_in_flight: list[bool] = []

        def _flight2(_rf=None):
            k = min(idx2["i"], len(auto_frames) - 1)
            sit, agl, spd, hspd = auto_frames[k]
            ctx2.vessel.situation.name = sit
            ctx2.mj.aircraft_approach.state = auto_states[k]
            return SimpleNamespace(
                latitude=-0.05, longitude=-74.5, mean_altitude=agl + 70.0, surface_altitude=agl,
                speed=spd, horizontal_speed=hspd, vertical_speed=-3.0,
                heading=270.0, pitch=2.0, roll=0.0, dynamic_pressure=3500.0,
            )

        ctx2.vessel.flight.side_effect = _flight2

        def _sleep2(dt: float) -> None:
            # Skip the 0.1s engage sleep and 0.5s full-stop settle sleep when tracing loop ticks
            if abs(dt - 0.15) < 1e-6:
                auto_ab_trace.append(bool(ab_auto.deployed))
                auto_brakes_in_flight.append(bool(ctx2.vessel.control.brakes))
                idx2["i"] += 1

        with tempfile.TemporaryDirectory() as tmp:
            gpath = Path(tmp) / "flight_guidance.json"
            with (
                patch.object(recorder, "GUIDANCE_STATUS_PATH", gpath),
                patch("fsw.aircraft.play_jingle", return_value=None),
                patch("fsw.aircraft.time.sleep", side_effect=_sleep2),
            ):
                recorder.clear_guidance_status(path=gpath)
                res2 = aircraft.autoland_runway(ctx2, "KSC", prefer_end="27", approach_speed_ms=108.0, touchdown_speed_ms=92.0)

        self.assertIsInstance(res2, Ok)
        self.assertEqual(auto_ab_trace, [True, True, False])
        self.assertEqual(auto_brakes_in_flight, [False, False, False])

    def test_publish_and_clear_guidance_status_and_mc_reader(self) -> None:
        from mc.server.telemetry import _read_flight_guidance

        with tempfile.TemporaryDirectory() as tmp:
            gpath = Path(tmp) / "flight_guidance.json"
            recorder.clear_guidance_status(path=gpath)

            # First publish writes atomically
            wrote1 = recorder.publish_guidance_status(
                "KSC 27 Final Approach",
                warp_ok=True,
                warp_reason="Clear (up to 2x)",
                max_warp=2,
                path=gpath,
                now=1000.0,
            )
            self.assertTrue(wrote1)
            self.assertTrue(gpath.is_file())
            self.assertFalse(gpath.with_suffix(".tmp").exists())
            data = json.loads(gpath.read_text(encoding="utf-8"))
            self.assertEqual(data["phase"], "KSC 27 Final Approach")
            self.assertTrue(data["warp_ok"])
            self.assertEqual(data["warp_reason"], "Clear (up to 2x)")
            self.assertEqual(data["max_warp"], 2)
            self.assertEqual(data["ts"], 1000.0)

            # Identical state within 5 s heartbeat is skipped
            wrote_dup = recorder.publish_guidance_status(
                "KSC 27 Final Approach",
                warp_ok=True,
                warp_reason="Clear (up to 2x)",
                max_warp=2,
                path=gpath,
                now=1002.0,
            )
            self.assertFalse(wrote_dup)

            # Identical state at >= 5 s writes heartbeat refresh
            wrote_hb = recorder.publish_guidance_status(
                "KSC 27 Final Approach",
                warp_ok=True,
                warp_reason="Clear (up to 2x)",
                max_warp=2,
                path=gpath,
                now=1005.5,
            )
            self.assertTrue(wrote_hb)

            # State change writes immediately
            wrote_chg = recorder.publish_guidance_status(
                "KSC 27 Final Approach",
                warp_ok=False,
                warp_reason="Gear down",
                max_warp=2,
                path=gpath,
                now=1006.0,
            )
            self.assertTrue(wrote_chg)

            # MC telemetry reader returns fresh guidance and ignores stale (> 15 s)
            fresh = _read_flight_guidance(now=1012.0, path=gpath)
            self.assertIsNotNone(fresh)
            assert fresh is not None
            self.assertEqual(fresh.phase, "KSC 27 Final Approach")
            self.assertFalse(fresh.warp_ok)
            self.assertEqual(fresh.warp_reason, "Gear down")
            self.assertEqual(fresh.max_warp, 2)

            stale = _read_flight_guidance(now=1025.0, path=gpath)
            self.assertIsNone(stale)

            # Clear removes file cleanly
            recorder.clear_guidance_status(path=gpath)
            self.assertFalse(gpath.exists())
            self.assertIsNone(_read_flight_guidance(now=1012.0, path=gpath))

    def test_progressive_rollout_brakes_and_already_deployed_drag_chutes(self) -> None:
        # 1. _deploy_drag_chutes logs INFO (N/M) when matched chutes were already deployed on touchdown
        prs1 = MagicMock(deployed=True, armed=False, state=SimpleNamespace(name="deployed"))
        prs1.part = SimpleNamespace(name="oops-prs-radial-2", title="PRS-R2 Monsoon", modules=[])
        prs2 = MagicMock(deployed=True, armed=False, state=SimpleNamespace(name="deployed"))
        prs2.part = SimpleNamespace(name="oops-prs-radial-2", title="PRS-R2 Monsoon", modules=[])
        main_chute = MagicMock(deployed=False, armed=False, state=SimpleNamespace(name="stowed"))
        main_chute.part = SimpleNamespace(name="oops-prs-inline-125", title="PRS-I12 Alize", modules=[])
        vessel_chutes = SimpleNamespace(parts=SimpleNamespace(parachutes=[prs1, prs2, main_chute]))

        with self.assertLogs(aircraft.log, level="INFO") as cm:
            deployed = aircraft._deploy_drag_chutes(vessel_chutes, part_names=("oops-prs-radial-2",))
        self.assertEqual(deployed, 0)
        self.assertTrue(
            any("Drag/drogue chute(s) already deployed on touchdown (2/2)." in line for line in cm.output),
            cm.output,
        )
        prs1.deploy.assert_not_called()
        main_chute.deploy.assert_not_called()

        # 2. autoland_runway ramps rear brakes progressively by WoW and keeps nose gear at 0% with 4% hysteresis
        ctx = _make_ctx()
        ctx.vessel.reference_frame = "vref"
        ctx.vessel.situation.name = "landed"
        ctx.vessel.control.gear = True
        ctx.vessel.control.brakes = True
        ctx.mj.aircraft_approach.runways = ["KSC Runway 27"]
        ctx.mj.aircraft_approach.enabled = True
        ctx.mj.aircraft_approach.distance_to_runway = 0.0
        ctx.mj.aircraft_approach.state = "Rolling out"

        nose_writes: list[float] = []
        rear_writes: list[float] = []

        class _TrackWheel:
            def __init__(self, y_pos: float, init_brake: float, log_list: list[float]) -> None:
                self.has_brakes = True
                self._brakes = init_brake
                self._log = log_list
                self.part = SimpleNamespace(position=lambda _ref: (0.0, y_pos, 0.0))

            @property
            def brakes(self) -> float:
                return self._brakes

            @brakes.setter
            def brakes(self, val: float) -> None:
                self._brakes = val
                self._log.append(round(val, 2))

        nose_wh = _TrackWheel(12.0, 20.0, nose_writes)
        rear_wh = _TrackWheel(-4.0, 45.0, rear_writes)
        ctx.vessel.parts.wheels = [nose_wh, rear_wh]
        ctx.vessel.parts.parachutes = [prs1, prs2]
        ctx.vessel.parts.control_surfaces = []
        ctx.vessel.parts.all = [nose_wh.part, rear_wh.part]

        # Touchdown speed = 92.0 m/s, range = (45.0, 130.0)
        # hspd=92.0 -> wow=0.00 -> target=45.0 (first write: nose 20->0, rear already 45 -> no rear write)
        # hspd=90.0 -> wow=0.043 -> target=48.65 (delta 3.65 < 4.0 -> skipped!)
        # hspd=65.0 -> wow=0.501 -> target=87.57 (delta >= 4.0 -> rear updated ~87.6)
        # hspd=30.0 -> wow=0.894 -> target=120.96 (delta >= 4.0 -> rear updated ~121.0)
        # hspd=0.2  -> wow=1.000 -> target=130.0 (delta >= 4.0 -> rear updated 130.0 + stop)
        speeds = [92.0, 90.0, 65.0, 30.0, 0.2]
        idx = {"i": 0}

        def _flight(_rf=None):
            spd = speeds[min(idx["i"], len(speeds) - 1)]
            return SimpleNamespace(
                latitude=-0.05,
                longitude=-74.5,
                mean_altitude=72.0,
                surface_altitude=2.0,
                speed=spd,
                horizontal_speed=spd,
                vertical_speed=0.0,
                heading=270.0,
                pitch=0.0,
                roll=0.0,
                dynamic_pressure=1000.0,
            )

        ctx.vessel.flight.side_effect = _flight

        def _sleep(dt: float) -> None:
            if abs(dt - 0.15) < 1e-6:
                idx["i"] += 1

        with (
            patch("fsw.aircraft.play_jingle", return_value=None),
            patch("fsw.aircraft.time.sleep", side_effect=_sleep),
        ):
            res = aircraft.autoland_runway(
                ctx,
                "KSC",
                prefer_end="27",
                approach_speed_ms=108.0,
                touchdown_speed_ms=92.0,
                progressive_brakes=(45.0, 130.0),
                drag_chute_parts=("oops-prs-radial-2",),
            )

        self.assertIsInstance(res, Ok)
        self.assertEqual(nose_wh.brakes, 0.0)
        self.assertEqual(nose_writes, [0.0])
        # Skipped the 90.0 m/s tick (delta 3.65 < 4.0); wrote at 65.0, 30.0, and 0.2 m/s
        self.assertEqual(len(rear_writes), 3)
        self.assertAlmostEqual(rear_writes[0], 87.57, delta=0.2)
        self.assertAlmostEqual(rear_writes[1], 120.96, delta=0.2)
        self.assertAlmostEqual(rear_writes[2], 130.0, delta=0.1)

    def test_dynamic_approach_gate_shift_and_final_only_bank_clamp(self) -> None:
        # 1. geo.great_circle_destination round-trips distance & bearing accurately
        g_ksc27 = aircraft.RUNWAY_GATES["ksc_27"]
        dest_lat, dest_lon = geo.great_circle_destination(g_ksc27.lat_deg, g_ksc27.lon_deg, 90.0, 4400.0, 600_000.0)
        d_back, b_back = geo.great_circle_nav(g_ksc27.lat_deg, g_ksc27.lon_deg, dest_lat, dest_lon, 600_000.0)
        self.assertAlmostEqual(d_back, 4400.0, delta=1.0)
        self.assertAlmostEqual(b_back, 90.0, delta=0.2)

        # 2. align_approach_gate shifts ksc_27 outward proportionally to turn radius (> 1.5 km)
        def _run_gate_and_capture(gate_spd: float, roll_lim: float) -> tuple[float, float, float]:
            ctx = _make_ctx()
            ctx.vessel.situation.name = "flying"
            ctx.vessel.flight.return_value = SimpleNamespace(
                latitude=g_ksc27.lat_deg,
                longitude=-70.0,
                mean_altitude=1800.0,
                surface_altitude=1800.0,
                speed=160.0,
                horizontal_speed=160.0,
                vertical_speed=0.0,
                heading=270.0,
                pitch=0.0,
                roll=0.0,
            )
            captured: list[tuple[float, float, float]] = []

            def _fake_cruise(_ctx, lat, lon, **kwargs):
                captured.append((lat, lon, kwargs["roll_limit"]))
                return Ok(detail="mock")

            with (
                patch("fsw.aircraft.cruise_to_coords", side_effect=_fake_cruise),
                patch("fsw.aircraft.time.sleep", return_value=None),
            ):
                # Start aligned in Leg 2 by overriding flight after cruise
                ctx.mj.aircraft_autopilot.enabled = True
                ctx.vessel.flight.return_value = SimpleNamespace(
                    latitude=g_ksc27.lat_deg,
                    longitude=-70.0,
                    mean_altitude=g_ksc27.alt_m,
                    surface_altitude=g_ksc27.alt_m,
                    speed=gate_spd,
                    horizontal_speed=gate_spd,
                    vertical_speed=0.0,
                    heading=270.0,
                    pitch=0.0,
                    roll=0.0,
                )
                res = aircraft.align_approach_gate(
                    ctx, "ksc_27", gate_speed_ms=gate_spd, roll_limit=roll_lim, descent_km=12.0
                )
            self.assertIsInstance(res, Ok)
            return captured[-1]

        # Helios 2 heavy (125 m/s @ 22 deg): turn_r=3.94 km -> ~4.40 km outward shift along 090 deg
        h_lat, h_lon, h_roll = _run_gate_and_capture(125.0, 22.0)
        h_shift_m = geo.great_circle_distance_m(g_ksc27.lat_deg, g_ksc27.lon_deg, h_lat, h_lon, 600_000.0)
        self.assertEqual(h_roll, 22.0)
        self.assertGreater(h_lon, g_ksc27.lon_deg)  # shifted east (opposite 270)
        self.assertAlmostEqual(h_shift_m, 4398.0, delta=50.0)

        # Daedalus 1 (95 m/s @ 25 deg): turn_r=1.97 km -> ~0.85 km outward shift
        d_lat, d_lon, d_roll = _run_gate_and_capture(95.0, 25.0)
        d_shift_m = geo.great_circle_distance_m(g_ksc27.lat_deg, g_ksc27.lon_deg, d_lat, d_lon, 600_000.0)
        self.assertEqual(d_roll, 25.0)
        self.assertAlmostEqual(d_shift_m, 852.0, delta=30.0)

        # Slow aircraft (75 m/s @ 25 deg): turn_r=1.23 km <= 1.5 km -> zero shift
        s_lat, s_lon, _ = _run_gate_and_capture(75.0, 25.0)
        self.assertAlmostEqual(s_lat, g_ksc27.lat_deg, places=6)
        self.assertAlmostEqual(s_lon, g_ksc27.lon_deg, places=6)

        # 3. autoland_runway uses 22 deg bank while > 5.5 km & not touchdown/flare, tightens to 12 deg on final
        ctx = _make_ctx()
        ap = SimpleNamespace(enabled=False, pitch_up_limit=15.0, pitch_down_limit=10.0, roll_limit=25.0, bank_angle=25.0)
        ctx.mj.aircraft_autopilot = ap
        ctx.mj.aircraft_approach.runways = ["KSC Runway 27"]
        ctx.mj.aircraft_approach.enabled = True
        ctx.vessel.parts.all = [object()]
        ctx.vessel.parts.control_surfaces = []

        # Frames: (sit, state, dist_m, hspd)
        seq = [
            ("flying", "Proceeding to the initial approach point", 11_000.0, 120.0),
            ("flying", "Proceeding to the final approach point", 7_000.0, 110.0),
            ("flying", "Proceeding to the touchdown point", 6_200.0, 108.0),
            ("flying", "Proceeding to the initial approach point", 8_000.0, 112.0),  # simulated go-around
            ("flying", "Proceeding to the final approach point", 5_200.0, 105.0),  # <= 5.5 km tightens even before touchdown state
            ("landed", "Rolling out", 0.0, 0.2),
        ]
        idx = {"i": 0}
        roll_trace: list[tuple[float, float]] = []
        ctx.mj.aircraft_approach.state = seq[0][1]
        ctx.mj.aircraft_approach.distance_to_runway = seq[0][2]

        def _flight(_rf=None):
            sit, st, dm, spd = seq[min(idx["i"], len(seq) - 1)]
            ctx.vessel.situation.name = sit
            ctx.mj.aircraft_approach.state = st
            ctx.mj.aircraft_approach.distance_to_runway = dm
            return SimpleNamespace(
                latitude=-0.05,
                longitude=-74.4,
                mean_altitude=600.0 if sit == "flying" else 72.0,
                surface_altitude=530.0 if sit == "flying" else 2.0,
                speed=spd,
                horizontal_speed=spd,
                vertical_speed=-3.0 if sit == "flying" else 0.0,
                heading=270.0,
                pitch=2.0,
                roll=0.0,
                dynamic_pressure=4000.0,
            )

        ctx.vessel.flight.side_effect = _flight

        def _sleep(dt: float) -> None:
            if abs(dt - 0.15) < 1e-6:
                roll_trace.append((ap.roll_limit, ap.bank_angle))
                idx["i"] += 1

        with (
            patch("fsw.aircraft.play_jingle", return_value=None),
            patch("fsw.aircraft.time.sleep", side_effect=_sleep),
        ):
            res = aircraft.autoland_runway(ctx, "KSC", prefer_end="27", roll_limit=12.0)

        self.assertIsInstance(res, Ok)
        self.assertEqual(
            roll_trace,
            [
                (22.0, 22.0),  # 11 km initial approach -> 22 deg
                (22.0, 22.0),  # 7 km final approach -> 22 deg
                (12.0, 12.0),  # 6.2 km touchdown point state -> 12 deg
                (22.0, 22.0),  # 8 km go-around initial approach -> 22 deg
                (12.0, 12.0),  # 5.2 km (<= 5.5 km) -> 12 deg
            ],
        )

    def test_takeoff_runway_custom_rotate_pitch_and_ssto_forward(self) -> None:
        ctx = _make_ctx()
        ctx.vessel.situation.name = "landed"
        ctx.vessel.control.gear = True
        ap = SimpleNamespace(
            enabled=False,
            heading_target=90.0,
            heading_hold_enabled=False,
            speed_target=0.0,
            speed_hold_enabled=False,
            vert_speed_target=0.0,
            altitude_target=0.0,
            altitude_hold_enabled=False,
            vert_speed_hold_enabled=False,
            roll_target=0.0,
            roll_hold_enabled=False,
            pitch_up_limit=12.0,
            pitch_down_limit=10.0,
            roll_limit=22.0,
            bank_angle=22.0,
        )
        ctx.mj.aircraft_autopilot = ap

        timeline = [
            ("landed", 2.0, 72.0, 0.0),
            ("landed", 2.0, 72.0, 95.0),
            ("flying", 160.0, 230.0, 120.0),
            ("flying", 1650.0, 1720.0, 175.0),
        ]
        idx = {"i": 0}
        ground_roll_pitches: list[float] = []

        orig_roll = aircraft._engage_ground_roll

        def _rec_roll(c, hdg, pitch_deg=0.5):
            ground_roll_pitches.append(pitch_deg)
            orig_roll(c, hdg, pitch_deg=pitch_deg)

        def _flight(_rf=None):
            sit, agl, alt, hspd = timeline[min(idx["i"], len(timeline) - 1)]
            ctx.vessel.situation.name = sit
            return SimpleNamespace(
                latitude=-0.05,
                longitude=-74.5,
                mean_altitude=alt,
                surface_altitude=agl,
                speed=hspd,
                horizontal_speed=hspd,
                vertical_speed=15.0,
                heading=90.0,
                pitch=1.0,
                roll=0.0,
                dynamic_pressure=3500.0,
            )

        ctx.vessel.flight.side_effect = _flight

        def _sleep(dt: float) -> None:
            if abs(dt - 0.15) < 1e-6:
                idx["i"] += 1

        with (
            patch("fsw.aircraft._engage_ground_roll", side_effect=_rec_roll),
            patch("fsw.aircraft.play_jingle", return_value=None),
            patch("fsw.aircraft.time.sleep", side_effect=_sleep),
        ):
            res = aircraft.takeoff_runway(
                ctx,
                heading_deg=90.0,
                rotate_speed_ms=92.0,
                rotate_pitch_deg=7.0,
                pitch_up_limit=12.0,
                ground_roll_smart_ass=True,
            )
        self.assertIsInstance(res, Ok)
        self.assertEqual(ground_roll_pitches, [1.0, 7.0])

        # ssto_to_orbit forwards rotate_pitch_deg and pitch_up_limit to takeoff_runway
        ctx_ssto = _make_ctx()
        ctx_ssto.vessel.situation.name = "landed"
        ctx_ssto.vessel.flight.return_value = SimpleNamespace(
            latitude=-0.05, longitude=-74.5, mean_altitude=72.0, surface_altitude=2.0, speed=0.0
        )
        with patch("fsw.spaceplane.takeoff_runway", return_value=Failed(reason="stop")) as mock_to:
            res_ssto = spaceplane.ssto_to_orbit(
                ctx_ssto, rotate_speed_ms=92.0, rotate_pitch_deg=7.0, pitch_up_limit=12.0
            )
        self.assertIsInstance(res_ssto, Failed)
        self.assertEqual(mock_to.call_args.kwargs["rotate_pitch_deg"], 7.0)
        self.assertEqual(mock_to.call_args.kwargs["pitch_up_limit"], 12.0)
        self.assertFalse(mock_to.call_args.kwargs["handoff_to_autopilot"])

    def test_ssto_seamless_smart_ass_takeoff_pitch_ramp_and_70km_rcs(self) -> None:
        # 1. takeoff_runway(handoff_to_autopilot=False) exits at AGL > 150 m on Smart A.S.S. with zero AircraftAutopilot handoff
        ctx = _make_ctx()
        ctx.vessel.situation.name = "landed"
        ctx.vessel.control.gear = True
        ap = SimpleNamespace(enabled=False)
        ctx.mj.aircraft_autopilot = ap

        timeline = [
            ("landed", 2.0, 72.0, 0.0),
            ("landed", 2.0, 72.0, 95.0),
            ("flying", 60.0, 130.0, 110.0),
            ("flying", 160.0, 230.0, 125.0),
        ]
        idx = {"i": 0}

        def _flight(_rf=None):
            sit, agl, alt, hspd = timeline[min(idx["i"], len(timeline) - 1)]
            ctx.vessel.situation.name = sit
            return SimpleNamespace(
                latitude=-0.05,
                longitude=-74.5,
                mean_altitude=alt,
                surface_altitude=agl,
                speed=hspd,
                horizontal_speed=hspd,
                vertical_speed=15.0,
                heading=90.0,
                pitch=7.0,
                roll=0.0,
                dynamic_pressure=3500.0,
            )

        ctx.vessel.flight.side_effect = _flight

        def _sleep(dt: float) -> None:
            if abs(dt - 0.15) < 1e-6:
                idx["i"] += 1

        with (
            patch("fsw.aircraft.play_jingle", return_value=None),
            patch("fsw.aircraft.time.sleep", side_effect=_sleep),
        ):
            res = aircraft.takeoff_runway(
                ctx,
                heading_deg=90.0,
                rotate_speed_ms=92.0,
                rotate_pitch_deg=7.0,
                pitch_up_limit=12.0,
                ground_roll_smart_ass=True,
                handoff_to_autopilot=False,
            )

        self.assertIsInstance(res, Ok)
        self.assertFalse(ap.enabled)
        self.assertFalse(ctx.vessel.control.gear)
        self.assertEqual(ctx.mj.smart_ass.autopilot_mode, "surface")
        self.assertEqual(ctx.mj.smart_ass.surface_pitch, 7.0)

        # 2. ssto_to_orbit smoothly ramps Smart A.S.S. pitch 7 -> 18 deg across 0.2..1.5 km and enables RCS at 70.5 km before circularize
        ctx2 = _make_ctx()
        ctx2.vessel.situation.name = "flying"
        ctx2.vessel.control.rcs = False
        r1 = _FakeRapier("AirBreathing")
        ctx2.vessel.parts.engines = [r1]
        ctx2.vessel.parts.all = [SimpleNamespace(skin_temperature=600.0)]

        # (alt_m, ap_m, pe_m, spd)
        frames = [
            (230.0, 500.0, -550_000.0, 125.0),     # initial check (> 150 m AGL -> skips takeoff_runway)
            (250.0, 800.0, -550_000.0, 130.0),     # 0.25 km -> ~7 deg
            (850.0, 2_000.0, -540_000.0, 180.0),   # 0.85 km -> ~12-13 deg
            (1_600.0, 4_000.0, -520_000.0, 240.0), # 1.60 km -> 18 deg
            (71_000.0, 100_500.0, 10_000.0, 2150.0),  # MECO + > 70.5 km -> RCS ON before circularize!
        ]
        idx2 = {"i": 0}
        pitches: list[float] = []
        rcs_before_circ: list[bool] = []

        def _rec_surf(_c, _hdg, pitch, _roll=0.0):
            pitches.append(pitch)

        def _fake_circ(c, **_kw):
            rcs_before_circ.append(bool(c.vessel.control.rcs))
            return Ok(detail="circ")

        def _flight2(_rf=None):
            alt_m, ap_m, pe_m, spd = frames[min(idx2["i"], len(frames) - 1)]
            ctx2.vessel.orbit.apoapsis_altitude = ap_m
            ctx2.vessel.orbit.periapsis_altitude = pe_m
            return SimpleNamespace(
                latitude=0.0,
                longitude=-74.5,
                mean_altitude=alt_m,
                surface_altitude=alt_m,
                speed=spd,
                vertical_speed=80.0,
                pitch=10.0,
                roll=0.0,
                heading=90.0,
            )

        ctx2.vessel.flight.side_effect = _flight2

        def _adv2(_dt: float) -> None:
            idx2["i"] += 1
            ctx2.sc.ut += 2.0

        with (
            patch("fsw.spaceplane._set_smart_ass_surface", side_effect=_rec_surf),
            patch("fsw.spaceplane.circularize", side_effect=_fake_circ),
            patch("fsw.spaceplane.clear_nodes"),
            patch("fsw.spaceplane.play_jingle", return_value=None),
            patch("fsw.spaceplane.time.sleep", side_effect=_adv2),
            patch("fsw.spaceplane.time.monotonic", side_effect=[float(t * 2) for t in range(1, 30)]),
        ):
            res2 = spaceplane.ssto_to_orbit(
                ctx2, alt_km=100.0, rotate_pitch_deg=7.0, pitch_up_limit=12.0, climb_pitch_deg=18.0
            )

        self.assertIsInstance(res2, Ok)
        self.assertEqual(pitches[0], 7.0)
        self.assertTrue(any(11.0 <= p <= 14.0 for p in pitches), f"Expected intermediate ramp pitch in {pitches}")
        self.assertIn(18.0, pitches)
        self.assertEqual(rcs_before_circ, [True])
        self.assertTrue(ctx2.vessel.control.rcs)

    @patch("fsw.spaceplane.autoland_runway", return_value=Ok(detail="Stopped on KSC Runway 09"))
    @patch("fsw.spaceplane.align_approach_gate", return_value=Ok(detail="Gate ksc_09"))
    def test_land_spaceplane_tiered_reentry_aerowarp_70km_rcs_and_pattern_bank(
        self,
        mock_gate: MagicMock,
        mock_autoland: MagicMock,
    ) -> None:
        ctx = _make_ctx()
        ctx.autowarp = True
        ctx.vessel.crew_count = 0
        ctx.vessel.control.rcs = True  # Starts with orbital RCS ON
        skin_part = SimpleNamespace(skin_temperature=500.0)
        ctx.vessel.parts.all = [skin_part]
        ctx.vessel.situation.name = "sub_orbital"
        ctx.vessel.orbit.periapsis_altitude = 40_000.0

        # (alt_m, spd, mach, skin_k, user_warp_before_tick)
        # Note: disarm_aircraft zeroes warp on entry (tick 0 -> 1x), then user engages 4x from tick 1 onward.
        frames = [
            (71_500.0, 2200.0, 7.0, 400.0, 0),   # 0: >70 km -> RCS stays ON (1x right after entry disarm)
            (70_500.0, 2180.0, 6.9, 500.0, 3),   # 1: >70 km -> RCS still ON, Skin <1500 K -> 4x OK
            (55_000.0, 2100.0, 6.5, 1100.0, 3),  # 2: <70 km -> RCS OFF! Skin <1500 K -> 4x OK
            (38_000.0, 1700.0, 5.2, 1600.0, 3),  # 3: 1500 <= Skin < 1750 K -> steps down 4x -> 2x
            (34_000.0, 1500.0, 4.6, 1780.0, 1),  # 4: Skin >= 1750 K -> drops to 1x
            (16_000.0, 420.0, 1.4, 650.0, 3),    # 5: <20 km cool glide -> 4x OK!
            (10_300.0, 310.0, 1.0, 420.0, 3),    # 6: <= 10.5 km approaching jet switch -> drops to 1x
            (9_800.0, 250.0, 0.8, 380.0, 0),     # 7: <= 10 km & <= 300 m/s -> exits to KSC gate
        ]
        idx = {"i": 0}
        ctx.sc.physics_warp_factor = frames[0][4]
        rcs_trace: list[bool] = []
        warp_trace: list[int] = []

        def _flight(_rf=None):
            alt_m, spd, mach, skin, _wf = frames[min(idx["i"], len(frames) - 1)]
            skin_part.skin_temperature = skin
            return SimpleNamespace(
                latitude=-0.05,
                longitude=-78.0,
                mean_altitude=alt_m,
                surface_altitude=alt_m,
                speed=spd,
                mach=mach,
                vertical_speed=-40.0,
                pitch=15.0,
                roll=0.0,
                heading=90.0,
            )

        ctx.vessel.flight.side_effect = _flight

        def _sleep(_dt: float) -> None:
            rcs_trace.append(bool(ctx.vessel.control.rcs))
            warp_trace.append(ctx.sc.physics_warp_factor + 1)
            idx["i"] += 1
            if idx["i"] < len(frames):
                ctx.sc.physics_warp_factor = frames[idx["i"]][4]

        with patch("fsw.spaceplane.time.sleep", side_effect=_sleep):
            res = spaceplane.land_spaceplane_at_ksc(
                ctx,
                roll_limit=12.0,
                approach_roll_limit=35.0,
                max_warp=4,
                user_warp=True,
            )

        self.assertIsInstance(res, Ok)
        # RCS stayed ON above 70 km (71.5 & 70.5 km), then turned OFF at 55 km (< 70 km) and stayed OFF
        self.assertEqual(rcs_trace, [True, True, False, False, False, False, False])
        # Tiered warp: 1x (entry) -> 4x (70.5 km) -> 4x (55 km <1500 K) -> 2x (1600 K) -> 1x (1780 K) -> 4x (16 km cool glide) -> 1x (<=10.5 km)
        self.assertEqual(warp_trace, [1, 4, 4, 2, 1, 4, 1])
        # Gate received 35 deg pattern bank and 1800 m transit alt; autoland received 12 deg final & 35 deg approach bank
        self.assertEqual(mock_gate.call_args.kwargs["roll_limit"], 35.0)
        self.assertEqual(mock_gate.call_args.kwargs["transit_alt_m"], 1800.0)
        self.assertEqual(mock_autoland.call_args.kwargs["roll_limit"], 12.0)
        self.assertEqual(mock_autoland.call_args.kwargs["approach_roll_limit"], 35.0)

    def test_high_alt_gate_descent_vs_straight_warp_and_35deg_pattern_bank(self) -> None:
        # 1. align_approach_gate from 9,975 m uses 24 m/s descent VS & 15 deg pitch_down on Leg 1a/1b/2,
        #    and allows 4x straight-line warp in Leg 2 when |roll| < 5, |hdg_err| < 3, dist > 4 km
        ctx = _make_ctx()
        ctx.autowarp = True
        ctx.vessel.situation.name = "flying"
        ctx.mj.aircraft_autopilot.enabled = True
        gate = aircraft.RUNWAY_GATES["ksc_09"]
        cruise_calls: list[dict] = []

        def _fake_cruise(_c, _lat, _lon, **kwargs):
            cruise_calls.append(dict(kwargs))
            return Ok(detail="mock")

        # Leg 1a + 1b + 2 ticks: start 7 deg (~73 km > ToD 48.9 km) west of gate at 9,975 m -> exercises Leg 1a + Leg 1b + Leg 2
        leg2_frames = [
            (gate.lat_deg, gate.lon_deg - 7.0, 9_975.0, 160.0, 90.0, 0.0),  # initial dist check (73 km > ToD -> Leg 1a + 1b)
            (gate.lat_deg, gate.lon_deg - 2.0, 4_500.0, 140.0, 90.0, 0.0),  # Leg 1b alt check -> dynamic 11 deg glide
            (gate.lat_deg, gate.lon_deg, 3_500.0, 120.0, 90.0, 1.0),        # Leg 2 init + tick 0 (entry 1x, then user engages 4x)
            (gate.lat_deg, gate.lon_deg, 3_200.0, 120.0, 90.0, 1.0),        # Leg 2 tick 1 (straight descent -> 4x allowed!)
            (gate.lat_deg, gate.lon_deg, 2_800.0, 120.0, 105.0, 12.0),      # Leg 2 tick 2 (turning -> drops to 1x!)
            (gate.lat_deg, gate.lon_deg, 1_050.0, 110.0, 90.0, 0.5),        # Leg 2 tick 3 (aligned -> exit)
        ]
        f_idx = {"i": 0}
        leg2_warps: list[int] = []

        def _flight(_rf=None):
            lat, lon, alt, spd, hdg, roll = leg2_frames[min(f_idx["i"], len(leg2_frames) - 1)]
            return SimpleNamespace(
                latitude=lat,
                longitude=lon,
                mean_altitude=alt,
                surface_altitude=alt - 70.0,
                speed=spd,
                horizontal_speed=spd,
                vertical_speed=-20.0 if alt > 1200.0 else 0.0,
                heading=hdg,
                pitch=-8.0 if alt > 1200.0 else 1.0,
                roll=roll,
                dynamic_pressure=3000.0,
            )

        ctx.vessel.flight.side_effect = _flight

        def _fake_cruise_adv(_c, _lat, _lon, **kwargs):
            cruise_calls.append(dict(kwargs))
            f_idx["i"] += 1
            return Ok(detail="mock")

        def _sleep_gate(dt: float) -> None:
            if abs(dt - 0.15) < 1e-6:
                leg2_warps.append(ctx.sc.physics_warp_factor + 1)
                f_idx["i"] += 1
                ctx.sc.physics_warp_factor = 3  # user requests 4x before next tick

        ctx.sc.physics_warp_factor = 3  # user at 4x entering Leg 2
        with (
            patch("fsw.aircraft.cruise_to_coords", side_effect=_fake_cruise_adv),
            patch("fsw.aircraft.time.sleep", side_effect=_sleep_gate),
        ):
            res = aircraft.align_approach_gate(
                ctx,
                "ksc_09",
                transit_alt_m=1800.0,
                roll_limit=35.0,
                max_warp=4,
                user_warp=True,
            )

        self.assertIsInstance(res, Ok)
        self.assertEqual(len(cruise_calls), 2)
        # Leg 1a arrives at dynamic ToD (~48.9 km) with 600 m min AGL; Leg 1b enables 11 deg glide & dynamic VS
        self.assertGreater(cruise_calls[0]["arrival_km"], 45.0)
        self.assertEqual(cruise_calls[0]["min_agl_m"], 600.0)
        self.assertEqual(cruise_calls[0]["climb_vs_ms"], 24.0)
        self.assertEqual(cruise_calls[0]["pitch_down_limit"], 15.0)
        self.assertTrue(cruise_calls[0]["use_airbrakes"])
        self.assertEqual(cruise_calls[1]["glide_slope_deg"], 11.0)
        self.assertEqual(cruise_calls[1]["min_agl_m"], 600.0)
        self.assertGreaterEqual(cruise_calls[1]["climb_vs_ms"], 12.0)
        self.assertLessEqual(cruise_calls[1]["climb_vs_ms"], 40.0)
        # Leg 2 configured 35 deg bank_angle, kept 4x straight-line, dropped to 1x when banking
        self.assertEqual(ctx.mj.aircraft_autopilot.bank_angle, 35.0)
        self.assertEqual(leg2_warps, [1, 4, 1])

        # 2. autoland_runway with approach_roll_limit=35.0 & roll_limit=12.0 banks 35 deg > 5.5 km and clamps 12 deg <= 5.5 km
        ctx_al = _make_ctx()
        ctx_al.autowarp = True
        ctx_al.vessel.control.gear = True
        ap_al = SimpleNamespace(enabled=False, pitch_up_limit=15.0, pitch_down_limit=10.0, roll_limit=25.0, bank_angle=25.0)
        ctx_al.mj.aircraft_autopilot = ap_al
        ctx_al.mj.aircraft_approach.runways = ["KSC Runway 09"]
        ctx_al.mj.aircraft_approach.enabled = True
        ctx_al.vessel.parts.all = [object()]
        ctx_al.vessel.parts.control_surfaces = []

        seq_al = [
            ("flying", "Proceeding to the initial approach point", 9_000.0, 500.0, 100.0, 3),  # >5.5 km -> 35 deg, straight >4 km -> 4x!
            ("flying", "Proceeding to the touchdown point", 3_500.0, 260.0, 80.0, 3),          # <=5.5 km -> 12 deg, <=4 km -> 2x cap!
            ("landed", "Rolling out", 0.0, 2.0, 0.2, 0),
        ]
        al_i = {"i": 0}
        al_rolls: list[tuple[float, float]] = []
        al_warps: list[int] = []
        ctx_al.sc.physics_warp_factor = 3
        ctx_al.mj.aircraft_approach.state = seq_al[0][1]
        ctx_al.mj.aircraft_approach.distance_to_runway = seq_al[0][2]

        def _flight_al(_rf=None):
            sit, st, dm, agl, spd, _wf = seq_al[min(al_i["i"], len(seq_al) - 1)]
            ctx_al.vessel.situation.name = sit
            ctx_al.mj.aircraft_approach.state = st
            ctx_al.mj.aircraft_approach.distance_to_runway = dm
            return SimpleNamespace(
                latitude=-0.05,
                longitude=-75.5,
                mean_altitude=agl + 70.0,
                surface_altitude=agl,
                speed=spd,
                horizontal_speed=spd,
                vertical_speed=-5.0 if sit == "flying" else 0.0,
                heading=90.0,
                pitch=1.0,
                roll=1.0,
                dynamic_pressure=3000.0,
            )

        ctx_al.vessel.flight.side_effect = _flight_al

        def _sleep_al(dt: float) -> None:
            if abs(dt - 0.15) < 1e-6:
                al_rolls.append((ap_al.roll_limit, ap_al.bank_angle))
                al_warps.append(ctx_al.sc.physics_warp_factor + 1)
                al_i["i"] += 1
                if al_i["i"] < len(seq_al):
                    ctx_al.sc.physics_warp_factor = seq_al[al_i["i"]][5]

        with (
            patch("fsw.aircraft.play_jingle", return_value=None),
            patch("fsw.aircraft.time.sleep", side_effect=_sleep_al),
        ):
            res_al = aircraft.autoland_runway(
                ctx_al,
                "KSC",
                prefer_end="09",
                roll_limit=12.0,
                approach_roll_limit=35.0,
                max_warp=4,
                user_warp=True,
            )

        self.assertIsInstance(res_al, Ok)
        self.assertEqual(al_rolls, [(35.0, 35.0), (12.0, 12.0)])
        self.assertEqual(al_warps, [4, 2])

    def test_autoland_allows_2x_warp_with_gear_down_until_2200m_or_180m_and_auto_ramp_turn_cap(self) -> None:
        # 1. autoland_runway allows 2x warp on stabilized final with gear down >= 2.2 km & >= 180 m, locks 1x inside
        ctx = _make_ctx()
        ctx.autowarp = True
        ctx.sc.physics_warp_factor = 1  # user at 2x
        ctx.vessel.control.gear = True  # gear already deployed
        ctx.vessel.parts.all = [object()]
        ctx.vessel.parts.control_surfaces = []
        ctx.mj.aircraft_approach.runways = ["KSC Runway 27"]
        ctx.mj.aircraft_approach.enabled = True

        # (sit, state, dist_m, agl_m, hspd, user_warp_before_tick)
        seq = [
            ("flying", "Proceeding to the touchdown point", 4000.0, 260.0, 100.0, 1),  # gear down, >=2.2km & >=180m -> 2x OK
            ("flying", "Proceeding to the touchdown point", 2100.0, 210.0, 96.0, 1),   # < 2.2 km -> drops to 1x
            ("flying", "Proceeding to the touchdown point", 3000.0, 170.0, 96.0, 1),   # < 180 m AGL -> drops to 1x
            ("landed", "Rolling out", 0.0, 2.0, 0.2, 0),
        ]
        idx = {"i": 0}
        warp_after_tick: list[int] = []

        def _flight(_rf=None):
            sit, st, dm, agl, spd, _wf = seq[min(idx["i"], len(seq) - 1)]
            ctx.vessel.situation.name = sit
            ctx.mj.aircraft_approach.state = st
            ctx.mj.aircraft_approach.distance_to_runway = dm
            return SimpleNamespace(
                latitude=-0.05,
                longitude=-74.5,
                mean_altitude=agl + 70.0,
                surface_altitude=agl,
                speed=spd,
                horizontal_speed=spd,
                vertical_speed=-4.0 if sit == "flying" else 0.0,
                heading=270.0,
                pitch=1.0,
                roll=0.5,
                dynamic_pressure=3500.0,
            )

        ctx.vessel.flight.side_effect = _flight

        def _sleep(dt: float) -> None:
            if abs(dt - 0.15) < 1e-6:
                warp_after_tick.append(ctx.sc.physics_warp_factor + 1)
                idx["i"] += 1
                if idx["i"] < len(seq):
                    ctx.sc.physics_warp_factor = seq[idx["i"]][5]

        with (
            patch("fsw.aircraft.play_jingle", return_value=None),
            patch("fsw.aircraft.time.sleep", side_effect=_sleep),
        ):
            res = aircraft.autoland_runway(ctx, "KSC", prefer_end="27", max_warp=2, user_warp=True)

        self.assertIsInstance(res, Ok)
        self.assertEqual(warp_after_tick, [2, 1, 1])

        # 2. auto_ramp=True AeroWarpGovernor allows up to 2x during mid-alt/non-tiered steady turns (<= 25 deg, >= 300 m)
        ctx2 = _make_ctx()
        ctx2.autowarp = True
        ctx2.sc.physics_warp_factor = 2  # 3x
        gov_tiered = aircraft.AeroWarpGovernor(
            max_warp=4, min_agl_m=300.0, high_agl_m=1500.0, tiered=True, auto_ramp=True, label="cruise"
        )
        # Mid-alt (900 m) steady turn (roll=18 deg <= 25 deg): steps down 3x -> 2x instead of 1x
        self.assertEqual(
            gov_tiered.update(ctx2, roll_deg=18.0, pitch_deg=2.0, vs_ms=-2.0, agl_m=900.0, hdg_err_deg=30.0, now=1.0),
            2,
        )
        self.assertTrue(gov_tiered.warp_ok)
        self.assertEqual(gov_tiered.max_warp, 2)
        # Steep bank (> 25 deg) drops to 1x
        self.assertEqual(
            gov_tiered.update(ctx2, roll_deg=27.0, pitch_deg=2.0, vs_ms=-2.0, agl_m=900.0, hdg_err_deg=30.0, now=2.0),
            1,
        )
        self.assertFalse(gov_tiered.warp_ok)

    def test_engine_part_filter_and_helios2_never_ignites_payload_engines(self) -> None:
        from fsw import Helios2
        from fsw.aircraft import _activate_all_engines
        from fsw.spaceplane import _activate_spaceplane_engines, _infer_takeoff_engine_part

        cutlass_1 = SimpleNamespace(active=False, has_modes=True, part=SimpleNamespace(name="nfa-multimodal-25-2"))
        cutlass_2 = SimpleNamespace(active=False, has_modes=True, part=SimpleNamespace(name="nfa-multimodal-25-2"))
        spark = SimpleNamespace(active=False, has_modes=False, part=SimpleNamespace(name="liquidEngineMini.v2"))
        terrier = SimpleNamespace(active=False, has_modes=False, part=SimpleNamespace(name="liquidEngine3.v2"))
        vessel = SimpleNamespace(parts=SimpleNamespace(engines=[cutlass_1, cutlass_2, spark, terrier]))

        # 1. Explicit part_name filter activates only CUTLASS engines; cargo-bay Spark & Terrier stay off.
        self.assertEqual(_activate_all_engines(vessel, part_name="nfa-multimodal-25-2"), 2)
        self.assertTrue(cutlass_1.active and cutlass_2.active)
        self.assertFalse(spark.active or terrier.active)

        # 2. Spaceplane helper with engine_part=None still activates only multimodal engines & infers takeoff filter.
        cutlass_1.active = False
        cutlass_2.active = False
        self.assertEqual(_infer_takeoff_engine_part(vessel, None), "nfa-multimodal-25-2")
        self.assertEqual(_activate_spaceplane_engines(vessel, engine_part=None), 2)
        self.assertTrue(cutlass_1.active and cutlass_2.active)
        self.assertFalse(spark.active or terrier.active)

        # 3. Helios2 forwards SPEC.engine_part to takeoff, to_orbit, return_to_ksc, and prepare_for_reentry.
        craft = MagicMock()
        craft.mission.dry_run = False
        craft.vessel.mass = 225_000.0
        craft.vessel.crew = []
        craft.vessel.parts.with_name.return_value = []
        craft.vessel.parts.engines = [cutlass_1, cutlass_2, spark, terrier]
        craft.takeoff_runway.return_value = Ok()
        craft.ssto_to_orbit.return_value = Ok()
        craft.autoland_runway.return_value = Ok()
        craft.land_spaceplane_at_ksc.return_value = Ok()
        ship = Helios2(craft)
        ship.takeoff()
        ship.to_orbit()
        ship.land_at_runway()
        ship.return_to_ksc()
        ship.prepare_for_reentry()
        self.assertEqual(craft.takeoff_runway.call_args.kwargs["engine_part"], "nfa-multimodal-25-2")
        self.assertEqual(craft.ssto_to_orbit.call_args.kwargs["engine_part"], "nfa-multimodal-25-2")
        self.assertNotIn("engine_part", craft.autoland_runway.call_args.kwargs)
        self.assertEqual(craft.land_spaceplane_at_ksc.call_args.kwargs["engine_part"], "nfa-multimodal-25-2")
        craft.activate_engines.assert_called_once_with(part_name="nfa-multimodal-25-2")

    @patch("fsw.spaceplane.autoland_runway", return_value=Ok(detail="Stopped on KSC Runway 09"))
    @patch("fsw.spaceplane.align_approach_gate", return_value=Ok(detail="Gate ksc_09"))
    def test_land_spaceplane_closed_loop_8km_ridge_guidance_thermal_clamp_and_airbrakes(
        self,
        _mock_gate: MagicMock,
        _mock_autoland: MagicMock,
    ) -> None:
        from fsw import specs

        assert specs.HELIOS_2.reentry is not None
        self.assertEqual(specs.HELIOS_2.reentry.pe_km, 34.0)
        self.assertEqual(specs.HELIOS_2.reentry.target_lon_deg, -79.5)

        # Unit check on closed-loop AoA modulation, rate limiting, and thermal upward clamp
        self.assertEqual(spaceplane._compute_guided_reentry_aoa(0.0, prev_aoa_deg=25.0), 25.0)
        # Overshoot east (+5 deg -> raw 40 deg) rate-limited to +1.5 deg/tick -> 26.5
        self.assertEqual(spaceplane._compute_guided_reentry_aoa(5.0, prev_aoa_deg=25.0), 26.5)
        # Undershoot west (-4 deg -> raw 15 deg) rate-limited to -1.5 deg/tick -> 23.5
        self.assertEqual(spaceplane._compute_guided_reentry_aoa(-4.0, prev_aoa_deg=25.0), 23.5)
        # Thermal clamp overrides undershoot when skin temp > max_skin - 150 K (1775 K > 1700 K -> floor 32.5 -> +1.5 to 26.5)
        self.assertEqual(
            spaceplane._compute_guided_reentry_aoa(-4.0, prev_aoa_deg=25.0, peak_skin_k=1775.0, max_skin_temp_k=1850.0),
            26.5,
        )

        # End-to-end live 8 km atmospheric_trajectory modulation inside land_spaceplane_at_ksc
        ctx = _make_ctx()
        ctx.vessel.crew_count = 1
        skin_part = SimpleNamespace(skin_temperature=600.0)
        ctx.vessel.parts.all = [skin_part]
        ctx.vessel.situation.name = "flying"
        ctx.vessel.orbit.periapsis_altitude = 34_000.0

        r0 = 600_000.0
        body = ctx.vessel.orbit.body
        body.longitude_at_position.side_effect = lambda pos, _rf: math.degrees(math.atan2(pos[2], pos[0]))
        body.latitude_at_position.side_effect = lambda pos, _rf: math.degrees(
            math.asin(max(-1.0, min(1.0, pos[1] / math.sqrt(pos[0] ** 2 + pos[1] ** 2 + pos[2] ** 2))))
        )
        body.surface_position.side_effect = lambda lat, lon, _rf: (lon, lat, 0.0)

        def _traj_for_8km_lon(cross_lon: float) -> list[tuple[float, float, float, float]]:
            pts = []
            for ut, alt_m, lon in ((100.0, 12_000.0, cross_lon - 2.0), (200.0, 4_000.0, cross_lon + 2.0)):
                r = r0 + alt_m
                lat_r, lon_r = math.radians(-0.05), math.radians(lon)
                pts.append((ut, r * math.cos(lat_r) * math.cos(lon_r), r * math.sin(lat_r), r * math.cos(lat_r) * math.sin(lon_r)))
            return pts

        dp = SimpleNamespace(
            entry=SimpleNamespace(mode=None, angle=None),
            high_altitude=SimpleNamespace(mode=None, angle=None),
            low_altitude=SimpleNamespace(mode=None, angle=None),
            final_approach=SimpleNamespace(mode=None, angle=None),
            save=MagicMock(),
        )
        patch_obj = MagicMock()
        patch_obj.body.name = "Kerbin"
        tr = MagicMock()
        tr.available = True
        tr.always_update = False
        tr.descent_profile = dp
        tr.DescentProfileMode.angle_of_attack = "aoa_enum"
        tr.impact_patch.return_value = patch_obj
        ctx.conn.trajectories = tr

        # Frames: (alt_m, spd, mach, skin_k, pred_8km_lon_or_none)
        frames = [
            (68_000.0, 2150.0, 6.8, 500.0, -79.5),    # 0: >65 km -> nominal 25.0 deg
            (50_000.0, 1900.0, 5.8, 1200.0, -74.5),   # 1: overshooting east (+5 deg) -> rate-limited +1.5 -> 26.5 deg
            (40_000.0, 1650.0, 5.0, 1300.0, -74.5),   # 2: still overshooting east -> 28.0 deg
            (32_000.0, 1350.0, 4.1, 1780.0, -83.5),   # 3: undershooting west (-4) BUT skin 1780 > 1700 -> thermal clamps UP to 29.5 deg!
            (25_000.0, 420.0, 1.4, 700.0, -77.5),     # 4: overshooting (+2 deg -> 31.0) & M<1.8 & <900 K -> airbrakes ON!
            (20_000.0, 380.0, 1.2, 650.0, -81.5),     # 5: undershooting (-2 deg -> 29.5) -> airbrakes OFF!
            (18_000.0, 340.0, 1.1, 600.0, None),      # 6: Trajectories patch empty -> falls back to nominal 25.0 deg!
            (9_500.0, 250.0, 0.8, 400.0, None),       # 7: exit to KSC gate
        ]
        idx = {"i": 0}
        aoa_trace: list[float] = []
        brakes_trace: list[bool] = []
        always_update_in_loop: list[bool] = []

        orig_aoa = spaceplane._set_smart_ass_aoa

        def _rec_aoa(c, aoa, roll=0.0):
            aoa_trace.append(aoa)
            orig_aoa(c, aoa, roll)

        def _flight(_rf=None):
            alt_m, spd, mach, skin, pred_lon = frames[min(idx["i"], len(frames) - 1)]
            skin_part.skin_temperature = skin
            patch_obj.atmospheric_trajectory.return_value = (
                _traj_for_8km_lon(pred_lon) if pred_lon is not None else []
            )
            return SimpleNamespace(
                latitude=-0.05,
                longitude=-85.0,
                mean_altitude=alt_m,
                surface_altitude=alt_m,
                speed=spd,
                mach=mach,
                vertical_speed=-35.0,
                pitch=15.0,
                roll=0.0,
                heading=90.0,
            )

        ctx.vessel.flight.side_effect = _flight

        def _adv(_dt: float) -> None:
            always_update_in_loop.append(bool(tr.always_update))
            brakes_trace.append(bool(ctx.vessel.control.brakes))
            idx["i"] += 1

        with (
            patch("fsw.spaceplane._set_smart_ass_aoa", side_effect=_rec_aoa),
            patch("fsw.spaceplane.time.sleep", side_effect=_adv),
        ):
            res = spaceplane.land_spaceplane_at_ksc(ctx)

        self.assertIsInstance(res, Ok)
        dp.save.assert_called_once()
        # Trajectories profile stayed fixed at nominal (25, 25, 15, 15) and always_update stayed True in-loop, False after exit
        self.assertEqual(
            (dp.entry.angle, dp.high_altitude.angle, dp.low_altitude.angle, dp.final_approach.angle),
            (25.0, 25.0, 15.0, 15.0),
        )
        self.assertTrue(all(always_update_in_loop))
        self.assertFalse(tr.always_update)
        # AoA trajectory: 25.0 -> 26.5 -> 28.0 -> 29.5 (thermal clamp!) -> 31.0 -> 29.5 -> 25.0 (fallback)
        self.assertEqual(aoa_trace, [25.0, 26.5, 28.0, 29.5, 31.0, 29.5, 25.0])
        # Airbrakes deployed ONLY on frame 4 (overshooting east, M1.4 < 1.8, 700 K < 900 K) and retracted on frame 5 (undershoot)
        self.assertEqual(brakes_trace, [False, False, False, False, True, False, False])

    def test_forward_terrain_lookahead_clears_ridge_30km_ahead(self) -> None:
        # Place a 4,855 m western ridge at lon -80.0 deg; aircraft is at lon -82.0 deg (~20.9 km west of ridge)
        body = MagicMock()
        radius_m = 600_000.0
        queried_lons: list[float] = []

        def _surf_h(_lat: float, lon: float) -> float:
            queried_lons.append(lon)
            return 4855.0 if -80.4 <= lon <= -79.6 else 100.0

        body.surface_height.side_effect = _surf_h
        fl = SimpleNamespace(latitude=0.0, longitude=-82.0, mean_altitude=1800.0, surface_altitude=1700.0)

        # Target 50 km east -> scans all 8 distances (0..30 km) and sees 4,855 m ridge 20 km ahead
        peak_50 = aircraft._sample_terrain_ahead_m(body, fl, 90.0, 50_000.0, radius_m)
        self.assertAlmostEqual(peak_50, 4855.0)
        self.assertEqual(len(queried_lons), 8)

        # Target only 8 km east -> clamps look-ahead <= 8 km (0, 3, 6, 8 km), does NOT see ridge 20 km ahead
        queried_lons.clear()
        peak_8 = aircraft._sample_terrain_ahead_m(body, fl, 90.0, 8_000.0, radius_m)
        self.assertAlmostEqual(peak_8, 100.0)
        self.assertEqual(len(queried_lons), 4)

        # End-to-end cruise_to_coords default min_agl_m=600 climbs to >= 5,455 m before reaching the ridge
        ctx = _make_ctx()
        ctx.vessel.orbit.body.surface_height.side_effect = _surf_h
        ctx.vessel.situation.name = "flying"
        ctx.vessel.biome = "Highlands"
        ctx.mj.aircraft_autopilot.enabled = True
        samples = [
            SimpleNamespace(
                latitude=0.0, longitude=-82.0, mean_altitude=2000.0, surface_altitude=1900.0,
                speed=160.0, horizontal_speed=160.0, vertical_speed=10.0, heading=90.0, pitch=5.0, roll=0.0,
            ),
            SimpleNamespace(
                latitude=0.0, longitude=-76.0, mean_altitude=5500.0, surface_altitude=5400.0,
                speed=160.0, horizontal_speed=160.0, vertical_speed=0.0, heading=90.0, pitch=0.0, roll=0.0,
            ),
        ]
        st = {"i": 0}
        ctx.vessel.flight.side_effect = lambda _rf=None: samples[min(st["i"], len(samples) - 1)]

        def _adv(_dt: float) -> None:
            st["i"] += 1

        alt_cmds: list[float] = []
        orig_cfg = aircraft._configure_autopilot

        def _spy_cfg(c, **kw):
            alt_cmds.append(kw["alt_m"])
            orig_cfg(c, **kw)

        with (
            patch("fsw.aircraft._configure_autopilot", side_effect=_spy_cfg),
            patch("fsw.aircraft.time.sleep", side_effect=_adv),
            patch("fsw.aircraft.time.monotonic", side_effect=[10.0, 12.0, 14.0, 16.0]),
        ):
            res = aircraft.cruise_to_coords(ctx, 0.0, -76.0, alt_m=1800.0, arrival_km=2.0)

        self.assertIsInstance(res, Ok)
        self.assertAlmostEqual(alt_cmds[0], 5455.0, delta=1.0)

    def test_dynamic_tod_ridge_to_gate_descent_vs_pitch_and_dual_airbrakes(self) -> None:
        # 1. Pure formula checks
        tod_high = aircraft._compute_tod_km(8000.0, 1050.0, 12.0, 3.0)
        self.assertAlmostEqual(tod_high, (6950.0 / (1000.0 * math.tan(math.radians(11.0)))) + 3.0, places=2)
        self.assertGreater(tod_high, 38.0)
        tod_low = aircraft._compute_tod_km(1800.0, 1050.0, 12.0, 3.0)
        self.assertAlmostEqual(tod_low, 15.0)

        raw_prof, cmd_flat = aircraft._glide_profile_alt_m(1050.0, 23_000.0, 3_000.0, 100.0, 600.0)
        self.assertAlmostEqual(raw_prof, 1050.0 + 18_500.0 * math.tan(math.radians(11.0)), places=1)
        self.assertAlmostEqual(cmd_flat, raw_prof, places=1)
        _, cmd_ridge = aircraft._glide_profile_alt_m(1050.0, 23_000.0, 3_000.0, 4855.0, 600.0)
        self.assertAlmostEqual(cmd_ridge, 5455.0, places=1)

        req_vs, vs_tgt = aircraft._required_descent_vs_ms(8000.0, 1050.0, 36_000.0, 200.0)
        self.assertAlmostEqual(req_vs, 6950.0 / 180.0, places=2)
        self.assertEqual(vs_tgt, 40.0)  # clamped at 40 m/s
        _, vs_min = aircraft._required_descent_vs_ms(1300.0, 1050.0, 20_000.0, 120.0)
        self.assertEqual(vs_min, 12.0)  # clamped at 12 m/s

        # 2. End-to-end align_approach_gate starting over 8 km ridge (lon -79.5, ~36.6 km < ToD 38.8 km):
        #    skips Leg 1a straight into Leg 1b, scales VS & pitch_down_limit=20 when above glide,
        #    deploys airbrakes on BOTH altitude excess (> profile + 200 m) AND speed excess (> target + 15 m/s)
        ctx = _make_ctx()
        ctx.vessel.situation.name = "flying"
        ctx.vessel.orbit.body.surface_height.return_value = 100.0
        ab = SimpleNamespace(part=SimpleNamespace(name="airbrake1"), deployed=False)
        ctx.vessel.parts.control_surfaces = [ab]
        ap = SimpleNamespace(
            enabled=True, heading_target=90.0, heading_hold_enabled=True,
            speed_target=110.0, speed_hold_enabled=True, vert_speed_target=12.0,
            altitude_target=1050.0, altitude_hold_enabled=True, vert_speed_hold_enabled=True,
            roll_target=0.0, roll_hold_enabled=True, pitch_up_limit=15.0, pitch_down_limit=10.0,
            roll_limit=25.0, bank_angle=25.0,
        )
        ctx.mj.aircraft_autopilot = ap
        gate = aircraft.RUNWAY_GATES["ksc_09"]

        # Frames: (lon, alt_m, spd_ms)
        # 0: -79.5 deg (36.6 km), 8000 m, 115 m/s -> above 11 deg glide (~7580 m + 200) even though spd <= 125 -> deploys airbrakes + pdown=20!
        # 1: -77.5 deg (15.7 km), 3500 m (on glide ~3520 m), 135 m/s (> 110 + 15) -> stays/deploys airbrakes on speed excess!
        # 2: -76.5 deg (5.2 km), 1200 m (on 1.5 km led glide ~1193 m), 115 m/s -> retracts airbrakes, pitch_down drops back from 20!
        # 3: -76.0 deg (at gate), 1050 m, 110 m/s -> Leg 1b exits, Leg 2 aligns immediately on pass 1!
        frames = [
            (-79.5, 8000.0, 115.0),
            (-77.5, 3500.0, 135.0),
            (-76.5, 1200.0, 115.0),
            (gate.lon_deg, 1050.0, 110.0),
        ]
        fi = {"i": 0}
        ab_states: list[bool] = []
        pdown_states: list[float] = []
        vs_states: list[float] = []

        def _flight(_rf=None):
            lon, alt, spd = frames[min(fi["i"], len(frames) - 1)]
            return SimpleNamespace(
                latitude=gate.lat_deg, longitude=lon, mean_altitude=alt, surface_altitude=alt - 100.0,
                speed=spd, horizontal_speed=spd, vertical_speed=-20.0 if alt > 1100 else 0.0,
                heading=90.0, pitch=-8.0 if alt > 1100 else 0.0, roll=0.0, dynamic_pressure=3000.0,
            )

        ctx.vessel.flight.side_effect = _flight

        def _sleep(dt: float) -> None:
            if abs(dt - 0.15) < 1e-6:
                ab_states.append(bool(ab.deployed))
                pdown_states.append(float(ap.pitch_down_limit))
                vs_states.append(float(ap.vert_speed_target))
                fi["i"] += 1

        with (
            patch("fsw.aircraft.time.sleep", side_effect=_sleep),
            patch("fsw.aircraft.time.monotonic", side_effect=[float(t * 2) for t in range(1, 40)]),
        ):
            res = aircraft.align_approach_gate(ctx, "ksc_09", roll_limit=35.0)

        self.assertIsInstance(res, Ok)
        # Frame 0 (altitude excess alone -> airbrakes ON, pitch_down=20, high VS); Frame 1 (speed excess -> airbrakes ON); Frame 2 (settled -> OFF)
        self.assertEqual(ab_states[:3], [True, True, False])
        self.assertEqual(pdown_states[0], 20.0)
        self.assertGreater(vs_states[0], 20.0)
        self.assertFalse(ab.deployed)

    def test_takeoff_runway_releases_wheel_and_parking_brakes(self) -> None:
        # 1. Direct helper tests: engaged ParkingBrakeModule triggers Disengage; disengaged stays untouched
        ev_disengage = MagicMock(name="ToggleParkingBrake", gui_name="Disengage parking brake", active=True)
        ev_disengage.name = "ToggleParkingBrake"
        ev_engage = MagicMock(name="ToggleParkingBrake", gui_name="Engage parking brake", active=True)
        ev_engage.name = "ToggleParkingBrake"
        ev_loc_on = MagicMock(gui_name="Freio", active=True)
        ev_loc_on.name = "ToggleParkingBrake"
        ev_loc_off = MagicMock(gui_name="Freio", active=True)
        ev_loc_off.name = "ToggleParkingBrake"

        p_engaged = SimpleNamespace(
            title="Mk4 Cockpit",
            modules=[SimpleNamespace(name="ParkingBrakeModule", event_list=[ev_disengage], field_list=[])],
        )
        p_disengaged = SimpleNamespace(
            title="Mk4 Drone Core",
            modules=[SimpleNamespace(name="ParkingBrakeModule", event_list=[ev_engage], field_list=[])],
        )
        p_loc_on = SimpleNamespace(
            title="Localized Pod On",
            modules=[
                SimpleNamespace(
                    name="ParkingBrakeModule",
                    event_list=[ev_loc_on],
                    field_list=[SimpleNamespace(name="onParkingBrake", value="True", bool_value=True)],
                )
            ],
        )
        p_loc_off = SimpleNamespace(
            title="Localized Pod Off",
            modules=[
                SimpleNamespace(
                    name="ParkingBrakeModule",
                    event_list=[ev_loc_off],
                    field_list=[SimpleNamespace(name="onParkingBrake", value="False", bool_value=False)],
                )
            ],
        )
        v_mock = SimpleNamespace(
            control=SimpleNamespace(brakes=True),
            parts=SimpleNamespace(all=[p_engaged, p_disengaged, p_loc_on, p_loc_off]),
        )
        released = aircraft._release_runway_brakes(v_mock)
        self.assertFalse(v_mock.control.brakes)
        self.assertEqual(released, 2)
        ev_disengage.trigger.assert_called_once()
        ev_engage.trigger.assert_not_called()
        ev_loc_on.trigger.assert_called_once()
        ev_loc_off.trigger.assert_not_called()

        # 2. takeoff_runway releases brakes & active ParkingBrakeModule right at takeoff roll start
        ev_disengage.trigger.reset_mock()
        ctx = _make_ctx()
        ctx.vessel.situation.name = "landed"
        ctx.vessel.control.brakes = True
        ctx.vessel.control.gear = True
        ctx.vessel.parts.all = [p_engaged, p_disengaged]
        ctx.mj.aircraft_autopilot = SimpleNamespace(enabled=False)

        frames = [
            ("landed", 2.0, 72.0, 0.0),
            ("landed", 2.0, 72.0, 95.0),
            ("flying", 180.0, 250.0, 130.0),
        ]
        fi = {"i": 0}

        def _flight(_rf=None):
            sit, agl, alt, hspd = frames[min(fi["i"], len(frames) - 1)]
            ctx.vessel.situation.name = sit
            return SimpleNamespace(
                latitude=-0.05, longitude=-74.5, mean_altitude=alt, surface_altitude=agl,
                speed=hspd, horizontal_speed=hspd, vertical_speed=15.0, heading=90.0,
                pitch=2.0, roll=0.0, dynamic_pressure=2000.0,
            )

        ctx.vessel.flight.side_effect = _flight

        def _sleep(dt: float) -> None:
            if abs(dt - 0.15) < 1e-6:
                fi["i"] += 1

        with (
            patch("fsw.aircraft.play_jingle", return_value=None),
            patch("fsw.aircraft.time.sleep", side_effect=_sleep),
        ):
            res = aircraft.takeoff_runway(
                ctx,
                heading_deg=90.0,
                rotate_speed_ms=92.0,
                ground_roll_smart_ass=True,
                handoff_to_autopilot=False,
            )

        self.assertIsInstance(res, Ok)
        self.assertFalse(ctx.vessel.control.brakes)
        ev_disengage.trigger.assert_called_once()
        ev_engage.trigger.assert_not_called()

    @patch("fsw.spaceplane.autoland_runway", return_value=Ok(detail="Stopped on KSC Runway 09"))
    @patch("fsw.spaceplane.align_approach_gate", return_value=Ok(detail="Gate ksc_09"))
    def test_reentry_sub15km_traj_airbrakes_speed_floor_aoa_taper_and_early_handoff(
        self,
        _mock_gate: MagicMock,
        mock_autoland: MagicMock,
    ) -> None:
        ctx = _make_ctx()
        ctx.vessel.crew_count = 1
        ab = SimpleNamespace(part=SimpleNamespace(name="airbrake1"), deployed=True)
        skin_part = SimpleNamespace(skin_temperature=500.0)
        ctx.vessel.parts.all = [skin_part]
        ctx.vessel.parts.control_surfaces = [ab]
        ctx.vessel.situation.name = "flying"
        ctx.vessel.orbit.periapsis_altitude = 34_000.0

        r0 = 600_000.0
        body = ctx.vessel.orbit.body
        body.longitude_at_position.side_effect = lambda pos, _rf: math.degrees(math.atan2(pos[2], pos[0]))
        body.latitude_at_position.side_effect = lambda pos, _rf: math.degrees(
            math.asin(max(-1.0, min(1.0, pos[1] / math.sqrt(pos[0] ** 2 + pos[1] ** 2 + pos[2] ** 2))))
        )
        body.surface_position.side_effect = lambda lat, lon, _rf: (lon, lat, 0.0)

        def _traj_for_8km_lon(cross_lon: float) -> list[tuple[float, float, float, float]]:
            pts = []
            for ut, alt_m, lon in ((100.0, 12_000.0, cross_lon - 2.0), (200.0, 4_000.0, cross_lon + 2.0)):
                r = r0 + alt_m
                lat_r, lon_r = math.radians(-0.05), math.radians(lon)
                pts.append((ut, r * math.cos(lat_r) * math.cos(lon_r), r * math.sin(lat_r), r * math.cos(lat_r) * math.sin(lon_r)))
            return pts

        dp = SimpleNamespace(
            entry=SimpleNamespace(mode=None, angle=None),
            high_altitude=SimpleNamespace(mode=None, angle=None),
            low_altitude=SimpleNamespace(mode=None, angle=None),
            final_approach=SimpleNamespace(mode=None, angle=None),
            save=MagicMock(),
        )
        patch_obj = MagicMock()
        patch_obj.body.name = "Kerbin"
        tr = MagicMock()
        tr.available = True
        tr.always_update = False
        tr.descent_profile = dp
        tr.DescentProfileMode.angle_of_attack = "aoa_enum"
        tr.impact_patch.return_value = patch_obj
        ctx.conn.trajectories = tr

        # Frames: (alt_m, spd_ms, mach, pred_8km_lon) — all at lon=-78.0 (inside -8 deg brake zone!)
        # 0: 14.8 km, 310 m/s, M1.0, pred -81.5 (-2 deg west undershoot) -> pred_err_east stays active below 15 km -> brakes OFF!
        # 1: 14.6 km, 250 m/s, M0.8, pred -77.5 (+2 deg east overshoot) -> spd > 220 -> brakes ON, AoA tapered to 2.5 deg (<= 5.0)!
        # 2: 14.3 km, 210 m/s, M0.7, pred -77.5 (+2 deg east overshoot) -> spd <= 220 speed floor -> brakes OFF, AoA tapered to 0.0 deg!
        # 3: 13.8 km, 235 m/s, M0.75, pred -79.5 -> alt <= 14 km & spd <= 240 triggers early subsonic jet handoff (above jet_switch_alt_km=10)!
        frames = [
            (14_800.0, 310.0, 1.0, -81.5),
            (14_600.0, 250.0, 0.8, -77.5),
            (14_300.0, 210.0, 0.7, -77.5),
            (13_800.0, 235.0, 0.75, -79.5),
        ]
        idx = {"i": 0}
        aoa_trace: list[float] = []
        brakes_trace: list[bool] = []

        orig_aoa = spaceplane._set_smart_ass_aoa

        def _rec_aoa(c, aoa, roll=0.0):
            aoa_trace.append(aoa)
            orig_aoa(c, aoa, roll)

        def _flight(_rf=None):
            alt_m, spd, mach, pred_lon = frames[min(idx["i"], len(frames) - 1)]
            patch_obj.atmospheric_trajectory.return_value = _traj_for_8km_lon(pred_lon)
            return SimpleNamespace(
                latitude=-0.05, longitude=-78.0, mean_altitude=alt_m, surface_altitude=alt_m,
                speed=spd, mach=mach, vertical_speed=-15.0, pitch=5.0, roll=0.0, heading=90.0,
            )

        ctx.vessel.flight.side_effect = _flight

        def _adv(_dt: float) -> None:
            brakes_trace.append(bool(ctx.vessel.control.brakes))
            idx["i"] += 1

        with (
            patch("fsw.spaceplane._set_smart_ass_aoa", side_effect=_rec_aoa),
            patch("fsw.spaceplane.time.sleep", side_effect=_adv),
        ):
            res = spaceplane.land_spaceplane_at_ksc(ctx, glideslope_deg=4.5)

        self.assertIsInstance(res, Ok)
        self.assertEqual(brakes_trace, [False, True, False])
        self.assertEqual(aoa_trace, [15.0, 2.5, 0.0])
        self.assertFalse(ab.deployed)
        self.assertEqual(mock_autoland.call_args.kwargs["glideslope_deg"], 4.5)

    def test_gate_leg2_airbrake_thresholds_and_runway_proximity_guards(self) -> None:
        gate = aircraft.RUNWAY_GATES["ksc_09"]
        rwy_lat, rwy_lon = aircraft._great_circle_destination(gate.lat_deg, gate.lon_deg, gate.heading_deg, 12_000.0, 600_000.0)

        # 1. Leg 2 airbrake thresholds: high alt at target_gate_speed (+0 m/s) does NOT deploy; +6 m/s deploys; < -2 m/s retracts;
        #    and closing inside 8 km triggers runway-proximity guard even while still high.
        ctx = _make_ctx()
        ctx.vessel.situation.name = "flying"
        ctx.mj.aircraft_autopilot.enabled = True
        ab = SimpleNamespace(part=SimpleNamespace(name="airbrake1"), deployed=False)
        ctx.vessel.parts.control_surfaces = [ab]
        # Build positions at 12 km, 11 km, 10 km, 7.5 km west of runway
        pos_12 = aircraft._great_circle_destination(rwy_lat, rwy_lon, 270.0, 12_000.0, 600_000.0)
        pos_11 = aircraft._great_circle_destination(rwy_lat, rwy_lon, 270.0, 11_000.0, 600_000.0)
        pos_10 = aircraft._great_circle_destination(rwy_lat, rwy_lon, 270.0, 10_000.0, 600_000.0)
        pos_75 = aircraft._great_circle_destination(rwy_lat, rwy_lon, 270.0, 7_500.0, 600_000.0)

        # target_gate_speed = 110 m/s; gate.alt_m = 1050 m (all frames at 1500 m > gate+200)
        # 0 (init + tick 0): 12 km, 110 m/s (< +5) -> airbrakes stay OFF!
        # 1: 11 km, 116 m/s (>= +5) -> airbrakes DEPLOY!
        # 2: 10 km, 107 m/s (< -2) -> airbrakes RETRACT!
        # 3: 7.5 km (<= 8 km), 110 m/s -> runway-proximity guard exits cleanly to autoland!
        frames = [
            (*pos_12, 1500.0, 110.0),
            (*pos_11, 1500.0, 116.0),
            (*pos_10, 1500.0, 107.0),
            (*pos_75, 1500.0, 110.0),
        ]
        st = {"i": 0}
        ab_trace: list[bool] = []

        def _flight(_rf=None):
            lat, lon, alt, spd = frames[min(st["i"], len(frames) - 1)]
            return SimpleNamespace(
                latitude=lat, longitude=lon, mean_altitude=alt, surface_altitude=alt - 70.0,
                speed=spd, horizontal_speed=spd, vertical_speed=-10.0, heading=90.0, pitch=-4.0, roll=0.0,
                dynamic_pressure=3000.0,
            )

        ctx.vessel.flight.side_effect = _flight

        def _sleep(dt: float) -> None:
            if abs(dt - 0.15) < 1e-6:
                ab_trace.append(bool(ab.deployed))
                st["i"] += 1

        with (
            patch("fsw.aircraft.cruise_to_coords", return_value=Ok(detail="mock")),
            patch("fsw.aircraft.time.sleep", side_effect=_sleep),
        ):
            res = aircraft.align_approach_gate(ctx, "ksc_09", gate_speed_ms=110.0)

        self.assertIsInstance(res, Ok)
        self.assertIn("proximity handoff", res.detail)
        self.assertEqual(ab_trace, [False, True, False])
        self.assertFalse(ab.deployed)

        # 2. Receding guard: closes from 12 km -> 9.5 km then recedes to 9.8 km -> exits cleanly without overflying
        ctx2 = _make_ctx()
        ctx2.vessel.situation.name = "flying"
        ctx2.mj.aircraft_autopilot.enabled = True
        ctx2.vessel.parts.control_surfaces = []
        pos_95 = aircraft._great_circle_destination(rwy_lat, rwy_lon, 270.0, 9_500.0, 600_000.0)
        pos_98 = aircraft._great_circle_destination(rwy_lat, rwy_lon, 270.0, 9_800.0, 600_000.0)
        frames2 = [
            (*pos_12, 1500.0, 110.0),
            (*pos_95, 1500.0, 110.0),
            (*pos_98, 1500.0, 110.0),
        ]
        st2 = {"i": 0}
        ctx2.vessel.flight.side_effect = lambda _rf=None: SimpleNamespace(
            latitude=frames2[min(st2["i"], len(frames2) - 1)][0],
            longitude=frames2[min(st2["i"], len(frames2) - 1)][1],
            mean_altitude=1500.0, surface_altitude=1430.0,
            speed=110.0, horizontal_speed=110.0, vertical_speed=-5.0, heading=90.0, pitch=-2.0, roll=0.0,
            dynamic_pressure=3000.0,
        )

        def _sleep2(dt: float) -> None:
            if abs(dt - 0.15) < 1e-6:
                st2["i"] += 1

        with (
            patch("fsw.aircraft.cruise_to_coords", return_value=Ok(detail="mock")),
            patch("fsw.aircraft.time.sleep", side_effect=_sleep2),
        ):
            res2 = aircraft.align_approach_gate(ctx2, "ksc_09", gate_speed_ms=110.0)

        self.assertIsInstance(res2, Ok)
        self.assertIn("proximity handoff", res2.detail)


if __name__ == "__main__":
    unittest.main()
