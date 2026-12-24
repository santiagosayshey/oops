"""Thin MechJeb Aircraft Autopilot & Approach/Autoland wrappers with instant T/SAS pilot takeover."""

from __future__ import annotations

from dataclasses import dataclass
import math
import time
from typing import Callable

from .connection import FlightContext
from .geo import (
    great_circle_destination as _great_circle_destination,
    great_circle_nav as _great_circle_nav,
    wrap_deg,
)
from .log import beep, get_logger, play_jingle
from .maneuver import set_smart_ass
from .outcomes import BurnedOut, Failed, Ok, Outcome, Tipped
from .recorder import clear_guidance_status, publish_guidance_status, record_event, record_sample
from . import warp

log = get_logger("aircraft")

_TERRAIN_LOOKAHEAD_KM: tuple[float, ...] = (0.0, 3.0, 6.0, 10.0, 15.0, 20.0, 25.0, 30.0)
_APPROACH_GLIDE_DEG: float = 11.0
_DEFAULT_MIN_AGL_M: float = 600.0


@dataclass(frozen=True)
class AircraftPidConfig:
    """MechJeb AircraftAutopilot PID gains (all Ki values clamped >= 1e-4 to avoid NaN)."""

    pit_kp: float
    pit_ki: float
    pit_kd: float
    rol_kp: float
    rol_ki: float
    rol_kd: float
    yaw_kp: float
    yaw_ki: float
    yaw_kd: float
    acc_kp: float
    acc_ki: float
    acc_kd: float


def apply_aircraft_pid(ctx: FlightContext, pid: AircraftPidConfig | None) -> None:
    """Apply `AircraftPidConfig` gains to MechJeb AircraftAutopilot (clamping every Ki >= 1e-4)."""
    if pid is None:
        return
    ap = ctx.mj.aircraft_autopilot
    ap.pit_kp = float(pid.pit_kp)
    ap.pit_ki = max(1e-4, float(pid.pit_ki))
    ap.pit_kd = float(pid.pit_kd)
    ap.rol_kp = float(pid.rol_kp)
    ap.rol_ki = max(1e-4, float(pid.rol_ki))
    ap.rol_kd = float(pid.rol_kd)
    ap.yaw_kp = float(pid.yaw_kp)
    ap.yaw_ki = max(1e-4, float(pid.yaw_ki))
    ap.yaw_kd = float(pid.yaw_kd)
    ap.acc_kp = float(pid.acc_kp)
    ap.acc_ki = max(1e-4, float(pid.acc_ki))
    ap.acc_kd = float(pid.acc_kd)
    log.debug(
        "Applied AircraftAutopilot PIDs: pit=(%.2f,%.4f,%.2f) rol=(%.2f,%.4f,%.2f) yaw=(%.2f,%.4f,%.2f) acc=(%.2f,%.4f,%.2f)",
        ap.pit_kp,
        ap.pit_ki,
        ap.pit_kd,
        ap.rol_kp,
        ap.rol_ki,
        ap.rol_kd,
        ap.yaw_kp,
        ap.yaw_ki,
        ap.yaw_kd,
        ap.acc_kp,
        ap.acc_ki,
        ap.acc_kd,
    )


@dataclass(frozen=True)
class AuthoritySchedule:
    """Dynamic-pressure (`q`) control-surface authority schedule parameters (percent 0..150)."""

    pitch_q_ref_kpa: float = 5.0
    pitch_min_pct: float = 12.0
    pitch_max_pct: float = 100.0
    roll_q_ref_kpa: float = 4.0
    roll_min_pct: float = 10.0
    roll_max_pct: float = 80.0
    yaw_q_ref_kpa: float = 6.0
    yaw_min_pct: float = 15.0
    yaw_max_pct: float = 100.0
    min_update_s: float = 0.5
    deadband_pct: float = 1.0

    @staticmethod
    def axis_pct(q_kpa: float, q_ref_kpa: float, min_pct: float, max_pct: float) -> float:
        """Compute clamped authority percentage `max_pct * (q_ref / max(q, 0.5))`."""
        raw = float(max_pct) * (float(q_ref_kpa) / max(float(q_kpa), 0.5))
        return max(float(min_pct), min(float(max_pct), raw))

    def target_pct(self, q_kpa: float, *, pitch: bool, roll: bool, yaw: bool) -> float | None:
        """Return target authority percentage for a control surface's enabled axes (min across mixed axes)."""
        targets: list[float] = []
        if pitch:
            targets.append(self.axis_pct(q_kpa, self.pitch_q_ref_kpa, self.pitch_min_pct, self.pitch_max_pct))
        if roll:
            targets.append(self.axis_pct(q_kpa, self.roll_q_ref_kpa, self.roll_min_pct, self.roll_max_pct))
        if yaw:
            targets.append(self.axis_pct(q_kpa, self.yaw_q_ref_kpa, self.yaw_min_pct, self.yaw_max_pct))
        return min(targets) if targets else None


class DynamicAuthorityScheduler:
    """Rate-limited (~2 Hz, >= 1% deadband) dynamic-pressure control-surface authority scheduler."""

    def __init__(self, schedule: AuthoritySchedule | None) -> None:
        self.schedule = schedule
        self._last_update_t: float = -1e9
        self._cached_part_count: int = -1
        self._surfaces: list[tuple[object, object, bool, bool, bool]] = []
        self._initial_auth: dict[object, float] = {}
        self._last_sent: dict[object, float] = {}

    def _refresh_surfaces(self, vessel) -> None:
        try:
            cur_count = len(vessel.parts.all)
        except Exception:
            cur_count = -1
        if self._surfaces and cur_count == self._cached_part_count:
            return
        surfaces: list[tuple[object, object, bool, bool, bool]] = []
        try:
            all_cs = list(vessel.parts.control_surfaces)
        except Exception:
            return
        for cs in all_cs:
            try:
                part_name = str(cs.part.name or "")
                if part_name == "airbrake1":
                    continue
                p_en = bool(cs.pitch_enabled)
                r_en = bool(cs.roll_enabled)
                y_en = bool(cs.yaw_enabled)
                if not (p_en or r_en or y_en):
                    continue
                key = getattr(cs, "_object_id", None)
                if key is None:
                    key = id(cs)
                if key not in self._initial_auth:
                    self._initial_auth[key] = float(cs.authority_limiter)
                surfaces.append((key, cs, p_en, r_en, y_en))
            except Exception:
                continue
        self._surfaces = surfaces
        self._cached_part_count = cur_count

    def tick(
        self,
        vessel,
        flight=None,
        *,
        min_q_kpa: float = 0.0,
        now: float | None = None,
    ) -> int:
        """Rate-limited tick: returns 0 before reading kRPC telemetry if disabled or within update interval."""
        if self.schedule is None:
            return 0
        t = time.monotonic() if now is None else float(now)
        if (t - self._last_update_t) < self.schedule.min_update_s:
            return 0
        try:
            fl = vessel.flight() if flight is None else flight
            q_kpa = float(fl.dynamic_pressure) / 1000.0
        except Exception:
            return 0
        if q_kpa <= min_q_kpa:
            return 0
        return self.update(vessel, q_kpa=q_kpa, now=t)

    def update(
        self,
        vessel,
        *,
        q_kpa: float | None = None,
        now: float | None = None,
        force: bool = False,
    ) -> int:
        """Adjust control-surface authority limiters for current dynamic pressure `q_kpa` (Pa / 1000)."""
        if self.schedule is None:
            return 0
        t = time.monotonic() if now is None else float(now)
        if not force and (t - self._last_update_t) < self.schedule.min_update_s:
            return 0

        if q_kpa is None:
            try:
                q_kpa = float(vessel.flight().dynamic_pressure) / 1000.0
            except Exception:
                return 0

        self._refresh_surfaces(vessel)
        updated = 0
        for key, cs, p_en, r_en, y_en in self._surfaces:
            target = self.schedule.target_pct(q_kpa, pitch=p_en, roll=r_en, yaw=y_en)
            if target is None:
                continue
            target_r = round(target, 1)
            prev = self._last_sent.get(key)
            if force or prev is None or abs(target_r - prev) >= self.schedule.deadband_pct:
                try:
                    cs.authority_limiter = target_r
                    self._last_sent[key] = target_r
                    updated += 1
                except Exception:
                    continue
        self._last_update_t = t
        if updated > 0:
            p_pct = self.schedule.target_pct(q_kpa, pitch=True, roll=False, yaw=False)
            r_pct = self.schedule.target_pct(q_kpa, pitch=False, roll=True, yaw=False)
            y_pct = self.schedule.target_pct(q_kpa, pitch=False, roll=False, yaw=True)
            log.debug(
                "Authority schedule (q=%.2f kPa): updated %d surface(s) -> pitch=%.0f%% roll=%.0f%% yaw=%.0f%%.",
                q_kpa,
                updated,
                p_pct or 0.0,
                r_pct or 0.0,
                y_pct or 0.0,
            )
        return updated

    def restore(self, vessel, *, only_if_landed: bool = True) -> int:
        """Restore captured initial authority limiters (by default only when landed/stopped on surface)."""
        if self.schedule is None or not self._surfaces:
            return 0
        if only_if_landed:
            try:
                if vessel.situation.name not in ("landed", "pre_launch", "splashed"):
                    return 0
            except Exception:
                return 0
        restored = 0
        for key, cs, p_en, r_en, y_en in self._surfaces:
            init_val = self._initial_auth.get(key, 100.0)
            low_speed = self.schedule.target_pct(0.5, pitch=p_en, roll=r_en, yaw=y_en)
            target_val = max(init_val, low_speed) if low_speed is not None else init_val
            try:
                cs.authority_limiter = target_val
                self._last_sent[key] = target_val
                restored += 1
            except Exception:
                continue
        if restored > 0:
            log.debug("Authority schedule restored %d surface(s) to low-speed limits.", restored)
        return restored


@dataclass(frozen=True)
class RunwayGate:
    """Initial Approach Fix (IAF) standoff box aligned with a runway centerline."""

    name: str
    lat_deg: float
    lon_deg: float
    alt_m: float
    speed_ms: float
    heading_deg: float
    runway_query: str
    prefer_end: str


RUNWAY_GATES: dict[str, RunwayGate] = {
    "island_09": RunwayGate(
        name="island_09",
        lat_deg=-1.5180,
        lon_deg=-73.6000,
        alt_m=1150.0,
        speed_ms=110.0,
        heading_deg=90.0,
        runway_query="island",
        prefer_end="09",
    ),
    # Note: stock MechJeb2 LandingSites.cfg has a known duplicate-coordinates bug on Island Runway 27
    # (start/end coordinates point to 09); prefer "island_09" unless LandingSites.cfg is patched.
    "island_27": RunwayGate(
        name="island_27",
        lat_deg=-1.5180,
        lon_deg=-70.9480,
        alt_m=800.0,
        speed_ms=110.0,
        heading_deg=270.0,
        runway_query="island",
        prefer_end="27",
    ),
    "ksc_27": RunwayGate(
        name="ksc_27",
        lat_deg=-0.0486,
        lon_deg=-73.3440,
        alt_m=900.0,
        speed_ms=110.0,
        heading_deg=270.0,
        runway_query="ksc",
        prefer_end="27",
    ),
    "ksc_09": RunwayGate(
        name="ksc_09",
        lat_deg=-0.0486,
        lon_deg=-76.0000,
        alt_m=1050.0,
        speed_ms=110.0,
        heading_deg=90.0,
        runway_query="ksc",
        prefer_end="09",
    ),
    # Desert Runway threshold elevation ~822 m MSL; 1500 m MSL gives ~678 m AGL (~12 km IAF standoff).
    "desert_18": RunwayGate(
        name="desert_18",
        lat_deg=-5.3024,
        lon_deg=-144.0382,
        alt_m=1500.0,
        speed_ms=110.0,
        heading_deg=180.0,
        runway_query="desert",
        prefer_end="18",
    ),
    "desert_36": RunwayGate(
        name="desert_36",
        lat_deg=-7.7452,
        lon_deg=-144.0406,
        alt_m=1500.0,
        speed_ms=110.0,
        heading_deg=360.0,
        runway_query="desert",
        prefer_end="36",
    ),
}


def _heading_error_deg(current_deg: float, target_deg: float) -> float:
    """Return signed shortest heading error `(target - current)` in `[-180, 180)`."""
    return wrap_deg(target_deg - current_deg)


def _format_eta(seconds: float) -> str:
    """Format an ETA duration in seconds as `Xm YYs` or `Xs`."""
    sec = max(0, int(round(seconds)))
    mins, rem = divmod(sec, 60)
    if mins > 0:
        return f"{mins}m {rem:02d}s"
    return f"{rem}s"


def _format_gate_label(gate_name: str) -> str:
    """Format a `RUNWAY_GATES` key like `ksc_27` into a crisp HUD label like `KSC 27`."""
    parts = gate_name.replace("-", "_").split("_")
    return " ".join("KSC" if p.lower() == "ksc" else p.capitalize() for p in parts if p)


def _short_runway_label(runway_name: str) -> str:
    """Compact a MechJeb runway name like `KSC Runway 27` to `KSC 27`."""
    return runway_name.replace(" Runway ", " ").strip()


def _set_airbrakes(vessel, deployed: bool) -> int:
    """Deploy or retract `airbrake1` control surfaces without touching wheel brakes."""
    changed = 0
    try:
        surfaces = list(vessel.parts.control_surfaces)
    except Exception:
        return 0
    target = bool(deployed)
    for cs in surfaces:
        try:
            part = getattr(cs, "part", None)
            if str(getattr(part, "name", "") or "") != "airbrake1":
                continue
            if bool(cs.deployed) != target:
                cs.deployed = target
                changed += 1
        except Exception:
            continue
    return changed


def _apply_rear_brakes(vessel, rear_brake_pct: float) -> int:
    """Set 0% brakes on nose gear (+Y forward of CoM) and `rear_brake_pct` on rear main wheels."""
    try:
        ref = vessel.reference_frame
        wheels = list(getattr(vessel.parts, "wheels", ()) or ())
    except Exception:
        return 0
    updated = 0
    for wh in wheels:
        try:
            if not getattr(wh, "has_brakes", False):
                continue
            fwd_m = float(wh.part.position(ref)[1])
            target = 0.0 if fwd_m > 0.0 else float(rear_brake_pct)
            if abs(float(wh.brakes) - target) > 0.5:
                wh.brakes = target
                updated += 1
        except Exception:
            continue
    return updated


