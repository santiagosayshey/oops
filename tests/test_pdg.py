"""Pure-Python unit tests for `fsw/pdg.py` ZEM/ZEV powered-descent guidance and vector kinematics."""

from __future__ import annotations

import ast
import io
import logging
import math
from pathlib import Path
import subprocess
import sys
import unittest

from fsw import bodies, hopper, pdg
from fsw.recorder import FlightRecorder

KERBIN_R = 600_000.0
KERBIN_MU = 3.5316e12
KERBIN_ROT_SPEED = 2.0 * math.pi / 21_549.425
KERBIN_OMEGA: pdg.Vec3 = (0.0, -KERBIN_ROT_SPEED, 0.0)


def _latlon_to_bf(lat_deg: float, lon_deg: float, radius_m: float) -> pdg.Vec3:
    lat = math.radians(lat_deg)
    lon = math.radians(lon_deg)
    c = math.cos(lat)
    return (radius_m * c * math.cos(lon), radius_m * math.sin(lat), radius_m * c * math.sin(lon))


class TestPdgCore(unittest.TestCase):
    def test_pdg_module_is_pure_stdlib_without_krpc(self) -> None:
        pdg_path = Path(__file__).resolve().parent.parent / "fsw" / "pdg.py"
        tree = ast.parse(pdg_path.read_text(encoding="utf-8"))
        imported: set[str] = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                imported.update(a.name.split(".")[0] for a in node.names)
            elif isinstance(node, ast.ImportFrom) and node.module:
                imported.add(node.module.split(".")[0])
        self.assertNotIn("krpc", imported)

        geo_path = pdg_path.parent / "geo.py"
        code = (
            "import importlib.util, sys, types\n"
            "sys.modules['krpc'] = None\n"
            "pkg = types.ModuleType('fsw')\n"
            "pkg.__path__ = []\n"
            "sys.modules['fsw'] = pkg\n"
            f"g_spec = importlib.util.spec_from_file_location('fsw.geo', {str(geo_path)!r})\n"
            "g_mod = importlib.util.module_from_spec(g_spec)\n"
            "sys.modules['fsw.geo'] = g_mod\n"
            "g_spec.loader.exec_module(g_mod)\n"
            f"p_spec = importlib.util.spec_from_file_location('fsw.pdg', {str(pdg_path)!r})\n"
            "p_mod = importlib.util.module_from_spec(p_spec)\n"
            "sys.modules['fsw.pdg'] = p_mod\n"
            "p_spec.loader.exec_module(p_mod)\n"
            "assert p_mod.norm((3.0, 4.0, 0.0)) == 5.0\n"
        )
        res = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=False)
        self.assertEqual(res.returncode, 0, msg=res.stderr)

    def test_vector_kinematics_and_hopper_reexports(self) -> None:
        self.assertEqual(pdg.add((1.0, 2.0, 3.0), (4.0, -1.0, 2.0)), (5.0, 1.0, 5.0))
        self.assertEqual(pdg.sub((5.0, 2.0, 1.0), (2.0, 2.0, 3.0)), (3.0, 0.0, -2.0))
        self.assertEqual(pdg.scale((1.0, -2.0, 3.0), 2.5), (2.5, -5.0, 7.5))
        self.assertEqual(pdg.dot((1.0, 2.0, 3.0), (4.0, 5.0, 6.0)), 32.0)
        self.assertEqual(pdg.cross((1.0, 0.0, 0.0), (0.0, 1.0, 0.0)), (0.0, 0.0, 1.0))
        self.assertAlmostEqual(pdg.norm((3.0, 4.0, 12.0)), 13.0)
        self.assertEqual(pdg.unit((0.0, 0.0, 0.0), fallback=(0.0, 0.0, 1.0)), (0.0, 0.0, 1.0))

        rot = pdg.rotate_around_omega((1.0, 0.0, 0.0), (0.0, -math.pi / 2.0, 0.0), 1.0)
        self.assertAlmostEqual(rot[0], 0.0, places=6)
        self.assertAlmostEqual(rot[1], 0.0, places=6)
        self.assertAlmostEqual(rot[2], 1.0, places=6)

        g_zero, err_big = pdg.alignment_gate((1.0, 0.0, 0.0), (0.0, 1.0, 0.0), 1.0, max_err_deg=25.0)
        self.assertEqual(g_zero, 0.0)
        self.assertAlmostEqual(err_big, 90.0, places=3)
        g_ok, err_ok = pdg.alignment_gate(
            (1.0, 0.0, 0.0),
            (math.cos(math.radians(10.0)), math.sin(math.radians(10.0)), 0.0),
            0.8,
            max_err_deg=25.0,
        )
        self.assertAlmostEqual(err_ok, 10.0, places=3)
        self.assertAlmostEqual(g_ok, 0.8 * math.cos(math.radians(10.0)) ** 2, places=6)

        self.assertIs(hopper.compute_pdg_command, pdg.compute_pdg_command)
        self.assertIs(hopper.should_start_braking, pdg.should_start_braking)
        self.assertIs(hopper.compute_terminal_command, pdg.compute_terminal_command)
        self.assertIs(hopper.predict_ballistic_impact, pdg.predict_ballistic_impact)

    def test_drag_compensation_reduces_pdg_throttle_and_delays_ignition(self) -> None:
        r_aim = (KERBIN_R + 95.0, 0.0, 0.0)
        v_aim = (-1.5, 0.0, 0.0)
        r_now = (KERBIN_R + 1_300.0, 0.0, -180.0)
        v_now = (-115.0, 0.0, 18.0)
        g_eff = pdg.effective_gravity_bf(r_now, v_now, KERBIN_MU, KERBIN_OMEGA)
        max_accel = 17.5

        cmd_def = pdg.compute_pdg_command(r_now, v_now, r_aim, v_aim, g_eff, max_accel)
        cmd_zero = pdg.compute_pdg_command(r_now, v_now, r_aim, v_aim, g_eff, max_accel, drag_accel_bf=(0.0, 0.0, 0.0))
        self.assertEqual(cmd_def, cmd_zero)

        drag_up = (3.0, 0.0, -0.4)
        _, thr_vac, _ = pdg.compute_pdg_command(r_now, v_now, r_aim, v_aim, g_eff, max_accel)
        _, thr_drag, _ = pdg.compute_pdg_command(r_now, v_now, r_aim, v_aim, g_eff, max_accel, drag_accel_bf=drag_up)
        self.assertLess(thr_drag, thr_vac)

        r_edge = (KERBIN_R + 1_220.0, 0.0, -40.0)
        v_edge = (-125.0, 0.0, 5.0)
        ig_vac, _, prev_vac, _, _ = pdg.should_start_braking(
            r_edge, v_edge, r_aim, v_aim, KERBIN_MU, KERBIN_OMEGA, max_accel
        )
        ig_drag, _, prev_drag, _, _ = pdg.should_start_braking(
            r_edge, v_edge, r_aim, v_aim, KERBIN_MU, KERBIN_OMEGA, max_accel, drag_accel_bf=(3.5, 0.0, 0.0)
        )
        self.assertTrue(ig_vac)
        self.assertLess(prev_drag, prev_vac)
        self.assertFalse(ig_drag)

    def test_terminal_command_and_alignment_gate_gimbal_floor(self) -> None:
        v_lat = (0.0, 4.0, 0.0)
        dir_airless, _ = pdg.compute_terminal_command(10.0, -2.0, v_lat, (1.0, 0.0, 0.0), 1.63, 8.0, 0.6)
        tilt_airless = math.degrees(math.acos(max(-1.0, min(1.0, pdg.dot(dir_airless, (1.0, 0.0, 0.0))))))
        self.assertAlmostEqual(tilt_airless, 10.0, delta=0.1)

        dir_vert, _ = pdg.compute_terminal_command(
            2.5, -1.5, v_lat, (1.0, 0.0, 0.0), 9.81, 20.0, 1.5, horiz_gain=0.40, max_tilt_deg=0.0
        )
        self.assertAlmostEqual(pdg.dot(dir_vert, (1.0, 0.0, 0.0)), 1.0, places=6)

        u_up = (1.0, 0.0, 0.0)
        cmd = (1.0, 0.0, 0.0)
        cur_5 = (math.cos(math.radians(5.0)), math.sin(math.radians(5.0)), 0.0)
        g5, e5 = pdg.alignment_gate(cur_5, cmd, 0.80, max_err_deg=35.0, min_gimbal_throttle=0.15, u_up=u_up)
        self.assertAlmostEqual(e5, 5.0, places=3)
        self.assertAlmostEqual(g5, 0.80 * math.cos(math.radians(5.0)), places=6)

        cur_55 = (math.cos(math.radians(55.0)), math.sin(math.radians(55.0)), 0.0)
        g55, e55 = pdg.alignment_gate(cur_55, cmd, 0.80, max_err_deg=35.0, min_gimbal_throttle=0.15, u_up=u_up)
        self.assertAlmostEqual(e55, 55.0, places=3)
        self.assertAlmostEqual(g55, 0.15, places=6)

        g_inv, _ = pdg.alignment_gate((-0.2, 0.98, 0.0), cmd, 0.80, max_err_deg=35.0, min_gimbal_throttle=0.15, u_up=u_up)
        self.assertEqual(g_inv, 0.0)

    def test_should_start_braking_tilt_clamp_and_zero_tgo_cliff(self) -> None:
        lz1 = bodies.KSC_LANDING_ZONES["lz_1"]
        r_pad = _latlon_to_bf(lz1.lat, lz1.lon, KERBIN_R + lz1.deck_alt_m)
        u_pad = pdg.unit(r_pad)
        r_aim = pdg.add(pdg.scale(u_pad, pdg.norm(r_pad) + 19.0), pdg.scale(u_pad, pdg.AIM_ALT_M))
        v_aim = pdg.scale(u_pad, -pdg.AIM_DESCENT_MS)

        r_run2 = _latlon_to_bf(-0.0624, -74.6101, KERBIN_R + 1718.0)
        u_run2 = pdg.unit(r_run2)
        miss_h = pdg.sub(r_pad, r_run2)
        miss_h = pdg.sub(miss_h, pdg.scale(u_run2, pdg.dot(miss_h, u_run2)))
        v_run2 = pdg.add(pdg.scale(u_run2, -146.0), pdg.scale(pdg.unit(miss_h), 10.0))
        drag_eff = pdg.scale(u_run2, 1.2)
        ig_unclamped, _, _, _, _ = pdg.should_start_braking(
            r_run2, v_run2, r_aim, v_aim, KERBIN_MU, KERBIN_OMEGA, 20.8, drag_accel_bf=drag_eff
        )
        ig_clamped, _, _, _, _ = pdg.should_start_braking(
            r_run2, v_run2, r_aim, v_aim, KERBIN_MU, KERBIN_OMEGA, 20.8, drag_accel_bf=drag_eff, max_tilt_deg=25.0
        )
        self.assertTrue(ig_unclamped)
        self.assertFalse(ig_clamped)

        r_ig = _latlon_to_bf(lz1.lat, lz1.lon - 0.005, KERBIN_R + lz1.deck_alt_m + 950.0)
        u_ig = pdg.unit(r_ig)
        v_ig = pdg.scale(u_ig, -140.0)
        g_ig = pdg.effective_gravity_bf(r_ig, v_ig, KERBIN_MU, KERBIN_OMEGA)
        ig_now, dir_s, _, tgo_s, _ = pdg.should_start_braking(
            r_ig, v_ig, r_aim, v_aim, KERBIN_MU, KERBIN_OMEGA, 20.8, drag_accel_bf=drag_eff, max_tilt_deg=25.0
        )
        self.assertTrue(ig_now)
        dir_p, _, tgo_p = pdg.compute_pdg_command(
            r_ig, v_ig, r_aim, v_aim, g_ig, 20.8, t_go_prev=tgo_s, drag_accel_bf=drag_eff, max_tilt_deg=25.0
        )
        self.assertLess(abs(tgo_s - tgo_p), 0.5)
        ang_diff = math.degrees(math.acos(max(-1.0, min(1.0, pdg.dot(dir_s, dir_p)))))
        self.assertLess(ang_diff, 0.5)

    def test_pdg_floor_penalty_anti_climb_and_single_headroom(self) -> None:
        r_aim = (KERBIN_R + 72.4 + 19.1 + 25.0, 0.0, 0.0)
        v_aim = (-1.5, 0.0, 0.0)
        g_vec = (-9.76, 0.0, 0.0)
        a_max = 18.6

        def _plan(h_m: float, v_ms: float, t_prev: float | None = None, amax: float = a_max):
            r = (r_aim[0] + h_m, 0.0, 0.0)
            v = (v_ms, 0.0, 0.0)
            _, thr, t_go = pdg.compute_pdg_command(r, v, r_aim, v_aim, g_vec, amax, t_go_prev=t_prev, max_tilt_deg=25.0)
            a0, a1, _, _ = pdg.pdg_eval(r, v, r_aim, v_aim, g_vec, t_go)
            return thr, t_go, pdg.pdg_min_clearance(r, v, g_vec, a0, a1, t_go, r_aim[0] - 3.0)

        thr, _, clr = _plan(28.0, -20.0, t_prev=2.6)
        self.assertGreaterEqual(clr, -1e-6)
        self.assertGreater(thr, 0.90)
        _, t_go3, clr3 = _plan(45.7, -75.6, t_prev=9.0, amax=18.8)
        self.assertLess(t_go3, 4.0)
        self.assertGreater(clr3, -5.0)

        # Anti-climb check on interior trajectory points.
        r_run3 = (r_aim[0] + 26.0, 0.0, 0.0)
        v_run3 = (-19.6, 0.0, 2.6)
        _, thr_r3, t_go_r3 = pdg.compute_pdg_command(
            r_run3, v_run3, r_aim, v_aim, (-9.80, 0.0, 0.0), max_accel=19.8, t_go_prev=4.1, max_tilt_deg=8.0
        )
        self.assertLess(t_go_r3, 4.0)
        self.assertGreater(thr_r3, 0.80)
        a0, a1, _, _ = pdg.pdg_eval(r_run3, v_run3, r_aim, v_aim, (-9.80, 0.0, 0.0), t_go_r3)
        ga0 = pdg.add((-9.80, 0.0, 0.0), a0)
        da = pdg.sub(a1, a0)
        for frac in (0.2, 0.4, 0.6, 0.8, 0.9):
            tau = frac * t_go_r3
            vel = pdg.add(v_run3, pdg.add(pdg.scale(ga0, tau), pdg.scale(da, 0.5 * tau * tau / t_go_r3)))
            self.assertLessEqual(vel[0], 0.25)

        # Single max(over_a0, over_a1) headroom penalty.
        a_const = 0.92 * a_max
        v0 = -30.0
        h_bal = (v0 * v0 - 1.5 * 1.5) / (2.0 * (a_const - 9.80))
        _, thr_bal, _ = pdg.compute_pdg_command((r_aim[0] + h_bal, 0.0, 0.0), (v0, 0.0, 0.0), r_aim, v_aim, (-9.80, 0.0, 0.0), a_max)
        self.assertLess(thr_bal, 0.95)
        self.assertGreater(thr_bal, 0.89)

    def test_trigger_reserve_cap_lead_time_pnr_guard_and_log_recorder_hygiene(self) -> None:
        from mc.server import runner
        from tools import status

        g = 9.81
        self.assertAlmostEqual(pdg.adaptive_pdg_limits(1.9 * g, g, net_reserve_frac=0.35)[2], (1.0 + 0.65 * 0.9) / 1.9)
        self.assertAlmostEqual(pdg.adaptive_pdg_limits(1.9 * g, g)[2], 0.85)
        self.assertAlmostEqual(pdg.adaptive_pdg_limits(3.5 * g, g, net_reserve_frac=0.35)[2], pdg.SUICIDE_TRIGGER_FRAC)

        t_pnr = pdg.vertical_pnr_time_s(523.0, 82.7, 8.7, 9.4)
        self.assertGreater(t_pnr, 0.8)
        self.assertLess(t_pnr, 1.05)
        self.assertEqual(pdg.vertical_pnr_time_s(300.0, 102.5, 8.7, 9.4), 0.0)

        r_aim = (KERBIN_R + 72.4 + 19.1 + 25.0, 0.0, 0.0)
        v_aim = (-1.5, 0.0, 0.0)
        a_max = 18.58

        def _ignite(foot: float, v_ms: float, **kw) -> bool:
            r = (KERBIN_R + 72.4 + 19.1 + foot, 0.0, 0.0)
            return pdg.should_start_braking(
                r, (v_ms, 0.0, 0.0), r_aim, v_aim, KERBIN_MU, KERBIN_OMEGA, a_max,
                drag_accel_bf=(0.18, 0.0, 0.0), max_tilt_deg=25.0, **kw,
            )[0]

        self.assertFalse(_ignite(640.0, -70.0))
        self.assertTrue(_ignite(640.0, -70.0, lead_time_s=0.75, net_reserve_frac=0.35, pnr_guard_s=2.25))
        self.assertTrue(_ignite(640.0, -70.0, pnr_guard_s=2.25))

        fmt = logging.Formatter("%(asctime)s.%(msecs)03d %(levelname)-6s [%(name)s] %(message)s", datefmt="%Y-%m-%d %H:%M:%S")
        for level, name in ((logging.DEBUG, "DEBUG"), (logging.INFO, "INFO")):
            line = fmt.format(logging.LogRecord("oops.phoenix", level, __file__, 1, "tick ok", (), None))
            m = runner.LOG_LINE_RE.match(line)
            assert m is not None, line
            self.assertEqual((len(m.group(1)), m.group(2), m.group(3), m.group(4)), (8, name, "oops.phoenix", "tick ok"))
            self.assertEqual(bool(status._DEBUG_LINE_RE.match(line)), level == logging.DEBUG)

        reads = {"ut": 0, "vessel": 0}

        class _Sc:
            @property
            def ut(self) -> float:
                reads["ut"] += 1
                return 1000.4

        class _Ctx:
            sc = _Sc()

            @property
            def vessel(self):
                reads["vessel"] += 1
                raise AssertionError("vessel RPCs must not run inside min_dt_ut")

        rec = FlightRecorder("early-out test", enabled=True)
        rec._fh = io.StringIO()
        rec._last_sample_ut = 1000.0
        rec._last_sample_wall = 50.0
        rec._last_phase = "coast"
        self.assertFalse(rec.sample(_Ctx(), "coast", now_wall=50.1))
        self.assertEqual(reads, {"ut": 0, "vessel": 0})
        self.assertFalse(rec.sample(_Ctx(), "coast", now_wall=50.4))
        self.assertEqual(reads, {"ut": 1, "vessel": 0})


if __name__ == "__main__":
    unittest.main()
