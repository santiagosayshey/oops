"""Lightweight 1 Hz JSONL flight-data recorder for aircraft and rocket telemetry."""

from __future__ import annotations

from datetime import datetime
import json
import math
from pathlib import Path
import time
from typing import Callable, TextIO

from .connection import FlightContext
from .log import LOGS_DIR, get_logger

log = get_logger("recorder")

FLIGHTS_DIR = LOGS_DIR / "flights"
SCHEMA_VERSION = 1

_RAILS_RATES: tuple[int, ...] = (1, 5, 10, 50, 100, 1000, 10000, 100000)


def _safe_float(fn: Callable[[], float], default: float = 0.0, ndigits: int | None = None) -> float:
    try:
        val = float(fn())
        if not math.isfinite(val):
            return default
        return round(val, ndigits) if ndigits is not None else val
    except Exception:
        return default


def _safe_int(fn: Callable[[], int], default: int = 0) -> int:
    try:
        return int(fn())
    except Exception:
        return default


def _safe_bool(fn: Callable[[], bool], default: bool = False) -> bool:
    try:
        return bool(fn())
    except Exception:
        return default


def _safe_str(fn: Callable[[], str], default: str = "") -> str:
    try:
        val = fn()
        return default if val is None else str(val)
    except Exception:
        return default


def _warp_multiplier(sc) -> int:
    """Return actual integer time-warp multiplier (1..4 physics or rails rate)."""
    try:
        pf = int(sc.physics_warp_factor)
        if pf > 0:
            return pf + 1
    except Exception:
        pass
    try:
        rf = int(sc.rails_warp_factor)
        if rf > 0:
            if rf < len(_RAILS_RATES):
                return _RAILS_RATES[rf]
            return rf + 1
    except Exception:
        pass
    try:
        wr = getattr(sc, "warp_rate", None)
        if isinstance(wr, (int, float)) and math.isfinite(wr) and wr >= 1.0:
            return int(round(wr))
    except Exception:
        pass
    return 1