class AeroWarpGovernor:
    """Risk-tiered physics-warp governor (1x-4x) with lookahead drops, stability gates, and oscillation ratchet."""

    def __init__(
        self,
        max_warp: int = 4,
        *,
        step_up_s: float = 3.0,
        cooldown_s: float = 4.0,
        lookahead_s: float = 20.0,
        max_roll_deg: float = 6.0,
        max_hdg_err_deg: float = 6.0,
        max_pitch_deg: float = 15.0,
        max_alt_err_m: float = 120.0,
        max_vs_ms: float = 15.0,
        min_agl_m: float = 1000.0,
        high_agl_m: float = 1500.0,
        max_turn_roll_deg: float = 25.0,
        max_climb_pitch_deg: float = 18.0,
        max_climb_vs_ms: float = 16.0,
        tiered: bool = True,
        max_pitch_rate_dps: float = 5.0,
        max_roll_rate_dps: float = 8.0,
        auto_ramp: bool = True,
        label: str = "aero",
    ) -> None:
        self.requested_max_warp = max(1, min(4, int(max_warp)))
        self.effective_max_warp = self.requested_max_warp
        self.allowed_warp = self.effective_max_warp
        self.step_up_s = float(step_up_s)
        self.cooldown_s = float(cooldown_s)
        self.lookahead_s = float(lookahead_s)
        self.max_roll_deg = float(max_roll_deg)
        self.max_hdg_err_deg = float(max_hdg_err_deg)
        self.max_pitch_deg = float(max_pitch_deg)
        self.max_alt_err_m = float(max_alt_err_m)
        self.max_vs_ms = float(max_vs_ms)
        self.min_agl_m = float(min_agl_m)
        self.high_agl_m = float(high_agl_m)
        self.max_turn_roll_deg = float(max_turn_roll_deg)
        self.max_climb_pitch_deg = float(max_climb_pitch_deg)
        self.max_climb_vs_ms = float(max_climb_vs_ms)
        self.tiered = bool(tiered)
        self.max_pitch_rate_dps = float(max_pitch_rate_dps)
        self.max_roll_rate_dps = float(max_roll_rate_dps)
        self.auto_ramp = bool(auto_ramp)
        self.label = label

        self.current_warp: int = 1
        self.warp_ok: bool = False
        self.warp_reason: str = ""
        self._calm_since: float | None = None
        self._cooldown_until: float = 0.0
        self._prev_t: float | None = None
        self._prev_pitch: float | None = None
        self._prev_roll: float | None = None
        self._osc_hits: int = 0

    @property
    def max_warp(self) -> int:
        """Currently permitted maximum physics-warp multiplier (1..4)."""
        return self.allowed_warp

    def _sync_warp(self, ctx: FlightContext) -> int:
        try:
            self.current_warp = max(1, min(4, int(ctx.sc.physics_warp_factor) + 1))
        except Exception:
            pass
        return self.current_warp

    def _reset_rate_tracker(self) -> None:
        self._prev_t = None
        self._prev_pitch = None
        self._prev_roll = None
        self._osc_hits = 0

    def _apply_warp(self, ctx: FlightContext, factor: int) -> None:
        factor = max(1, min(4, int(factor)))
        if factor <= 1:
            warp.stop(ctx)
            self.current_warp = 1
        else:
            warp.hold(ctx, physics=factor - 1)
            self.current_warp = factor

    def _snap_down(self, ctx: FlightContext, now: float, reason: str, *, always_cooldown: bool = False) -> None:
        was_warping = self.current_warp > 1
        if was_warping:
            log.info("AeroWarp [%s]: %dx -> 1x (%s).", self.label, self.current_warp, reason)
            self._apply_warp(ctx, 1)
        self._calm_since = None
        self._reset_rate_tracker()
        if was_warping or always_cooldown:
            self._cooldown_until = max(self._cooldown_until, now + self.cooldown_s)

    def force_drop(self, ctx: FlightContext, reason: str = "forced", now: float | None = None) -> None:
        """Unconditionally stop physics warp and apply settle cooldown."""
        t = time.monotonic() if now is None else float(now)
        self._sync_warp(ctx)
        if self.current_warp > 1:
            log.info("AeroWarp [%s]: %dx -> 1x (%s).", self.label, self.current_warp, reason)
        self._apply_warp(ctx, 1)
        self.allowed_warp = 1
        self.warp_ok = False
        self.warp_reason = reason
        self._calm_since = None
        self._cooldown_until = max(self._cooldown_until, t + self.cooldown_s)
        self._reset_rate_tracker()

    def update(
        self,
        ctx: FlightContext,
        *,
        roll_deg: float,
        pitch_deg: float,
        vs_ms: float,
        agl_m: float,
        hdg_err_deg: float | None = None,
        alt_err_m: float | None = None,
        eta_s: float | None = None,
        allow_warp: bool = True,
        max_warp_cap: int | None = None,
        phase_lock_reason: str | None = None,
        now: float | None = None,
    ) -> int:
        """Evaluate risk-tiered stability/lookahead/rates and return active warp multiplier (1..4)."""
        t = time.monotonic() if now is None else float(now)
        self._sync_warp(ctx)

        rate_sampled = False
        pitch_rate = 0.0
        roll_rate = 0.0
        if self._prev_t is None:
            self._prev_t = t
            self._prev_pitch = pitch_deg
            self._prev_roll = roll_deg
        else:
            dt = t - self._prev_t
            if dt >= 0.1:
                assert self._prev_pitch is not None and self._prev_roll is not None
                # Measure angular rate in sim-time (deg / sim-sec) so high warp does not inflate normal trim rates.
                sim_dt = dt * max(1, self.current_warp)
                pitch_rate = abs(pitch_deg - self._prev_pitch) / sim_dt
                droll = ((roll_deg - self._prev_roll + 180.0) % 360.0) - 180.0
                roll_rate = abs(droll) / sim_dt
                self._prev_t = t
                self._prev_pitch = pitch_deg
                self._prev_roll = roll_deg
                rate_sampled = True

        if not getattr(ctx, "autowarp", True) or self.effective_max_warp <= 1:
            if self.current_warp > 1:
                self._apply_warp(ctx, 1)
            self._calm_since = None
            self._osc_hits = 0
            self.allowed_warp = 1
            self.warp_ok = False
            self.warp_reason = (
                "Warp disabled"
                if not getattr(ctx, "autowarp", True)
                else (phase_lock_reason or "1x limit")
            )
            return 1

        # Preemptive / phase-lock drops run first so intentional transitions never falsely ratchet max_warp.
        if not allow_warp:
            reason_txt = phase_lock_reason or "Phase lock"
            self._snap_down(ctx, t, reason_txt)
            self.allowed_warp = 1
            self.warp_ok = False
            self.warp_reason = reason_txt
            return 1
        if eta_s is not None and eta_s <= self.lookahead_s:
            self._snap_down(ctx, t, f"lookahead ETA {eta_s:.0f}s <= {self.lookahead_s:.0f}s")
            self.allowed_warp = 1
            self.warp_ok = False
            self.warp_reason = "Approaching waypoint"
            return 1

        step_max = (
            self.effective_max_warp
            if max_warp_cap is None
            else min(self.effective_max_warp, max(1, int(max_warp_cap)))
        )
        if step_max <= 1:
            reason_txt = phase_lock_reason or "1x limit"
            self._snap_down(ctx, t, reason_txt)
            self.allowed_warp = 1
            self.warp_ok = False
            self.warp_reason = reason_txt
            return 1

        turn_roll_limit = max(self.max_roll_deg, self.max_turn_roll_deg)

        if not self.auto_ramp:
            if self.current_warp > 1 and rate_sampled and (
                pitch_rate > self.max_pitch_rate_dps or roll_rate > self.max_roll_rate_dps
            ):
                self._snap_down(
                    ctx,
                    t,
                    f"oscillation |dp/dt|={pitch_rate:.1f} |dr/dt|={roll_rate:.1f} deg/s",
                    always_cooldown=True,
                )
                self.allowed_warp = 1
                self.warp_ok = False
                self.warp_reason = "Oscillation"
                return 1
            drop_reason: str | None = None
            ui_reason = ""
            if agl_m < self.min_agl_m:
                drop_reason = f"height {agl_m:.0f}m < {self.min_agl_m:.0f}m"
                ui_reason = f"Low height (<{self.min_agl_m:.0f} m)"
            elif abs(roll_deg) > turn_roll_limit:
                drop_reason = f"|roll| {abs(roll_deg):.1f} > {turn_roll_limit:.1f} deg"
                ui_reason = "Banking"
            elif abs(pitch_deg) > self.max_pitch_deg:
                drop_reason = f"|pitch| {abs(pitch_deg):.1f} > {self.max_pitch_deg:.1f} deg"
                ui_reason = "Pitching"
            elif abs(vs_ms) > self.max_vs_ms:
                drop_reason = f"|vs| {abs(vs_ms):.1f} > {self.max_vs_ms:.1f} m/s"
                ui_reason = "High vertical speed"
            elif agl_m < 300.0 and abs(roll_deg) > self.max_roll_deg:
                drop_reason = f"low-alt |roll| {abs(roll_deg):.1f} > {self.max_roll_deg:.1f} deg"
                ui_reason = "Banking"
            elif agl_m < 300.0 and hdg_err_deg is not None and abs(hdg_err_deg) > self.max_hdg_err_deg:
                drop_reason = f"low-alt |hdg_err| {abs(hdg_err_deg):.1f} > {self.max_hdg_err_deg:.1f} deg"
                ui_reason = "Turning"
            if drop_reason is not None:
                self._snap_down(ctx, t, drop_reason)
                self.allowed_warp = 1
                self.warp_ok = False
                self.warp_reason = ui_reason
                return 1

            in_steady_turn = (
                abs(roll_deg) > self.max_roll_deg
                or (hdg_err_deg is not None and abs(hdg_err_deg) > self.max_hdg_err_deg)
            )
            if in_steady_turn:
                allowed_cap = min(step_max, 2)
                cap_reason = f"steady turn (|roll|={abs(roll_deg):.1f} deg)"
                ui_clear = f"Steady turn (up to {allowed_cap}x)"
            else:
                allowed_cap = step_max
                capped = max_warp_cap is not None and step_max < self.effective_max_warp
                cap_reason = (phase_lock_reason or f"max {allowed_cap}x cap") if capped else f"max {allowed_cap}x cap"
                ui_clear = (
                    f"{phase_lock_reason} (up to {allowed_cap}x)"
                    if (capped and phase_lock_reason)
                    else f"Clear (up to {allowed_cap}x)"
                )

            if self.current_warp > allowed_cap:
                log.info(
                    "AeroWarp [%s]: %dx -> %dx (%s).",
                    self.label,
                    self.current_warp,
                    allowed_cap,
                    cap_reason,
                )
                self._apply_warp(ctx, allowed_cap)
                self._reset_rate_tracker()
            self.allowed_warp = allowed_cap
            self.warp_ok = True
            self.warp_reason = ui_clear
            return self.current_warp

        if self.current_warp > 1 and rate_sampled:
            if pitch_rate > self.max_pitch_rate_dps or roll_rate > self.max_roll_rate_dps:
                self._osc_hits += 1
                if self._osc_hits >= 2:
                    old_max = self.effective_max_warp
                    self.effective_max_warp = max(1, self.effective_max_warp - 1)
                    self._snap_down(
                        ctx,
                        t,
                        f"oscillation |dp/dt|={pitch_rate:.1f} |dr/dt|={roll_rate:.1f} deg/s",
                        always_cooldown=True,
                    )
                    record_event(
                        ctx,
                        self.label,
                        f"Warp Ratchet ({old_max}x->{self.effective_max_warp}x)",
                        kind="aircraft",
                        category="behavior",
                    )
                    log.info(
                        "AeroWarp [%s]: oscillation self-ratchet max %dx -> %dx (|dp/dt|=%.1f, |dr/dt|=%.1f deg/s).",
                        self.label,
                        old_max,
                        self.effective_max_warp,
                        pitch_rate,
                        roll_rate,
                    )
                    self.allowed_warp = 1
                    self.warp_ok = False
                    self.warp_reason = "Oscillation"
                    return 1
            else:
                self._osc_hits = 0

        tier_cap = step_max
        tier_reason = ""
        if self.tiered:
            if agl_m < self.min_agl_m:
                self._snap_down(ctx, t, f"height {agl_m:.0f}m < {self.min_agl_m:.0f}m")
                self.allowed_warp = 1
                self.warp_ok = False
                self.warp_reason = f"Low height (<{self.min_agl_m:.0f} m)"
                return 1
            if abs(roll_deg) > turn_roll_limit:
                self._snap_down(ctx, t, f"|roll| {abs(roll_deg):.1f} > {turn_roll_limit:.1f} deg")
                self.allowed_warp = 1
                self.warp_ok = False
                self.warp_reason = "Banking"
                return 1
            if abs(pitch_deg) > self.max_climb_pitch_deg:
                self._snap_down(ctx, t, f"|pitch| {abs(pitch_deg):.1f} > {self.max_climb_pitch_deg:.1f} deg")
                self.allowed_warp = 1
                self.warp_ok = False
                self.warp_reason = "Pitching"
                return 1
            if abs(vs_ms) > self.max_climb_vs_ms:
                self._snap_down(ctx, t, f"|vs| {abs(vs_ms):.1f} > {self.max_climb_vs_ms:.1f} m/s")
                self.allowed_warp = 1
                self.warp_ok = False
                self.warp_reason = "High vertical speed"
                return 1

            straight_level = (
                abs(roll_deg) <= self.max_roll_deg
                and (hdg_err_deg is None or abs(hdg_err_deg) <= self.max_hdg_err_deg)
                and abs(pitch_deg) <= self.max_pitch_deg
                and (alt_err_m is None or abs(alt_err_m) <= self.max_alt_err_m)
                and abs(vs_ms) <= self.max_vs_ms
            )
            if agl_m >= self.high_agl_m:
                if straight_level:
                    tier_cap = step_max
                elif abs(roll_deg) <= 8.0:
                    tier_cap = min(step_max, 3)
                    tier_reason = f"high-alt climb/descent (|alt_err|={abs(alt_err_m or 0.0):.0f}m, VS={vs_ms:+.1f}m/s)"
                else:
                    tier_cap = min(step_max, 2)
                    tier_reason = f"high-alt gentle turn (|roll|={abs(roll_deg):.1f} deg)"
            else:
                if straight_level:
                    tier_cap = min(step_max, 2)
                    tier_reason = f"mid-alt cruise (height {agl_m:.0f}m < {self.high_agl_m:.0f}m)"
                elif agl_m >= 300.0 and abs(pitch_deg) <= self.max_pitch_deg and abs(vs_ms) <= self.max_vs_ms:
                    tier_cap = min(step_max, 2)
                    tier_reason = f"mid-alt steady turn (|roll|={abs(roll_deg):.1f} deg)"
                else:
                    self._snap_down(ctx, t, f"mid-alt maneuver (height {agl_m:.0f}m < {self.high_agl_m:.0f}m)")
                    self.allowed_warp = 1
                    self.warp_ok = False
                    self.warp_reason = "Maneuvering low"
                    return 1
        else:
            drop_reason: str | None = None
            ui_reason = ""
            if agl_m < self.min_agl_m:
                drop_reason = f"height {agl_m:.0f}m < {self.min_agl_m:.0f}m"
                ui_reason = f"Low height (<{self.min_agl_m:.0f} m)"
            elif abs(roll_deg) > turn_roll_limit:
                drop_reason = f"|roll| {abs(roll_deg):.1f} > {turn_roll_limit:.1f} deg"
                ui_reason = "Banking"
            elif abs(pitch_deg) > self.max_pitch_deg:
                drop_reason = f"|pitch| {abs(pitch_deg):.1f} > {self.max_pitch_deg:.1f} deg"
                ui_reason = "Pitching"
            elif alt_err_m is not None and abs(alt_err_m) > self.max_alt_err_m:
                drop_reason = f"|alt_err| {abs(alt_err_m):.0f} > {self.max_alt_err_m:.0f} m"
                ui_reason = "Altitude capture"
            elif abs(vs_ms) > self.max_vs_ms:
                drop_reason = f"|vs| {abs(vs_ms):.1f} > {self.max_vs_ms:.1f} m/s"
                ui_reason = "High vertical speed"
            elif agl_m < 300.0 and abs(roll_deg) > self.max_roll_deg:
                drop_reason = f"low-alt |roll| {abs(roll_deg):.1f} > {self.max_roll_deg:.1f} deg"
                ui_reason = "Banking"
            elif agl_m < 300.0 and hdg_err_deg is not None and abs(hdg_err_deg) > self.max_hdg_err_deg:
                drop_reason = f"low-alt |hdg_err| {abs(hdg_err_deg):.1f} > {self.max_hdg_err_deg:.1f} deg"
                ui_reason = "Turning"

            if drop_reason is not None:
                self._snap_down(ctx, t, drop_reason)
                self.allowed_warp = 1
                self.warp_ok = False
                self.warp_reason = ui_reason
                return 1

            if abs(roll_deg) > self.max_roll_deg or (
                hdg_err_deg is not None and abs(hdg_err_deg) > self.max_hdg_err_deg
            ):
                tier_cap = min(step_max, 2)
                tier_reason = f"steady turn (|roll|={abs(roll_deg):.1f} deg)"

        capped_by_phase = max_warp_cap is not None and step_max < self.effective_max_warp and tier_cap == step_max
        if capped_by_phase and not tier_reason:
            tier_reason = phase_lock_reason or f"cap {step_max}x"

        self.allowed_warp = tier_cap
        self.warp_ok = True
        if "turn" in tier_reason:
            self.warp_reason = f"Steady turn (up to {tier_cap}x)"
        elif capped_by_phase and phase_lock_reason:
            self.warp_reason = f"{phase_lock_reason} (up to {tier_cap}x)"
        else:
            self.warp_reason = f"Clear (up to {tier_cap}x)"

        if self.current_warp > tier_cap:
            log.info("AeroWarp [%s]: %dx -> %dx (%s).", self.label, self.current_warp, tier_cap, tier_reason or "tier cap")
            self._apply_warp(ctx, tier_cap)
            self._calm_since = None
            self._reset_rate_tracker()
            return self.current_warp

        if t < self._cooldown_until:
            self._calm_since = None
            return self.current_warp

        if self.current_warp < tier_cap:
            if self._calm_since is None:
                self._calm_since = t
            elif (t - self._calm_since) >= self.step_up_s:
                nxt = min(tier_cap, self.current_warp + 1)
                log.info("AeroWarp [%s]: %dx -> %dx (calm %.1fs).", self.label, self.current_warp, nxt, t - self._calm_since)
                self._apply_warp(ctx, nxt)
                self._calm_since = t
                # Reset rate tracker on warp step-up so transition jitter never false-triggers oscillation ratchet.
                self._reset_rate_tracker()
        elif self.current_warp > 1:
            warp.hold(ctx, physics=self.current_warp - 1)

        return self.current_warp


