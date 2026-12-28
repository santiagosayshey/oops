"""Offline unit tests for OOPS tools (career_state.py, inspect_craft.py, lint.py)."""

from __future__ import annotations

import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from tools import career_state, inspect_craft, lint, missions


def _part_block(
    uid: str,
    *,
    istg: int = 0,
    y: float = 10.0,
    rot: tuple[float, float, float, float] | None = None,
    links: list[str] | None = None,
    att_nodes: dict[str, str] | None = None,
    modules: list[tuple[str, dict[str, str]]] | None = None,
    resources: dict[str, float] | None = None,
) -> str:
    lines = [
        "PART",
        "{",
        f"\tpart = {uid}",
        f"\tpos = 0,{y},0",
    ]
    if rot is not None:
        lines.append(f"\trot = {rot[0]},{rot[1]},{rot[2]},{rot[3]}")
    lines.append(f"\tistg = {istg}")
    for lk in links or ():
        lines.append(f"\tlink = {lk}")
    for aname, target in (att_nodes or {}).items():
        lines.append(f"\tattN = {aname},{target}_0|0|0_0|1|0")
    for mname, kv in modules or ():
        lines.extend(["\tMODULE", "\t{", f"\t\tname = {mname}"])
        for k, v in kv.items():
            lines.append(f"\t\t{k} = {v}")
        lines.append("\t}")
    for rname, amt in (resources or {}).items():
        lines.extend(["\tRESOURCE", "\t{", f"\t\tname = {rname}", f"\t\tamount = {amt}", "\t}"])
    lines.append("}")
    return "\n".join(lines)


def _craft_text(ship: str, blocks: list[str], *, ship_type: str = "VAB") -> str:
    header = f"ship = {ship}\nversion = 1.12.5\ntype = {ship_type}\n"
    return header + "\n".join(blocks) + "\n"


def _synthetic_catalog() -> dict[str, dict]:
    return {
        "command-25-1": {"mass": 3.0, "torque": 15.0, "category": "Pods"},
        "probestacksmall": {"mass": 0.1, "torque": 1.0, "category": "Pods"},
        "restock-drone-core-375-1": {"mass": 0.5, "torque": 15.0, "category": "Pods"},
        "heatshield2": {"mass": 0.5, "category": "Thermal"},
        "launchescapesystem": {
            "mass": 1.0,
            "engine": {
                "thrust_vac": 750.0,
                "isp_vac": 180.0,
                "isp_sl": 160.0,
                "propellants": {"SolidFuel": 1.0},
                "is_srb": True,
            },
        },
        "sciencebox": {"mass": 0.05},
        "dockingport2": {"mass": 0.05},
        "rcsblock-aero-5way-1": {"mass": 0.05},
        "solarpanelsp10l": {"mass": 0.1},
        "mediumdishantenna": {"mass": 0.05},
        "battery-rad-125": {"mass": 0.04},
        "decoupler.2": {"mass": 0.16, "is_decoupler": True},
        "decoupler.1p5": {"mass": 0.09, "is_decoupler": True},
        "hydrogen-25-2": {"mass": 1.5},
        "cryoengine-pavonis-1": {
            "mass": 1.2,
            "gimbal": 3.0,
            "engine": {
                "thrust_vac": 120.0,
                "isp_vac": 455.0,
                "isp_sl": 120.0,
                "propellants": {"LqdHydrogen": 15.0, "Oxidizer": 1.0},
                "is_srb": False,
            },
        },
        "service-tank-375": {"mass": 2.0},
        "size3mediumtank": {"mass": 4.0},
        "size3smalltank": {"mass": 2.0},
        "engineplate3": {"mass": 0.5, "is_decoupler": True},
        "cryoengine-vulture-1": {
            "mass": 6.5,
            "gimbal": 4.0,
            "engine": {
                "thrust_vac": 1000.0,
                "isp_vac": 386.0,
                "isp_sl": 100.0,
                "propellants": {"LqdMethane": 3.0, "Oxidizer": 1.0},
                "is_srb": False,
            },
        },
        "size3largetank": {"mass": 18.0},
        "nflv-engine-ar1c-1": {
            "mass": 10.0,
            "gimbal": 5.0,
            "engine": {
                "thrust_vac": 4000.0,
                "isp_vac": 315.0,
                "isp_sl": 285.0,
                "propellants": {"LiquidFuel": 0.9, "Oxidizer": 1.1},
                "is_srb": False,
            },
        },
        "clydesdale": {
            "mass": 21.0,
            "gimbal": 1.0,
            "engine": {
                "thrust_vac": 3300.0,
                "isp_vac": 235.0,
                "isp_sl": 210.0,
                "propellants": {"SolidFuel": 1.0},
                "is_srb": True,
            },
        },
        "nflv-decoupler-radial-1": {"mass": 0.4, "is_decoupler": True},
        "mk4cockpit-1": {"mass": 5.0, "torque": 25.0, "category": "Pods"},
        "nfa-multimodal-25-2": {
            "mass": 4.0,
            "gimbal": 3.0,
            "engine": {
                "thrust_vac": 500.0,
                "isp_vac": 320.0,
                "isp_sl": 300.0,
                "propellants": {"LiquidFuel": 0.9, "Oxidizer": 1.1},
                "is_srb": False,
            },
        },
    }


def _build_kronos_athena_craft(
    *,
    payload_extra_lf: float = 0.0,
    s1_lf: float = 12000.0,
    s1_ox: float = 14667.0,
    s2_lch4: float = 19000.0,
    s2_ox: float = 6333.0,
    include_srb: bool = False,
    top_decoupler_enabled: bool = True,
    crossfeed_on: bool = False,
    include_rcs: bool = True,
    include_heatshield: bool = True,
    include_les: bool = True,
    science_boxes: int = 2,
    include_vulture: bool = True,
) -> str:
    """Build a synthetic Kronos 1 + Athena 3 craft for offline inspect_craft and MissionContract tests."""
    s1_stage = 5 if include_srb else 4
    srb_sep_stage = 4
    s2_stage = 3
    sm_stage = 2
    cm_sep_stage = 1

    pod_links = ["dockingPort2_101", "solarPanelSP10L_102", "mediumDishAntenna_103"]
    if include_les:
        pod_links.append("LaunchEscapeSystem_104")
    for idx in range(science_boxes):
        pod_links.append(f"ScienceBox_{110 + idx}")
    if include_heatshield:
        pod_links.append("HeatShield2_120")
    else:
        pod_links.append("Decoupler.2_130")

    blocks: list[str] = [
        _part_block(
            "command-25-1_100",
            istg=0,
            y=50.0,
            links=pod_links,
            modules=[("ModuleCommand", {})],
            resources={"ElectricCharge": 4000.0},
        ),
        _part_block(
            "dockingPort2_101",
            istg=0,
            y=51.0,
            modules=[("ModuleDockingNode", {"crossfeed": "True" if crossfeed_on else "False"})],
        ),
        _part_block(
            "solarPanelSP10L_102",
            istg=0,
            y=50.2,
            modules=[("ModuleDeployableSolarPanel", {})],
        ),
        _part_block("mediumDishAntenna_103", istg=0, y=50.5),
    ]
    if include_les:
        blocks.append(
            _part_block(
                "LaunchEscapeSystem_104",
                istg=0,
                y=53.0,
                att_nodes={"bottom": "command-25-1_100"},
                modules=[
                    (
                        "ModuleEnginesFX",
                        {"ACTIONS": ""},
                    )
                ],
                resources={"SolidFuel": 30.0},
            ).replace(
                "\t\tACTIONS = ",
                "\t\tACTIONS\n\t\t{\n\t\t\tActivateAction\n\t\t\t{\n\t\t\t\tactionGroup = Abort\n\t\t\t}\n\t\t}",
            )
        )
    for idx in range(science_boxes):
        blocks.append(_part_block(f"ScienceBox_{110 + idx}", istg=0, y=50.1))

    if include_heatshield:
        blocks.append(
            _part_block(
                "HeatShield2_120",
                istg=0,
                y=49.0,
                links=["Decoupler.2_130"],
                modules=[("ModuleAblator", {})],
                resources={"Ablator": 800.0},
            )
        )

    sm_links = ["cryoengine-pavonis-1_141", "Decoupler.1p5_150"]
    if include_rcs:
        sm_links.append("rcsblock-aero-5way-1_142")

    blocks.extend([
        _part_block(
            "Decoupler.2_130",
            istg=cm_sep_stage,
            y=48.0,
            links=["hydrogen-25-2_140"],
            att_nodes={"top": "HeatShield2_120" if include_heatshield else "command-25-1_100", "bottom": "hydrogen-25-2_140"},
            modules=[
                (
                    "ModuleDecouple",
                    {
                        "stagingEnabled": "True",
                        "ACTIONS": "",
                    },
                )
            ],
        ).replace(
            "\t\tACTIONS = ",
            "\t\tACTIONS\n\t\t{\n\t\t\tDecoupleAction\n\t\t\t{\n\t\t\t\tactionGroup = Abort\n\t\t\t}\n\t\t}",
        ),
        _part_block(
            "hydrogen-25-2_140",
            istg=sm_stage,
            y=45.0,
            links=sm_links,
            resources={
                "LqdHydrogen": 15984.0,
                "Oxidizer": 1066.0,
                **({"LiquidFuel": payload_extra_lf} if payload_extra_lf > 0.0 else {}),
            },
        ),
        _part_block("cryoengine-pavonis-1_141", istg=sm_stage, y=42.0),
    ])
    if include_rcs:
        blocks.append(
            _part_block(
                "rcsblock-aero-5way-1_142",
                istg=sm_stage,
                y=45.0,
                modules=[("ModuleRCSFX", {})],
            )
        )

    s2_ep_links = ["Size3LargeTank_300"]
    if include_vulture:
        s2_ep_links.append("cryoengine-vulture-1_240")

    s1_tank_links = ["nflv-engine-ar1c-1_310"]
    if include_srb:
        s1_tank_links.append("nflv-decoupler-radial-1_320")

    blocks.extend([
        _part_block(
            "Decoupler.1p5_150",
            istg=sm_stage,
            y=40.0,
            links=["restock-drone-core-375-1_200"],
            att_nodes={"top": "hydrogen-25-2_140", "bottom": "restock-drone-core-375-1_200"},
            modules=[
                (
                    "ModuleDecouple",
                    {"stagingEnabled": "True" if top_decoupler_enabled else "False"},
                )
            ],
        ),
        _part_block(
            "restock-drone-core-375-1_200",
            istg=s2_stage,
            y=38.0,
            links=["service-tank-375_210"],
            modules=[("ModuleCommand", {})],
            resources={"ElectricCharge": 4000.0},
        ),
        _part_block(
            "service-tank-375_210",
            istg=s2_stage,
            y=35.0,
            links=["Size3MediumTank_220"],
            resources={"LqdMethane": s2_lch4 * 0.25, "Oxidizer": s2_ox * 0.25},
        ),
        _part_block(
            "Size3MediumTank_220",
            istg=s2_stage,
            y=30.0,
            links=["Size3SmallTank_225"],
            resources={"LqdMethane": s2_lch4 * 0.5, "Oxidizer": s2_ox * 0.5},
        ),
        _part_block(
            "Size3SmallTank_225",
            istg=s2_stage,
            y=26.0,
            links=["EnginePlate3_230"],
            resources={"LqdMethane": s2_lch4 * 0.25, "Oxidizer": s2_ox * 0.25},
        ),
        _part_block(
            "EnginePlate3_230",
            istg=s2_stage,
            y=24.0,
            links=s2_ep_links,
            att_nodes={"top": "Size3SmallTank_225", "bottom": "Size3LargeTank_300"},
            modules=[("ModuleDecouple", {"stagingEnabled": "True"})],
        ),
    ])
    if include_vulture:
        blocks.append(_part_block("cryoengine-vulture-1_240", istg=s2_stage, y=23.0))

    blocks.extend([
        _part_block(
            "Size3LargeTank_300",
            istg=s1_stage,
            y=15.0,
            links=s1_tank_links,
            resources={"LiquidFuel": s1_lf, "Oxidizer": s1_ox},
        ),
        _part_block("nflv-engine-ar1c-1_310", istg=s1_stage, y=5.0),
    ])
    if include_srb:
        blocks.extend([
            _part_block(
                "nflv-decoupler-radial-1_320",
                istg=srb_sep_stage,
                y=16.0,
                links=["Clydesdale_321"],
                modules=[("ModuleAnchoredDecoupler", {"stagingEnabled": "True"})],
            ),
            _part_block(
                "Clydesdale_321",
                istg=s1_stage,
                y=12.0,
                resources={"SolidFuel": 16400.0},
            ),
        ])

    return _craft_text("Kronos Athena Test", blocks)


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


