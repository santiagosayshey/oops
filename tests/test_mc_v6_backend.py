"""Offline unit tests for Mission Control V6 backend (20 Hz stream fast-loop, slow thread, trail delta, /api/photo)."""

from __future__ import annotations

import asyncio
from datetime import datetime
import math
import os
from pathlib import Path
import sys
import tempfile
import threading
import time
from types import SimpleNamespace
import unittest
from unittest.mock import MagicMock, patch

ROOT = Path(__file__).resolve().parent.parent
MC_DIR = ROOT / "mc"
for p in (str(ROOT), str(MC_DIR)):
    if p not in sys.path:
        sys.path.insert(0, p)

from fastapi.testclient import TestClient  # noqa: E402
from fsw import photo as photo_mod  # noqa: E402
from mc.server import app as app_mod, models, photos as photos_mod, runner, telemetry  # noqa: E402


class _FakeStream:
    """Minimal kRPC Stream double recording rate and serving a mutable value."""

    def __init__(self, getter, *, key: str = "") -> None:
        self._getter = getter
        self.key = key
        self.rate: float = 0.0
        self.removed = False

    def __call__(self):
        if self.removed:
            raise RuntimeError(f"Stream {self.key} already removed")
        return self._getter()

    def remove(self) -> None:
        self.removed = True


class _StrictFastSpaceCenter:
    """SpaceCenter double that FORBIDS unstreamed inline reads of slow/warp properties on the fast loop."""

    def __init__(self, state: dict) -> None:
        self._state = state

    @property
    def rails_warp_factor(self):
        raise AssertionError("Inline sc.rails_warp_factor RPC is forbidden on the fast thread")

    @property
    def physics_warp_factor(self):
        raise AssertionError("Inline sc.physics_warp_factor RPC is forbidden on the fast thread")

    @property
    def vessels(self):
        raise AssertionError("Inline sc.vessels scan is forbidden on the fast thread")

    @property
    def contract_manager(self):
        raise AssertionError("Inline sc.contract_manager RPC is forbidden on the fast thread")

    @property
    def active_vessel(self):
        raise AssertionError("Inline sc.active_vessel RPC is forbidden on the fast thread")

    @property
    def ut(self):
        raise AssertionError("Inline sc.ut RPC is forbidden on the fast thread")

    @property
    def funds(self):
        raise AssertionError("Inline sc.funds RPC is forbidden on the fast thread")

    @property
    def science(self):
        raise AssertionError("Inline sc.science RPC is forbidden on the fast thread")

    @property
    def reputation(self):
        raise AssertionError("Inline sc.reputation RPC is forbidden on the fast thread")


class _StrictFastVessel:
    """Vessel double whose slow attributes raise if touched on the fast thread."""

    def __init__(self, oid: int, name: str, body, state: dict) -> None:
        self._object_id = oid
        self._name = name
        self._state = state
        self.orbit = _StrictFastOrbit(body, state)
        self.control = SimpleNamespace(current_stage=2, throttle=0.75, state=SimpleNamespace(name="full"))
        self.comms = SimpleNamespace(signal_strength=0.98, can_communicate=True)
        self._flight_surf = SimpleNamespace(
            mean_altitude=105_000.0,
            surface_altitude=104_500.0,
            pitch=12.5,
            heading=90.0,
            roll=1.2,
            latitude=0.1,
            longitude=-74.5,
        )
        self._flight_body = SimpleNamespace(vertical_speed=45.0, speed=2100.0)

    @property
    def name(self) -> str:
        return self._name

    @property
    def crew_count(self) -> int:
        return 3

    @property
    def resources(self):
        raise AssertionError("Inline vessel.resources RPC is forbidden on the fast thread")

    @property
    def parts(self):
        raise AssertionError("Inline vessel.parts RPC is forbidden on the fast thread")

    @property
    def mass(self):
        raise AssertionError("Inline vessel.mass RPC is forbidden on the fast thread")

    @property
    def available_thrust(self):
        raise AssertionError("Inline vessel.available_thrust RPC is forbidden on the fast thread")

    def flight(self, ref_frame=None):
        return self._flight_surf if ref_frame is None else self._flight_body

    def position(self, ref_frame):
        raise AssertionError("Inline vessel.position RPC is forbidden on the fast thread")

    def velocity(self, ref_frame):
        raise AssertionError("Inline vessel.velocity RPC is forbidden on the fast thread")

    def rotation(self, ref_frame):
        raise AssertionError("Inline vessel.rotation RPC is forbidden on the fast thread")


class _StrictFastOrbit:
    def __init__(self, body, state: dict) -> None:
        self.body = body
        self._state = state

    @property
    def next_orbit(self):
        raise AssertionError("Inline orbit.next_orbit RPC is forbidden on the fast thread")


