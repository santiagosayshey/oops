"""Offline unit tests for Phase-First FSW (fsw/bodies.py, fsw/specs.py, fsw/phases.py, polish edits)."""

from __future__ import annotations

import ast
import math
from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import MagicMock, patch

from fsw import bodies, maneuver, phases, specs
from fsw.craft import Craft
from fsw.fleet.helios2 import Helios2
from fsw.mission import Mission, MissionAbort
from fsw.outcomes import Failed, Ok


class _MockPart:
    """Lightweight part stub using object-identity equality (safe with parent/children cycles)."""

    def __init__(
        self,
        name: str,
        *,
        stage: int = 0,
        parent=None,
        children=(),
        title: str | None = None,
        resources: dict[str, float] | None = None,
        decoupler=None,
        modules=(),
        crew=(),
        crew_capacity: int = 0,
        crossfeed: bool = False,
    ) -> None:
        res_map = dict(resources or {})
        self.name = name
        self.title = title or name
        self.stage = stage
        self.parent = parent
        self.children = list(children)
        self.resources = SimpleNamespace(amount=lambda rname, _m=res_map: float(_m.get(rname, 0.0)))
        self.decoupler = decoupler
        self.modules = list(modules)
        self.crew = list(crew)
        self.crew_capacity = crew_capacity
        self.crossfeed = crossfeed


def _make_part(
    name: str,
    *,
    stage: int = 0,
    parent=None,
    children=(),
    title: str | None = None,
    resources: dict[str, float] | None = None,
    decoupler=None,
    modules=(),
    crew=(),
    crew_capacity: int = 0,
    crossfeed: bool = False,
):
    return _MockPart(
        name,
        stage=stage,
        parent=parent,
        children=children,
        title=title,
        resources=resources,
        decoupler=decoupler,
        modules=modules,
        crew=crew,
        crew_capacity=crew_capacity,
        crossfeed=crossfeed,
    )


def _make_engine(
    part_name: str,
    *,
    parent_name: str | None = None,
    stage: int = 0,
    active: bool = False,
):
    parent = _make_part(parent_name) if parent_name is not None else None
    part = _make_part(part_name, stage=stage, parent=parent)
    if parent is not None:
        parent.children.append(part)
    return SimpleNamespace(part=part, active=active, has_fuel=True)


def _make_craft(
    *,
    body_name: str = "Kerbin",
    situation: str = "orbiting",
    pe_m: float = 100_000.0,
    ap_m: float = 100_000.0,
    ecc: float = 0.001,
    inc_deg: float = 0.0,
    parts: list | None = None,
    engines: list | None = None,
    docking_ports: list | None = None,
    solar_panels: list | None = None,
    antennas: list | None = None,
    launch_clamps: list | None = None,
    vessel_resources: dict[str, float] | None = None,
    vessel_resources_max: dict[str, float] | None = None,
    mass_t: float | None = None,
    crew_count: int = 0,
    pitch_deg: float | None = None,
    current_stage: int = 2,
    dry_run: bool = False,
    contract: specs.MissionContract | None = None,
) -> tuple[Craft, MagicMock, MagicMock]:
    all_parts = list(parts or [])
    eng_list = list(engines or [])
    for eng in eng_list:
        if eng.part not in all_parts:
            all_parts.append(eng.part)
            if eng.part.parent is not None and eng.part.parent not in all_parts:
                all_parts.append(eng.part.parent)

    ctx = MagicMock()
    ctx.autowarp = True
    ctx.recorder = None
    ctx.sc.ut = 50_000.0
    ctx.sc.DockingPortState.docked = SimpleNamespace(name="docked")
    ctx.sc.DockingPortState.ready = SimpleNamespace(name="ready")
    ctx.sc.SASMode.target = "sas_target"

    v = ctx.vessel
    v.name = "Test Stack"
    v.situation = SimpleNamespace(name=situation)
    v.type = SimpleNamespace(name="ship")
    v.crew = [f"Kerbal {i}" for i in range(crew_count)]
    v.crew_count = crew_count
    v.mass = (mass_t * 1000.0) if mass_t is not None else 0.0
    v.control.current_stage = current_stage
    v.control.throttle = 0.0
    v.control.sas = False
    v.control.nodes = []
    if pitch_deg is not None:
        v.flight.return_value.pitch = pitch_deg

    v.orbit.body.name = body_name
    v.orbit.periapsis_altitude = pe_m
    v.orbit.apoapsis_altitude = ap_m
    v.orbit.eccentricity = ecc
    v.orbit.inclination = math.radians(inc_deg)
    v.orbit.next_orbit = None

    vres = dict(vessel_resources or {})
    vres_max = dict(vessel_resources_max) if vessel_resources_max is not None else dict(vres)
    v.resources.amount.side_effect = lambda rname: float(vres.get(rname, 0.0))
    v.resources.max.side_effect = lambda rname: float(vres_max.get(rname, 0.0))

    v.parts.all = all_parts
    v.parts.engines = eng_list
    v.parts.docking_ports = list(docking_ports or [])
    v.parts.solar_panels = list(solar_panels or [])
    v.parts.antennas = list(antennas or [])
    v.parts.launch_clamps = list(launch_clamps or [])
    v.parts.root = all_parts[0] if all_parts else None
    v.parts.controlling = all_parts[0] if all_parts else None
    v.parts.with_name.side_effect = lambda q: [p for p in v.parts.all if p.name == q]

    # Avoid KER mock accidentally returning truthy stage rows.
    ctx.conn.kerbal_engineer_redux.available = False
    ctx.conn.kerbal_engineer_redux.stages.return_value = []

    mission = MagicMock()
    mission.ctx = ctx
    mission.dry_run = dry_run
    mission.contract = contract

    craft = Craft(mission)
    return craft, mission, ctx


class TestBodySpecExtensions(unittest.TestCase):
    def test_parent_gravity_pressure_landable_and_entry_warp(self) -> None:
        kerbin = bodies.body_spec("Kerbin")
        mun = bodies.body_spec("Mun")
        minmus = bodies.body_spec("Minmus")
        duna = bodies.body_spec("Duna")
        ike = bodies.body_spec("Ike")
        eve = bodies.body_spec("Eve")
        gilly = bodies.body_spec("Gilly")
        jool = bodies.body_spec("Jool")
        laythe = bodies.body_spec("Laythe")
        tylo = bodies.body_spec("Tylo")
        pol = bodies.body_spec("Pol")

        assert kerbin and mun and minmus and duna and ike and eve and gilly and jool and laythe and tylo and pol

        self.assertEqual(kerbin.parent, "Sun")
        self.assertAlmostEqual(kerbin.surface_gravity, 9.80665)
        self.assertAlmostEqual(kerbin.surface_pressure_atm, 1.0)
        self.assertAlmostEqual(kerbin.thrust_pressure_atm, 1.0)
        self.assertTrue(kerbin.landable)
        self.assertEqual(kerbin.entry_warp_km, 95.0)

        self.assertEqual(mun.parent, "Kerbin")
        self.assertAlmostEqual(mun.surface_gravity, 1.63)
        self.assertEqual(mun.surface_pressure_atm, 0.0)
        self.assertIsNone(mun.entry_warp_km)

        self.assertEqual(minmus.parent, "Kerbin")
        self.assertAlmostEqual(minmus.surface_gravity, 0.491)
        self.assertIsNone(minmus.entry_warp_km)

        self.assertEqual(duna.parent, "Sun")
        self.assertAlmostEqual(duna.surface_gravity, 2.94)
        self.assertAlmostEqual(duna.surface_pressure_atm, 0.067)
        self.assertAlmostEqual(duna.thrust_pressure_atm, 0.067)
        self.assertEqual(duna.entry_warp_km, 75.0)

        self.assertEqual(ike.parent, "Duna")
        self.assertAlmostEqual(ike.surface_gravity, 1.10)

        self.assertEqual(eve.parent, "Sun")
        self.assertAlmostEqual(eve.surface_gravity, 16.7)
        self.assertAlmostEqual(eve.surface_pressure_atm, 5.0)
        self.assertAlmostEqual(eve.thrust_pressure_atm, 1.0)
        self.assertEqual(eve.entry_warp_km, 115.0)

        self.assertEqual(gilly.parent, "Eve")
        self.assertAlmostEqual(gilly.surface_gravity, 0.049)

        self.assertEqual(jool.parent, "Sun")
        self.assertAlmostEqual(jool.surface_gravity, 7.85)
        self.assertFalse(jool.landable)
        self.assertEqual(jool.entry_warp_km, 225.0)

        self.assertEqual(laythe.parent, "Jool")
        self.assertAlmostEqual(laythe.surface_pressure_atm, 0.60)
        self.assertTrue(laythe.landable)
        self.assertEqual(laythe.entry_warp_km, 75.0)

        self.assertEqual(tylo.parent, "Jool")
        self.assertAlmostEqual(tylo.surface_gravity, 7.85)
        self.assertEqual(pol.parent, "Jool")
        self.assertAlmostEqual(pol.surface_gravity, 0.373)


class TestSpecs(unittest.TestCase):
    def test_specs_module_is_pure_stdlib_without_krpc(self) -> None:
        specs_path = Path(__file__).resolve().parent.parent / "fsw" / "specs.py"
        tree = ast.parse(specs_path.read_text(encoding="utf-8"))
        imported: set[str] = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                imported.update(a.name.split(".")[0] for a in node.names)
            elif isinstance(node, ast.ImportFrom) and node.module:
                imported.add(node.module.split(".")[0])
        self.assertNotIn("krpc", imported)

        # Verify standalone exec of fsw/specs.py succeeds with krpc explicitly blocked.
        code = (
            "import importlib.util, sys\n"
            "sys.modules['krpc'] = None\n"
            f"spec = importlib.util.spec_from_file_location('fsw_specs_isolated', {str(specs_path)!r})\n"
            "mod = importlib.util.module_from_spec(spec)\n"
            "sys.modules['fsw_specs_isolated'] = mod\n"
            "spec.loader.exec_module(mod)\n"
            "assert len(mod.CANONICAL_STAGES) == 22\n"
            "assert 'cryoengine-vesuvius-1' in mod.fleet_part_literals()\n"
            "assert 'oops-mk3-lander' in mod.fleet_part_literals()\n"
            "assert 'ntr-gc-25-2' in mod.fleet_part_literals()\n"
            "assert 'command-mk4-1' in mod.fleet_part_literals()\n"
            "assert 'engine-rocket-pack-2' in mod.fleet_part_literals()\n"
        )
        res = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=False)
        self.assertEqual(res.returncode, 0, msg=res.stderr)

    def test_compute_sm_sep_bias_deg(self) -> None:
        reentry_spec = specs.ATHENA_3_CM.reentry
        assert reentry_spec is not None
        self.assertAlmostEqual(specs.compute_sm_sep_bias_deg(reentry_spec, 0.0), 2.0)
        self.assertAlmostEqual(specs.compute_sm_sep_bias_deg(reentry_spec, 6.4605), 8.0)
        self.assertAlmostEqual(specs.compute_sm_sep_bias_deg(reentry_spec, 3.23025), 5.0)
        self.assertAlmostEqual(specs.compute_sm_sep_bias_deg(reentry_spec, 9.7), 8.0)
        self.assertAlmostEqual(specs.compute_sm_sep_bias_deg(reentry_spec, -2.0), 2.0)

        zero_sm = specs.ReentryCapable(dry_bias_deg=1.5, wet_bias_deg=6.0, full_sm_prop_mass_t=0.0)
        self.assertAlmostEqual(specs.compute_sm_sep_bias_deg(zero_sm, 10.0), 1.5)

    def test_canonical_stages_tuples_contract_and_literals(self) -> None:
        self.assertEqual(specs.HYPERION_1, (specs.HYPERION_1_S1, specs.HYPERION_1_S2))
        self.assertEqual(specs.ATLAS_1, (specs.ATLAS_1_S1, specs.ATLAS_1_S2))
        self.assertEqual(specs.ATLAS_2, (specs.ATLAS_2_S1, specs.ATLAS_2_S2))
        self.assertEqual(specs.KRONOS_1, (specs.KRONOS_1_S1, specs.KRONOS_1_S2))
        self.assertEqual(specs.KRONOS_2, (specs.KRONOS_2_S1, specs.KRONOS_2_S2))
        self.assertEqual(specs.TITAN_2, (specs.TITAN_2_S1, specs.TITAN_2_S2))
        self.assertEqual(specs.ATHENA_3, (specs.ATHENA_3_SM, specs.ATHENA_3_CM))
        self.assertEqual(specs.PHOEBE_3, (specs.PHOEBE_3_DESCENT, specs.PHOEBE_3_ASCENT))
        self.assertIn(specs.OLYMPUS_CRV6, specs.CANONICAL_STAGES)
        self.assertEqual(specs.OLYMPUS_CRV6.control_part, "command-mk4-1")
        self.assertEqual(specs.OLYMPUS_CRV6.fallback_probe_part, "probeStackSmall")
        self.assertEqual(specs.OLYMPUS_CRV6.engine_part, "engine-rocket-pack-2")
        self.assertEqual(specs.OLYMPUS_CRV6.identity_parts(), ("command-mk4-1", "engine-rocket-pack-2"))
        self.assertIsNotNone(specs.OLYMPUS_CRV6.transfer)
        self.assertIsNotNone(specs.OLYMPUS_CRV6.docking)
        assert specs.OLYMPUS_CRV6.docking is not None
        self.assertEqual(specs.OLYMPUS_CRV6.docking.port_part, "dockingPort2")
        self.assertTrue(specs.OLYMPUS_CRV6.docking.has_rcs)
        self.assertFalse(specs.OLYMPUS_CRV6.docking.allow_crossfeed)
        self.assertIsNotNone(specs.OLYMPUS_CRV6.reentry)
        assert specs.OLYMPUS_CRV6.reentry is not None
        self.assertFalse(specs.OLYMPUS_CRV6.reentry.retract_antennas)
        self.assertEqual(specs.compute_sm_sep_bias_deg(specs.OLYMPUS_CRV6.reentry, 4.32), 0.0)
        self.assertEqual(specs.OLYMPUS_CRV6.reentry.chute_parts, ("oops-prs-inline-125", "oops-prs-radial-1"))
        self.assertTrue(specs.HELIOS_1.is_ssto)
        self.assertTrue(specs.HELIOS_2.is_ssto)
        self.assertFalse(specs.TITAN_2_S1.is_ssto)
        self.assertIs(Helios2.SPEC, specs.HELIOS_2)

        lits = specs.fleet_part_literals()
        for expected in (
            "cryoengine-vesuvius-1",
            "nflv-decoupler-5-1",
            "nflv-cluster-mount-upper-5-3",
            "command-25-1",
            "HeatShield2",
            "Decoupler.2",
            "oops-prs-inline-125",
            "oops-prs-radial-1",
            "oops-prs-radial-2",
            "command-mk4-1",
            "engine-rocket-pack-2",
            "mk1-3pod",
            "EnginePlate1p5",
            "mk4drone-1",
        ):
            self.assertIn(expected, lits)
        assert specs.ARES_3_DESCENT.lander is not None
        self.assertEqual(specs.ARES_3_DESCENT.lander.chute_part, "oops-prs-radial-1")
        self.assertNotIn("LqdHydrogen", lits)
        self.assertNotIn("Oxidizer", lits)

        contract = specs.MissionContract(
            craft="VAB/Orion 3",
            stages=(*specs.KRONOS_1, *specs.ATHENA_3, *specs.PHOEBE_3),
            crew=(4, 4),
        )
        self.assertEqual(contract.lv_stages, specs.KRONOS_1)
        self.assertEqual(contract.payload_stages, (*specs.ATHENA_3, *specs.PHOEBE_3))
        self.assertAlmostEqual(contract.expected_payload_wet_mass_t, 9.703 + 5.876 + 14.288 + 7.763, places=3)
        self.assertIs(contract.stage_by_name("athena 3 cm"), specs.ATHENA_3_CM)
        self.assertIn("VAB/Orion 3", contract.summary())

        ssto_contract = specs.MissionContract(craft="SPH/Helios 2", stages=(specs.HELIOS_2,), crew=(0, 4))
        self.assertEqual(ssto_contract.lv_stages, (specs.HELIOS_2,))
        self.assertEqual(ssto_contract.payload_stages, ())

    def test_launch_turn_start_vel_and_lander_floor_pruned(self) -> None:
        from dataclasses import fields

        lander_fields = {f.name for f in fields(specs.LanderCapable)}
        self.assertNotIn("ascent_floor_dv_ms", lander_fields)
        self.assertFalse(hasattr(specs.LanderCapable(max_surface_g=1.0), "ascent_floor_dv_ms"))
        assert specs.PHOEBE_3_ASCENT.lander is not None
        self.assertFalse(hasattr(specs.PHOEBE_3_ASCENT.lander, "ascent_floor_dv_ms"))

        launch_fields = {f.name for f in fields(specs.LaunchCapable)}
        self.assertIn("turn_start_vel", launch_fields)
        self.assertIsNone(specs.LaunchCapable(max_payload_t=10.0).turn_start_vel)
        self.assertEqual(specs.LaunchCapable(max_payload_t=10.0, turn_start_vel=85.0).turn_start_vel, 85.0)


class TestPhaseHelpers(unittest.TestCase):
    def test_resolve_stop_stage_titan2_shared_vesuvius_and_phoebe3_dual_terriers(self) -> None:
        # Titan 2: S1 has Vesuvius on lower mount (stage 4), S2 has Vesuvius on upper mount (stage 2)
        # and nflv-decoupler-5-1 adjacent to upper mount (stage 2).
        s1_eng = _make_engine("cryoengine-vesuvius-1", parent_name="nflv-cluster-mount-lower-5-4", stage=4)
        s2_eng = _make_engine("cryoengine-vesuvius-1", parent_name="nflv-cluster-mount-upper-5-3", stage=2)
        dec = _make_part("nflv-decoupler-5-1", stage=2, parent=s2_eng.part.parent)
        craft, _, _ = _make_craft(situation="pre_launch", parts=[dec], engines=[s1_eng, s2_eng])

        self.assertEqual(phases.resolve_stop_stage(craft, specs.TITAN_2_S2), 2)

        # Cold-stage variant: interstage at stage 3, S2 engine at stage 2 -> stops at min(3, 2) = 2.
        dec.stage = 3
        self.assertEqual(phases.resolve_stop_stage(craft, specs.TITAN_2_S2), 2)

        # Phoebe 3 dual-parent Terriers: Descent on EnginePlate2 (stage 2) vs Ascent on EnginePlate1p5 (stage 0).
        desc_eng = _make_engine("liquidEngine3.v2", parent_name="EnginePlate2", stage=2)
        asc_eng = _make_engine("liquidEngine3.v2", parent_name="EnginePlate1p5", stage=0)
        craft_p, _, _ = _make_craft(situation="landed", engines=[desc_eng, asc_eng])
        self.assertEqual(phases.resolve_stop_stage(craft_p, specs.PHOEBE_3_ASCENT), 0)
        self.assertEqual(phases.resolve_stop_stage(craft_p, specs.PHOEBE_3_DESCENT), 2)

        # Pre-launch with missing S2 parts aborts cleanly.
        craft_bad, _, _ = _make_craft(situation="pre_launch")
        with self.assertRaises(MissionAbort):
            phases.resolve_stop_stage(craft_bad, specs.TITAN_2_S2)

    def test_arm_stage_filters_engines_locks_crossfeed_and_falls_back_control(self) -> None:
        desc_e1 = _make_engine("liquidEngine3.v2", parent_name="EnginePlate2", stage=2, active=True)
        desc_e2 = _make_engine("liquidEngine3.v2", parent_name="EnginePlate2", stage=2, active=True)
        asc_e = _make_engine("liquidEngine3.v2", parent_name="EnginePlate1p5", stage=0, active=False)
        probe = _make_part("probeCoreOcto2.v2")  # mk1-3pod absent -> tests fallback_probe_part!

        ev_disable = MagicMock(gui_name="Disable Crossfeed", active=True)
        dp = SimpleNamespace(
            part=SimpleNamespace(
                title="Docking Port",
                modules=[SimpleNamespace(name="ModuleDockingNode", event_list=[ev_disable])],
            ),
            state=SimpleNamespace(name="ready"),
        )
        craft, _, ctx = _make_craft(
            parts=[probe],
            engines=[desc_e1, desc_e2, asc_e],
            docking_ports=[dp],
        )

        phases.arm_stage(craft, specs.PHOEBE_3_ASCENT, passive=(specs.PHOEBE_3_DESCENT,))
        self.assertFalse(desc_e1.active)
        self.assertFalse(desc_e2.active)
        self.assertTrue(asc_e.active)
        self.assertIs(ctx.vessel.parts.controlling, probe)
        self.assertFalse(ctx.vessel.control.rcs)
        ev_disable.trigger.assert_called_once()

    def test_arm_stage_configures_rcs_default_false_and_explicit_true(self) -> None:
        pod = _make_part("command-25-1")
        pavonis = _make_engine("cryoengine-pavonis-1", parent_name="EnginePlate2", active=False)
        craft, _, ctx = _make_craft(parts=[pod], engines=[pavonis])

        ctx.vessel.control.rcs = True
        phases.arm_stage(craft, specs.ATHENA_3_SM)
        self.assertFalse(ctx.vessel.control.rcs)

        phases.arm_stage(craft, specs.ATHENA_3_SM, rcs=True)
        self.assertTrue(ctx.vessel.control.rcs)

        # dry_run leaves control.rcs untouched.
        craft_dry, _, ctx_dry = _make_craft(parts=[pod], engines=[pavonis], dry_run=True)
        ctx_dry.vessel.control.rcs = True
        phases.arm_stage(craft_dry, specs.ATHENA_3_SM)
        self.assertTrue(ctx_dry.vessel.control.rcs)

        # Mock control object without writable rcs attribute does not raise.
        class _ReadOnlyControl:
            __slots__ = ()

        ctx.vessel.control = _ReadOnlyControl()
        phases.arm_stage(craft, specs.ATHENA_3_SM)

    def test_athena3_sm_activates_pavonis_mounted_on_engine_plate2(self) -> None:
        self.assertIsNone(specs.ATHENA_3_SM.engine_parent)
        self.assertEqual(specs.ATHENA_3_SM.deploy_parent_parts, ("hydrogen-25-2",))

        pod = _make_part("command-25-1")
        pavonis = _make_engine("cryoengine-pavonis-1", parent_name="EnginePlate2", stage=3, active=False)
        terrier = _make_engine("liquidEngine3.v2", parent_name="EnginePlate2", stage=2, active=True)
        craft, _, ctx = _make_craft(parts=[pod], engines=[pavonis, terrier])

        phases.arm_stage(craft, specs.ATHENA_3_SM, passive=(specs.PHOEBE_3_DESCENT,))
        self.assertTrue(pavonis.active)
        self.assertFalse(terrier.active)
        self.assertIs(ctx.vessel.parts.controlling, pod)

    def test_deploy_stages_partial_parent_scoped_leaves_phoebe_stowed(self) -> None:
        sp_athena = SimpleNamespace(
            deployable=True,
            deployed=False,
            part=SimpleNamespace(parent=SimpleNamespace(name="hydrogen-25-2")),
        )
        ant_s2 = SimpleNamespace(
            deployable=True,
            deployed=False,
            part=SimpleNamespace(parent=SimpleNamespace(name="service-tank-375")),
        )
        sp_phoebe = SimpleNamespace(
            deployable=True,
            deployed=False,
            part=SimpleNamespace(parent=SimpleNamespace(name="Size1p5.Tank.02")),
        )
        craft, _, _ = _make_craft(solar_panels=[sp_athena, sp_phoebe], antennas=[ant_s2])

        panels, ants = phases.deploy_stages(craft, (specs.KRONOS_1_S2, specs.ATHENA_3_SM, specs.ATHENA_3_CM))
        self.assertEqual((panels, ants), (1, 1))
        self.assertTrue(sp_athena.deployed)
        self.assertTrue(ant_s2.deployed)
        self.assertFalse(sp_phoebe.deployed)

    def test_stage_dv_ms_ker_positive_vs_tsiolkovsky_fallback(self) -> None:
        tank2 = _make_part("Size1p5.Tank.02", resources={"LiquidFuel": 198.0, "Oxidizer": 242.0})
        tank1 = _make_part("Size1p5.Tank.01", resources={"LiquidFuel": 99.0, "Oxidizer": 121.0})
        asc_eng = _make_engine("liquidEngine3.v2", parent_name="EnginePlate1p5", stage=0, active=True)
        craft, _, _ = _make_craft(parts=[tank2, tank1], engines=[asc_eng])

        # KER > 0 returns KER value directly.
        with patch("fsw.craft.stage_dv_ms", return_value=1425.0):
            self.assertAlmostEqual(phases.stage_dv_ms(craft, specs.PHOEBE_3_ASCENT), 1425.0)

        # KER == 0 falls back to exact Tsiolkovsky: 3.30 t prop + 4.463 t dry, Isp 345 s -> ~1873.3 m/s.
        expected_dv = 345.0 * 9.80665 * math.log((4.463 + 3.30) / 4.463)
        with patch("fsw.craft.stage_dv_ms", return_value=0.0):
            self.assertAlmostEqual(phases.stage_dv_ms(craft, specs.PHOEBE_3_ASCENT), expected_dv, places=1)

        # Inactive Ascent while Descent is active must NOT return Descent's KER stage_dv_ms!
        asc_eng.active = False
        desc_eng = _make_engine("liquidEngine3.v2", parent_name="EnginePlate2", stage=2, active=True)
        craft_stacked, _, _ = _make_craft(parts=[tank2, tank1], engines=[desc_eng, asc_eng])
        with patch("fsw.craft.stage_dv_ms", return_value=1200.0):
            self.assertAlmostEqual(phases.stage_dv_ms(craft_stacked, specs.PHOEBE_3_ASCENT), expected_dv, places=1)

    def test_stage_dv_ms_docked_aphrodite_uses_mechjeb_stage_stats_and_stock_fallback(self) -> None:
        terrier = _make_engine("liquidEngine3.v2", parent_name="EnginePlate2", stage=3, active=False)
        ant = _make_engine("microEngine.v2", parent_name="externalTankToroid", stage=2, active=False)
        craft, _, ctx = _make_craft(engines=[terrier, ant], current_stage=3)

        # Misleading KER values must be ignored when MechJeb stage_stats is available/ready.
        ctx.conn.kerbal_engineer_redux.available = True
        ctx.conn.kerbal_engineer_redux.stages.return_value = [
            SimpleNamespace(number=2, delta_v=580.0, total_delta_v=1600.0),
            SimpleNamespace(number=3, delta_v=1500.0, total_delta_v=1600.0),
        ]
        ctx.conn.mech_jeb.available = True
        ctx.conn.mech_jeb.ready = True
        ctx.conn.mech_jeb.stage_stats = SimpleNamespace(
            ut=1000.0,
            vacuum=[
                SimpleNamespace(stage=2, delta_v=112.0),
                SimpleNamespace(stage=3, delta_v=400.0),
                SimpleNamespace(stage=3, delta_v=621.4),
            ],
            atmosphere=[],
        )

        # Inactive orbiter stage returns summed MechJeb segments for stage 3.
        self.assertAlmostEqual(phases.stage_dv_ms(craft, specs.APHRODITE_1_ORBITER), 1021.4, places=1)
        # Active orbiter stage matches too.
        terrier.active = True
        self.assertAlmostEqual(phases.stage_dv_ms(craft, specs.APHRODITE_1_ORBITER), 1021.4, places=1)
        # Docked deorbit stage returns only stage 2's MechJeb dV.
        self.assertAlmostEqual(phases.stage_dv_ms(craft, specs.APHRODITE_1_DEORBIT), 112.0, places=1)

        # Dry orbiter stage returns 0.0 (never falls back to KER's 580/1500 m/s).
        ctx.conn.mech_jeb.stage_stats = SimpleNamespace(
            ut=1001.0,
            vacuum=[SimpleNamespace(stage=2, delta_v=112.0)],
            atmosphere=[],
        )
        self.assertEqual(phases.stage_dv_ms(craft, specs.APHRODITE_1_ORBITER), 0.0)

        # Stock VesselDeltaV fallback when MechJeb is unavailable.
        ctx.conn.mech_jeb.available = False
        ctx.conn.mech_jeb.ready = False
        ctx.mj.available = False
        ctx.mj.ready = False
        ctx.vessel.delta_v_ready = True
        ctx.vessel.stages = [
            SimpleNamespace(number=2, vacuum_delta_v=112.0),
            SimpleNamespace(number=3, vacuum_delta_v=1021.4),
        ]
        self.assertAlmostEqual(phases.stage_dv_ms(craft, specs.APHRODITE_1_ORBITER), 1021.4, places=1)
        self.assertAlmostEqual(phases.stage_dv_ms(craft, specs.APHRODITE_1_DEORBIT), 112.0, places=1)

        # Active stage prioritizes craft.current_stage over eng.part.stage when MechJeb simulates active engines in cur.
        terrier_arm = _make_engine("liquidEngine3.v2", parent_name="EnginePlate2", stage=2, active=True)
        craft_arm, _, ctx_arm = _make_craft(engines=[terrier_arm], current_stage=3)
        ctx_arm.conn.mech_jeb.available = True
        ctx_arm.conn.mech_jeb.ready = True
        ctx_arm.conn.mech_jeb.stage_stats = SimpleNamespace(
            ut=1002.0,
            vacuum=[
                SimpleNamespace(stage=2, delta_v=1850.0),
                SimpleNamespace(stage=3, delta_v=1240.0),
            ],
            atmosphere=[],
        )
        self.assertAlmostEqual(phases.stage_dv_ms(craft_arm, specs.APHRODITE_1_ORBITER), 1240.0, places=1)


