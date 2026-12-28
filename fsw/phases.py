"""Thin phase-first mission orchestration over `Craft` and `fsw.specs` (`1 actor = 1 stage`)."""

from __future__ import annotations

import math
import time
from typing import Callable, Iterable, Sequence

from .bodies import body_spec
from .connection import dv_provider, stage_dv_map
from .craft import Craft
from .log import get_logger
from .maneuver import clear_nodes
from .mission import Mission
from .outcomes import Ok, ScienceResult
from .payload import _is_in_atmosphere, _wait_for_bays
from .reentry import _has_fixed_omni_antenna, classify_parachute_role
from .rendezvous import find_vessel_in_soi
from .science import ALL, COLLECT, DEFAULT_BOX_PARTS
from .specs import (
    CANONICAL_STAGES,
    MissionContract,
    ScienceCapable,
    StageSpec,
    compute_sm_sep_bias_deg,
)
from . import warp

log = get_logger("phases")

_G0 = 9.80665
_SURFACE_PLANE_ALIGN_MAX_DEG = 1.5
_RESOURCE_DENSITY_T: dict[str, float] = {
    "LiquidFuel": 0.005,
    "Oxidizer": 0.005,
    "SolidFuel": 0.0075,
    "MonoPropellant": 0.004,
    "Ablator": 0.001,
    "LqdHydrogen": 0.00007085,
    "LqdMethane": 0.0004256,
    "XenonGas": 0.0001,
    "Ore": 0.01,
    "Snacks": 0.001,
}


def _as_stages(stages: StageSpec | Sequence[StageSpec] | None) -> tuple[StageSpec, ...]:
    if stages is None:
        return ()
    if isinstance(stages, StageSpec):
        return (stages,)
    return tuple(stages)


def _has_part(vessel, part_name: str) -> bool:
    return bool(vessel.parts.with_name(part_name))


def _set_stage_control(craft: Craft, stage: StageSpec) -> bool:
    """Set vessel control point to `stage.control_part`, falling back to `fallback_probe_part`."""
    if stage.control_part is not None and craft.set_control_from(stage.control_part):
        return True
    if stage.fallback_probe_part is not None and craft.set_control_from(stage.fallback_probe_part):
        return True
    return False


def _live_propellant_mass_t(vessel, resource_names: tuple[str, ...]) -> float:
    """Return total mass (t) of `resource_names` currently onboard `vessel`."""
    if not resource_names:
        return 0.0
    total_t = 0.0
    res = vessel.resources
    for rname in resource_names:
        try:
            amt = float(res.amount(rname))
        except Exception:
            amt = 0.0
        if amt > 0.0:
            total_t += amt * _RESOURCE_DENSITY_T.get(rname, 0.005)
    return total_t


def _open_shielded_docking_port(vessel, port_part: str) -> bool:
    """Idempotently open a shielded docking port matching `port_part` (or any shielded port)."""
    changed = False
    ports = list(getattr(vessel.parts, "docking_ports", ()) or ())
    matching = [dp for dp in ports if getattr(getattr(dp, "part", None), "name", None) == port_part]
    targets = matching if matching else ports
    for dp in targets:
        if getattr(dp, "has_shield", False) and getattr(dp, "shielded", False):
            dp.shielded = False
            changed = True
            log.info("Opened shielded docking port (%s).", getattr(dp.part, "title", port_part))
    if not changed:
        for part in vessel.parts.with_name(port_part):
            for mod in getattr(part, "modules", ()) or ():
                if mod.name != "ModuleAnimateGeneric":
                    continue
                for ev in getattr(mod, "event_list", ()) or ():
                    if "open" in ev.gui_name.lower() and ev.active:
                        ev.trigger()
                        changed = True
                        log.info("Opened docking shield via PAW event on %s.", part.title)
                        break
    if changed:
        time.sleep(1.5)
    return changed


def _dot3(a: tuple[float, float, float], b: tuple[float, float, float]) -> float:
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def _cross3(a: tuple[float, float, float], b: tuple[float, float, float]) -> tuple[float, float, float]:
    return (
        a[1] * b[2] - a[2] * b[1],
        a[2] * b[0] - a[0] * b[2],
        a[0] * b[1] - a[1] * b[0],
    )


def _norm3(vec: tuple[float, float, float]) -> tuple[float, float, float]:
    mag = math.sqrt(_dot3(vec, vec))
    return (0.0, 0.0, 0.0) if mag < 1e-12 else (vec[0] / mag, vec[1] / mag, vec[2] / mag)


def _surface_launch_heading(
    craft: Craft,
    *,
    target: str | None,
    body_name: str,
    inc_deg: float,
) -> float:
    """Compute airless surface liftoff heading (deg), optionally warping to an in-plane window under `target`."""
    ctx = craft.ctx
    v = ctx.vessel
    body = v.orbit.body
    srf = body.reference_frame

    if target is None:
        if abs(inc_deg) < 0.05:
            return 90.0
        try:
            lat_deg = float(v.flight(srf).latitude)
        except Exception:
            lat_deg = 0.0
        cos_lat = max(1e-6, math.cos(math.radians(lat_deg)))
        ratio = max(-1.0, min(1.0, math.cos(math.radians(abs(inc_deg))) / cos_lat))
        beta = math.degrees(math.asin(ratio))
        return (beta if inc_deg >= 0.0 else (180.0 - beta)) % 360.0

    tgt = find_vessel_in_soi(ctx, target, body_name=body_name)
    non_rot = body.non_rotating_reference_frame
    tgt_inc_deg = math.degrees(float(tgt.orbit.inclination))
    eff_inc = min(tgt_inc_deg, 180.0 - tgt_inc_deg)
    h_hat = _norm3(_cross3(tuple(tgt.position(non_rot)), tuple(tgt.velocity(non_rot))))
    if h_hat == (0.0, 0.0, 0.0):
        return 90.0

    if getattr(getattr(v, "situation", None), "name", "") == "landed" and not craft.mission.dry_run:
        fl = v.flight(srf)
        lat, lon = float(fl.latitude), float(fl.longitude)
        effective_max_err = max(_SURFACE_PLANE_ALIGN_MAX_DEG, max(0.0, abs(lat) - eff_inc) + 1.0)
        r_hat = _norm3(tuple(v.position(non_rot)))
        err_now = math.degrees(math.asin(min(1.0, abs(_dot3(r_hat, h_hat)))))
        if err_now > effective_max_err and getattr(ctx, "autowarp", True):
            k_hat = _norm3(tuple(body.surface_position(90.0, 0.0, non_rot)))
            r_z = _dot3(r_hat, k_hat)
            r_eq = (r_hat[0] - r_z * k_hat[0], r_hat[1] - r_z * k_hat[1], r_hat[2] - r_z * k_hat[2])
            rho = math.sqrt(_dot3(r_eq, r_eq))
            if rho >= 1e-4:
                e1 = (r_eq[0] / rho, r_eq[1] / rho, r_eq[2] / rho)
                p_here = tuple(body.surface_position(lat, lon, non_rot))
                p_east = tuple(body.surface_position(lat, lon + 1.0, non_rot))
                d_east = (p_east[0] - p_here[0], p_east[1] - p_here[1], p_east[2] - p_here[2])
                dk = _dot3(d_east, k_hat)
                de1 = _dot3(d_east, e1)
                e2 = _norm3(
                    (
                        d_east[0] - dk * k_hat[0] - de1 * e1[0],
                        d_east[1] - dk * k_hat[1] - de1 * e1[1],
                        d_east[2] - dk * k_hat[2] - de1 * e1[2],
                    )
                )
                rot_period = float(body.rotational_period)
                if rot_period > 60.0 and e2 != (0.0, 0.0, 0.0):
                    omega = (2.0 * math.pi) / rot_period
                    best_dt = 0
                    best_err = err_now
                    for dt in range(30, int(rot_period) + 1, 30):
                        ang = omega * dt
                        c, s = math.cos(ang), math.sin(ang)
                        r_dt = (
                            r_z * k_hat[0] + rho * (c * e1[0] + s * e2[0]),
                            r_z * k_hat[1] + rho * (c * e1[1] + s * e2[1]),
                            r_z * k_hat[2] + rho * (c * e1[2] + s * e2[2]),
                        )
                        err_dt = math.degrees(math.asin(min(1.0, abs(_dot3(r_dt, h_hat)))))
                        if err_dt < best_err:
                            best_err = err_dt
                            best_dt = dt
                        elif best_err <= effective_max_err and err_dt > best_err:
                            break
                    if best_dt > 20:
                        log.info(
                            "Warping %.1f min on %s surface for in-plane window under '%s' (%.2f -> %.2f deg).",
                            best_dt / 60.0,
                            body_name,
                            tgt.name,
                            err_now,
                            best_err,
                        )
                        warp.warp_to(ctx, ctx.sc.ut + float(best_dt), lead_s=10.0, label=f"{body_name} launch window")

    fl = v.flight(srf)
    lat, lon = float(fl.latitude), float(fl.longitude)
    r_hat = _norm3(tuple(v.position(non_rot)))
    t_hat = _norm3(_cross3(h_hat, r_hat))
    if r_hat == (0.0, 0.0, 0.0) or t_hat == (0.0, 0.0, 0.0):
        return 90.0
    p_here = tuple(body.surface_position(lat, lon, non_rot))
    p_east = tuple(body.surface_position(lat, lon + 0.5, non_rot))
    d_e = (p_east[0] - p_here[0], p_east[1] - p_here[1], p_east[2] - p_here[2])
    er = _dot3(d_e, r_hat)
    east_hat = _norm3((d_e[0] - er * r_hat[0], d_e[1] - er * r_hat[1], d_e[2] - er * r_hat[2]))
    p_n = (
        tuple(body.surface_position(lat + 0.5, lon, non_rot))
        if lat <= 89.0
        else tuple(body.surface_position(lat - 0.5, lon, non_rot))
    )
    sign_n = 1.0 if lat <= 89.0 else -1.0
    d_n = (sign_n * (p_n[0] - p_here[0]), sign_n * (p_n[1] - p_here[1]), sign_n * (p_n[2] - p_here[2]))
    nr = _dot3(d_n, r_hat)
    ne = _dot3(d_n, east_hat)
    north_hat = _norm3(
        (
            d_n[0] - nr * r_hat[0] - ne * east_hat[0],
            d_n[1] - nr * r_hat[1] - ne * east_hat[1],
            d_n[2] - nr * r_hat[2] - ne * east_hat[2],
        )
    )
    if east_hat == (0.0, 0.0, 0.0) or north_hat == (0.0, 0.0, 0.0):
        return 90.0
    heading = math.degrees(math.atan2(_dot3(t_hat, east_hat), _dot3(t_hat, north_hat))) % 360.0
    log.info(
        "Target '%s' (inc=%.1f deg) at lat=%+.2f deg -> inertial tangent liftoff heading %.1f deg.",
        tgt.name,
        tgt_inc_deg,
        lat,
        heading,
    )
    return heading


# --- Stage query & propulsion helpers ---


def is_stage_attached(craft: Craft, stage: StageSpec) -> bool:
    """Return True if any unambiguous identity marker part of `stage` is present on the active vessel."""
    parts = stage.identity_parts()
    if not parts:
        return False
    v = craft.vessel
    return any(_has_part(v, name) for name in parts)


def is_solo(
    craft: Craft,
    stages: StageSpec | Sequence[StageSpec] = (),
    *,
    forbid: StageSpec | Sequence[StageSpec] = (),
) -> bool:
    """Return True when zero docking ports are docked and no external or forbidden stage markers are attached."""
    v = craft.vessel
    docked_state = getattr(getattr(craft.ctx.sc, "DockingPortState", None), "docked", None)
    for dp in getattr(v.parts, "docking_ports", ()) or ():
        try:
            state = getattr(dp, "state", None)
        except Exception:
            # kRPC throws InvalidOperationException on decoupled PreAttached ports with no docked_part.
            continue
        if docked_state is not None and state == docked_state:
            return False
        if str(getattr(state, "name", "")).lower() == "docked":
            return False

    for bad in _as_stages(forbid):
        if is_stage_attached(craft, bad):
            return False

    allowed = _as_stages(stages)
    if allowed:
        allowed_names = {st.name for st in allowed}
        allowed_identity = {p for st in allowed for p in st.identity_parts()}
        for st in allowed:
            if st.engine_part:
                allowed_identity.add(st.engine_part)
            if st.recoverable is not None and st.recoverable.leg_part:
                allowed_identity.add(st.recoverable.leg_part)
        for ext in CANONICAL_STAGES:
            if ext.name in allowed_names:
                continue
            exclusive = [p for p in ext.identity_parts() if p not in allowed_identity]
            if any(_has_part(v, p) for p in exclusive):
                return False
    return True


def safe_stages(craft: Craft, stages: StageSpec | Sequence[StageSpec]) -> int:
    """Shut down active engines belonging to `stages` (filtered by engine_part and engine_parent)."""
    total = 0
    for st in _as_stages(stages):
        if st.engine_part is None:
            continue
        total += craft.shutdown_engines(part_name=st.engine_part, parent_name=st.engine_parent)
    return total


def arm_stage(
    craft: Craft,
    actor: StageSpec,
    *,
    passive: StageSpec | Sequence[StageSpec] = (),
    disable_crossfeed: bool = True,
    rcs: bool = False,
) -> None:
    """Safe passive stages, lock docking crossfeed, set `actor` control point, configure RCS, and activate only `actor` engines."""
    if not craft.mission.dry_run:
        try:
            craft.vessel.control.throttle = 0.0
        except Exception:
            pass
        try:
            craft.vessel.control.rcs = bool(rcs)
        except Exception:
            pass
    safe_stages(craft, passive)
    if disable_crossfeed:
        craft.disable_docking_crossfeed()
    _set_stage_control(craft, actor)
    if actor.engine_part is not None:
        craft.activate_engines(part_name=actor.engine_part, parent_name=actor.engine_parent)


