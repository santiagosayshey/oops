"""Thin Craft controller exposing MechJeb operations, kRPC telemetry, and explicit staging/warp."""

from __future__ import annotations

import time
from typing import Callable, Iterable

from .aircraft import (
    AircraftPidConfig,
    AuthoritySchedule,
    align_approach_gate as _align_approach_gate,
    autoland_runway as _autoland_runway,
    cruise_to_coords as _cruise_to_coords,
    takeoff_runway as _takeoff_runway,
)
from .ascent import AscentConfig, launch_to_orbit as _launch_to_orbit, suborbital_hop as _suborbital_hop
from .bodies import LandingPad
from .phoenix import (
    hop_phoenix_to_pad as _hop_phoenix_to_pad,
    land_phoenix_at_pad as _land_phoenix_at_pad,
)
from .connection import FlightContext, stage_dv_ms
from .hopper import hop_to_target as _hop_to_target
from .landing import airless_liftoff_to_orbit, land_on_body, pick_flat_site
from .log import get_logger, play_jingle
from .maneuver import (
    change_apoapsis as _change_apoapsis,
    change_inclination as _change_inclination,
    change_periapsis as _change_periapsis,
    circularize as _circularize,
    clear_nodes,
    course_correction as _course_correction,
    hold_sun_attitude as _hold_sun_attitude,
    interplanetary_transfer_to as _interplanetary_transfer_to,
    match_planes as _match_planes,
    moon_return as _moon_return,
    resonant_orbit as _resonant_orbit,
    solar_dive as _solar_dive,
    solar_return_phasing as _solar_return_phasing,
    transfer_to_body as _transfer_to_body,
)
from .mission import Mission, MissionAbort
from .outcomes import Failed, Ok, Outcome, ScienceResult
from .payload import (
    deploy_solar_and_antennas,
    start_fuel_cells as _start_fuel_cells,
    start_scansat_scanners,
    stow_solar_and_antennas,
)
from .reentry import (
    SPACEPLANE_DESCENT_ANGLES,
    SPACEPLANE_GATE_ALT_KM,
    SPACEPLANE_RIDGE_LON_DEG,
    arm_parachutes as _arm_parachutes,
    deorbit_to_ksc as _deorbit_to_ksc,
    lock_sas_retrograde as _lock_sas_retrograde,
    reenter_and_land as _reenter_and_land,
)
from .rendezvous import dock_with_target, find_vessel_in_soi, rendezvous_with_target, undock as _undock
from .science import (
    ALL,
    COLLECT,
    DEFAULT_BOX_PARTS,
    GRAVIOLI,
    KEEP,
    collect_all_science as _collect_all_science,
    run_science,
    sweep_orbital_science as _sweep_orbital_science,
)
from .spaceplane import (
    land_spaceplane_at_ksc as _land_spaceplane_at_ksc,
    set_multimodal_engine_mode as _set_multimodal_engine_mode,
    ssto_to_orbit as _ssto_to_orbit,
)
from . import warp

log = get_logger("craft")


