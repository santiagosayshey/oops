"""High-level player-verb Craft controller backed by MechJeb and OOPS FSW."""

from __future__ import annotations

import math
import time
from typing import Callable, Iterable

from .ascent import AscentConfig, launch_to_orbit as _launch_to_orbit
from .connection import FlightContext
from .landing import airless_liftoff_to_orbit, land_on_body, pick_flat_site
from .log import get_logger
from .maneuver import (
    change_apoapsis as _change_apoapsis,
    change_inclination as _change_inclination,
    change_periapsis as _change_periapsis,
    circularize as _circularize,
    clear_nodes,
    course_correction,
    moon_return,
    resonant_orbit as _resonant_orbit,
    transfer_to_body,
)
from .mission import Mission, MissionAbort
from .outcomes import Failed, Ok, Outcome, ScienceResult
from .payload import deploy_solar_and_antennas, start_scansat_scanners
from .reentry import reenter_and_land as _reenter_and_land
from .rendezvous import find_vessel_in_soi, rendezvous_with_target
from .science import ALL, COLLECT, GRAVIOLI, KEEP, run_science, sweep_orbital_science as _sweep_orbital_science
from . import warp

log = get_logger("craft")


G0 = 9.80665

# Fallback KSP propellant densities (kg per resource unit) if Resources.density is unavailable.
_FALLBACK_DENSITY_KG: dict[str, float] = {
    "LiquidFuel": 5.0,
    "Oxidizer": 5.0,
    "SolidFuel": 7.5,
    "MonoPropellant": 4.0,
    "XenonGas": 0.1,
    "LqdHydrogen": 0.07085,
    "LqdMethane": 0.4256,
}
_NON_MASS_PROPELLANTS = frozenset({"ElectricCharge", "IntakeAir"})


def stage_dv_ms(ctx: FlightContext, total: bool = False) -> float:
    """Return exact vacuum delta-v (m/s) for the active stage (or all remaining stages if total=True).

    Prefers Kerbal Engineer Redux simulation when available; otherwise computes Tsiolkovsky
    strictly from active-engine burnable propellant mass (NEVER vessel.dry_mass, which excludes
    Heat Shield Ablator, MonoPropellant, Snacks, etc. and causes massive phantom-dV errors).
    """
    v = ctx.vessel

    # 1. Prefer KER stage simulation (matches player HUD exactly, handles multi-stage & non-fuel resources).
    try:
        ker = getattr(ctx.conn, "kerbal_engineer_redux", None)
        if ker is not None and ker.available:
            stages = list(ker.stages(v))
            if stages:
                if total:
                    return max(0.0, max(float(s.total_delta_v) for s in stages))
                cur = v.control.current_stage
                for s in stages:
                    if s.number == cur:
                        return max(0.0, float(s.delta_v))
                # Active engine may belong to the highest stage with thrust if current_stage is past it.
                for s in reversed(stages):
                    if s.delta_v > 0.0:
                        return float(s.delta_v)
                return 0.0
    except Exception as exc:
        log.debug("KER delta-v query unavailable (%s); falling back to propellant-only calculation.", exc)

    # 2. Exact propellant-only fallback: subtract ONLY burnable propellants of active engines.
    active_engines = [e for e in v.parts.engines if e.active and e.has_fuel]
    if not active_engines:
        return 0.0

    # Compute thrust-weighted effective vacuum Isp across active engines.
    total_thrust = 0.0
    total_mdot = 0.0
    prop_mass_kg = 0.0
    seen_pools: set[frozenset[str]] = set()
    res = v.resources
    res_cls = ctx.sc.Resources

    for eng in active_engines:
        vac_isp = float(eng.vacuum_specific_impulse)
        vac_f = float(eng.max_vacuum_thrust) * float(eng.thrust_limit)
        if vac_isp <= 1.0 or vac_f <= 0.0:
            continue
        total_thrust += vac_f
        total_mdot += vac_f / (vac_isp * G0)

        ratios = {
            name: float(ratio)
            for name, ratio in eng.propellant_ratios.items()
            if name not in _NON_MASS_PROPELLANTS and ratio > 0.0
        }
        if not ratios:
            continue
        pool_key = frozenset(ratios.keys())
        if pool_key in seen_pools:
            continue
        seen_pools.add(pool_key)

        # Limiting stoichiometric mixture units across required propellants (e.g., 9:11 LF:Ox).
        avail_mix = min(float(res.amount(name)) / ratio for name, ratio in ratios.items())
        if avail_mix <= 0.0:
            continue
        for name, ratio in ratios.items():
            try:
                dens = float(res_cls.density(name))
            except Exception:
                dens = _FALLBACK_DENSITY_KG.get(name, 0.0)
            prop_mass_kg += avail_mix * ratio * dens

    if total_mdot <= 0.0 or prop_mass_kg <= 0.0:
        return 0.0

    isp_eff = total_thrust / (total_mdot * G0)
    m_wet = float(v.mass)
    m_after = m_wet - prop_mass_kg
    if m_after <= 0.0 or m_wet <= m_after:
        return 0.0
    return isp_eff * G0 * math.log(m_wet / m_after)


