"""Offline unit tests and 3-DOF atmospheric closed-loop simulations for `fsw/pdg.py` and `fsw/booster.py`."""

from __future__ import annotations

import ast
import math
from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import MagicMock, patch

from fsw import bodies, booster, hopper, pdg, specs
from fsw.craft import Craft
from fsw.outcomes import Failed, Ok, Tipped

KERBIN_R = 600_000.0
KERBIN_MU = 3.5316e12
KERBIN_ROT_SPEED = 2.0 * math.pi / 21_549.425
KERBIN_OMEGA: pdg.Vec3 = (0.0, -KERBIN_ROT_SPEED, 0.0)
KSC_PAD_LAT = -0.097207
KSC_PAD_LON = -74.557677
KSC_PAD_ALT_M = 73.0


def _latlon_to_bf(lat_deg: float, lon_deg: float, radius_m: float) -> pdg.Vec3:
    lat = math.radians(lat_deg)
    lon = math.radians(lon_deg)
    c = math.cos(lat)
    return (radius_m * c * math.cos(lon), radius_m * math.sin(lat), radius_m * c * math.sin(lon))


def _bf_to_latlon_alt(r_bf: pdg.Vec3, radius_m: float = KERBIN_R) -> tuple[float, float, float]:
    rm = pdg.norm(r_bf)
    u = pdg.scale(r_bf, 1.0 / max(1.0, rm))
    lat = math.degrees(math.asin(max(-1.0, min(1.0, u[1]))))
    lon = math.degrees(math.atan2(u[2], u[0]))
    return lat, lon, rm - radius_m


def _make_fuji_7_cluster() -> list[SimpleNamespace]:
    """Build exact 7-engine `cryoengine-fuji-1` layout matching `VAB/Prometheus 1.craft`."""
    # Exact offsets relative to oops-alr-500 (-0.312582, 7.138229, -0.067462) in VAB/vessel frame:
    # center at (0, 0) + 6 outer on R=1.720 m hexagon rotated 45 deg.
    offsets_xz = [
        (-0.4452, +1.6614),  # eng7d (105 deg)
        (+1.2162, +1.2162),  # eng7c (45 deg)
        (+1.6614, -0.4452),  # eng7b (-15 deg)
        (+0.4452, -1.6614),  # eng7g (-75 deg)
        (-1.2162, -1.2162),  # eng7f (-135 deg)
        (-1.6614, +0.4452),  # eng7e (165 deg)
        (0.0000, 0.0000),    # center (bottom)
    ]
    engines = []
    for idx, (dx, dz) in enumerate(offsets_xz):
        part = SimpleNamespace(
            name="cryoengine-fuji-1",
            title=f"Fuji #{idx}",
            position=lambda _ref, x=dx, z=dz: (x, -15.0, z),
        )
        engines.append(
            SimpleNamespace(
                part=part,
                active=True,
                gimballed=True,
                gimbal_limit=1.0,
                max_vacuum_thrust=1_050_000.0,
                max_thrust=915_600.0,
                available_thrust=915_600.0,
            )
        )
    return engines


class TestPdgSharedMath(unittest.TestCase):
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

        # Standalone exec of fsw/pdg.py + fsw/geo.py with krpc explicitly blocked must succeed.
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

        # Prograde rotation around -Y moves +X eastward toward +Z.
        rot = pdg.rotate_around_omega((1.0, 0.0, 0.0), (0.0, -math.pi / 2.0, 0.0), 1.0)
        self.assertAlmostEqual(rot[0], 0.0, places=6)
        self.assertAlmostEqual(rot[1], 0.0, places=6)
        self.assertAlmostEqual(rot[2], 1.0, places=6)

        # Alignment gate cuts throttle past max_err_deg and scales by cos^2 inside gate.
        g_zero, err_big = pdg.alignment_gate((1.0, 0.0, 0.0), (0.0, 1.0, 0.0), 1.0, max_err_deg=25.0)
        self.assertEqual(g_zero, 0.0)
        self.assertAlmostEqual(err_big, 90.0, places=3)
        g_ok, err_ok = pdg.alignment_gate((1.0, 0.0, 0.0), (math.cos(math.radians(10.0)), math.sin(math.radians(10.0)), 0.0), 0.8, max_err_deg=25.0)
        self.assertAlmostEqual(err_ok, 10.0, places=3)
        self.assertAlmostEqual(g_ok, 0.8 * math.cos(math.radians(10.0)) ** 2, places=6)

        # Hopper re-exports exact shared PDG symbols so zero existing callers break.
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
        max_accel = 17.5  # ~1.78 Kerbin SL TWR

        # Default drag_accel_bf=(0,0,0) matches explicit zero bit-for-bit.
        cmd_def = pdg.compute_pdg_command(r_now, v_now, r_aim, v_aim, g_eff, max_accel)
        cmd_zero = pdg.compute_pdg_command(
            r_now, v_now, r_aim, v_aim, g_eff, max_accel, drag_accel_bf=(0.0, 0.0, 0.0)
        )
        self.assertEqual(cmd_def, cmd_zero)

        # Upward aerodynamic drag opposing downward fall lowers required thrust & delays ignition.
        drag_up = (3.0, 0.0, -0.4)
        _, thr_vac, _ = pdg.compute_pdg_command(r_now, v_now, r_aim, v_aim, g_eff, max_accel)
        _, thr_drag, _ = pdg.compute_pdg_command(
            r_now, v_now, r_aim, v_aim, g_eff, max_accel, drag_accel_bf=drag_up
        )
        self.assertLess(thr_drag, thr_vac)

        # Choose altitude right on the vacuum suicide-burn edge where vacuum ignites, drag does not.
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


class TestBoosterHardwareHelpers(unittest.TestCase):
    def test_select_landing_engines_7_hex_prometheus_layout(self) -> None:
        engines = _make_fuji_7_cluster()
        vessel = SimpleNamespace(
            name="Prometheus 1",
            reference_frame="vref",
            parts=SimpleNamespace(engines=engines),
        )

        # 2 engines -> 2 diametrically opposite outer engines, zero net lateral moment.
        sel2 = booster.select_landing_engines(vessel, count=2)
        self.assertEqual(len(sel2), 2)
        self.assertEqual(sum(1 for e in engines if e.active), 2)
        pts2 = [e.part.position("vref") for e in sel2]
        cx2 = sum(p[0] for p in pts2) / 2.0
        cz2 = sum(p[2] for p in pts2) / 2.0
        self.assertLess(math.hypot(cx2, cz2), 1e-3)
        for p in pts2:
            self.assertAlmostEqual(math.hypot(p[0], p[2]), 1.72, delta=0.02)
        self.assertAlmostEqual(
            math.hypot(pts2[0][0] - pts2[1][0], pts2[0][2] - pts2[1][2]),
            3.44,
            delta=0.02,
        )

        # 3 engines -> center + 2 diametrically opposite outer engines, zero net lateral moment.
        sel3 = booster.select_landing_engines(vessel, count=3)
        self.assertEqual(len(sel3), 3)
        self.assertEqual(sum(1 for e in engines if e.active), 3)
        pts3 = [e.part.position("vref") for e in sel3]
        cx3 = sum(p[0] for p in pts3) / 3.0
        cz3 = sum(p[2] for p in pts3) / 3.0
        self.assertLess(math.hypot(cx3, cz3), 1e-3)
        radii3 = sorted(math.hypot(p[0], p[2]) for p in pts3)
        self.assertAlmostEqual(radii3[0], 0.0, delta=0.02)
        self.assertAlmostEqual(radii3[1], 1.72, delta=0.02)
        self.assertAlmostEqual(radii3[2], 1.72, delta=0.02)

        # 1 engine -> center engine; 4/5/6/7 -> zero net moment.
        for cnt in (1, 4, 5, 6, 7):
            sel = booster.select_landing_engines(vessel, count=cnt)
            self.assertEqual(len(sel), cnt)
            pts = [e.part.position("vref") for e in sel]
            self.assertLess(
                math.hypot(sum(p[0] for p in pts) / cnt, sum(p[2] for p in pts) / cnt),
                1e-3,
                msg=f"count={cnt} not symmetric",
            )

    def test_set_flaps_control_surface_and_module_fallback(self) -> None:
        # Primary ControlSurface path on forward flaps; ModuleAeroSurface fallback on aft flaps.
        cs_fwd_l = SimpleNamespace(deployed=False, deflection_override=True)
        cs_fwd_r = SimpleNamespace(deployed=False, deflection_override=False)
        p_fwd_l = SimpleNamespace(name="oops-af-500-fwd-l", control_surface=cs_fwd_l, modules=[])
        p_fwd_r = SimpleNamespace(name="oops-af-500-fwd-r", control_surface=cs_fwd_r, modules=[])

        aft_field = SimpleNamespace(name="deploy", bool_value=False)
        act_ext = SimpleNamespace(name="ActionExtend", activated=False)
        act_ret = SimpleNamespace(name="ActionRetract", activated=False)
        aft_mod = SimpleNamespace(
            name="ModuleAeroSurface",
            field_list=[aft_field],
            action_list=[act_ext, act_ret],
            event_list=[],
        )
        p_aft_l = SimpleNamespace(name="oops-af-500-aft-l", control_surface=None, modules=[aft_mod])
        p_other = SimpleNamespace(name="nflv-fueltank-5-1", control_surface=None, modules=[])

        vessel = SimpleNamespace(parts=SimpleNamespace(all=[p_fwd_l, p_fwd_r, p_aft_l, p_other]))

        # Tail-first: forward deployed, aft retracted.
        changed = booster.set_flaps(vessel, forward=True, aft=False)
        self.assertEqual(changed, 2)
        self.assertTrue(cs_fwd_l.deployed)
        self.assertFalse(cs_fwd_l.deflection_override)
        self.assertTrue(cs_fwd_r.deployed)
        self.assertFalse(act_ext.activated)

        # Belly-flop: forward stays deployed (no-op), aft deploys via ActionExtend.
        changed2 = booster.set_flaps(vessel, forward=True, aft=True)
        self.assertEqual(changed2, 1)
        self.assertTrue(act_ext.activated)

        # Stow all: forward retracts, aft retracts via ActionRetract once field reflects deployed.
        aft_field.bool_value = True
        changed3 = booster.set_flaps(vessel, forward=False, aft=False)
        self.assertEqual(changed3, 3)
        self.assertFalse(cs_fwd_l.deployed)
        self.assertFalse(cs_fwd_r.deployed)
        self.assertTrue(act_ret.activated)

    def test_deploy_landing_legs_and_measure_com_to_feet(self) -> None:
        ev_dep = MagicMock(gui_name="Deploy Legs", active=True)
        ev_ret = MagicMock(gui_name="Retract Legs", active=False)

        def _do_deploy() -> None:
            ev_dep.active = False
            ev_ret.active = True

        def _do_retract() -> None:
            ev_ret.active = False
            ev_dep.active = True

        ev_dep.trigger.side_effect = _do_deploy
        ev_ret.trigger.side_effect = _do_retract

        alr_mod = SimpleNamespace(name="ModuleAnimateGeneric", event_list=[ev_dep, ev_ret])
        alr_part = SimpleNamespace(
            name="oops-alr-500",
            modules=[alr_mod],
            bounding_box=lambda _rf: ((-2.5, -18.20, -2.5), (2.5, -13.27, 2.5)),
        )
        clamp_part = SimpleNamespace(
            name="launchClamp1",
            modules=[],
            bounding_box=lambda _rf: ((-4.0, -21.50, -4.0), (4.0, -10.0, 4.0)),
        )
        stock_leg = SimpleNamespace(deployable=True, deployed=False)

        # Mimic KSP pad spawn: vessel.control.gear starts True even while ALR-50 is stowed!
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

        vessel = SimpleNamespace(
            reference_frame="vref",
            control=_TrackedControl(),
            bounding_box=lambda _rf: SimpleNamespace(min=(-2.5, -18.20, -2.5), max=(2.5, 36.0, 2.5)),
            parts=SimpleNamespace(
                all=[alr_part, clamp_part],
                legs=[stock_leg],
                launch_clamps=[SimpleNamespace(part=clamp_part)],
            ),
        )

        # Clamped with stowed legs -> excludes clamp tower (-21.5), adds 0.78 m leg drop -> 18.98 m.
        self.assertAlmostEqual(booster.measure_com_to_feet_m(vessel), 18.20 + 0.78, places=4)

        # Calling retract while already stowed must NOT touch gear or fire any event.
        self.assertEqual(booster.deploy_landing_legs(vessel, deployed=False), 0)
        self.assertEqual(gear_writes, [])
        ev_dep.trigger.assert_not_called()
        ev_ret.trigger.assert_not_called()

        # Deploy legs -> triggers PAW Deploy Legs once and NEVER mutates vessel.control.gear.
        changes = booster.deploy_landing_legs(vessel, deployed=True)
        self.assertEqual(changes, 2)  # 1 ALR PAW + 1 stock leg
        self.assertEqual(gear_writes, [])
        self.assertTrue(stock_leg.deployed)
        ev_dep.trigger.assert_called_once()

        # Now legs are deployed (Retract Legs active) -> ALR part bounding_box includes deployed footpads (no +0.78).
        vessel.parts.launch_clamps = []
        alr_part.bounding_box = lambda _rf: ((-6.3, -18.98, -6.3), (6.3, -13.27, 6.3))
        self.assertAlmostEqual(booster.measure_com_to_feet_m(vessel), 18.98, places=4)

        # Idempotent re-deploy does zero changes and still never touches gear.
        self.assertEqual(booster.deploy_landing_legs(vessel, deployed=True), 0)
        self.assertEqual(gear_writes, [])

        # Retract legs restores stowed state strictly via PAW without touching gear.
        self.assertEqual(booster.deploy_landing_legs(vessel, deployed=False), 2)
        self.assertEqual(gear_writes, [])
        self.assertFalse(stock_leg.deployed)
        ev_ret.trigger.assert_called_once()

        # Vessel with NO oops-alr-* parts still toggles vessel.control.gear normally.
        stock_only_leg = SimpleNamespace(deployable=True, deployed=False)
        stock_vessel = SimpleNamespace(
            control=SimpleNamespace(gear=False),
            parts=SimpleNamespace(all=[], legs=[stock_only_leg]),
        )
        self.assertEqual(booster.deploy_landing_legs(stock_vessel, deployed=True), 2)
        self.assertTrue(stock_vessel.control.gear)
        self.assertTrue(stock_only_leg.deployed)

    def test_measure_com_to_feet_ignores_waterfall_38m_plume_and_vessel_bbox(self) -> None:
        ev_dep = SimpleNamespace(gui_name="Deploy Legs", active=True)
        ev_ret = SimpleNamespace(gui_name="Retract Legs", active=False)
        alr_part = SimpleNamespace(
            name="oops-alr-500",
            engine=None,
            modules=[SimpleNamespace(name="ModuleAnimateGeneric", event_list=[ev_dep, ev_ret])],
            bounding_box=lambda _rf: ((-2.5, -15.30, -2.5), (2.5, -10.37, 2.5)),
        )
        waterfall_bbox = MagicMock(return_value=((-5.0, -56.0, -5.0), (5.0, -16.0, 5.0)))
        fuji_part = SimpleNamespace(
            name="cryoengine-fuji-1",
            engine=object(),
            modules=[SimpleNamespace(name="ModuleWaterfallFX")],
            position=lambda _rf: (0.0, -17.70, 0.0),
            bounding_box=waterfall_bbox,
        )
        rcs_fx_bbox = MagicMock(return_value=((-3.0, -42.0, -3.0), (3.0, 0.0, 3.0)))
        rcs_fx_part = SimpleNamespace(
            name="nflv-rcs-aero-heavy-1",
            engine=None,
            modules=[SimpleNamespace(name="ModuleWaterfallFX")],
            bounding_box=rcs_fx_bbox,
        )
        vessel_bbox = MagicMock(return_value=SimpleNamespace(min=(-5.0, -56.7, -5.0), max=(5.0, 35.0, 5.0)))

        vessel = SimpleNamespace(
            reference_frame="vref",
            situation=SimpleNamespace(name="pre_launch"),
            orbit=SimpleNamespace(body=SimpleNamespace(reference_frame="srf")),
            flight=lambda _rf=None: SimpleNamespace(surface_altitude=21.2),
            bounding_box=vessel_bbox,
            parts=SimpleNamespace(
                all=[alr_part, fuji_part, rcs_fx_part],
                engines=[SimpleNamespace(part=fuji_part)],
                legs=[],
                launch_clamps=[],
            ),
        )

        # Stowed: nozzle floor = -17.70 - 1.50 = -19.20, plus 0.78 leg drop = 19.98 m (NOT 56.7 m!).
        com_stowed = booster.measure_com_to_feet_m(vessel)
        self.assertAlmostEqual(com_stowed, 19.98, places=3)
        vessel_bbox.assert_not_called()
        waterfall_bbox.assert_not_called()
        rcs_fx_bbox.assert_not_called()

        # Deployed: ALR bbox reports -20.10 m footpad plane -> returns 20.10 m, still ignores Waterfall & vessel bbox.
        ev_dep.active = False
        ev_ret.active = True
        alr_part.bounding_box = lambda _rf: ((-6.3, -20.10, -6.3), (6.3, -10.37, 6.3))
        com_dep = booster.measure_com_to_feet_m(vessel)
        self.assertAlmostEqual(com_dep, 20.10, places=3)
        vessel_bbox.assert_not_called()
        waterfall_bbox.assert_not_called()

        # Landed sanity check: if geometry were missing, falls back to surface_altitude rather than vessel.bounding_box.
        vessel_empty = SimpleNamespace(
            reference_frame="vref",
            situation=SimpleNamespace(name="landed"),
            orbit=SimpleNamespace(body=SimpleNamespace(reference_frame="srf")),
            flight=lambda _rf=None: SimpleNamespace(surface_altitude=19.4),
            bounding_box=vessel_bbox,
            parts=SimpleNamespace(all=[], engines=[], legs=[], launch_clamps=[]),
        )
        self.assertAlmostEqual(booster.measure_com_to_feet_m(vessel_empty), 19.4, places=3)
        vessel_bbox.assert_not_called()

    def test_boost_aoa_clamp_final_25ms_zero_horiz_and_terminal_taper(self) -> None:
        lz1 = bodies.KSC_LANDING_ZONES["lz_1"]
        r_pad = _latlon_to_bf(lz1.lat, lz1.lon, KERBIN_R + lz1.deck_alt_m)
        r_now = _latlon_to_bf(KSC_PAD_LAT, KSC_PAD_LON, KERBIN_R + 600.0)
        u_up = pdg.unit(r_now)
        # Moving upward fast (> 60 m/s) with a large lateral offset -> BOOST must clamp AoA <= 5.0 deg.
        v_fast = pdg.add(pdg.scale(u_up, 120.0), (0.0, 10.0, -15.0))
        cmd_dir, thr, _ = booster.compute_booster_hop_boost_command(
            r_now, v_fast, r_pad, KERBIN_MU, KERBIN_OMEGA, max_accel=24.0, apex_alt_m=3500.0
        )
        self.assertGreater(thr, 0.0)
        aoa_deg = math.degrees(math.acos(max(-1.0, min(1.0, pdg.dot(pdg.unit(cmd_dir), pdg.unit(v_fast))))))
        self.assertLessEqual(aoa_deg, 5.05)

        # Final < 25 m/s of BOOST: zero lateral command -> cmd_dir aligns with surface prograde (AoA ~ 0 deg).
        r_near_meco = _latlon_to_bf(KSC_PAD_LAT, KSC_PAD_LON, KERBIN_R + 1_300.0)
        u_meco = pdg.unit(r_near_meco)
        g_meco = pdg.norm(pdg.effective_gravity_bf(r_near_meco, (0.0, 0.0, 0.0), KERBIN_MU, KERBIN_OMEGA))
        h_meco = pdg.norm(r_near_meco) - pdg.norm(r_pad)
        v_req = math.sqrt(2.0 * g_meco * max(0.0, 3500.0 - h_meco))
        raw_lat = (0.0, 20.0, -35.0)
        v_lat_orth = pdg.sub(raw_lat, pdg.scale(u_meco, pdg.dot(raw_lat, u_meco)))
        v_near = pdg.add(pdg.scale(u_meco, v_req - 15.0), v_lat_orth)
        cmd_meco, thr_meco, _ = booster.compute_booster_hop_boost_command(
            r_near_meco, v_near, r_pad, KERBIN_MU, KERBIN_OMEGA, max_accel=24.0, apex_alt_m=3500.0
        )
        self.assertGreaterEqual(thr_meco, 0.25)
        aoa_meco = math.degrees(math.acos(max(-1.0, min(1.0, pdg.dot(pdg.unit(cmd_meco), pdg.unit(v_near))))))
        self.assertLess(aoa_meco, 0.1)

        # Terminal tilt taper: strictly 0 deg <= 20 m or Hspd <= 0.25 m/s; linear retro-damp <= 3 deg over 20..28 m.
        self.assertAlmostEqual(booster.compute_booster_terminal_tilt_deg(28.0, 2.0), 3.0)
        self.assertAlmostEqual(booster.compute_booster_terminal_tilt_deg(24.0, 2.0), 1.5)
        self.assertAlmostEqual(booster.compute_booster_terminal_tilt_deg(24.0, 0.20), 0.0)
        self.assertAlmostEqual(booster.compute_booster_terminal_tilt_deg(20.0, 5.0), 0.0)
        self.assertAlmostEqual(booster.compute_booster_terminal_tilt_deg(12.0, 5.0), 0.0)
        self.assertAlmostEqual(booster.compute_booster_terminal_tilt_deg(1.0, 5.0), 0.0)

        # compute_terminal_command preserves 1.6 / 10 deg defaults for airless hopper, and honors strict 0 deg tilt.
        v_lat = (0.0, 4.0, 0.0)
        dir_airless, _ = pdg.compute_terminal_command(10.0, -2.0, v_lat, (1.0, 0.0, 0.0), 1.63, 8.0, 0.6)
        tilt_airless = math.degrees(math.acos(max(-1.0, min(1.0, pdg.dot(dir_airless, (1.0, 0.0, 0.0))))))
        self.assertAlmostEqual(tilt_airless, 10.0, delta=0.1)

        dir_vert, _ = pdg.compute_terminal_command(
            2.5, -1.5, v_lat, (1.0, 0.0, 0.0), 9.81, 20.0, 1.5, horiz_gain=0.40, max_tilt_deg=0.0
        )
        self.assertAlmostEqual(pdg.dot(dir_vert, (1.0, 0.0, 0.0)), 1.0, places=6)

    def test_prometheus_spec_and_craft_wrappers(self) -> None:
        self.assertTrue(specs.PROMETHEUS_1.is_ssto)
        self.assertIsNone(specs.PROMETHEUS_1.spaceplane)
        self.assertEqual(specs.PROMETHEUS_1.control_part, "nflv-drone-core-5-1")
        self.assertEqual(specs.PROMETHEUS_1.engine_part, "cryoengine-fuji-1")
        self.assertEqual(specs.PROMETHEUS_1.engine_parent, "oops-alr-500")
        self.assertIn("oops-alr-500", specs.PROMETHEUS_1.identity_parts())
        self.assertIn("cryoengine-fuji-1", specs.PROMETHEUS_1.identity_parts())
        self.assertIn(specs.PROMETHEUS_1, specs.CANONICAL_STAGES)

        contract = specs.MissionContract(craft="VAB/Prometheus 1", stages=(specs.PROMETHEUS_1,), crew=(0, 0))
        self.assertEqual(contract.lv_stages, (specs.PROMETHEUS_1,))
        self.assertEqual(contract.payload_stages, ())

        # Resolve pads by object, key, and label.
        lz1 = bodies.KSC_LANDING_ZONES["lz_1"]
        self.assertIs(booster.resolve_landing_pad(lz1), lz1)
        self.assertIs(booster.resolve_landing_pad("lz_1"), lz1)
        self.assertIs(booster.resolve_landing_pad("KSC LZ-1"), lz1)
        with self.assertRaises(ValueError):
            booster.resolve_landing_pad("nonexistent_pad")

        # Craft thin wrappers forward arguments cleanly.
        ctx = MagicMock()
        mission = SimpleNamespace(ctx=ctx, dry_run=False)
        craft = Craft(mission)
        with patch("fsw.craft._hop_booster_to_pad", return_value=Ok("hopped")) as mock_hop:
            res_h = craft.hop_booster_to_pad("lz_1", apex_alt_m=3500.0, ascent_engines=3, landing_engines=2)
        self.assertIsInstance(res_h, Ok)
        mock_hop.assert_called_once_with(
            ctx,
            "lz_1",
            apex_alt_m=3500.0,
            ascent_engines=3,
            landing_engines=2,
            use_flaps=True,
            touchdown_speed=1.5,
            leg_deploy_alt_m=320.0,
            wait_comms=True,
        )

        with patch("fsw.craft._land_booster_at_pad", return_value=Ok("landed")) as mock_land:
            res_l = craft.land_booster_at_pad(lz1, landing_engines=2, entry_mode="tail_first")
        self.assertIsInstance(res_l, Ok)
        mock_land.assert_called_once_with(
            ctx,
            lz1,
            landing_engines=2,
            entry_mode="tail_first",
            touchdown_speed=1.5,
            leg_deploy_alt_m=320.0,
            wait_comms=True,
        )