class FlightRecorder:
    """Lazy-opening 1 Hz JSONL flight-data recorder (schema v1) for Craft Studio V4 replay."""

    def __init__(
        self,
        mission_name: str,
        *,
        out_dir: Path | None = None,
        enabled: bool = True,
        min_dt_ut: float = 1.0,
        min_dt_wall: float = 0.25,
    ) -> None:
        self.mission_name = mission_name
        self.out_dir = out_dir or FLIGHTS_DIR
        self.enabled = enabled
        self.min_dt_ut = float(min_dt_ut)
        self.min_dt_wall = float(min_dt_wall)

        self.path: Path | None = None
        self.kind: str | None = None
        self._fh: TextIO | None = None
        self._ut0: float | None = None
        self._last_sample_ut: float | None = None
        self._last_sample_wall: float = 0.0
        self._sample_count: int = 0
        self._event_count: int = 0

    @property
    def is_open(self) -> bool:
        return self._fh is not None

    @property
    def sample_count(self) -> int:
        return self._sample_count

    @property
    def event_count(self) -> int:
        return self._event_count

    def _write_record(self, rec: dict) -> bool:
        if self._fh is None:
            return False
        try:
            self._fh.write(json.dumps(rec, separators=(",", ":")) + "\n")
            self._fh.flush()
            return True
        except Exception as exc:
            log.warning("Flight recorder write failed (%s) — disabling recorder.", exc)
            self.close()
            self.enabled = False
            return False

    def start(self, ctx: FlightContext, *, kind: str = "aircraft", srf_frame=None) -> Path | None:
        """Lazily open the JSONL file and write the schema v1 metadata header."""
        if not self.enabled:
            return None
        if self._fh is not None:
            return self.path

        try:
            self.out_dir.mkdir(parents=True, exist_ok=True)
            safe = "".join(c if c.isalnum() or c in "-_" else "_" for c in self.mission_name).strip("_") or "mission"
            stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            path = self.out_dir / f"{safe}_{stamp}.jsonl"
            fh = open(path, "w", encoding="utf-8", buffering=1)
        except Exception as exc:
            log.warning("Could not open flight recorder file: %s", exc)
            self.enabled = False
            return None

        self._fh = fh
        self.path = path
        self.kind = kind

        v = None
        body = None
        fl = None
        try:
            v = ctx.vessel
            body = v.orbit.body
            frame = srf_frame if srf_frame is not None else body.reference_frame
            fl = v.flight(frame)
        except Exception:
            pass

        ut0 = _safe_float(lambda: float(ctx.sc.ut), 0.0)
        self._ut0 = ut0

        meta = {
            "type": "meta",
            "version": SCHEMA_VERSION,
            "mission": self.mission_name,
            "vessel": _safe_str(lambda: str(v.name), "Unknown") if v is not None else "Unknown",
            "kind": kind,
            "body": _safe_str(lambda: str(body.name), "Kerbin") if body is not None else "Kerbin",
            "body_radius_m": _safe_float(lambda: float(body.equatorial_radius), 600000.0, 1) if body is not None else 600000.0,
            "started_at": datetime.now().astimezone().isoformat(timespec="seconds"),
            "origin_lat": _safe_float(lambda: float(fl.latitude), 0.0, 4) if fl is not None else 0.0,
            "origin_lon": _safe_float(lambda: float(fl.longitude), 0.0, 4) if fl is not None else 0.0,
            "origin_alt": _safe_float(lambda: float(fl.mean_altitude), 0.0, 1) if fl is not None else 0.0,
        }
        if not self._write_record(meta):
            return None

        log.info("Flight recorder started -> %s (%s)", path.name, kind)
        return self.path

    def sample(
        self,
        ctx: FlightContext,
        phase: str,
        *,
        kind: str = "aircraft",
        force: bool = False,
        srf_frame=None,
        now_wall: float | None = None,
    ) -> bool:
        """Record a throttled 1 Hz sim-time telemetry sample (never raises)."""
        if not self.enabled:
            return False
        if self._fh is None:
            if self.start(ctx, kind=kind, srf_frame=srf_frame) is None:
                return False

        wall = time.monotonic() if now_wall is None else float(now_wall)
        if not force and self._last_sample_ut is not None:
            if (wall - self._last_sample_wall) < self.min_dt_wall:
                return False

        ut = _safe_float(lambda: float(ctx.sc.ut), -1.0)

        if not force and self._last_sample_ut is not None:
            dt_wall = wall - self._last_sample_wall
            if ut >= 0.0:
                dt_ut = ut - self._last_sample_ut
                if dt_ut < self.min_dt_ut:
                    return False
            elif dt_wall < 1.0:
                return False

        try:
            v = ctx.vessel
        except Exception:
            return False

        fl = None
        att = None
        try:
            frame = srf_frame if srf_frame is not None else v.orbit.body.reference_frame
            fl = v.flight(frame)
        except Exception:
            pass
        try:
            att = v.flight()
        except Exception:
            pass

        if ut < 0.0:
            ut = self._last_sample_ut if self._last_sample_ut is not None else 0.0
        if self._ut0 is None:
            self._ut0 = ut
        t_rel = max(0.0, ut - self._ut0)

        rec = {
            "type": "sample",
            "t": round(t_rel, 2),
            "ut": round(ut, 2),
            "phase": str(phase),
            "sit": _safe_str(lambda: str(v.situation.name), "unknown"),
            "lat": _safe_float(lambda: float(fl.latitude), 0.0, 4) if fl is not None else 0.0,
            "lon": _safe_float(lambda: float(fl.longitude), 0.0, 4) if fl is not None else 0.0,
            "alt": _safe_float(lambda: float(fl.mean_altitude), 0.0, 1) if fl is not None else 0.0,
            "agl": _safe_float(lambda: float(fl.surface_altitude), 0.0, 1) if fl is not None else 0.0,
            "spd": _safe_float(lambda: float(fl.speed), 0.0, 1) if fl is not None else 0.0,
            "hspd": _safe_float(lambda: float(fl.horizontal_speed), 0.0, 1) if fl is not None else 0.0,
            "vs": _safe_float(lambda: float(fl.vertical_speed), 0.0, 1) if fl is not None else 0.0,
            "mach": _safe_float(lambda: float(fl.mach), 0.0, 2) if fl is not None else 0.0,
            "hdg": _safe_float(lambda: float(att.heading), 0.0, 1) if att is not None else 0.0,
            "pitch": _safe_float(lambda: float(att.pitch), 0.0, 1) if att is not None else 0.0,
            "roll": _safe_float(lambda: float(att.roll), 0.0, 1) if att is not None else 0.0,
            "aoa": _safe_float(lambda: float(fl.angle_of_attack), 0.0, 1) if fl is not None else 0.0,
            "q_pa": _safe_float(lambda: float(fl.dynamic_pressure), 0.0, 1) if fl is not None else 0.0,
            "thr": _safe_float(lambda: float(v.control.throttle), 0.0, 2),
            "fuel": _safe_float(lambda: float(v.resources.amount("LiquidFuel")), 0.0, 1),
            "warp": _warp_multiplier(ctx.sc),
            "biome": _safe_str(lambda: str(v.biome), ""),
            "gear": _safe_bool(lambda: bool(v.control.gear), False),
            "ap_km": _safe_float(lambda: float(v.orbit.apoapsis_altitude) / 1000.0, 0.0, 2),
            "pe_km": _safe_float(lambda: float(v.orbit.periapsis_altitude) / 1000.0, 0.0, 2),
            "stage": _safe_int(lambda: int(v.control.current_stage), 0),
        }

        if self._write_record(rec):
            self._last_sample_ut = ut
            self._last_sample_wall = wall
            self._sample_count += 1
            return True
        return False

    def event(
        self,
        ctx: FlightContext,
        phase: str,
        label: str,
        *,
        kind: str = "aircraft",
        category: str = "behavior",
        srf_frame=None,
    ) -> bool:
        """Record a discrete named flight event (never raises)."""
        if not self.enabled:
            return False
        if self._fh is None:
            if self.start(ctx, kind=kind, srf_frame=srf_frame) is None:
                return False

        ut = _safe_float(lambda: float(ctx.sc.ut), self._last_sample_ut or 0.0)
        if self._ut0 is None:
            self._ut0 = ut
        t_rel = max(0.0, ut - self._ut0)

        fl = None
        try:
            v = ctx.vessel
            frame = srf_frame if srf_frame is not None else v.orbit.body.reference_frame
            fl = v.flight(frame)
        except Exception:
            pass

        rec = {
            "type": "event",
            "t": round(t_rel, 2),
            "ut": round(ut, 2),
            "phase": str(phase),
            "label": str(label),
            "category": str(category),
            "lat": _safe_float(lambda: float(fl.latitude), 0.0, 4) if fl is not None else 0.0,
            "lon": _safe_float(lambda: float(fl.longitude), 0.0, 4) if fl is not None else 0.0,
            "alt": _safe_float(lambda: float(fl.mean_altitude), 0.0, 1) if fl is not None else 0.0,
        }

        if self._write_record(rec):
            self._event_count += 1
            return True
        return False

    def close(self) -> None:
        """Flush and close the active JSONL recording file cleanly."""
        if self._fh is not None:
            path = self.path
            try:
                self._fh.flush()
                self._fh.close()
            except Exception:
                pass
            self._fh = None
            if path is not None:
                log.info(
                    "Flight recorder saved: %s (%d samples, %d events).",
                    path.name,
                    self._sample_count,
                    self._event_count,
                )


def record_sample(
    ctx: FlightContext,
    phase: str,
    *,
    kind: str = "aircraft",
    force: bool = False,
    srf_frame=None,
) -> bool:
    """Record a throttled 1 Hz telemetry sample if `ctx` has an active FlightRecorder."""
    try:
        rec = getattr(ctx, "recorder", None)
        if rec is None:
            return False
        return rec.sample(ctx, phase, kind=kind, force=force, srf_frame=srf_frame)
    except Exception:
        return False


def record_event(
    ctx: FlightContext,
    phase: str,
    label: str,
    *,
    kind: str = "aircraft",
    category: str = "behavior",
    srf_frame=None,
) -> bool:
    """Record a named flight event if `ctx` has an active FlightRecorder."""
    try:
        rec = getattr(ctx, "recorder", None)
        if rec is None:
            return False
        return rec.event(ctx, phase, label, kind=kind, category=category, srf_frame=srf_frame)
    except Exception:
        return False