def disarm_aircraft(ctx: FlightContext, *, cut_throttle: bool = False) -> None:
    """Stop physics warp and release MechJeb Aircraft Approach, Aircraft Autopilot, and Smart A.S.S."""
    warp.stop(ctx)
    for action in (
        lambda: ctx.mj.aircraft_approach.abort(),
        lambda: setattr(ctx.mj.aircraft_autopilot, "enabled", False),
        lambda: set_smart_ass(ctx, "off"),
    ):
        try:
            action()
        except Exception:
            pass
    if cut_throttle:
        try:
            ctx.vessel.control.throttle = 0.0
        except Exception:
            pass


def check_pilot_takeover(
    ctx: FlightContext,
    *,
    expect_autopilot: bool = False,
    expect_approach: bool = False,
    wait_fn: Callable[[str], None] | None = None,
) -> bool:
    """Detect in-game manual takeover (T/SAS, Backspace/Abort, or MechJeb UI disable) and release autopilots immediately.

    Stops physics warp immediately and leaves SAS and throttle untouched so manual flight starts cleanly.
    Returns True if a takeover occurred and the operator subsequently pressed ENTER to resume.
    """
    v = ctx.vessel
    ctrl = v.control
    reason: str | None = None

    if ctrl.sas:
        reason = "T/SAS"
    elif ctrl.abort:
        reason = "Backspace/Abort"
    elif expect_autopilot and not ctx.mj.aircraft_autopilot.enabled:
        reason = "Aircraft Autopilot disabled in MechJeb UI"
    elif (
        expect_approach
        and v.situation.name not in ("landed", "splashed")
        and not ctx.mj.aircraft_approach.enabled
    ):
        reason = "Aircraft Approach disabled in MechJeb UI"

    if reason is None:
        return False

    warp.stop(ctx)
    disarm_aircraft(ctx, cut_throttle=False)
    publish_guidance_status("Pilot Takeover", warp_ok=False, warp_reason="Manual flight", max_warp=1)
    record_event(ctx, "takeover", f"Pilot Takeover ({reason})", kind="aircraft", category="behavior")
    log.prompt("Pilot takeover detected (%s) — warp stopped & autopilots released; controls & throttle remain yours.", reason)
    log.debug("%s", ctx.diagnostic_line("TAKEOVER"))

    prompt = (
        f"Pilot takeover detected ({reason}). Set throttle and fly manually; "
        "press ENTER when ready to resume mission (or Ctrl+C to end)..."
    )
    if wait_fn is not None:
        wait_fn(prompt)
    else:
        beep(1, tone="alert")
        log.prompt("PLAYER ACTION REQUIRED: %s", prompt)
        input("Press ENTER when ready to continue... ")
    return True


def _clear_aircraft_thrust_limiters(ctx: FlightContext) -> None:
    """Clear sticky MechJeb thrust limiters (e.g. Limit Q from rocket ascents) for aircraft/SSTO flight."""
    try:
        thrust = ctx.mj.utilities.thrust
    except Exception:
        return
    cleared: list[str] = []
    for attr in (
        "limit_dynamic_pressure",
        "limit_acceleration",
        "limit_to_prevent_overheats",
        "limit_to_prevent_flameout",
        "differential_throttle",
        "limit_throttle",
        "limiter_min_throttle",
    ):
        try:
            if getattr(thrust, attr):
                setattr(thrust, attr, False)
                cleared.append(attr)
        except Exception:
            pass
    if cleared:
        log.info("Cleared sticky MechJeb thrust limiter(s): %s.", ", ".join(cleared))


def _sample_terrain_ahead_m(
    body,
    fl,
    bearing_deg: float,
    dist_m: float,
    radius_m: float,
    *,
    lookahead_km: tuple[float, ...] = _TERRAIN_LOOKAHEAD_KM,
) -> float:
    """Return peak non-negative terrain elevation (m MSL) at and ahead along `bearing_deg` (clamped <= `dist_m`)."""
    terrain_m = max(0.0, float(fl.mean_altitude) - float(fl.surface_altitude))
    lat0 = float(fl.latitude)
    lon0 = float(fl.longitude)
    max_d = max(0.0, float(dist_m))
    sampled_dists: list[float] = []
    for km in lookahead_km:
        d = min(max_d, max(0.0, float(km) * 1000.0))
        if sampled_dists and abs(d - sampled_dists[-1]) < 1.0:
            continue
        sampled_dists.append(d)
    if not sampled_dists:
        sampled_dists = [0.0]

    for d in sampled_dists:
        if d <= 0.0:
            lat_s, lon_s = lat0, lon0
        else:
            lat_s, lon_s = _great_circle_destination(lat0, lon0, bearing_deg, d, radius_m)
        try:
            sh = body.surface_height(lat_s, lon_s)
            if isinstance(sh, (int, float)) and not isinstance(sh, bool) and math.isfinite(sh):
                terrain_m = max(terrain_m, max(0.0, float(sh)))
        except Exception:
            pass
    return terrain_m


def _compute_tod_km(
    alt_now_m: float,
    gate_alt_m: float,
    descent_km: float,
    arrival_km: float,
    *,
    glide_deg: float = _APPROACH_GLIDE_DEG,
) -> float:
    """Compute dynamic top-of-descent distance (km) to hit `gate_alt_m` on a `glide_deg` slope."""
    glide_tan = math.tan(math.radians(float(glide_deg)))
    alt_drop_km = max(0.0, float(alt_now_m) - float(gate_alt_m)) / (1000.0 * glide_tan)
    return max(float(descent_km), alt_drop_km) + float(arrival_km)


def _glide_profile_alt_m(
    gate_alt_m: float,
    dist_m: float,
    arrival_m: float,
    terrain_ahead_m: float,
    min_agl_m: float,
    *,
    glide_deg: float = _APPROACH_GLIDE_DEG,
    lead_m: float = 1500.0,
) -> tuple[float, float]:
    """Return `(raw_glide_alt_m, terrain_safe_alt_m)` for ridge-to-gate descent scheduling."""
    raw_glide_m = float(gate_alt_m) + max(0.0, float(dist_m) - float(arrival_m) - float(lead_m)) * math.tan(
        math.radians(float(glide_deg))
    )
    terrain_floor_m = (max(0.0, float(terrain_ahead_m)) + float(min_agl_m)) if float(min_agl_m) > 0.0 else 0.0
    return raw_glide_m, max(raw_glide_m, terrain_floor_m)


def _required_descent_vs_ms(
    alt_now_m: float,
    gate_alt_m: float,
    dist_m: float,
    ground_speed_ms: float,
    *,
    min_vs_ms: float = 12.0,
    max_vs_ms: float = 40.0,
    scale: float = 1.25,
) -> tuple[float, float]:
    """Return `(req_vs_ms, vert_speed_target_ms)` scaled and clamped for dynamic gate descent."""
    time_to_gate_s = max(10.0, max(0.0, float(dist_m)) / max(50.0, float(ground_speed_ms)))
    req_vs = (float(alt_now_m) - float(gate_alt_m)) / time_to_gate_s
    vs_target = max(float(min_vs_ms), min(float(max_vs_ms), req_vs * float(scale)))
    return req_vs, round(vs_target, 1)


def _release_runway_brakes(vessel) -> int:
    """Release standard wheel brakes and disengage any active ParkingBrake module before takeoff roll."""
    try:
        vessel.control.brakes = False
    except Exception:
        pass
    released = 0
    for part in getattr(getattr(vessel, "parts", None), "all", ()) or ():
        for mod in getattr(part, "modules", ()) or ():
            mname = str(getattr(mod, "name", "") or "").lower()
            if "parkingbrake" not in mname:
                continue
            mod_released = False
            toggle_ev = None
            for ev in getattr(mod, "event_list", ()) or ():
                if not getattr(ev, "active", False):
                    continue
                ev_name = str(getattr(ev, "name", "") or "").lower()
                ev_gui = str(getattr(ev, "gui_name", "") or "").lower()
                if (
                    ev_name == "disengageparkingbrake"
                    or "disengage" in ev_gui
                    or "release" in ev_gui
                    or "disable" in ev_gui
                ):
                    try:
                        ev.trigger()
                        released += 1
                        mod_released = True
                        break
                    except Exception as exc:
                        log.warning("ParkingBrake release failed on %s: %s", getattr(part, "title", "?"), exc)
                elif ev_name == "toggleparkingbrake" or "parking" in ev_gui:
                    toggle_ev = ev
            if mod_released or toggle_ev is None:
                continue
            engaged = False
            for fld in getattr(mod, "field_list", ()) or ():
                fname = str(getattr(fld, "name", "") or "").lower()
                if fname in ("onparkingbrake", "brakeactive", "currentbrakestate", "engaged"):
                    fval = str(getattr(fld, "value", "") or "").strip().lower()
                    if getattr(fld, "bool_value", False) is True or fval in ("true", "1", "on", "engaged"):
                        engaged = True
                        break
            if engaged:
                try:
                    toggle_ev.trigger()
                    released += 1
                except Exception as exc:
                    log.warning("ParkingBrake toggle-release failed on %s: %s", getattr(part, "title", "?"), exc)
    if released:
        log.info("Released ParkingBrake on %d command part(s) before takeoff roll.", released)
    return released


def _clamp_cruise_altitude_m(
    base_alt_m: float,
    terrain_m: float,
    min_agl_m: float,
    prev_cmd_alt_m: float | None = None,
    *,
    max_descent_step_m: float = 150.0,
) -> float:
    """Apply AGL terrain-clearance floor smoothly (climb immediately, step down gently over ridges)."""
    desired = float(base_alt_m)
    if min_agl_m > 0.0:
        desired = max(desired, max(0.0, float(terrain_m)) + float(min_agl_m))
    if prev_cmd_alt_m is not None and desired < prev_cmd_alt_m:
        return max(desired, prev_cmd_alt_m - max_descent_step_m)
    return desired


def _engage_ground_roll(ctx: FlightContext, target_hdg: float, pitch_deg: float = 0.5) -> None:
    """Hold runway heading & pitch with Smart A.S.S. Surface at full throttle (AircraftAutopilot disabled)."""
    ctx.mj.aircraft_autopilot.enabled = False
    sa = ctx.mj.smart_ass
    sa.interface_mode = ctx.mj.SmartASSInterfaceMode.surface
    sa.surface_heading = target_hdg % 360.0
    sa.surface_pitch = max(0.5, float(pitch_deg))
    sa.surface_roll = 0.0
    sa.force_pitch = True
    sa.force_yaw = True
    sa.force_roll = True
    sa.autopilot_mode = ctx.mj.SmartASSAutopilotMode.surface
    sa.update(False)
    ctx.vessel.control.throttle = 1.0
    # Allow one physics tick for kRPC/MechJeb state refresh before takeover polling.
    time.sleep(0.1)


def _configure_autopilot(
    ctx: FlightContext,
    *,
    heading_deg: float,
    speed_ms: float,
    alt_m: float | None,
    vert_speed_ms: float,
    pitch_up_limit: float = 15.0,
    pitch_down_limit: float = 10.0,
    roll_limit: float = 25.0,
    bank_angle: float | None = None,
    pid_config: AircraftPidConfig | None = None,
) -> None:
    apply_aircraft_pid(ctx, pid_config)
    ap = ctx.mj.aircraft_autopilot
    ap.heading_target = heading_deg % 360.0
    ap.heading_hold_enabled = True
    ap.speed_target = speed_ms
    ap.speed_hold_enabled = True
    ap.vert_speed_target = vert_speed_ms
    if alt_m is not None:
        ap.altitude_target = alt_m
        ap.altitude_hold_enabled = True
    else:
        ap.altitude_hold_enabled = False
    # MechJeb2 Drive() gates pitch output on VertSpeedHoldEnabled even under AltitudeHold,
    # and gates roll output on RollHoldEnabled under HeadingHold; kRPC writes raw fields directly.
    ap.vert_speed_hold_enabled = True
    ap.roll_target = 0.0
    ap.roll_hold_enabled = True
    ap.pitch_up_limit = pitch_up_limit
    ap.pitch_down_limit = pitch_down_limit
    ap.roll_limit = roll_limit
    ap.bank_angle = min(roll_limit, 45.0) if bank_angle is None else bank_angle
    ap.enabled = True
    # Allow one physics tick for kRPC Control/MechJeb getters to refresh before takeover polling.
    time.sleep(0.1)