def deploy_stages(craft: Craft, stages: StageSpec | Sequence[StageSpec]) -> tuple[int, int]:
    """Extend deployable solar panels and antennas parented to `stages`' `deploy_parent_parts`."""
    stage_list = _as_stages(stages)
    allowed_parents = {parent for st in stage_list for parent in st.deploy_parent_parts}
    if not allowed_parents:
        return 0, 0
    v = craft.vessel
    panels = 0
    for sp in getattr(v.parts, "solar_panels", ()) or ():
        parent = getattr(sp.part, "parent", None)
        if sp.deployable and not sp.deployed and parent is not None and parent.name in allowed_parents:
            sp.deployed = True
            panels += 1
    antennas = 0
    for ant in getattr(v.parts, "antennas", ()) or ():
        parent = getattr(ant.part, "parent", None)
        if ant.deployable and not ant.deployed and parent is not None and parent.name in allowed_parents:
            ant.deployed = True
            antennas += 1
    if panels or antennas:
        names = ", ".join(st.name for st in stage_list)
        log.info("Deployed %d solar panel(s) and %d antenna(s) on [%s].", panels, antennas, names)
    return panels, antennas


def stage_dv_ms(craft: Craft, stage: StageSpec) -> float:
    """Return vacuum delta-v (m/s) for `stage` via MechJeb stage_stats, Stock VesselDeltaV, KER, or Tsiolkovsky."""
    v = craft.vessel
    stage_engines = []
    if stage.engine_part is not None:
        for eng in getattr(v.parts, "engines", ()) or ():
            if eng.part.name != stage.engine_part:
                continue
            if stage.engine_parent is not None:
                parent = getattr(eng.part, "parent", None)
                if parent is None or parent.name != stage.engine_parent:
                    continue
            stage_engines.append(eng)

    stage_nums = {int(eng.part.stage) for eng in stage_engines}
    stage_is_active = any(getattr(eng, "active", False) is True for eng in stage_engines)
    stage_is_inactive = bool(stage_engines) and not stage_is_active

    def _lookup_stage_map(by_stage: dict[int, float]) -> float:
        if stage_is_active:
            cur = int(craft.current_stage)
            if cur in by_stage:
                return by_stage[cur]
        dv = sum(by_stage.get(s, 0.0) for s in stage_nums)
        if dv > 0.0:
            return dv
        if stage_is_active:
            cur = int(craft.current_stage)
            if cur not in stage_nums:
                return by_stage.get(cur, 0.0)
        return 0.0

    if stage_nums:
        dv_info = stage_dv_map(craft.ctx, atmo=False, vessel=v)
        if dv_info is not None:
            _provider, by_stage, _total = dv_info
            dv = _lookup_stage_map(by_stage)
            if dv > 0.0 or stage_is_active:
                return dv
        else:
            try:
                ker = getattr(craft.ctx.conn, "kerbal_engineer_redux", None)
                if ker is not None and getattr(ker, "available", False) is True:
                    for row in list(ker.stages(v)):
                        if int(row.number) in stage_nums and float(row.delta_v) > 1.0:
                            return float(row.delta_v)
            except Exception:
                pass

    if not stage_is_inactive:
        cur_dv = float(craft.stage_dv_ms)
        if cur_dv > 1.0:
            return cur_dv

    lander = stage.lander
    if lander is not None and lander.dry_mass_t > 0.0 and lander.vac_isp_s > 0.0 and lander.tank_parts:
        tank_set = set(lander.tank_parts)
        prop_t = 0.0
        for part in getattr(v.parts, "all", ()) or ():
            if part.name not in tank_set:
                continue
            for res_name in lander.prop_resources:
                try:
                    amt = float(part.resources.amount(res_name))
                except Exception:
                    amt = 0.0
                if amt > 0.0:
                    density = _RESOURCE_DENSITY_T.get(res_name, lander.prop_density_t_per_unit)
                    prop_t += amt * density
        if prop_t > 0.0:
            dry = float(lander.dry_mass_t)
            return float(lander.vac_isp_s) * _G0 * math.log((dry + prop_t) / dry)

    return 0.0


def _resolve_stop_stage_optional(craft: Craft, upper_stage: StageSpec) -> int | None:
    """Resolve MechJeb `stop_stage` candidate for `upper_stage`, or None if no matching parts exist."""
    v = craft.vessel
    dec_matches = []
    if upper_stage.interstage_decoupler is not None:
        raw_decs = list(v.parts.with_name(upper_stage.interstage_decoupler))
        if upper_stage.decoupler_neighbor is not None:
            for part in raw_decs:
                neighbors = {c.name for c in (getattr(part, "children", ()) or ())}
                parent = getattr(part, "parent", None)
                if parent is not None:
                    neighbors.add(parent.name)
                if upper_stage.decoupler_neighbor in neighbors:
                    dec_matches.append(part)
        else:
            dec_matches = raw_decs

    eng_matches = []
    if upper_stage.engine_part is not None:
        for eng in getattr(v.parts, "engines", ()) or ():
            part = eng.part
            if part.name != upper_stage.engine_part:
                continue
            if upper_stage.engine_parent is not None:
                parent = getattr(part, "parent", None)
                if parent is None or parent.name != upper_stage.engine_parent:
                    continue
            eng_matches.append(part)

    candidates = [int(p.stage) for p in (*dec_matches, *eng_matches)]
    if candidates:
        return max(0, min(candidates))
    return None


def _stage_engine_stages(
    vessel,
    stage: StageSpec,
    *,
    allow_unparented_fallback: bool = False,
) -> set[int]:
    """Return KSP stage indices of engines belonging to `stage` on `vessel`."""
    if stage.engine_part is None:
        return set()
    engines = list(getattr(vessel.parts, "engines", ()) or ())
    by_part = [eng for eng in engines if getattr(getattr(eng, "part", None), "name", None) == stage.engine_part]
    if not by_part:
        return set()
    if stage.engine_parent is not None:
        parent_matched = [
            eng
            for eng in by_part
            if getattr(getattr(eng.part, "parent", None), "name", None) == stage.engine_parent
        ]
        if parent_matched or not allow_unparented_fallback:
            by_part = parent_matched
    return {int(eng.part.stage) for eng in by_part}


def _docking_port_crossfeed_enabled(dp) -> bool:
    """Return True if fuel crossfeed is enabled on docking port `dp` (PAW event check with Part.crossfeed fallback)."""
    part = getattr(dp, "part", None)
    if part is None:
        return False
    saw_cf_event = False
    for mod in getattr(part, "modules", ()) or ():
        if getattr(mod, "name", "") not in ("ModuleDockingNode", "ModuleToggleCrossfeed"):
            continue
        for ev in getattr(mod, "event_list", ()) or ():
            gui = str(getattr(ev, "gui_name", "") or "").lower()
            if "disable crossfeed" in gui:
                saw_cf_event = True
                if bool(getattr(ev, "active", False)):
                    return True
            elif "enable crossfeed" in gui:
                saw_cf_event = True
                if bool(getattr(ev, "active", False)):
                    return False
    if saw_cf_event:
        return False
    return getattr(part, "crossfeed", False) is True


def _part_identity(part) -> int:
    """Return a stable integer identity for a live kRPC or mock Part."""
    obj_id = getattr(part, "_object_id", None)
    return int(obj_id) if isinstance(obj_id, int) and not isinstance(obj_id, bool) else id(part)


def _is_behind_isolated_port(dp, isolated_port_ids: set[int]) -> bool:
    """Return True if docking port `dp` sits downstream of a crossfeed-disabled carrier port."""
    if not isolated_port_ids:
        return False
    part = getattr(dp, "part", None)
    anc = getattr(part, "parent", None)
    seen: set[int] = set()
    while anc is not None:
        anc_id = _part_identity(anc)
        if anc_id in seen:
            break
        seen.add(anc_id)
        if anc_id in isolated_port_ids:
            return True
        anc = getattr(anc, "parent", None)
    return False


def _finite_positive(val: object) -> float:
    if isinstance(val, (int, float)) and not isinstance(val, bool):
        fval = float(val)
        if math.isfinite(fval) and fval > 0.0:
            return fval
    return 0.0


def _stock_vacuum_dv(vessel) -> float:
    """Return stock kRPC total vacuum delta-v (m/s) from `Vessel.vacuum_delta_v`."""
    try:
        return _finite_positive(getattr(vessel, "vacuum_delta_v", None))
    except Exception:
        return 0.0


def resolve_stop_stage(craft: Craft, upper_stage: StageSpec) -> int:
    """Resolve MechJeb `stop_stage` for `upper_stage` from interstage decoupler/neighbor and engine/parent."""
    resolved = _resolve_stop_stage_optional(craft, upper_stage)
    if resolved is not None:
        return resolved

    if getattr(getattr(craft.vessel, "situation", None), "name", "") == "pre_launch":
        craft.abort(
            f"Cannot resolve stop_stage for '{upper_stage.name}' on launch pad "
            f"(decoupler={upper_stage.interstage_decoupler}, engine={upper_stage.engine_part})."
        )
    return max(0, int(craft.current_stage))


