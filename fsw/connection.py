"""Connection, telemetry, CommNet, and safety-gate helpers for OOPS FSW."""

from __future__ import annotations

import math
import re
import subprocess
import time
from dataclasses import dataclass

import krpc

from .log import get_logger

log = get_logger("connection")


def detect_wsl_host_ip() -> str | None:
    """Return the Windows host gateway IP when running under WSL2 NAT mode."""
    try:
        out = subprocess.check_output(["ip", "route", "show", "default"], text=True)
        match = re.search(r"default via (\d+\.\d+\.\d+\.\d+)", out)
        if match:
            return match.group(1)
    except Exception:
        pass
    return None


def connect(
    name: str = "OOPS FSW",
    host: str | None = None,
    port: int = 50000,
    handshake_timeout: float = 3.0,
) -> krpc.Connection:
    """Connect to KSP's kRPC 0.8.0 server (tries 127.0.0.1 then WSL gateway)."""
    candidates = [host] if host else ["127.0.0.1"]
    if not host:
        wsl_ip = detect_wsl_host_ip()
        if wsl_ip and wsl_ip not in candidates:
            candidates.append(wsl_ip)

    last_err = None
    for addr in candidates:
        try:
            return krpc.connect(name=name, address=addr, port=port, handshake_timeout=handshake_timeout)
        except Exception as exc:
            last_err = exc
    raise RuntimeError(f"Could not connect to kRPC on {candidates}: {last_err}")


def format_alt(alt_m: float) -> str:
    """Format an altitude in meters as a human-readable m / km / Mm string."""
    if abs(alt_m) >= 1_000_000:
        return f"{alt_m / 1_000_000:.2f} Mm"
    if abs(alt_m) >= 1000:
        return f"{alt_m / 1000:.1f} km"
    return f"{alt_m:.0f} m"


def _finite_float(val: object) -> float | None:
    if isinstance(val, (int, float)) and not isinstance(val, bool):
        fval = float(val)
        if math.isfinite(fval):
            return fval
    return None


_ATMOSPHERIC_SITUATIONS = frozenset({"pre_launch", "landed", "splashed", "flying"})


def _is_pre_launch(v) -> bool:
    """Return True when `v` is on the launch pad (`pre_launch`) with zero part walks."""
    try:
        return getattr(getattr(v, "situation", None), "name", None) == "pre_launch"
    except Exception:
        return False


def _is_in_atmosphere(v) -> bool:
    """Return True when `v` is operating inside a body's atmosphere (pad, surface, or flying)."""
    try:
        sit = getattr(getattr(v, "situation", None), "name", None)
        if sit not in _ATMOSPHERIC_SITUATIONS:
            return False
        body = getattr(getattr(v, "orbit", None), "body", None)
        return getattr(body, "has_atmosphere", False) is True
    except Exception:
        return False


def _resolve_active_stage_dv(
    by_stage: dict[int, float],
    cur: int,
    v,
    *,
    allow_active_engine_fallback: bool = False,
) -> float:
    """Resolve active-stage dV from `by_stage` without falling through to un-staged dry lower stages."""
    if cur in by_stage:
        return by_stage[cur]
    if _is_pre_launch(v):
        return by_stage.get(cur - 1, 0.0)
    if allow_active_engine_fallback:
        # Stock VesselDeltaV places arm_stage()-activated engines under eng.part.stage (< cur)
        # rather than cur; sum active engine stages only when cur is absent from by_stage.
        active_stages: set[int] = set()
        try:
            for eng in getattr(getattr(v, "parts", None), "engines", ()) or ():
                if getattr(eng, "active", False) is True:
                    st_num = getattr(getattr(eng, "part", None), "stage", None)
                    if isinstance(st_num, int) and not isinstance(st_num, bool):
                        active_stages.add(st_num)
        except Exception:
            pass
        if active_stages:
            return sum(by_stage.get(s, 0.0) for s in active_stages)
    return 0.0