class _Booster3DofSim:
    """Closed-loop 3-DOF atmospheric Kerbin physics harness driving `fsw/booster.py`."""

    def __init__(
        self,
        *,
        r_bf: pdg.Vec3,
        v_bf: pdg.Vec3,
        mass_kg: float = 145_000.0,
        dry_mass_kg: float = 93_170.0,
        pad: bodies.LandingPad,
        on_clamps: bool = True,
        sl_thrust_per_eng_n: float = 915_600.0,
        vac_thrust_per_eng_n: float | None = None,
        isp_s: float = 368.0,
        off_pad_alt_m: float = KSC_PAD_ALT_M,
        realistic_authority: bool = False,
        gimbal_lag_tau_s: float = 0.0,
    ) -> None:
        self.pad = pad
        self.r_bf = r_bf
        self.v_bf = v_bf
        self.dir_bf = pdg.unit(r_bf)
        self.mass_kg = mass_kg
        self.dry_mass_kg = dry_mass_kg
        self.sl_thrust_per_eng = sl_thrust_per_eng_n
        self.vac_thrust_per_eng = vac_thrust_per_eng_n if vac_thrust_per_eng_n is not None else sl_thrust_per_eng_n
        self.isp_s = isp_s
        self.off_pad_alt_m = float(off_pad_alt_m)
        self.realistic_authority = bool(realistic_authority)
        self.gimbal_lag_tau_s = max(0.0, float(gimbal_lag_tau_s))
        self.omega_body_bf: pdg.Vec3 = (0.0, 0.0, 0.0)
        self.gimbal_act_bf: pdg.Vec3 = (0.0, 0.0, 0.0)
        self.ap_tracked_dir: pdg.Vec3 = self.dir_bf
        self.touchdown_tilt_deg = 0.0
        self.ut = 10_000.0
        self.mono = 0.0
        self.max_alt_m = 0.0
        self.touchdown_speed_ms = 0.0
        self.miss_m = 9999.0
        self.clamps_released = not on_clamps
        self.legs_deployed = False
        self.sit = "pre_launch" if on_clamps else "flying"
        self.engine_counts_seen: list[int] = []
        self.flaps_seen: list[tuple[bool, bool]] = []
        self.leg_deploy_alt_seen: float | None = None

        self.engines = _make_fuji_7_cluster()
        sim = self
        for eng in self.engines:
            orig_pos = eng.part.position
            eng.part.engine = eng
            eng.part.modules = [SimpleNamespace(name="ModuleWaterfallFX")]
            eng.part.position = lambda _rf, fn=orig_pos: (fn(_rf)[0], -(sim._com_to_nozzles_m() - 1.5), fn(_rf)[2])
            eng.part.bounding_box = lambda _rf: ((-5.0, -56.0, -5.0), (5.0, -15.0, 5.0))
        # Mimic real KSP VAB defaults: flaps start stowed with pitch/yaw enabled until locked out.
        self.fwd_flaps = [
            SimpleNamespace(
                name="oops-af-500-fwd-l",
                control_surface=SimpleNamespace(
                    deployed=False,
                    deflection_override=False,
                    pitch_enabled=True,
                    yaw_enabled=True,
                    roll_enabled=False,
                ),
                modules=[],
            ),
            SimpleNamespace(
                name="oops-af-500-fwd-r",
                control_surface=SimpleNamespace(
                    deployed=False,
                    deflection_override=False,
                    pitch_enabled=True,
                    yaw_enabled=True,
                    roll_enabled=False,
                ),
                modules=[],
            ),
        ]
        self.aft_flaps = [
            SimpleNamespace(
                name="oops-af-500-aft-l",
                control_surface=SimpleNamespace(
                    deployed=False,
                    deflection_override=False,
                    pitch_enabled=True,
                    yaw_enabled=True,
                    roll_enabled=False,
                ),
                modules=[],
            ),
            SimpleNamespace(
                name="oops-af-500-aft-r",
                control_surface=SimpleNamespace(
                    deployed=False,
                    deflection_override=False,
                    pitch_enabled=True,
                    yaw_enabled=True,
                    roll_enabled=False,
                ),
                modules=[],
            ),
        ]

        self.ev_deploy = SimpleNamespace(gui_name="Deploy Legs", active=True, trigger=lambda: sim._set_legs(True))
        self.ev_retract = SimpleNamespace(gui_name="Retract Legs", active=False, trigger=lambda: sim._set_legs(False))
        self.alr_part = SimpleNamespace(
            name="oops-alr-500",
            engine=None,
            modules=[SimpleNamespace(name="ModuleAnimateGeneric", event_list=[self.ev_deploy, self.ev_retract])],
            skin_temperature=300.0,
            bounding_box=lambda _rf: (
                (-2.5, -(sim._com_to_nozzles_m() + (0.78 if sim.legs_deployed else -2.90)), -2.5),
                (2.5, 30.0, 2.5),
            ),
        )

        self.clamp_obj = SimpleNamespace(
            part=SimpleNamespace(name="launchClamp1", modules=[], skin_temperature=300.0),
            release=lambda: setattr(sim, "clamps_released", True),
        )

        self.ap = SimpleNamespace(
            reference_frame="srf",
            target_roll=float("nan"),
            target_direction=self.dir_bf,
            engaged=False,
        )

        class _Control:
            throttle = 0.0
            sas = False
            rcs = False
            sas_mode = None
            nodes: list = []

            @property
            def gear(self) -> bool:
                return sim.legs_deployed

            @gear.setter
            def gear(self, val: bool) -> None:
                sim._set_legs(bool(val))

        self.control = _Control()
        self.ctx = self._build_ctx()

    def _com_to_nozzles_m(self) -> float:
        # Realistic CoM shift as upper tanks drain (~18.5 m dry -> ~21.5 m at 145 t).
        prop_t = max(0.0, (self.mass_kg - self.dry_mass_kg) / 1000.0)
        return 18.2 + 0.06 * prop_t

    def _set_legs(self, val: bool) -> None:
        if val and not self.legs_deployed:
            self.leg_deploy_alt_seen = (pdg.norm(self.r_bf) - (KERBIN_R + self.pad.deck_alt_m)) - (self._com_to_nozzles_m() + 0.78)
        self.legs_deployed = bool(val)
        self.ev_deploy.active = not self.legs_deployed
        self.ev_retract.active = self.legs_deployed

    def _active_engine_count(self) -> int:
        return sum(1 for e in self.engines if e.active)

    def _available_thrust_n(self, pressure_atm: float | None = None) -> float:
        if self.mass_kg <= self.dry_mass_kg + 1.0:
            return 0.0
        if pressure_atm is None:
            alt_m = max(0.0, pdg.norm(self.r_bf) - KERBIN_R)
            p_atm = math.exp(-alt_m / 5600.0)
        else:
            p_atm = max(0.0, min(1.0, float(pressure_atm)))
        per_eng = self.vac_thrust_per_eng - p_atm * (self.vac_thrust_per_eng - self.sl_thrust_per_eng)
        return self._active_engine_count() * per_eng

    def _drag_accel_bf(self) -> pdg.Vec3:
        alt_m = max(0.0, pdg.norm(self.r_bf) - KERBIN_R)
        spd = pdg.norm(self.v_bf)
        if spd < 1e-4 or alt_m > 70_000.0:
            return (0.0, 0.0, 0.0)
        fwd_open = any(p.control_surface.deployed for p in self.fwd_flaps)
        aft_open = any(p.control_surface.deployed for p in self.aft_flaps)
        # Effective Cd*A/2/m scaled cleanly for stowed vs AF-50F deployed.
        cd_area = 34.0 + (28.0 if fwd_open else 0.0) + (46.0 if aft_open else 0.0)
        rho = 1.225 * math.exp(-alt_m / 5600.0)
        a_mag = 0.5 * rho * cd_area * spd * spd / max(1.0, self.mass_kg)
        # Base drag opposing velocity + mild normal aero force when descending tail-first at AoA.
        a_drag = pdg.scale(self.v_bf, -a_mag / spd)
        v_hat = pdg.scale(self.v_bf, 1.0 / spd)
        u_retro = pdg.scale(v_hat, -1.0)
        if pdg.dot(self.dir_bf, u_retro) > 0.5:
            # Component of relative wind (-v) perpendicular to body axis -> normal force pushing tail-ward.
            v_rel = pdg.scale(self.v_bf, -1.0)
            v_perp = pdg.sub(v_rel, pdg.scale(self.dir_bf, pdg.dot(v_rel, self.dir_bf)))
            a_norm = pdg.scale(v_perp, 0.25 * rho * cd_area * spd / max(1.0, self.mass_kg))
            return pdg.add(a_drag, a_norm)
        return a_drag

    def _deck_radius_here(self) -> float:
        r_pad = _latlon_to_bf(self.pad.lat, self.pad.lon, KERBIN_R + self.pad.deck_alt_m)
        u_pad = pdg.unit(r_pad)
        diff = pdg.sub(self.r_bf, r_pad)
        horiz = pdg.norm(pdg.sub(diff, pdg.scale(u_pad, pdg.dot(diff, u_pad))))
        if horiz <= self.pad.apron_radius_m:
            return KERBIN_R + self.pad.deck_alt_m
        return KERBIN_R + self.off_pad_alt_m

    def _build_ctx(self):
        sim = self

        class _Body:
            name = "Kerbin"
            equatorial_radius = KERBIN_R
            gravitational_parameter = KERBIN_MU
            rotational_speed = KERBIN_ROT_SPEED
            has_atmosphere = True
            reference_frame = "srf"

            def surface_position(self, lat: float, lon: float, _rf) -> pdg.Vec3:
                # Mimic live KSP bug: surface_height sits +2.62 m above concrete pad deck!
                return _latlon_to_bf(lat, lon, KERBIN_R + sim.pad.deck_alt_m + 2.62)

        class _Vessel:
            name = "Prometheus 1"
            reference_frame = "vref"
            surface_reference_frame = "vsrf"
            crew_count = 0
            orbit = SimpleNamespace(body=_Body(), periapsis_altitude=-500_000.0)
            comms = SimpleNamespace(can_communicate=True)
            control = sim.control
            auto_pilot = sim.ap

            @property
            def parts(self):
                return SimpleNamespace(
                    all=[
                        sim.alr_part,
                        *[e.part for e in sim.engines],
                        *sim.fwd_flaps,
                        *sim.aft_flaps,
                        *([sim.clamp_obj.part] if not sim.clamps_released else []),
                    ],
                    engines=sim.engines,
                    legs=[],
                    launch_clamps=[] if sim.clamps_released else [sim.clamp_obj],
                )

            @property
            def situation(self):
                return SimpleNamespace(name=sim.sit)

            @property
            def mass(self) -> float:
                return sim.mass_kg

            @property
            def available_thrust(self) -> float:
                return sim._available_thrust_n()

            def available_thrust_at(self, pressure_atm: float) -> float:
                return sim._available_thrust_n(pressure_atm=pressure_atm)

            @property
            def thrust(self) -> float:
                return sim._available_thrust_n() * max(0.0, min(1.0, float(sim.control.throttle)))

            def position(self, _rf) -> pdg.Vec3:
                return sim.r_bf

            def velocity(self, _rf) -> pdg.Vec3:
                return sim.v_bf

            def direction(self, _rf) -> pdg.Vec3:
                return sim.dir_bf

            def bounding_box(self, _rf):
                # Poisoned with 38 m Waterfall plume mesh — must NEVER be used by measure_com_to_feet_m!
                return SimpleNamespace(min=(-5.0, -56.7, -5.0), max=(5.0, 35.0, 5.0))

            def flight(self, _rf=None):
                lat, lon, alt_m = _bf_to_latlon_alt(sim.r_bf)
                u = pdg.unit(sim.r_bf)
                pitch = math.degrees(math.asin(max(-1.0, min(1.0, pdg.dot(sim.dir_bf, u)))))
                deck_r = sim._deck_radius_here()
                return SimpleNamespace(
                    latitude=lat,
                    longitude=lon,
                    mean_altitude=alt_m,
                    surface_altitude=max(0.0, pdg.norm(sim.r_bf) - deck_r),
                    speed=pdg.norm(sim.v_bf),
                    vertical_speed=pdg.dot(sim.v_bf, u),
                    pitch=pitch,
                    drag_acceleration=sim._drag_accel_bf(),
                )

        ctx = MagicMock()
        ctx.autowarp = False
        ctx.recorder = None
        ctx.conn.trajectories = None
        ctx.vessel = _Vessel()
        ctx.sc = SimpleNamespace(ut=self.ut, rails_warp_factor=0, physics_warp_factor=0, SASMode=SimpleNamespace(retrograde="retro"))
        return ctx

    def _step_gimbal_lag(self, dt: float) -> None:
        """Advance rotational + translational state with first-order `tau` Fuji gimbal lag & tail-wag-dog force."""
        n_sub = max(1, int(round(dt / 0.01)))
        h = dt / n_sub
        active_engs = [e for e in self.engines if e.active]
        g_lim = (
            sum(max(0.0, min(1.0, float(getattr(e, "gimbal_limit", 1.0)))) for e in active_engs) / len(active_engs)
            if active_engs
            else 1.0
        )
        max_gimbal_rad = math.radians(4.0 * g_lim)
        thr_cmd = max(0.0, min(1.0, float(self.control.throttle)))

        for _ in range(n_sub):
            b_dir = pdg.unit(self.dir_bf)
            omega = pdg.sub(self.omega_body_bf, pdg.scale(b_dir, pdg.dot(self.omega_body_bf, b_dir)))
            g_act = pdg.sub(self.gimbal_act_bf, pdg.scale(b_dir, pdg.dot(self.gimbal_act_bf, b_dir)))

            avail_n = self._available_thrust_n()
            thrust_n = avail_n * thr_cmd
            com_noz = self._com_to_nozzles_m()
            moi = 120.0 * max(1000.0, self.mass_kg)

            alt_m = max(0.0, pdg.norm(self.r_bf) - KERBIN_R)
            spd = pdg.norm(self.v_bf)
            rho = 1.225 * math.exp(-alt_m / 5600.0) if alt_m < 70_000.0 else 0.0
            q_pa = 0.5 * rho * spd * spd
            fwd_open = any(p.control_surface.deployed for p in self.fwd_flaps)

            tau_rw = 30_000.0
            tau_rcs = 600_000.0 if bool(self.control.rcs) else 0.0
            tau_aero_ctrl = min(1_200_000.0, 18.0 * q_pa * 27.0) if fwd_open else 0.0
            tau_gimbal_max = thrust_n * com_noz * math.sin(max_gimbal_rad)
            tau_avail = tau_rw + tau_rcs + tau_aero_ctrl + tau_gimbal_max
            alpha_avail = max(0.02, tau_avail / moi)

            u_ctrl: pdg.Vec3 = (0.0, 0.0, 0.0)
            if self.ap.engaged:
                raw_tgt = pdg.unit(self.ap.target_direction, fallback=b_dir)
                smooth_s = float(getattr(self.ap, "target_smoothing_time", 0.0) or 0.0)
                if smooth_s > 1e-6:
                    a_s = min(1.0, h / smooth_s)
                    self.ap_tracked_dir = pdg.unit(
                        pdg.add(pdg.scale(self.ap_tracked_dir, 1.0 - a_s), pdg.scale(raw_tgt, a_s)),
                        fallback=raw_tgt,
                    )
                else:
                    self.ap_tracked_dir = raw_tgt

                tgt = self.ap_tracked_dir
                cos_e = max(-1.0, min(1.0, pdg.dot(b_dir, tgt)))
                err_rad = math.acos(cos_e)
                err_deg = math.degrees(err_rad)
                rot_axis = pdg.unit(pdg.cross(b_dir, tgt), fallback=(0.0, 0.0, 0.0))

                max_w_cfg = getattr(self.ap, "max_angular_velocity", (1.0, 1.0, 1.0))
                max_w = float(max_w_cfg[0]) if isinstance(max_w_cfg, (tuple, list)) else float(max_w_cfg)
                atten_deg = float(getattr(self.ap, "pitch_yaw_attenuation_angle", 1.0) or 1.0)

                w_stop = math.sqrt(2.0 * (0.45 * alpha_avail) * err_rad)
                w_mag = min(max_w, w_stop)
                if err_deg < atten_deg:
                    w_mag *= err_deg / max(0.25, atten_deg)
                w_cmd = pdg.scale(rot_axis, w_mag)

                tp_cfg = getattr(self.ap, "time_to_peak", (1.0, 1.0, 1.0))
                tp = float(tp_cfg[0]) if isinstance(tp_cfg, (tuple, list)) else float(tp_cfg)
                mp_cfg = getattr(self.ap, "overshoot", (0.01, 0.01, 0.01))
                mp = max(1e-4, min(0.95, float(mp_cfg[0]) if isinstance(mp_cfg, (tuple, list)) else float(mp_cfg)))
                ln_mp = abs(math.log(mp))
                zeta = ln_mp / math.sqrt(math.pi * math.pi + ln_mp * ln_mp)
                omega_n = (math.pi / max(0.20, tp)) / max(0.15, math.sqrt(max(0.02, 1.0 - zeta * zeta)))

                alpha_des = pdg.scale(pdg.sub(w_cmd, omega), 2.0 * zeta * omega_n)
                u_raw = pdg.scale(alpha_des, 1.0 / alpha_avail)
                u_n = pdg.norm(u_raw)
                u_ctrl = pdg.scale(u_raw, 1.0 / u_n) if u_n > 1.0 else u_raw
            else:
                self.ap_tracked_dir = b_dir

            a_lag = 1.0 - math.exp(-h / max(1e-4, self.gimbal_lag_tau_s))
            g_act = pdg.add(g_act, pdg.scale(pdg.sub(u_ctrl, g_act), a_lag))
            g_n = pdg.norm(g_act)
            if g_n > 1.0:
                g_act = pdg.scale(g_act, 1.0 / g_n)

            tau_aero_pass: pdg.Vec3 = (0.0, 0.0, 0.0)
            if spd > 10.0 and q_pa > 10.0:
                u_retro = pdg.scale(self.v_bf, -1.0 / spd)
                if pdg.dot(b_dir, u_retro) > 0.2 and fwd_open:
                    tau_aero_pass = pdg.scale(pdg.cross(b_dir, u_retro), 14.0 * q_pa * 25.0)

            tau_vec = pdg.add(
                pdg.add(pdg.scale(u_ctrl, tau_rw + tau_rcs + tau_aero_ctrl), pdg.scale(g_act, tau_gimbal_max)),
                tau_aero_pass,
            )
            tau_vec = pdg.sub(tau_vec, pdg.scale(omega, 0.04 * moi))

            if not self.clamps_released or self.sit != "flying":
                self.gimbal_act_bf = g_act
                continue

            omega = pdg.add(omega, pdg.scale(tau_vec, h / moi))
            w_n = pdg.norm(omega)
            if w_n > 1e-9:
                u_w = pdg.scale(omega, 1.0 / w_n)
                dtheta = w_n * h
                b_dir = pdg.unit(
                    pdg.add(
                        pdg.scale(b_dir, math.cos(dtheta)),
                        pdg.scale(pdg.cross(u_w, b_dir), math.sin(dtheta)),
                    )
                )
            self.dir_bf = b_dir
            self.omega_body_bf = omega
            self.gimbal_act_bf = g_act

            f_lat_dir = pdg.cross(g_act, b_dir)
            f_vec = pdg.add(
                pdg.scale(b_dir, thrust_n * math.cos(max_gimbal_rad * pdg.norm(g_act))),
                pdg.scale(f_lat_dir, -thrust_n * math.sin(max_gimbal_rad)),
            )
            a_thrust = pdg.scale(f_vec, 1.0 / max(1.0, self.mass_kg))
            a_grav = pdg.effective_gravity_bf(self.r_bf, self.v_bf, KERBIN_MU, KERBIN_OMEGA)
            a_aero = self._drag_accel_bf()
            a_tot = pdg.add(pdg.add(a_grav, a_aero), a_thrust)

            self.v_bf = pdg.add(self.v_bf, pdg.scale(a_tot, h))
            self.r_bf = pdg.add(self.r_bf, pdg.scale(self.v_bf, h))
            if thrust_n > 0.0:
                mdot = thrust_n / (self.isp_s * 9.80665)
                self.mass_kg = max(self.dry_mass_kg, self.mass_kg - mdot * h)

            alt_above_pad = pdg.norm(self.r_bf) - (KERBIN_R + self.pad.deck_alt_m)
            self.max_alt_m = max(self.max_alt_m, alt_above_pad)

            com_to_feet = self._com_to_nozzles_m() + (0.78 if self.legs_deployed else 0.0)
            deck_r = self._deck_radius_here()
            u = pdg.unit(self.r_bf)
            v_up = pdg.dot(self.v_bf, u)
            if pdg.norm(self.r_bf) - com_to_feet <= deck_r and v_up < 0.0:
                self.touchdown_speed_ms = pdg.norm(self.v_bf)
                self.touchdown_tilt_deg = math.degrees(
                    math.acos(max(-1.0, min(1.0, pdg.dot(self.dir_bf, u))))
                )
                r_pad = _latlon_to_bf(self.pad.lat, self.pad.lon, KERBIN_R + self.pad.deck_alt_m)
                u_pad = pdg.unit(r_pad)
                diff = pdg.sub(self.r_bf, r_pad)
                self.miss_m = pdg.norm(pdg.sub(diff, pdg.scale(u_pad, pdg.dot(diff, u_pad))))
                self.r_bf = pdg.scale(u, deck_r + com_to_feet)
                self.v_bf = (0.0, 0.0, 0.0)
                self.sit = "landed"
                return

    def step(self, dt: float) -> None:
        self.mono += dt
        self.ut += dt
        self.ctx.sc.ut = self.ut

        # Track active engine count and flap states for test assertions.
        cnt = self._active_engine_count()
        if not self.engine_counts_seen or self.engine_counts_seen[-1] != cnt:
            self.engine_counts_seen.append(cnt)
        fstate = (
            any(p.control_surface.deployed for p in self.fwd_flaps),
            any(p.control_surface.deployed for p in self.aft_flaps),
        )
        if not self.flaps_seen or self.flaps_seen[-1] != fstate:
            self.flaps_seen.append(fstate)

        if self.gimbal_lag_tau_s > 0.0:
            self._step_gimbal_lag(dt)
            return

        # Slew body axis toward auto_pilot.target_direction.
        if self.ap.engaged:
            tgt = pdg.unit(self.ap.target_direction, fallback=self.dir_bf)
            cos_a = max(-1.0, min(1.0, pdg.dot(self.dir_bf, tgt)))
            ang = math.acos(cos_a)
            if self.realistic_authority:
                thr_now = max(0.0, min(1.0, float(self.control.throttle)))
                has_gimbal = thr_now >= 0.10 and self._available_thrust_n() > 0.0
                has_rcs = bool(self.control.rcs)
                if has_gimbal and has_rcs:
                    slew_dps = 35.0
                elif has_gimbal:
                    slew_dps = 25.0 * min(1.0, thr_now / 0.25)
                elif has_rcs:
                    slew_dps = 16.0
                else:
                    # Pure reaction wheels on a 110 t 65 m booster have negligible torque.
                    slew_dps = 0.5
            else:
                slew_dps = 25.0
            max_step = math.radians(slew_dps) * dt
            if ang <= max_step or ang < 1e-6:
                self.dir_bf = tgt
            else:
                frac = max_step / ang
                self.dir_bf = pdg.unit(pdg.add(pdg.scale(self.dir_bf, 1.0 - frac), pdg.scale(tgt, frac)))

        if not self.clamps_released:
            return

        thr = max(0.0, min(1.0, float(self.control.throttle)))
        thrust_n = self._available_thrust_n() * thr
        a_thrust = pdg.scale(self.dir_bf, thrust_n / max(1.0, self.mass_kg))
        a_grav = pdg.effective_gravity_bf(self.r_bf, self.v_bf, KERBIN_MU, KERBIN_OMEGA)
        a_aero = self._drag_accel_bf()
        a_tot = pdg.add(pdg.add(a_grav, a_aero), a_thrust)

        # Semi-implicit Euler at 20 Hz.
        self.v_bf = pdg.add(self.v_bf, pdg.scale(a_tot, dt))
        self.r_bf = pdg.add(self.r_bf, pdg.scale(self.v_bf, dt))

        if thrust_n > 0.0:
            mdot = thrust_n / (self.isp_s * 9.80665)
            self.mass_kg = max(self.dry_mass_kg, self.mass_kg - mdot * dt)

        alt_above_pad = pdg.norm(self.r_bf) - (KERBIN_R + self.pad.deck_alt_m)
        self.max_alt_m = max(self.max_alt_m, alt_above_pad)

        # Check footpad touchdown on concrete pad deck / terrain.
        com_to_feet = self._com_to_nozzles_m() + (0.78 if self.legs_deployed else 0.0)
        deck_r = self._deck_radius_here()
        u = pdg.unit(self.r_bf)
        v_up = pdg.dot(self.v_bf, u)
        if pdg.norm(self.r_bf) - com_to_feet <= deck_r and v_up < 0.0:
            self.touchdown_speed_ms = pdg.norm(self.v_bf)
            r_pad = _latlon_to_bf(self.pad.lat, self.pad.lon, KERBIN_R + self.pad.deck_alt_m)
            u_pad = pdg.unit(r_pad)
            diff = pdg.sub(self.r_bf, r_pad)
            self.miss_m = pdg.norm(pdg.sub(diff, pdg.scale(u_pad, pdg.dot(diff, u_pad))))
            self.r_bf = pdg.scale(u, deck_r + com_to_feet)
            self.v_bf = (0.0, 0.0, 0.0)
            self.sit = "landed"
        else:
            self.sit = "flying"


