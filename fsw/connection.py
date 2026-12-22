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


def stage_dv_ms(
    ctx: FlightContext,
    total: bool = False,
    *,
    vessel=None,
    current_stage: int | None = None,
) -> float:
    """Return vacuum delta-v (m/s) for the active stage (or all stages if total=True) via KER."""
    try:
        conn = getattr(ctx, "conn", None)
        ker = getattr(conn, "kerbal_engineer_redux", None) if conn is not None else None
        if ker is None or not ker.available:
            return 0.0
        v = vessel if vessel is not None else ctx.vessel
        stages = list(ker.stages(v))
        if not stages:
            return 0.0
        if total:
            totals = [float(s.total_delta_v) for s in stages if math.isfinite(float(s.total_delta_v))]
            return max(0.0, max(totals)) if totals else 0.0
        cur = int(v.control.current_stage) if current_stage is None else int(current_stage)
        for s in stages:
            if int(s.number) == cur:
                dv = float(s.delta_v)
                if math.isfinite(dv) and dv > 0.0:
                    return dv
                break
        ordered = sorted(stages, key=lambda s: int(s.number), reverse=True)
        active_stages: set[int] = set()
        try:
            for eng in getattr(getattr(v, "parts", None), "engines", ()) or ():
                if getattr(eng, "active", False) is True:
                    part = getattr(eng, "part", None)
                    st_num = getattr(part, "stage", None)
                    if isinstance(st_num, int) and not isinstance(st_num, bool):
                        active_stages.add(st_num)
        except Exception:
            pass
        if active_stages:
            for s in ordered:
                if int(s.number) in active_stages:
                    dv = float(s.delta_v)
                    if math.isfinite(dv) and dv > 0.0:
                        return dv
        for s in ordered:
            dv = float(s.delta_v)
            if math.isfinite(dv) and dv > 0.0:
                return dv
        return 0.0
    except Exception as exc:
        log.debug("KER delta-v query failed: %s", exc)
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