class TestInspectCraft(unittest.TestCase):
    def test_resolve_craft_path(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            vab = root / "VAB"
            sph = root / "SPH"
            subs = root / "Subassemblies"
            for d in (vab, sph, subs):
                d.mkdir()
            rocket = vab / "Kronos Test.craft"
            plane = sph / "Helios Test.craft"
            core = subs / "Titan Core.craft"
            for p in (rocket, plane, core):
                p.write_text("ship = test\n", encoding="utf-8")

            with (
                patch.object(inspect_craft, "VAB_DIR", vab),
                patch.object(inspect_craft, "SPH_DIR", sph),
                patch.object(inspect_craft, "SUBASSEMBLIES_DIR", subs),
            ):
                self.assertEqual(inspect_craft.resolve_craft_path("VAB/Kronos Test"), rocket)
                self.assertEqual(inspect_craft.resolve_craft_path("vab/kronos test.craft"), rocket)
                self.assertEqual(inspect_craft.resolve_craft_path("SPH/Helios Test"), plane)
                self.assertEqual(inspect_craft.resolve_craft_path("Subassemblies/Titan Core"), core)
                self.assertEqual(inspect_craft.resolve_craft_path("Kronos Test"), rocket)
                self.assertEqual(inspect_craft.resolve_craft_path("Helios Test.craft"), plane)
                self.assertEqual(inspect_craft.resolve_craft_path(str(rocket)), rocket)
                self.assertIsNone(inspect_craft.resolve_craft_path("VAB/Nonexistent"))
                self.assertIsNone(inspect_craft.resolve_craft_path(""))

    def test_analyze_craft_snapshot_and_multi_burn_s1(self) -> None:
        cat = _synthetic_catalog()
        with tempfile.TemporaryDirectory() as tmp:
            vab = Path(tmp) / "VAB"
            vab.mkdir()
            cpath = vab / "Kronos MultiBurn.craft"
            cpath.write_text(
                _build_kronos_athena_craft(include_srb=True, crossfeed_on=True),
                encoding="utf-8",
            )
            snap = inspect_craft.analyze_craft(cpath, catalog=cat)

        self.assertEqual(snap.name, "Kronos MultiBurn")
        self.assertEqual(snap.body, "Kerbin")
        self.assertFalse(snap.is_sph)
        self.assertEqual(snap.blockers, [])
        self.assertTrue(snap.has_solar)
        self.assertTrue(snap.has_antenna)
        self.assertTrue(snap.has_science_box)
        self.assertEqual(snap.science_box_count, 2)
        self.assertTrue(snap.has_heatshield)
        self.assertTrue(snap.has_les)
        self.assertTrue(snap.has_rcs)
        self.assertEqual(len(snap.crossfeed_ports), 1)
        self.assertTrue(snap.has_part("command-25-1"))
        self.assertTrue(snap.has_part("Decoupler.2"))
        self.assertTrue(snap.has_part("Decoupler_2"))
        self.assertEqual(snap.part_counts["ScienceBox"], 2)
        self.assertEqual(snap.stages_for_part("cryoengine-vulture-1"), (3,))

        # Multi-burn S1: Stage 5 (SRB + core) + Stage 4 (core solo) > either stage alone.
        dv_s5 = snap.stage_dv_sum(5, 5)
        dv_s4 = snap.stage_dv_sum(4, 4)
        dv_s1 = snap.stage_dv_sum(4)
        self.assertGreater(dv_s5, 500.0)
        self.assertGreater(dv_s4, 500.0)
        self.assertAlmostEqual(dv_s1, dv_s5 + dv_s4, places=3)
        self.assertGreater(snap.stage_dv_sum(3), dv_s1 + 1000.0)

        pay_t = snap.payload_mass_above_stage(3)
        self.assertIsNotNone(pay_t)
        assert pay_t is not None
        self.assertGreater(pay_t, 12.0)
        self.assertLess(pay_t, 20.0)

    def test_payload_mass_above_stage_disabled_decoupler_fallback(self) -> None:
        cat = _synthetic_catalog()
        with tempfile.TemporaryDirectory() as tmp:
            vab = Path(tmp) / "VAB"
            vab.mkdir()
            c_en = vab / "Enabled.craft"
            c_dis = vab / "Disabled.craft"
            c_en.write_text(_build_kronos_athena_craft(top_decoupler_enabled=True), encoding="utf-8")
            c_dis.write_text(_build_kronos_athena_craft(top_decoupler_enabled=False), encoding="utf-8")

            snap_en = inspect_craft.analyze_craft(c_en, catalog=cat)
            snap_dis = inspect_craft.analyze_craft(c_dis, catalog=cat)

        pay_en = snap_en.payload_mass_above_stage(3)
        pay_dis = snap_dis.payload_mass_above_stage(3)
        self.assertIsNotNone(pay_en)
        self.assertIsNotNone(pay_dis)
        assert pay_en is not None and pay_dis is not None
        self.assertAlmostEqual(pay_en, pay_dis, places=2)

    def test_sph_skips_vertical_pad_twr_blockers(self) -> None:
        cat = _synthetic_catalog()
        # Mass ~80 t, single 500 kN engine -> TWR SL ~ 0.64 (< 1.15).
        blocks = [
            _part_block(
                "mk4cockpit-1_1",
                istg=0,
                y=10.0,
                links=["Size3LargeTank_2", "solarPanelSP10L_3", "mediumDishAntenna_4"],
                modules=[("ModuleCommand", {})],
            ),
            _part_block(
                "Size3LargeTank_2",
                istg=0,
                y=10.0,
                links=["nfa-multimodal-25-2_5"],
                resources={"LiquidFuel": 4500.0, "Oxidizer": 5500.0},
            ),
            _part_block("solarPanelSP10L_3", istg=0, y=10.0, modules=[("ModuleDeployableSolarPanel", {})]),
            _part_block("mediumDishAntenna_4", istg=0, y=10.0),
            _part_block("nfa-multimodal-25-2_5", istg=0, y=10.0),
        ]
        with tempfile.TemporaryDirectory() as tmp:
            sph_dir = Path(tmp) / "SPH"
            vab_dir = Path(tmp) / "VAB"
            sph_dir.mkdir()
            vab_dir.mkdir()
            sph_path = sph_dir / "LowTwrPlane.craft"
            vab_path = vab_dir / "LowTwrRocket.craft"
            sph_path.write_text(_craft_text("Plane", blocks, ship_type="SPH"), encoding="utf-8")
            vab_path.write_text(_craft_text("Rocket", blocks, ship_type="VAB"), encoding="utf-8")

            snap_sph = inspect_craft.analyze_craft(sph_path, catalog=cat)
            snap_vab = inspect_craft.analyze_craft(vab_path, catalog=cat)

        self.assertTrue(snap_sph.is_sph)
        self.assertEqual(snap_sph.blockers, [])
        self.assertFalse(snap_vab.is_sph)
        self.assertTrue(any("pad TWR SL" in b for b in snap_vab.blockers), snap_vab.blockers)

    def test_cryo_eclipse_ec_warning(self) -> None:
        cat = _synthetic_catalog()

        def _make_probe(*, ec: float, with_solar_and_probe: bool) -> str:
            if with_solar_and_probe:
                blocks = [
                    _part_block(
                        "command-25-1_1",
                        istg=0,
                        y=10.0,
                        links=["hydrogen-25-2_2", "solarPanelSP10L_3", "mediumDishAntenna_4"],
                        modules=[("ModuleCommand", {})],
                        resources={"ElectricCharge": ec},
                    ),
                    _part_block(
                        "hydrogen-25-2_2",
                        istg=0,
                        y=7.0,
                        links=["cryoengine-pavonis-1_5"],
                        resources={"LqdHydrogen": 15984.0, "Oxidizer": 1066.0},
                    ),
                    _part_block("solarPanelSP10L_3", istg=0, y=10.0, modules=[("ModuleDeployableSolarPanel", {})]),
                    _part_block("mediumDishAntenna_4", istg=0, y=10.0),
                    _part_block("cryoengine-pavonis-1_5", istg=0, y=5.0),
                ]
            else:
                blocks = [
                    _part_block(
                        "hydrogen-25-2_2",
                        istg=0,
                        y=7.0,
                        links=["cryoengine-pavonis-1_5"],
                        resources={"LqdHydrogen": 15984.0, "Oxidizer": 1066.0},
                    ),
                    _part_block("cryoengine-pavonis-1_5", istg=0, y=5.0),
                ]
            return _craft_text("CryoProbe", blocks)

        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp) / "VAB"
            d.mkdir()
            p_low = d / "LowEC.craft"
            p_ok = d / "OkEC.craft"
            p_dumb = d / "DumbBooster.craft"
            p_low.write_text(_make_probe(ec=500.0, with_solar_and_probe=True), encoding="utf-8")
            p_ok.write_text(_make_probe(ec=4000.0, with_solar_and_probe=True), encoding="utf-8")
            p_dumb.write_text(_make_probe(ec=0.0, with_solar_and_probe=False), encoding="utf-8")

            snap_low = inspect_craft.analyze_craft(p_low, catalog=cat)
            snap_ok = inspect_craft.analyze_craft(p_ok, catalog=cat)
            snap_dumb = inspect_craft.analyze_craft(p_dumb, catalog=cat)

        self.assertIsNotNone(snap_low.cryo_eclipse_warning)
        self.assertIn(snap_low.cryo_eclipse_warning, snap_low.warnings)
        self.assertFalse(any("CryoTanks" in b for b in snap_low.blockers))
        self.assertIsNone(snap_ok.cryo_eclipse_warning)
        self.assertIsNone(snap_dumb.cryo_eclipse_warning)

    def test_oops_parachute_audit_roles_and_duna_pressure_checks(self) -> None:
        cat = _synthetic_catalog()

        def _chute_block(
            part_uid: str,
            *,
            mod_name: str = "ModuleOOPSParachute",
            role_id: str = "Main",
            min_p: float = 0.04,
            dep_alt: float = 1000.0,
            b9_subtype: str | None = None,
        ) -> str:
            extra_mod = ""
            if b9_subtype is not None:
                extra_mod = (
                    "\tMODULE\n\t{\n"
                    "\t\tname = ModuleB9PartSwitch\n"
                    "\t\tmoduleID = parachuteRole\n"
                    f"\t\tcurrentSubtype = {b9_subtype}\n"
                    "\t}\n"
                )
            role_line = f"\t\troleId = {role_id}\n" if mod_name == "ModuleOOPSParachute" else ""
            return (
                "PART\n{\n"
                f"\tpart = {part_uid}\n"
                "\tpos = 0,11,0\n"
                "\tistg = 0\n"
                "\tMODULE\n\t{\n"
                f"\t\tname = {mod_name}\n"
                f"{role_line}"
                f"\t\tminAirPressureToOpen = {min_p}\n"
                f"\t\tdeployAltitude = {dep_alt}\n"
                "\t\tstagingEnabled = True\n"
                "\t}\n"
                f"{extra_mod}"
                "}\n"
            )

        def _analyze_case(
            part_uid: str,
            *,
            body: str = "Kerbin",
            mod_name: str = "ModuleOOPSParachute",
            role_id: str = "Main",
            min_p: float = 0.04,
            dep_alt: float = 1000.0,
            b9_subtype: str | None = None,
        ):
            blocks = [
                _part_block(
                    "command-25-1_1",
                    istg=0,
                    y=10.0,
                    links=[part_uid, "solarPanelSP10L_201", "mediumDishAntenna_202"],
                    modules=[("ModuleCommand", {})],
                ),
                _chute_block(
                    part_uid,
                    mod_name=mod_name,
                    role_id=role_id,
                    min_p=min_p,
                    dep_alt=dep_alt,
                    b9_subtype=b9_subtype,
                ),
                _part_block("solarPanelSP10L_201", istg=0, y=10.0, modules=[("ModuleDeployableSolarPanel", {})]),
                _part_block("mediumDishAntenna_202", istg=0, y=10.0),
            ]
            with tempfile.TemporaryDirectory() as tmp:
                p = Path(tmp) / "VAB" / "Cap.craft"
                p.parent.mkdir(parents=True)
                p.write_text(_craft_text("Cap", blocks), encoding="utf-8")
                return inspect_craft.analyze_craft(p, body=body, catalog=cat)

        # 1. PRS Main configured at 0.01 atm / 1000 m on Duna -> clean (0 blockers, 0 warnings)
        snap_duna_ok = _analyze_case("oops-prs-radial-1_200", body="Duna", role_id="Main", min_p=0.01, dep_alt=1000.0)
        self.assertEqual(snap_duna_ok.blockers, [])
        self.assertEqual(snap_duna_ok.warnings, [])
        self.assertTrue(any("PRS" in line and "Main" in line and "0.01" in line for line in snap_duna_ok.parachute_lines))

        # 2. PRS Main left at Kerbin default 0.04 atm on Duna -> warning to lower toward 0.01 atm (not blocker)
        snap_duna_warn = _analyze_case("oops-prs-radial-1_200", body="Duna", role_id="Main", min_p=0.04, dep_alt=1000.0)
        self.assertEqual(snap_duna_warn.blockers, [])
        self.assertTrue(any("minAirPressureToOpen = 0.04 atm on Duna" in w for w in snap_duna_warn.warnings), snap_duna_warn.warnings)

        # 3. PRS Main set > 0.04 atm on Duna -> BLOCKER
        snap_duna_hi = _analyze_case("oops-prs-radial-1_200", body="Duna", role_id="Main", min_p=0.06, dep_alt=1000.0)
        self.assertTrue(any("minAirPressureToOpen = 0.06 atm" in b for b in snap_duna_hi.blockers), snap_duna_hi.blockers)

        # 4. Stock ModuleParachute (clampMinAirPressure = 0.04) on Duna -> BLOCKER
        snap_stock_duna = _analyze_case("parachuteRadial_200", body="Duna", mod_name="ModuleParachute", min_p=0.04, dep_alt=1000.0)
        self.assertTrue(any("clampMinAirPressure = 0.04 atm" in b for b in snap_stock_duna.blockers), snap_stock_duna.blockers)

        # 5. PRS Drag chute on Kerbin at 50 m -> groundOnly=True, exempt from < 400 m Kerbin warning
        snap_drag = _analyze_case("oops-prs-radial-2_200", body="Kerbin", role_id="Drag", min_p=0.04, dep_alt=50.0, b9_subtype="Drag")
        self.assertEqual(snap_drag.blockers, [])
        self.assertEqual(snap_drag.warnings, [])
        self.assertTrue(any("Drag" in line and "True" in line for line in snap_drag.parachute_lines))

        # 6. PRS Main on Kerbin with deployAltitude = 300 m -> warning (< 400 m)
        snap_low_alt = _analyze_case("oops-prs-inline-125_200", body="Kerbin", role_id="Main", min_p=0.04, dep_alt=300.0)
        self.assertEqual(snap_low_alt.blockers, [])
        self.assertTrue(any("deployAltitude = 300 m" in w for w in snap_low_alt.warnings), snap_low_alt.warnings)

    def test_mu_parser_and_parts_recognize_module_oops_parachute(self) -> None:
        from tools import mu_parser, parts as parts_mod

        raw_cfg = (
            "\nUrlConfig\n{\n"
            "\tparentUrl = OOPS_Parts/Parts/parachutes/oops-prs-radial-2\n"
            "\tPART\n\t{\n"
            "\t\tname = oops-prs-radial-2\n"
            "\t\ttitle = PRS-R2 'Monsoon' Heavy Radial Parachute\n"
            "\t\tcategory = Utility\n"
            "\t\tTechRequired = heavyLanding\n"
            "\t\tmass = 0.42\n"
            "\t\tcost = 1150\n"
            "\t\tMODULE\n\t\t{\n"
            "\t\t\tname = ModuleOOPSParachute\n"
            "\t\t\tcanopyName = CanopyRoot\n"
            "\t\t\troleId = Main\n"
            "\t\t\tgroundOnly = false\n"
            "\t\t\tclampMinAirPressure = 0.01\n"
            "\t\t\tminAirPressureToOpen = 0.04\n"
            "\t\t\tdeployAltitude = 1000\n"
            "\t\t}\n"
            "\t\tMODULE\n\t\t{\n"
            "\t\t\tname = ModuleOOPSParachuteHousing\n"
            "\t\t\tcanopyRootName = CanopyRoot\n"
            "\t\t\triserStropName = RiserStrop\n"
            "\t\t}\n"
            "\t\tMODULE\n\t\t{\n"
            "\t\t\tname = ModuleB9PartSwitch\n"
            "\t\t\tmoduleID = parachuteRole\n"
            "\t\t\tSUBTYPE\n\t\t\t{\n"
            "\t\t\t\tname = Main\n"
            "\t\t\t\ttransform = Canopy_Main\n"
            "\t\t\t\tDATA\n\t\t\t\t{\n"
            "\t\t\t\t\troleId = Main\n"
            "\t\t\t\t\tgroundOnly = false\n"
            "\t\t\t\t\tclampMinAirPressure = 0.01\n"
            "\t\t\t\t}\n"
            "\t\t\t}\n"
            "\t\t\tSUBTYPE\n\t\t\t{\n"
            "\t\t\t\tname = Drag\n"
            "\t\t\t\ttransform = Canopy_Drag\n"
            "\t\t\t\tDATA\n\t\t\t\t{\n"
            "\t\t\t\t\troleId = Drag\n"
            "\t\t\t\t\tgroundOnly = true\n"
            "\t\t\t\t\tclampMinAirPressure = 0.04\n"
            "\t\t\t\t\tdefaultDeployAltitude = 50\n"
            "\t\t\t\t}\n"
            "\t\t\t}\n"
            "\t\t}\n"
            "\t}\n}\n"
            "\nUrlConfig\n{\n"
            "\tparentUrl = Squad/Parts/Utility/parachuteMk2-R/parachuteMk2-R\n"
            "\tPART\n\t{\n"
            "\t\tname = parachuteRadial\n"
            "\t\ttitle = Mk2-R Radial-Mount Parachute\n"
            "\t\tcategory = Utility\n"
            "\t\tTechRequired = survivability\n"
            "\t\tmass = 0.1\n"
            "\t\tcost = 400\n"
            "\t\tMODULE\n\t\t{\n"
            "\t\t\tname = ModuleParachute\n"
            "\t\t\tcanopyName = B_ParachuteRoot\n"
            "\t\t\tminAirPressureToOpen = 0.04\n"
            "\t\t\tdeployAltitude = 1000\n"
            "\t\t}\n"
            "\t}\n}\n"
        )

        # 1. tools/parts.py recognizes ModuleOOPSParachute, B9 parachuteRole DATA, and stock ModuleParachute
        parsed_parts = parts_mod._parse_parts(raw_cfg)
        prs_spec = parsed_parts["oops-prs-radial-2"]
        self.assertTrue(prs_spec["is_parachute"])
        self.assertNotIn("is_realchute", prs_spec)
        self.assertTrue(prs_spec["parachute"]["is_oops"])
        self.assertEqual(prs_spec["parachute"]["clamp_min_pressure"], 0.01)
        self.assertTrue(prs_spec["parachute"]["roles"]["drag"]["ground_only"])
        self.assertEqual(prs_spec["parachute"]["roles"]["drag"]["default_deploy_alt"], 50.0)
        stock_spec = parsed_parts["parachuteradial"]
        self.assertTrue(stock_spec["is_parachute"])
        self.assertFalse(stock_spec["parachute"]["is_oops"])

        # 2. tools/mu_parser.py records canopyName/riserStropName in depth_masks & sets is_parachute
        mu_parts = mu_parser._parse_config_cache_parts(raw_cfg)
        prs_hints = mu_parts["oops-prs-radial-2"]["module_hints"]
        self.assertTrue(prs_hints["is_parachute"])
        self.assertIn("CanopyRoot", prs_hints["depth_masks"])
        self.assertIn("RiserStrop", prs_hints["depth_masks"])
        stock_hints = mu_parts["parachuteradial"]["module_hints"]
        self.assertTrue(stock_hints["is_parachute"])
        self.assertIn("B_ParachuteRoot", stock_hints["depth_masks"])

        # 3. _should_skip_node skips Icon_Hidden only when skip_icon_hidden=True (parachute parts)
        icon_hidden_node = mu_parser.MuNode(name="RiserStrop", tag="Icon_Hidden", layer=0)
        self.assertFalse(mu_parser._should_skip_node(icon_hidden_node, set(), [], skip_icon_hidden=False))
        self.assertTrue(mu_parser._should_skip_node(icon_hidden_node, set(), [], skip_icon_hidden=True))

    def test_load_catalog_optional_returns_none_when_missing(self) -> None:
        orig_cat = inspect_craft._OPTIONAL_CATALOG
        orig_loaded = inspect_craft._OPTIONAL_CATALOG_LOADED
        try:
            inspect_craft._OPTIONAL_CATALOG = None
            inspect_craft._OPTIONAL_CATALOG_LOADED = False
            with patch.object(inspect_craft, "load_part_catalog", side_effect=FileNotFoundError("no mm")):
                self.assertIsNone(inspect_craft._load_catalog_optional())
        finally:
            inspect_craft._OPTIONAL_CATALOG = orig_cat
            inspect_craft._OPTIONAL_CATALOG_LOADED = orig_loaded

    def test_simulate_stages_blocks_fuel_across_docking_crossfeed_false(self) -> None:
        cat = _synthetic_catalog()
        cat.update(
            {
                "probestacklarge": {"mass": 3.403, "torque": 15.0, "category": "Pods"},
                "rockomax32.bw": {"mass": 2.0, "category": "FuelTank"},
                "liquidengine3.v2": {
                    "mass": 0.5,
                    "gimbal": 4.0,
                    "engine": {
                        "thrust_vac": 60.0,
                        "isp_vac": 345.0,
                        "isp_sl": 85.0,
                        "propellants": {"LiquidFuel": 0.9, "Oxidizer": 1.1},
                        "is_srb": False,
                    },
                },
                "externaltanktoroid": {"mass": 0.027, "category": "FuelTank"},
                "microengine.v2": {
                    "mass": 0.02,
                    "gimbal": 0.0,
                    "engine": {
                        "thrust_vac": 2.0,
                        "isp_vac": 315.0,
                        "isp_sl": 80.0,
                        "propellants": {"LiquidFuel": 0.9, "Oxidizer": 1.1},
                        "is_srb": False,
                    },
                },
                "heatshield1": {"mass": 0.58, "category": "Thermal"},
            }
        )

        def _make_aphrodite_craft(crossfeed_str: str) -> str:
            return _craft_text(
                "Aphrodite Synthetic",
                [
                    _part_block(
                        "probeStackLarge_1",
                        istg=-1,
                        y=42.0,
                        links=["Rockomax32.BW_2", "dockingPort2_4"],
                    ),
                    _part_block(
                        "Rockomax32.BW_2",
                        istg=-1,
                        y=40.0,
                        links=["liquidEngine3.v2_3"],
                        resources={"LiquidFuel": 1440.0, "Oxidizer": 1760.0},
                    ),
                    _part_block("liquidEngine3.v2_3", istg=3, y=38.0),
                    _part_block(
                        "dockingPort2_4",
                        istg=-1,
                        y=43.5,
                        links=["externalTankToroid_5"],
                        modules=[("ModuleDockingNode", {"crossfeed": crossfeed_str})],
                    ),
                    _part_block(
                        "externalTankToroid_5",
                        istg=2,
                        y=44.0,
                        links=["microEngine.v2_6", "HeatShield1_7"],
                        resources={"LiquidFuel": 27.0, "Oxidizer": 33.0},
                    ),
                    _part_block("microEngine.v2_6", istg=2, y=44.1),
                    _part_block("HeatShield1_7", istg=-1, y=44.3, resources={"Ablator": 200.0}),
                ],
            )

        parts_blocked = inspect_craft._parse_craft_parts(_make_aphrodite_craft("False"), cat)
        rows_blocked = {r["stage"]: r for r in inspect_craft._simulate_stages(parts_blocked)}
        # Stage 3 wet=23.08 t, dry=7.08 t (keeps 0.30 t toroid fuel + 0.20 t Ablator) -> ~3,998 m/s.
        self.assertAlmostEqual(rows_blocked[3]["m_wet"], 23.08, places=2)
        self.assertAlmostEqual(rows_blocked[3]["m_dry"], 7.08, places=2)
        self.assertAlmostEqual(rows_blocked[3]["dv_vac"], 3998.0, delta=3.0)
        # Stage 2 still has its isolated 0.30 t toroid propellant available.
        self.assertGreater(rows_blocked[2]["dv_vac"], 100.0)

        parts_open = inspect_craft._parse_craft_parts(_make_aphrodite_craft("True"), cat)
        rows_open = {r["stage"]: r for r in inspect_craft._simulate_stages(parts_open)}
        # With crossfeed=True, Stage 3 drains externalTankToroid too (dry=6.78 t, dv ~4,144 m/s) leaving Stage 2 empty.
        self.assertAlmostEqual(rows_open[3]["m_dry"], 6.78, places=2)
        self.assertAlmostEqual(rows_open[3]["dv_vac"], 4144.0, delta=3.0)
        self.assertEqual(rows_open[2]["dv_vac"], 0.0)

    def test_drill_ground_clearance_audit(self) -> None:
        cat = _synthetic_catalog()
        cat.update(
            {
                "oops-alr-375": {"mass": 3.0, "category": "Ground"},
                "oops-alr-250": {"mass": 1.25, "category": "Ground"},
                "oops-alr-500": {"mass": 5.685, "category": "Ground"},
                "landingleg1-2": {"mass": 0.1, "category": "Ground"},
                "radialdrill": {"mass": 1.25, "category": "Utility"},
                "minidrill": {"mass": 0.25, "category": "Utility"},
            }
        )

        # 1. Phoebe 4 geometry: RadialDrill (y=15.20, tip=9.38) on oops-alr-375 (y=15.71, deployPercent=80 -> gnd=12.70)
        #    Must pass cleanly with +3.32 m penetration (and report 100% legs: +2.71 m), zero blockers/warnings.
        phoebe_txt = _craft_text(
            "Phoebe Drill Pass",
            [
                _part_block("probeStackSmall_1", istg=-1, y=19.3, links=["oops-alr-375_2"]),
                _part_block(
                    "oops-alr-375_2",
                    istg=-1,
                    y=15.7105,
                    links=["RadialDrill_3", "RadialDrill_4"],
                    modules=[("ModuleAnimateGeneric", {"deployPercent": "80"})],
                ),
                _part_block("RadialDrill_3", istg=-1, y=15.198, rot=(0.0, 0.7071068, 0.0, 0.7071068)),
                _part_block("RadialDrill_4", istg=-1, y=15.198, rot=(0.0, 0.7071068, 0.0, -0.7071068)),
            ],
        )
        blockers: list[str] = []
        warnings: list[str] = []
        lines = inspect_craft._audit_drill_clearance(
            inspect_craft._parse_craft_parts(phoebe_txt, cat), blockers, warnings
        )
        self.assertEqual(blockers, [])
        self.assertEqual(warnings, [])
        joined = "\n".join(lines)
        self.assertIn("2x RadialDrill", joined)
        self.assertIn("+3.32 m", joined)
        self.assertIn("100% legs: +2.71 m", joined)

        # 2. MiniDrill (reach 1.77 m) mounted too high above oops-alr-250 (foot at y=10 - 3.17 = 6.83) -> BLOCKER.
        short_txt = _craft_text(
            "MiniDrill Too High",
            [
                _part_block("probeStackSmall_1", istg=-1, y=12.0, links=["oops-alr-250_2"]),
                _part_block("oops-alr-250_2", istg=-1, y=10.0, links=["MiniDrill_3"]),
                _part_block("MiniDrill_3", istg=-1, y=9.5),
            ],
        )
        b_short, w_short = [], []
        inspect_craft._audit_drill_clearance(inspect_craft._parse_craft_parts(short_txt, cat), b_short, w_short)
        self.assertEqual(len(b_short), 1)
        self.assertIn("ABOVE deployed oops-alr-250 ground plane", b_short[0])
        self.assertEqual(w_short, [])

        # 3. Tilted stock LT-2 (-35 deg around X matching KSP node_attach -> dy=-1.687 m) with MiniDrill (+0.12 m) -> WARN.
        #    foot_y = 10.0 - 1.687 = 8.313 m; MiniDrill at y=9.96 -> tip_y = 8.193 m -> penetration = +0.12 m (< 0.25 m).
        lt2_txt = _craft_text(
            "MiniDrill Marginal LT2",
            [
                _part_block("probeStackSmall_1", istg=-1, y=12.0, links=["landingLeg1-2_2", "MiniDrill_3"]),
                _part_block("landingLeg1-2_2", istg=-1, y=10.0, rot=(-0.3007058, 0.0, 0.0, 0.9537170)),
                _part_block("MiniDrill_3", istg=-1, y=9.96),
            ],
        )
        b_lt2, w_lt2 = [], []
        inspect_craft._audit_drill_clearance(inspect_craft._parse_craft_parts(lt2_txt, cat), b_lt2, w_lt2)
        self.assertEqual(b_lt2, [])
        self.assertEqual(len(w_lt2), 1)
        self.assertIn("slope margin", w_lt2[0])

        # 4. Stacked launch vehicle: lander RadialDrill + ALR-37 above decoupled Titan 2 booster ALR-50 -> ignores ALR-50.
        stacked_txt = _craft_text(
            "Phoebe On Titan",
            [
                _part_block("probeStackSmall_1", istg=-1, y=42.0, links=["oops-alr-375_2"]),
                _part_block("oops-alr-375_2", istg=-1, y=38.0, links=["RadialDrill_3", "Decoupler.2_4"]),
                _part_block("RadialDrill_3", istg=-1, y=37.5),
                _part_block("Decoupler.2_4", istg=3, y=36.0, links=["oops-alr-500_5"]),
                _part_block("oops-alr-500_5", istg=-1, y=10.0),
            ],
        )
        b_stk, w_stk = [], []
        lines_stk = inspect_craft._audit_drill_clearance(
            inspect_craft._parse_craft_parts(stacked_txt, cat), b_stk, w_stk
        )
        self.assertEqual(b_stk, [])
        self.assertEqual(w_stk, [])
        self.assertIn("oops-alr-375", "\n".join(lines_stk))
        self.assertNotIn("oops-alr-500", "\n".join(lines_stk))

        # 5. Upside-down RadialDrill -> BLOCKER.
        inv_txt = _craft_text(
            "Inverted Drill",
            [
                _part_block("probeStackSmall_1", istg=-1, y=15.0, links=["oops-alr-375_2"]),
                _part_block("oops-alr-375_2", istg=-1, y=12.0, links=["RadialDrill_3"]),
                _part_block("RadialDrill_3", istg=-1, y=11.5, rot=(1.0, 0.0, 0.0, 0.0)),
            ],
        )
        b_inv, w_inv = [], []
        inspect_craft._audit_drill_clearance(inspect_craft._parse_craft_parts(inv_txt, cat), b_inv, w_inv)
        self.assertEqual(len(b_inv), 1)
        self.assertIn("tilted", b_inv[0])

    def test_status_print_active_vessel_reports_active_and_max_total_not_stage0(self) -> None:
        import io
        from contextlib import redirect_stdout
        from types import SimpleNamespace
        from unittest.mock import MagicMock
        from tools import status as status_mod

        conn = MagicMock()
        v = conn.space_center.active_vessel
        v.name = "Aphrodite 1"
        v.situation = SimpleNamespace(name="orbiting")
        v.orbit.body.name = "Eve"
        v.orbit.body.gravitational_parameter = 8.17e12
        v.orbit.body.equatorial_radius = 700_000.0
        v.orbit.apoapsis_altitude = 100_000.0
        v.orbit.periapsis_altitude = 95_000.0
        v.orbit.inclination = 0.0
        v.orbit.period = 2400.0
        v.flight.return_value = SimpleNamespace(mean_altitude=98_000.0)
        v.mass = 9_575.0
        v.dry_mass = 6_580.0
        v.crew_count = 0
        v.control.current_stage = 3
        v.parts.engines = []
        v.parts.solar_panels = []
        v.parts.antennas = []
        v.resources.max.return_value = 0.0
        v.resources.amount.return_value = 0.0
        # KER stages[0] is Stage 0 parachute (0 m/s), while Stage 3 has 1021 m/s and total 1600 m/s.
        conn.kerbal_engineer_redux.available = True
        conn.kerbal_engineer_redux.stages.return_value = [
            SimpleNamespace(number=0, delta_v=0.0, total_delta_v=0.0),
            SimpleNamespace(number=2, delta_v=580.0, total_delta_v=580.0),
            SimpleNamespace(number=3, delta_v=1021.0, total_delta_v=1600.0),
        ]
        buf = io.StringIO()
        with redirect_stdout(buf):
            status_mod._print_active_vessel(conn, None, None)
        out = buf.getvalue()
        self.assertIn("stage=1021 m/s", out)
        self.assertIn("total=1600 m/s", out)

        # When MechJeb stage_stats is ready, it is queried strictly once (1 RPC) for both stage and total dV.
        class _CountingMJ:
            available = True
            ready = True

            def __init__(self) -> None:
                self.calls = 0

            @property
            def stage_stats(self):
                self.calls += 1
                return SimpleNamespace(
                    ut=1000.0,
                    vacuum=[
                        SimpleNamespace(stage=2, delta_v=580.0),
                        SimpleNamespace(stage=3, delta_v=1021.0),
                    ],
                    atmosphere=[],
                )

        mj = _CountingMJ()
        conn.mech_jeb = mj
        buf2 = io.StringIO()
        with redirect_stdout(buf2):
            status_mod._print_active_vessel(conn, None, None)
        self.assertEqual(mj.calls, 1)
        out2 = buf2.getvalue()
        self.assertIn("stage=1021 m/s", out2)
        self.assertIn("total=1601 m/s", out2)


