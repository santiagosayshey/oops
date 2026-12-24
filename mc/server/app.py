"""FastAPI application for OOPS Mission Control V5 (telemetry, multi-tab runner, Craft Studio)."""

from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
import json
from pathlib import Path
import sys
from typing import Any

from fastapi import Body, FastAPI, HTTPException, Query, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse

ROOT = Path(__file__).resolve().parent.parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools.missions import resolve_mission_report

from .models import (
    ActionResponse,
    CareerSnapshot,
    GiveBackRequest,
    LogEntry,
    MissionReportResponse,
    MissionScriptInfo,
    PhotoArchiveRequest,
    PhotoArchiveResponse,
    PhotoListResponse,
    PhotoRequest,
    PhotoResponse,
    RunInfo,
    StartRunRequest,
    TelemetryMessage,
)
from .photos import archive_staged_photos, list_photos, resolve_photo_file
from .runner import (
    ConcurrencyConflictError,
    InvalidRunStateError,
    RunManager,
    RunNotFoundError,
)
from .flights import create_flights_router
from .studio import LazyStudioProvider, create_studio_router
from .telemetry import PhotoUnavailableError, TelemetryBroker
from .terminal import TerminalManager, is_allowed_origin

WEB_BUILD_DIR = ROOT / "mc" / "web" / "build"

_PLACEHOLDER_HTML = """<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <title>OOPS Mission Control V5</title>
  <style>
    body { font-family: ui-monospace, monospace; background: #14161f; color: #c0caf5; padding: 2rem; line-height: 1.6; }
    a { color: #7dcfff; }
    code { background: #1f2335; padding: 2px 6px; border-radius: 4px; }
  </style>
</head>
<body>
  <h1>OOPS Mission Control V5 — API Ready</h1>
  <p>Frontend bundle not found in <code>mc/web/build/</code>. Run <code>make mc-build</code> or <code>make mc-dev</code>.</p>
  <ul>
    <li><a href="/api/health">/api/health</a></li>
    <li><a href="/api/telemetry">/api/telemetry</a></li>
    <li><a href="/api/career">/api/career</a></li>
    <li><a href="/api/missions">/api/missions</a></li>
    <li><a href="/api/runs">/api/runs</a></li>
    <li><a href="/api/drafts">/api/drafts</a></li>
    <li><a href="/api/flights">/api/flights</a></li>
  </ul>
</body>
</html>
"""