def _resolve_ready_mj(ctx: FlightContext):
    """Return a ready MechJeb service handle from `ctx`, or None."""
    conn = getattr(ctx, "conn", None)
    conn_mj = getattr(conn, "mech_jeb", None) if conn is not None else None
    if conn_mj is not None and getattr(conn_mj, "available", False) is True and getattr(conn_mj, "ready", False) is True:
        return conn_mj
    ctx_mj = getattr(ctx, "mj", None)
    if ctx_mj is not None and ctx_mj is not conn_mj:
        if getattr(ctx_mj, "available", False) is True and getattr(ctx_mj, "ready", False) is True:
            return ctx_mj
    return None


def _parse_mj_segments(raw_segs) -> tuple[dict[int, float], float] | None:
    if not isinstance(raw_segs, (list, tuple)):
        return None
    by_stage: dict[int, float] = {}
    total_dv = 0.0
    for seg in raw_segs:
        stg = getattr(seg, "stage", None)
        dv = _finite_float(getattr(seg, "delta_v", None))
        if not isinstance(stg, int) or isinstance(stg, bool) or dv is None:
            continue
        if dv < 0.0:
            dv = 0.0
        by_stage[stg] = by_stage.get(stg, 0.0) + dv
        total_dv += dv
    return by_stage, total_dv


def _mj_stage_dv_map(ctx: FlightContext, *, atmo: bool = False, vessel=None) -> tuple[dict[int, float], float] | None:
    """Return ({stage_num: dv_ms}, total_dv_ms) from a single MechJeb `stage_stats` RPC, or None."""
    mj = _resolve_ready_mj(ctx)
    if mj is None:
        return None
    try:
        stats = mj.stage_stats
    except Exception as exc:
        log.debug("MechJeb stage_stats query failed: %s", exc)
        return None
    parsed = _parse_mj_segments(getattr(stats, "atmosphere" if atmo else "vacuum", None))
    if parsed is None:
        return None
    by_stage, total_dv = parsed
    # Air-breathing jets report 0 vacuum dV in atmosphere; reuse stats.atmosphere from the same 1 RPC.
    if not atmo and total_dv <= 0.0:
        atmo_parsed = _parse_mj_segments(getattr(stats, "atmosphere", None))
        if atmo_parsed is not None and atmo_parsed[1] > 0.0:
            v = vessel if vessel is not None else ctx.vessel
            if _is_in_atmosphere(v):
                return atmo_parsed
    return by_stage, total_dv


def _stock_total_dv(v, *, atmo: bool = False) -> float | None:
    """Return total delta-v (m/s) from stock KSP VesselDeltaV when `delta_v_ready`, or None."""
    try:
        if getattr(v, "delta_v_ready", False) is not True:
            return None
        val = _finite_float(getattr(v, "delta_v" if atmo else "vacuum_delta_v", None))
        return max(0.0, val) if val is not None else None
    except Exception as exc:
        log.debug("Stock VesselDeltaV total query failed: %s", exc)
        return None


def _stock_stage_dv_map(v, *, atmo: bool = False) -> tuple[dict[int, float], float] | None:
    """Return ({stage_num: dv_ms}, total_dv_ms) from stock KSP `vessel.stages` when `delta_v_ready`, or None."""
    try:
        if getattr(v, "delta_v_ready", False) is not True:
            return None
        raw_stages = getattr(v, "stages", None)
        if not isinstance(raw_stages, (list, tuple)):
            return None
        attr = "delta_v" if atmo else "vacuum_delta_v"
        by_stage: dict[int, float] = {}
        sum_dv = 0.0
        for stg in raw_stages:
            num = getattr(stg, "number", None)
            dv = _finite_float(getattr(stg, attr, None))
            if not isinstance(num, int) or isinstance(num, bool) or dv is None:
                continue
            if dv < 0.0:
                dv = 0.0
            by_stage[num] = by_stage.get(num, 0.0) + dv
            sum_dv += dv
        raw_total = _finite_float(getattr(v, attr, None))
        total_dv = max(0.0, raw_total) if raw_total is not None else sum_dv
        return by_stage, total_dv
    except Exception as exc:
        log.debug("Stock VesselDeltaV stages query failed: %s", exc)
        return None