class TestBoosterAtmosphericSimulations(unittest.TestCase):
    def test_closed_loop_3dof_pad_to_ksc_lz1_3500m_hop(self) -> None:
        lz1 = bodies.KSC_LANDING_ZONES["lz_1"]
        r_start = _latlon_to_bf(KSC_PAD_LAT, KSC_PAD_LON, KERBIN_R + KSC_PAD_ALT_M + 21.8)
        sim = _Booster3DofSim(r_bf=r_start, v_bf=(0.0, 0.0, 0.0), mass_kg=145_000.0, pad=lz1, on_clamps=True)

        with (
            patch("fsw.booster.time.sleep", side_effect=lambda dt: sim.step(dt)),
            patch("fsw.booster.time.monotonic", side_effect=lambda: sim.mono),
            patch("fsw.booster.play_jingle"),
            patch("fsw.booster.record_sample"),
            patch("fsw.booster.record_event"),
            patch("fsw.booster.wait_until_settled", return_value=Ok("settled")),
        ):
            res = booster.hop_booster_to_pad(
                sim.ctx,
                lz1,
                apex_alt_m=3500.0,
                ascent_engines=3,
                landing_engines=2,
                use_flaps=True,
                touchdown_speed=1.5,
                leg_deploy_alt_m=250.0,
                wait_comms=False,
            )

        self.assertIsInstance(res, Ok, msg=f"Hop failed: {res}")
        self.assertTrue(sim.clamps_released)
        self.assertTrue(sim.legs_deployed)
        self.assertIsNotNone(sim.leg_deploy_alt_seen)
        assert sim.leg_deploy_alt_seen is not None
        # Legs now also deploy once t_go <= 8.0 s (4.0 s ALR_Deploy animation), i.e. somewhat above 250 m.
        self.assertLessEqual(sim.leg_deploy_alt_seen, 330.0)
        self.assertGreater(sim.leg_deploy_alt_seen, 25.0)
        # 2 requested landing engines give SL TWR 1.45 < the 1.50 floor, so MECO steps back up to 3 engines.
        self.assertIn(3, sim.engine_counts_seen)
        self.assertEqual(sim.engine_counts_seen[-1], 3)
        # Forward AF-50F flaps deployed during coast and stowed for touchdown.
        self.assertIn((True, False), sim.flaps_seen)
        self.assertFalse(any(p.control_surface.deployed for p in sim.fwd_flaps))
        self.assertFalse(any(p.control_surface.deployed for p in sim.aft_flaps))
        # Reached ~3.5 km apex, < 5.0 m miss on KSC LZ-1, and < 2.0 m/s touchdown.
        self.assertGreater(sim.max_alt_m, 3100.0)
        self.assertLess(sim.max_alt_m, 4000.0)
        self.assertLess(sim.miss_m, 5.0, msg=f"Miss {sim.miss_m:.2f} m >= 5.0 m")
        self.assertLess(sim.touchdown_speed_ms, 2.0, msg=f"TD speed {sim.touchdown_speed_ms:.2f} m/s >= 2.0 m/s")

    def test_closed_loop_3dof_atmospheric_descent_land_booster_at_pad(self) -> None:
        lz1 = bodies.KSC_LANDING_ZONES["lz_1"]
        # Start descending at 10 km altitude, ~650 m west of LZ-1 moving eastward and downward.
        r_init = _latlon_to_bf(lz1.lat - 0.008, lz1.lon - 0.060, KERBIN_R + 10_000.0)
        u_init = pdg.unit(r_init)
        r_pad = _latlon_to_bf(lz1.lat, lz1.lon, KERBIN_R + lz1.deck_alt_m)
        dir_to_pad = pdg.unit(pdg.sub(r_pad, r_init))
        horiz_to_pad = pdg.unit(pdg.sub(dir_to_pad, pdg.scale(u_init, pdg.dot(dir_to_pad, u_init))))
        v_init = pdg.add(pdg.scale(u_init, -220.0), pdg.scale(horiz_to_pad, 15.0))

        sim = _Booster3DofSim(r_bf=r_init, v_bf=v_init, mass_kg=120_000.0, pad=lz1, on_clamps=False)

        with (
            patch("fsw.booster.time.sleep", side_effect=lambda dt: sim.step(dt)),
            patch("fsw.booster.time.monotonic", side_effect=lambda: sim.mono),
            patch("fsw.booster.play_jingle"),
            patch("fsw.booster.record_sample"),
            patch("fsw.booster.record_event"),
            patch("fsw.booster.wait_until_settled", return_value=Ok("settled")),
        ):
            res = booster.land_booster_at_pad(
                sim.ctx,
                "lz_1",
                landing_engines=2,
                entry_mode="tail_first",
                touchdown_speed=1.5,
                leg_deploy_alt_m=250.0,
                wait_comms=False,
            )

        self.assertIsInstance(res, Ok, msg=f"Landing failed: {res}")
        self.assertEqual(sim.engine_counts_seen[-1], 2)
        self.assertIn((True, False), sim.flaps_seen)
        self.assertTrue(sim.legs_deployed)
        self.assertLess(sim.miss_m, 5.0, msg=f"Miss {sim.miss_m:.2f} m >= 5.0 m")
        self.assertLess(sim.touchdown_speed_ms, 2.0, msg=f"TD speed {sim.touchdown_speed_ms:.2f} m/s >= 2.0 m/s")

    def test_booster_safety_guards(self) -> None:
        lz1 = bodies.KSC_LANDING_ZONES["lz_1"]
        r_start = _latlon_to_bf(KSC_PAD_LAT, KSC_PAD_LON, KERBIN_R + KSC_PAD_ALT_M + 25.0)
        # Full 403 t tank with only 3 ascent engines (SL TWR ~0.69 < 1.15) fails cleanly before lighting engines.
        sim_heavy = _Booster3DofSim(r_bf=r_start, v_bf=(0.0, 0.0, 0.0), mass_kg=403_276.0, pad=lz1, on_clamps=True)
        res_heavy = booster.hop_booster_to_pad(sim_heavy.ctx, lz1, ascent_engines=3, wait_comms=False)
        self.assertIsInstance(res_heavy, Failed)
        self.assertFalse(sim_heavy.clamps_released)
        self.assertEqual(sim_heavy.control.throttle, 0.0)

        # Invalid entry_mode rejected cleanly.
        res_mode = booster.land_booster_at_pad(sim_heavy.ctx, lz1, entry_mode="nose_first", wait_comms=False)
        self.assertIsInstance(res_mode, Failed)

        # Pad mass where 3 engines lift off (TWR ~1.30) but 2 landing engines fall below 1.05 SL TWR is rejected.
        sim_marginal = _Booster3DofSim(r_bf=r_start, v_bf=(0.0, 0.0, 0.0), mass_kg=215_000.0, pad=lz1, on_clamps=True)
        res_marg = booster.hop_booster_to_pad(
            sim_marginal.ctx, lz1, ascent_engines=3, landing_engines=2, wait_comms=False
        )
        self.assertIsInstance(res_marg, Failed)
        self.assertFalse(sim_marginal.clamps_released)

    def test_closed_loop_hop_mass_envelope_125t_and_160t(self) -> None:
        lz1 = bodies.KSC_LANDING_ZONES["lz_1"]
        for pad_mass_kg in (125_000.0, 160_000.0):
            with self.subTest(pad_mass_t=pad_mass_kg / 1000.0):
                r_start = _latlon_to_bf(KSC_PAD_LAT, KSC_PAD_LON, KERBIN_R + KSC_PAD_ALT_M + 21.0)
                sim = _Booster3DofSim(r_bf=r_start, v_bf=(0.0, 0.0, 0.0), mass_kg=pad_mass_kg, pad=lz1, on_clamps=True)
                with (
                    patch("fsw.booster.time.sleep", side_effect=lambda dt: sim.step(dt)),
                    patch("fsw.booster.time.monotonic", side_effect=lambda: sim.mono),
                    patch("fsw.booster.play_jingle"),
                    patch("fsw.booster.record_sample"),
                    patch("fsw.booster.record_event"),
                    patch("fsw.booster.wait_until_settled", return_value=Ok("settled")),
                ):
                    res = booster.hop_booster_to_pad(
                        sim.ctx,
                        lz1,
                        apex_alt_m=3500.0,
                        ascent_engines=3,
                        landing_engines=2,
                        use_flaps=True,
                        touchdown_speed=1.5,
                        leg_deploy_alt_m=250.0,
                        wait_comms=False,
                    )
                self.assertIsInstance(res, Ok, msg=f"Hop failed at {pad_mass_kg / 1000:.0f} t: {res}")
                self.assertLess(sim.miss_m, 5.0, msg=f"Miss {sim.miss_m:.2f} m >= 5.0 m")
                self.assertLess(sim.touchdown_speed_ms, 2.0, msg=f"TD {sim.touchdown_speed_ms:.2f} m/s >= 2.0 m/s")

    def test_trajectories_plasma_blackout_and_belly_flop_cleanup(self) -> None:
        lz1 = bodies.KSC_LANDING_ZONES["lz_1"]
        r_hi = _latlon_to_bf(lz1.lat, lz1.lon - 0.10, KERBIN_R + 40_000.0)
        u_hi = pdg.unit(r_hi)
        v_hi = pdg.scale(u_hi, -1600.0)
        sim = _Booster3DofSim(r_bf=r_hi, v_bf=v_hi, mass_kg=105_000.0, pad=lz1, on_clamps=False)

        # Configure mock KRPC.Trajectories and simulate blackout -> signal restore -> KeyboardInterrupt disarm.
        dp = SimpleNamespace(
            entry=SimpleNamespace(mode=None, angle=None),
            high_altitude=SimpleNamespace(mode=None, angle=None),
            low_altitude=SimpleNamespace(mode=None, angle=None),
            final_approach=SimpleNamespace(mode=None, angle=None),
        )
        tr = MagicMock()
        tr.available = True
        tr.always_update = False
        tr.descent_profile = dp
        tr.DescentProfileMode.angle_of_attack = "aoa"
        tr.impact_position.return_value = _latlon_to_bf(lz1.lat, lz1.lon, KERBIN_R + lz1.deck_alt_m)
        tr.impact_patch.return_value = SimpleNamespace(end_ut=sim.ut + 45.0)
        tr.corrected_direction.return_value = u_hi
        sim.ctx.conn.trajectories = tr

        ticks = {"n": 0}
        sas_seen: list[tuple[bool, object]] = []

        def _step_blackout(dt: float) -> None:
            ticks["n"] += 1
            if ticks["n"] == 1:
                sim.ctx.vessel.comms.can_communicate = False
            elif ticks["n"] == 2:
                sas_seen.append((sim.control.sas, sim.control.sas_mode))
                sim.ctx.vessel.comms.can_communicate = True
            elif ticks["n"] >= 4:
                raise KeyboardInterrupt()
            sim.step(dt)

        with (
            patch("fsw.booster.time.sleep", side_effect=_step_blackout),
            patch("fsw.booster.time.monotonic", side_effect=lambda: sim.mono),
            patch("fsw.booster.record_sample"),
            patch("fsw.booster.record_event"),
        ):
            with self.assertRaises(KeyboardInterrupt):
                booster.land_booster_at_pad(
                    sim.ctx,
                    lz1,
                    landing_engines=2,
                    entry_mode="belly_flop",
                    wait_comms=False,
                )

        # Blackout engaged stock SAS retrograde, belly_flop deployed both flaps, and finally block disarmed cleanly.
        self.assertTrue(sas_seen and sas_seen[0] == (True, "retro"))
        self.assertIn((True, True), sim.flaps_seen)
        self.assertFalse(tr.always_update)
        self.assertFalse(sim.ap.engaged)
        self.assertEqual(sim.control.throttle, 0.0)
        self.assertFalse(any(p.control_surface.deployed for p in sim.fwd_flaps))
        self.assertFalse(any(p.control_surface.deployed for p in sim.aft_flaps))

    def test_real_prometheus_craft_engines_and_mission_contract(self) -> None:
        from tools import inspect_craft, lint

        checked_any = False
        for craft_ref in ("VAB/Prometheus 1", "VAB/Prometheus 1 FT-1"):
            craft_path = inspect_craft.resolve_craft_path(craft_ref)
            if craft_path is None or not craft_path.is_file():
                continue
            checked_any = True
            with self.subTest(craft=craft_ref):
                catalog = inspect_craft._load_catalog_optional()
                if catalog is not None:
                    contract = specs.MissionContract(craft=craft_ref, stages=(specs.PROMETHEUS_1,), crew=(0, 0))
                    call_node = ast.parse(
                        f"MissionContract(craft={craft_ref!r}, stages=(PROMETHEUS_1,))"
                    ).body[0].value
                    errs = lint._validate_mission_contract(
                        call_node,
                        contract,
                        rel=Path("missions/test/test.py"),
                        src_lines=[f"MissionContract(craft={craft_ref!r}, stages=(PROMETHEUS_1,))"],
                        craft_catalog=catalog,
                        craft_resolver=None,
                    )
                    self.assertEqual(errs, [], msg=f"MissionContract errors for {craft_ref}: {errs}")

                raw_text = craft_path.read_text(encoding="utf-8", errors="ignore")
                eng_coords: list[tuple[float, float, float]] = []
                lines = raw_text.splitlines()
                for idx, line in enumerate(lines):
                    if "part = cryoengine-fuji-1_" in line:
                        for sub in lines[idx + 1 : idx + 15]:
                            s = sub.strip()
                            if s.startswith("pos ="):
                                xyz = [float(v) for v in s.split("=", 1)[1].strip().split(",")]
                                eng_coords.append((xyz[0], xyz[1], xyz[2]))
                                break
                self.assertEqual(len(eng_coords), 7)

                engines = [
                    SimpleNamespace(
                        part=SimpleNamespace(name="cryoengine-fuji-1", position=lambda _rf, p=p: p),
                        active=True,
                        max_vacuum_thrust=1_050_000.0,
                    )
                    for p in eng_coords
                ]
                vessel = SimpleNamespace(name=craft_ref, reference_frame="vref", parts=SimpleNamespace(engines=engines))
                cx = sum(p[0] for p in eng_coords) / 7.0
                cz = sum(p[2] for p in eng_coords) / 7.0

                with patch("fsw.booster.time.sleep"):
                    for cnt in (2, 3, 4):
                        sel = booster.select_landing_engines(vessel, count=cnt)
                        self.assertEqual(len(sel), cnt)
                        pts = [e.part.position("vref") for e in sel]
                        cot_err = math.hypot(
                            sum(p[0] - cx for p in pts) / cnt,
                            sum(p[2] - cz for p in pts) / cnt,
                        )
                        self.assertLess(cot_err, 1e-3, msg=f"{craft_ref} count={cnt} CoT offset {cot_err:.4f} m")
                        if cnt == 3:
                            radii3 = sorted(math.hypot(p[0] - cx, p[2] - cz) for p in pts)
                            self.assertLess(radii3[0], 0.05)

        if not checked_any:
            self.skipTest("Prometheus 1 .craft files not available in this environment")

    def test_prometheus_ft1_157t_4_to_3_hop_traj_throttling_and_rcs_off(self) -> None:
        lz1 = bodies.KSC_LANDING_ZONES["lz_1"]
        r_start = _latlon_to_bf(KSC_PAD_LAT, KSC_PAD_LON, KERBIN_R + KSC_PAD_ALT_M + 21.5)
        # Exact VAB/Prometheus 1 FT-1.craft mass: 157.5 t wet, 102.53 t dry.
        sim = _Booster3DofSim(
            r_bf=r_start,
            v_bf=(0.0, 0.0, 0.0),
            mass_kg=157_500.0,
            dry_mass_kg=102_530.0,
            pad=lz1,
            on_clamps=True,
        )

        # Attach mock KRPC.Trajectories and record exact poll timestamps to verify zero BOOST polls & <= 4 Hz COAST polls.
        traj_poll_times: list[float] = []
        dp = SimpleNamespace(
            entry=SimpleNamespace(mode=None, angle=None),
            high_altitude=SimpleNamespace(mode=None, angle=None),
            low_altitude=SimpleNamespace(mode=None, angle=None),
            final_approach=SimpleNamespace(mode=None, angle=None),
        )
        tr = MagicMock()
        tr.available = True
        tr.always_update = False
        tr.descent_profile = dp
        tr.DescentProfileMode.angle_of_attack = "aoa"

        def _fake_imp(_rf):
            traj_poll_times.append(sim.mono)
            return _latlon_to_bf(lz1.lat, lz1.lon, KERBIN_R + lz1.deck_alt_m)

        tr.impact_position.side_effect = _fake_imp
        tr.impact_patch.side_effect = lambda: SimpleNamespace(end_ut=sim.ut + 25.0)
        sim.ctx.conn.trajectories = tr

        # Track phase-level invariants: RCS conservation, immediate flap stow on braking, and upward coast prograde.
        rcs_during_boost: list[bool] = []
        rcs_during_coast: list[bool] = []
        rcs_during_braking: list[bool] = []
        flaps_open_during_braking = False
        upward_coast_prograde_errs: list[float] = []
        braking_cmd_tilts: list[float] = []

        def _step_and_audit(dt: float) -> None:
            u = pdg.unit(sim.r_bf)
            v_up = pdg.dot(sim.v_bf, u)
            thr = float(sim.control.throttle)
            fwd_open = any(p.control_surface.deployed for p in sim.fwd_flaps)
            if sim.clamps_released and sim.sit == "flying":
                if thr > 0.05 and v_up > 5.0:
                    rcs_during_boost.append(bool(sim.control.rcs))
                elif thr == 0.0:
                    rcs_during_coast.append(bool(sim.control.rcs))
                    if v_up > 20.0 and pdg.norm(sim.v_bf) > 30.0:
                        err = math.degrees(
                            math.acos(
                                max(-1.0, min(1.0, pdg.dot(pdg.unit(sim.ap.target_direction), pdg.unit(sim.v_bf))))
                            )
                        )
                        upward_coast_prograde_errs.append(err)
                elif thr > 0.05 and v_up < -5.0:
                    com_feet = sim._com_to_nozzles_m() + (0.78 if sim.legs_deployed else 0.0)
                    foot_agl_now = pdg.norm(sim.r_bf) - (KERBIN_R + lz1.deck_alt_m) - com_feet
                    if foot_agl_now > 30.0:
                        rcs_during_braking.append(bool(sim.control.rcs))
                    if fwd_open:
                        nonlocal flaps_open_during_braking
                        flaps_open_during_braking = True
                    tilt = math.degrees(
                        math.acos(max(-1.0, min(1.0, pdg.dot(pdg.unit(sim.ap.target_direction), u))))
                    )
                    braking_cmd_tilts.append(tilt)
            sim.step(dt)

        with (
            patch("fsw.booster.time.sleep", side_effect=_step_and_audit),
            patch("fsw.booster.time.monotonic", side_effect=lambda: sim.mono),
            patch("fsw.booster.play_jingle"),
            patch("fsw.booster.record_sample"),
            patch("fsw.booster.record_event"),
            patch("fsw.booster.wait_until_settled", return_value=Ok("settled")),
        ):
            res = booster.hop_booster_to_pad(
                sim.ctx,
                lz1,
                apex_alt_m=3500.0,
                ascent_engines=4,
                landing_engines=3,
                use_flaps=True,
                touchdown_speed=1.5,
                leg_deploy_alt_m=250.0,
                wait_comms=False,
            )

        self.assertIsInstance(res, Ok, msg=f"157.5t 4->3 hop failed: {res}")
        self.assertIn(4, sim.engine_counts_seen)
        self.assertEqual(sim.engine_counts_seen[-1], 3)
        self.assertTrue(sim.legs_deployed)
        self.assertIn((True, False), sim.flaps_seen)
        # Forensic fixes #3, #4, #5 verified live across the full flight trajectory:
        self.assertTrue(rcs_during_boost and not any(rcs_during_boost))
        self.assertTrue(rcs_during_coast and all(rcs_during_coast))
        self.assertTrue(rcs_during_braking and not any(rcs_during_braking))
        self.assertFalse(flaps_open_during_braking)
        self.assertTrue(upward_coast_prograde_errs and max(upward_coast_prograde_errs) < 0.5)
        self.assertTrue(braking_cmd_tilts and max(braking_cmd_tilts) <= 25.05)
        self.assertFalse(sim.control.rcs)  # Risk #5: RCS turned off after settle
        self.assertFalse(tr.always_update)
        # Risk #4: Trajectories polled only during COAST at <= ~3.5 Hz (dt >= 0.29 s between polls).
        self.assertGreater(len(traj_poll_times), 0)
        for t0, t1 in zip(traj_poll_times, traj_poll_times[1:]):
            self.assertGreaterEqual(t1 - t0, 0.29)
        # Healthy fuel reserve (>= 15 t remaining above 102.53 t dry), accurate touchdown.
        prop_rem_t = (sim.mass_kg - sim.dry_mass_kg) / 1000.0
        self.assertGreater(prop_rem_t, 15.0, msg=f"Low reserve: {prop_rem_t:.1f} t")
        self.assertLess(sim.miss_m, 5.0, msg=f"Miss {sim.miss_m:.2f} m >= 5.0 m")
        self.assertLess(sim.touchdown_speed_ms, 2.0, msg=f"TD {sim.touchdown_speed_ms:.2f} m/s >= 2.0 m/s")

    def test_engine_settle_sleep_and_clamp_spool_abort(self) -> None:
        engines = _make_fuji_7_cluster()
        vessel = SimpleNamespace(name="Prometheus 1", reference_frame="vref", parts=SimpleNamespace(engines=engines))
        with patch("fsw.booster.time.sleep") as mock_sleep:
            booster.select_landing_engines(vessel, count=4)
            mock_sleep.assert_called_once_with(0.1)
            mock_sleep.reset_mock()
            # Idempotent re-call does not sleep.
            booster.select_landing_engines(vessel, count=4)
            mock_sleep.assert_not_called()

        # Thrust fails to build before clamp release -> aborts cleanly with throttle=0 and clamps held!
        lz1 = bodies.KSC_LANDING_ZONES["lz_1"]
        r_start = _latlon_to_bf(KSC_PAD_LAT, KSC_PAD_LON, KERBIN_R + KSC_PAD_ALT_M + 21.5)
        sim_dead = _Booster3DofSim(r_bf=r_start, v_bf=(0.0, 0.0, 0.0), mass_kg=157_500.0, pad=lz1, on_clamps=True)
        # Simulate available_thrust present, but live thrust stuck at 0 N (e.g. ignition/fuel failure).
        type(sim_dead.ctx.vessel).thrust = property(lambda _self: 0.0)
        with (
            patch("fsw.booster.time.sleep", side_effect=lambda dt: sim_dead.step(dt)),
            patch("fsw.booster.time.monotonic", side_effect=lambda: sim_dead.mono),
            patch("fsw.booster.record_sample"),
            patch("fsw.booster.record_event"),
        ):
            res_dead = booster.hop_booster_to_pad(
                sim_dead.ctx, lz1, ascent_engines=4, landing_engines=3, wait_comms=False
            )
        self.assertIsInstance(res_dead, Failed)
        assert isinstance(res_dead, Failed)
        self.assertIn("clamps held", res_dead.reason.lower())
        self.assertFalse(sim_dead.clamps_released)
        self.assertEqual(sim_dead.control.throttle, 0.0)