class TestLint(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        (
            cls.craft_methods,
            cls.mission_methods,
            cls.fsw_funcs,
            cls.fsw_mod_funcs,
        ) = lint._load_fsw_signatures()
        cls.fleet_class_methods = lint._load_fleet_signatures()
        cls.krpc_enums = lint._load_krpc_enums()

    def _lint_mission_source(
        self,
        src: str,
        *,
        craft_catalog: dict[str, dict] | None = None,
        craft_resolver=None,
        rel_path: Path | None = None,
    ) -> tuple[list[str], list[str]]:
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "synthetic_mission.py"
            p.write_text(src, encoding="utf-8")
            return lint.lint_file(
                p,
                craft_methods=self.craft_methods,
                mission_methods=self.mission_methods,
                fsw_funcs=self.fsw_funcs,
                fsw_mod_funcs=self.fsw_mod_funcs,
                fleet_class_methods=self.fleet_class_methods,
                craft_catalog=craft_catalog,
                craft_resolver=craft_resolver,
                krpc_enums=self.krpc_enums,
                rel_path=rel_path or Path("missions/synthetic_mission.py"),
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
            "from fsw import phases\n"
            "from fsw.specs import KRONOS_2_S2\n\n"
            "def f(craft, ship):\n"
            '    phases.rendezvous(craft, "Hestia 1", actor=KRONOS_2_S2)\n'
            '    phases.rendezvous(craft, "Hestia 1", actor=KRONOS_2_S2, distance_m=100)\n'
            '    phases.rendezvous(craft, "Hestia 1", actor=KRONOS_2_S2, distance_m=50)  # lint: ignore rendezvous-distance\n'
            '    craft.require(craft.rendezvous("Hestia 1"), "rdv1")  # lint: ignore phases-bypass\n'
            '    craft.require(craft.rendezvous("Hestia 1", distance_m=100), "rdv2")  # lint: ignore phases-bypass\n'
            '    craft.require(craft.rendezvous("Hestia 1", distance_m=50), "rdv3")  # lint: ignore rendezvous-distance, phases-bypass\n'
            '    craft.require(ship.rendezvous("Hestia 1", distance_m=100), "rdv4")  # lint: ignore phases-bypass\n'
        )
        errs_ok, _ = self._lint_mission_source(ok_src)
        self.assertEqual(errs_ok, [])

        bad_src = (
            '"""Non-standard standoff across phases, craft, fleet/helper, and raw wrapper."""\n'
            "from fsw import phases\n"
            "from fsw.rendezvous import rendezvous_with_target\n"
            "from fsw.specs import KRONOS_2_S2\n\n"
            "def f(craft, ship, tgt):\n"
            '    phases.rendezvous(craft, "Hestia 1", actor=KRONOS_2_S2, distance_m=50)\n'
            '    craft.require(craft.rendezvous("Hestia 1", distance_m=50), "rdv1")\n'
            '    craft.require(ship.rendezvous("Hestia 1", distance_m=60), "rdv2")\n'
            '    craft.require(rendezvous_with_target(craft, tgt, desired_distance=75), "rdv3")\n'
        )
        errs_bad, _ = self._lint_mission_source(bad_src)
        self.assertTrue(any("phases.rendezvous() standoff must be 100 m" in e for e in errs_bad), errs_bad)
        self.assertTrue(any("craft.rendezvous() standoff must be 100 m" in e for e in errs_bad), errs_bad)
        self.assertTrue(any("ship.rendezvous() standoff must be 100 m" in e for e in errs_bad), errs_bad)
        self.assertTrue(any("rendezvous_with_target() standoff must be 100 m" in e for e in errs_bad), errs_bad)

    def test_rendezvous_phases_bypass_rule(self) -> None:
        ok_src = (
            '"""Active mission using phases.rendezvous and explicit opt-out."""\n'
            "from fsw import Helios2, phases\n"
            "from fsw.rendezvous import rendezvous_with_target\n"
            "from fsw.specs import KRONOS_2_S2\n\n"
            "def f(craft, tgt):\n"
            "    helios = Helios2(craft)\n"
            '    phases.rendezvous(craft, "Olympus", actor=KRONOS_2_S2)\n'
            '    craft.require(craft.rendezvous("Olympus"), "rdv1")  # lint: ignore phases-bypass\n'
            '    craft.require(helios.rendezvous("Olympus"), "rdv2")  # lint: ignore phases-bypass\n'
            '    craft.require(rendezvous_with_target(craft, tgt), "rdv3")  # lint: ignore phases-bypass\n'
        )
        errs_ok, _ = self._lint_mission_source(ok_src)
        self.assertEqual(errs_ok, [])

        bad_src = (
            '"""Direct rendezvous bypasses in active mission."""\n'
            "from fsw import Helios2\n"
            "from fsw.rendezvous import rendezvous_with_target\n\n"
            "def f(craft, ship, tgt):\n"
            "    helios = Helios2(craft)\n"
            '    craft.require(craft.rendezvous("Olympus"), "rdv1")\n'
            '    craft.require(helios.rendezvous("Olympus"), "rdv2")\n'
            '    craft.require(ship.rendezvous("Olympus"), "rdv3")\n'
            '    craft.require(rendezvous_with_target(craft, tgt), "rdv4")\n'
        )
        errs_bad, _ = self._lint_mission_source(bad_src)
        self.assertTrue(any("direct craft.rendezvous() bypasses phases.rendezvous()" in e for e in errs_bad), errs_bad)
        self.assertTrue(any("direct helios.rendezvous() bypasses phases.rendezvous()" in e for e in errs_bad), errs_bad)
        self.assertTrue(any("direct ship.rendezvous() bypasses phases.rendezvous()" in e for e in errs_bad), errs_bad)
        self.assertTrue(
            any("direct rendezvous_with_target() bypasses phases.rendezvous()" in e for e in errs_bad),
            errs_bad,
        )

        # Archived missions are exempt from active-mission bypass rules
        errs_arch, _ = self._lint_mission_source(bad_src, rel_path=Path("missions/archive/legacy_rdv.py"))
        self.assertFalse(any("bypasses phases.rendezvous()" in e for e in errs_arch), errs_arch)

    def test_recursive_fsw_fleet_and_phases_signatures_and_outcomes(self) -> None:
        self.assertIn("phases", self.fsw_mod_funcs)
        self.assertIn("liftoff", self.fsw_mod_funcs["phases"])
        self.assertIn("fleet.helios2", self.fsw_mod_funcs)
        self.assertIn("Helios2", self.fleet_class_methods)
        self.assertIn("Spaceplane", self.fleet_class_methods)

        src = (
            '"""Fleet and phases checks."""\n'
            "from fsw import Helios2, Mission, maneuver, phases\n"
            "from fsw.maneuver import circularize\n\n"
            'with Mission("Test") as mission:\n'
            "    craft = mission.craft()\n"
            "    ship = Helios2(craft)\n"
            "    ship.to_orbit(bad_kw=1)\n"
            "    ship.nonexistent()\n"
            '    phases.liftoff(craft, "Kerbin", stages=(), bogus_kw=1)\n'
            "    maneuver.circularize(mission.ctx)\n"
            "    circularize(mission.ctx)\n"
        )
        errs, _ = self._lint_mission_source(src)
        self.assertTrue(any("Helios2.to_orbit() got unexpected keyword argument 'bad_kw'" in e for e in errs), errs)
        self.assertTrue(any("unchecked Outcome from ship.to_orbit()" in e for e in errs), errs)
        self.assertTrue(any("unknown Helios2 method 'ship.nonexistent()'" in e for e in errs), errs)
        self.assertTrue(any("phases.liftoff() got unexpected keyword argument 'bogus_kw'" in e for e in errs), errs)
        self.assertTrue(any("unchecked Outcome from maneuver.circularize()" in e for e in errs), errs)
        self.assertTrue(any("unchecked Outcome from circularize()" in e for e in errs), errs)

        fleet_missing_doc = (
            '"""Fleet fixture."""\n'
            "class TestPlane:\n"
            "    def fly(self) -> None:\n"
            "        pass\n"
        )
        errs_doc, _ = self._lint_mission_source(fleet_missing_doc, rel_path=Path("fsw/fleet/test_plane.py"))
        self.assertTrue(any("TestPlane.fly() missing docstring" in e for e in errs_doc), errs_doc)

    def test_nested_defs_counted_in_max_mission_helpers(self) -> None:
        src = (
            '"""Nested helper count."""\n'
            "def outer_a():\n"
            "    def inner_a():\n"
            "        return 1\n"
            "    return inner_a()\n\n"
            "def outer_b():\n"
            "    def inner_b():\n"
            "        return 2\n"
            "    return inner_b()\n"
        )
        errs, warns = self._lint_mission_source(src)
        self.assertEqual(errs, [])
        self.assertTrue(any("4 helper functions" in w for w in warns), warns)

    def test_private_helper_warning_rule(self) -> None:
        bad_src = (
            '"""Mission with custom private guard helper."""\n'
            "from fsw import Mission\n\n"
            "def _guard_probe(craft):\n"
            '    craft.require_vessel(part_name="probeCoreOcto2_v2")\n\n'
            'with Mission("Test") as mission:\n'
            "    craft = mission.craft()\n"
            "    _guard_probe(craft)\n"
        )
        errs_bad, warns_bad = self._lint_mission_source(bad_src)
        self.assertEqual(errs_bad, [])
        self.assertTrue(
            any("top-level private helper '_guard_probe()'" in w for w in warns_bad),
            warns_bad,
        )

        # Active folder mission without report.md is warned; adding report.md archives and skips it.
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            folder = root / "missions" / "demo_probe"
            folder.mkdir(parents=True)
            probe_py = folder / "probe.py"
            probe_py.write_text(bad_src, encoding="utf-8")

            errs_folder, warns_folder = lint.lint_file(
                probe_py,
                craft_methods=self.craft_methods,
                mission_methods=self.mission_methods,
                fsw_funcs=self.fsw_funcs,
                fsw_mod_funcs=self.fsw_mod_funcs,
                fleet_class_methods=self.fleet_class_methods,
                krpc_enums=self.krpc_enums,
                rel_path=Path("missions/demo_probe/probe.py"),
            )
            self.assertEqual(errs_folder, [])
            self.assertTrue(
                any("top-level private helper '_guard_probe()'" in w for w in warns_folder),
                warns_folder,
            )

            (folder / "report.md").write_text("# Demo Debrief\n", encoding="utf-8")
            errs_arch_folder, warns_arch_folder = lint.lint_file(
                probe_py,
                craft_methods=self.craft_methods,
                mission_methods=self.mission_methods,
                fsw_funcs=self.fsw_funcs,
                fsw_mod_funcs=self.fsw_mod_funcs,
                fleet_class_methods=self.fleet_class_methods,
                krpc_enums=self.krpc_enums,
                rel_path=Path("missions/demo_probe/probe.py"),
            )
            self.assertEqual(errs_arch_folder, [])
            self.assertEqual(warns_arch_folder, [])

        # Archived legacy mission is exempt.
        errs_legacy, warns_legacy = self._lint_mission_source(
            bad_src, rel_path=Path("missions/archive/legacy_probe.py")
        )
        self.assertEqual(errs_legacy, [])
        self.assertEqual(warns_legacy, [])

        # `# lint: ignore private-helper` suppresses the warning for genuine callbacks (inline & multiline).
        ok_ignored_src = (
            '"""Mission with explicitly ignored pure callback."""\n'
            "from fsw import Mission\n\n"
            "def _on_below_alt(craft):  # lint: ignore private-helper\n"
            "    craft.do_science()\n\n"
            "def _on_pe(\n"
            "    craft,\n"
            "):  # lint: ignore private-helper\n"
            "    craft.do_science()\n\n"
            'with Mission("Test") as mission:\n'
            "    craft = mission.craft()\n"
            "    _on_below_alt(craft)\n"
            "    _on_pe(craft)\n"
        )
        errs_ign, warns_ign = self._lint_mission_source(ok_ignored_src)
        self.assertEqual(errs_ign, [])
        self.assertEqual(warns_ign, [])

        # Clean mission without private helpers passes with 0 errors and 0 warnings.
        clean_src = (
            '"""Clean phase-first mission."""\n'
            "from fsw import Mission\n\n"
            'with Mission("Test") as mission:\n'
            "    craft = mission.craft()\n"
            '    if mission.step("orbit_check"):\n'
            '        craft.log_status("ok")\n'
        )
        errs_clean, warns_clean = self._lint_mission_source(clean_src)
        self.assertEqual(errs_clean, [])
        self.assertEqual(warns_clean, [])

    def test_step_jargon_acronym_rule(self) -> None:
        bad_src = (
            '"""Jargon step names."""\n'
            "from fsw import Mission\n\n"
            'with Mission("Test") as mission:\n'
            '    if mission.step("tmi_burn"):\n'
            "        pass\n"
            '    if mission.step("s2_sep"):\n'
            "        pass\n"
            '    if mission.step("fith-liftoff"):\n'
            "        pass\n"
            '    if mission.step("lko_circ"):\n'
            "        pass\n"
        )
        errs_bad, _ = self._lint_mission_source(bad_src)
        for tok in ("'tmi'", "'s2'", "'fith'", "'lko'"):
            self.assertTrue(any(tok in e and "jargon/acronym" in e for e in errs_bad), (tok, errs_bad))

        ok_src = (
            '"""Plain English step names."""\n'
            "from fsw import Mission\n\n"
            'with Mission("Test") as mission:\n'
            '    if mission.step("kerbin_launch"):\n'
            "        pass\n"
            '    if mission.step("mun_transfer"):\n'
            "        pass\n"
            '    if mission.step("tmi_burn"):  # lint: ignore step-jargon\n'
            "        pass\n"
        )
        errs_ok, _ = self._lint_mission_source(ok_src)
        self.assertEqual(errs_ok, [])

    def test_hardcoded_fleet_part_literal_rule(self) -> None:
        bad_src = (
            '"""Docstring mentioning command-25-1 is ignored."""\n'
            'POD = "command-25-1"\n'
            'ENG = "cryoengine-vesuvius-1"\n'
        )
        errs_bad, _ = self._lint_mission_source(bad_src)
        self.assertTrue(any("hardcoded fleet part 'command-25-1'" in e for e in errs_bad), errs_bad)
        self.assertTrue(any("hardcoded fleet part 'cryoengine-vesuvius-1'" in e for e in errs_bad), errs_bad)

        ok_src = (
            '"""command-25-1"""\n'
            'def helper():\n'
            '    """cryoengine-vesuvius-1"""\n'
            '    pod = "command-25-1"  # lint: ignore fleet-part\n'
            "    return pod\n"
        )
        errs_ok, _ = self._lint_mission_source(ok_src)
        self.assertEqual(errs_ok, [])

    def test_magic_reentry_override_rule(self) -> None:
        bad_src = (
            '"""Raw reentry overrides."""\n'
            "from fsw import Mission\n\n"
            'with Mission("Test") as mission:\n'
            "    craft = mission.craft()\n"
            '    craft.require(craft.deorbit_to_ksc(pe_km=24.0, target_lon=-66.0, sm_sep_bias_deg=2.0), "deorb")\n'
            '    craft.require(craft.deorbit_to_ksc(descent_angles=(35.0, 25.0, 15.0, 5.0)), "sp")\n'
        )
        errs_bad, _ = self._lint_mission_source(bad_src)
        for arg in ("pe_km", "target_lon", "sm_sep_bias_deg", "descent_angles"):
            self.assertTrue(any(f"raw reentry override '{arg}'" in e for e in errs_bad), (arg, errs_bad))

        ok_src = (
            '"""Allowed reentry calls."""\n'
            "from fsw import Mission\n\n"
            'with Mission("Test") as mission:\n'
            "    craft = mission.craft()\n"
            '    craft.require(craft.deorbit_to_ksc(), "deorb")\n'
            '    craft.require(craft.reenter_and_land(), "reent")\n'
            '    craft.require(craft.deorbit_to_ksc(pe_km=24.0), "override")  # lint: ignore reentry-override\n'
        )
        errs_ok, _ = self._lint_mission_source(ok_src)
        self.assertEqual(errs_ok, [])

    def test_mission_contract_static_craft_validation(self) -> None:
        cat = _synthetic_catalog()

        def _run_contract(craft_src: str, contract_extra: str = "", comment: str = "") -> list[str]:
            with tempfile.TemporaryDirectory() as tmp:
                cpath = Path(tmp) / "VAB" / "Kronos Athena.craft"
                cpath.parent.mkdir(parents=True)
                cpath.write_text(craft_src, encoding="utf-8")
                mission_src = (
                    '"""Contract validation fixture."""\n'
                    "from fsw import Mission\n"
                    "from fsw.specs import ATHENA_3_CM, ATHENA_3_SM, KRONOS_1_S1, KRONOS_1_S2, MissionContract\n\n"
                    'CONTRACT = MissionContract(\n'
                    '    craft="VAB/Kronos Athena",\n'
                    '    stages=(KRONOS_1_S1, KRONOS_1_S2, ATHENA_3_SM, ATHENA_3_CM),\n'
                    f'    crew=(0, 4){contract_extra},\n'
                    f'){comment}\n'
                    'with Mission("Test", contract=CONTRACT) as mission:\n'
                    "    _ = mission\n"
                )
                errs, _ = self._lint_mission_source(
                    mission_src,
                    craft_catalog=cat,
                    craft_resolver=lambda _ref, _p=cpath: _p,
                )
                return errs

        # 1. Clean nominal Kronos 1 + Athena 3 craft passes with 0 errors.
        self.assertEqual(_run_contract(_build_kronos_athena_craft()), [])

        # 2. Overweight payload (> 57.0 t max_payload_t on Kronos 1 S1).
        errs_heavy = _run_contract(_build_kronos_athena_craft(payload_extra_lf=10000.0))
        self.assertTrue(any("max_payload_t" in e for e in errs_heavy), errs_heavy)

        # 3. High S1 Vac dV (> 3,250 m/s) passes cleanly (ascent.py drops unspent S1 suborbitally).
        orbital_s1_craft = _build_kronos_athena_craft(include_srb=True, s1_lf=18000.0, s1_ox=22000.0)
        self.assertEqual(_run_contract(orbital_s1_craft), [])

        # 4. Under-dV LV (< 3,650 m/s).
        errs_lowdv = _run_contract(_build_kronos_athena_craft(s1_lf=4000.0, s1_ox=4889.0, s2_lch4=5000.0, s2_ox=1667.0))
        self.assertTrue(any("LV total Vac dV" in e for e in errs_lowdv), errs_lowdv)

        # 5. Missing stage part.
        errs_missing = _run_contract(_build_kronos_athena_craft(include_vulture=False))
        self.assertTrue(any("cryoengine-vulture-1" in e for e in errs_missing), errs_missing)

        # 6. Docking crossfeed ON caught; ignore comment waives it.
        errs_cf = _run_contract(_build_kronos_athena_craft(crossfeed_on=True))
        self.assertTrue(any("crossfeed ENABLED" in e for e in errs_cf), errs_cf)
        self.assertEqual(_run_contract(_build_kronos_athena_craft(crossfeed_on=True), comment="  # lint: ignore docking-crossfeed"), [])

        # 7. Hardware-capability bijection: missing RCS, heat shield, LES, and 2nd ScienceBox.
        errs_rcs = _run_contract(_build_kronos_athena_craft(include_rcs=False))
        self.assertTrue(any("no RCS thrusters" in e for e in errs_rcs), errs_rcs)

        errs_hs = _run_contract(_build_kronos_athena_craft(include_heatshield=False))
        self.assertTrue(any("no heat shield" in e for e in errs_hs), errs_hs)

        errs_les = _run_contract(_build_kronos_athena_craft(include_les=False))
        self.assertTrue(any("no LaunchEscapeSystem" in e for e in errs_les), errs_les)

        errs_sbox = _run_contract(_build_kronos_athena_craft(science_boxes=1))
        self.assertTrue(any("ScienceBox" in e for e in errs_sbox), errs_sbox)

    def test_bare_multi_stage_bundle_rule(self) -> None:
        bad_src = (
            '"""Bare bundle names."""\n'
            "from fsw import Mission, phases, specs\n"
            "from fsw.specs import ARES_3, ATLAS_2, ATLAS_2_S2, MissionContract\n\n"
            'CONTRACT = MissionContract(craft="VAB/Missing", stages=(*ATLAS_2, *ARES_3))\n'
            'with Mission("Test", contract=CONTRACT) as mission:\n'
            "    craft = mission.craft()\n"
            '    phases.liftoff(craft, "Kerbin", stages=ATLAS_2, payload=specs.ATHENA_3, deploy=ATLAS_2_S2)\n'
        )
        errs_bad, _ = self._lint_mission_source(bad_src)
        self.assertTrue(any("bare multi-stage bundle 'ATLAS_2' in MissionContract()" in e for e in errs_bad), errs_bad)
        self.assertTrue(any("bare multi-stage bundle 'ARES_3' in MissionContract()" in e for e in errs_bad), errs_bad)
        self.assertTrue(any("bare multi-stage bundle 'ATLAS_2' in phases.liftoff()" in e for e in errs_bad), errs_bad)
        self.assertTrue(any("bare multi-stage bundle 'ATHENA_3' in phases.liftoff()" in e for e in errs_bad), errs_bad)

        ok_src = (
            '"""Explicit stages pass."""\n'
            "from fsw import Mission, phases\n"
            "from fsw.specs import ARES_3_ASCENT, ARES_3_CAPSULE, ARES_3_DESCENT, ATLAS_2_S1, ATLAS_2_S2\n\n"
            'with Mission("Test") as mission:\n'
            "    craft = mission.craft()\n"
            '    phases.liftoff(\n'
            '        craft,\n'
            '        "Kerbin",\n'
            "        stages=(ATLAS_2_S1, ATLAS_2_S2),\n"
            "        payload=(ARES_3_DESCENT, ARES_3_ASCENT, ARES_3_CAPSULE),\n"
            "        deploy=ATLAS_2_S2,\n"
            "    )\n"
        )
        errs_ok, warns_ok = self._lint_mission_source(ok_src)
        self.assertEqual(errs_ok, [])
        self.assertEqual(warns_ok, [])

    def test_raw_orbital_and_krpc_plumbing_rule(self) -> None:
        cases = [
            ("craft.ctx.sc.target_body = None\n", "raw .ctx.sc access"),
            ("nxt = craft.vessel.orbit.next_orbit\n_ = nxt\n", "raw .next_orbit access"),
            ("time.sleep(0.2)\n", "raw time.sleep() call"),
        ]
        for snippet, expected_substr in cases:
            with self.subTest(snippet=snippet.strip()):
                src = (
                    '"""Raw plumbing."""\n'
                    "import time\n"
                    "from fsw import Mission\n\n"
                    'with Mission("Test") as mission:\n'
                    "    craft = mission.craft()\n"
                    f"    {snippet}"
                )
                errs, _ = self._lint_mission_source(src)
                self.assertTrue(any(expected_substr in e for e in errs), (expected_substr, errs))

        # Also catch `from time import sleep; sleep(...)`
        src_from_sleep = (
            '"""From time import sleep."""\n'
            "from time import sleep\n\n"
            "sleep(1.0)\n"
        )
        errs_sl, _ = self._lint_mission_source(src_from_sleep)
        self.assertTrue(any("raw time.sleep() call" in e for e in errs_sl), errs_sl)

    def test_phasing_orbit_sma_div_25_rule(self) -> None:
        # 1. Pass: 115 km phasing vs 150 km Kerbin target (gap 35.0 km > 30.0 km threshold).
        ok_src = (
            '"""Kerbin phasing pass."""\n'
            "from fsw import Mission, phases\n"
            "from fsw.specs import KRONOS_2_S1, KRONOS_2_S2\n\n"
            "TARGET_ALT_KM = 150.0\n"
            "PHASING_ALT_KM = 115.0\n\n"
            'with Mission("Test") as mission:\n'
            "    craft = mission.craft()\n"
            '    phases.liftoff(craft, "Kerbin", stages=(KRONOS_2_S1, KRONOS_2_S2), alt_km=PHASING_ALT_KM)\n'
            '    phases.rendezvous(craft, "Olympus", actor=KRONOS_2_S2)\n'
        )
        errs_ok, _ = self._lint_mission_source(ok_src)
        self.assertEqual(errs_ok, [])

        # 2. Fail at exact boundary: 120 km vs 150 km on Kerbin (gap 30.0 km <= 30.0 km).
        boundary_src = ok_src.replace("PHASING_ALT_KM = 115.0", "PHASING_ALT_KM = 120.0")
        errs_b, _ = self._lint_mission_source(boundary_src)
        self.assertTrue(
            any("30.0 km <= MechJeb SMA/25" in e and "30.0 km" in e for e in errs_b),
            errs_b,
        )

        # 3. Fail when TARGET_ALT_KM or PHASING_ALT_KM is missing (also covers *.to_orbit + *.rendezvous).
        missing_target = (
            '"""Missing TARGET_ALT_KM."""\n'
            "from fsw import Helios2, Mission\n\n"
            "PHASING_ALT_KM = 100.0\n\n"
            'with Mission("Test") as mission:\n'
            "    craft = mission.craft()\n"
            "    helios = Helios2(craft)\n"
            '    craft.require(helios.to_orbit(alt_km=PHASING_ALT_KM), "ascent")\n'
            '    craft.require(helios.rendezvous("Olympus"), "rdv")\n'
        )
        errs_mt, _ = self._lint_mission_source(missing_target)
        self.assertTrue(any("TARGET_ALT_KM" in e and "missing" in e for e in errs_mt), errs_mt)

        missing_phasing = (
            '"""Missing PHASING_ALT_KM."""\n'
            "from fsw import Mission\n"
            "from fsw.rendezvous import rendezvous_with_target\n\n"
            "TARGET_ALT_KM = 150.0\n\n"
            'with Mission("Test") as mission:\n'
            "    craft = mission.craft()\n"
            '    craft.require(craft.launch_to_orbit(alt_km=100.0), "ascent")\n'
            '    craft.require(rendezvous_with_target(None, None), "rdv")\n'
        )
        errs_mp, _ = self._lint_mission_source(missing_phasing)
        self.assertTrue(any("PHASING_ALT_KM" in e and "missing" in e for e in errs_mp), errs_mp)

        # 4. Non-Kerbin body scaling from CONTRACT.body (Mun: R = 200 km, target 50 km -> threshold = 10.0 km).
        mun_tmpl = (
            '"""Mun phasing scaling."""\n'
            "from fsw import Mission, phases\n"
            "from fsw.specs import MissionContract, PHOEBE_3_ASCENT\n\n"
            'CONTRACT = MissionContract(craft="VAB/MunLander", stages=(), body="Mun")\n'
            "TARGET_ALT_KM = 50.0\n"
            "PHASING_ALT_KM = {phasing}\n\n"
            'with Mission("Test", contract=CONTRACT) as mission:\n'
            "    craft = mission.craft()\n"
            '    craft.require(craft.launch_to_orbit(alt_km=PHASING_ALT_KM), "ascent")\n'
            '    phases.rendezvous(craft, "Mun Station", actor=PHOEBE_3_ASCENT)\n'
        )
        errs_mun_fail, _ = self._lint_mission_source(
            mun_tmpl.format(phasing="40.0"),
            craft_resolver=lambda _: None,
        )
        self.assertTrue(
            any("10.0 km <= MechJeb SMA/25" in e and "Mun" in e for e in errs_mun_fail),
            errs_mun_fail,
        )
        errs_mun_ok, _ = self._lint_mission_source(
            mun_tmpl.format(phasing="35.0"),
            craft_resolver=lambda _: None,
        )
        self.assertEqual(errs_mun_ok, [])

        # 5. Opt-out via `# lint: ignore phasing-orbit` suppresses both margin & missing-const errors.
        optout_margin = boundary_src.replace(
            "PHASING_ALT_KM = 120.0",
            "PHASING_ALT_KM = 120.0  # lint: ignore phasing-orbit",
        )
        errs_opt1, _ = self._lint_mission_source(optout_margin)
        self.assertEqual(errs_opt1, [])

        optout_missing = (
            missing_target.replace(
                'craft.require(helios.rendezvous("Olympus"), "rdv")',
                'craft.require(helios.rendezvous("Olympus"), "rdv")  # lint: ignore phases-bypass',
            )
            + "# lint: ignore phasing-orbit\n"
        )
        errs_opt2, _ = self._lint_mission_source(optout_missing)
        self.assertEqual(errs_opt2, [])

        # 6. Launch-only and rendezvous-only missions do not trigger the rule.
        launch_only = (
            '"""Launch only."""\n'
            "from fsw import Mission\n\n"
            'with Mission("Test") as mission:\n'
            "    craft = mission.craft()\n"
            '    craft.require(craft.ssto_to_orbit(alt_km=100.0), "ascent")\n'
        )
        self.assertEqual(self._lint_mission_source(launch_only)[0], [])

        rdv_only = (
            '"""Rendezvous only."""\n'
            "from fsw import Mission, phases\n"
            "from fsw.specs import KRONOS_2_S2\n\n"
            'with Mission("Test") as mission:\n'
            "    craft = mission.craft()\n"
            '    phases.rendezvous(craft, "Olympus", actor=KRONOS_2_S2)\n'
        )
        self.assertEqual(self._lint_mission_source(rdv_only)[0], [])

        # 7. Close unused PHASING_ALT_KM loophole: mismatched or omitted alt_km fails; equal literal passes.
        mismatch_alt = ok_src.replace("alt_km=PHASING_ALT_KM", "alt_km=120.0")
        errs_mm, _ = self._lint_mission_source(mismatch_alt)
        self.assertTrue(
            any("alt_km=120" in e and "PHASING_ALT_KM=115" in e for e in errs_mm),
            errs_mm,
        )

        omitted_alt = ok_src.replace(", alt_km=PHASING_ALT_KM", "")
        errs_om, _ = self._lint_mission_source(omitted_alt)
        self.assertTrue(any("omits alt_km" in e for e in errs_om), errs_om)

        equal_literal_alt = ok_src.replace("alt_km=PHASING_ALT_KM", "alt_km=115.0")
        self.assertEqual(self._lint_mission_source(equal_literal_alt)[0], [])

        # 8. Craft.liftoff_to_orbit triggers the phasing-orbit rule (both kwarg and positional alt_km).
        liftoff_to_orbit_src = (
            '"""Airless liftoff_to_orbit phasing check."""\n'
            "from fsw import Mission, phases\n"
            "from fsw.specs import MissionContract, PHOEBE_3_ASCENT\n\n"
            'CONTRACT = MissionContract(craft="VAB/Lander", stages=(), body="Mun")\n'
            "TARGET_ALT_KM = 50.0\n"
            "PHASING_ALT_KM = {phasing}\n\n"
            'with Mission("Test", contract=CONTRACT) as mission:\n'
            "    craft = mission.craft()\n"
            '    craft.require(craft.liftoff_to_orbit(PHASING_ALT_KM), "ascent")\n'
            '    phases.rendezvous(craft, "Orbiter", actor=PHOEBE_3_ASCENT)\n'
        )
        errs_lto_fail, _ = self._lint_mission_source(
            liftoff_to_orbit_src.format(phasing="40.0"),
            craft_resolver=lambda _: None,
        )
        self.assertTrue(any("10.0 km <= MechJeb SMA/25" in e for e in errs_lto_fail), errs_lto_fail)
        errs_lto_ok, _ = self._lint_mission_source(
            liftoff_to_orbit_src.format(phasing="35.0"),
            craft_resolver=lambda _: None,
        )
        self.assertEqual(errs_lto_ok, [])

        # 9. phases.liftoff("<Body>") literal takes precedence over CONTRACT.body (positional and kwarg).
        liftoff_body_override = (
            '"""phases.liftoff body overrides CONTRACT.body."""\n'
            "from fsw import Mission, phases\n"
            "from fsw.specs import MissionContract, PHOEBE_3_ASCENT\n\n"
            'CONTRACT = MissionContract(craft="VAB/Lander", stages=(), body="Kerbin")\n'
            "TARGET_ALT_KM = 50.0\n"
            "PHASING_ALT_KM = {phasing}\n\n"
            'with Mission("Test", contract=CONTRACT) as mission:\n'
            "    craft = mission.craft()\n"
            '    phases.liftoff(craft, {body_arg}, stages=(PHOEBE_3_ASCENT,), alt_km=PHASING_ALT_KM)\n'
            '    phases.rendezvous(craft, "Orbiter", actor=PHOEBE_3_ASCENT)\n'
        )
        # Gap 15 km fails on Kerbin (threshold 26 km) but passes on Mun (threshold 10 km).
        for body_arg in ('"Mun"', 'body="Mun"'):
            with self.subTest(body_arg=body_arg):
                errs_ov_ok, _ = self._lint_mission_source(
                    liftoff_body_override.format(phasing="35.0", body_arg=body_arg),
                    craft_resolver=lambda _: None,
                )
                self.assertEqual(errs_ov_ok, [])
                errs_ov_fail, _ = self._lint_mission_source(
                    liftoff_body_override.format(phasing="40.0", body_arg=body_arg),
                    craft_resolver=lambda _: None,
                )
                self.assertTrue(
                    any("10.0 km <= MechJeb SMA/25" in e and "Mun" in e for e in errs_ov_fail),
                    errs_ov_fail,
                )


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


class TestMissionsLayout(unittest.TestCase):
    def _make_layout(self, root: Path) -> dict[str, Path]:
        mdir = root / "missions"
        (mdir / "archive" / "reports").mkdir(parents=True)
        (mdir / "archive" / "logs").mkdir(parents=True)
        (mdir / "ares_3" / "nested").mkdir(parents=True)
        (mdir / "ares_3" / "logs").mkdir(parents=True)
        (mdir / "ares_3" / "screenshots").mkdir(parents=True)
        (mdir / "logs").mkdir(parents=True)
        (mdir / "screenshots").mkdir(parents=True)
        (mdir / "reports").mkdir(parents=True)
        (root / "docs" / "reports").mkdir(parents=True)

        paths = {
            "flat": mdir / "alpha.py",
            "flat_private": mdir / "_helper.py",
            "folder_orbiter": mdir / "ares_3" / "orbiter.py",
            "folder_lander": mdir / "ares_3" / "lander.py",
            "folder_init": mdir / "ares_3" / "__init__.py",
            "folder_deep": mdir / "ares_3" / "nested" / "too_deep.py",
            "folder_log_py": mdir / "ares_3" / "logs" / "stray.py",
            "top_logs_py": mdir / "logs" / "stray.py",
            "top_shots_py": mdir / "screenshots" / "stray.py",
            "top_reports_py": mdir / "reports" / "stray.py",
            "archive_one": mdir / "archive" / "legacy_one.py",
            "archive_two": mdir / "archive" / "legacy_two.py",
            "archive_log_py": mdir / "archive" / "logs" / "stray.py",
            "archive_report": mdir / "archive" / "reports" / "legacy_one.md",
            "legacy_docs_report": root / "docs" / "reports" / "legacy_two.md",
        }
        for key, p in paths.items():
            if key in ("archive_report", "legacy_docs_report"):
                p.write_text("# Legacy Report\n", encoding="utf-8")
            else:
                p.write_text('"""Fixture mission."""\n', encoding="utf-8")
        return paths

    def test_discover_missions_and_report_sentinel_archive_toggle(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            paths = self._make_layout(root)

            entries = missions.discover_missions(root=root)
            self.assertEqual(
                [(e.rel_script, e.archived, e.group, e.report_path) for e in entries],
                [
                    ("alpha.py", False, None, None),
                    ("ares_3/lander.py", False, "ares_3", None),
                    ("ares_3/orbiter.py", False, "ares_3", None),
                    ("archive/legacy_one.py", True, "archive", "missions/archive/reports/legacy_one.md"),
                    ("archive/legacy_two.py", True, "archive", None),
                ],
            )
            self.assertTrue(missions.is_active_mission_path(paths["flat"], root=root))
            self.assertTrue(missions.is_active_mission_path(paths["folder_orbiter"], root=root))
            self.assertTrue(missions.is_active_mission_path(Path("missions/ares_3/orbiter.py"), root=root))
            self.assertFalse(missions.is_active_mission_path(paths["archive_one"], root=root))
            self.assertFalse(missions.is_active_mission_path(paths["flat_private"], root=root))
            self.assertFalse(missions.is_active_mission_path(paths["folder_deep"], root=root))
            self.assertFalse(missions.is_active_mission_path(paths["folder_log_py"], root=root))
            self.assertFalse(missions.is_active_mission_path(paths["top_logs_py"], root=root))
            self.assertFalse(missions.is_active_mission_path(paths["top_shots_py"], root=root))
            self.assertFalse(missions.is_active_mission_path(paths["top_reports_py"], root=root))

            # Writing missions/ares_3/report.md automatically archives the folder.
            report_file = root / "missions" / "ares_3" / "report.md"
            report_file.write_text("# Ares 3 Debrief\n", encoding="utf-8")

            entries_after = missions.discover_missions(root=root)
            self.assertEqual(
                [(e.rel_script, e.archived, e.group, e.report_path) for e in entries_after],
                [
                    ("alpha.py", False, None, None),
                    ("archive/legacy_one.py", True, "archive", "missions/archive/reports/legacy_one.md"),
                    ("archive/legacy_two.py", True, "archive", None),
                    ("ares_3/lander.py", True, "ares_3", "missions/ares_3/report.md"),
                    ("ares_3/orbiter.py", True, "ares_3", "missions/ares_3/report.md"),
                ],
            )
            self.assertFalse(missions.is_active_mission_path(paths["folder_orbiter"], root=root))
            self.assertFalse(missions.is_active_mission_path(Path("missions/ares_3/orbiter.py"), root=root))

            reports = missions.list_mission_reports(root=root)
            self.assertEqual(
                [r.relative_to(root.resolve()).as_posix() for r in reports],
                ["missions/archive/reports/legacy_one.md", "missions/ares_3/report.md"],
            )

    def test_resolve_mission_script_safety_and_symlinks(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            paths = self._make_layout(root)
            mdir = root / "missions"
            report_file = mdir / "ares_3" / "report.md"
            report_file.write_text("# Report\n", encoding="utf-8")

            outside = root / "outside.py"
            outside.write_text('"""Outside."""\n', encoding="utf-8")
            escape_link = mdir / "escape.py"
            escape_link.symlink_to(outside)
            non_py_link = mdir / "sneaky.py"
            non_py_link.symlink_to(report_file)

            # Valid resolutions
            self.assertEqual(
                missions.resolve_mission_script("alpha.py", missions_dir=mdir),
                paths["flat"].resolve(),
            )
            self.assertEqual(
                missions.resolve_mission_script("missions/alpha.py", missions_dir=mdir),
                paths["flat"].resolve(),
            )
            self.assertEqual(
                missions.resolve_mission_script("ares_3/orbiter.py", missions_dir=mdir),
                paths["folder_orbiter"].resolve(),
            )
            self.assertEqual(
                missions.resolve_mission_script("missions/ares_3/orbiter.py", missions_dir=mdir),
                paths["folder_orbiter"].resolve(),
            )
            self.assertEqual(
                missions.resolve_mission_script("archive/legacy_one.py", missions_dir=mdir),
                paths["archive_one"].resolve(),
            )

            # Valid shape but missing file -> FileNotFoundError
            with self.assertRaises(FileNotFoundError):
                missions.resolve_mission_script("missing.py", missions_dir=mdir)
            with self.assertRaises(FileNotFoundError):
                missions.resolve_mission_script("ares_3/missing.py", missions_dir=mdir)

            # Traversal, absolute, >2 segments, non-.py, hidden, symlinks -> ValueError
            bad_refs = [
                "",
                "   ",
                "../outside.py",
                "ares_3/../../outside.py",
                "missions/../outside.py",
                str(paths["flat"]),
                "/etc/passwd.py",
                "ares_3/nested/too_deep.py",
                "missions/ares_3/nested/too_deep.py",
                "ares_3/report.md",
                "alpha.txt",
                "alpha",
                "_helper.py",
                "ares_3/__init__.py",
                "logs/stray.py",
                "screenshots/stray.py",
                "reports/stray.py",
                "ares_3/logs/stray.py",
                "ares_3\\orbiter.py",
                "alpha.py\x00",
                "escape.py",
                "sneaky.py",
            ]
            for bad in bad_refs:
                with self.subTest(bad=bad):
                    with self.assertRaises(ValueError):
                        missions.resolve_mission_script(bad, missions_dir=mdir)

    def test_resolve_mission_report_safety(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self._make_layout(root)
            folder_rep = root / "missions" / "ares_3" / "report.md"
            folder_rep.write_text("# Ares 3\n", encoding="utf-8")

            secret = root / "secret.md"
            secret.write_text("top secret\n", encoding="utf-8")
            (root / "missions" / "archive" / "reports" / "escape.md").symlink_to(secret)

            self.assertEqual(
                missions.resolve_mission_report("missions/ares_3/report.md", root=root),
                folder_rep.resolve(),
            )
            self.assertEqual(
                missions.resolve_mission_report("missions/archive/reports/legacy_one.md", root=root),
                (root / "missions" / "archive" / "reports" / "legacy_one.md").resolve(),
            )
            with self.assertRaises(FileNotFoundError):
                missions.resolve_mission_report("missions/archive/reports/missing.md", root=root)
            with self.assertRaises(FileNotFoundError):
                missions.resolve_mission_report("missions/no_such_slug/report.md", root=root)

            for bad in (
                "",
                "../secret.md",
                "docs/reports/legacy_two.md",
                "docs/reports/../../secret.md",
                "missions/archive/reports/../../secret.md",
                "missions/archive/reports/escape.md",
                "missions/archive/reports/_hidden.md",
                "missions/ares_3/other.md",
                "missions/archive/report.md",
                "missions/logs/report.md",
                "missions/screenshots/report.md",
                "missions/reports/report.md",
                "missions/ares_3/orbiter.py",
                "docs/reference/fleet.md",
                "/etc/passwd",
            ):
                with self.subTest(bad=bad):
                    with self.assertRaises(ValueError):
                        missions.resolve_mission_report(bad, root=root)

    def test_lint_folder_missions_active_vs_archived_sentinel(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            mdir = root / "missions"
            folder = mdir / "ares_3"
            folder.mkdir(parents=True)
            (mdir / "archive").mkdir(parents=True)

            bad_src = '"""Bad mission."""\nprint("not allowed")\n'
            orbiter = folder / "orbiter.py"
            orbiter.write_text(bad_src, encoding="utf-8")
            archived_legacy = mdir / "archive" / "old.py"
            archived_legacy.write_text(bad_src, encoding="utf-8")

            # Active folder mission is collected and linted as a mission
            with patch.object(lint, "ROOT", root):
                collected_active = lint._collect_files()
                self.assertEqual(collected_active, [orbiter.resolve()])
                errs_active, _ = lint.lint_file(orbiter)
            self.assertTrue(any("forbidden print()" in e for e in errs_active), errs_active)

            errs_rel, _ = lint.lint_file(orbiter, rel_path=Path("missions/ares_3/orbiter.py"))
            self.assertTrue(any("forbidden print()" in e for e in errs_rel), errs_rel)

            # Writing report.md skips the folder in _collect_files() and disables mission-only lint rules
            (folder / "report.md").write_text("# Ares 3 Debrief\n", encoding="utf-8")
            with patch.object(lint, "ROOT", root):
                collected_archived = lint._collect_files()
                self.assertEqual(collected_archived, [])
                errs_archived, _ = lint.lint_file(orbiter)
            self.assertEqual(errs_archived, [])

            errs_rel_archived, _ = lint.lint_file(orbiter, rel_path=Path("missions/ares_3/orbiter.py"))
            self.assertEqual(errs_rel_archived, [])

    def test_compaction_alert_matches_flat_and_folder_missions(self) -> None:
        import importlib.util

        hook_path = missions.ROOT / ".agents" / "hooks" / "compaction_alert.py"
        spec = importlib.util.spec_from_file_location("_compaction_alert_test", hook_path)
        assert spec is not None and spec.loader is not None
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)

        self.assertEqual(mod._matched_pipeline_target("missions/example_active.py"), "missions/example_active.py")
        self.assertEqual(
            mod._matched_pipeline_target("missions/example_active_mission/orbiter.py"),
            "missions/example_active_mission/orbiter.py",
        )
        self.assertIsNone(mod._matched_pipeline_target("missions/ares_3/ares_3.py"))
        self.assertIsNone(mod._matched_pipeline_target("missions/archive/athena_3_ft1.py"))
        self.assertIsNone(mod._matched_pipeline_target("missions/_helper.py"))
        self.assertIsNone(mod._matched_pipeline_target("missions/example_active_mission/sub/deep.py"))
        self.assertEqual(mod._matched_pipeline_target("docs/blueprints/test.json"), "docs/blueprints/test.json")

    def test_runner_safe_log_stem_display_and_resolve(self) -> None:
        from unittest.mock import MagicMock
        from mc.server import runner

        self.assertEqual(runner.RunManager._mission_display_name("ares_3.py"), "ares_3")
        self.assertEqual(runner.RunManager._mission_display_name("ares_3/orbiter.py"), "ares_3/orbiter")
        self.assertEqual(runner.RunManager._mission_display_name("archive/athena_3_ft1.py"), "athena_3_ft1")

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            paths = self._make_layout(root)
            mdir = root / "missions"
            rm = runner.RunManager(telemetry=MagicMock())
            with patch.object(runner, "MISSIONS_DIR", mdir):
                self.assertEqual(rm._safe_log_stem(paths["flat"]), "alpha")
                self.assertEqual(rm._safe_log_stem(paths["folder_orbiter"]), "ares_3__orbiter")
                self.assertEqual(rm._safe_log_stem(paths["archive_one"]), "archive__legacy_one")
                self.assertEqual(rm._resolve_mission_path("alpha"), paths["flat"].resolve())
                self.assertEqual(rm._resolve_mission_path("ares_3/orbiter"), paths["folder_orbiter"].resolve())
                self.assertEqual(rm._resolve_mission_path("missions/archive/legacy_one.py"), paths["archive_one"].resolve())
                with self.assertRaises(ValueError):
                    rm._resolve_mission_path("../outside.py")
                with self.assertRaises(ValueError):
                    rm._resolve_mission_path("ares_3/report.md")


class TestRunnerHandoverNextScript(unittest.TestCase):
    def _make_mission_tree(self, root: Path) -> dict[str, Path]:
        mdir = root / "missions"
        folder = mdir / "orion_3_ft1"
        folder.mkdir(parents=True)
        paths = {
            "flat": mdir / "alpha.py",
            "parent": folder / "orion_3_ft1.py",
            "child": folder / "orion_3_ft1_phoebe.py",
            "hidden": mdir / "_helper.py",
            "report": folder / "report.md",
            "outside": root / "outside.py",
        }
        for key, p in paths.items():
            if key == "report":
                p.write_text("# Report\n", encoding="utf-8")
            else:
                p.write_text('"""Fixture."""\n', encoding="utf-8")
        return paths

    def _make_managed_run(self, rm, script_path: Path, mdir: Path):
        from mc.server import models, runner

        rel_under = script_path.resolve().relative_to(mdir.resolve()).as_posix()
        info = models.RunInfo(
            run_id="r1",
            script=rm._mission_display_name(rel_under),
            script_path=f"missions/{rel_under}",
            status="RUNNING",
            pid=12345,
            started_at=1000.0,
            log_path="logs/runs/test.log",
        )
        mr = runner._ManagedRun(
            info=info,
            script_abs_path=script_path.resolve(),
            base_no_warp=False,
            base_verbose=False,
            base_dry_run=False,
        )
        rm._runs["r1"] = mr
        rm._run_order.append("r1")
        return mr

    def test_extract_next_script(self) -> None:
        from mc.server import runner

        self.assertEqual(
            runner._extract_next_script("NEXT SCRIPT: orion_3_ft1_phoebe.py"),
            "orion_3_ft1_phoebe.py",
        )
        self.assertEqual(
            runner._extract_next_script("[PROMPT] NEXT SCRIPT: orion_3_ft1_phoebe.py"),
            "orion_3_ft1_phoebe.py",
        )
        self.assertEqual(
            runner._extract_next_script("05:43:12 PROMPT mission   NEXT SCRIPT: orion_3_ft1/orion_3_ft1_phoebe.py"),
            "orion_3_ft1/orion_3_ft1_phoebe.py",
        )
        self.assertEqual(
            runner._extract_next_script(
                "2026-12-22 05:43:12 PROMPT [oops.mission] NEXT SCRIPT: missions/ares_3/lander.py  "
            ),
            "missions/ares_3/lander.py",
        )
        self.assertEqual(
            runner._extract_next_script("\x1b[94m[PROMPT] NEXT SCRIPT: child.py\x1b[0m"),
            "child.py",
        )
        for non_match in (
            "",
            "NEXT SCRIPT:",
            "NEXT SCRIPT:    ",
            "05:43:12 INFO mission   Waiting for burn",
            "05:43:12 PROMPT mission   PLAYER ACTION REQUIRED: Undock lander.",
            "FOONEXT SCRIPT: child.py",
            "next script: child.py",
        ):
            with self.subTest(line=non_match):
                self.assertIsNone(runner._extract_next_script(non_match))

    def test_resolve_handover_script_sibling_explicit_and_rejection(self) -> None:
        from unittest.mock import MagicMock
        from mc.server import runner

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            paths = self._make_mission_tree(root)
            mdir = root / "missions"
            rm = runner.RunManager(telemetry=MagicMock())
            mr = self._make_managed_run(rm, paths["parent"], mdir)

            with patch.object(runner, "MISSIONS_DIR", mdir):
                # Sibling filename & bare stem inside missions/orion_3_ft1/
                self.assertEqual(
                    rm._resolve_handover_script(mr, "orion_3_ft1_phoebe.py"),
                    "missions/orion_3_ft1/orion_3_ft1_phoebe.py",
                )
                self.assertEqual(
                    rm._resolve_handover_script(mr, "  orion_3_ft1_phoebe  "),
                    "missions/orion_3_ft1/orion_3_ft1_phoebe.py",
                )
                # Explicit relative paths & flat mission
                self.assertEqual(
                    rm._resolve_handover_script(mr, "orion_3_ft1/orion_3_ft1_phoebe.py"),
                    "missions/orion_3_ft1/orion_3_ft1_phoebe.py",
                )
                self.assertEqual(
                    rm._resolve_handover_script(mr, "missions/orion_3_ft1/orion_3_ft1_phoebe.py"),
                    "missions/orion_3_ft1/orion_3_ft1_phoebe.py",
                )
                self.assertEqual(
                    rm._resolve_handover_script(mr, "alpha.py"),
                    "missions/alpha.py",
                )
                # Rejections: empty, missing, traversal, absolute, non-.py, hidden, backslash
                for bad in (
                    "",
                    "   ",
                    "missing.py",
                    "../outside.py",
                    "orion_3_ft1/../../outside.py",
                    "/etc/passwd.py",
                    "orion_3_ft1/report.md",
                    "_helper.py",
                    "orion_3_ft1\\orion_3_ft1_phoebe.py",
                ):
                    with self.subTest(bad=bad):
                        self.assertIsNone(rm._resolve_handover_script(mr, bad))

    def test_handover_logfile_companion_backfill_and_invalid_ref(self) -> None:
        from unittest.mock import MagicMock
        from mc.server import runner

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            paths = self._make_mission_tree(root)
            mdir = root / "missions"

            with patch.object(runner, "MISSIONS_DIR", mdir):
                # 1. Normal logfile sequence: NEXT SCRIPT -> PLAYER ACTION REQUIRED
                rm = runner.RunManager(telemetry=MagicMock())
                mr = self._make_managed_run(rm, paths["parent"], mdir)
                _, ch1 = rm._append_log_locked(
                    mr, level="PROMPT", source="mission", message="NEXT SCRIPT: orion_3_ft1_phoebe.py"
                )
                self.assertFalse(ch1)
                self.assertEqual(
                    mr.pending_handover_next_script, "missions/orion_3_ft1/orion_3_ft1_phoebe.py"
                )
                _, ch2 = rm._append_log_locked(
                    mr, level="PROMPT", source="mission", message="PLAYER ACTION REQUIRED: Undock Phoebe 3."
                )
                self.assertTrue(ch2)
                self.assertEqual(mr.info.status, "HANDOVER")
                self.assertEqual(mr.info.handover_prompt, "Undock Phoebe 3.")
                self.assertEqual(
                    mr.info.handover_next_script, "missions/orion_3_ft1/orion_3_ft1_phoebe.py"
                )
                self.assertIsNone(mr.pending_handover_next_script)

                # 2. Companion stream backfill when stdout entered HANDOVER before logfile delivered NEXT SCRIPT
                rm2 = runner.RunManager(telemetry=MagicMock())
                mr2 = self._make_managed_run(rm2, paths["parent"], mdir)
                self.assertTrue(rm2._enter_handover_locked(mr2, "Undock Phoebe 3.", source="stdout"))
                self.assertEqual(mr2.info.status, "HANDOVER")
                self.assertIsNone(mr2.info.handover_next_script)
                _, ch_backfill = rm2._append_log_locked(
                    mr2, level="PROMPT", source="mission", message="NEXT SCRIPT: orion_3_ft1_phoebe.py"
                )
                self.assertTrue(ch_backfill)
                self.assertEqual(
                    mr2.info.handover_next_script, "missions/orion_3_ft1/orion_3_ft1_phoebe.py"
                )
                # Subsequent companion echo of PLAYER ACTION REQUIRED does not re-emit
                _, ch_dup = rm2._append_log_locked(
                    mr2, level="PROMPT", source="mission", message="PLAYER ACTION REQUIRED: Undock Phoebe 3."
                )
                self.assertFalse(ch_dup)

                # 3. Direct _enter_handover_locked backfill if pending_handover_next_script is populated in HANDOVER
                rm3 = runner.RunManager(telemetry=MagicMock())
                mr3 = self._make_managed_run(rm3, paths["parent"], mdir)
                self.assertTrue(rm3._enter_handover_locked(mr3, "Undock Phoebe 3.", source="stdout"))
                mr3.pending_handover_next_script = "missions/orion_3_ft1/orion_3_ft1_phoebe.py"
                self.assertTrue(rm3._enter_handover_locked(mr3, "Undock Phoebe 3.", source="logfile"))
                self.assertEqual(
                    mr3.info.handover_next_script, "missions/orion_3_ft1/orion_3_ft1_phoebe.py"
                )
                self.assertIsNone(mr3.pending_handover_next_script)

                # 4. Traversal / missing script still enters HANDOVER with handover_next_script=None
                for bad_ref in ("../outside.py", "missing_child.py"):
                    with self.subTest(bad_ref=bad_ref):
                        rm_bad = runner.RunManager(telemetry=MagicMock())
                        mr_bad = self._make_managed_run(rm_bad, paths["parent"], mdir)
                        rm_bad._append_log_locked(
                            mr_bad, level="PROMPT", source="mission", message=f"NEXT SCRIPT: {bad_ref}"
                        )
                        _, ch_bad = rm_bad._append_log_locked(
                            mr_bad,
                            level="PROMPT",
                            source="mission",
                            message="PLAYER ACTION REQUIRED: Check state.",
                        )
                        self.assertTrue(ch_bad)
                        self.assertEqual(mr_bad.info.status, "HANDOVER")
                        self.assertEqual(mr_bad.info.handover_prompt, "Check state.")
                        self.assertIsNone(mr_bad.info.handover_next_script)

    def test_handover_clears_on_continue_take_control_abort_and_no_stale_leak(self) -> None:
        from unittest.mock import MagicMock
        from mc.server import runner

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            paths = self._make_mission_tree(root)
            mdir = root / "missions"

            with patch.object(runner, "MISSIONS_DIR", mdir):
                # 1. continue_run clears fields AND deduped companion echo does not leak to next handover
                rm = runner.RunManager(telemetry=MagicMock())
                mr = self._make_managed_run(rm, paths["parent"], mdir)
                fake_proc = MagicMock()
                fake_proc.poll.return_value = None
                mr.proc = fake_proc

                rm._record_next_script_locked(mr, "orion_3_ft1_phoebe.py")
                self.assertTrue(rm._enter_handover_locked(mr, "Undock Phoebe 3.", source="stdout"))
                self.assertEqual(
                    mr.info.handover_next_script, "missions/orion_3_ft1/orion_3_ft1_phoebe.py"
                )

                snap = rm.continue_run("r1")
                self.assertEqual(snap.status, "RUNNING")
                self.assertIsNone(snap.handover_prompt)
                self.assertIsNone(snap.handover_next_script)
                self.assertIsNone(mr.pending_handover_next_script)

                # Delayed logfile echo of the same handover must be deduped & clear pending_handover_next_script
                rm._append_log_locked(
                    mr, level="PROMPT", source="mission", message="NEXT SCRIPT: orion_3_ft1_phoebe.py"
                )
                _, ch_echo = rm._append_log_locked(
                    mr, level="PROMPT", source="mission", message="PLAYER ACTION REQUIRED: Undock Phoebe 3."
                )
                self.assertFalse(ch_echo)
                self.assertIsNone(mr.pending_handover_next_script)

                # Subsequent handover with no NEXT SCRIPT must stay None
                _, ch_next = rm._append_log_locked(
                    mr, level="PROMPT", source="mission", message="PLAYER ACTION REQUIRED: Dock and continue."
                )
                self.assertTrue(ch_next)
                self.assertEqual(mr.info.status, "HANDOVER")
                self.assertIsNone(mr.info.handover_next_script)

                # 2. take_control clears handover_next_script & pending_handover_next_script
                mr.info.handover_next_script = "missions/orion_3_ft1/orion_3_ft1_phoebe.py"
                mr.pending_handover_next_script = "missions/orion_3_ft1/orion_3_ft1_phoebe.py"
                with patch.object(runner.RunManager, "_terminate_proc"):
                    snap_tc = rm.take_control("r1")
                self.assertEqual(snap_tc.status, "MANUAL")
                self.assertIsNone(snap_tc.handover_prompt)
                self.assertIsNone(snap_tc.handover_next_script)
                self.assertIsNone(mr.pending_handover_next_script)

                # 3. abort_run clears handover_next_script & pending_handover_next_script
                telem = MagicMock()
                telem.disarm_vessel_krpc.return_value = (True, "Disarmed.")
                rm_ab = runner.RunManager(telemetry=telem)
                mr_ab = self._make_managed_run(rm_ab, paths["parent"], mdir)
                mr_ab.info.status = "HANDOVER"
                mr_ab.info.handover_prompt = "Undock."
                mr_ab.info.handover_next_script = "missions/orion_3_ft1/orion_3_ft1_phoebe.py"
                mr_ab.pending_handover_next_script = "missions/orion_3_ft1/orion_3_ft1_phoebe.py"
                with patch.object(runner.RunManager, "_terminate_proc"):
                    snap_ab, ok_ab, _ = rm_ab.abort_run("r1")
                self.assertTrue(ok_ab)
                self.assertEqual(snap_ab.status, "ABORTED")
                self.assertIsNone(snap_ab.handover_prompt)
                self.assertIsNone(snap_ab.handover_next_script)
                self.assertIsNone(mr_ab.pending_handover_next_script)

    def test_subprocess_end_to_end_stdout_and_logfile_handover(self) -> None:
        import sys
        import time
        from unittest.mock import MagicMock
        from mc.server import models, runner

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            mdir = root / "missions"
            folder = mdir / "orion_3_ft1"
            folder.mkdir(parents=True)

            # Parent 1: writes both OOPS_LOG_PATH and stdout (matches real FSW wire contract)
            parent_both = folder / "orion_3_ft1.py"
            parent_both.write_text(
                "import os, sys\n"
                "lp = os.environ['OOPS_LOG_PATH']\n"
                "with open(lp, 'a', encoding='utf-8') as fh:\n"
                "    fh.write('2026-12-22 05:00:00 PROMPT [oops.mission] NEXT SCRIPT: orion_3_ft1_phoebe.py\\n')\n"
                "    fh.write('2026-12-22 05:00:00 PROMPT [oops.mission] PLAYER ACTION REQUIRED: Undock Phoebe 3.\\n')\n"
                "print('[PROMPT] NEXT SCRIPT: orion_3_ft1_phoebe.py', flush=True)\n"
                "print('[PROMPT] PLAYER ACTION REQUIRED: Undock Phoebe 3.', flush=True)\n"
                "sys.stdin.readline()\n",
                encoding="utf-8",
            )
            # Parent 2: stdout-only (exercises _watch_subprocess stdout capture)
            parent_stdout = folder / "stdout_only.py"
            parent_stdout.write_text(
                "import sys\n"
                "print('[PROMPT] NEXT SCRIPT: orion_3_ft1_phoebe.py', flush=True)\n"
                "print('[PROMPT] PLAYER ACTION REQUIRED: Launch lander now.', flush=True)\n"
                "sys.stdin.readline()\n",
                encoding="utf-8",
            )
            child = folder / "orion_3_ft1_phoebe.py"
            child.write_text("print('child ok', flush=True)\n", encoding="utf-8")

            rm = runner.RunManager(telemetry=MagicMock())
            with (
                patch.object(runner, "ROOT", root),
                patch.object(runner, "MISSIONS_DIR", mdir),
                patch.object(runner, "PYTHON", sys.executable),
            ):
                try:
                    for ref in ("orion_3_ft1/orion_3_ft1.py", "orion_3_ft1/stdout_only.py"):
                        with self.subTest(ref=ref):
                            started = rm.start_run(models.StartRunRequest(script=ref))
                            self.assertTrue(
                                started.log_path.startswith("missions/orion_3_ft1/logs/"),
                                started.log_path,
                            )
                            deadline = time.monotonic() + 5.0
                            cur = started
                            while time.monotonic() < deadline:
                                cur = rm.get_run(started.run_id)
                                assert cur is not None
                                if cur.status == "HANDOVER" and cur.handover_next_script is not None:
                                    break
                                time.sleep(0.02)
                            self.assertEqual(cur.status, "HANDOVER")
                            self.assertEqual(
                                cur.handover_next_script, "missions/orion_3_ft1/orion_3_ft1_phoebe.py"
                            )
                            # Launching the returned handover_next_script works while parent is in HANDOVER
                            child_run = rm.start_run(
                                models.StartRunRequest(script=cur.handover_next_script)
                            )
                            self.assertEqual(child_run.script_path, cur.handover_next_script)
                            self.assertTrue(
                                child_run.log_path.startswith("missions/orion_3_ft1/logs/"),
                                child_run.log_path,
                            )
                            child_deadline = time.monotonic() + 5.0
                            while time.monotonic() < child_deadline:
                                c_cur = rm.get_run(child_run.run_id)
                                assert c_cur is not None
                                if c_cur.status == "DONE":
                                    break
                                time.sleep(0.02)
                            self.assertEqual(rm.get_run(child_run.run_id).status, "DONE")

                            resumed = rm.continue_run(started.run_id)
                            self.assertEqual(resumed.status, "RUNNING")
                            self.assertIsNone(resumed.handover_next_script)

                            done_deadline = time.monotonic() + 5.0
                            while time.monotonic() < done_deadline:
                                p_cur = rm.get_run(started.run_id)
                                assert p_cur is not None
                                if p_cur.status == "DONE":
                                    break
                                time.sleep(0.02)
                            p_final = rm.get_run(started.run_id)
                            assert p_final is not None
                            self.assertEqual(p_final.status, "DONE")
                            self.assertIsNone(p_final.handover_next_script)
                finally:
                    rm.shutdown()


class TestMissionLocalRouting(unittest.TestCase):
    """Verify mission-local logs, flight JSONL discovery, and screenshot path resolution."""

    def test_resolve_mission_dir_env_and_cli(self) -> None:
        import os
        import sys
        from fsw import log as fsw_log

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            mdir = root / "missions"
            (mdir / "ares_5").mkdir(parents=True)
            (mdir / "archive").mkdir(parents=True)

            # Explicit script path resolution
            self.assertEqual(
                fsw_log.resolve_mission_dir(mdir / "ares_5" / "ares_5.py", root=root),
                mdir / "ares_5",
            )
            self.assertEqual(
                fsw_log.resolve_mission_dir(mdir / "flat_mission.py", root=root),
                mdir / "archive",
            )
            self.assertEqual(
                fsw_log.resolve_mission_dir(mdir / "archive" / "old.py", root=root),
                mdir / "archive",
            )
            self.assertIsNone(
                fsw_log.detect_mission_dir(root / "tools" / "deorbit.py", root=root),
            )
            self.assertEqual(
                fsw_log.resolve_mission_dir(root / "tools" / "deorbit.py", root=root),
                mdir / "archive",
            )

            # OOPS_MISSION_DIR override vs sys.argv[0] CLI fallback
            with patch.dict(os.environ, {fsw_log.MISSION_DIR_ENV: "missions/ares_5"}, clear=False):
                self.assertEqual(fsw_log.resolve_mission_dir(root=root), mdir / "ares_5")

            env_clean = {k: v for k, v in os.environ.items() if k != fsw_log.MISSION_DIR_ENV}
            with (
                patch.dict(os.environ, env_clean, clear=True),
                patch.object(sys, "argv", [str(mdir / "ares_5" / "rover.py")]),
            ):
                self.assertEqual(fsw_log.resolve_mission_dir(root=root), mdir / "ares_5")

    def test_setup_logging_routes_mission_logs_and_updates_latest_symlink(self) -> None:
        import os
        from fsw import log as fsw_log

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            logs_dir = root / "logs"
            mdir = root / "missions" / "ares_5"
            mdir.mkdir(parents=True)

            env_clean = {
                k: v
                for k, v in os.environ.items()
                if k not in ("OOPS_LOG_PATH", "OOPS_UPDATE_LATEST", fsw_log.MISSION_DIR_ENV)
            }
            env_clean[fsw_log.MISSION_DIR_ENV] = str(mdir)

            with (
                patch.object(fsw_log, "ROOT_DIR", root),
                patch.object(fsw_log, "LOGS_DIR", logs_dir),
                patch.dict(os.environ, env_clean, clear=True),
            ):
                try:
                    _logger, log_path = fsw_log.setup_logging("Ares 5")
                    self.assertEqual(log_path.parent, mdir / "logs")
                    self.assertTrue(log_path.is_file())
                    latest = logs_dir / "latest.log"
                    self.assertTrue(latest.is_symlink())
                    self.assertEqual(latest.resolve(), log_path.resolve())
                finally:
                    fsw_log.teardown_logging()

                # OOPS_LOG_PATH override still updates logs/latest.log
                custom = root / "missions" / "archive" / "logs" / "custom_run.log"
                with patch.dict(os.environ, {**env_clean, "OOPS_LOG_PATH": str(custom)}, clear=True):
                    try:
                        _logger2, log_path2 = fsw_log.setup_logging("Custom")
                        self.assertEqual(log_path2, custom)
                        self.assertTrue(custom.is_file())
                        self.assertEqual((logs_dir / "latest.log").resolve(), custom.resolve())
                    finally:
                        fsw_log.teardown_logging()

    def test_recorder_and_photo_dir_precedence(self) -> None:
        import os
        import sys
        from fsw import log as fsw_log, photo as fsw_photo, recorder as fsw_recorder

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            mdir = root / "missions" / "ares_5"
            mdir.mkdir(parents=True)
            base_env = {
                k: v
                for k, v in os.environ.items()
                if k not in (fsw_log.MISSION_DIR_ENV, fsw_recorder.FLIGHT_DIR_ENV, fsw_photo.SCREENSHOT_DIR_ENV)
            }

            with (
                patch.object(fsw_log, "ROOT_DIR", root),
                patch.object(fsw_recorder, "ROOT_DIR", root),
                patch.object(fsw_photo, "ROOT_DIR", root),
                patch.object(fsw_photo, "SCRATCH_PHOTOS_DIR", root / "scratch" / "photos"),
                patch.object(sys, "argv", ["unittest"]),
            ):
                # 1. No env, non-mission argv -> recorder falls back to missions/archive/logs, photo to scratch/photos
                with patch.dict(os.environ, base_env, clear=True):
                    self.assertEqual(fsw_recorder.resolve_flight_dir(), root / "missions" / "archive" / "logs")
                    self.assertEqual(fsw_photo.resolve_screenshot_dir(), root / "scratch" / "photos")

                # 2. OOPS_MISSION_DIR -> <mission_dir>/logs and <mission_dir>/screenshots
                with patch.dict(os.environ, {**base_env, fsw_log.MISSION_DIR_ENV: str(mdir)}, clear=True):
                    self.assertEqual(fsw_recorder.resolve_flight_dir(), mdir / "logs")
                    self.assertEqual(fsw_photo.resolve_screenshot_dir(), mdir / "screenshots")

                # 3. OOPS_FLIGHT_DIR and OOPS_SCREENSHOT_DIR take highest precedence
                custom_fl = root / "custom_flights"
                custom_sh = root / "custom_shots"
                with patch.dict(
                    os.environ,
                    {
                        **base_env,
                        fsw_log.MISSION_DIR_ENV: str(mdir),
                        fsw_recorder.FLIGHT_DIR_ENV: str(custom_fl),
                        fsw_photo.SCREENSHOT_DIR_ENV: str(custom_sh),
                    },
                    clear=True,
                ):
                    self.assertEqual(fsw_recorder.resolve_flight_dir(), custom_fl)
                    self.assertEqual(fsw_photo.resolve_screenshot_dir(), custom_sh)

    def test_flight_store_discovers_mission_local_and_legacy_fallback(self) -> None:
        from mc.server.flights import FlightStore
        from tools import studio_server

        def _write_min_jsonl(path: Path, mission: str) -> None:
            path.parent.mkdir(parents=True, exist_ok=True)
            lines = [
                json.dumps({"type": "meta", "schema": 2, "mission": mission, "vessel": mission, "kind": "mission", "body": "Kerbin", "ut_start": 100.0}),
                json.dumps({"type": "sample", "t": 0.0, "ut": 100.0, "phase": "ascent", "body": "Kerbin", "sit": "flying", "lat": 0.0, "lon": -74.5, "alt": 100.0, "spd": 50.0}),
            ]
            path.write_text("\n".join(lines) + "\n", encoding="utf-8")

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            mdir = root / "missions"
            legacy = root / "logs" / "flights"

            f_local = mdir / "ares_5" / "logs" / "ares_5_run1.jsonl"
            f_arch = mdir / "archive" / "logs" / "shared_run.jsonl"
            f_legacy_dup = legacy / "shared_run.jsonl"
            f_legacy_only = legacy / "daedalus_2_20261214_091841.jsonl"
            _write_min_jsonl(f_local, "Ares 5")
            _write_min_jsonl(f_arch, "Archive Preferred")
            _write_min_jsonl(f_legacy_dup, "Legacy Duplicate")
            _write_min_jsonl(f_legacy_only, "Daedalus 2")

            files = studio_server.discover_flight_files(missions_dir=mdir, legacy_flights_dir=legacy)
            by_stem = {fp.stem: fp for fp in files}
            self.assertEqual(set(by_stem), {"ares_5_run1", "shared_run", "daedalus_2_20261214_091841"})
            self.assertEqual(by_stem["shared_run"], f_arch)

            store = FlightStore(flights_dir=legacy, missions_dir=mdir)
            listed = {f["id"]: f for f in store.list_flights()}
            self.assertEqual(set(listed), {"ares_5_run1", "shared_run", "daedalus_2_20261214_091841"})
            self.assertEqual(listed["shared_run"]["mission"], "Archive Preferred")
            self.assertIsNotNone(store.get_flight("ares_5_run1"))
            self.assertIsNotNone(store.get_flight("daedalus_2_20261214_091841"))

            # Graceful behavior when legacy logs/flights/ is absent
            store_no_legacy = FlightStore(missions_dir=mdir)
            self.assertEqual(
                {f["id"] for f in store_no_legacy.list_flights()},
                {"ares_5_run1", "shared_run"},
            )


class MuParserB9SwitchTests(unittest.TestCase):
    """Regression tests for B9PartSwitch / ModuleB9DisableTransform mesh visibility."""

    def test_nested_texture_and_material_transforms_ignored(self) -> None:
        from tools import mu_parser

        part_cfg = """
        name = sspx-tube-375-1
        MODULE
        {
            name = ModuleB9PartSwitch
            moduleID = surfaceSwitch
            SUBTYPE
            {
                name = White
                title = White
            }
            SUBTYPE
            {
                name = Metal
                title = Metal
                TEXTURE
                {
                    texture = StationPartsExpansionRedux/Parts/Rigid/station-375/sspx-375-5-alt
                    transform = CrewTubeLarge
                    shaderProperty = _MainTex
                }
                MATERIAL
                {
                    transform = CrewTubeLarge
                    FLOAT
                    {
                        shaderProperty = _Shininess
                        value = 0.08
                    }
                }
            }
        }
        MODULE
        {
            name = ModuleB9PartSwitch
            moduleID = endcapSwitch
            SUBTYPE
            {
                name = BlackHandles
                transform = EndcapBlack
                transform = EndcapHatchRoundWhite
            }
            SUBTYPE
            {
                name = WhiteHandles
                transform = EndcapWhite
                transform = EndcapHatchRoundWhite
            }
        }
        """
        _, b9_switches, b9_disabled, _, _, default_hidden = mu_parser._parse_variant_and_switch_defs(part_cfg)
        self.assertEqual([sw["module_id"] for sw in b9_switches], ["endcapSwitch"])
        self.assertEqual(b9_disabled, [])
        self.assertNotIn("CrewTubeLarge", default_hidden)
        self.assertIn("EndcapWhite", default_hidden)
        self.assertNotIn("EndcapBlack", default_hidden)

    def test_mixed_top_level_and_nested_texture_transform(self) -> None:
        from tools import mu_parser

        part_cfg = """
        name = sspx-airlock-125-1
        MODULE
        {
            name = ModuleB9PartSwitch
            moduleID = surfaceSwitch
            SUBTYPE
            {
                name = White
                transform = CommonHatchOblongWhite
                TEXTURE
                {
                    texture = StationPartsExpansionRedux/Parts/Rigid/station-125/sspx-125-1
                    transform = 125Airlock
                }
            }
            SUBTYPE
            {
                name = Insulated
                defaultSubtypePriority = 10
                transform = CommonHatchOblongWhite
                TEXTURE
                {
                    texture = StationPartsExpansionRedux/Parts/Rigid/station-125/sspx-125-1-insulated
                    transform = 125Airlock
                }
            }
            SUBTYPE
            {
                name = Metal
                transform = CommonHatchOblongMetal
                TEXTURE
                {
                    texture = StationPartsExpansionRedux/Parts/Rigid/station-125/sspx-125-1-alt
                    transform = 125Airlock
                }
            }
        }
        """
        _, b9_switches, _, _, _, default_hidden = mu_parser._parse_variant_and_switch_defs(part_cfg)
        self.assertEqual(len(b9_switches), 1)
        sw = b9_switches[0]
        self.assertEqual(sw["default_subtype"], "Insulated")
        self.assertEqual(sw["all_transforms"], ["CommonHatchOblongMetal", "CommonHatchOblongWhite"])
        self.assertNotIn("125Airlock", default_hidden)
        self.assertIn("CommonHatchOblongMetal", default_hidden)
        self.assertNotIn("CommonHatchOblongWhite", default_hidden)

    def test_b9_disable_transform_and_subtype_override(self) -> None:
        from tools import mu_parser

        part_cfg = """
        name = sspx-adapter-and-cargo-test
        MODULE
        {
            name = ModuleB9DisableTransform
            transform = EndcapInsulated
            transform = EndcapInsulatedBare
            transform = MetallicOreDecal
        }
        MODULE
        {
            name = ModuleB9PartSwitch
            moduleID = cargoSwitch
            SUBTYPE
            {
                name = Ore
                transform = OreDecal
            }
            SUBTYPE
            {
                name = Snacks
                transform = SnacksDecal
            }
            SUBTYPE
            {
                name = MetallicOre
                transform = MetallicOreDecal
            }
        }
        """
        _, b9_switches, b9_disabled, _, _, default_hidden = mu_parser._parse_variant_and_switch_defs(part_cfg)
        self.assertEqual(b9_disabled, ["EndcapInsulated", "EndcapInsulatedBare", "MetallicOreDecal"])
        self.assertIn("EndcapInsulated", default_hidden)
        self.assertIn("EndcapInsulatedBare", default_hidden)
        self.assertIn("MetallicOreDecal", default_hidden)
        self.assertIn("SnacksDecal", default_hidden)
        self.assertNotIn("OreDecal", default_hidden)

        spec = {"module_hints": {"b9_switches": b9_switches, "b9_disabled": b9_disabled}}
        # Default Ore hides disabled transforms and non-active decals
        _, hid_def, vis_def = mu_parser.compute_instance_visibility(spec)
        self.assertIn("EndcapInsulated", hid_def)
        self.assertIn("SnacksDecal", hid_def)
        self.assertIn("OreDecal", vis_def)
        # Unambiguous draft variant_name selects Snacks on B9-only part
        _, hid_snk, vis_snk = mu_parser.compute_instance_visibility(spec, selected_variant="Snacks")
        self.assertIn("SnacksDecal", vis_snk)
        self.assertIn("OreDecal", hid_snk)
        self.assertIn("EndcapInsulated", hid_snk)
        # Explicit MetallicOre subtype re-enables MetallicOreDecal while keeping EndcapInsulated hidden
        _, hid_met, vis_met = mu_parser.compute_instance_visibility(
            spec, b9_subtypes={"cargoSwitch": "MetallicOre"}
        )
        self.assertIn("MetallicOreDecal", vis_met)
        self.assertNotIn("MetallicOreDecal", hid_met)
        self.assertIn("EndcapInsulated", hid_met)

    def test_nested_subtype_module_block_ignored_and_sequential_switches(self) -> None:
        from tools import mu_parser

        part_cfg = """
        name = multi-switch-test
        MODULE
        {
            name = ModuleB9PartSwitch
            moduleID = endcapSwitch
            SUBTYPE
            {
                name = BlackHandles
                transform = EndcapBlack
                transform = Ladders
                MODULE
                {
                    IDENTIFIER
                    {
                        name = ModuleB9DisableTransform
                    }
                    DATA
                    {
                        transform = MustNotBeDisabled
                    }
                }
            }
            SUBTYPE
            {
                name = Black
                transform = EndcapBlackBare
            }
        }
        MODULE
        {
            name = ModuleB9PartSwitch
            moduleID = endcapSwitch2
            SUBTYPE
            {
                name = BlackHandles
                transform = EndcapBlackFlip
                transform = Ladders
            }
            SUBTYPE
            {
                name = Black
                transform = EndcapBlackBareFlip
            }
        }
        """
        _, b9_switches, b9_disabled, _, _, default_hidden = mu_parser._parse_variant_and_switch_defs(part_cfg)
        self.assertEqual(b9_disabled, [])
        self.assertNotIn("MustNotBeDisabled", default_hidden)
        self.assertNotIn("Ladders", default_hidden)
        spec = {"module_hints": {"b9_switches": b9_switches, "b9_disabled": b9_disabled}}
        # Ambiguous selected_variant="Black" (matches both switches) must NOT silently flip both
        _, hid_amb, vis_amb = mu_parser.compute_instance_visibility(spec, selected_variant="Black")
        self.assertIn("EndcapBlack", vis_amb)
        self.assertIn("EndcapBlackFlip", vis_amb)
        self.assertIn("Ladders", vis_amb)
        self.assertNotIn("Ladders", hid_amb)
        # Sequential explicit subtypes: switch 1 hides Ladders, switch 2 re-enables Ladders
        _, hid_seq, vis_seq = mu_parser.compute_instance_visibility(
            spec, b9_subtypes={"endcapSwitch": "Black", "endcapSwitch2": "BlackHandles"}
        )
        self.assertIn("EndcapBlackBare", vis_seq)
        self.assertIn("EndcapBlackFlip", vis_seq)
        self.assertIn("Ladders", vis_seq)
        self.assertNotIn("Ladders", hid_seq)

    def test_live_sspxr_375m_repro_parts_and_bas_assembled_visibility(self) -> None:
        from tools import mu_parser, parts as parts_mod, studio_server

        if not parts_mod.MM_CACHE.is_file():
            self.skipTest("KSP ModuleManager.ConfigCache not available")

        def _visible_submeshes(mesh: dict, hidden: list[str], visible: list[str]) -> dict[str, int]:
            h_low = {s.lower() for s in hidden}
            v_low = {s.lower() for s in visible}
            out: dict[str, int] = {}
            for sm in mesh["submeshes"]:
                toks = {sm["name"].lower()} | {seg.lower() for seg in sm.get("path", "").split("/") if seg}
                if toks & h_low:
                    show = False
                elif sm.get("is_shroud") or sm.get("is_truss"):
                    show = False
                elif toks & v_low:
                    show = True
                else:
                    show = sm.get("default_visible", True) is not False
                if show:
                    out[sm["name"]] = out.get(sm["name"], 0) + len(sm.get("indices", [])) // 3
            return out

        index = mu_parser.PartConfigIndex.load()
        repro_expectations = {
            "sspx-adapter-25-375-1": (
                ("375AdapterTall", "EndcapBlack", "EndcapBlackFlip"),
                ("EndcapInsulated", "EndcapInsulatedBare", "EndcapWhite", "EndcapMetal", "EndcapWhiteFlip"),
            ),
            "sspx-tube-375-1": (
                ("CrewTubeLarge", "375mLadders", "EndcapBlack", "EndcapBlackFlip"),
                ("EndcapWhite", "EndcapMetal", "EndcapBlackBare", "EndcapWhiteFlip"),
            ),
            "sspx-tube-375-2": (
                ("CrewTubeMed", "375mLadders", "EndcapBlack", "EndcapBlackFlip"),
                ("EndcapWhite", "EndcapMetal", "EndcapBlackBare", "EndcapWhiteFlip"),
            ),
            "sspx-greenhouse-375-1": (
                ("375mGreenhouse", "CommonHatchOblong", "GreenhousePlants", "GreenhouseGlass", "EndcapBlack", "EndcapBlackFlip"),
                ("EndcapWhite", "EndcapMetal", "EndcapWhiteFlip"),
            ),
            "sspx-habitation-375-1": (
                ("375HabLong", "CommonHatchOblong", "375mLadders", "EndcapBlack", "EndcapBlackFlip"),
                ("EndcapWhite", "EndcapMetal", "EndcapWhiteFlip"),
            ),
            "sspx-core-375-1": (
                ("375Control", "EndcapBlack", "EndcapBlackFlip"),
                ("EndcapWhite", "EndcapMetal", "EndcapWhiteFlip"),
            ),
        }
        for pname, (req_show, req_hide) in repro_expectations.items():
            with self.subTest(part=pname):
                spec = index.resolve(pname)
                self.assertIsNotNone(spec)
                mesh = mu_parser.build_part_mesh(pname, index)
                self.assertFalse(mesh["fallback"])
                _, hid, vis = mu_parser.compute_instance_visibility(spec)
                shown = _visible_submeshes(mesh, hid, vis)
                for name in req_show:
                    self.assertGreater(shown.get(name, 0), 0, f"{pname}: expected visible '{name}', got {shown}")
                for name in req_hide:
                    self.assertNotIn(name, shown, f"{pname}: expected hidden '{name}', got {shown}")

        # Verify Snacks cargo decals & active draft instance visibility render cleanly
        snack_spec = index.resolve("sspx-cargo-container-25-1")
        self.assertIsNotNone(snack_spec)
        snack_mesh = mu_parser.build_part_mesh("sspx-cargo-container-25-1", index)
        self.assertFalse(snack_mesh["fallback"])
        _, s_hid, s_vis = mu_parser.compute_instance_visibility(snack_spec, selected_variant="Snacks")
        s_shown = _visible_submeshes(snack_mesh, s_hid, s_vis)
        self.assertIn("SnacksDecal", s_shown)
        self.assertNotIn("OreDecal", s_shown)
        self.assertNotIn("DirtDecal", s_shown)

        state = studio_server.StudioState()
        draft = state.get_draft("helios_2")
        self.assertIsNotNone(draft)
        assert draft is not None
        seen_checks: set[tuple[str, str | None]] = set()
        for inst in draft["parts"]:
            key = (inst["part_name"], inst.get("variant_name"))
            if key in seen_checks:
                continue
            seen_checks.add(key)
            mesh = state.get_mesh(inst["part_name"])
            self.assertIsNotNone(mesh)
            assert mesh is not None
            self.assertFalse(mesh["fallback"], f"Fallback mesh in helios_2: {inst['part_name']}")
            shown = _visible_submeshes(mesh, inst.get("hidden_submeshes", []), inst.get("visible_submeshes", []))
            self.assertGreater(sum(shown.values()), 0, f"Zero visible tris in helios_2: {inst['part_name']}")


class MuParserDeployAnimationsTests(unittest.TestCase):
    """Regression tests for radiator, centrifuge, and inflatable habitat deploy animations."""

    def test_classify_radiator_centrifuge_and_habitat_anim_specs(self) -> None:
        from tools import mu_parser

        raw_mm = """
UrlConfig
{
\tparentUrl = Squad/Parts/Thermal/FoldingRadiators/foldingRadLarge.cfg
\tPART
\t{
\t\tname = foldingRadLarge
\t\ttitle = Thermal Control System (large)
\t\tcategory = Thermal
\t\tMODULE
\t\t{
\t\t\tname = ModuleDeployableRadiator
\t\t\tanimationName = RadiatorExtend
\t\t\tpivotName = B_LargeRad_PanelPivot
\t\t}
\t}
}
UrlConfig
{
\tparentUrl = StationPartsExpansionRedux/Parts/Extendable/extendable-375/sspx-expandable-centrifuge-375-2.cfg
\tPART
\t{
\t\tname = sspx-expandable-centrifuge-375-2
\t\ttitle = PXL-F 'Pilgrim' Extensible Centrifuge
\t\tcategory = Utility
\t\tMODULE
\t\t{
\t\t\tname = ModuleDeployableCentrifuge
\t\t\tDeployAnimationName = Retract
\t\t\tDeployed = True
\t\t\tSpinTransformName = SpinCenter
\t\t\tSpinRate = 25
\t\t}
\t}
}
UrlConfig
{
\tparentUrl = StationPartsExpansionRedux/Parts/Extendable/extendable-25/sspx-inflatable-hab-25-1.cfg
\tPART
\t{
\t\tname = sspx-inflatable-hab-25-1
\t\ttitle = PPF-A 'Dirigible' Inflatable Habitation Module
\t\tcategory = Utility
\t\tMODULE
\t\t{
\t\t\tname = ModuleDeployableHabitat
\t\t\tDeployAnimationName = Expand
\t\t\tDeployed = True
\t\t}
\t}
}
"""
        parsed = mu_parser._parse_config_cache_parts(raw_mm)

        rad_anims = parsed["foldingradlarge"]["module_hints"]["anim_specs"]
        self.assertEqual(len(rad_anims), 1)
        self.assertEqual(rad_anims[0]["category"], "thermal")
        self.assertEqual(rad_anims[0]["clip_name"], "RadiatorExtend")
        self.assertFalse(rad_anims[0]["reverse"])
        self.assertEqual(rad_anims[0]["default_t"], 0.0)

        cen_anims = parsed["sspx-expandable-centrifuge-375-2"]["module_hints"]["anim_specs"]
        self.assertEqual(len(cen_anims), 1)
        self.assertEqual(cen_anims[0]["category"], "centrifuge")
        self.assertEqual(cen_anims[0]["clip_name"], "Retract")
        self.assertTrue(cen_anims[0]["reverse"])
        self.assertEqual(cen_anims[0]["default_t"], 0.0)

        hab_anims = parsed["sspx-inflatable-hab-25-1"]["module_hints"]["anim_specs"]
        self.assertEqual(len(hab_anims), 1)
        self.assertEqual(hab_anims[0]["category"], "habitat")
        self.assertEqual(hab_anims[0]["clip_name"], "Expand")
        self.assertTrue(hab_anims[0]["reverse"])
        self.assertEqual(hab_anims[0]["default_t"], 0.0)

    def test_craft_saved_deploy_states_for_radiator_and_centrifuge(self) -> None:
        from tools import mu_parser, studio_server

        index = mu_parser.PartConfigIndex(
            {
                "foldingradlarge": {
                    "name": "foldingRadLarge",
                    "title": "Thermal Control System (large)",
                    "category": "Thermal",
                    "mass": 1.0,
                    "wet_mass": 1.0,
                    "cost": 15500,
                    "scale": 1.0,
                    "rescale_factor": 1.0,
                    "com_offset_rh": [0.0, 0.0, 0.0],
                    "col_offset_rh": [0.0, 0.0, 0.0],
                    "models": [],
                    "nodes": {},
                    "resources": {},
                    "module_hints": {
                        "anim_specs": [
                            {
                                "module": "ModuleDeployableRadiator",
                                "clip_name": "RadiatorExtend",
                                "category": "thermal",
                                "label": "Extend Radiator",
                                "default_t": 0.0,
                                "reverse": False,
                            }
                        ]
                    },
                },
                "sspx-expandable-centrifuge-375-2": {
                    "name": "sspx-expandable-centrifuge-375-2",
                    "title": "PXL-F 'Pilgrim' Extensible Centrifuge",
                    "category": "Utility",
                    "mass": 9.25,
                    "wet_mass": 9.25,
                    "cost": 35000,
                    "scale": 1.0,
                    "rescale_factor": 1.0,
                    "com_offset_rh": [0.0, 0.0, 0.0],
                    "col_offset_rh": [0.0, 0.0, 0.0],
                    "models": [],
                    "nodes": {},
                    "resources": {},
                    "module_hints": {
                        "anim_specs": [
                            {
                                "module": "ModuleDeployableCentrifuge",
                                "clip_name": "Retract",
                                "category": "centrifuge",
                                "label": "Deploy Centrifuge",
                                "default_t": 0.0,
                                "reverse": True,
                            }
                        ]
                    },
                },
            }
        )
        craft_txt = _craft_text(
            "Station Test",
            [
                _part_block(
                    "sspx-expandable-centrifuge-375-2_1001",
                    modules=[("ModuleDeployableCentrifuge", {"Deployed": "True", "Rotating": "False"})],
                ),
                _part_block(
                    "sspx-expandable-centrifuge-375-2_1002",
                    modules=[("ModuleDeployableCentrifuge", {"Deployed": "False", "Rotating": "False"})],
                ),
                _part_block(
                    "foldingRadLarge_1003",
                    modules=[("ModuleDeployableRadiator", {"deployState": "EXTENDED"})],
                ),
                _part_block(
                    "foldingRadLarge_1004",
                    modules=[("ModuleDeployableRadiator", {"deployState": "RETRACTED"})],
                ),
            ],
        )
        with tempfile.TemporaryDirectory() as tmp:
            cp = Path(tmp) / "Station Test.craft"
            cp.write_text(craft_txt, encoding="utf-8")
            doc = studio_server.parse_saved_craft(
                cp,
                editor="VAB",
                index=index,
                catalog={},
            )
        by_uid = {p["uid"]: p for p in doc["parts"]}
        self.assertEqual(by_uid["sspx-expandable-centrifuge-375-2_1001"]["anim_defaults"]["centrifuge"], 1.0)
        self.assertEqual(by_uid["sspx-expandable-centrifuge-375-2_1002"]["anim_defaults"]["centrifuge"], 0.0)
        self.assertEqual(by_uid["foldingRadLarge_1003"]["anim_defaults"]["thermal"], 1.0)
        self.assertEqual(by_uid["foldingRadLarge_1004"]["anim_defaults"]["thermal"], 0.0)

    def test_live_radiator_centrifuge_and_habitat_deploy_poses(self) -> None:
        from tools import mu_parser, parts as parts_mod, studio_server

        if not parts_mod.MM_CACHE.is_file():
            self.skipTest("KSP ModuleManager.ConfigCache not available")

        def _bbox_span(mesh: dict, sample_idx: int) -> tuple[float, float, float]:
            min_x = min_y = min_z = float("inf")
            max_x = max_y = max_z = float("-inf")
            for sm in mesh["submeshes"]:
                if not sm.get("default_visible", True) or sm.get("is_shroud") or sm.get("is_truss"):
                    continue
                pts = sm["positions"]
                samples = sm.get("anim_samples")
                bt = samples[sample_idx] if samples else sm.get("base_transform")
                if bt is not None:
                    mat = mu_parser.mat4_from_trs(
                        (bt[0], bt[1], bt[2]),
                        (bt[3], bt[4], bt[5], bt[6]),
                        (bt[7], bt[8], bt[9]),
                    )
                    for i in range(0, len(pts), 3):
                        vx, vy, vz = pts[i], pts[i + 1], pts[i + 2]
                        x = mat[0][0] * vx + mat[0][1] * vy + mat[0][2] * vz + mat[0][3]
                        y = mat[1][0] * vx + mat[1][1] * vy + mat[1][2] * vz + mat[1][3]
                        z = mat[2][0] * vx + mat[2][1] * vy + mat[2][2] * vz + mat[2][3]
                        min_x, max_x = min(min_x, x), max(max_x, x)
                        min_y, max_y = min(min_y, y), max(max_y, y)
                        min_z, max_z = min(min_z, z), max(max_z, z)
                else:
                    for i in range(0, len(pts), 3):
                        x, y, z = pts[i], pts[i + 1], pts[i + 2]
                        min_x, max_x = min(min_x, x), max(max_x, x)
                        min_y, max_y = min(min_y, y), max(max_y, y)
                        min_z, max_z = min(min_z, z), max(max_z, z)
            return (max_x - min_x, max_y - min_y, max_z - min_z)

        index = mu_parser.PartConfigIndex.load()
        checks = (
            ("foldingRadSmall", "thermal"),
            ("foldingRadMed", "thermal"),
            ("foldingRadLarge", "thermal"),
            ("radiator-universal-2", "thermal"),
            ("sspx-expandable-centrifuge-375-1", "centrifuge"),
            ("sspx-expandable-centrifuge-375-2", "centrifuge"),
            ("sspx-inflatable-centrifuge-25-1", "centrifuge"),
            ("sspx-inflatable-centrifuge-125-1", "centrifuge"),
            ("sspx-inflatable-centrifuge-125-2", "centrifuge"),
            ("sspx-inflatable-hab-25-1", "habitat"),
        )
        for pname, want_cat in checks:
            with self.subTest(part=pname):
                mesh = mu_parser.build_part_mesh(pname, index)
                self.assertFalse(mesh["fallback"])
                anims = [a for a in mesh.get("animations", []) if a["category"] == want_cat]
                self.assertEqual(len(anims), 1, f"{pname}: expected 1 '{want_cat}' anim, got {mesh.get('animations')}")
                self.assertEqual(anims[0]["default_t"], 0.0)
                self.assertGreater(len(anims[0]["submesh_indices"]), 0)
                stow = _bbox_span(mesh, 0)
                deploy = _bbox_span(mesh, -1)
                if want_cat == "thermal":
                    self.assertGreater(max(deploy), max(stow) * 1.35, f"{pname}: {stow} -> {deploy}")
                    max_axis_growth = max(deploy[i] / max(stow[i], 0.1) for i in range(3))
                    self.assertGreater(max_axis_growth, 5.0, f"{pname}: {stow} -> {deploy}")
                else:
                    # Centrifuges & inflatable habitats expand radially in XZ when deployed (u=0 -> u=1)
                    self.assertGreater(max(deploy[0], deploy[2]), max(stow[0], stow[2]) * 1.15, f"{pname}: {stow} -> {deploy}")


class TestScienceLintAndStatusExtensions(unittest.TestCase):
    def _lint_mission(self, mission_src: str, *, craft_src: str, craft_rel: str = "VAB/Kronos Athena.craft") -> list[str]:
        cat = _synthetic_catalog()
        cat.update({
            "oops-mk3-lander": {"mass": 4.0, "category": "Pods"},
            "oops-alr-375": {"mass": 3.0, "category": "Ground"},
            "liquidengine3.v2": {"mass": 0.5, "category": "Engine"},
            "mk4cockpit-1": {"mass": 5.0, "category": "Pods"},
            "mk4drone-1": {"mass": 1.0, "category": "Pods"},
            "mk4nose-docking": {"mass": 1.2, "category": "Coupling"},
            "mk4cargo-2": {"mass": 3.5, "category": "Payload"},
            "nfa-multimodal-25-2": {"mass": 4.0, "category": "Engine"},
            "oops-prs-radial-2": {"mass": 0.2, "category": "Utility"},
        })
        craft_methods, mission_methods, fsw_funcs, fsw_mod_funcs = lint._load_fsw_signatures()
        fleet_class_methods = lint._load_fleet_signatures()
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            cpath = root / craft_rel
            cpath.parent.mkdir(parents=True, exist_ok=True)
            cpath.write_text(craft_src, encoding="utf-8")
            mpath = root / "missions" / "test_sci.py"
            mpath.parent.mkdir(parents=True, exist_ok=True)
            mpath.write_text(mission_src, encoding="utf-8")
            errs, _ = lint.lint_file(
                mpath,
                craft_methods=craft_methods,
                mission_methods=mission_methods,
                fsw_funcs=fsw_funcs,
                fsw_mod_funcs=fsw_mod_funcs,
                fleet_class_methods=fleet_class_methods,
                craft_catalog=cat,
                craft_resolver=lambda _ref, _p=cpath: _p,
                krpc_enums={},
                rel_path=Path("missions/test_sci.py"),
            )
            return errs

    def test_lint_copies_2_and_science_capable_boxes_and_bays(self) -> None:
        # 1. copies=2 on craft with only 1 ScienceBox fails; with 2 ScienceBoxes passes.
        mission_copies2 = (
            '"""Dual-copy science check."""\n'
            "from fsw import Mission, COLLECT, GRAVIOLI\n"
            "from fsw.specs import ATHENA_3_CM, ATHENA_3_SM, KRONOS_1_S1, KRONOS_1_S2, MissionContract\n\n"
            'CONTRACT = MissionContract(\n'
            '    craft="VAB/Kronos Athena",\n'
            '    stages=(KRONOS_1_S1, KRONOS_1_S2, ATHENA_3_SM, ATHENA_3_CM),\n'
            '    crew=(0, 3),\n'
            ')\n'
            'with Mission("Test", contract=CONTRACT) as mission:\n'
            "    craft = mission.craft()\n"
            "    craft.do_science(on_data=COLLECT, copies=2)\n"
            "    craft.sweep_orbital_science(experiments=(GRAVIOLI,), copies=2)\n"
        )
        errs_1box = self._lint_mission(mission_copies2, craft_src=_build_kronos_athena_craft(science_boxes=1))
        self.assertTrue(any("do_science(copies=2)" in e and "ScienceBox" in e for e in errs_1box), errs_1box)
        self.assertTrue(any("sweep_orbital_science(copies=2)" in e and "ScienceBox" in e for e in errs_1box), errs_1box)

        errs_2box = self._lint_mission(mission_copies2, craft_src=_build_kronos_athena_craft(science_boxes=2))
        self.assertEqual(errs_2box, [])

        # 2. ScienceCapable bay_parts check on HELIOS_2 catches missing mk4cargo-2.
        h2_mission = (
            '"""Helios bay check."""\n'
            "from fsw import Mission\n"
            "from fsw.specs import HELIOS_2, MissionContract\n\n"
            'CONTRACT = MissionContract(craft="SPH/Helios 2", stages=(HELIOS_2,), crew=(0, 4))\n'
            'with Mission("Test", contract=CONTRACT) as mission:\n'
            "    _ = mission\n"
        )
        h2_parts_nobay = [
            _part_block("mk4cockpit-1_1", istg=-1, links=["mk4drone-1_2", "mk4nose-docking_3", "nfa-multimodal-25-2_4", "RCSBlock.v2_5", "oops-prs-radial-2_6"]),
            _part_block("mk4drone-1_2", istg=-1),
            _part_block("mk4nose-docking_3", istg=-1),
            _part_block("nfa-multimodal-25-2_4", istg=0),
            _part_block("RCSBlock.v2_5", istg=-1),
            _part_block("oops-prs-radial-2_6", istg=0),
        ]
        errs_nobay = self._lint_mission(
            h2_mission,
            craft_src=_craft_text("Helios 2", h2_parts_nobay, ship_type="SPH"),
            craft_rel="SPH/Helios 2.craft",
        )
        self.assertTrue(any("mk4cargo-2" in e for e in errs_nobay), errs_nobay)

        h2_parts_ok = h2_parts_nobay + [_part_block("mk4cargo-2_7", istg=-1)]
        errs_bay_ok = self._lint_mission(
            h2_mission,
            craft_src=_craft_text("Helios 2", h2_parts_ok, ship_type="SPH"),
            craft_rel="SPH/Helios 2.craft",
        )
        self.assertEqual(errs_bay_ok, [])

    def test_status_containers_offline_sfs_and_live(self) -> None:
        from io import StringIO
        from types import SimpleNamespace
        from unittest.mock import patch
        from tools import status

        sfs_vessel = """
\t\t\tpid = abc123
\t\t\tname = Helios 2 S1
\t\t\ttype = SpacePlane
\t\t\tsit = ORBITING
\t\t\tPART
\t\t\t{
\t\t\t\tname = mk4cockpit-1
\t\t\t\tcrew = Munbro Kerman
\t\t\t\tMODULE
\t\t\t\t{
\t\t\t\t\tname = ModuleCommand
\t\t\t\t\tminimumCrew = 1
\t\t\t\t}
\t\t\t\tMODULE
\t\t\t\t{
\t\t\t\t\tname = ModuleScienceContainer
\t\t\t\t\tScienceData
\t\t\t\t\t{
\t\t\t\t\t\tdata = 12
\t\t\t\t\t\tsubjectID = gravityScan@KerbinInSpaceLowShores
\t\t\t\t\t\ttitle = Gravity Scan above Shores
\t\t\t\t\t}
\t\t\t\t}
\t\t\t}
\t\t\tPART
\t\t\t{
\t\t\t\tname = probeStackSmall
\t\t\t\tMODULE
\t\t\t\t{
\t\t\t\t\tname = ModuleCommand
\t\t\t\t\tminimumCrew = 0
\t\t\t\t}
\t\t\t\tMODULE
\t\t\t\t{
\t\t\t\t\tname = ModuleScienceContainer
\t\t\t\t}
\t\t\t}
\t\t\tPART
\t\t\t{
\t\t\t\tname = ScienceBox
\t\t\t\tMODULE
\t\t\t\t{
\t\t\t\t\tname = ModuleScienceContainer
\t\t\t\t\tScienceData
\t\t\t\t\t{
\t\t\t\t\t\tdata = 12
\t\t\t\t\t\tsubjectID = gravityScan@KerbinInSpaceLowShores
\t\t\t\t\t\ttitle = Gravity Scan above Shores
\t\t\t\t\t}
\t\t\t\t\tScienceData
\t\t\t\t\t{
\t\t\t\t\t\tdata = 8
\t\t\t\t\t\tsubjectID = temperatureScan@KerbinInSpaceLow
\t\t\t\t\t\ttitle = Temp Scan
\t\t\t\t\t}
\t\t\t\t}
\t\t\t}
\t\t\tPART
\t\t\t{
\t\t\t\tname = sensorBarometer
\t\t\t\tMODULE
\t\t\t\t{
\t\t\t\t\tname = ModuleScienceExperiment
\t\t\t\t\tInoperable = False
\t\t\t\t\tScienceData
\t\t\t\t\t{
\t\t\t\t\t\tdata = 6
\t\t\t\t\t\tsubjectID = barometerScan@KerbinFlyingLowShores
\t\t\t\t\t\ttitle = Barometer Scan
\t\t\t\t\t}
\t\t\t\t}
\t\t\t}
\t\t\tPART
\t\t\t{
\t\t\t\tname = mk4nose-docking
\t\t\t\tMODULE
\t\t\t\t{
\t\t\t\t\tname = ModuleDockingNode
\t\t\t\t\tstate = Docked (docker)
\t\t\t\t}
\t\t\t}
"""
        parsed = status.parse_sfs_vessel_containers(sfs_vessel)
        self.assertTrue(parsed["docked"])
        roles = {c["part"]: (c["role"], c["count"]) for c in parsed["containers"]}
        self.assertEqual(roles["mk4cockpit-1"], ("pod", 1))
        self.assertEqual(roles["probeStackSmall"], ("probe", 0))
        self.assertEqual(roles["ScienceBox"], ("box", 2))
        self.assertEqual(parsed["total_stored"], 3)
        self.assertEqual(parsed["unique_subjects"], 2)
        self.assertEqual(parsed["duplicate_subjects"], ["gravityScan@KerbinInSpaceLowShores"])
        self.assertEqual(parsed["single_copy_subjects"], ["temperatureScan@KerbinInSpaceLow"])
        self.assertEqual(len(parsed["uncollected"]), 1)
        self.assertEqual(parsed["uncollected"][0]["subject_id"], "barometerScan@KerbinFlyingLowShores")

        # Live --containers output formats roles, docked status, and uncollected sensor data (real KSP Status field).
        c_mod = SimpleNamespace(
            name="ModuleScienceContainer",
            field_list=[SimpleNamespace(name="status", gui_name="Status", value="7 experiments")],
            event_list=[],
            action_list=[],
        )
        box_part = SimpleNamespace(name="ScienceBox", title="ESU #1", crew_capacity=0, crew=[], modules=[c_mod])
        uncol_exp = SimpleNamespace(
            name="temperatureScan",
            title="2HOT Thermometer",
            has_data=True,
            inoperable=False,
            science_subject=SimpleNamespace(title="Temp Scan in Space"),
            part=SimpleNamespace(shielded=False),
        )
        live_vessel = SimpleNamespace(
            name="Phoebe 4",
            situation=SimpleNamespace(name="orbiting"),
            orbit=SimpleNamespace(body=SimpleNamespace(name="Mun")),
            parts=SimpleNamespace(
                all=[box_part],
                docking_ports=[SimpleNamespace(state=SimpleNamespace(name="ready"))],
                experiments=[uncol_exp],
            ),
        )
        conn = SimpleNamespace(
            krpc=SimpleNamespace(game_scene=SimpleNamespace(name="flight")),
            space_center=SimpleNamespace(active_vessel=live_vessel),
        )
        buf = StringIO()
        with patch("sys.stdout", buf):
            rc = status._print_live_containers(conn)
        self.assertEqual(rc, 0)
        out = buf.getvalue()
        self.assertIn("Phoebe 4", out)
        self.assertIn("solo", out)
        self.assertIn("[box  ] ESU #1 (ScienceBox): 7 stored", out)
        self.assertIn("Temp Scan in Space", out)

    def test_status_telemetry_resolution_and_summary(self) -> None:
        from io import StringIO
        import json
        import os
        from unittest.mock import patch
        from tools import status

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            m1_logs = root / "missions" / "alpha_1" / "logs"
            m2_logs = root / "missions" / "beta_2" / "logs"
            m1_logs.mkdir(parents=True)
            m2_logs.mkdir(parents=True)
            (root / "missions" / "alpha_1" / "alpha_1.py").write_text('"""a"""\n', encoding="utf-8")
            (root / "missions" / "beta_2" / "beta_2.py").write_text('"""b"""\n', encoding="utf-8")

            f1 = m1_logs / "Alpha_1_20261227_010000.jsonl"
            f2 = m2_logs / "Beta_2_20261228_020000.jsonl"
            records = [
                {"type": "meta", "schema": 2, "mission": "Beta 2", "vessel": "Helios 2", "kind": "mission", "ut_start": 1000.0, "body": "Kerbin"},
                {"type": "sample", "t": 0.0, "ut": 1000.0, "phase": "ascent", "body": "Kerbin", "sit": "flying", "alt": 5000.0, "radar": 4900.0, "spd": 320.0, "mach": 1.05, "q_kpa": 42.5, "g": 2.1, "skin_k": 510.0, "fuel": 10000.0, "fuel_pct": 100.0, "ec_pct": 100.0, "dv": 3500.0, "ap": 12000.0, "pe": -500000.0, "lat": 0.0, "lon": -74.5, "biome": "Shores"},
                {"type": "event", "t": 60.0, "ut": 1060.0, "phase": "ascent", "body": "Kerbin", "category": "step", "label": "Step: ascent_to_orbit", "alt": 22000.0, "spd": 1450.0},
                {"type": "sample", "t": 120.0, "ut": 1120.0, "phase": "ascent", "body": "Kerbin", "sit": "flying", "alt": 25000.0, "radar": 25000.0, "spd": 1520.0, "mach": 5.10, "q_kpa": 88.4, "g": 2.8, "skin_k": 1420.0, "fuel": 6500.0, "fuel_pct": 65.0, "ec_pct": 92.0, "dv": 1800.0, "ap": 110000.0, "pe": -100000.0, "lat": 0.1, "lon": -68.0, "biome": "Water"},
                {"type": "sample", "t": 3600.0, "ut": 4600.0, "phase": "coast", "body": "Mun", "sit": "orbiting", "alt": 40000.0, "radar": 38000.0, "spd": 540.0, "mach": 0.0, "q_kpa": 0.0, "g": 0.0, "skin_k": 0.0, "fuel": 4200.0, "fuel_pct": 42.0, "ec_pct": 98.0, "dv": 1100.0, "ap": 42000.0, "pe": 39000.0, "lat": 1.2, "lon": 14.5, "biome": "Midlands"},
                {"type": "event", "t": 3600.0, "ut": 4600.0, "phase": "coast", "body": "Mun", "category": "behavior", "label": "Mun Capture", "alt": 40000.0, "spd": 540.0},
            ]
            f1.write_text(json.dumps(records[0]) + "\n", encoding="utf-8")
            f2.write_text("\n".join(json.dumps(r) for r in records) + "\n", encoding="utf-8")
            os.utime(f1, (1000, 1000))
            os.utime(f2, (2000, 2000))

            self.assertEqual(status.resolve_telemetry_path("latest", root=root), f2.resolve())
            self.assertEqual(status.resolve_telemetry_path("alpha_1", root=root), f1.resolve())
            self.assertEqual(status.resolve_telemetry_path(str(f2), root=root), f2.resolve())

            summary = status.summarize_telemetry(f2)
            self.assertEqual(summary["mission"], "Beta 2")
            self.assertEqual(summary["bodies"], ["Kerbin", "Mun"])
            self.assertAlmostEqual(summary["met_s"], 3600.0, places=1)
            self.assertAlmostEqual(summary["overall_peaks"]["max_alt_km"], 40.0, places=2)
            self.assertAlmostEqual(summary["overall_peaks"]["max_mach"], 5.10, places=2)
            self.assertAlmostEqual(summary["overall_peaks"]["max_q_kpa"], 88.4, places=2)
            self.assertAlmostEqual(summary["overall_peaks"]["max_g"], 2.8, places=2)
            self.assertAlmostEqual(summary["overall_peaks"]["max_skin_k"], 1420.0, places=1)
            self.assertEqual([p["phase"] for p in summary["phase_peaks"]], ["ascent", "coast"])
            self.assertAlmostEqual(summary["resources"]["fuel_delta"], -5800.0, places=1)
            self.assertAlmostEqual(summary["resources"]["ec_pct_min"], 92.0, places=1)
            self.assertEqual(summary["final"]["body"], "Mun")
            self.assertEqual(len(summary["events"]), 2)

            buf = StringIO()
            with patch("sys.stdout", buf):
                status._print_telemetry_summary(summary)
            out = buf.getvalue()
            self.assertIn("TELEMETRY SUMMARY: Beta 2", out)
            self.assertIn("Kerbin, Mun", out)
            self.assertIn("Max-Q 88.40 kPa", out)
            self.assertIn("Skin 1420 K", out)
            self.assertIn("Mun Capture", out)


if __name__ == "__main__":
    unittest.main()
