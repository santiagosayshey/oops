"""Unit tests for Sun BodySpec, solar dive / Ap return phasing, Sun-pointing hold, and staggered chute arming."""

from __future__ import annotations

import math
from types import SimpleNamespace
import unittest
from unittest.mock import MagicMock, patch

from fsw import bodies, maneuver, phases, reentry, reentry_guidance, specs
from fsw.craft import Craft
from fsw.mission import MissionAbort
from fsw.outcomes import Failed, Ok


def _make_ctx() -> MagicMock:
    ctx = MagicMock()
    ctx.autowarp = True
    ctx.dry_run = False
    ctx.status_line.return_value = "Alt 100km"
    ctx.diagnostic_line.return_value = "DIAG"
    ctx.vessel.name = "Helios Explorer"
    ctx.vessel.crew_count = 0
    ctx.vessel.control.nodes = []
    ctx.vessel.parts.parachutes = []
    ctx.vessel.parts.engines = []
    ctx.vessel.parts.antennas = []
    ctx.vessel.parts.solar_panels = []
    ctx.vessel.parts.docking_ports = []
    ctx.vessel.parts.control_surfaces = []
    ctx.vessel.parts.all = []
    ctx.vessel.parts.with_name.return_value = []
    ctx.sc.ut = 10_000.0
    ctx.sc.rails_warp_factor = 0
    ctx.sc.physics_warp_factor = 0
    ctx.sc.maximum_rails_warp_factor = 7
    ctx.sc.ParachuteState.semi_deployed = "semi_deployed"
    ctx.sc.ParachuteState.deployed = "deployed"
    ctx.sc.ParachuteState.stowed = "stowed"
    ctx.sc.ParachuteState.armed = "armed"
    ctx.sc.ParachuteState.cut = "cut"
    ctx.conn.trajectories = None
    return ctx


class TestSunBodySpec(unittest.TestCase):
    def test_sun_spec_constants_and_case_insensitive_lookup(self) -> None:
        sun = bodies.body_spec("Sun")
        self.assertIsNotNone(sun)
        assert sun is not None
        self.assertIs(sun, bodies.body_spec("sun"))
        self.assertEqual(sun.name, "Sun")
        self.assertIsNone(sun.parent)
        self.assertFalse(sun.landable)
        self.assertFalse(sun.has_atmosphere)
        self.assertEqual(sun.atmo_depth_km, 0.0)
        self.assertIsNone(sun.entry_warp_km)
        self.assertAlmostEqual(sun.radius_m, 261_600_000.0, places=1)
        self.assertAlmostEqual(sun.gravitational_parameter, 1.1723328e18, delta=1e12)
        self.assertAlmostEqual(sun.surface_gravity, 17.1306, places=2)
        self.assertGreater(sun.safe_warp_km, 1_000_000.0)
        self.assertEqual(sun.default_orbit_km, 1_000_000.0)

        kerbin = bodies.body_spec("Kerbin")
        assert kerbin is not None
        self.assertAlmostEqual(kerbin.gravitational_parameter, 3.5316e12, delta=1e7)


class TestSolarDiveAndReturnMath(unittest.TestCase):
    def test_lko_retrograde_solar_dive_90000_km_numbers_and_asymptote_geometry(self) -> None:
        # 100 km circular equatorial Kerbin orbit in KSP left-handed inertial frame (+X=0E, +Y=North, +Z=90E).
        r_lko = 600_000.0 + 100_000.0
        mu_k = 3.5316e12
        v_circ = math.sqrt(mu_k / r_lko)
        r_now = (r_lko, 0.0, 0.0)
        v_now = (0.0, 0.0, v_circ)  # prograde equatorial (+Z)
        # Kerbin moving along +Z (prograde), so Kerbin retrograde is -Z = (0, 0, -9284.5).
        kerbin_retro = (0.0, 0.0, -9284.5)

        plan = maneuver.plan_solar_dive_ejection(
            r_now,
            v_now,
            ut_now=1_000.0,
            kerbin_retro_vec=kerbin_retro,
            target_sun_pe_km=90_000.0,
        )

        # Textbook stock KSP values: ~5,624 m/s dive burn, ~7,200 m/s v_inf, ~95.1 deg departure angle, ~156.5 d dive period.
        self.assertAlmostEqual(plan.prograde_dv_ms, 5_623.5, delta=3.0)
        self.assertAlmostEqual(plan.total_dv_ms, 5_623.5, delta=3.0)
        self.assertAlmostEqual(plan.normal_dv_ms, 0.0, places=6)
        self.assertAlmostEqual(plan.v_inf_ms, 7_200.1, delta=5.0)
        self.assertAlmostEqual(plan.departure_angle_deg, 95.09, delta=0.2)
        self.assertAlmostEqual(plan.dive_period_s / 21_600.0, 156.52, delta=0.2)
        self.assertGreaterEqual(plan.ut_burn, 1_000.0 + 120.0)

        # Verify outgoing hyperbolic asymptote aligns with kerbin_retro_vec to < 1e-6 rad.
        period_0 = 2.0 * math.pi * math.sqrt((r_lko ** 3) / mu_k)
        dtheta = ((plan.ut_burn - 1_000.0) / period_0) * 2.0 * math.pi
        u_r = (math.cos(dtheta), 0.0, math.sin(dtheta))
        u_v = (-math.sin(dtheta), 0.0, math.cos(dtheta))
        nu_inf = math.radians(plan.departure_angle_deg)
        asymptote = (
            math.cos(nu_inf) * u_r[0] + math.sin(nu_inf) * u_v[0],
            0.0,
            math.cos(nu_inf) * u_r[2] + math.sin(nu_inf) * u_v[2],
        )
        dot = asymptote[0] * 0.0 + asymptote[2] * (-1.0)
        self.assertAlmostEqual(dot, 1.0, places=6)

        # Finite-SOI option reduces required LKO ejection dV by ~5.3 m/s.
        plan_soi = maneuver.plan_solar_dive_ejection(
            r_now,
            v_now,
            ut_now=1_000.0,
            kerbin_retro_vec=kerbin_retro,
            target_sun_pe_km=90_000.0,
            kerbin_soi_m=84_159_286.0,
        )
        self.assertAlmostEqual(plan.prograde_dv_ms - plan_soi.prograde_dv_ms, 5.3, delta=0.5)

    def test_lko_solar_dive_inclined_orbit_computes_normal_component(self) -> None:
        r_lko = 700_000.0
        mu_k = 3.5316e12
        v_circ = math.sqrt(mu_k / r_lko)
        inc = math.radians(5.0)
        r_now = (r_lko, 0.0, 0.0)
        v_now = (0.0, v_circ * math.sin(inc), v_circ * math.cos(inc))
        kerbin_retro = (0.0, 0.0, -1.0)

        plan = maneuver.plan_solar_dive_ejection(
            r_now,
            v_now,
            ut_now=0.0,
            kerbin_retro_vec=kerbin_retro,
            target_sun_pe_km=90_000.0,
        )
        self.assertNotAlmostEqual(plan.normal_dv_ms, 0.0, places=1)
        self.assertAlmostEqual(plan.total_dv_ms, math.hypot(plan.prograde_dv_ms, plan.normal_dv_ms), places=6)
        self.assertGreater(plan.total_dv_ms, 5_620.0)

        # Regression 8(c): verify 3D inclined hyperbolic outgoing asymptote aligns with kerbin_retro to < 1e-6 rad.
        period_0 = 2.0 * math.pi * math.sqrt((r_lko ** 3) / mu_k)
        dtheta = (plan.ut_burn / period_0) * 2.0 * math.pi
        e1 = (1.0, 0.0, 0.0)
        e2 = (0.0, math.sin(inc), math.cos(inc))
        h_ksp = (0.0, math.cos(inc), -math.sin(inc))
        u_r = (math.cos(dtheta) * e1[0] + math.sin(dtheta) * e2[0], math.cos(dtheta) * e1[1] + math.sin(dtheta) * e2[1], math.cos(dtheta) * e1[2] + math.sin(dtheta) * e2[2])
        u_v = (-math.sin(dtheta) * e1[0] + math.cos(dtheta) * e2[0], -math.sin(dtheta) * e1[1] + math.cos(dtheta) * e2[1], -math.sin(dtheta) * e1[2] + math.cos(dtheta) * e2[2])
        v_post = (
            (v_circ + plan.prograde_dv_ms) * u_v[0] + plan.normal_dv_ms * h_ksp[0],
            (v_circ + plan.prograde_dv_ms) * u_v[1] + plan.normal_dv_ms * h_ksp[1],
            (v_circ + plan.prograde_dv_ms) * u_v[2] + plan.normal_dv_ms * h_ksp[2],
        )
        v_post_mag = math.sqrt(v_post[0] ** 2 + v_post[1] ** 2 + v_post[2] ** 2)
        self.assertAlmostEqual(v_post_mag, plan.ejection_speed_ms, places=4)
        u_v_post = (v_post[0] / v_post_mag, v_post[1] / v_post_mag, v_post[2] / v_post_mag)
        nu_inf = math.radians(plan.departure_angle_deg)
        asymptote = (
            math.cos(nu_inf) * u_r[0] + math.sin(nu_inf) * u_v_post[0],
            math.cos(nu_inf) * u_r[1] + math.sin(nu_inf) * u_v_post[1],
            math.cos(nu_inf) * u_r[2] + math.sin(nu_inf) * u_v_post[2],
        )
        dot = asymptote[0] * kerbin_retro[0] + asymptote[1] * kerbin_retro[1] + asymptote[2] * kerbin_retro[2]
        self.assertAlmostEqual(dot, 1.0, places=6)

    def test_solar_dive_rejects_invalid_inputs(self) -> None:
        with self.assertRaises(ValueError):
            maneuver.plan_solar_dive_ejection((700_000.0, 0.0, 0.0), (0.0, 0.0, 2246.0), 0.0, (0.0, 0.0, -1.0), 0.0)
        with self.assertRaises(ValueError):
            maneuver.plan_solar_dive_ejection((700_000.0, 0.0, 0.0), (0.0, 0.0, 5000.0), 0.0, (0.0, 0.0, -1.0), 90_000.0)

    def test_heliocentric_ap_kerbin_phasing_1yr_return_5364ms_and_3730ms_entry(self) -> None:
        mu_sun = 1.1723328e18
        r_sun = 261_600_000.0
        r_k = 13_599_840_256.0
        r_pe_dive = r_sun + 90_000_000.0
        a_dive = 0.5 * (r_k + r_pe_dive)
        v_ap_dive = math.sqrt(mu_sun * (2.0 / r_k - 1.0 / a_dive))
        t_kerbin = 2.0 * math.pi * math.sqrt((r_k ** 3) / mu_sun)
        t_dive = 2.0 * math.pi * math.sqrt((a_dive ** 3) / mu_sun)

        # Vessel departed Kerbin at lon 0 and returned to Ap at lon 0 after t_dive; Kerbin advanced by 2*pi*(t_dive/t_kerbin).
        kerbin_lon = 2.0 * math.pi * (t_dive / t_kerbin)
        # Verify compute_kerbin_phase_angle_rad in both KSP left-handed (+X, +Z) and right-handed (+X, +Y) frames.
        vessel_ap_ksp = (r_k, 0.0, 0.0)
        kerbin_pos_ksp = (r_k * math.cos(kerbin_lon), 0.0, r_k * math.sin(kerbin_lon))
        kerbin_vel_ksp = (-9284.5 * math.sin(kerbin_lon), 0.0, 9284.5 * math.cos(kerbin_lon))
        phase_rad = maneuver.compute_kerbin_phase_angle_rad(vessel_ap_ksp, kerbin_pos_ksp, kerbin_vel_ksp)
        expected_phase = (2.0 * math.pi - kerbin_lon) % (2.0 * math.pi)
        self.assertAlmostEqual(phase_rad, expected_phase, places=6)

        plan = maneuver.plan_solar_return_phasing(
            sun_r_ap_m=r_k,
            sun_v_ap_ms=v_ap_dive,
            phase_angle_rad=phase_rad,
            ut_ap=t_dive,
        )

        # Total mission time = 1 Kerbin year (~426.09 d), Ap phasing burn ~5,361-5,364 m/s, Kerbin entry ~3,731 m/s.
        self.assertEqual(plan.kerbin_orbits_waited, 0)
        self.assertAlmostEqual((t_dive + plan.return_period_s) / 21_600.0, 426.09, delta=0.1)
        self.assertAlmostEqual(plan.prograde_dv_ms, 5_362.0, delta=5.0)
        self.assertAlmostEqual(plan.kerbin_entry_speed_ms, 3_731.0, delta=5.0)
        # Return orbit Sun Pe sits at ~6.18 Gm — completely clear of inner solar heating.
        self.assertGreater(plan.return_sun_pe_km, 6_000_000.0)

    def test_heliocentric_ap_phasing_avoids_second_close_solar_pass_when_phase_too_short(self) -> None:
        mu_sun = 1.1723328e18
        r_k = 13_599_840_256.0
        # Only 60 deg forward phase -> k=0 would require a 71-day orbit with Sun Pe < 0 (into Sun!); must jump to k=1.
        plan = maneuver.plan_solar_return_phasing(
            sun_r_ap_m=r_k,
            sun_v_ap_ms=2_084.0,
            phase_angle_rad=math.radians(60.0),
            ut_ap=1_000_000.0,
            min_sun_pe_km=2_000_000.0,
        )
        self.assertEqual(plan.kerbin_orbits_waited, 1)
        self.assertGreaterEqual(plan.return_sun_pe_km, 2_000_000.0)
        self.assertGreater(plan.prograde_dv_ms, 0.0)


