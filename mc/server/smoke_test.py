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
from starlette.websockets import WebSocketDisconnect  # noqa: E402
from server.app import create_app  # noqa: E402
from server.flights import FlightStore  # noqa: E402
from tools import career_state  # noqa: E402


def _verify_career_state_cache() -> None:
    """Verify career_state.py SFS refresh, live merge, freshness evaluation, and delta computation."""
    with tempfile.TemporaryDirectory() as tmp:
        tdir = Path(tmp)
        tmp_cache = tdir / "career_state.json"

        # 1. Refresh from persistent.sfs (if present) into isolated temp cache
        sfs_snap = career_state.refresh_from_sfs(cache_path=tmp_cache)
        assert sfs_snap is not None, "refresh_from_sfs() returned None"
        assert sfs_snap["schema_version"] == 1
        assert sfs_snap["source"] == "sfs_fallback"
        assert tmp_cache.is_file() and tmp_cache.stat().st_size < 8192
        assert sfs_snap["career"]["funds"] > 0
        assert sfs_snap["career"]["unlocked_nodes"] > 0
        assert isinstance(sfs_snap["active_contracts"], list)
        assert isinstance(sfs_snap["roster"], dict)
        assert sfs_snap["hestia"] is not None

        # 2. Freshness check on up-to-date SFS cache (no HTTP probe)
        st_sfs = career_state.get_career_state(
            allow_sfs_refresh=False,
            probe_mc_url=None,
            cache_path=tmp_cache,
        )
        assert st_sfs["freshness"]["status"] == "fresh_sfs", f"Unexpected freshness: {st_sfs['freshness']}"
        assert st_sfs["freshness"]["sfs_newer_s"] == 0.0
        brief_sfs = career_state.format_brief_block(st_sfs)
        assert "### Career State (Auto-Derived) [OFFLINE SFS]" in brief_sfs

        # 3. Live snapshot merge overlays kRPC fields while preserving unloaded .sfs Hestia/roster/nodes
        live_snap = career_state.write_live_snapshot(
            {
                "funds": sfs_snap["career"]["funds"] - 125_000.0,
                "science": sfs_snap["career"]["science"] + 42.5,
                "reputation": sfs_snap["career"]["reputation"] + 5.0,
                "game_ut": sfs_snap["game_ut"] + 900.0,
                "scene": "flight",
                "active_vessel": {
                    "name": "Iris-Deep 1",
                    "body": "Kerbin",
                    "situation": "orbiting",
                    "ap_km": 100.4,
                    "pe_km": 99.8,
                    "crew": 0,
                },
                "active_contracts": sfs_snap["active_contracts"],
                "vessels_total": sfs_snap["career"]["vessels_total"] + 1,
            },
            cache_path=tmp_cache,
        )
        assert live_snap["source"] == "krpc_live"
        assert live_snap["scene"] == "flight"
        assert live_snap["active_vessel"]["name"] == "Iris-Deep 1"
        assert live_snap["hestia"] == sfs_snap["hestia"]
        assert live_snap["career"]["unlocked_nodes"] == sfs_snap["career"]["unlocked_nodes"]

        st_live = career_state.get_career_state(
            allow_sfs_refresh=False,
            probe_mc_url=None,
            cache_path=tmp_cache,
        )
        assert st_live["freshness"]["status"] == "live", f"Unexpected live freshness: {st_live['freshness']}"
        brief_live = career_state.format_brief_block(st_live)
        assert "### Career State (Auto-Derived) [LIVE kRPC]" in brief_live

        # 4. Delta computation: identical or minor UT tick (< 300 s) -> None; real change -> compact diff
        assert career_state.compute_delta(sfs_snap, sfs_snap) is None
        minor_tick = json.loads(json.dumps(sfs_snap))
        minor_tick["game_ut"] = sfs_snap["game_ut"] + 120.0
        assert career_state.compute_delta(sfs_snap, minor_tick) is None

        delta_init = career_state.compute_delta(None, sfs_snap)
        assert delta_init is not None and delta_init.startswith("[STATE UPDATE @ ")

        delta_live = career_state.compute_delta(sfs_snap, live_snap)
        assert delta_live is not None and delta_live.startswith("[STATE UPDATE @ ")
        assert "Funds" in delta_live and "Sci" in delta_live and "Iris-Deep 1" in delta_live and "Clock +15m" in delta_live
        assert len(delta_live.splitlines()) <= 5

        # 5. Stale detection when persistent.sfs mtime is newer than cache and refresh is disabled
        stale_doc = json.loads(json.dumps(sfs_snap))
        stale_doc["sfs_mtime"] = 1.0
        tmp_cache.write_text(json.dumps(stale_doc), encoding="utf-8")
        st_stale = career_state.get_career_state(
            allow_sfs_refresh=False,
            probe_mc_url=None,
            cache_path=tmp_cache,
        )
        assert st_stale["freshness"]["status"] == "stale"
        assert st_stale["freshness"]["sfs_newer_s"] > 0.0
        assert "[STALE]" in career_state.format_brief_block(st_stale)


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
    _verify_career_state_cache()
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

        # 5. CapCom PTY terminal endpoints & WebSocket round-trip
        st0 = client.get("/api/terminal/status")
        assert st0.status_code == 200
        st0_data = st0.json()
        for key in ("alive", "pid", "shell", "cols", "rows", "exit_code"):
            assert key in st0_data, f"Missing terminal status key: {key}"

        # Foreign Origin must be rejected with close code 1008
        rejected_code: int | None = None
        try:
            with client.websocket_connect(
                "/ws/terminal",
                headers={"origin": "https://evil.example.com"},
            ) as ws_bad:
                ws_bad.receive_json()
        except WebSocketDisconnect as exc:
            rejected_code = exc.code
        assert rejected_code == 1008, f"Expected 1008 for foreign origin, got {rejected_code}"

        # Allowed localhost Origin: connect, resize, execute sentinel, verify replay
        sentinel_out = ""
        with client.websocket_connect(
            "/ws/terminal",
            headers={"origin": "http://127.0.0.1:8765"},
        ) as ws_term:
            first = ws_term.receive_json()
            assert first["type"] == "status" and first["alive"] is True
            old_pid = first["pid"]
            assert isinstance(old_pid, int) and old_pid > 0

            ws_term.send_json({"type": "resize", "cols": 104, "rows": 28})
            ws_term.send_json({"type": "input", "data": "echo $((21+21))_CAPCOM_OK\r"})

            for _ in range(120):
                msg = ws_term.receive_json()
                if msg.get("type") == "output":
                    sentinel_out += str(msg.get("data", ""))
                    if "42_CAPCOM_OK" in sentinel_out:
                        break
            assert "42_CAPCOM_OK" in sentinel_out, f"Sentinel not seen in output: {sentinel_out!r}"

        st1 = client.get("/api/terminal/status").json()
        assert st1["alive"] is True and st1["pid"] == old_pid
        assert st1["cols"] == 104 and st1["rows"] == 28

        # Reconnect verifies persistent session & ring-buffer replay
        with client.websocket_connect(
            "/ws/terminal",
            headers={"origin": "http://localhost:5173"},
        ) as ws_term2:
            st_msg = ws_term2.receive_json()
            assert st_msg["type"] == "status" and st_msg["pid"] == old_pid
            replay_msg = ws_term2.receive_json()
            assert replay_msg["type"] == "output" and "42_CAPCOM_OK" in replay_msg["data"]

        # Restart spawns a fresh shell cleanly
        restarted = client.post("/api/terminal/restart")
        assert restarted.status_code == 200
        rst_data = restarted.json()
        assert rst_data["alive"] is True and isinstance(rst_data["pid"], int)
        assert rst_data["pid"] != old_pid

    # Lifespan teardown must cleanly stop the PTY process group
    assert app.state.terminal.is_alive() is False

    print(
        f"[OK] Mission Control V5.2 smoke test passed "
        f"(career={cdata['source']}, drafts={len(drafts.json()['drafts'])}, "
        f"crafts={len(crafts.json()['crafts'])}, flights={len(flight_list)}, "
        f"terrain=[{', '.join(terrain_summary)}], terminal={Path(rst_data['shell']).name})."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