class _StrictFastConn:
    """Mock kRPC connection verifying the fast loop uses streams exclusively."""

    def __init__(self, state: dict, vessel: _StrictFastVessel) -> None:
        self._state = state
        self._vessel = vessel
        self.krpc = SimpleNamespace(game_scene=SimpleNamespace(name="flight"))
        self.space_center = _StrictFastSpaceCenter(state)
        self.kerbal_engineer_redux = SimpleNamespace(
            available=True,
            stages=lambda _v: (_ for _ in ()).throw(
                AssertionError("Inline KER stages() is forbidden on the fast thread")
            ),
        )
        self.streams: list[_FakeStream] = []

    def add_stream(self, fn, *args):
        state = self._state
        v = self._vessel
        if fn is getattr:
            target, attr = args
            key = f"{type(target).__name__}.{attr}"
            if target is self.krpc and attr == "game_scene":
                st = _FakeStream(lambda: SimpleNamespace(name=state["scene"]), key=key)
            elif target is self.space_center:
                st = _FakeStream(lambda a=attr: state[a], key=key)
            elif isinstance(target, _StrictFastOrbit):
                st = _FakeStream(lambda a=attr: state["orbit"][a], key=key)
            elif target is v:
                st = _FakeStream(lambda a=attr: state["vessel"][a], key=key)
            elif target is v.control:
                st = _FakeStream(lambda a=attr: state["control"][a], key=key)
            elif target is v.comms:
                st = _FakeStream(lambda a=attr: state["comms"][a], key=key)
            elif target is v._flight_surf:
                st = _FakeStream(lambda a=attr: state["fl_surf"][a], key=key)
            elif target is v._flight_body:
                st = _FakeStream(lambda a=attr: state["fl_body"][a], key=key)
            else:
                # CelestialBody.rotation_angle
                st = _FakeStream(lambda a=attr: state["body"][a], key=key)
        else:
            # Bound method streams: v.position(non_rot), v.velocity(non_rot), v.rotation(non_rot)
            mname = getattr(fn, "__name__", "call")
            st = _FakeStream(lambda m=mname: state["kinematics"][m], key=f"vessel.{mname}")
        self.streams.append(st)
        return st

    def close(self) -> None:
        pass