def _ker_stage_dv_snapshot(
    ctx: FlightContext,
    v,
    *,
    current_stage: int | None = None,
    need_active: bool = True,
) -> tuple[float, float] | None:
    """Return (active_dv_ms, total_dv_ms) from KER `stages(v)` when available, or None."""
    try:
        conn = getattr(ctx, "conn", None)
        ker = getattr(conn, "kerbal_engineer_redux", None) if conn is not None else None
        if ker is None or getattr(ker, "available", False) is not True:
            return None
        stages = list(ker.stages(v))
        if not stages:
            return 0.0, 0.0
        totals = [float(s.total_delta_v) for s in stages if math.isfinite(float(s.total_delta_v))]
        total_dv = max(0.0, max(totals)) if totals else 0.0
        if not need_active:
            return 0.0, total_dv

        ordered = sorted(stages, key=lambda s: int(s.number), reverse=True)
        active_stages: set[int] = set()
        has_active_engine = False
        try:
            for eng in getattr(getattr(v, "parts", None), "engines", ()) or ():
                if getattr(eng, "active", False) is True:
                    has_active_engine = True
                    part = getattr(eng, "part", None)
                    st_num = getattr(part, "stage", None)
                    if isinstance(st_num, int) and not isinstance(st_num, bool):
                        active_stages.add(st_num)
        except Exception:
            pass
        if has_active_engine:
            for s in ordered:
                if int(s.number) in active_stages:
                    dv = float(s.delta_v)
                    if math.isfinite(dv) and dv > 0.0:
                        return dv, total_dv
            return 0.0, total_dv

        cur = int(v.control.current_stage) if current_stage is None else int(current_stage)
        for s in stages:
            if int(s.number) == cur:
                dv = float(s.delta_v)
                if math.isfinite(dv) and dv > 0.0:
                    return dv, total_dv
                break
        for s in ordered:
            dv = float(s.delta_v)
            if math.isfinite(dv) and dv > 0.0:
                return dv, total_dv
        return 0.0, total_dv
    except Exception as exc:
        log.debug("KER delta-v query failed: %s", exc)
        return None


def dv_provider(ctx: FlightContext, *, vessel=None) -> str | None:
    """Return active delta-v provider name ('mechjeb', 'stock', 'ker'), or None if unavailable."""
    try:
        if _resolve_ready_mj(ctx) is not None:
            return "mechjeb"
        v = vessel if vessel is not None else ctx.vessel
        if getattr(v, "delta_v_ready", False) is True:
            return "stock"
        conn = getattr(ctx, "conn", None)
        ker = getattr(conn, "kerbal_engineer_redux", None) if conn is not None else None
        if ker is not None and getattr(ker, "available", False) is True:
            return "ker"
        return None
    except Exception:
        return None


def has_dv_provider(ctx: FlightContext, *, vessel=None) -> bool:
    """Return True if MechJeb stage_stats, Stock VesselDeltaV, or KER is live on `ctx`."""
    return dv_provider(ctx, vessel=vessel) is not None


def stage_dv_map(
    ctx: FlightContext,
    *,
    atmo: bool = False,
    vessel=None,
) -> tuple[str, dict[int, float], float] | None:
    """Return (provider, {stage_num: dv_ms}, total_dv_ms) from MechJeb stage_stats or Stock VesselDeltaV, or None."""
    try:
        mj_map = _mj_stage_dv_map(ctx, atmo=atmo, vessel=vessel)
        if mj_map is not None:
            return "mechjeb", mj_map[0], mj_map[1]
        v = vessel if vessel is not None else ctx.vessel
        stock_map = _stock_stage_dv_map(v, atmo=atmo)
        if stock_map is not None:
            return "stock", stock_map[0], stock_map[1]
        return None
    except Exception as exc:
        log.debug("Stage delta-v map query failed: %s", exc)
        return None