def verify_contract(
    craft: Craft,
    contract: MissionContract | None = None,
    *,
    check_staging: bool = True,
    abort_on_fail: bool = True,
) -> list[str]:
    """Run live pre-launch pad verification against `contract` (hardware, mass, staging, dV, crew, RCS/EC, attitude)."""
    resolved = contract if contract is not None else getattr(craft.mission, "contract", None)
    if not isinstance(resolved, MissionContract):
        return []
    contract = resolved

    v = craft.vessel
    sit = str(getattr(getattr(v, "situation", None), "name", "") or "")
    if sit != "pre_launch":
        log.info("Pre-launch contract check skipped for '%s' (in flight: %s).", contract.craft, sit or "unknown")
        return []

    issues: list[str] = []
    lv = contract.launch_stage
    lv_stages = contract.lv_stages
    is_ssto = bool(lv is not None and lv.is_ssto)

    # 1. Stage hardware presence (control/fallback, engine, decoupler, identity markers).
    for st in contract.stages:
        reported: set[str] = set()
        safety_owned = {
            p
            for p in (
                st.les_part,
                st.reentry.heat_shield_part if st.reentry is not None else None,
            )
            if p
        }
        if st.control_part is not None and not _has_part(v, st.control_part):
            if not (st.fallback_probe_part is not None and _has_part(v, st.fallback_probe_part)):
                fb = f" (or fallback '{st.fallback_probe_part}')" if st.fallback_probe_part else ""
                issues.append(f"Stage '{st.name}' missing control part '{st.control_part}'{fb}")
                reported.add(st.control_part)
                if st.fallback_probe_part is not None:
                    reported.add(st.fallback_probe_part)
        for role, part_name in (
            ("engine", st.engine_part),
            ("interstage decoupler", st.interstage_decoupler),
        ):
            if part_name is not None and part_name not in reported and not _has_part(v, part_name):
                issues.append(f"Stage '{st.name}' missing {role} part '{part_name}'")
                reported.add(part_name)
        for ident in st.identity_parts():
            if ident in reported or ident in safety_owned:
                continue
            if st.control_part is not None and ident in (st.control_part, st.fallback_probe_part):
                continue
            if not _has_part(v, ident):
                issues.append(f"Stage '{st.name}' missing identity part '{ident}'")
                reported.add(ident)

    # 2. Live payload mass bounds (accounting for 0.1 t per launch clamp).
    raw_mass = getattr(v, "mass", 0.0)
    live_mass_kg = float(raw_mass) if isinstance(raw_mass, (int, float)) and not isinstance(raw_mass, bool) else 0.0
    live_vessel_mass_t = live_mass_kg / 1000.0
    if lv is not None and lv.launch is not None and live_vessel_mass_t > 0.0:
        clamps = list(getattr(v.parts, "launch_clamps", ()) or ())
        clamp_mass_t = 0.1 * len(clamps)
        booster_wet_t = sum(st.wet_mass_t for st in lv_stages)
        if booster_wet_t > 0.0:
            est_payload_t = max(0.0, live_vessel_mass_t - clamp_mass_t - booster_wet_t)
            if est_payload_t > lv.launch.max_payload_t + 0.5:
                issues.append(
                    f"Payload mass {est_payload_t:.1f} t exceeds {lv.name} max {lv.launch.max_payload_t:.1f} t"
                )

    # 3. Live staging order (catches merged S1/S2 subassemblies).
    stop_stage: int | None = None
    if check_staging and lv is not None and not is_ssto and len(lv_stages) >= 2:
        s1_spec = lv_stages[0]
        upper_stage = lv_stages[-1]
        stop_stage = _resolve_stop_stage_optional(craft, upper_stage)
        cur_stage = int(craft.current_stage)
        if stop_stage is None:
            issues.append(
                f"Cannot resolve stop_stage for '{upper_stage.name}' on launch pad "
                f"(decoupler={upper_stage.interstage_decoupler}, engine={upper_stage.engine_part})"
            )
        else:
            s1_eng_stages = _stage_engine_stages(
                v,
                s1_spec,
                allow_unparented_fallback=(s1_spec.engine_part != upper_stage.engine_part),
            )
            if stop_stage >= cur_stage:
                issues.append(
                    f"Staging order invalid: {upper_stage.name} stop_stage ({stop_stage}) >= current_stage ({cur_stage})"
                )
            elif s1_eng_stages and stop_stage in s1_eng_stages:
                issues.append(
                    f"Staging order invalid: {s1_spec.name} and {upper_stage.name} appear merged in stage {stop_stage}"
                )
            elif s1_eng_stages and stop_stage > min(s1_eng_stages):
                issues.append(
                    f"Staging order invalid: {upper_stage.name} (stage {stop_stage}) fires before "
                    f"{s1_spec.name} (stage {min(s1_eng_stages)})"
                )
            elif not s1_eng_stages and stop_stage == cur_stage - 1:
                issues.append(
                    f"Staging order invalid: {upper_stage.name} stop_stage ({stop_stage}) equals liftoff stage "
                    f"{cur_stage - 1} — S1 and S2 appear merged in the same stage"
                )
            elif stop_stage <= 0 and any(
                st.engine_part is not None
                or st.interstage_decoupler is not None
                or st.les_part is not None
                or (st.reentry is not None and bool(st.reentry.chute_parts))
                for st in contract.payload_stages
            ):
                issues.append(
                    f"Staging order invalid: {upper_stage.name} stop_stage ({stop_stage}) <= 0 with staged payload above it"
                )

    # 4. Live stock vacuum / KER delta-v closure (non-SSTO rockets).
    rem_dv = 0.0
    if lv is not None and lv.launch is not None and not is_ssto:
        try:
            ker_rem_dv = float(craft.remaining_dv_ms)
        except Exception:
            ker_rem_dv = 0.0
        raw_atmo = getattr(getattr(getattr(v, "orbit", None), "body", None), "has_atmosphere", None)
        if isinstance(raw_atmo, bool):
            in_atmosphere = raw_atmo
        else:
            cur_bspec = body_spec(craft.body_name)
            in_atmosphere = bool(cur_bspec.has_atmosphere) if cur_bspec is not None else False
        stock_vac_dv = _stock_vacuum_dv(v) if in_atmosphere else 0.0
        if in_atmosphere and stock_vac_dv > 0.0:
            rem_dv = stock_vac_dv
            dv_src = "Vac"
        else:
            rem_dv = ker_rem_dv
            prov = dv_provider(craft.ctx, vessel=v)
            dv_src = {"mechjeb": "MJ", "stock": "Vac", "ker": "KER"}.get(prov or "", "KER")
        req_dv = lv.launch.min_lko_dv_ms + contract.extra_lv_dv_ms
        if rem_dv > 0.0 and rem_dv < req_dv:
            issues.append(
                f"Total {dv_src} dV {rem_dv:.0f} m/s below required {req_dv:.0f} m/s "
                f"({lv.launch.min_lko_dv_ms:.0f} + {contract.extra_lv_dv_ms:.0f} extra)"
            )

    # 5. Crew manifest & passenger pod seating.
    raw_crew_count = getattr(v, "crew_count", None)
    if isinstance(raw_crew_count, (int, float)) and not isinstance(raw_crew_count, bool):
        crew_count = int(raw_crew_count)
    else:
        crew_count = len(list(getattr(v, "crew", ()) or ()))
    if crew_count < contract.min_crew or crew_count > contract.max_crew:
        issues.append(
            f"Crew count {crew_count} outside contract range [{contract.min_crew}, {contract.max_crew}]"
        )

    primary_pod_name: str | None = None
    for st in contract.stages:
        if (
            st.control_part is not None
            and (st.reentry is not None or st.les_part is not None or st.spaceplane is not None)
            and _has_part(v, st.control_part)
        ):
            primary_pod_name = st.control_part
            break
    if primary_pod_name is None:
        root_part = getattr(v.parts, "root", None)
        root_name = getattr(root_part, "name", None)
        if isinstance(root_name, str) and root_name:
            root_cap = getattr(root_part, "crew_capacity", 0)
            root_crew = list(getattr(root_part, "crew", ()) or ())
            if (isinstance(root_cap, int) and root_cap > 0) or root_crew:
                primary_pod_name = root_name

    if primary_pod_name is not None:
        allowed_pod_parts = {primary_pod_name} | {
            st.control_part
            for st in contract.stages
            if st.control_part is not None
            and (st.reentry is not None or st.les_part is not None or st.spaceplane is not None)
        }
        checked_passenger_parts: set[str] = set()
        for st in contract.stages:
            if st.control_part is None or st.control_part in allowed_pod_parts:
                continue
            if st.control_part in checked_passenger_parts:
                continue
            checked_passenger_parts.add(st.control_part)
            for part in v.parts.with_name(st.control_part):
                seated = list(getattr(part, "crew", ()) or ())
                if len(seated) > 0:
                    issues.append(
                        f"Unexpected crew ({len(seated)}) seated in passenger stage '{st.name}' on launch pad"
                    )
                    break

    # 6. Docking crossfeed guard.
    forbids_crossfeed = any(
        st.docking is not None and not st.docking.allow_crossfeed for st in contract.stages
    )
    if forbids_crossfeed:
        all_dps = list(getattr(v.parts, "docking_ports", ()) or ())
        # Generic SSTO cargo contracts (without declared payload stages) allow carried station
        # modules to retain internal crossfeed when isolated behind a crossfeed-disabled bay port.
        isolated_port_ids: set[int] = (
            {
                _part_identity(dp.part)
                for dp in all_dps
                if getattr(dp, "part", None) is not None and not _docking_port_crossfeed_enabled(dp)
            }
            if (is_ssto and not contract.payload_stages)
            else set()
        )
        cf_ports = [
            getattr(dp.part, "title", None) or getattr(dp.part, "name", "docking port")
            for dp in all_dps
            if _docking_port_crossfeed_enabled(dp) and not _is_behind_isolated_port(dp, isolated_port_ids)
        ]
        if cf_ports:
            issues.append(
                f"Docking port crossfeed ENABLED on {', '.join(cf_ports)} (disable crossfeed in VAB PAW)"
            )

    # 7. RCS monopropellant & EC charge.
    needs_rcs = any(st.docking is not None and st.docking.has_rcs for st in contract.stages)
    if needs_rcs:
        try:
            raw_mp = v.resources.amount("MonoPropellant")
            mp = float(raw_mp) if isinstance(raw_mp, (int, float)) and not isinstance(raw_mp, bool) else 0.0
        except Exception:
            mp = 0.0
        if mp <= 0.0:
            issues.append("Docking stage requires RCS (has_rcs=True) but MonoPropellant is empty")

    try:
        raw_ec = v.resources.amount("ElectricCharge")
        raw_ec_max = v.resources.max("ElectricCharge")
        ec = float(raw_ec) if isinstance(raw_ec, (int, float)) and not isinstance(raw_ec, bool) else 0.0
        ec_max = (
            float(raw_ec_max)
            if isinstance(raw_ec_max, (int, float)) and not isinstance(raw_ec_max, bool)
            else 0.0
        )
    except Exception:
        ec, ec_max = 0.0, 0.0
    if ec_max > 0.0 and (ec / ec_max) < 0.90:
        issues.append(
            f"ElectricCharge {ec:.0f}/{ec_max:.0f} ({(ec / ec_max) * 100.0:.0f}%) below 90% pad minimum"
        )

    # 8. Declared safety hardware (LES, heat shield, reentry parachutes).
    for st in contract.stages:
        if st.les_part is not None and not _has_part(v, st.les_part):
            issues.append(f"Stage '{st.name}' missing declared LES part '{st.les_part}'")
        if st.reentry is not None:
            if st.reentry.heat_shield_part is not None and not _has_part(v, st.reentry.heat_shield_part):
                issues.append(
                    f"Stage '{st.name}' missing declared heat shield '{st.reentry.heat_shield_part}'"
                )
            for chute in st.reentry.chute_parts:
                if chute and not _has_part(v, chute):
                    issues.append(f"Stage '{st.name}' missing declared chute part '{chute}'")
        if st.science is not None:
            if st.science.science_boxes > 0:
                seen_boxes: set[int] = set()
                for bp in st.science.box_parts:
                    if not bp:
                        continue
                    for p in v.parts.with_name(bp):
                        seen_boxes.add(_part_identity(p))
                if len(seen_boxes) < st.science.science_boxes:
                    issues.append(
                        f"Stage '{st.name}' requires >= {st.science.science_boxes} ScienceBox part(s), "
                        f"found {len(seen_boxes)}"
                    )
            for bay_part in st.science.bay_parts:
                if bay_part and not _has_part(v, bay_part):
                    issues.append(f"Stage '{st.name}' missing declared science bay part '{bay_part}'")

    # 9. Upright pad attitude (vertical rockets only, not SSTOs).
    if not is_ssto:
        try:
            fl = v.flight()
            raw_pitch = getattr(fl, "pitch", None)
            if isinstance(raw_pitch, (int, float)) and not isinstance(raw_pitch, bool):
                pad_pitch = float(raw_pitch)
                if math.isfinite(pad_pitch) and pad_pitch < 60.0:
                    ctrl_part = getattr(v.parts, "controlling", None)
                    ctrl_name = getattr(ctrl_part, "title", None) or getattr(ctrl_part, "name", "unknown")
                    issues.append(
                        f"Pad control point '{ctrl_name}' is not upright (pitch {pad_pitch:.1f} deg < 60.0 deg)"
                    )
        except Exception:
            pass

    if not issues:
        dv_str = "SSTO" if is_ssto else (f"{rem_dv:.0f} m/s" if rem_dv > 0.0 else "-")
        log.info(
            "PAD PREFLIGHT GO [%s]: stages=%d | mass=%.1f t | dV=%s | crew=%d (%d..%d) | stop_stage=%s",
            contract.craft,
            len(contract.stages),
            live_vessel_mass_t,
            dv_str,
            crew_count,
            contract.min_crew,
            contract.max_crew,
            stop_stage if stop_stage is not None else "-",
        )
        return []

    checklist = "\n".join(f"  - {item}" for item in issues)
    log.error(
        "PAD PREFLIGHT NO-GO [%s] (%d issue(s)):\n%s",
        contract.craft,
        len(issues),
        checklist,
    )
    if abort_on_fail and not craft.mission.dry_run:
        craft.abort(
            f"Pad preflight NO-GO for '{contract.craft}' ({len(issues)} issue(s)): " + "; ".join(issues)
        )
    return issues


# --- Mission phase functions (never hide mission.step(...)) ---


def liftoff(
    craft: Craft,
    body: str,
    *,
    stages: StageSpec | Sequence[StageSpec],
    alt_km: float | None = None,
    inc_deg: float = 0.0,
    payload: StageSpec | Sequence[StageSpec] = (),
    target: str | None = None,
    drop: StageSpec | None = None,
    deploy: StageSpec | Sequence[StageSpec] | None = None,
    stowed: StageSpec | Sequence[StageSpec] = (),
    countdown_s: int = 10,
    hold_down_s: int | None = None,
    turn_start_vel: float | None = None,
    rendezvous_target: str | None = None,
) -> None:
    """Launch from a surface into orbit (dispatches spaceplane, atmospheric rocket, or airless/FITH liftoff)."""
    stage_list = _as_stages(stages)
    payload_list = _as_stages(payload)
    stowed_list = _as_stages(stowed)
    if not stage_list:
        craft.abort("liftoff() requires at least one StageSpec in stages=.")

    bspec = body_spec(body)
    if bspec is None:
        craft.abort(f"Unknown body '{body}' for liftoff.")
    assert bspec is not None

    mc = getattr(craft.mission, "contract", None)
    if isinstance(mc, MissionContract) and getattr(getattr(craft.vessel, "situation", None), "name", "") == "pre_launch":
        verify_contract(craft, mc)

    target_alt_km = float(alt_km) if alt_km is not None else bspec.default_orbit_km
    les_alts = [st.les_alt_km for st in (*payload_list, *stage_list) if st.les_alt_km is not None]
    resolved_les_alt_km: float | None = min(les_alts) if les_alts else None

    first = stage_list[0]
    if first.spaceplane is not None:
        if first.launch is None:
            craft.abort(f"Spaceplane stage '{first.name}' is missing LaunchCapable.")
        if first.spaceplane.fleet_class_name == "Helios2":
            from .fleet.helios2 import Helios2

            outcome = Helios2(craft).to_orbit(alt_km=target_alt_km, inc_deg=inc_deg)
        else:
            outcome = craft.ssto_to_orbit(alt_km=target_alt_km, inc_deg=inc_deg)
        craft.require(outcome, f"{first.name} SSTO ascent to {target_alt_km:.0f} km")
        return

    if bspec.has_atmosphere:
        if first.launch is None:
            craft.abort(f"Stage '{first.name}' is not LaunchCapable for atmospheric liftoff on {bspec.name}.")
        launch_cap = first.launch
        assert launch_cap is not None
        upper_stage = stage_list[-1]
        launch_countdown_s = countdown_s

        if drop is not None:
            if is_stage_attached(craft, drop):
                craft.ctx.wait_for_comms()
                if countdown_s > 0:
                    craft.mission.countdown(countdown_s, label=f"Launching {craft.vessel.name}")
                for ctrl_stage in (*payload_list, upper_stage):
                    if _set_stage_control(craft, ctrl_stage):
                        break
                if not craft.mission.dry_run:
                    try:
                        raw_pitch = getattr(craft.vessel.flight(), "pitch", None)
                    except Exception:
                        raw_pitch = None
                    if (
                        isinstance(raw_pitch, (int, float))
                        and not isinstance(raw_pitch, bool)
                        and math.isfinite(float(raw_pitch))
                        and float(raw_pitch) < 45.0
                    ):
                        craft.abort(
                            f"Cannot separate '{drop.name}' for liftoff: vessel pitch "
                            f"{float(raw_pitch):.1f} deg < 45.0 deg (tipped on surface)."
                        )
                    try:
                        craft.vessel.control.throttle = 0.0
                    except Exception:
                        pass
                    try:
                        craft.vessel.control.sas = True
                    except Exception:
                        pass
                safe_stages(craft, drop)
                dec_part = upper_stage.interstage_decoupler or drop.interstage_decoupler
                dec_nb = (
                    upper_stage.decoupler_neighbor
                    if upper_stage.interstage_decoupler
                    else drop.decoupler_neighbor
                )
                if dec_part is None:
                    craft.abort(
                        f"Cannot decouple '{drop.name}': neither '{upper_stage.name}' nor '{drop.name}' "
                        "defines interstage_decoupler."
                    )
                assert dec_part is not None
                craft.decouple_part(dec_part, neighbor_name=dec_nb, settle_s=0.15)
                if not craft.mission.dry_run and is_stage_attached(craft, drop):
                    craft.abort(f"Stage '{drop.name}' is still attached after decoupling '{dec_part}'.")
                launch_countdown_s = 0
            arm_stage(craft, upper_stage, disable_crossfeed=True)

        stop_stage = resolve_stop_stage(craft, upper_stage)

        for ctrl_stage in (*payload_list, upper_stage):
            if _set_stage_control(craft, ctrl_stage):
                break

        selective_deploy = deploy is not None or bool(stowed_list)
        auto_deploy = not selective_deploy
        fairing_km = launch_cap.fairing_alt_km if launch_cap.fairing_alt_km is not None else 55.0
        hd_s = launch_cap.hold_down_s if hold_down_s is None else hold_down_s
        tsv = launch_cap.turn_start_vel if turn_start_vel is None else turn_start_vel
        drop_unspent_s1 = len(stage_list) >= 2 and not first.is_ssto
        if drop_unspent_s1 and isinstance(mc, MissionContract):
            drop_unspent_s1 = mc.require_suborbital_s1 and not mc.allow_orbital_s1

        craft.require(
            craft.launch_to_orbit(
                alt_km=target_alt_km,
                inc_deg=inc_deg,
                stop_at=stop_stage,
                fairing_alt_km=fairing_km,
                les_alt_km=resolved_les_alt_km,
                deploy_panels=auto_deploy,
                deploy_antennas=auto_deploy,
                open_bays=False,
                countdown_s=launch_countdown_s,
                hold_down_s=hd_s,
                rendezvous_target=rendezvous_target,
                turn_start_vel=tsv,
                drop_unspent_s1=drop_unspent_s1,
            ),
            f"{first.name} ascent to {target_alt_km:.0f} km ({bspec.name})",
        )
        if selective_deploy:
            if deploy is not None:
                deploy_stages(craft, deploy)
            else:
                stowed_names = {st.name for st in stowed_list}
                deploy_targets = tuple(
                    st for st in (upper_stage, *payload_list) if st.name not in stowed_names
                )
                deploy_stages(craft, deploy_targets)
        return

    # Airless-body liftoff (with optional Fire-in-the-Hole separation from `drop`).
    actor = stage_list[-1]
    if actor.lander is None:
        craft.abort(f"Stage '{actor.name}' is not LanderCapable for airless liftoff on {bspec.name}.")
    assert actor.lander is not None
    if not bspec.landable:
        craft.abort(f"Body '{bspec.name}' is not landable.")
    body_g = bspec.surface_gravity / _G0
    if body_g > actor.lander.max_surface_g:
        craft.abort(
            f"Body '{bspec.name}' gravity ({body_g:.2f} g) exceeds {actor.name} limit ({actor.lander.max_surface_g:.2f} g)."
        )

    heading_deg = _surface_launch_heading(craft, target=target, body_name=bspec.name, inc_deg=inc_deg)

    if drop is not None:
        t_comms = time.monotonic()
        craft.ctx.wait_for_comms()
        if target is not None and (time.monotonic() - t_comms) > 30.0:
            log.info("CommNet wait > 30 s — recomputing launch window heading before FITH separation.")
            heading_deg = _surface_launch_heading(craft, target=target, body_name=bspec.name, inc_deg=inc_deg)

        _set_stage_control(craft, actor)
        if not craft.mission.dry_run:
            try:
                craft.vessel.control.throttle = 0.0
            except Exception:
                pass
        safe_stages(craft, drop)

        if is_stage_attached(craft, drop):
            dec_part = actor.interstage_decoupler or drop.interstage_decoupler
            dec_nb = actor.decoupler_neighbor if actor.interstage_decoupler else drop.decoupler_neighbor
            if dec_part is None:
                craft.abort(f"Cannot decouple '{drop.name}': neither '{actor.name}' nor '{drop.name}' defines interstage_decoupler.")
            assert dec_part is not None
            craft.decouple_part(dec_part, neighbor_name=dec_nb, settle_s=0.15)
            if not craft.mission.dry_run and is_stage_attached(craft, drop):
                craft.abort(f"Stage '{drop.name}' is still attached after decoupling '{dec_part}'.")

    arm_stage(craft, actor, disable_crossfeed=True)
    craft.require(
        craft.liftoff_to_orbit(alt_km=target_alt_km, heading_deg=heading_deg, stage_on_liftoff=False),
        f"{actor.name} liftoff to {target_alt_km:.0f} km ({bspec.name})",
    )


