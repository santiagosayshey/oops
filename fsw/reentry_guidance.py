"""Pure-Python closed-loop atmospheric reentry guidance, airbrake gating, and chute warp selection."""

from __future__ import annotations

from dataclasses import dataclass
import math

from .geo import wrap_deg

Vec3 = tuple[float, float, float]


@dataclass(frozen=True)
class ReentryGuidanceConfig:
    """Tunable thresholds and limits for closed-loop Kerbin atmospheric reentry guidance."""

    target_lat_deg: float = -0.05
    target_lon_deg: float = -74.6
    filter_alpha: float = 0.25
    max_stale_s: float = 5.0
    aero_max_alt_km: float = 55.0
    aero_min_alt_km: float = 6.0
    max_offset_deg: float = 15.0
    kp_pitch_deg_per_deg: float = 15.0
    kp_yaw_deg_per_deg: float = 15.0
    lift_sign: float = 1.0
    deadband_deg: float = 0.02
    max_slew_deg_per_s: float = 8.0
    max_guidance_err_deg: float = 30.0
    airbrake_deploy_err_deg: float = 0.05
    airbrake_stow_err_deg: float = 0.0
    airbrake_max_mach: float = 2.0
    airbrake_max_skin_k: float = 1050.0
    propulsive_trim_max_alt_km: float = 12.0
    propulsive_trim_min_alt_km: float = 8.0
    propulsive_trim_start_err_deg: float = 0.20
    propulsive_trim_stop_err_deg: float = 0.10
    propulsive_trim_max_dv_ms: float = 0.0
    propulsive_trim_min_throttle: float = 0.05
    propulsive_trim_full_err_deg: float = 0.60
    propulsive_trim_dv_taper_ms: float = 4.0
    propulsive_trim_horizon_s: float = 1.0
    chute_arm_alt_km: float = 4.8
    chute_arm_max_speed_ms: float = 250.0
    max_warp_skin_temp_k: float = 900.0
    atmo_depth_km: float = 70.0
    surface_pressure_atm: float = 1.0
    dense_atmo_pressure_atm: float = 1.5
    dense_atmo_warp_alt_frac: float = 0.85


@dataclass(frozen=True)
class ReentryTelemetry:
    """Instantaneous telemetry sample fed into `ReentryGuidanceController.step()`."""

    alt_km: float
    speed_ms: float
    mach: float
    max_skin_temp_k: float
    impact_lat_deg: float | None = None
    impact_lon_deg: float | None = None
    has_control_link: bool = True
    signal_strength: float | None = None
    crew_count: int = 0
    has_engines_and_fuel: bool = False
    dt_s: float = 0.25
    trim_dv_delta_ms: float = 0.0
    attitude_aligned: bool = True
    max_accel_ms2: float | None = None


@dataclass(frozen=True)
class ReentryCommand:
    """Deterministic control outputs produced by one `ReentryGuidanceController.step()` tick."""

    mode: str
    attitude_mode: str
    pitch_offset_deg: float
    yaw_offset_deg: float
    deploy_airbrakes: bool
    throttle: float
    activate_engines: bool
    shutdown_engines: bool
    arm_chutes: bool
    max_physics_warp: int
    err_east_deg: float | None
    err_north_deg: float | None
    trim_dv_used_ms: float


def _v_dot(a: Vec3, b: Vec3) -> float:
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def _v_cross(a: Vec3, b: Vec3) -> Vec3:
    return (
        a[1] * b[2] - a[2] * b[1],
        a[2] * b[0] - a[0] * b[2],
        a[0] * b[1] - a[1] * b[0],
    )


def _v_norm(a: Vec3) -> float:
    return math.sqrt(a[0] * a[0] + a[1] * a[1] + a[2] * a[2])


def _v_unit(a: Vec3, fallback: Vec3 = (0.0, 1.0, 0.0)) -> Vec3:
    n = _v_norm(a)
    if n <= 1e-12:
        return fallback
    return (a[0] / n, a[1] / n, a[2] / n)


