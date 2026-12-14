"""Offline smoke test for OOPS Mission Control V5 FastAPI + SvelteKit bundle."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
MC_DIR = ROOT / "mc"
for p in (str(ROOT), str(MC_DIR)):
    if p not in sys.path:
        sys.path.insert(0, p)

from fastapi.testclient import TestClient  # noqa: E402
from server.app import create_app  # noqa: E402


def main() -> int:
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

        # 3. Studio + Flights endpoints via LazyStudioProvider
        drafts = client.get("/api/drafts")
        assert drafts.status_code == 200 and isinstance(drafts.json().get("drafts"), list)

        crafts = client.get("/api/crafts")
        assert crafts.status_code == 200 and isinstance(crafts.json().get("crafts"), list)

        flights = client.get("/api/flights")
        assert flights.status_code == 200 and isinstance(flights.json().get("flights"), list)

        # 4. WebSocket handshake & initial snapshots
        with client.websocket_connect("/ws/telemetry") as ws_t:
            msg_t = ws_t.receive_json()
            assert msg_t["type"] == "telemetry"

        with client.websocket_connect("/ws/runs") as ws_r:
            msg_r = ws_r.receive_json()
            assert msg_r["type"] == "runs_snapshot"

    print(
        f"[OK] Mission Control V5 smoke test passed "
        f"(career={cdata['source']}, drafts={len(drafts.json()['drafts'])}, "
        f"crafts={len(crafts.json()['crafts'])}, flights={len(flights.json()['flights'])})."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