def separate(
    mission: Mission,
    craft: Craft,
    *,
    drop: StageSpec,
    retain: StageSpec,
    passive: StageSpec | Sequence[StageSpec] = (),
    prompt: str | None = None,
    deploy: StageSpec | Sequence[StageSpec] | None = None,
    deploy_retained: bool = True,
    next_script: str | None = None,
) -> None:
    """Pause in a re-validating loop until `drop` separates cleanly, then unconditionally arm `retain`."""
    if prompt is not None:
        msg = prompt
    elif drop.transfer is not None and drop.disposable is not None:
        msg = (
            f"Separate {drop.name}, dispose it (target body -> MechJeb Fine Tune -15 km, "
            f"or retrograde to Kerbin Pe < 25 km), then focus {retain.name}.\n"
            "Press Continue once clear."
        )
    else:
        msg = (
            f"Decouple {drop.name} in orbit and focus {retain.name}.\n"
            "Press Continue once clear."
        )
    while is_stage_attached(craft, drop) or (
        retain.identity_parts() and not is_stage_attached(craft, retain)
    ):
        safe_stages(craft, (drop, retain))
        mission.disarm_all()
        mission.wait_for_player(msg, next_script=next_script)
        if mission.dry_run:
            break
    if not mission.dry_run and retain.identity_parts() and not is_stage_attached(craft, retain):
        craft.abort(f"Retained stage '{retain.name}' is not on the active vessel after separation.")

    arm_stage(craft, retain, passive=passive, disable_crossfeed=True)
    if deploy is not None:
        deploy_stages(craft, deploy)
    elif deploy_retained:
        deploy_stages(craft, retain)


def flyby(
    craft: Craft,
    body: str,
    *,
    actor: StageSpec,
    passive: StageSpec | Sequence[StageSpec] = (),
    pe_km: float | None = None,
    align_polar: bool = False,
    match_plane: bool = False,
    max_dv_ms: float | None = None,
    max_wait_s: float | None = None,
) -> None:
    """Plan and execute a Hohmann moon transfer, moon return, or interplanetary transfer via `BodySpec.parent`."""
    if actor.transfer is None:
        craft.abort(f"Stage '{actor.name}' is not TransferCapable for flyby to '{body}'.")

    tgt_spec = body_spec(body)
    if tgt_spec is None:
        craft.abort(f"Unknown target body '{body}' for flyby.")
    assert tgt_spec is not None

    cur_spec = body_spec(craft.body_name)
    if cur_spec is None:
        craft.abort(f"Unknown current body '{craft.body_name}' for flyby.")
    assert cur_spec is not None

    if cur_spec.name == tgt_spec.name:
        log.info("Already in %s SOI — skipping flyby burn.", tgt_spec.name)
        return

    arm_stage(craft, actor, passive=passive, disable_crossfeed=True)

    if tgt_spec.parent == cur_spec.name:
        if match_plane:
            craft.require(
                craft.match_planes(
                    tgt_spec.name,
                    at="rel_highest_ad",
                    min_rel_inc_deg=0.5,
                    max_dv_ms=max_dv_ms,
                    max_wait_s=max_wait_s,
                ),
                f"{actor.name} plane match with {tgt_spec.name}",
            )
        outcome = craft.transfer_to(tgt_spec.name, max_dv_ms=max_dv_ms, max_wait_s=max_wait_s)
    elif tgt_spec.name == "Sun" and cur_spec.parent == "Sun":
        dive_pe = float(pe_km) if pe_km is not None else tgt_spec.default_orbit_km
        outcome = craft.solar_dive(
            pe_km=dive_pe,
            max_dv_ms=max_dv_ms,
            max_wait_s=max_wait_s,
        )
    elif cur_spec.parent == tgt_spec.name:
        ret_pe = (
            float(pe_km)
            if pe_km is not None
            else (tgt_spec.reentry_pe_km if tgt_spec.reentry_pe_km is not None else tgt_spec.default_orbit_km)
        )
        outcome = craft.return_to_kerbin(
            pe_km=ret_pe,
            align_polar=align_polar,
            max_dv_ms=max_dv_ms,
            max_wait_s=max_wait_s,
        )
    elif tgt_spec.parent == "Sun" and cur_spec.parent == "Sun":
        outcome = craft.interplanetary_transfer_to(tgt_spec.name, max_dv_ms=max_dv_ms, max_wait_s=max_wait_s)
    else:
        craft.abort(
            f"Unsupported single-hop flyby route: {cur_spec.name} (parent={cur_spec.parent}) -> "
            f"{tgt_spec.name} (parent={tgt_spec.parent})."
        )
        return

    craft.require(outcome, f"{actor.name} flyby {cur_spec.name} -> {tgt_spec.name}")

    if pe_km is not None and cur_spec.parent != tgt_spec.name and tgt_spec.name != "Sun":
        nxt = getattr(craft.vessel.orbit, "next_orbit", None)
        nxt_body = getattr(getattr(nxt, "body", None), "name", None)
        if nxt_body is not None and nxt_body.lower() == tgt_spec.name.lower():
            craft.require(
                craft.course_correction(float(pe_km), max_dv_ms=max_dv_ms, max_wait_s=max_wait_s),
                f"{actor.name} course correction to {tgt_spec.name} Pe {pe_km:.0f} km",
            )


def solar_dive(
    craft: Craft,
    *,
    actor: StageSpec,
    pe_km: float = 90_000.0,
    passive: StageSpec | Sequence[StageSpec] = (),
    max_dv_ms: float | None = None,
    max_wait_s: float | None = None,
) -> None:
    """Arm `actor` and execute an analytic LKO retrograde solar-dive ejection targeting `pe_km` Sun periapsis."""
    if actor.transfer is None:
        craft.abort(f"Stage '{actor.name}' is not TransferCapable for solar dive.")
    arm_stage(craft, actor, passive=passive, disable_crossfeed=True)
    craft.require(
        craft.solar_dive(pe_km=pe_km, max_dv_ms=max_dv_ms, max_wait_s=max_wait_s),
        f"{actor.name} solar dive to Sun Pe {pe_km:.0f} km",
    )


def solar_pass(
    craft: Craft,
    *,
    actor: StageSpec,
    passive: StageSpec | Sequence[StageSpec] = (),
    exit_alt_km: float = 1_000_000.0,
    trigger_alt_km: float | None = 98_000.0,
    on_below_alt: Callable | None = None,
    nose_at_sun: bool = True,
    max_drift_deg: float = 5.0,
    align_tol_deg: float = 2.0,
    realtime_rate_deg_hr: float = 25.0,
    realtime_alt_km: float | None = 180_000.0,
    warp_to_sun_soi: bool = True,
) -> None:
    """Coast through inner solar periapsis holding the sunshade pointed at the Sun via Smart A.S.S."""
    safe_stages(craft, (actor, *_as_stages(passive)))
    _set_stage_control(craft, actor)
    if warp_to_sun_soi and craft.body_name.lower() != "sun":
        craft.warp_to_soi("Sun")
    craft.require(
        craft.hold_sun_attitude(
            exit_alt_km=exit_alt_km,
            trigger_alt_km=trigger_alt_km,
            on_below_alt=on_below_alt,
            nose_at_sun=nose_at_sun,
            max_drift_deg=max_drift_deg,
            align_tol_deg=align_tol_deg,
            realtime_rate_deg_hr=realtime_rate_deg_hr,
            realtime_alt_km=realtime_alt_km,
        ),
        f"{actor.name} solar pass Sun-pointing hold",
    )


def solar_return(
    craft: Craft,
    *,
    actor: StageSpec,
    passive: StageSpec | Sequence[StageSpec] = (),
    target_body: str = "Kerbin",
    min_sun_pe_km: float = 2_000_000.0,
    max_dv_ms: float | None = None,
    max_wait_s: float | None = None,
) -> None:
    """Arm `actor` and execute a heliocentric apoapsis phasing burn to intercept `target_body` cleanly."""
    if actor.transfer is None:
        craft.abort(f"Stage '{actor.name}' is not TransferCapable for solar return.")
    arm_stage(craft, actor, passive=passive, disable_crossfeed=True)
    craft.require(
        craft.solar_return_phasing(
            target_body=target_body,
            min_sun_pe_km=min_sun_pe_km,
            max_dv_ms=max_dv_ms,
            max_wait_s=max_wait_s,
        ),
        f"{actor.name} heliocentric Ap return phasing to {target_body}",
    )


