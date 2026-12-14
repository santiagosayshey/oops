"""Lazy FastAPI router wrapping tools.studio_server.StudioState for OOPS MC V5."""

from __future__ import annotations

from pathlib import Path
import sys
import threading
from typing import Any

from fastapi import APIRouter, HTTPException
from fastapi.responses import HTMLResponse, JSONResponse

ROOT = Path(__file__).resolve().parent.parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools.aero_sim import get_bodies_payload
from tools.studio_server import StudioState


class LazyStudioProvider:
    """Thread-safe lazy loader for StudioState so Mission Control boots in <1s."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._state: StudioState | None = None
        self._error: str | None = None
        self._warming: bool = False

    def start_warmup(self) -> None:
        with self._lock:
            if self._state is not None or self._warming:
                return
            self._warming = True

        def _worker() -> None:
            try:
                self.get_state()
            except Exception as exc:
                with self._lock:
                    self._error = f"{type(exc).__name__}: {exc}"
            finally:
                with self._lock:
                    self._warming = False

        threading.Thread(target=_worker, daemon=True, name="studio-warmup-v5").start()

    def get_state(self) -> StudioState:
        state = self._state
        if state is not None:
            return state
        with self._lock:
            if self._state is None:
                self._state = StudioState()
                self._error = None
            return self._state

    @property
    def ready(self) -> bool:
        return self._state is not None

    def health_info(self) -> dict[str, Any]:
        state = self._state
        if state is not None:
            info = state.health()
            info["ready"] = True
            return info
        return {
            "status": "error" if self._error else "warming",
            "ready": False,
            "error": self._error,
        }


def create_studio_router(provider: LazyStudioProvider) -> APIRouter:
    """Build FastAPI router exposing all Craft Studio & Flight Replay endpoints."""
    router = APIRouter(prefix="/api", tags=["studio"])

    @router.get("/aero/bodies")
    def api_aero_bodies() -> JSONResponse:
        return JSONResponse(
            content=get_bodies_payload(),
            headers={"Cache-Control": "public, max-age=3600"},
        )

    @router.get("/drafts")
    def api_drafts() -> dict[str, Any]:
        state = provider.get_state()
        return {"drafts": state.list_drafts()}

    @router.get("/draft/{draft_id}/svg2d")
    def api_draft_svg2d(draft_id: str) -> HTMLResponse:
        state = provider.get_state()
        html = state.get_draft_svg2d(draft_id)
        if html is None:
            raise HTTPException(status_code=404, detail=f"Draft '{draft_id}' not found")
        return HTMLResponse(content=html)

    @router.get("/draft/{draft_id}")
    def api_draft(draft_id: str) -> dict[str, Any]:
        state = provider.get_state()
        draft = state.get_draft(draft_id)
        if draft is None:
            raise HTTPException(status_code=404, detail=f"Draft '{draft_id}' not found")
        return draft

    @router.get("/crafts")
    def api_crafts() -> dict[str, Any]:
        state = provider.get_state()
        return {"crafts": state.list_crafts()}

    @router.get("/craft/{editor}/{name:path}")
    def api_craft(editor: str, name: str) -> dict[str, Any]:
        state = provider.get_state()
        craft = state.get_craft(editor, name)
        if craft is None:
            raise HTTPException(status_code=404, detail=f"Craft '{editor}/{name}' not found")
        return craft

    @router.get("/flights")
    def api_flights() -> dict[str, Any]:
        state = provider.get_state()
        return {"flights": state.list_flights()}

    @router.get("/flight/{flight_id:path}")
    def api_flight(flight_id: str) -> dict[str, Any]:
        state = provider.get_state()
        flight = state.get_flight(flight_id)
        if flight is None:
            raise HTTPException(status_code=404, detail=f"Flight '{flight_id}' not found")
        return flight

    @router.get("/mesh/{part_name:path}")
    def api_mesh(part_name: str) -> JSONResponse:
        state = provider.get_state()
        mesh = state.get_mesh(part_name)
        if mesh is None:
            raise HTTPException(status_code=404, detail=f"Part '{part_name}' not found")
        return JSONResponse(
            content=mesh,
            headers={"Cache-Control": "no-cache"},
        )

    return router
