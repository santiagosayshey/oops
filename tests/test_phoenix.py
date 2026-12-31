"""Unit tests and closed-loop 3-DOF atmospheric simulations for `fsw/phoenix.py`."""

from __future__ import annotations

import math
from types import SimpleNamespace
import unittest
from unittest.mock import MagicMock, patch

from fsw import bodies, pdg, phoenix, specs
from fsw.craft import Craft
from fsw.outcomes import Failed, Ok, Tipped

KERBIN_R = 600_000.0
KERBIN_MU = 3.5316e12
KERBIN_ROT_SPEED = 2.0 * math.pi / 21_549.425
KERBIN_OMEGA: pdg.Vec3 = (0.0, -KERBIN_ROT_SPEED, 0.0)
KSC_PAD_LAT = -0.097207
KSC_PAD_LON = -74.557677
KSC_PAD_ALT_M = 72.4


def _latlon_to_bf(lat_deg: float, lon_deg: float, radius_m: float) -> pdg.Vec3:
    lat = math.radians(lat_deg)
    lon = math.radians(lon_deg)
    c = math.cos(lat)
    return (radius_m * c * math.cos(lon), radius_m * math.sin(lat), radius_m * c * math.sin(lon))


def _make_octaweb_9_engines(sl_thrust_n: float = 850_000.0, vac_thrust_n: float = 980_000.0) -> list[SimpleNamespace]:
    """Build 9-engine cluster (1 center + 8 outer ring at R=1.65 m)."""
    offsets = [(0.0, 0.0)] + [
        (1.65 * math.cos(math.radians(45.0 * i)), 1.65 * math.sin(math.radians(45.0 * i))) for i in range(8)
    ]
    engines = []
    for idx, (dx, dz) in enumerate(offsets):
        part = SimpleNamespace(
            name="phoenix-engine",
            position=lambda _rf=None, x=dx, z=dz: (x, -16.0, z),
        )
        engines.append(
            SimpleNamespace(
                part=part,
                active=True,
                gimballed=True,
                gimbal_limit=0.35,
                thrust_limit=1.0,
                max_thrust=sl_thrust_n,
                max_vacuum_thrust=vac_thrust_n,
                kerbin_sea_level_specific_impulse=285.0,
                vacuum_specific_impulse=285.0 * (vac_thrust_n / sl_thrust_n),
                available_thrust=sl_thrust_n,
            )
        )
    return engines