class TestRun2ForensicFixes(unittest.TestCase):
    def test_fix1_stowed_flaps_disable_pitch_yaw_roll_and_reenable_on_deploy(self) -> None:
        # Mimic KSP pad spawn: deployed=False, but pitch/yaw/roll active (can deflect +/-42.5 deg!).
        cs_fwd = SimpleNamespace(
            deployed=False,
            deflection_override=False,
            pitch_enabled=True,
            yaw_enabled=True,
            roll_enabled=True,
        )
        cs_aft = SimpleNamespace(
            deployed=False,
            deflection_override=False,
            pitch_enabled=True,
            yaw_enabled=True,
            roll_enabled=True,
        )
        p_fwd = SimpleNamespace(name="oops-af-500-fwd-l", control_surface=cs_fwd, modules=[])
        p_aft = SimpleNamespace(name="oops-af-500-aft-l", control_surface=cs_aft, modules=[])
        vessel = SimpleNamespace(parts=SimpleNamespace(all=[p_fwd, p_aft]))

        # Stowing on pad must lock out pitch/yaw/roll even though deployed was already False.
        self.assertEqual(booster.set_flaps(vessel, forward=False, aft=False), 2)
        for cs in (cs_fwd, cs_aft):
            self.assertFalse(cs.deployed)
            self.assertFalse(cs.pitch_enabled)
            self.assertFalse(cs.yaw_enabled)
            self.assertFalse(cs.roll_enabled)

        # Idempotent when already stowed & locked out.
        self.assertEqual(booster.set_flaps(vessel, forward=False, aft=False), 0)

        # Deploying forward flaps re-enables pitch/yaw on forward flaps while keeping aft locked out.
        self.assertEqual(booster.set_flaps(vessel, forward=True, aft=False), 1)
        self.assertTrue(cs_fwd.deployed)
        self.assertTrue(cs_fwd.pitch_enabled)
        self.assertTrue(cs_fwd.yaw_enabled)
        self.assertFalse(cs_fwd.roll_enabled)
        self.assertFalse(cs_aft.deployed)
        self.assertFalse(cs_aft.pitch_enabled)
        self.assertFalse(cs_aft.yaw_enabled)

        # Re-stowing for BRAKING locks out pitch/yaw/roll again.
        self.assertEqual(booster.set_flaps(vessel, forward=False, aft=False), 1)
        self.assertFalse(cs_fwd.deployed)
        self.assertFalse(cs_fwd.pitch_enabled)
        self.assertFalse(cs_fwd.yaw_enabled)
        self.assertFalse(cs_fwd.roll_enabled)

        # ModuleAeroSurface fallback also updates ignorePitch/ignoreYaw/ignoreRoll.
        f_dep = SimpleNamespace(name="deploy", bool_value=False)
        f_ip = SimpleNamespace(name="ignorePitch", bool_value=False)
        f_iy = SimpleNamespace(name="ignoreYaw", bool_value=False)
        f_ir = SimpleNamespace(name="ignoreRoll", bool_value=False)
        p_mod = SimpleNamespace(
            name="oops-af-500-fwd-r",
            control_surface=None,
            modules=[SimpleNamespace(name="ModuleAeroSurface", field_list=[f_dep, f_ip, f_iy, f_ir], action_list=[], event_list=[])],
        )
        v_mod = SimpleNamespace(parts=SimpleNamespace(all=[p_mod]))
        self.assertEqual(booster.set_flaps(v_mod, forward=False, aft=False), 1)
        self.assertTrue(f_ip.bool_value)
        self.assertTrue(f_iy.bool_value)
        self.assertTrue(f_ir.bool_value)
        self.assertEqual(booster.set_flaps(v_mod, forward=True, aft=False), 1)
        self.assertTrue(f_dep.bool_value)
        self.assertFalse(f_ip.bool_value)
        self.assertFalse(f_iy.bool_value)
        self.assertTrue(f_ir.bool_value)

    def test_fix2_boost_high_throttle_crisp_meco_and_no_drag_stall_or_reignition(self) -> None:
        lz1 = bodies.KSC_LANDING_ZONES["lz_1"]
        r_pad = _latlon_to_bf(lz1.lat, lz1.lon, KERBIN_R + lz1.deck_alt_m)
        r_hi = _latlon_to_bf(KSC_PAD_LAT, KSC_PAD_LON, KERBIN_R + 1_640.0)
        u_hi = pdg.unit(r_hi)
        g_hi = pdg.norm(pdg.effective_gravity_bf(r_hi, (0.0, 0.0, 0.0), KERBIN_MU, KERBIN_OMEGA))
        h_hi = pdg.norm(r_hi) - pdg.norm(r_pad)
        v_req = math.sqrt(2.0 * g_hi * max(0.0, 3500.0 - h_hi))

        # Run 2 MECO stall point (v_up within the 1 m/s MECO margin) under heavy 8 m/s^2 upward drag -> crisp MECO (0.0)!
        v_at_meco = pdg.scale(u_hi, v_req - 0.5)
        heavy_drag = pdg.scale(u_hi, -8.0)
        _, thr_meco, dv_meco = booster.compute_booster_hop_boost_command(
            r_hi,
            v_at_meco,
            r_pad,
            KERBIN_MU,
            KERBIN_OMEGA,
            max_accel=24.0,
            apex_alt_m=3500.0,
            drag_accel_bf=heavy_drag,
        )
        self.assertEqual(thr_meco, 0.0)
        self.assertEqual(dv_meco, 0.0)

        # Just before MECO (dv_up = 10 m/s): throttle stays >= 0.75 (never enters 25-54% low-throttle trap).
        v_pre_meco = pdg.scale(u_hi, v_req - 10.0)
        _, thr_pre, _ = booster.compute_booster_hop_boost_command(
            r_hi,
            v_pre_meco,
            r_pad,
            KERBIN_MU,
            KERBIN_OMEGA,
            max_accel=24.0,
            apex_alt_m=3500.0,
            drag_accel_bf=heavy_drag,
        )
        self.assertGreaterEqual(thr_pre, 0.75)

        # Closed-loop upset test: inject a 50 deg pitch disturbance mid-BOOST -> unconditional BOOST -> COAST,
        # zero BOOST re-ignition, and safe upright recovery touchdown!
        r_start = _latlon_to_bf(KSC_PAD_LAT, KSC_PAD_LON, KERBIN_R + KSC_PAD_ALT_M + 21.5)
        sim = _Booster3DofSim(
            r_bf=r_start,
            v_bf=(0.0, 0.0, 0.0),
            mass_kg=157_500.0,
            dry_mass_kg=102_530.0,
            pad=lz1,
            on_clamps=True,
            vac_thrust_per_eng_n=1_050_000.0,
            realistic_authority=True,
        )
        upset_done = False
        saw_meco = False
        reignited_climbing = False
        boost_throttles: list[float] = []
        stowed_flap_actuated = False

        def _step_upset(dt: float) -> None:
            nonlocal upset_done, saw_meco, reignited_climbing, stowed_flap_actuated
            u = pdg.unit(sim.r_bf)
            v_up = pdg.dot(sim.v_bf, u)
            alt_above_pad = pdg.norm(sim.r_bf) - (KERBIN_R + lz1.deck_alt_m)
            thr = float(sim.control.throttle)

            # Audit Fix 1: no stowed flap may have pitch/yaw/roll actuation enabled.
            for fp in (*sim.fwd_flaps, *sim.aft_flaps):
                cs = fp.control_surface
                if not cs.deployed and (cs.pitch_enabled or cs.yaw_enabled or cs.roll_enabled):
                    stowed_flap_actuated = True

            if not upset_done and alt_above_pad > 350.0 and v_up > 80.0:
                # Knock nose 50 deg off vertical to reproduce a mid-BOOST tumble.
                east = pdg.unit(pdg.cross((0.0, 1.0, 0.0), u))
                sim.dir_bf = pdg.unit(pdg.add(pdg.scale(u, math.cos(math.radians(50.0))), pdg.scale(east, math.sin(math.radians(50.0)))))
                upset_done = True
            elif upset_done:
                if thr == 0.0:
                    saw_meco = True
                elif saw_meco and v_up > 0.0:
                    reignited_climbing = True

            if sim.clamps_released and not saw_meco and alt_above_pad > 90.0 and thr > 0.0:
                boost_throttles.append(thr)
            sim.step(dt)

        with (
            patch("fsw.booster.time.sleep", side_effect=_step_upset),
            patch("fsw.booster.time.monotonic", side_effect=lambda: sim.mono),
            patch("fsw.booster.play_jingle"),
            patch("fsw.booster.record_sample"),
            patch("fsw.booster.record_event"),
            patch("fsw.booster.wait_until_settled", return_value=Ok("settled")),
        ):
            res = booster.hop_booster_to_pad(
                sim.ctx,
                lz1,
                apex_alt_m=3500.0,
                ascent_engines=4,
                landing_engines=3,
                use_flaps=True,
                touchdown_speed=1.5,
                leg_deploy_alt_m=250.0,
                wait_comms=False,
            )

        self.assertTrue(upset_done)
        self.assertTrue(saw_meco)
        self.assertFalse(reignited_climbing, msg="BOOST re-ignited after upset MECO!")
        self.assertFalse(stowed_flap_actuated, msg="Stowed flap had pitch/yaw/roll enabled!")
        self.assertTrue(boost_throttles and min(boost_throttles) >= 0.74)
        self.assertIsInstance(res, Ok, msg=f"Upset recovery failed: {res}")
        self.assertLess(sim.touchdown_speed_ms, 2.5, msg=f"Hard TD after upset: {sim.touchdown_speed_ms:.2f} m/s")

    def test_fix3_post_clamp_throttle_rescaling_and_vertical_divert(self) -> None:
        u_up = (1.0, 0.0, 0.0)
        # 50 deg tilted vector at 80% throttle -> clamp to 25 deg preserving exact vertical thrust!
        dir_50 = (math.cos(math.radians(50.0)), math.sin(math.radians(50.0)), 0.0)
        clamped_dir, rescaled_thr = booster.clamp_tilt_and_rescale_throttle(dir_50, 0.80, u_up, 25.0)
        tilt_out = math.degrees(math.acos(max(-1.0, min(1.0, pdg.dot(clamped_dir, u_up)))))
        self.assertAlmostEqual(tilt_out, 25.0, places=3)
        a_up_before = 0.80 * math.cos(math.radians(50.0))
        a_up_after = rescaled_thr * math.cos(math.radians(25.0))
        self.assertAlmostEqual(a_up_after, a_up_before, places=6)
        self.assertLess(rescaled_thr, 0.60)  # Prevents +41% vertical thrust inflation!

        # Inside 25 deg tilt -> unchanged.
        dir_15 = (math.cos(math.radians(15.0)), math.sin(math.radians(15.0)), 0.0)
        c15, t15 = booster.clamp_tilt_and_rescale_throttle(dir_15, 0.72, u_up, 25.0)
        self.assertAlmostEqual(t15, 0.72, places=6)
        self.assertAlmostEqual(pdg.dot(c15, dir_15), 1.0, places=6)

        # should_divert_vertical geometry checks.
        self.assertTrue(
            booster.should_divert_vertical(1040.0, 1673.0, -146.0, (0.0, 10.0, 0.0), (0.0, 1040.0, 0.0), 25.0)
        )
        self.assertTrue(
            booster.should_divert_vertical(450.0, 500.0, -3.0, (0.0, 35.0, 0.0), (0.0, 450.0, 0.0), 18.0)
        )
        self.assertFalse(
            booster.should_divert_vertical(45.0, 30.0, -5.0, (0.0, 2.0, 0.0), (0.0, 45.0, 0.0), 4.0)
        )
        self.assertFalse(
            booster.should_divert_vertical(1500.0, 3000.0, -180.0, (0.0, 10.0, 0.0), (0.0, 1500.0, 0.0), 30.0)
        )
        self.assertFalse(
            booster.should_divert_vertical(420.0, 800.0, -90.0, (0.0, 50.0, 0.0), (0.0, 420.0, 0.0), 14.0)
        )

        # Closed-loop Run 2 divert simulation: 1,040 m short of LZ-1 over +45 m higher off-pad terrain
        # (tests Fix 3 vertical divert + Fix 5 off-pad radar height simultaneously!).
        lz1 = bodies.KSC_LANDING_ZONES["lz_1"]
        r_run2 = _latlon_to_bf(-0.0624, -74.6101, KERBIN_R + 1718.0)
        u_run2 = pdg.unit(r_run2)
        r_pad = _latlon_to_bf(lz1.lat, lz1.lon, KERBIN_R + lz1.deck_alt_m)
        miss_h = pdg.sub(r_pad, r_run2)
        miss_h = pdg.sub(miss_h, pdg.scale(u_run2, pdg.dot(miss_h, u_run2)))
        v_run2 = pdg.add(pdg.scale(u_run2, -146.0), pdg.scale(pdg.unit(miss_h), 10.0))

        sim = _Booster3DofSim(
            r_bf=r_run2,
            v_bf=v_run2,
            mass_kg=134_000.0,
            dry_mass_kg=102_530.0,
            pad=lz1,
            on_clamps=False,
            vac_thrust_per_eng_n=1_050_000.0,
            off_pad_alt_m=114.0,  # +45 m hill above LZ-1 deck!
            realistic_authority=True,
        )
        booster.select_landing_engines(sim.ctx.vessel, count=3)
        hovered_high = False

        def _step_divert(dt: float) -> None:
            nonlocal hovered_high
            u = pdg.unit(sim.r_bf)
            v_up = pdg.dot(sim.v_bf, u)
            radar_agl = pdg.norm(sim.r_bf) - (KERBIN_R + 114.0) - (sim._com_to_nozzles_m() + (0.78 if sim.legs_deployed else 0.0))
            if radar_agl > 100.0 and v_up > -5.0:
                hovered_high = True
            sim.step(dt)

        with (
            patch("fsw.booster.time.sleep", side_effect=_step_divert),
            patch("fsw.booster.time.monotonic", side_effect=lambda: sim.mono),
            patch("fsw.booster.play_jingle"),
            patch("fsw.booster.record_sample"),
            patch("fsw.booster.record_event"),
            patch("fsw.booster.wait_until_settled", return_value=Ok("settled")),
        ):
            res = booster._run_powered_descent(
                sim.ctx,
                lz1,
                r_pad_deck=r_pad,
                mu=KERBIN_MU,
                omega_vec=KERBIN_OMEGA,
                body_frame="srf",
                touchdown_speed=1.5,
                leg_deploy_alt_m=250.0,
                initial_t_go=25.0,
                legs_deployed=False,
                flaps_stowed=False,
            )

        self.assertIsInstance(res, Ok, msg=f"Run 2 vertical divert failed: {res}")
        self.assertFalse(hovered_high, msg="Booster stalled into high-altitude hover during divert!")
        self.assertTrue(sim.legs_deployed)
        self.assertLess(sim.touchdown_speed_ms, 2.0, msg=f"Hard TD on +45 m hill: {sim.touchdown_speed_ms:.2f} m/s")

    def test_fix4_gimbal_floor_auto_rcs_and_run2_tilted_recovery(self) -> None:
        u_up = (1.0, 0.0, 0.0)
        cmd = (1.0, 0.0, 0.0)

        # 5 deg error: smooth cos(5 deg), no cos^2 starvation.
        cur_5 = (math.cos(math.radians(5.0)), math.sin(math.radians(5.0)), 0.0)
        g5, e5 = pdg.alignment_gate(cur_5, cmd, 0.80, max_err_deg=35.0, min_gimbal_throttle=0.15, u_up=u_up)
        self.assertAlmostEqual(e5, 5.0, places=3)
        self.assertAlmostEqual(g5, 0.80 * math.cos(math.radians(5.0)), places=6)

        # 55 deg error, nose still 35 deg above horizon -> holds 15% gimbal recovery floor (never 0%!).
        cur_55 = (math.cos(math.radians(55.0)), math.sin(math.radians(55.0)), 0.0)
        g55, e55 = pdg.alignment_gate(cur_55, cmd, 0.80, max_err_deg=35.0, min_gimbal_throttle=0.15, u_up=u_up)
        self.assertAlmostEqual(e55, 55.0, places=3)
        self.assertAlmostEqual(g55, 0.15, places=6)

        # Inverted / nose at horizon (pitch <= 0 deg) -> cuts cleanly to 0%.
        cur_horiz = (0.0, 1.0, 0.0)
        cur_inv = (-0.2, 0.98, 0.0)
        g_h, _ = pdg.alignment_gate(cur_horiz, cmd, 0.80, max_err_deg=35.0, min_gimbal_throttle=0.15, u_up=u_up)
        g_i, _ = pdg.alignment_gate(cur_inv, cmd, 0.80, max_err_deg=35.0, min_gimbal_throttle=0.15, u_up=u_up)
        self.assertEqual(g_h, 0.0)
        self.assertEqual(g_i, 0.0)

        # Closed-loop Run 2 21:13:13 death-state recovery: 450 m AGL, -18 m/s vertical, 32 m/s horizontal,
        # tilted 55 deg off vertical with RCS initially OFF and realistic_authority=True (0.5 deg/s without RCS/gimbal!).
        lz1 = bodies.KSC_LANDING_ZONES["lz_1"]
        r_pad = _latlon_to_bf(lz1.lat, lz1.lon, KERBIN_R + lz1.deck_alt_m)
        r_450 = _latlon_to_bf(-0.045, -74.650, KERBIN_R + lz1.deck_alt_m + 470.0)
        u_450 = pdg.unit(r_450)
        east = pdg.unit(pdg.cross((0.0, 1.0, 0.0), u_450))
        v_450 = pdg.add(pdg.scale(u_450, -18.0), pdg.scale(east, 32.0))

        sim = _Booster3DofSim(
            r_bf=r_450,
            v_bf=v_450,
            mass_kg=120_000.0,
            dry_mass_kg=102_530.0,
            pad=lz1,
            on_clamps=False,
            realistic_authority=True,
        )
        # Start tilted 55 deg from vertical (pitch = 35 deg > 0) with RCS OFF!
        sim.dir_bf = pdg.unit(
            pdg.add(pdg.scale(u_450, math.cos(math.radians(55.0))), pdg.scale(east, math.sin(math.radians(55.0))))
        )
        sim.control.rcs = False
        booster.select_landing_engines(sim.ctx.vessel, count=3)

        saw_rcs_on = False
        zero_thr_while_tilted = False

        def _step_tilt(dt: float) -> None:
            nonlocal saw_rcs_on, zero_thr_while_tilted
            u = pdg.unit(sim.r_bf)
            pitch_pos = pdg.dot(sim.dir_bf, u) > 0.05
            tilt = math.degrees(math.acos(max(-1.0, min(1.0, pdg.dot(sim.dir_bf, u)))))
            if sim.sit == "flying":
                if sim.control.rcs:
                    saw_rcs_on = True
                if pitch_pos and tilt > 35.0 and sim.control.throttle <= 0.0:
                    zero_thr_while_tilted = True
            sim.step(dt)

        with (
            patch("fsw.booster.time.sleep", side_effect=_step_tilt),
            patch("fsw.booster.time.monotonic", side_effect=lambda: sim.mono),
            patch("fsw.booster.play_jingle"),
            patch("fsw.booster.record_sample"),
            patch("fsw.booster.record_event"),
            patch("fsw.booster.wait_until_settled", return_value=Ok("settled")),
        ):
            res = booster._run_powered_descent(
                sim.ctx,
                lz1,
                r_pad_deck=r_pad,
                mu=KERBIN_MU,
                omega_vec=KERBIN_OMEGA,
                body_frame="srf",
                touchdown_speed=1.5,
                leg_deploy_alt_m=250.0,
                initial_t_go=16.0,
                legs_deployed=False,
                flaps_stowed=True,
            )

        self.assertIsInstance(res, Ok, msg=f"Run 2 tilted recovery failed: {res}")
        self.assertTrue(saw_rcs_on, msg="RCS never auto-enabled during 55 deg tilt recovery!")
        self.assertFalse(zero_thr_while_tilted, msg="Gimbal starved to 0% throttle while nose was above horizon!")
        self.assertLess(sim.touchdown_speed_ms, 2.0, msg=f"Hard TD after tilt recovery: {sim.touchdown_speed_ms:.2f} m/s")

        # BRAKING -> TERMINAL guard must reject fast-falling, sideways, or tilted states even below 12 m AGL!
        self.assertFalse(booster.can_enter_terminal(2.5, -80.1, 32.4, 21.0, 21.3, 0.5, 500.0))  # Run 2 crash state
        self.assertFalse(booster.can_enter_terminal(10.0, -18.0, 1.0, 4.0, 3.0, 0.8, 15.0))    # Too fast vertically
        self.assertFalse(booster.can_enter_terminal(10.0, -3.0, 1.0, 20.0, 4.0, 1.0, 15.0))    # Too tilted
        self.assertFalse(booster.can_enter_terminal(10.0, -3.0, 1.0, 5.0, 22.0, 1.0, 15.0))    # Attitude error too large
        self.assertFalse(booster.can_enter_terminal(10.0, -3.0, 6.0, 4.0, 3.0, 1.0, 15.0))     # Horizontal speed too high
        self.assertTrue(booster.can_enter_terminal(24.0, -2.5, 0.8, 3.0, 2.0, 1.5, 3.0))       # Nominal clean handoff
        self.assertTrue(booster.can_enter_terminal(10.0, -4.0, 2.5, 6.0, 4.0, 1.0, 200.0, divert_vertical=True))

    def test_fix5_off_pad_effective_foot_agl_uses_live_radar(self) -> None:
        lz1 = bodies.KSC_LANDING_ZONES["lz_1"]
        r_pad = _latlon_to_bf(lz1.lat, lz1.lon, KERBIN_R + lz1.deck_alt_m)
        com_feet = 20.0

        # 250 m off-pad over a +50 m higher hill (119.12 m ASL): geom says 70 m, radar says 20 m -> MUST return 20 m!
        r_off_hill = _latlon_to_bf(lz1.lat + 0.024, lz1.lon, KERBIN_R + lz1.deck_alt_m + 90.0)
        foot_hill = booster.compute_effective_foot_agl(
            r_off_hill, r_pad, com_feet, radar_m=40.0, apron_radius_m=lz1.apron_radius_m
        )
        self.assertAlmostEqual(foot_hill, 20.0, places=3)

        # 250 m off-pad over lower terrain (39.12 m ASL): geom says 10 m, radar says 40 m -> returns live radar 40 m.
        r_off_valley = _latlon_to_bf(lz1.lat + 0.024, lz1.lon, KERBIN_R + lz1.deck_alt_m + 30.0)
        foot_valley = booster.compute_effective_foot_agl(
            r_off_valley, r_pad, com_feet, radar_m=60.0, apron_radius_m=lz1.apron_radius_m
        )
        self.assertAlmostEqual(foot_valley, 40.0, places=3)

        # Off-pad with radar unavailable falls back cleanly to pad-relative geometric height.
        foot_no_radar = booster.compute_effective_foot_agl(
            r_off_hill, r_pad, com_feet, radar_m=None, apron_radius_m=lz1.apron_radius_m
        )
        self.assertAlmostEqual(foot_no_radar, 70.0, delta=0.5)

        # Inside pad apron (<= 45 m) with radar agreeing within 10 m -> returns radar height.
        r_on_pad = _latlon_to_bf(lz1.lat + 0.001, lz1.lon, KERBIN_R + lz1.deck_alt_m + 45.0)
        foot_on_pad = booster.compute_effective_foot_agl(
            r_on_pad, r_pad, com_feet, radar_m=46.5, apron_radius_m=lz1.apron_radius_m
        )
        self.assertAlmostEqual(foot_on_pad, 26.5, places=3)

    def test_fix6_should_start_braking_consistency_and_vertical_1km_hop(self) -> None:
        lz1 = bodies.KSC_LANDING_ZONES["lz_1"]
        r_pad = _latlon_to_bf(lz1.lat, lz1.lon, KERBIN_R + lz1.deck_alt_m)
        u_pad = pdg.unit(r_pad)
        r_aim = pdg.add(pdg.scale(u_pad, pdg.norm(r_pad) + 19.0), pdg.scale(u_pad, pdg.AIM_ALT_M))
        v_aim = pdg.scale(u_pad, -pdg.AIM_DESCENT_MS)

        # Run 2 state at 1,673 m AGL with 1,040 m horizontal miss: with max_tilt_deg=25, should NOT ignite prematurely
        # based on unclamped 45 deg sideways thrust!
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

        # At true lower ignition point, should_start_braking t_go & cmd_dir match compute_pdg_command (zero t_go cliff!).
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
        self.assertLess(abs(tgo_s - tgo_p), 0.5, msg=f"t_go cliff: {tgo_s:.1f} -> {tgo_p:.1f} s")
        ang_diff = math.degrees(math.acos(max(-1.0, min(1.0, pdg.dot(dir_s, dir_p)))))
        self.assertLess(ang_diff, 0.5, msg=f"Attitude jump at ignition: {ang_diff:.2f} deg")

        # Pure-Python closed-loop 1.0 km straight-up vertical hop simulation (Prometheus 1 FT-1B profile).
        pad_launch = bodies.LandingPad("KSC LaunchPad", "Kerbin", KSC_PAD_LAT, KSC_PAD_LON, KSC_PAD_ALT_M, 15.0, 30.0)
        r_start = _latlon_to_bf(KSC_PAD_LAT, KSC_PAD_LON, KERBIN_R + KSC_PAD_ALT_M + 21.5)
        sim = _Booster3DofSim(
            r_bf=r_start,
            v_bf=(0.0, 0.0, 0.0),
            mass_kg=157_500.0,
            dry_mass_kg=102_530.0,
            pad=pad_launch,
            on_clamps=True,
            vac_thrust_per_eng_n=1_050_000.0,
            realistic_authority=True,
        )

        hovered_high = False
        boost_min_thr = 1.0
        stowed_flap_actuated = False

        def _step_vert(dt: float) -> None:
            nonlocal hovered_high, boost_min_thr, stowed_flap_actuated
            u = pdg.unit(sim.r_bf)
            v_up = pdg.dot(sim.v_bf, u)
            alt_above_pad = pdg.norm(sim.r_bf) - (KERBIN_R + KSC_PAD_ALT_M) - (sim._com_to_nozzles_m() + (0.78 if sim.legs_deployed else 0.0))
            thr = float(sim.control.throttle)
            for fp in (*sim.fwd_flaps, *sim.aft_flaps):
                cs = fp.control_surface
                if not cs.deployed and (cs.pitch_enabled or cs.yaw_enabled or cs.roll_enabled):
                    stowed_flap_actuated = True
            if sim.clamps_released and sim.sit == "flying":
                if thr > 0.0 and v_up > 15.0:
                    boost_min_thr = min(boost_min_thr, thr)
                if thr > 0.05 and v_up < 0.0 and alt_above_pad > 80.0 and v_up > -5.0:
                    hovered_high = True
            sim.step(dt)

        with (
            patch("fsw.booster.time.sleep", side_effect=_step_vert),
            patch("fsw.booster.time.monotonic", side_effect=lambda: sim.mono),
            patch("fsw.booster.play_jingle"),
            patch("fsw.booster.record_sample"),
            patch("fsw.booster.record_event"),
            patch("fsw.booster.wait_until_settled", return_value=Ok("settled")),
        ):
            res = booster.hop_booster_to_pad(
                sim.ctx,
                pad_launch,
                apex_alt_m=1000.0,
                ascent_engines=4,
                landing_engines=3,
                use_flaps=True,
                touchdown_speed=1.5,
                leg_deploy_alt_m=250.0,
                wait_comms=False,
            )

        self.assertIsInstance(res, Ok, msg=f"1.0 km vertical hop failed: {res}")
        self.assertFalse(stowed_flap_actuated)
        self.assertGreaterEqual(boost_min_thr, 0.75, msg=f"BOOST tapered too low: {boost_min_thr:.2f}")
        self.assertFalse(hovered_high, msg="1.0 km vertical hop over-braked into high hover!")
        self.assertGreater(sim.max_alt_m, 800.0)
        self.assertLess(sim.max_alt_m, 1200.0)
        self.assertLess(sim.miss_m, 5.0, msg=f"1.0 km vertical hop miss {sim.miss_m:.2f} m >= 5.0 m")
        self.assertLess(sim.touchdown_speed_ms, 2.0, msg=f"Hard TD: {sim.touchdown_speed_ms:.2f} m/s")