class TelemetryV6FastLoopTests(unittest.TestCase):
    """Verify fast loop uses zero blocking RPCs, streams V6 fields, and emits incremental trail deltas."""

    def test_fast_stream_loop_zero_inline_rpcs_and_v6_payload(self) -> None:
        kerbin = SimpleNamespace(
            _object_id=10,
            name="Kerbin",
            equatorial_radius=600_000.0,
            reference_frame="kerbin_srf",
            non_rotating_reference_frame="kerbin_nonrot",
        )
        mun = SimpleNamespace(
            _object_id=11,
            name="Mun",
            equatorial_radius=200_000.0,
            reference_frame="mun_srf",
            non_rotating_reference_frame="mun_nonrot",
        )
        state: dict = {
            "scene": "flight",
            "ut": 300_123.456,
            "funds": 1_500_000.0,
            "science": 412.5,
            "reputation": 720.0,
            "rails_warp_factor": 2,
            "physics_warp_factor": 0,
            "active_vessel": None,
            "body": {"rotation_angle": 1.234567},
            "orbit": {
                "body": kerbin,
                "speed": 2245.5,
                "apoapsis_altitude": 110_000.0,
                "periapsis_altitude": 100_000.0,
                "time_to_apoapsis": 620.0,
                "time_to_periapsis": 1520.0,
                "semi_major_axis": 705_000.0,
                "eccentricity": 0.007092,
                "inclination": math.radians(6.25),
                "longitude_of_ascending_node": math.radians(78.5),
                "argument_of_periapsis": math.radians(142.25),
                "true_anomaly": 0.451234,
                "mean_anomaly": 0.440123,
                "time_to_soi_change": 9420.5,
            },
            "vessel": {
                "situation": SimpleNamespace(name="orbiting"),
                "biome": "Shores",
                "met": 312.4,
                "name": "Orion-V6",
                "crew_count": 3,
            },
            "control": {
                "current_stage": 2,
                "throttle": 0.5,
                "state": SimpleNamespace(name="full"),
            },
            "comms": {"signal_strength": 0.95, "can_communicate": True},
            "fl_surf": {
                "mean_altitude": 105_000.0,
                "surface_altitude": 104_500.0,
                "pitch": 5.0,
                "heading": 90.0,
                "roll": 0.5,
                "latitude": 0.05,
                "longitude": -74.5,
            },
            "fl_body": {"vertical_speed": 12.0, "speed": 2070.0},
            "kinematics": {
                "position": (700_000.123, 12_345.678, -50_000.5),
                "velocity": (150.1234, 2200.5678, -12.3456),
                "rotation": (0.1, 0.2, 0.3, 0.9273618),
            },
        }
        vessel = _StrictFastVessel(101, "Orion-V6", kerbin, state)
        state["active_vessel"] = vessel
        conn = _StrictFastConn(state, vessel)

        broker = telemetry.TelemetryBroker(poll_interval_s=0.01)
        # Pre-seed slow-thread cache (simulating independent slow thread swap)
        with broker._slow_lock:
            broker._slow_career = telemetry._SlowCareerSnapshot(
                active_contracts=[models.ContractSummary(title="Orbit Mun")],
                vessels_count=12,
                debris_count=2,
                crew_available=8,
                crew_assigned=4,
            )
            broker._slow_vessel = telemetry._SlowVesselSnapshot(
                vessel_name="Orion-V6",
                body_name="Kerbin",
                stage_dv_ms=1450.2,
                total_dv_ms=2800.5,
                local_twr=1.35,
                resources=[
                    models.ResourceLevel(name="LiquidFuel", label="LF", amount=900.0, max_amount=1000.0)
                ],
                science_stored=4,
                next_orbit=models.NextOrbitSnapshot(
                    body="Mun",
                    pe_m=28_000.0,
                    ap_m=None,
                    time_to_soi_s=9500.0,
                    inc_deg=3.5,
                ),
            )

        published_ws: list[dict] = []
        orig_publish = broker._publish

        def _capture_publish(msg, *, ws_payload=None):
            orig_publish(msg, ws_payload=ws_payload)
            published_ws.append(ws_payload if ws_payload is not None else msg.model_dump())
            idx = len(published_ws)
            if idx == 1:
                # Advance vessel position & UT so tick 2 appends a trail delta point
                state["ut"] = 300_130.0
                state["kinematics"]["position"] = (701_200.0, 12_900.0, -49_500.0)
                state["orbit"]["time_to_soi_change"] = 9414.0
            elif idx == 2:
                # Clear SOI encounter on tick 3 (time_to_soi_change = NaN) without moving enough for trail
                state["ut"] = 300_130.1
                state["orbit"]["time_to_soi_change"] = float("nan")
                state["physics_warp_factor"] = 2
                state["rails_warp_factor"] = 0
            elif idx == 3:
                # Simulate SOI transition to Mun -> must reset trail & emit trail_reset=True
                vessel.orbit.body = mun
                state["orbit"]["body"] = mun
                state["kinematics"]["position"] = (220_000.0, 0.0, 0.0)
                state["ut"] = 309_550.0
            elif idx >= 4:
                broker._stop_event.set()

        with (
            patch.object(broker, "_publish", side_effect=_capture_publish),
            patch.object(telemetry, "read_sfs_career_snapshot", side_effect=AssertionError("SFS read forbidden on fast loop")),
        ):
            broker._stream_loop(conn)

        self.assertGreaterEqual(len(published_ws), 4)

        # Frame 1: initial flight entry -> trail_reset=True with 1-point full trail, next_orbit countdown live
        f1 = published_ws[0]
        self.assertTrue(f1["connected"])
        self.assertAlmostEqual(f1["ut"], 300_123.456, places=2)
        self.assertEqual(f1["rails_warp"], 2)
        self.assertEqual(f1["warp_factor"], 10)
        self.assertFalse(f1["physics_warp"])
        self.assertEqual(f1["physics_warp_factor"], 0)
        self.assertTrue(f1["trail_reset"])
        self.assertEqual(len(f1["trail"]), 1)
        self.assertEqual(f1["trail_delta"], [])
        self.assertEqual(f1["trail"][0]["pos_inertial"], [700_000.12, 12_345.68, -50_000.5])
        self.assertAlmostEqual(f1["trail"][0]["ut"], 300_123.456, places=2)

        v1 = f1["vessel"]
        self.assertAlmostEqual(v1["body_rotation_angle"], 1.234567, places=5)
        self.assertEqual(v1["pos_inertial"], [700_000.12, 12_345.68, -50_000.5])
        self.assertEqual(v1["vel_inertial"], [150.123, 2200.568, -12.346])
        self.assertEqual(v1["rot_inertial"], [0.1, 0.2, 0.3, 0.927362])
        self.assertAlmostEqual(v1["sma_m"], 705_000.0, places=1)
        self.assertAlmostEqual(v1["ecc"], 0.007092, places=6)
        self.assertAlmostEqual(v1["inc_deg"], 6.25, places=3)
        self.assertAlmostEqual(v1["lan_deg"], 78.5, places=3)
        self.assertAlmostEqual(v1["argp_deg"], 142.25, places=3)
        self.assertAlmostEqual(v1["ta_rad"], 0.451234, places=5)
        self.assertAlmostEqual(v1["ma_rad"], 0.440123, places=5)
        # Slow-thread metrics merged cleanly
        self.assertEqual(v1["stage_dv_ms"], 1450.2)
        self.assertEqual(v1["science_stored"], 4)
        self.assertEqual(len(v1["resources"]), 1)
        self.assertEqual(v1["next_orbit"]["body"], "Mun")
        self.assertAlmostEqual(v1["next_orbit"]["time_to_soi_s"], 9420.5, places=1)
        self.assertIsNone(v1["next_orbit"]["ap_m"])

        # Frame 2: incremental delta ONLY (trail=[], trail_delta=[new_pt], trail_reset=False)
        f2 = published_ws[1]
        self.assertFalse(f2["trail_reset"])
        self.assertFalse(f2["trail_unchanged"])
        self.assertEqual(f2["trail"], [])
        self.assertEqual(len(f2["trail_delta"]), 1)
        self.assertGreater(f2["trail_seq"], f1["trail_seq"])
        self.assertAlmostEqual(f2["vessel"]["next_orbit"]["time_to_soi_s"], 9414.0, places=1)

        # Frame 3: no trail change -> trail=[], trail_delta=[], trail_unchanged=True, next_orbit cleared on NaN
        f3 = published_ws[2]
        self.assertFalse(f3["trail_reset"])
        self.assertTrue(f3["trail_unchanged"])
        self.assertEqual(f3["trail"], [])
        self.assertEqual(f3["trail_delta"], [])
        self.assertEqual(f3["trail_seq"], f2["trail_seq"])
        self.assertTrue(f3["physics_warp"])
        self.assertEqual(f3["physics_warp_factor"], 2)
        self.assertEqual(f3["warp_factor"], 3)
        self.assertIsNone(f3["vessel"]["next_orbit"])

        # Frame 4: SOI transition Kerbin -> Mun -> trail_reset=True, slow Kerbin resources NOT leaked onto Mun
        f4 = published_ws[3]
        self.assertTrue(f4["trail_reset"])
        self.assertEqual(f4["vessel"]["body"], "Mun")
        self.assertEqual(len(f4["trail"]), 1)
        self.assertEqual(f4["trail_delta"], [])
        self.assertEqual(f4["vessel"]["resources"], [])
        self.assertIsNone(f4["vessel"]["stage_dv_ms"])
        self.assertGreater(f4["trail_seq"], f3["trail_seq"])

        # Verify all streams created on the fast connection were cleanly removed in finally
        self.assertTrue(all(st.removed for st in conn.streams))

    def test_ws_snapshot_and_slow_subscriber_coalescing(self) -> None:
        async def _run() -> None:
            loop = asyncio.get_running_loop()
            broker = telemetry.TelemetryBroker()
            broker._loop = loop
            career = models.CareerSnapshot(source="live")

            # Seed 2 points into broker trail before subscriber connects
            pt0 = models.TrajectoryPoint(
                t=0.0, ut=100.0, lat=0.0, lon=0.0, alt_asl=100.0, alt_agl=0.0, speed=0.0,
                pos_inertial=[600_100.0, 0.0, 0.0],
            )
            pt1 = models.TrajectoryPoint(
                t=1.0, ut=101.0, lat=0.0, lon=0.1, alt_asl=200.0, alt_agl=100.0, speed=50.0,
                pos_inertial=[600_200.0, 50.0, 0.0],
            )
            broker._trail.extend([pt0, pt1])
            broker._pending_trail_reset = True
            broker._trail_seq = 2
            broker._publish_frame(
                ts=1.0, ut=101.0, connected=True, scene="flight", warp_factor=1,
                rails_warp=0, physics_warp=False, physics_warp_factor=0,
                career=career, vessel=None, guidance=None,
            )

            q, snap = broker.subscribe_with_snapshot()
            self.assertTrue(snap["trail_reset"])
            self.assertEqual(len(snap["trail"]), 2)
            self.assertEqual(snap["trail_delta"], [])
            self.assertEqual(snap["trail_seq"], 2)

            # Overflow queue (maxsize=16) with 20 delta frames without draining
            for i in range(20):
                pt = models.TrajectoryPoint(
                    t=float(i + 2), ut=102.0 + i, lat=0.0, lon=0.1, alt_asl=300.0 + i,
                    alt_agl=200.0 + i, speed=100.0, pos_inertial=[600_300.0 + i, 0.0, 0.0],
                )
                broker._trail.append(pt)
                broker._pending_trail_delta.append(pt)
                broker._trail_seq += 1
                broker._publish_frame(
                    ts=2.0 + i, ut=102.0 + i, connected=True, scene="flight", warp_factor=1,
                    rails_warp=0, physics_warp=False, physics_warp_factor=0,
                    career=career, vessel=None, guidance=None,
                )
            await asyncio.sleep(0.02)

            # Drain all queued messages and verify all 20 delta points survived coalescing
            received_deltas: list[dict] = []
            while not q.empty():
                frame = q.get_nowait()
                self.assertEqual(frame["trail"], [])
                received_deltas.extend(frame["trail_delta"])
            self.assertEqual(len(received_deltas), 20)
            self.assertEqual([p["ut"] for p in received_deltas], [102.0 + i for i in range(20)])

        asyncio.run(_run())

    def test_read_next_orbit_elliptical_vs_hyperbolic(self) -> None:
        # Elliptical Kerbin return patch -> ap_m populated
        orb_ell = SimpleNamespace(
            time_to_soi_change=1234.567,
            next_orbit=SimpleNamespace(
                body=SimpleNamespace(name="Kerbin"),
                periapsis_altitude=35_000.0,
                apoapsis_altitude=11_400_000.0,
                eccentricity=0.88,
                inclination=math.radians(1.5),
            ),
        )
        snap_ell = telemetry._read_next_orbit(orb_ell)
        self.assertIsNotNone(snap_ell)
        assert snap_ell is not None
        self.assertEqual(snap_ell.body, "Kerbin")
        self.assertEqual(snap_ell.pe_m, 35_000.0)
        self.assertEqual(snap_ell.ap_m, 11_400_000.0)
        self.assertAlmostEqual(snap_ell.time_to_soi_s, 1234.57, places=2)
        self.assertAlmostEqual(snap_ell.inc_deg, 1.5, places=3)

        # Hyperbolic Mun flyby -> ap_m is None
        orb_hyp = SimpleNamespace(
            time_to_soi_change=8500.0,
            next_orbit=SimpleNamespace(
                body=SimpleNamespace(name="Mun"),
                periapsis_altitude=45_000.0,
                apoapsis_altitude=-900_000.0,
                eccentricity=1.42,
                inclination=math.radians(4.2),
            ),
        )
        snap_hyp = telemetry._read_next_orbit(orb_hyp)
        self.assertIsNotNone(snap_hyp)
        assert snap_hyp is not None
        self.assertEqual(snap_hyp.body, "Mun")
        self.assertIsNone(snap_hyp.ap_m)
        self.assertEqual(snap_hyp.pe_m, 45_000.0)

        # No encounter -> None
        self.assertIsNone(telemetry._read_next_orbit(SimpleNamespace(next_orbit=None)))

    def test_slow_poll_loop_populates_career_and_vessel_snapshots(self) -> None:
        broker = telemetry.TelemetryBroker(slow_poll_interval_s=0.05)

        body = SimpleNamespace(
            name="Kerbin",
            equatorial_radius=600_000.0,
            gravitational_parameter=3.5316e12,
        )
        orb = SimpleNamespace(
            body=body,
            time_to_soi_change=4321.0,
            next_orbit=SimpleNamespace(
                body=SimpleNamespace(name="Mun"),
                periapsis_altitude=22_000.0,
                apoapsis_altitude=-500_000.0,
                eccentricity=1.35,
                inclination=math.radians(2.5),
            ),
        )
        res_amounts = {"LiquidFuel": (360.0, 400.0), "ElectricCharge": (195.0, 200.0)}
        resources = SimpleNamespace(
            max=lambda k: res_amounts.get(k, (0.0, 0.0))[1],
            amount=lambda k: res_amounts.get(k, (0.0, 0.0))[0],
        )
        sci_mod = SimpleNamespace(
            field_list=[SimpleNamespace(gui_name="Status", value="3 experiments stored")]
        )
        vessel = SimpleNamespace(
            name="Artemis-V6",
            orbit=orb,
            mass=10_000.0,
            available_thrust=200_000.0,
            control=SimpleNamespace(current_stage=1),
            resources=resources,
            parts=SimpleNamespace(modules_with_name=lambda _n: [sci_mod]),
            flight=lambda: SimpleNamespace(mean_altitude=80_000.0),
        )
        contract = SimpleNamespace(
            title="Explore Mun",
            state=SimpleNamespace(name="Active"),
            parameters=[SimpleNamespace(title="Orbit Mun", completed=True)],
        )
        vessels_list = [
            SimpleNamespace(type=SimpleNamespace(name="ship"), crew_count=2),
            SimpleNamespace(type=SimpleNamespace(name="debris"), crew_count=0),
        ]
        ker_stage = SimpleNamespace(number=1, delta_v=1120.4, total_delta_v=2400.8, twr=2.1)
        conn = SimpleNamespace(
            krpc=SimpleNamespace(game_scene=SimpleNamespace(name="flight")),
            space_center=SimpleNamespace(
                contract_manager=SimpleNamespace(active_contracts=[contract]),
                vessels=vessels_list,
                active_vessel=vessel,
            ),
            kerbal_engineer_redux=SimpleNamespace(available=True, stages=lambda _v: [ker_stage]),
        )

        # Stop after the first slow poll iteration completes via wake wait hook
        orig_wait = broker._slow_wake_event.wait

        def _stop_after_one(*_a, **_kw):
            broker._stop_event.set()
            return False

        with (
            patch.object(broker._slow_wake_event, "wait", side_effect=_stop_after_one),
            patch.object(
                telemetry,
                "read_sfs_career_snapshot",
                return_value=models.CareerSnapshot(source="save", crew_available=6, crew_assigned=2),
            ),
        ):
            broker._slow_poll_loop(conn)

        self.assertIsNotNone(orig_wait)
        sc_snap, sv_snap = broker._get_slow_snapshots()
        self.assertEqual(sc_snap.vessels_count, 2)
        self.assertEqual(sc_snap.debris_count, 1)
        self.assertEqual(sc_snap.crew_available, 6)
        self.assertEqual(sc_snap.crew_assigned, 2)
        self.assertEqual(len(sc_snap.active_contracts), 1)
        self.assertEqual(sc_snap.active_contracts[0].title, "Explore Mun")

        self.assertIsNotNone(sv_snap)
        assert sv_snap is not None
        self.assertEqual(sv_snap.vessel_name, "Artemis-V6")
        self.assertEqual(sv_snap.body_name, "Kerbin")
        self.assertEqual(sv_snap.stage_dv_ms, 1120.4)
        self.assertEqual(sv_snap.total_dv_ms, 2400.8)
        self.assertIsNotNone(sv_snap.local_twr)
        self.assertEqual(sv_snap.science_stored, 3)
        self.assertEqual(len(sv_snap.resources), 2)
        self.assertIsNotNone(sv_snap.next_orbit)
        assert sv_snap.next_orbit is not None
        self.assertEqual(sv_snap.next_orbit.body, "Mun")
        self.assertIsNone(sv_snap.next_orbit.ap_m)