class TestPhaseOperations(unittest.TestCase):
    def test_liftoff_rocket_les_and_selective_deploy(self) -> None:
        s2_eng = _make_engine("cryoengine-vesuvius-1", parent_name="nflv-cluster-mount-upper-5-3", stage=2)
        pod = _make_part("command-25-1")
        sp_athena = SimpleNamespace(
            deployable=True,
            deployed=False,
            part=SimpleNamespace(parent=SimpleNamespace(name="hydrogen-25-2")),
        )
        sp_phoebe = SimpleNamespace(
            deployable=True,
            deployed=False,
            part=SimpleNamespace(parent=SimpleNamespace(name="Size1p5.Tank.02")),
        )
        craft, _, _ = _make_craft(
            situation="pre_launch",
            parts=[pod],
            engines=[s2_eng],
            solar_panels=[sp_athena, sp_phoebe],
        )

        with patch.object(craft, "launch_to_orbit", return_value=Ok("orbit")) as mock_launch:
            phases.liftoff(
                craft,
                "Kerbin",
                stages=specs.TITAN_2,
                alt_km=122.0,
                payload=(*specs.ATHENA_3, *specs.PHOEBE_3),
                deploy=(specs.TITAN_2_S2, *specs.ATHENA_3),
                stowed=specs.PHOEBE_3,
            )

        kwargs = mock_launch.call_args.kwargs
        self.assertEqual(kwargs["alt_km"], 122.0)
        self.assertEqual(kwargs["stop_at"], 2)
        self.assertEqual(kwargs["les_alt_km"], 60.0)
        self.assertFalse(kwargs["deploy_panels"])
        self.assertFalse(kwargs["deploy_antennas"])
        self.assertTrue(sp_athena.deployed)
        self.assertFalse(sp_phoebe.deployed)

        # Non-LES payload gets les_alt_km=None (never leaks 60 km).
        with patch.object(craft, "launch_to_orbit", return_value=Ok("orbit")) as mock_probe:
            phases.liftoff(craft, "Kerbin", stages=specs.TITAN_2, alt_km=100.0)
        self.assertIsNone(mock_probe.call_args.kwargs["les_alt_km"])
        self.assertTrue(mock_probe.call_args.kwargs["deploy_panels"])

    def test_liftoff_turn_start_vel_forwarding_and_override(self) -> None:
        s1_custom = specs.StageSpec(
            name="Custom S1",
            engine_part="nflv-engine-ar1c-1",
            launch=specs.LaunchCapable(max_payload_t=30.0, turn_start_vel=92.0),
        )
        s2_eng = _make_engine("cryoengine-vulture-1", parent_name="EnginePlate3", stage=3)
        craft, _, _ = _make_craft(situation="pre_launch", engines=[s2_eng])

        # 1. Spec default flows through phases.liftoff -> Craft.launch_to_orbit -> AscentConfig.
        with patch("fsw.craft._launch_to_orbit", return_value=True) as mock_ascent:
            phases.liftoff(craft, "Kerbin", stages=(s1_custom, specs.KRONOS_1_S2), alt_km=100.0)
        cfg_spec = mock_ascent.call_args.args[1]
        self.assertEqual(cfg_spec.turn_start_vel, 92.0)

        # 2. Explicit phases.liftoff(..., turn_start_vel=...) overrides LaunchCapable.turn_start_vel.
        with patch("fsw.craft._launch_to_orbit", return_value=True) as mock_override:
            phases.liftoff(
                craft,
                "Kerbin",
                stages=(s1_custom, specs.KRONOS_1_S2),
                alt_km=100.0,
                turn_start_vel=130.0,
            )
        cfg_override = mock_override.call_args.args[1]
        self.assertEqual(cfg_override.turn_start_vel, 130.0)

        # 3. Canonical stage without turn_start_vel forwards None (MechJeb auto_path=True).
        with patch("fsw.craft._launch_to_orbit", return_value=True) as mock_default:
            phases.liftoff(craft, "Kerbin", stages=specs.KRONOS_1, alt_km=100.0)
        cfg_default = mock_default.call_args.args[1]
        self.assertIsNone(cfg_default.turn_start_vel)

    def test_liftoff_spaceplane_dispatches_to_helios2(self) -> None:
        craft, _, _ = _make_craft(situation="pre_launch")
        with patch("fsw.fleet.helios2.Helios2.to_orbit", return_value=Ok("ssto")) as mock_ssto:
            phases.liftoff(craft, "Kerbin", stages=specs.HELIOS_2, alt_km=105.0, inc_deg=2.0)
        mock_ssto.assert_called_once_with(alt_km=105.0, inc_deg=2.0)

    def test_liftoff_airless_fith_control_before_decouple_and_comms_wait(self) -> None:
        pod = _make_part("mk1-3pod")
        descent_marker = _make_part("Rockomax8BW")
        ascent_tank = _make_part("Size1p5.Tank.01")
        dec_obj = SimpleNamespace(decoupled=False, decouple=MagicMock())
        ascent_plate = _make_part("EnginePlate1p5", parent=ascent_tank, decoupler=dec_obj)
        desc_eng = _make_engine("liquidEngine3.v2", parent_name="EnginePlate2", stage=2, active=True)
        asc_eng = _make_engine("liquidEngine3.v2", parent_name="EnginePlate1p5", stage=0, active=False)

        craft, _, ctx = _make_craft(
            body_name="Minmus",
            situation="landed",
            parts=[pod, descent_marker, ascent_tank, ascent_plate],
            engines=[desc_eng, asc_eng],
        )

        call_order: list[str] = []
        ctx.wait_for_comms.side_effect = lambda: call_order.append("wait_for_comms")

        orig_set_ctrl = craft.set_control_from

        def _track_ctrl(name: str) -> bool:
            call_order.append(f"control:{name}")
            return orig_set_ctrl(name)

        def _track_decouple(part_name: str, *, neighbor_name=None, settle_s=1.0) -> bool:
            call_order.append(f"decouple:{part_name}:{neighbor_name}")
            ctx.vessel.parts.all = [p for p in ctx.vessel.parts.all if p is not descent_marker]
            return True

        with (
            patch.object(craft, "set_control_from", side_effect=_track_ctrl),
            patch.object(craft, "decouple_part", side_effect=_track_decouple),
            patch.object(craft, "liftoff_to_orbit", return_value=Ok("orbit")) as mock_lo,
        ):
            phases.liftoff(
                craft,
                "Minmus",
                stages=specs.PHOEBE_3_ASCENT,
                alt_km=20.0,
                drop=specs.PHOEBE_3_DESCENT,
            )

        self.assertLess(call_order.index("wait_for_comms"), call_order.index("decouple:EnginePlate1p5:Size1p5.Tank.01"))
        self.assertLess(call_order.index("control:mk1-3pod"), call_order.index("decouple:EnginePlate1p5:Size1p5.Tank.01"))
        self.assertFalse(desc_eng.active)
        self.assertTrue(asc_eng.active)
        mock_lo.assert_called_once_with(alt_km=20.0, heading_deg=90.0, stage_on_liftoff=False)

    def test_liftoff_atmospheric_duna_fith_countdown_decouple_arm_and_stop_stage(self) -> None:
        probe = _make_part("probeStackSmall")
        hs = _make_part("HeatShield1", parent=probe)
        cap_dec = _make_part("Decoupler.1", stage=0, parent=hs)
        cap_chute = _make_part("parachuteSingle", stage=0, parent=probe)
        ascent_tank = _make_part("Size1p5.Tank.01", parent=cap_dec)
        ascent_plate = _make_part("EnginePlate1p5", stage=1, parent=ascent_tank)
        asc_eng = _make_engine("liquidEngineMini.v2", parent_name="EnginePlate1p5", stage=1, active=False)
        asc_eng.part.parent = ascent_plate
        ascent_plate.children.append(asc_eng.part)

        descent_tank = _make_part("Rockomax8BW", parent=ascent_plate)
        ascent_plate.children.append(descent_tank)
        alr = _make_part("oops-alr-250", parent=descent_tank)
        desc_eng = _make_engine("liquidEngine3.v2", parent_name="EnginePlate2", stage=3, active=True)

        sp_asc = SimpleNamespace(
            deployable=True,
            deployed=False,
            part=SimpleNamespace(parent=SimpleNamespace(name="Size1p5.Tank.01")),
        )
        ant_asc = SimpleNamespace(
            deployable=True,
            deployed=False,
            part=SimpleNamespace(parent=SimpleNamespace(name="Size1p5.Tank.01")),
        )

        craft, mission, ctx = _make_craft(
            body_name="Duna",
            situation="landed",
            parts=[probe, hs, cap_dec, cap_chute, ascent_tank, ascent_plate, descent_tank, alr],
            engines=[desc_eng, asc_eng],
            solar_panels=[sp_asc],
            antennas=[ant_asc],
            pitch_deg=89.0,
            current_stage=3,
        )

        # Verify resolve_stop_stage returns 1 (strictly above stage 0 Decoupler.1 + parachuteSingle) before decouple.
        self.assertEqual(phases.resolve_stop_stage(craft, specs.ARES_3_ASCENT), 1)

        call_order: list[str] = []
        ctx.wait_for_comms.side_effect = lambda: call_order.append("wait_for_comms")
        mission.countdown.side_effect = lambda secs, label="": call_order.append(f"countdown:{secs}")

        def _track_decouple(part_name: str, *, neighbor_name=None, settle_s=1.0) -> bool:
            self.assertTrue(ctx.vessel.control.sas)
            call_order.append(f"decouple:{part_name}:{neighbor_name}:{settle_s}")
            # Remove descent stage markers while retaining EnginePlate1p5 + Spark on Ascent Stage.
            ctx.vessel.parts.all = [
                p for p in ctx.vessel.parts.all if p not in (descent_tank, alr, desc_eng.part)
            ]
            ctx.vessel.parts.engines = [asc_eng]
            return True

        with (
            patch.object(craft, "decouple_part", side_effect=_track_decouple),
            patch.object(craft, "launch_to_orbit", return_value=Ok("duna orbit")) as mock_launch,
        ):
            phases.liftoff(
                craft,
                "Duna",
                stages=(specs.ARES_3_ASCENT,),
                drop=specs.ARES_3_DESCENT,
                payload=(specs.ARES_3_CAPSULE,),
                alt_km=410.0,
                deploy=specs.ARES_3_ASCENT,
                countdown_s=5,
            )

        # Countdown must run BEFORE decoupling; stop_stage remains 1 strictly above stage 0 after decouple.
        self.assertEqual(
            call_order,
            ["wait_for_comms", "countdown:5", "decouple:EnginePlate1p5:Size1p5.Tank.01:0.15"],
        )
        self.assertEqual(phases.resolve_stop_stage(craft, specs.ARES_3_ASCENT), 1)
        self.assertFalse(desc_eng.active)
        self.assertTrue(asc_eng.active)
        self.assertIs(ctx.vessel.parts.controlling, probe)

        launch_kw = mock_launch.call_args.kwargs
        self.assertEqual(launch_kw["alt_km"], 410.0)
        self.assertEqual(launch_kw["stop_at"], 1)
        self.assertEqual(launch_kw["countdown_s"], 0)
        self.assertFalse(launch_kw["deploy_panels"])
        self.assertFalse(launch_kw["deploy_antennas"])
        self.assertTrue(sp_asc.deployed)
        self.assertTrue(ant_asc.deployed)

        # Tipped vessel on Duna surface (pitch < 45 deg) aborts BEFORE decoupling drop stage.
        craft_tipped, _, _ = _make_craft(
            body_name="Duna",
            situation="landed",
            parts=[probe, ascent_tank, ascent_plate, descent_tank, alr],
            engines=[desc_eng, asc_eng],
            pitch_deg=18.0,
            current_stage=3,
        )
        with (
            patch.object(craft_tipped, "decouple_part") as m_dec_tip,
            patch.object(craft_tipped, "launch_to_orbit") as m_lo_tip,
        ):
            with self.assertRaises(MissionAbort) as cm_tip:
                phases.liftoff(
                    craft_tipped,
                    "Duna",
                    stages=(specs.ARES_3_ASCENT,),
                    drop=specs.ARES_3_DESCENT,
                    payload=(specs.ARES_3_CAPSULE,),
                    alt_km=410.0,
                    countdown_s=0,
                )
        self.assertIn("tipped on surface", str(cm_tip.exception))
        m_dec_tip.assert_not_called()
        m_lo_tip.assert_not_called()

    def test_flyby_dispatches_moon_return_and_interplanetary(self) -> None:
        # 1. Kerbin -> Mun (transfer_to + optional course_correction on encounter)
        craft_k, _, ctx_k = _make_craft(body_name="Kerbin")
        ctx_k.vessel.orbit.next_orbit = SimpleNamespace(body=SimpleNamespace(name="Mun"))
        with (
            patch.object(craft_k, "transfer_to", return_value=Ok("tli")) as m_xfer,
            patch.object(craft_k, "course_correction", return_value=Ok("cc")) as m_cc,
        ):
            phases.flyby(craft_k, "Mun", actor=specs.KRONOS_1_S2, pe_km=30.0, max_dv_ms=1000.0)
        m_xfer.assert_called_once_with("Mun", max_dv_ms=1000.0, max_wait_s=None)
        m_cc.assert_called_once_with(30.0, max_dv_ms=1000.0, max_wait_s=None)

        # 2. Minmus -> Kerbin (return_to_kerbin)
        craft_m, _, _ = _make_craft(body_name="Minmus")
        with patch.object(craft_m, "return_to_kerbin", return_value=Ok("tei")) as m_ret:
            phases.flyby(craft_m, "Kerbin", actor=specs.ATHENA_3_SM, pe_km=122.0, align_polar=True)
        m_ret.assert_called_once_with(pe_km=122.0, align_polar=True, max_dv_ms=None, max_wait_s=None)

        # 3. Kerbin -> Duna (interplanetary_transfer_to)
        craft_ip, _, _ = _make_craft(body_name="Kerbin")
        with patch.object(craft_ip, "interplanetary_transfer_to", return_value=Ok("ip")) as m_ip:
            phases.flyby(craft_ip, "Duna", actor=specs.ATLAS_1_S2)
        m_ip.assert_called_once_with("Duna", max_dv_ms=None, max_wait_s=None)

        # 4. Non-TransferCapable stage rejected
        with self.assertRaises(MissionAbort):
            phases.flyby(craft_k, "Mun", actor=specs.ATHENA_3_CM)

    def test_capture_warps_trims_pe_changes_plane_and_circularizes(self) -> None:
        craft, _, ctx = _make_craft(
            body_name="Kerbin",
            pe_m=10_000.0,
            ap_m=-200_000.0,
            ecc=1.4,
            inc_deg=2.0,
        )
        ctx.vessel.orbit.next_orbit = SimpleNamespace(body=SimpleNamespace(name="Minmus"))

        def _enter_minmus(_body: str) -> None:
            ctx.vessel.orbit.body.name = "Minmus"

        with (
            patch.object(craft, "warp_to_soi", side_effect=_enter_minmus) as m_warp,
            patch.object(craft, "change_periapsis", return_value=Ok("pe")) as m_pe,
            patch.object(craft, "change_apoapsis", return_value=Ok("ap")) as m_ap,
            patch.object(craft, "change_inclination", return_value=Ok("inc")) as m_inc,
            patch.object(craft, "circularize", return_value=Ok("circ")) as m_circ,
        ):
            phases.capture(
                craft,
                "Minmus",
                actor=specs.ATHENA_3_SM,
                alt_km=45.0,
                inc_deg=85.0,
                ellipse_ap_km=600.0,
                max_dv_ms=400.0,
            )

        m_warp.assert_called_once_with("Minmus")
        m_pe.assert_called_once_with(45.0, at="x_from_now", lead_time=60.0, max_dv_ms=400.0)
        m_ap.assert_called_once_with(600.0, at="periapsis", max_dv_ms=400.0)
        m_inc.assert_called_once_with(85.0, at="eq_highest_ad", max_dv_ms=400.0)
        m_circ.assert_called_once_with(at="periapsis", max_dv_ms=400.0)

    @patch("fsw.phases.time.sleep", return_value=None)
    def test_capture_course_correction_fallback_and_elliptical_return_pe_trim(self, _mock_sleep: MagicMock) -> None:
        # 1. No Minmus encounter on next_orbit -> runs guarded course_correction before warp_to_soi.
        craft_cc, _, ctx_cc = _make_craft(
            body_name="Kerbin",
            pe_m=45_000.0,
            ap_m=-200_000.0,
            ecc=1.3,
        )
        minmus_body = MagicMock(name="MinmusBody")
        ctx_cc.sc.bodies = {"Minmus": minmus_body}
        ctx_cc.vessel.orbit.next_orbit = None

        call_order: list[str] = []

        def _do_cc(pe_km: float, *, max_dv_ms=None, max_wait_s=None):
            call_order.append(f"cc:{pe_km}:{max_dv_ms}")
            ctx_cc.vessel.orbit.next_orbit = SimpleNamespace(body=SimpleNamespace(name="Minmus"))
            return Ok("cc")

        def _do_warp(body: str) -> None:
            call_order.append(f"warp:{body}")
            ctx_cc.vessel.orbit.body.name = body

        with (
            patch.object(craft_cc, "course_correction", side_effect=_do_cc) as m_cc,
            patch.object(craft_cc, "warp_to_soi", side_effect=_do_warp) as m_warp,
            patch.object(craft_cc, "circularize", return_value=Ok("circ")) as m_circ,
        ):
            phases.capture(craft_cc, "Minmus", actor=specs.ATHENA_3_SM, alt_km=45.0, max_dv_ms=250.0)

        self.assertIs(ctx_cc.sc.target_body, minmus_body)
        self.assertEqual(call_order, ["cc:45.0:250.0", "warp:Minmus"])
        m_cc.assert_called_once_with(45.0, max_dv_ms=250.0)
        m_warp.assert_called_once_with("Minmus")
        m_circ.assert_called_once_with(at="periapsis", max_dv_ms=250.0)

        # 2. Elliptical moon return (ecc=0.96, high altitude far above target Pe) trims drifted Kerbin Pe cleanly.
        craft_ret, _, ctx_ret = _make_craft(
            body_name="Kerbin",
            pe_m=32_000.0,
            ap_m=46_000_000.0,
            ecc=0.96,
        )
        ctx_ret.vessel.flight.return_value.mean_altitude = 42_000_000.0

        def _trim_ret_pe(alt_km: float, **_kw):
            ctx_ret.vessel.orbit.periapsis_altitude = alt_km * 1000.0
            return Ok("pe")

        def _circ_ret(**_kw):
            ctx_ret.vessel.orbit.apoapsis_altitude = ctx_ret.vessel.orbit.periapsis_altitude
            ctx_ret.vessel.orbit.eccentricity = 0.001
            return Ok("circ")

        with (
            patch.object(craft_ret, "change_periapsis", side_effect=_trim_ret_pe) as m_pe_ret,
            patch.object(craft_ret, "circularize", side_effect=_circ_ret) as m_circ_ret,
        ):
            phases.capture(craft_ret, "Kerbin", actor=specs.ATHENA_3_SM, alt_km=122.0, max_dv_ms=950.0)
        m_pe_ret.assert_called_once_with(122.0, at="x_from_now", lead_time=60.0, max_dv_ms=950.0)
        m_circ_ret.assert_called_once_with(at="periapsis", max_dv_ms=950.0)

        # 3. Elliptical orbit already close to Pe (alt_now_km <= 3 * alt_km) skips x_from_now Pe trim,
        #    captures at 85 km Pe, then raises Ap to 122 km and circularizes at Ap.
        craft_low, _, ctx_low = _make_craft(
            body_name="Kerbin",
            pe_m=85_000.0,
            ap_m=46_000_000.0,
            ecc=0.96,
        )
        ctx_low.vessel.flight.return_value.mean_altitude = 180_000.0
        low_calls: list[tuple] = []

        def _circ_low(*, at="periapsis", max_dv_ms=None, **_kw):
            low_calls.append(("circ", at, max_dv_ms))
            if at == "periapsis":
                ctx_low.vessel.orbit.apoapsis_altitude = ctx_low.vessel.orbit.periapsis_altitude
            else:
                ctx_low.vessel.orbit.periapsis_altitude = ctx_low.vessel.orbit.apoapsis_altitude
            ctx_low.vessel.orbit.eccentricity = 0.001
            return Ok("circ")

        def _raise_ap_low(alt_km: float, *, at="periapsis", max_dv_ms=None, **_kw):
            low_calls.append(("ap", alt_km, at, max_dv_ms))
            ctx_low.vessel.orbit.apoapsis_altitude = alt_km * 1000.0
            return Ok("ap")

        with (
            patch.object(craft_low, "change_periapsis", return_value=Ok("pe")) as m_pe_low,
            patch.object(craft_low, "change_apoapsis", side_effect=_raise_ap_low),
            patch.object(craft_low, "circularize", side_effect=_circ_low),
        ):
            phases.capture(craft_low, "Kerbin", actor=specs.ATHENA_3_SM, alt_km=122.0, max_dv_ms=950.0)
        m_pe_low.assert_not_called()
        self.assertEqual(
            low_calls,
            [
                ("circ", "periapsis", 950.0),
                ("ap", 122.0, "periapsis", 950.0),
                ("circ", "apoapsis", 950.0),
            ],
        )

    @patch("fsw.phases.time.sleep", return_value=None)
    def test_capture_midcourse_pe_trim_on_existing_encounter(self, _mock_sleep: MagicMock) -> None:
        # 1. Existing Minmus encounter with high Pe (700 km > 3 * 45 km) runs mid-course trim before warp_to_soi.
        craft_hi, _, ctx_hi = _make_craft(body_name="Kerbin", pe_m=45_000.0, ap_m=-200_000.0, ecc=1.3)
        minmus_body = MagicMock(name="MinmusBody")
        ctx_hi.sc.bodies = {"Minmus": minmus_body}
        ctx_hi.vessel.orbit.next_orbit = SimpleNamespace(
            body=SimpleNamespace(name="Minmus"),
            periapsis_altitude=700_000.0,
        )

        call_order: list[str] = []

        def _trim_ok(pe_km: float, *, max_dv_ms=None, max_wait_s=None):
            call_order.append(f"cc:{pe_km}:{max_dv_ms}")
            return Ok("trimmed")

        def _warp_hi(body: str) -> None:
            call_order.append(f"warp:{body}")
            ctx_hi.vessel.orbit.body.name = body

        with (
            patch.object(craft_hi, "course_correction", side_effect=_trim_ok) as m_cc,
            patch.object(craft_hi, "warp_to_soi", side_effect=_warp_hi) as m_warp,
            patch.object(craft_hi, "circularize", return_value=Ok("circ")),
        ):
            phases.capture(craft_hi, "Minmus", actor=specs.ATHENA_3_SM, alt_km=45.0, max_dv_ms=450.0)

        self.assertIs(ctx_hi.sc.target_body, minmus_body)
        self.assertEqual(call_order, ["cc:45.0:450.0", "warp:Minmus"])
        m_cc.assert_called_once_with(45.0, max_dv_ms=450.0)
        m_warp.assert_called_once_with("Minmus")

        # 2. Failed or raising mid-course trim on an existing encounter warns and continues to warp_to_soi.
        for trim_effect in (Failed("MJ warning"), RuntimeError("MechJeb warning")):
            craft_warn, _, ctx_warn = _make_craft(body_name="Kerbin", pe_m=45_000.0, ap_m=-200_000.0, ecc=1.3)
            ctx_warn.sc.bodies = {"Minmus": minmus_body}
            ctx_warn.vessel.orbit.next_orbit = SimpleNamespace(
                body=SimpleNamespace(name="Minmus"),
                periapsis_altitude=700_000.0,
            )

            def _warp_warn(body: str, _c=ctx_warn) -> None:
                _c.vessel.orbit.body.name = body

            cc_kw = {"side_effect": trim_effect} if isinstance(trim_effect, Exception) else {"return_value": trim_effect}
            with (
                patch.object(craft_warn, "course_correction", **cc_kw) as m_cc_w,
                patch.object(craft_warn, "warp_to_soi", side_effect=_warp_warn) as m_warp_w,
                patch.object(craft_warn, "circularize", return_value=Ok("circ")) as m_circ_w,
            ):
                phases.capture(craft_warn, "Minmus", actor=specs.ATHENA_3_SM, alt_km=45.0, max_dv_ms=450.0)
            m_cc_w.assert_called_once_with(45.0, max_dv_ms=450.0)
            m_warp_w.assert_called_once_with("Minmus")
            m_circ_w.assert_called_once_with(at="periapsis", max_dv_ms=450.0)

        # 3. Existing Minmus encounter already within [0.5x, 3.0x] skips mid-course trim.
        craft_in, _, ctx_in = _make_craft(body_name="Kerbin", pe_m=45_000.0, ap_m=-200_000.0, ecc=1.3)
        ctx_in.vessel.orbit.next_orbit = SimpleNamespace(
            body=SimpleNamespace(name="Minmus"),
            periapsis_altitude=60_000.0,
        )

        def _warp_in(body: str) -> None:
            ctx_in.vessel.orbit.body.name = body

        with (
            patch.object(craft_in, "course_correction") as m_cc_in,
            patch.object(craft_in, "warp_to_soi", side_effect=_warp_in) as m_warp_in,
            patch.object(craft_in, "circularize", return_value=Ok("circ")),
        ):
            phases.capture(craft_in, "Minmus", actor=specs.ATHENA_3_SM, alt_km=45.0, max_dv_ms=450.0)
        m_cc_in.assert_not_called()
        m_warp_in.assert_called_once_with("Minmus")

    @patch("fsw.phases.time.sleep", return_value=None)
    def test_capture_auto_exits_interplanetary_departure_soi(self, _mock_sleep: MagicMock) -> None:
        craft, _, ctx = _make_craft(body_name="Kerbin", pe_m=70_000.0, ap_m=-200_000.0, ecc=1.3)
        duna_body = MagicMock(name="DunaBody")
        ctx.sc.bodies = {"Duna": duna_body}
        ctx.vessel.orbit.next_orbit = SimpleNamespace(body=SimpleNamespace(name="Sun"))

        order: list[str] = []

        def _do_warp(body: str) -> None:
            order.append(f"warp:{body}")
            ctx.vessel.orbit.body.name = body
            if body == "Sun":
                ctx.vessel.orbit.next_orbit = None

        def _do_cc(pe_km: float, *, max_dv_ms=None, max_wait_s=None):
            order.append(f"cc:{pe_km}:{max_dv_ms}")
            ctx.vessel.orbit.next_orbit = SimpleNamespace(
                body=SimpleNamespace(name="Duna"),
                periapsis_altitude=pe_km * 1000.0,
            )
            return Ok("cc")

        with (
            patch.object(craft, "warp_to_soi", side_effect=_do_warp),
            patch.object(craft, "course_correction", side_effect=_do_cc),
            patch.object(craft, "change_apoapsis", return_value=Ok("ap")),
            patch.object(craft, "circularize", return_value=Ok("circ")),
        ):
            phases.capture(
                craft,
                "Duna",
                actor=specs.ARES_3_DESCENT,
                passive=(specs.ARES_3_ASCENT,),
                alt_km=70.0,
                ellipse_ap_km=600.0,
                max_dv_ms=1200.0,
            )

        self.assertIs(ctx.sc.target_body, duna_body)
        self.assertEqual(order, ["warp:Sun", "cc:70.0:1200.0", "warp:Duna"])

    @patch("fsw.phases.time.sleep", return_value=None)
    def test_approach_interplanetary_exit_midcourse_and_soi_pe_trim(self, _mock_sleep: MagicMock) -> None:
        from fsw import approach as top_level_approach

        self.assertIs(top_level_approach, phases.approach)

        # 1. Departing Duna SOI -> Sun -> no Kerbin encounter -> course_correction(32) -> Kerbin SOI -> drifted Pe 48 km -> trim to 32 km.
        craft, _, ctx = _make_craft(body_name="Duna", pe_m=48_000.0, ap_m=-200_000.0, ecc=1.25)
        kerbin_body = MagicMock(name="KerbinBody")
        ctx.sc.bodies = {"Kerbin": kerbin_body}
        ctx.vessel.orbit.next_orbit = SimpleNamespace(body=SimpleNamespace(name="Sun"))

        order: list[str] = []

        def _warp(body: str) -> None:
            order.append(f"warp:{body}")
            ctx.vessel.orbit.body.name = body
            if body == "Sun":
                ctx.vessel.orbit.next_orbit = None

        def _cc(pe_km: float, *, max_dv_ms=None, max_wait_s=None):
            order.append(f"cc:{pe_km}:{max_dv_ms}")
            ctx.vessel.orbit.next_orbit = SimpleNamespace(
                body=SimpleNamespace(name="Kerbin"),
                periapsis_altitude=pe_km * 1000.0,
            )
            return Ok("cc")

        def _pe(pe_km: float, *, at="apoapsis", lead_time=30.0, max_dv_ms=None, max_wait_s=None):
            order.append(f"pe:{pe_km}:{at}:{lead_time}:{max_dv_ms}")
            ctx.vessel.orbit.periapsis_altitude = pe_km * 1000.0
            return Ok("pe")

        with (
            patch.object(craft, "warp_to_soi", side_effect=_warp),
            patch.object(craft, "course_correction", side_effect=_cc),
            patch.object(craft, "change_periapsis", side_effect=_pe),
        ):
            phases.approach(
                craft,
                "Kerbin",
                actor=specs.ARES_3_ASCENT,
                capsule=specs.ARES_3_CAPSULE,
                pe_tolerance_km=3.0,
                max_dv_ms=300.0,
            )

        self.assertIs(ctx.sc.target_body, kerbin_body)
        self.assertEqual(
            order,
            ["warp:Sun", "cc:32.0:300.0", "warp:Kerbin", "pe:32.0:x_from_now:60.0:300.0"],
        )

        # 2. Already in Sun SOI with Kerbin encounter Pe 33 km (within 32 +- 3) and Kerbin SOI Pe 31 km -> zero burns!
        craft_ok, _, ctx_ok = _make_craft(body_name="Sun", pe_m=31_000.0, ap_m=-200_000.0, ecc=1.2)
        ctx_ok.vessel.orbit.next_orbit = SimpleNamespace(
            body=SimpleNamespace(name="Kerbin"),
            periapsis_altitude=33_000.0,
        )

        def _warp_k(body: str) -> None:
            ctx_ok.vessel.orbit.body.name = body

        with (
            patch.object(craft_ok, "warp_to_soi", side_effect=_warp_k) as m_wk,
            patch.object(craft_ok, "course_correction") as m_cc_ok,
            patch.object(craft_ok, "change_periapsis") as m_pe_ok,
        ):
            phases.approach(
                craft_ok,
                "Kerbin",
                actor=specs.ARES_3_ASCENT,
                capsule=specs.ARES_3_CAPSULE,
                pe_tolerance_km=3.0,
            )

        m_wk.assert_called_once_with("Kerbin")
        m_cc_ok.assert_not_called()
        m_pe_ok.assert_not_called()

        # 3. No capsule & no pe_km falls back to tgt_spec.reentry_pe_km (Kerbin 36.0 km).
        craft_fb, _, ctx_fb = _make_craft(body_name="Kerbin", pe_m=15_000.0, ap_m=-200_000.0, ecc=1.2)
        with patch.object(craft_fb, "change_periapsis", return_value=Ok("pe")) as m_pe_fb:
            phases.approach(craft_fb, "Kerbin", actor=specs.ARES_3_ASCENT, max_dv_ms=250.0)
        m_pe_fb.assert_called_once_with(36.0, at="x_from_now", lead_time=60.0, max_dv_ms=250.0)

    def test_land_rejects_jool_high_g_and_non_lander(self) -> None:
        craft, _, _ = _make_craft(body_name="Jool")
        with self.assertRaises(MissionAbort):
            phases.land(craft, "Jool", actor=specs.PHOEBE_3_DESCENT)

        light_lander = specs.StageSpec(
            name="Tiny Lander",
            lander=specs.LanderCapable(max_surface_g=0.5),
        )
        with self.assertRaises(MissionAbort):
            phases.land(craft, "Eve", actor=light_lander)

        with self.assertRaises(MissionAbort):
            phases.land(craft, "Mun", actor=specs.ATHENA_3_SM)

        craft_m, _, _ = _make_craft(body_name="Minmus")
        with patch.object(craft_m, "land", return_value=Ok("landed")) as m_land:
            phases.land(craft_m, "Minmus", actor=specs.PHOEBE_3_DESCENT, biome="Greater Flats")
        m_land.assert_called_once_with(
            lat=None,
            lon=None,
            biome="Greater Flats",
            exclude_biomes=(),
            daylight="prefer",
            touchdown_speed=0.5,
            use_rcs=False,
            targeted=True,
            chute_part=None,
            chute_max_alt_km=12.0,
            chute_max_speed_ms=450.0,
        )

        # Atmospheric landing on Duna resolves LanderCapable.chute_part automatically; airless omits it.
        craft_d, _, _ = _make_craft(body_name="Duna")
        with patch.object(craft_d, "land", return_value=Ok("landed")) as m_duna:
            phases.land(craft_d, "Duna", actor=specs.ARES_3_DESCENT, targeted=False)
        self.assertFalse(m_duna.call_args.kwargs["targeted"])
        self.assertEqual(m_duna.call_args.kwargs["chute_part"], "oops-prs-radial-1")
        self.assertEqual(m_duna.call_args.kwargs["touchdown_speed"], 1.0)

        craft_i, _, _ = _make_craft(body_name="Ike")
        with patch.object(craft_i, "land", return_value=Ok("landed")) as m_ike:
            phases.land(craft_i, "Ike", actor=specs.ARES_3_DESCENT, lat=0.0, lon=0.0)
        self.assertIsNone(m_ike.call_args.kwargs["chute_part"])

    def test_hop_nominal_and_rejects_atmosphere_high_g_and_non_lander(self) -> None:
        from fsw import hop as top_level_hop

        self.assertIs(top_level_hop, phases.hop)

        desc_eng = _make_engine("liquidEngine3.v2", parent_name="EnginePlate2", stage=2, active=False)
        asc_eng = _make_engine("liquidEngine3.v2", parent_name="EnginePlate1p5", stage=0, active=True)
        pod = _make_part("mk1-3pod")
        craft_m, _, _ = _make_craft(
            body_name="Minmus",
            situation="landed",
            parts=[pod],
            engines=[desc_eng, asc_eng],
        )
        with patch.object(craft_m, "hop_to", return_value=Ok("hopped")) as m_hop:
            phases.hop(
                craft_m,
                "Minmus",
                actor=specs.PHOEBE_3_DESCENT,
                passive=specs.PHOEBE_3_ASCENT,
                lat=12.5,
                lon=48.0,
                clearance_m=80.0,
                max_dv_ms=220.0,
            )
        self.assertTrue(desc_eng.active)
        self.assertFalse(asc_eng.active)
        m_hop.assert_called_once_with(
            12.5,
            48.0,
            touchdown_speed=0.6,
            clearance_m=80.0,
            max_dv_ms=220.0,
            autowarp=True,
        )

        # Rejects atmosphere (Kerbin / Duna), non-landable (Jool), high-G airless (Tylo), and non-lander.
        craft_err, _, _ = _make_craft(body_name="Kerbin")
        with self.assertRaises(MissionAbort):
            phases.hop(craft_err, "Kerbin", actor=specs.PHOEBE_3_DESCENT, lat=0.0, lon=0.0)
        with self.assertRaises(MissionAbort):
            phases.hop(craft_err, "Duna", actor=specs.PHOEBE_3_DESCENT, lat=0.0, lon=0.0)
        with self.assertRaises(MissionAbort):
            phases.hop(craft_err, "Jool", actor=specs.PHOEBE_3_DESCENT, lat=0.0, lon=0.0)

        light_lander = specs.StageSpec(name="Tiny Hopper", lander=specs.LanderCapable(max_surface_g=0.5))
        with self.assertRaises(MissionAbort):
            phases.hop(craft_err, "Tylo", actor=light_lander, lat=0.0, lon=0.0)
        with self.assertRaises(MissionAbort):
            phases.hop(craft_err, "Minmus", actor=specs.ATHENA_3_SM, lat=0.0, lon=0.0)

    @patch("fsw.phases.time.sleep", return_value=None)
    def test_rendezvous_opens_shield_and_handles_rcs_vs_passive_dock(self, _mock_sleep: MagicMock) -> None:
        dp = SimpleNamespace(
            has_shield=True,
            shielded=True,
            state=SimpleNamespace(name="ready"),
            part=_make_part("dockingPort1", title="Shielded Port"),
        )
        shielded_actor = specs.StageSpec(
            name="Shielded Lander",
            engine_part="liquidEngine3.v2",
            engine_parent="EnginePlate1p5",
            docking=specs.DockingCapable(port_part="dockingPort1", shielded=True, has_rcs=True),
        )
        asc_eng = _make_engine("liquidEngine3.v2", parent_name="EnginePlate1p5", active=True)
        craft, _, _ = _make_craft(body_name="Minmus", parts=[dp.part], engines=[asc_eng], docking_ports=[dp])

        with (
            patch.object(craft, "rendezvous", return_value=Ok("100 m")) as m_rdv,
            patch.object(craft, "dock_with", return_value=Ok("docked")) as m_dock,
        ):
            phases.rendezvous(craft, "Orion 3", actor=shielded_actor, dock=True)

        self.assertFalse(dp.shielded)
        self.assertFalse(asc_eng.active)
        m_rdv.assert_called_once_with("Orion 3", body=None, distance_m=100.0, early_standoff_m=180.0)
        m_dock.assert_called_once_with("Orion 3", body=None, speed_limit=0.5, auto_select_port=False)

        # dock=False inherits None (shared 250 m default); dock=True with explicit 0.0 preserves opt-out.
        craft_nodock, _, _ = _make_craft(body_name="Kerbin", engines=[_make_engine("liquidEngine3.v2", active=True)])
        with patch.object(craft_nodock, "rendezvous", return_value=Ok("100 m")) as m_rdv_nd:
            phases.rendezvous(craft_nodock, "Olympus", actor=shielded_actor, dock=False)
        m_rdv_nd.assert_called_once_with("Olympus", body=None, distance_m=100.0, early_standoff_m=None)

        craft_optout, _, _ = _make_craft(body_name="Kerbin", engines=[_make_engine("liquidEngine3.v2", active=True)])
        with (
            patch.object(craft_optout, "rendezvous", return_value=Ok("100 m")) as m_rdv_oo,
            patch.object(craft_optout, "dock_with", return_value=Ok("docked")),
        ):
            phases.rendezvous(craft_optout, "Olympus", actor=shielded_actor, dock=True, early_standoff_m=0.0)
        m_rdv_oo.assert_called_once_with("Olympus", body=None, distance_m=100.0, early_standoff_m=0.0)

        # Zero-RCS docking partner holds passive SASMode.target instead of calling dock_with.
        no_rcs_actor = specs.StageSpec(
            name="Passive Lander",
            engine_part="liquidEngine3.v2",
            docking=specs.DockingCapable(port_part="dockingPort1", shielded=False, has_rcs=False),
        )
        craft2, _, ctx2 = _make_craft(body_name="Minmus", engines=[_make_engine("liquidEngine3.v2", active=True)])
        tgt_mock = MagicMock(name="Athena 3")
        with (
            patch.object(craft2, "rendezvous", return_value=Ok("100 m")),
            patch.object(craft2, "dock_with") as m_dock2,
            patch("fsw.phases.find_vessel_in_soi", return_value=tgt_mock),
        ):
            phases.rendezvous(craft2, "Athena 3", actor=no_rcs_actor, dock=True)
        m_dock2.assert_not_called()
        self.assertIs(ctx2.sc.target_vessel, tgt_mock)
        self.assertTrue(ctx2.vessel.control.sas)
        self.assertEqual(ctx2.vessel.control.sas_mode, ctx2.sc.SASMode.target)

    def test_deorbit_capsule_live_lh2_ox_bias_solo_guard_and_spaceplane(self) -> None:
        # Full SM fuel: 13410 LH2 * 0.00007085 (~0.9501 t) + 1102.1 Ox * 0.005 (~5.5105 t) = 6.4606 t -> 8.0 deg.
        pod = _make_part("command-25-1")
        craft_wet, _, ctx_wet = _make_craft(
            pe_m=122_000.0,
            parts=[pod],
            vessel_resources={"LqdHydrogen": 13410.0, "Oxidizer": 1102.1},
        )

        def _drop_pe_wet(**_kw):
            ctx_wet.vessel.orbit.periapsis_altitude = 24_000.0
            return Ok("deorbited")

        with patch.object(craft_wet, "deorbit_to_ksc", side_effect=_drop_pe_wet) as m_wet:
            phases.deorbit(craft_wet, "Kerbin", actor=specs.ATHENA_3_SM, capsule=specs.ATHENA_3_CM)
        self.assertAlmostEqual(m_wet.call_args.kwargs["sm_sep_bias_deg"], 8.0, places=2)
        self.assertEqual(m_wet.call_args.kwargs["pe_km"], 24.0)
        self.assertEqual(m_wet.call_args.kwargs["target_lon"], -66.0)

        # Dry SM fuel -> 2.0 deg.
        craft_dry, _, ctx_dry = _make_craft(
            pe_m=122_000.0,
            parts=[pod],
            vessel_resources={"LqdHydrogen": 0.0, "Oxidizer": 0.0},
        )

        def _drop_pe_dry(**_kw):
            ctx_dry.vessel.orbit.periapsis_altitude = 24_000.0
            return Ok("deorbited")

        with patch.object(craft_dry, "deorbit_to_ksc", side_effect=_drop_pe_dry) as m_dry:
            phases.deorbit(craft_dry, "Kerbin", actor=specs.ATHENA_3_SM, capsule=specs.ATHENA_3_CM)
        self.assertAlmostEqual(m_dry.call_args.kwargs["sm_sep_bias_deg"], 2.0, places=2)

        # Rejects deorbit when Titan 2 S2 is still attached or docking port is docked.
        s2_marker = _make_part("nflv-drone-core-5-1")
        craft_dirty, _, _ = _make_craft(pe_m=122_000.0, parts=[pod, s2_marker])
        with self.assertRaises(MissionAbort):
            phases.deorbit(craft_dirty, "Kerbin", actor=specs.ATHENA_3_SM, capsule=specs.ATHENA_3_CM)

        docked_dp = SimpleNamespace(state=SimpleNamespace(name="docked"), part=_make_part("dockingPort2"))
        craft_docked, _, _ = _make_craft(pe_m=122_000.0, parts=[pod], docking_ports=[docked_dp])
        with self.assertRaises(MissionAbort):
            phases.deorbit(craft_docked, "Kerbin", actor=specs.ATHENA_3_SM, capsule=specs.ATHENA_3_CM)

        # Spaceplane profile calls Helios2.prepare_for_reentry() + deorbit_to_ksc(profile="spaceplane").
        craft_sp, _, _ = _make_craft(pe_m=102_000.0)
        with (
            patch("fsw.fleet.helios2.Helios2.prepare_for_reentry") as m_prep,
            patch.object(craft_sp, "deorbit_to_ksc", return_value=Ok("sp")) as m_sp,
        ):
            phases.deorbit(craft_sp, "Kerbin", actor=specs.HELIOS_2)
        m_prep.assert_called_once()
        self.assertEqual(m_sp.call_args.kwargs["profile"], "spaceplane")
        self.assertEqual(m_sp.call_args.kwargs["pe_km"], 34.0)
        self.assertEqual(m_sp.call_args.kwargs["target_lon"], -79.5)

    def test_reenter_capsule_control_before_decouple(self) -> None:
        pod = _make_part("command-25-1")
        sm_tank = _make_part("hydrogen-25-2")
        sm_eng = _make_engine("cryoengine-pavonis-1", parent_name="hydrogen-25-2", active=True)
        craft, _, _ = _make_craft(pe_m=24_000.0, parts=[pod, sm_tank], engines=[sm_eng])

        order: list[str] = []
        orig_ctrl = craft.set_control_from

        def _ctrl(name: str) -> bool:
            order.append(f"control:{name}")
            return orig_ctrl(name)

        def _dec(part_name: str, *, neighbor_name=None, settle_s=1.0) -> bool:
            order.append(f"decouple:{part_name}:{neighbor_name}")
            return True

        with (
            patch.object(craft, "warp_to_altitude") as m_warp,
            patch.object(craft, "stow_payload") as m_stow,
            patch.object(craft, "lock_sas_retrograde") as m_sas,
            patch.object(craft, "set_control_from", side_effect=_ctrl),
            patch.object(craft, "decouple_part", side_effect=_dec),
            patch.object(craft, "reenter_and_land", return_value=Ok("splashed")) as m_land,
        ):
            phases.reenter(craft, "Kerbin", actor=specs.ATHENA_3_CM, drop=specs.ATHENA_3_SM)

        m_warp.assert_called_once_with(95.0, falling=True)
        m_stow.assert_called_once_with(retract_panels=True, retract_antennas=True, close_bays=True)
        m_sas.assert_called_once_with(settle_s=4.0, retract_antennas=True)
        self.assertLess(order.index("control:command-25-1"), order.index("decouple:Decoupler.2:HeatShield2"))
        self.assertFalse(sm_eng.active)
        m_land.assert_called_once_with(
            arm_chutes_alt_km=5.0,
            target_lat=-0.05,
            target_lon=-66.0,
            airbrake_part=None,
            propulsive_trim_max_dv_ms=0.0,
            lift_sign=-1.0,
        )

        # Orbital Pe >= 70 km aborts before reentry.
        craft_orb, _, _ = _make_craft(pe_m=90_000.0, parts=[pod])
        with self.assertRaises(MissionAbort):
            phases.reenter(craft_orb, "Kerbin", actor=specs.ATHENA_3_CM, drop=specs.ATHENA_3_SM)

        # Spaceplane profile dispatches to Helios2.return_to_ksc.
        craft_sp, _, _ = _make_craft(pe_m=40_000.0)
        with patch("fsw.fleet.helios2.Helios2.return_to_ksc", return_value=Ok("landed")) as m_ret:
            phases.reenter(craft_sp, "Kerbin", actor=specs.HELIOS_2, runway_end="09")
        m_ret.assert_called_once_with(runway_end="09")

        # 3-stage stack (Ares 3): actor.interstage_decoupler (Decoupler.1) takes priority over drop's EnginePlate1p5.
        a_probe = _make_part("probeStackSmall")
        a_hs = _make_part("HeatShield1", parent=a_probe)
        a_dec = _make_part("Decoupler.1", parent=a_hs)
        a_tank = _make_part("Size1p5.Tank.01")
        a_eng = _make_engine("liquidEngineMini.v2", parent_name="EnginePlate1p5", active=True)
        craft_a3, _, _ = _make_craft(
            pe_m=34_000.0,
            ecc=1.25,
            parts=[a_probe, a_hs, a_dec, a_tank],
            engines=[a_eng],
        )
        a3_order: list[str] = []

        def _a3_ctrl(name: str) -> bool:
            a3_order.append(f"control:{name}")
            return True

        def _a3_arm(*, part_name: str | None = None) -> int:
            a3_order.append(f"arm:{part_name}")
            return 1

        def _a3_dec(part_name: str, *, neighbor_name=None, settle_s=1.0) -> bool:
            a3_order.append(f"decouple:{part_name}:{neighbor_name}")
            return True

        with (
            patch.object(craft_a3, "warp_to_altitude") as m_a3_warp,
            patch.object(craft_a3, "stow_payload"),
            patch.object(craft_a3, "lock_sas_retrograde"),
            patch.object(craft_a3, "set_control_from", side_effect=_a3_ctrl),
            patch.object(craft_a3, "arm_parachutes", side_effect=_a3_arm),
            patch.object(craft_a3, "decouple_part", side_effect=_a3_dec),
            patch.object(craft_a3, "reenter_and_land", return_value=Ok("splashed")) as m_a3_land,
        ):
            phases.reenter(craft_a3, "Kerbin", actor=specs.ARES_3_CAPSULE, drop=specs.ARES_3_ASCENT)

        m_a3_warp.assert_called_once_with(120.0, falling=True)
        self.assertEqual(
            a3_order,
            ["control:probeStackSmall", "arm:parachuteSingle", "decouple:Decoupler.1:HeatShield1"],
        )
        self.assertFalse(a_eng.active)
        m_a3_land.assert_called_once_with(
            arm_chutes_alt_km=5.0,
            target_lat=-0.05,
            target_lon=None,
            airbrake_part=None,
            propulsive_trim_max_dv_ms=0.0,
            lift_sign=-1.0,
        )
        self.assertAlmostEqual(specs.ARES_3_DESCENT.wet_mass_t, 5.795, places=3)
        self.assertAlmostEqual(specs.ARES_3_ASCENT.wet_mass_t, 2.702, places=3)
        assert specs.ARES_3_ASCENT.lander is not None
        self.assertAlmostEqual(specs.ARES_3_ASCENT.lander.dry_mass_t, 1.442, places=3)
        assert specs.ARES_3_CAPSULE.reentry is not None
        self.assertEqual(specs.ARES_3_CAPSULE.reentry.pe_km, 32.0)

    def test_reenter_prearms_declared_oops_chutes_before_sm_separation(self) -> None:
        pod = _make_part("mk1pod.v2")
        hs = _make_part("HeatShield1", parent=pod)
        dec = _make_part("Decoupler.1", parent=hs)

        craft, _, ctx = _make_craft(pe_m=32_000.0, parts=[pod, hs, dec])
        ctx.vessel.flight.return_value.mean_altitude = 95_000.0
        order: list[str] = []
        with (
            patch.object(craft, "warp_to_altitude"),
            patch.object(craft, "stow_payload"),
            patch.object(craft, "lock_sas_retrograde"),
            patch.object(craft, "arm_parachutes", side_effect=lambda **kw: order.append(f"arm:{kw['part_name']}")) as m_arm,
            patch.object(craft, "decouple_part", side_effect=lambda *a, **kw: order.append("decouple") or True),
            patch.object(craft, "reenter_and_land", return_value=Ok("splashed")) as m_land,
        ):
            phases.reenter(craft, "Kerbin", actor=specs.M1_PAYLOAD_2_CAPSULE, drop=specs.M1_PAYLOAD_2_SM)
        m_arm.assert_called_once_with(part_name="oops-prs-inline-125")
        self.assertEqual(order, ["arm:oops-prs-inline-125", "decouple"])
        m_land.assert_called_once_with(
            arm_chutes_alt_km=5.0,
            target_lat=-0.05,
            target_lon=None,
            airbrake_part=None,
            propulsive_trim_max_dv_ms=0.0,
            lift_sign=-1.0,
        )

    def test_separate_and_handover_revalidating_loops(self) -> None:
        s2_marker = _make_part("nflv-drone-core-5-1")
        s2_eng = _make_engine("cryoengine-vesuvius-1", parent_name="nflv-cluster-mount-upper-5-3", active=True)
        pod = _make_part("command-25-1")
        csm_eng = _make_engine("cryoengine-pavonis-1", parent_name="hydrogen-25-2", active=False)
        sp_csm = SimpleNamespace(
            deployable=True,
            deployed=False,
            part=SimpleNamespace(parent=SimpleNamespace(name="hydrogen-25-2")),
        )
        craft, mission, ctx = _make_craft(
            parts=[s2_marker, pod],
            engines=[s2_eng, csm_eng],
            solar_panels=[sp_csm],
        )

        # Operator presses Continue once too early, then separates S2 on 2nd prompt.
        prompts = {"n": 0}

        def _wait(_prompt: str, *, next_script: str | None = None) -> None:
            self.assertIsNone(next_script)
            prompts["n"] += 1
            if prompts["n"] >= 2:
                ctx.vessel.parts.all = [p for p in ctx.vessel.parts.all if p is not s2_marker and p.name != "nflv-cluster-mount-upper-5-3"]

        mission.wait_for_player.side_effect = _wait

        phases.separate(mission, craft, drop=specs.TITAN_2_S2, retain=specs.ATHENA_3_SM)
        self.assertEqual(prompts["n"], 2)
        self.assertEqual(mission.disarm_all.call_count, 2)
        self.assertFalse(s2_eng.active)
        self.assertTrue(csm_eng.active)
        self.assertTrue(sp_csm.deployed)

        # Handover re-validates both until_absent and until_solo.
        dp = SimpleNamespace(state=SimpleNamespace(name="docked"), part=_make_part("dockingPort2"))
        phoebe_marker = _make_part("Rockomax8BW")
        craft_h, mission_h, ctx_h = _make_craft(parts=[pod, phoebe_marker], docking_ports=[dp])
        h_calls = {"n": 0}

        def _wait_h(_prompt: str, *, next_script: str | None = None) -> None:
            self.assertIsNone(next_script)
            h_calls["n"] += 1
            if h_calls["n"] == 1:
                ctx_h.vessel.parts.all = [pod]  # Phoebe gone, still docked
            elif h_calls["n"] == 2:
                dp.state = SimpleNamespace(name="ready")  # Now solo

        mission_h.wait_for_player.side_effect = _wait_h
        phases.handover(
            mission_h,
            craft_h,
            prompt="Undock Phoebe 3 and focus Athena 3.",
            until_absent=specs.PHOEBE_3_DESCENT,
            until_solo=True,
        )
        self.assertEqual(h_calls["n"], 2)

    def test_handover_and_separate_forward_next_script(self) -> None:
        s2_marker = _make_part("cryoengine-vulture-1")
        pod = _make_part("command-25-1")
        sm_tank = _make_part("hydrogen-25-2")
        craft_s, mission_s, ctx_s = _make_craft(parts=[s2_marker, pod, sm_tank])
        seen_sep: list[tuple[str, str | None]] = []

        def _wait_sep(prompt_text: str, *, next_script: str | None = None) -> None:
            seen_sep.append((prompt_text, next_script))
            ctx_s.vessel.parts.all = [pod, sm_tank]

        mission_s.wait_for_player.side_effect = _wait_sep
        phases.separate(
            mission_s,
            craft_s,
            drop=specs.KRONOS_1_S2,
            retain=specs.ATHENA_3_SM,
            next_script="missions/orion_3/orion_3_s2.py",
        )
        self.assertEqual(len(seen_sep), 1)
        self.assertEqual(seen_sep[0][1], "missions/orion_3/orion_3_s2.py")

        # Direct handover (no postconditions) forwards next_script cleanly.
        craft_h1, mission_h1, _ = _make_craft(parts=[pod])
        phases.handover(
            mission_h1,
            craft_h1,
            prompt="Undock Phoebe 3 and launch lander script.",
            next_script="missions/orion_3/orion_3_phoebe.py",
        )
        mission_h1.wait_for_player.assert_called_once_with(
            "Undock Phoebe 3 and launch lander script.",
            next_script="missions/orion_3/orion_3_phoebe.py",
        )

        # Re-validating handover (until_absent) also forwards next_script on every loop tick.
        phoebe_marker = _make_part("Rockomax8BW")
        craft_h2, mission_h2, ctx_h2 = _make_craft(parts=[pod, phoebe_marker])
        seen_h2: list[str | None] = []

        def _wait_h2(_prompt: str, *, next_script: str | None = None) -> None:
            seen_h2.append(next_script)
            ctx_h2.vessel.parts.all = [pod]

        mission_h2.wait_for_player.side_effect = _wait_h2
        phases.handover(
            mission_h2,
            craft_h2,
            prompt="Undock Phoebe 3.",
            until_absent=specs.PHOEBE_3_DESCENT,
            next_script="missions/orion_3/orion_3_phoebe.py",
        )
        self.assertEqual(seen_h2, ["missions/orion_3/orion_3_phoebe.py"])

    def test_separate_default_disposal_prompt_for_transfer_vs_lko_boosters(self) -> None:
        # Transfer + disposable upper stages (Kronos 1 S2, Atlas 2 S2) get Fine Tune / Kerbin Pe disposal cue.
        pod = _make_part("command-25-1")
        sm_tank = _make_part("hydrogen-25-2")
        for xfer_stage, marker_name in (
            (specs.KRONOS_1_S2, "cryoengine-vulture-1"),
            (specs.ATLAS_2_S2, "cryoengine-iguanodon-1"),
        ):
            with self.subTest(stage=xfer_stage.name):
                s2_marker = _make_part(marker_name)
                craft, mission, ctx = _make_craft(parts=[s2_marker, pod, sm_tank])
                seen_prompts: list[str] = []

                def _wait_sep(
                    prompt_text: str,
                    *,
                    next_script: str | None = None,
                    _c=ctx,
                    _buf=seen_prompts,
                ) -> None:
                    self.assertIsNone(next_script)
                    _buf.append(prompt_text)
                    _c.vessel.parts.all = [pod, sm_tank]

                mission.wait_for_player.side_effect = _wait_sep
                phases.separate(mission, craft, drop=xfer_stage, retain=specs.ATHENA_3_SM)

                self.assertEqual(len(seen_prompts), 1)
                prompt = seen_prompts[0]
                self.assertEqual(
                    prompt,
                    f"Separate {xfer_stage.name}, dispose it (target body -> MechJeb Fine Tune -15 km, "
                    "or retrograde to Kerbin Pe < 25 km), then focus Athena 3 SM.\n"
                    "Press Continue once clear.",
                )
                self.assertLessEqual(len(prompt.splitlines()), 2)
                self.assertLessEqual(len(prompt), 200)

        # Standard LKO boosters without TransferCapable keep the standard LKO prompt unchanged.
        for lko_stage, marker_name in (
            (specs.HYPERION_1_S2, "cryoengine-buzzard-1"),
            (specs.TITAN_2_S2, "nflv-drone-core-5-1"),
        ):
            with self.subTest(stage=lko_stage.name):
                m_part = _make_part(marker_name)
                c_lko, m_lko, ctx_lko = _make_craft(parts=[m_part, pod, sm_tank])
                lko_prompts: list[str] = []

                def _wait_lko(
                    text: str,
                    *,
                    next_script: str | None = None,
                    _c=ctx_lko,
                    _buf=lko_prompts,
                ) -> None:
                    self.assertIsNone(next_script)
                    _buf.append(text)
                    _c.vessel.parts.all = [pod, sm_tank]

                m_lko.wait_for_player.side_effect = _wait_lko
                phases.separate(m_lko, c_lko, drop=lko_stage, retain=specs.ATHENA_3_SM)
                self.assertEqual(
                    lko_prompts,
                    [f"Decouple {lko_stage.name} in orbit and focus Athena 3 SM.\nPress Continue once clear."],
                )

    def test_separate_explicit_deploy_list_overrides_deploy_retained(self) -> None:
        s2_marker = _make_part("cryoengine-iguanodon-1")
        probe = _make_part("probeStackSmall")
        desc_tank = _make_part("Rockomax8BW")
        sp_asc = SimpleNamespace(
            deployable=True,
            deployed=False,
            part=SimpleNamespace(parent=SimpleNamespace(name="Size1p5.Tank.01")),
        )
        ant_asc = SimpleNamespace(
            deployable=True,
            deployed=False,
            part=SimpleNamespace(parent=SimpleNamespace(name="Size1p5.Tank.01")),
        )
        craft, mission, ctx = _make_craft(
            parts=[s2_marker, probe, desc_tank],
            solar_panels=[sp_asc],
            antennas=[ant_asc],
        )

        def _wait(_prompt: str, *, next_script: str | None = None) -> None:
            ctx.vessel.parts.all = [probe, desc_tank]

        mission.wait_for_player.side_effect = _wait
        phases.separate(
            mission,
            craft,
            drop=specs.ATLAS_2_S2,
            retain=specs.ARES_3_DESCENT,
            passive=(specs.ARES_3_ASCENT,),
            deploy=(specs.ARES_3_DESCENT, specs.ARES_3_ASCENT),
        )
        self.assertTrue(sp_asc.deployed)
        self.assertTrue(ant_asc.deployed)


