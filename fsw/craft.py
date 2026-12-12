"""Thin Craft controller exposing MechJeb operations, kRPC telemetry, and explicit staging/warp."""

from __future__ import annotations

import time
from typing import Callable, Iterable

from .ascent import AscentConfig, launch_to_orbit as _launch_to_orbit, suborbital_hop as _suborbital_hop
from .connection import FlightContext
from .landing import airless_liftoff_to_orbit, land_on_body, pick_flat_site
from .log import get_logger, play_jingle
from .maneuver import (
    change_apoapsis as _change_apoapsis,
    change_inclination as _change_inclination,
    change_periapsis as _change_periapsis,
    circularize as _circularize,
    clear_nodes,
    course_correction as _course_correction,
    match_planes as _match_planes,
    moon_return as _moon_return,
    resonant_orbit as _resonant_orbit,
    transfer_to_body as _transfer_to_body,
)
from .mission import Mission, MissionAbort
from .outcomes import Failed, Ok, Outcome, ScienceResult
from .payload import deploy_solar_and_antennas, start_scansat_scanners, stow_solar_and_antennas
from .reentry import lock_sas_retrograde as _lock_sas_retrograde, reenter_and_land as _reenter_and_land
from .rendezvous import dock_with_target, find_vessel_in_soi, rendezvous_with_target, undock as _undock
from .science import ALL, COLLECT, GRAVIOLI, KEEP, run_science, sweep_orbital_science as _sweep_orbital_science
from . import warp

log = get_logger("craft")