def filter_impact_error(
    prev_east_deg: float | None,
    prev_north_deg: float | None,
    impact_lat_deg: float,
    impact_lon_deg: float,
    target_lat_deg: float,
    target_lon_deg: float,
    *,
    alpha: float = 0.25,
) -> tuple[float, float]:
    """Low-pass filter live Trajectories impact error `(err_east_deg, err_north_deg)` with longitude wraparound."""
    a = max(0.0, min(1.0, float(alpha)))
    raw_east = wrap_deg(float(impact_lon_deg) - float(target_lon_deg))
    raw_north = float(impact_lat_deg) - float(target_lat_deg)
    if prev_east_deg is None or prev_north_deg is None:
        return (raw_east, raw_north)
    delta_e = wrap_deg(raw_east - float(prev_east_deg))
    filt_east = wrap_deg(float(prev_east_deg) + a * delta_e)
    filt_north = float(prev_north_deg) + a * (raw_north - float(prev_north_deg))
    return (filt_east, filt_north)


def compute_aero_offsets(
    err_east_deg: float | None,
    err_north_deg: float | None,
    *,
    kp_pitch: float = 15.0,
    kp_yaw: float = 15.0,
    max_offset_deg: float = 15.0,
    lift_sign: float = 1.0,
    deadband_deg: float = 0.02,
    max_guidance_err_deg: float = 30.0,
) -> tuple[float, float]:
    """Compute bidirectional off-retrograde `(pitch_deg, yaw_deg)` clamped within a 3D `<= max_offset_deg` cone.

    For `lift_sign=+1.0` (tail-first cylindrical boosters with stock `BodyLift`), positive `err_east_deg`
    (east overshoot) commands positive nose-up pitch offset to generate downward body lift and shorten
    range, and positive `err_north_deg` (north error) commands positive yaw offset toward north to push
    the impact south — matching `fsw.booster.compute_tail_first_aero_direction`.
    For `lift_sign=-1.0` (bottom-first capsules with `ModuleLiftingSurface` `CapsuleBottom`), signs invert.
    """
    if err_east_deg is None or err_north_deg is None:
        return (0.0, 0.0)
    err_e = float(err_east_deg)
    err_n = float(err_north_deg)
    if not (math.isfinite(err_e) and math.isfinite(err_n)):
        return (0.0, 0.0)
    if math.hypot(err_e, err_n) > float(max_guidance_err_deg):
        return (0.0, 0.0)

    db = max(0.0, float(deadband_deg))
    eff_e = 0.0 if abs(err_e) <= db else math.copysign(abs(err_e) - db, err_e)
    eff_n = 0.0 if abs(err_n) <= db else math.copysign(abs(err_n) - db, err_n)

    sign = 1.0 if float(lift_sign) >= 0.0 else -1.0
    pitch = sign * float(kp_pitch) * eff_e
    yaw = sign * float(kp_yaw) * eff_n

    lim = max(0.0, float(max_offset_deg))
    mag = math.hypot(pitch, yaw)
    if mag > lim and mag > 1e-9:
        scale = lim / mag
        pitch *= scale
        yaw *= scale
    return (pitch, yaw)