class TestSunHoldWarpGatingAndLiveLoops(unittest.TestCase):
    def test_select_sun_hold_step_drift_gating_and_pe_1x_drop(self) -> None:
        # Nominal 90,000 km solar dive angular momentum h = sqrt(mu_sun * p).
        mu_sun = 1.1723328e18
        r_pe = 261_600_000.0 + 90_000_000.0
        r_ap = 13_599_840_256.0
        e = (r_ap - r_pe) / (r_ap + r_pe)
        h = math.sqrt(mu_sun * r_pe * (1.0 + e))

        # 1. At periapsis (90,000 km alt): Sun angular rate reaches ~47.3 deg/hr -> MUST drop to 1x realtime_hold.
        d_pe = maneuver.select_sun_hold_step(
            r_m=r_pe,
            h_m2_s=h,
            sun_angle_err_deg=0.4,
            alt_km=90_000.0,
            v_radial_ms=0.0,
        )
        self.assertEqual(d_pe.mode, "realtime_hold")
        self.assertEqual(d_pe.warp_step_s, 0.0)
        self.assertAlmostEqual(d_pe.angular_rate_deg_hr, 47.3, delta=0.5)

        # 2. Far from Pe (2,000,000 km alt), aligned -> step_warp with inbound 0.8 safety margin.
        r_far = 261_600_000.0 + 2_000_000_000.0
        d_in = maneuver.select_sun_hold_step(
            r_m=r_far,
            h_m2_s=h,
            sun_angle_err_deg=0.5,
            alt_km=2_000_000.0,
            v_radial_ms=-15_000.0,
            max_drift_deg=5.0,
            align_tol_deg=2.0,
        )
        d_out = maneuver.select_sun_hold_step(
            r_m=r_far,
            h_m2_s=h,
            sun_angle_err_deg=0.5,
            alt_km=2_000_000.0,
            v_radial_ms=+15_000.0,
            max_drift_deg=5.0,
            align_tol_deg=2.0,
        )
        self.assertEqual(d_in.mode, "step_warp")
        self.assertEqual(d_out.mode, "step_warp")
        self.assertAlmostEqual(d_in.warp_step_s, 0.8 * d_out.warp_step_s, places=2)
        # Drift during step strictly <= drift budget (5.0 - 0.5 = 4.5 deg).
        est_drift_deg = (d_in.warp_step_s / 3600.0) * d_in.angular_rate_deg_hr
        self.assertLessEqual(est_drift_deg, 4.5 + 1e-6)

        # 3. Misaligned (> align_tol_deg) -> holds 1x align mode so Smart A.S.S. re-points before next warp.
        d_align = maneuver.select_sun_hold_step(
            r_m=r_far,
            h_m2_s=h,
            sun_angle_err_deg=4.2,
            alt_km=2_000_000.0,
            v_radial_ms=-15_000.0,
            align_tol_deg=2.0,
        )
        self.assertEqual(d_align.mode, "align")
        self.assertEqual(d_align.warp_step_s, 0.0)

        # 4. Boundary cap stops warp cleanly 30 s before crossing realtime_alt_km / trigger_alt_km.
        d_cap = maneuver.select_sun_hold_step(
            r_m=r_far,
            h_m2_s=h,
            sun_angle_err_deg=0.5,
            alt_km=2_000_000.0,
            v_radial_ms=-15_000.0,
            time_to_boundary_s=600.0,
        )
        self.assertEqual(d_cap.mode, "step_warp")
        self.assertAlmostEqual(d_cap.warp_step_s, 570.0, places=3)

    def test_hold_sun_attitude_step_warps_drops_1x_near_pe_triggers_callback_and_disarms(self) -> None:
        r_sun = 261_600_000.0
        mu_sun = 1.1723328e18
        r_pe = r_sun + 90_000_000.0
        r_ap = 13_599_840_256.0
        e = (r_ap - r_pe) / (r_ap + r_pe)
        h = math.sqrt(mu_sun * r_pe * (1.0 + e))

        # Sequence of ticks: (alt_km, v_radial, nose_err_deg)
        ticks = [
            (900_000.0, -20_000.0, 4.0),   # 0: inbound far, misaligned -> align at 1x
            (890_000.0, -20_000.0, 0.5),   # 1: inbound far, aligned -> step_warp!
            (150_000.0, -10_000.0, 0.4),   # 2: inbound near Pe -> realtime_hold (1x)
            (92_000.0, -2_000.0, 0.3),     # 3: below 98,000 km trigger -> fires callback once, 1x hold
            (90_000.0, 0.0, 0.2),          # 4: Pe (~47.3 deg/hr) -> 1x hold, callback NOT re-fired
            (500_000.0, +18_000.0, 0.6),   # 5: outbound far -> step_warp!
            (1_050_000.0, +15_000.0, 0.5), # 6: outbound >= exit_alt_km -> Ok!
        ]

        ctx = _make_ctx()
        sun = MagicMock()
        sun.name = "Sun"
        sun.equatorial_radius = r_sun
        sun.non_rotating_reference_frame = "sun_nr"
        ctx.sc.bodies = {"Sun": sun}
        ctx.vessel.orbit.body = sun
        ctx.vessel.orbit.periapsis = r_pe
        ctx.vessel.orbit.apoapsis = r_ap
        ctx.vessel.orbit.eccentricity = e
        ctx.vessel.orbit.true_anomaly_at_radius = None
        ctx.mj.SmartASSInterfaceMode.advanced = "advanced_iface"
        ctx.mj.SmartASSAutopilotMode.advanced = "advanced_mode"
        ctx.mj.SmartASSAutopilotMode.off = "off"
        ctx.mj.AttitudeReference.surface_north = "surface_north"
        ctx.mj.Direction.down = "down"

        idx = {"i": 0}
        warps: list[float] = []
        triggers: list[int] = []

        def _pos(_rf):
            alt_km, _, _ = ticks[min(idx["i"], len(ticks) - 1)]
            return (r_sun + alt_km * 1000.0, 0.0, 0.0)

        def _vel(_rf):
            alt_km, vr, _ = ticks[min(idx["i"], len(ticks) - 1)]
            r = r_sun + alt_km * 1000.0
            vt = h / r
            return (vr, 0.0, vt)

        def _dir(_rf):
            _, _, err_deg = ticks[min(idx["i"], len(ticks) - 1)]
            rad = math.radians(err_deg)
            return (-math.cos(rad), math.sin(rad), 0.0)

        ctx.vessel.position.side_effect = _pos
        ctx.vessel.velocity.side_effect = _vel
        ctx.vessel.direction.side_effect = _dir

        def _warp_to(_ctx, target_ut, lead_s=0.0, label=""):
            warps.append(target_ut - ctx.sc.ut)
            ctx.sc.ut = target_ut
            idx["i"] += 1

        def _sleep(_dt):
            idx["i"] += 1

        with (
            patch("fsw.maneuver.warp.warp_to", side_effect=_warp_to),
            patch("fsw.maneuver.warp.stop"),
            patch("fsw.maneuver.time.sleep", side_effect=_sleep),
            patch("fsw.maneuver.record_sample"),
            patch("fsw.maneuver.record_event"),
        ):
            res = maneuver.hold_sun_attitude(
                ctx,
                exit_alt_km=1_000_000.0,
                trigger_alt_km=98_000.0,
                on_below_alt=lambda: triggers.append(idx["i"]),
                nose_at_sun=True,
                max_drift_deg=5.0,
                align_tol_deg=2.0,
                realtime_rate_deg_hr=25.0,
                realtime_alt_km=180_000.0,
            )

        self.assertIsInstance(res, Ok)
        self.assertEqual(triggers, [3])
        self.assertEqual(len(warps), 2)
        self.assertTrue(all(dt > 30.0 for dt in warps))
        # Verify SmartASS used advanced + surface_north + down in Sun SOI, force_roll=False, then disarmed to off.
        self.assertEqual(ctx.mj.smart_ass.advanced_reference, "surface_north")
        self.assertEqual(ctx.mj.smart_ass.advanced_direction, "down")
        self.assertFalse(ctx.mj.smart_ass.force_roll)
        self.assertEqual(ctx.mj.smart_ass.autopilot_mode, "off")

    def test_hold_sun_attitude_13gm_positive_vradial_does_not_exit_early_and_handles_soi_and_blackout(self) -> None:
        # Regression 8(b) + Risk 5: starting at 13.3 Gm with v_radial > 0 (finite-burn Kerbin SOI exit)
        # MUST NOT set passed_pe=True or exit early; SOI transition re-engages SmartASS; blackout holds 1x.
        r_sun = 261_600_000.0
        mu_sun = 1.1723328e18
        r_pe = r_sun + 90_000_000.0
        r_ap = 13_599_840_256.0
        e = (r_ap - r_pe) / (r_ap + r_pe)
        h = math.sqrt(mu_sun * r_pe * (1.0 + e))

        # (body_name, alt_km, v_radial, has_link)
        ticks = [
            ("Kerbin", 13_300_000.0, +40.0, True),   # 0: just leaving Kerbin SOI with v_radial > 0! Must NOT exit!
            ("Sun", 13_200_000.0, +15.0, False),     # 1: entered Sun SOI + blackout -> re-engages SmartASS, NO warp!
            ("Sun", 12_900_000.0, -500.0, True),     # 2: link restored, inbound -> step_warp!
            ("Sun", 95_000.0, -1_000.0, True),       # 3: below trigger -> triggers callback once, 1x hold
            ("Sun", 90_000.0, +500.0, True),         # 4: past Pe (min_alt < exit_alt) -> passed_pe=True
            ("Sun", 1_100_000.0, +12_000.0, True),   # 5: outbound >= exit_alt_km -> Ok!
        ]

        ctx = _make_ctx()
        sun = MagicMock(name="Sun")
        sun.name = "Sun"
        sun.equatorial_radius = r_sun
        sun.non_rotating_reference_frame = "sun_nr"
        kerbin = MagicMock(name="Kerbin")
        kerbin.name = "Kerbin"
        ctx.sc.bodies = {"Sun": sun, "Kerbin": kerbin}
        ctx.mj.SmartASSInterfaceMode.target = "target_iface"
        ctx.mj.SmartASSInterfaceMode.advanced = "advanced_iface"
        ctx.mj.SmartASSAutopilotMode.target_plus = "target_plus"
        ctx.mj.SmartASSAutopilotMode.advanced = "advanced_mode"
        ctx.mj.SmartASSAutopilotMode.off = "off"
        ctx.mj.AttitudeReference.surface_north = "surface_north"
        ctx.mj.Direction.down = "down"

        idx = {"i": 0}
        warps: list[int] = []
        triggers: list[int] = []

        class _Orb:
            @property
            def body(self):
                bname = ticks[min(idx["i"], len(ticks) - 1)][0]
                return sun if bname == "Sun" else kerbin

            periapsis = r_pe
            apoapsis = r_ap
            eccentricity = e
            true_anomaly_at_radius = None

        class _Comms:
            @property
            def can_communicate(self) -> bool:
                return ticks[min(idx["i"], len(ticks) - 1)][3]

        ctx.vessel.orbit = _Orb()
        ctx.vessel.comms = _Comms()
        ctx.vessel.control.state = SimpleNamespace(name="full")

        ctx.vessel.position.side_effect = lambda _rf: (
            r_sun + ticks[min(idx["i"], len(ticks) - 1)][1] * 1000.0,
            0.0,
            0.0,
        )
        ctx.vessel.velocity.side_effect = lambda _rf: (
            ticks[min(idx["i"], len(ticks) - 1)][2],
            0.0,
            h / (r_sun + ticks[min(idx["i"], len(ticks) - 1)][1] * 1000.0),
        )
        ctx.vessel.direction.side_effect = lambda _rf: (-1.0, 0.0, 0.0)

        def _warp_to(_ctx, target_ut, lead_s=0.0, label=""):
            warps.append(idx["i"])
            ctx.sc.ut = target_ut
            idx["i"] += 1

        def _sleep(_dt):
            idx["i"] += 1

        with (
            patch("fsw.maneuver.warp.warp_to", side_effect=_warp_to),
            patch("fsw.maneuver.warp.stop"),
            patch("fsw.maneuver.time.sleep", side_effect=_sleep),
            patch("fsw.maneuver.record_sample"),
            patch("fsw.maneuver.record_event"),
        ):
            res = maneuver.hold_sun_attitude(
                ctx,
                exit_alt_km=1_000_000.0,
                trigger_alt_km=98_000.0,
                on_below_alt=lambda: triggers.append(idx["i"]),
            )

        self.assertIsInstance(res, Ok)
        # Did NOT exit early on tick 0 or 1; flew through trigger on tick 3 and exited on tick 5.
        self.assertEqual(triggers, [3])
        self.assertEqual(idx["i"], 5)
        # Tick 1 (blackout) did NOT warp; tick 0 and tick 2 warped cleanly.
        self.assertNotIn(1, warps)
        self.assertIn(2, warps)
        # Re-engaged advanced Sun nadir after Kerbin -> Sun SOI transition.
        self.assertEqual(ctx.mj.smart_ass.advanced_reference, "surface_north")
        self.assertEqual(ctx.mj.smart_ass.advanced_direction, "down")
        self.assertFalse(ctx.mj.smart_ass.force_roll)

    def test_solar_dive_and_return_phasing_wrappers_execute_via_mechjeb(self) -> None:
        # 1. solar_dive() creates analytic node and calls execute_next_node (with Mun avoidance + Sun Pe trim).
        ctx = _make_ctx()
        r_lko = 700_000.0
        mu_k = 3.5316e12
        v_circ = math.sqrt(mu_k / r_lko)
        sun = MagicMock()
        sun.name = "Sun"
        sun.equatorial_radius = 261_600_000.0
        sun.gravitational_parameter = 1.1723328e18
        sun.non_rotating_reference_frame = "sun_nr"
        sun.velocity.return_value = (0.0, 0.0, -9284.5)
        kerbin = MagicMock()
        kerbin.name = "Kerbin"
        kerbin.gravitational_parameter = mu_k
        kerbin.sphere_of_influence = None
        kerbin.non_rotating_reference_frame = "kerbin_nr"
        kerbin.orbit.radius = 13_599_840_256.0
        kerbin.orbit.semi_major_axis = 13_599_840_256.0
        kerbin.orbit.velocity_at.return_value = (0.0, 0.0, 9284.5)
        ctx.sc.bodies = {"Sun": sun, "Kerbin": kerbin}
        ctx.sc.transform_direction.side_effect = lambda vec, _a, _b: vec
        ctx.vessel.orbit.body = kerbin
        ctx.vessel.orbit.eccentricity = 0.0
        ctx.vessel.orbit.period = 2.0 * math.pi * math.sqrt((r_lko ** 3) / mu_k)
        ctx.vessel.orbit.position_at.return_value = (r_lko, 0.0, 0.0)
        ctx.vessel.orbit.velocity_at.return_value = (0.0, 0.0, v_circ)

        created_nodes: list[SimpleNamespace] = []

        def _add_node(ut, prograde=0.0, normal=0.0, radial=0.0):
            # Simulate KSP finite-SOI Pe offset (+5,000 km at nominal prograde; -378 km per +1 m/s prograde)
            # to verify Risk 6 analytic first-iteration Pe-trim slope converges cleanly.
            base_dv = prograde
            nxt_orb = MagicMock()
            nxt_orb.body = sun

            class _Node:
                def __init__(self) -> None:
                    self.ut = ut
                    self.prograde = prograde
                    self.normal = normal
                    self.radial = radial
                    self.orbit = SimpleNamespace(next_orbit=nxt_orb)

                @property
                def delta_v(self) -> float:
                    return math.hypot(self.prograde, self.normal)

            n = _Node()
            type(nxt_orb).periapsis_altitude = property(
                lambda _self, _n=n, _base=base_dv: (95_000.0 - 378.0 * (_n.prograde - _base)) * 1000.0
            )
            created_nodes.append(n)
            ctx.vessel.control.nodes = [n]
            return n

        ctx.vessel.control.add_node.side_effect = _add_node

        with (
            patch("fsw.maneuver.execute_next_node", return_value=Ok("burned")) as m_exec,
            patch("fsw.maneuver.time.sleep"),
        ):
            res = maneuver.solar_dive(ctx, target_sun_pe_km=90_000.0, max_dv_ms=6000.0)

        self.assertIsInstance(res, Ok)
        self.assertEqual(len(created_nodes), 1)
        # Analytic ~-378 km/(m/s) slope converged the +5,000 km Pe error in ~13.2 m/s (+prograde).
        self.assertAlmostEqual(created_nodes[0].orbit.next_orbit.periapsis_altitude / 1000.0, 90_000.0, delta=500.0)
        self.assertAlmostEqual(created_nodes[0].prograde, 5_623.5 + 13.2, delta=5.0)
        m_exec.assert_called_once()

        # 2. solar_return_phasing() creates Ap phasing node and calls execute_next_node.
        ctx2 = _make_ctx()
        r_k = 13_599_840_256.0
        mu_sun = 1.1723328e18
        r_pe = 261_600_000.0 + 90_000_000.0
        a_dive = 0.5 * (r_k + r_pe)
        v_ap_dive = math.sqrt(mu_sun * (2.0 / r_k - 1.0 / a_dive))
        t_kerbin = 2.0 * math.pi * math.sqrt((r_k ** 3) / mu_sun)
        t_dive = 2.0 * math.pi * math.sqrt((a_dive ** 3) / mu_sun)
        k_lon = 2.0 * math.pi * (t_dive / t_kerbin)

        kerbin.equatorial_radius = 600_000.0
        kerbin.atmosphere_depth = 70_000.0
        kerbin.orbit.position_at.return_value = (r_k * math.cos(k_lon), 0.0, r_k * math.sin(k_lon))
        kerbin.orbit.velocity_at.return_value = (-9284.5 * math.sin(k_lon), 0.0, 9284.5 * math.cos(k_lon))
        ctx2.sc.bodies = {"Sun": sun, "Kerbin": kerbin}
        ctx2.vessel.orbit.body = sun
        ctx2.vessel.orbit.eccentricity = 0.95
        ctx2.vessel.orbit.time_to_apoapsis = 100_000.0
        ctx2.vessel.orbit.position_at.return_value = (r_k, 0.0, 0.0)
        ctx2.vessel.orbit.velocity_at.return_value = (0.0, 0.0, v_ap_dive)

        ap_nodes: list[SimpleNamespace] = []

        def _add_ap_node(ut, prograde=0.0, normal=0.0, radial=0.0):
            n = SimpleNamespace(ut=ut, prograde=prograde, normal=normal, radial=radial, delta_v=abs(prograde))
            ap_nodes.append(n)
            ctx2.vessel.control.nodes = [n]
            return n

        ctx2.vessel.control.add_node.side_effect = _add_ap_node

        with patch("fsw.maneuver.execute_next_node", return_value=Ok("phased")) as m_exec2:
            res2 = maneuver.solar_return_phasing(ctx2, max_dv_ms=5_600.0)

        self.assertIsInstance(res2, Ok)
        self.assertEqual(len(ap_nodes), 1)
        self.assertAlmostEqual(ap_nodes[0].prograde, 5_362.0, delta=5.0)
        self.assertAlmostEqual(ap_nodes[0].ut, ctx2.sc.ut + 100_000.0, places=3)
        m_exec2.assert_called_once()

        # 3. Wrong SOI returns Failed cleanly (never crashes or enters manual burn loops).
        ctx_bad = _make_ctx()
        ctx_bad.vessel.orbit.body.name = "Mun"
        ctx_bad.vessel.orbit.eccentricity = 0.0
        self.assertIsInstance(maneuver.solar_dive(ctx_bad), Failed)
        self.assertIsInstance(maneuver.solar_return_phasing(ctx_bad), Failed)

        # 4. Outside Sun SOI, _engage_sun_attitude targets sc.bodies["Sun"] via SmartASS Target mode.
        ctx_out = _make_ctx()
        ctx_out.sc.bodies = {"Sun": sun}
        ctx_out.vessel.orbit.body = kerbin
        ctx_out.mj.SmartASSInterfaceMode.target = "target_iface"
        ctx_out.mj.SmartASSAutopilotMode.target_plus = "target_plus"
        ctx_out.mj.SmartASSAutopilotMode.target_minus = "target_minus"
        self.assertEqual(maneuver._engage_sun_attitude(ctx_out, nose_at_sun=True), "target_plus")
        self.assertIs(ctx_out.sc.target_body, sun)
        self.assertEqual(ctx_out.mj.smart_ass.interface_mode, "target_iface")
        self.assertEqual(ctx_out.mj.smart_ass.autopilot_mode, "target_plus")
        self.assertEqual(maneuver._engage_sun_attitude(ctx_out, nose_at_sun=False), "target_minus")
        self.assertEqual(ctx_out.mj.smart_ass.autopilot_mode, "target_minus")

    def test_phases_flyby_sun_and_solar_phases_dispatch_cleanly(self) -> None:
        ctx = _make_ctx()
        ctx.vessel.orbit.body.name = "Kerbin"
        mission = MagicMock(ctx=ctx, dry_run=False, contract=None)
        craft = Craft(mission)

        with (
            patch("fsw.phases.arm_stage"),
            patch.object(craft, "solar_dive", return_value=Ok("dive")) as m_dive,
            patch.object(craft, "return_to_kerbin") as m_moon,
            patch.object(craft, "course_correction") as m_cc,
        ):
            phases.flyby(craft, "Sun", actor=specs.ATHENA_3_SM, pe_km=90_000.0, max_dv_ms=6000.0)

        m_dive.assert_called_once_with(pe_km=90_000.0, max_dv_ms=6000.0, max_wait_s=None)
        m_moon.assert_not_called()
        m_cc.assert_not_called()

        # Non-transfer stage aborts on phases.solar_dive / solar_return.
        with self.assertRaises(MissionAbort):
            phases.solar_dive(craft, actor=specs.ATHENA_3_CM, pe_km=90_000.0)
        with self.assertRaises(MissionAbort):
            phases.solar_return(craft, actor=specs.ATHENA_3_CM)

        # phases.solar_pass warps to Sun SOI when still in Kerbin SOI, then calls hold_sun_attitude.
        with (
            patch("fsw.phases.safe_stages"),
            patch("fsw.phases._set_stage_control"),
            patch.object(craft, "warp_to_soi") as m_soi,
            patch.object(craft, "hold_sun_attitude", return_value=Ok("pass")) as m_hold,
        ):
            phases.solar_pass(craft, actor=specs.ATHENA_3_SM, trigger_alt_km=98_000.0)
        m_soi.assert_called_once_with("Sun")
        m_hold.assert_called_once()