FT1B_PAD = bodies.LandingPad("KSC Launch Pad", "Kerbin", KSC_PAD_LAT, KSC_PAD_LON, 72.40, 15.0, 30.0)


class _RpcLatencyProxy:
    """Wrap a mock kRPC object so every property read/write or method call advances sim time by one RPC."""

    def __init__(self, target, tick) -> None:
        object.__setattr__(self, "_target", target)
        object.__setattr__(self, "_tick", tick)

    def _wrap(self, val):
        if isinstance(val, (list, tuple)) and val and not isinstance(val[0], (int, float, str, bool)):
            return [self._wrap(x) for x in val]
        if val is None or isinstance(val, (int, float, str, bool, tuple, list)):
            return val
        return _RpcLatencyProxy(val, self._tick)

    def __getattr__(self, name):
        val = getattr(self._target, name)
        if callable(val) and not isinstance(val, SimpleNamespace):

            def _call(*args, **kwargs):
                self._tick()
                return self._wrap(val(*args, **kwargs))

            return _call
        self._tick()
        return self._wrap(val)

    def __setattr__(self, name, value) -> None:
        self._tick()
        setattr(self._target, name, value)


def _ft1b_sim(**kwargs) -> _Booster3DofSim:
    """Exact FT-1B profile: 157.1 t clampless booster standing on the KSC Launch Pad deck."""
    r_start = _latlon_to_bf(KSC_PAD_LAT, KSC_PAD_LON, KERBIN_R + FT1B_PAD.deck_alt_m + 22.4)
    return _Booster3DofSim(
        r_bf=r_start,
        v_bf=(0.0, 0.0, 0.0),
        mass_kg=157_100.0,
        dry_mass_kg=102_531.0,
        pad=FT1B_PAD,
        on_clamps=False,
        vac_thrust_per_eng_n=1_050_000.0,
        off_pad_alt_m=67.6,
        **kwargs,
    )