def capture(
    craft: Craft,
    body: str,
    *,
    actor: StageSpec,
    passive: StageSpec | Sequence[StageSpec] = (),
    alt_km: float | None = None,
    inc_deg: float | None = None,
    ellipse_ap_km: float | None = None,
    circularize: bool = True,
    max_dv_ms: float | None = None,
    warp_to_soi: bool = True,
) -> None:
    """Warp into `body` SOI, optionally trim Pe and adjust inclination economically, and capture (elliptical or circular)."""
    bspec = body_spec(body)
    if bspec is None:
        craft.abort(f"Unknown body '{body}' for capture.")
    assert bspec is not None
    if not circularize and ellipse_ap_km is None:
        craft.abort("capture(circularize=False) requires ellipse_ap_km= to define the capture ellipse.")

    target_alt_km = float(alt_km) if alt_km is not None else bspec.default_orbit_km
    arm_stage(craft, actor, passive=passive, disable_crossfeed=True)

    if warp_to_soi and craft.body_name.lower() != bspec.name.lower():
        cur_bspec = body_spec(craft.body_name)
        if (
            cur_bspec is not None
            and cur_bspec.parent == "Sun"
            and bspec.parent == "Sun"
            and cur_bspec.name != bspec.name
        ):
            craft.warp_to_soi("Sun")
        nxt = getattr(craft.vessel.orbit, "next_orbit", None)
        nxt_body = getattr(getattr(nxt, "body", None), "name", None)
        if nxt_body is None or nxt_body.lower() != bspec.name.lower():
            log.info(
                "No %s SOI encounter on current trajectory (next_orbit=%s) — running course correction to %.0f km Pe.",
                bspec.name,
                nxt_body or "None",
                target_alt_km,
            )
            sc_bodies = getattr(craft.ctx.sc, "bodies", None)
            if isinstance(sc_bodies, dict) and bspec.name in sc_bodies:
                craft.ctx.sc.target_body = sc_bodies[bspec.name]
                if not craft.mission.dry_run:
                    time.sleep(0.2)
            craft.require(
                craft.course_correction(target_alt_km, max_dv_ms=max_dv_ms),
                f"{actor.name} course correction to {bspec.name} ({target_alt_km:.0f} km Pe)",
            )
        else:
            cur_bspec = body_spec(craft.body_name)
            is_parent_return = cur_bspec is not None and cur_bspec.parent == bspec.name
            raw_nxt_pe = getattr(nxt, "periapsis_altitude", None)
            if (
                not is_parent_return
                and isinstance(raw_nxt_pe, (int, float))
                and not isinstance(raw_nxt_pe, bool)
                and math.isfinite(float(raw_nxt_pe))
            ):
                nxt_pe_km = float(raw_nxt_pe) / 1000.0
                pe_lo = target_alt_km * 0.5
                pe_hi = target_alt_km * 3.0
                if nxt_pe_km < pe_lo or nxt_pe_km > pe_hi:
                    log.info(
                        "%s encounter Pe %.0f km outside [%.0f, %.0f] km — running mid-course trim to %.0f km Pe.",
                        bspec.name,
                        nxt_pe_km,
                        pe_lo,
                        pe_hi,
                        target_alt_km,
                    )
                    try:
                        sc_bodies = getattr(craft.ctx.sc, "bodies", None)
                        if isinstance(sc_bodies, dict) and bspec.name in sc_bodies:
                            craft.ctx.sc.target_body = sc_bodies[bspec.name]
                            if not craft.mission.dry_run:
                                time.sleep(0.2)
                        trim_res = craft.course_correction(target_alt_km, max_dv_ms=max_dv_ms)
                        if not isinstance(trim_res, Ok):
                            log.warning(
                                "Mid-course %s Pe trim did not complete (%s) — continuing on existing encounter.",
                                bspec.name,
                                trim_res,
                            )
                            try:
                                clear_nodes(craft.ctx)
                            except Exception:
                                pass
                    except Exception as exc:
                        log.warning(
                            "Mid-course %s Pe trim skipped (%s) — continuing on existing encounter.",
                            bspec.name,
                            exc,
                        )
                        try:
                            clear_nodes(craft.ctx)
                        except Exception:
                            pass
        craft.warp_to_soi(bspec.name)

    if craft.body_name.lower() != bspec.name.lower():
        craft.abort(f"Expected {bspec.name} SOI for capture, currently in {craft.body_name}.")

    orb = craft.vessel.orbit
    pe_km = float(orb.periapsis_altitude) / 1000.0
    ecc = float(orb.eccentricity)
    raw_alt = None
    try:
        raw_alt = getattr(craft.vessel.flight(), "mean_altitude", None)
    except Exception:
        pass
    if isinstance(raw_alt, (int, float)) and not isinstance(raw_alt, bool) and math.isfinite(float(raw_alt)):
        alt_now_km = float(raw_alt) / 1000.0
    else:
        alt_now_km = float(orb.apoapsis_altitude) / 1000.0 if ecc < 1.0 else float("inf")
    pe_tol = max(5.0, 0.15 * target_alt_km)
    pe_needs_trim = pe_km < bspec.atmo_depth_km + 5.0 or abs(pe_km - target_alt_km) > pe_tol
    can_trim_pe = (
        ecc >= 1.0
        or (ecc >= 0.7 and alt_now_km > target_alt_km * 3.0)
        or (
            alt_now_km > max(target_alt_km * 1.1, target_alt_km + 10.0)
            and (pe_km < bspec.atmo_depth_km + 5.0 or _is_near_apoapsis(craft, frac=0.8))
        )
    )
    if can_trim_pe and pe_needs_trim:
        craft.require(
            craft.change_periapsis(target_alt_km, at="x_from_now", lead_time=60.0, max_dv_ms=max_dv_ms),
            f"{actor.name} SOI periapsis trim to {target_alt_km:.0f} km ({bspec.name})",
        )

    if ellipse_ap_km is not None:
        orb = craft.vessel.orbit
        ap_km = float(orb.apoapsis_altitude) / 1000.0
        if float(orb.eccentricity) >= 1.0 or ap_km > float(ellipse_ap_km) * 1.15:
            craft.require(
                craft.change_apoapsis(float(ellipse_ap_km), at="periapsis", max_dv_ms=max_dv_ms),
                f"{actor.name} capture to {ellipse_ap_km:.0f} km Ap ellipse ({bspec.name})",
            )
        if inc_deg is not None:
            cur_inc = math.degrees(float(craft.vessel.orbit.inclination))
            if abs(cur_inc - float(inc_deg)) > 1.0:
                craft.require(
                    craft.change_inclination(float(inc_deg), at="eq_highest_ad", max_dv_ms=max_dv_ms),
                    f"{actor.name} plane change to {inc_deg:.1f} deg ({bspec.name})",
                )
        if circularize:
            craft.require(
                craft.circularize(at="periapsis", max_dv_ms=max_dv_ms),
                f"{actor.name} circularize at {bspec.name} periapsis",
            )
        return

    craft.require(
        craft.circularize(at="periapsis", max_dv_ms=max_dv_ms),
        f"{actor.name} circularize at {bspec.name} periapsis",
    )
    orb = craft.vessel.orbit
    post_pe_km = float(orb.periapsis_altitude) / 1000.0
    post_ap_km = float(orb.apoapsis_altitude) / 1000.0
    if post_pe_km < target_alt_km - pe_tol:
        log.info(
            "Post-capture %s orbit %.1f x %.1f km below target %.0f km — raising to %.0f km.",
            bspec.name,
            post_pe_km,
            post_ap_km,
            target_alt_km,
            target_alt_km,
        )
        if abs(post_ap_km - target_alt_km) > pe_tol:
            craft.require(
                craft.change_apoapsis(target_alt_km, at="periapsis", max_dv_ms=max_dv_ms),
                f"{actor.name} raise {bspec.name} apoapsis to {target_alt_km:.0f} km",
            )
        craft.require(
            craft.circularize(at="apoapsis", max_dv_ms=max_dv_ms),
            f"{actor.name} circularize at {bspec.name} apoapsis",
        )
    elif post_pe_km > target_alt_km + pe_tol:
        log.info(
            "Post-capture %s orbit %.1f x %.1f km above target %.0f km — lowering to %.0f km.",
            bspec.name,
            post_pe_km,
            post_ap_km,
            target_alt_km,
            target_alt_km,
        )
        if inc_deg is not None:
            cur_inc = math.degrees(float(craft.vessel.orbit.inclination))
            if abs(cur_inc - float(inc_deg)) > 1.0:
                craft.require(
                    craft.change_inclination(float(inc_deg), at="eq_highest_ad", max_dv_ms=max_dv_ms),
                    f"{actor.name} plane change to {inc_deg:.1f} deg ({bspec.name})",
                )
        craft.require(
            craft.change_periapsis(target_alt_km, at="apoapsis", max_dv_ms=max_dv_ms),
            f"{actor.name} lower {bspec.name} periapsis to {target_alt_km:.0f} km",
        )
        craft.require(
            craft.circularize(at="periapsis", max_dv_ms=max_dv_ms),
            f"{actor.name} circularize at {bspec.name} periapsis",
        )
        return

    if inc_deg is not None:
        cur_inc = math.degrees(float(craft.vessel.orbit.inclination))
        if abs(cur_inc - float(inc_deg)) > 1.0:
            craft.require(
                craft.change_inclination(float(inc_deg), at="eq_highest_ad", max_dv_ms=max_dv_ms),
                f"{actor.name} plane change to {inc_deg:.1f} deg ({bspec.name})",
            )


def approach(
    craft: Craft,
    body: str,
    *,
    actor: StageSpec,
    capsule: StageSpec | None = None,
    passive: StageSpec | Sequence[StageSpec] = (),
    pe_km: float | None = None,
    pe_tolerance_km: float = 5.0,
    max_dv_ms: float = 300.0,
) -> None:
    """Coast interplanetary transit and trim encounter and SOI periapsis for direct atmospheric entry."""
    tgt_spec = body_spec(body)
    if tgt_spec is None:
        craft.abort(f"Unknown body '{body}' for approach.")
    assert tgt_spec is not None

    if pe_km is not None:
        target_pe_km = float(pe_km)
    elif capsule is not None and capsule.reentry is not None:
        target_pe_km = float(capsule.reentry.pe_km)
    elif tgt_spec.reentry_pe_km is not None:
        target_pe_km = float(tgt_spec.reentry_pe_km)
    else:
        target_pe_km = float(tgt_spec.default_orbit_km)

    tol_km = max(0.0, float(pe_tolerance_km))
    pe_lo = target_pe_km - tol_km
    pe_hi = target_pe_km + tol_km

    arm_stage(craft, actor, passive=passive, disable_crossfeed=True)

    cur_spec = body_spec(craft.body_name)
    if (
        cur_spec is not None
        and cur_spec.parent == "Sun"
        and tgt_spec.parent == "Sun"
        and cur_spec.name != tgt_spec.name
    ):
        craft.warp_to_soi("Sun")

    if craft.body_name.lower() != tgt_spec.name.lower():
        nxt = getattr(craft.vessel.orbit, "next_orbit", None)
        nxt_body = getattr(getattr(nxt, "body", None), "name", None)
        has_enc = nxt_body is not None and nxt_body.lower() == tgt_spec.name.lower()
        nxt_pe_km: float | None = None
        if has_enc:
            raw_nxt_pe = getattr(nxt, "periapsis_altitude", None)
            if (
                isinstance(raw_nxt_pe, (int, float))
                and not isinstance(raw_nxt_pe, bool)
                and math.isfinite(float(raw_nxt_pe))
            ):
                nxt_pe_km = float(raw_nxt_pe) / 1000.0

        if not has_enc or nxt_pe_km is None or nxt_pe_km < pe_lo or nxt_pe_km > pe_hi:
            log.info(
                "Targeting %s Pe %.1f km (current encounter=%s, Pe=%s) via mid-course correction.",
                tgt_spec.name,
                target_pe_km,
                nxt_body or "None",
                f"{nxt_pe_km:.1f} km" if nxt_pe_km is not None else "None",
            )
            sc_bodies = getattr(craft.ctx.sc, "bodies", None)
            if isinstance(sc_bodies, dict) and tgt_spec.name in sc_bodies:
                craft.ctx.sc.target_body = sc_bodies[tgt_spec.name]
                if not craft.mission.dry_run:
                    time.sleep(0.2)
            craft.require(
                craft.course_correction(target_pe_km, max_dv_ms=max_dv_ms),
                f"{actor.name} course correction to {tgt_spec.name} Pe {target_pe_km:.0f} km",
            )
        craft.warp_to_soi(tgt_spec.name)

    if craft.body_name.lower() != tgt_spec.name.lower():
        craft.abort(f"Expected {tgt_spec.name} SOI for approach, currently in {craft.body_name}.")

    cur_pe_km = float(craft.vessel.orbit.periapsis_altitude) / 1000.0
    if cur_pe_km < pe_lo or cur_pe_km > pe_hi:
        craft.require(
            craft.change_periapsis(target_pe_km, at="x_from_now", lead_time=60.0, max_dv_ms=max_dv_ms),
            f"{actor.name} SOI periapsis trim to {target_pe_km:.0f} km ({tgt_spec.name})",
        )


def land(
    craft: Craft,
    body: str,
    *,
    actor: StageSpec,
    passive: StageSpec | Sequence[StageSpec] = (),
    lat: float | None = None,
    lon: float | None = None,
    biome: str | None = None,
    exclude_biomes: tuple[str, ...] = (),
    daylight: str = "prefer",
    touchdown_speed: float | None = None,
    use_rcs: bool = False,
    targeted: bool = True,
    chute_part: str | None = None,
    chute_max_alt_km: float = 12.0,
    chute_max_speed_ms: float = 450.0,
) -> None:
    """Validate landability and surface gravity, arm `actor`, and execute powered landing via MechJeb."""
    bspec = body_spec(body)
    if bspec is None:
        craft.abort(f"Unknown body '{body}' for landing.")
    assert bspec is not None
    if not bspec.landable:
        craft.abort(f"Body '{bspec.name}' is not landable.")
    if actor.lander is None:
        craft.abort(f"Stage '{actor.name}' is not LanderCapable for landing on {bspec.name}.")
    assert actor.lander is not None

    body_g = bspec.surface_gravity / _G0
    if body_g > actor.lander.max_surface_g:
        craft.abort(
            f"Body '{bspec.name}' gravity ({body_g:.2f} g) exceeds {actor.name} limit ({actor.lander.max_surface_g:.2f} g)."
        )

    arm_stage(craft, actor, passive=passive, disable_crossfeed=True, rcs=use_rcs)
    td_speed = float(touchdown_speed) if touchdown_speed is not None else actor.lander.touchdown_speed_ms
    resolved_chute = (
        chute_part
        if chute_part is not None
        else (actor.lander.chute_part if bspec.has_atmosphere else None)
    )
    craft.require(
        craft.land(
            lat=lat,
            lon=lon,
            biome=biome,
            exclude_biomes=exclude_biomes,
            daylight=daylight,
            touchdown_speed=td_speed,
            use_rcs=use_rcs,
            targeted=targeted,
            chute_part=resolved_chute,
            chute_max_alt_km=chute_max_alt_km,
            chute_max_speed_ms=chute_max_speed_ms,
        ),
        f"{actor.name} landing on {bspec.name}",
    )


def hop(
    craft: Craft,
    body: str,
    *,
    actor: StageSpec,
    passive: StageSpec | Sequence[StageSpec] = (),
    lat: float,
    lon: float,
    touchdown_speed: float | None = None,
    clearance_m: float = 60.0,
    max_dv_ms: float | None = None,
    autowarp: bool = True,
) -> None:
    """Validate airless landability and gravity, arm `actor`, and fly a suborbital hop to `(lat, lon)`."""
    bspec = body_spec(body)
    if bspec is None:
        craft.abort(f"Unknown body '{body}' for hop.")
    assert bspec is not None
    if not bspec.landable:
        craft.abort(f"Body '{bspec.name}' is not landable.")
    if bspec.has_atmosphere:
        craft.abort(f"Body '{bspec.name}' has an atmosphere (hop requires an airless body).")
    if actor.lander is None:
        craft.abort(f"Stage '{actor.name}' is not LanderCapable for hop on {bspec.name}.")
    assert actor.lander is not None

    body_g = bspec.surface_gravity / _G0
    if body_g > actor.lander.max_surface_g:
        craft.abort(
            f"Body '{bspec.name}' gravity ({body_g:.2f} g) exceeds {actor.name} limit ({actor.lander.max_surface_g:.2f} g)."
        )

    arm_stage(craft, actor, passive=passive, disable_crossfeed=True)
    td_speed = float(touchdown_speed) if touchdown_speed is not None else actor.lander.hop_touchdown_speed_ms
    craft.require(
        craft.hop_to(
            lat,
            lon,
            touchdown_speed=td_speed,
            clearance_m=clearance_m,
            max_dv_ms=max_dv_ms,
            autowarp=autowarp,
        ),
        f"{actor.name} hop on {bspec.name}",
    )


