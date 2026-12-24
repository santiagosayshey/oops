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
from fsw.outcomes import Failed, Ok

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

        # Terminal tilt taper: 6 deg > 8 m, linear taper 3..8 m, strictly 0 deg vertical <= 3 m.
        self.assertAlmostEqual(booster.compute_booster_terminal_tilt_deg(12.0), 6.0)
        self.assertAlmostEqual(booster.compute_booster_terminal_tilt_deg(5.5), 3.0)
        self.assertAlmostEqual(booster.compute_booster_terminal_tilt_deg(3.0), 0.0)
        self.assertAlmostEqual(booster.compute_booster_terminal_tilt_deg(1.0), 0.0)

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
            leg_deploy_alt_m=250.0,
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
            leg_deploy_alt_m=250.0,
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
        isp_s: float = 368.0,
    ) -> None:
        self.pad = pad
        self.r_bf = r_bf
        self.v_bf = v_bf
        self.dir_bf = pdg.unit(r_bf)
        self.mass_kg = mass_kg
        self.dry_mass_kg = dry_mass_kg
        self.sl_thrust_per_eng = sl_thrust_per_eng_n
        self.isp_s = isp_s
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
        self.fwd_flaps = [
            SimpleNamespace(name="oops-af-500-fwd-l", control_surface=SimpleNamespace(deployed=False, deflection_override=False), modules=[]),
            SimpleNamespace(name="oops-af-500-fwd-r", control_surface=SimpleNamespace(deployed=False, deflection_override=False), modules=[]),
        ]
        self.aft_flaps = [
            SimpleNamespace(name="oops-af-500-aft-l", control_surface=SimpleNamespace(deployed=False, deflection_override=False), modules=[]),
            SimpleNamespace(name="oops-af-500-aft-r", control_surface=SimpleNamespace(deployed=False, deflection_override=False), modules=[]),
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

    def _available_thrust_n(self) -> float:
        if self.mass_kg <= self.dry_mass_kg + 1.0:
            return 0.0
        return self._active_engine_count() * self.sl_thrust_per_eng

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
        return KERBIN_R + KSC_PAD_ALT_M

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

        # Slew body axis toward auto_pilot.target_direction at realistic 25 deg/s gimbal/RCS rate.
        if self.ap.engaged:
            tgt = pdg.unit(self.ap.target_direction, fallback=self.dir_bf)
            cos_a = max(-1.0, min(1.0, pdg.dot(self.dir_bf, tgt)))
            ang = math.acos(cos_a)
            max_step = math.radians(25.0) * dt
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
        self.assertLessEqual(sim.leg_deploy_alt_seen, 260.0)
        self.assertGreater(sim.leg_deploy_alt_seen, 25.0)
        # Reconfigured 3 ascent engines -> 2 landing engines at MECO.
        self.assertIn(3, sim.engine_counts_seen)
        self.assertEqual(sim.engine_counts_seen[-1], 2)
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


if __name__ == "__main__":
    unittest.main()
