"""Unit tests and flight-log replays for `fsw/reentry_guidance.py`."""

from __future__ import annotations

import math
from types import SimpleNamespace
import unittest
from unittest.mock import MagicMock

from fsw.reentry import _are_legs_deployed, deploy_landing_legs
from fsw.reentry_guidance import (
    ReentryGuidanceConfig,
    ReentryGuidanceController,
    ReentryTelemetry,
    compute_aero_offsets,
    filter_impact_error,
    retrograde_surface_attitude,
    select_chute_physics_warp,
    should_arm_drogue_chutes,
    should_deploy_airbrakes,
    should_hold_1x_thermal_warp,
)


class TestReentryGuidancePrimitives(unittest.TestCase):
    def test_filter_impact_error_smoothing_and_longitude_wraparound(self) -> None:
        # First sample initializes directly to raw error.
        e0, n0 = filter_impact_error(None, None, -0.05, -73.6, -0.05, -74.6, alpha=0.25)
        self.assertAlmostEqual(e0, 1.0, places=6)
        self.assertAlmostEqual(n0, 0.0, places=6)

        # Second sample smooths by alpha = 0.25.
        e1, n1 = filter_impact_error(e0, n0, 0.35, -72.6, -0.05, -74.6, alpha=0.25)
        self.assertAlmostEqual(e1, 1.25, places=6)
        self.assertAlmostEqual(n1, 0.10, places=6)

        # Antimeridian wraparound (+179.9 deg vs target -179.9 deg = -0.2 deg west).
        ew0, _ = filter_impact_error(None, None, 0.0, 179.9, 0.0, -179.9, alpha=0.25)
        self.assertAlmostEqual(ew0, -0.2, places=6)
        # Moving across 180 deg to -179.7 deg (+0.2 deg east) smooths smoothly across 0, not +-360.
        ew1, _ = filter_impact_error(ew0, 0.0, 0.0, -179.7, 0.0, -179.9, alpha=0.25)
        self.assertAlmostEqual(ew1, -0.1, places=6)

    def test_compute_aero_offsets_signs_deadband_and_3d_cone_clamp(self) -> None:
        # Overshoot east (+0.5 deg) -> positive nose-up pitch (shortens range).
        p_over, y_zero = compute_aero_offsets(0.5, 0.0)
        self.assertGreater(p_over, 0.0)
        self.assertEqual(y_zero, 0.0)

        # Undershoot west (-0.5 deg) -> negative nose-down pitch (extends range).
        p_under, _ = compute_aero_offsets(-0.5, 0.0)
        self.assertLess(p_under, 0.0)
        self.assertAlmostEqual(p_over, -p_under, places=6)

        # North/south crossrange signs match symmetry.
        _, y_north = compute_aero_offsets(0.0, 0.4)
        _, y_south = compute_aero_offsets(0.0, -0.4)
        self.assertGreater(y_north, 0.0)
        self.assertLess(y_south, 0.0)

        # Large combined pitch + yaw clamps 3D cone angle hypot(pitch, yaw) <= 15.0 deg.
        p_max, y_max = compute_aero_offsets(3.0, 3.0, max_offset_deg=15.0)
        self.assertLessEqual(math.hypot(p_max, y_max), 15.0 + 1e-6)
        self.assertAlmostEqual(math.hypot(p_max, y_max), 15.0, places=5)
        self.assertAlmostEqual(p_max, y_max, places=5)

        # Deadband suppresses tiny jitter.
        self.assertEqual(compute_aero_offsets(0.015, -0.01, deadband_deg=0.02), (0.0, 0.0))

        # Untargeted interplanetary direct return (> 30 deg away) holds pure 0 deg ballistic retrograde.
        self.assertEqual(compute_aero_offsets(120.0, 2.0, max_guidance_err_deg=30.0), (0.0, 0.0))

    def test_booster_vs_capsule_lift_sign_and_surface_attitude_match_booster_ground_truth(self) -> None:
        # Equator at 0E (+X=Up, +Y=North, +Z=East); descending eastward (v_up=-300, v_east=+400 -> retro hdg 270, pitch +36.87 deg,
        # cleanly above compute_tail_first_aero_direction's 0.35 (20.5 deg) vertical floor).
        r_bf = (620_000.0, 0.0, 0.0)
        v_bf = (-300.0, 0.0, 400.0)
        base_hdg, base_pitch = retrograde_surface_attitude(r_bf, v_bf, 0.0, 0.0)
        self.assertAlmostEqual(base_hdg, 270.0, places=4)
        self.assertAlmostEqual(base_pitch, math.degrees(math.atan2(300.0, 400.0)), places=4)

        def _dir_to_hdg_pitch(d: tuple[float, float, float]) -> tuple[float, float]:
            pitch = math.degrees(math.atan2(d[0], math.hypot(d[1], d[2])))
            hdg = math.degrees(math.atan2(d[2], d[1])) % 360.0
            return (hdg, pitch)

        # Cross-check all 4 error quadrants for booster (lift_sign=+1.0) vs capsule (lift_sign=-1.0).
        cases = [
            (+0.5, 0.0, "higher", "same"),   # East overshoot -> pitch UP
            (-0.5, 0.0, "lower", "same"),    # West undershoot -> pitch DOWN
            (0.0, +0.5, "same", "north"),    # North error -> heading toward North (> 270)
            (0.0, -0.5, "same", "south"),    # South error -> heading toward South (< 270)
        ]
        for err_e, err_n, p_cmp, h_cmp in cases:
            bp, by = compute_aero_offsets(err_e, err_n, lift_sign=+1.0)
            b_hdg, b_pitch = retrograde_surface_attitude(r_bf, v_bf, bp, by)

            cp, cy = compute_aero_offsets(err_e, err_n, lift_sign=-1.0)
            c_hdg, c_pitch = retrograde_surface_attitude(r_bf, v_bf, cp, cy)
            self.assertAlmostEqual(cp, -bp, places=6)
            self.assertAlmostEqual(cy, -by, places=6)

            if p_cmp == "higher":
                self.assertGreater(b_pitch, base_pitch)
                self.assertLess(c_pitch, base_pitch)
            elif p_cmp == "lower":
                self.assertLess(b_pitch, base_pitch)
                self.assertGreater(c_pitch, base_pitch)
            if h_cmp == "north":
                self.assertGreater(b_hdg, base_hdg)
                self.assertLess(c_hdg, base_hdg)
            elif h_cmp == "south":
                self.assertLess(b_hdg, base_hdg)
                self.assertGreater(c_hdg, base_hdg)

    def test_deploy_landing_legs_alr_and_stock_without_toggling_gear(self) -> None:
        gear_writes: list[bool] = []

        class _TrackedControl:
            def __init__(self) -> None:
                self._gear = True

            @property
            def gear(self) -> bool:
                return self._gear

            @gear.setter
            def gear(self, val: bool) -> None:
                gear_writes.append(bool(val))
                self._gear = bool(val)

        ev_dep = MagicMock(gui_name="Deploy Legs", active=True)
        ev_ret = MagicMock(gui_name="Retract Legs", active=False)
        ev_dep.trigger.side_effect = lambda: (setattr(ev_dep, "active", False), setattr(ev_ret, "active", True))
        ev_ret.trigger.side_effect = lambda: (setattr(ev_ret, "active", False), setattr(ev_dep, "active", True))

        alr_part = SimpleNamespace(
            name="oops-alr-500",
            modules=[SimpleNamespace(name="ModuleAnimateGeneric", event_list=[ev_dep, ev_ret])],
        )
        stock_leg_part = SimpleNamespace(name="KRE-FalconLeg-L", modules=[])
        stock_leg = SimpleNamespace(part=stock_leg_part, deployable=True, deployed=False)

        vessel = SimpleNamespace(
            control=_TrackedControl(),
            parts=SimpleNamespace(all=[alr_part, stock_leg_part], legs=[stock_leg]),
        )

        self.assertFalse(_are_legs_deployed(vessel))
        self.assertEqual(deploy_landing_legs(vessel, deployed=False), 0)
        self.assertEqual(gear_writes, [])

        self.assertEqual(deploy_landing_legs(vessel, deployed=True), 2)
        self.assertTrue(_are_legs_deployed(vessel))
        self.assertTrue(stock_leg.deployed)
        self.assertEqual(gear_writes, [])

        self.assertEqual(deploy_landing_legs(vessel, deployed=True), 0)
        self.assertEqual(deploy_landing_legs(vessel, deployed=False), 2)
        self.assertFalse(_are_legs_deployed(vessel))
        self.assertFalse(stock_leg.deployed)
        self.assertEqual(gear_writes, [])

        # Stock-only ModuleWheelDeployment legs (no oops-alr-*) also deploy/retract without touching control.gear.
        kre_only = SimpleNamespace(
            control=_TrackedControl(),
            parts=SimpleNamespace(all=[stock_leg_part], legs=[stock_leg]),
        )
        self.assertFalse(_are_legs_deployed(kre_only))
        self.assertEqual(deploy_landing_legs(kre_only, deployed=True), 1)
        self.assertTrue(_are_legs_deployed(kre_only))
        self.assertEqual(gear_writes, [])

    def test_should_deploy_airbrakes_thermal_mach_and_undershoot_gates(self) -> None:
        # Nominal overshoot below Mach 2.0 & skin < 1050 K -> deploy.
        self.assertTrue(should_deploy_airbrakes(0.10, mach=1.5, max_skin_temp_k=850.0))

        # Below 0.05 deg threshold when currently stowed -> stay stowed.
        self.assertFalse(should_deploy_airbrakes(0.04, mach=1.5, max_skin_temp_k=850.0, currently_deployed=False))
        # Hysteresis holds deployed between 0.0 and 0.05 deg, then stows at <= 0.0 deg.
        self.assertTrue(should_deploy_airbrakes(0.03, mach=1.5, max_skin_temp_k=850.0, currently_deployed=True))
        self.assertFalse(should_deploy_airbrakes(0.0, mach=1.5, max_skin_temp_k=850.0, currently_deployed=True))
        self.assertFalse(should_deploy_airbrakes(-0.15, mach=1.5, max_skin_temp_k=850.0, currently_deployed=True))

        # Above Mach 2.0 gate -> stow even with big overshoot.
        self.assertFalse(should_deploy_airbrakes(1.5, mach=2.0, max_skin_temp_k=700.0, currently_deployed=True))
        self.assertFalse(should_deploy_airbrakes(1.5, mach=2.5, max_skin_temp_k=700.0, currently_deployed=False))

        # Above 1050 K skin temp gate -> stow even subsonic.
        self.assertFalse(should_deploy_airbrakes(1.5, mach=1.2, max_skin_temp_k=1050.0, currently_deployed=True))
        self.assertFalse(should_deploy_airbrakes(1.5, mach=1.2, max_skin_temp_k=1120.0, currently_deployed=False))

        # Missing Trajectories error -> safe stow.
        self.assertFalse(should_deploy_airbrakes(None, mach=1.2, max_skin_temp_k=500.0, currently_deployed=True))

    def test_should_hold_1x_thermal_warp_and_controller_900k_dense_atmo_gates(self) -> None:
        # Kerbin (1 atm): 900 K or below allows warp; > 900 K forces 1x.
        self.assertFalse(
            should_hold_1x_thermal_warp(alt_km=40.0, atmo_depth_km=70.0, max_skin_temp_k=900.0, surface_pressure_atm=1.0)
        )
        self.assertTrue(
            should_hold_1x_thermal_warp(alt_km=40.0, atmo_depth_km=70.0, max_skin_temp_k=901.0, surface_pressure_atm=1.0)
        )
        # Eve (5 atm > 1.5 atm): below 0.85 * 90 = 76.5 km forces 1x even when cool; above 76.5 km & cool allows warp.
        self.assertFalse(
            should_hold_1x_thermal_warp(alt_km=80.0, atmo_depth_km=90.0, max_skin_temp_k=600.0, surface_pressure_atm=5.0)
        )
        self.assertTrue(
            should_hold_1x_thermal_warp(alt_km=76.0, atmo_depth_km=90.0, max_skin_temp_k=400.0, surface_pressure_atm=5.0)
        )

        # ReentryGuidanceController drops max_physics_warp to 0 when skin > 900 K in aero_guided and exo_coast.
        ctrl = ReentryGuidanceController(
            ReentryGuidanceConfig(
                target_lat_deg=-0.05,
                target_lon_deg=-74.6,
                atmo_depth_km=90.0,
                surface_pressure_atm=5.0,
                max_slew_deg_per_s=100.0,
            )
        )
        cmd_exo_cool = ctrl.step(
            ReentryTelemetry(alt_km=80.0, speed_ms=3100.0, mach=9.0, max_skin_temp_k=500.0)
        )
        self.assertEqual(cmd_exo_cool.max_physics_warp, 3)
        cmd_exo_dense = ctrl.step(
            ReentryTelemetry(alt_km=70.0, speed_ms=2900.0, mach=8.5, max_skin_temp_k=500.0)
        )
        self.assertEqual(cmd_exo_dense.max_physics_warp, 0)
        cmd_hot = ctrl.step(
            ReentryTelemetry(
                alt_km=45.0,
                speed_ms=2100.0,
                mach=6.0,
                max_skin_temp_k=950.0,
                impact_lat_deg=-0.05,
                impact_lon_deg=-74.6,
            )
        )
        self.assertEqual(cmd_hot.max_physics_warp, 0)

    def test_select_chute_physics_warp_phased_schedule_and_5s_touchdown_drop(self) -> None:
        # Phase 1: Semi-deployed drogues (mains pending) -> 1x pop-out settle (<3s), 3x (2) above
        # drogue_deploy_alt_m + max(250, 4*|vspd|), then 1x approaching drogue full deploy.
        self.assertEqual(
            select_chute_physics_warp(
                any_semi=True,
                all_full=False,
                any_drogue_semi=True,
                vspd_ms=-120.0,
                radar_m=4200.0,
                eta_ground_s=35.0,
                next_semi_deploy_alt_m=2500.0,
                drogue_deploy_alt_m=2500.0,
                time_since_semi_s=2.0,
                time_since_full_s=999.0,
                mains_pending=True,
            ),
            0,
        )
        self.assertEqual(
            select_chute_physics_warp(
                any_semi=True,
                all_full=False,
                any_drogue_semi=True,
                vspd_ms=-120.0,
                radar_m=4000.0,  # > 2500 + 4*120 = 2980 m
                eta_ground_s=33.0,
                next_semi_deploy_alt_m=2500.0,
                drogue_deploy_alt_m=2500.0,
                time_since_semi_s=4.0,
                time_since_full_s=999.0,
                mains_pending=True,
            ),
            2,
        )
        # Approaching drogue full deploy (2950 m <= 2500 + 4*120 = 2980 m) -> drops to 1x!
        self.assertEqual(
            select_chute_physics_warp(
                any_semi=True,
                all_full=False,
                any_drogue_semi=True,
                vspd_ms=-120.0,
                radar_m=2950.0,
                eta_ground_s=24.5,
                next_semi_deploy_alt_m=2500.0,
                drogue_deploy_alt_m=2500.0,
                time_since_semi_s=10.0,
                time_since_full_s=999.0,
                mains_pending=True,
            ),
            0,
        )

        # Phase 2: Fully deployed drogues (mains pending) -> 1x during 9s full inflation settle,
        # 4x (3) once settled above main_arm_alt_km+0.15 & fallback+150, then 1x approaching main arm/cut.
        self.assertEqual(
            select_chute_physics_warp(
                any_semi=False,
                all_full=False,
                all_drogues_full=True,
                vspd_ms=-45.0,
                alt_km=2.8,
                radar_m=2800.0,
                eta_ground_s=62.0,
                next_semi_deploy_alt_m=0.0,
                time_since_semi_s=999.0,
                time_since_full_s=6.0,  # < 9s full inflation settle
                mains_pending=True,
                main_arm_alt_km=2.0,
                main_fallback_radar_m=1500.0,
            ),
            0,
        )
        self.assertEqual(
            select_chute_physics_warp(
                any_semi=False,
                all_full=False,
                all_drogues_full=True,
                vspd_ms=-45.0,
                alt_km=2.4,  # > 2.15 km
                radar_m=2400.0,  # > 1650 m
                eta_ground_s=53.0,
                next_semi_deploy_alt_m=0.0,
                time_since_semi_s=999.0,
                time_since_full_s=10.0,
                mains_pending=True,
                main_arm_alt_km=2.0,
                main_fallback_radar_m=1500.0,
            ),
            3,
        )
        # Approaching main arm altitude (2.15 km <= 2.0 + 0.15) -> drops to 1x!
        self.assertEqual(
            select_chute_physics_warp(
                any_semi=False,
                all_full=False,
                all_drogues_full=True,
                vspd_ms=-45.0,
                alt_km=2.15,
                radar_m=2150.0,
                eta_ground_s=48.0,
                next_semi_deploy_alt_m=0.0,
                time_since_semi_s=999.0,
                time_since_full_s=15.0,
                mains_pending=True,
                main_arm_alt_km=2.0,
                main_fallback_radar_m=1500.0,
            ),
            0,
        )
        # High terrain approaching fallback main arm (alt_km 2.6 > 2.15, but radar 1640 <= 1500+150) -> 1x!
        self.assertEqual(
            select_chute_physics_warp(
                any_semi=False,
                all_full=False,
                all_drogues_full=True,
                vspd_ms=-45.0,
                alt_km=2.6,
                radar_m=1640.0,
                eta_ground_s=36.0,
                next_semi_deploy_alt_m=0.0,
                time_since_semi_s=999.0,
                time_since_full_s=15.0,
                mains_pending=True,
                main_arm_alt_km=2.0,
                main_fallback_radar_m=1500.0,
            ),
            0,
        )
        # Main armed and awaiting pop-out before drogue cut -> strictly 1x!
        self.assertEqual(
            select_chute_physics_warp(
                any_semi=False,
                all_full=False,
                all_drogues_full=True,
                vspd_ms=-45.0,
                alt_km=2.4,
                radar_m=2400.0,
                eta_ground_s=53.0,
                next_semi_deploy_alt_m=0.0,
                time_since_semi_s=999.0,
                time_since_full_s=15.0,
                mains_pending=False,
                awaiting_main_deploy=True,
            ),
            0,
        )

        # Phase 3: Semi-deployed mains (mains_pending=False) -> 1x pop-out (<3s), 4x (3) above
        # main_deploy_alt_m + max(250, 4*|vspd|), then 1x approaching main full deploy!
        self.assertEqual(
            select_chute_physics_warp(
                any_semi=True,
                all_full=False,
                any_drogue_semi=False,
                vspd_ms=-30.0,
                radar_m=1750.0,  # > 1000 + 250 = 1250 m
                eta_ground_s=58.0,
                next_semi_deploy_alt_m=1000.0,
                main_deploy_alt_m=1000.0,
                time_since_semi_s=2.0,
                time_since_full_s=999.0,
            ),
            0,
        )
        self.assertEqual(
            select_chute_physics_warp(
                any_semi=True,
                all_full=False,
                any_drogue_semi=False,
                vspd_ms=-30.0,
                radar_m=1750.0,
                eta_ground_s=58.0,
                next_semi_deploy_alt_m=1000.0,
                main_deploy_alt_m=1000.0,
                time_since_semi_s=4.0,
                time_since_full_s=999.0,
            ),
            3,
        )
        # Approaching main opening (1240 m <= 1000 + 250 = 1250 m, or Kronos 2 720 m <= 500 + 250 = 750 m) -> 1x!
        self.assertEqual(
            select_chute_physics_warp(
                any_semi=True,
                all_full=False,
                any_drogue_semi=False,
                vspd_ms=-13.0,
                radar_m=720.0,
                eta_ground_s=55.0,
                next_semi_deploy_alt_m=500.0,
                main_deploy_alt_m=500.0,
                time_since_semi_s=30.0,
                time_since_full_s=15.0,
            ),
            0,
        )

        # Phase 4: Fully deployed mains -> 1x during 9s full inflation settle, then 4x (3) until <= 5s touchdown!
        self.assertEqual(
            select_chute_physics_warp(
                any_semi=False,
                all_full=True,
                vspd_ms=-6.0,
                radar_m=800.0,
                eta_ground_s=133.0,
                next_semi_deploy_alt_m=0.0,
                time_since_semi_s=999.0,
                time_since_full_s=8.5,
            ),
            0,
        )
        self.assertEqual(
            select_chute_physics_warp(
                any_semi=False,
                all_full=True,
                vspd_ms=-5.5,
                radar_m=140.0,  # > max(35, 27.5) and ETA 25.5 s > 5 s -> stays 4x!
                eta_ground_s=25.5,
                next_semi_deploy_alt_m=0.0,
                time_since_semi_s=999.0,
                time_since_full_s=10.0,
            ),
            3,
        )
        # Fast descent 5s touchdown drop: at -10 m/s, 55 m (5.5s) -> 4x; 50 m (5.0s) -> 1x!
        self.assertEqual(
            select_chute_physics_warp(
                any_semi=False,
                all_full=True,
                vspd_ms=-10.0,
                radar_m=55.0,
                eta_ground_s=5.5,
                next_semi_deploy_alt_m=0.0,
                time_since_semi_s=999.0,
                time_since_full_s=20.0,
            ),
            3,
        )
        self.assertEqual(
            select_chute_physics_warp(
                any_semi=False,
                all_full=True,
                vspd_ms=-10.0,
                radar_m=50.0,
                eta_ground_s=5.0,
                next_semi_deploy_alt_m=0.0,
                time_since_semi_s=999.0,
                time_since_full_s=20.0,
            ),
            0,
        )
        # Slow descent 35 m floor: at -5.0 m/s, 36 m -> 4x; 35 m -> 1x!
        self.assertEqual(
            select_chute_physics_warp(
                any_semi=False,
                all_full=True,
                vspd_ms=-5.0,
                radar_m=36.0,
                eta_ground_s=7.2,
                next_semi_deploy_alt_m=0.0,
                time_since_semi_s=999.0,
                time_since_full_s=20.0,
            ),
            3,
        )
        self.assertEqual(
            select_chute_physics_warp(
                any_semi=False,
                all_full=True,
                vspd_ms=-5.0,
                radar_m=35.0,
                eta_ground_s=7.0,
                next_semi_deploy_alt_m=0.0,
                time_since_semi_s=999.0,
                time_since_full_s=20.0,
            ),
            0,
        )
        # Legs pending below 1800 m -> drops cleanly to 1x for leg deployment.
        self.assertEqual(
            select_chute_physics_warp(
                any_semi=True,
                all_full=False,
                vspd_ms=-15.0,
                radar_m=1650.0,
                eta_ground_s=110.0,
                next_semi_deploy_alt_m=500.0,
                time_since_semi_s=15.0,
                time_since_full_s=999.0,
                legs_pending=True,
            ),
            0,
        )
        # Within 3 s after leg deploy -> holds 1x while legs finish animating.
        self.assertEqual(
            select_chute_physics_warp(
                any_semi=False,
                all_full=True,
                vspd_ms=-6.0,
                radar_m=900.0,
                eta_ground_s=150.0,
                next_semi_deploy_alt_m=0.0,
                time_since_semi_s=999.0,
                time_since_full_s=10.0,
                legs_pending=False,
                time_since_legs_s=1.5,
            ),
            0,
        )

    def test_should_arm_drogue_chutes_subsonic_gate_and_heavy_booster_fallback(self) -> None:
        # Supersonic FT-1 conditions (18.2 km / 973 m/s and 4.8 km / 420 m/s) -> MUST hold stowed!
        self.assertFalse(should_arm_drogue_chutes(alt_km=18.2, radar_m=18200.0, speed_ms=973.0))
        self.assertFalse(should_arm_drogue_chutes(alt_km=4.8, radar_m=4800.0, speed_ms=420.0))
        self.assertFalse(should_arm_drogue_chutes(alt_km=5.0, radar_m=5000.0, speed_ms=351.0))
        # Subsonic gate <= 5.0 km & <= 350 m/s -> arms drogues cleanly!
        self.assertTrue(should_arm_drogue_chutes(alt_km=5.0, radar_m=5000.0, speed_ms=350.0))
        self.assertTrue(should_arm_drogue_chutes(alt_km=4.8, radar_m=4800.0, speed_ms=310.0))
        # Low-altitude heavy-booster fallback (Kronos 2 / Titan 2): <= 3500 m radar & <= 450 m/s -> arms!
        self.assertTrue(should_arm_drogue_chutes(alt_km=3.4, radar_m=3400.0, speed_ms=420.0))
        self.assertTrue(should_arm_drogue_chutes(alt_km=5.2, radar_m=3200.0, speed_ms=440.0))
        # Still blocks above 450 m/s even at low radar altitude.
        self.assertFalse(should_arm_drogue_chutes(alt_km=3.4, radar_m=3400.0, speed_ms=460.0))