def _activate_all_engines(vessel, *, part_name: str | None = None) -> int:
    count = 0
    for eng in vessel.parts.engines:
        if part_name is not None and getattr(getattr(eng, "part", None), "name", None) != part_name:
            continue
        if not eng.active:
            eng.active = True
            count += 1
    return count


def _is_drag_chute(chute) -> bool:
    """Return True if `chute` is a drag/drogue chute (never an orbital main chute)."""
    part = getattr(chute, "part", None)
    if part is None:
        return False
    part_name = str(getattr(part, "name", "") or "").lower()
    part_title = str(getattr(part, "title", "") or "").lower()
    modules = list(getattr(part, "modules", ()) or ())
    oops_mods = [m for m in modules if getattr(m, "name", "") == "ModuleOOPSParachute"]

    if oops_mods:
        for mod in oops_mods:
            for fld in getattr(mod, "field_list", ()) or ():
                fname = str(getattr(fld, "name", "") or "").lower()
                fgui = str(getattr(fld, "gui_name", "") or "").lower()
                fval = str(getattr(fld, "value", "") or "").strip().lower()
                if fname == "roleid" or fgui == "role":
                    if fval == "drag":
                        return True
                if fname == "groundonly" or fgui == "ground only":
                    if fval == "true" or getattr(fld, "bool_value", False) is True:
                        return True
            cfg = getattr(mod, "config", None)
            if cfg is not None:
                get_val = getattr(cfg, "get_value", None)
                if callable(get_val):
                    try:
                        if str(get_val("roleId") or "").strip().lower() == "drag":
                            return True
                        if str(get_val("groundOnly") or "").strip().lower() == "true":
                            return True
                    except Exception:
                        pass
                elif isinstance(cfg, str) and cfg.strip():
                    for raw_line in cfg.splitlines():
                        key, sep, val = raw_line.partition("=")
                        if not sep:
                            continue
                        kl = key.strip().lower()
                        vl = val.strip().lower()
                        if (kl == "roleid" and vl == "drag") or (kl == "groundonly" and vl == "true"):
                            return True
        for mod in modules:
            if getattr(mod, "name", "") != "ModuleB9PartSwitch":
                continue
            cfg = getattr(mod, "config", None)
            if isinstance(cfg, str) and cfg.strip():
                mod_id = ""
                cur_sub = ""
                for raw_line in cfg.splitlines():
                    key, sep, val = raw_line.partition("=")
                    if not sep:
                        continue
                    kl = key.strip().lower()
                    vl = val.strip().lower()
                    if kl == "moduleid":
                        mod_id = vl
                    elif kl == "currentsubtype":
                        cur_sub = vl
                if mod_id == "parachuterole" and cur_sub == "drag":
                    return True
        return False

    return ("drogue" in part_name) or ("drag" in part_name) or ("drogue" in part_title) or ("drag" in part_title)


def _norm_part_name(name: str) -> str:
    """Normalize KSP part names case-insensitively across `.` and `_` variants (e.g. `mk1pod.v2` == `mk1pod_v2`)."""
    return name.strip().lower().replace(".", "_")


def _deploy_drag_chutes(vessel, *, part_names: tuple[str, ...] | None = None) -> int:
    """Deploy stowed drag/drogue chutes on runway touchdown (never deploys orbital main chutes)."""
    try:
        chutes = list(getattr(vessel.parts, "parachutes", ()) or ())
    except Exception:
        return 0
    allowed_names = (
        {_norm_part_name(str(name)) for name in part_names if str(name).strip()}
        if part_names is not None
        else None
    )
    matched_count = 0
    already_deployed = 0
    deployed = 0
    for chute in chutes:
        try:
            state = getattr(chute, "state", None)
            if state is not None and str(getattr(state, "name", "")).lower() == "cut":
                continue
            if allowed_names is not None:
                pname = _norm_part_name(str(getattr(getattr(chute, "part", None), "name", "") or ""))
                matched = pname in allowed_names
            else:
                matched = _is_drag_chute(chute)
            if not matched:
                continue
            matched_count += 1
            if getattr(chute, "deployed", False):
                already_deployed += 1
                continue
            triggered = False
            try:
                chute.deploy()
                triggered = True
            except Exception as exc:
                log.warning("Drag chute deploy() failed on %s: %s", getattr(chute.part, "title", "?"), exc)
            if triggered:
                deployed += 1
        except Exception:
            continue
    if deployed > 0 and already_deployed > 0:
        log.info("Deployed %d drag/drogue chute(s) on touchdown (%d already deployed).", deployed, already_deployed)
    elif deployed > 0:
        log.info("Deployed %d drag/drogue chute(s) on touchdown.", deployed)
    elif already_deployed > 0:
        log.info("Drag/drogue chute(s) already deployed on touchdown (%d/%d).", already_deployed, matched_count)
    elif chutes:
        chute_names = [str(getattr(getattr(c, "part", None), "name", "?")) for c in chutes]
        log.debug(
            "Drag chute check: 0/%d chute(s) deployed (matched=%d; parts=%s; part_names=%s).",
            len(chutes),
            matched_count,
            ", ".join(chute_names),
            part_names,
        )
    return deployed


def takeoff_runway(
    ctx: FlightContext,
    *,
    heading_deg: float | None = None,
    rotate_speed_ms: float = 48.0,
    rotate_pitch_deg: float | None = None,
    climb_alt_m: float = 1800.0,
    cruise_speed_ms: float = 150.0,
    climb_vs_ms: float = 12.0,
    gear_retract_alt_m: float = 45.0,
    pitch_up_limit: float = 15.0,
    pitch_down_limit: float = 10.0,
    roll_limit: float = 25.0,
    ground_roll_smart_ass: bool = False,
    handoff_to_autopilot: bool = True,
    pid_config: AircraftPidConfig | None = None,
    authority_schedule: AuthoritySchedule | None = None,
    engine_part: str | None = None,
    max_warp: int = 2,
    user_warp: bool = False,
    dry_run: bool = False,
    wait_fn: Callable[[str], None] | None = None,
) -> Outcome:
    """Take off from a runway and climb via MechJeb Aircraft Autopilot (optional Smart A.S.S. ground roll)."""
    ctx.require_flight(require_mechjeb=True)
    ctx.wait_for_comms()

    v = ctx.vessel
    srf_frame = v.orbit.body.reference_frame
    fl = v.flight(srf_frame)
    att = v.flight()

    if abs(att.roll) > 45.0 or att.pitch < -30.0:
        return Tipped(
            pitch_deg=att.pitch,
            detail=f"Aircraft not upright on runway (pitch={att.pitch:.1f} deg, roll={att.roll:.1f} deg).",
        )

    target_hdg = (float(att.heading) if heading_deg is None else float(heading_deg)) % 360.0
    log.info(
        "Runway takeoff: %s | hdg=%.1f deg | Vrot=%.0f m/s | climb=%.0f m @ %.0f m/s (+%.0f m/s VS)",
        v.name,
        target_hdg,
        rotate_speed_ms,
        climb_alt_m,
        cruise_speed_ms,
        climb_vs_ms,
    )
    log.prompt("Instant takeover: tap T (SAS) in KSP at any time to immediately release autopilot.")

    if dry_run:
        log.info("Dry-run complete (not taking off).")
        return Ok(detail="dry-run")

    # Guard against off-centerline starts when an explicit runway heading is requested.
    if heading_deg is not None:
        while ctx.vessel.situation.name in ("landed", "pre_launch"):
            att = ctx.vessel.flight()
            hdg_err = abs(_heading_error_deg(att.heading, target_hdg))
            if hdg_err <= 12.0:
                break
            prompt = (
                f"Nose heading {att.heading:.1f} deg differs from runway centerline {target_hdg:.1f} deg "
                f"by {hdg_err:.1f} deg (> 12 deg). Straighten onto centerline and press ENTER to roll..."
            )
            log.prompt("%s", prompt)
            if wait_fn is not None:
                wait_fn(prompt)
            else:
                beep(1, tone="alert")
                input("Press ENTER when straightened... ")

    v = ctx.vessel
    fl = v.flight(srf_frame)
    att = v.flight()

    disarm_aircraft(ctx, cut_throttle=False)
    _clear_aircraft_thrust_limiters(ctx)
    v.control.thrust_reversers = False
    # Give Wheesley thrust-reverser door time to stow cleanly before spooling takeoff thrust.
    time.sleep(0.25)
    _release_runway_brakes(v)
    v.control.sas = False
    v.control.abort = False

    activated = _activate_all_engines(v, part_name=engine_part)
    if activated:
        log.info("Activated %d engine(s) for takeoff.", activated)

    eff_rotate_pitch_deg = (
        max(1.0, min(10.0, float(pitch_up_limit)))
        if rotate_pitch_deg is None
        else max(1.0, min(float(pitch_up_limit), float(rotate_pitch_deg)))
    )
    liftoff_agl_m = 150.0
    already_flying = v.situation.name == "flying" and fl.horizontal_speed >= rotate_speed_ms
    rotated = already_flying
    roll_limits_restored = v.situation.name == "flying" and fl.surface_altitude > 15.0
    pitch_down_restored = roll_limits_restored
    gear_retracted = already_flying and fl.surface_altitude > gear_retract_alt_m
    using_smart_ass = False
    handoff_t: float | None = None
    handoff_vs_start: float | None = None
    last_handoff_vs: float | None = None

    if ground_roll_smart_ass and not rotated and v.situation.name in ("landed", "pre_launch"):
        _engage_ground_roll(ctx, target_hdg, pitch_deg=max(0.5, att.pitch))
        using_smart_ass = True
        log.info(
            "Rolling on heading %.1f deg via Smart A.S.S. Surface (rotate at %.0f m/s -> +%.1f deg until AGL > %.0f m).",
            target_hdg,
            rotate_speed_ms,
            eff_rotate_pitch_deg,
            liftoff_agl_m,
        )
    else:
        set_smart_ass(ctx, "off")
        _configure_autopilot(
            ctx,
            heading_deg=target_hdg,
            speed_ms=cruise_speed_ms,
            alt_m=climb_alt_m if rotated else None,
            vert_speed_ms=climb_vs_ms if rotated else 0.0,
            pitch_up_limit=pitch_up_limit,
            pitch_down_limit=pitch_down_limit if pitch_down_restored else 0.0,
            roll_limit=roll_limit if roll_limits_restored else 2.0,
            bank_angle=min(roll_limit, 25.0) if roll_limits_restored else 0.0,
            pid_config=pid_config,
        )
        log.info("Rolling on heading %.1f deg (holding level until %.0f m/s).", target_hdg, rotate_speed_ms)

    record_sample(ctx, "climb" if rotated else "takeoff", kind="aircraft", force=True, srf_frame=srf_frame)
    record_event(ctx, "takeoff", "Takeoff Roll", kind="aircraft", srf_frame=srf_frame)

    auth_sched = DynamicAuthorityScheduler(authority_schedule)
    warp_gov = AeroWarpGovernor(
        max_warp=min(4, max(1, max_warp)),
        max_roll_deg=4.0,
        max_hdg_err_deg=5.0,
        max_pitch_deg=15.0,
        max_vs_ms=max(15.0, abs(climb_vs_ms) + 4.0),
        min_agl_m=300.0,
        tiered=False,
        auto_ramp=not user_warp,
        label="takeoff",
    )
    publish_guidance_status(
        "Takeoff Climb" if rotated else "Takeoff Roll",
        warp_ok=False,
        warp_reason="Takeoff roll",
        max_warp=warp_gov.max_warp,
    )

    ap = ctx.mj.aircraft_autopilot
    last_debug = 0.0

    try:
        while True:
            if check_pilot_takeover(ctx, expect_autopilot=not using_smart_ass, wait_fn=wait_fn):
                warp_gov.force_drop(ctx, reason="pilot takeover")
                v = ctx.vessel
                fl = v.flight(srf_frame)
                att = v.flight()
                if (
                    not handoff_to_autopilot
                    and v.situation.name == "flying"
                    and fl.surface_altitude > liftoff_agl_m
                ):
                    if not gear_retracted:
                        v.control.gear = False
                    log.info(
                        "Airborne climb complete after pilot takeover (AGL %.0f m, Spd %.0f m/s).",
                        fl.surface_altitude,
                        fl.speed,
                    )
                    record_sample(ctx, "climb", kind="aircraft", force=True, srf_frame=srf_frame)
                    record_event(ctx, "climb", "Climb Complete", kind="aircraft", srf_frame=srf_frame)
                    return Ok(detail=f"AGL {fl.surface_altitude:.0f} m (manual takeover)")
                if v.situation.name == "flying" and fl.mean_altitude >= climb_alt_m - 150.0:
                    log.info(
                        "Climb already complete after pilot takeover (Alt %.0f m, Spd %.0f m/s).",
                        fl.mean_altitude,
                        fl.speed,
                    )
                    record_sample(ctx, "climb", kind="aircraft", force=True, srf_frame=srf_frame)
                    record_event(ctx, "climb", "Climb Complete", kind="aircraft", srf_frame=srf_frame)
                    return Ok(detail=f"Alt {fl.mean_altitude:.0f} m (manual takeover)")
                if v.situation.name in ("landed", "pre_launch"):
                    v.control.thrust_reversers = False
                    _release_runway_brakes(v)
                v.control.sas = False
                v.control.abort = False
                _clear_aircraft_thrust_limiters(ctx)
                airborne_clear = v.situation.name == "flying" and fl.surface_altitude > liftoff_agl_m
                rotated = rotated or airborne_clear or (v.situation.name == "flying" and fl.horizontal_speed >= rotate_speed_ms)
                roll_limits_restored = v.situation.name == "flying" and fl.surface_altitude > 15.0
                pitch_down_restored = roll_limits_restored
                handoff_t = None
                handoff_vs_start = None
                last_handoff_vs = None
                if ground_roll_smart_ass and not airborne_clear:
                    cmd_pitch = eff_rotate_pitch_deg if (rotated or fl.horizontal_speed >= rotate_speed_ms) else max(0.5, att.pitch)
                    _engage_ground_roll(ctx, target_hdg, pitch_deg=cmd_pitch)
                    using_smart_ass = True
                else:
                    set_smart_ass(ctx, "off")
                    using_smart_ass = False
                    _configure_autopilot(
                        ctx,
                        heading_deg=target_hdg,
                        speed_ms=cruise_speed_ms,
                        alt_m=climb_alt_m if rotated else None,
                        vert_speed_ms=climb_vs_ms if rotated else 0.0,
                        pitch_up_limit=pitch_up_limit,
                        pitch_down_limit=pitch_down_limit if pitch_down_restored else 0.0,
                        roll_limit=roll_limit if roll_limits_restored else 2.0,
                        bank_angle=min(roll_limit, 25.0) if roll_limits_restored else 0.0,
                        pid_config=pid_config,
                    )
                log.prompt("Resuming automated takeoff/climb -> %.0f m.", climb_alt_m)
                continue

            v = ctx.vessel
            fl = v.flight(srf_frame)
            att = v.flight()
            sit = v.situation.name
            hspd = fl.horizontal_speed
            alt_m = fl.mean_altitude
            agl_m = fl.surface_altitude
            now = time.monotonic()

            if not rotated and hspd >= rotate_speed_ms:
                warp_gov.force_drop(ctx, reason="rotate", now=now)
                if using_smart_ass:
                    _engage_ground_roll(ctx, target_hdg, pitch_deg=eff_rotate_pitch_deg)
                    log.info(
                        "Rotate at %.1f m/s via Smart A.S.S. Surface (hdg %.1f deg, pitch +%.1f deg until AGL > %.0f m).",
                        hspd,
                        target_hdg,
                        eff_rotate_pitch_deg,
                        liftoff_agl_m,
                    )
                else:
                    ap.vert_speed_target = climb_vs_ms
                    ap.altitude_target = climb_alt_m
                    ap.altitude_hold_enabled = True
                    ap.vert_speed_hold_enabled = True
                    log.info("Rotate at %.1f m/s -> climbing to %.0f m (+%.0f m/s VS).", hspd, climb_alt_m, climb_vs_ms)
                rotated = True
                record_event(ctx, "climb", "Rotate", kind="aircraft", srf_frame=srf_frame)

            if using_smart_ass and sit == "flying" and agl_m > liftoff_agl_m:
                if not rotated:
                    rotated = True
                    record_event(ctx, "climb", "Rotate", kind="aircraft", srf_frame=srf_frame)
                if not handoff_to_autopilot:
                    warp.stop(ctx)
                    if not gear_retracted and agl_m > gear_retract_alt_m:
                        v.control.gear = False
                        gear_retracted = True
                        play_jingle("liftoff")
                        record_event(ctx, "climb", "Gear Up", kind="aircraft", srf_frame=srf_frame)
                        log.info("Airborne (AGL %.0f m, %.0f m/s) — landing gear retracted.", agl_m, fl.speed)
                    record_sample(ctx, "climb", kind="aircraft", force=True, srf_frame=srf_frame)
                    record_event(ctx, "climb", "Airborne Climb", kind="aircraft", srf_frame=srf_frame)
                    log.safe(
                        "Airborne climb established via Smart A.S.S. (AGL %.0f m, %.0f m/s, pitch %+.1f deg) — staying on Smart A.S.S.",
                        agl_m,
                        fl.speed,
                        att.pitch,
                    )
                    return Ok(detail=f"AGL {agl_m:.0f} m, {fl.speed:.0f} m/s (Smart A.S.S.)")
                init_vs = max(float(climb_vs_ms), min(25.0, float(fl.vertical_speed)))
                set_smart_ass(ctx, "off")
                using_smart_ass = False
                handoff_t = now
                handoff_vs_start = init_vs
                last_handoff_vs = init_vs
                _configure_autopilot(
                    ctx,
                    heading_deg=target_hdg,
                    speed_ms=cruise_speed_ms,
                    alt_m=climb_alt_m,
                    vert_speed_ms=init_vs,
                    pitch_up_limit=pitch_up_limit,
                    pitch_down_limit=0.0,
                    roll_limit=roll_limit,
                    bank_angle=min(roll_limit, 45.0),
                    pid_config=pid_config,
                )
                roll_limits_restored = True
                pitch_down_restored = False
                log.info(
                    "Airborne (AGL %.1f m, %.1f m/s) — handing off Smart A.S.S. -> Aircraft Autopilot (climb %.0f m, +%.1f -> +%.0f m/s VS).",
                    agl_m,
                    hspd,
                    climb_alt_m,
                    init_vs,
                    climb_vs_ms,
                )

            if not roll_limits_restored and not using_smart_ass and sit == "flying" and agl_m > 15.0:
                ap.roll_limit = roll_limit
                ap.bank_angle = min(roll_limit, 25.0)
                roll_limits_restored = True

            if (
                not pitch_down_restored
                and not using_smart_ass
                and sit == "flying"
                and agl_m > 15.0
                and (handoff_t is None or (now - handoff_t) >= 5.0)
            ):
                ap.pitch_down_limit = pitch_down_limit
                pitch_down_restored = True

            if (
                handoff_t is not None
                and handoff_vs_start is not None
                and handoff_vs_start > climb_vs_ms
                and not using_smart_ass
            ):
                elapsed = max(0.0, now - handoff_t)
                frac = min(1.0, elapsed / 8.0)
                target_vs = handoff_vs_start + (climb_vs_ms - handoff_vs_start) * frac
                if last_handoff_vs is None or abs(target_vs - last_handoff_vs) > 0.5 or (
                    frac >= 1.0 and last_handoff_vs != climb_vs_ms
                ):
                    ap.vert_speed_target = float(climb_vs_ms) if frac >= 1.0 else round(target_vs, 2)
                    last_handoff_vs = float(ap.vert_speed_target)
                if frac >= 1.0:
                    handoff_vs_start = None

            if sit == "flying" and agl_m > 15.0:
                auth_sched.tick(v, fl, now=now)

            if not gear_retracted and sit == "flying" and agl_m > gear_retract_alt_m:
                v.control.gear = False
                gear_retracted = True
                play_jingle("liftoff")
                record_event(ctx, "climb", "Gear Up", kind="aircraft", srf_frame=srf_frame)
                log.info("Airborne (AGL %.0f m, %.0f m/s) — landing gear retracted.", agl_m, fl.speed)

            phase = "climb" if rotated else "takeoff"
            record_sample(ctx, phase, kind="aircraft", srf_frame=srf_frame)

            if sit == "flying" and alt_m >= climb_alt_m - 150.0:
                warp.stop(ctx)
                if not gear_retracted:
                    v.control.gear = False
                record_sample(ctx, "climb", kind="aircraft", force=True, srf_frame=srf_frame)
                record_event(ctx, "climb", "Climb Complete", kind="aircraft", srf_frame=srf_frame)
                log.safe("Climb complete: Alt %.0f m | Spd %.0f m/s | Hdg %.1f deg.", alt_m, fl.speed, att.heading)
                return Ok(detail=f"Alt {alt_m:.0f} m, {fl.speed:.0f} m/s")

            if v.resources.amount("LiquidFuel") <= 0.01:
                disarm_aircraft(ctx, cut_throttle=True)
                return BurnedOut(detail=f"LiquidFuel depleted during takeoff/climb (Alt {alt_m:.0f} m).")

            gear_down = bool(v.control.gear) or (not gear_retracted)
            if sit != "flying" or not rotated:
                climb_warp_ok = False
                climb_lock_reason = "Takeoff roll"
            elif using_smart_ass:
                climb_warp_ok = False
                climb_lock_reason = "Liftoff climb"
            elif gear_down:
                climb_warp_ok = False
                climb_lock_reason = "Gear down"
            elif alt_m >= (climb_alt_m - 250.0):
                climb_warp_ok = False
                climb_lock_reason = "Level-off"
            else:
                climb_warp_ok = True
                climb_lock_reason = ""
            hdg_err = abs(_heading_error_deg(att.heading, target_hdg))
            warp_gov.update(
                ctx,
                roll_deg=att.roll,
                pitch_deg=att.pitch,
                vs_ms=fl.vertical_speed,
                agl_m=agl_m,
                hdg_err_deg=hdg_err,
                allow_warp=climb_warp_ok,
                phase_lock_reason=climb_lock_reason or "Takeoff lock",
                now=now,
            )
            publish_guidance_status(
                "Takeoff Climb" if (rotated and sit == "flying") else "Takeoff Roll",
                warp_ok=warp_gov.warp_ok,
                warp_reason=warp_gov.warp_reason,
                max_warp=warp_gov.max_warp,
            )

            if (now - last_debug) >= 2.0:
                log.debug(
                    "Takeoff: Alt %.0f m (AGL %.0f m) | Hspd %.1f m/s | VS %+.1f m/s | Pitch %+.1f deg | Hdg %.1f deg | Thr %.0f%% | %dx | %s",
                    alt_m,
                    agl_m,
                    hspd,
                    fl.vertical_speed,
                    att.pitch,
                    att.heading,
                    v.control.throttle * 100.0,
                    warp_gov.current_warp,
                    sit,
                )
                last_debug = now

            time.sleep(0.15)
    except KeyboardInterrupt:
        log.abort("KeyboardInterrupt — releasing aircraft autopilot.")
        disarm_aircraft(ctx, cut_throttle=True)
        raise
    finally:
        warp.stop(ctx)