def retrograde_surface_attitude(
    r_bf: Vec3,
    v_bf: Vec3,
    pitch_offset_deg: float = 0.0,
    yaw_offset_deg: float = 0.0,
) -> tuple[float, float]:
    """Convert body-frame `(r_bf, v_bf)` and off-retrograde `(pitch, yaw)` offsets to `(heading_deg, pitch_deg)`.

    Uses KSP's left-handed `body.reference_frame` (`+X=0E, +Y=North, +Z=90E`):
    - `+pitch_offset_deg` tilts nose skyward (higher `surface_pitch`) in the vertical plane of `-v_bf`.
    - `+yaw_offset_deg` tilts nose clockwise/starboard around `u_up` (toward North when facing West `270 deg`).
    Exact 3D rotation preserves the `hypot(pitch_offset_deg, yaw_offset_deg)` cone angle at any descent steepness.
    """
    u_up = _v_unit(r_bf, fallback=(1.0, 0.0, 0.0))
    pole_proj = (
        -u_up[1] * u_up[0],
        1.0 - u_up[1] * u_up[1],
        -u_up[1] * u_up[2],
    )
    u_north = _v_unit(pole_proj, fallback=(0.0, 0.0, 1.0))
    u_east = _v_unit(_v_cross(u_up, u_north), fallback=(0.0, 0.0, 1.0))

    v_mag = _v_norm(v_bf)
    if v_mag <= 1e-3:
        return (270.0, 90.0)
    u_retro = (-v_bf[0] / v_mag, -v_bf[1] / v_mag, -v_bf[2] / v_mag)

    # Local retrograde frame: u_retro (forward), u_starboard (right/north when facing west), u_pitch_up (skyward).
    starboard_raw = _v_cross(u_up, u_retro)
    if _v_norm(starboard_raw) <= 1e-6:
        u_starboard = u_north
    else:
        u_starboard = _v_unit(starboard_raw)
    u_pitch_up = _v_unit(_v_cross(u_retro, u_starboard), fallback=u_up)

    p_deg = float(pitch_offset_deg)
    y_deg = float(yaw_offset_deg)
    theta_deg = math.hypot(p_deg, y_deg)
    if theta_deg <= 1e-6:
        cmd_dir = u_retro
    else:
        rad = math.radians(theta_deg)
        c = math.cos(rad)
        s = math.sin(rad)
        wp = p_deg / theta_deg
        wy = y_deg / theta_deg
        perp = (
            wp * u_pitch_up[0] + wy * u_starboard[0],
            wp * u_pitch_up[1] + wy * u_starboard[1],
            wp * u_pitch_up[2] + wy * u_starboard[2],
        )
        cmd_dir = _v_unit(
            (
                c * u_retro[0] + s * perp[0],
                c * u_retro[1] + s * perp[1],
                c * u_retro[2] + s * perp[2],
            ),
            fallback=u_retro,
        )

    d_up = max(-1.0, min(1.0, _v_dot(cmd_dir, u_up)))
    d_north = _v_dot(cmd_dir, u_north)
    d_east = _v_dot(cmd_dir, u_east)
    horiz = math.hypot(d_north, d_east)
    pitch_deg = math.degrees(math.atan2(d_up, horiz))
    if horiz <= 1e-6:
        r_north = _v_dot(u_retro, u_north)
        r_east = _v_dot(u_retro, u_east)
        heading_deg = math.degrees(math.atan2(r_east, r_north)) % 360.0 if math.hypot(r_north, r_east) > 1e-6 else 270.0
    else:
        heading_deg = math.degrees(math.atan2(d_east, d_north)) % 360.0
    return (heading_deg, max(-89.0, min(89.0, pitch_deg)))


def should_deploy_airbrakes(
    err_east_deg: float | None,
    mach: float,
    max_skin_temp_k: float,
    *,
    currently_deployed: bool = False,
    deploy_err_deg: float = 0.05,
    stow_err_deg: float = 0.0,
    max_mach: float = 2.0,
    max_skin_k: float = 1050.0,
) -> bool:
    """Return True when `airbrake1` surfaces should deploy (east overshoot + safe Mach & skin temp gates)."""
    if err_east_deg is None or not math.isfinite(float(err_east_deg)):
        return False
    if float(mach) >= float(max_mach) or float(max_skin_temp_k) >= float(max_skin_k):
        return False
    err_e = float(err_east_deg)
    if currently_deployed:
        return err_e > float(stow_err_deg)
    return err_e > float(deploy_err_deg)


def should_arm_drogue_chutes(
    *,
    alt_km: float,
    radar_m: float,
    speed_ms: float,
    entry_arm_alt_km: float = 5.0,
    max_speed_ms: float = 350.0,
    fallback_radar_m: float = 3500.0,
    fallback_max_speed_ms: float = 450.0,
) -> bool:
    """Gate drogue parachute arming subsonically (<= 350 m/s) with a low-altitude heavy-booster fallback."""
    if float(alt_km) <= float(entry_arm_alt_km) and float(speed_ms) <= float(max_speed_ms):
        return True
    return float(radar_m) <= float(fallback_radar_m) and float(speed_ms) <= float(fallback_max_speed_ms)