class TestReentryGuidanceStateMachine(unittest.TestCase):
    def test_binary_real_link_blackout_and_f11_replay(self) -> None:
        ctrl = ReentryGuidanceController(
            ReentryGuidanceConfig(target_lat_deg=-0.05, target_lon_deg=-74.6, max_slew_deg_per_s=100.0)
        )
        # Active aero guidance at 52 km with full signal and low skin temp.
        cmd_pre = ctrl.step(
            ReentryTelemetry(
                alt_km=52.0, speed_ms=2150.0, mach=6.5, max_skin_temp_k=650.0,
                impact_lat_deg=-0.05, impact_lon_deg=-73.6, has_control_link=True, signal_strength=0.95, crew_count=0,
            )
        )
        self.assertEqual(cmd_pre.mode, "aero_guided")
        self.assertEqual(cmd_pre.attitude_mode, "smart_ass_retrograde")
        self.assertGreater(cmd_pre.pitch_offset_deg, 10.0)

        # F11 replay: 49.9 km, Skin 1,539 K, partial signal 0.70, real link alive -> MUST stay in aero_guided!
        cmd_f11 = ctrl.step(
            ReentryTelemetry(
                alt_km=49.9, speed_ms=2140.0, mach=6.4, max_skin_temp_k=1539.0,
                impact_lat_deg=-0.05, impact_lon_deg=-73.6, has_control_link=True, signal_strength=0.70, crew_count=0,
            )
        )
        self.assertEqual(cmd_f11.mode, "aero_guided")
        self.assertEqual(cmd_f11.attitude_mode, "smart_ass_retrograde")
        self.assertGreater(cmd_f11.pitch_offset_deg, 10.0)

        # Partial signal drop (0.30) while real link is still alive -> MUST NOT pre-arm blackout_hold!
        cmd_low_sig = ctrl.step(
            ReentryTelemetry(
                alt_km=46.0, speed_ms=2100.0, mach=6.3, max_skin_temp_k=1450.0,
                impact_lat_deg=-0.05, impact_lon_deg=-73.6, has_control_link=True, signal_strength=0.30, crew_count=0,
            )
        )
        self.assertEqual(cmd_low_sig.mode, "aero_guided")
        self.assertEqual(cmd_low_sig.attitude_mode, "smart_ass_retrograde")
        self.assertGreater(cmd_low_sig.pitch_offset_deg, 10.0)

        # Real control-link loss -> enters blackout_hold immediately with stock SAS Retrograde.
        cmd_lost = ctrl.step(
            ReentryTelemetry(
                alt_km=42.0, speed_ms=2020.0, mach=6.1, max_skin_temp_k=1580.0,
                impact_lat_deg=-0.05, impact_lon_deg=-73.6, has_control_link=False, signal_strength=0.0, crew_count=0,
            )
        )
        self.assertEqual(cmd_lost.mode, "blackout_hold")
        self.assertEqual(cmd_lost.attitude_mode, "sas_retrograde")
        self.assertEqual(cmd_lost.pitch_offset_deg, 0.0)
        self.assertEqual(cmd_lost.yaw_offset_deg, 0.0)
        self.assertFalse(cmd_lost.deploy_airbrakes)
        self.assertEqual(cmd_lost.max_physics_warp, 0)

        # Real link returns -> IMMEDIATELY resumes aero_guided even while skin is still hot (> 900 K) and signal partial.
        cmd_res = ctrl.step(
            ReentryTelemetry(
                alt_km=32.0, speed_ms=1700.0, mach=5.2, max_skin_temp_k=1250.0,
                impact_lat_deg=-0.05, impact_lon_deg=-73.8, has_control_link=True, signal_strength=0.40, crew_count=0,
            )
        )
        self.assertEqual(cmd_res.mode, "aero_guided")
        self.assertEqual(cmd_res.attitude_mode, "smart_ass_retrograde")
        self.assertGreater(cmd_res.pitch_offset_deg, 0.0)

        # Untargeted direct return (err > 30 deg) keeps stock SAS Retrograde without disarming SAS at 55 km.
        ctrl_dir = ReentryGuidanceController(
            ReentryGuidanceConfig(target_lat_deg=-0.05, target_lon_deg=-66.0)
        )
        cmd_dir = ctrl_dir.step(
            ReentryTelemetry(
                alt_km=50.0, speed_ms=2500.0, mach=7.5, max_skin_temp_k=700.0,
                impact_lat_deg=0.0, impact_lon_deg=45.0, has_control_link=True, crew_count=0,
            )
        )
        self.assertEqual(cmd_dir.attitude_mode, "sas_retrograde")
        self.assertEqual(cmd_dir.pitch_offset_deg, 0.0)

        # Crewed capsule keeps closed-loop aero steering even if CommNet link drops.
        ctrl_crew = ReentryGuidanceController(
            ReentryGuidanceConfig(target_lat_deg=-0.05, target_lon_deg=-66.0, lift_sign=-1.0, max_slew_deg_per_s=100.0)
        )
        cmd_crew = ctrl_crew.step(
            ReentryTelemetry(
                alt_km=38.0, speed_ms=2000.0, mach=6.0, max_skin_temp_k=1200.0,
                impact_lat_deg=-0.05, impact_lon_deg=-65.2, has_control_link=False, crew_count=3,
            )
        )
        self.assertEqual(cmd_crew.mode, "aero_guided")
        self.assertLess(cmd_crew.pitch_offset_deg, 0.0)

    def test_booster_propulsive_trim_overshoot_only_dv_cap_alignment_and_capsule_skip(self) -> None:
        # 1. Booster overshoot trim starts > +0.20 deg, gates throttle on alignment, burns retrograde, cuts off < +0.10 deg.
        cfg = ReentryGuidanceConfig(
            target_lat_deg=-0.05, target_lon_deg=-74.6, filter_alpha=1.0, propulsive_trim_max_dv_ms=50.0
        )
        ctrl = ReentryGuidanceController(cfg)
        c0 = ctrl.step(
            ReentryTelemetry(
                alt_km=11.2, speed_ms=370.0, mach=1.15, max_skin_temp_k=460.0,
                impact_lat_deg=-0.05, impact_lon_deg=-74.15, has_engines_and_fuel=True, attitude_aligned=False,
            )
        )
        self.assertEqual(c0.mode, "propulsive_trim")
        self.assertEqual(c0.attitude_mode, "smart_ass_retrograde")
        self.assertEqual(c0.throttle, 0.0)

        c1 = ctrl.step(
            ReentryTelemetry(
                alt_km=11.0, speed_ms=360.0, mach=1.1, max_skin_temp_k=450.0,
                impact_lat_deg=-0.05, impact_lon_deg=-74.15, has_engines_and_fuel=True, attitude_aligned=True,
            )
        )
        self.assertEqual(c1.mode, "propulsive_trim")
        self.assertEqual(c1.attitude_mode, "smart_ass_retrograde")
        self.assertTrue(c1.activate_engines)
        self.assertGreater(c1.throttle, 0.2)
        self.assertEqual(c1.max_physics_warp, 0)

        # Error drops to +0.08 deg (< 0.10 deg cutoff) -> cuts throttle and shuts down engines.
        c2 = ctrl.step(
            ReentryTelemetry(
                alt_km=10.2, speed_ms=300.0, mach=0.95, max_skin_temp_k=420.0,
                impact_lat_deg=-0.05, impact_lon_deg=-74.52, has_engines_and_fuel=True, trim_dv_delta_ms=18.0,
            )
        )
        self.assertNotEqual(c2.mode, "propulsive_trim")
        self.assertEqual(c2.throttle, 0.0)
        self.assertTrue(c2.shutdown_engines)
        self.assertAlmostEqual(c2.trim_dv_used_ms, 18.0, places=4)

        # 2. 50 m/s dV cap halts trim burn even if error remains > +0.20 deg.
        ctrl_cap = ReentryGuidanceController(cfg)
        ctrl_cap.step(
            ReentryTelemetry(
                alt_km=11.5, speed_ms=400.0, mach=1.3, max_skin_temp_k=480.0,
                impact_lat_deg=-0.05, impact_lon_deg=-73.5, has_engines_and_fuel=True,
            )
        )
        c_cap = ctrl_cap.step(
            ReentryTelemetry(
                alt_km=10.5, speed_ms=340.0, mach=1.1, max_skin_temp_k=460.0,
                impact_lat_deg=-0.05, impact_lon_deg=-73.8, has_engines_and_fuel=True, trim_dv_delta_ms=52.0,
            )
        )
        self.assertNotEqual(c_cap.mode, "propulsive_trim")
        self.assertEqual(c_cap.throttle, 0.0)
        self.assertTrue(c_cap.shutdown_engines)
        # Never re-triggers on next tick even at 9.5 km with residual error.
        c_after = ctrl_cap.step(
            ReentryTelemetry(
                alt_km=9.5, speed_ms=290.0, mach=0.9, max_skin_temp_k=420.0,
                impact_lat_deg=-0.05, impact_lon_deg=-73.8, has_engines_and_fuel=True,
            )
        )
        self.assertEqual(c_after.mode, "aero_guided")
        self.assertEqual(c_after.throttle, 0.0)

        # 3. Undershoot (-0.40 deg) NEVER triggers propulsive trim or flips nose-first — stays in aero_guided with 0 throttle.
        ctrl_u = ReentryGuidanceController(cfg)
        cu = ctrl_u.step(
            ReentryTelemetry(
                alt_km=10.8, speed_ms=330.0, mach=1.0, max_skin_temp_k=430.0,
                impact_lat_deg=-0.05, impact_lon_deg=-75.0, has_engines_and_fuel=True, attitude_aligned=True,
            )
        )
        self.assertEqual(cu.mode, "aero_guided")
        self.assertEqual(cu.attitude_mode, "smart_ass_retrograde")
        self.assertFalse(cu.activate_engines)
        self.assertFalse(cu.deploy_airbrakes)
        self.assertEqual(cu.throttle, 0.0)
        self.assertLess(cu.pitch_offset_deg, 0.0)

        # 4. Capsule (propulsive_trim_max_dv_ms = 0.0) NEVER enters propulsive trim.
        ctrl_cap0 = ReentryGuidanceController(
            ReentryGuidanceConfig(
                target_lat_deg=-0.05, target_lon_deg=-66.0, filter_alpha=1.0, lift_sign=-1.0, propulsive_trim_max_dv_ms=0.0
            )
        )
        cc = ctrl_cap0.step(
            ReentryTelemetry(
                alt_km=10.5, speed_ms=320.0, mach=1.0, max_skin_temp_k=430.0,
                impact_lat_deg=-0.05, impact_lon_deg=-64.5, has_engines_and_fuel=True,
            )
        )
        self.assertEqual(cc.mode, "aero_guided")
        self.assertEqual(cc.throttle, 0.0)
        self.assertFalse(cc.activate_engines)

    def test_kronos2_f6_and_titan2_f1_closed_loop_replay_curves(self) -> None:
        def _run_replay(
            init_err_east_deg: float,
            *,
            aero_authority_deg_per_s_at_15deg: float,
            airbrake_authority_deg_per_s: float,
            trim_authority_deg_per_ms: float,
        ) -> dict:
            cfg = ReentryGuidanceConfig(
                target_lat_deg=-0.05,
                target_lon_deg=-74.6,
                propulsive_trim_max_dv_ms=50.0,
                chute_arm_alt_km=4.8,
                chute_arm_max_speed_ms=250.0,
            )
            ctrl = ReentryGuidanceController(cfg)
            err_east = init_err_east_deg
            err_north = 0.09
            dt = 0.5
            alt_km = 62.0
            seen_modes: list[str] = []
            max_cone = 0.0
            airbrakes_used = False
            trim_used = False
            engines_shutdown_alt_km: float | None = None
            chute_arm_alt_km: float | None = None
            last_trim_thr = 0.0

            # Simulate descent from 62 km down to 4.2 km (matches Kronos 2 F6 / Titan 2 F1 speed-alt profile).
            for _ in range(1200):
                # Approximate Kerbin speed/Mach/skin profile vs altitude.
                if alt_km > 35.0:
                    spd = 2180.0 - (62.0 - alt_km) * 5.0
                    vspd = -140.0
                elif alt_km > 15.0:
                    spd = 2045.0 - (35.0 - alt_km) * 65.0
                    vspd = -230.0
                elif alt_km > 8.0:
                    spd = 745.0 - (15.0 - alt_km) * 68.0
                    vspd = -210.0
                else:
                    spd = max(210.0, 269.0 - (8.0 - alt_km) * 14.0)
                    vspd = -215.0

                mach = spd / 315.0
                peak_skin = 320.0 + (1150.0 if 26.0 <= alt_km <= 42.0 else (450.0 if alt_km > 15.0 else 160.0))
                has_link = not (26.0 <= alt_km <= 44.0)
                trim_dv_step = last_trim_thr * 4.0 * dt if ctrl.trim_active else 0.0

                cmd = ctrl.step(
                    ReentryTelemetry(
                        alt_km=alt_km,
                        speed_ms=spd,
                        mach=mach,
                        max_skin_temp_k=peak_skin,
                        impact_lat_deg=cfg.target_lat_deg + err_north,
                        impact_lon_deg=cfg.target_lon_deg + err_east,
                        has_control_link=has_link,
                        crew_count=0,
                        has_engines_and_fuel=True,
                        dt_s=dt,
                        trim_dv_delta_ms=trim_dv_step,
                    )
                )
                if not seen_modes or seen_modes[-1] != cmd.mode:
                    seen_modes.append(cmd.mode)

                cone = math.hypot(cmd.pitch_offset_deg, cmd.yaw_offset_deg)
                max_cone = max(max_cone, cone)
                self.assertLessEqual(cone, 15.0 + 1e-6)
                if cmd.deploy_airbrakes:
                    self.assertLess(mach, 2.0)
                    self.assertLess(peak_skin, 1050.0)
                    airbrakes_used = True

                # Apply simplified closed-loop aerodynamic + airbrake + propulsive range response.
                if cmd.mode == "aero_guided" and 8.0 <= alt_km <= 50.0:
                    density_w = max(0.15, min(1.0, math.exp(-(alt_km - 18.0) / 14.0)))
                    err_east -= aero_authority_deg_per_s_at_15deg * (cmd.pitch_offset_deg / 15.0) * density_w * dt
                    err_north -= 0.5 * aero_authority_deg_per_s_at_15deg * (cmd.yaw_offset_deg / 15.0) * density_w * dt
                if cmd.deploy_airbrakes:
                    err_east -= airbrake_authority_deg_per_s * dt
                if cmd.mode == "propulsive_trim":
                    trim_used = True
                    last_trim_thr = cmd.throttle
                    sign = 1.0 if cmd.attitude_mode == "smart_ass_retrograde" else -1.0
                    err_east -= sign * trim_authority_deg_per_ms * (cmd.throttle * 4.0 * dt)
                else:
                    last_trim_thr = 0.0
                if cmd.shutdown_engines:
                    engines_shutdown_alt_km = alt_km
                if cmd.arm_chutes:
                    chute_arm_alt_km = alt_km
                    break

                alt_km += (vspd * dt) / 1000.0
                if alt_km < 4.2:
                    break

            return {
                "final_err_east_deg": err_east,
                "final_err_north_deg": err_north,
                "seen_modes": seen_modes,
                "max_cone": max_cone,
                "airbrakes_used": airbrakes_used,
                "trim_used": trim_used,
                "trim_dv_used_ms": ctrl.trim_dv_used_ms,
                "engines_shutdown_alt_km": engines_shutdown_alt_km,
                "chute_arm_alt_km": chute_arm_alt_km,
            }

        # Kronos 2 F6 replay (+1.0 deg E overshoot): converges cleanly onto KSC (< 0.10 deg), engines off before chute arm.
        k2 = _run_replay(
            1.0,
            aero_authority_deg_per_s_at_15deg=0.004,
            airbrake_authority_deg_per_s=0.010,
            trim_authority_deg_per_ms=0.025,
        )
        self.assertIn("blackout_hold", k2["seen_modes"])
        self.assertIn("aero_guided", k2["seen_modes"])
        self.assertTrue(k2["airbrakes_used"])
        self.assertTrue(k2["trim_used"])
        self.assertLessEqual(k2["trim_dv_used_ms"], 50.0 + 4.0)
        self.assertLess(abs(k2["final_err_east_deg"]), 0.12)
        self.assertIsNotNone(k2["engines_shutdown_alt_km"])
        self.assertIsNotNone(k2["chute_arm_alt_km"])
        self.assertGreater(k2["engines_shutdown_alt_km"], k2["chute_arm_alt_km"])
        self.assertLessEqual(k2["chute_arm_alt_km"], 4.8)

        # Titan 2 F1 replay (+5.34 deg E overshoot): sustained 15 deg aero + airbrakes + 50 m/s trim slashes miss dramatically.
        t2 = _run_replay(
            5.34,
            aero_authority_deg_per_s_at_15deg=0.040,
            airbrake_authority_deg_per_s=0.025,
            trim_authority_deg_per_ms=0.030,
        )
        self.assertIn("blackout_hold", t2["seen_modes"])
        self.assertTrue(t2["airbrakes_used"])
        self.assertTrue(t2["trim_used"])
        self.assertLessEqual(t2["trim_dv_used_ms"], 52.0)
        self.assertLess(abs(t2["final_err_east_deg"]), 0.25)
        self.assertIsNotNone(t2["engines_shutdown_alt_km"])
        self.assertIsNotNone(t2["chute_arm_alt_km"])
        self.assertGreater(t2["engines_shutdown_alt_km"], t2["chute_arm_alt_km"])

    def test_titan2_f10_propulsive_trim_replay_and_high_twr_cap_taper(self) -> None:
        # 1. Titan 2 F10 replay (+0.62 deg E at 11.8 km, high-TWR 7x Vesuvius ~250 m/s^2, 200 m/s cap):
        #    verifies smooth throttle taper as error falls and clean <= 200 m/s cutoff at < 0.10 deg E.
        cfg = ReentryGuidanceConfig(
            target_lat_deg=-0.05,
            target_lon_deg=-74.6,
            filter_alpha=1.0,
            propulsive_trim_max_dv_ms=200.0,
        )
        ctrl = ReentryGuidanceController(cfg)
        alt_km = 11.8
        err_east = 0.62
        dt = 0.15
        max_accel_ms2 = 250.0
        trim_auth_deg_per_ms = 0.0032  # ~163 m/s required to pull +0.62 deg down to < 0.10 deg
        throttles: list[float] = []
        last_thr = 0.0
        shutdown_seen = False

        for _ in range(120):
            dv_step = last_thr * max_accel_ms2 * dt
            if dv_step > 0.0:
                err_east -= trim_auth_deg_per_ms * dv_step
            cmd = ctrl.step(
                ReentryTelemetry(
                    alt_km=alt_km,
                    speed_ms=340.0,
                    mach=1.1,
                    max_skin_temp_k=440.0,
                    impact_lat_deg=-0.05,
                    impact_lon_deg=-74.6 + err_east,
                    has_control_link=True,
                    crew_count=0,
                    has_engines_and_fuel=True,
                    dt_s=dt,
                    trim_dv_delta_ms=dv_step,
                    attitude_aligned=True,
                    max_accel_ms2=max_accel_ms2,
                )
            )
            if cmd.mode == "propulsive_trim":
                throttles.append(cmd.throttle)
                last_thr = cmd.throttle
            else:
                last_thr = 0.0
                if cmd.shutdown_engines:
                    shutdown_seen = True
                    break
            alt_km -= 0.03

        self.assertTrue(shutdown_seen)
        self.assertGreater(len(throttles), 3)
        # Throttle starts strong and smoothly tapers down near the 0.10 deg cutoff.
        self.assertGreater(throttles[0], throttles[-1])
        self.assertLessEqual(throttles[-1], 0.15)
        self.assertLess(err_east, 0.10)
        self.assertGreater(err_east, 0.04)
        self.assertLessEqual(ctrl.trim_dv_used_ms, 200.0)

        # 2. High-TWR cap-limited burn (7x Vesuvius ~250 m/s^2 against 50 m/s cap, persistent overshoot):
        #    throttle smoothly tapers as remaining dV shrinks so a single tick NEVER overshoots by 50%.
        cfg_cap = ReentryGuidanceConfig(
            target_lat_deg=-0.05,
            target_lon_deg=-74.6,
            filter_alpha=1.0,
            propulsive_trim_max_dv_ms=50.0,
        )
        ctrl_cap = ReentryGuidanceController(cfg_cap)
        cap_thrs: list[float] = []
        last_thr = 0.0
        for _ in range(120):
            dv_step = last_thr * max_accel_ms2 * 0.25
            cmd = ctrl_cap.step(
                ReentryTelemetry(
                    alt_km=11.5,
                    speed_ms=360.0,
                    mach=1.15,
                    max_skin_temp_k=450.0,
                    impact_lat_deg=-0.05,
                    impact_lon_deg=-73.8,
                    has_control_link=True,
                    crew_count=0,
                    has_engines_and_fuel=True,
                    dt_s=0.25,
                    trim_dv_delta_ms=dv_step,
                    attitude_aligned=True,
                    max_accel_ms2=max_accel_ms2,
                )
            )
            if cmd.mode == "propulsive_trim":
                cap_thrs.append(cmd.throttle)
                last_thr = cmd.throttle
            else:
                if cmd.shutdown_engines:
                    break
                last_thr = 0.0

        self.assertGreater(len(cap_thrs), 3)
        self.assertLess(cap_thrs[0], 0.30)  # Never fires full throttle on 250 m/s^2 against 50 m/s cap
        self.assertGreater(cap_thrs[0], cap_thrs[-1])
        # Overshoot stays tightly bounded near 50 m/s (< 52 m/s, vs 76.7 m/s on F10).
        self.assertLessEqual(ctrl_cap.trim_dv_used_ms, 52.0)

        # 3. Budget taper also applies monotonically when max_accel_ms2 is omitted (pure guidance mode).
        ctrl_no_acc = ReentryGuidanceController(cfg_cap)
        c_full = ctrl_no_acc.step(
            ReentryTelemetry(
                alt_km=11.0, speed_ms=350.0, mach=1.1, max_skin_temp_k=450.0,
                impact_lat_deg=-0.05, impact_lon_deg=-73.8, has_engines_and_fuel=True, attitude_aligned=True,
            )
        )
        c_low_budget = ctrl_no_acc.step(
            ReentryTelemetry(
                alt_km=10.8, speed_ms=340.0, mach=1.05, max_skin_temp_k=440.0,
                impact_lat_deg=-0.05, impact_lon_deg=-73.8, has_engines_and_fuel=True, attitude_aligned=True,
                trim_dv_delta_ms=49.5,  # 0.5 m/s remaining out of 50 m/s
            )
        )
        self.assertEqual(c_full.mode, "propulsive_trim")
        self.assertEqual(c_low_budget.mode, "propulsive_trim")
        self.assertGreater(c_full.throttle, 0.9)
        self.assertLess(c_low_budget.throttle, 0.45)

        # 4. _available_trim_accel_ms2 reads restartable engines' max_thrust before tick-1 ignition.
        from types import SimpleNamespace
        from fsw.reentry import _available_trim_accel_ms2

        dry_titan = SimpleNamespace(
            mass=38_000.0,
            available_thrust=0.0,
            parts=SimpleNamespace(
                engines=[
                    SimpleNamespace(can_restart=True, max_thrust=1_350_000.0, thrust_limit=1.0)
                    for _ in range(7)
                ]
            ),
        )
        accel = _available_trim_accel_ms2(dry_titan)
        self.assertIsNotNone(accel)
        assert accel is not None
        self.assertAlmostEqual(accel, (7 * 1_350_000.0) / 38_000.0, places=2)


if __name__ == "__main__":
    unittest.main()