def stage_dv_ms(ctx: FlightContext, total: bool = False) -> float:
    """Return vacuum delta-v (m/s) for the active stage (or all stages if total=True) via KER."""
    v = ctx.vessel
    try:
        ker = getattr(ctx.conn, "kerbal_engineer_redux", None)
        if ker is not None and ker.available:
            stages = list(ker.stages(v))
            if not stages:
                return 0.0
            if total:
                return max(0.0, max(float(s.total_delta_v) for s in stages))
            cur = v.control.current_stage
            for s in stages:
                if s.number == cur:
                    return max(0.0, float(s.delta_v))
            for s in reversed(stages):
                if s.delta_v > 0.0:
                    return float(s.delta_v)
            return 0.0
    except Exception as exc:
        log.warning("KER delta-v query failed: %s", exc)
    return 0.0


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

    def set_control_from_root(self) -> None:
        """Set flight control point to the active vessel's root part."""
        v = self.vessel
        root = v.parts.root
        if v.parts.controlling != root:
            v.parts.controlling = root
        log.info("Control point set to root %s.", root.title)

    def activate_engines(self) -> int:
        """Activate all inactive engines on the active vessel (useful on detached single-stage craft)."""
        count = 0
        for eng in self.vessel.parts.engines:
            if not eng.active:
                eng.active = True
                count += 1
        if count:
            log.info("Activated %d engine(s) on %s.", count, self.vessel.name)
        return count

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
            v.name.strip().lower() == "hestia 1"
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
        warp.warp_to_soi(self.ctx, target_body, lead_s=lead_s)

    def warp_to_altitude(self, alt_km: float, falling: bool = True, lead_s: float = 10.0) -> None:
        warp.warp_to_altitude(self.ctx, alt_km, falling=falling, lead_s=lead_s)

    def stop_warp(self) -> None:
        warp.stop(self.ctx)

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
    ) -> Outcome:
        stop_stage = self.stage_number(stop_at)
        cfg = AscentConfig(
            alt_km=alt_km,
            inclination=inc_deg,
            stop_stage=0 if stop_stage is None else stop_stage,
            fairing_alt_km=fairing_alt_km,
            les_alt_km=les_alt_km,
            deploy_panels=deploy_panels,
            deploy_antennas=deploy_antennas,
            open_bays=open_bays,
            countdown_s=countdown_s,
            hold_down_s=hold_down_s,
            rendezvous_target=rendezvous_target,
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
    ) -> Outcome:
        """Plan and execute a MechJeb Hohmann transfer burn (auto-avoids sibling-moon SOI photobombs)."""
        return _transfer_to_body(
            self.ctx,
            body_name,
            plan_capture=plan_capture,
            execute=True,
            wait_comms=True,
            avoid_obstruction=avoid_obstruction,
        )

    def match_planes(
        self,
        body_name: str,
        at: str = "rel_highest_ad",
        min_rel_inc_deg: float = 0.5,
    ) -> Outcome:
        """Match orbital plane with `body_name` via MechJeb OperationPlane."""
        return _match_planes(
            self.ctx,
            body_name,
            time_ref=at,
            min_rel_inc_deg=min_rel_inc_deg,
            execute=True,
            wait_comms=True,
        )

    def course_correction(self, pe_km: float) -> Outcome:
        return _course_correction(self.ctx, final_pe_km=pe_km, execute=True, wait_comms=True)

    def circularize(self, at: str = "periapsis") -> Outcome:
        res = _circularize(self.ctx, time_ref=at, execute=True, wait_comms=True)
        clear_nodes(self.ctx)
        return res

    def change_apoapsis(self, alt_km: float, at: str = "periapsis", lead_time: float = 30.0) -> Outcome:
        return _change_apoapsis(self.ctx, alt_km, time_ref=at, lead_time=lead_time, execute=True, wait_comms=True)

    def change_periapsis(self, alt_km: float, at: str = "apoapsis", lead_time: float = 30.0) -> Outcome:
        return _change_periapsis(self.ctx, alt_km, time_ref=at, lead_time=lead_time, execute=True, wait_comms=True)

    def change_inclination(self, inc_deg: float, at: str = "eq_highest_ad", lead_time: float = 30.0) -> Outcome:
        return _change_inclination(self.ctx, inc_deg, time_ref=at, lead_time=lead_time, execute=True, wait_comms=True)

    def resonant_orbit(self, numerator: int, denominator: int, at: str = "apoapsis") -> Outcome:
        return _resonant_orbit(self.ctx, numerator, denominator, time_ref=at, execute=True, wait_comms=True)

    def return_to_kerbin(self, pe_km: float = 36.0) -> Outcome:
        """Plan and execute a MechJeb Moon Return burn (mission calls warp_to_soi / warp_to_altitude next)."""
        res = _moon_return(self.ctx, kerbin_pe_km=pe_km, execute=True, wait_comms=True)
        clear_nodes(self.ctx)
        return res

    def land(
        self,
        lat: float | None = None,
        lon: float | None = None,
        biome: str | None = None,
        exclude_biomes: tuple[str, ...] = (),
        daylight: str = "prefer",
        touchdown_speed: float = 0.5,
        use_rcs: bool = False,
    ) -> Outcome:
        if lat is None or lon is None:
            try:
                lat, lon = pick_flat_site(self.ctx, biome=biome, exclude_biomes=exclude_biomes, daylight=daylight)
            except RuntimeError as exc:
                return Failed(reason=str(exc))
        return land_on_body(self.ctx, lat=lat, lon=lon, touchdown_speed=touchdown_speed, use_rcs=use_rcs)

    def liftoff_to_orbit(self, alt_km: float = 30.0, heading_deg: float = 90.0) -> Outcome:
        self.ctx.wait_for_comms()
        return airless_liftoff_to_orbit(self.ctx, target_alt_km=alt_km, heading_deg=heading_deg)

    def rendezvous(
        self,
        target_name: str,
        body: str | None = None,
        distance_m: float = 50.0,
        max_phasing_orbits: int | None = None,
    ) -> Outcome:
        target = find_vessel_in_soi(self.ctx, target_name, body_name=body or self.body_name)
        return rendezvous_with_target(
            self.ctx,
            target,
            desired_distance=distance_m,
            max_phasing_orbits=max_phasing_orbits,
        )

    def dock_with(self, target_name: str, body: str | None = None, speed_limit: float = 0.5) -> Outcome:
        target = find_vessel_in_soi(self.ctx, target_name, body_name=body or self.body_name)
        return dock_with_target(self.ctx, target, speed_limit=speed_limit)

    def undock(self, settle_s: float = 8.0) -> Outcome:
        return _undock(self.ctx, settle_s=settle_s)

    # --- Reentry, payload, science & operator controls ---

    def lock_sas_retrograde(self, settle_s: float = 4.0, retract_antennas: bool = True) -> None:
        _lock_sas_retrograde(self.ctx, settle_s=settle_s, retract_antennas=retract_antennas)

    def reenter_and_land(self, collect_science: bool = True, arm_chutes_alt_km: float = 15.0) -> Outcome:
        _reenter_and_land(self.ctx, collect_science=collect_science, arm_chutes_alt_km=arm_chutes_alt_km)
        return Ok(detail=self.ctx.vessel.situation.name)

    def deploy_payload(self, *, open_bays: bool = False) -> None:
        deploy_solar_and_antennas(self.ctx, open_bays=open_bays)

    def stow_payload(
        self,
        *,
        retract_panels: bool = True,
        retract_antennas: bool = False,
        close_bays: bool = True,
    ) -> None:
        stow_solar_and_antennas(
            self.ctx,
            retract_panels=retract_panels,
            retract_antennas=retract_antennas,
            close_bays=close_bays,
        )

    def start_scansat(self) -> None:
        start_scansat_scanners(self.ctx)

    def do_science(
        self,
        experiments: Iterable[str] | None = ALL,
        on_data: str | Callable[[object, object, ScienceResult], None] = KEEP,
        force: bool = True,
        one_per_type: bool = True,
    ) -> list[ScienceResult]:
        return run_science(self.ctx, experiments=experiments, on_data=on_data, force=force, one_per_type=one_per_type)

    def sweep_orbital_science(
        self,
        experiments: Iterable[str] | None = (GRAVIOLI,),
        on_data: str | Callable[[object, object, ScienceResult], None] = COLLECT,
        min_science: float = 1.0,
        target_count: int = 7,
        max_orbits: float = 3.0,
        warp_factor: int = 3,
    ) -> list[ScienceResult]:
        return _sweep_orbital_science(
            self.ctx,
            experiments=experiments,
            on_data=on_data,
            min_science=min_science,
            target_count=target_count,
            max_orbits=max_orbits,
            warp_factor=warp_factor,
        )

    def screenshot(self, label: str, *, hide_ui: bool = True, scale: int = 1):
        """Capture a HUD-free mission photo op (converted to lossless WebP on mission exit)."""
        return self.mission.screenshot(label, hide_ui=hide_ui, scale=scale)

    def hand_over(self, message: str) -> None:
        log.debug("%s", self.ctx.diagnostic_line("HANDOVER"))
        self.mission.disarm_all()
        self.mission.wait_for_player(f"HANDOVER: {message}")

    def abort(self, message: str) -> None:
        log.debug("%s", self.ctx.diagnostic_line("ABORT"))
        self.mission.disarm_all()
        raise MissionAbort(message)