def rendezvous(
    craft: Craft,
    target: str,
    *,
    actor: StageSpec,
    passive: StageSpec | Sequence[StageSpec] = (),
    body: str | None = None,
    distance_m: float = 100.0,
    dock: bool = False,
    speed_limit: float = 0.5,
    auto_select_port: bool = False,
    early_standoff_m: float | None = None,
    disable_crossfeed: bool = True,
    rcs: bool = False,
) -> None:
    """Arm `actor`, open any shielded port, rendezvous to `distance_m`, and optionally dock or hold SAS Target."""
    # Keep RCS off during orbital rendezvous phasing unless requested; dock_with_target() enables RCS for final docking.
    arm_stage(craft, actor, passive=passive, disable_crossfeed=disable_crossfeed, rcs=rcs)
    if actor.docking is not None and actor.docking.shielded:
        _open_shielded_docking_port(craft.vessel, actor.docking.port_part)

    # Keep dock=True standoff inside KSP's 200 m docking-port targeting range when inheriting default early standoff.
    resolved_early_standoff_m = 180.0 if (dock and early_standoff_m is None) else early_standoff_m

    craft.require(
        craft.rendezvous(target, body=body, distance_m=distance_m, early_standoff_m=resolved_early_standoff_m),
        f"{actor.name} rendezvous with '{target}'",
    )

    if not dock:
        return

    if actor.docking is None:
        craft.abort(f"Stage '{actor.name}' is not DockingCapable (cannot dock with '{target}').")
    assert actor.docking is not None

    if actor.docking.has_rcs:
        craft.set_control_from(actor.docking.port_part)
        safe_stages(craft, actor)
        craft.require(
            craft.dock_with(target, body=body, speed_limit=speed_limit, auto_select_port=auto_select_port),
            f"{actor.name} docking with '{target}'",
        )
    else:
        safe_stages(craft, actor)
        tgt_vessel = find_vessel_in_soi(craft.ctx, target, body_name=body or craft.body_name)
        craft.ctx.sc.target_vessel = tgt_vessel
        craft.vessel.control.throttle = 0.0
        craft.vessel.control.sas = True
        try:
            craft.vessel.control.sas_mode = craft.ctx.sc.SASMode.target
        except Exception:
            pass
        log.info("%s has no RCS — holding passive SAS Target attitude at %.0f m off '%s'.", actor.name, distance_m, target)


def _stow_airbrakes(vessel, airbrake_part: str | None) -> None:
    """Keep vessel brakes and declared airbrake surfaces stowed through atmospheric peak heating."""
    try:
        vessel.control.brakes = False
    except Exception:
        pass
    if not airbrake_part:
        return
    for part in vessel.parts.with_name(airbrake_part):
        cs = getattr(part, "control_surface", None)
        if cs is not None:
            try:
                if getattr(cs, "deployed", False):
                    cs.deployed = False
            except Exception:
                pass


_BURNOFF_OUTBOUND_LEAD_S = 180.0
_BURNOFF_FLATTEN_MIN_RESERVE_DV_MS = 150.0


def _burnoff_excess_dv(
    craft: Craft,
    actor: StageSpec,
    target_dv_ms: float,
    *,
    atmo_depth_km: float = 70.0,
) -> None:
    """Burn excess recoverable booster propellant down to `target_dv_ms` via symmetric MechJeb plane changes."""
    # Brief settle so KER refreshes after activating cold engines.
    time.sleep(0.5)
    cur_dv = stage_dv_ms(craft, actor)
    if cur_dv <= 1.0:
        time.sleep(0.5)
        cur_dv = stage_dv_ms(craft, actor)

    def _guard_pe(leg_label: str) -> None:
        pe_km = float(craft.vessel.orbit.periapsis_altitude) / 1000.0
        if pe_km <= atmo_depth_km:
            craft.abort(
                f"{actor.name} periapsis dropped to {pe_km:.1f} km "
                f"(<= {atmo_depth_km:.0f} km atmosphere) {leg_label}."
            )

    def _cur_inc_deg() -> float:
        raw_inc = getattr(craft.vessel.orbit, "inclination", 0.0)
        if isinstance(raw_inc, (int, float)) and not isinstance(raw_inc, bool):
            return abs(math.degrees(float(raw_inc)))
        return 0.0

    # Mid-burnoff resume guard: flatten back to equatorial first only when >= 150 m/s deorbit reserve remains.
    init_inc = _cur_inc_deg()
    if init_inc > 2.0:
        v_orb = _finite_positive(getattr(craft.vessel.orbit, "speed", None))
        if v_orb > 1.0:
            flatten_dv = 2.0 * v_orb * math.sin(math.radians(init_inc) / 2.0)
            if cur_dv - flatten_dv >= _BURNOFF_FLATTEN_MIN_RESERVE_DV_MS:
                log.info(
                    "%s resuming inclined (%.1f deg, %.0f m/s dV) — flattening to equatorial first (~%.0f m/s).",
                    actor.name,
                    init_inc,
                    cur_dv,
                    flatten_dv,
                )
                craft.require(
                    craft.change_inclination(0.0, at="eq_nearest_ad"),
                    f"{actor.name} excess-propellant burnoff (equatorial recovery)",
                )
                _guard_pe("after equatorial recovery burn")
                cur_dv = stage_dv_ms(craft, actor)
            else:
                log.warning(
                    "%s resuming inclined (%.1f deg, %.0f m/s dV) — skipping ~%.0f m/s flatten to preserve >= %.0f m/s for deorbit.",
                    actor.name,
                    init_inc,
                    cur_dv,
                    flatten_dv,
                    _BURNOFF_FLATTEN_MIN_RESERVE_DV_MS,
                )
                return

    for _ in range(3):
        _guard_pe("before burnoff cycle")
        if cur_dv <= target_dv_ms + 100.0:
            return
        v_orb = _finite_positive(getattr(craft.vessel.orbit, "speed", None))
        if v_orb <= 1.0:
            return
        excess_dv = cur_dv - target_dv_ms
        half_dv = 0.5 * excess_dv
        delta_inc_deg = min(35.0, math.degrees(2.0 * math.asin(min(0.85, half_dv / (2.0 * v_orb)))))
        if delta_inc_deg < 2.0:
            return
        cur_inc = _cur_inc_deg()
        target_inc = min(35.0, delta_inc_deg + 0.5 * cur_inc)
        log.info(
            "%s excess-propellant burnoff: %.0f m/s dV (target %.0f m/s -> symmetric %.1f deg plane change).",
            actor.name,
            cur_dv,
            target_dv_ms,
            target_inc,
        )
        craft.require(
            craft.change_inclination(target_inc, at="x_from_now", lead_time=_BURNOFF_OUTBOUND_LEAD_S),
            f"{actor.name} excess-propellant burnoff (outbound)",
        )
        _guard_pe("after outbound burnoff leg")
        craft.require(
            craft.change_inclination(0.0, at="eq_nearest_ad"),
            f"{actor.name} excess-propellant burnoff (equatorial return)",
        )
        _guard_pe("after equatorial return burnoff leg")
        new_dv = stage_dv_ms(craft, actor)
        log.info("%s post-burnoff dV: %.0f m/s.", actor.name, new_dv)
        if new_dv >= cur_dv - 20.0:
            return
        cur_dv = new_dv


def deorbit(
    craft: Craft,
    body: str,
    *,
    actor: StageSpec,
    capsule: StageSpec | None = None,
    forbid: StageSpec | Sequence[StageSpec] = (),
    pe_km: float | None = None,
    sm_sep_bias_deg: float | None = None,
    daylight: bool = True,
    max_dv_ms: float | None = None,
) -> None:
    """Verify solo configuration and execute a Kerbin KSC-targeted or non-Kerbin atmospheric deorbit burn."""
    bspec = body_spec(body)
    if bspec is None or not bspec.has_atmosphere:
        craft.abort(f"Body '{body}' has no atmosphere for deorbit.")
    assert bspec is not None

    reentry_stage = capsule or actor
    reentry_spec = reentry_stage.reentry
    rec_spec = actor.recoverable if (capsule is None and reentry_spec is None) else None
    if reentry_spec is None and rec_spec is None:
        craft.abort(f"Stage '{reentry_stage.name}' is not ReentryCapable or RecoverableCapable.")

    allowed = (actor, capsule) if capsule is not None else (actor,)
    if not is_solo(craft, allowed, forbid=forbid):
        craft.abort(f"Cannot deorbit {reentry_stage.name}: vessel is not solo (undock or separate external stages first).")

    if not craft.mission.dry_run and craft.body_name.lower() != bspec.name.lower():
        craft.abort(f"Expected {bspec.name} SOI for deorbit, currently in {craft.body_name}.")

    cur_pe_km = float(craft.vessel.orbit.periapsis_altitude) / 1000.0
    if cur_pe_km <= bspec.atmo_depth_km:
        craft.abort(f"Periapsis {cur_pe_km:.1f} km <= {bspec.atmo_depth_km:.0f} km; vessel is already suborbital.")

    if bspec.name != "Kerbin":
        target_pe_km = (
            float(pe_km)
            if pe_km is not None
            else (
                float(reentry_spec.pe_km)
                if reentry_spec is not None
                else (
                    float(rec_spec.pe_km)
                    if rec_spec is not None
                    else (
                        float(bspec.reentry_pe_km)
                        if bspec.reentry_pe_km is not None
                        else round(0.7 * bspec.atmo_depth_km, 1)
                    )
                )
            )
        )
        arm_stage(craft, actor, disable_crossfeed=True)
        craft.wait_for_comms()
        orb = craft.vessel.orbit
        pe_now_km = float(orb.periapsis_altitude) / 1000.0
        ap_now_km = float(orb.apoapsis_altitude) / 1000.0
        ecc_now = float(orb.eccentricity)
        if (
            ecc_now >= 1.0
            or (ap_now_km - pe_now_km) <= max(10.0, 0.05 * ap_now_km)
            or _is_near_apoapsis(craft, frac=0.95)
        ):
            deorbit_at = "x_from_now"
        else:
            deorbit_at = "apoapsis"
            log.info(
                "Eccentric %s orbit (%.1f x %.1f km) — scheduling deorbit burn at apoapsis.",
                bspec.name,
                ap_now_km,
                pe_now_km,
            )
        craft.require(
            craft.change_periapsis(
                target_pe_km,
                at=deorbit_at,
                lead_time=45.0,
                max_dv_ms=max_dv_ms,
            ),
            f"{actor.name} {bspec.name} deorbit burn to {target_pe_km:.0f} km Pe",
        )
        post_pe_km = float(craft.vessel.orbit.periapsis_altitude) / 1000.0
        if not craft.mission.dry_run and post_pe_km >= bspec.atmo_depth_km:
            craft.abort(
                f"Post-deorbit periapsis {post_pe_km:.1f} km >= {bspec.atmo_depth_km:.0f} km; refusing to proceed to reentry."
            )
        return

    if rec_spec is not None:
        arm_stage(craft, actor, disable_crossfeed=True, rcs=True)
        if not craft.mission.dry_run and rec_spec.deorbit_burnoff_dv_ms > 0.0:
            _burnoff_excess_dv(
                craft,
                actor,
                rec_spec.deorbit_burnoff_dv_ms,
                atmo_depth_km=bspec.atmo_depth_km,
            )
        craft.require(
            craft.deorbit_to_ksc(
                pe_km=rec_spec.pe_km,
                target_lon=round(rec_spec.target_lon_deg + rec_spec.deorbit_east_bias_deg, 6),
                sm_sep_bias_deg=0.0,
                profile="capsule",
                daylight=daylight,
            ),
            f"{actor.name} booster deorbit ({bspec.name})",
        )
        post_pe_km = float(craft.vessel.orbit.periapsis_altitude) / 1000.0
        if post_pe_km >= bspec.atmo_depth_km:
            craft.abort(
                f"Post-deorbit periapsis {post_pe_km:.1f} km >= {bspec.atmo_depth_km:.0f} km; refusing to proceed to reentry."
            )
        safe_stages(craft, actor)
        return

    assert reentry_spec is not None
    if reentry_spec.profile == "spaceplane":
        if reentry_stage.spaceplane is not None and reentry_stage.spaceplane.fleet_class_name == "Helios2":
            from .fleet.helios2 import Helios2

            Helios2(craft).prepare_for_reentry()
        craft.require(
            craft.deorbit_to_ksc(
                pe_km=reentry_spec.pe_km,
                target_lon=reentry_spec.target_lon_deg,
                profile="spaceplane",
                daylight=daylight,
            ),
            f"{actor.name} spaceplane deorbit ({bspec.name})",
        )
        return

    arm_stage(craft, actor, disable_crossfeed=True)
    if sm_sep_bias_deg is not None:
        bias_deg = float(sm_sep_bias_deg)
    else:
        live_prop_t = _live_propellant_mass_t(craft.vessel, reentry_spec.sm_prop_resources)
        bias_deg = compute_sm_sep_bias_deg(reentry_spec, live_prop_t)
        log.info(
            "Computed SM-separation bias %.2f deg for %s (live SM propellant %.2f / %.2f t).",
            bias_deg,
            reentry_stage.name,
            live_prop_t,
            reentry_spec.full_sm_prop_mass_t,
        )

    craft.require(
        craft.deorbit_to_ksc(
            pe_km=reentry_spec.pe_km,
            target_lon=reentry_spec.target_lon_deg,
            sm_sep_bias_deg=bias_deg,
            profile="capsule",
            daylight=daylight,
        ),
        f"{actor.name} capsule deorbit ({bspec.name})",
    )

    post_pe_km = float(craft.vessel.orbit.periapsis_altitude) / 1000.0
    if post_pe_km >= bspec.atmo_depth_km:
        craft.abort(
            f"Post-deorbit periapsis {post_pe_km:.1f} km >= {bspec.atmo_depth_km:.0f} km; refusing to proceed to reentry."
        )