def cruise_to_coords(
    ctx: FlightContext,
    target_lat_deg: float,
    target_lon_deg: float,
    *,
    alt_m: float = 1800.0,
    speed_ms: float = 155.0,
    arrival_km: float = 10.0,
    climb_vs_ms: float = 10.0,
    pitch_down_limit: float = 10.0,
    roll_limit: float = 25.0,
    min_agl_m: float = _DEFAULT_MIN_AGL_M,
    glide_slope_deg: float | None = None,
    pid_config: AircraftPidConfig | None = None,
    authority_schedule: AuthoritySchedule | None = None,
    max_warp: int = 4,
    user_warp: bool = False,
    on_biome: Callable[[str, str], None] | None = None,
    biome_needs_stop: Callable[[str, str], bool] | None = None,
    use_airbrakes: bool = False,
    phase_label: str | None = None,
    dry_run: bool = False,
    wait_fn: Callable[[str], None] | None = None,
) -> Outcome:
    """Cruise along a great-circle bearing to `(target_lat_deg, target_lon_deg)` via MechJeb Aircraft Autopilot."""
    ctx.require_flight(require_mechjeb=True)
    ctx.wait_for_comms()

    v = ctx.vessel
    body = v.orbit.body
    radius_m = float(body.equatorial_radius)
    srf_frame = body.reference_frame
    fl = v.flight(srf_frame)

    dist_m, bearing_deg = _great_circle_nav(fl.latitude, fl.longitude, target_lat_deg, target_lon_deg, radius_m)
    arrival_m = arrival_km * 1000.0
    eta_init_s = dist_m / max(speed_ms, 1.0)
    terrain_init_m = _sample_terrain_ahead_m(body, fl, bearing_deg, dist_m, radius_m)
    glide_alt_cap_m = max(float(alt_m), float(fl.mean_altitude))

    def _compute_targets(fl_cur, dist_cur_m: float, terrain_cur_m: float, prev_cmd: float | None) -> tuple[float, float, float, float]:
        if glide_slope_deg is not None:
            raw_prof, _ = _glide_profile_alt_m(
                alt_m,
                dist_cur_m,
                arrival_m,
                terrain_cur_m,
                min_agl_m,
                glide_deg=glide_slope_deg,
            )
            prof_m = min(raw_prof, glide_alt_cap_m)
            floor_m = (max(0.0, float(terrain_cur_m)) + float(min_agl_m)) if min_agl_m > 0.0 else 0.0
            cmd_m = max(prof_m, floor_m)
            gspd = max(float(getattr(fl_cur, "horizontal_speed", 0.0) or 0.0), float(fl_cur.speed))
            _req_vs, dyn_vs = _required_descent_vs_ms(fl_cur.mean_altitude, alt_m, dist_cur_m, gspd)
            eff_pdown = 20.0 if float(fl_cur.mean_altitude) > (cmd_m + 50.0) else float(pitch_down_limit)
            return prof_m, cmd_m, dyn_vs, eff_pdown
        cmd_m = _clamp_cruise_altitude_m(alt_m, terrain_cur_m, min_agl_m, prev_cmd_alt_m=prev_cmd)
        return float(alt_m), cmd_m, float(climb_vs_ms), float(pitch_down_limit)

    profile_alt_m, cmd_alt_m, eff_vs_ms, eff_pitch_down = _compute_targets(fl, dist_m, terrain_init_m, None)
    log.info(
        "Cruise -> (lat=%+.3f, lon=%+.3f): dist %.1f km | hdg %.1f deg | alt %.0f m (min AGL %.0f m) | spd %.0f m/s | ETA ~%s (arrive <= %.1f km)",
        target_lat_deg,
        target_lon_deg,
        dist_m / 1000.0,
        bearing_deg,
        cmd_alt_m,
        min_agl_m,
        speed_ms,
        _format_eta(eta_init_s),
        arrival_km,
    )

    if dry_run:
        log.info("Dry-run complete (not cruising).")
        return Ok(detail="dry-run")

    if dist_m <= arrival_m:
        log.info("Already within arrival radius (%.1f km <= %.1f km).", dist_m / 1000.0, arrival_km)
        return Ok(detail=f"Dist {dist_m / 1000.0:.1f} km")

    v.control.sas = False
    v.control.abort = False
    _clear_aircraft_thrust_limiters(ctx)
    set_smart_ass(ctx, "off")
    _configure_autopilot(
        ctx,
        heading_deg=bearing_deg,
        speed_ms=speed_ms,
        alt_m=cmd_alt_m,
        vert_speed_ms=eff_vs_ms,
        pitch_down_limit=eff_pitch_down,
        roll_limit=roll_limit,
        pid_config=pid_config,
    )

    auth_sched = DynamicAuthorityScheduler(authority_schedule)
    vs_warp_limit = max(15.0, 44.0 if glide_slope_deg is not None else abs(climb_vs_ms) + 4.0)
    warp_gov = AeroWarpGovernor(
        max_warp=max_warp,
        min_agl_m=300.0,
        high_agl_m=1500.0,
        max_vs_ms=vs_warp_limit,
        max_climb_vs_ms=max(16.0, vs_warp_limit),
        max_climb_pitch_deg=22.0 if glide_slope_deg is not None else 18.0,
        tiered=True,
        auto_ramp=not user_warp,
        label="cruise",
    )
    ap = ctx.mj.aircraft_autopilot
    last_nav = 0.0
    last_debug = 0.0
    last_biome_key: tuple[str, str] | None = None
    agl_floor_active = cmd_alt_m > profile_alt_m + 1.0
    airbrakes_deployed = False
    cruise_phase = phase_label or f"Cruise -> ({target_lat_deg:+.2f}, {target_lon_deg:+.2f})"

    record_sample(ctx, "cruise", kind="aircraft", force=True, srf_frame=srf_frame)
    record_event(
        ctx,
        "cruise",
        f"Cruise Leg -> ({target_lat_deg:+.2f}, {target_lon_deg:+.2f})",
        kind="aircraft",
        category="behavior",
        srf_frame=srf_frame,
    )

    try:
        while True:
            if check_pilot_takeover(ctx, expect_autopilot=True, wait_fn=wait_fn):
                warp_gov.force_drop(ctx, reason="pilot takeover")
                if airbrakes_deployed:
                    _set_airbrakes(ctx.vessel, False)
                    airbrakes_deployed = False
                v = ctx.vessel
                fl = v.flight(srf_frame)
                sit = v.situation.name
                if sit in ("landed", "splashed"):
                    disarm_aircraft(ctx, cut_throttle=True)
                    return Failed(reason=f"Aircraft is on surface ({sit}) after pilot takeover during cruise.")
                dist_m, bearing_deg = _great_circle_nav(
                    fl.latitude, fl.longitude, target_lat_deg, target_lon_deg, radius_m
                )
                if dist_m <= arrival_m:
                    record_event(ctx, "cruise", "Waypoint Reached", kind="aircraft", category="behavior", srf_frame=srf_frame)
                    log.info("Within arrival radius after pilot takeover (dist %.1f km).", dist_m / 1000.0)
                    return Ok(detail=f"Dist {dist_m / 1000.0:.1f} km (manual takeover)")
                v.control.sas = False
                v.control.abort = False
                glide_alt_cap_m = max(float(alt_m), float(fl.mean_altitude))
                terrain_m = _sample_terrain_ahead_m(body, fl, bearing_deg, dist_m, radius_m)
                profile_alt_m, cmd_alt_m, eff_vs_ms, eff_pitch_down = _compute_targets(fl, dist_m, terrain_m, None)
                _configure_autopilot(
                    ctx,
                    heading_deg=bearing_deg,
                    speed_ms=speed_ms,
                    alt_m=cmd_alt_m,
                    vert_speed_ms=eff_vs_ms,
                    pitch_down_limit=eff_pitch_down,
                    roll_limit=roll_limit,
                    pid_config=pid_config,
                )
                log.prompt("Resuming automated cruise (dist %.1f km, hdg %.1f deg).", dist_m / 1000.0, bearing_deg)
                last_nav = time.monotonic()
                continue

            v = ctx.vessel
            fl = v.flight(srf_frame)
            att = v.flight()
            sit = v.situation.name
            now = time.monotonic()

            if sit in ("landed", "splashed"):
                disarm_aircraft(ctx, cut_throttle=True)
                return Failed(reason=f"Aircraft touched down unexpectedly during cruise ({sit}).")

            if v.resources.amount("LiquidFuel") <= 0.01:
                disarm_aircraft(ctx, cut_throttle=True)
                return BurnedOut(detail=f"LiquidFuel depleted during cruise ({dist_m / 1000.0:.1f} km remaining).")

            auth_sched.tick(v, fl, now=now)

            if use_airbrakes and sit == "flying":
                if fl.surface_altitude > 100.0:
                    high_alt = (fl.mean_altitude > cmd_alt_m + 200.0) and (fl.speed >= speed_ms + 5.0)
                    high_spd = fl.speed > speed_ms + 15.0
                    if not airbrakes_deployed and (high_alt or high_spd):
                        if _set_airbrakes(v, True) > 0:
                            airbrakes_deployed = True
                            log.info(
                                "High/fast approach descent (Alt %.0f/%.0f m, Spd %.0f/%.0f m/s) — deployed airbrakes.",
                                fl.mean_altitude,
                                cmd_alt_m,
                                fl.speed,
                                speed_ms,
                            )
                    elif airbrakes_deployed and (
                        (fl.mean_altitude <= cmd_alt_m + 100.0 and fl.speed <= speed_ms + 10.0)
                        or fl.speed < speed_ms - 2.0
                    ):
                        _set_airbrakes(v, False)
                        airbrakes_deployed = False
                        log.info(
                            "Descent profile settled (Alt %.0f/%.0f m, Spd %.0f/%.0f m/s) — retracted airbrakes.",
                            fl.mean_altitude,
                            cmd_alt_m,
                            fl.speed,
                            speed_ms,
                        )
                elif airbrakes_deployed:
                    _set_airbrakes(v, False)
                    airbrakes_deployed = False

            nav_period = 1.0 / max(1, warp_gov.current_warp)
            if (now - last_nav) >= nav_period:
                dist_m, bearing_deg = _great_circle_nav(
                    fl.latitude, fl.longitude, target_lat_deg, target_lon_deg, radius_m
                )
                terrain_m = _sample_terrain_ahead_m(body, fl, bearing_deg, dist_m, radius_m)
                profile_alt_m, cmd_alt_m, eff_vs_ms, eff_pitch_down = _compute_targets(fl, dist_m, terrain_m, cmd_alt_m)
                now_floored = cmd_alt_m > profile_alt_m + 1.0
                if now_floored and not agl_floor_active:
                    log.info(
                        "AGL terrain look-ahead engaged: peak terrain %.0f m -> target alt %.0f m (min AGL %.0f m).",
                        terrain_m,
                        cmd_alt_m,
                        min_agl_m,
                    )
                elif not now_floored and agl_floor_active:
                    log.info("AGL terrain look-ahead cleared -> resuming %.0f m MSL.", profile_alt_m)
                agl_floor_active = now_floored
                ap.heading_target = bearing_deg
                ap.altitude_target = cmd_alt_m
                ap.speed_target = speed_ms
                if glide_slope_deg is not None:
                    ap.vert_speed_target = eff_vs_ms
                    ap.pitch_down_limit = eff_pitch_down
                last_nav = now

                if dist_m <= arrival_m:
                    warp.stop(ctx)
                    record_sample(ctx, "cruise", kind="aircraft", force=True, srf_frame=srf_frame)
                    record_event(ctx, "cruise", "Waypoint Reached", kind="aircraft", category="behavior", srf_frame=srf_frame)
                    log.info(
                        "Arrived at approach gate: dist %.1f km | Alt %.0f m | Spd %.0f m/s | Hdg %.1f deg.",
                        dist_m / 1000.0,
                        fl.mean_altitude,
                        fl.speed,
                        att.heading,
                    )
                    return Ok(detail=f"Dist {dist_m / 1000.0:.1f} km, Alt {fl.mean_altitude:.0f} m")

            record_sample(ctx, "cruise", kind="aircraft", srf_frame=srf_frame)

            biome = v.biome
            biome_key = (biome, sit)
            if biome_key != last_biome_key:
                last_biome_key = biome_key
                record_event(ctx, "cruise", f"Biome: {biome}", kind="aircraft", category="biome", srf_frame=srf_frame)
                log.info(
                    "Cruise biome -> '%s' (%s) | dist %.1f km | Alt %.0f m | Spd %.0f m/s",
                    biome,
                    sit,
                    dist_m / 1000.0,
                    fl.mean_altitude,
                    fl.speed,
                )
                if on_biome is not None:
                    needs_stop = True
                    if biome_needs_stop is not None:
                        try:
                            needs_stop = bool(biome_needs_stop(biome, sit))
                        except Exception as exc:
                            log.warning("Cruise biome_needs_stop callback failed (%s, %s): %s", biome, sit, exc)
                            needs_stop = True
                    if needs_stop:
                        warp_gov.force_drop(ctx, reason=f"on_biome:{biome}", now=now)
                    try:
                        on_biome(biome, sit)
                    except Exception as exc:
                        log.warning("Cruise on_biome callback failed (%s, %s): %s", biome, sit, exc)
                    finally:
                        if needs_stop:
                            now = time.monotonic()
                            warp_gov.force_drop(ctx, reason=f"post_biome:{biome}", now=now)

            eta_s = max(0.0, dist_m - arrival_m) / max(1.0, fl.horizontal_speed)
            hdg_err = abs(_heading_error_deg(att.heading, bearing_deg))
            alt_err = abs(fl.mean_altitude - cmd_alt_m)
            warp_gov.update(
                ctx,
                roll_deg=att.roll,
                pitch_deg=att.pitch,
                vs_ms=fl.vertical_speed,
                agl_m=fl.surface_altitude,
                hdg_err_deg=hdg_err,
                alt_err_m=alt_err,
                eta_s=eta_s,
                now=now,
            )
            publish_guidance_status(
                cruise_phase,
                warp_ok=warp_gov.warp_ok,
                warp_reason=warp_gov.warp_reason,
                max_warp=warp_gov.max_warp,
            )

            if (now - last_debug) >= 2.0:
                log.debug(
                    "Cruise: Dist %.2f km | Brg %.1f deg (Hdg %.1f deg) | Alt %.0f m | Spd %.0f m/s | LF %.0f | %dx | %s",
                    dist_m / 1000.0,
                    bearing_deg,
                    att.heading,
                    fl.mean_altitude,
                    fl.speed,
                    v.resources.amount("LiquidFuel"),
                    warp_gov.current_warp,
                    biome,
                )
                last_debug = now

            time.sleep(0.15)
    except KeyboardInterrupt:
        log.abort("KeyboardInterrupt — releasing aircraft autopilot.")
        disarm_aircraft(ctx, cut_throttle=True)
        raise
    finally:
        if airbrakes_deployed:
            _set_airbrakes(ctx.vessel, False)
            airbrakes_deployed = False
        warp.stop(ctx)