def stage_dv_snapshot(
    ctx: FlightContext,
    *,
    atmo: bool = False,
    vessel=None,
    current_stage: int | None = None,
) -> tuple[float, float] | None:
    """Return (active_dv_ms, total_dv_ms) from MechJeb stage_stats (1 RPC), Stock VesselDeltaV, or KER."""
    try:
        v = vessel if vessel is not None else ctx.vessel
        mj_map = _mj_stage_dv_map(ctx, atmo=atmo, vessel=v)
        if mj_map is not None:
            by_stage, total_dv = mj_map
            cur = int(v.control.current_stage) if current_stage is None else int(current_stage)
            return _resolve_active_stage_dv(by_stage, cur, v, allow_active_engine_fallback=False), total_dv

        stock_map = _stock_stage_dv_map(v, atmo=atmo)
        if stock_map is not None:
            by_stage, total_dv = stock_map
            cur = int(v.control.current_stage) if current_stage is None else int(current_stage)
            return _resolve_active_stage_dv(by_stage, cur, v, allow_active_engine_fallback=True), total_dv

        return _ker_stage_dv_snapshot(ctx, v, current_stage=current_stage, need_active=True)
    except Exception as exc:
        log.debug("Stage delta-v snapshot failed: %s", exc)
        return None


def stage_dv_ms(
    ctx: FlightContext,
    total: bool = False,
    *,
    atmo: bool = False,
    vessel=None,
    current_stage: int | None = None,
) -> float:
    """Return delta-v (m/s) for the active stage or full vessel via MechJeb stage_stats -> Stock -> KER."""
    try:
        mj_map = _mj_stage_dv_map(ctx, atmo=atmo, vessel=vessel)
        if mj_map is not None:
            by_stage, total_dv = mj_map
            if total:
                return total_dv
            v = vessel if vessel is not None else ctx.vessel
            cur = int(v.control.current_stage) if current_stage is None else int(current_stage)
            return _resolve_active_stage_dv(by_stage, cur, v, allow_active_engine_fallback=False)

        v = vessel if vessel is not None else ctx.vessel
        if total:
            stock_tot = _stock_total_dv(v, atmo=atmo)
            if stock_tot is not None:
                return stock_tot
        stock_map = _stock_stage_dv_map(v, atmo=atmo)
        if stock_map is not None:
            by_stage, total_dv = stock_map
            if total:
                return total_dv
            cur = int(v.control.current_stage) if current_stage is None else int(current_stage)
            return _resolve_active_stage_dv(by_stage, cur, v, allow_active_engine_fallback=True)

        ker_snap = _ker_stage_dv_snapshot(ctx, v, current_stage=current_stage, need_active=not total)
        if ker_snap is not None:
            return ker_snap[1] if total else ker_snap[0]
        return 0.0
    except Exception as exc:
        log.debug("Stage delta-v query failed: %s", exc)
        return 0.0