class TestFswPolishEdits(unittest.TestCase):
    def test_craft_shutdown_engines_filters(self) -> None:
        e1 = _make_engine("liquidEngine3.v2", parent_name="EnginePlate2", stage=2, active=True)
        e2 = _make_engine("liquidEngine3.v2", parent_name="EnginePlate1p5", stage=0, active=True)
        e3 = _make_engine("cryoengine-pavonis-1", parent_name="hydrogen-25-2", stage=1, active=True)
        craft, _, _ = _make_craft(engines=[e1, e2, e3])

        self.assertEqual(craft.shutdown_engines(part_name="liquidEngine3.v2", parent_name="EnginePlate2"), 1)
        self.assertFalse(e1.active)
        self.assertTrue(e2.active)
        self.assertTrue(e3.active)

        self.assertEqual(craft.shutdown_engines(stage=1), 1)
        self.assertFalse(e3.active)
        self.assertTrue(e2.active)

        self.assertEqual(craft.shutdown_engines(), 1)
        self.assertFalse(e2.active)

    def test_mission_accepts_optional_contract(self) -> None:
        contract = specs.MissionContract(
            craft="VAB/Athena 3 FT-1",
            stages=(*specs.TITAN_2, *specs.ATHENA_3),
            crew=(0, 0),
        )
        m = Mission("Contract Test", parse_cli=False, contract=contract)
        self.assertIs(m.contract, contract)

        mock_conn = MagicMock()
        mock_ctx = MagicMock()
        mock_ctx.vessel.name = "Athena 3 FT-1"
        mock_ctx.status_line.return_value = "Alt 0.1 km"
        mock_ctx.diagnostic_line.return_value = "DIAG"
        mock_log = MagicMock()
        m.dry_run = True
        with (
            patch("fsw.mission.setup_logging", return_value=(mock_log, Path("/tmp/test.log"))),
            patch("fsw.mission.connect", return_value=mock_conn),
            patch("fsw.mission.FlightContext", return_value=mock_ctx),
            patch("fsw.mission.teardown_logging"),
        ):
            with m as entered:
                self.assertIs(entered.contract, contract)

        logged_msgs = [call.args[0] for call in mock_log.info.call_args_list if call.args]
        self.assertTrue(any("Contract:" in msg for msg in logged_msgs), logged_msgs)

    def test_set_smart_ass_off_is_eva_safe(self) -> None:
        ctx = MagicMock()
        ctx.mj.smart_ass.update.side_effect = RuntimeError("System.InvalidOperationException: No MechJeb on EVA Kerbal")
        # mode="off" silently logs and returns without raising.
        maneuver.set_smart_ass(ctx, "off")

        # Other modes still propagate errors normally.
        with self.assertRaises(RuntimeError):
            maneuver.set_smart_ass(ctx, "prograde")

    def test_mission_wait_for_player_next_script_prompt_order(self) -> None:
        from fsw import log as fsw_log

        m = Mission("Prompt Test", parse_cli=False)
        m.log = fsw_log.get_logger("test_wait_for_player_next_script")

        with (
            patch("fsw.mission._drain_stdin"),
            patch("fsw.mission._wait_for_enter"),
            patch("fsw.mission.play_jingle"),
        ):
            with self.assertLogs(m.log, level="INFO") as cm_with:
                m.wait_for_player(
                    "Undock Phoebe 3.\nPress Continue.",
                    next_script="  missions/orion_3/orion_3_phoebe.py  ",
                )
            self.assertEqual(
                [(r.levelno, r.getMessage()) for r in cm_with.records],
                [
                    (fsw_log.PROMPT, "NEXT SCRIPT: missions/orion_3/orion_3_phoebe.py"),
                    (fsw_log.PROMPT, "PLAYER ACTION REQUIRED: Undock Phoebe 3.\nPress Continue."),
                ],
            )

            for empty_val in (None, "", "   "):
                with self.subTest(next_script=empty_val):
                    with self.assertLogs(m.log, level="INFO") as cm_none:
                        m.wait_for_player("Check panels.", next_script=empty_val)
                    self.assertEqual(
                        [(r.levelno, r.getMessage()) for r in cm_none.records],
                        [(fsw_log.PROMPT, "PLAYER ACTION REQUIRED: Check panels.")],
                    )