class TestStaggeredDrogueMainParachutes(unittest.TestCase):
    @staticmethod
    def _make_prs_chute(
        part_name: str,
        *,
        role_id: str | None = None,
        ground_only: bool = False,
        b9_subtype: str | None = None,
        use_config_node: bool = False,
        armed: bool = False,
        deployed: bool = False,
        state_name: str = "stowed",
        deploy_altitude: float = 1000.0,
    ) -> MagicMock:
        modules = []
        if role_id is not None or ground_only:
            if use_config_node:
                kv = {}
                if role_id is not None:
                    kv["roleId"] = role_id
                if ground_only:
                    kv["groundOnly"] = "True"
                cfg = SimpleNamespace(get_value=lambda k, _kv=kv: _kv.get(k))
                modules.append(SimpleNamespace(name="ModuleOOPSParachute", field_list=[], config=cfg))
            else:
                fields = []
                if role_id is not None:
                    fields.append(SimpleNamespace(name="roleId", gui_name="Role", value=role_id, bool_value=False))
                if ground_only:
                    fields.append(SimpleNamespace(name="groundOnly", gui_name="Ground Only", value="True", bool_value=True))
                modules.append(SimpleNamespace(name="ModuleOOPSParachute", field_list=fields, config=None))
        if b9_subtype is not None:
            cfg_str = f"moduleID = parachuteRole\ncurrentSubtype = {b9_subtype}\n"
            modules.append(SimpleNamespace(name="ModuleB9PartSwitch", field_list=[], config=cfg_str))

        c = MagicMock()
        c.part = SimpleNamespace(name=part_name, title=part_name, modules=modules)
        c.armed = armed
        c.deployed = deployed
        c.deploy_altitude = deploy_altitude
        c.state = SimpleNamespace(name=state_name)

        def _arm() -> None:
            c.armed = True

        c.arm.side_effect = _arm
        return c

    def test_classify_parachute_role_stock_and_oops_prs(self) -> None:
        # Stock drogues vs mains.
        stock_drogue_1 = SimpleNamespace(part=SimpleNamespace(name="parachuteDrogue", title="Mk25 Parachute", modules=[]))
        stock_drogue_2 = SimpleNamespace(part=SimpleNamespace(name="radialDrogue", title="Mk12-R Radial-Mount Drogue Chute", modules=[]))
        stock_main_1 = SimpleNamespace(part=SimpleNamespace(name="parachuteSingle", title="Mk16 Parachute", modules=[]))
        stock_main_2 = SimpleNamespace(part=SimpleNamespace(name="parachuteLarge", title="Mk16-XL Parachute", modules=[]))
        self.assertEqual(reentry.classify_parachute_role(stock_drogue_1), "drogue")
        self.assertEqual(reentry.classify_parachute_role(stock_drogue_2), "drogue")
        self.assertEqual(reentry.classify_parachute_role(stock_main_1), "main")
        self.assertEqual(reentry.classify_parachute_role(stock_main_2), "main")

        # OOPS PRS via ModuleOOPSParachute field_list, ConfigNode, and B9PartSwitch fallback.
        prs_drogue = self._make_prs_chute("oops-prs-radial-2", role_id="Drogue")
        prs_main = self._make_prs_chute("oops-prs-inline-125", role_id="Main")
        prs_drag = self._make_prs_chute("oops-prs-radial-2", role_id="Drag", ground_only=True)
        prs_cfg_drogue = self._make_prs_chute("oops-prs-radial-1", role_id="Drogue", use_config_node=True)
        prs_b9_drogue = self._make_prs_chute("oops-prs-radial-2", role_id="Main", b9_subtype="Drogue")
        self.assertEqual(reentry.classify_parachute_role(prs_drogue), "drogue")
        self.assertEqual(reentry.classify_parachute_role(prs_main), "main")
        self.assertEqual(reentry.classify_parachute_role(prs_drag), "drag")
        self.assertEqual(reentry.classify_parachute_role(prs_cfg_drogue), "drogue")
        self.assertEqual(reentry.classify_parachute_role(prs_b9_drogue), "drogue")

        # Regression 8(a): live field_list Drogue (roleId or appliedRoleId) MUST NOT be overwritten by static config Main!
        static_main_cfg = SimpleNamespace(get_value=lambda k: {"roleId": "Main", "groundOnly": "False"}.get(k))
        prs_live_vs_static = SimpleNamespace(
            part=SimpleNamespace(
                name="oops-prs-radial-2",
                title="PRS-R2",
                modules=[
                    SimpleNamespace(
                        name="ModuleOOPSParachute",
                        field_list=[SimpleNamespace(name="roleId", gui_name="Role", value="Drogue", bool_value=False)],
                        config=static_main_cfg,
                    )
                ],
            )
        )
        prs_applied_vs_static = SimpleNamespace(
            part=SimpleNamespace(
                name="oops-prs-radial-1",
                title="PRS-R1",
                modules=[
                    SimpleNamespace(
                        name="ModuleOOPSParachute",
                        field_list=[SimpleNamespace(name="appliedRoleId", gui_name="", value="Drogue", bool_value=False)],
                        config=static_main_cfg,
                    )
                ],
            )
        )
        self.assertEqual(reentry.classify_parachute_role(prs_live_vs_static), "drogue")
        self.assertEqual(reentry.classify_parachute_role(prs_applied_vs_static), "drogue")

    def test_should_arm_main_chutes_gate_and_fallback(self) -> None:
        # Main-only vessel: backward-compatible immediate arm at entry gate.
        self.assertTrue(
            reentry_guidance.should_arm_main_chutes(
                has_drogues=False,
                drogues_armed=True,
                alt_km=4.8,
                radar_m=4800.0,
                speed_ms=240.0,
                entry_arm_alt_km=5.0,
                entry_arm_max_speed_ms=250.0,
            )
        )
        # Mixed vessel at 4.8 km / 240 m/s (even with drogues armed): mains MUST stay gated!
        self.assertFalse(
            reentry_guidance.should_arm_main_chutes(
                has_drogues=True,
                drogues_armed=True,
                alt_km=4.8,
                radar_m=4800.0,
                speed_ms=240.0,
                entry_arm_alt_km=5.0,
                entry_arm_max_speed_ms=450.0,
            )
        )
        # Mixed vessel at 2.8 km / 90 m/s: stays gated so drogues finish full deploy at 2.5 km.
        self.assertFalse(
            reentry_guidance.should_arm_main_chutes(
                has_drogues=True,
                drogues_armed=True,
                alt_km=2.8,
                radar_m=2800.0,
                speed_ms=90.0,
                entry_arm_alt_km=5.0,
                entry_arm_max_speed_ms=450.0,
            )
        )
        # Mixed vessel at 2.2 km / 60 m/s (above 2.0 km) or 1.9 km / 85 m/s (above 75 m/s): stays gated.
        self.assertFalse(
            reentry_guidance.should_arm_main_chutes(
                has_drogues=True,
                drogues_armed=True,
                alt_km=2.2,
                radar_m=2200.0,
                speed_ms=60.0,
                entry_arm_alt_km=5.0,
                entry_arm_max_speed_ms=450.0,
            )
        )
        self.assertFalse(
            reentry_guidance.should_arm_main_chutes(
                has_drogues=True,
                drogues_armed=True,
                alt_km=1.9,
                radar_m=1900.0,
                speed_ms=85.0,
                entry_arm_alt_km=5.0,
                entry_arm_max_speed_ms=450.0,
            )
        )
        # Mixed vessel decelerated by fully-deployed drogues to 50 m/s at 1.9 km: arms mains cleanly!
        self.assertTrue(
            reentry_guidance.should_arm_main_chutes(
                has_drogues=True,
                drogues_armed=True,
                alt_km=1.9,
                radar_m=1900.0,
                speed_ms=50.0,
                entry_arm_alt_km=5.0,
                entry_arm_max_speed_ms=450.0,
            )
        )
        # Low-altitude safety fallback: 1,400 m radar at 165 m/s still arms mains before impact.
        self.assertTrue(
            reentry_guidance.should_arm_main_chutes(
                has_drogues=True,
                drogues_armed=True,
                alt_km=1.4,
                radar_m=1400.0,
                speed_ms=165.0,
                entry_arm_alt_km=5.0,
                entry_arm_max_speed_ms=450.0,
            )
        )
        # Thin-atmo Duna fallback (entry_arm_max_speed_ms=450 m/s): 320 m/s at 1,400 m radar still opens mains.
        self.assertTrue(
            reentry_guidance.should_arm_main_chutes(
                has_drogues=True,
                drogues_armed=True,
                alt_km=1.4,
                radar_m=1400.0,
                speed_ms=320.0,
                entry_arm_alt_km=12.0,
                entry_arm_max_speed_ms=450.0,
            )
        )
        # Semi-deployed drogues with staggered mains pending warp at 3x (2) cleanly above drogue full-deploy
        # approach band (2500 + 250 = 2750 m), and drop to 1x (0) inside the approach band.
        self.assertEqual(
            reentry_guidance.select_chute_physics_warp(
                any_semi=True,
                all_full=False,
                any_drogue_semi=True,
                vspd_ms=-45.0,
                radar_m=3200.0,
                eta_ground_s=70.0,
                next_semi_deploy_alt_m=2500.0,
                drogue_deploy_alt_m=2500.0,
                time_since_semi_s=10.0,
                time_since_full_s=10.0,
                mains_pending=True,
            ),
            2,
        )
        self.assertEqual(
            reentry_guidance.select_chute_physics_warp(
                any_semi=True,
                all_full=False,
                any_drogue_semi=True,
                vspd_ms=-45.0,
                radar_m=2700.0,
                eta_ground_s=60.0,
                next_semi_deploy_alt_m=2500.0,
                drogue_deploy_alt_m=2500.0,
                time_since_semi_s=10.0,
                time_since_full_s=10.0,
                mains_pending=True,
            ),
            0,
        )

    @patch("fsw.reentry.play_jingle", return_value=None)
    def test_reenter_and_land_staggers_drogues_before_mains_and_ignores_drag(self, _mock_jingle: MagicMock) -> None:
        # Replay crewed capsule reentry with 1x PRS Drogue + 1x PRS Main + 1x ground-only PRS Drag:
        # Tick 0: 6.0 km, 360 m/s -> neither armed yet
        # Tick 1: 4.8 km, 310 m/s -> DROGUE arms, MAIN stays stowed, DRAG ignored!
        # Tick 2: 3.4 km, 185 m/s -> drogue semi_deployed, MAIN still stowed, 1x warp!
        # Tick 3: 2.8 km, 90 m/s  -> drogue deployed (full @ 2.5 km), MAIN still stowed (> 2.0 km & > 75 m/s), 1x warp!
        # Tick 4: 1.9 km, 50 m/s  -> drogue deployed, MAIN arms cleanly (<= 2.0 km & <= 75 m/s)!
        # Tick 5: 0.9 km, 6.5 m/s -> drogue cut, main deployed -> splashed on tick 6!
        steps = [
            (6000.0, 360.0, -250.0, "stowed", "stowed", "flying"),
            (4800.0, 310.0, -200.0, "stowed", "stowed", "flying"),
            (3400.0, 185.0, -140.0, "semi_deployed", "stowed", "flying"),
            (2800.0, 90.0, -85.0, "deployed", "stowed", "flying"),
            (1900.0, 50.0, -50.0, "deployed", "stowed", "flying"),
            (900.0, 6.5, -6.5, "cut", "deployed", "flying"),
            (0.0, 0.0, 0.0, "cut", "cut", "splashed"),
        ]
        ctx = _make_ctx()
        ctx.vessel.orbit.body.name = "Kerbin"
        ctx.vessel.orbit.body.has_atmosphere = True
        ctx.vessel.orbit.body.atmosphere_depth = 70_000.0
        ctx.vessel.orbit.body.reference_frame = "srf"

        idx = {"i": 0}
        clock = {"t": 100.0}
        arm_log: list[tuple[str, int]] = []

        drogue = self._make_prs_chute("oops-prs-radial-2", role_id="Drogue", deploy_altitude=2500.0)
        main = self._make_prs_chute("oops-prs-inline-125", role_id="Main", deploy_altitude=1000.0)
        drag = self._make_prs_chute("oops-prs-radial-2", role_id="Drag", ground_only=True, deploy_altitude=50.0)

        def _bind_state(chute, col: int, label: str) -> None:
            class _St:
                @property
                def name(self) -> str:
                    return steps[min(idx["i"], len(steps) - 1)][col]

                def __eq__(self, other: object) -> bool:
                    return self.name == other

            chute.state = _St()

            def _arm():
                chute.armed = True
                arm_log.append((label, idx["i"]))

            chute.arm.side_effect = _arm

        _bind_state(drogue, 3, "drogue")
        _bind_state(main, 4, "main")
        drag.arm.side_effect = lambda: arm_log.append(("drag", idx["i"]))
        ctx.vessel.parts.parachutes = [drogue, main, drag]

        class _Sit:
            @property
            def name(self) -> str:
                return steps[min(idx["i"], len(steps) - 1)][5]

        ctx.vessel.situation = _Sit()
        ctx.vessel.flight.side_effect = lambda _rf=None: SimpleNamespace(
            mean_altitude=steps[min(idx["i"], len(steps) - 1)][0],
            surface_altitude=steps[min(idx["i"], len(steps) - 1)][0],
            speed=steps[min(idx["i"], len(steps) - 1)][1],
            vertical_speed=steps[min(idx["i"], len(steps) - 1)][2],
        )

        warp_log: list[tuple[int, int]] = []
        cur_p = {"p": 0}

        def _hold(_ctx, rails: int = 0, physics: int = 0) -> None:
            cur_p["p"] = physics

        def _stop(_ctx) -> None:
            cur_p["p"] = 0

        def _sleep(dt: float) -> None:
            if dt <= reentry._MAIN_DEPLOY_POLL_S + 1e-6:
                clock["t"] += dt
                return
            warp_log.append((idx["i"], cur_p["p"]))
            idx["i"] += 1
            clock["t"] += 5.0

        with (
            patch("fsw.reentry.warp.hold", side_effect=_hold),
            patch("fsw.reentry.warp.stop", side_effect=_stop),
            patch("fsw.reentry.time.sleep", side_effect=_sleep),
            patch("fsw.reentry.time.monotonic", side_effect=lambda: clock["t"]),
        ):
            reentry.reenter_and_land(ctx, collect_science=False, arm_chutes_alt_km=5.0)

        # Drogue armed at tick 1 (4.8 km, 310 m/s), main staggered until tick 4 (1.9 km, 50 m/s), drag NEVER armed.
        self.assertEqual(arm_log, [("drogue", 1), ("main", 4)])
        # Ticks 2 & 3 (drogue semi/full while main pending) stayed at 1x physics warp (0).
        self.assertEqual(dict(warp_log)[2], 0)
        self.assertEqual(dict(warp_log)[3], 0)

        # Risk 4 + Risk 7: verify guided reentry (target_lon=-74.6) arms drogues at 310 m/s (> 250 m/s main cap)
        # AND caches classify_parachute_role once per unique chute part across all ticks.
        idx["i"] = 0
        clock["t"] = 100.0
        arm_log.clear()
        drogue.armed = False
        main.armed = False
        drag.armed = False
        with (
            patch("fsw.reentry.warp.hold"),
            patch("fsw.reentry.warp.stop"),
            patch("fsw.reentry.time.sleep", side_effect=_sleep),
            patch("fsw.reentry.time.monotonic", side_effect=lambda: clock["t"]),
            patch("fsw.reentry.classify_parachute_role", wraps=reentry.classify_parachute_role) as m_cls,
        ):
            reentry.reenter_and_land(ctx, collect_science=False, arm_chutes_alt_km=5.0, target_lon=-74.6)
        self.assertEqual(arm_log, [("drogue", 1), ("main", 4)])
        # 3 unique chute parts -> classify_parachute_role called exactly 3 times across all ticks (cached!).
        self.assertEqual(m_cls.call_count, 3)

    def test_arm_parachutes_role_filter_and_phases_reenter_stagger_prearm(self) -> None:
        ctx = _make_ctx()
        drogue = self._make_prs_chute("oops-prs-radial-2", role_id="Drogue")
        main = self._make_prs_chute("oops-prs-inline-125", role_id="Main")
        ctx.vessel.parts.parachutes = [drogue, main]

        n_drogue = reentry.arm_parachutes(ctx, role="drogue")
        self.assertEqual(n_drogue, 1)
        self.assertTrue(drogue.armed)
        self.assertFalse(main.armed)

        # Crewed mixed drogue+main capsule in phases.reenter() SKIPS exo-atmospheric chute pre-arming
        # completely so reenter_and_land() arms drogues subsonically below atmosphere (no supersonic pop!).
        ctx2 = _make_ctx()
        ctx2.vessel.crew_count = 3
        ctx2.vessel.control.state = SimpleNamespace(name="full")
        ctx2.vessel.orbit.body.name = "Kerbin"
        ctx2.vessel.orbit.periapsis_altitude = 24_000.0
        drogue2 = self._make_prs_chute("oops-prs-radial-2", role_id="Drogue")
        main2 = self._make_prs_chute("oops-prs-inline-125", role_id="Main")
        ctx2.vessel.parts.parachutes = [drogue2, main2]
        mission2 = MagicMock(ctx=ctx2, dry_run=False, contract=None)
        craft2 = Craft(mission2)

        arm_calls: list[tuple[str | None, str | None]] = []
        with (
            patch.object(craft2, "warp_to_altitude"),
            patch.object(craft2, "stow_payload"),
            patch.object(craft2, "lock_sas_retrograde"),
            patch.object(craft2, "set_control_from", return_value=True),
            patch.object(
                craft2,
                "arm_parachutes",
                side_effect=lambda *, part_name=None, role=None: arm_calls.append((part_name, role)) or 1,
            ),
            patch.object(craft2, "reenter_and_land", return_value=Ok("splashed")),
        ):
            phases.reenter(craft2, "Kerbin", actor=specs.ATHENA_3_CM)

        self.assertEqual(arm_calls, [])

        # Regression 8(d): uncrewed mixed probe with retract_antennas=True (no guaranteed post-blackout link)
        # MUST fail-safe pre-arm all declared chutes before blackout.
        ctx3 = _make_ctx()
        ctx3.vessel.crew_count = 0
        ctx3.vessel.control.state = SimpleNamespace(name="full")
        ctx3.vessel.orbit.body.name = "Kerbin"
        ctx3.vessel.orbit.periapsis_altitude = 24_000.0
        ctx3.vessel.parts.antennas = [
            SimpleNamespace(deployable=False, state=SimpleNamespace(name="extended"), can_transmit=True, power=500_000.0)
        ]
        ctx3.vessel.parts.parachutes = [
            self._make_prs_chute("oops-prs-radial-2", role_id="Drogue"),
            self._make_prs_chute("oops-prs-inline-125", role_id="Main"),
        ]
        mission3 = MagicMock(ctx=ctx3, dry_run=False, contract=None)
        craft3 = Craft(mission3)

        uncrewed_calls: list[tuple[str | None, str | None]] = []
        with (
            patch.object(craft3, "warp_to_altitude"),
            patch.object(craft3, "stow_payload"),
            patch.object(craft3, "lock_sas_retrograde"),
            patch.object(craft3, "set_control_from", return_value=True),
            patch.object(
                craft3,
                "arm_parachutes",
                side_effect=lambda *, part_name=None, role=None: uncrewed_calls.append((part_name, role)) or 1,
            ),
            patch.object(craft3, "reenter_and_land", return_value=Ok("splashed")),
        ):
            phases.reenter(craft3, "Kerbin", actor=specs.ATHENA_3_CM)

        self.assertEqual(uncrewed_calls, [("oops-prs-inline-125", None)])

    def test_phases_reenter_uncrewed_crv6_stagger_and_preentry_engine_shutdown(self) -> None:
        # 1. Uncrewed OLYMPUS_CRV6 (retract_antennas=False + intact SurfAntenna) SKIPS exo-atmospheric
        #    chute pre-arm completely (preventing supersonic drogue opening) AND safes Hummingbird engines
        #    BEFORE locking SAS retrograde (both separate_before_warp modes).
        for sep_before in (False, True):
            ctx = _make_ctx()
            ctx.vessel.crew_count = 0
            ctx.vessel.control.state = SimpleNamespace(name="full")
            ctx.vessel.orbit.body.name = "Kerbin"
            ctx.vessel.orbit.periapsis_altitude = 24_000.0
            ctx.vessel.parts.antennas = [
                SimpleNamespace(
                    deployable=False,
                    state=SimpleNamespace(name="extended"),
                    can_transmit=True,
                    power=500_000.0,
                )
            ]
            ctx.vessel.parts.parachutes = [
                self._make_prs_chute("oops-prs-radial-1", role_id="Drogue"),
                self._make_prs_chute("oops-prs-radial-1", role_id="Main"),
                self._make_prs_chute("oops-prs-inline-125", role_id="Main"),
            ]
            mission = MagicMock(ctx=ctx, dry_run=False, contract=None)
            craft = Craft(mission)

            events: list[tuple[str, object]] = []
            with (
                patch.object(craft, "warp_to_altitude", side_effect=lambda *a, **k: events.append(("warp", a[0]))),
                patch.object(craft, "stow_payload", side_effect=lambda **k: events.append(("stow", k["retract_antennas"]))),
                patch.object(
                    craft,
                    "shutdown_engines",
                    side_effect=lambda *, part_name=None, parent_name=None: events.append(("shutdown", part_name)) or 4,
                ),
                patch.object(
                    craft,
                    "lock_sas_retrograde",
                    side_effect=lambda **k: events.append(("lock_sas", k["retract_antennas"])),
                ),
                patch.object(craft, "set_control_from", return_value=True),
                patch.object(
                    craft,
                    "arm_parachutes",
                    side_effect=lambda *, part_name=None, role=None: events.append(("arm", (part_name, role))) or 2,
                ),
                patch.object(craft, "reenter_and_land", return_value=Ok("splashed")),
            ):
                phases.reenter(craft, "Kerbin", actor=specs.OLYMPUS_CRV6, separate_before_warp=sep_before)

            shutdown_idx = events.index(("shutdown", "engine-rocket-pack-2"))
            lock_idx = events.index(("lock_sas", False))
            self.assertLess(shutdown_idx, lock_idx)
            self.assertFalse(any(ev[0] == "arm" for ev in events))

        # 2. Uncrewed OLYMPUS_CRV6 with NO intact fixed external omni antenna (e.g. broken or 5k probe-only)
        #    fails safe by pre-arming all declared chute parts before blackout.
        ctx_no_ant = _make_ctx()
        ctx_no_ant.vessel.crew_count = 0
        ctx_no_ant.vessel.control.state = SimpleNamespace(name="full")
        ctx_no_ant.vessel.orbit.body.name = "Kerbin"
        ctx_no_ant.vessel.orbit.periapsis_altitude = 24_000.0
        ctx_no_ant.vessel.parts.antennas = [
            SimpleNamespace(deployable=False, state=SimpleNamespace(name="broken"), can_transmit=True, power=500_000.0),
            SimpleNamespace(deployable=False, state=SimpleNamespace(name="extended"), can_transmit=True, power=5_000.0),
        ]
        ctx_no_ant.vessel.parts.parachutes = [
            self._make_prs_chute("oops-prs-radial-1", role_id="Drogue"),
            self._make_prs_chute("oops-prs-inline-125", role_id="Main"),
        ]
        mission_no_ant = MagicMock(ctx=ctx_no_ant, dry_run=False, contract=None)
        craft_no_ant = Craft(mission_no_ant)
        fallback_arms: list[tuple[str | None, str | None]] = []
        with (
            patch.object(craft_no_ant, "warp_to_altitude"),
            patch.object(craft_no_ant, "stow_payload"),
            patch.object(craft_no_ant, "shutdown_engines", return_value=4),
            patch.object(craft_no_ant, "lock_sas_retrograde"),
            patch.object(craft_no_ant, "set_control_from", return_value=True),
            patch.object(
                craft_no_ant,
                "arm_parachutes",
                side_effect=lambda *, part_name=None, role=None: fallback_arms.append((part_name, role)) or 1,
            ),
            patch.object(craft_no_ant, "reenter_and_land", return_value=Ok("splashed")),
        ):
            phases.reenter(craft_no_ant, "Kerbin", actor=specs.OLYMPUS_CRV6)
        self.assertEqual(fallback_arms, [("oops-prs-inline-125", None), ("oops-prs-radial-1", None)])

    @patch("fsw.reentry.play_jingle", return_value=None)
    def test_staggered_drogue_cut_ordering_failure_guard_and_peak_g_logging(self, _mock_jingle: MagicMock) -> None:
        # 1. Direct cut_parachutes(role="drogue") only cuts deployed/semi-deployed drogues.
        ctx_helper = _make_ctx()
        d_dep = self._make_prs_chute("oops-prs-radial-1", role_id="Drogue", armed=True, deployed=True, state_name="deployed")
        d_stowed = self._make_prs_chute("oops-prs-radial-1", role_id="Drogue", armed=False, deployed=False, state_name="stowed")
        m_dep = self._make_prs_chute("oops-prs-inline-125", role_id="Main", armed=True, deployed=True, state_name="deployed")
        ctx_helper.vessel.parts.parachutes = [d_dep, d_stowed, m_dep]
        self.assertEqual(reentry.cut_parachutes(ctx_helper, role="drogue"), 1)
        d_dep.cut.assert_called_once()
        d_stowed.cut.assert_not_called()
        m_dep.cut.assert_not_called()

        # 2. Nominal staggered descent: stays gated at 2.8 km / 90 m/s so drogues finish full deploy at 2.5 km;
        #    at 1.9 km / 50 m/s arms main FIRST, short poll sees main reach semi_deployed, then cuts deployed drogue!
        #    Also verifies peak reentry & post-chute G-load logging.
        # (alt_m, spd, vspd, g_force, drogue_st, main_st, sit)
        steps = [
            (25000.0, 1400.0, -400.0, 4.35, "armed", "stowed", "flying"),
            (6000.0, 360.0, -250.0, 2.10, "armed", "stowed", "flying"),
            (2800.0, 90.0, -85.0, 2.80, "semi_deployed", "stowed", "flying"),
            (1900.0, 50.0, -48.0, 3.60, "deployed", "stowed", "flying"),
            (900.0, 6.8, -6.8, 1.05, "cut", "deployed", "flying"),
            (0.0, 0.0, 0.0, 1.00, "cut", "cut", "splashed"),
        ]
        ctx = _make_ctx()
        ctx.vessel.orbit.body.name = "Kerbin"
        ctx.vessel.orbit.body.has_atmosphere = True
        ctx.vessel.orbit.body.atmosphere_depth = 70_000.0
        ctx.vessel.orbit.body.reference_frame = "srf"

        idx = {"i": 0}
        clock = {"t": 100.0}
        actions: list[tuple[str, str, int]] = []
        main_override: dict[str, str | None] = {"state": None}
        poll_sleeps = {"n": 0}

        drogue = self._make_prs_chute("oops-prs-radial-1", role_id="Drogue", armed=True, deploy_altitude=2500.0)
        main = self._make_prs_chute("oops-prs-inline-125", role_id="Main", armed=False, deploy_altitude=1000.0)

        def _bind(chute, col: int, label: str, *, use_override: bool = False) -> None:
            class _St:
                @property
                def name(self) -> str:
                    if use_override and main_override["state"] is not None:
                        return main_override["state"]
                    return steps[min(idx["i"], len(steps) - 1)][col]

                def __eq__(self, other: object) -> bool:
                    return self.name == other

            chute.state = _St()
            chute.arm.side_effect = lambda: (setattr(chute, "armed", True), actions.append(("arm", label, idx["i"])))
            chute.cut.side_effect = lambda: actions.append(("cut", label, idx["i"]))

        _bind(drogue, 4, "drogue")
        _bind(main, 5, "main", use_override=True)
        ctx.vessel.parts.parachutes = [drogue, main]

        class _Sit:
            @property
            def name(self) -> str:
                return steps[min(idx["i"], len(steps) - 1)][6]

        ctx.vessel.situation = _Sit()
        ctx.vessel.flight.side_effect = lambda _rf=None: SimpleNamespace(
            mean_altitude=steps[min(idx["i"], len(steps) - 1)][0],
            surface_altitude=steps[min(idx["i"], len(steps) - 1)][0],
            speed=steps[min(idx["i"], len(steps) - 1)][1],
            vertical_speed=steps[min(idx["i"], len(steps) - 1)][2],
            g_force=steps[min(idx["i"], len(steps) - 1)][3],
        )

        def _sleep_with_pop(dt: float) -> None:
            if dt <= reentry._MAIN_DEPLOY_POLL_S + 1e-6:
                poll_sleeps["n"] += 1
                clock["t"] += dt
                # Simulate main popping out to semi_deployed 1 physics frame (~0.05 s) after arming.
                if main.armed:
                    main_override["state"] = "semi_deployed"
                return
            main_override["state"] = None
            idx["i"] += 1
            clock["t"] += 5.0

        info_msgs: list[str] = []
        with (
            patch("fsw.reentry.warp.hold"),
            patch("fsw.reentry.warp.stop"),
            patch("fsw.reentry.time.sleep", side_effect=_sleep_with_pop),
            patch("fsw.reentry.time.monotonic", side_effect=lambda: clock["t"]),
            patch.object(reentry.log, "info", side_effect=lambda fmt, *a: info_msgs.append(fmt % a if a else str(fmt))),
        ):
            reentry.reenter_and_land(ctx, collect_science=False, arm_chutes_alt_km=5.0)

        # Main armed on tick 3 (NOT tick 2 @ 2.8 km / 90 m/s), short poll detected semi_deployed in 1 step,
        # and drogue was cut immediately on tick 3 right after main deployed!
        self.assertEqual(actions, [("arm", "main", 3), ("cut", "drogue", 3)])
        self.assertEqual(poll_sleeps["n"], 1)
        # Peak G-load summary logged at INFO with both reentry (4.35 g) and post-chute (3.60 g) peaks.
        g_logs = [m for m in info_msgs if "Reentry peak G-load:" in m]
        self.assertEqual(len(g_logs), 1)
        self.assertIn("4.35 g reentry", g_logs[0])
        self.assertIn("3.60 g post-chute", g_logs[0])
        self.assertIn("max 4.35 g", g_logs[0])

        # 3. Failure-safe guard: when 0 mains arm (e.g. blackout / arm() leaves main unarmed),
        #    deployed drogues MUST NEVER be cut!
        idx["i"] = 0
        clock["t"] = 100.0
        actions.clear()
        main_override["state"] = None
        drogue_fail = self._make_prs_chute("oops-prs-radial-1", role_id="Drogue", armed=True, deploy_altitude=2500.0)
        main_fail = self._make_prs_chute("oops-prs-inline-125", role_id="Main", armed=False, deploy_altitude=1000.0)
        _bind(drogue_fail, 4, "drogue")
        _bind(main_fail, 5, "main")
        # Override main_fail.arm so it fails to arm (main_fail.armed stays False).
        main_fail.arm.side_effect = lambda: actions.append(("arm_failed", "main", idx["i"]))
        ctx.vessel.parts.parachutes = [drogue_fail, main_fail]

        def _sleep_basic(dt: float) -> None:
            if dt <= reentry._MAIN_DEPLOY_POLL_S + 1e-6:
                clock["t"] += dt
                return
            idx["i"] += 1
            clock["t"] += 5.0

        with (
            patch("fsw.reentry.warp.hold"),
            patch("fsw.reentry.warp.stop"),
            patch("fsw.reentry.time.sleep", side_effect=_sleep_basic),
            patch("fsw.reentry.time.monotonic", side_effect=lambda: clock["t"]),
        ):
            reentry.reenter_and_land(ctx, collect_science=False, arm_chutes_alt_km=5.0)

        self.assertIn(("arm_failed", "main", 3), actions)
        self.assertNotIn(("cut", "drogue", 3), actions)
        drogue_fail.cut.assert_not_called()

        # 4. When Safe / ARMED-only hold: on a fast fallback where main arms at 1.45 km / 210 m/s
        #    but stays ARMED (held by When Safe) through the short poll AND the next tick (1.25 km / 170 m/s),
        #    deployed drogues MUST stay open (and warp stays 1x) until a main actually reaches SEMIDEPLOYED!
        hold_steps = [
            (2800.0, 220.0, -180.0, 2.0, "deployed", "stowed", "flying"),        # 0: above gate
            (1450.0, 210.0, -160.0, 2.2, "deployed", "armed", "flying"),         # 1: fallback arms main, stays ARMED -> NO cut!
            (1250.0, 170.0, -130.0, 2.1, "deployed", "armed", "flying"),         # 2: still ARMED -> STILL NO cut!
            (1100.0, 130.0, -100.0, 2.5, "deployed", "semi_deployed", "flying"), # 3: main semi-deploys -> CUT drogue now!
            (700.0, 8.0, -8.0, 1.1, "cut", "deployed", "flying"),                # 4: under main
            (0.0, 0.0, 0.0, 1.0, "cut", "cut", "splashed"),                      # 5: splashed
        ]
        idx_h = {"i": 0}
        clock_h = {"t": 100.0}
        actions_h: list[tuple[str, str, int]] = []
        warp_h: list[tuple[int, int]] = []
        cur_wh = {"p": 0}
        drogue_h = self._make_prs_chute("oops-prs-radial-1", role_id="Drogue", armed=True, deploy_altitude=2500.0)
        main_h = self._make_prs_chute("oops-prs-inline-125", role_id="Main", armed=False, deploy_altitude=1000.0)

        def _bind_h(chute, col: int, label: str) -> None:
            class _StH:
                @property
                def name(self) -> str:
                    return hold_steps[min(idx_h["i"], len(hold_steps) - 1)][col]

                def __eq__(self, other: object) -> bool:
                    return self.name == other

            chute.state = _StH()
            chute.arm.side_effect = lambda: (setattr(chute, "armed", True), actions_h.append(("arm", label, idx_h["i"])))
            chute.cut.side_effect = lambda: actions_h.append(("cut", label, idx_h["i"]))

        _bind_h(drogue_h, 4, "drogue")
        _bind_h(main_h, 5, "main")
        ctx.vessel.parts.parachutes = [drogue_h, main_h]

        class _SitH:
            @property
            def name(self) -> str:
                return hold_steps[min(idx_h["i"], len(hold_steps) - 1)][6]

        ctx.vessel.situation = _SitH()
        ctx.vessel.flight.side_effect = lambda _rf=None: SimpleNamespace(
            mean_altitude=hold_steps[min(idx_h["i"], len(hold_steps) - 1)][0],
            surface_altitude=hold_steps[min(idx_h["i"], len(hold_steps) - 1)][0],
            speed=hold_steps[min(idx_h["i"], len(hold_steps) - 1)][1],
            vertical_speed=hold_steps[min(idx_h["i"], len(hold_steps) - 1)][2],
            g_force=hold_steps[min(idx_h["i"], len(hold_steps) - 1)][3],
        )

        def _sleep_h(dt: float) -> None:
            if dt <= reentry._MAIN_DEPLOY_POLL_S + 1e-6:
                clock_h["t"] += dt
                return
            warp_h.append((idx_h["i"], cur_wh["p"]))
            idx_h["i"] += 1
            clock_h["t"] += 5.0

        with (
            patch("fsw.reentry.warp.hold", side_effect=lambda _c, rails=0, physics=0: cur_wh.__setitem__("p", physics)),
            patch("fsw.reentry.warp.stop", side_effect=lambda _c: cur_wh.__setitem__("p", 0)),
            patch("fsw.reentry.time.sleep", side_effect=_sleep_h),
            patch("fsw.reentry.time.monotonic", side_effect=lambda: clock_h["t"]),
        ):
            reentry.reenter_and_land(ctx, collect_science=False, arm_chutes_alt_km=5.0)

        # Main armed on tick 1; drogue stayed open on ticks 1 & 2 while main remained ARMED, then cut on tick 3!
        self.assertEqual(actions_h, [("arm", "main", 1), ("cut", "drogue", 3)])
        drogue_h.cut.assert_called_once()
        # Physics warp stayed 1x while main was ARMED awaiting deploy on ticks 1 & 2.
        self.assertEqual(dict(warp_h)[1], 0)
        self.assertEqual(dict(warp_h)[2], 0)

        # 5. Pre-armed main: drogue stays open while main is merely ARMED, and cuts as soon as main reaches DEPLOYED.
        pre_steps = [
            (2800.0, 90.0, -85.0, 2.0, "deployed", "armed", "flying"),     # 0: pre-armed main NOT deployed -> NO cut!
            (1900.0, 50.0, -48.0, 2.2, "deployed", "armed", "flying"),     # 1: gate open, main STILL armed -> NO cut!
            (1400.0, 35.0, -34.0, 2.4, "deployed", "deployed", "flying"),  # 2: main reaches deployed -> CUT drogue!
            (0.0, 0.0, 0.0, 1.0, "cut", "cut", "splashed"),                # 3: splashed
        ]
        idx_p = {"i": 0}
        clock_p = {"t": 100.0}
        actions_p: list[tuple[str, str, int]] = []
        drogue_pre = self._make_prs_chute("oops-prs-radial-1", role_id="Drogue", armed=True, deploy_altitude=2500.0)
        main_pre = self._make_prs_chute("oops-prs-inline-125", role_id="Main", armed=True, deploy_altitude=1000.0)

        def _bind_p(chute, col: int, label: str) -> None:
            class _StP:
                @property
                def name(self) -> str:
                    return pre_steps[min(idx_p["i"], len(pre_steps) - 1)][col]

                def __eq__(self, other: object) -> bool:
                    return self.name == other

            chute.state = _StP()
            chute.cut.side_effect = lambda: actions_p.append(("cut", label, idx_p["i"]))

        _bind_p(drogue_pre, 4, "drogue")
        _bind_p(main_pre, 5, "main")
        ctx.vessel.parts.parachutes = [drogue_pre, main_pre]

        class _SitP:
            @property
            def name(self) -> str:
                return pre_steps[min(idx_p["i"], len(pre_steps) - 1)][6]

        ctx.vessel.situation = _SitP()
        ctx.vessel.flight.side_effect = lambda _rf=None: SimpleNamespace(
            mean_altitude=pre_steps[min(idx_p["i"], len(pre_steps) - 1)][0],
            surface_altitude=pre_steps[min(idx_p["i"], len(pre_steps) - 1)][0],
            speed=pre_steps[min(idx_p["i"], len(pre_steps) - 1)][1],
            vertical_speed=pre_steps[min(idx_p["i"], len(pre_steps) - 1)][2],
            g_force=pre_steps[min(idx_p["i"], len(pre_steps) - 1)][3],
        )

        with (
            patch("fsw.reentry.warp.hold"),
            patch("fsw.reentry.warp.stop"),
            patch("fsw.reentry.time.sleep", side_effect=lambda _dt: (idx_p.__setitem__("i", idx_p["i"] + 1), clock_p.__setitem__("t", clock_p["t"] + 5.0))),
            patch("fsw.reentry.time.monotonic", side_effect=lambda: clock_p["t"]),
        ):
            reentry.reenter_and_land(ctx, collect_science=False, arm_chutes_alt_km=5.0)

        self.assertEqual(actions_p, [("cut", "drogue", 2)])
        drogue_pre.cut.assert_called_once()

    @patch("fsw.reentry.play_jingle", return_value=None)
    def test_reenter_and_land_supersonic_drogue_hold_booster_fallback_and_phased_warp_replay(
        self,
        _mock_jingle: MagicMock,
    ) -> None:
        # 1. Full CRV-6 FT-1 post-fix replay:
        #    (alt_m, spd, vspd, drogue_st, main_st, sit, dt_after_s)
        #    - Tick 0: 18.2 km / 973 m/s -> drogues NOT armed (supersonic!)
        #    - Tick 1: 4.8 km / 410 m/s -> drogues STILL NOT armed (> 350 m/s & radar > 3500 m)!
        #    - Tick 2: 4.5 km / 320 m/s -> drogues arm cleanly (subsonic <= 350 m/s); 1x
        #    - Tick 3: 4.3 km / 180 m/s -> drogue semi_deployed (pop-out settle) -> 1x (0)
        #    - Tick 4: 3.9 km / 120 m/s (+4s) -> settled semi drogue (> 2500 + 480 = 2980 m) -> 3x (2)!
        #    - Tick 5: 2.9 km / 110 m/s (+4s) -> approaching drogue full deploy (<= 2940 m) -> 1x (0)!
        #    - Tick 6: 2.5 km / 90 m/s (+4s) -> drogue full deploy transition -> 1x (0)!
        #    - Tick 7: 2.4 km / 45 m/s (+5s, 5s since full < 9s) -> drogue inflating -> 1x (0)!
        #    - Tick 8: 2.3 km / 40 m/s (+5s, 10s since full >= 9s, alt 2.3 > 2.15 km) -> settled full drogue -> 4x (3)!
        #    - Tick 9: 2.1 km / 40 m/s (+4s, alt 2.1 <= 2.15 km) -> approaching main arm -> 1x (0)!
        #    - Tick 10: 1.95 km / 40 m/s -> mains arm, pop to semi_deployed, drogue cut -> 1x (0)!
        #    - Tick 11: 1.75 km / 30 m/s (+4s, 4s since semi >= 3s, > 1000+250 = 1250 m) -> semi main -> 4x (3)!
        #    - Tick 12: 1.2 km / 25 m/s (+4s, <= 1250 m) -> approaching main full deploy -> 1x (0)!
        #    - Tick 13: 1.0 km / 20 m/s (+4s) -> main full deploy transition -> 1x (0)!
        #    - Tick 14: 0.9 km / 6.5 m/s (+5s, 5s since full < 9s) -> main inflating -> 1x (0)!
        #    - Tick 15: 0.5 km / 6.5 m/s (+5s, 10s since full >= 9s, > 35 m) -> settled full main -> 4x (3)!
        #    - Tick 16: 0.03 km (30 m <= 35 m) / 6.5 m/s (+5s) -> final <= 5s touchdown -> 1x (0)!
        #    - Tick 17: splashed!
        replay = [
            (18200.0, 973.0, -450.0, "stowed", "stowed", "flying", 4.0),
            (4800.0, 410.0, -250.0, "stowed", "stowed", "flying", 4.0),
            (4500.0, 320.0, -200.0, "stowed", "stowed", "flying", 4.0),
            (4300.0, 180.0, -140.0, "semi_deployed", "stowed", "flying", 4.0),
            (3900.0, 120.0, -120.0, "semi_deployed", "stowed", "flying", 4.0),
            (2900.0, 110.0, -110.0, "semi_deployed", "stowed", "flying", 4.0),
            (2500.0, 90.0, -90.0, "deployed", "stowed", "flying", 5.0),
            (2400.0, 45.0, -45.0, "deployed", "stowed", "flying", 5.0),
            (2300.0, 40.0, -40.0, "deployed", "stowed", "flying", 4.0),
            (2100.0, 40.0, -40.0, "deployed", "stowed", "flying", 4.0),
            (1950.0, 40.0, -40.0, "deployed", "stowed", "flying", 4.0),
            (1750.0, 30.0, -30.0, "cut", "semi_deployed", "flying", 4.0),
            (1200.0, 25.0, -25.0, "cut", "semi_deployed", "flying", 4.0),
            (1000.0, 20.0, -20.0, "cut", "deployed", "flying", 5.0),
            (900.0, 6.5, -6.5, "cut", "deployed", "flying", 5.0),
            (500.0, 6.5, -6.5, "cut", "deployed", "flying", 5.0),
            (30.0, 6.5, -6.5, "cut", "deployed", "flying", 4.0),
            (0.0, 0.0, 0.0, "cut", "cut", "splashed", 1.0),
        ]
        ctx = _make_ctx()
        ctx.vessel.orbit.body.name = "Kerbin"
        ctx.vessel.orbit.body.has_atmosphere = True
        ctx.vessel.orbit.body.atmosphere_depth = 70_000.0
        ctx.vessel.orbit.body.reference_frame = "srf"

        idx = {"i": 0}
        clock = {"t": 100.0}
        actions: list[tuple[str, str, int]] = []
        warp_by_tick: dict[int, int] = {}
        cur_p = {"p": 0}
        main_override: dict[str, str | None] = {"state": None}

        drogue = self._make_prs_chute("oops-prs-radial-1", role_id="Drogue", deploy_altitude=2500.0)
        main = self._make_prs_chute("oops-prs-inline-125", role_id="Main", deploy_altitude=1000.0)

        def _bind_r(chute, col: int, label: str, *, use_ov: bool = False) -> None:
            class _StR:
                @property
                def name(self) -> str:
                    if use_ov and main_override["state"] is not None:
                        return main_override["state"]
                    return replay[min(idx["i"], len(replay) - 1)][col]

                def __eq__(self, other: object) -> bool:
                    return self.name == other

            chute.state = _StR()
            chute.arm.side_effect = lambda: (setattr(chute, "armed", True), actions.append(("arm", label, idx["i"])))
            chute.cut.side_effect = lambda: actions.append(("cut", label, idx["i"]))

        _bind_r(drogue, 3, "drogue")
        _bind_r(main, 4, "main", use_ov=True)
        ctx.vessel.parts.parachutes = [drogue, main]

        class _SitR:
            @property
            def name(self) -> str:
                return replay[min(idx["i"], len(replay) - 1)][5]

        ctx.vessel.situation = _SitR()
        ctx.vessel.flight.side_effect = lambda _rf=None: SimpleNamespace(
            mean_altitude=replay[min(idx["i"], len(replay) - 1)][0],
            surface_altitude=replay[min(idx["i"], len(replay) - 1)][0],
            speed=replay[min(idx["i"], len(replay) - 1)][1],
            vertical_speed=replay[min(idx["i"], len(replay) - 1)][2],
        )

        def _sleep_r(dt: float) -> None:
            if dt <= reentry._MAIN_DEPLOY_POLL_S + 1e-6:
                clock["t"] += dt
                if main.armed:
                    main_override["state"] = "semi_deployed"
                return
            warp_by_tick[idx["i"]] = cur_p["p"]
            dt_step = replay[min(idx["i"], len(replay) - 1)][6]
            main_override["state"] = None
            idx["i"] += 1
            clock["t"] += dt_step

        with (
            patch("fsw.reentry.warp.hold", side_effect=lambda _c, rails=0, physics=0: cur_p.__setitem__("p", physics)),
            patch("fsw.reentry.warp.stop", side_effect=lambda _c: cur_p.__setitem__("p", 0)),
            patch("fsw.reentry.time.sleep", side_effect=_sleep_r),
            patch("fsw.reentry.time.monotonic", side_effect=lambda: clock["t"]),
        ):
            reentry.reenter_and_land(ctx, collect_science=False, arm_chutes_alt_km=5.0)

        self.assertEqual(actions, [("arm", "drogue", 2), ("arm", "main", 10), ("cut", "drogue", 10)])
        self.assertEqual(warp_by_tick[3], 0)   # semi drogue pop-out -> 1x
        self.assertEqual(warp_by_tick[4], 2)   # settled semi drogue -> 3x
        self.assertEqual(warp_by_tick[5], 0)   # approaching drogue full deploy -> 1x
        self.assertEqual(warp_by_tick[6], 0)   # drogue full deploy transition -> 1x
        self.assertEqual(warp_by_tick[7], 0)   # drogue full inflation (5s < 9s) -> 1x
        self.assertEqual(warp_by_tick[8], 3)   # settled full drogue (10s >= 9s) -> 4x
        self.assertEqual(warp_by_tick[9], 0)   # approaching main arm (2.1 <= 2.15 km) -> 1x
        self.assertEqual(warp_by_tick[10], 0)  # main arm & drogue cut -> 1x
        self.assertEqual(warp_by_tick[11], 3)  # settled semi main -> 4x
        self.assertEqual(warp_by_tick[12], 0)  # approaching main full deploy (1200 <= 1250 m) -> 1x
        self.assertEqual(warp_by_tick[13], 0)  # main full deploy transition -> 1x
        self.assertEqual(warp_by_tick[14], 0)  # main full inflation (5s < 9s) -> 1x
        self.assertEqual(warp_by_tick[15], 3)  # settled full main -> 4x
        self.assertEqual(warp_by_tick[16], 0)  # final <= 5s touchdown (30 m <= 35 m) -> 1x

        # 2. Heavy recoverable booster fallback (Kronos 2 / Titan 2): still 410 m/s at 4.5 km -> holds,
        #    then arms drogues via <= 3500 m / <= 450 m/s fallback at 3.4 km; adapts to 1200 m / 500 m live deploy_altitude!
        booster_steps = [
            (4500.0, 410.0, -300.0, "stowed", "stowed", "flying"),        # 0: > 350 m/s & > 3500 m -> hold
            (3400.0, 410.0, -280.0, "stowed", "stowed", "flying"),        # 1: <= 3500 m & <= 450 m/s -> arm drogue!
            (2800.0, 150.0, -120.0, "semi_deployed", "stowed", "flying"), # 2: pop-out -> 1x
            (2200.0, 100.0, -80.0, "semi_deployed", "stowed", "flying"),  # 3: > 1200 + 320 = 1520 m -> 3x!
            (1450.0, 80.0, -80.0, "semi_deployed", "stowed", "flying"),   # 4: <= 1520 m -> 1x (uses live 1200 m!)
            (0.0, 0.0, 0.0, "cut", "cut", "landed"),                      # 5: landed
        ]
        idx_b = {"i": 0}
        clock_b = {"t": 100.0}
        actions_b: list[tuple[str, str, int]] = []
        warp_b: dict[int, int] = {}
        cur_pb = {"p": 0}
        b_drogue = self._make_prs_chute("oops-prs-radial-2", role_id="Drogue", deploy_altitude=1200.0)
        b_main = self._make_prs_chute("oops-prs-radial-2", role_id="Main", deploy_altitude=500.0)

        def _bind_b(chute, col: int, label: str) -> None:
            class _StB:
                @property
                def name(self) -> str:
                    return booster_steps[min(idx_b["i"], len(booster_steps) - 1)][col]

                def __eq__(self, other: object) -> bool:
                    return self.name == other

            chute.state = _StB()
            chute.arm.side_effect = lambda: (setattr(chute, "armed", True), actions_b.append(("arm", label, idx_b["i"])))

        _bind_b(b_drogue, 3, "drogue")
        _bind_b(b_main, 4, "main")
        ctx.vessel.parts.parachutes = [b_drogue, b_main]

        class _SitB:
            @property
            def name(self) -> str:
                return booster_steps[min(idx_b["i"], len(booster_steps) - 1)][5]

        ctx.vessel.situation = _SitB()
        ctx.vessel.flight.side_effect = lambda _rf=None: SimpleNamespace(
            mean_altitude=booster_steps[min(idx_b["i"], len(booster_steps) - 1)][0],
            surface_altitude=booster_steps[min(idx_b["i"], len(booster_steps) - 1)][0],
            speed=booster_steps[min(idx_b["i"], len(booster_steps) - 1)][1],
            vertical_speed=booster_steps[min(idx_b["i"], len(booster_steps) - 1)][2],
        )

        def _sleep_b(dt: float) -> None:
            if dt <= reentry._MAIN_DEPLOY_POLL_S + 1e-6:
                clock_b["t"] += dt
                return
            warp_b[idx_b["i"]] = cur_pb["p"]
            idx_b["i"] += 1
            clock_b["t"] += 4.0

        with (
            patch("fsw.reentry.warp.hold", side_effect=lambda _c, rails=0, physics=0: cur_pb.__setitem__("p", physics)),
            patch("fsw.reentry.warp.stop", side_effect=lambda _c: cur_pb.__setitem__("p", 0)),
            patch("fsw.reentry.time.sleep", side_effect=_sleep_b),
            patch("fsw.reentry.time.monotonic", side_effect=lambda: clock_b["t"]),
        ):
            reentry.reenter_and_land(ctx, collect_science=False, arm_chutes_alt_km=5.0)

        self.assertEqual(actions_b, [("arm", "drogue", 1), ("arm", "main", 4)])
        self.assertEqual(warp_b[2], 0)
        self.assertEqual(warp_b[3], 2)  # 2200 m > 1200 + 320 m -> 3x (live 1200 m drogue alt, not 2500 m fallback!)
        self.assertEqual(warp_b[4], 0)  # 1450 m <= 1520 m -> 1x!


if __name__ == "__main__":
    unittest.main()