@dataclass
class FlightContext:
    """Thin live wrapper over an active kRPC 0.8.0 connection."""

    conn: krpc.Connection
    autowarp: bool = True

    @property
    def sc(self):
        return self.conn.space_center

    @property
    def mj(self):
        return self.conn.mech_jeb

    @property
    def vessel(self):
        return self.sc.active_vessel

    @property
    def scene(self) -> str:
        return self.conn.krpc.game_scene.name

    def require_flight(self, require_mechjeb: bool = True) -> None:
        if self.scene != "flight":
            raise RuntimeError(f"Expected 'flight' scene, currently in '{self.scene}'.")
        if require_mechjeb and (not self.mj.available or not self.mj.ready):
            raise RuntimeError(
                f"MechJeb is not ready on {self.vessel.name} "
                f"(available={self.mj.available}, ready={self.mj.ready})."
            )

    def ec(self) -> tuple[float, float]:
        res = self.vessel.resources
        return res.amount("ElectricCharge"), res.max("ElectricCharge")

    def has_comms(self) -> bool:
        comms = self.vessel.comms
        return bool(comms.can_communicate and comms.signal_strength > 0.0)

    def wait_for_comms(self, poll: float = 1.0, min_signal: float = 0.01) -> None:
        """Pause (without forcing warp) until CommNet has a live control link or local crewed control.

        Essential when playing with Extra Ground Stations disabled.
        """
        v = self.vessel
        if v.crew_count > 0 and v.control.state == self.sc.ControlState.full:
            return
        if v.comms.can_communicate and v.comms.signal_strength >= min_signal:
            return
        log.warning("No CommNet signal — waiting for KSC or relay line of sight.")
        while True:
            v = self.vessel
            if v.crew_count > 0 and v.control.state == self.sc.ControlState.full:
                return
            if v.comms.can_communicate and v.comms.signal_strength >= min_signal:
                log.info("CommNet signal acquired (%.0f%%).", v.comms.signal_strength * 100.0)
                return
            time.sleep(poll)

    def status_line(self, extra: str = "") -> str:
        v = self.vessel
        o = v.orbit
        f = v.flight()
        ec, ec_max = self.ec()
        sig = v.comms.signal_strength * 100.0 if v.comms.can_communicate else 0.0
        line = (
            f"Alt {format_alt(f.mean_altitude):>8s} | "
            f"Ap {format_alt(o.apoapsis_altitude):>8s} | "
            f"Pe {format_alt(o.periapsis_altitude):>9s} | "
            f"Inc {math.degrees(o.inclination):5.1f}° | "
            f"EC {ec:4.0f}/{ec_max:.0f} | Sig {sig:3.0f}%"
        )
        return f"{line} | {extra}" if extra else line

    def diagnostic_line(self, label: str = "") -> str:
        """Rich one-line diagnostic snapshot for DEBUG logs at step boundaries and failures."""
        v = self.vessel
        try:
            o = v.orbit
            body = o.body.name
            ctrl = v.control
            engines = list(v.parts.engines)
            active_eng = sum(1 for e in engines if e.active)
            fueled_eng = sum(1 for e in engines if e.active and e.has_fuel)
            res = v.resources
            mp = res.amount("MonoPropellant")
            mp_max = res.max("MonoPropellant")
            mp_str = f"MP {mp:.0f}/{mp_max:.0f}" if mp_max > 0 else "MP -"
            warp = self.sc.rails_warp_factor or self.sc.physics_warp_factor
            sas = ctrl.sas_mode.name if ctrl.sas else "off"
            try:
                sa = self.mj.smart_ass.autopilot_mode.name
            except Exception:
                sa = "?"
            dv_val = stage_dv_ms(self, total=False, vessel=v, current_stage=ctrl.current_stage)
            dv_str = f"{dv_val:.0f}" if dv_val > 0.0 else "0"
            head = f"[{label}] " if label else ""
            return (
                f"{head}{v.name}@{body} ({v.situation.name}) | Stg {ctrl.current_stage} dV {dv_str}m/s | "
                f"Thr {ctrl.throttle * 100:.0f}% ({v.thrust / 1000:.1f}kN) Eng {fueled_eng}/{active_eng} | "
                f"SAS={sas} SA={sa} Warp={warp} | {mp_str} | {self.status_line()}"
            )
        except Exception as exc:
            return f"[{label}] diagnostic snapshot unavailable: {exc}"

    @staticmethod
    def confirm(prompt: str, auto_yes: bool = False) -> bool:
        if auto_yes:
            return True
        try:
            input(f"\n{prompt} (Press ENTER to proceed, Ctrl+C to abort)... ")
            return True
        except KeyboardInterrupt:
            log.abort("Aborted by operator.")
            return False