def _fly_ft1b_hop(sim: _Booster3DofSim, *, ignition_delay_s: float = 0.0, step=None, ctx=None) -> tuple[object, dict]:
    """Fly the FT-1B 1.0 km 3->3 hop; optionally hold back `ignite` for `ignition_delay_s` of sim time."""
    info: dict = {"t_ignite": None, "calls_com": 0, "ign_state": None}
    real_ssb = pdg.should_start_braking
    real_com = booster.measure_com_to_feet_m

    def _delayed(*args, **kwargs):
        out = real_ssb(*args, **kwargs)
        if out[0] and info["t_ignite"] is None:
            info["t_ignite"] = sim.ut
            foot = pdg.norm(sim.r_bf) - (KERBIN_R + FT1B_PAD.deck_alt_m) - (sim._com_to_nozzles_m() + 0.78)
            info["ign_state"] = (foot, pdg.dot(sim.v_bf, pdg.unit(sim.r_bf)))
        if out[0] and (sim.ut - info["t_ignite"]) < ignition_delay_s:
            return (False, *out[1:])
        return out

    def _count_com(*args, **kwargs):
        info["calls_com"] += 1
        return real_com(*args, **kwargs)

    with (
        patch("fsw.booster.time.sleep", side_effect=step or (lambda dt: sim.step(dt))),
        patch("fsw.booster.time.monotonic", side_effect=lambda: sim.mono),
        patch("fsw.booster.play_jingle"),
        patch("fsw.booster.record_sample"),
        patch("fsw.booster.record_event"),
        patch("fsw.booster.wait_until_settled", return_value=Ok("settled")),
        patch("fsw.booster.should_start_braking", side_effect=_delayed),
        patch("fsw.booster.measure_com_to_feet_m", side_effect=_count_com),
    ):
        res = booster.hop_booster_to_pad(
            ctx or sim.ctx,
            FT1B_PAD,
            apex_alt_m=1000.0,
            ascent_engines=3,
            landing_engines=3,
            use_flaps=True,
            touchdown_speed=1.5,
            wait_comms=False,
        )
    return res, info