class LivePhotoApiAndRoutingTests(unittest.TestCase):
    """Verify POST /api/photo, lock serialization, 409 guards, and OOPS_PHOTO_RUN_ID routing."""

    def test_photo_run_id_env_and_sanitization(self) -> None:
        with patch.dict(os.environ, {}, clear=False):
            os.environ.pop(photo_mod.PHOTO_RUN_ID_ENV, None)
            self.assertEqual(
                photo_mod.resolve_photo_run_id("manual/20261223"),
                "manual/20261223",
            )
            self.assertEqual(
                photo_mod.resolve_photo_run_id("../../etc/passwd"),
                "etc/passwd",
            )
        with patch.dict(os.environ, {photo_mod.PHOTO_RUN_ID_ENV: "20261223_120000_orion_abcd1234"}):
            self.assertEqual(
                photo_mod.resolve_photo_run_id("fallback_id", use_env=True),
                "20261223_120000_orion_abcd1234",
            )
            self.assertEqual(
                photo_mod.resolve_photo_run_id("manual/20261223", use_env=False),
                "manual/20261223",
            )

    def test_capture_photo_offline_and_wrong_scene_return_409(self) -> None:
        fake_broker = telemetry.TelemetryBroker()
        app = app_mod.create_app(telemetry_broker=fake_broker)

        with TestClient(app) as client:
            with patch.object(telemetry, "connect", side_effect=RuntimeError("refused")):
                res_off = client.post("/api/photo", json={"label": "test"})
            self.assertEqual(res_off.status_code, 409)

            mock_conn = MagicMock()
            mock_conn.krpc.game_scene.name = "editor_vab"
            with patch.object(telemetry, "connect", return_value=mock_conn):
                res_vab = client.post("/api/photo")
            self.assertEqual(res_vab.status_code, 409)
            mock_conn.close.assert_called_once()

    def test_capture_photo_flight_stages_without_midflight_webp_and_serves_gallery(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tdir = Path(tmp).resolve()
            ksp_dir = tdir / "ksp_shots"
            scratch_photos_dir = tdir / "scratch" / "photos"
            missions_dir = tdir / "missions"
            meta_file = tdir / "logs" / "photo_ops_meta.json"
            (missions_dir / "ares_3").mkdir(parents=True)
            (missions_dir / "archive").mkdir(parents=True)

            png_bytes = b"\x89PNG\r\n\x1a\n" + (b"\x00" * 64) + photo_mod._PNG_IEND

            def _fake_screenshot(win_path: str, scale: int) -> None:
                rel = win_path.split("/oops_tmp/", 1)[1]
                out = ksp_dir / "oops_tmp" / rel
                out.parent.mkdir(parents=True, exist_ok=True)
                out.write_bytes(png_bytes)

            def _mk_conn():
                c = MagicMock()
                c.krpc.game_scene.name = "flight"
                c.space_center.ui_visible = True
                c.space_center.screenshot.side_effect = _fake_screenshot
                return c

            fake_broker = telemetry.TelemetryBroker()
            app = app_mod.create_app(telemetry_broker=fake_broker)

            with (
                patch.object(photo_mod, "KSP_SCREENSHOTS_WSL", ksp_dir),
                patch.object(photo_mod, "SCRATCH_PHOTOS_DIR", scratch_photos_dir),
                patch.object(telemetry, "SCRATCH_PHOTOS_DIR", scratch_photos_dir),
                patch.object(telemetry, "ROOT", tdir),
                patch.object(photos_mod, "ROOT", tdir),
                patch.object(photos_mod, "MISSIONS_DIR", missions_dir),
                patch.object(photos_mod, "PHOTO_META_PATH", meta_file),
                patch.object(photos_mod, "_META_CACHE", None),
                patch.object(runner, "ROOT", tdir),
                patch.object(runner, "MISSIONS_DIR", missions_dir),
                patch.object(photo_mod.time, "sleep", return_value=None),
                patch.object(photo_mod.shutil, "which", return_value=None),
                patch.object(telemetry.shutil, "which", return_value=None),
                patch.object(
                    telemetry,
                    "convert_mission_screenshots_async",
                    side_effect=AssertionError("Mid-flight WebP conversion must NOT run during POST /api/photo"),
                ),
                patch.object(telemetry, "connect", side_effect=lambda **_kw: _mk_conn()),
            ):
                with TestClient(app) as client:
                    # 1. No active run -> staged PNG in oops_tmp/<YYYYMMDD>/ (zero mid-flight WebP encoding)
                    r1 = client.post("/api/photo", json={"label": "Max Q", "hide_ui": True, "scale": 2})
                    self.assertEqual(r1.status_code, 200, r1.text)
                    d1 = r1.json()
                    today = datetime.now().strftime("%Y%m%d")
                    self.assertTrue(d1["ok"])
                    self.assertIsNone(d1["run_id"])
                    self.assertTrue(d1["path"].startswith(f"scratch/photos/{today}/"), d1["path"])
                    self.assertIn("max_q", d1["filename"])
                    self.assertFalse(d1["converting"])
                    self.assertEqual(d1["status"], "staged_png")
                    self.assertTrue(d1["staged_rel_path"].startswith(f"oops_tmp/{today}/"))
                    self.assertTrue(Path(d1["staging_path"]).is_file())
                    self.assertFalse((scratch_photos_dir / today / d1["filename"]).exists())

                    # 2. Active runs (HANDOVER parent + RUNNING folder child) -> picks RUNNING child mission dir
                    rm = app.state.runner
                    with rm._lock:
                        p_info = models.RunInfo(
                            run_id="parent1", script="parent", script_path="missions/p.py",
                            status="HANDOVER", started_at=100.0, log_path="missions/archive/logs/p.log",
                        )
                        c_info = models.RunInfo(
                            run_id="child2", script="ares_3/child", script_path="missions/ares_3/child.py",
                            status="RUNNING", started_at=200.0, log_path="missions/ares_3/logs/c.log",
                        )
                        rm._runs["parent1"] = runner._ManagedRun(
                            info=p_info, script_abs_path=missions_dir / "p.py",
                            base_no_warp=False, base_verbose=False, base_dry_run=False,
                            mission_dir=missions_dir / "archive",
                            photo_run_id="20261223_100000_parent_parent1",
                        )
                        rm._runs["child2"] = runner._ManagedRun(
                            info=c_info, script_abs_path=missions_dir / "ares_3" / "child.py",
                            base_no_warp=False, base_verbose=False, base_dry_run=False,
                            mission_dir=missions_dir / "ares_3",
                            photo_run_id="20261223_100500_ares_3__child_child2",
                        )
                        rm._run_order.extend(["parent1", "child2"])

                    r2 = client.post("/api/photo")
                    self.assertEqual(r2.status_code, 200, r2.text)
                    d2 = r2.json()
                    self.assertEqual(d2["run_id"], "20261223_100500_ares_3__child_child2")
                    self.assertFalse(d2["converting"])
                    self.assertEqual(d2["status"], "staged_png")
                    self.assertTrue(
                        d2["path"].startswith("missions/ares_3/screenshots/20261223_100500_ares_3__child_child2/"),
                        d2["path"],
                    )

                    # 3. GET /api/photos lists staged PNGs from oops_tmp/ and serves them safely via /api/photos/file
                    gl_all = client.get("/api/photos", params={"scope": "all"})
                    self.assertEqual(gl_all.status_code, 200, gl_all.text)
                    gdata = gl_all.json()
                    self.assertEqual(gdata["staged_count"], 2)
                    self.assertEqual(len(gdata["photos"]), 2)
                    self.assertEqual(gdata["active_run_id"], "20261223_100500_ares_3__child_child2")

                    gl_active = client.get("/api/photos", params={"scope": "active"})
                    self.assertEqual(gl_active.status_code, 200)
                    self.assertEqual(len(gl_active.json()["photos"]), 1)
                    self.assertEqual(gl_active.json()["photos"][0]["filename"], d2["filename"])

                    # Serve staged PNG via GET /api/photos/file
                    img_res = client.get(d1["file_url"])
                    self.assertEqual(img_res.status_code, 200)
                    self.assertEqual(img_res.content, png_bytes)

                    # Path traversal & non-screenshot paths rejected with 400
                    for bad_path in (
                        "../HANDOFF.md",
                        "oops_tmp/../../etc/passwd.png",
                        "missions/ares_3/child.py",
                        "/etc/passwd.png",
                        "missions/ares_3/logs/c.log",
                    ):
                        bad_res = client.get("/api/photos/file", params={"path": bad_path})
                        self.assertEqual(bad_res.status_code, 400, f"Expected 400 for {bad_path}, got {bad_res.status_code}")

                    # 4. Explicit deferred archiving converts staged PNGs into final destinations
                    arch_res = client.post("/api/photos/archive", json={"scope": "all"})
                    self.assertEqual(arch_res.status_code, 200, arch_res.text)
                    self.assertEqual(arch_res.json()["converted"], 2)

                    gl_after = client.get("/api/photos", params={"scope": "all"}).json()
                    self.assertEqual(gl_after["staged_count"], 0)
                    self.assertEqual(gl_after["archived_count"], 2)
                    # Serve archived file via /api/photos/file
                    first_arch_url = gl_after["photos"][0]["url"]
                    self.assertEqual(client.get(first_arch_url).status_code, 200)

            self.assertFalse((tdir / "screenshots").exists())
            self.assertTrue((scratch_photos_dir / today / d1["filename"]).is_file())
            self.assertTrue(
                (missions_dir / "ares_3" / "screenshots" / "20261223_100500_ares_3__child_child2" / d2["filename"]).is_file()
            )

    def test_runner_passes_oops_photo_run_id_and_mission_dir_to_subprocess(self) -> None:
        import json

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            mdir = root / "missions"
            slug_dir = mdir / "ares_5"
            slug_dir.mkdir(parents=True)
            out_flat = root / "captured_flat.json"
            out_slug = root / "captured_slug.json"
            probe_body = (
                "import json, os\n"
                "open({out!r}, 'w').write(json.dumps({{"
                "'photo_id': os.environ.get('OOPS_PHOTO_RUN_ID', ''), "
                "'mission_dir': os.environ.get('OOPS_MISSION_DIR', ''), "
                "'log_path': os.environ.get('OOPS_LOG_PATH', '')"
                "}}))\n"
            )
            (mdir / "photo_env_probe.py").write_text(probe_body.format(out=str(out_flat)), encoding="utf-8")
            (slug_dir / "rover_probe.py").write_text(probe_body.format(out=str(out_slug)), encoding="utf-8")

            rm = runner.RunManager(telemetry=MagicMock())
            with (
                patch.object(runner, "ROOT", root),
                patch.object(runner, "MISSIONS_DIR", mdir),
                patch.object(runner, "PYTHON", sys.executable),
            ):
                try:
                    info_flat = rm.start_run(models.StartRunRequest(script="photo_env_probe.py"))
                    deadline = time.monotonic() + 5.0
                    while time.monotonic() < deadline:
                        cur = rm.get_run(info_flat.run_id)
                        if cur is not None and cur.status == "DONE":
                            break
                        time.sleep(0.02)
                    self.assertTrue(out_flat.is_file())
                    flat_env = json.loads(out_flat.read_text(encoding="utf-8"))
                    self.assertTrue(flat_env["photo_id"].endswith(f"_photo_env_probe_{info_flat.run_id}"), flat_env)
                    self.assertEqual(Path(flat_env["mission_dir"]).resolve(), (mdir / "archive").resolve())
                    self.assertEqual(Path(flat_env["log_path"]).parent.resolve(), (mdir / "archive" / "logs").resolve())

                    info_slug = rm.start_run(models.StartRunRequest(script="ares_5/rover_probe.py"))
                    deadline = time.monotonic() + 5.0
                    while time.monotonic() < deadline:
                        cur = rm.get_run(info_slug.run_id)
                        if cur is not None and cur.status == "DONE":
                            break
                        time.sleep(0.02)
                    self.assertTrue(out_slug.is_file())
                    slug_env = json.loads(out_slug.read_text(encoding="utf-8"))
                    self.assertTrue(slug_env["photo_id"].endswith(f"_ares_5__rover_probe_{info_slug.run_id}"), slug_env)
                    self.assertEqual(Path(slug_env["mission_dir"]).resolve(), slug_dir.resolve())
                    self.assertEqual(Path(slug_env["log_path"]).parent.resolve(), (slug_dir / "logs").resolve())
                finally:
                    rm.shutdown()

    def test_capture_photo_serializes_concurrent_calls(self) -> None:
        in_flight = 0
        max_concurrent = 0
        probe_lock = threading.Lock()
        results: list[models.PhotoResponse] = []

        def _slow_take(*_args, filename=None, **_kwargs):
            nonlocal in_flight, max_concurrent
            with probe_lock:
                in_flight += 1
                max_concurrent = max(max_concurrent, in_flight)
            time.sleep(0.05)
            with probe_lock:
                in_flight -= 1
            return Path(f"/tmp/{filename or 'shot.png'}")

        def _mk_conn():
            c = MagicMock()
            c.krpc.game_scene.name = "flight"
            return c

        with (
            patch.object(telemetry, "connect", side_effect=lambda **_kw: _mk_conn()),
            patch.object(telemetry, "take_screenshot", side_effect=_slow_take),
            patch.object(telemetry, "record_photo_meta"),
            patch.object(telemetry, "convert_mission_screenshots_async"),
        ):
            def _worker(lbl: str) -> None:
                results.append(telemetry.capture_photo_krpc(label=lbl))

            t1 = threading.Thread(target=_worker, args=("shot_a",))
            t2 = threading.Thread(target=_worker, args=("shot_b",))
            t1.start()
            t2.start()
            t1.join(timeout=3.0)
            t2.join(timeout=3.0)

        self.assertEqual(max_concurrent, 1)
        self.assertEqual(len(results), 2)
        self.assertNotEqual(results[0].filename, results[1].filename)

    def test_runner_archives_deferred_staged_photos_on_mission_exit(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            mdir = root / "missions"
            slug_dir = mdir / "ares_5"
            slug_dir.mkdir(parents=True)
            ksp_dir = root / "ksp_shots"
            meta_file = root / "logs" / "photo_ops_meta.json"
            png_bytes = b"\x89PNG\r\n\x1a\n" + (b"\x00" * 64) + photo_mod._PNG_IEND
            # Subprocess creates a staged manual PNG inside oops_tmp/$OOPS_PHOTO_RUN_ID and exits 0
            (slug_dir / "photo_exit_probe.py").write_text(
                (
                    "import os\n"
                    "from pathlib import Path\n"
                    f"out = Path({str(ksp_dir)!r}) / 'oops_tmp' / os.environ['OOPS_PHOTO_RUN_ID'] / 'manual_120000_01_exit.png'\n"
                    "out.parent.mkdir(parents=True, exist_ok=True)\n"
                    f"out.write_bytes({png_bytes!r})\n"
                ),
                encoding="utf-8",
            )
            rm = runner.RunManager(telemetry=MagicMock())
            with (
                patch.object(runner, "ROOT", root),
                patch.object(runner, "MISSIONS_DIR", mdir),
                patch.object(runner, "PYTHON", sys.executable),
                patch.object(photo_mod, "KSP_SCREENSHOTS_WSL", ksp_dir),
                patch.object(photo_mod.shutil, "which", return_value=None),
                patch.object(photos_mod, "ROOT", root),
                patch.object(photos_mod, "MISSIONS_DIR", mdir),
                patch.object(photos_mod, "PHOTO_META_PATH", meta_file),
                patch.object(photos_mod, "_META_CACHE", None),
            ):
                try:
                    info = rm.start_run(models.StartRunRequest(script="ares_5/photo_exit_probe.py"))
                    photo_id = rm.photo_targets_by_id()
                    deadline = time.monotonic() + 5.0
                    archived_file: Path | None = None
                    while time.monotonic() < deadline:
                        shots = list((slug_dir / "screenshots").rglob("manual_120000_01_exit.png"))
                        if shots:
                            archived_file = shots[0]
                            break
                        time.sleep(0.03)
                    self.assertIsNotNone(photo_id)
                    self.assertIsNotNone(archived_file, "Deferred staged PNG was not archived on mission exit")
                finally:
                    rm.shutdown()


class MissionDisplayNameTests(unittest.TestCase):
    """Verify AST MISSION_NAME, Mission('...') extraction, deduplicated fallback, and RunInfo.mission_name."""

    def test_ast_mission_name_precedence_and_fallbacks(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            mdir = root / "missions"
            (mdir / "olympus_helios").mkdir(parents=True)
            (mdir / "orion_3_ft1").mkdir(parents=True)
            (mdir / "ares_3").mkdir(parents=True)
            (mdir / "archive").mkdir(parents=True)

            # (a) Module-level MISSION_NAME overrides Mission("...")
            p_const = mdir / "olympus_helios" / "olympus_helios.py"
            p_const.write_text(
                'MISSION_NAME = "Olympus Cargo Sortie"\n'
                'with Mission("Ignored Title") as mission:\n'
                '    mission.step("ascent")\n',
                encoding="utf-8",
            )
            self.assertEqual(
                runner.extract_mission_display_name(p_const, "olympus_helios/olympus_helios.py"),
                "Olympus Cargo Sortie",
            )

            # (b) First string literal argument of Mission("...") when MISSION_NAME absent
            p_call = mdir / "orion_3_ft1" / "orion_3_ft1.py"
            p_call.write_text(
                'with fsw.Mission("Orion 3 FT-1", contract=None) as mission:\n'
                '    mission.step("launch")\n',
                encoding="utf-8",
            )
            self.assertEqual(
                runner.extract_mission_display_name(p_call, "orion_3_ft1/orion_3_ft1.py"),
                "Orion 3 FT-1",
            )

            # (c) Deduplicated filename fallbacks when neither MISSION_NAME nor Mission("...") is present
            p_dup = mdir / "olympus_helios" / "olympus_helios_fallback.py"
            p_dup.write_text('"""No Mission call."""\n', encoding="utf-8")
            self.assertEqual(
                runner.extract_mission_display_name(p_dup, "olympus_helios/olympus_helios.py"),
                "Olympus Helios",
            )
            self.assertEqual(
                models.format_mission_fallback_name("orion_3_ft1/orion_3_ft1_phoebe.py"),
                "Orion 3 FT1 Phoebe",
            )
            self.assertEqual(
                models.format_mission_fallback_name("ares_3/orbiter.py"),
                "Ares 3 Orbiter",
            )
            self.assertEqual(
                models.format_mission_fallback_name("archive/athena_3_ft1.py"),
                "Athena 3 FT1",
            )

            # RunInfo defaults mission_name cleanly from script when omitted
            ri = models.RunInfo(
                run_id="r1",
                script="olympus_helios/olympus_helios",
                script_path="missions/olympus_helios/olympus_helios.py",
                status="RUNNING",
                started_at=1.0,
                log_path="missions/olympus_helios/logs/r1.log",
            )
            self.assertEqual(ri.mission_name, "Olympus Helios")
            self.assertEqual(ri.script, "olympus_helios/olympus_helios")

            # list_missions() exposes clean MissionScriptInfo.name while keeping path intact
            rm = runner.RunManager(telemetry=MagicMock())
            with patch.object(runner, "ROOT", root), patch.object(runner, "MISSIONS_DIR", mdir):
                listed = {m.path: m for m in rm.list_missions()}
                self.assertEqual(
                    listed["missions/olympus_helios/olympus_helios.py"].name,
                    "Olympus Cargo Sortie",
                )
                self.assertEqual(
                    listed["missions/orion_3_ft1/orion_3_ft1.py"].name,
                    "Orion 3 FT-1",
                )
                self.assertEqual(
                    listed["missions/olympus_helios/olympus_helios_fallback.py"].name,
                    "Olympus Helios Fallback",
                )


if __name__ == "__main__":
    unittest.main()