class TestVerifyContract(unittest.TestCase):
    def _build_kronos_orion_pad(
        self,
        *,
        situation: str = "pre_launch",
        include_phoebe: bool = False,
        payload_mass_t: float = 16.0,
        clamp_count: int = 4,
        s1_stage: int = 5,
        s2_stage: int = 4,
        current_stage: int = 6,
        crew_count: int = 4,
        cm_crew: tuple[str, ...] = ("Jeb", "Bill", "Bob", "Val"),
        phoebe_crew: tuple[str, ...] = (),
        crossfeed_paw_on: bool = False,
        crossfeed_attr_on: bool = False,
        mp: float = 160.0,
        ec: float = 4000.0,
        ec_max: float = 4000.0,
        include_les: bool = True,
        include_heatshield: bool = True,
        include_chutes: bool = True,
        include_s2_drone: bool = True,
        pitch_deg: float = 89.8,
        dry_run: bool = False,
        crew_range: tuple[int, int] = (4, 4),
        extra_lv_dv_ms: float = 0.0,
    ) -> tuple[Craft, specs.MissionContract]:
        pod = _make_part("command-25-1", crew=cm_crew, crew_capacity=4)
        parts = [pod]
        if include_heatshield:
            hs = _make_part("HeatShield2")
            parts.append(hs)
        else:
            hs = None
        if include_les:
            parts.append(_make_part("LaunchEscapeSystem", stage=0))
        if include_chutes:
            parts.append(_make_part("oops-prs-inline-125", stage=1))

        sm_dec = _make_part("Decoupler.2", stage=2, parent=hs or pod)
        parts.append(sm_dec)
        sm_eng = _make_engine("cryoengine-pavonis-1", parent_name="hydrogen-25-2", stage=3)

        s2_small = _make_part("Size3SmallTank")
        s2_dec = _make_part("EnginePlate3", stage=s2_stage, parent=s2_small)
        s2_eng = _make_engine("cryoengine-vulture-1", parent_name="EnginePlate3", stage=s2_stage)
        s1_eng = _make_engine("nflv-engine-ar1c-1", parent_name="Size3LargeTank", stage=s1_stage)
        parts.extend([s2_small, s2_dec, _make_part("service-tank-375"), _make_part("Size3MediumTank")])
        if include_s2_drone:
            parts.append(_make_part("restock-drone-core-375-1"))

        dp_mods = []
        if crossfeed_paw_on:
            dp_mods.append(
                SimpleNamespace(
                    name="ModuleDockingNode",
                    event_list=[SimpleNamespace(gui_name="Disable Crossfeed", active=True)],
                )
            )
        elif not crossfeed_attr_on:
            dp_mods.append(
                SimpleNamespace(
                    name="ModuleDockingNode",
                    event_list=[SimpleNamespace(gui_name="Enable Crossfeed", active=True)],
                )
            )
        dp_part = _make_part("dockingPort2", title="Clamp-O-Tron", modules=dp_mods, crossfeed=crossfeed_attr_on)
        parts.append(dp_part)
        docking_ports = [SimpleNamespace(part=dp_part, state=SimpleNamespace(name="ready"))]

        engines = [s1_eng, s2_eng, sm_eng]
        stages: list[specs.StageSpec] = [*specs.KRONOS_1, *specs.ATHENA_3]

        if include_phoebe:
            p_pod = _make_part("mk1-3pod", crew=phoebe_crew, crew_capacity=3)
            p_tank1 = _make_part("Size1p5.Tank.01")
            p_tank2 = _make_part("Size1p5.Tank.02")
            p_desc_tank = _make_part("Rockomax8BW")
            p_desc_plate = _make_part("EnginePlate2", stage=2, parent=p_desc_tank)
            p_asc_plate = _make_part("EnginePlate1p5", stage=1, parent=p_tank1)
            parts.extend([
                p_pod,
                p_tank1,
                p_tank2,
                p_desc_tank,
                p_desc_plate,
                p_asc_plate,
                _make_part("CargoStorageUnit"),
                _make_part("restock-leg-2-rigid"),
                _make_part("science.module"),
                _make_part("dockingPort2"),
            ])
            engines.append(_make_engine("liquidEngine3.v2", parent_name="EnginePlate2", stage=2))
            engines.append(_make_engine("liquidEngine3.v2", parent_name="EnginePlate1p5", stage=1))
            stages.extend(specs.PHOEBE_3)

        contract = specs.MissionContract(
            craft="VAB/Orion 3",
            stages=tuple(stages),
            crew=crew_range,
            extra_lv_dv_ms=extra_lv_dv_ms,
        )
        booster_t = specs.KRONOS_1_S1.wet_mass_t + specs.KRONOS_1_S2.wet_mass_t
        total_mass_t = booster_t + payload_mass_t + (0.1 * clamp_count)
        clamps = [_make_part("launchClamp1", stage=s1_stage) for _ in range(clamp_count)]

        craft, _, _ = _make_craft(
            situation=situation,
            parts=parts,
            engines=engines,
            docking_ports=docking_ports,
            launch_clamps=clamps,
            vessel_resources={"MonoPropellant": mp, "ElectricCharge": ec},
            vessel_resources_max={"MonoPropellant": 200.0, "ElectricCharge": ec_max},
            mass_t=total_mass_t,
            crew_count=crew_count,
            pitch_deg=pitch_deg,
            current_stage=current_stage,
            dry_run=dry_run,
            contract=contract,
        )
        return craft, contract

    def _build_titan_athena_pad(
        self,
        *,
        payload_mass_t: float = 16.7,
        allow_orbital_s1: bool = False,
    ) -> tuple[Craft, specs.MissionContract]:
        pod = _make_part("command-25-1")
        hs = _make_part("HeatShield2")
        upper_mount = _make_part("nflv-cluster-mount-upper-5-3")
        s2_dec = _make_part("nflv-decoupler-5-1", stage=6, parent=upper_mount)
        s1_eng = _make_engine("cryoengine-vesuvius-1", parent_name="nflv-cluster-mount-lower-5-4", stage=8)
        s2_eng = _make_engine("cryoengine-vesuvius-1", parent_name="nflv-cluster-mount-upper-5-3", stage=6)
        sm_eng = _make_engine("cryoengine-pavonis-1", parent_name="hydrogen-25-2", stage=3)
        parts = [
            pod,
            hs,
            _make_part("LaunchEscapeSystem", stage=0),
            _make_part("oops-prs-inline-125", stage=1),
            _make_part("Decoupler.2", stage=2, parent=hs),
            _make_part("nflv-fueltank-5-1"),
            _make_part("nflv-fueltank-5-4"),
            _make_part("Clydesdale", stage=8),
            _make_part("nflv-drone-core-5-1"),
            upper_mount,
            s2_dec,
        ]
        contract = specs.MissionContract(
            craft="VAB/Athena 3 FT-1",
            stages=(*specs.TITAN_2, *specs.ATHENA_3),
            crew=(0, 0),
            allow_orbital_s1=allow_orbital_s1,
        )
        booster_t = specs.TITAN_2_S1.wet_mass_t + specs.TITAN_2_S2.wet_mass_t
        clamps = [_make_part("launchClamp1", stage=8) for _ in range(4)]
        craft, _, _ = _make_craft(
            situation="pre_launch",
            parts=parts,
            engines=[s1_eng, s2_eng, sm_eng],
            launch_clamps=clamps,
            vessel_resources={"MonoPropellant": 100.0, "ElectricCharge": 4000.0},
            vessel_resources_max={"MonoPropellant": 100.0, "ElectricCharge": 4000.0},
            mass_t=booster_t + payload_mass_t + 0.4,
            crew_count=0,
            pitch_deg=90.0,
            current_stage=9,
            contract=contract,
        )
        return craft, contract

    def test_nominal_pad_go(self) -> None:
        craft, _ = self._build_kronos_orion_pad(include_phoebe=True, payload_mass_t=38.0)
        with patch("fsw.craft.stage_dv_ms", side_effect=lambda _ctx, total=False, **_kw: 6800.0 if total else 2150.0):
            issues = phases.verify_contract(craft)
        self.assertEqual(issues, [])

    def test_payload_too_heavy_caught(self) -> None:
        # Kronos 1 max_payload_t = 57.0 t; 62.0 t exceeds 57.5 t tolerance.
        craft, _ = self._build_kronos_orion_pad(payload_mass_t=62.0)
        with patch("fsw.craft.stage_dv_ms", side_effect=lambda _ctx, total=False, **_kw: 4100.0 if total else 1800.0):
            with self.assertRaises(MissionAbort) as cm:
                phases.verify_contract(craft)
        self.assertIn("exceeds Kronos 1 S1 max 57.0 t", str(cm.exception))

    def test_light_payload_and_high_s1_dv_pass_pad_and_wire_drop_unspent_s1(self) -> None:
        # Light payloads and high S1 dV no longer abort on the pad because ascent.py
        # guarantees suborbital S1 separation before circularization.
        craft_light, _ = self._build_titan_athena_pad(payload_mass_t=16.7, allow_orbital_s1=False)
        with patch("fsw.craft.stage_dv_ms", side_effect=lambda _ctx, total=False, **_kw: 7000.0 if total else 3900.0):
            self.assertEqual(phases.verify_contract(craft_light), [])

        # Multi-burn KER S1 (SRB + core) also passes without brittle S1 pad abort.
        craft_mb, _ = self._build_titan_athena_pad(payload_mass_t=90.0, allow_orbital_s1=False)
        craft_mb.ctx.conn.kerbal_engineer_redux.available = True
        craft_mb.ctx.conn.kerbal_engineer_redux.stages.return_value = [
            SimpleNamespace(number=8, delta_v=2253.0, total_delta_v=7067.0),
            SimpleNamespace(number=7, delta_v=1740.0, total_delta_v=4814.0),
            SimpleNamespace(number=6, delta_v=3074.0, total_delta_v=3074.0),
        ]
        with patch("fsw.craft.stage_dv_ms", side_effect=lambda _ctx, total=False, **_kw: 7067.0 if total else 2253.0):
            self.assertEqual(phases.verify_contract(craft_mb), [])

        # phases.liftoff forwards drop_unspent_s1=True by default, and False when allow_orbital_s1=True.
        with (
            patch("fsw.craft.stage_dv_ms", side_effect=lambda _ctx, total=False, **_kw: 7000.0 if total else 3900.0),
            patch("fsw.craft._launch_to_orbit", return_value=True) as mock_def,
        ):
            phases.liftoff(craft_light, "Kerbin", stages=specs.TITAN_2, alt_km=115.0)
        self.assertTrue(mock_def.call_args.args[1].drop_unspent_s1)

        craft_opt, _ = self._build_titan_athena_pad(payload_mass_t=16.7, allow_orbital_s1=True)
        with (
            patch("fsw.craft.stage_dv_ms", side_effect=lambda _ctx, total=False, **_kw: 7000.0 if total else 3900.0),
            patch("fsw.craft._launch_to_orbit", return_value=True) as mock_opt,
        ):
            phases.liftoff(craft_opt, "Kerbin", stages=specs.TITAN_2, alt_km=115.0)
        self.assertFalse(mock_opt.call_args.args[1].drop_unspent_s1)

    def test_merged_s1_s2_staging_caught(self) -> None:
        # Both S1 and S2 placed in stage 5 (classic subassembly merge bug).
        craft, _ = self._build_kronos_orion_pad(s1_stage=5, s2_stage=5, current_stage=6)
        with patch("fsw.craft.stage_dv_ms", side_effect=lambda _ctx, total=False, **_kw: 5000.0 if total else 2100.0):
            issues = phases.verify_contract(craft, abort_on_fail=False)
        self.assertTrue(any("appear merged in stage 5" in i for i in issues), issues)

        # S2 stop_stage >= current_stage also caught.
        craft_hi, _ = self._build_kronos_orion_pad(s1_stage=5, s2_stage=6, current_stage=6)
        with patch("fsw.craft.stage_dv_ms", side_effect=lambda _ctx, total=False, **_kw: 5000.0 if total else 2100.0):
            issues_hi = phases.verify_contract(craft_hi, abort_on_fail=False)
        self.assertTrue(any("stop_stage (6) >= current_stage (6)" in i for i in issues_hi), issues_hi)

    def test_short_ker_dv_caught(self) -> None:
        craft, _ = self._build_kronos_orion_pad(extra_lv_dv_ms=800.0)
        # Required = 3650 + 800 = 4450 m/s; KER reports 3900 m/s.
        with patch("fsw.craft.stage_dv_ms", side_effect=lambda _ctx, total=False, **_kw: 3900.0 if total else 2100.0):
            issues = phases.verify_contract(craft, abort_on_fail=False)
        self.assertTrue(any("Total KER dV 3900 m/s below required 4450 m/s" in i for i in issues), issues)

    def test_stock_vacuum_dv_preferred_over_ker_in_atmosphere_and_fallback_in_vacuum(self) -> None:
        # 1. Kerbin pad: KER reports choked sea-level 3148 m/s, stock vacuum reports 6635 m/s >= 4300 -> PASSES.
        craft_go, _ = self._build_kronos_orion_pad(
            include_phoebe=True,
            payload_mass_t=38.0,
            crew_count=0,
            cm_crew=(),
            crew_range=(0, 0),
            extra_lv_dv_ms=650.0,
        )
        craft_go.vessel.orbit.body.has_atmosphere = True
        craft_go.vessel.vacuum_delta_v = 6635.0
        with patch("fsw.craft.stage_dv_ms", side_effect=lambda _ctx, total=False, **_kw: 3148.0 if total else 2050.0):
            self.assertEqual(phases.verify_contract(craft_go), [])

        # 2. Kerbin pad: KER inflates parallel SRB+liquid to 5400 m/s (>= 4300), but stock vacuum is 3950 m/s (< 4300).
        #    Must prefer stock_vac_dv over inflated ker_rem_dv and FAIL!
        craft_short, _ = self._build_kronos_orion_pad(
            include_phoebe=True,
            payload_mass_t=38.0,
            crew_count=0,
            cm_crew=(),
            crew_range=(0, 0),
            extra_lv_dv_ms=650.0,
        )
        craft_short.vessel.orbit.body.has_atmosphere = True
        craft_short.vessel.vacuum_delta_v = 3950.0
        with patch("fsw.craft.stage_dv_ms", side_effect=lambda _ctx, total=False, **_kw: 5400.0 if total else 3400.0):
            issues_short = phases.verify_contract(craft_short, abort_on_fail=False)
        self.assertTrue(any("Total Vac dV 3950 m/s below required 4300 m/s" in i for i in issues_short), issues_short)

        # 3. Vacuum body: ignores stock_vac_dv and uses KER directly.
        craft_vac, _ = self._build_kronos_orion_pad(
            include_phoebe=True,
            payload_mass_t=38.0,
            crew_count=0,
            cm_crew=(),
            crew_range=(0, 0),
            extra_lv_dv_ms=650.0,
        )
        craft_vac.vessel.orbit.body.has_atmosphere = False
        craft_vac.vessel.vacuum_delta_v = 6600.0
        with patch("fsw.craft.stage_dv_ms", side_effect=lambda _ctx, total=False, **_kw: 3900.0 if total else 2050.0):
            issues_vac = phases.verify_contract(craft_vac, abort_on_fail=False)
        self.assertTrue(any("Total KER dV 3900 m/s below required 4300 m/s" in i for i in issues_vac), issues_vac)

    def test_wrong_crew_count_and_passenger_pod_seating_caught(self) -> None:
        # Total crew = 2 when contract requires (4, 4).
        craft_short, _ = self._build_kronos_orion_pad(crew_count=2, cm_crew=("Jeb", "Bill"), crew_range=(4, 4))
        with patch("fsw.craft.stage_dv_ms", side_effect=lambda _ctx, total=False, **_kw: 6800.0 if total else 2100.0):
            issues_short = phases.verify_contract(craft_short, abort_on_fail=False)
        self.assertTrue(any("Crew count 2 outside contract range [4, 4]" in i for i in issues_short), issues_short)

        # Total crew = 4 (passes count check), but 1 crew accidentally seated in Phoebe 3 mk1-3pod!
        craft_pax, _ = self._build_kronos_orion_pad(
            include_phoebe=True,
            payload_mass_t=38.0,
            crew_count=4,
            cm_crew=("Jeb", "Bill", "Bob"),
            phoebe_crew=("Val",),
            crew_range=(4, 4),
        )
        with patch("fsw.craft.stage_dv_ms", side_effect=lambda _ctx, total=False, **_kw: 6800.0 if total else 2100.0):
            issues_pax = phases.verify_contract(craft_pax, abort_on_fail=False)
        self.assertTrue(any("Unexpected crew (1) seated in passenger stage 'Phoebe 3" in i for i in issues_pax), issues_pax)

    def test_docking_crossfeed_on_caught(self) -> None:
        # 1. ModuleDockingNode PAW "Disable Crossfeed" active -> caught.
        craft_paw, _ = self._build_kronos_orion_pad(crossfeed_paw_on=True)
        with patch("fsw.craft.stage_dv_ms", side_effect=lambda _ctx, total=False, **_kw: 6800.0 if total else 2100.0):
            issues_paw = phases.verify_contract(craft_paw, abort_on_fail=False)
        self.assertTrue(any("crossfeed ENABLED" in i for i in issues_paw), issues_paw)

        # 2. Fallback Part.crossfeed=True when PAW events absent -> caught.
        craft_attr, _ = self._build_kronos_orion_pad(crossfeed_attr_on=True)
        with patch("fsw.craft.stage_dv_ms", side_effect=lambda _ctx, total=False, **_kw: 6800.0 if total else 2100.0):
            issues_attr = phases.verify_contract(craft_attr, abort_on_fail=False)
        self.assertTrue(any("crossfeed ENABLED" in i for i in issues_attr), issues_attr)

    def test_resources_safety_hardware_and_upright_attitude_caught(self) -> None:
        craft, _ = self._build_kronos_orion_pad(
            mp=0.0,
            ec=2000.0,
            ec_max=4000.0,
            include_les=False,
            include_heatshield=False,
            include_chutes=False,
            include_s2_drone=False,
            pitch_deg=12.0,
        )
        with patch("fsw.craft.stage_dv_ms", side_effect=lambda _ctx, total=False, **_kw: 6800.0 if total else 2100.0):
            issues = phases.verify_contract(craft, abort_on_fail=False)

        self.assertTrue(any("MonoPropellant is empty" in i for i in issues), issues)
        self.assertTrue(any("ElectricCharge 2000/4000 (50%)" in i for i in issues), issues)
        self.assertTrue(any("missing declared LES part 'LaunchEscapeSystem'" in i for i in issues), issues)
        self.assertTrue(any("missing declared heat shield 'HeatShield2'" in i for i in issues), issues)
        self.assertTrue(any("missing declared chute part 'oops-prs-inline-125'" in i for i in issues), issues)
        self.assertTrue(any("missing control part 'restock-drone-core-375-1'" in i for i in issues), issues)
        self.assertTrue(any("not upright (pitch 12.0 deg < 60.0 deg)" in i for i in issues), issues)

    def test_in_flight_resume_skips_pad_checks_and_dry_run_never_aborts(self) -> None:
        # In-flight (--from resume) skips pad-only checks cleanly even when S1/S2 are already staged away.
        craft_orb, _ = self._build_kronos_orion_pad(
            situation="orbiting",
            include_s2_drone=False,
            include_les=False,
            mp=0.0,
            pitch_deg=-20.0,
        )
        self.assertEqual(phases.verify_contract(craft_orb), [])

        # --dry-run logs full checklist and returns all issues WITHOUT raising MissionAbort.
        craft_dry, _ = self._build_kronos_orion_pad(
            dry_run=True,
            mp=0.0,
            include_les=False,
            pitch_deg=5.0,
        )
        with patch("fsw.craft.stage_dv_ms", side_effect=lambda _ctx, total=False, **_kw: 6800.0 if total else 2100.0):
            dry_issues = phases.verify_contract(craft_dry, abort_on_fail=True)
        self.assertGreaterEqual(len(dry_issues), 3)

    def test_liftoff_hooks_verify_contract_and_ssto_allows_horizontal_pitch(self) -> None:
        # Bad rocket on pad aborts inside liftoff() before launch_to_orbit() is ever called.
        craft_bad, _ = self._build_kronos_orion_pad(mp=0.0)
        with (
            patch("fsw.craft.stage_dv_ms", side_effect=lambda _ctx, total=False, **_kw: 6800.0 if total else 2100.0),
            patch.object(craft_bad, "launch_to_orbit") as m_launch,
        ):
            with self.assertRaises(MissionAbort):
                phases.liftoff(craft_bad, "Kerbin", stages=specs.KRONOS_1, payload=specs.ATHENA_3)
        m_launch.assert_not_called()

        # SSTO on runway with pitch=0.0 deg passes pad preflight cleanly.
        ssto_contract = specs.MissionContract(craft="SPH/Helios 2", stages=(specs.HELIOS_2,), crew=(0, 4))
        ssto_parts = [
            _make_part("mk4cockpit-1"),
            _make_part("mk4drone-1"),
            _make_part("mk4nose-docking"),
            _make_part("mk4cargo-2"),
            _make_part("oops-prs-radial-2"),
        ]
        ssto_eng = _make_engine("nfa-multimodal-25-2", stage=1)
        craft_ssto, _, _ = _make_craft(
            situation="pre_launch",
            parts=ssto_parts,
            engines=[ssto_eng],
            vessel_resources={"MonoPropellant": 600.0, "ElectricCharge": 4500.0},
            vessel_resources_max={"MonoPropellant": 600.0, "ElectricCharge": 4500.0},
            mass_t=214.22,
            crew_count=0,
            pitch_deg=0.0,
            current_stage=2,
            contract=ssto_contract,
        )
        self.assertEqual(phases.verify_contract(craft_ssto), [])

    def test_verify_contract_allows_crew_in_cargo_reentry_capsule_on_ssto(self) -> None:
        m1_contract = specs.MissionContract(
            craft="SPH/Helios 2 M1",
            stages=(specs.HELIOS_2, specs.M1_PAYLOAD_1, specs.M1_PAYLOAD_2_SM, specs.M1_PAYLOAD_2_CAPSULE),
            crew=(2, 5),
        )
        parts = [
            _make_part("mk4cockpit-1", crew=["Jeb"]),
            _make_part("mk4drone-1"),
            _make_part("mk4nose-docking"),
            _make_part("mk4cargo-2"),
            _make_part("oops-prs-radial-2"),
            _make_part("HECS2.ProbeCore"),
            _make_part("science.module"),
            _make_part("mk1pod.v2", crew=["Bill"]),
            _make_part("probeStackSmall"),
            _make_part("HeatShield1"),
            _make_part("Decoupler.1"),
            _make_part("oops-prs-inline-125"),
            _make_part("fuelTank.long"),
            _make_part("cargoContainer"),
        ]
        engines = [
            _make_engine("nfa-multimodal-25-2", stage=5),
            _make_engine("liquidEngineMini.v2", stage=3),
            _make_engine("liquidEngine3.v2", stage=2),
        ]
        craft_m1, _, _ = _make_craft(
            situation="pre_launch",
            parts=parts,
            engines=engines,
            vessel_resources={"MonoPropellant": 1750.0, "ElectricCharge": 9850.0},
            vessel_resources_max={"MonoPropellant": 1750.0, "ElectricCharge": 9850.0},
            mass_t=225.54,
            crew_count=2,
            pitch_deg=0.0,
            current_stage=6,
            contract=m1_contract,
        )
        self.assertEqual(phases.verify_contract(craft_m1), [])

    def test_match_orbit_nodal_transfer_near_ap_circularize_and_lpe_shaping(self) -> None:
        parts = [_make_part("HECS2.ProbeCore"), _make_part("science.module")]
        eng = _make_engine("liquidEngineMini.v2", stage=0)
        craft, _, _ = _make_craft(parts=parts, engines=[eng], body_name="Kerbin")
        vessel = craft.vessel
        vessel.orbit.body.equatorial_radius = 600_000.0
        vessel.orbit.apoapsis_altitude = 100_000.0
        vessel.orbit.periapsis_altitude = 100_000.0
        vessel.orbit.inclination = math.radians(0.1)
        vessel.orbit.longitude_of_ascending_node = 0.0
        vessel.orbit.argument_of_periapsis = 0.0
        vessel.orbit.true_anomaly = math.radians(10.0)
        vessel.orbit.period = 1958.0
        vessel.orbit.eccentricity = 0.001
        flight_state = SimpleNamespace(mean_altitude=100_000.0)
        vessel.flight.return_value = flight_state

        calls: list[tuple] = []

        def _chg_ap(alt_km, at="periapsis", lead_time=30.0, **kw):
            calls.append(("ap", round(alt_km, 1), at, round(lead_time, 1), kw.get("avoid_obstruction")))
            vessel.orbit.apoapsis_altitude = alt_km * 1000.0
            if alt_km > 49_000.0:
                vessel.orbit.eccentricity = 0.042
            return Ok()

        def _chg_inc(inc_deg, at="eq_highest_ad", **kw):
            calls.append(("inc", round(inc_deg, 2), at, round(kw.get("target_lan_deg") or 0.0, 2)))
            vessel.orbit.inclination = math.radians(inc_deg)
            # Simulate finishing plane flip right near apoapsis -> next Pe raise must burn immediately (x_from_now).
            flight_state.mean_altitude = 47_500_000.0
            return Ok()

        def _circ(at="periapsis", lead_time=30.0, **kw):
            calls.append(("circ", at, round(lead_time, 1)))
            vessel.orbit.periapsis_altitude = 47_550_000.0
            vessel.orbit.eccentricity = 0.001
            vessel.orbit.period = 1_119_000.0
            vessel.orbit.argument_of_periapsis = math.radians(180.0)
            vessel.orbit.true_anomaly = 0.0
            return Ok()

        def _chg_pe(alt_km, at="apoapsis", lead_time=30.0, **kw):
            calls.append(("pe", round(alt_km, 1), at, round(lead_time, 1)))
            vessel.orbit.periapsis_altitude = alt_km * 1000.0
            vessel.orbit.eccentricity = 0.02
            return Ok()

        with (
            patch.object(craft, "change_apoapsis", side_effect=_chg_ap),
            patch.object(craft, "change_inclination", side_effect=_chg_inc),
            patch.object(craft, "circularize", side_effect=_circ),
            patch.object(craft, "change_periapsis", side_effect=_chg_pe),
        ):
            phases.match_orbit(
                craft,
                actor=specs.M1_PAYLOAD_1,
                pe_km=46_289.0,
                ap_km=50_413.3,
                inc_deg=156.207,
                lan_deg=71.114,
                lpe_deg=108.832,
                max_transfer_dv_ms=1150.0,
                max_flip_dv_ms=350.0,
                max_shape_dv_ms=120.0,
            )

        # 1. Nodal Ap raise to ~47,608.5 km with avoid_obstruction=True
        self.assertEqual(calls[0][0], "ap")
        self.assertAlmostEqual(calls[0][1], 47_608.5, delta=1.0)
        self.assertEqual(calls[0][2], "x_from_now")
        self.assertTrue(calls[0][4])
        # 2. Inclination flip at apoapsis with target_lan_deg=71.11
        self.assertEqual(calls[1], ("inc", 156.21, "apoapsis", 71.11))
        # 3. Circularize burned immediately (x_from_now, 60 s) because vessel is near apoapsis!
        self.assertEqual(calls[2], ("circ", "x_from_now", 60.0))
        # 4. Pe shaping at u = 288.83 deg -> Ap shaping to 50,413.3 km at periapsis
        self.assertEqual(calls[3][0], "pe")
        self.assertAlmostEqual(calls[3][1], 46_289.0, delta=0.5)
        self.assertEqual(calls[3][2], "x_from_now")
        self.assertEqual(calls[4][:3], ("ap", 50_413.3, "periapsis"))

        # Resume case: if far from apoapsis after flip, circularize falls back to at='apoapsis'.
        calls.clear()
        vessel.orbit.apoapsis_altitude = 47_609_000.0
        vessel.orbit.periapsis_altitude = 100_000.0
        vessel.orbit.inclination = math.radians(156.2)
        flight_state.mean_altitude = 10_000_000.0
        with (
            patch.object(craft, "change_apoapsis", side_effect=_chg_ap),
            patch.object(craft, "change_inclination", side_effect=_chg_inc),
            patch.object(craft, "circularize", side_effect=_circ),
            patch.object(craft, "change_periapsis", side_effect=_chg_pe),
        ):
            phases.match_orbit(
                craft,
                actor=specs.M1_PAYLOAD_1,
                pe_km=46_289.0,
                ap_km=50_413.3,
                inc_deg=156.207,
                lan_deg=71.114,
                lpe_deg=108.832,
            )
        self.assertEqual(calls[0], ("circ", "apoapsis", 60.0))

    def test_titan2_recoverable_is_solo_separate_burnoff_deorbit_and_reenter(self) -> None:
        s2_core = _make_part("nflv-drone-core-5-1")
        s2_mount = _make_part("nflv-cluster-mount-upper-5-3")
        s2_alr = _make_part("oops-alr-500")
        s2_airbrake = _make_part("airbrake1")
        s2_airbrake.control_surface = SimpleNamespace(deployed=True)
        s2_eng = _make_engine("cryoengine-vesuvius-1", parent_name="nflv-cluster-mount-upper-5-3", stage=2, active=True)
        s2_eng.part.parent = s2_mount
        olympus_hub = _make_part("sspx-hub-25-1")
        olympus_core = _make_part("sspx-core-375-1")
        ev_disable = MagicMock(gui_name="Disable Crossfeed", active=True)
        internal_dp = SimpleNamespace(
            state=SimpleNamespace(name="ready"),
            part=_make_part(
                "dockingPortLarge",
                title="Clamp-O-Tron Sr.",
                modules=[SimpleNamespace(name="ModuleDockingNode", event_list=[ev_disable])],
            ),
        )

        # 1. Solo Titan 2 S2 with oops-alr-500 passes is_solo (does not collide with PROMETHEUS_1),
        #    while PROMETHEUS_1 (cryoengine-fuji-1) and forbidden OLYMPUS_M03_M02 are rejected.
        craft_solo, _, _ = _make_craft(parts=[s2_core, s2_mount, s2_alr, s2_airbrake], engines=[s2_eng])
        self.assertTrue(phases.is_solo(craft_solo, (specs.TITAN_2_S2,), forbid=(specs.OLYMPUS_M03_M02,)))

        craft_prom, _, _ = _make_craft(parts=[s2_core, s2_mount, s2_alr, _make_part("cryoengine-fuji-1")])
        self.assertFalse(phases.is_solo(craft_prom, (specs.TITAN_2_S2,)))

        # Solo Kronos 2 S2 (4x Poodle) must pass is_solo, while attached OLYMPUS_CRV6 fails is_solo;
        # stages carrying an engine_part shared with another stage's marker_parts also pass is_solo.
        k2_parts = [_make_part("restock-drone-core-375-1"), _make_part("oops-alr-375"), _make_part("Size3SmallTank"), _make_part("liquidEngine2-2.v2")]
        craft_k2_solo, _, _ = _make_craft(parts=k2_parts)
        self.assertTrue(phases.is_solo(craft_k2_solo, (specs.KRONOS_2_S2,), forbid=(specs.OLYMPUS_CRV6,)))
        craft_k2_crv, _, _ = _make_craft(parts=[*k2_parts, _make_part("command-mk4-1")])
        self.assertFalse(phases.is_solo(craft_k2_crv, (specs.KRONOS_2_S2,), forbid=(specs.OLYMPUS_CRV6,)))

        # 2. phases.separate(drop=OLYMPUS_M03_M02, retain=TITAN_2_S2) safes S2 Vesuvius engines during pause,
        #    never touches internal Olympus crossfeed while attached, and re-arms S2 only after separation.
        craft_sep, mission_sep, ctx_sep = _make_craft(
            parts=[s2_core, s2_mount, s2_alr, olympus_hub, olympus_core],
            engines=[s2_eng],
            docking_ports=[internal_dp],
        )
        seen_active_during_wait: list[bool] = []

        def _wait_release(_prompt: str, *, next_script: str | None = None) -> None:
            seen_active_during_wait.append(s2_eng.active)
            ev_disable.trigger.assert_not_called()
            # Simulate operator decoupling Olympus M03+M02 (its internal ports leave with Olympus).
            ctx_sep.vessel.parts.all = [s2_core, s2_mount, s2_alr, s2_eng.part]
            ctx_sep.vessel.parts.docking_ports = []

        mission_sep.wait_for_player.side_effect = _wait_release
        phases.separate(
            mission_sep,
            craft_sep,
            drop=specs.OLYMPUS_M03_M02,
            retain=specs.TITAN_2_S2,
            prompt="Decouple Olympus Core Hub's bottom docking port.\nPress Continue once clear.",
        )
        self.assertEqual(seen_active_during_wait, [False])
        self.assertTrue(s2_eng.active)
        ev_disable.trigger.assert_not_called()

        # 3. phases.deorbit for RecoverableCapable enables RCS, settles KER, runs excess burnoff (> 320 m/s)
        #    with >= 150 s outbound lead time, runs KSC deorbit, and shuts down engines.
        craft_deo, _, ctx_deo = _make_craft(
            pe_m=150_000.0,
            ap_m=150_000.0,
            parts=[s2_core, s2_mount, s2_alr, s2_airbrake],
            engines=[s2_eng],
        )
        ctx_deo.vessel.orbit.speed = 2170.0
        ctx_deo.vessel.control.rcs = False
        # First KER read returns 0 (cold engine settle retry), second returns 1800, post-burnoff returns 220.
        dv_seq = iter([0.0, 1800.0, 220.0])

        def _drop_pe(**_kw):
            ctx_deo.vessel.orbit.periapsis_altitude = 35_000.0
            return Ok("deorbited")

        with (
            patch("fsw.phases.time.sleep", return_value=None) as m_sleep,
            patch("fsw.phases.stage_dv_ms", side_effect=lambda *_a, **_kw: next(dv_seq)),
            patch.object(craft_deo, "change_inclination", return_value=Ok("burnoff")) as m_inc,
            patch.object(craft_deo, "deorbit_to_ksc", side_effect=_drop_pe) as m_deo,
        ):
            phases.deorbit(craft_deo, "Kerbin", actor=specs.TITAN_2_S2, forbid=(specs.OLYMPUS_M03_M02,))

        self.assertTrue(ctx_deo.vessel.control.rcs)
        self.assertGreaterEqual(m_sleep.call_count, 2)
        self.assertEqual(m_inc.call_count, 2)
        self.assertEqual(m_inc.call_args_list[0].kwargs["at"], "x_from_now")
        self.assertGreaterEqual(m_inc.call_args_list[0].kwargs["lead_time"], 150.0)
        self.assertEqual(m_inc.call_args_list[1].args[0], 0.0)
        self.assertEqual(m_inc.call_args_list[1].kwargs["at"], "eq_nearest_ad")
        m_deo.assert_called_once_with(
            pe_km=35.0,
            target_lon=-73.8,
            sm_sep_bias_deg=0.0,
            profile="capsule",
            daylight=True,
        )
        self.assertFalse(s2_eng.active)

        # 3b. Mid-burnoff resume (inc > 2 deg): flattens first when >= 150 m/s remains; skips flatten when tight.
        craft_res_ok, _, ctx_res_ok = _make_craft(
            pe_m=150_000.0,
            ap_m=150_000.0,
            inc_deg=20.0,
            parts=[s2_core, s2_mount, s2_alr],
            engines=[s2_eng],
        )
        ctx_res_ok.vessel.orbit.speed = 2170.0
        # 20 deg flatten costs ~754 m/s; 1000 - 754 = 246 >= 150 m/s -> flattens first, then goes to deorbit!
        res_ok_dvs = iter([1000.0, 240.0])

        def _drop_pe_res_ok(**_kw):
            ctx_res_ok.vessel.orbit.periapsis_altitude = 35_000.0
            return Ok("deorbited")

        with (
            patch("fsw.phases.time.sleep", return_value=None),
            patch("fsw.phases.stage_dv_ms", side_effect=lambda *_a, **_kw: next(res_ok_dvs)),
            patch.object(craft_res_ok, "change_inclination", return_value=Ok("flat")) as m_flat_ok,
            patch.object(craft_res_ok, "deorbit_to_ksc", side_effect=_drop_pe_res_ok) as m_deo_ok,
        ):
            phases.deorbit(craft_res_ok, "Kerbin", actor=specs.TITAN_2_S2)
        m_flat_ok.assert_called_once_with(0.0, at="eq_nearest_ad")
        m_deo_ok.assert_called_once()

        craft_res_low, _, ctx_res_low = _make_craft(
            pe_m=150_000.0,
            ap_m=150_000.0,
            inc_deg=20.0,
            parts=[s2_core, s2_mount, s2_alr],
            engines=[s2_eng],
        )
        ctx_res_low.vessel.orbit.speed = 2170.0
        # 20 deg flatten costs ~754 m/s; 850 - 754 = 96 < 150 m/s -> skips flatten, goes straight to deorbit!
        def _drop_pe_res_low(**_kw):
            ctx_res_low.vessel.orbit.periapsis_altitude = 35_000.0
            return Ok("deorbited")

        with (
            patch("fsw.phases.time.sleep", return_value=None),
            patch("fsw.phases.stage_dv_ms", return_value=850.0),
            patch.object(craft_res_low, "change_inclination", return_value=Ok("flat")) as m_flat_low,
            patch.object(craft_res_low, "deorbit_to_ksc", side_effect=_drop_pe_res_low) as m_deo_low,
        ):
            phases.deorbit(craft_res_low, "Kerbin", actor=specs.TITAN_2_S2)
        m_flat_low.assert_not_called()
        m_deo_low.assert_called_once()

        # 3c. Pe guard between burnoff legs aborts if outbound leg drops Pe into atmosphere (return leg never fires).
        craft_pe_drop, _, ctx_pe_drop = _make_craft(
            pe_m=150_000.0,
            ap_m=150_000.0,
            parts=[s2_core, s2_mount, s2_alr],
            engines=[s2_eng],
        )
        ctx_pe_drop.vessel.orbit.speed = 2170.0

        def _outbound_drops_pe(*_a, **_kw):
            ctx_pe_drop.vessel.orbit.periapsis_altitude = 65_000.0
            return Ok("dropped")

        with (
            patch("fsw.phases.time.sleep", return_value=None),
            patch("fsw.phases.stage_dv_ms", return_value=1800.0),
            patch.object(craft_pe_drop, "change_inclination", side_effect=_outbound_drops_pe) as m_inc_drop,
            patch.object(craft_pe_drop, "deorbit_to_ksc") as m_deo_drop,
        ):
            with self.assertRaises(MissionAbort):
                phases.deorbit(craft_pe_drop, "Kerbin", actor=specs.TITAN_2_S2)
        self.assertEqual(m_inc_drop.call_count, 1)
        m_deo_drop.assert_not_called()

        # 3d. is_solo(ATHENA_3_SM) does NOT mask ATHENA_3_CM; separate() re-prompts when retain is missing;
        #     TITAN_2_S2.deploy_parent_parts includes nflv-cargo-tube-5-1.
        self.assertIn("nflv-cargo-tube-5-1", specs.TITAN_2_S2.deploy_parent_parts)
        craft_sm_cm, _, _ = _make_craft(
            parts=[_make_part("hydrogen-25-2"), _make_part("command-25-1"), _make_part("HeatShield2")]
        )
        self.assertFalse(phases.is_solo(craft_sm_cm, (specs.ATHENA_3_SM,)))

        craft_wrong_focus, mission_wf, ctx_wf = _make_craft(
            parts=[s2_core, s2_mount, olympus_hub],
            engines=[s2_eng],
        )
        wf_calls = {"n": 0}

        def _wait_wf(_prompt: str, *, next_script: str | None = None) -> None:
            wf_calls["n"] += 1
            if wf_calls["n"] == 1:
                # Decoupled drop, but accidentally focused stray debris (retain missing!) -> must re-prompt.
                ctx_wf.vessel.parts.all = [_make_part("nflv-fairing-5-1")]
            else:
                # Focused solo Titan 2 S2 -> exits cleanly.
                ctx_wf.vessel.parts.all = [s2_core, s2_mount]

        mission_wf.wait_for_player.side_effect = _wait_wf
        phases.separate(mission_wf, craft_wrong_focus, drop=specs.OLYMPUS_M03_M02, retain=specs.TITAN_2_S2)
        self.assertEqual(wf_calls["n"], 2)

        # Deorbit aborts if Olympus M03+M02 is still attached.
        craft_bad_deo, _, _ = _make_craft(
            pe_m=150_000.0,
            parts=[s2_core, s2_mount, s2_alr, olympus_hub],
            engines=[s2_eng],
        )
        with self.assertRaises(MissionAbort):
            phases.deorbit(craft_bad_deo, "Kerbin", actor=specs.TITAN_2_S2, forbid=(specs.OLYMPUS_M03_M02,))

        # 4. phases.reenter for RecoverableCapable safes engines, stows airbrakes/panels/antennas,
        #    warps to 75 km, arms SAS Retrograde + RCS, and calls reenter_and_land(..., deploy_legs=True).
        s2_eng.active = True
        s2_airbrake.control_surface.deployed = True
        craft_re, _, ctx_re = _make_craft(
            pe_m=35_000.0,
            ap_m=150_000.0,
            parts=[s2_core, s2_mount, s2_alr, s2_airbrake],
            engines=[s2_eng],
        )
        ctx_re.vessel.control.brakes = True
        ctx_re.vessel.control.rcs = False
        rcs_at_sas: list[bool] = []
        with (
            patch.object(craft_re, "stow_payload") as m_stow,
            patch.object(
                craft_re,
                "lock_sas_retrograde",
                side_effect=lambda **_kw: rcs_at_sas.append(bool(ctx_re.vessel.control.rcs)),
            ) as m_sas,
            patch.object(craft_re, "warp_to_altitude") as m_warp,
            patch.object(craft_re, "reenter_and_land", return_value=Ok("landed")) as m_land,
        ):
            phases.reenter(craft_re, "Kerbin", actor=specs.TITAN_2_S2, forbid=(specs.OLYMPUS_M03_M02,))

        self.assertFalse(s2_eng.active)
        self.assertFalse(ctx_re.vessel.control.brakes)
        self.assertFalse(s2_airbrake.control_surface.deployed)
        self.assertTrue(ctx_re.vessel.control.rcs)
        self.assertEqual(rcs_at_sas, [True, True])
        m_stow.assert_called_once_with(retract_panels=True, retract_antennas=True, close_bays=True)
        self.assertEqual(m_sas.call_count, 2)
        m_warp.assert_called_once_with(75.0, falling=True)
        assert specs.TITAN_2_S2.recoverable is not None
        assert specs.KRONOS_2_S2.recoverable is not None
        self.assertEqual(specs.RecoverableCapable().deorbit_burnoff_dv_ms, 400.0)
        self.assertEqual(specs.RecoverableCapable().deorbit_east_bias_deg, 0.8)
        self.assertEqual(specs.TITAN_2_S2.recoverable.deorbit_burnoff_dv_ms, 400.0)
        self.assertEqual(specs.TITAN_2_S2.recoverable.deorbit_east_bias_deg, 0.8)
        self.assertEqual(specs.TITAN_2_S2.recoverable.propulsive_trim_max_dv_ms, 200.0)
        self.assertEqual(specs.KRONOS_2_S2.recoverable.deorbit_burnoff_dv_ms, 400.0)
        self.assertEqual(specs.KRONOS_2_S2.recoverable.deorbit_east_bias_deg, 0.8)
        self.assertEqual(specs.KRONOS_2_S2.recoverable.propulsive_trim_max_dv_ms, 50.0)

        m_land.assert_called_once_with(
            arm_chutes_alt_km=5.0,
            deploy_legs=True,
            target_lat=-0.05,
            target_lon=-74.6,
            airbrake_part="airbrake1",
            propulsive_trim_max_dv_ms=200.0,
            lift_sign=1.0,
        )

        # Kronos 2 S2 deorbit aims +0.8 deg east (-73.8) while reenter targets KSC (-74.6) with 50 m/s trim cap.
        k2_core = _make_part("restock-drone-core-375-1")
        k2_alr = _make_part("oops-alr-375")
        k2_tank = _make_part("Size3SmallTank")
        k2_eng = _make_engine("liquidEngine2-2.v2", parent_name="EnginePlate3", active=True)
        craft_k2_deo, _, ctx_k2_deo = _make_craft(
            pe_m=150_000.0,
            ap_m=150_000.0,
            parts=[k2_core, k2_alr, k2_tank],
            engines=[k2_eng],
        )
        ctx_k2_deo.vessel.orbit.speed = 2170.0

        def _drop_pe_k2(**_kw):
            ctx_k2_deo.vessel.orbit.periapsis_altitude = 35_000.0
            return Ok("deorbited")

        with (
            patch("fsw.phases.time.sleep", return_value=None),
            patch("fsw.phases.stage_dv_ms", return_value=300.0),
            patch.object(craft_k2_deo, "deorbit_to_ksc", side_effect=_drop_pe_k2) as m_k2_deo,
        ):
            phases.deorbit(craft_k2_deo, "Kerbin", actor=specs.KRONOS_2_S2)
        m_k2_deo.assert_called_once_with(
            pe_km=35.0,
            target_lon=-73.8,
            sm_sep_bias_deg=0.0,
            profile="capsule",
            daylight=True,
        )

        craft_k2, _, _ = _make_craft(
            pe_m=35_000.0,
            ap_m=150_000.0,
            parts=[k2_core, k2_alr, k2_tank],
            engines=[k2_eng],
        )
        with (
            patch.object(craft_k2, "stow_payload"),
            patch.object(craft_k2, "lock_sas_retrograde"),
            patch.object(craft_k2, "warp_to_altitude"),
            patch.object(craft_k2, "reenter_and_land", return_value=Ok("landed")) as m_k2_land,
        ):
            phases.reenter(craft_k2, "Kerbin", actor=specs.KRONOS_2_S2)
        m_k2_land.assert_called_once_with(
            arm_chutes_alt_km=5.0,
            deploy_legs=True,
            target_lat=-0.05,
            target_lon=-74.6,
            airbrake_part="airbrake1",
            propulsive_trim_max_dv_ms=50.0,
            lift_sign=1.0,
        )

        # Reenter aborts if still orbital or if Olympus M03+M02 is attached.
        craft_orb_re, _, _ = _make_craft(pe_m=150_000.0, parts=[s2_core, s2_mount, s2_alr])
        with self.assertRaises(MissionAbort):
            phases.reenter(craft_orb_re, "Kerbin", actor=specs.TITAN_2_S2, forbid=(specs.OLYMPUS_M03_M02,))

        craft_att_re, _, _ = _make_craft(pe_m=35_000.0, parts=[s2_core, s2_mount, s2_alr, olympus_core])
        with self.assertRaises(MissionAbort):
            phases.reenter(craft_att_re, "Kerbin", actor=specs.TITAN_2_S2, forbid=(specs.OLYMPUS_M03_M02,))

    def test_verify_contract_olympus_f1_allows_internal_station_crossfeed(self) -> None:
        upper_mount = _make_part("nflv-cluster-mount-upper-5-3")
        s2_dec = _make_part("nflv-decoupler-5-1", stage=2, parent=upper_mount)
        s1_eng = _make_engine("cryoengine-vesuvius-1", parent_name="nflv-cluster-mount-lower-5-4", stage=4)
        s2_eng = _make_engine("cryoengine-vesuvius-1", parent_name="nflv-cluster-mount-upper-5-3", stage=2)
        ev_disable = MagicMock(gui_name="Disable Crossfeed", active=True)
        station_dp_part = _make_part(
            "dockingPortLarge",
            title="Clamp-O-Tron Sr.",
            modules=[SimpleNamespace(name="ModuleDockingNode", event_list=[ev_disable])],
            crossfeed=True,
        )
        parts = [
            _make_part("nflv-drone-core-5-1"),
            upper_mount,
            s2_dec,
            _make_part("oops-alr-500"),
            _make_part("nflv-fueltank-5-1"),
            _make_part("nflv-fueltank-5-4"),
            _make_part("Clydesdale", stage=4),
            _make_part("sspx-core-375-1"),
            _make_part("sspx-hub-25-1"),
            _make_part("sspx-aquaculture-375-1"),
            _make_part("sspx-greenhouse-375-1"),
            _make_part("sspx-habitation-375-3"),
            station_dp_part,
        ]
        contract = specs.MissionContract(
            craft="VAB/Olympus M2_3",
            stages=(specs.TITAN_2_S1, specs.TITAN_2_S2, specs.OLYMPUS_M03_M02),
            crew=(0, 0),
            body="Kerbin",
        )
        booster_t = specs.TITAN_2_S1.wet_mass_t + specs.TITAN_2_S2.wet_mass_t
        clamps = [_make_part("launchClamp1", stage=4) for _ in range(4)]
        craft, _, _ = _make_craft(
            situation="pre_launch",
            parts=parts,
            engines=[s1_eng, s2_eng],
            docking_ports=[SimpleNamespace(part=station_dp_part, state=SimpleNamespace(name="ready"))],
            launch_clamps=clamps,
            vessel_resources={"MonoPropellant": 3750.0, "ElectricCharge": 35450.0},
            vessel_resources_max={"MonoPropellant": 3750.0, "ElectricCharge": 35450.0},
            mass_t=booster_t + 103.5 + 0.4,
            crew_count=0,
            pitch_deg=90.0,
            current_stage=5,
            contract=contract,
        )
        with patch("fsw.craft.stage_dv_ms", side_effect=lambda _ctx, total=False, **_kw: 4583.0 if total else 2806.0):
            self.assertEqual(phases.verify_contract(craft), [])
        ev_disable.trigger.assert_not_called()

    def test_verify_contract_ssto_cargo_allows_isolated_station_module_crossfeed(self) -> None:
        contract = specs.MissionContract(
            craft="SPH/Helios 2",
            stages=(specs.HELIOS_2,),
            crew=(0, 4),
            body="Kerbin",
        )
        ev_on = MagicMock(gui_name="Disable Crossfeed", active=True)
        ev_off = MagicMock(gui_name="Enable Crossfeed", active=True)

        cockpit = _make_part("mk4cockpit-1")
        drone = _make_part("mk4drone-1", parent=cockpit)
        nose = _make_part(
            "mk4nose-docking",
            parent=cockpit,
            modules=[SimpleNamespace(name="ModuleDockingNode", event_list=[ev_off])],
            crossfeed=False,
        )
        cargo_bay = _make_part("mk4cargo-2", parent=drone)
        bay_port_locked = _make_part(
            "dockingPortLarge",
            title="Helios 2 Bay Sr.",
            parent=cargo_bay,
            modules=[SimpleNamespace(name="ModuleDockingNode", event_list=[ev_off])],
            crossfeed=False,
        )
        # Carried Olympus module ports with crossfeed=True attached behind bay_port_locked.
        m04_inboard = _make_part(
            "truss-octo-docking-25",
            title="M04 O25",
            parent=bay_port_locked,
            modules=[SimpleNamespace(name="ModuleDockingNode", event_list=[ev_on])],
            crossfeed=True,
        )
        m04_outboard = _make_part(
            "truss-octo-docking-octo",
            title="M04 Octo",
            parent=m04_inboard,
            modules=[SimpleNamespace(name="ModuleDockingNode", event_list=[ev_on])],
            crossfeed=True,
        )
        eng = _make_engine("nfa-multimodal-25-2", stage=1)
        chute = _make_part("oops-prs-radial-2")

        # 1. Heavy M09/M10 (39.56 t) + 4 crew (254.94 t) with internal cargo crossfeed -> PAD GO.
        craft_go, _, _ = _make_craft(
            situation="pre_launch",
            parts=[cockpit, drone, nose, cargo_bay, bay_port_locked, m04_inboard, m04_outboard, chute],
            engines=[eng],
            docking_ports=[
                SimpleNamespace(part=nose, state=SimpleNamespace(name="shielded")),
                SimpleNamespace(part=bay_port_locked, state=SimpleNamespace(name="docked")),
                SimpleNamespace(part=m04_inboard, state=SimpleNamespace(name="docked")),
                SimpleNamespace(part=m04_outboard, state=SimpleNamespace(name="ready")),
            ],
            vessel_resources={"MonoPropellant": 1760.0, "ElectricCharge": 10350.0},
            vessel_resources_max={"MonoPropellant": 1760.0, "ElectricCharge": 10350.0},
            mass_t=254.94,
            crew_count=4,
            pitch_deg=0.0,
            current_stage=2,
            contract=contract,
        )
        self.assertEqual(phases.verify_contract(craft_go), [])

        # 2. If Helios 2's own bay bulkhead port has crossfeed ENABLED -> caught (NO-GO).
        bay_port_open = _make_part(
            "dockingPortLarge",
            title="Helios 2 Bay Sr.",
            parent=cargo_bay,
            modules=[SimpleNamespace(name="ModuleDockingNode", event_list=[ev_on])],
            crossfeed=True,
        )
        m04_on_open = _make_part(
            "truss-octo-docking-25",
            title="M04 O25",
            parent=bay_port_open,
            modules=[SimpleNamespace(name="ModuleDockingNode", event_list=[ev_on])],
            crossfeed=True,
        )
        craft_bad, _, _ = _make_craft(
            situation="pre_launch",
            parts=[cockpit, drone, nose, cargo_bay, bay_port_open, m04_on_open, chute],
            engines=[eng],
            docking_ports=[
                SimpleNamespace(part=nose, state=SimpleNamespace(name="shielded")),
                SimpleNamespace(part=bay_port_open, state=SimpleNamespace(name="docked")),
                SimpleNamespace(part=m04_on_open, state=SimpleNamespace(name="docked")),
            ],
            vessel_resources={"MonoPropellant": 1760.0, "ElectricCharge": 10350.0},
            vessel_resources_max={"MonoPropellant": 1760.0, "ElectricCharge": 10350.0},
            mass_t=228.3,
            crew_count=0,
            pitch_deg=0.0,
            current_stage=2,
            contract=contract,
        )
        issues = phases.verify_contract(craft_bad, abort_on_fail=False)
        self.assertTrue(any("Helios 2 Bay Sr." in i for i in issues), issues)

    def test_handover_until_present_and_require_pause(self) -> None:
        h2_parts = [_make_part("mk4cockpit-1"), _make_part("mk4drone-1")]
        m04_parts = [_make_part("truss-octo-drone-01")]
        bay_dp = SimpleNamespace(state=SimpleNamespace(name="docked"), part=_make_part("dockingPortLarge"))
        eng = _make_engine("nfa-multimodal-25-2", active=True)
        craft, mission, ctx = _make_craft(
            parts=[*h2_parts, *m04_parts],
            engines=[eng],
            docking_ports=[bay_dp],
        )
        calls = {"n": 0}

        def _wait(_prompt: str, *, next_script: str | None = None) -> None:
            calls["n"] += 1
            if calls["n"] == 1:
                # Undocked, but operator is still focused on solo M04 (Helios 2 missing!) -> must re-prompt.
                ctx.vessel.parts.all = list(m04_parts)
                ctx.vessel.parts.docking_ports = []
            elif calls["n"] == 2:
                # Switched back to solo Helios 2 with bay port ready -> exits cleanly.
                bay_dp.state = SimpleNamespace(name="ready")
                ctx.vessel.parts.all = list(h2_parts)
                ctx.vessel.parts.docking_ports = [bay_dp]

        mission.wait_for_player.side_effect = _wait
        phases.handover(
            mission,
            craft,
            safe=(specs.HELIOS_2,),
            until_present=(specs.HELIOS_2,),
            until_solo=True,
            require_pause=True,
            prompt="Undock payload and focus solo Helios 2.",
        )
        self.assertEqual(calls["n"], 2)
        self.assertFalse(eng.active)

        # require_pause=True still pauses once even if active vessel already looks solo.
        craft_solo, mission_solo, _ = _make_craft(
            parts=list(h2_parts),
            docking_ports=[SimpleNamespace(state=SimpleNamespace(name="ready"), part=_make_part("dockingPortLarge"))],
        )
        phases.handover(
            mission_solo,
            craft_solo,
            safe=(specs.HELIOS_2,),
            until_present=(specs.HELIOS_2,),
            until_solo=True,
            require_pause=True,
            prompt="Confirm cargo clear.",
        )
        mission_solo.wait_for_player.assert_called_once()