class TestFt1bConsensusFixes(unittest.TestCase):
    """FT-1B post-flight consensus spec: zero-stall ignition, O(1) CoM, trigger margin, honest outcomes."""

    def test_ft1b_hop_survives_injected_ignition_latency_and_hits_apex(self) -> None:
        for delay in (0.0, 0.5, 1.5, 2.0):
            sim = _ft1b_sim()
            res, info = _fly_ft1b_hop(sim, ignition_delay_s=delay)
            self.assertIsInstance(res, Ok, msg=f"delay {delay}: {res}")
            self.assertLess(sim.touchdown_speed_ms, 2.0, msg=f"delay {delay}: {sim.touchdown_speed_ms:.2f} m/s")
            self.assertLess(sim.miss_m, 5.0)
            self.assertEqual(info["calls_com"], 1, "CoM-to-feet must be measured exactly once (on the pad)")
            foot_apex = sim.max_alt_m - (sim._com_to_nozzles_m() + 0.78)
            self.assertGreater(foot_apex, 980.0)
            self.assertLess(foot_apex, 1020.0)
            assert sim.leg_deploy_alt_seen is not None
            self.assertGreater(sim.leg_deploy_alt_seen, 250.0)  # 4.0 s ALR_Deploy needs the 320 m / 8 s gate
            # Ignition decision leaves >= 2.0 s to the vertical point of no return even with zero drag credit
            # (FT-1B flew with 0.9 s): 100% thrust net decel ~8.7 m/s^2 against 9.76 m/s^2 free fall.
            foot_ign, v_ign = info["ign_state"]
            self.assertGreaterEqual(pdg.vertical_pnr_time_s(foot_ign - 3.0, -v_ign, 9.76, 8.7), 2.0)

    def test_ft1b_hop_with_5ms_per_rpc_ignites_same_tick_and_never_stalls(self) -> None:
        sim = _ft1b_sim()
        marks: dict = {"t_thr": None, "ticks": [], "last_sleep": None, "bbox": 0}

        def _rpc() -> None:
            sim.step(0.005)

        def _sleep(dt: float) -> None:
            sim.step(dt)
            moving = pdg.norm(sim.v_bf) > 1.0
            if marks["last_sleep"] is not None and sim.sit == "flying" and moving and marks.get("was_moving"):
                marks["ticks"].append((sim.ut - marks["last_sleep"], float(sim.control.throttle), sim.legs_deployed))
            marks["last_sleep"] = sim.ut
            marks["was_moving"] = moving

        orig_bbox = sim.alr_part.bounding_box

        def _bbox(rf):
            marks["bbox"] += 1 if sim.clamps_released and pdg.norm(sim.v_bf) > 1.0 else 0
            return orig_bbox(rf)

        sim.alr_part.bounding_box = _bbox
        ctx = MagicMock()
        ctx.autowarp = False
        ctx.recorder = None
        ctx.conn.trajectories = None
        ctx.sc = sim.ctx.sc
        ctx.vessel = _RpcLatencyProxy(sim.ctx.vessel, _rpc)

        real_cmd = booster._command_ignition

        def _spy_ignition(*args, **kwargs):
            t0 = sim.ut
            out = real_cmd(*args, **kwargs)
            marks["t_thr"] = sim.ut - t0
            marks["thr0"] = out
            return out

        with patch("fsw.booster._command_ignition", side_effect=_spy_ignition):
            res, info = _fly_ft1b_hop(sim, step=_sleep, ctx=ctx)

        self.assertIsInstance(res, Ok, msg=str(res))
        self.assertLess(sim.touchdown_speed_ms, 2.0)
        # Decision -> attitude + throttle on the wire: exactly two RPCs (10 ms at 5 ms/RPC), far below 0.1 s.
        self.assertIsNotNone(marks["t_thr"])
        self.assertLess(marks["t_thr"], 0.1)
        self.assertAlmostEqual(marks["t_thr"], 0.010, places=6)
        self.assertGreater(marks["thr0"], 0.5)
        self.assertEqual(info["calls_com"], 1)
        self.assertEqual(marks["bbox"], 0, "no bounding_box scan may run in flight")
        # No guidance tick stalls (the FT-1B flight had 0.5-2.0 s ticks): powered ticks stay under 0.30 s
        # even on the leg-deploy and post-ignition flap-stow ticks.
        powered = [dt for dt, thr, _ in marks["ticks"] if thr > 0.0]
        self.assertTrue(powered)
        self.assertLess(max(powered), 0.30, msg=f"max powered tick {max(powered):.3f} s")
        self.assertTrue(any(legs for _, _, legs in marks["ticks"]))

    def test_o1_anchor_com_tracking_follows_burnoff_and_clamps(self) -> None:
        sim = _ft1b_sim()
        v = sim.ctx.vessel
        hw = booster.scan_booster_hardware(v)
        self.assertLessEqual(len(hw.thermal_parts), 5)
        self.assertEqual(len(hw.fwd_flaps), 2)
        self.assertEqual(len(hw.leg_modules), 1)
        com0 = booster.measure_com_to_feet_m(v)
        offset = booster.calibrate_anchor_to_feet(v, hw, com0)
        assert offset is not None
        self.assertAlmostEqual(offset, 2.28, places=6)  # nozzle offset 1.5 m + 0.78 m leg drop
        for mass in (157_100.0, 140_000.0, 120_000.0, 102_531.0):
            sim.mass_kg = mass
            live = booster.track_com_to_feet_m(hw.anchor_part.position("vref"), hw.anchor_to_feet_m, com0)
            self.assertAlmostEqual(live, sim._com_to_nozzles_m() + 0.78, places=6)
        self.assertLess(live, com0 - 3.0)  # CoM moved > 3 m toward the tail as tanks drained
        # +Y is nose-ward: an anchor *above* the CoM would be a sign error and must clamp, not go negative.
        self.assertEqual(booster.track_com_to_feet_m((0.0, 500.0, 0.0), offset, com0), max(1.0, 0.5 * com0))
        self.assertEqual(booster.track_com_to_feet_m((0.0, -500.0, 0.0), offset, com0), 1.75 * com0 + 2.0)
        self.assertEqual(booster.track_com_to_feet_m(None, offset, com0), com0)
        self.assertEqual(booster.track_com_to_feet_m((0.0, float("nan"), 0.0), offset, com0), com0)
        self.assertEqual(booster.track_com_to_feet_m((0.0, -19.0, 0.0), None, com0), com0)

    def test_cached_flap_and_leg_handles_avoid_part_scans(self) -> None:
        sim = _ft1b_sim()
        reads = {"n": 0}
        hw = booster.scan_booster_hardware(sim.ctx.vessel)
        booster.set_flaps(sim.ctx.vessel, forward=False, aft=False, hardware=hw)
        probe = _RpcLatencyProxy(sim.ctx.vessel, lambda: reads.__setitem__("n", reads["n"] + 1))
        for handle in (*hw.fwd_flaps, *hw.aft_flaps):
            handle.surface = _RpcLatencyProxy(handle.surface, probe._tick)
        hw.leg_events = [[_RpcLatencyProxy(ev, probe._tick) for ev in evs] for evs in hw.leg_events]

        self.assertEqual(booster.set_flaps(probe, forward=True, aft=False, hardware=hw), 2)
        self.assertEqual(reads["n"], 6)  # 2 flaps x (pitch, yaw, deployed) writes; zero part scan
        self.assertTrue(all(p.control_surface.deployed and p.control_surface.pitch_enabled for p in sim.fwd_flaps))
        reads["n"] = 0
        self.assertEqual(booster.set_flaps(probe, forward=True, aft=False, hardware=hw), 0)
        self.assertEqual(reads["n"], 0)  # unchanged request costs zero RPCs

        reads["n"] = 0
        self.assertEqual(booster.deploy_landing_legs(probe, deployed=True, hardware=hw), 1)
        self.assertTrue(sim.legs_deployed)
        self.assertLessEqual(reads["n"], 4)  # gui_name + active + trigger on the cached event
        self.assertEqual(booster.deploy_landing_legs(probe, deployed=True, hardware=hw), 0)

    def test_telemetry_streams_are_used_and_always_removed(self) -> None:
        removed: list[str] = []

        class _FakeStream:
            def __init__(self, fn, tag) -> None:
                self._fn, self._tag = fn, tag

            def __call__(self):
                return self._fn()

            def remove(self) -> None:
                removed.append(self._tag)

        class _FakeConn:
            supports_streams = True

            def __init__(self) -> None:
                self.added = 0
                self.fail_at: int | None = None

            def add_stream(self, func, *args):
                self.added += 1
                if self.fail_at is not None and self.added >= self.fail_at:
                    raise RuntimeError("stream refused")
                return _FakeStream(lambda: func(*args), f"s{self.added}")

        state = {"alt": 500.0, "calls": 0}
        fl = SimpleNamespace(surface_altitude=480.0, drag_acceleration=(0.0, 0.5, 0.0), g_force=1.9)

        class _V:
            reference_frame = "vref"
            mass = 149_000.0
            available_thrust = 2.7e6
            thrust = 0.0
            situation = SimpleNamespace(name="flying")

            def position(self, _rf):
                state["calls"] += 1
                return (600_000.0 + state["alt"], 0.0, 0.0)

            def velocity(self, _rf):
                return (-80.0, 0.0, 0.0)

            def direction(self, _rf):
                return (1.0, 0.0, 0.0)

            def flight(self, _rf=None):
                return fl

        anchor = SimpleNamespace(position=lambda _rf: (0.0, -17.0, 0.0))
        conn = _FakeConn()
        ctx = SimpleNamespace(conn=conn, sc=SimpleNamespace(ut=1234.5))
        with booster.BoosterTelemetry(ctx, _V(), "bf", anchor_part=anchor) as telem:
            self.assertTrue(telem.streaming)
            n_streams = conn.added
            self.assertGreaterEqual(n_streams, 12)
            st = telem.snapshot()
            self.assertEqual((st.sit, st.radar_m, st.g_force, st.anchor_pos), ("flying", 480.0, 1.9, (0.0, -17.0, 0.0)))
            self.assertEqual(st.drag_accel_bf, (0.0, 0.5, 0.0))
            self.assertAlmostEqual(st.ut, 1234.5)
        self.assertEqual(len(removed), n_streams)  # context exit removed every stream
        self.assertFalse(telem.streaming)

        # A refused stream rolls everything back and falls back to direct reads (mocks / degraded server).
        removed.clear()
        conn2 = _FakeConn()
        conn2.fail_at = 5
        telem2 = booster.BoosterTelemetry(SimpleNamespace(conn=conn2, sc=SimpleNamespace(ut=1.0)), _V(), "bf")
        self.assertFalse(telem2.streaming)
        self.assertEqual(len(removed), 4)
        self.assertEqual(telem2.snapshot().radar_m, 480.0)

        # MagicMock connections (unit tests) never open streams.
        self.assertFalse(booster.BoosterTelemetry(MagicMock(), _V(), "bf").streaming)

    def test_descent_closes_its_telemetry_on_keyboard_interrupt(self) -> None:
        r0 = _latlon_to_bf(KSC_PAD_LAT, KSC_PAD_LON, KERBIN_R + FT1B_PAD.deck_alt_m + 600.0)
        sim = _Booster3DofSim(r_bf=r0, v_bf=pdg.scale(pdg.unit(r0), -60.0), mass_kg=149_000.0, dry_mass_kg=102_531.0,
                              pad=FT1B_PAD, on_clamps=False)
        closed: list[bool] = []
        real_close = booster.BoosterTelemetry.close
        steps = {"n": 0}

        def _step(dt: float) -> None:
            steps["n"] += 1
            if steps["n"] == 2:
                self.assertTrue(all(abs(e.gimbal_limit - 0.35) < 1e-6 for e in sim.engines if e.active))
            if steps["n"] > 20:
                raise KeyboardInterrupt
            sim.step(dt)

        def _spy_close(self) -> None:
            closed.append(True)
            real_close(self)

        with (
            patch("fsw.booster.time.sleep", side_effect=_step),
            patch("fsw.booster.time.monotonic", side_effect=lambda: sim.mono),
            patch("fsw.booster.record_sample"),
            patch("fsw.booster.record_event"),
            patch.object(booster.BoosterTelemetry, "close", _spy_close),
        ):
            with self.assertRaises(KeyboardInterrupt):
                booster._run_powered_descent(
                    sim.ctx, FT1B_PAD, r_pad_deck=_latlon_to_bf(KSC_PAD_LAT, KSC_PAD_LON, KERBIN_R + FT1B_PAD.deck_alt_m),
                    mu=KERBIN_MU, omega_vec=KERBIN_OMEGA, body_frame="srf", touchdown_speed=1.5, leg_deploy_alt_m=320.0,
                )
        self.assertEqual(closed, [True])
        self.assertTrue(all(abs(e.gimbal_limit - 1.0) < 1e-6 for e in sim.engines))

    def test_hard_impact_is_failed_not_tipped_and_reports_pre_contact_speed(self) -> None:
        self.assertTrue(booster.is_hard_impact(66.1, 1.5))
        self.assertTrue(booster.is_hard_impact(5.1, 1.5))
        self.assertFalse(booster.is_hard_impact(3.4, 1.5))
        self.assertFalse(booster.is_hard_impact(6.0, 3.0))  # 2.5 x touchdown_speed = 7.5 m/s
        self.assertTrue(booster.is_hard_impact(1.5, 1.5, parts_now=30, parts_initial=33))

        # FT-1B replay: 3 engines lit ~310 m foot AGL at -102 m/s cannot stop; the sim zeroes velocity on contact.
        r0 = _latlon_to_bf(KSC_PAD_LAT, KSC_PAD_LON, KERBIN_R + FT1B_PAD.deck_alt_m + 330.0)
        sim = _Booster3DofSim(r_bf=r0, v_bf=pdg.scale(pdg.unit(r0), -102.0), mass_kg=148_840.0, dry_mass_kg=102_531.0,
                              pad=FT1B_PAD, on_clamps=False)
        for eng in sim.engines[3:]:
            eng.active = False
        with (
            patch("fsw.booster.time.sleep", side_effect=lambda dt: sim.step(dt)),
            patch("fsw.booster.time.monotonic", side_effect=lambda: sim.mono),
            patch("fsw.booster.play_jingle"),
            patch("fsw.booster.record_sample"),
            patch("fsw.booster.record_event") as rec_event,
            patch("fsw.booster.wait_until_settled", return_value=Tipped(pitch_deg=-5.9, detail="tipped")) as settle,
            self.assertLogs("oops.booster", level="INFO") as logs,
        ):
            res = booster._run_powered_descent(
                sim.ctx, FT1B_PAD, r_pad_deck=_latlon_to_bf(KSC_PAD_LAT, KSC_PAD_LON, KERBIN_R + FT1B_PAD.deck_alt_m),
                mu=KERBIN_MU, omega_vec=KERBIN_OMEGA, body_frame="srf", touchdown_speed=1.5, leg_deploy_alt_m=320.0,
            )
        self.assertIsInstance(res, Failed, msg=str(res))
        self.assertGreater(sim.touchdown_speed_ms, 55.0)
        self.assertIn("Hard impact", res.reason)
        reported = float(res.reason.split("(")[1].split(" m/s")[0])
        self.assertAlmostEqual(reported, sim.touchdown_speed_ms, delta=1.5)  # pre-contact, not the 0 m/s post-contact
        settle.assert_not_called()
        self.assertTrue(any("Hard Impact" in str(c.args[2]) for c in rec_event.call_args_list))
        self.assertTrue(any("post-contact 0.00 m/s" in line for line in logs.output))

    def test_pdg_floor_penalty_dominates_headroom_and_keeps_nominal_peak_throttle(self) -> None:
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

        # 28 m above aim at -20 m/s needs ~91% thrust: the old scorer stretched t_go to 9.3 s and dipped
        # 4.3 m through the clearance floor; now it flies the direct ~2.6 s solution above the floor.
        thr, _t_go, clr = _plan(28.0, -20.0, t_prev=2.6)
        self.assertGreaterEqual(clr, -1e-6)
        self.assertGreater(thr, 0.90)
        # FT-1B third braking iteration (already infeasible): never plan 61 m below the floor again.
        _, t_go3, clr3 = _plan(45.7, -75.6, t_prev=9.0, amax=18.8)
        self.assertLess(t_go3, 4.0)
        self.assertGreater(clr3, -5.0)

        # Nominal closed loop from the 85% trigger state keeps peak throttle at the ~0.90 headroom limit.
        h = (80.0**2 - 1.5**2) / (2.0 * (0.85 * a_max - 9.76))
        v_now, t_prev, peak = -80.0, None, 0.0
        for _ in range(600):
            thr, t_prev, _ = _plan(h, v_now, t_prev=t_prev)
            peak = max(peak, thr)
            if h <= 1.0:
                break
            for _ in range(5):
                v_now += (thr * a_max - 9.76) * 0.01
                h += v_now * 0.01
        self.assertLessEqual(h, 1.0)
        self.assertGreater(v_now, -6.0)
        self.assertLess(peak, 0.93)

    def test_trigger_reserve_cap_lead_time_and_pnr_guard(self) -> None:
        g = 9.81
        # 35% net-deceleration reserve cap: 0.835 at TWR 1.9, unchanged 0.72 above TWR 3, default path untouched.
        self.assertAlmostEqual(pdg.adaptive_pdg_limits(1.9 * g, g, net_reserve_frac=0.35)[2], (1.0 + 0.65 * 0.9) / 1.9)
        self.assertAlmostEqual(pdg.adaptive_pdg_limits(1.9 * g, g)[2], 0.85)
        self.assertAlmostEqual(pdg.adaptive_pdg_limits(3.5 * g, g, net_reserve_frac=0.35)[2], pdg.SUICIDE_TRIGGER_FRAC)
        self.assertEqual(pdg.adaptive_pdg_limits(2.5 * g, g, net_reserve_frac=0.35)[:2], pdg.adaptive_pdg_limits(2.5 * g, g)[:2])

        # vertical_pnr_time_s: FT-1B logged trigger state (523 m, -82.7 m/s) had < 1 s to the point of no return.
        t_pnr = pdg.vertical_pnr_time_s(523.0, 82.7, 8.7, 9.4)
        self.assertGreater(t_pnr, 0.8)
        self.assertLess(t_pnr, 1.05)
        self.assertEqual(pdg.vertical_pnr_time_s(300.0, 102.5, 8.7, 9.4), 0.0)  # actual ignition state: already past
        v1, h1 = 82.7 + 8.7 * t_pnr, 523.0 - 82.7 * t_pnr - 0.5 * 8.7 * t_pnr**2
        self.assertAlmostEqual(v1 * v1 / (2.0 * 9.4), h1, places=6)

        r_aim = (KERBIN_R + 72.4 + 19.1 + 25.0, 0.0, 0.0)
        v_aim = (-1.5, 0.0, 0.0)
        a_max = 18.58

        def _ignite(foot: float, v_ms: float, **kw) -> bool:
            r = (KERBIN_R + 72.4 + 19.1 + foot, 0.0, 0.0)
            return pdg.should_start_braking(
                r, (v_ms, 0.0, 0.0), r_aim, v_aim, KERBIN_MU, KERBIN_OMEGA, a_max,
                drag_accel_bf=(0.18, 0.0, 0.0), max_tilt_deg=25.0, **kw,
            )[0]

        # FT-1B coast states: the legacy trigger first fired near 544 m / -80.5 m/s (1.25 s of margin).
        self.assertFalse(_ignite(620.0, -72.0))
        self.assertTrue(_ignite(540.0, -81.0))
        # Lead time + reserve cap + PNR guard fire ~1 s earlier, when >= 2.0 s of latency margin remains.
        kw = dict(lead_time_s=0.75, net_reserve_frac=0.35, pnr_guard_s=2.25)
        self.assertTrue(_ignite(640.0, -70.0, **kw))
        self.assertFalse(_ignite(760.0, -52.0, **kw))
        self.assertGreaterEqual(pdg.vertical_pnr_time_s(640.0 - 3.0, 70.0, 9.76 - 0.18, a_max - 9.58), 2.0)
        # The PNR guard alone ignites a state the legacy peak-thrust trigger would still wave through.
        self.assertFalse(_ignite(640.0, -70.0))
        self.assertTrue(_ignite(640.0, -70.0, pnr_guard_s=2.25))
        self.assertTrue(pdg.should_start_braking is hopper.should_start_braking)

        clock = booster._LoopClock()
        self.assertAlmostEqual(clock.lead_time_s(), 0.75)
        clock.dt_ema = 0.25
        self.assertAlmostEqual(clock.lead_time_s(), 0.95)
        clock.dt_ema = 2.0
        self.assertAlmostEqual(clock.lead_time_s(), 1.50)

    def test_loop_watchdog_warns_on_slow_tick_and_ms_log_timestamps_parse(self) -> None:
        import logging

        from mc.server import runner
        from tools import status

        clock = booster._LoopClock()
        self.assertIsNone(clock.tick(100.0, 0.0, "BRAKING"))
        with self.assertNoLogs("oops.booster", level="WARNING"):
            self.assertAlmostEqual(clock.tick(100.05, 0.05, "BRAKING"), 0.05)
        with self.assertLogs("oops.booster", level="WARNING") as logs:
            self.assertAlmostEqual(clock.tick(100.55, 0.55, "BRAKING"), 0.5)
        self.assertIn("exceeds 150 ms watchdog", logs.output[0])
        self.assertEqual(clock.slow_ticks, 1)
        clock.reset()
        self.assertIsNone(clock.tick(105.0, 5.0, "COAST"))  # housekeeping gap after reset() is not a stall

        fmt = logging.Formatter("%(asctime)s.%(msecs)03d %(levelname)-6s [%(name)s] %(message)s", datefmt="%Y-%m-%d %H:%M:%S")
        src = Path(__file__).resolve().parents[1] / "fsw" / "log.py"
        self.assertIn('"%(asctime)s.%(msecs)03d %(levelname)-6s [%(name)s] %(message)s"', src.read_text(encoding="utf-8"))
        for level, name in ((logging.DEBUG, "DEBUG"), (logging.INFO, "INFO")):
            line = fmt.format(logging.LogRecord("oops.booster", level, __file__, 1, "tick ok", (), None))
            self.assertRegex(line, r"^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}\.\d{3} ")
            m = runner.LOG_LINE_RE.match(line)
            assert m is not None, line
            self.assertEqual((len(m.group(1)), m.group(2), m.group(3), m.group(4)), (8, name, "oops.booster", "tick ok"))
            self.assertEqual(bool(status._DEBUG_LINE_RE.match(line)), level == logging.DEBUG)
        self.assertIsNotNone(runner.LOG_LINE_RE.match("2026-12-24 22:08:13 INFO   [oops.booster] legacy line"))

    def test_recorder_one_rpc_early_out_inside_min_dt_ut(self) -> None:
        import io

        from fsw.recorder import FlightRecorder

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
        # Inside the 0.25 s wall guard: zero RPCs. Past it but inside 1.0 s of UT: exactly one (`sc.ut`).
        self.assertFalse(rec.sample(_Ctx(), "coast", now_wall=50.1))
        self.assertEqual(reads, {"ut": 0, "vessel": 0})
        for wall in (50.3, 50.5, 50.9):
            self.assertFalse(rec.sample(_Ctx(), "coast", now_wall=wall))
        self.assertEqual(reads, {"ut": 3, "vessel": 0})
        # Forced samples and phase transitions still go on to read the vessel.
        for kwargs, phase in (({"force": True}, "coast"), ({}, "landing")):
            before = reads["vessel"]
            rec.sample(_Ctx(), phase, now_wall=51.0, **kwargs)
            self.assertEqual(reads["vessel"], before + 1)

    def test_foot_agl_blends_continuously_across_pad_edge(self) -> None:
        r_pad = _latlon_to_bf(KSC_PAD_LAT, KSC_PAD_LON, KERBIN_R + 72.4)
        u_pad = pdg.unit(r_pad)
        east = pdg.unit(pdg.cross((0.0, 1.0, 0.0), u_pad))

        def _foot(dist_m: float) -> float:
            r = pdg.add(pdg.scale(u_pad, pdg.norm(r_pad) + 319.1), pdg.scale(east, dist_m))
            geom = pdg.norm(r) - pdg.norm(r_pad)
            return booster.compute_effective_foot_agl(r, r_pad, 19.1, geom + 4.8, 30.0)  # ground 4.8 m below deck

        self.assertAlmostEqual(_foot(10.0), 300.0, delta=0.05)  # on the pad: deck-referenced
        self.assertAlmostEqual(_foot(75.0), 304.8, delta=0.05)  # well off the pad: live radar
        samples = [_foot(40.0 + 0.5 * i) for i in range(60)]
        self.assertLess(max(abs(b - a) for a, b in zip(samples, samples[1:])), 0.25)  # was a 4.8 m step at 45 m

    def test_land_booster_caches_thermal_parts_enables_entry_rcs_and_prearms_sas(self) -> None:
        self.assertTrue(booster.entry_rcs_wanted(200.0, 0.5, False))  # exo / upper atmosphere
        self.assertTrue(booster.entry_rcs_wanted(20_000.0, 8.0, False))  # large attitude error
        self.assertFalse(booster.entry_rcs_wanted(20_000.0, 1.0, True))
        self.assertTrue(booster.entry_rcs_wanted(5_500.0, 1.0, True))  # hysteresis band
        self.assertFalse(booster.entry_rcs_wanted(5_500.0, 1.0, False))

        base = dict(crew_count=0, alt_km=50.0, speed_ms=1800.0)
        self.assertFalse(booster.should_prearm_blackout_sas(**base, has_link=True, signal_strength=0.9, signal_ref=0.9))
        self.assertTrue(booster.should_prearm_blackout_sas(**base, has_link=True, signal_strength=0.4, signal_ref=0.9))
        self.assertFalse(booster.should_prearm_blackout_sas(**base, has_link=True, signal_strength=0.9, signal_ref=0.9, skin_k=700.0))
        self.assertFalse(booster.should_prearm_blackout_sas(crew_count=0, alt_km=55.0, speed_ms=1800.0, has_link=True, signal_strength=0.9, signal_ref=0.9, skin_k=1200.0))
        self.assertTrue(booster.should_prearm_blackout_sas(**base, has_link=True, signal_strength=0.9, signal_ref=0.9, skin_k=1150.0))
        self.assertTrue(booster.should_prearm_blackout_sas(**base, has_link=False))
        self.assertFalse(booster.should_prearm_blackout_sas(crew_count=1, alt_km=50.0, speed_ms=1800.0, has_link=False))
        self.assertFalse(booster.should_prearm_blackout_sas(crew_count=0, alt_km=50.0, speed_ms=900.0, has_link=False))
        self.assertFalse(booster.blackout_sas_cleared(alt_km=45.0, speed_ms=1700.0, has_link=True, signal_strength=0.4, signal_ref=0.9))
        self.assertTrue(booster.blackout_sas_cleared(alt_km=45.0, speed_ms=1700.0, has_link=True, signal_strength=0.8, signal_ref=0.9))
        self.assertTrue(booster.blackout_sas_cleared(alt_km=20.0, speed_ms=1700.0, has_link=False))

        lz1 = bodies.KSC_LANDING_ZONES["lz_1"]
        r0 = _latlon_to_bf(lz1.lat, lz1.lon, KERBIN_R + 55_000.0)
        sim = _Booster3DofSim(r_bf=r0, v_bf=pdg.scale(pdg.unit(r0), -1600.0), mass_kg=110_000.0, pad=lz1, on_clamps=False)
        comms = SimpleNamespace(can_communicate=True, signal_strength=0.9)
        sim.ctx.vessel.comms = comms
        skin_reads = {"other": 0}

        class _Hot:
            name = "nflv-fueltank-5-1"
            engine = None
            modules: list = []

            @property
            def skin_temperature(self) -> float:
                skin_reads["other"] += 1
                return 2500.0

        extra = _Hot()
        base_parts = type(sim.ctx.vessel).parts
        type(sim.ctx.vessel).parts = property(
            lambda self: SimpleNamespace(**{**vars(base_parts.fget(self)), "all": [*base_parts.fget(self).all, extra]})
        )
        seen: dict = {"rcs": [], "sas_live": None, "steps": 0}

        def _step(dt: float) -> None:
            seen["steps"] += 1
            comms.signal_strength = max(0.05, 0.9 - 0.02 * seen["steps"])
            sim.step(dt)
            seen["rcs"].append(bool(sim.control.rcs))
            if sim.control.sas and seen["sas_live"] is None:
                seen["sas_live"] = (comms.can_communicate, sim.control.sas_mode, comms.signal_strength)
            if seen["steps"] >= 60:
                raise KeyboardInterrupt

        try:
            with (
                patch("fsw.booster.time.sleep", side_effect=_step),
                patch("fsw.booster.time.monotonic", side_effect=lambda: sim.mono),
                patch("fsw.booster.record_sample"),
                patch("fsw.booster.record_event"),
            ):
                with self.assertRaises(KeyboardInterrupt):
                    booster.land_booster_at_pad(sim.ctx, lz1, landing_engines=3, wait_comms=False)
        finally:
            type(sim.ctx.vessel).parts = base_parts
        # Index 0 is the pre-entry engine-settle sleep; from the first ENTRY tick on RCS assists at ~0 dynamic pressure.
        self.assertTrue(all(seen["rcs"][1:]), "RCS must assist throughout exo/upper-atmosphere ENTRY")
        assert seen["sas_live"] is not None
        link_alive, sas_mode, signal = seen["sas_live"]
        self.assertTrue(link_alive, "SAS retrograde must be armed while the CommNet link is still alive")
        self.assertEqual(sas_mode, "retro")
        self.assertLess(signal, 0.5)
        self.assertEqual(skin_reads["other"], 0, "ENTRY must read only the cached thermal reference parts")

    def test_landing_twr_floor_steps_up_engines_and_leg_defaults(self) -> None:
        import inspect

        self.assertEqual(inspect.signature(booster.hop_booster_to_pad).parameters["leg_deploy_alt_m"].default, 320.0)
        self.assertEqual(inspect.signature(booster.land_booster_at_pad).parameters["leg_deploy_alt_m"].default, 320.0)
        sim = _ft1b_sim()
        v = sim.ctx.vessel
        with patch("fsw.booster.time.sleep"), self.assertLogs("oops.booster", level="WARNING") as logs:
            active, twr = booster._select_landing_engines_for_twr(v, v.orbit.body, 2, 149_000.0 * 9.81, label="Post-MECO")
        self.assertEqual(len(active), 3)  # 2 engines = TWR 1.25 < 1.50 -> stepped up to 3 (TWR 1.88)
        self.assertGreaterEqual(twr, 1.50)
        self.assertIn("stepping up to 3 engine(s)", logs.output[0])
        # A booster too heavy for any engine count fails cleanly before entry instead of crashing later.
        sim_heavy = _ft1b_sim()
        sim_heavy.mass_kg = 700_000.0
        with patch("fsw.booster.time.sleep"), patch("fsw.booster.record_sample"), patch("fsw.booster.record_event"):
            res = booster.land_booster_at_pad(sim_heavy.ctx, FT1B_PAD, landing_engines=2, wait_comms=False)
        self.assertIsInstance(res, Failed)
        self.assertIn("SL TWR", res.reason)


