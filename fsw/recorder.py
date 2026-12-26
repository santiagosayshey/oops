"""Adaptive Schema v2 JSONL flight-data recorder for full-mission orbital, aircraft, and surface telemetry."""

from __future__ import annotations

from datetime import datetime
import json
import math
import os
from pathlib import Path
import re
import time
from typing import Callable, TextIO

from .connection import FlightContext, stage_dv_snapshot
from .log import ARCHIVE_MISSION_DIR, LOGS_DIR, ROOT_DIR, get_logger, resolve_mission_dir

log = get_logger("recorder")

FLIGHT_DIR_ENV = "OOPS_FLIGHT_DIR"
FLIGHTS_DIR = ARCHIVE_MISSION_DIR / "logs"
GUIDANCE_STATUS_PATH = LOGS_DIR / "flight_guidance.json"
SCHEMA_VERSION = 2

_last_guidance_sig: tuple[Path, str, bool, str, int] | None = None
_last_guidance_write_ts: float = -1e9

_RAILS_RATES: tuple[int, ...] = (1, 5, 10, 50, 100, 1000, 10000, 100000)

_AIRCRAFT_PHASES: frozenset[str] = frozenset(
    {
        "aircraft",
        "takeoff",
        "climb",
        "cruise",
        "approach_gate",
        "approach",
        "rollout",
    }
)

_HIGH_RATE_PHASES: frozenset[str] = _AIRCRAFT_PHASES | frozenset(
    {
        "ascent",
        "landing",
        "docking",
        "reentry",
    }
)

_HIGH_RATE_SITUATIONS: frozenset[str] = frozenset({"pre_launch", "flying"})
_NON_ALPHA_NUM_RE = re.compile(r"[^a-z0-9]+")


def infer_mission_group(mission_name: str) -> str:
    """Derive a canonical mission_group slug from a mission or sub-craft name.

    Examples:
      'orion_2_phoebe' -> 'orion_2'
      'orion_2_s2_disposal' -> 'orion_2'
      'Orion 2' -> 'orion_2'
      'helios_ft_1' -> 'helios_ft_1'
      'Helios FT-1' -> 'helios_ft_1'
    """
    norm = _NON_ALPHA_NUM_RE.sub("_", str(mission_name or "").strip().lower()).strip("_")
    if not norm:
        return "mission"
    tokens = [t for t in norm.split("_") if t]
    for idx, tok in enumerate(tokens):
        if idx >= 1 and tok.isdigit():
            return "_".join(tokens[: idx + 1])
    return norm


def infer_phase(ctx: FlightContext, *, fallback: str = "coast") -> str:
    """Infer a canonical flight phase from the active vessel's current situation."""
    try:
        sit = str(ctx.vessel.situation.name)
    except Exception:
        return fallback
    if sit in ("pre_launch", "landed", "splashed"):
        return "surface"
    if sit == "flying":
        return "ascent"
    return fallback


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


def _read_dv_ms(ctx: FlightContext, v, current_stage: int, *, atmo: bool = False) -> float:
    """Return active-stage (or remaining total) delta-v in m/s from a single stage_dv_snapshot call."""
    snap = stage_dv_snapshot(ctx, atmo=atmo, vessel=v, current_stage=current_stage)
    if snap is None:
        return 0.0
    active_dv, total_dv = snap
    dv = active_dv if active_dv > 0.0 else total_dv
    return round(dv, 1) if dv > 0.0 else 0.0