def align_approach_gate(
    ctx: FlightContext,
    gate_key: str,
    *,
    transit_alt_m: float = 1800.0,
    transit_speed_ms: float = 160.0,
    gate_speed_ms: float | None = None,
    arrival_km: float = 3.0,
    descent_km: float = 12.0,
    align_timeout_s: float = 90.0,
    roll_limit: float = 25.0,
    min_agl_m: float = _DEFAULT_MIN_AGL_M,
    pid_config: AircraftPidConfig | None = None,
    authority_schedule: AuthoritySchedule | None = None,
    max_warp: int = 4,
    user_warp: bool = False,
    on_biome: Callable[[str, str], None] | None = None,
    biome_needs_stop: Callable[[str, str], bool] | None = None,
    dry_run: bool = False,
    wait_fn: Callable[[str], None] | None = None,
) -> Outcome:
    """Fly high to a named `RUNWAY_GATES` IAF box, glide down dynamically with ridge look-ahead, and stabilize on runway heading."""
    key = gate_key.strip().lower()
    gate = RUNWAY_GATES.get(key)
    if gate is None:
        return Failed(reason=f"Unknown approach gate '{gate_key}'. Available: {sorted(RUNWAY_GATES)}")

    ctx.require_flight(require_mechjeb=True)
    ctx.wait_for_comms()

    v = ctx.vessel
    body = v.orbit.body
    radius_m = float(body.equatorial_radius)
    srf_frame = body.reference_frame
    fl = v.flight(srf_frame)
    target_gate_speed = gate.speed_ms if gate_speed_ms is None else float(gate_speed_ms)
    bank_deg = max(10.0, min(45.0, float(roll_limit)))
    turn_r_m = (target_gate_speed ** 2) / (9.80665 * math.tan(math.radians(bank_deg)))
    extra_m = min(12000.0, 1.8 * (turn_r_m - 1500.0)) if turn_r_m > 1500.0 else 0.0
    if extra_m > 0.0:
        outward_hdg = (gate.heading_deg + 180.0) % 360.0
        gate_lat, gate_lon = _great_circle_destination(gate.lat_deg, gate.lon_deg, outward_hdg, extra_m, radius_m)
        log.info(
            "Approach gate '%s' shifted +%.1f km outward (turn radius %.2f km @ %.0f m/s, %.0f deg bank) -> (lat=%+.4f, lon=%+.4f).",
            gate.name,
            extra_m / 1000.0,
            turn_r_m / 1000.0,
            target_gate_speed,
            bank_deg,
            gate_lat,
            gate_lon,
        )
    else:
        gate_lat, gate_lon = gate.lat_deg, gate.lon_deg

    dist_m, _ = _great_circle_nav(fl.latitude, fl.longitude, gate_lat, gate_lon, radius_m)
    tod_km = _compute_tod_km(fl.mean_altitude, gate.alt_m, descent_km, arrival_km, glide_deg=_APPROACH_GLIDE_DEG)

    log.info(
        "Approach gate '%s' (lat=%+.4f, lon=%+.4f): dist %.1f km | ToD %.1f km | transit %.0f m @ %.0f m/s -> gate %.0f m @ %.0f m/s hdg %03.0f deg",
        gate.name,
        gate_lat,
        gate_lon,
        dist_m / 1000.0,
        tod_km,
        transit_alt_m,
        transit_speed_ms,
        gate.alt_m,
        target_gate_speed,
        gate.heading_deg,
    )

    if dry_run:
        log.info("Dry-run complete (not flying approach gate '%s').", gate.name)
        return Ok(detail=f"dry-run ({gate.name})")

    gate_label = _format_gate_label(gate.name)

    # Leg 1a: high-altitude transit with 30 km ridge look-ahead until dynamic top-of-descent.
    if dist_m > tod_km * 1000.0:
        high_transit = fl.mean_altitude > (transit_alt_m + 1500.0)
        res = cruise_to_coords(
            ctx,
            gate_lat,
            gate_lon,
            alt_m=transit_alt_m,
            speed_ms=transit_speed_ms,
            arrival_km=tod_km,
            climb_vs_ms=24.0 if high_transit else 10.0,
            pitch_down_limit=15.0 if high_transit else 10.0,
            roll_limit=roll_limit,
            min_agl_m=min_agl_m,
            pid_config=pid_config,
            authority_schedule=authority_schedule,
            max_warp=max_warp,
            user_warp=user_warp,
            on_biome=on_biome,
            biome_needs_stop=biome_needs_stop,
            use_airbrakes=high_transit,
            phase_label=f"Cruise -> {gate_label}",
            dry_run=False,
            wait_fn=wait_fn,
        )
        if not isinstance(res, Ok):
            return res

    # Leg 1b: dynamic 11 deg ridge-to-gate glide descent with on-the-fly VS/pitch scaling & alt+speed airbrakes.
    fl_leg1b = ctx.vessel.flight(srf_frame)
    dist_leg1b_m, _ = _great_circle_nav(fl_leg1b.latitude, fl_leg1b.longitude, gate_lat, gate_lon, radius_m)
    _req1b, leg1b_vs_ms = _required_descent_vs_ms(
        fl_leg1b.mean_altitude,
        gate.alt_m,
        dist_leg1b_m,
        max(float(getattr(fl_leg1b, "horizontal_speed", 0.0) or 0.0), float(fl_leg1b.speed)),
    )
    high_descent = fl_leg1b.mean_altitude > (gate.alt_m + 1500.0)
    res = cruise_to_coords(
        ctx,
        gate_lat,
        gate_lon,
        alt_m=gate.alt_m,
        speed_ms=target_gate_speed,
        arrival_km=arrival_km,
        climb_vs_ms=leg1b_vs_ms,
        pitch_down_limit=15.0 if high_descent else 10.0,
        roll_limit=roll_limit,
        min_agl_m=min_agl_m,
        glide_slope_deg=_APPROACH_GLIDE_DEG,
        pid_config=pid_config,
        authority_schedule=authority_schedule,
        max_warp=max_warp,
        user_warp=user_warp,
        on_biome=on_biome,
        biome_needs_stop=biome_needs_stop,
        use_airbrakes=True,
        phase_label=f"Descent -> {gate_label}",
        dry_run=False,
        wait_fn=wait_fn,
    )
    if not isinstance(res, Ok):
        return res

    # Leg 2: align on final approach heading, wings level, at gate altitude and speed (straight-line descent allows 2x-4x).
    warp.stop(ctx)
    fl_leg2 = ctx.vessel.flight(srf_frame)
    rwy_lat, rwy_lon = _great_circle_destination(gate.lat_deg, gate.lon_deg, gate.heading_deg, 12_000.0, radius_m)
    dist_rwy_init_m, _ = _great_circle_nav(fl_leg2.latitude, fl_leg2.longitude, rwy_lat, rwy_lon, radius_m)
    _req2, gate_vs_ms = _required_descent_vs_ms(
        fl_leg2.mean_altitude,
        gate.alt_m,
        max(1000.0, dist_rwy_init_m - 6000.0),
        max(float(getattr(fl_leg2, "horizontal_speed", 0.0) or 0.0), float(fl_leg2.speed)),
    )
    gate_pitch_down = 20.0 if fl_leg2.mean_altitude > (gate.alt_m + 200.0) else 10.0

    def _configure_gate_hold() -> None:
        ctrl = ctx.vessel.control
        ctrl.sas = False
        ctrl.abort = False
        _configure_autopilot(
            ctx,
            heading_deg=gate.heading_deg,
            speed_ms=target_gate_speed,
            alt_m=gate.alt_m,
            vert_speed_ms=gate_vs_ms,
            pitch_down_limit=gate_pitch_down,
            roll_limit=roll_limit,
            pid_config=pid_config,
        )

    _configure_gate_hold()
    ap = ctx.mj.aircraft_autopilot
    auth_sched = DynamicAuthorityScheduler(authority_schedule)
    gate_warp_gov = AeroWarpGovernor(
        max_warp=min(4, max(1, max_warp)),
        max_roll_deg=5.0,
        max_hdg_err_deg=3.0,
        max_pitch_deg=22.0,
        max_vs_ms=max(15.0, gate_vs_ms + 4.0),
        min_agl_m=300.0,
        tiered=False,
        auto_ramp=not user_warp,
        label="gate_align",
    )
    max_alt_m = gate.alt_m + 120.0
    max_spd_ms = target_gate_speed + 25.0
    airbrakes_deployed = False
    publish_guidance_status(f"Gate Turn ({gate.name})", warp_ok=False, warp_reason="Gate alignment", max_warp=1)
    log.info(
        "Stabilizing in gate '%s': hdg %03.0f deg | alt <= %.0f m (VS %.0f m/s) | spd <= %.0f m/s.",
        gate.name,
        gate.heading_deg,
        max_alt_m,
        gate_vs_ms,
        max_spd_ms,
    )

    t0 = time.monotonic()
    last_debug = 0.0
    min_dist_rwy_m = dist_rwy_init_m
    rwy_closing = False

    try:
        while True:
            if check_pilot_takeover(ctx, expect_autopilot=True, wait_fn=wait_fn):
                gate_warp_gov.force_drop(ctx, reason="pilot takeover")
                if airbrakes_deployed:
                    _set_airbrakes(ctx.vessel, False)
                    airbrakes_deployed = False
                v = ctx.vessel
                fl = v.flight(srf_frame)
                att = v.flight()
                sit = v.situation.name
                if sit in ("landed", "splashed"):
                    disarm_aircraft(ctx, cut_throttle=True)
                    return Failed(reason=f"Aircraft is on surface ({sit}) after pilot takeover in gate '{gate.name}'.")
                hdg_err = abs(_heading_error_deg(att.heading, gate.heading_deg))
                if hdg_err < 8.0 and abs(att.roll) < 8.0 and fl.mean_altitude <= max_alt_m and fl.speed <= max_spd_ms:
                    log.info("Gate '%s' already aligned after pilot takeover.", gate.name)
                    record_event(ctx, "approach_gate", f"Gate Aligned: {gate.name}", kind="aircraft", srf_frame=srf_frame)
                    return Ok(detail=f"Gate {gate.name} aligned (manual takeover)")
                _configure_gate_hold()
                t0 = time.monotonic()
                log.prompt("Resuming gate '%s' alignment.", gate.name)
                continue

            v = ctx.vessel
            fl = v.flight(srf_frame)
            att = v.flight()
            sit = v.situation.name
            now = time.monotonic()

            if sit in ("landed", "splashed"):
                disarm_aircraft(ctx, cut_throttle=True)
                return Failed(reason=f"Aircraft touched down unexpectedly in gate '{gate.name}' ({sit}).")

            if v.resources.amount("LiquidFuel") <= 0.01:
                disarm_aircraft(ctx, cut_throttle=True)
                return BurnedOut(detail=f"LiquidFuel depleted during gate '{gate.name}' alignment.")

            auth_sched.tick(v, fl, now=now)
            record_sample(ctx, "approach_gate", kind="aircraft", srf_frame=srf_frame)

            dist_rwy_m, _ = _great_circle_nav(fl.latitude, fl.longitude, rwy_lat, rwy_lon, radius_m)
            _req_g, dyn_gate_vs = _required_descent_vs_ms(
                fl.mean_altitude,
                gate.alt_m,
                max(1000.0, dist_rwy_m - 6000.0),
                max(float(getattr(fl, "horizontal_speed", 0.0) or 0.0), float(fl.speed)),
            )
            ap.vert_speed_target = dyn_gate_vs
            ap.pitch_down_limit = 20.0 if fl.mean_altitude > (gate.alt_m + 200.0) else 10.0

            if sit == "flying" and fl.surface_altitude > 100.0:
                high_alt = (fl.mean_altitude > gate.alt_m + 200.0) and (fl.speed >= target_gate_speed + 5.0)
                high_spd = fl.speed > target_gate_speed + 15.0
                if not airbrakes_deployed and (high_alt or high_spd):
                    if _set_airbrakes(v, True) > 0:
                        airbrakes_deployed = True
                        log.info(
                            "Gate '%s' high/fast (Alt %.0f/%.0f m, Spd %.0f/%.0f m/s) — deployed airbrakes.",
                            gate.name,
                            fl.mean_altitude,
                            gate.alt_m,
                            fl.speed,
                            target_gate_speed,
                        )
                elif airbrakes_deployed and (
                    (fl.mean_altitude <= gate.alt_m + 100.0 and fl.speed <= target_gate_speed + 10.0)
                    or fl.speed < target_gate_speed - 2.0
                ):
                    _set_airbrakes(v, False)
                    airbrakes_deployed = False
                    log.info(
                        "Gate '%s' profile settled (Alt %.0f/%.0f m, Spd %.0f/%.0f m/s) — retracted airbrakes.",
                        gate.name,
                        fl.mean_altitude,
                        gate.alt_m,
                        fl.speed,
                        target_gate_speed,
                    )
            elif airbrakes_deployed:
                _set_airbrakes(v, False)
                airbrakes_deployed = False

            hdg_err = abs(_heading_error_deg(att.heading, gate.heading_deg))
            roll_abs = abs(att.roll)
            alt_m = fl.mean_altitude

            if hdg_err < 8.0 and roll_abs < 8.0 and alt_m <= max_alt_m and fl.speed <= max_spd_ms:
                warp.stop(ctx)
                record_sample(ctx, "approach_gate", kind="aircraft", force=True, srf_frame=srf_frame)
                record_event(ctx, "approach_gate", f"Gate Aligned: {gate.name}", kind="aircraft", srf_frame=srf_frame)
                log.info(
                    "Gate '%s' aligned: Hdg %.1f deg (err %.1f deg) | Roll %.1f deg | Alt %.0f m | Spd %.0f m/s.",
                    gate.name,
                    att.heading,
                    hdg_err,
                    att.roll,
                    alt_m,
                    fl.speed,
                )
                return Ok(detail=f"Gate {gate.name} (Alt {alt_m:.0f} m, Hdg {att.heading:.0f} deg)")

            if dist_rwy_m < min_dist_rwy_m:
                if (dist_rwy_init_m - dist_rwy_m) >= 50.0:
                    rwy_closing = True
                min_dist_rwy_m = dist_rwy_m
            rwy_receding = rwy_closing and (dist_rwy_m > min_dist_rwy_m + 100.0)
            if dist_rwy_m <= 8000.0 or rwy_receding:
                warp.stop(ctx)
                record_sample(ctx, "approach_gate", kind="aircraft", force=True, srf_frame=srf_frame)
                record_event(ctx, "approach_gate", f"Gate Aligned: {gate.name}", kind="aircraft", srf_frame=srf_frame)
                reason = (
                    f"runway distance {dist_rwy_m / 1000.0:.1f} km <= 8.0 km"
                    if dist_rwy_m <= 8000.0
                    else f"runway distance increasing ({dist_rwy_m / 1000.0:.1f} km > min {min_dist_rwy_m / 1000.0:.1f} km)"
                )
                log.warning(
                    "Gate '%s' runway-proximity guard (%s) — handing off to autoland (Hdg %.1f deg, Alt %.0f m, Spd %.0f m/s).",
                    gate.name,
                    reason,
                    att.heading,
                    alt_m,
                    fl.speed,
                )
                return Ok(detail=f"Gate {gate.name} proximity handoff (dist {dist_rwy_m / 1000.0:.1f} km, Alt {alt_m:.0f} m)")

            straight_gate_descent = (
                roll_abs < 5.0
                and hdg_err < 3.0
                and dist_rwy_m > 4000.0
                and fl.surface_altitude >= 300.0
            )
            gate_warp_gov.update(
                ctx,
                roll_deg=att.roll,
                pitch_deg=att.pitch,
                vs_ms=fl.vertical_speed,
                agl_m=fl.surface_altitude,
                hdg_err_deg=hdg_err,
                allow_warp=straight_gate_descent,
                phase_lock_reason="Gate alignment",
                now=now,
            )
            publish_guidance_status(
                f"Gate Descent ({gate.name})" if straight_gate_descent else f"Gate Turn ({gate.name})",
                warp_ok=gate_warp_gov.warp_ok,
                warp_reason=gate_warp_gov.warp_reason,
                max_warp=gate_warp_gov.max_warp,
            )

            if (now - t0) >= align_timeout_s:
                record_event(ctx, "approach_gate", f"Gate Aligned: {gate.name}", kind="aircraft", srf_frame=srf_frame)
                log.warning(
                    "Gate '%s' alignment timeout (%.0fs) — handing off to approach (Hdg %.1f deg, err %.1f deg, Roll %.1f deg, Alt %.0f m, Spd %.0f m/s).",
                    gate.name,
                    align_timeout_s,
                    att.heading,
                    hdg_err,
                    att.roll,
                    alt_m,
                    fl.speed,
                )
                return Ok(detail=f"Gate {gate.name} timeout handoff (Alt {alt_m:.0f} m)")

            if (now - last_debug) >= 2.0:
                log.debug(
                    "Gate '%s': Hdg %.1f/%03.0f (err %.1f) | Roll %+.1f | Alt %.0f/%.0f m | Spd %.0f m/s",
                    gate.name,
                    att.heading,
                    gate.heading_deg,
                    hdg_err,
                    att.roll,
                    alt_m,
                    gate.alt_m,
                    fl.speed,
                )
                last_debug = now

            time.sleep(0.15)
    except KeyboardInterrupt:
        log.abort("KeyboardInterrupt — releasing aircraft autopilot.")
        disarm_aircraft(ctx, cut_throttle=True)
        raise
    finally:
        if airbrakes_deployed:
            _set_airbrakes(ctx.vessel, False)
            airbrakes_deployed = False
        warp.stop(ctx)