def reenter(
    craft: Craft,
    body: str,
    *,
    actor: StageSpec,
    drop: StageSpec | None = None,
    forbid: StageSpec | Sequence[StageSpec] = (),
    runway_end: str = "auto",
    separate_before_warp: bool = False,
) -> None:
    """Fly spaceplane autoland, capsule SM-sep splashdown, or recoverable booster parachute & leg landing."""
    bspec = body_spec(body)
    if bspec is None or not bspec.has_atmosphere:
        craft.abort(f"Body '{body}' has no atmosphere for reentry.")
    assert bspec is not None

    reentry_spec = actor.reentry
    rec_spec = actor.recoverable if reentry_spec is None else None
    if reentry_spec is None and rec_spec is None:
        craft.abort(f"Stage '{actor.name}' is not ReentryCapable or RecoverableCapable.")

    if rec_spec is not None:
        if not is_solo(craft, (actor,), forbid=forbid):
            craft.abort(f"Cannot reenter {actor.name}: vessel is not solo (separate payload first).")
        pe_km = float(craft.vessel.orbit.periapsis_altitude) / 1000.0
        if pe_km >= bspec.atmo_depth_km:
            craft.abort(
                f"Periapsis {pe_km:.1f} km >= {bspec.atmo_depth_km:.0f} km; complete deorbit burn before reentry."
            )
        _set_stage_control(craft, actor)
        safe_stages(craft, actor)
        if not craft.mission.dry_run:
            _stow_airbrakes(craft.vessel, rec_spec.airbrake_part)
            try:
                craft.vessel.control.rcs = True
            except Exception:
                pass
        craft.stow_payload(retract_panels=True, retract_antennas=True, close_bays=True)
        craft.lock_sas_retrograde(settle_s=4.0, retract_antennas=True)
        warp_km = rec_spec.warp_alt_km if rec_spec.warp_alt_km > 0.0 else (bspec.entry_warp_km or (bspec.atmo_depth_km + 5.0))
        craft.warp_to_altitude(warp_km, falling=True)
        craft.lock_sas_retrograde(settle_s=2.0, retract_antennas=True)
        if not craft.mission.dry_run:
            try:
                craft.vessel.control.rcs = True
            except Exception:
                pass
            _stow_airbrakes(craft.vessel, rec_spec.airbrake_part)
        log.info(
            "%s entry armed: engines safe, SAS Retrograde + RCS ON (airbrakes stowed for peak heating).",
            actor.name,
        )
        craft.require(
            craft.reenter_and_land(
                arm_chutes_alt_km=rec_spec.arm_chutes_alt_km,
                deploy_legs=rec_spec.deploy_legs,
                target_lat=-0.05,
                target_lon=rec_spec.target_lon_deg,
                airbrake_part=rec_spec.airbrake_part,
                propulsive_trim_max_dv_ms=rec_spec.propulsive_trim_max_dv_ms,
                lift_sign=1.0,
            ),
            f"{actor.name} booster reentry & landing ({bspec.name})",
        )
        return

    assert reentry_spec is not None
    if forbid and not is_solo(craft, (actor, drop) if drop is not None else (actor,), forbid=forbid):
        craft.abort(f"Cannot reenter {actor.name}: forbidden stage still attached.")

    if reentry_spec.profile == "spaceplane":
        if actor.spaceplane is not None and actor.spaceplane.fleet_class_name == "Helios2":
            from .fleet.helios2 import Helios2

            outcome = Helios2(craft).return_to_ksc(runway_end=runway_end)
        else:
            outcome = craft.land_spaceplane_at_ksc(runway_end=runway_end)
        craft.require(outcome, f"{actor.name} spaceplane reentry & landing ({bspec.name})")
        return

    pe_km = float(craft.vessel.orbit.periapsis_altitude) / 1000.0
    if pe_km >= bspec.atmo_depth_km:
        craft.abort(
            f"Periapsis {pe_km:.1f} km >= {bspec.atmo_depth_km:.0f} km; complete deorbit burn before reentry."
        )

    warp_km = reentry_spec.warp_alt_km if reentry_spec.warp_alt_km > 0.0 else (bspec.entry_warp_km or (bspec.atmo_depth_km + 25.0))

    def _prearm_chutes() -> int:
        # Pre-arm declared capsule chutes while orbital comms are live ONLY when post-blackout
        # control is not guaranteed. On mixed drogue+main capsules that retain post-blackout
        # control (crewed full control, or uncrewed with retract_antennas=False and an intact
        # fixed external omni antenna such as SurfAntenna), skip exo-atmospheric pre-arming
        # completely so reenter_and_land() arms drogues subsonically below atmosphere instead of
        # letting KSP 'When Safe' pop high-temp drogues supersonically at ~18 km.
        live_chutes = list(getattr(getattr(craft.vessel, "parts", None), "parachutes", ()) or ())
        roles_present = {classify_parachute_role(c) for c in live_chutes}
        raw_crew = getattr(craft.vessel, "crew_count", 0)
        crew_n = int(raw_crew) if isinstance(raw_crew, (int, float)) and not isinstance(raw_crew, bool) else 0
        ctrl_state = getattr(getattr(craft.vessel, "control", None), "state", None)
        has_crewed_full_control = crew_n > 0 and getattr(ctrl_state, "name", None) == "full"
        has_reentry_antenna = (not reentry_spec.retract_antennas) and _has_fixed_omni_antenna(craft.vessel)
        has_post_blackout_control = has_crewed_full_control or has_reentry_antenna
        if "drogue" in roles_present and "main" in roles_present and has_post_blackout_control:
            reason = "crewed full control" if has_crewed_full_control else "fixed external omni antenna"
            log.info(
                "Skipping exo-atmospheric chute pre-arm on %s (%s; deferring drogues to subsonic gate).",
                actor.name,
                reason,
            )
            return 0
        armed_total = 0
        for chute_part in reentry_spec.chute_parts:
            res = craft.arm_parachutes(part_name=chute_part)
            if isinstance(res, int):
                armed_total += res
        return armed_total

    def _decouple_drop() -> bool:
        if drop is None:
            return False
        dec_part = actor.interstage_decoupler or drop.interstage_decoupler
        dec_nb = actor.decoupler_neighbor if actor.interstage_decoupler else drop.decoupler_neighbor
        if dec_part is not None and (is_stage_attached(craft, drop) or _has_part(craft.vessel, dec_part)):
            safe_stages(craft, drop)
            craft.decouple_part(
                dec_part,
                neighbor_name=dec_nb,
                settle_s=1.5,
            )
            return True
        return False

    if separate_before_warp:
        # Close bays, lock SAS Retrograde, pre-arm chutes, and jettison `drop` while orbital comms are guaranteed live.
        craft.stow_payload(retract_panels=True, retract_antennas=reentry_spec.retract_antennas, close_bays=True)
        if drop is not None:
            safe_stages(craft, drop)
        else:
            safe_stages(craft, actor)
        _set_stage_control(craft, actor)
        craft.lock_sas_retrograde(settle_s=4.0, retract_antennas=reentry_spec.retract_antennas)
        _prearm_chutes()
        if _decouple_drop():
            craft.lock_sas_retrograde(settle_s=2.0, retract_antennas=reentry_spec.retract_antennas)
        craft.warp_to_altitude(warp_km, falling=True)
    else:
        craft.warp_to_altitude(warp_km, falling=True)
        craft.stow_payload(retract_panels=True, retract_antennas=reentry_spec.retract_antennas, close_bays=True)
        if drop is None:
            safe_stages(craft, actor)
        craft.lock_sas_retrograde(settle_s=4.0, retract_antennas=reentry_spec.retract_antennas)
        # Rule 4: lock retained capsule control point BEFORE decoupling the Service Module.
        _set_stage_control(craft, actor)
        _prearm_chutes()
        _decouple_drop()

    craft.require(
        craft.reenter_and_land(
            arm_chutes_alt_km=reentry_spec.arm_chutes_alt_km,
            target_lat=-0.05,
            target_lon=reentry_spec.target_lon_deg,
            airbrake_part=None,
            propulsive_trim_max_dv_ms=0.0,
            lift_sign=-1.0,
        ),
        f"{actor.name} reentry & landing ({bspec.name})",
    )


def handover(
    mission: Mission,
    craft: Craft,
    *,
    prompt: str,
    safe: StageSpec | Sequence[StageSpec] = (),
    until_absent: StageSpec | Sequence[StageSpec] = (),
    until_present: StageSpec | Sequence[StageSpec] = (),
    until_solo: bool = False,
    require_pause: bool = False,
    next_script: str | None = None,
) -> None:
    """Safe specified stages, disarm MechJeb, and pause until operator handover (re-validating postconditions)."""
    safe_list = _as_stages(safe)
    absent_list = _as_stages(until_absent)
    present_list = _as_stages(until_present)

    if not absent_list and not present_list and not until_solo:
        safe_stages(craft, safe_list)
        mission.disarm_all()
        mission.wait_for_player(prompt, next_script=next_script)
        return

    def _needs_wait() -> bool:
        if any(is_stage_attached(craft, st) for st in absent_list):
            return True
        if any(not is_stage_attached(craft, st) for st in present_list):
            return True
        if until_solo and not is_solo(craft):
            return True
        return False

    paused = False
    while (require_pause and not paused) or _needs_wait():
        safe_stages(craft, safe_list)
        mission.disarm_all()
        mission.wait_for_player(prompt, next_script=next_script)
        paused = True
        if mission.dry_run:
            break


def _lead_to_angle_deg(current_deg: float, target_deg: float, period_s: float, *, min_lead_s: float = 90.0) -> float:
    """Return seconds until a closed orbit advances from `current_deg` to `target_deg`."""
    delta = (target_deg - current_deg) % 360.0
    lead_s = (delta / 360.0) * period_s
    if lead_s < min_lead_s:
        lead_s += period_s
    return lead_s


def _is_near_apoapsis(craft: Craft, *, frac: float = 0.9) -> bool:
    """Return True if the active vessel's current altitude exceeds `frac` of its apoapsis altitude."""
    ap_m = _finite_positive(getattr(craft.vessel.orbit, "apoapsis_altitude", None))
    if ap_m <= 0.0:
        return False
    try:
        alt_m = float(craft.vessel.flight().mean_altitude)
    except Exception:
        return False
    return math.isfinite(alt_m) and alt_m > frac * ap_m


def match_orbit(
    craft: Craft,
    *,
    actor: StageSpec,
    pe_km: float,
    ap_km: float,
    inc_deg: float,
    lan_deg: float,
    lpe_deg: float,
    passive: StageSpec | Sequence[StageSpec] = (),
    max_transfer_dv_ms: float | None = None,
    max_flip_dv_ms: float | None = None,
    max_shape_dv_ms: float | None = None,
) -> None:
    """Transfer from near-equatorial orbit into a target Keplerian orbit (nodal Ap raise, LAN-verified flip, LPE shape)."""
    arm_stage(craft, actor, passive=passive, disable_crossfeed=True)

    orb = craft.vessel.orbit
    body_r_m = _finite_positive(getattr(getattr(orb, "body", None), "equatorial_radius", None))
    if body_r_m <= 0.0:
        body_r_m = 600_000.0
    body_r_km = body_r_m / 1000.0

    r_pe = body_r_km + float(pe_km)
    r_ap = body_r_km + float(ap_km)
    sma_km = 0.5 * (r_pe + r_ap)
    ecc = max(0.0, (r_ap - r_pe) / (r_ap + r_pe)) if (r_ap + r_pe) > 0.0 else 0.0
    p_km = sma_km * (1.0 - ecc * ecc)
    # Target orbit altitude at its descending node (u = 180 deg, inertial longitude lan_deg + 180 deg).
    nu_dn = math.radians(180.0 - float(lpe_deg))
    node_alt_km = (p_km / (1.0 + ecc * math.cos(nu_dn))) - body_r_km
    ap_u_deg = (float(lpe_deg) + 180.0) % 360.0
    transfer_tol_km = max(200.0, 0.04 * node_alt_km)
    shape_tol_km = max(100.0, min(400.0, 0.008 * max(float(ap_km), float(pe_km), 1000.0)))

    # 1. Raise apoapsis at target LAN so transfer apoapsis sits on target descending node.
    orb = craft.vessel.orbit
    if (
        orb.apoapsis_altitude / 1000.0 < node_alt_km - transfer_tol_km
        and abs(math.degrees(orb.inclination) - float(inc_deg)) > 3.0
    ):
        lam_now = math.degrees(
            orb.longitude_of_ascending_node + orb.argument_of_periapsis + orb.true_anomaly
        ) % 360.0
        lead_s = _lead_to_angle_deg(lam_now, float(lan_deg), float(orb.period))
        craft.require(
            craft.change_apoapsis(
                node_alt_km,
                at="x_from_now",
                lead_time=lead_s,
                avoid_obstruction=True,
                max_dv_ms=max_transfer_dv_ms,
            ),
            f"{actor.name} nodal apoapsis raise to {node_alt_km:.0f} km",
        )

    # 2. Flip inclination at apoapsis (verified against target LAN) and circularize right near apoapsis.
    orb = craft.vessel.orbit
    if abs(math.degrees(orb.inclination) - float(inc_deg)) > 3.0:
        craft.require(
            craft.change_inclination(
                float(inc_deg),
                at="apoapsis",
                target_lan_deg=float(lan_deg),
                max_dv_ms=max_flip_dv_ms,
            ),
            f"{actor.name} inclination flip to {inc_deg:.2f} deg",
        )

    orb = craft.vessel.orbit
    if orb.periapsis_altitude / 1000.0 < min(float(pe_km), node_alt_km) - transfer_tol_km:
        # Circularize immediately if already near/past apoapsis (avoids OpPeriapsis > current-alt rejection and full-orbit plunge).
        pe_at = "x_from_now" if _is_near_apoapsis(craft) else "apoapsis"
        craft.require(
            craft.circularize(
                at=pe_at,
                lead_time=60.0,
                max_dv_ms=max_flip_dv_ms,
            ),
            f"{actor.name} circularize in target plane",
        )

    # 3. Shape periapsis and apoapsis aligned to target argument of periapsis (LPE).
    orb = craft.vessel.orbit
    if abs(orb.periapsis_altitude / 1000.0 - float(pe_km)) > shape_tol_km:
        u_now = math.degrees(orb.argument_of_periapsis + orb.true_anomaly) % 360.0
        lead_s = _lead_to_angle_deg(u_now, ap_u_deg, float(orb.period))
        craft.require(
            craft.change_periapsis(
                float(pe_km),
                at="x_from_now",
                lead_time=lead_s,
                max_dv_ms=max_shape_dv_ms,
            ),
            f"{actor.name} periapsis shaping to {pe_km:.0f} km",
        )

    orb = craft.vessel.orbit
    if abs(orb.apoapsis_altitude / 1000.0 - float(ap_km)) > shape_tol_km:
        if float(orb.eccentricity) < 0.01:
            u_now = math.degrees(orb.argument_of_periapsis + orb.true_anomaly) % 360.0
            lead_s = _lead_to_angle_deg(u_now, float(lpe_deg), float(orb.period))
            craft.require(
                craft.change_apoapsis(
                    float(ap_km),
                    at="x_from_now",
                    lead_time=lead_s,
                    max_dv_ms=max_shape_dv_ms,
                ),
                f"{actor.name} apoapsis shaping to {ap_km:.0f} km",
            )
        else:
            craft.require(
                craft.change_apoapsis(float(ap_km), at="periapsis", max_dv_ms=max_shape_dv_ms),
                f"{actor.name} apoapsis shaping to {ap_km:.0f} km",
            )

    orb = craft.vessel.orbit
    if abs(orb.periapsis_altitude / 1000.0 - float(pe_km)) > shape_tol_km:
        craft.require(
            craft.change_periapsis(float(pe_km), at="apoapsis", max_dv_ms=max_shape_dv_ms),
            f"{actor.name} periapsis trim to {pe_km:.0f} km",
        )