def should_arm_main_chutes(
    *,
    has_drogues: bool,
    drogues_armed: bool,
    alt_km: float,
    radar_m: float,
    speed_ms: float,
    entry_arm_alt_km: float,
    entry_arm_max_speed_ms: float,
    main_arm_alt_km: float = 2.0,
    main_arm_max_speed_ms: float = 75.0,
    fallback_radar_m: float = 1500.0,
    fallback_max_speed_ms: float | None = None,
) -> bool:
    """Gate main parachute arming: immediate on main-only craft, staggered after drogue braking on mixed craft."""
    if not has_drogues:
        return float(alt_km) <= float(entry_arm_alt_km) and float(speed_ms) < float(entry_arm_max_speed_ms)

    eff_main_alt_km = min(float(main_arm_alt_km), float(entry_arm_alt_km))
    if drogues_armed and float(alt_km) <= eff_main_alt_km and float(speed_ms) <= float(main_arm_max_speed_ms):
        return True
    eff_fallback_speed = (
        max(260.0, float(entry_arm_max_speed_ms))
        if fallback_max_speed_ms is None
        else float(fallback_max_speed_ms)
    )
    # Safety floor so a heavy craft or thin-atmo entry whose drogues plateau above main_arm_max_speed_ms still opens mains.
    return float(radar_m) <= float(fallback_radar_m) and float(speed_ms) < eff_fallback_speed


def should_hold_1x_thermal_warp(
    *,
    alt_km: float,
    atmo_depth_km: float,
    max_skin_temp_k: float,
    surface_pressure_atm: float = 1.0,
    max_warp_skin_temp_k: float = 900.0,
    dense_atmo_pressure_atm: float = 1.5,
    dense_atmo_alt_frac: float = 0.85,
) -> bool:
    """Return True when reentry physics warp must drop to 1x for heating (> 900 K) or dense-atmo entry."""
    if float(max_skin_temp_k) > float(max_warp_skin_temp_k):
        return True
    return (
        float(surface_pressure_atm) > float(dense_atmo_pressure_atm)
        and float(atmo_depth_km) > 0.0
        and float(alt_km) < float(dense_atmo_alt_frac) * float(atmo_depth_km)
    )


def select_chute_physics_warp(
    *,
    any_semi: bool,
    all_full: bool,
    vspd_ms: float,
    radar_m: float,
    eta_ground_s: float,
    next_semi_deploy_alt_m: float,
    time_since_semi_s: float,
    time_since_full_s: float,
    legs_pending: bool = False,
    time_since_legs_s: float = 999.0,
    mains_pending: bool = False,
    awaiting_main_deploy: bool = False,
    alt_km: float | None = None,
    any_drogue_semi: bool | None = None,
    all_drogues_full: bool = False,
    drogue_deploy_alt_m: float | None = None,
    main_deploy_alt_m: float | None = None,
    main_arm_alt_km: float = 2.0,
    main_fallback_radar_m: float = 1500.0,
    semi_settle_s: float = 3.0,
    full_settle_s: float = 9.0,
) -> int:
    """Select phased KSP physics-warp factor (`0`=1x, `1`=2x, `2`=3x, `3`=4x) under parachutes.

    Phased schedule:
    - Semi-deployed drogues (mains pending): 3x (`2`) until approaching drogue full deploy
      (`drogue_deploy_alt_m + max(250 m, 4 s)`), then 1x (`0`) through full inflation (`full_settle_s`).
    - Fully deployed drogues (mains pending, settled): 4x (`3`) until approaching main arm /
      drogue cut (`alt_km <= main_arm_alt_km + 0.15` or `radar_m <= main_fallback_radar_m + 150`),
      then 1x (`0`) through main arm, pop-out, and drogue cut (`awaiting_main_deploy` / `semi_settle_s`).
    - Semi-deployed mains (settled past pop-out): 4x (`3`) until approaching main full deploy
      (`main_deploy_alt_m + max(250 m, 4 s)`), then 1x (`0`) through full inflation (`full_settle_s`).
    - Fully deployed mains (settled): 4x (`3`) until `<= 5 s` before touchdown
      (`radar_m <= max(35 m, 5 * |vspd|)`), then 1x (`0`) for touchdown.
    """
    if awaiting_main_deploy:
        return 0
    radar = float(radar_m)
    down_spd = max(0.0, -float(vspd_ms))
    touchdown_drop_m = max(35.0, 5.0 * abs(float(vspd_ms)))
    if radar <= touchdown_drop_m or float(eta_ground_s) <= 5.0:
        return 0
    if legs_pending and radar <= 1800.0:
        return 0
    if float(time_since_legs_s) < 3.0:
        return 0

    alt_km_eff = (radar / 1000.0) if alt_km is None else float(alt_km)
    eff_drogue_alt = (
        float(drogue_deploy_alt_m)
        if drogue_deploy_alt_m is not None
        else (float(next_semi_deploy_alt_m) if float(next_semi_deploy_alt_m) > 0.0 else 2500.0)
    )
    eff_main_alt = (
        float(main_deploy_alt_m)
        if main_deploy_alt_m is not None
        else (float(next_semi_deploy_alt_m) if float(next_semi_deploy_alt_m) > 0.0 else 1000.0)
    )
    inflate_lead_m = max(250.0, 4.0 * down_spd)
    semi_settled = float(time_since_semi_s) >= float(semi_settle_s)
    full_settled = float(time_since_full_s) >= float(full_settle_s)

    if mains_pending:
        if any_semi or any_drogue_semi is True:
            if semi_settled and full_settled and radar > (eff_drogue_alt + inflate_lead_m):
                return 2
            return 0
        if all_drogues_full or all_full:
            approaching_main_arm = (
                alt_km_eff <= (float(main_arm_alt_km) + 0.15)
                or radar <= (float(main_fallback_radar_m) + 150.0)
            )
            if full_settled and not approaching_main_arm:
                return 3
            return 0
        return 0

    if any_semi:
        if any_drogue_semi is True:
            if semi_settled and full_settled and radar > (eff_drogue_alt + inflate_lead_m):
                return 2
            return 0
        if semi_settled and full_settled and radar > (eff_main_alt + inflate_lead_m):
            return 3
        return 0

    if all_full:
        if full_settled:
            return 3
        return 0

    return 0


