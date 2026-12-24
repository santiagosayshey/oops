"""Helios 2 heavy Mk4 SSTO Spaceplane fleet implementation."""

from __future__ import annotations

import time

from ..aircraft import AircraftPidConfig, AuthoritySchedule
from ..craft import Craft
from ..log import get_logger
from ..outcomes import Outcome
from ..spaceplane import _disable_auto_mode_switch
from ..specs import HELIOS_2, StageSpec

log = get_logger("fleet.helios2")

HELIOS2_PID = AircraftPidConfig(
    pit_kp=2.0,
    pit_ki=0.50,
    pit_kd=0.25,
    rol_kp=0.40,
    rol_ki=0.02,
    rol_kd=0.35,
    yaw_kp=0.70,
    yaw_ki=0.01,
    yaw_kd=0.25,
    acc_kp=0.30,
    acc_ki=0.15,
    acc_kd=0.05,
)

HELIOS2_AUTH = AuthoritySchedule(
    pitch_q_ref_kpa=7.5,
    pitch_min_pct=25.0,
    pitch_max_pct=100.0,
    roll_q_ref_kpa=5.5,
    roll_min_pct=20.0,
    roll_max_pct=55.0,
    yaw_q_ref_kpa=7.5,
    yaw_min_pct=25.0,
    yaw_max_pct=65.0,
)


def _configure_brakes(vessel, *, rear_brake_pct: float = 45.0) -> int:
    """Set 0% brakes on front nose gear (+Y forward of CoM) and `rear_brake_pct` on rear mains."""
    ref = vessel.reference_frame
    configured = 0
    for wh in vessel.parts.wheels:
        if not getattr(wh, "has_brakes", False):
            continue
        fwd_m = float(wh.part.position(ref)[1])
        target = 0.0 if fwd_m > 0.0 else float(rear_brake_pct)
        if abs(float(wh.brakes) - target) > 0.5:
            wh.brakes = target
        configured += 1
    return configured


def _configure_control_surfaces(vessel) -> int:
    """Enforce deterministic pitch/roll/yaw axis roles on Helios 2 control surfaces."""
    ref = vessel.reference_frame
    configured = 0
    for cs in vessel.parts.control_surfaces:
        name = cs.part.name
        if name == "airbrake1":
            continue
        if name == "oopsBigSElevonLarge":
            roles = (True, False, False)
        elif name == "wingShuttleElevon2":
            roles = (True, True, False)
        elif name == "oopsBigSElevonSmall":
            roles = (False, True, False)
        elif name == "wingShuttleRudder":
            # Forward of CoM (+Y in vessel frame) = canards (pitch); aft = twin tail fins (yaw).
            fwd_m = float(cs.part.position(ref)[1])
            roles = (True, False, False) if fwd_m > 0.0 else (False, False, True)
        else:
            continue
        p, r, y = roles
        if cs.pitch_enabled != p:
            cs.pitch_enabled = p
        if cs.roll_enabled != r:
            cs.roll_enabled = r
        if cs.yaw_enabled != y:
            cs.yaw_enabled = y
        configured += 1
    return configured


def _set_nose_shield(vessel, part_name: str, *, open_shield: bool) -> bool:
    """Idempotently open or close the `mk4nose-docking` nose cone shield."""
    changed = False
    for part in vessel.parts.with_name(part_name):
        dp = getattr(part, "docking_port", None)
        if dp is not None and getattr(dp, "has_shield", False):
            want_shielded = not open_shield
            if bool(dp.shielded) != want_shielded:
                dp.shielded = want_shielded
                changed = True
            continue
        target_ev = "open" if open_shield else "close"
        for mod in part.modules:
            if mod.name != "ModuleAnimateGeneric":
                continue
            for ev in mod.event_list:
                if target_ev in ev.gui_name.lower() and ev.active:
                    ev.trigger()
                    changed = True
                    break
    return changed


def _set_bays(vessel, part_names: tuple[str, ...], *, open_bay: bool) -> int:
    """Idempotently open or close cargo/service bays matching `part_names`."""
    changed = 0
    for part_name in part_names:
        for part in vessel.parts.with_name(part_name):
            bay = getattr(part, "cargo_bay", None)
            if bay is not None and bool(bay.open) != open_bay:
                bay.open = open_bay
                changed += 1
    return changed