def depart_moon(
    craft: Craft,
    moon: str,
    *,
    actor: StageSpec,
    passive: StageSpec | Sequence[StageSpec] = (),
    escape_ap_km: float | None = None,
    lead_time_s: float = 60.0,
    daylight: bool = False,
    max_dv_ms: float | None = None,
    max_wait_s: float | None = None,
) -> None:
    """Escape `moon` orbit back into its parent body's SOI (idempotent if already in parent SOI)."""
    if actor.transfer is None:
        craft.abort(f"Stage '{actor.name}' is not TransferCapable for moon departure from '{moon}'.")

    moon_spec = body_spec(moon)
    if moon_spec is None or moon_spec.parent is None:
        craft.abort(f"Unknown moon '{moon}' (or body has no parent SOI) for depart_moon.")
    assert moon_spec is not None and moon_spec.parent is not None
    parent_name = moon_spec.parent

    arm_stage(craft, actor, passive=passive, disable_crossfeed=True)
    if craft.body_name.lower() == parent_name.lower():
        log.info("Already in %s SOI — skipping %s departure.", parent_name, moon_spec.name)
        return
    if not craft.mission.dry_run and craft.body_name.lower() != moon_spec.name.lower():
        craft.abort(
            f"Expected {moon_spec.name} or {parent_name} SOI for moon departure, currently in {craft.body_name}."
        )

    orb = craft.vessel.orbit
    nxt = getattr(orb, "next_orbit", None)
    nxt_body = getattr(getattr(nxt, "body", None), "name", None)
    already_escaping = (
        float(orb.eccentricity) >= 1.0
        or (nxt_body is not None and nxt_body.lower() == parent_name.lower())
    )
    if not already_escaping:
        if daylight:
            craft.warp_to_daylight(min_daylight_s=max(300.0, float(lead_time_s) + 180.0))
        if escape_ap_km is not None:
            esc_km = float(escape_ap_km)
        else:
            body_obj = getattr(orb, "body", None)
            soi_m = _finite_positive(getattr(body_obj, "sphere_of_influence", None))
            rad_m = _finite_positive(getattr(body_obj, "equatorial_radius", None)) or moon_spec.radius_m
            esc_km = ((soi_m - rad_m) / 1000.0) * 2.0 if soi_m > rad_m else max(500.0, moon_spec.default_orbit_km * 10.0)
        craft.require(
            craft.change_apoapsis(
                esc_km,
                at="x_from_now",
                lead_time=float(lead_time_s),
                max_dv_ms=max_dv_ms,
                max_wait_s=max_wait_s,
            ),
            f"{actor.name} escape {moon_spec.name} into {parent_name} SOI",
        )

    craft.warp_to_soi(parent_name)
    if not craft.mission.dry_run and craft.body_name.lower() != parent_name.lower():
        craft.abort(f"Expected {parent_name} SOI after {moon_spec.name} departure, currently in {craft.body_name}.")


def shape_orbit(
    craft: Craft,
    body: str,
    *,
    actor: StageSpec,
    passive: StageSpec | Sequence[StageSpec] = (),
    pe_km: float,
    ap_km: float | None = None,
    inc_deg: float | None = None,
    pe_tol_km: float | None = None,
    ap_tol_km: float | None = None,
    inc_tol_deg: float = 2.0,
    lead_time_s: float = 120.0,
    max_pe_dv_ms: float | None = None,
    max_inc_dv_ms: float | None = None,
    max_ap_dv_ms: float | None = None,
    max_dv_ms: float | None = None,
) -> None:
    """Shape an orbit around `body`: set Pe at Ap via `_is_near_apoapsis`, optional inc flip at high Ap, then circularize/set Ap."""
    if actor.transfer is None:
        craft.abort(f"Stage '{actor.name}' is not TransferCapable for orbit shaping at '{body}'.")

    bspec = body_spec(body)
    if bspec is None:
        craft.abort(f"Unknown body '{body}' for shape_orbit.")
    assert bspec is not None

    target_pe_km = float(pe_km)
    target_ap_km = float(ap_km) if ap_km is not None else target_pe_km
    if target_pe_km > target_ap_km:
        craft.abort(f"shape_orbit target pe_km ({target_pe_km:.1f}) exceeds ap_km ({target_ap_km:.1f}).")

    if not craft.mission.dry_run and craft.body_name.lower() != bspec.name.lower():
        craft.abort(f"Expected {bspec.name} SOI for orbit shaping, currently in {craft.body_name}.")

    arm_stage(craft, actor, passive=passive, disable_crossfeed=True)

    eff_pe_tol = float(pe_tol_km) if pe_tol_km is not None else max(15.0, 0.1 * target_pe_km)
    eff_ap_tol = float(ap_tol_km) if ap_tol_km is not None else max(15.0, 0.1 * target_ap_km)
    pe_dv_cap = max_pe_dv_ms if max_pe_dv_ms is not None else max_dv_ms
    inc_dv_cap = max_inc_dv_ms if max_inc_dv_ms is not None else max_dv_ms
    ap_dv_cap = max_ap_dv_ms if max_ap_dv_ms is not None else max_dv_ms

    # If raising from a lower orbit whose current Ap sits below target Pe, raise Ap first so OpPeriapsis succeeds.
    orb = craft.vessel.orbit
    if (float(orb.apoapsis_altitude) / 1000.0) < target_pe_km - eff_pe_tol:
        craft.require(
            craft.change_apoapsis(target_ap_km, at="periapsis", max_dv_ms=ap_dv_cap),
            f"{actor.name} raise {bspec.name} apoapsis to {target_ap_km:.0f} km",
        )

    # 1. Set periapsis at high apoapsis (before any inclination flip so the plane change burns at low Ap speed).
    orb = craft.vessel.orbit
    if abs((float(orb.periapsis_altitude) / 1000.0) - target_pe_km) > eff_pe_tol:
        pe_at = "x_from_now" if _is_near_apoapsis(craft) else "apoapsis"
        craft.require(
            craft.change_periapsis(
                target_pe_km,
                at=pe_at,
                lead_time=float(lead_time_s),
                max_dv_ms=pe_dv_cap,
            ),
            f"{actor.name} set {bspec.name} periapsis to {target_pe_km:.0f} km",
        )

    # 2. Optional inclination flip at high apoapsis.
    if inc_deg is not None:
        orb = craft.vessel.orbit
        if abs(math.degrees(float(orb.inclination)) - float(inc_deg)) > float(inc_tol_deg):
            flip_at = "x_from_now" if _is_near_apoapsis(craft) else "apoapsis"
            craft.require(
                craft.change_inclination(
                    float(inc_deg),
                    at=flip_at,
                    lead_time=float(lead_time_s),
                    max_dv_ms=inc_dv_cap,
                ),
                f"{actor.name} flip {bspec.name} orbit to {inc_deg:.1f} deg",
            )

    # 3. Trim periapsis if the plane change drifted it outside tolerance.
    orb = craft.vessel.orbit
    if abs((float(orb.periapsis_altitude) / 1000.0) - target_pe_km) > eff_pe_tol:
        trim_at = "x_from_now" if _is_near_apoapsis(craft) else "apoapsis"
        craft.require(
            craft.change_periapsis(
                target_pe_km,
                at=trim_at,
                lead_time=float(lead_time_s),
                max_dv_ms=pe_dv_cap,
            ),
            f"{actor.name} trim {bspec.name} periapsis to {target_pe_km:.0f} km",
        )

    # 4. Circularize at periapsis or shape apoapsis to target_ap_km.
    orb = craft.vessel.orbit
    if abs((float(orb.apoapsis_altitude) / 1000.0) - target_ap_km) > eff_ap_tol:
        if abs(target_ap_km - target_pe_km) <= 1.0:
            craft.require(
                craft.circularize(at="periapsis", max_dv_ms=ap_dv_cap),
                f"{actor.name} circularize {bspec.name} orbit at {target_pe_km:.0f} km",
            )
        else:
            craft.require(
                craft.change_apoapsis(target_ap_km, at="periapsis", max_dv_ms=ap_dv_cap),
                f"{actor.name} set {bspec.name} apoapsis to {target_ap_km:.0f} km",
            )


def _wait_for_unshielded_experiments(vessel, targets: tuple[str, ...] | None, *, timeout_s: float = 4.0) -> None:
    """Poll until targeted science experiments report unshielded (bounded by `timeout_s`)."""
    poll_s = 0.2
    max_steps = max(1, int(round(timeout_s / poll_s)))
    for _ in range(max_steps):
        still_shielded = False
        for exp in getattr(getattr(vessel, "parts", None), "experiments", ()) or ():
            if targets is not None:
                name_l = str(getattr(exp, "name", "") or "").lower()
                title_l = str(getattr(exp, "title", "") or "").lower()
                if not any(t.lower() in name_l or t.lower() in title_l for t in targets):
                    continue
            part = getattr(exp, "part", None)
            if getattr(part, "shielded", False) is True:
                still_shielded = True
                break
        if not still_shielded:
            return
        time.sleep(poll_s)


def do_science(
    craft: Craft,
    *,
    actor: StageSpec,
    experiments: Iterable[str] | None = None,
    on_data: str | Callable[[object, object, ScienceResult], None] = COLLECT,
    copies: int = 1,
    auto_stow: bool = True,
    allow_docked: bool = False,
    allow_pod_drain: bool = False,
) -> list[ScienceResult]:
    """Run craft-aware science using `actor.science` (validates instruments, manages shielded bays, filters vacuum booms in atmo, auto-stows)."""
    sci = actor.science if actor.science is not None else ScienceCapable()

    if experiments is None:
        requested: list[str] | None = list(sci.experiments) if sci.experiments else None
    else:
        requested = [str(e) for e in experiments]
        if sci.experiments:
            declared_low = {e.lower() for e in sci.experiments}
            unknown = [e for e in requested if e.lower() not in declared_low]
            if unknown:
                craft.abort(
                    f"Stage '{actor.name}' does not declare science experiment(s): {', '.join(unknown)}"
                )

    v = craft.vessel
    in_atmo = _is_in_atmosphere(v)
    if in_atmo and sci.vacuum_experiments:
        vac_low = {e.lower() for e in sci.vacuum_experiments}
        if requested is not None:
            dropped = [e for e in requested if e.lower() in vac_low]
            requested = [e for e in requested if e.lower() not in vac_low]
            if dropped:
                log.warning(
                    "Filtering vacuum-only experiment(s) on %s in atmosphere: %s.",
                    actor.name,
                    ", ".join(dropped),
                )
            if not requested:
                log.warning("No non-vacuum experiments left to run on %s in atmosphere.", actor.name)
                return []
        else:
            live_exps = list(getattr(getattr(v, "parts", None), "experiments", ()) or ())
            vac_present = [
                str(getattr(e, "name", ""))
                for e in live_exps
                if str(getattr(e, "name", "")).lower() in vac_low
            ]
            if vac_present:
                log.warning(
                    "Filtering vacuum-only experiment(s) on %s in atmosphere: %s.",
                    actor.name,
                    ", ".join(dict.fromkeys(vac_present)),
                )
                requested = list(
                    dict.fromkeys(
                        str(getattr(e, "name", ""))
                        for e in live_exps
                        if str(getattr(e, "name", "")).lower() not in vac_low
                    )
                )
                if not requested:
                    return []

    bay_exp_low = {e.lower() for e in sci.bay_experiments}
    needs_bay_open = bool(sci.bay_parts) and (
        (not bay_exp_low)
        or (requested is None)
        or any(e.lower() in bay_exp_low for e in requested)
    )

    opened_bays: list = []
    if needs_bay_open and not craft.mission.dry_run:
        bay_part_set = set(sci.bay_parts)
        for bay in getattr(getattr(v, "parts", None), "cargo_bays", ()) or ():
            bname = str(getattr(getattr(bay, "part", None), "name", "") or "")
            if bname not in bay_part_set:
                continue
            try:
                if not bay.open:
                    bay.open = True
                    opened_bays.append(bay)
            except Exception:
                pass
        if opened_bays:
            _wait_for_bays(opened_bays, target_open=True, timeout_s=4.0)
            _wait_for_unshielded_experiments(
                v,
                tuple(requested) if requested is not None else None,
                timeout_s=4.0,
            )
            log.info("Opened %d declared science bay(s) on %s.", len(opened_bays), actor.name)

    box_parts = sci.box_parts if sci.box_parts else DEFAULT_BOX_PARTS
    try:
        return craft.do_science(
            experiments=tuple(requested) if requested is not None else ALL,
            on_data=on_data,
            copies=copies,
            allow_docked=allow_docked,
            allow_pod_drain=allow_pod_drain,
            box_parts=box_parts,
        )
    finally:
        if auto_stow and not craft.mission.dry_run:
            craft.stow_payload(
                retract_panels=False,
                retract_antennas=False,
                close_bays=False,
                retract_booms=True,
            )
            if opened_bays:
                for bay in opened_bays:
                    try:
                        if bay.open:
                            bay.open = False
                    except Exception:
                        pass
                still_open = _wait_for_bays(opened_bays, target_open=False, timeout_s=4.0)
                if still_open:
                    log.warning("Science bay(s) on %s failed to close after auto_stow.", actor.name)
                else:
                    log.info("Closed %d science bay(s) on %s.", len(opened_bays), actor.name)
