"""Offline unit tests for SSTO, spaceplane return, atmospheric AGL floor, and runway upgrades."""

from __future__ import annotations

import math
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import MagicMock, patch

from fsw import aircraft, geo, reentry, spaceplane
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
    ctx.vessel.control.sas = False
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
        )
        tr = MagicMock()
        tr.available = True
        tr.descent_profile = dp
        tr.DescentProfileMode.angle_of_attack = "aoa_enum"
        tr.impact_position.return_value = (-73.8, -0.05, 0.0)
        patch_obj = MagicMock()
        patch_obj.body.name = "Kerbin"
        patch_obj.end_ut = 51_500.0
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
            (30.0, 25.0, 15.0, 5.0),
        )
        for node in (dp.entry, dp.high_altitude, dp.low_altitude, dp.final_approach):
            self.assertEqual(node.mode, "aoa_enum")
        # Default sm_sep_bias_deg for spaceplane is 0.0 -> aims directly at target_lon (-73.8)
        body.surface_position.assert_called_once_with(-0.05, -73.8, "srf")

        # Invalid profile returns Failed cleanly
        bad = reentry.deorbit_to_ksc(ctx, profile="glider", autowarp=False, wait_comms=False)
        self.assertIsInstance(bad, Failed)


class TestSpaceplaneHelpersAndFlights(unittest.TestCase):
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

        # Frames: (alt_m, spd_ms, mach, skin_k, lon_deg)
        # 0: initial 80 km -> triggers warp_to_altitude(72.0)
        # 1: 65 km, 2100 m/s -> AoA 30 deg, Smart A.S.S. active, airbrakes off
        # 2: 50 km, 1950 m/s, M6.0, 1400 K -> uncrewed blackout SAS handoff (stability_assist), brakes off
        # 3: 24 km, 1100 m/s, M3.5, 950 K -> blackout cleared -> Smart A.S.S. AoA 15 deg, brakes still off (M>=1.8 & skin>=900)
        # 4: 13 km, 420 m/s, M1.4, 700 K -> AoA 5 deg, airbrakes DEPLOYED (M<1.8 & skin<900)
        # 5: 12 km, 410 m/s, M1.4, 950 K -> skin spike >= 900 K -> airbrakes RETRACTED
        # 6: 9 km, 260 m/s, M0.8, 400 K, lon=-80.0 -> AirBreathing switch + ksc_09 gate + autoland
        frames = [
            (80_000.0, 2200.0, 7.0, 400.0, -110.0),
            (65_000.0, 2100.0, 6.8, 500.0, -100.0),
            (50_000.0, 1950.0, 6.0, 1400.0, -92.0),
            (24_000.0, 1100.0, 3.5, 950.0, -86.0),
            (13_000.0, 420.0, 1.4, 700.0, -82.0),
            (12_000.0, 410.0, 1.4, 950.0, -81.0),
            (9_000.0, 260.0, 0.8, 400.0, -80.0),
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
            alt_m, spd, mach, skin, lon = frames[min(idx["i"], len(frames) - 1)]
            skin_part.skin_temperature = skin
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
            res = spaceplane.land_spaceplane_at_ksc(ctx)

        self.assertIsInstance(res, Ok)
        mock_warp_alt.assert_called_once_with(ctx, 72.0, falling=True, lead_s=10.0)
        # AoA stepped 30 -> 15 -> 5
        self.assertEqual(aoas_seen, [30.0, 15.0, 5.0])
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


if __name__ == "__main__":
    unittest.main()