class TestAphroditePromotedPhases(unittest.TestCase):
    def test_capture_elliptical_skips_circularize_and_requires_ellipse_ap(self) -> None:
        craft, _, ctx = _make_craft(
            body_name="Eve",
            pe_m=300_000.0,
            ap_m=-500_000.0,
            ecc=1.4,
        )
        with (
            patch.object(craft, "change_apoapsis", return_value=Ok("ap")) as m_ap,
            patch.object(craft, "circularize", return_value=Ok("circ")) as m_circ,
        ):
            phases.capture(
                craft,
                "Eve",
                actor=specs.APHRODITE_1_ORBITER,
                passive=(specs.APHRODITE_1_DEORBIT, specs.APHRODITE_1_LANDER),
                alt_km=300.0,
                ellipse_ap_km=30_000.0,
                circularize=False,
                warp_to_soi=False,
                max_dv_ms=1000.0,
            )
        m_ap.assert_called_once_with(30_000.0, at="periapsis", max_dv_ms=1000.0)
        m_circ.assert_not_called()

        with self.assertRaises(MissionAbort):
            phases.capture(
                craft,
                "Eve",
                actor=specs.APHRODITE_1_ORBITER,
                circularize=False,
                warp_to_soi=False,
            )

    def test_flyby_match_plane_runs_before_moon_transfer(self) -> None:
        craft, _, ctx = _make_craft(body_name="Eve")
        order: list[str] = []

        def _mp(body: str, **kw):
            order.append(f"plane:{body}:{kw.get('at')}")
            return Ok("plane")

        def _xfer(body: str, **kw):
            order.append(f"xfer:{body}")
            ctx.vessel.orbit.next_orbit = SimpleNamespace(body=SimpleNamespace(name="Gilly"))
            return Ok("xfer")

        def _cc(pe_km: float, **kw):
            order.append(f"cc:{pe_km}")
            return Ok("cc")

        with (
            patch.object(craft, "match_planes", side_effect=_mp) as m_mp,
            patch.object(craft, "transfer_to", side_effect=_xfer) as m_xf,
            patch.object(craft, "course_correction", side_effect=_cc) as m_cc,
        ):
            phases.flyby(
                craft,
                "Gilly",
                actor=specs.APHRODITE_1_ORBITER,
                passive=(specs.APHRODITE_1_DEORBIT, specs.APHRODITE_1_LANDER),
                pe_km=90.0,
                match_plane=True,
                max_dv_ms=800.0,
            )

        self.assertEqual(order, ["plane:Gilly:rel_highest_ad", "xfer:Gilly", "cc:90.0"])
        m_mp.assert_called_once_with("Gilly", at="rel_highest_ad", min_rel_inc_deg=0.5, max_dv_ms=800.0, max_wait_s=None)
        m_xf.assert_called_once()
        m_cc.assert_called_once()

    def test_depart_moon_escapes_to_parent_and_is_idempotent(self) -> None:
        from fsw import depart_moon as top_depart_moon

        self.assertIs(top_depart_moon, phases.depart_moon)

        craft, _, ctx = _make_craft(body_name="Gilly", pe_m=90_000.0, ap_m=90_000.0, ecc=0.01)
        order: list[str] = []

        def _daylight(**_kw) -> bool:
            order.append("daylight")
            return True

        def _ap(alt_km: float, **kw):
            order.append(f"ap:{alt_km}:{kw.get('at')}")
            return Ok("esc")

        def _warp(body: str) -> None:
            order.append(f"warp:{body}")
            ctx.vessel.orbit.body.name = body

        with (
            patch.object(craft, "warp_to_daylight", side_effect=_daylight),
            patch.object(craft, "change_apoapsis", side_effect=_ap),
            patch.object(craft, "warp_to_soi", side_effect=_warp),
        ):
            phases.depart_moon(
                craft,
                "Gilly",
                actor=specs.APHRODITE_1_ORBITER,
                escape_ap_km=500.0,
                daylight=True,
                max_dv_ms=120.0,
            )
        self.assertEqual(order, ["daylight", "ap:500.0:x_from_now", "warp:Eve"])

        # Idempotent when already in Eve SOI (no burns or warps).
        with (
            patch.object(craft, "change_apoapsis") as m_ap2,
            patch.object(craft, "warp_to_soi") as m_w2,
        ):
            phases.depart_moon(craft, "Gilly", actor=specs.APHRODITE_1_ORBITER)
        m_ap2.assert_not_called()
        m_w2.assert_not_called()

        # Wrong SOI aborts cleanly.
        craft_bad, _, _ = _make_craft(body_name="Kerbin")
        with self.assertRaises(MissionAbort):
            phases.depart_moon(craft_bad, "Gilly", actor=specs.APHRODITE_1_ORBITER)

    def test_shape_orbit_uses_is_near_apoapsis_and_shapes_polar_eve_orbit(self) -> None:
        from fsw import shape_orbit as top_shape_orbit

        self.assertIs(top_shape_orbit, phases.shape_orbit)

        # 1. Regression for apoapsis-proximity bug: low altitude after Pe (time_to_apoapsis > 0.6 * period)
        #    MUST burn at "apoapsis", NEVER "x_from_now"!
        craft_low, _, ctx_low = _make_craft(
            body_name="Eve",
            pe_m=14_000_000.0,
            ap_m=31_500_000.0,
            inc_deg=12.0,
        )
        ctx_low.vessel.orbit.period = 100_000.0
        ctx_low.vessel.orbit.time_to_apoapsis = 80_000.0  # > 0.6 * period, yet low altitude (far from Ap!)
        fl_low = SimpleNamespace(mean_altitude=15_000_000.0)
        ctx_low.vessel.flight.return_value = fl_low

        calls_low: list[tuple] = []

        def _pe_low(alt_km: float, *, at="apoapsis", lead_time=30.0, max_dv_ms=None, **_kw):
            calls_low.append(("pe", alt_km, at, max_dv_ms))
            ctx_low.vessel.orbit.periapsis_altitude = alt_km * 1000.0
            # Burn executed at Ap -> now near 31,500 km Ap for subsequent inclination flip!
            fl_low.mean_altitude = 31_000_000.0
            return Ok("pe")

        def _inc_low(inc_deg: float, *, at="eq_highest_ad", lead_time=30.0, max_dv_ms=None, **_kw):
            calls_low.append(("inc", inc_deg, at, max_dv_ms))
            ctx_low.vessel.orbit.inclination = math.radians(inc_deg)
            return Ok("inc")

        def _circ_low(*, at="periapsis", max_dv_ms=None, **_kw):
            calls_low.append(("circ", at, max_dv_ms))
            ctx_low.vessel.orbit.apoapsis_altitude = 370_000.0
            return Ok("circ")

        with (
            patch.object(craft_low, "change_periapsis", side_effect=_pe_low),
            patch.object(craft_low, "change_inclination", side_effect=_inc_low),
            patch.object(craft_low, "circularize", side_effect=_circ_low),
        ):
            phases.shape_orbit(
                craft_low,
                "Eve",
                actor=specs.APHRODITE_1_ORBITER,
                pe_km=370.0,
                inc_deg=88.0,
                max_pe_dv_ms=500.0,
                max_inc_dv_ms=450.0,
                max_ap_dv_ms=1450.0,
            )

        # First Pe drop chose "apoapsis" (NOT "x_from_now"), then inc flip burned immediately at Ap ("x_from_now"), then circularized at Pe.
        self.assertEqual(
            calls_low,
            [
                ("pe", 370.0, "apoapsis", 500.0),
                ("inc", 88.0, "x_from_now", 450.0),
                ("circ", "periapsis", 1450.0),
            ],
        )

        # 2. Non-circular target (ap_km != pe_km) when already near Ap uses "x_from_now" then change_apoapsis at Pe.
        craft_ell, _, ctx_ell = _make_craft(
            body_name="Eve",
            pe_m=14_000_000.0,
            ap_m=31_500_000.0,
            inc_deg=88.0,
        )
        ctx_ell.vessel.flight.return_value = SimpleNamespace(mean_altitude=30_500_000.0)
        ell_calls: list[tuple] = []

        def _pe_ell(alt_km: float, *, at="apoapsis", **_kw):
            ell_calls.append(("pe", alt_km, at))
            ctx_ell.vessel.orbit.periapsis_altitude = alt_km * 1000.0
            return Ok("pe")

        def _ap_ell(alt_km: float, *, at="periapsis", **_kw):
            ell_calls.append(("ap", alt_km, at))
            ctx_ell.vessel.orbit.apoapsis_altitude = alt_km * 1000.0
            return Ok("ap")

        with (
            patch.object(craft_ell, "change_periapsis", side_effect=_pe_ell),
            patch.object(craft_ell, "change_apoapsis", side_effect=_ap_ell),
        ):
            phases.shape_orbit(
                craft_ell,
                "Eve",
                actor=specs.APHRODITE_1_ORBITER,
                pe_km=370.0,
                ap_km=1200.0,
                inc_deg=88.0,
            )
        self.assertEqual(ell_calls, [("pe", 370.0, "x_from_now"), ("ap", 1200.0, "periapsis")])

    def test_non_kerbin_deorbit_and_reenter_separate_before_warp(self) -> None:
        probe_parts = [
            _make_part("probeStackSmall"),
            _make_part("HeatShield1"),
            _make_part("ServiceBay.125.v2"),
            _make_part("Decoupler.1"),
            _make_part("microEngine.v2"),
            _make_part("externalTankToroid"),
        ]
        deorbit_eng = _make_engine("microEngine.v2", active=False)
        craft, _, ctx = _make_craft(
            body_name="Eve",
            pe_m=370_000.0,
            ap_m=370_000.0,
            parts=probe_parts,
            engines=[deorbit_eng],
        )

        # 1. Non-Kerbin phases.deorbit runs change_periapsis(65.0), NOT deorbit_to_ksc.
        def _drop_eve_pe(alt_km: float, **_kw):
            ctx.vessel.orbit.periapsis_altitude = alt_km * 1000.0
            return Ok("deorbited")

        with (
            patch.object(craft, "change_periapsis", side_effect=_drop_eve_pe) as m_pe,
            patch.object(craft, "deorbit_to_ksc") as m_ksc,
        ):
            phases.deorbit(
                craft,
                "Eve",
                actor=specs.APHRODITE_1_DEORBIT,
                capsule=specs.APHRODITE_1_LANDER,
                forbid=(specs.APHRODITE_1_ORBITER,),
                max_dv_ms=300.0,
            )
        m_pe.assert_called_once_with(65.0, at="x_from_now", lead_time=45.0, max_dv_ms=300.0)
        m_ksc.assert_not_called()
        self.assertTrue(deorbit_eng.active)

        # Rejects Eve deorbit when still attached to Aphrodite 1 Orbiter.
        craft_docked, _, _ = _make_craft(
            body_name="Eve",
            pe_m=370_000.0,
            parts=[*probe_parts, _make_part("RelayAntenna100")],
            engines=[deorbit_eng],
        )
        with self.assertRaises(MissionAbort):
            phases.deorbit(
                craft_docked,
                "Eve",
                actor=specs.APHRODITE_1_DEORBIT,
                capsule=specs.APHRODITE_1_LANDER,
                forbid=(specs.APHRODITE_1_ORBITER,),
            )

        # 2. phases.reenter(..., separate_before_warp=True) closes bays, locks SAS, pre-arms chute,
        #    decouples deorbit stage, re-locks SAS, and THEN warps to 115 km!
        order: list[str] = []
        with (
            patch.object(craft, "stow_payload", side_effect=lambda **kw: order.append(f"stow:{kw['close_bays']}")),
            patch.object(craft, "set_control_from", side_effect=lambda n: (order.append(f"ctrl:{n}"), True)[1]),
            patch.object(craft, "lock_sas_retrograde", side_effect=lambda **kw: order.append(f"sas:{kw['settle_s']}")),
            patch.object(craft, "arm_parachutes", side_effect=lambda **kw: (order.append(f"arm:{kw['part_name']}"), 1)[1]),
            patch.object(craft, "decouple_part", side_effect=lambda n, **kw: (order.append(f"dec:{n}"), True)[1]),
            patch.object(craft, "warp_to_altitude", side_effect=lambda km, **kw: order.append(f"warp:{km}")),
            patch.object(craft, "reenter_and_land", return_value=Ok("landed")) as m_land,
        ):
            phases.reenter(
                craft,
                "Eve",
                actor=specs.APHRODITE_1_LANDER,
                drop=specs.APHRODITE_1_DEORBIT,
                forbid=(specs.APHRODITE_1_ORBITER,),
                separate_before_warp=True,
            )

        self.assertEqual(
            order,
            [
                "stow:True",
                "ctrl:probeStackSmall",
                "sas:4.0",
                "arm:parachuteSingle",
                "dec:Decoupler.1",
                "sas:2.0",
                "warp:115.0",
            ],
        )
        self.assertFalse(deorbit_eng.active)
        m_land.assert_called_once_with(
            arm_chutes_alt_km=15.0,
            target_lat=-0.05,
            target_lon=None,
            airbrake_part=None,
            propulsive_trim_max_dv_ms=0.0,
            lift_sign=-1.0,
        )

    def test_capture_small_soi_elliptical_arrival_trims_pe_to_polar(self) -> None:
        # Gilly-like low-energy elliptical arrival near Ap (Alt 113.1 km, Ap 132.2 km, Pe 23.6 km, ecc=0.597).
        craft, _, ctx = _make_craft(
            body_name="Gilly",
            pe_m=23_600.0,
            ap_m=132_200.0,
            ecc=0.597,
            inc_deg=12.0,
        )
        ctx.vessel.flight.return_value.mean_altitude = 113_100.0
        calls: list[tuple] = []

        def _trim_pe(alt_km: float, *, at="apoapsis", lead_time=30.0, max_dv_ms=None, **_kw):
            calls.append(("pe", alt_km, at, lead_time, max_dv_ms))
            ctx.vessel.orbit.periapsis_altitude = alt_km * 1000.0
            return Ok("pe")

        def _circ(*, at="periapsis", max_dv_ms=None, **_kw):
            calls.append(("circ", at, max_dv_ms))
            ctx.vessel.orbit.apoapsis_altitude = ctx.vessel.orbit.periapsis_altitude
            ctx.vessel.orbit.eccentricity = 0.001
            return Ok("circ")

        def _inc(inc_deg: float, *, at="eq_highest_ad", max_dv_ms=None, **_kw):
            calls.append(("inc", inc_deg, at, max_dv_ms))
            ctx.vessel.orbit.inclination = math.radians(inc_deg)
            return Ok("inc")

        with (
            patch.object(craft, "change_periapsis", side_effect=_trim_pe),
            patch.object(craft, "circularize", side_effect=_circ),
            patch.object(craft, "change_inclination", side_effect=_inc),
        ):
            phases.capture(
                craft,
                "Gilly",
                actor=specs.APHRODITE_1_ORBITER,
                alt_km=90.0,
                inc_deg=88.0,
                warp_to_soi=False,
                max_dv_ms=200.0,
            )

        self.assertEqual(
            calls,
            [
                ("pe", 90.0, "x_from_now", 60.0, 200.0),
                ("circ", "periapsis", 200.0),
                ("inc", 88.0, "eq_highest_ad", 200.0),
            ],
        )

        # Sub-atmo / impact Pe (< atmo_depth_km + 5) also trims when above max(1.1x, +10 km) even if not near Ap.
        craft_imp, _, ctx_imp = _make_craft(
            body_name="Gilly",
            pe_m=2_000.0,
            ap_m=300_000.0,
            ecc=0.5,
            inc_deg=88.0,
        )
        ctx_imp.vessel.flight.return_value.mean_altitude = 110_000.0

        def _trim_imp(alt_km: float, **_kw):
            ctx_imp.vessel.orbit.periapsis_altitude = alt_km * 1000.0
            return Ok("pe")

        with (
            patch.object(craft_imp, "change_periapsis", side_effect=_trim_imp) as m_imp_pe,
            patch.object(craft_imp, "circularize", return_value=Ok("circ")) as m_imp_circ,
        ):
            phases.capture(
                craft_imp,
                "Gilly",
                actor=specs.APHRODITE_1_ORBITER,
                alt_km=90.0,
                inc_deg=88.0,
                warp_to_soi=False,
                max_dv_ms=200.0,
            )
        m_imp_pe.assert_called_once_with(90.0, at="x_from_now", lead_time=60.0, max_dv_ms=200.0)
        m_imp_circ.assert_called_once_with(at="periapsis", max_dv_ms=200.0)

        # Low-altitude target (30 km) requires full +10 km buffer (40 km, not 33 km) before firing x_from_now Pe trim.
        craft_buf, _, ctx_buf = _make_craft(
            body_name="Gilly",
            pe_m=15_000.0,
            ap_m=42_000.0,
            ecc=0.35,
            inc_deg=0.0,
        )
        ctx_buf.vessel.flight.return_value.mean_altitude = 36_000.0

        def _buf_circ(*, at="periapsis", **_kw):
            if at == "periapsis":
                ctx_buf.vessel.orbit.apoapsis_altitude = ctx_buf.vessel.orbit.periapsis_altitude
            else:
                ctx_buf.vessel.orbit.periapsis_altitude = ctx_buf.vessel.orbit.apoapsis_altitude
            ctx_buf.vessel.orbit.eccentricity = 0.001
            return Ok("circ")

        def _buf_ap(alt_km: float, **_kw):
            ctx_buf.vessel.orbit.apoapsis_altitude = alt_km * 1000.0
            return Ok("ap")

        with (
            patch.object(craft_buf, "change_periapsis") as m_buf_pe,
            patch.object(craft_buf, "change_apoapsis", side_effect=_buf_ap) as m_buf_ap,
            patch.object(craft_buf, "circularize", side_effect=_buf_circ),
        ):
            phases.capture(
                craft_buf,
                "Gilly",
                actor=specs.APHRODITE_1_ORBITER,
                alt_km=30.0,
                warp_to_soi=False,
                max_dv_ms=200.0,
            )
        m_buf_pe.assert_not_called()
        m_buf_ap.assert_called_once_with(30.0, at="periapsis", max_dv_ms=200.0)

    def test_capture_post_circularization_altitude_raise_and_lower(self) -> None:
        # 1. Post-circularization altitude raise (23.6 x 23.5 km -> raise Ap to 90 km, circularize at Ap,
        #    then change inclination at eq_highest_ad) works for both polar (88 deg) and equatorial (0 deg) targets.
        for target_inc in (88.0, 0.0):
            with self.subTest(raise_inc_deg=target_inc):
                craft_up, _, ctx_up = _make_craft(
                    body_name="Gilly",
                    pe_m=23_500.0,
                    ap_m=23_600.0,
                    ecc=0.001,
                    inc_deg=12.0,
                )
                ctx_up.vessel.flight.return_value.mean_altitude = 23_550.0
                up_calls: list[tuple] = []

                def _up_circ(*, at="periapsis", max_dv_ms=None, _c=ctx_up, _buf=up_calls, **_kw):
                    _buf.append(("circ", at, max_dv_ms))
                    if at == "apoapsis":
                        _c.vessel.orbit.periapsis_altitude = _c.vessel.orbit.apoapsis_altitude
                    return Ok("circ")

                def _up_ap(alt_km: float, *, at="periapsis", max_dv_ms=None, _c=ctx_up, _buf=up_calls, **_kw):
                    _buf.append(("ap", alt_km, at, max_dv_ms))
                    _c.vessel.orbit.apoapsis_altitude = alt_km * 1000.0
                    return Ok("ap")

                def _up_inc(inc_deg: float, *, at="eq_highest_ad", max_dv_ms=None, _c=ctx_up, _buf=up_calls, **_kw):
                    _buf.append(("inc", inc_deg, at, max_dv_ms))
                    _c.vessel.orbit.inclination = math.radians(inc_deg)
                    return Ok("inc")

                with (
                    patch.object(craft_up, "change_periapsis") as m_up_pe,
                    patch.object(craft_up, "change_apoapsis", side_effect=_up_ap),
                    patch.object(craft_up, "change_inclination", side_effect=_up_inc),
                    patch.object(craft_up, "circularize", side_effect=_up_circ),
                ):
                    phases.capture(
                        craft_up,
                        "Gilly",
                        actor=specs.APHRODITE_1_ORBITER,
                        alt_km=90.0,
                        inc_deg=target_inc,
                        warp_to_soi=False,
                        max_dv_ms=250.0,
                    )

                m_up_pe.assert_not_called()
                self.assertEqual(
                    up_calls,
                    [
                        ("circ", "periapsis", 250.0),
                        ("ap", 90.0, "periapsis", 250.0),
                        ("circ", "apoapsis", 250.0),
                        ("inc", target_inc, "eq_highest_ad", 250.0),
                    ],
                )

        # 2. Post-circularization altitude lower (circularizes at 180 x 180 km -> inc flip at 180 km,
        #    drops Pe to 90 km at Ap, circularizes at Pe).
        craft_dn, _, ctx_dn = _make_craft(
            body_name="Gilly",
            pe_m=180_000.0,
            ap_m=400_000.0,
            ecc=0.35,
            inc_deg=12.0,
        )
        ctx_dn.vessel.flight.return_value.mean_altitude = 190_000.0
        dn_calls: list[tuple] = []

        def _dn_circ(*, at="periapsis", max_dv_ms=None, **_kw):
            dn_calls.append(("circ", at, max_dv_ms))
            ctx_dn.vessel.orbit.apoapsis_altitude = ctx_dn.vessel.orbit.periapsis_altitude
            ctx_dn.vessel.orbit.eccentricity = 0.001
            return Ok("circ")

        def _dn_inc(inc_deg: float, *, at="eq_highest_ad", max_dv_ms=None, **_kw):
            dn_calls.append(("inc", inc_deg, at, max_dv_ms))
            ctx_dn.vessel.orbit.inclination = math.radians(inc_deg)
            return Ok("inc")

        def _dn_pe(alt_km: float, *, at="apoapsis", max_dv_ms=None, **_kw):
            dn_calls.append(("pe", alt_km, at, max_dv_ms))
            ctx_dn.vessel.orbit.periapsis_altitude = alt_km * 1000.0
            return Ok("pe")

        with (
            patch.object(craft_dn, "change_periapsis", side_effect=_dn_pe),
            patch.object(craft_dn, "change_inclination", side_effect=_dn_inc),
            patch.object(craft_dn, "circularize", side_effect=_dn_circ),
        ):
            phases.capture(
                craft_dn,
                "Gilly",
                actor=specs.APHRODITE_1_ORBITER,
                alt_km=90.0,
                inc_deg=88.0,
                warp_to_soi=False,
                max_dv_ms=250.0,
            )

        self.assertEqual(
            dn_calls,
            [
                ("circ", "periapsis", 250.0),
                ("inc", 88.0, "eq_highest_ad", 250.0),
                ("pe", 90.0, "apoapsis", 250.0),
                ("circ", "periapsis", 250.0),
            ],
        )

    def test_non_kerbin_deorbit_eccentric_vs_circular_and_near_ap(self) -> None:
        probe_parts = [
            _make_part("probeStackSmall"),
            _make_part("HeatShield1"),
            _make_part("ServiceBay.125.v2"),
            _make_part("Decoupler.1"),
            _make_part("microEngine.v2"),
            _make_part("externalTankToroid"),
        ]

        cases = [
            # Eccentric Eve orbit away from Ap -> burns at apoapsis.
            ("eccentric_mid", 369_600.0, 510_700.0, 0.062, 392_100.0, "apoapsis"),
            # Circular Eve orbit -> immediate burn (x_from_now).
            ("circular", 370_000.0, 370_000.0, 0.001, 370_000.0, "x_from_now"),
            # Eccentric Eve orbit already near Ap (Alt 505 km > 0.95 * 510.7 km) -> immediate burn (x_from_now).
            ("eccentric_near_ap", 369_600.0, 510_700.0, 0.062, 505_000.0, "x_from_now"),
            # Hyperbolic Eve approach -> immediate burn (x_from_now).
            ("hyperbolic", 369_600.0, -500_000.0, 1.2, 600_000.0, "x_from_now"),
        ]
        for label, pe_m, ap_m, ecc, alt_m, expected_at in cases:
            with self.subTest(case=label):
                deorbit_eng = _make_engine("microEngine.v2", active=False)
                craft, _, ctx = _make_craft(
                    body_name="Eve",
                    pe_m=pe_m,
                    ap_m=ap_m,
                    ecc=ecc,
                    parts=list(probe_parts),
                    engines=[deorbit_eng],
                )
                ctx.vessel.flight.return_value.mean_altitude = alt_m

                def _drop_pe(alt_km: float, _ctx=ctx, **_kw):
                    _ctx.vessel.orbit.periapsis_altitude = alt_km * 1000.0
                    return Ok("deorbited")

                with patch.object(craft, "change_periapsis", side_effect=_drop_pe) as m_pe:
                    phases.deorbit(
                        craft,
                        "Eve",
                        actor=specs.APHRODITE_1_DEORBIT,
                        capsule=specs.APHRODITE_1_LANDER,
                        forbid=(specs.APHRODITE_1_ORBITER,),
                        max_dv_ms=300.0,
                    )
                m_pe.assert_called_once_with(65.0, at=expected_at, lead_time=45.0, max_dv_ms=300.0)

    def test_phoebe4_and_science_capable_specs_and_no_collect_science_on_reentry(self) -> None:
        from dataclasses import fields

        reentry_fields = {f.name for f in fields(specs.ReentryCapable)}
        self.assertNotIn("collect_science", reentry_fields)

        self.assertEqual(specs.PHOEBE_4.control_part, "oops-mk3-lander")
        self.assertEqual(specs.PHOEBE_4.fallback_probe_part, "probeStackSmall")
        self.assertEqual(specs.PHOEBE_4.engine_part, "liquidEngine3.v2")
        self.assertAlmostEqual(specs.PHOEBE_4.wet_mass_t, 44.22, places=2)
        self.assertAlmostEqual(specs.PHOEBE_4.dry_mass_t, 21.82, places=2)
        assert specs.PHOEBE_4.lander is not None
        self.assertIn("externalTankToroid", specs.PHOEBE_4.lander.tank_parts)
        assert specs.PHOEBE_4.science is not None
        self.assertEqual(specs.PHOEBE_4.science.science_boxes, 2)
        self.assertEqual(len(specs.PHOEBE_4.science.experiments), 9)

        assert specs.HELIOS_2.science is not None
        self.assertEqual(specs.HELIOS_2.science.bay_parts, ("mk4cargo-2",))
        self.assertIn("atmosphereAnalysis", specs.HELIOS_2.science.bay_experiments)
        self.assertEqual(specs.HELIOS_2.science.vacuum_experiments, ("magnetometer",))

    def test_phases_do_science_bay_vacuum_validation_and_autostow_lifecycle(self) -> None:
        test_stage = specs.StageSpec(
            name="Science Test Craft",
            science=specs.ScienceCapable(
                experiments=("temperatureScan", "atmosphereAnalysis", "magnetometer"),
                bay_experiments=("atmosphereAnalysis",),
                bay_parts=("mk4cargo-2",),
                vacuum_experiments=("magnetometer",),
                science_boxes=2,
            ),
        )

        # 1. Undeclared experiment aborts before touching bays or sensors.
        craft_bad, _, _ = _make_craft()
        with self.assertRaises(MissionAbort):
            phases.do_science(craft_bad, actor=test_stage, experiments=("gravityScan",))

        # 2. In atmosphere: filters magnetometer with warning, opens mk4cargo-2 for atmosphereAnalysis,
        #    waits for unshielding, calls craft.do_science(copies=2), and auto-stows booms + closes ONLY opened bay.
        order: list[str] = []

        class _Bay:
            def __init__(self, name: str, initially_open: bool) -> None:
                self.part = SimpleNamespace(name=name, title=name)
                self._open = initially_open
                self.state = SimpleNamespace(name="deployed" if initially_open else "retracted")

            @property
            def open(self) -> bool:
                return self._open

            @open.setter
            def open(self, val: bool) -> None:
                self._open = val
                self.state = SimpleNamespace(name="deployed" if val else "retracted")
                order.append(f"bay:{self.part.name}:{'open' if val else 'close'}")

        cargo_bay = _Bay("mk4cargo-2", False)
        solar_bay = _Bay("mk4servicebay-1", True)  # Already open -> must NOT be closed by phases.do_science!

        exp_atmo = SimpleNamespace(
            name="atmosphereAnalysis",
            title="Atmo",
            part=SimpleNamespace(name="sensorAtmosphere", shielded=False),
        )
        craft, _, ctx = _make_craft(body_name="Kerbin")
        ctx.vessel.orbit.body.has_atmosphere = True
        ctx.vessel.orbit.body.atmosphere_depth = 70_000.0
        ctx.vessel.flight.return_value = SimpleNamespace(mean_altitude=5_000.0)
        ctx.vessel.parts.cargo_bays = [cargo_bay, solar_bay]
        ctx.vessel.parts.experiments = [exp_atmo]

        def _fake_do_sci(**kw):
            order.append(f"run:{kw['experiments']}:copies={kw['copies']}")
            return []

        def _fake_stow(**kw):
            order.append(f"stow:booms={kw['retract_booms']}:bays={kw['close_bays']}")

        with (
            patch("fsw.payload.time.sleep", return_value=None),
            patch("fsw.phases.time.sleep", return_value=None),
            patch.object(craft, "do_science", side_effect=_fake_do_sci),
            patch.object(craft, "stow_payload", side_effect=_fake_stow),
            self.assertLogs("oops.phases", level="WARNING") as cm_w,
        ):
            phases.do_science(
                craft,
                actor=test_stage,
                experiments=("atmosphereAnalysis", "magnetometer"),
                copies=2,
                auto_stow=True,
            )

        self.assertTrue(any("magnetometer" in m for m in cm_w.output))
        self.assertEqual(
            order,
            [
                "bay:mk4cargo-2:open",
                "run:('atmosphereAnalysis',):copies=2",
                "stow:booms=True:bays=False",
                "bay:mk4cargo-2:close",
            ],
        )
        self.assertFalse(cargo_bay.open)
        self.assertTrue(solar_bay.open)

        # 3. Non-bay experiment (temperatureScan) does NOT open mk4cargo-2; in vacuum magnetometer IS kept.
        order.clear()
        ctx.vessel.flight.return_value = SimpleNamespace(mean_altitude=120_000.0)
        with (
            patch("fsw.payload.time.sleep", return_value=None),
            patch.object(craft, "do_science", side_effect=_fake_do_sci),
            patch.object(craft, "stow_payload", side_effect=_fake_stow),
        ):
            phases.do_science(
                craft,
                actor=test_stage,
                experiments=("temperatureScan", "magnetometer"),
                copies=1,
                auto_stow=False,
            )
        self.assertEqual(order, ["run:('temperatureScan', 'magnetometer'):copies=1"])
        self.assertFalse(cargo_bay.open)

        # 4. Real canonical HELIOS_2 actor: opens mk4cargo-2 (polling deploying -> deployed), runs science,
        #    filters magnetometer in atmosphere, and closes mk4cargo-2 (retracting -> retracted) cleanly.
        h2_order: list[str] = []

        class _HeliosBay:
            def __init__(self) -> None:
                self.part = SimpleNamespace(name="mk4cargo-2", title="Mk4 Cargo Bay")
                self._open = False
                self.state = SimpleNamespace(name="retracted")

            @property
            def open(self) -> bool:
                return self._open

            @open.setter
            def open(self, val: bool) -> None:
                self._open = val
                self.state = SimpleNamespace(name="deploying" if val else "retracting")
                h2_order.append(f"h2_bay:{'open' if val else 'close'}")

        h2_bay = _HeliosBay()
        craft_h2, _, ctx_h2 = _make_craft(body_name="Kerbin")
        ctx_h2.vessel.orbit.body.has_atmosphere = True
        ctx_h2.vessel.orbit.body.atmosphere_depth = 70_000.0
        ctx_h2.vessel.flight.return_value = SimpleNamespace(mean_altitude=2_000.0)
        ctx_h2.vessel.parts.cargo_bays = [h2_bay]
        ctx_h2.vessel.parts.experiments = [
            SimpleNamespace(name="atmosphereAnalysis", title="Atmo", part=SimpleNamespace(name="sensorAtmosphere", shielded=False)),
            SimpleNamespace(name="magnetometer", title="Mag", part=SimpleNamespace(name="magnetometer", shielded=False)),
        ]

        def _h2_sleep(_dt: float) -> None:
            if h2_bay.state.name == "deploying":
                h2_bay.state = SimpleNamespace(name="deployed")
                h2_order.append("h2_bay:deployed")
            elif h2_bay.state.name == "retracting":
                h2_bay.state = SimpleNamespace(name="retracted")
                h2_order.append("h2_bay:retracted")

        with (
            patch("fsw.payload.time.sleep", side_effect=_h2_sleep),
            patch.object(craft_h2, "do_science", side_effect=lambda **kw: h2_order.append(f"h2_run:{kw['experiments']}") or []),
            patch.object(craft_h2, "stow_payload", side_effect=lambda **kw: h2_order.append("h2_stow_booms")),
            self.assertLogs("oops.phases", level="WARNING"),
        ):
            phases.do_science(craft_h2, actor=specs.HELIOS_2)

        self.assertEqual(
            h2_order,
            [
                "h2_bay:open",
                "h2_bay:deployed",
                "h2_run:('atmosphereAnalysis',)",
                "h2_stow_booms",
                "h2_bay:close",
                "h2_bay:retracted",
            ],
        )
        self.assertFalse(h2_bay.open)

    def test_verify_contract_checks_science_boxes_and_bay_parts_on_pad(self) -> None:
        # 1. PHOEBE_4 with 1 ScienceBox fails pad preflight; with 2 ScienceBoxes passes.
        p4_contract = specs.MissionContract(craft="VAB/Phoebe 4", stages=(specs.PHOEBE_4,), crew=(0, 3))
        base_parts = [
            _make_part("oops-mk3-lander"),
            _make_part("oops-alr-375"),
            _make_part("dockingPort2"),
            _make_part("ScienceBox"),
        ]
        p4_eng = _make_engine("liquidEngine3.v2", stage=0)
        craft_1box, _, _ = _make_craft(
            situation="pre_launch",
            parts=base_parts,
            engines=[p4_eng],
            vessel_resources={"MonoPropellant": 200.0, "ElectricCharge": 4000.0},
            vessel_resources_max={"MonoPropellant": 200.0, "ElectricCharge": 4000.0},
            mass_t=44.22,
            crew_count=0,
            pitch_deg=90.0,
            current_stage=1,
            contract=p4_contract,
        )
        issues_1 = phases.verify_contract(craft_1box, abort_on_fail=False)
        self.assertTrue(any("ScienceBox" in i for i in issues_1), issues_1)

        craft_2box, _, _ = _make_craft(
            situation="pre_launch",
            parts=base_parts + [_make_part("ScienceBox")],
            engines=[p4_eng],
            vessel_resources={"MonoPropellant": 200.0, "ElectricCharge": 4000.0},
            vessel_resources_max={"MonoPropellant": 200.0, "ElectricCharge": 4000.0},
            mass_t=44.22,
            crew_count=0,
            pitch_deg=90.0,
            current_stage=1,
            contract=p4_contract,
        )
        self.assertEqual(phases.verify_contract(craft_2box, abort_on_fail=False), [])

        # 2. HELIOS_2 missing declared science bay part mk4cargo-2 fails pad preflight.
        h2_contract = specs.MissionContract(craft="SPH/Helios 2", stages=(specs.HELIOS_2,), crew=(0, 4))
        craft_nobay, _, _ = _make_craft(
            situation="pre_launch",
            parts=[
                _make_part("mk4cockpit-1"),
                _make_part("mk4drone-1"),
                _make_part("mk4nose-docking"),
                _make_part("oops-prs-radial-2"),
            ],
            engines=[_make_engine("nfa-multimodal-25-2", stage=1)],
            vessel_resources={"MonoPropellant": 600.0, "ElectricCharge": 4500.0},
            vessel_resources_max={"MonoPropellant": 600.0, "ElectricCharge": 4500.0},
            mass_t=214.22,
            crew_count=0,
            pitch_deg=0.0,
            current_stage=2,
            contract=h2_contract,
        )
        issues_bay = phases.verify_contract(craft_nobay, abort_on_fail=False)
        self.assertTrue(any("mk4cargo-2" in i for i in issues_bay), issues_bay)

    def test_kronos2_s2_and_phoebe4_shared_alr375_no_marker_collision(self) -> None:
        self.assertEqual(specs.KRONOS_2_S2.identity_parts(), ("liquidEngine2-2.v2", "Size3SmallTank"))
        self.assertEqual(specs.PHOEBE_4.identity_parts(), ("oops-mk3-lander",))
        self.assertIn("oops-alr-375", specs.KRONOS_2_S2.all_part_names())
        self.assertIn("oops-alr-375", specs.PHOEBE_4.all_part_names())

        k2_parts = [
            _make_part("restock-drone-core-375-1"),
            _make_part("oops-alr-375"),
            _make_part("Size3SmallTank"),
            _make_part("liquidEngine2-2.v2"),
        ]
        p4_parts = [
            _make_part("oops-mk3-lander"),
            _make_part("oops-alr-375"),
            _make_part("liquidEngine3.v2"),
            _make_part("science.module"),
        ]

        # 1. Mated Kronos 2 S2 + Phoebe 4 stack: both stages detected, S2 is not solo.
        craft_mated, _, _ = _make_craft(parts=[*k2_parts, *p4_parts])
        self.assertTrue(phases.is_stage_attached(craft_mated, specs.KRONOS_2_S2))
        self.assertTrue(phases.is_stage_attached(craft_mated, specs.PHOEBE_4))
        self.assertFalse(phases.is_solo(craft_mated, (specs.KRONOS_2_S2,), forbid=(specs.PHOEBE_4,)))

        # 2. Solo Kronos 2 S2 carrying oops-alr-375: Phoebe 4 absent, S2 present and solo.
        craft_k2_solo, _, _ = _make_craft(parts=k2_parts)
        self.assertFalse(phases.is_stage_attached(craft_k2_solo, specs.PHOEBE_4))
        self.assertTrue(phases.is_stage_attached(craft_k2_solo, specs.KRONOS_2_S2))
        self.assertTrue(phases.is_solo(craft_k2_solo, (specs.KRONOS_2_S2,), forbid=(specs.PHOEBE_4,)))

        # 3. Solo Phoebe 4 carrying oops-alr-375: Kronos 2 S2 absent, Phoebe 4 present and solo.
        craft_p4_solo, _, _ = _make_craft(parts=p4_parts)
        self.assertFalse(phases.is_stage_attached(craft_p4_solo, specs.KRONOS_2_S2))
        self.assertTrue(phases.is_stage_attached(craft_p4_solo, specs.PHOEBE_4))
        self.assertTrue(phases.is_solo(craft_p4_solo, (specs.PHOEBE_4,), forbid=(specs.KRONOS_2_S2,)))

    def test_odysseus1_canonical_spec_and_phoebe4_no_marker_collision(self) -> None:
        import fsw

        self.assertIn(specs.ODYSSEUS_1, specs.CANONICAL_STAGES)
        self.assertIs(fsw.ODYSSEUS_1, specs.ODYSSEUS_1)
        self.assertEqual(specs.ODYSSEUS_1.control_part, "nflv-drone-core-5-1")
        self.assertEqual(specs.ODYSSEUS_1.engine_part, "ntr-gc-25-2")
        self.assertEqual(
            specs.ODYSSEUS_1.identity_parts(),
            ("ntr-gc-25-2", "sspx-lab-5-1", "sspx-habitation-5-1"),
        )
        self.assertEqual(specs.ODYSSEUS_1.deploy_parent_parts, ("sspx-habitation-5-1", "Tube4"))
        self.assertNotIn("radiator-universal-2", specs.ODYSSEUS_1.deploy_parent_parts)
        self.assertNotIn("hydrogen-5-2", specs.ODYSSEUS_1.deploy_parent_parts)
        self.assertNotIn("restock-adapter-skeletal-25-375-1", specs.ODYSSEUS_1.deploy_parent_parts)
        self.assertAlmostEqual(specs.ODYSSEUS_1.wet_mass_t, 97.97, places=3)
        self.assertAlmostEqual(specs.ODYSSEUS_1.dry_mass_t, 67.36, places=3)

        self.assertIsNotNone(specs.ODYSSEUS_1.transfer)
        assert specs.ODYSSEUS_1.transfer is not None
        self.assertEqual(specs.ODYSSEUS_1.transfer.min_disposal_reserve_dv_ms, 0.0)

        self.assertIsNotNone(specs.ODYSSEUS_1.docking)
        assert specs.ODYSSEUS_1.docking is not None
        self.assertEqual(specs.ODYSSEUS_1.docking.port_part, "sspx-docking-125-1")
        self.assertTrue(specs.ODYSSEUS_1.docking.shielded)
        self.assertTrue(specs.ODYSSEUS_1.docking.has_rcs)
        self.assertFalse(specs.ODYSSEUS_1.docking.allow_crossfeed)

        self.assertIsNotNone(specs.ODYSSEUS_1.science)
        assert specs.ODYSSEUS_1.science is not None
        self.assertEqual(len(specs.ODYSSEUS_1.science.experiments), 12)
        self.assertEqual(len(specs.ODYSSEUS_1.science.bay_experiments), 7)
        self.assertEqual(specs.ODYSSEUS_1.science.bay_parts, ("ServiceBay.250.v2",))
        self.assertEqual(specs.ODYSSEUS_1.science.vacuum_experiments, ("magnetometer",))
        self.assertEqual(specs.ODYSSEUS_1.science.science_boxes, 2)

        # Zero marker collision between ODYSSEUS_1 and every other canonical stage.
        od_markers = set(specs.ODYSSEUS_1.identity_parts())
        for other in specs.CANONICAL_STAGES:
            if other is specs.ODYSSEUS_1:
                continue
            self.assertEqual(
                od_markers & set(other.identity_parts()),
                set(),
                msg=f"Marker collision between ODYSSEUS_1 and {other.name}",
            )

        od_parts = [
            _make_part("ntr-gc-25-2"),
            _make_part("sspx-lab-5-1"),
            _make_part("sspx-habitation-5-1"),
            _make_part("sspx-docking-125-1"),
            _make_part("ServiceBay.250.v2"),
            _make_part("Tube4"),
        ]
        p4_parts = [
            _make_part("oops-mk3-lander"),
            _make_part("oops-alr-375"),
            _make_part("liquidEngine3.v2"),
            _make_part("science.module"),
        ]

        # 1. Mated Odysseus 1 + Phoebe 4 stack: both detected, neither is solo when forbidding the other.
        craft_mated, _, _ = _make_craft(parts=[*od_parts, *p4_parts])
        self.assertTrue(phases.is_stage_attached(craft_mated, specs.ODYSSEUS_1))
        self.assertTrue(phases.is_stage_attached(craft_mated, specs.PHOEBE_4))
        self.assertFalse(phases.is_solo(craft_mated, (specs.ODYSSEUS_1,), forbid=(specs.PHOEBE_4,)))
        self.assertFalse(phases.is_solo(craft_mated, (specs.PHOEBE_4,), forbid=(specs.ODYSSEUS_1,)))

        # 2. Solo Odysseus 1: Phoebe 4 absent, Odysseus 1 present and solo.
        craft_od_solo, _, _ = _make_craft(parts=od_parts)
        self.assertTrue(phases.is_stage_attached(craft_od_solo, specs.ODYSSEUS_1))
        self.assertFalse(phases.is_stage_attached(craft_od_solo, specs.PHOEBE_4))
        self.assertTrue(phases.is_solo(craft_od_solo, (specs.ODYSSEUS_1,), forbid=(specs.PHOEBE_4,)))

        # 3. Solo Phoebe 4: Odysseus 1 absent, Phoebe 4 present and solo.
        craft_p4_solo, _, _ = _make_craft(parts=p4_parts)
        self.assertFalse(phases.is_stage_attached(craft_p4_solo, specs.ODYSSEUS_1))
        self.assertTrue(phases.is_stage_attached(craft_p4_solo, specs.PHOEBE_4))
        self.assertTrue(phases.is_solo(craft_p4_solo, (specs.PHOEBE_4,), forbid=(specs.ODYSSEUS_1,)))


if __name__ == "__main__":
    unittest.main()