class Craft:
    """Thin vessel facade: MechJeb executes burns/landings; missions own staging and inter-phase warps."""

    def __init__(self, mission: Mission, stages: list[str] | None = None) -> None:
        assert mission.ctx is not None
        self.mission = mission
        self.ctx: FlightContext = mission.ctx
        self.stages: list[str] = list(stages) if stages else []

    @property
    def vessel(self):
        return self.ctx.vessel

    @property
    def body_name(self) -> str:
        return self.ctx.vessel.orbit.body.name

    @property
    def current_stage(self) -> int:
        return self.ctx.vessel.control.current_stage

    @property
    def stage_dv_ms(self) -> float:
        return stage_dv_ms(self.ctx, total=False)

    @property
    def remaining_dv_ms(self) -> float:
        return stage_dv_ms(self.ctx, total=True)

    # --- Explicit mission-owned staging ---

    def stage_number(self, stage: str | int | None) -> int | None:
        """Resolve a named stage (bottom -> top list; index 0 = highest stage, last = 0) to its KSP stage index."""
        if stage is None or isinstance(stage, int):
            return stage
        lowered = [s.lower() for s in self.stages]
        key = stage.lower()
        if key not in lowered:
            raise ValueError(f"Unknown stage '{stage}'. Configured stages: {self.stages}")
        return len(self.stages) - 1 - lowered.index(key)

    def stage_next(self, settle_s: float = 1.0) -> None:
        """Fire one stage event explicitly."""
        log.info("Staging %d -> %d.", self.current_stage, self.current_stage - 1)
        play_jingle("staging_fairing")
        self.vessel.control.activate_next_stage()
        time.sleep(settle_s)

    def stage_to(self, stage: str | int) -> None:
        """Activate stages until current_stage reaches target stage."""
        target = self.stage_number(stage)
        assert target is not None
        staged = False
        while self.current_stage > target:
            log.info("Staging %d -> %d (%s).", self.current_stage, self.current_stage - 1, stage)
            self.vessel.control.activate_next_stage()
            staged = True
            time.sleep(1.0)
        if staged:
            play_jingle("staging_fairing")

    def shed(self, stage: str | int) -> None:
        """Advance past `stage` by firing the stage above it (target = stage_number - 1).

        Use `shed('core')` when `core` is currently burning and the decoupler is in the next stage
        above it. To fire a specific decoupler stage directly, use `stage_to(stage)` or `stage_next()`.
        """
        num = self.stage_number(stage)
        assert num is not None
        target = max(0, num - 1)
        if self.current_stage > target:
            log.info("Shedding stage '%s' (%d -> %d).", stage, self.current_stage, target)
            self.stage_to(target)

    # --- Common discrete kRPC & mission checks ---

    def has_contract(self, title_substr: str) -> bool:
        """Return True if an active contract title contains `title_substr` (case-insensitive)."""
        needle = title_substr.lower()
        return any(needle in c.title.lower() for c in self.ctx.sc.contract_manager.active_contracts)

    def set_control_from(self, part_name: str) -> bool:
        """Set flight control point to the first part matching `part_name` on the active vessel."""
        v = self.vessel
        matches = v.parts.with_name(part_name)
        if not matches:
            log.warning("Control point part '%s' not found on %s.", part_name, v.name)
            return False
        part = matches[0]
        if v.parts.controlling != part:
            v.parts.controlling = part
        log.info("Control point set to %s (%s).", part.title, part.name)
        return True

    def set_control_from_root(self) -> None:
        """Set flight control point to the active vessel's root part (warns if root lacks ModuleCommand)."""
        v = self.vessel
        root = v.parts.root
        try:
            has_cmd = any(m.name == "ModuleCommand" for m in root.modules)
        except Exception:
            has_cmd = True
        if not has_cmd:
            log.warning(
                "Root part '%s' (%s) has no ModuleCommand — prefer craft.set_control_from('<pod_name>') "
                "(non-command or docked-stack roots can invert navball orientation).",
                root.title,
                root.name,
            )
        if v.parts.controlling != root:
            v.parts.controlling = root
        log.info("Control point set to root %s.", root.title)

    def decouple_part(
        self,
        part_name: str,
        *,
        neighbor_name: str | None = None,
        settle_s: float = 1.0,
    ) -> bool:
        """Trigger decouple directly on matching part(s), optionally filtered by adjacent part name."""
        triggered = False
        for part in self.vessel.parts.with_name(part_name):
            if neighbor_name is not None:
                neighbors = {c.name for c in part.children}
                if part.parent is not None:
                    neighbors.add(part.parent.name)
                if neighbor_name not in neighbors:
                    continue
            dec = part.decoupler
            if dec is not None and not dec.decoupled:
                log.info("Decoupling %s directly (%s).", part.title, part.name)
                dec.decouple()
                triggered = True
                continue
            part_fired = False
            for mod in part.modules:
                if mod.name not in ("ModuleDecouple", "ModuleAnchoredDecoupler"):
                    continue
                for ev in mod.event_list:
                    if "decouple" in ev.gui_name.lower() and ev.active:
                        log.info("Decoupling %s via PAW event '%s' (%s).", part.title, ev.gui_name, part.name)
                        ev.trigger()
                        triggered = True
                        part_fired = True
                        break
                if part_fired:
                    break
        if triggered:
            play_jingle("staging_fairing")
            if settle_s > 0.0:
                time.sleep(settle_s)
        return triggered

    def disable_docking_crossfeed(self) -> int:
        """Disable fuel crossfeed on all docking ports on the active vessel that currently allow it."""
        changed = 0
        for dp in self.vessel.parts.docking_ports:
            for mod in dp.part.modules:
                if mod.name != "ModuleDockingNode":
                    continue
                for ev in mod.event_list:
                    if "disable crossfeed" in ev.gui_name.lower() and ev.active:
                        ev.trigger()
                        changed += 1
                        log.info("Disabled docking crossfeed on %s.", dp.part.title)
                        time.sleep(0.15)
                        break
        return changed

    def activate_engines(
        self,
        *,
        stage: str | int | None = None,
        part_name: str | None = None,
        parent_name: str | None = None,
    ) -> int:
        """Activate inactive engines on the active vessel (optional `stage`, `part_name`, or `parent_name` filter)."""
        target_stage = self.stage_number(stage) if stage is not None else None
        count = 0
        for eng in self.vessel.parts.engines:
            if target_stage is not None and eng.part.stage != target_stage:
                continue
            if part_name is not None and eng.part.name != part_name:
                continue
            if parent_name is not None:
                parent = eng.part.parent
                if parent is None or parent.name != parent_name:
                    continue
            if not eng.active:
                eng.active = True
                count += 1
        if count:
            log.info("Activated %d engine(s) on %s.", count, self.vessel.name)
        return count

    def shutdown_engines(
        self,
        *,
        stage: str | int | None = None,
        part_name: str | None = None,
        parent_name: str | None = None,
    ) -> int:
        """Shut down active engines on the active vessel (optional `stage`, `part_name`, or `parent_name` filter)."""
        target_stage = self.stage_number(stage) if stage is not None else None
        count = 0
        for eng in self.vessel.parts.engines:
            if target_stage is not None and eng.part.stage != target_stage:
                continue
            if part_name is not None and eng.part.name != part_name:
                continue
            if parent_name is not None:
                parent = eng.part.parent
                if parent is None or parent.name != parent_name:
                    continue
            if eng.active:
                eng.active = False
                count += 1
        if count:
            log.info("Shut down %d engine(s) on %s.", count, self.vessel.name)
        return count

    def set_engine_mode(self, mode: str, *, auto_switch: bool = False) -> int:
        """Synchronously set all multimodal engines on the active vessel to `mode` and configure auto-switching."""
        return _set_multimodal_engine_mode(self.vessel, mode, auto_switch=auto_switch)

    def start_fuel_cells(self, fuel: str = "LiquidFuel") -> int:
        """Start inactive resource converters on the active vessel whose inputs include `fuel`."""
        return _start_fuel_cells(self.vessel, fuel=fuel)

    def log_status(self, label: str) -> None:
        """Log a concise mission milestone snapshot (mass, LF/Ox/MP, total dV, situation, body, altitude)."""
        if self.mission.dry_run:
            log.info("%s: [dry-run]", label)
            return
        v = self.vessel
        res = v.resources

        def _res(name: str) -> float:
            try:
                return float(res.amount(name))
            except Exception:
                return 0.0

        try:
            dv_ms = float(self.remaining_dv_ms)
        except Exception:
            dv_ms = 0.0
        try:
            alt_km = float(v.flight().mean_altitude) / 1000.0
        except Exception:
            alt_km = 0.0
        sit = getattr(getattr(v, "situation", None), "name", "unknown")
        log.info(
            "%s: mass=%.1f t | LF=%.0f | Ox=%.0f | MP=%.0f | dV=%.0f m/s | %s @ %s (%.1f km)",
            label,
            float(v.mass) / 1000.0,
            _res("LiquidFuel"),
            _res("Oxidizer"),
            _res("MonoPropellant"),
            dv_ms,
            sit,
            self.body_name,
            alt_km,
        )

    def require(self, outcome: Outcome, label: str) -> None:
        """Assert a MechJeb/FSW outcome is Ok; otherwise log diagnostics and hand over to operator."""
        if isinstance(outcome, Ok):
            return
        self.hand_over(f"{label} did not complete cleanly: {outcome}")

    def require_vessel(
        self,
        *,
        part_name: str | None = None,
        min_crew: int | None = None,
        max_crew: int | None = None,
        forbid_station: bool = True,
    ) -> None:
        """Safety guard: verify the active vessel matches expected part/crew constraints before acting."""
        v = self.vessel
        if forbid_station and (
            v.type.name == "station"
            or "hestia" in v.name.strip().lower()
            or v.parts.with_name("sspx-inflatable-centrifuge-25-1")
            or v.parts.with_name("sspx-greenhouse-25-1")
        ):
            self.abort(f"SAFETY ABORT: Active vessel is '{v.name}' (station) — switch back to mission vessel.")
        if part_name is not None and not v.parts.with_name(part_name):
            self.abort(
                f"SAFETY ABORT: Active vessel '{v.name}' missing expected part '{part_name}' — switch vessels."
            )
        crew_n = len(v.crew)
        if min_crew is not None and crew_n < min_crew:
            self.abort(f"SAFETY ABORT: Active vessel '{v.name}' has {crew_n} crew (need >= {min_crew}).")
        if max_crew is not None and crew_n > max_crew:
            self.abort(f"SAFETY ABORT: Active vessel '{v.name}' has {crew_n} crew (need <= {max_crew}).")

    # --- Explicit mission-owned inter-phase warp ---

    def warp_to_soi(self, target_body: str, lead_s: float = 30.0) -> None:
        """Rails-warp across an SOI transition into `target_body` (plays soi_entry cue)."""
        warp.warp_to_soi(self.ctx, target_body, lead_s=lead_s)

    def warp_to_altitude(self, alt_km: float, falling: bool = True, lead_s: float = 10.0) -> None:
        """Analytically rails-warp to `alt_km` on the current orbit (falling or rising)."""
        warp.warp_to_altitude(self.ctx, alt_km, falling=falling, lead_s=lead_s)

    def warp_to_daylight(self, *, min_daylight_s: float = 600.0, lead_s: float = 0.0) -> bool:
        """Rails-warp to orbital sunrise if currently in shadow or with less than `min_daylight_s` of daylight left."""
        if self.mission.dry_run:
            return False
        return warp.warp_to_daylight(self.ctx, min_daylight_s=min_daylight_s, lead_s=lead_s)

    def stop_warp(self) -> None:
        """Zero both rails and physics time warp cleanly."""
        warp.stop(self.ctx)

    def wait(self, seconds: float, *, label: str = "") -> None:
        """Wait `seconds` of real time at 1x (skipped on --dry-run), e.g. for contract stability holds."""
        if self.mission.dry_run or seconds <= 0.0:
            return
        tag = f" ({label})" if label else ""
        log.info("Waiting %.0f s%s.", seconds, tag)
        deadline = time.monotonic() + float(seconds)
        while True:
            rem = deadline - time.monotonic()
            if rem <= 0.0:
                break
            time.sleep(min(0.5, rem))

    def wait_for_comms(self, poll: float = 1.0, min_signal: float = 0.01) -> None:
        """Pause until CommNet has a live control link or local crewed control (skipped on --dry-run)."""
        if self.mission.dry_run:
            return
        self.ctx.wait_for_comms(poll=poll, min_signal=min_signal)

    # --- MechJeb flight operations ---

    def launch_to_orbit(
        self,
        alt_km: float = 100.0,
        inc_deg: float = 0.0,
        stop_at: str | int | None = None,
        fairing_alt_km: float = 55.0,
        les_alt_km: float | None = 60.0,
        deploy_panels: bool = True,
        deploy_antennas: bool = True,
        open_bays: bool = False,
        countdown_s: int = 10,
        hold_down_s: int = 2,
        rendezvous_target: str | None = None,
        turn_start_vel: float | None = None,
        drop_unspent_s1: bool = True,
    ) -> Outcome:
        """Fly MechJeb Classic Ascent (pad upright check, hold-down ramp, 55 km fairing / 60 km LES drop, Maneuver Planner circularize)."""
        stop_stage = self.stage_number(stop_at)
        cfg = AscentConfig(
            alt_km=alt_km,
            inclination=inc_deg,
            stop_stage=0 if stop_stage is None else stop_stage,
            fairing_alt_km=fairing_alt_km,
            les_alt_km=les_alt_km,
            turn_start_vel=turn_start_vel,
            deploy_panels=deploy_panels,
            deploy_antennas=deploy_antennas,
            open_bays=open_bays,
            countdown_s=countdown_s,
            hold_down_s=hold_down_s,
            rendezvous_target=rendezvous_target,
            drop_unspent_s1=drop_unspent_s1,
        )
        ok = _launch_to_orbit(self.ctx, cfg, dry_run=self.mission.dry_run, auto_yes=True)
        if not ok:
            return Failed(reason="Launch to orbit did not achieve target periapsis.")
        return Ok(detail=self.ctx.status_line())

    def suborbital_hop(
        self,
        *,
        min_speed_ms: float | None = None,
        min_alt_km: float | None = None,
        min_ap_km: float | None = None,
        heading_deg: float = 90.0,
        pitch_deg: float = 85.0,
    ) -> Outcome:
        """Burn at full throttle under Smart A.S.S. surface attitude until speed/alt/Ap target is reached (or BurnedOut)."""
        return _suborbital_hop(
            self.ctx,
            min_speed_ms=min_speed_ms,
            min_alt_km=min_alt_km,
            min_ap_km=min_ap_km,
            heading_deg=heading_deg,
            pitch_deg=pitch_deg,
            dry_run=self.mission.dry_run,
        )

    def transfer_to(
        self,
        body_name: str,
        plan_capture: bool = False,
        avoid_obstruction: bool = True,
        *,
        max_dv_ms: float | None = None,
        max_wait_s: float | None = None,
    ) -> Outcome:
        """Plan and execute a MechJeb Hohmann transfer burn (auto-avoids sibling-moon SOI photobombs)."""
        return _transfer_to_body(
            self.ctx,
            body_name,
            plan_capture=plan_capture,
            execute=True,
            wait_comms=True,
            avoid_obstruction=avoid_obstruction,
            max_dv_ms=max_dv_ms,
            max_wait_s=max_wait_s,
        )

    def interplanetary_transfer_to(
        self,
        body_name: str,
        wait_for_phase_angle: bool = True,
        execute: bool = True,
        avoid_obstruction: bool = True,
        *,
        max_avoid_attempts: int = 8,
        max_dv_ms: float | None = None,
        max_wait_s: float | None = None,
    ) -> Outcome:
        """Plan (and optionally execute) a MechJeb interplanetary transfer burn (auto-avoids departure moon SOI)."""
        return _interplanetary_transfer_to(
            self.ctx,
            body_name,
            wait_for_phase_angle=wait_for_phase_angle,
            execute=execute,
            wait_comms=True,
            avoid_obstruction=avoid_obstruction,
            max_avoid_attempts=max_avoid_attempts,
            max_dv_ms=max_dv_ms,
            max_wait_s=max_wait_s,
        )

    def match_planes(
        self,
        body_name: str,
        at: str = "rel_highest_ad",
        min_rel_inc_deg: float = 0.5,
        *,
        max_dv_ms: float | None = None,
        max_wait_s: float | None = None,
    ) -> Outcome:
        """Match orbital plane with celestial body or in-SOI vessel `body_name` via MechJeb OperationPlane."""
        return _match_planes(
            self.ctx,
            body_name,
            time_ref=at,
            min_rel_inc_deg=min_rel_inc_deg,
            execute=True,
            wait_comms=True,
            max_dv_ms=max_dv_ms,
            max_wait_s=max_wait_s,
        )

    def course_correction(
        self,
        pe_km: float,
        *,
        max_dv_ms: float | None = None,
        max_wait_s: float | None = None,
    ) -> Outcome:
        """Execute MechJeb fine-tune course correction targeting `pe_km` at next SOI body."""
        return _course_correction(
            self.ctx,
            final_pe_km=pe_km,
            execute=True,
            wait_comms=True,
            max_dv_ms=max_dv_ms,
            max_wait_s=max_wait_s,
        )

    def circularize(
        self,
        at: str = "periapsis",
        lead_time: float = 30.0,
        *,
        max_dv_ms: float | None = None,
        max_wait_s: float | None = None,
    ) -> Outcome:
        """Circularize orbit via MechJeb Maneuver Planner at `at` TimeReference and clear nodes."""
        res = _circularize(
            self.ctx,
            time_ref=at,
            lead_time=lead_time,
            execute=True,
            wait_comms=True,
            max_dv_ms=max_dv_ms,
            max_wait_s=max_wait_s,
        )
        clear_nodes(self.ctx)
        return res

    def change_apoapsis(
        self,
        alt_km: float,
        at: str = "periapsis",
        lead_time: float = 30.0,
        *,
        target: str | None = None,
        avoid_obstruction: bool = False,
        max_avoid_attempts: int = 8,
        max_dv_ms: float | None = None,
        max_wait_s: float | None = None,
    ) -> Outcome:
        """Change apoapsis to `alt_km` via MechJeb Maneuver Planner (optional target node & moon-SOI guard)."""
        return _change_apoapsis(
            self.ctx,
            alt_km,
            time_ref=at,
            lead_time=lead_time,
            execute=True,
            wait_comms=True,
            target=target,
            avoid_obstruction=avoid_obstruction,
            max_avoid_attempts=max_avoid_attempts,
            max_dv_ms=max_dv_ms,
            max_wait_s=max_wait_s,
        )

    def change_periapsis(
        self,
        alt_km: float,
        at: str = "apoapsis",
        lead_time: float = 30.0,
        *,
        max_dv_ms: float | None = None,
        max_wait_s: float | None = None,
    ) -> Outcome:
        """Change periapsis to `alt_km` via MechJeb Maneuver Planner (pre-burn KER dV guarded)."""
        return _change_periapsis(
            self.ctx,
            alt_km,
            time_ref=at,
            lead_time=lead_time,
            execute=True,
            wait_comms=True,
            max_dv_ms=max_dv_ms,
            max_wait_s=max_wait_s,
        )

    def change_inclination(
        self,
        inc_deg: float,
        at: str = "eq_highest_ad",
        lead_time: float = 30.0,
        *,
        target_lan_deg: float | None = None,
        lan_tolerance_deg: float = 20.0,
        max_dv_ms: float | None = None,
        max_wait_s: float | None = None,
    ) -> Outcome:
        """Change orbital inclination to `inc_deg` via MechJeb (optional `target_lan_deg` sign guard)."""
        return _change_inclination(
            self.ctx,
            inc_deg,
            time_ref=at,
            lead_time=lead_time,
            execute=True,
            wait_comms=True,
            target_lan_deg=target_lan_deg,
            lan_tolerance_deg=lan_tolerance_deg,
            max_dv_ms=max_dv_ms,
            max_wait_s=max_wait_s,
        )

    def resonant_orbit(
        self,
        numerator: int,
        denominator: int,
        at: str = "apoapsis",
        *,
        max_dv_ms: float | None = None,
        max_wait_s: float | None = None,
    ) -> Outcome:
        """Burn into a `numerator`/`denominator` resonant deployment orbit via MechJeb."""
        return _resonant_orbit(
            self.ctx,
            numerator,
            denominator,
            time_ref=at,
            execute=True,
            wait_comms=True,
            max_dv_ms=max_dv_ms,
            max_wait_s=max_wait_s,
        )

    def return_to_kerbin(
        self,
        pe_km: float = 36.0,
        *,
        align_polar: bool = False,
        avoid_obstruction: bool = True,
        max_avoid_attempts: int = 8,
        max_dv_ms: float | None = None,
        max_wait_s: float | None = None,
    ) -> Outcome:
        """Plan and execute a MechJeb Moon Return burn (auto-avoids sibling-moon SOI photobombs)."""
        res = _moon_return(
            self.ctx,
            kerbin_pe_km=pe_km,
            execute=True,
            wait_comms=True,
            align_polar=align_polar,
            avoid_obstruction=avoid_obstruction,
            max_avoid_attempts=max_avoid_attempts,
            max_dv_ms=max_dv_ms,
            max_wait_s=max_wait_s,
        )
        clear_nodes(self.ctx)
        return res

    def solar_dive(
        self,
        pe_km: float = 90_000.0,
        *,
        avoid_obstruction: bool = True,
        max_avoid_attempts: int = 8,
        max_dv_ms: float | None = None,
        max_wait_s: float | None = None,
    ) -> Outcome:
        """Plan and execute an analytic LKO retrograde solar-dive ejection targeting `pe_km` Sun periapsis."""
        return _solar_dive(
            self.ctx,
            target_sun_pe_km=pe_km,
            execute=True,
            wait_comms=True,
            avoid_obstruction=avoid_obstruction,
            max_avoid_attempts=max_avoid_attempts,
            max_dv_ms=max_dv_ms,
            max_wait_s=max_wait_s,
        )

    def solar_return_phasing(
        self,
        *,
        target_body: str = "Kerbin",
        min_sun_pe_km: float = 2_000_000.0,
        max_dv_ms: float | None = None,
        max_wait_s: float | None = None,
    ) -> Outcome:
        """Plan and execute a heliocentric apoapsis phasing burn to intercept `target_body` cleanly."""
        return _solar_return_phasing(
            self.ctx,
            target_body=target_body,
            min_sun_pe_km=min_sun_pe_km,
            execute=True,
            wait_comms=True,
            max_dv_ms=max_dv_ms,
            max_wait_s=max_wait_s,
        )

    def hold_sun_attitude(
        self,
        *,
        exit_alt_km: float = 1_000_000.0,
        trigger_alt_km: float | None = None,
        on_below_alt: Callable | None = None,
        nose_at_sun: bool = True,
        max_drift_deg: float = 5.0,
        align_tol_deg: float = 2.0,
        realtime_rate_deg_hr: float = 25.0,
        realtime_alt_km: float | None = 180_000.0,
        max_step_s: float = 43_200.0,
    ) -> Outcome:
        """Hold vessel nose/sunshade pointed at the Sun via Smart A.S.S. with drift-gated step-warp and 1x Pe tracking."""
        return _hold_sun_attitude(
            self.ctx,
            exit_alt_km=exit_alt_km,
            trigger_alt_km=trigger_alt_km,
            on_below_alt=on_below_alt,
            nose_at_sun=nose_at_sun,
            max_drift_deg=max_drift_deg,
            align_tol_deg=align_tol_deg,
            realtime_rate_deg_hr=realtime_rate_deg_hr,
            realtime_alt_km=realtime_alt_km,
            max_step_s=max_step_s,
            autowarp=getattr(self.ctx, "autowarp", True),
        )

    def land(
        self,
        lat: float | None = None,
        lon: float | None = None,
        biome: str | None = None,
        exclude_biomes: tuple[str, ...] = (),
        daylight: str = "prefer",
        touchdown_speed: float = 0.5,
        use_rcs: bool = False,
        *,
        targeted: bool = True,
        chute_part: str | None = None,
        chute_max_alt_km: float = 12.0,
        chute_max_speed_ms: float = 450.0,
    ) -> Outcome:
        """Execute MechJeb powered landing (auto-picks flat/sunlit site if lat/lon omitted; verifies upright settle)."""
        if targeted and (lat is None or lon is None):
            try:
                lat, lon = pick_flat_site(self.ctx, biome=biome, exclude_biomes=exclude_biomes, daylight=daylight)
            except RuntimeError as exc:
                return Failed(reason=str(exc))
        return land_on_body(
            self.ctx,
            lat=lat if targeted else None,
            lon=lon if targeted else None,
            touchdown_speed=touchdown_speed,
            use_rcs=use_rcs,
            chute_part=chute_part,
            chute_max_alt_km=chute_max_alt_km,
            chute_max_speed_ms=chute_max_speed_ms,
        )

    def liftoff_to_orbit(
        self,
        alt_km: float = 30.0,
        heading_deg: float = 90.0,
        stage_on_liftoff: bool = False,
    ) -> Outcome:
        """Airless-body liftoff via Smart A.S.S. Surface pitch profile + Maneuver Planner circularize (returns Tipped if tilted)."""
        self.ctx.wait_for_comms()
        return airless_liftoff_to_orbit(
            self.ctx,
            target_alt_km=alt_km,
            heading_deg=heading_deg,
            stage_on_liftoff=stage_on_liftoff,
        )

    def hop_to(
        self,
        lat: float,
        lon: float,
        *,
        touchdown_speed: float = 0.6,
        clearance_m: float = 60.0,
        max_dv_ms: float | None = None,
        autowarp: bool = True,
    ) -> Outcome:
        """Fly an autonomous, delta-v-optimal airless suborbital hop to `(lat, lon)` via ZEM/ZEV PDG."""
        return _hop_to_target(
            self.ctx,
            lat,
            lon,
            touchdown_speed=touchdown_speed,
            clearance_m=clearance_m,
            max_dv_ms=max_dv_ms,
            autowarp=autowarp,
            wait_comms=True,
        )

    def hop_phoenix_to_pad(
        self,
        pad: LandingPad | str = "lz_2",
        *,
        apex_alt_m: float = 2500.0,
        ascent_engines: int | None = None,
        landing_engines: int | None = None,
        target_landing_twr: float = 2.5,
        touchdown_speed: float = 1.2,
        leg_deploy_alt_m: float = 250.0,
    ) -> Outcome:
        """Fly a Phoenix suborbital pad hop (`AoA <= 5 deg`, belly-pitch test if `apex_alt_m >= 5000`, energy-gated flip & landing)."""
        return _hop_phoenix_to_pad(
            self.ctx,
            pad,
            apex_alt_m=apex_alt_m,
            ascent_engines=ascent_engines,
            landing_engines=landing_engines,
            target_landing_twr=target_landing_twr,
            touchdown_speed=touchdown_speed,
            leg_deploy_alt_m=leg_deploy_alt_m,
            wait_comms=True,
        )

    def land_phoenix_at_pad(
        self,
        pad: LandingPad | str = "lz_1",
        *,
        landing_engines: int | None = None,
        target_landing_twr: float = 2.5,
        touchdown_speed: float = 1.2,
        leg_deploy_alt_m: float = 250.0,
        deorbit: bool = False,
        pe_km: float = 32.0,
        daylight: bool = True,
    ) -> Outcome:
        """Fly belly-first atmospheric descent, energy-gated flip, and propulsive KSC pad landing via `fsw/pdg.py`."""
        return _land_phoenix_at_pad(
            self.ctx,
            pad,
            landing_engines=landing_engines,
            target_landing_twr=target_landing_twr,
            touchdown_speed=touchdown_speed,
            leg_deploy_alt_m=leg_deploy_alt_m,
            deorbit=deorbit,
            pe_km=pe_km,
            daylight=daylight,
            wait_comms=True,
        )

    def rendezvous(
        self,
        target_name: str,
        body: str | None = None,
        distance_m: float = 100.0,
        max_phasing_orbits: int | None = None,
        early_standoff_m: float | None = None,
    ) -> Outcome:
        """Rendezvous to `distance_m` (default 100 m) off `target_name` via MechJeb (auto phasing cap & early standoff when None)."""
        target = find_vessel_in_soi(self.ctx, target_name, body_name=body or self.body_name)
        return rendezvous_with_target(
            self.ctx,
            target,
            desired_distance=distance_m,
            max_phasing_orbits=max_phasing_orbits,
            early_standoff_m=early_standoff_m,
        )

    def dock_with(
        self,
        target_name: str,
        body: str | None = None,
        speed_limit: float = 0.5,
        auto_select_port: bool = False,
    ) -> Outcome:
        """Hard-dock to operator-selected target port on `target_name` (pauses for port selection unless already targeted)."""
        target = find_vessel_in_soi(self.ctx, target_name, body_name=body or self.body_name)
        return dock_with_target(
            self.ctx,
            target,
            speed_limit=speed_limit,
            wait_fn=self.mission.wait_for_player,
            auto_select_port=auto_select_port,
        )

    def undock(self, settle_s: float = 8.0, *, part_name: str | None = None) -> Outcome:
        """Undock active vessel, fire 1.5 s aft RCS backaway (non-stations), and settle for `settle_s`."""
        return _undock(self.ctx, settle_s=settle_s, part_name=part_name)

    # --- MechJeb aircraft flight operations ---

    def takeoff_runway(
        self,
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
    ) -> Outcome:
        """Take off from a runway and climb via MechJeb Aircraft Autopilot (tap T/SAS for instant manual takeover)."""
        return _takeoff_runway(
            self.ctx,
            heading_deg=heading_deg,
            rotate_speed_ms=rotate_speed_ms,
            rotate_pitch_deg=rotate_pitch_deg,
            climb_alt_m=climb_alt_m,
            cruise_speed_ms=cruise_speed_ms,
            climb_vs_ms=climb_vs_ms,
            gear_retract_alt_m=gear_retract_alt_m,
            pitch_up_limit=pitch_up_limit,
            pitch_down_limit=pitch_down_limit,
            roll_limit=roll_limit,
            ground_roll_smart_ass=ground_roll_smart_ass,
            handoff_to_autopilot=handoff_to_autopilot,
            pid_config=pid_config,
            authority_schedule=authority_schedule,
            engine_part=engine_part,
            max_warp=max_warp,
            user_warp=user_warp,
            dry_run=self.mission.dry_run,
            wait_fn=self.mission.wait_for_player,
        )

    def cruise_to_coords(
        self,
        target_lat_deg: float,
        target_lon_deg: float,
        *,
        alt_m: float = 1800.0,
        speed_ms: float = 155.0,
        arrival_km: float = 10.0,
        climb_vs_ms: float = 10.0,
        roll_limit: float = 25.0,
        min_agl_m: float = 600.0,
        pid_config: AircraftPidConfig | None = None,
        authority_schedule: AuthoritySchedule | None = None,
        max_warp: int = 4,
        user_warp: bool = False,
        on_biome: Callable[[str, str], None] | None = None,
        biome_needs_stop: Callable[[str, str], bool] | None = None,
    ) -> Outcome:
        """Cruise along great-circle bearing to `(target_lat_deg, target_lon_deg)` via MechJeb Aircraft Autopilot."""
        return _cruise_to_coords(
            self.ctx,
            target_lat_deg,
            target_lon_deg,
            alt_m=alt_m,
            speed_ms=speed_ms,
            arrival_km=arrival_km,
            climb_vs_ms=climb_vs_ms,
            roll_limit=roll_limit,
            min_agl_m=min_agl_m,
            pid_config=pid_config,
            authority_schedule=authority_schedule,
            max_warp=max_warp,
            user_warp=user_warp,
            on_biome=on_biome,
            biome_needs_stop=biome_needs_stop,
            dry_run=self.mission.dry_run,
            wait_fn=self.mission.wait_for_player,
        )

    def align_approach_gate(
        self,
        gate_key: str,
        *,
        transit_alt_m: float = 1800.0,
        transit_speed_ms: float = 160.0,
        gate_speed_ms: float | None = None,
        arrival_km: float = 3.0,
        descent_km: float = 12.0,
        roll_limit: float = 25.0,
        pid_config: AircraftPidConfig | None = None,
        authority_schedule: AuthoritySchedule | None = None,
        max_warp: int = 4,
        user_warp: bool = False,
        on_biome: Callable[[str, str], None] | None = None,
        biome_needs_stop: Callable[[str, str], bool] | None = None,
    ) -> Outcome:
        """Transit high to a named `RUNWAY_GATES` IAF box, descend cleanly, and stabilize wings-level on runway heading."""
        return _align_approach_gate(
            self.ctx,
            gate_key,
            transit_alt_m=transit_alt_m,
            transit_speed_ms=transit_speed_ms,
            gate_speed_ms=gate_speed_ms,
            arrival_km=arrival_km,
            descent_km=descent_km,
            roll_limit=roll_limit,
            pid_config=pid_config,
            authority_schedule=authority_schedule,
            max_warp=max_warp,
            user_warp=user_warp,
            on_biome=on_biome,
            biome_needs_stop=biome_needs_stop,
            dry_run=self.mission.dry_run,
            wait_fn=self.mission.wait_for_player,
        )

    def autoland_runway(
        self,
        runway_query: str,
        *,
        prefer_end: str | None = None,
        glideslope_deg: float = 3.0,
        approach_speed_ms: float = 65.0,
        touchdown_speed_ms: float = 48.0,
        gear_deploy_km: float = 6.0,
        reverse_thrust: bool = True,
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
    ) -> Outcome:
        """Autoland on a MechJeb runway matching `runway_query` with automatic gear deploy and rollout braking."""
        return _autoland_runway(
            self.ctx,
            runway_query,
            prefer_end=prefer_end,
            glideslope_deg=glideslope_deg,
            approach_speed_ms=approach_speed_ms,
            touchdown_speed_ms=touchdown_speed_ms,
            gear_deploy_km=gear_deploy_km,
            reverse_thrust=reverse_thrust,
            pid_config=pid_config,
            authority_schedule=authority_schedule,
            pitch_up_limit=pitch_up_limit,
            pitch_down_limit=pitch_down_limit,
            roll_limit=roll_limit,
            approach_roll_limit=approach_roll_limit,
            progressive_brakes=progressive_brakes,
            drag_chute_parts=drag_chute_parts,
            max_warp=max_warp,
            user_warp=user_warp,
            dry_run=self.mission.dry_run,
            wait_fn=self.mission.wait_for_player,
        )

    # --- Spaceplane & SSTO flight operations ---

    def ssto_to_orbit(
        self,
        *,
        alt_km: float = 100.0,
        inc_deg: float = 0.0,
        rotate_speed_ms: float = 85.0,
        rotate_pitch_deg: float | None = None,
        pitch_up_limit: float = 15.0,
        climb_pitch_deg: float = 12.0,
        speedrun_alt_km: float = 12.0,
        speedrun_pitch_deg: float = 6.0,
        switch_min_alt_km: float = 18.0,
        switch_min_speed_ms: float = 1200.0,
        switch_max_alt_km: float = 23.5,
        rocket_pitch_deg: float = 18.0,
        max_skin_temp_k: float = 2100.0,
        pid_config: AircraftPidConfig | None = None,
        authority_schedule: AuthoritySchedule | None = None,
        engine_part: str | None = None,
        max_warp: int = 2,
        user_warp: bool = False,
    ) -> Outcome:
        """Fly an SSTO from runway to circular Kerbin orbit via MechJeb Smart A.S.S. and Maneuver Planner."""
        return _ssto_to_orbit(
            self.ctx,
            alt_km=alt_km,
            inc_deg=inc_deg,
            rotate_speed_ms=rotate_speed_ms,
            rotate_pitch_deg=rotate_pitch_deg,
            pitch_up_limit=pitch_up_limit,
            climb_pitch_deg=climb_pitch_deg,
            speedrun_alt_km=speedrun_alt_km,
            speedrun_pitch_deg=speedrun_pitch_deg,
            switch_min_alt_km=switch_min_alt_km,
            switch_min_speed_ms=switch_min_speed_ms,
            switch_max_alt_km=switch_max_alt_km,
            rocket_pitch_deg=rocket_pitch_deg,
            max_skin_temp_k=max_skin_temp_k,
            pid_config=pid_config,
            authority_schedule=authority_schedule,
            engine_part=engine_part,
            max_warp=max_warp,
            user_warp=user_warp,
            dry_run=self.mission.dry_run,
            wait_fn=self.mission.wait_for_player,
        )

    def land_spaceplane_at_ksc(
        self,
        *,
        entry_alt_km: float = 72.0,
        entry_aoa_deg: float = SPACEPLANE_DESCENT_ANGLES[0],
        high_aoa_deg: float = SPACEPLANE_DESCENT_ANGLES[1],
        low_aoa_deg: float = SPACEPLANE_DESCENT_ANGLES[2],
        final_aoa_deg: float = SPACEPLANE_DESCENT_ANGLES[3],
        target_lon_deg: float = SPACEPLANE_RIDGE_LON_DEG,
        target_alt_km: float = SPACEPLANE_GATE_ALT_KM,
        max_skin_temp_k: float = 1850.0,
        airbrake_max_mach: float = 1.8,
        airbrake_max_skin_k: float = 900.0,
        jet_switch_alt_km: float = 10.0,
        jet_switch_speed_ms: float = 300.0,
        glideslope_deg: float = 3.0,
        approach_speed_ms: float = 75.0,
        touchdown_speed_ms: float = 64.0,
        runway_end: str = "auto",
        pid_config: AircraftPidConfig | None = None,
        authority_schedule: AuthoritySchedule | None = None,
        pitch_up_limit: float | None = 12.0,
        pitch_down_limit: float | None = 8.0,
        roll_limit: float | None = 20.0,
        approach_roll_limit: float | None = None,
        reverse_thrust: bool = False,
        progressive_brakes: tuple[float, float] | None = None,
        drag_chute_parts: tuple[str, ...] | None = None,
        engine_part: str | None = None,
        max_warp: int = 4,
        user_warp: bool = False,
    ) -> Outcome:
        """Fly lifting spaceplane atmospheric reentry, airbrake gating, AirBreathing switch, and KSC autoland."""
        return _land_spaceplane_at_ksc(
            self.ctx,
            entry_alt_km=entry_alt_km,
            entry_aoa_deg=entry_aoa_deg,
            high_aoa_deg=high_aoa_deg,
            low_aoa_deg=low_aoa_deg,
            final_aoa_deg=final_aoa_deg,
            target_lon_deg=target_lon_deg,
            target_alt_km=target_alt_km,
            max_skin_temp_k=max_skin_temp_k,
            airbrake_max_mach=airbrake_max_mach,
            airbrake_max_skin_k=airbrake_max_skin_k,
            jet_switch_alt_km=jet_switch_alt_km,
            jet_switch_speed_ms=jet_switch_speed_ms,
            glideslope_deg=glideslope_deg,
            approach_speed_ms=approach_speed_ms,
            touchdown_speed_ms=touchdown_speed_ms,
            runway_end=runway_end,
            pid_config=pid_config,
            authority_schedule=authority_schedule,
            pitch_up_limit=pitch_up_limit,
            pitch_down_limit=pitch_down_limit,
            roll_limit=roll_limit,
            approach_roll_limit=approach_roll_limit,
            reverse_thrust=reverse_thrust,
            progressive_brakes=progressive_brakes,
            drag_chute_parts=drag_chute_parts,
            engine_part=engine_part,
            max_warp=max_warp,
            user_warp=user_warp,
            dry_run=self.mission.dry_run,
            wait_fn=self.mission.wait_for_player,
        )

    # --- Reentry, payload, science & operator controls ---

    def deorbit_to_ksc(
        self,
        pe_km: float | None = None,
        target_lat: float = -0.05,
        target_lon: float | None = None,
        target_alt_km: float | None = None,
        sm_sep_bias_deg: float | None = None,
        profile: str = "capsule",
        descent_angles: tuple[float, float, float, float] | None = None,
        daylight: bool = True,
        max_sun_angle_deg: float = 65.0,
        max_wait_orbits: int = 18,
        stow_before_plan: bool | None = None,
    ) -> Outcome:
        """Plan and execute a daylight, KSC-targeted Kerbin deorbit burn via KRPC.Trajectories and MechJeb."""
        return _deorbit_to_ksc(
            self.ctx,
            pe_km=pe_km,
            target_lat=target_lat,
            target_lon=target_lon,
            target_alt_km=target_alt_km,
            sm_sep_bias_deg=sm_sep_bias_deg,
            profile=profile,
            descent_angles=descent_angles,
            daylight=daylight,
            max_sun_angle_deg=max_sun_angle_deg,
            max_wait_orbits=max_wait_orbits,
            stow_before_plan=stow_before_plan,
            autowarp=getattr(self.ctx, "autowarp", True),
            wait_comms=True,
        )

    def arm_parachutes(
        self,
        *,
        part_name: str | None = None,
        role: str | None = None,
    ) -> int:
        """Arm stock or OOPS parachutes on the active vessel (optionally filtered by `part_name` and/or `role`)."""
        return _arm_parachutes(
            self.ctx,
            part_name=part_name,
            role=role,
        )

    def lock_sas_retrograde(self, settle_s: float = 4.0, retract_antennas: bool = True) -> None:
        """Lock stock SAS Retrograde (survives plasmaBlackout) and optionally retract antennas/bays."""
        _lock_sas_retrograde(self.ctx, settle_s=settle_s, retract_antennas=retract_antennas)

    def reenter_and_land(
        self,
        arm_chutes_alt_km: float = 5.0,
        *,
        deploy_legs: bool = False,
        target_lat: float = -0.05,
        target_lon: float | None = None,
        airbrake_part: str | None = "airbrake1",
        propulsive_trim_max_dv_ms: float = 0.0,
        lift_sign: float = 1.0,
        arm_chutes_max_speed_ms: float | None = None,
        main_chute_arm_alt_km: float = 2.0,
        main_chute_arm_max_speed_ms: float = 75.0,
        main_chute_fallback_radar_m: float = 1500.0,
    ) -> Outcome:
        """Monitor atmospheric reentry (optional closed-loop Trajectories guidance), arm chutes (staggered drogues->mains), deploy legs, and land."""
        _reenter_and_land(
            self.ctx,
            arm_chutes_alt_km=arm_chutes_alt_km,
            deploy_legs=deploy_legs,
            target_lat=target_lat,
            target_lon=target_lon,
            airbrake_part=airbrake_part,
            propulsive_trim_max_dv_ms=propulsive_trim_max_dv_ms,
            lift_sign=lift_sign,
            arm_chutes_max_speed_ms=arm_chutes_max_speed_ms,
            main_chute_arm_alt_km=main_chute_arm_alt_km,
            main_chute_arm_max_speed_ms=main_chute_arm_max_speed_ms,
            main_chute_fallback_radar_m=main_chute_fallback_radar_m,
        )
        return Ok(detail=self.ctx.vessel.situation.name)

    def deploy_payload(
        self,
        *,
        deploy_panels: bool = True,
        deploy_antennas: bool = True,
        open_bays: bool = False,
        deploy_booms: bool = False,
    ) -> None:
        """Extend deployable solar panels, antennas, and optional vacuum-only booms (polling bays when `open_bays=True`)."""
        deploy_solar_and_antennas(
            self.ctx,
            deploy_panels=deploy_panels,
            deploy_antennas=deploy_antennas,
            open_bays=open_bays,
            deploy_booms=deploy_booms,
        )

    def stow_payload(
        self,
        *,
        retract_panels: bool = True,
        retract_antennas: bool = False,
        close_bays: bool = True,
        retract_booms: bool = True,
    ) -> None:
        """Retract deployable solar panels, antennas, and booms, poll until retracted, then close bays."""
        stow_solar_and_antennas(
            self.ctx,
            retract_panels=retract_panels,
            retract_antennas=retract_antennas,
            close_bays=close_bays,
            retract_booms=retract_booms,
        )

    def start_scansat(self) -> None:
        """Activate all inactive SCANsat scanners on the active vessel."""
        start_scansat_scanners(self.ctx)

    def collect_science(
        self,
        *,
        container_index: int | None = None,
        allow_docked: bool = False,
        allow_pod_drain: bool = False,
        box_parts: Iterable[str] = DEFAULT_BOX_PARTS,
    ) -> int:
        """Trigger 'Collect All' strictly on active ScienceBox container(s) with docked and passive-pod guards."""
        return _collect_all_science(
            self.ctx.vessel,
            container_index=container_index,
            allow_docked=allow_docked,
            allow_pod_drain=allow_pod_drain,
            box_parts=box_parts,
        )

    def do_science(
        self,
        experiments: Iterable[str] | None = ALL,
        on_data: str | Callable[[object, object, ScienceResult], None] = KEEP,
        force: bool = True,
        one_per_type: bool = True,
        *,
        copies: int = 1,
        allow_docked: bool = False,
        allow_pod_drain: bool = False,
        box_parts: Iterable[str] = DEFAULT_BOX_PARTS,
    ) -> list[ScienceResult]:
        """Run matching science experiments and handle results via KEEP, TRANSMIT, COLLECT (1 or 2 copies), or callback."""
        return run_science(
            self.ctx,
            experiments=experiments,
            on_data=on_data,
            force=force,
            one_per_type=one_per_type,
            copies=copies,
            allow_docked=allow_docked,
            allow_pod_drain=allow_pod_drain,
            box_parts=box_parts,
        )

    def sweep_orbital_science(
        self,
        experiments: Iterable[str] | None = (GRAVIOLI,),
        on_data: str | Callable[[object, object, ScienceResult], None] = COLLECT,
        min_science: float = 1.0,
        target_count: int = 7,
        max_orbits: float = 3.0,
        warp_factor: int = 3,
        *,
        copies: int = 1,
        allow_docked: bool = False,
        allow_pod_drain: bool = False,
        box_parts: Iterable[str] = DEFAULT_BOX_PARTS,
    ) -> list[ScienceResult]:
        """Rails-warp in orbit collecting fresh biome-specific science into ScienceBox(es) until target or max_orbits."""
        return _sweep_orbital_science(
            self.ctx,
            experiments=experiments,
            on_data=on_data,
            min_science=min_science,
            target_count=target_count,
            max_orbits=max_orbits,
            warp_factor=warp_factor,
            copies=copies,
            allow_docked=allow_docked,
            allow_pod_drain=allow_pod_drain,
            box_parts=box_parts,
        )

    def screenshot(self, label: str, *, hide_ui: bool = True, scale: int = 1):
        """Capture a HUD-free mission photo op (converted to lossless WebP on mission exit)."""
        return self.mission.screenshot(label, hide_ui=hide_ui, scale=scale)

    def hand_over(self, message: str) -> None:
        """Log diagnostics, disarm all MechJeb modules, and pause for manual operator takeover."""
        log.debug("%s", self.ctx.diagnostic_line("HANDOVER"))
        self.mission.disarm_all()
        log.prompt("Handover initiated (all MechJeb modules disarmed, throttle cut).")
        self.mission.wait_for_player(f"HANDOVER: {message}")

    def abort(self, message: str) -> None:
        """Log diagnostics, disarm all MechJeb modules, and raise MissionAbort (exits non-zero)."""
        log.debug("%s", self.ctx.diagnostic_line("ABORT"))
        self.mission.disarm_all()
        log.abort("Aborting vessel control (all MechJeb modules disarmed, throttle cut).")
        raise MissionAbort(message)