def _solar_panel_state(sp) -> str:
    """Return lowercased kRPC DeployableState enum name (or '' if unavailable)."""
    return str(getattr(getattr(sp, "state", None), "name", "") or "").lower()


def _wait_solar_panels(
    panels: list,
    predicate,
    *,
    timeout_s: float = 10.0,
    poll_s: float = 0.25,
) -> bool:
    """Poll `panels` until `predicate(panels)` holds or `timeout_s` elapses."""
    if predicate(panels):
        return True
    deadline = time.monotonic() + timeout_s
    max_polls = max(1, int(round(timeout_s / poll_s)))
    for _ in range(max_polls):
        time.sleep(poll_s)
        if predicate(panels):
            return True
        if time.monotonic() >= deadline:
            break
    return bool(predicate(panels))


def _set_solar_panels(vessel, part_name: str, *, deployed: bool) -> int:
    """Idempotently extend or retract deployable solar panels matching `part_name`."""
    changed = 0
    for part in vessel.parts.with_name(part_name):
        sp = getattr(part, "solar_panel", None)
        if sp is None or not sp.deployable:
            continue
        state_name = _solar_panel_state(sp)
        if deployed:
            if not bool(sp.deployed) and state_name not in ("deploying", "deployed", "extending", "extended"):
                sp.deployed = True
                changed += 1
        elif bool(sp.deployed) or state_name in ("deployed", "deploying", "extended", "extending"):
            sp.deployed = False
            changed += 1
    return changed


def _retract_solar_panels_and_wait(
    vessel,
    part_name: str,
    *,
    timeout_s: float = 10.0,
    poll_s: float = 0.25,
) -> int:
    """Wait for any unfolding panels, command retract, and wait until retracted before closing bay."""
    panels = [
        sp
        for part in vessel.parts.with_name(part_name)
        if (sp := getattr(part, "solar_panel", None)) is not None and sp.deployable
    ]
    if not panels:
        return 0

    if any(_solar_panel_state(sp) in ("deploying", "extending") for sp in panels):
        settled = _wait_solar_panels(
            panels,
            lambda ps: all(_solar_panel_state(p) not in ("deploying", "extending") for p in ps),
            timeout_s=timeout_s,
            poll_s=poll_s,
        )
        if not settled:
            log.warning("%s still unfolding after %.1f s — commanding retract anyway.", part_name, timeout_s)

    retracted = _set_solar_panels(vessel, part_name, deployed=False)
    retracting_now = sum(1 for sp in panels if _solar_panel_state(sp) == "retracting")
    if retracted == 0 and retracting_now == 0:
        return 0

    has_state = any(_solar_panel_state(sp) != "" for sp in panels)
    if has_state:
        stowed = _wait_solar_panels(
            panels,
            lambda ps: all(_solar_panel_state(p) in ("retracted", "broken") for p in ps),
            timeout_s=timeout_s,
            poll_s=poll_s,
        )
        if not stowed:
            log.warning("%s did not reach retracted state within %.1f s — closing bay.", part_name, timeout_s)
    else:
        time.sleep(2.0)
    return max(retracted, retracting_now)