def create_app(
    *,
    telemetry_broker: TelemetryBroker | None = None,
    studio_provider: LazyStudioProvider | None = None,
    terminal_manager: TerminalManager | None = None,
) -> FastAPI:
    """Create and configure the OOPS Mission Control V5 FastAPI application."""
    telemetry = telemetry_broker or TelemetryBroker()
    runner = RunManager(telemetry=telemetry)
    studio = studio_provider or LazyStudioProvider()
    terminal = terminal_manager or TerminalManager()

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        loop = asyncio.get_running_loop()
        runner.set_loop(loop)
        terminal.set_loop(loop)
        telemetry.start(loop)
        studio.start_warmup()
        try:
            yield
        finally:
            terminal.shutdown()
            runner.shutdown()
            telemetry.stop()

    app = FastAPI(
        title="OOPS Mission Control V5",
        version="5.0.0",
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # Expose services on app.state for programmatic inspection/tests
    app.state.telemetry = telemetry
    app.state.runner = runner
    app.state.studio = studio
    app.state.terminal = terminal

    # ------------------------------------------------------------------
    # Health, Telemetry & Career REST Endpoints
    # ------------------------------------------------------------------

    @app.get("/api/health")
    def api_health() -> dict[str, Any]:
        snap = telemetry.latest()
        return {
            "status": "ok",
            "krpc_connected": snap.connected,
            "scene": snap.scene,
            "runs_active": runner.active_running_count(),
            "runs_open": len(runner.list_runs(include_closed=False)),
            "studio_ready": studio.ready,
            "studio": studio.health_info(),
        }

    @app.get("/api/telemetry", response_model=TelemetryMessage)
    def api_telemetry() -> TelemetryMessage:
        return telemetry.latest()

    @app.get("/api/career", response_model=CareerSnapshot)
    def api_career() -> CareerSnapshot:
        return telemetry.career()

    @app.post("/api/vessel/disarm", response_model=ActionResponse)
    async def api_vessel_disarm() -> ActionResponse:
        ok, detail = await asyncio.to_thread(telemetry.disarm_vessel_krpc)
        return ActionResponse(ok=ok, detail=detail)

    @app.post("/api/photo", response_model=PhotoResponse)
    async def api_take_photo(
        req: PhotoRequest | None = Body(default=None),
    ) -> PhotoResponse:
        label = req.label if req is not None else None
        hide_ui = req.hide_ui if req is not None else True
        scale = req.scale if req is not None else 1
        photo_target = runner.active_photo_target()
        active_mission_dir = photo_target[0] if photo_target is not None else None
        active_run_id = photo_target[1] if photo_target is not None else None
        try:
            return await asyncio.to_thread(
                telemetry.take_photo_krpc,
                label=label,
                hide_ui=hide_ui,
                scale=scale,
                active_run_id=active_run_id,
                active_mission_dir=active_mission_dir,
                defer_convert=True,
            )
        except PhotoUnavailableError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        except RuntimeError as exc:
            raise HTTPException(status_code=500, detail=str(exc)) from exc

    @app.get("/api/photos", response_model=PhotoListResponse)
    def api_list_photos(
        scope: str = Query(default="all", description="active | mission | scratch | all"),
        run_id: str | None = Query(default=None, description="Optional run_id or photo_run_id filter"),
        limit: int = Query(default=160, ge=1, le=500),
    ) -> PhotoListResponse:
        resolved_id, _mdir = runner.resolve_photo_run_target(run_id)
        return list_photos(
            scope=scope,
            run_id=resolved_id,
            active_target=runner.active_photo_target(),
            known_targets=runner.photo_targets_by_id(),
            limit=limit,
        )

    @app.get("/api/photos/file")
    def api_photo_file(
        path: str = Query(..., description="Validated photo path under oops_tmp/, missions/**/screenshots/, or scratch/photos/"),
    ) -> FileResponse:
        try:
            file_path = resolve_photo_file(path)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        media_type = "image/webp" if file_path.suffix.lower() == ".webp" else "image/png"
        cache_ctrl = "no-cache" if path.startswith("oops_tmp/") else "public, max-age=3600"
        return FileResponse(file_path, media_type=media_type, headers={"Cache-Control": cache_ctrl})

    @app.post("/api/photos/archive", response_model=PhotoArchiveResponse)
    async def api_archive_photos(
        req: PhotoArchiveRequest | None = Body(default=None),
    ) -> PhotoArchiveResponse:
        scope = req.scope if req is not None else "all"
        raw_run_id = req.run_id if req is not None else None
        resolved_id, resolved_mdir = runner.resolve_photo_run_target(raw_run_id)
        if scope == "active":
            target = runner.active_photo_target()
            if target is not None and not resolved_id:
                resolved_mdir, resolved_id = target
            elif not resolved_id:
                scope = "scratch"
        return await asyncio.to_thread(
            archive_staged_photos,
            scope=scope,
            run_id=resolved_id,
            mission_dir=resolved_mdir,
            known_targets=runner.photo_targets_by_id(),
        )

    # ------------------------------------------------------------------
    # Missions & Multi-Tab Run Management REST Endpoints
    # ------------------------------------------------------------------

    @app.get("/api/missions", response_model=list[MissionScriptInfo])
    def api_missions() -> list[MissionScriptInfo]:
        return runner.list_missions()

    @app.get("/api/missions/report", response_model=MissionReportResponse)
    def api_mission_report(
        path: str = Query(..., description="Workspace-relative mission report path"),
    ) -> MissionReportResponse:
        try:
            report_file = resolve_mission_report(path, root=ROOT)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        try:
            content = report_file.read_text(encoding="utf-8", errors="replace")
        except OSError as exc:
            raise HTTPException(status_code=500, detail=f"Failed reading report: {exc}") from exc
        rel = report_file.relative_to(ROOT).as_posix()
        return MissionReportResponse(path=rel, content=content)

    @app.get("/api/runs", response_model=list[RunInfo])
    def api_runs(include_closed: bool = Query(default=False)) -> list[RunInfo]:
        return runner.list_runs(include_closed=include_closed)

    @app.post("/api/runs", response_model=ActionResponse)
    def api_start_run(req: StartRunRequest) -> ActionResponse:
        try:
            run = runner.start_run(req)
        except ConcurrencyConflictError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return ActionResponse(
            ok=True,
            detail=f"Started {run.mission_name or run.script} ({run.run_id}).",
            run=run,
        )

    @app.get("/api/runs/{run_id}/logs", response_model=list[LogEntry])
    def api_run_logs(
        run_id: str,
        since_seq: int = Query(default=0, ge=0),
        level: str | None = Query(default=None),
    ) -> list[LogEntry]:
        try:
            return runner.get_logs(run_id, since_seq=since_seq, level=level)
        except RunNotFoundError as exc:
            raise HTTPException(status_code=404, detail=f"Run '{run_id}' not found.") from exc

    @app.post("/api/runs/{run_id}/continue", response_model=ActionResponse)
    def api_continue_run(run_id: str) -> ActionResponse:
        try:
            run = runner.continue_run(run_id)
        except RunNotFoundError as exc:
            raise HTTPException(status_code=404, detail=f"Run '{run_id}' not found.") from exc
        except InvalidRunStateError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        return ActionResponse(ok=True, detail="Resumed mission from handover.", run=run)

    @app.post("/api/runs/{run_id}/take-control", response_model=ActionResponse)
    async def api_take_control(run_id: str) -> ActionResponse:
        try:
            run = await asyncio.to_thread(runner.take_control, run_id)
        except RunNotFoundError as exc:
            raise HTTPException(status_code=404, detail=f"Run '{run_id}' not found.") from exc
        except InvalidRunStateError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        return ActionResponse(
            ok=True,
            detail=f"Manual control active (paused at '{run.current_step or 'start'}').",
            run=run,
        )

    @app.post("/api/runs/{run_id}/give-back", response_model=ActionResponse)
    def api_give_back(
        run_id: str,
        req: GiveBackRequest | None = Body(default=None),
    ) -> ActionResponse:
        from_step = req.from_step if req is not None else None
        try:
            run = runner.give_back(run_id, from_step=from_step)
        except RunNotFoundError as exc:
            raise HTTPException(status_code=404, detail=f"Run '{run_id}' not found.") from exc
        except InvalidRunStateError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        step_note = f" at --from {run.from_step}" if run.from_step else ""
        return ActionResponse(ok=True, detail=f"Handed control back to FSW{step_note}.", run=run)

    @app.post("/api/runs/{run_id}/abort", response_model=ActionResponse)
    async def api_abort_run(run_id: str) -> ActionResponse:
        try:
            run, _ok, disarm_msg = await asyncio.to_thread(runner.abort_run, run_id)
        except RunNotFoundError as exc:
            raise HTTPException(status_code=404, detail=f"Run '{run_id}' not found.") from exc
        return ActionResponse(ok=True, detail=f"Mission aborted. {disarm_msg}", run=run)

    @app.delete("/api/runs/{run_id}", response_model=ActionResponse)
    async def api_close_run(
        run_id: str,
        force: bool = Query(default=False),
    ) -> ActionResponse:
        try:
            run = await asyncio.to_thread(runner.close_run, run_id, force=force)
        except RunNotFoundError as exc:
            raise HTTPException(status_code=404, detail=f"Run '{run_id}' not found.") from exc
        except InvalidRunStateError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        return ActionResponse(ok=True, detail=f"Closed run tab '{run_id}'.", run=run)

    # ------------------------------------------------------------------
    # CapCom Embedded Terminal REST Endpoints
    # ------------------------------------------------------------------

    @app.get("/api/terminal/status")
    async def api_terminal_status() -> dict[str, Any]:
        return terminal.status()

    @app.post("/api/terminal/restart")
    async def api_terminal_restart() -> dict[str, Any]:
        return terminal.restart()

    # ------------------------------------------------------------------
    # Craft Studio & Flight Replay Router
    # ------------------------------------------------------------------

    app.include_router(create_flights_router())
    app.include_router(create_studio_router(studio))

    # ------------------------------------------------------------------
    # WebSocket Streams
    # ------------------------------------------------------------------

    @app.websocket("/ws/telemetry")
    async def ws_telemetry(ws: WebSocket) -> None:
        await ws.accept()
        q, initial_payload = telemetry.subscribe_with_snapshot()
        try:
            await ws.send_json(initial_payload)

            async def _sender() -> None:
                while True:
                    payload = await q.get()
                    await ws.send_json(payload)

            async def _receiver() -> None:
                while True:
                    await ws.receive_text()

            send_task = asyncio.create_task(_sender())
            recv_task = asyncio.create_task(_receiver())
            done, pending = await asyncio.wait(
                {send_task, recv_task},
                return_when=asyncio.FIRST_COMPLETED,
            )
            for task in pending:
                task.cancel()
            for task in done:
                exc = task.exception()
                if exc is not None and not isinstance(exc, (WebSocketDisconnect, asyncio.CancelledError)):
                    raise exc
        except WebSocketDisconnect:
            pass
        finally:
            telemetry.unsubscribe(q)

    @app.websocket("/ws/runs")
    async def ws_runs(ws: WebSocket) -> None:
        await ws.accept()
        q, open_runs, logs_by_run = runner.subscribe_with_snapshot()
        try:
            await ws.send_json(
                {
                    "type": "runs_snapshot",
                    "runs": [r.model_dump() for r in open_runs],
                }
            )
            for r in open_runs:
                entries = logs_by_run.get(r.run_id)
                if entries:
                    await ws.send_json(
                        {
                            "type": "log_batch",
                            "run_id": r.run_id,
                            "entries": [e.model_dump() for e in entries],
                        }
                    )

            async def _sender() -> None:
                while True:
                    payload = await q.get()
                    await ws.send_json(payload)

            async def _receiver() -> None:
                while True:
                    await ws.receive_text()

            send_task = asyncio.create_task(_sender())
            recv_task = asyncio.create_task(_receiver())
            done, pending = await asyncio.wait(
                {send_task, recv_task},
                return_when=asyncio.FIRST_COMPLETED,
            )
            for task in pending:
                task.cancel()
            for task in done:
                exc = task.exception()
                if exc is not None and not isinstance(exc, (WebSocketDisconnect, asyncio.CancelledError)):
                    raise exc
        except WebSocketDisconnect:
            pass
        finally:
            runner.unsubscribe(q)

    @app.websocket("/ws/terminal")
    async def ws_terminal(ws: WebSocket) -> None:
        origin = ws.headers.get("origin")
        if not is_allowed_origin(origin):
            await ws.close(code=1008, reason="Forbidden origin")
            return

        await ws.accept()
        terminal.ensure_started()
        q, st, replay = terminal.subscribe_with_replay()
        try:
            await ws.send_json({"type": "status", **st})
            if replay:
                await ws.send_json({"type": "output", "data": replay, "replay": True})

            async def _sender() -> None:
                while True:
                    payload = await q.get()
                    await ws.send_json(payload)

            async def _receiver() -> None:
                while True:
                    raw = await ws.receive_text()
                    try:
                        msg = json.loads(raw)
                    except ValueError:
                        continue
                    if not isinstance(msg, dict):
                        continue
                    mtype = msg.get("type")
                    if mtype == "input":
                        data = msg.get("data")
                        if isinstance(data, str) and data:
                            terminal.write(data)
                    elif mtype == "resize":
                        cols = msg.get("cols")
                        rows = msg.get("rows")
                        if isinstance(cols, int) and isinstance(rows, int):
                            terminal.resize(cols, rows)
                    elif mtype == "restart":
                        terminal.restart()

            send_task = asyncio.create_task(_sender())
            recv_task = asyncio.create_task(_receiver())
            done, pending = await asyncio.wait(
                {send_task, recv_task},
                return_when=asyncio.FIRST_COMPLETED,
            )
            for task in pending:
                task.cancel()
            for task in done:
                exc = task.exception()
                if exc is not None and not isinstance(exc, (WebSocketDisconnect, asyncio.CancelledError)):
                    raise exc
        except WebSocketDisconnect:
            pass
        finally:
            terminal.unsubscribe(q)

    # ------------------------------------------------------------------
    # Static SPA Fallback (mc/web/build/)
    # ------------------------------------------------------------------

    @app.get("/{full_path:path}", include_in_schema=False)
    def spa_fallback(full_path: str) -> Any:
        if (
            full_path == "api"
            or full_path.startswith("api/")
            or full_path == "ws"
            or full_path.startswith("ws/")
        ):
            raise HTTPException(status_code=404, detail=f"Endpoint '/{full_path}' not found.")

        build_dir = WEB_BUILD_DIR.resolve()
        index_file = build_dir / "index.html"
        if not build_dir.is_dir() or not index_file.is_file():
            return HTMLResponse(content=_PLACEHOLDER_HTML)

        rel = full_path.lstrip("/")
        if rel and "\x00" not in rel:
            try:
                candidate = (build_dir / rel).resolve()
                if candidate.is_relative_to(build_dir) and candidate.is_file():
                    return FileResponse(candidate)
            except (ValueError, OSError):
                pass
        return FileResponse(index_file)

    return app


app = create_app()