def _read_fuel_and_ec(v) -> tuple[float, float, float]:
    """Return (liquid_fuel_units, fuel_pct_0_100, ec_pct_0_100) defensively."""
    lf_amt = 0.0
    fuel_pct = 0.0
    ec_pct = 0.0
    try:
        res = v.resources
        lf_amt = _safe_float(lambda: float(res.amount("LiquidFuel")), 0.0, 1)
        lf_max = _safe_float(lambda: float(res.max("LiquidFuel")), 0.0)
        ox_max = _safe_float(lambda: float(res.max("Oxidizer")), 0.0)
        if (lf_max + ox_max) > 0.0:
            ox_amt = _safe_float(lambda: float(res.amount("Oxidizer")), 0.0)
            fuel_pct = round(max(0.0, min(100.0, 100.0 * (lf_amt + ox_amt) / (lf_max + ox_max))), 1)
        else:
            for rname in ("MonoPropellant", "SolidFuel", "XenonGas"):
                rmax = _safe_float(lambda r=rname: float(res.max(r)), 0.0)
                if rmax > 0.0:
                    ramt = _safe_float(lambda r=rname: float(res.amount(r)), 0.0)
                    fuel_pct = round(max(0.0, min(100.0, 100.0 * ramt / rmax)), 1)
                    break

        ec_max = _safe_float(lambda: float(res.max("ElectricCharge")), 0.0)
        if ec_max > 0.0:
            ec_amt = _safe_float(lambda: float(res.amount("ElectricCharge")), 0.0)
            ec_pct = round(max(0.0, min(100.0, 100.0 * ec_amt / ec_max)), 1)
    except Exception:
        pass
    return lf_amt, fuel_pct, ec_pct


def _read_skin_k(v, fl) -> float:
    """Return representative skin temperature in Kelvin (1 fast RPC on root part, fallback total air temp)."""
    try:
        root = v.parts.root
        if root is not None:
            t_skin = float(root.skin_temperature)
            if math.isfinite(t_skin) and t_skin > 0.0:
                return round(t_skin, 1)
    except Exception:
        pass
    if fl is not None:
        return _safe_float(lambda: float(fl.total_air_temperature), 0.0, 1)
    return 0.0


def _read_target_snapshot(ctx: FlightContext, v, body, body_name: str) -> dict | None:
    """Return compact same-SOI target vessel Keplerian snapshot, or None when no valid target."""
    try:
        sc = ctx.sc
        tgt = getattr(sc, "target_vessel", None)
        if tgt is None:
            port = getattr(sc, "target_docking_port", None)
            if port is not None:
                tgt = port.part.vessel
        if tgt is None or tgt == v:
            return None
        tgt_orbit = tgt.orbit
        tgt_body = tgt_orbit.body
        tgt_body_name = _safe_str(lambda: str(tgt_body.name), "")
        if not tgt_body_name or tgt_body_name != body_name:
            return None

        dist_m = 0.0
        try:
            frame = body.non_rotating_reference_frame
            p1 = v.position(frame)
            p2 = tgt.position(frame)
            dist = math.sqrt(sum((float(a) - float(b)) ** 2 for a, b in zip(p1, p2)))
            if math.isfinite(dist):
                dist_m = round(dist, 1)
        except Exception:
            dist_m = 0.0

        return {
            "name": _safe_str(lambda: str(tgt.name), "Target"),
            "body": tgt_body_name,
            "sma": _safe_float(lambda: float(tgt_orbit.semi_major_axis), 0.0, 1),
            "ecc": _safe_float(lambda: float(tgt_orbit.eccentricity), 0.0, 6),
            "inc": _safe_float(lambda: math.degrees(float(tgt_orbit.inclination)), 0.0, 4),
            "lan": _safe_float(lambda: math.degrees(float(tgt_orbit.longitude_of_ascending_node)), 0.0, 4),
            "argp": _safe_float(lambda: math.degrees(float(tgt_orbit.argument_of_periapsis)), 0.0, 4),
            "ma": _safe_float(lambda: float(tgt_orbit.mean_anomaly), 0.0, 6),
            "ap": _safe_float(lambda: float(tgt_orbit.apoapsis_altitude), 0.0, 1),
            "pe": _safe_float(lambda: float(tgt_orbit.periapsis_altitude), 0.0, 1),
            "dist_m": dist_m,
        }
    except Exception:
        return None


def resolve_flight_dir(*, root: Path | None = None, use_env: bool = True) -> Path:
    """Resolve JSONL telemetry directory (`OOPS_FLIGHT_DIR` -> `<mission_dir>/logs/` -> `missions/archive/logs/`)."""
    base_root = (root or ROOT_DIR).resolve()
    if use_env:
        env_dir = os.environ.get(FLIGHT_DIR_ENV, "").strip()
        if env_dir:
            p = Path(env_dir).expanduser()
            return p.resolve() if p.is_absolute() else (base_root / p).resolve()
    return resolve_mission_dir(root=root, use_env=use_env) / "logs"