class Craft:
    """High-level vessel controller exposing readable player-level flight verbs.

    All warping, SOI transitions, CommNet waits, and MechJeb safety guards are
    handled internally so mission scripts read cleanly top-to-bottom.
    """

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
        """Exact remaining vacuum delta-v (m/s) in the active stage (ignores Ablator/Snacks/non-fuel)."""
        return stage_dv_ms(self.ctx, total=False)

    @property
    def remaining_dv_ms(self) -> float:
        """Exact total remaining vacuum delta-v (m/s) across active and future stages."""
        return stage_dv_ms(self.ctx, total=True)

    def stage_number(self, stage: str | int | None) -> int | None:
        """Resolve a named stage (ordered launch -> last) or integer into a KSP stage number."""
        if stage is None or isinstance(stage, int):
            return stage
        lowered = [s.lower() for s in self.stages]
        key = stage.lower()
        if key not in lowered:
            raise ValueError(f"Unknown stage '{stage}'. Configured stages: {self.stages}")
        idx = lowered.index(key)
        return len(self.stages) - 1 - idx

    def stage_to(self, stage: str | int) -> None:
        """Drop stages until current_stage reaches the target stage."""
        target = self.stage_number(stage)
        assert target is not None
        while self.current_stage > target:
            log.info("Staging %d -> %d (%s).", self.current_stage, self.current_stage - 1, stage)
            self.vessel.control.activate_next_stage()
            time.sleep(1.5)

    def set_vessel_type(self, vessel_type: str) -> None:
        """Ensure active vessel type matches contract requirements (e.g. 'probe', 'relay', 'lander')."""
        target = getattr(self.ctx.sc.VesselType, vessel_type.lower())
        if self.vessel.type != target:
            log.info("Setting vessel type %s -> %s.", self.vessel.type.name, target.name)
            self.vessel.type = target

    def deploy_payload(self) -> None:
        """Deploy solar panels and antennas."""
        deploy_solar_and_antennas(self.ctx)

    def start_scansat(self) -> None:
        """Start all SCANsat scanners aboard the vessel."""
        start_scansat_scanners(self.ctx)

    def launch_to_orbit(
        self,
        alt_km: float = 100.0,
        inc_deg: float = 0.0,
        stop_at: str | int | None = None,
        fairing_alt_km: float = 55.0,
        deploy_panels: bool = True,
        deploy_antennas: bool = True,
    ) -> Outcome:
        """Launch from the pad into a circular parking orbit using MechJeb."""
        stop_stage = self.stage_number(stop_at)
        if stop_stage is None:
            stop_stage = 0
        cfg = AscentConfig(
            alt_km=alt_km,
            inclination=inc_deg,
            stop_stage=stop_stage,
            fairing_alt_km=fairing_alt_km,
            deploy_panels=deploy_panels,
            deploy_antennas=deploy_antennas,
        )
        ok = _launch_to_orbit(self.ctx, cfg, dry_run=self.mission.dry_run, auto_yes=True)
        if not ok:
            return Failed(reason="Launch to orbit did not achieve target periapsis.")
        if not self.mission.dry_run and (deploy_panels or deploy_antennas):
            deploy_solar_and_antennas(self.ctx)
        return Ok(detail=self.ctx.status_line())

    def warp_to_soi(self, target_body: str, lead_s: float = 30.0) -> None:
        """Auto-warp cleanly across an SOI transition into target_body."""
        warp.warp_to_soi(self.ctx, target_body, lead_s=lead_s)

    def warp_to_altitude(self, alt_km: float, falling: bool = True, lead_s: float = 10.0) -> None:
        """Auto-warp smoothly to a target altitude (e.g. 150 km reentry interface)."""
        warp.warp_to_altitude(self.ctx, alt_km, falling=falling, lead_s=lead_s)

    def stop_warp(self) -> None:
        """Cleanly stop any active rails or physics warp."""
        warp.stop(self.ctx)

    def transfer_to(
        self,
        body_name: str,
        pe_km: float = 30.0,
        autostage_stop: str | int | None = None,
    ) -> Outcome:
        """Hohmann transfer to body_name, course correction, SOI warp, and entry Pe guard."""
        stop = self.stage_number(autostage_stop)

        if self.body_name != body_name:
            # Ensure target body is always selected (needed if resuming --from transfer mid-coast).
            if body_name in self.ctx.sc.bodies:
                self.ctx.sc.target_body = self.ctx.sc.bodies[body_name]

            nxt = self.vessel.orbit.next_orbit
            if nxt is None or nxt.body.name != body_name:
                # If already on a high transfer ellipse (missed target SOI slightly), try fine-tune
                # course correction first before planning a brand-new Hohmann transfer.
                target_sma = self.ctx.sc.bodies[body_name].orbit.semi_major_axis
                if self.vessel.orbit.apoapsis > target_sma * 0.7:
                    log.info("High orbit with no %s encounter yet — attempting midcourse intercept.", body_name)
                    try:
                        res = course_correction(
                            self.ctx,
                            final_pe_km=pe_km,
                            execute=True,
                            wait_comms=True,
                            autostage_stop=stop,
                        )
                        if not isinstance(res, Ok):
                            return res
                    except RuntimeError as exc:
                        log.warning("Midcourse intercept failed (%s); falling back to fresh transfer.", exc)

            nxt = self.vessel.orbit.next_orbit
            if nxt is None or nxt.body.name != body_name:
                res = transfer_to_body(
                    self.ctx,
                    body_name,
                    plan_capture=False,
                    execute=True,
                    wait_comms=True,
                    autostage_stop=stop,
                )
                if not isinstance(res, Ok):
                    return res

            nxt = self.vessel.orbit.next_orbit
            if nxt is None or nxt.body.name != body_name:
                log.info("Transfer burn missed %s SOI — running course correction to intercept.", body_name)
                try:
                    res = course_correction(
                        self.ctx,
                        final_pe_km=pe_km,
                        execute=True,
                        wait_comms=True,
                        autostage_stop=stop,
                    )
                    if not isinstance(res, Ok):
                        return res
                except RuntimeError as exc:
                    return Failed(reason=f"No {body_name} encounter after transfer ({exc}).")

            nxt = self.vessel.orbit.next_orbit
            if nxt is None or nxt.body.name != body_name:
                return Failed(reason=f"No {body_name} SOI encounter achieved on current trajectory.")

            pred_pe = nxt.periapsis_altitude / 1000.0
            log.info("Predicted %s Pe = %.1f km (target %.0f km).", body_name, pred_pe, pe_km)
            if pred_pe < max(15.0, pe_km * 0.5) or pred_pe > max(120.0, pe_km * 4.0):
                try:
                    res = course_correction(
                        self.ctx,
                        final_pe_km=pe_km,
                        execute=True,
                        wait_comms=True,
                        autostage_stop=stop,
                    )
                    if not isinstance(res, Ok):
                        return res
                except RuntimeError as exc:
                    log.info("Course correction skipped (%s); SOI entry guard will adjust Pe.", exc)

            self.warp_to_soi(body_name)

        # SOI entry safety guard (MechJeb CourseCorrection can undershoot target Pe).
        cur_pe_km = self.vessel.orbit.periapsis_altitude / 1000.0
        min_safe = max(12.0, pe_km - 12.0)
        max_safe = max(80.0, pe_km * 2.5)
        if cur_pe_km < min_safe or cur_pe_km > max_safe:
            log.info("SOI entry Pe %.1f km outside [%.0f, %.0f] km — adjusting to %.0f km.", cur_pe_km, min_safe, max_safe, pe_km)
            res = _change_periapsis(
                self.ctx,
                pe_km,
                time_ref="x_from_now",
                lead_time=45.0,
                execute=True,
                wait_comms=True,
                autostage_stop=stop,
            )
            if not isinstance(res, Ok):
                return res

        return Ok(detail=self.ctx.status_line())

    def circularize(
        self,
        at: str = "periapsis",
        autostage_stop: str | int | None = None,
    ) -> Outcome:
        """Circularize orbit at 'periapsis' or 'apoapsis' via MechJeb."""
        stop = self.stage_number(autostage_stop)
        res = _circularize(self.ctx, time_ref=at, execute=True, wait_comms=True, autostage_stop=stop)
        clear_nodes(self.ctx)
        return res

    def change_apoapsis(
        self,
        alt_km: float,
        at: str = "periapsis",
        autostage_stop: str | int | None = None,
    ) -> Outcome:
        stop = self.stage_number(autostage_stop)
        return _change_apoapsis(self.ctx, alt_km, time_ref=at, execute=True, wait_comms=True, autostage_stop=stop)

    def change_periapsis(
        self,
        alt_km: float,
        at: str = "apoapsis",
        autostage_stop: str | int | None = None,
    ) -> Outcome:
        stop = self.stage_number(autostage_stop)
        return _change_periapsis(self.ctx, alt_km, time_ref=at, execute=True, wait_comms=True, autostage_stop=stop)

    def change_inclination(
        self,
        inc_deg: float,
        at: str = "eq_ascending",
        lead_time: float = 30.0,
        autostage_stop: str | int | None = None,
    ) -> Outcome:
        stop = self.stage_number(autostage_stop)
        return _change_inclination(
            self.ctx,
            inc_deg,
            time_ref=at,
            lead_time=lead_time,
            execute=True,
            wait_comms=True,
            autostage_stop=stop,
        )

    def resonant_orbit(
        self,
        numerator: int,
        denominator: int,
        at: str = "apoapsis",
        autostage_stop: str | int | None = None,
    ) -> Outcome:
        stop = self.stage_number(autostage_stop)
        return _resonant_orbit(
            self.ctx,
            numerator,
            denominator,
            time_ref=at,
            execute=True,
            wait_comms=True,
            autostage_stop=stop,
        )

    def land(
        self,
        lat: float | None = None,
        lon: float | None = None,
        biome: str | None = None,
        exclude_biomes: tuple[str, ...] = (),
        daylight: str = "prefer",
        touchdown_speed: float = 0.5,
    ) -> Outcome:
        """Land on the current body using MechJeb Landing Guidance (auto-picks flat site if omitted)."""
        if lat is None or lon is None:
            try:
                lat, lon = pick_flat_site(
                    self.ctx,
                    biome=biome,
                    exclude_biomes=exclude_biomes,
                    daylight=daylight,
                )
            except RuntimeError as exc:
                return Failed(reason=str(exc))
        return land_on_body(
            self.ctx,
            lat=lat,
            lon=lon,
            touchdown_speed=touchdown_speed,
            deploy_gears=True,
            deploy_chutes=False,
            autowarp=True,
            wait_comms=True,
        )

    def do_science(
        self,
        experiments: Iterable[str] | None = ALL,
        on_data: str | Callable[[object, object, ScienceResult], None] = KEEP,
        force: bool = True,
        one_per_type: bool = True,
    ) -> list[ScienceResult]:
        """Run selected science experiments and handle each result via on_data (KEEP, TRANSMIT, COLLECT, or callback)."""
        return run_science(
            self.ctx,
            experiments=experiments,
            on_data=on_data,
            force=force,
            one_per_type=one_per_type,
        )

    def sweep_orbital_science(
        self,
        experiments: Iterable[str] | None = (GRAVIOLI,),
        on_data: str | Callable[[object, object, ScienceResult], None] = COLLECT,
        min_science: float = 1.0,
        target_count: int = 7,
        max_orbits: float = 3.0,
        warp_factor: int = 3,
    ) -> list[ScienceResult]:
        """Cruise in orbit, auto-detect unscanned biomes, run selected science, and collect into Return Unit."""
        return _sweep_orbital_science(
            self.ctx,
            experiments=experiments,
            on_data=on_data,
            min_science=min_science,
            target_count=target_count,
            max_orbits=max_orbits,
            warp_factor=warp_factor,
        )

    def liftoff_to_orbit(self, alt_km: float = 25.0, heading_deg: float = 90.0) -> Outcome:
        """Lift off from an airless body into circular orbit via MechJeb Smart A.S.S. + Maneuver Planner."""
        self.ctx.wait_for_comms()
        return airless_liftoff_to_orbit(self.ctx, target_alt_km=alt_km, heading_deg=heading_deg)

    def return_to_kerbin(
        self,
        pe_km: float = 38.0,
        interface_alt_km: float = 150.0,
        autostage_stop: str | int | None = None,
    ) -> Outcome:
        """Burn home from a moon, auto-warp to Kerbin SOI, trim reentry Pe, and warp to interface."""
        stop = self.stage_number(autostage_stop)

        if self.body_name != "Kerbin":
            res = moon_return(
                self.ctx,
                kerbin_pe_km=pe_km,
                execute=True,
                wait_comms=True,
                autostage_stop=stop,
            )
            clear_nodes(self.ctx)
            if not isinstance(res, Ok):
                return res
            self.warp_to_soi("Kerbin")

        cur_pe_km = self.vessel.orbit.periapsis_altitude / 1000.0
        if cur_pe_km < max(25.0, pe_km - 10.0) or cur_pe_km > pe_km + 10.0:
            log.info("Trimming Kerbin reentry Pe %.1f km -> %.0f km.", cur_pe_km, pe_km)
            res = _change_periapsis(
                self.ctx,
                pe_km,
                time_ref="x_from_now",
                lead_time=45.0,
                execute=True,
                wait_comms=True,
                autostage_stop=stop,
            )
            if not isinstance(res, Ok):
                return res

        self.warp_to_altitude(interface_alt_km, falling=True)
        return Ok(detail=self.ctx.status_line())

    def reenter_and_land(
        self,
        pe_km: float = 38.0,
        collect_science: bool = True,
        decouple: bool = True,
        arm_chutes_alt_km: float = 15.0,
    ) -> Outcome:
        """Collect science, brake with leftover fuel, decouple return pod, hold SAS retrograde, and land."""
        _reenter_and_land(
            self.ctx,
            target_pe_km=pe_km,
            decouple_before_entry=decouple,
            collect_science=collect_science,
            brake_with_remaining_fuel=True,
            arm_chutes_alt_km=arm_chutes_alt_km,
            auto_yes=True,
        )
        return Ok(detail=self.ctx.vessel.situation.name)

    def rendezvous(
        self,
        target_name: str,
        body: str | None = None,
        distance_m: float = 50.0,
        autostage_stop: str | int | None = None,
    ) -> Outcome:
        """Match orbit and pull up near a target vessel using MechJeb Rendezvous Autopilot."""
        target = find_vessel_in_soi(self.ctx, target_name, body_name=body or self.body_name)
        stop = self.stage_number(autostage_stop)
        return rendezvous_with_target(
            self.ctx,
            target,
            desired_distance=distance_m,
            autostage_stop=stop,
        )

    def hand_over(self, message: str) -> None:
        """Disarm autopilots and hand control to the player until they press ENTER."""
        self.mission.disarm_all()
        self.mission.wait_for_player(f"HANDOVER: {message}")

    def abort(self, message: str) -> None:
        """Disarm autopilots and abort the mission cleanly."""
        self.mission.disarm_all()
        raise MissionAbort(message)
