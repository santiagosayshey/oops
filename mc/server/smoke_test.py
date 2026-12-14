"""Offline smoke test for OOPS Mission Control V5 FastAPI + SvelteKit bundle."""

from __future__ import annotations

import base64
import json
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
MC_DIR = ROOT / "mc"
for p in (str(ROOT), str(MC_DIR)):
    if p not in sys.path:
        sys.path.insert(0, p)

from fastapi.testclient import TestClient  # noqa: E402
from server.app import create_app  # noqa: E402
from server.flights import FlightStore  # noqa: E402


def _verify_synthetic_v2_multiphase() -> None:
    """Verify Schema v2 multi-phase segmentation & related sibling UT matching."""
    with tempfile.TemporaryDirectory() as tmp:
        tdir = Path(tmp)
        ut0 = 41120400.0
        primary = tdir / "orion_v2_test.jsonl"
        lines = [
            {
                "type": "meta",
                "schema": 2,
                "mission": "Orion Test",
                "mission_group": "orion_test",
                "vessel": "Orion Test",
                "kind": "mission",
                "started_at": "2026-12-15T10:00:00",
                "ut_start": ut0,
                "body": "Kerbin",
            },
            # 01 Ascent (Kerbin tactical)
            *[
                {
                    "type": "sample",
                    "t": i * 10.0,
                    "ut": ut0 + i * 10.0,
                    "phase": "ascent",
                    "body": "Kerbin",
                    "sit": "flying",
                    "lat": -0.09,
                    "lon": -74.5 + i * 0.4,
                    "alt": 100.0 + i * 9000.0,
                    "radar": 100.0 + i * 9000.0,
                    "spd": 100.0 + i * 250.0,
                    "vspd": 150.0,
                    "hspd": 200.0,
                    "pitch": 70.0 - i * 8.0,
                    "hdg": 90.0,
                    "roll": 0.0,
                    "thr": 1.0,
                    "thrust_kn": 1200.0,
                    "stage": 4,
                    "dv": 3200.0 - i * 350.0,
                    "fuel_pct": 95.0 - i * 10.0,
                    "ec_pct": 100.0,
                    "ap": 100000.0,
                    "pe": -500000.0,
                }
                for i in range(6)
            ],
            # 02 Kerbin Orbit
            *[
                {
                    "type": "sample",
                    "t": 300.0 + i * 100.0,
                    "ut": ut0 + 300.0 + i * 100.0,
                    "phase": "orbit",
                    "body": "Kerbin",
                    "sit": "orbiting",
                    "lat": 0.0,
                    "lon": -40.0 + i * 25.0,
                    "alt": 120000.0,
                    "radar": 120000.0,
                    "spd": 2210.0,
                    "ospd": 2210.0,
                    "thr": 0.0,
                    "dv": 2600.0,
                    "fuel_pct": 85.0,
                    "ap": 122000.0,
                    "pe": 120000.0,
                    "sma": 721000.0,
                    "ecc": 0.0014,
                    "inc": 6.0,
                    "lan": 78.0,
                    "argp": 10.0,
                    "ma": i * 0.6,
                    "ta": i * 0.6,
                }
                for i in range(5)
            ],
            # 03 TMI Transfer
            *[
                {
                    "type": "sample",
                    "t": 2000.0 + i * 3600.0,
                    "ut": ut0 + 2000.0 + i * 3600.0,
                    "phase": "tmi_transfer",
                    "body": "Kerbin",
                    "sit": "orbiting",
                    "lat": 2.0,
                    "lon": 10.0 + i * 12.0,
                    "alt": 500000.0 + i * 8000000.0,
                    "spd": 1800.0 - i * 220.0,
                    "ospd": 1800.0 - i * 220.0,
                    "thr": 1.0 if i == 0 else 0.0,
                    "thrust_kn": 60.0 if i == 0 else 0.0,
                    "dv": 1700.0,
                    "fuel_pct": 62.0,
                    "ap": 47000000.0,
                    "pe": 120000.0,
                    "sma": 24160000.0,
                    "ecc": 0.97,
                    "inc": 6.0,
                    "lan": 78.0,
                    "argp": 35.0,
                    "ma": 0.1 + i * 0.3,
                    "ta": 0.2 + i * 0.4,
                }
                for i in range(5)
            ],
            # 04 Minmus Orbit (with target snapshot)
            *[
                {
                    "type": "sample",
                    "t": 40000.0 + i * 120.0,
                    "ut": ut0 + 40000.0 + i * 120.0,
                    "phase": "minmus_orbit",
                    "body": "Minmus",
                    "sit": "orbiting",
                    "lat": 0.2,
                    "lon": -90.0 + i * 30.0,
                    "alt": 45000.0,
                    "radar": 44000.0,
                    "spd": 139.0,
                    "ospd": 139.0,
                    "thr": 0.0,
                    "dv": 1200.0,
                    "fuel_pct": 55.0,
                    "ap": 45200.0,
                    "pe": 44800.0,
                    "sma": 105000.0,
                    "ecc": 0.002,
                    "inc": 5.0,
                    "lan": 12.0,
                    "argp": 40.0,
                    "ma": i * 0.5,
                    "ta": i * 0.5,
                    "tgt": {
                        "name": "Phoebe Test",
                        "body": "Minmus",
                        "sma": 85000.0,
                        "ecc": 0.01,
                        "inc": 5.0,
                        "lan": 12.0,
                        "argp": 40.0,
                        "ma": i * 0.65,
                        "ap": 26000.0,
                        "pe": 24000.0,
                        "dist_m": 20100.0,
                    },
                }
                for i in range(5)
            ],
            # 05 Minmus Landing
            *[
                {
                    "type": "sample",
                    "t": 42000.0 + i * 15.0,
                    "ut": ut0 + 42000.0 + i * 15.0,
                    "phase": "landing",
                    "body": "Minmus",
                    "sit": "landed" if i == 4 else "sub_orbital",
                    "lat": -0.01,
                    "lon": -42.0 + i * 0.1,
                    "alt": max(0.0, 6000.0 - i * 1500.0),
                    "radar": max(0.0, 5950.0 - i * 1490.0),
                    "spd": max(0.0, 120.0 - i * 30.0),
                    "vspd": -20.0 if i < 4 else 0.0,
                    "hspd": max(0.0, 100.0 - i * 25.0),
                    "thr": 0.4 if i < 4 else 0.0,
                    "pitch": 85.0,
                    "dv": 950.0 - i * 40.0,
                    "fuel_pct": 48.0,
                }
                for i in range(5)
            ],
            # 06 Kerbin Reentry
            *[
                {
                    "type": "sample",
                    "t": 90000.0 + i * 20.0,
                    "ut": ut0 + 90000.0 + i * 20.0,
                    "phase": "reentry",
                    "body": "Kerbin",
                    "sit": "flying",
                    "lat": -0.05,
                    "lon": -80.0 + i * 1.1,
                    "alt": 65000.0 - i * 15000.0,
                    "radar": 65000.0 - i * 15000.0,
                    "spd": 2200.0 - i * 500.0,
                    "vspd": -120.0,
                    "mach": 6.5 - i * 1.5,
                    "q_kpa": 5.0 + i * 4.0,
                    "g": 2.4,
                    "skin_k": 1400.0,
                    "thr": 0.0,
                    "ap": 80000.0,
                    "pe": 32000.0,
                }
                for i in range(5)
            ],
            {
                "type": "event",
                "t": 42060.0,
                "ut": ut0 + 42060.0,
                "phase": "landing",
                "body": "Minmus",
                "label": "Touchdown Flats",
                "lat": -0.01,
                "lon": -41.6,
                "alt": 0.0,
                "radar": 2.1,
            },
        ]
        primary.write_text("\n".join(json.dumps(r) for r in lines) + "\n", encoding="utf-8")

        sibling = tdir / "orion_v2_test_phoebe.jsonl"
        sib_lines = [
            {
                "type": "meta",
                "schema": 2,
                "mission": "Orion Test Phoebe",
                "mission_group": "orion_test",
                "vessel": "Phoebe Test",
                "kind": "mission",
                "started_at": "2026-12-15T12:00:00",
                "ut_start": ut0 + 40000.0,
                "body": "Minmus",
            },
            {
                "type": "sample",
                "t": 0.0,
                "ut": ut0 + 40000.0,
                "phase": "landing",
                "body": "Minmus",
                "sit": "sub_orbital",
                "lat": 0.0,
                "lon": -42.0,
                "alt": 15000.0,
                "spd": 110.0,
            },
            {
                "type": "sample",
                "t": 300.0,
                "ut": ut0 + 40300.0,
                "phase": "landing",
                "body": "Minmus",
                "sit": "landed",
                "lat": 0.0,
                "lon": -41.8,
                "alt": 0.0,
                "spd": 0.0,
            },
        ]
        sibling.write_text("\n".join(json.dumps(r) for r in sib_lines) + "\n", encoding="utf-8")

        store = FlightStore(flights_dir=tdir)
        doc = store.get_flight("orion_v2_test")
        assert doc is not None
        assert doc["meta"]["schema"] == 2
        assert doc["meta"]["mission_group"] == "orion_test"
        modes = [p["view_mode"] for p in doc["phases"]]
        assert modes == ["tactical", "orbital", "transfer", "orbital", "landing", "tactical"], (
            f"Unexpected v2 phases: {doc['phases']}"
        )
        rel = store.get_related("orion_v2_test")
        assert rel is not None and len(rel["related"]) == 1
        assert rel["related"][0]["id"] == "orion_v2_test_phoebe"
        assert rel["related"][0]["match_reason"] == "group+ut"