def _match_runway(
    runways: list[str],
    query: str,
    current_hdg: float,
    prefer_end: str | None = None,
) -> str | None:
    q = query.strip().lower()
    exact = [r for r in runways if r.lower() == q]
    if exact:
        return exact[0]
    matches = [r for r in runways if q in r.lower()]
    if not matches:
        return None
    if len(matches) == 1:
        return matches[0]
    # Prefer explicit runway end ("09"/"27"/"18"/"36") when provided, else match current heading.
    hdg = current_hdg % 360.0
    if prefer_end:
        preferred_suffix = prefer_end.strip().lower()
    elif any("18" in r or "36" in r for r in matches):
        preferred_suffix = "18" if 90.0 <= hdg < 270.0 else "36"
    else:
        preferred_suffix = "09" if 0.0 <= hdg < 180.0 else "27"
    for r in matches:
        if preferred_suffix in r.lower():
            return r
    return matches[0]


def autoland_runway(
    ctx: FlightContext,
    runway_query: str,
    *,
    prefer_end: str | None = None,
    glideslope_deg: float = 3.0,
    approach_speed_ms: float = 65.0,
    touchdown_speed_ms: float = 48.0,
    gear_deploy_km: float = 6.0,
    gear_max_speed_ms: float = 120.0,
    reverse_thrust: bool = True,
    stop_speed_ms: float = 1.0,
    pid_config: AircraftPidConfig | None = None,
    authority_schedule: AuthoritySchedule | None = None,
    pitch_up_limit: float | None = None,
    pitch_down_limit: float | None = None,
    roll_limit: float | None = None,
    approach_roll_limit: float | None = None,
    progressive_brakes: tuple[float, float] | None = None,
    drag_chute_parts: tuple[str, ...] | None = None,
    max_warp: int = 2,
    user_warp: bool = False,
    dry_run: bool = False,
    wait_fn: Callable[[str], None] | None = None,
) -> Outcome:
    """Autoland on a MechJeb runway matching `runway_query` with automatic gear deploy, reverse thrust, and T/SAS takeover."""
    ctx.require_flight(require_mechjeb=True)
    ctx.wait_for_comms()

    v = ctx.vessel
    srf_frame = v.orbit.body.reference_frame
    att = v.flight()
    approach = ctx.mj.aircraft_approach

    available = list(approach.runways)
    log.info("MechJeb runways on %s: %s", v.orbit.body.name, ", ".join(available) or "(none)")
    matched = _match_runway(available, runway_query, att.heading, prefer_end=prefer_end)
    if matched is None:
        return Failed(reason=f"No MechJeb runway matching '{runway_query}'. Available: {available}")

    try:
        init_dist_m = float(getattr(approach, "distance_to_runway", 0.0) or 0.0)
    except Exception:
        init_dist_m = 0.0
    eta_suffix = f" | ETA ~{_format_eta(init_dist_m / max(approach_speed_ms, 1.0))}" if init_dist_m > 1.0 else ""
    log.info(
        "Autoland -> '%s' (query='%s', prefer_end=%s) | glideslope=%.1f deg | Vapp=%.0f m/s | Vtd=%.0f m/s | reverse=%s%s",
        matched,
        runway_query,
        prefer_end or "auto",
        glideslope_deg,
        approach_speed_ms,
        touchdown_speed_ms,
        reverse_thrust,
        eta_suffix,
    )

    if dry_run:
        log.info("Dry-run complete (not starting autoland).")
        return Ok(detail=f"dry-run ({matched})")

    initial_parts = len(v.parts.all)
    touched_down = False

    def _check_part_loss(vessel) -> Failed | None:
        cur_parts = len(vessel.parts.all)
        if cur_parts < initial_parts:
            warp.stop(ctx)
            disarm_aircraft(ctx, cut_throttle=True)
            try:
                vessel.control.thrust_reversers = False
                vessel.control.brakes = True
            except Exception:
                pass
            msg = f"Part loss during autoland at '{matched}' ({initial_parts} -> {cur_parts} parts)."
            log.error("%s", msg)
            record_event(
                ctx,
                "rollout" if touched_down else "approach",
                f"Part Loss ({initial_parts}->{cur_parts})",
                kind="aircraft",
                category="behavior",
                srf_frame=srf_frame,
            )
            return Failed(reason=msg)
        return None

    eff_approach_roll: float | None = None
    if roll_limit is not None:
        if approach_roll_limit is not None:
            eff_approach_roll = max(float(roll_limit), float(approach_roll_limit))
        elif float(roll_limit) < 20.0:
            eff_approach_roll = max(22.0, float(roll_limit))
        else:
            eff_approach_roll = float(roll_limit)
    elif approach_roll_limit is not None:
        eff_approach_roll = float(approach_roll_limit)

    active_roll_limit: float | None = None

    def _sync_roll_limit(state_str: str, d_m: float, *, force: bool = False) -> None:
        nonlocal active_roll_limit
        if roll_limit is None and eff_approach_roll is None:
            return
        sl = state_str.strip().lower()
        in_final_state = ("touchdown" in sl) or ("flare" in sl) or ("rolling out" in sl)
        final_phase = in_final_state or (d_m > 0.0 and d_m <= 5500.0)
        target_roll = float(roll_limit) if (final_phase and roll_limit is not None) else eff_approach_roll
        if target_roll is None:
            return
        if force or active_roll_limit is None or abs(target_roll - active_roll_limit) > 0.1:
            ap = ctx.mj.aircraft_autopilot
            ap.roll_limit = target_roll
            ap.bank_angle = min(target_roll, 45.0)
            if active_roll_limit is not None and abs(target_roll - active_roll_limit) > 0.1:
                log.info(
                    "Autoland bank limit: %.0f deg -> %.0f deg (state='%s', dist %.2f km).",
                    active_roll_limit,
                    target_roll,
                    state_str.strip() or "?",
                    d_m / 1000.0,
                )
            active_roll_limit = target_roll

    def _engage_approach() -> None:
        ctrl = ctx.vessel.control
        ctrl.sas = False
        ctrl.abort = False
        _clear_aircraft_thrust_limiters(ctx)
        set_smart_ass(ctx, "off")
        ctx.mj.aircraft_autopilot.enabled = False
        approach.runway = matched
        approach.glideslope = glideslope_deg
        approach.approach_speed = approach_speed_ms
        approach.touchdown_speed = touchdown_speed_ms
        approach.brake_as_soon_as_landed = True
        approach.engage_reverse_if_available = reverse_thrust
        approach.autoland()
        # MechJebModuleSpaceplaneAutopilot drives AircraftAutopilot underneath; apply PIDs & clamps after enable.
        apply_aircraft_pid(ctx, pid_config)
        ap = ctx.mj.aircraft_autopilot
        if pitch_up_limit is not None:
            ap.pitch_up_limit = float(pitch_up_limit)
        if pitch_down_limit is not None:
            ap.pitch_down_limit = float(pitch_down_limit)
        try:
            cur_d = float(getattr(approach, "distance_to_runway", 0.0) or 0.0)
        except Exception:
            cur_d = 0.0
        cur_state = str(getattr(approach, "state", "") or "")
        _sync_roll_limit(cur_state, cur_d, force=True)
        # Allow one physics tick for kRPC Control/MechJeb getters to refresh before takeover polling.
        time.sleep(0.1)

    _engage_approach()

    auth_sched = DynamicAuthorityScheduler(authority_schedule)
    warp_gov = AeroWarpGovernor(
        max_warp=min(4, max(1, max_warp)),
        max_roll_deg=5.0,
        max_vs_ms=12.0,
        min_agl_m=180.0,
        tiered=False,
        auto_ramp=not user_warp,
        label="approach",
    )

    rwy_short = _short_runway_label(matched)
    gear_deployed = bool(v.control.gear)
    airbrakes_deployed = False
    flare_recorded = False
    last_brake_pct: float | None = None
    last_state = ""
    last_debug = 0.0
    gear_deploy_m = gear_deploy_km * 1000.0

    record_sample(ctx, "approach", kind="aircraft", force=True, srf_frame=srf_frame)

    try:
        while True:
            if check_pilot_takeover(ctx, expect_approach=not touched_down, wait_fn=wait_fn):
                warp_gov.force_drop(ctx, reason="pilot takeover")
                if airbrakes_deployed and not touched_down:
                    _set_airbrakes(ctx.vessel, False)
                    airbrakes_deployed = False
                v = ctx.vessel
                if (loss := _check_part_loss(v)) is not None:
                    return loss
                fl = v.flight(srf_frame)
                sit = v.situation.name
                if sit == "splashed":
                    disarm_aircraft(ctx, cut_throttle=True)
                    v.control.thrust_reversers = False
                    return Failed(reason=f"Aircraft splashed down during manual takeover near '{matched}'.")
                if sit == "landed":
                    disarm_aircraft(ctx, cut_throttle=True)
                    v.control.thrust_reversers = False
                    v.control.brakes = True
                    touched_down = True
                    if fl.horizontal_speed < stop_speed_ms:
                        if (loss := _check_part_loss(v)) is not None:
                            return loss
                        auth_sched.restore(v, only_if_landed=True)
                        clear_guidance_status()
                        record_sample(ctx, "rollout", kind="aircraft", force=True, srf_frame=srf_frame)
                        record_event(ctx, "rollout", "Full Stop", kind="aircraft", srf_frame=srf_frame)
                        log.safe("Landed and stopped at '%s' after pilot takeover.", matched)
                        return Ok(detail=f"Stopped on {matched} (manual takeover)")
                    v.control.sas = False
                    v.control.abort = False
                    time.sleep(0.1)
                    log.info(
                        "Landed after pilot takeover (Hspd %.1f m/s) — holding brakes until full stop.",
                        fl.horizontal_speed,
                    )
                    continue
                _engage_approach()
                log.prompt("Resuming automated approach -> '%s'.", matched)
                continue

            v = ctx.vessel
            if (loss := _check_part_loss(v)) is not None:
                return loss
            fl = v.flight(srf_frame)
            att = v.flight()
            sit = v.situation.name
            dist_m = float(approach.distance_to_runway)
            state = str(approach.state)
            agl_m = fl.surface_altitude
            now = time.monotonic()

            if not touched_down and sit == "flying":
                auth_sched.tick(v, fl, now=now)

            if state != last_state:
                log.info(
                    "Approach [%s]: Dist %.2f km | AGL %.0f m | Spd %.0f m/s | VS %+.1f m/s",
                    state,
                    dist_m / 1000.0,
                    agl_m,
                    fl.speed,
                    fl.vertical_speed,
                )
                if not flare_recorded and "flaring" in state.lower():
                    flare_recorded = True
                    record_event(ctx, "approach", "Flare", kind="aircraft", category="behavior", srf_frame=srf_frame)
                last_state = state
                last_debug = now
            elif (now - last_debug) >= 2.0:
                log.debug(
                    "Approach [%s]: Dist %.2f km | AGL %.0f m | Hspd %.1f m/s | VS %+.1f m/s | Gear=%s | %dx | %s",
                    state,
                    dist_m / 1000.0,
                    agl_m,
                    fl.horizontal_speed,
                    fl.vertical_speed,
                    v.control.gear,
                    warp_gov.current_warp,
                    sit,
                )
                last_debug = now

            record_sample(ctx, "rollout" if touched_down else "approach", kind="aircraft", srf_frame=srf_frame)

            in_gear_window = (not gear_deployed) and ((gear_deploy_m - 600.0) <= dist_m <= (gear_deploy_m + 800.0))
            if not gear_deployed and sit == "flying":
                if (dist_m < gear_deploy_m and fl.speed < gear_max_speed_ms) or agl_m < 150.0:
                    warp_gov.force_drop(ctx, reason="gear deploy", now=now)
                    v.control.gear = True
                    gear_deployed = True
                    record_event(ctx, "approach", "Gear Down", kind="aircraft", srf_frame=srf_frame)
                    log.info(
                        "Landing gear deployed (dist %.2f km | AGL %.0f m | Spd %.0f m/s).",
                        dist_m / 1000.0,
                        agl_m,
                        fl.speed,
                    )

            if sit == "landed":
                if not touched_down:
                    warp_gov.force_drop(ctx, reason="touchdown", now=now)
                    touched_down = True
                    airbrakes_deployed = False
                    drag_chutes = _deploy_drag_chutes(v, part_names=drag_chute_parts)
                    if drag_chutes > 0:
                        record_event(
                            ctx,
                            "rollout",
                            f"Drag Chutes Deployed ({drag_chutes})",
                            kind="aircraft",
                            srf_frame=srf_frame,
                        )
                    play_jingle("touchdown")
                    record_sample(ctx, "rollout", kind="aircraft", force=True, srf_frame=srf_frame)
                    record_event(ctx, "rollout", "Touchdown", kind="aircraft", srf_frame=srf_frame)
                    log.info(
                        "Touchdown at '%s' (Hspd %.1f m/s | lat=%+.3f lon=%+.3f) — braking to stop.",
                        matched,
                        fl.horizontal_speed,
                        fl.latitude,
                        fl.longitude,
                    )
                if progressive_brakes is not None:
                    b_min, b_max = float(progressive_brakes[0]), float(progressive_brakes[1])
                    wow = max(0.0, min(1.0, 1.0 - (fl.horizontal_speed / max(float(touchdown_speed_ms), 1.0)) ** 2))
                    target_brake_pct = b_min + (b_max - b_min) * wow
                    if last_brake_pct is None or abs(target_brake_pct - last_brake_pct) >= 4.0:
                        updated_wh = _apply_rear_brakes(v, target_brake_pct)
                        last_brake_pct = target_brake_pct
                        log.debug(
                            "Progressive rollout brakes: Hspd %.1f m/s (WoW %.0f%%) -> rear %.0f%% (%d wheel(s)).",
                            fl.horizontal_speed,
                            wow * 100.0,
                            target_brake_pct,
                            updated_wh,
                        )
                publish_guidance_status(f"{rwy_short} Rollout", warp_ok=False, warp_reason="Rollout", max_warp=1)
                if fl.horizontal_speed < stop_speed_ms:
                    time.sleep(0.5)
                    v_stop = ctx.vessel
                    if (loss := _check_part_loss(v_stop)) is not None:
                        return loss
                    fl = v_stop.flight(srf_frame)
                    if v_stop.situation.name == "landed" and fl.horizontal_speed < stop_speed_ms:
                        disarm_aircraft(ctx, cut_throttle=True)
                        v_stop.control.thrust_reversers = False
                        v_stop.control.brakes = True
                        auth_sched.restore(v_stop, only_if_landed=True)
                        clear_guidance_status()
                        record_sample(ctx, "rollout", kind="aircraft", force=True, srf_frame=srf_frame)
                        record_event(ctx, "rollout", "Full Stop", kind="aircraft", srf_frame=srf_frame)
                        log.safe(
                            "Full stop on '%s' (lat=%+.3f lon=%+.3f, parts=%d).",
                            matched,
                            fl.latitude,
                            fl.longitude,
                            len(v_stop.parts.all),
                        )
                        return Ok(detail=f"Stopped on {matched}")
            elif sit == "splashed":
                disarm_aircraft(ctx, cut_throttle=True)
                v.control.thrust_reversers = False
                return Failed(reason=f"Aircraft splashed down during approach to '{matched}'.")
            else:
                _sync_roll_limit(state, dist_m)
                state_clean = state.strip()
                state_l = state_clean.lower()
                in_flare_or_rollout = (
                    state_clean in ("Flaring", "Rolling out")
                    or ("flare" in state_l)
                    or ("roll" in state_l)
                )
                if not touched_down and sit == "flying" and agl_m > 100.0 and not in_flare_or_rollout:
                    if not airbrakes_deployed and fl.speed > approach_speed_ms + 25.0:
                        if _set_airbrakes(v, True) > 0:
                            airbrakes_deployed = True
                            log.info(
                                "Hot approach (%.0f m/s > %.0f + 25 m/s) — deployed airbrakes.",
                                fl.speed,
                                approach_speed_ms,
                            )
                    elif airbrakes_deployed and fl.speed <= approach_speed_ms + 10.0:
                        _set_airbrakes(v, False)
                        airbrakes_deployed = False
                        log.info(
                            "Approach speed settled (%.0f m/s <= %.0f + 10 m/s) — retracted airbrakes.",
                            fl.speed,
                            approach_speed_ms,
                        )
                elif airbrakes_deployed:
                    _set_airbrakes(v, False)
                    airbrakes_deployed = False
                    log.info("Retracted airbrakes before flare/touchdown.")

                straight_outer = dist_m > 4000.0 and abs(att.roll) < 5.0 and agl_m >= 300.0
                state_ok = (
                    ("proceeding" in state_l or "glideslope" in state_l)
                    and (("initial" not in state_l) or straight_outer)
                    and not in_flare_or_rollout
                )
                allow_approach_warp = (
                    not touched_down
                    and sit == "flying"
                    and dist_m >= 2200.0
                    and agl_m >= 180.0
                    and not in_gear_window
                    and state_ok
                )
                approach_warp_cap = min(4, max(1, max_warp)) if straight_outer else min(2, max(1, max_warp))
                if in_gear_window:
                    lock_reason = "Gear deploy window"
                elif dist_m < 2200.0:
                    lock_reason = "Final approach"
                elif agl_m < 180.0:
                    lock_reason = "Low height (<180 m)"
                elif "flare" in state_l:
                    lock_reason = "Flaring"
                elif "roll" in state_l:
                    lock_reason = "Rollout"
                else:
                    lock_reason = "Approach transition"
                warp_gov.update(
                    ctx,
                    roll_deg=att.roll,
                    pitch_deg=att.pitch,
                    vs_ms=fl.vertical_speed,
                    agl_m=agl_m,
                    allow_warp=allow_approach_warp,
                    max_warp_cap=approach_warp_cap,
                    phase_lock_reason=lock_reason,
                    now=now,
                )
                approach_phase = (
                    f"{rwy_short} Flaring" if "flare" in state_l else f"{rwy_short} Final Approach"
                )
                publish_guidance_status(
                    approach_phase,
                    warp_ok=warp_gov.warp_ok,
                    warp_reason=warp_gov.warp_reason,
                    max_warp=warp_gov.max_warp,
                )

            time.sleep(0.15)
    except KeyboardInterrupt:
        log.abort("KeyboardInterrupt — aborting aircraft autoland.")
        disarm_aircraft(ctx, cut_throttle=True)
        try:
            ctx.vessel.control.thrust_reversers = False
        except Exception:
            pass
        raise
    finally:
        if airbrakes_deployed and not touched_down:
            _set_airbrakes(ctx.vessel, False)
            airbrakes_deployed = False
        warp.stop(ctx)