class FlightRecorder:
    """Adaptive Schema v2 JSONL flight-data recorder (1.0 Hz active/atmo, 10.0 s sparse Keplerian coast)."""

    def __init__(
        self,
        mission_name: str,
        *,
        out_dir: Path | None = None,
        enabled: bool = True,
        min_dt_ut: float = 1.0,
        min_dt_wall: float = 0.25,
        sparse_interval: float = 10.0,
        mission_group: str | None = None,
    ) -> None:
        self.mission_name = mission_name
        self.mission_group = mission_group or infer_mission_group(mission_name)
        self.out_dir = Path(out_dir) if out_dir is not None else resolve_flight_dir()
        self.enabled = enabled
        self.min_dt_ut = float(min_dt_ut)
        self.min_dt_wall = float(min_dt_wall)
        self.sparse_interval = float(sparse_interval)

        self.path: Path | None = None
        self.kind: str | None = None
        self._fh: TextIO | None = None
        self._ut0: float | None = None
        self._last_sample_ut: float | None = None
        self._last_sample_wall: float = 0.0
        self._last_phase: str | None = None
        self._last_body: str | None = None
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

    def start(self, ctx: FlightContext, *, kind: str = "mission", srf_frame=None) -> Path | None:
        """Idempotently open the JSONL file and write the Schema v2 metadata header."""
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
        body_name = _safe_str(lambda: str(body.name), "Kerbin") if body is not None else "Kerbin"

        meta = {
            "type": "meta",
            "schema": SCHEMA_VERSION,
            "version": SCHEMA_VERSION,
            "mission": self.mission_name,
            "mission_group": self.mission_group,
            "vessel": _safe_str(lambda: str(v.name), "Unknown") if v is not None else "Unknown",
            "kind": kind,
            "started_at": datetime.now().astimezone().isoformat(timespec="seconds"),
            "ut_start": round(ut0, 2),
            "body": body_name,
            "body_radius_m": _safe_float(lambda: float(body.equatorial_radius), 600000.0, 1) if body is not None else 600000.0,
            "origin_lat": _safe_float(lambda: float(fl.latitude), 0.0, 4) if fl is not None else 0.0,
            "origin_lon": _safe_float(lambda: float(fl.longitude), 0.0, 4) if fl is not None else 0.0,
            "origin_alt": _safe_float(lambda: float(fl.mean_altitude), 0.0, 1) if fl is not None else 0.0,
        }
        if not self._write_record(meta):
            return None

        log.info("Flight recorder started -> %s (%s, schema v%d)", path.name, kind, SCHEMA_VERSION)
        return self.path

    def sample(
        self,
        ctx: FlightContext,
        phase: str,
        *,
        kind: str = "mission",
        force: bool = False,
        srf_frame=None,
        now_wall: float | None = None,
    ) -> bool:
        """Record an adaptive Schema v2 telemetry sample (1.0 s active/atmo, 10.0 s sparse coast; never raises)."""
        if not self.enabled:
            return False
        if self._fh is None:
            if self.start(ctx, kind=kind, srf_frame=srf_frame) is None:
                return False

        phase_str = str(phase)
        wall = time.monotonic() if now_wall is None else float(now_wall)

        # Fast wall-clock guard avoids redundant RPCs when called inside tight poll loops on unchanged phase.
        if (
            not force
            and self._last_sample_ut is not None
            and phase_str == self._last_phase
            and (wall - self._last_sample_wall) < self.min_dt_wall
        ):
            return False

        ut = _safe_float(lambda: float(ctx.sc.ut), -1.0)

        # 1-RPC early-out: inside the minimum UT spacing on an unchanged phase, skip every vessel/orbit/flight RPC.
        if (
            not force
            and ut >= 0.0
            and self._last_sample_ut is not None
            and phase_str == self._last_phase
            and 0.0 <= (ut - self._last_sample_ut) < self.min_dt_ut
        ):
            return False

        try:
            v = ctx.vessel
        except Exception:
            return False

        orbit = None
        body = None
        try:
            orbit = v.orbit
            body = orbit.body
        except Exception:
            pass

        body_name = _safe_str(lambda: str(body.name), "Kerbin") if body is not None else "Kerbin"
        sit = _safe_str(lambda: str(v.situation.name), "unknown")
        thrust_kn = _safe_float(lambda: float(v.thrust) / 1000.0, 0.0, 2)

        fl = None
        att = None
        try:
            frame = srf_frame if srf_frame is not None else (body.reference_frame if body is not None else None)
            fl = v.flight(frame) if frame is not None else v.flight()
        except Exception:
            pass
        try:
            att = v.flight()
        except Exception:
            pass

        alt_m = _safe_float(lambda: float(fl.mean_altitude), 0.0, 1) if fl is not None else 0.0
        has_atmo = _safe_bool(lambda: bool(body.has_atmosphere), False) if body is not None else False
        atmo_depth_m = _safe_float(lambda: float(body.atmosphere_depth), 0.0) if has_atmo and body is not None else 0.0
        in_atmo = bool(has_atmo and atmo_depth_m > 0.0 and alt_m < atmo_depth_m)

        transition = (phase_str != self._last_phase) or (body_name != self._last_body)
        is_high_rate = (
            force
            or transition
            or in_atmo
            or thrust_kn > 0.1
            or phase_str in _HIGH_RATE_PHASES
            or sit in _HIGH_RATE_SITUATIONS
        )

        if not force and not transition and self._last_sample_ut is not None:
            dt_wall = wall - self._last_sample_wall
            if is_high_rate:
                if ut >= 0.0:
                    dt_ut = ut - self._last_sample_ut
                    if 0.0 <= dt_ut < self.min_dt_ut:
                        return False
                elif dt_wall < self.min_dt_ut:
                    return False
            else:
                if dt_wall < self.sparse_interval:
                    return False

        if ut < 0.0:
            ut = self._last_sample_ut if self._last_sample_ut is not None else 0.0
        if self._ut0 is None:
            self._ut0 = ut
        t_rel = max(0.0, ut - self._ut0)

        radar_m = _safe_float(lambda: float(fl.surface_altitude), 0.0, 1) if fl is not None else 0.0
        spd = _safe_float(lambda: float(fl.speed), 0.0, 1) if fl is not None else 0.0
        vspd = _safe_float(lambda: float(fl.vertical_speed), 0.0, 1) if fl is not None else 0.0
        hspd = _safe_float(lambda: float(fl.horizontal_speed), 0.0, 1) if fl is not None else 0.0
        stage = _safe_int(lambda: int(v.control.current_stage), 0)
        lf_amt, fuel_pct, ec_pct = _read_fuel_and_ec(v)
        use_atmo_dv = (phase_str in _AIRCRAFT_PHASES) or (self.kind == "aircraft" and in_atmo)
        dv = _read_dv_ms(ctx, v, stage, atmo=use_atmo_dv)

        in_aero = in_atmo or (phase_str in _AIRCRAFT_PHASES) or (self.kind == "aircraft")
        if in_aero and fl is not None:
            ias = _safe_float(lambda: float(fl.equivalent_air_speed), 0.0, 1)
            mach = _safe_float(lambda: float(fl.mach), 0.0, 2)
            q_pa = _safe_float(lambda: float(fl.dynamic_pressure), 0.0, 1)
            q_kpa = round(q_pa / 1000.0, 3)
            aoa = _safe_float(lambda: float(fl.angle_of_attack), 0.0, 1)
            g_load = _safe_float(lambda: float(fl.g_force), 0.0, 2)
            skin_k = _read_skin_k(v, fl)
        else:
            ias = 0.0
            mach = 0.0
            q_pa = 0.0
            q_kpa = 0.0
            aoa = 0.0
            g_load = 0.0
            skin_k = 0.0

        if orbit is not None:
            ap_m = _safe_float(lambda: float(orbit.apoapsis_altitude), 0.0, 1)
            pe_m = _safe_float(lambda: float(orbit.periapsis_altitude), 0.0, 1)
            sma_m = _safe_float(lambda: float(orbit.semi_major_axis), 0.0, 1)
            ecc = _safe_float(lambda: float(orbit.eccentricity), 0.0, 6)
            inc_deg = _safe_float(lambda: math.degrees(float(orbit.inclination)), 0.0, 4)
            lan_deg = _safe_float(lambda: math.degrees(float(orbit.longitude_of_ascending_node)), 0.0, 4)
            argp_deg = _safe_float(lambda: math.degrees(float(orbit.argument_of_periapsis)), 0.0, 4)
            ma_rad = _safe_float(lambda: float(orbit.mean_anomaly), 0.0, 6)
            ta_rad = _safe_float(lambda: float(orbit.true_anomaly), 0.0, 6)
            ospd = _safe_float(lambda: float(orbit.speed), 0.0, 1)
        else:
            ap_m = pe_m = sma_m = ecc = inc_deg = lan_deg = argp_deg = ma_rad = ta_rad = ospd = 0.0

        rec: dict = {
            "type": "sample",
            "t": round(t_rel, 2),
            "ut": round(ut, 2),
            "phase": phase_str,
            "body": body_name,
            "sit": sit,
            "lat": _safe_float(lambda: float(fl.latitude), 0.0, 4) if fl is not None else 0.0,
            "lon": _safe_float(lambda: float(fl.longitude), 0.0, 4) if fl is not None else 0.0,
            "alt": alt_m,
            "radar": radar_m,
            "spd": spd,
            "vspd": vspd,
            "hspd": hspd,
            "pitch": _safe_float(lambda: float(att.pitch), 0.0, 1) if att is not None else 0.0,
            "hdg": _safe_float(lambda: float(att.heading), 0.0, 1) if att is not None else 0.0,
            "roll": _safe_float(lambda: float(att.roll), 0.0, 1) if att is not None else 0.0,
            "thr": _safe_float(lambda: float(v.control.throttle), 0.0, 2),
            "thrust_kn": thrust_kn,
            "stage": stage,
            "dv": dv,
            "fuel_pct": fuel_pct,
            "ec_pct": ec_pct,
            # Aero fields (0.0 in vacuum)
            "ias": ias,
            "mach": mach,
            "q_kpa": q_kpa,
            "aoa": aoa,
            "g": g_load,
            "skin_k": skin_k,
            # Orbital Keplerian fields
            "ap": ap_m,
            "pe": pe_m,
            "sma": sma_m,
            "ecc": ecc,
            "inc": inc_deg,
            "lan": lan_deg,
            "argp": argp_deg,
            "ma": ma_rad,
            "ta": ta_rad,
            "ospd": ospd,
            # v1 compatibility fields
            "agl": radar_m,
            "vs": vspd,
            "q_pa": q_pa,
            "fuel": lf_amt,
            "warp": _warp_multiplier(ctx.sc),
            "biome": _safe_str(lambda: str(v.biome), ""),
            "gear": _safe_bool(lambda: bool(v.control.gear), False),
            "ap_km": round(ap_m / 1000.0, 2),
            "pe_km": round(pe_m / 1000.0, 2),
        }

        tgt_snap = _read_target_snapshot(ctx, v, body, body_name) if body is not None else None
        if tgt_snap is not None:
            rec["tgt"] = tgt_snap

        if self._write_record(rec):
            self._last_sample_ut = ut
            self._last_sample_wall = wall
            self._last_phase = phase_str
            self._last_body = body_name
            self._sample_count += 1
            return True
        return False

    def event(
        self,
        ctx: FlightContext,
        phase: str,
        label: str,
        *,
        kind: str = "mission",
        category: str = "behavior",
        srf_frame=None,
    ) -> bool:
        """Record a discrete named Schema v2 flight event (never raises)."""
        if not self.enabled:
            return False
        if self._fh is None:
            if self.start(ctx, kind=kind, srf_frame=srf_frame) is None:
                return False

        ut = _safe_float(lambda: float(ctx.sc.ut), self._last_sample_ut or 0.0)
        if self._ut0 is None:
            self._ut0 = ut
        t_rel = max(0.0, ut - self._ut0)

        v = None
        orbit = None
        body = None
        fl = None
        try:
            v = ctx.vessel
            orbit = v.orbit
            body = orbit.body
            frame = srf_frame if srf_frame is not None else body.reference_frame
            fl = v.flight(frame)
        except Exception:
            pass

        body_name = _safe_str(lambda: str(body.name), "Kerbin") if body is not None else "Kerbin"
        alt_m = _safe_float(lambda: float(fl.mean_altitude), 0.0, 1) if fl is not None else 0.0
        has_atmo = _safe_bool(lambda: bool(body.has_atmosphere), False) if body is not None else False
        atmo_depth_m = _safe_float(lambda: float(body.atmosphere_depth), 0.0) if has_atmo and body is not None else 0.0
        in_aero = bool(has_atmo and atmo_depth_m > 0.0 and alt_m < atmo_depth_m) or (str(phase) in _AIRCRAFT_PHASES)

        rec = {
            "type": "event",
            "t": round(t_rel, 2),
            "ut": round(ut, 2),
            "phase": str(phase),
            "body": body_name,
            "label": str(label),
            "category": str(category),
            "lat": _safe_float(lambda: float(fl.latitude), 0.0, 4) if fl is not None else 0.0,
            "lon": _safe_float(lambda: float(fl.longitude), 0.0, 4) if fl is not None else 0.0,
            "alt": alt_m,
            "radar": _safe_float(lambda: float(fl.surface_altitude), 0.0, 1) if fl is not None else 0.0,
            "spd": _safe_float(lambda: float(fl.speed), 0.0, 1) if fl is not None else 0.0,
            "mach": _safe_float(lambda: float(fl.mach), 0.0, 2) if (in_aero and fl is not None) else 0.0,
            "ap": _safe_float(lambda: float(orbit.apoapsis_altitude), 0.0, 1) if orbit is not None else 0.0,
            "pe": _safe_float(lambda: float(orbit.periapsis_altitude), 0.0, 1) if orbit is not None else 0.0,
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
    kind: str = "mission",
    force: bool = False,
    srf_frame=None,
) -> bool:
    """Record an adaptive Schema v2 telemetry sample if `ctx` has an active FlightRecorder."""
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
    kind: str = "mission",
    category: str = "behavior",
    srf_frame=None,
) -> bool:
    """Record a named Schema v2 flight event if `ctx` has an active FlightRecorder."""
    try:
        rec = getattr(ctx, "recorder", None)
        if rec is None:
            return False
        return rec.event(ctx, phase, label, kind=kind, category=category, srf_frame=srf_frame)
    except Exception:
        return False