class Helios2:
    """Helios 2 Mk4 SSTO Spaceplane controller satisfying the `Spaceplane` protocol."""

    SPEC: StageSpec = HELIOS_2
    DRONE_CORE_PART: str = "mk4drone-1"
    COCKPIT_PART: str = "mk4cockpit-1"
    DOCKING_NOSE_PART: str = "mk4nose-docking"
    CARGO_BAY_PART: str = "mk4cargo-1"
    CARGO_BAY_PARTS: tuple[str, ...] = ("mk4cargo-1", "mk4cargo-2")
    SERVICE_BAY_PART: str = "mk4servicebay-1"
    SOLAR_PANEL_PART: str = "solarPanelSP10L"
    DISH_PART: str = "mediumDishAntenna"
    DRAG_CHUTE_PARTS: tuple[str, ...] = ("oops-prs-radial-2",)
    TAIL_STRIKE_DEG: float = 14.6
    HEAVY_MASS_T: float = 160.0

    PID: AircraftPidConfig = HELIOS2_PID
    AUTH: AuthoritySchedule = HELIOS2_AUTH

    def __init__(self, craft: Craft) -> None:
        self.craft = craft

    def _is_heavy(self, heavy: bool | None = None) -> bool:
        if heavy is not None:
            return bool(heavy)
        return (self.craft.vessel.mass / 1000.0) >= self.HEAVY_MASS_T

    def _flight_control_part(self) -> str:
        v = self.craft.vessel
        if len(v.crew) > 0 and v.parts.with_name(self.COCKPIT_PART):
            return self.COCKPIT_PART
        return self.DRONE_CORE_PART

    def preflight(self, *, max_crew: int | None = 0) -> None:
        """Verify Helios 2 vessel identity, set flight control point, configure CUTLASS/fuel cells, and stow payload."""
        self.craft.require_vessel(part_name=self.DRONE_CORE_PART, max_crew=max_crew)
        self.craft.set_control_from(self._flight_control_part())
        if not self.craft.mission.dry_run:
            switched = self.craft.set_engine_mode("AirBreathing", auto_switch=False)
            started_cells = self.craft.start_fuel_cells(fuel="LiquidFuel")
            surfaces = _configure_control_surfaces(self.craft.vessel)
            brakes = _configure_brakes(self.craft.vessel, rear_brake_pct=45.0)
            self.stow_payload()
            log.info(
                "Helios 2 systems ready: switched %d engine(s) -> AirBreathing, started %d fuel-cell converter(s), configured %d control surface(s), %d gear brake(s) (0%%/45%%).",
                switched,
                started_cells,
                surfaces,
                brakes,
            )
        v = self.craft.vessel
        log.info(
            "Helios 2 preflight ready (%d parts, mass %.1f t, LiquidFuel %.0f) — tap T (SAS) anytime for manual takeover.",
            len(v.parts.all),
            v.mass / 1000.0,
            v.resources.amount("LiquidFuel"),
        )

    def deploy_solar(self) -> None:
        """Open the Mk4 service bay and extend the stowed SP-10L solar panels."""
        v = self.craft.vessel
        opened = _set_bays(v, (self.SERVICE_BAY_PART,), open_bay=True)
        if opened:
            time.sleep(2.5)
        deployed = _set_solar_panels(v, self.SOLAR_PANEL_PART, deployed=True)
        if opened or deployed:
            log.info("Helios 2 solar deployed (%d service bay(s), %d solar panel(s)).", opened, deployed)

    def stow_solar(self, *, close_service_bay: bool = True) -> None:
        """Retract the SP-10L solar panels, wait until stowed, and optionally close the Mk4 service bay."""
        v = self.craft.vessel
        retracted = _retract_solar_panels_and_wait(v, self.SOLAR_PANEL_PART)
        closed = _set_bays(v, (self.SERVICE_BAY_PART,), open_bay=False) if close_service_bay else 0
        if retracted or closed:
            log.info("Helios 2 solar stowed (%d solar panel(s), %d service bay(s)).", retracted, closed)

    def deploy_payload(
        self,
        *,
        open_bay: bool = True,
        deploy_dish: bool = True,
        deploy_solar: bool = False,
    ) -> None:
        """Open Mk4 cargo/service bays and extend the medium comms dish and/or SP-10L solar panels."""
        v = self.craft.vessel
        opened_cargo = _set_bays(v, self.CARGO_BAY_PARTS, open_bay=True) if open_bay else 0
        opened_service = (
            _set_bays(v, (self.SERVICE_BAY_PART,), open_bay=True) if (deploy_dish or deploy_solar) else 0
        )
        if opened_cargo or opened_service:
            time.sleep(1.5)
        deployed_dish = 0
        if deploy_dish:
            for part in v.parts.with_name(self.DISH_PART):
                ant = getattr(part, "antenna", None)
                if ant is not None and ant.deployable and not ant.deployed:
                    ant.deployed = True
                    deployed_dish += 1
        deployed_solar = _set_solar_panels(v, self.SOLAR_PANEL_PART, deployed=True) if deploy_solar else 0
        if opened_cargo or opened_service or deployed_dish or deployed_solar:
            log.info(
                "Helios 2 payload deployed (%d cargo bay(s), %d service bay(s), %d dish(es), %d solar panel(s)).",
                opened_cargo,
                opened_service,
                deployed_dish,
                deployed_solar,
            )

    def stow_payload(self) -> None:
        """Retract solar panels and comms dish, then close cargo/service bays plus the docking nose shield."""
        v = self.craft.vessel
        if _retract_solar_panels_and_wait(v, self.SOLAR_PANEL_PART):
            self.craft.stow_payload(retract_panels=True, retract_antennas=True, close_bays=False)
        self.craft.stow_payload(retract_panels=True, retract_antennas=True, close_bays=True)
        if _set_nose_shield(v, self.DOCKING_NOSE_PART, open_shield=False):
            log.info("Closed %s docking nose shield.", self.DOCKING_NOSE_PART)

    def prepare_for_docking(self) -> None:
        """Open the `mk4nose-docking` shield, switch control point to the docking nose, and shut down active engines."""
        v = self.craft.vessel
        if _set_nose_shield(v, self.DOCKING_NOSE_PART, open_shield=True):
            log.info("Opened %s docking nose shield.", self.DOCKING_NOSE_PART)
            time.sleep(1.5)
        matches = v.parts.with_name(self.DOCKING_NOSE_PART)
        if matches and any(m.name == "ModuleDockingNode" for m in matches[0].modules):
            self.craft.set_control_from(self.DOCKING_NOSE_PART)
        else:
            log.warning("%s missing ModuleDockingNode — keeping current control point.", self.DOCKING_NOSE_PART)
        if not self.craft.mission.dry_run:
            shutdown = 0
            for eng in v.parts.engines:
                if eng.active:
                    eng.active = False
                    shutdown += 1
            if shutdown:
                log.info("Shut down %d active engine(s) for docking safety.", shutdown)

    def prepare_for_reentry(self) -> None:
        """Stow dish/bay/nose-shield, restore flight control point, and lock CUTLASS engines active in ClosedCycle."""
        self.stow_payload()
        self.craft.set_control_from(self._flight_control_part())
        if not self.craft.mission.dry_run:
            self.craft.set_engine_mode("ClosedCycle", auto_switch=False)
            self.craft.activate_engines(part_name=self.SPEC.engine_part)
        disabled = _disable_auto_mode_switch(self.craft.vessel)
        if disabled:
            log.info("Disabled auto_mode_switch on %d multimodal engine(s) for reentry.", disabled)

    def takeoff(
        self,
        *,
        heading_deg: float | None = 90.0,
        climb_alt_m: float = 1800.0,
        cruise_speed_ms: float = 185.0,
        max_warp: int = 4,
        user_warp: bool = True,
    ) -> Outcome:
        """Fly a Helios 2 runway takeoff and climb with calibrated PIDs and dynamic authority schedule."""
        rotate_ms = 92.0 if self._is_heavy() else 72.0
        return self.craft.takeoff_runway(
            heading_deg=heading_deg,
            rotate_speed_ms=rotate_ms,
            rotate_pitch_deg=7.0,
            climb_alt_m=climb_alt_m,
            cruise_speed_ms=cruise_speed_ms,
            climb_vs_ms=18.0,
            gear_retract_alt_m=45.0,
            pitch_up_limit=12.0,
            pitch_down_limit=10.0,
            roll_limit=22.0,
            ground_roll_smart_ass=True,
            pid_config=self.PID,
            authority_schedule=self.AUTH,
            engine_part=self.SPEC.engine_part,
            max_warp=max_warp,
            user_warp=user_warp,
        )

    def to_orbit(
        self,
        *,
        alt_km: float = 100.0,
        inc_deg: float = 0.0,
        max_warp: int = 4,
        user_warp: bool = True,
    ) -> Outcome:
        """Fly Helios 2 SSTO ascent to circular Kerbin orbit."""
        return self.craft.ssto_to_orbit(
            alt_km=alt_km,
            inc_deg=inc_deg,
            rotate_speed_ms=92.0,
            rotate_pitch_deg=7.0,
            pitch_up_limit=12.0,
            climb_pitch_deg=18.0,
            speedrun_alt_km=15.0,
            max_skin_temp_k=1850.0,
            pid_config=self.PID,
            authority_schedule=self.AUTH,
            engine_part=self.SPEC.engine_part,
            max_warp=max_warp,
            user_warp=user_warp,
        )

    def rendezvous(
        self,
        target_name: str,
        *,
        body: str | None = None,
        max_phasing_orbits: int | None = None,
        early_standoff_m: float | None = 600.0,
    ) -> Outcome:
        """Rendezvous Helios 2 with `target_name`, stopping early at `early_standoff_m` to avoid heavy close-in flips."""
        return self.craft.rendezvous(
            target_name,
            body=body,
            max_phasing_orbits=max_phasing_orbits,
            early_standoff_m=early_standoff_m,
        )

    def align_gate(
        self,
        gate_key: str,
        *,
        transit_alt_m: float = 1800.0,
        transit_speed_ms: float = 185.0,
        descent_km: float = 18.0,
        max_warp: int = 4,
        user_warp: bool = True,
    ) -> Outcome:
        """Align Helios 2 with a named runway approach gate using heavy-safe gate speed, PIDs, and authority schedule."""
        gate_spd = 125.0 if self._is_heavy() else None
        return self.craft.align_approach_gate(
            gate_key,
            transit_alt_m=transit_alt_m,
            transit_speed_ms=transit_speed_ms,
            gate_speed_ms=gate_spd,
            descent_km=descent_km,
            roll_limit=22.0,
            pid_config=self.PID,
            authority_schedule=self.AUTH,
            max_warp=max_warp,
            user_warp=user_warp,
        )

    def cruise_to(
        self,
        lat_deg: float,
        lon_deg: float,
        *,
        alt_m: float = 1800.0,
        speed_ms: float = 160.0,
        arrival_km: float = 2.0,
        min_agl_m: float = 600.0,
        max_warp: int = 4,
        user_warp: bool = True,
    ) -> Outcome:
        """Cruise Helios 2 along great-circle bearing with calibrated PIDs and dynamic authority schedule."""
        return self.craft.cruise_to_coords(
            lat_deg,
            lon_deg,
            alt_m=alt_m,
            speed_ms=speed_ms,
            arrival_km=arrival_km,
            climb_vs_ms=10.0,
            roll_limit=22.0,
            min_agl_m=min_agl_m,
            pid_config=self.PID,
            authority_schedule=self.AUTH,
            max_warp=max_warp,
            user_warp=user_warp,
        )

    def land_at_runway(
        self,
        runway_query: str = "KSC",
        *,
        prefer_end: str | None = "27",
        heavy: bool | None = None,
        glideslope_deg: float = 4.5,
        max_warp: int = 2,
        user_warp: bool = True,
    ) -> Outcome:
        """Autoland Helios 2 on a runway with mass-aware speeds, tail-strike pitch clamp, PIDs, and authority schedule."""
        is_heavy = self._is_heavy(heavy)
        v_app, v_td = (108.0, 92.0) if is_heavy else (78.0, 64.0)
        return self.craft.autoland_runway(
            runway_query,
            prefer_end=prefer_end,
            glideslope_deg=glideslope_deg,
            approach_speed_ms=v_app,
            touchdown_speed_ms=v_td,
            gear_deploy_km=6.0,
            reverse_thrust=False,
            pid_config=self.PID,
            authority_schedule=self.AUTH,
            pitch_up_limit=12.0,
            pitch_down_limit=8.0,
            roll_limit=12.0,
            progressive_brakes=(45.0, 130.0),
            drag_chute_parts=self.DRAG_CHUTE_PARTS,
            max_warp=max_warp,
            user_warp=user_warp,
        )

    def return_to_ksc(
        self,
        *,
        runway_end: str = "auto",
        glideslope_deg: float = 4.5,
        max_warp: int = 4,
        user_warp: bool = True,
    ) -> Outcome:
        """Fly Helios 2 lifting reentry (4-band AoA), AirBreathing recovery, and KSC autoland (after deorbit_to_ksc)."""
        return self.craft.land_spaceplane_at_ksc(
            glideslope_deg=glideslope_deg,
            approach_speed_ms=78.0,
            touchdown_speed_ms=64.0,
            runway_end=runway_end,
            pid_config=self.PID,
            authority_schedule=self.AUTH,
            pitch_up_limit=12.0,
            pitch_down_limit=8.0,
            roll_limit=12.0,
            approach_roll_limit=35.0,
            reverse_thrust=False,
            progressive_brakes=(45.0, 130.0),
            drag_chute_parts=self.DRAG_CHUTE_PARTS,
            engine_part=self.SPEC.engine_part,
            max_warp=max_warp,
            user_warp=user_warp,
        )