def main() -> int:
    _verify_synthetic_v2_multiphase()

    app = create_app()
    with TestClient(app) as client:
        # 1. Built SPA routes (/, /studio, /flights)
        for route in ("/", "/studio", "/flights"):
            r = client.get(route)
            assert r.status_code == 200, f"GET {route} -> {r.status_code}"
            assert "OOPS Mission Control" in r.text, f"GET {route} missing title"

        # 2. Core REST endpoints
        health = client.get("/api/health")
        assert health.status_code == 200 and health.json()["status"] == "ok"

        career = client.get("/api/career")
        assert career.status_code == 200
        cdata = career.json()
        assert cdata["source"] in ("live", "save", "unavailable")

        telem = client.get("/api/telemetry")
        assert telem.status_code == 200 and telem.json()["type"] == "telemetry"

        missions = client.get("/api/missions")
        assert missions.status_code == 200 and isinstance(missions.json(), list)

        runs = client.get("/api/runs")
        assert runs.status_code == 200 and isinstance(runs.json(), list)

        # 3. Studio + Flights + Terrain endpoints
        drafts = client.get("/api/drafts")
        assert drafts.status_code == 200 and isinstance(drafts.json().get("drafts"), list)

        crafts = client.get("/api/crafts")
        assert crafts.status_code == 200 and isinstance(crafts.json().get("crafts"), list)

        flights = client.get("/api/flights")
        assert flights.status_code == 200 and isinstance(flights.json().get("flights"), list)
        flight_list = flights.json()["flights"]

        # Verify v1 flight loading + phases + related endpoint
        for fl in flight_list[:3]:
            fid = fl["id"]
            detail = client.get(f"/api/flights/{fid}")
            assert detail.status_code == 200, f"GET /api/flights/{fid} -> {detail.status_code}"
            dd = detail.json()
            assert isinstance(dd.get("phases"), list) and len(dd["phases"]) >= 1
            rel = client.get(f"/api/flights/{fid}/related")
            assert rel.status_code == 200 and isinstance(rel.json().get("related"), list)

        # Verify SCANsat 3D terrain endpoints
        catalog = client.get("/api/terrain")
        assert catalog.status_code == 200
        cat_data = catalog.json()
        assert "Kerbin" in cat_data["bodies"] and "Minmus" in cat_data["bodies"]

        terrain_summary: list[str] = []
        for body in ("Minmus", "Mun", "Kerbin"):
            tr = client.get(f"/api/terrain/{body}")
            assert tr.status_code == 200, f"GET /api/terrain/{body} -> {tr.status_code}"
            td = tr.json()
            assert td["source"] == "scansat", f"{body} expected scansat, got {td['source']}"
            assert td["width"] == 180 and td["height"] == 90
            raw_bytes = base64.b64decode(td["heights_b64"])
            assert len(raw_bytes) == 180 * 90
            assert td["decoded_max_alt_m"] > td["decoded_min_alt_m"]
            terrain_summary.append(
                f"{body}={td['decoded_min_alt_m']:.0f}..{td['decoded_max_alt_m']:.0f}m"
            )

        duna = client.get("/api/terrain/Duna")
        assert duna.status_code == 200 and duna.json()["source"] == "smooth"

        # 4. WebSocket handshake & initial snapshots
        with client.websocket_connect("/ws/telemetry") as ws_t:
            msg_t = ws_t.receive_json()
            assert msg_t["type"] == "telemetry"

        with client.websocket_connect("/ws/runs") as ws_r:
            msg_r = ws_r.receive_json()
            assert msg_r["type"] == "runs_snapshot"

    print(
        f"[OK] Mission Control V5.1 smoke test passed "
        f"(career={cdata['source']}, drafts={len(drafts.json()['drafts'])}, "
        f"crafts={len(crafts.json()['crafts'])}, flights={len(flight_list)}, "
        f"terrain=[{', '.join(terrain_summary)}])."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