def _slew_clamp(current: float, target: float, max_step: float) -> float:
    if max_step <= 0.0:
        return target
    delta = target - current
    if abs(delta) <= max_step:
        return target
    return current + math.copysign(max_step, delta)


def _compute_trim_throttle(
    err_east_deg: float,
    remaining_dv_ms: float,
    *,
    stop_err_deg: float,
    full_err_deg: float,
    min_throttle: float,
    max_dv_ms: float,
    dv_taper_ms: float,
    horizon_s: float,
    dt_s: float,
    max_accel_ms2: float | None = None,
) -> float:
    """Compute smoothly tapered retrograde trim throttle respecting error, dV budget, and acceleration."""
    if remaining_dv_ms <= 0.0:
        return 0.0
    err_span = max(1e-3, float(full_err_deg) - float(stop_err_deg))
    err_thr = max(0.0, min(1.0, (float(err_east_deg) - float(stop_err_deg)) / err_span))

    taper_dv = max(1.0, min(float(dv_taper_ms), 0.5 * float(max_dv_ms)))
    budget_thr = min(1.0, math.sqrt(max(0.0, float(remaining_dv_ms)) / taper_dv))

    thr = min(err_thr, budget_thr)
    floor = max(0.0, min(1.0, float(min_throttle)))

    if max_accel_ms2 is not None and math.isfinite(float(max_accel_ms2)) and float(max_accel_ms2) > 1e-3:
        eff_horizon_s = max(float(horizon_s), 2.5 * max(float(dt_s), 0.1))
        accel_thr = float(remaining_dv_ms) / (float(max_accel_ms2) * eff_horizon_s)
        thr = min(thr, accel_thr)
        tick_s = max(float(dt_s), 0.1)
        tick_cap_thr = float(remaining_dv_ms) / (float(max_accel_ms2) * tick_s)
        floor = min(floor, max(0.01, tick_cap_thr))

    return max(floor, min(1.0, thr))