def publish_guidance_status(
    phase: str,
    *,
    warp_ok: bool,
    warp_reason: str = "",
    max_warp: int = 1,
    path: Path | None = None,
    now: float | None = None,
) -> bool:
    """Atomically publish live maneuver phase and warp permission to logs/flight_guidance.json."""
    global _last_guidance_sig, _last_guidance_write_ts
    target = GUIDANCE_STATUS_PATH if path is None else Path(path)
    t = time.time() if now is None else float(now)
    clamped_max = max(1, min(4, int(max_warp)))
    sig = (target, str(phase), bool(warp_ok), str(warp_reason), clamped_max)
    if sig == _last_guidance_sig and (t - _last_guidance_write_ts) < 5.0:
        return False

    payload = {
        "ts": round(t, 3),
        "phase": sig[1],
        "warp_ok": sig[2],
        "warp_reason": sig[3],
        "max_warp": clamped_max,
    }
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        tmp = target.with_suffix(".tmp")
        tmp.write_text(json.dumps(payload, separators=(",", ":")), encoding="utf-8")
        os.replace(tmp, target)
        _last_guidance_sig = sig
        _last_guidance_write_ts = t
        return True
    except OSError:
        return False


def clear_guidance_status(path: Path | None = None) -> None:
    """Clear the live flight guidance status file and reset the publish cache."""
    global _last_guidance_sig, _last_guidance_write_ts
    target = GUIDANCE_STATUS_PATH if path is None else Path(path)
    _last_guidance_sig = None
    _last_guidance_write_ts = -1e9
    for candidate in (target, target.with_suffix(".tmp")):
        try:
            candidate.unlink(missing_ok=True)
        except OSError:
            pass