class TestGimbalLagAndTerminalFixes(unittest.TestCase):
    """Surgical Runs 2-5 fixes: lag-tuned AutoPilot, anti-climb & single-headroom PDG, TERMINAL centering, P2 cleanups."""

    def test_autopilot_lag_tuned_setters_verified_and_mock_safe(self) -> None:
        import json

        self.assertEqual(booster._BRAKING_RCS_ON_ERR_DEG, 4.0)
        self.assertEqual(booster._BRAKING_RCS_OFF_ERR_DEG, 2.0)

        ap_ns = SimpleNamespace()
        booster._configure_booster_autopilot(ap_ns, "srf", target_direction=(1.0, 0.0, 0.0))
        self.assertEqual(ap_ns.reference_frame, "srf")
        self.assertTrue(math.isnan(ap_ns.target_roll))
        self.assertEqual(ap_ns.target_direction, (1.0, 0.0, 0.0))
        self.assertTrue(ap_ns.auto_tune)
        self.assertEqual(ap_ns.time_to_peak, (1.5, 1.5, 1.5))
        self.assertEqual(ap_ns.overshoot, (0.01, 0.01, 0.01))
        self.assertEqual(ap_ns.max_angular_velocity, (0.25, 0.35, 0.25))
        self.assertEqual(ap_ns.pitch_yaw_attenuation_angle, 1.0)
        self.assertEqual(ap_ns.target_smoothing_time, 0.08)
        self.assertTrue(ap_ns.engaged)

        # Strict slotted fake autopilot without optional kRPC properties must never raise.
        class _SlottedFakeAP:
            __slots__ = ("reference_frame", "target_roll", "target_direction", "engaged")

            def __init__(self) -> None:
                self.reference_frame = None
                self.target_roll = 0.0
                self.target_direction = (0.0, 1.0, 0.0)
                self.engaged = False

        slotted = _SlottedFakeAP()
        booster._configure_booster_autopilot(slotted, "srf", target_direction=(0.0, 0.0, 1.0))
        self.assertTrue(slotted.engaged)
        self.assertEqual(slotted.target_direction, (0.0, 0.0, 1.0))

        # Verify every configured property exists with a non-null setter in GameData/kRPC/KRPC.SpaceCenter.json.
        krpc_json = Path(
            "/mnt/c/Program Files (x86)/Steam/steamapps/common/Kerbal Space Program/GameData/kRPC/KRPC.SpaceCenter.json"
        )
        if krpc_json.is_file():
            data = json.loads(krpc_json.read_text(encoding="utf-8"))
            services = data if isinstance(data, list) else [data]
            ap_cls = next(c for svc in services for c in svc.get("classes", ()) if c.get("name") == "AutoPilot")
            camel_to_prop = {p["name"]: p for p in ap_cls["properties"]}
            expected = {
                "ReferenceFrame": "class",
                "TargetRoll": "float",
                "TargetDirection": "tuple",
                "AutoTune": "bool",
                "TimeToPeak": "tuple",
                "Overshoot": "tuple",
                "MaxAngularVelocity": "tuple",
                "PitchYawAttenuationAngle": "double",
                "TargetSmoothingTime": "double",
                "Engaged": "bool",
            }
            for prop_name, expected_kind in expected.items():
                self.assertIn(prop_name, camel_to_prop, msg=f"Missing AutoPilot.{prop_name}")
                prop = camel_to_prop[prop_name]
                self.assertIsNotNone(prop["setter"], msg=f"AutoPilot.{prop_name} is read-only")
                self.assertEqual(prop["type"]["kind"], expected_kind)
            eng_cls = next(c for svc in services for c in svc.get("classes", ()) if c.get("name") == "Engine")
            eng_props = {p["name"]: p for p in eng_cls["properties"]}
            self.assertIn("GimbalLimit", eng_props)
            self.assertIsNotNone(eng_props["GimbalLimit"]["setter"])
            self.assertEqual(eng_props["GimbalLimit"]["type"]["kind"], "float")
            self.assertIn("Gimballed", eng_props)

    def test_pdg_anti_climb_scoring_single_headroom_and_aim_taper(self) -> None:
        # 2-stage altitude-tapered BRAKING/DIVERT tilt: 25 -> 10 deg (180..60 m), 10 -> 3 deg (60..28 m), 3 deg <= 28 m.
        self.assertAlmostEqual(booster.compute_booster_braking_tilt_deg(250.0), 25.0)
        self.assertAlmostEqual(booster.compute_booster_braking_tilt_deg(180.0), 25.0)
        self.assertAlmostEqual(booster.compute_booster_braking_tilt_deg(120.0), 17.5)
        self.assertAlmostEqual(booster.compute_booster_braking_tilt_deg(60.0), 10.0)
        self.assertAlmostEqual(booster.compute_booster_braking_tilt_deg(44.0), 6.5)
        self.assertAlmostEqual(booster.compute_booster_braking_tilt_deg(28.0), 3.0)
        self.assertAlmostEqual(booster.compute_booster_braking_tilt_deg(5.0), 3.0)

        # Clamped aim_alt: never above the booster down to 3.4 m AGL.
        self.assertAlmostEqual(booster.compute_booster_aim_alt_m(100.0), 25.0)
        self.assertAlmostEqual(booster.compute_booster_aim_alt_m(20.0), 12.0)
        self.assertAlmostEqual(booster.compute_booster_aim_alt_m(10.0), 6.0)
        self.assertAlmostEqual(booster.compute_booster_aim_alt_m(1.0), 2.0)
        for agl in (50.0, 30.0, 20.0, 12.0, 6.0, 4.0):
            self.assertLess(booster.compute_booster_aim_alt_m(agl), agl)

        # Run 3 (234839) state: 26 m above r_aim falling at -19.6 m/s (t_go_prev=4.1 s).
        # Must NOT jump to t_go ~ 7.3 s dip-and-climb where interior v_up(tau) > +1.3 m/s!
        r_aim = (KERBIN_R + 72.4 + 19.3 + 25.0, 0.0, 0.0)
        v_aim = (-1.5, 0.0, 0.0)
        g_vec = (-9.80, 0.0, 0.0)
        r_run3 = (r_aim[0] + 26.0, 0.0, 0.0)
        v_run3 = (-19.6, 0.0, 2.6)
        _, thr, t_go = pdg.compute_pdg_command(
            r_run3, v_run3, r_aim, v_aim, g_vec, max_accel=19.8, t_go_prev=4.1, max_tilt_deg=8.0
        )
        self.assertLess(t_go, 4.0, msg=f"Dip-and-climb t_go jump: {t_go:.2f} s")
        self.assertGreater(thr, 0.80)
        a0, a1, _, _ = pdg.pdg_eval(r_run3, v_run3, r_aim, v_aim, g_vec, t_go)
        ga0 = pdg.add(g_vec, a0)
        da = pdg.sub(a1, a0)
        for frac in (0.2, 0.4, 0.6, 0.8, 0.9):
            tau = frac * t_go
            vel = pdg.add(v_run3, pdg.add(pdg.scale(ga0, tau), pdg.scale(da, 0.5 * tau * tau / t_go)))
            self.assertLessEqual(vel[0], 0.25, msg=f"Interior climb v_up={vel[0]:+.2f} m/s at frac={frac}")

        # Single max(over_a0, over_a1) headroom scoring (Risk 3): when constant deceleration sits slightly
        # above nominal headroom (~0.92 * a_max > 0.90/0.86 limits), compute_pdg_command must pick the
        # balanced ~0.92 * a_max burn instead of slamming a0 -> 0.99 * a_max to keep a1 < 0.86 * a_max.
        a_max = 18.6
        a_const = 0.92 * a_max
        v0 = -30.0
        h_bal = (v0 * v0 - 1.5 * 1.5) / (2.0 * (a_const - 9.80))
        _, thr_bal, _ = pdg.compute_pdg_command(
            (r_aim[0] + h_bal, 0.0, 0.0), (v0, 0.0, 0.0), r_aim, v_aim, g_vec, a_max
        )
        self.assertLess(thr_bal, 0.95, msg=f"Double headroom penalty slammed a0 to {thr_bal:.3f}")
        self.assertGreater(thr_bal, 0.89)

    def test_terminal_handoff_g_floor_and_pad_centering(self) -> None:
        # Nominal <= 28 m handoff requires upright, damped state (tilt <= 10 deg, Hspd <= 4 m/s, err <= 15 deg).
        self.assertTrue(booster.can_enter_terminal(27.0, -5.5, 3.2, 7.5, 4.0, 2.0, 12.0))
        self.assertFalse(booster.can_enter_terminal(20.0, -3.5, 1.5, 11.0, 4.0, 2.0, 10.0))  # > 10 deg above 12 m
        # Emergency upright entry below 12 m (Run 5 state at 8.4 m: v_up=-5.4, err=25.5, tilt=22.0).
        self.assertTrue(
            booster.can_enter_terminal(8.4, -5.4, 2.6, 22.0, 25.5, 0.5, 500.0, divert_vertical=True, allow_emergency=True)
        )
        self.assertFalse(
            booster.can_enter_terminal(8.4, -15.0, 2.6, 22.0, 25.5, 0.5, 500.0, divert_vertical=True, allow_emergency=True)
        )

        # Dead-vertical lock <= 20 m (even with sideways drift) and gentle <= 3 deg retro velocity damping 20..28 m.
        u_up = (1.0, 0.0, 0.0)
        dir_lock, thr_lock = booster.compute_booster_terminal_command(
            15.0,
            -2.1,
            (0.0, 3.0, 0.0),
            u_up,
            9.81,
            20.0,
            1.5,
        )
        self.assertAlmostEqual(pdg.dot(dir_lock, u_up), 1.0, places=6)
        self.assertGreaterEqual(thr_lock * 20.0, 0.92 * 9.81 - 1e-6)

        dir_damp, thr_damp = booster.compute_booster_terminal_command(
            26.0,
            -3.8,
            (0.0, 2.0, 0.0),
            u_up,
            9.81,
            20.0,
            1.5,
        )
        self.assertLess(dir_damp[1], 0.0)  # Tilts gently against +Y horizontal drift in 20..28 m band
        tilt_damp = math.degrees(math.acos(max(-1.0, min(1.0, pdg.dot(dir_damp, u_up)))))
        self.assertLessEqual(tilt_damp, 3.05)
        self.assertGreater(thr_damp, 0.45)

        dir_quiet, _ = booster.compute_booster_terminal_command(
            26.0,
            -3.8,
            (0.0, 0.15, 0.0),
            u_up,
            9.81,
            20.0,
            1.5,
        )
        self.assertAlmostEqual(pdg.dot(dir_quiet, u_up), 1.0, places=6)  # Hspd <= 0.25 m/s locks dead vertical

    def test_land_booster_af50f_deploy_decoupled_from_blackout_and_p2_cleanups(self) -> None:
        # Dead helper _braking_available_thrust removed; _peak_skin_temp_k catches runtime RPC errors.
        self.assertFalse(hasattr(booster, "_braking_available_thrust"))

        class _BrokenPart:
            @property
            def skin_temperature(self) -> float:
                raise RuntimeError("detached part RPC error")

        ok_part = SimpleNamespace(skin_temperature=812.5)
        self.assertAlmostEqual(booster._peak_skin_temp_k(None, parts=[_BrokenPart(), ok_part]), 812.5)

        # Even if blackout SAS pre-arms above 50 km on signal decay while link is still alive,
        # crossing <= 50 km MUST still deploy AF-50F forward flaps cleanly!
        lz1 = bodies.KSC_LANDING_ZONES["lz_1"]
        r0 = _latlon_to_bf(lz1.lat, lz1.lon, KERBIN_R + 51_000.0)
        sim = _Booster3DofSim(
            r_bf=r0,
            v_bf=pdg.scale(pdg.unit(r0), -1700.0),
            mass_kg=110_000.0,
            pad=lz1,
            on_clamps=False,
        )
        comms = SimpleNamespace(can_communicate=True, signal_strength=0.9)
        sim.ctx.vessel.comms = comms
        state = {"ticks": 0, "sas_armed_before_50km": False, "fwd_deployed_under_blackout_sas": False}

        def _step_entry(dt: float) -> None:
            state["ticks"] += 1
            if state["ticks"] == 2:
                # Signal decays above 50 km while link stays alive -> pre-arms stock SAS retrograde.
                comms.signal_strength = 0.20
            sim.step(dt)
            alt_km = (pdg.norm(sim.r_bf) - KERBIN_R) / 1000.0
            if alt_km > 50.0 and sim.control.sas:
                state["sas_armed_before_50km"] = True
            if alt_km <= 50.0 and sim.control.sas and all(p.control_surface.deployed for p in sim.fwd_flaps):
                state["fwd_deployed_under_blackout_sas"] = True
                raise KeyboardInterrupt

        with (
            patch("fsw.booster.time.sleep", side_effect=_step_entry),
            patch("fsw.booster.time.monotonic", side_effect=lambda: sim.mono),
            patch("fsw.booster.record_sample"),
            patch("fsw.booster.record_event"),
        ):
            with self.assertRaises(KeyboardInterrupt):
                booster.land_booster_at_pad(sim.ctx, lz1, landing_engines=2, entry_mode="tail_first", wait_comms=False)

        self.assertTrue(state["sas_armed_before_50km"])
        self.assertTrue(state["fwd_deployed_under_blackout_sas"], "AF-50F failed to deploy at <= 50 km under blackout SAS")

    def test_ft1b_1km_hop_and_run5_divert_under_050s_gimbal_lag(self) -> None:
        # (a) FT-1B 1.0 km vertical hop with tau = 0.50 s first-order Fuji gimbal lag + mid-coast wind/pitch gust.
        sim_hop = _ft1b_sim(gimbal_lag_tau_s=0.50)
        gust_applied = {"done": False}
        gimbal_seq: list[float] = []
        sample_phases_in_descent: list[str] = []

        def _track_gimbal(sim_obj: _Booster3DofSim, seq: list[float]) -> None:
            active_limits = [round(float(e.gimbal_limit), 2) for e in sim_obj.engines if e.active]
            if active_limits:
                val = active_limits[0]
                if not seq or seq[-1] != val:
                    seq.append(val)

        def _step_hop(dt: float) -> None:
            _track_gimbal(sim_hop, gimbal_seq)
            u = pdg.unit(sim_hop.r_bf)
            v_up = pdg.dot(sim_hop.v_bf, u)
            if not gust_applied["done"] and v_up < -30.0:
                east = pdg.unit(pdg.cross((0.0, 1.0, 0.0), u))
                sim_hop.dir_bf = pdg.unit(
                    pdg.add(pdg.scale(u, math.cos(math.radians(6.0))), pdg.scale(east, math.sin(math.radians(6.0))))
                )
                sim_hop.v_bf = pdg.add(sim_hop.v_bf, pdg.scale(east, 2.5))
                gust_applied["done"] = True
            sim_hop.step(dt)

        def _spy_sample(_ctx, phase, **_kw) -> None:
            if sim_hop.sit == "flying" and pdg.dot(sim_hop.v_bf, pdg.unit(sim_hop.r_bf)) < -1.0 and sim_hop.control.throttle > 0.05:
                sample_phases_in_descent.append(str(phase))

        with (
            patch("fsw.booster.time.sleep", side_effect=_step_hop),
            patch("fsw.booster.time.monotonic", side_effect=lambda: sim_hop.mono),
            patch("fsw.booster.play_jingle"),
            patch("fsw.booster.record_sample", side_effect=_spy_sample),
            patch("fsw.booster.record_event"),
            patch("fsw.booster.wait_until_settled", return_value=Ok("settled")),
        ):
            res_hop = booster.hop_booster_to_pad(
                sim_hop.ctx,
                FT1B_PAD,
                apex_alt_m=1000.0,
                ascent_engines=3,
                landing_engines=3,
                use_flaps=True,
                touchdown_speed=1.5,
                wait_comms=False,
            )

        self.assertIsInstance(res_hop, Ok, msg=f"FT-1B 0.50s gimbal-lag hop failed: {res_hop}")
        self.assertEqual(sim_hop.ap.time_to_peak, (1.5, 1.5, 1.5))
        self.assertEqual(sim_hop.ap.max_angular_velocity, (0.25, 0.35, 0.25))
        # Dynamic gimbal_limit schedule: 1.0 ascent -> 0.35 BRAKING -> 0.25 TERMINAL -> restored to 1.0 on exit.
        self.assertEqual(gimbal_seq, [1.0, 0.35, 0.25])
        self.assertTrue(all(abs(e.gimbal_limit - 1.0) < 1e-6 for e in sim_hop.engines))
        self.assertEqual(sample_phases_in_descent, [], msg="record_sample() must never run inside BRAKING/TERMINAL loops")
        self.assertLess(sim_hop.miss_m, 5.0, msg=f"FT-1B miss {sim_hop.miss_m:.2f} m >= 5.0 m")
        self.assertLess(sim_hop.touchdown_speed_ms, 2.0, msg=f"FT-1B TD speed {sim_hop.touchdown_speed_ms:.2f} m/s >= 2.0 m/s")
        self.assertLess(sim_hop.touchdown_tilt_deg, 3.0, msg=f"FT-1B TD tilt {sim_hop.touchdown_tilt_deg:.2f} deg >= 3.0 deg")

        # (b) Pad -> KSC LZ-3 (1.8 km apex, 0.94 km North) under tau = 0.50 s gimbal lag.
        lz3 = bodies.KSC_LANDING_ZONES["lz_3"]
        r_pad_start = _latlon_to_bf(KSC_PAD_LAT, KSC_PAD_LON, KERBIN_R + FT1B_PAD.deck_alt_m + 22.4)
        sim_lz3 = _Booster3DofSim(
            r_bf=r_pad_start,
            v_bf=(0.0, 0.0, 0.0),
            mass_kg=157_100.0,
            dry_mass_kg=102_531.0,
            pad=lz3,
            on_clamps=False,
            vac_thrust_per_eng_n=1_050_000.0,
            off_pad_alt_m=67.6,
            gimbal_lag_tau_s=0.50,
        )
        lz3_gimbal_seq: list[float] = []

        def _step_lz3(dt: float) -> None:
            _track_gimbal(sim_lz3, lz3_gimbal_seq)
            sim_lz3.step(dt)

        with (
            patch("fsw.booster.time.sleep", side_effect=_step_lz3),
            patch("fsw.booster.time.monotonic", side_effect=lambda: sim_lz3.mono),
            patch("fsw.booster.play_jingle"),
            patch("fsw.booster.record_sample"),
            patch("fsw.booster.record_event"),
            patch("fsw.booster.wait_until_settled", return_value=Ok("settled")),
        ):
            res_lz3 = booster.hop_booster_to_pad(
                sim_lz3.ctx,
                lz3,
                apex_alt_m=1800.0,
                ascent_engines=3,
                landing_engines=3,
                use_flaps=True,
                touchdown_speed=1.5,
                wait_comms=False,
            )

        self.assertIsInstance(res_lz3, Ok, msg=f"Pad -> LZ-3 0.50s gimbal-lag hop failed: {res_lz3}")
        self.assertEqual(lz3_gimbal_seq, [1.0, 0.35, 0.25])
        self.assertTrue(all(abs(e.gimbal_limit - 1.0) < 1e-6 for e in sim_lz3.engines))
        self.assertLess(sim_lz3.miss_m, 5.0, msg=f"LZ-3 miss {sim_lz3.miss_m:.2f} m >= 5.0 m")
        self.assertLess(sim_lz3.touchdown_speed_ms, 2.0, msg=f"LZ-3 TD speed {sim_lz3.touchdown_speed_ms:.2f} m/s >= 2.0 m/s")
        self.assertLess(sim_lz3.touchdown_tilt_deg, 3.0, msg=f"LZ-3 TD tilt {sim_lz3.touchdown_tilt_deg:.2f} deg >= 3.0 deg")

        # (c) Run 5 DIVERT scenario (1,734 m FootAGL, -132.2 m/s, 1,844 m off-pad, 24.3 deg initial tilt, tau = 0.50 s).
        lz1 = bodies.KSC_LANDING_ZONES["lz_1"]
        r_pad = _latlon_to_bf(lz1.lat, lz1.lon, KERBIN_R + lz1.deck_alt_m)
        r_run5 = _latlon_to_bf(-0.0554, -74.5372, KERBIN_R + 84.0 + 19.1 + 1734.0)
        u_run5 = pdg.unit(r_run5)
        east5 = pdg.unit(pdg.cross((0.0, 1.0, 0.0), u_run5))
        v_run5 = pdg.add(pdg.scale(u_run5, -132.2), pdg.scale(east5, -6.4))
        sim_div = _Booster3DofSim(
            r_bf=r_run5,
            v_bf=v_run5,
            mass_kg=132_000.0,
            dry_mass_kg=102_531.0,
            pad=lz1,
            on_clamps=False,
            vac_thrust_per_eng_n=1_050_000.0,
            off_pad_alt_m=84.0,
            gimbal_lag_tau_s=0.50,
        )
        sim_div.dir_bf = pdg.unit(
            pdg.add(pdg.scale(u_run5, math.cos(math.radians(24.3))), pdg.scale(east5, math.sin(math.radians(24.3))))
        )
        with patch("fsw.booster.time.sleep"):
            booster.select_landing_engines(sim_div.ctx.vessel, count=3)

        events_seen: list[str] = []
        with (
            patch("fsw.booster.time.sleep", side_effect=lambda dt: sim_div.step(dt)),
            patch("fsw.booster.time.monotonic", side_effect=lambda: sim_div.mono),
            patch("fsw.booster.play_jingle"),
            patch("fsw.booster.record_sample"),
            patch("fsw.booster.record_event", side_effect=lambda _c, _p, label, **_k: events_seen.append(str(label))),
            patch("fsw.booster.wait_until_settled", return_value=Ok("settled")),
        ):
            res_div = booster._run_powered_descent(
                sim_div.ctx,
                lz1,
                r_pad_deck=r_pad,
                mu=KERBIN_MU,
                omega_vec=KERBIN_OMEGA,
                body_frame="srf",
                touchdown_speed=1.5,
                leg_deploy_alt_m=320.0,
                initial_t_go=23.9,
                legs_deployed=False,
                flaps_stowed=False,
            )

        self.assertIsInstance(res_div, Ok, msg=f"Run 5 0.50s gimbal-lag DIVERT failed: {res_div}")
        self.assertIn("Booster Vertical Divert", events_seen)
        self.assertIn("Booster Terminal Flare", events_seen, "Run 5 DIVERT must never stay trapped in BRAKING")
        self.assertLess(sim_div.touchdown_speed_ms, 2.0, msg=f"Run 5 TD speed {sim_div.touchdown_speed_ms:.2f} m/s >= 2.0 m/s")
        self.assertLess(sim_div.touchdown_tilt_deg, 5.0, msg=f"Run 5 TD tilt {sim_div.touchdown_tilt_deg:.2f} deg >= 5.0 deg")


if __name__ == "__main__":
    unittest.main()