class ReentryGuidanceController:
    """Stateful closed-loop atmospheric reentry guidance controller for boosters and capsules."""

    def __init__(self, config: ReentryGuidanceConfig | None = None) -> None:
        self.config = config or ReentryGuidanceConfig()
        self.filt_east_deg: float | None = None
        self.filt_north_deg: float | None = None
        self.stale_s: float = 0.0
        self.last_pitch_deg: float = 0.0
        self.last_yaw_deg: float = 0.0
        self.airbrakes_deployed: bool = False
        self.in_blackout: bool = False
        self.trim_active: bool = False
        self.trim_completed: bool = False
        self.trim_dv_used_ms: float = 0.0
        self.engines_activated: bool = False

    def _effective_error(self) -> tuple[float | None, float | None]:
        if self.filt_east_deg is None or self.filt_north_deg is None:
            return (None, None)
        if self.stale_s > self.config.max_stale_s:
            return (None, None)
        return (self.filt_east_deg, self.filt_north_deg)

    def _finish_trim(self) -> bool:
        """Stop an active propulsive trim burn and return True if engines must be shut down."""
        was_active = self.trim_active or self.engines_activated
        self.trim_active = False
        self.trim_completed = True
        self.engines_activated = False
        return was_active

    def _should_prearm_blackout(self, telem: ReentryTelemetry) -> bool:
        """Return True when an uncrewed craft has lost its real CommNet control link."""
        return telem.crew_count <= 0 and not telem.has_control_link

    def _blackout_cleared(self, telem: ReentryTelemetry) -> bool:
        """Return True when local crew control or the real CommNet control link is available."""
        return telem.crew_count > 0 or bool(telem.has_control_link)

    def step(self, telem: ReentryTelemetry) -> ReentryCommand:
        """Advance guidance one control tick and return the deterministic `ReentryCommand`."""
        cfg = self.config
        dt_s = max(0.0, float(telem.dt_s))

        if telem.impact_lat_deg is not None and telem.impact_lon_deg is not None:
            self.filt_east_deg, self.filt_north_deg = filter_impact_error(
                self.filt_east_deg,
                self.filt_north_deg,
                telem.impact_lat_deg,
                telem.impact_lon_deg,
                cfg.target_lat_deg,
                cfg.target_lon_deg,
                alpha=cfg.filter_alpha,
            )
            self.stale_s = 0.0
        elif self.filt_east_deg is not None:
            self.stale_s += dt_s

        if self.trim_active and telem.trim_dv_delta_ms > 0.0:
            self.trim_dv_used_ms += float(telem.trim_dv_delta_ms)

        err_e, err_n = self._effective_error()
        alt_km = float(telem.alt_km)
        speed_ms = float(telem.speed_ms)
        shutdown_now = False

        # 1. Exo-atmospheric coast above aero guidance ceiling (> 55 km).
        thermal_hold_1x = should_hold_1x_thermal_warp(
            alt_km=alt_km,
            atmo_depth_km=cfg.atmo_depth_km,
            max_skin_temp_k=telem.max_skin_temp_k,
            surface_pressure_atm=cfg.surface_pressure_atm,
            max_warp_skin_temp_k=cfg.max_warp_skin_temp_k,
            dense_atmo_pressure_atm=cfg.dense_atmo_pressure_atm,
            dense_atmo_alt_frac=cfg.dense_atmo_warp_alt_frac,
        )
        if alt_km > cfg.aero_max_alt_km:
            self.last_pitch_deg = 0.0
            self.last_yaw_deg = 0.0
            self.airbrakes_deployed = False
            self.in_blackout = False
            return ReentryCommand(
                mode="exo_coast",
                attitude_mode="sas_retrograde",
                pitch_offset_deg=0.0,
                yaw_offset_deg=0.0,
                deploy_airbrakes=False,
                throttle=0.0,
                activate_engines=False,
                shutdown_engines=False,
                arm_chutes=False,
                max_physics_warp=0 if thermal_hold_1x else 3,
                err_east_deg=err_e,
                err_north_deg=err_n,
                trim_dv_used_ms=self.trim_dv_used_ms,
            )

        # 2. Terminal chute band (< 6 km): cut any active trim strictly before chute arm.
        if alt_km < cfg.aero_min_alt_km:
            if self.trim_active or self.engines_activated:
                shutdown_now = self._finish_trim()
            self.last_pitch_deg = 0.0
            self.last_yaw_deg = 0.0
            self.in_blackout = False
            arm_now = alt_km <= cfg.chute_arm_alt_km and speed_ms < cfg.chute_arm_max_speed_ms
            if arm_now:
                self.airbrakes_deployed = False
            else:
                self.airbrakes_deployed = should_deploy_airbrakes(
                    err_e,
                    telem.mach,
                    telem.max_skin_temp_k,
                    currently_deployed=self.airbrakes_deployed,
                    deploy_err_deg=cfg.airbrake_deploy_err_deg,
                    stow_err_deg=cfg.airbrake_stow_err_deg,
                    max_mach=cfg.airbrake_max_mach,
                    max_skin_k=cfg.airbrake_max_skin_k,
                )
            return ReentryCommand(
                mode="terminal_chute",
                attitude_mode="off" if arm_now else "sas_retrograde",
                pitch_offset_deg=0.0,
                yaw_offset_deg=0.0,
                deploy_airbrakes=self.airbrakes_deployed,
                throttle=0.0,
                activate_engines=False,
                shutdown_engines=shutdown_now,
                arm_chutes=arm_now,
                max_physics_warp=0,
                err_east_deg=err_e,
                err_north_deg=err_n,
                trim_dv_used_ms=self.trim_dv_used_ms,
            )

        # 3. Uncrewed control-link blackout hold (hands attitude to stock SAS Retrograde on real link loss).
        if not self.in_blackout and self._should_prearm_blackout(telem):
            self.in_blackout = True
        elif self.in_blackout and self._blackout_cleared(telem):
            self.in_blackout = False

        if self.in_blackout:
            if self.trim_active or self.engines_activated:
                shutdown_now = self._finish_trim()
            self.last_pitch_deg = 0.0
            self.last_yaw_deg = 0.0
            self.airbrakes_deployed = False
            return ReentryCommand(
                mode="blackout_hold",
                attitude_mode="sas_retrograde",
                pitch_offset_deg=0.0,
                yaw_offset_deg=0.0,
                deploy_airbrakes=False,
                throttle=0.0,
                activate_engines=False,
                shutdown_engines=shutdown_now,
                arm_chutes=False,
                max_physics_warp=0,
                err_east_deg=err_e,
                err_north_deg=err_n,
                trim_dv_used_ms=self.trim_dv_used_ms,
            )

        # 4. Booster terminal propulsive trim (12 -> 8 km, strictly overshoot-only retrograde burn).
        if self.trim_active and alt_km < cfg.propulsive_trim_min_alt_km:
            shutdown_now = self._finish_trim()

        in_trim_band = cfg.propulsive_trim_min_alt_km <= alt_km <= cfg.propulsive_trim_max_alt_km
        if cfg.propulsive_trim_max_dv_ms > 0.0 and in_trim_band and not self.trim_completed:
            if not self.trim_active:
                if (
                    telem.has_engines_and_fuel
                    and err_e is not None
                    and cfg.propulsive_trim_start_err_deg < err_e <= cfg.max_guidance_err_deg
                    and self.trim_dv_used_ms < cfg.propulsive_trim_max_dv_ms
                ):
                    self.trim_active = True
                    self.engines_activated = True

            if self.trim_active:
                should_stop = (
                    err_e is None
                    or err_e < cfg.propulsive_trim_stop_err_deg
                    or self.trim_dv_used_ms >= cfg.propulsive_trim_max_dv_ms
                    or not telem.has_engines_and_fuel
                )
                if should_stop:
                    shutdown_now = self._finish_trim()
                else:
                    assert err_e is not None
                    self.airbrakes_deployed = should_deploy_airbrakes(
                        err_e,
                        telem.mach,
                        telem.max_skin_temp_k,
                        currently_deployed=self.airbrakes_deployed,
                        deploy_err_deg=cfg.airbrake_deploy_err_deg,
                        stow_err_deg=cfg.airbrake_stow_err_deg,
                        max_mach=cfg.airbrake_max_mach,
                        max_skin_k=cfg.airbrake_max_skin_k,
                    )
                    if telem.attitude_aligned:
                        remaining_dv = max(0.0, cfg.propulsive_trim_max_dv_ms - self.trim_dv_used_ms)
                        thr = _compute_trim_throttle(
                            err_e,
                            remaining_dv,
                            stop_err_deg=cfg.propulsive_trim_stop_err_deg,
                            full_err_deg=cfg.propulsive_trim_full_err_deg,
                            min_throttle=cfg.propulsive_trim_min_throttle,
                            max_dv_ms=cfg.propulsive_trim_max_dv_ms,
                            dv_taper_ms=cfg.propulsive_trim_dv_taper_ms,
                            horizon_s=cfg.propulsive_trim_horizon_s,
                            dt_s=dt_s,
                            max_accel_ms2=telem.max_accel_ms2,
                        )
                    else:
                        thr = 0.0
                    self.last_pitch_deg = 0.0
                    self.last_yaw_deg = 0.0
                    return ReentryCommand(
                        mode="propulsive_trim",
                        attitude_mode="smart_ass_retrograde",
                        pitch_offset_deg=0.0,
                        yaw_offset_deg=0.0,
                        deploy_airbrakes=self.airbrakes_deployed,
                        throttle=thr,
                        activate_engines=True,
                        shutdown_engines=False,
                        arm_chutes=False,
                        max_physics_warp=0,
                        err_east_deg=err_e,
                        err_north_deg=err_n,
                        trim_dv_used_ms=self.trim_dv_used_ms,
                    )

        # 5. Bidirectional body-lift aero steering (55 -> 6 km) + thermal-gated airbrakes.
        # Keep stock SAS Retrograde whenever no valid/in-range target error exists (e.g. direct return).
        in_range = (
            err_e is not None
            and err_n is not None
            and math.isfinite(err_e)
            and math.isfinite(err_n)
            and math.hypot(err_e, err_n) <= cfg.max_guidance_err_deg
        )
        if not in_range:
            self.last_pitch_deg = 0.0
            self.last_yaw_deg = 0.0
            self.airbrakes_deployed = False
            return ReentryCommand(
                mode="aero_guided",
                attitude_mode="sas_retrograde",
                pitch_offset_deg=0.0,
                yaw_offset_deg=0.0,
                deploy_airbrakes=False,
                throttle=0.0,
                activate_engines=False,
                shutdown_engines=shutdown_now,
                arm_chutes=False,
                max_physics_warp=1 if (alt_km > (cfg.propulsive_trim_max_alt_km + 1.0) and not thermal_hold_1x) else 0,
                err_east_deg=err_e,
                err_north_deg=err_n,
                trim_dv_used_ms=self.trim_dv_used_ms,
            )

        des_pitch, des_yaw = compute_aero_offsets(
            err_e,
            err_n,
            kp_pitch=cfg.kp_pitch_deg_per_deg,
            kp_yaw=cfg.kp_yaw_deg_per_deg,
            max_offset_deg=cfg.max_offset_deg,
            lift_sign=cfg.lift_sign,
            deadband_deg=cfg.deadband_deg,
            max_guidance_err_deg=cfg.max_guidance_err_deg,
        )
        max_step = cfg.max_slew_deg_per_s * dt_s if dt_s > 0.0 else cfg.max_offset_deg
        pitch = _slew_clamp(self.last_pitch_deg, des_pitch, max_step)
        yaw = _slew_clamp(self.last_yaw_deg, des_yaw, max_step)
        mag = math.hypot(pitch, yaw)
        if mag > cfg.max_offset_deg and mag > 1e-9:
            scale = cfg.max_offset_deg / mag
            pitch *= scale
            yaw *= scale

        slewing = (abs(pitch - self.last_pitch_deg) > 0.5) or (abs(yaw - self.last_yaw_deg) > 0.5)
        self.last_pitch_deg = pitch
        self.last_yaw_deg = yaw

        self.airbrakes_deployed = should_deploy_airbrakes(
            err_e,
            telem.mach,
            telem.max_skin_temp_k,
            currently_deployed=self.airbrakes_deployed,
            deploy_err_deg=cfg.airbrake_deploy_err_deg,
            stow_err_deg=cfg.airbrake_stow_err_deg,
            max_mach=cfg.airbrake_max_mach,
            max_skin_k=cfg.airbrake_max_skin_k,
        )

        # Hold 1x-2x physics warp during guided atmospheric flight (drop to 1x near trim band, peak heat, dense atmo, or slews).
        near_trim_or_low = alt_km <= (cfg.propulsive_trim_max_alt_km + 1.0)
        max_pw = 0 if (near_trim_or_low or thermal_hold_1x or slewing) else 1

        return ReentryCommand(
            mode="aero_guided",
            attitude_mode="smart_ass_retrograde",
            pitch_offset_deg=pitch,
            yaw_offset_deg=yaw,
            deploy_airbrakes=self.airbrakes_deployed,
            throttle=0.0,
            activate_engines=False,
            shutdown_engines=shutdown_now,
            arm_chutes=False,
            max_physics_warp=max_pw,
            err_east_deg=err_e,
            err_north_deg=err_n,
            trim_dv_used_ms=self.trim_dv_used_ms,
        )
