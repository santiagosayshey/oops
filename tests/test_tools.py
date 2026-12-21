"""Offline unit tests for OOPS tools (career_state.py, lint.py)."""

from __future__ import annotations

import json
from pathlib import Path
import tempfile
import unittest

from tools import career_state, lint


class TestCareerState(unittest.TestCase):
    def _write_sfs_cache(self, cache_path: Path, sfs_path: Path, vessels_total: int, vessels_debris: int) -> None:
        sfs_path.write_text("GAME {}\n", encoding="utf-8")
        mtime = round(sfs_path.stat().st_mtime, 3)
        baseline = {
            "schema_version": career_state.SCHEMA_VERSION,
            "source": "sfs",
            "captured_at": "2026-01-01T00:00:00Z",
            "game_ut": 1000.0,
            "game_time": "Y1 D1 00:16",
            "sfs_mtime": mtime,
            "scene": "space_center",
            "active_vessel": None,
            "career": {
                "funds": 500_000.0,
                "science": 120.0,
                "reputation": 400.0,
                "unlocked_nodes": 40,
                "total_nodes": 145,
                "vessels_total": vessels_total,
                "vessels_debris": vessels_debris,
            },
            "active_contracts": [],
            "roster": {"available": ["Jebediah Kerman"], "assigned": []},
            "hestia": None,
        }
        cache_path.write_text(json.dumps(baseline), encoding="utf-8")
        with career_state._BASELINE_LOCK:
            career_state._SFS_BASELINE_CACHE.pop(str(sfs_path), None)

    def test_editor_scene_preserves_sfs_vessel_counts(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            sfs_path = tmp_dir / "persistent.sfs"
            cache_path = tmp_dir / "career_state.json"
            self._write_sfs_cache(cache_path, sfs_path, vessels_total=14, vessels_debris=2)

            for scene in ("editor_sph", "editor_vab", "space_center", "tracking_station"):
                with self.subTest(scene=scene):
                    merged = career_state.write_live_snapshot(
                        {
                            "game_ut": 1200.0,
                            "scene": scene,
                            "active_vessel": None,
                            "funds": 510_000.0,
                            "science": 125.0,
                            "reputation": 405.0,
                            "vessels_total": 0,
                            "vessels_debris": 0,
                        },
                        sfs_path=sfs_path,
                        cache_path=cache_path,
                    )
                    self.assertEqual(merged["scene"], scene)
                    self.assertEqual(merged["career"]["vessels_total"], 14)
                    self.assertEqual(merged["career"]["vessels_debris"], 2)

    def test_flight_scene_zero_live_vessels_preserves_sfs_but_positive_updates(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            sfs_path = tmp_dir / "persistent.sfs"
            cache_path = tmp_dir / "career_state.json"
            self._write_sfs_cache(cache_path, sfs_path, vessels_total=9, vessels_debris=1)

            # Transient 0 in flight scene preserves .sfs baseline
            merged_zero = career_state.write_live_snapshot(
                {
                    "game_ut": 1300.0,
                    "scene": "flight",
                    "vessels_total": 0,
                    "vessels_debris": 0,
                },
                sfs_path=sfs_path,
                cache_path=cache_path,
            )
            self.assertEqual(merged_zero["career"]["vessels_total"], 9)
            self.assertEqual(merged_zero["career"]["vessels_debris"], 1)

            # Positive live count in flight scene updates counts
            merged_live = career_state.write_live_snapshot(
                {
                    "game_ut": 1400.0,
                    "scene": "flight",
                    "vessels_total": 11,
                    "vessels_debris": 3,
                },
                sfs_path=sfs_path,
                cache_path=cache_path,
            )
            self.assertEqual(merged_live["career"]["vessels_total"], 11)
            self.assertEqual(merged_live["career"]["vessels_debris"], 3)


class TestLint(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        (
            cls.craft_methods,
            cls.mission_methods,
            cls.fsw_funcs,
            cls.fsw_mod_funcs,
        ) = lint._load_fsw_signatures()
        cls.krpc_enums = lint._load_krpc_enums()

    def _lint_mission_source(self, src: str) -> tuple[list[str], list[str]]:
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "synthetic_mission.py"
            p.write_text(src, encoding="utf-8")
            return lint.lint_file(
                p,
                craft_methods=self.craft_methods,
                mission_methods=self.mission_methods,
                fsw_funcs=self.fsw_funcs,
                fsw_mod_funcs=self.fsw_mod_funcs,
                krpc_enums=self.krpc_enums,
                rel_path=Path("missions/synthetic_mission.py"),
            )

    def test_private_fsw_funcs_filtered_out(self) -> None:
        self.assertTrue(all(not name.startswith("_") for name in self.fsw_funcs))
        for mod_map in self.fsw_mod_funcs.values():
            self.assertTrue(all(not name.startswith("_") for name in mod_map))

    def test_clean_thin_mission_passes(self) -> None:
        src = (
            '"""Clean thin mission fixture."""\n'
            "from fsw import Mission\n\n"
            'with Mission("Test") as mission:\n'
            "    craft = mission.craft()\n"
            '    if mission.step("launch"):\n'
            '        craft.require(craft.launch_to_orbit(alt_km=100.0), "launch")\n'
            '        craft.require(craft.circularize(at="apoapsis"), "circ")\n'
            '        mission.wait_for_player("Check panels.\\nPress Continue.")\n'
        )
        errs, warns = self._lint_mission_source(src)
        self.assertEqual(errs, [])
        self.assertEqual(warns, [])

    def test_raw_flight_escape_hatches_error(self) -> None:
        cases = [
            ("ctx.mj.maneuver_planner.abort_node_execution()\n", "raw ctx.mj"),
            ("craft.vessel.control.add_node(100.0, prograde=10.0)\n", "raw .add_node()"),
            ("craft.vessel.control.throttle = 1.0\n", "raw .control.throttle"),
            ("craft.vessel.control.forward = -0.5\n", "raw .control.forward"),
            ("ap = craft.vessel.auto_pilot\n_ = ap\n", "raw .auto_pilot"),
        ]
        for snippet, expected_substr in cases:
            with self.subTest(snippet=snippet.strip()):
                src = (
                    '"""Bad escape hatch."""\n'
                    "from fsw import Mission\n\n"
                    'with Mission("Test") as mission:\n'
                    "    craft = mission.craft()\n"
                    "    ctx = mission.ctx\n"
                    "    _ = ctx\n"
                    f"    {snippet}"
                )
                errs, _ = self._lint_mission_source(src)
                self.assertTrue(
                    any(expected_substr in e for e in errs),
                    f"Expected '{expected_substr}' in {errs}",
                )

    def test_unchecked_outcome_craft_call_errors(self) -> None:
        src = (
            '"""Unchecked outcome."""\n'
            "from fsw import Mission\n\n"
            'with Mission("Test") as mission:\n'
            "    craft = mission.craft()\n"
            "    craft.circularize()\n"
        )
        errs, _ = self._lint_mission_source(src)
        self.assertTrue(any("unchecked Outcome from craft.circularize()" in e for e in errs), errs)

    def test_long_prompt_and_long_script_warnings(self) -> None:
        src_prompt = (
            '"""Long prompt."""\n'
            "from fsw import Mission\n\n"
            'with Mission("Test") as mission:\n'
            "    craft = mission.craft()\n"
            '    mission.wait_for_player("Line 1\\nLine 2\\nLine 3\\nLine 4")\n'
            '    craft.hand_over("' + ("x" * 230) + '")\n'
        )
        errs, warns = self._lint_mission_source(src_prompt)
        self.assertEqual(errs, [])
        self.assertTrue(any("wait_for_player() prompt too long" in w for w in warns), warns)
        self.assertTrue(any("hand_over() prompt too long" in w for w in warns), warns)

        src_long = (
            '"""Long mission."""\n'
            "from fsw import Mission\n\n"
            'with Mission("Test") as mission:\n'
            "    _ = mission\n"
            + ("    # padding line\n" * 355)
        )
        errs_long, warns_long = self._lint_mission_source(src_long)
        self.assertEqual(errs_long, [])
        self.assertTrue(any("exceeds thin-mission limit" in w for w in warns_long), warns_long)

    def test_module_qualified_fsw_call_and_checked_enums(self) -> None:
        src = (
            '"""Module-qualified call check."""\n'
            "from fsw import maneuver, warp\n\n"
            "def f(ctx):\n"
            '    maneuver.circularize(ctx, "not_a_time_ref")\n'
            "    warp.warp_to(ctx, 1000.0, bogus_kw=1)\n"
        )
        errs, _ = self._lint_mission_source(src)
        self.assertTrue(any("unexpected keyword argument 'bogus_kw'" in e for e in errs), errs)
        if "TimeReference" in self.krpc_enums:
            self.assertTrue(any("invalid TimeReference 'not_a_time_ref'" in e for e in errs), errs)

        if "ControlState" in self.krpc_enums and "VesselSituation" in self.krpc_enums:
            src_enum = (
                '"""Bad enum check."""\n'
                "def g(sc):\n"
                "    _ = sc.ControlState.bogus_ctrl\n"
                "    _ = sc.VesselSituation.bogus_sit\n"
            )
            errs_e, _ = self._lint_mission_source(src_enum)
            self.assertTrue(any("invalid ControlState member 'bogus_ctrl'" in e for e in errs_e), errs_e)
            self.assertTrue(any("invalid VesselSituation member 'bogus_sit'" in e for e in errs_e), errs_e)

    def test_standard_rendezvous_distance_rule(self) -> None:
        ok_src = (
            '"""Standard 100 m standoff."""\n'
            "def f(craft):\n"
            '    craft.require(craft.rendezvous("Hestia 1"), "rdv1")\n'
            '    craft.require(craft.rendezvous("Hestia 1", distance_m=100), "rdv2")\n'
            '    craft.require(craft.rendezvous("Hestia 1", distance_m=50), "rdv3")  # lint: ignore rendezvous-distance\n'
        )
        errs_ok, _ = self._lint_mission_source(ok_src)
        self.assertEqual(errs_ok, [])

        bad_src = (
            '"""Non-standard standoff without ignore."""\n'
            "def f(craft):\n"
            '    craft.require(craft.rendezvous("Hestia 1", distance_m=50), "rdv")\n'
        )
        errs_bad, _ = self._lint_mission_source(bad_src)
        self.assertTrue(any("standoff must be 100 m" in e for e in errs_bad), errs_bad)


class TestTransferWindowPreview(unittest.TestCase):
    def test_fmt_kerbin_ut_and_refuses_existing_nodes(self) -> None:
        from unittest.mock import MagicMock
        from tools import status

        self.assertEqual(status._fmt_kerbin_ut(0), "Y1 D001 00:00")
        self.assertEqual(status._fmt_kerbin_ut(426 * 21600), "Y2 D001 00:00")

        conn = MagicMock()
        conn.krpc.game_scene.name = "flight"
        vessel = conn.space_center.active_vessel
        vessel.name = "Hestia 2"
        vessel.situation.name = "orbiting"
        vessel.control.nodes = [MagicMock()]

        rc = status._print_transfer_window(conn, "Duna")
        self.assertEqual(rc, 1)

    def test_dry_run_plans_and_clears_nodes(self) -> None:
        from unittest.mock import MagicMock
        from tools import status

        conn = MagicMock()
        conn.krpc.game_scene.name = "flight"
        sc = conn.space_center
        sc.ut = 1000.0
        duna = MagicMock()
        duna.name = "Duna"
        sc.bodies = {"Duna": duna}

        vessel = sc.active_vessel
        vessel.name = "Hestia 2"
        vessel.situation.name = "orbiting"
        vessel.orbit.body.name = "Kerbin"
        vessel.orbit.apoapsis_altitude = 110_000.0
        vessel.orbit.periapsis_altitude = 110_000.0
        vessel.control.nodes = []

        created_nodes = []

        def _make_node(ut_val: float, dv_val: float):
            nd = MagicMock()
            nd.ut = ut_val
            nd.delta_v = dv_val
            nd.orbit.body.name = "Kerbin"
            nd.orbit.time_to_soi_change = 250 * 21600.0
            nd.orbit.next_orbit.body.name = "Duna"
            nd.orbit.next_orbit.periapsis_altitude = 120_000.0
            nd.remove.side_effect = lambda: vessel.control.nodes.clear()
            created_nodes.append(nd)
            vessel.control.nodes = [nd]

        mp = conn.mech_jeb.maneuver_planner
        mp.operation_interplanetary_transfer.error_message = ""
        mp.operation_interplanetary_transfer.make_nodes.side_effect = lambda: _make_node(1000.0 + 100 * 21600.0, 1080.0)

        rc = status._print_transfer_window(conn, "Duna")
        self.assertEqual(rc, 0)
        self.assertEqual(vessel.control.nodes, [])
        self.assertEqual(len(created_nodes), 1)
        created_nodes[0].remove.assert_called()


if __name__ == "__main__":
    unittest.main()