class TestPhoenixHardwareAndPureControlLaws(unittest.TestCase):
    def test_resolve_landing_pad_all_ksc_zones_and_unknown_error(self) -> None:
        for key in ("lz_1", "lz_2", "lz_3"):
            zone = bodies.KSC_LANDING_ZONES[key]
            self.assertIs(phoenix.resolve_landing_pad(zone), zone)
            self.assertIs(phoenix.resolve_landing_pad(key), zone)
            self.assertIs(phoenix.resolve_landing_pad(key.upper().replace("_", "-")), zone)
            self.assertIs(phoenix.resolve_landing_pad(zone.name), zone)
        with self.assertRaises(ValueError):
            phoenix.resolve_landing_pad("mars_pad_99")

    def test_measure_com_to_feet_excludes_clamps_engines_waterfall_and_uses_kre_leg_bboxes(self) -> None:
        kre_leg_part = SimpleNamespace(
            name="KRE-FalconLeg-L",
            engine=None,
            modules=[],
            bounding_box=lambda _rf: ((-1.9, -15.20, -1.9), (1.9, -11.0, 1.9)),
        )
        kre_leg = SimpleNamespace(part=kre_leg_part, deployable=True, deployed=False)
        clamp_part = SimpleNamespace(
            name="launchClamp1",
            engine=None,
            modules=[],
            bounding_box=lambda _rf: ((-4.0, -24.0, -4.0), (4.0, -10.0, 4.0)),
        )
        wf_bbox = MagicMock(return_value=((-5.0, -56.0, -5.0), (5.0, -16.0, 5.0)))
        eng_part = SimpleNamespace(
            name="cryoengine-fuji-1",
            engine=object(),
            modules=[SimpleNamespace(name="ModuleWaterfallFX")],
            position=lambda _rf: (0.0, -17.00, 0.0),
            bounding_box=wf_bbox,
        )
        rcs_wf_bbox = MagicMock(return_value=((-3.0, -40.0, -3.0), (3.0, 0.0, 3.0)))
        rcs_wf_part = SimpleNamespace(
            name="nflv-rcs-aero-heavy-1",
            engine=None,
            modules=[SimpleNamespace(name="ModuleWaterfallFX")],
            bounding_box=rcs_wf_bbox,
        )
        vessel_bbox = MagicMock(return_value=SimpleNamespace(min=(-5.0, -58.0, -5.0), max=(5.0, 30.0, 5.0)))

        vessel = SimpleNamespace(
            reference_frame="vref",
            situation=SimpleNamespace(name="flying"),
            orbit=SimpleNamespace(body=SimpleNamespace(reference_frame="srf")),
            bounding_box=vessel_bbox,
            parts=SimpleNamespace(
                all=[kre_leg_part, clamp_part, eng_part, rcs_wf_part],
                engines=[SimpleNamespace(part=eng_part)],
                legs=[kre_leg],
                launch_clamps=[SimpleNamespace(part=clamp_part)],
            ),
        )

        # Stowed legs: nozzle floor (-17.0 - 1.5 = -18.5) + 0.78 leg drop = 19.28 m; ignores clamp (-24) & Waterfall (-56).
        self.assertAlmostEqual(phoenix.measure_com_to_feet_m(vessel), 19.28, places=4)
        wf_bbox.assert_not_called()
        rcs_wf_bbox.assert_not_called()
        vessel_bbox.assert_not_called()

        # Deployed KRE-FalconLeg-L extends to -20.35 m -> exact 20.35 m footpad plane!
        kre_leg.deployed = True
        kre_leg_part.bounding_box = lambda _rf: ((-4.8, -20.35, -4.8), (4.8, -11.0, 4.8))
        self.assertAlmostEqual(phoenix.measure_com_to_feet_m(vessel), 20.35, places=4)

        # O(1) live CoM tracking via anchor part as propellant drains.
        hw = phoenix.scan_phoenix_hardware(vessel)
        phoenix._calibrate_anchor(vessel, hw, 19.28)
        self.assertAlmostEqual(phoenix.track_com_to_feet_m((0.0, -17.0, 0.0), hw.anchor_to_feet_m, 19.28), 19.28, places=4)
        self.assertAlmostEqual(phoenix.track_com_to_feet_m((0.0, -14.0, 0.0), hw.anchor_to_feet_m, 19.28), 16.28, places=4)

    def test_configure_landing_engines_symmetry_gimbal_100pct_and_thrust_limit_clamp(self) -> None:
        engines = _make_octaweb_9_engines(sl_thrust_n=850_000.0)
        g = 9.80665

        # 1. count=1 on 30 t dry booster: selects center engine (0, 0), shuts down 8 outer, gimbal=1.0,
        #    thrust_limit = 2.5 * 30,000 * 9.80665 / 850,000 = 0.86529.
        sel1 = phoenix.configure_landing_engines(engines, 1, dry_mass_t=30.0, g_m_s2=g, target_twr=2.5)
        self.assertEqual(len(sel1), 1)
        self.assertIs(sel1[0], engines[0])
        self.assertEqual(sum(1 for e in engines if e.active), 1)
        self.assertAlmostEqual(sel1[0].gimbal_limit, 1.0, places=6)
        self.assertAlmostEqual(sel1[0].thrust_limit, (2.5 * 30_000.0 * g) / 850_000.0, places=5)

        # 2. count=2: selects diametrically opposite outer pair with zero lateral moment.
        sel2 = phoenix.configure_landing_engines(engines, 2, dry_mass_t=45.0, g_m_s2=g, target_twr=2.5)
        self.assertEqual(len(sel2), 2)
        pts2 = [e.part.position("vref") for e in sel2]
        self.assertLess(math.hypot(pts2[0][0] + pts2[1][0], pts2[0][2] + pts2[1][2]), 1e-4)
        self.assertTrue(all(e.gimbal_limit == 1.0 for e in sel2))
        self.assertAlmostEqual(sel2[0].thrust_limit, (2.5 * 45_000.0 * g) / (2.0 * 850_000.0), places=5)

        # 3. count=3: selects center + symmetric opposite pair; heavy mass clamps thrust_limit at 1.0 ceiling.
        sel3 = phoenix.configure_landing_engines(engines, 3, dry_mass_t=130.0, g_m_s2=g, target_twr=2.5)
        self.assertEqual(len(sel3), 3)
        self.assertIn(engines[0], sel3)
        pts3 = [e.part.position("vref") for e in sel3]
        self.assertLess(math.hypot(sum(p[0] for p in pts3), sum(p[2] for p in pts3)), 1e-4)
        self.assertAlmostEqual(sel3[0].thrust_limit, 1.0, places=6)

        # 4. Very light mass clamps thrust_limit at 0.15 floor.
        sel_low = phoenix.configure_landing_engines(engines, 1, dry_mass_t=3.0, g_m_s2=g, target_twr=2.5)
        self.assertAlmostEqual(sel_low[0].thrust_limit, 0.15, places=6)

        # 5. count=None auto-picks 1 center engine when 1 engine gives SL TWR >= 1.8, and steps up to 3 when heavier.
        sel_auto1 = phoenix.configure_landing_engines(engines, None, dry_mass_t=35.0, g_m_s2=g, target_twr=2.5)
        self.assertEqual(len(sel_auto1), 1)
        sel_auto3 = phoenix.configure_landing_engines(engines, None, dry_mass_t=65.0, g_m_s2=g, target_twr=2.5)
        self.assertEqual(len(sel_auto3), 3)
        self.assertIn(engines[0], sel_auto3)

        # 6. Blocker 4: 19-engine ER-L1 (1 + 6 + 12) mount greedy antipodal zero-moment pairing for 19->3 and 19->5.
        er_offsets = (
            [(0.0, 0.0)]
            + [(1.05 * math.cos(math.radians(60.0 * i)), 1.05 * math.sin(math.radians(60.0 * i))) for i in range(6)]
            + [(2.05 * math.cos(math.radians(30.0 * i)), 2.05 * math.sin(math.radians(30.0 * i))) for i in range(12)]
        )
        er19 = [
            SimpleNamespace(
                part=SimpleNamespace(name="SSME", position=lambda _rf=None, x=dx, z=dz: (x, -18.0, z)),
                active=True,
                gimballed=True,
                gimbal_limit=0.5,
                thrust_limit=1.0,
                max_thrust=936_000.0,
            )
            for dx, dz in er_offsets
        ]
        for k in (1, 2, 3, 4, 5, 7):
            sel_k = phoenix.configure_landing_engines(er19, k, dry_mass_t=85.0, g_m_s2=g, target_twr=2.5)
            self.assertEqual(len(sel_k), k)
            pts_k = [e.part.position("vref") for e in sel_k]
            cot_err = math.hypot(sum(p[0] for p in pts_k) / k, sum(p[2] for p in pts_k) / k)
            self.assertLess(cot_err, 1e-4, msg=f"19-engine k={k} net CoT offset {cot_err:.5f} m != 0")
            if k % 2 == 1:
                self.assertIn(er19[0], sel_k, msg=f"19-engine odd k={k} must include center engine")

    def test_compute_starship_flap_angles_max_deploy_scaling_and_mirror_radial_polarity(self) -> None:
        # Normalized fractions [0..1]: 0.45 neutral V, 0.0 flat windward, 0.90 pitch trim, 1.0 full leeward tuck.
        self.assertEqual(phoenix.compute_starship_flap_fractions(0.0, 0.0), (0.45, 0.45, 0.45, 0.45))
        self.assertEqual(phoenix.compute_starship_flap_fractions(1.0, 0.0), (0.0, 0.0, 0.90, 0.90))
        self.assertEqual(phoenix.compute_starship_flap_fractions(-1.0, 0.0), (0.90, 0.90, 0.0, 0.0))
        self.assertEqual(phoenix.compute_starship_flap_fractions(1.5, 0.0), (0.0, 0.0, 1.0, 1.0))

        # Degree helper preserved.
        self.assertEqual(phoenix.compute_starship_flap_angles(0.0, 0.0), (30.0, 30.0, 30.0, 30.0))
        self.assertEqual(phoenix.compute_starship_flap_angles(1.0, 0.0), (0.0, 0.0, 60.0, 60.0))
        self.assertEqual(phoenix.compute_starship_flap_angles(-1.0, 0.0), (60.0, 60.0, 0.0, 0.0))
        self.assertEqual(phoenix.compute_starship_flap_angles(0.0, 0.5), (15.0, 45.0, 15.0, 45.0))
        self.assertEqual(phoenix.compute_starship_flap_angles(1.5, 0.0), (0.0, 0.0, 65.0, 65.0))

        # Blocker 3: Explicit tests for BOTH VAB Radial (RotY(180) + mirrorDeploy=False)
        # AND VAB Mirror ('R' key: RotY(180) + mirrorDeploy=True, inverted=False) + unidirectional ModuleAeroSurface!
        def _mk_cs(
            name: str,
            x: float,
            y: float,
            *,
            max_ang: float | None,
            min_ang: float | None = None,
            q=(0.0, 0.0, 0.0, 1.0),
            inverted: bool = False,
            mirror_deploy: bool | None = None,
        ) -> SimpleNamespace:
            mods = []
            if mirror_deploy is not None:
                mods.append(
                    SimpleNamespace(
                        name="ModuleControlSurface",
                        field_list=[SimpleNamespace(name="mirrorDeploy", value=str(mirror_deploy), bool_value=mirror_deploy)],
                    )
                )
            ns = SimpleNamespace(
                part=SimpleNamespace(
                    name=name,
                    modules=mods,
                    position=lambda _rf=None, px=x, py=y: (px, py, 0.0),
                    rotation=lambda _rf=None, qt=q: qt,
                ),
                deployed=False,
                deploy_angle=0.0,
                inverted=inverted,
                pitch_enabled=True,
                roll_enabled=True,
                yaw_enabled=True,
                authority_limiter=100.0,
            )
            if max_ang is not None:
                ns.max_deploy_angle = max_ang
                ns.min_deploy_angle = (-max_ang) if min_ang is None else min_ang
            return ns

        # Forward pair: VAB Radial 2x symmetry (RotY(180) q=(0,1,0,0) on Starboard + mirrorDeploy=False) -> flips sign (-11.25)!
        fwd_l = _mk_cs("wingShuttleElevon1", -1.9, +10.5, max_ang=25.0, q=(0.0, 0.0, 0.0, 1.0), mirror_deploy=False)
        fwd_r = _mk_cs("wingShuttleElevon1", +1.9, +10.5, max_ang=25.0, q=(0.0, 1.0, 0.0, 0.0), mirror_deploy=False)
        # Aft pair: VAB Mirror ('R' key: RotY(180) q=(0,1,0,0) + Scale(1,1,-1) / mirrorDeploy=True, inverted=False)
        # -> BOTH Port and Starboard get +29.25 deg (no double-inversion)!
        aft_l = _mk_cs("oops-pf-375-aft", -1.9, -12.0, max_ang=65.0, q=(0.0, 0.0, 0.0, 1.0), mirror_deploy=False)
        aft_r = _mk_cs("oops-pf-375-aft", +1.9, -12.0, max_ang=65.0, q=(0.0, 1.0, 0.0, 0.0), mirror_deploy=True)
        ab = _mk_cs("airbrake1", 0.0, +8.0, max_ang=70.0, min_ang=0.0)

        vessel = SimpleNamespace(
            reference_frame="vref",
            parts=SimpleNamespace(
                all=[fwd_l.part, fwd_r.part, aft_l.part, aft_r.part, ab.part],
                engines=[],
                control_surfaces=[fwd_l, fwd_r, aft_l, aft_r, ab],
                launch_clamps=[],
            ),
        )
        hw = phoenix.scan_phoenix_hardware(vessel)
        self.assertEqual([len(s) for s in hw.flank_flaps], [1, 1, 1, 1])

        # Verify world-space tip displacement under neutral V (0.45) folds BOTH port & starboard leeward (-Z_v)!
        self.assertEqual(phoenix._drive_starship_flaps(hw, (0.45, 0.45, 0.45, 0.45)), 4)
        self.assertAlmostEqual(fwd_l.deploy_angle, +11.25)  # Radial Port: +0.45 * 25
        self.assertAlmostEqual(fwd_r.deploy_angle, -11.25)  # Radial Stbd (RotY 180, mirrorDeploy=False): -11.25
        self.assertAlmostEqual(aft_l.deploy_angle, +29.25)  # VAB Mirror Port: +0.45 * 65
        self.assertAlmostEqual(aft_r.deploy_angle, +29.25)  # VAB Mirror Stbd (RotY 180 + mirrorDeploy=True): +29.25!
        for cs, q, mir in (
            (fwd_l, (0, 0, 0, 1), False),
            (fwd_r, (0, 1, 0, 0), False),
            (aft_l, (0, 0, 0, 1), False),
            (aft_r, (0, 1, 0, 0), True),
        ):
            zp_z = 1.0 - 2.0 * (q[0] * q[0] + q[1] * q[1])
            inv = -1.0 if cs.inverted else 1.0
            mir_scale_z = -1.0 if mir else 1.0
            # Physical vessel-frame Z displacement including Scale(1,1,-1) when mirrorDeploy=True -> strictly < 0 (-Z_v leeward)!
            tip_dz_vessel = (-inv * mir_scale_z * zp_z) * cs.deploy_angle
            self.assertLess(tip_dz_vessel, -5.0, msg=f"{cs.part.name} folded windward (+Z) instead of leeward (-Z)!")

        # Drive flip fractions (0, 0, 1, 1) -> fwd=0 deg, aft=+65 deg on both VAB-Mirrored aft flaps; re-call = 0 writes.
        self.assertEqual(phoenix._drive_starship_flaps(hw, (0.0, 0.0, 1.0, 1.0)), 4)
        self.assertEqual((fwd_l.deploy_angle, fwd_r.deploy_angle), (0.0, 0.0))
        self.assertEqual((aft_l.deploy_angle, aft_r.deploy_angle), (65.0, 65.0))
        self.assertEqual(phoenix._drive_starship_flaps(hw, (0.0, 0.0, 1.0, 1.0)), 0)

        # Retract/neutralize -> deployed=False, deploy_angle=0, authority_limiter=0; restore brings back VAB state.
        phoenix._retract_starship_flaps(hw)
        for cs in (fwd_l, fwd_r, aft_l, aft_r):
            self.assertFalse(cs.deployed)
            self.assertEqual(cs.deploy_angle, 0.0)
            self.assertEqual(cs.authority_limiter, 0.0)
        phoenix._restore_cached_hardware(hw)
        for cs in (fwd_l, fwd_r, aft_l, aft_r):
            self.assertEqual(cs.authority_limiter, 100.0)
            self.assertTrue(cs.pitch_enabled and cs.roll_enabled and cs.yaw_enabled)

        # Unidirectional ModuleAeroSurface (min_deploy_angle=0 >= -0.5, max_deploy_angle=85):
        # 0 deg = tucked leeward (f=1.0), 85 deg = flat broadside windward (f=0.0), 46.75 deg = neutral V (f=0.45).
        aero_fl = _mk_cs("oops-af-500-fwd-l", -2.5, +12.0, max_ang=85.0, min_ang=0.0)
        aero_fr = _mk_cs("oops-af-500-fwd-r", +2.5, +12.0, max_ang=85.0, min_ang=0.0)
        aero_al = _mk_cs("oops-af-500-aft-l", -2.5, -12.0, max_ang=85.0, min_ang=0.0)
        aero_ar = _mk_cs("oops-af-500-aft-r", +2.5, -12.0, max_ang=85.0, min_ang=0.0)
        v_aero = SimpleNamespace(
            reference_frame="vref",
            parts=SimpleNamespace(
                all=[aero_fl.part, aero_fr.part, aero_al.part, aero_ar.part],
                engines=[],
                control_surfaces=[aero_fl, aero_fr, aero_al, aero_ar],
                launch_clamps=[],
            ),
        )
        hw_aero = phoenix.scan_phoenix_hardware(v_aero)
        phoenix._drive_starship_flaps(hw_aero, (0.45, 0.45, 0.45, 0.45))
        self.assertEqual(
            (aero_fl.deploy_angle, aero_fr.deploy_angle, aero_al.deploy_angle, aero_ar.deploy_angle),
            (46.75, 46.75, 46.75, 46.75),
        )
        phoenix._drive_starship_flaps(hw_aero, (0.0, 0.0, 1.0, 1.0))  # Flip: fwd flat broadside 85 deg, aft tucked 0 deg!
        self.assertEqual(
            (aero_fl.deploy_angle, aero_fr.deploy_angle, aero_al.deploy_angle, aero_ar.deploy_angle),
            (85.0, 85.0, 0.0, 0.0),
        )

    def test_prefab_mod_config_uses_mirror_deploy_does_not_double_invert_starboard(self) -> None:
        # Realistic kRPC 0.8.0 PF-37F/PF-37A mock: ModuleControlSurface hides live mirrorDeploy,
        # mod.config returns the prefab .cfg (usesMirrorDeploy = true, mirrorDeploy = false) on BOTH sides,
        # and Z-symmetric blades have z_mid == 0.0. Both Port and Starboard must resolve leeward_sign == +1.0!
        prefab_cfg = "MODULE\n{\n\tname = ModuleControlSurface\n\tusesMirrorDeploy = true\n\tmirrorDeploy = false\n}"

        def _mk_pf(name: str, x: float, y: float, q: tuple[float, float, float, float]) -> SimpleNamespace:
            mod = SimpleNamespace(name="ModuleControlSurface", field_list=[], fields={}, config=prefab_cfg)
            return SimpleNamespace(
                part=SimpleNamespace(
                    name=name,
                    modules=[mod],
                    position=lambda _rf=None, px=x, py=y: (px, py, 0.0),
                    rotation=lambda _rf=None, qt=q: qt,
                    bounding_box=lambda _rf=None: ((-1.0, -1.0, -0.05), (1.0, 1.0, +0.05)),  # z_mid = 0.0
                ),
                deployed=False,
                deploy_angle=0.0,
                max_deploy_angle=70.0,
                min_deploy_angle=-70.0,
                inverted=False,
                pitch_enabled=True,
                roll_enabled=True,
                yaw_enabled=True,
                authority_limiter=100.0,
            )

        fwd_l = _mk_pf("oops-pf-375-fwd", -1.87, +10.0, (0.0, 0.0, 0.0, -1.0))  # Port: zp_z = +1
        fwd_r = _mk_pf("oops-pf-375-fwd", +1.87, +10.0, (0.0, 1.0, 0.0, 0.0))   # Starboard: RotY(180), zp_z = -1
        aft_l = _mk_pf("oops-pf-375-aft", -1.87, -12.0, (0.0, 0.0, 0.0, -1.0))  # Port: zp_z = +1
        aft_r = _mk_pf("oops-pf-375-aft", +1.87, -12.0, (0.0, 1.0, 0.0, 0.0))   # Starboard: RotY(180), zp_z = -1

        vessel = SimpleNamespace(
            reference_frame="vref",
            parts=SimpleNamespace(
                all=[fwd_l.part, fwd_r.part, aft_l.part, aft_r.part],
                engines=[],
                control_surfaces=[fwd_l, fwd_r, aft_l, aft_r],
                launch_clamps=[],
            ),
        )
        hw = phoenix.scan_phoenix_hardware(vessel)
        for slot in hw.flank_flaps:
            self.assertEqual(len(slot), 1)
            self.assertEqual(slot[0].leeward_sign, 1.0)

        phoenix._drive_starship_flaps(hw, (0.45, 0.45, 0.45, 0.45))
        self.assertEqual(
            (fwd_l.deploy_angle, fwd_r.deploy_angle, aft_l.deploy_angle, aft_r.deploy_angle),
            (31.5, 31.5, 31.5, 31.5),
        )

        # Also verify non-oops-pf part declaring usesMirrorDeploy = true in prefab mod.config resolves +1.0 on both sides.
        gen_l = _mk_pf("custom-mirrored-flap", -1.87, +10.0, (0.0, 0.0, 0.0, 1.0))
        gen_r = _mk_pf("custom-mirrored-flap", +1.87, +10.0, (0.0, 1.0, 0.0, 0.0))
        hw_gen = phoenix.scan_phoenix_hardware(
            SimpleNamespace(
                reference_frame="vref",
                parts=SimpleNamespace(
                    all=[gen_l.part, gen_r.part],
                    engines=[],
                    control_surfaces=[gen_l, gen_r],
                    launch_clamps=[],
                ),
            )
        )
        self.assertEqual(hw_gen.flank_flaps[0][0].leeward_sign, 1.0)
        self.assertEqual(hw_gen.flank_flaps[1][0].leeward_sign, 1.0)

    def test_drive_starship_flaps_restores_authority_limiter_after_retract(self) -> None:
        flaps = [
            SimpleNamespace(
                part=SimpleNamespace(
                    name=name,
                    modules=[],
                    position=lambda _rf=None, px=x, py=y: (px, py, 0.0),
                    rotation=lambda _rf=None, qt=q: qt,
                ),
                deployed=False,
                deploy_angle=0.0,
                max_deploy_angle=70.0,
                min_deploy_angle=-70.0,
                inverted=False,
                pitch_enabled=True,
                roll_enabled=True,
                yaw_enabled=True,
                authority_limiter=100.0,
            )
            for name, x, y, q in (
                ("oops-pf-375-fwd", -1.87, +10.0, (0.0, 0.0, 0.0, -1.0)),
                ("oops-pf-375-fwd", +1.87, +10.0, (0.0, 1.0, 0.0, 0.0)),
                ("oops-pf-375-aft", -1.87, -12.0, (0.0, 0.0, 0.0, -1.0)),
                ("oops-pf-375-aft", +1.87, -12.0, (0.0, 1.0, 0.0, 0.0)),
            )
        ]
        hw = phoenix.scan_phoenix_hardware(
            SimpleNamespace(
                reference_frame="vref",
                parts=SimpleNamespace(
                    all=[f.part for f in flaps],
                    engines=[],
                    control_surfaces=flaps,
                    launch_clamps=[],
                ),
            )
        )

        # Pre-entry retract zeroes authority_limiter; driving flaps for glide/flip MUST restore 100.0 on all 4!
        phoenix._retract_starship_flaps(hw)
        for cs in flaps:
            self.assertEqual(cs.authority_limiter, 0.0)
            self.assertFalse(cs.deployed)

        phoenix._drive_starship_flaps(hw, (0.45, 0.45, 0.45, 0.45))
        for cs in flaps:
            self.assertEqual(cs.authority_limiter, 100.0)
            self.assertTrue(cs.deployed)
            self.assertAlmostEqual(cs.deploy_angle, 31.5)

    def test_phoenix_light_canonical_spec_matches_frozen_craft(self) -> None:
        self.assertIn(specs.PHOENIX_LIGHT, specs.CANONICAL_STAGES)
        self.assertTrue(specs.PHOENIX_LIGHT.is_ssto)
        self.assertIsNone(specs.PHOENIX_LIGHT.spaceplane)
        self.assertEqual(specs.PHOENIX_LIGHT.control_part, "restock-drone-core-375-1")
        self.assertEqual(specs.PHOENIX_LIGHT.engine_part, "SSME")
        self.assertEqual(specs.PHOENIX_LIGHT.engine_parent, "EnginePlate3")
        self.assertEqual(specs.PHOENIX_LIGHT.identity_parts(), ("oops-pf-375-fwd", "oops-pf-375-aft", "SSME"))
        assert specs.PHOENIX_LIGHT.launch is not None
        self.assertEqual(specs.PHOENIX_LIGHT.launch.max_payload_t, 30.0)
        self.assertEqual(specs.PHOENIX_LIGHT.launch.max_s1_vac_dv_ms, 5500.0)
        self.assertEqual(specs.PHOENIX_LIGHT.launch.min_lko_dv_ms, 3650.0)
        self.assertEqual(specs.PHOENIX_LIGHT.launch.hold_down_s, 2)
        assert specs.PHOENIX_LIGHT.recoverable is not None
        self.assertEqual(specs.PHOENIX_LIGHT.recoverable.leg_part, "KRE-FalconLegMk2-M")
        self.assertTrue(specs.PHOENIX_LIGHT.recoverable.deploy_legs)
        # Zero identity marker collision with any other canonical stage.
        pl_markers = set(specs.PHOENIX_LIGHT.identity_parts())
        for other in specs.CANONICAL_STAGES:
            if other is specs.PHOENIX_LIGHT:
                continue
            self.assertEqual(
                pl_markers & set(other.identity_parts()),
                set(),
                msg=f"Marker collision between PHOENIX_LIGHT and {other.name}",
            )

    def test_belly_glide_guidance_aoa_bank_airbrakes_and_3d_direction(self) -> None:
        # Equator at 0E (+X=Up, +Y=North, +Z=East), descending Eastward (v_up=-250, v_east=+450).
        r_bf = (KERBIN_R + 18_000.0, 0.0, 0.0)
        v_bf = (-250.0, 0.0, 450.0)
        r_pad = (KERBIN_R + 69.0, 0.0, 0.0)

        # On-target: base 78 deg AoA, 0 deg bank, airbrakes stowed.
        aoa0, bank0, ab0 = phoenix.compute_belly_glide_guidance(r_bf, v_bf, r_pad, r_pad, skin_temp_k=700.0, dt_s=10.0)
        self.assertAlmostEqual(aoa0, 78.0, places=4)
        self.assertAlmostEqual(bank0, 0.0, places=4)
        self.assertFalse(ab0)

        # Long / overshooting East (+4 km along +Z): max-drag 88 deg AoA + airbrakes deployed when < 1100 K, stowed >= 1100 K.
        r_long = (KERBIN_R + 69.0, 0.0, +4000.0)
        aoa_hi, _, ab_cool = phoenix.compute_belly_glide_guidance(r_bf, v_bf, r_pad, r_long, skin_temp_k=950.0, dt_s=10.0)
        _, _, ab_hot = phoenix.compute_belly_glide_guidance(r_bf, v_bf, r_pad, r_long, skin_temp_k=1100.0, dt_s=10.0)
        self.assertAlmostEqual(aoa_hi, 88.0, places=4)
        self.assertTrue(ab_cool)
        self.assertFalse(ab_hot)

        # Short / undershooting West (-4 km along -Z): lift-stretch 60 deg AoA + airbrakes stowed.
        r_short = (KERBIN_R + 69.0, 0.0, -4000.0)
        aoa_lo, _, ab_short = phoenix.compute_belly_glide_guidance(r_bf, v_bf, r_pad, r_short, skin_temp_k=600.0, dt_s=10.0)
        self.assertAlmostEqual(aoa_lo, 60.0, places=4)
        self.assertFalse(ab_short)

        # Crossrange: flying East, +Y is North (LEFT) and -Y is South (RIGHT).
        # Impact South (-Y, right of track) -> left bank (-15 deg); impact North (+Y, left of track) -> right bank (+15 deg).
        _, bank_left, _ = phoenix.compute_belly_glide_guidance(
            r_bf, v_bf, r_pad, (KERBIN_R + 69.0, -3000.0, 0.0), skin_temp_k=600.0, dt_s=10.0, foot_agl_m=10_000.0
        )
        _, bank_right, _ = phoenix.compute_belly_glide_guidance(
            r_bf, v_bf, r_pad, (KERBIN_R + 69.0, +3000.0, 0.0), skin_temp_k=600.0, dt_s=10.0, foot_agl_m=10_000.0
        )
        self.assertAlmostEqual(bank_left, -15.0, places=4)
        self.assertAlmostEqual(bank_right, +15.0, places=4)

        # Below 2,000 m AGL, bank tapers cleanly to 0 deg so flip starts wings-level.
        _, bank_low, _ = phoenix.compute_belly_glide_guidance(
            r_bf, v_bf, r_pad, (KERBIN_R + 69.0, -3000.0, 0.0), skin_temp_k=400.0, dt_s=10.0, foot_agl_m=1800.0
        )
        self.assertEqual(bank_low, 0.0)

        # Blockers 1 & 2: compute_belly_glide_attitude returns orthonormal (target_dir, u_dorsal) with
        # leeward dorsal (-Z), windward belly (+Z), zero sideslip, and true lateral cylinder tilt when banked.
        u_pro = pdg.unit(v_bf)
        for test_aoa in (60.0, 78.0, 88.0):
            for test_bank in (-15.0, 0.0, +15.0):
                tgt_dir, u_dorsal = phoenix.compute_belly_glide_attitude(r_bf, v_bf, test_aoa, test_bank)
                self.assertAlmostEqual(pdg.dot(tgt_dir, u_dorsal), 0.0, places=6)
                actual_aoa = math.degrees(math.acos(max(-1.0, min(1.0, pdg.dot(tgt_dir, u_pro)))))
                self.assertAlmostEqual(actual_aoa, test_aoa, places=4)
                # Dorsal (-Z) faces leeward (away from +u_pro); ventral (+Z = -u_dorsal) faces windward (+u_pro).
                self.assertAlmostEqual(pdg.dot(u_dorsal, u_pro), -math.sin(math.radians(test_aoa)), places=5)
                # Zero sideslip: u_pro lies strictly in span(tgt_dir, u_dorsal).
                u_side = pdg.cross(tgt_dir, u_dorsal)
                self.assertAlmostEqual(pdg.dot(u_pro, u_side), 0.0, places=6)
                # True lateral cylinder BodyLift tilt along +-Y (North/South) when banked while flying East (+Z).
                if test_bank > 0.0:
                    self.assertLess(tgt_dir[1], -0.15)   # Right bank tilts nose South (-Y) -> Southward lift
                elif test_bank < 0.0:
                    self.assertGreater(tgt_dir[1], 0.15)  # Left bank tilts nose North (+Y) -> Northward lift
                else:
                    self.assertAlmostEqual(tgt_dir[1], 0.0, places=6)

    def test_flip_braking_throttle_never_cuts_to_zero_and_touchdown_damping_schedule(self) -> None:
        cmd_up = (1.0, 0.0, 0.0)
        # Across the entire 115 deg -> 0 deg belly-to-vertical flip, throttle NEVER drops below 0.35!
        for err in (115.0, 90.0, 60.0, 35.0, 20.0, 5.0, 0.0):
            cur = (math.cos(math.radians(err)), math.sin(math.radians(err)), 0.0)
            thr, meas_err = phoenix.compute_flip_braking_throttle(cur, cmd_up, 0.80)
            self.assertAlmostEqual(meas_err, err, places=3)
            self.assertGreaterEqual(thr, 0.35 - 1e-9)
        self.assertAlmostEqual(phoenix.compute_flip_braking_throttle((-0.2, 0.98, 0.0), cmd_up, 0.80)[0], 0.35, places=6)

        # Damped Touchdown tilt schedule: 8 deg at 25 m -> linear taper -> 0 deg dead-vertical <= 12 m.
        self.assertAlmostEqual(phoenix.compute_touchdown_tilt_deg(25.0), 8.0, places=5)
        self.assertAlmostEqual(phoenix.compute_touchdown_tilt_deg(18.5), 4.0, places=5)
        self.assertEqual(phoenix.compute_touchdown_tilt_deg(12.0), 0.0)
        self.assertEqual(phoenix.compute_touchdown_tilt_deg(5.0), 0.0)

        # Below 12 m, touchdown command is strictly dead-vertical even with horizontal drift; v_down = max(1.2, 0.14 * agl).
        u_up = (1.0, 0.0, 0.0)
        dir_8m, thr_8m = phoenix.compute_touchdown_command(8.0, -1.2, (0.0, 3.5, 0.0), u_up, 9.81, 24.5, touchdown_speed=1.2)
        self.assertAlmostEqual(pdg.dot(dir_8m, u_up), 1.0, places=6)
        self.assertAlmostEqual(thr_8m, 9.81 / 24.5, places=4)

        # At 20 m (v_down = 0.14 * 20 = 2.8 m/s), tilts gently against +Y drift within <= 8 deg tilt limit.
        dir_20m, _ = phoenix.compute_touchdown_command(20.0, -2.8, (0.0, 4.0, 0.0), u_up, 9.81, 24.5, touchdown_speed=1.2)
        self.assertLess(dir_20m[1], 0.0)
        tilt_20m = math.degrees(math.acos(max(-1.0, min(1.0, pdg.dot(dir_20m, u_up)))))
        self.assertLessEqual(tilt_20m, phoenix.compute_touchdown_tilt_deg(20.0) + 0.05)

    def test_hop_boost_aoa_clamp_and_telemetry_stream_cleanup(self) -> None:
        lz2 = bodies.KSC_LANDING_ZONES["lz_2"]
        r_pad = _latlon_to_bf(lz2.lat, lz2.lon, KERBIN_R + lz2.deck_alt_m)
        r_now = _latlon_to_bf(KSC_PAD_LAT, KSC_PAD_LON, KERBIN_R + 500.0)
        u_up = pdg.unit(r_now)
        v_fast = pdg.add(pdg.scale(u_up, 110.0), (0.0, 12.0, -14.0))
        cmd_dir, thr, _ = phoenix.compute_hop_boost_command(r_now, v_fast, r_pad, KERBIN_MU, KERBIN_OMEGA, 22.0, 2500.0)
        self.assertGreater(thr, 0.75)
        aoa = math.degrees(math.acos(max(-1.0, min(1.0, pdg.dot(cmd_dir, pdg.unit(v_fast))))))
        self.assertLessEqual(aoa, 5.05)

        # Verify 20 Hz stream lifecycle removes all streams on close().
        removed: list[str] = []

        class _FakeConn:
            supports_streams = True

            def __init__(self) -> None:
                self.n = 0

            def add_stream(self, fn, *args):
                self.n += 1
                tag = f"s{self.n}"
                s = MagicMock(side_effect=lambda: fn(*args))
                s.remove.side_effect = lambda: removed.append(tag)
                return s

        fl = SimpleNamespace(surface_altitude=300.0, drag_acceleration=(0.2, 0.0, 0.0))
        v = SimpleNamespace(
            reference_frame="vref",
            situation=SimpleNamespace(name="flying"),
            mass=45_000.0,
            available_thrust=1.1e6,
            thrust=0.0,
            position=lambda _rf: (600_300.0, 0.0, 0.0),
            velocity=lambda _rf: (-70.0, 0.0, 0.0),
            direction=lambda _rf: (1.0, 0.0, 0.0),
            flight=lambda _rf=None: fl,
            parts=SimpleNamespace(all=[], engines=[], control_surfaces=[], launch_clamps=[]),
        )
        hw = phoenix.scan_phoenix_hardware(v)
        conn = _FakeConn()
        with phoenix.PhoenixTelemetry(SimpleNamespace(conn=conn, sc=SimpleNamespace(ut=500.0)), v, "bf", hw) as telem:
            self.assertTrue(telem.streaming)
            st = telem.snapshot()
            self.assertEqual(st.radar_m, 300.0)
            self.assertEqual(st.drag_accel_bf, (0.2, 0.0, 0.0))
        self.assertEqual(len(removed), conn.n)


class _Phoenix3DofSim:
    """Closed-loop 3-DOF atmospheric Kerbin physics harness driving `fsw/phoenix.py`."""

    def __init__(
        self,
        *,
        r_bf: pdg.Vec3,
        v_bf: pdg.Vec3,
        pad: bodies.LandingPad,
        mass_kg: float = 55_000.0,
        dry_mass_kg: float = 36_000.0,
        on_clamps: bool = False,
    ) -> None:
        self.pad = pad
        self.r_bf = r_bf
        self.v_bf = v_bf
        self.dir_bf = pdg.unit(r_bf)
        self.mass_kg = mass_kg
        self.dry_mass_kg = dry_mass_kg
        self.clamps_released = not on_clamps
        self.legs_deployed = False
        self.sit = "pre_launch" if on_clamps else "flying"
        self.ut = 20_000.0
        self.mono = 0.0
        self.max_alt_m = 0.0
        self.touchdown_speed_ms = 0.0
        self.miss_m = 9999.0
        self.preflip_config_seen_below_4km = False
        self.flip_tuck_seen = False
        self.flaps_stowed_in_vertical_braking = False
        self.min_flip_throttle_seen = 1.0
        self.gimbal_limits_in_braking: list[float] = []
        self.bbox_calls_in_flight = 0
        self.flip_snapshot: tuple[float, float, float] | None = None
        self.td_components: tuple[float, float] = (0.0, 0.0)

        self.engines = _make_octaweb_9_engines(sl_thrust_n=600_000.0, vac_thrust_n=690_000.0)
        sim = self
        for eng in self.engines:
            orig_pos = eng.part.position
            eng.part.engine = eng
            eng.part.modules = [SimpleNamespace(name="ModuleWaterfallFX")]
            eng.part.position = lambda _rf=None, fn=orig_pos: (fn(_rf)[0], -(sim._com_to_nozzles_m() - 1.5), fn(_rf)[2])

        def _mk_flap(name: str, x: float, y: float) -> SimpleNamespace:
            return SimpleNamespace(
                part=SimpleNamespace(name=name, engine=None, modules=[], skin_temperature=450.0, position=lambda _rf=None, px=x, py=y: (px, py, 0.0)),
                deployed=False,
                deploy_angle=0.0,
                max_deploy_angle=65.0,
                min_deploy_angle=-65.0,
                inverted=False,
                pitch_enabled=True,
                roll_enabled=True,
                yaw_enabled=True,
                authority_limiter=100.0,
            )

        self.flaps = [
            _mk_flap("wingShuttleElevon1", -1.85, +11.0),
            _mk_flap("wingShuttleElevon1", +1.85, +11.0),
            _mk_flap("wingShuttleElevon2", -1.85, -11.5),
            _mk_flap("wingShuttleElevon2", +1.85, -11.5),
        ]
        self.airbrake = _mk_flap("airbrake1", 0.0, +9.0)

        def _leg_bbox(_rf):
            if sim.clamps_released and pdg.norm(sim.v_bf) > 1.0:
                sim.bbox_calls_in_flight += 1
            y_min = -(sim._com_to_nozzles_m() + (0.78 if sim.legs_deployed else -2.0))
            return ((-2.0, y_min, -2.0), (2.0, -8.0, 2.0))

        self.leg_part = SimpleNamespace(name="KRE-FalconLeg-L", engine=None, modules=[], skin_temperature=420.0, bounding_box=_leg_bbox)
        self.leg_obj = SimpleNamespace(part=self.leg_part, deployable=True)

        class _LegProxy:
            part = self.leg_part
            deployable = True

            @property
            def deployed(self) -> bool:
                return sim.legs_deployed

            @deployed.setter
            def deployed(self, val: bool) -> None:
                sim.legs_deployed = bool(val)

        self.leg_proxy = _LegProxy()
        self.clamp_obj = SimpleNamespace(
            part=SimpleNamespace(name="launchClamp1", engine=None, modules=[]),
            release=lambda: setattr(sim, "clamps_released", True),
        )
        self.dir_and_up_calls: list[tuple[pdg.Vec3, pdg.Vec3, float]] = []

        def _set_dir_and_up(direction: pdg.Vec3, up: pdg.Vec3, roll: float = 0.0) -> None:
            sim.dir_and_up_calls.append((direction, up, float(roll)))
            sim.ap.target_direction = direction
            sim.ap.up_reference = up
            sim.ap.target_roll = float(roll)

        self.ap = SimpleNamespace(
            reference_frame="srf",
            target_roll=float("nan"),
            target_direction=self.dir_bf,
            up_reference=(0.0, 1.0, 0.0),
            engaged=False,
            set_direction_and_up=_set_dir_and_up,
        )
        self.control = SimpleNamespace(throttle=0.0, sas=False, rcs=False, sas_mode=None, gear=True, nodes=[])
        self.comms = SimpleNamespace(can_communicate=True)
        self.ctx = self._build_ctx()

    def _com_to_nozzles_m(self) -> float:
        prop_t = max(0.0, (self.mass_kg - self.dry_mass_kg) / 1000.0)
        return 14.5 + 0.08 * prop_t

    def _available_thrust_n(self) -> float:
        if self.mass_kg <= self.dry_mass_kg + 1.0:
            return 0.0
        alt_m = max(0.0, pdg.norm(self.r_bf) - KERBIN_R)
        p_atm = math.exp(-alt_m / 5600.0)
        total = 0.0
        for e in self.engines:
            if e.active:
                raw = e.max_vacuum_thrust - p_atm * (e.max_vacuum_thrust - e.max_thrust)
                total += raw * float(e.thrust_limit)
        return total

    def _drag_accel_bf(self) -> pdg.Vec3:
        alt_m = max(0.0, pdg.norm(self.r_bf) - KERBIN_R)
        spd = pdg.norm(self.v_bf)
        if spd < 1e-3 or alt_m > 70_000.0:
            return (0.0, 0.0, 0.0)
        u_pro = pdg.scale(self.v_bf, 1.0 / spd)
        sin_aoa = math.sqrt(max(0.0, 1.0 - max(-1.0, min(1.0, pdg.dot(self.dir_bf, u_pro))) ** 2))
        # Broadside belly-first cylinder has ~4.5x higher drag area than axial tail-first cylinder!
        cd_area = 14.0 + 52.0 * (sin_aoa * sin_aoa) + (12.0 if self.airbrake.deployed else 0.0)
        rho = 1.225 * math.exp(-alt_m / 5600.0)
        a_drag = pdg.scale(u_pro, -0.5 * rho * cd_area * spd * spd / max(1.0, self.mass_kg))
        # Body lift perpendicular to velocity in the (u_pro, dir_bf) plane during belly glide.
        cos_aoa = pdg.dot(self.dir_bf, u_pro)
        lift_dir_raw = pdg.sub(self.dir_bf, pdg.scale(u_pro, cos_aoa))
        if pdg.norm(lift_dir_raw) > 1e-4 and cos_aoa > -0.2:
            cl_area = 22.0 * sin_aoa * max(0.0, cos_aoa)
            a_lift = pdg.scale(pdg.unit(lift_dir_raw), 0.5 * rho * cl_area * spd * spd / max(1.0, self.mass_kg))
            return pdg.add(a_drag, a_lift)
        return a_drag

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
                return _latlon_to_bf(lat, lon, KERBIN_R + sim.pad.deck_alt_m + 2.6)

        class _Vessel:
            name = "Phoenix 1"
            reference_frame = "vref"
            surface_reference_frame = "vsrf"
            crew_count = 0
            orbit = SimpleNamespace(body=_Body(), periapsis_altitude=25_000.0)
            comms = sim.comms
            control = sim.control
            auto_pilot = sim.ap

            @property
            def parts(self):
                return SimpleNamespace(
                    all=[
                        sim.leg_part,
                        *[e.part for e in sim.engines],
                        *[f.part for f in sim.flaps],
                        sim.airbrake.part,
                        *([sim.clamp_obj.part] if not sim.clamps_released else []),
                    ],
                    engines=sim.engines,
                    legs=[sim.leg_proxy],
                    control_surfaces=[*sim.flaps, sim.airbrake],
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

            def flight(self, _rf=None):
                u = pdg.unit(sim.r_bf)
                alt_m = pdg.norm(sim.r_bf) - KERBIN_R
                pitch = math.degrees(math.asin(max(-1.0, min(1.0, pdg.dot(sim.dir_bf, u)))))
                return SimpleNamespace(
                    mean_altitude=alt_m,
                    surface_altitude=pdg.norm(sim.r_bf) - (KERBIN_R + sim.pad.deck_alt_m),
                    speed=pdg.norm(sim.v_bf),
                    vertical_speed=pdg.dot(sim.v_bf, u),
                    pitch=pitch,
                    drag_acceleration=sim._drag_accel_bf(),
                )

        return SimpleNamespace(
            conn=SimpleNamespace(trajectories=None, supports_streams=False),
            sc=SimpleNamespace(
                ut=sim.ut,
                SASMode=SimpleNamespace(stability_assist="stability_assist"),
                rails_warp_factor=0,
                physics_warp_factor=0,
            ),
            mj=None,
            autowarp=False,
            vessel=_Vessel(),
            wait_for_comms=lambda: None,
        )

    def step(self, dt: float) -> None:
        self.ut += dt
        self.mono += dt
        self.ctx.sc.ut = self.ut
        if not self.clamps_released or self.sit == "landed":
            return

        # Slew vessel attitude toward autopilot target at realistic 55 deg/s flip/aero rate.
        if self.ap.engaged:
            tgt = pdg.unit(self.ap.target_direction, fallback=self.dir_bf)
            ca = max(-1.0, min(1.0, pdg.dot(self.dir_bf, tgt)))
            ang = math.acos(ca)
            max_step = math.radians(55.0 * dt)
            if ang <= max_step or ang < 1e-6:
                self.dir_bf = tgt
            else:
                perp = pdg.unit(pdg.sub(tgt, pdg.scale(self.dir_bf, ca)))
                self.dir_bf = pdg.unit(pdg.add(pdg.scale(self.dir_bf, math.cos(max_step)), pdg.scale(perp, math.sin(max_step))))

        thr = max(0.0, min(1.0, float(self.control.throttle)))
        foot_agl = (pdg.norm(self.r_bf) - (KERBIN_R + self.pad.deck_alt_m)) - (self._com_to_nozzles_m() + 0.78)
        if thr == 0.0 and foot_agl < 3950.0 and any(e.active for e in self.engines):
            self.preflip_config_seen_below_4km = True
        if thr > 0.0 and pdg.dot(self.v_bf, pdg.unit(self.r_bf)) < -5.0:
            if self.flip_snapshot is None:
                self.flip_snapshot = (foot_agl, pdg.dot(self.v_bf, pdg.unit(self.r_bf)), pdg.norm(self.v_bf))
            self.min_flip_throttle_seen = min(self.min_flip_throttle_seen, thr)
            for e in self.engines:
                if e.active:
                    self.gimbal_limits_in_braking.append(float(e.gimbal_limit))
            if self.flaps[0].deployed and self.flaps[0].deploy_angle == 0.0 and self.flaps[2].deploy_angle == 65.0:
                self.flip_tuck_seen = True
            u_retro = pdg.unit(pdg.scale(self.v_bf, -1.0))
            tail_aoa = math.degrees(math.acos(max(-1.0, min(1.0, pdg.dot(self.dir_bf, u_retro)))))
            if tail_aoa < 20.0 and all(not f.deployed and f.authority_limiter == 0.0 for f in self.flaps):
                self.flaps_stowed_in_vertical_braking = True

        thrust_n = self._available_thrust_n() * thr
        a_thrust = pdg.scale(self.dir_bf, thrust_n / max(1.0, self.mass_kg))
        a_tot = pdg.add(pdg.add(pdg.effective_gravity_bf(self.r_bf, self.v_bf, KERBIN_MU, KERBIN_OMEGA), self._drag_accel_bf()), a_thrust)
        self.v_bf = pdg.add(self.v_bf, pdg.scale(a_tot, dt))
        self.r_bf = pdg.add(self.r_bf, pdg.scale(self.v_bf, dt))
        if thrust_n > 0.0:
            self.mass_kg = max(self.dry_mass_kg, self.mass_kg - (thrust_n / (310.0 * 9.80665)) * dt)

        self.max_alt_m = max(self.max_alt_m, pdg.norm(self.r_bf) - (KERBIN_R + self.pad.deck_alt_m))
        com_feet = self._com_to_nozzles_m() + (0.78 if self.legs_deployed else 0.0)
        u = pdg.unit(self.r_bf)
        if pdg.norm(self.r_bf) - com_feet <= (KERBIN_R + self.pad.deck_alt_m) and pdg.dot(self.v_bf, u) < 0.0:
            v_up_td = pdg.dot(self.v_bf, u)
            v_h_td = pdg.norm(pdg.sub(self.v_bf, pdg.scale(u, v_up_td)))
            self.td_components = (v_up_td, v_h_td)
            self.touchdown_speed_ms = pdg.norm(self.v_bf)
            r_pad = _latlon_to_bf(self.pad.lat, self.pad.lon, KERBIN_R + self.pad.deck_alt_m)
            u_pad = pdg.unit(r_pad)
            diff = pdg.sub(self.r_bf, r_pad)
            self.miss_m = pdg.norm(pdg.sub(diff, pdg.scale(u_pad, pdg.dot(diff, u_pad))))
            self.v_bf = (0.0, 0.0, 0.0)
            self.sit = "landed"


class TestPhoenixClosedLoopSimulations(unittest.TestCase):
    def test_trajectories_blackout_set_direction_and_up_and_abort_engine_restore(self) -> None:
        lz1 = bodies.KSC_LANDING_ZONES["lz_1"]
        r_hi = _latlon_to_bf(lz1.lat, lz1.lon - 2.5, KERBIN_R + 42_000.0)
        v_hi = pdg.add(pdg.scale(pdg.unit(r_hi), -320.0), (0.0, 0.0, 1650.0))
        sim = _Phoenix3DofSim(r_bf=r_hi, v_bf=v_hi, pad=lz1, mass_kg=46_000.0, dry_mass_kg=36_000.0)

        # Risk 5 setup: 7 engines initially active with VAB gimbal_limit=0.40 & thrust_limit=0.88; 2 outer inactive.
        for idx, eng in enumerate(sim.engines):
            eng.active = idx < 7
            eng.gimbal_limit = 0.40 if idx < 7 else 0.0
            eng.thrust_limit = 0.88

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
        tr.impact_position.return_value = _latlon_to_bf(lz1.lat + 0.15, lz1.lon + 0.35, KERBIN_R + lz1.deck_alt_m)
        tr.impact_patch.return_value = SimpleNamespace(end_ut=sim.ut + 80.0)
        sim.ctx.conn.trajectories = tr

        # Attach a Smart A.S.S. spy and prove land_phoenix_at_pad NEVER uses surface_vel_pitch/yaw/roll.
        sa = MagicMock()
        sim.ctx.mj = SimpleNamespace(
            supports_smart_ass=True,
            smart_ass=sa,
            SmartASSInterfaceMode=SimpleNamespace(surface="surface"),
            SmartASSAutopilotMode=SimpleNamespace(surface_prograde="svel_plus", off="off"),
        )

        ticks = {"n": 0}
        blackout_state: list[tuple[bool, object, tuple[float, ...]]] = []
        saw_zero_active_in_glide = False
        glide_rolls_seen: list[float] = []

        def _step_hi(dt: float) -> None:
            nonlocal saw_zero_active_in_glide
            ticks["n"] += 1
            if all(not e.active for e in sim.engines):
                saw_zero_active_in_glide = True
            if sim.ap.engaged:
                glide_rolls_seen.append(float(sim.ap.target_roll))
            if ticks["n"] == 2:
                sim.comms.can_communicate = False
            elif ticks["n"] == 4:
                blackout_state.append((
                    bool(sim.control.sas),
                    sim.control.sas_mode,
                    tuple(f.deploy_angle for f in sim.flaps),
                ))
                sim.comms.can_communicate = True
            elif ticks["n"] >= 7:
                raise KeyboardInterrupt
            sim.step(dt)

        with (
            patch("fsw.phoenix.time.sleep", side_effect=_step_hi),
            patch("fsw.phoenix.time.monotonic", side_effect=lambda: sim.mono),
            patch("fsw.phoenix.record_sample"),
            patch("fsw.phoenix.record_event"),
        ):
            with self.assertRaises(KeyboardInterrupt):
                phoenix.land_phoenix_at_pad(sim.ctx, lz1, wait_comms=False)

        self.assertEqual(
            (dp.entry.angle, dp.high_altitude.angle, dp.low_altitude.angle, dp.final_approach.angle),
            (80.0, 80.0, 75.0, 180.0),
        )
        # Blockers 1 & 2: set_direction_and_up(target_dir, u_dorsal, 0.0) drove roll-locked dorsal-leeward attitude;
        # Smart A.S.S. surface_prograde was NEVER used, and ap.target_roll was NEVER NaN during glide!
        self.assertGreater(len(sim.dir_and_up_calls), 0)
        for d_vec, up_vec, r_deg in sim.dir_and_up_calls:
            self.assertAlmostEqual(pdg.dot(d_vec, up_vec), 0.0, places=5)
            self.assertEqual(r_deg, 0.0)
        self.assertTrue(glide_rolls_seen and all(not math.isnan(r) and r == 0.0 for r in glide_rolls_seen))
        self.assertNotEqual(sa.autopilot_mode, "svel_plus")
        self.assertEqual(blackout_state, [(True, "stability_assist", (29.25, 29.25, 29.25, 29.25))])

        # Risk 5: Engines were safed during > 4 km entry, AND abort above 4 km restored exact initial (active, thrust_limit, gimbal_limit)!
        self.assertTrue(saw_zero_active_in_glide)
        self.assertEqual([e.active for e in sim.engines], [idx < 7 for idx in range(9)])
        self.assertTrue(all(abs(sim.engines[i].gimbal_limit - 0.40) < 1e-6 for i in range(7)))
        self.assertTrue(all(abs(sim.engines[i].gimbal_limit - 0.0) < 1e-6 for i in range(7, 9)))
        self.assertTrue(all(abs(e.thrust_limit - 0.88) < 1e-6 for e in sim.engines))
        self.assertFalse(tr.always_update)
        self.assertEqual(sim.control.throttle, 0.0)

    def test_phoenix_safety_guards_tipped_and_failed(self) -> None:
        lz1 = bodies.KSC_LANDING_ZONES["lz_1"]
        r_start = _latlon_to_bf(KSC_PAD_LAT, KSC_PAD_LON, KERBIN_R + KSC_PAD_ALT_M + 17.5)
        sim = _Phoenix3DofSim(r_bf=r_start, v_bf=(0.0, 0.0, 0.0), pad=lz1, on_clamps=True)
        # Tilted on pad -> Tipped.
        sim.dir_bf = (0.0, 1.0, 0.0)
        self.assertIsInstance(phoenix.hop_phoenix_to_pad(sim.ctx, "lz_2", wait_comms=False), Tipped)
        # Excessive pad mass (SL TWR < 1.15) -> Failed with clamps held.
        sim_heavy = _Phoenix3DofSim(r_bf=r_start, v_bf=(0.0, 0.0, 0.0), pad=lz1, mass_kg=800_000.0, on_clamps=True)
        res_h = phoenix.hop_phoenix_to_pad(sim_heavy.ctx, "lz_2", ascent_engines=3, wait_comms=False)
        self.assertIsInstance(res_h, Failed)
        self.assertFalse(sim_heavy.clamps_released)
        # Stable orbit (> 72 km, Pe >= 70 km) with deorbit=False -> Failed.
        sim_orb = _Phoenix3DofSim(r_bf=(KERBIN_R + 95_000.0, 0.0, 0.0), v_bf=(0.0, 0.0, 2250.0), pad=lz1)
        sim_orb.ctx.vessel.orbit.periapsis_altitude = 92_000.0
        self.assertIsInstance(phoenix.land_phoenix_at_pad(sim_orb.ctx, "lz_1", deorbit=False, wait_comms=False), Failed)

    def test_closed_loop_3dof_land_phoenix_at_pad_belly_glide_flip_and_touchdown(self) -> None:
        lz1 = bodies.KSC_LANDING_ZONES["lz_1"]
        r_pad = _latlon_to_bf(lz1.lat, lz1.lon, KERBIN_R + lz1.deck_alt_m)
        # 1. Nominal belly-first approach inside LZ-1 glide cone (6.5 km alt, ~1.02 km West on R=600 km Kerbin).
        r_init = _latlon_to_bf(lz1.lat, lz1.lon - 0.098, KERBIN_R + 6_500.0)
        u_init = pdg.unit(r_init)
        horiz_to_pad = pdg.unit(pdg.sub(pdg.sub(r_pad, r_init), pdg.scale(u_init, pdg.dot(pdg.sub(r_pad, r_init), u_init))))
        v_init = pdg.add(pdg.scale(u_init, -155.0), pdg.scale(horiz_to_pad, 62.0))

        sim = _Phoenix3DofSim(r_bf=r_init, v_bf=v_init, pad=lz1, mass_kg=46_000.0, dry_mass_kg=36_000.0)
        sim.dir_bf = phoenix.compute_belly_glide_direction(r_init, v_init, 78.0, 0.0)

        with (
            patch("fsw.phoenix.time.sleep", side_effect=lambda dt: sim.step(dt)),
            patch("fsw.phoenix.time.monotonic", side_effect=lambda: sim.mono),
            patch("fsw.phoenix.play_jingle"),
            patch("fsw.phoenix.record_sample"),
            patch("fsw.phoenix.record_event"),
            patch("fsw.phoenix.wait_until_settled", return_value=Ok("settled")),
            patch("fsw.phoenix.deorbit_to_ksc", return_value=Ok("deorbited")) as mock_deorbit,
        ):
            res = phoenix.land_phoenix_at_pad(
                sim.ctx,
                "lz_1",
                landing_engines=None,
                target_landing_twr=2.5,
                touchdown_speed=1.2,
                deorbit=True,
                pe_km=32.0,
                wait_comms=False,
            )

        self.assertIsInstance(
            res,
            Ok,
            msg=f"Phoenix landing failed: {res} | flip={sim.flip_snapshot} td_vh={sim.td_components} mass={sim.mass_kg:.0f} legs={sim.legs_deployed}",
        )
        mock_deorbit.assert_called_once()
        self.assertEqual(mock_deorbit.call_args.kwargs["descent_angles"], (80.0, 80.0, 75.0, 180.0))
        self.assertEqual(mock_deorbit.call_args.kwargs["pe_km"], 32.0)
        self.assertTrue(sim.preflip_config_seen_below_4km, "Landing engines must pre-configure below 4 km before flip")
        self.assertTrue(sim.flip_tuck_seen, "Starship flaps must command fwd=0 / aft=65 flip tuck while AoA >= 35 deg")
        self.assertTrue(sim.flaps_stowed_in_vertical_braking, "Starship flaps must retract/neutralize once tail AoA < 35 deg")
        self.assertGreaterEqual(sim.min_flip_throttle_seen, 0.35 - 1e-6, "Throttle must never cut below 0.35 mid-flip")
        self.assertTrue(sim.gimbal_limits_in_braking and all(g == 1.0 for g in sim.gimbal_limits_in_braking))
        self.assertTrue(sim.legs_deployed)
        self.assertEqual(sim.bbox_calls_in_flight, 1, "Exactly 1 pre-entry CoM calibration scan and 0 in-loop bbox scans")
        self.assertLess(sim.miss_m, 5.0, msg=f"Pad miss {sim.miss_m:.2f} m >= 5.0 m")
        self.assertLess(sim.touchdown_speed_ms, 2.0, msg=f"Hard touchdown {sim.touchdown_speed_ms:.2f} m/s")

        # 2. Off-nominal short-dispersed entry (~2.1 km West on Kerbin): reachable-aim clamping lands softly!
        r_short = _latlon_to_bf(lz1.lat, lz1.lon - 0.20, KERBIN_R + 6_500.0)
        u_short = pdg.unit(r_short)
        v_short = pdg.add(pdg.scale(u_short, -165.0), pdg.scale(horiz_to_pad, 48.0))
        sim_short = _Phoenix3DofSim(r_bf=r_short, v_bf=v_short, pad=lz1, mass_kg=46_000.0, dry_mass_kg=36_000.0)
        sim_short.dir_bf = phoenix.compute_belly_glide_direction(r_short, v_short, 78.0, 0.0)
        with (
            patch("fsw.phoenix.time.sleep", side_effect=lambda dt: sim_short.step(dt)),
            patch("fsw.phoenix.time.monotonic", side_effect=lambda: sim_short.mono),
            patch("fsw.phoenix.play_jingle"),
            patch("fsw.phoenix.record_sample"),
            patch("fsw.phoenix.record_event"),
            patch("fsw.phoenix.wait_until_settled", return_value=Ok("settled")),
        ):
            res_short = phoenix.land_phoenix_at_pad(sim_short.ctx, "lz_1", wait_comms=False)
        self.assertIsInstance(res_short, Ok, msg=f"Off-nominal dispersed soft landing failed: {res_short}")
        self.assertLess(sim_short.touchdown_speed_ms, 2.0, msg=f"Hard off-pad TD {sim_short.touchdown_speed_ms:.2f} m/s")

    def test_closed_loop_3dof_hop_phoenix_to_pad_2500m_and_5500m_belly_test_and_craft_wrappers(self) -> None:
        r_start = _latlon_to_bf(KSC_PAD_LAT, KSC_PAD_LON, KERBIN_R + KSC_PAD_ALT_M + 17.5)
        for pad_key, apex_m in (("lz_2", 2500.0), ("lz_1", 5500.0)):
            with self.subTest(pad=pad_key, apex_m=apex_m):
                target_pad = bodies.KSC_LANDING_ZONES[pad_key]
                sim = _Phoenix3DofSim(
                    r_bf=r_start,
                    v_bf=(0.0, 0.0, 0.0),
                    pad=target_pad,
                    mass_kg=58_000.0,
                    dry_mass_kg=36_000.0,
                    on_clamps=True,
                )
                with (
                    patch("fsw.phoenix.time.sleep", side_effect=lambda dt: sim.step(dt)),
                    patch("fsw.phoenix.time.monotonic", side_effect=lambda: sim.mono),
                    patch("fsw.phoenix.play_jingle"),
                    patch("fsw.phoenix.record_sample"),
                    patch("fsw.phoenix.record_event"),
                    patch("fsw.phoenix.wait_until_settled", return_value=Ok("settled")),
                ):
                    res = phoenix.hop_phoenix_to_pad(
                        sim.ctx,
                        pad_key,
                        apex_alt_m=apex_m,
                        ascent_engines=3,
                        landing_engines=None,
                        target_landing_twr=2.5,
                        touchdown_speed=1.2,
                        wait_comms=False,
                    )
                self.assertIsInstance(res, Ok, msg=f"Phoenix {apex_m:.0f} m hop to {pad_key} failed: {res}")
                self.assertTrue(sim.clamps_released)
                self.assertTrue(sim.legs_deployed)
                self.assertEqual(sim.bbox_calls_in_flight, 0)
                if apex_m >= 5000.0:
                    self.assertTrue(sim.flip_tuck_seen)
                    self.assertTrue(sim.flaps_stowed_in_vertical_braking)
                self.assertLess(sim.miss_m, 5.0, msg=f"Hop miss {sim.miss_m:.2f} m >= 5.0 m")
                self.assertLess(sim.touchdown_speed_ms, 2.0, msg=f"Hop TD {sim.touchdown_speed_ms:.2f} m/s >= 2.0 m/s")

        # Craft thin wrappers forward arguments cleanly.
        ctx = MagicMock()
        craft = Craft(SimpleNamespace(ctx=ctx, dry_run=False))
        with patch("fsw.craft._hop_phoenix_to_pad", return_value=Ok("hopped")) as m_hop:
            self.assertIsInstance(craft.hop_phoenix_to_pad("lz_2", apex_alt_m=2500.0), Ok)
        m_hop.assert_called_once_with(
            ctx,
            "lz_2",
            apex_alt_m=2500.0,
            ascent_engines=None,
            landing_engines=None,
            target_landing_twr=2.5,
            touchdown_speed=1.2,
            leg_deploy_alt_m=250.0,
            wait_comms=True,
        )
        with patch("fsw.craft._land_phoenix_at_pad", return_value=Ok("landed")) as m_land:
            self.assertIsInstance(craft.land_phoenix_at_pad("lz_1", deorbit=True, pe_km=32.0), Ok)
        m_land.assert_called_once_with(
            ctx,
            "lz_1",
            landing_engines=None,
            target_landing_twr=2.5,
            touchdown_speed=1.2,
            leg_deploy_alt_m=250.0,
            deorbit=True,
            pe_km=32.0,
            daylight=True,
            wait_comms=True,
        )


if __name__ == "__main__":
    unittest.main()
